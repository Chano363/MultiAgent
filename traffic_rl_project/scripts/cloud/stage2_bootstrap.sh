#!/usr/bin/env bash
# 阶段 2 2×2 pilot：probe -> residual_bc -> residual_scratch -> direct_bc -> direct_scratch。
# 每个 cell：20 episodes, seed 0, quick-eval every 10, local fixed-60 is the endpoint.
# 收账：本脚本写 $WINDOW/_window/exit_code.txt；root watchdog 等 .pull_done/grace 后自停；
#       本地 closer 双活同时兜底。
set -uo pipefail

ROOT=${ROOT:-/root/traffic_rl_project}
WINDOW=${WINDOW:-stage2_2x2_20261207}
BASE="$ROOT/outputs"
LOG_DIR="$BASE/logs/cloud"
ROOT_RES="$BASE/results/formation_10kt_1plus108/$WINDOW/_window"
ROOT_TAG="$BASE/results/formation_10kt_1plus108/$WINDOW"
LEDGER="$LOG_DIR/lifecycle_$WINDOW.txt"
mkdir -p "$ROOT_RES" "$ROOT_TAG" "$LOG_DIR"

log() { echo "$(date -Is) $*" | tee -a "$LEDGER"; }

if [ ! -f "$ROOT/.preflight_ok" ]; then
  log "NO_PREFLIGHT_MARK: refuse to start"
  echo 90 > "$ROOT_RES/exit_code.txt"
  echo 90 > "$ROOT_TAG/exit_code.txt"
  exit 90
fi

source /root/miniconda3/etc/profile.d/conda.sh || { log "conda init failed"; exit 91; }
conda activate traffic_rl || { log "conda traffic_rl failed"; exit 91; }
cd "$ROOT" || exit 91

echo "$(date -Is) phase=probe" > "$ROOT_RES/heartbeat.txt"
# Root heartbeat: copy the newest cell heartbeat every 60 s (probe phase keeps the initial one).
(
  while true; do
    latest=$(ls -t "$BASE"/results/formation_10kt_1plus108/${WINDOW}_*/heartbeat.txt 2>/dev/null | head -1)
    if [ -n "$latest" ]; then cp "$latest" "$ROOT_RES/heartbeat.txt" 2>/dev/null || true; fi
    sleep 60
  done
) &
HB_PID=$!

# Root watchdog: wrapper PID; RUN_TAG empty => no per-run quick-eval gate here (the wrapper waits).
nohup bash scripts/cloud/instance_watchdog.sh \
  --results-dir "$ROOT_RES" --train-pid $$ --run-tag "" \
  --stale-s 1800 --grace-s 3600 --ledger "$LEDGER" \
  > "$LOG_DIR/watchdog_$WINDOW.log" 2>&1 &
WPID=$!
log "root_watchdog_pid=$WPID heartbeat_pid=$HB_PID"

# ---- G3 probe: three-level direct AB with the rule teacher (full route) ----
PROBE_CFG="configs/experiments/formation_ed_ab_3train_1plus108_stage2_direct_scratch.yaml"
PROBE_OUT="outputs/logs/stage2/probe_direct_ab_three_level.json"
PROBE_SKIP=${PROBE_SKIP:-0}
PROBE_STAGED="$ROOT/.upload_payload/stage2_probe.json"
if [ "$PROBE_SKIP" = "1" ] && [ -f "$PROBE_STAGED" ]; then
  cp "$PROBE_STAGED" "$PROBE_OUT"
  python -c "import json,sys; d=json.load(open(sys.argv[1],encoding='utf-8')); sys.exit(0 if d.get('pass') else 1)" "$PROBE_STAGED"
  PROBE_RC=$?
  log "probe_skip staged pass_check_rc=$PROBE_RC out=$PROBE_OUT"
else
  log "probe_start cfg=$PROBE_CFG"
  python scripts/probes/probe_direct_ab_three_level.py \
    --config "$PROBE_CFG" --out "$PROBE_OUT" >> "$LOG_DIR/probe_$WINDOW.log" 2>&1
  PROBE_RC=$?
  log "probe_done rc=$PROBE_RC out=$PROBE_OUT"
fi
if [ "$PROBE_RC" -ne 0 ]; then
  echo "BREAK_LINE probe_fail rc=$PROBE_RC $(date -Is)" | tee "$ROOT_RES/BREAK_LINE.txt" > "$ROOT_TAG/BREAK_LINE.txt"
  echo 1 > "$ROOT_RES/exit_code.txt"
  echo 1 > "$ROOT_TAG/exit_code.txt"
  log "PROBE_FAIL: stop window"
  exit 1
