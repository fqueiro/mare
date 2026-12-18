// The figures the page leads with, computed from a series' observations.
import type { Freq, Obs, Series } from "./data";

export type DeltaUnit = string; // "pp", "bp", "pct", "pts", or the series' own unit for year-to-date totals
export interface Delta {
  value: number;
  unit: DeltaUnit;
  basis: "prev" | "year" | "ytd";
}
export interface Figure {
  value: number;
  unit: string; // the unit of `value`: the series' unit, or "pct" for a y/y change
  digits: number;
  period: string;
  deltas: Delta[];
  spark: Obs[];
}

// Units whose changes are in percentage points.
const RATE_UNITS = new Set(["pct", "pct_gdp", "pct_eu", "pp"]);

/** Numeric time in years, for positioning: '2026-10' -> 2026.79. */
export function t(p: string, freq: Freq): number {
  const y = +p.slice(0, 4);
  if (freq === "M") return y + (+p.slice(5, 7) - 0.5) / 12;
  if (freq === "Q") return y + (+p.slice(6) - 0.5) / 4;
  if (freq === "S") return y + (+p.slice(6) - 0.5) / 2;
  if (freq === "A") return y + 0.5;
  const d = new Date(p + "T00:00:00Z");
  const start = Date.UTC(y, 0, 1);
  return y + (d.getTime() - start) / (365.25 * 86400e3);
}

/** The observation a year before obs[i], or undefined. */
export function yearBefore(obs: Obs[], freq: Freq, i: number): Obs | undefined {
  const [p] = obs[i];
  if (freq === "M" || freq === "Q" || freq === "S" || freq === "A") {
    const target = String(+p.slice(0, 4) - 1) + p.slice(4);
    for (let j = i - 1; j >= 0; j--) {
      if (obs[j][0] === target) return obs[j];
      if (obs[j][0] < target) return undefined;
    }
    return undefined;
  }
  // Daily: the last observation on or before 365 days back, within 10 days.
  // Weekly: the observation nearest 52 weeks back, within 3 days (the same weekday).
  const day = (q: string) => Date.parse(q + "T00:00:00Z") / 86400e3;
  const target = day(p) - (freq === "W" ? 364 : 365);
  let best: Obs | undefined;
  for (let j = i - 1; j >= 0; j--) {
    const dj = day(obs[j][0]);
    if (freq === "W") {
      if (Math.abs(dj - target) <= 3 && (!best || Math.abs(dj - target) < Math.abs(day(best[0]) - target))) best = obs[j];
      if (dj < target - 3) break;
    } else if (dj <= target) {
      return target - dj < 10 ? obs[j] : undefined;
    }
  }
  return best;
}

export function yoy(obs: Obs[], freq: Freq): Obs[] {
  const out: Obs[] = [];
  obs.forEach(([p, v], i) => {
    const b = yearBefore(obs, freq, i);
    if (b && b[1] !== 0) out.push([p, (v / b[1] - 1) * 100]);
  });
  return out;
}

export function digitsFor(s: Series): number {
  if (s.digits !== undefined) return s.digits;
  // Market rates and spreads move in basis points, so they show two decimals.
  if ((s.unit === "pct" || s.unit === "pp") && (s.freq === "D" || s.freq === "W") && s.section === "markets") return 2;
  if (s.unit === "eur_l" || s.unit === "eur_kwh") return 3;
  if (s.unit === "per_woman" || s.unit === "per_100k" || s.unit === "per_100k_wa") return 2;
  if (RATE_UNITS.has(s.unit) || ["index", "eur_bn", "eur_mwh", "times", "years", "per_k", "per_k_wa"].includes(s.unit)) return 1;
  return 0;
}

function sparkWindow(freq: Freq): number {
  return { D: 1.0, W: 2, M: 3, Q: 5, S: 8, A: 15 }[freq];
}

export function sparkOf(obs: Obs[], freq: Freq): Obs[] {
  if (!obs.length) return [];
  const end = t(obs[obs.length - 1][0], freq);
  return obs.filter(([p]) => t(p, freq) >= end - sparkWindow(freq));
}

/** Portugal's values from the series' latest change of definition on: every
 *  figure, change, sparkline and "highest since" compares within them. */
export function comparable(s: Series): Obs[] {
  const pt = s.values.PT ?? [];
  const at = (s.breaks ?? []).map((b) => b.at).filter((p) => pt.length && p <= pt[pt.length - 1][0]);
  if (!at.length) return pt;
  const from = at.reduce((a, b) => (b > a ? b : a));
  return pt.filter(([p]) => p >= from);
}

