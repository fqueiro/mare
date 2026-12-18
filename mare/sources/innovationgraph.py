"""GitHub's Innovation Graph: developer activity by economy and quarter, from the
public data files (CC0) of the github/innovationgraph repository.

fetch = { source = "innovationgraph", file = "developers",
          per = { dataset = "<Eurostat table>", filters = { ... }, freq = "Q", k = 1000 },
          ea = "members" }

`file` names one of the repository's data files whose rows are an economy, a
year, a quarter and one count (developers, organizations, repositories,
git_pushes). GitHub places a developer in the economy of the IP address they
use most in the quarter, counts accounts and public repositories at the
quarter's end, active or not, and publishes no economy-quarter with fewer than
100 developers. Past quarters are not revised.

`per` divides each quarter by the economy's value in a Eurostat table, times k:
a quarterly table (freq = "Q") by the same quarter, an annual one (freq = "A")
by the same year. A quarter whose denominator is not published yet is left out,
unless per has carry = true: then periods after the latest published one use
that latest value (the owner's choice for population, which Eurostat publishes
by age more than a year late; the card says so). ea = "members" builds the
euro area as its members' counts over their denominators, in the quarters
where all 21 members have both; GitHub's own EU row is not used.
"""

import csv
import io

from .. import geo, net, periods
from . import eurostat

URL = "https://raw.githubusercontent.com/github/innovationgraph/main/data/"
NAME = "GitHub Innovation Graph"
FILES = ("developers", "organizations", "repositories", "git_pushes")
KEYS = ("iso2_code", "year", "quarter")


def page(spec: dict) -> str:
    return "https://innovationgraph.github.com/"


def _counts(name: str) -> dict[str, dict[str, float]]:
    """{economy: {quarter: count}} from one data file."""
    if name not in FILES:
        raise ValueError(f"Innovation Graph: file {name!r} is not one of {FILES}")
    rows = csv.DictReader(io.StringIO(net.get_bytes(URL + name + ".csv").decode("utf-8-sig")))
    value = [c for c in (rows.fieldnames or []) if c not in KEYS]
    if len(value) != 1 or not set(KEYS) <= set(rows.fieldnames or []):
        raise ValueError(f"Innovation Graph {name}.csv: expected {KEYS} and one count, got {rows.fieldnames}")
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        p = periods.check(f"{int(r['year'])}-Q{int(r['quarter'])}", "Q")
        g = geo.from_iso2(r["iso2_code"])
        if p in out.get(g, {}):
            raise ValueError(f"Innovation Graph {name}.csv: two rows for {g} {p}")
        out.setdefault(g, {})[p] = float(r[value[0]])
    return out


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "Q":
        raise ValueError(f"{series.id}: Innovation Graph series are quarterly")
    counts = _counts(spec["file"])
    members = "EA" in geos
    if members and spec.get("ea") != "members":
        raise ValueError(f'{series.id}: the Innovation Graph has no euro area; set ea = "members"')
    per = spec.get("per")
    if members and not per:
        raise ValueError(f"{series.id}: a euro area built from members needs per")
    wanted = ["PT", *(g for g in geos if g != "EA")]
    need = sorted(set(wanted) | (set(geo.EA21) if members else set()))
    absent = [g for g in need if g not in counts]
    if absent:
        raise ValueError(f"Innovation Graph {spec['file']}.csv has no rows for {absent}")
    if per:
        dfreq = per.get("freq", "A")
        if dfreq not in ("A", "Q"):
            raise ValueError(f"{series.id}: per freq must be A or Q, not {dfreq!r}")
        den = eurostat.table(per["dataset"], per.get("filters", {}), need, dfreq)
        key = (lambda p: p) if dfreq == "Q" else (lambda p: p[:4])
        k, carry = per["k"], per.get("carry", False)

        def at(g, p):
            """The denominator for period p: its own, or with carry the latest one before it."""
            d = den.get(g, {})
            if d.get(key(p)):
                return d[key(p)]
            if carry and d and key(p) > max(d):
                return d[max(d)]
            return None

        out = {g: {p: k * v / at(g, p) for p, v in counts[g].items() if at(g, p)} for g in wanted}
        if members:
            ea = {}
            for p in sorted({p for g in geo.EA21 for p in counts[g]}):
                if all(p in counts[g] and at(g, p) for g in geo.EA21):
                    ea[p] = k * sum(counts[g][p] for g in geo.EA21) / sum(at(g, p) for g in geo.EA21)
            out["EA"] = ea
    else:
        out = {g: counts[g] for g in wanted}
    result = {}
    for g, obs in out.items():
        if not obs:
            raise ValueError(f"Innovation Graph {series.id}: {g} has no values")
        result[g] = sorted(obs.items())
    return result
