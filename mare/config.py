"""Read and validate tracking.toml, the file that says what the dashboard tracks."""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import periods

ROOT = Path(__file__).resolve().parent.parent
TRACKING = ROOT / "tracking.toml"

# In page order, by family: the economy now, the state, the long run (site/src/lib/i18n.ts FAMILIES).
SECTIONS = ("activity", "labour", "prices", "energy", "housing", "markets", "external", "outlook",
            "public", "health", "justice", "education",
            "productivity", "firms", "technology", "demography", "migration", "inequality")
UNITS = ("pct", "pp", "eur_m2", "eur", "index", "eur_m", "eur_bn", "count", "thousand", "bp", "pct_gdp",
         "pct_eu", "gwh", "eur_l", "eur_mwh", "days", "score", "per_mn", "times", "years", "per_woman", "per_k", "per_100k", "eur_kwh",
         "per_k_wa", "per_100k_wa", "per_mn_wa", "mbps")
SHOWS = ("level", "yoy", "change", "ytd")
FREQS = ("D", "W", "M", "Q", "S", "A")
# The sub-headings of a long section, in page order; their labels are in the site's i18n.
GROUPS = ("size", "owners", "investment", "dynamics", "courts", "safety", "integrity",
          "skills", "adoption", "software", "ideas")
REQUIRED = ("id", "section", "name", "note", "unit", "show", "freq", "lag", "fetch")
OPTIONAL = ("headline", "compare", "topics", "say", "hide", "peers", "refs", "explain", "measure", "digits",
            "group", "aside", "crossings", "breaks", "min_obs", "variants", "tab")
# {id} in an aside is that series' latest value, {id.period} its latest period,
# {id@2000} its value in that period.
ASIDE_FIELD = re.compile(r"\{([a-z0-9_]+)(\.period|@[0-9]{4}(?:-[0-9Q]{1,2})?)?\}")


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
    hide: bool = False
    peers: str = ""
    refs: list = field(default_factory=list)
    explain: dict = field(default_factory=dict)
    measure: dict = field(default_factory=dict)
    digits: int | None = None
    group: str = ""
    aside: dict = field(default_factory=dict)
    crossings: bool = False
    # Changes of definition, [{ at = "<period>", label = { pt, en } }]: the chart
    # draws a segment on each side and no change is computed across one.
    breaks: list = field(default_factory=list)
    # The card stays hidden until Portugal's series has this many observations
    # (a series Maré builds day by day from today); the site applies it.
    min_obs: int = 0
    # Series shown in turn in this card's place (research by field), each with a
    # button labelled by its `tab`; they keep their own files and table rows.
    variants: list = field(default_factory=list)
    tab: dict = field(default_factory=dict)


def comparable(s: Series, obs: list) -> list:
    """Portugal's observations from the series' latest change of definition on,
    the only ones a change or a comparison may use."""
    cuts = [b["at"] for b in s.breaks if obs and b["at"] <= obs[-1][0]]
    return [o for o in obs if o[0] >= max(cuts)] if cuts else obs


@dataclass(frozen=True)
class Question:
    id: str
    ask: dict
    series: list
    note: dict
    see: str = ""


@dataclass(frozen=True)
class Tracking:
    series: list[Series]
    countries: dict[str, list[str]]
    questions: list[Question] = field(default_factory=list)

    def comparators(self, s: Series) -> list[str]:
        """The countries a compare = true series fetches: the European ones and
        its reference line, the euro area unless its fetch names another
        listed in [countries] reference (EAMED) or none (ref = "none")."""
        ref = s.fetch.get("ref", "EA")
        return list(self.countries["europe"]) + ([] if ref == "none" else [ref])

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
    for r in raw.get("refs", []):
        if set(r) != {"value", "label"} or set(r["label"]) != {"pt", "en"} or not isinstance(r["value"], (int, float)):
            raise ValueError(f"series {sid}: each ref needs a numeric value and a label in pt and en")
    if "explain" in raw and set(raw["explain"]) != {"pt", "en"}:
        raise ValueError(f"series {sid}: explain needs exactly pt and en")
    if "aside" in raw and set(raw["aside"]) != {"pt", "en"}:
        raise ValueError(f"series {sid}: aside needs exactly pt and en")
    if "digits" in raw and (not isinstance(raw["digits"], int) or not 0 <= raw["digits"] <= 3):
        raise ValueError(f"series {sid}: digits must be a whole number from 0 to 3")
    if "crossings" in raw and (not isinstance(raw["crossings"], bool) or not (raw.get("compare") or raw.get("peers"))):
        raise ValueError(f"series {sid}: crossings = true needs a series with comparators (compare or peers)")
    for b in raw.get("breaks", []):
        if set(b) != {"at", "label"} or set(b["label"]) != {"pt", "en"}:
            raise ValueError(f"series {sid}: each break needs at and a label in pt and en")
        if raw["freq"] != "M":
            raise ValueError(f"series {sid}: breaks are drawn on monthly series only")
        periods.check(b["at"], raw["freq"])
    if "min_obs" in raw and (not isinstance(raw["min_obs"], int) or raw["min_obs"] < 2):
        raise ValueError(f"series {sid}: min_obs must be a whole number of at least 2")
    if "group" in raw and raw["group"] not in GROUPS:
        raise ValueError(f"series {sid}: group = {raw['group']!r}, expected one of {GROUPS}")
    if "tab" in raw and set(raw["tab"]) != {"pt", "en"}:
        raise ValueError(f"series {sid}: tab needs exactly pt and en")
    if "variants" in raw and (not raw["variants"] or not all(isinstance(v, str) for v in raw["variants"]) or "tab" not in raw):
        raise ValueError(f"series {sid}: variants must list series ids, and the card needs a tab label")
    # What a number shown away from its chart is ("variação homóloga", "% do PIB"):
    # every series with a card has one.
    if not raw.get("hide") and ("measure" not in raw or set(raw["measure"]) != {"pt", "en"}):
        raise ValueError(f"series {sid}: a series with a card needs measure = {{ pt, en }}")
    return Series(**raw)


