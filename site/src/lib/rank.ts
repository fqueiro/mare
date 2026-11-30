// Where Portugal stands among the comparator countries, in words, for the cards
// that draw them: its rank from the highest value down and its gap to the chart's
// reference line (the euro area, the EU or the OECD average). Ranked on the
// comparator source's own Portuguese value (Eurostat's, for a card whose
// Portuguese line comes from a national source), at the latest period that most
// countries have published, which the sentence names.
import { charted } from "./chart";
import type { Data, Lang, Series } from "./data";
import { num, period, withUnit } from "./format";
import { REF_PHRASE } from "./i18n";

// The period used is the latest at which at least this share of the countries
// have a value; the newest month often has only a few.
const COVERAGE = 0.75;

function ordinal(n: number, lang: Lang): string {
  if (lang === "pt") return `${n}.º`;
  const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return `${n}${s}`;
}

export function rankLine(s: Series, data: Data, lang: Lang, digits: number): string | null {
  const src = s.peers ? data.series.find((x) => x.id === s.peers) : s.compare ? s : undefined;
  if (!src) return null;
  const geos = Object.keys(src.values).filter((g) => g !== "PT");
  const ref = geos.find((g) => data.groupOf[g] === "reference");
  const peers = geos.filter((g) => g !== ref);
  if (peers.length < 5) return null;
  const maps = Object.fromEntries(geos.map((g) => [g, new Map(charted(s, src.values[g]))]));
  const pt = charted(s, src.values.PT ?? []);
  for (let i = pt.length - 1; i >= 0; i--) {
    const [p, v] = pt[i];
    const have = peers.filter((g) => maps[g].has(p));
    if (have.length < COVERAGE * peers.length) continue;
    const n = have.length + 1;
    const rank = 1 + have.filter((g) => maps[g].get(p)! > v).length;
    const when = period(p, s.freq, lang);
    const unit = s.show === "yoy" ? "pct" : s.unit;
    // Counted from the nearer end: "the 2nd lowest of 15", never "the 14th highest".
    const fromTop = rank <= (n + 1) / 2;
    const k = fromTop ? rank : n - rank + 1;
    const word = lang === "pt" ? (fromTop ? "mais alto" : "mais baixo") : fromTop ? "highest" : "lowest";
    const pos =
      lang === "pt"
        ? k === 1
          ? `o ${word} de ${n} economias`
          : `o ${ordinal(k, lang)} ${word} de ${n} economias`
        : k === 1
          ? `the ${word} of ${n} economies`
          : `the ${ordinal(k, lang)} ${word} of ${n} economies`;
    let gap = "";
    const ea = ref ? maps[ref].get(p) : undefined;
    if (ea !== undefined) {
      const d = v - ea;
      const pp = unit === "pct" || unit === "pct_gdp" || unit === "pct_eu" || unit === "pp";
      // An index's gap is in points.
      const size = pp
        ? lang === "pt"
          ? `${num(Math.abs(d), lang, digits)} p.p.`
          : `${num(Math.abs(d), lang, digits)} pp`
        : withUnit(Math.abs(d), unit === "index" ? "pts" : unit, lang, digits);
      const ph = REF_PHRASE[ref!][lang];
      gap =
        Math.abs(d) < 0.5 * 10 ** -digits
          ? `, ${ph.level}`
          : lang === "pt"
            ? `, ${size} ${d > 0 ? "acima" : "abaixo"} ${ph.of}`
            : `, ${size} ${d > 0 ? "above" : "below"} ${ph.of}`;
    }
    const by = s.peers && src.source ? (lang === "pt" ? ` (dados do ${src.source.name})` : ` (${src.source.name} data)`) : "";
    return lang === "pt"
      ? `${s.freq === "Q" || s.freq === "S" ? "No" : "Em"} ${when}, o valor de Portugal era ${pos}${gap}${by}.`
      : `${s.freq === "D" || s.freq === "W" ? "On" : "In"} ${when}, Portugal's value was ${pos}${gap}${by}.`;
  }
  return null;
}
