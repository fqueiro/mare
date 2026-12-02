// The analyses' native charts in the browser (lib/scene.ts writes their HTML):
// labels laid out at the chart's actual size, steps and frames, the entrance
// motion and taps. The layout is also what the legibility test measures
// (site/harness), so it runs the same way there, without the motion.
//
// Layout, on load and whenever a chart's width changes: the y-tick gutter fits
// its widest tick; line labels sit in a right gutter sized to them (at most
// 38% of the chart, where they wrap), stacked so that none overlap; other
// labels try their own side first and then the others, and stay inside the
// figure; x ticks that would collide are thinned evenly. A label that finds no
// free place keeps its own and is marked data-clash, which the test reports.
import { gsap } from "gsap";
import { fillFor } from "../lib/scene";

type Box = { x: number; y: number; w: number; h: number };
// Any overlap counts: the legibility test (site/harness) allows none beyond a pixel.
const overlap = (a: Box, b: Box) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

function boxFor(place: string, ax: number, ay: number, w: number, h: number): Box {
  switch (place) {
    case "above":
      return { x: ax - w / 2, y: ay - h - 5, w, h };
    case "below":
      return { x: ax - w / 2, y: ay + 5, w, h };
    case "left":
      return { x: ax - w - 7, y: ay - h / 2, w, h };
    case "right":
      return { x: ax + 7, y: ay - h / 2, w, h };
    case "above-start":
      return { x: ax, y: ay - h - 4, w, h };
    default:
      return { x: ax - w / 2, y: ay - h / 2, w, h };
  }
}
const ALTERNATIVES: Record<string, string[]> = {
  above: ["above", "below", "right", "left"],
  below: ["below", "above", "right", "left"],
  left: ["left", "right", "above", "below"],
  right: ["right", "left", "above", "below"],
  center: ["center", "above", "below", "right", "left"],
  "above-start": ["above-start", "above", "below", "right"],
};

/** A note the layout moved away from its point gets a thin line back to it. */
const LEADER_PX = 18;

function leader(host: HTMLElement, ax: number, ay: number, b: Box) {
  const tx = Math.max(b.x, Math.min(ax, b.x + b.w)), ty = Math.max(b.y, Math.min(ay, b.y + b.h));
  const len = Math.hypot(tx - ax, ty - ay);
  if (len < LEADER_PX) return;
  const marks = host.querySelector<HTMLElement>(".sc-marks");
  if (!marks) return;
  const el = document.createElement("span");
  el.className = "sc-leader";
  el.style.left = `${ax.toFixed(1)}px`;
  el.style.top = `${ay.toFixed(1)}px`;
  el.style.width = `${(len - 3).toFixed(1)}px`;
  el.style.transform = `rotate(${Math.atan2(ty - ay, tx - ax).toFixed(4)}rad)`;
  marks.prepend(el);
}

function setBox(el: HTMLElement, b: Box) {
  el.style.left = `${b.x.toFixed(1)}px`;
  el.style.top = `${b.y.toFixed(1)}px`;
  el.dataset.laid = "1";
}

/** Lay out one chart's labels at its current size. */
export function layoutScene(fig: HTMLElement) {
  fig.querySelectorAll(".sc-leader").forEach((e) => e.remove());
  const plot = fig.querySelector<HTMLElement>(".sc-plot");
  if (plot) layoutPlot(fig, plot);
  const map = fig.querySelector<HTMLElement>(".sc-mapbox");
  if (map) layoutFree(map, [...map.querySelectorAll<HTMLElement>(".sc-l")], [], { x: 0, y: 0, w: map.clientWidth, h: map.clientHeight });
}

