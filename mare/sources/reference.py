"""Values kept in a file of the data branch's reference/ folder, for figures no
interface serves: court times from the EU Justice Scoreboard's yearly workbook,
written by scripts/courts.py, and the Eurobarometer's questions on corruption,
written by scripts/eurobarometer.py.

fetch = { source = "reference", file = "courts.toml", table = "civil", ref = "none", manual = true }

The file holds one table per series, one entry per country, years as keys:
    [civil]
    PT = { 2022 = 237.9, 2023 = 267.0 }
and, at its top, `url` (where the figures come from) and `name` (the source as
the page credits it). manual = true marks a late update as a reminder to update
the file in the daily health check's alert to Hal (mare/health.py). Annual
series only.

The court figures come with no European average and no caseloads to weight
one, so ref = "EAMED" draws the median of the euro area's members (the 21 of
2026) that have a value, in the years that cover at least MEMBERS_SHARE of them.
A table that holds the source's own euro-area figure under "EA" draws it with
ref = "EA".
"""

import statistics
import tomllib

from .. import geo, periods, sources

MEMBERS_SHARE = 2 / 3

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
    ref = spec.get("ref", "none")
    if ref not in ("none", "EAMED", "EA"):
        raise ValueError(f"{series.id}: a reference table draws the euro area's median (EAMED), "
                         "its own euro-area figure (EA) or nothing")
    table = _doc(spec).get(spec["table"])
    if not table:
        raise ValueError(f"{spec['file']}: no table [{spec['table']}]")
    # Countries the source does not cover (no separate administrative courts), as in eurostat.py.
    skip = set(spec.get("missing", []))
    wanted = ["PT", *(g for g in geos if g not in skip and g != ref)] + (["EA"] if ref == "EA" else [])
    absent = [g for g in wanted if g not in table]
    if absent:
        raise ValueError(f"{spec['file']} [{spec['table']}]: no values for {absent}")
    out = {g: {periods.check(str(p), "A"): float(v) for p, v in table[g].items()} for g in wanted}
    if ref == "EAMED":
        members = {m: {str(p): float(v) for p, v in table[m].items()} for m in geo.EA21 if m in table}
        med = {}
        for p in sorted({p for obs in members.values() for p in obs}):
            have = [obs[p] for obs in members.values() if p in obs]
            if len(have) >= MEMBERS_SHARE * len(geo.EA21):
                med[periods.check(p, "A")] = statistics.median(have)
        if not med:
            raise ValueError(f"{spec['file']} [{spec['table']}]: no year with enough euro-area members")
        out[ref] = med
    return {g: sorted(obs.items()) for g, obs in out.items()}
