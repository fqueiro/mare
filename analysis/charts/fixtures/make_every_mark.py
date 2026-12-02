"""A test fixture: one plot with every kind of mark, steps, a readout and the awkward cases
(negative bars, long labels, labels near each other, an interval, spans, notes), and one in rows.
Its numbers are invented; it is never published, only drawn by the chart tests.

    uv run python analysis/charts/fixtures/make_every_mark.py
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from mare_charts import Plot, T, fmt

years = list(range(2000, 2031))
a = [2 + 1.5 * math.sin(i / 4) for i in range(len(years))]
b = [v - 0.4 for v in a]
c = [v + 0.3 if y >= 2020 else None for v, y in zip(a, years, strict=True)]
def v(x):
    return fmt(x, 1, "%")

p = Plot(T("Todos os elementos, com nomes compridos de propósito", "Every mark, with deliberately long names"),
         subtitle=T("Dados inventados para os testes dos gráficos; nunca publicados", "Invented data for the chart tests; never published"),
         source=T("Teste.", "Test."), alt=T("Um gráfico de teste.", "A test chart."))
p.x(2000, 2030, ticks=[2000, 2005, 2010, 2015, 2020, 2025, 2030])
p.y(-1, 4.5, ticks=[-1, 0, 1, 2, 3, 4], title=T("% do PIB", "% of GDP"))
p.steps(T("Base", "Baseline"), T("Alternativa", "Alternative"), T("Projecção", "Projection"))
p.span("x", 2008, 2013, label=T("crise", "crisis"))
p.rule("y", 0)
p.rule("y", -0.45, role="reference", dash=True, label=T("meta de longo prazo", "long-run target"))
p.readout_at(years)
p.band(years, [x - 0.5 for x in a], [x + 0.5 for x in a], role="main")
p.line(years, a, role="main", label=T("Série principal com um nome comprido", "Main series with a long name"), weight="bold", readout=(T("Principal", "Main"), v))
p.line(years, b, role="accent-1", label=T("Alternativa próxima", "A close alternative"), step=1, readout=(T("Alternativa", "Alternative"), v))
p.line(years, c, role="accent-2", label=T("Projecção", "Projection"), dash=True, step=2, readout=(T("Projecção", "Projection"), v))
for y, val in ((2004, -0.6), (2012, 1.2), (2018, -0.3)):
    p.bar(y - 0.4, y + 0.4, 0, val, role="context", value=fmt(val, 1, sign=True), tip=T(f"{y}", f"{y}"))
p.point(2016, a[16], role="accent-1", label=(T("ponto marcado", "a marked point"), "end", "above"))
p.interval(2026, 1.0, 2026, 3.8, role="accent-3", tip=T("intervalo de 95%", "95% interval"))
p.note(2026, 4.1, T("incerteza", "uncertainty"), role="accent-3", place="above")
# A staircase, a value on two lines, and a note placed where it must move (a line back to its point).
p.line([2000, 2006, 2013, 2021, 2030], [3.0, 3.25, 3.25, 3.75, 3.75], role="accent-4", stairs=True, weight="thin",
       label=T("idade legal", "legal age"))
p.bar(2022 - 0.4, 2022 + 0.4, 0, 1.6, role="context", value=T("+1,6\n(+0,04%)", "+1.6\n(+0.04%)"))
p.note(2003, a[3], T("nota no meio das linhas", "a note among the lines"), role="accent-1", place="center")
p.readout(T("Barras", "Bars"), [2004, 2012, 2018], [-0.6, 1.2, -0.3], lambda x: fmt(x, 1, sign=True), role="context")
p.save(HERE / "every_mark.json")

r = Plot(T("Barras em linhas, com valores negativos", "Bars in rows, with negative values"), source=T("Teste.", "Test."),
         alt=T("Barras de teste.", "Test bars."))
names = ["Uma categoria com um nome bastante comprido", "Curta", "Outra categoria média", "Negativa", "Zero"]
vals = [12.5, 3.1, 7.8, -4.2, 0.0]
r.rows([T(n, n) for n in names], vals, value=lambda x: fmt(x, 1, "M€"), roles=["main", "accent-1", "main", "accent-2", "context"])
r.x(-6, 15, ticks=[-5, 0, 5, 10, 15])
r.rule("x", 0)
r.save(HERE / "every_row.json")

a2 = Plot(T("Barras em linhas, com os nomes por cima", "Bars in rows, names above"), source=T("Teste.", "Test."),
          alt=T("Barras de teste.", "Test bars."))
a2.rows([T(n, n) for n in names], vals, value=lambda x: fmt(x, 1, "M€"), names="above")
a2.x(-6, 15, ticks=[-5, 0, 5, 10, 15])
a2.rule("x", 0)
a2.save(HERE / "every_row_above.json")
print("wrote", HERE / "every_mark.json", HERE / "every_row.json", HERE / "every_row_above.json")
