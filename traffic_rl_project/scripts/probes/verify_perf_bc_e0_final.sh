#!/usr/bin/env bash
# Wrapper: final-code full-route bitwise verification (fresh OUT/LOG).
set -euo pipefail
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 1
export OUT=outputs/results/perf_verify_20261214/bc_e0_final
export LOG=outputs/logs/perf_verify_bc_e0_final.log
exec bash scripts/probes/verify_perf_bc_e0.sh
