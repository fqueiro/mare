"""Read the coming statistical releases from machine-readable release calendars.

    uv run python -m mare.calendar --data <data folder>

Writes <data folder>/calendar.json, {"items": [...]}, the releases due in the
next DAYS days, in date order:
    {"date": "YYYY-MM-DD", "time": "HH:MM" Lisbon time or null, "source",
     "title_pt", "title_en", "lang_missing": "pt" | "en" (only when the source
     gives one language, whose text then fills both titles)}

Sources:
- Banco de Portugal: the JSON of coming BPstat statistical updates behind
  BPstat's calendar, in Portuguese and English, with times, kept to the
  releases in BPSTAT_KEEP (the dashboard's series; exchange rates, money
  market and balance-sheet updates are left out). For 2–18 Dec 2026 it held
  every event of BPstat's published HTML calendar
  (/static/files/Calendario_BPstatEN_date.html) and two more.
- Eurostat: the JSON behind its release calendar page, keeping the euro
  indicators releases. English only.

- INE: its release calendar,
  https://www.ine.pt/xportal/xmain?xpid=INE&xpgid=ine_calendarios, has no data
  file behind it, so this reads its HTML table, page by page, in each language.
  The parser checks the table's header and every date and raises on anything
  else, so a redesign of the page fails loudly instead of dropping releases.
  The two languages list same-day releases in different orders, so each page
  gives its own items, marked "lang"; the site shows those of its language.
  INE states no release times; "time" is null. The Portuguese page has come
  back with broken characters (U+FFFD) unless asked for with Accept-Language
  pt-PT; a title that still has one raises.

The sources are independent, so one that fails does not stop the others: its
error goes into the "errors" list of calendar.json, which the daily health
check (mare.health) hands to Hal. This is a deliberate exception to the project's
no-fallback rule, approved by the owner, as in mare.news. The run fails only
when every source fails.

Run it as a module from the project root, as above: run by its path, this file
would stand in for the standard library's `calendar`, which `email` and
`http.cookiejar` import.
"""

import argparse
import json
import re
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from . import net

DAYS = 21

BPSTAT = "https://bpstat.bportugal.pt/api/events/"
# BPstat updates worth a place in the calendar: those behind the dashboard's series.
BPSTAT_KEEP = (
    "preliminary indicator for the travel", "general government debt", "loans for house purchase",
    "interest rates", "budget outturn", "harmonised index of consumer prices", "coincident indicators",
    "balance of payments", "international investment position", "international trade",
    "loans and deposits", "payment", "financial stability",
)
EUROSTAT = "https://ec.europa.eu/eurostat/o/calendars/eventsJson"
EUROSTAT_CLOCK = re.compile(r"^(\d{4}-\d{2}-\d{2})T11:00Z$")


def lisbon(t: datetime) -> datetime:
    """Lisbon clock time of an instant: UTC, plus an hour of EU summer time from
    01:00 UTC on the last Sunday of March to 01:00 UTC on the last Sunday of
    October. Written out because the standard library's zoneinfo has no time-zone
    data on Windows unless the tzdata package is installed."""
    if t.tzinfo is None:
        raise ValueError(f"time without a time zone: {t}")
    t = t.astimezone(UTC)

    def last_sunday(month: int) -> datetime:
        d = date(t.year, month, 31)
        return datetime.combine(d - timedelta(days=(d.weekday() + 1) % 7), time(1), UTC)

    summer = last_sunday(3) <= t < last_sunday(10)
    return (t + timedelta(hours=1 if summer else 0)).replace(tzinfo=None)


def bpstat(start: date, end: date) -> list[dict]:
    """BPstat's statistical updates from `start` up to, not including, `end`."""
    out, page = [], 1
    while True:
        doc = net.get_json(BPSTAT, {"page": page, "page_size": 100})
        events = doc["data"]
        if not events:
            raise ValueError(f"BPstat calendar: page {page} is empty")
        times = [e["obs_publish_at"] for e in events]
        if times != sorted(times):
            raise ValueError("BPstat calendar: events are not in date order")
        for e in events:
            # A true UTC time: 10:30 in Lisbon is 10:30Z in winter and 09:30Z in summer.
            at = lisbon(datetime.fromisoformat(e["obs_publish_at"]))
            if at.date() >= end:
                return out
            if at.date() < start:
                continue
            pt, en = (e["title"].get(k, "").strip() for k in ("PT", "EN"))
            if not pt and not en:
                raise ValueError(f"BPstat calendar: event {e.get('id')} has no title")
            if not (en or pt).lower().startswith(BPSTAT_KEEP):
                continue
            item = {
                "date": at.date().isoformat(), "time": at.strftime("%H:%M"), "source": "Banco de Portugal",
                "title_pt": pt or en, "title_en": en or pt,
            }
            if not (pt and en):
                item["lang_missing"] = "en" if pt else "pt"
            out.append(item)
        if not doc["links"].get("next"):
            return out
        page += 1


