// The analyses' native charts. The weekly analysis (analysis/, run in a sealed
// environment) writes each chart as a scene: a JSON file that says what to draw,
// in data coordinates, with every text in both languages and every number
// already formatted. It is data only: this file checks it (parseScene) and turns
// it into the chart's HTML (sceneHTML), and nothing in a scene is ever run.
// The same code draws the chart in the site's build and in the test harness
// (site/harness), which checks legibility at phone and desk widths before the
// owner sees a piece; scripts/scene.ts lays the labels out, animates the chart
// and answers taps in the browser. Styles: src/styles/scene.css. The format is
// documented for the analyst in analysis/charts/README.md.
//
// A scene is "plot" (lines, bands, bars, points, intervals, rules, spans and
// text on two linear axes) or "map" (one of the base maps in src/data/maps,
// its regions coloured by class). Marks take a role from ROLES, never a colour,
// so every chart wears the site's palette in both themes. A plot may tell its
// story in steps (marks carry a step number; the steps play in turn when the
// chart comes into view); a map may hold frames (one colouring per period,
// played in turn, with a slider).
import { area as d3area, curveMonotoneX, curveStepAfter, line as d3line } from "d3-shape";
import type { Lang } from "./data";

export type Text = Record<Lang, string>;

export const SCENE_FORMAT = "mare-scene/1";
export const ROLES = ["main", "accent-1", "accent-2", "accent-3", "accent-4", "context", "reference", "neutral"] as const;
export type Role = (typeof ROLES)[number];

export interface Tick {
  v: number;
  label: Text;
}
export interface Axis {
  min: number;
  max: number;
  ticks: Tick[];
  /** The unit, shown above the y axis or after the x axis's ticks. */
  title?: Text;
  /** Grid lines at the ticks (default: on for y, off for x). */
  grid?: boolean;
}
export interface Label {
  text: Text;
  /** "end" (the default) or "start" of a line, or a point in data coordinates. */
  at?: "end" | "start" | [number, number];
  place?: Place;
}
/** Beside the anchor; "above-start" sits above it, starting at it (a name over its bar). */
export type Place = "above" | "below" | "left" | "right" | "center" | "above-start";

interface MarkBase {
  /** The step at which the mark appears (0, the default, is there from the start). */
  step?: number;
  /** What a tap on the mark shows. */
  tip?: Text;
}
export interface LineMark extends MarkBase {
  type: "line";
  role: Role;
  /** [x, y] pairs; null leaves a gap. */
  points: ([number, number] | null)[];
  label?: Label;
  dash?: boolean;
  weight?: "thin" | "normal" | "bold";
  smooth?: boolean;
  /** A staircase: each value held until the next point (a legal age, a tax rate). */
  stairs?: boolean;
}
export interface AreaMark extends MarkBase {
  type: "area";
  role: Role;
  x: number[];
  y0: number[];
  y1: number[];
  label?: Label;
}
export interface BarMark extends MarkBase {
  type: "bar";
  role: Role;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  /** "up": the bar grows from y0 to y1; "right": from x0 to x1. */
  dir: "up" | "right";
  /** Its value, written at its end. */
  value?: Text;
}
export interface PointMark extends MarkBase {
  type: "point";
  role: Role;
  x: number;
  y: number;
  size?: "s" | "m" | "l";
  label?: Label;
}
export interface IntervalMark extends MarkBase {
  type: "interval";
  role: Role;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}
export interface RuleMark extends MarkBase {
  type: "rule";
  role: Role;
  axis: "x" | "y";
  v: number;
  dash?: boolean;
  label?: Text;
}
export interface SpanMark extends MarkBase {
  type: "span";
  axis: "x" | "y";
  v0: number;
  v1: number;
  label?: Text;
}
export interface TextMark extends MarkBase {
  type: "text";
  role: Role;
  x: number;
  y: number;
  text: Text;
  place?: Place;
}
export type Mark = LineMark | AreaMark | BarMark | PointMark | IntervalMark | RuleMark | SpanMark | TextMark;

export interface Readout {
  /** The x positions a tap snaps to, each with its label. */
  x: number[];
  xLabels: Text[];
  series: { name: Text; role: Role; values: (Text | null)[] }[];
}

interface SceneBase {
  format: typeof SCENE_FORMAT;
  title: Text;
  subtitle?: Text;
  source: Text;
  /** The chart in words, for screen readers. */
  alt: Text;
}
export interface PlotScene extends SceneBase {
  kind: "plot";
  /** The plot's height as a share of its width, on a desk and on a phone. */
  aspect?: { desk: number; phone: number };
  x: Axis;
  y: Axis;
  marks: Mark[];
  steps?: Text[];
  readout?: Readout;
}
export interface RegionValue {
  /** The class, 0 to classes - 1; null where there is no value. */
  c: number | null;
  tip?: Text;
}
export interface MapFrame {
  label: Text;
  regions: Record<string, RegionValue>;
}
export interface MapScene extends SceneBase {
  kind: "map";
  /** A base map's id (src/data/maps/<id>.json). */
  map: string;
  /** "seq": light to dark; "div": two colours either side of a neutral middle class. */
  scheme: "seq" | "div";
  classes: number;
  legend: Text[];
  /** The colouring shown without motion, and the last frame's when there are frames. */
  regions: Record<string, RegionValue>;
  frames?: MapFrame[];
  labels?: { code: string; text: Text }[];
  missing?: Text;
}
export type Scene = PlotScene | MapScene;

