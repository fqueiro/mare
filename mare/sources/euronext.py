"""Euronext: daily closing values of an index, from its historical-price download.

fetch = { source = "euronext", isin = "PTING0200002", mic = "XLIS" }

The download on Euronext's product page (live.euronext.com) serves about the
last two years only, so each run merges it into the previous file and the
history grows from there; on a first run it starts two years back. Days before
today only: a session still open would give a value that is not the close. A
close that differs from the one already stored stops the run: Euronext does not
revise closes, so a difference means something unexpected.
"""

import csv
import io
import json
from datetime import date, datetime, timedelta

from .. import net, sources

URL = "https://live.euronext.com/en/ajax/AwlHistoricalPrice/getFullDownloadAjax/{isin}-{mic}"
NAME = "Euronext"
HEADER = ["Date", "Open", "High", "Low", "Last", "Close", "Number of Shares", "Number of Trades", "Turnover"]


def page(spec: dict) -> str:
    return f"https://live.euronext.com/en/product/indices/{spec['isin']}-{spec['mic']}"


def _old(sid: str) -> dict[str, float]:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return {}
    return {p: float(v) for p, v in json.loads(path.read_text(encoding="utf-8"))["values"]["PT"]}


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: Euronext has no comparator countries; set compare = false")
    if series.freq != "D":
        raise ValueError(f"{series.id}: Euronext closes are daily; set freq = 'D'")
    spec = series.fetch
    today = date.today()
    params = {
        "format": "csv", "decimal_separator": ".", "date_form": "d/m/Y", "op": "", "adjusted": "",
        "base100": "", "startdate": (today - timedelta(days=730)).isoformat(), "enddate": today.isoformat(),
    }
    text = net.get_bytes(URL.format(**spec), params).decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    if len(rows) < 5 or rows[2] != [spec["isin"]] or rows[3] != HEADER:
        raise ValueError(f"Euronext {spec['isin']}: unexpected header {rows[:4]}")
    new = {}
    for r in rows[4:]:
        if not r:
            continue
        d = datetime.strptime(r[0], "%d/%m/%Y").date()
        if d < today:
            new[d.isoformat()] = float(r[5])
    if not new:
        raise ValueError(f"Euronext {spec['isin']}: the download holds no closes")
    old = _old(series.id)
    clash = {p: (old[p], v) for p, v in new.items() if p in old and abs(old[p] - v) > 0.005}
    if clash:
        raise ValueError(f"Euronext {spec['isin']}: closes differ from those stored: {dict(list(clash.items())[:3])}")
    return {"PT": sorted((old | new).items())}
