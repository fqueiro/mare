# Maré

A running read on the Portuguese economy: growth, jobs, prices, housing, interest rates, public finances and convergence with Europe, updated as the numbers are published. In Portuguese and English at **https://fqueiro.github.io/mare/**.

## How it works

- [`tracking.toml`](tracking.toml) lists every series the dashboard tracks: its source, frequency and how late a new value may be before it is marked overdue.
- A GitHub Actions workflow ([`update.yml`](.github/workflows/update.yml)) fetches the series from the official sources several times a day, stores them on the [`data`](../../tree/data) branch, and rebuilds and publishes the site when anything changes.
- A series whose source fails or stops updating keeps its last published value on the page, with its date and an overdue mark, until it is current again; the owner's daily check reports a lasting problem for fixing.
- Sentences under the figures are written by rule from the data. The daily briefing is written with the help of an AI model and its figures are checked against the data before publication; past briefings are archived, with an RSS feed in each language.
- Once a week an in-depth analysis of an issue in public debate is published in both languages ([`analysis/method.md`](analysis/method.md)), written with the help of an AI model, its figures checked against its data and sources, and approved by the owner; the analyses are archived, with an RSS feed in each language, and the newest leads the front page for a week.
- Every chart's data can be downloaded as CSV, and a table lists every series on one page.

## Sources

Statistics Portugal (INE), Banco de Portugal (BPstat), Eurostat and the European Central Bank, among others; each chart links to its source.

## Running it locally

```sh
uv run python -m mare.fetch --data ~/.local/share/mare/data   # fetch the series
uv run python scripts/build_local.py                           # build the site
cd ~/.local/share/mare/build/site && npx astro preview         # http://localhost:4321/mare/
```