export interface MapGeo {
  id: string;
  viewBox: [number, number, number, number];
  source: Text;
  /** A note says how an inset departs from the true geography (the Azores' groups drawn closer). */
  insets: { name: Text; frame: [number, number, number, number]; note?: Text | null }[];
  regions: { code: string; name: Text; d: string; centroid: [number, number]; inset: string | null }[];
}

// ------------------------------------------------------------------ checking

export class SceneError extends Error {}

const LIMITS = { marks: 400, points: 5000, text: 400, steps: 8, frames: 80, ticks: 40, legend: 12, labels: 80, bytes: 2_000_000 };

function bad(where: string, msg: string): never {
  throw new SceneError(`${where}: ${msg}`);
}
function isObj(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}
function onlyKeys(o: Record<string, unknown>, keys: string[], where: string) {
  for (const k of Object.keys(o)) if (!keys.includes(k)) bad(where, `unknown field "${k}"`);
}
function num(v: unknown, where: string): number {
  if (typeof v !== "number" || !Number.isFinite(v)) bad(where, `must be a finite number, not ${JSON.stringify(v)}`);
  return v;
}
function int(v: unknown, where: string, lo: number, hi: number): number {
  const n = num(v, where);
  if (!Number.isInteger(n) || n < lo || n > hi) bad(where, `must be a whole number from ${lo} to ${hi}`);
  return n;
}
function text(v: unknown, where: string): Text {
  if (!isObj(v)) bad(where, 'must be {"pt": ..., "en": ...}');
  onlyKeys(v, ["pt", "en"], where);
  for (const l of ["pt", "en"] as const) {
    const s = v[l];
    if (typeof s !== "string" || !s.trim()) bad(`${where}.${l}`, "must be a non-empty string");
    if (s.length > LIMITS.text) bad(`${where}.${l}`, `is longer than ${LIMITS.text} characters`);
  }
  return { pt: v.pt as string, en: v.en as string };
}
function opt<T>(o: Record<string, unknown>, k: string, f: (v: unknown, where: string) => T, where: string): T | undefined {
  return o[k] === undefined ? undefined : f(o[k], `${where}.${k}`);
}
function oneOf<T extends string>(v: unknown, allowed: readonly T[], where: string): T {
  if (!allowed.includes(v as T)) bad(where, `must be one of ${allowed.map((a) => JSON.stringify(a)).join(", ")}`);
  return v as T;
}
function list(v: unknown, where: string, max: number): unknown[] {
  if (!Array.isArray(v)) bad(where, "must be a list");
  if (v.length > max) bad(where, `has more than ${max} entries`);
  return v;
}
function bool(v: unknown, where: string): boolean {
  if (typeof v !== "boolean") bad(where, "must be true or false");
  return v;
}
function pair(v: unknown, where: string): [number, number] {
  const a = list(v, where, 2);
  if (a.length !== 2) bad(where, "must be [x, y]");
  return [num(a[0], `${where}[0]`), num(a[1], `${where}[1]`)];
}

function axis(v: unknown, where: string): Axis {
  if (!isObj(v)) bad(where, "must be an object");
  onlyKeys(v, ["min", "max", "ticks", "title", "grid"], where);
  const min = num(v.min, `${where}.min`);
  const max = num(v.max, `${where}.max`);
  if (!(max > min)) bad(where, "max must be greater than min");
  const ticks = list(v.ticks, `${where}.ticks`, LIMITS.ticks).map((t, i) => {
    const w = `${where}.ticks[${i}]`;
    if (!isObj(t)) bad(w, "must be {v, label}");
    onlyKeys(t, ["v", "label"], w);
    const tv = num(t.v, `${w}.v`);
    if (tv < min || tv > max) bad(w, `${tv} lies outside the axis (${min} to ${max})`);
    return { v: tv, label: text(t.label, `${w}.label`) };
  });
  return { min, max, ticks, title: opt(v, "title", text, where), grid: opt(v, "grid", bool, where) };
}

