#!/usr/bin/env bash
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
mkdir -p outputs/logs/stage2
python scripts/probes/probe_direct_ab_three_level.py \
  --config configs/experiments/formation_ed_ab_3train_1plus108_stage2_direct_scratch.yaml \
  --out outputs/logs/stage2/probe_direct_ab_four_level.json \
  > outputs/logs/stage2/probe_four_level.log 2>&1
RC=$?
echo "$RC" > outputs/logs/stage2/probe_four_level.exit_code
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_Stage2_Probe /F >/dev/null 2>&1 || true
fi
exit "$RC"
