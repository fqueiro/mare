// Chart geometry. It runs at build time and in the browser, where a chart is
// redrawn for another time range, so nothing here reads files: lib/chartdata.ts
// gathers a series' input at build time, and the browser fetches the same input
// from chart/<id>.json.
//
// Lines live in a 1000 x 1000 box drawn with preserveAspectRatio="none" and
// non-scaling strokes, so a chart can take any shape (wide on a desk, taller on
// a phone) while labels stay HTML, placed in percent, at their normal size.
import { quantile } from "d3-array";
import { scaleLinear } from "d3-scale";
import { curveMonotoneX, line } from "d3-shape";
import { t, yoy } from "./calc";
import type { ChartEvent, Freq, Lang, Obs, Ref, Series } from "./data";

export interface Line {
  geo: string;
  group: string;
  d: string;
  end: { x: number; y: number; v: number } | null;
}

/** What a chart is drawn from: values already as charted (lib/chartdata.ts). */
export interface ChartInput {
  freq: Freq;
  /** True when the chart is the change on a year earlier (an episode then lasts a year longer, see Fit). */
  yoy?: boolean;
  pt: Obs[];
  /** Comparator countries and the euro area, Portugal excluded. */
  others: [string, Obs[]][];
  /** The euro area's code among `others`, drawn as a line. */
  reference: string | null;
  /** The countries drawn darker and labelled at the end of their lines (lib/named.ts). */
  named: string[];
  refs: Ref[];
  events: ChartEvent[];
  /** Periods where Portugal's series changed definition: its line starts again at each. */
  breaks?: string[];
  /** The largest value the measure can take (100 for a percentage level): padding never takes the axis above it. */
  ceiling?: number;
}

/** The vertical scale: "focus" follows Portugal, the reference line, the named
 *  lines and the middle 80% of the countries, so an extreme country may leave
 *  the frame, and on daily to quarterly charts it leaves out the months of an
 *  episode marked off_scale_to (the pandemic) where they would stretch it by
 *  more than OFF_SCALE_STRETCH; "all" fits everything. */
export type Fit = "focus" | "all";

export interface ChartModel {
  /** Every comparator, faint, then the named countries and the reference line, drawn behind Portugal. */
  lines: Line[];
  pt: Line;
  area: string | null;
  /** True when some line leaves the frame (only in the "focus" scale). */
  clipped: boolean;
  /** Portugal's furthest values beyond the frame, labelled at its edge (x in percent). */
  offscale: { side: "top" | "bottom"; x: number; v: number; p: string }[];
  yTicks: { v: number; y: number }[];
  xTicks: { label: string; x: number }[];
  /** Reference lines inside the scale, in percent from the top. */
  refs: { v: number; y: number; label: string }[];
  /** Events inside the window: a band from x0 to x1, or a line at x0 when x1 is null (percent). */
  events: { x0: number; x1: number | null; label: string }[];
  /** Tooltip data: every country's value at Portugal's periods, and each country's role. */
  hover: { p: string[]; x: number[]; s: Record<string, (number | null)[]>; role: Record<string, string>; yd: [number, number] };
}

/** The years a chart shows by default. */
export const WINDOW: Record<Freq, number> = { D: 3, W: 5, M: 10, Q: 15, S: 20, A: 26 };
/** The other spans a reader can pick, besides the whole series. */
export const RANGES: Record<Freq, number[]> = { D: [1, 3, 10], W: [1, 5], M: [1, 5, 10], Q: [5, 15], S: [10], A: [10] };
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
// The "focus" scale takes in the middle 80% of the countries, at the periods
// where at least BAND_COVERAGE of them have published.
const BAND = [0.1, 0.9];
const BAND_COVERAGE = 0.75;
// A reference value is brought into the scale when that widens it by at most
// half; one further out is left off rather than drawn at the edge.
const REF_STRETCH = 0.5;
// An episode's months (off_scale_to) leave the default scale when they would
// widen it to more than this multiple of the range without them.
const OFF_SCALE_STRETCH = 1.5;

/** The month a period falls in or ends, "YYYY-MM", to compare with events. */
function monthOf(p: string, freq: Freq): string {
  if (freq === "Q") return `${p.slice(0, 4)}-${String(3 * +p.slice(6)).padStart(2, "0")}`;
  if (freq === "S") return `${p.slice(0, 4)}-${p[6] === "1" ? "06" : "12"}`;
  return p.slice(0, 7);
}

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

/** What a chart draws: the change on a year earlier for series that lead with it
 *  (it also removes seasonal swings, such as June and December bonuses), else the level. */
export function charted(s: Series, obs: Obs[]): Obs[] {
  return s.show === "yoy" ? yoy(obs, s.freq) : obs;
}

/** Start and end of a month "YYYY-MM" in numeric years. */
function monthSpan(p: string): [number, number] {
  const y = +p.slice(0, 4);
  const m = +p.slice(5, 7);
  return [y + (m - 1) / 12, y + m / 12];
}

