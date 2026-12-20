"""E4 dual-rate F/R verification, audit, coverage and DRAFT judgment helpers.

Everything in this module is offline / protocol-level only.  No function here
runs ``env.step``, performs fitting, launches training or registers tasks.
Judgment outputs are explicitly ``DRAFT_ONLY_NOT_APPROVED``; fixture
``draft_pass`` fields or proposed thresholds are never an official criterion.
"""
import hashlib
import json
import math
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import numpy as np
import torch

DUAL_RATE_ARMS = ('F', 'R')
DUAL_RATE_PREFIX = 'dual_rate_e_pair_s2_'
DUAL_RATE_TAG_RE = r'dual_rate_e_pair_s2_\d{8}_\d{6}'
DUAL_RATE_EVAL_POINTS = ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20')
DUAL_RATE_UPDATE_POINTS = (5, 10, 15, 20)
DUAL_RATE_STAGE_ENV = 'DUAL_RATE_STAGE'
DUAL_RATE_ALLOWED_STAGES = ('', 'collect', 'fit', 'update')
SLOW_DECISION_INTERVAL = 10
FAST_V_MIN_MPS = 11.111
FAST_V_MAX_MPS = 20.833333333333332
_EVAL_FILES = ('result.json', 'trajectory.npz', 'intervals.json')
_POINT_RE = re.compile(r'^fixed_ep(\d+)$')
SLOW_REQUIRED_ARTIFACTS = (
    'bc_slow_data.npz', 'bc_weight_stats.json', 'bc_collect.done.json')
FAST_REQUIRED_ARTIFACTS = SLOW_REQUIRED_ARTIFACTS + (
    'bc_fast_labels.npz', 'bc_fast_split.json', 'bc_fast_judge.json',
    'bc_fit_rng.json')
GAP_EFF_MARGIN = 1.1  # mirrors src.environments.train_fleet_env.GAP_EFF_MARGIN
DRAFT_ONLY = 'DRAFT_ONLY_NOT_APPROVED'
DRAFT_LABEL = DRAFT_ONLY


def _read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_arrays_sha256(arrays: dict) -> str:
    h = hashlib.sha256()
    for key in sorted(arrays):
        arr = np.asarray(arrays[key])
        h.update(key.encode('utf-8'))
        h.update(str(arr.dtype).encode('ascii'))
        h.update(str(arr.shape).encode('ascii'))
        h.update(np.ascontiguousarray(arr).tobytes())
    return h.hexdigest()


def dual_rate_pair(root):
    """Return F/R only for the dedicated dual-rate tag prefix, else None."""
    name = Path(root).name
    return DUAL_RATE_ARMS if name.startswith(DUAL_RATE_PREFIX) else None


def normalize_dual_rate_stage(env=None):
    """Return a validated normalized DUAL_RATE_STAGE ('' = update/full)."""
    env_map = os.environ if env is None else env
    raw = env_map.get(DUAL_RATE_STAGE_ENV, '')
    normalized = str(raw).strip().lower()
    if normalized not in DUAL_RATE_ALLOWED_STAGES:
        raise ValueError(f'unknown {DUAL_RATE_STAGE_ENV}: {raw!r}')
    return normalized


def is_synthetic_acceptance_dir(root):
    """True when the run root is explicitly marked as synthetic acceptance."""
    root = Path(root)
    marker = root / 'synthetic_acceptance.json'
    if marker.is_file():
        return True
    prepared = root / 'prepared.json'
    if prepared.is_file():
        try:
            data = _read_json(prepared)
        except Exception:
            return True
        if isinstance(data, dict) and (
                data.get('synthetic_acceptance') is True
                or data.get('preflight_skipped') is True):
            return True
    return False


def _own_arm_resume_problem(cfg, arm_dir):
    """Return None only for a legal own-arm BC/episode resume source."""
    raw = str(getattr(cfg, 'resume', '') or '').strip()
    if not raw:
        return 'missing own-arm resume checkpoint'
    if raw == 'latest':
        return 'dual-rate update requires an explicit own-arm resume checkpoint'
    target = Path(raw)
    try:
        resolved = target.resolve()
        arm_resolved = Path(arm_dir).resolve()
    except OSError as exc:
        return f'invalid own-arm resume path: {exc}'
    if resolved.parent != arm_resolved:
        return f'resume checkpoint is not in own arm directory: {raw}'
    if not resolved.is_file():
        return f'own-arm resume checkpoint missing: {raw}'
    weights_only = bool(getattr(cfg, 'resume_weights_only', False))
    if resolved.name == 'bc_warmstart.pt':
        if not weights_only:
            return 'own-arm BC resume requires --resume-weights-only'
        return None
    if weights_only:
        return 'weights-only resume must reference own bc_warmstart.pt'
    if not re.fullmatch(r'mappo_fleet_(?:last_)?ep\d+_.*\.pt', resolved.name):
        return 'own-arm update resume must reference a fleet episode checkpoint'
    return None


def dual_rate_entry_guard(cfg, env=None):
    """Pre-side-effect TrainRunner/CLI guard from actual dual-rate config.

    Detection does not trust the overridable ``reward_pilot`` switch or only
    the pair directory prefix: any F/R arm, fast-policy key, or pair tag enters
    the shared strict contract.  Frozen design, arm/supply, directory layout,
    resume/stage contradictions, and own-arm update resume sources are checked
    before logs, environment construction, BC collection or fitting.
    Returns ``(stage, is_dual, synthetic)`` for legal dual paths.
    """
    stage = normalize_dual_rate_stage(env)
    root = Path(cfg.checkpoint_dir).parent
    arm = Path(cfg.checkpoint_dir).name
    env_cfg = getattr(cfg, 'env_cfg', {}) or {}
    looks_dual = (
        root.name.startswith(DUAL_RATE_PREFIX)
        or arm in DUAL_RATE_ARMS
        or 'follower_chase_fast_policy' in env_cfg
        or 'follower_chase_fast_supply' in env_cfg
        or bool(env_cfg.get('follower_chase_fast_policy')))
    if not looks_dual:
        return stage, False, False

    synthetic = is_synthetic_acceptance_dir(root)
    if not re.fullmatch(DUAL_RATE_TAG_RE, root.name):
        raise ValueError(
            'dual-rate configuration requires dual_rate_e_pair_s2_<timestamp> '
            'pair root and frozen arm directories')
    if arm not in DUAL_RATE_ARMS:
        raise ValueError(
            f'dual-rate pair root requires F/R arm directory, got {arm!r}')
    expected_supply = 'learned' if arm == 'F' else 'rule'
    if getattr(cfg, 'reward_pilot', False) is not True:
        raise ValueError(
            'dual-rate configuration requires reward_pilot=true '
            '(cannot be overridden to bypass entry checks)')
    if getattr(cfg, 'reward_pilot_parallel', False) is not True:
        raise ValueError(
            'dual-rate configuration requires reward_pilot_parallel=true')
    if env_cfg.get('follower_chase_fast_policy') is not True:
        raise ValueError(
            'dual-rate configuration requires follower_chase_fast_policy=true')
    if env_cfg.get('follower_chase_fast_supply') != expected_supply:
        raise ValueError(
            f'dual-rate arm/supply mismatch for {arm}: expected '
            f'{expected_supply!r}, got {env_cfg.get("follower_chase_fast_supply")!r}')
    if env_cfg.get('follower_traction_handoff') is not True:
        raise ValueError(
            'dual-rate configuration requires follower_traction_handoff=true')
    if bool(env_cfg.get('formation_relative_speed_obs', False)) is not False:
        raise ValueError('dual-rate configuration requires 12D observation')
    if env_cfg.get('ab_request_mode') != 'continuous':
        raise ValueError(
            'dual-rate configuration requires ab_request_mode=continuous')
    if (getattr(cfg, 'algo_params', {}) or {}).get('ab_prior') is not None:
        raise ValueError('dual-rate configuration has no discrete AB prior')
    if str(getattr(cfg, 'name', '')) != f'{root.name}_{arm}':
        raise ValueError('dual-rate arm name does not match pair tag/arm')
    if Path(cfg.results_dir) != root / arm / 'results':
        raise ValueError('dual-rate results directory escapes frozen arm layout')
    if Path(cfg.figures_dir) != root / arm / 'figures':
        raise ValueError('dual-rate figures directory escapes frozen arm layout')

    resume = str(getattr(cfg, 'resume', '') or '').strip()
    if resume and stage in ('collect', 'fit'):
        raise ValueError(
            f'contradictory dual-rate combination: --resume with '
            f'{DUAL_RATE_STAGE_ENV}={stage!r}')
    if stage in ('collect', 'fit') and not bool(getattr(cfg, 'warm_start', False)):
        raise ValueError(
            f'contradictory dual-rate stage {stage!r} without warm start')
    if synthetic:
        if resume and stage in ('', 'update'):
            return stage, True, True
        raise RuntimeError(
            'synthetic acceptance directory cannot enter real training '
            f'(stage={stage or "update"!r})')

    # Frozen experiment identity/design (allows only resume-related CLI fields).
    from src.trainer.reward_pilot import validate_config
    if stage in ('collect', 'fit'):
        validate_config(cfg)
        return stage, True, False

    if not resume:
        raise ValueError(
            'dual-rate update stage requires a legal own-arm --resume source')
    validate_config(cfg)
    problem = _own_arm_resume_problem(cfg, root / arm)
    if problem:
        raise ValueError(f'dual-rate update resume rejected: {problem}')
    return stage, True, False


def _atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                              allow_nan=False), encoding='utf-8')
    os.replace(tmp, path)


def _atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def _anchor_and_elapsed(root, clock=None):
    root = Path(root)
    anchor_path = root / 'launch_anchor.json'
    if not anchor_path.is_file():
        raise RuntimeError('missing launch_anchor.json')
    anchor = _read_json(anchor_path)
    now = float(time.time() if clock is None else clock())
    elapsed = now - float(anchor['created_epoch'])
    cap = float(anchor.get('wall_cap_s', 12 * 3600.0))
    return anchor, elapsed, cap, now


def check_cumulative_timeout(root, clock=None):
    """Compute elapsed strictly from immutable launch_anchor; write STOP on cap."""
    root = Path(root)
    anchor, elapsed, cap, now = _anchor_and_elapsed(root, clock)
    exceeded = bool(elapsed >= cap)
    payload = {
        'tag': root.name,
        'anchor_created_epoch': float(anchor['created_epoch']),
        'now_epoch': now,
        'elapsed_s': elapsed,
        'cap_s': cap,
        'exceeded': exceeded,
        'source': 'computed from immutable launch_anchor.json (never reset)',
    }
    _atomic_write_json(root / 'elapsed_cumulative.json', payload)
    if exceeded:
        _atomic_write_text(root / 'STOP', 'cumulative wall time cap exceeded\n')
        raise RuntimeError('cumulative wall time cap exceeded')
    return payload


def guard_dispatch(root, clock=None):
    """Pre-dispatch STOP/timeout guard shared by all worker/eval dispatches."""
    root = Path(root)
    if (root / 'STOP').is_file():
        raise RuntimeError('STOP present; refusing further dispatch')
    if (root / 'launch_anchor.json').is_file():
        return check_cumulative_timeout(root, clock)
    return None


def _terminate_process_group(proc, grace_s=10.0):
    if proc.poll() is not None:
        return int(proc.returncode)
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        return int(proc.wait(timeout=grace_s))
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            return int(proc.wait(timeout=grace_s))
        except subprocess.TimeoutExpired:
            return -999


