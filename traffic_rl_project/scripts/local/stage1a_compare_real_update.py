"""Compare the pre-change and C implementations on one captured real update."""

import argparse
import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.algorithms.mappo_agent import MAPPOAgent  # noqa: E402
from src.trainer.early_stop_observer import EarlyStopObserver, _digest_value  # noqa: E402


def digest(value):
    state = hashlib.sha256()
    _digest_value(state, value)
    return state.hexdigest()


def build_agent(cls, capture, coverage=None):
    params = {
        key: value for key, value in capture['algo_params'].items()
        if key not in ('fast_learning_rate', 'fast_entropy_coef', 'early_stop_coverage')
    }
    params.update(capture['dimensions'])
    if coverage is not None:
        params['early_stop_coverage'] = coverage
    return cls(**params)


def run_update(agent, capture):
    agent._restore_checkpoint(copy.deepcopy(capture['checkpoint']),
                              require_complete=True, require_signature=True)
    for name, data in capture['buffers'].items():
        setattr(agent, f'buffer_{name}', copy.deepcopy(data))
    metrics = agent.update()
    return metrics, digest(agent._checkpoint_payload())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--capture', type=Path, required=True)
    parser.add_argument('--original-module', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    capture = torch.load(args.capture, map_location='cpu', weights_only=False)
    if len(capture['trajectory_lengths']) != 4 or min(capture['trajectory_lengths']) <= 0:
        raise RuntimeError('capture does not contain four real trajectories')
    if sum(capture['trajectory_lengths']) != len(capture['buffers']['states']):
        raise RuntimeError('captured trajectory lengths do not match slow buffer')
    spec = importlib.util.spec_from_file_location(
        'src.algorithms._stage1a_original', args.original_module)
    original = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(original)
    baseline = build_agent(original.MAPPOAgent, capture)
    candidate = build_agent(MAPPOAgent, capture, 'last')
    candidate.early_stop_observer = EarlyStopObserver('C', args.output_dir / 'epochs.jsonl')
    old_metrics, old_state = run_update(baseline, capture)
    new_metrics, new_state = run_update(candidate, capture)
    candidate.early_stop_observer.close()
    result = {
        'status': 'PASS' if old_metrics == new_metrics and old_state == new_state else 'FAIL',
        'trajectory_lengths': capture['trajectory_lengths'],
        'old_metrics': old_metrics, 'new_metrics': new_metrics,
        'old_state_sha256': old_state, 'new_state_sha256': new_state,
        'capture_sha256': hashlib.sha256(args.capture.read_bytes()).hexdigest(),
        'original_sha256': hashlib.sha256(args.original_module.read_bytes()).hexdigest(),
        'implementation_sha256': {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                'src/algorithms/mappo_agent.py', 'src/algorithms/early_stop_coverage.py',
                'src/trainer/early_stop_observer.py', 'src/trainer/train_runner.py',
                'scripts/local/stage1a_compare_real_update.py')
        },
    }
    (args.output_dir / 'comparison.json').write_text(
        json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(result, allow_nan=False))
    if result['status'] != 'PASS':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
