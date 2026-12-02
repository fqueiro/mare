"""Test native charts in Chromium, Firefox and WebKit (Safari's engine) on the owner's machine.

    uv run --group charts python scripts/test_charts.py [scenes or folders...] [--out DIR]

Draws each scene with the site's own code in the chart harness (built by
scripts/build_chart_harness.py) in all three engines, at phone and desk widths,
in both languages, and reports what mare_charts.check reports. With no paths it
tests the reference charts in analysis/charts/fixtures: run after any change to
the drawing code (build_chart_harness.py runs it). The weekly routine runs it on
a draft's charts before the approval email and again before publishing.

The analyst can only test in Chromium inside the sealed environment, so a
problem found here in Firefox or WebKit alone is the drawing code's, not the
scene's: the report says so, and the exit status is 3 for those (2 is a
command-line error), 1 for any other error. The scenes are data and the harness is the site's own code, so
nothing written by an agent runs here.

The browsers run in a Windows job held below normal priority (headless browsers
otherwise raise their own graphics process and take the machine's cores).
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis" / "charts"))
from mare_charts.check import ENGINES, check  # the repository's own library

FIXTURES = ROOT / "analysis" / "charts" / "fixtures"
OUT = Path.home() / ".local" / "share" / "mare" / "chart-test"
LOWPRIO = Path.home() / "Dropbox" / "claude" / "lowprio.py"


def cap_priority() -> None:
    if sys.platform != "win32":
        return
    if not LOWPRIO.is_file():
        sys.exit(f"{LOWPRIO} is missing: the browsers must run capped below normal priority")
    sys.path.insert(0, str(LOWPRIO.parent))
    import lowprio

    lowprio.cap()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", type=Path)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--shots", action="store_true", help="also take the pictures (from Chromium)")
    a = ap.parse_args()
    cap_priority()
    paths = a.paths or [FIXTURES]
    problems = check([str(p) for p in paths], a.out, shots=a.shots, engines=ENGINES)
    errors = [x for x in problems if x["level"] == "error"]
    def keys(x):
        return x["chart"], x.get("width"), x.get("lang"), x["what"], x.get("text")

    in_chromium = {keys(x) for x in errors if x.get("engine") in ("chromium", None)}
    elsewhere = [x for x in errors if x.get("engine") not in ("chromium", None) and keys(x) not in in_chromium]
    if elsewhere:
        print(f"\n{len(elsewhere)} errors appear outside Chromium only: the drawing code's, not the scenes' "
              f"({', '.join(sorted({x['engine'] for x in elsewhere}))}).")
    if len(errors) > len(elsewhere):
        return 1
    return 3 if elsewhere else 0


if __name__ == "__main__":
    sys.exit(main())
