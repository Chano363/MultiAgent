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
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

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
    design, evaluate_checkpoint, input_hashes, validate_config,
)

ROOT_BASE = Path('outputs/checkpoints/formation_10kt_1plus108')
EVAL_NAMES = DUAL_RATE_EVAL_POINTS
WALL_CAP_HOURS = 12.0
STOP_AFTER_CHOICES = ('collect', 'fit', 'bc_eval', 'full')
_STAGE_ORDER = {'collect': 0, 'fit': 1, 'bc_eval': 2, 'full': 3}
_THREAD_ENV = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
               'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')


class PairInterrupted(RuntimeError):
    """Resumable interruption marker (distinct from non-interruption failure)."""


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


def _default_root_base():
    override = os.environ.get('DUAL_RATE_ROOT_BASE', '').strip()
    return Path(override) if override else ROOT_BASE


def _run(*args):
    subprocess.run([sys.executable, *map(str, args)], check=True)


def _run_preflight(root):
    for arm in DUAL_RATE_ARMS:
        path = root / arm / 'experiment.yaml'
        _run('scripts/check_start_conditions.py', '--experiment', path)
        _run('scripts/check_env_cfg_effectiveness.py', path)
    _run('scripts/probes/collect_env_fingerprint.py', '--label', root.name,
         '--out', root / 'fingerprint.json')


def prepare(root, *, synthetic=False, clock=None):
    """Preflight only; writes configs/gate.ok/inputs.json, never registers tasks."""
    root = Path(root)
    if dual_rate_pair(root) != DUAL_RATE_ARMS:
        raise ValueError('dual-rate prepare requires dual_rate_e_pair_s2_ root')
    if synthetic:
        resolved = str(root.resolve())
        real_root = str(Path('outputs/checkpoints').resolve())
        if resolved.startswith(real_root):
            raise RuntimeError(
                'synthetic prepare is restricted to temporary non-outputs dirs')
    root.mkdir(parents=True, exist_ok=False)
    for arm in DUAL_RATE_ARMS:
        path = root / arm / 'experiment.yaml'
        path.parent.mkdir(parents=True)
        raw = design(root, arm, parallel=True)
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
        if (Path(cfg.checkpoint_dir) != root / arm
                or Path(cfg.results_dir) != root / arm / 'results'
                or Path(cfg.figures_dir) != root / arm / 'figures'):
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


