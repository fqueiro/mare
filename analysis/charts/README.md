# Native charts for the weekly analysis

A piece's charts are drawn by the site itself, in its own type, colours, dark theme, motion and tap-to-read, from a **scene**: a JSON file that says what to draw. You write scenes in Python with the `mare_charts` library, in `{python}`. A scene is data only: the site checks it and draws it, and runs nothing in it. Where a chart cannot be expressed as a scene, it may be an image (a PNG drawn with figtools) as an exception the owner approves; say why in your notes.

## The loop

1. Draw each chart with `Plot` or `Map` from the same code that computes its numbers, and save it as `charts/<name>.json`. Use the same `<name>` the piece cites: `![Gráfico 2](charts/<name>.json)`, in both languages, since one scene holds both.
2. Run the legibility test, which draws every chart with the site's own code at 360, 390, 768 and 1280 pixels, in both languages:

       {python} -m mare_charts check charts/

   It reports errors (text under 11 px, text off the screen or outside the chart, texts overlapping, a label with no free place, a scene the site would reject) and warnings (a line crossing a label of another colour). Fix every error and every warning you can, and run it again until it reports no errors.
3. Open the pictures it writes in `charts/check/` (`<name>.<lang>.<width>.png`, and `.dark.png`) and look at them as a reader on a phone would: is the point of the chart visible at a glance, are the labels where the eye needs them? The test catches collisions, not judgement.

## Plots

```python
from mare_charts import Plot, T, fmt

p = Plot(T("Saldo do sistema previdencial", "Balance of the contributory system"),
         subtitle=T("Receitas menos despesas correntes, em % do PIB", "Revenue minus current expenditure, % of GDP"),
         source=T("Projecção oficial: OE2027, Gráfico 2.25. Propostas: ...", "Official projection: 2027 State Budget, Chart 2.25. Proposals: ..."),
         alt=T("A projecção oficial passa a défice por volta de 2042; ...", "The official projection turns to deficit around 2042; ..."))
p.x(2027, 2070, ticks=[2030, 2040, 2050, 2060, 2070])                 # years: labels as written
p.y(-1.6, 2.2, ticks=[-1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2], fmt=lambda v: fmt(v, 1), title=T("% do PIB", "% of GDP"))
p.rule("y", 0)                                                        # the zero line
p.steps(T("Projecção oficial", "Official projection"), T("Chega", "Chega"), T("PL 679", "PL 679"))
p.readout_at(years)                                                   # where a tap snaps
p.line(years, official, role="main", label=T("Projecção oficial", "Official projection"), weight="bold", step=0,
       readout=(T("Oficial", "Official"), lambda v: fmt(v, 2, "%")))
p.band(years, lo, hi, role="accent-1", step=1)                        # a range of assumptions
p.line(years, chega, role="accent-1", label=T("Chega", "Chega"), step=1, readout=(T("Chega", "Chega"), lambda v: fmt(v, 2, "%")))
p.note(2038, 0, T("défice a partir de 2038", "deficit from 2038"), role="accent-1", place="below", step=1)
p.save("charts/4_saldo.json")
```

