// The markup inside a chart's plot box, from its model. The build writes it into
// each card, and the browser writes it again when a reader picks another time
// range, so both draw the same chart. Styles: src/styles/plot.css.
import type { ChartModel } from "./chart";
import type { Freq, Lang } from "./data";
import { num, period, withUnit } from "./format";
import { COUNTRY } from "./i18n";

export interface PlotMeta {
  id: string;
  lang: Lang;
  freq: Freq;
  /** The unit and decimals of the values as charted, for the tooltip. */
  unit: string;
  digits: number;
  /** Names for lines that are not countries (the productivity section's factors); else COUNTRY. */
  names?: Record<string, string>;
}

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

export function plotHTML(m: ChartModel, meta: PlotMeta): string {
  const { id, lang } = meta;
  const name = (g: string) => meta.names?.[g] ?? COUNTRY[g]?.[lang] ?? g;
  const step = m.yTicks.length > 1 ? Math.abs(m.yTicks[1].v - m.yTicks[0].v) : 1;
  const tickDigits = Math.max(0, Math.min(2, -Math.floor(Math.log10(step) + 1e-9)));
  const hover = {
    ...m.hover,
    unit: meta.unit,
    digits: meta.digits,
    freq: meta.freq,
    lang,
    names: Object.fromEntries(Object.keys(m.hover.s).map((g) => [g, name(g)])),
  };
  // Named countries are labelled at the end of their lines, nudged apart (and
  // away from Portugal's end) so that labels never overlap.
  const GAP = 5.5;
  const taken = m.pt.end ? [m.pt.end.y] : [];
  const labels = m.lines
    .filter((l) => l.group === "named" && l.end)
    .sort((a, b) => a.end!.y - b.end!.y)
    .map((l) => {
      let y = l.end!.y;
      while (taken.some((u) => Math.abs(u - y) < GAP)) y += 1;
      taken.push(y);
      return `<span class="nl" style="left:${l.end!.x.toFixed(1)}%;top:${y.toFixed(1)}%">${esc(name(l.geo))}</span>`;
    })
    .join("");
  // "<" never appears raw inside the script element.
  const json = JSON.stringify(hover).replace(/</g, "\\u003c");
  const svg = [
    `<svg class="lines" viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">`,
    `<defs><linearGradient id="fill-${esc(id)}" x1="0" y1="0" x2="0" y2="1">`,
    `<stop offset="0" stop-color="var(--azul)" stop-opacity="0.22"/><stop offset="1" stop-color="var(--azul)" stop-opacity="0"/>`,
    `</linearGradient></defs>`,
    ...m.events.map((e) =>
      e.x1 === null
        ? `<line class="ev-line" x1="${e.x0 * 10}" x2="${e.x0 * 10}" y1="0" y2="1000"/>`
        : `<rect class="ev" x="${e.x0 * 10}" y="0" width="${(e.x1 - e.x0) * 10}" height="1000"/>`,
    ),
    ...m.yTicks.map((tk) => `<line x1="0" x2="1000" y1="${tk.y * 10}" y2="${tk.y * 10}" class="grid${tk.v === 0 ? " zero" : ""}"/>`),
    ...m.refs.map((r) => `<line x1="0" x2="1000" y1="${r.y * 10}" y2="${r.y * 10}" class="ref"/>`),
    m.area ? `<path d="${m.area}" class="area" fill="url(#fill-${esc(id)})"/>` : "",
    ...m.lines.map((l) => `<path d="${l.d}" class="ln g-${esc(l.group)}" data-geo="${esc(l.geo)}"/>`),
    // The country nearest the pointer, drawn darker over its faint line (scripts/interact.ts).
    m.lines.length ? `<path class="ln near" d=""/>` : "",
    `<path d="${m.pt.d}" class="ln pt"/>`,
    `</svg>`,
  ].join("");
  const yt = m.yTicks.map((tk) => `<span style="top:${tk.y}%">${num(tk.v, lang, tickDigits)}</span>`).join("");
  const xt = m.xTicks.map((tk) => `<span style="left:${tk.x}%">${tk.label}</span>`).join("");
  const refs = m.refs.map((r) => `<span class="ref-l" style="top:${r.y}%">${esc(r.label)}</span>`).join("");
  // A band's label is kept inside the band; a line's sits to its right, or to
  // its left in the chart's right half, where it would run past the edge.
  const evs = m.events
    .map((e) =>
      e.x1 === null
        ? `<span class="ev-l${e.x0 > 50 ? " left" : ""}" style="left:${e.x0}%">${esc(e.label)}</span>`
        : `<span class="ev-l band" style="left:${e.x0}%;max-width:${e.x1 - e.x0}%">${esc(e.label)}</span>`,
    )
    .join("");
  // Where Portugal's line leaves the frame, how far it went, at the edge.
  const off = m.offscale
    .map((o) => {
      const shift = o.x < 12 ? "0" : o.x > 88 ? "-100%" : "-50%";
      const text = `${o.side === "top" ? "↑" : "↓"} ${withUnit(o.v, meta.unit, lang, meta.digits)} (${period(o.p, meta.freq, lang, "short")})`;
      return `<span class="off ${o.side}" style="left:${o.x}%;transform:translateX(${shift})">${esc(text)}</span>`;
    })
    .join("");
  const end = m.pt.end ? `<span class="end-dot" style="left:${m.pt.end.x}%;top:${m.pt.end.y}%"></span>` : "";
  return (
    svg +
    `<div class="yt" aria-hidden="true">${yt}</div>` +
    `<div class="xt" aria-hidden="true">${xt}</div>` +
    `<div class="marks" aria-hidden="true">${refs}${evs}${labels}${off}</div>` +
    end +
    `<div class="hover" aria-hidden="true"><div class="rule"></div><div class="tip"></div></div>` +
    `<script type="application/json" data-hover>${json}</script>`
  );
}