def _ensure_launch_anchor(root, clock, cap_hours=None):
    path = Path(root) / 'launch_anchor.json'
    if path.is_file():
        anchor = _read_json(path)
        if anchor.get('tag') != Path(root).name:
            raise RuntimeError('launch_anchor tag mismatch')
        if not isinstance(anchor.get('created_epoch'), (int, float)):
            raise RuntimeError('launch_anchor created_epoch invalid')
        return anchor
    now = float(clock())
    cap_h = float(WALL_CAP_HOURS if cap_hours is None else cap_hours)
    anchor = {
        'tag': Path(root).name,
        'created_at': _now_iso(now),
        'created_epoch': now,
        'wall_cap_hours': cap_h,
        'wall_cap_s': cap_h * 3600.0,
        'immutable': True,
    }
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
    evaluator(cfg, ep, filename)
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
    if latest >= 20:
        raise RuntimeError(
            f'{arm_dir.name}: already completed {latest}/20 updates; refusing '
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
    env = _arm_env()
    stage_env = {'collect': 'collect', 'fit': 'fit', 'update': ''}.get(stage)
    if stage_env is None:
        raise ValueError(f'unknown worker stage: {stage}')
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
    marker_name = f'arm_collect_done.{arm}.json'
    if _verify_marker_files(root, marker_name, Path(root) / arm) is not None:
        return
    if (Path(root) / arm / 'bc_warmstart.pt').exists() or (
            Path(root) / arm / 'bc_warmstart_judge.json').exists():
        # Stage already progressed beyond collection; do not overwrite it.
        return
    guard_dispatch(root, clock)
    log_path = Path(root) / arm / 'console.log'
    worker(root, arm, 'collect', log_path)
    guard_dispatch(root, clock)
    arm_dir = Path(root) / arm
    required = ['bc_slow_data.npz', 'bc_weight_stats.json', 'bc_collect.done.json']
    if arm == 'F':
        required += ['bc_fast_labels.npz', 'bc_fast_split.json']
    missing = [name for name in required if not (arm_dir / name).is_file()]
    if missing:
        raise RuntimeError(f'{arm}: collect stage missing artifacts: {missing}')
    _atomic_json(Path(root) / marker_name, {
        'arm': arm, 'stage': 'collect', 'at': _now_iso(clock()),
        'files': _fingerprint_files(arm_dir, required),
    })


def _ensure_bc_fit(root, arm, worker, clock):
    root = Path(root)
    arm_dir = root / arm
    marker_name = f'arm_bc_verified.{arm}.json'
    existing = _verify_marker_files(root, marker_name, arm_dir)
    if existing is not None:
        verify_dual_rate_bc_arm(root, arm)
        return existing
    # If a valid checkpoint/judge already exists from an interrupted run, adopt it
    # after verification rather than overwriting it.
    if ((arm_dir / 'bc_warmstart.pt').is_file()
            and (arm_dir / 'bc_warmstart_judge.json').is_file()):
        try:
            verify_dual_rate_bc_arm(root, arm)
        except Exception:
            # Partial/unverified artifacts may be replaced by a fresh fit.
            pass
        else:
            payload = {
                'arm': arm, 'stage': 'fit', 'at': _now_iso(clock()),
                'files': _fingerprint_files(arm_dir, _arm_artifact_names(arm)),
            }
            _atomic_json(root / marker_name, payload)
            return payload
    if (Path(root) / f'arm_collect_done.{arm}.json').is_file():
        # Collect artifacts are verified/retained; a real fit-from-saved path is
        # not implemented yet, so fail closed rather than overwrite them.
        _verify_marker_files(root, f'arm_collect_done.{arm}.json', arm_dir)
        raise RuntimeError(
            f'{arm}: resume from a collect-stage stop cannot fit saved data yet; '
            'refusing to overwrite verified collection artifacts')
    guard_dispatch(root, clock)
    log_path = arm_dir / 'console.log'
    worker(root, arm, 'fit', log_path)
    guard_dispatch(root, clock)
    verify_dual_rate_bc_arm(root, arm)
    payload = {
        'arm': arm, 'stage': 'fit', 'at': _now_iso(clock()),
        'files': _fingerprint_files(arm_dir, _arm_artifact_names(arm)),
    }
    _atomic_json(root / marker_name, payload)
    return payload


def _training_progress(arm_dir):
    arm_dir = Path(arm_dir)
    latest = int(latest_completed_ep(arm_dir))
    rows = int(_history_rows_or_zero(arm_dir))
    if rows < 0:
        raise RuntimeError(
            f'{arm_dir.name}: train_history_*.csv missing or ambiguous')
    if latest == 0:
        if rows != 0:
            raise RuntimeError(
                f'{arm_dir.name}: train_history rows={rows} but no completed '
                'RL checkpoint; refusing inconsistent resume')
    else:
        if latest > 20:
            raise RuntimeError(
                f'{arm_dir.name}: completed checkpoint ep={latest} exceeds 20')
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
    for name in EVAL_NAMES:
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
    latest, rows = _training_progress(arm_dir)
    if latest != 20 or rows != 20:
        raise RuntimeError(
            f'{arm}: training incomplete latest={latest}, rows={rows}; '
            'refusing update verification')
    evals = {}
    for name in EVAL_NAMES:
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
    for ep in (5, 10, 15, 20):
        if max_ep is not None and ep > int(max_ep):
            continue
        guard_dispatch(root, clock)
        _verify_or_adopt_eval(
            root, arm, f'fixed_ep{ep:02d}', evaluator, clock, cfg=cfg)


def _ensure_update_arm(root, arm, worker, clock, evaluator):
    root = Path(root)
    arm_dir = root / arm
    marker_name = f'arm_update_verified.{arm}.json'
    existing = _verify_marker_files(root, marker_name, arm_dir)
    if existing is not None:
        _verify_arm_update_outputs(root, arm)
        return existing
    latest, rows = _training_progress(arm_dir)
    # Reject orphan evaluations for episodes that have not completed.
    for ep in (5, 10, 15, 20):
        name = f'fixed_ep{ep:02d}'
        if ep > latest:
            for p in (arm_dir / 'eval' / name,
                      arm_dir / 'eval' / f'{name}.json',
                      root / f'eval_verified.{arm}.{name}.json'):
                if p.exists():
                    raise RuntimeError(
                        f'{arm}: evaluation {name} exists beyond completed '
                        f'ep={latest}; refusing inconsistent resume')
    if latest == 20:
        # Final update already completed: only repair/verify missing evaluation
        # points from their own verified checkpoints; never relaunch training.
        _repair_evals(root, arm, evaluator, clock, max_ep=20)
    else:
        # Validate resume/fallback decision before any worker dispatch.
        _update_resume_args(arm_dir)
        if latest >= 5:
            _repair_evals(
                root, arm, evaluator, clock, max_ep=(latest // 5) * 5)
        guard_dispatch(root, clock)
        log_path = arm_dir / 'console.log'
        worker(root, arm, 'update', log_path)
        guard_dispatch(root, clock)
        latest2, rows2 = _training_progress(arm_dir)
        if latest2 != 20 or rows2 != 20:
            raise RuntimeError(
                f'{arm}: update stage ended at ep={latest2}, rows={rows2}, '
                'expected ep=20/rows=20')
        _repair_evals(root, arm, evaluator, clock, max_ep=20)
    info = _verify_arm_update_outputs(root, arm)
    payload = {
        'arm': arm, 'stage': 'update', 'at': _now_iso(clock()),
        'files': info['files'],
    }
    _atomic_json(root / marker_name, payload)
    return payload


def _stop_after_marker(root, stage, clock, detail=None):
    payload = {
        'tag': Path(root).name, 'stage': stage, 'stopped_at': _now_iso(clock()),
        'scope': 'intentional stage stop; resume with mode=resume',
        'detail': detail,
    }
    _atomic_json(Path(root) / 'stage_stop.json', payload)
    _atomic_text(Path(root) / f'STOPPED_AFTER_{stage}', 'stage stop requested\n')
    return payload


def _write_heartbeat(root, phase, clock, extra=None):
    payload = {
        'tag': Path(root).name, 'phase': phase, 'ts': _now_iso(clock()),
        'pid': os.getpid(),
    }
    if extra:
        payload.update(extra)
    _atomic_json(Path(root) / 'supervisor_heartbeat.json', payload)


def _preflight_execute(root, resume):
    """Read-only admission checks; rejection must not mutate any file."""
    if not (root / 'gate.ok').is_file() or not (root / 'inputs.json').is_file():
        raise RuntimeError('missing gate.ok or inputs.json; run prepare first')
    if json.loads((root / 'inputs.json').read_text(encoding='utf-8')) != input_hashes(root):
        raise RuntimeError('frozen pilot inputs changed')
    if (root / 'STOP').is_file():
        raise RuntimeError('STOP present; refusing to start/resume')
    if not resume:
        for marker in ('started', 'launch_anchor.json'):
            if (root / marker).exists():
                raise RuntimeError(
                    f'repeated trigger rejected: {marker} exists; '
                    'never touches existing outputs')
        if (root / 'FINISHED').exists() or (root / 'FAILED').exists():
            raise RuntimeError('tag already terminal; refusing fresh launch')
    else:
        if not (root / 'started').is_file() or not (
                root / 'launch_anchor.json').is_file():
            raise RuntimeError('cannot resume before first launch anchor/started')
        if (root / 'FINISHED').exists():
            raise RuntimeError('already FINISHED; refusing resume')
        if (root / 'FAILED').exists():
            raise RuntimeError('refusing resume after FAILED')


def execute(root, *, resume=False, stop_after='full', worker=None, clock=None,
            evaluator=None, wall_cap_hours=None):
    """Real scheduling entry (serial arms, stage stops, interruption/resume)."""
    root = Path(root)
    if dual_rate_pair(root) != DUAL_RATE_ARMS:
        raise ValueError('dual-rate execute requires dual_rate_e_pair_s2_ root')
    if stop_after not in STOP_AFTER_CHOICES:
        raise ValueError(f'unknown stop stage: {stop_after}')
    worker = worker or run_training_stage
    clock = clock or (lambda: time.time())
    evaluator = evaluator or evaluate_checkpoint
    # Admission rejections (duplicate trigger, terminal, STOP, inputs changed)
    # are read-only: no FAILED marker, no lock/pid mutation, no file changes.
    _preflight_execute(root, resume)
    lock = _acquire_lock(root)
    phase = 'preflight'
    try:
        _preflight_execute(root, resume)
        _record_lock_pid(lock)
        phase = 'executing'
        if not resume:
            _ensure_launch_anchor(root, clock, cap_hours=wall_cap_hours)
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
        _check_cumulative_timeout(root, clock)

        # ---- Stage 1: independent serial collection/fitting ----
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
        if stop_after == 'fit':
            return _stop_after_marker(root, 'fit', clock,
                                      ['F', 'R frozen BC retained; no BC eval/PPO'])

        # ---- Dual-side consistency before BC evaluation ----
        guard_dispatch(root, clock)
        group = verify_dual_rate_bc_group(root)
        pair_marker = root / 'bc_pair_verified.json'
        if pair_marker.is_file():
            old = _read_json(pair_marker)
            if old.get('digests') != group.get('digests'):
                raise RuntimeError(
                    'verified BC pair digests changed on resume; refusing overwrite')
        else:
            _atomic_json(pair_marker, group)

        # ---- Stage 2: frozen BC evaluation, serial arms, no peer wait ----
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['prepare', 'run', 'resume', 'analyze'])
    parser.add_argument('tag')
    parser.add_argument('--stop-after', choices=STOP_AFTER_CHOICES, default='full')
    parser.add_argument('--synthetic', action='store_true',
                        help='prepare only: skip external preflight for temp-dir '
                             'synthetic acceptance')
    ns = parser.parse_args(argv)
    if not re.fullmatch(DUAL_RATE_TAG_RE, ns.tag):
        parser.error('use dual_rate_e_pair_s2_YYYYMMDD_HHMMSS')
    root = _default_root_base() / ns.tag
    if ns.mode == 'prepare':
        info = prepare(root, synthetic=ns.synthetic)
        print(f"PREPARED {root} inputs={info['inputs']} "
              f"synthetic={ns.synthetic}")
        return 0
    if ns.mode == 'analyze':
        criteria = None
        if (root / 'criteria.json').is_file():
            criteria = _read_json(root / 'criteria.json')
        write_draft_judgment(root, criteria=criteria)
        print(f'ANALYZED {root} (draft only)')
        return 0
    try:
        out = execute(root, resume=(ns.mode == 'resume'),
                      stop_after=ns.stop_after)
    except PairInterrupted as exc:
        print(f'INTERRUPTED {root}: {exc}')
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
