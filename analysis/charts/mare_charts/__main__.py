"""python -m mare_charts guide
python -m mare_charts check <files or folders> [--out DIR] [--no-shots] [--engines chromium,firefox,webkit]
python -m mare_charts preview <scene.json> <out.png> [--width 390] [--lang pt] [--theme light]"""

import argparse
import sys
from pathlib import Path


def guide() -> str:
    """The analyst's guide: the copy installed with the library, or the repository's."""
    here = Path(__file__).resolve().parent
    for p in (here / "README.md", here.parent / "README.md"):
        if p.is_file():
            return p.read_text(encoding="utf-8")
    raise FileNotFoundError("the guide (README.md) is neither beside the library nor in analysis/charts")

from .check import WIDTHS, check, preview


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m mare_charts", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("guide", help="print the guide to the format and the library")
    c = sub.add_parser("check", help="the legibility test: errors make the exit status 1")
    c.add_argument("paths", nargs="+")
    c.add_argument("--out")
    c.add_argument("--no-shots", action="store_true")
    c.add_argument("--widths", default=",".join(map(str, WIDTHS)))
    c.add_argument("--engines", default="chromium", help="comma-separated: chromium, firefox, webkit (default chromium)")
    p = sub.add_parser("preview", help="one picture of one chart")
    p.add_argument("scene")
    p.add_argument("png")
    p.add_argument("--width", type=int, default=390)
    p.add_argument("--lang", default="pt", choices=["pt", "en"])
    p.add_argument("--theme", default="light", choices=["light", "dark"])
    a = ap.parse_args()
    if a.cmd == "guide":
        sys.stdout.reconfigure(encoding="utf-8")
        print(guide())
        return 0
    if a.cmd == "check":
        probs = check(a.paths, a.out, widths=tuple(int(w) for w in a.widths.split(",")), shots=not a.no_shots,
                      engines=tuple(a.engines.split(",")))
        return 1 if any(x["level"] == "error" for x in probs) else 0
    preview(a.scene, a.png, a.width, a.lang, a.theme)
    return 0


if __name__ == "__main__":
    sys.exit(main())
