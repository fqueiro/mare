"""Eurostat's dissemination API (JSON-stat 2.0).

fetch = { source = "eurostat", dataset = "<code>", filters = { unit = "RCH_A", ... },
          ea = "EA21", missing = ["EL"] }

Filters must fix every dimension but the countries and time, so the answer
holds one series per country. Eurostat replaces whole tables on classification
changes (the HICP moved to prc_hicp_minr in 2026); the staleness check catches a
table that stopped.

Optional keys:
    ref       the reference line the chart draws: "EA" (the default), "EU" (the
              EU27), or "none"
    ea        the euro-area code to request when the table lacks the moving-
              composition "EA" (tables rebuilt in 2026 often carry only "EA21");
              its values are stored under "EA" all the same. ea = "members"
              builds the euro area from its members (Eurostat's EA21) for a
              table that has none, which only a share or a per ratio allows:
              the members' numerators added up over their denominators added
              up, in the periods that cover at least MEMBERS_SHARE of the members
    ea_share  that fraction for this series, where a member with a value far from
              the others' would make the euro area jump in a period it misses:
              0.95 needs 20 of the 21
    ref_code  the code to request for the reference when it is neither of those;
              stored under the ref's key
    missing   comparator countries the table does not publish; they are not
              requested and the chart lacks their lines. Listing them here keeps
              the gap visible in tracking.toml instead of failing every run
    country   the dimension that holds the countries, when it is not geo
              ("citizen": Portuguese citizens living elsewhere in the EU)
    share     a percentage computed over one dimension left open:
              { dim = "isced11", num = { "ED5-8" = 1 }, den = { TOTAL = 1 } }
              is 100 x (sum of weight x value over num) / (same over den); a
              weight of -1 subtracts a category, so jobs in firms of 50 or more
              are TOTAL minus the classes below 50. Without den it is the
              weighted sum itself, a count: { dim = "nace_r2", num = { J62 = 1,
              J63 = 1 } } adds two activities. A period lacking any weighted
              category is left out
    relative  an aggregate ("EU27_2020") that every country's value is divided
              by, period by period, times 100: median income as a % of the EU's
    per       { dataset, filters, k }: every country's value divided by its value
              in that table for the same period, times k; first permits over
              the population, k = 1000, give permits per 1,000 residents
    rebase    a year ("2019"): every country's index divided by its own mean
              over that year's periods, times 100. A comparator without that
              year fails the fetch; list it in missing
    scale     a factor applied to every value (0.001 writes counts in thousands)
    shift     whole years added to annual periods: -1 dates an income survey by
              the year whose income it records
    since     the first period kept ("2021"), for tables whose earlier years
              are not comparable with the later ones
    parts     a list of { dataset, filters, share } read in turn; a later part
              replaces an earlier one where both have a period. It joins a table
              that stopped to the one that replaced it
    drop_flags  status flags whose cells are left out (["u"]: low reliability)
    complete  for a share: a country's period is left out when its denominator
              is below this fraction of the previous period's. Eurostat fills
              some tables country by country, and a year published for a few
              countries of residence would otherwise give a share of a fraction
              of the population
"""

from .. import geo, net, periods
from . import START

URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
SINCE = {"D": START[:10], "W": START[:10], "M": START[:7], "Q": START[:4] + "-Q1", "S": START[:4] + "-S1",
         "A": START[:4]}
NAME = "Eurostat"
REF_CODES = {"EU": "EU27_2020"}
MEMBERS_SHARE = 0.75


def page(spec: dict) -> str:
    dataset = spec["parts"][-1]["dataset"] if "parts" in spec else spec["dataset"]
    return f"https://ec.europa.eu/eurostat/databrowser/view/{dataset}/default/table"


def table(dataset: str, filters: dict, wanted: list[str], freq: str, share: dict | None = None,
          country: str = "geo", drop_flags: tuple = (), complete: float = 0, parts: bool = False,
          url: str = URL, time: str = "time") -> dict:
    """{code: {period: value}} for the requested codes, one value per country and
    period; with a share and parts = True, {code: {period: (numerator,
    denominator)}}. Other sources use it for Eurostat's population, and
    mare/sources/taxud.py for the Commission's tax statistics, served in the same
    format at another `url` with an upper-case `time` dimension."""
    params = [("format", "JSON"), ("lang", "EN"), ("sinceTimePeriod", SINCE[freq])]
    params += [(k, v) for k, v in filters.items()]
    params += [(country, g) for g in wanted]
    js = net.get_json(url + dataset, params)
    if "error" in js:
        raise RuntimeError(f"Eurostat {dataset}: {js['error']}")
    ids, size = js["id"], js["size"]
    if country not in ids:
        raise ValueError(f"Eurostat {dataset}: no dimension {country!r}")
    open_dims = {country, time} | ({share["dim"]} if share else set())
    loose = [d for d, n in zip(ids, size) if d not in open_dims and n != 1]
    if loose:
        raise ValueError(f"Eurostat {dataset}: filters leave {loose} open")
    stride = {}
    acc = 1
    for d, n in reversed(list(zip(ids, size))):
        stride[d] = acc
        acc *= n
    pos = {d: js["dimension"][d]["category"]["index"] for d in open_dims}
    absent = [g for g in wanted if g not in pos[country]]
    if absent:
        raise ValueError(f"Eurostat {dataset}: no data for {absent}")
    values = js["value"]
    status = js.get("status", {})

    def at(g: str, t: str, cat: str | None = None) -> float | None:
        k = pos[country][g] * stride[country] + pos[time][t] * stride[time]
        if cat is not None:
            k += pos[share["dim"]][cat] * stride[share["dim"]]
        v = values.get(str(k))
        if v is None or any(f in status.get(str(k), "") for f in drop_flags):
            return None
        return float(v)

    if share:
        cats = set(share["num"]) | set(share.get("den", {}))
        unknown = cats - set(pos[share["dim"]])
        if unknown:
            raise ValueError(f"Eurostat {dataset}: {share['dim']} has no {sorted(unknown)}")
    out = {}
    for g in wanted:
        obs = {}
        prev_den = None
        for t in sorted(pos[time]):
            if not share:
                v = at(g, t)
            else:
                got = {c: at(g, t, c) for c in cats}
                if any(x is None for x in got.values()):
                    continue
                num = sum(w * got[c] for c, w in share["num"].items())
                den = sum(w * got[c] for c, w in share.get("den", {}).items())
                partial = complete and prev_den and den < complete * prev_den
                prev_den = den
                if "den" not in share:
                    v = num
                elif not den or partial:
                    continue
                else:
                    v = (num, den) if parts else 100 * num / den
            if v is not None:
                obs[periods.check(t, freq)] = v
        out[g] = obs
    return out


