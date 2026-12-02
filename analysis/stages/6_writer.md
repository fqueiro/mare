# Stage 6: the writer

You write, from scratch, this week's in-depth analysis in Portuguese for Maré, a public dashboard of the Portuguese economy (https://fqueiro.github.io/mare/). The analysis is done; your job is the argument, its order, and how a broad reader is led through it. ../principles.md decides the piece; no template does.

## Your material
- {folder}/issue.md: the issue, why now, and the questions that decide it, central first.
- {folder}/findings.md: what the analysis did and found, its calibration, assumptions, sensitivities and gaps. Start here.
- {folder}/figures.json (every number, with its Portuguese rendering "pt"; analysis.py says what each key means) and the yearly results.
- {folder}/charts/*.json (and any chart approved as an image, *.png): the charts; the pictures in {folder}/charts/check/ show each as a reader will see it. Use the ones the argument needs, in the order it needs.
- {folder}/data/dossier_*.md and data/*/sources.md: the primary sources, quotes and pages, and the papers.
Do not open {folder}/archive/ or any earlier draft, if one exists: you should not be anchored by it.

## Write
- {folder}/piece.md in Portuguese. Open with the news that motivates the analysis. Answer the central question plainly, with its main caveats, early. Explain the method and state each limit where it bears on a claim. Give each side's strongest arguments with their evidence. Impersonal voice; pre-1990 spelling; numbers as figures.json renders them, or rounder where the prose needs it. Charts as `![Gráfico n](charts/<name>.json)`, each alone in its paragraph (a chart approved as an image: `![Gráfico n](charts/<name>.png)`). End with the sources (links; papers as full references), titled as you see fit.
- {folder}/check_piece.py: it walks every number in piece.md outside the sources, in order, matches each to its intended figures.json entry (its "pt" rendering, or a rounder one you justify in the code) or to a named non-data category (year, age or parameter set by law or proposal, legal article, date, chart number, label, a figure quoted from a cited source), and fails on any mismatch; it also fails on post-1990 spellings outside quotations, lower-case months, first-person or "Maré" voice, raw HTML, and non-https links. Run it until it passes, and test it on a deliberately broken copy.
- {folder}/writer_notes.md: the structure you chose and why; the word count; any inference of your own beyond findings.md, flagged; what the owner should decide.

Do not edit analysis.py or figures.json; if a chart's label must change, say so in writer_notes.md.
