#!/usr/bin/env bash
# 第 14 投 ADR-095（奖励组合 加性→乘性 + coupler_over_w ×10）pilot 侧上传 + 拉起训练。
# 与 launch_w13_a.sh 同构；run_tag/config/closer 前缀换 w8mul_20261127。
# 前置（本地已完成，缺一不可）：
#   1) preflight_payload.sh --config <w8mul> --episodes 4 --seed 0 --ckpt-dir ... 全 PASS（.preflight_ok 在位）
#   2) closer 双活 + billing_guard 注册且属性读回 all_pass=true（红线 6：与开机同序列）
#   3) 运行时自证 E1/E2 逐位比对 PASS（ADR-095 留痕）
set -uo pipefail

IP="47.115.208.90"
RUN_ID="w8mul_20261127"
CONFIG="configs/experiments/formation_ed_ab_3train_1plus108_w8mul.yaml"
EPISODES=4
ROOT=/mnt/d/Code/MultiAgent/traffic_rl_project
KEY="$HOME/.ssh/cloud_traffic"
SSH="ssh -i $KEY -o StrictHostKeyChecking=no -o ConnectTimeout=20 root@$IP"

cd "$ROOT" || exit 1
echo "[w8mul] ip=$IP run_id=$RUN_ID episodes=$EPISODES config=$CONFIG"

echo "[w8mul] 1/4 rsync 上传代码（排除 outputs/.git）+ 配置"
rsync -az --exclude '.git/' --exclude 'outputs/' \
  -e "ssh -i $KEY -o StrictHostKeyChecking=no -o ConnectTimeout=20" \
  ./ "root@$IP:/root/traffic_rl_project/" || exit 2
rsync -az -e "ssh -i $KEY -o StrictHostKeyChecking=no -o ConnectTimeout=20" \
  "$CONFIG" "root@$IP:/root/traffic_rl_project/configs/experiments/" || exit 2

echo "[w8mul] 2/4 核对远端预检标记与代码锚"
$SSH "cd /root/traffic_rl_project && \
  echo \"  preflight_ok=\$( [ -f .preflight_ok ] && echo yes || echo NO )\" && \
  echo \"  git_commit=\$(cat .git_commit 2>/dev/null || echo MISSING)\" && \
  echo \"  payload_ref=\$(ls .upload_payload/ref/ 2>/dev/null | tr '\n' ' ')\" && \
  grep -n 'reward_combine\|coupler_over_w\|checkpoint_dir' $CONFIG | sed 's/^/  /'"

echo "[w8mul] 3/4 拉起训练（bootstrap：train + watchdog + 逐2集快评看护）"
$SSH "cd /root/traffic_rl_project && mkdir -p outputs/logs/cloud && \
  RUN_ID=$RUN_ID CONFIG=$CONFIG EPISODES=$EPISODES SEED=0 \
  COVER_QUICK_EVAL=1 COVER_EVAL_EVERY=2 COVER_EVAL_STEPS=31500 \
  COVER_EVAL_CFG=$CONFIG \
  GAP_MAX_ABS_M=1300 GAP_RISE_TOL=0.30 \
  nohup bash scripts/cloud/instance_bootstrap.sh > outputs/logs/cloud/boot_${RUN_ID}.log 2>&1 & \
  sleep 25; \
  echo '  === BOOT LOG ==='; cat outputs/logs/cloud/boot_${RUN_ID}.log; \
  echo '  === PROCS ==='; pgrep -af 'run_training.py|cover_quick_eval_watch|instance_watchdog' | cut -c1-120"

echo "[w8mul] 4/4 提示：收账由 w8mul closer 双活自动完成；实例侧 watchdog + 绝对 deadline guard 兜底。"
