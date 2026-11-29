// Draws a chart in the browser: a card's chart for another time range, or a
// question row's chart when it is first opened. Loaded on first use: it
// fetches the series' chart input (chart/<id>.json, written at build time) and
// draws it with the same code the build used.
import { chartCore, type ChartInput, type Fit } from "../lib/chart";
import type { Lang } from "../lib/data";
import { plotHTML, type PlotMeta } from "../lib/plot";

interface ChartFile {
  meta: Omit<PlotMeta, "lang">;
  input: ChartInput;
}

const files = new Map<string, Promise<ChartFile>>();
const base = import.meta.env.BASE_URL.replace(/\/?$/, "/");

function file(id: string): Promise<ChartFile> {
  let f = files.get(id);
  if (!f) {
    f = fetch(`${base}chart/${id}.json`).then((r) => {
      if (!r.ok) throw new Error(`chart/${id}.json: HTTP ${r.status}`);
      return r.json() as Promise<ChartFile>;
    });
    // A failed fetch is not cached, so the next click tries again.
    f.catch(() => files.delete(id));
    files.set(id, f);
  }
  return f;
}

/** Draw `plot` over the last `years` (Infinity: the whole series; left out: the
 *  default window, as the build draws it), on the given vertical scale. */
export async function redraw(plot: HTMLElement, years?: number, fit: Fit = "focus"): Promise<void> {
  const id = plot.dataset.series!;
  const lang = plot.dataset.lang as Lang;
  const f = await file(id);
  const m = chartCore(f.input, lang, years, fit);
  if (!m) throw new Error(`${id}: nothing to draw over ${years} years`);
  plot.innerHTML = plotHTML(m, { ...f.meta, lang });
}
