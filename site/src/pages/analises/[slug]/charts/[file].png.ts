// analises/<slug>/charts/<file>.png: a Portuguese chart of an analysis, copied
// from the data branch's analyses/<slug>/charts/<file>.png (lib/analyses.ts).
import type { APIRoute } from "astro";
import { chartResponse, chartRoutes } from "../../../../lib/analyses";

export function getStaticPaths() {
  return chartRoutes("pt");
}

export const GET: APIRoute = ({ props }) => chartResponse((props as { src: string }).src);
