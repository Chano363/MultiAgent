#!/usr/bin/env bash
# ADR-116 D2 follow-up: local fixed-60 evaluation of each training seed's own BC
# and its ep15 policy under the same source and configuration. No training or
# reward/observation/action change. ASCII-only on purpose.
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
PY=/home/chano/miniconda3/envs/traffic_rl/bin/python
CFG=configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml
LOG=outputs/logs/own_bc_fixed_eval_20261215.log
SUFFIX=_ownbc20261215
STATE=outputs/logs/own_bc_fixed_eval_20261215
mkdir -p outputs/logs
if [ -e "$STATE" ]; then
  exit 3
fi
mkdir "$STATE" || exit 3

for tag in bc_s1 bc_s2 bc_s3 bc_s4 rl_s1 rl_s2 rl_s3 rl_s4; do
  out="outputs/results/decompose/eval_decompose_decompose_m1_ms31500${SUFFIX}_${tag}.json"
  if [ -e "$out" ]; then
    echo "refusing to overwrite $out" >> "$LOG"
    exit 4
  fi
done

run_one () {
  local tag="$1" ckpt="$2" rc=0
  echo "[$(date -Is)] START $tag checkpoint=$ckpt" >> "$LOG"
  "$PY" src/evaluation/evaluate_decompose.py \
    --mode decompose_m1 --checkpoint "$ckpt" --experiment "$CFG" \
    --grade shuozhou_ningwuxi_beidaniu_49km --max_steps 31500 \
    --n_seed 1 --eval_seed 0 --decision_interval 10 --init_speed_kmh 60 \
    --out_suffix "${SUFFIX}_${tag}" >> "$LOG" 2>&1 || rc=$?
  echo "[$(date -Is)] END $tag rc=$rc" >> "$LOG"
  if [ "$rc" -ne 0 ]; then
    echo "$tag rc=$rc" > "$STATE/FAILED"
    return "$rc"
  fi
  echo "$rc" > "$STATE/${tag}.rc"
}

B=outputs/checkpoints/formation_10kt_1plus108
run_one bc_s1 "$B/w20_s1b_20261130/bc_warmstart.pt" || exit $?
run_one bc_s2 "$B/w20_s2b_20261130/bc_warmstart.pt" || exit $?
run_one bc_s3 "$B/w20_5seed_20261204/s3/bc_warmstart.pt" || exit $?
run_one bc_s4 "$B/w20_5seed_20261204/s4/bc_warmstart.pt" || exit $?
run_one rl_s1 "$B/w20_s1b_20261130/mappo_fleet_ep15_dec_ad2_cp_seed1.pt" || exit $?
run_one rl_s2 "$B/w20_s2b_20261130/mappo_fleet_ep15_dec_ad2_cp_seed2.pt" || exit $?
run_one rl_s3 "$B/w20_5seed_20261204/s3/mappo_fleet_ep15_dec_ad2_cp_seed3.pt" || exit $?
run_one rl_s4 "$B/w20_5seed_20261204/s4/mappo_fleet_ep15_dec_ad2_cp_seed4.pt" || exit $?

echo "[$(date -Is)] DONE" >> "$LOG"
touch "$STATE/DONE"
