// chart/<id>.json: a card's chart input (values as charted, comparators, reference
// lines, events) for the browser, which redraws the chart for the time range a
// reader picks (scripts/ranges.ts). Written once for both languages.
import type { APIRoute } from "astro";
import { chartInput, plotMeta } from "../../lib/chartdata";
import { load, type Series } from "../../lib/data";

export function getStaticPaths() {
  const data = load();
  return data.series.filter((s) => !s.hide && (s.values.PT ?? []).length > 1).map((s) => ({ params: { id: s.id }, props: { s } }));
}

export const GET: APIRoute = ({ props }) => {
  const s = (props as { s: Series }).s;
  const data = load();
  const { lang: _lang, ...meta } = plotMeta(s, "pt");
  return new Response(JSON.stringify({ meta, input: chartInput(s, data) }), {
    headers: { "Content-Type": "application/json" },
  });
};