def supervise_process(cmd, *, root, stdout=None, stderr=None, env=None,
                      cwd=None, clock=None, label='subprocess',
                      poll_interval=0.2, write_exit_code=None):
    """Run child under STOP + cumulative-timeout supervision; reclaim rc.

    STOP/timeout terminates the whole process group and reaps the child before
    raising, so no orphan worker keeps running.  Normal nonzero exit raises
    CalledProcessError.  Returns 0 on success.
    """
    root = Path(root)
    if (root / 'STOP').is_file():
        raise RuntimeError(f'{label}: STOP present; refusing dispatch')
    proc = subprocess.Popen(
        cmd, env=env, stdout=stdout, stderr=stderr, cwd=cwd,
        start_new_session=True)
    rc = None
    try:
        while True:
            rc = proc.poll()
            if rc is not None:
                break
            if (root / 'STOP').is_file():
                rc = _terminate_process_group(proc)
                raise RuntimeError(
                    f'{label}: STOP received during child; terminated process '
                    f'group rc={rc}')
            if (root / 'launch_anchor.json').is_file():
                try:
                    _, elapsed, cap, _ = _anchor_and_elapsed(root, clock)
                except Exception:
                    elapsed, cap = 0.0, float('inf')
                if elapsed >= cap:
                    try:
                        check_cumulative_timeout(root, clock)
                    except RuntimeError:
                        pass
                    rc = _terminate_process_group(proc)
                    raise RuntimeError(
                        f'{label}: cumulative wall time cap exceeded during '
                        f'child; terminated process group rc={rc}')
            time.sleep(float(poll_interval))
        if rc != 0:
            if write_exit_code:
                _atomic_write_text(write_exit_code, f'{int(rc)}\n')
            raise subprocess.CalledProcessError(rc, cmd)
        if write_exit_code:
            _atomic_write_text(write_exit_code, '0\n')
        return int(rc)
    except BaseException:
        if proc.poll() is None:
            rc = _terminate_process_group(proc)
        elif rc is None:
            rc = proc.poll()
        if write_exit_code and rc is not None:
            try:
                _atomic_write_text(write_exit_code, f'{int(rc)}\n')
            except Exception:
                pass
        raise


def _fast_state_dicts_finite(state, label):
    if not isinstance(state, dict) or not state:
        raise RuntimeError(f'dual-rate BC checkpoint missing {label}')
    for key, val in state.items():
        if not torch.is_tensor(val):
            raise RuntimeError(f'dual-rate BC checkpoint {label}.{key} is not a tensor')
        if (val.is_floating_point() or val.is_complex()) and not bool(
                torch.isfinite(val.detach().cpu()).all()):
            raise RuntimeError(f'dual-rate BC checkpoint {label}.{key} non-finite')


def _validate_checkpoint_payload(arm, payload):
    if not isinstance(payload, dict):
        raise RuntimeError(f'dual-rate BC checkpoint payload invalid: {arm}')
    sig = payload.get('dual_rate_signature')
    if not isinstance(sig, dict):
        raise RuntimeError(f'dual-rate BC checkpoint missing signature: {arm}')
    expected_supply = 'learned' if arm == 'F' else 'rule'
    if sig.get('kind') != 'dual_rate_fleet':
        raise RuntimeError(f'dual-rate BC signature kind mismatch: {arm}')
    if sig.get('supply') != expected_supply:
        raise RuntimeError(
            f'dual-rate BC arm/supply mismatch: {arm} has {sig.get("supply")!r}, '
            f'expected {expected_supply!r}')
    fast_payload = payload.get('fast_chase')
    if arm == 'R':
        if fast_payload is not None:
            raise RuntimeError(
                'dual-rate R (rule supply) checkpoint must not carry fast weights')
    else:
        if not isinstance(fast_payload, dict):
            raise RuntimeError(
                'dual-rate F checkpoint missing fast_chase payload (no silent fallback)')
        fsig = fast_payload.get('model_signature')
        if not isinstance(fsig, dict) or fsig.get('kind') != 'fast_chase':
            raise RuntimeError('dual-rate F fast payload signature missing/mismatch')
        if fsig.get('obs_dim') != 8 or fsig.get('num_followers') != 2:
            raise RuntimeError('dual-rate F fast payload dimensions mismatch')
        if not (np.isfinite(float(fsig.get('v_min', float('nan'))))
                and np.isfinite(float(fsig.get('v_max', float('nan'))))):
            raise RuntimeError('dual-rate F fast payload speed band non-finite')
        _fast_state_dicts_finite(fast_payload.get('fast_policy_state_dict'),
                                 'fast_policy_state_dict')
        _fast_state_dicts_finite(fast_payload.get('fast_value_state_dict'),
                                 'fast_value_state_dict')
    _fast_state_dicts_finite(payload.get('policy_state_dict'), 'policy_state_dict')
    _fast_state_dicts_finite(payload.get('value_state_dict'), 'value_state_dict')


def _validate_fast_labels_artifact(out, split_meta, expected_followers=2):
    """Validate per-step/per-column labels, split boundaries and duplicates."""
    labels_path = out / 'bc_fast_labels.npz'
    required = ('step_id', 'ti', 'obs', 'b', 'x', 'v_req_mps',
                'gap_err_m', 'raw_v_req_mps', 'clipped_high',
                'clipped_low', 'target_valid')
    with np.load(labels_path, allow_pickle=False) as z:
        missing = [k for k in required if k not in z.files]
        if missing:
            raise RuntimeError(f'fast labels artifact missing columns: {missing}')
        labels = {k: np.asarray(z[k]) for k in required}
    n = int(labels['b'].shape[0])
    for key in required:
        if labels[key].shape[0] != n:
            raise RuntimeError(f'fast labels row-length mismatch: {key}')
    if n <= 0 or n % expected_followers != 0:
        raise RuntimeError(
            f'fast labels row count {n} invalid for {expected_followers} followers')
    steps = n // expected_followers
    expected_ti = np.tile(np.arange(1, expected_followers + 1, dtype=np.int64), steps)
    if not np.array_equal(labels['ti'].astype(np.int64), expected_ti):
        raise RuntimeError(
            'fast labels missing follower column or wrong per-step follower order')
    obs = labels['obs'].astype(np.float32)
    if obs.ndim != 2 or obs.shape[1] != 8 or not np.isfinite(obs).all():
        raise RuntimeError('fast labels obs shape or finiteness invalid')
    b = labels['b'].astype(np.int64).reshape(-1)
    if np.any((b != 0) & (b != 1)):
        raise RuntimeError('fast labels b must be 0 or 1')
    x = labels['x'].astype(np.float64).reshape(-1)
    v_req = labels['v_req_mps'].astype(np.float64).reshape(-1)
    for name, arr in (('x', x), ('v_req_mps', v_req),
                      ('gap_err_m', labels['gap_err_m']),
                      ('raw_v_req_mps', labels['raw_v_req_mps'])):
        if not np.isfinite(np.asarray(arr, dtype=np.float64)).all():
            raise RuntimeError(f'fast labels {name} contains non-finite values')
    if np.any((x < -1e-12) | (x > 1.0 + 1e-12)):
        raise RuntimeError('fast labels x outside [0,1]')
    step_id = labels['step_id'].astype(np.int64).reshape(-1)
    per_step_ids = step_id[::expected_followers]
    if not np.all(step_id.reshape(steps, expected_followers)
                  == per_step_ids[:, None]):
        raise RuntimeError('fast labels step_id not constant inside raw step group')
    if len(set(per_step_ids.tolist())) != steps:
        raise RuntimeError('duplicate raw_step_ids in fast labels')
    if sorted(per_step_ids.tolist()) != list(range(steps)):
        raise RuntimeError('fast labels raw_step_ids are not contiguous from 0')

    # Split metadata and cross-segment duplicate check.
    if not isinstance(split_meta, dict):
        raise RuntimeError('fast labels split metadata missing')
    total_rows = int(split_meta.get('total_rows', 0) or 0)
    total_steps = int(split_meta.get('total_steps', 0) or 0)
    if total_rows != n or total_steps != steps:
        raise RuntimeError('fast labels split total_rows/total_steps mismatch')
    train_slice = split_meta.get('train_row_slice')
    holdout_slice = split_meta.get('holdout_row_slice')
    if (not isinstance(train_slice, list) or not isinstance(holdout_slice, list)
            or len(train_slice) != 2 or len(holdout_slice) != 2):
        raise RuntimeError('fast labels split row slices missing')
    t0, t1 = int(train_slice[0]), int(train_slice[1])
    h0, h1 = int(holdout_slice[0]), int(holdout_slice[1])
    if t0 != 0 or t1 != h0 or h1 != n or t1 <= t0 or h1 <= h0:
        raise RuntimeError('fast labels split row slices invalid/overlapping')
    train_steps = t1 // expected_followers
    holdout_steps = (h1 - h0) // expected_followers
    if train_steps <= 0 or holdout_steps <= 0:
        raise RuntimeError('fast labels split missing train or holdout segment')

    def _step_sig(idx):
        sl = slice(idx * expected_followers, (idx + 1) * expected_followers)
        return (obs[sl].tobytes(), b[sl].tobytes(), x[sl].tobytes())

    train_ids = per_step_ids[:train_steps]
    holdout_ids = per_step_ids[train_steps:]
    if set(train_ids.tolist()) & set(holdout_ids.tolist()):
        raise RuntimeError('cross-segment duplicate raw_step_ids detected')
    train_sigs = {_step_sig(s) for s in range(train_steps)}
    holdout_sigs = {_step_sig(s) for s in range(train_steps, steps)}
    if train_sigs & holdout_sigs:
        raise RuntimeError('cross-segment duplicate step signatures detected')

    train_counts = split_meta.get('train_counts') or {}
    holdout_counts = split_meta.get('holdout_counts') or {}
    active = b > 0
    top_mask = active & (x >= 1.0 - 1e-9)

    def _counts(arr_b, arr_x, steps_count):
        a = arr_b > 0
        return {
            'steps': int(steps_count),
            'rows': int(arr_b.size),
            'active': int(a.sum()),
            'off': int((~a).sum()),
            'top_endpoint': int(((arr_x >= 1.0 - 1e-9) & a).sum()),
        }

    tr_rows = t1
    expected_train = _counts(b[:tr_rows], x[:tr_rows], train_steps)
    expected_holdout = _counts(b[h0:], x[h0:], holdout_steps)
    for label, got, want in (('train_counts', train_counts, expected_train),
                             ('holdout_counts', holdout_counts, expected_holdout)):
        for key in ('steps', 'rows', 'active', 'off', 'top_endpoint'):
            if int(got.get(key, -1)) != want[key]:
                raise RuntimeError(f'fast labels split {label}.{key} mismatch')
    total_top = int(top_mask.sum())
    if int(train_counts.get('top_endpoint', 0)) + int(
            holdout_counts.get('top_endpoint', 0)) != total_top:
        raise RuntimeError('fast labels endpoint labels altered in split')
    endpoint_cov = split_meta.get('endpoint_coverage') or {}
    expected_generalization = (
        'untested' if expected_holdout['top_endpoint'] == 0 else 'tested')
    if endpoint_cov.get('endpoint_generalization') != expected_generalization:
        raise RuntimeError('fast labels endpoint_generalization marker mismatch')
    if int(endpoint_cov.get('holdout_top_endpoint', -1)) != expected_holdout[
            'top_endpoint']:
        raise RuntimeError('fast labels endpoint coverage mismatch')
    return {
        'rows': n, 'steps': steps,
        'train_counts': expected_train,
        'holdout_counts': expected_holdout,
        'endpoint_generalization': expected_generalization,
        'holdout_endpoint_samples': expected_holdout['top_endpoint'],
        'labels_sha256': canonical_arrays_sha256({
            k: labels[k] for k in required}),
    }


