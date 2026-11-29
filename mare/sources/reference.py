"""Values kept in a file of the data branch's reference/ folder, for figures no
interface serves: court times from the EU Justice Scoreboard's yearly workbook,
written by scripts/courts.py.

fetch = { source = "reference", file = "courts.toml", table = "civil", ref = "none", manual = true }

The file holds one table per series, one entry per country, years as keys:
    [civil]
    PT = { 2022 = 237.9, 2023 = 267.0 }
and, at its top, `url` (where the figures come from) and `name` (the source as
the page credits it). manual = true makes a late update a reminder in the Data
problems issue rather than a failed run (mare/check.py). Annual series only.
"""

import tomllib

from .. import periods, sources

NAME = "a reference file"  # the page credits the file's own `name` (credit below)


def _doc(spec: dict) -> dict:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "reference" / spec["file"]
    if not path.exists():
        raise ValueError(f"no reference file {path}")
    with open(path, "rb") as f:
        return tomllib.load(f)


def page(spec: dict) -> str:
    return _doc(spec)["url"]


def credit(spec: dict) -> str:
    return _doc(spec)["name"]


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "A":
        raise ValueError(f"{series.id}: reference tables are annual")
    if spec.get("ref", "none") != "none":
        raise ValueError(f"{series.id}: reference tables have no reference line; set ref = \"none\"")
    table = _doc(spec).get(spec["table"])
    if not table:
        raise ValueError(f"{spec['file']}: no table [{spec['table']}]")
    # Countries the source does not cover (no separate administrative courts), as in eurostat.py.
    skip = set(spec.get("missing", []))
    wanted = ["PT", *(g for g in geos if g not in skip)]
    absent = [g for g in wanted if g not in table]
    if absent:
        raise ValueError(f"{spec['file']} [{spec['table']}]: no values for {absent}")
    return {g: sorted((periods.check(str(p), "A"), float(v)) for p, v in table[g].items()) for g in wanted}
