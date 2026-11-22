#!/usr/bin/env bash
# 第 13 投干预侧（ed_ab 方案）上传 + 拉起训练（WSL 本地执行）。
# 与 launch_window_b.sh 同构，只换 run_tag/config/closer 前缀。
set -uo pipefail

IP="47.120.11.1"
RUN_ID="w7edab_20261122"
CONFIG="configs/experiments/formation_ed_ab_3train_1plus108_w7edab.yaml"
EPISODES=6
ROOT=/mnt/d/Code/MultiAgent/traffic_rl_project
KEY="$HOME/.ssh/cloud_traffic"
SSH="ssh -i $KEY -o StrictHostKeyChecking=no -o ConnectTimeout=20 root@$IP"

cd "$ROOT" || exit 1
echo "[w13A] ip=$IP run_id=$RUN_ID episodes=$EPISODES config=$CONFIG"

echo "[w13A] 1/4 rsync 上传代码（排除 outputs/.git）+ 配置 + 预检标记 + payload"
rsync -az --exclude '.git/' --exclude 'outputs/' \
  -e "ssh -i $KEY -o StrictHostKeyChecking=no -o ConnectTimeout=20" \
  ./ "root@$IP:/root/traffic_rl_project/" || exit 2
# 配置与 payload 单独补传（在 rsync 源树内，应已覆盖；这里显式确认）
rsync -az -e "ssh -i $KEY -o StrictHostKeyChecking=no -o ConnectTimeout=20" \
  "$CONFIG" "root@$IP:/root/traffic_rl_project/configs/experiments/" || exit 2

echo "[w13A] 2/4 核对远端预检标记与代码锚"
$SSH "cd /root/traffic_rl_project && \
  echo \"  preflight_ok=\$( [ -f .preflight_ok ] && echo yes || echo NO )\" && \
  echo \"  git_commit=\$(cat .git_commit 2>/dev/null || echo MISSING)\" && \
  echo \"  payload_ref=\$(ls .upload_payload/ref/ 2>/dev/null | tr '\n' ' ')\" && \
  grep -n 'decompose:\|results_dir\|checkpoint_dir' $CONFIG | sed 's/^/  /'"

echo "[w13A] 3/4 拉起训练（bootstrap：train + watchdog + 逐2集快评看护）"
$SSH "cd /root/traffic_rl_project && mkdir -p outputs/logs/cloud && \
  RUN_ID=$RUN_ID CONFIG=$CONFIG EPISODES=$EPISODES SEED=0 \
  COVER_QUICK_EVAL=1 COVER_EVAL_EVERY=2 COVER_EVAL_STEPS=31500 \
  COVER_EVAL_CFG=$CONFIG \
  GAP_MAX_ABS_M=1300 GAP_RISE_TOL=0.30 \
  nohup bash scripts/cloud/instance_bootstrap.sh > outputs/logs/cloud/boot_${RUN_ID}.log 2>&1 & \
  sleep 25; \
  echo '  === BOOT LOG ==='; cat outputs/logs/cloud/boot_${RUN_ID}.log; \
  echo '  === PROCS ==='; pgrep -af 'run_training.py|cover_quick_eval_watch|instance_watchdog' | cut -c1-120"

echo "[w13A] 4/4 提示：收账由 w7edabA closer 双活自动完成；实例侧 watchdog + 绝对 deadline guard 兜底。"
