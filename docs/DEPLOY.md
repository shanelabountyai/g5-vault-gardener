# Deploying the recorded-replay demo — Shane's hand steps

**Not deployed.** Nothing in this repo is hosted. These are the steps to put the static demo (`gardener demo-site`) on Render's free static hosting, if and when you decide to. No account, service, domain, environment value or secret was created by the build session.

What gets deployed: plain HTML, one stylesheet and `robots.txt`, built on Render from `main` by `render.yaml`. No server code, no JavaScript, no API key, no environment values. The build runs the recorded simulation (no model call) and refuses to write a site if the fresh reports differ from `docs/daily-report-simulated.md` or `docs/quality-report.md`.

## Before you start

1. Merge the `demo-live` draft PR into `main` (the blueprint builds `main`).
2. Build and look at it locally once: `uv run gardener demo-site --out site && python3 -m http.server -d site 8000`, then open http://127.0.0.1:8000/.

## Steps

1. **You:** In the Render dashboard, **New → Blueprint**, pick `shanelabountyai/g5-vault-gardener`, branch `main`. Render reads `render.yaml` and proposes one static site, `vault-gardener-demo`. No environment values are asked for; if any are, stop: the blueprint has none.
2. **You:** Apply. The first build runs: `pip install uv && uv sync --frozen --no-dev && uv run --frozen --no-dev gardener demo-site --out site`. It needs network access to PyPI and to GitHub for the pinned G0 dependency (public repo). Expect it to print `wrote 77 files (75 pages) to site`.
3. **You:** Open the service's **Settings** and confirm **Auto-Deploy** is **Off** and pull-request previews are off. (`render.yaml` sets `autoDeployTrigger: "off"`, which [Render's Blueprint spec](https://render.com/docs/blueprint-spec) documents; confirmed 2026-12-30.) If it shows On, set it to Off by hand.
4. **You:** Smoke test the `.onrender.com` URL:
   - `/` shows "An agent job built to be left alone" and the yellow **Recorded replay** label.
   - Click through all six journey links; each page loads with styling.
   - `/robots.txt` shows `Allow: /$`, `Allow: /index.html`, `Allow: /style.css`, `Disallow: /`.
   - Response headers (browser dev tools, Network tab, or `curl -sI <url>`): `Content-Security-Policy` ending in `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.
   - The browser console shows no CSP violation.
5. **You (optional):** custom domain. Settings → Custom Domains → add e.g. `gardener.<your-domain>`, add the CNAME Render shows at your DNS provider, wait for the certificate. The `Strict-Transport-Security` header is one year without `includeSubDomains`, so it covers only that host.

6. **You:** After the site is up, README's "Web demo (…not yet deployed)" section and `docs/DEMO.md`'s "Not deployed" lines are out of date. Update them in the next pull request. The Results page needs no change: its deployment note is dated (D-58).

To publish a later change: merge to `main`, then **Manual Deploy → Deploy latest commit** (auto-deploy is off on purpose).

## If the host build fails

The usual causes are no `pip` in the build image or no Python 3.12. Options, in order:
- Change the build command to install uv with its installer: `curl -LsSf https://astral.sh/uv/install.sh | sh && ~/.local/bin/uv sync --frozen --no-dev && ~/.local/bin/uv run --frozen --no-dev gardener demo-site --out site`.
- Or build locally and publish the files: run `uv run gardener demo-site --out site`, commit `site/` to a separate branch with `git add -f site` (it is gitignored on `main`, D-46), and point the static site at that branch with build command `true` and publish path `./site`.

## Rollback

- **A bad deploy:** Render dashboard → the service → **Events** → pick the last good deploy → **Rollback**. (From memory, not checked against Render's docs in the build session; if your plan shows no Rollback for a static site, revert the commit on `main` and Manual Deploy.)
- **Take it down entirely:** Settings → **Suspend** (keeps the config) or **Delete** the service. Nothing else depends on it; the repo is unaffected.
- **A bad change on `main`:** revert the commit in git, then Manual Deploy. Because auto-deploy is off, a bad merge never goes out by itself.
