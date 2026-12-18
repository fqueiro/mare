// Interactions that work with or without motion: dates against the reader's
// clock, the theme switch, the sticky section bar and its menu, the section
// highlight in the bar, chart tooltips, time ranges and the cards' link and
// citation.
import type { Fit } from "../lib/chart";
import type { Freq, Lang } from "../lib/data";
import { ago, lisbonDay, longDate, period, updatedText, withUnit } from "../lib/format";

const root = document.documentElement;
const pageLang: Lang = root.lang.startsWith("pt") ? "pt" : "en";

// Dates: the page is built every few hours, so what it says about "today" is
// rewritten against the reader's clock. The masthead gives the reader's date
// and when the page was built ("Actualizado ontem às 23:32"); relative dates
// ("hoje", "há 2 dias") are recomputed; "new" marks older than a day go; days
// of the calendar already past go.
{
  const now = new Date();
  const today = lisbonDay(now);
  document.querySelectorAll<HTMLElement>("[data-today]").forEach((e) => (e.textContent = longDate(now, pageLang)));
  document.querySelectorAll<HTMLTimeElement>("time[data-updated]").forEach((e) => {
    e.textContent = updatedText(new Date(e.dateTime), now, pageLang);
  });
  document.querySelectorAll<HTMLTimeElement>("time[data-ago]").forEach((e) => (e.textContent = ago(e.dateTime, now, pageLang)));
  document.querySelectorAll<HTMLElement>("[data-new]").forEach((e) => {
    e.hidden = now.getTime() - new Date(e.dataset.new!).getTime() >= 86400e3;
  });
  document.querySelectorAll<HTMLElement>("[data-day]").forEach((e) => {
    if (e.dataset.day! < today) e.hidden = true;
  });
}

// Theme: follow the system until the reader picks one; remember the pick.
document.querySelectorAll<HTMLButtonElement>("[data-theme-toggle]").forEach((b) =>
  b.addEventListener("click", () => {
    const dark = root.dataset.theme
      ? root.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try {
      localStorage.setItem("mare-theme", root.dataset.theme);
    } catch {}
  }),
);

// The section bar shows the small wordmark once the nameplate has scrolled away.
const bar = document.querySelector<HTMLElement>("[data-secbar]");
const plate = document.querySelector(".plate");
if (bar && plate) {
  new IntersectionObserver(([e]) => bar.classList.toggle("stuck", !e.isIntersecting), {
    rootMargin: "-1px 0px 0px 0px",
  }).observe(plate);
}

// The sections menu (narrower than a desk): the button opens the list under the
// bar; a choice, Escape, a tap outside or the button again closes it. While it
// is open the page behind holds still (html.menu-open), so a swipe on the list
// neither moves the page nor closes the list.
const menuBtn = document.querySelector<HTMLButtonElement>("[data-menu]");
const menu = document.getElementById("secmenu");
if (menuBtn && menu) {
  const setOpen = (open: boolean) => {
    menu.hidden = !open;
    menuBtn.setAttribute("aria-expanded", String(open));
    document.documentElement.classList.toggle("menu-open", open);
  };
  menuBtn.addEventListener("click", () => setOpen(menu.hidden));
  menu.addEventListener("click", (e) => {
    if ((e.target as HTMLElement).closest("a")) setOpen(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !menu.hidden) {
      setOpen(false);
      menuBtn.focus();
    }
  });
  document.addEventListener("pointerdown", (e) => {
    if (!menu.hidden && !menu.contains(e.target as Node) && !menuBtn.contains(e.target as Node)) setOpen(false);
  });
}

// Tabbing through the ticker: its CSS stops the band and makes it a row of its
// own; once that applies, the focused headline is centred in it, since the
// browser's own focus scroll can leave it cut off at the edge. Only the row
// scrolls: scrollIntoView would also move the page sideways on a phone.
const rail = document.querySelector<HTMLElement>("[data-ticker]");
rail?.addEventListener("focusin", (e) => {
  const a = e.target as HTMLElement;
  if (!a.matches(":focus-visible")) return;
  requestAnimationFrame(() => {
    const r = a.getBoundingClientRect();
    const q = rail.getBoundingClientRect();
    rail.scrollLeft += r.left + r.width / 2 - (q.left + q.width / 2);
  });
});

