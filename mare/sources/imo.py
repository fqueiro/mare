"""The International Mathematical Olympiad's official results (imo-official.org):
a team's points as a share of the most it could have scored, pooled over three
IMOs.

fetch = { source = "imo", runner = "local" }

The value for year t is a country's points in the IMOs of t-2, t-1 and t over
(its contestants in those IMOs x 42), in %: the average share of the maximum
its contestants scored. A team has at most six students whatever the country's
size, so this measures the average team and needs no population. A period is
the window's last IMO ("2026" is 2024-2026), and the series starts with
1989-1991, Portugal's first IMO being 1989. A country that missed an IMO pools
the ones it took part in, so a few values rest on one or two IMOs: Denmark's in
1991-1992, Greece's in 1993-1995, and those of Czechia, Slovakia, Slovenia,
Estonia and Lithuania, whose teams began in 1993, in 1993-1994.

The reference line (ref = "EA", the default) is the euro area's average team:
the points of the members (the 21 of 2026) that took part, over their
contestants x 42, pooled the same way, so that each member's team counts once
whatever the country's size. A member that missed an IMO adds nothing to
either side: the line pools 13 or 14 members in 1989-1992, before Estonia,
Latvia, Lithuania, Croatia, Slovenia and Slovakia had teams of their own, and
all but Malta, which has never taken part, in every IMO from 1998. ref = "none"
draws none.

A country's results come from its page of individual results
(results/individual/country/<IMO code>/), one row per contestant and IMO with
rank and points; only counts are kept, and no message quotes a row, since the
pages name the students and the run logs are public. A run first reads the
table of IMOs (results/). An IMO counts once its row there gives the medal
cut-offs, which the jury sets when the results are final; until then its rows
are left aside, so that partial results are never stored. If the latest IMO
that counts is the stored series' latest year,
the stored values are returned with no further request, so between IMOs the
site sees one request a run; otherwise every country's page is read again, one
a second (28 requests, about 30 seconds). The stored values of past IMOs are
therefore not read again until the next IMO: after changing this module, or to
take in a correction the IMO made to past results, delete the stored series
file to rebuild it.

The fetch fails on: an IMO from 1989 missing from the table of IMOs, worth
other than 42 points per contestant, or without medal cut-offs when it is not
the newest; a country whose IMOs from 1989 differ from
what ABSENT expects; a team of more than six; a problem scored above 7, or
problem scores that do not add up to a contestant's points; a contestant with
no rank, except the three Baltic teams of 1992, which the IMO lists as
unofficial and counts for no country; Malta listed as having taken part; a
changed page layout.
"""

import json
import re
import time
from datetime import UTC, datetime
from html import unescape

from .. import geo, net, sources

BASE = "https://www.imo-official.org"
NAME = "International Mathematical Olympiad"
FIRST_IMO = 1989  # Portugal's first IMO
WINDOW = 3  # IMOs pooled in each value
MAX_POINTS = 42  # per contestant: six problems worth 7, in every IMO since 1981
MAX_PROBLEM = 7
MAX_TEAM = 6
PAUSE = 1.0  # seconds between requests to the site

# IMO country codes and the names the site gives them; Eurostat's codes as keys.
CODES = {
    "AT": ("AUT", "Austria"), "BE": ("BEL", "Belgium"), "BG": ("BGR", "Bulgaria"), "CY": ("CYP", "Cyprus"),
    "CZ": ("CZE", "Czech Republic"), "DE": ("GER", "Germany"), "DK": ("DEN", "Denmark"),
    "EE": ("EST", "Estonia"), "EL": ("HEL", "Greece"), "ES": ("ESP", "Spain"), "FI": ("FIN", "Finland"),
    "FR": ("FRA", "France"), "HR": ("HRV", "Croatia"), "HU": ("HUN", "Hungary"), "IE": ("IRL", "Ireland"),
    "IT": ("ITA", "Italy"), "LT": ("LTU", "Lithuania"), "LU": ("LUX", "Luxembourg"), "LV": ("LVA", "Latvia"),
    "NL": ("NLD", "Netherlands"), "PL": ("POL", "Poland"), "PT": ("POR", "Portugal"),
    "RO": ("ROU", "Romania"), "SE": ("SWE", "Sweden"), "SI": ("SVN", "Slovenia"), "SK": ("SVK", "Slovakia"),
}
# EU members that have never taken part; the site's country list must not show them taking part.
NEVER = {"MT": "Malta"}

