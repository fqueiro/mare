"""The European Commission's Weekly Oil Bulletin: pump prices with taxes, €/litre.

fetch = { source = "wob", product = "diesel" }     # or "euro95", petrol 95

The bulletin's history workbook, linked from its page by the file name below,
holds one row per Monday since 2005 and one column per country and product,
headed `<country>_price_with_tax_<product>`, in euros per 1000 litres for every
country. Portugal's figures are DGEG's national averages for that Monday. The
euro area is the column `EUR`; Greece is `GR`. A week the bulletin skipped (around
Christmas and Easter) has no row. The bulletin is sent out on Thursdays; until
the Wednesday after the next Monday no new row can exist, and a run keeps the
previous file without downloading the 4.5 MB workbook.
"""

import io
import json
import re
from datetime import date, datetime, timedelta

import openpyxl

from .. import net, sources

SITE = "https://energy.ec.europa.eu"
PAGE = f"{SITE}/data-and-analysis/weekly-oil-bulletin_en"
FILE = "Weekly_Oil_Bulletin_Prices_History_maticni_4web.xlsx"
SHEET = "Prices with taxes"
CODES = {"EA": "EUR", "EL": "GR"}  # our country codes, where the bulletin's differ
NAME = "Weekly Oil Bulletin"


def page(spec: dict) -> str:
    return PAGE


def _old(sid: str) -> dict | None:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    return json.loads(path.read_text(encoding="utf-8"))["values"] if path.exists() else None


def _workbook() -> openpyxl.Workbook:
    html = net.get_bytes(PAGE).decode("utf-8")
    links = set(re.findall(rf'href="(/document/download/[^"]+\?filename={re.escape(FILE)})"', html))
    if len(links) != 1:
        raise ValueError(f"Weekly Oil Bulletin page: {len(links)} links to {FILE}")
    data = net.get_bytes(SITE + links.pop(), timeout=180)
    return openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)


def fetch(series, geos):
    if series.freq != "W":
        raise ValueError(f"{series.id}: the bulletin is weekly; set freq = 'W'")
    old = _old(series.id)
    if old and all(g in old for g in ["PT", *geos]):
        last = date.fromisoformat(old["PT"][-1][0])
        if date.today() < last + timedelta(days=9):
            return {g: [tuple(o) for o in obs] for g, obs in old.items() if g in ["PT", *geos]}
    product = series.fetch["product"]
    wb = _workbook()
    if SHEET not in wb.sheetnames:
        raise ValueError(f"Weekly Oil Bulletin: no sheet {SHEET!r} in {wb.sheetnames}")
    rows = wb[SHEET].iter_rows(values_only=True)
    head, _, units = next(rows), next(rows), next(rows)
    col = {}
    for g in ["PT", *geos]:
        key = f"{CODES.get(g, g)}_price_with_tax_{product}"
        hits = [j for j, h in enumerate(head) if h == key]
        if len(hits) != 1 or units[hits[0]] != "1000 l":
            raise ValueError(f"Weekly Oil Bulletin: column {key} found {len(hits)} times, units {[units[j] for j in hits]}")
        col[g] = hits[0]
    out = {g: [] for g in col}
    seen = set()
    for r in rows:
        if not isinstance(r[0], datetime):
            continue  # blank rows and the notes under the table
        d = r[0].date().isoformat()
        if d in seen:
            raise ValueError(f"Weekly Oil Bulletin: {d} appears twice")
        seen.add(d)
        for g, j in col.items():
            v = r[j]
            if v is None:
                continue
            if not isinstance(v, (int, float)):
                raise ValueError(f"Weekly Oil Bulletin {d}, {head[j]}: {v!r}")
            out[g].append((d, round(v / 1000, 5)))
    for g, obs in out.items():
        if not obs:
            raise ValueError(f"Weekly Oil Bulletin: no {product} prices for {g}")
        obs.sort()
    return out
