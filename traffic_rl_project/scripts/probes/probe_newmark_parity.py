"""Bitwise parity probe: Numba Newmark kernel vs the NumPy reference path.

Diagnostic only. Builds two identical environments from the observer test
configuration, steps both with the same zero action, and reports the first
mechanical substep where the two paths diverge, with exact bit-level diffs.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.environments.train_fleet_env import TrainFleetEnv  # noqa: E402
from src.train_dynamics import train as train_module  # noqa: E402

FIELDS = ('pos', 'vel', '_acc0')


def snapshot(dyn):
    return {k: getattr(dyn, k).copy() for k in FIELDS}


def compare(a, b):
    return {k: {'equal': bool(np.array_equal(a[k], b[k])),
                'max_abs_diff': float(np.max(np.abs(a[k] - b[k])))}
            for k in a}


def run_env(cfg, numpy_path):
    env = TrainFleetEnv(cfg)
    actions = np.zeros((env.num_agents, 2))
    env.reset(seed=0, options={'speed': 70 / 3.6})
    dyn = env.trains[0].dynamics
    records = []
    original = dyn._step_newmark

    def observed(control, dt, max_iter=None, tol=None):
        original(control, dt, max_iter=max_iter, tol=tol)
        records.append(snapshot(dyn))

    dyn._step_newmark = observed
    train_module._NEWMARK_NUMPY = numpy_path
    env.step(actions)
    dyn._step_newmark = original
    env.close()
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=None)
    ns = parser.parse_args()
    cfg = yaml.safe_load(Path('configs/experiments/single_10kt108_coupler_rulecal.yaml')
                         .read_text(encoding='utf-8'))['env_cfg']
    cfg.update(eval_mode=True, start_randomization={'enabled': False})
    cfg['grade_profile'] = 'long_downhill'
    numpy_records = run_env(cfg, True)
    kernel_records = run_env(cfg, False)
    first_diff = None
    for i, (a, b) in enumerate(zip(numpy_records, kernel_records)):
        diff = compare(a, b)
        if not all(v['equal'] for v in diff.values()):
            first_diff = {'substep': i, 'diff': diff}
            break
    summary = {
        'substeps': len(numpy_records),
        'first_diff': first_diff,
        'final_equal': compare(numpy_records[-1], kernel_records[-1]),
    }
    print(json.dumps(summary, indent=2))
    if ns.out:
        ns.out.parent.mkdir(parents=True, exist_ok=True)
        ns.out.write_text(json.dumps(summary, indent=2), encoding='utf8')


if __name__ == '__main__':
    main()
