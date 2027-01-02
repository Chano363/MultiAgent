#!/usr/bin/env bash
# 阶段 1 云窗口启动器：设置 run 参数后调用 instance_bootstrap.sh。
# 只由本窗口使用；closer 的 start_marker = stage1_120_START。
set -u
cd /root/traffic_rl_project || exit 90
export RUN_ID=stage1_s0_120ep_20261206
export EPISODES=120
export SEED=0
export CONFIG=configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml
export COVER_QUICK_EVAL=1
export COVER_EVAL_EVERY=20
export COVER_EVAL_STEPS=31500
export COVER_EVAL_CFG="$CONFIG"
export GAP_MAX_ABS_M=1000
export GAP_RISE_TOL=0.3
mkdir -p outputs/logs/cloud
echo "stage1_120_START $(date -Is)" >> "outputs/logs/cloud/lifecycle_${RUN_ID}.txt"
exec bash scripts/cloud/instance_bootstrap.sh