# The IMOs from 1989 each country missed, as the site lists them. Any other
# absence fails the fetch until this table says how to treat it, so that a team
# missing from an IMO is never mistaken for a page that lost its rows.
_BEFORE_1993 = frozenset(range(1989, 1993))
ABSENT = {
    # Czechoslovakia, Yugoslavia and the Soviet Union competed under their own
    # codes, not folded into their successors; the Baltic teams of 1992 were unofficial.
    "CZ": _BEFORE_1993, "SK": _BEFORE_1993, "SI": _BEFORE_1993, "HR": _BEFORE_1993,
    "EE": _BEFORE_1993, "LT": _BEFORE_1993, "LV": _BEFORE_1993,
    "DK": frozenset({1989, 1990}), "BE": frozenset({1990}), "EL": frozenset({1993}), "CY": frozenset({1993}),
    "LU": frozenset({1992, 1995, 1996, 1997}),
}
# Teams listed with points but no rank: the IMO counts them for no country.
UNOFFICIAL = {("EST", 1992), ("LTU", 1992), ("LVA", 1992)}

YEAR_LINK = re.compile(r'href="/results/team/year/(\d{4})/country/([A-Z]{3})/"')
CONTESTANT = re.compile(r'href="/results/contestant/(\d+)/"')


def page(spec: dict) -> str:
    return f"{BASE}/results/team/country/POR/"


def _get(path: str) -> str:
    return net.get_bytes(BASE + path, timeout=60).decode("utf-8")


def _txt(s: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ").strip()


def _table(html: str, where: str) -> tuple[list[str], list[list[str]]]:
    """The page's one table: the header keys (each th's data-sort attribute, or
    its text, repeated over its colspan) and the cells of each data row, which
    must line up with them."""
    tables = re.findall(r"<table.*?</table>", html, flags=re.DOTALL)
    if len(tables) != 1:
        raise ValueError(f"IMO {where}: expected one table, found {len(tables)}; the page layout has changed")
    rows = re.findall(r"<tr[^>]*>.*?</tr>", tables[0], flags=re.DOTALL)
    header = [r for r in rows if "<th" in r and "<td" not in r]
    if not header:
        raise ValueError(f"IMO {where}: no header row; the page layout has changed")
    heads = []
    for attrs, inner in re.findall(r"<th([^>]*)>(.*?)</th>", header[-1], flags=re.DOTALL):
        key = re.search(r'data-sort="([^"]+)"', attrs)
        span = re.search(r'colspan="(\d+)"', attrs)
        heads += [key.group(1) if key else _txt(inner)] * (int(span.group(1)) if span else 1)
    body = [re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.DOTALL) for r in rows if "<td" in r]
    if not body:
        raise ValueError(f"IMO {where}: the table has no rows")
    for i, cells in enumerate(body):
        if len(cells) != len(heads):
            raise ValueError(f"IMO {where}: row {i + 1} has {len(cells)} cells for {len(heads)} columns")
    return heads, body


def _col(heads: list[str], key: str, where: str) -> int:
    if heads.count(key) != 1:
        raise ValueError(f"IMO {where}: expected one column {key!r} in {heads}; the page layout has changed")
    return heads.index(key)


def _int(cell: str, what: str) -> int:
    # The message does not quote the cell: if the columns shifted, it could hold a student's name.
    s = _txt(cell)
    if not re.fullmatch(r"\d+", s):
        raise ValueError(f"IMO {what}: not a whole number; the page layout may have changed")
    return int(s)


