"""E4 local paired dual-rate experiment coordinator (F learned fast / R rule fast).

Offline acceptance-ready coordinator; this module does NOT register tasks,
start cloud resources, or run real training by itself.  Real launches require
owner approval + criteria + launch receipts.  Synthetic acceptance injects a
fake collector and synthetic weights through this same scheduling entry point.

Key invariants:
  * exactly one coordinator per tag (exclusive ``run.lock`` + ``started``);
  * immutable ``launch_anchor.json`` created on first start; cumulative wall
    clock is always measured from it and never reset by resume;
  * serial arms F then R; no arm waits for a non-running peer;
  * arms stop independently after collection, fitting, frozen BC evaluation,
    or full update+fixed evaluations;
  * verified BC checkpoints/artifacts/evaluations are never overwritten on
    resume;
  * failures block later stages; interruption can be resumed;
  * approval/criteria artifacts are required before any PPO/update stage;
  * all judgment outputs are draft-only.
"""
import argparse
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.trainer import dual_rate_e4 as e4  # noqa: E402
from src.trainer import dual_rate_extension as ext  # noqa: E402
from src.trainer.config_schema import cfg_to_dict, parse_experiment_yaml  # noqa: E402
from src.trainer.dual_rate_e4 import (  # noqa: E402
    DRAFT_ONLY, DUAL_RATE_ARMS, DUAL_RATE_EVAL_POINTS,
    DUAL_RATE_TAG_RE, approval_status, assert_update_stage_allowed,
    check_cumulative_timeout, dual_rate_pair, guard_dispatch,
    supervise_process, verify_dual_rate_bc_arm, verify_dual_rate_bc_group,
    verify_dual_rate_eval, write_draft_judgment, write_eval_markers,
)
from src.trainer.pilot_resume import (  # noqa: E402
    checkpoint_for_ep, history_rows, latest_completed_ep,
)
from src.trainer.reward_pilot import (  # noqa: E402
    design, evaluate_checkpoint, validate_config,
)

ROOT_BASE = Path('outputs/checkpoints/formation_10kt_1plus108')
EVAL_NAMES = DUAL_RATE_EVAL_POINTS
WALL_CAP_HOURS = 12.0
STOP_AFTER_CHOICES = ('collect', 'fit', 'bc_eval', 'full')
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_STOP = 3
EXIT_TIMEOUT = 4
EXIT_REJECTED = 5
_STAGE_ORDER = {'collect': 0, 'fit': 1, 'bc_eval': 2, 'full': 3}
_THREAD_ENV = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
               'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')


class PairInterrupted(RuntimeError):
    """Resumable interruption marker (distinct from non-interruption failure)."""


def _validate_arm_marker(root, arm, data, marker_name):
    root = Path(root)
    if not isinstance(data, dict) or set(data.keys()) != {
            'arm', 'stage', 'at', 'files'}:
        raise RuntimeError(
            f'{arm}: verified BC marker fields incomplete/extra: {marker_name}')
    if data.get('arm') != arm or data.get('stage') != 'fit':
        raise RuntimeError(f'{arm}: verified BC marker arm/stage mismatch')
    files = data.get('files')
    expected = set(_arm_artifact_names(arm))
    if not isinstance(files, dict) or set(files.keys()) != expected:
        raise RuntimeError(f'{arm}: verified BC marker files incomplete/extra')
    _verify_marker_files(root, marker_name, root / arm)
    return data


def _validate_resume_state(root, stop_after, resume):
    """Read-only persisted-state gate before any resume/fresh dispatch."""
    root = Path(root)
    states = {arm: e4.dual_arm_artifact_state(root, arm)
              for arm in DUAL_RATE_ARMS}
    pair_exists = (root / 'bc_pair_verified.json').exists()
    stops = sorted(p.name for p in root.glob('STOPPED_AFTER_*'))
    if not resume:
        bad = [f'{arm}:{states[arm]["state"]}' for arm in DUAL_RATE_ARMS
               if states[arm]['state'] != 'clean']
        if (root / 'handoff_verified.json').exists():
            bad.append('root:handoff_verified.json')
        if bad or pair_exists or stops or (root / 'stage_stop.json').exists():
            raise RuntimeError(
                'existing arm/stop/pair artifacts present; refusing fresh launch '
                f'({bad}, pair={pair_exists}, stops={stops})')
        return
    bad = [f'{arm}:{states[arm]["state"]}' for arm in DUAL_RATE_ARMS
           if states[arm]['state'] in ('partial', 'contradictory')]
    if bad:
        raise RuntimeError(
            'partial/incomplete BC/collect artifacts present '
            f'({bad}); refusing resume/dispatch and preserving artifacts')
    fit_states = ('fit_marked', 'fit_complete')
    if stop_after == 'collect':
        if pair_exists or any(states[a]['state'] in fit_states
                              for a in DUAL_RATE_ARMS):
            raise RuntimeError(
                'refusing resume to collect after fit artifacts/markers exist')
    else:
        collected = [a for a in DUAL_RATE_ARMS
                     if states[a]['state'] == 'collect_marked']
        if collected:
            raise RuntimeError(
                f'{collected[0]}: resume from a collect-stage stop cannot fit '
                'saved data yet; refusing to overwrite verified collection '
                'artifacts')
    for arm in DUAL_RATE_ARMS:
        if states[arm]['state'] == 'fit_marked':
            marker_name = f'arm_bc_verified.{arm}.json'
            data = _verify_marker_files(root, marker_name, root / arm)
            _validate_arm_marker(root, arm, data, marker_name)
    if pair_exists:
        if any(states[a]['state'] not in fit_states for a in DUAL_RATE_ARMS):
            raise RuntimeError(
                'bc_pair_verified.json exists without complete fit artifacts '
                'on both arms; refusing resume')
        group = verify_dual_rate_bc_group(root)
        e4.validate_pair_marker(root, group, require=True)
    return states


def _load_anchor_and_check_rollback(root, auth, clock=None):
    root = Path(root)
    with e4.timing_ledger_lock(root, exclusive=False):
        try:
            anchor = _read_json(root / 'launch_anchor.json')
        except Exception as exc:
            raise e4.DualRateContractError('invalid launch_anchor.json') from exc
        e4.validate_anchor_authorization(anchor, auth)
        now = float(clock() if clock is not None else time.time())
        if not math.isfinite(now):
            raise e4.DualRateContractError('clock value is not finite')
        if now < float(anchor['created_epoch']) - 1e-6:
            raise e4.DualRateContractError(
                'clock is earlier than immutable launch_anchor created_epoch; '
                'refusing fabricated delay/rollback')
        e4._validate_elapsed_continuity_locked(root, anchor, now)
    return anchor, now


def _now_iso(now=None):
    ts = time.time() if now is None else float(now)
    return datetime.fromtimestamp(ts).astimezone().isoformat()


def _atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def _atomic_json(path, payload):
    _atomic_text(path, json.dumps(payload, ensure_ascii=False, indent=2,
                                  allow_nan=False))


def _create_json_exclusive(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2,
                                allow_nan=False))


