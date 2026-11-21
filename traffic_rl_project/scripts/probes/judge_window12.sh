#!/usr/bin/env bash
# 第 12 投 A/B 判决一键脚本（本地执行，窗口收账回传后跑）。
#
# 用法：
#   bash scripts/probes/judge_window12.sh
#   bash scripts/probes/judge_window12.sh --a-glob '<pat>' --b-glob '<pat>'
#
# 默认 glob（干预侧 = w6gapscale600_20261121，对照侧 = w6gapscale600_ctrl_20261121）：
#   A: outputs/results/decompose/eval_decompose_*_w6gapscale600_20261121_det_ep*.json
#   B: outputs/results/decompose/eval_decompose_*_w6gapscale600_ctrl_20261121_det_ep*.json
#
# ⚠️ **必须配对集号**：判决器按 ep 号配对 A/B；两侧集号不一致时判 INCONCLUSIVE
#    （这是刻意设计——不允许拿不同集号的读数硬凑因果）。
# ⚠️ 阈值已在前置锁定（目标 ≤130 m / 峰值容差 2% / 可区分门槛 5% / 超限步上限 5143），
#    **数据到手后不得改阈值**。

set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT" || exit 1

A_GLOB='outputs/results/decompose/eval_decompose_*_w6gapscale600_20261121_det_ep*.json'
B_GLOB='outputs/results/decompose/eval_decompose_*_w6gapscale600_ctrl_20261121_det_ep*.json'
OUT='outputs/logs/adr083_gap_primary_metric_sweep/window12_ab_verdict.json'

while [ $# -gt 0 ]; do
  case "$1" in
    --a-glob) A_GLOB="$2"; shift 2;;
    --b-glob) B_GLOB="$2"; shift 2;;
    --out)    OUT="$2";    shift 2;;
    *) echo "未知参数 $1"; exit 2;;
  esac
done

echo "[w12-judge] A glob = $A_GLOB"
echo "[w12-judge] B glob = $B_GLOB"

n_a=$(ls $A_GLOB 2>/dev/null | wc -l)
n_b=$(ls $B_GLOB 2>/dev/null | wc -l)
echo "[w12-judge] 找到 A=$n_a 份 / B=$n_b 份快评产物"
if [ "$n_a" -eq 0 ] || [ "$n_b" -eq 0 ]; then
  echo "[w12-judge] ABORT：有一侧没有产物（收账回传可能未完成）"
  exit 2
fi

mkdir -p "$(dirname "$OUT")"
python scripts/probes/judge_window_ab.py --a-glob "$A_GLOB" --b-glob "$B_GLOB" --out "$OUT"
rc=$?
echo "[w12-judge] 判决产物：$OUT（rc=$rc）"
exit $rc
