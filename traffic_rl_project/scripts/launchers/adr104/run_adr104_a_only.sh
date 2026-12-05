#!/usr/bin/env bash
# ADR-104 A-arm 5-seed confirmation: train seeds 3 and 4 sequentially.
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
ROOT=outputs/checkpoints/formation_10kt_1plus108/w20_5seed_20261204
mkdir -p "$ROOT" outputs/logs/adr103

# Re-entry guard: a completed campaign must not run again if the once-task fires late.
if [ -f outputs/logs/adr103/a_only.done ]; then
  exit 0
fi
LOCK=outputs/logs/adr103/a_only.lock
if ! mkdir "$LOCK" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT

run_one () {
  local seed="$1"
  local dir="$ROOT/s${seed}"
  mkdir -p "$dir"
  printf 'current=s%s\ndir=%s\nstarted=%s\n' "$seed" "$dir" "$(date -Iseconds)" \
    > outputs/logs/adr103/campaign_state.txt
  python run_training.py \
    --experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml \
    --seed "$seed" --episodes 20 \
    --checkpoint_dir "$dir" \
    --results_dir "$dir/results" \
    --override "dirs.figures_dir=$dir/figures" \
    > "$dir/run.log" 2>&1
  echo $? > "$dir/exit_code.txt"
  if [ "$(cat "$dir/exit_code.txt")" -eq 0 ]; then
    python src/evaluation/evaluate_decompose.py \
      --mode decompose_m1 \
      --checkpoint "$dir/mappo_fleet_ep15_dec_ad2_cp_seed${seed}.pt" \
      --experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml \
      --max_steps 31500 --n_seed 1 --eval_seed 0 --init_speed_kmh 60 \
      --out_suffix "_w20_5seed_s${seed}_fixed" \
      > "$dir/eval_ep15.log" 2>&1
    echo $? > "$dir/eval_ep15.exit_code"
  fi
  printf 'current=none\nlast=s%s\nstatus=finished\n' "$seed" \
    > outputs/logs/adr103/campaign_state.txt
}

run_one 3
run_one 4
touch outputs/logs/adr103/a_only.done
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_ADR104_a_only /F >/dev/null 2>&1 || true
fi