def _check_single_arm(root, arm):
    root = Path(root)
    arm_dir = root / arm
    ckpt = arm_dir / 'bc_warmstart.pt'
    judge_path = arm_dir / 'bc_warmstart_judge.json'
    if not ckpt.is_file() or not judge_path.is_file():
        raise RuntimeError(f'dual-rate BC missing for {arm}: {ckpt}')
    judge = _read_json(judge_path)
    if judge.get('pass') is not True:
        raise RuntimeError(f'dual-rate BC judge failed for {arm}')
    expected_supply = 'learned' if arm == 'F' else 'rule'
    if (judge.get('kind') != 'bc_warmstart' or judge.get('num_agents') != 3
            or judge.get('obs_dim') != 12 or judge.get('act_dim') != 2):
        raise RuntimeError(f'dual-rate BC identity mismatch: {arm}')
    if judge.get('follower_traction_handoff') is not True:
        raise RuntimeError(f'dual-rate BC handoff flag mismatch: {arm}')
    if judge.get('follower_chase_fast_policy') is not True:
        raise RuntimeError(f'dual-rate BC fast policy flag mismatch: {arm}')
    if judge.get('follower_chase_fast_supply') != expected_supply:
        raise RuntimeError(
            f'dual-rate BC arm/supply judge mismatch: {arm} expected {expected_supply}')
    payload = torch.load(ckpt, map_location='cpu', weights_only=False)
    _validate_checkpoint_payload(arm, payload)
    required_artifacts = (FAST_REQUIRED_ARTIFACTS if arm == 'F'
                          else SLOW_REQUIRED_ARTIFACTS)
    artifacts = judge.get('bc_artifacts')
    if not isinstance(artifacts, dict):
        raise RuntimeError(f'dual-rate BC artifacts manifest missing: {arm}')
    for name in required_artifacts:
        path = arm_dir / name
        if not path.is_file():
            raise RuntimeError(f'dual-rate BC artifact missing for {arm}: {name}')
        if name not in artifacts:
            raise RuntimeError(f'dual-rate BC artifact not registered for {arm}: {name}')
        if _sha256_file(path) != artifacts[name]:
            raise RuntimeError(
                f'dual-rate BC artifact hash mismatch for {arm}: {name}')
    if arm == 'R' and (arm_dir / 'bc_fast_labels.npz').exists():
        raise RuntimeError('dual-rate R unexpectedly carries fast labels artifact')
    if (judge.get('bc_slow_obs_dim') != 12 or judge.get('bc_slow_act_dim') != 2):
        raise RuntimeError(f'dual-rate BC slow dimensions mismatch: {arm}')
    with np.load(arm_dir / 'bc_slow_data.npz', allow_pickle=False) as z:
        if not {'obs', 'acts', 'weights'}.issubset(set(z.files)):
            raise RuntimeError(f'dual-rate BC slow data keys missing: {arm}')
        slow_arrays = {k: np.asarray(z[k]) for k in ('obs', 'acts', 'weights')}
    if slow_arrays['obs'].ndim != 2 or slow_arrays['obs'].shape[1] != 12:
        raise RuntimeError(f'dual-rate BC slow obs shape mismatch: {arm}')
    if slow_arrays['acts'].ndim != 2 or slow_arrays['acts'].shape[1] != 2:
        raise RuntimeError(f'dual-rate BC slow acts shape mismatch: {arm}')
    if slow_arrays['obs'].shape[0] != slow_arrays['acts'].shape[0] or \
            slow_arrays['weights'].shape != (slow_arrays['obs'].shape[0],):
        raise RuntimeError(f'dual-rate BC slow data length mismatch: {arm}')
    for key in ('obs', 'acts', 'weights'):
        if not np.isfinite(slow_arrays[key]).all():
            raise RuntimeError(f'dual-rate BC slow data non-finite: {arm} {key}')
    slow_hash = canonical_arrays_sha256(slow_arrays)
    if judge.get('bc_slow_data_sha256') != slow_hash:
        raise RuntimeError(f'dual-rate BC slow data hash mismatch: {arm}')
    weights_meta = _read_json(arm_dir / 'bc_weight_stats.json')
    weights_hash = canonical_arrays_sha256({'weights': slow_arrays['weights']})
    if weights_meta.get('weights_sha256') != weights_hash:
        raise RuntimeError(f'dual-rate BC weight summary hash mismatch: {arm}')
    if int(judge.get('n_samples', -1)) != int(slow_arrays['obs'].shape[0]):
        raise RuntimeError(f'dual-rate BC n_samples mismatch: {arm}')
    bc_rng = judge.get('bc_fit_rng') or {}
    if bc_rng.get('pre_fit_rng_state') is None or bc_rng.get(
            'pre_fit_rng_state') != bc_rng.get('post_fit_rng_state'):
        raise RuntimeError(f'dual-rate BC global RNG was advanced during BC fit: {arm}')
    info = {
        'arm': arm,
        'checkpoint_sha256': _sha256_file(ckpt),
        'judge': judge,
        'slow_data_sha256': slow_hash,
        'slow_n_samples': int(slow_arrays['obs'].shape[0]),
        'weights_sha256': weights_hash,
        'rng_isolated': True,
        'endpoint_generalization': None,
        'fast_labels_sha256': None,
    }
    if arm == 'F':
        gate = judge.get('fast_chase_bc_gate')
        if not isinstance(gate, dict) or gate.get('draft_only') is not True:
            raise RuntimeError('dual-rate F fast BC draft gate missing/mislabeled')
        if gate.get('approved') is not False:
            raise RuntimeError('dual-rate F fast BC gate must not claim approval')
        if gate.get('pass') is not True:
            raise RuntimeError('dual-rate F fast BC draft holdout gate failed')
        fast_rng = judge.get('fast_chase_bc_rng') or {}
        if fast_rng.get('rng_isolated') is not True or \
                fast_rng.get('pre_fit_rng_state') != fast_rng.get(
                    'post_fit_rng_state') or not fast_rng.get(
                        'pre_fit_rng_state'):
            raise RuntimeError('dual-rate F fast BC RNG isolation receipt missing/failed')
        split_meta = judge.get('fast_chase_bc_split')
        label_info = _validate_fast_labels_artifact(arm_dir, split_meta)
        if split_meta.get('fast_labels_sha256') != label_info['labels_sha256']:
            raise RuntimeError('dual-rate F fast labels hash mismatch vs split metadata')
        if judge.get('fast_chase_bc_endpoint_generalization') != label_info[
                'endpoint_generalization']:
            raise RuntimeError('dual-rate F endpoint generalization marker mismatch')
        fast_meta = _read_json(arm_dir / 'bc_fast_judge.json')
        if fast_meta.get('draft_only') is not True or fast_meta.get(
                'approved') is not False:
            raise RuntimeError('dual-rate F fast judge artifact must be draft-only')
        if (fast_meta.get('proposed_gate') or {}).get('pass') is not True:
            raise RuntimeError('dual-rate F fast judge artifact gate mismatch')
        rng_doc = _read_json(arm_dir / 'bc_fit_rng.json')
        fit_rng = rng_doc.get('fast_chase_bc_fit_rng') or {}
        if fit_rng.get('rng_isolated') is not True or \
                fit_rng.get('pre_fit_rng_state') != fit_rng.get('post_fit_rng_state'):
            raise RuntimeError('dual-rate F bc_fit_rng artifact mismatch')
        info.update({
            'endpoint_generalization': label_info['endpoint_generalization'],
            'holdout_endpoint_samples': label_info['holdout_endpoint_samples'],
            'fast_labels_sha256': label_info['labels_sha256'],
            'fast_counts': {
                'train': label_info['train_counts'],
                'holdout': label_info['holdout_counts'],
            },
        })
    else:
        if judge.get('fast_chase_bc_gate') is not None or \
                judge.get('fast_chase_bc_judge') is not None:
            raise RuntimeError('dual-rate R must not carry fast BC judge fields')
    info['policy'] = payload['policy_state_dict']
    info['value'] = payload['value_state_dict']
    return info


def verify_dual_rate_bc_arm(root, arm):
    """Single-arm structural/artifact check (no peer wait)."""
    root = Path(root)
    if dual_rate_pair(root) != DUAL_RATE_ARMS:
        raise ValueError('not a dual-rate F/R pair root')
    if arm not in DUAL_RATE_ARMS:
        raise ValueError(f'unknown dual-rate arm: {arm}')
    info = _check_single_arm(root, arm)
    return {arm: {
        'checkpoint_sha256': info['checkpoint_sha256'],
        'slow_data_sha256': info['slow_data_sha256'],
        'slow_n_samples': info['slow_n_samples'],
    }}


def verify_dual_rate_bc_group(root):
    """Dual-side BC consistency check required before any BC evaluation."""
    root = Path(root)
    if dual_rate_pair(root) != DUAL_RATE_ARMS:
        raise ValueError('not a dual-rate F/R pair root')
    infos = {}
    for arm in DUAL_RATE_ARMS:
        infos[arm] = _check_single_arm(root, arm)
    f_info, r_info = infos['F'], infos['R']
    if (f_info['slow_data_sha256'] != r_info['slow_data_sha256']
            or f_info['slow_n_samples'] != r_info['slow_n_samples']):
        raise RuntimeError(
            'dual-rate slow BC data mismatch between F and R '
            f"(F={f_info['slow_data_sha256'][:12]} n={f_info['slow_n_samples']}, "
            f"R={r_info['slow_data_sha256'][:12]} n={r_info['slow_n_samples']})")
    for key in ('policy', 'value'):
        f_state, r_state = f_info[key], r_info[key]
        if f_state.keys() != r_state.keys():
            raise RuntimeError(f'dual-rate slow {key} weight mismatch: key sets differ')
        for name, fv in f_state.items():
            rv = r_state[name]
            if (fv.dtype != rv.dtype or tuple(fv.shape) != tuple(rv.shape)
                    or not torch.equal(fv, rv)):
                raise RuntimeError(
                    f'dual-rate slow {key} weight mismatch at {name}')
    return {
        'arms': list(DUAL_RATE_ARMS),
        'digests': {
            arm: {
                'checkpoint_sha256': infos[arm]['checkpoint_sha256'],
                'slow_data_sha256': infos[arm]['slow_data_sha256'],
                'weights_sha256': infos[arm]['weights_sha256'],
            } for arm in DUAL_RATE_ARMS
        },
        'slow_data_sha256': f_info['slow_data_sha256'],
        'slow_n_samples': f_info['slow_n_samples'],
        'slow_weights_bitwise_equal': True,
        'slow_data_equal': True,
        'rng_isolated': {'F': True, 'R': True},
        'fast_labels_sha256': f_info['fast_labels_sha256'],
        'endpoint_generalization': f_info['endpoint_generalization'],
        'holdout_endpoint_samples': f_info.get('holdout_endpoint_samples', 0),
        'fast_counts': f_info.get('fast_counts'),
        'draft_only': True,
        'approved': False,
    }


def _safety_gate_from_report(report):
    m = (report.get('results') or {}).get('decompose_M1_rl') or {}
    try:
        route_complete = bool(
            float(report.get('endpoint_m', -1.0))
            >= float(report.get('route_end_m', 49600.0))
            and not bool(report.get('smoke', False)))
        peak = float(m.get('peak_coupler_kN', 0.0))
        band = float(m.get('band_rate', 0.0))
        rear = int(m.get('rear_end_steps', 1))
        gap_min = float(m.get('gap_min_m', 0.0))
    except (TypeError, ValueError):
        return False
    return bool(route_complete and 0.0 < peak <= 1500.0 and band >= 0.90
                and rear == 0 and gap_min > 0.0 and math.isfinite(peak)
                and math.isfinite(band) and math.isfinite(gap_min))


def eval_report_safety_ok(path):
    try:
        return _safety_gate_from_report(_read_json(path))
    except Exception:
        return False


def eval_complete_simple(arm_dir, name):
    arm_dir = Path(arm_dir)
    folder = arm_dir / 'eval' / name
    report = arm_dir / 'eval' / f'{name}.json'
    if not report.is_file() or not folder.is_dir():
        return False
    if not all((folder / f).is_file() for f in (
            'result.json', 'trajectory.npz', 'intervals.json')):
        return False
    return eval_report_safety_ok(report)


def _is_finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _json_values_equal(left, right):
    if isinstance(left, float) and isinstance(right, float):
        if math.isnan(left) and math.isnan(right):
            return True
    if isinstance(left, dict) and isinstance(right, dict):
        return (set(left) == set(right)
                and all(_json_values_equal(left[k], right[k]) for k in left))
    if isinstance(left, list) and isinstance(right, list):
        return (len(left) == len(right)
                and all(_json_values_equal(a, b)
                        for a, b in zip(left, right)))
    return left == right


