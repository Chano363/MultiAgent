"""守卫：第 12 投（干预面③ 第一段）两份配置的差异面必须恰好 1 个键。

【为什么需要这个守卫】
第 12 投是**受控干预实验**：干预侧 vs 同机同协议对照侧，唯一差别必须是
奖励面间距项的衰减尺度 `gap_eff_scale_m`。若差异面被意外扩大（多改了别的键），
A/B 差值就不再能归因到这一个机制 ⇒ 实验白跑且结论会被污染。

⚠️ 本守卫锁的是**配置文件的差异面**（静态、零成本）；
运行时生效另有 `scripts/check_env_cfg_effectiveness.py`（死配置守卫）负责。

【零回归要求】
对照侧必须**零差异继承**第 9 投基线配置（不设 `gap_eff_scale_m`）⇒ env 取
默认值 150.0 = 原硬编码常量 ⇒ 行为逐位不变。
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CFG_DIR = ROOT / "configs" / "experiments"

BASE = "formation_ed_ab_3train_1plus108_nincrgatecaprel.yaml"
INTERVENTION = "formation_ed_ab_3train_1plus108_nincrgatecaprel_gapscale600.yaml"
CONTROL = "formation_ed_ab_3train_1plus108_nincrgatecaprel_gapscale600_ctrl.yaml"


def _load(name: str) -> dict:
    return yaml.safe_load((CFG_DIR / name).read_text(encoding="utf-8"))


def _diff(a: dict, b: dict) -> dict:
    return {k: (a.get(k), b.get(k)) for k in set(a) | set(b) if a.get(k) != b.get(k)}


def test_three_configs_exist():
    for n in (BASE, INTERVENTION, CONTROL):
        assert (CFG_DIR / n).is_file(), f"缺配置：{n}"


def test_intervention_side_diff_is_exactly_two_keys():
    """干预侧相对第 9 投基线的 env_cfg 差异面必须恰好 2 键 = 两段式。

    ⚠️ 2026-11-21 更新：owner 决定「两段都做完再开一个窗口」⇒ 差异面由 1 键变 2 键
    （第一段 `gap_eff_scale_m` + 第二段 `gap_spread_w`）。
    ⚠️ **两段合到一个窗口的代价必须写明**：若窗口失败，**无法区分是哪一段导致**；
    归因只能靠训练期奖励分量落盘（`train_reward_terms_*.csv` 里的 `gap_eff` /
    `gap_spread` 两列）判断各段是否在起作用 ⇒ **落盘通道必须在位**（见
    `tests/test_adr085_w12_precondition.py::test_spread_term_is_logged`）。
    """
    d = _diff(_load(BASE)["env_cfg"], _load(INTERVENTION)["env_cfg"])
    assert set(d) == {"gap_eff_scale_m", "gap_spread_w"}, (
        f"干预侧差异面必须恰好是 {{gap_eff_scale_m, gap_spread_w}}，实际={d}"
        "（多改键 ⇒ A/B 差值无法归因到这两段机制）"
    )
    assert float(d["gap_eff_scale_m"][1]) == 600.0, (
        f"第一段尺度应为 600.0（§19.68 标定值），实际={d['gap_eff_scale_m'][1]}"
    )
    assert float(d["gap_spread_w"][1]) == 0.5, (
        f"第二段权重应为 0.5（两段式标定：可选 [0.1,0.3,0.5]，取不喧宾夺主上限内最大者），"
        f"实际={d['gap_spread_w'][1]}"
    )
    assert d["gap_eff_scale_m"][0] is None and d["gap_spread_w"][0] is None, (
        "基线不应显式写这两个键（须走默认值）")


def test_control_side_is_zero_diff_from_baseline():
    """对照侧必须与第 9 投基线**零差异**（不设该键 ⇒ 走默认 150 ⇒ 逐位不变）。"""
    d = _diff(_load(BASE)["env_cfg"], _load(CONTROL)["env_cfg"])
    assert not d, f"对照侧必须零差异继承第 9 投基线，实际差异={d}"


def test_only_directories_and_name_differ_outside_env_cfg():
    """除 env_cfg / dirs / name 外，两侧与基线必须完全一致。"""
    base = _load(BASE)
    for n in (INTERVENTION, CONTROL):
        d = _diff(
            {k: v for k, v in base.items() if k not in ("env_cfg", "dirs", "name")},
            {k: v for k, v in _load(n).items() if k not in ("env_cfg", "dirs", "name")},
        )
        assert not d, f"{n} 在 env_cfg/dirs/name 之外还有差异：{d}"


def _run_tags(n: str) -> dict:
    """取三目录各自的 run_tag（末段之前的那个路径段）。

    ⚠️ 红线 4 的准确语义 = "**三个输出目录必须一起换**到同一个新 run_tag"
    （三者共享同一 tag），**不是**"三个路径的末段字符串相同"。
    云端 bootstrap（`scripts/cloud/instance_bootstrap.sh:29-31`）的实际形态是
    `checkpoints/<tag>` / `results/<tag>` / `figures/<tag>`（末段相同），
    而第 9 投基线配置的形态是 `checkpoints/<tag>/seed0` / `.../results` /
    `.../figures`（末段不同、tag 相同）⇒ 两种形态都是"同换同一个 tag"，
    **红线不要求末段一致**。本守卫按 tag（共享段）判定，并额外要求
    **干预侧/对照侧彼此不同、且都不同于基线**。
    """
    dirs = _load(n)["dirs"]
    out = {}
    for key in ("checkpoint_dir", "results_dir", "figures_dir"):
        assert key in dirs, f"{n} 缺目录键 {key}"
        parts = [p for p in dirs[key].split("/") if p]
        assert "formation_10kt_1plus108" in parts, f"{n}/{key} 未落在编组目录下：{dirs[key]}"
        idx = parts.index("formation_10kt_1plus108")
        # tag = 编组目录之后的第一段（可能还有 seed0 之类的第二段）
        assert len(parts) > idx + 1, f"{n}/{key} 未指定 run_tag：{dirs[key]}"
        out[key] = parts[idx + 1]
    assert len(set(out.values())) == 1, f"{n} 三目录未共享同一 run_tag：{out}"
    return out


def test_three_output_dirs_switch_together_and_differ_between_sides():
    """三目录必须一起换到同一个新 run_tag（红线 4），且两侧彼此不同、都不覆盖基线。"""
    tags = {}
    for label, n in (("base", BASE), ("inter", INTERVENTION), ("ctrl", CONTROL)):
        d = _run_tags(n)
        tags[label] = set(d.values()).pop()
    assert tags["inter"] != tags["ctrl"], "干预侧与对照侧 run_tag 不得相同（否则互相覆写）"
    assert tags["inter"] != tags["base"] and tags["ctrl"] != tags["base"], (
        "两侧都不得沿用基线 run_tag（会覆写第 9 投历史产物，红线 4）"
    )


def test_dirs_match_cloud_bootstrap_shape():
    """两份新配置的目录形态必须与云端 bootstrap 的 CLI 覆盖形态一致。

    bootstrap（`instance_bootstrap.sh:29-31` + `:81-84`）用
    `--checkpoint_dir $BASE/checkpoints/.../$RUN_ID`、
    `--results_dir $BASE/results/.../$RUN_ID`、
    `--override dirs.figures_dir=$BASE/figures/.../$RUN_ID`
    ⇒ **CLI 覆盖会盖掉 YAML 里的 dirs** ⇒ 配置里的 dirs 必须与之一致，
    否则就是"配置声明 ≠ 运行时生效"（ADR-077 形态）。
    """
    for n in (INTERVENTION, CONTROL):
        dirs = _load(n)["dirs"]
        assert dirs["checkpoint_dir"].startswith("outputs/checkpoints/formation_10kt_1plus108/"), (
            f"{n} checkpoint_dir 形态与 bootstrap 不一致：{dirs['checkpoint_dir']}")
        assert dirs["results_dir"].startswith("outputs/results/formation_10kt_1plus108/"), (
            f"{n} results_dir 形态与 bootstrap 不一致：{dirs['results_dir']}")
        assert dirs["figures_dir"].startswith("outputs/figures/formation_10kt_1plus108/"), (
            f"{n} figures_dir 形态与 bootstrap 不一致：{dirs['figures_dir']}")


def test_both_configs_carry_the_unapproved_banner():
    """两份配置都必须带「待批复不得使用」标记，避免被误当成已批准配置开窗。"""
    for n in (INTERVENTION, CONTROL):
        head = (CFG_DIR / n).read_text(encoding="utf-8")[:1200]
        assert "待红线 1" in head or "待批复" in head, f"{n} 缺少待批复标记"


if __name__ == "__main__":
    sys.exit(0)
