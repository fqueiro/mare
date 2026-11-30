"""Turismo de Portugal's register of short-term rentals (RNAL), counted each day.

fetch = { source = "rnal", runner = "local" }

The register's web service lists the registrations in force in one municipality
at a time (list_RNAL?Concelho=<name>), so a run asks for each of the 289
municipalities of mainland Portugal and Madeira in rnal_concelhos.txt, under the
names the service accepts ("Lagoa (Algarve)", "Calheta (Madeira)"). The Azores
keep their own register: the few Azorean records the service returns are left
out, and a record from a district it does not know fails the fetch. A day's
value is the number of distinct registrations in force; the service gives no
history, so the series is the run's own count, one value a day, added to the
stored file (a second run on the same day replaces its value).

The answers name the owners, with their tax numbers and contacts. Only the
registration number and district are read, nothing else is kept, and no message
this module raises quotes an answer: the run logs and status.json are public.

A total more than DROP below the day before fails the fetch, since a
municipality answering empty would otherwise read as rentals closing. The
series is fetched on the owner's machine once a day (runner = "local"): the
answers for Lisbon or Albufeira run to megabytes, and the 289 requests take
about two minutes, WORKERS at a time.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import net, sources

URL = "https://webservices.turismodeportugal.pt/RNT_External/rest/RNT/list_RNAL"
NAME = "Turismo de Portugal, RNAL"
CONCELHOS = Path(__file__).with_name("rnal_concelhos.txt")
DISTRICTS = {
    "Aveiro", "Beja", "Braga", "Bragança", "Castelo Branco", "Coimbra", "Évora", "Faro", "Guarda", "Leiria",
    "Lisboa", "Portalegre", "Porto", "Santarém", "Setúbal", "Viana do Castelo", "Vila Real", "Viseu",
    "Ilha da Madeira", "Ilha de Porto Santo",
}
DROP = 0.05
WORKERS = 6  # requests at a time


def page(spec: dict) -> str:
    return "https://rnt.turismodeportugal.pt/RNT/RNAL.aspx"


def _numbers(name: str) -> set[str]:
    """The registration numbers in force in one municipality. The answer is
    parsed here and never passed on: it holds personal data."""
    raw = net.get_bytes(URL, {"Concelho": name}, timeout=180)
    try:
        records = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise ValueError(f"RNAL {name}: the answer is not JSON") from None
    if not isinstance(records, list):
        raise ValueError(f"RNAL {name}: the answer is not a list of registrations")
    out = set()
    for x in records:
        r = x.get("RNAL_Registo") if isinstance(x, dict) else None
        if not isinstance(r, dict) or not r.get("NrRegisto"):
            raise ValueError(f"RNAL {name}: a record without a registration number")
        district = r.get("Distrito") or ""
        if district.startswith("Ilha") and district not in DISTRICTS:
            continue  # an Azorean record: the Azores keep their own register
        if district not in DISTRICTS:
            raise ValueError(f"RNAL {name}: a record from an unknown district")
        out.add(r["NrRegisto"])
    return out


def _count() -> int:
    names = [n for n in CONCELHOS.read_text(encoding="utf-8").splitlines() if n]
    # A few municipalities at a time: one after another took over ten minutes.
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        found = list(pool.map(_numbers, names))
    return len(set().union(*found))


def _old(sid: str) -> list[tuple[str, float]]:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return []
    return [(p, float(v)) for p, v in json.loads(path.read_text(encoding="utf-8"))["values"]["PT"]]


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: the register covers Portugal only; set compare = false")
    if series.freq != "D":
        raise ValueError(f"{series.id}: the register is counted daily; set freq = 'D'")
    today = datetime.now(ZoneInfo("Europe/Lisbon")).date().isoformat()
    old = [(p, v) for p, v in _old(series.id) if p != today]
    n = _count()
    if old and n < (1 - DROP) * old[-1][1]:
        raise ValueError(f"RNAL: {n} registrations against {old[-1][1]:.0f} on {old[-1][0]}; a municipality may have answered empty")
    return {"PT": old + [(today, float(n))]}