def _editions(html: str) -> dict[int, int | None]:
    """The IMOs listed, each with its maximum points per contestant, or None
    while its results are not final: the jury sets the medal cut-offs when they are."""
    where = "table of IMOs"
    heads, body = _table(html, where)
    iy, im = _col(heads, "year", where), _col(heads, "maxPts", where)
    cuts = [_col(heads, k, where) for k in ("cutoffG", "cutoffS", "cutoffB")]
    out = {}
    for cells in body:
        y = _int(cells[iy], f"{where}, year")
        if y in out:
            raise ValueError(f"IMO {where}: {y} listed twice")
        final = all(re.fullmatch(r"\d+", _txt(cells[i])) for i in cuts)
        out[y] = _int(cells[im], f"{where}, {y} maximum") if final else None
    return out


def _check_never(html: str) -> None:
    heads, body = _table(html, "country list")
    i_n = _col(heads, "No. ofParticipations", "country list")
    for cells in body:
        name = re.search(r'data-table__country-full">(.*?)</span>', " ".join(cells), flags=re.DOTALL)
        if name is None:
            raise ValueError("IMO country list: a row without a country name; the page layout has changed")
        if _txt(name.group(1)) in NEVER.values() and _txt(cells[i_n]) not in ("", "0"):
            raise ValueError(f"IMO country list: {_txt(name.group(1))} has now taken part; add it to CODES and ABSENT")


def teams(g: str, latest: int, pending: set[int] = frozenset()) -> dict[int, tuple[int, int]]:
    """A country's contestants and points in each IMO from FIRST_IMO to `latest`,
    counted from its page of individual results; rows of the `pending` IMOs,
    whose results are not final, are left aside."""
    code, name = CODES[g]
    where = f"{code} page"
    html = _get(f"/results/individual/country/{code}/")
    title = re.search(r"<title>Individual Results – (.*?)</title>", html)
    if title is None or unescape(title.group(1)).strip() != name:
        raise ValueError(f"IMO {where}: the page is not {name}'s individual results")
    heads, body = _table(html, where)
    iy, ir, it = (_col(heads, k, where) for k in ("year", "rank", "total"))
    probs = [_col(heads, f"p{k}", where) for k in range(1, 7)]
    extra = [i for i, h in enumerate(heads) if re.fullmatch(r"p\d+", h) and i not in probs]
    counts: dict[int, list[int]] = {}
    seen: dict[int, set[str]] = {}
    for i, cells in enumerate(body):
        link = YEAR_LINK.search(cells[iy])
        if link is None or link.group(2) != code or _txt(cells[iy]) != link.group(1):
            raise ValueError(f"IMO {where}: row {i + 1} has no link to {code}'s team in its year")
        y = int(link.group(1))
        if y < FIRST_IMO or y in pending:
            continue
        what = f"{where}, {y}, row {i + 1}"
        if y > latest:
            raise ValueError(f"IMO {what}: {y} is not in the table of IMOs yet")
        rank = _txt(cells[ir])
        if rank == "":
            if (code, y) in UNOFFICIAL:
                continue
            raise ValueError(f"IMO {what}: a contestant with no rank")
        _int(cells[ir], f"{what}, rank")
        pts = _int(cells[it], f"{what}, points")
        scores = [_int(cells[j], f"{what}, problem score") for j in probs]
        if max(scores) > MAX_PROBLEM or sum(scores) != pts or any(_txt(cells[j]) for j in extra):
            raise ValueError(f"IMO {what}: a problem scored above {MAX_PROBLEM}, problem scores that do not add up "
                             "to the points, or a seventh problem scored")
        pid = CONTESTANT.search(" ".join(cells))
        if pid:
            if pid.group(1) in seen.setdefault(y, set()):
                raise ValueError(f"IMO {what}: a contestant listed twice")
            seen[y].add(pid.group(1))
        c = counts.setdefault(y, [0, 0])
        c[0] += 1
        c[1] += pts
    big = sorted(y for y, (n, _) in counts.items() if n > MAX_TEAM)
    if big:
        raise ValueError(f"IMO {where}: a team of more than {MAX_TEAM} in {big}")
    expected = set(range(FIRST_IMO, latest + 1)) - ABSENT.get(g, frozenset())
    if set(counts) != expected:
        raise ValueError(f"IMO {where}: took part in {sorted(set(counts) - expected)} and missed "
                         f"{sorted(expected - set(counts))} against what ABSENT expects; say how to treat it there")
    return {y: (n, p) for y, (n, p) in counts.items()}


