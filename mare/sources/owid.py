"""Our World in Data's chart files (CSV), for series it republishes from others,
such as the OECD's PISA scores.

fetch = { source = "owid", chart = "<chart slug>", column = "<short column name>", ref = "EA" }

The chart slug is the last part of the chart's address on ourworldindata.org;
the column is its short name in the file (the file's header lists them).
Countries are matched by ISO code. Annual series only. The reference line:
"EA" is the mean of the euro area's members (the 21 of 2026) in the years at
least MEMBERS_SHARE of them have a value, the way the OECD averages PISA
scores over its members; "OECD" is the entity "OECD average"; "none" draws none.
"""

import csv
import io

from .. import geo, net, periods

URL = "https://ourworldindata.org/grapher/"
NAME = "Our World in Data"
REF_ENTITIES = {"OECD": "OECD average"}
MEMBERS_SHARE = 0.75


def page(spec: dict) -> str:
    return URL + spec["chart"]


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "A":
        raise ValueError(f"{series.id}: Our World in Data series are annual here")
    ref = spec.get("ref", "none")
    if ref not in ("none", "EA", *REF_ENTITIES):
        raise ValueError(f"{series.id}: no Our World in Data reference for ref = {ref!r}")
    raw = net.get_bytes(URL + spec["chart"] + ".csv", {"v": "1", "csvType": "full", "useColumnShortNames": "true"})
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    col = spec["column"]
    if col not in (rows.fieldnames or []):
        raise ValueError(f"Our World in Data {spec['chart']}: no column {col!r} in {rows.fieldnames}")
    wanted = {"PT", *geos} - {"EA"}
    keep = wanted | (set(geo.EA21) if ref == "EA" else set())
    found: dict[str, dict] = {}
    for r in rows:
        g = ref if ref in REF_ENTITIES and r["entity"] == REF_ENTITIES[ref] else geo.from_iso3(r["code"])
        if g in keep and r[col] != "":
            found.setdefault(g, {})[periods.check(r["year"], "A")] = float(r[col])
    absent = sorted(wanted - set(found))
    if absent:
        raise ValueError(f"Our World in Data {spec['chart']}: no values for {absent}")
    out = {g: obs for g, obs in found.items() if g in wanted}
    if ref == "EA":
        ea = {}
        for p in sorted({p for obs in found.values() for p in obs}):
            have = [found[m][p] for m in geo.EA21 if p in found.get(m, {})]
            if len(have) >= MEMBERS_SHARE * len(geo.EA21):
                ea[p] = sum(have) / len(have)
        if not ea:
            raise ValueError(f"Our World in Data {spec['chart']}: no year with enough euro-area members")
        out["EA"] = ea
    return {g: sorted(obs.items()) for g, obs in out.items()}
