"""The Ministry of Justice's statistics (DGPJ), from its open-data API.

fetch = { source = "dgpj", table = "Policias/CriminalidadeRegistada/JSON/GetCrimesRegistadosAutoridadesPoliciais",
          where = { TipoCrimeN1 = "Total" }, value = "NumeroCrimes" }

Each table at apiestatisticas.justica.gov.pt/OpenData/api/PT/<table> is a list
of rows with the year (Ano), for quarterly tables the quarter (Trimestre:
"2.º trimestre", or "Total" for the year), the categories and the counts. The
fields in `where` pick one row per period: the published totals, never a sum
of categories, which would count subtotals twice. A quarterly series keeps the
quarters, an annual one the year's own row. DGPJ marks suppressed counts "..";
such a period is left out. The data are CC BY 4.0.
"""

import re

from .. import net

URL = "https://apiestatisticas.justica.gov.pt/OpenData/api/PT/"
NAME = "DGPJ, Ministério da Justiça"
QUARTER = re.compile(r"^([1-4])\.º trimestre$")


def page(spec: dict) -> str:
    return "https://estatisticas.justica.gov.pt/"


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: DGPJ covers Portugal only; set compare = false")
    if series.freq not in ("A", "Q"):
        raise ValueError(f"{series.id}: DGPJ tables are annual or quarterly")
    spec = series.fetch
    where, field = spec["where"], spec["value"]
    rows = net.get_json(URL + spec["table"])
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"DGPJ {spec['table']}: no rows")
    out: dict[str, float] = {}
    for r in rows:
        if any(str(r.get(k)) != str(v) for k, v in where.items()):
            continue
        quarter = r.get("Trimestre")
        if series.freq == "Q":
            m = QUARTER.match(str(quarter))
            if not m:
                continue  # the year's own row
            period = f"{r['Ano']}-Q{m.group(1)}"
        else:
            if quarter is not None and quarter != "Total":
                continue
            period = str(r["Ano"])
        v = str(r.get(field, ""))
        if v == "..":
            continue
        if not v.isdigit():
            raise ValueError(f"DGPJ {spec['table']} {period}: {field} = {v!r}")
        if period in out:
            raise ValueError(f"DGPJ {spec['table']} {period}: `where` matches more than one row")
        out[period] = float(v)
    if not out:
        raise ValueError(f"DGPJ {spec['table']}: no row matches {where}")
    return {"PT": sorted(out.items())}
