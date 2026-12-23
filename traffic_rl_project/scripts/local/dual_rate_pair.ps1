# Dual-rate E4 paired F/R coordinator wrapper (DRAFT; not registered by this repo state).
# Supported tags: dual_rate_e_pair_s2_YYYYMMDD_HHMMSS
# Training task is on-demand only (NO trigger); MultipleInstances=IgnoreNew.
# Cumulative wall clock is read from immutable launch_anchor.json by the wrapper
# (12h local time cap is only the fallback default; the approved cap is enforced)
# and by the Python coordinator; resume never resets the anchor.
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^dual_rate_e_pair_s2_\d{8}_\d{6}$')][string]$Tag,
    [Parameter(Mandatory=$true)][ValidateSet('register','check','start','resume','launch','verify')][string]$Mode,
    [ValidateSet('collect','fit','bc_eval','full')][string]$StopAfter,
    [ValidateSet('run','resume')][string]$InnerMode,
    [string]$AttemptId,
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
$scriptPath = $PSCommandPath
$stageRank = @{ collect = 0; fit = 1; bc_eval = 2; full = 3 }
function Reject([string]$Message, [int]$Code) {
    [Console]::Error.WriteLine("REJECTED: $Message")
    exit $Code
}
function Get-UtcNowText {
    return [DateTimeOffset]::UtcNow.ToString('o')
}
function Parse-Iso([string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value)) { return $null }
    if ($Value -notmatch '(Z|[+-][0-9]{2}:[0-9]{2})$') { return $null }
    try {
        return [DateTimeOffset]::Parse($Value, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::RoundtripKind)
    } catch {
        return $null
    }
}
function Get-Sha256Hex([byte[]]$Bytes) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        return (([BitConverter]::ToString($sha.ComputeHash($Bytes))) -replace '-', '').ToLowerInvariant()
    } finally {
        $sha.Dispose()
    }
}
function Get-FileSha256Lower([string]$Path) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        try {
            return (([BitConverter]::ToString($sha.ComputeHash($stream))) -replace '-', '').ToLowerInvariant()
        } finally {
            $stream.Dispose()
        }
    } finally {
        $sha.Dispose()
    }
}
function Get-DeploymentKey([string]$ProjectPath) {
    $norm = $ProjectPath.TrimEnd([char[]]@('\', '/')).Replace('/', '\').ToLowerInvariant()
    return (Get-Sha256Hex ([Text.Encoding]::UTF8.GetBytes($norm))).Substring(0, 16)
}
function Get-WindowsCanonicalDirectory([string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value)) { return $null }
    $candidate = $Value.Trim()
    if (!($candidate -match '^[A-Za-z]:[\\/]' -or $candidate.StartsWith('\\'))) { return $null }
    if (!(Test-Path -LiteralPath $candidate -PathType Container)) { return $null }
    try {
        return (Resolve-Path -LiteralPath $candidate).ProviderPath.TrimEnd([char[]]@('\', '/'))
    } catch {
        return $null
    }
}
function Get-WslCanonicalDirectory([string]$WindowsPath) {
    if ([string]::IsNullOrWhiteSpace($WindowsPath)) { return $null }
    $oldPref = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $out = & wsl.exe -e wslpath -u $WindowsPath 2>$null
        $code = $LASTEXITCODE
    } catch {
        return $null
    } finally {
        $ErrorActionPreference = $oldPref
    }
    if ($code -ne 0 -or $null -eq $out) { return $null }
    $wslPath = ([string]($out | Where-Object { ([string]$_).Trim().StartsWith('/') } | Select-Object -Last 1)).Trim()
    if ([string]::IsNullOrWhiteSpace($wslPath) -or !$wslPath.StartsWith('/')) { return $null }
    try {
        $ErrorActionPreference = 'Continue'
        $real = & wsl.exe -e realpath -e -- $wslPath 2>$null
        $code = $LASTEXITCODE
    } catch {
        return $null
    } finally {
        $ErrorActionPreference = $oldPref
    }
    if ($code -ne 0 -or $null -eq $real) { return $null }
    $canonical = ([string]($real | Where-Object { ([string]$_).Trim().StartsWith('/') } | Select-Object -Last 1)).Trim()
    if ([string]::IsNullOrWhiteSpace($canonical) -or !$canonical.StartsWith('/')) { return $null }
    return $canonical
}
function Get-WslExistingCanonicalDirectory([string]$WslPath) {
    if ([string]::IsNullOrWhiteSpace($WslPath) -or !$WslPath.StartsWith('/')) { return $null }
    $oldPref = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $real = & wsl.exe -e realpath -e -- $WslPath 2>$null
        $code = $LASTEXITCODE
    } catch {
        return $null
    } finally {
        $ErrorActionPreference = $oldPref
    }
    if ($code -ne 0 -or $null -eq $real) { return $null }
    $canonical = ([string]($real | Where-Object { ([string]$_).Trim().StartsWith('/') } | Select-Object -Last 1)).Trim()
    if ([string]::IsNullOrWhiteSpace($canonical) -or !$canonical.StartsWith('/')) { return $null }
    return $canonical
}
function Test-DeploymentRootMatch([string]$AnchorRoot, [string]$ProjectRoot) {
    if ([string]::IsNullOrWhiteSpace($AnchorRoot)) { return $false }
    $claimedRaw = $AnchorRoot.Trim()
    if ($claimedRaw -match '^[A-Za-z]:[\\/]' -or $claimedRaw.StartsWith('\\')) {
        $actual = Get-WindowsCanonicalDirectory $ProjectRoot
        $claimed = Get-WindowsCanonicalDirectory $claimedRaw
        if ($null -eq $actual -or $null -eq $claimed) { return $false }
        return [string]::Equals($actual, $claimed, [StringComparison]::OrdinalIgnoreCase)
    }
    if ($claimedRaw.StartsWith('/')) {
        $actual = Get-WslCanonicalDirectory $ProjectRoot
        $claimed = Get-WslExistingCanonicalDirectory $claimedRaw
        if ($null -eq $actual -or $null -eq $claimed) { return $false }
        return [string]::Equals($actual, $claimed, [StringComparison]::Ordinal)
    }
    return $false
}
function Read-JsonFile([string]$Path) {
    if (!(Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    try {
        return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        return $null
    }
}
function New-ExclusiveJsonFile([string]$Path, $Object) {
    $dir = Split-Path -Parent $Path
    if (!(Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
    }
    $json = $Object | ConvertTo-Json -Depth 8 -Compress
    $bytes = (New-Object System.Text.UTF8Encoding($false)).GetBytes($json)
    $stream = $null
    try {
        $stream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    } catch {
        return $false
    }
    try {
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush()
    } finally {
        $stream.Dispose()
    }
    return $true
}
function Get-NewAttemptId([string]$ActionMode) {
    $suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
    return ('{0}_{1}_{2}_{3}' -f (Get-Date -Format 'yyyyMMdd_HHmmss_fff'), $ActionMode, $PID, $suffix)
}
function New-LaunchAction([string]$ActionMode, [string]$StopStage, [string]$Attempt) {
    $launchArg = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$scriptPath`" -Tag $Tag -Mode launch -InnerMode $ActionMode -StopAfter $StopStage -AttemptId $Attempt"
    $actionArg = "//B //Nologo `"$hidden`" powershell.exe $launchArg"
    return New-ScheduledTaskAction -Execute 'wscript.exe' -Argument $actionArg
}
function Assert-LaunchIdentity([string]$ActionMode, [string]$Attempt) {
    if (@('run', 'resume') -notcontains $ActionMode) {
        Reject 'launch/verify requires -InnerMode run or resume' $EXIT_USAGE
    }
    if ([string]::IsNullOrWhiteSpace($Attempt) -or
            $Attempt -notmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{7,95}$') {
        Reject 'launch/verify requires valid -AttemptId' $EXIT_USAGE
    }
    if ([string]::IsNullOrWhiteSpace($StopAfter) -or !$stageRank.ContainsKey($StopAfter)) {
        Reject 'launch/verify requires explicit -StopAfter' $EXIT_USAGE
    }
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
    try {
        $out = & git -C $Project rev-parse --verify HEAD 2>$null
    } catch {
        return ''
    }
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
    try {
        $porcelain = & git -C $project status --porcelain=v1 --untracked-files=normal -- src scripts configs run_training.py 2>$null
    } catch {
        Reject 'frozen runtime paths have uncommitted or untracked changes' $EXIT_REJECTED
    }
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
    $capSeconds = [double]$Anchor.wall_cap_s
    if ($null -ne $Anchor.handoff -and $null -ne $Anchor.chain_handoff) {
        Reject 'launch_anchor has both handoff and chain_handoff' $EXIT_REJECTED
    }
    foreach ($capField in @('handoff', 'chain_handoff')) {
        if ($null -ne $Anchor.$capField) {
            if ($null -eq $Anchor.$capField.effective_wall_cap_s) {
                Reject "launch_anchor $capField effective_wall_cap_s missing" $EXIT_REJECTED
            }
            try { $capSeconds = [double]$Anchor.$capField.effective_wall_cap_s }
            catch { Reject "launch_anchor $capField effective_wall_cap_s invalid" $EXIT_REJECTED }
            if ([double]::IsNaN($capSeconds) -or [double]::IsInfinity($capSeconds) -or
                    $capSeconds -le 0 -or $capSeconds -gt [double]$Anchor.wall_cap_s + 1e-6) {
                Reject "launch_anchor $capField effective_wall_cap_s invalid" $EXIT_REJECTED
            }
        }
    }
    if ($elapsed -ge $capSeconds) {
        Set-Content -LiteralPath (Join-Path $root 'STOP') -Value 'cumulative wall time cap exceeded' -Encoding ascii
        [Console]::Error.WriteLine('TIMEOUT: cumulative wall time cap exceeded; STOP written')
        exit $EXIT_TIMEOUT
    }
}
function Get-StopState {
    $stopPath = Join-Path $root 'stage_stop.json'
    $hasStop = Test-Path -LiteralPath $stopPath
    $markers = @(Get-ChildItem -LiteralPath $root -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like 'STOPPED_AFTER_*' })
    if (!$hasStop -and $markers.Count -eq 0) { return 'running' }
    if (!$hasStop) { Reject 'incomplete stage stop state: stage_stop.json missing' $EXIT_REJECTED }
    if (!(Test-Path -LiteralPath $stopPath -PathType Leaf)) {
        Reject 'invalid stage_stop.json (not a file)' $EXIT_REJECTED
    }
    if ($markers.Count -ne 1) {
        Reject 'conflicting/incomplete STOPPED_AFTER markers' $EXIT_REJECTED
    }
    $marker = $markers[0]
    try {
        $doc = Get-Content -LiteralPath $stopPath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Reject 'invalid stage_stop.json' $EXIT_REJECTED
    }
    if ($null -eq $doc -or [string]$doc.tag -ne $Tag) {
        Reject 'stage_stop.json tag mismatch' $EXIT_REJECTED
    }
    $stopStage = [string]$doc.stage
    if (@('collect', 'fit', 'bc_eval') -notcontains $stopStage) {
        Reject "conflicting/invalid stage_stop stage: $stopStage" $EXIT_REJECTED
    }
    if ([string]::IsNullOrWhiteSpace([string]$doc.stopped_at)) {
        Reject 'stage_stop stopped_at missing' $EXIT_REJECTED
    }
    try { [void][DateTimeOffset]::Parse([string]$doc.stopped_at) }
    catch { Reject 'stage_stop stopped_at invalid' $EXIT_REJECTED }
    if ($marker.Name -ne "STOPPED_AFTER_$stopStage") {
        Reject "conflicting stage stop marker: $($marker.Name) vs $stopStage" $EXIT_REJECTED
    }
    return 'stopped'
}
function New-DispatchGrant([string]$GrantMode, [string]$StopStage, [string]$Attempt, $Approval) {
    if (Test-Path -LiteralPath $activeLockPath) {
        $holder = Read-JsonFile $activeLockPath
        $holderText = if ($null -ne $holder) { "attempt=$($holder.attempt_id) pid=$($holder.wrapper_pid)" } else { 'unknown' }
        Reject "active tag launch occupancy exists ($holderText); refusing new dispatch" $EXIT_REJECTED
    }
    $grantPath = Join-Path $dispatchDir "$Attempt.json"
    if (Test-Path -LiteralPath $grantPath) {
        Reject "dispatch grant already exists for attempt: $Attempt" $EXIT_REJECTED
    }
    $now = [DateTimeOffset]::UtcNow
    $ttlSeconds = 900
    $grant = [ordered]@{
        schema = 'dual_rate_dispatch_grant_v1'
        deployment_root = $project
        deployment_key = $deploymentKey
        tag = $Tag
        mode = $GrantMode
        stop_after = $StopStage
        attempt_id = $Attempt
        approved_commit = [string]$Approval.commit
        approved_stage = [string]$Approval.approved_stage
        wall_cap_hours = [double]$Approval.wall_cap_hours
        owner_approval_sha256 = Get-FileSha256Lower (Join-Path $root 'owner_approval.json')
        dispatched_at = $now.ToString('o')
        expires_at = $now.AddSeconds($ttlSeconds).ToString('o')
        dispatch_pid = $PID
    }
    if (!(New-ExclusiveJsonFile $grantPath $grant)) {
        Reject "dispatch grant already exists or could not be created for attempt: $Attempt" $EXIT_REJECTED
    }
    return $grantPath
}
function Assert-LaunchGrant([string]$GrantMode, [string]$StopStage, [string]$Attempt) {
    $grantPath = Join-Path $dispatchDir "$Attempt.json"
    if (!(Test-Path -LiteralPath $grantPath -PathType Leaf)) {
        Reject "missing dispatch grant; register alone does not authorize launch: $Attempt" $EXIT_REJECTED
    }
    $g = Read-JsonFile $grantPath
    if ($null -eq $g) { Reject 'invalid dispatch grant: unreadable JSON' $EXIT_REJECTED }
    $expectedFields = @('schema','deployment_root','deployment_key','tag','mode','stop_after','attempt_id',
        'approved_commit','approved_stage','wall_cap_hours','owner_approval_sha256',
        'dispatched_at','expires_at','dispatch_pid')
    $names = @($g.PSObject.Properties | ForEach-Object { $_.Name })
    $problems = @()
    foreach ($name in $expectedFields) {
        if ($names -notcontains $name) { $problems += "missing:$name" }
    }
    foreach ($name in $names) {
        if ($expectedFields -notcontains $name) { $problems += "extra:$name" }
    }
    if ($problems.Count -gt 0) {
        Reject ("invalid dispatch grant: " + ($problems -join '; ')) $EXIT_REJECTED
    }
    if ([string]$g.schema -ne 'dual_rate_dispatch_grant_v1') { $problems += 'schema_mismatch' }
    if ([string]$g.deployment_root -ne $project) { $problems += 'deployment_root_mismatch' }
    if ([string]$g.deployment_key -ne $deploymentKey) { $problems += 'deployment_key_mismatch' }
    if ([string]$g.tag -ne $Tag) { $problems += 'tag_mismatch' }
    if ([string]$g.mode -ne $GrantMode) { $problems += 'mode_mismatch' }
    if ([string]$g.stop_after -ne $StopStage) { $problems += 'stop_after_mismatch' }
    if ([string]$g.attempt_id -ne $Attempt) { $problems += 'attempt_id_mismatch' }
    $dispatched = Parse-Iso ([string]$g.dispatched_at)
    $expires = Parse-Iso ([string]$g.expires_at)
    if ($null -eq $dispatched) { $problems += 'dispatched_at_invalid' }
    if ($null -eq $expires) { $problems += 'expires_at_invalid' }
    if ($null -ne $dispatched -and $null -ne $expires) {
        if ($expires -le $dispatched) { $problems += 'time_inversion' }
        $now = [DateTimeOffset]::UtcNow
        if ($dispatched -gt $now.AddMinutes(5)) { $problems += 'dispatched_at_in_future' }
        if ($now -ge $expires) { $problems += 'dispatch_grant_expired' }
    }
    if ($problems.Count -gt 0) {
        Reject ("invalid dispatch grant: " + ($problems -join '; ')) $EXIT_REJECTED
    }
    return @{ path = $grantPath; doc = $g }
}
function Assert-RecoveryAnchor($Approval) {
    foreach ($name in @('started','launched','launch_anchor.json')) {
        if (!(Test-Path -LiteralPath (Join-Path $root $name) -PathType Leaf)) {
            Reject "recovery anchor missing ($name); refusing resume launch" $EXIT_REJECTED
        }
    }
    $anchor = Get-Anchor (Join-Path $root 'launch_anchor.json')
    if ($null -eq $anchor) { Reject 'recovery anchor missing/invalid; refusing resume launch' $EXIT_REJECTED }
    $problems = @()
    if ([string]$anchor.tag -ne $Tag) { $problems += 'tag_mismatch' }
    if ([string]$anchor.approved_commit -ne $Approval.commit) { $problems += 'approved_commit_mismatch' }
    if ([string]$anchor.approved_stop_after -ne $Approval.approved_stage) { $problems += 'approved_stop_after_mismatch' }
    if ($null -eq $anchor.created_epoch) { $problems += 'created_epoch_missing' }
    if ($null -eq $anchor.wall_cap_hours -or $null -eq $anchor.wall_cap_s) { $problems += 'wall_cap_missing' }
    if ($null -ne $anchor.created_epoch) {
        try {
            $created = [double]$anchor.created_epoch
            if ([double]::IsNaN($created) -or [double]::IsInfinity($created) -or $created -le 0) {
                $problems += 'created_epoch_invalid'
            }
        } catch { $problems += 'created_epoch_invalid' }
    }
    if ($null -ne $anchor.wall_cap_hours -and $null -ne $anchor.wall_cap_s) {
        try {
            $ah = [double]$anchor.wall_cap_hours
            $as = [double]$anchor.wall_cap_s
            if ([double]::IsNaN($ah) -or [double]::IsInfinity($ah) -or $ah -le 0 -or
                    [double]::IsNaN($as) -or [double]::IsInfinity($as) -or $as -le 0) {
                $problems += 'wall_cap_invalid'
            } elseif ([Math]::Abs($ah - [double]$Approval.wall_cap_hours) -gt 1e-9) {
                $problems += 'wall_cap_hours_mismatch'
            } elseif ([Math]::Abs($as - $ah * 3600.0) -gt 1e-6) {
                $problems += 'wall_cap_s_mismatch'
            }
        } catch { $problems += 'wall_cap_invalid' }
    }
    $anchorRoot = [string]$anchor.deployment_root
    if (!(Test-DeploymentRootMatch $anchorRoot $project)) {
        $problems += 'deployment_root_mismatch'
    }
    $arms = @()
    if ($null -ne $anchor.arms) { $arms = @($anchor.arms | ForEach-Object { [string]$_ }) }
    if ($arms.Count -ne 2 -or $arms[0] -ne 'F' -or $arms[1] -ne 'R') { $problems += 'arms_mismatch' }
    $capSeconds = $null
    if ($problems.Count -eq 0) {
        $capSeconds = [double]$anchor.wall_cap_s
        if ($null -ne $anchor.handoff -and $null -ne $anchor.chain_handoff) {
            $problems += 'handoff_chain_both_present'
        }
        foreach ($capField in @('handoff', 'chain_handoff')) {
            $capObj = $anchor.$capField
            if ($null -ne $capObj) {
                if ($null -eq $capObj.effective_wall_cap_s) {
                    $problems += ($capField + '_effective_cap_missing')
                } else {
                    try {
                        $eff = [double]$capObj.effective_wall_cap_s
                        if ([double]::IsNaN($eff) -or [double]::IsInfinity($eff) -or $eff -le 0 -or
                                $eff -gt ([double]$anchor.wall_cap_s + 1e-6)) {
                            $problems += ($capField + '_effective_cap_invalid')
                        } else {
                            $capSeconds = $eff
                        }
                    } catch { $problems += ($capField + '_effective_cap_invalid') }
                }
            }
        }
    }
    if ($problems.Count -eq 0) {
        $createdAt = Parse-Iso ([string]$anchor.created_at)
        if ($null -eq $createdAt) {
            $problems += 'created_at_invalid'
        } elseif ([Math]::Abs($createdAt.ToUnixTimeSeconds() - [double]$anchor.created_epoch) -gt 1.0) {
            $problems += 'created_at_epoch_mismatch'
        }
        $nowEpoch = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        if ($nowEpoch -lt ([double]$anchor.created_epoch - 1.0)) {
            $problems += 'clock_rollback'
        } elseif (([double]$nowEpoch - [double]$anchor.created_epoch) -ge $capSeconds) {
            $problems += 'wall_cap_expired'
        }
    }
    if ($problems.Count -gt 0) {
        Reject ("invalid/expired recovery anchor: " + ($problems -join '; ')) $EXIT_REJECTED
    }
}
function Assert-LaunchAuthorization([string]$GrantMode, [string]$StopStage, [string]$Attempt, $Grant) {
    $approval = Assert-VersionAndApproval $StopStage
    $g = $Grant.doc
    $problems = @()
    if ([string]$g.approved_commit -ne $approval.commit) { $problems += 'approved_commit_mismatch' }
    if ([string]$g.approved_stage -ne $approval.approved_stage) { $problems += 'approved_stage_mismatch' }
    try {
        $grantCap = [double]$g.wall_cap_hours
        if ([double]::IsNaN($grantCap) -or [double]::IsInfinity($grantCap) -or
                [Math]::Abs($grantCap - [double]$approval.wall_cap_hours) -gt 1e-9) {
            $problems += 'wall_cap_hours_mismatch'
        }
    } catch { $problems += 'wall_cap_hours_invalid' }
    $approvalSha = Get-FileSha256Lower (Join-Path $root 'owner_approval.json')
    if ([string]$g.owner_approval_sha256 -ne $approvalSha) { $problems += 'owner_approval_changed' }
    if ($problems.Count -gt 0) {
        Reject ("dispatch grant does not match current approval/version: " + ($problems -join '; ')) $EXIT_REJECTED
    }
    if ($GrantMode -eq 'run') {
        foreach ($name in @('started','launched','launch_anchor.json','FINISHED','FAILED')) {
            if (Test-Path -LiteralPath (Join-Path $root $name)) {
                Reject "run launch requires fresh tag; marker present: $name" $EXIT_REJECTED
            }
        }
    } else {
        Assert-RecoveryAnchor $approval
    }
    return $approval
}
function Release-TagLock([string]$OwnerAttempt) {
    $doc = Read-JsonFile $activeLockPath
    if ($null -eq $doc) { return }
    if ([string]$doc.attempt_id -ne $OwnerAttempt) { return }
    if (Test-Path -LiteralPath $activeLockPath) {
        Remove-Item -LiteralPath $activeLockPath -Force -ErrorAction SilentlyContinue
    }
}
$launchStateBase = Join-Path $project 'outputs\checkpoints\formation_10kt_1plus108\.dual_rate_launch_state'
$deploymentKey = Get-DeploymentKey $project
$deploymentState = Join-Path $launchStateBase $deploymentKey
$tagState = Join-Path $deploymentState $Tag
$dispatchDir = Join-Path $tagState 'dispatches'
$attemptBase = Join-Path $tagState 'attempts'
$activeLockPath = Join-Path $tagState 'active.lock'
if (!(Test-Path -LiteralPath (Join-Path $root 'inputs.json')) -or
        !(Test-Path -LiteralPath (Join-Path $root 'gate.ok'))) {
    Reject 'Prepare a fresh tag first (inputs.json/gate.ok missing)' $EXIT_REJECTED
}
if ($Mode -ne 'check' -and $Mode -ne 'verify' -and (Test-Path -LiteralPath (Join-Path $root 'STOP'))) {
    [Console]::Error.WriteLine('STOPPED: STOP present; refusing start/resume/register')
    exit $EXIT_STOP
}
if ($Mode -eq 'launch') {
    Assert-LaunchIdentity $InnerMode $AttemptId
    $grant = Assert-LaunchGrant $InnerMode $StopAfter $AttemptId
    $approval = Assert-LaunchAuthorization $InnerMode $StopAfter $AttemptId $grant
    $attemptDir = Join-Path $attemptBase $AttemptId
    $claimPath = Join-Path $attemptDir 'claim.json'
    $receiptPath = Join-Path $attemptDir 'receipt.json'
    $grantSha = Get-FileSha256Lower $grant.path
    if (Test-Path -LiteralPath $receiptPath) {
        Reject "launch receipt already exists for attempt ${AttemptId}; refusing replay" $EXIT_REJECTED
    }
    $claim = [ordered]@{
        schema = 'dual_rate_launch_claim_v1'
        deployment_root = $project
        deployment_key = $deploymentKey
        tag = $Tag
        mode = $InnerMode
        stop_after = $StopAfter
        attempt_id = $AttemptId
        dispatch_grant_sha256 = $grantSha
        wrapper_pid = $PID
        claimed_at = Get-UtcNowText
    }
    if (!(New-ExclusiveJsonFile $claimPath $claim)) {
        Reject "attempt already claimed; refusing duplicate dispatch: $AttemptId" $EXIT_REJECTED
    }
    $lockDoc = [ordered]@{
        schema = 'dual_rate_tag_active_v1'
        deployment_root = $project
        deployment_key = $deploymentKey
        tag = $Tag
        attempt_id = $AttemptId
        mode = $InnerMode
        stop_after = $StopAfter
        wrapper_pid = $PID
        claimed_at = Get-UtcNowText
    }
    if (!(New-ExclusiveJsonFile $activeLockPath $lockDoc)) {
        Remove-Item -LiteralPath $claimPath -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $attemptDir -Force -ErrorAction SilentlyContinue
        $holder = Read-JsonFile $activeLockPath
        $holderText = if ($null -ne $holder) {
            "attempt=$($holder.attempt_id) pid=$($holder.wrapper_pid)"
        } else { 'unknown' }
        Reject "overlapping active launch for tag ${Tag} (${holderText}); refusing concurrent dispatch" $EXIT_REJECTED
    }
    $vbs = Join-Path $PSScriptRoot 'dual_rate_pair.vbs'
    $startedAt = Get-UtcNowText
    $innerPid = $null
    $innerRc = 127
    $innerError = $null
    try {
        $wscriptPath = Join-Path $env:SystemRoot 'System32\wscript.exe'
        if (!(Test-Path -LiteralPath $wscriptPath)) { $wscriptPath = 'wscript.exe' }
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $wscriptPath
        $psi.Arguments = "//B //Nologo `"$vbs`" $Tag $InnerMode $StopAfter"
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $proc = [System.Diagnostics.Process]::Start($psi)
        if ($null -eq $proc) { throw 'wscript process did not start' }
        $innerPid = $proc.Id
        $proc.WaitForExit()
        $innerRc = [int]$proc.ExitCode
        $proc.Dispose()
    } catch {
        $innerError = $_.Exception.Message
    }
    $endedAt = Get-UtcNowText
    $receipt = [ordered]@{
        schema = 'dual_rate_launch_receipt_v1'
        completion_scope = 'launch_receipt_only_not_experiment_completion'
        tag = $Tag
        mode = $InnerMode
        stop_after = $StopAfter
        attempt_id = $AttemptId
        deployment_root = $project
        approved_commit = [string]$approval.commit
        owner_approval_sha256 = [string]$grant.doc.owner_approval_sha256
        dispatch_grant_sha256 = $grantSha
        wrapper_pid = $PID
        inner_pid = $innerPid
        inner_started_at = $startedAt
        inner_ended_at = $endedAt
        inner_returncode = [int]$innerRc
        inner_error = $innerError
        receipt_written_at = Get-UtcNowText
        outer_launcher = 'hidden_task.vbs'
        inner_script = 'dual_rate_pair.vbs'
    }
    $json = $receipt | ConvertTo-Json -Depth 8
    $tmp = Join-Path $attemptDir (".receipt.$PID.tmp")
    [IO.File]::WriteAllText($tmp, $json, (New-Object System.Text.UTF8Encoding($false)))
    try {
        [IO.File]::Move($tmp, $receiptPath)
    } catch {
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        throw
    }
    Release-TagLock $AttemptId
    exit $innerRc
}
if ($Mode -eq 'register') {
    if ([string]::IsNullOrWhiteSpace($StopAfter)) {
        Reject 'register requires explicit -StopAfter' $EXIT_USAGE
    }
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
        Reject 'Stale task exists; unregister it before registering a new one' $EXIT_REJECTED
    }
    $execLimitHours = 14.0
    if ($StopAfter -eq 'full') {
        $apPath = Join-Path $root 'owner_approval.json'
        if (!(Test-Path -LiteralPath $apPath -PathType Leaf)) {
            Reject 'owner_approval.json missing for full task registration' $EXIT_REJECTED
        }
        $apInfo = Get-ApprovalInfo $apPath
        $execLimitHours = [double]$apInfo.wall_cap_hours + 2.0
        if ($execLimitHours -lt 14.0) { $execLimitHours = 14.0 }
    }
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours $execLimitHours)
    $user = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
    $registerAttempt = Get-NewAttemptId 'run'
    $action = New-LaunchAction 'run' $StopAfter $registerAttempt
    Register-ScheduledTask -TaskName $task -Settings $settings -Principal $user -Action $action | Out-Null
    exit 0
}
if ($Mode -eq 'check') {
    $stopState = Get-StopState
    if ($stopState -eq 'stopped') { exit 0 }
    if (Test-Path -LiteralPath (Join-Path $root 'FINISHED')) { exit 0 }
    if (Test-Path -LiteralPath (Join-Path $root 'FAILED')) { exit 0 }
    $anchor = Get-Anchor (Join-Path $root 'launch_anchor.json')
    if ($null -ne $anchor) { Test-AnchoredCap $anchor }
    exit 0
}
if ([string]::IsNullOrWhiteSpace($StopAfter)) {
    Reject "$Mode requires explicit -StopAfter" $EXIT_USAGE
}
if ($Mode -eq 'verify') {
    Assert-LaunchIdentity $InnerMode $AttemptId
    $attemptDir = Join-Path $attemptBase $AttemptId
    $claimPath = Join-Path $attemptDir 'claim.json'
    $receiptPath = Join-Path $attemptDir 'receipt.json'
    if (!(Test-Path -LiteralPath $receiptPath -PathType Leaf)) {
        if (Test-Path -LiteralPath $claimPath -PathType Leaf) {
            Reject "incomplete launch (claim exists without receipt): $AttemptId" $EXIT_REJECTED
        }
        Reject "missing launch receipt: $AttemptId" $EXIT_REJECTED
    }
    $r = $null
    try {
        $r = Get-Content -LiteralPath $receiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Reject 'invalid launch receipt: unreadable JSON' $EXIT_REJECTED
    }
    if ($null -eq $r) { Reject 'invalid launch receipt: empty JSON' $EXIT_REJECTED }
    $receiptFields = @('schema','completion_scope','tag','mode','stop_after','attempt_id',
        'deployment_root','approved_commit','owner_approval_sha256','dispatch_grant_sha256',
        'wrapper_pid','inner_pid','inner_started_at','inner_ended_at','inner_returncode',
        'inner_error','receipt_written_at','outer_launcher','inner_script')
    $names = @($r.PSObject.Properties | ForEach-Object { $_.Name })
    $problems = @()
    foreach ($name in $receiptFields) {
        if ($names -notcontains $name) { $problems += "missing:$name" }
    }
    foreach ($name in $names) {
        if ($receiptFields -notcontains $name) { $problems += "extra:$name" }
    }
    if ($problems.Count -gt 0) {
        Reject ("invalid launch receipt: " + ($problems -join '; ')) $EXIT_REJECTED
    }
    if ([string]$r.schema -ne 'dual_rate_launch_receipt_v1') { $problems += 'schema_mismatch' }
    if ([string]$r.completion_scope -ne 'launch_receipt_only_not_experiment_completion') {
        $problems += 'completion_scope_mismatch'
    }
    if ([string]$r.tag -ne $Tag) { $problems += 'tag_mismatch' }
    if ([string]$r.mode -ne $InnerMode) { $problems += 'mode_mismatch' }
    if ([string]$r.stop_after -ne $StopAfter) { $problems += 'stop_after_mismatch' }
    if ([string]$r.attempt_id -ne $AttemptId) { $problems += 'attempt_id_mismatch' }
    if ([string]$r.deployment_root -ne $project) { $problems += 'deployment_root_mismatch' }
    if ([string]$r.outer_launcher -ne 'hidden_task.vbs') { $problems += 'outer_launcher_mismatch' }
    if ([string]$r.inner_script -ne 'dual_rate_pair.vbs') { $problems += 'inner_script_mismatch' }
    if ([string]$r.approved_commit -notmatch '^[0-9a-f]{40}$') { $problems += 'approved_commit_invalid' }
    $approvalPath = Join-Path $root 'owner_approval.json'
    if (!(Test-Path -LiteralPath $approvalPath -PathType Leaf)) {
        $problems += 'owner_approval_missing'
    } else {
        $approvalShaNow = Get-FileSha256Lower $approvalPath
        if ([string]$r.owner_approval_sha256 -ne $approvalShaNow) {
            $problems += 'owner_approval_sha256_mismatch'
        }
        $approvalDoc = Read-JsonFile $approvalPath
        if ($null -eq $approvalDoc) {
            $problems += 'owner_approval_invalid'
        } else {
            $approvedCommitNow = $null
            foreach ($key in @('approved_commit','git_commit','commit','approved_git_commit')) {
                if ($null -ne $approvalDoc.$key) {
                    $approvedCommitNow = ([string]$approvalDoc.$key).Trim().ToLowerInvariant()
                    break
                }
            }
            if ([string]$r.approved_commit -ne $approvedCommitNow) {
                $problems += 'approved_commit_mismatch'
            }
        }
    }
    $grantPath = Join-Path $dispatchDir "$AttemptId.json"
    if (!(Test-Path -LiteralPath $grantPath -PathType Leaf)) {
        $problems += 'dispatch_grant_missing'
    } else {
        $grantShaNow = Get-FileSha256Lower $grantPath
        if ([string]$r.dispatch_grant_sha256 -ne $grantShaNow) {
            $problems += 'dispatch_grant_sha256_mismatch'
        }
        $g = Read-JsonFile $grantPath
        if ($null -eq $g) {
            $problems += 'dispatch_grant_invalid'
        } else {
            if ([string]$g.tag -ne $Tag) { $problems += 'dispatch_grant_tag_mismatch' }
            if ([string]$g.mode -ne $InnerMode) { $problems += 'dispatch_grant_mode_mismatch' }
            if ([string]$g.stop_after -ne $StopAfter) { $problems += 'dispatch_grant_stop_after_mismatch' }
            if ([string]$g.attempt_id -ne $AttemptId) { $problems += 'dispatch_grant_attempt_id_mismatch' }
        }
    }
    $wrapperPidOk = (($r.wrapper_pid -is [int]) -or ($r.wrapper_pid -is [long])) -and ([long]$r.wrapper_pid -gt 0)
    if (!$wrapperPidOk) { $problems += 'wrapper_pid_invalid' }
    $innerPidValidType = $null -eq $r.inner_pid -or ($r.inner_pid -is [int]) -or ($r.inner_pid -is [long])
    $innerPidOk = $false
    if (!$innerPidValidType) {
        $problems += 'inner_pid_invalid'
    } elseif ($null -ne $r.inner_pid) {
        $innerPidOk = ([long]$r.inner_pid -gt 0)
        if (!$innerPidOk) { $problems += 'inner_pid_invalid' }
    }
    $rcIsInt = (($r.inner_returncode -is [int]) -or ($r.inner_returncode -is [long]))
    if (!$rcIsInt) {
        $problems += 'inner_returncode_not_integer'
    } elseif (([long]$r.inner_returncode -lt 0) -or ([long]$r.inner_returncode -gt 2147483647)) {
        $problems += 'inner_returncode_out_of_range'
    }
    $errTypeOk = $null -eq $r.inner_error -or ($r.inner_error -is [string])
    if (!$errTypeOk) { $problems += 'inner_error_invalid' }
    $startedDt = Parse-Iso ([string]$r.inner_started_at)
    $endedDt = Parse-Iso ([string]$r.inner_ended_at)
    $writtenDt = Parse-Iso ([string]$r.receipt_written_at)
    if ($null -eq $startedDt) { $problems += 'inner_started_at_invalid' }
    if ($null -eq $endedDt) { $problems += 'inner_ended_at_invalid' }
    if ($null -eq $writtenDt) { $problems += 'receipt_written_at_invalid' }
    if ($null -ne $startedDt -and $null -ne $endedDt -and $endedDt -lt $startedDt) {
        $problems += 'time_inversion_inner'
    }
    if ($null -ne $endedDt -and $null -ne $writtenDt -and $writtenDt -lt $endedDt) {
        $problems += 'time_inversion_receipt'
    }
    if ($rcIsInt -and $errTypeOk) {
        $rcValue = [long]$r.inner_returncode
        $hasError = ($null -ne $r.inner_error) -and (![string]::IsNullOrWhiteSpace([string]$r.inner_error))
        if ($rcValue -eq 0) {
            if ($hasError) { $problems += 'success_with_error' }
            if ($null -eq $r.inner_pid -or -not $innerPidOk) { $problems += 'success_without_inner_pid' }
        } else {
            if (-not $innerPidOk -and -not $hasError) {
                $problems += 'failure_without_pid_or_error'
            }
        }
    }
    if ($problems.Count -gt 0) {
        Reject ("invalid launch receipt: " + ($problems -join '; ')) $EXIT_REJECTED
    }
    $innerRc = [int]$r.inner_returncode
    if ($innerRc -ne 0) {
        Write-Output ("LAUNCH_RECEIPT_FAILED attempt=$AttemptId inner_returncode=$innerRc")
        Write-Output 'EXPERIMENT_COMPLETE=false'
        exit $innerRc
    }
    Write-Output ("LAUNCH_RECEIPT_OK attempt=$AttemptId")
    Write-Output 'EXPERIMENT_COMPLETE=false'
    exit 0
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
    $resumeAttempt = Get-NewAttemptId 'resume'
    $resumeGrant = New-DispatchGrant 'resume' $StopAfter $resumeAttempt $approval
    $resumeAction = New-LaunchAction 'resume' $StopAfter $resumeAttempt
    Set-ScheduledTask -TaskName $task -Action $resumeAction | Out-Null
    Start-ScheduledTask -TaskName $task
    Write-Output "LAUNCH_ATTEMPT=$resumeAttempt"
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
$runAttempt = Get-NewAttemptId 'run'
$runGrant = New-DispatchGrant 'run' $StopAfter $runAttempt $approval
$runAction = New-LaunchAction 'run' $StopAfter $runAttempt
Set-ScheduledTask -TaskName $task -Action $runAction | Out-Null
Start-ScheduledTask -TaskName $task
Write-Output "LAUNCH_ATTEMPT=$runAttempt"
exit 0
