"""Ookla's Speedtest open data: mean download speed by country and quarter, from the
tile files on AWS (CC BY-NC-SA 4.0).

fetch = { source = "ookla", type = "fixed", ea = "members", runner = "local" }

Ookla publishes one parquet file per quarter and network type from 2019-Q1 (type
"fixed": tests over Wi-Fi or ethernet; "mobile": over a cellular network), holding
only tests from the Speedtest app on phones and tablets with GPS-quality location.
Only "fixed" is accepted: the checks below are calibrated on it, and Malta's
mobile layer had 1,596 tests in 2019-Q2, under MIN_TESTS.
Each row is a zoom-16 Web Mercator tile (about 610 m across at the equator, 470 m
in Portugal) with its tests' average download speed and their number. A country's
value is the test-weighted mean of its tiles' averages, Σ(avg × tests) / Σ tests,
which equals the mean over all its tests, in Mbit/s.

A tile goes to the country whose Eurostat GISCO 1:1 million polygon (2024) holds
its centre, decoded from its quadkey; a centre outside every polygon (at sea next
to a coast, or on an islet the coastline misses) goes to the nearest country within
NEAREST degrees (2–3 km), and beyond that the tile is left out. Every country in
the GISCO file is used, so a Swiss tile goes to Switzerland, not to a neighbour.
Countries include their islands and outermost regions (the Azores and Madeira in
Portugal). ea = "members" builds the euro area (EA21) by pooling its members'
tiles, weighted by tests.

A run lists the bucket's files in one request. Each quarter's tests and
test-weighted sums for the EU27 members are kept in cache/ookla/<type>/<quarter>.json
beside the data folder, with the ETag of the file they came from, so a quarter is
computed once: again only when Ookla replaces its file (it re-aggregates past
files now and then to honour deletion requests; most of 2020–2023 was rewritten in
spring 2024). Computing a quarter reads three columns of its file (about 70 MB)
into DuckDB, with its httpfs and spatial extensions, and keeps the tiles under the
zoom-6 quadkey prefixes that touch the EU27; the GISCO file (60 MB) is kept in the
cache too. The first run computes every quarter, about five minutes on the owner's
machine (runner = "local"); a run with nothing new reads only the listing.

Before a quarter is cached it must pass checks: the columns and their types, 16-
digit unique quadkeys, positive tests, no tile inside two countries, at most
UNASSIGNED of the tests left out, and for every EU27 member at least MIN_TESTS
tests and at least DROP times its median over the four quarters before.
"""

import json
import os
import re
import statistics
import time
import xml.etree.ElementTree as ET

import duckdb

from .. import geo, net, periods, sources

NAME = "Speedtest® by Ookla®"
BUCKET = "https://ookla-open-data.s3.amazonaws.com"
TYPES = ("fixed",)
FIRST = "2019-Q1"
KEY = re.compile(r"parquet/performance/type=(fixed|mobile)/year=(\d{4})/quarter=([1-4])/"
                 r"(\d{4})-(\d{2})-01_performance_(fixed|mobile)_tiles\.parquet")
S3 = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
GISCO = "https://gisco-services.ec.europa.eu/distribution/v2/countries/geojson/CNTR_RG_01M_2024_4326.geojson"
COLUMNS = {"quadkey": "VARCHAR", "avg_d_kbps": "BIGINT", "tests": "BIGINT"}
ZOOM = 16  # of Ookla's tiles
PREFIX = 6  # zoom of the quadkey prefixes read
NEAREST = 0.03  # degrees; a tile centre outside every polygon goes to the nearest country this close
PIECE = 64  # most vertices in a piece of a subdivided polygon: small pieces make point-in-polygon fast
# What a cached quarter was computed with; a quarter cached under another method is computed again.
METHOD = f"{GISCO.rsplit('/', 1)[1]}, nearest {NEAREST}"
UNASSIGNED = 0.005  # share of the tests read; 2019-Q1 to 2026-Q3 stay below 0.001 (fixed)
MIN_TESTS = 5000  # per EU27 member and quarter; the smallest from 2019 to 2026 is Malta's 14,765 (fixed, 2020-Q4)
DROP = 0.4  # of a member's median over the four quarters before; the lowest from 2019 to 2026 is 0.54 (PT, 2020-Q4)


