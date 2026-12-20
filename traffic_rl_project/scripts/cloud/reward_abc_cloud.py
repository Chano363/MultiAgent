"""Prepare the frozen A/B/C pilot and run its three arms concurrently on one ECS host.

Owner approved ADR-118 (2026-12-16): ecs.c9i.8xlarge, 32 vCPU, <=70 CNY,
<=10 h including pull/closeout.  Each arm keeps n_env=4 and the exact training
budget; concurrency only changes wall-clock time.  On the cloud host, the
supervisor enforces a cross-arm BC gate, records real process exit codes, and
packages evidence before the completion/abort marker lets the local closer stop
and pull the instance.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from datetime import datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.trainer.reward_pilot import (  # noqa: E402
    design, input_hashes, parse_experiment_yaml, validate_config,
)

ROOT_BASE = Path('outputs/checkpoints/formation_10kt_1plus108')
RES_BASE = Path('outputs/results/formation_10kt_1plus108')
LOG_DIR = Path('outputs/logs/cloud')


def _atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(text)
    os.replace(tmp, path)


def _run(*args):
    subprocess.run([sys.executable, *map(str, args)], check=True)


def prepare(tag):
    root = ROOT_BASE / tag
    if root.exists():
        raise RuntimeError(f'fresh tag required: {root} already exists')
    for arm in 'ABC':
        path = root / arm / 'experiment.yaml'
        path.parent.mkdir(parents=True)
        path.write_text(yaml.safe_dump(
            design(root, arm, parallel=True), sort_keys=False))
        cfg = parse_experiment_yaml(path)
        validate_config(cfg)
        if not cfg.reward_pilot_parallel:
            raise RuntimeError('cloud pilot must use reward_pilot_parallel=true')
        _run('scripts/check_start_conditions.py', '--experiment', path)
        _run('scripts/check_env_cfg_effectiveness.py', path)
    _atomic_text(root / 'inputs.json', json.dumps(input_hashes(root), indent=2))
    _atomic_text(root / 'prepared.json', json.dumps({
        'tag': tag, 'owner_approval': 'ADR-118',
        'instance_type': 'ecs.c9i.8xlarge', 'budget_cny_cap': 70,
        'wall_cap_hours': 10, 'parallel_arms': 3, 'n_env_each': 4,
        'prepared_at': datetime.now().astimezone().isoformat(),
    }, indent=2))
    print(f'PREPARED {root} inputs={len(json.loads((root / "inputs.json").read_text()))}')


def _sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _record_arm_exit_codes(root, procs, rc_all):
    """Persist real arm exit codes before verification reads them."""
    for arm in 'ABC':
        p = procs.get(arm)
        if p is None:
            continue
        rc = rc_all.get(arm)
        if rc is None:
            rc = p.poll()
        if rc is None:
            raise RuntimeError(f'{arm}: cannot record exit code while process is alive')
        rc_all[arm] = int(rc)
        results = root / arm / 'results'
        results.mkdir(parents=True, exist_ok=True)
        _atomic_text(results / 'exit_code.txt', f'{int(rc)}\n')
    return rc_all


def _verify_arm_records(root, arm):
    path = root / arm
    results = path / 'results'
    if not (results / 'exit_code.txt').is_file() or (results / 'exit_code.txt').read_text().strip() != '0':
        raise RuntimeError(f'{arm}: nonzero or missing train exit_code')
    history, = results.glob('train_history_*.csv')
    with history.open() as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 20:
        raise RuntimeError(f'{arm}: train history rows={len(rows)}')
    if '训练完成' not in (results / 'run.log').read_text():
        raise RuntimeError(f'{arm}: run.log lacks completion marker')
    meta = json.loads((results / 'metadata.json').read_text())
    if meta.get('seed') != 2 or meta.get('critic') != 'per_agent':
        raise RuntimeError(f'{arm}: metadata identity mismatch')
    if len(list((results / 'decisions').glob('ep*/worker*.npz'))) != 80:
        raise RuntimeError(f'{arm}: missing decision trace files')
    for name in ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20'):
        rep = path / 'eval' / f'{name}.json'
        if not rep.is_file():
            raise RuntimeError(f'{arm}: missing eval {rep}')
        summary = json.loads(rep.read_text())
        m = summary['results']['decompose_M1_rl']
        if not summary.get('completed') or not (0 < m['peak_coupler_kN'] <= 1500
                and m['band_rate'] >= 0.90 and m['rear_end_steps'] == 0
                and m['gap_min_m'] > 0):
            raise RuntimeError(f'{arm}: failed deterministic check {rep}')
    return path


def _verify_group(root):
    from src.trainer.reward_pilot import verify_bc_group
    verify_bc_group(root)
    for arm in 'ABC':
        _verify_arm_records(root, arm)
    # Cross-arm deterministic BC replay equality was already checked inside
    # reward_pilot; verify receipts for auditability as well.
    for arm in 'ABC':
        if not (root / f'bc_verified.{arm}.json').is_file():
            raise RuntimeError(f'missing BC verification receipt for {arm}')


def _summary(root):
    out = {'arms': {}, 'judges': {}}
    for arm in 'ABC':
        evals = {}
        for name in ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20'):
            p = root / arm / 'eval' / f'{name}.json'
            if p.is_file():
                d = json.loads(p.read_text())
                m = d['results']['decompose_M1_rl']
                evals[name] = {k: m.get(k) for k in (
                    'gap_err_mean_abs_m', 'peak_coupler_kN', 'band_rate',
                    'rear_end_steps', 'gap_min_m', 'viol', 'reward')}
        out['arms'][arm] = evals
    if (root / 'A' / 'eval' / 'rule.json').is_file():
        m = json.loads((root / 'A' / 'eval' / 'rule.json').read_text())[
            'results']['decompose_M1_rl']
        out['rule'] = {k: m.get(k) for k in (
            'gap_err_mean_abs_m', 'peak_coupler_kN', 'band_rate',
            'rear_end_steps', 'gap_min_m', 'viol', 'reward')}
    return out


def _package(root, resdir):
    resdir.mkdir(parents=True, exist_ok=True)
    archive = resdir / 'artifacts.tar'
    tmp = resdir / '.artifacts.tar.tmp'
    if tmp.exists():
        tmp.unlink()
    files = []
    for p in sorted(root.rglob('*')):
        if p.is_file():
            files.append(p)
    with tarfile.open(tmp, 'w') as tar:
        for p in files:
            tar.add(p, arcname=str(Path(root.name) / p.relative_to(root)))
    os.replace(tmp, archive)
    digest = _sha256(archive)
    _atomic_text(resdir / 'artifacts.tar.sha256', f'{digest}  artifacts.tar\n')
    _atomic_text(resdir / 'artifacts_manifest.json', json.dumps({
        'archive': archive.name, 'sha256': digest,
        'bytes': archive.stat().st_size, 'members': len(files),
        'packaged_at': datetime.now().astimezone().isoformat(),
    }, indent=2))
    return archive.stat().st_size


def run(tag):
    root = ROOT_BASE / tag
    resdir = RES_BASE / tag
    ledger = LOG_DIR / f'lifecycle_{tag}.txt'
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    resdir.mkdir(parents=True, exist_ok=True)
    if (root / 'started').exists() or (resdir / 'exit_code.txt').exists():
        raise RuntimeError('tag already started or finished; refusing duplicate launch')
    if not Path('.preflight_ok').is_file():
        raise RuntimeError('missing .preflight_ok payload marker')
    if not (root / 'cloud_gate.ok').is_file():
        raise RuntimeError('missing owner gate receipt cloud_gate.ok')
    if json.loads((root / 'inputs.json').read_text()) != input_hashes(root):
        raise RuntimeError('frozen pilot inputs do not match uploaded files')
    for arm in 'ABC':
        cfg = parse_experiment_yaml(root / arm / 'experiment.yaml')
        validate_config(cfg)
        if not cfg.reward_pilot_parallel:
            raise RuntimeError('cloud pilot config must set reward_pilot_parallel=true')
    if not Path('outputs/logs/env_fingerprint').exists():
        Path('outputs/logs/env_fingerprint').mkdir(parents=True, exist_ok=True)
    fp_cmd = [sys.executable, 'scripts/probes/collect_env_fingerprint.py',
              '--label', 'cloud', '--out', str(root / 'fingerprint.json')]
    subprocess.run(fp_cmd, check=True)
    (root / 'started').write_text(str(os.getpid()))
    test_fp = Path('outputs/logs/env_fingerprint/fingerprint_cloud_'
                   f'{datetime.now().strftime("%Y%m%d_%H%M%S")}.json')
    # Preserve a copy in the standard location for later comparison tooling.
    try:
        import shutil as _sh
        _sh.copy2(root / 'fingerprint.json', test_fp)
    except Exception:
        pass
    ledger_info = [f'{datetime.now().astimezone().isoformat()} REWARD_ABC_CLOUD_START tag={tag}']
    _atomic_text(ledger, '\n'.join(ledger_info) + '\n')
    procs = {}
    abort_reason = None
    rc_all = {}
    try:
        for arm in 'ABC':
            outdir = root / arm
            log = (outdir / 'console.log').open('x')
            env = os.environ.copy()
            for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
                      'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
                env[k] = '1'
            p = subprocess.Popen(
                [sys.executable, '-u', 'run_training.py', '--experiment',
                 str(outdir / 'experiment.yaml')],
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=env)
            procs[arm] = p
            setattr(p, '_log_handle', log)
        _atomic_text(ledger, ledger.read_text() + '\n'.join(
            f'{datetime.now().astimezone().isoformat()} arm_start arm={arm} pid={p.pid}'
            for arm, p in procs.items()) + '\n')
        while True:
            _atomic_text(resdir / 'heartbeat.txt', json.dumps({
                'ts': datetime.now().astimezone().isoformat(),
                'tag': tag, 'pids': {a: p.pid for a, p in procs.items()},
                'exit_codes': rc_all,
                'alive': {a: p.poll() is None for a, p in procs.items()},
            }))
            for arm, p in procs.items():
                if arm not in rc_all:
                    rc = p.poll()
                    if rc is not None:
                        rc_all[arm] = int(rc)
                        if rc != 0 and abort_reason is None:
                            abort_reason = f'{arm} exited rc={rc}'
            if abort_reason:
                break
            if len(rc_all) == 3:
                break
            time.sleep(2)
        if abort_reason is None and any(rc != 0 for rc in rc_all.values()):
            abort_reason = f'nonzero arm rc={rc_all}'
        if abort_reason is None:
            # Verification also checks each arm's persisted exit code, so write
            # the real process results before running it (finally is too late).
            _record_arm_exit_codes(root, procs, rc_all)
            # Judge comparisons are diagnostics only; a missing eval is fatal.
            for new, old in ('B', 'A'), ('C', 'B'), ('C', 'A'):
                out = root / f'{new}_vs_{old}.json'
                _run('scripts/probes/judge_window_multiset.py',
                     '--a-glob', str(root / new / 'eval' / 'fixed_ep*.json'),
                     '--b-glob', str(root / old / 'eval' / 'fixed_ep*.json'),
                     '--viol-cap', '19384', '--out', out)
            _verify_group(root)
            summary = _summary(root)
            summary['judges'] = {
                f'{new}_vs_{old}': json.loads((root / f'{new}_vs_{old}.json').read_text())
                for new, old in (('B', 'A'), ('C', 'B'), ('C', 'A'))}
            _atomic_text(root / 'summary.json',
                         json.dumps(summary, indent=2, allow_nan=False))
            _atomic_text(root / 'verification.json', json.dumps({
                'ok': True, 'completed_at': datetime.now().astimezone().isoformat(),
                'arms': {a: {'exit_code': rc_all[a]} for a in 'ABC'},
            }, indent=2))
        else:
            raise RuntimeError(abort_reason)
    except BaseException as exc:
        abort_reason = repr(exc)
        for arm, p in procs.items():
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        time.sleep(5)
        for arm, p in procs.items():
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        for arm, p in procs.items():
            if arm not in rc_all:
                try:
                    rc_all[arm] = int(p.wait(timeout=10))
                except Exception:
                    rc_all[arm] = -999
                (root / arm / 'results').mkdir(parents=True, exist_ok=True)
                (root / arm / 'results' / 'exit_code.txt').write_text(f'{rc_all[arm]}\n')
                (root / arm / 'ABORTED_BY_INTERRUPTION.txt').write_text(
                    f'aborted by parallel supervisor: {abort_reason}\n')
        _atomic_text(root / 'FAILED', abort_reason + '\n')
    finally:
        for p in procs.values():
            try:
                if p.poll() is None:
                    os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass
            h = getattr(p, '_log_handle', None)
            if h is not None:
                try:
                    h.close()
                except Exception:
                    pass
        for arm in 'ABC':
            if arm in procs:
                results = root / arm / 'results'
                results.mkdir(parents=True, exist_ok=True)
                if not (results / 'exit_code.txt').exists():
                    (results / 'exit_code.txt').write_text(f'{rc_all.get(arm, -1)}\n')
        # Always attempt to package evidence before exposing a stop trigger.
        pkg_error = None
        try:
            pkg_bytes = _package(root, resdir)
        except BaseException as exc:
            pkg_error = repr(exc)
            pkg_bytes = None
        if abort_reason is None and pkg_error is not None:
            abort_reason = f'evidence packaging failed: {pkg_error}'
            _atomic_text(root / 'FAILED', abort_reason + '\n')
        ok = abort_reason is None
        if ok:
            _atomic_text(resdir / 'exit_code.txt', '0\n')
            _atomic_text(resdir / 'heartbeat.txt', json.dumps({
                'ts': datetime.now().astimezone().isoformat(), 'tag': tag,
                'phase': 'finished', 'exit_codes': rc_all}))
            with ledger.open('a') as f:
                f.write(f'{datetime.now().astimezone().isoformat()} '
                        f'reward_abc_rc=0 arms={rc_all} archive_bytes={pkg_bytes}\n')
        else:
            _atomic_text(resdir / 'BREAK_LINE.txt', f'parallel pilot failure: {abort_reason}\n')
            _atomic_text(resdir / 'exit_code.txt', '1\n')
            _atomic_text(resdir / 'heartbeat.txt', json.dumps({
                'ts': datetime.now().astimezone().isoformat(), 'tag': tag,
                'phase': 'failed', 'exit_codes': rc_all, 'reason': abort_reason}))
            with ledger.open('a') as f:
                f.write(f'{datetime.now().astimezone().isoformat()} '
                        f'reward_abc_rc=1 arms={rc_all} reason={abort_reason} '
                        f'archive_bytes={pkg_bytes} package_error={pkg_error}\n')
        # Keep the on-instance watchdog from waiting forever; it still waits
        # for local pull/grace, while the local closer has its own trigger.
        _atomic_text(resdir / 'exit_code.txt',
                     '0\n' if ok else '1\n')
        if not ok:
            _raise_after = True
        else:
            _raise_after = False
    if abort_reason is not None:
        raise RuntimeError(abort_reason)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['prepare', 'run'])
    ap.add_argument('tag')
    ns = ap.parse_args()
    if not re.fullmatch(r'reward_abc_s2_\d{8}_\d{6}', ns.tag):
        ap.error('use reward_abc_s2_YYYYMMDD_HHMMSS')
    if ns.mode == 'prepare':
        prepare(ns.tag)
    else:
        try:
            run(ns.tag)
        except BaseException as exc:
            root = ROOT_BASE / ns.tag
            root.mkdir(parents=True, exist_ok=True)
            _atomic_text(root / 'FAILED', repr(exc) + '\n')
            # If failure happened before the coordinator's normal handler,
            # expose the abort marker so the closer cannot burn to deadline.
            resdir = RES_BASE / ns.tag
            resdir.mkdir(parents=True, exist_ok=True)
            _atomic_text(resdir / 'BREAK_LINE.txt', repr(exc) + '\n')
            print(f'REWARD_ABC_SUPERVISOR_ERROR: {exc!r}', file=sys.stderr)
            raise