function label(v: unknown, where: string): Label {
  if (!isObj(v)) bad(where, "must be {text, at?, place?}");
  onlyKeys(v, ["text", "at", "place"], where);
  const at = v.at === undefined || v.at === "end" || v.at === "start" ? (v.at as Label["at"]) : pair(v.at, `${where}.at`);
  return { text: text(v.text, `${where}.text`), at, place: opt(v, "place", (p, w) => oneOf(p, PLACES, w), where) };
}
const PLACES = ["above", "below", "left", "right", "center", "above-start"] as const;

function mark(v: unknown, where: string, steps: number): Mark {
  if (!isObj(v)) bad(where, "must be an object");
  const type = oneOf(v.type, ["line", "area", "bar", "point", "interval", "rule", "span", "text"] as const, `${where}.type`);
  const base = {
    step: opt(v, "step", (s, w) => int(s, w, 0, Math.max(0, steps - 1)), where),
    tip: opt(v, "tip", text, where),
  };
  const role = () => oneOf(v.role, ROLES, `${where}.role`);
  const common = ["type", "step", "tip"];
  switch (type) {
    case "line": {
      onlyKeys(v, [...common, "role", "points", "label", "dash", "weight", "smooth", "stairs"], where);
      const points = list(v.points, `${where}.points`, LIMITS.points).map((p, i) => (p === null ? null : pair(p, `${where}.points[${i}]`)));
      if (points.filter(Boolean).length < 2) bad(where, "a line needs at least two points");
      return {
        type, ...base, role: role(), points, label: opt(v, "label", label, where), dash: opt(v, "dash", bool, where),
        weight: opt(v, "weight", (s, w) => oneOf(s, ["thin", "normal", "bold"] as const, w), where), smooth: opt(v, "smooth", bool, where),
        stairs: opt(v, "stairs", bool, where),
      };
    }
    case "area": {
      onlyKeys(v, [...common, "role", "x", "y0", "y1", "label"], where);
      const nums = (k: string) => list(v[k], `${where}.${k}`, LIMITS.points).map((n, i) => num(n, `${where}.${k}[${i}]`));
      const x = nums("x"), y0 = nums("y0"), y1 = nums("y1");
      if (x.length < 2 || y0.length !== x.length || y1.length !== x.length) bad(where, "x, y0 and y1 must have the same length, at least 2");
      return { type, ...base, role: role(), x, y0, y1, label: opt(v, "label", label, where) };
    }
    case "bar": {
      onlyKeys(v, [...common, "role", "x0", "x1", "y0", "y1", "dir", "value"], where);
      return {
        type, ...base, role: role(), x0: num(v.x0, `${where}.x0`), x1: num(v.x1, `${where}.x1`), y0: num(v.y0, `${where}.y0`),
        y1: num(v.y1, `${where}.y1`), dir: oneOf(v.dir, ["up", "right"] as const, `${where}.dir`), value: opt(v, "value", text, where),
      };
    }
    case "point":
      onlyKeys(v, [...common, "role", "x", "y", "size", "label"], where);
      return {
        type, ...base, role: role(), x: num(v.x, `${where}.x`), y: num(v.y, `${where}.y`),
        size: opt(v, "size", (s, w) => oneOf(s, ["s", "m", "l"] as const, w), where), label: opt(v, "label", label, where),
      };
    case "interval":
      onlyKeys(v, [...common, "role", "x0", "y0", "x1", "y1"], where);
      return { type, ...base, role: role(), x0: num(v.x0, `${where}.x0`), y0: num(v.y0, `${where}.y0`), x1: num(v.x1, `${where}.x1`), y1: num(v.y1, `${where}.y1`) };
    case "rule":
      onlyKeys(v, [...common, "role", "axis", "v", "dash", "label"], where);
      return {
        type, ...base, role: role(), axis: oneOf(v.axis, ["x", "y"] as const, `${where}.axis`), v: num(v.v, `${where}.v`),
        dash: opt(v, "dash", bool, where), label: opt(v, "label", text, where),
      };
    case "span":
      onlyKeys(v, [...common, "axis", "v0", "v1", "label"], where);
      return { type, ...base, axis: oneOf(v.axis, ["x", "y"] as const, `${where}.axis`), v0: num(v.v0, `${where}.v0`), v1: num(v.v1, `${where}.v1`), label: opt(v, "label", text, where) };
    case "text":
      onlyKeys(v, [...common, "role", "x", "y", "text", "place"], where);
      return {
        type, ...base, role: role(), x: num(v.x, `${where}.x`), y: num(v.y, `${where}.y`), text: text(v.text, `${where}.text`),
        place: opt(v, "place", (p, w) => oneOf(p, PLACES, w), where),
      };
  }
}

function regionValues(v: unknown, where: string, classes: number, codes: Set<string>): Record<string, RegionValue> {
  if (!isObj(v)) bad(where, "must map region codes to {c, tip?}");
  const out: Record<string, RegionValue> = {};
  for (const [code, rv] of Object.entries(v)) {
    const w = `${where}.${code}`;
    if (!codes.has(code)) bad(w, "is not a region of the map");
    if (!isObj(rv)) bad(w, "must be {c, tip?}");
    onlyKeys(rv, ["c", "tip"], w);
    out[code] = { c: rv.c === null ? null : int(rv.c, `${w}.c`, 0, classes - 1), tip: opt(rv, "tip", text, w) };
  }
  return out;
}

