// The weekly analyses: their archive, pages, charts and RSS feeds. Once the
// owner has approved a piece, scripts/publish_analysis.py writes its folder
// into the data branch:
//
//   analyses/<slug>/meta.json     slug, date, when first published, title and dek in each language, chart file names
//   analyses/<slug>/piece.pt.md   the piece, beginning with its "# " title line;
//                                 charts as ![Gráfico n](charts/<name>.json)
//   analyses/<slug>/piece.en.md   the English translation, with the same charts
//   analyses/<slug>/charts/<name>.json   a native chart: a scene, both languages in one file (lib/scene.ts)
//   analyses/<slug>/charts/<file>.png, charts/en/<file>.png   a chart the scenes cannot draw, an
//                                 image the owner approved as an exception; in the pieces as
//                                 ![Gráfico n](charts/<file>.png) and ![Chart n](charts/en/<file>.png)
//
// The archive pages and the feeds read every piece; the front page leads with
// the newest for LEAD_DAYS days. A missing field or file, raw HTML, a link that
// is not https, a chart that is not one of the piece's or a scene the format
// rejects stops the build with a message naming the file: a published piece is
// never skipped.
//
// The Markdown is parsed at build time by satteri, the parser behind Astro's
// own Markdown support (a dependency of astro, pinned in package-lock.json).
// The piece pages write its HTML with set:html, the only text the site does not
// pass through Astro's escaping, so the HTML is rebuilt here from the parsed
// tree rather than passed on: only the elements and attributes in ALLOWED are
// written, raw HTML, comments and any other element stop the build, and
// satteri's hastToHtml escapes every text and attribute value.
import fs from "node:fs";
import path from "node:path";
import { hastToHtml, markdownToHast } from "satteri";
import { arr, base, FEED_ITEMS, htmlEscape, obj, perLang, str, xmlEscape } from "./briefings";
import { load, type Lang } from "./data";
import { lisbonDay } from "./format";
import { parseScene, sceneHTML, SceneError, type MapGeo, type Scene } from "./scene";

// The base maps the scenes' maps draw on (src/data/maps, made by scripts/maps/make_maps.py).
const MAP_FILES = import.meta.glob("../data/maps/*.json", { eager: true, import: "default" }) as Record<string, MapGeo>;
const MAPS = new Map(Object.values(MAP_FILES).map((m) => [m.id, m]));
const baseMap = (id: string) => MAPS.get(id) ?? null;

export interface Analysis {
  slug: string;
  /** YYYY-MM-DD, the day it was published. */
  date: string;
  /** When it was first published (ISO 8601 with offset), which orders two pieces of one day; "" if unknown. */
  published: string;
  title: Record<Lang, string>;
  /** One or two sentences for the archive, the front page and the feeds. */
  dek: Record<Lang, string>;
  /** The charts' file names, as in meta.json: "saldo.json" (a scene) or "1_idade_legal.png" (an image). */
  charts: string[];
  /** The scenes among them, by name ("saldo"), checked. */
  scenes: Record<string, Scene>;
  /** The piece's body as HTML, without its title line (renderPiece). */
  html: Record<Lang, string>;
  /** The piece's folder in the data branch. */
  dir: string;
}

const LANGS: Lang[] = ["pt", "en"];

class Malformed extends Error {}

function fail(where: string, msg: string): never {
  throw new Malformed(`${where}: ${msg}`);
}

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const CHART = /^[A-Za-z0-9][A-Za-z0-9_-]*\.png$/;
const SCENE = /^[A-Za-z0-9][A-Za-z0-9_-]*\.json$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

// ------------------------------------------------------------------ paths and text

/** Paths after the base. */
export const APATHS = {
  list: { pt: "analises/", en: "en/analyses/" },
  feed: { pt: "analises/rss.xml", en: "en/analyses/rss.xml" },
} satisfies Record<string, Record<Lang, string>>;

export function piecePath(lang: Lang, slug: string): string {
  return `${APATHS.list[lang]}${slug}/`;
}

/** Where a chart is served: under the piece's own path, in each language. */
export function chartPath(lang: Lang, slug: string, file: string): string {
  return `${piecePath(lang, slug)}charts/${file}`;
}

