# NEXT

## 2026-12-30 — pre-merge review of PR #4 (branch `demo-live`, unmerged, **not deployed**)

Reviewed: the whole diff by a fresh review agent, then fixed here. No secret, wrong figure or blocking defect was found.

**Fixed:**
- The Results page said "has not been deployed", which a host build would have published as a false statement. It is now dated (D-58).
- `gardener demo-site --out DIR` deleted any existing folder without asking. It now refuses one that is not new, empty or an earlier build (D-60).
- The landing page misstated when error burst and failure share are checked, and the error-burst "0 calls after" could only ever read 0. Both corrected (D-59).
- Eight new test cases: the full replay banner, both drift guards, breaker and kill-switch figures, the folder guard, and no `G5_*` or `G0_DB_PATH` leak. The `render.yaml` test now also covers branch, previews and plan. No existing assertion, fixture, recording or report changed.

**Gate (local, `ci.yml` steps):** `uv sync --frozen` exit 0 · `ruff check .` exit 0 · `mypy` exit 0, 18 files · `pytest` exit 0, **112 passed** · 96-tick simulation and quality run exit 0, both reports byte-identical to the committed ones · 75 pages in Chromium at 390 and 1280 px, light and dark: no console messages, off-site requests or page overflow. CI: see the PR.

**Open (optional, only if you host it):** `render.yaml` installs `uv` without a version pin, and uses `pullRequestPreviewsEnabled`, which may be an older spelling. `docs/DEPLOY.md` step 3 has you check previews are off.

**Not verified:** any Render build; Safari, Firefox, a screen reader; the 2026-12-24 and 2026-11-24 lists below still stand.

**You:**
1. Merge PR #4 if you agree. It deploys nothing.
2. Only if you want it public: follow `docs/DEPLOY.md`.

## 2026-12-24 — recorded-replay web demo (branch `demo-live`, one draft PR, unmerged, **not deployed**)

Go: Shane in chat, 2026-12-24 ("G1 + G5 demos") (D-44). Built unattended. Nothing is hosted; no account, service, domain, environment value or secret was created.

**Built:**
- `gardener demo-site --out site/` (`src/vault_gardener/site.py`): a static site of 75 pages generated from the recorded simulation, with no JavaScript, no forms, no external resources and no new dependency (D-45). Journey: landing + diagram → the 96-tick simulated day (quiet tick 3, busy tick 0, breaker tick 18 from the forced cost-spike run, D-49) → each of the 68 changed notes' writes as before/after diffs → a refusal (one labelled, constructed body edit refused by the real write path, plus the day's real validation drops, D-50) → kill switch + revert of the whole day (130 reverted, 6 conflicts on the 3 owner-edited notes, D-52) → results quoted from the two committed reports, with the not-verified list. The build refuses to write a site if its fresh reports differ from the committed ones by one byte.
- `tests/test_demo_site.py` (12 tests): two builds byte-identical; results figures equal the cited report rows; timeline totals reconcile; every diff touches only frontmatter/Related; no agent output outside `fixtures/recorded.json`; internal links resolve; label, CSP, no script/form/style attribute on every page; robots.txt; WCAG AA contrast by computation, light and dark; render.yaml headers.
- `render.yaml` (static site, `autoDeployTrigger: "off"`, headers, no env values; D-47, D-48), `docs/DEPLOY.md`, `docs/prds/PRD-demo-live.md`, screenshots in `docs/demo/`, README "Live demo" section, five-minute web walk-through in `docs/DEMO.md` (13 stops kept), D-44..D-57.
- Independent review (fresh agent, no build context): 0 wrong figures; 2 must-fix (this entry; D-44 wording) and 9 should-fix, all fixed or answered in the PR body.

**Gate (local, final tree, `G0_DB_PATH` unset):** `uv sync --frozen` exit 0 · `ruff check .` All checks passed! · `mypy` no issues in 18 source files · `pytest` 104 passed · 96-tick simulate exit 0, report byte-identical to `docs/daily-report-simulated.md` · quality exit 0, byte-identical to `docs/quality-report.md` · `gardener demo` "Demo passed." · `demo-site` built twice, 77 files byte-identical · all 75 pages opened in Chromium at 375 px, light and dark: no console error, no failed request, no horizontal overflow; first Tab reaches the skip link. CI on the PR: see the PR.

**Cost:** no model call, $0 model spend. Tokens of this build session: not measured (no figure available to the session).