// Highlight the section in view, in the row and the menu, and name it on the
// menu button; none while the reader is above or between sections.
const spyLinks = [...document.querySelectorAll<HTMLElement>("[data-spy]")];
const current = document.querySelector<HTMLElement>("[data-current]");
const rowLink = (id: string) => document.querySelector<HTMLElement>(`.secnav [data-spy="${id}"]`);
const spy = new IntersectionObserver(
  (entries) => {
    for (const e of entries) {
      const mine = spyLinks.filter((a) => a.dataset.spy === e.target.id);
      if (!e.isIntersecting) {
        mine.forEach((a) => a.classList.remove("on"));
        if (current && !spyLinks.some((a) => a.classList.contains("on"))) current.textContent = current.dataset.default!;
        continue;
      }
      spyLinks.forEach((a) => a.classList.remove("on"));
      mine.forEach((a) => a.classList.add("on"));
      // The row's short label, with its number: "03 Preços".
      const label = rowLink(e.target.id)?.textContent?.replace(/\s+/g, " ").trim();
      if (current && label) current.textContent = label;
    }
  },
  { rootMargin: "-45% 0px -50% 0px" },
);
document.querySelectorAll("[data-section]").forEach((s) => spy.observe(s));

// Chart tooltips: the nearest period to the pointer; Portugal, the euro area,
// and the country nearest the pointer, whose line is traced while the tooltip
// is open.
interface Hover {
  p: string[];
  x: number[];
  s: Record<string, (number | null)[]>;
  role: Record<string, string>;
  yd: [number, number];
  unit: string;
  digits: number;
  freq: Freq;
  lang: Lang;
  names: Record<string, string>;
}

// The plot's current chart: read again after a redraw for another time range.
interface Parts {
  h: Hover;
  rule: HTMLElement;
  tip: HTMLElement;
  near: SVGPathElement | null;
}
const parts = new WeakMap<HTMLElement, Parts>();
function partsOf(plot: HTMLElement): Parts | null {
  let p = parts.get(plot);
  if (!p) {
    const src = plot.querySelector("script[data-hover]");
    if (!src?.textContent) return null;
    p = {
      h: JSON.parse(src.textContent),
      rule: plot.querySelector<HTMLElement>(".rule")!,
      tip: plot.querySelector<HTMLElement>(".tip")!,
      near: plot.querySelector<SVGPathElement>(".ln.near"),
    };
    parts.set(plot, p);
  }
  return p;
}

/** A country's line from the tooltip data, in the plot's 1000-unit box. */
function trace(h: Hover, g: string): string {
  const [lo, hi] = h.yd;
  let d = "";
  let pen = false;
  h.s[g].forEach((v, i) => {
    if (v === null) {
      pen = false;
      return;
    }
    d += `${pen ? "L" : "M"}${Math.round(h.x[i] * 10)} ${Math.round(((hi - v) / (hi - lo)) * 1000)}`;
    pen = true;
  });
  return d;
}

// A tooltip opened by a tap stays until the reader taps elsewhere or scrolls:
// on a touch screen the finger lifting would otherwise close it at once.
let pinned: HTMLElement | null = null;
const unpin = () => {
  if (pinned) leave(pinned);
  pinned = null;
};
document.addEventListener("pointerdown", (ev) => {
  if (pinned && !pinned.contains(ev.target as Node)) unpin();
});
addEventListener("scroll", unpin, { passive: true });

function leave(plot: HTMLElement) {
  plot.classList.remove("hovering");
}

const COLOUR: Record<string, string> = { pt: "var(--azul)", reference: "var(--ink)", named: "var(--ink-2)", europe: "var(--ink-3)" };

