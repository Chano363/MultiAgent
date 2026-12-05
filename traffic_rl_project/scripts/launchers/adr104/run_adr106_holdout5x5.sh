#!/usr/bin/env bash
# ADR-106: holdout 5 seeds x 5 initial speeds (eval_seed 0-4), reuse ep15 checkpoints.
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
mkdir -p outputs/logs/adr103

# Re-entry guard: a completed run must not run again if the once-task fires late.
if [ -f outputs/logs/adr103/5x5_holdout.done ]; then
  exit 0
fi
LOCK=outputs/logs/adr103/5x5_holdout.lock
if ! mkdir "$LOCK" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT
EXP=configs/experiments/_probe_p1holdout_20261128.yaml
GRADE=shuozhou_k149_k199

run_rl () {
  local seed="$1" ckpt="$2"
  for es in 0 1 2 3 4; do
    python src/evaluation/evaluate_decompose.py \
      --mode decompose_m1 --checkpoint "$ckpt" \
      --experiment "$EXP" --grade "$GRADE" \
      --max_steps 31500 --n_seed 1 --random_init_speed --eval_seed "$es" \
      --out_suffix "_w20_5x5_holdout_rl_s${seed}_e${es}" \
      > "outputs/logs/adr103/5x5_holdout_rl_s${seed}_e${es}.log" 2>&1
    echo $? > "outputs/logs/adr103/5x5_holdout_rl_s${seed}_e${es}.exit_code"
  done
}

run_bc () {
  for es in 0 1 2 3 4; do
    python src/evaluation/evaluate_decompose.py \
      --mode decompose_m1 \
      --checkpoint outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/bc_warmstart.pt \
      --experiment "$EXP" --grade "$GRADE" \
      --max_steps 31500 --n_seed 1 --random_init_speed --eval_seed "$es" \
      --out_suffix "_w20_5x5_holdout_bc_e${es}" \
      > "outputs/logs/adr103/5x5_holdout_bc_e${es}.log" 2>&1
    echo $? > "outputs/logs/adr103/5x5_holdout_bc_e${es}.exit_code"
  done
}

run_m0 () {
  for es in 0 1 2 3 4; do
    python src/evaluation/evaluate_decompose.py \
      --mode decompose_m0 \
      --experiment "$EXP" --grade "$GRADE" \
      --max_steps 31500 --n_seed 1 --random_init_speed --eval_seed "$es" \
      --out_suffix "_w20_5x5_holdout_m0_e${es}" \
      > "outputs/logs/adr103/5x5_holdout_m0_e${es}.log" 2>&1
    echo $? > "outputs/logs/adr103/5x5_holdout_m0_e${es}.exit_code"
  done
}

run_rl 1 outputs/checkpoints/formation_10kt_1plus108/w20_s1b_20261130/mappo_fleet_ep15_dec_ad2_cp_seed1.pt
run_rl 2 outputs/checkpoints/formation_10kt_1plus108/w20_s2b_20261130/mappo_fleet_ep15_dec_ad2_cp_seed2.pt
run_rl 3 outputs/checkpoints/formation_10kt_1plus108/w20_5seed_20261204/s3/mappo_fleet_ep15_dec_ad2_cp_seed3.pt
run_rl 4 outputs/checkpoints/formation_10kt_1plus108/w20_5seed_20261204/s4/mappo_fleet_ep15_dec_ad2_cp_seed4.pt
run_bc
run_m0

touch outputs/logs/adr103/5x5_holdout.done
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_ADR106_holdout5x5 /F >/dev/null 2>&1 || true
fi