def _read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _sha256_file(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def input_hashes(root):
    """Extended frozen input manifest for dual-rate launches."""
    return e4.collected_input_hashes(root)


def _abs_root(root):
    path = Path(root)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def _config_root(root, synthetic):
    root = Path(root)
    if synthetic:
        return root
    project = ROOT.resolve()
    try:
        rel = root.resolve().relative_to(project)
    except ValueError as exc:
        raise e4.DualRateContractError(
            'dual-rate output root must stay inside the deployment root') from exc
    return rel


@contextmanager
def _deployment_cwd():
    old = Path.cwd()
    os.chdir(str(ROOT))
    try:
        yield
    finally:
        os.chdir(str(old))


def _default_root_base():
    override = os.environ.get('DUAL_RATE_ROOT_BASE', '').strip()
    if override:
        p = Path(override)
        return p if p.is_absolute() else (ROOT / p)
    return ROOT / ROOT_BASE


def _run(*args):
    subprocess.run([sys.executable, *map(str, args)], check=True,
                   cwd=str(ROOT))


def _run_preflight(root):
    for arm in DUAL_RATE_ARMS:
        path = root / arm / 'experiment.yaml'
        _run('scripts/check_start_conditions.py', '--experiment', path)
        _run('scripts/check_env_cfg_effectiveness.py', path)
    _run('scripts/probes/collect_env_fingerprint.py', '--label', root.name,
         '--out', root / 'fingerprint.json')


def prepare(root, *, synthetic=False, clock=None):
    """Preflight only; writes configs/gate.ok/inputs.json, never registers tasks."""
    root = _abs_root(root)
    if dual_rate_pair(root) != DUAL_RATE_ARMS:
        raise ValueError('dual-rate prepare requires dual_rate_e_pair_s2_ root')
    if synthetic:
        resolved = str(root.resolve())
        real_root = str((ROOT / 'outputs/checkpoints').resolve())
        if resolved.startswith(real_root):
            raise RuntimeError(
                'synthetic prepare is restricted to temporary non-outputs dirs')
    else:
        try:
            root.relative_to(ROOT.resolve())
        except ValueError as exc:
            raise e4.DualRateContractError(
                'dual-rate output root must stay inside the deployment root') from exc
    info = e4.collect_runtime_version()
    problem = e4.runtime_version_problem(info)
    if problem:
        raise e4.DualRateContractError(f'runtime version check failed: {problem}')
    if str(info.get('deployment_root')) != str(ROOT.resolve()):
        raise e4.DualRateContractError(
            'runtime deployment root does not match code deployment')
    with _deployment_cwd():
        root.mkdir(parents=True, exist_ok=False)
        cfg_root = _config_root(root, synthetic)
        for arm in DUAL_RATE_ARMS:
            path = root / arm / 'experiment.yaml'
            path.parent.mkdir(parents=True)
            raw = design(cfg_root, arm, parallel=True)
            path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding='utf-8')
            cfg = parse_experiment_yaml(path)
            validate_config(cfg)
            expected_supply = 'learned' if arm == 'F' else 'rule'
            if (cfg.env_cfg.get('follower_chase_fast_policy') is not True
                    or cfg.env_cfg.get('follower_chase_fast_supply') != expected_supply
                    or cfg.env_cfg.get('follower_traction_handoff') is not True
                    or cfg.env_cfg.get('formation_relative_speed_obs') is not False
                    or cfg.env_cfg.get('ab_request_mode') != 'continuous'):
                raise RuntimeError(f'{arm}: dual-rate configuration mismatch')
            arm_dir = (root / arm).resolve()
            if (Path(cfg.checkpoint_dir).resolve() != arm_dir
                    or Path(cfg.results_dir).resolve() != arm_dir / 'results'
                    or Path(cfg.figures_dir).resolve() != arm_dir / 'figures'):
                raise RuntimeError(f'{arm}: dual-rate directory isolation mismatch')
        f_raw = cfg_to_dict(parse_experiment_yaml(root / 'F' / 'experiment.yaml'))
        r_raw = cfg_to_dict(parse_experiment_yaml(root / 'R' / 'experiment.yaml'))
        f_raw.pop('name', None)
        r_raw.pop('name', None)
        f_raw.pop('dirs', None)
        r_raw.pop('dirs', None)
        f_raw['env_cfg'].pop('follower_chase_fast_supply', None)
        r_raw['env_cfg'].pop('follower_chase_fast_supply', None)
        if f_raw != r_raw:
            raise RuntimeError('dual-rate F/R configs differ outside allowed fast supply')
        if not synthetic:
            _run_preflight(root)
        else:
            _atomic_json(root / 'synthetic_acceptance.json', {
                'synthetic_acceptance': True,
                'preflight_skipped': True,
                'scope': 'offline synthetic acceptance only; never a real launch',
                'created_at': _now_iso(clock() if clock else None),
            })
        _atomic_json(root / 'prepared.json', {
            'tag': root.name,
            'scope': ('offline synthetic acceptance only' if synthetic else
                      'preflight only; separate owner approval, criteria and '
                      'on-demand task registration required'),
            'status': 'DRAFT_ONLY_NOT_APPROVED',
            'arms': list(DUAL_RATE_ARMS),
            'arm_definition': {
                'F': 'learned fast-chase supply; composite slow+fast checkpoint',
                'R': 'same-interface rule fast-chase supply; slow-only checkpoint',
            },
            'budget_per_arm': '20 updates x 4 env x 31500 steps',
            'wall_cap_hours': WALL_CAP_HOURS,
            'runtime_version': info,
            'deployment_root': str(ROOT.resolve()),
            'cloud_cost': 0,
            'synthetic_acceptance': bool(synthetic),
            'preflight_skipped': bool(synthetic),
            'requires_before_update': [
                'owner_approval.json owner_approved=true criteria_approved=true',
                'criteria.json approved=true status not DRAFT',
                'both BC checkpoints verified and frozen BC eval complete',
            ],
            'scheduler_draft': 'DRAFT_ONLY_NOT_REGISTERED',
            'prepared_at': _now_iso(clock() if clock else None),
        })
        _atomic_json(root / 'inputs.json', input_hashes(root))
        _atomic_text(root / 'gate.ok', 'dual-rate E4 preflight passed (draft)\n')
    return {'root': str(root), 'arms': list(DUAL_RATE_ARMS),
            'inputs': len(_read_json(root / 'inputs.json'))}


def prepare_extension(root, source_tag_or_root, *, synthetic=False, clock=None):
    """Prepare a source-bound ep20->ep40 continuation tag (new three dirs).

    The source tag remains read-only; copied frozen artifacts and the ep20 full
    state are digest-bound in extension.json.  No task is registered here.
    """
    with _deployment_cwd():
        return _prepare_extension_inner(
            root, source_tag_or_root, synthetic=synthetic, clock=clock)


def _prepare_extension_inner(root, source_tag_or_root, *, synthetic=False, clock=None):
    root = _abs_root(root)
    if not re.fullmatch(e4.DUAL_RATE_TAG_RE, root.name):
        raise e4.DualRateContractError(
            'extension target requires dual_rate_e_pair_s2_<timestamp> tag')
    if root.exists():
        raise RuntimeError(f'extension target root already exists: {root}')
    if not synthetic:
        try:
            root.relative_to(ROOT.resolve())
        except ValueError as exc:
            raise e4.DualRateContractError(
                'extension output root must stay inside deployment root') from exc
    info = e4.collect_runtime_version()
    problem = e4.runtime_version_problem(info)
    if problem:
        raise e4.DualRateContractError(f'runtime version check failed: {problem}')
    if str(info.get('deployment_root')) != str(ROOT.resolve()):
        raise e4.DualRateContractError(
            'runtime deployment root does not match code deployment')
    src = Path(source_tag_or_root)
    if not src.is_absolute():
        src = _default_root_base() / src
    src = src.resolve()
    if src == root or src in root.parents or root in src.parents:
        raise e4.DualRateContractError(
            'extension source and target roots must be distinct/non-nested')
    parts = ext.collect_source_files(src)
    manifest = ext.extension_manifest_payload(
        root=root, source_root=src, **parts)
    root.mkdir(parents=True, exist_ok=False)
    _atomic_json(root / 'extension.json', manifest)
    cfg_root = _config_root(root, synthetic)
    for arm in DUAL_RATE_ARMS:
        path = root / arm / 'experiment.yaml'
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = design(cfg_root, arm, parallel=True)
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding='utf-8')
        cfg = parse_experiment_yaml(path)
        validate_config(cfg)
        expected_supply = 'learned' if arm == 'F' else 'rule'
        if (int(cfg.episodes) != ext.TARGET_EPISODE or
                cfg.env_cfg.get('follower_chase_fast_policy') is not True
                or cfg.env_cfg.get('follower_chase_fast_supply') != expected_supply
                or cfg.env_cfg.get('follower_traction_handoff') is not True
                or cfg.env_cfg.get('formation_relative_speed_obs') is not False
                or cfg.env_cfg.get('ab_request_mode') != 'continuous'):
            raise RuntimeError(f'{arm}: extension configuration mismatch')
        arm_dir = (root / arm).resolve()
        if (Path(cfg.checkpoint_dir).resolve() != arm_dir
                or Path(cfg.results_dir).resolve() != arm_dir / 'results'
                or Path(cfg.figures_dir).resolve() != arm_dir / 'figures'):
            raise RuntimeError(f'{arm}: extension directory isolation mismatch')
    f_raw = cfg_to_dict(parse_experiment_yaml(root / 'F' / 'experiment.yaml'))
    r_raw = cfg_to_dict(parse_experiment_yaml(root / 'R' / 'experiment.yaml'))
    for d in (f_raw, r_raw):
        d.pop('name', None)
        d.pop('dirs', None)
        d['env_cfg'].pop('follower_chase_fast_supply', None)
    if f_raw != r_raw:
        raise RuntimeError('extension F/R configs differ outside allowed fast supply')
    if not synthetic:
        _run_preflight(root)
    else:
        _atomic_json(root / 'synthetic_acceptance.json', {
            'synthetic_acceptance': True,
            'preflight_skipped': True,
            'scope': 'offline synthetic acceptance only; never a real launch',
            'created_at': _now_iso(clock() if clock else None),
        })
    from src.trainer.dual_rate_chain import copy_verified_file
    for arm in DUAL_RATE_ARMS:
        for rel, digest in sorted(manifest['target_copied_artifacts'][arm].items()):
            src_path = src / rel
            dst_path = root / rel
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            copy_verified_file(src_path, dst_path, digest)
    # Rebuild target BC group/markers and baseline BC eval markers from bytes.
    group = verify_dual_rate_bc_group(root)
    now_iso = _now_iso(clock() if clock else None)
    for arm in DUAL_RATE_ARMS:
        _atomic_json(root / f'arm_bc_verified.{arm}.json', {
            'arm': arm, 'stage': 'fit', 'at': now_iso,
            'files': _fingerprint_files(root / arm, _arm_artifact_names(arm)),
        })
    _atomic_json(root / 'bc_pair_verified.json', group)
    for arm in DUAL_RATE_ARMS:
        ev = e4.verify_dual_rate_eval(root, arm, 'bc', require_marker=False)
        e4.write_eval_markers(root, arm, 'bc', ev)
        e4.verify_dual_rate_eval(root, arm, 'bc', require_marker=True)
    ext.validate_source(root)
    ext.validate_target_copied(root, full_hash=True)
    _atomic_json(root / 'prepared.json', {
        'tag': root.name,
        'scope': ('extension offline synthetic acceptance only' if synthetic else
                  'extension preflight only; separate owner approval, criteria and '
                  'on-demand task registration required'),
        'status': 'DRAFT_ONLY_NOT_APPROVED',
        'arms': list(DUAL_RATE_ARMS),
        'budget_per_arm': '20 new updates (ep21-40) x 4 env x 31500 steps; total target 40',
        'wall_cap_hours': WALL_CAP_HOURS,
        'runtime_version': info,
        'deployment_root': str(ROOT.resolve()),
        'extension': {
            'schema': ext.EXTENSION_SCHEMA,
            'source_tag': manifest['source_tag'],
            'source_root': manifest['source_root'],
            'source_commit': manifest['source_commit'],
            'resume_episode': ext.RESUME_EPISODE,
            'target_episode': ext.TARGET_EPISODE,
            'update_points': list(ext.UPDATE_POINTS),
            'eval_points': list(ext.EVAL_POINTS),
            'manifest_sha256': ext.manifest_sha256(root),
        },
        'cloud_cost': 0,
        'synthetic_acceptance': bool(synthetic),
        'preflight_skipped': bool(synthetic),
        'prepared_at': _now_iso(clock() if clock else None),
    })
    _atomic_json(root / 'inputs.json', input_hashes(root))
    _atomic_text(root / 'gate.ok', 'dual-rate extension preflight passed (draft)\n')
    return {'root': str(root), 'arms': list(DUAL_RATE_ARMS),
            'inputs': len(_read_json(root / 'inputs.json')),
            'extension_manifest_sha256': ext.manifest_sha256(root)}


