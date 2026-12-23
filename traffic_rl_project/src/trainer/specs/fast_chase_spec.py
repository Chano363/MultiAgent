"""Expert-label mapping, BC fitter (fixture-capable) and judge for the fast chase policy.

Expert labels are generated offline from the complete rule only:
  gap = lead_tail_minus_self_head_m - target_effective_gap_m  (float64)
  b   = int(gap > 25 m)
  v_req = clip(lead_head_speed_mps + 0.8 m/s, v_min, v_max) when b=1
  x   = (v_req - v_min) / (v_max - v_min)
The 25 m / +0.8 m/s constants are expert/rule-reference constants only and
must never enter the policy online observation/decoding.  H1 O trajectories
are coverage checks only and must not be mixed into expert training samples.
"""
import hashlib
import pickle
import random as _random

import numpy as np
import torch
import torch.nn.functional as F

from src.algorithms.fast_chase_agent import (
    FAST_CHASE_INPUT_STD_SCHEMA, FAST_CHASE_INPUT_STD_SCALE_FLOOR,
    FAST_CHASE_INPUT_STD_DTYPE, FAST_CHASE_INPUT_STD_PRECISION,
    FAST_CHASE_OBS_FIELDS, canonical_fast_chase_input_std_digest,
    validate_fast_chase_input_std_metadata,
)

EXPERT_DEADBAND_M = 25.0
EXPERT_SPEED_DELTA_MPS = 0.8
FAST_CHASE_BC_SPLIT_SCHEMA = 'contiguous_time_blocks_v1'
FAST_CHASE_BC_BLOCK_STEPS = 512
FAST_CHASE_BC_TRAIN_FRACTION = 0.8


def _require_fast_input_bound(fast_agent):
    requirer = getattr(fast_agent, 'require_input_standardization', None)
    if callable(requirer):
        return requirer()
    policy = getattr(fast_agent, 'policy', None)
    if not getattr(policy, '_input_norm_ready', False):
        raise RuntimeError(
            'fast chase input standardization not bound; refusing to run policy')
    return None


def compute_fast_chase_input_standardization(
        train_obs, *, fields=None, split_meta=None) -> dict:
    """Compute train-split-only float64 standardization metadata.

    Only the supplied training rows are used (both follower columns and
    switch-off rows).  Statistics are population std (ddof=0), computed in
    float64; scales are floored at 1e-6.  The returned dict carries schema,
    field order, sample count, split boundary, constant/floored column names,
    mean/std/scale and a canonical digest.  No holdout rows are accepted or
    consulted by this function.
    """
    fields_list = (list(FAST_CHASE_OBS_FIELDS) if fields is None
                   else list(fields))
    if fields_list != list(FAST_CHASE_OBS_FIELDS):
        raise ValueError(
            'fast chase input standardization fields must match fixed 8-field order')
    try:
        arr = np.asarray(train_obs, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            'fast chase input standardization train obs must be numeric') from exc
    if arr.ndim != 2 or arr.shape[1] != len(fields_list) or arr.shape[0] <= 0:
        raise ValueError(
            'fast chase input standardization train obs shape must be (N, 8) with N>0')
    if not np.isfinite(arr).all():
        raise ValueError(
            'fast chase input standardization train obs contains non-finite values')
    n_rows = int(arr.shape[0])
    mean = arr.mean(axis=0, dtype=np.float64)
    std = arr.std(axis=0, ddof=0, dtype=np.float64)
    scale = np.maximum(std, FAST_CHASE_INPUT_STD_SCALE_FLOOR)
    constant_cols = [fields_list[j] for j in range(len(fields_list))
                     if float(std[j]) == 0.0]
    floored_cols = [fields_list[j] for j in range(len(fields_list))
                    if float(std[j]) < FAST_CHASE_INPUT_STD_SCALE_FLOOR]
    meta = {
        'schema': FAST_CHASE_INPUT_STD_SCHEMA,
        'fields': fields_list,
        'obs_dim': len(fields_list),
        'stat_dtype': FAST_CHASE_INPUT_STD_DTYPE,
        'std_ddof': 0,
        'scale_floor': FAST_CHASE_INPUT_STD_SCALE_FLOOR,
        'normalization_precision': FAST_CHASE_INPUT_STD_PRECISION,
        'n_train_rows': n_rows,
        'train_row_slice': [0, n_rows],
        'holdout_start_row': n_rows,
        'constant_columns': constant_cols,
        'scale_floored_columns': floored_cols,
        'mean': [float(v) for v in mean],
        'std': [float(v) for v in std],
        'scale': [float(v) for v in scale],
    }
    if split_meta is not None:
        if not isinstance(split_meta, dict):
            raise ValueError('fast chase input standardization split_meta must be a dict')
        tr_slice = split_meta.get('train_row_slice')
        if tr_slice is not None:
            if (not isinstance(tr_slice, (list, tuple)) or len(tr_slice) != 2
                    or [int(v) for v in tr_slice] != [0, n_rows]):
                raise ValueError(
                    'fast chase input standardization train_row_slice does not '
                    'match the supplied training rows')
        ho_start = split_meta.get('holdout_start_row')
        if ho_start is not None and int(ho_start) != n_rows:
            raise ValueError(
                'fast chase input standardization holdout_start_row does not '
                'match the supplied training rows')
        for src, dst in (
            ('schema', 'split_schema'),
            ('num_followers', 'num_followers'),
            ('block_steps', 'block_steps'),
            ('n_blocks', 'n_blocks'),
            ('split_block', 'split_block'),
            ('train_fraction', 'train_fraction'),
            ('total_steps', 'total_steps'),
            ('total_rows', 'total_rows'),
            ('holdout_start_step', 'holdout_start_step'),
            ('holdout_row_slice', 'holdout_row_slice'),
        ):
            if split_meta.get(src) is not None:
                value = split_meta[src]
                if dst in ('holdout_row_slice',):
                    value = [int(v) for v in value]
                elif dst in ('num_followers', 'block_steps', 'n_blocks',
                             'split_block', 'total_steps', 'total_rows',
                             'holdout_start_step'):
                    value = int(value)
                elif dst == 'train_fraction':
                    value = float(value)
                meta[dst] = value
    meta['digest'] = canonical_fast_chase_input_std_digest(meta)
    return validate_fast_chase_input_std_metadata(
        meta, expected_fields=FAST_CHASE_OBS_FIELDS,
        expected_obs_dim=len(FAST_CHASE_OBS_FIELDS))


