"""The ECB Data Portal's SDMX REST API (SDMX-JSON).

fetch = { source = "ecb", flow = "FM", key = "M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA" }
fetch = { source = "ecb", flow = "DWA", key = "Q.{geo}.S14._Z._Z.NWA.T10.PT.S.N",
          ea = "I9", missing = ["PL"] }

The key fixes every dimension of the dataflow, so the answer holds one series.
Its first part is the frequency, which must match the series' freq. A series and
its definition are on https://data.ecb.europa.eu/data/datasets/<flow>/<flow>.<key>.

A key with {geo} is fetched once per country, Portugal first, for a series with
comparators: the ECB writes Greece GR, and `ea` names the euro-area code of the
flow ("I9" in the distributional accounts). `missing` lists the comparator
countries the flow does not cover.
"""

from .. import net, periods
from . import START

URL = "https://data-api.ecb.europa.eu/service/data"
SINCE = {"D": START[:10], "W": START[:10], "M": START[:7], "Q": START[:4] + "-Q1", "A": START[:4]}
NAME = "BCE / ECB"
CODES = {"EL": "GR"}


def page(spec: dict) -> str:
    key = spec["key"].replace("{geo}", "PT")
    return f"https://data.ecb.europa.eu/data/datasets/{spec['flow']}/{spec['flow']}.{key}"


def fetch(series, geos):
    spec = series.fetch
    if "{geo}" not in spec["key"]:
        if geos:
            raise ValueError(f"{series.id}: an ECB key without {{geo}} holds one country; set compare = false")
        return {"PT": _one(series, spec["flow"], spec["key"])}
    skip = set(spec.get("missing", []))
    unknown = skip - set(geos)
    if unknown:
        raise ValueError(f"{series.id}: missing lists {sorted(unknown)}, which are not comparators")
    out = {}
    for g in ["PT", *(g for g in geos if g not in skip)]:
        if g == "EA":
            if "ea" not in spec:
                raise ValueError(f"{series.id}: a {{geo}} key with the euro area needs ea, the flow's euro-area code")
            code = spec["ea"]
        else:
            code = CODES.get(g, g)
        out[g] = _one(series, spec["flow"], spec["key"].format(geo=code))
    return out


def _one(series, flow: str, key: str) -> list[tuple[str, float]]:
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
    if not out:
        raise ValueError(f"ECB {flow}.{key}: no values")
    return out
