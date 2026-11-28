// Motion. Runs only when the head script set data-motion="on" (no reduced-motion
// preference), and announces itself with "ready" so the head's failsafe stands
// down. Every element it hides it also reveals; text is in the HTML throughout.
// Elements wait with opacity 0, not visibility: hidden, so screen readers and the
// keyboard reach them before they are scrolled into view; focus reveals them.
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { SplitText } from "gsap/SplitText";
import type { Lang } from "../lib/data";
import { num, withUnit } from "../lib/format";
import { T } from "../lib/i18n";

const root = document.documentElement;

if (root.dataset.motion === "on") {
  root.dataset.motion = "ready";
  gsap.registerPlugin(ScrollTrigger, SplitText);
  const fontsOrTimeout = Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 1800))]);
  fontsOrTimeout.then(() => {
    try {
      start();
    } catch (err) {
      console.error(err);
      root.dataset.motion = "off";
      gsap.set("[data-reveal], [data-split]", { clearProps: "all", opacity: 1 });
    }
  });
  // A keyboard user tabbing into an element that has not been revealed yet sees
  // it at once, and its entrance, which the scroll to it would start, is skipped.
  document.addEventListener("focusin", (e) => {
    const r = e.target instanceof Element ? e.target.closest<HTMLElement>("[data-reveal], [data-split]") : null;
    if (!r) return;
    r.dataset.shown = "1";
    gsap.killTweensOf(r);
    gsap.set(r, { opacity: 1, y: 0 });
  });
}

const show = (el: Element | Element[] | NodeListOf<Element>) => gsap.set(el, { opacity: 1 });
/** Play an entrance on the elements not already shown by focus. */
function enter(els: Element[], from: gsap.TweenVars, to: gsap.TweenVars) {
  const todo = els.filter((el) => (el as HTMLElement).dataset.shown !== "1");
  if (todo.length) gsap.fromTo(todo, from, to);
}

function once(trigger: Element, fn: () => void, start = "top 88%") {
  ScrollTrigger.create({ trigger, start, once: true, onEnter: fn });
}

// ---------------------------------------------------------------- odometer

/** Roll each digit of `el` into place. `from` is the value to roll from, if known. */
function odometer(el: HTMLElement, from: number | null, delay = 0, dur = 1.5) {
  const finalText = el.textContent!.trim();
  const lang = (el.dataset.lang || "pt") as Lang;
  const digits = +(el.dataset.digits || 0);
  let startText: string | null = null;
  if (from !== null) {
    const s = num(from, lang, digits);
    const f = num(+el.dataset.value!, lang, digits);
    const candidate = finalText.replace(f, s);
    if (candidate.length === finalText.length && candidate !== finalText) startText = candidate;
  }
  el.textContent = "";
  const cols: { strip: HTMLElement; d: HTMLElement; end: number; start: number }[] = [];
  [...finalText].forEach((ch, i) => {
    if (!/\d/.test(ch)) {
      const s = document.createElement("span");
      s.textContent = ch;
      s.setAttribute("aria-hidden", "true");
      el.appendChild(s);
      return;
    }
    const d = document.createElement("span");
    d.className = "odo-d";
    d.setAttribute("aria-hidden", "true");
    const fin = document.createElement("span");
    fin.className = "odo-f";
    fin.textContent = ch;
    d.appendChild(fin);
    const strip = document.createElement("span");
    strip.className = "odo-s";
    for (let k = 0; k < 20; k++) {
      const n = document.createElement("span");
      n.textContent = String(k % 10);
      strip.appendChild(n);
    }
    d.appendChild(strip);
    el.appendChild(d);
    const target = +ch;
    const sd = startText && /\d/.test(startText[i]) ? +startText[i] : null;
    const start = sd === null ? 0 : sd;
    const end = sd === null ? 10 + target : target >= sd ? target : target + 10;
    cols.push({ strip, d, start, end });
  });
  // The digits are hidden from assistive technology; the figure is read from
  // this copy (an aria-label on a plain span is not exposed).
  const sr = document.createElement("span");
  sr.className = "sr-only";
  sr.textContent = finalText;
  el.append(sr);
  const n = cols.length;
  cols.forEach(({ strip, d, start, end }, j) => {
    if (start === end) {
      strip.remove();
      return;
    }
    d.classList.add("rolling");
    gsap.fromTo(
      strip,
      { yPercent: -(start / 20) * 100 },
      {
        yPercent: -(end / 20) * 100,
        duration: dur + (n - 1 - j) * 0.12,
        delay: delay + (n - 1 - j) * 0.05,
        ease: "expo.out",
        onComplete: () => {
          d.classList.remove("rolling");
          strip.remove();
        },
      },
    );
  });
}