def bind_fast_chase_input_standardization(
        fast_agent, train_obs, *, fields=None, split_meta=None) -> dict:
    """Compute and install standardization on a FastChaseAgent."""
    meta = compute_fast_chase_input_standardization(
        train_obs, fields=fields, split_meta=split_meta)
    binder = getattr(fast_agent, 'bind_input_standardization', None)
    if not callable(binder):
        raise ValueError('fast_agent does not support input standardization binding')
    binder(meta)
    return meta


def _bytes_sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def rng_state_digests(fast_agent=None) -> dict:
    """Digest slow/global RNG streams and (optionally) fast private streams.

    Only digests are persisted; raw RNG state material is never written to
    JSON artifacts.  Equality of pre/post digests is the isolation receipt.
    """
    out = {
        'torch_global': _bytes_sha256(
            torch.get_rng_state().detach().cpu().numpy().tobytes()),
    }
    np_state = np.random.get_state()
    h = hashlib.sha256()
    h.update(str(np_state[0]).encode('ascii'))
    h.update(np.asarray(np_state[1]).tobytes())
    h.update(repr(tuple(np_state[2:])).encode('ascii'))
    out['numpy_global'] = h.hexdigest()
    out['python_global'] = _bytes_sha256(pickle.dumps(_random.getstate()))
    if fast_agent is not None:
        rng = getattr(fast_agent, '_rng', None)
        if rng is not None and hasattr(rng, 'get_state'):
            out['fast_torch_private'] = _bytes_sha256(
                rng.get_state().detach().cpu().numpy().tobytes())
        np_rng = getattr(fast_agent, '_np_rng', None)
        if np_rng is not None and hasattr(np_rng, 'get_state'):
            st = np_rng.get_state()
            h = hashlib.sha256()
            h.update(str(st[0]).encode('ascii'))
            h.update(np.asarray(st[1]).tobytes())
            h.update(repr(tuple(st[2:])).encode('ascii'))
            out['fast_numpy_private'] = h.hexdigest()
    return out


