"""Superstar GitHub projects: public, non-fork repositories with at least 1,000
stars, placed in a country by the location in their owner's GitHub profile, per
million residents aged 15-64, one value per month.

fetch = { source = "githubstars",
          per = { dataset = "demo_pjanbroad", filters = { sex = "T", age = "Y15-64", unit = "NR" },
                  k = 1000000, carry = true },
          ea = "members", runner = "local" }

Stars are GitHub's bookmarks: any signed-in user can give one to any public
repository. The count is a stock: every repository with at least STARS stars (its
live count) when it is read, whatever its age. Archived repositories, mirrors and
templates count; forks do not (GitHub's search leaves them out). A repository goes
to the country of its owner's profile location, a user's or an organisation's free
text as it reads on the crawl's days, resolved by githubstars_places.py: the
resolver of explore/innovation/github_superstars with its independent check's
fixes. About half the repositories cannot be placed (a blank location, "Remote", a
region, several countries); they count nowhere.

Crawl. GitHub's GraphQL search returns at most CAP results per query, so the set
"is:public stars:>=FLOOR" is cut into partitions by creation date, which cannot
change during a crawl (star bands would let repositories move between them). The
floor, below STARS, catches repositories whose live count has passed STARS while
the search index still shows less; STARS applies to the live count. A crawl first
counts the repositories created in each month since 2008 (one window before),
splits a month above LEAF_MAX into days, and merges adjacent windows into
partitions of at most LEAF_MAX; the last runs to OPEN_END, so repositories created
during the crawl fall in it. Each partition is paged through, 100 at a time, and
its distinct repositories must equal the count the search reports at that moment.
A partition that now holds more than CAP, or whose count and results disagree, is
halved by date, down to single days. A single day that still returns fewer
repositories than it counts after DAY_TRIES attempts, by at most GHOSTS_PER_DAY,
is accepted and the shortfall recorded (a deliberate exception: the index counts
an entry on 5 October 2019 that it never returns); more than GHOSTS in a crawl
fails it. In December 2026 a crawl read 74,375 repositories over 900 stars in 111
partitions and about 810 calls, each costing 1 of the token's 5,000 points an hour
and taking about 3.5 s.

Runs. The source runs on the owner's machine (runner = "local") with the GitHub
CLI's sign-in: the token comes from `gh auth token` at run time, never enters a
message, and every call is a read-only query. A crawl starts on the first run of a
month with no stored value and no counted crawl, works for BUDGET seconds a run,
and continues on the next run, partition by partition: cache/githubstars/crawl,
beside the data folder, keeps the plan and each finished partition (repository
ids, live stars and owner locations; no logins). A run stops early when the token
has fewer than STOP_BELOW points left in the hour, or GitHub asks it to slow down.
A full crawl takes seven daily runs (six full ones and a short one in December
2026), and the month's value comes with the last. An unfinished crawl older than MAX_AGE
days is discarded, and a new one starts. The value is dated by the month in which
its crawl completes, so the series has one value per month with a completed crawl;
the stock it counts was read over the days the crawl took. A run in a month whose
value is stored reads nothing and returns the stored series.

Checks. When the last partition is in, the crawl must pass these before it is
counted: its partitions run without gap or overlap from FIRST to OPEN_END; no
repository is in two; the search's total over the floor and its count at STARS,
read again at the end, are within DRIFT of what the crawl found (the index moves
during the days a crawl takes); the placed and blank shares of the repositories
at STARS lie in PLACED and BLANK; every country the series shows has at least one;
and no EU member with at least DROP_MIN repositories in the previous crawl has
fewer than DROP times that number. The counts by country (the EU members with
their zeros, and every other country placed) and by location status then go to
cache/githubstars/counts/<month>.json, which is kept. Errors and printed lines
give dates, counts and country codes, never a login or a location.

Places. The resolver reads GeoNames (CC BY 4.0: countryInfo, admin1CodesASCII,
cities15000, cities1000) and, as its weight between towns of the same name in
different countries, the Innovation Graph's accounts for 2026-Q2 at commit
IG_COMMIT. Both are downloaded once into cache/githubstars/geonames and kept, so
placements do not move with GeoNames' daily edits.

Values. `per` divides a month's count by the country's value in an annual
Eurostat table for the month's year, times k. A year not yet published is left
out, unless per has carry = true: then it uses the latest published year (the
owner's rule for population, which Eurostat publishes by age more than a year
late; the card says so). ea = "members" builds the euro area (Eurostat's EA21) as
its members' repositories over their denominators. A month's values are computed
once, when its counts are new; series/<id>.json keeps them, so a later revision
of the population does not reach them, and no crawl can read a past month again.
"""

