"""Build the chart harness and install it, with the chart library, in the sealed runner.

    uv run python scripts/build_chart_harness.py [--no-install]

The harness (site/harness) is the site's own scene renderer, label layout,
styles, fonts and base maps on a page shaped like an analysis's column. The
legibility test (analysis/charts/mare_charts, `check`) opens it in a headless
browser to measure every chart at phone and desk widths, and takes the approval
email's pictures from it, so both see exactly what readers will.

It is built with Vite in the build mirror outside Dropbox (as scripts/build_local.py
builds the site), into ~/.local/share/mare/chart-harness, and then copied, with
the Python library, into the sealed runner's tools environment
(analysis/runner/README.md): the harness to /home/runner/chart-harness, the
library to the environment's site-packages. The runner reads both, never writes
them. Run it again after any change to lib/scene.ts, scripts/scene.ts,
styles/scene.css, the base maps or the library: before installing, it draws the
reference charts (analysis/charts/fixtures) in Chromium, Firefox and WebKit
(scripts/test_charts.py) and installs nothing if any fails.
"""

import argparse
import hashlib
import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_local import BUILD, OUT, ROOT, mirror, run

HARNESS = OUT / "chart-harness"
LIBRARY = ROOT / "analysis" / "charts" / "mare_charts"
DISTRO = "mare-sandbox"
RUNNER_HARNESS = "/home/runner/chart-harness"
SITE_PACKAGES = "/home/runner/venv/lib/python3.12/site-packages"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def build() -> None:
    site = BUILD / "site"
    mirror(ROOT / "site", site)
    lock = hashlib.sha256((site / "package-lock.json").read_bytes()).hexdigest()
    stamp = site / "node_modules" / ".lock-sha256"
    if not stamp.exists() or stamp.read_text() != lock:
        run("npm ci --no-audit --no-fund", site)
        stamp.write_text(lock)
    run("npx vite build --config harness/vite.config.mjs", site, os.environ | {"HARNESS_OUT": str(HARNESS)})
    if not (HARNESS / "index.html").exists():
        sys.exit(f"the build wrote no {HARNESS / 'index.html'}")
    print(f"built: {HARNESS}")


MAPS = ROOT / "site" / "src" / "data" / "maps"


def tar_of(folder: Path, prefix: str, extra: list[tuple[Path, str]] = ()) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for p in sorted(folder.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                tar.add(p, arcname=f"{prefix}/{p.relative_to(folder).as_posix()}")
        for p, arc in extra:
            tar.add(p, arcname=arc)
    return buf.getvalue()


def wsl(script: str, data: bytes, user: str = "runner") -> None:
    r = subprocess.run(["wsl", "-d", DISTRO, "-u", user, "--", "/bin/sh", "-ec", script], input=data,
                       capture_output=True, creationflags=NO_WINDOW, check=False)
    if r.returncode:
        sys.exit(f"installing in {DISTRO} failed: {r.stderr.decode('utf-8', 'replace')[-800:]}")


def install() -> None:
    # The harness, read-only for the runner; the library, into its tools environment.
    wsl(f"rm -rf {RUNNER_HARNESS} && mkdir -p {RUNNER_HARNESS} && tar -C {RUNNER_HARNESS} --strip-components=1 -xf - "
        f"&& chmod -R a-w {RUNNER_HARNESS}", tar_of(HARNESS, "h"), user="root")
    # The base maps go with the library (mare_charts/maps), which reads their regions.
    maps = sorted(MAPS.glob("*.json")) if MAPS.is_dir() else []
    wsl(f"rm -rf {SITE_PACKAGES}/mare_charts && tar -C {SITE_PACKAGES} -xf - && chmod -R a-w {SITE_PACKAGES}/mare_charts",
        tar_of(LIBRARY, "mare_charts", [(m, f"mare_charts/maps/{m.name}") for m in maps]
               + [(LIBRARY.parent / "README.md", "mare_charts/README.md")]), user="root")
    print(f"installed in {DISTRO}: {RUNNER_HARNESS}, {SITE_PACKAGES}/mare_charts with {len(maps)} base maps")


def test() -> None:
    """The reference charts in Chromium, Firefox and WebKit (scripts/test_charts.py)."""
    r = subprocess.run(["uv", "run", "--group", "charts", "python", str(ROOT / "scripts" / "test_charts.py")], cwd=ROOT,
                       check=False)
    if r.returncode:
        sys.exit(f"the chart test failed (exit {r.returncode}): see ~/.local/share/mare/chart-test/report.txt")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-install", action="store_true", help="build only")
    ap.add_argument("--no-test", action="store_true", help="skip the three-engine test of the reference charts")
    a = ap.parse_args()
    build()
    if not a.no_test:
        test()
    if not a.no_install:
        install()


if __name__ == "__main__":
    main()