/** A scene, checked: every field known, every number finite, every text in both
 *  languages and within limits, every region one of its map's. Throws SceneError. */
export function parseScene(raw: unknown, where: string, maps: (id: string) => MapGeo | null): Scene {
  if (!isObj(raw)) bad(where, "must be a JSON object");
  if (raw.format !== SCENE_FORMAT) bad(where, `format must be "${SCENE_FORMAT}"`);
  const head = {
    format: SCENE_FORMAT as typeof SCENE_FORMAT,
    title: text(raw.title, `${where}.title`),
    subtitle: opt(raw, "subtitle", text, where),
    source: text(raw.source, `${where}.source`),
    alt: text(raw.alt, `${where}.alt`),
  };
  const kind = oneOf(raw.kind, ["plot", "map"] as const, `${where}.kind`);
  if (kind === "plot") {
    onlyKeys(raw, ["format", "kind", "title", "subtitle", "source", "alt", "aspect", "x", "y", "marks", "steps", "readout"], where);
    const steps = raw.steps === undefined ? undefined : list(raw.steps, `${where}.steps`, LIMITS.steps).map((s, i) => text(s, `${where}.steps[${i}]`));
    if (steps && steps.length < 2) bad(`${where}.steps`, "a chart in steps has at least two");
    const marks = list(raw.marks, `${where}.marks`, LIMITS.marks).map((m, i) => mark(m, `${where}.marks[${i}]`, steps?.length ?? 1));
    if (!marks.length) bad(`${where}.marks`, "is empty");
    let aspect: PlotScene["aspect"];
    if (raw.aspect !== undefined) {
      const a = raw.aspect;
      if (!isObj(a)) bad(`${where}.aspect`, "must be {desk, phone}");
      onlyKeys(a, ["desk", "phone"], `${where}.aspect`);
      const r = (k: string) => {
        const n = num(a[k], `${where}.aspect.${k}`);
        if (n < 0.3 || n > 1.6) bad(`${where}.aspect.${k}`, "must be from 0.3 to 1.6 (height over width)");
        return n;
      };
      aspect = { desk: r("desk"), phone: r("phone") };
    }
    let readout: Readout | undefined;
    if (raw.readout !== undefined) {
      const r = raw.readout;
      const w = `${where}.readout`;
      if (!isObj(r)) bad(w, "must be {x, xLabels, series}");
      onlyKeys(r, ["x", "xLabels", "series"], w);
      const x = list(r.x, `${w}.x`, LIMITS.points).map((n, i) => num(n, `${w}.x[${i}]`));
      const xLabels = list(r.xLabels, `${w}.xLabels`, LIMITS.points).map((t, i) => text(t, `${w}.xLabels[${i}]`));
      if (xLabels.length !== x.length) bad(w, "x and xLabels must have the same length");
      const series = list(r.series, `${w}.series`, 12).map((s, i) => {
        const ws = `${w}.series[${i}]`;
        if (!isObj(s)) bad(ws, "must be {name, role, values}");
        onlyKeys(s, ["name", "role", "values"], ws);
        const values = list(s.values, `${ws}.values`, LIMITS.points).map((t, j) => (t === null ? null : text(t, `${ws}.values[${j}]`)));
        if (values.length !== x.length) bad(ws, "values must have one entry per x");
        return { name: text(s.name, `${ws}.name`), role: oneOf(s.role, ROLES, `${ws}.role`), values };
      });
      readout = { x, xLabels, series };
    }
    return { ...head, kind, aspect, x: axis(raw.x, `${where}.x`), y: axis(raw.y, `${where}.y`), marks, steps, readout };
  }
  onlyKeys(raw, ["format", "kind", "title", "subtitle", "source", "alt", "map", "scheme", "classes", "legend", "regions", "frames", "labels", "missing"], where);
  const mapId = typeof raw.map === "string" ? raw.map : bad(`${where}.map`, "must be a base map's id");
  const geo = maps(mapId);
  if (!geo) bad(`${where}.map`, `there is no base map "${mapId}"`);
  const codes = new Set(geo.regions.map((r) => r.code));
  const classes = int(raw.classes, `${where}.classes`, 2, 9);
  const legend = list(raw.legend, `${where}.legend`, LIMITS.legend).map((t, i) => text(t, `${where}.legend[${i}]`));
  if (legend.length !== classes) bad(`${where}.legend`, "must have one entry per class");
  const frames = raw.frames === undefined ? undefined : list(raw.frames, `${where}.frames`, LIMITS.frames).map((f, i) => {
    const w = `${where}.frames[${i}]`;
    if (!isObj(f)) bad(w, "must be {label, regions}");
    onlyKeys(f, ["label", "regions"], w);
    return { label: text(f.label, `${w}.label`), regions: regionValues(f.regions, `${w}.regions`, classes, codes) };
  });
  if (frames && frames.length < 2) bad(`${where}.frames`, "a map in frames has at least two");
  const labels = raw.labels === undefined ? undefined : list(raw.labels, `${where}.labels`, LIMITS.labels).map((l, i) => {
    const w = `${where}.labels[${i}]`;
    if (!isObj(l)) bad(w, "must be {code, text}");
    onlyKeys(l, ["code", "text"], w);
    if (typeof l.code !== "string" || !codes.has(l.code)) bad(`${w}.code`, "is not a region of the map");
    return { code: l.code, text: text(l.text, `${w}.text`) };
  });
  return {
    ...head, kind, map: mapId, scheme: oneOf(raw.scheme, ["seq", "div"] as const, `${where}.scheme`), classes, legend,
    regions: regionValues(raw.regions, `${where}.regions`, classes, codes), frames, labels, missing: opt(raw, "missing", text, where),
  };
}

