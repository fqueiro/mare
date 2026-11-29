"""European patent applications per million inhabitants, by the country of
residence of the first applicant, from the European Patent Office.

fetch = { source = "epo", ref = "EU" }

Each March the EPO publishes, on its data-download page, a workbook of the last
ten years' applications per country, named after the edition and its years
("european-patent-applications-2016-2025-per-country-of-residence-of-the-
applicant-epo-technology-dashboard-2025.xlsx"); the newest is read. Counts are
divided by the population the national accounts use (Eurostat nama_10_pe), the
one GDP per head divides by. The EU line is the sum of its 27 members over their
population. Years that leave the ten-year window are kept from the previous file.
"""

import io
import json
import re
import warnings

import openpyxl

from .. import geo, net, periods, sources
from . import eurostat

PAGE = "https://www.epo.org/en/about-us/statistics/data-download"
NAME = "EPO"
WORKBOOK = re.compile(
    r"https://link\.epo\.org/web/about-us/statistics/european-patent-applications-(\d{4})-(\d{4})-per-country-of-"
    r"residence-of-the-applicant[^\"'\s]*\.xlsx"
)


def page(spec: dict) -> str:
    return PAGE


def _workbook() -> bytes:
    html = net.get_bytes(PAGE).decode("utf-8", "replace")
    found = sorted({(int(m.group(2)), m.group(0)) for m in WORKBOOK.finditer(html)})
    if not found:
        raise ValueError(f"EPO: no applications-per-country workbook linked from {PAGE}")
    return net.get_bytes(found[-1][1])


def _counts(raw: bytes) -> dict[str, dict[str, float]]:
    """{country: {year: applications}} from the workbook's single sheet."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # openpyxl warns about the file's styles
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    rows = list(wb.worksheets[0].iter_rows(values_only=True))
    head = next((i for i, r in enumerate(rows) if r and r[0] == "Country"), None)
    if head is None:
        raise ValueError("EPO workbook: no header row starting with 'Country'")
    years = [str(c) for c in rows[head][1:] if isinstance(c, int)]
    out = {}
    for r in rows[head + 1 :]:
        if not r or not isinstance(r[0], str) or len(r[0]) != 2:
            continue
        vals = [c for c in r[2:] if isinstance(c, (int, float))]
        if len(vals) != len(years):
            raise ValueError(f"EPO workbook: {r[0]} has {len(vals)} values for {len(years)} years")
        out[geo.from_iso2(r[0])] = dict(zip(years, map(float, vals)))
    return out


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "A":
        raise ValueError(f"{series.id}: EPO series are annual")
    ref = spec.get("ref", "EU")
    if ref not in ("EU", "none"):
        raise ValueError(f"{series.id}: the EPO source can draw the EU line or none, not {ref!r}")
    counts = _counts(_workbook())
    wanted = ["PT", *(g for g in geos if g != "EU")]
    missing = [g for g in [*wanted, *(geo.EU27 if "EU" in geos else ())] if g not in counts]
    if missing:
        raise ValueError(f"EPO workbook: no applications for {missing}")
    codes = wanted + (["EU27_2020", *(g for g in geo.EU27 if g not in wanted)] if "EU" in geos else [])
    pop = eurostat.table("nama_10_pe", {"unit": "THS_PER", "na_item": "POP_NC"}, codes, "A")
    out = {}
    for g in wanted:
        out[g] = {p: n / pop[g][p] * 1000 for p, n in counts[g].items() if pop[g].get(p)}
    if "EU" in geos:
        years = [p for p in pop["EU27_2020"] if all(p in counts[c] for c in geo.EU27)]
        out["EU"] = {p: sum(counts[c][p] for c in geo.EU27) / pop["EU27_2020"][p] * 1000 for p in years}
    # Keep the years the ten-year window has dropped.
    path = sources.DATA / "series" / f"{series.id}.json" if sources.DATA else None
    if path and path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))["values"]
        for g, obs in out.items():
            for p, v in old.get(g, []):
                obs.setdefault(p, v)
    return {g: sorted((periods.check(p, "A"), v) for p, v in obs.items()) for g, obs in out.items()}
