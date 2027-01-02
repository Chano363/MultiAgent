"""E4 dual-rate F/R verification, audit, coverage and DRAFT judgment helpers.

Everything in this module is offline / protocol-level only.  No function here
runs ``env.step``, performs fitting, launches training or registers tasks.
Judgment outputs are explicitly ``DRAFT_ONLY_NOT_APPROVED``; fixture
``draft_pass`` fields or proposed thresholds are never an official criterion.
"""
import copy
import hashlib
import json
import math
import os
import re
import secrets
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import fcntl

import numpy as np
import torch

from src.algorithms.fast_chase_agent import (
    FAST_CHASE_OBS_FIELDS, FAST_CHASE_SCHEMA_VERSION,
    validate_fast_chase_input_std_metadata,
    validate_fast_chase_input_std_state,
)
from src.trainer.specs.fast_chase_spec import (
    compute_fast_chase_input_standardization,
)
from src.trainer import dual_rate_extension as _ext

DUAL_RATE_ARMS = ('F', 'R')
DUAL_RATE_PREFIX = 'dual_rate_e_pair_s2_'
DUAL_RATE_TAG_RE = r'dual_rate_e_pair_s2_\d{8}_\d{6}'
DUAL_RATE_EVAL_POINTS = ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20')
DUAL_RATE_UPDATE_POINTS = (5, 10, 15, 20)
DUAL_RATE_STAGE_ENV = 'DUAL_RATE_STAGE'
DUAL_RATE_ALLOWED_STAGES = ('', 'collect', 'fit', 'update')
DISPATCH_FILE = 'dispatch.json'
DISPATCH_ENV = 'DUAL_RATE_DISPATCH_TOKEN'
_DISPATCH_FIELDS = (
    'version', 'tag', 'kind', 'arm', 'stage', 'eval_point', 'ep',
    'checkpoint', 'token', 'created_epoch', 'created_at', 'coordinator_pid')
_DISPATCH_LAYERS = {}
SLOW_DECISION_INTERVAL = 10
FAST_V_MIN_MPS = 11.111
FAST_V_MAX_MPS = 20.833333333333332
_STAGE_ORDER = {'collect': 0, 'fit': 1, 'bc_eval': 2, 'full': 3}
_APPROVAL_STAGE_ALIASES = {
    'collect': 'collect', 'fit': 'fit', 'bc_eval': 'bc_eval',
    'full': 'full', 'update': 'full',
}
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


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class DualRateContractError(ValueError, RuntimeError):
    """Reject a dual-rate launch/entry before side effects."""


class DualRateStopError(RuntimeError):
    """STOP or cumulative-time limit blocks a launch/resume."""


class DualRateTimeoutError(DualRateStopError):
    """Cumulative wall-time cap exceeded."""


