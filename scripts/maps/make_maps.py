# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "numpy>=2",
#     "pyproj>=3.6",
#     "shapely>=2.1",
# ]
# ///
"""Build the base maps that the analyses' choropleth charts draw.

    uv run scripts/maps/make_maps.py

The script downloads its sources into ~/.local/share/mare/maps-cache/src, once (delete a
file there to fetch it again), and writes site/src/data/maps/<id>.json:

    pt-nuts2-2021, pt-nuts3-2021   Portugal's NUTS 2 and NUTS 3 regions in the NUTS 2021
    pt-nuts2-2024, pt-nuts3-2024   and NUTS 2024 classifications, from Eurostat GISCO at 1:1M
    pt-municipios                  the 308 municipalities, from DGT's CAOP 2025
    europe                         European countries, from GISCO's countries 2024 at 1:3M,
                                   with Kosovo from GISCO's NUTS 2024 level 0

A map is a JSON object:

    id, version         the map's id and the classification's year (CAOP's edition)
    viewBox             [0, 0, w, h], about 1000 units on the longer side, y downwards
    projection          the main projection (EPSG code)
    source              {pt, en}: the attribution the source's licence asks for
    insets              [{id, name {pt, en}, frame [x, y, w, h], projection, scale, note}]:
                        the framed boxes that hold the Azores and Madeira; scale is the
                        inset's scale relative to the main map's, note null or {pt, en}
                        saying what the inset changes from the geography
    regions             [{code, name {pt, en}, d, centroid [x, y], inset}], sorted by code:
                        d is SVG path data, centroid a point inside the region for a
                        label, inset null or the id of the inset that holds the region

Codes are Eurostat's NUTS ids, INE's four-digit municipality codes (DTMN, "1106" is
Lisboa) and Eurostat's country codes (EL Greece, UK the United Kingdom, XK Kosovo).

Neighbouring regions share their borders vertex for vertex: each map is simplified as a
coverage (shapely.coverage_simplify), so a shared border is simplified once, and then
rounded to a tenth of a unit. Path data use relative commands (M, then l and m) with
numbers in tenths; exteriors and holes wind in opposite directions, so either fill rule
works. Islets smaller than a map's threshold that touch no other region are dropped; a
region always keeps its largest part.

The Portuguese maps share one layout: the mainland in ETRS89 / PT-TM06 (EPSG:3763) on
the right; the Azores (PTRA08 / UTM 26N, EPSG:5015) in a frame at the top left, with
their three groups of islands drawn closer together than they lie; Madeira (PTRA08 /
UTM 28N, EPSG:5016) in a frame below it; all three at the same scale. The Selvagens, part of Funchal, are left out: they lie 280 km south of
Madeira and would shrink its inset to a dot. The European map is in ETRS89 / LAEA
(EPSG:3035), cropped to Iceland, the Iberian Peninsula, Cyprus and Finland; Russia and
Türkiye are cut at the frame. Territories outside that frame (the Azores, Madeira, the
Canaries, France's overseas regions) and Spain's cities and islets in Africa are left
out, as are Monaco and Gibraltar, under half a square unit each, while the Vatican is
merged into Italy so that Rome has no hole.

The script raises on a failed download, a missing file, a code list that differs from
the one expected, a municipality code that INE's list (through GISCO's LAU 2024) does not
hold, a broken coverage or a file over its size budget, and writes nothing unless every
map passes. scripts/maps/check_maps.py validates the written files again and draws each
to a PNG for a visual check.
"""

import http.client
import json
import re
import shutil
import sqlite3
import sys
import urllib.request
import zipfile
from functools import lru_cache
from itertools import combinations
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.affinity import translate
from shapely.geometry import MultiPolygon, Polygon, box, shape
from shapely.ops import polylabel

CACHE = Path.home() / ".local" / "share" / "mare" / "maps-cache"
SRC = CACHE / "src"
REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "site" / "src" / "data" / "maps"

GISCO = "https://gisco-services.ec.europa.eu/distribution/v2"
CAOP = "https://geo2.dgterritorio.gov.pt/caop"

LONG_SIDE = 1000.0  # viewBox units on the longer side
BUDGET = {  # bytes
    "pt-nuts2-2021": 120_000,
    "pt-nuts3-2021": 120_000,
    "pt-nuts2-2024": 120_000,
    "pt-nuts3-2024": 120_000,
    "pt-municipios": 300_000,
    "europe": 120_000,
}

GISCO_SOURCE = {
    "pt": "Eurostat, GISCO: NUTS {year}. © EuroGeographics para as fronteiras administrativas",
    "en": "Eurostat, GISCO: NUTS {year}. © EuroGeographics for the administrative boundaries",
}
CAOP_SOURCE = {
    "pt": "Direção-Geral do Território: Carta Administrativa Oficial de Portugal (CAOP 2025), CC BY 4.0",
    "en": "Direção-Geral do Território: Official Administrative Map of Portugal (CAOP 2025), CC BY 4.0",
}
EUROPE_SOURCE = {
    "pt": "Eurostat, GISCO: países 2024 e NUTS 2024. © EuroGeographics para as fronteiras "
    "administrativas; © UN-FAO; © Turkstat; Turquia: © contribuidores do OpenStreetMap",
    "en": "Eurostat, GISCO: countries 2024 and NUTS 2024. © EuroGeographics for the "
    "administrative boundaries; © UN-FAO; © Turkstat; Türkiye: © OpenStreetMap contributors",
}

