"""守卫：§19.78 多集过门判决器（`judge_window_multiset.py`）。

钉住五件事：

1. **阈值前置写死**（不得事后调）：最小配对集数 3、列距目标 130 m、峰值容差 2%、
   超限步上限 5143、效应量测量地板 5%、逐集通过比例 75%。
2. **G0 优先于一切**：配对集数 < 3 ⇒ 判 `INSUFFICIENT_PAIRS`，**不得**给出过门结论
   —— 这是 §19.77 的核心诉求（单/双集读数不能当判据）。
3. **逐集方向不一致 ⇒ `UNSTABLE_DIRECTION`**（不得用中位数把它压成确定结论）。
4. **集间带与配对效应量不相除**：配对已消掉集号主效应（对照侧逐位复现基线），
   若用集间带当配对差的分母会得出"配对差 30% < 集间带 54% ⇒ 不显著"的**错误**结论
   ⇒ 守卫必须锁住"输出里不含这个比值"。
5. **分支全覆盖**：PASS / FAIL_MULTI / REVERSED / NO_DISTINGUISHABLE_EFFECT /
   UNSTABLE_DIRECTION / INSUFFICIENT_PAIRS 六个分支在合成数据上逐一命中。

⚠️ 本守卫不判科学结论，只钉口径与分支；真实读数的结论由 §19.78 诊断承担。
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "probes" / "judge_window_multiset.py"


def _mk(d, tag, ep, gap, peak, viol, band=0.906):
    p = pathlib.Path(d) / f"eval_decompose_decompose_m1_ms31500_{tag}_det_ep{ep}.json"
    p.write_text(json.dumps({"results": {"decompose_M1_rl": {
        "peak_coupler_kN": peak, "viol": viol, "band_rate": band,
        "gap_err_mean_abs_m": gap, "gap_err_peak_abs_m": gap * 2,
        "gap_min_m": 127.0, "rear_end_steps": 0}}}), encoding="utf-8")
    return p


def _run(d, pairs, min_pairs=None):
    """pairs = [(ep, a_gap, b_gap, a_peak, b_peak, a_viol, b_viol), ...]"""
    for ep, ag, bg, ap, bp, av, bv in pairs:
        _mk(d, "wA", ep, ag, ap, av)
        _mk(d, "wB", ep, bg, bp, bv)
    cmd = [sys.executable, str(SCRIPT),
           "--a-glob", f"{d}/*_wA_det_ep*.json",
           "--b-glob", f"{d}/*_wB_det_ep*.json"]
    if min_pairs is not None:
        cmd += ["--min-pairs", str(min_pairs)]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT))
    for ln in (r.stdout or "").splitlines():
        if "VERDICT" in ln:
            return ln.split("=")[-1].strip(), r.stdout
    return "NONE", r.stdout


def test_thresholds_are_hardcoded():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "MIN_PAIRED_EPS = 3" in src
    assert "GAP_TARGET_MAX = 130.0" in src
    assert "PEAK_NOT_WORSE_TOL = 0.02" in src
    assert "VIOL_CAP = 5143.0" in src
    assert "GAP_NOISE_TOL = 0.05" in src
    assert "PASS_EPISODE_FRACTION = 0.75" in src


def test_too_few_pairs_never_passes(tmp_path):
    """G0：2 对集 ⇒ INSUFFICIENT_PAIRS，即使方向一致、幅度巨大、逐集全过。"""
    code, _ = _run(tmp_path, [
        (2, 60.0, 900.0, 1100.0, 1150.0, 300.0, 2000.0),
        (4, 60.0, 900.0, 1100.0, 1150.0, 300.0, 2000.0),
    ])
    assert code == "INSUFFICIENT_PAIRS", f"实得 {code}"


def test_single_pair_never_passes(tmp_path):
    code, _ = _run(tmp_path, [
        (2, 60.0, 900.0, 1100.0, 1150.0, 300.0, 2000.0),
    ])
    assert code == "INSUFFICIENT_PAIRS", f"实得 {code}"


def test_direction_inconsistency_gives_unstable(tmp_path):
    """方向不一致 ⇒ UNSTABLE_DIRECTION（不得用中位数定论）。"""
    code, _ = _run(tmp_path, [
        (2, 790.0, 633.0, 1165.0, 1179.0, 1849, 2260),
        (4, 619.0, 940.0, 1343.0, 1132.0, 4492, 789),
        (6, 700.0, 650.0, 1150.0, 1160.0, 900, 900),
    ])
    assert code == "UNSTABLE_DIRECTION", f"实得 {code}"


def test_pass_branch(tmp_path):
    """3 集方向一致、幅度可区分、逐集全过 ⇒ PASS_MULTI。"""
    code, _ = _run(tmp_path, [
        (2, 60.0, 900.0, 1100.0, 1150.0, 300.0, 2000.0),
        (4, 70.0, 950.0, 1110.0, 1160.0, 400.0, 2100.0),
        (6, 80.0, 1000.0, 1120.0, 1170.0, 500.0, 2200.0),
    ])
    assert code == "PASS_MULTI", f"实得 {code}"


def test_fail_multi_when_pass_fraction_insufficient(tmp_path):
    """逐集只有 1/3 集全过 ⇒ FAIL_MULTI（不是 PASS）。"""
    code, _ = _run(tmp_path, [
        (2, 60.0, 900.0, 1100.0, 1150.0, 300.0, 2000.0),   # 全过
        (4, 70.0, 950.0, 1400.0, 1150.0, 300.0, 2000.0),   # 峰值劣
        (6, 80.0, 1000.0, 1400.0, 1150.0, 300.0, 2000.0),   # 峰值劣
    ])
    assert code == "FAIL_MULTI", f"实得 {code}"


def test_reversed_branch(tmp_path):
    """方向一致且幅度可区分，但干预侧列距更差 ⇒ REVERSED。"""
    code, _ = _run(tmp_path, [
        (2, 900.0, 600.0, 1100.0, 1150.0, 300.0, 2000.0),
        (4, 950.0, 640.0, 1110.0, 1160.0, 400.0, 2100.0),
        (6, 1000.0, 650.0, 1120.0, 1170.0, 500.0, 2200.0),
    ])
    assert code == "REVERSED", f"实得 {code}"


def test_no_distinguishable_effect_branch(tmp_path):
    """效应量中位未超过 5% 测量地板 ⇒ NO_DISTINGUISHABLE_EFFECT。"""
    code, _ = _run(tmp_path, [
        (2, 600.0, 600.0, 1100.0, 1150.0, 300.0, 2000.0),
        (4, 604.0, 600.0, 1110.0, 1160.0, 400.0, 2100.0),
        (6, 598.0, 600.0, 1120.0, 1170.0, 500.0, 2200.0),
    ])
    assert code == "NO_DISTINGUISHABLE_EFFECT", f"实得 {code}"


def test_band_is_not_divided_by_effect(tmp_path):
    """集间带与配对效应量**不得相除**（配对已消掉集号主效应 ⇒ 那个比值是错的）。"""
    _run(tmp_path, [
        (2, 60.0, 900.0, 1100.0, 1150.0, 300.0, 2000.0),
        (4, 70.0, 950.0, 1110.0, 1160.0, 400.0, 2100.0),
        (6, 80.0, 1000.0, 1120.0, 1170.0, 500.0, 2200.0),
    ])
    out = tmp_path / "r.json"
    code, _ = _run(tmp_path, [
        (2, 60.0, 900.0, 1100.0, 1150.0, 300.0, 2000.0),
        (4, 70.0, 950.0, 1110.0, 1160.0, 400.0, 2100.0),
        (6, 80.0, 1000.0, 1120.0, 1170.0, 500.0, 2200.0),
    ])
    assert code == "PASS_MULTI"
    src = SCRIPT.read_text(encoding="utf-8")
    # 不存在"用集间带当配对差分母"的比值字段
    for bad in ("band / med_rel", "med_rel / band", "band_over_effect",
                "effect_vs_band", "band_ratio"):
        assert bad not in src, f"出现了禁止的集间带/效应量比值：{bad}"


def test_band_recomputed_from_control_side(tmp_path):
    """集间带必须就地用对照侧自身各集重算（不跨机、不混口径）。"""
    d = tmp_path
    for ep, bg in ((2, 600.0), (4, 900.0), (6, 700.0)):
        _mk(d, "wB", ep, bg, 1150.0, 2000.0)
        _mk(d, "wA", ep, bg * 0.5, 1100.0, 500.0)
    outp = d / "r.json"
    r = subprocess.run(
        [sys.executable, str(SCRIPT),
         "--a-glob", f"{d}/*_wA_det_ep*.json",
         "--b-glob", f"{d}/*_wB_det_ep*.json",
         "--out", str(outp)],
        capture_output=True, text=True, cwd=str(ROOT))
    assert r.returncode == 0
    j = json.loads(outp.read_text(encoding="utf-8"))
    band = j["inter_episode_band"]
    assert band["n_eps_used"] == 3
    # (900-600)/median(600,700,900)=300/700
    assert abs(band["ctrl_gap_mean_rel_spread"] - 300.0 / 700.0) < 1e-9
    assert "对照侧自身" in band["source"]


def test_pipeline_and_rules_record_multiset_gate():
    pipe = (ROOT / "docs/PROJECT_PIPELINE.md").read_text(encoding="utf-8")
    rules = (ROOT / "docs/rules/EXECUTION_RULES.md").read_text(encoding="utf-8")
    assert "judge_window_multiset.py" in pipe, "管线须指向多集判决器"
    assert "多集" in rules, "执行规则须写明多集过门"


def test_viol_cap_override_for_route_internal_anchor(tmp_path, monkeypatch):
    """ADR-089 R3-fixed：--viol-cap 可把 5143 覆盖为路线内锚 19384，且默认零回归。

    场景：A 侧 viol=10000（>5143 但 <19384），3 对集全过其它判据。
      用默认 5143 ⇒ FAIL_MULTI；用 --viol-cap 19384 ⇒ PASS_MULTI。
    """
    for ep in (2, 4, 6):
        _mk(tmp_path, "wA", ep, 60.0, 1100.0, 10000.0)
        _mk(tmp_path, "wB", ep, 900.0, 1150.0, 2000.0)

    cmd_base = [sys.executable, str(SCRIPT),
                "--a-glob", f"{tmp_path}/*_wA_det_ep*.json",
                "--b-glob", f"{tmp_path}/*_wB_det_ep*.json"]

    out_default = tmp_path / "default.json"
    r1 = subprocess.run(cmd_base + ["--out", str(out_default)],
                        capture_output=True, text=True, cwd=str(ROOT))
    assert r1.returncode == 0
    j1 = json.loads(out_default.read_text(encoding="utf-8"))
    assert j1["thresholds"]["viol_cap"] == 5143.0
    assert "前置写死" in j1["thresholds"]["viol_cap_source"]
    assert j1["verdict"]["code"] == "FAIL_MULTI"

    out_override = tmp_path / "override.json"
    r2 = subprocess.run(cmd_base + ["--viol-cap", "19384", "--out", str(out_override)],
                        capture_output=True, text=True, cwd=str(ROOT))
    assert r2.returncode == 0
    j2 = json.loads(out_override.read_text(encoding="utf-8"))
    assert j2["thresholds"]["viol_cap"] == 19384.0
    assert "R3-fixed" in j2["thresholds"]["viol_cap_source"]
    assert j2["verdict"]["code"] == "PASS_MULTI"


def test_viol_cap_override_for_route_internal_anchor(tmp_path, monkeypatch):
    """ADR-089 R3-fixed：--viol-cap 可把 5143 覆盖为路线内锚 19384，且默认零回归。

    场景：A 侧 viol=10000（>5143 但 <19384），3 对集全过其它判据。
      用默认 5143 ⇒ FAIL_MULTI；用 --viol-cap 19384 ⇒ PASS_MULTI。
    """
    for ep in (2, 4, 6):
        _mk(tmp_path, "wA", ep, 60.0, 1100.0, 10000.0)
        _mk(tmp_path, "wB", ep, 900.0, 1150.0, 2000.0)

    cmd_base = [sys.executable, str(SCRIPT),
                "--a-glob", f"{tmp_path}/*_wA_det_ep*.json",
                "--b-glob", f"{tmp_path}/*_wB_det_ep*.json"]

    out_default = tmp_path / "default.json"
    r1 = subprocess.run(cmd_base + ["--out", str(out_default)],
                        capture_output=True, text=True, cwd=str(ROOT))
    assert r1.returncode == 0
    j1 = json.loads(out_default.read_text(encoding="utf-8"))
    assert j1["thresholds"]["viol_cap"] == 5143.0
    assert "前置写死" in j1["thresholds"]["viol_cap_source"]
    assert j1["verdict"]["code"] == "FAIL_MULTI"

    out_override = tmp_path / "override.json"
    r2 = subprocess.run(cmd_base + ["--viol-cap", "19384", "--out", str(out_override)],
                        capture_output=True, text=True, cwd=str(ROOT))
    assert r2.returncode == 0
    j2 = json.loads(out_override.read_text(encoding="utf-8"))
    assert j2["thresholds"]["viol_cap"] == 19384.0
    assert "R3-fixed" in j2["thresholds"]["viol_cap_source"]
    assert j2["verdict"]["code"] == "PASS_MULTI"