def _ensure_extension_ready(root, clock):
    root = Path(root)
    ext.validate_source(root)
    ext.validate_target_copied(root)
    group = verify_dual_rate_bc_group(root)
    e4.validate_pair_marker(root, group, require=True)
    for arm in DUAL_RATE_ARMS:
        e4.validate_bc_arm_marker(root, arm)
    return group


def _acquire_lock(root):
    root = Path(root)
    lock_path = root / 'run.lock'
    existed = lock_path.exists()
    handle = open(lock_path, 'a+', encoding='utf-8')
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise RuntimeError(
            'dual-rate coordinator already active for this tag '
            '(exclusive run.lock busy)') from exc
    handle._reward_preexisting_lock = existed
    return handle


def _record_lock_pid(handle):
    handle.seek(0)
    handle.truncate()
    handle.write(f'{os.getpid()}\n')
    handle.flush()


def _ensure_launch_anchor(root, clock, auth=None, cap_hours=None):
    path = Path(root) / 'launch_anchor.json'
    if path.is_file():
        anchor = _read_json(path)
        if anchor.get('tag') != Path(root).name:
            raise RuntimeError('launch_anchor tag mismatch')
        if not isinstance(anchor.get('created_epoch'), (int, float)):
            raise RuntimeError('launch_anchor created_epoch invalid')
        if auth is not None:
            e4.validate_anchor_authorization(anchor, auth)
        return anchor
    now = float(clock())
    approved_cap = None if auth is None else float(auth['wall_cap_hours'])
    cap_h = float(approved_cap if approved_cap is not None else
                  (WALL_CAP_HOURS if cap_hours is None else cap_hours))
    anchor = {
        'tag': Path(root).name,
        'created_at': _now_iso(now),
        'created_epoch': now,
        'wall_cap_hours': cap_h,
        'wall_cap_s': cap_h * 3600.0,
        'immutable': True,
    }
    if auth is not None:
        anchor.update({
            'arms': list(DUAL_RATE_ARMS),
            'approved_commit': auth['approved_commit'],
            'approved_stop_after': auth['approved_stop_after'],
            'deployment_root': auth['runtime_version']['deployment_root'],
        })
        if auth.get('handoff') is not None:
            timing = e4.handoff_effective_timing(auth['handoff'], now=now)
            anchor['handoff'] = e4.handoff_anchor_payload(
                auth['handoff'], timing)
        if auth.get('chain_handoff') is not None:
            from src.trainer import dual_rate_chain as _chain_mod
            timing = _chain_mod.chain_timing(auth['chain_handoff'], now=now)
            anchor['chain_handoff'] = _chain_mod.chain_anchor_payload(
                auth['chain_handoff'], timing)
    _create_json_exclusive(path, anchor)
    return anchor


def _check_cumulative_timeout(root, clock):
    return check_cumulative_timeout(root, clock)


def _fingerprint_files(arm_dir, names):
    return {name: _sha256_file(Path(arm_dir) / name)
            for name in sorted(names) if (Path(arm_dir) / name).is_file()}


def _arm_artifact_names(arm):
    base = ['bc_slow_data.npz', 'bc_weight_stats.json', 'bc_collect.done.json']
    if arm == 'F':
        base += ['bc_fast_labels.npz', 'bc_fast_split.json',
                 'bc_fast_judge.json', 'bc_fit_rng.json']
    return base + ['bc_warmstart.pt', 'bc_warmstart_judge.json']


def _verify_marker_files(root, marker_name, expected_arm_dir=None):
    marker = Path(root) / marker_name
    if not marker.is_file():
        return None
    data = _read_json(marker)
    files = data.get('files') or {}
    base = Path(expected_arm_dir) if expected_arm_dir else Path(root)
    for name, digest in files.items():
        path = base / name
        if not path.is_file():
            raise RuntimeError(
                f'verified artifact missing on resume: {marker_name}:{name}')
        if _sha256_file(path) != digest:
            raise RuntimeError(
                f'verified artifact changed on resume: {marker_name}:{name}')
    return data


def _quarantine_incomplete_eval(arm_dir, name):
    """Preserve interrupted/incomplete eval artifacts instead of deleting them."""
    arm_dir = Path(arm_dir)
    folder = arm_dir / 'eval' / name
    report = arm_dir / 'eval' / f'{name}.json'
    if not folder.exists() and not report.exists():
        return None
    qdir = arm_dir / 'eval' / 'quarantine'
    qdir.mkdir(parents=True, exist_ok=True)
    idx = 1
    while (qdir / f'{name}.{idx:03d}').exists():
        idx += 1
    dest = qdir / f'{name}.{idx:03d}'
    dest.mkdir()
    if folder.exists():
        shutil.move(str(folder), str(dest / name))
    if report.exists():
        shutil.move(str(report), str(dest / f'{name}.json'))
    return dest


def _call_under_dispatch(root, *, kind, arm, stage, clock, fn,
                         eval_point=None, ep=None, checkpoint=None):
    """Bind one scheduler dispatch record to a worker/evaluator invocation."""
    record = e4.begin_dual_dispatch(
        root, kind=kind, arm=arm, stage=stage, eval_point=eval_point,
        ep=ep, checkpoint=checkpoint, clock=clock)
    token = record['token']
    previous = os.environ.get(e4.DISPATCH_ENV)
    os.environ[e4.DISPATCH_ENV] = token
    try:
        return fn()
    finally:
        if previous is None:
            os.environ.pop(e4.DISPATCH_ENV, None)
        else:
            os.environ[e4.DISPATCH_ENV] = previous
        e4.end_dual_dispatch(root, token)


