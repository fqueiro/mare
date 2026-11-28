// Chart geometry, computed at build time.
//
// Lines live in a 1000 x 1000 box drawn with preserveAspectRatio="none" and
// non-scaling strokes, so a chart can take any shape (wide on a desk, taller on
// a phone) while labels stay HTML, placed in percent, at their normal size.
import { quantile } from "d3-array";
import { scaleLinear } from "d3-scale";
import { area, curveMonotoneX, line } from "d3-shape";
import { t } from "./calc";
import type { Data, Freq, Obs, Series } from "./data";

export interface Line {
  geo: string;
  group: string;
  d: string;
  end: { x: number; y: number; v: number } | null;
}
export interface ChartModel {
  lines: Line[]; // comparators and reference, drawn behind
  pt: Line;
  area: string | null;
  yTicks: { v: number; y: number }[];
  xTicks: { label: string; x: number }[];
  clipped: boolean;
  hover: { p: string[]; x: number[]; s: Record<string, (number | null)[]>; yd: [number, number] };
}

const WINDOW: Record<Freq, number> = { D: 5, W: 5, M: 10, Q: 15, A: 26 };
const r1 = (v: number) => Math.round(v * 10) / 10;

export function windowed(obs: Obs[], freq: Freq, years = WINDOW[freq]): Obs[] {
  if (!obs.length) return obs;
  const end = t(obs[obs.length - 1][0], freq);
  return obs.filter(([p]) => t(p, freq) >= end - years);
}

export function chartModel(s: Series, data: Data, years = WINDOW[s.freq]): ChartModel | null {
  const ptAll = s.values.PT ?? [];
  if (ptAll.length < 2) return null;
  const tEnd = t(ptAll[ptAll.length - 1][0], s.freq);
  const tStart = tEnd - years;
  const win = (obs: Obs[]) => obs.filter(([p]) => t(p, s.freq) >= tStart && t(p, s.freq) <= tEnd + 1e-9);
  const pt = win(ptAll);
  const others = s.compare
    ? Object.entries(s.values)
        .filter(([g]) => g !== "PT")
        .map(([g, obs]) => [g, win(obs)] as [string, Obs[]])
    : [];

  // y range: Portugal and the reference in full, other countries' central 90%.
  const firm = [...pt, ...others.filter(([g]) => data.groupOf[g] === "reference").flatMap(([, o]) => o)].map((o) => o[1]);
  const loose = others.filter(([g]) => data.groupOf[g] !== "reference").flatMap(([, o]) => o.map((x) => x[1]));
  let lo = Math.min(...firm);
  let hi = Math.max(...firm);
  if (loose.length) {
    lo = Math.min(lo, quantile(loose, 0.05)!);
    hi = Math.max(hi, quantile(loose, 0.95)!);
  }
  if (lo > 0 && lo < 0.25 * hi) lo = 0;
  const pad = (hi - lo) * 0.08 || 1;
  const y = scaleLinear().domain([lo - pad, hi + pad]).nice(5).range([1000, 0]);
  const [dLo, dHi] = y.domain();
  const clipped = loose.some((v) => v < dLo || v > dHi);
  const x = scaleLinear().domain([tStart, tEnd]).range([0, 1000]);

  const gen = line<Obs>()
    .x((o) => r1(x(t(o[0], s.freq))))
    .y((o) => r1(y(o[1])))
    .curve(curveMonotoneX);
  const mk = (geo: string, obs: Obs[]): Line => {
    const last = obs[obs.length - 1];
    return {
      geo,
      group: geo === "PT" ? "pt" : data.groupOf[geo] ?? "other",
      d: obs.length > 1 ? gen(obs) ?? "" : "",
      end: last ? { x: x(t(last[0], s.freq)) / 10, y: y(last[1]) / 10, v: last[1] } : null,
    };
  };
  const lines = others.map(([g, obs]) => mk(g, obs));
  const fill = s.compare
    ? null
    : area<Obs>()
        .x((o) => r1(x(t(o[0], s.freq))))
        .y0(1000)
        .y1((o) => r1(y(o[1])))
        .curve(curveMonotoneX)(pt);

  const span = tEnd - tStart;
  const step = span <= 6 ? 1 : span <= 12 ? 2 : 5;
  const xTicks: ChartModel["xTicks"] = [];
  for (let yr = Math.ceil(tStart); yr <= tEnd; yr++) {
    if (yr % step === 0) xTicks.push({ label: String(yr), x: x(yr) / 10 });
  }
  const yTicks = y.ticks(5).map((v) => ({ v, y: y(v) / 10 }));

  // Hover table: Portugal's periods, with every country's value on each.
  const periods = pt.map((o) => o[0]);
  const s2: Record<string, (number | null)[]> = { PT: pt.map((o) => o[1]) };
  for (const [g, obs] of others) {
    const m = new Map(obs);
    s2[g] = periods.map((p) => m.get(p) ?? null);
  }
  return {
    lines,
    pt: mk("PT", pt),
    area: fill,
    yTicks,
    xTicks,
    clipped,
    hover: { p: periods, x: periods.map((p) => r1(x(t(p, s.freq)) / 10)), s: s2, yd: [dLo, dHi] },
  };
}

/** A sparkline path in a 100 x 30 box. */
export function sparkPath(obs: Obs[], freq: Freq): { d: string; end: [number, number] } | null {
  if (obs.length < 2) return null;
  const ts = obs.map((o) => t(o[0], freq));
  const vs = obs.map((o) => o[1]);
  const x = scaleLinear().domain([ts[0], ts[ts.length - 1]]).range([0, 100]);
  const lo = Math.min(...vs);
  const hi = Math.max(...vs);
  const y = scaleLinear().domain(lo === hi ? [lo - 1, hi + 1] : [lo, hi]).range([28, 2]);
  const d = line<number>()
    .x((_, i) => r1(x(ts[i])))
    .y((v) => r1(y(v)))
    .curve(curveMonotoneX)(vs);
  return { d: d ?? "", end: [x(ts[ts.length - 1]), y(vs[vs.length - 1])] };
}
