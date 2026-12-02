// The archive of daily briefings and its RSS feeds. mare/briefing.py writes one
// briefings/<YYYY-MM-DD>.json a day into the data branch; the front page shows
// only the newest, the archive pages and feeds read them all. Their text is
// written by an AI model from the news and is untrusted: pages render it only
// through Astro's escaping (never set:html), and the feeds escape it here.
import fs from "node:fs";
import path from "node:path";
import { load, type Lang, type Series } from "./data";
import { SECTIONS } from "./i18n";

export interface Source {
  publisher: string;
  title: string;
  url: string;
}

export interface Topic {
  id: string;
  title: Record<Lang, string>;
  body: Record<Lang, string>;
  series: string[];
  sources: Source[];
}

export interface ArchivedBriefing {
  /** YYYY-MM-DD, the file's name. */
  date: string;
  /** ISO 8601 with a UTC offset, as briefing.py writes it in Lisbon time. */
  generated_at: string;
  lead: Record<Lang, { head: string; dek: string }>;
  topics: Topic[];
}

const LANGS: Lang[] = ["pt", "en"];

// ------------------------------------------------------------------ reading

class Malformed extends Error {}

function fail(where: string, msg: string): never {
  throw new Malformed(`${where}: ${msg}`);
}

// Characters XML 1.0 does not allow (C0 controls other than tab, newline and
// return; lone surrogates; U+FFFE and U+FFFF). A briefing carrying one is
// rejected here, so the error names the file rather than the feed.
const NOT_XML = /[^\t\n\r -퟿-�\u{10000}-\u{10FFFF}]/u;

// str, obj, arr and perLang also check the analyses' meta.json (lib/analyses.ts).
export function str(v: unknown, where: string, empty = false): string {
  if (typeof v !== "string") fail(where, "must be a string");
  if (!empty && !v.trim()) fail(where, "must not be empty");
  const bad = v.match(NOT_XML);
  if (bad) fail(where, `contains the control character U+${bad[0].codePointAt(0)!.toString(16).padStart(4, "0").toUpperCase()}`);
  return v;
}

export function obj(v: unknown, where: string): Record<string, unknown> {
  if (typeof v !== "object" || v === null || Array.isArray(v)) fail(where, "must be an object");
  return v as Record<string, unknown>;
}

export function arr(v: unknown, where: string): unknown[] {
  if (!Array.isArray(v)) fail(where, "must be an array");
  return v;
}

export function perLang(v: unknown, where: string): Record<Lang, string> {
  const o = obj(v, where);
  return { pt: str(o.pt, `${where}.pt`), en: str(o.en, `${where}.en`) };
}