def page(spec: dict) -> str:
    return "https://github.com/teamookla/ookla-open-data"


def _files(kind: str) -> dict[str, tuple[str, str]]:
    """{quarter: (url, etag)} of the bucket's files of one type, from one listing."""
    root = ET.fromstring(net.get_bytes(f"{BUCKET}/", {"list-type": "2", "prefix": f"parquet/performance/type={kind}/"}))
    if root.findtext("s:IsTruncated", namespaces=S3) != "false":
        raise ValueError(f"Ookla bucket: the listing of {kind} files is truncated or malformed")
    out = {}
    for c in root.findall("s:Contents", S3):
        key, size = c.findtext("s:Key", namespaces=S3), int(c.findtext("s:Size", namespaces=S3))
        if key.endswith("/") and size == 0:
            continue  # a folder marker, which can precede its quarter's file by days
        m = KEY.fullmatch(key)
        if not m or m.group(1) != kind or m.group(6) != kind or m.group(2) != m.group(4) \
                or int(m.group(5)) != 3 * int(m.group(3)) - 2:
            raise ValueError(f"Ookla bucket: unexpected file {key}")
        p = periods.check(f"{m.group(2)}-Q{m.group(3)}", "Q")
        if p in out:
            raise ValueError(f"Ookla bucket: two {kind} files for {p}")
        out[p] = (f"{BUCKET}/{key}", c.findtext("s:ETag", namespaces=S3).strip('"'))
    if not out or min(out) != FIRST:
        raise ValueError(f"Ookla bucket: the {kind} files start at {min(out, default=None)}, not {FIRST}")
    expected, (y, q) = [], (2019, 1)
    while f"{y}-Q{q}" <= max(out):
        expected.append(f"{y}-Q{q}")
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    gaps = [p for p in expected if p not in out]
    if gaps:
        raise ValueError(f"Ookla bucket: no {kind} file for {gaps}")
    return out


