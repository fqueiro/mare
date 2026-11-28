"""INE, Statistics Portugal: the JSON indicator API.

fetch = { source = "ine", code = "<7-digit indicator code>", geo = "PT", where = { dim_3 = "T" } }

`Dim1=T` asks for every period. `where` picks one category in each further
dimension; exactly one row per period must match, or the spec is ambiguous.
Indicator codes and their dimensions are on https://www.ine.pt/xurl/indx/<code>.
"""

import time

from .. import net, periods

URL = "https://www.ine.pt/ine/json_indicador/pindica.jsp"
NAME = "INE"


def page(spec: dict) -> str:
    return f"https://www.ine.pt/xurl/indx/{spec['code']}"


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: INE has no comparator countries; set compare = false")
    spec = series.fetch
    geo, where = spec["geo"], spec.get("where", {})
    params = {"op": "2", "varcd": spec["code"], "Dim1": "T", "Dim2": geo, "lang": "PT"}
    for wait in (5, 20, 60, None):
        rec = net.get_json(URL, params)[0]
        if "Verdadeiro" in rec["Sucesso"]:
            break
        # Code 5 is INE's database connection failing on their side; it passes.
        transient = any(str(e.get("Cod")) == "5" for e in rec["Sucesso"].get("Falso", []))
        if not transient or wait is None:
            raise RuntimeError(f"INE refused {spec['code']}: {rec['Sucesso']}")
        time.sleep(wait)
    out = []
    for label, rows in rec["Dados"].items():
        hits = [r for r in rows if r["geocod"] == geo and all(r.get(k) == v for k, v in where.items())]
        if len(hits) != 1:
            extra = sorted({k for r in rows for k in r if k.startswith("dim_")} - set(where))
            raise ValueError(
                f"INE {spec['code']} {label}: {len(hits)} rows match {where}; "
                f"unfiltered dimensions: {extra}"
            )
        value = hits[0].get("valor")
        if value in (None, "", "x", "..", "-"):  # INE's marks for confidential or not available
            continue
        out.append((periods.from_ine_label(label, series.freq), float(value)))
    out.sort()
    return {"PT": out}