def _verify_or_adopt_eval(root, arm, name, evaluator, clock, cfg=None):
    """Shared eval check: verified files immutable; complete unmarked adopt."""
    root = Path(root)
    arm_dir = root / arm
    marker = root / f'eval_verified.{arm}.{name}.json'
    bc_marker = root / f'bc_evaluated.{arm}.json'
    exists_any = marker.is_file() or (name == 'bc' and bc_marker.is_file())
    if exists_any:
        evidence = verify_dual_rate_eval(
            root, arm, name, require_marker=False)
        # Existing verified markers are immutable; only a missing companion
        # marker may be written if the evidence itself verified unchanged.
        if not marker.is_file() or (name == 'bc' and not bc_marker.is_file()):
            write_eval_markers(root, arm, name, evidence)
        verify_dual_rate_eval(root, arm, name, require_marker=True)
        return evidence
    folder = arm_dir / 'eval' / name
    report = arm_dir / 'eval' / f'{name}.json'
    required = [report, folder / 'result.json',
                folder / 'trajectory.npz', folder / 'intervals.json']
    if any(p.exists() for p in required):
        if all(p.is_file() and p.stat().st_size > 0 for p in required):
            # Complete-looking but unverified/invalid evidence is retained
            # and rejected, never silently overwritten.
            evidence = verify_dual_rate_eval(
                root, arm, name, require_marker=False)
            write_eval_markers(root, arm, name, evidence)
            return evidence
        # Partial/incomplete unverified output: preserve (quarantine) and rerun.
        _quarantine_incomplete_eval(arm_dir, name)
    guard_dispatch(root, clock)
    cfg = cfg or parse_experiment_yaml(arm_dir / 'experiment.yaml')
    if name == 'bc':
        ep, filename = 0, 'bc_warmstart.pt'
    else:
        ep = int(name[8:])
        ckpt = checkpoint_for_ep(arm_dir, ep)
        if ckpt is None:
            raise RuntimeError(
                f'{arm}: periodic checkpoint for ep{ep} missing before evaluation')
        filename = Path(ckpt).name
    dispatch_stage = 'bc_eval' if name == 'bc' else 'full'
    _call_under_dispatch(
        root, kind='eval', arm=arm, stage=dispatch_stage, eval_point=name,
        ep=ep, checkpoint=Path(filename).name, clock=clock,
        fn=lambda: evaluator(cfg, ep, filename))
    evidence = verify_dual_rate_eval(root, arm, name, require_marker=False)
    if not marker.is_file() or (name == 'bc' and not bc_marker.is_file()):
        write_eval_markers(root, arm, name, evidence)
    verify_dual_rate_eval(root, arm, name, require_marker=True)
    return evidence


def _write_exit_code(root, arm, rc):
    _atomic_text(Path(root) / arm / 'results' / 'exit_code.txt', f'{int(rc)}\n')


def _arm_env():
    env = os.environ.copy()
    for key in _THREAD_ENV:
        env[key] = '1'
    return env


def _history_rows_or_zero(arm_dir):
    arm_dir = Path(arm_dir)
    files = list((arm_dir / 'results').glob('train_history_*.csv')) \
        if (arm_dir / 'results').is_dir() else []
    if not files:
        return 0
    if len(files) != 1:
        return -1
    return int(history_rows(arm_dir))


def _update_resume_args(arm_dir):
    arm_dir = Path(arm_dir)
    latest = int(latest_completed_ep(arm_dir))
    rows = _history_rows_or_zero(arm_dir)
    if rows < 0:
        raise RuntimeError(
            f'{arm_dir.name}: train_history CSV missing/ambiguous; refusing '
            'resume/fallback')
    if latest == 0:
        if rows != 0:
            raise RuntimeError(
                f'{arm_dir.name}: history rows={rows} but no completed RL '
                'checkpoint; refusing fallback to BC weights')
        return ['--resume', str(arm_dir / 'bc_warmstart.pt'),
                '--resume-weights-only']
    if rows != latest:
        raise RuntimeError(
            f'{arm_dir.name}: train_history rows={rows} does not match latest '
            f'checkpoint ep={latest}; refusing fallback to BC weights')
    if ext.is_extension_root(arm_dir.parent):
        _ext_problem = None
        try:
            from types import SimpleNamespace
            probe = SimpleNamespace(
                resume=(str(checkpoint_for_ep(arm_dir, latest))
                        if checkpoint_for_ep(arm_dir, latest) is not None else ''),
                resume_weights_only=False)
            ext.validate_extension_resume_config(probe, arm_dir)
        except Exception as exc:
            _ext_problem = str(exc)
        if _ext_problem:
            raise RuntimeError(f'{arm_dir.name}: invalid extension resume: {_ext_problem}')
    if latest >= ext.target_episodes_for_root(arm_dir.parent):
        raise RuntimeError(
            f'{arm_dir.name}: already completed {latest}/'
            f'{ext.target_episodes_for_root(arm_dir.parent)} updates; refusing '
            'relaunch (missing evaluations must be repaired only)')
    ckpt = checkpoint_for_ep(arm_dir, latest)
    if ckpt is None:
        raise RuntimeError(
            f'{arm_dir.name}: own checkpoint for latest ep={latest} missing')
    return ['--resume', str(ckpt)]


def run_training_stage(root, arm, stage, log_path):
    """Real arm worker: spawns run_training.py under STOP/timeout supervision."""
    root = Path(root)
    arm_dir = root / arm
    stage_env = {'collect': 'collect', 'fit': 'fit', 'update': ''}.get(stage)
    if stage_env is None:
        raise ValueError(f'unknown worker stage: {stage}')
    record = e4.current_worker_dispatch(root, arm, stage)
    env = _arm_env()
    env[e4.DISPATCH_ENV] = record['token']
    env['DUAL_RATE_STAGE'] = stage_env
    cmd = [sys.executable, '-u', 'run_training.py',
           '--experiment', str(arm_dir / 'experiment.yaml')]
    if stage == 'update':
        cmd += _update_resume_args(arm_dir)
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    guard_dispatch(root)
    with log_path.open('a', encoding='utf-8') as stream:
        stream.write(f'\n=== stage {stage} ({_now_iso()}) ===\n')
        stream.flush()
        supervise_process(
            cmd, root=root, stdout=stream, stderr=subprocess.STDOUT,
            env=env, cwd=str(ROOT), label=f'{arm} {stage}',
            write_exit_code=arm_dir / 'worker_exit_code.txt')


def _ensure_collect_done(root, arm, worker, clock):
    root = Path(root)
    arm_dir = root / arm
    marker_name = f'arm_collect_done.{arm}.json'
    existing = _verify_marker_files(root, marker_name, arm_dir)
    if existing is not None:
        if (not isinstance(existing, dict) or existing.get('arm') != arm
                or existing.get('stage') != 'collect'):
            raise RuntimeError(f'{arm}: collect marker arm/stage mismatch')
        required = ['bc_slow_data.npz', 'bc_weight_stats.json',
                    'bc_collect.done.json']
        if arm == 'F':
            required += ['bc_fast_labels.npz', 'bc_fast_split.json']
        files = existing.get('files')
        if not isinstance(files, dict) or set(files.keys()) != set(required):
            raise RuntimeError(f'{arm}: collect marker files incomplete/extra')
        return existing
    state = e4.dual_arm_artifact_state(root, arm)
    if state['state'] != 'clean':
        raise RuntimeError(
            f'{arm}: existing {state["state"]} arm state present; refusing '
            'collect re-dispatch or overwrite')
    if (root / 'bc_pair_verified.json').exists():
        raise RuntimeError(
            f'{arm}: bc_pair_verified.json present; refusing collect re-dispatch')
    guard_dispatch(root, clock)
    log_path = arm_dir / 'console.log'
    _call_under_dispatch(
        root, kind='worker', arm=arm, stage='collect', clock=clock,
        fn=lambda: worker(root, arm, 'collect', log_path))
    guard_dispatch(root, clock)
    required = ['bc_slow_data.npz', 'bc_weight_stats.json', 'bc_collect.done.json']
    if arm == 'F':
        required += ['bc_fast_labels.npz', 'bc_fast_split.json']
    missing = [name for name in required if not (arm_dir / name).is_file()]
    if missing:
        raise RuntimeError(f'{arm}: collect stage missing artifacts: {missing}')
    _atomic_json(root / marker_name, {
        'arm': arm, 'stage': 'collect', 'at': _now_iso(clock()),
        'files': _fingerprint_files(arm_dir, required),
    })
    return _read_json(root / marker_name)


