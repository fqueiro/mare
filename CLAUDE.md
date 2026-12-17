# Description

Maré is a public dashboard of the Portuguese economy, in Portuguese and English, at https://fqueiro.github.io/mare/: official series fetched as they are published, Portugal against sixteen European economies and the euro area, and a daily briefing on the topics in the news. The owner decides what is tracked; design and implementation are delegated.

# Layout

- [`tracking.toml`](tracking.toml): what is tracked, the file the owner edits; fetchers, page, staleness checks and briefing all read it.
- `mare/`: the Python fetchers, one module per source in `mare/sources/`, and the run check.
- `site/`: the Astro site; `src/lib` computes figures, charts and sentences at build time (`lib/chart.ts` and `lib/plot.ts` also run in the browser, which redraws a chart for another time range from `chart/<id>.json`), `src/scripts` holds motion and interactions.
- `analysis/`: the weekly in-depth analysis, dormant (scheduled tasks disabled; sealed WSL environment, sign-in token and site pages removed): its method, principles, stage briefs and chart library, with `mare/analysis_routine.py` and `scripts/publish_analysis.py`. Restart it only if the owner asks, as the `mare-analysis` skill says.
- The `data` branch holds the fetched series, `status.json` and the briefings, and is never merged into `main`; locally it is checked out at `~/.local/share/mare/data`.

# Conventions

- Never run npm or Astro in `site/`: npm replaces a junctioned `node_modules` with a real folder that Dropbox uploads and locks. Build with `uv run python scripts/build_local.py`, which builds a mirror in `~/.local/share/mare/build`.
- Portuguese text uses the pre-1990 spelling (actualizado, actividade, perspectivas, sector).
- The share images and icons in `site/public` are rendered by `scripts/og/make_og.py`, which repeats the taglines of `src/lib/i18n.ts`: run it again when they or `favicon.svg` change.
- Sources are official statistics first; data from platforms and firms (GitHub, Ookla, OpenAlex, AI vendors' usage data) are admitted when the card says what they measure and how a country is assigned. PORDATA is never a source.
- The repository is public and the site unsigned: commit messages and files say "the owner", never a personal name.
- A failing or stale source keeps its last good value on the page, dated and marked overdue; the run does not fail for it. The daily briefing task's health check (`mare/health.py`) hands a lasting problem to Hal as a `[mare]` alert file, and Hal's morning routine fixes it; a failed run means broken code, which GitHub emails. A source that refuses GitHub's servers, or is too heavy for every run, is marked `runner = "local"` and fetched by the daily briefing task on the owner's machine.
