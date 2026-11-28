"""Read and validate tracking.toml, the file that says what the dashboard tracks."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRACKING = ROOT / "tracking.toml"

SECTIONS = ("activity", "labour", "prices", "housing", "markets", "public", "external", "outlook")
UNITS = ("pct", "pp", "eur_m2", "eur", "index", "eur_m", "eur_bn", "count", "thousand", "bp", "pct_gdp")
SHOWS = ("level", "yoy", "change")
FREQS = ("D", "W", "M", "Q", "A")
REQUIRED = ("id", "section", "name", "note", "unit", "show", "freq", "lag", "fetch")
OPTIONAL = ("headline", "compare", "topics", "say")


@dataclass(frozen=True)
class Series:
    id: str
    section: str
    name: dict
    note: dict
    unit: str
    show: str
    freq: str
    lag: int
    fetch: dict
    headline: bool = False
    compare: bool = False
    topics: list = field(default_factory=list)
    say: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Question:
    id: str
    ask: dict
    series: list
    note: dict


@dataclass(frozen=True)
class Tracking:
    series: list[Series]
    countries: dict[str, list[str]]
    questions: list[Question] = field(default_factory=list)

    @property
    def comparators(self) -> list[str]:
        return [c for group in self.countries.values() for c in group]

    def get(self, sid: str) -> Series:
        for s in self.series:
            if s.id == sid:
                return s
        raise KeyError(f"no series {sid!r} in {TRACKING.name}")


def _series(raw: dict) -> Series:
    sid = raw.get("id", "?")
    missing = [k for k in REQUIRED if k not in raw]
    unknown = [k for k in raw if k not in REQUIRED + OPTIONAL]
    if missing or unknown:
        raise ValueError(f"series {sid}: missing {missing}, unknown {unknown}")
    for key, allowed in (("section", SECTIONS), ("unit", UNITS), ("show", SHOWS), ("freq", FREQS)):
        if raw[key] not in allowed:
            raise ValueError(f"series {sid}: {key} = {raw[key]!r}, expected one of {allowed}")
    for key in ("name", "note"):
        if set(raw[key]) != {"pt", "en"}:
            raise ValueError(f"series {sid}: {key} needs exactly pt and en")
    if "source" not in raw["fetch"]:
        raise ValueError(f"series {sid}: fetch has no source")
    return Series(**raw)


def load(path: Path = TRACKING) -> Tracking:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    unknown = set(raw) - {"series", "countries", "question"}
    if unknown:
        raise ValueError(f"{path.name}: unknown top-level keys {sorted(unknown)}")
    series = [_series(s) for s in raw["series"]]
    ids = [s.id for s in series]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"{path.name}: duplicate series ids {sorted(dupes)}")
    questions = []
    for q in raw.get("question", []):
        if set(q) != {"id", "ask", "series", "note"}:
            raise ValueError(f"question {q.get('id', '?')}: needs exactly id, ask, series, note")
        missing = [i for i in q["series"] if i not in ids]
        if missing:
            raise ValueError(f"question {q['id']}: unknown series {missing}")
        questions.append(Question(**q))
    return Tracking(series=series, countries=raw["countries"], questions=questions)
