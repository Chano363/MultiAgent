#!/usr/bin/env bash
# ADR-116: initial BC and s3 batch, or extend with s1, s2 and s4 reusing BC.
# Local, zero cloud cost, diagnostic only. ASCII-only on purpose.
set -euo pipefail
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 1
PY=/home/chano/miniconda3/envs/traffic_rl/bin/python
CFG=configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml
BASE=outputs/results/paired_reward_20261214
OUT="$BASE"
case "${1:-initial}" in
  initial) ;;
  extend) OUT="${BASE}_s124" ;;
  extend2) OUT="${BASE}_s124_v2" ;;  # optimised-code rerun after 2026-12-14 perf work
  recover) OUT=outputs/results/paired_reward_20261215_recovery ;;
  *) exit 2 ;;
esac
LOG="outputs/logs/${OUT##*/}.log"
mkdir -p outputs/logs
test ! -e "$LOG"
mkdir "$OUT"
trap 'echo "failed rc=$? at line $LINENO" > "$OUT/PAIRED_FAILED.txt"' ERR
echo "[$(date -Is)] START paired reward collection" >> "$LOG"

BCK=outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/bc_warmstart.pt
S3K=outputs/checkpoints/formation_10kt_1plus108/w20_5seed_20261204/s3/mappo_fleet_ep15_dec_ad2_cp_seed3.pt

run_arm() {
  local name="$1" ckpt="$2" seed="$3" rc=0
  local dir="$OUT/${name}_e${seed}"
  echo "[$(date -Is)] ARM $name e$seed start" >> "$LOG"
  "$PY" scripts/probes/paired_reward_collector.py \
    --checkpoint "$ckpt" --experiment "$CFG" --eval-seed "$seed" \
    --max-steps 45000 --out-dir "$dir" >> "$LOG" 2>&1 || rc=$?
  echo "[$(date -Is)] ARM $name e$seed collector_rc=$rc" >> "$LOG"
  if [ "$rc" -eq 0 ]; then
    "$PY" scripts/probes/validate_paired_collection.py "$dir" >> "$LOG" 2>&1 || rc=$?
    echo "[$(date -Is)] ARM $name e$seed validate_rc=$rc" >> "$LOG"
  fi
  if [ "$rc" -ne 0 ]; then
    if [ -d "$dir" ] && [ ! -f "$dir/result.json" ] && [ ! -e "$dir/ABORTED_BY_INTERRUPTION.txt" ]; then
      echo "collector exit=$rc" > "$dir/ABORTED_BY_INTERRUPTION.txt"
    fi
    return "$rc"
  fi
  echo "[$(date -Is)] ARM $name e$seed end" >> "$LOG"
}

if [ "$OUT" = "$BASE" ]; then
  for s in 0 1 2 3 4; do
    run_arm bc "$BCK" "$s"
    run_arm s3 "$S3K" "$s"
  done
else
  trains=(1 2 4)
  bc_opts=(--bc-root "$BASE")
  if [ "${1:-}" = recover ]; then
    # All reused arms must match the current source before spending time on BC e1-e4.
    s1="${BASE}_s124_v2"
    bc_opts=(--bc-root "$OUT" --perf-bc-e0)
    "$PY" scripts/probes/compare_paired_reward.py --root "$s1" "${bc_opts[@]}" \
      --training-seed 1 --seeds 0 --output "$OUT/preflight_s1_e0.json" >> "$LOG" 2>&1
    for s in 1 2 3 4; do
      run_arm bc "$BCK" "$s"
      "$PY" scripts/probes/compare_trajectory_bitwise.py "$BASE/bc_e$s" "$OUT/bc_e$s" \
        --out "$OUT/bc_e$s/bitwise_compare.json" >> "$LOG" 2>&1
    done
    "$PY" scripts/probes/compare_paired_reward.py --root "$s1" "${bc_opts[@]}" \
      --training-seed 1 --output "$OUT/summary_s1.json" >> "$LOG" 2>&1
    trains=(2 4)
  fi
  for train in "${trains[@]}"; do
    for s in 0 1 2 3 4; do
      old="outputs/results/decompose/eval_decompose_decompose_m1_ms31500_rand_w20_5x5_rl_s${train}_e${s}.json"
      ckpt=$("$PY" - "$old" "$CFG" "$s" "$train" <<'PY'
import json
import sys
from pathlib import Path

path, cfg, seed, train = sys.argv[1:]
args = json.loads(Path(path).read_text(encoding="utf8"))["args"]
checkpoint = Path(args["checkpoint"])
if (args["experiment"] != cfg or args["eval_seed"] != int(seed)
        or not args["random_init_speed"] or not checkpoint.is_file()
        or checkpoint.name != f"mappo_fleet_ep15_dec_ad2_cp_seed{train}.pt"):
    raise ValueError(f"archive protocol mismatch: {path}")
print(checkpoint)
PY
      )
      run_arm "s$train" "$ckpt" "$s"
    done
    "$PY" scripts/probes/compare_paired_reward.py --root "$OUT" "${bc_opts[@]}" \
      --training-seed "$train" --output "$OUT/summary_s${train}.json" >> "$LOG" 2>&1
  done
fi

echo "[$(date -Is)] DONE" >> "$LOG"
echo "done" > "$OUT/PAIRED_DONE.txt"
