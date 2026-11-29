"""Where Portugal's GDP per head stands against the EU, factor by factor, from
Eurostat's national accounts and population statistics.

fetch = { source = "accounts", factor = "<factor>" }       Portugal only

GDP per head = GDP per hour worked x hours worked per person aged 15-64 x the
share of the population aged 15-64. Relative to the EU27 (EU = 100):
    hours_wa       hours worked (nama_10_a10_e, whole economy, domestic concept)
                   per person aged 15-64
    wa_share       the share of the population aged 15-64 (demo_pjanbroad, on
                   1 January)
The number aged 15-64 is that share times the national-accounts population
(nama_10_pe), the one Eurostat divides GDP by, so with Eurostat's own per-hour
index (nama_10_lp_ulc) the three factors multiply to its GDP per head.

Two more answer how much that population matters for Portugal, whose
demographic statistics were revised up for immigration from 2022 while the
national accounts were not:
    gdp_head_demo  GDP per head in PPS on the demographic population (demo_pjan,
                   the mean of 1 January of the year and of the next), EU = 100
    gdp_head_na    the same on the national-accounts population, Eurostat's own
                   figure, for the same years, so the two compare like with like
    pop_gap        how far that demographic population is above the national-
                   accounts one, in % (Portugal's own figure, not relative)
All three stop at the last year with the next 1 January published.
"""

from . import eurostat

NAME = "Eurostat"
FACTORS = ("hours_wa", "wa_share", "gdp_head_demo", "gdp_head_na", "pop_gap")
EU = "EU27_2020"


def page(spec: dict) -> str:
    return "https://ec.europa.eu/eurostat/databrowser/view/nama_10_lp_ulc/default/table"


def _get(dataset: str, filters: dict) -> dict:
    return eurostat.table(dataset, filters, ["PT", EU], "A")


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: the accounts source covers Portugal only; set compare = false")
    factor = series.fetch.get("factor")
    if factor not in FACTORS:
        raise ValueError(f"{series.id}: factor = {factor!r}, expected one of {FACTORS}")
    na_pop = _get("nama_10_pe", {"unit": "THS_PER", "na_item": "POP_NC"})
    if factor in ("hours_wa", "wa_share"):
        wa = _get("demo_pjanbroad", {"unit": "NR", "sex": "T", "age": "Y15-64"})
        tot = _get("demo_pjanbroad", {"unit": "NR", "sex": "T", "age": "TOTAL"})
        share = {g: {p: wa[g][p] / tot[g][p] for p in wa[g] if tot[g].get(p)} for g in ("PT", EU)}
        if factor == "wa_share":
            rel = {p: 100 * share["PT"][p] / share[EU][p] for p in share["PT"] if p in share[EU]}
        else:
            hours = _get("nama_10_a10_e", {"unit": "THS_HW", "na_item": "EMP_DC", "nace_r2": "TOTAL"})
            per = {
                g: {p: hours[g][p] / (share[g][p] * na_pop[g][p]) for p in hours[g] if p in share[g] and p in na_pop[g]}
                for g in ("PT", EU)
            }
            rel = {p: 100 * per["PT"][p] / per[EU][p] for p in per["PT"] if p in per[EU]}
    else:
        jan = _get("demo_pjan", {"unit": "NR", "sex": "T", "age": "TOTAL"})
        # The year's mean population: 1 January of the year and of the next, in thousands.
        mean = {g: {p: (jan[g][p] + jan[g][str(int(p) + 1)]) / 2000 for p in jan[g] if str(int(p) + 1) in jan[g]}
                for g in ("PT", EU)}
        if factor == "pop_gap":
            rel = {p: 100 * (mean["PT"][p] / na_pop["PT"][p] - 1) for p in mean["PT"] if p in na_pop["PT"]}
        else:
            gdp = _get("nama_10_gdp", {"unit": "CP_MPPS_EU27_2020", "na_item": "B1GQ"})
            pop = mean if factor == "gdp_head_demo" else na_pop
            head = {g: {p: gdp[g][p] / pop[g][p] for p in mean[g] if p in gdp[g] and p in pop[g]} for g in ("PT", EU)}
            rel = {p: 100 * head["PT"][p] / head[EU][p] for p in head["PT"] if p in head[EU]}
    if not rel:
        raise ValueError(f"{series.id}: no year with every input")
    return {"PT": sorted(rel.items())}
