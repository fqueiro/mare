"""Write the court times of the EU Justice Scoreboard into the data branch.

    uv run python scripts/courts.py <workbook or zip, path or URL> --data ~/.local/share/mare/data

The Commission publishes the Scoreboard each spring or summer, with its figures'
data as an Excel workbook (a zip on the Scoreboard's page,
https://commission.europa.eu/strategy-and-policy/policies/justice-and-fundamental-rights/upholding-rule-law/eu-justice-scoreboard_en).
Two of its figures, from the CEPEJ's study, give the estimated time needed to
resolve cases at first instance, in days: litigious civil and commercial cases,
and administrative cases. This finds them by their titles, reads every country's
years, and writes reference/courts.toml, which the "reference" source reads
(mare/sources/reference.py). Commit and push the data branch afterwards.
Values the workbook marks NA (not available) or NAP (not applicable) are left out.
"""

import argparse
import io
import re
import sys
import urllib.request
import warnings
import zipfile
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mare import geo

TABLES = {
    "civil": "litigious civil and commercial cases at first instance",
    "administrative": "administrative cases at first instance",
}


def read(src: str) -> bytes:
    if re.match(r"https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0 (compatible; mare-dashboard)"})
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
    else:
        raw = Path(src).read_bytes()
    # A workbook is itself a zip; an archive around one has no xl/workbook.xml.
    z = zipfile.ZipFile(io.BytesIO(raw))
    if "xl/workbook.xml" in z.namelist():
        return raw
    books = [n for n in z.namelist() if n.lower().endswith(".xlsx")]
    if len(books) != 1:
        raise SystemExit(f"expected one workbook in the archive, found {books}")
    return z.read(books[0])


def tables(book: bytes) -> dict[str, dict[str, dict[int, float]]]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # openpyxl warns about the workbook's extensions
        wb = openpyxl.load_workbook(io.BytesIO(book), read_only=True, data_only=True)
    out = {}
    for key, title in TABLES.items():
        found = []
        for ws in wb.worksheets:
            rows = list(ws.iter_rows(values_only=True))
            head_text = " ".join(str(c) for r in rows[:3] for c in r if c)
            # The single-year figures across all instances share words; the time series say "in 2014, ...".
            if title in head_text.lower() and "all court instances" not in head_text.lower():
                found.append((ws.title, rows))
        if len(found) != 1:
            raise SystemExit(f"{len(found)} sheets match '{title}': {[f[0] for f in found]}")
        name, rows = found[0]
        hi = next(i for i, r in enumerate(rows) if r and "CC" in [str(c).strip() for c in r if c is not None])
        head = list(rows[hi])
        cc = [str(c).strip() if c is not None else "" for c in head].index("CC")
        years = {j: int(c) for j, c in enumerate(head) if isinstance(c, (int, float)) and 1990 < c < 2100}
        table = {}
        for r in rows[hi + 1 :]:
            if not r or r[cc] is None or len(str(r[cc]).strip()) != 2:
                continue
            g = geo.from_iso2(str(r[cc]).strip())
            vals = {years[j]: round(float(r[j]), 1) for j in years if j < len(r) and isinstance(r[j], (int, float))}
            if vals:
                table[g] = dict(sorted(vals.items()))
        print(f"{key}: sheet {name!r}, {len(table)} countries, years {sorted(set(years.values()))}")
        out[key] = table
    return out


def toml(data: dict, url: str, edition: str) -> str:
    lines = [
        "# Estimated time needed to resolve cases at first instance, in days: pending cases at the end",
        "# of the year divided by cases resolved in it, times 365 (CEPEJ's disposition time). From the",
        f"# EU Justice Scoreboard {edition}'s quantitative data; written by scripts/courts.py.",
        "",
        'name = "EU Justice Scoreboard (CEPEJ)"',
        f'url = "{url}"',
        "",
    ]
    for key, title in TABLES.items():
        lines.append(f"[{key}]  # {title}")
        for g, obs in sorted(data[key].items()):
            lines.append(f"{g} = {{ " + ", ".join(f"{y} = {v}" for y, v in obs.items()) + " }")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", help="the Scoreboard's quantitative-data workbook or its zip, a path or URL")
    ap.add_argument("--data", required=True, type=Path, help="checkout of the data branch")
    ap.add_argument("--edition", required=True, help="the Scoreboard's year, e.g. 2026")
    ap.add_argument("--url", help="the address to credit, when src is a local file")
    a = ap.parse_args()
    if not (a.data / "series").is_dir():
        sys.exit(f"{a.data} is not a checkout of the data branch")
    url = a.url or a.src
    if not re.match(r"https?://", url):
        sys.exit("give --url: the page credits the Scoreboard's address, not a local path")
    data = tables(read(a.src))
    out = a.data / "reference" / "courts.toml"
    out.parent.mkdir(exist_ok=True)
    out.write_text(toml(data, url, a.edition), encoding="utf-8", newline="\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
