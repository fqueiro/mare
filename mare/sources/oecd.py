"""The OECD Data Explorer's SDMX REST API, read as CSV.

fetch = { source = "oecd", flow = "OECD.SDD.TPS,DSD_VC@DF_VC_INV,",
          filters = { MEASURE = "VC_INV_MKT", BUSINESS_DEVELOPMENT_STAGE = "_T", UNIT_MEASURE = "PT_B1GQ" },
          ref = "none" }

The flow is "agency,dataflow,version" (an empty version is the latest). Filters
pick rows by column; together they must leave one value per country and period,
which is checked. Countries are matched by ISO code. Annual series only; OECD
tables have no euro-area or EU line here, so ref = "none".
"""

import csv
import io

from .. import geo, net, periods
from . import START

URL = "https://sdmx.oecd.org/public/rest/data/"
NAME = "OCDE / OECD"


def page(spec: dict) -> str:
    agency, flow, _ = spec["flow"].split(",")
    return f"https://data-explorer.oecd.org/vis?df[ag]={agency}&df[id]={flow}"


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "A":
        raise ValueError(f"{series.id}: OECD series are annual here")
    if spec.get("ref", "none") != "none":
        raise ValueError(f"{series.id}: the OECD source has no reference line; set ref = \"none\"")
    raw = net.get_bytes(
        URL + spec["flow"] + "/all",
        {"startPeriod": START[:4], "dimensionAtObservation": "AllDimensions", "format": "csvfile"},
    )
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    if not rows:
        raise ValueError(f"OECD {spec['flow']}: no rows")
    filters = spec.get("filters", {})
    unknown = [k for k in filters if k not in rows[0]]
    if unknown:
        raise ValueError(f"OECD {spec['flow']}: no columns {unknown}")
    rows = [r for r in rows if all(r[k] == v for k, v in filters.items())]
    wanted = {"PT", *geos}
    out: dict[str, dict] = {}
    for r in rows:
        g = geo.from_iso3(r["REF_AREA"])
        if g not in wanted or r["OBS_VALUE"] == "":
            continue
        p = periods.check(r["TIME_PERIOD"], "A")
        if p in out.setdefault(g, {}):
            raise ValueError(f"OECD {spec['flow']}: filters leave several values for {g} in {p}")
        out[g][p] = float(r["OBS_VALUE"])
    absent = sorted(wanted - set(out))
    if absent:
        raise ValueError(f"OECD {spec['flow']}: no values for {absent}")
    return {g: sorted(obs.items()) for g, obs in out.items()}