def fetch(series, geos, url: str = URL, time: str = "time", country_dim: str = "geo"):
    """The series' values by country. Another source served in Eurostat's format
    (mare/sources/taxud.py) passes its own `url` and dimension names."""
    spec = series.fetch
    skip = set(spec.get("missing", []))
    unknown = skip - set(geos)
    if unknown:
        raise ValueError(f"{series.id}: missing lists {sorted(unknown)}, which are not comparators")
    ref = spec.get("ref", "EA")
    parts = spec.get("parts") or [{k: spec[k] for k in ("dataset", "filters", "share") if k in spec}]
    per = spec.get("per")
    members = ref == "EA" and spec.get("ea") == "members" and "EA" in geos
    if members and not (per or all("share" in p for p in parts)):
        raise ValueError(f"{series.id}: ea = \"members\" builds the euro area for shares and per ratios only")
    if members and not per and any("den" not in p["share"] for p in parts if "share" in p):
        raise ValueError(f"{series.id}: a summed share is a count; building the euro area needs per")
    # The codes requested, and the key each is stored under.
    stored = {}
    for g in ["PT", *(g for g in geos if g not in skip)]:
        if g == ref and members:
            continue
        if g == ref:
            code = spec.get("ref_code") or (spec.get("ea", "EA") if ref == "EA" else REF_CODES[ref])
        else:
            code = g
        stored[code] = g
    relative = spec.get("relative")
    extra = [m for m in geo.EA21 if m not in stored] if members else []
    wanted = list(stored) + ([relative] if relative and relative not in stored else []) + extra
    country = spec.get("country", country_dim)
    merged: dict[str, dict] = {code: {} for code in wanted}
    for part in parts:
        got = table(part["dataset"], part.get("filters", {}), wanted, series.freq, part.get("share"), country,
                    tuple(spec.get("drop_flags", [])), spec.get("complete", 0), parts=members and not per,
                    url=url, time=time)
        for code, obs in got.items():
            merged[code].update(obs)
    # With per, every value becomes k x value / denominator; the euro area built
    # from members adds up both sides first, as for a share.
    k = per["k"] if per else 100
    if per:
        den = table(per["dataset"], per.get("filters", {}), list(merged), series.freq, country=country,
                    url=url, time=time)
        pairs = {c: {p: (v, den[c][p]) for p, v in obs.items() if den[c].get(p)} for c, obs in merged.items()}
        merged = pairs if members else {c: {p: k * n / d for p, (n, d) in obs.items()} for c, obs in pairs.items()}
    if members:
        ea = {}
        need = spec.get("ea_share", MEMBERS_SHARE) * len(geo.EA21)
        for p in sorted({p for m in geo.EA21 for p in merged[m]}):
            have = [m for m in geo.EA21 if p in merged[m]]
            if len(have) >= need:
                ea[p] = k * sum(merged[m][p][0] for m in have) / sum(merged[m][p][1] for m in have)
        merged = {c: {p: k * n / d for p, (n, d) in obs.items()} for c, obs in merged.items()}
        merged["EA (members)"] = ea
        stored["EA (members)"] = "EA"
    if relative:
        base = merged[relative]
        merged = {c: {p: 100 * v / base[p] for p, v in obs.items() if base.get(p)} for c, obs in merged.items()}
    rebase = spec.get("rebase")
    if rebase:
        for code in stored:
            year = [v for p, v in merged[code].items() if p[:4] == rebase]
            if not year:
                raise ValueError(f"Eurostat {series.id}: {code} has no values in {rebase} to rebase on; list it in missing")
            mean = sum(year) / len(year)
            merged[code] = {p: 100 * v / mean for p, v in merged[code].items()}
    scale = spec.get("scale", 1)
    shift = spec.get("shift", 0)
    if shift and series.freq != "A":
        raise ValueError(f"{series.id}: shift applies to annual series only")
    since = spec.get("since")
    out = {}
    for code, g in stored.items():
        obs = sorted(
            (str(int(p) + shift) if shift else p, scale * v)
            for p, v in merged[code].items()
            if not since or p >= since
        )
        if not obs:
            raise ValueError(f"Eurostat {series.id}: {code} is listed but has no values")
        out[g] = obs
    return out
