"""Serial local stage 1a coordinator; invoke only through its scheduled task."""

import argparse
import csv
import hashlib
import json
import logging
import math
import os
import signal
import subprocess
import sys
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

EVIDENCE = Path('/mnt/d/Code/MultiAgent/traffic_rl_project/outputs/logs/review/stage1a_earlystop_s2_20261226_161840')
INPUTS = None
BC_SHA256 = 'c422d58d9b783e36f83edc6e55b0d745c892591b7b4d043e1bf4466dc2b6b8a9'
HEARTBEAT_LIMIT = 900
HEARTBEAT_CLOCK = 'CLOCK_BOOTTIME'


def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def heartbeat_clock():
    """Linux boot-wide clock, shared across processes and including suspend."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def finite_json_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('non-finite JSON number')
    return result


def reject_json_constant(value):
    raise ValueError(f'invalid JSON constant: {value}')


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class DuplicateCoordinator(RuntimeError):
    """Another coordinator owns the lock; never write a failure for this."""


@contextmanager
def single_instance(path):
    """Kernel-held, non-blocking lock, retained until all children are reaped."""
    import fcntl

    with Path(path).open('a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise DuplicateCoordinator('coordinator already running') from exc
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def initialize():
    global INPUTS, CAPTURE_ROOT, TRAIN_ROOT
    INPUTS = json.loads((EVIDENCE / 'inputs.json').read_text(encoding='utf-8'))
    if Path(INPUTS['runtime']).resolve() != ROOT.resolve():
        raise RuntimeError('entry is not the registered isolated runtime')
    os.chdir(ROOT)
    CAPTURE_ROOT = ROOT / 'outputs/checkpoints/formation_10kt_1plus108' / INPUTS['capture_tag']
    TRAIN_ROOT = ROOT / 'outputs/checkpoints/formation_10kt_1plus108' / INPUTS['train_tag']


def arms():
    return ('C', 'V') if INPUTS.get('experiment_kind') == 'value_target_denominator_v3_1' \
        else ('C', 'E')


def append_event(name, payload):
    with (EVIDENCE / name).open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(payload, allow_nan=False) + '\n')
        stream.flush()
        os.fsync(stream.fileno())


def heartbeat_status(now=None, *, clock_now=None, current_boot_id=None):
    """Only same-boot CLOCK_BOOTTIME age decides freshness; wall times diagnose."""
    path = EVIDENCE / 'closer.ok'
    report = {'checked_at': now, 'path': str(path), 'limit_s': HEARTBEAT_LIMIT,
              'clock_source': HEARTBEAT_CLOCK, 'reader_boottime_s': None,
              'reader_boot_id': None, 'age_s': None, 'wall_age_s': None,
              'mtime_age_s': None}
    try:
        with path.open(encoding='utf-8') as stream:
            report['mtime'] = os.fstat(stream.fileno()).st_mtime
            heartbeat = json.load(stream, parse_float=finite_json_float,
                                  parse_constant=reject_json_constant)
        # Both clocks are sampled AFTER the complete read, never before it.
        clock_now = heartbeat_clock() if clock_now is None else clock_now
        now = time.time() if now is None else now
        current_boot_id = boot_id() if current_boot_id is None else current_boot_id
        report['checked_at'] = now
        report['reader_boottime_s'] = clock_now
        report['reader_boot_id'] = current_boot_id
        report['heartbeat'] = heartbeat
        report['mtime_age_s'] = now - report['mtime']
        if not isinstance(heartbeat, dict):
            report['status'] = 'invalid_payload'
            return report
        if finite_number(heartbeat.get('checked_at')):
            report['wall_age_s'] = now - heartbeat['checked_at']
        if (heartbeat.get('writer') != 'stage1a_guard'
                or type(heartbeat.get('rc')) is not int or heartbeat['rc'] != 0
                or heartbeat.get('runtime') != str(ROOT.resolve())
                or heartbeat.get('script_sha256') != sha256_file(__file__)):
            report['status'] = 'invalid_writer_or_result'
        elif not isinstance(heartbeat.get('boot_id'), str) or not heartbeat['boot_id']:
            report['status'] = 'missing_boot_id'
        elif heartbeat['boot_id'] != current_boot_id:
            report['status'] = 'boot_mismatch'
        elif heartbeat.get('clock_source') != HEARTBEAT_CLOCK:
            report['status'] = 'invalid_clock_source'
        elif (not finite_number(heartbeat.get('boottime_s'))
              or heartbeat['boottime_s'] < 0
              or not finite_number(heartbeat.get('checked_at'))):
            report['status'] = 'invalid_payload'
        else:
            report['age_s'] = clock_now - heartbeat['boottime_s']
            if report['age_s'] < 0:
                report['status'] = 'negative_age'
            elif report['age_s'] > HEARTBEAT_LIMIT:
                report['status'] = 'stale'
            else:
                report['status'] = 'ok'
    except FileNotFoundError:
        report['status'] = 'missing'
    except (ValueError, TypeError, KeyError):
        report['status'] = 'invalid_payload'
    return report


def process_identity(pid):
    path = Path('/proc') / str(int(pid))
    raw = (path / 'stat').read_text()
    fields = raw[raw.rfind(')') + 2:].split()
    return {'pid': int(pid), 'start_ticks': int(fields[19]),
            'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
            'state': fields[0], 'cwd': str((path / 'cwd').resolve(strict=True)),
            'argv': (path / 'cmdline').read_bytes().decode().rstrip('\0').split('\0')}


def guard_check():
    """Check/close out only. This function cannot launch any subprocess."""
    with single_instance(EVIDENCE / 'guard.lock'):
        active_path = EVIDENCE / 'active.json'
        status = 'formal_training_not_running'
        anomaly = None
        active = None
        if active_path.is_file():
            active = json.loads(active_path.read_text(encoding='utf-8'))
            try:
                actual = process_identity(active['pid'])
            except (FileNotFoundError, ProcessLookupError):
                actual = None
            dead = actual is None or actual['state'] == 'Z'
            if dead:
                # A normal child may exit just before the coordinator reaps it.
                # Require the SAME unreaped identity on two independent passes.
                observed = EVIDENCE / 'guard_observed_missing.json'
                prior = json.loads(observed.read_text()) if observed.is_file() else {}
                key = {k: active.get(k) for k in ('pid', 'start_ticks', 'started')}
                if prior.get('identity') == key:
                    anomaly = {'reason': 'child_missing_after_two_guard_passes',
                               'active': active, 'first_seen': prior['checked_at']}
                else:
                    write_json(observed, {'identity': key, 'checked_at': time.time()})
                    status = 'child_exit_awaiting_coordinator_receipt'
            elif (actual['start_ticks'] != active.get('start_ticks')
                    or actual['boot_id'] != active.get('boot_id')
                    or actual['argv'] != active.get('argv')
                    or actual['cwd'] != str(ROOT.resolve())):
                anomaly = {'reason': 'child_missing_or_identity_mismatch',
                           'active': active, 'actual': actual}
            else:
                status = ('formal_training_running' if active['label'] in (
                    'train_C', 'train_E', 'train_V')
                          else 'preflight_running_not_formal_training')
                parent = active.get('coordinator', {})
                try:
                    owner = process_identity(parent['pid'])
                except (OSError, KeyError):
                    owner = None
                if (owner is None or owner['state'] == 'Z'
                        or owner['start_ticks'] != parent.get('start_ticks')
                        or owner['boot_id'] != parent.get('boot_id')):
                    anomaly = {'reason': 'coordinator_dead', 'active': active}
                    # Only the recorded session leader, with exact command,
                    # cwd and birth identity, may be terminated by this guard.
                    current = process_identity(active['pid'])
                    keys = ('pid', 'start_ticks', 'boot_id', 'argv', 'cwd')
                    if (all(current[k] == actual[k] for k in keys)
                            and os.getpgid(active['pid']) == active['pid']):
                        os.killpg(active['pid'], signal.SIGTERM)
                        anomaly['signal'] = 'SIGTERM_verified_child_group'
            if anomaly:
                # Do not signal an uncertain/recycled PID. Tell its coordinator
                # to stop its own child group, and retain the original active record.
                stop = EVIDENCE / 'STOP'
                if not stop.exists():
                    write_json(stop, anomaly, exclusive=True)
                mark_interrupted(active['label'], active.get('partial_dir'))
                append_event('guard_anomalies.jsonl', anomaly)
        receipt = {'writer': 'stage1a_guard', 'checked_at': time.time(),
                   'clock_source': HEARTBEAT_CLOCK, 'boottime_s': heartbeat_clock(),
                   'boot_id': boot_id(), 'pid': os.getpid(),
                   'rc': 1 if anomaly else 0, 'runtime': str(ROOT.resolve()),
                   'script_sha256': sha256_file(__file__), 'status': status,
                   'active': active, 'anomaly': anomaly}
        append_event('guard_heartbeat.jsonl', receipt)
        if not anomaly:
            write_json(EVIDENCE / 'closer.ok', receipt)
        return receipt


def mark_interrupted(label, partial_dir=None):
    if label in ('train_C', 'train_E', 'train_V'):
        arm = label[-1]
        path = TRAIN_ROOT / arm
        results = ROOT / 'outputs/results/formation_10kt_1plus108' / INPUTS['train_tag'] / arm
        candidates = (path, results)
        history = list(results.glob('train_history_*.csv'))
        exit_code = results / 'exit_code.txt'
        log = results / 'run.log'
        if len(history) == 1 and exit_code.is_file() and log.is_file():
            with history[0].open(newline='', encoding='utf-8-sig') as stream:
                complete = len(list(csv.DictReader(stream))) == 20
            if (complete and exit_code.read_text().strip() == '0'
                    and '训练完成' in log.read_text(encoding='utf-8')):
                candidates = ()
    elif partial_dir:
        path = Path(partial_dir).resolve()
        path.relative_to(ROOT / 'outputs')
        candidates = () if (path / 'result.json').is_file() else (path,)
    else:
        candidates = ()
    for path in candidates:
        marker = path / 'ABORTED_BY_INTERRUPTION.txt'
        if path.is_dir() and not marker.exists():
            with marker.open('x', encoding='utf-8') as stream:
                stream.write('Interrupted; retain partial artifacts, do not resume or cite '
                             'as a completed run. See coordinator/guard incident records.\n')


def write_json(path, payload, exclusive=False):
    path = Path(path)
    if exclusive:
        with path.open('x', encoding='utf-8') as stream:
            json.dump(payload, stream, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
    else:
        temp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
        temp.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding='utf-8')
        os.replace(temp, path)


def check_closer():
    settings = json.loads(settings_path().read_text(encoding='utf-8-sig'))
    if settings.get('verified') is not True or settings.get('guard_result') != 0:
        raise RuntimeError('independent closer settings/heartbeat not verified')
    if (EVIDENCE / 'STOP').exists():
        raise RuntimeError('external stop requested')
    report = heartbeat_status()
    if report['status'] != 'ok':
        report['settings'] = settings
        append_event('heartbeat_failures.jsonl', report)
        raise RuntimeError(f"independent closer heartbeat: {report['status']}")


def check_runtime():
    manifest_path = EVIDENCE / 'runtime_manifest.json'
    if sha256_file(manifest_path) != INPUTS['runtime_manifest_sha256']:
        raise RuntimeError('runtime manifest changed')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    # Only original source, configs and model files are in this check.  The
    # isolated runtime output tree and the stage1a orchestration scripts are
    # intentionally outside the production-source fingerprint.
    for name, expected in manifest.items():
        if (name.startswith('outputs/')
                or (name.startswith('scripts/local/stage1a_')
                    and INPUTS.get('experiment_kind') != 'value_target_denominator_v3_1')):
            if name.startswith('outputs/sim_validation/'):
                path = EVIDENCE / 'runtime' / name
                if not path.is_file() or sha256_file(path) != expected:
                    raise RuntimeError(f'frozen runtime changed: {name}')
            continue
        path = ROOT / name
        if not path.is_file() or path.is_symlink() or sha256_file(path) != expected:
            raise RuntimeError(f'frozen runtime changed: {name}')
    frozen_roots = ('src/', 'configs/', 'scripts/')
    actual = {path.relative_to(ROOT).as_posix()
              for directory in frozen_roots for path in (ROOT / directory).rglob('*.py')}
    expected_py = {name for name in manifest if name.endswith('.py')
                   and name.startswith(frozen_roots)
                   and not name.startswith('outputs/')}
    if actual != expected_py:
        raise RuntimeError(f'frozen runtime Python file set changed: '
                           f'added={sorted(actual - expected_py)}, '
                           f'missing={sorted(expected_py - actual)}')


def stop_group(process):
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def run_child(label, args, *, env=None, partial_dir=None):
    check_closer()
    check_runtime()
    started = time.time()
    log = EVIDENCE / f'{label}.log'
    with log.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps({'argv': args, 'start': started}) + '\n')
        stream.flush()
        process = subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                   stdout=stream, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        if label == 'start':
            with (EVIDENCE / 'run.log').open('a', encoding='utf-8') as main_log:
                pass
        identity = process_identity(process.pid)
        active = {
            'label': label, 'pid': process.pid, 'argv': args,
            'partial_dir': str(partial_dir) if partial_dir else None,
            'started': started, 'start_ticks': identity['start_ticks'],
            'boot_id': identity['boot_id'],
            'coordinator': process_identity(os.getpid()),
        }
        write_json(EVIDENCE / 'active.json', active)
        try:
            while process.poll() is None:
                check_closer()
                time.sleep(2)
            rc = process.returncode
            if rc != 0:
                stop_group(process)
                raise RuntimeError(f'{label} exited {rc}')
        except BaseException:
            stop_group(process)
            mark_interrupted(label, partial_dir)
            raise
        finally:
            receipt = {
                'label': label, 'pid': process.pid,
                'rc': process.poll(), 'elapsed_s': time.time() - started,
                'started': started, 'ended': time.time(),
            }
            append_event('child_exits.jsonl', receipt)
            if label in ('train_C', 'train_E', 'train_V'):
                result_dir = (ROOT / 'outputs/results/formation_10kt_1plus108'
                              / INPUTS['train_tag'] / label[-1])
                result_dir.mkdir(parents=True, exist_ok=True)
                (result_dir / 'exit_code.txt').write_text(
                    str(receipt['rc']), encoding='utf-8')
            write_json(EVIDENCE / 'last_child.json', receipt)
            (EVIDENCE / 'active.json').unlink(missing_ok=True)
    check_runtime()
    return time.time() - started


def launch_receipt(root, arm, phase):
    config = root / arm / 'experiment.yaml'
    receipt = {
        'arm': arm, 'phase': phase, 'closer_verified': True,
        'preflight_pass': phase == 'train', 'bc_sha256': BC_SHA256,
        'experiment_sha256': sha256_file(config),
    }
    check_closer()
    if INPUTS.get('experiment_kind') == 'value_target_denominator_v3_1':
        preflight = json.loads((root / 'value_preflight.json').read_text())
        receipt.update(
            experiment_kind=INPUTS['experiment_kind'],
            preflight_sha256=sha256_file(root / 'value_preflight.json'),
            authorization_sha256=sha256_file(root / 'owner_authorization.json'),
            runtime_manifest_sha256=sha256_file(root / 'value_runtime_manifest.json'),
            selector_verification_sha256=preflight['selector_verification_sha256'])
    write_json(root / 'launch_receipt.json', receipt)


def collector_command(cfg_path, checkpoint, out):
    return [sys.executable, '-u', 'scripts/probes/paired_reward_collector.py',
            '--experiment', str(cfg_path), '--checkpoint', str(checkpoint),
            '--eval-seed', '0', '--fixed-speed', '60', '--max-steps', '45000',
            '--out-dir', str(out)]


def validate_bc(out, cfg):
    from src.trainer.dual_rate_e4 import audit_dual_rate_eval, check_eval_protocol
    from src.trainer.reward_pilot import summarize

    for name in ('result.json', 'trajectory.npz', 'intervals.json'):
        if not (out / name).is_file():
            raise RuntimeError(f'shared BC original missing: {out / name}')
    summary = summarize(out, cfg.env_cfg)
    protocol = check_eval_protocol(out / 'result.json', 'R', env_cfg=cfg.env_cfg)
    audit = audit_dual_rate_eval(
        out, 'R', v_min=float(cfg.env_cfg.get('v_min', 11.111)),
        v_max=float(cfg.env_cfg.get('v_max', 20.833333333333332)))
    metric = summary['results']['decompose_M1_rl']
    if not (summary['checkpoint_sha256'] == BC_SHA256 and protocol['ok'] and audit['ok']
            and summary['route_complete'] and summary['completed']
            and 0 < metric['peak_coupler_kN'] <= 1500
            and metric['band_rate'] >= 0.90 and metric['rear_end_steps'] == 0
            and metric['gap_min_m'] > 0):
        raise RuntimeError('shared BC failed D4 safety/completion')
    summary.pop('source', None)
    summary['protocol'] = protocol
    summary['request_to_output_audit'] = audit
    return summary


def exact_trajectories(first, other):
    import numpy as np

    with np.load(first / 'trajectory.npz', allow_pickle=False) as a, \
            np.load(other / 'trajectory.npz', allow_pickle=False) as b:
        if set(a.files) != set(b.files):
            raise RuntimeError('BC trajectory fields differ between replays')
        for name in a.files:
            left, right = a[name], b[name]
            if left.shape != right.shape or left.dtype != right.dtype:
                raise RuntimeError(f'BC trajectory shape/type differs: {name}')
            equal_nan = np.issubdtype(left.dtype, np.inexact)
            if not np.array_equal(left, right, equal_nan=equal_nan):
                raise RuntimeError(f'BC trajectory differs: {name}')


def shared_bc():
    from src.trainer.config_schema import parse_experiment_yaml

    arm = CAPTURE_ROOT / 'C'
    config = arm / 'experiment.yaml'
    cfg = parse_experiment_yaml(config)
    first_summary = None
    first_out = None
    for index in range(1, 4):
        out = arm / 'eval' / f'bc_replay_{index}'
        run_child(f'bc_replay_{index}', collector_command(config, arm / 'bc_warmstart.pt', out),
                  partial_dir=out)
        summary = validate_bc(out, cfg)
        write_json(EVIDENCE / f'bc_replay_{index}.json', summary, exclusive=True)
        if index == 1:
            if summary['steps'] > 29925:
                raise RuntimeError('first BC replay exceeds the pre-registered step bound')
            first_summary, first_out = summary, out
        else:
            if summary != first_summary:
                raise RuntimeError('shared BC replay summary differs')
            exact_trajectories(first_out, out)
    write_json(EVIDENCE / 'bc_verified.json',
               {'status': 'PASS', 'steps': first_summary['steps']}, exclusive=True)
    return first_summary


def reuse_preflight():
    """Revalidate original evidence and version-bound comparison, never collect."""
    if INPUTS.get('experiment_kind') == 'value_target_denominator_v3_1':
        from src.trainer.stage1a_value_preflight import run_preflight
        return run_preflight(EVIDENCE, TRAIN_ROOT, INPUTS, run_child)
    binding = INPUTS.get('verified_preflight')
    if binding:
        # A new-tag restart may reuse the already accepted, version-bound
        # receipt. Only verify its bindings; do not repeat collection or audits.
        receipt_path = Path(binding['path'])
        if sha256_file(receipt_path) != binding['sha256']:
            raise RuntimeError('accepted preflight receipt changed')
        raw = receipt_path.read_bytes()
        encoding = 'utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig'
        receipt = json.loads(raw.decode(encoding))
        if receipt.get('status') != 'PASS':
            raise RuntimeError('accepted preflight receipt is not PASS')
        source = Path(binding['source_runtime']).resolve()
        for name, expected in receipt['bc_originals_sha256'].items():
            path = (source / name).resolve()
            path.relative_to(source)
            if sha256_file(path) != expected:
                raise RuntimeError(f'accepted BC evidence changed: {name}')
        for name, expected in receipt['implementation_sha256'].items():
            if sha256_file(ROOT / name) != expected:
                raise RuntimeError(f'accepted implementation changed: {name}')
        for name in ('capture', 'comparison'):
            if sha256_file(receipt[name]) != receipt[f'{name}_sha256']:
                raise RuntimeError(f'accepted {name} evidence changed')
        if sha256_file(EVIDENCE / 'original_mappo_agent.py') != INPUTS['original_agent_sha256']:
            raise RuntimeError('original implementation changed')
        for arm in ('C', 'E'):
            if sha256_file(TRAIN_ROOT / arm / 'bc_warmstart.pt') != BC_SHA256:
                raise RuntimeError('new formal arm differs from the frozen BC')
        write_json(EVIDENCE / 'preflight_reused.json', {
            'status': 'PASS', 'receipt': str(receipt_path),
            'receipt_sha256': binding['sha256'], 'source_runtime': str(source),
            'train_tag': INPUTS['train_tag'], 'collected_again': False,
            'audited_again': False, 'checked_at': time.time(),
        }, exclusive=True)
        return receipt

    from src.trainer.config_schema import parse_experiment_yaml

    cfg = parse_experiment_yaml(CAPTURE_ROOT / 'C/experiment.yaml')
    summaries, originals = [], {}
    first = CAPTURE_ROOT / 'C/eval/bc_replay_1'
    first_intervals = None
    for index in range(1, 4):
        out = CAPTURE_ROOT / 'C/eval' / f'bc_replay_{index}'
        summary = validate_bc(out, cfg)
        intervals = json.loads((out / 'intervals.json').read_text())
        if index == 1:
            first_intervals = intervals
        if (intervals != first_intervals
                or intervals.get('step_count') != summary['steps']
                or intervals.get('decision_interval') != 10
                or intervals.get('decision_count') != (summary['steps'] + 9) // 10
                or intervals.get('last_interval_steps') != (summary['steps'] - 1) % 10 + 1):
            raise RuntimeError('shared BC interval accounting differs')
        summaries.append({key: summary[key] for key in
                          ('steps', 'results', 'completed', 'route_complete')})
        exact_trajectories(first, out)
        for name in ('result.json', 'trajectory.npz', 'intervals.json'):
            originals[str((out / name).relative_to(ROOT))] = sha256_file(out / name)
    if summaries[0]['steps'] > 29925 or any(s != summaries[0] for s in summaries[1:]):
        raise RuntimeError('shared BC original replays do not match or exceed step bound')
    selection = json.loads((EVIDENCE / 'preflight_reuse.json').read_text(encoding='utf-8'))
    capture = EVIDENCE / selection['capture']
    comparison_path = EVIDENCE / selection['comparison']
    capture.resolve().relative_to(CAPTURE_ROOT.resolve())
    comparison_path.resolve().relative_to(EVIDENCE.resolve())
    comparison = json.loads(comparison_path.read_text(encoding='utf-8'))
    if (comparison.get('status') != 'PASS'
            or comparison.get('capture_sha256') != sha256_file(capture)
            or comparison.get('original_sha256') != INPUTS['original_agent_sha256']
            or sha256_file(EVIDENCE / 'original_mappo_agent.py') != INPUTS['original_agent_sha256']
            or comparison.get('old_metrics') != comparison.get('new_metrics')
            or not isinstance(comparison.get('old_metrics'), dict)
            or not comparison['old_metrics']
            or not isinstance(comparison.get('old_state_sha256'), str)
            or len(comparison['old_state_sha256']) != 64
            or comparison.get('old_state_sha256') != comparison.get('new_state_sha256')
            or len(comparison.get('trajectory_lengths', [])) != 4
            or min(comparison['trajectory_lengths']) <= 0):
        raise RuntimeError('real update comparison is not a verified match')
    implementation = comparison.get('implementation_sha256', {})
    required = ('src/algorithms/mappo_agent.py', 'src/algorithms/early_stop_coverage.py',
                'src/trainer/early_stop_observer.py', 'src/trainer/train_runner.py',
                'scripts/local/stage1a_compare_real_update.py')
    if set(implementation) != set(required) or any(
            sha256_file(ROOT / name) != implementation[name] for name in required):
        raise RuntimeError('real update comparison version is not proven')
    for arm in arms():
        if sha256_file(TRAIN_ROOT / arm / 'bc_warmstart.pt') != BC_SHA256:
            raise RuntimeError('formal arm BC differs from shared BC')
    return {'status': 'PASS', 'baseline': summaries[0],
            'bc_originals_sha256': originals, 'capture': str(capture),
            'capture_sha256': sha256_file(capture),
            'comparison': str(comparison_path),
            'comparison_sha256': sha256_file(comparison_path),
            'implementation_sha256': implementation}


def require_fresh_training():
    """An interrupted or already-written formal arm always needs a new ruling."""
    if any((EVIDENCE / n).exists() for n in ('FAILED', 'STOP', 'FINISHED', 'active.json')):
        raise RuntimeError('existing terminal evidence: no automatic retry')
    for arm in arms():
        path = TRAIN_ROOT / arm
        results = ROOT / 'outputs/results/formation_10kt_1plus108' / INPUTS['train_tag'] / arm
        if ((path / 'early_stop_epochs.jsonl').exists()
                or (path / 'allocation_events.jsonl').exists()
                or any(path.glob('mappo_fleet*.pt'))
                or (path / 'ABORTED_BY_INTERRUPTION.txt').exists()
                or (results.exists() and any(results.iterdir()))):
            raise RuntimeError(f'{arm}: formal artifacts exist; continuation requires ruling')


def train_command(root, arm):
    path = root / arm
    return [sys.executable, '-u', 'run_training.py',
            '--experiment', str(path / 'experiment.yaml'),
            '--resume', str(path / 'bc_warmstart.pt'), '--resume-weights-only']


def verify_arm(arm):
    path = TRAIN_ROOT / arm
    results = ROOT / 'outputs/results/formation_10kt_1plus108' / INPUTS['train_tag'] / arm
    histories = list(results.glob('train_history_*.csv'))
    if len(histories) != 1 or not (results / 'metadata.json').is_file():
        raise RuntimeError(f'{arm}: missing or ambiguous training history/metadata')
    if ((results / 'exit_code.txt').read_text().strip() != '0'
            or '训练完成' not in (results / 'run.log').read_text(encoding='utf-8')):
        raise RuntimeError(f'{arm}: child exit/completion log missing')
    with histories[0].open(newline='', encoding='utf-8-sig') as stream:
        if len(list(csv.DictReader(stream))) != 20:
            raise RuntimeError(f'{arm}: training history is not 20 episodes')
    value_window = INPUTS.get('experiment_kind') == 'value_target_denominator_v3_1'
    journal = 'allocation_events.jsonl' if value_window else 'early_stop_epochs.jsonl'
    records = [json.loads(line) for line in
               (path / journal).read_text(encoding='utf-8').splitlines()]
    if value_window:
        summary = json.loads((path / 'allocation_summary.json').read_text())
        checks = [json.loads(line) for line in
                  (path / 'evaluation_state_checks.jsonl').read_text().splitlines()]
        if (summary['updates'] != 20 or len(checks) != 4
                or [r['ep'] for r in checks] != [5, 10, 15, 20]
                or not all(r['unchanged'] for r in checks)):
            raise RuntimeError('allocation update/evaluation accounting incomplete')
        records = [r for r in records if r['event'] == 'epoch']
    groups = {}
    for record in records:
        groups.setdefault(record['update'], []).append(record)
    if set(groups) != set(range(20)):
        raise RuntimeError(f'{arm}: missing slow update records')
    for update, rows in groups.items():
        if [row['epoch'] for row in rows] != list(range(1, len(rows) + 1)):
            raise RuntimeError(f'{arm}: invalid epoch sequence in update {update}')
        if len(rows) > 10 or any(row['stop'] for row in rows[:-1]):
            raise RuntimeError(f'{arm}: invalid early-stop sequence')
    for ep in (5, 10, 15, 20):
        if not (path / 'eval' / f'fixed_ep{ep:02d}.json').is_file():
            raise RuntimeError(f'{arm}: missing fixed evaluation ep{ep}')
    return {'arm': arm, 'episodes': 20, 'epoch_records': len(records)}


def settings_path():
    return EVIDENCE / 'closer_settings.json'


def main():
    require_fresh_training()
    check_closer()
    check_runtime()
    print('preflight-start', flush=True)
    baseline = reuse_preflight()['baseline']
    for arm in arms():
        launch_receipt(TRAIN_ROOT, arm, 'train')
        env = os.environ.copy()
        env.pop('STAGE1A_CAPTURE_ONLY', None)
        env.pop('DUAL_RATE_STAGE', None)
        run_child(f'train_{arm}', train_command(TRAIN_ROOT, arm), env=env)
        result = verify_arm(arm)
        write_json(TRAIN_ROOT / f'{arm}_COMPLETE.json', result, exclusive=True)
    if INPUTS.get('experiment_kind') == 'value_target_denominator_v3_1':
        from src.trainer.stage1a_value_preflight import terminal_report
        write_json(EVIDENCE / 'terminal_report.json',
                   terminal_report(TRAIN_ROOT, baseline), exclusive=True)
    write_json(EVIDENCE / 'FINISHED', {
        'status': 'FINISHED', 'baseline_steps': baseline['steps'],
        'capture_tag': INPUTS['capture_tag'], 'train_tag': INPUTS['train_tag'],
    }, exclusive=True)


def entry(argv=None):
    global EVIDENCE
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--scheduled', action='store_true')
    modes.add_argument('--guard-check', action='store_true')
    modes.add_argument('--verify-preflight', action='store_true')
    parser.add_argument('--evidence', type=Path, default=EVIDENCE)
    args = parser.parse_args(argv)
    EVIDENCE = args.evidence.resolve()
    if args.guard_check:
        initialize()
        receipt = guard_check()
        print(json.dumps(receipt), flush=True)
        return receipt['rc']
    try:
        with single_instance(EVIDENCE / 'coordinator.lock'):
            initialize()
            if args.verify_preflight:
                check_runtime()
                print(json.dumps(reuse_preflight()), flush=True)
                return 0
            try:
                main()
            except BaseException as exc:
                traceback.print_exc()
                failure = {'type': type(exc).__name__, 'error': str(exc),
                           'checked_at': time.time(), 'pid': os.getpid()}
                append_event('coordinator_failures.jsonl', failure)
                if not (EVIDENCE / 'FAILED').exists():
                    write_json(EVIDENCE / 'FAILED', failure, exclusive=True)
                return 1
    except DuplicateCoordinator:
        print('Duplicate coordinator rejected before runtime records', file=sys.stderr)
        return 73


if __name__ == '__main__':
    sys.exit(entry())







