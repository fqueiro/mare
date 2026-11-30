# The scheduled task "Mare Briefing", daily at 12:00 Lisbon time: writes the day's
# briefing with `claude -p` on the owner's subscription, checks it and, with
# -Publish, pushes it to the data branch and starts the site's workflow (see
# mare/briefing.py). By then the morning's releases are out: INE's at 11:00 (its
# business and consumer surveys at 9:30), Eurostat's at 10:00 and most of Banco
# de Portugal's at 10:30; its 17:00 releases reach the next day's briefing.
#
# It first runs Maré's health check (mare/health.py), which writes a [mare] alert
# file for Hal when the dashboard has a lasting problem; Hal Daily reads it at
# 16:55. A failed check is reported at the end and does not stop the briefing.
#
# Started hidden through windowless-launch.vbs; windowless-self.ps1 logs each run
# to ~/.task-logs and records a failure when the briefing exits non-zero.
param([switch]$Publish)
. "$HOME\.local\bin\windowless-self.ps1"
$ErrorActionPreference = 'Stop'
Set-Location "$HOME\Dropbox\Other\mare"
$env:PYTHONUTF8 = '1'
& uv run python -m mare.health
$health = $LASTEXITCODE
$args_ = @('run', 'python', '-m', 'mare.briefing')
if ($Publish) { $args_ += '--publish' }
& uv @args_
if ($LASTEXITCODE) {
    Write-Output "FATAL: mare.briefing exited $LASTEXITCODE"
    exit $LASTEXITCODE
}
if ($health) {
    Write-Output "FATAL: mare.health exited $health"
    exit $health
}