def _valid_commit(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{40}', value) is not None


def _actual_git_head(project_root):
    root = Path(project_root)
    try:
        res = subprocess.run(
            ['git', '-C', str(root), 'rev-parse', '--verify', 'HEAD'],
            capture_output=True, text=True, timeout=20)
    except Exception:
        return ''
    value = (res.stdout or '').strip().lower()
    return value if res.returncode == 0 and _valid_commit(value) else ''


def _frozen_git_paths_clean(project_root):
    root = Path(project_root)
    try:
        res = subprocess.run(
            ['git', '-C', str(root), 'status', '--porcelain=v1',
             '--untracked-files=normal', '--', 'src', 'scripts',
             'configs', 'run_training.py'],
            capture_output=True, text=True, timeout=30)
    except Exception:
        return False
    return res.returncode == 0 and not (res.stdout or '').strip()


def collect_runtime_version(project_root=None):
    """Collect actual Git HEAD, authoritative metadata.git_commit and cleanliness.

    This is the single source used by prepare/launch/entry checks.  It never
    writes or prioritizes a different metadata source; src.metadata.git_commit
    keeps its global priority (.git_commit first, then Git HEAD).
    """
    root = Path(project_root) if project_root is not None else Path(PROJECT_ROOT)
    root = root.resolve()
    actual = _actual_git_head(root)
    try:
        from src.metadata import git_commit as metadata_git_commit
        meta = str(metadata_git_commit(str(root)) or '').strip().lower()
    except Exception:
        meta = ''
    clean = bool(actual) and _frozen_git_paths_clean(root)
    return {
        'deployment_root': str(root),
        'git_commit': actual,
        'metadata_git_commit': meta,
        'frozen_source_clean': clean,
    }


def runtime_version_problem(info, expected_commit=None):
    """Return a concise problem string, or None when version evidence is valid."""
    if not isinstance(info, dict):
        return 'runtime version evidence missing'
    actual = str(info.get('git_commit') or '').strip().lower()
    meta = str(info.get('metadata_git_commit') or '').strip().lower()
    if not actual:
        return 'actual Git HEAD commit is empty'
    if not _valid_commit(actual):
        return f'actual Git HEAD commit invalid: {actual!r}'
    if not meta:
        return 'metadata.git_commit is empty'
    if meta != actual:
        return (f'metadata.git_commit={meta} does not match actual Git HEAD '
                f'{actual} (stale/wrong provenance stamp)')
    if info.get('frozen_source_clean') is False:
        return 'frozen runtime paths have uncommitted or untracked changes'
    if expected_commit is not None:
        exp = str(expected_commit or '').strip().lower()
        if not _valid_commit(exp):
            return f'approved commit missing/invalid: {expected_commit!r}'
        if exp != actual:
            return f'approved commit {exp} does not match actual Git HEAD {actual}'
    return None


def _normalize_stage_scope(value):
    if isinstance(value, str):
        key = value.strip().lower()
        if key in _APPROVAL_STAGE_ALIASES:
            return _APPROVAL_STAGE_ALIASES[key]
        raise DualRateContractError(f'invalid approved stop stage: {value!r}')
    raise DualRateContractError(f'invalid approved stop stage: {value!r}')


def _unique_approval_scalar(approval, keys, label):
    vals = []
    for key in keys:
        if key in approval and approval.get(key) is not None:
            vals.append((key, approval.get(key)))
    if not vals:
        return None
    canonical = []
    for key, val in vals:
        if isinstance(val, bool):
            raise DualRateContractError(f'{label} invalid boolean: {val!r}')
        if isinstance(val, (int, float)):
            canonical.append((key, float(val)))
        elif isinstance(val, str):
            text = val.strip()
            if not text:
                raise DualRateContractError(f'{label} is empty')
            canonical.append((key, text))
        else:
            raise DualRateContractError(f'{label} must be scalar, got {type(val).__name__}')
    first = canonical[0][1]
    for key, val in canonical[1:]:
        if isinstance(first, float) or isinstance(val, float):
            if not (isinstance(first, (int, float)) and isinstance(val, (int, float))
                    and math.isclose(float(first), float(val), rel_tol=0, abs_tol=1e-9)):
                raise DualRateContractError(f'contradictory {label} fields')
        elif str(first).lower() != str(val).lower():
            raise DualRateContractError(f'contradictory {label} fields')
    return first


def parse_launch_approval(root, approval):
    """Validate a launch approval artifact (tag/arms/commit/stage/cap).

    Fit-only permission never requires PPO criteria; full/update keeps the
    existing approval_status criteria gate in validate_stage_authorization.
    """
    root = Path(root)
    if not isinstance(approval, dict):
        raise DualRateContractError('owner_approval.json must be a JSON object')
    if approval.get('owner_approved') is not True:
        raise DualRateContractError('owner_approval.json owner_approved is not true')
    if approval.get('draft_only') is True:
        raise DualRateContractError('owner_approval.json is marked draft_only')
    status = approval.get('status')
    if status is not None and 'DRAFT' in str(status).upper():
        raise DualRateContractError('owner_approval.json status is DRAFT')
    tag = _unique_approval_scalar(approval, ('tag', 'run_tag'), 'approved tag')
    if not isinstance(tag, str) or tag != root.name:
        raise DualRateContractError(
            f'owner_approval.json tag mismatch: {tag!r} != {root.name!r}')
    arms = approval.get('arms')
    if (not isinstance(arms, list) or len(arms) != len(DUAL_RATE_ARMS)
            or [str(x) for x in arms] != list(DUAL_RATE_ARMS)):
        raise DualRateContractError(
            f'owner_approval.json arms must be exactly {list(DUAL_RATE_ARMS)}')
    commit = _unique_approval_scalar(
        approval, ('approved_commit', 'git_commit', 'commit', 'approved_git_commit'),
        'approved commit')
    if not isinstance(commit, str) or not _valid_commit(commit.lower()):
        raise DualRateContractError(
            f'owner_approval.json approved commit missing/invalid: {commit!r}')
    scalar_stages = []
    for key in ('stop_after', 'stage', 'approved_stage', 'approved_stop_after'):
        if key in approval and approval.get(key) is not None:
            val = approval[key]
            if isinstance(val, (list, tuple, dict)):
                raise DualRateContractError(
                    f'owner_approval.json {key} must be one scalar stage')
            scalar_stages.append(_normalize_stage_scope(val))
    if len(set(scalar_stages)) > 1:
        raise DualRateContractError(
            'owner_approval.json contradictory scalar stage fields')
    listed = None
    if 'approved_stages' in approval and approval.get('approved_stages') is not None:
        raw_list = approval['approved_stages']
        if not isinstance(raw_list, list) or not raw_list:
            raise DualRateContractError(
                'owner_approval.json approved_stages must be a non-empty list')
        listed = [_normalize_stage_scope(x) for x in raw_list]
    if scalar_stages:
        scalar_stage = scalar_stages[0]
        if listed is not None:
            listed_max = max(listed, key=lambda x: _STAGE_ORDER[x])
            if listed_max != scalar_stage:
                raise DualRateContractError(
                    'owner_approval.json scalar stage disagrees with approved_stages')
        approved_max = scalar_stage
    elif listed is not None:
        approved_max = max(listed, key=lambda x: _STAGE_ORDER[x])
    else:
        raise DualRateContractError(
            'owner_approval.json approved stage/stop_after missing')
    cap = _unique_approval_scalar(
        approval, ('wall_cap_hours', 'approved_wall_cap_hours', 'max_wall_hours'),
        'approved wall_cap_hours')
    cap_s = None
    if approval.get('wall_cap_s') is not None:
        sec = approval.get('wall_cap_s')
        if (isinstance(sec, bool) or not isinstance(sec, (int, float))
                or not math.isfinite(float(sec)) or float(sec) <= 0):
            raise DualRateContractError('owner_approval.json wall_cap_s invalid')
        cap_s = float(sec)
    if cap is None:
        if cap_s is None:
            raise DualRateContractError('owner_approval.json wall_cap_hours missing')
        cap = cap_s / 3600.0
    else:
        if isinstance(cap, str):
            try:
                cap = float(cap)
            except Exception as exc:
                raise DualRateContractError(
                    'owner_approval.json wall_cap_hours invalid') from exc
        if (isinstance(cap, bool) or not isinstance(cap, (int, float))
                or not math.isfinite(float(cap)) or float(cap) <= 0):
            raise DualRateContractError('owner_approval.json wall_cap_hours invalid')
        if cap_s is not None and not math.isclose(
                float(cap) * 3600.0, cap_s, rel_tol=0, abs_tol=1e-6):
            raise DualRateContractError(
                'owner_approval.json wall_cap_s disagrees with wall_cap_hours')
    if (isinstance(cap, bool) or not isinstance(cap, (int, float))
            or not math.isfinite(float(cap)) or float(cap) <= 0):
        raise DualRateContractError('owner_approval.json wall_cap_hours invalid')
    return {
        'tag': root.name,
        'arms': list(DUAL_RATE_ARMS),
        'approved_commit': commit.lower(),
        'approved_stop_after': approved_max,
        'wall_cap_hours': float(cap),
    }


def collected_input_hashes(root):
    """Hash frozen dual-rate inputs including speed metadata/preflight/entry/configs."""
    from src.trainer.reward_pilot import BASE, input_hashes as base_input_hashes
    import yaml
    project = Path(PROJECT_ROOT)
    root_abs = Path(root)
    if not root_abs.is_absolute():
        root_abs = (project / root_abs).resolve()
    old_cwd = os.getcwd()
    try:
        os.chdir(str(project))
        result = dict(base_input_hashes(root_abs))
        base_cfg = yaml.safe_load((project / BASE).read_text(encoding='utf-8'))
        speed_table = str((base_cfg.get('env_cfg') or {}).get('speed_ref_table') or '')
        if not speed_table:
            raise DualRateContractError('base config speed_ref_table missing')
        extra = [
            Path(speed_table).with_name('ref_speed_meta.json').as_posix(),
            'scripts/check_start_conditions.py',
            'scripts/check_env_cfg_effectiveness.py',
            'scripts/probes/collect_env_fingerprint.py',
            '.git_commit',
        ]
        for rel in extra:
            p = Path(rel)
            disk = p if p.is_absolute() else (project / p)
            if rel == '.git_commit' and not disk.is_file():
                continue
            if not disk.is_file():
                raise DualRateContractError(f'frozen runtime input missing: {rel}')
            result[p.as_posix()] = hashlib.sha256(disk.read_bytes()).hexdigest()
        return dict(sorted(result.items()))
    finally:
        os.chdir(old_cwd)


def validate_stage_authorization(root, requested_stage, *,
                                 require_prepared=True, require_inputs=True,
                                 runtime_info=None):
    """Validate version, frozen inputs, approval tag/arms/commit/stage/cap.

    Fit-only approval does not require PPO criteria.  Full/update keeps the
    existing criteria.json/absolute_gate approval check.
    """
    root = Path(root)
    if not root.is_absolute():
        root = (Path(PROJECT_ROOT) / root).resolve()
    if requested_stage == 'update':
        requested_stage = 'full'
    if requested_stage not in _STAGE_ORDER:
        raise DualRateContractError(
            f'unknown/unsupported dual-rate requested stage: {requested_stage!r}')
    info = runtime_info if runtime_info is not None else collect_runtime_version()
    problem = runtime_version_problem(info)
    if problem:
        raise DualRateContractError(f'runtime version check failed: {problem}')
    if str(info.get('deployment_root')) != str(Path(PROJECT_ROOT).resolve()):
        raise DualRateContractError(
            'runtime deployment root does not match this deployment')
    prepared = None
    if require_prepared:
        ppath = root / 'prepared.json'
        if not ppath.is_file():
            raise DualRateContractError('missing prepared.json; run prepare first')
        try:
            prepared = _read_json(ppath)
        except Exception as exc:
            raise DualRateContractError('invalid prepared.json') from exc
        if not isinstance(prepared, dict):
            raise DualRateContractError('prepared.json must be a JSON object')
        if prepared.get('tag') != root.name:
            raise DualRateContractError('prepared.json tag mismatch')
        prep_ver = prepared.get('runtime_version')
        if not isinstance(prep_ver, dict):
            raise DualRateContractError('prepared.json missing runtime_version')
        if (prep_ver.get('deployment_root') != info.get('deployment_root')
                or prep_ver.get('git_commit') != info.get('git_commit')
                or prep_ver.get('metadata_git_commit') != info.get('metadata_git_commit')):
            raise DualRateContractError(
                'prepared runtime version differs from current deployment version')
    if require_inputs:
        ipath = root / 'inputs.json'
        if not ipath.is_file():
            raise DualRateContractError('missing inputs.json; run prepare first')
        try:
            stored = _read_json(ipath)
        except Exception as exc:
            raise DualRateContractError('invalid inputs.json') from exc
        if not isinstance(stored, dict):
            raise DualRateContractError('inputs.json must be a JSON object')
        try:
            current = collected_input_hashes(root)
        except Exception as exc:
            raise DualRateContractError(f'frozen inputs unavailable: {exc}') from exc
        if stored != current:
            raise DualRateContractError('frozen pilot inputs changed since prepare')
    apath = root / 'owner_approval.json'
    if not apath.is_file():
        raise DualRateContractError('missing owner_approval.json')
    try:
        approval = _read_json(apath)
    except Exception as exc:
        raise DualRateContractError('invalid owner_approval.json') from exc
    parsed = parse_launch_approval(root, approval)
    if parsed['approved_commit'] != str(info.get('git_commit')).lower():
        raise DualRateContractError(
            'approved commit does not match current actual/metadata Git version')
    _ext.validate_approval_binding(root, approval)
    handoff_raw = approval.get('handoff')
    chain_raw = approval.get('chain_handoff')
    if _ext.is_extension_root(root) and (handoff_raw is not None or chain_raw is not None):
        raise DualRateContractError(
            'extension approval must not carry handoff/chain_handoff fields')
    handoff_info = None
    chain_info = None
    if handoff_raw is not None and chain_raw is not None:
        raise DualRateContractError(
            'owner_approval.json cannot contain both handoff and chain_handoff')
    if chain_raw is not None:
        if requested_stage not in ('bc_eval', 'full'):
            raise DualRateContractError(
                'chain target only supports bc_eval/full, refusing '
                f'{requested_stage!r}')
        if (root / 'handoff_verified.json').exists():
            raise DualRateContractError(
                'chain target must not contain old handoff_verified.json')
        from . import dual_rate_chain as _chain_mod
        chain_info = _chain_mod.validate_chain_handoff(
            root, chain_raw, approval=approval, parsed_approval=parsed,
            runtime_info=info, prepared=prepared)
    elif handoff_raw is not None:
        if requested_stage != 'bc_eval':
            raise DualRateContractError(
                'handoff target only authorizes bc_eval; refusing '
                f'{requested_stage!r}')
        raw_stages = []
        for key in ('stop_after', 'stage', 'approved_stage',
                    'approved_stop_after'):
            if key in approval and approval.get(key) is not None:
                raw_stages.append(_normalize_stage_scope(approval[key]))
        if approval.get('approved_stages') is not None:
            raw_list = approval['approved_stages']
            if not isinstance(raw_list, list) or not raw_list:
                raise DualRateContractError(
                    'owner_approval.json approved_stages invalid')
            raw_stages.extend(_normalize_stage_scope(x) for x in raw_list)
        if (not raw_stages
                or any(stage != 'bc_eval' for stage in raw_stages)
                or parsed['approved_stop_after'] != 'bc_eval'):
            raise DualRateContractError(
                'handoff target approval must authorize bc_eval only')
        handoff_info = validate_dual_handoff(
            root, handoff_raw, approval=approval, parsed_approval=parsed,
            runtime_info=info, prepared=prepared,
            target_stage_hours=parsed['wall_cap_hours'])
    elif (root / 'handoff_verified.json').exists():
        if chain_info is None:
            raise DualRateContractError(
                'handoff receipt present without handoff approval')
    if _STAGE_ORDER[requested_stage] > _STAGE_ORDER[parsed['approved_stop_after']]:
        raise DualRateContractError(
            f'requested stop_after={requested_stage!r} exceeds approved stage '
            f'{parsed["approved_stop_after"]!r}')
    if requested_stage == 'full':
        status = approval_status(root)
        if not status.get('ok'):
            raise DualRateContractError(
                'missing approval/criteria artifacts: '
                + '; '.join(status.get('problems') or []))
    return {
        'runtime_version': info,
        'prepared': prepared,
        'approval': parsed,
        'approved_commit': parsed['approved_commit'],
        'approved_stop_after': parsed['approved_stop_after'],
        'wall_cap_hours': parsed['wall_cap_hours'],
        'requested_stage': requested_stage,
        'handoff': handoff_info,
        'chain_handoff': chain_info,
    }


def validate_anchor_authorization(anchor, auth):
    """Resume may not reset the anchor, extend time, or expand permission."""
    if not isinstance(anchor, dict):
        raise DualRateContractError('launch_anchor.json must be a JSON object')
    if anchor.get('tag') != auth['approval']['tag']:
        raise DualRateContractError('launch_anchor.json tag mismatch')
    if anchor.get('approved_commit') != auth['approved_commit']:
        raise DualRateContractError(
            'launch_anchor approved commit differs from current approval/version')
    if anchor.get('approved_stop_after') != auth['approved_stop_after']:
        raise DualRateContractError(
            'refusing resume with changed/expanded approved stage')
    created_epoch = anchor.get('created_epoch')
    if (isinstance(created_epoch, bool)
            or not isinstance(created_epoch, (int, float))
            or not math.isfinite(float(created_epoch))
            or float(created_epoch) <= 0):
        raise DualRateContractError('launch_anchor created_epoch invalid')
    created_at = anchor.get('created_at')
    if created_at is not None:
        try:
            from datetime import datetime as _dt
            parsed = _dt.fromisoformat(str(created_at))
            if not math.isclose(parsed.timestamp(), float(created_epoch),
                                rel_tol=0, abs_tol=1.0):
                raise ValueError('created_at epoch mismatch')
        except Exception as exc:
            raise DualRateContractError(
                'launch_anchor created_at/created_epoch inconsistent') from exc
    if (not isinstance(anchor.get('wall_cap_hours'), (int, float))
            or isinstance(anchor.get('wall_cap_hours'), bool)
            or not math.isclose(float(anchor.get('wall_cap_hours')),
                                float(auth['wall_cap_hours']),
                                rel_tol=0, abs_tol=1e-9)):
        raise DualRateContractError(
            'refusing resume with changed/expanded wall-time cap')
    cap_s = anchor.get('wall_cap_s')
    if not isinstance(cap_s, (int, float)) or isinstance(cap_s, bool) or \
            not math.isclose(
                float(cap_s), float(auth['wall_cap_hours']) * 3600.0,
                rel_tol=0, abs_tol=1e-6):
        raise DualRateContractError('launch_anchor wall_cap_s inconsistent with approval')
    if anchor.get('deployment_root') != auth['runtime_version'].get('deployment_root'):
        raise DualRateContractError('launch_anchor deployment root mismatch')
    if list(anchor.get('arms') or []) != list(DUAL_RATE_ARMS):
        raise DualRateContractError('launch_anchor arms mismatch')
    handoff_info = auth.get('handoff')
    anchor_handoff = anchor.get('handoff')
    chain_info = auth.get('chain_handoff')
    anchor_chain = anchor.get('chain_handoff')
    if chain_info is not None:
        if anchor_handoff is not None:
            raise DualRateContractError(
                'launch_anchor has old handoff fields under chain approval')
        if not isinstance(anchor_chain, dict):
            raise DualRateContractError(
                'launch_anchor missing chain_handoff fields')
        from . import dual_rate_chain as _chain_mod
        timing = _chain_mod.chain_timing(chain_info, anchor=anchor)
        expected = _chain_mod.chain_anchor_payload(chain_info, timing)
        if not _chain_mod.chain_anchor_equal(anchor_chain, expected):
            raise DualRateContractError(
                'launch_anchor chain_handoff fields differ from approved source/timing')
        return True
    if anchor_chain is not None:
        raise DualRateContractError(
            'launch_anchor chain_handoff fields present without chain approval')
    if handoff_info is None:
        if anchor_handoff is not None:
            raise DualRateContractError(
                'launch_anchor handoff fields present without handoff approval')
        return True
    if not isinstance(anchor_handoff, dict):
        raise DualRateContractError('launch_anchor missing handoff fields')
    timing = handoff_effective_timing(handoff_info, anchor=anchor)
    expected = handoff_anchor_payload(handoff_info, timing)
    if not _handoff_anchor_equal(anchor_handoff, expected):
        raise DualRateContractError(
            'launch_anchor handoff fields differ from approved source/timing')
    return True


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
    arm_dir = Path(arm_dir)
    if _ext.is_extension_root(arm_dir.parent):
        try:
            _ext.validate_extension_resume_config(cfg, arm_dir)
            return None
        except Exception as exc:
            return str(exc)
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


def _abs_project_path(path):
    p = Path(path)
    return p.resolve() if p.is_absolute() else (PROJECT_ROOT / p).resolve()


def _looks_dual_cfg(cfg):
    root = Path(cfg.checkpoint_dir).parent
    arm = Path(cfg.checkpoint_dir).name
    env_cfg = getattr(cfg, 'env_cfg', {}) or {}
    return (
        root.name.startswith(DUAL_RATE_PREFIX)
        or arm in DUAL_RATE_ARMS
        or 'follower_chase_fast_policy' in env_cfg
        or 'follower_chase_fast_supply' in env_cfg
        or bool(env_cfg.get('follower_chase_fast_policy')))


def _is_dual_pair_context(cfg):
    """Evaluation/collector guard scope: dual pair tag/root or F/R arm only."""
    if bool(getattr(cfg, 'probe_online_diag', False)):
        return False
    root = Path(cfg.checkpoint_dir).parent
    arm = Path(cfg.checkpoint_dir).name
    return root.name.startswith(DUAL_RATE_PREFIX) or arm in DUAL_RATE_ARMS


def validate_dual_config_contract(cfg):
    """Shared frozen F/R design contract used by training and eval entries."""
    root = Path(cfg.checkpoint_dir).parent
    arm = Path(cfg.checkpoint_dir).name
    env_cfg = getattr(cfg, 'env_cfg', {}) or {}
    if not re.fullmatch(DUAL_RATE_TAG_RE, root.name):
        raise ValueError(
            'dual-rate configuration requires dual_rate_e_pair_s2_<timestamp> '
            'pair root and frozen arm directories')
    if _ext.is_extension_root(root):
        try:
            _ext.validate_manifest_shape(root)
        except Exception as exc:
            raise DualRateContractError(f'extension manifest invalid: {exc}') from exc
    if _ext.is_extension_root(root):
        if _chain_has_extension_profile := bool(
                (root / 'chain_verified.json').exists()
                or (root / 'handoff_verified.json').exists()):
            raise DualRateContractError(
                'extension target must not contain chain/handoff verification receipts')
        if int(getattr(cfg, 'episodes', 0) or 0) != _ext.TARGET_EPISODE:
            raise DualRateContractError(
                'extension target requires episodes=40')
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
    return root, arm


def _strict_json_equal(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return (left.keys() == right.keys()
                and all(_strict_json_equal(left[k], right[k]) for k in left))
    if isinstance(left, (list, tuple)):
        return (len(left) == len(right)
                and all(_strict_json_equal(a, b)
                        for a, b in zip(left, right)))
    return left == right


def validate_pair_marker(root, group=None, *, require=True):
    """Existing bc_pair_verified.json must equal the recomputed full group."""
    root = Path(root)
    if group is None:
        group = verify_dual_rate_bc_group(root)
    marker = root / 'bc_pair_verified.json'
    if not marker.is_file():
        if require:
            raise RuntimeError(
                'missing bc_pair_verified.json before evaluation/update')
        return None
    try:
        old = _read_json(marker)
    except Exception as exc:
        raise RuntimeError('invalid bc_pair_verified.json') from exc
    if not isinstance(old, dict) or not _strict_json_equal(old, group):
        raise RuntimeError(
            'bc_pair_verified.json does not match recomputed full BC group; '
            'refusing success marker/continuation')
    return old


HANDOFF_RECEIPT_SCHEMA = 'dual_rate_bc_handoff_receipt_v1'
HANDOFF_WAIT_POLICIES = ('counted', 'excluded_authorized_review')
_HANDOFF_APPROVAL_FIELDS = frozenset({
    'source_tag', 'source_commit', 'source_inputs_sha256',
    'target_inputs_sha256', 'source_stop_sha256', 'source_anchor_sha256',
    'source_stop_epoch', 'artifact_digests', 'cumulative_total_hours',
    'inter_stage_wait_policy',
})
_HANDOFF_RECEIPT_FIELDS = frozenset({
    'schema', 'target_tag', 'source_tag', 'source_commit',
    'source_inputs_sha256', 'target_inputs_sha256',
    'source_stop_sha256', 'source_anchor_sha256', 'artifact_digests',
    'bc_group', 'created_at',
})
_HANDOFF_MACHINE_KEYS = ('hostname', 'machine', 'platform',
                         'executable', 'python')


def canonical_json_sha256(payload):
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                     separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def handoff_artifact_names(arm):
    if arm not in DUAL_RATE_ARMS:
        raise ValueError(f'unknown dual-rate arm: {arm}')
    base = FAST_REQUIRED_ARTIFACTS if arm == 'F' else SLOW_REQUIRED_ARTIFACTS
    return tuple(sorted(set(base) | {
        'bc_warmstart.pt', 'bc_warmstart_judge.json'}))


def _require_hash_hex(value, label):
    if not isinstance(value, str) or re.fullmatch(
            r'[0-9a-fA-F]{64}', value.strip()) is None:
        raise DualRateContractError(f'{label} must be a 64-hex sha256')
    return value.strip().lower()


def _require_finite_number(value, label, *, positive=False,
                           allow_zero=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DualRateContractError(f'{label} must be a finite number')
    number = float(value)
    if not math.isfinite(number):
        raise DualRateContractError(f'{label} must be a finite number')
    if positive and number <= 0:
        raise DualRateContractError(f'{label} must be positive')
    if not allow_zero and number == 0:
        raise DualRateContractError(f'{label} must be non-zero')
    return number


def _iso_utc_epoch(value, label):
    if not isinstance(value, str) or not value.strip():
        raise DualRateContractError(f'{label} missing/invalid ISO timestamp')
    try:
        from datetime import datetime as _dt
        parsed = _dt.fromisoformat(value.strip())
    except Exception as exc:
        raise DualRateContractError(f'{label} invalid ISO timestamp') from exc
    if parsed.tzinfo is None:
        raise DualRateContractError(f'{label} timezone missing')
    epoch = parsed.timestamp()
    if not math.isfinite(epoch) or epoch <= 0:
        raise DualRateContractError(f'{label} epoch invalid')
    return float(epoch)


_ELAPSED_KEYS = {
    'tag', 'anchor_created_epoch', 'now_epoch', 'elapsed_s', 'cap_s',
    'exceeded', 'source',
}
_ELAPSED_SOURCE = 'computed from immutable launch_anchor.json (never reset)'


def _anchor_effective_cap(anchor):
    if not isinstance(anchor, dict):
        raise DualRateContractError('launch_anchor must be a JSON object')
    cap = _require_finite_number(
        anchor.get('wall_cap_s', 12 * 3600.0), 'launch_anchor wall_cap_s',
        positive=True)
    if anchor.get('handoff') is not None and anchor.get('chain_handoff') is not None:
        raise DualRateContractError(
            'launch_anchor cannot contain both handoff and chain_handoff')
    if anchor.get('handoff') is not None:
        handoff = anchor.get('handoff')
        if not isinstance(handoff, dict):
            raise DualRateContractError('launch_anchor handoff field invalid')
        eff = _require_finite_number(
            handoff.get('effective_wall_cap_s'),
            'launch_anchor handoff effective wall cap', positive=True)
        if eff > cap + 1e-6:
            raise DualRateContractError(
                'launch_anchor handoff effective cap exceeds stage cap')
        cap = eff
    if anchor.get('chain_handoff') is not None:
        chain = anchor.get('chain_handoff')
        if not isinstance(chain, dict):
            raise DualRateContractError('launch_anchor chain_handoff field invalid')
        eff = _require_finite_number(
            chain.get('effective_wall_cap_s'),
            'launch_anchor chain effective wall cap', positive=True)
        if eff > cap + 1e-6:
            raise DualRateContractError(
                'launch_anchor chain effective cap exceeds stage cap')
        cap = eff
    return float(cap)


def _read_elapsed_cumulative(root, *, anchor_created_epoch, cap_s, tag=None,
                             require=False):
    root = Path(root)
    path = root / 'elapsed_cumulative.json'
    if not path.exists() and not path.is_symlink():
        if require:
            raise DualRateContractError(
                'missing elapsed_cumulative.json timing evidence')
        return None
    if path.is_symlink() or not path.is_file():
        raise DualRateContractError(
            'elapsed_cumulative.json must be a regular file (no symlink)')
    try:
        data = _read_json(path)
    except Exception as exc:
        raise DualRateContractError(
            'invalid elapsed_cumulative.json') from exc
    if not isinstance(data, dict) or set(data.keys()) != _ELAPSED_KEYS:
        raise DualRateContractError(
            'elapsed_cumulative.json fields incomplete/extra')
    if tag is not None and data.get('tag') != tag:
        raise DualRateContractError('elapsed_cumulative.json tag mismatch')
    anchor_ep = _require_finite_number(
        anchor_created_epoch, 'elapsed anchor_created_epoch', positive=True)
    saved_anchor = _require_finite_number(
        data.get('anchor_created_epoch'),
        'elapsed_cumulative anchor_created_epoch', positive=True)
    if not math.isclose(saved_anchor, anchor_ep, rel_tol=0, abs_tol=1e-3):
        raise DualRateContractError(
            'elapsed_cumulative.json anchor_created_epoch differs from anchor')
    now_ep = _require_finite_number(
        data.get('now_epoch'), 'elapsed_cumulative now_epoch', positive=True)
    elapsed_s = _require_finite_number(
        data.get('elapsed_s'), 'elapsed_cumulative elapsed_s')
    if elapsed_s < 0:
        raise DualRateContractError(
            'elapsed_cumulative.json elapsed_s must be non-negative')
    saved_cap = _require_finite_number(
        data.get('cap_s'), 'elapsed_cumulative cap_s', positive=True)
    expected_cap = _require_finite_number(cap_s, 'expected wall cap',
                                          positive=True)
    if not math.isclose(saved_cap, expected_cap, rel_tol=0, abs_tol=1e-3):
        raise DualRateContractError(
            'elapsed_cumulative.json cap_s differs from effective cap')
    if now_ep + 1e-3 < anchor_ep:
        raise DualRateContractError(
            'elapsed_cumulative.json now_epoch precedes launch anchor')
    expected_elapsed = max(0.0, now_ep - anchor_ep)
    if not math.isclose(elapsed_s, expected_elapsed, rel_tol=0, abs_tol=1e-3):
        raise DualRateContractError(
            'elapsed_cumulative.json elapsed_s/now_epoch inconsistent')
    exceeded = data.get('exceeded')
    if not isinstance(exceeded, bool):
        raise DualRateContractError(
            'elapsed_cumulative.json exceeded must be boolean')
    if exceeded != (elapsed_s >= saved_cap):
        raise DualRateContractError(
            'elapsed_cumulative.json exceeded/cap inconsistent')
    if data.get('source') != _ELAPSED_SOURCE:
        raise DualRateContractError(
            'elapsed_cumulative.json source provenance invalid')
    return data


@contextmanager
def timing_ledger_lock(root, *, exclusive=False):
    """Cross-process lock serializing the cumulative timing ledger.

    ``launch_anchor.json`` is immutable and never atomically replaced, so its
    inode is a stable advisory-lock anchor for all processes sharing one tag.
    Locking does not modify the anchor bytes or add artifacts to the tag root.
    """
    anchor_path = Path(root) / 'launch_anchor.json'
    if anchor_path.is_symlink() or not anchor_path.is_file():
        raise DualRateContractError(
            'missing/alias launch_anchor.json for timing ledger lock')
    fd = os.open(str(anchor_path), os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _validate_elapsed_continuity_locked(root, anchor, now):
    """Read-only monotonic timing check; caller must hold timing_ledger_lock."""
    root = Path(root)
    created = _require_finite_number(
        anchor.get('created_epoch'), 'launch_anchor created_epoch',
        positive=True)
    now_f = _require_finite_number(now, 'clock value', positive=True)
    if now_f + 1e-6 < created:
        raise DualRateContractError(
            'clock is earlier than launch_anchor created_epoch; '
            'refusing time rollback')
    cap = _anchor_effective_cap(anchor)
    prior = _read_elapsed_cumulative(
        root, anchor_created_epoch=created, cap_s=cap, tag=root.name,
        require=False)
    if prior is None:
        return None
    if prior['exceeded'] or float(prior['elapsed_s']) >= cap:
        raise DualRateContractError(
            'elapsed_cumulative.json already records reached/exceeded wall cap; '
            'refusing continuation')
    tol = 1e-3
    current_elapsed = max(0.0, now_f - created)
    if (now_f + tol < float(prior['now_epoch'])
            or current_elapsed + tol < float(prior['elapsed_s'])):
        raise DualRateContractError(
            'cumulative elapsed rollback rejected: recorded '
            f'{float(prior["elapsed_s"]):.3f}s > current '
            f'{current_elapsed:.3f}s')
    return prior


def validate_elapsed_continuity(root, anchor, now):
    """Read-only monotonic timing check against persisted elapsed evidence.

    A clock later than launch_anchor.created_epoch is not enough: recorded
    cumulative elapsed must never move backwards or reopen an exceeded cap.
    Production callers sample the clock inside ``timing_ledger_guard``;
    this public wrapper also takes the shared ledger lock for direct callers.
    """
    with timing_ledger_lock(root, exclusive=False):
        return _validate_elapsed_continuity_locked(root, anchor, now)


def timing_ledger_guard(root, clock=None):
    """Atomically (against writers) sample time and validate the ledger.

    The clock is sampled while holding the shared timing lock, so another
    process cannot write a newer elapsed watermark between clock sampling and
    ledger reading. Genuine clock rollback still fails the continuity check.
    """
    with timing_ledger_lock(root, exclusive=False):
        anchor, elapsed, cap, now = _anchor_and_elapsed(root, clock)
        _validate_elapsed_continuity_locked(root, anchor, now)
        return anchor, elapsed, cap, now


def validate_bc_arm_marker(root, arm):
    """Validate one existing fit arm marker and all its file hashes."""
    root = Path(root)
    if arm not in DUAL_RATE_ARMS:
        raise DualRateContractError(f'unknown dual-rate arm: {arm!r}')
    marker_name = f'arm_bc_verified.{arm}.json'
    marker = root / marker_name
    if not marker.is_file() or marker.is_symlink():
        raise DualRateContractError(f'missing BC arm marker: {marker_name}')
    try:
        data = _read_json(marker)
    except Exception as exc:
        raise DualRateContractError(
            f'invalid BC arm marker: {marker_name}') from exc
    if (not isinstance(data, dict)
            or set(data.keys()) != {'arm', 'stage', 'at', 'files'}):
        raise DualRateContractError(
            f'BC arm marker fields incomplete/extra: {marker_name}')
    if data.get('arm') != arm or data.get('stage') != 'fit':
        raise DualRateContractError(
            f'BC arm marker arm/stage mismatch: {marker_name}')
    files = data.get('files')
    expected = set(handoff_artifact_names(arm))
    if not isinstance(files, dict) or set(files.keys()) != expected:
        raise DualRateContractError(
            f'BC arm marker files incomplete/extra: {marker_name}')
    if not isinstance(data.get('at'), str) or not data['at'].strip():
        raise DualRateContractError(f'BC arm marker time missing: {marker_name}')
    for name, digest in files.items():
        path = root / arm / name
        if not path.is_file() or path.is_symlink():
            raise DualRateContractError(
                f'BC arm marker file missing: {marker_name}:{name}')
        if _sha256_file(path) != str(digest).lower():
            raise DualRateContractError(
                f'BC arm marker file hash mismatch: {marker_name}:{name}')
    return data


def _handoff_machine_fingerprint(root, label):
    path = Path(root) / 'fingerprint.json'
    if not path.is_file() or path.is_symlink():
        raise DualRateContractError(
            f'handoff {label} fingerprint.json missing (real preflight required)')
    try:
        data = _read_json(path)
    except Exception as exc:
        raise DualRateContractError(
            f'handoff {label} fingerprint.json invalid') from exc
    if not isinstance(data, dict):
        raise DualRateContractError(
            f'handoff {label} fingerprint.json must be a JSON object')
    identity = {}
    for key in _HANDOFF_MACHINE_KEYS:
        val = data.get(key)
        if not isinstance(val, str) or not val.strip():
            raise DualRateContractError(
                f'handoff {label} fingerprint missing {key}')
        identity[key] = val
    # Compare every collected environment field except per-run metadata;
    # the two preflights must describe the same machine and deployment runtime.
    comparable = {k: v for k, v in data.items()
                  if k not in ('collected_at', 'label')}
    return comparable, identity


def validate_handoff_config_pair(source_root, target_root):
    """Validate both roots' frozen configs, tag-derived diffs, machine/env."""
    import yaml
    from src.trainer.config_schema import parse_experiment_yaml
    from src.trainer.reward_pilot import validate_config
    source = Path(source_root)
    target = Path(target_root)
    for raw, label in ((source, 'source'), (target, 'target')):
        if raw.is_symlink():
            raise DualRateContractError(
                f'handoff {label} root must not be a symlink alias')
        if not raw.is_dir():
            raise DualRateContractError(
                f'handoff {label} root missing: {raw}')
    source_abs = source.resolve()
    target_abs = target.resolve()
    if (source_abs == target_abs or source_abs in target_abs.parents
            or target_abs in source_abs.parents):
        raise DualRateContractError(
            'handoff source/target roots must be distinct and non-nested')
    if is_synthetic_acceptance_dir(source) != is_synthetic_acceptance_dir(target):
        raise DualRateContractError(
            'handoff source/target synthetic acceptance markers disagree')
    preps = {}
    for raw, label in ((source, 'source'), (target, 'target')):
        ppath = raw / 'prepared.json'
        if not ppath.is_file() or ppath.is_symlink():
            raise DualRateContractError(
                f'handoff {label} prepared.json missing')
        try:
            prepared = _read_json(ppath)
        except Exception as exc:
            raise DualRateContractError(
                f'handoff {label} prepared.json invalid') from exc
        if not isinstance(prepared, dict) or prepared.get('tag') != raw.name:
            raise DualRateContractError(
                f'handoff {label} prepared.json tag mismatch')
        preps[label] = prepared
    if not _strict_json_equal(preps['source'].get('runtime_version'),
                              preps['target'].get('runtime_version')):
        raise DualRateContractError(
            'handoff source/target prepared runtime_version mismatch')
    source_fp, source_identity = _handoff_machine_fingerprint(source, 'source')
    target_fp, target_identity = _handoff_machine_fingerprint(target, 'target')
    if not _strict_json_equal(source_fp, target_fp):
        mismatch = sorted(
            key for key in set(source_fp) | set(target_fp)
            if key not in source_fp or key not in target_fp
            or source_fp.get(key) != target_fp.get(key))
        raise DualRateContractError(
            'handoff source/target machine/environment fingerprint mismatch: '
            + ', '.join(mismatch[:8]))
    raw_docs = {}
    for raw, label in ((source, 'source'), (target, 'target')):
        for arm in DUAL_RATE_ARMS:
            arm_dir = raw / arm
            if arm_dir.is_symlink() or not arm_dir.is_dir():
                raise DualRateContractError(
                    f'handoff {label} {arm} arm directory missing/alias')
            cfg_path = arm_dir / 'experiment.yaml'
            if cfg_path.is_symlink() or not cfg_path.is_file():
                raise DualRateContractError(
                    f'handoff {label} {arm} experiment.yaml missing/alias')
            try:
                cfg = parse_experiment_yaml(cfg_path)
                validate_dual_config_contract(cfg)
                validate_config(cfg)
                raw_doc = yaml.safe_load(cfg_path.read_text(encoding='utf-8'))
            except Exception as exc:
                raise DualRateContractError(
                    f'handoff {label} {arm} frozen config invalid: {exc}') from exc
            expected = {
                'checkpoint_dir': arm_dir.resolve(),
                'results_dir': (arm_dir / 'results').resolve(),
                'figures_dir': (arm_dir / 'figures').resolve(),
            }
            for key, want in expected.items():
                val = getattr(cfg, key, None)
                if val is None or _abs_project_path(val) != want:
                    raise DualRateContractError(
                        f'handoff {label} {arm} directory alias/mismatch: {key}')
            if not isinstance(raw_doc, dict):
                raise DualRateContractError(
                    f'handoff {label} {arm} YAML must be an object')
            if raw_doc.get('name') != f'{raw.name}_{arm}':
                raise DualRateContractError(
                    f'handoff {label} {arm} tag-derived name mismatch')
            raw_docs[(label, arm)] = raw_doc
    for arm in DUAL_RATE_ARMS:
        left = dict(raw_docs[('source', arm)])
        right = dict(raw_docs[('target', arm)])
        left.pop('name', None)
        right.pop('name', None)
        left.pop('dirs', None)
        right.pop('dirs', None)
        if not _strict_json_equal(left, right):
            raise DualRateContractError(
                f'handoff configs differ beyond tag-derived name/dirs: {arm}')
    return {
        'source_root': source_abs, 'target_root': target_abs,
        'machine_identity': source_identity,
        'config_arms_compared': list(DUAL_RATE_ARMS),
    }


def _validate_handoff_source_traces(source_root):
    source = Path(source_root)
    if _coordinator_lock_held(source):
        raise DualRateContractError(
            'handoff source coordinator lock is active; source not stopped')
    forbidden_files = (
        'STOP', 'FAILED', 'FINISHED', 'INTERRUPTED', 'dispatch.json',
        'update_stage_gate.json', 'summary.json', 'verification.json',
        'paired_summary.json', 'draft_judgment.json', 'handoff_verified.json',
    )
    for name in forbidden_files:
        if (source / name).exists():
            raise DualRateContractError(
                f'handoff source has terminal/active trace: {name}')
    stops = sorted(p.name for p in source.glob('STOPPED_AFTER_*'))
    if stops != ['STOPPED_AFTER_fit']:
        raise DualRateContractError(
            f'handoff source must stop only after fit, got stops={stops}')
    for marker in ('started', 'launched'):
        if not (source / marker).is_file():
            raise DualRateContractError(
                f'handoff source missing launch receipt marker: {marker}')
    if list(source.glob('dispatch_claim.*')):
        raise DualRateContractError(
            'handoff source has residual dispatch claim files')
    for pattern in ('eval_verified.*', 'bc_evaluated.*',
                    'arm_update_verified.*', 'arm_collect_done.*'):
        if list(source.glob(pattern)):
            raise DualRateContractError(
                f'handoff source has later-stage marker: {pattern}')
    for arm in DUAL_RATE_ARMS:
        arm_dir = source / arm
        if (arm_dir / 'eval').exists():
            raise DualRateContractError(
                f'handoff source {arm} has evaluation traces')
        if list(arm_dir.glob('mappo_fleet_*.pt')):
            raise DualRateContractError(
                f'handoff source {arm} has update checkpoints')
        results = arm_dir / 'results'
        if results.is_symlink():
            raise DualRateContractError(
                f'handoff source {arm} results directory is an alias')
        if results.is_dir():
            traces = sorted(
                p.relative_to(results).as_posix()
                for p in results.rglob('*') if p.is_file()
                and (p.name.startswith(('train_history_', 'train_reward_terms_',
                                         'long_eval_'))
                     or p.name == 'formation_initial_states.jsonl'))
            if traces:
                raise DualRateContractError(
                    f'handoff source {arm} has update history traces: '
                    f'{traces[:6]}')


def validate_dual_handoff(root, handoff, *, approval, parsed_approval,
                          runtime_info=None, prepared=None,
                          target_stage_hours=None):
    """Read-only validation of target handoff approval and fit-stop source."""
    root = Path(root)
    if not isinstance(handoff, dict):
        raise DualRateContractError('owner_approval.json handoff must be object')
    if set(handoff.keys()) != _HANDOFF_APPROVAL_FIELDS:
        missing = sorted(_HANDOFF_APPROVAL_FIELDS - set(handoff.keys()))
        extra = sorted(set(handoff.keys()) - _HANDOFF_APPROVAL_FIELDS)
        raise DualRateContractError(
            f'owner_approval.json handoff fields missing/extra: '
            f'missing={missing} extra={extra}')
    source_tag = handoff.get('source_tag')
    if (not isinstance(source_tag, str)
            or re.fullmatch(DUAL_RATE_TAG_RE, source_tag) is None):
        raise DualRateContractError('handoff source_tag invalid')
    if source_tag == root.name:
        raise DualRateContractError(
            'handoff source_tag must differ from target tag')
    source_root = root.parent / source_tag
    if source_root.is_symlink() or not source_root.is_dir():
        raise DualRateContractError('handoff source root missing/alias')
    info = runtime_info if runtime_info is not None else collect_runtime_version()
    problem = runtime_version_problem(info)
    if problem:
        raise DualRateContractError(
            f'handoff target runtime version check failed: {problem}')
    source_commit_raw = handoff.get('source_commit')
    if (not isinstance(source_commit_raw, str)
            or re.fullmatch(r'[0-9a-fA-F]{40}', source_commit_raw.strip())
            is None):
        raise DualRateContractError('handoff source_commit invalid commit')
    source_commit = source_commit_raw.strip().lower()
    approved_commit = parsed_approval['approved_commit']
    if source_commit != approved_commit:
        raise DualRateContractError(
            'handoff source_commit differs from approved target commit')
    if source_commit != str(info.get('git_commit')).lower():
        raise DualRateContractError(
            'handoff source_commit differs from actual deployment commit')
    cfg_info = validate_handoff_config_pair(source_root, root)
    try:
        source_auth = validate_stage_authorization(source_root, 'fit')
    except DualRateTimeoutError:
        raise
    except Exception as exc:
        raise DualRateContractError(
            f'handoff source authorization rejected: {exc}') from exc
    source_approval_raw = _read_json(source_root / 'owner_approval.json')
    if isinstance(source_approval_raw, dict) and 'handoff' in source_approval_raw:
        raise DualRateContractError('handoff source must be an original fit stop')
    if source_auth['approval']['approved_stop_after'] != 'fit':
        raise DualRateContractError(
            'handoff source approval must authorize fit only')
    _validate_handoff_source_traces(source_root)
    gate_path = source_root / 'gate.ok'
    if gate_path.is_symlink() or not gate_path.is_file():
        raise DualRateContractError(
            'handoff source gate.ok missing (real preflight required)')
    anchor_path = source_root / 'launch_anchor.json'
    if not anchor_path.is_file() or anchor_path.is_symlink():
        raise DualRateContractError('handoff source launch_anchor.json missing')
    try:
        source_anchor = _read_json(anchor_path)
    except Exception as exc:
        raise DualRateContractError(
            'handoff source launch_anchor.json invalid') from exc
    validate_anchor_authorization(source_anchor, source_auth)
    if source_anchor.get('approved_stop_after') != 'fit':
        raise DualRateContractError(
            'handoff source launch_anchor must stop after fit only')
    stop_path = source_root / 'stage_stop.json'
    if not stop_path.is_file() or stop_path.is_symlink():
        raise DualRateContractError('handoff source stage_stop.json missing')
    try:
        stop_data = _read_json(stop_path)
    except Exception as exc:
        raise DualRateContractError(
            'handoff source stage_stop.json invalid') from exc
    if (not isinstance(stop_data, dict) or stop_data.get('tag') != source_tag
            or stop_data.get('stage') != 'fit'):
        raise DualRateContractError(
            'handoff source stage_stop must be a fit stop for source tag')
    stop_epoch = _iso_utc_epoch(
        stop_data.get('stopped_at'), 'handoff source stage_stop.stopped_at')
    anchor_epoch = _require_finite_number(
        source_anchor.get('created_epoch'), 'source anchor created_epoch',
        positive=True)
    if stop_epoch < anchor_epoch - 1e-6:
        raise DualRateContractError(
            'handoff source stop time precedes launch anchor; rollback rejected')
    source_elapsed_s = max(0.0, stop_epoch - anchor_epoch)
    source_cap_s = _require_finite_number(
        source_auth['wall_cap_hours'],
        'source approved wall_cap_hours', positive=True) * 3600.0
    if source_elapsed_s >= source_cap_s:
        raise DualRateTimeoutError(
            'handoff source fit stop reached/exceeded source cumulative cap')
    source_elapsed_doc = _read_elapsed_cumulative(
        source_root, anchor_created_epoch=anchor_epoch, cap_s=source_cap_s,
        tag=source_tag, require=True)
    if (source_elapsed_doc['exceeded']
            or float(source_elapsed_doc['elapsed_s']) >= source_cap_s):
        raise DualRateTimeoutError(
            'handoff source last cumulative timing reached/exceeded cap')
    if stop_epoch + 1e-3 < float(source_elapsed_doc['now_epoch']):
        raise DualRateContractError(
            'handoff source stop time precedes last cumulative timing check; '
            'refusing rebound/conflicting stop')
    try:
        source_group = verify_dual_rate_bc_group(source_root)
        validate_pair_marker(source_root, source_group, require=True)
        for arm in DUAL_RATE_ARMS:
            validate_bc_arm_marker(source_root, arm)
    except Exception as exc:
        if isinstance(exc, DualRateContractError):
            raise
        raise DualRateContractError(
            f'handoff source BC verification failed: {exc}') from exc
    if _sha256_file(anchor_path) != _require_hash_hex(
            handoff.get('source_anchor_sha256'),
            'handoff source_anchor_sha256'):
        raise DualRateContractError('handoff source_anchor_sha256 mismatch')
    if _sha256_file(stop_path) != _require_hash_hex(
            handoff.get('source_stop_sha256'),
            'handoff source_stop_sha256'):
        raise DualRateContractError('handoff source_stop_sha256 mismatch')
    bound_stop_epoch = _require_finite_number(
        handoff.get('source_stop_epoch'), 'handoff source_stop_epoch',
        positive=True)
    if not math.isclose(bound_stop_epoch, stop_epoch, rel_tol=0,
                        abs_tol=1e-3):
        raise DualRateContractError(
            'handoff source_stop_epoch differs from source stop marker')
    inputs = {}
    for raw, label in ((source_root, 'source'), (root, 'target')):
        ipath = raw / 'inputs.json'
        if not ipath.is_file() or ipath.is_symlink():
            raise DualRateContractError(
                f'handoff {label} inputs.json missing')
        try:
            stored = _read_json(ipath)
        except Exception as exc:
            raise DualRateContractError(
                f'handoff {label} inputs.json invalid') from exc
        if not isinstance(stored, dict):
            raise DualRateContractError(
                f'handoff {label} inputs.json must be an object')
        try:
            current = collected_input_hashes(raw)
        except Exception as exc:
            raise DualRateContractError(
                f'handoff {label} frozen inputs unavailable: {exc}') from exc
        if stored != current:
            raise DualRateContractError(
                f'handoff {label} frozen inputs changed since prepare')
        digest = _require_hash_hex(
            handoff.get(f'{label}_inputs_sha256'),
            f'handoff {label}_inputs_sha256')
        if canonical_json_sha256(stored) != digest:
            raise DualRateContractError(
                f'handoff {label} inputs digest differs from approval')
        inputs[label] = digest
    art = handoff.get('artifact_digests')
    if not isinstance(art, dict) or set(art.keys()) != set(DUAL_RATE_ARMS):
        raise DualRateContractError(
            'handoff artifact_digests must have exactly F/R arms')
    actual_art = {}
    for arm in DUAL_RATE_ARMS:
        entries = art.get(arm)
        names = handoff_artifact_names(arm)
        if not isinstance(entries, dict) or set(entries.keys()) != set(names):
            raise DualRateContractError(
                f'handoff artifact_digests.{arm} names incomplete/extra')
        actual = {}
        for name in names:
            want = _require_hash_hex(
                entries[name], f'handoff artifact_digests.{arm}.{name}')
            path = source_root / arm / name
            if not path.is_file() or path.is_symlink():
                raise DualRateContractError(
                    f'handoff source artifact missing/alias: {arm}/{name}')
            got = _sha256_file(path)
            if got != want:
                raise DualRateContractError(
                    f'handoff source artifact digest mismatch: {arm}/{name}')
            actual[name] = got
        actual_art[arm] = actual
    cumulative_hours = _require_finite_number(
        handoff.get('cumulative_total_hours'),
        'handoff cumulative_total_hours', positive=True)
    policy = handoff.get('inter_stage_wait_policy')
    if policy not in HANDOFF_WAIT_POLICIES:
        raise DualRateContractError(
            'handoff inter_stage_wait_policy must be one of '
            f'{list(HANDOFF_WAIT_POLICIES)}')
    stage_hours = _require_finite_number(
        target_stage_hours, 'target approved wall_cap_hours', positive=True)
    total_s = cumulative_hours * 3600.0
    if total_s - source_elapsed_s <= 0:
        raise DualRateTimeoutError(
            'handoff cumulative budget exhausted by source elapsed time')
    return {
        'source_tag': source_tag,
        'source_root': str(source_root.resolve()),
        'source_commit': source_commit,
        'source_inputs_sha256': inputs['source'],
        'target_inputs_sha256': inputs['target'],
        'source_stop_sha256': _sha256_file(stop_path),
        'source_anchor_sha256': _sha256_file(anchor_path),
        'source_stop_epoch': stop_epoch,
        'source_anchor_created_epoch': anchor_epoch,
        'source_elapsed_s': source_elapsed_s,
        'source_stage_cap_s': source_cap_s,
        'target_stage_cap_s': stage_hours * 3600.0,
        'cumulative_total_s': total_s,
        'inter_stage_wait_policy': policy,
        'artifact_digests': actual_art,
        'source_bc_group': source_group,
        'machine_identity': cfg_info['machine_identity'],
        'target_root': str(root.resolve()),
    }


def handoff_effective_timing(info, *, anchor=None, now=None):
    """Compute effective target cap from stage cap and cumulative remainder."""
    if not isinstance(info, dict) or 'cumulative_total_s' not in info:
        raise DualRateContractError('handoff timing info missing')
    source_stop = _require_finite_number(
        info.get('source_stop_epoch'), 'handoff source_stop_epoch',
        positive=True)
    source_elapsed = _require_finite_number(
        info.get('source_elapsed_s'), 'handoff source_elapsed_s')
    total_s = _require_finite_number(
        info.get('cumulative_total_s'), 'handoff cumulative_total_s',
        positive=True)
    stage_s = _require_finite_number(
        info.get('target_stage_cap_s'), 'handoff target_stage_cap_s',
        positive=True)
    policy = info.get('inter_stage_wait_policy')
    if policy not in HANDOFF_WAIT_POLICIES:
        raise DualRateContractError('handoff inter_stage_wait_policy invalid')
    if anchor is not None:
        if not isinstance(anchor, dict):
            raise DualRateContractError('handoff anchor must be an object')
        reference = _require_finite_number(
            anchor.get('created_epoch'), 'target anchor created_epoch',
            positive=True)
    else:
        reference = _require_finite_number(
            now, 'handoff target clock', positive=True)
    gap = reference - source_stop
    if gap < -1e-6:
        raise DualRateContractError(
            'handoff target clock precedes source fit stop; rollback rejected')
    gap = max(0.0, gap)
    wait_charge = gap if policy == 'counted' else 0.0
    consumed = source_elapsed + wait_charge
    remaining = total_s - consumed
    if remaining <= 0:
        raise DualRateTimeoutError(
            'handoff cumulative budget exhausted by source elapsed/wait')
    effective = min(stage_s, remaining)
    if effective <= 0:
        raise DualRateTimeoutError('handoff effective target budget exhausted')
    return {
        'source_elapsed_s': float(source_elapsed),
        'inter_stage_wait_s': float(gap),
        'inter_stage_wait_charged_s': float(wait_charge),
        'inter_stage_wait_policy': policy,
        'cumulative_total_s': float(total_s),
        'target_stage_cap_s': float(stage_s),
        'remaining_total_s': float(remaining),
        'effective_wall_cap_s': float(effective),
        'limited_by': 'stage' if stage_s <= remaining else 'cumulative',
    }


def handoff_anchor_payload(info, timing):
    return {
        'source_tag': info['source_tag'],
        'source_commit': info['source_commit'],
        'source_anchor_sha256': info['source_anchor_sha256'],
        'source_stop_sha256': info['source_stop_sha256'],
        'source_stop_epoch': float(info['source_stop_epoch']),
        'source_anchor_created_epoch': float(
            info['source_anchor_created_epoch']),
        'source_elapsed_s': float(info['source_elapsed_s']),
        'inter_stage_wait_s': float(timing['inter_stage_wait_s']),
        'inter_stage_wait_policy': timing['inter_stage_wait_policy'],
        'cumulative_total_s': float(timing['cumulative_total_s']),
        'target_stage_cap_s': float(timing['target_stage_cap_s']),
        'effective_wall_cap_s': float(timing['effective_wall_cap_s']),
        'limited_by': timing['limited_by'],
        'artifact_digests_sha256': canonical_json_sha256(
            info['artifact_digests']),
    }


def _handoff_anchor_equal(actual, expected):
    if not isinstance(actual, dict) or set(actual.keys()) != set(expected):
        return False
    for key, want in expected.items():
        got = actual.get(key)
        if isinstance(want, str):
            if not isinstance(got, str) or got != want:
                return False
        else:
            if (isinstance(got, bool) or not isinstance(got, (int, float))
                    or not math.isclose(float(got), float(want),
                                        rel_tol=0, abs_tol=1e-3)):
                return False
    return True


def validate_handoff_source_unchanged(info):
    """Recheck source artifact/anchor/stop identity before/after copying."""
    source = Path(info['source_root'])
    if not source.is_dir():
        raise DualRateContractError('handoff source root disappeared')
    if _coordinator_lock_held(source):
        raise DualRateContractError('handoff source became actively locked')
    for arm in DUAL_RATE_ARMS:
        expected = info['artifact_digests'][arm]
        for name, digest in expected.items():
            path = source / arm / name
            if not path.is_file() or path.is_symlink():
                raise DualRateContractError(
                    f'handoff source artifact missing during copy: {arm}/{name}')
            if _sha256_file(path) != digest:
                raise DualRateContractError(
                    f'handoff source artifact changed during copy: {arm}/{name}')
    for rel, field in (('launch_anchor.json', 'source_anchor_sha256'),
                       ('stage_stop.json', 'source_stop_sha256')):
        path = source / rel
        if not path.is_file() or _sha256_file(path) != info[field]:
            raise DualRateContractError(
                f'handoff source {rel} changed during copy')
    try:
        group = verify_dual_rate_bc_group(source)
        validate_pair_marker(source, group, require=True)
        for arm in DUAL_RATE_ARMS:
            validate_bc_arm_marker(source, arm)
    except Exception as exc:
        raise DualRateContractError(
            f'handoff source verification changed during copy: {exc}') from exc
    if not _strict_json_equal(group, info['source_bc_group']):
        raise DualRateContractError(
            'handoff source BC group changed during copy')
    return True


def validate_handoff_fresh_target(root, info):
    """Fresh handoff target may contain only prepared preflight files."""
    root = Path(root)
    allowed_root = {
        'prepared.json', 'inputs.json', 'gate.ok', 'fingerprint.json',
        'synthetic_acceptance.json', 'owner_approval.json', 'criteria.json',
        'run.lock',
    }
    unexpected = []
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            unexpected.append(rel + ' (symlink)')
            continue
        if path.is_dir():
            if rel not in ('F', 'R'):
                unexpected.append(rel + '/')
            continue
        if rel in allowed_root:
            continue
        parts = rel.split('/')
        if len(parts) == 2 and parts[0] in DUAL_RATE_ARMS \
                and parts[1] == 'experiment.yaml':
            continue
        unexpected.append(rel)
    if unexpected:
        raise DualRateContractError(
            'handoff target pre-import state is not clean: '
            + ', '.join(unexpected[:8]))
    return True


def build_handoff_receipt(root, info, group, *, created_at):
    return {
        'schema': HANDOFF_RECEIPT_SCHEMA,
        'target_tag': Path(root).name,
        'source_tag': info['source_tag'],
        'source_commit': info['source_commit'],
        'source_inputs_sha256': info['source_inputs_sha256'],
        'target_inputs_sha256': info['target_inputs_sha256'],
        'source_stop_sha256': info['source_stop_sha256'],
        'source_anchor_sha256': info['source_anchor_sha256'],
        'artifact_digests': info['artifact_digests'],
        'bc_group': group,
        'created_at': str(created_at),
    }


def validate_handoff_receipt(root, info, *, require=True):
    """Validate target-owned handoff receipt, markers and copied artifacts."""
    root = Path(root)
    path = root / 'handoff_verified.json'
    if not path.is_file():
        if require:
            raise DualRateContractError(
                'missing handoff_verified.json before BC evaluation/resume')
        return None
    if path.is_symlink():
        raise DualRateContractError('handoff_verified.json must not be symlink')
    try:
        data = _read_json(path)
    except Exception as exc:
        raise DualRateContractError(
            'invalid handoff_verified.json') from exc
    if not isinstance(data, dict) or set(data.keys()) != _HANDOFF_RECEIPT_FIELDS:
        raise DualRateContractError(
            'handoff_verified.json fields incomplete/extra')
    if data.get('schema') != HANDOFF_RECEIPT_SCHEMA:
        raise DualRateContractError('handoff_verified.json schema mismatch')
    if data.get('target_tag') != root.name:
        raise DualRateContractError('handoff_verified.json target tag mismatch')
    for key in ('source_tag', 'source_commit', 'source_inputs_sha256',
                'target_inputs_sha256', 'source_stop_sha256',
                'source_anchor_sha256'):
        if data.get(key) != info.get(key):
            raise DualRateContractError(
                f'handoff_verified.json {key} differs from approval/source')
    if not _strict_json_equal(data.get('artifact_digests'),
                              info['artifact_digests']):
        raise DualRateContractError(
            'handoff_verified.json artifact digests differ from approval')
    if not _strict_json_equal(data.get('bc_group'), info['source_bc_group']):
        raise DualRateContractError(
            'handoff_verified.json BC group differs from source group')
    if not isinstance(data.get('created_at'), str) \
            or not data['created_at'].strip():
        raise DualRateContractError('handoff_verified.json time missing')
    anchor_path = root / 'launch_anchor.json'
    if anchor_path.is_symlink() or not anchor_path.is_file():
        raise DualRateContractError(
            'handoff target launch_anchor.json missing/alias')
    try:
        target_anchor = _read_json(anchor_path)
    except Exception as exc:
        raise DualRateContractError(
            'handoff target launch_anchor.json invalid') from exc
    if (not isinstance(target_anchor, dict)
            or target_anchor.get('tag') != root.name):
        raise DualRateContractError(
            'handoff target launch_anchor.json tag mismatch')
    try:
        timing = handoff_effective_timing(info, anchor=target_anchor)
    except Exception as exc:
        raise DualRateContractError(
            f'handoff target timing invalid: {exc}') from exc
    if not _handoff_anchor_equal(
            target_anchor.get('handoff'),
            handoff_anchor_payload(info, timing)):
        raise DualRateContractError(
            'handoff target launch_anchor.json fields differ from '
            'source/approval timing')
    created_epoch = _require_finite_number(
        target_anchor.get('created_epoch'),
        'handoff target anchor created_epoch', positive=True)
    target_cap = float(timing['effective_wall_cap_s'])
    elapsed_doc = _read_elapsed_cumulative(
        root, anchor_created_epoch=created_epoch, cap_s=target_cap,
        tag=root.name, require=True)
    if elapsed_doc['exceeded']:
        raise DualRateContractError(
            'handoff target elapsed_cumulative.json records exceeded wall cap')
    source_root = info.get('source_root')
    for arm in DUAL_RATE_ARMS:
        for name, digest in info['artifact_digests'][arm].items():
            path_i = root / arm / name
            if not path_i.is_file() or path_i.is_symlink():
                raise DualRateContractError(
                    f'handoff target artifact missing: {arm}/{name}')
            if _sha256_file(path_i) != digest:
                raise DualRateContractError(
                    f'handoff target artifact hash mismatch: {arm}/{name}')
            try:
                st = path_i.stat()
            except OSError as exc:
                raise DualRateContractError(
                    f'handoff target artifact stat failed: {arm}/{name}') \
                    from exc
            if st.st_nlink != 1:
                raise DualRateContractError(
                    'handoff target artifact must be an independent copy '
                    f'(hardlink rejected): {arm}/{name}')
            if source_root:
                source_art = Path(source_root) / arm / name
                try:
                    same = os.path.samefile(path_i, source_art)
                except OSError:
                    same = False
                if same:
                    raise DualRateContractError(
                        'handoff target artifact is hardlinked to source '
                        f'(independent copy required): {arm}/{name}')
    try:
        group = verify_dual_rate_bc_group(root)
        validate_pair_marker(root, group, require=True)
        if not _strict_json_equal(group, data['bc_group']):
            raise DualRateContractError(
                'handoff target recomputed group differs from receipt')
        for arm in DUAL_RATE_ARMS:
            validate_bc_arm_marker(root, arm)
    except DualRateContractError:
        raise
    except Exception as exc:
        raise DualRateContractError(
            f'handoff target BC verification failed: {exc}') from exc
    return data


def dual_arm_artifact_state(root, arm):
    """Classify one arm's persisted BC/collect artifacts (read-only)."""
    root = Path(root)
    arm_dir = root / arm
    names = set(SLOW_REQUIRED_ARTIFACTS) | set(FAST_REQUIRED_ARTIFACTS) | {
        'bc_slow_data.npz', 'bc_weight_stats.json', 'bc_collect.done.json',
        'bc_fast_labels.npz', 'bc_fast_split.json', 'bc_fast_judge.json',
        'bc_fit_rng.json', 'bc_warmstart.pt', 'bc_warmstart_judge.json'}
    present = sorted(n for n in names if (arm_dir / n).is_file())
    collect_marker = (root / f'arm_collect_done.{arm}.json').is_file()
    fit_marker = (root / f'arm_bc_verified.{arm}.json').is_file()
    ckpt = (arm_dir / 'bc_warmstart.pt').is_file()
    judge = (arm_dir / 'bc_warmstart_judge.json').is_file()
    results_dir = arm_dir / 'results'
    results_files = (sorted(str(p.relative_to(arm_dir)) for p in results_dir.rglob('*')
                            if p.is_file() and p.name != 'run.log')
                     if results_dir.is_dir() else [])
    if collect_marker and (ckpt or judge or fit_marker):
        state = 'contradictory'
    elif fit_marker:
        state = 'fit_marked' if (ckpt and judge) else 'partial'
    elif collect_marker:
        state = 'collect_marked'
    elif ckpt and judge:
        state = 'fit_complete'
    elif present or results_files:
        state = 'partial'
    else:
        state = 'clean'
    return {
        'arm': arm, 'state': state, 'present': present,
        'collect_marker': collect_marker, 'fit_marker': fit_marker,
        'has_checkpoint': ckpt, 'has_judge': judge,
        'results_files': results_files,
    }


def _read_active_dispatch(root):
    root = Path(root)
    path = root / DISPATCH_FILE
    if not path.is_file():
        raise DualRateContractError(
            'missing active dispatch credential; refusing entry')
    try:
        record = _read_json(path)
    except Exception as exc:
        raise DualRateContractError('invalid active dispatch record') from exc
    return _validate_dispatch_record(root, record)


def _validate_dispatch_record(root, record):
    root = Path(root)
    if not isinstance(record, dict) or set(record.keys()) != set(_DISPATCH_FIELDS):
        raise DualRateContractError('invalid active dispatch record fields')
    if isinstance(record.get('version'), bool) or record.get('version') != 1:
        raise DualRateContractError('invalid active dispatch version')
    if record.get('tag') != root.name:
        raise DualRateContractError('active dispatch tag mismatch')
    kind = record.get('kind')
    if kind not in ('worker', 'eval'):
        raise DualRateContractError('invalid active dispatch kind')
    if record.get('arm') not in DUAL_RATE_ARMS:
        raise DualRateContractError('invalid active dispatch arm')
    token = record.get('token')
    if not isinstance(token, str) or re.fullmatch(r'[0-9a-f]{48}', token) is None:
        raise DualRateContractError('invalid active dispatch token')
    created = record.get('created_epoch')
    if (isinstance(created, bool) or not isinstance(created, (int, float))
            or not math.isfinite(float(created)) or float(created) <= 0):
        raise DualRateContractError('invalid active dispatch created_epoch')
    if not isinstance(record.get('created_at'), str) or not record.get('created_at'):
        raise DualRateContractError('invalid active dispatch created_at')
    pid = record.get('coordinator_pid')
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        raise DualRateContractError('invalid active dispatch coordinator_pid')
    stage = record.get('stage')
    point = record.get('eval_point')
    ep = record.get('ep')
    ckpt = record.get('checkpoint')
    if kind == 'worker':
        if (stage not in ('collect', 'fit', 'update')
                or point is not None or ep is not None or ckpt is not None):
            raise DualRateContractError('invalid worker dispatch fields')
    else:
        if point not in _ext.eval_points_for_root(root):
            raise DualRateContractError('invalid eval dispatch point')
        if point == 'bc':
            expected_ep, expected_stage = 0, 'bc_eval'
            expected_re = r'^bc_warmstart\.pt$'
        else:
            expected_ep, expected_stage = int(point[8:]), 'full'
            expected_re = rf'^mappo_fleet_(?:last_)?ep{expected_ep}_[^/]+\.pt$'
        if (isinstance(ep, bool) or not isinstance(ep, int)
                or ep != expected_ep or stage != expected_stage
                or not isinstance(ckpt, str)
                or re.fullmatch(expected_re, ckpt) is None):
            raise DualRateContractError(
                'invalid eval dispatch point/stage/checkpoint')
    return record


def _coordinator_lock_held(root):
    lock = Path(root) / 'run.lock'
    if not lock.is_file():
        return False
    try:
        import fcntl
    except ImportError:
        return False
    try:
        fd = os.open(str(lock), os.O_RDWR)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        return False
    finally:
        os.close(fd)


def _claim_dispatch(root, record, slot, layer):
    root = Path(root)
    token = record['token']
    if layer in _DISPATCH_LAYERS.get(token, set()):
        raise DualRateContractError(
            f'duplicate dispatch entry rejected: {layer!r}')
    claim = root / f'dispatch_claim.{token}.{slot}.json'
    pid = os.getpid()
    payload = {'token': token, 'slot': slot, 'pid': int(pid)}
    if claim.exists():
        try:
            current = _read_json(claim)
        except Exception as exc:
            raise DualRateContractError('invalid dispatch claim file') from exc
        if (not isinstance(current, dict)
                or set(current.keys()) != {'token', 'slot', 'pid'}
                or current.get('token') != token or current.get('slot') != slot
                or isinstance(current.get('pid'), bool)
                or not isinstance(current.get('pid'), int)):
            raise DualRateContractError('invalid dispatch claim file')
        if current['pid'] != pid:
            raise DualRateContractError(
                f'duplicate dispatch entry rejected: {slot} already claimed '
                f'by pid {current["pid"]}')
    else:
        try:
            fd = os.open(str(claim), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            return _claim_dispatch(root, record, slot, layer)
        except OSError as exc:
            raise DualRateContractError(
                f'cannot record dispatch claim: {exc}') from exc
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle, ensure_ascii=False)
            handle.flush()
    _DISPATCH_LAYERS.setdefault(token, set()).add(layer)


def _env_dispatch_token(env=None):
    env_map = os.environ if env is None else env
    raw = env_map.get(DISPATCH_ENV, '')
    if not isinstance(raw, str) or not raw.strip():
        raise DualRateContractError(
            'missing dispatch credential; refusing entry')
    return raw.strip()


def _collector_dispatch_token(record, arm, point, checkpoint_name):
    raw = '|'.join([record['token'], record['kind'], arm, point,
                    checkpoint_name])
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _match_worker_dispatch(root, arm, stage, *, layer, env=None):
    root = Path(root)
    record = _read_active_dispatch(root)
    if not _coordinator_lock_held(root):
        raise DualRateContractError(
            'no active coordinator lock; refusing worker dispatch')
    if (record['kind'] != 'worker' or record['arm'] != arm
            or record['stage'] != stage):
        raise DualRateContractError(
            f"active dispatch {record['kind']}:{record['arm']}:"
            f"{record['stage']} does not authorize {stage}:{arm}")
    token = _env_dispatch_token(env)
    if not secrets.compare_digest(token, record['token']):
        raise DualRateContractError(
            'stale/mismatched dispatch credential; refusing worker entry')
    _claim_dispatch(root, record, 'worker', layer)
    return record


def _match_eval_dispatch(root, *, arm, ep, point, checkpoint_name,
                         requested_stage, role, layer, env=None):
    root = Path(root)
    record = _read_active_dispatch(root)
    if not _coordinator_lock_held(root):
        raise DualRateContractError(
            'no active coordinator lock; refusing evaluation dispatch')
    token = _env_dispatch_token(env)
    derived = _collector_dispatch_token(record, arm, point, checkpoint_name)
    if role == 'collector':
        if not secrets.compare_digest(token, derived):
            raise DualRateContractError(
                'stale/mismatched collector dispatch credential')
    elif role == 'main':
        if not secrets.compare_digest(token, record['token']):
            raise DualRateContractError(
                'stale/mismatched dispatch credential; refusing evaluation')
    else:
        raise ValueError(f'unknown dispatch role: {role!r}')
    if record['kind'] == 'eval':
        if (record['arm'] != arm or record['stage'] != requested_stage
                or record['eval_point'] != point or record['ep'] != ep
                or record['checkpoint'] != checkpoint_name):
            raise DualRateContractError(
                f"active eval dispatch {record['arm']}:"
                f"{record['eval_point']} does not authorize {arm}:{point}")
        slot = 'eval' if role == 'main' else f'collector.{point}'
    elif record['kind'] == 'worker':
        if (record['arm'] != arm or record['stage'] != 'update'
                or ep not in _ext.update_points_for_root(root) or point == 'bc'):
            raise DualRateContractError(
                f"active worker dispatch {record['arm']}:{record['stage']} "
                f'does not authorize evaluation {arm}:{point}')
        slot = 'worker' if role == 'main' else f'collector.{point}'
    else:
        raise DualRateContractError('invalid active dispatch kind')
    _claim_dispatch(root, record, slot, layer)
    return {'record': record, 'collector_token': derived}


def begin_dual_dispatch(root, *, kind, arm, stage, eval_point=None, ep=None,
                        checkpoint=None, clock=None):
    root = Path(root)
    token = secrets.token_hex(24)
    now = float(clock() if clock is not None else time.time())
    if not math.isfinite(now) or now <= 0:
        raise DualRateContractError('invalid dispatch clock value')
    from datetime import datetime as _dt
    record = {
        'version': 1,
        'tag': root.name,
        'kind': kind,
        'arm': arm,
        'stage': stage,
        'eval_point': eval_point,
        'ep': ep,
        'checkpoint': checkpoint,
        'token': token,
        'created_epoch': now,
        'created_at': _dt.fromtimestamp(now).astimezone().isoformat(),
        'coordinator_pid': int(os.getpid()),
    }
    _validate_dispatch_record(root, record)
    clear_dual_dispatch(root)
    _atomic_write_json(root / DISPATCH_FILE, record)
    return record


def end_dual_dispatch(root, token):
    root = Path(root)
    path = root / DISPATCH_FILE
    try:
        if path.is_file():
            current = _read_json(path)
            if not isinstance(current, dict) or current.get('token') == token:
                path.unlink()
    except Exception:
        try:
            if path.is_file():
                path.unlink()
        except OSError:
            pass
    for claim in root.glob(f'dispatch_claim.{token}.*.json'):
        try:
            claim.unlink()
        except OSError:
            pass


def clear_dual_dispatch(root):
    root = Path(root)
    for path in [root / DISPATCH_FILE,
                 *root.glob('dispatch_claim.*.json')]:
        try:
            if path.is_file():
                path.unlink()
        except OSError:
            pass


def current_worker_dispatch(root, arm, stage):
    root = Path(root)
    record = _read_active_dispatch(root)
    if (record['kind'] != 'worker' or record['arm'] != arm
            or record['stage'] != stage):
        raise DualRateContractError(
            f"active dispatch does not authorize worker {stage}:{arm}")
    if not _coordinator_lock_held(root):
        raise DualRateContractError(
            'no active coordinator lock; refusing worker dispatch')
    return record


def validate_dual_runtime_config(cfg):
    """Strict frozen design check with only proven runtime-derived fields.

    TrainRunner legally injects start_randomization.seed (training seed) and
    sets warm_start=False after loading its own resume checkpoint.  Every
    other field still has to equal the frozen design; the derived fields are
    accepted only in the exact combination with a matching load receipt.
    """
    import yaml
    from src.trainer.reward_pilot import validate_config
    path = Path(cfg.checkpoint_dir)
    experiment = path / 'experiment.yaml'
    try:
        raw_doc = yaml.safe_load(experiment.read_text(encoding='utf-8'))
    except Exception:
        raw_doc = None
    if not isinstance(raw_doc, dict):
        raise DualRateContractError('frozen experiment YAML invalid')
    normalized = copy.deepcopy(cfg)
    marker = getattr(cfg, '_dual_resume_loaded', None)
    raw_warm = raw_doc.get('warm_start')
    raw_env = raw_doc.get('env_cfg')
    raw_sr = (raw_env.get('start_randomization')
              if isinstance(raw_env, dict) else None)
    raw_seed = raw_sr.get('seed') if isinstance(raw_sr, dict) else None
    sr_requires_seed = (isinstance(raw_sr, dict)
                        and raw_sr.get('enabled') is True
                        and raw_sr.get('seed') is None)
    runtime_sr = (normalized.env_cfg.get('start_randomization')
                  if isinstance(normalized.env_cfg, dict) else None)
    runtime_has_seed = (isinstance(runtime_sr, dict)
                        and runtime_sr.get('seed') is not None)
    if marker is not None:
        if (not isinstance(marker, dict)
                or set(marker.keys()) != {
                    'kind', 'source', 'weights_only', 'done_ep'}
                or marker.get('kind') != 'dual_resume_load'):
            raise DualRateContractError(
                'invalid own-arm load receipt on runtime config')
        if cfg.warm_start is not False:
            raise DualRateContractError(
                'loaded runtime config must keep warm_start=false; refusing '
                'to reopen BC')
        problem = _own_arm_resume_problem(cfg, path)
        if problem:
            raise DualRateContractError(
                f'warm_start=false without legal own-arm load: {problem}')
        source = marker.get('source')
        if (not isinstance(source, str) or not source.strip()
                or _abs_project_path(source) != _abs_project_path(cfg.resume)
                or not isinstance(marker.get('weights_only'), bool)
                or bool(marker.get('weights_only'))
                != bool(getattr(cfg, 'resume_weights_only', False))
                or isinstance(marker.get('done_ep'), bool)
                or not isinstance(marker.get('done_ep'), int)
                or int(marker.get('done_ep')) < 0):
            raise DualRateContractError(
                'own-arm load receipt does not match runtime resume')
        normalized.warm_start = True
        if sr_requires_seed:
            seed_val = runtime_sr.get('seed') if isinstance(runtime_sr, dict) else None
            if (not runtime_has_seed or isinstance(seed_val, bool)
                    or not isinstance(seed_val, int)
                    or int(seed_val) != int(cfg.seed)
                    or int(cfg.seed) != 2):
                raise DualRateContractError(
                    'loaded runtime config missing/invalid injected '
                    'start_randomization.seed (training seed must be 2)')
            sr_copy = copy.deepcopy(runtime_sr)
            sr_copy.pop('seed', None)
            normalized.env_cfg['start_randomization'] = sr_copy
    else:
        if cfg.warm_start is False and raw_warm is True:
            raise DualRateContractError(
                'warm_start=false without a legal own-arm load receipt')
        if runtime_has_seed and sr_requires_seed:
            raise DualRateContractError(
                'runtime start_randomization.seed present without a legal load')
    validate_config(normalized)


def validate_launch_credentials(root, auth, *, clock=None,
                                allow_stage_stop=False):
    """Read-only direct-entry launch/STOP/clock credentials validation."""
    root = Path(root)
    if (root / 'STOP').is_file():
        raise DualRateStopError(
            'STOP present; refusing direct execution entry')
    for name in ('gate.ok', 'prepared.json', 'inputs.json', 'started',
                 'launched', 'launch_anchor.json'):
        if not (root / name).is_file():
            raise DualRateContractError(f'missing launch credential: {name}')
    with timing_ledger_lock(root, exclusive=False):
        try:
            anchor = _read_json(root / 'launch_anchor.json')
        except Exception as exc:
            raise DualRateContractError('invalid launch_anchor.json') from exc
        validate_anchor_authorization(anchor, auth)
        anchor_checked, elapsed, cap, now = _anchor_and_elapsed(root, clock)
        # Every direct entry must preserve the monotonic persisted elapsed
        # watermark, including entries using the default wall clock; clock
        # sampling and ledger read are serialized with all other processes.
        _validate_elapsed_continuity_locked(root, anchor_checked, now)
    if elapsed >= cap:
        raise DualRateTimeoutError(
            'cumulative wall time cap exceeded; refusing direct execution')
    for name in ('FINISHED', 'FAILED', 'INTERRUPTED'):
        if (root / name).exists():
            raise DualRateContractError(
                f'{name} marker present; refusing direct execution')
    if not allow_stage_stop:
        if (root / 'stage_stop.json').exists() or any(root.glob('STOPPED_AFTER_*')):
            raise DualRateContractError(
                'stage stop marker present; refusing direct execution')
    return anchor_checked, elapsed, cap, now


def validate_dual_arm_first_execution(root, arm, stage):
    if stage not in ('collect', 'fit'):
        return
    root = Path(root)
    state = dual_arm_artifact_state(root, arm)
    if state['state'] != 'clean':
        if stage == 'fit' and state['state'] == 'collect_marked':
            raise DualRateContractError(
                f'{arm}: resume from a collect-stage stop cannot fit saved data '
                'yet; refusing direct fit')
        raise DualRateContractError(
            f'{arm}: existing {state["state"]} arm state present; refusing '
            f'direct {stage} re-execution')
    if (root / 'bc_pair_verified.json').exists():
        raise DualRateContractError(
            f'{arm}: bc_pair_verified.json already exists; refusing direct '
            f'{stage} re-execution')


def validate_dual_evaluation_authorization(cfg=None, *, experiment=None,
                                           checkpoint=None, out_dir=None,
                                           ep=None, clock=None,
                                           dispatch_role='main', env=None):
    """Shared authorization for dual evaluate_checkpoint/collector entries.

    Fit-only approval rejects all evaluation before dispatch or mkdir.  The
    same launch credentials, STOP status and anchored cumulative clock apply.
    Runtime configs must match the frozen design except for the exact derived
    fields accepted by :func:`validate_dual_runtime_config`.  Current active
    dispatch and parent/child dispatch credential are verified before any
    evaluation directory, environment or collector call.
    """
    if cfg is None:
        if experiment is None:
            raise ValueError('evaluation authorization needs cfg or experiment')
        from src.trainer.config_schema import parse_experiment_yaml
        cfg = parse_experiment_yaml(Path(experiment))
    if not _is_dual_pair_context(cfg):
        return None
    root, arm = validate_dual_config_contract(cfg)
    validate_dual_runtime_config(cfg)
    if ep is None:
        name = Path(out_dir).name if out_dir is not None else None
        if name == 'bc':
            ep = 0
        elif isinstance(name, str) and re.fullmatch(r'fixed_ep(\d+)', name):
            ep = int(re.fullmatch(r'fixed_ep(\d+)', name).group(1))
        else:
            raise DualRateContractError(
                f'unknown dual-rate evaluation target/out_dir: {out_dir!r}')
    if isinstance(ep, bool):
        raise DualRateContractError(f'invalid dual-rate evaluation epoch: {ep!r}')
    ep = int(ep)
    if ep == 0:
        requested_stage = 'bc_eval'
        expected_name = 'bc_warmstart.pt'
        point = 'bc'
    elif ep in _ext.update_points_for_root(root):
        requested_stage = 'full'
        expected_name = None
        point = f'fixed_ep{ep:02d}'
    else:
        raise DualRateContractError(
            f'unknown dual-rate evaluation epoch: {ep!r}')
    root_abs = _abs_project_path(root)
    if out_dir is not None:
        expected_out = root_abs / arm / 'eval' / point
        if _abs_project_path(out_dir) != expected_out:
            raise DualRateContractError(
                f'{arm}: evaluation out_dir escapes frozen eval point layout: '
                f'{out_dir!r}')
    auth = validate_stage_authorization(root_abs, requested_stage)
    validate_launch_credentials(root_abs, auth, clock=clock,
                                allow_stage_stop=True)
    if auth.get('handoff') is not None:
        validate_handoff_receipt(root_abs, auth['handoff'])
    if auth.get('chain_handoff') is not None:
        # During one-time chain initialization the coordinator may recompute
        # target bc_eval under a dispatch token before chain_verified.json is
        # published; direct entries still require valid dispatch credentials.
        if (root_abs / 'chain_verified.json').is_file():
            from . import dual_rate_chain as _chain_mod
            _chain_mod.validate_chain_receipt(root_abs, auth['chain_handoff'])
    arm_abs = _abs_project_path(root_abs / arm)
    ck_name = None
    if checkpoint is not None:
        ck = _abs_project_path(checkpoint)
        if not ck.is_file():
            raise DualRateContractError(
                f'{arm}: evaluation checkpoint missing: {checkpoint}')
        if ck.parent != arm_abs:
            raise DualRateContractError(
                f'{arm}: evaluation checkpoint is not inside its own arm dir: '
                f'{checkpoint}')
        if ep == 0:
            if ck.name != expected_name:
                raise DualRateContractError(
                    f'{arm}: BC evaluation must use bc_warmstart.pt, got {ck.name!r}')
        else:
            if re.fullmatch(rf'mappo_fleet_(?:last_)?ep{ep}_[^/]+\.pt',
                            ck.name) is None:
                raise DualRateContractError(
                    f'{arm}: evaluation checkpoint filename does not match '
                    f'ep{ep}: {ck.name!r}')
            from src.trainer.pilot_resume import checkpoint_for_ep
            canonical = checkpoint_for_ep(arm_abs, ep)
            if canonical is None or Path(canonical).resolve() != ck:
                raise DualRateContractError(
                    f'{arm}: evaluation checkpoint is not the completed own-arm '
                    f'ep{ep} checkpoint: {ck.name!r}')
            try:
                payload = torch.load(ck, map_location='cpu', weights_only=False)
                _validate_checkpoint_payload(arm, payload)
            except Exception as exc:
                raise DualRateContractError(
                    f'{arm}: evaluation checkpoint arm/identity mismatch for '
                    f'ep{ep}: {exc}') from exc
            meta = payload.get('metadata') if isinstance(payload, dict) else None
            if not isinstance(meta, dict) or meta.get('done_ep') != ep:
                raise DualRateContractError(
                    f'{arm}: evaluation checkpoint done_ep mismatch for ep{ep}: '
                    f'{None if not isinstance(meta, dict) else meta.get("done_ep")!r}')
        ck_name = ck.name
    else:
        if ep == 0:
            ck_name = expected_name
        else:
            from src.trainer.pilot_resume import checkpoint_for_ep
            canonical = checkpoint_for_ep(arm_abs, ep)
            if canonical is None:
                raise DualRateContractError(
                    f'{arm}: missing completed checkpoint for episode {ep}')
            ck_name = Path(canonical).name
    group = verify_dual_rate_bc_group(root_abs)
    validate_pair_marker(root_abs, group, require=True)
    layer = (f'collector:{point}' if dispatch_role == 'collector'
             else f'eval:{point}')
    matched = _match_eval_dispatch(
        root_abs, arm=arm, ep=ep, point=point, checkpoint_name=ck_name,
        requested_stage=requested_stage, role=dispatch_role, layer=layer,
        env=env)
    return {
        'root': root_abs, 'arm': arm, 'ep': ep,
        'requested_stage': requested_stage, 'auth': auth,
        'eval_point': point, 'checkpoint_name': ck_name,
        'dispatch': matched['record'],
        'collector_token': matched['collector_token'],
    }


def dual_rate_entry_guard(cfg, env=None, entry='guard'):
    """Pre-side-effect TrainRunner/CLI guard from actual dual-rate config.

    Detection does not trust the overridable ``reward_pilot`` switch or only
    the pair directory prefix: any F/R arm, fast-policy key, or pair tag enters
    the shared strict contract.  Frozen design, arm/supply, directory layout,
    resume/stage contradictions, and own-arm update resume sources are checked
    before logs, environment construction, BC collection or fitting.  The
    active coordinator dispatch credential must bind tag/arm/stage to this
    process before any side effect.
    Returns ``(stage, is_dual, synthetic)`` for legal dual paths.
    """
    stage = normalize_dual_rate_stage(env)
    if bool(getattr(cfg, 'probe_online_diag', False)):
        from src.trainer.online_diag_probe import validate_probe_entry
        validate_probe_entry(cfg, entry=entry)
        return 'update', True, False
    # Stage 1a has a separate C/E contract; the historical F/R contract has
    # different arm semantics and a cumulative wall cap.  Do not apply it.
    from src.trainer.stage1a_earlystop import is_stage1a, validate_training
    if is_stage1a(cfg):
        if stage not in ('', 'update'):
            raise ValueError('stage1a only permits the update stage')
        validate_training(cfg)
        return 'update', False, False
    if not _looks_dual_cfg(cfg):
        return stage, False, False
    root, arm = validate_dual_config_contract(cfg)
    synthetic = is_synthetic_acceptance_dir(root)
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

    # Frozen experiment identity/design + launch credentials/clock/STOP state
    # must validate before logs, result/run dirs, env build or any BC artifact.
    from src.trainer.reward_pilot import validate_config
    root_abs = _abs_project_path(root)
    if stage in ('collect', 'fit'):
        validate_config(cfg)
        auth = validate_stage_authorization(root_abs, stage)
        validate_launch_credentials(root_abs, auth, clock=None,
                                    allow_stage_stop=False)
        validate_dual_arm_first_execution(root_abs, arm, stage)
        _match_worker_dispatch(root_abs, arm, stage, layer=entry, env=env)
        return stage, True, False

    if not resume:
        raise ValueError(
            'dual-rate update stage requires a legal own-arm --resume source')
    validate_config(cfg)
    problem = _own_arm_resume_problem(cfg, root / arm)
    if problem:
        raise ValueError(f'dual-rate update resume rejected: {problem}')
    auth = validate_stage_authorization(root_abs, 'full')
    validate_launch_credentials(root_abs, auth, clock=None,
                                allow_stage_stop=False)
    _match_worker_dispatch(root_abs, arm, 'update', layer=entry, env=env)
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


def validate_stage_stop_state(root, *, approved_stage=None):
    """Validate a persisted stage stop pair as one coherent, unique stop.

    Missing half, multiple markers, malformed metadata or marker/stage
    mismatch are conflicts; callers reject them before deleting any marker.
    """
    root = Path(root)
    stop_path = root / 'stage_stop.json'
    markers = sorted(root.glob('STOPPED_AFTER_*'))
    has_stop = stop_path.exists() or stop_path.is_symlink()
    if not has_stop and not markers:
        return None
    if stop_path.is_symlink() or not stop_path.is_file():
        raise DualRateContractError(
            'incomplete/conflicting stage stop state: stage_stop.json missing '
            'or not a regular file')
    if len(markers) != 1:
        raise DualRateContractError(
            'incomplete/conflicting stage stop markers: '
            f'{[p.name for p in markers]}')
    marker = markers[0]
    if marker.is_symlink() or not marker.is_file():
        raise DualRateContractError(
            'conflicting stage stop marker is not a regular file')
    try:
        data = _read_json(stop_path)
    except Exception as exc:
        raise DualRateContractError('invalid stage_stop.json') from exc
    if not isinstance(data, dict):
        raise DualRateContractError('stage_stop.json must be a JSON object')
    if data.get('tag') != root.name:
        raise DualRateContractError('stage_stop.json tag mismatch')
    stage = data.get('stage')
    if stage not in ('collect', 'fit', 'bc_eval'):
        raise DualRateContractError(
            f'conflicting/invalid stage_stop stage: {stage!r}')
    if marker.name != f'STOPPED_AFTER_{stage}':
        raise DualRateContractError(
            f'conflicting stage stop markers: stage_stop={stage!r} '
            f'marker={marker.name!r}')
    _iso_utc_epoch(data.get('stopped_at'), 'stage_stop.stopped_at')
    if approved_stage is not None:
        if (approved_stage not in _STAGE_ORDER
                or _STAGE_ORDER[stage] > _STAGE_ORDER[approved_stage]):
            raise DualRateContractError(
                'stage stop exceeds approved approval stage')
    return data


def _anchor_and_elapsed(root, clock=None):
    root = Path(root)
    anchor_path = root / 'launch_anchor.json'
    if not anchor_path.is_file():
        raise DualRateContractError('missing launch_anchor.json; refusing infinite-time dispatch')
    try:
        anchor = _read_json(anchor_path)
    except Exception as exc:
        raise DualRateContractError('invalid launch_anchor.json') from exc
    if not isinstance(anchor, dict):
        raise DualRateContractError('launch_anchor.json must be a JSON object')
    created = anchor.get('created_epoch')
    cap_raw = anchor.get('wall_cap_s', 12 * 3600.0)
    if (isinstance(created, bool) or not isinstance(created, (int, float))
            or not math.isfinite(float(created)) or float(created) <= 0):
        raise DualRateContractError('launch_anchor created_epoch invalid')
    if (isinstance(cap_raw, bool) or not isinstance(cap_raw, (int, float))
            or not math.isfinite(float(cap_raw)) or float(cap_raw) <= 0):
        raise DualRateContractError('launch_anchor wall_cap_s invalid')
    if anchor.get('wall_cap_hours') is not None:
        hours = anchor.get('wall_cap_hours')
        if (isinstance(hours, bool) or not isinstance(hours, (int, float))
                or not math.isfinite(float(hours)) or float(hours) <= 0
                or not math.isclose(float(hours) * 3600.0, float(cap_raw),
                                    rel_tol=0, abs_tol=1e-6)):
            raise DualRateContractError('launch_anchor wall_cap_hours/s inconsistent')
    created_at = anchor.get('created_at')
    if created_at is not None:
        try:
            from datetime import datetime as _dt
            parsed = _dt.fromisoformat(str(created_at))
            if not math.isclose(parsed.timestamp(), float(created),
                                rel_tol=0, abs_tol=1.0):
                raise ValueError('created_at epoch mismatch')
        except Exception as exc:
            raise DualRateContractError(
                'launch_anchor created_at/created_epoch inconsistent') from exc
    now = float(time.time() if clock is None else clock())
    if not math.isfinite(now):
        raise DualRateContractError('clock value is not finite')
    elapsed = now - float(created)
    if elapsed < 0:
        if elapsed < -1e-6:
            raise DualRateContractError(
                'clock is earlier than launch_anchor created_epoch; refusing time rollback')
        elapsed = 0.0
    cap = float(cap_raw)
    if 'handoff' in anchor and 'chain_handoff' in anchor:
        raise DualRateContractError(
            'launch_anchor cannot contain both handoff and chain_handoff')
    for field in ('handoff', 'chain_handoff'):
        if field in anchor:
            info = anchor.get(field)
            if not isinstance(info, dict):
                raise DualRateContractError(f'launch_anchor {field} field invalid')
            eff = info.get('effective_wall_cap_s')
            if (isinstance(eff, bool) or not isinstance(eff, (int, float))
                    or not math.isfinite(float(eff)) or float(eff) <= 0):
                raise DualRateContractError(
                    f'launch_anchor {field} effective cap invalid')
            if float(eff) > float(cap_raw) + 1e-6:
                raise DualRateContractError(
                    f'launch_anchor {field} effective cap exceeds stage cap')
            cap = float(eff)
    return anchor, elapsed, cap, now


def check_cumulative_timeout(root, clock=None):
    """Compute elapsed strictly from immutable launch_anchor; write STOP on cap.

    Existing cumulative timing is a monotonic watermark: validate it with the
    shared continuity check before overwriting so a clock that is still after
    the anchor but earlier than the last recorded reading is rejected without
    lowering the stored value.  A first legal ledger write (no prior file) is
    created normally; an actual cap breach writes the exceeded receipt + STOP.
    """
    root = Path(root)
    with timing_ledger_lock(root, exclusive=True):
        anchor, elapsed, cap, now = _anchor_and_elapsed(root, clock)
        # Validate structure/cap/rollback and write under the same exclusive
        # cross-process lock, with the clock sampled inside the critical
        # section, so concurrent supervisors cannot create a stale-now race.
        _validate_elapsed_continuity_locked(root, anchor, now)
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
            raise DualRateTimeoutError('cumulative wall time cap exceeded')
        return payload


def guard_dispatch(root, clock=None):
    """Pre-dispatch STOP/anchored-timeout guard shared by all dual dispatches.

    Missing/corrupt/rolled-back timing evidence is never treated as infinite
    time: it blocks dispatch.
    """
    root = Path(root)
    if (root / 'STOP').is_file():
        raise DualRateStopError('STOP present; refusing further dispatch')
    if not (root / 'launch_anchor.json').is_file():
        raise DualRateContractError('missing launch_anchor.json; refusing dispatch')
    return check_cumulative_timeout(root, clock)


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
        raise DualRateStopError(f'{label}: STOP present; refusing dispatch')
    # Reject missing/corrupt/rolled-back timing evidence before spawning,
    # including a rollback after the anchor relative to persisted elapsed.  An
    # expired anchor is still breached in-loop so a launched child is reclaimed.
    timing_ledger_guard(root, clock)
    proc = subprocess.Popen(
        cmd, env=env, stdout=stdout, stderr=stderr, cwd=cwd,
        start_new_session=True)
    rc = None
    pre_terminated = False
    try:
        while True:
            rc = proc.poll()
            if rc is not None:
                break
            if (root / 'STOP').is_file():
                rc = _terminate_process_group(proc)
                pre_terminated = True
                raise DualRateStopError(
                    f'{label}: STOP received during child; terminated process '
                    f'group rc={rc}')
            try:
                anchor_now, elapsed, cap, now = timing_ledger_guard(root, clock)
            except Exception as exc:
                rc = _terminate_process_group(proc)
                pre_terminated = True
                raise DualRateContractError(
                    f'{label}: timing evidence missing/corrupt/rolled back during '
                    f'child ({exc}); terminated process group rc={rc}') from exc
            if elapsed >= cap:
                try:
                    check_cumulative_timeout(root, clock)
                except RuntimeError:
                    pass
                rc = _terminate_process_group(proc)
                pre_terminated = True
                raise DualRateTimeoutError(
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
        if not pre_terminated and proc.poll() is None:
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
    info = {'fast_input_standardization': None}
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
        if fsig.get('schema') != FAST_CHASE_SCHEMA_VERSION:
            raise RuntimeError('dual-rate F fast payload schema mismatch')
        if list(fsig.get('obs_fields') or []) != list(FAST_CHASE_OBS_FIELDS):
            raise RuntimeError('dual-rate F fast payload observation fields mismatch')
        if fsig.get('obs_dim') != 8 or fsig.get('num_followers') != 2:
            raise RuntimeError('dual-rate F fast payload dimensions mismatch')
        if not (np.isfinite(float(fsig.get('v_min', float('nan'))))
                and np.isfinite(float(fsig.get('v_max', float('nan'))))):
            raise RuntimeError('dual-rate F fast payload speed band non-finite')
        _fast_state_dicts_finite(fast_payload.get('fast_policy_state_dict'),
                                 'fast_policy_state_dict')
        _fast_state_dicts_finite(fast_payload.get('fast_value_state_dict'),
                                 'fast_value_state_dict')
        try:
            fast_std = validate_fast_chase_input_std_metadata(
                fsig.get('input_standardization'), expected_obs_dim=8)
            validate_fast_chase_input_std_state(
                fast_payload.get('fast_policy_state_dict'), fast_std,
                expected_obs_dim=8)
        except ValueError as exc:
            raise RuntimeError(
                f'dual-rate F fast input standardization invalid: {exc}') from exc
        if sig.get('fast_input_std_schema') != fast_std['schema'] or \
                sig.get('fast_input_std_digest') != fast_std['digest']:
            raise RuntimeError(
                'dual-rate F fast input standardization signature mismatch')
        info['fast_input_standardization'] = fast_std
    _fast_state_dicts_finite(payload.get('policy_state_dict'), 'policy_state_dict')
    _fast_state_dicts_finite(payload.get('value_state_dict'), 'value_state_dict')
    return info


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
    try:
        expected_input_std = compute_fast_chase_input_standardization(
            obs[:tr_rows], fields=FAST_CHASE_OBS_FIELDS, split_meta=split_meta)
    except Exception as exc:
        raise RuntimeError(
            f'fast labels input standardization recompute failed: {exc}') from exc
    return {
        'rows': n, 'steps': steps,
        'train_counts': expected_train,
        'holdout_counts': expected_holdout,
        'endpoint_generalization': expected_generalization,
        'holdout_endpoint_samples': expected_holdout['top_endpoint'],
        'input_standardization': expected_input_std,
        'labels_sha256': canonical_arrays_sha256({
            k: labels[k] for k in required}),
    }


def _assert_fast_input_std_matches(expected, stored, label):
    if not isinstance(stored, dict):
        raise RuntimeError(f'{label}: input standardization metadata missing')
    try:
        stored_valid = validate_fast_chase_input_std_metadata(stored)
    except ValueError as exc:
        raise RuntimeError(f'{label}: input standardization invalid: {exc}') from exc
    if stored_valid.get('digest') != expected.get('digest'):
        raise RuntimeError(f'{label}: input standardization digest mismatch')
    scalar_keys = (
        'schema', 'fields', 'obs_dim', 'stat_dtype', 'std_ddof', 'scale_floor',
        'normalization_precision', 'n_train_rows', 'train_row_slice',
        'holdout_start_row', 'constant_columns', 'scale_floored_columns',
        'split_schema', 'num_followers', 'block_steps', 'n_blocks',
        'split_block', 'train_fraction', 'total_steps', 'total_rows',
        'holdout_start_step', 'holdout_row_slice',
    )
    for key in scalar_keys:
        if stored_valid.get(key) != expected.get(key):
            raise RuntimeError(
                f'{label}: input standardization {key} mismatch')
    for key in ('mean', 'std', 'scale'):
        got = np.asarray(stored_valid.get(key), dtype=np.float64)
        want = np.asarray(expected.get(key), dtype=np.float64)
        if got.shape != want.shape or not np.allclose(
                got, want, rtol=0.0, atol=1e-12):
            raise RuntimeError(
                f'{label}: input standardization {key} mismatch vs raw training split')
    return stored_valid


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
    payload_info = _validate_checkpoint_payload(arm, payload)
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
        expected_std = label_info['input_standardization']
        stored_std = _assert_fast_input_std_matches(
            expected_std, payload_info['fast_input_standardization'],
            'dual-rate F checkpoint')
        if judge.get('fast_chase_bc_endpoint_generalization') != label_info[
                'endpoint_generalization']:
            raise RuntimeError('dual-rate F endpoint generalization marker mismatch')
        fast_meta = _read_json(arm_dir / 'bc_fast_judge.json')
        if fast_meta.get('draft_only') is not True or fast_meta.get(
                'approved') is not False:
            raise RuntimeError('dual-rate F fast judge artifact must be draft-only')
        if (fast_meta.get('proposed_gate') or {}).get('pass') is not True:
            raise RuntimeError('dual-rate F fast judge artifact gate mismatch')
        if judge.get('fast_chase_input_standardization') is None:
            raise RuntimeError(
                'dual-rate F judge: input standardization metadata missing')
        _assert_fast_input_std_matches(
            expected_std, judge.get('fast_chase_input_standardization'),
            'dual-rate F judge')
        if fast_meta.get('fast_chase_input_standardization') is None:
            raise RuntimeError(
                'dual-rate F fast judge: input standardization metadata missing')
        _assert_fast_input_std_matches(
            expected_std, fast_meta.get('fast_chase_input_standardization'),
            'dual-rate F fast judge')
        collect_meta = _read_json(arm_dir / 'bc_collect.done.json')
        if collect_meta.get('fast_chase_input_standardization') is None:
            raise RuntimeError(
                'dual-rate F collect: input standardization metadata missing')
        _assert_fast_input_std_matches(
            expected_std, collect_meta.get('fast_chase_input_standardization'),
            'dual-rate F collect')
        rng_doc = _read_json(arm_dir / 'bc_fit_rng.json')
        fit_rng = rng_doc.get('fast_chase_bc_fit_rng') or {}
        if fit_rng.get('rng_isolated') is not True or \
                fit_rng.get('pre_fit_rng_state') != fit_rng.get('post_fit_rng_state'):
            raise RuntimeError('dual-rate F bc_fit_rng artifact mismatch')
        info.update({
            'endpoint_generalization': label_info['endpoint_generalization'],
            'holdout_endpoint_samples': label_info['holdout_endpoint_samples'],
            'fast_labels_sha256': label_info['labels_sha256'],
            'fast_input_std_digest': stored_std['digest'],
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
        n = report.get('steps')
        completed = (isinstance(n, int) and not isinstance(n, bool)
                     and 0 < n <= 31500
                     and float(report.get('endpoint_m', -1.0)) >= 49600.0
                     and bool(report.get('completed')) is True)
        peak = float(m.get('peak_coupler_kN', 0.0))
        band = float(m.get('band_rate', 0.0))
        rear = int(m.get('rear_end_steps', 1))
        gap_min = float(m.get('gap_min_m', 0.0))
    except (TypeError, ValueError):
        return False
    return bool(route_complete and completed
                and 0.0 < peak <= 1500.0 and band >= 0.90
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
    try:
        _ext.validate_approval_binding(root, approval)
    except Exception as exc:
        problems.append(str(exc))
    try:
        _ext.validate_criteria_binding(root, criteria)
    except Exception as exc:
        problems.append(str(exc))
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
    validate_pair_marker(root, group, require=True)
    for arm in DUAL_RATE_ARMS:
        verify_dual_rate_eval(root, arm, 'bc', require_marker=True)
    approval = approval_status(root)
    if not approval['ok']:
        raise RuntimeError(
            'missing approval/criteria artifacts: ' + '; '.join(approval['problems']))
    if _ext.is_extension_root(root):
        _ext.validate_source(root)
        _ext.validate_target_copied(root)
        _ext.validate_approval_binding(root, approval['approval'])
        _ext.validate_criteria_binding(root, approval['criteria'])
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
    if ep not in _ext.update_points_for_root(root):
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
    if name not in _ext.eval_points_for_root(root):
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
    if report.get('completed') is not True or not (0 < n <= 31500):
        raise RuntimeError(
            f'{arm}/{name}: completion/step gate failed (completed={report.get("completed")!r}, n={n})')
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
    for name in _ext.eval_points_for_root(root):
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


def _own_bc_cue(metrics_by_point, arm, root=None):
    points = list(_ext.eval_points_for_root(root)) if root is not None else list(DUAL_RATE_EVAL_POINTS)
    update_points = tuple(_ext.update_points_for_root(root)) if root is not None else DUAL_RATE_UPDATE_POINTS
    required = points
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
    for ep in update_points:
        m = pts[f'fixed_ep{ep:02d}']
        rel[str(ep)] = (g0 - m['gap_err_mean_abs_m']) / g0
    last_two = update_points[-2:]
    last_improve = {
        str(ep): pts[f'fixed_ep{ep:02d}']['gap_err_mean_abs_m'] < g0
        for ep in last_two
    }
    pair_and_missing_not_worse = {}
    for ep in last_two:
        m = pts[f'fixed_ep{ep:02d}']
        pair_and_missing_not_worse[str(ep)] = all(
            m['pair_mae_m'][i] <= bc['pair_mae_m'][i] + 1e-12
            and m['pair_missing_steps'][i] <= bc['pair_missing_steps'][i]
            for i in range(2))
    median_rel = float(np.median([rel[str(ep)] for ep in update_points]))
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


def _absolute_gate(metrics_by_point, criteria, root=None):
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
    update_points = tuple(_ext.update_points_for_root(root)) if root is not None else DUAL_RATE_UPDATE_POINTS
    for ep in update_points:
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
    points_for_root = list(_ext.eval_points_for_root(root))
    update_points = tuple(_ext.update_points_for_root(root))
    metrics_by_point = {arm: {} for arm in DUAL_RATE_ARMS}
    for name in points_for_root:
        for arm in DUAL_RATE_ARMS:
            metrics_by_point[arm][name] = _arm_eval_metrics(root, arm, name)
    missing = []
    for name in points_for_root:
        for arm in DUAL_RATE_ARMS:
            if metrics_by_point[arm][name] is None:
                missing.append(f'{arm}/{name}')
    safety_failure = []
    for name in points_for_root:
        for arm in DUAL_RATE_ARMS:
            m = metrics_by_point[arm][name]
            if m is not None and not m['safety_ok']:
                safety_failure.append(f'{arm}/{name}')
    own_bc = {arm: _own_bc_cue(metrics_by_point, arm, root=root) for arm in DUAL_RATE_ARMS}
    f_vs_r = {
        'available': False,
        'reason': 'missing_measurement' if missing else None,
        'draft_cue': False,
        'positive_cue': False,
        'deltas': {},
        'median_delta': None,
        'n_distinguishable': 0,
        'distinguishable_deltas_all_negative': None,
        'absolute_gate': _absolute_gate(metrics_by_point, criteria, root=root),
        'criterion_label': ('DRAFT_PENDING_OWNER_D3/D6: delta=(gap_F-gap_R)/gap_R; '
                            '>=3/4 |delta|>5%; all distinguishable deltas negative; '
                            'median delta < -5%; separate pre-approved absolute gate'),
        'draft_only': True,
        'approved': False,
    }
    if not missing:
        deltas = {}
        all_denom_ok = True
        for ep in update_points:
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
            vals = [deltas[str(ep)] for ep in update_points]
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
                     for name in points_for_root},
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
