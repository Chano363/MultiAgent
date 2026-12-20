param(
    [Parameter(Mandatory=$true)][ValidatePattern('^p3_ab_(pair|prior)_s2_\d{8}_\d{6}$')][string]$Tag,
    [Parameter(Mandatory=$true)][ValidateSet('register','check','review','start','resume')][string]$Mode,
    [ValidatePattern('^aut_[a-zA-Z0-9]+$')][string]$ReviewId,
    [switch]$LaunchApproved
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$project = (Resolve-Path "$PSScriptRoot\..\..").Path
$root = "$project\outputs\checkpoints\formation_10kt_1plus108\$Tag"
$task = "MultiAgent_$Tag"
$closer = "${task}_closer"
$autoresume = "${task}_autoresume"
$prior = $Tag.StartsWith('p3_ab_prior_s2_')
$arms = if ($prior) { 'A1','A1-E' } else { 'A0','A1' }
$arg = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Tag $Tag -Mode check"
$resumeArg = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Tag $Tag -Mode resume"
$hidden = Join-Path $PSScriptRoot 'hidden_task.vbs'
$closerActionArg = "//B //Nologo `"$hidden`" powershell.exe $arg"
$resumeActionArg = "//B //Nologo `"$hidden`" powershell.exe $resumeArg"
if (!(Test-Path "$root\inputs.json")) { throw 'Prepare a fresh tag first' }
if ($Mode -eq 'check') {
    # Local supervision only. No credentials, networking or shutdown of the host.
    if (Test-Path "$root\FINISHED") {
        foreach ($name in @($task, $closer, $autoresume)) {
            if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
                Unregister-ScheduledTask -TaskName $name -Confirm:$false
            }
        }
        exit 0
    }
    if (Test-Path "$root\FAILED") {
        foreach ($name in @($task, $closer)) {
            if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
                Unregister-ScheduledTask -TaskName $name -Confirm:$false
            }
        }
        exit 0
    }
    if (Test-Path "$root\launched") {
        $anchor = if (Test-Path "$root\resumed_at") { Get-Item "$root\resumed_at" } else { Get-Item "$root\launched" }
        $age = (Get-Date) - $anchor.LastWriteTime
        if ($age.TotalMinutes -gt 4) {
            $hostProcess = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
                Where-Object { $_.CommandLine -like "*p3_ab_pair.py run $Tag*" -or $_.CommandLine -like "*p3_ab_pair.py resume $Tag*" }
            if (!$hostProcess) {
                # Completion writes verification/summary/FINISHED after the arm
                # processes exit; wait briefly so a just-finished run is not
                # misclassified as a lost WSL session.
                $deadline = (Get-Date).AddSeconds(30)
                do {
                    if ((Test-Path "$root\FINISHED") -or (Test-Path "$root\FAILED")) { break }
                    $hostProcess = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
                        Where-Object { $_.CommandLine -like "*p3_ab_pair.py run $Tag*" -or $_.CommandLine -like "*p3_ab_pair.py resume $Tag*" }
                    if ($hostProcess) { break }
                    Start-Sleep -Seconds 1
                } while ((Get-Date) -lt $deadline)
            }
            if (Test-Path "$root\FINISHED") {
                foreach ($name in @($task, $closer, $autoresume)) {
                    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
                        Unregister-ScheduledTask -TaskName $name -Confirm:$false
                    }
                }
                exit 0
            }
            if (Test-Path "$root\FAILED") {
                foreach ($name in @($task, $closer)) {
                    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
                        Unregister-ScheduledTask -TaskName $name -Confirm:$false
                    }
                }
                exit 0
            }
            if (!$hostProcess) {
                'WSL session lost' | Set-Content "$root\STOP"
                foreach ($arm in $arms) {
                    $dir = "$root\$arm"
                    if ((Test-Path "$dir\pid.txt") -and !(Test-Path "$dir\results\exit_code.txt")) {
                        'WSL session lost' | Set-Content "$dir\ABORTED_BY_INTERRUPTION.txt"
                    }
                }
                'WSL session lost or startup failed' | Set-Content "$root\FAILED"
                exit 0
            }
        }
        if ($age.TotalHours -gt 12) { '12h local time cap' | Set-Content "$root\STOP" }
    }
    (Get-Date -Format o) | Set-Content "$root\closer.ok" -Encoding ascii
    exit 0
}
if ($Mode -eq 'resume') {
    if (Test-Path "$root\FINISHED") { exit 0 }
    $existingProcess = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
        Where-Object { $_.CommandLine -like "*p3_ab_pair.py run $Tag*" -or $_.CommandLine -like "*p3_ab_pair.py resume $Tag*" }
    if ($existingProcess) { exit 0 }
    if (!(Test-Path "$root\gate.ok") -or !(Test-Path "$root\launched")) { throw 'Missing launch receipts' }
    foreach ($name in @($task, $closer)) {
        if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $name -Confirm:$false
        }
    }
    & wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project -e /home/chano/miniconda3/envs/traffic_rl/bin/python scripts/local/p3_ab_pair.py resume_prepare $Tag
    if ($LASTEXITCODE -ne 0) { throw 'resume_prepare failed' }
    (Get-Date -Format o) | Set-Content "$root\resumed_at" -Encoding ascii
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
    $user = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(3) `
        -RepetitionInterval (New-TimeSpan -Minutes 3) -RepetitionDuration (New-TimeSpan -Days 3)
    $checkAction = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument $closerActionArg
    Register-ScheduledTask -TaskName $closer -Settings $settings -Action $checkAction `
        -Trigger $trigger -Principal $user | Out-Null
    Start-ScheduledTask -TaskName $closer
    $deadline = (Get-Date).AddSeconds(30)
    $fresh = $false
    while ((Get-Date) -lt $deadline) {
        if (Test-Path "$root\closer.ok") {
            $agec = ((Get-Date) - (Get-Item "$root\closer.ok").LastWriteTime).TotalSeconds
            if ($agec -ge 0 -and $agec -lt 20) { $fresh = $true; break }
        }
        Start-Sleep -Milliseconds 1000
    }
    if (!$fresh) { throw 'Local closer heartbeat failed after resume registration' }
    $action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\p3_ab_pair.vbs`" $Tag resume"
    Register-ScheduledTask -TaskName $task -Settings $settings -Principal $user -Action $action | Out-Null
    $resumeAction = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument $resumeActionArg
    $logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    Register-ScheduledTask -TaskName $autoresume -Settings $settings -Action $resumeAction -Trigger $logonTrigger -Principal $user | Out-Null
    Start-ScheduledTask -TaskName $task
    exit 0
}
if (Test-Path "$root\launched") { throw 'Tag already launched' }
if ($Mode -eq 'review' -or ($prior -and $Mode -eq 'start')) {
    if (!$ReviewId -or !$env:OPENCODE_SESSION_ID) { throw 'Missing OpenCode review or session' }
    $encoding = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
        $raw = opencode api get "/api/experimental/automation/$ReviewId"
        if ($LASTEXITCODE -ne 0) { throw 'OpenCode review lookup failed' }
        $review = ($raw | ConvertFrom-Json).data
    } finally {
        [Console]::OutputEncoding = $encoding
    }
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    if ($review.id -cne $ReviewId -or $review.status -ne 'active' `
        -or $review.action.type -ne 'prompt' -or $review.action.to.session -cne $env:OPENCODE_SESSION_ID `
        -or $review.action.prompt -notlike "*$Tag*" -or $review.action.prompt -notmatch 'FINISHED' `
        -or $review.action.prompt -notmatch 'FAILED' -or $review.action.prompt -notmatch 'pause' `
        -or $review.trigger.type -ne 'every' -or $review.trigger.every -ne '30 minutes' `
        -or $review.nextDueAt -le $now -or $review.nextDueAt -gt ($now + 1800000) `
        -or $review.expires -lt ($now + 13 * 3600000)) {
        throw 'OpenCode review must target this tag/session every 30 minutes for >=13h'
    }
    if ($Mode -eq 'review') { Write-Output "Verified $ReviewId for $Tag"; exit 0 }
    if (!$LaunchApproved) { throw 'Separate owner approval required for P3.4 launch' }
}
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$user = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
if ($Mode -eq 'register') {
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(3) `
        -RepetitionInterval (New-TimeSpan -Minutes 3) -RepetitionDuration (New-TimeSpan -Days 3)
    $action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument $closerActionArg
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
    -or $guard.Actions[0].Execute -ne 'wscript.exe' `
    -or $guard.Actions[0].Arguments -ne $closerActionArg -or $guard.State -ne 'Ready' `
    -or $info.LastTaskResult -ne 0 -or !$info.NextRunTime `
    -or ((Get-Date) - (Get-Item "$root\closer.ok").LastWriteTime).TotalMinutes -gt 5) {
    throw 'Local closer settings/heartbeat failed'
}
if (!(Test-Path "$root\gate.ok")) { throw 'Missing pilot gate receipt' }
if ($prior) {
    @{ tag=$Tag; id=$review.id; session=$review.action.to.session; status=$review.status
       next_due_ms=$review.nextDueAt; expires_ms=$review.expires; checked_ms=$now
       launch_approved=$LaunchApproved.IsPresent } |
        ConvertTo-Json | Set-Content "$root\review.json" -Encoding ascii
}
$action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\p3_ab_pair.vbs`" $Tag"
Register-ScheduledTask -TaskName $task -Settings $settings -Principal $user -Action $action | Out-Null
$resumeAction = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument $resumeActionArg
$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
Register-ScheduledTask -TaskName $autoresume -Settings $settings -Action $resumeAction -Trigger $logonTrigger -Principal $user | Out-Null
(Get-Date -Format o) | Set-Content "$root\launched" -Encoding ascii
Start-ScheduledTask -TaskName $task