function layoutPlot(fig: HTMLElement, plot: HTMLElement) {
  const labels = [...plot.querySelectorAll<HTMLElement>(".sc-l")];
  for (const l of labels) {
    delete l.dataset.laid;
    delete l.dataset.clash;
    l.style.left = `${l.dataset.x}%`;
    l.style.top = `${l.dataset.y}%`;
    l.style.maxWidth = "";
  }
  // Gutters: the y ticks' widest, and the line labels' widest (capped).
  const yt = [...plot.querySelectorAll<HTMLElement>(".sc-yt span")];
  const figW = fig.clientWidth;
  // Long y labels (categories in rows) wrap within 42% of a phone's width, 30% of a desk's.
  const ylCap = Math.max(48, figW * (figW < 560 ? 0.42 : 0.3));
  for (const s of yt) s.style.maxWidth = `${Math.floor(ylCap)}px`;
  // Set as margins directly: a custom property's change was not always applied
  // before the size below was read (Firefox), which misplaced every label.
  const gl = Math.max(0, ...yt.map((s) => s.getBoundingClientRect().width));
  plot.style.marginLeft = `${Math.ceil(gl + 12)}px`;
  const ends = labels.filter((l) => l.classList.contains("k-end"));
  if (ends.length) {
    // On a phone the labels wrap into a quarter of the width, leaving the plot room.
    const cap = Math.max(72, figW * (figW < 560 ? 0.26 : 0.36));
    const natural = Math.max(...ends.map((l) => l.getBoundingClientRect().width));
    const w = Math.min(natural, cap);
    for (const l of ends) l.style.maxWidth = `${Math.floor(cap)}px`;
    plot.style.marginRight = `${Math.ceil(w + 12)}px`;
  } else plot.style.marginRight = "0.6rem";

  const W = plot.clientWidth, H = plot.clientHeight;
  const ax = (l: HTMLElement) => (+l.dataset.x! / 100) * W;
  const ay = (l: HTMLElement) => (+l.dataset.y! / 100) * H;
  const size = (l: HTMLElement) => {
    const r = l.getBoundingClientRect();
    return [r.width, r.height] as const;
  };
  // The frame labels must stay inside: from the plot's left edge (the y ticks'
  // gutter is theirs) to the figure's right edge, in the plot's coordinates.
  const pr = plot.getBoundingClientRect(), fr = fig.getBoundingClientRect();
  const frame: Box = { x: 0, y: -Infinity, w: fr.right - pr.left, h: Infinity };

  // Line labels: stacked in the right gutter, in the order of their anchors.
  const placed: Box[] = [];
  const stack = ends
    .map((l) => {
      const [w, h] = size(l);
      return { l, b: { x: ax(l) + 7, y: ay(l) - h / 2, w, h } };
    })
    .sort((a, b) => a.b.y - b.b.y);
  for (let i = 1; i < stack.length; i++) {
    const p = stack[i - 1].b, b = stack[i].b;
    if (b.y < p.y + p.h + 1) b.y = p.y + p.h + 1;
  }
  // Pushed past the bottom: shift the stack back up, keeping its order.
  const over = stack.length ? stack[stack.length - 1].b.y + stack[stack.length - 1].b.h - (H + 8) : 0;
  if (over > 0) {
    stack[stack.length - 1].b.y -= over;
    for (let i = stack.length - 2; i >= 0; i--) {
      const n = stack[i + 1].b, b = stack[i].b;
      if (b.y + b.h + 1 > n.y) b.y = n.y - b.h - 1;
    }
  }
  for (const { l, b } of stack) {
    b.x = Math.min(b.x, frame.x + frame.w - b.w);
    setBox(l, b);
    placed.push(b);
  }
  // Ticks count as taken space for the other labels.
  const taken = [...plot.querySelectorAll<HTMLElement>(".sc-yt span, .sc-xt span")].map((s) => {
    const r = s.getBoundingClientRect();
    return { x: r.left - pr.left, y: r.top - pr.top, w: r.width, h: r.height };
  });
  const rest = labels.filter((l) => !l.classList.contains("k-end"));
  const prio = (l: HTMLElement) => (l.classList.contains("k-value") ? 0 : l.classList.contains("k-note") ? 1 : 2);
  rest.sort((a, b) => prio(a) - prio(b));
  layoutFree(plot, rest, [...placed, ...taken], frame);
  thinTicks(plot);
}

