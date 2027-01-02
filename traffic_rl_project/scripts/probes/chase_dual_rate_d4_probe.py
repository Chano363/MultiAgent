"""D4 local short-window activity probe for the dual-rate fast-chase channel.

Runs the two pre-registered local arms once, serially (max 3000 physical
steps each, zero updates):
  * rule supply: real RuleFastProvider callback;
  * learned supply: untrained FastChaseAgent + real LearnedFastProvider.

Slow policy source is the fixed H1 checkpoint; both arms use the same start
state, protection settings, seeds and slow policy weights.  No scripted or
expert-filled fast action is used for the learned arm.  This probe is only an
activity / recording-completeness check; it is not a peak, safety, method or
full-route criterion.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import time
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
from src.evaluation.evaluate_decompose import probe_critic_mode  # noqa: E402
from src.trainer.dual_rate import (  # noqa: E402
    DualRateFleetAgent, LearnedFastProvider, RuleFastProvider,
    attach_fast_provider,
)
from src.trainer.specs.fast_chase_spec import expert_label_from_detail  # noqa: E402

H1_EXPERIMENT = (
    ROOT / 'outputs/checkpoints/formation_10kt_1plus108/'
    'handoff_traction_s2_20261218_100404/H1/experiment.yaml')
H1_CHECKPOINT = (
    ROOT / 'outputs/checkpoints/formation_10kt_1plus108/'
    'handoff_traction_s2_20261218_100404/H1/mappo_fleet_best_dec_ad2_cp_seed2.pt')
REVIEW_ROOT = ROOT / 'outputs/logs/review'
D4_FILES = (
    'd4_preflight.json', 'd4_run_meta.json', 'd4_summary.json',
    'd4_rule_meta.json', 'd4_rule_steps.json', 'd4_rule_events.npz',
    'd4_learned_meta.json', 'd4_learned_steps.json', 'd4_learned_events.npz',
    'h1_experiment.yaml',
)
SLOW_CHECKPOINT_KEYS = (
    'src/environments/train_fleet_env.py',
    'src/trainer/dual_rate.py',
    'src/algorithms/fast_chase_agent.py',
    'src/algorithms/mappo_agent.py',
    'src/safety_layer.py',
    'src/controllers/multi_loco_controller.py',
    'src/trainer/specs/fast_chase_spec.py',
    'src/evaluation/evaluate_decompose.py',
)


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, Path):
        return str(obj)
    if torch.is_tensor(obj):
        return obj.detach().cpu().tolist()
    if isinstance(obj, (bool, int, float, str)) or obj is None:
        return obj
    return repr(obj)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _array_sha256(arr):
    return hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest()


def _write_json(path, obj):
    Path(path).write_text(
        json.dumps(_jsonable(obj), ensure_ascii=False, indent=2),
        encoding='utf-8')


def _input_hashes(experiment, checkpoint):
    files = [experiment, checkpoint]
    files += [ROOT / rel for rel in SLOW_CHECKPOINT_KEYS]
    files += [ROOT / 'configs/experiments/formation_ed_ab_3train_1plus108.yaml']
    files += [ROOT / 'scripts/probes/chase_dual_rate_d4_probe.py']
    out = {}
    missing = []
    for p in files:
        p = Path(p)
        if not p.is_absolute():
            p = ROOT / p
        rel = str(p.relative_to(ROOT)).replace('\\', '/') if p.is_relative_to(
            ROOT) else str(p)
        if not p.is_file():
            missing.append(rel)
        else:
            out[rel] = _sha256_file(p)
    return out, missing


def check_active_processes():
    """Return process-table check; exclude only this process PID."""
    try:
        proc = subprocess.run(
            ['ps', '-eo', 'pid,args'], capture_output=True, text=True,
            check=True, timeout=15)
        out = proc.stdout
    except Exception as exc:
        return {'available': False, 'error': f'{type(exc).__name__}: {exc}',
                'active': [], 'parsed_pid_count': 0}
    needles = (
        'run_training.py', 'train_runner.py', 'reward_pilot.py',
        'obs_pair.py', 'handoff_pair.py', 'p3_ab_pair.py',
        'paired_reward_collector.py', 'evaluate_decompose.py',
        'src.evaluation.evaluate_decompose', 'chase_dual_rate_d_probe.py',
        'chase_dual_rate_d4_probe.py', 'chase_dual_rate_d5_budget.py',
        'scripts.probes.chase_dual_rate_d4_probe',
        'scripts.probes.chase_dual_rate_d5_budget',
    )
    own_pid = os.getpid()
    active = []
    parsed = 0
    for line in out.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split(None, 1)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        parsed += 1
        if pid == own_pid:
            continue
        args = parts[1]
        if any(n in args for n in needles):
            active.append(f'{pid} {args}')
    return {
        'available': parsed > 0,
        'error': None if parsed > 0 else 'no_parseable_pid_rows',
        'active': active,
        'parsed_pid_count': parsed,
    }


def _runtime_readback(env, cfg, decision_interval):
    keys = (
        'follower_traction_handoff', 'follower_chase_fast_policy',
        'follower_chase_fast_supply', 'record_ed_audit', 'decompose',
        'action_mode', 'ab_request_mode', 'num_trains', 'num_agents',
        'obs_dim', 'act_dim', 'v_min', 'v_max', 'dt', 'eval_mode',
        'coupler_force_limit_n', 'coupler_force_limit_emergency_n',
        'ab_min_refill_s', 'ab_min_hold_s', 'cyclic_notch_50',
        'cyclic_brake_trigger_kmh', 'cyclic_release_kmh',
        'ab_staged_apply', 'ab_staged_gap_s', 'etcs_ebi_stop_hold_mps',
        'speed_band_shape', 'ed_lower_clip', 'start_randomization',
        'route_end_m',
    )
    out = {}
    for key in keys:
        if hasattr(env, key):
            out[key] = _jsonable(getattr(env, key))
    out['observation_schema'] = _jsonable(env.observation_schema)
    out['decision_interval'] = int(decision_interval)
    out['max_steps_config'] = int(cfg.get('max_steps', 0))
    out['init_speed_kmh_config'] = float(cfg.get('init_speed_kmh', 60.0))
    return out


class CountingProvider:
    """Instrumentation wrapper only: delegates every action unchanged."""

    def __init__(self, inner, expected_supply):
        if not callable(inner):
            raise TypeError('inner fast provider must be callable')
        self.inner = inner
        self.expected_supply = str(expected_supply)
        self.supply = getattr(inner, 'supply', None)
        self.calls = []
        if self.supply != self.expected_supply:
            raise ValueError(
                f'provider supply {self.supply!r} != expected '
                f'{self.expected_supply!r}')
        self.type_name = type(inner).__name__

    def __call__(self, env, ti, obs, detail, raw_step):
        out = self.inner(env, ti, obs, detail, raw_step)
        self.calls.append({'raw_step': int(raw_step), 'ti': int(ti),
                           'obs_fields': list(FAST_CHASE_OBS_FIELDS)})
        return out

    def commit(self, env, reward, done, expected):
        return self.inner.commit(env, reward, done, expected)


class D4Stop(Exception):
    def __init__(self, path, reason, errors=None):
        super().__init__(f'{path}: {reason}')
        self.first_error = {'path': path, 'reason': reason}
        self.errors = list(errors or [self.first_error])


def _make_provider(env, arm, slow_agent, seed):
    if arm == 'rule':
        bundle = DualRateFleetAgent(slow_agent, None, supply='rule')
        inner = attach_fast_provider(env, bundle, deterministic=True, store=False)
        wrapper = CountingProvider(inner, 'rule')
        env.set_fast_chase_provider(wrapper)
        return None, bundle, wrapper, {
            'fast_agent_present': False,
            'fast_agent_class': None,
            'fast_training_step': None,
            'fast_weight_sha256': None,
            'fast_optimizer_empty': None,
            'fast_deterministic': None,
        }
    if arm == 'learned':
        fast = FastChaseAgent(
            num_followers=int(env.num_trains) - 1, obs_dim=FAST_CHASE_OBS_DIM,
            v_min=float(env.v_min), v_max=float(env.v_max),
            device='cpu', rng_seed=int(seed))
        bundle = DualRateFleetAgent(slow_agent, fast, supply='learned')
        inner = attach_fast_provider(env, bundle, deterministic=False, store=False)
        wrapper = CountingProvider(inner, 'learned')
        env.set_fast_chase_provider(wrapper)
        h = hashlib.sha256()
        for module in (fast.policy, fast.value):
            sd = module.state_dict()
            for key in sorted(sd):
                h.update(key.encode('utf-8'))
                h.update(sd[key].detach().cpu().numpy().tobytes())
        return fast, bundle, wrapper, {
            'fast_agent_present': True,
            'fast_agent_class': type(fast).__name__,
            'fast_training_step': int(fast.training_step),
            'fast_weight_sha256': h.hexdigest(),
            'fast_optimizer_empty': bool(len(fast.optimizer.state) == 0),
            'fast_deterministic': False,
        }
    raise ValueError(f'unknown arm {arm!r}')


def validate_event(ev, *, raw_step, expected_ti, supply, shapes, vmin, vmax):
    """Validate one real fast-chase event and return extracted arrays."""
    errors = []
    p = f'step{raw_step}.ti{expected_ti}'

    def err(key, reason):
        errors.append({'path': f'{p}.{key}', 'reason': reason})

    if not isinstance(ev, dict):
        err('event', 'not_dict')
        return None, errors
    required = (
        'step', 'ti', 'column', 'obs', 'obs_fields', 'obs_detail',
        'b', 'v_req_mps', 'v_req_clipped_mps', 'coord_vmin_adj',
        'decoded_v_bound_min', 'log_prob', 'z', 'x', 'fast_aux',
        'controller_baseline_ed', 'controller_baseline_ab',
        'controller_final_ed', 'env_final_ed', 'env_final_ab',
        'actual_loco_ed', 'actions_modified', 'ab_safety_vetoed',
        'safety_events', 'actual_tractive_n', 'actual_ed_n',
        'actual_air_n', 'actual_coupler_interface_n',
    )
    for key in required:
        if key not in ev:
            err(key, 'missing')
    if errors:
        return None, errors

    step_val = ev['step']
    if isinstance(step_val, (bool, np.bool_)) or \
            not isinstance(step_val, (int, np.integer)) or \
            int(step_val) != int(raw_step):
        err('step', f'value:{step_val!r}!={raw_step}')
    ti_val = ev['ti']
    if isinstance(ti_val, (bool, np.bool_)) or \
            not isinstance(ti_val, (int, np.integer)) or \
            int(ti_val) != int(expected_ti):
        err('ti', f'value:{ti_val!r}!={expected_ti}')
    expected_col = 'middle' if expected_ti == 1 else (
        'tail' if expected_ti == 2 else f'train{expected_ti}')
    if ev['column'] != expected_col:
        err('column', f'value:{ev["column"]!r}!={expected_col}')
    if not isinstance(ev['obs_fields'], list) or \
            list(ev['obs_fields']) != list(FAST_CHASE_OBS_FIELDS):
        err('obs_fields', 'mismatch')
    try:
        obs = np.asarray(ev['obs'], dtype=np.float64)
    except Exception:
        obs = None
        err('obs', 'non_numeric')
    if obs is not None:
        if obs.shape != (FAST_CHASE_OBS_DIM,):
            err('obs', f'shape:{obs.shape}')
        elif not np.all(np.isfinite(obs)):
            err('obs', 'nonfinite')

    detail = ev['obs_detail']
    obs_detail_ok = False
    recon_max = None
    if not isinstance(detail, dict) or not detail:
        err('obs_detail', 'missing_or_empty')
    else:
        required_detail = (
            'lead_tail_minus_self_head_m', 'lead_tail_position_m',
            'lead_head_speed_mps', 'self_head_position_m',
            'self_head_speed_mps', 'target_effective_gap_m',
            'target_valid_bool', 'cyclic_before_bool',
            'follower_role_is_tail', 'gap_err_control_m',
        )
        for key in required_detail:
            if key not in detail:
                err(f'obs_detail.{key}', 'missing')
        if not any(e['path'].startswith(f'{p}.obs_detail') for e in errors):
            for key in required_detail[:6] + ('gap_err_control_m',):
                try:
                    val = float(detail[key])
                except Exception:
                    err(f'obs_detail.{key}', 'non_numeric')
                    continue
                if not np.isfinite(val):
                    err(f'obs_detail.{key}', 'nonfinite')
            for key in required_detail[6:9]:
                if not isinstance(detail[key], (bool, np.bool_)):
                    err(f'obs_detail.{key}', 'not_bool')
            if not any(e['path'].startswith(f'{p}.obs_detail') for e in errors) \
                    and obs is not None:
                expected_obs = np.asarray([
                    float(detail['lead_tail_minus_self_head_m']),
                    float(detail['self_head_position_m']),
                    float(detail['lead_head_speed_mps']),
                    float(detail['self_head_speed_mps']),
                    float(detail['target_effective_gap_m']),
                    float(bool(detail['target_valid_bool'])),
                    float(bool(detail['cyclic_before_bool'])),
                    float(bool(detail['follower_role_is_tail'])),
                ], dtype=np.float32)
                recon_max = float(np.max(np.abs(
                    obs.astype(np.float32) - expected_obs)))
                if recon_max > 1e-2:
                    err('obs', f'obs_detail_mismatch:{recon_max}')
                else:
                    obs_detail_ok = True

    b_val = ev['b']
    if isinstance(b_val, (bool, np.bool_)) or \
            not isinstance(b_val, (int, np.integer)) or \
            int(b_val) not in (0, 1):
        err('b', f'not_binary_integer:{b_val!r}')
        b_int = None
    else:
        b_int = int(b_val)

    def finite_scalar(key, allow_none=False):
        val = ev.get(key)
        if val is None:
            if allow_none:
                return None
            err(key, 'none_value')
            return None
        if isinstance(val, (bool, np.bool_)):
            err(key, 'bool_not_numeric')
            return None
        try:
            fval = float(val)
        except Exception:
            err(key, 'non_numeric')
            return None
        if not np.isfinite(fval):
            err(key, 'nonfinite')
            return None
        return fval

    vreq = finite_scalar('v_req_mps')
    coord = finite_scalar('coord_vmin_adj')
    decoded = finite_scalar('decoded_v_bound_min')
    clipped = finite_scalar('v_req_clipped_mps', allow_none=True)
    if 'v_req_clipped_mps' in ev and ev['v_req_clipped_mps'] is None:
        clipped_none = True
    else:
        clipped_none = False
    if b_int is not None and vreq is not None and coord is not None and \
            decoded is not None:
        expected_clip = float(np.clip(vreq, vmin, vmax))
        if b_int == 0:
            if not clipped_none:
                err('v_req_clipped_mps', 'off_request_must_be_none')
            if abs(decoded - coord) > 1e-7:
                err('decoded_v_bound_min',
                    f'off_decode:{decoded}!={coord}')
        else:
            if clipped is None:
                if clipped_none:
                    err('v_req_clipped_mps', 'on_request_missing_clipped')
            else:
                if abs(clipped - expected_clip) > 1e-6:
                    err('v_req_clipped_mps',
                        f'clip_mismatch:{clipped}!={expected_clip}')
                expected_dec = max(coord, expected_clip - vmin)
                if abs(decoded - expected_dec) > 1e-7:
                    err('decoded_v_bound_min',
                        f'decode_mismatch:{decoded}!={expected_dec}')

    aux = ev['fast_aux']
    if not isinstance(aux, dict):
        err('fast_aux', 'not_dict')
    else:
        if aux.get('supply') != supply:
            err('fast_aux.supply', f'value:{aux.get("supply")!r}!={supply!r}')
    lp = finite_scalar('log_prob', allow_none=True) \
        if ev.get('log_prob') is not None else None
    z = finite_scalar('z', allow_none=True) \
        if ev.get('z') is not None else None
    x = finite_scalar('x', allow_none=True) \
        if ev.get('x') is not None else None
    if supply == 'rule':
        for key in ('log_prob', 'z', 'x'):
            if ev.get(key) is not None:
                err(key, 'rule_event_must_not_carry_policy_value')
        if isinstance(aux, dict):
            if aux.get('supply') == 'rule':
                try:
                    raw_req = float(aux['raw_v_req_mps'])
                    if not np.isfinite(raw_req):
                        err('fast_aux.raw_v_req_mps', 'nonfinite')
                except Exception:
                    err('fast_aux.raw_v_req_mps', 'missing_or_non_numeric')
                if obs_detail_ok and b_int is not None and vreq is not None:
                    lab = expert_label_from_detail(detail, vmin, vmax)
                    if b_int != int(lab['b']):
                        err('b', f'rule_label_mismatch:{b_int}!={lab["b"]}')
                    if abs(vreq - float(lab['v_req_mps'])) > 1e-7:
                        err('v_req_mps',
                            f'rule_label_mismatch:{vreq}!={lab["v_req_mps"]}')
    elif supply == 'learned':
        for key, val in (('log_prob', lp), ('z', z), ('x', x)):
            if val is None:
                err(key, 'learned_event_missing_finite_value')
        if isinstance(aux, dict) and aux.get('supply') == 'learned':
            for key in ('log_prob', 'z', 'x'):
                try:
                    av = float(aux[key])
                except Exception:
                    err(f'fast_aux.{key}', 'missing_or_non_numeric')
                    continue
                if not np.isfinite(av):
                    err(f'fast_aux.{key}', 'nonfinite')
            if lp is not None:
                try:
                    if abs(lp - float(aux['log_prob'])) > 1e-8:
                        err('log_prob', 'aux_mismatch')
                except Exception:
                    pass
            if z is not None:
                try:
                    if abs(z - float(aux['z'])) > 1e-8:
                        err('z', 'aux_mismatch')
                except Exception:
                    pass
            if x is not None:
                try:
                    if abs(x - float(aux['x'])) > 1e-8:
                        err('x', 'aux_mismatch')
                except Exception:
                    pass
            if x is not None and vreq is not None:
                expected_vreq = float(np.clip(
                    vmin + (vmax - vmin) * x, vmin, vmax))
                if abs(vreq - expected_vreq) > 1e-4:
                    err('v_req_mps', f'x_mapping_mismatch:{vreq}!={expected_vreq}')
    else:
        err('supply', f'unknown:{supply}')

    loco_arrays = {}
    for key in ('controller_baseline_ed', 'controller_baseline_ab',
                'controller_final_ed', 'env_final_ed', 'env_final_ab',
                'actual_loco_ed'):
        val = ev[key]
        if val is None:
            err(key, 'none_value')
            loco_arrays[key] = np.asarray([], dtype=np.float64)
            continue
        try:
            arr = np.asarray(val, dtype=np.float64)
        except Exception:
            err(key, 'non_numeric')
            loco_arrays[key] = np.asarray([], dtype=np.float64)
            continue
        if arr.shape != (shapes['locos'],):
            err(key, f'shape:{arr.shape}')
        elif not np.all(np.isfinite(arr)):
            err(key, 'nonfinite')
        loco_arrays[key] = arr
    for key in ('actions_modified', 'ab_safety_vetoed'):
        if not isinstance(ev[key], (bool, np.bool_)):
            err(key, 'not_bool')
    safety = ev['safety_events']
    if not isinstance(safety, list) or not all(
            isinstance(s, str) for s in safety):
        err('safety_events', 'not_list_of_str')
        safety = []
    forces = {}
    for key, n in (
            ('actual_tractive_n', shapes['vehicles']),
            ('actual_ed_n', shapes['vehicles']),
            ('actual_air_n', shapes['vehicles']),
            ('actual_coupler_interface_n', shapes['couplers'])):
        val = ev[key]
        if val is None:
            err(key, 'none_value')
            forces[key] = np.asarray([], dtype=np.float64)
            continue
        try:
            arr = np.asarray(val, dtype=np.float64)
        except Exception:
            err(key, 'non_numeric')
            forces[key] = np.asarray([], dtype=np.float64)
            continue
        if arr.shape != (n,):
            err(key, f'shape:{arr.shape}!={n}')
        elif not np.all(np.isfinite(arr)):
            err(key, 'nonfinite')
        forces[key] = arr

    if errors:
        return None, errors
    extracted = {
        'task_step': int(raw_step),
        'ti': int(expected_ti),
        'column': ev['column'],
        'obs': obs.astype(np.float64),
        'obs_detail': {k: _jsonable(detail[k]) for k in detail},
        'b': int(b_int),
        'v_req_mps': float(vreq),
        'v_req_clipped_mps': float(clipped) if clipped is not None else np.nan,
        'coord_vmin_adj': float(coord),
        'decoded_v_bound_min': float(decoded),
        'log_prob': float(lp) if lp is not None else np.nan,
        'z': float(z) if z is not None else np.nan,
        'x': float(x) if x is not None else np.nan,
        'fast_aux_supply': str(supply),
        'actions_modified': bool(ev['actions_modified']),
        'ab_safety_vetoed': bool(ev['ab_safety_vetoed']),
        'safety_events': list(safety),
        'obs_reconstruction_max_abs_diff': (
            float(recon_max) if recon_max is not None else np.nan),
    }
    for key, val in loco_arrays.items():
        extracted[key] = val
    for key, val in forces.items():
        extracted[key] = val
    return extracted, errors


def _event_summary(ext):
    return {
        'step': ext['task_step'], 'ti': ext['ti'], 'column': ext['column'],
        'b': ext['b'], 'v_req_mps': ext['v_req_mps'],
        'v_req_clipped_mps': (None if not np.isfinite(
            ext['v_req_clipped_mps']) else ext['v_req_clipped_mps']),
        'coord_vmin_adj': ext['coord_vmin_adj'],
        'decoded_v_bound_min': ext['decoded_v_bound_min'],
        'log_prob': (None if not np.isfinite(ext['log_prob'])
                     else ext['log_prob']),
        'z': None if not np.isfinite(ext['z']) else ext['z'],
        'x': None if not np.isfinite(ext['x']) else ext['x'],
        'fast_aux_supply': ext['fast_aux_supply'],
        'controller_baseline_ed': ext['controller_baseline_ed'].tolist(),
        'controller_baseline_ab': ext['controller_baseline_ab'].tolist(),
        'controller_final_ed': ext['controller_final_ed'].tolist(),
        'env_final_ed': ext['env_final_ed'].tolist(),
        'env_final_ab': ext['env_final_ab'].tolist(),
        'actual_loco_ed': ext['actual_loco_ed'].tolist(),
        'actions_modified': ext['actions_modified'],
        'ab_safety_vetoed': ext['ab_safety_vetoed'],
        'safety_events': list(ext['safety_events']),
    }


def _stack_events(events):
    """Stack validated (step, 2 events) list into NPZ-ready arrays."""
    n = len(events)
    if n == 0:
        return {}
    out = {
        'step': np.asarray([events[s][0]['task_step'] for s in range(n)],
                           dtype=np.int64),
        'ti': np.asarray([[e['ti'] for e in events[s]] for s in range(n)],
                         dtype=np.int64),
        'column': np.asarray([[e['column'] for e in events[s]]
                              for s in range(n)], dtype=str),
        'b': np.asarray([[e['b'] for e in events[s]] for s in range(n)],
                        dtype=np.int64),
    }
    scalar_keys = (
        'v_req_mps', 'v_req_clipped_mps', 'coord_vmin_adj',
        'decoded_v_bound_min', 'log_prob', 'z', 'x',
        'obs_reconstruction_max_abs_diff', 'actions_modified',
        'ab_safety_vetoed',
    )
    for key in scalar_keys:
        out[key] = np.asarray(
            [[e[key] for e in events[s]] for s in range(n)],
            dtype=bool if key in ('actions_modified', 'ab_safety_vetoed')
            else np.float64)
    out['fast_aux_supply'] = np.asarray(
        [[e['fast_aux_supply'] for e in events[s]] for s in range(n)], dtype=str)
    out['safety_events_json'] = np.asarray(
        [[json.dumps(e['safety_events'], ensure_ascii=False)
          for e in events[s]] for s in range(n)], dtype=str)
    for key in ('obs', 'controller_baseline_ed', 'controller_baseline_ab',
                'controller_final_ed', 'env_final_ed', 'env_final_ab',
                'actual_loco_ed', 'actual_tractive_n', 'actual_ed_n',
                'actual_air_n', 'actual_coupler_interface_n'):
        out[key] = np.asarray(
            [[e[key] for e in events[s]] for s in range(n)], dtype=np.float64)
    out['obs_detail_json'] = np.asarray(
        [[json.dumps(e['obs_detail'], ensure_ascii=False)
          for e in events[s]] for s in range(n)], dtype=str)
    return out


def _save_arm_evidence(out_dir, arm, result, all_events, step_records):
    meta_path = out_dir / f'd4_{arm}_meta.json'
    steps_path = out_dir / f'd4_{arm}_steps.json'
    npz_path = out_dir / f'd4_{arm}_events.npz'
    arrays = _stack_events(all_events) if result.get('status') == 'completed' \
        else _stack_events(all_events)
    if arrays:
        np.savez_compressed(npz_path, **arrays)
    steps_path.write_text(
        json.dumps(_jsonable(step_records), ensure_ascii=False,
                   separators=(',', ':')), encoding='utf-8')
    files = {}
    for p in (npz_path, steps_path):
        if p.exists():
            files[p.name] = {'bytes': p.stat().st_size,
                             'sha256': _sha256_file(p)}
    result['files'] = files
    result['arrays_fields'] = sorted(arrays.keys())
    _write_json(meta_path, result)
    return result


def _run_arm(arm, cfg, experiment, checkpoint, slow_meta, steps,
             decision_interval, init_speed_kmh, seed, out_dir):
    supply = 'rule' if arm == 'rule' else 'learned'
    t_arm_start = time.perf_counter()
    result = {
        'arm': arm, 'supply': supply, 'status': 'initializing',
        'pass': False, 'first_error': None, 'errors': [],
        'steps_target': int(steps), 'steps_executed': 0,
        'decision_interval': int(decision_interval),
        'checks': {}, 'coverage': {}, 'timing': {}, 'weights': {},
        'runtime_readback': {}, 'seeds': {
            'global_torch': int(seed), 'global_numpy': int(seed),
            'global_python': int(seed), 'fast_rng_seed': int(seed),
            'slow_policy_deterministic': True,
            'fast_policy_deterministic': (False if arm == 'learned' else None),
        },
        'slow_checkpoint': slow_meta,
        'env_cfg': _jsonable(cfg),
    }
    all_events = []
    step_records = []
    env = None
    slow = None
    fast = None
    wrapper = None
    cfg_full = copy.deepcopy(cfg)
    cfg_full['init_speed_kmh'] = float(init_speed_kmh)
    try:
        torch.manual_seed(int(seed))
        np.random.seed(int(seed))
        random.seed(int(seed))
        t0 = time.perf_counter()
        env = TrainFleetEnv(copy.deepcopy(cfg_full))
        for tr in env.trains:
            tr.dynamics.trace_forces = True
        t_env = time.perf_counter() - t0
        result['trace_forces_enabled'] = True

        t0 = time.perf_counter()
        slow = MAPPOAgent(
            num_drones=env.num_agents, obs_per_drone=env.obs_dim,
            act_per_drone=env.act_dim, device='cpu',
            critic=probe_critic_mode(str(checkpoint)),
            decision_interval=int(decision_interval),
            physics_dt=float(getattr(env, 'dt', 0.1)),
            ab_request_mode=str(getattr(env, 'ab_request_mode', 'continuous')))
        load_info = slow.load(str(checkpoint))
        t_slow = time.perf_counter() - t0
        result['slow_load_info_keys'] = sorted(load_info.keys()) \
            if isinstance(load_info, dict) else []
        slow_policy_hash = hashlib.sha256()
        slow_sd = slow.policy.state_dict()
        for key in sorted(slow_sd):
            slow_policy_hash.update(key.encode('utf-8'))
            slow_policy_hash.update(slow_sd[key].detach().cpu().numpy().tobytes())
        result['weights']['slow_policy_state_sha256'] = slow_policy_hash.hexdigest()

        t0 = time.perf_counter()
        fast, bundle, wrapper, fast_meta = _make_provider(env, arm, slow, seed)
        t_provider = time.perf_counter() - t0
        result['weights'].update(fast_meta)
        if arm == 'learned':
            if fast.training_step != 0 or len(fast.optimizer.state) != 0:
                raise D4Stop('weights.fast', 'untrained_fast_agent_has_update_state')
        result['runtime_readback'] = _runtime_readback(
            env, cfg_full, decision_interval)
        result['provider'] = {
            'inner_type': wrapper.type_name,
            'callback_type': type(env._fast_chase_callback).__name__,
            'wrapper_type': type(wrapper).__name__,
            'supply': wrapper.supply,
            'env_supply': env.follower_chase_fast_supply,
            'env_fast_policy': bool(env.follower_chase_fast_policy),
            'bundle_supply': getattr(bundle, 'supply', None),
            'is_real_rule_provider': isinstance(
                wrapper.inner, RuleFastProvider),
            'is_real_learned_provider': isinstance(
                wrapper.inner, LearnedFastProvider),
            'learned_agent_is_fast_chase': (
                isinstance(getattr(wrapper.inner, 'agent', None), FastChaseAgent)
                if arm == 'learned' else None),
        }
        rt = result['runtime_readback']
        pre_errors = []
        if not rt.get('follower_traction_handoff'):
            pre_errors.append({'path': 'runtime.follower_traction_handoff',
                               'reason': 'expected_true_H1'})
        if rt.get('follower_chase_fast_policy') is not True:
            pre_errors.append({'path': 'runtime.follower_chase_fast_policy',
                               'reason': 'expected_true'})
        if rt.get('follower_chase_fast_supply') != supply:
            pre_errors.append({'path': 'runtime.follower_chase_fast_supply',
                               'reason': f'expected:{supply}'})
        if int(rt.get('num_trains', 0)) != 3 or \
                int(rt.get('num_agents', 0)) != 3 or \
                int(rt.get('obs_dim', 0)) != 12 or \
                int(rt.get('act_dim', 0)) != 2:
            pre_errors.append({'path': 'runtime.shapes',
                               'reason': 'unexpected_H1_dimensions'})
        if abs(float(rt.get('v_min', -1)) - 11.111) > 1e-6 or \
                abs(float(rt.get('v_max', -1)) - 75.0 / 3.6) > 1e-6:
            pre_errors.append({'path': 'runtime.speed_band',
                               'reason': 'expected_H1_vmin_vmax'})
        if not rt.get('record_ed_audit'):
            pre_errors.append({'path': 'runtime.record_ed_audit',
                               'reason': 'expected_true'})
        if arm == 'learned':
            if not (result['provider']['is_real_learned_provider']
                    and result['provider']['learned_agent_is_fast_chase']
                    and result['provider']['bundle_supply'] == 'learned'):
                pre_errors.append({'path': 'provider',
                                   'reason': 'learned_real_provider_mismatch'})
        else:
            if not (result['provider']['is_real_rule_provider']
                    and result['provider']['bundle_supply'] == 'rule'):
                pre_errors.append({'path': 'provider',
                                   'reason': 'rule_real_provider_mismatch'})
        if result['provider']['callback_type'] != 'CountingProvider':
            pre_errors.append({'path': 'provider.callback',
                               'reason': 'callback_wrapper_not_attached'})
        if pre_errors:
            raise D4Stop(pre_errors[0]['path'], pre_errors[0]['reason'],
                         pre_errors)

        t0 = time.perf_counter()
        obs, reset_info = env.reset(
            options={'speed': float(init_speed_kmh) / 3.6})
        t_reset = time.perf_counter() - t0
        obs0 = np.asarray(obs, dtype=np.float64).copy()
        init_state = []
        for tr in env.trains:
            init_state.append({
                'pos': np.asarray(tr.dynamics.pos, dtype=float).copy().tolist(),
                'vel': np.asarray(tr.dynamics.vel, dtype=float).copy().tolist(),
            })
        result['initial_state'] = {
            'obs_sha256': _array_sha256(obs0),
            'obs_shape': list(obs0.shape),
            'obs': obs0.tolist(),
            'steps': int(env.steps),
            'trains': init_state,
            'train_heads_m': [float(x) for x in env._train_heads],
            'reset_info': _jsonable(reset_info),
        }
        shapes = {
            'vehicles': int(len(env.trains[0].dynamics.pos)),
            'couplers': int(len(env.trains[0].dynamics.coupler_interface_forces())),
            'locos': int(len(env.trains[0].loco_indices)),
            'num_agents': int(env.num_agents),
            'n_followers': int(env.num_trains) - 1,
            'obs_dim': int(env.obs_dim),
            'act_dim': int(env.act_dim),
        }
        result['shapes'] = shapes
        t_init_total = t_env + t_slow + t_provider + t_reset
        result['timing'] = {
            'env_build_s': t_env, 'slow_load_s': t_slow,
            'provider_init_s': t_provider, 'reset_s': t_reset,
            'init_total_s': t_init_total,
        }
        vmin = float(env.v_min)
        vmax = float(env.v_max)
        result['status'] = 'running'
        action = None
        slow_call_steps = []
        env_step_total_s = 0.0
        loop_start = time.perf_counter()
        for s in range(int(steps)):
            t_loop_step = time.perf_counter()
            slow_called = (s % int(decision_interval) == 0)
            if slow_called:
                flat = np.asarray(
                    env._get_obs_decomposed().flatten(), dtype=np.float32)
                action, _slow_lp = slow.select_actions(flat, deterministic=True)
                action = np.asarray(action, dtype=float).reshape(
                    env.num_agents, env.act_dim)
                if action.shape != (env.num_agents, env.act_dim) or \
                        not np.all(np.isfinite(action)):
                    raise D4Stop(f'step{s}.slow_action',
                                 f'invalid_shape_or_nonfinite:{action.shape}')
                slow_call_steps.append(s)
                if s == 0:
                    result['initial_slow_action'] = action.tolist()
            if action is None:
                raise D4Stop(f'step{s}.slow_action', 'missing_action')
            calls_before = len(wrapper.calls)
            t_step0 = time.perf_counter()
            obs, reward, term, trunc, info = env.step(action)
            env_step_total_s += time.perf_counter() - t_step0
            step_errors = []
            if int(env.steps) != s + 1:
                step_errors.append({
                    'path': f'step{s}.env.steps',
                    'reason': f'{env.steps}!={s + 1}'})
            try:
                reward_f = float(reward)
            except Exception:
                reward_f = float('nan')
            if not np.isfinite(reward_f):
                step_errors.append({
                    'path': f'step{s}.reward', 'reason': 'nonfinite'})
            obs_arr = np.asarray(obs, dtype=np.float64)
            if obs_arr.shape != (shapes['num_agents'], shapes['obs_dim']) or \
                    not np.all(np.isfinite(obs_arr)):
                step_errors.append({
                    'path': f'step{s}.obs',
                    'reason': 'wrong_shape_or_nonfinite'})
            executed = np.asarray(info.get('executed_actions'), dtype=float)
            if executed.shape != (shapes['num_agents'], shapes['act_dim']) or \
                    not np.all(np.isfinite(executed)):
                step_errors.append({
                    'path': f'step{s}.executed_actions',
                    'reason': 'wrong_shape_or_nonfinite'})
            events = info.get('fast_chase_events')
            if not isinstance(events, list) or \
                    len(events) != shapes['n_followers']:
                step_errors.append({
                    'path': f'step{s}.fast_chase_events',
                    'reason': f'count:{None if not isinstance(events, list) else len(events)}'
                              f'!={shapes["n_followers"]}'})
                events = []
            new_calls = wrapper.calls[calls_before:]
            expected_calls = [(s, ti) for ti in range(1,
                                                      shapes['n_followers'] + 1)]
            actual_calls = [(c['raw_step'], c['ti']) for c in new_calls]
            if actual_calls != expected_calls:
                step_errors.append({
                    'path': f'step{s}.provider_calls',
                    'reason': f'{actual_calls}!={expected_calls}'})
            extracted_step = []
            for j, ev in enumerate(events):
                ti_expected = j + 1
                ext, ev_errors = validate_event(
                    ev, raw_step=s, expected_ti=ti_expected, supply=supply,
                    shapes=shapes, vmin=vmin, vmax=vmax)
                step_errors.extend(ev_errors)
                if ext is not None:
                    extracted_step.append(ext)
            if not step_errors and len(extracted_step) != len(events):
                step_errors.append({
                    'path': f'step{s}.events',
                    'reason': 'extraction_incomplete'})
            if step_errors:
                failed_path = out_dir / f'd4_{arm}_failed_step.json'
                _write_json(failed_path, {
                    'step': s, 'errors': step_errors,
                    'raw_events': _jsonable(events),
                    'info_keys': sorted(info.keys()) if isinstance(info, dict) else [],
                    'partial_step_summaries': step_records[-3:],
                })
                raise D4Stop(step_errors[0]['path'], step_errors[0]['reason'],
                             step_errors)
            all_events.append(extracted_step)
            step_events_summary = [_event_summary(e) for e in extracted_step]
            safety_flat = [
                rule for e in extracted_step for rule in e['safety_events']]
            step_records.append({
                'step': s,
                'slow_called': bool(slow_called),
                'action_used': action.tolist(),
                'reward': float(reward),
                'terminated': bool(term),
                'truncated': bool(trunc),
                'env_steps': int(env.steps),
                'train_heads_m': [float(x) for x in env._train_heads],
                'head_speeds_kmh': [
                    float(tr.dynamics.vel[0]) * 3.6 for tr in env.trains],
                'gap_min_m': float(info.get('gap_min_m', np.nan)),
                'gap_err_mean': float(info.get('gap_err_mean', np.nan)),
                'coupler_peak_kN': float(info.get('coupler_force_peak', 0.0)) / 1e3,
                'safety_events': safety_flat,
                'fast_event_count': len(extracted_step),
                'fast_ti_order': [e['ti'] for e in extracted_step],
                'events': step_events_summary,
                'residual_timing_s': float(time.perf_counter() - t_loop_step),
            })
            if term or trunc:
                if s + 1 < int(steps):
                    raise D4Stop(
                        f'step{s}.termination',
                        f'early_stop:terminated={bool(term)},truncated={bool(trunc)}')
                if bool(term):
                    raise D4Stop(f'step{s}.termination',
                                 'terminated_at_window_boundary')
        loop_total_s = time.perf_counter() - loop_start
        result['steps_executed'] = len(all_events)
        result['slow_calls'] = len(slow_call_steps)
        result['expected_slow_calls'] = int(math.ceil(
            result['steps_executed'] / int(decision_interval)))
        result['slow_call_steps'] = slow_call_steps
        result['fast_provider_calls'] = len(wrapper.calls)
        result['expected_fast_provider_calls'] = (
            result['steps_executed'] * shapes['n_followers'])
        result['fast_event_count'] = sum(len(e) for e in all_events)
        result['provider_calls'] = wrapper.calls
        result['timing'].update({
            'env_step_total_s': env_step_total_s,
            'env_step_mean_s': (env_step_total_s / max(len(all_events), 1)),
            'loop_total_s': loop_total_s,
            'loop_step_mean_s': loop_total_s / max(len(all_events), 1),
            'arm_total_s': time.perf_counter() - t_arm_start,
        })
        checks = {
            'completed_target_steps': (
                result['steps_executed'] == int(steps)),
            'fast_event_count_per_step': (
                result['fast_event_count'] == int(steps) * shapes['n_followers']),
            'fast_provider_calls_exact': (
                result['fast_provider_calls'] ==
                result['expected_fast_provider_calls']),
            'slow_calls_exact': (
                result['slow_calls'] == result['expected_slow_calls']),
            'slow_call_boundaries_exact': (
                slow_call_steps == list(range(0, int(steps),
                                              int(decision_interval)))),
            'middle_tail_order_valid': True,
            'request_and_decode_valid': True,
            'actual_output_records_complete': True,
            'protection_and_flags_fields_present': True,
            'obs_detail_matches_fast_obs': True,
            'rule_label_matches_when_rule': True,
            'learned_policy_values_present_when_learned': True,
            'real_provider_no_scripted_or_rule_fallback': True,
        }
        result['checks'] = checks
        safety_counts = {}
        b_on = 0
        b_off = 0
        per_ti_b_on = {'1': 0, '2': 0}
        safety_steps = 0
        actions_mod = 0
        ab_veto = 0
        nonzero_tractive = 0
        nonzero_ed_force = 0
        nonzero_air_force = 0
        nonzero_coupler = 0
        decoded_changed = 0
        v_req_clipped_high = 0
        v_req_clipped_low = 0
        for s_events in all_events:
            any_safety = False
            for ext in s_events:
                b_on += int(ext['b'] == 1)
                b_off += int(ext['b'] == 0)
                if ext['b'] == 1:
                    per_ti_b_on[str(ext['ti'])] += 1
                    raw_v = ext['v_req_mps']
                    if raw_v > vmax:
                        v_req_clipped_high += 1
                    if raw_v < vmin:
                        v_req_clipped_low += 1
                    if abs(ext['decoded_v_bound_min'] - ext['coord_vmin_adj']) > 1e-9:
                        decoded_changed += 1
                actions_mod += int(ext['actions_modified'])
                ab_veto += int(ext['ab_safety_vetoed'])
                nonzero_tractive += int(np.any(
                    np.abs(ext['actual_tractive_n']) > 0.0))
                nonzero_ed_force += int(np.any(
                    np.abs(ext['actual_ed_n']) > 0.0))
                nonzero_air_force += int(np.any(
                    np.abs(ext['actual_air_n']) > 0.0))
                nonzero_coupler += int(np.any(
                    np.abs(ext['actual_coupler_interface_n']) > 0.0))
                for rule in ext['safety_events']:
                    safety_counts[rule] = safety_counts.get(rule, 0) + 1
                    any_safety = True
            safety_steps += int(any_safety)
        result['coverage'] = {
            'b_on_events': int(b_on), 'b_off_events': int(b_off),
            'b_on_fraction': (b_on / max(b_on + b_off, 1)),
            'b_on_by_column': per_ti_b_on,
            'decoded_bound_changed_events': int(decoded_changed),
            'v_req_above_vmax_on_events': int(v_req_clipped_high),
            'v_req_below_vmin_on_events': int(v_req_clipped_low),
            'actions_modified_events': int(actions_mod),
            'ab_safety_vetoed_events': int(ab_veto),
            'safety_event_instances': int(sum(safety_counts.values())),
            'steps_with_safety_events': int(safety_steps),
            'safety_rule_counts': safety_counts,
            'protection_triggered': bool(sum(safety_counts.values()) > 0),
            'protection_untriggered': bool(sum(safety_counts.values()) == 0),
            'nonzero_tractive_force_events': int(nonzero_tractive),
            'nonzero_ed_force_events': int(nonzero_ed_force),
            'nonzero_air_force_events': int(nonzero_air_force),
            'nonzero_coupler_force_events': int(nonzero_coupler),
            'fast_b1_observed': bool(b_on > 0),
            'fast_b1_untriggered': bool(b_on == 0),
        }
        result['fast_b1_untriggered'] = bool(b_on == 0)
        result['protection_untriggered'] = bool(sum(safety_counts.values()) == 0)
        result['status'] = 'completed'
        if not all(checks.values()):
            bad = next(k for k, v in checks.items() if not v)
            raise D4Stop(f'checks.{bad}', 'check_failed')
        result['pass'] = True
    except D4Stop as exc:
        result['status'] = 'aborted' if result['status'] != 'completed' \
            else 'aborted'
        result['pass'] = False
        result['first_error'] = exc.first_error
        result['errors'] = exc.errors
    except Exception as exc:
        result['status'] = 'aborted'
        result['pass'] = False
        result['first_error'] = {
            'path': 'exception', 'reason': f'{type(exc).__name__}: {exc}'}
        result['errors'] = [result['first_error']]
    finally:
        if env is not None:
            try:
                env.close()
            except Exception as close_exc:
                result.setdefault('close_errors', []).append(
                    f'{type(close_exc).__name__}: {close_exc}')
        result['timing']['arm_total_after_finally_s'] = (
            time.perf_counter() - t_arm_start)
        if not result['timing'].get('env_step_total_s'):
            result['timing'].setdefault('env_step_mean_s', None)
            result['timing'].setdefault('loop_step_mean_s', None)
            result['timing'].setdefault('loop_total_s', None)
        if 'steps_executed' not in result:
            result['steps_executed'] = len(all_events)
        if 'slow_calls' not in result:
            result['slow_calls'] = len([1 for s in range(result['steps_executed'])
                                        if s % int(decision_interval) == 0])
            result['expected_slow_calls'] = int(math.ceil(
                result['steps_executed'] / int(decision_interval)))
        if 'fast_provider_calls' not in result:
            result['fast_provider_calls'] = len(wrapper.calls) if wrapper else 0
            result['expected_fast_provider_calls'] = (
                result['steps_executed'] * (int(env.num_trains) - 1)
                if env is not None else 0)
        if 'fast_event_count' not in result:
            result['fast_event_count'] = sum(len(e) for e in all_events)
        if not result.get('runtime_readback') and env is not None:
            result['runtime_readback'] = _runtime_readback(
                env, cfg_full, decision_interval)
        if not result.get('provider') and wrapper is not None:
            result['provider'] = {
                'inner_type': wrapper.type_name,
                'wrapper_type': type(wrapper).__name__,
                'supply': wrapper.supply,
                'inner_class': type(wrapper.inner).__name__,
            }
        result['timing']['arm_total_s'] = result['timing'].get(
            'arm_total_s', time.perf_counter() - t_arm_start)
        result['steps_json_note'] = (
            'each completed step includes full scalar event summary; raw '
            'arrays/forces are in the matching events .npz')
        _save_arm_evidence(out_dir, arm, result, all_events, step_records)
    return result


def _preflight_checks(out_dir, experiment, checkpoint, steps, approval_basis):
    errors = []
    if not approval_basis or not str(approval_basis).strip():
        errors.append({'path': 'approval_basis', 'reason': 'missing'})
    if not experiment.is_file():
        errors.append({'path': 'experiment', 'reason': 'missing'})
    if not checkpoint.is_file():
        errors.append({'path': 'checkpoint', 'reason': 'missing'})
    if not (1 <= int(steps) <= 3000):
        errors.append({'path': 'steps', 'reason': f'outside_[1,3000]:{steps}'})
    parent = REVIEW_ROOT.resolve()
    resolved_out = Path(out_dir).resolve()
    if resolved_out.parent != parent:
        errors.append({
            'path': 'out_dir',
            'reason': f'must_be_flat_direct_child_of_{parent}'})
    existing = [n for n in D4_FILES if (Path(out_dir) / n).exists()]
    if existing:
        errors.append({
            'path': 'out_dir', 'reason': f'existing_owned_files:{existing}'})
    process = check_active_processes()
    if not process['available'] or process['active']:
        errors.append({
            'path': 'process_check',
            'reason': (process.get('error') or 'active_process_conflict') +
                      (f':{process["active"]}' if process['active'] else '')})
    start_cond = {'returncode': None, 'pass': False, 'tail': []}
    if experiment.is_file():
        try:
            proc = subprocess.run(
                [sys.executable, 'scripts/check_start_conditions.py',
                 '--experiment', str(experiment)],
                cwd=str(ROOT), capture_output=True, text=True, timeout=60)
            start_cond = {
                'returncode': int(proc.returncode),
                'pass': bool(proc.returncode == 0 and '[PASS]' in proc.stdout),
                'tail': proc.stdout.strip().splitlines()[-8:],
            }
        except Exception as exc:
            start_cond = {'returncode': None, 'pass': False,
                          'tail': [f'{type(exc).__name__}: {exc}']}
        if not start_cond['pass']:
            errors.append({'path': 'check_start_conditions', 'reason': 'fail'})
    input_hashes, missing = _input_hashes(experiment, checkpoint)
    if missing:
        errors.append({'path': 'input_hashes', 'reason': f'missing:{missing}'})
    return {
        'process_check': process,
        'start_conditions': start_cond,
        'input_sha256': input_hashes,
        'missing_inputs': missing,
        'out_dir_flat': resolved_out.parent == parent,
        'existing_owned_files': existing,
        'errors': errors,
        'pass': not errors,
    }


def run_d4(out_dir, *, experiment=H1_EXPERIMENT, checkpoint=H1_CHECKPOINT,
           steps=3000, seed=20261220, approval_basis=''):
    out_dir = Path(out_dir)
    experiment = Path(experiment)
    checkpoint = Path(checkpoint)
    started_at = dt.datetime.now().isoformat(timespec='seconds')
    t_all = time.perf_counter()
    pre = _preflight_checks(
        out_dir, experiment, checkpoint, steps, approval_basis)
    out_dir.mkdir(parents=True, exist_ok=True)
    if experiment.is_file():
        try:
            (out_dir / 'h1_experiment.yaml').write_bytes(
                experiment.read_bytes())
        except Exception:
            pass
    _write_json(out_dir / 'd4_preflight.json', pre)
    raw = yaml.safe_load(experiment.read_text(encoding='utf-8')) \
        if experiment.is_file() else {}
    base_cfg = copy.deepcopy(raw.get('env_cfg', {}))
    decision_interval = int(raw.get('decision_interval', 10))
    init_speed_kmh = float(raw.get('init_speed_kmh', 60.0))
    slow_ckpt = {
        'path': str(checkpoint),
        'sha256': _sha256_file(checkpoint) if checkpoint.is_file() else None,
        'bytes': checkpoint.stat().st_size if checkpoint.is_file() else None,
        'source_note': 'H1 best slow-policy checkpoint; H1 is slow-only '
                       'legacy checkpoint, loaded into MAPPOAgent for both arms',
    }
    if checkpoint.is_file():
        try:
            ck = torch.load(str(checkpoint), map_location='cpu',
                            weights_only=False)
            md = ck.get('metadata') or {}
            slow_ckpt.update({
                'metadata_observation_schema': _jsonable(
                    md.get('observation_schema')),
                'metadata_hyperparameters': _jsonable({
                    k: v for k, v in (md.get('hyperparameters') or {}).items()
                    if k in ('name', 'seed', 'decision_interval', 'device',
                             'algorithm', 'obs', 'action', 'training')}),
                'model_signature': _jsonable(ck.get('model_signature')),
                'policy_state_dict_keys': sorted(
                    (ck.get('policy_state_dict') or {}).keys()),
                'training_step': ck.get('training_step'),
                'done_ep': md.get('done_ep'),
                'best_reward': md.get('best_reward'),
                'has_fast_chase_payload': 'fast_chase' in ck,
                'has_dual_rate_signature': 'dual_rate_signature' in ck,
            })
        except Exception as exc:
            slow_ckpt['metadata_error'] = f'{type(exc).__name__}: {exc}'
    summary = {
        'scope': {
            'task': 'D4 local short-window activity / recording completeness',
            'max_steps_per_arm': 3000,
            'steps_per_arm_requested': int(steps),
            'arms': ['rule', 'learned'],
            'zero_updates': True,
            'full_route_authorized': False,
            'training_authorized': False,
            'cloud_used': False,
            'authorization_basis': str(approval_basis),
            'not_peak_safety_or_method_criterion': True,
        },
        'started_at': started_at,
        'experiment': str(experiment),
        'checkpoint': slow_ckpt,
        'seed': int(seed),
        'approval_basis': str(approval_basis),
        'preflight': pre,
        'arms': {},
        'missing_arms': [],
        'cross_arm': {},
        'overall_pass': False,
        'stop_condition_observed': False,
        'exit_code': 1,
    }
    if not pre['pass']:
        summary['missing_arms'] = ['rule', 'learned']
        summary['stop_condition_observed'] = True
        summary['first_error'] = pre['errors'][0] if pre['errors'] else None
        summary['exit_code'] = 1
        summary['finished_at'] = dt.datetime.now().isoformat(timespec='seconds')
        summary['wall_s'] = time.perf_counter() - t_all
        _write_json(out_dir / 'd4_summary.json', summary)
        _write_json(out_dir / 'd4_run_meta.json', {
            'argv': sys.argv, 'cwd': str(Path.cwd()),
            'python': sys.version, 'torch': torch.__version__,
            'cuda_available': bool(torch.cuda.is_available()),
            'torch_num_threads': int(torch.get_num_threads()),
            'torch_num_interop_threads': int(torch.get_num_interop_threads()),
            'OMP_NUM_THREADS': os.environ.get('OMP_NUM_THREADS'),
            'MKL_NUM_THREADS': os.environ.get('MKL_NUM_THREADS'),
            'started_at': started_at,
            'finished_at': summary['finished_at'],
            'wall_s': summary['wall_s'],
            'exit_code': 1, 'preflight_pass': False,
            'input_sha256': pre.get('input_sha256', {}),
        })
        return 1

    base_hashes = pre['input_sha256']
    for arm in ('rule', 'learned'):
        if arm == 'learned' and not summary['arms'].get('rule', {}).get('pass'):
            summary['missing_arms'].append('learned')
            break
        supply = 'rule' if arm == 'rule' else 'learned'
        cfg = copy.deepcopy(base_cfg)
        cfg['follower_chase_fast_policy'] = True
        cfg['follower_chase_fast_supply'] = supply
        cfg.setdefault('record_ed_audit', True)
        diff = {}
        for k in sorted(set(base_cfg) | set(cfg)):
            if base_cfg.get(k) != cfg.get(k):
                diff[k] = {'h1': _jsonable(base_cfg.get(k)),
                           'derived': _jsonable(cfg.get(k))}
        with open(out_dir / f'd4_{arm}_config.yaml', 'w', encoding='utf-8') as f:
            yaml.safe_dump(cfg, f, sort_keys=False, allow_unicode=True)
        arm_res = _run_arm(
            arm, cfg, experiment, checkpoint, slow_ckpt, int(steps),
            decision_interval, init_speed_kmh, int(seed), out_dir)
        arm_res['config_diff'] = diff
        arm_res['config_file'] = f'd4_{arm}_config.yaml'
        _write_json(out_dir / f'd4_{arm}_meta.json', arm_res)
        summary['arms'][arm] = {
            'pass': arm_res.get('pass'),
            'status': arm_res.get('status'),
            'first_error': arm_res.get('first_error'),
            'errors_count': len(arm_res.get('errors', [])),
            'steps_executed': arm_res.get('steps_executed'),
            'slow_calls': arm_res.get('slow_calls'),
            'fast_provider_calls': arm_res.get('fast_provider_calls'),
            'fast_event_count': arm_res.get('fast_event_count'),
            'checks': arm_res.get('checks'),
            'coverage': arm_res.get('coverage'),
            'timing': arm_res.get('timing'),
            'weights': arm_res.get('weights'),
            'provider': arm_res.get('provider'),
            'files': arm_res.get('files'),
        }
        if not arm_res.get('pass'):
            summary['stop_condition_observed'] = True
            summary['first_error'] = arm_res.get('first_error')
            if arm == 'rule':
                summary['missing_arms'].append('learned')
            break

    rule = summary['arms'].get('rule') or {}
    learned = summary['arms'].get('learned') or {}
    cross = {}
    if rule and learned and rule.get('pass') and learned.get('pass'):
        rule_meta = json.loads((out_dir / 'd4_rule_meta.json').read_text(
            encoding='utf-8'))
        learned_meta = json.loads((out_dir / 'd4_learned_meta.json').read_text(
            encoding='utf-8'))
        cross = {
            'initial_obs_equal': (
                rule_meta['initial_state']['obs_sha256'] ==
                learned_meta['initial_state']['obs_sha256']),
            'initial_state_equal': (
                rule_meta['initial_state']['trains'] ==
                learned_meta['initial_state']['trains']),
            'initial_train_heads_equal': (
                rule_meta['initial_state']['train_heads_m'] ==
                learned_meta['initial_state']['train_heads_m']),
            'slow_policy_state_equal': (
                rule_meta['weights'].get('slow_policy_state_sha256') ==
                learned_meta['weights'].get('slow_policy_state_sha256')),
            'step0_slow_action_equal': (
                rule_meta is not None and learned_meta is not None
                and _step0_action(rule_meta) == _step0_action(learned_meta)),
            'arms_differ_only_in_fast_supply_and_fast_agent': (
                rule_meta['supply'] == 'rule'
                and learned_meta['supply'] == 'learned'
                and rule_meta['weights'].get('fast_agent_present') is False
                and learned_meta['weights'].get('fast_agent_present') is True
                and learned_meta['weights'].get('fast_training_step') == 0),
            'rule_provider_real': bool(
                rule_meta['provider']['is_real_rule_provider']),
            'learned_provider_real': bool(
                learned_meta['provider']['is_real_learned_provider']
                and learned_meta['provider']['learned_agent_is_fast_chase']),
        }
    summary['cross_arm'] = cross
    summary['all_arms_completed'] = bool(
        rule.get('status') == 'completed' and
        learned.get('status') == 'completed')
    summary['both_arms_pass'] = bool(
        rule.get('pass') and learned.get('pass'))
    summary['cross_arm_checks_pass'] = bool(
        cross and all(cross.values()))
    summary['overall_pass'] = bool(
        pre['pass'] and summary['all_arms_completed'] and
        summary['both_arms_pass'] and summary['cross_arm_checks_pass'])
    summary['exit_code'] = 0 if summary['overall_pass'] else 1
    if not summary['overall_pass']:
        summary['stop_condition_observed'] = True
        if 'first_error' not in summary:
            if not summary['all_arms_completed']:
                summary['missing_arms'] = [
                    a for a in ('rule', 'learned')
                    if (summary['arms'].get(a) or {}).get('status')
                    != 'completed']
            bad = [k for k, v in (cross or {}).items() if not v]
            if bad:
                summary['first_error'] = {
                    'path': f'cross_arm.{bad[0]}', 'reason': 'check_failed'}
    after_hashes, after_missing = _input_hashes(experiment, checkpoint)
    source_unchanged = bool(after_hashes == base_hashes and not after_missing)
    summary['source_unchanged'] = source_unchanged
    if not source_unchanged:
        summary['overall_pass'] = False
        summary['exit_code'] = 1
        summary['stop_condition_observed'] = True
        summary['first_error'] = summary.get('first_error') or {
            'path': 'input_sha256', 'reason': 'input_changed_during_run'}
    summary['finished_at'] = dt.datetime.now().isoformat(timespec='seconds')
    summary['wall_s'] = time.perf_counter() - t_all
    _write_json(out_dir / 'd4_summary.json', summary)
    _write_json(out_dir / 'd4_run_meta.json', {
        'argv': sys.argv, 'cwd': str(Path.cwd()),
        'python': sys.version, 'torch': torch.__version__,
        'cuda_available': bool(torch.cuda.is_available()),
        'torch_num_threads': int(torch.get_num_threads()),
        'torch_num_interop_threads': int(torch.get_num_interop_threads()),
        'OMP_NUM_THREADS': os.environ.get('OMP_NUM_THREADS'),
        'MKL_NUM_THREADS': os.environ.get('MKL_NUM_THREADS'),
        'started_at': started_at,
        'finished_at': summary['finished_at'],
        'wall_s': summary['wall_s'],
        'exit_code': summary['exit_code'],
        'preflight_pass': pre['pass'],
        'approval_basis': str(approval_basis),
        'input_sha256_before': base_hashes,
        'input_sha256_after': after_hashes,
        'source_unchanged': source_unchanged,
    })
    return int(summary['exit_code'])


def _step0_action(meta):
    if not isinstance(meta, dict):
        return None
    return meta.get('initial_slow_action')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', type=Path, required=True)
    ap.add_argument('--experiment', type=Path, default=H1_EXPERIMENT)
    ap.add_argument('--checkpoint', type=Path, default=H1_CHECKPOINT)
    ap.add_argument('--steps', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=20261220)
    ap.add_argument('--approval-basis', default='')
    ns = ap.parse_args()
    return run_d4(
        ns.out_dir, experiment=ns.experiment, checkpoint=ns.checkpoint,
        steps=ns.steps, seed=ns.seed, approval_basis=ns.approval_basis)


if __name__ == '__main__':
    raise SystemExit(main())
