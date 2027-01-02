# ADR-116 corrected diagnostics: D1 per-agent AB audit + D2 actual-policy reward terms.
# ASCII-only on purpose (PS 5.1 reads this file without BOM).
$ErrorActionPreference = 'Continue'
$repo = 'D:\Code\MultiAgent\traffic_rl_project'
$outDir = Join-Path $repo 'outputs\results\diag_20261214'
$log = Join-Path $repo 'outputs\logs\diag_20261214_d1d2.log'
$cfg = 'configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml'
$py = '/home/chano/miniconda3/envs/traffic_rl/bin/python'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

"[$((Get-Date).ToString('s'))] START D1/D2 corrected batch" | Out-File -FilePath $log -Encoding utf8 -Append

# D1: corrected per-agent, per-decision AB audit over the full route (seed 0, ep15).
$cmd = "cd /mnt/d/Code/MultiAgent/traffic_rl_project && $py scripts/probes/d1_ab_channel_probe.py --checkpoint outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/mappo_fleet_ep15_dec_ad2_cp_seed0.pt --experiment $cfg --max_steps 31500 --out outputs/results/diag_20261214/d1_ab_channel_seed0_full.json"
"`n[$((Get-Date).ToString('s'))] D1 full-route seed0" | Out-File -FilePath $log -Encoding utf8 -Append
& wsl.exe -e bash -lc $cmd 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
"D1_EXIT rc=$LASTEXITCODE" | Out-File -FilePath $log -Encoding utf8 -Append

# D2: actual-policy reward terms, BC vs seed0 vs seed3 (fixed-60, full route).
$names = @('bc', 's0', 's3')
$ckpts = @(
    'outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/bc_warmstart.pt',
    'outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/mappo_fleet_ep15_dec_ad2_cp_seed0.pt',
    'outputs/checkpoints/formation_10kt_1plus108/w20_5seed_20261204/s3/mappo_fleet_ep15_dec_ad2_cp_seed3.pt'
)
for ($i = 0; $i -lt $names.Length; $i++) {
    $cmd = "cd /mnt/d/Code/MultiAgent/traffic_rl_project && $py scripts/probes/d2_reward_terms_policy_probe.py --checkpoint $($ckpts[$i]) --experiment $cfg --max_steps 31500 --out outputs/results/diag_20261214/d2_terms_$($names[$i]).json"
    "`n[$((Get-Date).ToString('s'))] D2 actual-policy $($names[$i])" | Out-File -FilePath $log -Encoding utf8 -Append
    & wsl.exe -e bash -lc $cmd 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
    "D2_EXIT $($names[$i]) rc=$LASTEXITCODE" | Out-File -FilePath $log -Encoding utf8 -Append
}

"done" | Out-File -FilePath (Join-Path $outDir 'd1d2_DONE.txt') -Encoding utf8
