"""Anthropic Economic Index: Claude use per working-age resident, relative to the EU27,
by country and month.

fetch = { source = "anthropic", version = "v1.0",
          per = { dataset = "demo_pjanbroad", filters = { sex = "T", age = "Y15-64", unit = "NR" },
                  carry = true },
          ea = "members" }

Anthropic draws a fixed number of Claude.ai sessions each hour (chat and Cowork on
the Free, Pro and Max plans; not Team, Enterprise or the API), places each in a
country by its IP address, leaving out those it cannot place reliably (VPNs,
proxies, data centres), and publishes by country and month its AI Usage Index: the
country's share of located usage over its share of the working-age (15-64)
population of that month's published countries, with the World Bank's 2024
population in every month. The index times that population is proportional to
the country's usage within a month. This module divides it by Eurostat's residents
aged 15-64 instead and sets the 27 EU members together to 100:

    100 x (u_c / P_c) / (sum over the EU27 of u / sum of P)

ea = "members" adds the euro area (Eurostat's EA21) as its members' usage over
their population, on the same scale.

The series starts in the first month in which all 27 members are published (July
2024); a later month that lacks one raises. `per` names the Eurostat population
table, and a month takes the population on 1 January of its year. Eurostat fills
that table country by country, so every month uses one year for all 27: a month
whose year is not yet published for all of them is left out, unless per has
carry = true, which then uses the latest year all 27 have (the owner's choice;
those months change when their year's population comes out).

`version` pins the release version, which is a dataset configuration on Hugging
Face. Anthropic raises it when it revises months already published or changes how
the data are produced (sampling, classifier); a version newer than the pinned one
raises, so the owner reads its changelog before past values move. Within a
version, each monthly release adds a month, about 45 days after the month ends.
The rows come through Hugging Face's dataset viewer, which filters them on its
side (the whole file is about 2 GB).
"""

import csv
import io
import math
import re
from datetime import date

from .. import geo, net, periods
from . import eurostat

NAME = "Anthropic Economic Index"
DATASET = "Anthropic/EconomicIndex"
HUB = f"https://huggingface.co/datasets/{DATASET}"
VIEWER = "https://datasets-server.huggingface.co/"
# The index's denominator, the World Bank's population aged 15-64 in 2024, which the
# documentation says every month uses; published with the September 2025 release. It holds
# only while the README's definition of usage_per_capita_index says 2024 population: check
# that line before moving the version pin.
POPULATION = f"{HUB}/resolve/main/release_2025_09_15/data/intermediate/working_age_pop_2024_country.csv"
SPLIT = "claude_ai"
METRIC = "usage_per_capita_index"
COLUMNS = ("date_start", "date_end", "geo_id", "geo_level", "category_name", "hierarchy_level",
           "metric_id", "value", "node_name", "node_external_id")
PAGE = 100  # rows per page of the viewer's /filter, its maximum
EU27_ISO3 = ("AUT", "BEL", "BGR", "CYP", "CZE", "DEU", "DNK", "EST", "GRC", "ESP", "FIN", "FRA", "HRV",
             "HUN", "IRL", "ITA", "LTU", "LUX", "LVA", "MLT", "NLD", "POL", "PRT", "ROU", "SWE", "SVN",
             "SVK")
PER_KEYS = {"dataset", "filters", "carry"}


def page(spec: dict) -> str:
    return HUB


