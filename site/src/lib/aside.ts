// A sentence under a chart filled from other series (tracking.toml `aside`):
// {id} is that series' latest value, {id.period} its latest period, {id@2000}
// its value in that period. It is shown once every value it names exists, as a
// card without data says so instead of drawing a chart; mare/config.py checks
// that the names exist.
import { digitsFor, figure } from "./calc";
import type { Data, Lang, Series } from "./data";
import { num, period } from "./format";

export function asideText(s: Series, data: Data, lang: Lang): string | null {
  const text = s.aside?.[lang];
  if (!text) return null;
  let complete = true;
  const out = text.replace(/\{([a-z0-9_]+)(\.period|@[0-9]{4}(?:-[0-9Q]{1,2})?)?\}/g, (_, id: string, how?: string) => {
    const x = data.series.find((y) => y.id === id);
    const f = x ? figure(x) : null;
    if (!x || !f) {
      complete = false;
      return "";
    }
    if (how === ".period") return period(f.period, x.freq, lang);
    if (how?.startsWith("@")) {
      const v = (x.values.PT ?? []).find(([p]) => p === how.slice(1))?.[1];
      if (v === undefined) {
        complete = false;
        return "";
      }
      return num(v, lang, digitsFor(x));
    }
    return num(f.value, lang, f.digits);
  });
  return complete ? out : null;
}
