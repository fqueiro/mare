// A series' chart input, gathered at build time: Portugal's values and the
// comparator countries (its own, or those of its peers series), as charted,
// with its reference lines and the events. The page draws the default range
// from it, and chart/<id>.json hands it to the browser for the other ranges.
import { figure } from "./calc";
import { chartCore, charted, WINDOW, type ChartInput, type ChartModel } from "./chart";
import { comparators, type Data, type Lang, type Series } from "./data";
import type { PlotMeta } from "./plot";

export function chartInput(s: Series, data: Data): ChartInput {
  const others = comparators(s, data).map(([g, obs]) => [g, charted(s, obs)] as [string, typeof obs]);
  const groupOf = Object.fromEntries(others.map(([g]) => [g, data.groupOf[g] ?? "other"]));
  return { freq: s.freq, pt: charted(s, s.values.PT ?? []), others, groupOf, refs: s.refs, events: data.events };
}

/** How the chart's values are written: a series shown on a year earlier is charted as a rate. */
export function plotMeta(s: Series, lang: Lang): PlotMeta {
  const yoy = s.show === "yoy";
  return { id: s.id, lang, freq: s.freq, unit: yoy ? "pct" : s.unit, digits: yoy ? 1 : (figure(s)?.digits ?? 1) };
}

export function chartModel(s: Series, data: Data, lang: Lang, years = WINDOW[s.freq]): ChartModel | null {
  return chartCore(chartInput(s, data), lang, years);
}