def expert_label_from_detail(detail: dict, v_min: float, v_max: float) -> dict:
    """Map raw float64 control-time detail to complete-rule expert labels."""
    if 'lead_tail_minus_self_head_m' in detail:
        gap_delta = float(detail['lead_tail_minus_self_head_m'])
    elif ('lead_tail_position_m' in detail
          and 'self_head_position_m' in detail):
        # Recover the reversible relative transform in float64 (never cast the
        # absolute positions to float32 before subtraction).
        gap_delta = (float(detail['lead_tail_position_m'])
                     - float(detail['self_head_position_m']))
    else:
        raise ValueError('expert detail missing relative gap or position fields')
    target = float(detail['target_effective_gap_m'])
    lead_speed = float(detail['lead_head_speed_mps'])
    if not (np.isfinite(gap_delta) and np.isfinite(target) and np.isfinite(lead_speed)):
        raise ValueError('non-finite expert detail')
    gap_err = gap_delta - target
    b = int(gap_err > EXPERT_DEADBAND_M)
    raw_v_req = lead_speed + EXPERT_SPEED_DELTA_MPS
    v_req = float(np.clip(raw_v_req, v_min, v_max))
    if not (v_max > v_min):
        raise ValueError('invalid speed band')
    x = float((v_req - v_min) / (v_max - v_min))
    return {
        'b': b, 'v_req_mps': v_req, 'x': x,
        'gap_err_m': gap_err, 'raw_v_req_mps': raw_v_req,
        'clipped_high': bool(raw_v_req > v_max),
        'clipped_low': bool(raw_v_req < v_min),
        'target_valid': bool(detail.get('target_valid_bool', detail.get('target_valid', True))),
    }


def labels_from_fast_events(events: list, v_min: float, v_max: float,
                            expected_followers: int = None) -> dict:
    """Collect per-event expert labels/observations from env fast events.

    When ``expected_followers`` is given, the event list must contain each
    follower column exactly once (ti = 1..expected_followers); missing, extra
    or duplicated columns are rejected.  Event observations are ordered by
    follower column so callers can group rows by raw step.
    """
    events = list(events or [])
    if expected_followers is not None:
        expected_followers = int(expected_followers)
        if expected_followers < 1:
            raise ValueError('expected_followers must be >= 1')
        if len(events) != expected_followers:
            raise ValueError(
                f'fast event follower count {len(events)} != expected '
                f'{expected_followers} (missing or extra columns)')
    seen_tis = []
    for ev in events:
        if not isinstance(ev, dict):
            raise ValueError('fast event must be a dict')
        if 'ti' not in ev:
            raise ValueError('fast event missing follower column ti')
        try:
            ti = int(ev['ti'])
        except (TypeError, ValueError) as exc:
            raise ValueError(f'fast event invalid ti={ev.get("ti")!r}') from exc
        if ti in seen_tis:
            raise ValueError(f'duplicate fast event follower column ti={ti}')
        seen_tis.append(ti)
    if expected_followers is not None:
        expected_tis = list(range(1, expected_followers + 1))
        if sorted(seen_tis) != expected_tis:
            raise ValueError(
                f'fast event follower columns {sorted(seen_tis)} != expected {expected_tis}')
    ordered = sorted(events, key=lambda e: int(e['ti']))
    obs_rows, b_rows, x_rows, v_rows, details, tis = [], [], [], [], [], []
    for ev in ordered:
        detail = ev.get('obs_detail')
        if not isinstance(detail, dict):
            raise ValueError('fast event missing obs_detail')
        if 'obs' not in ev:
            raise ValueError('fast event missing obs')
        lab = expert_label_from_detail(detail, v_min, v_max)
        obs = np.asarray(ev['obs'], dtype=np.float32)
        if obs.ndim != 1 or obs.shape[0] != 8:
            raise ValueError(f'fast event obs shape {obs.shape} != (8,)')
        obs_rows.append(obs)
        b_rows.append(lab['b'])
        x_rows.append(lab['x'])
        v_rows.append(lab['v_req_mps'])
        details.append(lab)
        tis.append(int(ev['ti']))
    if not obs_rows:
        return {'obs': np.zeros((0, 8), dtype=np.float32),
                'b': np.zeros((0,), dtype=np.int64),
                'x': np.zeros((0,), dtype=np.float64),
                'v_req_mps': np.zeros((0,), dtype=np.float64),
                'ti': np.zeros((0,), dtype=np.int64),
                'details': []}
    return {
        'obs': np.stack(obs_rows),
        'b': np.asarray(b_rows, dtype=np.int64),
        'x': np.asarray(x_rows, dtype=np.float64),
        'v_req_mps': np.asarray(v_rows, dtype=np.float64),
        'ti': np.asarray(tis, dtype=np.int64),
        'details': details,
    }