# ------------------------------------------------------------------ expected regions
# Read off the GISCO files (NUTS_RG_01M_<year>_4326_LEVL_<level>.geojson, CNTR_CODE PT).
NUTS_CODES = {
    (2021, 2): "PT11 PT15 PT16 PT17 PT18 PT20 PT30",
    (2021, 3): "PT111 PT112 PT119 PT11A PT11B PT11C PT11D PT11E PT150 PT16B PT16D PT16E "
    "PT16F PT16G PT16H PT16I PT16J PT170 PT181 PT184 PT185 PT186 PT187 PT200 PT300",
    (2024, 2): "PT11 PT15 PT19 PT1A PT1B PT1C PT1D PT20 PT30",
    (2024, 3): "PT111 PT112 PT119 PT11A PT11B PT11C PT11D PT11E PT150 PT191 PT192 PT193 "
    "PT194 PT195 PT196 PT1A0 PT1B0 PT1C1 PT1C2 PT1C3 PT1C4 PT1D1 PT1D2 PT1D3 PT200 PT300",
}
NUTS_CODES = {k: v.split() for k, v in NUTS_CODES.items()}

# GISCO adds the country to a name shared across countries.
NUTS_NAME_PT = {"Centro (PT)": "Centro"}
# English names: the same proper names, with generic words translated and the English
# names of Lisboa, the Açores and the Tejo; every key must occur in some NUTS file.
NUTS_NAME_EN = {
    "Região Autónoma dos Açores": "Autonomous Region of the Azores",
    "Região Autónoma da Madeira": "Autonomous Region of Madeira",
    "Área Metropolitana de Lisboa": "Lisbon Metropolitan Area",
    "Área Metropolitana do Porto": "Porto Metropolitan Area",
    "Grande Lisboa": "Greater Lisbon",
    "Península de Setúbal": "Setúbal Peninsula",
    "Oeste e Vale do Tejo": "Oeste and Tagus Valley",
    "Região de Aveiro": "Aveiro Region",
    "Região de Coimbra": "Coimbra Region",
    "Região de Leiria": "Leiria Region",
    "Tâmega e Sousa": "Tâmega and Sousa",
    "Alto Tâmega e Barroso": "Alto Tâmega and Barroso",
    "Beiras e Serra da Estrela": "Beiras and Serra da Estrela",
}
MUNICIPIO_NAME_EN = {"Lisboa": "Lisbon"}

N_MUNICIPIOS = 308
# Codes whose names are known, to check that CAOP's dtmn is INE's DTMN (DICO).
KNOWN_MUNICIPIOS = {
    "0105": "Aveiro",
    "0303": "Braga",
    "0603": "Coimbra",
    "0705": "Évora",
    "0805": "Faro",
    "1106": "Lisboa",
    "1312": "Porto",
    "3103": "Funchal",
    "4203": "Ponta Delgada",
    "4901": "Corvo",
}

# The European map: code -> (Portuguese, English). Names follow site/src/lib/i18n.ts.
EUROPE = {
    "AD": ("Andorra", "Andorra"),
    "AL": ("Albânia", "Albania"),
    "AT": ("Áustria", "Austria"),
    "BA": ("Bósnia e Herzegovina", "Bosnia and Herzegovina"),
    "BE": ("Bélgica", "Belgium"),
    "BG": ("Bulgária", "Bulgaria"),
    "BY": ("Bielorrússia", "Belarus"),
    "CH": ("Suíça", "Switzerland"),
    "CY": ("Chipre", "Cyprus"),
    "CZ": ("Chéquia", "Czechia"),
    "DE": ("Alemanha", "Germany"),
    "DK": ("Dinamarca", "Denmark"),
    "EE": ("Estónia", "Estonia"),
    "EL": ("Grécia", "Greece"),
    "ES": ("Espanha", "Spain"),
    "FI": ("Finlândia", "Finland"),
    "FO": ("Ilhas Faroé", "Faroe Islands"),
    "FR": ("França", "France"),
    "GG": ("Guernsey", "Guernsey"),
    "HR": ("Croácia", "Croatia"),
    "HU": ("Hungria", "Hungary"),
    "IE": ("Irlanda", "Ireland"),
    "IM": ("Ilha de Man", "Isle of Man"),
    "IS": ("Islândia", "Iceland"),
    "IT": ("Itália", "Italy"),
    "JE": ("Jersey", "Jersey"),
    "LI": ("Liechtenstein", "Liechtenstein"),
    "LT": ("Lituânia", "Lithuania"),
    "LU": ("Luxemburgo", "Luxembourg"),
    "LV": ("Letónia", "Latvia"),
    "MD": ("Moldávia", "Moldova"),
    "ME": ("Montenegro", "Montenegro"),
    "MK": ("Macedónia do Norte", "North Macedonia"),
    "MT": ("Malta", "Malta"),
    "NL": ("Países Baixos", "Netherlands"),
    "NO": ("Noruega", "Norway"),
    "PL": ("Polónia", "Poland"),
    "PT": ("Portugal", "Portugal"),
    "RO": ("Roménia", "Romania"),
    "RS": ("Sérvia", "Serbia"),
    "RU": ("Rússia", "Russia"),
    "SE": ("Suécia", "Sweden"),
    "SI": ("Eslovénia", "Slovenia"),
    "SK": ("Eslováquia", "Slovakia"),
    "SM": ("São Marinho", "San Marino"),
    "TR": ("Turquia", "Türkiye"),
    "UA": ("Ucrânia", "Ukraine"),
    "UK": ("Reino Unido", "United Kingdom"),
    "XK": ("Kosovo", "Kosovo"),
}
# Taken from NUTS 2024 level 0, where Kosovo is apart from Serbia; GISCO's countries
# file draws the two as one. The two files share their vertices.
EUROPE_FROM_NUTS = ("RS", "XK")
EUROPE_MERGED = {"VA": "IT"}  # 0.03 square units; merged so that Italy has no hole
EUROPE_FRAME = (2_560_000, 1_360_000, 6_660_000, 5_460_000)  # EPSG:3035 metres