**Not verified:** no Render build has ever run (the docs could not be fetched; blueprint keys copied from the Handhold blueprint); not deployed; Chromium only, no Safari/Firefox/screen reader; the D-43 traceback is still there (fixing it changes an existing test, D-54); everything in the 2026-11-24 list below still stands.

**You:**
1. Read the draft PR and open the site locally: `uv run gardener demo-site --out site && python3 -m http.server -d site 8000`.
2. Click through the five-minute walk-through in `docs/DEMO.md` (not yet clicked through by you).
3. If you want it public: merge, then follow `docs/DEPLOY.md` (create the static site from `render.yaml`, confirm Auto-Deploy is Off, smoke test).
4. ~~Decide D-48 (`autoDeployTrigger` vs `autoDeploy: false`) if Render complains.~~ Closed 2026-12-30: the key is documented (D-58).

## 2026-11-24 — pre-live portfolio pack, docs only (branch `portfolio-pack/2026-11-24`, draft PR, unmerged)

**Not deployed.** Nothing here is live, hosted or launched. Docs only: no code, test, fixture, config, CI or generated report changed.

**Done:**
- `docs/DEMO.md` — "At a glance" block + 13-stop local walk-through, each stop with its evidence.
- Exec brief "G5·C Vault Gardener in Brief" (Claude Docs, private): https://claude.ai/artifact/XsLgc72QmmhhhXnv3kd5RL — kept, updated in place (as-of date, gate line, wrong "D-41" cost reference → D-37); not shared (D-40).
- `docs/LINKEDIN_DRAFTS.md` — two drafts (D-25/D-34, D-24), drafted, unposted (D-42).
- `docs/DECISIONS.md` — D-37 cost note (build and running cost not measured; $0 model spend; caps listed as limits), D-38..D-43 judgment calls.
- `docs/RELEASE_NOTES.md` — "Not deployed — portfolio pack 2026-11-24".

**Verified, and how:** on the branch before any doc commit (tree = `main` `6e1f87c`, `G0_DB_PATH` unset), the `ci.yml` steps: `uv sync --frozen` exit 0 · `uv run ruff check .` exit 0 · `uv run mypy` exit 0 (17 files) · `uv run pytest` exit 0, 92 passed · 96-tick simulation exit 0, report byte-identical to `docs/daily-report-simulated.md` · quality exit 0, byte-identical to `docs/quality-report.md`. Also `uv run gardener demo` exit 0 ("Demo passed."), and a CLI walk-through (`copy-fixture`, refused run on the fixture, `run --ticks 2 --sim-clock`, `status`, `report`, `kill`, refused run while killed, `revert --all`, `resume`) with the exit codes recorded in `docs/DEMO.md`. Every commit SHA in the release notes checked against `main` with git. CI on the PR: see the PR's "Gate results".

**Not verified:** a real 24-hour wall-clock run; any live model call (real tokens, cost, quality); `AgentSdkCaller`; dropping a note into a running loop by hand; any real vault; any deployment. DEMO.md: 11 of 13 stops fully verified; stops 9 (wall-clock loop) and 10 (note dropped by hand) not yet clicked through by you.

**Found, not fixed (needs a code or out-of-scope change, D-43):** `gardener run` on the fixture vault prints a raw `NotACopyVault` traceback instead of a one-line refusal; README still says "D-1..D-26".

**You:**
1. Review the draft PR (docs only). It is held: do not merge until you have read it.
2. Click through `docs/DEMO.md`, especially stops 9 and 10.
3. Read the brief (link above); it stays private unless you share it.
4. Edit the two LinkedIn drafts into your own words before posting either.
5. Decide whether to deploy at all. Before that: the open items in D-36 and the provisional D-1, D-4, D-5, D-6, D-10.

## 2026-11-23 — owner decisions built (branch `review-fixes/2026-11-22`, PR #2 still draft, unmerged)

Shane approved the review's recommendations. Built, each with tests first:
- `0ebf8d6` **D-33** `gardener resume` starts a fresh error-burst window (old errors kept, no longer counted).
- `428e0d1` **D-34** failure-share trip: ≥ 80% of at least 3 attempts failed in 60 min → `failure_rate`. A forced outage from tick 10 now trips (it never did, D-25); the normal recorded day still has 0 trips.
- `8afcacf` **D-35** uniform CRLF and BOM notes are edited in their own form (BOM and `\r\n` kept, body hashed as on disk, revert byte-exact; safety refuses a line-ending/BOM change). Mixed endings and unreadable frontmatter stay `unsupported`. The two review tests for skip-only behaviour were replaced by stronger ones; a mixed-endings test keeps the skip guarantee.
- `d6d342d` decisions D-33..D-36.

