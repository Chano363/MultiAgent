# D2b reward-term attribution: base vs ed_min (ADR-116). ASCII-only on purpose.
$ErrorActionPreference = 'Continue'
$repo = 'D:\Code\MultiAgent\traffic_rl_project'
$outDir = Join-Path $repo 'outputs\results\diag_20261213'
$log = Join-Path $repo 'outputs\logs\diag_20261214_d2b.log'
$cfg = 'configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml'
$py = '/home/chano/miniconda3/envs/traffic_rl/bin/python'

"[$((Get-Date).ToString('s'))] START D2b" | Out-File -FilePath $log -Encoding utf8 -Append

$arms = @(
    @{ name = 'base';     res = '0,0' },
    @{ name = 'edmin';    res = '-1,0' }
)
foreach ($a in $arms) {
    $cmd = "cd /mnt/d/Code/MultiAgent/traffic_rl_project && $py scripts/probes/d2b_reward_terms_probe.py --experiment $cfg --force-residual=$($a.res) --max_steps 3000 --out outputs/results/diag_20261213/d2b_terms_$($a.name).json"
    "`n[$((Get-Date).ToString('s'))] ARM $($a.name)" | Out-File -FilePath $log -Encoding utf8 -Append
    & wsl.exe -e bash -lc $cmd 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
    "ARM_EXIT $($a.name) rc=$LASTEXITCODE" | Out-File -FilePath $log -Encoding utf8 -Append
}
"done" | Out-File -FilePath (Join-Path $outDir 'd2b_DONE.txt') -Encoding utf8
