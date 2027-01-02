#!/usr/bin/env bash
# Full-route zero-regression check for the 2026-12-14 performance refactor.
# Re-runs archived arm bc_e0 (old code) with the optimised code and compares
# every trajectory array bitwise. Diagnostic only; new directory, no overwrite.
set -euo pipefail
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 1
PY=/home/chano/miniconda3/envs/traffic_rl/bin/python
CFG=configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml
BCK=outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/bc_warmstart.pt
OLD=outputs/results/paired_reward_20261214/bc_e0
OUT=${OUT:-outputs/results/perf_verify_20261214/bc_e0_new}
LOG=${LOG:-outputs/logs/perf_verify_bc_e0.log}
mkdir -p outputs/logs
test ! -e "$OUT"
test ! -e "$LOG"
# Collector requires an exclusively created out-dir (exist_ok=False).
trap 'mkdir -p "${OUT}"; echo "failed rc=$? at line $LINENO" > "${OUT}/VERIFY_FAILED.txt"' ERR
echo "[$(date -Is)] START bc_e0 new code" | tee -a "$LOG"

"$PY" scripts/probes/paired_reward_collector.py \
  --checkpoint "$BCK" --experiment "$CFG" --eval-seed 0 \
  --max-steps 45000 --out-dir "$OUT" >> "$LOG" 2>&1
echo "[$(date -Is)] collector done" | tee -a "$LOG"

"$PY" scripts/probes/validate_paired_collection.py "$OUT" >> "$LOG" 2>&1
echo "[$(date -Is)] validate done" | tee -a "$LOG"

"$PY" scripts/probes/compare_trajectory_bitwise.py \
  "$OLD" "$OUT" --out "$OUT/bitwise_compare.json" >> "$LOG" 2>&1
echo "[$(date -Is)] bitwise compare done" | tee -a "$LOG"

echo "done" > "$OUT/VERIFY_DONE.txt"
echo "[$(date -Is)] DONE" | tee -a "$LOG"
