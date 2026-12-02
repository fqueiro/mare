// The RSS feed of the weekly analyses in Portuguese, the newest first. The feed
// itself is written and escaped in lib/analyses.ts.
import type { APIRoute } from "astro";
import { analysisFeed } from "../../lib/analyses";

export const GET: APIRoute = (context) =>
  new Response(analysisFeed("pt", context.site), {
    headers: { "Content-Type": "application/rss+xml; charset=utf-8" },
  });