def validate_approved_criteria(criteria, root=None, approval=None):
    """Validate explicit approved criteria fixture; draft/incomplete rejected.

    This schema validation only checks completeness/types/consistency.  It does
    not invent or approve any numerical threshold; values come only from the
    supplied approved criteria artifact.
    """
    problems = []
    if not isinstance(criteria, dict):
        return ['criteria.json must be a JSON object']
    if criteria.get('approved') is not True:
        problems.append('criteria.json approved is not true')
    if criteria.get('draft_only') is True:
        problems.append('criteria.json is marked draft_only')
    status = criteria.get('status')
    if not isinstance(status, str) or status.strip().upper() != 'APPROVED':
        problems.append('criteria.json status must be APPROVED')
    tag = criteria.get('tag')
    if tag is not None and root is not None and str(tag) != Path(root).name:
        problems.append('criteria.json tag does not match run tag')
    if 'arms' in criteria and (not isinstance(criteria.get('arms'), list)
                               or list(criteria.get('arms')) != list(DUAL_RATE_ARMS)):
        problems.append('criteria.json arms label mismatch')
    if isinstance(approval, dict):
        atag = approval.get('tag')
        if atag is not None and root is not None and str(atag) != Path(root).name:
            problems.append('owner_approval.json tag does not match run tag')
        if 'arms' in approval and (not isinstance(approval.get('arms'), list)
                                   or list(approval.get('arms')) != list(DUAL_RATE_ARMS)):
            problems.append('owner_approval.json arms label mismatch')
    gate = criteria.get('absolute_gate')
    if not isinstance(gate, dict):
        problems.append('criteria.json absolute_gate missing')
    else:
        if gate.get('approved') is not True:
            problems.append('criteria.json absolute_gate.approved is not true')
        if gate.get('draft_only') is True:
            problems.append('criteria.json absolute_gate is marked draft_only')
        required = ('gap_target_max_m', 'peak_not_worse_tol', 'viol_cap',
                    'pass_fraction')
        for key in required:
            if key not in gate:
                problems.append(f'criteria.json absolute_gate missing {key}')
        if all(k in gate for k in required):
            gap_max = gate.get('gap_target_max_m')
            peak_tol = gate.get('peak_not_worse_tol')
            viol_cap = gate.get('viol_cap')
            frac = gate.get('pass_fraction')
            if not _is_finite_number(gap_max) or float(gap_max) <= 0.0:
                problems.append(
                    'criteria.json absolute_gate.gap_target_max_m invalid')
            if not _is_finite_number(peak_tol) or not (
                    0.0 <= float(peak_tol) <= 1.0):
                problems.append(
                    'criteria.json absolute_gate.peak_not_worse_tol invalid')
            if not _is_finite_number(viol_cap) or float(viol_cap) < 0.0:
                problems.append('criteria.json absolute_gate.viol_cap invalid')
            if not _is_finite_number(frac) or not (
                    0.0 < float(frac) <= 1.0):
                problems.append(
                    'criteria.json absolute_gate.pass_fraction invalid')
    return problems


def approval_status(root):
    """Return approval/criteria artifacts status (never fabricates approval)."""
    root = Path(root)
    approval_path = root / 'owner_approval.json'
    criteria_path = root / 'criteria.json'
    problems = []
    approval = None
    criteria = None
    if not approval_path.is_file():
        problems.append('missing owner_approval.json')
    else:
        try:
            approval = _read_json(approval_path)
        except Exception:
            problems.append('invalid owner_approval.json')
        if not isinstance(approval, dict):
            problems.append('owner_approval.json must be a JSON object')
        else:
            if approval.get('owner_approved') is not True:
                problems.append('owner_approval.json owner_approved is not true')
            if approval.get('criteria_approved') is not True:
                problems.append('owner_approval.json criteria_approved is not true')
            if approval.get('draft_only') is True:
                problems.append('owner_approval.json is marked draft_only')
            astatus = approval.get('status')
            if astatus is not None and 'DRAFT' in str(astatus).upper():
                problems.append('owner_approval.json status is DRAFT')
            atag = approval.get('tag')
            if atag is not None and str(atag) != root.name:
                problems.append('owner_approval.json tag does not match run tag')
    if not criteria_path.is_file():
        problems.append('missing criteria.json')
    else:
        try:
            criteria = _read_json(criteria_path)
        except Exception:
            problems.append('invalid criteria.json')
        if isinstance(criteria, dict) or criteria is not None:
            problems.extend(validate_approved_criteria(
                criteria, root=root, approval=approval))
        else:
            problems.append('criteria.json must be a JSON object')
    return {
        'ok': not problems,
        'problems': problems,
        'approval': approval,
        'criteria': criteria,
    }


def assert_update_stage_allowed(root):
    """Refuse PPO/update stage unless BC pair verified/evaluated and approved."""
    root = Path(root)
    if dual_rate_pair(root) != DUAL_RATE_ARMS:
        raise ValueError('not a dual-rate F/R pair root')
    if not (root / 'launch_anchor.json').is_file():
        raise RuntimeError('missing launch_anchor.json before update stage')
    group = verify_dual_rate_bc_group(root)
    pair_marker = root / 'bc_pair_verified.json'
    if not pair_marker.is_file():
        raise RuntimeError('missing bc_pair_verified.json before update stage')
    try:
        pair_data = _read_json(pair_marker)
    except Exception as exc:
        raise RuntimeError('invalid bc_pair_verified.json') from exc
    if not isinstance(pair_data, dict) or pair_data.get('digests') != group.get('digests'):
        raise RuntimeError('bc_pair_verified.json digests mismatch/changed')
    for arm in DUAL_RATE_ARMS:
        verify_dual_rate_eval(root, arm, 'bc', require_marker=True)
    approval = approval_status(root)
    if not approval['ok']:
        raise RuntimeError(
            'missing approval/criteria artifacts: ' + '; '.join(approval['problems']))
    return {
        'group': group,
        'approval': approval,
        'draft_only': True,
        'approved_criteria': True,
    }