import calendar
import io
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import geo, net, periods, sources
from . import eurostat, githubstars_places

NAME = "GitHub"
API = "https://api.github.com/graphql"
LISBON = ZoneInfo("Europe/Lisbon")  # the owner's calendar: a month's crawl starts on its first day there
FLOOR = 900  # stars, in the search index: the crawl's set
STARS = 1000  # stars, live: the threshold counted
CAP = 1000  # results GitHub's search returns for one query
LEAF_MAX = 950  # repositories planned in a partition: room for those that pass the floor before it is read
FIRST, EARLY_END, OPEN_END = "1970-01-01", "2007-12-31", "2099-12-31"
ALIASES = 20  # counts asked in one call
BUDGET = 8 * 60  # seconds of crawling a run; the partition under way finishes
STOP_BELOW = 1000  # rate-limit points left in the hour for the owner's other uses of the token
MAX_AGE = 20  # days after which an unfinished crawl is discarded
DAY_TRIES = 3
GHOSTS_PER_DAY = 2  # entries a single day's count may hold that the search never returns
GHOSTS = 5  # such entries in a whole crawl; 1 in December 2026
PLAN_SLACK = 10  # repositories by which the months may miss the total read around them
DRIFT = 0.02  # of the search's totals at the end; a week of new repositories is well under 1%
PLACED = (0.45, 0.60)  # share of the repositories at STARS placed in a country; 52.0% in December 2026
BLANK = (0.35, 0.50)  # share with a blank location; 41.6% in December 2026
DROP = 0.5
DROP_MIN = 20
WAITS = (10, 60)  # seconds before the second and third attempts of a call
GEONAMES = "https://download.geonames.org/export/dump/"
GEONAMES_FILES = ("countryInfo.txt", "admin1CodesASCII.txt", "cities15000.zip", "cities1000.zip")
IG_COMMIT = "8d31adc0dd85e8580c2e4659a3c5ddc888abdc44"
IG_DEVELOPERS = f"https://raw.githubusercontent.com/github/innovationgraph/{IG_COMMIT}/data/developers.csv"
IG_QUARTER = (2026, 2)
SPEC_KEYS = {"source", "per", "ea", "runner"}
PER_KEYS = {"dataset", "filters", "k", "carry"}
TOTAL = f"is:public stars:>={FLOOR}"
NODE = ("... on Repository { id stargazerCount createdAt isFork isPrivate "
        "owner { __typename ... on User { location } ... on Organization { location } } }")
SEARCH = ("query($q: String!, $after: String) { "
          "search(query: $q, type: REPOSITORY, first: 100, after: $after) { "
          "repositoryCount pageInfo { hasNextPage endCursor } nodes { __typename " + NODE + " } } "
          "rateLimit { cost remaining resetAt } }")
FIELDS = {"id", "stargazerCount", "createdAt", "isFork", "isPrivate", "owner"}


def page(spec: dict) -> str:
    return f"https://github.com/search?q=stars%3A%3E%3D{STARS}&type=repositories&s=stars&o=desc"


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _say(text: str) -> None:
    print(f"         GitHub stars: {text}", flush=True)


def _write(path: Path, raw: bytes) -> None:
    """Whole or not at all, so an interrupted run leaves no half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(raw)
    os.replace(part, path)


def _dump(path: Path, doc: dict) -> None:
    _write(path, (json.dumps(doc, indent=1) + "\n").encode("utf-8"))


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _day(s: str) -> date:
    return date.fromisoformat(s)


class _Pause(Exception):
    """GitHub asks the crawl to slow down: it stops for this run and resumes on the next."""


def _token() -> str:
    """The GitHub CLI's token, read at run time and kept out of every message."""
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=60, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        raise RuntimeError("the GitHub CLI (gh) is not on PATH; the crawl uses its sign-in") from None
    token = r.stdout.strip()
    if r.returncode or not token:
        raise RuntimeError(f"`gh auth token` gave no token (exit {r.returncode}); sign in with gh auth login")
    return token


