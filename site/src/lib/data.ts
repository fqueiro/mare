// Load tracking.toml (what is tracked) and the data branch (what was fetched).
// The data folder comes from MARE_DATA_DIR; the build stops if it is not set.
import fs from "node:fs";
import path from "node:path";
import { parse } from "smol-toml";

export type Lang = "pt" | "en";
export type Obs = [string, number];
export type Freq = "D" | "W" | "M" | "Q" | "S" | "A";
export type State = "ok" | "overdue" | "error" | "missing";

/** A fixed reference value drawn on a series' chart (tracking.toml `refs`). */
export interface Ref {
  value: number;
  label: Record<Lang, string>;
}

/** A period marked on every chart that spans it (tracking.toml `[[event]]`): a band, or a line without `to`. */
export interface ChartEvent {
  id: string;
  from: string;
  to?: string;
  label: Record<Lang, string>;
  /** The months from `from` to this are left out of the default scale where they would stretch it. */
  off_scale_to?: string;
  /** The same end for charts of the change on a year earlier. */
  off_scale_to_yoy?: string;
}

export interface Status {
  state: State;
  last_period?: string;
  due?: string;
  changed_at?: string;
  message?: string;
  since?: string;
}

export interface Series {
  id: string;
  section: string;
  headline: boolean;
  compare: boolean;
  name: Record<Lang, string>;
  note: Record<Lang, string>;
  unit: string;
  show: "level" | "yoy" | "change" | "ytd";
  freq: Freq;
  lag: number;
  topics: string[];
  hide: boolean;
  peers?: string;
  refs: Ref[];
  explain?: Record<Lang, string>;
  /** What a number shown away from its chart is ("variação homóloga"); every series with a card has one. */
  measure: Record<Lang, string>;
  /** Decimals shown, where the unit's default does not suit. */
  digits?: number;
  /** Name the countries that changed places with Portugal (lib/named.ts), where that is the chart's point. */
  crossings?: boolean;
  /** The sub-heading the card sits under in a long section (tracking.toml `group`). */
  group?: string;
  /** A sentence under the chart, {id} filled with that series' latest value (lib/aside.ts). */
  aside?: Record<Lang, string>;
  /** Changes of definition (tracking.toml `breaks`): the chart draws a segment on
   *  each side, and no change is computed across one (lib/calc.ts comparable). */
  breaks?: { at: string; label: Record<Lang, string> }[];
  /** Series shown in turn in this card's place (tracking.toml `variants`), each
   *  labelled on its button by its own `tab`. */
  variants?: string[];
  tab?: Record<Lang, string>;
  source?: { name: string; url: string };
  values: Record<string, Obs[]>;
  status: Status;
}

export interface Question {
  id: string;
  ask: Record<Lang, string>;
  series: string[];
  note: Record<Lang, string>;
  /** A section that goes further, linked under the note. */
  see?: string;
}

/** news.json, written by mare.news: headlines and links only. */
export interface NewsItem {
  date: string;
  source: string;
  kind: "official" | "press";
  lang: Lang;
  title: string;
  url: string;
}

/** calendar.json, written by mare.calendar: releases in the coming weeks. */
export interface Release {
  date: string;
  time: string | null;
  source: string;
  title_pt: string;
  title_en: string;
  /** Set when the release is listed separately per language (INE). */
  lang?: Lang;
  /** The language the source gives no title in; that title is a copy of the other (Eurostat: "pt"). */
  lang_missing?: Lang;
}

/** briefings/<date>.json, written by the daily briefing and checked before publication. */
export interface Briefing {
  date: string;
  lead?: Record<Lang, { head: string; dek: string }> & { series?: string[] };
  topics: {
    id: string;
    title: Record<Lang, string>;
    body: Record<Lang, string>;
    series: string[];
    sources: { title: string; publisher: string; url: string }[];
  }[];
}

export interface Data {
  series: Series[];
  countries: Record<string, string[]>;
  groupOf: Record<string, string>;
  questions: Question[];
  events: ChartEvent[];
  dir: string;
}

let cache: Data | null = null;

export function load(): Data {
  if (cache) return cache;
  const root = path.resolve(process.cwd(), "..");
  const raw = parse(fs.readFileSync(path.join(root, "tracking.toml"), "utf8")) as any;
  const dir = process.env.MARE_DATA_DIR;
  if (!dir) throw new Error("MARE_DATA_DIR is not set: point it at a checkout of the data branch");
  const statusPath = path.join(dir, "status.json");
  if (!fs.existsSync(statusPath)) throw new Error(`${statusPath} is missing`);
  const status = JSON.parse(fs.readFileSync(statusPath, "utf8"));
  const series: Series[] = raw.series.map((s: any) => {
    const file = path.join(dir, "series", `${s.id}.json`);
    const doc = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf8")) : null;
    if (!s.hide && !(s.measure?.pt && s.measure?.en)) throw new Error(`series ${s.id} has a card but no measure in tracking.toml`);
    // A series Maré builds day by day (tracking.toml `min_obs`) shows its card
    // once it has that many observations.
    const young = s.min_obs ? (doc?.values?.PT?.length ?? 0) < s.min_obs : false;
    return {
      ...s,
      headline: Boolean(s.headline),
      compare: Boolean(s.compare),
      hide: Boolean(s.hide) || young,
      topics: s.topics ?? [],
      refs: s.refs ?? [],
      source: doc?.meta.source,
      values: doc?.values ?? {},
      status: status[s.id] ?? { state: "missing" },
    };
  });
  const groupOf: Record<string, string> = {};
  for (const [g, list] of Object.entries(raw.countries as Record<string, string[]>)) {
    for (const c of list) groupOf[c] = g;
  }
  cache = { series, countries: raw.countries, groupOf, questions: raw.question ?? [], events: raw.event ?? [], dir };
  return cache;
}

