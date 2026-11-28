# The scheduled task "Mare Briefing": writes the day's briefing with `claude -p`
# on the owner's subscription, checks it and, with -Publish, pushes it to the
# data branch and starts the site's workflow (see mare/briefing.py).
#
# Started hidden through windowless-launch.vbs; windowless-self.ps1 logs each run
# to ~/.task-logs and records a failure when the briefing exits non-zero.
param([switch]$Publish)
. "$HOME\.local\bin\windowless-self.ps1"
$ErrorActionPreference = 'Stop'
Set-Location "$HOME\Dropbox\Other\mare"
$args_ = @('run', 'python', '-m', 'mare.briefing')
if ($Publish) { $args_ += '--publish' }
$env:PYTHONUTF8 = '1'
& uv @args_
if ($LASTEXITCODE) {
    Write-Output "FATAL: mare.briefing exited $LASTEXITCODE"
    exit $LASTEXITCODE
}