/** The chart over the last `years` (Infinity: the whole series), on the given scale. */
export function chartCore(input: ChartInput, lang: Lang, years = WINDOW[input.freq], fit: Fit = "focus"): ChartModel | null {
  const { freq } = input;
  const ptAll = input.pt;
  if (ptAll.length < 2) return null;
  const tEnd = t(ptAll[ptAll.length - 1][0], freq);
  // The window is a maximum: a shorter series fills the width from its first period.
  const tStart = Math.max(tEnd - years, t(ptAll[0][0], freq));
  const inWin = (obs: Obs[]) => obs.filter(([p]) => t(p, freq) >= tStart && t(p, freq) <= tEnd + 1e-9);
  const pt = thin(inWin(ptAll));
  if (pt.length < 2) return null;
  // Every comparator is drawn: the countries faint, in the order given, then the
  // named ones and the reference line over them.
  const firmGeo = new Set([input.reference, ...input.named]);
  const others = input.others
    .map(([g, obs]) => [g, thin(inWin(obs), firmGeo.has(g) ? MAX_POINTS : MAX_COMPARATOR)] as [string, Obs[]])
    .filter(([, obs]) => obs.length > 0)
    .sort(([a], [b]) => Number(firmGeo.has(a)) - Number(firmGeo.has(b)) || Number(a === input.reference) - Number(b === input.reference));
  const withPeers = input.others.length > 0;

  // The middle 80% of the countries that have published, at Portugal's periods.
  const pack = input.others.filter(([g]) => g !== input.reference && !input.named.includes(g)).map(([, obs]) => new Map(obs));
  const bandAt = pt.map(([p]) => {
    const vs = pack.filter((m) => m.has(p)).map((m) => m.get(p)!).sort((a, b) => a - b);
    return vs.length >= BAND_COVERAGE * pack.length && vs.length > 2 ? ([quantile(vs, BAND[0])!, quantile(vs, BAND[1])!] as [number, number]) : null;
  });

  // y range: Portugal, the reference line, the named lines and the middle 80%
  // of the countries; on the "all" scale, every line. On the default scale of a
  // daily to quarterly chart, an episode's months (the pandemic) are left out
  // when they would stretch it by more than OFF_SCALE_STRETCH.
  const firmObs = [...pt, ...others.filter(([g]) => firmGeo.has(g)).flatMap(([, o]) => o)];
  const bandObs: Obs[] = pt.flatMap(([p], i) => (bandAt[i] ? bandAt[i]!.map((v) => [p, v] as Obs) : []));
  const spreadObs = fit === "all" ? others.flatMap(([, o]) => o) : bandObs;
  const episodes =
    fit === "all" || freq === "A"
      ? []
      : input.events
          .filter((e) => e.off_scale_to)
          .map((e) => [e.from, (input.yoy && e.off_scale_to_yoy) || e.off_scale_to!] as [string, string]);
  const offEpisode = (p: string) => episodes.some(([a, b]) => monthOf(p, freq) >= a && monthOf(p, freq) <= b);
  const valuesOf = (obs: Obs[]) => obs.map((o) => o[1]);
  let scaleVals = valuesOf([...firmObs, ...spreadObs]);
  if (episodes.length) {
    const rest = valuesOf([...firmObs, ...spreadObs].filter(([p]) => !offEpisode(p)));
    const range = (v: number[]) => Math.max(...v) - Math.min(...v);
    if (rest.length > 1 && range(scaleVals) > OFF_SCALE_STRETCH * (range(rest) || 1)) scaleVals = rest;
  }
  let lo = Math.min(...scaleVals);
  let hi = Math.max(...scaleVals);
  // Reference values close enough to the data join the scale.
  const span0 = hi - lo || 1;
  const refsIn = input.refs.filter((r) => r.value >= lo - REF_STRETCH * span0 && r.value <= hi + REF_STRETCH * span0);
  for (const r of refsIn) {
    lo = Math.min(lo, r.value);
    hi = Math.max(hi, r.value);
  }
  // Positive values near zero start the axis at zero, and padding never takes
  // the axis below zero for values that are not negative.
  const snapped = lo > 0 && lo < 0.25 * hi;
  if (snapped) lo = 0;
  const pad = (hi - lo) * 0.08 || 1;
  const yLo = snapped || (lo >= 0 && lo - pad < 0) ? 0 : lo - pad;
  // Likewise padding never takes a share near 100% above its ceiling.
  const cap = input.ceiling !== undefined && hi <= input.ceiling ? input.ceiling : Infinity;
  const y = scaleLinear().domain([yLo, Math.min(hi + pad, cap)]).nice(5).range([1000, 0]);
  if (y.domain()[1] > cap) y.domain([y.domain()[0], cap]);
  const [dLo, dHi] = y.domain();
  const x = scaleLinear().domain([tStart, tEnd]).range([0, 1000]);

  // Portugal's line: a smooth curve when sparse, else straight segments; the
  // comparators, faint, always straight. Straight lines are written as relative
  // moves (relPath), about half the size of absolute coordinates.
  const xy = (o: Obs) => [x(t(o[0], freq)), y(o[1])] as [number, number];
  const smooth = line<Obs>()
    .x((o) => r1(x(t(o[0], freq))))
    .y((o) => r1(y(o[1])))
    .curve(curveMonotoneX);
  const path = (obs: Obs[], curved: boolean) => (obs.length < 2 ? "" : curved ? (smooth(obs) ?? "") : relPath(obs.map(xy)));
  const role = (geo: string) => (geo === "PT" ? "pt" : geo === input.reference ? "reference" : input.named.includes(geo) ? "named" : "europe");
  const mk = (geo: string, obs: Obs[], curved: boolean): Line => {
    const last = obs[obs.length - 1];
    return {
      geo,
      group: role(geo),
      d: path(obs, curved),
      end: last ? { x: x(t(last[0], freq)) / 10, y: y(last[1]) / 10, v: last[1] } : null,
    };
  };
  const lines = others.map(([g, obs]) => mk(g, obs, false));
  const ptLine = mk("PT", pt, pt.length <= SMOOTH_UP_TO);
  // A change of definition: Portugal's line is one path per segment, unjoined.
  const cuts = (input.breaks ?? []).filter((b) => pt.some(([p]) => p < b) && pt.some(([p]) => p >= b)).sort();
  if (cuts.length) {
    const bounds = ["", ...cuts];
    ptLine.d = bounds
      .map((from, i) => pt.filter(([p]) => p >= from && (i + 1 >= bounds.length || p < bounds[i + 1])))
      .map((seg) => path(seg, seg.length <= SMOOTH_UP_TO))
      .join("");
  }
  const outside = ([, v]: Obs) => v < dLo || v > dHi;
  const clipped = pt.some(outside) || others.some(([, o]) => o.some(outside));
  // Portugal's furthest point beyond each edge, so a reader sees how far it went.
  const offscale: ChartModel["offscale"] = [];
  for (const side of ["bottom", "top"] as const) {
    const beyond = pt.filter(([, v]) => (side === "top" ? v > dHi : v < dLo));
    if (!beyond.length) continue;
    const o = beyond.reduce((a, b) => (side === "top" ? (b[1] > a[1] ? b : a) : b[1] < a[1] ? b : a));
    offscale.push({ side, x: pct1(x(t(o[0], freq)) / 10), v: o[1], p: o[0] });
  }
  // The area under a single series reuses its line and closes it along the zero
  // line when the series crosses it, else along the bottom.
  const base = dLo < 0 && dHi > 0 ? r1(y(0)) : 1000;
  const area =
    withPeers || !ptLine.d || cuts.length
      ? null
      : `${ptLine.d}L${r1(x(t(pt[pt.length - 1][0], freq)))} ${base}L${r1(x(t(pt[0][0], freq)))} ${base}Z`;

  const span = tEnd - tStart;
  const step = span <= 6 ? 1 : span <= 12 ? 2 : span <= 30 ? 5 : 10;
  const xTicks: ChartModel["xTicks"] = [];
  for (let yr = Math.ceil(tStart); yr <= tEnd; yr++) {
    if (yr % step === 0) xTicks.push({ label: String(yr), x: x(yr) / 10 });
  }
  const yTicks = y.ticks(5).map((v) => ({ v, y: y(v) / 10 }));

  const refs = refsIn.map((r) => ({ v: r.value, y: pct1(y(r.value) / 10), label: r.label[lang] }));
  const events: ChartModel["events"] = [];
  for (const ev of input.events) {
    const a = monthSpan(ev.from)[0];
    const b = ev.to ? monthSpan(ev.to)[1] : null;
    if (b === null) {
      if (a >= tStart && a <= tEnd) events.push({ x0: pct1(x(a) / 10), x1: null, label: ev.label[lang] });
    } else if (b > tStart && a < tEnd) {
      events.push({ x0: pct1(x(Math.max(a, tStart)) / 10), x1: pct1(x(Math.min(b, tEnd)) / 10), label: ev.label[lang] });
    }
  }

  // Hover table: Portugal's periods, with every country's value on each, so
  // the tooltip can name and trace the country nearest the pointer.
  const periods = pt.map((o) => o[0]);
  const s2: Record<string, (number | null)[]> = { PT: pt.map((o) => r3(o[1])) };
  const roles: Record<string, string> = { PT: "pt" };
  for (const [g, obs] of input.others) {
    const m = new Map(obs);
    const vs = periods.map((p) => (m.has(p) ? r3(m.get(p)!) : null));
    if (vs.some((v) => v !== null)) {
      s2[g] = vs;
      roles[g] = role(g);
    }
  }
  return {
    lines,
    pt: ptLine,
    area,
    clipped,
    offscale,
    yTicks,
    xTicks,
    refs,
    events,
    hover: { p: periods, x: periods.map((p) => pct1(x(t(p, freq)) / 10)), s: s2, role: roles, yd: [dLo, dHi] },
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