function move(plot: HTMLElement, ev: PointerEvent) {
  const pp = partsOf(plot);
  if (!pp) return;
  const { h, rule, tip, near: nearPath } = pp;
  const fmt = (v: number | null) => (v === null ? "–" : withUnit(v, h.unit, h.lang, h.digits));
  const dot = (g: string) => `<i style="display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:${COLOUR[h.role[g]] ?? COLOUR.europe}"></i>`;
  const r = plot.getBoundingClientRect();
  const px = ((ev.clientX - r.left) / r.width) * 100;
  const py = ((ev.clientY - r.top) / r.height) * 100;
  let i = 0;
  let best = Infinity;
  h.x.forEach((x, j) => {
    const d = Math.abs(x - px);
    if (d < best) {
      best = d;
      i = j;
    }
  });
  const vAtPointer = h.yd[1] - (py / 100) * (h.yd[1] - h.yd[0]);
  let near = "";
  let nd = Infinity;
  for (const [g, vs] of Object.entries(h.s)) {
    if (g === "PT" || h.role[g] === "reference" || vs[i] === null) continue;
    const d = Math.abs((vs[i] as number) - vAtPointer);
    if (d < nd) {
      nd = d;
      near = g;
    }
  }
  if (nearPath && nearPath.dataset.geo !== near) {
    nearPath.setAttribute("d", near ? trace(h, near) : "");
    nearPath.dataset.geo = near;
  }
  const rows = [["PT", h.s.PT[i]]] as [string, number | null][];
  const ref = Object.keys(h.s).find((g) => h.role[g] === "reference");
  if (ref) rows.push([ref, h.s[ref][i]]);
  if (near) rows.push([near, h.s[near][i]]);
  tip.innerHTML =
    `<div style="color:var(--ink-3);margin-bottom:2px">${period(h.p[i], h.freq, h.lang)}</div>` +
    rows
      .map(([g, v]) => `<div style="display:flex;justify-content:space-between;gap:1rem"><span>${dot(g)}${h.names[g] ?? g}</span><b>${fmt(v)}</b></div>`)
      .join("");
  const x = h.x[i];
  rule.style.left = `${x}%`;
  // Beside the rule, on the side with more room, and never past the plot's
  // edges (on a phone the tooltip is wider than half the chart).
  const at = (x / 100) * r.width;
  const tw = tip.offsetWidth;
  const want = x > 55 ? at - tw - 12 : at + 12;
  tip.style.left = `${Math.max(0, Math.min(want, r.width - tw))}px`;
  plot.classList.add("hovering");
}

