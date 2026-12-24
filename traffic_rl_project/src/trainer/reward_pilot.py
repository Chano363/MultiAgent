"""Local paired reward pilot: fixed design, fresh initialization, synchronous checks."""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
import yaml

from src.algorithms.mappo_agent import AB_PRIORS
from src.environments.train_fleet_env import GAP_EFF_MARGIN
from src.trainer.config_schema import cfg_to_dict, parse_experiment_yaml
from src.trainer.dual_rate_e4 import (
    DUAL_RATE_ARMS, DUAL_RATE_PREFIX,  # noqa: F401 (re-exported)
    audit_dual_rate_eval, check_eval_protocol, guard_dispatch,
    supervise_process, verify_dual_rate_bc_arm, verify_dual_rate_bc_group,
    verify_dual_rate_eval, write_eval_markers,
)
from src.trainer.dual_rate_e4 import dual_rate_pair

BASE = Path('configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml')
COLLECTOR = Path('scripts/probes/paired_reward_collector.py')
EVAL_EPS = (0, 5, 10, 15, 20)
LEGACY_ARMS = ('A', 'B', 'C')
OBS_ARMS = ('D0', 'D1')
P3_ARMS = ('A0', 'A1')
PRIOR_ARMS = ('A1', 'A1-E')
P3_ALL = ('A0', 'A1', 'A1-E')
HANDOFF_ARMS = ('H0', 'H1')
HANDOFF_PREFIX = 'handoff_traction_s2_'
DUAL_RATE_TAG_PATTERN = DUAL_RATE_PREFIX + r'\d{8}_\d{6}'
ALL_ARMS = LEGACY_ARMS + OBS_ARMS + P3_ALL + HANDOFF_ARMS + DUAL_RATE_ARMS


def p3_pair(root):
    """The tag fixes A1's partner before either worker starts writing files."""
    return PRIOR_ARMS if Path(root).name.startswith('p3_ab_prior_s2_') else P3_ARMS


def handoff_pair(root):
    """ADR-129 pilot pair: H0 = pre-handoff rule traction, H1 = policy traction."""
    return HANDOFF_ARMS if Path(root).name.startswith(HANDOFF_PREFIX) else None


def pilot_pair(root):
    dual = dual_rate_pair(root)
    if dual is not None:
        return dual
    arms = handoff_pair(root)
    return arms if arms is not None else p3_pair(root)


def _serialized_eval_pair(root):
    if handoff_pair(root) == HANDOFF_ARMS:
        return HANDOFF_ARMS
    if p3_pair(root) == PRIOR_ARMS:
        return PRIOR_ARMS
    return None


def require_prior_launch(root):
    """Preparation alone is not a launch receipt, even via run_training.py."""
    root = Path(root)
    if dual_rate_pair(root) == DUAL_RATE_ARMS:
        for flag in ('gate.ok', 'launched', 'launch_anchor.json'):
            if not (root / flag).is_file():
                raise RuntimeError(f'missing launch receipt: {flag}')
        return
    if p3_pair(root) != PRIOR_ARMS:
        return
    for flag in ('gate.ok', 'launched', 'review.json'):
        if not (root / flag).is_file():
            raise RuntimeError(f'missing launch receipt: {flag}')
    receipt = json.loads((root / 'review.json').read_text(encoding='utf-8-sig'))
    if (receipt.get('tag') != root.name or receipt.get('status') != 'active'
            or not str(receipt.get('id')).startswith('aut_')
            or not str(receipt.get('session')).startswith('ses_')
            or receipt.get('launch_approved') is not True):
        raise RuntimeError('missing launch approval or OpenCode review')


