"""评估入口剖面口径解析契约（2026-11-28 P1 留出段事故的机器守卫）。

事故：`evaluate_decompose.py` 的 `--grade` 默认值恒为训练剖面，`make_env` 又无条件
`cfg['grade_profile'] = args.grade` ⇒ YAML 明写留出段 `shuozhou_k149_k199` 也被静默
覆盖成训练段；metadata.eval_args.grade 记的是 CLI 值，看似自洽，掩盖了"留出段评估跑在
训练段上"（5 集 peak 与训练段 5 集逐位相同）。

守卫：`resolve_grade_profile` 的取值优先级必须是
   命令行 --grade  >  实验 YAML env_cfg.grade_profile  >  遗留默认（并打 WARN）
且解析后回写 args.grade（metadata 与实际 env 同源）。
"""
import argparse

from src.evaluation.evaluate_decompose import (
    GRADE_PROFILE_FALLBACK,
    resolve_grade_profile,
)


def _args(**kw):
    base = dict(grade=None, experiment=None)
    base.update(kw)
    return argparse.Namespace(**base)


def test_experiment_yaml_profile_wins_over_legacy_default():
    args = _args(experiment='configs/experiments/_probe_p1holdout_20261128.yaml')
    resolve_grade_profile(args)
    assert args.grade == 'shuozhou_k149_k199'


def test_explicit_cli_grade_wins_over_experiment_yaml():
    args = _args(grade='profile_long_downhill',
                 experiment='configs/experiments/_probe_p1holdout_20261128.yaml')
    resolve_grade_profile(args)
    assert args.grade == 'profile_long_downhill'


def test_legacy_fallback_without_experiment(capsys):
    args = _args()
    resolve_grade_profile(args)
    assert args.grade == GRADE_PROFILE_FALLBACK
    assert 'WARN' in capsys.readouterr().out


def test_effective_grade_printed_for_runtime_evidence(capsys):
    """ADR-077：机制生效须有运行时证据 —— make_env 必须打印实际加载的剖面。"""
    from src.evaluation.evaluate_decompose import _report_effective_grade

    _report_effective_grade({'grade_profile': 'shuozhou_k149_k199', 'route_end_m': 49935.94})
    out = capsys.readouterr().out
    assert 'shuozhou_k149_k199' in out
    assert '坡段 41' in out
