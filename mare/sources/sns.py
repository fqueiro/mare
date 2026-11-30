"""The SNS transparency portal (transparencia.sns.gov.pt), an OpenDataSoft site.

fetch = { source = "sns", parts = [
    { dataset = "<id>", period = "periodo", num = ["<field>"], den = { <field> = 1, <field> = -1 } }, ... ],
    ytd = false }

Each part is a monthly dataset with one row per health unit (local health unit,
hospital, group of health centres), which the portal adds up itself (select
sum(...) group_by the period). With `den`, a value is 100 x the total of the num
fields over the total of the den fields, a share of all units together; without
it, the total of the num fields, times `scale` (optional: 1e-6 writes euros in
millions). A list of fields adds them; a table gives each a
weight, -1 subtracting it. With ytd = true the portal's figures are totals
since January: each month's own figure is its difference from the month before,
within the year, before the share is taken. A later part replaces an earlier one
where both have a month, which joins a dataset that stopped to the one that
replaced it; when the definition changed, mark the join with `breaks`.

The newest month is left out while it has fewer rows than the month before:
units report at different times, and a month that lacks some would read as a
fall. Earlier months are kept as published, since the number of units changes
when hospitals merge (into local health units in 2024).

The portal's terms (7.4) ask for the source to be named and for changes to be
identified: each explain text says that Maré adds up the units.
"""

from .. import net, periods

API = "https://transparencia.sns.gov.pt/api/explore/v2.1/catalog/datasets/{}/records"
NAME = "SNS, Portal da Transparência"
LIMIT = 1000  # months per request; a longer answer would be cut, so it fails instead


def page(spec: dict) -> str:
    return f"https://transparencia.sns.gov.pt/explore/dataset/{spec['parts'][-1]['dataset']}/"


def _weights(x: list | dict) -> dict[str, float]:
    return dict.fromkeys(x, 1.0) if isinstance(x, list) else {f: float(w) for f, w in x.items()}


def _months(part: dict) -> list[tuple[str, int, dict[str, float]]]:
    """(month, rows, {field: total}) for one dataset, oldest first."""
    ds, per = part["dataset"], part["period"]
    fields = list(dict.fromkeys([*_weights(part["num"]), *_weights(part.get("den", []))]))
    select = ", ".join([per, "count(*) as n_rows"] + [f"sum({f}) as s{i}" for i, f in enumerate(fields)])
    js = net.get_json(API.format(ds), {"select": select, "group_by": per, "order_by": per, "limit": LIMIT})
    rows = js.get("results")
    if not rows:
        raise ValueError(f"SNS {ds}: no results ({str(js)[:200]})")
    if len(rows) >= LIMIT:
        raise ValueError(f"SNS {ds}: {len(rows)} months, at the request limit; the answer may be cut")
    out = []
    for r in rows:
        month = periods.from_date(r[per], "M")
        totals = {f: r[f"s{i}"] for i, f in enumerate(fields)}
        empty = [f for f, v in totals.items() if v is None]
        if empty:
            raise ValueError(f"SNS {ds} {month}: no values for {empty}")
        out.append((month, r["n_rows"], {f: float(v) for f, v in totals.items()}))
    if len(out) > 1 and out[-1][1] < out[-2][1]:
        out = out[:-1]
    return out


def _flows(ds: str, months: list[tuple[str, int, dict[str, float]]]) -> list[tuple[str, dict[str, float]]]:
    """Each month's own figures from totals since January."""
    out = []
    prev = None
    for month, _, totals in months:
        y, m = int(month[:4]), int(month[5:])
        if m == 1:
            base = dict.fromkeys(totals, 0.0)
        elif prev is None:
            continue  # a dataset that starts after January: its first months cannot be differenced
        elif prev[0] != f"{y}-{m - 1:02d}":
            raise ValueError(f"SNS {ds}: {month} follows {prev[0]}; a missing month cannot be differenced")
        else:
            base = prev[1]
        flow = {f: v - base[f] for f, v in totals.items()}
        fell = [f for f, v in flow.items() if v < 0]
        if fell:
            raise ValueError(f"SNS {ds} {month}: the totals since January fell for {fell}")
        out.append((month, flow))
        prev = (month, totals)
    return out


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: the SNS portal covers Portugal only; set compare = false")
    if series.freq != "M":
        raise ValueError(f"{series.id}: the SNS datasets are monthly; set freq = 'M'")
    spec = series.fetch
    merged: dict[str, float] = {}
    for part in spec["parts"]:
        months = _months(part)
        flows = _flows(part["dataset"], months) if spec.get("ytd") else [(m, t) for m, _, t in months]
        for month, totals in flows:
            num = sum(w * totals[f] for f, w in _weights(part["num"]).items())
            if "den" in part:
                den = sum(w * totals[f] for f, w in _weights(part["den"]).items())
                if den <= 0:
                    raise ValueError(f"SNS {part['dataset']} {month}: the denominator is {den}")
                merged[month] = 100 * num / den
            else:
                merged[month] = spec.get("scale", 1) * num
    return {"PT": sorted(merged.items())}