export function figure(s: Series): Figure | null {
  const pt = comparable(s);
  if (!pt.length) return null;
  const last = pt.length - 1;
  if (s.show === "yoy") {
    const ys = yoy(pt, s.freq);
    if (!ys.length) return null;
    const [p, v] = ys[ys.length - 1];
    const deltas: Delta[] = [];
    if (ys.length > 1) deltas.push({ value: v - ys[ys.length - 2][1], unit: "pp", basis: "prev" });
    return { value: v, unit: "pct", digits: 1, period: p, deltas, spark: sparkOf(ys, s.freq) };
  }
  const [p, v] = pt[last];
  const digits = digitsFor(s);
  const deltas: Delta[] = [];
  if (s.show === "ytd") {
    // A running total for the year: only the same point a year earlier compares.
    const b = yearBefore(pt, s.freq, last);
    if (b) deltas.push({ value: v - b[1], unit: RATE_UNITS.has(s.unit) ? "pp" : s.unit, basis: "year" });
  } else if (RATE_UNITS.has(s.unit)) {
    // Market interest rates move in basis points and are judged against the
    // start of the year; other daily rates (activity indicators) in points.
    const daily = (s.freq === "D" || s.freq === "W") && s.section === "markets";
    const k = daily ? 100 : 1;
    const unit: DeltaUnit = daily ? "bp" : "pp";
    // For annual series the previous period is the year before: one comparison.
    if (last > 0 && s.freq !== "A") deltas.push({ value: (v - pt[last - 1][1]) * k, unit, basis: "prev" });
    if (daily) {
      const prevYear = String(+p.slice(0, 4) - 1);
      const ref = [...pt].reverse().find(([q]) => q.startsWith(prevYear));
      if (ref) deltas.push({ value: (v - ref[1]) * k, unit, basis: "ytd" });
    } else {
      const b = yearBefore(pt, s.freq, last);
      if (b) deltas.push({ value: v - b[1], unit, basis: "year" });
    }
  } else if (s.unit === "index") {
    // Indices such as EU27 = 100 move in points; for annual series the previous
    // period is the year before, so one comparison is enough. A daily market
    // index (the PSI) is also judged by its change in % since the last close of
    // the previous year.
    const b = yearBefore(pt, s.freq, last);
    if (last > 0 && s.freq !== "A") deltas.push({ value: v - pt[last - 1][1], unit: "pts", basis: "prev" });
    if (b) deltas.push({ value: v - b[1], unit: "pts", basis: "year" });
    if ((s.freq === "D" || s.freq === "W") && s.section === "markets") {
      const prevYear = String(+p.slice(0, 4) - 1);
      const ref = [...pt].reverse().find(([q]) => q.startsWith(prevYear));
      if (ref && ref[1] !== 0) deltas.push({ value: (v / ref[1] - 1) * 100, unit: "pct", basis: "ytd" });
    }
  } else if (["days", "score", "times", "years", "per_woman", "per_k", "per_100k", "per_k_wa", "per_100k_wa"].includes(s.unit)) {
    // Court times, test scores, ratios, ages and rates per person move by their own unit. PISA's rounds
    // are three or four years apart, so a score is compared with the round before.
    if (s.unit === "score") {
      if (last > 0) deltas.push({ value: v - pt[last - 1][1], unit: s.unit, basis: "prev" });
    } else {
      const b = yearBefore(pt, s.freq, last);
      if (b) deltas.push({ value: v - b[1], unit: s.unit, basis: "year" });
    }
  } else {
    if (last > 0 && pt[last - 1][1] !== 0 && s.freq !== "A")
      deltas.push({ value: (v / pt[last - 1][1] - 1) * 100, unit: "pct", basis: "prev" });
    const b = yearBefore(pt, s.freq, last);
    if (b && b[1] !== 0) deltas.push({ value: (v / b[1] - 1) * 100, unit: "pct", basis: "year" });
  }
  return { value: v, unit: s.unit, digits, period: p, deltas, spark: sparkOf(pt, s.freq) };
}

/** The highest (or lowest) value since when? For sentences like "the highest since March 2023". */
export function extremeSince(obs: Obs[], dir: 1 | -1): string | null {
  if (obs.length < 2) return null;
  const v = obs[obs.length - 1][1];
  for (let j = obs.length - 2; j >= 0; j--) {
    if (dir * obs[j][1] >= dir * v) return obs[j][0];
  }
  return "start";
}