def audit_dual_rate_eval(out_dir, arm, expected_followers=2, raw_steps=None,
                         v_min=FAST_V_MIN_MPS, v_max=FAST_V_MAX_MPS):
    """Request -> decode -> controller/env -> actual force audit from trajectory.

    The audit validates request/decode formulas and output fields; it does not
    require executed/safety-modified actions to equal the request (safety layer
    may legally veto or modify), so protection events and modified/veto flags
    are accepted and recorded.
    """
    out_dir = Path(out_dir)
    traj = out_dir / 'trajectory.npz'
    if not traj.is_file():
        raise RuntimeError(f'request audit missing trajectory: {traj}')
    if arm not in DUAL_RATE_ARMS:
        raise ValueError(f'unknown arm: {arm}')
    needed = (
        'fast_chase_event_count', 'fast_b', 'fast_ti', 'fast_step',
        'fast_obs', 'fast_v_req_mps', 'fast_x', 'fast_log_prob', 'fast_z',
        'fast_decoded_v_bound_min', 'fast_coord_vmin_adj',
        'fast_controller_baseline_ed', 'fast_controller_baseline_ab',
        'fast_controller_final_ed', 'fast_env_final_ed', 'fast_env_final_ab',
        'fast_actual_loco_ed', 'fast_actions_modified',
        'fast_ab_safety_vetoed', 'fast_safety_events',
        'fast_actual_tractive_n', 'fast_actual_ed_n', 'fast_actual_air_n',
        'fast_actual_coupler_interface_n')
    try:
        with np.load(traj, allow_pickle=False) as z:
            files = set(z.files)
            require_details = (arm == 'R'
                               or 'fast_obs_detail_json' in files)
            needed_extra = ('fast_obs_detail_json',) if require_details else ()
            missing = [k for k in (*needed, *needed_extra) if k not in files]
            if missing:
                raise RuntimeError(
                    f'request-to-output audit missing fields: {missing}')
            data = {k: np.asarray(z[k]) for k in needed}
            detail_raw = (np.asarray(z['fast_obs_detail_json'])
                          if 'fast_obs_detail_json' in files else None)
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f'request audit cannot load trajectory: {exc}') from exc
    counts = np.asarray(data['fast_chase_event_count'])
    if counts.ndim != 1:
        raise RuntimeError(
            f'request audit fast_chase_event_count shape mismatch: {counts.shape}')
    n = int(counts.shape[0])
    if n <= 0:
        raise RuntimeError('request audit contains zero raw steps')
    if raw_steps is not None and n != int(raw_steps):
        raise RuntimeError(f'request audit raw steps {n} != expected {raw_steps}')
    if not np.array_equal(counts.astype(np.int64),
                          np.full((n,), expected_followers, dtype=np.int64)):
        raise RuntimeError(
            'request audit fast event count != followers * raw steps '
            '(missing/extra columns)')

    def _mat(key):
        arr = np.asarray(data[key])
        if arr.ndim < 2 or tuple(arr.shape[:2]) != (n, expected_followers):
            raise RuntimeError(
                f'request audit {key} shape mismatch: {arr.shape}')
        return arr

    obs = _mat('fast_obs')
    if obs.ndim != 3 or obs.shape[2] != 8 or not np.isfinite(obs).all():
        raise RuntimeError(f'request audit fast_obs shape/non-finite: {obs.shape}')
    expected_ti = np.tile(
        np.arange(1, expected_followers + 1, dtype=np.int64), (n, 1))
    ti = _mat('fast_ti')
    if not np.issubdtype(ti.dtype, np.number) or not np.array_equal(
            ti.astype(np.int64), expected_ti):
        raise RuntimeError('request audit follower column order mismatch')
    step = _mat('fast_step')
    if not np.issubdtype(step.dtype, np.number) or not np.all(
            np.isfinite(step.astype(np.float64))):
        raise RuntimeError('request audit fast_step invalid values')
    step_i = step.astype(np.int64)
    if not np.array_equal(step_i, step):
        raise RuntimeError('request audit fast_step must be integer')
    if not np.all(step_i == step_i[:, :1]):
        raise RuntimeError(
            'request audit fast_step must be equal across follower columns')
    if not np.array_equal(step_i[:, 0], np.arange(n, dtype=np.int64)):
        raise RuntimeError(
            'request audit repeated/non-contiguous raw step id in fast_step')
    b_raw = _mat('fast_b')
    if not np.issubdtype(b_raw.dtype, np.number):
        raise RuntimeError('request audit fast_b must be numeric')
    b_float = b_raw.astype(np.float64)
    if not np.isfinite(b_float).all() or not np.all(b_float == np.round(b_float)):
        raise RuntimeError('request audit fast_b must be 0/1 integers')
    b = b_float.astype(np.int64)
    if np.any((b != 0) & (b != 1)):
        raise RuntimeError('request audit b outside {0,1}')
    v_req = _mat('fast_v_req_mps').astype(np.float64)
    if not np.isfinite(v_req).all():
        raise RuntimeError('request audit v_req non-finite')
    vmin, vmax = float(v_min), float(v_max)
    if not (math.isfinite(vmin) and math.isfinite(vmax) and vmax > vmin):
        raise RuntimeError('request audit invalid speed band')
    if np.any(v_req < vmin - 1e-5) or np.any(v_req > vmax + 1e-5):
        raise RuntimeError('request audit v_req outside [v_min, v_max]')
    obs_detail_rows = 0
    rule_rows = 0
    if detail_raw is not None:
        if detail_raw.ndim != 2 or tuple(detail_raw.shape) != (
                n, expected_followers):
            raise RuntimeError(
                'request audit fast_obs_detail_json shape mismatch: '
                f'{detail_raw.shape}')
        from src.trainer.specs.fast_chase_spec import expert_label_from_detail
        required_numeric = (
            'lead_tail_minus_self_head_m', 'lead_tail_position_m',
            'lead_head_speed_mps', 'self_head_position_m',
            'self_head_speed_mps', 'target_effective_gap_m',
            'gap_err_control_m')
        required_bool = (
            'target_valid_bool', 'cyclic_before_bool',
            'follower_role_is_tail')
        for idx in np.ndindex(n, expected_followers):
            raw_det = detail_raw[idx]
            if isinstance(raw_det, (bytes, np.bytes_)):
                raw_det = raw_det.decode('utf-8')
            if not isinstance(raw_det, (str, np.str_)) or not str(raw_det).strip():
                raise RuntimeError(
                    f'request audit obs_detail missing at {idx}')
            try:
                detail = json.loads(str(raw_det))
            except Exception as exc:
                raise RuntimeError(
                    f'request audit obs_detail invalid JSON at {idx}') from exc
            if not isinstance(detail, dict):
                raise RuntimeError(
                    f'request audit obs_detail must be an object at {idx}')
            for key in required_numeric:
                val = detail.get(key)
                if (isinstance(val, (bool, np.bool_))
                        or not isinstance(val, (int, float, np.number))
                        or not math.isfinite(float(val))):
                    raise RuntimeError(
                        f'request audit obs_detail {key} missing/non-finite '
                        f'at {idx}')
            for key in required_bool:
                if not isinstance(detail.get(key), (bool, np.bool_)):
                    raise RuntimeError(
                        f'request audit obs_detail {key} must be bool at {idx}')
            gap_delta = float(detail['lead_tail_minus_self_head_m'])
            self_pos = float(detail['self_head_position_m'])
            lead_tail_pos = float(detail['lead_tail_position_m'])
            target = float(detail['target_effective_gap_m'])
            if abs((lead_tail_pos - self_pos) - gap_delta) > 1e-6:
                raise RuntimeError(
                    f'request audit obs_detail position/gap mismatch at {idx}')
            if abs(float(detail['gap_err_control_m'])
                   - (gap_delta - target)) > 1e-6:
                raise RuntimeError(
                    f'request audit obs_detail gap_err_control mismatch at {idx}')
            expected_obs = np.asarray([
                gap_delta, self_pos,
                float(detail['lead_head_speed_mps']),
                float(detail['self_head_speed_mps']),
                target,
                float(bool(detail['target_valid_bool'])),
                float(bool(detail['cyclic_before_bool'])),
                float(bool(detail['follower_role_is_tail'])),
            ], dtype=np.float32)
            obs_idx = obs[idx].astype(np.float32)
            if float(np.max(np.abs(obs_idx - expected_obs))) > 1e-2:
                raise RuntimeError(
                    f'request audit obs differs from obs_detail at {idx}')
            if arm == 'R':
                try:
                    expected_rule = expert_label_from_detail(
                        detail, vmin, vmax)
                except Exception as exc:
                    raise RuntimeError(
                        f'request audit R rule label recompute failed at '
                        f'{idx}: {exc}') from exc
                if int(b[idx]) != int(expected_rule['b']):
                    raise RuntimeError(
                        f'request audit R rule switch mismatch at {idx}: '
                        f'recorded={int(b[idx])} expected={expected_rule["b"]}')
                if not np.isclose(
                        float(v_req[idx]), float(expected_rule['v_req_mps']),
                        rtol=0.0, atol=1e-9):
                    raise RuntimeError(
                        f'request audit R rule v_req mismatch at {idx}: '
                        f'recorded={float(v_req[idx])} '
                        f'expected={expected_rule["v_req_mps"]}')
                rule_rows += 1
            obs_detail_rows += 1
    coord = _mat('fast_coord_vmin_adj').astype(np.float64)
    decoded = _mat('fast_decoded_v_bound_min').astype(np.float64)
    for key, arr in (('fast_coord_vmin_adj', coord),
                     ('fast_decoded_v_bound_min', decoded)):
        if not np.isfinite(arr).all():
            raise RuntimeError(f'request audit {key} non-finite')
    v_clip = np.clip(v_req, vmin, vmax)
    expected_decoded = np.where(b == 0, coord, np.maximum(coord, v_clip - vmin))
    if not np.allclose(decoded, expected_decoded, rtol=0.0, atol=1e-5):
        raise RuntimeError(
            'request audit decoded_v_bound_min does not match b/v_req/coord formula')
    # Learned vs rule supply values.
    lp = _mat('fast_log_prob')
    z = _mat('fast_z')
    x_arr = _mat('fast_x')
    lp_finite = np.isfinite(lp)
    z_finite = np.isfinite(z)
    x_finite = np.isfinite(x_arr)
    if arm == 'F':
        if not (lp_finite.all() and z_finite.all() and x_finite.all()):
            raise RuntimeError(
                'rule fallback or missing learned fast output in F request audit')
        x64 = x_arr.astype(np.float64)
        if np.any(x64 < -1e-7) or np.any(x64 > 1.0 + 1e-7):
            raise RuntimeError('request audit F fast_x outside [0,1]')
        expected_vreq = vmin + (vmax - vmin) * x64
        if not np.allclose(v_req, expected_vreq, rtol=0.0, atol=1e-4):
            raise RuntimeError(
                'request audit F v_req does not match normalized x speed mapping')
        rule_fallback_count = int((~lp_finite).sum())
    else:
        if lp_finite.any() or z_finite.any() or x_finite.any():
            raise RuntimeError('R rule arm unexpectedly contains learned fast outputs')
        rule_fallback_count = 0
    # Safety flags and safety event records; legal safety veto/modification ok.
    modified = _mat('fast_actions_modified')
    vetoed = _mat('fast_ab_safety_vetoed')
    if not (np.issubdtype(modified.dtype, np.bool_)
            or np.all((modified.astype(np.float64) == 0)
                      | (modified.astype(np.float64) == 1))):
        raise RuntimeError('request audit fast_actions_modified invalid')
    if not (np.issubdtype(vetoed.dtype, np.bool_)
            or np.all((vetoed.astype(np.float64) == 0)
                      | (vetoed.astype(np.float64) == 1))):
        raise RuntimeError('request audit fast_ab_safety_vetoed invalid')
    safety = _mat('fast_safety_events')
    safety_rows = 0
    for idx in np.ndindex(safety.shape[0], safety.shape[1]):
        raw_ev = safety[idx]
        if isinstance(raw_ev, (bytes, np.bytes_)):
            raw_ev = raw_ev.decode('utf-8')
        if not isinstance(raw_ev, (str, np.str_)):
            raise RuntimeError(
                'request audit fast_safety_events entries must be JSON strings')
        try:
            parsed = json.loads(str(raw_ev))
        except Exception as exc:
            raise RuntimeError(
                'request audit fast_safety_events invalid JSON') from exc
        if not isinstance(parsed, list) or any(
                not isinstance(item, str) for item in parsed):
            raise RuntimeError(
                'request audit fast_safety_events must encode string lists')
        if parsed:
            safety_rows += 1
    # Controller/env/actual output fields (trailing per-vehicle axis allowed).
    output_keys = (
        'fast_controller_baseline_ed', 'fast_controller_baseline_ab',
        'fast_controller_final_ed', 'fast_env_final_ed', 'fast_env_final_ab',
        'fast_actual_loco_ed', 'fast_actual_tractive_n', 'fast_actual_ed_n',
        'fast_actual_air_n', 'fast_actual_coupler_interface_n')
    for key in output_keys:
        arr = _mat(key)
        if arr.size == 0 or int(np.prod(arr.shape[2:])) < 1:
            raise RuntimeError(f'request audit {key} missing per-event output')
        try:
            arr_f = arr.astype(np.float64)
        except Exception as exc:
            raise RuntimeError(f'request audit {key} non-numeric') from exc
        if not np.isfinite(arr_f).all():
            raise RuntimeError(f'request audit {key} non-finite')
    b_on = int((b == 1).sum())
    b_off = int((b == 0).sum())
    if b_on == 0 or b_off == 0:
        raise RuntimeError('request audit requires both b=0 and b=1 observations')
    decoded_diff = np.abs(decoded - coord)
    changed = int((decoded_diff > 1e-9).sum())
    return {
        'arm': arm,
        'raw_steps': n,
        'fast_events': int(n * expected_followers),
        'follower_order_ok': True,
        'step_order_ok': True,
        'b_on_rows': b_on,
        'b_off_rows': b_off,
        'b_on_rate': float(b_on) / float(n * expected_followers),
        'decoded_bound_changed_rows': changed,
        'decoded_bound_formula_ok': True,
        'request_bounds_ok': True,
        'learned_speed_mapping_ok': bool(arm == 'F'),
        'rule_supply_ok': bool(
            arm == 'R' and rule_rows == n * expected_followers),
        'rule_supply_verified': bool(
            arm == 'R' and detail_raw is not None
            and rule_rows == n * expected_followers),
        'rule_supply_recomputed_rows': int(rule_rows),
        'rule_supply_source': (
            'control-time obs_detail + expert_label_from_detail'
            if arm == 'R' else 'not applicable (learned fast arm)'),
        'obs_detail_consistency_verified': bool(detail_raw is not None),
        'obs_detail_rows': int(obs_detail_rows),
        'actions_modified_rows': int(np.asarray(modified, dtype=bool).sum()),
        'ab_safety_vetoed_rows': int(np.asarray(vetoed, dtype=bool).sum()),
        'safety_events_present': True,
        'safety_event_rows': int(safety_rows),
        'output_fields_present': True,
        'safety_veto_allowed': True,
        'learned_output_rows': int(lp_finite.sum()),
        'rule_fallback_count': int(rule_fallback_count),
        'rule_fallback_count_source': (
            'count of rows without finite learned log_prob'
            if arm == 'F' else 'rule arm has no learned provider'),
        'request_to_output_finite': True,
        'ok': True,
    }


RUNTIME_KEYS = ('speed_band_shape', 'speed_ref_w', 'speed_under_w',
                'gap_eff_shape', 'gap_eff_w', 'gap_eff_scale_m',
                'reward_combine')


def _load_experiment_env_cfg(root, arm):
    from src.trainer.config_schema import parse_experiment_yaml
    path = Path(root) / arm / 'experiment.yaml'
    if not path.is_file():
        raise RuntimeError(f'missing experiment config for {arm}: {path}')
    return parse_experiment_yaml(path).env_cfg


def _protocol_from_raw(raw, arm, env_cfg):
    if not isinstance(raw, dict):
        raise RuntimeError('raw evaluation result must be a JSON object')
    meta = raw.get('metadata')
    args = raw.get('args')
    if not isinstance(meta, dict) or not isinstance(args, dict):
        raise RuntimeError('raw evaluation result missing metadata/args')
    expected_supply = 'learned' if arm == 'F' else 'rule'
    runtime = meta.get('reward_runtime')
    runtime_ok = bool(
        isinstance(runtime, dict) and all(k in runtime for k in RUNTIME_KEYS)
        and all(k in env_cfg for k in RUNTIME_KEYS)
        and all(runtime.get(k) == env_cfg.get(k) for k in RUNTIME_KEYS))
    try:
        seed_ok = args.get('eval_seed') == 0
        speed_ok = float(args.get('init_speed_kmh', -1)) == 60.0
        max_steps_ok = int(args.get('max_steps', -1)) == 45000
        route_ok = float(raw.get('route_end_m', -1)) == 49600.0
    except (TypeError, ValueError):
        seed_ok = speed_ok = max_steps_ok = route_ok = False
    checks = {
        'fast_chase_supply_ok': meta.get('fast_chase_supply') == expected_supply,
        'policy_mode_deterministic': meta.get('policy_mode') == 'deterministic',
        'eval_seed_zero': bool(seed_ok),
        'fixed_speed_60': bool(speed_ok),
        'collector_max_steps_45000': bool(max_steps_ok),
        'smoke_false': raw.get('smoke') is False,
        'route_end_49600': bool(route_ok),
        'reward_runtime_matches_experiment': runtime_ok,
    }
    return {'ok': bool(all(checks.values())), 'checks': checks,
            'supply': meta.get('fast_chase_supply'),
            'policy_mode': meta.get('policy_mode')}


def _check_expected_checkpoint(root, arm, name):
    root = Path(root)
    arm_dir = root / arm
    if name == 'bc':
        path = arm_dir / 'bc_warmstart.pt'
        if not path.is_file():
            raise RuntimeError(f'{arm}/{name}: missing BC checkpoint')
        payload = torch.load(path, map_location='cpu', weights_only=False)
        _validate_checkpoint_payload(arm, payload)
        return path, None
    match = _POINT_RE.fullmatch(str(name))
    if not match:
        raise ValueError(f'unknown dual-rate evaluation point: {name!r}')
    ep = int(match.group(1))
    if ep not in DUAL_RATE_UPDATE_POINTS:
        raise ValueError(f'unknown dual-rate evaluation point: {name!r}')
    from src.trainer.pilot_resume import checkpoint_for_ep
    path = checkpoint_for_ep(arm_dir, ep)
    if path is None:
        raise RuntimeError(
            f'{arm}/{name}: missing completed checkpoint for episode {ep}')
    payload = torch.load(path, map_location='cpu', weights_only=False)
    _validate_checkpoint_payload(arm, payload)
    meta = payload.get('metadata') if isinstance(payload, dict) else None
    if not isinstance(meta, dict) or meta.get('done_ep') != ep:
        raise RuntimeError(
            f'{arm}/{name}: checkpoint done_ep mismatch for episode {ep}')
    return Path(path), ep