class _GitHub:
    """Read-only GraphQL queries with the GitHub CLI's sign-in."""

    def __init__(self):
        self._auth = "bearer " + _token()
        self.calls = 0
        self.remaining: int | None = None
        self.reset = ""

    def query(self, text: str, variables: dict, what: str) -> dict:
        body = json.dumps({"query": text, "variables": variables}).encode("utf-8")
        for attempt in range(len(WAITS) + 1):
            last = attempt == len(WAITS)
            req = urllib.request.Request(API, data=body, method="POST", headers={
                "Authorization": self._auth, "Content-Type": "application/json",
                "User-Agent": net.HEADERS["User-Agent"]})
            self.calls += 1
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    d = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    raise RuntimeError("GitHub refused the GitHub CLI's token (HTTP 401); "
                                       "sign in again with gh auth login") from None
                if e.code in (403, 429) and "rate limit" in e.read().decode("utf-8", "replace").lower():
                    raise _Pause(f"GitHub's rate limit (HTTP {e.code}, retry after "
                                 f"{e.headers.get('Retry-After', '?')} s)") from None
                if e.code < 500 or last:
                    raise RuntimeError(f"GitHub GraphQL: HTTP {e.code} for {what}") from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if last:
                    raise RuntimeError(f"GitHub GraphQL: no answer for {what}: {e}") from None
            else:
                errors = d.get("errors") if isinstance(d, dict) else None
                if errors:
                    # GitHub's own text can name an account, so a message gives only the errors' types.
                    types = sorted({str(x.get("type")) if isinstance(x, dict) else "?" for x in errors})
                    if "RATE_LIMITED" in types:
                        raise _Pause("GitHub's rate limit (RATE_LIMITED)")
                    said = json.dumps(errors).lower()
                    transient = "something went wrong" in said or "timeout" in said
                    if not transient or last:
                        raise ValueError(f"GitHub GraphQL: {len(errors)} errors of types {types} for {what}")
                else:
                    data = d.get("data") if isinstance(d, dict) else None
                    rate = (data or {}).get("rateLimit")
                    if not rate:
                        raise ValueError(f"GitHub GraphQL: no data or rateLimit in the answer for {what}")
                    self.remaining, self.reset = rate["remaining"], rate["resetAt"]
                    return data
            time.sleep(WAITS[attempt])
        raise AssertionError("unreachable")


def _count(gh: _GitHub, queries: list[str], what: str) -> list[int]:
    """The search's count for each query, ALIASES to a call."""
    out = []
    for i in range(0, len(queries), ALIASES):
        chunk = queries[i:i + ALIASES]
        body = " ".join(f"w{j}: search(query: {json.dumps(q)}, type: REPOSITORY, first: 1) {{ repositoryCount }}"
                        for j, q in enumerate(chunk))
        d = gh.query("query { " + body + " rateLimit { cost remaining resetAt } }", {}, what)
        out += [int(d[f"w{j}"]["repositoryCount"]) for j in range(len(chunk))]
    return out


def _q(a: str, b: str) -> str:
    return f"{TOTAL} created:{a}..{b}"