def _bc_tensors(fast_agent, obs_arr, b_arr, x_arr):
    obs_np = np.asarray(obs_arr, dtype=np.float32)
    if not np.isfinite(obs_np).all():
        raise ValueError('fast BC obs contains non-finite values')
    x_np = np.asarray(x_arr, dtype=np.float32).reshape(-1)
    if not np.isfinite(x_np).all():
        raise ValueError('fast BC labels contain non-finite values')
    obs_t = torch.as_tensor(obs_np, dtype=torch.float32, device=fast_agent.device)
    b_t = torch.as_tensor(np.asarray(b_arr, dtype=np.float32).reshape(-1),
                          dtype=torch.float32, device=fast_agent.device)
    x_t = torch.as_tensor(x_np, dtype=torch.float32, device=fast_agent.device)
    if obs_t.ndim != 2 or obs_t.shape[1] != fast_agent.obs_dim:
        raise ValueError('fast BC obs shape mismatch')
    if b_t.shape[0] != obs_t.shape[0] or x_t.shape[0] != obs_t.shape[0]:
        raise ValueError('fast BC label length mismatch')
    return obs_t, b_t, x_t


def fast_chase_bc_loss(fast_agent, obs_arr, b_arr, x_arr):
    _require_fast_input_bound(fast_agent)
    obs_t, b_t, x_t = _bc_tensors(fast_agent, obs_arr, b_arr, x_arr)
    logits, mu, log_std = fast_agent.policy(obs_t)
    switch_bce = F.binary_cross_entropy_with_logits(logits, b_t)
    mask = b_t > 0.5
    if mask.any():
        x_pred = torch.sigmoid(mu)
        active_mse = ((x_pred[mask] - x_t[mask]) ** 2).mean()
    else:
        active_mse = mu.sum() * 0.0
    loss = switch_bce + active_mse
    return loss, {
        'switch_bce': switch_bce, 'active_x_mse': active_mse,
        'active_count': int(mask.sum().item()),
        'all_off_batch': bool(not mask.any().item()),
        'top_endpoint_count': int(((x_t >= 1.0 - 1e-9) & mask).sum().item()),
    }


def fit_fast_chase_bc(fast_agent, obs_arr, b_arr, x_arr, epochs: int = 5,
                      lr: float = 5e-3, max_grad_norm: float = 0.5,
                      seed: int = 0):
    """Fixture-capable BC fitter (policy only; independent optimizer).

    The judge/caller is responsible for the no-experiment boundary: this
    function is for unit fixture tests unless a separate BC experiment is
    approved.  Endpoint x=1 is kept as a normalized-speed regression target;
    the 0/1 switch is trained by BCE (no logit on 0/1 target values).
    """
    if epochs < 0:
        raise ValueError('epochs must be non-negative')
    _require_fast_input_bound(fast_agent)
    # Fixture fitter must not advance slow/global RNG streams either.
    pre_rng = rng_state_digests(fast_agent)
    _torch_state = torch.get_rng_state()
    _np_state = np.random.get_state()
    _py_state = _random.getstate()
    try:
        torch.manual_seed(int(seed))
        obs_t, b_t, x_t = _bc_tensors(fast_agent, obs_arr, b_arr, x_arr)
        opt = torch.optim.Adam(fast_agent.policy.parameters(), lr=float(lr))
        last = None
        for _ in range(int(epochs)):
            loss, comps = fast_chase_bc_loss(fast_agent, obs_arr, b_arr, x_arr)
            if not torch.isfinite(loss):
                raise RuntimeError('fast BC non-finite loss')
            opt.zero_grad()
            loss.backward()
            grads = [p.grad for p in fast_agent.policy.parameters() if p.grad is not None]
            if any(not torch.isfinite(g).all() for g in grads):
                raise RuntimeError('fast BC non-finite gradient')
            torch.nn.utils.clip_grad_norm_(fast_agent.policy.parameters(), max_grad_norm)
            opt.step()
            last = {'loss': float(loss.item()),
                    'switch_bce': float(comps['switch_bce'].item()),
                    'active_x_mse': float(comps['active_x_mse'].item()),
                    'active_count': int(comps['active_count']),
                    'top_endpoint_count': int(comps['top_endpoint_count'])}
        result = last or {'loss': None,
                          'active_count': 0, 'top_endpoint_count': 0}
        result.update({
            'epochs': int(epochs),
            'loss_finite': bool(last is not None
                                and np.isfinite(last['loss'])),
            'gradients_finite': bool(epochs == 0 or last is not None),
        })
    finally:
        torch.set_rng_state(_torch_state)
        np.random.set_state(_np_state)
        _random.setstate(_py_state)
    post_rng = rng_state_digests(fast_agent)
    result.update({
        'pre_fit_rng_state': pre_rng,
        'post_fit_rng_state': post_rng,
        'rng_isolated': bool(pre_rng == post_rng),
    })
    return result