/** Place labels at their anchors, trying the other sides when one overlaps. */
function layoutFree(host: HTMLElement, labels: HTMLElement[], placed: Box[], frame: Box) {
  const W = host.clientWidth, H = host.clientHeight;
  for (const l of labels) {
    if (l.classList.contains("k-rule")) {
      // A rule's label: above its line at the right end, then the left end, then the
      // middle, then below at each.
      const r = l.getBoundingClientRect();
      const [w, h] = [r.width, r.height];
      const across = l.dataset.axis !== "x";
      const ax = (+l.dataset.x! / 100) * W, ay = (+l.dataset.y! / 100) * H;
      const xs = [W - w - 4, 4, (W - w) / 2], ys = [2, H - h - 2, (H - h) / 2];
      const spots: Box[] = across
        ? [...xs.map((x) => ({ x, y: ay - h - 2, w, h })), ...xs.map((x) => ({ x, y: ay + 2, w, h }))]
        : [...ys.map((y) => ({ x: ax + 5, y, w, h })), ...ys.map((y) => ({ x: ax - w - 5, y, w, h }))];
      const free = spots.find((b) => b.x >= frame.x && !placed.some((q) => overlap(q, b)));
      if (!free) l.dataset.clash = "1";
      const b = free ?? spots[0];
      setBox(l, b);
      placed.push(b);
      continue;
    }
    if (l.classList.contains("k-span")) {
      // A span's label keeps its CSS place, inside the span's top; its box still counts.
      const r = l.getBoundingClientRect(), hr = host.getBoundingClientRect();
      const b = { x: r.left - hr.left, y: r.top - hr.top, w: r.width, h: r.height };
      if (placed.some((p) => overlap(p, b))) l.dataset.clash = "1";
      placed.push(b);
      continue;
    }
    const r = l.getBoundingClientRect();
    const [w, h] = [r.width, r.height];
    const ax = (+l.dataset.x! / 100) * W, ay = (+l.dataset.y! / 100) * H;
    const own = l.dataset.place || "center";
    let chosen: Box | null = null;
    for (const p of ALTERNATIVES[own] ?? [own]) {
      const b = boxFor(p, ax, ay, w, h);
      b.x = Math.max(frame.x, Math.min(b.x, frame.x + frame.w - w));
      if (!placed.some((q) => overlap(q, b))) {
        chosen = b;
        break;
      }
    }
    if (!chosen) {
      chosen = boxFor(own, ax, ay, w, h);
      chosen.x = Math.max(frame.x, Math.min(chosen.x, frame.x + frame.w - w));
      l.dataset.clash = "1";
    }
    setBox(l, chosen);
    placed.push(chosen);
    if (l.classList.contains("k-note")) leader(host, ax, ay, chosen);
  }
}

/** Numbers and years: hide every other x tick (then two of three...) until none
 *  collide. Category names are never hidden: each wraps within its slot, and the
 *  legibility test reports any that still collide. */
function thinTicks(plot: HTMLElement) {
  const ticks = [...plot.querySelectorAll<HTMLElement>(".sc-xt span")];
  ticks.forEach((t) => {
    delete t.dataset.thinned;
    t.style.maxWidth = "";
    t.style.whiteSpace = "";
  });
  if (ticks.some((t) => /\p{L}{2}/u.test(t.textContent ?? ""))) {
    const xs = ticks.map((t) => parseFloat(t.style.left));
    const slot = Math.min(...xs.slice(1).map((x, i) => x - xs[i]), Infinity);
    if (Number.isFinite(slot)) {
      const px = (slot / 100) * plot.clientWidth - 6;
      for (const t of ticks) {
        t.style.maxWidth = `${Math.max(40, Math.floor(px))}px`;
        t.style.whiteSpace = "pre-line";
        t.style.textAlign = "center";
      }
    }
    return;
  }
  for (let every = 1; every <= ticks.length; every++) {
    ticks.forEach((t, i) => (i % every === 0 ? delete t.dataset.thinned : (t.dataset.thinned = "1")));
    const shown = ticks.filter((t) => !t.dataset.thinned).map((t) => t.getBoundingClientRect());
    if (shown.every((r, i) => i === 0 || r.left >= shown[i - 1].right + 6)) return;
  }
}

// ---------------------------------------------------------------- steps and frames

function showSteps(fig: HTMLElement, upTo: number) {
  fig.querySelectorAll<HTMLElement>("[data-step]").forEach((el) => {
    if (el.tagName === "BUTTON") {
      const k = +el.dataset.step!;
      el.setAttribute("aria-pressed", String(k <= upTo));
      el.classList.toggle("now", k === upTo);
    } else el.classList.toggle("sc-off", +el.dataset.step! > upTo);
  });
}

interface Frames {
  scheme: "seq" | "div";
  n: number;
  f: { l: string; r: Record<string, [number | null, string]> }[];
}

function showFrame(fig: HTMLElement, fr: Frames, i: number) {
  const f = fr.f[i];
  fig.querySelectorAll<SVGPathElement>(".sc-rg").forEach((p) => {
    const v = f.r[p.dataset.code!];
    if (!v) return;
    p.style.fill = fillFor(fr.scheme, fr.n, v[0]);
    p.dataset.c = v[0] === null ? "" : String(v[0]);
    p.dataset.tip = v[1];
  });
  const out = fig.querySelector("output");
  if (out) out.textContent = f.l;
  const range = fig.querySelector<HTMLInputElement>(".sc-play input");
  if (range) range.value = String(i);
}

// ---------------------------------------------------------------- motion

const motionOn = () => ["on", "ready"].includes(document.documentElement.dataset.motion ?? "");

