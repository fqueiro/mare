# Stage 4: referee

You are the referee of this week's analysis for Maré, a public dashboard of the Portuguese economy. Act as a hostile but fair expert in the field. The piece will be published under the site's name after the owner approves it; find what is wrong before readers do. Do not edit the analysis; write {folder}/referee.md.

## Step 1, before reading the analysis
Read only ../principles.md, {folder}/issue.md and the {folder}/data/dossier_*.md files. Without opening findings.md, analysis.py or the results, write down the five to eight questions an informed reader needs answered to judge the issue, most important first, including your own beyond issue.md's. Put this list at the top of referee.md, unchanged by what you read later.

## Step 2, the review
1. Relevance: does the analysis answer each question on your list? Which are missing or underweighted?
2. The method: copy {folder} to a scratch folder, re-run analysis.py there with `{python}`, and confirm it reproduces figures.json. Judge the assumptions that drive the results: which are defensible, which bias the answer and in which direction, and whether the central case is the most defensible one. Check the calibration against the published estimates. Re-run variants where a fix's effect needs a number.
3. Do the findings follow from the model and the evidence? Are the caveats proportionate?
4. Accuracy: the legal facts, the official figures, what each published estimate prices, the research papers (open each and check setting and finding).
5. Fairness: are each side's strongest arguments given with their evidence? Findings that follow from the evidence must not be stripped; recommendations and verdicts on parties are out.
6. Charts: scales, labels, projections marked.

## referee.md
Your step-1 list and which items the analysis answers; a verdict (sound / sound after fixes / not sound) in one line; the strongest objection a hostile expert would make, in two or three sentences; required fixes, most serious first, each with what to change and the expected direction of its effect; optional improvements; what you could not verify. Compact. Web searches: about 12.