fi

CELLS=(${CELLS_OVERRIDE:-residual_bc residual_scratch direct_bc direct_scratch})
FAIL=0
for CELL in "${CELLS[@]}"; do
  RUN_ID="${WINDOW}_${CELL}"
  CONFIG="configs/experiments/formation_ed_ab_3train_1plus108_stage2_${CELL}.yaml"
  CKPT="$BASE/checkpoints/formation_10kt_1plus108/$RUN_ID"
  RES="$BASE/results/formation_10kt_1plus108/$RUN_ID"
  FIG="$BASE/figures/formation_10kt_1plus108/$RUN_ID"
  LOG="$LOG_DIR/$RUN_ID.log"
  CELL_LEDGER="$LOG_DIR/lifecycle_$RUN_ID.txt"
  mkdir -p "$CKPT" "$RES" "$FIG"
  log "cell_start cell=$CELL run_id=$RUN_ID config=$CONFIG"
  echo "$(date -Is) phase=cell cell=$CELL" > "$ROOT_RES/heartbeat.txt"

  nohup python run_training.py \
    --experiment "$CONFIG" --seed 0 --episodes 20 \
    --override device=cpu --override n_env_parallel=true \
    --checkpoint_dir "$CKPT" --results_dir "$RES" \
    --override "dirs.figures_dir=$FIG" \
    > "$LOG" 2>&1 &
  PID=$!
  log "train_pid=$PID log=$LOG"

  RUN_ID="$RUN_ID" ROOT="$ROOT" EVERY=10 EVAL_STEPS=31500 EVAL_CFG="$CONFIG" \
    GAP_MAX_ABS_M=1000 GAP_RISE_TOL=0.3 \
    nohup bash scripts/cloud/cover_quick_eval_watch.sh \
    > "$LOG_DIR/quick_eval_$RUN_ID.log" 2>&1 &
  QPID=$!
  log "quick_eval_pid=$QPID log=$LOG_DIR/quick_eval_$RUN_ID.log"

  wait "$PID"; RC=$?
  touch "$RES/train_finished.marker" 2>/dev/null || true
  echo "$RC" > "$RES/exit_code.txt"
  echo "train_rc=$RC cell=$CELL end_at=$(date -Is)" | tee -a "$CELL_LEDGER"
  log "cell_train_done cell=$CELL rc=$RC"

  # Wait for the final quick-eval (ep20) before moving on / stopping.
  for _ in $(seq 1 240); do
    if grep -q "eval_done ep=20" "$LOG_DIR/quick_eval_$RUN_ID.log" 2>/dev/null; then
      break
    fi
    kill -0 "$QPID" 2>/dev/null || break
    sleep 15
  done
  kill "$QPID" 2>/dev/null || true
  log "cell_quick_eval_done cell=$CELL"

  if [ -f "$RES/BREAK_LINE.txt" ]; then
    cp "$RES/BREAK_LINE.txt" "$ROOT_RES/BREAK_LINE.txt"
    cp "$RES/BREAK_LINE.txt" "$ROOT_TAG/BREAK_LINE.txt"
    echo 1 > "$ROOT_RES/exit_code.txt"
    echo 1 > "$ROOT_TAG/exit_code.txt"
    log "CELL_BREAK_LINE cell=$CELL: stop window"
    FAIL=1
    break
  fi
  if [ "$RC" -ne 0 ]; then
    echo 1 > "$ROOT_RES/exit_code.txt"
    echo 1 > "$ROOT_TAG/exit_code.txt"
    log "CELL_FAIL cell=$CELL rc=$RC: stop window"
    FAIL=1
    break
  fi
done

if [ "$FAIL" -eq 0 ]; then
  echo "stage2_done=1 end_at=$(date -Is)" | tee -a "$LEDGER"
  echo 0 > "$ROOT_RES/exit_code.txt"
  echo 0 > "$ROOT_TAG/exit_code.txt"
  touch "$ROOT_RES/stage2_done.marker"
else
  echo "stage2_done=0 end_at=$(date -Is)" | tee -a "$LEDGER"
  echo 1 > "$ROOT_TAG/exit_code.txt"
fi
log "bootstrap_exit fail=$FAIL"
exit "$FAIL"
