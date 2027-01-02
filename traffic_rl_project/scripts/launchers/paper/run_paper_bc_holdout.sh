#!/usr/bin/env bash
# One-off BC-initialization holdout evaluation (5 initial speeds), paper revision.
# Must run under schtasks, not the IDE terminal: full-route evals are >5 min each.
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
mkdir -p outputs/logs/paper_bc_holdout

if [ -f outputs/logs/paper_bc_holdout.done ]; then
  exit 0
fi
LOCK=outputs/logs/paper_bc_holdout.lock
if ! mkdir "$LOCK" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT

CKPT=outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/bc_warmstart.pt
EXP=configs/experiments/_probe_p1holdout_20261128.yaml
GRADE=shuozhou_k149_k199
SUFFIX_PREFIX=_w20_5x5_holdout_bc

for es in 0 1 2 3 4; do
  python src/evaluation/evaluate_decompose.py \
    --mode decompose_m1 \
    --checkpoint "$CKPT" \
    --experiment "$EXP" --grade "$GRADE" \
    --max_steps 31500 --n_seed 1 --random_init_speed --eval_seed "$es" \
    --decision_interval 10 --consist-preset 10kt_1plus108 \
    --out_suffix "${SUFFIX_PREFIX}_e${es}" \
    > "outputs/logs/paper_bc_holdout/bc_e${es}.log" 2>&1
  echo $? > "outputs/logs/paper_bc_holdout/bc_e${es}.exit_code"
done

n_ok=$(ls outputs/results/decompose/eval_decompose_decompose_m1_ms31500_rand${SUFFIX_PREFIX}_e{0,1,2,3,4}.json 2>/dev/null | wc -l)
if [ "$n_ok" -eq 5 ]; then
  touch outputs/logs/paper_bc_holdout.done
else
  echo "only ${n_ok}/5 BC holdout result JSONs found" > outputs/logs/paper_bc_holdout/INCOMPLETE.txt
fi

if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_PaperBC_Holdout /F >/dev/null 2>&1 || true
fi