function enterStep(fig: HTMLElement, k: number, delay = 0) {
  const layer = fig.querySelector<SVGElement>(`.sc-layer[data-step="${k}"]`);
  const html = [...fig.querySelectorAll<HTMLElement>(`.sc-marks [data-step="${k}"]`)];
  if (layer) {
    const bars = [...layer.querySelectorAll<SVGRectElement>(".sc-bar")];
    if (layer.querySelector(".sc-ln, .sc-area, .sc-int"))
      gsap.fromTo(layer, { clipPath: "inset(-1% 100% -1% -0.6%)" }, { clipPath: "inset(-1% -0.6% -1% -0.6%)", duration: 1.5, ease: "power2.inOut", delay });
    bars.forEach((b, i) => {
      const base = +b.dataset.base!;
      const attrs = b.dataset.dir === "right" ? { x: base, width: 0 } : { y: base, height: 0 };
      gsap.from(b, { attr: attrs, duration: 0.9, ease: "power3.out", delay: delay + i * 0.06 });
    });
  }
  const dots = html.filter((e) => e.classList.contains("sc-dot") || e.classList.contains("sc-cap"));
  const labels = html.filter((e) => e.classList.contains("sc-l"));
  if (dots.length) gsap.from(dots, { scale: 0, duration: 0.5, ease: "back.out(3)", stagger: 0.03, delay: delay + 0.5 });
  if (labels.length) gsap.from(labels, { opacity: 0, duration: 0.6, stagger: 0.04, delay: delay + 0.9 });
}

function play(fig: HTMLElement) {
  const plot = fig.querySelector<HTMLElement>(".sc-plot");
  if (plot) {
    const n = +(plot.dataset.steps || 1);
    showSteps(fig, n > 1 ? 0 : n - 1);
    enterStep(fig, 0);
    for (let k = 1; k < n; k++)
      gsap.delayedCall(1.9 * k, () => {
        if (fig.dataset.touched) return;
        showSteps(fig, k);
        enterStep(fig, k);
      });
    return;
  }
  const regions = [...fig.querySelectorAll<SVGPathElement>(".sc-rg")];
  const framesEl = fig.querySelector("script[data-frames]");
  const fr: Frames | null = framesEl ? JSON.parse(framesEl.textContent!) : null;
  // Regions fill from west to east, like the tide coming in.
  const xs = regions.map((r) => r.getBBox().x);
  const lo = Math.min(...xs), hi = Math.max(...xs) || 1;
  if (fr) showFrame(fig, fr, 0);
  regions.forEach((r, i) => {
    const final = r.style.fill;
    r.style.fill = "var(--paper-2)";
    setTimeout(() => (r.style.fill = final), 80 + ((xs[i] - lo) / (hi - lo || 1)) * 900);
  });
  if (fr) {
    let i = 0;
    const tick = () => {
      if (fig.dataset.touched || ++i >= fr.f.length) return;
      showFrame(fig, fr, i);
      setTimeout(tick, 900);
    };
    setTimeout(tick, 1600);
  }
}

// ---------------------------------------------------------------- taps

function tipAt(host: HTMLElement, html: string, x: number, y: number) {
  const hov = host.querySelector<HTMLElement>(".sc-hover");
  const tip = hov?.querySelector<HTMLElement>(".tip");
  if (!hov || !tip) return;
  tip.innerHTML = html;
  const W = host.clientWidth;
  const tw = tip.offsetWidth;
  tip.style.left = `${Math.max(0, Math.min(x + 12, W - tw))}px`;
  tip.style.top = `${Math.max(0, y - tip.offsetHeight - 10)}px`;
  host.classList.add("hovering");
}
const escText = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

interface ReadoutData {
  x: number[];
  xl: string[];
  s: { n: string; r: string; v: (string | null)[] }[];
}

