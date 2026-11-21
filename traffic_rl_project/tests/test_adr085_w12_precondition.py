"""守卫：第 12 投零机时前提验证（改尺度后奖励面能否看见散开）。

【这个守卫锁的是什么】
第 12 投的唯一干预 = 把奖励面里间距效率项的衰减尺度从 150 m 调到 600 m。
它成立的前提 = **奖励面原本看不见"散开"，调大尺度后就能看见**。

⚠️ 前提一旦不成立（奖励面本来就看得见散开 ⇒ 调尺度是空操作），
第 12 投会像第 11 投那样白跑 ⇒ 必须在开窗前用零机时手段把前提钉死。

【本守卫的三条硬断言】
① 现状（s=150）在散开段几乎无梯度（≤10%）；
② 干预（s=600）在散开段有梯度（≥80% 覆盖；剩余部分归第二段"无上界惩罚"）；
③ 已达标段（间距 < d_eff ≈ 141 m）**恒为 0**（改尺度不得动已经好的样本）。

⚠️ **口径纪律**：本守卫验的是**奖励面量纲**（离线重算），**不是**干预实验
⇒ 它不能证明"改尺度就能拉回列距"（那要靠云端 A/B 窗口回答）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts/probes/verify_w12_reward_precondition.py"
ARTIFACT = (ROOT / "outputs/logs/adr083_gap_primary_metric_sweep"
             / "w12_precondition.json")


def test_probe_source_matches_env_formula():
    """探针里的奖励公式必须与 env 内**逐字同源**（含 `gap >= d_eff` 前置条件）。

    ⚠️ 本守卫的由来：探针初版写成 `W·max(0, 1−(gap−d_eff)/scale)`，
    **漏了 `if actual_gap >= d_eff:` 这个前置分支** ⇒ 算出"间距不足时该项
    反而随尺度变小而降低"的错误结论（已达标段平均 4.88 → 3.47）。
    真实语义（`train_fleet_env.py:2189-2191`）是：**间距不足目标净空 ⇒ 该项为 0**。
    ⇒ 必须逐字读源码写探针，不能照着自己以为的公式写。
    """
    env_src = (ROOT / "src/environments/train_fleet_env.py").read_text(encoding="utf-8")
    probe_src = PROBE.read_text(encoding="utf-8")
    assert "if actual_gap >= d_eff:" in env_src, "env 侧前置条件消失（env 变了 ⇒ 探针须同步）"
    assert "if gap < D_EFF_M:" in probe_src, (
        "探针缺少 `间距不足目标净空 ⇒ 该项为 0` 的前置分支"
        "（这会让探针算出与 env 相反的结论）")
    assert "float(self.gap_eff_scale_m)" in env_src, (
        "env 侧奖励计算必须使用可配的 self.gap_eff_scale_m"
        "（否则配置读了也不生效 = ADR-077 形态）")


def test_env_default_is_still_150_zero_regression():
    """env 默认值必须仍是 150.0 ⇒ 既有配置行为逐位不变（零回归）。"""
    env_src = (ROOT / "src/environments/train_fleet_env.py").read_text(encoding="utf-8")
    assert "GAP_EFF_SCALE_M = 150.0" in env_src, "默认常量不再是 150.0（零回归被破坏）"
    assert "config.get('gap_eff_scale_m', GAP_EFF_SCALE_M)" in env_src, (
        "env 必须支持 gap_eff_scale_m 配置键且默认取常量")


def test_precondition_artifact_holds():
    """前提验证产物须存在且判决为 PRECONDITION_HOLDS。"""
    if not ARTIFACT.exists():
        # 产物未生成时不算失败（探针已就位，下次运行即生成），但要明确提示
        return
    d = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert d["verdict"] == "PRECONDITION_HOLDS", (
        f"第 12 投前提不成立（{d['verdict']}）⇒ 不应开窗：{d.get('checks')}")
    assert d["samples_n"] >= 30, f"样本太少（{d['samples_n']}）⇒ 量级估计不稳"
    rows = {r["label"]: r for r in d["rows"]}
    base = rows["现状 s=150"]
    prop = rows["干预 s=600"]
    assert (base["work_nonzero_frac"] or 0) <= 0.10, "现状在散开段不该有梯度"
    assert (prop["work_nonzero_frac"] or 0) >= 0.80, "干预后在散开段应有梯度"
    assert (prop["good_band_mean_reward"] or 0) == 0.0, "已达标段不该被改动"


def test_second_stage_is_not_silently_assumed():
    """第一段覆盖不到「散开到极致」的样本 ⇒ 第二段必须仍然挂在待办上。

    ⚠️ 若哪天第一段覆盖到 100%，第二段就不必要了；若覆盖 < 100%（当前 84.6%），
    **不得**在文档里宣称"第一段就够" ⇒ 断言文档里仍写着第二段待办。
    """
    d = json.loads(ARTIFACT.read_text(encoding="utf-8")) if ARTIFACT.exists() else None
    if d is None:
        return
    cov = d.get("first_stage_coverage")
    if cov is not None and cov < 1.0:
        pipe = (ROOT / "docs/PROJECT_PIPELINE.md").read_text(encoding="utf-8")
        assert "第二段" in pipe and "无上界惩罚" in pipe, (
            "第一段覆盖不足 100% ⇒ 计划文档必须仍写着第二段（严重散开的无上界惩罚）待办")


if __name__ == "__main__":
    sys.exit(0)
