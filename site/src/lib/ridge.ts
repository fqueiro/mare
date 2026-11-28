// The ridgeline beside the front-page story: which series it draws, and the
// waves themselves.
//
// It follows the lead: the briefing's lead series in their order, then the
// series the rule-written headline is about, the first of them that suits the
// form. A ridgeline reads only when every country's line stays by its own row:
// many countries on one scale, enough periods to make a wave, values mostly
// positive and starting near zero (each wave rises from a common floor), and
// countries that differ less from each other than over time. In the window to
// November 2026, the share of the variation that lies between countries was
// 0.00-0.23 for GDP growth, inflation and core inflation, about 0.4 for house
// prices, petrol and bond yields, and 0.76-0.96 for vacancies, unemployment and
// debt, whose lines climbed into other countries' rows; the limit is a third.
// Annual series are too short, and the budget balance is mostly negative.
import { charted } from "./chart";
import type { Data, Freq, Obs, Series } from "./data";

/** The window: from January of this many years before the latest period's year. */
export const RIDGE_YEARS = 7;
const MIN_COUNTRIES = 10;
const MIN_PERIODS = 12;
const MAX_NEGATIVE = 0.25;
const MAX_BETWEEN = 1 / 3;
// The lowest value may sit at most this share of the range above zero: fuel
// prices near €1.70 would float every line far above its label.
const MAX_FLOOR = 0.25;
// Weekly series are sampled down to about this many points per wave.
const MAX_POINTS = 130;
const FORMS: Freq[] = ["M", "Q", "W"];

export interface RidgeData {
  s: Series;
  /** The id of the card that charts the series further down, or null. */
  card: string | null;
  periods: string[];
  rows: { geo: string; obs: Obs[] }[];
}

function windowOf(s: Series, data: Data): RidgeData | null {
  const pt = charted(s, s.values.PT ?? []);
  if (pt.length < 2) return null;
  const from = String(+pt[pt.length - 1][0].slice(0, 4) - RIDGE_YEARS);
  let periods = pt.map((o) => o[0]).filter((p) => p >= from);
  if (periods.length > MAX_POINTS) {
    const k = Math.ceil(periods.length / MAX_POINTS);
    periods = periods.filter((_, i) => (periods.length - 1 - i) % k === 0);
  }
  const keep = new Set(periods);
  const geos = [
    ...(data.countries.north ?? []),
    ...(data.countries.east ?? []),
    ...(data.countries.south ?? []),
    ...(data.countries.reference ?? []),
    "PT",
  ];
  const rows = geos
    .map((geo) => ({ geo, obs: charted(s, s.values[geo] ?? []).filter(([p]) => keep.has(p)) }))
    .filter((r) => r.obs.length > 1);
  // A hidden comparator series has no card of its own: link to the card that borrows it.
  const card = s.hide ? (data.series.find((x) => x.peers === s.id && !x.hide)?.id ?? null) : s.id;
  return { s, card, periods, rows };
}

function suits(r: RidgeData): boolean {
  if (!FORMS.includes(r.s.freq) || r.periods.length < MIN_PERIODS) return false;
  if (r.rows.length < MIN_COUNTRIES + 1 || !r.rows.some((x) => x.geo === "PT")) return false;
  const vs = r.rows.flatMap((x) => x.obs.map((o) => o[1]));
  if (vs.filter((v) => v < 0).length / vs.length > MAX_NEGATIVE) return false;
  const min = Math.min(...vs);
  const max = Math.max(...vs);
  const lo = Math.min(0, min);
  if (max === lo || (min - lo) / (max - lo) > MAX_FLOOR) return false;
  // The share of the variance that lies between the countries' means.
  const mean = vs.reduce((a, b) => a + b, 0) / vs.length;
  const total = vs.reduce((a, v) => a + (v - mean) ** 2, 0);
  const between = r.rows.reduce((a, x) => {
    const m = x.obs.reduce((b, o) => b + o[1], 0) / x.obs.length;
    return a + x.obs.length * (m - mean) ** 2;
  }, 0);
  return between / total <= MAX_BETWEEN;
}

/** The ridgeline for a series id: the series itself or the one its chart takes countries from. */
export function ridgeFor(id: string, data: Data): RidgeData | null {
  const s = data.series.find((x) => x.id === id);
  if (!s) return null;
  const c = s.compare ? s : s.peers ? data.series.find((x) => x.id === s.peers) : undefined;
  if (!c) return null;
  const r = windowOf(c, data);
  return r && suits(r) ? r : null;
}

/** The first of these ids whose series suits a ridgeline; inflation when none does. */
export function chooseRidge(ids: string[], data: Data): RidgeData | null {
  for (const id of ids) {
    const r = ridgeFor(id, data);
    if (r) return r;
  }
  // The default when no lead series has European comparators (a lead on the
  // budget, say): Europe's inflation, which always suits the form.
  return ridgeFor("hicp", data);
}
