"""The legibility test: every chart drawn by the site's own code, measured.

Each scene is drawn in the chart harness (site/harness, built and installed by
scripts/build_chart_harness.py), in a headless Chromium, at phone and desk widths
and in both languages, after the site's label layout has run. Errors: text
smaller than 11 px (10.5 for the source line), text running off the screen or
outside the chart, texts overlapping, a label that found no free place, a scene
the site would reject. Warnings: a line crossing a label of another colour.
The pictures it takes (light and dark) are what the approval email shows.

No network: the harness is served to the browser from its folder through
Playwright's request routing, so nothing listens on a port and nothing is fetched.
"""

import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlsplit

from .schema import FORMAT, SceneError, validate

WIDTHS = (360, 390, 768, 1280)
SHOT_WIDTHS = (390, 1280)
ORIGIN = "https://harness.mare"
CHROMIUM_ARGS = ["--no-sandbox", "--disable-dev-shm-usage", "--no-zygote"]


def harness_dir() -> Path:
    for p in (os.environ.get("MARE_CHART_HARNESS"), "/home/runner/chart-harness",
              str(Path.home() / ".local" / "share" / "mare" / "chart-harness")):
        if p and (Path(p) / "index.html").exists():
            return Path(p)
    raise RuntimeError("the chart harness is not installed: run scripts/build_chart_harness.py on the owner's machine")


def scenes_in(paths) -> list[tuple[str, Path, dict]]:
    """(id, file, scene) for every scene among the paths (files, or folders' *.json)."""
    files = []
    for p in map(Path, paths):
        files += sorted(p.glob("*.json")) if p.is_dir() else [p]
    out = []
    for f in files:
        try:
            s = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise RuntimeError(f"{f}: not readable JSON ({e})") from e
        if isinstance(s, dict) and s.get("format") == FORMAT:
            out.append((f.stem, f, s))
    if not out:
        raise RuntimeError(f"no scenes (JSON files with format {FORMAT!r}) in {list(map(str, paths))}")
    return out


def _serve(root: Path):
    root = root.resolve()

    def handler(route):
        path = urlsplit(route.request.url).path.lstrip("/") or "index.html"
        f = (root / path).resolve()
        if root not in f.parents and f != root or not f.is_file():
            return route.fulfill(status=404, body="not found")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix == ".js":
            ctype = "text/javascript"
        route.fulfill(status=200, body=f.read_bytes(), headers={"Content-Type": ctype})

    return handler


def _page(browser, width, harness):
    ctx = browser.new_context(viewport={"width": width, "height": 1200}, device_scale_factor=2)
    page = ctx.new_page()
    page.route(f"{ORIGIN}/**", _serve(harness))
    page.route(lambda url: not url.startswith(ORIGIN), lambda route: route.abort())
    page.goto(f"{ORIGIN}/index.html?theme=light")
    page.wait_for_function("typeof window.renderScene === 'function'")
    return page


def _shot(page, path: Path):
    box = page.locator("figure.scene").bounding_box()
    pad = 14
    page.screenshot(path=str(path), full_page=True,
                    clip={"x": max(0, box["x"] - pad), "y": max(0, box["y"] - pad), "width": box["width"] + 2 * pad, "height": box["height"] + 2 * pad})


ENGINES = ("chromium", "firefox", "webkit")


def _launch(p, engine):
    if engine == "chromium":
        return p.chromium.launch(args=CHROMIUM_ARGS)
    if engine in ENGINES:
        return getattr(p, engine).launch()
    raise ValueError(f"engine {engine!r} is not one of {ENGINES}")


