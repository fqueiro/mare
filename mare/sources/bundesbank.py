"""Deutsche Bundesbank's time-series API (SDMX-JSON).

fetch = { source = "bundesbank", flow = "BBSIS", key = "D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A" }

The key is the series code after the flow, as the Bundesbank's time-series database
shows it (BBSIS.D.I...); it fixes every dimension, so the answer holds one series.
Its first part is the frequency, which must match the series' freq. The series is
stored under "PT", the key every source uses for its main line, though it is German.
"""

from .. import net, periods
from . import START

URL = "https://api.statistiken.bundesbank.de/rest/data"
SINCE = {"D": START[:10], "W": START[:10], "M": START[:7], "Q": START[:4] + "-Q1", "A": START[:4]}
NAME = "Deutsche Bundesbank"


def page(spec: dict) -> str:
    return f"https://statistiken.bundesbank.de/statistiken-de/zeitreihen/{spec['flow']}/{spec['key']}"


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: the Bundesbank source has no comparator countries; set compare = false")
    flow, key = series.fetch["flow"], series.fetch["key"]
    if key.split(".")[0] != series.freq:
        raise ValueError(f"Bundesbank {flow}.{key}: key frequency does not match freq = {series.freq!r}")
    js = net.get_json(f"{URL}/{flow}/{key}", {"format": "json", "startPeriod": SINCE[series.freq]})
    data = js["data"]
    found = data["dataSets"][0]["series"]
    if len(found) != 1:
        raise ValueError(f"Bundesbank {flow}.{key}: {len(found)} series in the answer; the key must fix every dimension")
    obs = next(iter(found.values()))["observations"]
    times = [d for d in data["structure"]["dimensions"]["observation"] if d["id"] == "TIME_PERIOD"]
    if len(times) != 1:
        raise ValueError(f"Bundesbank {flow}.{key}: no single TIME_PERIOD dimension")
    labels = [v["id"] for v in times[0]["values"]]
    out = []
    for i, row in obs.items():
        # Daily series list weekends and market holidays with no value.
        if row[0] is None:
            continue
        out.append((periods.check(labels[int(i)], series.freq), float(row[0])))
    out.sort()
    return {"PT": out}
