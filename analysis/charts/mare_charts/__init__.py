"""Maré's native charts, for the weekly analysis: scenes the site draws itself.

    from mare_charts import Plot, Map, T, fmt, check

A chart is a scene: a JSON file of what to draw (lines, bands, bars, points,
intervals, rules, spans, notes; or a map's regions by class), every text in
both languages, every number formatted. The site draws it in its own style and
motion; nothing in a scene is run. Write one with Plot or Map, save it in
charts/, and run the legibility test until it reports no errors:

    python -m mare_charts check charts/

The format and how to use it: analysis/charts/README.md.
"""

from .check import check, preview
from .maps import Map, quantile_breaks
from .plot import Plot
from .schema import ROLES, SceneError, base_map, validate
from .text import T, fmt, year

__all__ = ["ROLES", "Map", "Plot", "SceneError", "T", "base_map", "check", "fmt", "preview", "quantile_breaks", "validate", "year"]
