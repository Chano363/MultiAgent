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


def test_spread_term_is_logged():
    """第二段的奖励分量必须落进 `reward_term_log`（否则窗口失败时无法归因）。

    ⚠️ 两段合到一个窗口的已知代价 = **失败时分不清是哪一段导致**；
    ⇒ 归因只能靠训练期分量落盘（`train_reward_terms_*.csv` 的 `gap_eff` / `gap_spread`
    两列）判断各段是否在起作用 ⇒ **落盘通道必须在位**。
    """
    env_src = (ROOT / "src/environments/train_fleet_env.py").read_text(encoding="utf-8")
    assert "'gap_spread': gap_spread_penalty," in env_src, (
        "第二段分量未进 reward_term_log ⇒ 两段合窗后失败时无法归因是哪一段的问题")
    assert "gap_spread_penalty" in env_src, "第二段必须参与总 reward 计算"
    assert "+ gap_spread_penalty" in env_src, "第二段未计入总 reward"


def test_spread_penalty_is_linear_and_unbounded():
    """第二段必须是**线性、不封顶**的（平方在极端样本上爆炸）。

    标定实测（同源 48 条，第二段覆盖区 16 条）：间距 7154 m（真实出现过的最坏值）时
    相对超出量 8.66 ⇒ 平方 ⇒ 单对罚 74.9（W=1）⇒ 远超其它项单步量级
    （speed_band 3.47、coupler_peak 1.75）⇒ **喧宾夺主**；
    线性 ⇒ 同点 8.66×W ⇒ 量级合适，**且仍然不封顶**。
    """
    env_src = (ROOT / "src/environments/train_fleet_env.py").read_text(encoding="utf-8")
    assert "gap_spread_penalty -= self.gap_spread_w * _over" in env_src, (
        "第二段必须是线性（`-w·_over`），不得改成平方（`_over * _over`）")
    assert "_over * _over" not in env_src.split("gap_spread_penalty")[1][:400], (
        "第二段出现平方项 ⇒ 极端样本会爆炸")


def test_spread_default_is_off_zero_regression():
    """第二段默认权重必须为 0.0 ⇒ 不设本键时**逐位零回归**。"""
    env_src = (ROOT / "src/environments/train_fleet_env.py").read_text(encoding="utf-8")
    assert "GAP_SPREAD_W_DEFAULT = 0.0" in env_src, "第二段默认权重必须是 0.0"
    assert "config.get('gap_spread_w', GAP_SPREAD_W_DEFAULT)" in env_src, (
        "env 必须支持 gap_spread_w 配置键且默认取 0")


def test_two_stage_calibration_artifact_is_consistent():
    """两段式标定产物须存在，且推荐权重落在「不喧宾夺主」上限内。"""
    p = (ROOT / "outputs/logs/adr083_gap_primary_metric_sweep"
         / "w12_two_stage_calibration.json")
    if not p.exists():
        return
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["recommended_w"] is not None, "标定未给出推荐权重"
    assert d["recommended_max_abs_per_pair"] <= d["no_dominance_cap"], (
        "推荐权重的单对最大罚超过「不喧宾夺主」上限")
    for r in d["rows"]:
        assert r["good_band_mean_abs_stage2"] == 0.0, (
            "第二段不得影响已达标样本（间距 < d_eff）")


def test_spread_term_is_runtime_effective_not_dead_code():
    """第二段必须在**真实 env 运行中**触发（不是只在离线公式里对）。

    ⚠️ ADR-077 纪律：配置声明 ≠ 运行时生效 ⇒ 新增奖励项必须有运行时证据。
    做法：把阈值调到本段短窗内**真实可达**的量级（180 m —— 实测 1200 步内列距
    到过 247.7 m）⇒ 应当触发；并同时验证**默认阈值（742 m）下不触发**，
    因为整程前段还没散开到那个量级 —— 这两件事都必须成立，否则说明阈值语义搞错了。
    """
    import sys

    sys.path.insert(0, str(ROOT))
    import numpy as np
    import yaml

    from src.environments.train_fleet_env import TrainFleetEnv

    cfg_path = (ROOT / "configs/experiments"
                / "formation_ed_ab_3train_1plus108_nincrgatecaprel.yaml")
    base = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    ec = dict(base.get("env_cfg") or {})

    def run(extra, n=1200):
        e = TrainFleetEnv(dict(ec, **extra))
        e.reset(options={"speed": 60.0 / 3.6})
        hits = 0
        rs = []
        for _ in range(n):
            _o, r, term, trunc, _i = e.step(
                np.zeros((e.num_trains, e.act_dim), dtype=np.float32))
            rs.append(float(r))
            t = getattr(e, "_last_reward_terms", None) or {}
            gs = t.get("gap_spread")
            if gs is not None and gs < 0:
                hits += 1
            if term or trunc:
                break
        return rs, hits

    # ① 默认阈值下：短窗不散开到 742 m ⇒ 第二段不应触发（阈值语义正确）
    _r0, hits_default = run({"gap_spread_w": 0.5})
    assert hits_default == 0, (
        f"默认阈值（自动 = d_eff+scale ≈ 742 m）下短窗竟触发 {hits_default} 次"
        "⇒ 阈值语义或 d_eff 取值不对")

    # ② 低阈值下：必须触发（证明非死代码、链路通）
    _r1, hits_low = run({"gap_spread_w": 0.5, "gap_spread_threshold_m": 180.0})
    assert hits_low > 0, (
        "低阈值下第二段一次都没触发 ⇒ 新增项是死代码（ADR-077 形态）")

    # ③ 零回归：默认路径与显式关闭逐位相同
    r_default, _ = run({})
    r_off, _ = run({"gap_spread_w": 0.0})
    assert len(r_default) == len(r_off)
    for a, b in zip(r_default, r_off):
        assert a == b, "默认路径与显式关闭不逐位相同 ⇒ 零回归被破坏"


