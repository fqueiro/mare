"""Write the Eurobarometer's figures on corruption into the data branch.

    uv run --with python-calamine python scripts/eurobarometer.py --data ~/.local/share/mare/data

The European Commission's Special Eurobarometer on corruption has asked the same
two questions in 2013, 2017, 2019 and every year since 2022 (the waves of 2007 to
2011 asked others). Each wave's tables are on the EU's open-data portal: volume A
by country, volume AA by group of countries, the euro area among them. This reads,
in every wave of WAVES, the two questions, found by their English text, since
their numbers change from wave to wave:

    widespread  "How widespread do you think the problem of corruption is in (OUR
                COUNTRY)?": the share answering very or fairly widespread
    witnessed   "In the last 12 months have you experienced or witnessed any case
                of corruption?": the share answering yes

and writes reference/corruption.toml, which the "reference" source reads
(mare/sources/reference.py): one table per question, each country's percentage by
the year of the fieldwork, in whole numbers as published, and the euro area (the
tables' "Euro zone", in its membership of the time) under "EA". The tables print
"-" for a share that rounds to 0%, which is written as 0. python-calamine reads
the older waves' .xls files.

Each June or July, when the new wave is out, add its dataset to WAVES, run this,
then commit and push the data branch.
"""

import argparse
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

from python_calamine import CalamineWorkbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mare import geo

# Year of fieldwork: the dataset's id on data.europa.eu.
WAVES = {
    2013: "s1076_79_1_397",
    2017: "s2176_88_2_470_eng",
    2019: "s2247_92_4_502_eng",
    2022: "s2658_97_2_sp523_eng",
    2023: "s2968_99_2_sp534_eng",
    2024: "s3217_101_1_sp548_eng",
    2025: "s3361_103_1_sp561_eng",
    2026: "s3693_105_1_sp573_eng",
}
API = "https://data.europa.eu/api/hub/search/datasets/"
PAGE = "https://data.europa.eu/data/datasets/{}?locale=en"
QUESTIONS = {
    "widespread": (r"How widespread do you think the problem of corruption is", "Total 'Widespread'"),
    "witnessed": (r"In the last 12 months,? have you experienced or witnessed any case of corruption", "Total 'Yes'"),
}
# Volume A and volume AA among a dataset's files, named in many ways over the years:
# "OP_VolumeAEB791...zip", "ebs_470_Volume_A_xls.zip", "ebs534_vol_A.xlsx", "..._SP561_volume A.xlsx".
VOLUME = {"A": re.compile(r"[Vv]ol(?:ume)?[ _]?A(?=EB|[._ ])"), "AA": re.compile(r"[Vv]ol(?:ume)?[ _]?AA(?=EB|[._ ])")}
UA = {"User-Agent": "Mozilla/5.0 (compatible; mare-dashboard)"}


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
        return r.read()


def volumes(dataset: str) -> dict[str, CalamineWorkbook]:
    """Volumes A and AA of a wave, each from its workbook or the one workbook in its zip."""
    dists = json.loads(get(API + dataset))["result"]["distributions"]
    out = {}
    for vol, pattern in VOLUME.items():
        found = []
        for d in dists:
            title = d.get("title", {})
            title = title.get("en", "") if isinstance(title, dict) else str(title)
            if pattern.search(title):
                found.append(d["access_url"][0])
        if len(found) != 1:
            raise SystemExit(f"{dataset}: {len(found)} files look like volume {vol}")
        raw = get(found[0])
        # An .xlsx is itself a zip; an archive around a workbook has no xl/workbook.xml.
        if raw[:2] == b"PK":
            z = zipfile.ZipFile(io.BytesIO(raw))
            if "xl/workbook.xml" not in z.namelist():
                books = [n for n in z.namelist() if n.lower().endswith((".xls", ".xlsx"))]
                if len(books) != 1:
                    raise SystemExit(f"{dataset}: expected one workbook in volume {vol}'s zip, found {books}")
                raw = z.read(books[0])
        out[vol] = CalamineWorkbook.from_filelike(io.BytesIO(raw))
    return out