# ------------------------------------------------------------------ Portuguese layout
# Each group's box (metres in its projection) holds all its land: the frames, and so the
# viewBox, are the same in all five Portuguese maps whatever the source. The Azores'
# western group (Flores, Corvo) is moved 160 km east and 60 km south, and the eastern
# group (São Miguel, Santa Maria) 70 km west and 60 km north, towards the central group:
# at their true distances the inset is 544 by 316 km, and the islands, at the scale that
# leaves the mainland its size, too small to read. A shift (dx, dy) applies to the
# polygons whose representative point's x lies in [lo, hi) (EPSG:5015, metres).
PT_GROUPS = {
    "mainland": {"epsg": 3763, "box": (-121_000, -302_000, 164_000, 278_000), "scale": 1.0},
    "azores": {
        "epsg": 5015,
        "box": (289_000, 4_145_000, 611_000, 4_349_000),
        "scale": 1.0,
        "shift": [(-np.inf, 250_000, 160_000, -60_000), (550_000, np.inf, -70_000, 60_000)],
    },
    "madeira": {"epsg": 5016, "box": (284_000, 3_582_000, 385_000, 3_670_000), "scale": 1.0},
}
PT_INSET_NAMES = {
    "azores": {"pt": "Açores", "en": "Azores"},
    "madeira": {"pt": "Madeira", "en": "Madeira"},
}
# What an inset changes from the geography, for a caption; null where nothing does.
PT_INSET_NOTES = {
    "azores": {
        "pt": "Os grupos ocidental e oriental estão desenhados mais perto do grupo central.",
        "en": "The western and eastern groups are drawn closer to the central group.",
    },
}
MARGIN = 2.0  # around the drawing
PAD = 6.0  # between an inset's frame and its land
GAP = 14.0  # between the insets' column and the mainland, and between the two insets

# Simplification tolerance (viewBox units) and the islet threshold (square units).
SETTINGS = {
    "pt-nuts2-2021": {"tolerance": 0.5, "islet": 0.5},
    "pt-nuts3-2021": {"tolerance": 0.5, "islet": 0.5},
    "pt-nuts2-2024": {"tolerance": 0.5, "islet": 0.5},
    "pt-nuts3-2024": {"tolerance": 0.5, "islet": 0.5},
    "pt-municipios": {"tolerance": 0.5, "islet": 0.5},
    "europe": {"tolerance": 0.8, "islet": 1.5},
}


class MapError(Exception):
    pass


def fail(message):
    raise MapError(message)


# ------------------------------------------------------------------ sources


def fetch(url, dest):
    """Download url to dest unless it is there; a partial download never takes its name."""
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    print(f"downloading {url}", flush=True)
    try:
        with urllib.request.urlopen(url, timeout=600) as response, open(part, "wb") as out:
            if response.status != 200:
                fail(f"{url} answered HTTP {response.status}")
            expected = response.headers.get("Content-Length")
            shutil.copyfileobj(response, out)
    except MapError:
        part.unlink(missing_ok=True)
        raise
    except (OSError, http.client.HTTPException) as error:
        part.unlink(missing_ok=True)
        fail(f"download of {url} failed: {error}")
    if expected is not None and part.stat().st_size != int(expected):
        size = part.stat().st_size
        part.unlink()
        fail(f"download of {url} is truncated: {size} of {expected} bytes")
    part.replace(dest)
    return dest


def gisco(path):
    return fetch(f"{GISCO}/{path}", SRC / Path(path).name)


def caop(zip_name, member):
    """A CAOP GeoPackage, extracted from its archive into its own folder."""
    archive = fetch(f"{CAOP}/{zip_name}", SRC / zip_name)
    folder = SRC / "caop"
    target = folder / member
    if not target.exists():
        with zipfile.ZipFile(archive) as z:
            if member not in z.namelist():
                fail(f"{archive} holds no {member}; it holds {z.namelist()}")
            folder.mkdir(parents=True, exist_ok=True)
            z.extract(member, folder)
    return target


