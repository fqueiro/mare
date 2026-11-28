"""INE, Statistics Portugal: the JSON indicator API.

fetch = { source = "ine", code = "<7-digit indicator code>", geo = "PT", where = { dim_3 = "T" },
          since = "2001" }

`Dim1=T` asks for every period. `where` picks one category in each further
dimension; exactly one row per period must match, or the spec is ambiguous.
`since` (optional) drops periods before it, for an indicator whose early rows
are duplicated in INE's data (0009797 has two rows for 2000-Q1). Indicator codes
and their dimensions are on https://www.ine.pt/xurl/indx/<code>; the full
catalogue is https://www.ine.pt/ine/xml_indic.jsp?opc=2&lang=PT.

Several series share an indicator (the CPI's components all come from
0014648), so each indicator is fetched once per run and its answer reused.
"""

import time

from .. import net, periods

URL = "https://www.ine.pt/ine/json_indicador/pindica.jsp"
NAME = "INE"
_cache: dict[tuple, dict] = {}


def page(spec: dict) -> str:
    return f"https://www.ine.pt/xurl/indx/{spec['code']}"


def _get(code: str, geo: str) -> dict:
    key = (code, geo)
    if key in _cache:
        return _cache[key]
    params = {"op": "2", "varcd": code, "Dim1": "T", "Dim2": geo, "lang": "PT"}
    for wait in (5, 20, 60, None):
        rec = net.get_json(URL, params)[0]
        if "Verdadeiro" in rec["Sucesso"]:
            break
        # Code 5 is INE's database connection failing on their side; it passes.
        transient = any(str(e.get("Cod")) == "5" for e in rec["Sucesso"].get("Falso", []))
        if not transient or wait is None:
            raise RuntimeError(f"INE refused {code}: {rec['Sucesso']}")
        time.sleep(wait)
    _cache[key] = rec
    return rec


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: INE has no comparator countries; set compare = false")
    spec = series.fetch
    geo, where, since = spec["geo"], spec.get("where", {}), spec.get("since", "")
    rec = _get(spec["code"], geo)
    out = []
    for label, rows in rec["Dados"].items():
        p = periods.from_ine_label(label, series.freq)
        if p < since:
            continue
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
        out.append((p, float(value)))
    out.sort()
    return {"PT": out}
