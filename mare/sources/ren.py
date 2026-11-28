"""REN's Data Hub: the daily electricity balance of mainland Portugal, in GWh.

fetch = { source = "ren", sum = ["CONSUMO"], n = 28, since = "2024-01-01" }
fetch = { source = "ren", sum = ["PRODUCAO_RENOVAVEL"],
          per = ["PRODUCAO_RENOVAVEL", "PRODUCAO_NAO_RENOVAVEL", "SALDO_IMPORTADOR"],
          n = 28, since = "2024-01-01" }

REN's public API (https://datahub.ren.pt/pt/instrucoes-api/) gives one day per
request: the day's totals by type, in whole GWh. Each value is the total of the
types in `sum` over the n days ending on that date; with `per`, it is that total
as a percentage of the total of the types in `per`. Windows of whole weeks hold
every weekday equally, so a change on a year earlier is not moved by the weekday
mix. Values start at `since`.

REN answers 404 for a day it has not yet published. A run fetches only the days
the previous file lacks, and the n - 1 days before them that their windows need;
both series of a run share the requests. Earlier windows keep the values first
published. A change of `sum`, `per` or `n` needs the old series file deleted.
"""

import json
import time
import urllib.error
from datetime import date, timedelta

from .. import net, sources

URL = "https://servicebus.ren.pt/datahubapi/electricity/ElectricityConsumptionSupplyDaily"
NAME = "REN"
PAUSE = 0.1  # seconds between requests to REN

_days: dict[date, dict[str, float] | None] = {}  # the days fetched in this run; None: not out yet


def page(spec: dict) -> str:
    return "https://datahub.ren.pt/pt/eletricidade/balanco-diario/"


def _day(d: date) -> dict[str, float] | None:
    if d not in _days:
        time.sleep(PAUSE)
        try:
            rows = net.get_json(URL, {"culture": "pt-PT", "date": d.isoformat()})
        except RuntimeError as e:
            cause = e.__cause__
            if isinstance(cause, urllib.error.HTTPError) and cause.code == 404:
                _days[d] = None
                return None
            raise
        totals = {}
        for r in rows:
            t, v = r["type"], r["daily_Accumulation"]
            if t in totals or not isinstance(v, (int, float)):
                raise ValueError(f"REN {d}: duplicate or non-numeric type {t!r}: {v!r}")
            totals[t] = float(v)
        _days[d] = totals
    return _days[d]


def _total(d: date, types: list[str]) -> float:
    totals = _days[d]
    missing = [t for t in types if t not in totals]
    if missing:
        raise ValueError(f"REN {d}: no {missing} in {sorted(totals)}")
    return sum(totals[t] for t in types)


def _old(sid: str) -> list[tuple[str, float]]:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return []
    return [(p, float(v)) for p, v in json.loads(path.read_text(encoding="utf-8"))["values"]["PT"]]


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: REN covers Portugal only; set compare = false")
    if series.freq != "D":
        raise ValueError(f"{series.id}: REN values are daily; set freq = 'D'")
    spec = series.fetch
    num, den, n = spec["sum"], spec.get("per"), spec["n"]
    old = _old(series.id)
    first = date.fromisoformat(old[-1][0]) + timedelta(days=1) if old else date.fromisoformat(spec["since"])
    last = date.today() - timedelta(days=1)
    # One request settles whether anything new is out; most runs stop here.
    if first > last or _day(first) is None:
        return {"PT": old}
    days = [first - timedelta(days=k) for k in range(n - 1, 0, -1)]
    days += [first + timedelta(days=k) for k in range((last - first).days + 1)]
    out = []
    gap = None
    for d in days:
        if _day(d) is None:
            gap = gap or d
            continue
        if gap:
            raise ValueError(f"REN has {d} but not {gap}")
        if d < first:
            continue
        window = [d - timedelta(days=k) for k in range(n)]
        a = sum(_total(w, num) for w in window)
        if den is None:
            out.append((d.isoformat(), a))
        else:
            b = sum(_total(w, den) for w in window)
            if b <= 0:
                raise ValueError(f"REN {d}: the total of {den} over {n} days is {b}")
            out.append((d.isoformat(), 100 * a / b))
    return {"PT": old + out}
