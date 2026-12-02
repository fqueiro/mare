"""Read a page that only renders with JavaScript, from inside the sealed runner.

    {python} -m mare_browser <url> <out prefix> [--wait SECONDS]

Writes <out prefix>.html (the rendered page) and <out prefix>.txt (its visible
text), and prints the title and the text's length. Installed in the runner's
tools environment (analysis/runner/README.md) as site-packages/mare_browser.py.

Inside Claude Code's sandbox the network is reached only through its proxy, whose
address in HTTPS_PROXY carries a username and password that Chromium will not take
inside the address, so they are passed as Playwright's separate fields. Chromium
runs with its own sandbox off (--no-sandbox): the Claude sandbox and the separate
WSL distribution contain it, and its sandbox cannot nest inside theirs. Firefox
does not start there at all.
"""

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def proxy() -> dict | None:
    raw = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if not raw:
        return None
    u = urlsplit(raw)
    return {"server": f"{u.scheme}://{u.hostname}:{u.port}", "username": u.username or "", "password": u.password or ""}


def render(url: str, wait: float = 60) -> tuple[str, str, str]:
    """(title, html, text) of the page once its network has settled, or after `wait` seconds."""
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--no-zygote"], proxy=proxy())
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=wait * 1000)
            try:
                page.wait_for_load_state("networkidle", timeout=wait * 1000)
            except Exception:
                print("the page kept loading; saving what rendered", file=sys.stderr)
            return page.title(), page.content(), page.inner_text("body")
        finally:
            browser.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("out", type=Path, help="prefix of the .html and .txt files written")
    ap.add_argument("--wait", type=float, default=60, help="seconds to wait for the page (default 60)")
    a = ap.parse_args()
    if not a.url.startswith("https://"):
        sys.exit("only https pages")
    title, html, text = render(a.url, a.wait)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.with_suffix(".html").write_text(html, encoding="utf-8")
    a.out.with_suffix(".txt").write_text(text, encoding="utf-8")
    print(f"title: {title}\ntext: {len(text)} characters\nwrote {a.out.with_suffix('.html')} and {a.out.with_suffix('.txt')}")


if __name__ == "__main__":
    main()
