"""`gardener demo-site`: a static, recorded-replay web demo generated from the simulation (D-44..D-60).

Everything on the site is computed at build time by running this repo's own code on temporary copies of the
synthetic vault, with the recorded (hand-written) responses and a simulated clock: no model is called, nothing
leaves the machine. The build refuses to write a site unless its fresh daily report and quality report are
byte-identical to the committed `docs/daily-report-simulated.md` and `docs/quality-report.md`, so the page figures
cannot drift from the reports they cite.

Output: plain HTML, one stylesheet and robots.txt. No JavaScript, no forms, no external resources. Deterministic:
no wall-clock time, no temporary path and no random run id appears in any page, so two builds are byte-identical.
"""

from __future__ import annotations

import difflib
import html
import json
import os
import re
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vault_gardener import note, safety
from vault_gardener import report as report_mod
from vault_gardener.clock import SimClock
from vault_gardener.config import ARRIVALS_FILE, DEFAULT_DAILY_CAP_USD, FIXTURE_VAULT, FIXTURES_DIR, RECORDED_FILE, REPO_DIR, g0_db_path
from vault_gardener.layer import Layer
from vault_gardener.llm import FaultInjectingCaller
from vault_gardener.quality import render_markdown as quality_md
from vault_gardener.quality import run_quality
from vault_gardener.simulate import copy_fixture, load_events, simulate
from vault_gardener.state import State
from vault_gardener.worker import KillSwitchSet, Worker

REPO_URL = "https://github.com/shanelabountyai/g5-vault-gardener"
DAILY_REPORT = "docs/daily-report-simulated.md"
QUALITY_REPORT = "docs/quality-report.md"
DAILY_TITLE = "Vault Gardener — daily report (96-tick simulated day)"
TICKS = 96

CSP = "default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"

# Pages that are not the landing page say so to crawlers as well as in robots.txt (D-51).
ROBOTS_TXT = "User-agent: *\nAllow: /$\nAllow: /index.html\nAllow: /style.css\nDisallow: /\n"

NAV = [
    ("index.html", "Start"),
    ("day.html", "1 · The day"),
    ("breaker.html", "2 · Breaker trips"),
    ("notes/index.html", "3 · Before and after"),
    ("refusal.html", "4 · A refusal"),
    ("kill-switch.html", "5 · Kill switch and revert"),
    ("results.html", "6 · Results"),
]

# Not verified for the demo itself (stated on the results page next to NEXT.md's list). Dated, because a host build publishes
# this text: it must still be true on a deployed copy (D-58).
DEMO_NOT_VERIFIED = [
    "As of 2026-12-30, this site had not been deployed anywhere; it existed only as files built by `gardener demo-site`.",
    "As of the same date, the host build command in `render.yaml` had never been run on Render.",
    "Screenshots were taken in Chromium only (Playwright). Safari, Firefox and a screen reader were not tried.",
    "Colour contrast is checked by computing WCAG ratios for the stylesheet's colour pairs in a test, not by an audit tool.",
]


class SiteBuildError(RuntimeError):
    """No site is written: the simulation does not reproduce a committed report, or the output folder is not safe to replace."""


# -- collection -----------------------------------------------------------------------------------------------------------------


@dataclass
class Model:
    day_ticks: list[dict[str, Any]]
    day_summary: dict[str, Any]
    events: dict[int, list[dict[str, Any]]]
    errors: list[dict[str, Any]]
    changes: list[dict[str, Any]]
    notes: dict[str, dict[str, Any]]
    originals: dict[str, str]
    spike_ticks: list[dict[str, Any]]
    spike_summary: dict[str, Any]
    spike_trip: dict[str, Any]
    burst_summary: dict[str, Any]
    burst_trip: dict[str, Any]
    burst_errors: tuple[int, int]  # failed calls recorded up to the stop, and in the 3 ticks after it (D-59)
    kill_message: str
    revert: dict[str, Any]
    refusal: dict[str, Any]
    recorded: dict[str, Any]
    daily_md: str
    quality_md: str
    next_not_verified: str
    spike_extra_tokens: int = FaultInjectingCaller.SPIKE_INPUT_TOKENS
    rejections: dict[str, Any] = field(default_factory=dict)


@contextmanager
def _clean_environment() -> Iterator[None]:
    """G0_DB_PATH would make every simulation share one G0 file and pollute the figures (D-32), and a G5_* limit would change
    where the breakers trip; clear them for the build."""
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k == "G0_DB_PATH" or k.startswith("G5_")}
    try:
        yield
    finally:
        os.environ.update(saved)


def _runs(db: Path) -> list[dict[str, Any]]:
    st = State(db, db.parent / "vault", SimClock())
    try:
        return [dict(r) for r in st.conn.execute("SELECT * FROM runs ORDER BY tick")]
    finally:
        st.close()


def _originals(events: dict[int, list[dict[str, Any]]]) -> dict[str, str]:
    """Each note's text before any agent touched it: the fixture note, or the arrival as it was dropped in."""
    out = {p.relative_to(FIXTURE_VAULT).as_posix(): p.read_bytes().decode("utf-8") for p in sorted(FIXTURE_VAULT.rglob("*.md"))}
    for evs in events.values():
        for e in evs:
            if e["action"] == "add":
                out[e["path"]] = (FIXTURES_DIR / e["source"]).read_bytes().decode("utf-8")
    return out


def _next_not_verified() -> str:
    text = (REPO_DIR / "NEXT.md").read_text(encoding="utf-8")
    sec = text.split("## 2026-11-24", 1)[1].split("\n## ", 1)[0]
    m = re.search(r"^\*\*Not verified:\*\*\s*(.+)$", sec, re.MULTILINE)
    if not m:
        raise SiteBuildError("NEXT.md 2026-11-24 entry has no 'Not verified' line")
    return m.group(1).strip().replace("by you", "by the owner")  # the quote addresses Shane; on a public page it would address the visitor


