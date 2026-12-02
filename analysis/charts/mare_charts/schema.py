"""The scene format's rules, as site/src/lib/scene.ts parseScene checks them.

The site's build stops on a scene it rejects, and a stopped build stops every
update of the site, so a scene is checked here before it is saved (Plot.save,
Map.save) and again before it is published (scripts/publish_analysis.py). Keep
the two in step: a rule added there is added here.
"""

import json
import math
import os
from pathlib import Path

FORMAT = "mare-scene/1"
ROLES = ("main", "accent-1", "accent-2", "accent-3", "accent-4", "context", "reference", "neutral")
PLACES = ("above", "below", "left", "right", "center", "above-start")
LIMITS = {"marks": 400, "points": 5000, "text": 400, "steps": 8, "frames": 80, "ticks": 40, "legend": 12, "labels": 80, "bytes": 2_000_000}


class SceneError(ValueError):
    pass


def maps_dir() -> Path:
    """Where the base maps are: MARE_MAPS, the library's own copy (in the sealed
    runner), or the repository's site/src/data/maps."""
    if os.environ.get("MARE_MAPS"):
        return Path(os.environ["MARE_MAPS"])
    own = Path(__file__).resolve().parent / "maps"
    if own.is_dir():
        return own
    repo = Path(__file__).resolve().parents[3] / "site" / "src" / "data" / "maps"
    if repo.is_dir():
        return repo
    raise SceneError("no base maps found: set MARE_MAPS, or install the library with scripts/build_chart_harness.py")


_MAPS: dict = {}


def base_map(map_id: str) -> dict:
    if map_id not in _MAPS:
        f = maps_dir() / f"{map_id}.json"
        if not f.exists():
            have = sorted(p.stem for p in maps_dir().glob("*.json"))
            raise SceneError(f'there is no base map "{map_id}"; there are {have}')
        _MAPS[map_id] = json.loads(f.read_text(encoding="utf-8"))
    return _MAPS[map_id]


def _bad(where, msg):
    raise SceneError(f"{where}: {msg}")


def _obj(v, where):
    if not isinstance(v, dict):
        _bad(where, "must be an object")
    return v


def _only(o, keys, where):
    for k in o:
        if k not in keys:
            _bad(where, f'unknown field "{k}"')


