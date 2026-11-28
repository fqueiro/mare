"""OMIE, the Iberian electricity market: day-ahead prices for Portugal, €/MWh.

fetch = { source = "omie", file = "marginalpdbcpt", since = "2024-01-01" }

OMIE publishes one file per delivery day, `marginalpdbcpt_YYYYMMDD.N`, N the
version (a day reissued gets .2; a few have no version), each listed on
https://www.omie.es/es/file-access-list?realdir=marginalpdbcpt. Its rows are
`year;month;day;period;price in Portugal;price in Spain;`, one per hour until
30 September 2025 and per quarter hour since; daylight-saving days have one hour
fewer or more. The value is the day's arithmetic mean of the Portuguese price.
The Portuguese column was identified against REN's Data Hub, which shows both
prices: the two columns differ when the interconnection is congested.

Days run on Spanish time (CET) and are dated by delivery: tomorrow's prices are
out by about 13:00 CET, so the latest value is often tomorrow's. A run downloads
only the days after the previous file, starting at `since` on the first run.
"""

import json
import re
import time
from datetime import date, timedelta

from .. import net, sources

SITE = "https://www.omie.es"
NAME = "OMIE"
PAUSE = 0.1  # seconds between file downloads
PERIODS = {23, 24, 25, 92, 96, 100}  # hours, or quarter hours, in a day


def page(spec: dict) -> str:
    return f"{SITE}/es/file-access-list?realdir={spec['file']}"


def _listing(prefix: str) -> dict[date, str]:
    html = net.get_bytes(f"{SITE}/es/file-access-list", {"realdir": prefix}).decode("utf-8")
    best: dict[date, tuple[int, str]] = {}
    for name, ymd, ver in re.findall(rf'filename=({prefix}_(\d{{8}})(?:\.(\d+))?)"', html):
        d = date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))
        v = int(ver or 0)
        if d in best and best[d][0] == v:
            raise ValueError(f"OMIE lists {name} twice")
        if d not in best or v > best[d][0]:
            best[d] = (v, name)
    if not best:
        raise ValueError(f"OMIE's listing of {prefix} holds no daily files")
    return {d: name for d, (_, name) in best.items()}


def _mean(prefix: str, name: str, d: date) -> float:
    text = net.get_bytes(f"{SITE}/es/file-download", {"parents": prefix, "filename": name}).decode("latin-1")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines[0].strip() != f"{prefix.upper()};" or lines[-1].strip() != "*":
        raise ValueError(f"OMIE {name}: unexpected first or last line {lines[0]!r}, {lines[-1]!r}")
    prices = []
    for k, ln in enumerate(lines[1:-1], start=1):
        f = ln.split(";")
        if len(f) < 6 or (int(f[0]), int(f[1]), int(f[2])) != (d.year, d.month, d.day) or int(f[3]) != k:
            raise ValueError(f"OMIE {name}: row {k} reads {ln!r}")
        prices.append(float(f[4]))
    if len(prices) not in PERIODS:
        raise ValueError(f"OMIE {name}: {len(prices)} periods in a day")
    return round(sum(prices) / len(prices), 2)  # OMIE quotes prices to the cent


def _old(sid: str) -> list[tuple[str, float]]:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return []
    return [(p, float(v)) for p, v in json.loads(path.read_text(encoding="utf-8"))["values"]["PT"]]


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: this OMIE series is Portugal's only; set compare = false")
    if series.freq != "D":
        raise ValueError(f"{series.id}: OMIE prices are daily; set freq = 'D'")
    prefix = series.fetch["file"]
    old = _old(series.id)
    first = date.fromisoformat(old[-1][0]) + timedelta(days=1) if old else date.fromisoformat(series.fetch["since"])
    if first > date.today() + timedelta(days=1):
        return {"PT": old}  # tomorrow's prices are already in
    files = _listing(prefix)
    new = sorted(d for d in files if d >= first)
    missing = [first + timedelta(days=k) for k in range((new[-1] - first).days + 1)] if new else []
    missing = [d for d in missing if d not in files]
    if missing:
        raise ValueError(f"OMIE lists no {prefix} file for {missing[:5]}")
    out = []
    for d in new:
        time.sleep(PAUSE)
        out.append((d.isoformat(), _mean(prefix, files[d], d)))
    return {"PT": old + out}
