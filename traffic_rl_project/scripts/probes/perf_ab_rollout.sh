#!/usr/bin/env bash
# Same-window A/B: optimised vs legacy physics on the official rollout path
# (held actions, decision interval 10). Alternates new/legacy twice.
set -euo pipefail
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 1
PY=/home/chano/miniconda3/envs/traffic_rl/bin/python
ROOT=outputs/results/perf_sim_20261214
STEPS=${1:-2000}
LOG=$ROOT/ab_rollout.log
mkdir -p "$ROOT"
echo "[$(date -Is)] START steps=$STEPS" >> "$LOG"
for tag in new1 legacy1 new2 legacy2; do
  out="$ROOT/ab_$tag"
  test ! -e "$out"
  case "$tag" in
    legacy*) LEGACY=1 ;;
    *) LEGACY=0 ;;
  esac
  echo "[$(date -Is)] $tag start LEGACY=$LEGACY" >> "$LOG"
  if [ "$LEGACY" = "1" ]; then
    TRAIN_RL_LEGACY_PERF=1 "$PY" scripts/probes/profile_sim_pipeline.py \
      --rollout-mode --real-recorder --record-ed-audit --steps "$STEPS" \
      --warmup 10 --profile-steps 0 --out-dir "$out" > "$out.stdout" 2>&1
  else
    "$PY" scripts/probes/profile_sim_pipeline.py \
      --rollout-mode --real-recorder --record-ed-audit --steps "$STEPS" \
      --warmup 10 --profile-steps 0 --out-dir "$out" > "$out.stdout" 2>&1
  fi
  echo "[$(date -Is)] $tag end" >> "$LOG"
done
echo "[$(date -Is)] DONE" >> "$LOG"