/** A chart's file in the data branch: charts/<file> in Portuguese, charts/en/<file> in English. */
export function chartSource(dir: string, lang: Lang, file: string): string {
  return lang === "pt" ? path.join(dir, "charts", file) : path.join(dir, "charts", "en", file);
}

export const ANALYSES = {
  pt: {
    archive: "Análises",
    listTitle: "Análises",
    listDek:
      "Uma vez por semana, um tema em debate público analisado a fundo, com projecções oficiais, estatísticas, investigação publicada e modelos próprios. Da mais recente para a mais antiga.",
    feed: "Subscrever por RSS",
    empty: "Ainda não foi publicada nenhuma análise.",
    all: "Todas as análises",
    kicker: "Análise",
    read: "Ler a análise",
    older: "Anterior",
    newer: "Seguinte",
    pager: "Outras análises",
    sources: "Fontes",
    credit:
      "Análise escrita com apoio de um modelo de IA; os números foram verificados contra os dados e as fontes antes da publicação.",
    feedTitle: "Maré · Análises",
    feedDesc: "As análises semanais da Maré sobre a economia portuguesa: um tema em debate público, analisado a fundo.",
    feedLang: "pt-PT",
  },
  en: {
    archive: "Analyses",
    listTitle: "Analyses",
    listDek:
      "Once a week, an issue in public debate analysed in depth, with official projections, statistics, published research and models of its own. Newest first.",
    feed: "Subscribe by RSS",
    empty: "No analysis has been published yet.",
    all: "All analyses",
    kicker: "Analysis",
    read: "Read the analysis",
    older: "Older",
    newer: "Newer",
    pager: "More analyses",
    sources: "Sources",
    credit:
      "Analysis written with the help of an AI model; its figures were checked against the data and the sources before publication.",
    feedTitle: "Maré · Analyses",
    feedDesc: "Maré's weekly analyses of the Portuguese economy: an issue in public debate, analysed in depth.",
    feedLang: "en-GB",
  },
} satisfies Record<Lang, unknown>;

// ------------------------------------------------------------------ Markdown

// GFM without footnotes (their markers stay text) and without front matter;
// straight quotes become curly ones, as in Astro's own Markdown.
const FEATURES = { gfm: { footnotes: false }, frontmatter: false, smartPunctuation: true } as const;

/** The elements a piece may contain, each with the attributes kept from the
 *  parse (others are dropped); any other element stops the build. The title's
 *  h1 is taken out first. */
const ALLOWED: Record<string, string[]> = {
  p: [],
  h2: [],
  h3: [],
  h4: [],
  h5: [],
  h6: [],
  ul: [],
  ol: ["start"],
  li: [],
  em: [],
  strong: [],
  del: [],
  code: [],
  pre: [],
  blockquote: [],
  hr: [],
  br: [],
  a: ["href", "title"],
  img: ["src", "alt"],
  table: [],
  thead: [],
  tbody: [],
  tr: [],
  th: ["align"],
  td: ["align"],
};

interface HNode {
  type: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: HNode[];
  value?: string;
  position?: { start: { line: number } };
}

const el = (tagName: string, properties: Record<string, unknown>, children: HNode[]): HNode => ({
  type: "element",
  tagName,
  properties,
  children,
});

const textOf = (n: HNode): string => (n.type === "text" ? (n.value ?? "") : (n.children ?? []).map(textOf).join(""));
const blank = (n: HNode) => n.type === "text" && !(n.value ?? "").trim();

/** A PNG's pixel size, from its header. */
function pngSize(file: string): { width: number; height: number } {
  const b = fs.readFileSync(file);
  const sig = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
  if (b.length < 24 || sig.some((x, i) => b[i] !== x) || b.toString("latin1", 12, 16) !== "IHDR")
    fail(file, "is not a PNG file");
  return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
}

function httpsUrl(v: unknown, where: string): string {
  const s = typeof v === "string" ? v : "";
  let u: URL | null = null;
  try {
    u = new URL(s);
  } catch {
    u = null;
  }
  if (!u || u.protocol !== "https:" || !u.hostname) fail(where, `a link must be an https URL, not ${JSON.stringify(s)}`);
  return s;
}