def check(paths, out=None, widths=WIDTHS, langs=("pt", "en"), shots=True, engines=("chromium",)) -> list[dict]:
    """Test every scene in paths in each engine; write report.txt and pictures (from
    the first engine) to out (default: a check/ folder beside the first path); return
    the problems found, each with its engine.

    Inside the sealed environment only Chromium starts (Firefox's sandbox cannot nest
    in Claude's), so the analyst tests there in Chromium; the owner's machine tests in
    all three (scripts/test_charts.py), where a problem found in Firefox or WebKit
    (Safari) alone is the drawing code's, not the scene's."""
    from playwright.sync_api import Error as BrowserError
    from playwright.sync_api import sync_playwright

    scenes = scenes_in(paths)
    first = Path(paths[0])
    out = Path(out) if out else (first if first.is_dir() else first.parent) / "check"
    out.mkdir(parents=True, exist_ok=True)
    harness = harness_dir()
    problems: list[dict] = []
    valid = []
    for sid, f, s in scenes:
        try:
            validate(s, sid)
            valid.append((sid, s))
        except SceneError as e:
            problems.append({"chart": sid, "level": "error", "what": f"the site would reject it: {e}", "width": None, "lang": None,
                             "engine": None})
    with sync_playwright() as p:
        for engine in engines:
            _run_engine(p, engine, engine == engines[0] and shots, valid, widths, langs, harness, out, problems, BrowserError)
    lines = []
    for sid, _, _ in scenes:
        mine = [x for x in problems if x["chart"] == sid]
        errs = [x for x in mine if x["level"] == "error"]
        lines.append(f"{sid}: {len(errs)} errors, {len(mine) - len(errs)} warnings")
        for x in mine:
            at = f"{x.get('engine') or ''} {x['width']}px {x['lang']}".strip() if x.get("width") else "scene"
            other = f" / {x['other']!r}" if x.get("other") else ""
            lines.append(f"  {x['level']:7} {at:21} {x['what']}: {x.get('text', '')!r}{other}")
    report = f"engines: {', '.join(engines)}\n" + "\n".join(lines) + "\n"
    (out / "report.txt").write_text(report, encoding="utf-8")
    (out / "report.json").write_text(json.dumps(problems, ensure_ascii=False, indent=1), encoding="utf-8")
    print(report + f"pictures and report in {out}")
    return problems


def _run_engine(p, engine, shots, valid, widths, langs, harness, out, problems, BrowserError):
    browser = _launch(p, engine)
    try:
        for w in widths:
            page = _page(browser, w, harness)
            for sid, s in valid:
                for lang in langs:
                    try:
                        page.evaluate("async ([s, l, id]) => { await window.renderScene(s, l, id); }", [s, lang, sid])
                    except BrowserError as e:  # the site's own parser refused it
                        problems.append({"chart": sid, "level": "error", "what": f"the site's renderer refused it: {e}", "width": w,
                                         "lang": lang, "engine": engine})
                        continue
                    for pr in page.evaluate("window.checkScene()"):
                        problems.append({"chart": sid, "width": w, "lang": lang, "engine": engine, **pr})
                    if shots and w in SHOT_WIDTHS:
                        _shot(page, out / f"{sid}.{lang}.{w}.png")
                        if lang == "pt":
                            # Colours fade between themes (a map's regions in 0.45 s): wait them out.
                            page.evaluate("document.documentElement.dataset.theme = 'dark'")
                            page.wait_for_timeout(700)
                            _shot(page, out / f"{sid}.{lang}.{w}.dark.png")
                            page.evaluate("document.documentElement.dataset.theme = 'light'")
                            page.wait_for_timeout(700)
            page.context.close()
    finally:
        browser.close()


def preview(scene_path, png, width=390, lang="pt", theme="light"):
    """One picture of one chart, as a reader would see it."""
    from playwright.sync_api import sync_playwright

    (sid, _, s), = scenes_in([scene_path])
    with sync_playwright() as p:
        browser = p.chromium.launch(args=CHROMIUM_ARGS)
        try:
            page = _page(browser, width, harness_dir())
            page.evaluate("async ([s, l, id]) => { await window.renderScene(s, l, id); }", [s, lang, sid])
            if theme == "dark":
                page.evaluate("document.documentElement.dataset.theme = 'dark'")
                page.wait_for_timeout(700)
            _shot(page, Path(png))
        finally:
            browser.close()
    return Path(png)
