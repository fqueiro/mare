"""Plots: lines, bands, bars, points, intervals, rules, spans and notes on two linear axes."""

import itertools
import json
import math
from pathlib import Path

from .schema import FORMAT, ROLES, validate
from .text import T, fmt, year


def _finite(v, what):
    if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{what}: {v!r} is not a finite number")
    return float(v)


def _role(role):
    if role not in ROLES:
        raise ValueError(f"role {role!r} is not one of {ROLES}")
    return role


def _label(label):
    """A label: T(...), or (T, at) or (T, at, place); at is "end", "start" or (x, y)."""
    if label is None:
        return None
    if isinstance(label, dict) and set(label) == {"pt", "en"}:
        return {"text": label}
    text, at, *rest = label
    out = {"text": text, "at": list(at) if isinstance(at, (tuple, list)) else at}
    if rest:
        out["place"] = rest[0]
    return out


def _clean(d):
    return {k: v for k, v in d.items() if v is not None}


class Plot:
    """A plot scene. Every text is T(pt, en); every number as plotted.

    p = Plot(T("Saldo", "Balance"), source=T(...), alt=T(...))
    p.x(2027, 2070, ticks=range(2030, 2071, 10))
    p.y(-1.5, 2, ticks=[-1, 0, 1, 2], fmt=lambda v: fmt(v, 0, "%"), title=T("% do PIB", "% of GDP"))
    p.line(years, values, role="main", label=T("Projecção oficial", "Official projection"))
    p.save("charts/saldo.json")
    """

    def __init__(self, title, source, alt, subtitle=None, aspect=None):
        self.s = _clean({"format": FORMAT, "kind": "plot", "title": title, "subtitle": subtitle, "source": source, "alt": alt,
                         "marks": []})
        if aspect is not None:
            desk, phone = aspect
            self.s["aspect"] = {"desk": desk, "phone": phone}
        self._readout = None

    # ------------------------------------------------------------ axes

    def _axis(self, name, lo, hi, ticks, labels, fmt_, title, grid):
        lo, hi = _finite(lo, f"{name}.min"), _finite(hi, f"{name}.max")
        ticks = [_finite(t, f"{name} tick") for t in ticks]
        if labels is None:
            if fmt_ is not None:
                labels = [fmt_(t) for t in ticks]
            elif all(float(t).is_integer() and 1000 <= t <= 2300 for t in ticks):
                labels = [year(t) for t in ticks]
            else:
                step = min((abs(b - a) for a, b in itertools.pairwise(ticks)), default=1) or 1
                digits = max(0, min(3, -math.floor(math.log10(step) + 1e-9)))
                labels = [fmt(t, digits) for t in ticks]
        if len(labels) != len(ticks):
            raise ValueError(f"{name}: {len(ticks)} ticks but {len(labels)} labels")
        self.s[name] = _clean({"min": lo, "max": hi, "ticks": [{"v": t, "label": lab} for t, lab in zip(ticks, labels)],
                               "title": title, "grid": grid})

    def x(self, lo, hi, ticks, labels=None, fmt=None, title=None, grid=None):
        """The x axis: its range, tick values, and their labels (T each) or a function v -> T."""
        self._axis("x", lo, hi, ticks, labels, fmt, title, grid)
        return self

    def y(self, lo, hi, ticks, labels=None, fmt=None, title=None, grid=None):
        """The y axis; title is the unit, shown above the axis."""
        self._axis("y", lo, hi, ticks, labels, fmt, title, grid)
        return self

    # ------------------------------------------------------------ marks

    def _add(self, m):
        self.s["marks"].append(_clean(m))
        return self

    def line(self, x, y, role="main", label=None, dash=None, weight=None, smooth=None, step=None, tip=None, readout=None,
             stairs=None):
        """A line through (x, y); None or NaN in y leaves a gap. stairs=True holds each value until the next
        point (a legal age, a tax rate). readout=(name T, v -> T) adds it to the tap readout."""
        pts = []
        for a, b in zip(x, y, strict=True):
            ok = b is not None and not (isinstance(b, float) and math.isnan(b))
            pts.append([_finite(a, "line x"), _finite(b, "line y")] if ok else None)
        self._add({"type": "line", "role": _role(role), "points": pts, "label": _label(label), "dash": dash, "weight": weight,
                   "smooth": smooth, "stairs": stairs, "step": step, "tip": tip})
        if readout is not None:
            name, f = readout
            self._series(name, role, list(x), list(y), f)
        return self

    def band(self, x, lo, hi, role="main", label=None, step=None, tip=None):
        """A shaded band between lo and hi (a range of scenarios, a confidence band)."""
        return self._add({"type": "area", "role": _role(role), "x": [_finite(v, "band x") for v in x],
                          "y0": [_finite(v, "band lo") for v in lo], "y1": [_finite(v, "band hi") for v in hi],
                          "label": _label(label), "step": step, "tip": tip})

    def bar(self, x0, x1, y0, y1, role="main", dir="up", value=None, step=None, tip=None):
        """One bar from (x0, y0) to (x1, y1), growing up (from y0) or right (from x0)."""
        return self._add({"type": "bar", "role": _role(role), "x0": _finite(x0, "x0"), "x1": _finite(x1, "x1"),
                          "y0": _finite(y0, "y0"), "y1": _finite(y1, "y1"), "dir": dir, "value": value, "step": step, "tip": tip})

    def point(self, x, y, role="main", size=None, label=None, step=None, tip=None):
        return self._add({"type": "point", "role": _role(role), "x": _finite(x, "x"), "y": _finite(y, "y"), "size": size,
                          "label": _label(label), "step": step, "tip": tip})

    def interval(self, x0, y0, x1, y1, role="main", step=None, tip=None):
        """A segment with caps: a confidence interval, a range of estimates."""
        return self._add({"type": "interval", "role": _role(role), "x0": _finite(x0, "x0"), "y0": _finite(y0, "y0"),
                          "x1": _finite(x1, "x1"), "y1": _finite(y1, "y1"), "step": step, "tip": tip})

    def rule(self, axis, v, role="neutral", dash=None, label=None, step=None):
        """A line across the plot at v on an axis: zero, a target, a date."""
        return self._add({"type": "rule", "role": _role(role), "axis": axis, "v": _finite(v, "rule v"), "dash": dash,
                          "label": label, "step": step})

    def span(self, axis, v0, v1, label=None, step=None):
        """A shaded stretch of an axis: a recession, a policy's months."""
        return self._add({"type": "span", "axis": axis, "v0": _finite(v0, "v0"), "v1": _finite(v1, "v1"), "label": label, "step": step})

    def note(self, x, y, text, role="neutral", place=None, step=None):
        """A text at a point of the plot."""
        return self._add({"type": "text", "role": _role(role), "x": _finite(x, "x"), "y": _finite(y, "y"), "text": text,
                          "place": place, "step": step})

    # ------------------------------------------------------------ categories

    def columns(self, labels, values, role="main", value=None, roles=None, gap=0.32, step=None, tips=None):
        """Vertical bars, one per category, labelled on the x axis; value: v -> T written above each."""
        n = len(labels)
        if len(values) != n:
            raise ValueError("columns: one value per label")
        self._axis("x", 0, n, [i + 0.5 for i in range(n)], labels, None, None, False)
        for i, v in enumerate(values):
            self.bar(i + gap / 2, i + 1 - gap / 2, 0, v, role=(roles[i] if roles else role), dir="up",
                     value=value(v) if value else None, step=step, tip=tips[i] if tips else None)
        return self

    def rows(self, labels, values, role="main", value=None, roles=None, gap=None, step=None, tips=None, base=0.0,
             names="axis"):
        """Horizontal bars, one per category, top to bottom. names="axis" labels them on the y axis;
        names="above" writes each name above its bar, which leaves a phone's width to the bars."""
        n = len(labels)
        if len(values) != n:
            raise ValueError("rows: one value per label")
        if names not in ("axis", "above"):
            raise ValueError('rows: names is "axis" or "above"')
        gap = gap if gap is not None else (0.55 if names == "above" else 0.32)
        if names == "axis":
            self._axis("y", 0, n, [n - i - 0.5 for i in range(n)], labels, None, None, False)
        else:
            self._axis("y", 0, n, [], [], None, None, False)
        for i, v in enumerate(values):
            # With names above, the bar sits low in its slot and its name in the space above it.
            top = n - i - (gap * 0.75 if names == "above" else gap / 2)
            self.bar(base, v, top - (1 - gap), top, role=(roles[i] if roles else role), dir="right",
                     value=value(v) if value else None, step=step, tip=tips[i] if tips else None)
            if names == "above":
                self.note(base, top, labels[i], role="neutral", place="above-start", step=step)
        return self

    def grouped_columns(self, labels, series, value=None, gap=0.28, step=None):
        """Vertical bars in groups: series = [(name T, values, role), ...]; names go in the legend line of the subtitle."""
        n, k = len(labels), len(series)
        self._axis("x", 0, n, [i + 0.5 for i in range(n)], labels, None, None, False)
        w = (1 - gap) / k
        for j, (_name, vals, role) in enumerate(series):
            if len(vals) != n:
                raise ValueError("grouped_columns: one value per label in every series")
            for i, v in enumerate(vals):
                x0 = i + gap / 2 + j * w
                self.bar(x0, x0 + w * 0.92, 0, v, role=role, dir="up", value=value(v) if value else None, step=step)
        return self

    # ------------------------------------------------------------ steps and readout

    def steps(self, *labels):
        """The chart in steps: their names; marks carry step=0, 1, ..."""
        self.s["steps"] = list(labels)
        return self

    def readout_at(self, x, labels=None):
        """Where a tap snaps (x values), with their labels (default: years)."""
        xs = [_finite(v, "readout x") for v in x]
        self._readout = {"x": xs, "xLabels": labels or [year(v) for v in xs], "series": []}
        return self

    def readout(self, name, x, values, fmt, role="main"):
        """Add any series to the tap readout (bars, half a total, a series not drawn as a line):
        its name, its values at x, and fmt(v) -> T; the x values a tap snaps to come from
        readout_at (or, failing that, from this series)."""
        self._series(name, role, list(x), list(values), fmt)
        return self

    def _series(self, name, role, x, y, f):
        if self._readout is None:
            self.readout_at(x)
        at = {float(a): b for a, b in zip(x, y)}
        vals = []
        for xv in self._readout["x"]:
            v = at.get(xv)
            vals.append(None if v is None or (isinstance(v, float) and math.isnan(v)) else f(v))
        self._readout["series"].append({"name": name, "role": role, "values": vals})

    # ------------------------------------------------------------ output

    def to_dict(self):
        s = dict(self.s)
        if self._readout and self._readout["series"]:
            s["readout"] = self._readout
        return validate(s)

    def save(self, path):
        """Check the scene against the site's rules and write it."""
        s = self.to_dict()
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(s, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
        return p


__all__ = ["Plot", "T", "fmt"]
