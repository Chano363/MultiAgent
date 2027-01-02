"""Verify the real selector/GAE path on read-only archived C buffers.

No environment reset/step, forward/backward, optimizer update or task creation.
Output directory must be fresh; failures preserve partial evidence.
"""
import argparse
import ast
import copy
import hashlib
import json
import os
import pickle
import platform
import random
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from src.algorithms.mappo_agent import MAPPOAgent  # noqa: E402
from src.environments.train_fleet_env import TrainFleetEnv  # noqa: E402
from src.trainer.config_schema import parse_experiment_yaml  # noqa: E402
from src.trainer.registry import _build_agents, _build_env  # noqa: E402

TAG = 'stage1a_earlystop_s2_20261228_195324'
RUNTIME = PROJECT / f'outputs/logs/review/{TAG}/runtime'
CK = RUNTIME / f'outputs/checkpoints/formation_10kt_1plus108/{TAG}/C'
RECORDS = RUNTIME / f'outputs/results/formation_10kt_1plus108/{TAG}/C/decisions'
BASIS = PROJECT / 'outputs/logs/review/stage1a_value_target_basis_20261229_01'


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def rng():
    return {
        'python': hashlib.sha256(pickle.dumps(random.getstate())).hexdigest(),
        'numpy': hashlib.sha256(pickle.dumps(np.random.get_state())).hexdigest(),
        'torch_cpu': hashlib.sha256(torch.get_rng_state().numpy().tobytes()).hexdigest(),
    }


def same(left, right):
    np.testing.assert_array_equal(left, right)
    assert left.dtype == right.dtype and left.shape == right.shape
    assert left.tobytes(order='C') == right.tobytes(order='C')


def mass(base, target, expected):
    k = 2 * base.size + 8
    eps = np.finfo(np.float64).eps
    assert k * eps < 1
    bound = k * eps / (1 - k * eps) * (
        np.abs(base).ravel().sum(dtype=np.float64)
        + np.abs(target).ravel().sum(dtype=np.float64) + abs(expected))
    actual = (target - base).ravel().sum(dtype=np.float64)
    residual = float(actual - expected)
    assert abs(residual) <= bound, (residual, bound)
    return dict(expected=float(expected), actual=float(actual),
                residual=residual, rounding_bound=float(bound))


def forbidden(*args, **kwargs):
    raise AssertionError('stateful execution is not authorized')