def _plan(gh: _GitHub, today: date) -> dict:
    """The partitions: windows of creation dates holding at most LEAF_MAX repositories each."""
    windows = [(FIRST, EARLY_END)]
    y, m = 2008, 1
    while (y, m) <= (today.year, today.month):
        windows.append((f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    total, before = _count(gh, [TOTAL, f"{TOTAL} created:<{FIRST}"], "the total")
    if before:
        raise ValueError(f"GitHub search: {before} repositories over {FLOOR} stars created before {FIRST}")
    counts = _count(gh, [_q(a, b) for a, b in windows], "the monthly counts")
    (again,) = _count(gh, [TOTAL], "the total")
    if not min(total, again) - PLAN_SLACK <= sum(counts) <= max(total, again) + PLAN_SLACK:
        raise ValueError(f"GitHub search: the months add up to {sum(counts):,} repositories over {FLOOR} "
                         f"stars, the total read around them is {total:,} to {again:,}")
    if counts[0] > LEAF_MAX:
        raise ValueError(f"GitHub search: {counts[0]:,} repositories over {FLOOR} stars created before 2008")
    pieces = []
    for (a, b), n in zip(windows, counts):
        if n <= LEAF_MAX:
            pieces.append((a, b, n))
            continue
        days = [(_day(a) + timedelta(i)).isoformat() for i in range((_day(b) - _day(a)).days + 1)]
        each = _count(gh, [_q(d, d) for d in days], f"the days of {a[:7]}")
        if abs(sum(each) - n) > PLAN_SLACK:
            raise ValueError(f"GitHub search: the days of {a[:7]} add up to {sum(each):,}, the month to {n:,}")
        for d, k in zip(days, each):
            if k > LEAF_MAX:
                raise ValueError(f"GitHub search: {k:,} repositories over {FLOOR} stars created on {d}, "
                                 f"more than a partition holds")
            pieces.append((d, d, k))
    parts: list[dict] = []
    for a, b, n in pieces:
        if parts and parts[-1]["planned"] + n <= LEAF_MAX:
            parts[-1]["window"][1] = b
            parts[-1]["planned"] += n
        else:
            parts.append({"window": [a, b], "planned": n})
    parts[-1]["window"][1] = OPEN_END
    return {"started": _now(), "total": total, "partitions": parts}


def _check(node: dict, a: str, b: str) -> None:
    where = f"GitHub search, repositories created {a} to {b}"
    if node.get("__typename") != "Repository" or not FIELDS <= set(node):
        raise ValueError(f"{where}: a result of type {node.get('__typename')} with fields {sorted(node)}")
    if node["isFork"] is not False or node["isPrivate"] is not False:
        raise ValueError(f"{where}: a fork or a private repository among the results")
    if not isinstance(node["stargazerCount"], int) or not isinstance(node["createdAt"], str):
        raise TypeError(f"{where}: a star count or creation date of the wrong type")
    if not a <= node["createdAt"][:10] <= b:
        raise ValueError(f"{where}: a repository created on {node['createdAt'][:10]}")
    owner = node["owner"]
    if not isinstance(owner, dict) or owner.get("__typename") not in ("User", "Organization") \
            or not isinstance(owner.get("location"), str | None):
        raise ValueError(f"{where}: an owner that is neither a user nor an organisation with a text location")


def _pages(gh: _GitHub, a: str, b: str) -> tuple[int, dict, bool]:
    """(count, repositories, steady) for the repositories created from a to b: the
    search's count, {id: [live stars, owner location]}, and whether the count held
    while paging and every result was there. Stops after one page above CAP."""
    repos: dict[str, list] = {}
    counts, nulls, after = [], 0, None
    while True:
        s = gh.query(SEARCH, {"q": _q(a, b), "after": after}, f"the repositories created {a} to {b}")["search"]
        counts.append(s["repositoryCount"])
        if counts[0] > CAP:
            break
        for n in s["nodes"]:
            if not n:
                nulls += 1
                continue
            _check(n, a, b)
            repos[n["id"]] = [n["stargazerCount"], n["owner"]["location"]]
        if not s["pageInfo"]["hasNextPage"]:
            break
        after = s["pageInfo"]["endCursor"]
    return counts[0], repos, nulls == 0 and len(set(counts)) == 1


def _window(gh: _GitHub, a: str, b: str, ghosts: list) -> dict:
    """{id: [live stars, owner location]} for the repositories created from a to b,
    halving the window while the search holds more than CAP or its count and its
    results disagree."""
    for _ in range(DAY_TRIES if a == b else 1):
        count, repos, steady = _pages(gh, a, b)
        if count > CAP:
            break
        if steady and len(repos) == count:
            return repos
    if a != b:
        mid = _day(a) + (_day(b) - _day(a)) // 2
        return _window(gh, a, mid.isoformat(), ghosts) | _window(gh, (mid + timedelta(1)).isoformat(), b, ghosts)
    where = f"GitHub search, repositories created on {a}"
    if count > CAP:
        raise ValueError(f"{where}: {count:,} over {FLOOR} stars, more than the {CAP:,} a search returns")
    short = count - len(repos)
    if not steady or not 0 < short <= GHOSTS_PER_DAY:
        raise ValueError(f"{where}: the search counts {count} and returns {len(repos)} "
                         f"({'steady' if steady else 'unsteady'}) on {DAY_TRIES} attempts")
    ghosts.append([a, short])
    return repos


def _crawl(gh: _GitHub, folder: Path, t0: float) -> bool:
    """Reads the partitions not yet in folder, in order, until the budget or the
    rate limit stops it; True once every partition is in."""
    plan = _read(folder / "plan.json")
    for i, p in enumerate(plan["partitions"]):
        path = folder / "partitions" / f"{i:03d}.json"
        if path.exists():
            continue
        if time.monotonic() - t0 > BUDGET:
            return False
        if gh.remaining is not None and gh.remaining < STOP_BELOW:
            _say(f"stopped: the token has {gh.remaining:,} points left until {gh.reset}")
            return False
        ghosts: list = []
        repos = _window(gh, *p["window"], ghosts)
        for d, n in ghosts:
            _say(f"the search counts {n} {'entry' if n == 1 else 'entries'} created on {d} that it never "
                 f"returns; accepted (at most {GHOSTS_PER_DAY} a day, {GHOSTS} a crawl)")
        _dump(path, {"window": p["window"], "read": _now(), "counted": len(repos) + sum(n for _, n in ghosts),
                     "ghosts": ghosts, "repos": repos})
    return True


def _resolver(cache: Path) -> tuple[githubstars_places.Resolver, str]:
    """The location resolver, its inputs downloaded once into the cache, and the
    date they were downloaded."""
    folder = cache / "geonames"
    for name in GEONAMES_FILES:
        txt = folder / name.replace(".zip", ".txt")
        if txt.exists():
            continue
        raw = net.get_bytes(GEONAMES + name, timeout=600)
        if name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if z.namelist() != [txt.name]:
                    raise ValueError(f"GeoNames {name} holds {z.namelist()}, not [{txt.name}]")
                raw = z.read(txt.name)
        _write(txt, raw)
    dev = folder / f"developers_{IG_COMMIT[:10]}.csv"
    if not dev.exists():
        _write(dev, net.get_bytes(IG_DEVELOPERS))
    stamp = datetime.fromtimestamp(min(f.stat().st_mtime for f in folder.glob("*.txt")), tz=UTC)
    return githubstars_places.Resolver(folder, dev, IG_QUARTER), stamp.date().isoformat()


def _tally(locations, resolver) -> tuple[Counter, Counter]:
    """(repositories by location status, placed repositories by country), one location per repository."""
    seen: dict = {}
    status, countries = Counter(), Counter()
    for loc in locations:
        if loc not in seen:
            try:
                seen[loc] = resolver.resolve(loc)
            except Exception as e:  # noqa: BLE001 -- re-raised without its message, which would quote the location
                raise ValueError(f"the location resolver failed on a location ({type(e).__name__})") from None
        r = seen[loc]
        status[r["status"]] += 1
        if r["status"] == "placed":
            countries[r["country"]] += 1
    return status, countries


def _complete(gh: _GitHub, folder: Path, cache: Path, month: str, wanted: list[str], done: dict) -> dict:
    """Checks the finished crawl and counts its repositories at STARS by country."""
    plan = _read(folder / "plan.json")
    windows = [p["window"] for p in plan["partitions"]]
    if windows[0][0] != FIRST or windows[-1][1] != OPEN_END or any(
            _day(b[0]) != _day(a[1]) + timedelta(1) for a, b in pairwise(windows)):
        raise ValueError(f"GitHub crawl: its partitions do not run without gap or overlap from {FIRST} to {OPEN_END}")
    repos: dict[str, list] = {}
    ghosts, counted = [], 0
    for i, w in enumerate(windows):
        part = _read(folder / "partitions" / f"{i:03d}.json")
        if part["window"] != w:
            raise ValueError(f"GitHub crawl: partition {i} holds {part['window']}, the plan says {w}")
        if repos.keys() & part["repos"].keys():
            raise ValueError(f"GitHub crawl: partition {i} ({w[0]} to {w[1]}) repeats repositories of an earlier one")
        repos |= part["repos"]
        ghosts += part["ghosts"]
        counted += part["counted"]
    if sum(n for _, n in ghosts) > GHOSTS:
        raise ValueError(f"GitHub crawl: the search never returned {sum(n for _, n in ghosts)} entries it counts "
                         f"(on {[d for d, _ in ghosts]}), more than {GHOSTS}")
    total, index = _count(gh, [TOTAL, f"is:public stars:>={STARS}"], "the totals")
    live = sum(1 for s, _ in repos.values() if s >= STARS)
    if abs(counted - total) > DRIFT * total or abs(live - index) > DRIFT * index:
        raise ValueError(f"GitHub crawl: the partitions counted {counted:,} repositories over {FLOOR} stars, "
                         f"the search now {total:,}; the crawl found {live:,} at {STARS:,} live stars, the "
                         f"index now {index:,}: a gap of more than {DRIFT:.0%}")
    resolver, geonames = _resolver(cache)
    status, countries = _tally((loc for s, loc in repos.values() if s >= STARS), resolver)
    placed, blank = status["placed"] / live, status["blank"] / live
    if not (PLACED[0] <= placed <= PLACED[1] and BLANK[0] <= blank <= BLANK[1]):
        raise ValueError(f"GitHub crawl: {placed:.1%} of the {live:,} repositories at {STARS:,} stars placed and "
                         f"{blank:.1%} blank, outside {PLACED} and {BLANK}: check the crawl and the resolver")
    if none := [g for g in wanted if not countries[g]]:
        raise ValueError(f"GitHub crawl: no repository at {STARS:,} stars placed in {none}")
    if before := [m for m in sorted(done) if m < month]:
        prev = done[before[-1]]["countries"]
        fell = {g: (prev[g], countries[g]) for g in geo.EU27
                if prev.get(g, 0) >= DROP_MIN and countries[g] < DROP * prev[g]}
        if fell:
            raise ValueError(f"GitHub crawl: repositories fell from the {before[-1]} crawl to under {DROP:.0%}: "
                             f"{fell}; check the crawl and the resolver")
    return {"month": month, "started": plan["started"], "completed": _now(), "floor": FLOOR, "stars": STARS,
            "partitions": len(windows), "repositories": len(repos), "at_stars": live,
            "search": {"total": total, "at_stars": index}, "ghosts": ghosts, "geonames": geonames,
            "status": dict(sorted(status.items())),
            "countries": {g: countries[g] for g in sorted(set(geo.EU27) | set(countries))}}


def _advance(cache: Path, month: str, wanted: list[str], done: dict) -> tuple[dict | None, str]:
    """Moves the crawl on by one run's budget: (the month's counts once it completes, else None; its progress)."""
    t0 = time.monotonic()
    folder = cache / "crawl"
    plan = _read(folder / "plan.json") if (folder / "plan.json").exists() else None
    if plan and any(s["started"] == plan["started"] for s in done.values()):
        shutil.rmtree(folder)  # an earlier month's crawl, counted
        plan = None
    elif plan and datetime.now(UTC) - datetime.fromisoformat(plan["started"]) > timedelta(days=MAX_AGE):
        _say(f"discarded the unfinished crawl started {plan['started'][:10]}, more than {MAX_AGE} days ago")
        shutil.rmtree(folder)
        plan = None
    gh = _GitHub()
    complete = False
    try:
        if plan is None:
            plan = _plan(gh, datetime.now(LISBON).date())
            _dump(folder / "plan.json", plan)
            _say(f"crawl started: {len(plan['partitions'])} partitions, {plan['total']:,} repositories "
                 f"over {FLOOR} stars")
        complete = _crawl(gh, folder, t0)
        if complete:
            summary = _complete(gh, folder, cache, month, wanted, done)
            _dump(cache / "counts" / f"{month}.json", summary)
            pt = summary["countries"]["PT"]
            _say(f"crawl complete: {summary['at_stars']:,} repositories at {STARS:,} stars, "
                 f"{summary['status']['placed'] / summary['at_stars']:.1%} placed, PT {pt}; "
                 f"{gh.calls} calls this run in {time.monotonic() - t0:.0f} s")
            return summary, "complete"
    except _Pause as e:
        _say(f"stopped for this run: {e}")
    if plan is None:
        return None, "not started"
    n = len(plan["partitions"])
    k = sum((folder / "partitions" / f"{i:03d}.json").exists() for i in range(n))
    _say(f"crawl started {plan['started'][:10]}: {k} of {n} partitions read, {gh.calls} calls this run "
         f"in {time.monotonic() - t0:.0f} s; it continues on the next run")
    return None, f"{k} of {n} partitions read"


def _counted(cache: Path) -> dict[str, dict]:
    """{month: counts} of the completed crawls."""
    folder = cache / "counts"
    return {periods.check(f.stem, "M"): _read(f) for f in sorted(folder.glob("*.json"))} if folder.exists() else {}


def _old(sid: str) -> dict[str, dict[str, float]]:
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return {}
    values = _read(path)["values"]
    return {g: {p: float(v) for p, v in obs} for g, obs in values.items()}


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "M":
        raise ValueError(f"{series.id}: one value per month with a completed crawl; set freq = 'M'")
    if unknown := sorted(set(spec) - SPEC_KEYS):
        raise ValueError(f"{series.id}: fetch takes {sorted(SPEC_KEYS)}, not {unknown}")
    if spec.get("runner") != "local":
        raise ValueError(f'{series.id}: the crawl uses the owner\'s GitHub sign-in and a cache; set runner = "local"')
    per = spec.get("per")
    if not per or not {"dataset", "k"} <= set(per) <= PER_KEYS:
        raise ValueError(f"{series.id}: per needs dataset and k, and may have filters and carry")
    members = "EA" in geos
    if members and spec.get("ea") != "members":
        raise ValueError(f'{series.id}: GitHub has no euro area; set ea = "members"')
    wanted = ["PT", *(g for g in geos if g != "EA")]
    if outside := [g for g in wanted if g not in geo.EU27]:
        raise ValueError(f"{series.id}: the counts keep the EU members' zeros only, not {outside}'s")
    lines = wanted + (["EA"] if members else [])
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    cache = sources.DATA.parent / "cache" / "githubstars"
    old = _old(series.id)
    done = _counted(cache)
    month = datetime.now(LISBON).strftime("%Y-%m")
    progress = ""
    if month not in old.get("PT", {}) and month not in done:
        summary, progress = _advance(cache, month, wanted, done)
        if summary:
            done[month] = summary
    pending = [m for m in sorted(done) if any(m not in old.get(g, {}) for g in lines)]
    if not pending and not old.get("PT"):
        raise RuntimeError(f"{series.id}: no value yet; the first crawl is under way ({progress}) and gives "
                           f"its value when it completes")
    values = {g: dict(old.get(g, {})) for g in lines}
    if pending:
        need = sorted(set(wanted) | (set(geo.EA21) if members else set()))
        den = eurostat.table(per["dataset"], per.get("filters", {}), need, "A")
        k, carry = per["k"], per.get("carry", False)

        def at(g: str, y: str) -> float | None:
            """The denominator for year y: its own, with carry the latest one before
            it, or None while it is not published."""
            d = den.get(g, {})
            if d.get(y):
                return d[y]
            if d and y > max(d):
                return d[max(d)] if carry else None
            raise ValueError(f"Eurostat {per['dataset']}: no value for {g} in {y}, within its published years")

        for m in pending:
            c, y = done[m]["countries"], m[:4]
            if absent := [g for g in need if g not in c]:
                raise ValueError(f"{cache / 'counts' / m}.json has no count for {absent}")
            for g in wanted:
                if d := at(g, y):
                    values[g][m] = k * c[g] / d
            if members and all(ds := [at(g, y) for g in geo.EA21]):
                values["EA"][m] = k * sum(c[g] for g in geo.EA21) / sum(ds)
    result = {}
    for g in lines:
        if not values[g]:
            raise ValueError(f"GitHub stars {series.id}: {g} has no values")
        result[g] = sorted(values[g].items())
    return result
