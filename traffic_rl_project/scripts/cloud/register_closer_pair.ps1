# Register the dual-active resilient closer pair for a training window.
# ASCII-only for PowerShell 5.1 safety.
#
# Usage (owner has approved the window; register BEFORE boot - red line 6):
#   powershell -NoProfile -ExecutionPolicy Bypass -File register_closer_pair.ps1 `
#     -RunTag w4xxx_full_YYYYMMDD -Ip 47.120.x.x -DeadlineMin 480 `
#     -StartMarker w4xxx_START -TaskPrefix w4xxx
#
# Generates a shared JSON config, registers TWO scheduled tasks (primary + backup),
# starts both, and prints their states. Both tasks run closer_wrapper_resilient.ps1:
# self-healing + idempotent API stop + CLOSEOUT_OK-only exit.
param(
  [Parameter(Mandatory=$true)][string]$RunTag,
  [Parameter(Mandatory=$true)][string]$Ip,
  [Parameter(Mandatory=$true)][int]$DeadlineMin,
  [Parameter(Mandatory=$true)][string]$StartMarker,
  [Parameter(Mandatory=$true)][string]$TaskPrefix,
  [string]$Instance = 'i-f8zcp6vvis4rnztw0p9y',
  [string]$Region = 'cn-heyuan',
  [string]$ExitPattern = 'train_rc=',
  [int]$ExitMinCount = 1,
  [string[]]$ExtraPullGlob = @(),
  [int]$PullTimeoutS = 0,
  [switch]$DryRun
)

$base = 'D:\Code\MultiAgent\traffic_rl_project'
# Closer configs are operational artifacts, not a new outputs/ first-level category.
# They live under the registered logs/ tree (EXECUTION_RULES output-layout R1 and section 1) which is
# gitignored, so instance ids and IPs never enter git. Never create outputs\configs here.
$cfgDir = Join-Path $base 'outputs\logs\cloud'; New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null
# 2026-11-21 FIX: a drill gets its own config file AND its own run_tag suffix.
# Sharing the real run_tag would make the drill wrapper write into the SAME
# closer_<tag>_primary*.log files as a live window -> interleaved traces again
# (the exact defect that per-run_tag log scoping was introduced to fix).
$drySuffix = if ($DryRun) { '_dryrun' } else { '' }
$cfgPath = Join-Path $cfgDir "closer_${RunTag}${drySuffix}.json"
$remoteRoot = '/root/traffic_rl_project/outputs'
$tag = "${RunTag}${drySuffix}"
$cfg = [ordered]@{
  run_tag        = $tag
  instance       = $Instance
  region         = $Region
  ip             = $Ip
  deadline_min   = $DeadlineMin
  marker         = "$remoteRoot/results/formation_10kt_1plus108/$tag/exit_code.txt"
  # [2026-11-21 ADR-085 s19.73] quick-eval completion gate: when training has
  #   finished but the full-route quick eval is still running, closer must NOT stop.
  #   (Observed incident: window 12 intervention side training ended 21:28:37 =>
  #    closer stopped the instance 21:31:43 => the ep4 quick eval never started.)
  quick_eval_dir = "$remoteRoot/results/formation_10kt_1plus108/$tag"
  # quick-eval watcher log (read `watch_start ... every=N` to compute the set of
  #   episode numbers that are expected to be evaluated)
  quick_eval_log = "$remoteRoot/logs/cloud/quick_eval_$tag.log"
  log            = "$remoteRoot/logs/cloud/lifecycle_${tag}.txt"
  start_marker   = $StartMarker
  exit_pattern   = $ExitPattern
  exit_min_count = $ExitMinCount
  poll_s         = 120
  abort_glob     = @(
    "$remoteRoot/results/formation_10kt_1plus108/$tag/BREAK_LINE.txt",
    "$remoteRoot/results/formation_10kt_1plus108/$tag/DEAD_*.txt"
  )
  # NOTE (2026-11-19): quick-eval results live in results/decompose/ (file name
  # contains run_tag), while training products live in results/formation_.../<run_tag>/.
  # A single glob missed the quick-eval JSON (pilot: not pulled back) => two globs.
  pull_glob     = @("$remoteRoot/results/formation_10kt_1plus108/$tag/*", "$remoteRoot/results/decompose/*${tag}*") + $ExtraPullGlob
  pull_timeout_s = $PullTimeoutS
}
$cfgJson = $cfg | ConvertTo-Json -Depth 5
# UTF-8 WITHOUT BOM: schtasks readers use PowerShell, but python json.load must also work.
[System.IO.File]::WriteAllText($cfgPath, $cfgJson, (New-Object System.Text.UTF8Encoding($false)))
Write-Output "config=$cfgPath"

