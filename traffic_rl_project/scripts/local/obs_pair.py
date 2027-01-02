"""Local paired observation pilot: C reward, 12D vs 14D relative-speed observation."""
import argparse
import csv
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.trainer.reward_pilot import (  # noqa: E402
    design, input_hashes, parse_experiment_yaml, validate_config,
)

ARMS = ('D0', 'D1')
ROOT_BASE = Path('outputs/checkpoints/formation_10kt_1plus108')
EVAL_NAMES = ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20')
EXPECTED_OBS = {
    'D0': ('loco_ed_ab_base12', 12),
    'D1': ('loco_ed_ab_relative_speed_v1', 14),
}
EXPECTED_REWARD = {
    'speed_band_shape': 'ref',
    'speed_ref_w': 0.0,
    'speed_under_w': 10.0,
    'gap_eff_shape': 'valid_l1',
    'gap_eff_w': 24.0,
    'gap_eff_scale_m': 150.0,
    'reward_combine': 'add',
}


def _atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(text)
    os.replace(tmp, path)


def _atomic_json(path, payload):
    _atomic_text(path, json.dumps(payload, indent=2, allow_nan=False))


def run(*args):
    subprocess.run([sys.executable, *map(str, args)], check=True)


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    for arm in ARMS:
        path = root / arm / 'experiment.yaml'
        path.parent.mkdir(parents=True)
        path.write_text(yaml.safe_dump(design(root, arm), sort_keys=False))
        cfg = parse_experiment_yaml(path)
        validate_config(cfg)
        if bool(cfg.env_cfg.get('formation_relative_speed_obs')) != (arm == 'D1'):
            raise RuntimeError(f'{arm}: observation switch mismatch')
        run('scripts/check_start_conditions.py', '--experiment', path)
        run('scripts/check_env_cfg_effectiveness.py', path)
    run('scripts/probes/collect_env_fingerprint.py', '--label', 'obs_pair_local',
        '--out', root / 'fingerprint.json')
    _atomic_json(root / 'prepared.json', {
        'tag': root.name,
        'owner_approval': 'local run approved after ADR-118 review',
        'arms': {'D0': 'C reward, base12', 'D1': 'C reward, relative_speed_v1 14D'},
        'budget_per_arm': '20 updates x 4 env x 31500 steps',
        'wall_cap_hours': 48,
        'prepared_at': datetime.now().astimezone().isoformat(),
    })
    _atomic_json(root / 'inputs.json', input_hashes(root))
    _atomic_text(root / 'gate.ok', 'local observation pilot preflight passed\n')
    print(f'PREPARED {root} inputs={len(json.loads((root / "inputs.json").read_text()))}')


def check_inputs(root):
    for flag in ('gate.ok', 'launched'):
        if not (root / flag).is_file():
            raise RuntimeError(f'missing launch receipt: {flag}')
    if json.loads((root / 'inputs.json').read_text()) != input_hashes(root):
        raise RuntimeError('frozen pilot inputs changed')
    if (root / 'STOP').exists():
        raise RuntimeError('local closer requested stop')
    if time.time() - (root / 'closer.ok').stat().st_mtime > 900:
        raise RuntimeError('local closer heartbeat stale')


def _write_exit_code(root, arm, rc):
    _atomic_text(root / arm / 'results' / 'exit_code.txt', f'{int(rc)}\n')


def _verify_arm(root, arm):
    path = root / arm
    results = path / 'results'
    rc_file = results / 'exit_code.txt'
    if not rc_file.is_file() or rc_file.read_text().strip() != '0':
        raise RuntimeError(f'{arm}: nonzero or missing train exit_code')
    if '训练完成' not in (results / 'run.log').read_text():
        raise RuntimeError(f'{arm}: run.log lacks completion marker')
    history, = results.glob('train_history_*.csv')
    with history.open() as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 20:
        raise RuntimeError(f'{arm}: train history rows={len(rows)}')
    meta = json.loads((results / 'metadata.json').read_text())
    if meta.get('seed') != 2 or meta.get('critic') != 'per_agent':
        raise RuntimeError(f'{arm}: metadata identity mismatch')
    obs = meta.get('observation_schema') or {}
    expected_name, expected_dim = EXPECTED_OBS[arm]
    if obs.get('name') != expected_name or obs.get('dimension') != expected_dim:
        raise RuntimeError(f'{arm}: observation schema mismatch: {obs}')
    runtime = meta.get('reward_runtime') or {}
    if any(not _value_equal(runtime.get(k), v) for k, v in EXPECTED_REWARD.items()):
        raise RuntimeError(f'{arm}: reward runtime mismatch: {runtime}')
    if len(list((results / 'decisions').glob('ep*/worker*.npz'))) != 80:
        raise RuntimeError(f'{arm}: missing decision trace files')
    for name in EVAL_NAMES:
        rep = path / 'eval' / f'{name}.json'
        if not rep.is_file():
            raise RuntimeError(f'{arm}: missing eval {rep}')
        summary = json.loads(rep.read_text())
        m = summary['results']['decompose_M1_rl']
        if not summary.get('completed') or not (0 < m['peak_coupler_kN'] <= 1500
                and m['band_rate'] >= 0.90 and m['rear_end_steps'] == 0
                and m['gap_min_m'] > 0):
            raise RuntimeError(f'{arm}: failed deterministic check {rep}')
        for key in ('pair_mae_m', 'pair_missing_steps', 'relative_speed_mae_mps',
                    'terms_by_valid_pair_count'):
            if key not in summary:
                raise RuntimeError(f'{arm}: missing summary field {key} in {rep}')
    if arm == 'D0' and not (path / 'eval' / 'rule.json').is_file():
        raise RuntimeError('D0: missing shared rule evaluation')
    return path


