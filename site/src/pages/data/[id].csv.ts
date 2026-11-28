// data/<id>.csv: a series' values as published by its source, one row per
// period: Portugal first, then the comparator countries its chart draws (from
// its peers series when it has one). Values are the levels fetched, not the
// year-on-year rates some charts show.
import type { APIRoute } from "astro";
import { comparators, load, type Series } from "../../lib/data";

export function getStaticPaths() {
  const data = load();
  return data.series.filter((s) => !s.hide && (s.values.PT ?? []).length > 0).map((s) => ({ params: { id: s.id }, props: { s } }));
}

export const GET: APIRoute = ({ props }) => {
  const s = (props as { s: Series }).s;
  const cols: [string, Map<string, number>][] = [
    ["PT", new Map(s.values.PT)],
    ...comparators(s, load()).map(([g, obs]) => [g, new Map(obs)] as [string, Map<string, number>]),
  ];
  const periods = [...new Set(cols.flatMap(([, m]) => [...m.keys()]))].sort();
  const rows = [
    ["period", ...cols.map(([g]) => g)].join(","),
    ...periods.map((p) => [p, ...cols.map(([, m]) => (m.has(p) ? String(m.get(p)) : ""))].join(",")),
  ];
  return new Response(rows.join("\n") + "\n", { headers: { "Content-Type": "text/csv; charset=utf-8" } });
};