/** Only http(s) links: Astro escapes an href, but a javascript: URL would still run. */
function httpUrl(v: unknown, where: string): string {
  const s = str(v, where);
  let u: URL;
  try {
    u = new URL(s);
  } catch {
    fail(where, `is not a URL: ${JSON.stringify(s)}`);
  }
  if (u.protocol !== "https:" && u.protocol !== "http:") fail(where, `must be an http(s) URL, not ${JSON.stringify(s)}`);
  return s;
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
// An offset is required: without one, JavaScript reads the time in the build machine's zone.
const ISO_STAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/;

/** Check one parsed file and keep the fields the archive uses. */
function check(raw: unknown, file: string, stem: string): ArchivedBriefing {
  const b = obj(raw, file);
  const date = str(b.date, `${file}: date`);
  const day = Date.parse(`${date}T00:00:00Z`);
  if (!ISO_DATE.test(date) || Number.isNaN(day) || new Date(day).toISOString().slice(0, 10) !== date)
    fail(file, `date ${JSON.stringify(date)} is not a calendar date`);
  if (date !== stem) fail(file, `date ${date} does not match the file name`);
  const generated_at = str(b.generated_at, `${file}: generated_at`);
  if (!ISO_STAMP.test(generated_at) || Number.isNaN(Date.parse(generated_at)))
    fail(file, `generated_at ${JSON.stringify(generated_at)} is not an ISO 8601 time with a UTC offset`);
  const leadRaw = obj(b.lead, `${file}: lead`);
  const lead = {} as ArchivedBriefing["lead"];
  for (const l of LANGS) {
    const x = obj(leadRaw[l], `${file}: lead.${l}`);
    lead[l] = { head: str(x.head, `${file}: lead.${l}.head`), dek: str(x.dek, `${file}: lead.${l}.dek`) };
  }
  const topicsRaw = arr(b.topics, `${file}: topics`);
  if (!topicsRaw.length) fail(file, "topics is empty");
  const topics = topicsRaw.map((t, i): Topic => {
    const w = `${file}: topics[${i}]`;
    const o = obj(t, w);
    return {
      id: str(o.id, `${w}.id`),
      title: perLang(o.title, `${w}.title`),
      body: perLang(o.body, `${w}.body`),
      series: arr(o.series, `${w}.series`).map((s, j) => str(s, `${w}.series[${j}]`)),
      sources: arr(o.sources, `${w}.sources`).map((s, j) => {
        const sw = `${w}.sources[${j}]`;
        const so = obj(s, sw);
        // The schema in briefing.py allows an empty title; the pages then show the publisher alone.
        return { publisher: str(so.publisher, `${sw}.publisher`), title: str(so.title, `${sw}.title`, true), url: httpUrl(so.url, `${sw}.url`) };
      }),
    };
  });
  return { date, generated_at, lead, topics };
}

let cache: ArchivedBriefing[] | null = null;

/** Every briefing in the data folder, newest first. A malformed file stops the build. */
export function allBriefings(): ArchivedBriefing[] {
  if (cache) return cache;
  const dir = path.join(load().dir, "briefings");
  // Before the first briefing is published the folder does not exist; the
  // archive then renders empty (a page that must build with no data yet).
  if (!fs.existsSync(dir)) return (cache = []);
  const out: ArchivedBriefing[] = [];
  for (const name of fs.readdirSync(dir)) {
    if (!name.endsWith(".json")) continue;
    const file = path.join(dir, name);
    const stem = name.slice(0, -".json".length);
    if (!ISO_DATE.test(stem)) throw new Malformed(`${file}: a briefing's file name must be <YYYY-MM-DD>.json`);
    let raw: unknown;
    try {
      raw = JSON.parse(fs.readFileSync(file, "utf8"));
    } catch (e) {
      throw new Malformed(`${file}: not valid JSON (${(e as Error).message})`);
    }
    out.push(check(raw, file, stem));
  }
  return (cache = out.sort((a, b) => b.date.localeCompare(a.date)));
}

// ------------------------------------------------------------------ paths and text

/** The site's base path with a trailing slash: "/mare/". */
export const base = import.meta.env.BASE_URL.replace(/\/?$/, "/");

/** Paths after the base. */
export const PATHS = {
  home: { pt: "", en: "en/" },
  list: { pt: "comentarios/", en: "en/commentary/" },
  feed: { pt: "rss.xml", en: "en/rss.xml" },
} satisfies Record<string, Record<Lang, string>>;

export function detailPath(lang: Lang, date: string): string {
  return `${PATHS.list[lang]}${date}/`;
}

export const other = (lang: Lang): Lang => (lang === "pt" ? "en" : "pt");

/** A body's paragraphs, which the briefing separates with a blank line. */
export function paragraphs(text: string): string[] {
  return text
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean);
}

/** The card that shows a series: its own, or for a hidden series the card that
 *  borrows its lines (peers), as the HICP's are drawn on the CPI card. */
export function cardOf(id: string): Series | undefined {
  const all = load().series;
  const s = all.find((x) => x.id === id);
  if (!s || !s.hide) return s;
  return all.find((x) => x.peers === id && !x.hide);
}

/**
 * The cards on the front page for the tracked series a topic names, with
 * links to them. A hidden series links to the card that draws its lines, if
 * any; other hidden series have no card, and an old briefing may name a
 * series since removed from tracking.toml; those are left out rather than
 * stopping the build, since a briefing, once published, is not rewritten.
 */
export function seriesLinks(ids: string[], lang: Lang): { id: string; name: string; href: string }[] {
  const sections: readonly string[] = SECTIONS;
  return [...new Set(ids.map(cardOf))].flatMap((s) => {
    if (!s || s.hide || !sections.includes(s.section)) return [];
    return [{ id: s.id, name: s.name[lang], href: `${base}${PATHS.home[lang]}#s-${s.id}` }];
  });
}

/** The cards whose charts a topic shows under its text: the first two it names that have a card and data. */
export const TOPIC_CHARTS = 2;
export function topicCharts(ids: string[]): Series[] {
  const sections: readonly string[] = SECTIONS;
  return [...new Set(ids.map(cardOf))]
    .filter((s): s is Series => !!s && !s.hide && sections.includes(s.section) && (s.values.PT ?? []).length > 1)
    .slice(0, TOPIC_CHARTS);
}

