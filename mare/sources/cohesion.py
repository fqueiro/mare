"""The EU's Cohesion Open Data platform (cohesiondata.ec.europa.eu), a Socrata site.

fetch = { source = "cohesion", funds = ["ERDF", "CF", "ESF+", "JTF"] }

The 2021-2027 payments time series (dataset pbbz-hmfu) gives, for each programme
and fund, the EU amount planned and the net payments the Commission has made,
cumulated to the end of each year; the current year's rows are updated as
payments are made. A value is 100 x the payments over the planned amount, all of
a country's programmes added up for the funds listed: ERDF, the Cohesion Fund,
ESF+ and the Just Transition Fund make up cohesion policy (Portugal 2030), and
the same table also holds home-affairs, fisheries, rural and external funds.
Interreg programmes, which span countries (ms = "TC"), are left out. The euro
area adds up its members (EA21), in the years that cover at least MEMBERS_SHARE
of them. The data are in the public domain (CC0).
"""

from .. import geo, net

URL = "https://cohesiondata.ec.europa.eu/resource/pbbz-hmfu.json"
NAME = "Comissão Europeia, Cohesion Open Data"
MEMBERS_SHARE = 0.75


def page(spec: dict) -> str:
    return "https://cohesiondata.ec.europa.eu/2021-2027-Finances/2021-2027-EU-payment-details-timeseries-/pbbz-hmfu"


def fetch(series, geos):
    if series.freq != "A":
        raise ValueError(f"{series.id}: the cohesion payments are cumulated by year; set freq = 'A'")
    funds = series.fetch["funds"]
    countries = ["PT", *(g for g in geos if g != "EA")]
    members = list(geo.EA21) if "EA" in geos else []
    codes = sorted(set(countries) | set(members))
    quote = lambda xs: ", ".join(f"'{x}'" for x in xs)
    rows = net.get_json(URL, {
        "$select": "ms, year, sum(total_net_payments) as paid, sum(actual_plan_eu_amt_latest_adop) as plan",
        "$where": f"fund in ({quote(funds)}) and ms in ({quote(codes)})",
        "$group": "ms, year",
        "$limit": 5000,
    })
    if len(rows) >= 5000:
        raise ValueError(f"{series.id}: {len(rows)} rows, at the request limit; the answer may be cut")
    sums: dict[str, dict[str, tuple[float, float]]] = {}
    for r in rows:
        paid, plan = float(r["paid"]), float(r["plan"])
        if plan <= 0:
            raise ValueError(f"{series.id}: {r['ms']} {r['year']} has a planned amount of {plan}")
        sums.setdefault(r["ms"], {})[r["year"]] = (paid, plan)
    absent = [c for c in codes if c not in sums]
    if absent:
        raise ValueError(f"{series.id}: no payments for {absent}")
    out = {c: sorted((y, 100 * p / q) for y, (p, q) in sums[c].items()) for c in countries}
    if members:
        years = sorted({y for m in members for y in sums[m]})
        ea = []
        for y in years:
            have = [m for m in members if y in sums[m]]
            if len(have) >= MEMBERS_SHARE * len(members):
                ea.append((y, 100 * sum(sums[m][y][0] for m in have) / sum(sums[m][y][1] for m in have)))
        out["EA"] = ea
    return out
