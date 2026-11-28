"""Read the official and press news feeds into one list for the page and the briefing.

    uv run python -m mare.news --data <data folder>

Writes <data folder>/news.json:
    items    the newest items, newest first, at most PER_FEED from each feed and
             TOTAL in all: {"date": ISO 8601 UTC, "source", "kind": "official" |
             "press", "lang": "pt" | "en", "title", "url"}
    errors   the feeds that failed in this run: {"source", "lang", "url", "error"}

Feeds are RSS 2.0 or Atom, except Banco de Portugal's, which is the JSON list of
statistical press releases behind BPstat's news page. Feeds are untrusted text.
Only the title, link, date and source are kept; HTML is stripped from titles, a
link must be http(s) on the feed's own site, and a feed that declares a DOCTYPE
is refused, so it cannot define XML entities.

A feed that fails is listed under "errors" and on stderr while the others are
still written, and the run exits non-zero only when every feed fails (news.json
is then left as it was). This is a deliberate exception to the project's rule
that a failure stops the work, approved by the owner: the feeds are independent
of each other, and one site being down should not hide the news from the rest.

Banco de Portugal's press releases other than the statistical ones come from
its own site, which answers scripts with a Cloudflare check: mare/bdp_local.py
reads them on the owner's machine in the daily task (news_local.json).

Not covered, because no feed could be read (checked 28 Nov 2026): the Government and the Finance Ministry
(portugal.gov.pt offers e-mail and WhatsApp alerts, no feed), the Conselho das
Finanças Públicas (cfp.pt has no feed) and Dinheiro Vivo (its feed now
redirects to the whole of Diário de Notícias).
"""

import argparse
import email.utils
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from . import net

PER_FEED = 6  # so the frequent press feeds cannot crowd out the official sources
TOTAL = 60
MAX_BYTES = 5_000_000
MAX_TITLE = 300

EUROSTAT_ATOM = (
    "https://ec.europa.eu/eurostat/en/search?p_p_id=estatsearchportlet_WAR_estatsearchportlet"
    "&p_p_lifecycle=2&p_p_state=maximized&p_p_mode=view&p_p_resource_id=atom"
    "&_estatsearchportlet_WAR_estatsearchportlet_collection=CAT_PREREL"
)
BPSTAT_NEWS = "https://bpstat.bportugal.pt/api/contents/?category=NWS&page=1&page_size=20&lang="
BPSTAT_PAGE = "https://bpstat.bportugal.pt/conteudos/noticias/"


@dataclass(frozen=True)
class Feed:
    source: str  # the short name the page shows
    kind: str  # "official" or "press"
    lang: str  # "pt" or "en"
    url: str
    site: str  # every item's link must be on this host or a subdomain of it
    category: str | None = None  # keep only items with this category (case-insensitive)
    mentions: tuple[str, ...] = ()  # keep only items whose title or summary names one of these
    skip_paths: tuple[str, ...] = field(default=())  # drop items whose link path starts with one of these
    form: str = "feed"  # "feed" (RSS or Atom) or "bpstat" (BPstat's JSON)