// ------------------------------------------------------------------ drawing

const NO_VALUE = "color-mix(in oklab, var(--ink-3) 30%, var(--paper))";

export const esc = (s: string) =>
  s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
const f1 = (n: number) => (Math.round(n * 10) / 10).toString();
const f2 = (n: number) => (Math.round(n * 100) / 100).toString();

/** A region's fill for class c of n in a scheme: the site's blue (and coral, below
 *  a diverging scheme's middle) mixed into the paper, so both themes hold. */
export function fillFor(scheme: "seq" | "div", n: number, c: number | null): string {
  // No value: a neutral grey, apart from both ends of either scheme.
  if (c === null) return NO_VALUE;
  if (scheme === "seq") {
    const p = n === 1 ? 100 : 18 + (82 * c) / (n - 1);
    return `color-mix(in oklab, var(--azul) ${f1(p)}%, var(--paper-2))`;
  }
  const mid = (n - 1) / 2;
  const d = (c - mid) / mid;
  if (Math.abs(d) < 1e-9) return "var(--paper-3)";
  const p = 18 + 82 * Math.abs(d);
  return `color-mix(in oklab, var(${d < 0 ? "--coral" : "--azul"}) ${f1(p)}%, var(--paper-2))`;
}

interface Ctx {
  lang: Lang;
  sx: (v: number) => number; // data x to 0..1000
  sy: (v: number) => number; // data y to 0..1000 (top 0)
}

const pctX = (c: Ctx, v: number) => f2(c.sx(v) / 10);
const pctY = (c: Ctx, v: number) => f2(c.sy(v) / 10);

function stepOf(m: { step?: number }) {
  return m.step ?? 0;
}

function tipAttr(t: Text | undefined, lang: Lang) {
  return t ? ` data-tip="${esc(t[lang])}" tabindex="0"` : "";
}

/** One mark's SVG, in the 1000 x 1000 box. */
function markSVG(m: Mark, c: Ctx): string {
  const L = c.lang;
  switch (m.type) {
    case "line": {
      const gen = d3line<[number, number] | null>()
        .defined((p) => p !== null)
        .x((p) => c.sx(p![0]))
        .y((p) => c.sy(p![1]));
      if (m.stairs) gen.curve(curveStepAfter);
      else if (m.smooth) gen.curve(curveMonotoneX);
      const d = (gen(m.points) ?? "").replace(/(\d+\.\d{2,})/g, (s) => f1(+s));
      return `<path class="sc-ln r-${m.role} w-${m.weight ?? "normal"}${m.dash ? " dash" : ""}" d="${d}"${tipAttr(m.tip, L)}/>`;
    }
    case "area": {
      const pts = m.x.map((x, i) => [x, m.y0[i], m.y1[i]] as const);
      const d = (d3area<readonly [number, number, number]>()
        .x((p) => c.sx(p[0]))
        .y0((p) => c.sy(p[1]))
        .y1((p) => c.sy(p[2]))(pts) ?? "").replace(/(\d+\.\d{2,})/g, (s) => f1(+s));
      return `<path class="sc-area r-${m.role}" d="${d}"${tipAttr(m.tip, L)}/>`;
    }
    case "bar": {
      const x0 = c.sx(Math.min(m.x0, m.x1)), x1 = c.sx(Math.max(m.x0, m.x1));
      const ya = c.sy(Math.max(m.y0, m.y1)), yb = c.sy(Math.min(m.y0, m.y1));
      // The edge the bar grows from: its base value's side.
      const base = m.dir === "up" ? f1(c.sy(m.y0)) : f1(c.sx(m.x0));
      return `<rect class="sc-bar r-${m.role}" x="${f1(x0)}" y="${f1(ya)}" width="${f1(Math.max(0.5, x1 - x0))}" height="${f1(Math.max(0.5, yb - ya))}" data-dir="${m.dir}" data-base="${base}"${tipAttr(m.tip, L)}/>`;
    }
    case "interval":
      return `<line class="sc-int r-${m.role}" x1="${f1(c.sx(m.x0))}" y1="${f1(c.sy(m.y0))}" x2="${f1(c.sx(m.x1))}" y2="${f1(c.sy(m.y1))}"${tipAttr(m.tip, L)}/>`;
    case "rule":
      return m.axis === "y"
        ? `<line class="sc-rule r-${m.role}${m.dash ? " dash" : ""}" x1="0" x2="1000" y1="${f1(c.sy(m.v))}" y2="${f1(c.sy(m.v))}"/>`
        : `<line class="sc-rule r-${m.role}${m.dash ? " dash" : ""}" y1="0" y2="1000" x1="${f1(c.sx(m.v))}" x2="${f1(c.sx(m.v))}"/>`;
    case "span": {
      if (m.axis === "x") {
        const a = c.sx(Math.min(m.v0, m.v1)), b = c.sx(Math.max(m.v0, m.v1));
        return `<rect class="sc-span" x="${f1(a)}" y="0" width="${f1(b - a)}" height="1000"/>`;
      }
      const a = c.sy(Math.max(m.v0, m.v1)), b = c.sy(Math.min(m.v0, m.v1));
      return `<rect class="sc-span" x="0" y="${f1(a)}" width="1000" height="${f1(b - a)}"/>`;
    }
    default:
      return "";
  }
}

