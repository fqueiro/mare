---
name: mare-analysis
description: Run, resume, revise or redesign Maré's weekly in-depth analysis of an issue in public debate (Portuguese and English, approved by the owner by email), now dormant, or restart it. Use whenever a session will choose an issue for an analysis, research or model one, referee or write a piece, apply the owner's comments to a draft, translate an approved piece, publish one, or change the weekly routine that runs these steps, even if the request only says "the analysis", "this week's piece" or names a topic to analyse.
---

# Maré's weekly analysis

The weekly analysis is dormant: the Windows tasks "Mare Analysis" and "Mare Analysis Replies" are disabled, the sealed WSL environment `mare-sandbox` is unregistered, the sign-in token variable `MARE_CLAUDE_OAUTH_TOKEN` is deleted, and the site has no Análises section (commit 511dcbf removed its pages; the data branch's commit aac67dd removed the published pieces). Before running any stage, ask the owner whether to restart it. A restart reverts both commits, rebuilds the sealed runner from [analysis/runner/README.md](../../../analysis/runner/README.md) (then `scripts/build_chart_harness.py` and the seal test), has the owner run `claude setup-token` into `MARE_CLAUDE_OAUTH_TOKEN`, and re-enables the two tasks.

The method lives in the repository, so that the unattended routine and attended sessions follow the same text:

- [analysis/method.md](../../../analysis/method.md): the stages, who does each, what each hands to the next, how the routine runs, and why it is built this way.
- [analysis/principles.md](../../../analysis/principles.md): the nine principles every stage follows, and the rules for language, charts and what is published.
- [analysis/stages/](../../../analysis/stages/): the brief each stage runs with.

Read method.md and principles.md before doing anything else, then the brief of the stage at hand.

In an attended session you play the routine's part: run the stages in order from the piece's folder, and keep the roles separate, because the separation is what made the method work. The analyst owns the numbers; the referee is a fresh agent who lists the decisive questions before reading the analysis; the writer is a fresh agent who never sees an earlier draft. An agent that has drafted inside one structure stays anchored to it, so a redraft goes to a new writer, not to the old one.

The owner's comments on a draft are changes for stage 8a: apply them as the owner's instructions for that piece, keep every number traceable, and re-run the checks. Comments that are about the method itself (a principle, a stage, the routine) belong in analysis/ so the next piece follows them; ask the owner before changing a principle.

Piece folders live outside the repository: on the owner's machine under ~/.local/share/mare/analysis/<slug>/, and in the sealed environment under the routine's work folder. Nothing in a piece folder is pushed to GitHub before the owner approves the piece, and research copies (papers, press, raw downloads) are never published.

## Self-improvement

Only if this run hit friction with the skill's text, follow `~/.claude/skills/_shared/self-improvement.md`. Friction means an instruction fought the task, was ambiguous, or left a gap you filled by guessing; you departed from the text and did better; or you checked a claim the skill hedges. After an uneventful run, skip this step without opening that file.
