"""INE, Statistics Portugal: the JSON indicator API.

fetch = { source = "ine", code = "<7-digit indicator code>", geo = "PT", where = { dim_3 = "T" },
          since = "2001" }

`Dim1=T` asks for every period. `where` picks one category in each further
dimension; exactly one row per period must match, or the spec is ambiguous.
`since` (optional) drops periods before it, for an indicator whose early rows
are duplicated in INE's data (0009797 has two rows for 2000-Q1).

fetch = { source = "ine", geo = "PT", parts = [
            { code = "0008086", where = { dim_3 = "T" }, month_dim = "dim_4" },
            { code = "0012094", where = { dim_3 = "T" } } ] }

`parts` reads several indicators in turn, a later one replacing an earlier one
where both have a period: it joins an annual table of past years to the table
of the current one. `month_dim` reads monthly values from an annual indicator
whose months are a dimension (codes 01 to 12; other codes, such as a total,
are ignored). Indicator codes
and their dimensions are on https://www.ine.pt/xurl/indx/<code>; the full
catalogue is https://www.ine.pt/ine/xml_indic.jsp?opc=2&lang=PT.

Several series share an indicator (the CPI's components all come from
0014648), so each indicator is fetched once per run and its answer reused; so
is its failure, so that an outage costs one round of retries per indicator, not
one per series. Requests time out after 30 seconds without an answer: INE
sometimes accepts connections and never answers, and the run has 30 minutes.
`timeout` (optional, seconds) gives a slow indicator longer, with one retry
instead of three so that an outage still costs little: INE takes 70 to 80
seconds to start answering the CPI's indicator, 0014648 (30 Nov 2026).
"""

import json
import re
import time

from .. import net, periods

URL = "https://www.ine.pt/ine/json_indicador/pindica.jsp"
NAME = "INE"
TIMEOUT = 30  # seconds without an answer before a request is retried
DOWN_AFTER = 2  # indicators failing in a row after their retries: INE's API is down
_cache: dict[tuple, dict] = {}
_failed: dict[tuple, Exception] = {}
_streak: list[Exception] = []  # consecutive indicators that failed in this run


MONTH_CODE = re.compile(r"^(0[1-9]|1[0-2])$")


def page(spec: dict) -> str:
    code = spec["parts"][-1]["code"] if "parts" in spec else spec["code"]
    return f"https://www.ine.pt/xurl/indx/{code}"


def _get(code: str, geo: str, timeout: int = TIMEOUT) -> dict:
    key = (code, geo)
    if key in _cache:
        return _cache[key]
    if key in _failed:
        e = _failed[key]
        raise RuntimeError(f"indicator {code} failed earlier in this run: {type(e).__name__}: {e}")
    # Each failing indicator costs about 85 seconds of retries; when INE's API is
    # down (28 Nov 2026) that would spend the run's whole fetch budget. After
    # DOWN_AFTER failures in a row the rest of INE is skipped for this run.
    if len(_streak) >= DOWN_AFTER:
        e = _streak[-1]
        raise RuntimeError(f"not fetched: INE's API failed for {len(_streak)} indicators in a row ({e})")
    params = {"op": "2", "varcd": code, "Dim1": "T", "Dim2": geo, "lang": "PT"}
    waits = (5, 20, 60, None) if timeout <= TIMEOUT else (20, None)
    try:
        for wait in waits:
            body = net.get_bytes(URL, params, timeout=timeout)
            # INE's API also answers 200 with an empty page while it is down
            # (Saturday evening, 28 Nov 2026); like code 5 below, that passes.
            if not body.strip():
                if wait is None:
                    raise RuntimeError(f"INE answered {code} with an empty page (its API is down)")
                time.sleep(wait)
                continue
            rec = json.loads(body.decode("utf-8"))[0]
            if "Verdadeiro" in rec["Sucesso"]:
                break
            # Code 5 is INE's database connection failing on their side; it passes.
            transient = any(str(e.get("Cod")) == "5" for e in rec["Sucesso"].get("Falso", []))
            if not transient or wait is None:
                raise RuntimeError(f"INE refused {code}: {rec['Sucesso']}")
            time.sleep(wait)
    except Exception as e:
        _failed[key] = e
        _streak.append(e)
        raise
    _streak.clear()
    _cache[key] = rec
    return rec


def _part(part: dict, geo: str, freq: str, timeout: int) -> dict[str, float]:
    """{period: value} from one indicator."""
    code, where, since = part["code"], part.get("where", {}), part.get("since", "")
    month_dim = part.get("month_dim")
    if month_dim and freq != "M":
        raise ValueError(f"INE {code}: month_dim gives monthly periods; set freq = 'M'")
    rec = _get(code, geo, timeout)
    out = {}
    for label, rows in rec["Dados"].items():
        if month_dim:
            year = periods.from_ine_label(label, "A")
            months = sorted({str(r.get(month_dim)) for r in rows if MONTH_CODE.match(str(r.get(month_dim)))})
            cells = [(f"{year}-{m}", [r for r in rows if str(r.get(month_dim)) == m]) for m in months]
        else:
            cells = [(periods.from_ine_label(label, freq), rows)]
        for p, rs in cells:
            if p < since:
                continue
            hits = [r for r in rs if r["geocod"] == geo and all(r.get(k) == v for k, v in where.items())]
            if len(hits) != 1:
                extra = sorted({k for r in rs for k in r if k.startswith("dim_")} - set(where) - {month_dim})
                raise ValueError(f"INE {code} {p}: {len(hits)} rows match {where}; unfiltered dimensions: {extra}")
            value = hits[0].get("valor")
            if value in (None, "", "x", "..", "-"):  # INE's marks for confidential or not available
                continue
            out[p] = float(value)
    return out


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: INE has no comparator countries; set compare = false")
    spec = series.fetch
    merged: dict[str, float] = {}
    for part in spec.get("parts") or [spec]:
        merged.update(_part(part, spec["geo"], series.freq, spec.get("timeout", TIMEOUT)))
    return {"PT": sorted(merged.items())}
