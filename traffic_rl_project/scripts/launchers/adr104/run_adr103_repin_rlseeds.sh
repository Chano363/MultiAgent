#!/usr/bin/env bash
# ADR-103 revision 2: re-evaluate RL seeds 0-2 ep15 under the pinned eval script.
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
mkdir -p outputs/logs/adr103

run_one () {
  local seed="$1" ckpt="$2"
  python src/evaluation/evaluate_decompose.py \
    --mode decompose_m1 \
    --checkpoint "$ckpt" \
    --experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml \
    --max_steps 31500 --n_seed 1 --eval_seed 0 --init_speed_kmh 60 \
    --out_suffix "_adr103_repin_s${seed}" \
    > "outputs/logs/adr103/repin_s${seed}.log" 2>&1
  echo $? > "outputs/logs/adr103/repin_s${seed}.exit_code"
}

run_one 0 outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/mappo_fleet_ep15_dec_ad2_cp_seed0.pt
run_one 1 outputs/checkpoints/formation_10kt_1plus108/w20_s1b_20261130/mappo_fleet_ep15_dec_ad2_cp_seed1.pt
run_one 2 outputs/checkpoints/formation_10kt_1plus108/w20_s2b_20261130/mappo_fleet_ep15_dec_ad2_cp_seed2.pt

touch outputs/logs/adr103/repin_rlseeds.done