/** The comparator lines a series' chart draws: its own, or those of its peers series. */
export function comparators(s: Series, d: Data): [string, Obs[]][] {
  const src = s.peers ? d.series.find((x) => x.id === s.peers) : s.compare ? s : null;
  if (!src) return [];
  return Object.entries(src.values).filter(([g]) => g !== "PT");
}

/**
 * What a reader is told about a series' state. A failed fetch matters to them
 * only once the value is late: until the next value's due date, a series whose
 * last fetch failed still shows its current value as current (the failure is
 * in status.json, for the owner's daily health check). Without any data it is missing.
 */
export function shownState(s: Series, now: Date): "ok" | "overdue" | "missing" {
  const st = s.status.state;
  if (!(s.values.PT ?? []).length || st === "missing") return "missing";
  if (st === "ok") return "ok";
  if (st === "overdue") return "overdue";
  const today = now.toISOString().slice(0, 10);
  return s.status.due && s.status.due >= today ? "ok" : "overdue";
}

/** The series that get a card of their own. */
export function shown(d: Data): Series[] {
  return d.series.filter((s) => !s.hide);
}

export function readTOML<T>(rel: string): T | null {
  const file = path.join(load().dir, rel);
  return fs.existsSync(file) ? (parse(fs.readFileSync(file, "utf8")) as T) : null;
}

export function readJSON<T>(rel: string): T | null {
  const file = path.join(load().dir, rel);
  return fs.existsSync(file) ? (JSON.parse(fs.readFileSync(file, "utf8")) as T) : null;
}

/**
 * Headlines for a page: the press as it is (Portuguese only), and official
 * sources in the page's language where the source publishes in both.
 */
// Press headlines are kept when they touch the economy: a word from any series'
// topics in tracking.toml, or one of these.
const ECONOMY = [
  "economia", "económic", "PIB", "inflação", "preços", "juros", "BCE", "Banco de Portugal", "orçament", "OE",
  "impost", "IRS", "IVA", "IRC", "salári", "emprego", "desemprego", "exportaç", "importaç", "turismo",
  "habitação", "casas", "rendas", "crédito", "banco", "dívida", "défice", "excedente", "rating", "Euribor",
  "energia", "electricidade", "eletricidade", "combustíve", "gasóleo", "gasolina", "bolsa", "PSI", "empresas",
  "investimento", "PRR", "Finanças", "Eurostat", "INE", "consumo", "greve", "pensões", "fundos europeus",
  "rendimento", "reforma", "despesa", "vendas", "transaç", "transacç", "trabalhador", "lucro", "receita",
  "mercado", "indústria", "comércio", "custo",
];

function economic(title: string, words: string[]): boolean {
  const fold = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const t = ` ${fold(title)} `;
  return words.some((w) => {
    const f = fold(w);
    // Short words (PIB, BCE, OE, IVA) must stand alone; longer ones may be stems.
    return f.length <= 4 ? new RegExp(`[^a-z0-9]${f}[^a-z0-9]`).test(t) : t.includes(f);
  });
}

export function newsFor(lang: Lang): NewsItem[] {
  const raw = readJSON<{ items: NewsItem[] } | NewsItem[]>("news.json");
  // Banco de Portugal's own press releases, read daily on the owner's machine.
  const local = readJSON<{ items: NewsItem[] }>("news_local.json")?.items ?? [];
  const words = [...ECONOMY, ...load().series.flatMap((s) => s.topics)];
  const items = [...(Array.isArray(raw) ? raw : (raw?.items ?? [])), ...local].filter(
    (n) => n.kind === "official" || economic(n.title, words),
  );
  const bilingual = new Set(
    items.filter((n) => n.kind === "official" && n.lang !== "pt").map((n) => n.source).filter((src) =>
      items.some((m) => m.source === src && m.lang === "pt"),
    ),
  );
  return items
    .filter((n) => !bilingual.has(n.source) || n.lang === lang)
    .sort((a, b) => b.date.localeCompare(a.date));
}

/** The newest briefing, if it is no more than `maxDays` old at build time. */
export function latestBriefing(now: Date, maxDays = 3): Briefing | null {
  const dir = path.join(load().dir, "briefings");
  if (!fs.existsSync(dir)) return null;
  const files = fs.readdirSync(dir).filter((f) => /^\d{4}-\d{2}-\d{2}\.json$/.test(f)).sort();
  if (!files.length) return null;
  const b = JSON.parse(fs.readFileSync(path.join(dir, files[files.length - 1]), "utf8")) as Briefing;
  const age = (now.getTime() - Date.parse(b.date + "T12:00:00Z")) / 86400e3;
  return age <= maxDays ? b : null;
}
