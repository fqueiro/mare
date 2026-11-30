// Sentences written by rule from the numbers. They state only what the data
// show (the latest value, its direction, how long since it was this high or
// low), so they cannot misstate a figure. Each comes as a short headline and a
// standfirst, in parts, so the page can animate the figures inside them.
import { comparable, extremeSince, figure, yoy } from "./calc";
import type { Freq, Lang, Obs, Series } from "./data";
import { period, withUnit } from "./format";

export type Part = { t: string } | { n: number; unit: string; digits: number; sign?: boolean };
export interface Story {
  head: Part[];
  dek: Part[];
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** A period with the preposition it takes: "no 2.º trimestre de 2026", "a 18 de
 *  Novembro de 2026", "em Outubro de 2026"; "on 18 November 2026", "in Q2 2026". */
function at(p: string, freq: Freq, lang: Lang): string {
  const w = period(p, freq, lang);
  if (lang === "pt") return freq === "Q" || freq === "S" ? `no ${w}` : freq === "D" || freq === "W" ? `a ${w}` : `em ${w}`;
  return freq === "D" || freq === "W" ? `on ${w}` : `in ${w}`;
}

/** "desde o 4.º trimestre de 2009", "desde Setembro de 2025"; "since Q4 2009". */
function since(p: string, freq: Freq, lang: Lang): string {
  const w = period(p, freq, lang);
  return lang === "pt" ? (freq === "Q" || freq === "S" ? `desde o ${w}` : `desde ${w}`) : `since ${w}`;
}

function say(s: Series, lang: Lang): string {
  const sy = (s as any).say as Record<Lang, string> | undefined;
  if (sy?.[lang]) return sy[lang];
  return lang === "pt" ? s.name.pt.toLowerCase() : s.name.en.toLowerCase();
}

/** "The highest since March 2023.", when the run back is at least a year long. */
function extreme(s: Series, obs: Obs[], lang: Lang, kind: "value" | "pace"): string {
  const minRun = { D: 250, W: 52, M: 12, Q: 4, S: 2, A: 3 }[s.freq];
  if (obs.length < 2) return "";
  const last = obs[obs.length - 1][1];
  const prev = obs[obs.length - 2][1];
  const dir = last >= prev ? 1 : -1;
  const from = extremeSince(obs, dir);
  if (!from) return "";
  const idx = from === "start" ? -1 : obs.findIndex((o) => o[0] === from);
  if (obs.length - 1 - idx < minRun) return "";
  const word =
    lang === "pt"
      ? kind === "value"
        ? dir > 0 ? "O valor mais alto" : "O valor mais baixo"
        : dir > 0 ? "O ritmo mais forte" : "O ritmo mais fraco"
      : kind === "value"
        ? dir > 0 ? "The highest" : "The lowest"
        : dir > 0 ? "The fastest pace" : "The slowest pace";
  if (from === "start") {
    const first = period(obs[0][0], s.freq, lang);
    const art = s.freq === "Q" || s.freq === "S" ? "o " : "";
    return lang === "pt" ? ` ${word} desde pelo menos ${art}${first}.` : ` ${word} since at least ${first}.`;
  }
  return ` ${word} ${since(from, s.freq, lang)}.`;
}

export function story(s: Series, lang: Lang): Story | null {
  const f = figure(s);
  const pt = comparable(s);
  if (!f || pt.length < 2) return null;
  const subject = cap(say(s, lang));
  const when = period(f.period, s.freq, lang);
  // Market rates read as closes with the change since January; other daily or
  // weekly series (fuel, power, activity indicators) as rises and falls.
  const daily = (s.freq === "D" || s.freq === "W") && s.section === "markets";
  const fig: Part = { n: f.value, unit: f.unit, digits: f.digits };

  if (s.show === "yoy") {
    const ys = yoy(pt, s.freq);
    const level = pt[pt.length - 1][1];
    const up = f.value >= 0;
    const abs: Part = { n: Math.abs(f.value), unit: "pct", digits: 1 };
    // The level beside the rate: rents in €/m² to the cent, indices to a tenth.
    const ld = s.unit === "eur_m2" && Math.abs(level) < 100 ? 2 : s.unit === "index" ? 1 : 0;
    return lang === "pt"
      ? {
          head: [{ t: `${subject} ${up ? "subiu" : "desceu"} ` }, abs, { t: " num ano" }],
          dek: [{ t: `${cap(when)}: ` }, { n: level, unit: s.unit, digits: ld }, { t: `.${extreme(s, ys, lang, "pace")}` }],
        }
      : {
          head: [{ t: `${subject} ${up ? "rose" : "fell"} ` }, abs, { t: " in a year" }],
          dek: [{ t: `${when}: ` }, { n: level, unit: s.unit, digits: ld }, { t: `.${extreme(s, ys, lang, "pace")}` }],
        };
  }

  if (daily) {
    const ytd = f.deltas.find((d) => d.basis === "ytd");
    const head: Part[] = lang === "pt" ? [{ t: `${subject} fechou em ` }, fig] : [{ t: `${subject} closed at ` }, fig];
    const dek: Part[] = [{ t: cap(at(f.period, s.freq, lang)) }];
    if (ytd) {
      // Rates move in basis points, an index in %.
      dek.push({ t: ", " }, { n: ytd.value, unit: ytd.unit, digits: ytd.unit === "bp" ? 0 : 1, sign: true });
      dek.push({ t: lang === "pt" ? " desde o início do ano." : " since the start of the year." });
    } else dek.push({ t: "." });
    return { head, dek };
  }

  if (s.show === "ytd") {
    // A running total for the year compares only with the same point a year
    // earlier, and has no highs or lows: each January starts again from zero.
    const yd = f.deltas.find((d) => d.basis === "year");
    const dek: Part[] = [{ t: lang === "pt" ? cap(when) : when }];
    if (yd) {
      const py = String(+f.period.slice(0, 4) - 1) + f.period.slice(4);
      dek.push({ t: lang === "pt" ? ", face a " : ", against " }, { n: f.value - yd.value, unit: s.unit, digits: f.digits });
      dek.push({ t: ` ${at(py, s.freq, lang)}.` });
    } else dek.push({ t: "." });
    return { head: [{ t: `${subject}: ` }, fig], dek };
  }

  const [pp, pv] = pt[pt.length - 2];
  const prevAt = at(pp, s.freq, lang);
  const diff = f.value - pv;
  const ext = extreme(s, pt, lang, "value");
  const prev: Part = { n: pv, unit: s.unit, digits: f.digits };
  if (Math.abs(diff) < 0.5 * 10 ** -f.digits) {  // the same at the precision shown
    return lang === "pt"
      ? { head: [{ t: `${subject} manteve-se em ` }, fig], dek: [{ t: `${cap(when)}, o mesmo que ${prevAt}.${ext}` }] }
      : { head: [{ t: `${subject} held at ` }, fig], dek: [{ t: `${when}, the same as ${prevAt}.${ext}` }] };
  }
  const up = diff > 0;
  return lang === "pt"
    ? {
        head: [{ t: `${subject} ${up ? "subiu" : "desceu"} para ` }, fig],
        dek: [{ t: `${cap(when)}, face a ` }, prev, { t: ` ${prevAt}.${ext}` }],
      }
    : {
        head: [{ t: `${subject} ${up ? "rose" : "fell"} to ` }, fig],
        dek: [{ t: `${when}, from ` }, prev, { t: ` ${prevAt}.${ext}` }],
      };
}

export function partText(p: Part, lang: Lang): string {
  return "t" in p ? p.t : withUnit(p.n, p.unit, lang, p.digits, p.sign);
}

/**
 * Split briefing text into plain runs and figures, so figures can be animated.
 * A figure is a number with a decimal part or a unit (%, p.p., pp, p.b., bp, €);
 * bare integers such as years stay text.
 */
export function figureRuns(text: string): ({ t: string } | { fig: string })[] {
  const re = /[+−-]?(?:€\s?)?\d+(?:[.,  ]\d{3})*(?:[.,]\d+)?(?:\s?(?:%|p\.p\.|pp|p\.b\.|bp|€))?/g;
  const out: ({ t: string } | { fig: string })[] = [];
  let last = 0;
  for (const m of text.matchAll(re)) {
    const s = m[0];
    const isFig = /[%€]|p\.p\.|pp|p\.b\.|bp|\d[.,]\d/.test(s);
    if (!isFig) continue;
    if (m.index! > last) out.push({ t: text.slice(last, m.index) });
    out.push({ fig: s });
    last = m.index! + s.length;
  }
  if (last < text.length) out.push({ t: text.slice(last) });
  return out;
}

export function storyText(st: Story, lang: Lang): string {
  return [...st.head.map((p) => partText(p, lang)), ". ", ...st.dek.map((p) => partText(p, lang))].join("");
}
