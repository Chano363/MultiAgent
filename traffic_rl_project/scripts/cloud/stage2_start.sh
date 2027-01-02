#!/usr/bin/env bash
# 阶段 2 2×2 pilot 云窗口启动器（实例侧）。
# 前置：.preflight_ok 在位；closer 双活已注册并 verify all_pass=true（红线 6）。
set -u
cd /root/traffic_rl_project || exit 90
export WINDOW=stage2_2x2g_20261208
export PROBE_SKIP=1
export CELLS_OVERRIDE="direct_bc"
mkdir -p outputs/logs/cloud
echo "stage2_2x2g_START $(date -Is)" >> "outputs/logs/cloud/lifecycle_${WINDOW}.txt"
exec bash scripts/cloud/stage2_bootstrap.sh