def _release(version: str) -> dict:
    """The pinned version's manifest, once it is the latest version and the dataset
    viewer holds the release the manifest describes."""
    splits = net.get_json(VIEWER + "splits", {"dataset": DATASET})
    if splits.get("pending") or splits.get("failed"):
        raise RuntimeError(f"Hugging Face's viewer has not finished converting {DATASET}: "
                           f"pending {splits.get('pending')}, failed {splits.get('failed')}")
    versions = sorted({s["config"] for s in splits["splits"]
                       if s["split"] == SPLIT and re.fullmatch(r"v\d+\.\d+", s["config"])},
                      key=lambda v: tuple(int(x) for x in v[1:].split(".")))
    if not versions:
        raise RuntimeError(f"{DATASET} lists no versioned configuration with a {SPLIT} split")
    if versions[-1] != version:
        raise RuntimeError(f"{DATASET}: the latest version is {versions[-1]}, the fetch pins {version}. A new "
                           f"version revises published months or changes the method: read the changelog in "
                           f"{HUB}/blob/main/{versions[-1]}/README.md, check that {METRIC} still uses 2024 "
                           f"population (the module's POPULATION file), then set version")
    manifest = net.get_json(f"{HUB}/resolve/main/{version}/manifest.json")
    if f"v{manifest['version']}" != version:
        raise RuntimeError(f"{DATASET}: the manifest in {version}/ says version {manifest['version']}")
    absent = [c for c in COLUMNS if c not in manifest["schema"]]
    if absent:
        raise ValueError(f"{DATASET} {version}: the manifest's schema lacks {absent}")
    rows = manifest["files"][f"{SPLIT}.csv"]["rows"]
    size = net.get_json(VIEWER + "size", {"dataset": DATASET, "config": version})
    held = [s["num_rows"] for s in size["size"]["splits"] if s["split"] == SPLIT]
    if size.get("partial") or held != [rows]:
        raise RuntimeError(f"{DATASET} {version}: the viewer holds {held} rows of {SPLIT} (partial: "
                           f"{size.get('partial')}), the manifest {rows}; the viewer may not have converted "
                           f"release {manifest['release']} yet")
    return manifest


def _wb_population(iso3: dict[str, str]) -> dict[str, float]:
    """{member: World Bank population aged 15-64 in 2024} from Anthropic's file."""
    reader = csv.DictReader(io.StringIO(net.get_bytes(POPULATION).decode("utf-8-sig")))
    need = {"iso_alpha_3", "year", "working_age_pop"}
    if not need <= set(reader.fieldnames or []):
        raise ValueError(f"{POPULATION}: expected columns {sorted(need)}, got {reader.fieldnames}")
    out: dict[str, float] = {}
    for r in reader:
        g = iso3.get(r["iso_alpha_3"])
        if g is None:
            continue
        if g in out:
            raise ValueError(f"{POPULATION}: two rows for {r['iso_alpha_3']}")
        if r["year"] != "2024":
            raise ValueError(f"{POPULATION}: {r['iso_alpha_3']} is for {r['year']}, not 2024")
        out[g] = float(r["working_age_pop"])
        if not out[g] > 0:
            raise ValueError(f"{POPULATION}: {r['iso_alpha_3']} has population {out[g]}")
    absent = sorted(set(iso3.values()) - set(out))
    if absent:
        raise ValueError(f"{POPULATION} has no rows for {absent}")
    return out


