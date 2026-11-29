// Which comparator countries a chart names, on the series with crossings = true
// in tracking.toml (lib/chartdata.ts); every country is a faint line, and a
// named one is drawn darker and labelled. A country is named when it has a
// story with Portugal: it changed places with Portugal over the chart's window, above it in the first
// year and below it in the last (or the reverse), comparing one-year averages,
// with both gaps at least TAU cross-country standard deviations.
//
// Only for series whose countries keep their places: at least PERSISTENCE of
// the window's variance lies between the countries' means. Where countries swap
// places every few months (inflation, growth, yields) a swap says little, and
// no country is named. At most MAX countries, the largest swings first.
//
// Tested on the data to November 2026 and on the same data cut at five earlier
// dates back to December 2024: it named Sweden, Finland and Denmark on
// unemployment, Spain on debt, Lithuania, Czechia and Slovenia on GDP per head,
// Romania, Estonia and Lithuania on productivity and Sweden on petrol, and the
// picks moved by at most one country between cuts. A stricter TAU (0.25 or 0.5)
// dropped Spain on debt, where Greece inflates the spread; a PERSISTENCE of 0.5
// added vacancy rates, whose picks changed between cuts.
import { t } from "./calc";
import type { Freq, Obs } from "./data";

const TAU = 0.1;
const PERSISTENCE = 0.6;
const MAX = 3;

export interface Named {
  geo: string;
  /** Where the country now stands against Portugal. */
  now: "above" | "below";
}

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
const sd = (xs: number[]) => {
  const m = mean(xs);
  return Math.sqrt(mean(xs.map((x) => (x - m) ** 2)));
};

/**
 * The countries to name over the last `years` of `pt`. `pt` is Portugal in the
 * comparators' own source; `others` are the comparator countries without the
 * euro area, all as charted.
 */
export function namedCountries(pt: Obs[], others: [string, Obs[]][], freq: Freq, years: number): { named: Named[]; since: number } {
  if (pt.length < 2) return { named: [], since: 0 };
  const tEnd = t(pt[pt.length - 1][0], freq);
  const t0 = Math.max(tEnd - years, t(pt[0][0], freq));
  const since = Math.floor(t0);
  // One year at each end of the window; a single value for annual series.
  const span = freq === "A" ? 0.99 : 1;
  const ends = (obs: Obs[]): [number, number] | null => {
    const w = obs.map(([p, v]) => [t(p, freq), v] as [number, number]).filter(([x]) => x >= t0 - 1e-9 && x <= tEnd + 1e-9);
    const a = w.filter(([x]) => x < t0 + span).map(([, v]) => v);
    const b = w.filter(([x]) => x > tEnd - span).map(([, v]) => v);
    return a.length && b.length ? [mean(a), mean(b)] : null;
  };

  const inWin = others
    .map(([g, obs]) => [g, obs.filter(([p]) => t(p, freq) >= t0 - 1e-9 && t(p, freq) <= tEnd + 1e-9).map((o) => o[1])] as [string, number[]])
    .filter(([, xs]) => xs.length > 1);
  if (inWin.length < 5) return { named: [], since };
  const all = inWin.flatMap(([, xs]) => xs);
  const mu = mean(all);
  const total = all.reduce((a, x) => a + (x - mu) ** 2, 0);
  const between = inWin.reduce((a, [, xs]) => a + xs.length * (mean(xs) - mu) ** 2, 0);
  if (!total || between / total < PERSISTENCE) return { named: [], since };

  const p = ends(pt);
  if (!p) return { named: [], since };
  const e = others.map(([g, obs]) => [g, ends(obs)] as const).filter((x): x is readonly [string, [number, number]] => x[1] !== null);
  const sdStart = sd(e.map(([, x]) => x[0]));
  const sdEnd = sd(e.map(([, x]) => x[1]));
  const picks = e
    .map(([g, [s, z]]) => ({ g, gs: s - p[0], ge: z - p[1] }))
    .filter(({ gs, ge }) => gs * ge < 0 && Math.abs(gs) >= TAU * sdStart && Math.abs(ge) >= TAU * sdEnd)
    .sort((a, b) => Math.abs(b.ge - b.gs) - Math.abs(a.ge - a.gs))
    .slice(0, MAX);
  return { named: picks.map(({ g, ge }) => ({ geo: g, now: ge > 0 ? "above" : "below" })), since };
}
