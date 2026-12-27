param(
  [string]$DigestOut = "$HOME\Documents\JudgmentDigest"
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$NotifyScript = Join-Path $RepoRoot "scripts\notify_due.py"
$DigestScript = Join-Path $RepoRoot "scripts\weekly_digest.py"

$NotifyAction = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$NotifyScript`"" -WorkingDirectory $RepoRoot
$NotifyTrigger = New-ScheduledTaskTrigger -Daily -At 9:00AM
Register-ScheduledTask -TaskName "JudgmentApp-DailyNotify" -Action $NotifyAction -Trigger $NotifyTrigger -Force | Out-Null

$DigestAction = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$DigestScript`" --out `"$DigestOut`" --mirror-backup" -WorkingDirectory $RepoRoot
$DigestTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 9:30AM
Register-ScheduledTask -TaskName "JudgmentApp-WeeklyDigest" -Action $DigestAction -Trigger $DigestTrigger -Force | Out-Null

Write-Host "Registered JudgmentApp-DailyNotify (9:00 AM daily) and JudgmentApp-WeeklyDigest (Sunday 9:30 AM -> $DigestOut)."