def design(root, arm, *, parallel=False):
    if arm not in ALL_ARMS:
        raise ValueError(arm)
    raw = yaml.safe_load(BASE.read_text(encoding='utf8'))
    path = root / arm
    extension = (Path(root) / 'extension.json').is_file()
    raw.update(name=f'{root.name}_{arm}', seed=2, decision_trace=True, reward_pilot=True,
               reward_pilot_parallel=bool(parallel),
               device='cpu', omp_num_threads=1, dirs=dict(
                   checkpoint_dir=str(path), results_dir=str(path / 'results'),
                   figures_dir=str(path / 'figures')))
    if extension:
        raw['episodes'] = 40
    if arm in DUAL_RATE_ARMS:
        if dual_rate_pair(root) != DUAL_RATE_ARMS:
            raise ValueError(f'{arm} requires dual_rate_e_pair_s2_ pair root')
        # D1 approved explicit equal fast learning rate (same numeric value as
        # source implicit fallback 2e-5); never rely on a hidden fallback.
        raw['algo_params']['fast_learning_rate'] = 2e-5
        raw['env_cfg'].update(
            record_ed_audit=True, speed_under_w=10.0, speed_ref_w=0.0,
            gap_eff_shape='valid_l1', gap_eff_scale_m=150.0, gap_eff_w=24.0,
            reward_combine='add', formation_relative_speed_obs=False,
            ab_request_mode='continuous', follower_traction_handoff=True,
            follower_chase_fast_policy=True,
            follower_chase_fast_supply=('learned' if arm == 'F' else 'rule'))
    elif arm in OBS_ARMS:
        if parallel:
            raise ValueError('observation pilot uses independent fresh BC per arm')
        raw['env_cfg'].update(
            record_ed_audit=True, speed_under_w=10.0, speed_ref_w=0.0,
            gap_eff_shape='valid_l1', gap_eff_scale_m=150.0, gap_eff_w=24.0,
            reward_combine='add', formation_relative_speed_obs=(arm == 'D1'))
    elif arm in HANDOFF_ARMS:
        if arm not in (handoff_pair(root) or ()):
            raise ValueError(f'{arm} not in selected handoff pair')
        raw['env_cfg'].update(
            record_ed_audit=True, speed_under_w=10.0, speed_ref_w=0.0,
            gap_eff_shape='valid_l1', gap_eff_scale_m=150.0, gap_eff_w=24.0,
            reward_combine='add', formation_relative_speed_obs=False,
            ab_request_mode='continuous',
            follower_traction_handoff=(arm == 'H1'))
    elif arm in P3_ALL:
        if arm not in p3_pair(root):
            raise ValueError(f'{arm} not in selected P3 pair')
        raw['env_cfg'].update(
            record_ed_audit=True, speed_under_w=10.0, speed_ref_w=0.0,
            gap_eff_shape='valid_l1', gap_eff_scale_m=150.0, gap_eff_w=24.0,
            reward_combine='add', formation_relative_speed_obs=False,
            ab_request_mode=('continuous' if arm == 'A0' else 'discrete'))
        if arm == 'A1-E':
            raw['algo_params']['ab_prior'] = 'explore'
    else:
        raw['env_cfg'].update(
            record_ed_audit=True, speed_under_w=10.0, speed_ref_w=0.0 if arm == 'C' else 5.0,
            gap_eff_shape='legacy' if arm == 'A' else 'valid_l1',
            gap_eff_scale_m=150.0, gap_eff_w=3.0 if arm == 'A' else 24.0,
            reward_combine='add')
    return raw


