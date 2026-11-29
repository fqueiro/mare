// A sentence under a chart filled from other series (tracking.toml `aside`):
// {id} is that series' latest value, {id.period} its latest period. It is shown
// once every series it names has data, as a card without data says so instead
// of drawing a chart; mare/config.py checks that the names exist.
import { figure } from "./calc";
import type { Data, Lang, Series } from "./data";
import { num, period } from "./format";

export function asideText(s: Series, data: Data, lang: Lang): string | null {
  const text = s.aside?.[lang];
  if (!text) return null;
  let complete = true;
  const out = text.replace(/\{([a-z0-9_]+)(\.period)?\}/g, (_, id: string, per?: string) => {
    const x = data.series.find((y) => y.id === id);
    const f = x ? figure(x) : null;
    if (!x || !f) {
      complete = false;
      return "";
    }
    return per ? period(f.period, x.freq, lang) : num(f.value, lang, f.digits);
  });
  return complete ? out : null;
}
