#!/usr/bin/env bash
set -u
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
PY=/home/chano/miniconda3/envs/traffic_rl/bin/python
OUT=outputs/logs/review/oldpath_fullroute_repro_20261220
mkdir -p "$OUT/logs"
{
  echo "[$(date -Is)] resume launcher start"
  "$PY" scripts/probes/oldpath_fullroute_repro.py run --out-root "$OUT" --resume
  rc=$?
  echo "[$(date -Is)] resume orchestrator rc=$rc"
  echo "$rc" > "$OUT/logs/run_exit_code.txt"
  exit "$rc"
} >> "$OUT/logs/launcher_resume.log" 2>&1
