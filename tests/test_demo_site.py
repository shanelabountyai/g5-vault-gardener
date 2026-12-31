"""The static recorded-replay demo site (`gardener demo-site`, D-44..D-57).

Built twice per test module. Checks: two builds are byte-identical; every figure on the results page is the value the
cited committed report gives for that label; every note diff changes only frontmatter and the Related section; no page
shows agent output that is not in fixtures/recorded.json; internal links resolve; the pages carry the replay label,
a CSP and no script, form or external resource; robots.txt allows only the landing page; colours meet WCAG AA.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag

import pytest

from vault_gardener import note, safety
from vault_gardener import site as site_mod
from vault_gardener.cli import main
from vault_gardener.config import RECORDED_FILE, REPO_DIR
from vault_gardener.site import CSP, ROBOTS_TXT, STYLE, Model, SiteBuildError, added_tags_and_links, build_site, diff_rows, parse_table


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, Model]:
    a, b = tmp_path_factory.mktemp("site-a"), tmp_path_factory.mktemp("site-b")
    model, _ = build_site(a / "site")
    build_site(b / "site")
    return a / "site", b / "site", model


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _pages(root: Path) -> dict[str, str]:
    return {k: v.decode("utf-8") for k, v in _files(root).items() if k.endswith(".html")}


class _Collect(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []
        self.ids: set[str] = set()
        self.tags: list[str] = []
        self.figs: list[tuple[str, str]] = []
        self._fig: tuple[str, str] | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        d = dict(attrs)
        self.tags.append(tag)
        for k in ("href", "src"):
            if d.get(k):
                self.refs.append(d[k] or "")
        if d.get("id"):
            self.ids.add(d["id"] or "")
        if tag == "td" and d.get("data-label"):
            self._fig, self._buf = (d.get("data-source") or "", d["data-label"] or ""), []

    def handle_data(self, data: str) -> None:
        if self._fig is not None:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._fig is not None:
            self.figs.append((self._fig[0] + "|" + self._fig[1], "".join(self._buf)))
            self._fig = None


def _parse(text: str) -> _Collect:
    c = _Collect()
    c.feed(text)
    return c


def test_two_builds_are_byte_identical(built: tuple[Path, Path, Model]) -> None:
    a, b, _ = built
    fa, fb = _files(a), _files(b)
    assert sorted(fa) == sorted(fb)
    assert [k for k in fa if fa[k] != fb[k]] == []
    assert len([k for k in fa if k.endswith(".html")]) >= 8


def test_cli_builds_the_site(tmp_path: Path) -> None:
    assert main(["demo-site", "--out", str(tmp_path / "site")]) == 0
    assert (tmp_path / "site" / "index.html").is_file() and (tmp_path / "site" / "robots.txt").is_file()


def test_every_results_figure_matches_its_cited_report(built: tuple[Path, Path, Model]) -> None:
    root, _, _ = built
    c = _parse((root / "results.html").read_text(encoding="utf-8"))
    assert len(c.figs) >= 15
    sources = {"docs/daily-report-simulated.md", "docs/quality-report.md"}
    for key, shown in c.figs:
        source, label = key.split("|", 1)
        assert source in sources
        table = dict(parse_table((REPO_DIR / source).read_text(encoding="utf-8")))
        expected = re.sub(r"`([^`]+)`", r"\1", table[label])  # backticks render as <code>
        assert shown == expected, (source, label)
    labels = {k.split("|", 1)[1] for k, _ in c.figs}
    for must in ("Notes processed (distinct notes classified or linked)", "Links added", "Errors", "Model calls", "Tag precision",
                 "Tag recall", "Type accuracy", "Link precision"):
        assert must in labels


def test_timeline_totals_reconcile_with_the_daily_report(built: tuple[Path, Path, Model]) -> None:
    _, _, m = built
    table = dict(parse_table((REPO_DIR / "docs/daily-report-simulated.md").read_text(encoding="utf-8")))
    ticks = m.day_ticks
    assert len(ticks) == 96 and {t["status"] for t in ticks} == {"ok"}
    assert str(sum(t["links_added"] for t in ticks)) == table["Links added"]
    assert str(sum(t["tags_added"] for t in ticks)) == table["Tags added"]
    assert str(sum(t["model_calls"] for t in ticks)) == table["Model calls"]
    assert table["Errors"].startswith(f"{sum(t['errors'] for t in ticks)} ")


def test_every_note_diff_touches_only_frontmatter_and_related(built: tuple[Path, Path, Model]) -> None:
    root, _, m = built
    assert m.changes
    for c in m.changes:
        assert safety.check_change(c["before_text"], c["after_text"]) == []
        assert note.body_hash(c["before_text"]) == note.body_hash(c["after_text"])
        changed = [r for r in diff_rows(c["before_text"], c["after_text"]) if r["op"] != "same"]
        assert changed and all(r["region"] in ("frontmatter", "related") for r in changed), c["path"]
    # And in the HTML: every added/removed row of a change diff is marked frontmatter or related.
    rows = 0
    for name, text in _pages(root).items():
        for table in re.findall(r'<table class="diff change-diff">.*?</table>', text, re.S):
            for region in re.findall(r'data-op="(?:add|del)" data-region="([a-z]+)"', table):
                rows += 1
                assert region in ("frontmatter", "related"), name
    assert rows > 0


def test_the_refusal_page_shows_a_real_refused_body_edit(built: tuple[Path, Path, Model]) -> None:
    root, _, m = built
    r = m.refusal
    assert "body changed" in r["problems"] and r["file_unchanged"] and r["changes_logged"] == 0
    text = (root / "refusal.html").read_text(encoding="utf-8")
    assert "Constructed for this page." in text
    refused = re.search(r'<table class="diff refused-diff">.*?</table>', text, re.S)
    assert refused and 'data-region="body"' in refused.group(0)


def test_no_agent_output_that_is_not_in_the_recordings(built: tuple[Path, Path, Model]) -> None:
    root, _, m = built
    rec = json.loads(RECORDED_FILE.read_text(encoding="utf-8"))["responses"]
    for c in m.changes:
        tags, new_type, links = added_tags_and_links(c["before_text"], c["after_text"])
        r = rec[f'{c["agent"]}:{c["path"]}']
        if c["agent"] == "classifier":
            assert set(tags) <= set(r["tags"]) and (new_type is None or new_type == r["type"]) and not links
        else:
            assert set(links) <= set(r["related"]) and not tags and new_type is None
    for p, ts in m.rejections["tags"]:
        assert set(ts) <= set(rec[f"classifier:{p}"]["tags"])
    for p, ls in m.rejections["links"]:
        assert set(ls) <= set(rec[f"linker:{p}"]["related"])
    # Every "Recorded response used" shown on a page is exactly the recording for that key.
    shown = 0
    for text in _pages(root).values():
        for key, raw in re.findall(r"key <code>([a-z]+:[^<]+)</code>\): <code>([^<]+)</code>", text):
            shown += 1
            assert json.loads(raw.replace("&quot;", '"').replace("&#x27;", "'")) == rec[key]
    assert shown == len(m.changes)


def test_internal_links_resolve(built: tuple[Path, Path, Model]) -> None:
    root, _, _ = built
    pages = _pages(root)
    ids = {name: _parse(text).ids for name, text in pages.items()}
    for name, text in pages.items():
        for ref in _parse(text).refs:
            if ref.startswith("https://github.com/shanelabountyai/g5-vault-gardener"):
                continue
            assert not re.match(r"^[a-z]+:", ref), (name, ref)  # no other external or data: reference
            target, frag = urldefrag(ref)
            dest = (root / name).parent / target if target else root / name
            dest = dest.resolve()
            assert dest.is_file(), (name, ref)
            if frag:
                assert frag in ids[dest.relative_to(root.resolve()).as_posix()], (name, ref)


def test_every_page_is_labelled_and_locked_down(built: tuple[Path, Path, Model]) -> None:
    root, _, _ = built
    for name, text in _pages(root).items():
        c = _parse(text)
        assert "Recorded replay." in text and "simulated clock, not 24 wall-clock hours" in text and "No model was called." in text, name
        assert f'<meta http-equiv="Content-Security-Policy" content="{CSP}">' in text, name
        assert "script" not in c.tags and "form" not in c.tags and "iframe" not in c.tags and "img" not in c.tags, name
        assert " style=" not in text and "<style" not in text, name  # style-src 'self' allows only style.css
        assert "Built by Shane LaBounty, Lab Intelligence" in text, name
        assert ('<meta name="robots" content="noindex">' in text) == (name != "index.html"), name
        assert re.search(r"\b(?:launched|in production|deployed to)\b", text, re.I) is None, name
    assert (root / "robots.txt").read_text(encoding="utf-8") == ROBOTS_TXT
    assert ROBOTS_TXT.splitlines() == ["User-agent: *", "Allow: /$", "Allow: /index.html", "Allow: /style.css", "Disallow: /"]


BANNER = ("Recorded replay. A simulated 96-tick day (15-minute ticks on a simulated clock, not 24 wall-clock hours) on a synthetic vault "
          "of made-up notes, answered by hand-written recorded responses. No model was called. Nothing here is live. What is not verified")


def _text(html_: str) -> str:
    from html import unescape

    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", html_))).strip()


def test_every_page_carries_the_whole_replay_banner(built: tuple[Path, Path, Model]) -> None:
    root, _, _ = built
    for name, text in _pages(root).items():
        m = re.search(r'<p class="replay">(.*?)</p>', text, re.S)
        assert m and _text(m.group(1)) == BANNER, name
    assert "No recorded response proposes this edit." in (root / "refusal.html").read_text(encoding="utf-8")


def test_the_deployment_note_stays_true_after_a_deploy(built: tuple[Path, Path, Model]) -> None:
    """The host publishes this page, so it may only say what was true on a stated date (D-58)."""
    root, _, _ = built
    text = _text((root / "results.html").read_text(encoding="utf-8"))
    assert "As of 2026-12-30, this site had not been deployed" in text
    assert "has not been deployed" not in text and "has not been run on Render" not in text


def test_the_supervisor_text_matches_when_each_limit_is_checked(built: tuple[Path, Path, Model]) -> None:
    """supervisor.py: cost and tokens around a call, error burst in record_error, failure share at the end of a tick."""
    root, _, _ = built
    text = _text((root / "index.html").read_text(encoding="utf-8"))
    assert "Before and after every model call: daily cost and token budget. On each error: error burst. At the end of each tick: failure share." in text
    assert "Before and after every model call: daily cost and token budget, error burst, failure share" not in text


def test_breaker_and_kill_switch_figures_come_from_the_runs(built: tuple[Path, Path, Model]) -> None:
    root, _, m = built
    breaker = _text((root / "breaker.html").read_text(encoding="utf-8"))
    assert f"The daily cap is ${site_mod.DEFAULT_DAILY_CAP_USD:.2f}" in breaker
    assert f"Model calls in the 3 ticks after the stop: {m.spike_summary['calls_after_trip']}" in breaker
    # A forced failure raises before the caller counts it, so the evidence is the errors table, not a call count (D-59).
    assert m.burst_errors == (5, 0)
    assert "Failed calls recorded: 5 before the stop, 0 in the 3 ticks after" in breaker
    kill = _text((root / "kill-switch.html").read_text(encoding="utf-8"))
    rv = m.revert
    assert rv["reverted"] + len(rv["conflicts"]) == len(m.changes)
    assert f"Changes reverted: {rv['reverted']} " in kill and f"Conflicts, left alone: {len(rv['conflicts'])} " in kill
    assert f"{rv['identical']} of {rv['total']}" in kill
    refusal = _text((root / "refusal.html").read_text(encoding="utf-8"))
    r = m.refusal
    assert r["sha_after"] == r["sha_before"] == note.sha256(m.originals[r["path"]])
    assert f"unchanged (SHA-256 {r['sha_after'][:16]}…, before {r['sha_before'][:16]}…)" in refusal
    day = (root / "day.html").read_text(encoding="utf-8")
    for t in m.day_ticks:
        row = re.search(rf'<tr id="t-{t["tick"]}">(.*?)</tr>', day, re.S)
        assert row and row.group(1).endswith(f'<td>{t["model_calls"]}</td><td>${t["cost_usd"]:.6f}</td>'), t["tick"]


@pytest.mark.parametrize("which", ["DAILY_REPORT", "QUALITY_REPORT"])
def test_a_drifted_report_stops_the_build(which: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    drifted = tmp_path / "report.md"
    drifted.write_text((REPO_DIR / getattr(site_mod, which)).read_text(encoding="utf-8") + "\n", encoding="utf-8")
    monkeypatch.setattr(site_mod, which, str(drifted))
    with pytest.raises(SiteBuildError, match="differs from"):
        build_site(tmp_path / "site")
    assert not (tmp_path / "site").exists()


def test_refuses_to_replace_a_folder_that_is_not_an_earlier_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_simulation(work: Path) -> Model:
        raise AssertionError("the folder must be checked before anything runs")

    monkeypatch.setattr(site_mod, "collect", no_simulation)
    (tmp_path / "keep.txt").write_text("not a demo", encoding="utf-8")
    assert main(["demo-site", "--out", str(tmp_path)]) == 2
    assert (tmp_path / "keep.txt").read_text(encoding="utf-8") == "not a demo"


def test_an_earlier_build_is_replaced_and_the_environment_does_not_leak_in(
    built: tuple[Path, Path, Model], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Over an earlier build, with G0_DB_PATH and a G5_* limit set, the output is the same bytes and both are restored."""
    import os
    import shutil

    root, _, _ = built
    out = tmp_path / "site"
    shutil.copytree(root, out)
    (out / "stale.html").write_text("old", encoding="utf-8")
    monkeypatch.setenv("G0_DB_PATH", str(tmp_path / "shared-g0.sqlite"))
    monkeypatch.setenv("G5_DAILY_CAP_USD", "0.15")
    build_site(out)
    assert _files(out) == _files(root)
    assert not (tmp_path / "shared-g0.sqlite").exists()
    assert os.environ["G5_DAILY_CAP_USD"] == "0.15" and os.environ["G0_DB_PATH"].endswith("shared-g0.sqlite")