def write(out, name, value):
    with (out / name).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def main(out):
    out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    # Freeze all previously audited inputs and current numeric source files.
    prior_inputs = json.loads((BASIS / 'quantization_inputs.json').read_text())['before']
    prior_inputs.update(json.loads((BASIS / 'inputs_before.json').read_text()))
    protected = {p.replace('\\', '/'): h for p, h in prior_inputs.items()}
    assert all(sha(PROJECT / p) == h for p, h in protected.items())
    build = {
        str(p.relative_to(PROJECT)): sha(p)
        for root in ('src', 'configs')
        for p in sorted((PROJECT / root).rglob('*'))
        if p.is_file() and p.suffix in ('.py', '.yaml', '.yml')
    }
    build['scripts/probes/value_target_allocation_offline.py'] = sha(Path(__file__))
    build['tests/test_value_target_allocation.py'] = sha(
        PROJECT / 'tests/test_value_target_allocation.py')
    build_digest = hashlib.sha256(
        json.dumps(build, sort_keys=True).encode()).hexdigest()
    write(out, 'build_manifest.json', dict(files=build, sha256=build_digest))
    write(out, 'inputs_before.json', protected)
    arms = {}
    composites = {}
    selectors = {}
    for name, selector in (('default', None), ('control', 'legacy'),
                           ('candidate', 'conserve_total')):
        overrides = [] if selector is None else [
            f'algo_params.value_target_allocation={selector}']
        cfg = parse_experiment_yaml(CK / 'experiment.yaml', overrides)
        # Construct the actual environment only for registry geometry/config.
        # Its reset and step entry points remain forbidden throughout the probe.
        env = _build_env(cfg)
        composite = _build_agents(env, cfg, 'cpu')
        composites[name] = composite
        arms[name] = composite.slow
        selectors[name] = dict(
            parser_value=cfg.algo_params.get('value_target_allocation', '<omitted>'),
            actual_attribute=composite.slow.value_target_allocation,
            supply=composite.supply, fast_agent_absent=composite.fast is None,
            num_heads=composite.slow.num_drones, obs_dim=env.obs_dim,
            act_dim=env.act_dim, early_stop=composite.slow.early_stop_coverage)
        assert composite.fast is None and composite.supply == 'rule'
        assert composite.slow.early_stop_coverage == 'last'
        composite.slow.trace_update = {}
        del env
    assert [a.value_target_allocation for a in arms.values()] == [
        'legacy', 'legacy', 'conserve_total']
    try:
        parse_experiment_yaml(CK / 'experiment.yaml', [
            'algo_params.value_target_allocation=invalid'])
    except ValueError:
        invalid_rejected = True
    else:
        raise AssertionError('invalid selector accepted')

    # Actual frozen BC is read-only; verify compatibility without a rollout.
    bc_path = CK / 'bc_warmstart.pt'
    bc = torch.load(bc_path, map_location='cpu', weights_only=False)
    for a in composites.values():
        a._validate_checkpoint(bc, weights_only=True)
    rows = []
    changed_total = 0
    for ep in range(1, 21):
        parts = []
        for worker in range(4):
            with np.load(RECORDS / f'ep{ep:02d}/worker{worker}.npz',
                         allow_pickle=False) as z:
                data = {k: z[k] for k in (
                    'reward', 'value', 'done', 'gae_raw', 'advantage', 'target')}
            assert data['done'][-1] and not data['done'][:-1].any()
            assert all(np.isfinite(v).all() for v in data.values())
            parts.append(data)
        data = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
        original = {k: v.copy() for k, v in data.items()}
        outputs = {}
        rng_checks = {}
        for name, a in arms.items():
            before = rng()
            advantage, target = a.compute_gae(data['reward'], data['value'], data['done'])
            after = rng()
            assert before == after
            rng_checks[name] = dict(before=before, after=after, unchanged=True)
            same(advantage, data['advantage'])
            same(a.trace_update['gae_raw'], data['gae_raw'])
            outputs[name] = target
        for k in data:
            same(original[k], data[k])
        for name in ('default', 'control'):
            same(outputs[name], data['target'])
        base = np.clip(data['gae_raw'] + data['value'], -200000, 200000)
        lengths = [len(p['done']) for p in parts]
        assert all(n >= 4 for n in lengths)
        offsets = np.r_[0, np.cumsum(lengths)]
        totals = np.array([base[s:e].sum() for s, e in zip(offsets[:-1], offsets[1:])])
        q = float(np.quantile(totals, .02))
        segments, expected_parts = [], []
        expected_total = {'control': 0., 'candidate': 0.}
        for worker, (s, e) in enumerate(zip(offsets[:-1], offsets[1:])):
            delta = max(q - float(totals[worker]), 0.)
            expected = base[s:e] + delta / ((e - s) * base.shape[1])
            expected_parts.append(expected)
            same(outputs['candidate'][s:e], expected)
            if delta == 0:
                same(outputs['candidate'][s:e], outputs['control'][s:e])
            masses = {}
            for name, multiplier in (('control', base.shape[1]), ('candidate', 1)):
                expected_total[name] += multiplier * delta
                masses[name] = mass(base[s:e], outputs[name][s:e], multiplier * delta)
            changed = int(np.count_nonzero(
                outputs['control'][s:e] != outputs['candidate'][s:e]))
            changed_total += changed
            segments.append(dict(worker=worker, length=int(e - s), delta=delta,
                                 trigger=bool(delta > 0), changed_elements=changed,
                                 mass=masses))
        same(outputs['candidate'], np.concatenate(expected_parts))
        buffer_mass = {
            name: mass(base, outputs[name], expected_total[name])
            for name in expected_total
        }
        # Reproduce archived control normalization, and candidate counterfactual
        # from the SAME archived prior; never a candidate training observation.
        previous = bc if ep == 1 else torch.load(
            CK / f'mappo_fleet_ep{ep - 1}_dec_ad2_cp_seed2.pt',
            map_location='cpu', weights_only=False)
        current = torch.load(CK / f'mappo_fleet_ep{ep}_dec_ad2_cp_seed2.pt',
                             map_location='cpu', weights_only=False)
        fitting = {}
        norms = {}
        for name in ('control', 'candidate'):
            norm = copy.deepcopy(arms[name].value_norm)
            norm.mean = previous['value_norm_mean']
            norm.std = previous['value_norm_std']
            norm.count = previous['value_norm_count']
            norm.update(outputs[name])
            normalized = norm.normalize(outputs[name])
            assert outputs[name].dtype == normalized.dtype == np.float64
            fitting[name] = torch.FloatTensor(normalized).numpy()
            norms[name] = dict(mean=float(norm.mean), std=float(norm.std),
                               count=float(norm.count))
            if name == 'control':
                for key, value in norms[name].items():
                    assert abs(value - float(current[f'value_norm_{key}'])) <= 1e-9
        triggered = np.concatenate([
            np.full((n, base.shape[1]), segment['trigger'], dtype=bool)
            for n, segment in zip(lengths, segments)])
        cast_changed = fitting['control'] != fitting['candidate']
        rows.append(dict(
            episode=ep, rollout_count=4, done_segment_count=int(data['done'].sum()),
            eligible_segment_count=4, segments=segments, buffer_mass=buffer_mass,
            rng=rng_checks, normalized_cast_changed=int(np.count_nonzero(cast_changed)),
            cast_triggered_changed=int(np.count_nonzero(cast_changed & triggered)),
            cast_triggered_elements=int(triggered.sum()),
            cast_untriggered_changed=int(np.count_nonzero(cast_changed & ~triggered)),
            cast_untriggered_elements=int((~triggered).sum()),
            normalizers=norms, raw_dtype=str(base.dtype), fitting_dtype='float32'))
    assert changed_total > 0

    # Metric coefficient, field names and index mapping on the implementation build.
    metric_sources = ('src/environments/train_fleet_env.py',
                      'src/trainer/reward_pilot.py',
                      'scripts/probes/paired_reward_collector.py')
    comparisons = {}
    for rel in metric_sources:
        current = PROJECT / rel
        frozen = RUNTIME / rel
        assert current.read_text(encoding='utf-8') == frozen.read_text(encoding='utf-8')
        comparisons[rel] = dict(current_sha256=sha(current), frozen_sha256=sha(frozen),
                                normalized_text_identical=True)
    from src.environments.train_fleet_env import GAP_EFF_MARGIN
    assert GAP_EFF_MARGIN == 1.1
    source = (PROJECT / metric_sources[1]).read_text(encoding='utf-8')
    for text in ('valid = np.isfinite(safe)', "z['gap_air'], z['safe_gap_m']",
                 'gap - GAP_EFF_MARGIN * safe',
                 'pair_missing_steps=(~valid).sum(axis=0).tolist()',
                 'pair_mae_m=(np.abs(err).sum(axis=0) / valid.sum(axis=0)).tolist()'):
        assert text in source
    capture = (PROJECT / metric_sources[2]).read_text(encoding='utf-8')
    for text in ('for i in range(1, self.env.num_trains):',
                 'self.env.trains[i - 1].dynamics.pos[-1]',
                 'self.env.trains[i].dynamics.pos[0]'):
        assert text in capture
    # The mathematical body and all other methods stay identical to frozen C.
    old = ast.parse((RUNTIME / 'src/algorithms/mappo_agent.py').read_text(encoding='utf-8'))
    new = ast.parse((PROJECT / 'src/algorithms/mappo_agent.py').read_text(encoding='utf-8'))
    def methods(tree):
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef)
                   and n.name == 'MAPPOAgent')
        return {n.name: ast.dump(n, include_attributes=False) for n in cls.body
                if isinstance(n, ast.FunctionDef)}
    old_methods, new_methods = methods(old), methods(new)
    changed_methods = [k for k in old_methods if old_methods[k] != new_methods[k]]
    assert sorted(changed_methods) == ['__init__', '_winsorize_by_traj']
    for rel in ('src/trainer/dual_rate.py', 'src/trainer/registry.py',
                'src/evaluation/evaluate_decompose.py'):
        assert (PROJECT / rel).read_text(encoding='utf-8') == (
            RUNTIME / rel).read_text(encoding='utf-8')
    after = {p: sha(PROJECT / p) for p in protected}
    assert after == protected
    assert all(sha(PROJECT / p) == h for p, h in build.items())
    write(out, 'inputs_after.json', after)
    report = dict(
        status='OFFLINE_IMPLEMENTATION_PASS_NOT_TRAINING_AUTHORIZATION',
        build_sha256=build_digest, startup_selectors=selectors,
        invalid_selector_rejected_before_construction=invalid_rejected,
        source_inputs_unchanged=True, protected_input_count=len(protected),
        archived_episodes=20, archived_trajectories=80, raw_changed_elements=changed_total,
        target_advantage_and_rng_bitwise_checks_pass=True,
        per_segment_and_buffer_mass_checks_pass=True,
        normalization_scope='Same archived control prior/batch; counterfactual, not training',
        pair_metric=dict(margin=GAP_EFF_MARGIN, sources=comparisons,
                         pair0='lead-middle', pair1='middle-tail'),
        unchanged_methods_except=changed_methods,
        bc=dict(path=str(bc_path.relative_to(PROJECT)), sha256=sha(bc_path),
                validation='Real agent weights-only checkpoint schema; no rollout'),
        machine=dict(host=platform.node(), platform=platform.platform(),
                     python=sys.version, numpy=np.__version__, torch=torch.__version__,
                     torch_threads=torch.get_num_threads(),
                     torch_interop_threads=torch.get_num_interop_threads(),
                     omp=os.getenv('OMP_NUM_THREADS'), mkl=os.getenv('MKL_NUM_THREADS')),
        forbidden_operations=dict(environment_reset=0, environment_step=0,
                                  optimizer_step=0, task_registration=0),
        pending='Independent implementation acceptance and separately authorized applicable '
                'BC/evaluator machine preflight, monitor verification and formal launch',
        episodes=rows)
    write(out, 'runtime_selector_verification.json', report)
    print(json.dumps({k: report[k] for k in (
        'status', 'build_sha256', 'archived_trajectories', 'raw_changed_elements',
        'protected_input_count')}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with patch.object(TrainFleetEnv, 'step', forbidden), \
            patch.object(TrainFleetEnv, 'reset', forbidden), \
            patch.object(MAPPOAgent, 'update', forbidden), \
            patch.object(torch.optim.Adam, 'step', forbidden):
        main(args.output)