**Gate (local, head `d6d342d`, `G0_DB_PATH` unset):** ruff All checks passed! · mypy no issues in 17 files · pytest 92 passed · simulate and quality reports identical to the committed ones · **CI:** push and pull_request runs on `d6d342d`: success.

**Still open (D-36):** copy-vault guard is a marker file (needs your real vault root path to also refuse it); filename-stem collisions; provisional D-1, D-4, D-5, D-6, D-10. Merge stays yours.

## 2026-11-22 — overnight review of merged PR #1 (branch `review-fixes/2026-11-22`, draft PR "G5·C: review fixes (2026-11-22)")

**Review** (fresh review agent on the merged PR #1 diff + PRD/backlog/decisions): **2 must-fix, 7 should-fix, 1 nit**, plus owner calls. Every README and report number reproduced (145 calls, 68 / 79 / 203 / 3 errors, 144,796 est. tokens, $0.0156; 0.9375 / 0.9091 / 0.95 / 0.9661, 17/20; spike trips at tick 18). Fixtures look synthetic (generated filler, "(fictional title)", no emails/URLs/phones/real names). G0 pinned by SHA, not copied; no secrets; no skipped tests; live calls need `--live` and a key.

**Fixed (9, each with a failing test first; D-27..D-31):**
- `0ce71e1` M1 notes are read as bytes; a CRLF note is `unsupported` and left byte-identical (was silently converted to LF, with every body-hash check passing on the converted text).
- `7b541bf` M2 frontmatter that is not valid YAML (or tags/type of an odd shape) → `unsupported`; owner tags were being replaced.
- `22ae605` S5 a note starting with a UTF-8 BOM → `unsupported` (was given a second frontmatter block).
- `1f6c2d1` S3 tags that would not read back as themselves (`#garden`, `null`, `yes`) are quoted; one such owner tag used to trip the whole job.
- `72cbd3b` S4 top-level frontmatter comments and blank lines survive a tags/type rewrite.
- `667dac3` S6 lease renewed after a slow model call; a lost lease is a conflict, not a crash; a crashed tick is recorded `crashed`, not `ok`.
- `5384585` S7 the file is re-checked after fsync, right before the rename; an owner save in that window wins (change aborted).
- `4a98584` S8 a kill switch set during a model call stops that call's write.
- `02525f8` S9 a half-written change overtaken by an owner edit is `superseded`, so the note is no longer stuck "busy".

Simulated daily report and quality report are byte-identical before and after every fix (no number moved). Tests 77 → 87.

**Left (nit, D-32):** `test_ac5_…` fails if `G0_DB_PATH` is exported in your shell (module-scoped fixture runs before env cleanup); CI doesn't set it.

**Decisions for Shane:**
1. CRLF / BOM notes: skip (now) or support (write frontmatter in the file's own line ending, keep the BOM). *Recommend support* before any vault edited on Windows; skip is safe meanwhile (D-27).
2. Error-burst count is not reset by `resume`: the first error after a resume can re-trip if older errors are still in the 60-min window. *Recommend* reset the window at resume.
3. A full API outage never trips the supervisor in steady state (notes are parked after 3 attempts, D-25). *Recommend* an alert when most calls in a window fail, not only on a count.
4. The copy-vault guard is a marker file; `touch .gardener-copy` in a live vault defeats it. Decide if that is enough before PRD decision 1 (a copy of the real Lab vault). *Recommend* also refusing a vault path under your real vault root.
5. Linking is by filename stem; two notes with one stem in different folders collide in the catalog (not in the fixtures, not reproduced).
6. Still provisional: D-1, D-4 (placeholder caps from estimated tokens), D-5 (Linker write vs suggest), D-6, D-10.

**Gate (local, 2026-11-22, head `332a1ab`, `G0_DB_PATH` unset):** `uv sync --frozen` ok · `uv run ruff check .` All checks passed! · `uv run mypy` Success: no issues found in 17 source files · `uv run pytest` 87 passed · `gardener simulate --ticks 96` exit 0, report identical to `docs/daily-report-simulated.md` · `gardener quality` exit 0, identical to `docs/quality-report.md`. **CI:** run 4 (push, `332a1ab`): success.

**Not verified:** still no live model call and no real 24-hour wall-clock run; the S7 fix narrows the owner-save window to the instant before `os.replace` but cannot close it on a plain filesystem; lease renewal was tested with a simulated slow clock, not a real slow SDK call or a sleeping laptop; `unsupported` notes are not listed in the daily report (see `gardener status` / the state table).

State (2026-11-04): PRD only (`docs/prd.md`, v0.1). No code, no git repo yet.

Next: owner creates the repo if wanted, then pastes `KICKOFF.md` into Claude Code. The session plans first and stops for review.

Order: G1 -> G0 (shared layer) -> G2 -> G3 -> G4 -> G5 (see ../README.md). If G0 isn't built when this starts, use stubs with the same contract shape.

## 2026-11-21 — G5·C built unattended (branch `build/g5c`, draft PR)

**State:** G5·C (Python 3.12 + Claude Agent SDK worker) is built end to end on a **synthetic vault** and the **recorded model path**, attached to G0 at `6f5e605`. G5·B (n8n) was not built (D-2; owner's hand build). Nothing is merged; no API key was used; no model was called ($0); nothing touched a real vault.

**Done** (backlog C1–C12, `docs/BACKLOG.md`): safety invariants with tests first (body hash, frontmatter limits, copy-vault guard); synthetic fixture vault (63 notes, 6 arrivals, 3 owner edits, taxonomy, 20-note labeled sample, hand-written recorded responses with designed mistakes); SQLite state table with row leases, compare-and-swap writes and a two-phase before/after change log; Watcher, Classifier, Linker (`--suggest-only` too); supervisor (daily cost cap, token budget, error burst, safety trips, kill switch, alert log); 15-minute loop on an injectable clock; OpenTelemetry traces to a local JSONL file; `gardener simulate / report / quality / revert / kill / resume / status / demo`; CI workflow (lint, typecheck, tests, 96-tick simulation, quality report). Gate results: see the PR's "Gate results" section.

**Provisional decisions for Shane** (`docs/DECISIONS.md`): D-1 synthetic vault; D-4 daily cap $0.05 / 440,000 tokens (3× the recorded day's *estimated* cost — a placeholder until a measured day); D-5 Linker writes (vs suggest-only); D-6 synthetic taxonomy; D-10 Haiku 5.5 for both agents.

**Not verified:** no real 24-hour wall-clock run (AC1 is a 96-tick simulation); no live model call, so real tokens, cost and tagging/linking quality are unmeasured (the quality figures describe designed fixture mistakes); `AgentSdkCaller` has never run; G0's price table has no Haiku long-prompt (>100K) tier, so a giant runaway prompt would be under-priced (the cap still trips, just later); lease takeover after expiry mid-write is covered by CAS but not by a test that kills a writer mid-write.

**Next / You:**
1. Review the draft PR and the provisional decisions (D-1, D-4, D-5, D-6, D-10); say which to change. Decide Linker **write vs `--suggest-only`** (D-5) before any non-synthetic vault.
2. Real 24-hour run on the copy vault (wall clock, recorded model, no key needed): `uv run gardener copy-fixture ~/gardener/vault && uv run gardener run --vault ~/gardener/vault --state ~/gardener/state` — leave it a day, then `uv run gardener report --state ~/gardener/state` and `uv run gardener status --vault ~/gardener/vault --state ~/gardener/state`. (Arrivals are not scheduled in a wall-clock run; drop a note in `~/gardener/vault/inbox/` by hand to see it picked up — it needs a recorded response or `--live`.)
3. For real numbers: put `ANTHROPIC_API_KEY` in a gitignored `.env`, export it, and run one measured day with `--live` on the copy vault (63 notes ≈ 125 calls on the first tick). Keep the $0.05 default cap or raise it explicitly with `--daily-cap-usd`; G0's $10 per-run cap and the track's $10 build cap still apply. Then reset `RECORDED_DAY_*` / defaults in `config.py` from the measured day (D-4).
4. Build G5·B in n8n by hand from `docs/prd.md` (Schedule Trigger 15 min → Watcher/Classifier/Linker sub-workflows on one state table; separate supervisor workflow).
5. Decide whether ever to point it at a **copy of the real Lab vault** (PRD decision 1). The worker only runs on a folder with a `.gardener-copy` marker; a copy of the real vault must never be committed to this public repo.
6. Merge the PR yourself when satisfied (no one else will); tag G0 `v0.1.0` if you want the pin moved off the SHA.
