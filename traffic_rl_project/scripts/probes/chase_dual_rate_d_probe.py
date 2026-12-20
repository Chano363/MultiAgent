"""D1-D3 supplementary local probes for ADR-132 dual-rate fast chase.

Revised for the acceptance checklist:
  D1: derive config from archived H1 experiment.yaml; record diff, hashes,
      runtime H1/handoff/fast-supply/obs/speed-band readback; cover real
      learned callback and rule provider; label scripted injection separately;
      record caller-supplied approval basis (no hardcoded approval); fail fast
      before D2/D3 when prechecks, process check or conflict fails.
  D2: default vs explicit-off comparison plus an independent old-path fixture
      (env wrapper from git HEAD 83b2b53) using the same current physics,
      same config and fixed actions; strict comparator rejects missing keys,
      empty arrays, shape mismatch, non-finite values and None; raw arrays and
      first differences are stored in the evidence directory.
  D3: H1 fork probes at one follower-column control point at a time with a
      fixed prefix (initial state, seeds, slow actions, requests).  Verifies
      prefix state/observation/controller-history equality, then open/amplitude/
      revoke/protection-override/tail-cancel layers; records raw requests,
      decoded bounds, controller/env instructions, safety corrections, physics
      input (`actual_loco_ed`) and raw N arrays for tractive/electric/air/coupler
      forces with paired differences.  Scripted injection, real fast-network
      callback and rule-provider events are reported separately with source.

No training, no full-route evaluation, no BC fitting and no cloud are used.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import torch
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.algorithms.fast_chase_agent import (  # noqa: E402
    FAST_CHASE_OBS_DIM, FAST_CHASE_OBS_FIELDS, FastChaseAgent,
)
from src.algorithms.mappo_agent import MAPPOAgent  # noqa: E402
from src.environments.train_fleet_env import TrainFleetEnv  # noqa: E402
from src.trainer import parallel_rollout  # noqa: E402
from src.trainer.config_schema import ExperimentConfig, parse_experiment_yaml  # noqa: E402
from src.trainer.dual_rate import (  # noqa: E402
    DualRateFleetAgent, DualRateFleetInteraction, LearnedFastProvider,
    RuleFastProvider,
)
from src.trainer.specs.fast_chase_spec import expert_label_from_detail  # noqa: E402

H1_YAML = (ROOT / 'outputs' / 'checkpoints' / 'formation_10kt_1plus108' /
           'handoff_traction_s2_20261218_100404' / 'H1' / 'experiment.yaml')
H1_YAML_SHA256 = '591b58ec982694a95a4f33456e6e5c7cf3939db2b8a7c74453a963b650bdda4b'
MAIN_YAML = ROOT / 'configs' / 'experiments' / 'formation_ed_ab_3train_1plus108.yaml'
LEGACY_COMMIT = '83b2b53eb754cd7091a7b5fd9cd097f4b3bd6454'
LEGACY_ENV_SHA256 = 'e1494e63ca97425ab96ceca9f0cb8350c6a4605711731c8397f0838b339306df'
LEGACY_ENV_REPO_PATH = 'traffic_rl_project/src/environments/train_fleet_env.py'
CONSIST_SHAPES = {
    '10kt_1plus108': {'vehicles': 109, 'couplers': 108, 'locos': 1},
    '10kt_1plus0': {'vehicles': 101, 'couplers': 100, 'locos': 1},
    '10kt_1plus1': {'vehicles': 96, 'couplers': 95, 'locos': 2},
    'default': {'vehicles': 4, 'couplers': 3, 'locos': 1},
}
REQUIRED_D3_SCENARIOS = (
    'open', 'amplitude', 'revoke', 'protection_override',
    'tail_canceled_at_controller',
)
D3_FORCE_FIELDS = (
    'actual_tractive_n', 'actual_ed_n', 'actual_air_n',
    'actual_coupler_interface_n',
)
INPUT_FILES = [
    'outputs/checkpoints/formation_10kt_1plus108/handoff_traction_s2_20261218_100404/H1/experiment.yaml',
    'configs/experiments/formation_ed_ab_3train_1plus108.yaml',
    'src/environments/train_fleet_env.py',
    'src/environments/train_env.py',
    'src/controllers/multi_loco_controller.py',
    'src/safety_layer.py',
    'src/physics_config.py',
    'src/train_dynamics/train.py',
    'src/train_dynamics/braking.py',
    'src/train_dynamics/etcs_braking.py',
    'src/trainer/dual_rate.py',
    'src/algorithms/fast_chase_agent.py',
    'src/algorithms/mappo_agent.py',
    'src/algorithms/base_agent.py',
    'src/trainer/specs/fast_chase_spec.py',
    'src/trainer/parallel_rollout.py',
    'src/trainer/train_runner.py',
    'src/evaluation/evaluate_decompose.py',
    'scripts/probes/paired_reward_collector.py',
    'scripts/probes/chase_dual_rate_d_probe.py',
    'tests/test_fast_chase_dual_rate.py',
    'tests/test_dual_rate_rework.py',
    'tests/test_dual_rate_rework2.py',
    'tests/test_dual_rate_rework3.py',
    'tests/test_chase_dual_rate_d_probe.py',
]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if torch.is_tensor(obj):
        return obj.detach().cpu().tolist()
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, (bool, int, float, str)) or obj is None:
        return obj
    if callable(obj):
        return f'<callable:{getattr(obj, "__name__", type(obj).__name__)}>'
    return repr(obj)


def _stable_hash(obj) -> str:
    text = json.dumps(_jsonable(obj), ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'))
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def compare_values(left, right, path='root', *, allow_none=False,
                   allow_empty=False):
    """Strict nested comparator returning first difference and max abs diff.

    Rejects None (unless allow_none), empty arrays/lists (unless allow_empty),
    shape mismatch, dict key mismatch, non-finite numeric values and value
    differences.  Raw values are included in ``first_diff``.
    """
    result = {'equal': True, 'first_diff': None, 'max_abs_diff': 0.0}

    def fail(p, reason, a=None, b=None):
        if result['first_diff'] is None:
            result['equal'] = False
            result['first_diff'] = {
                'path': p, 'reason': reason,
                'left': _jsonable(a), 'right': _jsonable(b),
            }
        return False

    def walk(a, b, p):
        if a is None or b is None:
            if allow_none and a is None and b is None:
                return True
            return fail(p, 'none_value', a, b)
        if isinstance(a, torch.Tensor) or isinstance(b, torch.Tensor):
            if not (isinstance(a, torch.Tensor) or isinstance(b, torch.Tensor)):
                return fail(p, 'type_mismatch', type(a).__name__, type(b).__name__)
            if not isinstance(a, torch.Tensor) or not isinstance(b, torch.Tensor):
                return fail(p, 'type_mismatch', type(a).__name__, type(b).__name__)
            return walk(a.detach().cpu().numpy(), b.detach().cpu().numpy(), p)
        if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
            if not isinstance(a, np.ndarray) or not isinstance(b, np.ndarray):
                return fail(p, 'type_mismatch', type(a).__name__, type(b).__name__)
            if tuple(a.shape) != tuple(b.shape):
                return fail(p, 'shape_mismatch', list(a.shape), list(b.shape))
            if a.size == 0:
                if allow_empty:
                    return True
                return fail(p, 'empty_array', list(a.shape), list(b.shape))
            if a.dtype.kind in 'fc' or b.dtype.kind in 'fc':
                aa = np.asarray(a, dtype=np.float64)
                bb = np.asarray(b, dtype=np.float64)
                if not np.all(np.isfinite(aa)):
                    idx = tuple(int(x) for x in np.argwhere(
                        ~np.isfinite(aa))[0])
                    return fail(f'{p}{list(idx)}', 'nonfinite', a[idx], b[idx])
                if not np.all(np.isfinite(bb)):
                    idx = tuple(int(x) for x in np.argwhere(
                        ~np.isfinite(bb))[0])
                    return fail(f'{p}{list(idx)}', 'nonfinite', a[idx], b[idx])
                diff = np.abs(aa - bb)
                if diff.size:
                    result['max_abs_diff'] = max(
                        result['max_abs_diff'], float(np.max(diff)))
                if not np.array_equal(aa, bb):
                    nz = np.argwhere(diff != 0.0)[0]
                    idx = tuple(int(x) for x in nz)
                    return fail(f'{p}{list(idx)}', 'value_mismatch',
                                a[idx], b[idx])
                return True
            if a.dtype.kind in 'biu' and b.dtype.kind in 'biu':
                if not np.array_equal(a, b):
                    nz = np.argwhere(a != b)[0]
                    idx = tuple(int(x) for x in nz)
                    return fail(f'{p}{list(idx)}', 'value_mismatch',
                                a[idx], b[idx])
                return True
            la = a.reshape(-1).tolist()
            lb = b.reshape(-1).tolist()
            if la != lb:
                for i, (x, y) in enumerate(zip(la, lb)):
                    if x != y:
                        return fail(f'{p}[{i}]', 'value_mismatch', x, y)
            return True
        if isinstance(a, dict) or isinstance(b, dict):
            if not isinstance(a, dict) or not isinstance(b, dict):
                return fail(p, 'type_mismatch', type(a).__name__, type(b).__name__)
            if set(a.keys()) != set(b.keys()):
                return fail(p, 'dict_keys_mismatch',
                            sorted(map(str, a.keys())),
                            sorted(map(str, b.keys())))
            for k in sorted(a.keys(), key=str):
                if not walk(a[k], b[k], f'{p}.{k}'):
                    return False
            return True
        if isinstance(a, (list, tuple)) or isinstance(b, (list, tuple)):
            if not isinstance(a, (list, tuple)) or not isinstance(b, (list, tuple)):
                return fail(p, 'type_mismatch', type(a).__name__, type(b).__name__)
            if len(a) != len(b):
                return fail(p, 'length_mismatch', len(a), len(b))
            if len(a) == 0:
                if allow_empty:
                    return True
                return fail(p, 'empty_list', 0, 0)
            for i, (x, y) in enumerate(zip(a, b)):
                if not walk(x, y, f'{p}[{i}]'):
                    return False
            return True
        if isinstance(a, (bool, str)) or isinstance(b, (bool, str)):
            if type(a) is not type(b):
                return fail(p, 'type_mismatch', type(a).__name__, type(b).__name__)
            if a != b:
                return fail(p, 'value_mismatch', a, b)
            return True
        if isinstance(a, (int, float, np.number)) or \
                isinstance(b, (int, float, np.number)):
            if isinstance(a, bool) or isinstance(b, bool) or \
                    not isinstance(a, (int, float, np.number)) or \
                    not isinstance(b, (int, float, np.number)):
                return fail(p, 'type_mismatch', type(a).__name__, type(b).__name__)
            if not (np.isfinite(float(a)) and np.isfinite(float(b))):
                return fail(p, 'nonfinite', a, b)
            diff = abs(float(a) - float(b))
            result['max_abs_diff'] = max(result['max_abs_diff'], diff)
            if diff != 0.0:
                return fail(p, 'value_mismatch', a, b)
            return True
        if a != b:
            return fail(p, 'value_mismatch', a, b)
        return True

    walk(left, right, path)
    return result


def _active_training_processes(process_table=None, own_pid=None, ps_runner=None):
    """Scan ps rows; exclude only the current process PID.

    Any other instance of this probe, or active training/evaluation process,
    is reported as a conflict.  Unavailable process table returns None.
    """
    if process_table is None:
        try:
            if ps_runner is None:
                out = subprocess.run(
                    ['ps', '-eo', 'pid,args'], capture_output=True, text=True,
                    check=True,
                ).stdout
            else:
                out = ps_runner()
            if out is None:
                return None
        except Exception:
            return None
    else:
        if isinstance(process_table, str):
            out = process_table
        else:
            try:
                out = '\n'.join(str(x) for x in process_table)
            except Exception:
                return None
    if isinstance(out, (bytes, bytearray)):
        out = bytes(out).decode('utf-8', errors='replace')
    own_pid = os.getpid() if own_pid is None else int(own_pid)
    needles = (
        'run_training.py', 'train_runner.py', 'reward_pilot.py', 'obs_pair.py',
        'handoff_pair.py', 'p3_ab_pair.py', 'paired_reward_collector.py',
        'evaluate_decompose.py', 'src.evaluation.evaluate_decompose',
        'src.trainer.train_runner', 'src.trainer.reward_pilot',
        'chase_dual_rate_d_probe.py', 'scripts.probes.chase_dual_rate_d_probe',
    )
    active = []
    parsed_pid_count = 0
    for line in str(out).splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split(None, 1)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
        except (TypeError, ValueError):
            continue
        parsed_pid_count += 1
        if pid == own_pid:
            continue
        args = parts[1]
        if any(n in args for n in needles):
            active.append(f'{pid} {args}')
    if parsed_pid_count == 0:
        return None
    return active


def verify_legacy_reference(path, *, commit=LEGACY_COMMIT,
                            expected_sha=LEGACY_ENV_SHA256,
                            repo_root=None, git_reader=None):
    """Verify old-path wrapper bytes against fixed hash and git commit blob."""
    result = {
        'path': None if path is None else str(path),
        'commit': commit,
        'expected_sha256': expected_sha,
        'actual_sha256': None,
        'hash_match': False,
        'git_bytes_match': None,
        'verified': False,
        'errors': [],
    }
    if path is None or not Path(path).is_file():
        result['errors'].append('legacy_reference_missing')
        return result
    data = Path(path).read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    result['actual_sha256'] = actual
    result['hash_match'] = bool(actual == expected_sha)
    if not result['hash_match']:
        result['errors'].append('legacy_reference_hash_mismatch')
    try:
        if git_reader is None:
            root = Path(repo_root) if repo_root is not None else ROOT.parent
            proc = subprocess.run(
                ['git', 'show', f'{commit}:{LEGACY_ENV_REPO_PATH}'],
                cwd=str(root), capture_output=True, check=True,
            )
            expected_bytes = proc.stdout
        else:
            expected_bytes = git_reader(commit, LEGACY_ENV_REPO_PATH)
            if not isinstance(expected_bytes, (bytes, bytearray)):
                raise TypeError('git_reader must return bytes')
    except Exception:
        result['git_bytes_match'] = None
        result['errors'].append('legacy_reference_git_verify_unavailable')
        return result
    result['git_bytes_match'] = bool(bytes(data) == bytes(expected_bytes))
    if not result['git_bytes_match']:
        result['errors'].append('legacy_reference_git_bytes_mismatch')
    result['verified'] = bool(
        result['hash_match'] and result['git_bytes_match']
        and not result['errors'])
    return result


def _h1_raw():
    raw = yaml.safe_load(H1_YAML.read_text(encoding='utf-8'))
    return raw


def _derive_h1_config(supply='learned'):
    raw = _h1_raw()
    original = copy.deepcopy(raw['env_cfg'])
    derived = copy.deepcopy(original)
    derived['follower_chase_fast_policy'] = True
    derived['follower_chase_fast_supply'] = supply
    changed = {}
    for k in sorted(set(original) | set(derived)):
        if original.get(k) != derived.get(k):
            changed[k] = {'h1': _jsonable(original.get(k)),
                          'derived': _jsonable(derived.get(k))}
    return derived, original, changed


def _missing_input_hashes(legacy_env_path=None):
    files = list(INPUT_FILES)
    if legacy_env_path is not None:
        files.append(str(Path(legacy_env_path)))
    out = {}
    missing = []
    for rel in files:
        p = Path(rel)
        if not p.is_absolute():
            p = ROOT / p
        if not p.is_file():
            missing.append(rel)
            continue
        out[rel] = _sha256(p)
    return out, missing


def _expected_env_shapes(env_cfg):
    preset = env_cfg.get('consist_preset', '10kt_1plus0')
    if preset not in CONSIST_SHAPES:
        raise ValueError(f'unsupported consist_preset for shape validation: {preset}')
    shape = dict(CONSIST_SHAPES[preset])
    num_trains = int(env_cfg.get('num_trains', 3))
    obs_dim = 14 if env_cfg.get('formation_relative_speed_obs') else 12
    act_dim = 2 if env_cfg.get('decompose', 'loco_ed_ab') == 'loco_ed_ab' else 2
    shape.update({
        'num_trains': num_trains,
        'obs_dim': obs_dim,
        'act_dim': act_dim,
    })
    return shape


def d1_preflight(approval_basis, legacy_env_path=None, *, process_table=None,
                 own_pid=None, ps_runner=None, git_reader=None,
                 legacy_expected_sha=LEGACY_ENV_SHA256,
                 legacy_commit=LEGACY_COMMIT):
    checks = {}
    approval_basis = '' if approval_basis is None else str(approval_basis).strip()
    checks['approval_basis_recorded'] = bool(approval_basis)
    h1_exists = H1_YAML.is_file()
    h1_hash = _sha256(H1_YAML) if h1_exists else None
    checks['h1_yaml_exists'] = bool(h1_exists)
    checks['h1_yaml_hash_matches_archive'] = bool(h1_hash == H1_YAML_SHA256)
    active = _active_training_processes(
        process_table=process_table, own_pid=own_pid, ps_runner=ps_runner)
    process_check_available = active is not None
    no_conflict = active == []
    checks['process_check_available'] = bool(process_check_available)
    checks['no_active_training_conflict'] = bool(no_conflict)
    legacy_info = verify_legacy_reference(
        legacy_env_path, commit=legacy_commit,
        expected_sha=legacy_expected_sha, git_reader=git_reader)
    checks['legacy_reference_verified'] = bool(legacy_info['verified'])
    hashes, missing_inputs = _missing_input_hashes(legacy_env_path)
    checks['input_hashes_complete'] = not missing_inputs
    passed = bool(all(checks.values()))
    reason = None
    if not passed:
        failed = [k for k, v in checks.items() if not v]
        reason = 'D1 preflight failed: ' + ','.join(failed)
    return {
        'pass': passed,
        'stage': 'D1',
        'checks': checks,
        'approval_basis': approval_basis,
        'h1_yaml': str(H1_YAML),
        'h1_yaml_sha256': h1_hash,
        'execution_gate': {
            'process_check_available': bool(process_check_available),
            'active_training_processes': active,
            'no_process_conflict': bool(no_conflict),
            'training_authorized': False,
            'full_route_eval_authorized': False,
            'cloud_authorized': False,
        },
        'legacy_reference': legacy_info,
        'legacy_env_path': None if legacy_env_path is None else str(legacy_env_path),
        'legacy_env_sha256': legacy_info.get('actual_sha256'),
        'input_sha256': hashes,
        'missing_inputs': missing_inputs,
        'abort_reason': reason,
    }


def probe_d1(approval_basis, legacy_env_path=None, *, process_table=None,
             own_pid=None, ps_runner=None, git_reader=None,
             legacy_expected_sha=LEGACY_ENV_SHA256,
             legacy_commit=LEGACY_COMMIT):
    pre = d1_preflight(
        approval_basis, legacy_env_path, process_table=process_table,
        own_pid=own_pid, ps_runner=ps_runner, git_reader=git_reader,
        legacy_expected_sha=legacy_expected_sha,
        legacy_commit=legacy_commit)
    if not pre['pass']:
        return pre
    checks = dict(pre['checks'])
    h1_hash = pre['h1_yaml_sha256']
    approval_basis = pre['approval_basis']
    active = pre['execution_gate']['active_training_processes']
    process_check_available = pre['execution_gate']['process_check_available']
    no_conflict = pre['execution_gate']['no_process_conflict']
    legacy_reference = pre['legacy_reference']
    hashes = pre['input_sha256']
    missing_inputs = pre['missing_inputs']
    derived_learned, h1_env_cfg, changed_learned = _derive_h1_config('learned')
    derived_rule, _orig, changed_rule = _derive_h1_config('rule')
    checks['config_diff_only_fast_keys_learned'] = (
        set(changed_learned) == {'follower_chase_fast_policy',
                                 'follower_chase_fast_supply'}
        and changed_learned['follower_chase_fast_policy']['derived'] is True
        and changed_learned['follower_chase_fast_supply']['derived'] == 'learned')
    checks['config_diff_only_fast_keys_rule'] = (
        set(changed_rule) == {'follower_chase_fast_policy',
                              'follower_chase_fast_supply'}
        and changed_rule['follower_chase_fast_policy']['derived'] is True
        and changed_rule['follower_chase_fast_supply']['derived'] == 'rule')
    parsed = parse_experiment_yaml(H1_YAML)
    runtime = {}
    learned_provider = None
    rule_provider = None
    env_l = TrainFleetEnv(copy.deepcopy(derived_learned))
    try:
        fast = FastChaseAgent(
            num_followers=2, v_min=float(env_l.v_min), v_max=float(env_l.v_max),
            device='cpu', rng_seed=20261220)
        learned_provider = LearnedFastProvider(fast, env_l, deterministic=True,
                                               store=False)
        env_l.set_fast_chase_provider(learned_provider)
        schema = env_l.observation_schema
        runtime = {
            'follower_traction_handoff_yaml': bool(
                h1_env_cfg.get('follower_traction_handoff', False)),
            'follower_traction_handoff_runtime': bool(
                env_l.follower_traction_handoff),
            'follower_chase_fast_policy_runtime': bool(
                env_l.follower_chase_fast_policy),
            'follower_chase_fast_supply_runtime': env_l.follower_chase_fast_supply,
            'num_trains': int(env_l.num_trains),
            'decision_interval_yaml': int(parsed.decision_interval),
            'v_min_mps': float(env_l.v_min),
            'v_max_mps': float(env_l.v_max),
            'v_min_kmh': float(env_l.v_min) * 3.6,
            'v_max_kmh': float(env_l.v_max) * 3.6,
            'formation_relative_speed_obs_yaml': h1_env_cfg.get(
                'formation_relative_speed_obs'),
            'schema_follower_traction_handoff': schema.get(
                'follower_traction_handoff'),
            'schema_fast_policy': schema.get('follower_chase_fast_policy'),
            'schema_fast_supply': schema.get('follower_chase_fast_supply'),
            'schema_fast_obs_dim': schema.get('follower_chase_fast_obs_dim'),
            'schema_fast_obs_fields': schema.get('follower_chase_fast_obs_fields'),
            'schema_fast_obs_units': schema.get('follower_chase_fast_obs_units'),
            'schema_fast_obs_timing': schema.get('follower_chase_fast_obs_timing'),
            'schema_fast_position_transform': schema.get(
                'follower_chase_fast_position_transform'),
            'learned_provider_type': type(env_l._fast_chase_callback).__name__,
        }
    finally:
        env_l.close()
    env_r = TrainFleetEnv(copy.deepcopy(derived_rule))
    try:
        rule_provider = RuleFastProvider(env_r)
        env_r.set_fast_chase_provider(rule_provider)
        runtime['rule_provider_type'] = type(env_r._fast_chase_callback).__name__
        runtime['rule_supply_runtime'] = env_r.follower_chase_fast_supply
    finally:
        env_r.close()
    checks['h1_handoff_runtime_true'] = bool(
        runtime['follower_traction_handoff_runtime']
        and runtime['follower_traction_handoff_yaml'])
    checks['runtime_fast_supply_and_band_ok'] = (
        runtime['follower_chase_fast_policy_runtime'] is True
        and runtime['follower_chase_fast_supply_runtime'] == 'learned'
        and abs(runtime['v_max_kmh'] - 75.0) < 1e-6
        and abs(runtime['v_min_kmh'] - 40.0) < 1e-3)
    checks['runtime_obs_schema_ok'] = bool(
        runtime['schema_fast_obs_dim'] == FAST_CHASE_OBS_DIM
        and runtime['schema_fast_obs_fields'] == list(FAST_CHASE_OBS_FIELDS)
        and runtime['schema_fast_policy'] is True
        and runtime['schema_fast_supply'] == 'learned')
    checks['learned_callback_attached'] = (
        runtime.get('learned_provider_type') == 'LearnedFastProvider')
    checks['rule_callback_attached'] = (
        runtime.get('rule_provider_type') == 'RuleFastProvider'
        and runtime.get('rule_supply_runtime') == 'rule')
    start_cond = subprocess.run(
        [sys.executable, 'scripts/check_start_conditions.py',
         '--experiment', str(H1_YAML.relative_to(ROOT))],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    start_cond_pass = (
        start_cond.returncode == 0 and '[PASS]' in start_cond.stdout)
    checks['h1_start_conditions_pass'] = bool(start_cond_pass)
    try:
        head_commit = subprocess.run(
            ['git', 'rev-parse', 'HEAD'], cwd=str(ROOT.parent),
            capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        head_commit = None
    g1 = {
        'applicable': False,
        'reason': 'local D1-D3 supplementary probes only: no training window, '
                  '0 updates, no full-route evaluation, no cloud',
        'training_window_gate_still_required_later': True,
    }
    execution_gate = {
        'process_check_available': bool(process_check_available),
        'active_training_processes': active,
        'no_process_conflict': bool(no_conflict),
        'training_authorized': False,
        'full_route_eval_authorized': False,
        'cloud_authorized': False,
        'torch_cuda_available': bool(torch.cuda.is_available()),
        'wsl_linux': sys.platform.startswith('linux'),
    }
    passed = all(checks.values())
    return {
        'pass': bool(passed),
        'stage': 'D1',
        'checks': checks,
        'approval_basis': approval_basis,
        'h1_yaml': str(H1_YAML),
        'h1_yaml_sha256': h1_hash,
        'h1_env_cfg': _jsonable(h1_env_cfg),
        'derived_env_cfg_learned': _jsonable(derived_learned),
        'derived_env_cfg_rule': _jsonable(derived_rule),
        'config_diff_learned': changed_learned,
        'config_diff_rule': changed_rule,
        'runtime_readback': runtime,
        'parsed_config': {
            'name': parsed.name,
            'num_trains': int(parsed.num_trains),
            'decision_interval': int(parsed.decision_interval),
        },
        'start_conditions': {
            'returncode': int(start_cond.returncode),
            'pass': bool(start_cond_pass),
            'tail': start_cond.stdout.strip().splitlines()[-3:] if start_cond.stdout else [],
        },
        'g1_training_window_gate': g1,
        'execution_gate': execution_gate,
        'input_sha256': hashes,
        'missing_inputs': missing_inputs,
        'git_head_commit': head_commit,
        'legacy_env_path': None if legacy_env_path is None else str(legacy_env_path),
        'legacy_reference': legacy_reference,
        'legacy_env_sha256': pre.get('legacy_env_sha256'),
    }


def _audit_required_errors(rows, path='ed_audit'):
    errors = []
    if not isinstance(rows, list) or not rows:
        return [f'{path}: missing or empty']
    required = ('ti', 'baseline_ed', 'requested_ed', 'controller_final_ed',
                'env_final_ed', 'baseline_ab', 'ab_branch', 'env_final_ab',
                'clip_mask', 'coord_traction', 'grade_permille')
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f'{path}[{i}]: not a dict')
            continue
        for key in required:
            if key not in row or row[key] is None:
                errors.append(f'{path}[{i}].{key}: missing/None')
                continue
            val = row[key]
            if key in ('ti',):
                continue
            if key == 'ab_branch':
                arr = np.asarray(val)
                if arr.size == 0:
                    errors.append(f'{path}[{i}].{key}: empty')
                continue
            arr = np.asarray(val, dtype=float)
            if arr.size == 0:
                errors.append(f'{path}[{i}].{key}: empty')
            elif not np.all(np.isfinite(arr)):
                errors.append(f'{path}[{i}].{key}: non-finite')
    return errors


def _validate_event_complete(ev):
    errors = []
    required = (
        'step', 'ti', 'b', 'v_req_mps', 'coord_vmin_adj',
        'decoded_v_bound_min', 'obs', 'obs_detail', 'controller_baseline_ed',
        'controller_baseline_ab', 'controller_final_ed', 'env_final_ed',
        'env_final_ab', 'actual_loco_ed', 'actions_modified',
        'ab_safety_vetoed', 'safety_events', 'actual_tractive_n',
        'actual_ed_n', 'actual_air_n', 'actual_coupler_interface_n',
    )
    for key in required:
        if key not in ev or ev[key] is None:
            errors.append(f'missing/None:{key}')
    if errors:
        return errors
    for key in ('obs', 'controller_baseline_ed', 'controller_baseline_ab',
                'controller_final_ed', 'env_final_ed', 'env_final_ab',
                'actual_loco_ed', 'actual_tractive_n', 'actual_ed_n',
                'actual_air_n', 'actual_coupler_interface_n'):
        arr = np.asarray(ev[key], dtype=float)
        if arr.size == 0:
            errors.append(f'empty:{key}')
        elif not np.all(np.isfinite(arr)):
            errors.append(f'nonfinite:{key}')
    if not isinstance(ev['obs_detail'], dict) or not ev['obs_detail']:
        errors.append('invalid:obs_detail')
    if not isinstance(ev['safety_events'], list):
        errors.append('invalid:safety_events')
    if not isinstance(ev['actions_modified'], bool):
        errors.append('invalid:actions_modified')
    if not isinstance(ev['ab_safety_vetoed'], bool):
        errors.append('invalid:ab_safety_vetoed')
    return errors


def _load_legacy_env_class(path, *, git_reader=None):
    if path is None:
        return None, None
    verification = verify_legacy_reference(path, git_reader=git_reader)
    if not verification['verified']:
        return None, None
    p = Path(path)
    mod_name = 'legacy_train_fleet_env_' + verification['actual_sha256'][:12]
    spec = importlib.util.spec_from_file_location(mod_name, str(p))
    if spec is None or spec.loader is None:
        return None, None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod.TrainFleetEnv, mod_name


def _simple_copy(obj, depth=0):
    if depth > 6:
        return '<depth>'
    if isinstance(obj, np.ndarray):
        return obj.copy()
    if torch.is_tensor(obj):
        return obj.detach().cpu().numpy().copy()
    if isinstance(obj, (bool, int, float, str, np.number)) or obj is None:
        return obj
    if isinstance(obj, (list, tuple)):
        return [_simple_copy(v, depth + 1) for v in obj]
    if isinstance(obj, dict):
        return {str(k): _simple_copy(v, depth + 1) for k, v in obj.items()}
    return '<unsupported>'
    # unreachable


def _normalize_nonfinite_sentinels(obj, depth=0):
    if depth > 8:
        return obj
    if isinstance(obj, float) and not np.isfinite(obj):
        return f'nonfinite_sentinel:{obj!r}'
    if isinstance(obj, np.generic) and isinstance(obj, (np.floating,)):
        val = float(obj)
        if not np.isfinite(val):
            return f'nonfinite_sentinel:{val!r}'
        return val.item()
    if isinstance(obj, np.ndarray):
        if obj.dtype.kind in 'fc' and not np.all(np.isfinite(obj)):
            return [f'nonfinite_sentinel:{float(v)!r}'
                    for v in obj.reshape(-1)]
        return obj
    if isinstance(obj, list):
        return [_normalize_nonfinite_sentinels(v, depth + 1) for v in obj]
    if isinstance(obj, dict):
        return {str(k): _normalize_nonfinite_sentinels(v, depth + 1)
                for k, v in obj.items()}
    return obj


def _snapshot_env(env):
    trains = []
    for ti, tr in enumerate(env.trains):
        ctrl = env.multi_loco_controllers[ti]
        ctrl_state = {}
        for k, v in ctrl.__dict__.items():
            sv = _simple_copy(v)
            if isinstance(sv, str) and sv == '<unsupported>':
                continue
            ctrl_state[k] = sv
        trains.append({
            'pos': np.asarray(tr.dynamics.pos, dtype=float).copy(),
            'vel': np.asarray(tr.dynamics.vel, dtype=float).copy(),
            'safety_events_count': int(getattr(tr, '_safety_events', 0)),
            'safety_last_events': _simple_copy(getattr(tr.safety, 'last_events', [])),
            'controller': ctrl_state,
        })
    return _normalize_nonfinite_sentinels({
        'steps': int(env.steps),
        'safety_events_env': int(getattr(env, '_safety_events', 0)),
        'trains': trains,
        'last_obs': _simple_copy(getattr(env, '_last_fast_chase_events', None)),
    })


def _snapshot_d2(env):
    trains = []
    for tr in env.trains:
        trains.append({
            'pos': np.asarray(tr.dynamics.pos, dtype=float).copy(),
            'vel': np.asarray(tr.dynamics.vel, dtype=float).copy(),
            'tractive_n': (np.asarray(tr.dynamics._force_breakdown.get('tractive_n', []),
                                      dtype=float).copy()
                           if getattr(tr.dynamics, '_force_breakdown', None) else None),
            'ed_n': (np.asarray(tr.dynamics._force_breakdown.get('ed_n', []),
                                dtype=float).copy()
                     if getattr(tr.dynamics, '_force_breakdown', None) else None),
            'air_n': (np.asarray(tr.dynamics._force_breakdown.get('air_n', []),
                                 dtype=float).copy()
                      if getattr(tr.dynamics, '_force_breakdown', None) else None),
        })
    return {
        'steps': int(env.steps),
        'safety_events_env': int(getattr(env, '_safety_events', 0)),
        'trains': trains,
    }


def _capture_d2_env(env, obs, reward, term, trunc, info):
    return {
        'obs': np.asarray(obs, dtype=float).copy(),
        'reward': float(reward),
        'terminated': bool(term),
        'truncated': bool(trunc),
        'executed_actions': np.asarray(info.get('executed_actions'), dtype=float).copy(),
        'ed_audit': _simple_copy(info.get('ed_audit')),
        'state': _snapshot_d2(env),
        'has_fast_events': 'fast_chase_events' in info,
    }


def _run_d2_arm(env_cls, env_cfg, steps=4):
    env = env_cls(copy.deepcopy(env_cfg))
    try:
        for tr in env.trains:
            tr.dynamics.trace_forces = True
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        records = [{
            'reset_obs': np.asarray(obs, dtype=float).copy(),
            'reset_state': _snapshot_d2(env),
        }]
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        for _ in range(steps):
            obs, reward, term, trunc, info = env.step(actions)
            records.append(_capture_d2_env(
                env, obs, reward, term, trunc, info))
            if term or trunc:
                break
        return records
    finally:
        env.close()


def _flatten_numeric(obj, prefix, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten_numeric(v, f'{prefix}.{k}', out)
    elif isinstance(obj, (list, tuple)):
        if all(not isinstance(x, (dict, list, tuple, np.ndarray)) for x in obj):
            try:
                out[prefix] = np.asarray(obj, dtype=float)
            except Exception:
                pass
        else:
            for i, v in enumerate(obj):
                _flatten_numeric(v, f'{prefix}_{i}', out)
    elif isinstance(obj, np.ndarray):
        if obj.size and obj.dtype.kind in 'biufc':
            out[prefix] = np.asarray(obj, dtype=float)
    elif torch.is_tensor(obj):
        out[prefix] = obj.detach().cpu().numpy()
    elif isinstance(obj, (bool, int, float, np.number)) and \
            not isinstance(obj, (str, np.str_)):
        out[prefix] = np.asarray(float(obj))


def _comparator_negative_selfcheck():
    cases = {}
    cases['nan_vs_number'] = compare_values(
        np.asarray([np.nan]), np.asarray([1.0]))
    cases['nan_vs_nan'] = compare_values(
        np.asarray([np.nan]), np.asarray([np.nan]))
    cases['inf_vs_inf'] = compare_values(
        np.asarray([np.inf]), np.asarray([np.inf]))
    cases['shape_mismatch'] = compare_values(
        np.zeros((2, 2)), np.zeros(4))
    cases['none_vs_none'] = compare_values(None, None)
    cases['empty_array'] = compare_values(
        np.asarray([], dtype=float), np.asarray([], dtype=float))
    cases['missing_dict_key'] = compare_values(
        {'a': np.asarray([1.0])}, {'a': np.asarray([1.0]), 'b': np.asarray([1.0])})
    cases['audit_structure_mismatch'] = compare_values(
        [{'ti': 0, 'baseline_ed': np.asarray([1.0]),
          'env_final_ed': np.asarray([1.0])}],
        [{'ti': 0, 'baseline_ed': np.asarray([1.0])}])
    cases['empty_list'] = compare_values([], [])
    cases['positive_equal'] = compare_values(
        {'a': np.asarray([1.0, 2.0])}, {'a': np.asarray([1.0, 2.0])})
    expected = {
        'nan_vs_number': False, 'nan_vs_nan': False, 'inf_vs_inf': False,
        'shape_mismatch': False, 'none_vs_none': False,
        'empty_array': False, 'missing_dict_key': False,
        'audit_structure_mismatch': False, 'empty_list': False,
        'positive_equal': True,
    }
    checks = {
        k: bool(cases[k]['equal'] == expected[k]) for k in expected
    }
    return {
        'checks': checks,
        'pass': all(checks.values()),
        'cases': {
            k: {'equal': cases[k]['equal'],
                'first_diff_reason': (cases[k]['first_diff'] or {}).get('reason')}
            for k in cases
        },
    }


def _add_err(errors, path, reason):
    errors.append({'path': path, 'reason': reason})


def _strict_int(value, path, errors, *, allowed=None, minimum=None):
    """Validate an integer value before any int() conversion."""
    if isinstance(value, (bool, np.bool_)) or \
            not isinstance(value, (int, np.integer)):
        _add_err(errors, path, f'not_integer:{value!r}')
        return None
    ival = int(value)
    if allowed is not None and ival not in allowed:
        _add_err(errors, path, f'not_allowed:{ival}')
        return None
    if minimum is not None and ival < minimum:
        _add_err(errors, path, f'below_minimum:{ival}')
        return None
    return ival


def _strict_finite_scalar(value, path, errors):
    if isinstance(value, (bool, np.bool_)) or \
            not isinstance(value, (int, float, np.integer, np.floating)):
        _add_err(errors, path, f'not_numeric:{value!r}')
        return None
    val = float(value)
    if not np.isfinite(val):
        _add_err(errors, path, 'nonfinite')
        return None
    return val


def _check_finite_array(value, path, errors, shape=None, allow_optional=False):
    if value is None:
        if allow_optional:
            return None
        _add_err(errors, path, 'none_value')
        return None
    try:
        arr = np.asarray(value, dtype=float)
    except Exception:
        _add_err(errors, path, 'non_numeric')
        return None
    if arr.size == 0:
        if allow_optional and (arr.ndim == 1 or arr.ndim == 0):
            return arr
        _add_err(errors, path, 'empty_array')
        return arr
    if shape is not None and tuple(arr.shape) != tuple(shape):
        _add_err(errors, path, f'shape_mismatch:{tuple(arr.shape)}!={tuple(shape)}')
        return arr
    if not np.all(np.isfinite(arr)):
        _add_err(errors, path, 'nonfinite')
    return arr


def _validate_audit_branch_and_mask(row, rowp, locos, errors):
    """Accept same semantics as JSON list or native NumPy array."""
    if 'ab_branch' in row and row['ab_branch'] is not None:
        val = row['ab_branch']
        elements = None
        if isinstance(val, (list, tuple)):
            elements = list(val)
        elif isinstance(val, np.ndarray):
            if val.ndim != 1:
                _add_err(errors, f'{rowp}.ab_branch',
                         f'shape:{val.shape}!=(n,)')
            else:
                elements = val.reshape(-1).tolist()
        else:
            _add_err(errors, f'{rowp}.ab_branch', 'not_list_or_array')
        if elements is not None:
            if len(elements) == 0:
                _add_err(errors, f'{rowp}.ab_branch', 'empty_array')
            elif len(elements) != locos:
                _add_err(errors, f'{rowp}.ab_branch',
                         f'length:{len(elements)}!={locos}')
            elif not all(isinstance(x, (str, np.str_)) and str(x).strip()
                         for x in elements):
                _add_err(errors, f'{rowp}.ab_branch', 'element_not_nonempty_string')
    if 'clip_mask' in row and row['clip_mask'] is not None:
        val = row['clip_mask']
        elements = None
        if isinstance(val, (list, tuple)):
            elements = list(val)
        elif isinstance(val, np.ndarray):
            if val.ndim != 1:
                _add_err(errors, f'{rowp}.clip_mask',
                         f'shape:{val.shape}!=(n,)')
            else:
                elements = val.reshape(-1).tolist()
        else:
            _add_err(errors, f'{rowp}.clip_mask', 'not_list_or_array')
        if elements is not None:
            if len(elements) == 0:
                _add_err(errors, f'{rowp}.clip_mask', 'empty_array')
            elif len(elements) != locos:
                _add_err(errors, f'{rowp}.clip_mask',
                         f'length:{len(elements)}!={locos}')
            else:
                for x in elements:
                    if isinstance(x, (bool, np.bool_)):
                        continue
                    if isinstance(x, (int, np.integer)) and not isinstance(x, bool) \
                            and int(x) in (0, 1):
                        continue
                    _add_err(errors, f'{rowp}.clip_mask',
                             f'element_type:{type(x).__name__}')
                    break


def _validate_d2_arm(arm, records, steps, shapes):
    errors = []
    prefix = f'arm.{arm}'
    if not isinstance(records, list):
        _add_err(errors, prefix, 'records_not_list')
        return errors
    if len(records) != steps + 1:
        _add_err(errors, prefix, f'record_count:{len(records)}!={steps + 1}')
    if not records:
        return errors
    reset = records[0]
    if not isinstance(reset, dict):
        _add_err(errors, f'{prefix}.records[0]', 'not_dict')
        return errors
    for key in ('reset_obs', 'reset_state'):
        if key not in reset:
            _add_err(errors, f'{prefix}.records[0].{key}', 'missing')
    if 'reset_obs' in reset:
        _check_finite_array(
            reset['reset_obs'], f'{prefix}.records[0].reset_obs', errors,
            shape=(shapes['num_trains'], shapes['obs_dim']))
    rs = reset.get('reset_state')
    if not isinstance(rs, dict):
        _add_err(errors, f'{prefix}.records[0].reset_state', 'not_dict')
    else:
        if rs.get('steps') != 0:
            _add_err(errors, f'{prefix}.records[0].reset_state.steps',
                     f'value:{rs.get("steps")}!=0')
        if 'safety_events_env' in rs:
            sev = rs.get('safety_events_env')
            if isinstance(sev, (bool, np.bool_)) or \
                    not isinstance(sev, (int, np.integer)) or int(sev) < 0:
                _add_err(
                    errors,
                    f'{prefix}.records[0].reset_state.safety_events_env',
                    f'invalid:{sev!r}')
        trains = rs.get('trains')
        if not isinstance(trains, list) or len(trains) != shapes['num_trains']:
            _add_err(errors, f'{prefix}.records[0].reset_state.trains',
                     f'train_count:{None if not isinstance(trains, list) else len(trains)}'
                     f'!={shapes["num_trains"]}')
        else:
            for ti, train in enumerate(trains):
                tp = f'{prefix}.records[0].reset_state.trains[{ti}]'
                if not isinstance(train, dict):
                    _add_err(errors, tp, 'not_dict')
                    continue
                for key in ('pos', 'vel'):
                    if key not in train:
                        _add_err(errors, f'{tp}.{key}', 'missing')
                    else:
                        _check_finite_array(
                            train[key], f'{tp}.{key}', errors,
                            shape=(shapes['vehicles'],))
                for key in ('tractive_n', 'ed_n', 'air_n'):
                    if key not in train:
                        _add_err(errors, f'{tp}.{key}', 'missing')
                        continue
                    val = train[key]
                    if val is None:
                        continue
                    # Reset snapshot has no force arrays yet: only an
                    # originally absent force may be None/empty; reject wrong
                    # nonempty shapes and non-finite values.
                    try:
                        arr = np.asarray(val, dtype=float)
                    except Exception:
                        _add_err(errors, f'{tp}.{key}', 'non_numeric')
                        continue
                    if arr.size == 0:
                        if arr.ndim != 1:
                            _add_err(errors, f'{tp}.{key}',
                                     f'shape_mismatch:{tuple(arr.shape)}')
                    else:
                        _check_finite_array(
                            train[key], f'{tp}.{key}', errors,
                            shape=(shapes['vehicles'],))
    for step_i in range(steps):
        rec_idx = step_i + 1
        if rec_idx >= len(records):
            break
        rec = records[rec_idx]
        rp = f'{prefix}.records[{rec_idx}]'
        if not isinstance(rec, dict):
            _add_err(errors, rp, 'not_dict')
            continue
        required = ('obs', 'reward', 'terminated', 'truncated',
                    'executed_actions', 'ed_audit', 'state',
                    'has_fast_events')
        for key in required:
            if key not in rec:
                _add_err(errors, f'{rp}.{key}', 'missing')
        if 'obs' in rec:
            _check_finite_array(
                rec['obs'], f'{rp}.obs', errors,
                shape=(shapes['num_trains'], shapes['obs_dim']))
        if 'reward' in rec:
            _check_finite_array(rec['reward'], f'{rp}.reward', errors, shape=())
        for key in ('terminated', 'truncated'):
            if key in rec and not isinstance(rec[key], bool):
                _add_err(errors, f'{rp}.{key}', 'not_bool')
        if 'has_fast_events' in rec:
            if not isinstance(rec['has_fast_events'], bool):
                _add_err(errors, f'{rp}.has_fast_events', 'not_bool')
            elif rec['has_fast_events'] is not False:
                _add_err(errors, f'{rp}.has_fast_events', 'fast_events_present')
        if 'executed_actions' in rec:
            _check_finite_array(
                rec['executed_actions'], f'{rp}.executed_actions', errors,
                shape=(shapes['num_trains'], shapes['act_dim']))
        audit = rec.get('ed_audit')
        ap = f'{rp}.ed_audit'
        if not isinstance(audit, list):
            _add_err(errors, ap, 'not_list')
        elif len(audit) != shapes['num_trains']:
            _add_err(errors, ap,
                     f'audit_column_count:{len(audit)}!={shapes["num_trains"]}')
        else:
            required_audit = (
                'ti', 'baseline_ed', 'requested_ed',
                'controller_final_ed', 'env_final_ed', 'baseline_ab',
                'ab_branch', 'env_final_ab', 'clip_mask', 'coord_traction',
                'grade_permille')
            for ti, row in enumerate(audit):
                rowp = f'{ap}[{ti}]'
                if not isinstance(row, dict):
                    _add_err(errors, rowp, 'not_dict')
                    continue
                for key in required_audit:
                    if key not in row or row[key] is None:
                        _add_err(errors, f'{rowp}.{key}', 'missing_or_none')
                if row.get('ti') != ti:
                    _add_err(errors, f'{rowp}.ti',
                             f'identity:{row.get("ti")}!={ti}')
                for key in ('baseline_ed', 'requested_ed',
                            'controller_final_ed', 'env_final_ed',
                            'baseline_ab', 'env_final_ab'):
                    if key in row and row[key] is not None:
                        _check_finite_array(
                            row[key], f'{rowp}.{key}', errors,
                            shape=(shapes['locos'],))
                _validate_audit_branch_and_mask(
                    row, rowp, shapes['locos'], errors)
                for key in ('coord_traction', 'grade_permille'):
                    if key in row and row[key] is not None:
                        _check_finite_array(
                            row[key], f'{rowp}.{key}', errors, shape=())
        state = rec.get('state')
        sp = f'{rp}.state'
        if not isinstance(state, dict):
            _add_err(errors, sp, 'not_dict')
        else:
            if state.get('steps') != step_i + 1:
                _add_err(errors, f'{sp}.steps',
                         f'order:{state.get("steps")}!={step_i + 1}')
            if 'safety_events_env' in state:
                sev = state.get('safety_events_env')
                if isinstance(sev, (bool, np.bool_)) or \
                        not isinstance(sev, (int, np.integer)) or int(sev) < 0:
                    _add_err(errors, f'{sp}.safety_events_env',
                             f'invalid:{sev!r}')
            trains = state.get('trains')
            if not isinstance(trains, list) or len(trains) != shapes['num_trains']:
                _add_err(errors, f'{sp}.trains',
                         f'train_count:{None if not isinstance(trains, list) else len(trains)}'
                         f'!={shapes["num_trains"]}')
            else:
                for ti, train in enumerate(trains):
                    tp = f'{sp}.trains[{ti}]'
                    if not isinstance(train, dict):
                        _add_err(errors, tp, 'not_dict')
                        continue
                    for key in ('pos', 'vel', 'tractive_n', 'ed_n', 'air_n'):
                        if key not in train:
                            _add_err(errors, f'{tp}.{key}', 'missing')
                        else:
                            _check_finite_array(
                                train[key], f'{tp}.{key}', errors,
                                shape=(shapes['vehicles'],))
    return errors


def evaluate_d2_records(records_by_arm, *, steps=4, env_cfg=None):
    if env_cfg is None:
        env_cfg = _h1_raw()['env_cfg']
    shapes = _expected_env_shapes(env_cfg)
    required_arms = ('default', 'explicit_off', 'legacy_old_path')
    errors = []
    for arm in required_arms:
        if arm not in records_by_arm:
            _add_err(errors, f'arm.{arm}', 'missing')
            continue
        errors.extend(_validate_d2_arm(
            arm, records_by_arm[arm], steps, shapes))
    checks = {
        'all_required_arms_present': all(a in records_by_arm for a in required_arms),
        'arms_complete_and_valid': len(errors) == 0,
    }
    comparisons = {}
    if not errors:
        for pair_name, (left_name, right_name) in (
            ('default_vs_explicit_off', ('default', 'explicit_off')),
            ('default_vs_legacy_old_path', ('default', 'legacy_old_path')),
            ('explicit_off_vs_legacy_old_path',
             ('explicit_off', 'legacy_old_path')),
        ):
            la, ra = records_by_arm[left_name], records_by_arm[right_name]
            pair_res = {
                'reset_obs': compare_values(la[0]['reset_obs'], ra[0]['reset_obs']),
                'reset_state': compare_values(
                    la[0]['reset_state'], ra[0]['reset_state'],
                    allow_none=True, allow_empty=True),
                'steps': [],
            }
            pair_equal = bool(
                pair_res['reset_obs']['equal']
                and pair_res['reset_state']['equal'])
            for si in range(1, steps + 1):
                l, r = la[si], ra[si]
                step_cmp = {
                    'obs': compare_values(l['obs'], r['obs']),
                    'reward': compare_values(l['reward'], r['reward']),
                    'terminated': compare_values(l['terminated'], r['terminated']),
                    'truncated': compare_values(l['truncated'], r['truncated']),
                    'executed_actions': compare_values(
                        l['executed_actions'], r['executed_actions']),
                    'ed_audit': compare_values(l['ed_audit'], r['ed_audit']),
                    'state': compare_values(l['state'], r['state']),
                    'has_fast_events_equal': compare_values(
                        l['has_fast_events'], r['has_fast_events']),
                }
                if not all(v['equal'] for v in step_cmp.values()):
                    pair_equal = False
                pair_res['steps'].append(step_cmp)
            comparisons[pair_name] = pair_res
            checks[f'{pair_name}_equal'] = bool(pair_equal)
    first_error = errors[0] if errors else None
    if first_error is None:
        for pair_name, pair_res in comparisons.items():
            if not pair_res['reset_obs']['equal']:
                first_error = {
                    'path': f'{pair_name}.reset_obs',
                    'reason': pair_res['reset_obs']['first_diff'],
                }
                break
            if not pair_res['reset_state']['equal']:
                first_error = {
                    'path': f'{pair_name}.reset_state',
                    'reason': pair_res['reset_state']['first_diff'],
                }
                break
            for si, step in enumerate(pair_res['steps'], 1):
                bad = next((k for k, v in step.items() if not v['equal']), None)
                if bad:
                    first_error = {
                        'path': f'{pair_name}.step{si}.{bad}',
                        'reason': step[bad]['first_diff'],
                    }
                    break
            if first_error is not None:
                break
    passed = bool(all(checks.values()) and first_error is None)
    return {
        'pass': passed,
        'checks': checks,
        'errors': errors,
        'first_error': first_error,
        'comparisons': comparisons,
        'shapes': shapes,
        'steps': int(steps),
    }


def probe_d2(legacy_env_path, steps=4):
    base_cfg = copy.deepcopy(_h1_raw()['env_cfg'])
    base_cfg.setdefault('record_ed_audit', True)
    explicit_cfg = copy.deepcopy(base_cfg)
    explicit_cfg['follower_chase_fast_policy'] = False
    arms = {}
    arms['default'] = _run_d2_arm(TrainFleetEnv, base_cfg, steps)
    arms['explicit_off'] = _run_d2_arm(TrainFleetEnv, explicit_cfg, steps)
    legacy_reference = verify_legacy_reference(legacy_env_path)
    legacy_cls, legacy_mod = _load_legacy_env_class(legacy_env_path) \
        if legacy_reference['verified'] else (None, None)
    legacy_available = legacy_cls is not None
    legacy_meta = dict(legacy_reference)
    legacy_meta.update({
        'available': bool(legacy_available),
        'module_name': legacy_mod,
        'physics_sha256': {
            rel: _sha256(ROOT / rel)
            for rel in ('src/train_dynamics/train.py',
                        'src/train_dynamics/braking.py',
                        'src/train_dynamics/etcs_braking.py',
                        'src/physics_config.py',
                        'src/controllers/multi_loco_controller.py',
                        'src/safety_layer.py',
                        'src/environments/train_env.py')
        },
        'note': 'legacy wrapper verified against fixed hash and git commit '
                'bytes before import; imported with current physics modules',
    })
    if legacy_available:
        arms['legacy_old_path'] = _run_d2_arm(legacy_cls, base_cfg, steps)
    evaluation = evaluate_d2_records(arms, steps=steps, env_cfg=base_cfg)
    schema_ok = False
    env_schema = TrainFleetEnv(copy.deepcopy(base_cfg))
    try:
        schema = env_schema.observation_schema
        schema_ok = ('follower_chase_fast_policy' not in schema
                     and 'follower_chase_fast_supply' not in schema)
    finally:
        env_schema.close()
    neg = _comparator_negative_selfcheck()
    checks = dict(evaluation['checks'])
    checks.update({
        'legacy_reference_verified': bool(legacy_reference['verified']),
        'schema_no_fast_keys': bool(schema_ok),
        'comparator_negative_checks_pass': bool(neg['pass']),
    })
    first_error = evaluation['first_error']
    if not legacy_reference['verified'] and first_error is None:
        first_error = {'path': 'legacy_reference', 'reason': legacy_reference['errors']}
    if not neg['pass'] and first_error is None:
        first_error = {'path': 'comparator_negative_selfcheck', 'reason': 'failed'}
    raw_npz = {}
    for arm_name, records in arms.items():
        for rec_idx, rec in enumerate(records):
            for key, val in rec.items():
                _flatten_numeric(val, f'{arm_name}.rec{rec_idx}.{key}', raw_npz)
    return {
        'pass': bool(all(checks.values())),
        'stage': 'D2',
        'checks': checks,
        'steps': int(steps),
        'first_error': first_error,
        'errors': evaluation['errors'],
        'config_note': 'H1 experiment.yaml env_cfg with fixed zero actions; '
                       'both new arms and legacy reference use same current physics',
        'legacy_reference': legacy_meta,
        'comparator_negative_checks': neg,
        'evaluation': evaluation,
        'raw_array_keys': sorted(raw_npz.keys()),
        'raw_records_json': 'd2_raw_records.json',
        '_raw_npz': raw_npz,
        '_raw_records': _jsonable(arms),
    }


def _diff_field(left, right):
    out = {
        'valid': False,
        'left': _jsonable(left),
        'right': _jsonable(right),
        'shape_left': None,
        'shape_right': None,
        'equal_shape': False,
        'max_abs_diff': None,
        'diff_variant_minus_base': None,
        'first_diff': None,
    }
    if left is None or right is None:
        out['first_diff'] = {'reason': 'none_or_missing'}
        return out
    try:
        la = np.asarray(left, dtype=float)
        lb = np.asarray(right, dtype=float)
    except Exception:
        out['first_diff'] = {'reason': 'non_numeric'}
        return out
    out['shape_left'] = list(la.shape)
    out['shape_right'] = list(lb.shape)
    if la.shape != lb.shape:
        out['first_diff'] = {'reason': 'shape_mismatch'}
        return out
    out['equal_shape'] = True
    if la.size == 0:
        out['first_diff'] = {'reason': 'empty_array'}
        return out
    if not (np.all(np.isfinite(la)) and np.all(np.isfinite(lb))):
        out['first_diff'] = {'reason': 'nonfinite'}
        return out
    diff = lb - la
    nz = np.argwhere(diff != 0.0)
    first = None
    if nz.size:
        idx = tuple(int(x) for x in nz[0])
        first = {'index': list(idx),
                 'base': float(la[idx]), 'variant': float(lb[idx]),
                 'diff': float(diff[idx])}
    out.update({
        'valid': True,
        'left': la.tolist(),
        'right': lb.tolist(),
        'max_abs_diff': float(np.max(np.abs(diff))),
        'diff_variant_minus_base': diff.tolist(),
        'first_diff': first,
    })
    return out


def _paired_event_diff(base_ev, var_ev, same_input_state):
    fields = (
        'b', 'v_req_mps', 'v_req_clipped_mps', 'coord_vmin_adj',
        'decoded_v_bound_min', 'controller_baseline_ed', 'controller_baseline_ab',
        'controller_final_ed', 'env_final_ed', 'env_final_ab',
        'actual_loco_ed', 'actual_tractive_n', 'actual_ed_n',
        'actual_air_n', 'actual_coupler_interface_n',
    )
    diff = {'same_input_state': bool(same_input_state), 'fields': {}}
    for name in fields:
        if name == 'v_req_clipped_mps':
            lb, rb = base_ev.get(name), var_ev.get(name)
            both_off = (int(base_ev.get('b', 1)) == 0 and
                        int(var_ev.get('b', 1)) == 0)
            if both_off and lb is None and rb is None:
                entry = {'valid': True, 'left': None, 'right': None,
                         'both_none_off': True, 'max_abs_diff': None,
                         'first_diff': None}
            elif lb is not None and rb is not None:
                entry = _diff_field(lb, rb)
            else:
                entry = {'valid': True, 'left': _jsonable(lb),
                         'right': _jsonable(rb), 'off_on_not_numeric': True,
                         'max_abs_diff': None, 'first_diff': None}
            diff['fields'][name] = entry
        else:
            diff['fields'][name] = _diff_field(
                base_ev.get(name), var_ev.get(name))
    diff['actions_modified'] = {
        'base': base_ev.get('actions_modified'),
        'variant': var_ev.get('actions_modified'),
        'equal': bool(base_ev.get('actions_modified')) ==
                 bool(var_ev.get('actions_modified')),
    }
    diff['ab_safety_vetoed'] = {
        'base': base_ev.get('ab_safety_vetoed'),
        'variant': var_ev.get('ab_safety_vetoed'),
        'equal': bool(base_ev.get('ab_safety_vetoed')) ==
                 bool(var_ev.get('ab_safety_vetoed')),
    }
    diff['safety_events'] = {
        'base': list(base_ev.get('safety_events') or []),
        'variant': list(var_ev.get('safety_events') or []),
        'equal': list(base_ev.get('safety_events') or []) ==
                 list(var_ev.get('safety_events') or []),
    }
    return diff


def _classify_pair(pair):
    f = pair['fields']
    def maxd(name):
        entry = f.get(name, {})
        if not entry.get('valid'):
            return None
        return entry.get('max_abs_diff')
    ctrl_diff = maxd('controller_final_ed')
    env_diff = maxd('env_final_ed')
    actual_diff = maxd('actual_loco_ed')
    force_diffs = {k: maxd(k) for k in D3_FORCE_FIELDS}
    invalid_fields = [k for k, v in f.items() if not v.get('valid')]
    safety_present = bool(pair['safety_events']['base']
                          or pair['safety_events']['variant'])
    if invalid_fields:
        layer = 'invalid_or_missing_field_diff'
        evidence = 'invalid pair fields: ' + ','.join(invalid_fields)
    elif ctrl_diff is not None and ctrl_diff == 0.0 and \
            env_diff is not None and env_diff == 0.0:
        layer = 'canceled_at_or_before_controller_output'
        evidence = 'controller_final_ed and env_final_ed unchanged'
    elif ctrl_diff is not None and ctrl_diff != 0.0 and \
            actual_diff is not None and actual_diff == 0.0:
        if safety_present or pair['actions_modified']['base'] or \
                pair['actions_modified']['variant']:
            layer = 'canceled_at_safety_layer_or_post_controller_projection'
            evidence = ('controller/env instruction changed, actual_loco_ed '
                        'unchanged with safety protection active')
        else:
            layer = 'post_controller_projection_unspecified'
            evidence = 'controller changed, actual_loco_ed unchanged'
    elif actual_diff is not None and actual_diff != 0.0:
        if any(v is not None and v > 0.0 for v in force_diffs.values()):
            layer = 'reaches_physics_input_and_force'
            evidence = ('actual_loco_ed changed and at least one raw force '
                        'array differs')
        else:
            layer = 'reaches_physics_input_force_diff_not_observed'
            evidence = 'actual_loco_ed changed but raw force arrays identical'
    else:
        layer = 'other_or_undetermined'
        evidence = 'see raw fields'
    return {
        'layer': layer,
        'evidence': evidence,
        'invalid_fields': invalid_fields,
        'controller_final_ed_max_abs_diff': ctrl_diff,
        'env_final_ed_max_abs_diff': env_diff,
        'actual_loco_ed_max_abs_diff': actual_diff,
        'force_max_abs_diffs': force_diffs,
        'safety_present': safety_present,
    }


def _rng_snapshot():
    return {
        'torch': torch.get_rng_state().clone(),
        'numpy': copy.deepcopy(np.random.get_state()),
        'python': random.getstate(),
    }


def _run_scripted_fork(spec, derived_cfg, slow_actions, seeds):
    fork_step = int(spec['fork_step'])
    fork_ti = int(spec['fork_ti'])
    total_steps = fork_step + 1
    prefix_req = dict(spec['prefix_request'])
    reqs = {'base': dict(spec['base_request']),
            'variant': dict(spec['variant_request'])}
    request_tables = {'base': {}, 'variant': {}}
    for arm in ('base', 'variant'):
        for s in range(total_steps):
            for ti in (1, 2):
                if s == fork_step and ti == fork_ti:
                    req = reqs[arm]
                else:
                    req = prefix_req
                request_tables[arm][f'{s},{ti}'] = _jsonable(req)
    diff_keys = [k for k in sorted(request_tables['base'])
                 if request_tables['base'][k] != request_tables['variant'][k]]
    expected_key = f'{fork_step},{fork_ti}'
    arms = {}
    for arm in ('base', 'variant'):
        torch.manual_seed(seeds['torch'])
        np.random.seed(seeds['numpy'])
        random.seed(seeds['python'])
        env = TrainFleetEnv(copy.deepcopy(derived_cfg))
        try:
            for tr in env.trains:
                tr.dynamics.trace_forces = True
            obs0, _ = env.reset(options={'speed': 60.0 / 3.6})
            def make_provider(arm_name):
                def provider(env_, ti, obs, detail, raw_step):
                    key = f'{int(raw_step)},{int(ti)}'
                    return dict(request_tables[arm_name][key])
                return provider
            env.set_fast_chase_provider(make_provider(arm))
            steps_data = [{
                'step': -1,
                'obs_before': np.asarray(obs0, dtype=float).copy(),
                'state_before': _snapshot_env(env),
                'rng_after': _rng_snapshot(),
                'state_after': None,
                'obs_after': None,
                'events': [],
            }]
            obs = obs0
            actions = np.asarray(slow_actions, dtype=np.float32)
            for s in range(total_steps):
                state_before = _snapshot_env(env)
                obs_before = np.asarray(obs, dtype=float).copy()
                obs, reward, term, trunc, info = env.step(actions)
                evs = [_jsonable(ev) for ev in info.get('fast_chase_events', [])]
                step_errors = [e for ev in evs for e in _validate_event_complete(ev)]
                if step_errors:
                    raise ValueError(f'{spec["name"]} {arm} step {s} '
                                     f'incomplete events: {step_errors}')
                steps_data.append({
                    'step': int(s),
                    'obs_before': obs_before,
                    'state_before': state_before,
                    'reward': float(reward),
                    'terminated': bool(term),
                    'truncated': bool(trunc),
                    'obs_after': np.asarray(obs, dtype=float).copy(),
                    'state_after': _snapshot_env(env),
                    'rng_after': _rng_snapshot(),
                    'events': evs,
                    'safety_events_last': _simple_copy(
                        [getattr(tr.safety, 'last_events', [])
                         for tr in env.trains]),
                })
                if term or trunc:
                    break
            arms[arm] = {
                'steps_data': steps_data,
                'provider_kind': 'scripted_injection',
                'request_table': request_tables[arm],
                'request_table_digest': _stable_hash(request_tables[arm]),
            }
        finally:
            env.close()
    base, var = arms['base'], arms['variant']
    prefork_checks = []
    prefork_ok = True
    # compare reset/initial state
    init_cmp = {
        'step': -1,
        'obs_before': compare_values(
            base['steps_data'][0]['obs_before'],
            var['steps_data'][0]['obs_before']),
        'state_before': compare_values(
            base['steps_data'][0]['state_before'],
            var['steps_data'][0]['state_before'],
            allow_none=True, allow_empty=True),
        'rng_after_reset': compare_values(
            base['steps_data'][0]['rng_after'],
            var['steps_data'][0]['rng_after'],
            allow_none=True, allow_empty=True),
    }
    init_cmp['equal'] = bool(
        init_cmp['obs_before']['equal'] and init_cmp['state_before']['equal']
        and init_cmp['rng_after_reset']['equal'])
    prefork_checks.append(init_cmp)
    if not init_cmp['equal']:
        prefork_ok = False
    prefix_state_digests = {
        'base': [_stable_hash(base['steps_data'][0]['state_before'])],
        'variant': [_stable_hash(var['steps_data'][0]['state_before'])],
    }
    for s in range(total_steps):
        bstep = base['steps_data'][s + 1]
        vstep = var['steps_data'][s + 1]
        if s < fork_step:
            cmp = {
                'step': s,
                'obs_after': compare_values(bstep['obs_after'], vstep['obs_after']),
                'state_after': compare_values(
                    bstep['state_after'], vstep['state_after'],
                    allow_none=True, allow_empty=True),
                'rng_after': compare_values(
                    bstep['rng_after'], vstep['rng_after'],
                    allow_none=True, allow_empty=True),
                'events': compare_values(
                    bstep['events'], vstep['events'],
                    allow_none=True, allow_empty=True),
                'reward': compare_values(bstep['reward'], vstep['reward']),
                'terminated': compare_values(
                    bstep['terminated'], vstep['terminated']),
                'truncated': compare_values(
                    bstep['truncated'], vstep['truncated']),
            }
            cmp['equal'] = bool(
                cmp['obs_after']['equal'] and cmp['state_after']['equal']
                and cmp['rng_after']['equal']
                and cmp['events']['equal'] and cmp['reward']['equal']
                and cmp['terminated']['equal'] and cmp['truncated']['equal'])
            prefork_checks.append(cmp)
            prefix_state_digests['base'].append(
                _stable_hash(bstep['state_after']))
            prefix_state_digests['variant'].append(
                _stable_hash(vstep['state_after']))
            if not cmp['equal']:
                prefork_ok = False
    fb = base['steps_data'][fork_step + 1]
    fv = var['steps_data'][fork_step + 1]
    before_cmp = {
        'step': fork_step,
        'obs_before': compare_values(fb['obs_before'], fv['obs_before']),
        'state_before': compare_values(
            fb['state_before'], fv['state_before'],
            allow_none=True, allow_empty=True),
        'rng_before': compare_values(
            base['steps_data'][fork_step]['rng_after'],
            var['steps_data'][fork_step]['rng_after'],
            allow_none=True, allow_empty=True),
    }
    before_cmp['equal'] = bool(
        before_cmp['obs_before']['equal'] and before_cmp['state_before']['equal']
        and before_cmp['rng_before']['equal'])
    if not before_cmp['equal']:
        prefork_ok = False
    ev_b = {int(ev['ti']): ev for ev in fb['events']}
    ev_v = {int(ev['ti']): ev for ev in fv['events']}
    pair_records = {}
    same_state_flags = {}
    for ti in sorted(set(ev_b) & set(ev_v)):
        same_state = bool(ti == fork_ti or fork_ti == 2)
        same_state_flags[str(ti)] = same_state
        pair_records[str(ti)] = _paired_event_diff(ev_b[ti], ev_v[ti], same_state)
    ctrl_b = ev_b.get(fork_ti)
    ctrl_v = ev_v.get(fork_ti)
    fork_obs_equal = bool(
        ctrl_b is not None and ctrl_v is not None
        and compare_values(ctrl_b['obs'], ctrl_v['obs'])['equal']
        and compare_values(ctrl_b['obs_detail'], ctrl_v['obs_detail'])['equal']
        and compare_values(ctrl_b['coord_vmin_adj'],
                           ctrl_v['coord_vmin_adj'])['equal'])
    pair_ctrl = pair_records[str(fork_ti)]
    classification = _classify_pair(pair_ctrl)
    structural_checks = {
        'prefork_prefix_equal': bool(prefork_ok),
        'fork_prestep_state_equal': bool(before_cmp['equal']),
        'fork_controlled_column_obs_equal': bool(fork_obs_equal),
        'request_tables_differ_only_one_point': bool(diff_keys == [expected_key]),
    }
    return {
        'name': spec['name'],
        'description': spec['description'],
        'provider_kind': 'scripted_injection',
        'fork_step': fork_step,
        'fork_ti': fork_ti,
        'prefix_request': _jsonable(prefix_req),
        'base_request': _jsonable(spec['base_request']),
        'variant_request': _jsonable(spec['variant_request']),
        'request_diff_keys': diff_keys,
        'expected_request_diff_key': expected_key,
        'slow_actions': _jsonable(slow_actions),
        'seeds': dict(seeds),
        'prefork_checks': prefork_checks,
        'fork_prestep_check': before_cmp,
        'prefix_state_digests': prefix_state_digests,
        'paired_events': pair_records,
        'paired_same_state_flags': same_state_flags,
        'classification': classification,
        'structural_checks': structural_checks,
        'base_steps_data': base['steps_data'],
        'variant_steps_data': var['steps_data'],
        'base_request_table': base['request_table'],
        'variant_request_table': var['request_table'],
    }


def _summarize_scenario_for_json(scn):
    # Keep raw step data for events file separately; summary keeps structure
    # and paired diffs (which already include raw force arrays).
    out = {k: v for k, v in scn.items()
           if k not in ('base_steps_data', 'variant_steps_data')}
    out['classification'] = scn['classification']
    out['structural_checks'] = scn['structural_checks']
    return _jsonable(out)


def _force_diffs_valid_and_zero(pair):
    for name in D3_FORCE_FIELDS:
        field = pair['fields'].get(name, {})
        if not field.get('valid'):
            return False
        if field.get('max_abs_diff') is None or \
                field['max_abs_diff'] != 0.0:
            return False
    return True


def _scenario_expected_checks(scn):
    name = scn['name']
    pair = scn['paired_events'][str(scn['fork_ti'])]
    cls = scn['classification']
    fields = pair['fields']
    checks = dict(scn['structural_checks'])
    all_force_valid = all(
        fields.get(k, {}).get('valid') for k in D3_FORCE_FIELDS)
    if name in ('open', 'amplitude', 'revoke'):
        actual = fields.get('actual_loco_ed', {})
        ed_force = fields.get('actual_ed_n', {})
        checks['reaches_physics_input_and_force'] = bool(
            cls['layer'] == 'reaches_physics_input_and_force'
            and actual.get('valid')
            and actual.get('max_abs_diff') is not None
            and actual['max_abs_diff'] > 0.0
            and ed_force.get('valid')
            and ed_force.get('max_abs_diff') is not None
            and ed_force['max_abs_diff'] > 0.0
            and all_force_valid)
    elif name == 'protection_override':
        ctrl = fields.get('controller_final_ed', {})
        env = fields.get('env_final_ed', {})
        actual = fields.get('actual_loco_ed', {})
        ctrl_changed = bool(
            ctrl.get('valid') and ctrl.get('max_abs_diff') is not None
            and ctrl['max_abs_diff'] > 0.0) or bool(
            env.get('valid') and env.get('max_abs_diff') is not None
            and env['max_abs_diff'] > 0.0)
        checks['controller_instruction_changed'] = ctrl_changed
        checks['safety_evidence_present'] = bool(
            pair['safety_events']['base'] and pair['safety_events']['variant']
            and pair['actions_modified']['base'] is True
            and pair['actions_modified']['variant'] is True)
        checks['safety_layer_override_detected'] = bool(
            cls['layer'] == 'canceled_at_safety_layer_or_post_controller_projection'
            and actual.get('valid')
            and actual.get('max_abs_diff') is not None
            and actual['max_abs_diff'] == 0.0
            and _force_diffs_valid_and_zero(pair)
            and checks['safety_evidence_present'])
    elif name == 'tail_canceled_at_controller':
        decoded = fields.get('decoded_v_bound_min', {})
        ctrl = fields.get('controller_final_ed', {})
        env = fields.get('env_final_ed', {})
        actual = fields.get('actual_loco_ed', {})
        checks['decoded_changed'] = bool(
            decoded.get('valid') and decoded.get('max_abs_diff') is not None
            and decoded['max_abs_diff'] > 0.0)
        checks['controller_output_evidence'] = bool(
            ctrl.get('valid') and env.get('valid'))
        checks['controller_output_unchanged'] = bool(
            cls['layer'] == 'canceled_at_or_before_controller_output'
            and ctrl.get('max_abs_diff') == 0.0
            and env.get('max_abs_diff') == 0.0
            and actual.get('valid')
            and actual.get('max_abs_diff') == 0.0
            and _force_diffs_valid_and_zero(pair))
    return checks


def _run_network_provider_probe(kind, derived_cfg):
    torch.manual_seed(20261220)
    np.random.seed(20261220)
    random.seed(20261220)
    env = TrainFleetEnv(copy.deepcopy(derived_cfg))
    try:
        for tr in env.trains:
            tr.dynamics.trace_forces = True
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        meta = {
            'provider_kind': kind,
            'supply': env.follower_chase_fast_supply,
        }
        if kind == 'real_fast_network':
            fast = FastChaseAgent(
                num_followers=2, v_min=float(env.v_min), v_max=float(env.v_max),
                device='cpu', rng_seed=20261220)
            h = hashlib.sha256()
            for k in sorted(fast.policy.state_dict()):
                h.update(k.encode('utf-8'))
                h.update(fast.policy.state_dict()[k].detach().cpu().numpy().tobytes())
            for k in sorted(fast.value.state_dict()):
                h.update(k.encode('utf-8'))
                h.update(fast.value.state_dict()[k].detach().cpu().numpy().tobytes())
            meta.update({
                'network_class': 'FastChaseAgent',
                'network_initialization': 'random_orthogonal_seed_20261220',
                'trained': False,
                'rng_seed': 20261220,
                'deterministic': False,
                'policy_weight_sha256': h.hexdigest(),
                'network_source_note': 'no trained fast checkpoint exists in '
                                       'the repository; this is a reproducible '
                                       'random-initialized FastChaseAgent output',
            })
            provider = LearnedFastProvider(
                fast, env, deterministic=False, store=False)
            env.set_fast_chase_provider(provider)
            meta['provider_type'] = type(env._fast_chase_callback).__name__
            meta['provider_supply_attr'] = getattr(
                env._fast_chase_callback, 'supply', None)
        elif kind == 'rule_provider':
            provider = RuleFastProvider(env)
            env.set_fast_chase_provider(provider)
            meta['provider_type'] = type(env._fast_chase_callback).__name__
            meta['provider_supply_attr'] = getattr(
                env._fast_chase_callback, 'supply', None)
        else:
            raise ValueError(kind)
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        events = []
        steps_data = []
        max_expert_diff = 0.0
        for s in range(4):
            state_before = _snapshot_env(env)
            obs_before = np.asarray(obs, dtype=float).copy()
            obs, reward, term, trunc, info = env.step(actions)
            evs = [_jsonable(ev) for ev in info.get('fast_chase_events', [])]
            for ev in evs:
                errs = _validate_event_complete(ev)
                if errs:
                    raise ValueError(f'{kind} step {s} incomplete event: {errs}')
                ev_meta = dict(ev)
                ev_meta['event_origin'] = kind
                ev_meta['step'] = int(ev['step'])
                events.append(ev_meta)
                if kind == 'rule_provider':
                    lab = expert_label_from_detail(
                        ev['obs_detail'], float(env.v_min), float(env.v_max))
                    max_expert_diff = max(
                        max_expert_diff,
                        abs(float(ev['b']) - float(int(lab['b']))),
                        abs(float(ev['v_req_mps']) - float(lab['v_req_mps'])))
            steps_data.append({
                'step': int(s),
                'obs_before': obs_before,
                'state_before': state_before,
                'reward': float(reward),
                'terminated': bool(term),
                'truncated': bool(trunc),
                'obs_after': np.asarray(obs, dtype=float).copy(),
                'state_after': _snapshot_env(env),
                'events': evs,
            })
            if term or trunc:
                break
        checks = {
            'four_events_per_step_or_stopped': bool(
                len(events) == 2 * len(steps_data)),
            'all_events_complete': bool(all(
                not _validate_event_complete(ev) for ev in events)),
            'provider_type_expected': bool(
                meta.get('provider_type') ==
                ('LearnedFastProvider' if kind == 'real_fast_network'
                 else 'RuleFastProvider')),
        }
        if kind == 'rule_provider':
            checks['rule_events_match_expert_labels'] = bool(
                max_expert_diff <= 1e-9)
        if kind == 'real_fast_network':
            checks['events_have_log_prob'] = bool(all(
                ev.get('log_prob') is not None
                and np.isfinite(float(ev['log_prob'])) for ev in events))
            checks['events_have_binary_switch'] = bool(all(
                int(ev['b']) in (0, 1) for ev in events))
        return {
            'pass': bool(all(checks.values())),
            'checks': checks,
            'metadata': meta,
            'max_rule_expert_label_diff': float(max_expert_diff),
            'events': events,
            'steps_data': steps_data,
        }
    finally:
        env.close()


def _run_sampling_gae_probe():
    def _bundle(rng_seed=5, batch_size=1):
        slow = MAPPOAgent(
            num_drones=3, obs_per_drone=12, act_per_drone=2, device='cpu',
            critic='per_agent', decision_interval=10, physics_dt=0.1,
            epochs=1, batch_size=batch_size)
        fast = FastChaseAgent(
            num_followers=2, v_min=11.111, v_max=75.0 / 3.6, device='cpu',
            epochs=1, batch_size=batch_size, rng_seed=rng_seed)
        return DualRateFleetAgent(slow, fast, 'learned')

    def _small_cfg(**overrides):
        cfg = {
            'num_trains': 3, 'consist_preset': '10kt_1plus0',
            'grade_profile': 'long_downhill', 'target_speed': 20.0,
            'decompose': 'loco_ed_ab', 'record_ed_audit': True,
            'follower_chase_fast_policy': True,
            'follower_chase_fast_supply': 'learned',
        }
        cfg.update(overrides)
        return cfg

    results = {}
    counts = {}
    for n_steps in (1, 9, 10, 11):
        env = TrainFleetEnv(_small_cfg(max_steps=n_steps))
        bundle = _bundle(rng_seed=5, batch_size=1000)
        try:
            inter = DualRateFleetInteraction(
                bundle, env, num_agents=3, act_dim=2, decision_interval=10)
            obs, _ = env.reset(options={'speed': 60.0 / 3.6})
            slow_decisions = 0
            raw_reward = 0.0
            done = False
            step = 0
            while not done and step < n_steps:
                env_act, value, aux = inter.act(obs)
                slow_decisions += 1
                acc = 0.0
                term = trunc = False
                info = None
                for _ in range(10):
                    nxt, r_step, term, trunc, info = env.step(env_act)
                    acc += r_step
                    raw_reward += r_step
                    step += 1
                    _done = bool(term or trunc or step >= n_steps)
                    inter.observe_raw_step(r_step, _done, info)
                    if term or trunc or step >= n_steps:
                        break
                done = bool(term or trunc or step >= n_steps)
                inter.observe(obs, env_act, value, nxt, acc, done, info, aux)
                obs = nxt
            fast_entries = len(bundle.fast.buffer_states or [])
            slow_entries = len(bundle.slow.buffer_states or [])
            counts[str(n_steps)] = {
                'slow_decisions': slow_decisions,
                'expected_slow_decisions': int(math.ceil(n_steps / 10.0)),
                'slow_entries': slow_entries,
                'slow_rows': slow_entries * 3,
                'expected_slow_rows': 3 * int(math.ceil(n_steps / 10.0)),
                'fast_entries': fast_entries,
                'fast_rows': fast_entries * 2,
                'expected_fast_rows': 2 * n_steps,
                'fast_row_shape': (
                    list(np.asarray(bundle.fast.buffer_states[0]).shape)
                    if fast_entries else None),
                'fast_last_done': (
                    bool(bundle.fast.buffer_dones[-1])
                    if bundle.fast.buffer_dones else None),
                'slow_last_done': (
                    bool(bundle.slow.buffer_dones[-1])
                    if bundle.slow.buffer_dones else None),
                'slow_reward_sum': float(sum(bundle.slow.buffer_rewards or [])),
                'fast_reward_sum': float(sum(bundle.fast.buffer_rewards or [])),
                'raw_reward_sum': float(raw_reward),
            }
        finally:
            env.close()
    results['sample_counts'] = counts
    results['sample_counts_ok'] = all(
        c['slow_decisions'] == c['expected_slow_decisions']
        and c['slow_entries'] == c['expected_slow_decisions']
        and c['slow_rows'] == c['expected_slow_rows']
        and c['fast_rows'] == c['expected_fast_rows']
        and c['fast_row_shape'] == [2, FAST_CHASE_OBS_DIM]
        and c['fast_last_done'] is True and c['slow_last_done'] is True
        and abs(c['slow_reward_sum'] - c['raw_reward_sum']) <= 1e-9
        and abs(c['fast_reward_sum'] - c['raw_reward_sum']) <= 1e-9
        for c in counts.values())
    agent = FastChaseAgent(
        num_followers=2, device='cpu', epochs=1, batch_size=2, rng_seed=13)
    obs = np.asarray(
        np.random.RandomState(7).randn(2, FAST_CHASE_OBS_DIM), dtype=np.float32)
    sample = agent.act(obs, deterministic=False)
    lp_re, _ = agent.get_log_prob_and_entropy(obs, sample['b'], sample['z'])
    lp_diff = float(np.max(np.abs(lp_re - sample['log_prob'])))
    lp_zero, _ = agent.get_log_prob_and_entropy(
        obs, np.zeros(2, dtype=np.int64),
        np.array([0.25, -0.25], dtype=np.float32))
    lp_shift, _ = agent.get_log_prob_and_entropy(
        obs, np.zeros(2, dtype=np.int64),
        np.array([7.5, -7.5], dtype=np.float32))
    results['log_prob'] = {
        'recompute_max_abs_diff': lp_diff,
        'off_placeholder_max_abs_diff': float(np.max(np.abs(lp_zero - lp_shift))),
        'recompute_ok': lp_diff <= 1e-5,
        'off_placeholder_ok': bool(np.array_equal(lp_zero, lp_shift)),
    }
    vals = np.array([[0.0], [1.0], [2.0]], dtype=float)
    rewards = np.array([0.0, 1.0, 2.0], dtype=float)
    masks = np.array([[True], [False], [True]], dtype=bool)
    dones = np.array([0.0, 0.0, 1.0], dtype=float)
    adv1, ret1 = agent.compute_gae(rewards, vals, dones, masks)
    vals2 = vals.copy()
    vals2[1, 0] = 1000.0
    adv2, ret2 = agent.compute_gae(rewards, vals2, dones, masks)
    results['gae'] = {
        'masked_value_perturb_active_adv_diff': float(np.max(np.abs(adv1 - adv2))),
        'masked_value_perturb_active_ret_diff': float(
            np.max(np.abs(ret1[masks] - ret2[masks]))),
        'masked_row_ret_follows_own_value': float(
            abs((ret2[1, 0] - vals2[1, 0]) - (ret1[1, 0] - vals[1, 0]))),
        'mask_zero_ok': bool(adv1[1, 0] == 0.0),
    }
    env = TrainFleetEnv(_small_cfg(max_steps=2))
    fast = FastChaseAgent(
        num_followers=2, device='cpu', epochs=1, batch_size=2, rng_seed=17)
    try:
        env.set_fast_chase_provider(
            LearnedFastProvider(fast, env, deterministic=False, store=False))
        env.reset(options={'speed': 60.0 / 3.6})
        _o, _r, _te, _tr, info = env.step(
            np.zeros((env.num_agents, 2), dtype=np.float32))
        evs = info.get('fast_chase_events', [])
        lp_ok = len(evs) == 2 and all(ev['log_prob'] is not None for ev in evs)
        max_lp_diff = 0.0
        for ev in evs:
            lp, _ent = fast.get_log_prob_and_entropy(
                np.asarray(ev['obs'], dtype=np.float32),
                np.asarray([ev['b']], dtype=np.int64),
                np.asarray([ev['z']], dtype=np.float32))
            max_lp_diff = max(max_lp_diff, abs(float(lp[0]) - float(ev['log_prob'])))
        results['learned_event_log_prob'] = {
            'event_count': len(evs),
            'ti': [int(ev['ti']) for ev in evs],
            'max_abs_diff': float(max_lp_diff),
            'ok': bool(lp_ok and max_lp_diff <= 1e-5
                       and [int(ev['ti']) for ev in evs] == [1, 2]),
        }
    finally:
        env.close()
    results['pass'] = bool(
        results['sample_counts_ok']
        and results['log_prob']['recompute_ok']
        and results['log_prob']['off_placeholder_ok']
        and results['gae']['masked_value_perturb_active_adv_diff'] == 0.0
        and results['gae']['masked_value_perturb_active_ret_diff'] == 0.0
        and results['gae']['masked_row_ret_follows_own_value'] == 0.0
        and results['gae']['mask_zero_ok']
        and results['learned_event_log_prob']['ok'])
    return results


def _run_serial_eval_resume_probe():
    def _make_bundle(rng_seed=5, batch_size=1):
        slow = MAPPOAgent(
            num_drones=3, obs_per_drone=12, act_per_drone=2, device='cpu',
            critic='per_agent', decision_interval=10, physics_dt=0.1,
            epochs=1, batch_size=batch_size)
        fast = FastChaseAgent(
            num_followers=2, v_min=11.111, v_max=75.0 / 3.6, device='cpu',
            epochs=1, batch_size=batch_size, rng_seed=rng_seed)
        return DualRateFleetAgent(slow, fast, 'learned')

    def _small_cfg(**overrides):
        cfg = {
            'num_trains': 3, 'consist_preset': '10kt_1plus0',
            'grade_profile': 'long_downhill', 'target_speed': 20.0,
            'decompose': 'loco_ed_ab', 'record_ed_audit': True,
            'follower_chase_fast_policy': True,
            'follower_chase_fast_supply': 'learned',
        }
        cfg.update(overrides)
        return cfg

    out = {}
    env_cfg = _small_cfg(max_steps=5)
    worker_bundle = _make_bundle(rng_seed=5)
    payload = worker_bundle.weights_payload()
    cfg = ExperimentConfig(seed=2, decision_interval=10)
    env = TrainFleetEnv(dict(env_cfg))
    fixed_slow = np.zeros((3, 2), dtype=np.float32)
    inter = DualRateFleetInteraction(
        worker_bundle, env, num_agents=3, act_dim=2, decision_interval=10)
    inter.act = lambda obs: (
        fixed_slow, np.zeros(3, dtype=np.float32),
        (np.zeros((3, 12), dtype=np.float32),
         np.zeros((3, 2), dtype=np.float32),
         np.zeros(3, dtype=np.float32)))
    old_w = dict(parallel_rollout._W)
    try:
        parallel_rollout._W.clear()
        parallel_rollout._W.update(
            env=env, agent=worker_bundle, inter=inter, cfg=cfg)
        res = parallel_rollout._rollout_once(
            payload, 60.0 / 3.6, 5, 123)
        fast_buf = res['fast_buffer']
        worker_transitions = res['transitions']
    finally:
        parallel_rollout._W.clear()
        parallel_rollout._W.update(old_w)
        env.close()
    env2 = TrainFleetEnv(dict(env_cfg))
    bundle2 = _make_bundle(rng_seed=5)
    bundle2.load_weights_payload(payload)
    inter2 = DualRateFleetInteraction(
        bundle2, env2, num_agents=3, act_dim=2, decision_interval=10)
    try:
        inter2.act = lambda obs: (
            fixed_slow, np.zeros(3, dtype=np.float32),
            (np.zeros((3, 12), dtype=np.float32),
             np.zeros((3, 2), dtype=np.float32),
             np.zeros(3, dtype=np.float32)))
        torch.manual_seed(123)
        np.random.seed(123)
        random.seed(123)
        bundle2.reseed_fast_sampling((123 + 104729) % (2 ** 31 - 1))
        env2.max_steps = 5
        obs2, _ = env2.reset(options={'speed': 60.0 / 3.6})
        for i in range(5):
            _nxt, r_step, term, trunc, info = env2.step(fixed_slow)
            done = bool(term or trunc or i == 4)
            inter2.observe_raw_step(r_step, done, info)
            if done:
                break
        serial_buf = bundle2.export_fast_buffer() or []
    finally:
        env2.close()
    buf_cmp = compare_values(fast_buf, serial_buf, allow_none=False,
                             allow_empty=False)
    out['serial_parallel'] = {
        'worker_fast_samples': len(fast_buf),
        'serial_fast_samples': len(serial_buf),
        'buffer_equal': bool(buf_cmp['equal'] and len(fast_buf) == len(serial_buf)),
        'buffer_first_diff': buf_cmp['first_diff'],
        'buffer_max_abs_diff': buf_cmp['max_abs_diff'],
        'worker_transitions': len(worker_transitions),
    }
    bundle3 = _make_bundle(rng_seed=9)
    env3 = TrainFleetEnv(_small_cfg(max_steps=2))
    try:
        inter3 = DualRateFleetInteraction(
            bundle3, env3, num_agents=3, act_dim=2, decision_interval=10,
            deterministic_eval=True, store_fast=False)
        obs3, _ = env3.reset(options={'speed': 60.0 / 3.6})
        t_before = torch.get_rng_state().clone()
        np_before = copy.deepcopy(np.random.get_state())
        py_before = random.getstate()
        fast_t_before = bundle3.fast._rng.get_state().clone()
        fast_np_before = copy.deepcopy(bundle3.fast._np_rng.get_state())
        a1, v1, aux1 = inter3.act(obs3)
        a2, v2, aux2 = inter3.act(obs3)
        rng_unchanged = (
            torch.equal(t_before, torch.get_rng_state())
            and np.array_equal(np_before[1], np.random.get_state()[1])
            and np_before[2:] == np.random.get_state()[2:]
            and py_before == random.getstate()
            and torch.equal(fast_t_before, bundle3.fast._rng.get_state())
            and np.array_equal(fast_np_before[1],
                               bundle3.fast._np_rng.get_state()[1])
            and fast_np_before[2:] == bundle3.fast._np_rng.get_state()[2:])
        out['deterministic_eval'] = {
            'actions_equal': bool(np.array_equal(a1, a2)),
            'value_equal': bool(np.array_equal(v1, v2)),
            'log_prob_equal': bool(np.array_equal(aux1[2], aux2[2])),
            'rng_unchanged': bool(rng_unchanged),
        }
    finally:
        env3.close()
    torch.manual_seed(123)
    np.random.seed(123)
    random.seed(123)
    src = _make_bundle(rng_seed=13)
    obs_slow = np.ones(36, dtype=np.float32)
    obs_fast = np.ones((2, FAST_CHASE_OBS_DIM), dtype=np.float32)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / 'dual.pt')
        src.save(path)
        expected_slow = src.slow.select_actions(obs_slow, deterministic=False)[0]
        expected_fast = src.fast.act(obs_fast, deterministic=False)
        torch.manual_seed(947)
        np.random.seed(947)
        random.seed(947)
        dst = _make_bundle(rng_seed=99)
        dst.load(path)
        got_slow = dst.slow.select_actions(obs_slow, deterministic=False)[0]
        got_fast = dst.fast.act(obs_fast, deterministic=False)
        out['resume'] = {
            'slow_action_equal': bool(np.array_equal(expected_slow, got_slow)),
            'fast_b_equal': bool(np.array_equal(expected_fast['b'], got_fast['b'])),
            'fast_z_equal': bool(np.array_equal(expected_fast['z'], got_fast['z'])),
            'fast_log_prob_equal': bool(np.array_equal(
                expected_fast['log_prob'], got_fast['log_prob'])),
            'value_norm_equal': bool(
                dst.fast.value_norm.count == src.fast.value_norm.count
                and dst.slow.value_norm.count == src.slow.value_norm.count),
        }
    out['pass'] = bool(
        out['serial_parallel']['buffer_equal']
        and out['deterministic_eval']['actions_equal']
        and out['deterministic_eval']['value_equal']
        and out['deterministic_eval']['log_prob_equal']
        and out['deterministic_eval']['rng_unchanged']
        and out['resume']['slow_action_equal']
        and out['resume']['fast_b_equal']
        and out['resume']['fast_z_equal']
        and out['resume']['fast_log_prob_equal']
        and out['resume']['value_norm_equal'])
    return out


def _validate_d3_event(ev, idx, shapes, vmin, vmax):
    errors = []
    p = f'events[{idx}]'
    if not isinstance(ev, dict):
        _add_err(errors, p, 'not_dict')
        return errors
    required = (
        'step', 'ti', 'b', 'v_req_mps', 'coord_vmin_adj',
        'decoded_v_bound_min', 'v_req_clipped_mps', 'obs', 'obs_detail',
        'controller_baseline_ed', 'controller_baseline_ab',
        'controller_final_ed', 'env_final_ed', 'env_final_ab',
        'actual_loco_ed', 'actions_modified', 'ab_safety_vetoed',
        'safety_events', 'actual_tractive_n', 'actual_ed_n', 'actual_air_n',
        'actual_coupler_interface_n',
    )
    for key in required:
        if key not in ev:
            _add_err(errors, f'{p}.{key}', 'missing')
    if errors:
        return errors
    _strict_int(ev['step'], f'{p}.step', errors, minimum=0)
    ti = _strict_int(ev['ti'], f'{p}.ti', errors, allowed=(1, 2))
    b = _strict_int(ev['b'], f'{p}.b', errors, allowed=(0, 1))
    if 'column' in ev:
        if ti is None:
            _add_err(errors, f'{p}.column', 'cannot_verify_with_invalid_ti')
        else:
            expected_col = 'middle' if ti == 1 else 'tail'
            if ev['column'] != expected_col:
                _add_err(errors, f'{p}.column',
                         f'column_mismatch:{ev["column"]}!={expected_col}')
    if 'obs_fields' in ev:
        if not isinstance(ev['obs_fields'], (list, tuple)) or \
                list(ev['obs_fields']) != list(FAST_CHASE_OBS_FIELDS):
            _add_err(errors, f'{p}.obs_fields', 'obs_fields_mismatch')
    if 'scenario_step' in ev:
        _strict_int(ev['scenario_step'], f'{p}.scenario_step', errors,
                    minimum=0)
    if 'fork_ti' in ev:
        _strict_int(ev['fork_ti'], f'{p}.fork_ti', errors, allowed=(1, 2))
    vreq = _strict_finite_scalar(
        ev['v_req_mps'], f'{p}.v_req_mps', errors)
    coord = _strict_finite_scalar(
        ev['coord_vmin_adj'], f'{p}.coord_vmin_adj', errors)
    dec = _strict_finite_scalar(
        ev['decoded_v_bound_min'], f'{p}.decoded_v_bound_min', errors)
    if b is not None and vreq is not None and coord is not None and \
            dec is not None:
        clip_expected = float(np.clip(vreq, vmin, vmax))
        clipped = ev['v_req_clipped_mps']
        if b == 0:
            if clipped is not None:
                _add_err(errors, f'{p}.v_req_clipped_mps',
                         'off_request_must_have_none_clipped')
            expected_dec = coord
        else:
            if clipped is None:
                _add_err(errors, f'{p}.v_req_clipped_mps',
                         'on_request_missing_clipped')
                expected_dec = None
            else:
                clip_val = _strict_finite_scalar(
                    clipped, f'{p}.v_req_clipped_mps', errors)
                if clip_val is not None and \
                        abs(clip_val - clip_expected) > 1e-9:
                    _add_err(errors, f'{p}.v_req_clipped_mps',
                             f'clip_mismatch:{clip_val}!={clip_expected}')
                expected_dec = max(coord, clip_expected - vmin)
        if expected_dec is not None and abs(dec - expected_dec) > 1e-7:
            _add_err(errors, f'{p}.decoded_v_bound_min',
                     f'decode_mismatch:{dec}!={expected_dec}')
    _check_finite_array(
        ev['obs'], f'{p}.obs', errors, shape=(FAST_CHASE_OBS_DIM,))
    if not isinstance(ev['obs_detail'], dict) or not ev['obs_detail']:
        _add_err(errors, f'{p}.obs_detail', 'missing_or_empty')
    for key in ('controller_baseline_ed', 'controller_baseline_ab',
                'controller_final_ed', 'env_final_ed', 'env_final_ab',
                'actual_loco_ed'):
        _check_finite_array(
            ev[key], f'{p}.{key}', errors, shape=(shapes['locos'],))
    for key in ('actions_modified', 'ab_safety_vetoed'):
        if not isinstance(ev[key], bool):
            _add_err(errors, f'{p}.{key}', 'not_bool')
    if not isinstance(ev['safety_events'], list) or not all(
            isinstance(x, str) for x in ev['safety_events']):
        _add_err(errors, f'{p}.safety_events', 'not_list_of_str')
    for key, n in (
        ('actual_tractive_n', shapes['vehicles']),
        ('actual_ed_n', shapes['vehicles']),
        ('actual_air_n', shapes['vehicles']),
        ('actual_coupler_interface_n', shapes['couplers']),
    ):
        _check_finite_array(ev[key], f'{p}.{key}', errors, shape=(n,))
    return errors


def _canonical_event_for_compare(ev):
    keys = (
        'step', 'ti', 'b', 'v_req_mps', 'v_req_clipped_mps',
        'coord_vmin_adj', 'decoded_v_bound_min', 'obs', 'obs_detail',
        'controller_baseline_ed', 'controller_baseline_ab',
        'controller_final_ed', 'env_final_ed', 'env_final_ab',
        'actual_loco_ed', 'actions_modified', 'ab_safety_vetoed',
        'safety_events', 'actual_tractive_n', 'actual_ed_n', 'actual_air_n',
        'actual_coupler_interface_n',
    )
    return {k: ev.get(k) for k in keys}


def judge_d3_events(events, scenarios_meta, env_cfg):
    """Offline strict judge for archived or synthetic D3 event records."""
    shapes = _expected_env_shapes(env_cfg)
    vmin = float(env_cfg['v_min'])
    vmax = float(env_cfg['v_max'])
    errors = []
    if not isinstance(events, list) or not events:
        _add_err(errors, 'events', 'missing_or_empty')
        return {
            'pass': False, 'checks': {}, 'errors': errors,
            'first_error': errors[0], 'scenario_checks': {},
        }
    for idx, ev in enumerate(events):
        errors.extend(_validate_d3_event(ev, idx, shapes, vmin, vmax))
    if errors:
        return {
            'pass': False, 'checks': {'events_all_valid': False},
            'errors': errors, 'first_error': errors[0],
            'scenario_checks': {},
        }
    origins = {}
    for idx, ev in enumerate(events):
        origins.setdefault(ev.get('event_origin'), []).append((idx, ev))
    allowed_origins = {'scripted_injection', 'real_fast_network', 'rule_provider'}
    for origin in origins:
        if origin not in allowed_origins:
            _add_err(errors, f'events[{origins[origin][0][0]}].event_origin',
                     f'unknown_origin:{origin!r}')
    # Validate learned/rule event sequence: 4 steps x [ti1, ti2] = 8 events.
    provider_checks = {}
    for origin in ('real_fast_network', 'rule_provider'):
        group = origins.get(origin, [])
        seq = [(int(ev['step']), int(ev['ti'])) for _idx, ev in group]
        expected_seq = [(s, ti) for s in range(4) for ti in (1, 2)]
        ok_count = len(group) == len(expected_seq)
        ok_seq = seq == expected_seq
        provider_checks[origin] = {
            'count': len(group), 'expected_count': len(expected_seq),
            'sequence_ok': ok_seq,
        }
        if not ok_count:
            _add_err(errors, f'events.{origin}',
                     f'count:{len(group)}!={len(expected_seq)}')
        elif not ok_seq:
            bad_i = next(i for i, (a, b) in enumerate(zip(seq, expected_seq))
                         if a != b)
            _add_err(errors, f'events.{origin}[{bad_i}].(step,ti)',
                     f'order:{seq[bad_i]}!={expected_seq[bad_i]}')
    for name in REQUIRED_D3_SCENARIOS:
        if not isinstance(scenarios_meta, dict) or name not in scenarios_meta:
            _add_err(errors, f'scenarios.{name}', 'missing')
    if errors:
        return {
            'pass': False,
            'checks': {'events_all_valid': len(errors) == 0},
            'errors': errors, 'first_error': errors[0],
            'scenario_checks': {}, 'provider_checks': provider_checks,
        }
    scripted = [ev for ev in events if ev.get('event_origin') == 'scripted_injection']
    checks = {
        'events_all_valid': True,
        'unknown_origins_absent': True,
        'real_fast_network_sequence_valid': bool(
            provider_checks['real_fast_network']['sequence_ok']),
        'rule_provider_sequence_valid': bool(
            provider_checks['rule_provider']['sequence_ok']),
    }
    scenario_checks = {}
    classifications = {}
    expected_total_scripted = 0
    for name in REQUIRED_D3_SCENARIOS:
        meta = scenarios_meta[name]
        if not isinstance(meta, dict):
            _add_err(errors, f'scenarios.{name}', 'not_dict')
            scenario_checks[name] = {
                'prefork_prefix_equal': False,
                'fork_controlled_column_obs_equal': False,
                'request_tables_differ_only_one_point': False,
                'events_count_and_column_order_valid': False,
                'requests_match_configured_table': False,
            }
            continue
        fork_step = _strict_int(
            meta.get('fork_step'), f'scenarios.{name}.fork_step', errors,
            minimum=0)
        fork_ti = _strict_int(
            meta.get('fork_ti'), f'scenarios.{name}.fork_ti', errors,
            allowed=(1, 2))
        meta_bad = fork_step is None or fork_ti is None
        clean_reqs = {}
        for label in ('prefix_request', 'base_request', 'variant_request'):
            req = meta.get(label)
            if not isinstance(req, dict) or 'b' not in req or \
                    'v_req_mps' not in req:
                _add_err(errors, f'scenarios.{name}.{label}', 'malformed')
                meta_bad = True
                continue
            rb = _strict_int(
                req['b'], f'scenarios.{name}.{label}.b', errors,
                allowed=(0, 1))
            rv = _strict_finite_scalar(
                req['v_req_mps'], f'scenarios.{name}.{label}.v_req_mps',
                errors)
            if rb is None or rv is None:
                meta_bad = True
                continue
            clean_reqs[label] = {'b': rb, 'v_req_mps': rv}
        if meta_bad:
            scenario_checks[name] = {
                'prefork_prefix_equal': False,
                'fork_controlled_column_obs_equal': False,
                'request_tables_differ_only_one_point': False,
                'events_count_and_column_order_valid': False,
                'requests_match_configured_table': False,
            }
            continue
        prefix = clean_reqs['prefix_request']
        base_req = clean_reqs['base_request']
        variant_req = clean_reqs['variant_request']
        derived_tables = {'base': {}, 'variant': {}}
        for arm in ('base', 'variant'):
            req_fork = base_req if arm == 'base' else variant_req
            for s in range(fork_step + 1):
                for ti in (1, 2):
                    key = f'{s},{ti}'
                    req = req_fork if (s == fork_step and ti == fork_ti) \
                        else prefix
                    derived_tables[arm][key] = {
                        'b': req['b'],
                        'v_req_mps': req['v_req_mps'],
                    }
        for meta_key in ('base_request_table', 'variant_request_table'):
            if meta_key in meta and meta[meta_key] is not None:
                arm = 'base' if meta_key.startswith('base') else 'variant'
                cmp = compare_values(
                    meta[meta_key], derived_tables[arm],
                    allow_none=False, allow_empty=False)
                if not cmp['equal']:
                    _add_err(errors, f'scenarios.{name}.{meta_key}',
                             f'metadata_request_table_mismatch:{cmp["first_diff"]}')
        diff_keys = [k for k in sorted(derived_tables['base'])
                     if derived_tables['base'][k] != derived_tables['variant'][k]]
        expected_fork_key = f'{fork_step},{fork_ti}'
        scenario_total = 2 * (fork_step + 1) * 2
        expected_total_scripted += scenario_total
        structural = {
            'request_tables_differ_only_one_point': bool(
                diff_keys == [expected_fork_key]),
        }
        if not structural['request_tables_differ_only_one_point']:
            _add_err(errors, f'scenarios.{name}.request_diff_keys',
                     f'{diff_keys}!=[{expected_fork_key}]')
        # Group events preserving file order.
        grouped = {}
        for ev in scripted:
            if ev.get('scenario') == name:
                grouped.setdefault(ev.get('arm'), []).append(ev)
        arm_events = {}
        expected_seq = [(s, ti) for s in range(fork_step + 1) for ti in (1, 2)]
        order_ok = True
        request_match_ok = True
        for arm in ('base', 'variant'):
            evs = grouped.get(arm, [])
            arm_events[arm] = evs
            seq = [(e['step'], e['ti']) for e in evs]
            if len(evs) != len(expected_seq):
                order_ok = False
                _add_err(errors, f'scenarios.{name}.{arm}.count',
                         f'{len(evs)}!={len(expected_seq)}')
            if seq != expected_seq:
                order_ok = False
                _add_err(errors, f'scenarios.{name}.{arm}.column_order',
                         'events_order_mismatch')
            for idx_e, ev in enumerate(evs):
                s, ti = expected_seq[idx_e] if idx_e < len(expected_seq) \
                    else (ev['step'], ev['ti'])
                if 'scenario_step' in ev and ev['scenario_step'] != s:
                    _add_err(errors, f'scenarios.{name}.{arm}[{idx_e}]',
                             'scenario_step_mismatch')
                if 'fork_ti' in ev and ev['fork_ti'] != fork_ti:
                    _add_err(errors, f'scenarios.{name}.{arm}[{idx_e}]',
                             'fork_ti_mismatch')
                req = derived_tables[arm].get(f'{s},{ti}')
                if req is not None:
                    if ev['b'] != req['b'] or \
                            abs(float(ev['v_req_mps']) - req['v_req_mps']) > 1e-9:
                        request_match_ok = False
                        _add_err(
                            errors,
                            f'scenarios.{name}.{arm}.step{s}.ti{ti}.request',
                            f'actual_request_mismatch:'
                            f'{(ev["b"], ev["v_req_mps"])}!={req}')
        if order_ok:
            structural['events_count_and_column_order_valid'] = True
        else:
            structural['events_count_and_column_order_valid'] = False
        if request_match_ok:
            structural['requests_match_configured_table'] = True
        else:
            structural['requests_match_configured_table'] = False
        # Prefix event equality and fork controlled observation equality.
        prefix_ok = True
        for s in range(fork_step):
            for ti in (1, 2):
                be = next((e for e in arm_events['base']
                           if e['step'] == s and e['ti'] == ti), None)
                ve = next((e for e in arm_events['variant']
                           if e['step'] == s and e['ti'] == ti), None)
                if be is None or ve is None:
                    prefix_ok = False
                    _add_err(errors, f'scenarios.{name}.prefix.step{s}.ti{ti}',
                             'missing_event')
                    continue
                cmp = compare_values(
                    _canonical_event_for_compare(be),
                    _canonical_event_for_compare(ve),
                    allow_none=True, allow_empty=True)
                if not cmp['equal']:
                    prefix_ok = False
                    _add_err(errors, f'scenarios.{name}.prefix.step{s}.ti{ti}',
                             f'prefix_mismatch:{cmp["first_diff"]}')
        structural['prefork_prefix_equal'] = bool(prefix_ok)
        fb = {e['ti']: e for e in arm_events['base']
              if e['step'] == fork_step}
        fv = {e['ti']: e for e in arm_events['variant']
              if e['step'] == fork_step}
        ctrl_b = fb.get(fork_ti)
        ctrl_v = fv.get(fork_ti)
        obs_ok = bool(
            ctrl_b is not None and ctrl_v is not None
            and compare_values(ctrl_b['obs'], ctrl_v['obs'])['equal']
            and compare_values(ctrl_b['obs_detail'],
                               ctrl_v['obs_detail'])['equal']
            and compare_values(ctrl_b['coord_vmin_adj'],
                               ctrl_v['coord_vmin_adj'])['equal'])
        structural['fork_controlled_column_obs_equal'] = obs_ok
        if not obs_ok:
            _add_err(errors, f'scenarios.{name}.fork_obs',
                     'controlled_observation_mismatch')
        pre_meta = meta.get('fork_prestep_check')
        if isinstance(pre_meta, dict) and 'equal' in pre_meta:
            structural['fork_prestep_state_evidence_ok'] = bool(
                pre_meta.get('equal'))
            if not pre_meta.get('equal'):
                _add_err(errors, f'scenarios.{name}.fork_prestep_check',
                         'archived_fork_prestep_state_not_equal')
        if ctrl_b is None or ctrl_v is None:
            _add_err(errors, f'scenarios.{name}.fork_controlled_event',
                     'missing_event')
            scenario_checks[name] = dict(structural)
            continue
        pair_records = {}
        for ti in (1, 2):
            if ti in fb and ti in fv:
                pair_records[str(ti)] = _paired_event_diff(
                    fb[ti], fv[ti], bool(ti == fork_ti or fork_ti == 2))
        pair_ctrl = pair_records[str(fork_ti)]
        classification = _classify_pair(pair_ctrl)
        classifications[name] = classification
        scn_for_checks = {
            'name': name, 'fork_ti': fork_ti,
            'paired_events': pair_records,
            'classification': classification,
            'structural_checks': structural,
        }
        sc = _scenario_expected_checks(scn_for_checks)
        scenario_checks[name] = sc
        for ck, ok in sc.items():
            if not ok:
                _add_err(errors, f'scenarios.{name}.{ck}', 'failed')
        # Additional strict pair-field validity for all columns at fork step.
        for ti, pr in pair_records.items():
            for fname, field in pr['fields'].items():
                if not field.get('valid'):
                    _add_err(errors,
                             f'scenarios.{name}.pair[{ti}].{fname}',
                             f"invalid_diff:{field.get('first_diff')}")
        folder = scn_for_checks['paired_events'][str(fork_ti)]
        for fname in D3_FORCE_FIELDS:
            field = folder['fields'].get(fname, {})
            if not field.get('valid'):
                _add_err(errors,
                         f'scenarios.{name}.controlled.{fname}',
                         f"invalid_force_diff:{field.get('first_diff')}")
    checks['scripted_event_count_matches_config'] = bool(
        len(scripted) == expected_total_scripted)
    if len(scripted) != expected_total_scripted:
        _add_err(errors, 'events.scripted_injection.count',
                 f'{len(scripted)}!={expected_total_scripted}')
    checks['all_scenarios_structural'] = bool(all(
        all(scenario_checks.get(name, {}).get(k, False) for k in (
            'prefork_prefix_equal',
            'fork_controlled_column_obs_equal',
            'request_tables_differ_only_one_point',
            'events_count_and_column_order_valid',
            'requests_match_configured_table'))
        for name in REQUIRED_D3_SCENARIOS))
    checks['open_reaches_physics'] = bool(
        scenario_checks.get('open', {}).get('reaches_physics_input_and_force'))
    checks['amplitude_reaches_physics'] = bool(
        scenario_checks.get('amplitude', {}).get(
            'reaches_physics_input_and_force'))
    checks['revoke_reaches_physics'] = bool(
        scenario_checks.get('revoke', {}).get('reaches_physics_input_and_force'))
    checks['protection_override_safety_layer'] = bool(
        scenario_checks.get('protection_override', {}).get(
            'controller_instruction_changed')
        and scenario_checks.get('protection_override', {}).get(
            'safety_layer_override_detected'))
    checks['tail_canceled_at_controller'] = bool(
        scenario_checks.get('tail_canceled_at_controller', {}).get(
            'decoded_changed')
        and scenario_checks.get('tail_canceled_at_controller', {}).get(
            'controller_output_unchanged'))
    for name, sc in scenario_checks.items():
        for check_name, ok in sc.items():
            if not ok and not any(
                    e['path'] == f'scenarios.{name}.{check_name}'
                    for e in errors):
                _add_err(errors, f'scenarios.{name}.{check_name}', 'failed')
    first_error = errors[0] if errors else None
    if first_error is None:
        for k, v in checks.items():
            if not v:
                first_error = {'path': k, 'reason': 'check_failed'}
                break
    return {
        'pass': bool(all(checks.values()) and first_error is None),
        'checks': checks,
        'scenario_checks': scenario_checks,
        'scenario_classifications': classifications,
        'provider_checks': provider_checks,
        'event_count': len(events),
        'scripted_event_count': len(scripted),
        'expected_scripted_event_count': expected_total_scripted,
        'errors': errors,
        'first_error': first_error,
        'shapes': shapes,
        'v_min': vmin,
        'v_max': vmax,
    }


def probe_d3():
    """Run default D3 collection, then apply the shared strict event judge."""
    derived_learned, _orig, _changed = _derive_h1_config('learned')
    vmin = float(derived_learned['v_min'])
    vmax = float(derived_learned['v_max'])
    slow_actions = np.zeros((3, 2), dtype=np.float32)
    seeds = {'torch': 0, 'numpy': 0, 'python': 0}
    specs = [
        {
            'name': 'open',
            'description': 'fork at step 3 middle column: off -> on (v_req=v_min+5)',
            'fork_step': 3, 'fork_ti': 1,
            'prefix_request': {'b': 0, 'v_req_mps': 15.0},
            'base_request': {'b': 0, 'v_req_mps': 15.0},
            'variant_request': {'b': 1, 'v_req_mps': vmin + 5.0},
        },
        {
            'name': 'amplitude',
            'description': 'fork at step 3 middle column: on mid -> on max',
            'fork_step': 3, 'fork_ti': 1,
            'prefix_request': {'b': 0, 'v_req_mps': 15.0},
            'base_request': {'b': 1, 'v_req_mps': vmin + 5.0},
            'variant_request': {'b': 1, 'v_req_mps': vmax},
        },
        {
            'name': 'revoke',
            'description': 'fork at step 3 middle column after on prefix: keep on -> revoke off',
            'fork_step': 3, 'fork_ti': 1,
            'prefix_request': {'b': 1, 'v_req_mps': vmin + 5.0},
            'base_request': {'b': 1, 'v_req_mps': vmin + 5.0},
            'variant_request': {'b': 0, 'v_req_mps': 15.0},
        },
        {
            'name': 'protection_override',
            'description': 'fork at step 1 middle column: on mid vs on max; '
                           'difference reaches controller/env but safety ETCS '
                           'sets actual ED to 0.75 in both arms',
            'fork_step': 1, 'fork_ti': 1,
            'prefix_request': {'b': 0, 'v_req_mps': 15.0},
            'base_request': {'b': 1, 'v_req_mps': vmin + 5.0},
            'variant_request': {'b': 1, 'v_req_mps': vmax},
        },
        {
            'name': 'tail_canceled_at_controller',
            'description': 'fork at step 3 tail column: off -> on mid; decoder '
                           'changes but controller_final_ed stays 0',
            'fork_step': 3, 'fork_ti': 2,
            'prefix_request': {'b': 0, 'v_req_mps': 15.0},
            'base_request': {'b': 0, 'v_req_mps': 15.0},
            'variant_request': {'b': 1, 'v_req_mps': vmin + 5.0},
        },
    ]
    scenarios = {}
    all_events = []
    all_pairs = {}
    scenario_checks = {}
    for spec in specs:
        scn = _run_scripted_fork(spec, derived_learned, slow_actions, seeds)
        # collect raw events from both arms
        for arm, key in (('base', 'base_steps_data'),
                         ('variant', 'variant_steps_data')):
            for step in scn[key]:
                for ev in step['events']:
                    ev2 = dict(ev)
                    ev2.update({
                        'event_origin': 'scripted_injection',
                        'scenario': spec['name'],
                        'arm': arm,
                        'scenario_step': int(step['step']),
                        'fork_ti': int(spec['fork_ti']),
                    })
                    all_events.append(_jsonable(ev2))
        all_pairs[spec['name']] = {
            'fork_step': int(spec['fork_step']),
            'fork_ti': int(spec['fork_ti']),
            'prefix_request': _jsonable(spec['prefix_request']),
            'base_request': _jsonable(spec['base_request']),
            'variant_request': _jsonable(spec['variant_request']),
            'slow_actions': _jsonable(slow_actions),
            'seeds': dict(seeds),
            'provider_kind': 'scripted_injection',
            'paired_events': scn['paired_events'],
            'paired_same_state_flags': scn['paired_same_state_flags'],
            'classification': scn['classification'],
            'structural_checks': scn['structural_checks'],
            'first_diff_checks': scn['prefork_checks'],
            'fork_prestep_check': scn['fork_prestep_check'],
            'classification_fork_only_note': (
                'Raw pre-fork events are in d3_events.json; paired diff here '
                'is at the single fork control step.'),
        }
        exp_checks = _scenario_expected_checks(scn)
        scenario_checks[spec['name']] = exp_checks
        scenarios[spec['name']] = _summarize_scenario_for_json(scn)
    learned_probe = _run_network_provider_probe('real_fast_network', derived_learned)
    for ev in learned_probe['events']:
        ev2 = dict(ev)
        ev2.update({'event_origin': 'real_fast_network',
                    'network_source': learned_probe['metadata']})
        all_events.append(_jsonable(ev2))
    rule_derived, _orig, _changed = _derive_h1_config('rule')
    rule_probe = _run_network_provider_probe('rule_provider', rule_derived)
    for ev in rule_probe['events']:
        ev2 = dict(ev)
        ev2.update({'event_origin': 'rule_provider'})
        all_events.append(_jsonable(ev2))
    # Raw step state snapshots for learned/rule providers are kept in events
    # and in the summary metadata; full step data saved separately.
    sampling = _run_sampling_gae_probe()
    serial_eval_resume = _run_serial_eval_resume_probe()
    event_judge = judge_d3_events(all_events, scenarios, derived_learned)
    checks = {
        'all_scenarios_structural': bool(all(
            all(scenario_checks[name].get(k, True)
                for k in ('prefork_prefix_equal', 'fork_prestep_state_equal',
                          'fork_controlled_column_obs_equal',
                          'request_tables_differ_only_one_point'))
            for name in scenario_checks)),
        'open_reaches_physics': bool(scenario_checks['open'].get(
            'reaches_physics_input_and_force')),
        'amplitude_reaches_physics': bool(scenario_checks['amplitude'].get(
            'reaches_physics_input_and_force')),
        'revoke_reaches_physics': bool(scenario_checks['revoke'].get(
            'reaches_physics_input_and_force')),
        'protection_override_safety_layer': bool(scenario_checks['protection_override'].get(
            'controller_instruction_changed')
            and scenario_checks['protection_override'].get(
                'safety_layer_override_detected')),
        'tail_canceled_at_controller': bool(scenario_checks['tail_canceled_at_controller'].get(
            'decoded_changed')
            and scenario_checks['tail_canceled_at_controller'].get(
                'controller_output_unchanged')),
        'real_fast_network_probe_pass': bool(learned_probe['pass']),
        'rule_provider_probe_pass': bool(rule_probe['pass']),
        'sampling_masks_log_prob_gae': bool(sampling['pass']),
        'serial_parallel': bool(serial_eval_resume['serial_parallel']['buffer_equal']),
        'deterministic_eval': bool(
            serial_eval_resume['deterministic_eval']['actions_equal']
            and serial_eval_resume['deterministic_eval']['value_equal']
            and serial_eval_resume['deterministic_eval']['log_prob_equal']
            and serial_eval_resume['deterministic_eval']['rng_unchanged']),
        'resume': bool(
            serial_eval_resume['resume']['slow_action_equal']
            and serial_eval_resume['resume']['fast_b_equal']
            and serial_eval_resume['resume']['fast_z_equal']
            and serial_eval_resume['resume']['fast_log_prob_equal']
            and serial_eval_resume['resume']['value_norm_equal']),
        'strict_event_judge_pass': bool(event_judge['pass']),
    }
    first_error = None
    if not event_judge['pass']:
        first_error = event_judge.get('first_error') or {
            'path': 'D3.event_judge', 'reason': 'failed'}
    if first_error is None:
        for check_name, ok in checks.items():
            if not ok:
                first_error = {'path': check_name, 'reason': 'check_failed'}
                break
    return {
        'pass': bool(all(checks.values())),
        'stage': 'D3',
        'checks': checks,
        'first_error': first_error,
        'errors': event_judge.get('errors', []),
        'event_judge': event_judge,
        'scenario_checks': scenario_checks,
        'scenarios_summary': scenarios,
        'learned_network_probe': {
            'pass': learned_probe['pass'],
            'checks': learned_probe['checks'],
            'metadata': learned_probe['metadata'],
            'events_count': len(learned_probe['events']),
        },
        'rule_provider_probe': {
            'pass': rule_probe['pass'],
            'checks': rule_probe['checks'],
            'metadata': rule_probe['metadata'],
            'events_count': len(rule_probe['events']),
            'max_rule_expert_label_diff': rule_probe['max_rule_expert_label_diff'],
        },
        'sampling_gae_probe': sampling,
        'serial_parallel_eval_resume': serial_eval_resume,
        '_all_events': all_events,
        '_all_pairs': all_pairs,
        'caveat': 'H1 fixed-prefix local mechanism probes only; not a peak/'
                  'safety/full-route/training result',
    }


def _write_json(path: Path, obj):
    path.write_text(json.dumps(_jsonable(obj), ensure_ascii=False, indent=2),
                    encoding='utf-8')


def _write_evidence(evidence_dir: Path, d1, d2, d3, payload, legacy_env_path):
    evidence_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(H1_YAML, evidence_dir / 'h1_experiment.yaml')
    if 'derived_env_cfg_learned' in d1:
        _write_json(evidence_dir / 'config_diff_learned.json',
                    d1.get('config_diff_learned'))
        _write_json(evidence_dir / 'config_diff_rule.json',
                    d1.get('config_diff_rule'))
        yaml.safe_dump(d1['derived_env_cfg_learned'],
                       (evidence_dir / 'derived_config_learned.yaml').open(
                           'w', encoding='utf-8'), sort_keys=False)
        yaml.safe_dump(d1['derived_env_cfg_rule'],
                       (evidence_dir / 'derived_config_rule.yaml').open(
                           'w', encoding='utf-8'), sort_keys=False)
    _write_json(evidence_dir / 'input_sha256.json', d1.get('input_sha256', {}))
    _write_json(evidence_dir / 'd1_result.json', d1)
    if d2 is not None:
        raw_npz = d2.pop('_raw_npz', {})
        raw_records = d2.pop('_raw_records', None)
        if raw_npz:
            np.savez_compressed(evidence_dir / 'd2_raw_arrays.npz', **raw_npz)
        if raw_records is not None:
            _write_json(evidence_dir / 'd2_raw_records.json', raw_records)
        _write_json(evidence_dir / 'd2_result_and_first_diffs.json', d2)
    if d3 is not None:
        events = d3.pop('_all_events', [])
        pairs = d3.pop('_all_pairs', {})
        _write_json(evidence_dir / 'd3_events.json', events)
        _write_json(evidence_dir / 'd3_pairs.json', pairs)
        _write_json(evidence_dir / 'd3_result.json', d3)
    _write_json(evidence_dir / 'probe_summary.json', payload)
    if legacy_env_path is not None and Path(legacy_env_path).is_file():
        dst = evidence_dir / 'reference_train_fleet_env_83b2b53.py'
        if Path(legacy_env_path).resolve() != dst.resolve():
            shutil.copyfile(legacy_env_path, dst)
    meta = {
        'argv': sys.argv,
        'cwd': str(Path.cwd()),
        'python': sys.version,
        'torch': torch.__version__,
        'cuda_available': bool(torch.cuda.is_available()),
        'approval_basis': d1.get('approval_basis'),
        'h1_yaml': d1.get('h1_yaml'),
        'h1_yaml_sha256': d1.get('h1_yaml_sha256'),
        'probe_script': str(Path(__file__).resolve()),
        'probe_script_sha256': _sha256(Path(__file__).resolve()),
        'legacy_env_path': str(legacy_env_path) if legacy_env_path else None,
        'legacy_env_sha256': (d1.get('legacy_env_sha256')),
        'overall_pass': bool(payload.get('overall_pass')),
        'skipped_stages': payload.get('skipped_stages', []),
    }
    _write_json(evidence_dir / 'run_meta.json', meta)


def run_pipeline(approval_basis, evidence_dir=None, legacy_env_path=None, *,
                 process_table=None, own_pid=None, ps_runner=None,
                 git_reader=None, d1_fn=None, d2_fn=None, d3_fn=None):
    if d1_fn is None:
        d1 = probe_d1(
            approval_basis, legacy_env_path, process_table=process_table,
            own_pid=own_pid, ps_runner=ps_runner, git_reader=git_reader)
    else:
        d1 = d1_fn(approval_basis, legacy_env_path)
    payload = {
        'scope': {
            'requested_scope': 'D1-D3 local supplementary probes per RESULT '
                               'checklist items 1-4',
            'approval_basis': d1.get('approval_basis'),
            'training': False,
            'full_route_evaluation': False,
            'bc_fitting': False,
            'cloud': False,
        },
        'D1': d1,
        'D2': None,
        'D3': None,
        'skipped_stages': [],
        'overall_pass': False,
        'exit_code': 1,
    }
    gate = d1.get('execution_gate', {})
    d1_ok = bool(d1.get('pass'))
    process_ok = bool(gate.get('process_check_available')) and \
        bool(gate.get('no_process_conflict'))
    if not d1_ok or not process_ok:
        payload['skipped_stages'] = ['D2', 'D3']
        payload['abort_reason'] = (
            'D1 precheck failed or process check unavailable/conflict: '
            f'd1_pass={d1_ok}, process_check_available='
            f'{gate.get("process_check_available")}, '
            f'no_process_conflict={gate.get("no_process_conflict")}')
        if evidence_dir is not None:
            _write_evidence(Path(evidence_dir), d1, None, None, payload,
                            legacy_env_path)
        return payload
    d2 = (d2_fn or probe_d2)(legacy_env_path)
    payload['D2'] = d2
    if not d2.get('pass'):
        payload['skipped_stages'] = ['D3']
        payload['abort_reason'] = 'D2 failed; D3 skipped'
        if evidence_dir is not None:
            _write_evidence(Path(evidence_dir), d1, d2, None, payload,
                            legacy_env_path)
        return payload
    d3 = (d3_fn or probe_d3)()
    payload['D3'] = d3
    payload['overall_pass'] = bool(d1['pass'] and d2['pass'] and d3['pass'])
    payload['exit_code'] = 0 if payload['overall_pass'] else 1
    if evidence_dir is not None:
        _write_evidence(Path(evidence_dir), d1, d2, d3, payload,
                        legacy_env_path)
    return payload


def run_offline_review(archive_dir, evidence_dir=None):
    """Offline judge replay on archived records + synthetic negative injections.

    Does not import or instantiate TrainFleetEnv, does not run a simulation
    probe, and never writes to ``archive_dir``.
    """
    archive_dir = Path(archive_dir)
    d2_records = json.loads(
        (archive_dir / 'd2_raw_records.json').read_text(encoding='utf-8'))
    d3_events = json.loads(
        (archive_dir / 'd3_events.json').read_text(encoding='utf-8'))
    d3_result = json.loads(
        (archive_dir / 'd3_result.json').read_text(encoding='utf-8'))
    h1_yaml = yaml.safe_load(
        (archive_dir / 'h1_experiment.yaml').read_text(encoding='utf-8'))
    h1_cfg = h1_yaml['env_cfg']
    d3_meta = d3_result['scenarios_summary']
    legacy_ref = archive_dir / 'reference_train_fleet_env_83b2b53.py'

    archive_hashes = {}
    for name in ('d2_raw_records.json', 'd3_events.json', 'd3_result.json',
                 'd3_pairs.json', 'h1_experiment.yaml',
                 'reference_train_fleet_env_83b2b53.py',
                 'derived_config_learned.yaml', 'derived_config_rule.yaml'):
        p = archive_dir / name
        if p.is_file():
            archive_hashes[name] = _sha256(p)

    # D1 offline process-table / legacy-reference / entry call-count checks.
    own_pid = 424242
    self_line = f'{own_pid} python scripts/probes/chase_dual_rate_d_probe.py --x'
    other_probe = '515151 python scripts/probes/chase_dual_rate_d_probe.py --x'
    training_line = '626262 python run_training.py --experiment x.yaml'
    eval_line = '737373 python scripts/evaluation/evaluate_decompose.py --x'
    process_cases = {
        'own_pid_only_clean': {
            'table': self_line,
            'expected': [],
        },
        'other_probe_detected': {
            'table': self_line + '\n' + other_probe,
            'expected': [other_probe],
        },
        'training_and_eval_detected': {
            'table': '\n'.join([self_line, training_line, eval_line]),
            'expected': [training_line, eval_line],
        },
    }
    process_checks = {}
    for case, spec in process_cases.items():
        active = _active_training_processes(
            process_table=spec['table'], own_pid=own_pid)
        process_checks[case] = {
            'expected': spec['expected'],
            'actual': active,
            'pass': active == spec['expected'],
        }

    def _unavailable_ps():
        raise RuntimeError('simulated ps unavailable')

    unavailable = _active_training_processes(
        process_table=None, own_pid=own_pid, ps_runner=_unavailable_ps)
    process_checks['process_check_unavailable'] = {
        'expected': None, 'actual': unavailable,
        'pass': unavailable is None,
    }
    legacy_valid = verify_legacy_reference(legacy_ref)
    with tempfile.TemporaryDirectory() as tmp:
        bad_ref = Path(tmp) / 'bad_reference.py'
        bad_ref.write_bytes(legacy_ref.read_bytes() + b'\n# tampered\n')
        legacy_bad = verify_legacy_reference(bad_ref)
        side_effect_sentinel = Path(tmp) / 'imported.txt'
        malicious = Path(tmp) / 'malicious.py'
        malicious.write_text(
            'from pathlib import Path\n'
            f'Path({str(side_effect_sentinel)!r}).write_text("imported")\n',
            encoding='utf-8')
        legacy_cls, legacy_mod = _load_legacy_env_class(malicious)
        bad_ref_import_blocked = (
            legacy_cls is None and legacy_mod is None
            and not side_effect_sentinel.exists())
        # Wrong-file and conflict entry call-count checks using real preflight.
        d1_cases = {}
        for case_name, kwargs in (
            ('conflict_process', dict(
                legacy_env_path=str(legacy_ref),
                process_table=self_line + '\n' + other_probe,
                own_pid=own_pid)),
            ('unavailable_process', dict(
                legacy_env_path=str(legacy_ref), ps_runner=_unavailable_ps,
                own_pid=own_pid)),
            ('wrong_legacy_reference', dict(
                legacy_env_path=str(bad_ref), process_table=self_line,
                own_pid=own_pid)),
        ):
            calls = {'D2': 0, 'D3': 0}

            def _d1_fn(basis, lg, _kwargs=kwargs):
                return d1_preflight(basis, **{**_kwargs})

            def _d2_fn(lg, _calls=calls):
                _calls['D2'] += 1
                return {'pass': True}

            def _d3_fn(_calls=calls):
                _calls['D3'] += 1
                return {'pass': True}

            p = run_pipeline(
                'offline-review', legacy_env_path=str(legacy_ref),
                d1_fn=_d1_fn, d2_fn=_d2_fn, d3_fn=_d3_fn)
            pre = p['D1']
            d1_cases[case_name] = {
                'D1_pass': bool(pre.get('pass')),
                'skipped_stages': p.get('skipped_stages'),
                'd2_calls': calls['D2'], 'd3_calls': calls['D3'],
                'pass': bool(
                    not pre.get('pass')
                    and p.get('skipped_stages') == ['D2', 'D3']
                    and calls['D2'] == 0 and calls['D3'] == 0),
            }
        # D2 failure => D3 zero calls, using actual evaluate_d2_records.
        mutated_d2 = copy.deepcopy(d2_records)
        mutated_d2['legacy_old_path'] = mutated_d2['legacy_old_path'][:-1]
        calls = {'D2': 0, 'D3': 0}

        def _d1_pass_fn(basis, lg):
            pre = d1_preflight(
                basis, str(legacy_ref), process_table=self_line,
                own_pid=own_pid)
            return pre

        def _d2_fail_fn(lg):
            calls['D2'] += 1
            res = evaluate_d2_records(mutated_d2, steps=4, env_cfg=h1_cfg)
            res['stage'] = 'D2'
            return res

        def _d3_count_fn():
            calls['D3'] += 1
            return {'pass': True}

        p_d2fail = run_pipeline(
            'offline-review', legacy_env_path=str(legacy_ref),
            d1_fn=_d1_pass_fn, d2_fn=_d2_fail_fn, d3_fn=_d3_count_fn)
        d1_cases['d2_failure_skips_d3'] = {
            'D1_pass': bool(p_d2fail['D1'].get('pass')),
            'D2_pass': bool(p_d2fail['D2'].get('pass')),
            'skipped_stages': p_d2fail.get('skipped_stages'),
            'd2_calls': calls['D2'], 'd3_calls': calls['D3'],
            'pass': bool(
                not p_d2fail['D2'].get('pass')
                and p_d2fail.get('skipped_stages') == ['D3']
                and calls['D2'] == 1 and calls['D3'] == 0),
        }
        d1_positive_preflight = d1_preflight(
            'offline-review', str(legacy_ref), process_table=self_line,
            own_pid=own_pid)
    d1_checks = {
        'process_table_checks': process_checks,
        'legacy_reference_valid_archived': bool(legacy_valid['verified']),
        'legacy_reference_wrong_file_rejected': bool(
            not legacy_bad['verified']
            and 'legacy_reference_hash_mismatch' in legacy_bad['errors']),
        'legacy_wrong_file_not_imported': bool(bad_ref_import_blocked),
        'entry_call_count_checks': d1_cases,
        'd1_positive_preflight_pass': bool(d1_positive_preflight['pass']),
        'legacy_valid_detail': legacy_valid,
        'legacy_bad_detail': legacy_bad,
    }
    d1_offline_pass = bool(
        all(c['pass'] for c in process_checks.values())
        and d1_checks['legacy_reference_valid_archived']
        and d1_checks['legacy_reference_wrong_file_rejected']
        and d1_checks['legacy_wrong_file_not_imported']
        and all(c['pass'] for c in d1_cases.values())
        and d1_checks['d1_positive_preflight_pass'])

    # D2 offline positive and negative injections.
    d2_positive = evaluate_d2_records(
        copy.deepcopy(d2_records), steps=4, env_cfg=h1_cfg)
    d2_negatives = []

    def _run_d2_negative(name, mutator):
        rec = copy.deepcopy(d2_records)
        mutator(rec)
        res = evaluate_d2_records(rec, steps=4, env_cfg=h1_cfg)
        d2_negatives.append({
            'name': name,
            'expected_pass': False,
            'actual_pass': bool(res['pass']),
            'rejected_as_expected': bool(not res['pass']),
            'first_error': res['first_error'],
        })

    _run_d2_negative(
        'legacy_arm_missing_last_step',
        lambda rec: rec.__setitem__('legacy_old_path',
                                    rec['legacy_old_path'][:-1]))
    _run_d2_negative(
        'all_arms_ed_n_none_step1_middle',
        lambda rec: [rec[a][1]['state']['trains'][1].__setitem__('ed_n', None)
                     for a in rec])
    _run_d2_negative(
        'all_arms_air_n_empty_step1_tail',
        lambda rec: [rec[a][1]['state']['trains'][2].__setitem__('air_n', [])
                     for a in rec])
    _run_d2_negative(
        'all_arms_drop_tail_audit_step1',
        lambda rec: [rec[a][1]['ed_audit'].pop() for a in rec])
    _run_d2_negative(
        'all_arms_audit_missing_required_field',
        lambda rec: [rec[a][1]['ed_audit'][1].pop('env_final_ed')
                     for a in rec])
    _run_d2_negative(
        'all_arms_state_none_step1',
        lambda rec: [rec[a][1]['state']['trains'][0].__setitem__('pos', None)
                     for a in rec])
    d2_offline_pass = bool(
        d2_positive['pass']
        and all(c['rejected_as_expected'] for c in d2_negatives))

    # D3 offline positive and negative injections.
    d3_positive = judge_d3_events(
        copy.deepcopy(d3_events), copy.deepcopy(d3_meta), h1_cfg)
    d3_negatives = []

    def _find_event(evs, scenario, arm, step, ti):
        return next(
            e for e in evs
            if e.get('event_origin') == 'scripted_injection'
            and e.get('scenario') == scenario and e.get('arm') == arm
            and int(e['step']) == step and int(e['ti']) == ti)

    def _run_d3_negative(name, mutator):
        evs = copy.deepcopy(d3_events)
        meta = copy.deepcopy(d3_meta)
        mutator(evs, meta)
        res = judge_d3_events(evs, meta, h1_cfg)
        d3_negatives.append({
            'name': name,
            'expected_pass': False,
            'actual_pass': bool(res['pass']),
            'rejected_as_expected': bool(not res['pass']),
            'first_error': res['first_error'],
        })

    def _truncate_variant_air_open(evs, meta):
        ev = _find_event(evs, 'open', 'variant', 3, 1)
        ev['actual_air_n'] = ev['actual_air_n'][:-1]

    def _truncate_variant_air_protect(evs, meta):
        ev = _find_event(evs, 'protection_override', 'variant', 1, 1)
        ev['actual_air_n'] = ev['actual_air_n'][:-1]

    def _tail_add_one_n(evs, meta):
        ev = _find_event(evs, 'tail_canceled_at_controller', 'variant', 3, 2)
        ev['actual_ed_n'] = [ev['actual_ed_n'][0] + 1.0] + \
            ev['actual_ed_n'][1:]

    def _open_forces_equal(evs, meta):
        base = _find_event(evs, 'open', 'base', 3, 1)
        var = _find_event(evs, 'open', 'variant', 3, 1)
        for key in D3_FORCE_FIELDS:
            var[key] = copy.deepcopy(base[key])

    def _delete_event(evs, meta):
        idx = next(i for i, e in enumerate(evs)
                   if e.get('scenario') == 'amplitude'
                   and e.get('arm') == 'base'
                   and e.get('step') == 3 and e.get('ti') == 2)
        evs.pop(idx)

    def _wrong_request(evs, meta):
        ev = _find_event(evs, 'open', 'base', 0, 1)
        ev['v_req_mps'] = 15.5  # b=0: decode ignores target, request mismatches

    def _wrong_decode(evs, meta):
        ev = _find_event(evs, 'protection_override', 'variant', 1, 1)
        ev['decoded_v_bound_min'] = float(ev['decoded_v_bound_min']) + 1.0

    def _wrong_order(evs, meta):
        i = next(i for i, e in enumerate(evs)
                 if e.get('scenario') == 'open' and e.get('arm') == 'base')
        evs[i], evs[i + 1] = evs[i + 1], evs[i]

    _run_d3_negative('open_variant_air_truncated_last',
                     _truncate_variant_air_open)
    _run_d3_negative('protection_variant_air_truncated_last',
                     _truncate_variant_air_protect)
    _run_d3_negative('tail_variant_ed_force_plus_1N', _tail_add_one_n)
    _run_d3_negative('open_all_four_forces_equal', _open_forces_equal)
    _run_d3_negative('event_deleted_wrong_count', _delete_event)
    _run_d3_negative('wrong_actual_request', _wrong_request)
    _run_d3_negative('wrong_decoded_bound', _wrong_decode)
    _run_d3_negative('wrong_column_order', _wrong_order)

    def _missing_force(evs, meta):
        ev = _find_event(evs, 'open', 'variant', 3, 1)
        ev.pop('actual_air_n')

    _run_d3_negative('missing_air_force_field', _missing_force)

    def _none_force(evs, meta):
        ev = _find_event(evs, 'protection_override', 'variant', 1, 1)
        ev['actual_air_n'] = None

    _run_d3_negative('none_air_force_field', _none_force)
    d3_offline_pass = bool(
        d3_positive['pass']
        and all(c['rejected_as_expected'] for c in d3_negatives))

    overall = bool(d1_offline_pass and d2_offline_pass and d3_offline_pass)
    summary = {
        'mode': 'offline_review_archive_replay',
        'note': 'uses memory copies of archived evidence only; does not '
                'instantiate environments or rerun the probe',
        'archive_dir': str(archive_dir),
        'archive_input_sha256': archive_hashes,
        'torch_thread_settings': {
            'torch_num_threads': int(torch.get_num_threads()),
            'torch_num_interop_threads': int(torch.get_num_interop_threads()),
            'OMP_NUM_THREADS': os.environ.get('OMP_NUM_THREADS'),
            'MKL_NUM_THREADS': os.environ.get('MKL_NUM_THREADS'),
        },
        'D1_offline': {
            'pass': bool(d1_offline_pass),
            'checks': d1_checks,
        },
        'D2_offline': {
            'pass': bool(d2_offline_pass),
            'positive_archive_pass': bool(d2_positive['pass']),
            'positive_checks': d2_positive['checks'],
            'positive_first_error': d2_positive['first_error'],
            'negative_cases_total': len(d2_negatives),
            'negative_cases_rejected': sum(
                1 for c in d2_negatives if c['rejected_as_expected']),
        },
        'D3_offline': {
            'pass': bool(d3_offline_pass),
            'positive_archive_pass': bool(d3_positive['pass']),
            'positive_checks': d3_positive['checks'],
            'positive_scenario_checks': d3_positive['scenario_checks'],
            'positive_classifications': d3_positive.get(
                'scenario_classifications'),
            'positive_first_error': d3_positive['first_error'],
            'negative_cases_total': len(d3_negatives),
            'negative_cases_rejected': sum(
                1 for c in d3_negatives if c['rejected_as_expected']),
        },
        'negative_cases': {
            'D2': d2_negatives,
            'D3': d3_negatives,
        },
        'overall_pass': overall,
        'exit_code': 0 if overall else 1,
    }
    if evidence_dir is not None:
        out = Path(evidence_dir)
        out.mkdir(parents=True, exist_ok=True)
        _write_json(out / 'offline_review_summary.json', summary)
        _write_json(out / 'offline_negative_checks.json', {
            'D2': d2_negatives, 'D3': d3_negatives,
        })
        _write_json(out / 'thread_settings.json',
                    summary['torch_thread_settings'])
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--approval-basis', default=None,
                    help='user/owner approval basis text; recorded in evidence')
    ap.add_argument('--evidence-dir', type=Path, default=None,
                    help='new independent evidence directory')
    ap.add_argument('--legacy-env-path', type=Path, default=None,
                    help='independent old-path env wrapper extracted from git HEAD')
    ap.add_argument('--offline-review-archive', type=Path, default=None,
                    help='existing archive directory read-only for offline judge')
    ap.add_argument('--offline-review-out', type=Path, default=None,
                    help='new independent evidence directory for offline review')
    ns = ap.parse_args()
    if ns.offline_review_archive is not None:
        if ns.offline_review_out is None:
            ap.error('--offline-review-out is required with --offline-review-archive')
        summary = run_offline_review(
            ns.offline_review_archive, ns.offline_review_out)
        print(json.dumps(_jsonable({
            'mode': summary['mode'],
            'overall_pass': summary['overall_pass'],
            'exit_code': summary['exit_code'],
            'D1_offline_pass': summary['D1_offline']['pass'],
            'D2_offline_pass': summary['D2_offline']['pass'],
            'D3_offline_pass': summary['D3_offline']['pass'],
            'torch_thread_settings': summary['torch_thread_settings'],
            'negative_counts': {
                'D2_rejected': summary['D2_offline']['negative_cases_rejected'],
                'D2_total': summary['D2_offline']['negative_cases_total'],
                'D3_rejected': summary['D3_offline']['negative_cases_rejected'],
                'D3_total': summary['D3_offline']['negative_cases_total'],
            },
        }), ensure_ascii=False, indent=2))
        return int(summary['exit_code'])
    if not ns.approval_basis or not ns.approval_basis.strip():
        ap.error('--approval-basis must be non-empty')
    if ns.evidence_dir is None:
        ap.error('--evidence-dir is required in normal probe mode')
    payload = run_pipeline(
        ns.approval_basis, evidence_dir=ns.evidence_dir,
        legacy_env_path=ns.legacy_env_path)
    print(json.dumps(_jsonable({
        'overall_pass': payload['overall_pass'],
        'exit_code': payload['exit_code'],
        'skipped_stages': payload['skipped_stages'],
        'D1_pass': payload['D1']['pass'],
        'D2_pass': None if payload['D2'] is None else payload['D2']['pass'],
        'D3_pass': None if payload['D3'] is None else payload['D3']['pass'],
        'D1_checks': payload['D1'].get('checks'),
        'D2_checks': None if payload['D2'] is None else payload['D2'].get('checks'),
        'D3_checks': None if payload['D3'] is None else payload['D3'].get('checks'),
        'evidence_dir': str(ns.evidence_dir),
    }), ensure_ascii=False, indent=2))
    return int(payload['exit_code'])


if __name__ == '__main__':
    raise SystemExit(main())
