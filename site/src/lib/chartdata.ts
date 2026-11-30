// A series' chart input, gathered at build time: Portugal's values and the
// comparator countries (its own, or those of its peers series), as charted,
// which of them the chart names, its reference lines and the events. The page
// draws the default range from it, and chart/<id>.json hands it to the browser
// for the other ranges, so the named countries stay the same on every range.
import { figure } from "./calc";
import { chartCore, charted, WINDOW, type ChartInput, type ChartModel } from "./chart";
import { comparators, type Data, type Lang, type Series } from "./data";
import { namedCountries, type Named } from "./named";
import type { PlotMeta } from "./plot";

/** The countries a card names, and the first year of the window they are judged
 *  over: only on the series whose point is who overtook whom (tracking.toml
 *  `crossings`); elsewhere every country is a faint line the reader can identify. */
export function namedFor(s: Series, data: Data): { named: Named[]; since: number } {
  const src = s.peers ? data.series.find((x) => x.id === s.peers) : s.compare ? s : undefined;
  if (!src || !s.crossings) return { named: [], since: 0 };
  const ref = data.countries.reference ?? [];
  // Portugal in the comparators' own source, like the rank sentence (lib/rank.ts).
  const pt = charted(s, src.values.PT ?? []);
  const others = comparators(s, data)
    .filter(([g]) => !ref.includes(g))
    .map(([g, obs]) => [g, charted(s, obs)] as [string, typeof obs]);
  return namedCountries(pt, others, s.freq, WINDOW[s.freq]);
}

export function chartInput(s: Series, data: Data): ChartInput {
  const others = comparators(s, data).map(([g, obs]) => [g, charted(s, obs)] as [string, typeof obs]);
  const reference = others.find(([g]) => (data.countries.reference ?? []).includes(g))?.[0] ?? null;
  return {
    freq: s.freq,
    yoy: s.show === "yoy",
    pt: charted(s, s.values.PT ?? []),
    others,
    reference,
    named: namedFor(s, data).named.map((n) => n.geo),
    refs: s.refs,
    // A change of definition is marked as a line on this chart only.
    events: [...data.events, ...(s.breaks ?? []).map((b) => ({ id: `break-${b.at}`, from: b.at, label: b.label }))],
    breaks: (s.breaks ?? []).map((b) => b.at),
    // A percentage shown as a level is a share or a rate, which cannot pass 100.
    ...(s.unit === "pct" && s.show === "level" ? { ceiling: 100 } : {}),
  };
}

/** How the chart's values are written: a series shown on a year earlier is charted as a rate. */
export function plotMeta(s: Series, lang: Lang): PlotMeta {
  const yoy = s.show === "yoy";
  return { id: s.id, lang, freq: s.freq, unit: yoy ? "pct" : s.unit, digits: yoy ? 1 : (figure(s)?.digits ?? 1) };
}

export function chartModel(s: Series, data: Data, lang: Lang, years = WINDOW[s.freq]): ChartModel | null {
  return chartCore(chartInput(s, data), lang, years);
}
