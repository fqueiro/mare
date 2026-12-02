# The weekly analysis: method

Once a week Maré publishes an in-depth analysis of an issue in public debate, in Portuguese and English, alongside the dashboard. It identifies the questions the issue turns on and answers them with evidence a newspaper would not assemble: official projections, primary statistics, published research, and models of its own. The routine chooses the issue, runs the analysis and drafts the piece unattended; the owner approves each piece by email before publication. Every stage follows [principles.md](principles.md).

## Stages and their hand-offs

Each piece lives in its own folder; each stage reads what earlier stages wrote there and writes its own files, so a run can resume from the last completed stage. The briefs in [stages/](stages/) are the prompts each stage runs with; `{folder}`, `{date}` and similar placeholders are filled by the routine. Two matter for every stage that runs code or reads the owner's conventions: `{python}`, an interpreter with the owner's default tools (polars, xhdfe, maketables, figtools, plus pandas, statsmodels and openpyxl), and `{context}`, a folder the routine fills at the start of each run, read-only, with the owner's rules and notes listed in [context.toml](context.toml), so that the sealed environment works from their current versions without access to the owner's files.

| Stage | Brief | Who | Writes |
|---|---|---|---|
| 1. Choose and map the issue | [1_issue.md](stages/1_issue.md) | one agent | `issue.md`: the issue, why now, the central question, the supporting questions, the variants or claims to test, the facts that block the piece; `lookups.json`, the lookup topics for the routine; or `no_issue.md` alone, when no issue clears the bar |
| 2. Look up the blocking facts | [2_lookup.md](stages/2_lookup.md) | one agent per separable lookup, in parallel | `data/<topic>/` with `sources.md`, and `data/dossier_<topic>.md` |
| 3. Analyse | [3_analysis.md](stages/3_analysis.md) | one analyst, the sole owner of the numbers | `analysis.py`, `figures.json`, yearly results, `charts/` (scenes, tested for legibility), `findings.md`, `chart_requests.md` if the chart format lacked something |
| 4. Referee | [4_referee.md](stages/4_referee.md) | a fresh agent | `referee.md` |
| 5. Revise | [5_revision.md](stages/5_revision.md) | the analyst of stage 3 | updated analysis, `findings.md` |
| 6. Write | [6_writer.md](stages/6_writer.md) | a fresh writer that never sees earlier drafts | `piece.md`, `check_piece.py` |
| 7. Final check and approval email | [7_final.md](stages/7_final.md) | the routine, with one checking agent | `summary.md` and `meta.json` (address, title, dek), or `final_fixes.md`, which goes to a fresh writer once; the email to the owner |
| 8. Changes and translation | [8_after_approval.md](stages/8_after_approval.md) | an editor; a fresh translator | `piece.md` revised; `piece.en.md` and the charts' English texts checked, the English dek in `meta.json` |

## Why it is built this way

- **The question comes before the data.** Pieces that started from what the data could show became commentary on a data release. Stage 1 fixes the analytical questions first, and checks only that the blocking facts can be had.
- **Blocking facts are fetched before any argument is written:** the primary text of a proposal, the official projections, what each published estimate actually prices. Press reports of the same proposal often conflict.
- **One analyst owns argument-relevant numbers; a different agent writes.** A writer who has drafted inside a structure stays anchored to it; the fresh writer of stage 6 gets only the principles, the issue, the findings and the evidence, never an earlier draft, and that is what produced the first piece the owner approved.
- **The referee lists the decisive questions before reading the draft,** then checks the piece answers them, re-runs the model and checks every source. Its first pass is what keeps a piece from answering a smaller question than the debate's.
- **Neutrality means no verdict, not avoidance.** The economics of a proposal are engaged directly; each side's strongest arguments get their evidence.
- **Everything is traceable.** Numbers in the text come from `figures.json`, matched one by one by `check_piece.py`; papers are cited from copies that were opened.

## Running it

- [`mare/analysis_routine.py`](../mare/analysis_routine.py) runs it from the owner's machine: `start` weekly, Mondays at 08:00, unattended; `check-replies` every 30 minutes; `resume <run>` after a failure; `status`. Every agent session runs in a sealed Linux environment ([runner/README.md](runner/README.md)) that holds no credentials beyond the model's own token and cannot publish. The routine copies each run's inputs in, copies the publishable files out as data, and never runs on the owner's machine a script an agent wrote: the pieces' checks run inside the sealed environment.
- The draft goes to the owner by email: the final check's summary, then the Portuguese piece with pictures of its charts as a phone shows them, then any chart requests (what the analyst needed and the chart format lacked: new elements are added by a local session when the owner asks, never by the sealed analyst). Before the email the charts are drawn in Chromium, Firefox and WebKit on the owner's machine ([scripts/test_charts.py](../scripts/test_charts.py)); a problem in Firefox or WebKit alone is the drawing code's and goes to Hal. The owner replies in the thread. A short session with no tools ([stages/reply.md](stages/reply.md)) reads only the owner's own replies and classifies them as approval, approval with changes, or rejection; a reply it cannot read gets one question in the thread.
- Nothing is pushed to GitHub before approval; on approval the piece's text, charts and sources are published in both languages, and the newest piece leads the front page for 7 days. [`scripts/publish_analysis.py`](../scripts/publish_analysis.py) publishes: it runs both checks (from the routine, `--checked-in-sandbox` relies on their run in the sealed environment instead), holds the pieces to the site's rules (no raw HTML, https links only, the charts they show), and copies only the pieces and their charts to the data branch, where the site's section [Análises](https://fqueiro.github.io/mare/analises/) reads them. The routine holds a draft to the same rules before emailing it.
- A stage that fails is retried once from its saved inputs; a second failure reaches Hal as a `[mare]` alert, and `resume <run>` continues from that stage.
- A full run costs about 2.5 million tokens and three hours of agent time; the parallel lookups are the largest part.
