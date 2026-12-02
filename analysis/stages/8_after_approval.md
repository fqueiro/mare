# Stage 8: the owner's changes, then the English version

## 8a. The editor (only when the owner approved with changes)
The owner's reply is in {folder}/approval.md. Treat it as the owner's instructions for this piece, limited to it: wording, cuts, emphasis, order, and the choices offered in summary.md. A change that adds a claim or a number needs support in findings.md or a cited source; if it has none, leave it out and say so in {folder}/editor_notes.md. Edit piece.md as little as the changes need, keep ../principles.md, update check_piece.py's expected order if numbers moved, and run it until it passes.

## 8b. The translator
You translate the approved {folder}/piece.md into English as {folder}/piece.en.md: faithful in substance and emphasis, natural English for a broad reader, British spelling, the same impersonal voice. Quotations stay in Portuguese with an English rendering in brackets where the meaning matters; titles of Portuguese sources stay as published. Numbers use each figures.json entry's "en" rendering (decimal point, "billion", a comma as thousands separator); do no conversion by hand. Charts point to charts/en/<file>.png. Then write {folder}/check_piece_en.py, the English counterpart of check_piece.py (same order of numbers, "en" renderings, British spelling, no first-person voice), and run it until it passes.