def pooled(members: list[dict[int, tuple[int, int]]], latest: int) -> list[tuple[str, float]]:
    """Points over the maximum of all contestants, pooled over the members' teams
    in each window of WINDOW IMOs; a window none of them took part in has no value."""
    out = []
    for t in range(FIRST_IMO + WINDOW - 1, latest + 1):
        rs = [m[y] for m in members for y in range(t - WINDOW + 1, t + 1) if y in m]
        n = sum(r[0] for r in rs)
        if n:
            out.append((str(t), round(100 * sum(r[1] for r in rs) / (n * MAX_POINTS), 3)))
    return out


def _stored(sid: str) -> dict | None:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return None
    values = json.loads(path.read_text(encoding="utf-8"))["values"]
    return {g: [(p, float(v)) for p, v in obs] for g, obs in values.items()}


def fetch(series, geos):
    spec = series.fetch
    unknown = sorted(set(spec) - {"source", "ref", "runner"})
    if unknown:
        raise ValueError(f"{series.id}: unknown fetch keys {unknown} for the IMO source")
    if series.freq != "A":
        raise ValueError(f"{series.id}: IMO results are annual; set freq = 'A'")
    ref = spec.get("ref", "EA")
    if ref not in ("EA", "none"):
        raise ValueError(f"{series.id}: no IMO reference for ref = {ref!r}; use 'EA' or 'none'")
    ea = "EA" in geos
    wanted = list(dict.fromkeys(["PT", *(g for g in geos if g != "EA")]))
    missing = [g for g in wanted if g not in CODES]
    if missing:
        raise ValueError(f"{series.id}: no IMO team for {missing}")

    editions = _editions(_get("/results/"))
    newest = max(editions)
    if newest > datetime.now(UTC).year:
        raise ValueError(f"IMO table of IMOs: its latest IMO, {newest}, is in the future")
    # Only the newest IMO may still await its final results; its rows are left aside until then.
    pending = sorted(y for y, m in editions.items() if y >= FIRST_IMO and m is None)
    if pending not in ([], [newest]):
        raise ValueError(f"IMO table of IMOs: no medal cut-offs for the past IMOs {pending}")
    latest = newest - 1 if pending else newest
    gaps = [y for y in range(FIRST_IMO, latest + 1) if y not in editions]
    if gaps:
        raise ValueError(f"IMO table of IMOs: no IMO listed in {gaps}")
    other = {y: m for y, m in editions.items() if FIRST_IMO <= y <= latest and m != MAX_POINTS}
    if other:
        raise ValueError(f"IMO table of IMOs: maximum points per contestant other than {MAX_POINTS}: {other}")

    keys = {*wanted, *(["EA"] if ea else [])}
    stored = _stored(series.id)
    if stored and set(stored) == keys and stored["PT"][-1][0] == str(latest):
        return stored

    time.sleep(PAUSE)
    _check_never(_get("/countries/"))
    members = [g for g in geo.EA21 if g not in NEVER] if ea else []
    unknown_members = [g for g in members if g not in CODES]
    if unknown_members:
        raise ValueError(f"IMO: no IMO code for euro-area members {unknown_members}")
    results = {}
    for g in dict.fromkeys([*wanted, *members]):
        time.sleep(PAUSE)
        results[g] = teams(g, latest, set(pending))
    out = {g: pooled([results[g]], latest) for g in wanted}
    if ea:
        out["EA"] = pooled([results[m] for m in members], latest)
    return out
