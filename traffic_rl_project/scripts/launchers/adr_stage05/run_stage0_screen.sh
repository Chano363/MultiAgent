#!/usr/bin/env bash
# 阶段 0 描述性筛查：全栈 fixed-60 复跑校准 r1-r9 + 4 项消融（去坡度前馈/去 ED-AB/
# 去循环迟滞/GA 回默认）。纯规则=M0、BC 已有归档，不重跑。0 元本地、串行。
set -u
source ~/miniconda3/etc/profile.d/conda.sh
conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
LOGDIR=outputs/logs/stage0_screen
mkdir -p "$LOGDIR"

if [ -f "$LOGDIR/screen.done" ]; then
  exit 0
fi
LOCK="$LOGDIR/screen.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT

CKPT=outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/mappo_fleet_ep15_dec_ad2_cp_seed0.pt
COMMON=(
  --mode decompose_m1 --checkpoint "$CKPT"
  --grade shuozhou_ningwuxi_beidaniu_49km
  --max_steps 31500 --n_seed 1 --eval_seed 0
  --decision_interval 10 --init_speed_kmh 60
)

run_eval () {
  local tag="$1" yaml="$2"
  python src/evaluation/evaluate_decompose.py \
    --experiment "$yaml" "${COMMON[@]}" --out_suffix "_stage0_${tag}" \
    > "$LOGDIR/${tag}.log" 2>&1
  echo $? > "$LOGDIR/${tag}.exit_code"
}

# 校准复跑 r1-r9（r0 = 既有 _stage05_clip_s0，25.743 m）
for i in 1 2 3 4 5 6 7 8 9; do
  run_eval "cal_r${i}" configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml
done

# 4 项消融（每项 1 回合，fixed-60，s0 checkpoint）
run_eval ab_nogff configs/experiments/_probe_stage0_nogff.yaml
run_eval ab_noedab configs/experiments/_probe_stage0_noedab.yaml
run_eval ab_nohyst configs/experiments/_probe_stage0_nohyst.yaml
run_eval ab_gadefault configs/experiments/_probe_stage0_gadefault.yaml

touch "$LOGDIR/screen.done"
if [ -x /mnt/c/Windows/System32/schtasks.exe ]; then
  /mnt/c/Windows/System32/schtasks.exe /Delete /TN MultiAgent_Stage0_Screen /F >/dev/null 2>&1 || true
fi
