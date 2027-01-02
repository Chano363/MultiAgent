"""D5 archive, failure-summary and full-route budget estimator.

Reads the completed D4 evidence directory and reuses the frozen D1-D3 archive
by verifying its manifest and copying its files into the same independent
evidence directory with a ``d1d3_`` prefix.  It never starts an environment,
probe, training or full-route evaluation.  If D4 stopped (interface/weight
mismatch, rule fallback, order/sampling/non-finite/protection error or early
interruption), it only summarises existing evidence and missing items.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
REVIEW_ROOT = ROOT / 'outputs/logs/review'
DEFAULT_D1D3_ARCHIVE = REVIEW_ROOT / 'chase_dual_rate_d_supplement_20261220'
FULL_ROUTE_STEPS = 45000
FALLBACK_H1_MAX_STEPS = 31500
FULL_ROUTE_NOTE = (
    '45000 raw steps is the project full-route baseline cap (49.6 km route); '
    '31500 is the H1 experiment.yaml max_steps; neither full route is run here.'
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
    if isinstance(obj, (bool, int, float, str)) or obj is None:
        return obj
    return repr(obj)


def _write_json(path, obj):
    Path(path).write_text(
        json.dumps(_jsonable(obj), ensure_ascii=False, indent=2),
        encoding='utf-8')


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def verify_archive_manifest(archive_dir):
    archive_dir = Path(archive_dir)
    manifest = archive_dir / 'evidence_sha256.txt'
    out = {
        'archive_dir': str(archive_dir),
        'manifest_path': str(manifest),
        'manifest_sha256': _sha256_file(manifest)
        if manifest.is_file() else None,
        'manifest_verified': False,
        'files': {},
        'missing_or_mismatch': [],
        'errors': [],
    }
    if not manifest.is_file():
        out['errors'].append('manifest_missing')
        return out
    for line in manifest.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            out['errors'].append(f'malformed_line:{line[:80]}')
            continue
        expected, name = parts[0], parts[1].lstrip('*').strip()
        rel = Path(name)
        if rel.is_absolute() or '..' in rel.parts or '/' in rel.as_posix():
            out['errors'].append(f'unsafe_manifest_name:{name}')
            continue
        path = archive_dir / rel
        if not path.is_file():
            out['missing_or_mismatch'].append(name)
            continue
        actual = _sha256_file(path)
        out['files'][name] = {
            'bytes': path.stat().st_size,
            'expected_sha256': expected,
            'actual_sha256': actual,
            'match': bool(actual == expected),
        }
        if actual != expected:
            out['missing_or_mismatch'].append(name)
    out['manifest_verified'] = bool(
        not out['errors'] and not out['missing_or_mismatch']
        and out['files'])
    return out


def copy_d1d3_archive(archive_dir, out_dir, manifest_info):
    archive_dir = Path(archive_dir)
    out_dir = Path(out_dir)
    copied = {}
    names = list(manifest_info.get('files', {}).keys())
    if (archive_dir / 'evidence_sha256.txt').is_file():
        names.append('evidence_sha256.txt')
    for name in sorted(set(names)):
        src = archive_dir / name
        dst = out_dir / f'd1d3_{name}'
        if not src.is_file():
            continue
        if dst.exists():
            if _sha256_file(dst) != _sha256_file(src):
                raise RuntimeError(f'destination conflict: {dst}')
        else:
            shutil.copyfile(src, dst)
        copied[f'd1d3_{name}'] = {
            'source': str(src),
            'source_sha256': _sha256_file(src),
            'bytes': dst.stat().st_size,
            'sha256': _sha256_file(dst),
        }
    return copied


def _read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _d1d3_result_summary(archive_dir):
    archive_dir = Path(archive_dir)
    out = {'source_archive': str(archive_dir)}
    for key, name in (('d1', 'd1_result.json'),
                      ('d2', 'd2_result_and_first_diffs.json'),
                      ('d3', 'd3_result.json')):
        p = archive_dir / name
        if not p.is_file():
            out[f'{key}_missing'] = True
            continue
        d = _read_json(p)
        rec = {
            'path': str(p),
            'sha256': _sha256_file(p),
            'pass': d.get('pass'),
            'stage': d.get('stage'),
        }
        if key == 'd3':
            checks = d.get('checks') or {}
            rec['checks'] = _jsonable(checks)
            rec['scenario_checks'] = _jsonable(
                {k: {kk: bool(vv) for kk, vv in (v or {}).items()}
                 for k, v in (d.get('scenario_checks') or {}).items()})
            ev_path = archive_dir / 'd3_events.json'
            if ev_path.is_file():
                evs = _read_json(ev_path)
                rec['event_count'] = len(evs)
                rec['event_origins'] = {
                    origin: sum(1 for e in evs
                                if e.get('event_origin') == origin)
                    for origin in ('scripted_injection', 'real_fast_network',
                                   'rule_provider')}
        out[key] = rec
    return out


def _arm_metrics(out_dir, arm):
    meta_path = Path(out_dir) / f'd4_{arm}_meta.json'
    steps_path = Path(out_dir) / f'd4_{arm}_steps.json'
    npz_path = Path(out_dir) / f'd4_{arm}_events.npz'
    config_path = Path(out_dir) / f'd4_{arm}_config.yaml'
    meta = _read_json(meta_path)
    n = int(meta.get('steps_executed') or 0)
    timing = meta.get('timing') or {}
    npz_bytes = npz_path.stat().st_size if npz_path.is_file() else 0
    steps_bytes = steps_path.stat().st_size if steps_path.is_file() else 0
    meta_bytes = meta_path.stat().st_size
    config_bytes = config_path.stat().st_size if config_path.is_file() else 0
    fixed_bytes = meta_bytes + config_bytes
    per_step_bytes = (npz_bytes + steps_bytes) / max(n, 1)
    return {
        'arm': arm,
        'status': meta.get('status'),
        'pass': bool(meta.get('pass')),
        'steps_measured': n,
        'raw_step_data_bytes': npz_bytes,
        'steps_json_bytes': steps_bytes,
        'meta_bytes': meta_bytes,
        'config_bytes': config_bytes,
        'total_measured_bytes': npz_bytes + steps_bytes + fixed_bytes,
        'fixed_bytes': fixed_bytes,
        'bytes_per_step_npz_plus_steps': per_step_bytes,
        'init_total_s': float(timing.get('init_total_s') or 0.0),
        'env_init_breakdown_s': {
            k: float(timing[k]) for k in
            ('env_build_s', 'slow_load_s', 'provider_init_s', 'reset_s')
            if timing.get(k) is not None},
        'env_step_mean_s': float(timing.get('env_step_mean_s') or 0.0),
        'loop_step_mean_s': float(timing.get('loop_step_mean_s') or 0.0),
        'measured_env_step_total_s': float(timing.get('env_step_total_s') or 0.0),
        'measured_loop_total_s': float(timing.get('loop_total_s') or 0.0),
        'measured_arm_total_s': float(timing.get('arm_total_s') or 0.0),
        'coverage': meta.get('coverage'),
    }


def build_budget(out_dir, d4_summary, meta_dir=None):
    out_dir = Path(out_dir) if meta_dir is None else Path(meta_dir)
    arms = {}
    for arm in ('rule', 'learned'):
        arms[arm] = _arm_metrics(out_dir, arm)
    h1_yaml = out_dir / 'h1_experiment.yaml'
    h1_max_steps = FALLBACK_H1_MAX_STEPS
    if h1_yaml.is_file():
        import yaml
        raw = yaml.safe_load(h1_yaml.read_text(encoding='utf-8')) or {}
        h1_max_steps = int((raw.get('env_cfg') or {}).get(
            'max_steps', raw.get('max_steps', h1_max_steps)))
    horizons = [
        {'label': 'full_route_45000', 'steps': FULL_ROUTE_STEPS},
    ]
    if h1_max_steps != FULL_ROUTE_STEPS:
        horizons.append({'label': 'h1_yaml_max_steps', 'steps': h1_max_steps})
    all_horizons = []
    for h in horizons:
        steps = int(h['steps'])
        per_arm = {}
        for arm, m in arms.items():
            init_s = m['init_total_s']
            env_step_s = m['env_step_mean_s']
            loop_s = m['loop_step_mean_s']
            per_arm[arm] = {
                'steps': steps,
                'time_env_step_only_s': init_s + steps * env_step_s,
                'time_instrumented_loop_s': init_s + steps * loop_s,
                'disk_bytes_npz_plus_steps_plus_fixed': (
                    m['fixed_bytes'] + steps * m['bytes_per_step_npz_plus_steps']),
                'fixed_bytes_assumed': m['fixed_bytes'],
                'bytes_per_step_assumed': m['bytes_per_step_npz_plus_steps'],
            }
        two_arm = {
            'steps': steps,
            'time_env_step_only_s': sum(
                per_arm[a]['time_env_step_only_s'] for a in arms),
            'time_instrumented_loop_s': sum(
                per_arm[a]['time_instrumented_loop_s'] for a in arms),
            'disk_bytes_npz_plus_steps_plus_fixed': sum(
                per_arm[a]['disk_bytes_npz_plus_steps_plus_fixed']
                for a in arms),
        }
        all_horizons.append({
            'label': h['label'], 'steps': steps,
            'per_arm': per_arm, 'two_arm': two_arm})
    primary = all_horizons[0]
    return {
        'available': True,
        'scope': 'linear extrapolation from measured D4 local short-window '
                 'instrumented run; not a full-route measurement',
        'full_route_steps_assumption': FULL_ROUTE_STEPS,
        'h1_yaml_max_steps': h1_max_steps,
        'horizon_note': FULL_ROUTE_NOTE,
        'measured_d4': {
            'd4_overall_pass': bool(d4_summary.get('overall_pass')),
            'steps_per_arm': int(d4_summary.get('scope', {}).get(
                'steps_per_arm_requested', 0)),
            'arms': arms,
        },
        'estimates': all_horizons,
        'primary_estimate_full_route_45000': primary,
        'summary_primary_full_route_45000': {
            'single_arm_rule_time_env_step_only_s': primary['per_arm']['rule'][
                'time_env_step_only_s'],
            'single_arm_rule_time_instrumented_s': primary['per_arm']['rule'][
                'time_instrumented_loop_s'],
            'single_arm_learned_time_env_step_only_s': primary['per_arm'][
                'learned']['time_env_step_only_s'],
            'single_arm_learned_time_instrumented_s': primary['per_arm'][
                'learned']['time_instrumented_loop_s'],
            'two_arm_time_env_step_only_s': primary['two_arm'][
                'time_env_step_only_s'],
            'two_arm_time_instrumented_s': primary['two_arm'][
                'time_instrumented_loop_s'],
            'single_arm_rule_disk_bytes': primary['per_arm']['rule'][
                'disk_bytes_npz_plus_steps_plus_fixed'],
            'single_arm_learned_disk_bytes': primary['per_arm']['learned'][
                'disk_bytes_npz_plus_steps_plus_fixed'],
            'two_arm_disk_bytes': primary['two_arm'][
                'disk_bytes_npz_plus_steps_plus_fixed'],
        },
        'limitations': [
            'linear extrapolation from at most 3000 raw steps per arm; route '
            'end, long-horizon protection frequency, phase changes and '
            'memory/GC effects are not measured',
            'time_env_step_only excludes python validation/recording and '
            'archive writes; time_instrumented_loop includes those overheads '
            'and includes force tracing/event validation enabled in D4',
            'disk estimate is based on compressed per-step event/force archive '
            'plus step JSON; it is an upper-fidelity archive estimate and '
            'compression/content can differ over the full route; fixed '
            'metadata is measured separately',
            'single CPU host, no concurrent jobs, no cloud, no optimizer '
            'updates; rule arm has no trainable fast parameters while learned '
            'fast arm is untrained, so timings cover interface overhead only',
            'D4 is an activity/recording-completeness probe, not a peak, '
            'safety, method-quality or full-route evaluation',
        ],
    }


def run_d5(out_dir, d1d3_archive=DEFAULT_D1D3_ARCHIVE, approval_basis=''):
    out_dir = Path(out_dir)
    archive = Path(d1d3_archive)
    started = dt.datetime.now().isoformat(timespec='seconds')
    t0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_info = verify_archive_manifest(archive)
    copied = {}
    copy_error = None
    try:
        copied = copy_d1d3_archive(archive, out_dir, manifest_info)
    except Exception as exc:
        copy_error = f'{type(exc).__name__}: {exc}'
    d4_summary_path = out_dir / 'd4_summary.json'
    d4_summary = _read_json(d4_summary_path) \
        if d4_summary_path.is_file() else {}
    d4_run_meta = _read_json(out_dir / 'd4_run_meta.json') \
        if (out_dir / 'd4_run_meta.json').is_file() else {}
    missing = []
    d4_complete = bool(d4_summary.get('overall_pass'))
    if not d4_summary_path.is_file():
        missing.append('d4_summary.json')
    if not d4_complete:
        missing.append('d4_overall_pass_false_or_missing')
        for arm in ('rule', 'learned'):
            if not (out_dir / f'd4_{arm}_meta.json').is_file():
                missing.append(f'd4_{arm}_meta.json')
            if not (out_dir / f'd4_{arm}_events.npz').is_file():
                missing.append(f'd4_{arm}_events.npz')
            if not (out_dir / f'd4_{arm}_steps.json').is_file():
                missing.append(f'd4_{arm}_steps.json')
    if not manifest_info['manifest_verified']:
        missing.append('d1d3_archive_manifest_not_verified')
    budget = None
    budget_error = None
    if d4_complete:
        try:
            budget = build_budget(out_dir, d4_summary)
        except Exception as exc:
            budget_error = f'{type(exc).__name__}: {exc}'
            missing.append(f'budget_error:{budget_error}')
    overall = bool(d4_complete and manifest_info['manifest_verified']
                   and copy_error is None and budget is not None)
    commands = {}
    for name in ('d4_command.txt', 'd4_exit_code.txt'):
        p = out_dir / name
        if p.is_file():
            commands[name] = p.read_text(encoding='utf-8').strip()
    input_hashes = {
        'd5_script': {
            'path': 'scripts/probes/chase_dual_rate_d5_budget.py',
            'sha256': _sha256_file(
                ROOT / 'scripts/probes/chase_dual_rate_d5_budget.py'),
        },
        'd4_script': {
            'path': 'scripts/probes/chase_dual_rate_d4_probe.py',
            'sha256': _sha256_file(
                ROOT / 'scripts/probes/chase_dual_rate_d4_probe.py'),
        },
        'd4_summary': {
            'sha256': _sha256_file(d4_summary_path)
            if d4_summary_path.is_file() else None,
        },
        'd4_run_meta': {
            'sha256': _sha256_file(out_dir / 'd4_run_meta.json')
            if (out_dir / 'd4_run_meta.json').is_file() else None,
        },
        'd1d3_archive_manifest_sha256': manifest_info.get('manifest_sha256'),
        'd1d3_archive_manifest_verified': manifest_info.get(
            'manifest_verified'),
        'd1d3_archive_files_copied': {
            k: v['sha256'] for k, v in copied.items()},
    }
    _write_json(out_dir / 'd5_input_hashes.json', input_hashes)
    summary = {
        'scope': {
            'task': 'D5 archive/failure summary and full-route budget estimate',
            'approval_basis': str(approval_basis),
            'reuse_d1d3_archive': str(archive),
            'full_route_executed': False,
            'training_executed': False,
            'cloud_used': False,
            'only_estimate_not_full_route_result': True,
        },
        'started_at': started,
        'd4_summary': {
            'overall_pass': d4_complete,
            'stop_condition_observed': bool(
                d4_summary.get('stop_condition_observed')),
            'missing_arms': d4_summary.get('missing_arms', []),
            'arms': {
                arm: {
                    'pass': (d4_summary.get('arms') or {}).get(arm, {}).get(
                        'pass'),
                    'status': (d4_summary.get('arms') or {}).get(arm, {}).get(
                        'status'),
                    'steps_executed': (d4_summary.get('arms') or {}).get(
                        arm, {}).get('steps_executed'),
                    'slow_calls': (d4_summary.get('arms') or {}).get(
                        arm, {}).get('slow_calls'),
                    'fast_provider_calls': (d4_summary.get('arms') or {}).get(
                        arm, {}).get('fast_provider_calls'),
                    'fast_event_count': (d4_summary.get('arms') or {}).get(
                        arm, {}).get('fast_event_count'),
                    'coverage': (d4_summary.get('arms') or {}).get(
                        arm, {}).get('coverage'),
                } for arm in ('rule', 'learned')
            },
            'cross_arm': d4_summary.get('cross_arm'),
            'wall_s': d4_summary.get('wall_s'),
        },
        'd4_run_meta_file': {
            'sha256': input_hashes['d4_run_meta']['sha256'],
            'torch_num_threads': d4_run_meta.get('torch_num_threads'),
            'torch_num_interop_threads': d4_run_meta.get(
                'torch_num_interop_threads'),
            'OMP_NUM_THREADS': d4_run_meta.get('OMP_NUM_THREADS'),
            'MKL_NUM_THREADS': d4_run_meta.get('MKL_NUM_THREADS'),
            'source_unchanged': d4_run_meta.get('source_unchanged'),
        },
        'd1d3_archive_manifest': manifest_info,
        'd1d3_copied': copied,
        'd1d3_result_summary': _d1d3_result_summary(archive),
        'copy_error': copy_error,
        'd5_budget': budget,
        'budget_error': budget_error,
        'commands': commands,
        'stop_condition_observed': bool(not d4_complete),
        'missing_items': sorted(set(missing)),
        'overall_pass': overall,
        'exit_code': 0 if overall else 1,
        'finished_at': dt.datetime.now().isoformat(timespec='seconds'),
        'wall_s': time.perf_counter() - t0,
    }
    _write_json(out_dir / 'd5_summary.json', summary)
    _write_json(out_dir / 'd5_run_meta.json', {
        'argv': sys.argv, 'cwd': str(Path.cwd()),
        'python': sys.version, 'torch': torch.__version__,
        'cuda_available': bool(torch.cuda.is_available()),
        'torch_num_threads': int(torch.get_num_threads()),
        'torch_num_interop_threads': int(torch.get_num_interop_threads()),
        'OMP_NUM_THREADS': os.environ.get('OMP_NUM_THREADS'),
        'MKL_NUM_THREADS': os.environ.get('MKL_NUM_THREADS'),
        'started_at': started, 'finished_at': summary['finished_at'],
        'wall_s': summary['wall_s'], 'exit_code': summary['exit_code'],
        'd5_script_sha256': input_hashes['d5_script']['sha256'],
        'd4_script_sha256': input_hashes['d4_script']['sha256'],
        'd4_overall_pass': d4_complete,
        'd1d3_manifest_verified': manifest_info['manifest_verified'],
    })
    return int(summary['exit_code'])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', type=Path, required=True)
    ap.add_argument('--d1d3-archive', type=Path,
                    default=DEFAULT_D1D3_ARCHIVE)
    ap.add_argument('--approval-basis', default='')
    ns = ap.parse_args()
    return run_d5(ns.out_dir, ns.d1d3_archive, ns.approval_basis)


if __name__ == '__main__':
    raise SystemExit(main())