FEEDS = [
    # INE's press releases ("Destaques"), in both languages.
    Feed("INE", "official", "pt", "https://www.ine.pt/ine/rssfeed_dst.jsp?lang=PT", "ine.pt"),
    Feed("INE", "official", "en", "https://www.ine.pt/ine/rssfeed_dst.jsp?lang=EN", "ine.pt"),
    # Banco de Portugal's statistical press releases, in both languages.
    Feed("Banco de Portugal", "official", "pt", BPSTAT_NEWS + "PT", "bpstat.bportugal.pt", form="bpstat"),
    Feed("Banco de Portugal", "official", "en", BPSTAT_NEWS + "EN", "bpstat.bportugal.pt", form="bpstat"),
    # Eurostat's news releases, which are the euro indicators; English only.
    Feed("Eurostat", "official", "en", EUROSTAT_ATOM, "ec.europa.eu",
         mentions=("euro area", "Portugal", "Portuguese")),
    Feed("ECO", "press", "pt", "https://eco.sapo.pt/topico/economia/feed/", "eco.sapo.pt"),
    # The whole paper, a business daily, less its weekend lifestyle pages.
    Feed("Jornal de Negócios", "press", "pt", "https://www.jornaldenegocios.pt/rss",
         "jornaldenegocios.pt", skip_paths=("/weekend/",)),
    Feed("Público", "press", "pt", "https://feeds.feedburner.com/PublicoEconomia", "publico.pt"),
    # Observador's section feeds return the whole site, so filter its main feed.
    Feed("Observador", "press", "pt", "https://observador.pt/feed/", "observador.pt", category="Economia"),
    # Expresso's site sits behind a DataDome captcha, but its feed is served from
    # Impresa's RSS host; about 7 of its latest 100 articles are in Economia.
    Feed("Expresso", "press", "pt", "https://rss.impresa.pt/feed/latest/expresso.rss?type=ARTICLE&limit=100",
         "expresso.pt", category="Economia"),
]

ATOM = "{http://www.w3.org/2005/Atom}"
TAG = re.compile(r"<[A-Za-z/!?][^>]*>")  # a tag, not a "<" in text such as "PIB < 2%"
SPACE = re.compile(r"\s+")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def clean(text: str | None) -> str:
    """Plain text from a feed field that may hold HTML or escaped HTML."""
    text = html.unescape(TAG.sub(" ", text or ""))
    text = TAG.sub(" ", text)  # tags that were escaped in the feed
    return SPACE.sub(" ", CONTROL.sub(" ", text)).strip()


def parse_date(text: str | None) -> datetime:
    if not text or not text.strip():
        raise ValueError("an item has no date")
    text = text.strip()
    try:
        dt = email.utils.parsedate_to_datetime(text)  # RSS: RFC 822
    except (TypeError, ValueError):
        dt = datetime.fromisoformat(text)  # Atom: ISO 8601
    if dt.tzinfo is None:
        raise ValueError(f"date without a time zone: {text!r}")
    return dt.astimezone(UTC)


def check_link(url: str | None, feed: Feed) -> str:
    url = (url or "").strip()
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        raise ValueError(f"link is not an http(s) address: {url[:120]!r}")
    if host != feed.site and not host.endswith("." + feed.site):
        raise ValueError(f"link leaves {feed.site}: {url[:120]!r}")
    return url


def bpstat_entries(raw: bytes, lang: str) -> list[dict]:
    """The same fields from BPstat's JSON list of news, in one language."""
    doc = json.loads(raw.decode("utf-8"))
    out = []
    for c in doc["data"]:
        if not isinstance(c.get("id"), int):
            raise TypeError(f"BPstat content without a numeric id: {str(c)[:120]}")
        text = c.get("texts", {}).get(lang.upper())
        if text is None:  # not translated into this language; the other feed has it
            continue
        out.append({
            "title": text.get("title"),
            "link": f"{BPSTAT_PAGE}{c['id']}",
            "date": c.get("pub_date"),
            "categories": [],
            "summary": text.get("lead"),
        })
    return out


