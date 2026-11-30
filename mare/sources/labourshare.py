"""The labour share of GDP, adjusted for self-employment, from Eurostat's national accounts.

fetch = { source = "labourshare" }

100 x compensation of employees (nama_10_gdp D1) x total employment over
employees (nama_10_a10_e EMP_DC / SAL_DC, persons, all industries) / GDP at
market prices (nama_10_gdp B1GQ), at current prices, by year. Each self-employed
person is counted at the average compensation per employee, the method of the
European Commission's adjusted wage share (AMECO's ALCD0): in national accounts
their income is mixed income, counted with profits, so the unadjusted share
understates labour's part where self-employment is common. The euro area is
Eurostat's EA21 aggregate.
"""

from . import eurostat

NAME = "Eurostat"
INPUTS = (
    ("nama_10_gdp", {"unit": "CP_MEUR", "na_item": "D1"}),
    ("nama_10_gdp", {"unit": "CP_MEUR", "na_item": "B1GQ"}),
    ("nama_10_a10_e", {"unit": "THS_PER", "na_item": "EMP_DC", "nace_r2": "TOTAL"}),
    ("nama_10_a10_e", {"unit": "THS_PER", "na_item": "SAL_DC", "nace_r2": "TOTAL"}),
)


def page(spec: dict) -> str:
    return "https://ec.europa.eu/eurostat/databrowser/view/nama_10_gdp/default/table"


def fetch(series, geos):
    if series.freq != "A":
        raise ValueError(f"{series.id}: the labour share is annual; set freq = 'A'")
    codes = {"PT": "PT"} | {("EA21" if g == "EA" else g): g for g in geos}
    d1, gdp, emp, sal = (eurostat.table(ds, f, list(codes), "A") for ds, f in INPUTS)
    out = {}
    for code, g in codes.items():
        years = sorted(set(d1[code]) & set(gdp[code]) & set(emp[code]) & set(sal[code]))
        obs = [(y, 100 * d1[code][y] * emp[code][y] / sal[code][y] / gdp[code][y])
               for y in years if gdp[code][y] and sal[code][y]]
        if not obs:
            raise ValueError(f"{series.id}: {code} has no year with all four inputs")
        out[g] = obs
    return out
