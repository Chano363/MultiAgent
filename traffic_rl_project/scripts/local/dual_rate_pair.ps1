# Dual-rate E4 paired F/R coordinator wrapper (DRAFT; not registered by this repo state).
# Supported tags: dual_rate_e_pair_s2_YYYYMMDD_HHMMSS
# Training task is on-demand only (NO trigger); MultipleInstances=IgnoreNew.
# Cumulative wall clock is read from immutable launch_anchor.json by the wrapper
# and by the Python coordinator; resume never resets the anchor.
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^dual_rate_e_pair_s2_\d{8}_\d{6}$')][string]$Tag,
    [Parameter(Mandatory=$true)][ValidateSet('register','check','start','resume')][string]$Mode,
    [switch]$LaunchApproved
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$project = (Resolve-Path "$PSScriptRoot\..\..").Path
$root = "$project\outputs\checkpoints\formation_10kt_1plus108\$Tag"
$task = "MultiAgent_$Tag"
$hidden = Join-Path $PSScriptRoot 'hidden_task.vbs'
if (!(Test-Path "$root\inputs.json") -or !(Test-Path "$root\gate.ok")) { throw 'Prepare a fresh tag first' }
if ($Mode -eq 'register') {
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
        throw 'Stale task exists; unregister it before registering a new one'
    }
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 14)
    $user = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
    $action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\dual_rate_pair.vbs`" $Tag"
    Register-ScheduledTask -TaskName $task -Settings $settings -Principal $user -Action $action | Out-Null
    exit 0
}
if ($Mode -eq 'check') {
    if (Test-Path "$root\FINISHED") { exit 0 }
    if (Test-Path "$root\FAILED") { exit 0 }
    if (Test-Path "$root\launch_anchor.json") {
        $anchor = Get-Content "$root\launch_anchor.json" -Raw | ConvertFrom-Json
        $elapsed = [double]$anchor.created_epoch + [double]$anchor.wall_cap_s - (Get-Date -UFormat %s)
        if ($elapsed -le 0) { '12h local time cap' | Set-Content "$root\STOP" -Encoding ascii }
    }
    exit 0
}
if ($Mode -eq 'resume') {
    if (Test-Path "$root\FINISHED") { exit 0 }
    if (Test-Path "$root\FAILED") { throw 'Refusing to resume after FAILED' }
    if (Test-Path "$root\STOP") { throw 'Refusing to resume after STOP or cumulative time cap' }
    if (!(Test-Path "$root\launch_anchor.json")) { throw 'Launch anchor missing' }
    $anchor = Get-Content "$root\launch_anchor.json" -Raw | ConvertFrom-Json
    if (((Get-Date -UFormat %s) - [double]$anchor.created_epoch) -ge [double]$anchor.wall_cap_s) {
        '12h local time cap' | Set-Content "$root\STOP" -Encoding ascii
        throw 'Cumulative wall time cap exceeded; STOP written; resume refused'
    }
    $existingProcess = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
        Where-Object { $_.CommandLine -like "*dual_rate_pair.py run $Tag*" -or $_.CommandLine -like "*dual_rate_pair.py resume $Tag*" }
    if ($existingProcess) { exit 0 }
    $registered = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    if (!$registered) { throw 'On-demand training task not registered' }
    if ($registered.Settings.MultipleInstances -ne 'IgnoreNew') { throw 'MultipleInstances must be IgnoreNew' }
    if ($registered.Triggers.Count -ne 0) { throw 'Training task must have NO trigger (on-demand only)' }
    # Resume must dispatch mode=resume (not the default/run action).
    $resumeAction = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\dual_rate_pair.vbs`" $Tag resume"
    Set-ScheduledTask -TaskName $task -Action $resumeAction | Out-Null
    Start-ScheduledTask -TaskName $task
    exit 0
}
# start (first launch only)
if ((Test-Path "$root\started") -or (Test-Path "$root\launched") -or (Test-Path "$root\launch_anchor.json")) {
    throw 'Repeated trigger rejected: tag already launched'
}
if (!(Test-Path "$root\owner_approval.json") -or !(Test-Path "$root\criteria.json")) {
    throw 'Owner/criteria approval artifacts missing; refusing launch'
}
if (!$LaunchApproved) { throw 'Owner window approval required for dual-rate E4 launch' }
$registered = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
if (!$registered) { throw 'On-demand training task not registered' }
if ($registered.Settings.MultipleInstances -ne 'IgnoreNew') { throw 'MultipleInstances must be IgnoreNew' }
if ($registered.Triggers.Count -ne 0) { throw 'Training task must have NO trigger (on-demand only)' }
# First launch dispatches default run mode explicitly.
$runAction = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\dual_rate_pair.vbs`" $Tag"
Set-ScheduledTask -TaskName $task -Action $runAction | Out-Null
Start-ScheduledTask -TaskName $task
exit 0
