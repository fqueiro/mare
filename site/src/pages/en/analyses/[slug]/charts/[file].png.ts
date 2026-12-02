// en/analyses/<slug>/charts/<file>.png: an English chart of an analysis, copied
// from the data branch's analyses/<slug>/charts/en/<file>.png (lib/analyses.ts).
import type { APIRoute } from "astro";
import { chartResponse, chartRoutes } from "../../../../../lib/analyses";

export function getStaticPaths() {
  return chartRoutes("en");
}

export const GET: APIRoute = ({ props }) => chartResponse((props as { src: string }).src);
