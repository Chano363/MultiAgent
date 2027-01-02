#!/usr/bin/env bash
# 阶段 2 2x2 本地看护：拉取每个 cell 的 ep10/20 checkpoint，逐个跑 fixed-60 本地评估。
# 本地评估与 BC 23.84 同机；云端 quick-eval 只作安全护栏。
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90

IP=47.115.212.163
WINDOW=stage2_2x2g_20261208
CELLS=(direct_bc)
KEY="$HOME/.ssh/cloud_traffic"
LOGDIR=outputs/logs/stage2_local_eval
mkdir -p "$LOGDIR"

if [ -f "$LOGDIR/local_eval.done" ]; then
  exit 0
fi
if ! mkdir "$LOGDIR/poll.lock" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOGDIR/poll.lock" 2>/dev/null || true' EXIT

RSYNC=(rsync -avz --partial --ignore-missing-args
  -e "ssh -i $KEY -o StrictHostKeyChecking=no -o ConnectTimeout=15")

eval_one() {
  local cell="$1" ep="$2"
  local run_tag="${WINDOW}_${cell}"
  local local_ckpt="outputs/checkpoints/formation_10kt_1plus108/${run_tag}_cloud"
  local ckpt="$local_ckpt/mappo_fleet_ep${ep}_dec_ad2_cp_seed0.pt"
  [ -f "$ckpt" ] || return 0
  local out="outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_${run_tag}_ep${ep}.json"
  [ -f "$out" ] && return 0
  echo "$(date -Is) eval ${cell} ep${ep} start" | tee -a "$LOGDIR/poll.log"
  python -m src.evaluation.evaluate_decompose \
    --mode decompose_m1 --checkpoint "$ckpt" \
    --experiment "configs/experiments/formation_ed_ab_3train_1plus108_stage2_${cell}.yaml" \
    --grade shuozhou_ningwuxi_beidaniu_49km \
    --max_steps 31500 --n_seed 1 --eval_seed 0 \
    --decision_interval 10 --init_speed_kmh 60 \
    --out_suffix "_stage2_${run_tag}_ep${ep}" \
    >> "$LOGDIR/${cell}_ep${ep}.log" 2>&1
  echo $? > "$LOGDIR/${cell}_ep${ep}.exit_code"
  echo "$(date -Is) eval ${cell} ep${ep} rc=$(cat "$LOGDIR/${cell}_ep${ep}.exit_code")" | tee -a "$LOGDIR/poll.log"
}

for _ in $(seq 1 480); do
  for cell in "${CELLS[@]}"; do
    run_tag="${WINDOW}_${cell}"
    local_ckpt="outputs/checkpoints/formation_10kt_1plus108/${run_tag}_cloud"
    mkdir -p "$local_ckpt"
    "${RSYNC[@]}" "root@${IP}:/root/traffic_rl_project/outputs/checkpoints/formation_10kt_1plus108/${run_tag}/" \
      "$local_ckpt/" >> "$LOGDIR/rsync.log" 2>&1 || true
    for ep in 10 20; do
      eval_one "$cell" "$ep"
    done
  done

  done_count=0
  for cell in "${CELLS[@]}"; do
    run_tag="${WINDOW}_${cell}"
    for ep in 10 20; do
      out="outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_${run_tag}_ep${ep}.json"
      [ -f "$out" ] && done_count=$((done_count + 1))
    done
  done
  if [ "$done_count" -eq 2 ]; then
    touch "$LOGDIR/local_eval.done"
    break
  fi
  sleep 300
done
touch "$LOGDIR/local_eval.done"
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_Stage2_LocalEval /F >/dev/null 2>&1 || true
fi
