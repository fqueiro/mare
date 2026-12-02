# Principles of Maré's analyses

Every stage of a weekly analysis reads these. They decide what a piece contains and how it is argued; no template decides its sections. Two drafts failed before these were written down: one described a data release instead of analysing the issue, and one avoided the proposal's economics in the name of neutrality.

1. **Start from the issue.** A piece takes an issue in public debate (a proposal, a contested claim, a policy) and says what is at stake and why it matters now. It opens with the news that motivates it, so the reader knows who proposed or claimed what before any figure.
2. **Answer the questions that decide the debate, the central one first.** The analysis is organised around the analytical questions the issue turns on, chosen before the data are searched; the data serve the questions, never the reverse. A causal design is used where it helps answer them, and is never the goal.
3. **Explain the method where the reader needs it,** in plain words, with the key assumptions and how much the result depends on them.
4. **State the limits next to the claims they qualify:** what the evidence cannot show, and what would change the conclusion. No separate boxes of methods or caveats unless a short note genuinely serves the reader.
5. **Draw the conclusions the evidence supports, plainly.** Findings that follow from the evidence are required, including uncomfortable ones. Policy recommendations and verdicts on parties or people are out.
6. **Give each side's strongest arguments** with the evidence that bears on them, as fairly for the proposal as against it.
7. **Make every number traceable.** Every figure in the text comes from the analysis's figures.json, written by its script, or appears verbatim in a cited source; the text does no arithmetic of its own. Cite only sources actually read; research papers are cited with their setting and finding, from a copy that was opened.
8. **Write for a broad reader:** plain language, short sentences, rounder numbers in the prose, charts carrying the detail. The voice is impersonal, in the charts as in the text: never "a Maré", "nós", "nas contas da Maré", "modelo da Maré"; write "o modelo", "admite-se", or state the result. Nothing is credited or attributed to Maré.
9. **Let length and structure follow the argument.** Title, opening, headings and length are chosen for the piece at hand.

## Language and form

- Portuguese is the primary language: the spelling before the 1990 Orthographic Agreement (actual, actividade, sector, projecto, direcção, objectivo, efectivo, perspectiva, excepção, óptimo, factura, facto, contracção, selecção, projecção; months capitalised). Quoted titles and quotations stay as published. Numbers: decimal comma, "mil milhões", a space as thousands separator for five or more digits.
- The English version is a faithful translation made after the Portuguese is approved: British spelling, decimal point, "billion", the same impersonal voice. Its numbers come from the same figures.json, rendered in English by code.
- Charts are native: scenes the site draws in its own type, colours, dark theme and motion, written with the mare_charts library by the code that computes their numbers, every text in both languages (its guide: `python -m mare_charts guide`). A new kind of chart is built from the library's elements. A chart those elements cannot express may be a PNG drawn with figtools, an exception the owner approves, with the reason given; what the format lacked goes in chart_requests.md for the owner. Charts are readable on a phone (the legibility test says so), with honest scales and projections marked as such. A chart's source line names the publishers of its data and calls the piece's own calculations "modelo" / "model"; charts carry no credit line.
- Pieces are credited to AI and approved by the owner before publication.

## What never leaves the analysis folder

Research copies (papers from institutional access, press articles, raw downloads) support the analysis but are not published. A published piece ships its text, its charts and its sources list, nothing else.
