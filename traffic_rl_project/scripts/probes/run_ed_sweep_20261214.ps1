# ADR-116 D4: local ED-residual sweep around the BC operating point.
# Purpose: measure d(reward)/d(ed) and d(gap)/d(ed) near zero, where the policy lives.
# ASCII-only on purpose.
$ErrorActionPreference = 'Continue'
$repo = 'D:\Code\MultiAgent\traffic_rl_project'
$outDir = Join-Path $repo 'outputs\results\diag_20261214'
$log = Join-Path $repo 'outputs\logs\diag_20261214_edsweep.log'
$cfg = 'configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml'
$ckpt = 'outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/mappo_fleet_ep15_dec_ad2_cp_seed0.pt'
$py = '/home/chano/miniconda3/envs/traffic_rl/bin/python'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

"[$((Get-Date).ToString('s'))] START ED local sweep" | Out-File -FilePath $log -Encoding utf8 -Append

$vals = @('-0.10', '-0.05', '0.05', '0.10')
foreach ($v in $vals) {
    $tag = $v.Replace('.', 'p').Replace('-', 'm')
    $cmd = "cd /mnt/d/Code/MultiAgent/traffic_rl_project && $py src/evaluation/evaluate_decompose.py --mode decompose_m1 --checkpoint $ckpt --experiment $cfg --max_steps 31500 --n_seed 1 --out_suffix diag_d4_ed$tag --force-residual=$v,0 --save-trajectory"
    "`n[$((Get-Date).ToString('s'))] ARM ed=$v" | Out-File -FilePath $log -Encoding utf8 -Append
    & wsl.exe -e bash -lc $cmd 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
    "ARM_EXIT ed=$v rc=$LASTEXITCODE" | Out-File -FilePath $log -Encoding utf8 -Append
}

"done" | Out-File -FilePath (Join-Path $outDir 'edsweep_DONE.txt') -Encoding utf8