def load(path: Path = TRACKING) -> Tracking:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    unknown = set(raw) - {"series", "countries", "question", "event"}
    if unknown:
        raise ValueError(f"{path.name}: unknown top-level keys {sorted(unknown)}")
    keys = {"id", "from", "to", "label", "off_scale_to", "off_scale_to_yoy"}
    for ev in raw.get("event", []):
        if not {"id", "from", "label"} <= set(ev) <= keys or set(ev["label"]) != {"pt", "en"}:
            raise ValueError(f"event {ev.get('id', '?')}: needs id, from, label (pt, en), optionally to and off_scale_to(_yoy)")
        for k in ("from", "to", "off_scale_to", "off_scale_to_yoy"):
            if k in ev:
                periods.check(ev[k], "M")
        if "off_scale_to_yoy" in ev and "off_scale_to" not in ev:
            raise ValueError(f"event {ev['id']}: off_scale_to_yoy needs off_scale_to")
    series = [_series(s) for s in raw["series"]]
    ids = [s.id for s in series]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"{path.name}: duplicate series ids {sorted(dupes)}")
    by_id = {s.id: s for s in series}
    # A card's variants share its section, unit and frequency, carry a tab label,
    # and belong to that one card.
    variant_of: dict[str, str] = {}
    for s in series:
        for v in s.variants:
            o = by_id.get(v)
            if o is None or o is s or o.variants or o.hide or v in variant_of:
                raise ValueError(f"series {s.id}: variant {v!r} must be another shown series, in no other group")
            if (o.section, o.unit, o.freq) != (s.section, s.unit, s.freq) or not o.tab:
                raise ValueError(f"series {s.id}: variant {v} needs the card's section, unit and freq, and a tab label")
            variant_of[v] = s.id
    refs = raw["countries"].get("reference", [])
    for s in series:
        ref = s.fetch.get("ref", "EA")
        if s.compare and ref != "none" and ref not in refs:
            raise ValueError(f"series {s.id}: ref = {ref!r} is not in [countries] reference {refs}")
        for text in s.aside.values():
            unknown = [m.group(1) for m in ASIDE_FIELD.finditer(text) if m.group(1) not in by_id]
            if unknown:
                raise ValueError(f"series {s.id}: aside names unknown series {unknown}")
        if s.peers:
            p = by_id.get(s.peers)
            if not p or not p.compare or p.freq != s.freq or s.compare:
                raise ValueError(
                    f"series {s.id}: peers must name a compare = true series of the same frequency, "
                    f"and the series itself must not compare"
                )
        if s.hide and s.headline:
            raise ValueError(f"series {s.id}: a hidden series cannot be a headline")
    questions = []
    for q in raw.get("question", []):
        if not {"id", "ask", "series", "note"} <= set(q) <= {"id", "ask", "series", "note", "see"}:
            raise ValueError(f"question {q.get('id', '?')}: needs id, ask, series, note and optionally see")
        if "see" in q and q["see"] not in SECTIONS:
            raise ValueError(f"question {q['id']}: see = {q['see']!r} is not a section")
        # A series is an id, or "id:GEO" for one comparator country of a compare = true series.
        missing = [i for i in q["series"] if i.split(":")[0] not in ids]
        if missing:
            raise ValueError(f"question {q['id']}: unknown series {missing}")
        for i in q["series"]:
            if ":" in i and not next(s for s in series if s.id == i.split(":")[0]).compare:
                raise ValueError(f"question {q['id']}: {i} names a country of a series without comparators")
        questions.append(Question(**q))
    return Tracking(series=series, countries=raw["countries"], questions=questions)