def features(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("type") != "FeatureCollection" or not data.get("features"):
        fail(f"{path} is not a GeoJSON feature collection")
    return data["features"]


def gpkg_rows(path, table, columns, srs):
    """(columns..., geometry) from a GeoPackage layer, checking the layer's projection."""
    if not path.exists():
        fail(f"{path} is missing")
    con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    try:
        found = con.execute(
            "select srs_id from gpkg_contents where table_name = ?", (table,)
        ).fetchone()
        if found is None:
            fail(f"{path.name} has no layer {table}")
        if found[0] != srs:
            fail(f"{path.name}:{table} is in EPSG:{found[0]}, not EPSG:{srs}")
        rows = con.execute(f"select {', '.join(columns)}, geom from {table}").fetchall()
    finally:
        con.close()
    return [(*row[:-1], gpkg_geometry(row[-1], path, table)) for row in rows]


def gpkg_geometry(blob, path, table):
    """The geometry in a GeoPackage blob: a 'GP' header, an optional envelope, then WKB."""
    if blob is None or blob[:2] != b"GP":
        fail(f"{path.name}:{table} has a geometry that is not a GeoPackage blob")
    flags = blob[3]
    envelope = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get((flags >> 1) & 7)
    if envelope is None:
        fail(f"{path.name}:{table} has a geometry with an unknown envelope code")
    geometry = shapely.from_wkb(bytes(blob[8 + envelope :]))
    if geometry.is_empty or not geometry.is_valid:
        fail(f"{path.name}:{table} has an empty or invalid geometry")
    return geometry


# ------------------------------------------------------------------ geometry helpers


@lru_cache
def transformer(src, dst):
    return Transformer.from_crs(src, dst, always_xy=True)


def reproject(geometry, src, dst):
    if src == dst:
        return geometry
    t = transformer(src, dst)

    def f(xy):
        x, y = t.transform(xy[:, 0], xy[:, 1], errcheck=True)
        return np.column_stack((x, y))

    return shapely.transform(geometry, f)


def lonlat(point, src):
    return transformer(src, 4326).transform(point.x, point.y, errcheck=True)


def parts(geometry):
    if isinstance(geometry, Polygon):
        return [geometry]
    if isinstance(geometry, MultiPolygon):
        return list(geometry.geoms)
    if geometry.geom_type == "GeometryCollection":
        out = []
        for g in geometry.geoms:
            if isinstance(g, (Polygon, MultiPolygon)):
                out.extend(parts(g))
            elif g.area > 0:
                fail(f"unexpected {g.geom_type} with area in a region")
        return out
    fail(f"a region is a {geometry.geom_type}, not a polygon")


def join(polygons):
    polygons = [p for p in polygons if not p.is_empty]
    if not polygons:
        fail("a region has no polygon left")
    return polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)


def affine(geometry, ox, oy, xmin, ymax, factor):
    """Into viewBox units: origin at (ox, oy) for (xmin, ymax), y pointing down."""

    def f(xy):
        return np.column_stack((ox + (xy[:, 0] - xmin) * factor, oy + (ymax - xy[:, 1]) * factor))

    return shapely.transform(geometry, f)


class Region:
    def __init__(self, code, name, geometry, inset=None):
        self.code, self.name, self.geometry, self.inset = code, name, geometry, inset


# ------------------------------------------------------------------ Portuguese maps


def pt_layout():
    """The mainland's scale (units per metre), the viewBox and each group's placement."""
    size = {}
    for gid, g in PT_GROUPS.items():
        xmin, ymin, xmax, ymax = g["box"]
        size[gid] = ((xmax - xmin) * g["scale"], (ymax - ymin) * g["scale"])

    def extent(s):
        az, ma, ml = size["azores"], size["madeira"], size["mainland"]
        left = max(az[0] * s, ma[0] * s) + 2 * PAD
        column = (az[1] * s + 2 * PAD) + GAP + (ma[1] * s + 2 * PAD)
        return 2 * MARGIN + left + GAP + ml[0] * s, 2 * MARGIN + max(column, ml[1] * s), left

    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if max(extent(mid)[:2]) > LONG_SIDE:
            hi = mid
        else:
            lo = mid
    s = lo
    width, height, left = extent(s)
    az, ma, ml = size["azores"], size["madeira"], size["mainland"]
    frame_az = (MARGIN, MARGIN, az[0] * s + 2 * PAD, az[1] * s + 2 * PAD)
    # Madeira sits below the Azores, against the column's right edge (towards the mainland).
    frame_ma = (
        MARGIN + left - (ma[0] * s + 2 * PAD),
        MARGIN + frame_az[3] + GAP,
        ma[0] * s + 2 * PAD,
        ma[1] * s + 2 * PAD,
    )
    place = {
        "mainland": (MARGIN + left + GAP, MARGIN + (height - 2 * MARGIN - ml[1] * s) / 2),
        "azores": (frame_az[0] + PAD, frame_az[1] + PAD),
        "madeira": (frame_ma[0] + PAD, frame_ma[1] + PAD),
    }
    frames = {"azores": frame_az, "madeira": frame_ma}
    return s, (width, height), place, frames


def pt_group(lon, lat):
    """Which part of Portugal a polygon lies in; None for the Selvagens, which are left out."""
    if -31.5 < lon < -24.5 and 36.5 < lat < 40.0:
        return "azores"
    if -17.5 < lon < -16.0 and 32.3 < lat < 33.2:
        return "madeira"
    if -16.2 < lon < -15.7 and 29.9 < lat < 30.3:
        return None
    if -10.0 < lon < -6.0 and 36.8 < lat < 42.3:
        return "mainland"
    fail(f"a Portuguese polygon at {lon:.3f}, {lat:.3f} lies in no known part of the country")


def pt_place(code, geometry, src, layout):
    """A Portuguese region into viewBox units: (inset id or None, geometry)."""
    s, _, place, _ = layout
    groups = {}
    for part in parts(geometry):
        gid = pt_group(*lonlat(part.representative_point(), src))
        if gid is not None:
            groups.setdefault(gid, []).append(part)
    if len(groups) != 1:
        fail(f"{code} lies in {sorted(groups) or 'no part'} of the country, not in one")
    ((gid, polys),) = groups.items()
    g = PT_GROUPS[gid]
    projected = reproject(join(polys), src, g["epsg"])
    if "shift" in g:
        moved = []
        for part in parts(projected):
            x = part.representative_point().x
            dx, dy = next(((dx, dy) for lo, hi, dx, dy in g["shift"] if lo <= x < hi), (0, 0))
            moved.append(translate(part, xoff=dx, yoff=dy))
        projected = join(moved)
    xmin, _, _, ymax = g["box"]
    if not box(*g["box"]).contains(projected):
        fail(f"{code} reaches outside the {gid} box {g['box']}: {projected.bounds}")
    ox, oy = place[gid]
    placed = affine(projected, ox, oy, xmin, ymax, s * g["scale"])
    return (None if gid == "mainland" else gid), placed