def _value_equal(got, want):
    if isinstance(want, bool):
        return bool(got) == want
    try:
        return abs(float(got) - float(want)) < 1e-9
    except (TypeError, ValueError):
        return got == want


def _summary(root):
    out = {'arms': {}, 'judges': {}, 'comparison': 'D1 (14D) vs D0 (12D), both C reward'}
    for arm in ARMS:
        evals = {}
        for name in EVAL_NAMES:
            d = json.loads((root / arm / 'eval' / f'{name}.json').read_text())
            m = d['results']['decompose_M1_rl']
            evals[name] = {
                'gap_err_mean_abs_m': m['gap_err_mean_abs_m'],
                'peak_coupler_kN': m['peak_coupler_kN'],
                'band_rate': m['band_rate'],
                'rear_end_steps': m['rear_end_steps'],
                'gap_min_m': m['gap_min_m'],
                'viol': m['viol'],
                'reward': m['reward'],
                'time_s': d.get('time_s'),
                'pair_mae_m': d.get('pair_mae_m'),
                'pair_missing_steps': d.get('pair_missing_steps'),
                'relative_speed_mae_mps': d.get('relative_speed_mae_mps'),
            }
        out['arms'][arm] = evals
    rule = json.loads((root / 'D0' / 'eval' / 'rule.json').read_text())
    m = rule['results']['decompose_M1_rl']
    out['rule'] = {k: m.get(k) for k in (
        'gap_err_mean_abs_m', 'peak_coupler_kN', 'band_rate',
        'rear_end_steps', 'gap_min_m', 'viol', 'reward')}
    return out


def _kill_process(proc):
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def execute(root):
    with Path('outputs/logs/obs_pair.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if shutil.disk_usage(root).free < 20 * 1024 ** 3:
            raise RuntimeError('insufficient free disk')
        check_inputs(root)
        with (root / 'started').open('x') as f:
            f.write(str(os.getpid()))
        procs = {}
        logs = {}
        rc_all = {}
        env = os.environ.copy()
        for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
                    'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
            env[key] = '1'
        try:
            for arm in ARMS:
                path = root / arm
                results = path / 'results'
                results.mkdir(parents=True, exist_ok=False)
                log = (path / 'console.log').open('x')
                logs[arm] = log
                procs[arm] = subprocess.Popen(
                    [sys.executable, '-u', 'run_training.py', '--experiment',
                     str(path / 'experiment.yaml')],
                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=env)
                (path / 'pid.txt').write_text(str(procs[arm].pid))
            deadline_check = time.time()
            while True:
                _atomic_json(root / 'supervisor_heartbeat.json', {
                    'ts': datetime.now().astimezone().isoformat(),
                    'tag': root.name,
                    'pids': {a: p.pid for a, p in procs.items()},
                    'exit_codes': rc_all,
                    'alive': {a: p.poll() is None for a, p in procs.items()},
                })
                for arm, proc in procs.items():
                    if arm not in rc_all:
                        rc = proc.poll()
                        if rc is not None:
                            rc_all[arm] = int(rc)
                            if rc != 0:
                                raise RuntimeError(f'{arm} exited rc={rc}')
                if len(rc_all) == len(ARMS):
                    break
                if time.time() - deadline_check >= 10:
                    check_inputs(root)
                    deadline_check = time.time()
                time.sleep(2)
            for arm in ARMS:
                _write_exit_code(root, arm, rc_all[arm])
            for arm in ARMS:
                _verify_arm(root, arm)
            run('scripts/probes/judge_window_multiset.py',
                '--a-glob', root / 'D1' / 'eval' / 'fixed_ep*.json',
                '--b-glob', root / 'D0' / 'eval' / 'fixed_ep*.json',
                '--viol-cap', '19384', '--out', root / 'D1_vs_D0.json')
            summary = _summary(root)
            summary['judge'] = json.loads((root / 'D1_vs_D0.json').read_text())
            _atomic_json(root / 'summary.json', summary)
            _atomic_json(root / 'verification.json', {
                'ok': True,
                'completed_at': datetime.now().astimezone().isoformat(),
                'arms': {arm: {'exit_code': rc_all[arm]} for arm in ARMS},
            })
        except BaseException as exc:
            for proc in procs.values():
                _kill_process(proc)
            for arm, proc in procs.items():
                if arm not in rc_all:
                    rc = proc.poll()
                    if rc is None:
                        try:
                            rc = proc.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            rc = -999
                    rc_all[arm] = int(rc)
                _write_exit_code(root, arm, rc_all[arm])
                if rc_all[arm] != 0:
                    _atomic_text(root / arm / 'ABORTED_BY_INTERRUPTION.txt',
                                 f'observation pilot aborted: {exc!r}\n')
            raise
        finally:
            for handle in logs.values():
                try:
                    handle.close()
                except Exception:
                    pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['prepare', 'run'])
    parser.add_argument('tag')
    ns = parser.parse_args()
    if not re.fullmatch(r'obs_pair_s2_\d{8}_\d{6}', ns.tag):
        parser.error('use obs_pair_s2_YYYYMMDD_HHMMSS')
    base = ROOT_BASE / ns.tag
    if ns.mode == 'prepare':
        prepare(base)
        return
    with (base / 'supervisor.log').open('x') as stream:
        os.dup2(stream.fileno(), 1)
        os.dup2(stream.fileno(), 2)
        try:
            execute(base)
        except BaseException as exc:
            _atomic_text(base / 'FAILED', repr(exc) + '\n')
            raise
        _atomic_text(base / 'FINISHED', 'two observation pilot arms completed\n')


if __name__ == '__main__':
    main()
