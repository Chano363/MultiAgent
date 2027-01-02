#!/usr/bin/env bash
# ADR-107: feasibility probe for the pure direct arm with traction authority.
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
mkdir -p outputs/logs/adr103
if [ -f outputs/logs/adr103/probe_traction.done ]; then
  exit 0
fi
LOCK=outputs/logs/adr103/probe_traction.lock
if ! mkdir "$LOCK" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT

python scripts/probes/probe_direct_traction.py \
  --config configs/experiments/formation_ed_ab_3train_1plus108_w20_direct.yaml \
  --out outputs/logs/adr103/probe_traction.json \
  > outputs/logs/adr103/probe_traction.log 2>&1
echo $? > outputs/logs/adr103/probe_traction.exit_code
touch outputs/logs/adr103/probe_traction.done
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_ADR107_traction_probe /F >/dev/null 2>&1 || true
fi
