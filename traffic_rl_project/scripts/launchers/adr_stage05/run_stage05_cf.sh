#!/usr/bin/env bash
# 阶段 0.5 反事实：靶 seed 由 outputs/logs/stage05_audit/cf_target.txt 给出（第一行 tag，第二行 ckpt）。
# 三次运行：闭环 clip-off；开环重放 clip-on（sanity）；开环重放 clip-off。
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
LOGDIR=outputs/logs/stage05_audit
mkdir -p "$LOGDIR"
TARGET="$LOGDIR/cf_target.txt"
if [ ! -f "$TARGET" ]; then
  echo "missing $TARGET" >&2
  exit 91
fi
TAG="$(sed -n '1p' "$TARGET" | tr -d '[:space:]')"
CKPT="$(sed -n '2p' "$TARGET" | tr -d '[:space:]')"
if [ -z "$TAG" ] || [ -z "$CKPT" ]; then
  echo "bad target file" >&2
  exit 92
fi
DONE="$LOGDIR/cf_${TAG}.done"
if [ -f "$DONE" ]; then
  exit 0
fi
LOCK="$LOGDIR/cf.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT

COMMON=(
  --experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml
  --grade shuozhou_ningwuxi_beidaniu_49km
  --max_steps 31500 --n_seed 1 --eval_seed 0
  --decision_interval 10 --init_speed_kmh 60
  --record-ed-audit
)
CLIP_NPZ="outputs/results/decompose/ed_audit_decompose_M1_rl_ms31500_stage05_clip_${TAG}_r0.npz"

python src/evaluation/evaluate_decompose.py \
  --mode decompose_m1 --checkpoint "$CKPT" "${COMMON[@]}" \
  --ed-lower-clip -1.0 --out_suffix "_stage05_noclip_${TAG}" \
  > "$LOGDIR/noclip_${TAG}.log" 2>&1
echo $? > "$LOGDIR/noclip_${TAG}.exit_code"

python src/evaluation/evaluate_decompose.py \
  --mode decompose_m1 --checkpoint "$CKPT" "${COMMON[@]}" \
  --replay-actions "$CLIP_NPZ" --ed-lower-clip 0.0 \
  --out_suffix "_stage05_openon_${TAG}" \
  > "$LOGDIR/openon_${TAG}.log" 2>&1
echo $? > "$LOGDIR/openon_${TAG}.exit_code"

python src/evaluation/evaluate_decompose.py \
  --mode decompose_m1 --checkpoint "$CKPT" "${COMMON[@]}" \
  --replay-actions "$CLIP_NPZ" --ed-lower-clip -1.0 \
  --out_suffix "_stage05_openoff_${TAG}" \
  > "$LOGDIR/openoff_${TAG}.log" 2>&1
echo $? > "$LOGDIR/openoff_${TAG}.exit_code"

touch "$DONE"
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_Stage05_CF /F >/dev/null 2>&1 || true
fi
