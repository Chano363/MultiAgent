# D3 ed_min arm rerun (ADR-116). The first attempt died in argparse because a value
# starting with '-' was parsed as an option; use the '=' form for --force-residual.
# ASCII-only on purpose (PS 5.1 reads this file without BOM).

$ErrorActionPreference = 'Continue'
$repo = 'D:\Code\MultiAgent\traffic_rl_project'
$outDir = Join-Path $repo 'outputs\results\diag_20261213'
$log = Join-Path $repo 'outputs\logs\diag_20261214_d3_edmin.log'
$ckpt = 'outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/mappo_fleet_ep15_dec_ad2_cp_seed0.pt'
$cfg = 'configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml'
$py = '/home/chano/miniconda3/envs/traffic_rl/bin/python'

"[$((Get-Date).ToString('s'))] START ed_min rerun" | Out-File -FilePath $log -Encoding utf8 -Append
$cmd = "cd /mnt/d/Code/MultiAgent/traffic_rl_project && $py src/evaluation/evaluate_decompose.py --mode decompose_m1 --checkpoint $ckpt --experiment $cfg --max_steps 31500 --n_seed 3 --out_suffix diag_d3_ed_min --force-residual=-1,0 --record-ed-audit --save-trajectory"
& wsl.exe -e bash -lc $cmd 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
$rc = $LASTEXITCODE
"ARM_EXIT ed_min rc=$rc" | Out-File -FilePath $log -Encoding utf8 -Append
"$rc" | Out-File -FilePath (Join-Path $outDir 'd3_exit_ed_min.txt') -Encoding utf8
"done" | Out-File -FilePath (Join-Path $outDir 'd3_edmin_DONE.txt') -Encoding utf8