def pt_insets(layout):
    _, _, _, frames = layout
    return [
        {
            "id": gid,
            "name": PT_INSET_NAMES[gid],
            "frame": [num(v) for v in frames[gid]],
            "projection": f"EPSG:{PT_GROUPS[gid]['epsg']}",
            "scale": PT_GROUPS[gid]["scale"],
            "note": PT_INSET_NOTES.get(gid),
        }
        for gid in ("azores", "madeira")
    ]


def nuts_map(year, level, layout):
    path = gisco(f"nuts/geojson/NUTS_RG_01M_{year}_4326_LEVL_{level}.geojson")
    feats = [f for f in features(path) if f["properties"]["CNTR_CODE"] == "PT"]
    codes = sorted(f["properties"]["NUTS_ID"] for f in feats)
    expected = sorted(NUTS_CODES[(year, level)])
    if codes != expected:
        fail(
            f"{path.name}: Portugal's regions differ from those expected: "
            f"missing {sorted(set(expected) - set(codes))}, new {sorted(set(codes) - set(expected))}"
        )
    regions = []
    for f in feats:
        p = f["properties"]
        if p["LEVL_CODE"] != level:
            fail(f"{path.name}: {p['NUTS_ID']} is at level {p['LEVL_CODE']}")
        pt = NUTS_NAME_PT.get(p["NUTS_NAME"], p["NUTS_NAME"]).strip()
        if not pt:
            fail(f"{path.name}: {p['NUTS_ID']} has no name")
        geometry = shape(f["geometry"])
        if not geometry.is_valid:
            fail(f"{path.name}: {p['NUTS_ID']} has an invalid geometry")
        inset, placed = pt_place(p["NUTS_ID"], geometry, 4326, layout)
        name = {"pt": pt, "en": NUTS_NAME_EN.get(pt, pt)}
        regions.append(Region(p["NUTS_ID"], name, placed, inset))
    return {
        "id": f"pt-nuts{level}-{year}",
        "version": year,
        "projection": "EPSG:3763",
        "source": {k: v.format(year=year) for k, v in GISCO_SOURCE.items()},
        "insets": pt_insets(layout),
    }, regions


CAOP_LAYERS = [  # archive, GeoPackage, layer, projection
    ("CAOP_Continente_2025-gpkg.zip", "Continente_CAOP2025.gpkg", "cont_municipios", 3763),
    ("CAOP_RAA_2025-gpkg.zip", "ArqAcores_GOcidental_CAOP2025.gpkg", "raa_oci_municipios", 5014),
    (
        "CAOP_RAA_2025-gpkg.zip",
        "ArqAcores_GCentral_GOriental_CAOP2025.gpkg",
        "raa_cen_ori_municipios",
        5015,
    ),
    ("CAOP_RAM_2025-gpkg.zip", "ArqMadeira_CAOP2025.gpkg", "ram_municipios", 5016),
]


def municipios_map(layout, nuts3_2024):
    rows = []
    for archive, member, table, srs in CAOP_LAYERS:
        for dtmn, name, nuts3, geometry in gpkg_rows(
            caop(archive, member), table, ("dtmn", "municipio", "nuts3_cod"), srs
        ):
            rows.append((dtmn, name, nuts3, geometry, srs))
    codes = [r[0] for r in rows]
    if len(codes) != N_MUNICIPIOS or len(set(codes)) != N_MUNICIPIOS:
        fail(
            f"CAOP has {len(codes)} municipality rows, {len(set(codes))} codes, not {N_MUNICIPIOS}"
        )
    bad = [c for c in codes if not re.fullmatch(r"\d{4}", c or "")]
    if bad:
        fail(f"CAOP has municipality codes that are not four digits: {bad}")
    # INE's codes, independently: GISCO's LAU for Portugal are the parishes, whose
    # six-digit codes (DTMNFR) begin with their municipality's DTMN.
    lau = gisco("lau/csv/LAU_RG_01M_2024_4326.csv")
    with open(lau, encoding="utf-8") as f:
        header = f.readline().strip().split(",")
        at = header.index("GISCO_ID")
        parishes = [line.split(",")[at] for line in f if line.startswith("PT_")]
    if not parishes:
        fail(f"{lau.name} has no Portuguese LAU")
    ine = {p[3:7] for p in parishes}
    if ine != set(codes):
        fail(
            f"CAOP's municipality codes differ from INE's (LAU 2024): only in CAOP "
            f"{sorted(set(codes) - ine)}, only in INE's {sorted(ine - set(codes))}"
        )
    names = {r[0]: r[1] for r in rows}
    for code, name in KNOWN_MUNICIPIOS.items():
        if names.get(code) != name:
            fail(f"CAOP names {code} {names.get(code)!r}, not {name!r}")
    stray = sorted({f"PT{r[2]}" for r in rows} - set(nuts3_2024))
    if stray:
        fail(f"CAOP places municipalities in NUTS 3 regions that NUTS 2024 lacks: {stray}")
    regions = []
    for dtmn, name, _, geometry, srs in rows:
        if not (name or "").strip():
            fail(f"CAOP has no name for {dtmn}")
        inset, placed = pt_place(dtmn, geometry, srs, layout)
        regions.append(
            Region(dtmn, {"pt": name, "en": MUNICIPIO_NAME_EN.get(name, name)}, placed, inset)
        )
    return {
        "id": "pt-municipios",
        "version": 2025,
        "projection": "EPSG:3763",
        "source": CAOP_SOURCE,
        "insets": pt_insets(layout),
    }, regions


