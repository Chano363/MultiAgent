"""Local P3 pairs: AB representation (A0/A1) or discrete prior (A1/A1-E)."""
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
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.algorithms.mappo_agent import AB_PRIORS, AB_REQUEST_CLASSES, ab_values_to_class_indices
from src.trainer.registry import Registry
from src.trainer.pilot_resume import (  # noqa: E402
    checkpoint_for_ep, eval_complete, prepare_resume,
)
from src.trainer.reward_pilot import (  # noqa: E402
    PRIOR_ARMS, design, evaluate_checkpoint, input_hashes, p3_pair,
    parse_experiment_yaml, validate_config, require_prior_launch, verify_p3_bc_group,
)

ROOT_BASE = Path('outputs/checkpoints/formation_10kt_1plus108')
EVAL_NAMES = ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20')
EXPECTED_OBS = {
    'A0': ('loco_ed_ab_base12', 12),
    'A1': ('loco_ed_ab_discrete_base12', 12),
    'A1-E': ('loco_ed_ab_discrete_base12', 12),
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
WALL_CAP_HOURS = 12


def _atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(text)
    os.replace(tmp, path)


def _atomic_json(path, payload):
    _atomic_text(path, json.dumps(payload, indent=2, allow_nan=False))


def run(*args):
    subprocess.run([sys.executable, *map(str, args)], check=True)


@torch.no_grad()
def prior_probe(root):
    """Frozen forward checks on actual reset observations. No rollout or update."""
    torch.set_num_threads(1)
    reports = {}
    reference = None
    for arm in PRIOR_ARMS:
        cfg = parse_experiment_yaml(root / arm / 'experiment.yaml')
        torch.manual_seed(cfg.seed)
        np.random.seed(cfg.seed)
        env, agent, _ = Registry.build(cfg, 'cpu')
        try:
            obs, _ = env.reset(seed=cfg.seed, options={'speed': cfg.init_speed_kmh / 3.6})
            flat = obs.flatten()
            logits = agent.policy(agent._batch_obs(flat))[2]
            probs = logits.softmax(-1).numpy()
            target = AB_PRIORS['explore' if arm == 'A1-E' else 'matched']
            np.testing.assert_allclose(probs, np.broadcast_to(target, probs.shape), atol=1e-7)
            det, _ = agent.select_actions(flat, deterministic=True)
            if np.any(det[1::2] != 0) or torch.count_nonzero(agent.policy.ab_head.weight):
                raise RuntimeError(f'{arm}: initialization is not state-independent FOLLOW')
            if reference is not None:
                np.testing.assert_array_equal(det, reference)
            reference = det
            counts = np.zeros(3, dtype=int)
            for _ in range(2048):
                action, lp = agent.select_actions(flat)
                np.testing.assert_allclose(agent.get_log_prob(flat, action), lp, atol=1e-6)
                counts += np.bincount(ab_values_to_class_indices(action[1::2]), minlength=3)
            np.testing.assert_allclose(counts / counts.sum(), target, atol=0.02)
            reports[arm] = dict(probabilities=probs[0].tolist(), sampled=counts.tolist(),
                                deterministic_ab=det[1::2].tolist())
        finally:
            env.close()
    return reports


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    arms = p3_pair(root)
    for arm in arms:
        path = root / arm / 'experiment.yaml'
        path.parent.mkdir(parents=True)
        path.write_text(yaml.safe_dump(design(root, arm, parallel=True), sort_keys=False))
        cfg = parse_experiment_yaml(path)
        validate_config(cfg)
        expected_mode = 'continuous' if arm == 'A0' else 'discrete'
        if (bool(cfg.env_cfg.get('formation_relative_speed_obs'))
                or cfg.env_cfg.get('ab_request_mode') != expected_mode):
            raise RuntimeError(f'{arm}: AB request configuration mismatch')
        run('scripts/check_start_conditions.py', '--experiment', path)
        run('scripts/check_env_cfg_effectiveness.py', path)
    if arms == PRIOR_ARMS:
        _atomic_json(root / 'prior_probe.json', prior_probe(root))
    run('scripts/probes/collect_env_fingerprint.py', '--label', root.name,
        '--out', root / 'fingerprint.json')
    _atomic_json(root / 'prepared.json', {
        'tag': root.name,
        'scope': 'preflight only; separate launch approval required',
        'arms': list(arms),
        'budget_per_arm': '20 updates x 4 env x 31500 steps',
        'expected_wall_hours': '8-10',
        'wall_cap_hours': WALL_CAP_HOURS,
        'cloud_cost': 0,
        'prepared_at': datetime.now().astimezone().isoformat(),
    })
    _atomic_json(root / 'inputs.json', input_hashes(root))
    _atomic_text(root / 'gate.ok', 'local P3 AB paired pilot preflight passed\n')
    print(f'PREPARED {root} inputs={len(json.loads((root / "inputs.json").read_text()))}')


_CLOSER_STALE_SINCE = {}


def _check_closer_heartbeat(root, now=None, grace_s=0.0, timeout_s=900.0):
    root = Path(root)
    now = time.time() if now is None else float(now)
    hb = root / 'closer.ok'
    stale = (not hb.is_file()) or (now - hb.stat().st_mtime > timeout_s)
    key = str(root)
    if not stale:
        _CLOSER_STALE_SINCE.pop(key, None)
        return
    since = _CLOSER_STALE_SINCE.setdefault(key, now)
    if grace_s <= 0 or now - since > grace_s:
        raise RuntimeError('local closer heartbeat stale')


def check_inputs(root, allow_closer_grace=False):
    for flag in ('gate.ok', 'launched'):
        if not (root / flag).is_file():
            raise RuntimeError(f'missing launch receipt: {flag}')
    require_prior_launch(root)
    if json.loads((root / 'inputs.json').read_text()) != input_hashes(root):
        raise RuntimeError('frozen pilot inputs changed')
    if (root / 'STOP').exists():
        raise RuntimeError('local closer requested stop')
    _check_closer_heartbeat(root, grace_s=300.0 if allow_closer_grace else 0.0)


def _write_exit_code(root, arm, rc):
    _atomic_text(root / arm / 'results' / 'exit_code.txt', f'{int(rc)}\n')


def _value_equal(got, want):
    if isinstance(want, bool):
        return bool(got) == want
    try:
        return abs(float(got) - float(want)) < 1e-9
    except (TypeError, ValueError):
        return got == want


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
    mode = meta.get('ab_request_mode', 'continuous')
    if mode != ('continuous' if arm == 'A0' else 'discrete'):
        raise RuntimeError(f'{arm}: ab_request_mode mismatch: {mode!r}')
    if arm in PRIOR_ARMS:
        if (obs.get('ab_request_mode') != 'discrete'
                or obs.get('ab_request_classes') != ['follow', 'apply', 'suppress']
                or obs.get('ab_request_values') != [0.0, -1.0, 1.0]):
            raise RuntimeError(f'{arm}: discrete observation schema missing: {obs}')
        prior = AB_PRIORS['explore' if arm == 'A1-E' else 'matched']
        if p3_pair(root) == PRIOR_ARMS and meta.get('ab_prior_probs') != list(prior):
            raise RuntimeError(f'{arm}: wrong AB initialization metadata')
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
    if arm == p3_pair(root)[0] and not (path / 'eval' / 'rule.json').is_file():
        raise RuntimeError(f'{arm}: missing shared rule evaluation')
    return path


def request_audit(path):
    """Count once per agent decision, not once per held step or physical brake."""
    counts, branches = Counter(), Counter()
    for ep in range(1, 21):
        for worker in range(4):
            file = path / 'results/decisions' / f'ep{ep:02d}/worker{worker}.npz'
            with np.load(file, allow_pickle=False) as z:
                steps = z['window_steps']
                starts = np.cumsum(steps) - steps
                classes = z['ab_request_class'][starts].astype(str)
                expected = np.array(AB_REQUEST_CLASSES)[
                    ab_values_to_class_indices(z['action'][:, 1::2])]
                if not np.array_equal(classes, expected):
                    raise RuntimeError(f'{file}: AB request trace mismatch')
                counts.update(classes.ravel())
                branches.update(z['ab_branch'][starts].astype(str).ravel())
    evaluations = {}
    for name in EVAL_NAMES:
        folder = path / 'eval' / name
        interval = json.loads((folder / 'intervals.json').read_text())['decision_interval']
        audit, = folder.glob('ed_audit_*.npz')
        with np.load(audit, allow_pickle=False) as z:
            requests = z['ab_request_class'][::interval].astype(str)
            if (not np.isin(requests, AB_REQUEST_CLASSES).all()
                    or not np.isfinite(z['actual_loco_ed']).all()):
                raise RuntimeError(f'{audit}: incomplete deterministic audit')
            evaluations[name] = dict(requests=dict(Counter(requests.ravel())),
                                     branches=dict(Counter(z['ab_branch'][::interval].ravel())))
    return dict(training_requests=dict(counts), training_branches=dict(branches),
                non_follow_rate=(counts['apply'] + counts['suppress']) / sum(counts.values()),
                deterministic=evaluations)


def _summary(root):
    arms = p3_pair(root)
    out = {'arms': {}, 'comparison': f'{arms[1]} vs {arms[0]}, both C reward 12D'}
    for arm in arms:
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
    if arms == PRIOR_ARMS:
        out['request_audit'] = {arm: request_audit(root / arm) for arm in arms}
    rule = json.loads((root / arms[0] / 'eval' / 'rule.json').read_text())
    m = rule['results']['decompose_M1_rl']
    out['rule'] = {k: m.get(k) for k in (
        'gap_err_mean_abs_m', 'peak_coupler_kN', 'band_rate',
        'rear_end_steps', 'gap_min_m', 'viol', 'reward')}
    out['bc_digests'] = verify_p3_bc_group(root)
    return out


def _repair_missing_evals(root, arms, resume_info):
    control, treatment = arms
    missing = {tuple(item) for item in resume_info.get('missing_evals', [])}
    for ep in range(5, int(resume_info['common_ep']) + 1, 5):
        for arm in (control, treatment):
            arm_dir = root / arm
            if (arm, ep) in missing:
                name = f'fixed_ep{ep:02d}'
                out = arm_dir / 'eval' / name
                report = arm_dir / 'eval' / f'{name}.json'
                if out.exists():
                    shutil.rmtree(out)
                if report.exists():
                    report.unlink()
                if arm == control:
                    marker = root / f'eval_done.ep{ep:02d}.{control}.json'
                    if marker.exists():
                        marker.unlink()
                ckpt = checkpoint_for_ep(arm_dir, ep)
                if ckpt is None:
                    raise RuntimeError(f'{arm}: checkpoint missing during eval repair ep{ep}')
                cfg = parse_experiment_yaml(arm_dir / 'experiment.yaml')
                evaluate_checkpoint(cfg, ep, ckpt.name)
            elif arm == control:
                marker = root / f'eval_done.ep{ep:02d}.{control}.json'
                if not marker.exists():
                    _atomic_json(marker, {'arm': control, 'ep': ep})
        for arm in arms:
            name = f'fixed_ep{ep:02d}'
            if not eval_complete(root / arm, name):
                raise RuntimeError(f'{arm}: evaluation {name} still incomplete after repair')


def _prepare_resume_run(root):
    arms = p3_pair(root)
    if not (root / 'gate.ok').is_file() or not (root / 'launched').is_file():
        raise RuntimeError('missing launch receipt before resume')
    if (root / 'FAILED').is_file():
        failed_text = (root / 'FAILED').read_text(errors='replace')
        for fatal in ('Fixed-60 safety/completion stop', 'frozen pilot inputs changed',
                      'BC deterministic replay mismatch', 'BC replay mismatch'):
            if fatal in failed_text:
                raise RuntimeError(f'refusing to resume a non-interruption failure: {fatal}')
    if (root / 'STOP').is_file():
        stop_text = (root / 'STOP').read_text(errors='replace')
        if any(s in stop_text for s in ('owner', '12h local time cap', 'STOP requested')):
            raise RuntimeError('refusing to resume after an explicit stop or time cap')
    if json.loads((root / 'inputs.json').read_text()) != input_hashes(root):
        raise RuntimeError('frozen pilot inputs changed')
    verify_p3_bc_group(root)
    info = prepare_resume(root, arms)
    prior_markers = {}
    for name in ('FAILED', 'STOP'):
        path = root / name
        if path.exists():
            prior_markers[name] = path.read_text(errors='replace')[:500]
    for name in ('FAILED', 'STOP'):
        path = root / name
        if path.exists():
            path.unlink()
    for arm in arms:
        for path in (root / arm / 'ABORTED_BY_INTERRUPTION.txt',
                     root / arm / 'results' / 'exit_code.txt'):
            if path.exists():
                path.unlink()
    plan_path = root / 'resume.json'
    history = []
    if plan_path.is_file():
        try:
            history = json.loads(plan_path.read_text()).get('resumes', [])
        except Exception:
            history = []
    history.append({
        'at': datetime.now().astimezone().isoformat(),
        'common_ep': info['common_ep'],
        'latest_before': info['latest_before'],
        'sources': info['sources'],
        'missing_evals': info['missing_evals'],
        'prior_markers': prior_markers,
    })
    _atomic_json(plan_path, {'resumes': history})
    _atomic_json(root / 'resume_plan.json', info)
    return info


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


def execute(root, resume_info=None):
    arms = p3_pair(root)
    control, treatment = arms
    resume = resume_info is not None
    with Path('outputs/logs/p3_ab_pair.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if shutil.disk_usage(root).free < 20 * 1024 ** 3:
            raise RuntimeError('insufficient free disk')
        check_inputs(root)
        if not resume:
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
            if resume:
                _repair_missing_evals(root, arms, resume_info)
            for arm in arms:
                path = root / arm
                results = path / 'results'
                if not resume:
                    results.mkdir(parents=True, exist_ok=False)
                elif not results.is_dir():
                    raise RuntimeError(f'{arm}: results directory missing on resume')
                log = (path / 'console.log').open('a' if resume else 'x')
                if resume:
                    log.write(f"\n=== RESUME after ep{resume_info['common_ep']} "
                              f"({datetime.now().astimezone().isoformat()}) ===\n")
                logs[arm] = log
                cmd = [sys.executable, '-u', 'run_training.py',
                       '--experiment', str(path / 'experiment.yaml')]
                if resume:
                    cmd += ['--resume', str(path / resume_info['sources'][arm])]
                procs[arm] = subprocess.Popen(
                    cmd, stdout=log, stderr=subprocess.STDOUT,
                    start_new_session=True, env=env)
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
                if len(rc_all) == len(arms):
                    break
                if time.time() - deadline_check >= 10:
                    check_inputs(root, allow_closer_grace=True)
                    deadline_check = time.time()
                time.sleep(2)
            for arm in arms:
                _write_exit_code(root, arm, rc_all[arm])
            for arm in arms:
                _verify_arm(root, arm)
            judge = root / f'{treatment}_vs_{control}.json'
            run('scripts/probes/judge_window_multiset.py',
                '--a-glob', root / treatment / 'eval' / 'fixed_ep*.json',
                '--b-glob', root / control / 'eval' / 'fixed_ep*.json',
                '--viol-cap', '19384', '--out', judge)
            summary = _summary(root)
            summary['judge'] = json.loads(judge.read_text())
            _atomic_json(root / 'summary.json', summary)
            _atomic_json(root / 'verification.json', {
                'ok': True,
                'completed_at': datetime.now().astimezone().isoformat(),
                'arms': {arm: {'exit_code': rc_all[arm]} for arm in arms},
                'bc_digests': summary['bc_digests'],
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
                                 f'P3 AB paired pilot aborted: {exc!r}\n')
            raise
        finally:
            for handle in logs.values():
                try:
                    handle.close()
                except Exception:
                    pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['prepare', 'run', 'resume_prepare', 'resume'])
    parser.add_argument('tag')
    ns = parser.parse_args()
    if not re.fullmatch(r'p3_ab_(pair|prior)_s2_\d{8}_\d{6}', ns.tag):
        parser.error('use p3_ab_{pair|prior}_s2_YYYYMMDD_HHMMSS')
    base = ROOT_BASE / ns.tag
    if ns.mode == 'prepare':
        prepare(base)
        return
    if ns.mode == 'resume_prepare':
        _prepare_resume_run(base)
        print(f'RESUME_PREPARED {base}')
        return
    with (base / 'supervisor.log').open('x' if ns.mode == 'run' else 'a') as stream:
        os.dup2(stream.fileno(), 1)
        os.dup2(stream.fileno(), 2)
        try:
            if ns.mode == 'resume':
                plan = base / 'resume_plan.json'
                info = (json.loads(plan.read_text()) if plan.is_file()
                        else _prepare_resume_run(base))
                execute(base, resume_info=info)
            else:
                execute(base)
        except BaseException as exc:
            _atomic_text(base / 'FAILED', repr(exc) + '\n')
            raise
        _atomic_text(base / 'FINISHED', 'two P3 AB paired pilot arms completed\n')


if __name__ == '__main__':
    main()