def split_fast_chase_time_blocks(obs_arr, b_arr, x_arr, *,
                                 num_followers: int = 2,
                                 raw_step_ids=None,
                                 block_steps: int = FAST_CHASE_BC_BLOCK_STEPS,
                                 train_fraction: float = FAST_CHASE_BC_TRAIN_FRACTION):
    """Fixed chronological train/holdout split by contiguous raw-step blocks.

    Rows are grouped by raw step with ``num_followers`` rows per step, so
    ``block_steps`` counts original raw steps (two follower columns make one
    raw step).  Repeated trajectories/groups crossing the train/holdout
    boundary are rejected explicitly until a group-aware split is approved.
    This is a fixture/draft helper, not an approved training-window split.
    """
    if int(num_followers) < 1:
        raise ValueError('num_followers must be >= 1')
    if int(block_steps) < 1:
        raise ValueError('block_steps must be >= 1')
    if not (0.0 < float(train_fraction) < 1.0):
        raise ValueError('train_fraction must be in (0, 1)')
    num_followers = int(num_followers)
    obs_a = np.asarray(obs_arr, dtype=np.float32)
    b_a = np.asarray(b_arr, dtype=np.int64).reshape(-1)
    x_a = np.asarray(x_arr, dtype=np.float64).reshape(-1)
    n = int(b_a.shape[0])
    if obs_a.ndim != 2 or obs_a.shape[0] != n or x_a.shape[0] != n:
        raise ValueError('fast BC split length mismatch')
    if n % num_followers != 0:
        raise ValueError(
            f'fast BC split row count {n} is not divisible by num_followers '
            f'{num_followers}; incomplete follower columns are unsupported')
    n_steps = n // num_followers
    raw_step_ids_arr = None
    if raw_step_ids is not None:
        ids = np.asarray(raw_step_ids).reshape(-1)
        if ids.size == n:
            # Per-row ids must be constant inside each raw-step follower group.
            per_step = []
            for s in range(n_steps):
                grp = ids[s * num_followers:(s + 1) * num_followers]
                if len(set(grp.tolist())) != 1:
                    raise ValueError(
                        'raw_step_ids must be constant across follower columns '
                        'of one raw step')
                per_step.append(grp[0])
            raw_step_ids_arr = np.asarray(per_step)
        elif ids.size == n_steps:
            raw_step_ids_arr = ids
        else:
            raise ValueError(
                f'raw_step_ids length {ids.size} must be {n} rows or {n_steps} steps')
        if len(set(raw_step_ids_arr.tolist())) != n_steps:
            raise ValueError(
                'duplicate raw_step_ids/repeated trajectory groups are unsupported')
    block_steps = int(block_steps)
    n_blocks = max(1, int(np.ceil(n_steps / block_steps))) if n_steps else 0
    if n_blocks <= 1:
        split_block = n_blocks
        holdout_start_step = n_steps
    else:
        split_block = max(1, min(n_blocks - 1,
                                 int(np.floor(n_blocks * float(train_fraction)))))
        holdout_start_step = min(n_steps, split_block * block_steps)
    train_stop_row = holdout_start_step * num_followers
    train_slice = slice(0, train_stop_row)
    holdout_slice = slice(train_stop_row, n)

    def _step_signature(step_idx):
        sl = slice(step_idx * num_followers, (step_idx + 1) * num_followers)
        return (obs_a[sl].tobytes(), b_a[sl].tobytes(), x_a[sl].tobytes())

    train_steps_range = range(0, holdout_start_step)
    holdout_steps_range = range(holdout_start_step, n_steps)
    train_sigs = {_step_signature(s) for s in train_steps_range}
    holdout_sigs = {_step_signature(s) for s in holdout_steps_range}
    if train_sigs & holdout_sigs:
        raise ValueError(
            'repeated trajectory/raw-step groups cross train/holdout split; '
            'duplicate groups are unsupported')
    if raw_step_ids_arr is not None:
        train_ids = set(raw_step_ids_arr[:holdout_start_step].tolist())
        holdout_ids = set(raw_step_ids_arr[holdout_start_step:].tolist())
        if train_ids & holdout_ids:
            raise ValueError(
                'repeated trajectory raw_step_ids cross train/holdout split; '
                'duplicate groups are unsupported')
    blocks = np.repeat(np.arange(n_steps, dtype=np.int64) // block_steps,
                       num_followers)

    def _counts(b, x, steps_count):
        active = b > 0
        return {
            'steps': int(steps_count),
            'rows': int(b.size),
            'active': int(active.sum()),
            'off': int((~active).sum()),
            'top_endpoint': int(((x >= 1.0 - 1e-9) & active).sum()),
        }

    return {
        'schema': FAST_CHASE_BC_SPLIT_SCHEMA,
        'num_followers': num_followers,
        'block_steps': block_steps,
        'raw_step_ids': raw_step_ids_arr,
        'n_blocks': int(n_blocks),
        'split_block': int(split_block),
        'train': {
            'obs': obs_a[train_slice], 'b': b_a[train_slice], 'x': x_a[train_slice],
            'row_indices': np.arange(n, dtype=np.int64)[train_slice],
            'step_indices': np.arange(holdout_start_step, dtype=np.int64),
            'block_ids': blocks[train_slice],
            'counts': _counts(b_a[train_slice], x_a[train_slice],
                              holdout_start_step),
        },
        'holdout': {
            'obs': obs_a[holdout_slice], 'b': b_a[holdout_slice], 'x': x_a[holdout_slice],
            'row_indices': np.arange(n, dtype=np.int64)[holdout_slice],
            'step_indices': np.arange(holdout_start_step, n_steps, dtype=np.int64),
            'block_ids': blocks[holdout_slice],
            'counts': _counts(b_a[holdout_slice], x_a[holdout_slice],
                              n_steps - holdout_start_step),
        },
    }