def _num(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        _bad(where, f"must be a finite number, not {v!r}")
    return v


def _int(v, where, lo, hi):
    n = _num(v, where)
    if int(n) != n or not lo <= n <= hi:
        _bad(where, f"must be a whole number from {lo} to {hi}")
    return n


def _text(v, where):
    o = _obj(v, where)
    _only(o, ("pt", "en"), where)
    for lang in ("pt", "en"):
        s = o.get(lang)
        if not isinstance(s, str) or not s.strip():
            _bad(f"{where}.{lang}", "must be a non-empty string")
        if len(s) > LIMITS["text"]:
            _bad(f"{where}.{lang}", f"is longer than {LIMITS['text']} characters")
    return o


def _list(v, where, mx):
    if not isinstance(v, list):
        _bad(where, "must be a list")
    if len(v) > mx:
        _bad(where, f"has more than {mx} entries")
    return v


def _one(v, allowed, where):
    if v not in allowed:
        _bad(where, f"must be one of {', '.join(json.dumps(a) for a in allowed)}")
    return v


def _bool(v, where):
    if not isinstance(v, bool):
        _bad(where, "must be true or false")


def _pair(v, where):
    a = _list(v, where, 2)
    if len(a) != 2:
        _bad(where, "must be [x, y]")
    _num(a[0], f"{where}[0]")
    _num(a[1], f"{where}[1]")


def _opt(o, k, f, where, *args):
    if k in o:
        f(o[k], f"{where}.{k}", *args)


def _choice(allowed):
    """A check for an optional field with fixed values, in _opt's argument order."""
    return lambda v, where: _one(v, allowed, where)


def _axis(v, where):
    o = _obj(v, where)
    _only(o, ("min", "max", "ticks", "title", "grid"), where)
    lo, hi = _num(o.get("min"), f"{where}.min"), _num(o.get("max"), f"{where}.max")
    if not hi > lo:
        _bad(where, "max must be greater than min")
    for i, t in enumerate(_list(o.get("ticks"), f"{where}.ticks", LIMITS["ticks"])):
        w = f"{where}.ticks[{i}]"
        _only(_obj(t, w), ("v", "label"), w)
        tv = _num(t.get("v"), f"{w}.v")
        if not lo <= tv <= hi:
            _bad(w, f"{tv} lies outside the axis ({lo} to {hi})")
        _text(t.get("label"), f"{w}.label")
    _opt(o, "title", _text, where)
    _opt(o, "grid", _bool, where)


def _label(v, where):
    o = _obj(v, where)
    _only(o, ("text", "at", "place"), where)
    _text(o.get("text"), f"{where}.text")
    if "at" in o and o["at"] not in ("end", "start"):
        _pair(o["at"], f"{where}.at")
    _opt(o, "place", _choice(PLACES), where)


def _mark(v, where, steps):
    o = _obj(v, where)
    kind = _one(o.get("type"), ("line", "area", "bar", "point", "interval", "rule", "span", "text"), f"{where}.type")
    _opt(o, "step", _int, where, 0, max(0, steps - 1))
    _opt(o, "tip", _text, where)
    common = ("type", "step", "tip")
    def role():
        return _one(o.get("role"), ROLES, f"{where}.role")
    if kind == "line":
        _only(o, (*common, "role", "points", "label", "dash", "weight", "smooth", "stairs"), where)
        role()
        pts = _list(o.get("points"), f"{where}.points", LIMITS["points"])
        for i, p in enumerate(pts):
            if p is not None:
                _pair(p, f"{where}.points[{i}]")
        if sum(p is not None for p in pts) < 2:
            _bad(where, "a line needs at least two points")
        _opt(o, "label", _label, where)
        _opt(o, "dash", _bool, where)
        _opt(o, "weight", _choice(("thin", "normal", "bold")), where)
        _opt(o, "smooth", _bool, where)
        _opt(o, "stairs", _bool, where)
    elif kind == "area":
        _only(o, (*common, "role", "x", "y0", "y1", "label"), where)
        role()
        arrs = [[_num(n, f"{where}.{k}[{i}]") for i, n in enumerate(_list(o.get(k), f"{where}.{k}", LIMITS["points"]))] for k in ("x", "y0", "y1")]
        if len(arrs[0]) < 2 or len(arrs[1]) != len(arrs[0]) or len(arrs[2]) != len(arrs[0]):
            _bad(where, "x, y0 and y1 must have the same length, at least 2")
        _opt(o, "label", _label, where)
    elif kind == "bar":
        _only(o, (*common, "role", "x0", "x1", "y0", "y1", "dir", "value"), where)
        role()
        for k in ("x0", "x1", "y0", "y1"):
            _num(o.get(k), f"{where}.{k}")
        _one(o.get("dir"), ("up", "right"), f"{where}.dir")
        _opt(o, "value", _text, where)
    elif kind == "point":
        _only(o, (*common, "role", "x", "y", "size", "label"), where)
        role()
        _num(o.get("x"), f"{where}.x")
        _num(o.get("y"), f"{where}.y")
        _opt(o, "size", _choice(("s", "m", "l")), where)
        _opt(o, "label", _label, where)
    elif kind == "interval":
        _only(o, (*common, "role", "x0", "y0", "x1", "y1"), where)
        role()
        for k in ("x0", "y0", "x1", "y1"):
            _num(o.get(k), f"{where}.{k}")
    elif kind == "rule":
        _only(o, (*common, "role", "axis", "v", "dash", "label"), where)
        role()
        _one(o.get("axis"), ("x", "y"), f"{where}.axis")
        _num(o.get("v"), f"{where}.v")
        _opt(o, "dash", _bool, where)
        _opt(o, "label", _text, where)
    elif kind == "span":
        _only(o, (*common, "axis", "v0", "v1", "label"), where)
        _one(o.get("axis"), ("x", "y"), f"{where}.axis")
        _num(o.get("v0"), f"{where}.v0")
        _num(o.get("v1"), f"{where}.v1")
        _opt(o, "label", _text, where)
    elif kind == "text":
        _only(o, (*common, "role", "x", "y", "text", "place"), where)
        role()
        _num(o.get("x"), f"{where}.x")
        _num(o.get("y"), f"{where}.y")
        _text(o.get("text"), f"{where}.text")
        _opt(o, "place", _choice(PLACES), where)


def _regions(v, where, classes, codes):
    o = _obj(v, where)
    for code, rv in o.items():
        w = f"{where}.{code}"
        if code not in codes:
            _bad(w, "is not a region of the map")
        _only(_obj(rv, w), ("c", "tip"), w)
        if rv.get("c") is not None:
            _int(rv.get("c"), f"{w}.c", 0, classes - 1)
        elif "c" not in rv:
            _bad(w, "needs c (a class, or null for no value)")
        _opt(rv, "tip", _text, w)


def validate(s: dict, where: str = "scene") -> dict:
    """Raise SceneError unless the site would accept the scene; return it."""
    _obj(s, where)
    if len(json.dumps(s, ensure_ascii=False).encode()) > LIMITS["bytes"]:
        _bad(where, f"is larger than {LIMITS['bytes']:,} bytes")
    if s.get("format") != FORMAT:
        _bad(where, f'format must be "{FORMAT}"')
    _text(s.get("title"), f"{where}.title")
    _opt(s, "subtitle", _text, where)
    _text(s.get("source"), f"{where}.source")
    _text(s.get("alt"), f"{where}.alt")
    kind = _one(s.get("kind"), ("plot", "map"), f"{where}.kind")
    if kind == "plot":
        _only(s, ("format", "kind", "title", "subtitle", "source", "alt", "aspect", "x", "y", "marks", "steps", "readout"), where)
        steps = None
        if "steps" in s:
            steps = _list(s["steps"], f"{where}.steps", LIMITS["steps"])
            for i, t in enumerate(steps):
                _text(t, f"{where}.steps[{i}]")
            if len(steps) < 2:
                _bad(f"{where}.steps", "a chart in steps has at least two")
        marks = _list(s.get("marks"), f"{where}.marks", LIMITS["marks"])
        if not marks:
            _bad(f"{where}.marks", "is empty")
        for i, m in enumerate(marks):
            _mark(m, f"{where}.marks[{i}]", len(steps) if steps else 1)
        if "aspect" in s:
            a = _obj(s["aspect"], f"{where}.aspect")
            _only(a, ("desk", "phone"), f"{where}.aspect")
            for k in ("desk", "phone"):
                n = _num(a.get(k), f"{where}.aspect.{k}")
                if not 0.3 <= n <= 1.6:
                    _bad(f"{where}.aspect.{k}", "must be from 0.3 to 1.6 (height over width)")
        if "readout" in s:
            r, w = _obj(s["readout"], f"{where}.readout"), f"{where}.readout"
            _only(r, ("x", "xLabels", "series"), w)
            xs = _list(r.get("x"), f"{w}.x", LIMITS["points"])
            for i, n in enumerate(xs):
                _num(n, f"{w}.x[{i}]")
            xl = _list(r.get("xLabels"), f"{w}.xLabels", LIMITS["points"])
            for i, t in enumerate(xl):
                _text(t, f"{w}.xLabels[{i}]")
            if len(xl) != len(xs):
                _bad(w, "x and xLabels must have the same length")
            for i, se in enumerate(_list(r.get("series"), f"{w}.series", 12)):
                ws = f"{w}.series[{i}]"
                _only(_obj(se, ws), ("name", "role", "values"), ws)
                _text(se.get("name"), f"{ws}.name")
                _one(se.get("role"), ROLES, f"{ws}.role")
                vals = _list(se.get("values"), f"{ws}.values", LIMITS["points"])
                for j, t in enumerate(vals):
                    if t is not None:
                        _text(t, f"{ws}.values[{j}]")
                if len(vals) != len(xs):
                    _bad(ws, "values must have one entry per x")
        _axis(s.get("x"), f"{where}.x")
        _axis(s.get("y"), f"{where}.y")
        return s
    _only(s, ("format", "kind", "title", "subtitle", "source", "alt", "map", "scheme", "classes", "legend", "regions", "frames", "labels", "missing"), where)
    if not isinstance(s.get("map"), str):
        _bad(f"{where}.map", "must be a base map's id")
    try:
        geo = base_map(s["map"])
    except SceneError as e:
        _bad(f"{where}.map", str(e))
    codes = {r["code"] for r in geo["regions"]}
    classes = _int(s.get("classes"), f"{where}.classes", 2, 9)
    legend = _list(s.get("legend"), f"{where}.legend", LIMITS["legend"])
    for i, t in enumerate(legend):
        _text(t, f"{where}.legend[{i}]")
    if len(legend) != classes:
        _bad(f"{where}.legend", "must have one entry per class")
    _one(s.get("scheme"), ("seq", "div"), f"{where}.scheme")
    _regions(s.get("regions"), f"{where}.regions", classes, codes)
    if "frames" in s:
        fr = _list(s["frames"], f"{where}.frames", LIMITS["frames"])
        if len(fr) < 2:
            _bad(f"{where}.frames", "a map in frames has at least two")
        for i, f in enumerate(fr):
            w = f"{where}.frames[{i}]"
            _only(_obj(f, w), ("label", "regions"), w)
            _text(f.get("label"), f"{w}.label")
            _regions(f.get("regions"), f"{w}.regions", classes, codes)
    if "labels" in s:
        for i, lab in enumerate(_list(s["labels"], f"{where}.labels", LIMITS["labels"])):
            w = f"{where}.labels[{i}]"
            _only(_obj(lab, w), ("code", "text"), w)
            if lab.get("code") not in codes:
                _bad(f"{w}.code", "is not a region of the map")
            _text(lab.get("text"), f"{w}.text")
    _opt(s, "missing", _text, where)
    return s