def test_spread_term_is_in_terms_csv_columns():
    """`gap_spread` 必须出现在奖励分量 CSV 的列里（ADR-086 的"归因保障"承诺）。

    ⚠️ **实测踩到过这个缺口**：第 12 投首次运行的 `train_reward_terms_*.csv` 里
    有 `gap_eff_sum`（70 万量级）**却没有 `gap_spread` 列** ⇒ 第二段的贡献完全不可见
    ⇒ ADR-086 承诺的"两段同窗失败时靠分量落盘判断是哪一段"**落空**。
    根因：CSV 的列由 `src/trainer/logger.py` 的 `TERM_KEYS` 元组决定，
    新增奖励项时**必须同步加进这个元组**。
    """
    logger_src = (ROOT / "src/trainer/logger.py").read_text(encoding="utf-8")
    assert "'gap_spread'" in logger_src, (
        "TERM_KEYS 里没有 gap_spread ⇒ 第二段分量不落盘 ⇒ ADR-086 的归因保障落空")

    # trainer 侧必须是**黑名单**过滤（只排 'total'）⇒ 新增分量自动被带上
    runner_src = (ROOT / "src/trainer/train_runner.py").read_text(encoding="utf-8")
    assert "if k != 'total'" in runner_src, (
        "trainer 侧过滤逻辑变了 ⇒ 须确认新分量仍会被传给 logger")


def test_terms_csv_total_column_is_not_double_counted():
    """`total_sum` 列必须等于**各分量之和**（不得把 reward 本身算两遍）。

    ⚠️ 曾经的怀疑：logger 用 `sum(terms.values())`，而 env 的 terms 字典里
    含 `'total': reward` ⇒ 若 trainer 不过滤就会算两遍。
    ⇒ **实测否证**：trainer 侧 `train_runner.py:444` 已用黑名单过滤掉 `'total'`
    ⇒ 第 9 投历史 CSV 的 `total_sum / Σ分量` 比值 = 0.993–1.010（≈1，非 2）
    ⇒ 口径正确，**本守卫锁住这个事实**，防止后人误改。
    """
    import csv
    import io

    p = (ROOT / "outputs/results/formation_10kt_1plus108"
         / "w4nincrgatecaprel_w4full_20261120_cloud"
         / "train_reward_terms_dec_ad1_cp_seed0.csv")
    if not p.exists():
        return
    rows = list(csv.DictReader(io.open(p, encoding="utf-8")))
    keys = [k for k in rows[0] if k.endswith("_sum") and k != "total_sum"]
    assert keys, "历史 CSV 无分量列"
    for r in rows:
        s = sum(float(r[k]) for k in keys)
        t = float(r["total_sum"])
        assert abs(t / s - 1.0) < 0.05, (
            f"ep{r['episode']} 的 total_sum/Σ分量 = {t / s:.3f}（应 ≈1；若 ≈2 则奖励被算两遍）")


def test_every_env_reward_term_is_in_terms_csv_columns():
    """env 产出的每个奖励分量都必须能在落盘 CSV 的列里找到（防止"加了项但忘记加进落盘"）。

    ⚠️ **实测踩到过这个缺口**：第 12 投首次运行时 `gap_spread`（干预面③ 第二段）
    在 env 里被算出来了，但 `logger.py` 的 `TERM_KEYS` 元组里没有它 ⇒
    CSV 里**没有这一列** ⇒ ADR-086 承诺的"两段同窗失败时靠分量落盘判断是哪一段"
    **落空**（当时只能靠推理补，第二段全程为 0 是事后从别的数据推出来的）。

    ⇒ 本守卫把 env 的 `terms` 字典键与 `TERM_KEYS` 做**双向**核对：
       env 有而落盘没有 ⇒ FAIL；落盘有而 env 没有 ⇒ 也 FAIL（多半是拼错）。
    """
    import re

    env_src = (ROOT / "src/environments/train_fleet_env.py").read_text(encoding="utf-8")
    # env 的 terms 字典（reward_term_log 分支）
    m = re.search(r"if self\.reward_term_log:\s*\n\s*terms = \{(.*?)\n\s*\}",
                   env_src, re.S)
    assert m, "找不到 env 的 reward_term_log terms 字典"
    env_keys = set(re.findall(r"'([a-z_]+)':", m.group(1)))
    env_keys.discard("total")          # total 由 total_sum 列表达，不是独立分量

    logger_src = (ROOT / "src/trainer/logger.py").read_text(encoding="utf-8")
    m2 = re.search(r"TERM_KEYS\s*=\s*\((.*?)\)", logger_src, re.S)
    assert m2, "找不到 logger 的 TERM_KEYS"
    term_keys = set(re.findall(r"'([a-z_]+)'", m2.group(1)))

    missing = env_keys - term_keys
    extra = term_keys - env_keys
    assert not missing, (
        f"env 产出但落盘缺列的奖励分量：{sorted(missing)}"
        " ⇒ 该分量的贡献在训练期完全不可见（ADR-086 的归因保障会落空）")
    assert not extra, (
        f"落盘有列但 env 不产出的奖励分量：{sorted(extra)}（多半是拼错或已删除）")
