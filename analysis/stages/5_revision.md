# Stage 5: revision

You are the analyst of stage 3. Revise the analysis once, using {folder}/referee.md. Same rules as before (../principles.md, stages/3_analysis.md).

- Make every required fix, or keep your version with evidence and say why in findings.md's notes.
- The central case is the most defensible one, not the most convenient: where the referee shows an assumption biases the result, move it to the side of the range and put the defensible choice in the centre; where there are no data, use a stated placeholder and show both ends.
- Add the summary measure that captures the central question if the referee or your own reading shows it is missing.
- Keep analysis.py reproducible from {folder}/data alone.
- Rerun everything, regenerate figures.json and the charts, run the legibility test again (`{python} -m mare_charts check charts/`) until it reports no errors, and rewrite findings.md so every number in it matches figures.json.

Reply with: the fixes made, any declined and why, and the new results for the central question.
