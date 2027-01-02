#!/usr/bin/env bash
# 本地启动阶段 1 云训练（rsync 启动器 + tmux 启动 bootstrap）。只跑一次。
set -euo pipefail
KEY="$HOME/.ssh/cloud_traffic"
IP="47.115.212.163"
LOCAL="/mnt/d/Code/MultiAgent/traffic_rl_project"
rsync -avz -e "ssh -i $KEY -o StrictHostKeyChecking=no" \
  "$LOCAL/scripts/cloud/stage1_start.sh" \
  "root@${IP}:/root/traffic_rl_project/scripts/cloud/"
ssh -i "$KEY" -o StrictHostKeyChecking=no "root@${IP}" \
  "cd /root/traffic_rl_project && tmux new-session -d -s stage1 'bash scripts/cloud/stage1_start.sh' && sleep 6 && tmux ls && tail -20 outputs/logs/cloud/lifecycle_stage1_s0_120ep_20261206.txt"
