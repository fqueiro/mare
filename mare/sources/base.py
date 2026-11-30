"""Portal BASE's public contracts (IMPIC), from the yearly archives on dados.gov.pt.

fetch = { source = "base", since = "2019-01", runner = "local" }

IMPIC publishes every contract registered on Portal BASE in one JSON archive per
year of the contract (contratos<YYYY>.zip), rebuilt every week at new addresses,
so the archives are found by title through the dados.gov.pt API. A month's value
is the share of the contracts published on BASE that month (dataPublicacao)
awarded by direct award (ajuste direto, in any regime), by number, in %. By
number, because a few large contracts dominate any share by value.

The denominator is the contracts awarded under a procedure of the Public
Procurement Code, framework call-offs included: excluded contracts ("Contratação
excluída") and special-sector exemptions ("isenção") follow no procedure and are
left out, as are the rare contracts without a procedure type; more than
MISSING_SHARE of a month without one fails the fetch.

Contracts are often published a year or more after they are signed, so a month
draws on every earlier archive: each refresh reads them all, about 600 MB. It
runs only when the archives were rebuilt since the last refresh, about once a
week: the rebuild read last is kept in cache/<id>.stamp beside the data folder,
on the owner's machine (runner = "local"), which fetches the series instead of
every run on GitHub's servers. The newest month in the archives is left out:
the weekly archive ends inside it.

`since` is 2019-01: the revised Public Procurement Code of 2018 created the
prior consultation (consulta prévia), which took over part of what had been
direct awards, and through 2018 the share fell month by month (from 78% to 51%)
as contracts awarded under the old rules were still being published. A change
of `since` needs the old series file deleted, or the weekly guard keeps it.
"""

import io
import json
import re
import zipfile

import ijson

from .. import net, sources

DATASET = "contratos-publicos-portal-base-impic-contratos-de-2012-a-2026"
API = "https://dados.gov.pt/api/1/datasets/{}/"
NAME = "IMPIC, Portal BASE"
DIRECT = re.compile(r"ajuste\s+dire(c)?to", re.I)
OUTSIDE = re.compile(r"exclu|isen", re.I)  # excluded contracts and special-sector exemptions
MONTH = re.compile(r"^\d{4}-\d{2}$")
MISSING_SHARE = 0.01


def page(spec: dict) -> str:
    return f"https://dados.gov.pt/pt/datasets/{DATASET}/"


def _archives() -> tuple[dict[int, str], str]:
    """{year: url} of the JSON archives on dados.gov.pt, and when the newest was rebuilt."""
    js = net.get_json(API.format(DATASET))
    out, stamps = {}, []
    for r in js["resources"]:
        m = re.fullmatch(r"contratos(\d{4})\.zip", r.get("title", ""))
        if m:
            out[int(m.group(1))] = r["url"]
            stamps.append(r["last_modified"])
    if not out:
        raise ValueError(f"dados.gov.pt {DATASET}: no contratos<YYYY>.zip resources")
    gaps = [y for y in range(min(out), max(out)) if y not in out]
    if gaps:
        raise ValueError(f"dados.gov.pt {DATASET}: no archive for {gaps}")
    return out, max(stamps)


def _count(url: str, year: int, counts: dict[str, list[int]]) -> None:
    """Add one archive's contracts to counts {month: [counted, direct, without a procedure type]}."""
    raw = net.get_bytes(url, timeout=600)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".json")]
        if len(names) != 1:
            raise ValueError(f"BASE archive {year}: {len(names)} JSON files inside, expected one")
        with z.open(names[0]) as f:
            for c in ijson.items(f, "item"):
                month = str(c.get("dataPublicacao") or "")[:7]
                if not MONTH.match(month):
                    raise ValueError(f"BASE archive {year}: contract {c.get('idcontrato')} has publication date {c.get('dataPublicacao')!r}")
                row = counts.setdefault(month, [0, 0, 0])
                kind = c.get("tipoprocedimento")
                if not kind:
                    row[2] += 1
                elif not OUTSIDE.search(kind):
                    row[0] += 1
                    row[1] += bool(DIRECT.search(kind))


def _old(sid: str) -> list[tuple[str, float]]:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        return []
    return [(p, float(v)) for p, v in json.loads(path.read_text(encoding="utf-8"))["values"]["PT"]]


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: Portal BASE covers Portugal only; set compare = false")
    if series.freq != "M":
        raise ValueError(f"{series.id}: the BASE share is monthly; set freq = 'M'")
    since = series.fetch["since"]
    old = _old(series.id)
    archives, rebuilt = _archives()
    stamp = sources.DATA.parent / "cache" / f"{series.id}.stamp"
    if old and stamp.exists() and stamp.read_text(encoding="utf-8").strip() == rebuilt:
        return {"PT": old}
    counts: dict[str, list[int]] = {}
    for y in sorted(archives):
        _count(archives[y], y, counts)
    newest = max(counts)
    out = []
    for m in sorted(counts):
        if m < since or m >= newest:
            continue
        n, d, missing = counts[m]
        if missing > MISSING_SHARE * (n + missing):
            raise ValueError(f"BASE {m}: {missing} of {n + missing} contracts have no procedure type")
        out.append((m, 100 * d / n))
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(rebuilt, encoding="utf-8")
    return {"PT": out}