# ------------------------------------------------------------------ Europe


def europe_map():
    cntr = {
        f["properties"]["CNTR_ID"]: f
        for f in features(gisco("countries/geojson/CNTR_RG_03M_2024_4326.geojson"))
    }
    nuts0 = {
        f["properties"]["NUTS_ID"]: f
        for f in features(gisco("nuts/geojson/NUTS_RG_03M_2024_4326_LEVL_0.geojson"))
    }
    geoms = {}
    for code in EUROPE:
        table = nuts0 if code in EUROPE_FROM_NUTS else cntr
        if code not in table:
            fail(f"GISCO has no {code}")
        geoms[code] = shape(table[code]["geometry"])
    for small, into in EUROPE_MERGED.items():
        if small not in cntr:
            fail(f"GISCO has no {small}")
        geoms[into] = shapely.coverage_union(geoms[into], shape(cntr[small]["geometry"]))
    for code, g in geoms.items():
        if not g.is_valid:
            fail(f"{code}'s geometry is invalid: {shapely.is_valid_reason(g)}")
    # Russia reaches the Pacific: keep its part west of 100°E, which the frame cuts
    # again, before projecting (the frame's corner reaches about 75°E in the Arctic);
    # none of its European borders is near the cut. The cut is densified so that it
    # stays a curve once projected.
    geoms["RU"] = geoms["RU"].intersection(shapely.segmentize(box(-30, 30, 100, 85), 0.1))

    xmin, ymin, xmax, ymax = EUROPE_FRAME
    s = LONG_SIDE / max(xmax - xmin, ymax - ymin)
    frame = box(0, 0, (xmax - xmin) * s, (ymax - ymin) * s)
    regions = []
    for code, g in geoms.items():
        keep = []
        for part in parts(g):
            lon, lat = part.representative_point().coords[0]
            if code == "ES" and lat < 35.95 and lon > -6.0:
                continue  # Ceuta, Melilla and Spain's islets off Morocco
            placed = affine(reproject(part, 4326, 3035), 0, 0, xmin, ymax, s)
            if placed.intersects(frame):
                keep.append(placed)
        if not keep:
            fail(f"{code} lies outside the frame")
        pt, en = EUROPE[code]
        regions.append(Region(code, {"pt": pt, "en": en}, join(keep)))
    meta = {
        "id": "europe",
        "version": 2024,
        "projection": "EPSG:3035",
        "source": EUROPE_SOURCE,
        "insets": [],
        "viewBox": [0, 0, num(frame.bounds[2]), num(frame.bounds[3])],
    }
    return meta, regions, frame


# ------------------------------------------------------------------ simplify, round, encode


def drop_islets(regions, threshold):
    """Drop parts under threshold (square units) that touch no other region."""
    tree = shapely.STRtree([r.geometry for r in regions])
    dropped = 0
    for i, r in enumerate(regions):
        ps = parts(r.geometry)
        if len(ps) == 1:
            continue
        largest = max(ps, key=lambda p: p.area)
        keep = []
        for p in ps:
            touches = any(j != i for j in tree.query(p, predicate="intersects"))
            if p is largest or p.area >= threshold or touches:
                keep.append(p)
            else:
                dropped += 1
        r.geometry = join(keep)
    return dropped


def check_coverage(regions, stage, map_id):
    geoms = [r.geometry for r in regions]
    invalid = [r.code for r in regions if not r.geometry.is_valid]
    if invalid:
        fail(f"{map_id}: invalid regions after {stage}: {invalid}")
    if not shapely.coverage_is_valid(geoms):
        edges = shapely.coverage_invalid_edges(geoms)
        bad = [r.code for r, e in zip(regions, edges) if not e.is_empty]
        fail(f"{map_id}: the regions stop forming a coverage after {stage}: {bad}")


def snap_ring(coords):
    """A ring on the tenth-of-a-unit grid as integer tenths, without repeated points;
    None if fewer than three points or no area remain."""
    a = np.rint(np.asarray(coords)[:, :2] * 10).astype(np.int64)
    keep = np.ones(len(a), dtype=bool)
    keep[1:] = np.any(a[1:] != a[:-1], axis=1)
    a = a[keep]
    if len(a) > 1 and np.array_equal(a[0], a[-1]):
        a = a[:-1]
    if len(a) < 3:
        return None
    x, y = a[:, 0], a[:, 1]
    if np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)) == 0:
        return None
    return a


def snap(geometry):
    polys = []
    for p in parts(geometry):
        shell = snap_ring(p.exterior.coords)
        if shell is None:
            continue
        holes = [h for h in (snap_ring(r.coords) for r in p.interiors) if h is not None]
        polys.append(Polygon(shell / 10, [h / 10 for h in holes]))
    return join(polys)


def add_vertices_on_edges(regions):
    """Rounding can leave a region's vertex on a neighbour's edge where the neighbour has
    no vertex, which breaks the coverage: insert the vertex into that edge (both lie on
    the grid, so the result does too). Returns how many regions changed."""
    geoms = [r.geometry for r in regions]
    edges = shapely.coverage_invalid_edges(geoms)
    bad = [i for i, e in enumerate(edges) if not e.is_empty]
    if not bad:
        return 0
    tree = shapely.STRtree(geoms)
    for i in bad:
        for j in tree.query(geoms[i], predicate="intersects"):
            if j != i:
                regions[i].geometry = shapely.snap(regions[i].geometry, geoms[j], 1e-6)
    return len(bad)


def num(value):
    v = round(float(value), 1)
    return int(v) if v == int(v) else v