function bindTaps(fig: HTMLElement) {
  const plot = fig.querySelector<HTMLElement>(".sc-plot");
  const host = plot ?? fig.querySelector<HTMLElement>(".sc-mapbox");
  if (!host) return;
  const roEl = plot?.querySelector("script[data-readout]");
  const ro: ReadoutData | null = roEl ? JSON.parse(roEl.textContent!) : null;
  const hide = () => host.classList.remove("hovering");
  const at = (e: PointerEvent) => {
    const t = (e.target as Element).closest<HTMLElement | SVGElement>("[data-tip]");
    const r = host.getBoundingClientRect();
    const px = e.clientX - r.left, py = e.clientY - r.top;
    fig.querySelectorAll(".sc-rg.near").forEach((p) => p.classList.remove("near"));
    if (t && t.dataset.tip) {
      if (t.classList.contains("sc-rg")) t.classList.add("near");
      const rule = host.querySelector<HTMLElement>(".sc-hover .rule");
      if (rule) rule.style.opacity = "0";
      tipAt(host, `<p>${escText(t.dataset.tip)}</p>`, px, py);
      return;
    }
    if (!ro || !plot) return hide();
    const xp = (px / r.width) * 100;
    let i = 0;
    for (let k = 1; k < ro.x.length; k++) if (Math.abs(ro.x[k] - xp) < Math.abs(ro.x[i] - xp)) i = k;
    const rule = host.querySelector<HTMLElement>(".sc-hover .rule");
    if (rule) {
      rule.style.opacity = "";
      rule.style.left = `${ro.x[i]}%`;
    }
    const rows = ro.s
      .filter((s) => s.v[i] !== null)
      .map((s) => `<p class="r-${escText(s.r)}"><i></i>${escText(s.n)}: <b>${escText(s.v[i]!)}</b></p>`)
      .join("");
    tipAt(host, `<p class="x">${escText(ro.xl[i])}</p>${rows}`, (ro.x[i] / 100) * r.width, 12 + 0);
  };
  host.addEventListener("pointermove", (e) => e.pointerType === "mouse" && at(e));
  host.addEventListener("pointerdown", (e) => at(e));
  host.addEventListener("pointerleave", (e) => e.pointerType === "mouse" && hide());
  document.addEventListener("pointerdown", (e) => !host.contains(e.target as Node) && hide());
  fig.addEventListener("keydown", (e) => e.key === "Escape" && hide());
}

// ---------------------------------------------------------------- start

/** Lay the chart out now, and again whenever the figure's or the plot's size is
 *  no longer the one the last pass saw: a new width, a font arriving late, the
 *  gutters the layout itself sets. A pass that changes no size ends it. Resolves
 *  once the layout has settled (the harness waits for it before measuring). */
export function settleLayout(fig: HTMLElement): Promise<void> {
  const box = fig.querySelector<HTMLElement>(".sc-plot, .sc-mapbox");
  const size = () => `${fig.clientWidth}|${box ? `${box.clientWidth}x${box.clientHeight}` : ""}`;
  let laidAt = "";
  let queued = false;
  let settled: () => void = () => {};
  const done = new Promise<void>((r) => (settled = r));
  const lay = () => {
    layoutScene(fig);
    laidAt = size();
  };
  lay();
  const check = () => {
    if (queued) return;
    if (size() === laidAt) return settled();
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      lay();
      requestAnimationFrame(check);
    });
  };
  const ro = new ResizeObserver(check);
  ro.observe(fig);
  if (box) ro.observe(box);
  requestAnimationFrame(check);
  return done;
}

/** Start one chart: its layout, steps, frames, taps and, with motion, its entrance.
 *  Resolves once the layout has settled. */
export function initScene(fig: HTMLElement, opts: { motion: boolean }): Promise<void> {
  const settled = settleLayout(fig);
  fig.querySelectorAll<HTMLButtonElement>(".sc-steps button").forEach((b) =>
    b.addEventListener("click", () => {
      fig.dataset.touched = "1";
      showSteps(fig, +b.dataset.step!);
    }),
  );
  const framesEl = fig.querySelector("script[data-frames]");
  if (framesEl) {
    const fr: Frames = JSON.parse(framesEl.textContent!);
    const range = fig.querySelector<HTMLInputElement>(".sc-play input")!;
    const btn = fig.querySelector<HTMLButtonElement>(".sc-pp")!;
    range.addEventListener("input", () => {
      fig.dataset.touched = "1";
      showFrame(fig, fr, +range.value);
    });
    btn.addEventListener("click", () => {
      fig.dataset.touched = "";
      let i = 0;
      showFrame(fig, fr, 0);
      const tick = () => {
        if (fig.dataset.touched || ++i >= fr.f.length) return;
        showFrame(fig, fr, i);
        setTimeout(tick, 900);
      };
      setTimeout(tick, 900);
    });
  }
  bindTaps(fig);
  if (!opts.motion) return settled;
  const io = new IntersectionObserver(
    (es) => {
      if (!es.some((e) => e.isIntersecting)) return;
      io.disconnect();
      play(fig);
    },
    { rootMargin: "0px 0px -18% 0px" },
  );
  io.observe(fig);
  return settled;
}

// On the site: every chart on the page, after the fonts (labels are measured).
if (typeof document !== "undefined" && !(window as unknown as { __sceneHarness?: boolean }).__sceneHarness) {
  const figs = [...document.querySelectorAll<HTMLElement>("figure.scene")];
  if (figs.length) {
    const go = () => figs.forEach((f) => initScene(f, { motion: motionOn() }));
    Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 1500))]).then(go);
  }
}