/**
 * A piece's Markdown as HTML, without its "# " title line, which must come
 * first (the page shows meta.json's title). Images must be the piece's charts,
 * listed in meta.json. A scene, charts/<name>.json in both languages, stands
 * alone in its paragraph and becomes the chart itself (lib/scene.ts writes it,
 * escaping every text). An image, charts/<file>.png in Portuguese and
 * charts/en/<file>.png in English, points to where the site serves it, with its
 * pixel size, and one standing alone becomes a framed figure that links to the
 * full-size image. The piece's own links must be https and open in a new tab, as
 * the briefing's sources do. The last section headed "Fontes" / "Sources" is
 * wrapped in <section class="p-sources">, to be set smaller.
 */
function renderPiece(src: string, file: string, lang: Lang, slug: string, charts: string[], dir: string, scenes: Record<string, Scene>): string {
  const prefix = lang === "pt" ? "charts/" : "charts/en/";
  const SLOT = (name: string) => `<figure class="scene-slot" data-scene="${name}"></figure>`;
  const placed = new Set<string>();
  const at = (n: HNode) => (n.position ? `${file}, line ${n.position.start.line}` : file);
  const tree = markdownToHast(src, { features: FEATURES }) as unknown as HNode;
  const top = tree.children ?? [];
  const first = top.find((n) => !blank(n));
  if (!first || first.type !== "element" || first.tagName !== "h1") fail(file, 'must begin with a "# " title line');

  function build(n: HNode): HNode {
    if (n.type === "text") return { type: "text", value: n.value ?? "" };
    if (n.type === "raw") fail(at(n), `raw HTML is not allowed: ${JSON.stringify((n.value ?? "").slice(0, 80))}`);
    if (n.type !== "element") fail(at(n), `a ${n.type} node is not allowed`);
    const tag = n.tagName!;
    if (tag === "h1") fail(at(n), 'a piece has one "# " heading, its title line, which comes first');
    const keep = ALLOWED[tag];
    if (!keep)
      fail(at(n), `<${tag}> is not allowed: a piece holds paragraphs, headings, lists, links, emphasis, quotes, tables and its charts`);
    const props: Record<string, unknown> = {};
    for (const k of keep) if (n.properties?.[k] !== undefined) props[k] = n.properties[k];
    if (tag === "a") {
      props.href = httpsUrl(props.href, at(n));
      props.rel = ["noopener", "nofollow"];
      props.target = "_blank";
    }
    if (tag === "img" && typeof props.src === "string" && props.src.endsWith(".json"))
      fail(at(n), `the chart ${props.src} must stand alone in its paragraph`);
    if (tag === "img") {
      const s = typeof props.src === "string" ? props.src : "";
      const name = s.slice(prefix.length);
      if (!s.startsWith(prefix) || !CHART.test(name))
        fail(at(n), `an image must be ${prefix}<file>.png, one of the piece's charts, not ${JSON.stringify(s)}`);
      if (!charts.includes(name)) fail(at(n), `${prefix}${name} is not among meta.json's charts`);
      const { width, height } = pngSize(chartSource(dir, lang, name));
      Object.assign(props, { src: `${base}${chartPath(lang, slug, name)}`, width, height, loading: "lazy", decoding: "async" });
    }
    // A scene standing alone in its paragraph: a slot, filled with the chart below.
    if (tag === "p") {
      const real = (n.children ?? []).filter((k) => !blank(k));
      const src = real.length === 1 && real[0].tagName === "img" ? real[0].properties?.src : undefined;
      if (typeof src === "string" && src.endsWith(".json")) {
        const name = src.startsWith("charts/") ? src.slice("charts/".length) : "";
        if (!SCENE.test(name)) fail(at(n), `a native chart must be charts/<name>.json, not ${JSON.stringify(src)}`);
        if (!charts.includes(name)) fail(at(n), `charts/${name} is not among meta.json's charts`);
        placed.add(name);
        return el("figure", { className: ["scene-slot"], dataScene: name.slice(0, -".json".length) }, []);
      }
    }
    const kids = (n.children ?? []).map(build);
    const solid = kids.filter((k) => !blank(k));
    // A chart standing alone: framed, and a link to the full-size PNG, which a phone can zoom.
    if (tag === "p" && solid.length === 1 && solid[0].tagName === "img") {
      const src = solid[0].properties!.src as string;
      return el("figure", { className: ["chart"] }, [el("a", { href: src }, solid)]);
    }
    return el(tag, props, kids);
  }

  const body = top.slice(top.indexOf(first) + 1).map(build);
  const label = ANALYSES[lang].sources;
  let i = body.length - 1;
  while (i >= 0 && !(body[i].tagName === "h2" && textOf(body[i]).trim() === label)) i--;
  const out = i < 0 ? body : [...body.slice(0, i), el("section", { className: ["p-sources"] }, body.slice(i))];
  let html = hastToHtml({ type: "root", children: out } as never);
  for (const name of placed) {
    const id = name.slice(0, -".json".length);
    const slot = SLOT(id);
    if (!html.includes(slot)) fail(file, `the chart ${name} lost its place in the rendered HTML`);
    html = html.split(slot).join(sceneHTML(scenes[id], lang, id, baseMap));
  }
  return html;
}

