"""Banco de Portugal's BPstat API.

fetch = { source = "bpstat", series = <series id>, scale = 0.001 }

The series id is the number in https://bpstat.bportugal.pt/serie/<id>. Its domain
and dataset come from the series metadata; the observations come as JSON-stat,
one value per reference date. `scale` (optional) multiplies every value: 0.001
writes a series published in € millions in € billions.
"""

from .. import net, periods
from . import START

URL = "https://bpstat.bportugal.pt/data/v1"
NAME = "Banco de Portugal"


def page(spec: dict) -> str:
    return f"https://bpstat.bportugal.pt/serie/{spec['series']}"


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: BPstat has no comparator countries; set compare = false")
    sid = series.fetch["series"]
    meta = net.get_json(f"{URL}/series/", {"series_ids": sid, "lang": "EN"})
    if len(meta) != 1:
        raise RuntimeError(f"BPstat series {sid}: {len(meta)} metadata records")
    meta = meta[0]
    dom, ds = meta["domain_ids"][0], meta["dataset_id"]
    js = net.get_json(
        f"{URL}/domains/{dom}/datasets/{ds}/",
        {"lang": "EN", "series_ids": sid, "obs_since": START},
    )
    dates = js["dimension"]["reference_date"]["category"]["index"]
    values = js["value"]
    other = [n for d, n in zip(js["id"], js["size"]) if d != "reference_date" and n != 1]
    if other or len(dates) != len(values):
        raise ValueError(f"BPstat series {sid}: shape {js['size']} does not hold one series")
    scale = series.fetch.get("scale", 1)
    out = [
        (periods.from_date(d, series.freq), scale * float(v))
        for d, v in zip(dates, values)
        if v is not None
    ]
    out.sort()
    return {"PT": out}
