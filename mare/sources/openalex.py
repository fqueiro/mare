"""OpenAlex: research works among the world's 10% most cited in their field and year,
per resident, by country and publication year, for a group of fields, counted
fractionally.

fetch = { source = "openalex", fields = [27, 29, 35, 36, 34],
          per = { dataset = "demo_pjanbroad", filters = { sex = "T", age = "Y15-64", unit = "NR" },
                  k = 1000000, carry = true },
          ea = "members", runner = "local" }

What counts. Works of type article, review, conference-paper or book-chapter that
OpenAlex flags in the top 10% (citation_normalized_percentile.is_in_top_10_percent):
it ranks each work among the works of the same type, publication year and subfield
by the citations received in the publication year and the three following years,
and recomputes the ranks every night. Only works with a topic get a percentile, and
a work with no citation in the window is never in the top 10%.

Fields. Each work has one primary topic, and that topic's field (one of 26) is the
work's field. `fields` lists OpenAlex field ids (https://openalex.org/fields/<id>);
the series counts the works whose primary topic lies in one of them, so groups that
share no field split the works between them and add up. Every field is fetched and
cached on its own and the groups are summed here, so regrouping sends no query.

Countries. A work's countries are its authors' affiliation countries
(authorships.countries: from institutions OpenAlex matched, or read from the
affiliation text when none matched). Fractional counting: a work with authors in
k distinct countries gives 1/k to each; a work with no author country gives
nothing. One query per field groups its top-10% works by publication year, by k
(countries_distinct_count) and by country; a country's count at level k, divided
by k and summed over k, is its fractional count. OpenAlex returns at most CAP
groups per level, largest first: an EU member absent from a level of CAP groups may
have been cut, and raises; absent from a smaller level, it had none there (a small
member in a small field: Malta in two fifths of the field-years 2000-2022). Each
answer must add up: its years to the query's count, the k levels to the year's
count, and at a level of fewer than CAP groups the countries to k times the
level's works (within TOLERANCE).

Per person. `per` divides by a Eurostat table times k, the value of the same year
(population on 1 January of the publication year). A year after the latest one
published is left out, unless carry = true: then it uses the latest (the owner's
rule for population; it matters only if Eurostat falls years behind). A missing
value for Portugal or a comparator in an earlier year raises. ea = "members" builds
the euro area (EA21) as its members' fractional counts over their population, in
the years all 21 have one: from 2001, since Eurostat has no Croatian population for
1 January 2000.

Years. From 2000 to the latest year whose citation window has ended, the current
year minus WINDOW (2022 in 2026; 2023 from 1 January 2027). Later years are left
out: their ranks still move as citations come in.

Runs. Without an API key OpenAlex gives each network (one IPv4 address) USD 0.10 of
requests a day, 1,000 grouped queries, shared by everyone on it, with a reset time
of its own; GitHub's runners share addresses, so this runs on the owner's machine
(runner = "local"), without a key. Results are cached per field and year in
cache/openalex/field_<id>.json beside the data folder and shared by every series
that uses the field. A year is fetched once, except the latest RECENT, which are
fetched again in the first run of each month (late-indexed citations and the
nightly re-ranking still move them). A field's missing and due years come in one
query (about 5 MB for Medicine, the largest field, over 23 years), so a first
backfill costs one query per field and a month's refresh the same. A run with
nothing due sends no request to OpenAlex. Before each query the module reads the
field's record, which is free, checks its name against the cache's and reads the
network's remaining allowance from its headers: below RESERVE credits, or after
RUN_QUERIES queries in this process, it stops. A stop, or OpenAlex's answer that
the daily allowance is spent, keeps the cache and raises for every series whose
years are not all cached and current; the next run continues. A series is
published only when all its years are.

On a refresh, a field-year's count of top-10% works worldwide that moves by more
than MOVE raises: OpenAlex has probably changed its classification or percentiles,
and the field's cache file must be deleted (to fetch it again whole) once that is
understood.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import geo, net, periods, sources
from . import START, eurostat

NAME = "OpenAlex"
API = "https://api.openalex.org/"
LISBON = ZoneInfo("Europe/Lisbon")  # the owner's calendar: a month's refresh starts on its first day there
TYPES = "type:article|review|conference-paper|book-chapter"
TOP10 = "citation_normalized_percentile.is_in_top_10_percent:true"
GROUP_BY = "publication_year,countries_distinct_count,authorships.countries"
COUNTRY = "https://openalex.org/countries/"
# What a cached year was computed with; a field cached under another method is fetched again.
METHOD = f"{TYPES},{TOP10}; group_by {GROUP_BY}; fractional 1/k"
FIRST = int(START[:4])
WINDOW = 4  # the publication year and the three following: the citation window of the percentile
RECENT = 2  # the latest complete years, fetched again each month
SPAN = 30  # most years in one query; 23 years of Medicine are about 5 MB
CAP = 200  # groups per level that OpenAlex returns at most
TOLERANCE = 0.001  # of k x N_k; every uncut level of the 2000-2025 answers adds up exactly
MOVE = 0.15  # largest change of a field-year's world count on a refresh
RESERVE = 100  # credits left for the network's other users; a grouped query costs 1 of the 1,000 a day
RUN_QUERIES = 60  # grouped queries a run may send; a full backfill of 26 fields needs 26
WAITS = (5, 30)  # seconds before the second and third attempts after a server error or no answer
SPEC_KEYS = {"source", "fields", "per", "ea", "runner"}
PER_KEYS = {"dataset", "filters", "k", "carry"}

# State of this process's run, which fetches every series of the source in turn.
_RUN: dict = {"queries": 0, "stop": None}
_POPULATION: dict = {}


class Stop(RuntimeError):
    """The run's or the network's allowance is spent; the cache is kept and the next run continues."""


def page(spec: dict) -> str:
    return "https://openalex.org/"


def _today():
    return datetime.now(LISBON).date()


def _say(text: str) -> None:
    print(f"         OpenAlex: {text}", flush=True)


def _write(path: Path, text: str) -> None:
    """Whole or not at all, so an interrupted run leaves no half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    os.replace(part, path)