/** One label: positioned in percent of the plot at its anchor; scripts/scene.ts
 *  places it beside the anchor (data-place) and keeps labels apart. */
function labelSpan(kind: string, txt: string, x: string, y: string, place: Place, role: string, step: number, extra = ""): string {
  return `<span class="sc-l k-${kind} r-${role}" data-x="${x}" data-y="${y}" data-place="${place}" data-step="${step}" style="left:${x}%;top:${y}%"${extra}>${esc(txt)}</span>`;
}

function lineEnd(points: ([number, number] | null)[], at: "end" | "start"): [number, number] {
  const ok = points.filter((p): p is [number, number] => p !== null);
  return at === "start" ? ok[0] : ok[ok.length - 1];
}

function plotHTML(s: PlotScene, lang: Lang, id: string): string {
  const { x, y } = s;
  const c: Ctx = {
    lang,
    sx: (v) => ((v - x.min) / (x.max - x.min)) * 1000,
    sy: (v) => (1 - (v - y.min) / (y.max - y.min)) * 1000,
  };
  const nSteps = s.steps?.length ?? 1;
  const ygrid = y.grid ?? true;
  const xgrid = x.grid ?? false;
  const grid = [
    ...(ygrid ? y.ticks.map((t) => `<line class="sc-grid" x1="0" x2="1000" y1="${f1(c.sy(t.v))}" y2="${f1(c.sy(t.v))}"/>`) : []),
    ...(xgrid ? x.ticks.map((t) => `<line class="sc-grid" y1="0" y2="1000" x1="${f1(c.sx(t.v))}" x2="${f1(c.sx(t.v))}"/>`) : []),
  ].join("");
  // Spans and bands under bars, bars under lines, lines under rules' labels.
  const order: Record<Mark["type"], number> = { span: 0, area: 1, rule: 2, bar: 3, interval: 4, line: 5, point: 6, text: 7 };
  const layers: string[] = [];
  for (let k = 0; k < nSteps; k++) {
    const ms = s.marks.filter((m) => stepOf(m) === k).sort((a, b) => order[a.type] - order[b.type]);
    const svg = ms.map((m) => markSVG(m, c)).join("");
    layers.push(`<svg class="sc-layer" data-step="${k}" viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">${svg}</svg>`);
  }
  // HTML: points, labels, values, interval caps.
  const html: string[] = [];
  for (const m of s.marks) {
    const k = stepOf(m);
    switch (m.type) {
      case "line":
      case "area": {
        if (!m.label) break;
        let at: [number, number];
        if (Array.isArray(m.label.at)) at = m.label.at;
        else if (m.type === "line") at = lineEnd(m.points, m.label.at ?? "end");
        else {
          const i = (m.label.at ?? "end") === "start" ? 0 : m.x.length - 1;
          at = [m.x[i], (m.y0[i] + m.y1[i]) / 2];
        }
        const place = m.label.place ?? (Array.isArray(m.label.at) ? "above" : m.label.at === "start" ? "left" : "right");
        const kind = !Array.isArray(m.label.at) && place === "right" ? "end" : "note";
        html.push(labelSpan(kind, m.label.text[lang], pctX(c, at[0]), pctY(c, at[1]), place, m.role, k));
        break;
      }
      case "point": {
        html.push(`<span class="sc-dot r-${m.role} s-${m.size ?? "m"}" data-step="${k}" style="left:${pctX(c, m.x)}%;top:${pctY(c, m.y)}%"${tipAttr(m.tip, lang)}></span>`);
        if (m.label) {
          const at = Array.isArray(m.label.at) ? m.label.at : [m.x, m.y];
          html.push(labelSpan("note", m.label.text[lang], pctX(c, at[0]), pctY(c, at[1]), m.label.place ?? "right", m.role, k, ' data-dot="1"'));
        }
        break;
      }
      case "interval": {
        // Caps at both ends, drawn in HTML so that they keep their size.
        const vert = Math.abs(c.sx(m.x0) - c.sx(m.x1)) < Math.abs(c.sy(m.y0) - c.sy(m.y1));
        for (const [px, py] of [[m.x0, m.y0], [m.x1, m.y1]])
          html.push(`<span class="sc-cap ${vert ? "v" : "h"} r-${m.role}" data-step="${k}" style="left:${pctX(c, px)}%;top:${pctY(c, py)}%"></span>`);
        break;
      }
      case "bar": {
        if (!m.value) break;
        const [vx, vy] = m.dir === "up" ? [(m.x0 + m.x1) / 2, m.y1] : [m.x1, (m.y0 + m.y1) / 2];
        const place: Place = m.dir === "up" ? (m.y1 >= m.y0 ? "above" : "below") : m.x1 >= m.x0 ? "right" : "left";
        html.push(labelSpan("value", m.value[lang], pctX(c, vx), pctY(c, vy), place, m.role, k));
        break;
      }
      case "rule": {
        if (!m.label) break;
        const [lx, ly] = m.axis === "y" ? ["100", pctY(c, m.v)] : [pctX(c, m.v), "0"];
        html.push(labelSpan("rule", m.label[lang], lx, ly, m.axis === "y" ? "above" : "right", m.role, k, ` data-axis="${m.axis}"`));
        break;
      }
      case "span": {
        if (!m.label) break;
        const [lx, ly] = m.axis === "x" ? [pctX(c, Math.min(m.v0, m.v1)), "0"] : ["0", pctY(c, Math.max(m.v0, m.v1))];
        html.push(labelSpan("span", m.label[lang], lx, ly, "right", "neutral", k, ` data-axis="${m.axis}"`));
        break;
      }
      case "text":
        html.push(labelSpan("note", m.text[lang], pctX(c, m.x), pctY(c, m.y), m.place ?? "center", m.role, k));
        break;
    }
  }
  const yt = y.ticks.map((t) => `<span style="top:${pctY(c, t.v)}%">${esc(t.label[lang])}</span>`).join("");
  const xt = x.ticks.map((t) => `<span style="left:${pctX(c, t.v)}%">${esc(t.label[lang])}</span>`).join("");
  const ro = s.readout
    ? `<script type="application/json" data-readout>${JSON.stringify({
        x: s.readout.x.map((v) => +f2(c.sx(v) / 10)),
        xl: s.readout.xLabels.map((t) => t[lang]),
        s: s.readout.series.map((r) => ({ n: r.name[lang], r: r.role, v: r.values.map((t) => (t ? t[lang] : null)) })),
      }).replace(/</g, "\\u003c")}</script>`
    : "";
  const aspect = s.aspect ?? { desk: 0.56, phone: 0.92 };
  const steps = s.steps
    ? `<div class="sc-steps" role="group" aria-label="${esc(lang === "pt" ? "Passos do gráfico" : "Chart steps")}">${s.steps
        .map((t, i) => `<button type="button" data-step="${i}" aria-pressed="true"><b>${i + 1}</b> ${esc(t[lang])}</button>`)
        .join("")}</div>`
    : "";
  return (
    steps +
    `<div class="sc-frame">` +
    (y.title ? `<p class="sc-ytitle">${esc(y.title[lang])}</p>` : "") +
    `<div class="sc-plot" style="--ar-desk:${aspect.desk};--ar-phone:${aspect.phone}" data-steps="${nSteps}"${html.some((h) => h.includes("k-end")) ? " data-endlabels" : ""}>` +
    `<svg class="sc-base" viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">${grid}</svg>` +
    layers.join("") +
    `<div class="sc-yt" aria-hidden="true">${yt}</div>` +
    `<div class="sc-xt" aria-hidden="true">${xt}</div>` +
    `<div class="sc-marks" aria-hidden="true">${html.join("")}</div>` +
    `<div class="sc-hover" aria-hidden="true"><div class="rule"></div><div class="tip"></div></div>` +
    ro +
    `</div>` +
    (x.title ? `<p class="sc-xtitle">${esc(x.title[lang])}</p>` : "") +
    `</div>`
  );
}