$wrapper = Join-Path $base 'scripts\cloud\closer_wrapper_resilient.ps1'
# 2026-11-20 FIX (idle-burn root cause): old Register-ScheduledTask had no -Trigger and
# used Interactive logon => once the wrapper process died with the interactive session,
# the task stayed Ready forever and self-heal never happened (4 historical closers all Ready).
# Fix = 3 things: (1) 5min repetition trigger (re-launches a dead wrapper within 5min,
# recomputing remaining deadline so the billing window never extends);
# (2) MultipleInstances=IgnoreNew (no duplicate python while one is running);
# (3) try S4U logon, fall back to Interactive+trigger if not permitted.
# Ultimate backstop: register_billing_guard.ps1 (pure API, hard stop at absolute deadline).
# NOTE: keep this file ASCII-only - PS 5.1 mis-decodes BOM-less UTF-8 and breaks parsing.
$repInterval = New-TimeSpan -Minutes 5
$repDuration = New-TimeSpan -Days 3
$startAt = (Get-Date).AddSeconds(10)
$trigger = New-ScheduledTaskTrigger -Once -At $startAt -RepetitionInterval $repInterval -RepetitionDuration $repDuration
$execLimit = New-TimeSpan -Days 3
# 2026-11-20 FIX #2 (second idle-burn incident): the closer pair was terminated at
# 19:53:21 (LastTaskResult=0x800703E3, NumberOfMissedRuns=3) while the window was
# still training -> abort-glob never fired, nothing stopped the instance by itself.
# Settings-level causes addressed here:
#   - DisallowStartIfOnBatteries / StopIfGoingOnBatteries default TRUE: switching to
#     battery STOPS the running task. -AllowStartIfOnBatteries turns the first off,
#     -DontStopIfGoingOnBatteries turns the second off (verified: it is the only
#     switch that actually sets StopIfGoingOnBatteries=False).
#   - StartWhenAvailable default FALSE: a missed trigger was never made up.
#   - RestartCount default 0: the task had no self-restart; it depended on triggers only.
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit $execLimit -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
foreach ($role in @('primary','backup')) {
  # 2026-11-21 FIX: a DRILL must never be able to overwrite a live window's
  # guard. The real task name is "${TaskPrefix}_closer_$role" and registration
  # uses -Force, so a drill on the same prefix used to silently REPLACE the
  # running window's primary/backup task (and its wrapper, which holds the
  # remaining-deadline state). Drill tasks therefore get a distinct suffix.
  $name = if ($DryRun) { "${TaskPrefix}_dryrun_closer_$role" } else { "${TaskPrefix}_closer_$role" }
  $argStr = "-NoProfile -ExecutionPolicy Bypass -File `"$wrapper`" -Config `"$cfgPath`" -Role $role"
  if ($DryRun) { $argStr += ' -DryRun' }
  $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argStr
  # S4U needs SeBatchLogonRight: a non-admin session can create the principal object,
  # but Register fails with access denied. Wrap the Register itself in try, fall back
  # to Interactive+trigger. Both modes carry the 5min trigger (the core of this fix).
  $mode = 'Interactive+trigger'
  try {
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force -ErrorAction Stop | Out-Null
    $mode = 'S4U'
  } catch {
    Write-Output "S4U register unavailable ($($_.Exception.Message)) -> fallback Interactive+trigger"
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force -ErrorAction Stop | Out-Null
  }
  Start-ScheduledTask -TaskName $name
  $st = (Get-ScheduledTask -TaskName $name).State
  Write-Output "task=$name state=$st logon=$mode triggers=$((Get-ScheduledTask -TaskName $name).Triggers.Count)"
}
if ($DryRun) {
  # 2026-11-21 FIX: a drill must not leave a live guard behind. The 5min
  # repetition trigger would keep re-launching the drill wrapper for up to 3
  # days, and the wrapper would keep polling a real instance. Stop + unregister
  # both drill tasks; the drill has already proven registration+start worked.
  foreach ($role in @('primary','backup')) {
    $drillName = "${TaskPrefix}_dryrun_closer_$role"
    try { Stop-ScheduledTask -TaskName $drillName -ErrorAction SilentlyContinue } catch {}
    try { Unregister-ScheduledTask -TaskName $drillName -Confirm:$false -ErrorAction SilentlyContinue } catch {}
  }
  Write-Output "DRILL_CLEANED prefix=$TaskPrefix (drill tasks stopped+unregistered; no live guard left behind)"
}
Write-Output "DUAL_ACTIVE_REGISTERED prefix=$TaskPrefix deadline_min=$DeadlineMin dryrun=$DryRun (5min-trigger + IgnoreNew + self-heal)"
