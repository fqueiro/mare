// The release calendar (calendar.json, written by mare.calendar) and the cards
// its releases feed. A release is tied to a card by its source and title, by
// the rules below, first match wins; a release no card draws (culture or
// hospital statistics, say) stays unlinked.
import { readJSON, type Data, type Lang, type Release } from "./data";

const RULES: [source: string, title: RegExp, card: string][] = [
  ["INE", /pre[çc]os na produ[çc][ãa]o industrial|industrial production price/i, "ppi_domestic"],
  ["INE", /^[íi]ndices? de produ[çc][ãa]o industrial|^industrial production index/i, "ipi"],
  ["INE", /pre[çc]os no consumidor|consumer price index/i, "cpi"],
  ["INE", /sector institucional|institutional sector|d[ée]fices? excessivos?|excessive deficit/i, "gg_balance"],
  ["INE", /contas nacionais trimestrais|quarterly national accounts/i, "gdp_yoy"],
  ["INE", /emprego e desemprego|employment and unemployment/i, "unemployment"],
  ["INE", /a(c)?tividade tur[íi]stica|tourism activity/i, "tourism_stays"],
  ["INE", /inqu[ée]ritos? de conjuntura|business and consumer surveys/i, "climate"],
  ["INE", /pre[çc]os da habita[çc][ãa]o|house price/i, "hpi"],
  ["INE", /avalia[çc][ãa]o banc[áa]ria|bank appraisal/i, "appraisal"],
  ["INE", /rendas? da habita[çc][ãa]o|housing rent/i, "rent"],
  ["INE", /obras licenciadas|building permits/i, "dwelling_permits"],
  ["INE", /remunera[çc][ãa]o bruta|gross (monthly )?earnings/i, "earnings"],
  ["INE", /com[ée]rcio a retalho|retail trade/i, "retail"],
  ["INE", /com[ée]rcio internacional|international trade statistics/i, "goods_exports"],
  ["Banco de Portugal", /d[íi]vida das administra[çc][õo]es p[úu]blicas/i, "gg_debt_gdp"],
  ["Banco de Portugal", /execu[çc][ãa]o or[çc]amental/i, "gg_budget_balance"],
  ["Banco de Portugal", /cr[ée]dito [àa] habita[çc][ãa]o/i, "mortgage_new"],
  ["Banco de Portugal", /^taxas de juro/i, "mortgage_rate"],
  ["Banco de Portugal", /indicadores coincidentes/i, "coinc_activity"],
  ["Banco de Portugal", /^balan[çc]a de pagamentos/i, "ca_gdp"],
  ["Banco de Portugal", /pre[çc]os no consumidor/i, "hicp"],
  ["Eurostat", /inflation/i, "hicp"],
  ["Eurostat", /^unemployment/i, "unemployment"],
  ["Eurostat", /^gdp/i, "gdp_qoq"],
  ["Eurostat", /^job vacanc/i, "vacancy_rate"],
  ["Eurostat", /^industrial production/i, "ipi"],
  ["Eurostat", /^retail trade/i, "retail"],
];

/** The id of the card a release feeds, or null. */
export function cardFor(r: Release, data: Data): string | null {
  for (const [src, re, id] of RULES) {
    if (r.source === src && (re.test(r.title_pt) || re.test(r.title_en))) {
      const s = data.series.find((x) => x.id === id);
      return s && !s.hide && (s.values.PT ?? []).length ? id : null;
    }
  }
  return null;
}

/** Releases from today on, in this language's listing (INE lists each language apart). */
export function upcoming(built: Date, lang: Lang): Release[] {
  const cal = readJSON<{ items: Release[] } | Release[]>("calendar.json");
  // No calendar yet (a new data branch): nothing is listed.
  const items = Array.isArray(cal) ? cal : (cal?.items ?? []);
  const today = built.toISOString().slice(0, 10);
  return items.filter((r) => r.date >= today && (!r.lang || r.lang === lang));
}
