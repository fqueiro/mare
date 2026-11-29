"""The OECD Data Explorer's SDMX REST API, read as CSV.

fetch = { source = "oecd", flow = "OECD.SDD.TPS,DSD_VC@DF_VC_INV,",
          filters = { MEASURE = "VC_INV_MKT", BUSINESS_DEVELOPMENT_STAGE = "_T", UNIT_MEASURE = "PT_B1GQ" },
          ref = "none" }

The flow is "agency,dataflow,version" (an empty version is the latest). Filters
pick rows by column; together they must leave one value per country and period,
which is checked. Countries are matched by ISO code. Annual series only.

The OECD table has no euro-area line. ref = "EA" with `aggregate` builds one
for a share of GDP: `aggregate` overrides the filters to pick each country's
amount (UNIT_MEASURE = "USD_EXC"), each country's GDP is its amount over its
share, and the euro area's share is its members' amounts added up over their
GDPs added up (the 21 members of 2026, Eurostat's EA21), in the years that
cover at least MIN_SHARE of the members.
"""

import csv
import io

from .. import geo, net, periods
from . import START

URL = "https://sdmx.oecd.org/public/rest/data/"
NAME = "OCDE / OECD"
MIN_SHARE = 0.75


def page(spec: dict) -> str:
    agency, flow, _ = spec["flow"].split(",")
    return f"https://data-explorer.oecd.org/vis?df[ag]={agency}&df[id]={flow}"


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "A":
        raise ValueError(f"{series.id}: OECD series are annual here")
    ref = spec.get("ref", "none")
    if ref not in ("none", "EA") or (ref == "EA") != ("aggregate" in spec):
        raise ValueError(f"{series.id}: the OECD source draws no reference line, or the euro area's with aggregate")
    raw = net.get_bytes(
        URL + spec["flow"] + "/all",
        {"startPeriod": START[:4], "dimensionAtObservation": "AllDimensions", "format": "csvfile"},
    )
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    if not rows:
        raise ValueError(f"OECD {spec['flow']}: no rows")
    filters = spec.get("filters", {})
    unknown = [k for k in [*filters, *spec.get("aggregate", {})] if k not in rows[0]]
    if unknown:
        raise ValueError(f"OECD {spec['flow']}: no columns {unknown}")

    def pick(flt: dict, codes: set) -> dict[str, dict]:
        found: dict[str, dict] = {}
        for r in rows:
            if not all(r[k] == v for k, v in flt.items()):
                continue
            g = geo.from_iso3(r["REF_AREA"])
            if g not in codes or r["OBS_VALUE"] == "":
                continue
            p = periods.check(r["TIME_PERIOD"], "A")
            if p in found.setdefault(g, {}):
                raise ValueError(f"OECD {spec['flow']}: filters leave several values for {g} in {p}")
            found[g][p] = float(r["OBS_VALUE"])
        return found

    wanted = {"PT", *geos} - {"EA"}
    members = set(geo.EA21) if ref == "EA" else set()
    share = pick(filters, wanted | members)
    absent = sorted(wanted - set(share))
    if absent:
        raise ValueError(f"OECD {spec['flow']}: no values for {absent}")
    out = {g: obs for g, obs in share.items() if g in wanted}
    if ref == "EA":
        amount = pick({**filters, **spec["aggregate"]}, members)
        ea = {}
        for p in sorted({p for obs in share.values() for p in obs}):
            have = [g for g in geo.EA21 if share.get(g, {}).get(p) and p in amount.get(g, {})]
            if len(have) >= MIN_SHARE * len(geo.EA21):
                # Each member's GDP is its amount over its share of GDP (in %), so this is a share in % too.
                ea[p] = sum(amount[g][p] for g in have) / sum(amount[g][p] / share[g][p] for g in have)
        if not ea:
            raise ValueError(f"OECD {spec['flow']}: no year covers enough euro-area members for its line")
        out["EA"] = ea
    return {g: sorted(obs.items()) for g, obs in out.items()}
