# Dual-rate E4 paired F/R coordinator wrapper (DRAFT; not registered by this repo state).
# Supported tags: dual_rate_e_pair_s2_YYYYMMDD_HHMMSS
# Training task is on-demand only (NO trigger); MultipleInstances=IgnoreNew.
# Cumulative wall clock is read from immutable launch_anchor.json by the wrapper
# (12h local time cap is only the fallback default; the approved cap is enforced)
# and by the Python coordinator; resume never resets the anchor.
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^dual_rate_e_pair_s2_\d{8}_\d{6}$')][string]$Tag,
    [Parameter(Mandatory=$true)][ValidateSet('register','check','start','resume')][string]$Mode,
    [ValidateSet('collect','fit','bc_eval','full')][string]$StopAfter,
    [switch]$LaunchApproved
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$EXIT_USAGE = 2
$EXIT_STOP = 3
$EXIT_TIMEOUT = 4
$EXIT_REJECTED = 5
$project = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$root = Join-Path $project "outputs\checkpoints\formation_10kt_1plus108\$Tag"
$task = "MultiAgent_$Tag"
$hidden = Join-Path $PSScriptRoot 'hidden_task.vbs'
$stageRank = @{ collect = 0; fit = 1; bc_eval = 2; full = 3 }
function Reject([string]$Message, [int]$Code) {
    [Console]::Error.WriteLine("REJECTED: $Message")
    exit $Code
}
function Normalize-Stage([string]$Value) {
    if ($null -eq $Value) { return $null }
    $v = $Value.Trim().ToLowerInvariant()
    if ($v -eq 'update') { return 'full' }
    if ($stageRank.ContainsKey($v)) { return $v }
    return $null
}
function Get-ApprovalInfo([string]$Path) {
    if (!(Test-Path -LiteralPath $Path)) { Reject 'owner_approval.json missing' $EXIT_REJECTED }
    try {
        $doc = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Reject 'owner_approval.json invalid JSON' $EXIT_REJECTED
    }
    if ($doc.owner_approved -ne $true) { Reject 'owner_approved is not true' $EXIT_REJECTED }
    if ($doc.draft_only -eq $true) { Reject 'owner_approval is marked draft_only' $EXIT_REJECTED }
    if ($null -ne $doc.status -and ([string]$doc.status).ToUpperInvariant().Contains('DRAFT')) {
        Reject 'owner_approval status is DRAFT' $EXIT_REJECTED
    }
    $docTag = $null
    if ($null -ne $doc.tag) { $docTag = [string]$doc.tag }
    elseif ($null -ne $doc.run_tag) { $docTag = [string]$doc.run_tag }
    if ($docTag -ne $Tag) { Reject "owner_approval tag mismatch: $docTag != $Tag" $EXIT_REJECTED }
    $arms = @()
    if ($null -ne $doc.arms) { $arms = @($doc.arms | ForEach-Object { [string]$_ }) }
    if ($arms.Count -ne 2 -or $arms[0] -ne 'F' -or $arms[1] -ne 'R') {
        Reject 'owner_approval arms must be exactly F,R' $EXIT_REJECTED
    }
    $commit = $null
    foreach ($key in @('approved_commit','git_commit','commit','approved_git_commit')) {
        if ($null -ne $doc.$key) {
            if ($null -ne $commit -and $commit -ne ([string]$doc.$key).Trim().ToLowerInvariant()) {
                Reject 'owner_approval contradictory commit fields' $EXIT_REJECTED
            }
            $commit = ([string]$doc.$key).Trim().ToLowerInvariant()
        }
    }
    if ($null -eq $commit -or $commit -notmatch '^[0-9a-f]{40}$') {
        Reject 'owner_approval approved_commit missing/invalid' $EXIT_REJECTED
    }
    $scalar = @()
    foreach ($key in @('stop_after','stage','approved_stage','approved_stop_after')) {
        if ($null -ne $doc.$key) {
            $s = Normalize-Stage ([string]$doc.$key)
            if ($null -eq $s) { Reject "owner_approval invalid stage: $($doc.$key)" $EXIT_REJECTED }
            $scalar += $s
        }
    }
    if (($scalar | Select-Object -Unique).Count -gt 1) {
        Reject 'owner_approval contradictory scalar stage fields' $EXIT_REJECTED
    }
    $listed = $null
    if ($null -ne $doc.approved_stages) {
        $items = @($doc.approved_stages)
        if ($items.Count -lt 1) { Reject 'owner_approval approved_stages empty' $EXIT_REJECTED }
        $norm = @()
        foreach ($x in $items) {
            $s = Normalize-Stage ([string]$x)
            if ($null -eq $s) { Reject "owner_approval invalid stage: $x" $EXIT_REJECTED }
            $norm += $s
        }
        $listed = ($norm | Sort-Object { $stageRank[$_] } | Select-Object -Last 1)
    }
    if ($scalar.Count -gt 0) {
        $approved = $scalar[0]
        if ($null -ne $listed -and $listed -ne $approved) {
            Reject 'owner_approval scalar stage disagrees with approved_stages' $EXIT_REJECTED
        }
    } elseif ($null -ne $listed) {
        $approved = $listed
    } else {
        Reject 'owner_approval approved stage missing' $EXIT_REJECTED
    }
    $capHours = $null
    if ($null -ne $doc.wall_cap_hours) {
        try { $capHours = [double]$doc.wall_cap_hours } catch { Reject 'wall_cap_hours invalid' $EXIT_REJECTED }
    }
    if ($null -eq $capHours -and $null -ne $doc.wall_cap_s) {
        try { $capHours = ([double]$doc.wall_cap_s) / 3600.0 } catch { Reject 'wall_cap_s invalid' $EXIT_REJECTED }
    }
    if ($null -eq $capHours -or $capHours -le 0 -or [double]::IsNaN($capHours) -or [double]::IsInfinity($capHours)) {
        Reject 'owner_approval wall cap missing/invalid' $EXIT_REJECTED
    }
    return @{ approved_stage = $approved; commit = $commit; wall_cap_hours = $capHours }
}
function Get-ActualHead([string]$Project) {
    $out = & git -C $Project rev-parse --verify HEAD 2>$null
    if ($LASTEXITCODE -ne 0) { return '' }
    return ([string]($out | Select-Object -First 1)).Trim().ToLowerInvariant()
}
function Get-MetadataCommit([string]$Project) {
    $stamp = Join-Path $Project '.git_commit'
    if (Test-Path -LiteralPath $stamp) {
        $v = (Get-Content -LiteralPath $stamp -Raw).Trim().ToLowerInvariant()
        if ($v.Length -gt 0) { return $v }
    }
    return Get-ActualHead $Project
}
function Assert-VersionAndApproval([string]$RequestedStage) {
    $approval = Get-ApprovalInfo (Join-Path $root 'owner_approval.json')
    $actual = Get-ActualHead $project
    if ($actual -notmatch '^[0-9a-f]{40}$') { Reject 'actual Git HEAD missing/invalid' $EXIT_REJECTED }
    $meta = Get-MetadataCommit $project
    if ($meta -ne $actual) { Reject "metadata.git_commit=$meta does not match actual HEAD $actual" $EXIT_REJECTED }
    if ($approval.commit -ne $actual) { Reject "approved commit $($approval.commit) does not match HEAD $actual" $EXIT_REJECTED }
    $porcelain = & git -C $project status --porcelain=v1 --untracked-files=normal -- src scripts configs run_training.py 2>$null
    if ($LASTEXITCODE -ne 0 -or (($porcelain | Out-String).Trim().Length -gt 0)) {
        Reject 'frozen runtime paths have uncommitted or untracked changes' $EXIT_REJECTED
    }
    if ($stageRank[$RequestedStage] -gt $stageRank[$approval.approved_stage]) {
        Reject "requested stop_after=$RequestedStage exceeds approved stage $($approval.approved_stage)" $EXIT_REJECTED
    }
    if ($RequestedStage -eq 'full') {
        if (!(Test-Path -LiteralPath (Join-Path $root 'criteria.json'))) {
            Reject 'criteria.json missing for update/full stage' $EXIT_REJECTED
        }
    }
    return $approval
}
function Get-Anchor([string]$Path) {
    if (!(Test-Path -LiteralPath $Path)) { return $null }
    try {
        return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Reject 'invalid launch_anchor.json' $EXIT_REJECTED
    }
}
function Test-AnchoredCap($Anchor) {
    if ($null -eq $Anchor -or $null -eq $Anchor.created_epoch -or $null -eq $Anchor.wall_cap_s) {
        Reject 'launch_anchor created_epoch/wall_cap_s missing' $EXIT_REJECTED
    }
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $elapsed = [double]$now - [double]$Anchor.created_epoch
    if ($elapsed -lt 0) {
        Reject 'launch_anchor created_epoch is in the future (time rollback)' $EXIT_REJECTED
    }
    if ($elapsed -ge [double]$Anchor.wall_cap_s) {
        Set-Content -LiteralPath (Join-Path $root 'STOP') -Value 'cumulative wall time cap exceeded' -Encoding ascii
        [Console]::Error.WriteLine('TIMEOUT: cumulative wall time cap exceeded; STOP written')
        exit $EXIT_TIMEOUT
    }
}
if (!(Test-Path -LiteralPath (Join-Path $root 'inputs.json')) -or
        !(Test-Path -LiteralPath (Join-Path $root 'gate.ok'))) {
    Reject 'Prepare a fresh tag first (inputs.json/gate.ok missing)' $EXIT_REJECTED
}
if ($Mode -ne 'check' -and (Test-Path -LiteralPath (Join-Path $root 'STOP'))) {
    [Console]::Error.WriteLine('STOPPED: STOP present; refusing start/resume/register')
    exit $EXIT_STOP
}
if ($Mode -eq 'register') {
    if ([string]::IsNullOrWhiteSpace($StopAfter)) {
        Reject 'register requires explicit -StopAfter' $EXIT_USAGE
    }
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
        Reject 'Stale task exists; unregister it before registering a new one' $EXIT_REJECTED
    }
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 14)
    $user = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
    $action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\dual_rate_pair.vbs`" $Tag run $StopAfter"
    Register-ScheduledTask -TaskName $task -Settings $settings -Principal $user -Action $action | Out-Null
    exit 0
}
if ($Mode -eq 'check') {
    if (Test-Path -LiteralPath (Join-Path $root 'FINISHED')) { exit 0 }
    if (Test-Path -LiteralPath (Join-Path $root 'FAILED')) { exit 0 }
    $anchor = Get-Anchor (Join-Path $root 'launch_anchor.json')
    if ($null -ne $anchor) { Test-AnchoredCap $anchor }
    exit 0
}
if ([string]::IsNullOrWhiteSpace($StopAfter)) {
    Reject "$Mode requires explicit -StopAfter" $EXIT_USAGE
}
if ($Mode -eq 'resume') {
    if (Test-Path -LiteralPath (Join-Path $root 'FINISHED')) { exit 0 }
    if (Test-Path -LiteralPath (Join-Path $root 'FAILED')) { Reject 'Refusing to resume after FAILED' $EXIT_REJECTED }
    if (Test-Path -LiteralPath (Join-Path $root 'STOP')) {
        [Console]::Error.WriteLine('STOPPED: refusing to resume after STOP or cumulative time cap')
        exit $EXIT_STOP
    }
    $anchor = Get-Anchor (Join-Path $root 'launch_anchor.json')
    if ($null -eq $anchor) { Reject 'Launch anchor missing' $EXIT_REJECTED }
    if (Test-Path -LiteralPath (Join-Path $root 'started')) { }
    else { Reject 'started marker missing; cannot resume' $EXIT_REJECTED }
    $approval = Assert-VersionAndApproval $StopAfter
    if ([string]$anchor.approved_commit -ne $approval.commit) {
        Reject 'launch_anchor approved_commit differs from current approval/version' $EXIT_REJECTED
    }
    if ([string]$anchor.approved_stop_after -ne $approval.approved_stage) {
        Reject 'refusing resume with changed/expanded approved stage' $EXIT_REJECTED
    }
    if ($null -eq $anchor.wall_cap_hours -or $null -eq $anchor.wall_cap_s) {
        Reject 'launch_anchor wall cap missing' $EXIT_REJECTED
    }
    $anchorHours = [double]$anchor.wall_cap_hours
    $anchorSeconds = [double]$anchor.wall_cap_s
    if ([double]::IsNaN($anchorHours) -or [double]::IsInfinity($anchorHours) -or
            $anchorHours -le 0 -or [double]::IsNaN($anchorSeconds) -or
            [double]::IsInfinity($anchorSeconds) -or
            [Math]::Abs($anchorHours - [double]$approval.wall_cap_hours) -gt 1e-9 -or
            [Math]::Abs($anchorSeconds - $anchorHours * 3600.0) -gt 1e-6) {
        Reject 'launch_anchor wall cap differs from current approval/version' $EXIT_REJECTED
    }
    Test-AnchoredCap $anchor
    $existingProcess = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
        Where-Object { $_.CommandLine -like "*dual_rate_pair.py run $Tag *" -or $_.CommandLine -like "*dual_rate_pair.py resume $Tag *" }
    if ($existingProcess) { exit 0 }
    $registered = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    if (!$registered) { Reject 'On-demand training task not registered' $EXIT_REJECTED }
    if ($registered.Settings.MultipleInstances -ne 'IgnoreNew') { Reject 'MultipleInstances must be IgnoreNew' $EXIT_REJECTED }
    if ($registered.Triggers.Count -ne 0) { Reject 'Training task must have NO trigger (on-demand only)' $EXIT_REJECTED }
    # Resume must dispatch mode=resume with the explicit approved stage stop.
    $resumeAction = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\dual_rate_pair.vbs`" $Tag resume $StopAfter"
    Set-ScheduledTask -TaskName $task -Action $resumeAction | Out-Null
    Start-ScheduledTask -TaskName $task
    exit 0
}
# start (first launch only)
if ((Test-Path -LiteralPath (Join-Path $root 'started')) -or
        (Test-Path -LiteralPath (Join-Path $root 'launched')) -or
        (Test-Path -LiteralPath (Join-Path $root 'launch_anchor.json'))) {
    Reject 'Repeated trigger rejected: tag already launched' $EXIT_REJECTED
}
if (!$LaunchApproved) { Reject 'Owner window approval required for dual-rate E4 launch' $EXIT_REJECTED }
$approval = Assert-VersionAndApproval $StopAfter
$registered = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
if (!$registered) { Reject 'On-demand training task not registered' $EXIT_REJECTED }
if ($registered.Settings.MultipleInstances -ne 'IgnoreNew') { Reject 'MultipleInstances must be IgnoreNew' $EXIT_REJECTED }
if ($registered.Triggers.Count -ne 0) { Reject 'Training task must have NO trigger (on-demand only)' $EXIT_REJECTED }
# First launch dispatches run mode with the explicit approved stage stop.
$runAction = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$PSScriptRoot\dual_rate_pair.vbs`" $Tag run $StopAfter"
Set-ScheduledTask -TaskName $task -Action $runAction | Out-Null
Start-ScheduledTask -TaskName $task
exit 0
