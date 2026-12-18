// Numbers, units and dates in Portuguese (pre-1990 spelling, as the owner chose) and English.
import type { Freq, Lang } from "./data";

const LOCALE: Record<Lang, string> = { pt: "pt-PT", en: "en-GB" };
const MINUS = "−";

export const MONTHS: Record<Lang, string[]> = {
  pt: ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"],
  en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
};
export const MONTHS_SHORT: Record<Lang, string[]> = {
  pt: ["Jan.", "Fev.", "Mar.", "Abr.", "Maio", "Jun.", "Jul.", "Ago.", "Set.", "Out.", "Nov.", "Dez."],
  en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
};
const WEEKDAYS: Record<Lang, string[]> = {
  pt: ["Domingo", "Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado"],
  en: ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
};

export function num(x: number, lang: Lang, digits = 1, sign = false): string {
  const s = new Intl.NumberFormat(LOCALE[lang], {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    signDisplay: sign ? "exceptZero" : "auto",
  }).format(x);
  return s.replace("-", MINUS);
}

/** A value with its unit: "4,0%", "2282 €/m²", "€2,282/m²". */
export function withUnit(x: number, unit: string, lang: Lang, digits: number, sign = false): string {
  const n = num(x, lang, digits, sign);
  switch (unit) {
    case "pct":
      return `${n}%`;
    case "pct_gdp":
      return lang === "pt" ? `${n}% do PIB` : `${n}% of GDP`;
    case "pct_eu":
      return lang === "pt" ? `${n}% da média da UE` : `${n}% of the EU average`;
    case "pp":
      return lang === "pt" ? `${n} p.p.` : `${n} pp`;
    case "bp":
      return lang === "pt" ? `${n} p.b.` : `${n} bp`;
    case "pts":
      return lang === "pt" ? `${n} pontos` : `${n} points`;
    case "eur_m2":
      return lang === "pt" ? `${n} €/m²` : `€${n}/m²`;
    case "eur_l":
      return lang === "pt" ? `${n} €/l` : `€${n}/l`;
    case "eur_mwh":
      return lang === "pt" ? `${n} €/MWh` : `€${n}/MWh`;
    case "eur_kwh":
      return lang === "pt" ? `${n} €/kWh` : `€${n}/kWh`;
    case "gwh":
      return `${n} GWh`;
    case "eur":
      return lang === "pt" ? `${n} €` : `€${n}`;
    case "eur_m":
      return lang === "pt" ? `${n} M€` : `€${n}m`;
    case "eur_bn":
      return lang === "pt" ? `${n} mil M€` : `€${n}bn`;
    case "thousand":
      return lang === "pt" ? `${n} mil` : `${n}k`;
    case "days":
      return lang === "pt" ? `${n} dias` : `${n} days`;
    case "score":
      return lang === "pt" ? `${n} pontos` : `${n} points`;
    case "per_mn":
      return lang === "pt" ? `${n} por milhão` : `${n} per million`;
    case "times":
      return lang === "pt" ? `${n} vezes` : `${n} times`;
    case "years":
      return lang === "pt" ? `${n} anos` : `${n} years`;
    case "per_woman":
      return lang === "pt" ? `${n} filhos por mulher` : `${n} children per woman`;
    case "per_k":
      return lang === "pt" ? `${n} por mil habitantes` : `${n} per 1,000 residents`;
    case "per_100k":
      return lang === "pt" ? `${n} por 100 mil habitantes` : `${n} per 100,000 residents`;
    case "mbps":
      return `${n} Mbit/s`;
    case "per_k_wa":
      return lang === "pt" ? `${n} por mil pessoas dos 15 aos 64 anos` : `${n} per 1,000 people aged 15–64`;
    case "per_100k_wa":
      return lang === "pt" ? `${n} por 100 mil pessoas dos 15 aos 64 anos` : `${n} per 100,000 people aged 15–64`;
    case "per_mn_wa":
      return lang === "pt" ? `${n} por milhão de pessoas dos 15 aos 64 anos` : `${n} per million people aged 15–64`;
    default:
      return n;
  }
}

/** The unit written after a figure in a tile, split from the number. */
export function unitTail(unit: string, lang: Lang): string {
  return withUnit(0, unit, lang, 0).replace(/^.*?0/, "").replace(/^€/, "");
}

/** The unit written before a figure, split from the number: "€" in English, else "". */
export function unitHead(unit: string, lang: Lang): string {
  return withUnit(0, unit, lang, 0).match(/^(.*?)0/)![1];
}