def _ensure_bc_fit(root, arm, worker, clock):
    root = Path(root)
    arm_dir = root / arm
    marker_name = f'arm_bc_verified.{arm}.json'
    existing = _verify_marker_files(root, marker_name, arm_dir)
    if existing is not None:
        _validate_arm_marker(root, arm, existing, marker_name)
        verify_dual_rate_bc_arm(root, arm)
        return existing
    collect_marker = root / f'arm_collect_done.{arm}.json'
    if collect_marker.is_file():
        _verify_marker_files(root, collect_marker.name, arm_dir)
        raise RuntimeError(
            f'{arm}: resume from a collect-stage stop cannot fit saved data yet; '
            'refusing to overwrite verified collection artifacts')
    ckpt = arm_dir / 'bc_warmstart.pt'
    judge = arm_dir / 'bc_warmstart_judge.json'
    if ckpt.is_file() and judge.is_file():
        # Complete artifacts are verified and adopted; never overwrite them.
        # F publishes its single-arm marker immediately; R's marker is only
        # written by _finalize_fit_boundary after the shared two-arm check.
        verify_dual_rate_bc_arm(root, arm)
        guard_dispatch(root, clock)
        payload = {
            'arm': arm, 'stage': 'fit', 'at': _now_iso(clock()),
            'files': _fingerprint_files(arm_dir, _arm_artifact_names(arm)),
        }
        if arm == 'F':
            _atomic_json(root / marker_name, payload)
        return payload
    collect_done = arm_dir / 'bc_collect.done.json'
    if collect_done.is_file():
        raise RuntimeError(
            f'{arm}: resume from a collect-stage stop cannot fit saved data yet; '
            'refusing to overwrite verified collection artifacts')
    present = [name for name in _arm_artifact_names(arm)
               if (arm_dir / name).exists()]
    if present:
        raise RuntimeError(
            f'{arm}: partial/incomplete BC fit artifacts present '
            f'({sorted(present)}); refusing to overwrite or dispatch fit')
    guard_dispatch(root, clock)
    log_path = arm_dir / 'console.log'
    _call_under_dispatch(
        root, kind='worker', arm=arm, stage='fit', clock=clock,
        fn=lambda: worker(root, arm, 'fit', log_path))
    guard_dispatch(root, clock)
    verify_dual_rate_bc_arm(root, arm)
    guard_dispatch(root, clock)
    payload = {
        'arm': arm, 'stage': 'fit', 'at': _now_iso(clock()),
        'files': _fingerprint_files(arm_dir, _arm_artifact_names(arm)),
    }
    if arm == 'F':
        _atomic_json(root / marker_name, payload)
    return payload


def _finalize_fit_boundary(root, clock):
    """Shared normal/adoption fit stop: verify both arms and markers first."""
    root = Path(root)
    group = verify_dual_rate_bc_group(root)
    guard_dispatch(root, clock)
    pair_marker = root / 'bc_pair_verified.json'
    if pair_marker.is_file():
        e4.validate_pair_marker(root, group, require=True)
    for arm in DUAL_RATE_ARMS:
        arm_dir = root / arm
        marker_name = f'arm_bc_verified.{arm}.json'
        marker = root / marker_name
        if marker.is_file():
            data = _verify_marker_files(root, marker_name, arm_dir)
            _validate_arm_marker(root, arm, data, marker_name)
        else:
            payload = {
                'arm': arm, 'stage': 'fit', 'at': _now_iso(clock()),
                'files': _fingerprint_files(arm_dir, _arm_artifact_names(arm)),
            }
            _atomic_json(marker, payload)
    if not pair_marker.is_file():
        _atomic_json(pair_marker, group)
    guard_dispatch(root, clock)
    return group


def _copy_handoff_file(src, dst, expected_sha):
    src = Path(src)
    dst = Path(dst)
    if src.is_symlink() or not src.is_file():
        raise RuntimeError(f'handoff source file missing/alias: {src}')
    if dst.is_symlink() or dst.exists():
        raise RuntimeError(f'handoff target file already exists: {dst}')
    dst.parent.mkdir(parents=True, exist_ok=True)
    source_bytes = src.read_bytes()
    if hashlib.sha256(source_bytes).hexdigest() != expected_sha:
        raise RuntimeError(f'handoff source file digest mismatch: {src}')
    tmp = dst.with_name(f'.{dst.name}.{os.getpid()}.handoff.tmp')
    if tmp.exists() or tmp.is_symlink():
        raise RuntimeError(f'handoff temp file exists: {tmp}')
    with tmp.open('xb') as handle:
        handle.write(source_bytes)
        handle.flush()
        os.fsync(handle.fileno())
    if _sha256_file(tmp) != expected_sha:
        raise RuntimeError(f'handoff copied temp digest mismatch: {tmp}')
    os.replace(tmp, dst)
    if dst.is_symlink() or _sha256_file(dst) != expected_sha:
        raise RuntimeError(f'handoff copied target digest mismatch: {dst}')
    return dst


def _ensure_handoff_ready(root, handoff, clock):
    """Copy 14 verified artifacts byte-for-byte, verify, publish target markers."""
    root = Path(root)
    if (root / 'handoff_verified.json').is_file():
        e4.validate_handoff_receipt(root, handoff)
        return True
    source_root = Path(handoff['source_root'])
    for arm in DUAL_RATE_ARMS:
        for name in e4.handoff_artifact_names(arm):
            guard_dispatch(root, clock)
            _copy_handoff_file(
                source_root / arm / name, root / arm / name,
                handoff['artifact_digests'][arm][name])
    for arm in DUAL_RATE_ARMS:
        for name in e4.handoff_artifact_names(arm):
            path = root / arm / name
            if not path.is_file() or path.is_symlink():
                raise RuntimeError(
                    f'handoff target artifact missing: {arm}/{name}')
            if _sha256_file(path) != handoff['artifact_digests'][arm][name]:
                raise RuntimeError(
                    f'handoff target artifact hash mismatch: {arm}/{name}')
    guard_dispatch(root, clock)
    e4.validate_handoff_source_unchanged(handoff)
    try:
        group = verify_dual_rate_bc_group(root)
    except Exception as exc:
        raise RuntimeError(
            f'handoff target BC verification failed: {exc}') from exc
    if not e4._strict_json_equal(group, handoff['source_bc_group']):
        raise RuntimeError('handoff target BC group differs from source')
    now_iso = _now_iso(clock())
    for arm in DUAL_RATE_ARMS:
        payload = {
            'arm': arm, 'stage': 'fit', 'at': now_iso,
            'files': _fingerprint_files(root / arm, _arm_artifact_names(arm)),
        }
        _atomic_json(root / f'arm_bc_verified.{arm}.json', payload)
    _atomic_json(root / 'bc_pair_verified.json', group)
    receipt = e4.build_handoff_receipt(
        root, handoff, group, created_at=now_iso)
    _atomic_json(root / 'handoff_verified.json', receipt)
    e4.validate_handoff_receipt(root, handoff)
    return True


def _training_progress(arm_dir):
    arm_dir = Path(arm_dir)
    latest = int(latest_completed_ep(arm_dir))
    rows = int(_history_rows_or_zero(arm_dir))
    target = int(ext.target_episodes_for_root(arm_dir.parent))
    if rows < 0:
        raise RuntimeError(
            f'{arm_dir.name}: train_history_*.csv missing or ambiguous')
    if latest == 0:
        if rows != 0:
            raise RuntimeError(
                f'{arm_dir.name}: train_history rows={rows} but no completed '
                'RL checkpoint; refusing inconsistent resume')
    else:
        if latest > target:
            raise RuntimeError(
                f'{arm_dir.name}: completed checkpoint ep={latest} exceeds {target}')
        if rows != latest:
            raise RuntimeError(
                f'{arm_dir.name}: train_history rows={rows} does not match '
                f'latest checkpoint ep={latest}; refusing fallback/resume')
    return latest, rows


def _arm_eval_files_map(arm_dir):
    arm_dir = Path(arm_dir)
    out = {}
    history_files = list((arm_dir / 'results').glob('train_history_*.csv'))
    if len(history_files) == 1:
        rel = 'results/' + history_files[0].name
        out[rel] = _sha256_file(history_files[0])
    for name in ext.eval_points_for_root(arm_dir.parent):
        for rel in (f'eval/{name}.json', f'eval/{name}/result.json',
                    f'eval/{name}/trajectory.npz',
                    f'eval/{name}/intervals.json'):
            path = arm_dir / rel
            if path.is_file():
                out[rel] = _sha256_file(path)
    return out


def _verify_arm_update_outputs(root, arm):
    root = Path(root)
    arm_dir = root / arm
    target = int(ext.target_episodes_for_root(root))
    latest, rows = _training_progress(arm_dir)
    if latest != target or rows != target:
        raise RuntimeError(
            f'{arm}: training incomplete latest={latest}, rows={rows}; '
            'refusing update verification')
    evals = {}
    for name in ext.eval_points_for_root(root):
        evidence = verify_dual_rate_eval(root, arm, name, require_marker=True)
        evals[name] = evidence['evidence_sha256']
    return {'files': _arm_eval_files_map(arm_dir), 'evals': evals}