def validate_config(cfg):
    path = Path(cfg.checkpoint_dir)
    experiment = path / 'experiment.yaml'
    arm = path.name
    if arm in OBS_ARMS and cfg.reward_pilot_parallel:
        raise ValueError('frozen observation pilot requires reward_pilot_parallel=false')
    if arm in P3_ALL and not cfg.reward_pilot_parallel:
        raise ValueError('paired AB pilot requires reward_pilot_parallel=true for the BC gate')
    if arm in DUAL_RATE_ARMS and dual_rate_pair(path.parent) != DUAL_RATE_ARMS:
        raise ValueError('dual-rate arm requires dual_rate_e_pair_s2_ pair root')
    raw_cfg = parse_experiment_yaml(experiment)
    cfg_dict, raw_dict = cfg_to_dict(cfg), cfg_to_dict(raw_cfg)
    paired_resume = P3_ALL + HANDOFF_ARMS + DUAL_RATE_ARMS
    if cfg.resume:
        if arm not in paired_resume:
            raise ValueError('only paired pilots support same-run frozen-checkpoint resume')
        if cfg.start_ep != -1:
            raise ValueError('paired pilot resume forbids start_ep override')
        target = Path(cfg.resume).resolve()
        if target.parent != path.resolve() or not target.is_file():
            raise ValueError('paired pilot resume must reference its own arm checkpoint')
        if arm in DUAL_RATE_ARMS:
            from src.trainer import dual_rate_extension as _ext
            if _ext.is_extension_root(path.parent):
                if cfg.resume_weights_only:
                    raise ValueError(
                        'dual-rate extension forbids --resume-weights-only')
                _ext.validate_extension_resume_config(cfg, path)
            elif cfg.resume_weights_only:
                if target.name != 'bc_warmstart.pt':
                    raise ValueError(
                        'dual-rate weights-only resume must start from own bc_warmstart.pt')
            elif target.name == 'bc_warmstart.pt':
                raise ValueError(
                    'dual-rate BC update start requires --resume-weights-only')
        elif cfg.resume_weights_only:
            raise ValueError('paired pilot resume requires full checkpoint without overrides')
        cfg_dict['resume'] = raw_dict.get('resume', '')
        cfg_dict['resume_weights_only'] = raw_dict.get('resume_weights_only', False)
        cfg_dict['start_ep'] = raw_dict.get('start_ep', -1)
    from src.trainer import dual_rate_extension as _ext
    expected_episodes = _ext.target_episodes_for_root(path.parent)
    if (cfg_dict != raw_dict
            or yaml.safe_load(experiment.read_text()) != design(
                path.parent, arm, parallel=cfg.reward_pilot_parallel)
            or (cfg.resume and arm not in paired_resume)
            or not cfg.warm_start or not cfg.n_env_parallel
            or (cfg.episodes, cfg.n_env, cfg.log_interval, cfg.init_speed_kmh)
            != (expected_episodes, 4, 1, 60)
            or cfg.random_init_speed or cfg.env_cfg['max_steps'] != 31500
            or cfg.curriculum != '31500:0' or cfg.env_cfg['route_end_m'] != 49600):
        raise ValueError('pilot requires the frozen design without overrides')
    if arm in DUAL_RATE_ARMS:
        if bool(cfg.env_cfg.get('formation_relative_speed_obs')):
            raise ValueError('dual-rate pair requires the 12D observation')
        if cfg.env_cfg.get('ab_request_mode') != 'continuous':
            raise ValueError('dual-rate pair requires continuous AB residual')
        if cfg.algo_params.get('ab_prior') is not None:
            raise ValueError('dual-rate pair has no discrete AB prior')
        if bool(cfg.env_cfg.get('follower_traction_handoff', False)) is not True:
            raise ValueError('dual-rate pair requires follower_traction_handoff=true')
        if bool(cfg.env_cfg.get('follower_chase_fast_policy', False)) is not True:
            raise ValueError('dual-rate arm requires follower_chase_fast_policy=true')
        expected_supply = 'learned' if arm == 'F' else 'rule'
        if cfg.env_cfg.get('follower_chase_fast_supply') != expected_supply:
            raise ValueError(f'{arm} dual-rate arm/supply mismatch')
        if not cfg.reward_pilot_parallel:
            raise ValueError('dual-rate pair requires reward_pilot_parallel=true')
        if str(cfg.name) != f'{path.parent.name}_{arm}':
            raise ValueError(f'{arm} dual-rate arm name mismatch')
    if arm in OBS_ARMS and bool(cfg.env_cfg.get('formation_relative_speed_obs')) != (arm == 'D1'):
        raise ValueError('frozen observation pilot mismatch')
    if arm in HANDOFF_ARMS:
        if bool(cfg.env_cfg.get('formation_relative_speed_obs')):
            raise ValueError('handoff pilot requires the 12D observation')
        if cfg.env_cfg.get('ab_request_mode') != 'continuous':
            raise ValueError('handoff pilot requires continuous AB residual')
        if (cfg.algo_params.get('ab_prior') is not None):
            raise ValueError('handoff pilot has no discrete AB prior')
        if bool(cfg.env_cfg.get('follower_traction_handoff', False)) != (arm == 'H1'):
            raise ValueError('handoff pilot traction handoff mismatch')
    if arm in P3_ALL:
        if bool(cfg.env_cfg.get('formation_relative_speed_obs')):
            raise ValueError('paired AB pilot requires the 12D observation')
        expected = 'continuous' if arm == 'A0' else 'discrete'
        if cfg.env_cfg.get('ab_request_mode') != expected:
            raise ValueError('paired AB request mode mismatch')
        if cfg.algo_params.get('ab_prior', 'matched') != (
                'explore' if arm == 'A1-E' else 'matched'):
            raise ValueError('paired AB prior mismatch')


