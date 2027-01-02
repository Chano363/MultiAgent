"""D2b 探针：逐分量奖励归因（ADR-116）。

固定残差走 N 步，逐步累加 env._last_reward_terms，输出每步均值与列距误差均值。
只读诊断：不改 env/控制器/训练代码。

用法：
    python scripts/probes/d2b_reward_terms_probe.py --force-residual 0,0 \
        --max_steps 3000 --out outputs/results/diag_20261213/d2b_terms_base.json
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.evaluation.evaluate_decompose import make_env  # noqa: E402


def build_env_args(ns):
    from src.trainer.config_schema import parse_experiment_yaml
    a = argparse.Namespace()
    a.num_trains = 3
    a.experiment = ns.experiment
    a.grade = parse_experiment_yaml(ns.experiment).env_cfg.get('grade_profile')
    a.max_steps = ns.max_steps
    a.target_speed = None
    a.formation_relative_speed_obs = False
    a.mask_lever = 'none'
    a.hetero = False
    a.hetero_seed = 0
    a.ed_lower_clip = 0.0
    a.record_ed_audit = False
    a.init_speed_kmh = ns.init_speed_kmh
    a.random_init_speed = False
    a.decision_interval = 10
    return a


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--experiment', required=True)
    ap.add_argument('--force-residual', required=True, help='"ed,ab"，广播到三列')
    ap.add_argument('--max_steps', type=int, default=3000)
    ap.add_argument('--init_speed_kmh', type=float, default=60.0)
    ap.add_argument('--out', required=True)
    ns = ap.parse_args()

    ed, ab = [float(x) for x in ns.force_residual.split(',')]
    env = make_env('decompose', build_env_args(ns))
    env.reset(options={'speed': ns.init_speed_kmh / 3.6})
    act = np.tile(np.array([[ed, ab]], dtype=np.float32), (env.num_agents, 1))

    acc = {}
    gap_errs = []
    for step in range(ns.max_steps):
        obs, r, term, trunc, info = env.step(act)
        terms = getattr(env, '_last_reward_terms', None) or {}
        for k, v in terms.items():
            v = float(np.mean(v)) if np.ndim(v) else float(v)
            acc.setdefault(k, []).append(v)
        ctx = env.get_formation_context()
        errs = [abs(c['gap_error_m']) for c in ctx if c.get('gap_error_m') is not None]
        if errs:
            gap_errs.append(float(np.mean(errs)))
        if term or trunc:
            break

    out = {
        'force_residual': ns.force_residual,
        'steps': step + 1,
        'gap_err_mean_abs_m': float(np.mean(gap_errs)) if gap_errs else None,
        'terms_per_step': {k: float(np.mean(v)) for k, v in acc.items()},
        'reward_per_step': float(sum(np.mean(v) for k, v in acc.items() if k != 'total')),
    }
    p = Path(ns.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding='utf8')
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
