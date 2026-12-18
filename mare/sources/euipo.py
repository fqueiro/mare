"""EU trade mark applications by the applicant's country, from EUIPO's monthly
"Statistics for European Union Trade Marks" (PDF).

fetch = { source = "euipo", since = "2016",
          per = { dataset = "demo_pjanbroad", filters = { ... }, k = 100000, carry = true },
          ea = "members" }

EUIPO, the EU's intellectual property office, replaces one PDF at a fixed
address (URL) each month; the address has served every edition since at least
2017. The title page gives the edition's cut-off month ("1996-01 to 2026-11").
Section 2.4, Countries / Territories, opens with a table of the EU members: the
EU trade mark applications filed in each of the last three years (four in the
editions of 2019 and 2020), the total since 1996 (in those editions, the sum of
the years shown) and each member's share of that total. The PDF does not define
an application's country; EUIPO's practice is taken to be the first-named
applicant's address, not checked at the source. Eurostat no longer publishes
trade mark tables.

The PDF's text comes out of order, numbers away from their labels, so the table
is rebuilt from where each piece of text sits on the page: a number belongs to
the label on its printed line and to the column whose band it falls in, one
number per cell. An edition is used only if every column of the rows adds up
exactly to the printed total row and every printed share matches its count. The
rows must be the 27 members, plus, in older editions, the United Kingdom,
Gibraltar and Réunion, which count in the totals and are left out of the series.
Any other layout fails the fetch.

Only complete years enter the series: every year an edition shows but its last,
which counts only in an edition that runs to December. Later editions revise a
year by a few applications, so each run recomputes the years the current
edition shows; earlier years keep the values stored in series/<id>.json, from
the last edition that showed them, with the population of the run that computed
them (a later revision of the population does not reach them). When that file
lacks a year from `since` on, for any country (a first run, or a country
added), the editions in ARCHIVE, Internet Archive copies of the same address,
supply every year before the current edition's, each from the latest edition in
which it is complete. A change of `per` needs the old series file deleted, or
the stored years keep the old denominator.

`per` divides each year's count by the country's value in an annual Eurostat
table for the same year, times k. A year whose denominator is not published yet
is left out, unless per has carry = true: then it uses the latest published
year (the owner's rule for population, which Eurostat publishes by age months
into the year; the card says so). ea = "members" builds the euro area
(Eurostat's EA21) as its members' applications over their denominators, in the
years all 21 have both.
"""

import io
import json
import re

from pypdf import PdfReader

from .. import geo, net, periods, sources
from . import eurostat

URL = ("https://euipo.europa.eu/tunnel-web/secure/webdav/guest/document_library/contentPdfs/"
       "about_euipo/the_office/statistics-of-european-union-trade-marks_en.pdf")
NAME = "EUIPO"
# Internet Archive captures of URL: the editions to 2019-09, 2020-03, 2022-02, 2023-02
# and 2025-12, which hold every year from 2016 to 2025 complete. The capture of
# March 2017 has another layout, which this module does not read.
ARCHIVE = ("20191115035457", "20200411095518", "20220308144121", "20230403193645", "20260121185352")
WAYBACK = "https://web.archive.org/web/{}id_/" + URL
# Rows outside today's EU in older editions' table, in Eurostat's codes.
OUTSIDE = {"UK", "GI", "RE"}
CUTOFF = re.compile(r"1996-01 to (\d{4})-(\d{2})")
SECTION = re.compile(r"2\.4\s*-\s*1\s*/\s*\d")
LABEL = re.compile(r"\(([A-Z]{2})\) - \S")
NUM = re.compile(r"\d{1,3}(?:,\d{3})*")
PCT = re.compile(r"\d{1,3}\.\d{2}%")
YEAR = re.compile(r"(?:19|20)\d\d")
LINE = 3.0  # points: a number on a label's printed line sits this close to it vertically
BAND = 20.0  # points: a column's numbers start right of its heading's left edge less this
HEAD = 30.0  # points: the column headings sit this close above the first row
SHARE = 0.006  # printed shares have two decimals


def page(spec: dict) -> str:
    return URL