def xml_entries(raw: bytes) -> list[dict]:
    """Title, link, date, categories and summary of each RSS item or Atom entry."""
    first = re.search(rb"<[A-Za-z]", raw)
    if first is None:
        raise ValueError("no XML element in the answer")
    if b"<!DOCTYPE" in raw[: first.start()] or b"<!ENTITY" in raw[: first.start()]:
        raise ValueError("feed declares a DOCTYPE; refused")
    try:
        root = ET.fromstring(raw)  # bytes, so the XML declaration's encoding applies
    except ET.ParseError as e:
        head = clean(raw[:120].decode("utf-8", "replace"))
        raise ValueError(f"not XML ({e}); starts {head!r}") from e
    if root.tag == f"{ATOM}feed":
        out = []
        for e in root.findall(f"{ATOM}entry"):
            links = [x.get("href") for x in e.findall(f"{ATOM}link") if x.get("rel", "alternate") == "alternate"]
            out.append({
                "title": e.findtext(f"{ATOM}title"),
                "link": links[0] if links else None,
                "date": e.findtext(f"{ATOM}published") or e.findtext(f"{ATOM}updated"),
                "categories": [x.get("term") or "" for x in e.findall(f"{ATOM}category")],
                "summary": e.findtext(f"{ATOM}summary"),
            })
        return out
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError(f"neither RSS 2.0 nor Atom: root element {root.tag!r}")
    return [
        {
            "title": i.findtext("title"),
            "link": i.findtext("link"),
            "date": i.findtext("pubDate"),
            "categories": [x.text or "" for x in i.findall("category")],
            "summary": i.findtext("description"),
        }
        for i in channel.findall("item")
    ]


def read(feed: Feed) -> list[dict]:
    # Short patience: a slow feed fails this run's copy and the next run catches up.
    raw = net.get_bytes(feed.url, timeout=25, waits=(5,))
    if len(raw) > MAX_BYTES:
        raise ValueError(f"feed is {len(raw)} bytes, more than {MAX_BYTES}")
    if feed.form == "bpstat":
        found = bpstat_entries(raw, feed.lang)
    elif feed.form == "feed":
        found = xml_entries(raw)
    else:
        raise ValueError(f"unknown feed form {feed.form!r}")
    if not found:
        raise ValueError("feed has no items")
    items = []
    for e in found:
        # Filter first, so an item the page would never show cannot fail the feed.
        if feed.skip_paths and urlsplit((e["link"] or "").strip()).path.startswith(feed.skip_paths):
            continue
        if feed.category and feed.category.casefold() not in {clean(c).casefold() for c in e["categories"]}:
            continue
        title = clean(e["title"])
        if feed.mentions:
            text = f"{title} {clean(e['summary'])}".casefold()
            if not any(m.casefold() in text for m in feed.mentions):
                continue
        url = check_link(e["link"], feed)
        if not title:
            raise ValueError(f"an item has no title: {url[:120]}")
        items.append({
            "date": parse_date(e["date"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": feed.source,
            "kind": feed.kind,
            "lang": feed.lang,
            "title": title[:MAX_TITLE],
            "url": url,
        })
    items.sort(key=lambda i: i["date"], reverse=True)
    return items[:PER_FEED]


def run(data: Path) -> tuple[dict, list[tuple[Feed, int]]]:
    items, errors, counts = [], [], []
    for feed in FEEDS:
        try:
            got = read(feed)
        except Exception as e:  # recorded per feed; see the module docstring
            errors.append({"source": feed.source, "lang": feed.lang, "url": feed.url, "error": f"{type(e).__name__}: {e}"})
            print(f"news: {feed.source} ({feed.lang}) failed: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        counts.append((feed, len(got)))
        items += got
    if len(errors) == len(FEEDS):
        sys.exit("news: every feed failed; news.json left as it was")
    seen, unique = set(), []
    for i in sorted(items, key=lambda i: i["date"], reverse=True):
        key = (i["url"], i["lang"])  # BPstat gives both languages one address
        if key not in seen:
            seen.add(key)
            unique.append(i)
    doc = {"items": unique[:TOTAL], "errors": errors}
    path = data / "news.json"
    text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8", newline="\n")
    return doc, counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path, help="the data folder (a checkout of the data branch)")
    a = ap.parse_args()
    if not a.data.is_dir():
        sys.exit(f"data folder {a.data} does not exist")
    doc, counts = run(a.data)
    for feed, n in counts:
        print(f"ok       {feed.source} ({feed.lang}): {n} items")
    for e in doc["errors"]:
        print(f"error    {e['source']} ({e['lang']}): {e['error']}")
    print(f"news.json: {len(doc['items'])} items, {len(doc['errors'])} failed feeds")


if __name__ == "__main__":
    main()
