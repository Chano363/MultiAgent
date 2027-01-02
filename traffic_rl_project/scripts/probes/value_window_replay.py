"""Current-build real-buffer update replay; run under the monitored coordinator."""
import argparse
import copy
import importlib.util
import json
import platform
import random
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.trainer.config_schema import parse_experiment_yaml  # noqa: E402
from src.trainer.early_stop_observer import EarlyStopObserver  # noqa: E402
from src.trainer.registry import _build_agents, _build_env  # noqa: E402
from src.trainer.stage1a_earlystop import sha256_file  # noqa: E402
from src.trainer.value_target_observer import ValueTargetObserver, digest  # noqa: E402


def restore(agent, capture):
    agent._restore_checkpoint(copy.deepcopy(capture['checkpoint']),
                              require_complete=True, require_signature=True)
    for key, value in capture['buffers'].items():
        setattr(agent, f'buffer_{key}', copy.deepcopy(value))


def main(args):
    args.out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    capture = torch.load(args.capture, map_location='cpu', weights_only=False)
    assert len(capture['trajectory_lengths']) == 4
    assert sum(capture['trajectory_lengths']) == len(capture['buffers']['states'])
    assert min(capture['trajectory_lengths']) >= 4
    params = {key: value for key, value in capture['algo_params'].items()
              if key not in ('fast_learning_rate', 'fast_entropy_coef')}
    params.update(capture['dimensions'])
    params['early_stop_coverage'] = 'last'
    spec = importlib.util.spec_from_file_location('src.algorithms._frozen_c', args.original)
    original = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(original)
    old = original.MAPPOAgent(**params)
    old.early_stop_observer = EarlyStopObserver('C', args.out / 'original_epochs.jsonl')
    restore(old, capture)
    old_metrics = old.update()
    old_state = digest(old._checkpoint_payload())
    old.early_stop_observer.close()
    selectors = {}
    results = {}
    for arm in ('C', 'V'):
        cfg = parse_experiment_yaml(args.root / arm / 'experiment.yaml')
        env = _build_env(cfg)  # construction only; archived input, no reset or step
        composite = _build_agents(env, cfg, 'cpu')
        agent = composite.slow
        assert composite.supply == 'rule' and composite.fast is None
        assert agent.early_stop_coverage == 'last'
        assert agent.value_target_allocation == (
            'legacy' if arm == 'C' else 'conserve_total')
        arm_out = args.out / arm
        arm_out.mkdir()
        observer = ValueTargetObserver(
            arm, arm_out / 'allocation_events.jsonl',
            args.out / 'C/allocation_events.jsonl' if arm == 'V' else None)
        agent.early_stop_observer = observer
        restore(agent, capture)
        for name, param in agent.policy.named_parameters():
            assert torch.equal(param, capture['checkpoint']['policy_state_dict'][name])
        # Actual current agent GAE before update, with RNG checked explicitly.
        states_before = digest((random.getstate(), np.random.get_state(), torch.get_rng_state()))
        rewards = np.asarray(agent.buffer_rewards)
        values = np.asarray(agent.buffer_values)
        dones = np.asarray(agent.buffer_dones)
        advantage, targets = agent.compute_gae(rewards, values, dones)
        states_after = digest((random.getstate(), np.random.get_state(), torch.get_rng_state()))
        assert states_before == states_after
        if arm == 'C':
            control_advantage, control_target = advantage.copy(), targets.copy()
        else:
            assert advantage.tobytes() == control_advantage.tobytes()
            assert (targets != control_target).any()
        metrics = agent.update()
        final_state = digest(agent._checkpoint_payload())
        observer.close()
        if arm == 'C':
            assert metrics == old_metrics and final_state == old_state
        selectors[arm] = {
            'config': cfg.algo_params['value_target_allocation'],
            'actual': agent.value_target_allocation, 'coverage': agent.early_stop_coverage,
            'rule': composite.supply, 'rng_unchanged_by_gae': True,
        }
        results[arm] = dict(metrics=metrics, state_sha256=final_state,
                            exercised_updates=observer.exercised_updates)
    assert results['V']['exercised_updates'] > 0
    assert results['V']['state_sha256'] != results['C']['state_sha256']
    paths = (
        'src/algorithms/mappo_agent.py', 'src/trainer/stage1a_earlystop.py',
        'src/trainer/stage1a_value.py', 'src/trainer/value_target_observer.py',
        'src/trainer/train_runner.py', 'src/trainer/registry.py',
        'src/trainer/config_schema.py', 'scripts/probes/value_window_replay.py',
    )
    report = dict(
        overall_pass=True, selectors=selectors, results=results,
        old_control_metrics=old_metrics, old_control_state_sha256=old_state,
        control_observation_numeric_neutral=True,
        common_first_input_verified=True, advantages_bitwise_equal=True,
        actual_candidate_fitting_used_in_optimizer=True,
        source_sha256={name: sha256_file(ROOT / name) for name in paths},
        capture_sha256=sha256_file(args.capture),
        original_sha256=sha256_file(args.original),
        trajectory_lengths=capture['trajectory_lengths'],
        machine=dict(host=platform.node(), python=sys.version, numpy=np.__version__,
                     torch=torch.__version__, torch_threads=torch.get_num_threads()),
        note='Archived real input update replay only, never a formal initialization')
    with (args.out / 'selector_verification.json').open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', type=Path, required=True)
    parser.add_argument('--original', type=Path, required=True)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    main(parser.parse_args())
