// The figures the page leads with, computed from a series' observations.
import type { Freq, Obs, Series } from "./data";

export type DeltaUnit = "pp" | "bp" | "pct";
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

const RATE_UNITS = new Set(["pct", "pct_gdp", "pp"]);

/** Numeric time in years, for positioning: '2026-10' -> 2026.79. */
export function t(p: string, freq: Freq): number {
  const y = +p.slice(0, 4);
  if (freq === "M") return y + (+p.slice(5, 7) - 0.5) / 12;
  if (freq === "Q") return y + (+p.slice(6) - 0.5) / 4;
  if (freq === "A") return y + 0.5;
  const d = new Date(p + "T00:00:00Z");
  const start = Date.UTC(y, 0, 1);
  return y + (d.getTime() - start) / (365.25 * 86400e3);
}

/** The observation a year before obs[i], or undefined. */
export function yearBefore(obs: Obs[], freq: Freq, i: number): Obs | undefined {
  const [p] = obs[i];
  if (freq === "M" || freq === "Q" || freq === "A") {
    const target = String(+p.slice(0, 4) - 1) + p.slice(4);
    for (let j = i - 1; j >= 0; j--) {
      if (obs[j][0] === target) return obs[j];
      if (obs[j][0] < target) return undefined;
    }
    return undefined;
  }
  const target = t(p, freq) - 1;
  for (let j = i - 1; j >= 0; j--) {
    const tj = t(obs[j][0], freq);
    if (tj <= target) return target - tj < 10 / 365 ? obs[j] : undefined;
  }
  return undefined;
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
  if (s.unit === "pct" && (s.freq === "D" || s.freq === "W")) return 2;
  if (RATE_UNITS.has(s.unit) || s.unit === "index") return 1;
  return 0;
}

function sparkWindow(freq: Freq): number {
  return { D: 1.0, W: 2, M: 3, Q: 5, A: 15 }[freq];
}

export function sparkOf(obs: Obs[], freq: Freq): Obs[] {
  if (!obs.length) return [];
  const end = t(obs[obs.length - 1][0], freq);
  return obs.filter(([p]) => t(p, freq) >= end - sparkWindow(freq));
}

export function figure(s: Series): Figure | null {
  const pt = s.values.PT ?? [];
  if (!pt.length) return null;
  const last = pt.length - 1;
  if (s.show === "yoy") {
    const ys = yoy(pt, s.freq);
    if (!ys.length) return null;
    const [p, v] = ys[ys.length - 1];
    const deltas: Delta[] = [];
    if (ys.length > 1) deltas.push({ value: v - ys[ys.length - 2][1], unit: "pp", basis: "prev" });
    return { value: v, unit: "pct", digits: 1, period: p, deltas, spark: sparkOf(pt, s.freq) };
  }
  const [p, v] = pt[last];
  const digits = digitsFor(s);
  const deltas: Delta[] = [];
  if (RATE_UNITS.has(s.unit)) {
    const daily = s.freq === "D" || s.freq === "W";
    const k = daily ? 100 : 1;
    const unit: DeltaUnit = daily ? "bp" : "pp";
    if (last > 0) deltas.push({ value: (v - pt[last - 1][1]) * k, unit, basis: "prev" });
    if (daily) {
      const prevYear = String(+p.slice(0, 4) - 1);
      const ref = [...pt].reverse().find(([q]) => q.startsWith(prevYear));
      if (ref) deltas.push({ value: (v - ref[1]) * k, unit, basis: "ytd" });
    } else {
      const b = yearBefore(pt, s.freq, last);
      if (b) deltas.push({ value: v - b[1], unit, basis: "year" });
    }
  } else {
    if (last > 0 && pt[last - 1][1] !== 0)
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