function mapHTML(s: MapScene, geo: MapGeo, lang: Lang): string {
  const [vx, vy, vw, vh] = geo.viewBox;
  const fill = (rv: RegionValue | undefined) => fillFor(s.scheme, s.classes, rv ? rv.c : null);
  const paths = geo.regions
    .map((r) => {
      const rv = s.regions[r.code];
      const tip = rv?.tip ? rv.tip[lang] : `${r.name[lang]}${rv ? "" : s.missing ? `: ${s.missing[lang]}` : ""}`;
      return `<path class="sc-rg" d="${r.d}" data-code="${esc(r.code)}" data-c="${rv?.c ?? ""}" style="fill:${fill(rv)}" data-tip="${esc(tip)}"/>`;
    })
    .join("");
  const frames = geo.insets.map((i) => `<rect class="sc-inset" x="${i.frame[0]}" y="${i.frame[1]}" width="${i.frame[2]}" height="${i.frame[3]}"/>`).join("");
  const byCode = new Map(geo.regions.map((r) => [r.code, r]));
  const labels = (s.labels ?? [])
    .map((l) => {
      const r = byCode.get(l.code)!;
      const x = f2(((r.centroid[0] - vx) / vw) * 100), y = f2(((r.centroid[1] - vy) / vh) * 100);
      return labelSpan("note", l.text[lang], x, y, "center", "neutral", 0);
    })
    .join("");
  const legend = s.legend
    .map((t, i) => `<li><i style="background:${fillFor(s.scheme, s.classes, i)}"></i>${esc(t[lang])}</li>`)
    .join("") + (s.missing ? `<li><i style="background:${NO_VALUE}"></i>${esc(s.missing[lang])}</li>` : "");
  const tipOf = (code: string, rv: RegionValue | undefined) =>
    rv?.tip ? rv.tip[lang] : `${byCode.get(code)!.name[lang]}${s.missing ? `: ${s.missing[lang]}` : ""}`;
  const framesData = s.frames
    ? `<script type="application/json" data-frames>${JSON.stringify({
        scheme: s.scheme,
        n: s.classes,
        f: s.frames.map((f) => ({
          l: f.label[lang],
          r: Object.fromEntries(geo.regions.map((g) => [g.code, [f.regions[g.code]?.c ?? null, tipOf(g.code, f.regions[g.code])]])),
        })),
      }).replace(/</g, "\\u003c")}</script>`
    : "";
  const controls = s.frames
    ? `<div class="sc-play"><button type="button" class="sc-pp" aria-label="${lang === "pt" ? "Reproduzir" : "Play"}">▶</button>` +
      `<input type="range" min="0" max="${s.frames.length - 1}" value="${s.frames.length - 1}" step="1" aria-label="${lang === "pt" ? "Período" : "Period"}"/>` +
      `<output>${esc(s.frames[s.frames.length - 1].label[lang])}</output></div>`
    : "";
  return (
    controls +
    `<div class="sc-mapbox" style="aspect-ratio:${vw} / ${vh}">` +
    `<svg class="sc-map" viewBox="${vx} ${vy} ${vw} ${vh}" aria-hidden="true">${frames}${paths}</svg>` +
    `<div class="sc-marks" aria-hidden="true">${labels}</div>` +
    `<div class="sc-hover" aria-hidden="true"><div class="tip"></div></div>` +
    framesData +
    `</div>` +
    `<ul class="sc-legend" aria-hidden="true">${legend}</ul>`
  );
}