def fast_chase_bc_judge(fast_agent, obs_arr, b_arr, x_arr) -> dict:
    _require_fast_input_bound(fast_agent)
    with torch.no_grad():
        loss, comps = fast_chase_bc_loss(fast_agent, obs_arr, b_arr, x_arr)
        obs_t, b_t, x_t = _bc_tensors(fast_agent, obs_arr, b_arr, x_arr)
        logits, mu, _log_std = fast_agent.policy(obs_t)
        active_mask = np.asarray(b_arr, dtype=np.int64).reshape(-1) > 0
        x_np = np.asarray(x_arr, dtype=np.float64).reshape(-1)
        x_var = float(x_np[active_mask].var()) if active_mask.any() else 0.0
        b_np = np.asarray(b_arr, dtype=np.int64).reshape(-1)
        base_rate = float(b_np.mean()) if b_np.size else 0.0
        if base_rate <= 0.0 or base_rate >= 1.0:
            base_entropy = 0.0
        else:
            base_entropy = float(
                -(base_rate * np.log(base_rate)
                  + (1.0 - base_rate) * np.log(1.0 - base_rate)))
        finite = bool(torch.isfinite(loss).item())
        active_mse = float(comps['active_x_mse'].item())
        switch_bce = float(comps['switch_bce'].item())
        # Draft judge only; actual BC experiment criterion requires approval.
        # `draft_pass`, `proposed_gate.pass` and similar fields are fixtures /
        # draft cues only and must never be reported as an approved criterion.
        draft_pass = bool(finite and (
            comps['active_count'] == 0 or active_mse < max(x_var, 1e-12) + 1e-15))
        endpoint_generalization = (
            'untested' if int(comps['top_endpoint_count']) == 0 else 'tested')
        return {
            'finite': finite, 'loss': float(loss.item()),
            'switch_bce': switch_bce,
            'active_x_mse': active_mse,
            'active_count': int(comps['active_count']),
            'top_endpoint_count': int(comps['top_endpoint_count']),
            'all_off_batch': bool(comps['all_off_batch']),
            'x_label_var_active': x_var,
            'base_rate': base_rate,
            'base_rate_entropy': base_entropy,
            'switch_bce_beats_base_rate': bool(
                finite and switch_bce < base_entropy),
            'active_x_mse_beats_label_var': bool(
                finite and int(comps['active_count']) > 0
                and active_mse < max(x_var, 1e-12) + 1e-15),
            'endpoint_generalization': endpoint_generalization,
            'draft_pass': draft_pass,
            'draft_only': True,
            'approved': False,
            'criterion': 'finite loss and (no active labels or active_x_mse < label x variance); '
                         'draft only, not an approved training-window criterion',
        }