def tenths(n):
    q, r = divmod(abs(int(n)), 10)
    text = str(q) if r == 0 else (f"{q}.{r}" if q else f".{r}")
    return f"-{text}" if n < 0 else text


def numbers(values):
    """Numbers separated by a space, or by nothing before a minus sign."""
    out = ""
    for v in values:
        t = tenths(v)
        if out and not t.startswith("-"):
            out += " "
        out += t
    return out


def encode(geometry):
    """SVG path data: M for the first ring, m (from the previous ring's start) for the
    others, l for the points, z to close; numbers in tenths of a unit."""
    out = []
    start = None
    for p in parts(geometry):
        for ring in (p.exterior, *p.interiors):
            a = np.rint(np.asarray(ring.coords)[:-1, :2] * 10).astype(np.int64)
            if start is None:
                out.append(numbers_after("M", a[0]))
            else:
                out.append(numbers_after("m", a[0] - start))
            start = a[0]
            out.append(numbers_after("l", np.diff(a, axis=0).ravel()))
            out.append("z")
    return "".join(out)


def numbers_after(command, values):
    return command + numbers(np.asarray(values).ravel())


TOKEN = re.compile(r"[MmlLzZ]|-?(?:\d+(?:\.\d)?|\.\d)")


def decode(d):
    """The rings of a path from encode, as lists of (x, y) in units."""
    rings, ring, command, current, start, pending = [], None, None, (0, 0), (0, 0), []
    pos = 0
    for m in TOKEN.finditer(d):
        if d[pos : m.start()].strip():
            fail(f"unparsable path data near {d[pos : m.start() + 10]!r}")
        pos = m.end()
        t = m.group()
        if t in "MmlLzZ":
            if pending:
                fail("an odd number of coordinates in path data")
            command = t
            if t in "zZ":
                if ring is None or len(ring) < 3:
                    fail("a ring with fewer than three points in path data")
                rings.append(ring)
                ring, current = None, start
            continue
        pending.append(round(float(t) * 10))
        if len(pending) < 2:
            continue
        dx, dy = pending
        pending = []
        if command in "ML":
            current = (dx, dy)
        elif command in "ml":
            current = (current[0] + dx, current[1] + dy)
        else:
            fail(f"unexpected command {command!r} in path data")
        if command in "Mm":
            if ring is not None:
                fail("a ring left open in path data")
            # Pairs after a moveto are linetos, absolute after M, relative after m.
            ring, start, command = [current], current, ("L" if command == "M" else "l")
        else:
            if ring is None:
                fail("a lineto outside a ring in path data")
            ring.append(current)
    if d[pos:].strip() or ring is not None or pending:
        fail("path data end in an open ring or stray characters")
    return [[(x / 10, y / 10) for x, y in r] for r in rings]


