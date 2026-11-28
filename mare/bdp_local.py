"""Read Banco de Portugal's own website on the owner's machine: press releases and the DEI link.

    uv run --no-project --config-file ~/.claude/skills/_shared/uv_pins.toml --with playwright --with lz4 \
        python -I mare/bdp_local.py --data <data folder> --dei-file <path in tracking.toml>

bportugal.pt sits behind a Cloudflare check that refuses scripts and GitHub's
servers, and lets a browser carrying the owner's Firefox cookies through on most
visits. So this runs in the daily briefing task on the owner's machine, through
the browser-session skill's hidden Firefox, and is standalone (run with -I, it
imports nothing from the project).

It writes <data folder>/news_local.json, {"items": [...], "errors": [...]}, in
news.json's item form: the bank's press releases from its own listing, in
Portuguese and English, without the statistical notes, which mare.news already
takes from BPstat. A listing that stays behind the check after three tries is
an error in that file, as for any feed (the owner approved that tolerance).

It also reads the link to the DEI workbook from the indicator's page and exits
1 with the new address when it differs from the one in tracking.toml, since the
bank moves the file between dated folders.
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path.home() / ".claude" / "skills" / "browser-session" / "scripts"))
from browser_session import session  # noqa: E402

SITE = "https://www.bportugal.pt"
LISTS = {"pt": f"{SITE}/comunicados/media/banco-de-portugal", "en": f"{SITE}/en/comunicados/media/banco-de-portugal"}
DEI_PAGE = f"{SITE}/en/publicacao/daily-economic-activity-indicator"
STATISTICAL = re.compile(r"nota de informação estatística|statistical press release", re.I)
ITEM = re.compile(r"^(?:COMUNICADO|PRESS RELEASE)\s+(\d{2})/(\d{2})/(\d{4})\s+(.+)$")
PER_LANG = 8


def visit(page, url: str, tries: int = 3) -> None:
    for _ in range(tries):
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if "moment" not in page.title().lower():
            return
    raise RuntimeError(f"{url} stayed behind Cloudflare's check after {tries} tries")


def releases(page, lang: str) -> list[dict]:
    visit(page, LISTS[lang])
    rows = page.eval_on_selector_all(
        "a[href*='/comunicado/']", "els => els.map(e => [e.href, e.innerText.trim().replace(/\\s+/g, ' ')])"
    )
    out, seen = [], set()
    for href, text in rows:
        m = ITEM.match(text)
        if not m or href in seen or not href.startswith(SITE + "/"):
            continue
        seen.add(href)
        d, mth, y, title = m.groups()
        # The listing also features old releases; keep the last 60 days.
        if STATISTICAL.search(title) or (datetime.now() - datetime(int(y), int(mth), int(d))).days > 60:
            continue
        out.append({
            "date": f"{y}-{mth}-{d}T12:00:00Z", "source": "Banco de Portugal", "kind": "official",
            "lang": lang, "title": title[:300], "url": href,
        })
    if not seen:
        raise ValueError(f"{LISTS[lang]}: no press releases found; the listing's layout may have changed")
    out.sort(key=lambda i: i["date"], reverse=True)
    return out[:PER_LANG]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--dei-file", required=True, help="the DEI workbook path in tracking.toml, e.g. documents/2026-10/dei_e.xlsx")
    a = ap.parse_args()
    items, errors = [], []
    dei_link = None
    with session(["bportugal.pt"]) as page:
        for lang in LISTS:
            try:
                items += releases(page, lang)
            except Exception as e:  # recorded in news_local.json; see the module docstring
                errors.append(f"Banco de Portugal ({lang}): {type(e).__name__}: {e}")
        try:
            visit(page, DEI_PAGE)
            links = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
            found = sorted({l for l in links if re.search(r"/dei_e\.xlsx$", l)})
            if len(found) != 1:
                raise ValueError(f"expected one dei_e.xlsx link on the indicator page, found {found}")
            dei_link = found[0]
        except Exception as e:
            errors.append(f"DEI page: {type(e).__name__}: {e}")
    doc = {"checked_at": datetime.now().astimezone().isoformat(timespec="seconds"), "items": items, "errors": errors}
    (a.data / "news_local.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"news_local.json: {len(items)} press releases, {len(errors)} errors")
    for e in errors:
        print(f"error: {e}")
    if dei_link and not dei_link.endswith("/" + a.dei_file):
        sys.exit(f"FATAL: the DEI workbook has moved to {dei_link}; set file in its fetch spec in tracking.toml")


if __name__ == "__main__":
    main()
