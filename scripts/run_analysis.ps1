# The scheduled tasks of Maré's weekly analysis (mare/analysis_routine.py, analysis/method.md):
# "Mare Analysis" runs `start` on Mondays at 08:00 (Lisbon); "Mare Analysis Replies" runs
# `check-replies` every 30 minutes, which reads the owner's replies to a draft and, on approval,
# translates, checks and publishes it. Every agent session runs in the sealed WSL distribution
# (analysis/runner/README.md); the model's token comes from the user variable
# MARE_CLAUDE_OAUTH_TOKEN, which the routine writes into the distribution, never into a session's
# environment.
#
# Started hidden through windowless-launch.vbs and guarded-run.ps1; windowless-self.ps1 logs each
# run to ~/.task-logs and records a failure when the routine exits non-zero. A run that stops
# writes its own [mare] alert for Hal, with the command that resumes it.
param([Parameter(Mandatory)][ValidateSet('start', 'check-replies')][string]$Command)
. "$HOME\.local\bin\windowless-self.ps1"
$ErrorActionPreference = 'Stop'
Set-Location "$HOME\Dropbox\Other\mare"
$env:PYTHONUTF8 = '1'
& uv run python -m mare.analysis_routine $Command
if ($LASTEXITCODE) {
    Write-Output "FATAL: mare.analysis_routine $Command exited $LASTEXITCODE"
    exit $LASTEXITCODE
}
