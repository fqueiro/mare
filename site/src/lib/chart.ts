// Chart geometry, computed at build time.
//
// Lines live in a 1000 x 1000 box drawn with preserveAspectRatio="none" and
// non-scaling strokes, so a chart can take any shape (wide on a desk, taller on
// a phone) while labels stay HTML, placed in percent, at their normal size.
import { quantile } from "d3-array";
import { scaleLinear } from "d3-scale";
import { area, curveLinear, curveMonotoneX, line } from "d3-shape";
import { t, yoy } from "./calc";
import { comparators, type Data, type Freq, type Obs, type Series } from "./data";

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

const WINDOW: Record<Freq, number> = { D: 3, W: 5, M: 10, Q: 15, A: 26 };
// Coordinates in whole units of the 1000-wide box: a tenth of a percent of the
// chart, finer than a pixel at any width the page uses.
const r1 = (v: number) => Math.round(v);
// At most this many points per line: more than a chart can show, and daily
// series would otherwise put megabytes of path data in the page.
const MAX_POINTS = 360;

/** Every k-th observation, keeping the last, so a line has at most MAX_POINTS. */
function thin(obs: Obs[]): Obs[] {
  if (obs.length <= MAX_POINTS) return obs;
  const k = Math.ceil(obs.length / MAX_POINTS);
  const out = obs.filter((_, i) => (obs.length - 1 - i) % k === 0);
  return out;
}

export function windowed(obs: Obs[], freq: Freq, years = WINDOW[freq]): Obs[] {
  if (!obs.length) return obs;
  const end = t(obs[obs.length - 1][0], freq);
  return obs.filter(([p]) => t(p, freq) >= end - years);
}

/** What a chart draws: the change on a year earlier for series that lead with it
 *  (it also removes seasonal swings, such as June and December bonuses), else the level. */
export function charted(s: Series, obs: Obs[]): Obs[] {
  return s.show === "yoy" ? yoy(obs, s.freq) : obs;
}

export function chartModel(s: Series, data: Data, years = WINDOW[s.freq]): ChartModel | null {
  const ptAll = charted(s, s.values.PT ?? []);
  if (ptAll.length < 2) return null;
  const tEnd = t(ptAll[ptAll.length - 1][0], s.freq);
  // The window is a maximum: a shorter series fills the width from its first period.
  const tStart = Math.max(tEnd - years, t(ptAll[0][0], s.freq));
  const win = (obs: Obs[]) => thin(obs.filter(([p]) => t(p, s.freq) >= tStart && t(p, s.freq) <= tEnd + 1e-9));
  const pt = win(ptAll);
  const others = comparators(s, data)
    .map(([g, obs]) => [g, win(charted(s, obs))] as [string, Obs[]])
    .filter(([, obs]) => obs.length > 0);
  const withPeers = others.length > 0;

  // y range: Portugal and the reference in full, other countries' central 90%.
  const firm = [...pt, ...others.filter(([g]) => data.groupOf[g] === "reference").flatMap(([, o]) => o)].map((o) => o[1]);
  const loose = others.filter(([g]) => data.groupOf[g] !== "reference").flatMap(([, o]) => o.map((x) => x[1]));
  let lo = Math.min(...firm);
  let hi = Math.max(...firm);
  if (loose.length) {
    lo = Math.min(lo, quantile(loose, 0.05)!);
    hi = Math.max(hi, quantile(loose, 0.95)!);
  }
  // Positive values near zero start the axis at zero, and padding never takes
  // the axis below zero for values that are not negative.
  const snapped = lo > 0 && lo < 0.25 * hi;
  if (snapped) lo = 0;
  const pad = (hi - lo) * 0.08 || 1;
  const yLo = snapped || (lo >= 0 && lo - pad < 0) ? 0 : lo - pad;
  const y = scaleLinear().domain([yLo, hi + pad]).nice(5).range([1000, 0]);
  const [dLo, dHi] = y.domain();
  const clipped = loose.some((v) => v < dLo || v > dHi);
  const x = scaleLinear().domain([tStart, tEnd]).range([0, 1000]);

  // Smooth curves for sparse lines; straight segments for dense ones, where a
  // curve looks the same and its Bézier commands triple the path data.
  const curve = pt.length > 150 ? curveLinear : curveMonotoneX;
  const gen = line<Obs>()
    .x((o) => r1(x(t(o[0], s.freq))))
    .y((o) => r1(y(o[1])))
    .curve(curve);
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
  const fill = withPeers
    ? null
    : area<Obs>()
        .x((o) => r1(x(t(o[0], s.freq))))
        // Fill to the zero line when the series crosses it, else to the bottom.
        .y0(dLo < 0 && dHi > 0 ? r1(y(0)) : 1000)
        .y1((o) => r1(y(o[1])))
        .curve(curve)(pt);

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
  for (const [g] of others) {
    // Comparators may be thinned on other dates: look up the full window.
    const full = charted(s, comparators(s, data).find(([c]) => c === g)![1]);
    const m = new Map(full);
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
