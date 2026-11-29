"""Our World in Data's chart files (CSV), for series it republishes from others,
such as the OECD's PISA scores.

fetch = { source = "owid", chart = "<chart slug>", column = "<short column name>", ref = "OECD" }

The chart slug is the last part of the chart's address on ourworldindata.org;
the column is its short name in the file (the file's header lists them).
Countries are matched by ISO code. The reference line "OECD" is the entity
"OECD average"; ref = "none" draws none. Annual series only.
"""

import csv
import io

from .. import geo, net, periods

URL = "https://ourworldindata.org/grapher/"
NAME = "Our World in Data"
REF_ENTITIES = {"OECD": "OECD average"}


def page(spec: dict) -> str:
    return URL + spec["chart"]


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "A":
        raise ValueError(f"{series.id}: Our World in Data series are annual here")
    ref = spec.get("ref", "none")
    if ref != "none" and ref not in REF_ENTITIES:
        raise ValueError(f"{series.id}: no Our World in Data entity for ref = {ref!r}")
    raw = net.get_bytes(URL + spec["chart"] + ".csv", {"v": "1", "csvType": "full", "useColumnShortNames": "true"})
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    col = spec["column"]
    if col not in (rows.fieldnames or []):
        raise ValueError(f"Our World in Data {spec['chart']}: no column {col!r} in {rows.fieldnames}")
    wanted = {"PT", *geos}
    out: dict[str, list] = {}
    for r in rows:
        g = ref if ref != "none" and r["entity"] == REF_ENTITIES[ref] else geo.from_iso3(r["code"])
        if g in wanted and r[col] != "":
            out.setdefault(g, []).append((periods.check(r["year"], "A"), float(r[col])))
    absent = sorted(wanted - set(out))
    if absent:
        raise ValueError(f"Our World in Data {spec['chart']}: no values for {absent}")
    return {g: sorted(obs) for g, obs in out.items()}