document.querySelectorAll<HTMLElement>("[data-plot]").forEach((plot) => {
  plot.addEventListener("pointermove", (ev) => move(plot, ev));
  plot.addEventListener("pointerdown", (ev) => {
    if (ev.pointerType !== "mouse") {
      if (pinned && pinned !== plot) unpin();
      pinned = plot;
    }
    move(plot, ev);
  });
  plot.addEventListener("pointerleave", (ev) => {
    if (ev.pointerType === "mouse") leave(plot);
  });

  const card = plot.closest(".card");

  // Time ranges and the scale switch: the chart is redrawn by scripts/ranges.ts,
  // loaded on first use. The plot keeps the chosen span (data-years) and scale
  // (data-fit) so that each control redraws with the other's choice.
  const draw = async (b: HTMLButtonElement, years: number | undefined, fit: Fit, done: () => void) => {
    plot.classList.add("loading");
    try {
      const { redraw } = await import("./ranges");
      await redraw(plot, years, fit);
      parts.delete(plot);
      if (pinned === plot) pinned = null;
      plot.classList.remove("hovering");
      done();
    } catch (e) {
      // The chart stays as it was; the failure is reported, not hidden.
      console.error(e);
      b.setAttribute("title", String(e));
    } finally {
      plot.classList.remove("loading");
    }
  };
  const yearsOf = (v: string | undefined) => (v === undefined ? undefined : v === "all" ? Infinity : Number(v));
  card?.querySelectorAll<HTMLButtonElement>(".ranges button").forEach((b) =>
    b.addEventListener("click", () => {
      if (b.getAttribute("aria-pressed") === "true") return;
      draw(b, yearsOf(b.dataset.years), (plot.dataset.fit as Fit) ?? "focus", () => {
        plot.dataset.years = b.dataset.years;
        card.querySelectorAll(".ranges button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      });
    }),
  );
  const fitBtn = card?.querySelector<HTMLButtonElement>("button[data-fit]");
  fitBtn?.addEventListener("click", () => {
    const fit: Fit = fitBtn.getAttribute("aria-pressed") === "true" ? "focus" : "all";
    draw(fitBtn, yearsOf(plot.dataset.years), fit, () => {
      plot.dataset.fit = fit;
      fitBtn.setAttribute("aria-pressed", String(fit === "all"));
    });
  });
});

// Question rows: a row opens its chart in place, drawn on first opening by
// scripts/ranges.ts. Its plot box was bound to the tooltips above while empty,
// and the tooltips read its data once it is drawn.
document.querySelectorAll<HTMLButtonElement>("[data-qrow]").forEach((btn) =>
  btn.addEventListener("click", async () => {
    const panel = document.getElementById(btn.getAttribute("aria-controls")!)!;
    const open = btn.getAttribute("aria-expanded") !== "true";
    btn.setAttribute("aria-expanded", String(open));
    panel.hidden = !open;
    const plot = panel.querySelector<HTMLElement>("[data-plot]")!;
    if (!open || plot.dataset.drawn) return;
    plot.classList.add("loading");
    try {
      const { redraw } = await import("./ranges");
      await redraw(plot);
      parts.delete(plot);
      plot.dataset.drawn = "1";
    } catch (e) {
      // The row says so rather than leaving an empty box.
      console.error(e);
      panel.querySelector<HTMLElement>(".fail")!.hidden = false;
    } finally {
      plot.classList.remove("loading");
    }
  }),
);

// Card actions: copy a link to the card, copy a citation. The CSV is a plain link.
document.querySelectorAll<HTMLElement>(".card .actions").forEach((bar) => {
  const card = bar.closest<HTMLElement>(".card")!;
  const said = bar.querySelector<HTMLElement>(".said")!;
  const url = `${location.origin}${location.pathname}#${card.id}`;
  const say = (text: string) => {
    said.textContent = text;
    setTimeout(() => {
      if (said.textContent === text) said.textContent = "";
    }, 2500);
  };
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      say(said.dataset.copied!);
    } catch {
      say(said.dataset.failed!);
    }
  };
  bar.querySelector('[data-act="link"]')?.addEventListener("click", () => {
    history.replaceState(null, "", `#${card.id}`);
    copy(url);
  });
  bar.querySelector('[data-act="cite"]')?.addEventListener("click", () => {
    const lang: Lang = document.documentElement.lang.startsWith("pt") ? "pt" : "en";
    const today = period(new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Lisbon" }), "D", lang);
    const src = card.dataset.src ? ` (${card.dataset.src})` : "";
    copy(`“${card.dataset.name}”, Maré${src}, ${said.dataset.accessed} ${today}, ${url}`);
  });
});

// Cards shown in turn (tracking.toml `variants`, such as research by field):
// each card of a group carries the same buttons; a button shows its card in the
// group's place and hides the others, and a link to a hidden card opens it.
{
  const show = (id: string) => {
    const target = document.getElementById(`s-${id}`);
    const buttons = target?.querySelectorAll<HTMLButtonElement>(".tabs [data-tab]");
    if (!target || !buttons?.length) return;
    buttons.forEach((b) => {
      const card = document.getElementById(`s-${b.dataset.tab}`);
      if (card) card.hidden = card !== target;
    });
  };
  document.addEventListener("click", (e) => {
    const b = (e.target as Element).closest<HTMLButtonElement>(".tabs [data-tab]");
    if (!b || b.getAttribute("aria-pressed") === "true") return;
    const id = b.dataset.tab!;
    show(id);
    document.getElementById(`s-${id}`)?.querySelector<HTMLButtonElement>(`.tabs [data-tab="${id}"]`)?.focus();
  });
  const fromHash = () => {
    const id = location.hash.match(/^#s-(.+)$/)?.[1];
    if (id && document.getElementById(`s-${id}`)?.hidden) show(id);
  };
  fromHash();
  addEventListener("hashchange", fromHash);
}