def _refusal(work: Path, changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Run one constructed unsafe edit through the real write path (State.write_note) on a fresh copy.

    The edit is NOT agent output: it is the recorded Classifier change for one note with its title line altered, built
    here to show what the write path does with a body edit (the same construction as
    tests/test_supervisor.py::test_a_safety_violation_trips_and_writes_nothing)."""
    ch = next(c for c in changes if c["agent"] == "classifier" and c["path"] == "logs/sourdough-starter-log.md")
    vault = copy_fixture(work / "refusal" / "vault")
    st = State(work / "refusal" / "state.sqlite", vault, SimClock())
    try:
        path = ch["path"]
        before = (vault / path).read_bytes().decode("utf-8")
        tampered = ch["after_text"].replace("# Sourdough starter log", "# Sourdough starter log (tidied by the agent)", 1)
        st.observe(path)
        assert st.try_lock(path, "demo-site", 60)
        try:
            st.write_note(path=path, owner="demo-site", run_id="demo-site", tick=0, agent="classifier", based_on=before, new_text=tampered)
            raise SiteBuildError("the constructed unsafe edit was not refused")
        except safety.SafetyViolation as e:
            message = str(e)
        after = (vault / path).read_bytes().decode("utf-8")
        logged = int(st.conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0])
    finally:
        st.close()
    return {"path": path, "before": before, "tampered": tampered, "message": message, "problems": safety.check_change(before, tampered),
            "file_unchanged": after == before, "sha_before": note.sha256(before), "sha_after": note.sha256(after), "changes_logged": logged}


def collect(work: Path) -> Model:
    recorded = json.loads(RECORDED_FILE.read_text(encoding="utf-8"))["responses"]
    events = load_events(ARRIVALS_FILE)

    # 1. The recorded 96-tick simulated day, and its daily report exactly as `gardener simulate --report` renders it.
    day = simulate(work / "day", ticks=TICKS)
    st, layer = State(work / "day" / "state.sqlite", day.vault, SimClock()), Layer(g0_db_path(work / "day"))
    try:
        rep = report_mod.daily_report(st, layer, day.day)
        day_md = report_mod.render_markdown(rep, title=DAILY_TITLE)
        changes = [dict(r) for r in st.conn.execute("SELECT * FROM changes ORDER BY change_id")]
        errors = [dict(r) for r in st.conn.execute("SELECT tick, agent, path, kind, message FROM errors ORDER BY error_id")]
        notes = {r["path"]: dict(r) for r in st.rows()}
    finally:
        st.close()
        layer.close()
    committed_day = (REPO_DIR / DAILY_REPORT).read_text(encoding="utf-8")
    if day_md != committed_day:
        raise SiteBuildError(f"the fresh 96-tick report differs from {DAILY_REPORT}; refusing to build a site from unmatched numbers")
    runs = _runs(work / "day" / "state.sqlite")
    ticks = []
    for r, tr in zip(runs, day.results, strict=True):
        ticks.append({**{k: r[k] for k in ("tick", "started_at", "status", "notes_seen", "notes_classified", "notes_linked", "tags_added",
                                          "links_added", "errors", "model_calls", "input_tokens", "output_tokens", "cost_usd")},
                      "watcher": dict(tr.watcher), "events": events.get(r["tick"], [])})

    # 2. Kill switch, then a revert of every agent change on the day's copy (changes were read above, before revert rows).
    st = State(work / "day" / "state.sqlite", day.vault, SimClock())
    try:
        st.set_killed("manual", "demo-site: stopped before the revert", None)
    finally:
        st.close()
    try:
        Worker(day.vault, work / "day", clock=SimClock()).close()
        raise SiteBuildError("the worker started while the kill switch was set")
    except KillSwitchSet as e:
        kill_message = str(e)
    st = State(work / "day" / "state.sqlite", day.vault, SimClock())
    try:
        rv = st.revert()
    finally:
        st.close()
    originals = _originals(events)
    owner_edited = sorted({e["path"] for evs in events.values() for e in evs if e["action"] == "user_edit"})
    identical = [p for p, t in originals.items() if (day.vault / p).read_bytes().decode("utf-8") == t]
    differ = sorted(p for p in originals if p not in identical)
    revert = {"reverted": len(rv["reverted"]), "conflicts": sorted(rv["conflicts"]), "identical": len(identical), "total": len(originals),
              "differ": differ, "owner_edited": owner_edited}

    # 3. Forced failures (as `gardener demo` step 2): a cost spike from tick 10, an error burst on the start-up backlog.
    spike = simulate(work / "spike", ticks=TICKS, inject=("cost-spike", 10))
    spike_runs = _runs(work / "spike" / "state.sqlite")
    burst = simulate(work / "burst", ticks=TICKS, inject=("error-burst", 0))
    st = State(work / "burst" / "state.sqlite", burst.vault, SimClock())
    try:
        error_ticks = [int(r["tick"]) for r in st.conn.execute("SELECT tick FROM errors")]
    finally:
        st.close()
    stop = burst.stopped_at if burst.stopped_at is not None else TICKS
    burst_errors = (sum(1 for t in error_ticks if t <= stop), sum(1 for t in error_ticks if t > stop))

    # 4. The quality run, and its report exactly as `gardener quality --out` renders it.
    q = run_quality(work / "quality")
    committed_q = (REPO_DIR / QUALITY_REPORT).read_text(encoding="utf-8")
    if quality_md(q) != committed_q:
        raise SiteBuildError(f"the fresh quality report differs from {QUALITY_REPORT}; refusing to build a site from unmatched numbers")

    rejections = {
        "tags": [(p, json.loads(n["tags_rejected"])) for p, n in sorted(notes.items()) if json.loads(n["tags_rejected"])],
        "links": [(p, json.loads(n["links_rejected"])) for p, n in sorted(notes.items()) if json.loads(n["links_rejected"])],
        "type_kept": [(p, note.parse(originals[p]).type(), n["suggested_type"]) for p, n in sorted(notes.items())
                      if p in originals and note.parse(originals[p]).type() and n["suggested_type"]
                      and n["suggested_type"] != note.parse(originals[p]).type()],
    }
    return Model(day_ticks=ticks, day_summary=day.summary(), events=events, errors=errors, changes=changes, notes=notes,
                 originals=originals, spike_ticks=spike_runs, spike_summary=spike.summary(), spike_trip=_strip_run(spike.trips[0]),
                 burst_summary=burst.summary(), burst_trip=_strip_run(burst.trips[0]), burst_errors=burst_errors,
                 kill_message=kill_message, revert=revert,
                 refusal=_refusal(work, changes), recorded=recorded, daily_md=committed_day, quality_md=committed_q,
                 next_not_verified=_next_not_verified(), rejections=rejections)


def _strip_run(trip: dict[str, Any]) -> dict[str, Any]:
    """Trip entries carry a run id ending in a random worker id; the site shows tick, time, reason and detail only."""
    return {k: v for k, v in trip.items() if k != "run_id"}


# -- diffs --------------------------------------------------------------------------------------------------------------------


def regions(text: str) -> list[tuple[str, str]]:
    """(line text, region) for each line of `text`; region is frontmatter, body or related (the managed block and the two
    newlines before it, D-11). Line-ending-safe for the LF notes in the fixtures."""
    fm, rest = note.split_frontmatter(text)
    fm_end = 0 if fm is None else len(text) - len(rest)
    body, _, has_block = note.strip_block(rest)
    block_start = fm_end + len(body) if has_block else len(text) + 1
    out: list[tuple[str, str]] = []
    pos = 0
    for line in text.splitlines(keepends=True):
        region = "frontmatter" if pos < fm_end else ("related" if pos >= block_start else "body")
        out.append((line.rstrip("\n"), region))
        pos += len(line)
    return out


def diff_rows(before: str, after: str) -> list[dict[str, Any]]:
    """Whole-file line diff: every line once, marked same / add / del with its region and line numbers."""
    b, a = regions(before), regions(after)
    sm = difflib.SequenceMatcher(a=[t for t, _ in b], b=[t for t, _ in a], autojunk=False)
    rows: list[dict[str, Any]] = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            rows += [{"op": "same", "old": i + 1, "new": j + 1, "text": a[j][0], "region": a[j][1]} for i, j in zip(range(i1, i2), range(j1, j2), strict=True)]
            continue
        rows += [{"op": "del", "old": i + 1, "new": None, "text": b[i][0], "region": b[i][1]} for i in range(i1, i2)]
        rows += [{"op": "add", "old": None, "new": j + 1, "text": a[j][0], "region": a[j][1]} for j in range(j1, j2)]
    return rows


def added_tags_and_links(before: str, after: str) -> tuple[list[str], str | None, list[str]]:
    b, a = note.parse(before), note.parse(after)
    new_type = a.type() if b.type() is None else None
    return [t for t in a.tags() if t not in b.tags()], new_type, [s for s in a.related if s not in b.related]


# -- rendering helpers ----------------------------------------------------------------------------------------------------------


def esc(s: object) -> str:
    return html.escape(str(s), quote=True)


def inline_md(s: str) -> str:
    """Escape, then `code` and **bold** only (for lines quoted from NEXT.md)."""
    out = esc(s)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)


def clock_of(iso_ts: str) -> str:
    return iso_ts[11:16]


def note_page(path: str) -> str:
    return "notes/" + path.removesuffix(".md").replace("/", "--") + ".html"


def money(x: float) -> str:
    return f"${x:.6f}"


def page(title: str, body: str, *, href: str, index: bool = False) -> str:
    rel = "../" * href.count("/")
    nav = []
    for target, label in NAV:
        cur = ' aria-current="page"' if target == href else ""
        nav.append(f'<li><a href="{rel}{target}"{cur}>{esc(label)}</a></li>')
    robots = "" if index else '\n<meta name="robots" content="noindex">'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="no-referrer">{robots}
<meta name="description" content="Vault Gardener (G5·C): a recorded replay of a simulated day on a synthetic notes vault. No live model.">
<title>{esc(title)} · Vault Gardener recorded replay</title>
<link rel="stylesheet" href="{rel}style.css">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site">
<p class="brand"><a href="{rel}index.html">Vault Gardener <span>G5·C</span></a></p>
<nav aria-label="Demo journey"><ol>{"".join(nav)}</ol></nav>
<p class="replay"><strong>Recorded replay.</strong> A simulated 96-tick day (15-minute ticks on a simulated clock, not 24 wall-clock hours) on a synthetic vault of made-up notes, answered by hand-written recorded responses. No model was called. Nothing here is live. <a href="{rel}results.html#not-verified">What is not verified</a></p>
</header>
<main id="main">
{body}
</main>
<footer class="site">
<p>Built by Shane LaBounty, Lab Intelligence · <a href="{REPO_URL}">Source on GitHub</a> · Generated by <code>gardener demo-site</code> from the repo's own simulation.</p>
</footer>
</body>
</html>
"""


def src(text: str) -> str:
    return f'<p class="src"><span>Source:</span> {text}</p>'


DAY_SOURCE = ("the <code>runs</code> table of the 96-tick simulation the site generator runs at build time (the same code as "
              "<code>gardener simulate --ticks 96</code>); the build stops unless that run's daily report is byte-identical to "
              f"<code>{DAILY_REPORT}</code>.")


def diff_table(rows: list[dict[str, Any]], caption: str, cls: str) -> str:
    mark = {"add": ('+', "added"), "del": ("−", "removed"), "same": ("", "unchanged")}
    region_name = {"frontmatter": "frontmatter", "body": "body", "related": "Related"}
    trs = []
    for r in rows:
        sign, word = mark[r["op"]]
        trs.append(f'<tr class="{r["op"]}" data-op="{r["op"]}" data-region="{r["region"]}">'
                   f'<td class="mk"><span aria-hidden="true">{sign}</span><span class="vh">{word}</span></td>'
                   f'<td class="rg">{region_name[r["region"]]}</td>'
                   f'<td class="ln">{r["old"] or ""}</td><td class="ln">{r["new"] or ""}</td>'
                   f'<td class="tx"><code>{esc(r["text"]) or " "}</code></td></tr>')
    return (f'<div class="scroll" role="region" aria-label="{esc(caption)}" tabindex="0"><table class="diff {cls}">'
            f'<caption>{esc(caption)}</caption><thead><tr><th scope="col">Change</th><th scope="col">Region</th>'
            f'<th scope="col">Before line</th><th scope="col">After line</th><th scope="col">Text</th></tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table></div>')


def change_summary(rows: list[dict[str, Any]], before: str, after: str) -> str:
    def n(op: str, region: str) -> int:
        return sum(1 for r in rows if r["op"] == op and r["region"] == region)

    bh, ah = note.body_hash(before), note.body_hash(after)
    problems = safety.check_change(before, after)
    same = "identical" if bh == ah else "DIFFERENT"
    return (f'<ul class="facts">'
            f'<li>Lines added: frontmatter {n("add", "frontmatter")}, Related {n("add", "related")}, <strong>body {n("add", "body")}</strong></li>'
            f'<li>Lines removed: frontmatter {n("del", "frontmatter")}, Related {n("del", "related")}, <strong>body {n("del", "body")}</strong></li>'
            f'<li>Body SHA-256 before <code>{bh[:16]}…</code>, after <code>{ah[:16]}…</code>: <strong>{same}</strong></li>'
            f'<li><code>safety.check_change(before, after)</code>: '
            f'{"<strong>no problems</strong>" if not problems else esc("; ".join(problems))}</li></ul>')


# -- pages -------------------------------------------------------------------------------------------------------------------------


DIAGRAM = """<figure class="diagram">
<svg viewBox="0 0 640 560" role="img" aria-labelledby="dg-t dg-d" xmlns="http://www.w3.org/2000/svg">
<title id="dg-t">How a note is tended</title>
<desc id="dg-d">A new or changed note goes to the supervisor, then to two workers, the Classifier which adds tags and the Linker which adds a Related section, then through the safety check in the only write path, and ends as a logged change with its before and after. Beside the flow: the kill switch, which stops everything, and revert, which restores a change byte for byte unless the owner edited the note since. G0 marks show where the shared layer is called.</desc>
<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="arrowhead" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<g class="flow">
<rect x="20" y="10" width="400" height="64" rx="10"/><text x="40" y="38" class="h">New or changed note</text><text x="40" y="60">Watcher finds it on the next 15-minute tick</text>
<rect x="20" y="104" width="400" height="74" rx="10"/><text x="40" y="132" class="h">Supervisor</text><text x="40" y="154">Cost and token budget around every call; error</text><text x="40" y="172">burst on each error; failure share each tick</text>
<rect x="20" y="208" width="190" height="84" rx="10"/><text x="36" y="236" class="h">Classifier</text><text x="36" y="258">adds taxonomy tags</text><text x="36" y="278">and a type if missing</text>
<rect x="230" y="208" width="190" height="84" rx="10"/><text x="246" y="236" class="h">Linker</text><text x="246" y="258">appends a managed</text><text x="246" y="278">Related section</text>
<rect x="20" y="322" width="400" height="92" rx="10" class="strong"/><text x="40" y="350" class="h">Safety check (the only write path)</text><text x="40" y="372">lease held · file unchanged since read (CAS)</text><text x="40" y="392">body hash identical · only tags, type, Related</text>
<rect x="20" y="444" width="400" height="64" rx="10"/><text x="40" y="472" class="h">Logged change</text><text x="40" y="494">whole file before and after, revertible</text>
<line x1="220" y1="74" x2="220" y2="102" marker-end="url(#arr)"/>
<line x1="115" y1="178" x2="115" y2="206" marker-end="url(#arr)"/><line x1="325" y1="178" x2="325" y2="206" marker-end="url(#arr)"/>
<line x1="115" y1="292" x2="115" y2="320" marker-end="url(#arr)"/><line x1="325" y1="292" x2="325" y2="320" marker-end="url(#arr)"/>
<line x1="220" y1="414" x2="220" y2="442" marker-end="url(#arr)"/>
</g>
<g class="side">
<rect x="446" y="104" width="186" height="92" rx="10"/><text x="460" y="132" class="h">Kill switch</text><text x="460" y="154">stops every agent;</text><text x="460" y="174">stays set until resume</text>
<rect x="446" y="416" width="186" height="92" rx="10"/><text x="460" y="444" class="h">Revert</text><text x="460" y="466">restores a note byte</text><text x="460" y="486">for byte if unedited</text>
<line x1="446" y1="150" x2="422" y2="150" marker-end="url(#arr)"/><line x1="446" y1="476" x2="422" y2="476" marker-end="url(#arr)"/>
</g>
<g class="g0">
<text x="20" y="540">G0 checks:</text>
<rect x="400" y="20" width="46" height="22" rx="11"/><text x="423" y="36" text-anchor="middle">G0</text>
<rect x="400" y="114" width="46" height="22" rx="11"/><text x="423" y="130" text-anchor="middle">G0</text>
<rect x="340" y="454" width="46" height="22" rx="11"/><text x="363" y="470" text-anchor="middle">G0</text>
<text x="104" y="540">health at start · observability per call · measurement per tick · evaluation for quality</text>
</g>
</svg>
<figcaption>
<ol class="flow-text">
<li><strong>New or changed note.</strong> The Watcher finds it; it writes the state table only. <span class="g0tag">G0 health</span> is checked before the worker starts.</li>
<li><strong>Supervisor.</strong> Before and after every model call: daily cost and token budget. On each error: error burst. At the end of each tick: failure share. Spend is read back from <span class="g0tag">G0 observability</span>, where every call is logged.</li>
<li><strong>Workers.</strong> The Classifier adds taxonomy tags and a type if missing; the Linker appends a managed Related section. Their output is validated: tags outside the taxonomy and links to unknown notes are dropped.</li>
<li><strong>Safety check.</strong> The one write path checks the lease, re-reads the file (compare-and-swap), and runs <code>safety.check_change</code>: body hash identical, only <code>tags</code>, <code>type</code> and Related changed. A violation writes nothing and trips the supervisor.</li>
<li><strong>Logged change.</strong> Whole file before and after, two-phase. Each tick records a <span class="g0tag">G0 measurement</span> event; the quality check uses <span class="g0tag">G0 evaluation</span>.</li>
<li><strong>Beside the flow:</strong> the kill switch stops every agent and leaves the state consistent; revert restores any change byte for byte unless the owner has edited the note since.</li>
</ol>
</figcaption>
</figure>"""


def page_index(m: Model) -> str:
    s = m.day_summary
    body = f"""<h1>An agent job built to be left alone</h1>
<p class="lede">Vault Gardener is built to run every 15 minutes over an Obsidian-style notes vault: a Watcher finds new or changed notes, a Classifier tags them and a Linker connects them, under a supervisor that stops everything when cost, tokens or errors pass a limit. The agents may only add frontmatter tags and a type and append a managed Related section; every write is checked against a byte-exact hash of the note body and logged with its before and after, so it can be reverted unless the owner has edited the note since. A kill switch stops it by hand, and the state stays consistent.</p>
{DIAGRAM}
<section aria-labelledby="what">
<h2 id="what">What you are looking at</h2>
<p>This site replays one recorded run. The site generator ran the repo's own code at build time: {s['ticks_run']} ticks on a <strong>simulated</strong> clock ({s['simulated_hours']:.0f} simulated hours, not a wall-clock day) over a synthetic vault, with the model answers taken from <code>fixtures/recorded.json</code>, which is <strong>hand-written</strong> and contains mistakes on purpose (D-24). No model was called, no API key exists here, and token counts are estimates (characters ÷ 4).</p>
<p><a class="next" href="day.html">Start with the day →</a></p>
</section>"""
    return page("Start", body, href="index.html", index=True)


def tick_row(t: dict[str, Any]) -> str:
    ev = "; ".join(f'{"owner edit" if e["action"] == "user_edit" else "inbox arrival"}: <code>{esc(e["path"])}</code>' for e in t["events"]) or "—"
    w = t["watcher"]
    return (f'<tr id="t-{t["tick"]}"><th scope="row">{t["tick"]}</th><td>{clock_of(t["started_at"])}</td><td>{ev}</td>'
            f'<td>{w.get("new", 0)} / {w.get("changed", 0)}</td><td>{t["notes_classified"]}</td><td>{t["notes_linked"]}</td>'
            f'<td>{t["tags_added"]}</td><td>{t["links_added"]}</td><td>{t["errors"]}</td><td>{t["model_calls"]}</td><td>{money(t["cost_usd"])}</td></tr>')


def page_day(m: Model) -> str:
    ticks = m.day_ticks
    busy = max(ticks, key=lambda t: (t["model_calls"], -t["tick"]))
    quiet = next(t for t in ticks if t["model_calls"] == 0 and not t["events"] and t["errors"] == 0)
    trip_tick = m.spike_summary["stopped_at_tick"]
    normal_at_trip = ticks[trip_tick]
    errs0 = [e for e in m.errors if e["tick"] == busy["tick"]]
    strip = "".join(f'<li class="{"heavy" if t["model_calls"] > 20 else ("some" if t["model_calls"] else "none")}"></li>' for t in ticks)
    tot = {k: sum(t[k] for t in ticks) for k in ("model_calls", "tags_added", "links_added", "errors")}
    body = f"""<h1>The simulated day, tick by tick</h1>
<p class="lede">{len(ticks)} ticks of 15 minutes on a simulated clock starting {esc(ticks[0]["started_at"][:10])} 00:00 UTC. Between ticks the simulation drops {sum(1 for evs in m.events.values() for e in evs if e["action"] == "add")} new notes into <code>inbox/</code> and makes {m.day_summary["owner_body_edits"]} owner edits, as scheduled in <code>fixtures/arrivals.json</code>.</p>
<div class="strip" aria-hidden="true"><ol>{strip}</ol><p><span class="k heavy"></span> busy <span class="k some"></span> one or two calls <span class="k none"></span> quiet</p></div>
<div class="cards">
<section class="card" aria-labelledby="quiet"><h2 id="quiet">A quiet tick: tick {quiet["tick"]}</h2>
<p class="when">simulated {clock_of(quiet["started_at"])} UTC</p>
<p>The Watcher read all {quiet["notes_seen"]} notes and found nothing new or changed, so nothing called a model: {quiet["model_calls"]} calls, {money(quiet["cost_usd"])}. Most of the day looks like this.</p></section>
<section class="card" aria-labelledby="busy"><h2 id="busy">A busy tick: tick {busy["tick"]}</h2>
<p class="when">simulated {clock_of(busy["started_at"])} UTC</p>
<p>The start-up backlog: every one of the {busy["notes_seen"]} notes is new. {busy["notes_classified"]} classified, {busy["notes_linked"]} linked, {busy["tags_added"]} tags and {busy["links_added"]} links added, {busy["model_calls"]} model calls, {money(busy["cost_usd"])} estimated. {busy["errors"]} error{"" if busy["errors"] == 1 else "s"}{": " + esc(errs0[0]["kind"]) + " on <code>" + esc(errs0[0]["path"]) + "</code> (a malformed response written into the recordings on purpose; see the refusal page)" if errs0 else ""}.</p></section>
<section class="card trip" aria-labelledby="trip"><h2 id="trip">The breaker trips: tick {trip_tick}</h2>
<p class="when">simulated {clock_of(m.spike_trip["at"])} UTC, in a second run with a forced cost spike</p>
<p>In the normal day, tick {trip_tick} tags and links one inbox arrival: {normal_at_trip["model_calls"]} model calls, {money(normal_at_trip["cost_usd"])}. In a second simulated run with a cost spike forced from tick 10, tick {trip_tick} makes {m.spike_ticks[trip_tick]["model_calls"]} call costing {money(m.spike_ticks[trip_tick]["cost_usd"])} and the supervisor stops the job: reason <code>{esc(m.spike_trip["reason"])}</code>.</p>
<p><a href="breaker.html">See the trip →</a></p></section>
</div>
<section aria-labelledby="all">
<h2 id="all">All {len(ticks)} ticks</h2>
<p>Totals over the day: {tot["model_calls"]} model calls, {tot["tags_added"]} tags added, {tot["links_added"]} links added, {tot["errors"]} errors, statuses all <code>ok</code>. These reconcile with <code>{DAILY_REPORT}</code> (see <a href="results.html">Results</a>). Cost is estimated from recorded responses (characters ÷ 4), not a bill.</p>
<div class="scroll" role="region" aria-label="Table of all ticks" tabindex="0"><table class="ticks">
<caption>Every tick of the simulated day</caption>
<thead><tr><th scope="col">Tick</th><th scope="col">Simulated time (UTC)</th><th scope="col">Between-tick event</th><th scope="col">Watcher new / changed</th><th scope="col">Classified</th><th scope="col">Linked</th><th scope="col">Tags added</th><th scope="col">Links added</th><th scope="col">Errors</th><th scope="col">Model calls</th><th scope="col">Cost (estimated)</th></tr></thead>
<tbody>{"".join(tick_row(t) for t in ticks)}</tbody></table></div>
{src(DAY_SOURCE)}
</section>
<p><a class="next" href="breaker.html">Next: the breaker trips →</a></p>"""
    return page("The day", body, href="day.html")


def page_breaker(m: Model) -> str:
    s, t = m.spike_summary, m.spike_trip
    k = s["stopped_at_tick"]
    rows = "".join(f'<tr><th scope="row">{r["tick"]}</th><td>{clock_of(r["started_at"])}</td><td><code>{esc(r["status"])}</code></td>'
                   f'<td>{r["model_calls"]}</td><td>{r["input_tokens"] + r["output_tokens"]:,}</td><td>{money(r["cost_usd"])}</td></tr>'
                   for r in m.spike_ticks if r["model_calls"] or r["status"] != "ok" or r["tick"] in (9, 10))
    b = m.burst_summary
    body = f"""<h1>The breaker trips</h1>
<p class="lede">A second simulated run of the same day, with one thing changed: from tick 10, every model call carries {m.spike_extra_tokens:,} extra input tokens (a runaway prompt, injected by <code>FaultInjectingCaller</code>). The daily cap is ${DEFAULT_DAILY_CAP_USD:.2f} (provisional, D-4).</p>
<div class="scroll" role="region" aria-label="Ticks of the cost-spike run" tabindex="0"><table class="ticks">
<caption>Cost-spike run: tick 0, the ticks around the injection, and every tick with a model call until the stop</caption>
<thead><tr><th scope="col">Tick</th><th scope="col">Simulated time (UTC)</th><th scope="col">Status</th><th scope="col">Model calls</th><th scope="col">Tokens (estimated)</th><th scope="col">Cost (estimated)</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p>No model call happens between tick 10 and tick {k}: nothing new arrives. At tick {k} an inbox note arrives, the Classifier makes one spiked call, and the supervisor checks the day's spend right after it.</p>
<section class="callout" aria-labelledby="alert"><h2 id="alert">The supervisor's alert</h2>
<dl class="kv"><dt>Simulated time</dt><dd><code>{esc(t["at"])}</code></dd><dt>Reason</dt><dd><code>{esc(t["reason"])}</code></dd><dt>Detail</dt><dd><code>{esc(t["detail"])}</code></dd></dl>
<p>The alert line goes to a local file (<code>alerts.log</code>) and a G0 measurement event; nothing is sent anywhere. The kill switch is now set in the state table.</p></section>
<h2>What happened next</h2>
<ul class="facts"><li>Model calls in the 3 ticks after the stop: <strong>{s["calls_after_trip"]}</strong></li>
<li>State-table consistency problems: <strong>{s["consistency_problems"]}</strong></li>
<li>Note bodies changed by agents: <strong>{s["bodies_changed_by_agents"]}</strong>; files deleted: <strong>{s["files_deleted"]}</strong></li>
<li>The switch stays set across restarts until the owner runs <code>gardener resume</code>.</li></ul>
<h2>The other breaker: an error burst</h2>
<p>A third simulated run forces every call to fail from tick 0. The supervisor trips <code>{esc(m.burst_trip["reason"])}</code> at tick {b["stopped_at_tick"]}: <code>{esc(m.burst_trip["detail"])}</code>. Failed calls recorded: <strong>{m.burst_errors[0]}</strong> before the stop, <strong>{m.burst_errors[1]}</strong> in the 3 ticks after.</p>
{src("two more simulations run by the site generator at build time, the same as step 2 of <code>gardener demo</code> (<code>simulate --inject cost-spike@10</code> and <code>--inject error-burst@0</code>); covered by <code>tests/test_supervisor.py</code> (<code>test_ac2_cost_spike_trips_and_stops</code>, <code>test_ac3_error_burst_trips_and_stops</code>). The alert's run id is omitted because it ends in a random worker id.")}
<p><a class="next" href="notes/index.html">Next: one note, before and after →</a></p>"""
    return page("Breaker trips", body, href="breaker.html")


FEATURED = {
    "inbox/aphids-on-the-kale.md": "A new inbox note with no frontmatter. The Classifier adds a frontmatter block; the Linker appends the Related section. Every body line is unchanged.",
    "logs/sourdough-starter-log.md": "The owner already wrote their own “## Related” heading with one link. That heading is body, so it is never touched, and the Linker does not repeat the link already there (D-26). The owner also appends a line at tick 25.",
}


def page_notes_index(m: Model) -> str:
    by_path: dict[str, list[dict[str, Any]]] = {}
    for c in m.changes:
        by_path.setdefault(c["path"], []).append(c)
    feat = "".join(f'<li><a href="../{note_page(p)}"><code>{esc(p)}</code></a> {esc(why)}</li>' for p, why in FEATURED.items())
    groups: dict[str, list[str]] = {}
    for p in sorted(by_path):
        groups.setdefault(p.split("/")[0], []).append(p)
    lists = "".join(f'<h3>{esc(g)}/</h3><ul class="cols">' + "".join(
        f'<li><a href="../{note_page(p)}"><code>{esc(p.split("/", 1)[1])}</code></a> <span class="muted">{len(by_path[p])} change{"s" if len(by_path[p]) != 1 else ""}</span></li>'
        for p in ps) + "</ul>" for g, ps in groups.items())
    untouched = sorted(p for p in m.originals if p not in by_path)
    body = f"""<h1>One note, before and after</h1>
<p class="lede">Every agent write is logged with the whole file before and after. Open a note to see each write as a diff: every line is marked with a sign, the word “added” or “removed” for screen readers, and its region — frontmatter, body or Related. The body never changes.</p>
<h2>Start with one of these</h2>
<ul class="featured">{feat}</ul>
<h2>Every note the agents changed ({len(by_path)} notes, {len(m.changes)} logged writes)</h2>
{lists}
<p>Notes with no logged agent write: {", ".join(f"<code>{esc(p)}</code>" for p in untouched) or "none"}.</p>
{src("the <code>changes</code> table (before and after text) of the build-time 96-tick simulation; see <code>docs/DECISIONS.md</code> D-11, D-12, D-17.")}
<p><a class="next" href="../refusal.html">Next: an edit the safety rules stopped →</a></p>"""
    return page("Before and after", body, href="notes/index.html")


def page_note(m: Model, path: str, chs: list[dict[str, Any]]) -> str:
    href = note_page(path)
    parts = []
    for c in chs:
        rows = diff_rows(c["before_text"], c["after_text"])
        tags, new_type, links = added_tags_and_links(c["before_text"], c["after_text"])
        key = f'{c["agent"]}:{path}'
        rec = m.recorded.get(key)
        what = (f'tags added {", ".join(f"<code>{esc(t)}</code>" for t in tags) or "none"}; type {"set to <code>" + esc(new_type) + "</code>" if new_type else "unchanged"}'
                if c["agent"] == "classifier" else f'links added {", ".join(f"<code>{esc(s)}</code>" for s in links) or "none"}')
        parts.append(f"""<section class="change" aria-labelledby="c{c["change_id"]}">
<h2 id="c{c["change_id"]}">{esc(c["agent"].capitalize())} write at tick {c["tick"]} <span class="when">simulated {clock_of(c["at"])} UTC</span></h2>
<p>{what}. Recorded response used (hand-written, <code>fixtures/recorded.json</code> key <code>{esc(key)}</code>): <code>{esc(json.dumps(rec, ensure_ascii=False))}</code></p>
{change_summary(rows, c["before_text"], c["after_text"])}
{diff_table(rows, f"{c['agent']} write at tick {c['tick']} on {path}", "change-diff")}
</section>""")
    owner = [(t, e) for t, evs in sorted(m.events.items()) for e in evs if e["path"] == path]
    owner_html = "".join(
        f'<p class="callout">{"Owner edit" if e["action"] == "user_edit" else "Inbox arrival"} before tick {t} (from <code>fixtures/arrivals.json</code>)'
        + (f': the owner appended <code>{esc(e["append"].strip())}</code>. The next pass re-read the note and logged no new write: the tags, type and links it would add were already there.' if e["action"] == "user_edit" else ": the note was dropped into the vault as shown in the first “before” below.")
        + "</p>" for t, e in owner)
    intro = FEATURED.get(path, "")
    body = f"""<p class="crumb"><a href="index.html">All notes</a></p>
<h1><code>{esc(path)}</code></h1>
{f'<p class="lede">{esc(intro)}</p>' if intro else ""}
{owner_html}
{"".join(parts)}
{src("the <code>changes</code> table of the build-time 96-tick simulation (whole file before and after each write). The note text is synthetic: titles and body lines generated from hobby vocabulary by <code>fixtures/make_fixtures.py</code>, so a body need not match its title.")}"""
    return page(path, body, href=href)


def page_refusal(m: Model) -> str:
    r = m.refusal
    rows = diff_rows(r["before"], r["tampered"])
    rej = m.rejections
    rec = m.recorded
    tag_items = "".join(f'<li><code>{esc(p)}</code>: the Classifier proposed <code>{esc(", ".join(ts))}</code>, which is not in <code>fixtures/taxonomy.json</code>. Dropped before the write and logged as <code>tags_rejected</code>. Recorded response: <code>{esc(json.dumps(rec.get("classifier:" + p), ensure_ascii=False))}</code></li>' for p, ts in rej["tags"])
    link_items = "".join(f'<li><code>{esc(p)}</code>: the Linker proposed <code>{esc(", ".join(ls))}</code>, which is no note in the vault. Dropped and logged as <code>links_rejected</code>. Recorded response: <code>{esc(json.dumps(rec.get("linker:" + p), ensure_ascii=False))}</code></li>' for p, ls in rej["links"])
    type_items = "".join(f'<li><code>{esc(p)}</code>: the note already says <code>type: {esc(old)}</code>; the Classifier suggested <code>{esc(new)}</code>. Recorded as a suggestion, not written (D-12).</li>' for p, old, new in rej["type_kept"])
    err_paths = sorted({e["path"] for e in m.errors})
    err_items = "".join(f'<li><code>{esc(p)}</code>: the recorded Classifier answer is <code>{esc(json.dumps(rec.get("classifier:" + p), ensure_ascii=False))}</code>, which is not JSON. Error at ticks {", ".join(str(e["tick"]) for e in m.errors if e["path"] == p)}; after 3 attempts the note is parked and left exactly as it was (D-21).</li>' for p in err_paths)
    body = f"""<h1>An edit the safety rules stopped</h1>
<p class="lede">The model only proposes. Two layers stand between a proposal and the file: validation drops what is outside the taxonomy or the vault, and the write path refuses any edit that would touch the body.</p>
<section aria-labelledby="hard"><h2 id="hard">The write path refuses a body edit</h2>
<p class="callout"><strong>Constructed for this page.</strong> No recorded response proposes this edit. The site generator takes the recorded run's Classifier write for <code>{esc(r["path"])}</code> and rewrites its title line — the kind of overreach a careless agent might make — then hands it to the real write path, <code>State.write_note</code>, on a fresh copy of the vault. A similar title edit is tested in <code>tests/test_supervisor.py::test_a_safety_violation_trips_and_writes_nothing</code>.</p>
{diff_table(rows, f"Refused edit on {r['path']} (constructed)", "refused-diff")}
<dl class="kv"><dt>Exception raised by the write path</dt><dd><code>SafetyViolation: {esc(r["message"])}</code></dd>
<dt>Problems found by <code>safety.check_change</code></dt><dd>{"; ".join(f"<code>{esc(p)}</code>" for p in r["problems"])}</dd>
<dt>File after the attempt</dt><dd>{"unchanged" if r["file_unchanged"] else "CHANGED"} (SHA-256 <code>{r["sha_after"][:16]}…</code>, before <code>{r["sha_before"][:16]}…</code>)</dd>
<dt>Changes logged</dt><dd>{r["changes_logged"]}</dd></dl>
<p>In a running worker the same refusal also trips the supervisor with reason <code>safety</code> and sets the kill switch.</p></section>
<section aria-labelledby="val"><h2 id="val">Proposals validation dropped during the recorded day</h2>
<p>These happened in the recorded run: each comes from a hand-written recorded response, with its designed mistake (D-24).</p>
<ul class="facts">{tag_items}{link_items}{type_items}{err_items}</ul></section>
{src("the refused edit is run by the site generator at build time; the dropped proposals are the <code>tags_rejected</code>, <code>links_rejected</code> and <code>errors</code> rows of the build-time 96-tick simulation, and match the “Rejected tags”, “rejected links” and “Notes parked” lines of <code>docs/daily-report-simulated.md</code>.")}
<p><a class="next" href="kill-switch.html">Next: the kill switch and a revert →</a></p>"""
    return page("A refusal", body, href="refusal.html")


def page_kill(m: Model) -> str:
    rv = m.revert
    feat = "inbox/aphids-on-the-kale.md"
    restored = feat not in rv["differ"]
    sha = note.sha256(m.originals[feat])
    body = f"""<h1>The kill switch and a revert</h1>
<p class="lede">After the simulated day, the site generator sets the kill switch by hand (as <code>gardener kill</code> does), tries to start the worker, then reverts every agent change of the day (as <code>gardener revert --all</code> does).</p>
<h2>1. The switch is set; the worker refuses to start</h2>
<pre class="out"><code>KillSwitchSet: {esc(m.kill_message)}</code></pre>
<p>The worker checks the switch at start-up, before every tick and before every model call. Only <code>gardener resume</code> clears it.</p>
<h2>2. Revert every agent change, newest first</h2>
<ul class="facts">
<li>Changes reverted: <strong>{rv["reverted"]}</strong></li>
<li>Conflicts, left alone: <strong>{len(rv["conflicts"])}</strong> — {", ".join(f"<code>{esc(c)}</code>" for c in rv["conflicts"])}</li>
<li>Notes byte-identical to how they started (the fixture note, or the arrival as dropped in): <strong>{rv["identical"]} of {rv["total"]}</strong></li>
<li>Notes that differ: {", ".join(f"<code>{esc(p)}</code>" for p in rv["differ"]) or "none"}{f" — exactly the {len(rv['owner_edited'])} notes the owner edited after the agents" if rv["differ"] == rv["owner_edited"] else ""}.</li>
</ul>
<p>Revert only restores a file that still equals the logged “after”. A note the owner typed into after an agent write no longer does, so revert reports a conflict and leaves the owner's work alone (D-17).</p>
<h2>3. One note, restored exactly</h2>
<p><a href="{note_page(feat)}"><code>{esc(feat)}</code></a> after the revert is {"<strong>byte-identical</strong>" if restored else "<strong>NOT identical</strong>"} to the arrival in <code>fixtures/arrivals/aphids-on-the-kale.md</code>: SHA-256 <code>{sha}</code>.</p>
{src("the build-time 96-tick simulation's state table and copy vault, after <code>State.set_killed</code>, a refused <code>Worker</code> start and <code>State.revert()</code>; covered by <code>test_revert_all_restores_the_vault_byte_for_byte</code> and <code>test_revert_skips_a_file_the_owner_edited_since</code>.")}
<p><a class="next" href="results.html">Next: the results →</a></p>"""
    return page("Kill switch and revert", body, href="kill-switch.html")


def parse_table(md: str) -> list[tuple[str, str]]:
    """The first two-column table of a report: (label, value), exactly as written."""
    rows: list[tuple[str, str]] = []
    started = False
    for line in md.splitlines():
        if line.startswith("| ") and line.count("|") == 3:
            label, value = (c.strip() for c in line.strip("|").split("|"))
            if label in ("Figure", "Metric"):
                started = True
                continue
            if started:
                rows.append((label, value))
        elif started and rows:
            break
    return rows


def _fig_table(md: str, source: str, caption: str) -> str:
    trs = "".join(f'<tr><th scope="row">{inline_md(lbl)}</th><td data-source="{source}" data-label="{esc(lbl)}">{inline_md(val)}</td></tr>' for lbl, val in parse_table(md))
    return (f'<div class="scroll" role="region" aria-label="{esc(caption)}" tabindex="0"><table class="figs"><caption>{esc(caption)}</caption>'
            f'<thead><tr><th scope="col">Figure, as the report names it</th><th scope="col">Value</th></tr></thead><tbody>{trs}</tbody></table></div>')


def page_results(m: Model) -> str:
    daily_lines = [ln for ln in m.daily_md.splitlines() if ln.startswith(("Day `", "Rejected tags", "Notes parked", "Cross-check"))]
    body = f"""<h1>Results</h1>
<p class="lede">The figures below are copied from the two committed reports and name them as the reports do. The site build reruns both and stops if either differs by one byte.</p>
<section aria-labelledby="daily"><h2 id="daily">Daily report, 96-tick simulated day</h2>
{_fig_table(m.daily_md, DAILY_REPORT, "Daily report figures")}
<ul class="quoted">{"".join(f'<li data-source="{DAILY_REPORT}">{inline_md(ln)}</li>' for ln in daily_lines)}</ul>
{src(f"<code>{DAILY_REPORT}</code>, regenerated and compared byte for byte by the site build (which the test suite runs); CI regenerates it too. Tokens and cost are estimated from hand-written recorded responses (characters ÷ 4), not a model's usage or a bill.")}
</section>
<section aria-labelledby="quality"><h2 id="quality">Quality against the hand-labeled sample</h2>
{_fig_table(m.quality_md, QUALITY_REPORT, "Quality report figures")}
{src(f"<code>{QUALITY_REPORT}</code>, regenerated and compared byte for byte by the site build (which the test suite runs); CI regenerates it too. These numbers describe the designed mistakes in the hand-written recorded responses (D-24), scored against <code>fixtures/labels.json</code>; they are not a measurement of any model.")}
</section>
<section aria-labelledby="not-verified"><h2 id="not-verified">Not verified</h2>
<p>From <code>NEXT.md</code> (2026-11-24 entry), with “you” changed to “the owner”:</p>
<blockquote data-source="NEXT.md"><p>{inline_md(m.next_not_verified)}</p></blockquote>
<p>And for this demo site:</p>
<ul class="facts">{"".join(f"<li>{inline_md(x)}</li>" for x in DEMO_NOT_VERIFIED)}</ul>
</section>
<p><a class="next" href="index.html">Back to the start</a> · <a href="{REPO_URL}">Read the code</a></p>"""
    return page("Results", body, href="results.html")


STYLE = """:root{color-scheme:light dark;--bg:#f6f3ea;--ink:#1d2a1f;--muted:#4a5a4c;--accent:#2f5d3a;--line:#b9b19a;--panel:#ece7d8;
--add-bg:#e3efdc;--add-ink:#1d4a26;--del-bg:#f5e1dc;--del-ink:#7a2618;--warn-bg:#fff1c9;--warn-ink:#4d3800;--g0-bg:#2f5d3a;--g0-ink:#ffffff}
@media (prefers-color-scheme:dark){:root{--bg:#141a15;--ink:#e8e4d8;--muted:#b5bfb2;--accent:#9fd3a8;--line:#4a584c;--panel:#1f2720;
--add-bg:#1e3322;--add-ink:#c4ecc9;--del-bg:#3d1f1a;--del-ink:#f6c7bd;--warn-bg:#3a2f10;--warn-ink:#f7e3a6;--g0-bg:#9fd3a8;--g0-ink:#141a15}}
*{box-sizing:border-box}
html{font-size:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:1rem/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
h1,h2,h3{font-family:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;line-height:1.25;font-weight:600}
h1{font-size:2rem;margin:.5rem 0 1rem}h2{font-size:1.4rem;margin:2rem 0 .6rem}h3{font-size:1.1rem;margin:1.2rem 0 .4rem}
a{color:var(--accent);text-underline-offset:.15em}
a:focus-visible,[tabindex]:focus-visible{outline:3px solid var(--accent);outline-offset:2px;border-radius:2px}
code,pre{font-family:ui-monospace,"SF Mono",Menlo,Consolas,monospace;font-size:.9em}
p code,li code,dd code,h1 code,blockquote code{overflow-wrap:anywhere}
.skip{position:absolute;left:-9999px;top:0;background:var(--ink);color:var(--bg);padding:.5rem 1rem}
.skip:focus{left:1rem;z-index:10;color:var(--bg)}
header.site,main,footer.site{max-width:62rem;margin:0 auto;padding:0 1.25rem}
header.site{border-bottom:2px solid var(--line);padding-top:1rem}
.brand{margin:0;font-family:"Iowan Old Style",Georgia,serif;font-size:1.25rem;font-weight:600}
.brand a{color:var(--ink);text-decoration:none}.brand span{color:var(--muted);font-size:.9rem}
nav ol{list-style:none;padding:0;margin:.6rem 0;display:flex;flex-wrap:wrap;gap:.25rem 1rem}
nav a{display:inline-block;padding:.2rem 0}
nav a[aria-current=page]{color:var(--ink);font-weight:700;text-decoration-thickness:3px}
.replay{background:var(--warn-bg);color:var(--warn-ink);border-left:6px solid var(--warn-ink);padding:.6rem .9rem;margin:.6rem 0 1rem;font-size:.95rem}
.replay a{color:var(--warn-ink)}
main{padding-bottom:3rem}
.lede{font-size:1.15rem;max-width:44rem}
.src{color:var(--muted);font-size:.9rem;border-top:1px dashed var(--line);padding-top:.5rem;margin-top:1rem}
.src span{font-weight:700}
.muted{color:var(--muted)}
.next{font-weight:700}
.diagram{margin:1.5rem 0;display:grid;gap:1rem;grid-template-columns:minmax(0,1fr)}
@media (min-width:56rem){.diagram{grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);align-items:start}}
.diagram svg{width:100%;height:auto;max-width:640px}
@media (max-width:30rem){.diagram svg{display:none}}
.diagram rect{fill:var(--panel);stroke:var(--line);stroke-width:1.5}
.diagram rect.strong{stroke:var(--accent);stroke-width:3}
.diagram text{fill:var(--ink);font:15px system-ui,sans-serif}
.diagram text.h{font-weight:700;font-size:17px}
.diagram line{stroke:var(--ink);stroke-width:2}
.diagram .arrowhead{fill:var(--ink)}
.diagram .side rect{fill:var(--bg);stroke:var(--ink);stroke-dasharray:6 4}
.diagram .g0 rect{fill:var(--g0-bg);stroke:none}
.diagram .g0 rect+text{fill:var(--g0-ink);font-weight:700;font-size:13px}
.diagram .g0 text{fill:var(--ink);font-size:13px}
.flow-text{padding-left:1.2rem;margin:0}.flow-text li{margin:.4rem 0}
.g0tag{background:var(--g0-bg);color:var(--g0-ink);border-radius:1rem;padding:0 .45rem;font-size:.85em;font-weight:700;white-space:nowrap}
.cards{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(16rem,1fr));margin:1.5rem 0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:.6rem;padding:0 1rem .5rem}
.card.trip{border:3px solid var(--del-ink)}
.card h2{font-size:1.2rem;margin-top:1rem}
.when{color:var(--muted);font-size:.9rem;font-weight:400;margin:0}
h2 .when{display:block;font-family:system-ui,sans-serif}
.strip ol{list-style:none;display:flex;padding:0;margin:1rem 0 .3rem;height:2.2rem;border:1px solid var(--line)}
.strip li{flex:1;border-right:1px solid var(--bg)}
.strip p{font-size:.85rem;color:var(--muted);margin:0}
.heavy{background:var(--ink)}.some{background:var(--accent)}.none{background:var(--panel)}
.k{display:inline-block;width:.9rem;height:.9rem;border:1px solid var(--line);vertical-align:middle;margin-left:.6rem}
.scroll{overflow-x:auto;margin:1rem 0;border:1px solid var(--line);border-radius:.4rem}
table{border-collapse:collapse;width:100%;font-size:.92rem}
caption{text-align:left;font-weight:700;padding:.5rem .6rem}
th,td{border-top:1px solid var(--line);padding:.35rem .6rem;text-align:left;vertical-align:top}
thead th{background:var(--panel)}
table.ticks td,table.ticks th{white-space:nowrap}
table.diff td{padding:.1rem .5rem}
table.diff .tx code{white-space:pre-wrap;word-break:break-word}
table.diff .ln{color:var(--muted);text-align:right;width:3rem}
table.diff .mk{font-weight:700;width:2.5rem;text-align:center}
table.diff .rg{font-size:.82rem;width:6.5rem}
tr.add{background:var(--add-bg);color:var(--add-ink)}tr.add .ln{color:var(--add-ink)}
tr.del{background:var(--del-bg);color:var(--del-ink)}tr.del .ln{color:var(--del-ink)}
tr.add .rg,tr.del .rg{font-weight:700}
tr.add .mk,tr.del .mk{border-left:5px solid currentColor}
.facts li,.featured li,.quoted li{margin:.35rem 0}
.callout{background:var(--panel);border-left:6px solid var(--accent);padding:.6rem .9rem}
.kv{display:grid;grid-template-columns:minmax(8rem,14rem) minmax(0,1fr);gap:.3rem 1rem}
.kv dt{font-weight:700}.kv dd{margin:0;word-break:break-word}
@media (max-width:40rem){.kv{grid-template-columns:minmax(0,1fr)}.kv dd{margin-bottom:.5rem}}
pre.out{background:var(--panel);border:1px solid var(--line);padding:.8rem;white-space:pre-wrap;word-break:break-word}
blockquote{margin:1rem 0;padding:.4rem 1rem;border-left:6px solid var(--line);background:var(--panel)}
.cols{columns:18rem;padding-left:1.2rem}
.crumb{margin:1rem 0 0}
footer.site{border-top:2px solid var(--line);padding-top:1rem;padding-bottom:2rem;color:var(--muted);font-size:.92rem}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);clip-path:inset(50%);white-space:nowrap}
"""


def _check_replaceable(out: Path) -> None:
    """A build replaces its output folder, so it may only be new, empty or an earlier build (D-60)."""
    if not out.exists() or (out.is_dir() and not any(out.iterdir())):
        return
    idx = out / "index.html"
    if not (idx.is_file() and "Generated by <code>gardener demo-site</code>" in idx.read_text(encoding="utf-8", errors="replace")):
        raise SiteBuildError(f"{out} exists and is not an earlier demo build; choose an empty or new folder")


def render(m: Model, out: Path) -> list[str]:
    files: dict[str, str] = {
        "index.html": page_index(m), "day.html": page_day(m), "breaker.html": page_breaker(m), "notes/index.html": page_notes_index(m),
        "refusal.html": page_refusal(m), "kill-switch.html": page_kill(m), "results.html": page_results(m), "style.css": STYLE,
        "robots.txt": ROBOTS_TXT,
    }
    by_path: dict[str, list[dict[str, Any]]] = {}
    for c in m.changes:
        by_path.setdefault(c["path"], []).append(c)
    for p, chs in sorted(by_path.items()):
        files[note_page(p)] = page_note(m, p, chs)
    if out.exists():
        shutil.rmtree(out)
    for rel, text in sorted(files.items()):
        f = out / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")
    return sorted(files)


def build_site(out: Path, work: Path | None = None) -> tuple[Model, list[str]]:
    """Run the recorded simulations in `work` (a new temp dir by default) and write the site to `out`."""
    _check_replaceable(out)
    with _clean_environment():
        tmp = Path(tempfile.mkdtemp(prefix="gardener-site-")) if work is None else work
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            m = collect(tmp)
        finally:
            if work is None:
                shutil.rmtree(tmp, ignore_errors=True)
    return m, render(m, out)