def _edition(raw: bytes, where: str) -> tuple[str, dict[str, dict[str, int]]]:
    """The edition's cut-off month and {country: {year: applications}} for the EU
    members, in the years complete in the edition; raises unless the table reconciles."""
    if not raw.startswith(b"%PDF"):
        raise ValueError(f"EUIPO {where}: not a PDF")
    pdf = PdfReader(io.BytesIO(raw))
    m = CUTOFF.search(pdf.pages[0].extract_text() or "")
    if not m:
        raise ValueError(f"EUIPO {where}: no cut-off month (1996-01 to YYYY-MM) on the title page")
    cut_year, cut_month = m.group(1), int(m.group(2))
    edition = f"{cut_year}-{cut_month:02d}"
    hits = [p for p in pdf.pages if SECTION.search(p.extract_text() or "")]
    if len(hits) != 1:
        raise ValueError(f"EUIPO {edition}: {len(hits)} first pages of section 2.4, expected one")
    chunks: list[tuple[float, float, str]] = []

    def visit(text, cm, tm, font, size):
        if text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            chunks.append((x, y, text.strip()))

    text = hits[0].extract_text(visitor_text=visit) or ""
    if "BREAKDOWN PER COUNTRY" not in text or "EUROPEAN UNION" not in text:
        raise ValueError(f"EUIPO {edition}: section 2.4 no longer opens with the EU's countries")

    labels = [(LABEL.match(t).group(1), y) for x, y, t in chunks if LABEL.match(t)]
    if not labels:
        raise ValueError(f"EUIPO {edition}: no country rows in section 2.4")
    top, bottom = max(y for _, y in labels), min(y for _, y in labels)
    head = sorted((x, t) for x, y, t in chunks
                  if 0 < y - top < HEAD and (YEAR.fullmatch(t) or t in ("All Years", "Σ", "%")))
    cols = [t if YEAR.fullmatch(t) else "ALL" if t in ("All Years", "Σ") else "PCT" for _, t in head]
    years = cols[:-2]
    if (len(years) < 2 or cols[-2:] != ["ALL", "PCT"]
            or years != [str(y) for y in range(int(years[0]), int(years[0]) + len(years))]
            or years[-1] != cut_year):
        raise ValueError(f"EUIPO {edition}: unexpected column headings {[t for _, t in head]}")
    edges = [x - BAND for x, _ in head]
    sigma = [y for x, y, t in chunks if t == "Σ" and y < bottom and x < edges[0]]
    if len(sigma) != 1:
        raise ValueError(f"EUIPO {edition}: {len(sigma)} total rows (Σ) below the countries, expected one")
    rows = labels + [("TOTAL", sigma[0])]
    codes = [c for c, _ in labels]
    if len(set(codes)) != len(codes):
        raise ValueError(f"EUIPO {edition}: a country appears twice in {codes}")

    table: dict[str, dict[str, float]] = {c: {} for c, _ in rows}
    for x, y, t in chunks:
        if x < edges[0] or not sigma[0] - LINE <= y <= top + LINE:
            continue
        if not (NUM.fullmatch(t) or PCT.fullmatch(t)):
            raise ValueError(f"EUIPO {edition}: {t!r} inside the table is not a number")
        on = [c for c, ry in rows if abs(ry - y) <= LINE]
        if len(on) != 1:
            raise ValueError(f"EUIPO {edition}: {t} at y = {y:.1f} lies on {len(on)} rows' lines")
        col = cols[max(i for i, e in enumerate(edges) if x >= e)]
        if col in table[on[0]]:
            raise ValueError(f"EUIPO {edition}: two numbers for {on[0]} in column {col}")
        if (col == "PCT") != bool(PCT.fullmatch(t)):
            raise ValueError(f"EUIPO {edition}: {t} for {on[0]} sits in column {col}")
        table[on[0]][col] = float(t.rstrip("%")) if col == "PCT" else int(t.replace(",", ""))
    for c, _ in rows:
        empty = [col for col in cols if col not in table[c]]
        if empty:
            raise ValueError(f"EUIPO {edition}: {c} has no number in column {empty}")
    for col in cols[:-1]:
        s = sum(table[c][col] for c in codes)
        if s != table["TOTAL"][col]:
            raise ValueError(f"EUIPO {edition}: column {col} adds up to {s}, the total row says {table['TOTAL'][col]:.0f}")
    for c in codes:
        share = 100 * table[c]["ALL"] / table["TOTAL"]["ALL"]
        if abs(share - table[c]["PCT"]) > SHARE:
            raise ValueError(f"EUIPO {edition}: {c}'s share is {share:.3f}%, printed {table[c]['PCT']}%")

    ours = {geo.from_iso2(c): c for c in codes}
    absent = sorted(set(geo.EU27) - set(ours))
    extra = sorted(set(ours) - set(geo.EU27) - OUTSIDE)
    if absent or extra:
        raise ValueError(f"EUIPO {edition}: the table lacks {absent} and has unknown rows {extra}")
    complete = years if cut_month == 12 else years[:-1]
    return edition, {g: {y: int(table[ours[g]][y]) for y in complete} for g in geo.EU27}


def _old(sid: str) -> dict[str, dict[str, float]]:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return {}
    values = json.loads(path.read_text(encoding="utf-8"))["values"]
    return {g: {p: float(v) for p, v in obs} for g, obs in values.items()}