const AXIS: Record<string, Record<Lang, string>> = {
  pct: { pt: "%", en: "%" },
  pct_gdp: { pt: "% do PIB", en: "% of GDP" },
  pct_eu: { pt: "% da média da UE", en: "% of the EU average" },
  pp: { pt: "pontos percentuais", en: "percentage points" },
  bp: { pt: "pontos base", en: "basis points" },
  index: { pt: "pontos", en: "points" },
  eur: { pt: "euros", en: "euros" },
  eur_m: { pt: "milhões de euros", en: "€ millions" },
  eur_bn: { pt: "mil milhões de euros", en: "€ billions" },
  eur_m2: { pt: "€ por m²", en: "€ per m²" },
  eur_l: { pt: "€ por litro", en: "€ per litre" },
  eur_mwh: { pt: "€ por MWh", en: "€ per MWh" },
  eur_kwh: { pt: "€ por kWh", en: "€ per kWh" },
  gwh: { pt: "GWh", en: "GWh" },
  thousand: { pt: "milhares", en: "thousands" },
  count: { pt: "número", en: "number" },
  days: { pt: "dias", en: "days" },
  score: { pt: "pontos", en: "points" },
  per_mn: { pt: "por milhão de habitantes", en: "per million inhabitants" },
  times: { pt: "vezes", en: "times" },
  years: { pt: "anos", en: "years" },
  per_woman: { pt: "filhos por mulher", en: "children per woman" },
  per_k: { pt: "por mil habitantes", en: "per 1,000 residents" },
  per_100k: { pt: "por 100 mil habitantes", en: "per 100,000 residents" },
  mbps: { pt: "Mbit/s", en: "Mbit/s" },
  per_k_wa: { pt: "por mil pessoas dos 15 aos 64 anos", en: "per 1,000 people aged 15–64" },
  per_100k_wa: { pt: "por 100 mil pessoas dos 15 aos 64 anos", en: "per 100,000 people aged 15–64" },
  per_mn_wa: { pt: "por milhão de pessoas dos 15 aos 64 anos", en: "per million people aged 15–64" },
};

/** What a chart's vertical axis measures: the series' unit, or the change on a
 *  year earlier for a series charted that way. */
export function axisLabel(unit: string, show: string, lang: Lang): string {
  if (show === "yoy") return lang === "pt" ? "variação homóloga, %" : "change on a year earlier, %";
  const a = AXIS[unit];
  if (!a) throw new Error(`no axis label for unit ${unit}`);
  return a[lang];
}

export function period(p: string, freq: Freq, lang: Lang, style: "long" | "short" = "long"): string {
  const y = p.slice(0, 4);
  if (freq === "A") return y;
  if (freq === "Q") {
    const q = p.slice(6);
    if (lang === "en") return `Q${q} ${y}`;
    return style === "long" ? `${q}.º trimestre de ${y}` : `${q}.º trim. ${y}`;
  }
  if (freq === "S") {
    const h = p.slice(6);
    if (lang === "en") return `H${h} ${y}`;
    return style === "long" ? `${h}.º semestre de ${y}` : `${h}.º sem. ${y}`;
  }
  const m = +p.slice(5, 7) - 1;
  if (freq === "M") {
    if (style === "short") return `${MONTHS_SHORT[lang][m]} ${y}`;
    return lang === "pt" ? `${MONTHS[lang][m]} de ${y}` : `${MONTHS[lang][m]} ${y}`;
  }
  const d = +p.slice(8, 10);
  if (style === "short") return `${d} ${MONTHS_SHORT[lang][m]} ${y}`;
  return lang === "pt" ? `${d} de ${MONTHS[lang][m]} de ${y}` : `${d} ${MONTHS[lang][m]} ${y}`;
}

/** "Sábado, 28 de Novembro de 2026" in Lisbon time. */
export function longDate(d: Date, lang: Lang): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Lisbon", year: "numeric", month: "2-digit", day: "2-digit", weekday: "short",
  }).formatToParts(d);
  const get = (k: string) => parts.find((x) => x.type === k)!.value;
  const wd = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(get("weekday"));
  const day = +get("day");
  const m = +get("month") - 1;
  const y = get("year");
  return lang === "pt"
    ? `${WEEKDAYS.pt[wd]}, ${day} de ${MONTHS.pt[m]} de ${y}`
    : `${WEEKDAYS.en[wd]} ${day} ${MONTHS.en[m]} ${y}`;
}

export function timeLisbon(d: Date): string {
  return new Intl.DateTimeFormat("pt-PT", { timeZone: "Europe/Lisbon", hour: "2-digit", minute: "2-digit" }).format(d);
}

/** A moment's calendar day in Lisbon: "2026-11-29". */
export function lisbonDay(d: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Lisbon", year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

/** Calendar days in Lisbon from `then` to `now`: 0 the same day, 1 the day before. */
function daysBetween(then: Date, now: Date): number {
  const n = (day: string) => Date.UTC(+day.slice(0, 4), +day.slice(5, 7) - 1, +day.slice(8, 10)) / 86400e3;
  return Math.round(n(lisbonDay(now)) - n(lisbonDay(then)));
}

/** "hoje", "ontem", "há 3 dias" / "today", ...: calendar days in Lisbon. The
 *  build writes it against its own time; the browser rewrites it against the
 *  reader's (scripts/interact.ts). */
export function ago(iso: string, now: Date, lang: Lang): string {
  const days = daysBetween(new Date(iso), now);
  if (days <= 0) return lang === "pt" ? "hoje" : "today";
  if (days === 1) return lang === "pt" ? "ontem" : "yesterday";
  return lang === "pt" ? `há ${days} dias` : `${days} days ago`;
}

/** "Actualizado às 10:29", "Actualizado ontem às 23:32", "Actualizado a 27 de Novembro de 2026 às 23:32". */
export function updatedText(built: Date, now: Date, lang: Lang): string {
  const days = daysBetween(built, now);
  const time = timeLisbon(built);
  const on = period(lisbonDay(built), "D", lang);
  if (lang === "pt") return days <= 0 ? `Actualizado às ${time}` : days === 1 ? `Actualizado ontem às ${time}` : `Actualizado a ${on} às ${time}`;
  return days <= 0 ? `Updated at ${time}` : days === 1 ? `Updated yesterday at ${time}` : `Updated on ${on} at ${time}`;
}
