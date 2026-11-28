"""The ECB Data Portal's SDMX REST API (SDMX-JSON).

fetch = { source = "ecb", flow = "FM", key = "M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA" }

The key fixes every dimension of the dataflow, so the answer holds one series.
Its first part is the frequency, which must match the series' freq. A series and
its definition are on https://data.ecb.europa.eu/data/datasets/<flow>/<flow>.<key>.
"""

from .. import net, periods
from . import START

URL = "https://data-api.ecb.europa.eu/service/data"
SINCE = {"D": START[:10], "W": START[:10], "M": START[:7], "Q": START[:4] + "-Q1", "A": START[:4]}
NAME = "BCE / ECB"


def page(spec: dict) -> str:
    return f"https://data.ecb.europa.eu/data/datasets/{spec['flow']}/{spec['flow']}.{spec['key']}"


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: the ECB source has no comparator countries; set compare = false")
    flow, key = series.fetch["flow"], series.fetch["key"]
    if key.split(".")[0] != series.freq:
        raise ValueError(f"ECB {flow}.{key}: key frequency does not match freq = {series.freq!r}")
    # net sends Accept: application/json, which the ECB honours over format=csvdata.
    js = net.get_json(f"{URL}/{flow}/{key}", {"format": "jsondata", "startPeriod": SINCE[series.freq]})
    found = js["dataSets"][0]["series"]
    if len(found) != 1:
        raise ValueError(f"ECB {flow}.{key}: {len(found)} series in the answer; the key must fix every dimension")
    obs = next(iter(found.values()))["observations"]
    times = [d for d in js["structure"]["dimensions"]["observation"] if d["id"] == "TIME_PERIOD"]
    if len(times) != 1:
        raise ValueError(f"ECB {flow}.{key}: no single TIME_PERIOD dimension")
    labels = [v["id"] for v in times[0]["values"]]
    out = []
    for i, row in obs.items():
        if row[0] is None:  # an observation the ECB lists without a value
            continue
        out.append((periods.check(labels[int(i)], series.freq), float(row[0])))
    out.sort()
    return {"PT": out}