def _write(path, text: str) -> None:
    """Whole or not at all, so an interrupted run leaves no half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    os.replace(part, path)


def _quadkey(x: int, y: int, z: int) -> str:
    return "".join(str(((x >> i) & 1) + 2 * ((y >> i) & 1)) for i in range(z - 1, -1, -1))


def _geometry(con, cache) -> list[str]:
    """Loads the country polygons near the EU27 as small pieces (table pieces) and
    returns the zoom-6 quadkey prefixes whose tile touches an EU27 member."""
    path = cache / GISCO.rsplit("/", 1)[1]
    if not path.exists():
        raw = net.get_bytes(GISCO, timeout=600)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_name(path.name + ".part").write_bytes(raw)
        os.replace(path.with_name(path.name + ".part"), path)
    con.execute(f"CREATE TABLE parts AS SELECT CNTR_ID AS geo, unnest(ST_Dump(geom)).geom AS geom "
                f"FROM ST_Read('{path.as_posix()}')")
    have = {g for (g,) in con.sql("SELECT DISTINCT geo FROM parts").fetchall()}
    if missing := sorted(set(geo.EU27) - have):
        raise ValueError(f"GISCO {path.name} has no polygons for {missing}")
    n, members = 2 ** PREFIX, ", ".join(f"'{g}'" for g in geo.EU27)

    def lat(y: str) -> str:
        return f"degrees(atan(sinh(pi() * (1 - 2 * ({y}) / {n}))))"

    con.execute(f"CREATE TABLE z6 AS SELECT x, y, ST_MakeEnvelope(x / {n} * 360 - 180, {lat('y + 1')}, "
                f"(x + 1) / {n} * 360 - 180, {lat('y')}) AS env FROM range({n}) a(x), range({n}) b(y)")
    con.execute(f"CREATE TABLE target AS SELECT z6.* FROM z6 JOIN (SELECT DISTINCT x, y FROM z6 JOIN parts p "
                f"ON ST_Intersects(p.geom, z6.env) WHERE p.geo IN ({members})) USING (x, y)")
    # Every country's polygons that reach within NEAREST of those tiles, neighbours included.
    con.execute(f"CREATE TABLE pieces AS SELECT geo, unnest(ST_Dump(ST_Subdivide(geom, {PIECE}))).geom AS geom "
                f"FROM parts WHERE EXISTS (SELECT 1 FROM target t "
                f"WHERE st_intersects_extent(parts.geom, ST_Expand(t.env, {NEAREST})))")
    return sorted(_quadkey(x, y, PREFIX) for x, y in con.sql("SELECT x, y FROM target").fetchall())


def _quarter(con, kind: str, p: str, url: str, prefixes: list[str]) -> dict:
    """{tiles, tests: {geo: n}, kbps_tests: {geo: Σ avg_d_kbps × tests}} for the EU27 members in one file."""
    where = f"{kind} {p}"
    cols = {r[0]: r[1] for r in con.sql(f"DESCRIBE SELECT * FROM read_parquet('{url}')").fetchall()}
    wrong = {c: cols.get(c) for c, t in COLUMNS.items() if cols.get(c) != t}
    if wrong:
        raise ValueError(f"Ookla {where}: expected columns {COLUMNS}, found {wrong}")
    plist = ", ".join(f"'{q}'" for q in prefixes)
    con.execute(f"CREATE OR REPLACE TABLE raw AS SELECT {', '.join(COLUMNS)} FROM read_parquet('{url}') "
                f"WHERE substr(quadkey, 1, {PREFIX}) IN ({plist})")
    n, distinct, short, long, bad = con.execute(
        "SELECT count(*), count(DISTINCT quadkey), min(length(quadkey)), max(length(quadkey)), "
        "count(*) FILTER (WHERE tests IS NULL OR tests < 1 OR avg_d_kbps IS NULL OR avg_d_kbps < 0) FROM raw").fetchone()
    if not n or distinct != n or short != ZOOM or long != ZOOM or bad:
        raise ValueError(f"Ookla {where}: {n} tiles, {distinct} distinct quadkeys of {short}-{long} digits, "
                         f"{bad} with missing or non-positive tests or speed")
    # The tile's centre from its quadkey: digit i carries bit i of x (digit & 1) and of y (digit >> 1).
    bits = "list_sum([((ord(quadkey[i + 1]) - 48{}) & 1) * (1 << ({z} - i)) FOR i IN range({n})])"
    x, y, size = bits.format("", z=ZOOM - 1, n=ZOOM), bits.format(" >> 1", z=ZOOM - 1, n=ZOOM), 2 ** ZOOM
    con.execute(f"CREATE OR REPLACE TABLE tiles AS SELECT quadkey, avg_d_kbps, tests, "
                f"ST_Point((x + 0.5) / {size} * 360 - 180, degrees(atan(sinh(pi() * (1 - 2 * (y + 0.5) / {size}))))) AS pt "
                f"FROM (SELECT *, {x} AS x, {y} AS y FROM raw)")
    con.execute("CREATE OR REPLACE TABLE inside AS SELECT t.quadkey, min(p.geo) AS geo, count(DISTINCT p.geo) AS n "
                "FROM tiles t JOIN pieces p ON ST_Contains(p.geom, t.pt) GROUP BY t.quadkey")
    ties = con.execute("SELECT count(*), any_value(quadkey) FROM inside WHERE n > 1").fetchone()
    if ties[0]:
        raise ValueError(f"Ookla {where}: {ties[0]} tile centres inside two countries' polygons, e.g. {ties[1]}")
    con.execute(f"CREATE OR REPLACE TABLE near AS SELECT t.quadkey, arg_min(p.geo, ST_Distance(p.geom, t.pt)) AS geo "
                f"FROM tiles t ANTI JOIN inside USING (quadkey) "
                f"JOIN pieces p ON ST_DWithin(p.geom, t.pt, {NEAREST}) GROUP BY t.quadkey")
    rows = con.sql("SELECT a.geo, sum(t.tests)::HUGEINT, sum(t.avg_d_kbps::HUGEINT * t.tests) FROM tiles t "
                   "LEFT JOIN (SELECT quadkey, geo FROM inside UNION ALL SELECT quadkey, geo FROM near) a "
                   "USING (quadkey) GROUP BY a.geo").fetchall()
    tests = {g: int(t) for g, t, _ in rows}
    total, left = sum(tests.values()), tests.get(None, 0)
    if left > UNASSIGNED * total:
        raise ValueError(f"Ookla {where}: {left} of {total} tests in tiles more than {NEAREST}° from any country")
    absent = [g for g in geo.EU27 if g not in tests]
    if absent:
        raise ValueError(f"Ookla {where}: no tiles located in {absent}")
    sums = {g: int(s) for g, _, s in rows}
    return {"tiles": n, "tests": {g: tests[g] for g in geo.EU27}, "kbps_tests": {g: sums[g] for g in geo.EU27},
            "unassigned": left}


def _check(kind: str, p: str, got: dict, done: dict) -> None:
    """A member with far fewer tests than usual fails the quarter (a broken file or a changed sample)."""
    before = [q for q in sorted(done) if q < p][-4:]
    for g in geo.EU27:
        n = got["tests"][g]
        if n < MIN_TESTS:
            raise ValueError(f"Ookla {kind} {p}: {g} has {n} tests, fewer than {MIN_TESTS}")
        if len(before) == 4:
            usual = statistics.median(done[q]["tests"][g] for q in before)
            if n < DROP * usual:
                raise ValueError(f"Ookla {kind} {p}: {g} has {n} tests, under {DROP:.0%} of its median "
                                 f"{usual:.0f} in {before[0]} to {before[-1]}")


def _compute(kind: str, todo: list[str], files: dict, done: dict, folder) -> None:
    """Computes the quarters in todo, in order, caching each as soon as it passes its checks."""
    cache = folder.parent
    with duckdb.connect() as con:
        for ext in ("httpfs", "spatial"):
            con.install_extension(ext)
            con.load_extension(ext)
        con.execute(f"SET temp_directory = '{(cache / 'duckdb_tmp').as_posix()}'")  # not the working folder
        con.execute("SET enable_progress_bar = false")
        prefixes = _geometry(con, cache)
        for p in todo:
            t0 = time.monotonic()
            url, etag = files[p]
            got = _quarter(con, kind, p, url, prefixes)
            _check(kind, p, got, done)
            done[p] = {"etag": etag, "method": METHOD, **got}
            _write(folder / f"{p}.json", json.dumps(done[p], indent=1) + "\n")
            print(f"         Ookla {kind} {p}: {got['tiles']:,} tiles, {sum(got['tests'].values()):,} EU tests, "
                  f"{got['unassigned']:,} unassigned, {time.monotonic() - t0:.0f} s", flush=True)


def fetch(series, geos):
    spec = series.fetch
    kind = spec.get("type")
    if kind not in TYPES:
        raise ValueError(f"{series.id}: fetch needs type = one of {TYPES}")
    if series.freq != "Q":
        raise ValueError(f"{series.id}: Ookla's files are quarterly; set freq = 'Q'")
    members = "EA" in geos
    if members and spec.get("ea") != "members":
        raise ValueError(f'{series.id}: Ookla has no euro area; set ea = "members"')
    wanted = ["PT", *(g for g in geos if g != "EA")]
    if outside := [g for g in wanted if g not in geo.EU27]:
        raise ValueError(f"{series.id}: the Ookla source covers EU members only, not {outside}")
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    folder = sources.DATA.parent / "cache" / "ookla" / kind
    files = _files(kind)
    done = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in folder.glob("*.json")} if folder.exists() else {}
    if stale := sorted(set(done) - set(files)):
        raise ValueError(f"Ookla bucket no longer lists {kind} files for {stale}, which {folder} holds")
    todo = [p for p in sorted(files) if done.get(p, {}).get("etag") != files[p][1]
            or done[p].get("method") != METHOD]
    if todo:
        _compute(kind, todo, files, done, folder)

    def mean(gs, p) -> float:
        return sum(done[p]["kbps_tests"][g] for g in gs) / sum(done[p]["tests"][g] for g in gs) / 1000

    out = {g: [(p, mean([g], p)) for p in sorted(done)] for g in wanted}
    if members:
        out["EA"] = [(p, mean(geo.EA21, p)) for p in sorted(done)]
    return out