def signed_area(ring):
    a = np.asarray(ring)
    x, y = a[:, 0], a[:, 1]
    return (np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2


def rings_to_geometry(rings):
    """Rings back into polygons: a ring winding like an exterior opens a polygon, a ring
    winding the other way is a hole of the polygon before it."""
    polys, shell, holes = [], None, []
    for r in rings:
        if signed_area(r) > 0:
            if shell is not None:
                polys.append(Polygon(shell, holes))
            shell, holes = r, []
        else:
            if shell is None:
                fail("path data open with a hole")
            holes.append(r)
    if shell is not None:
        polys.append(Polygon(shell, holes))
    return join(polys)


def label_point(code, geometry):
    """The pole of inaccessibility of the region's largest part, rounded."""
    largest = max(parts(geometry), key=lambda p: p.area)
    point = polylabel(largest, tolerance=0.1)
    x, y = num(point.x), num(point.y)
    if not geometry.contains(shapely.Point(x, y)):
        fail(f"{code}'s label point, once rounded, falls outside it")
    return [x, y]


def finish(meta, regions, tolerance, islet, clip=None):
    """Simplify, clip, round and encode the regions into the map's JSON object."""
    map_id = meta["id"]
    check_coverage(regions, "projection", map_id)
    dropped = drop_islets(regions, islet)
    check_coverage(regions, "dropping islets", map_id)
    simplified = shapely.coverage_simplify(
        [r.geometry for r in regions], tolerance, simplify_boundary=True
    )
    for r, g in zip(regions, simplified):
        r.geometry = g
    check_coverage(regions, "simplification", map_id)
    if clip is not None:
        for r in regions:
            if not clip.contains(r.geometry):
                r.geometry = join(parts(r.geometry.intersection(clip)))
        check_coverage(regions, "clipping to the frame", map_id)
    for r in regions:
        r.geometry = snap(r.geometry)
    repaired = add_vertices_on_edges(regions)
    for r in regions:
        r.geometry = shapely.orient_polygons(r.geometry, exterior_cw=False)
    check_coverage(regions, "rounding", map_id)
    out = []
    for r in sorted(regions, key=lambda r: r.code):
        out.append(
            {
                "code": r.code,
                "name": r.name,
                "d": encode(r.geometry),
                "centroid": label_point(r.code, r.geometry),
                "inset": r.inset,
            }
        )
    m = {
        "id": map_id,
        "version": meta["version"],
        "viewBox": meta["viewBox"],
        "projection": meta["projection"],
        "source": meta["source"],
        "insets": meta["insets"],
        "regions": out,
    }
    print(
        f"{map_id}: {len(out)} regions, {dropped} islets dropped, "
        f"{repaired} regions given a neighbour's vertex after rounding",
        flush=True,
    )
    return m


# ------------------------------------------------------------------ validation


def expected_codes(map_id):
    if map_id == "europe":
        return sorted(EUROPE)
    if map_id == "pt-municipios":
        return None
    m = re.fullmatch(r"pt-nuts([23])-(\d{4})", map_id)
    if m is None:
        fail(f"unknown map id {map_id}")
    return sorted(NUTS_CODES[(int(m.group(2)), int(m.group(1)))])


def validate_map(m):
    """Check a map object as written: decode every path and test the whole map. Returns
    {code: geometry}."""
    map_id = m.get("id")
    keys = ["id", "version", "viewBox", "projection", "source", "insets", "regions"]
    if list(m) != keys:
        fail(f"{map_id}: keys {list(m)}, not {keys}")
    x0, y0, w, h = m["viewBox"]
    if (x0, y0) != (0, 0) or not (0.95 * LONG_SIDE <= max(w, h) <= LONG_SIDE):
        fail(f"{map_id}: viewBox {m['viewBox']}")
    for lang in ("pt", "en"):
        if not m["source"].get(lang, "").strip():
            fail(f"{map_id}: no {lang} source")
    view = box(0, 0, w, h)
    frames = {}
    for inset in m["insets"]:
        fx, fy, fw, fh = inset["frame"]
        frames[inset["id"]] = box(fx, fy, fx + fw, fy + fh)
        if not view.contains(frames[inset["id"]]):
            fail(f"{map_id}: inset {inset['id']} leaves the viewBox")
        if not (inset["name"]["pt"] and inset["name"]["en"]):
            fail(f"{map_id}: inset {inset['id']} has no name")
    for (a, fa), (b, fb) in combinations(frames.items(), 2):
        if fa.intersects(fb):
            fail(f"{map_id}: insets {a} and {b} overlap")
    codes = [r["code"] for r in m["regions"]]
    if codes != sorted(set(codes)):
        fail(f"{map_id}: region codes repeat or are not sorted")
    expected = expected_codes(map_id)
    if expected is None:
        if len(codes) != N_MUNICIPIOS or not all(re.fullmatch(r"\d{4}", c) for c in codes):
            fail(f"{map_id}: {len(codes)} regions, not {N_MUNICIPIOS} four-digit codes")
    elif codes != expected:
        fail(
            f"{map_id}: regions differ: missing {sorted(set(expected) - set(codes))}, "
            f"extra {sorted(set(codes) - set(expected))}"
        )
    geoms = {}
    for r in m["regions"]:
        code = r["code"]
        if not (r["name"]["pt"].strip() and r["name"]["en"].strip()):
            fail(f"{map_id}: {code} has no name")
        g = rings_to_geometry(decode(r["d"]))
        if not g.is_valid:
            fail(f"{map_id}: {code} decodes to an invalid shape: {shapely.is_valid_reason(g)}")
        if not view.contains(g):
            fail(f"{map_id}: {code} leaves the viewBox")
        if not g.contains(shapely.Point(r["centroid"])):
            fail(f"{map_id}: {code}'s label point lies outside it")
        if r["inset"] is None:
            for fid, f in frames.items():
                if g.intersects(f):
                    fail(f"{map_id}: {code} enters the {fid} inset")
        else:
            if r["inset"] not in frames:
                fail(f"{map_id}: {code} names an unknown inset {r['inset']}")
            if not frames[r["inset"]].contains(g):
                fail(f"{map_id}: {code} leaves its inset's frame")
        geoms[code] = g
    if not shapely.coverage_is_valid(list(geoms.values())):
        fail(f"{map_id}: the decoded regions do not form a coverage")
    return geoms


def dumps(m):
    """One region per line, so a change shows as a change to its lines."""

    def j(v):
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"))

    head = [f"{j(k)}:{j(v)}" for k, v in m.items() if k != "regions"]
    regions = ",\n".join(j(r) for r in m["regions"])
    return "{" + ",\n".join(head) + ',\n"regions":[\n' + regions + "\n]}\n"


# ------------------------------------------------------------------ main


def build():
    layout = pt_layout()
    _, (width, height), _, _ = layout
    pt_view = [0, 0, num(width), num(height)]
    maps = []
    for year in (2021, 2024):
        for level in (2, 3):
            meta, regions = nuts_map(year, level, layout)
            meta["viewBox"] = pt_view
            maps.append(finish(meta, regions, **SETTINGS[meta["id"]]))
    meta, regions = municipios_map(layout, NUTS_CODES[(2024, 3)])
    meta["viewBox"] = pt_view
    maps.append(finish(meta, regions, **SETTINGS["pt-municipios"]))
    meta, regions, frame = europe_map()
    maps.append(finish(meta, regions, **SETTINGS["europe"], clip=frame))
    named = {r["name"]["pt"] for m in maps if m["id"].startswith("pt-nuts") for r in m["regions"]}
    unused = sorted(set(NUTS_NAME_EN) - named)
    if unused:
        fail(f"English names for NUTS regions that no map has: {unused}")
    texts = {}
    for m in maps:
        text = dumps(m)
        validate_map(json.loads(text))
        size = len(text.encode("utf-8"))
        if size > BUDGET[m["id"]]:
            fail(f"{m['id']} is {size:,} bytes, over its budget of {BUDGET[m['id']]:,}")
        texts[m["id"]] = text
    return texts


def main():
    try:
        texts = build()
    except MapError as error:
        sys.exit(f"make_maps: {error}")
    OUT.mkdir(parents=True, exist_ok=True)
    for map_id, text in texts.items():
        path = OUT / f"{map_id}.json"
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"wrote {path.relative_to(REPO)}: {len(text.encode('utf-8')):,} bytes")


if __name__ == "__main__":
    main()
