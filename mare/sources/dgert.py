"""DGERT's monthly reports on strike notices (avisos prévios de greve).

fetch = { source = "dgert", since = "2021-01", skip = ["2024-11"], runner = "local" }

DGERT, the Ministry of Labour's directorate for employment and labour relations,
publishes a PDF report each month (Relatorio-Avisos-Previos-Greve-YYYY.MM) whose
first table gives the strike notices communicated to it in the month and since
January, for that year and the one before. The PDFs sit at irregular upload
paths, so they are listed through the site's WordPress media API; a month
uploaded more than once (v1, v3) keeps its latest upload. The value is the
report's own total since January, shown as a running total against the same
point a year earlier (show = "ytd"): a month's own count is revised by later
reports, the total since January absorbs the revisions.

A run reads the reports of the months after the latest stored one and of the
last REREAD stored months, which DGERT sometimes uploads again, and keeps the
rest as stored. `skip` lists months whose report has no readable table; any
other report without one fails the fetch. `since` is 2021-01: the 2020 reports
are laid out differently.

DGERT's server sends an incomplete certificate chain, which Windows completes
and a Linux runner may not, so the series is fetched on the owner's machine
(runner = "local"), with certificate checks on. DGERT publishes no terms of use;
Maré republishes only the counts and names DGERT, as Lei 26/2016 on the reuse
of public-sector documents asks.
"""

import io
import json
import re
import urllib.error

from pypdf import PdfReader

from .. import net, sources

API = "https://www.dgert.gov.pt/wp-json/wp/v2/media"
NAME = "DGERT"
FILE = re.compile(r"Relatorio-Avisos-Previos-Greve-(\d{4})\.(\d{2})[^/]*\.pdf$")
# The table's head names its two years, in either order ("2023 2024" in most
# reports, "2024 2023" in some, a "(*)" after a year to date), then the line
# "janeiro Ano janeiro Ano", then the total row: the month and the year to date
# for each year, in the head's order.
ROW = re.compile(
    r"(20\d\d)\s*(?:\(\*\))?\s+(20\d\d)\s*(?:\(\*\))?\s*\n[^\n]*\n\s*"
    r"TOTAL Avisos pr.vios de greve\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)"
)
REREAD = 3


def page(spec: dict) -> str:
    return "https://www.dgert.gov.pt/dados-e-estatisticas-do-trabalho-e-contratacao-coletiva"


def _reports() -> dict[str, str]:
    """{month: url} of every monthly report, the latest upload of each."""
    found: dict[str, tuple[str, str]] = {}
    for n in range(1, 100):
        try:
            items = net.get_json(API, {"search": "Avisos Previos Greve", "per_page": 100, "page": n})
        except RuntimeError as e:
            # WordPress answers 400 for a page past the last.
            if isinstance(e.__cause__, urllib.error.HTTPError) and e.__cause__.code == 400 and n > 1:
                break
            raise
        if not items:
            break
        for m in items:
            k = FILE.search(m["source_url"])
            if k:
                month = f"{k.group(1)}-{k.group(2)}"
                if month not in found or m["date"] > found[month][0]:
                    found[month] = (m["date"], m["source_url"])
    else:
        raise ValueError("DGERT: more than 99 pages of media; the listing did not end")
    if not found:
        raise ValueError("DGERT: no strike-notice reports in the media listing")
    return {month: url for month, (_, url) in found.items()}


def _ytd(month: str, url: str) -> int | None:
    raw = net.get_bytes(url, timeout=120)
    if not raw.startswith(b"%PDF"):
        raise ValueError(f"DGERT {month}: {url} is not a PDF")
    text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)
    m = ROW.search(text)
    if not m:
        return None
    first, second = m.group(1), m.group(2)
    year = month[:4]
    if first == year:
        cur_month, cur_ytd = int(m.group(3)), int(m.group(4))
    elif second == year:
        cur_month, cur_ytd = int(m.group(5)), int(m.group(6))
    else:
        raise ValueError(f"DGERT {month}: the table is for {first} and {second}, not {year}")
    if cur_ytd < cur_month:
        raise ValueError(f"DGERT {month}: the year to date ({cur_ytd}) is below the month ({cur_month})")
    return cur_ytd


def _old(sid: str) -> dict[str, float]:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return {}
    return {p: float(v) for p, v in json.loads(path.read_text(encoding="utf-8"))["values"]["PT"]}


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: DGERT covers Portugal only; set compare = false")
    if series.freq != "M":
        raise ValueError(f"{series.id}: DGERT's reports are monthly; set freq = 'M'")
    since, skip = series.fetch["since"], set(series.fetch.get("skip", []))
    values = _old(series.id)
    reports = _reports()
    stored = sorted(values)
    recent = set(stored[-REREAD:])
    for month in sorted(reports):
        if month < since or month in skip:
            continue
        if stored and month <= stored[-1] and month not in recent:
            continue
        v = _ytd(month, reports[month])
        if v is None:
            raise ValueError(f"DGERT {month}: no table total in {reports[month]}; list the month in skip if the report cannot be read")
        values[month] = float(v)
    return {"PT": sorted(values.items())}