def _get(path: str, params: dict | None = None) -> tuple[dict, dict]:
    """(answer, headers) of one request. A 429 for the spent daily allowance stops the
    run; a 429 for the per-second limit waits its Retry-After; server errors and no
    answer are retried after WAITS."""
    url = API + path + (f"?{urllib.parse.urlencode(params)}" if params else "")
    errors = 0
    for _ in range(len(WAITS) + 6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=net.HEADERS), timeout=300) as r:
                return json.loads(r.read().decode("utf-8")), dict(r.headers)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 429:
                # The documented body carries "reason": "daily_budget"; matched as text, wherever it sits.
                if "daily_budget" in body:
                    _RUN["stop"] = (f"OpenAlex's daily allowance for this network is spent; it refills in "
                                    f"{e.headers.get('X-RateLimit-Reset', '?')} s")
                    raise Stop(_RUN["stop"]) from e
                time.sleep(min(float(e.headers.get("Retry-After") or 1), 10))
                continue
            if e.code < 500 or errors == len(WAITS):
                raise RuntimeError(f"HTTP {e.code} from {url}: {body[:300]}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if errors == len(WAITS):
                raise RuntimeError(f"no answer from {url}: {e}") from e
        time.sleep(WAITS[errors])
        errors += 1
    raise RuntimeError(f"OpenAlex kept answering 429 (per-second limit) to {url}")


def _field(fid: int) -> tuple[str, int]:
    """The field's name, from its record (free), and the network's credits left today."""
    js, headers = _get(f"fields/{fid}")
    if js.get("id") != f"https://openalex.org/fields/{fid}" or not isinstance(js.get("display_name"), str):
        raise ValueError(f"OpenAlex fields/{fid}: unexpected record {str(js)[:200]}")
    left = headers.get("X-RateLimit-Remaining")
    if left is None:
        raise ValueError(f"OpenAlex fields/{fid}: no X-RateLimit-Remaining header, so the allowance cannot be "
                         f"watched; headers {sorted(headers)}")
    return js["display_name"], int(left)


def _years(fid: int, a: int, b: int, js: dict) -> dict[str, dict]:
    """{year: {works, no_country, frac, full}} for the EU27 members from one answer."""
    where = f"OpenAlex field {fid}, {a}-{b}"
    if not isinstance(js.get("group_by"), list) or not isinstance(js.get("meta", {}).get("count"), int):
        raise TypeError(f"{where}: the answer has no group_by list or meta.count; keys {sorted(js)}")
    out: dict[str, dict] = {}
    for yg in js["group_by"]:
        y, ks = periods.check(str(yg["key"]), "A"), yg["groups"]
        if not a <= int(y) <= b or y in out:
            raise ValueError(f"{where}: unexpected or repeated year group {y}")
        if len(ks) >= CAP or sum(kg["count"] for kg in ks) != yg["count"]:
            raise ValueError(f"{where} {y}: {len(ks)} groups of countries_distinct_count adding up to "
                             f"{sum(kg['count'] for kg in ks)}, against {yg['count']} works")
        frac, full, none = dict.fromkeys(geo.EU27, 0.0), dict.fromkeys(geo.EU27, 0), 0
        for kg in ks:
            k, n_k, cs = int(kg["key"]), kg["count"], kg["groups"]
            if k <= 0:
                if k < 0 or cs:
                    raise ValueError(f"{where} {y}: a level k={k} with {len(cs)} countries")
                none = n_k
                continue
            seen: dict[str, int] = {}
            for c in cs:
                if not c["key"].startswith(COUNTRY):
                    raise ValueError(f"{where} {y} k={k}: unexpected country key {c['key']!r}")
                g = geo.from_iso2(c["key"][len(COUNTRY):])
                if g in seen:
                    raise ValueError(f"{where} {y} k={k}: two groups for {g}")
                seen[g] = c["count"]
            if len(cs) >= CAP:
                cut = [g for g in geo.EU27 if g not in seen]
                if cut:
                    raise ValueError(f"{where} {y} k={k}: {CAP} country groups, the most OpenAlex returns, "
                                     f"without {cut}: they may have been cut")
            elif abs(sum(seen.values()) - k * n_k) > TOLERANCE * k * n_k + 2:
                raise ValueError(f"{where} {y} k={k}: country counts add up to {sum(seen.values())}, "
                                 f"not k x {n_k} = {k * n_k}")
            for g in geo.EU27:
                full[g] += seen.get(g, 0)
                frac[g] += seen.get(g, 0) / k
        out[y] = {"works": yg["count"], "no_country": none, "frac": frac, "full": full}
    if missing := [str(y) for y in range(a, b + 1) if str(y) not in out]:
        raise ValueError(f"{where}: no year group for {missing}")
    if sum(v["works"] for v in out.values()) != js["meta"]["count"]:
        raise ValueError(f"{where}: year groups add up to {sum(v['works'] for v in out.values())}, "
                         f"not meta.count {js['meta']['count']}")
    return out


def _ensure(fid: int, years: list[str], folder: Path) -> dict[str, dict]:
    """The field's cached years, after fetching those missing or due, or Stop."""
    path = folder / f"field_{fid}.json"
    cached = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if cached and (cached.get("field") != fid or cached.get("method") != METHOD):
        cached = None  # cached under another method: fetched again whole
    have = cached["years"] if cached else {}
    month = _today().isoformat()[:7]
    recent = years[-RECENT:]
    todo = [y for y in years if y not in have or (y in recent and have[y]["fetched"][:7] < month)]
    if not todo:
        return have
    if _RUN["stop"]:
        raise Stop(_RUN["stop"])
    if _RUN["queries"] >= RUN_QUERIES:
        _RUN["stop"] = f"this run's {RUN_QUERIES} OpenAlex queries are spent"
        raise Stop(_RUN["stop"])
    name, left = _field(fid)
    if cached and cached["name"] != name:
        raise ValueError(f"OpenAlex field {fid} is now named {name!r}, cached as {cached['name']!r}: the "
                         f"classification changed; check the groups in tracking.toml, then delete {path}")
    if left <= RESERVE:
        _RUN["stop"] = f"OpenAlex's allowance for this network is down to {left} credits today (reserve {RESERVE})"
        raise Stop(_RUN["stop"])
    a, b = int(todo[0]), int(todo[-1])
    got: dict[str, dict] = {}
    for lo in range(a, b + 1, SPAN):
        hi = min(lo + SPAN - 1, b)
        params = {"filter": f"{TYPES},publication_year:{lo}-{hi},{TOP10},primary_topic.field.id:{fid}",
                  "group_by": GROUP_BY, "per_page": CAP, "sort": "count:desc"}
        _RUN["queries"] += 1
        js, headers = _get("works", params)
        got |= _years(fid, lo, hi, js)
        _say(f"field {fid} ({name}) {lo}-{hi}: {js['meta']['count']:,} works in the top 10%; "
             f"{headers.get('X-RateLimit-Remaining', '?')} credits left today")
    today = _today().isoformat()
    for y in todo:
        if y in have:
            old, new = have[y]["works"], got[y]["works"]
            if abs(new - old) > MOVE * old:
                raise ValueError(f"OpenAlex field {fid} ({name}) {y}: {new:,} works in the top 10% worldwide, "
                                 f"{old:,} when cached on {have[y]['fetched']}; a change over {MOVE:.0%} suggests "
                                 f"OpenAlex changed its classification or percentiles: check, then delete {path}")
        have[y] = {"fetched": today, **got[y]}
    doc = {"field": fid, "name": name, "method": METHOD, "years": dict(sorted(have.items()))}
    _write(path, json.dumps(doc, indent=1) + "\n")
    return have


def _population(per: dict, need: list[str]) -> dict[str, dict[str, float]]:
    """Eurostat's table, read once a run for all the series that share it."""
    key = json.dumps([per["dataset"], per.get("filters", {}), need], sort_keys=True)
    if key not in _POPULATION:
        _POPULATION[key] = eurostat.table(per["dataset"], per.get("filters", {}), need, "A")
    return _POPULATION[key]


def fetch(series, geos):
    spec = series.fetch
    if unknown := sorted(set(spec) - SPEC_KEYS):
        raise ValueError(f"{series.id}: unknown fetch keys {unknown}")
    if spec.get("runner") != "local":
        raise ValueError(f'{series.id}: OpenAlex is fetched on the owner\'s machine with a cache; set runner = "local"')
    if series.freq != "A":
        raise ValueError(f"{series.id}: OpenAlex series are annual; set freq = 'A'")
    fields = spec.get("fields")
    if not isinstance(fields, list) or not fields or not all(type(f) is int for f in fields) \
            or len(set(fields)) != len(fields):
        raise ValueError(f"{series.id}: fields must be a list of distinct OpenAlex field ids, not {fields!r}")
    per = spec.get("per")
    if not isinstance(per, dict) or not {"dataset", "k"} <= set(per) or set(per) - PER_KEYS:
        raise ValueError(f"{series.id}: per needs dataset and k, and may have filters and carry; got {per!r}")
    members = "EA" in geos
    if members and spec.get("ea") != "members":
        raise ValueError(f'{series.id}: OpenAlex has no euro area; set ea = "members"')
    wanted = ["PT", *(g for g in geos if g != "EA")]
    if outside := [g for g in wanted if g not in geo.EU27]:
        raise ValueError(f"{series.id}: the OpenAlex source covers EU members only, not {outside}")
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    folder = sources.DATA.parent / "cache" / "openalex"
    years = [str(y) for y in range(FIRST, _today().year - WINDOW + 1)]

    cached, stopped, left = {}, None, []
    for f in fields:
        try:
            cached[f] = _ensure(f, years, folder)
        except Stop as e:  # the fields after it are still read from the cache, without a request
            stopped = stopped or e
            left.append(f)
    if stopped:
        raise Stop(f"{stopped}; fields {left} of {fields} still to fetch or refresh, cached years kept in "
                   f"{folder}; the next run continues")
    counts = {g: {y: sum(cached[f][y]["frac"][g] for f in fields) for y in years} for g in geo.EU27}

    need = sorted(set(wanted) | (set(geo.EA21) if members else set()))
    den = _population(per, need)
    k, carry = per["k"], per.get("carry", False)

    def at(g: str, y: str) -> float | None:
        """The denominator for year y: its own, or with carry the latest one before it."""
        d = {t: v for t, v in den.get(g, {}).items() if v}
        if y in d:
            return d[y]
        if d and y > max(d):
            return d[max(d)] if carry else None
        return None

    out: dict[str, list] = {}
    for g in wanted:
        obs = []
        for y in years:
            p = at(g, y)
            if p is None:
                d = den.get(g, {})
                if d and y > max(d):
                    continue  # after the latest year published, without carry
                raise ValueError(f"Eurostat {per['dataset']} has no value for {g} in {y}")
            obs.append((y, k * counts[g][y] / p))
        out[g] = obs
    if members:
        out["EA"] = [(y, k * sum(counts[g][y] for g in geo.EA21) / sum(at(g, y) for g in geo.EA21))
                     for y in years if all(at(g, y) for g in geo.EA21)]
        got = [y for y, _ in out["EA"]]
        if got and got != years[years.index(got[0]):years.index(got[0]) + len(got)]:
            raise ValueError(f"{series.id}: the euro area has gaps in {got[0]}-{got[-1]}, where a member's "
                             f"population is missing")
    for g, obs in out.items():
        if not obs:
            raise ValueError(f"OpenAlex {series.id}: {g} has no values")
    return out
