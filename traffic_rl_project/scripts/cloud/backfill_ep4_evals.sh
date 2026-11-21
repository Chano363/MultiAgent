#!/usr/bin/env bash
# 第 12 投 ep4 补跑（两个 ckpt 都在云端磁盘上，串行；红线 2：同机多任务串行）。
#
# 为什么需要补跑：第 12 投两窗口的 ep4 整程快评都被"训练一结束就停机"杀掉了
#   （干预侧：诊断 19.73 本地 closer 判据；对照侧：诊断 19.75 实例侧 watchdog GRACE 超时）
#   => 两窗口都只有 ep2 读数 => 判决缺第二对配对集。
#   => 云端 ckpt 仍在 => 只需重跑快评（约 20-24 min/次），不必重训（重训要约 36 min）。
#
# 收账配套：补跑是评估级动作（不产生训练产物）=> 仍注册 closer，但 marker 指向本脚本写的
#   EP4_BACKFILL_DONE.txt（而不是训练的 exit_code.txt）。
#   同时本脚本把 ep4 追加进 .quick_eval_done => closer/watchdog 的
#   "应评估集是否都完成"判据能通过（否则它们会一直等 => 永远不停机 => 空转到 deadline）。

set -uo pipefail
cd /root/traffic_rl_project || exit 2
source /root/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl

LOG=outputs/logs/cloud/ep4_backfill.log
mkdir -p outputs/logs/cloud
: > "$LOG"

RES_ROOT=outputs/results/formation_10kt_1plus108
CKPT_ROOT=outputs/checkpoints/formation_10kt_1plus108

run_one() {
  local tag="$1"
  local cfg="$2"
  local ckpt="$3"
  local res="$4"
  # 收账标记目录（closer 的 marker 指向它）⇒ 补跑完成后 closer 命中 → 回传 + 停机
  local bf="$RES_ROOT/w12_ep4_backfill"
  echo "[backfill] === START $tag at $(date -Is) ===" | tee -a "$LOG"
  python -m src.evaluation.evaluate_decompose \
    --experiment "$cfg" --mode decompose_m1 \
    --checkpoint "$ckpt" \
    --max_steps 31500 --n_seed 1 --eval_seed 0 \
    --out_suffix "_${tag}_det_ep4" >> "$LOG" 2>&1
  local rc=$?
  mkdir -p "$res"
  mkdir -p "$bf"
  if [ "$rc" -eq 0 ]; then
    grep -qx 4 "$res/.quick_eval_done" 2>/dev/null || echo 4 >> "$res/.quick_eval_done"
    echo "backfill_ep4_ok $tag at $(date -Is)" > "$bf/EP4_BACKFILL_DONE.txt"
    # closer 的 --marker 指向这个文件 ⇒ 命中后自动回传 + 停机（无需人工）
    echo 0 > "$bf/exit_code.txt"
  else
    echo "backfill_ep4_FAILED $tag rc=$rc at $(date -Is)" > "$bf/EP4_BACKFILL_FAILED.txt"
    echo 1 > "$bf/exit_code.txt"
  fi
  echo "[backfill] === END $tag rc=$rc at $(date -Is) ===" | tee -a "$LOG"
  return $rc
}

# 1) 对照侧先跑（基线侧，先拿到才能配对）
run_one "w6gapscale600_ctrl_20261121" \
  "configs/experiments/formation_ed_ab_3train_1plus108_nincrgatecaprel_gapscale600_ctrl.yaml" \
  "$CKPT_ROOT/w6gapscale600_ctrl_20261121/mappo_fleet_last_ep4_dec_ad1_cp_seed0_seed0.pt" \
  "$RES_ROOT/w6gapscale600_ctrl_20261121"

# 2) 干预侧
run_one "w6gapscale600_20261121" \
  "configs/experiments/formation_ed_ab_3train_1plus108_nincrgatecaprel_gapscale600.yaml" \
  "$CKPT_ROOT/w6gapscale600_20261121/mappo_fleet_last_ep4_dec_ad1_cp_seed0_seed0.pt" \
  "$RES_ROOT/w6gapscale600_20261121"

echo "[backfill] ALL DONE at $(date -Is)" | tee -a "$LOG"
