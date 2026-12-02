// The chart harness: the site's own scene renderer, layout, styles and fonts on
// a page shaped like an analysis's column, for the legibility test and the
// approval email's pictures (analysis/charts, mare_charts.check). Built by
// scripts/build_chart_harness.py; never part of the published site.
import "@fontsource-variable/fraunces/full.css";
import "@fontsource-variable/instrument-sans/wdth.css";
import "@fontsource-variable/geist-mono/wght.css";
import "../src/styles/global.css";
import "../src/styles/scene.css";
import "./harness.css";
import { parseScene, sceneHTML, type MapGeo } from "../src/lib/scene";
import { initScene } from "../src/scripts/scene";

const MAPS = import.meta.glob("../src/data/maps/*.json", { eager: true, import: "default" }) as Record<string, MapGeo>;
const byId = new Map(Object.values(MAPS).map((m) => [m.id, m]));
const maps = (id: string) => byId.get(id) ?? null;

type Problem = { level: "error" | "warning"; what: string; text: string; other?: string };

declare global {
  interface Window {
    renderScene: (scene: unknown, lang: "pt" | "en", id: string) => Promise<void>;
    checkScene: () => Problem[];
    mapIds: () => string[];
  }
}

window.mapIds = () => [...byId.keys()];

window.renderScene = async (raw, lang, id) => {
  const scene = parseScene(raw, id, maps);
  document.documentElement.lang = lang;
  const root = document.getElementById("root")!;
  root.innerHTML = sceneHTML(scene, lang, id, maps);
  await document.fonts.ready;
  // The site's own start, without motion; measured once the layout has settled.
  const fig = root.querySelector<HTMLElement>("figure.scene")!;
  await initScene(fig, { motion: false });
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
};

const name = (el: Element) => (el.textContent || "").trim().slice(0, 60) || `<${el.className}>`;
const MIN_PX = { text: 11, source: 10.5 };

window.checkScene = () => {
  const fig = document.querySelector<HTMLElement>("figure.scene")!;
  const out: Problem[] = [];
  const vw = document.documentElement.clientWidth;
  const fr = fig.getBoundingClientRect();
  const texts = [
    ...fig.querySelectorAll<HTMLElement>(
      ".sc-title, .sc-sub, .sc-src, .sc-ytitle, .sc-xtitle, .sc-steps button, .sc-yt span, .sc-xt span:not([data-thinned]), .sc-l, .sc-legend li, .sc-play output",
    ),
  ];
  for (const t of texts) {
    const r = t.getBoundingClientRect();
    if (!r.width) continue;
    const px = parseFloat(getComputedStyle(t).fontSize);
    const min = t.classList.contains("sc-src") ? MIN_PX.source : MIN_PX.text;
    if (px < min - 0.01) out.push({ level: "error", what: `text smaller than ${min}px (${px.toFixed(1)}px)`, text: name(t) });
    if (r.left < -0.5 || r.right > vw + 0.5) out.push({ level: "error", what: "text runs off the screen", text: name(t) });
    else if (r.left < fr.left - 0.5 || r.right > fr.right + 0.5) out.push({ level: "error", what: "text runs outside the chart", text: name(t) });
    if (t.dataset.clash) out.push({ level: "error", what: "label found no free place", text: name(t) });
  }
  // Overlaps among the chart's own texts (title block and source excepted, which flow).
  const inner = texts.filter((t) => t.matches(".sc-yt span, .sc-xt span, .sc-l, .sc-ytitle, .sc-steps button, .sc-legend li"));
  const boxes = inner.map((t) => [t, t.getBoundingClientRect()] as const).filter(([, r]) => r.width > 0);
  for (let i = 0; i < boxes.length; i++)
    for (let j = i + 1; j < boxes.length; j++) {
      const [a, ra] = boxes[i], [b, rb] = boxes[j];
      const P = 1;
      if (ra.left < rb.right - P && rb.left < ra.right - P && ra.top < rb.bottom - P && rb.top < ra.bottom - P)
        out.push({ level: "error", what: "texts overlap", text: name(a), other: name(b) });
    }
  // Lines crossing a label of another colour: legible (labels have a halo) but worth a look.
  const labels = boxes.filter(([t]) => t.classList.contains("sc-l"));
  for (const p of fig.querySelectorAll<SVGPathElement>(".sc-ln")) {
    const m = p.getScreenCTM();
    if (!m) continue;
    const len = p.getTotalLength();
    const role = [...p.classList].find((c) => c.startsWith("r-"));
    for (let k = 0; k <= 160; k++) {
      const q = p.getPointAtLength((len * k) / 160);
      const x = m.a * q.x + m.c * q.y + m.e, y = m.b * q.x + m.d * q.y + m.f;
      const hit = labels.find(([t, r]) => !t.classList.contains(role ?? "") && x > r.left && x < r.right && y > r.top && y < r.bottom);
      if (hit) {
        out.push({ level: "warning", what: "a line crosses a label", text: name(hit[0]) });
        break;
      }
    }
  }
  const seen = new Set<string>();
  return out.filter((p) => {
    const k = `${p.level}|${p.what}|${p.text}|${p.other ?? ""}`;
    return seen.has(k) ? false : (seen.add(k), true);
  });
};