def _validate_saved_terms_strata(saved, expected):
    if not isinstance(saved, dict):
        raise RuntimeError('summary terms_by_valid_pair_count missing/invalid')
    for k in range(3):
        key = str(k)
        got = saved.get(key)
        want = expected[k]
        if not isinstance(got, dict):
            raise RuntimeError(f'summary terms strata missing {key}')
        if got.get('steps') != want['steps']:
            raise RuntimeError(f'summary terms strata steps mismatch {key}')
        sums = got.get('sums')
        if not isinstance(sums, dict) or set(sums) != set(want['sums']):
            raise RuntimeError(f'summary terms strata keys mismatch {key}')
        for name, val in want['sums'].items():
            gv = sums.get(name)
            if not _is_finite_number(gv) or not np.isclose(
                    float(gv), float(val), rtol=1e-9, atol=1e-9):
                raise RuntimeError(f'summary terms strata sum mismatch {key}/{name}')


def _strict_interval_int(value, label):
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuntimeError(f'{label} must be an integer')
    return int(value)


def _validate_slow_decision_contract(*, args, eval_args, intervals, n,
                                     terms, decision_terms):
    """Validate frozen 10-raw-step slow decisions and segmented reward sums."""
    if not isinstance(args, dict):
        raise RuntimeError('raw args missing/invalid for decision interval')
    if not isinstance(eval_args, dict):
        raise RuntimeError('raw metadata.eval_args missing/invalid')
    for label, mapping in (('raw args', args),
                           ('raw metadata.eval_args', eval_args)):
        interval = mapping.get('decision_interval')
        if isinstance(interval, bool) or not isinstance(interval, int):
            raise RuntimeError(f'{label} decision_interval missing/not integer')
        if int(interval) != SLOW_DECISION_INTERVAL:
            raise RuntimeError(
                f'{label} decision_interval {interval} != frozen '
                f'{SLOW_DECISION_INTERVAL} (slow 1 Hz / 10 raw steps)')
    iv_interval = _strict_interval_int(
        intervals.get('decision_interval'), 'intervals.decision_interval')
    iv_count = _strict_interval_int(
        intervals.get('decision_count'), 'intervals.decision_count')
    iv_tail = _strict_interval_int(
        intervals.get('last_interval_steps'), 'intervals.last_interval_steps')
    if iv_interval != SLOW_DECISION_INTERVAL:
        raise RuntimeError(
            f'intervals.decision_interval {iv_interval} != frozen '
            f'{SLOW_DECISION_INTERVAL}')
    expected_count = (int(n) + SLOW_DECISION_INTERVAL - 1) // SLOW_DECISION_INTERVAL
    expected_tail = (int(n) - 1) % SLOW_DECISION_INTERVAL + 1
    if iv_count != expected_count:
        raise RuntimeError(
            f'intervals.decision_count {iv_count} != expected {expected_count} '
            f'for {n} raw steps')
    if iv_tail != expected_tail:
        raise RuntimeError(
            f'intervals.last_interval_steps {iv_tail} != expected '
            f'{expected_tail} for {n} raw steps')
    if decision_terms.ndim != 2 or decision_terms.shape != (
            expected_count, terms.shape[1]):
        raise RuntimeError(
            'trajectory decision_reward_terms shape mismatch: '
            f'{decision_terms.shape} != {(expected_count, terms.shape[1])}')
    if not np.isfinite(decision_terms).all():
        raise RuntimeError('trajectory decision_reward_terms non-finite')
    expected_sums = np.add.reduceat(
        terms, np.arange(0, int(n), SLOW_DECISION_INTERVAL), axis=0)
    if not np.allclose(decision_terms, expected_sums, rtol=1e-9, atol=1e-9):
        raise RuntimeError(
            'trajectory decision_reward_terms do not match 10-step segmented '
            'reward sums')
    return {
        'decision_interval': SLOW_DECISION_INTERVAL,
        'decision_count': expected_count,
        'last_interval_steps': expected_tail,
        'decision_reward_terms_ok': True,
    }


def verify_dual_rate_eval(root, arm, name, *, env_cfg=None,
                          require_marker=True):
    """Shared full verification of one arm/point evaluation evidence.

    Verifies checkpoint identity (arm/episode), report + raw result + trajectory
    + intervals consistency, protocol, request-to-output audit, safety gate and
    verification markers.  Any verified-file change raises immediately.
    """
    root = Path(root)
    if arm not in DUAL_RATE_ARMS:
        raise ValueError(f'unknown dual-rate arm: {arm}')
    if name not in DUAL_RATE_EVAL_POINTS:
        raise ValueError(f'unknown dual-rate evaluation point: {name}')
    if env_cfg is None:
        env_cfg = _load_experiment_env_cfg(root, arm)
    arm_dir = root / arm
    folder = arm_dir / 'eval' / name
    report_path = arm_dir / 'eval' / f'{name}.json'
    required_files = [report_path, folder / 'result.json',
                      folder / 'trajectory.npz', folder / 'intervals.json']
    for file in required_files:
        if not file.is_file() or file.stat().st_size <= 0:
            raise RuntimeError(f'{arm}/{name}: missing/empty evaluation file {file}')
    ckpt_path, ep = _check_expected_checkpoint(root, arm, name)
    ckpt_sha = _sha256_file(ckpt_path)
    try:
        report = _read_json(report_path)
        raw = _read_json(folder / 'result.json')
        intervals = _read_json(folder / 'intervals.json')
    except Exception as exc:
        raise RuntimeError(f'{arm}/{name}: invalid JSON evidence: {exc}') from exc
    if not isinstance(report, dict) or not isinstance(raw, dict) or not isinstance(
            intervals, dict):
        raise RuntimeError(f'{arm}/{name}: evidence JSON must be objects')
    meta = raw.get('metadata')
    args = raw.get('args')
    m = raw.get('result')
    if not isinstance(meta, dict) or not isinstance(args, dict):
        raise RuntimeError(f'{arm}/{name}: raw result missing metadata/args')
    if not isinstance(m, dict) or not m:
        raise RuntimeError(f'{arm}/{name}: empty raw result')
    required_metric_keys = ('gap_err_mean_abs_m', 'peak_coupler_kN', 'band_rate',
                            'rear_end_steps', 'gap_min_m', 'viol', 'reward')
    for key in required_metric_keys:
        val = m.get(key)
        if not _is_finite_number(val):
            raise RuntimeError(f'{arm}/{name}: raw metric missing/invalid {key}')
    if not _is_finite_number(raw.get('endpoint_m')):
        raise RuntimeError(f'{arm}/{name}: raw endpoint_m missing/invalid')
    if not _is_finite_number(raw.get('route_end_m')):
        raise RuntimeError(f'{arm}/{name}: raw route_end_m missing/invalid')
    if raw.get('smoke') is not False:
        raise RuntimeError(f'{arm}/{name}: raw smoke flag missing/not false')
    n = _strict_interval_int(intervals.get('step_count'),
                             f'{arm}/{name}: intervals.step_count')
    _strict_interval_int(intervals.get('decision_interval'),
                         f'{arm}/{name}: intervals.decision_interval')
    if n <= 0:
        raise RuntimeError(f'{arm}/{name}: invalid intervals step count/interval')
    # Raw result / protocol / checkpoint identity.
    expected_protocol = _protocol_from_raw(raw, arm, env_cfg)
    if expected_protocol['ok'] is not True:
        raise RuntimeError(f'{arm}/{name}: raw protocol check failed: {expected_protocol}')
    if meta.get('checkpoint_sha256') != ckpt_sha:
        raise RuntimeError(f'{arm}/{name}: raw checkpoint_sha256 mismatch (weight identity)')
    expected_policy = meta.get('policy_mode')
    if expected_policy != 'deterministic':
        raise RuntimeError(f'{arm}/{name}: raw policy_mode mismatch')
    saved_protocol = report.get('protocol')
    if not isinstance(saved_protocol, dict) or saved_protocol != expected_protocol:
        raise RuntimeError(f'{arm}/{name}: saved protocol missing or mismatch')
    if report.get('checkpoint_sha256') != ckpt_sha:
        raise RuntimeError(f'{arm}/{name}: summary checkpoint_sha256 mismatch')
    if report.get('policy_mode') != expected_policy:
        raise RuntimeError(f'{arm}/{name}: summary policy_mode mismatch')
    # Result / trajectory / intervals consistency with recomputed summary.
    try:
        with np.load(folder / 'trajectory.npz', allow_pickle=False) as z:
            files = set(z.files)
            needed = ('gap_air', 'safe_gap_m', 'reward', 'reward_terms',
                      'reward_term_names', 'train0_velocity_mps',
                      'train1_velocity_mps', 'train2_velocity_mps',
                      'decision_reward_terms')
            missing = [k for k in needed if k not in files]
            if missing:
                raise RuntimeError(f'{arm}/{name}: trajectory missing {missing}')
            gap = np.asarray(z['gap_air'], dtype=np.float64)
            safe = np.asarray(z['safe_gap_m'], dtype=np.float64)
            reward = np.asarray(z['reward'], dtype=np.float64)
            terms = np.asarray(z['reward_terms'], dtype=np.float64)
            decision_terms = np.asarray(
                z['decision_reward_terms'], dtype=np.float64)
            names = z['reward_term_names'].tolist()
            vel = np.stack([
                np.asarray(z[f'train{i}_velocity_mps'], dtype=np.float64)[:, 0]
                for i in range(3)], axis=1)
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f'{arm}/{name}: invalid trajectory: {exc}') from exc
    if gap.ndim != 2 or gap.shape != (n, 2) or safe.shape != (n, 2):
        raise RuntimeError(f'{arm}/{name}: gap/safe shape mismatch')
    if not np.isfinite(gap).all() or np.isinf(safe).any():
        raise RuntimeError(f'{arm}/{name}: gap/safe contains invalid values')
    if reward.ndim != 1 or reward.shape[0] != n or not np.isfinite(reward).all():
        raise RuntimeError(f'{arm}/{name}: reward shape/non-finite invalid')
    if terms.ndim != 2 or terms.shape[0] != n or terms.shape[1] <= 0 \
            or not np.isfinite(terms).all():
        raise RuntimeError(f'{arm}/{name}: reward_terms shape/non-finite invalid')
    if not isinstance(names, list) or len(names) != terms.shape[1] or \
            not all(isinstance(x, str) and x for x in names):
        raise RuntimeError(f'{arm}/{name}: reward_term_names invalid')
    if vel.shape != (n, 3) or not np.isfinite(vel).all():
        raise RuntimeError(f'{arm}/{name}: velocity shape/non-finite invalid')
    _validate_slow_decision_contract(
        args=args, eval_args=meta.get('eval_args'), intervals=intervals,
        n=n, terms=terms, decision_terms=decision_terms)
    if not np.isclose(float(m['reward']), float(reward.sum()), rtol=1e-9, atol=1e-6):
        raise RuntimeError(f'{arm}/{name}: raw reward inconsistent with trajectory')
    valid = np.isfinite(safe)
    counts = valid.sum(axis=1)
    err = np.where(valid, gap - GAP_EFF_MARGIN * safe, 0.0)
    metric = float(np.mean(np.abs(err.sum(axis=1)) / np.maximum(counts, 1)))
    if not np.isclose(metric, float(m['gap_err_mean_abs_m']),
                      rtol=0.0, atol=1e-6):
        raise RuntimeError(f'{arm}/{name}: official gap metric mismatch')
    if np.any(valid.sum(axis=0) <= 0):
        raise RuntimeError(f'{arm}/{name}: no valid steps for one pair')
    pair_missing = (~valid).sum(axis=0).astype(int).tolist()
    pair_mae = (np.abs(err).sum(axis=0) / valid.sum(axis=0)).astype(float).tolist()
    rel_speed = np.abs(np.diff(vel, axis=1)).mean(axis=0).astype(float).tolist()
    strata = {}
    for k in range(3):
        mask = counts == k
        strata[k] = {
            'steps': int(mask.sum()),
            'sums': dict(zip(names, terms[mask].sum(axis=0))),
        }
    report_m = ((report.get('results') or {}).get('decompose_M1_rl')
                if isinstance(report.get('results'), dict) else None)
    if not isinstance(report_m, dict) or not _json_values_equal(report_m, m):
        raise RuntimeError(f'{arm}/{name}: summary result differs from raw result')
    if report.get('steps') != n:
        raise RuntimeError(f'{arm}/{name}: summary steps mismatch')
    if not _is_finite_number(report.get('time_s')) or not np.isclose(
            float(report['time_s']), n * 0.1, rtol=1e-9, atol=1e-9):
        raise RuntimeError(f'{arm}/{name}: summary time_s mismatch')
    if not _is_finite_number(report.get('endpoint_m')) or not np.isclose(
            float(report['endpoint_m']), float(raw['endpoint_m']),
            rtol=0.0, atol=1e-9):
        raise RuntimeError(f'{arm}/{name}: summary endpoint_m mismatch')
    if not _is_finite_number(report.get('route_end_m')) or not np.isclose(
            float(report['route_end_m']), float(raw['route_end_m']),
            rtol=0.0, atol=1e-9):
        raise RuntimeError(f'{arm}/{name}: summary route_end_m mismatch')
    if report.get('smoke') is not False:
        raise RuntimeError(f'{arm}/{name}: summary smoke mismatch')
    endpoint_m = float(raw['endpoint_m'])
    route_end_m = float(raw['route_end_m'])
    if report.get('route_complete') is not (
            endpoint_m >= route_end_m and raw['smoke'] is False):
        raise RuntimeError(f'{arm}/{name}: summary route_complete mismatch')
    if report.get('completed') is not (
            endpoint_m >= 49600.0 and n <= 31500):
        raise RuntimeError(f'{arm}/{name}: summary completed mismatch')
    if report.get('pair_missing_steps') != pair_missing:
        raise RuntimeError(f'{arm}/{name}: summary pair_missing_steps mismatch')
    if not isinstance(report.get('pair_mae_m'), list) or len(
            report['pair_mae_m']) != 2 or not np.allclose(
                np.asarray(report['pair_mae_m'], dtype=np.float64),
                np.asarray(pair_mae, dtype=np.float64), rtol=1e-9, atol=1e-9):
        raise RuntimeError(f'{arm}/{name}: summary pair_mae_m mismatch')
    if not isinstance(report.get('relative_speed_mae_mps'), list) or len(
            report['relative_speed_mae_mps']) != 2 or not np.allclose(
                np.asarray(report['relative_speed_mae_mps'], dtype=np.float64),
                np.asarray(rel_speed, dtype=np.float64), rtol=1e-9, atol=1e-9):
        raise RuntimeError(f'{arm}/{name}: summary relative speed mismatch')
    _validate_saved_terms_strata(report.get('terms_by_valid_pair_count'), strata)
    # Request-to-output audit, recomputed from raw trajectory.
    vmin = float(env_cfg.get('v_min', FAST_V_MIN_MPS))
    vmax = float(env_cfg.get('v_max', FAST_V_MAX_MPS))
    audit = audit_dual_rate_eval(
        folder, arm, expected_followers=2, raw_steps=n,
        v_min=vmin, v_max=vmax)
    saved_audit = report.get('request_to_output_audit')
    if not isinstance(saved_audit, dict) or saved_audit != audit:
        raise RuntimeError(f'{arm}/{name}: saved request-to-output audit mismatch')
    if not _safety_gate_from_report(report):
        raise RuntimeError(f'{arm}/{name}: safety/completion evidence gate failed')
    # Verification markers and verified-file immutability.
    files_map = {
        f'eval/{name}.json': _sha256_file(report_path),
        f'eval/{name}/result.json': _sha256_file(folder / 'result.json'),
        f'eval/{name}/trajectory.npz': _sha256_file(folder / 'trajectory.npz'),
        f'eval/{name}/intervals.json': _sha256_file(folder / 'intervals.json'),
    }
    evidence_sha = hashlib.sha256(json.dumps({
        'arm': arm, 'point': name, 'checkpoint_sha256': ckpt_sha,
        'files': files_map}, sort_keys=True, separators=(',', ':')).encode(
            'utf-8')).hexdigest()
    marker_path = root / f'eval_verified.{arm}.{name}.json'
    marker = None
    if marker_path.is_file():
        try:
            marker = _read_json(marker_path)
        except Exception as exc:
            raise RuntimeError(f'{arm}/{name}: invalid evaluation verification marker') from exc
        if not isinstance(marker, dict) or marker.get('arm') != arm or \
                marker.get('point') != name or \
                marker.get('checkpoint_sha256') != ckpt_sha or \
                marker.get('evidence_sha256') != evidence_sha or \
                marker.get('files') != files_map:
            raise RuntimeError(
                f'verified evaluation changed for {arm}/{name}; refusing overwrite')
    elif require_marker:
        raise RuntimeError(f'{arm}/{name}: missing evaluation verification marker')
    bc_marker = None
    if name == 'bc':
        bc_marker_path = root / f'bc_evaluated.{arm}.json'
        if bc_marker_path.is_file():
            try:
                bc_marker = _read_json(bc_marker_path)
            except Exception as exc:
                raise RuntimeError(f'{arm}/{name}: invalid bc_evaluated marker') from exc
            if not isinstance(bc_marker, dict) or bc_marker.get('arm') != arm \
                    or bc_marker.get('point') != 'bc' \
                    or bc_marker.get('checkpoint_sha256') != ckpt_sha \
                    or bc_marker.get('evidence_sha256') != evidence_sha:
                raise RuntimeError(
                    f'verified BC evaluation marker changed/mismatch for {arm}')
        elif require_marker:
            raise RuntimeError(f'{arm}/{name}: missing bc_evaluated marker')
    return {
        'arm': arm,
        'point': name,
        'checkpoint_path': str(ckpt_path),
        'checkpoint_sha256': ckpt_sha,
        'files': files_map,
        'evidence_sha256': evidence_sha,
        'protocol': expected_protocol,
        'audit': audit,
        'safety_ok': True,
        'm': m,
        'report': report,
        'ep': ep,
        'marker_present': marker is not None,
        'bc_marker_present': bc_marker is not None,
    }


