"""Eurostat's dissemination API (JSON-stat 2.0).

fetch = { source = "eurostat", dataset = "<code>", filters = { unit = "RCH_A", ... } }

Filters must fix every dimension but geo and time, so the answer holds one
series per country. Eurostat replaces whole tables on classification changes
(the HICP moved to prc_hicp_minr in 2026); the staleness check catches a table
that stopped.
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
    wanted = ["PT", *geos]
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
    missing = [g for g in wanted if g not in geo_pos]
    if missing:
        raise ValueError(f"Eurostat {spec['dataset']}: no data for {missing}")
    values = js["value"]
    out = {}
    for g in wanted:
        obs = []
        for t, tp in time_pos.items():
            k = str(geo_pos[g] * stride["geo"] + tp * stride["time"])
            if k in values and values[k] is not None:
                obs.append((periods.check(t, series.freq), float(values[k])))
        obs.sort()
        out[g] = obs
    return out