def verify_bc_group(root):
    """Require all three fresh BC checkpoints to contain bitwise-equal tensors."""
    root = Path(root)
    loaded = {}
    for arm in 'ABC':
        ckpt = root / arm / 'bc_warmstart.pt'
        if not ckpt.is_file():
            raise RuntimeError(f'BC checkpoint missing: {ckpt}')
        loaded[arm] = torch.load(ckpt, weights_only=False, map_location='cpu')
    ref = loaded['A']
    for arm in 'BC':
        for key in ('policy_state_dict', 'value_state_dict'):
            state, expected = loaded[arm].get(key), ref.get(key)
            if not isinstance(state, dict) or not isinstance(expected, dict):
                raise RuntimeError(f'BC checkpoint missing {key}: {arm}')
            if state.keys() != expected.keys() or not all(
                    torch.isfinite(v).all() and torch.equal(v, expected[k])
                    for k, v in state.items()):
                raise RuntimeError(f'BC initialization mismatch: {arm} {key}')
    return {arm: hashlib.sha256((root / arm / 'bc_warmstart.pt').read_bytes()).hexdigest()
            for arm in 'ABC'}


def verify_p3_bc_group(root):
    """Only A0 lacks an AB head. For A1 vs A1-E only its bias may differ."""
    root = Path(root)
    arms = p3_pair(root)
    loaded = {}
    shared = {}
    for arm in arms:
        ckpt = root / arm / 'bc_warmstart.pt'
        if not ckpt.is_file():
            raise RuntimeError(f'BC checkpoint missing: {ckpt}')
        loaded[arm] = torch.load(ckpt, weights_only=False, map_location='cpu')
        policy = loaded[arm].get('policy_state_dict')
        value = loaded[arm].get('value_state_dict')
        if not isinstance(policy, dict) or not policy or not isinstance(value, dict) or not value:
            raise RuntimeError(f'P3 BC missing policy or value: {arm}')
        meta = loaded[arm].get('metadata') or {}
        head = {k for k in policy if k.startswith('ab_head.')}
        shared[arm] = ({k: v for k, v in policy.items() if k not in head}, value)
        if arm == 'A0':
            if head or meta.get('ab_request_mode') == 'discrete':
                raise RuntimeError('P3 A0 unexpected discrete head or metadata')
            continue
        if head != {'ab_head.weight', 'ab_head.bias'}:
            raise RuntimeError(f'P3 BC policy keys mismatch: {arm}')
        weight, bias = policy['ab_head.weight'], policy['ab_head.bias']
        if not torch.all(weight == 0):
            raise RuntimeError(f'P3 {arm} BC AB head weight is not zero-prior')
        prior = AB_PRIORS['explore' if arm == 'A1-E' else 'matched']
        if not torch.equal(bias, torch.tensor(prior, dtype=torch.float32).log()):
            raise RuntimeError(f'P3 {arm} BC AB head prior mismatch')
        if meta.get('ab_request_mode') != 'discrete' or meta.get('ab_head_preserved') is not True:
            raise RuntimeError(f'P3 BC metadata mismatch: {arm}')
        if arms == PRIOR_ARMS:
            judge = json.loads((ckpt.parent / 'bc_warmstart_judge.json').read_text())
            if (meta.get('ab_prior_probs') != list(prior) or judge.get('pass') is not True
                    or judge.get('ab_prior_probs') != list(prior)):
                raise RuntimeError(f'P3 BC prior metadata or judge mismatch: {arm}')
            shared[arm][0]['ab_head.weight'] = weight
    for expected, state in zip(shared[arms[0]], shared[arms[1]]):
        if not expected or state.keys() != expected.keys() or not all(
                torch.isfinite(v).all() and v.dtype == expected[k].dtype
                and torch.equal(v, expected[k]) for k, v in state.items()):
            raise RuntimeError('P3 BC shared weight mismatch')
    return {arm: hashlib.sha256((root / arm / 'bc_warmstart.pt').read_bytes()).hexdigest()
            for arm in arms}


