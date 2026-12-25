# PRD — Vault Gardener recorded-replay web demo (`demo-live`)

2026-12-24 · Shane LaBounty (owner) · built unattended on branch `demo-live` (D-44..). **Not deployed.**

## At a glance

| | |
|---|---|
| **Who it is for** | A hiring manager for an applied-AI or marketing-ops role who has five minutes and no terminal. They want to see, without installing anything, that an always-on agent job can be left alone: what it touched, what it refused, and how it stops. |
| **What was decided and left out** | A static site generated from the recorded simulation by a new command, `gardener demo-site --out site/` (D-45): no server code, no JavaScript, no new runtime dependency, any static host. Built on the host from the repo, `site/` not committed (D-46). Left out: any live model call, any free-text input, any real vault, any form, any analytics, any deployment (Shane's hand step, `docs/DEPLOY.md`). |
| **The complete journey** | Landing (three sentences, a diagram of new note → supervisor → workers → safety check → logged change, with the kill switch, revert and the G0 checks marked) → the simulated day as a timeline (a quiet tick, a busy tick, the tick where a circuit breaker trips) → one note before and after as a diff that shows only frontmatter and the Related section changed → a refusal: an edit the safety rules stopped, and why → the kill switch and a revert restoring a note byte for byte → results: the two committed reports' figures, each cited, and the "not verified" list. |
| **Why someone comes back in week three** | It is the reference page for the claim. Every number on it is regenerated from the repo on each build and the build fails if the committed reports drift, so the page stays true as the project moves; a reviewer can come back to one note's diff or the breaker tick and find it unchanged and still sourced. |
| **Design** | Plain paper-and-ink pages with a garden-green accent, a serif for headings and a monospace diff. Light and dark follow the system setting. The diff marks every line with a sign, a word ("added", "removed") and its region (frontmatter, body, Related), so nothing depends on colour. |

## Problem

The project is a command-line tool. Its proof (`gardener demo`, two committed reports, the test suite) needs a laptop with `uv`. A reviewer without one sees a README.

## In scope

- `gardener demo-site --out DIR`: runs the recorded 96-tick simulated day, a forced cost-spike day, a forced error-burst day, the quality run, a kill-switch refusal, a revert, and one constructed safety refusal, all in a temporary folder, then writes static HTML, one stylesheet and `robots.txt`.
- The build stops with an error unless its fresh daily report and quality report are byte-identical to `docs/daily-report-simulated.md` and `docs/quality-report.md`.
- Pages: `index.html`, `day.html`, `breaker.html`, `notes/index.html` + one page per changed note, `refusal.html`, `kill-switch.html`, `results.html`.
- `render.yaml` (one free static site, auto-deploy off, security headers) and `docs/DEPLOY.md` (hand steps, rollback). Not deployed.
- Tests, screenshots under `docs/demo/`, README "Live demo" section, five-minute walk-through in `docs/DEMO.md`.

## Out of scope

Live model calls, an API key, any server, any input a visitor can type, any real note, analytics, third-party fonts or scripts, a custom domain, changing agent behaviour, safety rules, fixtures, rubrics, recorded responses or expected values.

## Acceptance

1. Every page says it is a recorded replay of a simulated day on a synthetic vault with hand-written recorded responses and no live model; nothing implies a 24-hour wall-clock run.
2. Every figure on the results page is copied from a committed report and names it; timeline totals reconcile with the daily report.
3. Every note diff shown changes only frontmatter and the Related section (`safety.check_change` returns no problems and the body hash is equal).
4. No page shows agent output that is not in `fixtures/recorded.json`.
5. Two builds are byte-identical; every internal link resolves.
6. No script, no form, no external resource; a Content-Security-Policy meta tag on every page and the same policy plus `frame-ancestors 'none'` as a host header; `robots.txt` allows only the landing page.
7. Semantic HTML, skip link, visible focus, WCAG AA contrast (checked by computation in a test) in light and dark, readable at 375 px wide.
8. The CI steps still pass and both reports are still reproduced byte for byte.

## Risks

- **A reader takes the replay for a live system.** Mitigation: the label on every page, the word "simulated" next to every clock time, the not-verified list on the results page.
- **Numbers drift from the reports.** Mitigation: the build refuses to write a site if the fresh reports differ from the committed ones; tests compare page figures with the files.
- **The host's build environment differs** (Python, `uv`, network to fetch the G0 pin). Not verified: no Render build has been run. Fallback in `docs/DEPLOY.md`.
- **Render blueprint keys.** The Render docs could not be fetched from the build session; `render.yaml` follows the keys in Shane's working Handhold blueprint (D-48). Check in the dashboard after creating the site.