def _repair_evals(root, arm, evaluator, clock, max_ep=None, include_bc=False):
    root = Path(root)
    arm_dir = root / arm
    cfg = parse_experiment_yaml(arm_dir / 'experiment.yaml')
    if include_bc:
        guard_dispatch(root, clock)
        _verify_or_adopt_eval(root, arm, 'bc', evaluator, clock, cfg=cfg)
    for ep in ext.update_points_for_root(root):
        if max_ep is not None and ep > int(max_ep):
            continue
        guard_dispatch(root, clock)
        _verify_or_adopt_eval(
            root, arm, f'fixed_ep{ep:02d}', evaluator, clock, cfg=cfg)


def _ensure_update_arm(root, arm, worker, clock, evaluator):
    root = Path(root)
    arm_dir = root / arm
    target = int(ext.target_episodes_for_root(root))
    update_points = tuple(ext.update_points_for_root(root))
    marker_name = f'arm_update_verified.{arm}.json'
    existing = _verify_marker_files(root, marker_name, arm_dir)
    if existing is not None:
        _verify_arm_update_outputs(root, arm)
        return existing
    latest, rows = _training_progress(arm_dir)
    # Reject orphan evaluations for episodes that have not completed.
    for ep in update_points:
        name = f'fixed_ep{ep:02d}'
        if ep > latest:
            for p in (arm_dir / 'eval' / name,
                      arm_dir / 'eval' / f'{name}.json',
                      root / f'eval_verified.{arm}.{name}.json'):
                if p.exists():
                    raise RuntimeError(
                        f'{arm}: evaluation {name} exists beyond completed '
                        f'ep={latest}; refusing inconsistent resume')
    if latest == target:
        # Final update already completed: only repair/verify missing evaluation
        # points from their own verified checkpoints; never relaunch training.
        _repair_evals(root, arm, evaluator, clock, max_ep=target)
    else:
        # Validate resume/fallback decision before any worker dispatch.
        _update_resume_args(arm_dir)
        if latest >= update_points[0]:
            _repair_evals(root, arm, evaluator, clock, max_ep=latest)
        guard_dispatch(root, clock)
        log_path = arm_dir / 'console.log'
        _call_under_dispatch(
            root, kind='worker', arm=arm, stage='update', clock=clock,
            fn=lambda: worker(root, arm, 'update', log_path))
        guard_dispatch(root, clock)
        latest2, rows2 = _training_progress(arm_dir)
        if latest2 != target or rows2 != target:
            raise RuntimeError(
                f'{arm}: update stage ended at ep={latest2}, rows={rows2}, '
                f'expected ep={target}/rows={target}')
        _repair_evals(root, arm, evaluator, clock, max_ep=target)
    info = _verify_arm_update_outputs(root, arm)
    payload = {
        'arm': arm, 'stage': 'update', 'at': _now_iso(clock()),
        'files': info['files'],
    }
    _atomic_json(root / marker_name, payload)
    return payload


def _stop_after_marker(root, stage, clock, detail=None):
    root = Path(root)
    guard_dispatch(root, clock)
    payload = {
        'tag': root.name, 'stage': stage, 'stopped_at': _now_iso(clock()),
        'scope': 'intentional stage stop; resume with mode=resume',
        'detail': detail,
    }
    _atomic_json(root / 'stage_stop.json', payload)
    _atomic_text(root / f'STOPPED_AFTER_{stage}', 'stage stop requested\n')
    return payload


def _write_heartbeat(root, phase, clock, extra=None):
    payload = {
        'tag': Path(root).name, 'phase': phase, 'ts': _now_iso(clock()),
        'pid': os.getpid(),
    }
    if extra:
        payload.update(extra)
    _atomic_json(Path(root) / 'supervisor_heartbeat.json', payload)


def _chain_copy_fit_artifacts(root, chain):
    """Copy 14 fit artifacts from source fit root and publish OWN target markers."""
    from src.trainer import dual_rate_chain as chain_mod
    fit_root = Path(chain['fit_root'])
    chain_mod.validate_chain_source_unchanged(chain)
    for arm in DUAL_RATE_ARMS:
        for name in e4.handoff_artifact_names(arm):
            chain_mod.copy_verified_file(
                fit_root / arm / name, Path(root) / arm / name,
                chain['artifact_digests'][arm][name])
    chain_mod.validate_chain_source_unchanged(chain)
    try:
        group = verify_dual_rate_bc_group(root)
    except Exception as exc:
        raise RuntimeError(f'chain target BC verification failed: {exc}') from exc
    if not e4._strict_json_equal(group, chain['source_bc_group']):
        raise RuntimeError('chain target recomputed BC group differs from source')
    now = _now_iso()
    for arm in DUAL_RATE_ARMS:
        _atomic_json(root / f'arm_bc_verified.{arm}.json', {
            'arm': arm, 'stage': 'fit', 'at': now,
            'files': _fingerprint_files(Path(root) / arm, _arm_artifact_names(arm)),
        })
    _atomic_json(root / 'bc_pair_verified.json', group)
    if not e4._strict_json_equal(verify_dual_rate_bc_group(root), chain['source_bc_group']):
        raise RuntimeError('chain target BC group changed after marker publication')
    return group


def _chain_eval_source_compare(ev, source_eval, arm):
    rep = ev['report']
    m = ev['m']
    src_rep = source_eval['report']
    src_m = ((src_rep.get('results') or {}).get('decompose_M1_rl')
             if isinstance(src_rep.get('results'), dict) else None)
    checks = {
        'steps': rep.get('steps') == src_rep.get('steps'),
        'endpoint_m': e4._is_finite_number(rep.get('endpoint_m'))
        and e4._is_finite_number(src_rep.get('endpoint_m'))
        and abs(float(rep['endpoint_m']) - float(src_rep['endpoint_m'])) <= 1e-9,
        'route_end_m': rep.get('route_end_m') == src_rep.get('route_end_m'),
        'smoke': rep.get('smoke') == src_rep.get('smoke'),
        'route_complete': rep.get('route_complete') == src_rep.get('route_complete'),
        'completed': rep.get('completed') == src_rep.get('completed'),
        'metrics_exact': e4._strict_json_equal(m, src_m),
    }
    if not all(checks.values()):
        raise RuntimeError(f'chain C vs target bc_eval substantive mismatch {arm}: {checks}')
    return {'arm': arm, 'checks': checks, 'target_evidence_sha256': ev['evidence_sha256'],
            'source_checkpoint_sha256': source_eval.get('checkpoint_sha256')}


def _ensure_chain_ready(root, chain, clock, evaluator):
    """One-time verified fit+C import -> target full-ready BC markers/evidence."""
    from src.trainer import dual_rate_chain as chain_mod
    root = Path(root)
    if (root / 'chain_verified.json').is_file():
        chain_mod.validate_chain_receipt(root, chain)
        return chain_mod.validate_chain_receipt(root, chain)
    chain_mod.validate_chain_fresh_target(root, chain, allow_launch_markers=True)
    chain_mod.validate_chain_source_unchanged(chain)
    group = _chain_copy_fit_artifacts(root, chain)
    c_root = Path(chain['c_root'])
    # First try adopting C raw eval evidence without copying any source success markers.
    adopt_ok = True
    adopt_error = None
    try:
        for arm in DUAL_RATE_ARMS:
            for rel, digest in chain['c_eval_evidence_digests'][arm].items():
                if rel in ('eval/bc.json', 'eval/bc/result.json',
                           'eval/bc/trajectory.npz', 'eval/bc/intervals.json'):
                    chain_mod.copy_verified_file(
                        c_root / arm / rel, root / arm / rel, digest)
        progressed = []
        for arm in DUAL_RATE_ARMS:
            ev = e4.verify_dual_rate_eval(root, arm, 'bc', require_marker=False)
            progressed.append(_chain_eval_source_compare(
                ev, chain['c_eval_source'][arm], arm))
            e4.write_eval_markers(root, arm, 'bc', ev)
            e4.verify_dual_rate_eval(root, arm, 'bc', require_marker=True)
        mode = 'adopted_verified'
        consistency = {'mode': mode, 'arms': progressed}
    except Exception as exc:
        adopt_ok = False
        adopt_error = f'{type(exc).__name__}: {exc}'
        # Preserve any copied evidence under an explicit quarantine, then recompute
        # in this target using byte-identical own weights (allowed by A1.3).
        qroot = root / 'quarantine_c_eval'
        if qroot.exists():
            raise RuntimeError('chain quarantine path already exists')
        qroot.mkdir()
        for arm in DUAL_RATE_ARMS:
            src_eval = root / arm / 'eval'
            if src_eval.exists():
                dst = qroot / arm
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src_eval), str(dst))
        # Remove any partially written target marker files before recompute.
        for arm in DUAL_RATE_ARMS:
            for name in (f'eval_verified.{arm}.bc.json', f'bc_evaluated.{arm}.json'):
                p = root / name
                if p.exists():
                    p.unlink()
        progressed = []
        for arm in DUAL_RATE_ARMS:
            _verify_or_adopt_eval(root, arm, 'bc', evaluator, clock)
            ev = e4.verify_dual_rate_eval(root, arm, 'bc', require_marker=True)
            progressed.append(_chain_eval_source_compare(
                ev, chain['c_eval_source'][arm], arm))
        mode = 'recomputed_target'
        consistency = {'mode': mode, 'adoption_attempt_error': adopt_error,
                       'arms': progressed}
    target_digests = {}
    for arm in DUAL_RATE_ARMS:
        target_digests[arm] = {}
        for rel in ('eval/bc.json', 'eval/bc/result.json',
                    'eval/bc/trajectory.npz', 'eval/bc/intervals.json'):
            p = root / arm / rel
            if p.is_symlink() or not p.is_file():
                raise RuntimeError(f'chain target eval evidence missing/alias: {arm}/{rel}')
            target_digests[arm][rel] = _sha256_file(p)
    chain_mod.validate_chain_source_unchanged(chain)
    receipt = chain_mod.build_chain_receipt(
        root, chain, c_eval_mode=mode,
        c_eval_target_digests=target_digests,
        c_eval_consistency=consistency, created_at=_now_iso())
    _atomic_json(root / 'chain_verified.json', receipt)
    chain_mod.validate_chain_receipt(root, chain)
    return receipt