function sinceVisit(el: HTMLElement): number | null {
  const key = el.dataset.key;
  if (!key) return null;
  const now = el.dataset.value!;
  let prev: string | null = null;
  try {
    prev = localStorage.getItem(key);
    localStorage.setItem(key, now);
  } catch {}
  if (prev === null || prev === now || Number.isNaN(+prev)) return null;
  return +prev;
}

// ---------------------------------------------------------------- start

function start() {
  const lang = (document.documentElement.lang.startsWith("pt") ? "pt" : "en") as Lang;

  // Lead headline: letters rise out of masked lines in a travelling wave, then the figures roll.
  const lead = document.querySelector<HTMLElement>('[data-split="lead"]');
  const leadFigs = lead ? [...lead.querySelectorAll<HTMLElement>("[data-odo]")] : [];
  if (lead) {
    const split = SplitText.create(lead, { type: "lines,words,chars", mask: "lines", ignore: "[data-odo]", aria: "auto" });
    show(lead);
    gsap.from(split.chars, {
      yPercent: 115,
      rotate: (i) => 8 * Math.sin(i / 3),
      duration: 1.15,
      ease: "back.out(1.6)",
      stagger: { each: 0.016, ease: "sine.inOut" },
    });
    // Each figure arrives with the letters just before it, then rolls.
    leadFigs.forEach((f) => {
      const before = split.chars.filter((c) => c.compareDocumentPosition(f) & Node.DOCUMENT_POSITION_FOLLOWING).length;
      const at = 0.25 + before * 0.016;
      gsap.from(f, { yPercent: 70, opacity: 0, duration: 0.9, delay: at, ease: "power3.out" });
      odometer(f, null, at + 0.1, 1.8);
    });
    // Undo the split once letters and figures have landed, so the headline
    // reflows normally on resize; the HTML it restores holds the final values.
    gsap.delayedCall(4, () => split.revert());
  }

  document.querySelectorAll<HTMLElement>('[data-reveal="fade"]').forEach((el) => {
    const inLead = !!el.closest(".lead");
    if (inLead) {
      show(el);
      gsap.from(el, { y: 14, opacity: 0, duration: 0.9, delay: 0.5, ease: "power2.out" });
    } else {
      once(el, () => enter([el], { y: 18, opacity: 0 }, { y: 0, opacity: 1, duration: 0.9, ease: "power2.out" }));
    }
  });

  // Ridgeline (Prices section): when it scrolls into view, each wave rises from
  // its own baseline, the back row first, like the tide coming in.
  const ridges = document.querySelector<HTMLElement>('[data-reveal="ridges"]');
  if (ridges) {
    once(ridges, () => {
      show(ridges);
      const rows = [...ridges.querySelectorAll<SVGGElement>(".ridge")];
      const labels = [...ridges.querySelectorAll(".lbls span")];
      const tl = gsap.timeline({ delay: 0.1 });
      rows.forEach((g, i) => {
        const at = i * 0.075;
        tl.fromTo(g, { scaleY: 0, opacity: 0, svgOrigin: `0 ${g.dataset.base}` }, { scaleY: 1, opacity: 1, duration: 1.5, ease: "elastic.out(1, 0.75)", svgOrigin: `0 ${g.dataset.base}` }, at);
        if (labels[i]) tl.from(labels[i], { opacity: 0, x: -8, duration: 0.5 }, at);
      });
      tl.from(ridges.querySelectorAll(".years span"), { opacity: 0, duration: 0.6, stagger: 0.05 }, 0.4);
      const end = ridges.querySelector(".pt-end");
      if (end) tl.from(end, { opacity: 0, x: -10, duration: 0.7, ease: "back.out(2)" }, ">-0.6");
    }, "top 80%");
  }

  // Headline tiles: stagger in, then roll the figures (from the last visit's value when known).
  const tiles = [...document.querySelectorAll<HTMLElement>('[data-reveal="tile"]')];
  if (tiles.length) {
    once(tiles[0], () => {
      enter(tiles, { y: 26, opacity: 0 }, { y: 0, opacity: 1, duration: 0.9, ease: "power3.out", stagger: 0.07 });
      tiles.forEach((tile, i) => {
        const v = tile.querySelector<HTMLElement>("[data-odo]");
        if (v) {
          const prev = sinceVisit(v);
          odometer(v, prev, 0.15 + i * 0.07, 1.6);
          if (prev !== null) addSince(tile, v, prev, lang);
        }
        const sp = tile.querySelector(".spark");
        if (sp) gsap.fromTo(sp, { clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)", duration: 1.6, delay: 0.3 + i * 0.07, ease: "power2.inOut" });
      });
    }, "top 92%");
    tiles.forEach((tile) =>
      tile.addEventListener("pointerenter", () => {
        const ds = tile.querySelectorAll(".v .odo-d:not(.rolling)");
        gsap.fromTo(ds, { y: 0 }, { y: "-0.14em", duration: 0.22, ease: "sine.out", stagger: 0.04, yoyo: true, repeat: 1 });
      }),
    );
  }

  // Section titles: letters arrive soft and light and settle into firm type,
  // water into stone. The deks and cards follow.
  document.querySelectorAll<HTMLElement>('[data-split="section"]').forEach((h) => {
    const split = SplitText.create(h, { type: "chars", mask: "chars", aria: "auto" });
    once(h, () => {
      show(h);
      gsap.fromTo(
        split.chars,
        { yPercent: 105, fontVariationSettings: '"SOFT" 100, "WONK" 1, "wght" 220' },
        {
          yPercent: 0,
          fontVariationSettings: '"SOFT" 0, "WONK" 0, "wght" 500',
          duration: 1.3,
          ease: "expo.out",
          stagger: { each: 0.04, ease: "sine.in" },
          onComplete: () => split.revert(),
        },
      );
    }, "top 85%");
  });

  document.querySelectorAll<HTMLElement>('[data-split="title"]').forEach((h) => {
    const split = SplitText.create(h, { type: "words", mask: "words", aria: "auto" });
    once(h, () => {
      show(h);
      gsap.from(split.words, { yPercent: 100, duration: 0.9, ease: "power4.out", stagger: 0.05, onComplete: () => split.revert() });
    });
  });

  // Chart cards: the figure rolls, the plot fills from left to right like the tide coming in.
  document.querySelectorAll<HTMLElement>(".card").forEach((card) => {
    const fig = card.querySelector<HTMLElement>(".card-fig [data-odo]");
    const plot = card.querySelector<HTMLElement>('[data-reveal="plot"]');
    once(card, () => {
      if (fig) odometer(fig, null, 0.1, 1.4);
      if (!plot) return;
      show(plot);
      const svg = plot.querySelector(".lines");
      const dot = plot.querySelector(".end-dot");
      const labels = plot.querySelectorAll(".yt span, .xt span");
      // Ends on the inset ChartCard.astro sets on .lines, which keeps lines off the text.
      gsap.fromTo(svg, { clipPath: "inset(-1% 100% -1% 0%)" }, { clipPath: "inset(-1% 0% -1% 0%)", duration: 1.8, ease: "power2.inOut", delay: 0.15 });
      gsap.from(labels, { opacity: 0, duration: 0.6, stagger: 0.03, delay: 0.2 });
      if (dot) gsap.from(dot, { scale: 0, duration: 0.6, ease: "back.out(3)", delay: 1.7 });
    }, "top 85%");
  });

  // Question and topic cards rise in turn as their row comes into view.
  ScrollTrigger.batch('[data-reveal="q"]', {
    start: "top 90%",
    once: true,
    onEnter: (els) => enter(els, { y: 30, opacity: 0 }, { y: 0, opacity: 1, duration: 0.9, ease: "power3.out", stagger: 0.1 }),
  });

  // Calçada bands slide with the scroll, two wave lengths across the screen.
  document.querySelectorAll<HTMLElement>("[data-calcada] svg").forEach((svg) => {
    gsap.fromTo(svg, { x: 0 }, { x: -240, ease: "none", scrollTrigger: { trigger: svg, start: "top bottom", end: "bottom top", scrub: 0.6 } });
  });
}

/** "↗ +7 p.b. desde a sua última visita", in the unit of the tile's other changes (data-dunit). */
function addSince(tile: HTMLElement, v: HTMLElement, prev: number, lang: Lang) {
  const now = +v.dataset.value!;
  const unit = v.dataset.dunit!;
  const bp = unit === "bp";
  const digits = bp ? 0 : +(v.dataset.digits || 0);
  const diff = (now - prev) * (bp ? 100 : 1);
  const p = document.createElement("p");
  p.className = "since";
  p.textContent = `${diff > 0 ? "↗" : "↘"} ${withUnit(diff, unit, lang, digits, true)} ${T[lang].sinceVisit}`;
  v.closest(".tile-fig")?.after(p);
  gsap.from(p, { opacity: 0, y: 6, delay: 1.6, duration: 0.6 });
}