def verify_handoff_bc_group(root):
    """H0/H1 fresh BC checkpoints are per-interface; each metadata must match."""
    root = Path(root)
    if handoff_pair(root) != HANDOFF_ARMS:
        raise ValueError('not a handoff traction pilot root')
    digests = {}
    for arm in HANDOFF_ARMS:
        arm_dir = root / arm
        ckpt = arm_dir / 'bc_warmstart.pt'
        judge_path = arm_dir / 'bc_warmstart_judge.json'
        if not ckpt.is_file() or not judge_path.is_file():
            raise RuntimeError(f'handoff BC missing for {arm}: {ckpt}')
        judge = json.loads(judge_path.read_text(encoding='utf-8'))
        if judge.get('pass') is not True:
            raise RuntimeError(f'handoff BC judge failed for {arm}')
        expected = arm == 'H1'
        if bool(judge.get('follower_traction_handoff', False)) != expected:
            raise RuntimeError(f'handoff BC metadata mismatch: {arm}')
        if judge.get('kind') != 'bc_warmstart' or judge.get('num_agents') != 3:
            raise RuntimeError(f'handoff BC identity mismatch: {arm}')
        if expected and not str(judge.get('label', '')).startswith('追随列追距牵引 handoff'):
            raise RuntimeError(f'handoff BC label mismatch: {arm}')
        saved = torch.load(ckpt, map_location='cpu', weights_only=False)
        meta = saved.get('metadata') if isinstance(saved, dict) else None
        policy = saved.get('policy_state_dict') if isinstance(saved, dict) else None
        value = saved.get('value_state_dict') if isinstance(saved, dict) else None
        if (not isinstance(meta, dict) or not isinstance(policy, dict) or not policy
                or not isinstance(value, dict) or not value):
            raise RuntimeError(f'handoff BC checkpoint incomplete: {arm}')
        if bool(meta.get('follower_traction_handoff', False)) != expected:
            raise RuntimeError(f'handoff BC checkpoint metadata mismatch: {arm}')
        if not all(torch.isfinite(v).all() for v in list(policy.values()) + list(value.values())):
            raise RuntimeError(f'handoff BC checkpoint nonfinite: {arm}')
        digests[arm] = hashlib.sha256(ckpt.read_bytes()).hexdigest()
    return digests


def _atomic_json(path, payload):
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(payload, indent=2, allow_nan=False))
    os.replace(tmp, path)


def _wait_for_prior_eval(root, ep, arm, timeout_s=7200):
    """Serialize full-route evals for memory-safe pairs to cap host memory use."""
    root = Path(root)
    arms = _serialized_eval_pair(root)
    if arms is None or arm != arms[1]:
        return
    marker = root / f'eval_done.ep{int(ep):02d}.{arms[0]}.json'
    deadline = time.monotonic() + timeout_s
    while not marker.is_file():
        if (root / 'FAILED').exists() or (root / 'STOP').exists():
            raise RuntimeError(f'parallel pilot stopped before eval ep{ep} {arm}')
        if time.monotonic() >= deadline:
            raise RuntimeError(f'timeout waiting for eval ep{ep} {arm}')
        time.sleep(2)


def _mark_prior_eval(root, ep, arm):
    root = Path(root)
    arms = _serialized_eval_pair(root)
    if arms is not None and arm == arms[0]:
        _atomic_json(root / f'eval_done.ep{int(ep):02d}.{arm}.json',
                     {'arm': arm, 'ep': int(ep)})


def _wait_for_group(root, stem, timeout_s=3600, arms='ABC'):
    """Wait until all arms publish a marker; abort if the supervisor records failure."""
    root = Path(root)
    deadline = time.monotonic() + timeout_s
    while True:
        if (root / 'FAILED').exists() or (root / 'STOP').exists():
            raise RuntimeError(f'parallel pilot stopped while waiting for {stem}')
        if all((root / f'{stem}.{arm}.json').is_file() for arm in arms):
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f'parallel BC barrier timeout: {stem}')
        time.sleep(2)


