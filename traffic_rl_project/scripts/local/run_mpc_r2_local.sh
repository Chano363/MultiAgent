#!/usr/bin/env bash
# Local same-condition Tube MPC R2 run (0 CNY): MT-2 plant, official 49.6 km
# profile, start 4300 m, init 60 km/h, fixed-60 protocol.
set -uo pipefail
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90

TAG=r2_local_20261209
OUT="outputs/results/mpc_baseline/$TAG"
LOG="outputs/logs/local/mpc_${TAG}.log"
mkdir -p outputs/logs/local
rm -rf "$OUT"
echo "[mpc_start] $(date -Is)" > "$LOG"
python src/evaluation/evaluate_mpc_tube.py \
  --out_dir "$OUT" --coupler mt2 --max_steps 31500 --seed 0 >> "$LOG" 2>&1
RC=$?
echo "$RC" > "$OUT/exit_code.txt" 2>/dev/null || true
echo "[mpc_done] rc=$RC $(date -Is)" >> "$LOG"
exit "$RC"
