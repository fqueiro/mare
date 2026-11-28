// Chart geometry, computed at build time.
//
// Lines live in a 1000 x 1000 box drawn with preserveAspectRatio="none" and
// non-scaling strokes, so a chart can take any shape (wide on a desk, taller on
// a phone) while labels stay HTML, placed in percent, at their normal size.
import { quantile } from "d3-array";
import { scaleLinear } from "d3-scale";
import { curveMonotoneX, line } from "d3-shape";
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
// Positions in percent for HTML labels and the tooltip keep one decimal.
const pct1 = (v: number) => Math.round(v * 10) / 10;
// Values in the tooltip table: three decimals are more than any figure shows.
const r3 = (v: number) => Math.round(v * 1000) / 1000;
// At most this many points per line: more than a chart can show, and daily
// series would otherwise put megabytes of path data in the page. The faint
// comparator lines get fewer.
const MAX_POINTS = 360;
const MAX_COMPARATOR = 150;
// Lines with more points than this are drawn straight: a monotone curve looks
// the same there and its Bézier commands triple the path data.
const SMOOTH_UP_TO = 150;

/** Every k-th observation, keeping the last, so a line has at most `max` points. */
function thin(obs: Obs[], max = MAX_POINTS): Obs[] {
  if (obs.length <= max) return obs;
  const k = Math.ceil(obs.length / max);
  return obs.filter((_, i) => (obs.length - 1 - i) % k === 0);
}

/**
 * A polyline as compactly as SVG allows: an absolute move, then relative
 * line-tos ("l") between whole-unit points, numbers separated by a space or by
 * the minus sign of the next one. Differences are taken between rounded points,
 * so the line does not drift.
 */
export function relPath(pts: [number, number][]): string {
  if (pts.length < 2) return "";
  const p = pts.map(([a, b]) => [r1(a), r1(b)] as [number, number]);
  let out = `M${p[0][0]} ${p[0][1]}l`;
  let first = true;
  for (let i = 1; i < p.length; i++) {
    for (const n of [p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]]) {
      out += first || n < 0 ? String(n) : ` ${n}`;
      first = false;
    }
  }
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
  const inWin = (obs: Obs[]) => obs.filter(([p]) => t(p, s.freq) >= tStart && t(p, s.freq) <= tEnd + 1e-9);
  const pt = thin(inWin(ptAll));
  const others = comparators(s, data)
    .map(([g, obs]) => [g, thin(inWin(charted(s, obs)), MAX_COMPARATOR)] as [string, Obs[]])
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

  // Portugal's line: a smooth curve when sparse, else straight segments; the
  // comparators, faint, always straight. Straight lines are written as relative
  // moves (relPath), about half the size of absolute coordinates.
  const xy = (o: Obs) => [x(t(o[0], s.freq)), y(o[1])] as [number, number];
  const smooth = line<Obs>()
    .x((o) => r1(x(t(o[0], s.freq))))
    .y((o) => r1(y(o[1])))
    .curve(curveMonotoneX);
  const path = (obs: Obs[], curved: boolean) => (obs.length < 2 ? "" : curved ? (smooth(obs) ?? "") : relPath(obs.map(xy)));
  const mk = (geo: string, obs: Obs[], curved: boolean): Line => {
    const last = obs[obs.length - 1];
    return {
      geo,
      group: geo === "PT" ? "pt" : data.groupOf[geo] ?? "other",
      d: path(obs, curved),
      end: last ? { x: x(t(last[0], s.freq)) / 10, y: y(last[1]) / 10, v: last[1] } : null,
    };
  };
  const lines = others.map(([g, obs]) => mk(g, obs, false));
  const ptLine = mk("PT", pt, pt.length <= SMOOTH_UP_TO);
  // The area under a single series reuses its line and closes it along the zero
  // line when the series crosses it, else along the bottom.
  const base = dLo < 0 && dHi > 0 ? r1(y(0)) : 1000;
  const fill =
    withPeers || !ptLine.d
      ? null
      : `${ptLine.d}L${r1(x(t(pt[pt.length - 1][0], s.freq)))} ${base}L${r1(x(t(pt[0][0], s.freq)))} ${base}Z`;

  const span = tEnd - tStart;
  const step = span <= 6 ? 1 : span <= 12 ? 2 : 5;
  const xTicks: ChartModel["xTicks"] = [];
  for (let yr = Math.ceil(tStart); yr <= tEnd; yr++) {
    if (yr % step === 0) xTicks.push({ label: String(yr), x: x(yr) / 10 });
  }
  const yTicks = y.ticks(5).map((v) => ({ v, y: y(v) / 10 }));

  // Hover table: Portugal's periods, with every country's value on each.
  const periods = pt.map((o) => o[0]);
  const s2: Record<string, (number | null)[]> = { PT: pt.map((o) => r3(o[1])) };
  for (const [g] of others) {
    // Comparators may be thinned on other dates: look up the full window.
    const full = charted(s, comparators(s, data).find(([c]) => c === g)![1]);
    const m = new Map(full);
    s2[g] = periods.map((p) => (m.has(p) ? r3(m.get(p)!) : null));
  }
  return {
    lines,
    pt: ptLine,
    area: fill,
    yTicks,
    xTicks,
    clipped,
    hover: { p: periods, x: periods.map((p) => pct1(x(t(p, s.freq)) / 10)), s: s2, yd: [dLo, dHi] },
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
