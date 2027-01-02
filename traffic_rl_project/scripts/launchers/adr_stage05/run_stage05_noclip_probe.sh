#!/usr/bin/env bash
# 阶段 0.5 修复探针：1 seed × 20 episodes，残差负 ED 允许（ed_lower_clip=-1）
# + 协同注入不覆盖负 ED。0 元本地；等 s0 反事实结束后串行启动。
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
LOGDIR=outputs/logs/stage05_audit
ROOT=outputs/checkpoints/formation_10kt_1plus108/stage05_noclip_probe_20261206b
mkdir -p "$LOGDIR" "$ROOT"

if [ -f "$LOGDIR/probe.done" ]; then
  exit 0
fi
LOCK="$LOGDIR/probe.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT

# 串行等待 s1 反事实（最多 6 h；失败则退出，不抢跑）
for _ in $(seq 1 360); do
  if [ -f "$LOGDIR/cf_s1.done" ]; then
    break
  fi
  sleep 60
done
if [ ! -f "$LOGDIR/cf_s1.done" ]; then
  echo "cf_s1.done 未出现，探针不启动" >&2
  exit 93
fi

python run_training.py \
  --experiment configs/experiments/_probe_stage05_noclip.yaml \
  --seed 0 --episodes 20 \
  --checkpoint_dir "$ROOT" \
  --results_dir "$ROOT/results" \
  --override "dirs.figures_dir=$ROOT/figures" \
  > "$LOGDIR/probe_train.log" 2>&1
echo $? > "$LOGDIR/probe_train.exit_code"

if [ "$(cat "$LOGDIR/probe_train.exit_code")" -eq 0 ]; then
  python src/evaluation/evaluate_decompose.py \
    --mode decompose_m1 \
    --checkpoint "$ROOT/mappo_fleet_ep15_dec_ad2_cp_seed0.pt" \
    --experiment configs/experiments/_probe_stage05_noclip.yaml \
    --grade shuozhou_ningwuxi_beidaniu_49km \
    --max_steps 31500 --n_seed 1 --eval_seed 0 \
    --decision_interval 10 --init_speed_kmh 60 \
    --ed-lower-clip -1.0 --record-ed-audit \
    --out_suffix "_stage05_noclip_probe_s0" \
    > "$LOGDIR/probe_eval.log" 2>&1
  echo $? > "$LOGDIR/probe_eval.exit_code"

  # 修复后 BC 基线：同一 no-clip 环境，BC 只评估、不训练（v7.2 要求）。
  python src/evaluation/evaluate_decompose.py \
    --mode decompose_m1 \
    --checkpoint outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/bc_warmstart.pt \
    --experiment configs/experiments/_probe_stage05_noclip.yaml \
    --grade shuozhou_ningwuxi_beidaniu_49km \
    --max_steps 31500 --n_seed 1 --eval_seed 0 \
    --decision_interval 10 --init_speed_kmh 60 \
    --ed-lower-clip -1.0 --record-ed-audit \
    --out_suffix "_stage05_noclip_bc" \
    > "$LOGDIR/probe_bc.log" 2>&1
  echo $? > "$LOGDIR/probe_bc.exit_code"
fi

touch "$LOGDIR/probe.done"
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_Stage05_Probe /F >/dev/null 2>&1 || true
fi