def write_eval_markers(root, arm, name, evidence):
    """Write verification markers after successful evidence verification."""
    root = Path(root)
    marker = {
        'arm': arm,
        'point': name,
        'checkpoint_sha256': evidence['checkpoint_sha256'],
        'files': evidence['files'],
        'evidence_sha256': evidence['evidence_sha256'],
    }
    _atomic_write_json(root / f'eval_verified.{arm}.{name}.json', marker)
    if name == 'bc':
        _atomic_write_json(root / f'bc_evaluated.{arm}.json', {
            'arm': arm,
            'point': 'bc',
            'checkpoint_sha256': evidence['checkpoint_sha256'],
            'evidence_sha256': evidence['evidence_sha256'],
            'verified_marker': f'eval_verified.{arm}.bc.json',
        })


def _arm_eval_metrics(root, arm, name):
    try:
        evidence = verify_dual_rate_eval(root, arm, name, require_marker=True)
    except Exception:
        return None
    report = evidence['report']
    m = evidence['m']
    return {
        'gap_err_mean_abs_m': float(m['gap_err_mean_abs_m']),
        'peak_coupler_kN': float(m['peak_coupler_kN']),
        'band_rate': float(m['band_rate']),
        'rear_end_steps': int(m['rear_end_steps']),
        'gap_min_m': float(m['gap_min_m']),
        'viol': float(m['viol']),
        'reward': float(m['reward']),
        'steps': report.get('steps'),
        'time_s': report.get('time_s'),
        'endpoint_m': report.get('endpoint_m'),
        'route_end_m': report.get('route_end_m', 49600.0),
        'smoke': bool(report.get('smoke', False)),
        'completed': bool(report.get('completed')),
        'route_complete': bool(report.get('route_complete')),
        'safety_ok': bool(evidence['safety_ok']),
        'pair_mae_m': [float(x) for x in report['pair_mae_m']],
        'pair_missing_steps': [int(x) for x in report['pair_missing_steps']],
        'relative_speed_mae_mps': report.get('relative_speed_mae_mps'),
        'request_to_output_audit': evidence['audit'],
        'protocol': evidence['protocol'],
        'evidence_verified': True,
    }


def check_eval_protocol(report_path, arm, env_cfg=None):
    path = Path(report_path)
    report = _read_json(path)
    if not isinstance(report, dict):
        raise RuntimeError(f'invalid evaluation JSON: {path}')
    if 'metadata' in report and 'args' in report and 'result' in report:
        if env_cfg is None:
            # raw result path: <root>/<arm>/eval/<name>/result.json
            try:
                root = path.resolve().parents[3]
                arm_name = path.resolve().parents[2].name
                env_cfg = _load_experiment_env_cfg(root, arm_name)
            except Exception as exc:
                raise RuntimeError(
                    f'cannot resolve experiment config for raw protocol: {path}') from exc
        return _protocol_from_raw(report, arm, env_cfg)
    saved = report.get('protocol')
    if isinstance(saved, dict) and isinstance(saved.get('checks'), dict):
        expected_supply = 'learned' if arm == 'F' else 'rule'
        checks = saved.get('checks')
        return {
            'ok': bool(saved.get('ok') is True
                       and all(isinstance(v, bool) and v for v in checks.values())
                       and saved.get('supply') == expected_supply),
            'checks': dict(checks),
            'supply': saved.get('supply'),
            'policy_mode': saved.get('policy_mode'),
        }
    raise RuntimeError(f'saved evaluation missing protocol: {path}')


def _common_coverage(root, name):
    f_out = Path(root) / 'F' / 'eval' / name
    r_out = Path(root) / 'R' / 'eval' / name
    if not (f_out / 'trajectory.npz').is_file() or not (
            r_out / 'trajectory.npz').is_file():
        return {'available': False, 'reason': 'missing_measurement'}
    try:
        with np.load(f_out / 'trajectory.npz', allow_pickle=False) as fz, \
                np.load(r_out / 'trajectory.npz', allow_pickle=False) as rz:
            f_gap = np.asarray(fz['gap_air'], dtype=np.float64)
            f_safe = np.asarray(fz['safe_gap_m'], dtype=np.float64)
            r_gap = np.asarray(rz['gap_air'], dtype=np.float64)
            r_safe = np.asarray(rz['safe_gap_m'], dtype=np.float64)
    except Exception:
        return {'available': False, 'reason': 'invalid_trajectory'}
    n_f, n_r = int(f_gap.shape[0]), int(r_gap.shape[0])
    n_common = min(n_f, n_r)
    f_valid = np.isfinite(f_safe) & np.isfinite(f_gap)
    r_valid = np.isfinite(r_safe) & np.isfinite(r_gap)
    f_err = np.where(f_valid, f_gap - GAP_EFF_MARGIN * f_safe, 0.0)
    r_err = np.where(r_valid, r_gap - GAP_EFF_MARGIN * r_safe, 0.0)
    pairs = []
    for idx in range(2):
        f_mask = f_valid[:n_common, idx]
        r_mask = r_valid[:n_common, idx]
        both = f_mask & r_mask
        n_both = int(both.sum())
        pairs.append({
            'pair_index': idx,
            'f_valid_steps': int(f_valid[:, idx].sum()),
            'r_valid_steps': int(r_valid[:, idx].sum()),
            'f_missing_steps': int((~f_valid[:, idx]).sum()),
            'r_missing_steps': int((~r_valid[:, idx]).sum()),
            'common_valid_steps': n_both,
            'excluded_from_common': int(n_common - n_both),
            'unequal_tail_steps': int(abs(n_f - n_r)),
            'f_common_coverage_gap_error': (
                float(np.abs(f_err[:n_common, idx][both]).mean())
                if n_both else None),
            'r_common_coverage_gap_error': (
                float(np.abs(r_err[:n_common, idx][both]).mean())
                if n_both else None),
            'common_coverage_gap_error_available': bool(n_both > 0),
        })
    return {
        'available': True,
        'steps_F': n_f,
        'steps_R': n_r,
        'unequal_tail_steps': int(abs(n_f - n_r)),
        'pairs': pairs,
    }