def _lum(hex_: str) -> float:
    rgb = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_colour_pairs_meet_wcag_aa(scheme: str) -> None:
    block = STYLE.split("@media (prefers-color-scheme:dark)")[1] if scheme == "dark" else STYLE.split("@media")[0]
    v: dict[str, Any] = dict(re.findall(r"--([a-z0-9-]+):(#[0-9a-f]{6})", block))
    pairs = [("ink", "bg"), ("muted", "bg"), ("accent", "bg"), ("ink", "panel"), ("muted", "panel"), ("accent", "panel"),
             ("add-ink", "add-bg"), ("del-ink", "del-bg"), ("warn-ink", "warn-bg"), ("g0-ink", "g0-bg"), ("bg", "ink")]
    for fg, bg in pairs:
        assert _ratio(v[fg], v[bg]) >= 4.5, (scheme, fg, bg, round(_ratio(v[fg], v[bg]), 2))
    # Non-text UI (diff row edge, focus ring) against the page: at least 3:1.
    assert _ratio(v["accent"], v["bg"]) >= 3 and _ratio(v["del-ink"], v["bg"]) >= 3


def test_render_blueprint_is_static_manual_and_sends_the_headers() -> None:
    import yaml

    doc = yaml.safe_load((REPO_DIR / "render.yaml").read_text(encoding="utf-8"))
    (svc,) = doc["services"]
    assert svc["runtime"] == "static" and svc["staticPublishPath"] == "./site" and svc["autoDeployTrigger"] == "off"
    assert "gardener demo-site --out site" in svc["buildCommand"] and "envVars" not in svc
    assert svc["branch"] == "main" and svc["pullRequestPreviewsEnabled"] is False and "plan" not in svc and "previews" not in svc
    headers = {h["name"]: h["value"] for h in svc["headers"] if h["path"] == "/*"}
    assert headers["Content-Security-Policy"] == CSP + "; frame-ancestors 'none'"
    assert headers["X-Content-Type-Options"] == "nosniff" and headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
