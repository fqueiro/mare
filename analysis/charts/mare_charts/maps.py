"""Maps: a base map's regions coloured by class, optionally over several periods."""

import json
import math
from pathlib import Path

from .schema import FORMAT, base_map, validate
from .text import T


def _classes(values, breaks):
    """Class of each value: the number of breaks it is at or above."""
    out = {}
    for code, v in values.items():
        if v is None or (isinstance(v, float) and math.isnan(v)):
            out[code] = None
        else:
            out[code] = sum(v >= b for b in breaks)
    return out


def quantile_breaks(values, classes):
    """Cut points that split the values into classes of about equal size."""
    vs = sorted(v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v)))
    if len(vs) < classes:
        raise ValueError(f"{len(vs)} values cannot make {classes} classes")
    return [vs[round(len(vs) * k / classes)] for k in range(1, classes)]


class Map:
    """A choropleth on one of the base maps (site/src/data/maps).

    m = Map("pt-nuts3-2024", T("Desemprego", "Unemployment"), source=T(...), alt=T(...))
    m.choropleth(values, breaks=[6, 8, 10, 12], legend_fmt=lambda lo, hi: ..., tip=lambda code, name, v: ...)
    m.save("charts/desemprego.json")
    """

    def __init__(self, map_id, title, source, alt, subtitle=None):
        self.geo = base_map(map_id)
        self.names = {r["code"]: r["name"] for r in self.geo["regions"]}
        self.s = {"format": FORMAT, "kind": "map", "map": map_id, "title": title, "source": source, "alt": alt}
        if subtitle:
            self.s["subtitle"] = subtitle

    @property
    def codes(self):
        return list(self.names)

    def _colouring(self, values, tip):
        unknown = set(values) - set(self.names)
        if unknown:
            raise ValueError(f"not regions of {self.s['map']}: {sorted(unknown)[:10]}")
        cls = _classes(values, self.breaks)
        out = {}
        for code, c in cls.items():
            rv = {"c": c}
            if tip is not None:
                rv["tip"] = tip(code, self.names[code], values[code])
            out[code] = rv
        return out

    def choropleth(self, values, breaks, legend, tip=None, scheme="seq", missing=None):
        """values: {code: number or None}; breaks: the cut points (classes = len(breaks) + 1);
        legend: one T per class; tip(code, name T, value) -> T for a tap."""
        self.breaks = sorted(breaks)
        n = len(self.breaks) + 1
        if len(legend) != n:
            raise ValueError(f"{n} classes need {n} legend entries")
        self.tip = tip
        self.s.update({"scheme": scheme, "classes": n, "legend": legend, "regions": self._colouring(values, tip)})
        if missing:
            self.s["missing"] = missing
        return self

    def frames(self, periods):
        """periods: [(label T, values), ...], oldest first, with choropleth's breaks; the last is shown without motion."""
        self.s["frames"] = [{"label": lab, "regions": self._colouring(vals, self.tip)} for lab, vals in periods]
        self.s["regions"] = self.s["frames"][-1]["regions"]
        return self

    def label(self, code, text):
        self.s.setdefault("labels", []).append({"code": code, "text": text})
        return self

    def to_dict(self):
        return validate(dict(self.s))

    def save(self, path):
        s = self.to_dict()
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(s, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
        return p


__all__ = ["Map", "T", "quantile_breaks"]
