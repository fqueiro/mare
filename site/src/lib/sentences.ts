// Sentences written by rule from the numbers. They state only what the data
// show (the latest value, its direction, how long since it was this high or
// low), so they cannot misstate a figure. Each comes as a short headline and a
// standfirst, in parts, so the page can animate the figures inside them.
import { extremeSince, figure, yoy } from "./calc";
import type { Lang, Obs, Series } from "./data";
import { period, withUnit } from "./format";

export type Part = { t: string } | { n: number; unit: string; digits: number; sign?: boolean };
export interface Story {
  head: Part[];
  dek: Part[];
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function say(s: Series, lang: Lang): string {
  const sy = (s as any).say as Record<Lang, string> | undefined;
  if (sy?.[lang]) return sy[lang];
  return lang === "pt" ? s.name.pt.toLowerCase() : s.name.en.toLowerCase();
}

/** "The highest since March 2023.", when the run back is at least a year long. */
function extreme(s: Series, obs: Obs[], lang: Lang, kind: "value" | "pace"): string {
  const minRun = { D: 250, W: 52, M: 12, Q: 4, A: 3 }[s.freq];
  if (obs.length < 2) return "";
  const last = obs[obs.length - 1][1];
  const prev = obs[obs.length - 2][1];
  const dir = last >= prev ? 1 : -1;
  const since = extremeSince(obs, dir);
  if (!since) return "";
  const idx = since === "start" ? -1 : obs.findIndex((o) => o[0] === since);
  if (obs.length - 1 - idx < minRun) return "";
  const word =
    lang === "pt"
      ? kind === "value"
        ? dir > 0 ? "O valor mais alto" : "O valor mais baixo"
        : dir > 0 ? "O ritmo mais forte" : "O ritmo mais fraco"
      : kind === "value"
        ? dir > 0 ? "The highest" : "The lowest"
        : dir > 0 ? "The fastest pace" : "The slowest pace";
  if (since === "start") {
    const first = period(obs[0][0], s.freq, lang);
    return lang === "pt" ? ` ${word} desde pelo menos ${first}.` : ` ${word} since at least ${first}.`;
  }
  return lang === "pt" ? ` ${word} desde ${period(since, s.freq, lang)}.` : ` ${word} since ${period(since, s.freq, lang)}.`;
}

export function story(s: Series, lang: Lang): Story | null {
  const f = figure(s);
  const pt = s.values.PT ?? [];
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
    return lang === "pt"
      ? {
          head: [{ t: `${subject} ${up ? "subiu" : "desceu"} ` }, abs, { t: " num ano" }],
          dek: [{ t: `${cap(when)}: ` }, { n: level, unit: s.unit, digits: 0 }, { t: `.${extreme(s, ys, lang, "pace")}` }],
        }
      : {
          head: [{ t: `${subject} ${up ? "rose" : "fell"} ` }, abs, { t: " in a year" }],
          dek: [{ t: `${when}: ` }, { n: level, unit: s.unit, digits: 0 }, { t: `.${extreme(s, ys, lang, "pace")}` }],
        };
  }

  if (daily) {
    const ytd = f.deltas.find((d) => d.basis === "ytd");
    const head: Part[] = lang === "pt" ? [{ t: `${subject} fechou em ` }, fig] : [{ t: `${subject} closed at ` }, fig];
    const dek: Part[] = [{ t: lang === "pt" ? `A ${when}` : `On ${when}` }];
    if (ytd) {
      dek.push({ t: ", " }, { n: ytd.value, unit: "bp", digits: 0, sign: true });
      dek.push({ t: lang === "pt" ? " desde o início do ano." : " since the start of the year." });
    } else dek.push({ t: "." });
    return { head, dek };
  }

  const [pp, pv] = pt[pt.length - 2];
  const prevWhen = period(pp, s.freq, lang);
  const diff = f.value - pv;
  const ext = extreme(s, pt, lang, "value");
  const prev: Part = { n: pv, unit: s.unit, digits: f.digits };
  if (Math.abs(diff) < 0.5 * 10 ** -f.digits) {  // the same at the precision shown
    return lang === "pt"
      ? { head: [{ t: `${subject} manteve-se em ` }, fig], dek: [{ t: `${cap(when)}, o mesmo que em ${prevWhen}.${ext}` }] }
      : { head: [{ t: `${subject} held at ` }, fig], dek: [{ t: `${when}, the same as in ${prevWhen}.${ext}` }] };
  }
  const up = diff > 0;
  return lang === "pt"
    ? {
        head: [{ t: `${subject} ${up ? "subiu" : "desceu"} para ` }, fig],
        dek: [{ t: `${cap(when)}, face a ` }, prev, { t: ` em ${prevWhen}.${ext}` }],
      }
    : {
        head: [{ t: `${subject} ${up ? "rose" : "fell"} to ` }, fig],
        dek: [{ t: `${when}, from ` }, prev, { t: ` in ${prevWhen}.${ext}` }],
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
