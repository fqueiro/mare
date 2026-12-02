# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "matplotlib>=3.8",
#     "numpy>=2",
#     "pyproj>=3.6",
#     "shapely>=2.1",
# ]
# ///
"""Check the base maps in site/src/data/maps and draw each to a PNG.

    uv run scripts/maps/check_maps.py

Every map is validated as make_maps.py validates it before writing (the paths decoded
back into shapes, the codes, the coverage, the label points, the insets), then drawn to
~/.local/share/mare/maps-cache/check/<id>.png: each region filled with a colour unlike its
neighbours', no outlines, so a gap between regions shows as a dark line through the land;
the inset frames in red and the label points as dots. <id>-zoom.png enlarges a crowded
part (Lisbon and Setúbal, or the Low Countries and the Alps). Look at the images: the
script cannot tell a misplaced inset or a missing island from a right one.
"""

import json
import sys

sys.dont_write_bytecode = True  # no __pycache__ beside the scripts, in Dropbox
import make_maps
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import PathPatch, Rectangle
from matplotlib.path import Path as MplPath

CHECK = make_maps.CACHE / "check"
PALETTE = ["#4e79a7", "#f28e2b", "#59a14f", "#edc948", "#b07aa1", "#9c755f", "#76b7b2"]
ZOOM = {"pt-municipios": "lisbon", "europe": "alps"}  # the part each zoom enlarges


def colours(geoms):
    """Greedy colouring: neighbours get different colours."""
    codes = list(geoms)
    tree = make_maps.shapely.STRtree([geoms[c] for c in codes])
    chosen = {}
    for i, c in enumerate(codes):
        used = {chosen.get(codes[j]) for j in tree.query(geoms[c], predicate="intersects")}
        chosen[c] = next(p for p in PALETTE if p not in used)
    return chosen


def patch(geometry, colour):
    vertices, kinds = [], []
    for p in make_maps.parts(geometry):
        for ring in (p.exterior, *p.interiors):
            xy = np.asarray(ring.coords)
            vertices.extend(xy)
            kinds.extend([MplPath.MOVETO] + [MplPath.LINETO] * (len(xy) - 2) + [MplPath.CLOSEPOLY])
    return PathPatch(MplPath(vertices, kinds), facecolor=colour, edgecolor="none", lw=0)


def draw(m, geoms, path, window=None):
    _, _, w, h = m["viewBox"]
    x0, y0, x1, y1 = window or (0, 0, w, h)
    scale = 2400 / max(x1 - x0, y1 - y0)
    fig = plt.figure(figsize=((x1 - x0) * scale / 200, (y1 - y0) * scale / 200), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_facecolor("#1b1b1b")
    fig.patch.set_facecolor("#1b1b1b")
    fill = colours(geoms)
    for code, g in geoms.items():
        ax.add_patch(patch(g, fill[code]))
    for inset in m["insets"]:
        fx, fy, fw, fh = inset["frame"]
        ax.add_patch(Rectangle((fx, fy), fw, fh, fill=False, edgecolor="red", lw=0.8))
    for r in m["regions"]:
        x, y = r["centroid"]
        if x0 <= x <= x1 and y0 <= y <= y1:
            ax.plot(x, y, "o", ms=1.5 if window is None else 3, color="white")
            if window is not None:
                ax.annotate(
                    r["code"],
                    (x, y),
                    fontsize=5,
                    color="white",
                    xytext=(2, 2),
                    textcoords="offset points",
                )
    ax.set_xlim(x0, x1)
    ax.set_ylim(y1, y0)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def window(m, geoms, kind):
    if kind == "lisbon":  # the Lisbon and Setúbal municipalities
        codes = [c for c in geoms if c[:2] in ("11", "15")]
    else:  # the Low Countries, Germany's west and the Alps
        codes = ["BE", "NL", "LU", "CH", "LI", "AT", "SI"]
    b = make_maps.shapely.union_all([geoms[c] for c in codes]).bounds
    return (b[0] - 5, b[1] - 5, b[2] + 5, b[3] + 5)


def main():
    CHECK.mkdir(parents=True, exist_ok=True)
    files = sorted(make_maps.OUT.glob("*.json"))
    if not files:
        sys.exit(f"check_maps: no maps in {make_maps.OUT}")
    for file in files:
        with open(file, encoding="utf-8") as f:
            text = f.read()
        m = json.loads(text)
        try:
            geoms = make_maps.validate_map(m)
        except make_maps.MapError as error:
            sys.exit(f"check_maps: {file.name}: {error}")
        size = len(text.encode("utf-8"))
        out = CHECK / f"{m['id']}.png"
        draw(m, geoms, out)
        line = f"{m['id']}: {len(m['regions'])} regions, {size:,} bytes, viewBox {m['viewBox']}"
        if m["id"] in ZOOM:
            draw(m, geoms, CHECK / f"{m['id']}-zoom.png", window(m, geoms, ZOOM[m["id"]]))
        print(f"{line} -> {out}")


if __name__ == "__main__":
    main()
