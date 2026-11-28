"""Eurostat's dissemination API (JSON-stat 2.0).

fetch = { source = "eurostat", dataset = "<code>", filters = { unit = "RCH_A", ... },
          ea = "EA21", missing = ["EL"] }

Filters must fix every dimension but geo and time, so the answer holds one
series per country. Eurostat replaces whole tables on classification changes
(the HICP moved to prc_hicp_minr in 2026); the staleness check catches a table
that stopped.

Two optional keys handle tables that do not cover every comparator:
    ea       the euro-area code to request when the table lacks the moving-
             composition "EA" (tables rebuilt in 2026 often carry only "EA21");
             its values are stored under "EA" all the same.
    missing  comparator countries the table does not publish; they are not
             requested and the chart lacks their lines. Listing them here keeps
             the gap visible in tracking.toml instead of failing every run.
"""

from .. import net, periods
from . import START

URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
SINCE = {"D": START[:10], "W": START[:10], "M": START[:7], "Q": START[:4] + "-Q1", "A": START[:4]}
NAME = "Eurostat"


def page(spec: dict) -> str:
    return f"https://ec.europa.eu/eurostat/databrowser/view/{spec['dataset']}/default/table"


def fetch(series, geos):
    spec = series.fetch
    skip = set(spec.get("missing", []))
    unknown = skip - set(geos)
    if unknown:
        raise ValueError(f"{series.id}: missing lists {sorted(unknown)}, which are not comparators")
    ea = spec.get("ea", "EA")
    stored = {ea: "EA"}
    wanted = ["PT", *(ea if g == "EA" else g for g in geos if g not in skip)]
    params = [("format", "JSON"), ("lang", "EN"), ("sinceTimePeriod", SINCE[series.freq])]
    params += [(k, v) for k, v in spec.get("filters", {}).items()]
    params += [("geo", g) for g in wanted]
    js = net.get_json(URL + spec["dataset"], params)
    if "error" in js:
        raise RuntimeError(f"Eurostat {spec['dataset']}: {js['error']}")
    ids, size = js["id"], js["size"]
    loose = [d for d, n in zip(ids, size) if d not in ("geo", "time") and n != 1]
    if loose:
        raise ValueError(f"Eurostat {spec['dataset']}: filters leave {loose} open")
    stride = {}
    acc = 1
    for d, n in reversed(list(zip(ids, size))):
        stride[d] = acc
        acc *= n
    geo_pos = js["dimension"]["geo"]["category"]["index"]
    time_pos = js["dimension"]["time"]["category"]["index"]
    absent = [g for g in wanted if g not in geo_pos]
    if absent:
        raise ValueError(f"Eurostat {spec['dataset']}: no data for {absent}")
    values = js["value"]
    out = {}
    for g in wanted:
        obs = []
        for t, tp in time_pos.items():
            k = str(geo_pos[g] * stride["geo"] + tp * stride["time"])
            if k in values and values[k] is not None:
                obs.append((periods.check(t, series.freq), float(values[k])))
        obs.sort()
        if not obs:
            raise ValueError(f"Eurostat {spec['dataset']}: {g} is listed but has no values")
        out[stored.get(g, g)] = obs
    return out
