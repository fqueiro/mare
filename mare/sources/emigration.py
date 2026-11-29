"""Emigration rates to the rest of Europe by schooling, from Eurostat's labour
force surveys: of a country's citizens aged 15-64, the share who live in
another EU or EFTA country.

fetch = { source = "emigration", level = "graduates" | "all" }

    graduates  citizens with tertiary education living in another EU or EFTA
               country, over all citizens with tertiary education (abroad and
               at home)
    all        the same for citizens at every level of schooling

Abroad: lfst_lmbpcited (citizens by country of citizenship, living in another
EU27 or EFTA country, by education), leaving out cells flagged low reliability
and a country's year whose total is under half its previous year's, since
Eurostat fills a year country of residence by country of residence. At home:
lfsa_pganws (nationals living in their own country) and edat_lfs_9911 (their
share with tertiary education). Ages 15-64 throughout, the band all three
tables share. The euro area (its 21 members of 2026) adds up its members'
citizens abroad and at home, in the years covering at least MEMBERS_SHARE of them.
"""

from .. import geo
from . import eurostat

NAME = "Eurostat"
LEVELS = ("graduates", "all")
AGE = "Y15-64"
MEMBERS_SHARE = 0.75


def page(spec: dict) -> str:
    return "https://ec.europa.eu/eurostat/databrowser/view/lfst_lmbpcited/default/table"


def _counts(codes: list[str]) -> dict[str, dict[str, tuple[float, float, float, float]]]:
    """{country: {year: (graduates abroad, all abroad, graduates at home, all at home)}}, in thousands."""
    abroad = eurostat.table(
        "lfst_lmbpcited", {"unit": "THS_PER", "age": AGE, "c_resid": "EU27_2020_EFTA"}, codes, "A",
        share={"dim": "isced11", "num": {"ED5-8": 1}, "den": {"TOTAL": 1}}, country="citizen",
        drop_flags=("u",), complete=0.5, parts=True,
    )
    home = eurostat.table("lfsa_pganws", {"unit": "THS_PER", "sex": "T", "age": AGE, "citizen": "NAT", "wstatus": "POP"},
                          codes, "A")
    tertiary = eurostat.table("edat_lfs_9911", {"unit": "PC", "sex": "T", "age": AGE, "citizen": "NAT", "isced11": "ED5-8"},
                              codes, "A")
    out = {}
    for g in codes:
        out[g] = {
            y: (e_t, e, home[g][y] * tertiary[g][y] / 100, home[g][y])
            for y, (e_t, e) in abroad[g].items()
            if home[g].get(y) and tertiary[g].get(y) is not None
        }
    return out


def _rate(level: str, e_t: float, e: float, r_t: float, r: float) -> float:
    return 100 * e_t / (e_t + r_t) if level == "graduates" else 100 * e / (e + r)


def fetch(series, geos):
    level = series.fetch.get("level")
    if level not in LEVELS:
        raise ValueError(f"{series.id}: level = {level!r}, expected one of {LEVELS}")
    ref = series.fetch.get("ref", "EA")
    if ref not in ("EA", "none"):
        raise ValueError(f"{series.id}: emigration rates draw the euro area or nothing, not {ref!r}")
    wanted = ["PT", *(g for g in geos if g != "EA")]
    members = list(geo.EA21) if "EA" in geos else []
    counts = _counts(list(dict.fromkeys([*wanted, *members])))
    absent = [g for g in wanted if not counts[g]]
    if absent:
        raise ValueError(f"{series.id}: no year with every table for {absent}")
    out = {g: sorted((y, _rate(level, *c)) for y, c in counts[g].items()) for g in wanted}
    if members:
        ea = []
        for y in sorted({y for m in members for y in counts[m]}):
            have = [counts[m][y] for m in members if y in counts[m]]
            if len(have) >= MEMBERS_SHARE * len(members):
                ea.append((y, _rate(level, *(sum(c[i] for c in have) for i in range(4)))))
        if not ea:
            raise ValueError(f"{series.id}: no year covers enough euro-area members")
        out["EA"] = ea
    return out
