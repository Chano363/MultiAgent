param([Parameter(Mandatory=$true)][string]$Evidence,[Parameter(Mandatory=$true)][ValidateSet('register','check','start')][string]$Mode)
$ErrorActionPreference = 'Stop'
$info = Get-Content -LiteralPath "$Evidence\inputs.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$prefix = "MultiAgent_$($info.train_tag)_s1a"
$guard = "${prefix}_guard"
$guardPs = Join-Path $PSScriptRoot 'stage1a_guard.ps1'
$vbs = Join-Path $PSScriptRoot 'stage1a_hidden.vbs'
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -WakeToRun -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -Hidden
$user = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
if ($Mode -eq 'register') {
    if (Test-Path -LiteralPath "$Evidence\launched") { throw 'Already launched' }
    if (Get-ScheduledTask -TaskName $guard -ErrorAction SilentlyContinue) { throw 'Guard already exists' }
    $arg = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $guardPs + '" -Evidence "' + $Evidence + '" -Mode check'
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(3) -RepetitionInterval (New-TimeSpan -Minutes 3) -RepetitionDuration (New-TimeSpan -Days 7)
    $act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg
    Register-ScheduledTask -TaskName $guard -Action $act -Settings $settings -Trigger $trigger -Principal $user | Out-Null
    Start-ScheduledTask -TaskName $guard
    exit 0
}
if ($Mode -eq 'start') {
    if (!(Test-Path -LiteralPath "$Evidence\closer_settings.json")) { throw 'Guard not verified' }
    if (Test-Path -LiteralPath "$Evidence\launched") { throw 'Already launched' }
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -WakeToRun -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -Hidden
    $act = New-ScheduledTaskAction -Execute 'C:\Windows\System32\wscript.exe' -Argument ('//B //Nologo "' + $vbs + '"')
    Register-ScheduledTask -TaskName $prefix -Settings $settings -Action $act -Principal $user | Out-Null
    Set-Content -LiteralPath "$Evidence\launched" -Value (Get-Date -Format o) -Encoding ASCII
    Start-ScheduledTask -TaskName $prefix
    exit 0
}
if (!(Test-Path -LiteralPath "$Evidence\launched")) { throw 'Not launched' }
$task = Get-ScheduledTask -TaskName $prefix
$ti = Get-ScheduledTaskInfo -InputObject $task
$g = Get-ScheduledTask -TaskName $guard
$gi = Get-ScheduledTaskInfo -InputObject $g
if (!$g -or $gi.LastTaskResult -ne 0 -or $g.Settings.RestartCount -lt 3 -or $g.Settings.MultipleInstances -ne 'IgnoreNew' -or $g.Settings.DisallowStartIfOnBatteries -or $g.Settings.StopIfGoingOnBatteries -or !$g.Settings.WakeToRun -or !$g.Settings.StartWhenAvailable -or $g.Actions.Execute -notmatch 'powershell.exe$') { throw 'Guard settings/result invalid' }
$heartbeat = "$Evidence\closer.ok"
if (!(Test-Path -LiteralPath $heartbeat)) { throw 'Heartbeat missing' }
$age = ((Get-Date) - (Get-Item -LiteralPath $heartbeat).LastWriteTime).TotalSeconds
if ($age -lt 0 -or $age -gt 180) { throw 'Heartbeat stale or future-dated' }
$hb = Get-Content -LiteralPath $heartbeat -Raw | ConvertFrom-Json
$run = Get-Content -LiteralPath "$Evidence\guard_task_runs.jsonl" -Tail 1 |
    ConvertFrom-Json
if ($hb.writer -ne 'stage1a_guard' -or $hb.rc -ne 0 -or $run.rc -ne 0 -or
    $run.receipt.checked_at -ne $hb.checked_at -or
    $g.Actions.Arguments -notlike ('*' + $guardPs + '*')) {
    throw 'Independent guard writer, action or actual receipt invalid'
}
[ordered]@{
    verified=$true; task_name=$prefix; last_task_result=[int]$ti.LastTaskResult
    guard_result=[int]$gi.LastTaskResult; guard_last_run=$gi.LastRunTime.ToString('o')
    next_run=[string]$gi.NextRunTime; heartbeat=$hb
    trigger_count=[int]$g.Triggers.Count; state=[string]$task.State
    guard_action=$g.Actions.Arguments; guard_executable=$g.Actions.Execute
    settings=[ordered]@{
        battery_start=$g.Settings.DisallowStartIfOnBatteries
        battery_stop=$g.Settings.StopIfGoingOnBatteries
        wake=$g.Settings.WakeToRun; start_when_available=$g.Settings.StartWhenAvailable
        restart_count=$g.Settings.RestartCount; multiple_instances=[string]$g.Settings.MultipleInstances
        execution_time_limit=$g.Settings.ExecutionTimeLimit
    }
} | ConvertTo-Json -Depth 10 |
    Set-Content -LiteralPath "$Evidence\closer_settings.json" -Encoding UTF8
