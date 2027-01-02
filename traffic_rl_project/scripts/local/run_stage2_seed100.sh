#!/usr/bin/env bash
# Overnight local seed-100 2x2 pilot (4 cells x 20 ep, fixed-60 ep10/ep20).
# 0 cloud cost; same local machine for all four cells; per-cell break does not
# stop the remaining cells (each cell is an independent pilot run).
set -uo pipefail

source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90

TAG=${TAG_OVERRIDE:-stage2_2x2h_20261209_seed100}
SEED=100
EPISODES=20
CELLS=(${CELLS_OVERRIDE:-residual_bc residual_scratch direct_bc direct_scratch})
BASE=outputs
LOGDIR="$BASE/logs/local"
SUMMARY="$LOGDIR/${TAG}_summary.md"
mkdir -p "$LOGDIR"

if [ -f "$LOGDIR/${TAG}.done" ]; then
  echo "[skip] done marker exists: $LOGDIR/${TAG}.done"
  exit 0
fi
if ! mkdir "$LOGDIR/${TAG}.lock" 2>/dev/null; then
  echo "[skip] lock exists: $LOGDIR/${TAG}.lock"
  exit 0
fi
trap 'rmdir "$LOGDIR/${TAG}.lock" 2>/dev/null || true' EXIT

{
  echo "# $TAG — overnight local 2x2 pilot (seed 100, 20 ep/cell, 0 CNY)"
  echo ""
  echo "- start: $(date -Is)"
  echo "- machine: local WSL, GPU=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1)"
  echo "- cells: ${CELLS[*]}"
  echo ""
  echo "| cell | train_rc | ep10 gap/peak/band/rear | ep20 gap/peak/band/rear |"
  echo "|---|---:|---|---|"
} > "$SUMMARY"

for CELL in "${CELLS[@]}"; do
  RUN_ID="${TAG}_${CELL}"
  CONFIG="configs/experiments/formation_ed_ab_3train_1plus108_stage2_${CELL}.yaml"
  CKPT="$BASE/checkpoints/formation_10kt_1plus108/$RUN_ID"
  RES="$BASE/results/formation_10kt_1plus108/$RUN_ID"
  FIG="$BASE/figures/formation_10kt_1plus108/$RUN_ID"
  LOG="$LOGDIR/$RUN_ID.log"
  mkdir -p "$CKPT" "$RES" "$FIG"

  echo "[cell_start] $CELL $(date -Is)"
  python run_training.py \
    --experiment "$CONFIG" --seed "$SEED" --episodes "$EPISODES" \
    --override device=cuda --override n_env_parallel=true \
    --checkpoint_dir "$CKPT" --results_dir "$RES" \
    --override "dirs.figures_dir=$FIG" > "$LOG" 2>&1
  RC=$?
  echo "$RC" > "$RES/exit_code.txt"
  echo "[cell_done] $CELL rc=$RC $(date -Is)"

  for EP in 10 20; do
    PT=$(ls "$CKPT"/mappo_fleet_ep${EP}_dec_ad2_cp_seed*.pt 2>/dev/null | head -1)
    [ -n "$PT" ] || continue
    OUT="$BASE/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_${RUN_ID}_ep${EP}.json"
    [ -f "$OUT" ] && continue
    echo "[eval_start] $CELL ep$EP $(date -Is)"
    python -m src.evaluation.evaluate_decompose --mode decompose_m1 \
      --checkpoint "$PT" --experiment "$CONFIG" \
      --grade shuozhou_ningwuxi_beidaniu_49km \
      --max_steps 31500 --n_seed 1 --eval_seed 0 \
      --decision_interval 10 --init_speed_kmh 60 \
      --out_suffix "_stage2_${RUN_ID}_ep${EP}" \
      >> "$LOGDIR/${RUN_ID}_ep${EP}.log" 2>&1
    echo "$?" > "$LOGDIR/${RUN_ID}_ep${EP}.exit_code"
    echo "[eval_done] $CELL ep$EP rc=$(cat "$LOGDIR/${RUN_ID}_ep${EP}.exit_code") $(date -Is)"
  done
done

CELLS_CSV=$(IFS=,; echo "${CELLS[*]}")
python - "$TAG" "$SUMMARY" "$CELLS_CSV" <<'PY'
import json, sys
from pathlib import Path
tag, summary = sys.argv[1], sys.argv[2]
cells = [c for c in sys.argv[3].split(",") if c]
lines = []
for cell in cells:
    run_id = f"{tag}_{cell}"
    rc_path = Path(f"outputs/results/formation_10kt_1plus108/{run_id}/exit_code.txt")
    rc = rc_path.read_text(encoding="utf-8").strip() if rc_path.exists() else "—"
    vals = []
    for ep in (10, 20):
        p = Path(f"outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_{run_id}_ep{ep}.json")
        if not p.exists():
            vals.append("—")
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        r = d["results"]["decompose_M1_rl"]
        vals.append(f"{r.get('gap_err_mean_abs_m', float('nan')):.3f} / "
                    f"{r.get('peak_coupler_kN', float('nan')):.1f} / "
                    f"{r.get('band_rate', float('nan')):.3f} / "
                    f"rear {int(r.get('rear_end_steps', 0))}")
    lines.append(f"| {cell} | {rc} | {vals[0]} | {vals[1]} |")
with open(summary, "a", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
    f.write(f"\n- all_done: {__import__('datetime').datetime.now().isoformat(timespec='seconds')}\n")
PY

echo "[all_done] $(date -Is)"
touch "$LOGDIR/${TAG}.done"
