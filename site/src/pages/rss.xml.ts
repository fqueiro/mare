// The RSS feed of the daily commentary in Portuguese, the latest briefings
// first. The feed itself is written and escaped in lib/briefings.ts.
import type { APIRoute } from "astro";
import { rssFeed } from "../lib/briefings";

export const GET: APIRoute = (context) =>
  new Response(rssFeed("pt", context.site), {
    headers: { "Content-Type": "application/rss+xml; charset=utf-8" },
  });
