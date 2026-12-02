# Stage 7: final check and the approval summary

You check this week's piece before it goes to the owner for approval. Read ../principles.md, {folder}/issue.md, {folder}/findings.md, {folder}/writer_notes.md and {folder}/piece.md.

## Checks (each blocks)
1. Re-run analysis.py with `{python}` in a scratch copy and confirm figures.json is reproduced; run check_piece.py on piece.md and confirm it passes; confirm that the values the piece quotes from a chart (a year's cost, a peak, a crossing) are the values in its scene (charts/<name>.json; for a chart approved as an image, its figtools digest); run `{python} -m mare_charts check charts/` and confirm it reports no errors.
2. The opening and the first paragraphs answer the central question of issue.md directly, and say on what evidence and with which main caveats. A reader who stops there knows the answer.
3. No sentence draws a conclusion findings.md does not support; every inference flagged in writer_notes.md is either supported or removed; no recommendation or verdict on parties or people.
4. Each side's strongest argument appears with its evidence.
5. Sources: https links only, no raw HTML, every paper cited is in data/.
6. A reader who knows nothing of the debate can follow the piece: every projection, report, institution, person or proposal is introduced (what it is, whose, from when) where it first appears, not only later.
7. The charts, each opened (the pictures in charts/check/): titles, labels and source lines hold to the impersonal voice of principle 8, with no credit line and nothing attributed to Maré, in both languages.
If a check fails, write {folder}/final_fixes.md listing exactly what the writer must change, write neither summary.md nor meta.json, and stop; the routine gives the fixes to a fresh writer once.

## If all pass, write {folder}/summary.md and {folder}/meta.json
summary.md: in English, for the top of the approval email, readable in two minutes: the answer in a few sentences; the main caveats; what the owner should decide (from writer_notes.md, and anything you found); the run's cost if the routine gives it to you in {folder}/run_log.json. Plain Markdown: no HTML, no images, https links only.

meta.json, for the site's archive and front page: `{"slug": ..., "title_pt": ..., "dek_pt": ...}`. The slug is the piece's address: {date}- followed by two to five lower-case words of its subject, without accents, joined by hyphens (for example {date}-idade-da-reforma). title_pt is the piece's "# " line, exactly. dek_pt is one or two plain sentences in Portuguese that give the answer.