// ------------------------------------------------------------------ reading

function calendarDate(v: unknown, where: string): string {
  const s = str(v, where);
  const day = Date.parse(`${s}T00:00:00Z`);
  if (!ISO_DATE.test(s) || Number.isNaN(day) || new Date(day).toISOString().slice(0, 10) !== s)
    fail(where, `${JSON.stringify(s)} is not a calendar date (YYYY-MM-DD)`);
  return s;
}

/** Check one piece's folder and render both languages. */
function readAnalysis(dir: string, name: string): Analysis {
  const metaFile = path.join(dir, "meta.json");
  if (!fs.existsSync(metaFile)) fail(metaFile, "is missing");
  let raw: unknown;
  try {
    raw = JSON.parse(fs.readFileSync(metaFile, "utf8"));
  } catch (e) {
    fail(metaFile, `not valid JSON (${(e as Error).message})`);
  }
  const m = obj(raw, metaFile);
  const slug = str(m.slug, `${metaFile}: slug`);
  if (slug !== name) fail(metaFile, `slug ${JSON.stringify(slug)} does not match the folder's name`);
  const date = calendarDate(m.date, `${metaFile}: date`);
  let published = "";
  if (m.published !== undefined) {
    published = str(m.published, `${metaFile}: published`);
    const t = Date.parse(published);
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$/.test(published) || Number.isNaN(t))
      fail(metaFile, `published ${JSON.stringify(published)} is not a time like 2026-12-02T20:04:31+00:00`);
    published = new Date(t).toISOString();
  }
  const title = perLang(m.title, `${metaFile}: title`);
  const dek = perLang(m.dek, `${metaFile}: dek`);
  const charts = arr(m.charts, `${metaFile}: charts`).map((c, i) => {
    const s = str(c, `${metaFile}: charts[${i}]`);
    if (!CHART.test(s) && !SCENE.test(s)) fail(metaFile, `charts[${i}] ${JSON.stringify(s)} must be a file name ending in .json or .png`);
    return s;
  });
  if (new Set(charts).size !== charts.length) fail(metaFile, "charts lists a file twice");
  const scenes: Record<string, Scene> = {};
  for (const c of charts) {
    if (SCENE.test(c)) {
      const f = path.join(dir, "charts", c);
      if (!fs.existsSync(f)) fail(f, "is missing (listed in meta.json's charts)");
      let raw: unknown;
      try {
        raw = JSON.parse(fs.readFileSync(f, "utf8"));
      } catch (e) {
        fail(f, `not valid JSON (${(e as Error).message})`);
      }
      try {
        scenes[c.slice(0, -".json".length)] = parseScene(raw, f, baseMap);
      } catch (e) {
        if (e instanceof SceneError) fail(f, e.message);
        throw e;
      }
      continue;
    }
    for (const l of LANGS) {
      const f = chartSource(dir, l, c);
      if (!fs.existsSync(f)) fail(f, "is missing (listed in meta.json's charts)");
      pngSize(f);
    }
  }
  const html = {} as Record<Lang, string>;
  for (const l of LANGS) {
    const f = path.join(dir, `piece.${l}.md`);
    if (!fs.existsSync(f)) fail(f, "is missing");
    html[l] = renderPiece(fs.readFileSync(f, "utf8"), f, l, slug, charts, dir, scenes);
  }
  return { slug, date, published, title, dek, charts, scenes, html, dir };
}

let cache: Analysis[] | null = null;

