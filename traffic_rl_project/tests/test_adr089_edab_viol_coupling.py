"""守卫第 13 投前置核查（ADR-089 / 诊断 §19.79）：ed_ab 路线的列距—超限耦合。

**为什么需要这些守卫**：本轮核查得到一条**与 §19.60 既有解释相反**的一手结论——
§19.60 说"ed_ab 的好列距是贴得紧（gap_min 110.60 vs 127.05）换来的"；本轮逐列拆解
显示 ed_ab 族 gap_min 中位 **122.3 m** 与 nincr 族 **127.2 m** **几乎相同**，
而 viol 差 **20 倍**，且超限**全部集中在中列+尾列（头列恒 0）** ⇒ 高超限不是
"整体贴紧"的几何必然，而是**后列分配**问题。这条结论要被后续判据设计引用，
必须用测试钉住，防止被"贴得紧"的旧叙事覆盖回去。

守卫原则：
  - 数值来自**仓内既有产物**的核查产物 JSON，测试只读、不算新仿真；
  - 若产物被重算且结论变了 ⇒ 测试失败 ⇒ 强制重新审视判据，不得静默引用旧结论。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts" / "probes" / "analyze_edab_viol_coupling.py"
OUT = (ROOT / "outputs" / "logs" / "adr089_edab_viol_coupling"
       / "edab_viol_coupling.json")


@pytest.fixture(scope="module")
def data():
    assert OUT.exists(), f"核查产物不存在：{OUT}（先跑 {PROBE}）"
    return json.loads(OUT.read_text(encoding="utf-8-sig"))


def test_probe_exists_and_is_readable():
    assert PROBE.exists()
    txt = PROBE.read_text(encoding="utf-8")
    assert "def main()" in txt
    assert "observation_schema" in txt


def test_screening_matches_19_51_cohort(data):
    """同源筛选口径必须与 §19.51 的 n=44 一致，否则读数不可比。"""
    s = data["screening"]
    assert s["consist_preset"] == "10kt_1plus108"
    assert s["physics_version"] == "c9de4f9f7903"
    assert s["max_steps"] == 31500
    assert s["zero_penetration_required"] is True


def test_both_schemas_present(data):
    names = {r["schema"] for r in data["by_schema"]}
    assert "loco_ed_ab_base12" in names
    assert "loco_notch_incr_v1" in names


def test_gap_min_nearly_equal_between_routes(data):
    """核心守卫：两族 gap_min 中位差 < 10 m ⇒ 推翻"贴得更紧"的旧解释。"""
    by = {r["schema"]: r for r in data["by_schema"]}
    a = by["loco_ed_ab_base12"]["metrics"]["gap_min_m"]["median"]
    b = by["loco_notch_incr_v1"]["metrics"]["gap_min_m"]["median"]
    assert abs(a - b) < 10.0, f"gap_min 差 {abs(a-b):.1f} m，旧解释可能成立，须重审判据"


def test_viol_gap_is_an_order_of_magnitude(data):
    """viol 中位 ed_ab / nincr ≥ 5 倍 ⇒ 差异来自分配而非几何。"""
    by = {r["schema"]: r for r in data["by_schema"]}
    a = by["loco_ed_ab_base12"]["metrics"]["viol"]["median"]
    b = by["loco_notch_incr_v1"]["metrics"]["viol"]["median"]
    assert a / b >= 5.0, f"viol 比 {a/b:.1f}，不足以支撑'非几何'结论"


def test_low_gap_edab_subset_all_exceed_current_cap(data):
    """低列距子集 viol 的最小值 >> 现行绝对上限 5143 ⇒ 绝对判据结构性判死。"""
    v = data["verdict"]
    assert v["code"] == "CHECKED"
    assert v["edab_lowgap_viol"]["min"] > 5143.0
    assert v["absolute_cap_5143_covers_all_lowgap"] is False


def test_feasible_subset_uses_1500_safety_line(data):
    """可行域定义锚 = 峰值 1500 kN 安全线（大秦实测上界），不是 1180 目标线。"""
    f = data["feasible_subset"]
    assert "1500" in f["definition"]
    # 存在性：本轮确有 5 个"列距好 + 峰值不越线"样本 ⇒ 该路线不是绝对不可行
    assert f["n"] >= 1, "若可行域为空则 ed_ab 路线结构性排除，须重审第13投方向"


def test_feasible_rows_still_have_high_viol(data):
    """即便可行域样本，viol 仍全部 >5143 ⇒ 判据必须改，不能靠换 ckpt 绕开。"""
    rows = data["feasible_subset"]["rows"]
    assert rows and all(r["viol"] > 5143.0 for r in rows)


def test_head_column_violation_is_zero_evidence_is_recorded():
    """逐列一手证据：ed_ab 头列 viol=0、中尾列承担全部超限（§19.79 引用）。

    这条不依赖核查产物 JSON（逐列数据来自原始 decompose 产物），
    直接钉住证据本身，防止后续把 §19.60 的"贴得紧"解释重新写回。
    """
    p = (ROOT / "outputs" / "results" / "decompose"
         / "eval_decompose_decompose_m1_ms31500_sec1951_edab_v10_ep13.json")
    assert p.exists()
    d = json.loads(p.read_text(encoding="utf-8-sig"))
    m = d["results"]["decompose_M1_rl"]
    col = m["train_coupler_viol"]
    assert len(col) == 3
    assert col[0] == 0.0, f"ed_ab 头列超限应为 0，实测 {col[0]}"
    assert col[1] > 0 and col[2] > 0, "超限应集中在中列与尾列"


def test_boundary_is_declared(data):
    b = data["boundary"]
    assert "不构成任何峰值/安全判据" in b
    assert "红线 5" in b


def test_window13_criteria_decided_and_spend_still_gated():
    """判据已定案 R3-fixed（owner 下放该类决策）；但云实例花费仍须单独批复（红线 1）。"""
    p = (ROOT / "outputs" / "logs" / "adr089_window13_criteria"
         / "window13_criteria.json")
    assert p.exists(), "先跑 scripts/probes/design_window13_criteria.py"
    d = json.loads(p.read_text(encoding="utf-8-sig"))
    assert "已定案" in d["status"]
    assert "不构成开机许可" in d["status"]
    assert "红线 1" in d["status"]
    assert d["decided_option"] == "R3_fixed_route_internal"
    # 三个方案齐备，恰有一个定案
    assert len(d["options"]) == 3
    assert sum(1 for o in d["options"] if o.get("decided")) == 1
    rec = next(o for o in d["options"] if o.get("decided"))
    assert rec["id"] == "R3_fixed_route_internal"
    # 初版 R3 的"不劣于对照侧"自相矛盾必须留痕，防止后人改回去
    assert "self_correction" in rec
    assert "不劣于对照侧" in rec["self_correction"]
    assert "结构性判死" in rec["self_correction"]


def test_peak_hard_line_is_1500_not_1180():
    """安全硬线锚 = 1500 kN（大秦实测上界），不得悄悄换成 1180 目标线。"""
    p = (ROOT / "outputs" / "logs" / "adr089_window13_criteria"
         / "window13_criteria.json")
    d = json.loads(p.read_text(encoding="utf-8-sig"))
    assert d["constants"]["PEAK_HARD_LINE_KN"]["value"] == 1500.0
    assert "大秦" in d["constants"]["PEAK_HARD_LINE_KN"]["source"]
    assert d["constants"]["OLD_VIOL_CAP"]["value"] == 5143.0
    assert "不可搬运" in d["constants"]["OLD_VIOL_CAP"]["source"]
    # R3-fixed 的路线内锚必须是历史最好 19384，不是跨 schema 的 5143
    assert d["constants"]["VIOL_CAP_ROUTE_INTERNAL"]["value"] == 19384.0
    assert "历史最好" in d["constants"]["VIOL_CAP_ROUTE_INTERNAL"]["source"]
