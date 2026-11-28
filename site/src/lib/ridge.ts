// The waves of the ridgeline in the Prices section: Europe's inflation since
// 2019, one row per economy. A ridgeline reads only when the countries share a
// level and move together, as inflation did in the 2021-2023 surge; for most
// other series their rows would run into each other, so it draws inflation
// alone.
//
// Rows run from the back (top) to the front: the countries by the height of
// their peak, tallest at the back so no wave hides another, then the euro area,
// then Portugal at the front.
import { charted } from "./chart";
import type { Data, Obs, Series } from "./data";

/** The window: from January of this many years before the latest period's year. */
export const RIDGE_YEARS = 7;

export interface RidgeData {
  s: Series;
  periods: string[];
  rows: { geo: string; obs: Obs[] }[];
}

/** The ridgeline of a series with comparators, or null when it has no data. */
export function ridgeData(id: string, data: Data): RidgeData | null {
  const s = data.series.find((x) => x.id === id);
  if (!s?.compare) return null;
  const pt = charted(s, s.values.PT ?? []);
  if (pt.length < 2) return null;
  const from = String(+pt[pt.length - 1][0].slice(0, 4) - RIDGE_YEARS);
  const periods = pt.map((o) => o[0]).filter((p) => p >= from);
  const keep = new Set(periods);
  const row = (geo: string) => ({ geo, obs: charted(s, s.values[geo] ?? []).filter(([p]) => keep.has(p)) });
  const peak = (r: { obs: Obs[] }) => Math.max(...r.obs.map((o) => o[1]));
  const ref = data.countries.reference ?? [];
  const countries = Object.keys(s.values)
    .filter((g) => g !== "PT" && !ref.includes(g))
    .map(row)
    .filter((r) => r.obs.length > 1)
    .sort((a, b) => peak(b) - peak(a));
  const rows = [...countries, ...ref.map(row), row("PT")].filter((r) => r.obs.length > 1);
  return { s, periods, rows };
}
