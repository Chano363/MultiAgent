"""守卫：§19.78「信号幅度 vs 同协议集间波动带 vs 浮点噪声带」三量对比。

钉住五件事：

1. **三个噪声基准必须都在产物里**（评估态集间带 / 训练态集间带 / 浮点带）——
   §19.77 待做① 的核心就是"补一个分母"（集间波动带），少一个分母的判据不得再用。
2. **判决规则必须前置写死在脚本里**（R1 精确置换 p ≤ 0.05 / R2 含 skill>0 与控集号同号 /
   R3 幅度>浮点带 / R4 幅度>集间带），且两个读法（字面 / 工程）**都要报**
   —— 只报一个读法 = 事后解释。
3. **幅度口径必须是稳健口径**：R3/R4 用的 `signal_amplitude_rel` 必须是中位数切分口径，
   且**留一法线性外推极差不得用于判决**（实测反例：`reward~gap_err_mean` 的
   amp_loo = 113.9% 但样本外 skill = −3.875 ⇒ 是杠杆点放大，不是预测力）。
4. **§19.47 三条核心相关性的判决不得被悄悄翻转**：三条**全部**不满足字面读法
   （R4 必然不成立）⇒ 不得把任何一条写成"可用作单集判据"。
5. **产物必须自带证据边界**（n=7 不得主张显著；极差带是量级估计；跨机不得互引；
   不产出峰值/安全判据）。

⚠️ 本守卫**不判科学结论**，只锁口径与结构；具体数值以产物为准。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "probes"))

import analyze_signal_noise_budget as snb  # noqa: E402

OUT = ROOT / "outputs/logs/adr083_primary_metric_corr/signal_noise_budget.json"


def _data():
    assert OUT.exists(), "缺 §19.78 三量对比产物（先跑 analyze_signal_noise_budget.py）"
    return json.loads(OUT.read_text(encoding="utf-8"))


def test_all_three_bands_present():
    """三个基准缺一不可（§19.77 待做①：原判据只覆盖浮点噪声）。"""
    d = _data()
    bands = d["bands"]
    for key in ("eval_local_official_n7", "eval_cloud_w4_n3", "train_n7", "float_1ulp"):
        assert key in bands, f"缺噪声基准 {key}"
    # 评估态集间带必须覆盖主指标口径的四个量
    for m in ("gap_err_mean_abs_m", "gap_err_peak_abs_m", "band_rate", "gap_min_m"):
        assert bands["eval_local_official_n7"].get(m) is not None, f"缺评估态集间带 {m}"
        assert bands["float_1ulp"].get(m) is not None, f"缺浮点带 {m}"


def test_episode_band_exceeds_intervention_effect():
    """集间带必须大于第 12 投的干预效应（24.8% / 34.1%）⇒ 这是 ADR-087 的核心事实。

    ⚠️ 若某天集间带实测变小，**不要**改这个断言来"救"结论 —— 那是 §19.77 的结论被推翻，
    应先回诊断 §19.77 改写。
    """
    d = _data()
    eb = d["bands"]["eval_local_official_n7"]["gap_err_mean_abs_m"]
    assert eb is not None and eb > 0.343, (
        f"评估态列距集间带 {eb} 未超过第 12 投最大干预效应 34.3% —— "
        "§19.77 的核心结论被推翻，须回诊断改写，不得就地改断言")


def test_thresholds_pre_registered_in_script():
    """判决阈值必须写死在脚本里（不得事后调）。"""
    src = (ROOT / "scripts/probes/analyze_signal_noise_budget.py").read_text(encoding="utf-8")
    assert "PERM_ALPHA = 0.05" in src
    assert "EPS_MIN_PAIRED = 2" in src
    for rule in ("R1_association_real", "R2_robust", "R3_above_float_noise",
                 "R4_above_episode_band", "usable_literal_R1R2R3R4",
                 "usable_practical_R1R2R3"):
        assert rule in src, f"缺规则 {rule}"


def test_both_readings_are_reported():
    """字面读法与工程读法必须同时报（只报一个 = 事后解释空间）。"""
    d = _data()
    for sname, rec in d["signals"].items():
        for mname, v in rec["vs"].items():
            r = v["rules"]
            assert "usable_literal_R1R2R3R4" in r and "usable_practical_R1R2R3" in r, \
                f"{sname}~{mname} 缺双读法"
            # 字面读法蕴含工程读法（逻辑自洽）
            if r["usable_literal_R1R2R3R4"]:
                assert r["usable_practical_R1R2R3"], f"{sname}~{mname} 逻辑不自洽"


def test_amplitude_uses_robust_median_split_not_loo_extrapolation():
    """R3/R4 必须用稳健幅度口径；留一法外推极差只作参考。"""
    d = _data()
    rec = d["signals"]["reward"]["vs"]["gap_err_mean_abs_m"]
    assert rec["signal_amplitude_rel"] < 0.30, \
        "稳健幅度口径失效（中位数切分不应给出 30% 以上的幅度）"
    # 实测反例：留一法外推极差被杠杆点放大到 >100%，而 skill 为负
    assert rec["signal_amplitude_loo_range_rel"] > 1.0, \
        "留一法外推反例消失（杠杆放大口径变化 ⇒ 须复核 R3/R4 的口径）"
    assert rec["loo_skill_score"] < 0, "留一法外推反例的 skill 符号变了（须复核）"
    assert rec["rules"]["R1_association_real"] is False


def test_no_signal_is_usable_under_literal_reading():
    """字面读法下无任何候选可用 ⇒ 不得把任何单集信号写成"可用作判据"。"""
    d = _data()
    literal = [(s, m) for s, rec in d["signals"].items()
               for m, v in rec["vs"].items() if v["rules"]["usable_literal_R1R2R3R4"]]
    assert literal == [], f"字面读法下出现可用信号 {literal} ⇒ §19.77 结论被推翻，须回诊断"


def test_verdict_1947_three_present_and_not_overturned():
    """§19.47 三条核心相关性必须逐条有判决，且不得被写成"可用作单集判据"。"""
    d = _data()
    v = d["verdict_19_47_three"]
    assert len(v) == 3
    pairs = {(x["signal"], x["metric"]) for x in v}
    assert pairs == {("term_speed_band_sum", "gap_err_mean_abs_m"),
                     ("term_speed_band_sum", "gap_err_peak_abs_m"),
                     ("term_speed_band_sum", "band_rate")}
    for x in v:
        assert x["usable_literal"] is False, \
            f"{x['signal']}~{x['metric']} 被判字面可用 ⇒ 结论被翻转"
        assert x["R4_above_episode_band"] is False, \
            f"{x['signal']}~{x['metric']} 的 R4 翻转 ⇒ §19.77 结论须回诊断改写"


def test_speed_band_sum_gap_mean_survives_after_band_deduction():
    """回查结论：`term_speed_band_sum ~ gap_err_mean_abs_m` 扣除集间波动后**仍站得住**
    （精确置换显著 + 控集号偏相关同号 + 幅度高于浮点带）⇒ 该靶子方向未被推翻，
    但仍不满足 R4 ⇒ 只能作多集/弱先验用，不能作单集判据。
    """
    d = _data()
    x = next(v for v in d["verdict_19_47_three"]
             if v["metric"] == "gap_err_mean_abs_m")
    assert x["R1_association_real"] is True
    assert x["R2_robust"] is True
    assert x["R3_above_float_noise"] is True
    assert x["R4_above_episode_band"] is False
    assert x["usable_practical"] is True
    assert x["usable_literal"] is False


def test_caveats_present():
    """产物必须自带证据边界。"""
    d = _data()
    cav = " ".join(d["caveats"])
    assert "n=7" in cav
    assert "量级估计" in cav
    assert "不得互引" in cav
    assert "不产出任何峰值/安全判据" in cav


def test_diagnostic_records_the_verdict():
    p = ROOT / "docs/logs/diagnostics/DIAGNOSTICS_2026-11.md"
    txt = p.read_text(encoding="utf-8")
    assert "§19.78" in txt
    assert "集间波动带" in txt
    assert "analyze_signal_noise_budget.py" in txt