/** The chart's whole figure: title, the plot or map, the source line and the
 *  description for screen readers. Every text is escaped here. */
export function sceneHTML(s: Scene, lang: Lang, id: string, maps: (id: string) => MapGeo | null): string {
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(id)) throw new SceneError(`chart id ${JSON.stringify(id)} is not a plain name`);
  let body: string;
  let source = s.source[lang];
  if (s.kind === "plot") body = plotHTML(s, lang, id);
  else {
    const geo = maps(s.map);
    if (!geo) throw new SceneError(`${id}: there is no base map "${s.map}"`);
    body = mapHTML(s, geo, lang);
    const lower = (t: string) => t.charAt(0).toLowerCase() + t.slice(1);
    const notes = geo.insets.flatMap((i) => (i.note ? [`${i.name[lang]}: ${lower(i.note[lang])}`] : []));
    source = [source, ...notes, geo.source[lang]].join(" ");
  }
  return (
    `<figure class="scene k-${s.kind}" id="chart-${esc(id)}" data-scene="${esc(id)}">` +
    `<figcaption class="sc-head"><span class="sc-title">${esc(s.title[lang])}</span>` +
    (s.subtitle ? `<span class="sc-sub">${esc(s.subtitle[lang])}</span>` : "") +
    `</figcaption>` +
    body +
    `<p class="sc-src">${esc(source)}</p>` +
    `<p class="sr-only">${esc(s.alt[lang])}</p>` +
    `</figure>`
  );
}
