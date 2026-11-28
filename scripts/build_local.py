"""Build the site on this machine, outside Dropbox.

    uv run python scripts/build_local.py [--data DIR]

Mirrors tracking.toml and site/ (without node_modules, dist and .astro) to
~/.local/share/mare/build, installs the pinned packages there whenever
package-lock.json has changed, and builds with MARE_DATA_DIR set to the data
folder (default ~/.local/share/mare/data, a checkout of the data branch). The
result is in ~/.local/share/mare/build/site/dist; `npx astro preview` there
serves it at http://localhost:4321/mare/.

npm and Astro never run inside Dropbox: npm replaces a junctioned
node_modules with a real folder, which Dropbox then uploads and locks. The
published site is built by GitHub Actions from the repository, not by this.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path.home() / ".local" / "share" / "mare"
BUILD = OUT / "build"
SKIP = {"node_modules", "dist", ".astro"}


def mirror(src: Path, dst: Path) -> None:
    """Make dst a copy of src, skipping tool folders; files are copied only when they differ."""
    dst.mkdir(parents=True, exist_ok=True)
    wanted = set()
    for p in src.iterdir():
        if p.name in SKIP:
            continue
        wanted.add(p.name)
        q = dst / p.name
        if p.is_dir():
            mirror(p, q)
        elif not q.exists() or q.stat().st_size != p.stat().st_size or q.read_bytes() != p.read_bytes():
            shutil.copy2(p, q)
    for q in dst.iterdir():
        if q.name not in wanted and q.name not in SKIP:
            shutil.rmtree(q) if q.is_dir() else q.unlink()


def run(cmd: str, cwd: Path, env: dict | None = None) -> None:
    print(f"$ {cmd}", flush=True)
    r = subprocess.run(cmd, cwd=cwd, shell=True, env=env)
    if r.returncode:
        sys.exit(f"failed ({r.returncode}): {cmd}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=OUT / "data")
    ap.add_argument("--build", type=Path, default=BUILD,
                    help="the build folder; give each concurrent builder its own (default %(default)s)")
    a = ap.parse_args()
    if not (a.data / "status.json").exists():
        sys.exit(f"{a.data} has no status.json: fetch first (uv run python -m mare.fetch --data {a.data})")
    build = a.build
    build.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "tracking.toml", build / "tracking.toml")
    mirror(ROOT / "site", build / "site")
    site = build / "site"
    lock = hashlib.sha256((site / "package-lock.json").read_bytes()).hexdigest()
    stamp = site / "node_modules" / ".lock-sha256"
    if not stamp.exists() or stamp.read_text() != lock:
        run("npm ci --no-audit --no-fund", site)
        stamp.write_text(lock)
    env = os.environ | {"MARE_DATA_DIR": str(a.data), "ASTRO_TELEMETRY_DISABLED": "1"}
    run("npx astro build", site, env)
    print(f"built: {site / 'dist'}")


if __name__ == "__main__":
    main()
