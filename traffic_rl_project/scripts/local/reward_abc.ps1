param(
    [Parameter(Mandatory=$true)][ValidatePattern('^reward_abc_s2_\d{8}_\d{6}$')][string]$Tag,
    [Parameter(Mandatory=$true)][ValidateSet('register','check','start')][string]$Mode
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$project = (Resolve-Path "$PSScriptRoot\..\..").Path
$root = "$project\outputs\checkpoints\formation_10kt_1plus108\$Tag"
$task = "MultiAgent_$Tag"
$closer = "${task}_closer"
$arg = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Tag $Tag -Mode check"
if (!(Test-Path "$root\inputs.json")) { throw 'Prepare a fresh tag first' }
if ($Mode -eq 'check') {
    # Local supervision only. No credentials, networking or shutdown of the host.
    if ((Test-Path "$root\FINISHED") -or (Test-Path "$root\FAILED")) {
        foreach ($name in @($task, $closer)) {
            if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
                Unregister-ScheduledTask -TaskName $name -Confirm:$false
            }
        }
        exit 0
    }
    if (Test-Path "$root\launched") {
        $age = (Get-Date) - (Get-Item "$root\launched").LastWriteTime
        if ($age.TotalMinutes -gt 4) {
            $hostProcess = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
                Where-Object { $_.CommandLine -like "*reward_abc.py run $Tag*" }
            if (!$hostProcess) {
                'WSL session lost' | Set-Content "$root\STOP"
                foreach ($arm in 'A','B','C') {
                    $dir = "$root\$arm"
                    if ((Test-Path "$dir\pid.txt") -and !(Test-Path "$dir\results\exit_code.txt")) {
                        'WSL session lost' | Set-Content "$dir\ABORTED_BY_INTERRUPTION.txt"
                    }
                }
                'WSL session lost or startup failed' | Set-Content "$root\FAILED"
                exit 0
            }
        }
        if ($age.TotalHours -gt 48) { '48h local time cap' | Set-Content "$root\STOP" }
    }
    (Get-Date -Format o) | Set-Content "$root\closer.ok" -Encoding ascii
    exit 0
}
if (Test-Path "$root\launched") { throw 'Tag already launched' }
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$user = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
if ($Mode -eq 'register') {
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(3) `
        -RepetitionInterval (New-TimeSpan -Minutes 3) -RepetitionDuration (New-TimeSpan -Days 3)
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg
    Register-ScheduledTask -TaskName $closer -Settings $settings -Action $action `
        -Trigger $trigger -Principal $user | Out-Null
    Start-ScheduledTask -TaskName $closer
    exit 0
}
$guard = Get-ScheduledTask -TaskName $closer
$s = $guard.Settings
$info = Get-ScheduledTaskInfo -TaskName $closer
if ($s.DisallowStartIfOnBatteries -or $s.StopIfGoingOnBatteries -or !$s.StartWhenAvailable `
    -or $s.RestartCount -lt 3 -or $s.MultipleInstances -ne 'IgnoreNew' `
    -or $guard.Actions[0].Arguments -ne $arg -or $guard.State -ne 'Ready' `
    -or $info.LastTaskResult -ne 0 -or !$info.NextRunTime `
    -or ((Get-Date) - (Get-Item "$root\closer.ok").LastWriteTime).TotalMinutes -gt 5) {
    throw 'Local closer settings/heartbeat failed'
}
if (!(Test-Path "$root\gate.ok")) { throw 'Missing pilot gate receipt' }
$action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\reward_abc.vbs`" $Tag"
Register-ScheduledTask -TaskName $task -Settings $settings -Principal $user -Action $action | Out-Null
(Get-Date -Format o) | Set-Content "$root\launched" -Encoding ascii
Start-ScheduledTask -TaskName $task
