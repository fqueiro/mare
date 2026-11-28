// Interactions that work with or without motion: the theme switch, the sticky
// section bar (its wordmark and edge fade), the section highlight in the bar,
// chart tooltips, legend focus, time ranges and the cards' link and citation.
import type { Freq, Lang } from "../lib/data";
import { period, withUnit } from "../lib/format";

const root = document.documentElement;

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

// The bar's row of links fades at the right edge while there is more to scroll to.
const row = document.querySelector<HTMLElement>(".secbar .secnav");
if (row) {
  const more = () => row.classList.toggle("more", row.scrollLeft + row.clientWidth < row.scrollWidth - 1);
  row.addEventListener("scroll", more, { passive: true });
  addEventListener("resize", more);
  document.fonts.ready.then(more);
  more();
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

// Highlight the section in view; none while the reader is above or between sections.
const links = new Map<string, HTMLElement>();
document.querySelectorAll<HTMLElement>("[data-spy]").forEach((a) => links.set(a.dataset.spy!, a));
const spy = new IntersectionObserver(
  (entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) {
        links.get(e.target.id)?.classList.remove("on");
        continue;
      }
      links.forEach((a) => a.classList.remove("on"));
      const a = links.get(e.target.id);
      if (a) {
        a.classList.add("on");
        // Scroll only the bar's own row: scrollIntoView would also move the
        // page back up to the sticky bar's place in the document. Positions
        // come from the boxes on screen, so the row's own scroll is counted.
        if (row) {
          const at = a.getBoundingClientRect().left - row.getBoundingClientRect().left + row.scrollLeft;
          const left = at - row.clientWidth / 2 + a.clientWidth / 2;
          row.scrollTo({ left: Math.max(0, left), behavior: "smooth" });
        }
      }
    }
  },
  { rootMargin: "-45% 0px -50% 0px" },
);
document.querySelectorAll("[data-section]").forEach((s) => spy.observe(s));

// Chart tooltips: the nearest period to the pointer; Portugal, the euro area,
// and the country whose line passes closest to the pointer.
interface Hover {
  p: string[];
  x: number[];
  s: Record<string, (number | null)[]>;
  yd: [number, number];
  unit: string;
  digits: number;
  freq: Freq;
  lang: Lang;
  names: Record<string, string>;
  groupOf: Record<string, string>;
}

// The plot's current chart: read again after a redraw for another time range.
interface Parts {
  h: Hover;
  rule: HTMLElement;
  tip: HTMLElement;
  paths: NodeListOf<SVGPathElement>;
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
      paths: plot.querySelectorAll<SVGPathElement>(".ln[data-geo]"),
    };
    parts.set(plot, p);
  }
  return p;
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
  plot.classList.remove("hovering", "focus");
  partsOf(plot)?.paths.forEach((p) => p.classList.remove("on"));
}

function move(plot: HTMLElement, ev: PointerEvent) {
  const pp = partsOf(plot);
  if (!pp) return;
  const { h, rule, tip, paths } = pp;
  const fmt = (v: number | null) => (v === null ? "–" : withUnit(v, h.unit, h.lang, h.digits));
  const dot = (g: string) => `<i style="display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:var(--${g === "PT" ? "azul" : h.groupOf[g] === "reference" ? "ink" : h.groupOf[g]})"></i>`;
  {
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
      if (g === "PT" || h.groupOf[g] === "reference" || vs[i] === null) continue;
      const d = Math.abs((vs[i] as number) - vAtPointer);
      if (d < nd) {
        nd = d;
        near = g;
      }
    }
    paths.forEach((p) => p.classList.toggle("on", p.dataset.geo === near));
    plot.classList.toggle("focus", !!near);
    const rows = [["PT", h.s.PT[i]]] as [string, number | null][];
    const ref = Object.keys(h.s).find((g) => h.groupOf[g] === "reference");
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

  // Legend: hovering or focusing a group brings its countries forward.
  const card = plot.closest(".card");
  card?.querySelectorAll<HTMLElement>(".legend li[data-g]").forEach((li) => {
    const g = li.dataset.g!;
    if (g === "pt") return;
    const on = () => {
      plot.classList.add("focus");
      partsOf(plot)?.paths.forEach((p) => p.classList.toggle("on", p.classList.contains(`g-${g}`)));
    };
    const off = () => leave(plot);
    li.addEventListener("pointerenter", on);
    li.addEventListener("focus", on);
    li.addEventListener("pointerleave", off);
    li.addEventListener("blur", off);
  });

  // Time ranges: the chart is redrawn by scripts/ranges.ts, loaded on first use.
  card?.querySelectorAll<HTMLButtonElement>(".ranges button").forEach((b) =>
    b.addEventListener("click", async () => {
      if (b.getAttribute("aria-pressed") === "true") return;
      const years = b.dataset.years === "all" ? Infinity : Number(b.dataset.years);
      plot.classList.add("loading");
      try {
        const { redraw } = await import("./ranges");
        await redraw(plot, years);
        parts.delete(plot);
        if (pinned === plot) pinned = null;
        plot.classList.remove("hovering", "focus");
        card.querySelectorAll(".ranges button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      } catch (e) {
        // The chart stays on its range; the failure is reported, not hidden.
        console.error(e);
        b.setAttribute("title", String(e));
      } finally {
        plot.classList.remove("loading");
      }
    }),
  );
});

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