def _archive(history: list[str]) -> dict[str, dict[str, int]]:
    """{country: {year: applications}} for the years in history, each from the
    latest edition in ARCHIVE in which it is complete."""
    # Short timeouts and one retry: a slow Internet Archive must not spend the run's fetch budget.
    editions = [_edition(net.get_bytes(WAYBACK.format(ts), timeout=60, waits=(10,)), f"capture {ts}")
                for ts in ARCHIVE]
    editions.sort(key=lambda e: e[0])
    if len({e for e, _ in editions}) != len(editions):
        raise ValueError(f"EUIPO: two captures in ARCHIVE are the same edition: {[e for e, _ in editions]}")
    out: dict[str, dict[str, int]] = {g: {} for g in geo.EU27}
    for _, counts in editions:
        for g, obs in counts.items():
            out[g].update({y: n for y, n in obs.items() if y in history})
    uncovered = [y for y in history if y not in out["PT"]]
    if uncovered:
        raise ValueError(f"EUIPO: no edition in ARCHIVE holds {uncovered} complete; add a later Internet Archive capture of {URL}")
    return out


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "A":
        raise ValueError(f"{series.id}: EUIPO's counts are taken by year; set freq = 'A'")
    members = "EA" in geos
    if members and spec.get("ea") != "members":
        raise ValueError(f'{series.id}: EUIPO publishes no euro-area row; set ea = "members"')
    if members and not spec.get("per"):
        raise ValueError(f"{series.id}: a euro area built from members needs per")
    since = periods.check(spec["since"], "A")
    wanted = ["PT", *(g for g in geos if g != "EA")]
    lines = wanted + (["EA"] if members else [])
    edition, counts = _edition(net.get_bytes(URL, timeout=120), "current edition")
    absent = [g for g in wanted if g not in counts]
    if absent:
        raise ValueError(f"{series.id}: EUIPO's table covers the EU members only, not {absent}")
    current = sorted(counts["PT"])
    if not current:
        raise ValueError(f"EUIPO {edition}: no complete year in the current edition")
    if since > current[0]:
        raise ValueError(f"{series.id}: since = {since} is after the current edition's first year, {current[0]}")

    old = _old(series.id)
    later = sorted({y for g in lines for y in old.get(g, {}) if y > current[-1]})
    if later:
        raise ValueError(f"EUIPO {edition}: series/{series.id}.json holds {later}, after the edition's "
                         f"last complete year {current[-1]}: the PDF went back to an older edition")
    history = [str(y) for y in range(int(since), int(current[0]))]
    fresh = counts
    reread = any(y not in old.get(g, {}) for g in lines for y in history)
    if reread:
        archived = _archive(history)
        fresh = {g: archived[g] | counts[g] for g in geo.EU27}

    per = spec.get("per")
    if per:
        if per.get("freq", "A") != "A":
            raise ValueError(f"{series.id}: EUIPO's counts are annual, so per needs an annual table")
        need = sorted(set(wanted) | (set(geo.EA21) if members else set()))
        den = eurostat.table(per["dataset"], per.get("filters", {}), need, "A")
        k, carry = per["k"], per.get("carry", False)
    else:
        den, k, carry = {}, 1, False

    def at(g: str, y: str) -> float | None:
        """The denominator for year y: its own, with carry the latest one before
        it, or None while it is not published."""
        if not per:
            return 1.0
        d = den.get(g, {})
        if d.get(y):
            return d[y]
        if d and y > max(d):
            return d[max(d)] if carry else None
        raise ValueError(f"Eurostat {per['dataset']}: no value for {g} in {y}, within its published years")

    out: dict[str, dict[str, float]] = {}
    for g in wanted:
        kept = {} if reread else {y: v for y, v in old.get(g, {}).items() if y in history}
        out[g] = kept | {y: k * n / d for y, n in fresh[g].items() if (d := at(g, y))}
    if members:
        kept = {} if reread else {y: v for y, v in old.get("EA", {}).items() if y in history}
        ea = {}
        for y in sorted(fresh["PT"]):
            ds = [at(g, y) for g in geo.EA21]
            if all(ds):
                ea[y] = k * sum(fresh[g][y] for g in geo.EA21) / sum(ds)
        out["EA"] = kept | ea

    result = {}
    for g, obs in out.items():
        ys = sorted(obs)
        if not ys or ys[0] != since or ys != [str(y) for y in range(int(since), int(ys[-1]) + 1)]:
            raise ValueError(f"EUIPO {series.id}: {g} has years {ys}, not a run from {since}")
        result[g] = [(y, obs[y]) for y in ys]
    return result
