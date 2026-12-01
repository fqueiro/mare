# The scheduled task "Mare Update Check": starts the Update workflow when
# GitHub's own schedule has let it lapse.
#
# update.yml runs every three hours on GitHub's schedule, which is best effort:
# runs come late or not at all (none fired in the repository's first day,
# 28-29 Nov 2026). Run hourly on the owner's machine, this starts a run when
# the latest one began more than 3 h 45 min ago and none is queued or running;
# the 45 minutes leave room for a scheduled run that is only late.
#
# Started hidden through windowless-launch.vbs; windowless-self.ps1 logs each run
# to ~/.task-logs and records a failure when the script exits non-zero.
# Registered with (Windows PowerShell, as the owner):
#   $a = New-ScheduledTaskAction -Execute "$env:windir\System32\wscript.exe" -Argument ('"{0}\.local\bin\windowless-launch.vbs" "{0}\.local\bin\guarded-run.ps1" "{0}\Dropbox\Other\mare\scripts\nudge_update.ps1"' -f $HOME)
#   $t = New-ScheduledTaskTrigger -Once -At (Get-Date '07:05') -RepetitionInterval (New-TimeSpan -Hours 1)
#   $t.StartBoundary = (Get-Date '07:05').ToString('s')
#   $s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew -StartWhenAvailable
#   Register-ScheduledTask -TaskName 'Mare Update Check' -Action $a -Trigger $t -Settings $s
. "$HOME\.local\bin\windowless-self.ps1"
$ErrorActionPreference = 'Stop'
$repo = 'fqueiro/mare'
$limit = [TimeSpan]::FromMinutes(225)

# No double quotes in the query: Windows PowerShell 5.1 passes them to gh unescaped.
$lines = & gh run list -R $repo --workflow update.yml -L 5 --json status,createdAt --jq '.[] | [.status, .createdAt] | @tsv'
if ($LASTEXITCODE) {
    Write-Output "FATAL: gh run list exited $LASTEXITCODE"
    exit 1
}
if (-not $lines) {
    Write-Output 'FATAL: gh run list returned no runs of update.yml'
    exit 1
}
$runs = @($lines) | ForEach-Object {
    $status, $created = $_ -split "`t", 2
    [pscustomobject]@{
        Status  = $status
        Created = [DateTimeOffset]::Parse($created, [Globalization.CultureInfo]::InvariantCulture).UtcDateTime
    }
}
$active = $runs | Where-Object { $_.Status -ne 'completed' } | Select-Object -First 1
if ($active) {
    Write-Output "ok: a run is $($active.Status), started $($active.Created.ToString('u'))"
    exit 0
}
$age = [DateTime]::UtcNow - $runs[0].Created
if ($age -lt $limit) {
    Write-Output ("ok: the latest run started {0:N0} minutes ago" -f $age.TotalMinutes)
    exit 0
}
& gh workflow run update.yml -R $repo --ref main
if ($LASTEXITCODE) {
    Write-Output "FATAL: gh workflow run exited $LASTEXITCODE"
    exit 1
}
Write-Output ("started a run: the latest had started {0:N1} hours ago" -f $age.TotalHours)
