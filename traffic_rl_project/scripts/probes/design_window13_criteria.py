#!/usr/bin/env python3
"""第 13 投（干预面①：回 `ed_ab` 观测方案）**判据设计器**（零机时零费用）。

**要解决的问题**（诊断 §19.79 / ADR-089）

第 13 投的候选干预 = 把动作/观测方案从 `loco_notch_incr_v1`（增量级位，第 7–9 投主线）
切回 `loco_ed_ab_base12`（绝对 ED/AB 调制）。§19.60 的同机对照读数：

    ed_ab_v10_ep13     gap 25.24 m  peak 1273.57 kN  viol 19384   band 1.0000
    notchincr_w4_ep4   gap 612.49 m peak 1168.79 kN  viol 2649    band 0.9061

**现行多集判据 `judge_window_multiset.py` 的 G2 有绝对上限 `VIOL_CAP=5143`**
（第 9 投 nincr 窗口量级）。若照此判，ed_ab 路线**结构性判死**：
全库同源低列距子集 n=9 的 viol 最小 19384（= 上限 3.8 倍），
连"最好"的历史样本都过不了 ⇒ **这不是干预失败，是判据锚错配**。

**判据锚定案（2026-11-22，owner 明示"这些不需要我决策"⇒ 依 `EXECUTION_RULES.md`
§决策权限"拍板项必须给建议、不能只给选项"履行建议义务后由 agent 定案 R3-fixed）**

  R1 **绝对上限照旧（VIOL_CAP=5143）** —— 否决
      ⇒ ed_ab 路线全族样本均失败 ⇒ 等价于"不开这投"，但**不会**产生"干预失败"的证据。
      ⇒ 判据锚：`5143` 来自第 9 投 nincr 窗口量级，**跨 schema 不可搬运**（本轮证）。
  R2 **绝对上限锚到文献实车水平**（张二田 2021：朔黄 2 万 t，19 次中 11 次 >1000 kN，
      最大 1429 kN；赵紫宁 2022：1195.8 kN） —— 否决
      ⇒ 上限取"实车最大 × 1.0 ≈ 1430 kN 对应步数"缺乏步数口径锚 ⇒ **不可直接换算**，
      ⇒ 只能作"峰值不越 1500 安全线"的旁证，**不能**给 viol 步数上限。
  R3-fixed **路线内相对判据（定案）**：初版 R3 写的是"viol 不劣于对照侧"，与 R1 自相矛盾
      —— ed_ab 的 viol 天然高 20 倍，"不劣于 nincr 对照"仍是**结构性判死**。
      ⇒ **修正为路线内锚**：`viol ≤ 19384`（ed_ab 族低列距子集的**历史最好**读数，
      `edab_v10_ep13` 的实测值）。含义 = "回 ed_ab 后，后列分配不得比已知最好水平更差"，
      既非跨 schema 搬运、又保留"不许用超限恶化换几何"的约束。
      同时把 `peak ≤1500` 作**绝对硬线**、`gap ≤130 m` 作**主目标**、`band ≥0.85` 与
      `零穿透` 作**不变量**。配对差在测量上无噪声地板（ADR-088 口径澄清）。

⚠️ 这是**判据锚的改动**（命中 §决策权限测试 1）；owner 已明示该类事项不需其决策，
按"给足建议后自主执行"处理。**红线 1（云实例花费）不在下放范围**，仍须单独批复。

**为什么推荐 R3**（三条一手依据）
  ① 两族 `gap_min` 中位几乎相同（122.3 vs 127.2 m），viol 却差 20 倍 ⇒ 不是几何必然；
  ② ed_ab 的超限**全部集中在中列+尾列**（头列恒 0），对照侧三列均衡
     ⇒ 是**后列分配**问题，属可干预面，不是路线固有代价；
  ③ 追距通道 `v_min_adj` 只在 `loco_ed_ab` 路径被读取
     （`get_action_cyclic_braking`），nincr 的 `get_action_notch_incr` 接收参数但
     **函数体 276 行内从不使用**；`ab_chase_gap_guard` 一族仅读进 env 属性、
     全仓无使用点 = 死代码 ⇒ **列距优势有明确载体**，不是偶然。

用法：
    python scripts/probes/design_window13_criteria.py
产物：
    outputs/logs/adr089_window13_criteria/window13_criteria.json
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COUPLING = (ROOT / "outputs" / "logs" / "adr089_edab_viol_coupling"
            / "edab_viol_coupling.json")
OUT_DIR = ROOT / "outputs" / "logs" / "adr089_window13_criteria"

# ---- 前置写死的判据常量（来源逐条标在字典里；owner 拍板后不得改） ----
CONSTANTS = {
    "MIN_PAIRED_EPS": {
        "value": 3,
        "source": "ADR-088 / 规则第 12 条（多集过门）",
    },
    "GAP_TARGET_MAX_M": {
        "value": 130.0,
        "source": "ADR-085：早期档 41.8–55.6 m 与第 9 投 598–983 m 之间的量级",
    },
    "PEAK_HARD_LINE_KN": {
        "value": 1500.0,
        "source": "ADR-071：大秦实测上界（安全线，非 1180 目标线）",
    },
    "PEAK_NOT_WORSE_TOL": {
        "value": 0.02,
        "source": "ADR-085：峰值不劣容差 2%",
    },
    "BAND_MIN": {
        "value": 0.85,
        "source": "ADR-071：band ≥90% 目标，§0.5 <0.85 破线",
    },
    "ZERO_PENETRATION": {
        "value": True,
        "source": "ADR-071：零穿透（rear_end_steps == 0）",
    },
    "GAP_NOISE_TOL": {
        "value": 0.05,
        "source": "ADR-088：1 ULP 漂移 1.69% 的 ~3 倍（测量地板）",
    },
    "OLD_VIOL_CAP": {
        "value": 5143.0,
        "source": "ADR-085：第 9 投 nincr 窗口量级 —— 本轮证明跨 schema 不可搬运",
    },
    "VIOL_CAP_ROUTE_INTERNAL": {
        "value": 19384.0,
        "source": ("诊断 §19.79：ed_ab 族低列距子集历史最好读数（edab_v10_ep13）；"
                   "定案 R3-fixed 的路线内锚，替换跨 schema 的 5143"),
    },
}

OPTIONS = [
    {
        "id": "R1_absolute_cap_unchanged",
        "name": "绝对上限照旧（VIOL_CAP=5143）",
        "rule": "每集 viol ≤ 5143（其余判据不变）",
        "verdict": "结构性判死：ed_ab 族低列距子集 viol min = 19384 = 上限 3.8 倍",
        "recommended": False,
        "reason_not": ("判据锚来自 nincr 窗口量级；本轮实测两族 gap_min 几乎相同、"
                       "viol 差 20 倍且超限集中在中尾列 ⇒ 该锚跨 schema 不可搬运。"
                       "照用不会产生'干预失败'的证据，只会复现判据错配。"),
    },
    {
        "id": "R2_literature_absolute_cap",
        "name": "绝对上限锚到文献实车水平",
        "rule": "以张二田 1429 kN / 赵紫宁 1195.8 kN 换算 viol 步数上限",
        "verdict": "不可换算：文献给的是峰值（kN），本项目 viol 是步数；量纲不同",
        "recommended": False,
        "reason_not": ("文献锚只能支撑'峰值不越 1500 kN'这条绝对硬线，"
                       "不能给 viol 步数上限；强行换算属于自造判据（D 类闸）。"),
    },
    {
        "id": "R3_fixed_route_internal",
        "name": "路线内相对判据（定案）",
        "rule": ("G0 配对集 ≥3 → G1 可区分集方向一致 → "
                 "G2 逐集：gap≤130 m 且 peak≤1500 kN 绝对硬线 "
                 "且 band≥0.85 且零穿透 且 viol≤19384（ed_ab 族低列距子集历史最好）→ "
                 "G3 逐集通过 ≥75% → G4 配对列距效应中位超 5% 地板"),
        "verdict": ("可判：viol 从'跨 schema 绝对门'改为'路线内历史最好门'；"
                    "初版'不劣于对照侧'因 ed_ab 天然高 20 倍而自相矛盾，已修正"),
        "recommended": True,
        "decided": True,
        "reason": ("① 锚 19384 = ed_ab 族低列距子集的历史最好读数（edab_v10_ep13），"
                   "含义 = '回 ed_ab 后后列分配不得比已知最好更差'，非跨 schema 搬运；"
                   "② peak≤1500 仍是绝对硬线，安全不让渡；"
                   "③ gap/band/零穿透/配对效应沿 ADR-085/088 不变；"
                   "④ 保住了 §19.60 '不许用超限恶化换几何'的约束，同时承认后列分配可干预。"),
        "self_correction": ("初版 R3 写'viol 不劣于对照侧（nincr ~2649）'⇒ ed_ab 天然高 20 倍"
                            "⇒ 与 R1 同样结构性判死。2026-11-22 修正为路线内历史最好 19384。"),
    },
]

EVIDENCE = {
    "gap_min_median_edab": 122.3,
    "gap_min_median_notchincr": 127.2,
    "viol_median_edab": 52654,
    "viol_median_notchincr": 2649,
    "low_gap_edab_viol_min": 19384,
    "feasible_subset_n": 5,
    "head_column_viol_edab": 0.0,
    "mid_column_viol_edab": 8535.0,
    "tail_column_viol_edab": 10849.0,
    "chase_channel": ("v_min_adj 只在 loco_ed_ab 路径被 get_action_cyclic_braking 读取；"
                      "get_action_notch_incr 函数体 276 行内 v_min_adj 仅出现于签名，从不使用。"),
    "literature_anchor": ("张二田 2021（朔黄 2 万 t 实车）：车钩力均值 1021 kN、最大 1429 kN、"
                          "19 次中 11 次 >1000 kN；赵紫宁 2022：最大 1195.8 kN。"),
}


def main() -> int:
    coupling = json.loads(COUPLING.read_text(encoding="utf-8-sig"))
    v = coupling["verdict"]

    payload = {
        "generated_at": "2026-11-22",
        "purpose": ("第 13 投（回 ed_ab 观测方案）判据锚重审定案："
                    "现行 viol 绝对上限跨 schema 不可搬运 ⇒ 定案 R3-fixed 路线内相对判据"),
        "status": ("判据锚已定案 R3-fixed（owner 明示该类不需其决策 ⇒ 按"
                   "EXECUTION_RULES §决策权限'拍板项须给建议不能只给选项'履行建议后由 agent 定案）；"
                   "本脚本不构成开机许可，红线 1 云实例花费仍须单独批复"),
        "constants": CONSTANTS,
        "options": OPTIONS,
        "decided_option": "R3_fixed_route_internal",
        "evidence": EVIDENCE,
        "coupling_verdict": v,
        "what_is_NOT_decided": [
            "没有开通云端窗口 —— 红线 1 四件套（规格/单价/总价/墙钟）须另行批复，不在下放范围",
            "没有产出任何新的峰值/安全判据 —— 峰值 1500 kN 硬线沿用 ADR-071 既有锚",
            "没有改任何物理或训练代码 —— 本轮只做核查与设计",
        ],
        "boundary": ("证据来自仓内既有产物与源码核查，零新增机时零费用；"
                     "n=14/21 只作方向性判断；读数不得直接当论文口径（红线 5）"),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "window13_criteria.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("[w13] === 第 13 投判据锚定案（不构成开机许可，红线 1 花费另批） ===")
    print(f"[w13] 核查判读: {v['code']} — {v['text']}")
    for o in OPTIONS:
        mark = "定案" if o.get("decided") else ("推荐" if o["recommended"] else "否决")
        print(f"[w13] [{mark}] {o['id']}: {o['verdict']}")
    print("[w13] 定案方案: R3-fixed 路线内相对判据"
          "（viol≤19384 历史最好 + peak≤1500 绝对硬线，已修正'不劣于对照'的自相矛盾）")
    print(f"[w13] 产物: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