def build_paired_summary(root):
    root = Path(root)
    points = {}
    for name in DUAL_RATE_EVAL_POINTS:
        metrics = {arm: _arm_eval_metrics(root, arm, name)
                   for arm in DUAL_RATE_ARMS}
        entry = {'F': metrics['F'], 'R': metrics['R'],
                 'coverage': _common_coverage(root, name),
                 'protocol': {}}
        for arm in DUAL_RATE_ARMS:
            if metrics[arm] is not None:
                entry['protocol'][arm] = dict(metrics[arm]['protocol'])
            else:
                entry['protocol'][arm] = {
                    'ok': False, 'error': 'missing_or_invalid_measurement'}
        points[name] = entry
    return {
        'status': DRAFT_ONLY,
        'draft_only': True,
        'approved': False,
        'points': points,
        'empty_field_policy': 'missing/NA reported unavailable (null), never zero',
        'criteria_source': 'methodologist_design_draft v2 (pending D1-D7)',
    }


def _own_bc_cue(metrics_by_point, arm):
    required = ['bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20']
    if any(metrics_by_point[arm].get(name) is None for name in required):
        return {'available': False, 'reason': 'missing_measurement', 'pass': False}
    bc = metrics_by_point[arm]['bc']
    pts = metrics_by_point[arm]
    if not all(pts[name]['safety_ok'] for name in required) or not bc['safety_ok']:
        return {'available': True, 'reason': 'hard_safety_failure', 'pass': False}
    g0 = bc['gap_err_mean_abs_m']
    if not (math.isfinite(g0) and g0 > 0.0):
        return {'available': False,
                'reason': 'undefined_positive_denominator', 'pass': False}
    rel = {}
    for ep in DUAL_RATE_UPDATE_POINTS:
        m = pts[f'fixed_ep{ep:02d}']
        rel[str(ep)] = (g0 - m['gap_err_mean_abs_m']) / g0
    last_improve = {
        'ep15': pts['fixed_ep15']['gap_err_mean_abs_m'] < g0,
        'ep20': pts['fixed_ep20']['gap_err_mean_abs_m'] < g0,
    }
    pair_and_missing_not_worse = {}
    for ep in (15, 20):
        m = pts[f'fixed_ep{ep:02d}']
        pair_and_missing_not_worse[str(ep)] = all(
            m['pair_mae_m'][i] <= bc['pair_mae_m'][i] + 1e-12
            and m['pair_missing_steps'][i] <= bc['pair_missing_steps'][i]
            for i in range(2))
    median_rel = float(np.median([rel[str(ep)] for ep in DUAL_RATE_UPDATE_POINTS]))
    checks = {
        'last_two_strictly_improve': bool(all(last_improve.values())),
        'median_relative_improvement_ge_0.05_draft': bool(median_rel >= 0.05),
        'last_two_pair_mae_and_missing_not_worse': bool(
            all(pair_and_missing_not_worse.values())),
    }
    return {
        'available': True,
        'arm': arm,
        'own_bc_gap': g0,
        'relative_improvement': rel,
        'median_relative_improvement': median_rel,
        'checks': checks,
        'criterion_label': 'DRAFT_PENDING_OWNER_D3 (5% floor reused from ADR-088 draft)',
        'draft_only': True,
        'approved': False,
        'pass': bool(all(checks.values())),
    }


def _absolute_gate(metrics_by_point, criteria):
    gate = (criteria or {}).get('absolute_gate')
    if not isinstance(criteria, dict) or criteria.get('approved') is not True or \
            not isinstance(gate, dict) or gate.get('approved') is not True:
        return {
            'available': False,
            'status': 'absolute_gate_not_preapproved_D6',
            'pass_fraction': None,
            'met': None,
        }
    needed = ('gap_target_max_m', 'peak_not_worse_tol', 'viol_cap')
    if any(k not in gate for k in needed):
        return {'available': False, 'status': 'absolute_gate_config_incomplete',
                'met': None}
    frac = float(gate.get('pass_fraction', 0.75))
    rows = []
    for ep in DUAL_RATE_UPDATE_POINTS:
        name = f'fixed_ep{ep:02d}'
        f = metrics_by_point['F'].get(name)
        r = metrics_by_point['R'].get(name)
        if f is None or r is None:
            return {'available': False, 'status': 'missing_measurement', 'met': None}
        rel_peak = (f['peak_coupler_kN'] - r['peak_coupler_kN']) / r['peak_coupler_kN']
        ep_pass = bool(
            f['gap_err_mean_abs_m'] <= float(gate['gap_target_max_m'])
            and rel_peak <= float(gate['peak_not_worse_tol'])
            and f['viol'] <= float(gate['viol_cap']))
        rows.append({'ep': ep, 'episode_pass': ep_pass,
                     'rel_peak': rel_peak,
                     'gap_mean': f['gap_err_mean_abs_m'],
                     'viol': f['viol']})
    n_pass = sum(1 for row in rows if row['episode_pass'])
    need = int(math.ceil(frac * len(rows)))
    return {
        'available': True,
        'status': 'approved_gate_evaluated_in_draft_mode',
        'pass_fraction_required': frac,
        'n_pass': n_pass,
        'n_required': need,
        'rows': rows,
        'met': bool(n_pass >= need),
        'criteria_values': {
            'gap_target_max_m': float(gate['gap_target_max_m']),
            'peak_not_worse_tol': float(gate['peak_not_worse_tol']),
            'viol_cap': float(gate['viol_cap']),
        },
        'source_note': ('provided approved criteria config; evaluation still '
                        'labeled draft-only in output'),
    }


def classify_draft_judgment(root, criteria=None):
    """Synthetic/draft comparisons; never an official pass or claim."""
    root = Path(root)
    metrics_by_point = {arm: {} for arm in DUAL_RATE_ARMS}
    for name in DUAL_RATE_EVAL_POINTS:
        for arm in DUAL_RATE_ARMS:
            metrics_by_point[arm][name] = _arm_eval_metrics(root, arm, name)
    missing = []
    for name in DUAL_RATE_EVAL_POINTS:
        for arm in DUAL_RATE_ARMS:
            if metrics_by_point[arm][name] is None:
                missing.append(f'{arm}/{name}')
    safety_failure = []
    for name in DUAL_RATE_EVAL_POINTS:
        for arm in DUAL_RATE_ARMS:
            m = metrics_by_point[arm][name]
            if m is not None and not m['safety_ok']:
                safety_failure.append(f'{arm}/{name}')
    own_bc = {arm: _own_bc_cue(metrics_by_point, arm) for arm in DUAL_RATE_ARMS}
    f_vs_r = {
        'available': False,
        'reason': 'missing_measurement' if missing else None,
        'draft_cue': False,
        'positive_cue': False,
        'deltas': {},
        'median_delta': None,
        'n_distinguishable': 0,
        'distinguishable_deltas_all_negative': None,
        'absolute_gate': _absolute_gate(metrics_by_point, criteria),
        'criterion_label': ('DRAFT_PENDING_OWNER_D3/D6: delta=(gap_F-gap_R)/gap_R; '
                            '>=3/4 |delta|>5%; all distinguishable deltas negative; '
                            'median delta < -5%; separate pre-approved absolute gate'),
        'draft_only': True,
        'approved': False,
    }
    if not missing:
        deltas = {}
        all_denom_ok = True
        for ep in DUAL_RATE_UPDATE_POINTS:
            name = f'fixed_ep{ep:02d}'
            gf = metrics_by_point['F'][name]['gap_err_mean_abs_m']
            gr = metrics_by_point['R'][name]['gap_err_mean_abs_m']
            if not (math.isfinite(gf) and math.isfinite(gr) and gr > 0.0):
                all_denom_ok = False
                deltas[str(ep)] = None
            else:
                deltas[str(ep)] = (gf - gr) / gr
        f_vs_r['deltas'] = deltas
        if not all_denom_ok:
            f_vs_r.update({'available': False,
                           'reason': 'undefined_positive_denominator'})
        else:
            vals = [deltas[str(ep)] for ep in DUAL_RATE_UPDATE_POINTS]
            distinguishable = [v for v in vals if abs(v) > 0.05]
            median_delta = float(np.median(vals))
            n_dist = len(distinguishable)
            all_neg = bool(n_dist > 0 and all(v < 0 for v in distinguishable))
            draft_cue = bool(
                n_dist >= 3 and all_neg and median_delta < -0.05
                and not safety_failure)
            gate = f_vs_r['absolute_gate']
            positive = bool(draft_cue and gate.get('met') is True)
            f_vs_r.update({
                'available': True,
                'deltas': deltas,
                'distinguishable_count': n_dist,
                'n_distinguishable': n_dist,
                'distinguishable_deltas_all_negative': all_neg,
                'median_delta': median_delta,
                'draft_cue': draft_cue,
                'positive_cue': positive,
            })
    # F vs R at BC exposure (starting difference); report only.
    bc_f = metrics_by_point['F'].get('bc')
    bc_r = metrics_by_point['R'].get('bc')
    at_bc = {
        'available': bool(bc_f is not None and bc_r is not None),
        'gap_F': bc_f['gap_err_mean_abs_m'] if bc_f else None,
        'gap_R': bc_r['gap_err_mean_abs_m'] if bc_r else None,
        'delta': (None if not (bc_f and bc_r and bc_r['gap_err_mean_abs_m'] > 0)
                  else (bc_f['gap_err_mean_abs_m'] - bc_r['gap_err_mean_abs_m'])
                  / bc_r['gap_err_mean_abs_m']),
        'note': 'starting supply difference; report only, not a training cue',
    }
    classifications = []
    primary = None
    if missing:
        classifications.append('missing_measurement')
    if safety_failure:
        classifications.append('hard_safety_failure')
    if not missing and not safety_failure:
        own_f = bool(own_bc['F'].get('pass'))
        fvr_draft = bool(f_vs_r.get('draft_cue'))
        fvr_pos = bool(f_vs_r.get('positive_cue'))
        gate_met = (f_vs_r.get('absolute_gate') or {}).get('met')
        if own_f and not (fvr_draft and (fvr_pos or gate_met is None)):
            classifications.append('beats_only_own_bc')
        if fvr_pos and not own_f:
            classifications.append('beats_only_R')
        if (f_vs_r.get('available')
                and (f_vs_r.get('n_distinguishable', 0) < 3)):
            classifications.append('insufficient_distinguishable_points')
        if not classifications:
            if own_f and fvr_draft and fvr_pos:
                classifications.append('joint_positive_cue_draft')
            elif not own_f and not fvr_draft:
                classifications.append('no_positive_cue')
    if classifications:
        primary = classifications[0]
    label_map = {
        'beats_only_own_bc': 'beats only own BC',
        'beats_only_R': 'beats only R',
        'insufficient_distinguishable_points':
            'insufficient distinguishable points',
        'missing_measurement': 'missing measurement',
        'hard_safety_failure': 'hard safety failure',
        'joint_positive_cue_draft': 'joint positive cue (draft only)',
        'no_positive_cue': 'no positive cue',
    }
    labels = [label_map.get(code, code) for code in classifications]
    return {
        'status': DRAFT_ONLY,
        'draft_only': True,
        'approved': False,
        'warning': ('Synthetic/draft judgment only. Unapproved thresholds and fixture '
                    'draft_pass are not official pass conditions.'),
        'missing_measurements': missing,
        'safety_failures': safety_failure,
        'own_bc': own_bc,
        'F_vs_R': f_vs_r,
        'F_vs_R_at_BC': at_bc,
        'coverage': {name: _common_coverage(root, name)
                     for name in DUAL_RATE_EVAL_POINTS},
        'classifications': classifications,
        'classification_labels': labels,
        'classification': primary,
        'classification_text': label_map.get(primary, primary),
        'criteria_source': 'methodologist_design_draft v2 (D1-D7 pending approval)',
    }


def write_draft_judgment(root, criteria=None):
    root = Path(root)
    summary = build_paired_summary(root)
    judgment = classify_draft_judgment(root, criteria=criteria)
    out_summary = root / 'paired_summary.json'
    out_judgment = root / 'draft_judgment.json'
    tmp = out_summary.with_name(f'.{out_summary.name}.tmp')
    tmp.write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False),
                   encoding='utf-8')
    tmp.replace(out_summary)
    tmp = out_judgment.with_name(f'.{out_judgment.name}.tmp')
    tmp.write_text(json.dumps(judgment, ensure_ascii=False, indent=2, allow_nan=False),
                   encoding='utf-8')
    tmp.replace(out_judgment)
    return {'summary': summary, 'judgment': judgment}


def register_dual_rate_hashes(input_hashes_fn, root):
    """Reserved helper; input hashing stays in reward_pilot.input_hashes."""
    return input_hashes_fn(root)