/** Every published analysis, newest first. A malformed one stops the build. */
export function allAnalyses(): Analysis[] {
  if (cache) return cache;
  const dir = path.join(load().dir, "analyses");
  // Before the first analysis is published the folder does not exist; the
  // archive then renders empty and the front page leads with the briefing.
  if (!fs.existsSync(dir)) return (cache = []);
  const out: Analysis[] = [];
  for (const name of fs.readdirSync(dir)) {
    const d = path.join(dir, name);
    if (!fs.statSync(d).isDirectory()) continue;
    if (!SLUG.test(name)) throw new Malformed(`${d}: a piece's folder name must be lower-case letters, digits and hyphens`);
    out.push(readAnalysis(d, name));
  }
  // Newest first: by day, then, for two of one day, by the time each was first published.
  return (cache = out.sort((a, b) => b.date.localeCompare(a.date) || b.published.localeCompare(a.published) || a.slug.localeCompare(b.slug)));
}

/** The piece pages' static paths, each with the analyses either side (newest first:
 *  the newer is the one before, the older the one after). */
export function pieceRoutes() {
  const all = allAnalyses();
  return all.map((a, i) => ({
    params: { slug: a.slug },
    props: { a, newer: i > 0 ? all[i - 1] : null, older: i < all.length - 1 ? all[i + 1] : null },
  }));
}

/** The image charts' static paths in one language: <list>/<slug>/charts/<file>.png (scenes are drawn in the page). */
export function chartRoutes(lang: Lang) {
  return allAnalyses().flatMap((a) =>
    a.charts
      .filter((c) => CHART.test(c))
      .map((c) => ({ params: { slug: a.slug, file: c.slice(0, -".png".length) }, props: { src: chartSource(a.dir, lang, c) } })),
  );
}

/** A chart's bytes, copied unchanged from the data branch. */
export function chartResponse(src: string): Response {
  return new Response(fs.readFileSync(src), { headers: { "Content-Type": "image/png" } });
}

/** How many days after its date the newest analysis leads the front page. */
export const LEAD_DAYS = 7;

/** The newest analysis if its date is at most LEAD_DAYS calendar days (in Lisbon) before `now`. */
export function latestAnalysis(now: Date): Analysis | null {
  const a = allAnalyses()[0];
  if (!a) return null;
  const day = (d: string) => Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10)) / 86400e3;
  return day(lisbonDay(now)) - day(a.date) <= LEAD_DAYS ? a : null;
}

// ------------------------------------------------------------------ RSS

/**
 * The RSS 2.0 feed of the latest analyses in one language, written as the
 * briefings' feed is (lib/briefings.ts rssFeed): an item's description is its
 * standfirst, HTML-escaped and then escaped again for XML. An item is dated at
 * noon UTC on its day, as meta.json gives no time.
 */
export function analysisFeed(lang: Lang, site: URL | undefined): string {
  if (!site) throw new Error("astro.config.mjs must set `site`: the feed needs absolute links");
  const S = ANALYSES[lang];
  const abs = (p: string) => new URL(`${base}${p}`, site).href;
  const items = allAnalyses().slice(0, FEED_ITEMS);
  const x = xmlEscape;
  const rfc822 = (d: string) => new Date(`${d}T12:00:00Z`).toUTCString();
  const body = items.map((a) => {
    const link = abs(piecePath(lang, a.slug));
    return [
      "    <item>",
      `      <title>${x(a.title[lang])}</title>`,
      `      <link>${x(link)}</link>`,
      `      <guid isPermaLink="true">${x(link)}</guid>`,
      `      <pubDate>${rfc822(a.date)}</pubDate>`,
      `      <description>${x(`<p>${htmlEscape(a.dek[lang])}</p>`)}</description>`,
      "    </item>",
    ].join("\n");
  });
  const latest = items[0] ? `\n    <lastBuildDate>${rfc822(items[0].date)}</lastBuildDate>` : "";
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
    "  <channel>",
    `    <title>${x(S.feedTitle)}</title>`,
    `    <link>${x(abs(APATHS.list[lang]))}</link>`,
    `    <description>${x(S.feedDesc)}</description>`,
    `    <language>${S.feedLang}</language>`,
    `    <atom:link href="${x(abs(APATHS.feed[lang]))}" rel="self" type="application/rss+xml" />${latest}`,
    ...body,
    "  </channel>",
    "</rss>",
    "",
  ].join("\n");
}