def eurostat(start: date, end: date) -> list[dict]:
    """Euro indicators releases from `start` up to, not including, `end`."""
    events = net.get_json(EUROSTAT, {"start": f"{start}T00:00:00Z", "end": f"{end}T00:00:00Z"})
    if not isinstance(events, list) or not events:
        raise ValueError(f"Eurostat calendar: no events between {start} and {end}")
    out = []
    for e in events:
        if not any(t.get("label") == "Euro indicators release" for t in e.get("types", [])):
            continue
        # Eurostat writes Luxembourg clock time with a Z: every release is "11:00Z"
        # here, while its Atom feed stamps them 10:00Z in winter (13 Nov 2026) and
        # 09:00Z in summer (1 Jul 2026). Euro indicators come out at 11:00 in
        # Luxembourg, and Lisbon is always an hour behind it, so 10:00 in Lisbon.
        # Any other clock time means that convention has changed.
        m = EUROSTAT_CLOCK.match(e.get("start", ""))
        if not m:
            raise ValueError(f"Eurostat calendar: unexpected start {e.get('start')!r} for {e.get('title')!r}")
        title = (e.get("title") or "").strip()
        if not title:
            raise ValueError(f"Eurostat calendar: event {e.get('recordid')} has no title")
        period = (e.get("period") or "").strip()
        text = f"{title} ({period})" if period else title
        out.append({
            "date": m.group(1), "time": "10:00", "source": "Eurostat",
            "title_pt": text, "title_en": text, "lang_missing": "pt",
        })
    return out


INE = "https://www.ine.pt/xportal/xmain"
INE_HEAD = {"pt": ["Destaques", "Período de referência", "Data de divulgação"],
            "en": ["Press releases", "Reference period", "Release date"]}
PT_MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
             "setembro", "outubro", "novembro", "dezembro"]
EN_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
             "september", "october", "november", "december"]


def _cells(row: str) -> list[str]:
    import html as _html
    cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
    return [re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in cells]


def _ine_date(s: str, lang: str) -> date:
    m = re.fullmatch(r"(\d{1,2}) (?:de )?([a-zç]+)(?: de)? (\d{4})", s.lower())
    months = PT_MONTHS if lang == "pt" else EN_MONTHS
    if not m or m.group(2) not in months:
        raise ValueError(f"INE calendar: unreadable date {s!r}")
    return date(int(m.group(3)), months.index(m.group(2)) + 1, int(m.group(1)))


def ine(start: date, end: date) -> list[dict]:
    """INE's press releases from `start` up to, not including, `end`, one list per language."""
    import urllib.request
    out = []
    for lang in ("pt", "en"):
        for page in range(1, 8):
            url = f"{INE}?xpid=INE&xpgid=ine_calendarios&xlang={lang}&DESTAQUESpagenumber={page}"
            req = urllib.request.Request(url, headers={**net.HEADERS, "Accept": "text/html",
                                                       "Accept-Language": "pt-PT,pt;q=0.9" if lang == "pt" else "en"})
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8")
            rows = [_cells(r) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S)]
            heads = [c for c in rows if c[:3] == INE_HEAD[lang]]
            if not heads:
                raise ValueError(f"INE calendar ({lang}, page {page}): header {INE_HEAD[lang]} not found")
            body = rows[rows.index(heads[0]) + 1:]
            if not body:
                raise ValueError(f"INE calendar ({lang}, page {page}): no releases")
            past_end = False
            for c in body:
                if len(c) < 3 or not c[0]:
                    raise ValueError(f"INE calendar ({lang}, page {page}): unexpected row {c}")
                if "�" in c[0]:
                    raise ValueError(f"INE calendar ({lang}): broken characters in {c[0]!r}")
                d = _ine_date(c[2], lang)
                if d >= end:
                    past_end = True
                    continue
                if d < start:
                    continue
                title = f"{c[0]} ({c[1]})" if c[1] else c[0]
                out.append({"date": d.isoformat(), "time": None, "source": "INE", "lang": lang,
                            "title_pt": title, "title_en": title})
            if past_end:
                break
        else:
            raise ValueError(f"INE calendar ({lang}): more than 7 pages before {end}")
    return out


SOURCES = {"INE": ine, "Banco de Portugal": bpstat, "Eurostat": eurostat}


def run(data: Path, today: date) -> tuple[list[dict], list[str]]:
    end = today + timedelta(days=DAYS)
    found, errors = [], []
    for name, fn in SOURCES.items():
        try:
            found += fn(today, end)
        except Exception as e:  # recorded in calendar.json; see the module docstring
            errors.append(f"{name}: {type(e).__name__}: {e}")
            print(f"calendar: {name} failed: {e}", file=sys.stderr)
    if len(errors) == len(SOURCES):
        sys.exit("FATAL: every calendar source failed; calendar.json left as it was")
    items = [i for i in found if today.isoformat() <= i["date"] < end.isoformat()]
    items.sort(key=lambda i: (i["date"], i["time"] or "", i["source"], i["title_en"]))
    path = data / "calendar.json"
    text = json.dumps({"items": items, "errors": errors}, indent=1, ensure_ascii=False) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8", newline="\n")
    return items, errors


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path, help="the data folder (a checkout of the data branch)")
    a = ap.parse_args()
    if not a.data.is_dir():
        sys.exit(f"data folder {a.data} does not exist")
    items, _ = run(a.data, datetime.now(UTC).date())
    for i in items:
        print(f"{i['date']} {i['time'] or '--:--'}  {i['source']:10} {i['title_en']}")
    print(f"calendar.json: {len(items)} releases in the next {DAYS} days")


if __name__ == "__main__":
    main()
