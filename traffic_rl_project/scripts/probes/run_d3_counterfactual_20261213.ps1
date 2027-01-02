# D3 counterfactual lever probe (ADR-116). ASCII-only on purpose: PS 5.1 reads
# this file without BOM, so non-ASCII comments would be mangled.
# Runs five full-route deterministic evaluations with --force-residual.
# Registered via schtasks (independent process tree), never from an IDE terminal.

$ErrorActionPreference = 'Continue'
$repo = 'D:\Code\MultiAgent\traffic_rl_project'
$outDir = Join-Path $repo 'outputs\results\diag_20261213'
$logDir = Join-Path $repo 'outputs\logs'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$log = Join-Path $logDir 'diag_20261213_d3.log'
$ckpt = 'outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/mappo_fleet_ep15_dec_ad2_cp_seed0.pt'
$cfg = 'configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml'
$py = '/home/chano/miniconda3/envs/traffic_rl/bin/python'

$arms = @(
    @{ name = 'base';   res = '0,0' },
    @{ name = 'ab_off'; res = '0,0.2' },
    @{ name = 'ab_on';  res = '0,-0.2' },
    @{ name = 'ed_max'; res = '1,0' },
    @{ name = 'ed_min'; res = '-1,0' }
)

"[$((Get-Date).ToString('s'))] START D3 counterfactual probe" | Out-File -FilePath $log -Encoding utf8 -Append
"[$((Get-Date).ToString('s'))] START" | Out-File -FilePath (Join-Path $outDir 'd3_STARTED.txt') -Encoding utf8

foreach ($a in $arms) {
    $suffix = "diag_d3_$($a.name)"
    $cmd = "cd /mnt/d/Code/MultiAgent/traffic_rl_project && $py src/evaluation/evaluate_decompose.py --mode decompose_m1 --checkpoint $ckpt --experiment $cfg --max_steps 31500 --out_suffix $suffix --force-residual '$($a.res)' --record-ed-audit --save-trajectory"
    "`n[$((Get-Date).ToString('s'))] ARM $($a.name) res=$($a.res)" | Out-File -FilePath $log -Encoding utf8 -Append
    & wsl.exe -e bash -lc $cmd 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
    $rc = $LASTEXITCODE
    "ARM_EXIT $($a.name) rc=$rc" | Out-File -FilePath $log -Encoding utf8 -Append
    "$rc" | Out-File -FilePath (Join-Path $outDir "d3_exit_$($a.name).txt") -Encoding utf8
}

"`n[$((Get-Date).ToString('s'))] ALL ARMS DONE" | Out-File -FilePath $log -Encoding utf8 -Append
"done" | Out-File -FilePath (Join-Path $outDir 'd3_DONE.txt') -Encoding utf8
