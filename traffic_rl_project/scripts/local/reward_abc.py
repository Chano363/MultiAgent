"""Prepare and supervise the single-seed local diagnostic (scheduled task only)."""
import argparse
import csv
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.trainer.reward_pilot import (  # noqa: E402
    design, input_hashes, parse_experiment_yaml, validate_config,
)


def run(*args):
    subprocess.run([sys.executable, *args], check=True)


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    for arm in 'ABC':
        path = root / arm / 'experiment.yaml'
        path.parent.mkdir()
        path.write_text(yaml.safe_dump(design(root, arm), sort_keys=False))
        validate_config(parse_experiment_yaml(path))
        run('scripts/check_start_conditions.py', '--experiment', path)
        run('scripts/check_env_cfg_effectiveness.py', path)
    run('scripts/probes/collect_env_fingerprint.py', '--label', 'local',
        '--out', root / 'fingerprint.json')
    (root / 'inputs.json').write_text(json.dumps(input_hashes(root), indent=2))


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


def train(root, arm):
    check_inputs(root)
    path = root / arm
    results = path / 'results'
    results.mkdir()
    cmd = [sys.executable, '-u', 'run_training.py', '--experiment', path / 'experiment.yaml']
    with (path / 'console.log').open('x') as log:
        proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        (path / 'pid.txt').write_text(str(proc.pid))
        try:
            while True:
                try:
                    rc = proc.wait(timeout=120)
                    break
                except subprocess.TimeoutExpired:
                    check_inputs(root)
        except BaseException:
            if proc.poll() is None:
                os.killpg(proc.pid, 15)
                proc.wait()
            raise
    (results / 'exit_code.txt').write_text(f'{rc}\n')
    if rc:
        raise RuntimeError(f'{arm}: training failed rc={rc}')
    history, = results.glob('train_history_*.csv')
    with history.open() as f:
        rows = list(csv.DictReader(f))
    meta = json.loads((results / 'metadata.json').read_text())
    if ('训练完成' not in (results / 'run.log').read_text() or len(rows) != 20
            or meta['seed'] != 2 or meta['critic'] != 'per_agent'
            or len(list((results / 'decisions').glob('ep*/worker*.npz'))) != 80
            or len(list((path / 'eval').glob('fixed_ep*.json'))) != 4
            or not (path / 'eval/bc.json').is_file()):
        raise RuntimeError(f'{arm}: incomplete record')
    check_inputs(root)


def execute(root):
    with Path('outputs/logs/reward_abc.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if shutil.disk_usage(root).free < 15 * 1024 ** 3:
            raise RuntimeError('insufficient free disk')
        check_inputs(root)
        with (root / 'started').open('x') as f:
            f.write(str(os.getpid()))
        for arm in 'ABC':
            try:
                train(root, arm)
            except BaseException as exc:
                (root / arm / 'ABORTED_BY_INTERRUPTION.txt').write_text(repr(exc))
                raise
        for new, old in ('BA', 'CB', 'CA'):
            run('scripts/probes/judge_window_multiset.py',
                '--a-glob', root / new / 'eval/fixed_ep*.json',
                '--b-glob', root / old / 'eval/fixed_ep*.json',
                '--viol-cap', '19384', '--out', root / f'{new}_vs_{old}.json')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['prepare', 'run'])
    parser.add_argument('tag')
    ns = parser.parse_args()
    if not re.fullmatch(r'reward_abc_s2_\d{8}_\d{6}', ns.tag):
        parser.error('use reward_abc_s2_YYYYMMDD_HHMMSS')
    base = Path('outputs/checkpoints/formation_10kt_1plus108') / ns.tag
    if ns.mode == 'prepare':
        prepare(base)
    else:
        with (base / 'supervisor.log').open('x') as stream:
            os.dup2(stream.fileno(), 1)
            os.dup2(stream.fileno(), 2)
            try:
                execute(base)
            except BaseException as exc:
                (base / 'FAILED').write_text(repr(exc))
                raise
            (base / 'FINISHED').write_text('three diagnostic arms completed\n')
