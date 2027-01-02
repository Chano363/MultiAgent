#!/usr/bin/env bash
# R2 (same safety layer + dynamic target): Tube MPC with the RL ATP SafetyLayer.
set -uo pipefail
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
TAG=r2_safety_20261209
OUT="outputs/results/mpc_baseline/$TAG"
LOG="outputs/logs/local/mpc_${TAG}.log"
mkdir -p outputs/logs/local
rm -rf "$OUT"
echo "[mpc_safety_start] $(date -Is)" > "$LOG"
python src/evaluation/evaluate_mpc_tube.py \
  --out_dir "$OUT" --coupler mt2 --max_steps 31500 --seed 0 \
  --dynamic-gap --safety-layer >> "$LOG" 2>&1
RC=$?
echo "$RC" > "$OUT/exit_code.txt" 2>/dev/null || true
echo "[mpc_safety_done] rc=$RC $(date -Is)" >> "$LOG"
exit "$RC"