export const ARCHIVE = {
  pt: {
    archive: "Arquivo",
    listTitle: "Comentário diário",
    listDek: "Os assuntos do dia nas notícias e nos dados, um comentário por dia, do mais recente para o mais antigo.",
    feed: "Subscrever por RSS",
    earlier: "Comentários anteriores",
    empty: "Ainda não foi publicado nenhum comentário.",
    topics: "Assuntos do dia",
    all: "Todos os comentários",
    detailTitle: (d: string) => `Comentário de ${d}`,
    series: "No painel",
    sources: "Fontes",
    older: "Anterior",
    newer: "Seguinte",
    pager: "Outros comentários",
    topicAnchor: "tema",
    otherLang: "Read in English",
    home: "Maré, página inicial",
    note: "Comentário escrito com apoio de um modelo de IA; os números foram verificados contra os dados do painel.",
    feedTitle: "Maré · Comentário diário",
    feedDesc: "O comentário diário da Maré sobre a economia portuguesa: os assuntos do dia nas notícias e nos dados.",
    feedLang: "pt-PT",
  },
  en: {
    archive: "Archive",
    listTitle: "Daily commentary",
    listDek: "The day's stories in the news and the data, one commentary a day, newest first.",
    feed: "Subscribe by RSS",
    earlier: "Earlier commentary",
    empty: "No commentary has been published yet.",
    topics: "Today's stories",
    all: "All commentary",
    detailTitle: (d: string) => `Commentary, ${d}`,
    series: "On the dashboard",
    sources: "Sources",
    older: "Older",
    newer: "Newer",
    pager: "More commentary",
    topicAnchor: "topic",
    otherLang: "Ler em português",
    home: "Maré, home page",
    note: "Commentary written with the help of an AI model; its figures were checked against the dashboard's data.",
    feedTitle: "Maré · Daily commentary",
    feedDesc: "Maré's daily commentary on the Portuguese economy: the day's stories in the news and the data.",
    feedLang: "en-GB",
  },
} satisfies Record<Lang, unknown>;

// ------------------------------------------------------------------ RSS

/** Escape text for XML character data and attribute values. */
export function xmlEscape(s: string): string {
  const bad = s.match(NOT_XML);
  if (bad) throw new Error(`U+${bad[0].codePointAt(0)!.toString(16).toUpperCase()} cannot appear in XML: ${JSON.stringify(s.slice(0, 80))}`);
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&apos;");
}

/** Escape text for HTML; same rules, kept apart for clarity at the call sites. */
export const htmlEscape = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");

export const FEED_ITEMS = 30;

/**
 * The RSS 2.0 feed of the latest briefings in one language. An item's
 * description is HTML, as feed readers expect: the standfirst and the list of
 * topic titles, each HTML-escaped, and the whole then escaped again for XML,
 * so markup in a briefing reaches the reader as text. The title is plain text
 * and is escaped once.
 */
export function rssFeed(lang: Lang, site: URL | undefined): string {
  if (!site) throw new Error("astro.config.mjs must set `site`: the feed needs absolute links");
  const S = ARCHIVE[lang];
  const abs = (p: string) => new URL(`${base}${p}`, site).href;
  const items = allBriefings().slice(0, FEED_ITEMS);
  const x = xmlEscape;
  const rfc822 = (iso: string) => new Date(iso).toUTCString();
  const body = items.map((b) => {
    const link = abs(detailPath(lang, b.date));
    const desc =
      `<p>${htmlEscape(b.lead[lang].dek)}</p>` +
      `<p>${htmlEscape(S.topics)}:</p>` +
      `<ul>${b.topics.map((t) => `<li>${htmlEscape(t.title[lang])}</li>`).join("")}</ul>`;
    return [
      "    <item>",
      `      <title>${x(b.lead[lang].head)}</title>`,
      `      <link>${x(link)}</link>`,
      `      <guid isPermaLink="true">${x(link)}</guid>`,
      `      <pubDate>${rfc822(b.generated_at)}</pubDate>`,
      `      <description>${x(desc)}</description>`,
      "    </item>",
    ].join("\n");
  });
  const latest = items[0] ? `\n    <lastBuildDate>${rfc822(items[0].generated_at)}</lastBuildDate>` : "";
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
    "  <channel>",
    `    <title>${x(S.feedTitle)}</title>`,
    `    <link>${x(abs(PATHS.list[lang]))}</link>`,
    `    <description>${x(S.feedDesc)}</description>`,
    `    <language>${S.feedLang}</language>`,
    `    <atom:link href="${x(abs(PATHS.feed[lang]))}" rel="self" type="application/rss+xml" />${latest}`,
    ...body,
    "  </channel>",
    "</rss>",
    "",
  ].join("\n");
}