def fast_chase_bc_proposed_gate(fit: dict, train_judge: dict,
                                holdout_judge: dict, split_counts: dict,
                                total_top_endpoint: int = None) -> dict:
    """Draft-only holdout gate for F initialization usability (D2 pending).

    This mirrors the proposed checks in the design draft, but marks itself
    ``draft_only`` / ``approved=False``.  Missing holdout data fails closed;
    a holdout with zero top-endpoint labels is NOT an endpoint pass and is
    explicitly marked ``endpoint_generalization='untested'``.
    """
    fit = fit if isinstance(fit, dict) else {}
    train_judge = train_judge if isinstance(train_judge, dict) else {}
    holdout_judge = holdout_judge if isinstance(holdout_judge, dict) else {}
    split_counts = split_counts if isinstance(split_counts, dict) else {}
    train_counts = split_counts.get('train', {}) or {}
    holdout_counts = split_counts.get('holdout', {}) or {}
    holdout_rows = int(holdout_counts.get('rows', 0) or 0)
    train_rows = int(train_counts.get('rows', 0) or 0)
    pre = fit.get('pre_fit_rng_state')
    post = fit.get('post_fit_rng_state')
    rng_ok = bool(fit.get('rng_isolated') is True and pre is not None
                  and pre == post)
    fit_loss_ok = bool(fit.get('loss') is not None
                       and np.isfinite(float(fit.get('loss'))))
    fit_grad_ok = bool(fit.get('gradients_finite') is True)
    train_finite = bool(train_judge.get('finite') is True)
    holdout_present = bool(holdout_rows > 0 and bool(holdout_judge))
    holdout_finite = bool(holdout_judge.get('finite') is True)
    holdout_switch_ok = bool(
        holdout_finite
        and float(holdout_judge.get('switch_bce', float('inf')))
        < float(holdout_judge.get('base_rate_entropy', 0.0)))
    holdout_active_rows = int(holdout_judge.get('active_count', 0) or 0)
    holdout_active_ok = bool(
        holdout_finite and holdout_active_rows > 0
        and float(holdout_judge.get('active_x_mse', float('inf')))
        < max(float(holdout_judge.get('x_label_var_active', 0.0)),
              1e-12) + 1e-15)
    total_top = (int(total_top_endpoint)
                 if total_top_endpoint is not None
                 else int(train_counts.get('top_endpoint', 0) or 0)
                 + int(holdout_counts.get('top_endpoint', 0) or 0))
    top_observed = (int(train_counts.get('top_endpoint', 0) or 0)
                    + int(holdout_counts.get('top_endpoint', 0) or 0))
    endpoint_labels_retained = bool(total_top == top_observed)
    holdout_top = int(holdout_counts.get('top_endpoint', 0) or 0)
    endpoint_generalization = ('untested' if holdout_top == 0 else 'tested')
    checks = {
        'fit_loss_finite': fit_loss_ok,
        'fit_gradients_finite': fit_grad_ok,
        'fit_rng_isolated': rng_ok,
        'train_rows_present': bool(train_rows > 0),
        'train_judge_finite': train_finite,
        'holdout_present': holdout_present,
        'holdout_finite': holdout_finite,
        'holdout_switch_bce_below_base_rate_entropy': holdout_switch_ok,
        'holdout_active_x_mse_below_label_variance': holdout_active_ok,
        'endpoint_labels_retained': endpoint_labels_retained,
    }
    return {
        'kind': 'fast_chase_bc_proposed_gate',
        'draft_only': True,
        'approved': False,
        'pass': bool(all(checks.values())),
        'checks': checks,
        'endpoint_generalization': endpoint_generalization,
        'holdout_top_endpoint_count': holdout_top,
        'total_top_endpoint_count': total_top,
        'criterion': ('DRAFT ONLY (D2 pending owner/methodologist approval): finite train/'
                      'holdout loss; holdout switch BCE < base-rate entropy; holdout '
                      'active x MSE < active label variance; endpoint labels retained; '
                      'zero holdout endpoint samples -> endpoint generalization untested'),
    }