def sheet(wb: CalamineWorkbook, question: str) -> list[list]:
    found = []
    for name in wb.sheet_names:
        rows = wb.get_sheet_by_name(name).to_python(skip_empty_area=False)
        head = " ".join(str(c) for r in rows[:8] for c in r if str(c).strip())
        if re.search(question, re.sub(r"\s+", " ", head)):
            found.append((name, rows))
    if len(found) != 1:
        raise SystemExit(f"{len(found)} sheets ask {question!r}: {[f[0] for f in found]}")
    return found[0][1]


def row(rows: list[list], label: str, columns: dict[str, str]) -> dict[str, int]:
    """{code: whole percentage} from the row with that label, for the columns whose
    heading's last word is a code in `columns` (heading -> code)."""
    def code(cell) -> str | None:
        words = str(cell).split()
        return columns.get(words[-1]) if words else None

    # The heading row names the countries ("BE", "DE", "PT") or the groups ("EURO ZONE").
    need = min(3, len(columns))
    hi = next((i for i, r in enumerate(rows) if sum(code(c) is not None for c in r) >= need), None)
    if hi is None:
        raise SystemExit(f"no heading row with {sorted(columns)}")
    head = {j: code(c) for j, c in enumerate(rows[hi]) if code(c)}
    hits = [r for r in rows[hi + 1 :] if len(r) > 1 and str(r[1]).strip() == label]
    if len(hits) != 1:
        raise SystemExit(f"{len(hits)} rows labelled {label!r}")
    out = {}
    for j, code in head.items():
        v = hits[0][j]
        if v == "-":  # a share that rounds to 0%
            out[code] = 0
        elif isinstance(v, (int, float)):
            out[code] = round(100 * v)
        else:
            raise SystemExit(f"{label}: {code} reads {v!r}")
    return out


def read_wave(dataset: str) -> dict[str, dict[str, int]]:
    vol = volumes(dataset)
    countries = {g: g for g in geo.EU27}
    out = {}
    for key, (question, label) in QUESTIONS.items():
        values = row(sheet(vol["A"], question), label, countries)
        if "PT" not in values:
            raise SystemExit(f"{dataset} {key}: no value for Portugal")
        values["EA"] = row(sheet(vol["AA"], question), label, {"ZONE": "EA"})["EA"]
        out[key] = values
    return out


def toml(data: dict[int, dict], latest: str) -> str:
    lines = [
        "# The European Commission's Special Eurobarometer on corruption, % of respondents, by year of",
        "# fieldwork; EA is the survey's euro zone. Written by scripts/eurobarometer.py.",
        "",
        'name = "Comissão Europeia, Eurobarómetro"',
        f'url = "{PAGE.format(latest)}"',
        "",
    ]
    for key, (question, label) in QUESTIONS.items():
        lines.append(f"[{key}]  # {label}: {question}")
        codes = sorted({g for wave in data.values() for g in wave[key]})
        for g in codes:
            obs = {y: wave[key][g] for y, wave in sorted(data.items()) if g in wave[key]}
            lines.append(f"{g} = {{ " + ", ".join(f"{y} = {v}" for y, v in obs.items()) + " }")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path, help="checkout of the data branch")
    a = ap.parse_args()
    if not (a.data / "series").is_dir():
        sys.exit(f"{a.data} is not a checkout of the data branch")
    data = {}
    for year, dataset in WAVES.items():
        data[year] = read_wave(dataset)
        print(year, {k: (v["PT"], v["EA"]) for k, v in data[year].items()})
    out = a.data / "reference" / "corruption.toml"
    out.parent.mkdir(exist_ok=True)
    out.write_text(toml(data, WAVES[max(WAVES)]), encoding="utf-8", newline="\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