def _index(version: str, iso3: dict[str, str]) -> dict[str, dict[str, float]]:
    """{member: {month: usage index}}, the "overall" rows of the members."""
    geos = " OR ".join(f"\"geo_id\"='{c}'" for c in sorted(iso3))  # the viewer rejects IN (...)
    where = (f"\"category_name\"='overall' AND \"metric_id\"='{METRIC}' AND \"geo_level\"='country' "
             f"AND ({geos})")
    rows: list[dict] = []
    total, offset = None, 0
    while total is None or offset < total:
        got = net.get_json(VIEWER + "filter", {"dataset": DATASET, "config": version, "split": SPLIT,
                                               "where": where, "offset": offset, "length": PAGE})
        names = tuple(f["name"] for f in got["features"])
        if names != COLUMNS:
            raise ValueError(f"{DATASET} {version} {SPLIT}: columns are {names}, expected {COLUMNS}")
        if got.get("partial"):
            raise RuntimeError(f"{DATASET} {version} {SPLIT}: the viewer filtered part of the data only")
        if total is not None and got["num_rows_total"] != total:
            raise RuntimeError(f"{DATASET} {version}: the filter's row count changed during the fetch")
        total = got["num_rows_total"]
        rows += [r["row"] for r in got["rows"]]
        offset += PAGE
    if len(rows) != total:
        raise RuntimeError(f"{DATASET} {version}: fetched {len(rows)} rows, the filter reports {total}")
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        key = (r["category_name"], r["metric_id"], r["geo_level"], r["hierarchy_level"])
        if key != ("overall", METRIC, "country", 0) or r["geo_id"] not in iso3:
            raise ValueError(f"{DATASET} {version}: unexpected row {r}")
        start, end = date.fromisoformat(r["date_start"]), date.fromisoformat(r["date_end"])
        if start.day != 1 or end != date(start.year + start.month // 12, start.month % 12 + 1, 1):
            raise ValueError(f"{DATASET} {version}: row for {r['date_start']} to {r['date_end']} is not a month")
        p = periods.from_date(r["date_start"], "M")
        g, v = iso3[r["geo_id"]], r["value"]
        if not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
            raise ValueError(f"{DATASET} {version}: {g} {p} has index {v!r}")
        if p in out.setdefault(g, {}):
            raise ValueError(f"{DATASET} {version}: two rows for {g} {p}")
        out[g][p] = float(v)
    return out


def fetch(series, geos):
    spec = series.fetch
    if series.freq != "M":
        raise ValueError(f"{series.id}: the Anthropic Economic Index is monthly")
    version = spec.get("version")
    if not version:
        raise ValueError(f'{series.id}: set version (e.g. "v1.0"), the release version the values come from')
    per = spec.get("per")
    if not per:
        raise ValueError(f"{series.id}: per must name the Eurostat population to divide by")
    extra = set(per) - PER_KEYS
    if extra:
        raise ValueError(f"{series.id}: per takes {sorted(PER_KEYS)}, not {sorted(extra)}")
    members = "EA" in geos
    if members and spec.get("ea") != "members":
        raise ValueError(f'{series.id}: Anthropic publishes no euro area; set ea = "members" or ref = "none"')
    wanted = ["PT", *(g for g in geos if g != "EA")]
    outside = [g for g in wanted if g not in geo.EU27]
    if outside:
        raise ValueError(f"{series.id}: the measure is relative to the EU27, and {outside} are not members")
    iso3 = {c: geo.from_iso3(c) for c in EU27_ISO3}
    if sorted(iso3.values()) != sorted(geo.EU27):
        raise ValueError(f"EU27_ISO3 maps to {sorted(iso3.values())}, not to geo.EU27")

    manifest = _release(version)
    wb = _wb_population(iso3)
    index = _index(version, iso3)
    absent = [g for g in geo.EU27 if g not in index]
    if absent:
        raise ValueError(f"{DATASET} {version}: no {METRIC} rows for {absent}")
    months = sorted({p for obs in index.values() for p in obs})
    full = [p for p in months if all(p in index[g] for g in geo.EU27)]
    if not full:
        raise ValueError(f"{DATASET} {version}: no month publishes all 27 EU members")
    gaps = {p: [g for g in geo.EU27 if p not in index[g]] for p in months if p > full[0] and p not in full}
    if gaps:
        raise ValueError(f"{DATASET} {version}: members missing after {full[0]}: {gaps}")
    through = periods.from_date(manifest["data_through"], "M")
    if months[-1] != through:
        raise ValueError(f"{DATASET} {version}: the latest month is {months[-1]}, the manifest says {through}")

    pop = eurostat.table(per["dataset"], per.get("filters", {}), list(geo.EU27), "A")
    years = sorted(set.intersection(*(set(pop[g]) for g in geo.EU27)))
    if not years:
        raise ValueError(f"Eurostat {per['dataset']}: no year has all 27 EU members")
    bad = [(g, y) for g in geo.EU27 for y in years if not pop[g][y] > 0]
    if bad:
        raise ValueError(f"Eurostat {per['dataset']}: non-positive population for {bad}")

    def year(p: str) -> str | None:
        """The population year for month p: its own, or with carry the latest all 27 have."""
        y = p[:4]
        if y in years:
            return y
        if y > years[-1]:
            return years[-1] if per.get("carry", False) else None
        lack = [g for g in geo.EU27 if y not in pop[g]]
        raise ValueError(f"Eurostat {per['dataset']}: {y} is missing for {lack}")

    out: dict[str, dict[str, float]] = {g: {} for g in wanted}
    ea: dict[str, float] = {}
    for p in full:
        y = year(p)
        if y is None:
            continue
        u = {g: index[g][p] * wb[g] for g in geo.EU27}  # proportional to usage within the month
        n = {g: pop[g][y] for g in geo.EU27}
        base = sum(u.values()) / sum(n.values())
        for g in wanted:
            out[g][p] = 100 * u[g] / n[g] / base
        if members:
            ea[p] = 100 * sum(u[g] for g in geo.EA21) / sum(n[g] for g in geo.EA21) / base
    if members:
        out["EA"] = ea
    result = {}
    for g, obs in out.items():
        if not obs:
            raise ValueError(f"{DATASET} {series.id}: {g} has no values")
        result[g] = sorted(obs.items())
    return result
