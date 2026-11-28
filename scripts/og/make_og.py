"""Render the images shown when a link to Maré is shared, and the icons a phone uses.

    uv run --with playwright python -X utf8 scripts/og/make_og.py ~/.local/share/mare/build/site/node_modules

The argument is a site/node_modules folder that build_local.py has installed: the
fonts come from its @fontsource-variable packages, the ones the site ships. The
script draws og.html, beside it, in headless Edge and writes

    site/public/og/og-pt.png, og-en.png   1200 x 630, the share images
    site/public/apple-touch-icon.png      180 x 180, the home-screen icon
    site/public/favicon-32.png            32 x 32, site/public/favicon.svg as a PNG

It raises if a font fails to load, if an image comes out at the wrong size, or if
a share image is over 300 KB. Run it again after changing og.html, favicon.svg or
the tagline in site/src/lib/i18n.ts, whose text og.html repeats.

Edge runs inside a job capped at below-normal priority (lowprio, in the owner's
Claude folder): headless Edge otherwise raises its graphics process above normal
and takes most of the cores while it draws.
"""

import argparse
import struct
import sys
from pathlib import Path
from urllib.parse import quote

LOWPRIO = Path.home() / "Dropbox" / "claude"
if not (LOWPRIO / "lowprio.py").exists():
    sys.exit(f"{LOWPRIO / 'lowprio.py'} is missing: it caps the headless browser's priority")
sys.path.insert(0, str(LOWPRIO))
import lowprio

lowprio.cap()

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PUBLIC = ROOT / "site" / "public"
TEMPLATE = HERE / "og.html"
FAVICON = PUBLIC / "favicon.svg"
OG_MAX_BYTES = 300_000
# The font files og.html loads, relative to node_modules/@fontsource-variable.
FONT_FILES = [
    "fraunces/files/fraunces-latin-full-normal.woff2",
    "fraunces/files/fraunces-latin-full-italic.woff2",
    "geist-mono/files/geist-mono-latin-wght-normal.woff2",
]


def png_size(data: bytes) -> tuple[int, int]:
    """Width and height from a PNG's header."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not a PNG")
    return struct.unpack(">II", data[16:24])


def check(name: str, data: bytes, size: tuple[int, int], max_bytes: int | None = None) -> None:
    got = png_size(data)
    if got != size:
        raise RuntimeError(f"{name}: {got[0]} x {got[1]}, expected {size[0]} x {size[1]}")
    if max_bytes is not None and len(data) > max_bytes:
        raise RuntimeError(f"{name}: {len(data):,} bytes, over the {max_bytes:,} limit")


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    w, h = png_size(data)
    print(f"{path.relative_to(ROOT)}  {w} x {h}  {len(data) / 1000:.0f} KB")


def render(page, url: str, size: tuple[int, int], template=True, transparent=False) -> bytes:
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(url)
    if template:
        # og.html rejects window.ogReady, and so this call raises, when a font
        # fails to load or the query string is wrong.
        if page.evaluate("typeof window.ogReady") != "object":
            raise RuntimeError(f"{TEMPLATE.name} did not start: no window.ogReady")
        page.evaluate("window.ogReady")
    clip = {"x": 0, "y": 0, "width": size[0], "height": size[1]}
    return page.screenshot(clip=clip, omit_background=transparent)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("node_modules", type=Path, help="a node_modules folder from build_local.py")
    a = ap.parse_args()
    fonts = a.node_modules.expanduser().resolve() / "@fontsource-variable"
    missing = [f for f in FONT_FILES if not (fonts / f).is_file()]
    if missing:
        sys.exit(
            f"{fonts} lacks {', '.join(missing)}: "
            "give a node_modules folder that build_local.py has installed"
        )
    for f in (TEMPLATE, FAVICON):
        if not f.is_file():
            sys.exit(f"{f} is missing")

    page_url = TEMPLATE.as_uri()
    fonts_url = quote(fonts.as_uri(), safe="")
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(device_scale_factor=1)
        for lang in ("pt", "en"):
            png = render(page, f"{page_url}?view=og&lang={lang}&fonts={fonts_url}", (1200, 630))
            check(f"og-{lang}.png", png, (1200, 630), OG_MAX_BYTES)
            write(PUBLIC / "og" / f"og-{lang}.png", png)
        png = render(page, f"{page_url}?view=touch", (180, 180))
        check("apple-touch-icon.png", png, (180, 180))
        write(PUBLIC / "apple-touch-icon.png", png)
        # favicon.svg has a viewBox and no width or height, so it fills the
        # viewport; its corners outside the rounded square stay transparent.
        png = render(page, FAVICON.as_uri(), (32, 32), template=False, transparent=True)
        check("favicon-32.png", png, (32, 32))
        write(PUBLIC / "favicon-32.png", png)
        browser.close()


if __name__ == "__main__":
    main()