- **Marks.** `line` (None leaves a gap; `stairs=True` holds each value until the next point, for a legal age or a tax rate; `label` is written at its end, or `(T, "start")`, or `(T, (x, y), place)`), `band` (between two lines), `bar` (one bar; `dir="up"` or `"right"`; `value` written at its end), `point`, `interval` (a confidence interval or range, with caps), `rule` (a line across at a value: zero, a target, a date), `span` (a shaded stretch: a recession, a policy's months), `note` (text at a point; `place` = above, below, left, right, center, or above-start: above the point, starting at it). A note the layout has to move away from its point gets a thin line back to it.
- **Categories.** `columns(labels, values, value=lambda v: fmt(v, 1, "€"))` draws vertical bars with their values; `rows(labels, values, ...)` horizontal bars top to bottom, with `names="above"` to write each name above its bar instead of on the axis (long names on a phone); `grouped_columns(labels, [(name, values, role), ...])`. Bars of one category in another role: `roles=[...]`.
- **Two lines.** A "\n" in any label, value or category name breaks the line there: `T("+124\n(+0,04%)", "+124\n(+0.04%)")`.
- **Roles, not colours.** `main` (the series the story is about; the site's blue), `accent-1` (coral), `accent-2` (sea green), `accent-3` (amber), `accent-4` (slate), `context` (faint grey, for background series), `reference` (dark, for a benchmark; usually `dash=True`), `neutral` (rules and notes). The colours follow the site's theme; you never pick one.
- **Text.** Every text is `T(pt, en)`: Portuguese with the pre-1990 spelling, English British. `fmt(v, digits, unit, sign)` writes numbers in both languages (decimal comma and point, thousands separators, the minus sign); units `"%"`, `"pp"`, `"€"`, `"M€"`, `"mM€"`, `"x"`, or `T(...)` for a word. Tick labels default to years or to plain numbers with the step's decimals; pass `fmt=` or `labels=` otherwise. Numbers in a chart that the text quotes come from figures.json's renderings.
- **Steps.** A chart that tells its story in stages (the baseline, then one proposal, then another) gives each mark `step=k` and names the steps with `steps(...)`. The steps play in turn when the chart comes into view; buttons let the reader replay them. Without steps, everything appears together.
- **Readout.** `readout=(name, formatter)` on lines makes a tap (or the pointer) show every such line's value at the nearest of `readout_at`'s x values; `p.readout(name, x, values, formatter, role)` adds any other series (bars, a total not drawn). Bars, points and intervals take `tip=T(...)` for a tap.
- **Size.** `aspect=(desk, phone)` is the plot's height over its width (default 0.56 and 0.92). Line labels sit in a right gutter that takes at most a quarter of a phone's width and wraps them: keep them short ("Chega", not "Proposta do Chega, 30 Nov.").

## Maps

```python
from mare_charts import Map, T, fmt, quantile_breaks

m = Map("pt-nuts3-2024", T("Taxa de desemprego, 2025", "Unemployment rate, 2025"), source=T("INE.", "INE."), alt=T(...))
breaks = [6, 8, 10, 12]
m.choropleth(values,                                   # {region code: value or None}
             breaks=breaks,
             legend=[T("< 6%", "< 6%"), T("6–8%", "6–8%"), T("8–10%", "8–10%"), T("10–12%", "10–12%"), T("≥ 12%", "≥ 12%")],
             tip=lambda code, name, v: T(f"{name['pt']}: {fmt(v, 1, '%')['pt']}", f"{name['en']}: {fmt(v, 1, '%')['en']}"),
             scheme="seq", missing=T("sem dados", "no data"))
m.frames([(T("2015", "2015"), values_2015), (T("2020", "2020"), values_2020), (T("2025", "2025"), values)])   # optional: played in turn
m.label("PT1A0", T("Grande Lisboa", "Greater Lisbon"))
m.save("charts/desemprego.json")
```

Base maps: `pt-nuts2-2021`, `pt-nuts3-2021`, `pt-nuts2-2024`, `pt-nuts3-2024` (Portugal's NUTS regions in each classification; use the one the data are published in), `pt-municipios` (the 308 municipalities, INE's four-digit codes), `europe` (countries, Eurostat's codes: EL for Greece). `base_map(id)["regions"]` lists codes and names. `scheme="div"` colours two sides of a neutral middle class (an odd number of classes, the middle one neutral) for values above and below a reference. The boundaries' attribution is added to the source line by the site.

## What the site will not take

Fields it does not know, numbers that are not finite, texts missing a language or longer than 400 characters, ticks outside their axis, a region code its map lacks, more than 400 marks or 5,000 points a line. `save()` checks all of this before writing, as the site does before publishing.