def synchronize_bc(cfg):
    """Cross-arm BC gate: fresh checkpoints must agree before any BC eval or RL.

    Dual-rate F/R arms are produced serially and must never wait for a peer
    that is not running: each arm publishes its own ready/verified markers
    immediately.  The dual-side equality check runs only when both arm
    checkpoints/judges exist; evaluation itself re-verifies both sides.
    """
    root = Path(cfg.checkpoint_dir).parent
    arm = Path(cfg.checkpoint_dir).name
    ckpt = Path(cfg.checkpoint_dir) / 'bc_warmstart.pt'
    if arm in DUAL_RATE_ARMS:
        if dual_rate_pair(root) != DUAL_RATE_ARMS:
            raise ValueError('parallel BC gate requires a valid dual-rate pair root')
        if not ckpt.is_file():
            raise RuntimeError(f'BC checkpoint missing: {ckpt}')
        own = verify_dual_rate_bc_arm(root, arm)
        _atomic_json(root / f'bc_ready.{arm}.json', {
            'arm': arm, 'file_size': ckpt.stat().st_size})
        _atomic_json(root / f'bc_verified.{arm}.json', {
            'arm': arm, 'digests': own})
        peer = 'R' if arm == 'F' else 'F'
        if ((root / peer / 'bc_warmstart.pt').is_file()
                and (root / peer / 'bc_warmstart_judge.json').is_file()):
            full = verify_dual_rate_bc_group(root)
            _atomic_json(root / 'bc_pair_verified.json', full)
            return full['digests']
        return own
    if arm in LEGACY_ARMS:
        arms, verify = LEGACY_ARMS, verify_bc_group
    elif arm in HANDOFF_ARMS:
        arms, verify = HANDOFF_ARMS, verify_handoff_bc_group
    elif arm in p3_pair(root):
        arms, verify = p3_pair(root), verify_p3_bc_group
    else:
        raise ValueError('parallel BC gate requires a valid pilot arm')
    _atomic_json(root / f'bc_ready.{arm}.json', {
        'arm': arm, 'file_size': ckpt.stat().st_size})
    _wait_for_group(root, 'bc_ready', arms=arms)
    digests = verify(root)
    _atomic_json(root / f'bc_verified.{arm}.json', {'arm': arm, 'digests': digests})
    _wait_for_group(root, 'bc_verified', arms=arms)
    return digests


def check_bc(path):
    path = Path(path)
    if path.name in DUAL_RATE_ARMS:
        verify_dual_rate_bc_group(path.parent)
        return None
    if path.name in P3_ALL:
        verify_p3_bc_group(path.parent)
        return None
    if path.name in HANDOFF_ARMS:
        verify_handoff_bc_group(path.parent)
        return None
    current = torch.load(path / 'bc_warmstart.pt', weights_only=False, map_location='cpu')
    if path.name == 'A':
        return None
    ref = torch.load(path.parent / 'A' / 'bc_warmstart.pt',
                     weights_only=False, map_location='cpu')
    for key in ('policy_state_dict', 'value_state_dict'):
        state = current[key]
        if state.keys() != ref[key].keys() or not all(
                torch.isfinite(v).all() and torch.equal(v, ref[key][k]) for k, v in state.items()):
            raise RuntimeError(f'BC initialization mismatch: {path.name} {key}')
    return None


def summarize(out, env_cfg):
    payload = json.loads((out / 'result.json').read_text())
    m = payload['result']
    n = json.loads((out / 'intervals.json').read_text())['step_count']
    meta = payload['metadata']
    if any(env_cfg[k] != v for k, v in meta['reward_runtime'].items()):
        raise RuntimeError('training and evaluation reward options differ')
    with np.load(out / 'trajectory.npz') as z:
        gap, safe = z['gap_air'], z['safe_gap_m']
        vel = np.stack([z[f'train{i}_velocity_mps'][:, 0] for i in range(3)], axis=1)
        names = z['reward_term_names'].tolist()
        terms = z['reward_terms']
        if (len(gap) != n or not np.isfinite(terms).all()
                or not np.isclose(m['reward'], z['reward'].sum(), rtol=1e-9, atol=1e-6)):
            raise RuntimeError('invalid trajectory or inconsistent reward')
    valid = np.isfinite(safe)
    counts = valid.sum(axis=1)
    err = np.where(valid, gap - GAP_EFF_MARGIN * safe, 0.0)
    metric = np.mean(np.abs(err.sum(axis=1)) / np.maximum(counts, 1))
    if not np.isclose(metric, m['gap_err_mean_abs_m'], atol=1e-6, rtol=0):
        raise RuntimeError('official gap mismatch')
    strata = {}
    for k in range(3):
        mask = counts == k
        strata[k] = dict(steps=int(mask.sum()), sums=dict(zip(names, terms[mask].sum(axis=0))))
    endpoint_m = float(payload['endpoint_m'])
    route_end_m = float(payload.get('route_end_m', env_cfg.get('route_end_m', 49600)))
    smoke = bool(payload.get('smoke', False))
    return dict(
        results={'decompose_M1_rl': m}, source=str(out), steps=n, time_s=n * 0.1,
        endpoint_m=endpoint_m, route_end_m=route_end_m, smoke=smoke,
        route_complete=bool(endpoint_m >= route_end_m and not smoke),
        terms_by_valid_pair_count=strata,
        pair_missing_steps=(~valid).sum(axis=0).tolist(),
        pair_mae_m=(np.abs(err).sum(axis=0) / valid.sum(axis=0)).tolist(),
        relative_speed_mae_mps=np.abs(np.diff(vel, axis=1)).mean(axis=0).tolist(),
        checkpoint_sha256=meta['checkpoint_sha256'], policy_mode=meta['policy_mode'],
        completed=bool(endpoint_m >= 49600 and n <= 31500))


