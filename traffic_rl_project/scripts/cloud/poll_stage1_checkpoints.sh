#!/usr/bin/env bash
# 阶段 1 本地看护：从云实例拉取 ep20/40/.../120 checkpoint，逐个跑 fixed-60 本地评估。
# 本地评估与 BC 23.84 同机；云端 quick eval 只作安全护栏，不作主端点。
# 用法：bash poll_stage1_checkpoints.sh <IP> [RUN_TAG] [CLOUD_ROOT]
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90

IP="${1:?usage: poll_stage1_checkpoints.sh <IP> [RUN_TAG]}"
RUN_TAG="${2:-stage1_s0_120ep_20261206}"
CLOUD_ROOT="${3:-/root/traffic_rl_project}"
KEY="$HOME/.ssh/cloud_traffic"
LOCAL_CKPT="outputs/checkpoints/formation_10kt_1plus108/${RUN_TAG}_cloud"
LOGDIR="outputs/logs/stage1_local_eval"
mkdir -p "$LOCAL_CKPT" "$LOGDIR"

if [ -f "$LOGDIR/local_eval.done" ]; then
  exit 0
fi
if ! mkdir "$LOGDIR/poll.lock" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOGDIR/poll.lock" 2>/dev/null || true' EXIT

RSYNC=(rsync -avz --partial --ignore-missing-args
  -e "ssh -i $KEY -o StrictHostKeyChecking=no -o ConnectTimeout=15")
REMOTE="root@${IP}:${CLOUD_ROOT}/outputs/checkpoints/formation_10kt_1plus108/${RUN_TAG}/"

eval_one () {
  local ep="$1"
  local ckpt="$LOCAL_CKPT/mappo_fleet_ep${ep}_dec_ad2_cp_seed0.pt"
  [ -f "$ckpt" ] || return 0
  local out="outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage1_${RUN_TAG}_ep${ep}.json"
  [ -f "$out" ] && return 0
  echo "$(date -Is) eval ep${ep} start" | tee -a "$LOGDIR/poll.log"
  python -m src.evaluation.evaluate_decompose \
    --mode decompose_m1 --checkpoint "$ckpt" \
    --experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml \
    --grade shuozhou_ningwuxi_beidaniu_49km \
    --max_steps 31500 --n_seed 1 --eval_seed 0 \
    --decision_interval 10 --init_speed_kmh 60 \
    --out_suffix "_stage1_${RUN_TAG}_ep${ep}" \
    >> "$LOGDIR/ep${ep}.log" 2>&1
  echo $? > "$LOGDIR/ep${ep}.exit_code"
  echo "$(date -Is) eval ep${ep} rc=$(cat "$LOGDIR/ep${ep}.exit_code")" | tee -a "$LOGDIR/poll.log"
}

# 最多等 40 h（云训练 ≤40 h；本脚本由独立 schtasks 长跑，循环等新 ckpt）
for _ in $(seq 1 480); do
  "${RSYNC[@]}" "$REMOTE" "$LOCAL_CKPT/" >> "$LOGDIR/rsync.log" 2>&1 || true
  for ep in 20 40 60 80 100 120; do
    eval_one "$ep"
  done
  # 120 的评估完成即收口
  if [ -f "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage1_${RUN_TAG}_ep120.json" ]; then
    touch "$LOGDIR/local_eval.done"
    break
  fi
  sleep 300
done
touch "$LOGDIR/local_eval.done"
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_Stage1_LocalEval /F >/dev/null 2>&1 || true
fi