def _preflight_execute(root, resume, stop_after=None, clock=None,
                       wall_cap_hours=None):
    """Read-only admission checks; rejection must not mutate any file.

    Only an actually exceeded cumulative-time cap writes STOP/elapsed evidence
    (the timeout receipt itself); every authorization/version/input/terminal
    rejection performs zero writes.
    """
    root = Path(root)
    if stop_after is None:
        raise e4.DualRateContractError(
            'explicit --stop-after stage is required; refusing default full')
    if stop_after not in STOP_AFTER_CHOICES:
        raise e4.DualRateContractError(f'unknown stop stage: {stop_after!r}')
    if (root / 'STOP').is_file():
        raise e4.DualRateStopError('STOP present; refusing to start/resume')
    if not (root / 'gate.ok').is_file() or not (root / 'inputs.json').is_file():
        raise RuntimeError('missing gate.ok or inputs.json; run prepare first')
    auth = e4.validate_stage_authorization(root, stop_after)
    is_extension = ext.is_extension_root(root)
    if is_extension and stop_after != 'full':
        raise e4.DualRateContractError(
            'extension tag only supports explicit stop_after=full')
    handoff = auth.get('handoff')
    chain = auth.get('chain_handoff')
    if chain is not None:
        if stop_after != 'full':
            raise e4.DualRateContractError(
                'chain target only supports explicit stop_after=full')
    if chain is not None and handoff is not None:
        raise e4.DualRateContractError(
            'approval cannot contain both handoff and chain_handoff')
    if wall_cap_hours is not None:
        try:
            override = float(wall_cap_hours)
        except Exception as exc:
            raise e4.DualRateContractError('wall_cap_hours invalid') from exc
        if not (override > 0 and abs(override - float(auth['wall_cap_hours'])) <= 1e-9):
            raise e4.DualRateContractError(
                'wall_cap_hours mismatch with approved cumulative limit')
    if not resume:
        for marker in ('started', 'launch_anchor.json'):
            if (root / marker).exists():
                raise RuntimeError(
                    f'repeated trigger rejected: {marker} exists; '
                    'never touches existing outputs')
        if (root / 'FINISHED').exists() or (root / 'FAILED').exists():
            raise RuntimeError('tag already terminal; refusing fresh launch')
        if handoff is not None:
            e4.validate_handoff_fresh_target(root, handoff)
            now = float(clock() if clock is not None else time.time())
            e4.handoff_effective_timing(handoff, now=now)
        if chain is not None:
            from src.trainer import dual_rate_chain as _chain_mod
            _chain_mod.validate_chain_fresh_target(root, chain)
            now = float(clock() if clock is not None else time.time())
            _chain_mod.chain_timing(chain, now=now)
        if is_extension:
            _ensure_extension_ready(root, clock)
            if (root / 'stage_stop.json').exists() or list(root.glob('STOPPED_AFTER_*')):
                raise RuntimeError('extension fresh launch has stage stop markers')
        else:
            _validate_resume_state(root, stop_after, resume=False)
    else:
        if not (root / 'started').is_file() or not (
                root / 'launch_anchor.json').is_file():
            raise RuntimeError('cannot resume before first launch anchor/started')
        if not (root / 'launched').is_file():
            raise RuntimeError('cannot resume before first launch receipt (launched)')
        if (root / 'FINISHED').exists():
            raise RuntimeError('already FINISHED; refusing resume')
        if (root / 'FAILED').exists():
            raise RuntimeError('refusing resume after FAILED')
        e4.validate_stage_stop_state(
            root, approved_stage=auth['approved_stop_after'])
        anchor, now = _load_anchor_and_check_rollback(root, auth, clock)
        if is_extension:
            _ensure_extension_ready(root, clock)
        else:
            _validate_resume_state(root, stop_after, resume=True)
        if handoff is not None:
            e4.validate_handoff_receipt(root, handoff)
        if chain is not None:
            from src.trainer import dual_rate_chain as _chain_mod
            timing = _chain_mod.chain_timing(chain, now=now)
        _checked_anchor, elapsed, cap, _checked_now = e4.timing_ledger_guard(
            root, clock)
        if elapsed >= cap:
            e4.check_cumulative_timeout(root, clock)
    return auth