def evaluate_checkpoint(cfg, ep, filename):
    # External process avoids consuming training RNG; workers idle during evaluation.
    path = Path(cfg.checkpoint_dir)
    arm = path.name
    from src.trainer.dual_rate_e4 import (
        DISPATCH_ENV as DUAL_RATE_DISPATCH_ENV,
        validate_dual_evaluation_authorization,
    )
    dispatch = validate_dual_evaluation_authorization(
        cfg=cfg, ep=ep, checkpoint=path / filename, clock=None)
    is_dual = arm in DUAL_RATE_ARMS and dual_rate_pair(path.parent) == DUAL_RATE_ARMS
    if is_dual and not isinstance(dispatch, dict):
        raise RuntimeError('dual-rate evaluation missing dispatch authorization')
    if ep == 0 and is_dual:
        verify_dual_rate_bc_group(path.parent)
    elif ep == 0 and arm in P3_ALL:
        verify_p3_bc_group(path.parent)
    elif ep == 0 and arm in HANDOFF_ARMS:
        verify_handoff_bc_group(path.parent)
    elif ep == 0 and arm not in OBS_ARMS:
        if cfg.reward_pilot_parallel:
            verify_bc_group(path.parent)
        else:
            check_bc(path)
    from src.trainer import dual_rate_extension as _ext
    if is_dual and ep not in _ext.eval_eps_for_root(path.parent):
        raise ValueError(ep)
    if not is_dual and ep not in EVAL_EPS:
        raise ValueError(ep)
    _wait_for_prior_eval(path.parent, ep, arm)
    # A evaluates its BC first so B/C can compare immediately while A runs rule-only.
    # The observation pilot evaluates the shared rule once from D0 and does not force
    # 12D/14D BC weights or deterministic traces to be identical. The paired AB pilot
    # evaluates the shared rule once from the control arm; handoff pair H0 is control.
    # Dual-rate F/R: each arm evaluates its own frozen BC under the same protocol; no
    # rule-only overlay is allowed on F (learned) and arms never wait for each other.
    control = pilot_pair(path.parent)[0]
    if is_dual:
        order = [False]
    else:
        order = [False, True] if ep == 0 and arm in ('A', 'D0', control) else [False]
    for rule in order:
        name = 'rule' if rule else ('bc' if ep == 0 else f'fixed_ep{ep:02d}')
        out = path / 'eval' / name
        cmd = [sys.executable, str(COLLECTOR), '--experiment', str(path / 'experiment.yaml'),
               '--checkpoint', str(path / filename), '--eval-seed', '0', '--fixed-speed', '60',
               '--max-steps', '45000', '--out-dir', str(out)]
        if is_dual:
            guard_dispatch(path.parent)
            child_env = os.environ.copy()
            child_env[DUAL_RATE_DISPATCH_ENV] = dispatch['collector_token']
            supervise_process(
                cmd, root=path.parent, label=f'collector {arm}/{name}',
                env=child_env)
        else:
            subprocess.run(cmd + (['--rule-only'] if rule else []), check=True)
        summary = summarize(out, cfg.env_cfg)
        report = out.with_suffix('.json')
        m = summary['results']['decompose_M1_rl']
        if is_dual:
            protocol = check_eval_protocol(
                out / 'result.json', arm, env_cfg=cfg.env_cfg)
            if not protocol.get('ok'):
                raise RuntimeError(
                    f'dual-rate eval protocol mismatch {arm}/{name}: {protocol}')
            try:
                audit = audit_dual_rate_eval(
                    out, arm,
                    v_min=float(cfg.env_cfg.get('v_min', 11.111)),
                    v_max=float(cfg.env_cfg.get('v_max', 20.833333333333332)))
            except Exception as exc:
                raise RuntimeError(
                    f'dual-rate request-to-output audit failed {arm}/{name}: {exc}') from exc
            summary['request_to_output_audit'] = audit
            summary['protocol'] = protocol
            _atomic_json(report, summary)
            safety_ok = bool(
                summary['route_complete'] and summary['completed']
                and 0 < m['peak_coupler_kN'] <= 1500
                and m['band_rate'] >= 0.90 and m['rear_end_steps'] == 0
                and m['gap_min_m'] > 0)
        else:
            _atomic_json(report, summary)
            safety_ok = bool(
                summary['completed'] and 0 < m['peak_coupler_kN'] <= 1500
                and m['band_rate'] >= 0.90 and m['rear_end_steps'] == 0
                and m['gap_min_m'] > 0)
        if not safety_ok:
            raise RuntimeError(f'Fixed-60 safety/completion stop: {report}')
        if is_dual:
            evidence = verify_dual_rate_eval(
                path.parent, arm, name, env_cfg=cfg.env_cfg,
                require_marker=False)
            write_eval_markers(path.parent, arm, name, evidence)
        if not rule and ep == 0 and arm in LEGACY_ARMS and arm != 'A':
            ref_path = path.parent / 'A/eval/bc.json'
            if cfg.reward_pilot_parallel:
                deadline = time.monotonic() + 3600
                while not ref_path.is_file():
                    if (path.parent / 'FAILED').exists() or (path.parent / 'STOP').exists():
                        raise RuntimeError('parallel pilot stopped before A BC evaluation')
                    if time.monotonic() >= deadline:
                        raise RuntimeError('timeout waiting for A BC evaluation')
                    time.sleep(2)
            ref = json.loads(ref_path.read_text())
            for key in ('peak_coupler_kN', 'band_rate', 'gap_err_mean_abs_m', 'viol'):
                if m[key] != ref['results']['decompose_M1_rl'][key]:
                    raise RuntimeError(f'BC deterministic replay mismatch: {key}')
    _mark_prior_eval(path.parent, ep, arm)
    if ep == 0 and arm in PRIOR_ARMS and p3_pair(path.parent) == PRIOR_ARMS:
        root = path.parent
        _atomic_json(root / f'bc_evaluated.{arm}.json', {'arm': arm})
        _wait_for_group(root, 'bc_evaluated', arms=PRIOR_ARMS)
        control, treatment = [
            json.loads((root / a / 'eval/bc.json').read_text()) for a in PRIOR_ARMS]
        for key in ('results', 'steps', 'pair_mae_m', 'pair_missing_steps',
                    'relative_speed_mae_mps', 'terms_by_valid_pair_count'):
            if control[key] != treatment[key]:
                raise RuntimeError(f'BC deterministic replay mismatch: {key}')


