#!/usr/bin/env bash
# 阶段 0.5 映射审计：clip-on 测量（R3 5 seeds / BC / M0），fixed-60、整程 31 500 步。
# 反事实（clip-off 闭环 + 开环重放）在分析选出最坏 seed 后另跑，不混在本脚本。
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
LOGDIR=outputs/logs/stage05_audit
mkdir -p "$LOGDIR"

# 重入保护 + 原子锁（2026-12-05 once 任务二次触发事故后的固定做法）
if [ -f "$LOGDIR/clip.done" ]; then
  exit 0
fi
if ! mkdir "$LOGDIR/clip.lock" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOGDIR/clip.lock" 2>/dev/null || true' EXIT

COMMON=(
  --experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml
  --grade shuozhou_ningwuxi_beidaniu_49km
  --max_steps 31500 --n_seed 1 --eval_seed 0
  --decision_interval 10 --init_speed_kmh 60
  --record-ed-audit
)

run_rl () {
  local tag="$1" ckpt="$2"
  python src/evaluation/evaluate_decompose.py \
    --mode decompose_m1 --checkpoint "$ckpt" "${COMMON[@]}" \
    --out_suffix "_stage05_clip_${tag}" \
    > "$LOGDIR/clip_${tag}.log" 2>&1
  echo $? > "$LOGDIR/clip_${tag}.exit_code"
}

run_bc () {
  python src/evaluation/evaluate_decompose.py \
    --mode decompose_m1 \
    --checkpoint outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/bc_warmstart.pt \
    "${COMMON[@]}" --out_suffix "_stage05_clip_bc" \
    > "$LOGDIR/clip_bc.log" 2>&1
  echo $? > "$LOGDIR/clip_bc.exit_code"
}

run_m0 () {
  python src/evaluation/evaluate_decompose.py \
    --mode decompose_m0 "${COMMON[@]}" --out_suffix "_stage05_clip_m0" \
    > "$LOGDIR/clip_m0.log" 2>&1
  echo $? > "$LOGDIR/clip_m0.exit_code"
}

CKPT_BASE=outputs/checkpoints/formation_10kt_1plus108
run_rl s0 "$CKPT_BASE/w7edab20_20261128/mappo_fleet_ep15_dec_ad2_cp_seed0.pt"
run_rl s1 "$CKPT_BASE/w20_s1b_20261130/mappo_fleet_ep15_dec_ad2_cp_seed1.pt"
run_rl s2 "$CKPT_BASE/w20_s2b_20261130/mappo_fleet_ep15_dec_ad2_cp_seed2.pt"
run_rl s3 "$CKPT_BASE/w20_5seed_20261204/s3/mappo_fleet_ep15_dec_ad2_cp_seed3.pt"
run_rl s4 "$CKPT_BASE/w20_5seed_20261204/s4/mappo_fleet_ep15_dec_ad2_cp_seed4.pt"
run_bc
run_m0

touch "$LOGDIR/clip.done"
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_Stage05_Clip /F >/dev/null 2>&1 || true
fi