def execute(root, *, resume=False, stop_after=None, worker=None, clock=None,
            evaluator=None, wall_cap_hours=None):
    """Real scheduling entry (serial arms, stage stops, interruption/resume)."""
    if stop_after is None:
        raise e4.DualRateContractError(
            'explicit --stop-after stage is required; refusing default full')
    root = _abs_root(root)
    if dual_rate_pair(root) != DUAL_RATE_ARMS:
        raise ValueError('dual-rate execute requires dual_rate_e_pair_s2_ root')
    if stop_after not in STOP_AFTER_CHOICES:
        raise ValueError(f'unknown stop stage: {stop_after}')
    worker = worker or run_training_stage
    clock = clock or (lambda: time.time())
    evaluator = evaluator or evaluate_checkpoint
    with _deployment_cwd():
        # Admission rejections (duplicate trigger, terminal, STOP, inputs changed)
        # are read-only: no FAILED marker, no lock/pid mutation, no file changes.
        _preflight_execute(root, resume, stop_after, clock, wall_cap_hours)
        lock = _acquire_lock(root)
        phase = 'preflight'
        try:
            auth = _preflight_execute(root, resume, stop_after, clock, wall_cap_hours)
            _record_lock_pid(lock)
            e4.clear_dual_dispatch(root)
            phase = 'executing'
            if not resume:
                _ensure_launch_anchor(root, clock, auth=auth)
                with (root / 'started').open('x', encoding='utf-8') as handle:
                    handle.write(str(os.getpid()))
                _atomic_text(root / 'launched', _now_iso(clock()) + '\n')
            else:
                interrupted = root / 'INTERRUPTED'
                history = {'resumes': []}
                hist_path = root / 'resume_history.json'
                if hist_path.is_file():
                    try:
                        history = _read_json(hist_path)
                    except Exception:
                        history = {'resumes': []}
                history.setdefault('resumes', []).append({
                    'at': _now_iso(clock()),
                    'interrupted': (interrupted.read_text(encoding='utf-8')
                                    if interrupted.is_file() else None),
                    'anchor_created_epoch': _read_json(
                        root / 'launch_anchor.json')['created_epoch'],
                })
                _atomic_json(hist_path, history)
                if interrupted.is_file():
                    interrupted.unlink()
                if (root / 'stage_stop.json').is_file():
                    (root / 'stage_stop.json').unlink()
                for marker in root.glob('STOPPED_AFTER_*'):
                    marker.unlink()
            _write_heartbeat(root, 'init', clock, {'resume': bool(resume)})

            # ---- Stage 1: independent serial collection/fitting ----
            auth_handoff = auth.get('handoff')
            chain_handoff = auth.get('chain_handoff')
            is_extension = ext.is_extension_root(root)
            if is_extension:
                if stop_after != 'full':
                    raise e4.DualRateContractError(
                        'extension tag only supports explicit stop_after=full')
                guard_dispatch(root, clock)
                _write_heartbeat(root, 'extension_handoff', clock)
                _ensure_extension_ready(root, clock)
                for arm in DUAL_RATE_ARMS:
                    guard_dispatch(root, clock)
                    _write_heartbeat(root, f'bc_eval:{arm}', clock)
                    _verify_or_adopt_eval(root, arm, 'bc', evaluator, clock)
                    guard_dispatch(root, clock)
            elif chain_handoff is not None:
                if stop_after != 'full':
                    raise e4.DualRateContractError(
                        'chain target only supports explicit stop_after=full')
                guard_dispatch(root, clock)
                _write_heartbeat(root, 'chain_handoff', clock)
                _ensure_chain_ready(root, chain_handoff, clock, evaluator)
                guard_dispatch(root, clock)
            elif auth_handoff is not None:
                if stop_after != 'bc_eval':
                    raise e4.DualRateContractError(
                        'handoff target only supports bc_eval stop')
                guard_dispatch(root, clock)
                _write_heartbeat(root, 'handoff', clock)
                _ensure_handoff_ready(root, auth_handoff, clock)
                guard_dispatch(root, clock)
            else:
                if stop_after == 'collect':
                    for arm in DUAL_RATE_ARMS:
                        guard_dispatch(root, clock)
                        _write_heartbeat(root, f'collect:{arm}', clock)
                        _ensure_collect_done(root, arm, worker, clock)
                        guard_dispatch(root, clock)
                    return _stop_after_marker(root, 'collect', clock,
                                              ['F', 'R collection artifacts retained'])
                for arm in DUAL_RATE_ARMS:
                    guard_dispatch(root, clock)
                    _write_heartbeat(root, f'fit:{arm}', clock)
                    _ensure_bc_fit(root, arm, worker, clock)
                    guard_dispatch(root, clock)
                _finalize_fit_boundary(root, clock)
                if stop_after == 'fit':
                    return _stop_after_marker(root, 'fit', clock,
                                              ['F', 'R frozen BC retained; no BC eval/PPO'])

            # ---- Dual-side consistency before BC evaluation ----
            guard_dispatch(root, clock)
            group = verify_dual_rate_bc_group(root)
            pair_marker = root / 'bc_pair_verified.json'
            if pair_marker.is_file():
                e4.validate_pair_marker(root, group, require=True)
            else:
                _atomic_json(pair_marker, group)

            # ---- Stage 2: frozen BC evaluation, serial arms, no peer wait ----
            if not is_extension:
                for arm in DUAL_RATE_ARMS:
                    guard_dispatch(root, clock)
                    _write_heartbeat(root, f'bc_eval:{arm}', clock)
                    _verify_or_adopt_eval(root, arm, 'bc', evaluator, clock)
                    guard_dispatch(root, clock)
            if stop_after == 'bc_eval':
                return _stop_after_marker(root, 'bc_eval', clock,
                                          ['F/R BC safety+audit verified; update not started'])

            # ---- Stage 3: update gate requires approval/criteria/artifacts ----
            guard_dispatch(root, clock)
            _write_heartbeat(root, 'update_gate', clock)
            approval = approval_status(root)
            if not approval['ok']:
                raise RuntimeError(
                    'missing approval/criteria artifacts: '
                    + '; '.join(approval['problems']))
            gate = assert_update_stage_allowed(root)
            _atomic_json(root / 'update_stage_gate.json', {
                'ok': True, 'draft_only': True, 'at': _now_iso(clock()),
                'approval': approval['approval'],
                'criteria_file': 'criteria.json',
                'bc_pair_digests': gate['group']['digests'],
            })

            # ---- Stage 4: serial update training + fixed-point evaluation ----
            for arm in DUAL_RATE_ARMS:
                guard_dispatch(root, clock)
                _write_heartbeat(root, f'update:{arm}', clock)
                _ensure_update_arm(root, arm, worker, clock, evaluator)
                guard_dispatch(root, clock)

            # ---- Finalize draft-only paired summary and judgment ----
            criteria = None
            criteria_path = root / 'criteria.json'
            if criteria_path.is_file():
                try:
                    criteria = _read_json(criteria_path)
                except Exception:
                    criteria = None
            written = write_draft_judgment(root, criteria=criteria)
            summary = {
                'tag': root.name,
                'status': DRAFT_ONLY,
                'draft_only': True,
                'approved': False,
                'arms': list(DUAL_RATE_ARMS),
                'stage_order': ['collect+fit:F', 'collect+fit:R',
                                'dual_verify', 'bc_eval:F', 'bc_eval:R',
                                'update:F', 'fixed_evals:F',
                                'update:R', 'fixed_evals:R'],
                'bc_group': verify_dual_rate_bc_group(root),
                'paired_summary': written['summary'],
                'draft_judgment': written['judgment'],
                'elapsed_cumulative': _read_json(root / 'elapsed_cumulative.json'),
                'completed_at': _now_iso(clock()),
            }
            _atomic_json(root / 'summary.json', summary)
            _atomic_json(root / 'verification.json', {
                'ok': True, 'draft_only': True, 'approved': False,
                'completed_at': _now_iso(clock()),
                'arms': list(DUAL_RATE_ARMS),
                'classification': written['judgment'].get('classification'),
                'bc_digests': summary['bc_group']['digests'],
                'note': ('Draft/synthetic acceptance only; judgment fields are not an '
                         'approved pass condition or claim.'),
            })
            _atomic_text(root / 'FINISHED',
                         'two dual-rate arms completed; draft judgments only\n')
            return {
                'root': str(root), 'status': DRAFT_ONLY,
                'classification': written['judgment'].get('classification'),
                'finished': True,
            }
        except PairInterrupted as exc:
            if phase == 'executing':
                _atomic_text(root / 'INTERRUPTED', repr(exc) + '\n')
            raise
        except BaseException as exc:
            if phase == 'executing':
                _atomic_text(root / 'FAILED', repr(exc) + '\n')
            raise
        finally:
            try:
                lock.close()
            except Exception:
                pass


def _report_exception(root, mode, exc):
    if isinstance(exc, e4.DualRateTimeoutError):
        print(f'TIMEOUT {root}: {exc}', file=sys.stderr)
        return EXIT_TIMEOUT
    if isinstance(exc, e4.DualRateStopError):
        print(f'STOPPED {root}: {exc}', file=sys.stderr)
        return EXIT_STOP
    if isinstance(exc, (e4.DualRateContractError, ValueError)):
        print(f'REJECTED {root}: {exc}', file=sys.stderr)
        return EXIT_REJECTED
    if isinstance(exc, PairInterrupted):
        print(f'INTERRUPTED {root}: {exc}', file=sys.stderr)
        return EXIT_FAILED
    print(f'FAILED {root}: {type(exc).__name__}: {exc}', file=sys.stderr)
    return EXIT_FAILED


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['prepare', 'run', 'resume', 'analyze'])
    parser.add_argument('tag')
    parser.add_argument('--stop-after', choices=STOP_AFTER_CHOICES, default=None,
                        help='explicit stage stop; required for run/resume')
    parser.add_argument('--synthetic', action='store_true',
                        help='prepare only: skip external preflight for temp-dir '
                             'synthetic acceptance')
    parser.add_argument('--extension-from', default=None,
                        help='prepare only: prepare source-bound ep20->ep40 '
                             'extension tag from this source tag/path')
    ns = parser.parse_args(argv)
    if not re.fullmatch(DUAL_RATE_TAG_RE, ns.tag):
        parser.error('use dual_rate_e_pair_s2_YYYYMMDD_HHMMSS')
    root = _default_root_base() / ns.tag
    if ns.mode in ('run', 'resume') and not ns.stop_after:
        print('REJECTED: run/resume requires an explicit --stop-after stage '
              f'({"/".join(STOP_AFTER_CHOICES)}); refusing default full',
              file=sys.stderr)
        return EXIT_USAGE
    try:
        if ns.mode == 'prepare':
            if ns.extension_from:
                info = prepare_extension(root, ns.extension_from,
                                         synthetic=ns.synthetic)
                print(f"PREPARED_EXTENSION {root} inputs={info['inputs']} "
                      f"manifest_sha256={info['extension_manifest_sha256']} "
                      f"synthetic={ns.synthetic}")
                return EXIT_OK
            info = prepare(root, synthetic=ns.synthetic)
            print(f"PREPARED {root} inputs={info['inputs']} "
                  f"synthetic={ns.synthetic}")
            return EXIT_OK
        if ns.mode == 'analyze':
            criteria = None
            if (root / 'criteria.json').is_file():
                criteria = _read_json(root / 'criteria.json')
            write_draft_judgment(root, criteria=criteria)
            print(f'ANALYZED {root} (draft only)')
            return EXIT_OK
        out = execute(root, resume=(ns.mode == 'resume'),
                      stop_after=ns.stop_after)
        print(json.dumps(out, ensure_ascii=False))
        return EXIT_OK
    except (e4.DualRateTimeoutError, e4.DualRateStopError,
            e4.DualRateContractError, PairInterrupted, ValueError,
            RuntimeError, OSError, subprocess.SubprocessError) as exc:
        return _report_exception(root, ns.mode, exc)


if __name__ == '__main__':
    raise SystemExit(main())
