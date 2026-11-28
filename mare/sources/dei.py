"""Banco de Portugal's daily economic activity indicator (DEI), from its workbook.

fetch = { source = "dei", file = "documents/2026-10/dei_e.xlsx", sheet = "EN",
          column = "DEI (weekly moving average)" }

The DEI tracks the year-on-year change in economic activity day by day, scaled
to GDP growth (Lourenço and Rua, 2021). The bank updates it on Thursdays with
data to the previous Sunday, and revises past days as late inputs arrive, so
each run reads the whole workbook. Its sheet has a date column and the columns
"DEI" (each day) and "DEI (weekly moving average)" (centred, so it ends three
days before the daily one; the days not yet covered read "#N/A"). There is no
row for 29 February, so each day has its date a year earlier to compare with.

The workbook's address carries the month it was first uploaded and changes
when the bank replaces the file. The indicator's page, where the link is, sits
behind a browser check that scripts cannot pass; the file itself does not. A 404
here means the address moved: copy the new link from the page into `file`.
"""

import io
from datetime import datetime

import openpyxl

from .. import net, periods

SITE = "https://www.bportugal.pt"
NAME = "Banco de Portugal"
NA = "#N/A"


def page(spec: dict) -> str:
    return f"{SITE}/en/publicacao/daily-economic-activity-indicator"


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: the DEI covers Portugal only; set compare = false")
    if series.freq != "D":
        raise ValueError(f"{series.id}: the DEI is daily; set freq = 'D'")
    spec = series.fetch
    data = net.get_bytes(f"{SITE}/sites/default/files/{spec['file']}")
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    if spec["sheet"] not in wb.sheetnames:
        raise ValueError(f"DEI workbook: no sheet {spec['sheet']!r} in {wb.sheetnames}")
    rows = wb[spec["sheet"]].iter_rows(values_only=True)
    head = next(rows)
    hits = [j for j, h in enumerate(head) if h == spec["column"]]
    if len(hits) != 1:
        raise ValueError(f"DEI workbook: column {spec['column']!r} found {len(hits)} times in {head}")
    j = hits[0]
    out, tail, prev = [], [], None
    for r in rows:
        if not isinstance(r[0], datetime):
            raise ValueError(f"DEI workbook: a row without a date: {r[:4]}")
        d = r[0].date()
        step = (d - prev).days if prev else 1
        leap = prev and prev.month == 2 and prev.day == 28 and d.month == 3 and d.day == 1
        if step != 1 and not (leap and step == 2):
            raise ValueError(f"DEI workbook: {d} follows {prev}")
        prev = d
        v = r[j]
        if v == NA:
            tail.append(d)
        elif isinstance(v, (int, float)) and not tail:
            out.append((periods.check(d.isoformat(), "D"), float(v)))
        else:
            raise ValueError(f"DEI workbook {d}: {v!r}" + (f" after {NA} on {tail[0]}" if tail else ""))
    if not out:
        raise ValueError("DEI workbook: no values")
    return {"PT": out}