def input_hashes(root):
    paths = [BASE, COLLECTOR, Path('run_training.py'), Path('scripts/local/reward_abc.py'),
             Path('scripts/cloud/reward_abc_cloud.py'),
             Path('scripts/probes/judge_window_multiset.py'),
             Path('scripts/probes/judge_window_ab.py'),
             Path('scripts/local/reward_abc.ps1'), Path('scripts/local/reward_abc.vbs'),
             Path(yaml.safe_load(BASE.read_text())['env_cfg']['speed_ref_table']),
             *sorted(Path('src').rglob('*.py')), *sorted(Path(root).glob('*/experiment.yaml'))]
    if any((Path(root) / arm).exists() for arm in OBS_ARMS):
        paths.extend([Path('scripts/local/obs_pair.py'), Path('scripts/local/obs_pair.ps1'),
                      Path('scripts/local/obs_pair.vbs')])
    if any((Path(root) / arm).exists() for arm in P3_ALL):
        paths.extend([Path('scripts/local/p3_ab_pair.py'), Path('scripts/local/p3_ab_pair.ps1'),
                      Path('scripts/local/p3_ab_pair.vbs')])
    if any((Path(root) / arm).exists() for arm in HANDOFF_ARMS):
        paths.extend([Path('scripts/local/handoff_pair.py'),
                      Path('scripts/local/handoff_pair.ps1'),
                      Path('scripts/local/handoff_pair.vbs'),
                      Path('scripts/local/hidden_task.vbs')])
    if any((Path(root) / arm).exists() for arm in DUAL_RATE_ARMS):
        paths.extend([Path('scripts/local/dual_rate_pair.py'),
                      Path('scripts/local/dual_rate_pair.ps1'),
                      Path('scripts/local/dual_rate_pair.vbs'),
                      Path('scripts/local/hidden_task.vbs')])
        if (Path(root) / 'extension.json').is_file():
            paths.append(Path(root) / 'extension.json')
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
