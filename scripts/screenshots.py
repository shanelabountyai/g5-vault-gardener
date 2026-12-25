"""Screenshots of the built demo site for docs/demo/ (D-51). Not part of the package or CI.

Usage (after `uv run gardener demo-site --out site`):
    python3 scripts/screenshots.py site docs/demo

Needs Playwright for Python with a Chromium it can launch (preinstalled in the build session; do not run
`playwright install` there). Serves the site on 127.0.0.1 with Python's http.server so the CSP's 'self' applies as it
would on a host, and fails if the browser reports a CSP violation or a failed request.
"""

from __future__ import annotations

import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

SHOTS = [
    # (file name, page, element to scroll to or None, viewport, colour scheme)
    ("landing.png", "index.html", None, {"width": 1280, "height": 900}, "light"),
    ("note-diff.png", "notes/inbox--aphids-on-the-kale.html", "section.change:nth-of-type(2)", {"width": 1280, "height": 1000}, "light"),
    ("breaker-tick.png", "breaker.html", None, {"width": 1280, "height": 1100}, "light"),
    ("landing-phone-dark.png", "index.html", None, {"width": 390, "height": 844}, "dark"),
]


def main(site: Path, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/"
    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, page_path, selector, viewport, scheme in SHOTS:
            ctx = browser.new_context(viewport=viewport, device_scale_factor=2, color_scheme=scheme)  # type: ignore[arg-type]
            page = ctx.new_page()
            page.on("console", lambda m: problems.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
            page.on("requestfailed", lambda r: problems.append(f"failed: {r.url}"))
            resp = page.goto(base + page_path)
            if resp is None or resp.status != 200:
                problems.append(f"{page_path}: HTTP {resp.status if resp else 'none'}")
            if selector:
                page.locator(selector).first.scroll_into_view_if_needed()
                page.locator(selector).first.screenshot(path=str(out / name))
            else:
                page.screenshot(path=str(out / name))
            ctx.close()
        browser.close()
    httpd.shutdown()
    for pr in problems:
        print(pr, file=sys.stderr)
    print(f"wrote {len(SHOTS)} screenshots to {out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
