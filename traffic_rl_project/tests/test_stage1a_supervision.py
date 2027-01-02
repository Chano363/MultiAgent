"""Isolated scheduling tests: no rollout, optimizer update or formal launch."""
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/local/stage1a_run.py'


@pytest.fixture
def coordinator(tmp_path):
    spec = importlib.util.spec_from_file_location('stage1a_coordinator_test', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.EVIDENCE = tmp_path / 'evidence'
    module.EVIDENCE.mkdir()
    module.ROOT = tmp_path / 'runtime'
    module.ROOT.mkdir()
    module.INPUTS = {'train_tag': 'formal', 'capture_tag': 'capture',
                     'runtime': str(module.ROOT)}
    module.TRAIN_ROOT = module.ROOT / 'outputs/checkpoints/formation_10kt_1plus108/formal'
    module.CAPTURE_ROOT = module.ROOT / 'outputs/checkpoints/formation_10kt_1plus108/capture'
    (module.EVIDENCE / 'inputs.json').write_text(json.dumps(module.INPUTS))
    return module


@pytest.mark.skipif(sys.platform != 'linux', reason='production lock is a WSL flock')
def test_duplicate_entry_exits_before_any_runtime_record(coordinator):
    m = coordinator
    with m.single_instance(m.EVIDENCE / 'coordinator.lock'):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), '--scheduled', '--evidence', str(m.EVIDENCE)],
            capture_output=True, text=True, timeout=15)
    assert result.returncode == 73
    assert sorted(p.name for p in m.EVIDENCE.iterdir()) == ['coordinator.lock', 'inputs.json']
    assert 'Duplicate coordinator rejected' in result.stderr
    with m.single_instance(m.EVIDENCE / 'coordinator.lock'):
        pass


@pytest.mark.skipif(sys.platform != 'linux', reason='production lock is a WSL flock')
def test_lock_covers_child_lifecycle_and_final_closeout(coordinator, monkeypatch):
    m = coordinator
    monkeypatch.setattr(m, 'initialize', lambda: None)
    rejected = []

    def duplicate():
        result = subprocess.run(
            [sys.executable, str(SCRIPT), '--scheduled', '--evidence', str(m.EVIDENCE)],
            capture_output=True, timeout=10)
        rejected.append(result.returncode)

    def fake_main():
        duplicate()
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(0.5)'])
        try:
            duplicate()
        finally:
            child.wait(timeout=5)
        duplicate()  # Still locked while final verification/closeout runs.

    monkeypatch.setattr(m, 'main', fake_main)
    assert m.entry(['--scheduled', '--evidence', str(m.EVIDENCE)]) is None
    assert rejected == [73, 73, 73]
    assert not (m.EVIDENCE / 'FAILED').exists()


def heartbeat(m, timestamp=None, *, boottime=None):
    payload = {'writer': 'stage1a_guard', 'rc': 0,
               'checked_at': time.time() if timestamp is None else timestamp,
               'clock_source': m.HEARTBEAT_CLOCK, 'boot_id': m.boot_id(),
               'boottime_s': m.heartbeat_clock() if boottime is None else boottime,
               'runtime': str(m.ROOT.resolve()), 'script_sha256': m.sha256_file(SCRIPT)}
    m.write_json(m.EVIDENCE / 'closer.ok', payload)
    return payload


@pytest.mark.parametrize('state', ['missing', 'stale', 'negative_age', 'invalid_payload',
                                  'invalid_writer_or_result', 'ok'])
def test_heartbeat_failure_categories_are_distinct(coordinator, state):
    m = coordinator
    now = time.time() + 1
    clock_now = 2000.0
    if state != 'missing':
        age = 901 if state == 'stale' else -1 if state == 'negative_age' else 1
        payload = heartbeat(m, now - 1, boottime=clock_now - age)
        if state == 'invalid_writer_or_result':
            payload['writer'] = 'launcher'
            m.write_json(m.EVIDENCE / 'closer.ok', payload)
        elif state == 'invalid_payload':
            (m.EVIDENCE / 'closer.ok').write_text('old timestamp only')
    status = m.heartbeat_status(now, clock_now=clock_now)
    assert status['status'] == state
    if state in ('stale', 'negative_age', 'ok'):
        assert 'mtime_age_s' in status and 'age_s' in status


def test_clock_sample_is_after_heartbeat_read(coordinator, monkeypatch):
    m = coordinator
    heartbeat(m, 101, boottime=101)
    os.utime(m.EVIDENCE / 'closer.ok', (101, 101))
    clock = [100]
    load = m.json.load

    def concurrent_read(stream, **kwargs):
        result = load(stream, **kwargs)
        clock[0] = 102
        return result

    monkeypatch.setattr(m.json, 'load', concurrent_read)
    monkeypatch.setattr(m.time, 'time', lambda: clock[0])
    monkeypatch.setattr(m, 'heartbeat_clock', lambda: clock[0])
    assert m.heartbeat_status()['status'] == 'ok'


def test_heartbeat_failure_retains_times_and_settings(coordinator):
    m = coordinator
    settings = {'verified': True, 'guard_result': 0, 'last_guard_run': 'original'}
    m.write_json(m.EVIDENCE / 'closer_settings.json', settings)
    heartbeat(m, boottime=m.heartbeat_clock() - 901)
    with pytest.raises(RuntimeError, match='stale'):
        m.check_closer()
    report = json.loads((m.EVIDENCE / 'heartbeat_failures.jsonl').read_text())
    assert report['settings'] == settings
    assert report['age_s'] > 900
    assert report['mtime'] > 0
    assert report['clock_source'] == 'CLOCK_BOOTTIME'
    assert report['reader_boot_id'] == report['heartbeat']['boot_id']
    assert report['reader_boottime_s'] > report['heartbeat']['boottime_s']
    assert 'wall_age_s' in report and 'mtime_age_s' in report


def forbid_launch(*args, **kwargs):
    raise AssertionError('guard must not start any process')


def test_guard_is_check_only_and_writes_real_heartbeat(coordinator, monkeypatch):
    m = coordinator
    monkeypatch.setattr(m.subprocess, 'Popen', forbid_launch)
    receipt = m.guard_check()
    assert receipt['rc'] == 0
    assert receipt['status'] == 'formal_training_not_running'
    assert receipt['boot_id'] == m.boot_id()
    assert receipt['clock_source'] == 'CLOCK_BOOTTIME'
    assert receipt['boottime_s'] > 0
    assert 'monotonic_s' not in receipt
    assert m.heartbeat_status()['status'] == 'ok'
    assert not (m.EVIDENCE / 'FAILED').exists()
    assert not (m.EVIDENCE / 'capture.log').exists()


@pytest.mark.parametrize('tag', ['stage1a_earlystop_s2_20261227_162720',
                                'stage1a_earlystop_s2_20261227_225555'])
def test_archived_false_alarm_replays_with_explicit_synthetic_boot_clock(
        coordinator, monkeypatch, tag):
    """Wall times are original; boot IDs/boottimes are synthetic, not recovered."""
    m = coordinator
    archive = SCRIPT.parents[2] / 'outputs/logs/review' / tag
    if not archive.is_dir():
        pytest.skip('local failure originals are not distributed with the repository')
    failure = json.loads((archive / 'heartbeat_failures.jsonl').read_text().splitlines()[-1])
    assert failure['age_s'] > 0 and failure['mtime_age_s'] < 0
    assert failure['status'] == 'negative_age'  # Old decision on original values.
    actual = [json.loads(line) for line in
              (archive / 'guard_task_runs.jsonl').read_text(encoding='utf-8-sig').splitlines()]
    matching = next(run for run in actual if
                    run.get('receipt', {}).get('checked_at')
                    == failure['heartbeat']['checked_at'])
    assert matching['rc'] == 0
    assert matching['receipt']['status'] == 'formal_training_running'
    assert json.loads((archive / 'last_child.json').read_text())['rc'] == -15
    assert json.loads((archive / 'FAILED').read_text())['error'].endswith('negative_age')
    payload = heartbeat(m, failure['heartbeat']['checked_at'], boottime=1000.0)
    payload['boot_id'] = 'synthetic-same-boot'
    m.write_json(m.EVIDENCE / 'closer.ok', payload)
    # DrvFS may round os.utime to whole seconds. Replay the original fstat
    # observation explicitly; actual file read/write is still on the mounted disk.
    monkeypatch.setattr(m.os, 'fstat', lambda fd: SimpleNamespace(st_mtime=failure['mtime']))
    result = m.heartbeat_status(failure['checked_at'], clock_now=1000.25,
                                current_boot_id='synthetic-same-boot')
    assert result['status'] == 'ok'
    assert result['age_s'] == 0.25
    assert result['wall_age_s'] == pytest.approx(failure['age_s'], abs=1e-6)
    assert result['mtime_age_s'] == pytest.approx(failure['mtime_age_s'], abs=1e-6)


@pytest.mark.parametrize('age,expected', [(0, 'ok'), (900, 'ok'),
                                         (900.001, 'stale'), (-0.001, 'negative_age')])
def test_boot_clock_boundaries_even_with_just_rewritten_file(coordinator, age, expected):
    m = coordinator
    heartbeat(m, boottime=2000 - age)
    assert m.heartbeat_status(clock_now=2000)['status'] == expected


@pytest.mark.parametrize('wall_age,mtime_age', [(-3600, -3600), (3600, 3600),
                                              (0.145, -0.513), (0.163, -0.053)])
def test_wall_and_file_time_offsets_are_diagnostics_only(
        coordinator, monkeypatch, wall_age, mtime_age):
    m = coordinator
    heartbeat(m, 10000 - wall_age, boottime=2000)
    monkeypatch.setattr(m.os, 'fstat', lambda fd: SimpleNamespace(st_mtime=10000 - mtime_age))
    result = m.heartbeat_status(10000, clock_now=2001)
    assert result['status'] == 'ok' and result['age_s'] == 1
    assert result['wall_age_s'] == pytest.approx(wall_age)
    assert result['mtime_age_s'] == pytest.approx(mtime_age)


@pytest.mark.parametrize('key,value,expected', [
    ('boot_id', None, 'missing_boot_id'), ('boot_id', '', 'missing_boot_id'),
    ('boot_id', 'previous-boot', 'boot_mismatch'),
    ('clock_source', None, 'invalid_clock_source'),
    ('clock_source', 'CLOCK_MONOTONIC', 'invalid_clock_source'),
    ('boottime_s', None, 'invalid_payload'), ('boottime_s', '100', 'invalid_payload'),
    ('boottime_s', True, 'invalid_payload'), ('boottime_s', -1, 'invalid_payload'),
    ('boottime_s', float('nan'), 'invalid_payload'),
    ('boottime_s', float('inf'), 'invalid_payload'),
    ('boottime_s', float('-inf'), 'invalid_payload'),
    ('writer', 'launcher', 'invalid_writer_or_result'),
    ('rc', 1, 'invalid_writer_or_result'), ('rc', False, 'invalid_writer_or_result'),
    ('runtime', '/other/runtime', 'invalid_writer_or_result'),
    ('script_sha256', 'old-source', 'invalid_writer_or_result'),
])
def test_bad_clock_and_source_are_rejected(coordinator, key, value, expected):
    m = coordinator
    payload = heartbeat(m, boottime=100)
    if value is None:
        payload.pop(key)
    else:
        payload[key] = value
    # Intentionally write invalid JSON numeric constants, only in a test directory.
    (m.EVIDENCE / 'closer.ok').write_text(json.dumps(payload))
    result = m.heartbeat_status(clock_now=101)
    assert result['status'] == expected
    json.dumps(result, allow_nan=False)  # Failure receipt must remain writable.


@pytest.mark.parametrize('raw', ['[]', 'null', '1', '{}', '{"boottime_s": 1e999}'])
def test_bad_payloads_remain_fail_closed_and_loggable(coordinator, raw):
    m = coordinator
    (m.EVIDENCE / 'closer.ok').write_text(raw)
    result = m.heartbeat_status()
    assert result['status'] != 'ok'
    json.dumps(result, allow_nan=False)


def test_legacy_monotonic_field_cannot_replace_new_clock(coordinator):
    m = coordinator
    payload = heartbeat(m)
    payload['monotonic_s'] = payload.pop('boottime_s')
    m.write_json(m.EVIDENCE / 'closer.ok', payload)
    assert m.heartbeat_status()['status'] == 'invalid_payload'


def test_explicit_stop_still_rejects_valid_heartbeat(coordinator):
    m = coordinator
    heartbeat(m)
    m.write_json(m.EVIDENCE / 'closer_settings.json', {'verified': True, 'guard_result': 0})
    (m.EVIDENCE / 'STOP').write_text('stop')
    with pytest.raises(RuntimeError, match='external stop'):
        m.check_closer()


def test_separate_guard_process_writes_readable_same_boot_clock(coordinator):
    m = coordinator
    code = (
        'import importlib.util,sys; from pathlib import Path; '
        's=importlib.util.spec_from_file_location("guard",sys.argv[1]); '
        'm=importlib.util.module_from_spec(s); s.loader.exec_module(m); '
        'm.EVIDENCE=Path(sys.argv[2]); m.ROOT=Path(sys.argv[3]); '
        'm.guard_check()'
    )
    result = subprocess.run([sys.executable, '-B', '-c', code, str(SCRIPT),
                             str(m.EVIDENCE), str(m.ROOT)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert m.heartbeat_status()['status'] == 'ok'


def test_copy_only_preparation_overlays_stale_supervision_without_start(coordinator, monkeypatch):
    prepare_script = SCRIPT.with_name('stage1a_prepare.py')
    spec = importlib.util.spec_from_file_location('stage1a_prepare_test', prepare_script)
    prep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prep)
    m = coordinator
    target = m.EVIDENCE / 'deployment/runtime'
    stale = target / 'scripts/local/stage1a_run.py'
    stale.parent.mkdir(parents=True)
    stale.write_text('raise RuntimeError("old archived supervision must not execute")')
    for legacy in prep.LEGACY_ENTRY_FILES:
        (stale.parent / legacy).write_text('old hardcoded entry')
    monkeypatch.setattr(prep.subprocess, 'Popen', forbid_launch)
    hashes = prep.copy_supervision(target)
    assert len(hashes) == len(prep.SUPERVISION_FILES)
    assert not set(prep.LEGACY_ENTRY_FILES) & set(prep.SUPERVISION_FILES)
    for name, expected in hashes.items():
        assert m.sha256_file(target / name) == expected == m.sha256_file(prep.PROJECT / name)
    for legacy in prep.LEGACY_ENTRY_FILES:
        assert not (stale.parent / legacy).exists()
    source = (target / 'scripts/local/stage1a_guard.ps1').read_text()
    assert '-u scripts/local/stage1a_run.py --guard-check' in source
    assert 'CLOCK_BOOTTIME' in stale.read_text()
    assert not (target / 'outputs').exists()
    assert not (target.parent / 'inputs.json').exists()
    # Existing registered deployments may never be modified by this helper.
    (target.parent / 'inputs.json').write_text('{}')
    before = stale.read_bytes()
    with pytest.raises(RuntimeError, match='existing deployment'):
        prep.copy_supervision(target)
    assert stale.read_bytes() == before


def test_dead_child_first_pass_allows_normal_exit_receipt(coordinator, monkeypatch):
    m = coordinator
    active = {'pid': 1234567, 'start_ticks': 1, 'started': 1, 'label': 'train_C'}
    m.write_json(m.EVIDENCE / 'active.json', active)
    monkeypatch.setattr(m, 'process_identity', lambda pid: (_ for _ in ()).throw(
        FileNotFoundError()))
    assert m.guard_check()['rc'] == 0
    assert not (m.EVIDENCE / 'STOP').exists()
    (m.EVIDENCE / 'active.json').unlink()
    assert m.guard_check()['status'] == 'formal_training_not_running'


def test_unreaped_dead_child_is_closed_out_without_signalling_reused_pid(
        coordinator, monkeypatch):
    m = coordinator
    arm = m.TRAIN_ROOT / 'C'
    arm.mkdir(parents=True)
    active = {'pid': 1234567, 'start_ticks': 1, 'started': 1, 'label': 'train_C'}
    m.write_json(m.EVIDENCE / 'active.json', active)
    monkeypatch.setattr(m.subprocess, 'Popen', forbid_launch)
    monkeypatch.setattr(m.os, 'killpg', forbid_launch)
    monkeypatch.setattr(m, 'process_identity', lambda pid: (_ for _ in ()).throw(
        FileNotFoundError()))
    assert m.guard_check()['rc'] == 0
    assert m.guard_check()['rc'] == 1
    assert (arm / 'ABORTED_BY_INTERRUPTION.txt').is_file()
    assert json.loads((m.EVIDENCE / 'STOP').read_text())['active'] == active
    assert json.loads((m.EVIDENCE / 'active.json').read_text()) == active


def test_identity_mismatch_never_kills_uncertain_process(coordinator, monkeypatch):
    m = coordinator
    active = {'pid': 999, 'start_ticks': 1, 'label': 'train_C', 'argv': ['expected']}
    m.write_json(m.EVIDENCE / 'active.json', active)
    monkeypatch.setattr(m.os, 'killpg', forbid_launch)
    monkeypatch.setattr(m, 'process_identity', lambda pid: {
        'pid': pid, 'start_ticks': 2, 'state': 'S',
        'boot_id': 'new',
        'argv': ['unrelated'], 'cwd': str(m.ROOT)})
    assert m.guard_check()['rc'] == 1
    assert (m.EVIDENCE / 'STOP').exists()


@pytest.mark.skipif(sys.platform != 'linux', reason='WSL process-group semantics')
def test_orphaned_verified_child_group_is_stopped(coordinator):
    m = coordinator
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'],
                             cwd=m.ROOT, start_new_session=True)
    try:
        identity = m.process_identity(child.pid)
        m.write_json(m.EVIDENCE / 'active.json', {
            **identity, 'label': 'train_C', 'started': time.time(),
            'coordinator': {'pid': 1234567, 'start_ticks': 1}})
        receipt = m.guard_check()
        assert receipt['rc'] == 1
        assert receipt['anomaly']['reason'] == 'coordinator_dead'
        assert child.wait(timeout=5) == -15
    finally:
        if child.poll() is None:
            os.killpg(child.pid, 15)
            child.wait()


@pytest.mark.parametrize('artifact', ['FAILED', 'STOP', 'FINISHED', 'checkpoint',
                                    'journal', 'history', 'aborted'])
def test_formal_artifacts_prevent_automatic_restart(coordinator, artifact):
    m = coordinator
    if artifact in ('FAILED', 'STOP', 'FINISHED'):
        (m.EVIDENCE / artifact).write_text('original')
    else:
        arm = m.TRAIN_ROOT / 'C'
        arm.mkdir(parents=True)
        if artifact == 'checkpoint':
            (arm / 'mappo_fleet_ep2.pt').write_text('saved')
        elif artifact == 'journal':
            (arm / 'early_stop_epochs.jsonl').write_text('')
        elif artifact == 'aborted':
            (arm / 'ABORTED_BY_INTERRUPTION.txt').write_text('original')
        else:
            res = m.ROOT / 'outputs/results/formation_10kt_1plus108/formal/C'
            res.mkdir(parents=True)
            (res / 'train_history.csv').write_text('original')
    with pytest.raises(RuntimeError):
        m.require_fresh_training()


def test_wrong_working_copy_is_rejected_without_failure_write(coordinator):
    m = coordinator
    m.INPUTS['runtime'] = str(m.ROOT / 'other')
    m.write_json(m.EVIDENCE / 'inputs.json', m.INPUTS)
    with pytest.raises(RuntimeError, match='registered isolated runtime'):
        m.initialize()
    assert not (m.EVIDENCE / 'FAILED').exists()


def test_launchers_cannot_write_heartbeat_and_guard_waits_for_result():
    root = SCRIPT.parent
    hidden = (root / 'stage1a_hidden.vbs').read_text()
    closer = (root / 'stage1a_closer.ps1').read_text()
    guard = (root / 'stage1a_guard.ps1').read_text()
    assert 'touch' not in hidden and 'closer.ok' not in hidden
    assert "'powershell.exe' -Argument $arg" in closer
    assert '--guard-check' in guard
    assert 'Set-Content' not in guard
    assert '$rc = $LASTEXITCODE' in guard and 'exit $rc' in guard


def test_completed_training_is_not_mislabelled_as_interrupted(coordinator):
    m = coordinator
    cp = m.TRAIN_ROOT / 'C'
    cp.mkdir(parents=True)
    res = m.ROOT / 'outputs/results/formation_10kt_1plus108/formal/C'
    res.mkdir(parents=True)
    (res / 'train_history_test.csv').write_text('episode\n' + '\n'.join(map(str, range(20))))
    (res / 'run.log').write_text('训练完成', encoding='utf-8')
    (res / 'exit_code.txt').write_text('0')
    m.mark_interrupted('train_C')
    assert not (cp / 'ABORTED_BY_INTERRUPTION.txt').exists()
    assert not (res / 'ABORTED_BY_INTERRUPTION.txt').exists()


@pytest.fixture
def reusable_evidence(coordinator, monkeypatch):
    m = coordinator
    from src.trainer import config_schema

    monkeypatch.setattr(config_schema, 'parse_experiment_yaml', lambda p: object())
    monkeypatch.setattr(m, 'validate_bc', lambda out, cfg: {
        'steps': 27406, 'results': {'metric': 1}, 'completed': True, 'route_complete': True})
    monkeypatch.setattr(m, 'exact_trajectories', lambda a, b: None)
    for i in range(1, 4):
        out = m.CAPTURE_ROOT / 'C/eval' / f'bc_replay_{i}'
        out.mkdir(parents=True)
        for name in ('result.json', 'trajectory.npz'):
            (out / name).write_bytes(b'original')
        (out / 'intervals.json').write_text(json.dumps({
            'step_count': 27406, 'decision_interval': 10,
            'decision_count': 2741, 'last_interval_steps': 6}))
    capture = m.CAPTURE_ROOT / 'C/real_update_capture.pt.first'
    capture.write_bytes(b'real archived sample')
    original = m.EVIDENCE / 'original_mappo_agent.py'
    original.write_bytes(b'original source')
    m.INPUTS['original_agent_sha256'] = m.sha256_file(original)
    required = ('src/algorithms/mappo_agent.py', 'src/algorithms/early_stop_coverage.py',
                'src/trainer/early_stop_observer.py', 'src/trainer/train_runner.py',
                'scripts/local/stage1a_compare_real_update.py')
    implementation = {}
    for name in required:
        p = m.ROOT / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'frozen source')
        implementation[name] = m.sha256_file(p)
    comparison = {'status': 'PASS', 'capture_sha256': m.sha256_file(capture),
                  'original_sha256': m.sha256_file(original),
                  'trajectory_lengths': [2745, 2735, 2740, 2765],
                  'old_metrics': {'loss': 1}, 'new_metrics': {'loss': 1},
                  'old_state_sha256': 'a' * 64, 'new_state_sha256': 'a' * 64,
                  'implementation_sha256': implementation}
    m.write_json(m.EVIDENCE / 'comparison.json', comparison)
    m.write_json(m.EVIDENCE / 'preflight_reuse.json', {
        'capture': str(capture), 'comparison': 'comparison.json'})
    for arm in ('C', 'E'):
        path = m.TRAIN_ROOT / arm
        path.mkdir(parents=True)
        (path / 'bc_warmstart.pt').write_bytes(b'bc')
    m.BC_SHA256 = m.sha256_file(m.TRAIN_ROOT / 'C/bc_warmstart.pt')
    return m


def test_verified_preflight_reuses_without_launching_any_child(reusable_evidence, monkeypatch):
    m = reusable_evidence
    monkeypatch.setattr(m.subprocess, 'Popen', forbid_launch)
    monkeypatch.setattr(m, 'run_child', forbid_launch)
    receipt = m.reuse_preflight()
    assert receipt['status'] == 'PASS'
    assert len(receipt['bc_originals_sha256']) == 9
    assert not (m.EVIDENCE / 'capture.log').exists()


@pytest.mark.parametrize('bad', ['version_missing', 'version_changed', 'state_mismatch',
                                'metrics_missing', 'capture_changed', 'intervals_changed',
                                'receipt_missing'])
def test_existing_files_are_not_sufficient_to_pass_preflight(reusable_evidence, bad):
    m = reusable_evidence
    p = m.EVIDENCE / 'comparison.json'
    comparison = json.loads(p.read_text())
    if bad == 'version_missing':
        comparison.pop('implementation_sha256')
    elif bad == 'version_changed':
        (m.ROOT / 'src/algorithms/mappo_agent.py').write_text('changed')
    elif bad == 'state_mismatch':
        comparison['new_state_sha256'] = 'b' * 64
    elif bad == 'metrics_missing':
        comparison.pop('old_metrics')
        comparison.pop('new_metrics')
    elif bad == 'capture_changed':
        (m.CAPTURE_ROOT / 'C/real_update_capture.pt.first').write_bytes(b'changed')
    elif bad == 'intervals_changed':
        (m.CAPTURE_ROOT / 'C/eval/bc_replay_2/intervals.json').write_text('{}')
    m.write_json(p, comparison)
    if bad == 'receipt_missing':
        p.unlink()
    with pytest.raises((RuntimeError, FileNotFoundError)):
        m.reuse_preflight()


def test_manifest_rejects_unlisted_python_without_rewriting_old_manifest(coordinator):
    m = coordinator
    m.write_json(m.EVIDENCE / 'runtime_manifest.json', {})
    old_hash = m.sha256_file(m.EVIDENCE / 'runtime_manifest.json')
    m.INPUTS['runtime_manifest_sha256'] = old_hash
    extra = m.ROOT / 'scripts/local/stage1a_selfheal.py'
    extra.parent.mkdir(parents=True)
    extra.write_text('raise RuntimeError("must not execute")')
    with pytest.raises(RuntimeError, match='file set changed'):
        m.check_runtime()
    assert m.sha256_file(m.EVIDENCE / 'runtime_manifest.json') == old_hash


def test_prepare_main_copies_supervision_before_speed_table_creates_outputs(
        tmp_path, monkeypatch):
    prepare_script = SCRIPT.with_name('stage1a_prepare.py')
    spec = importlib.util.spec_from_file_location('stage1a_prepare_order_test', prepare_script)
    prep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prep)
    project = tmp_path / 'project'
    local = project / 'scripts/local'
    local.mkdir(parents=True)
    for name in prep.SUPERVISION_FILES:
        (local / name).write_text(f'current supervision {name}')
    for name in prep.LEGACY_ENTRY_FILES:
        (local / name).write_text('old hard-coded launcher')
    (project / 'src/algorithms').mkdir(parents=True)
    (project / 'src/algorithms/mappo_agent.py').write_text('source')
    (project / 'configs').mkdir()
    (project / 'configs/base.yaml').write_text('base')
    (project / 'scripts/probes').mkdir(parents=True)
    (project / 'scripts/probes/paired_reward_collector.py').write_text('collector')
    (project / 'scripts/local/stage1a_compare_real_update.py').write_text('compare')
    (project / 'run_training.py').write_text('runner')
    speed = Path('outputs/sim_validation/speed/ref_speed_table.npz')
    (project / speed).parent.mkdir(parents=True)
    (project / speed).write_bytes(b'speed-table')
    source_root = project / 'source/R'
    source_root.mkdir(parents=True)
    (source_root / 'experiment.yaml').write_text('name: base\n')
    (source_root / 'bc_warmstart.pt').write_bytes(b'bc')
    (project / 'docs/logs').mkdir(parents=True)
    (project / 'docs/logs/RESULT.md').write_text('authorized task')

    monkeypatch.setattr(prep, 'PROJECT', project)
    monkeypatch.setattr(prep, 'SOURCE_ROOT', source_root)
    monkeypatch.setattr(prep, 'SPEED_TABLE', speed)
    monkeypatch.setattr(prep, 'BASE_SHA256', prep.sha256_file(source_root / 'experiment.yaml'))
    monkeypatch.setattr(prep, 'BC_SHA256', prep.sha256_file(source_root / 'bc_warmstart.pt'))
    monkeypatch.setattr(prep, 'derive_config', lambda base, tag, arm: {
        'name': f'{tag}_{arm}',
        'dirs': {
            'checkpoint_dir': f'outputs/checkpoints/formation_10kt_1plus108/{tag}/{arm}',
            'results_dir': f'outputs/results/formation_10kt_1plus108/{tag}/{arm}',
            'figures_dir': f'outputs/figures/formation_10kt_1plus108/{tag}/{arm}',
        },
    })

    def fake_check_output(command, cwd=None, text=False):
        if 'show' in command:
            return b'original-agent'
        return 'head123' if text else b'head123'

    monkeypatch.setattr(prep.subprocess, 'check_output', fake_check_output)
    monkeypatch.setattr(prep.subprocess, 'Popen', forbid_launch)
    prep.main()
    evidence_dirs = list((project / 'outputs/logs/review').iterdir())
    assert len(evidence_dirs) == 1
    runtime = evidence_dirs[0] / 'runtime'
    assert (runtime / speed).read_bytes() == b'speed-table'
    assert (runtime / 'outputs/checkpoints').is_dir()
    for name in prep.SUPERVISION_FILES:
        assert (runtime / 'scripts/local' / name).read_text() == f'current supervision {name}'
    for name in prep.LEGACY_ENTRY_FILES:
        assert not (runtime / 'scripts/local' / name).exists()


def test_fresh_prepare_overlays_repaired_supervision_and_explicit_paths(tmp_path, monkeypatch):
    repo = SCRIPT.parents[2]
    fresh_script = SCRIPT.with_name('stage1a_prepare_fresh.py')
    spec = importlib.util.spec_from_file_location('stage1a_prepare_fresh_test', fresh_script)
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    import yaml

    previous = tmp_path / 'previous_evidence'
    previous_runtime = previous / 'runtime'
    prev_tag = 'stage1a_earlystop_s2_20991231_235958'
    new_tag = 'stage1a_earlystop_s2_20991231_235959'
    new_evidence = tmp_path / 'new_deployment' / new_tag
    bc = b'frozen-bc'
    old_files = {
        'src/model.py': b'model',
        'configs/env.yaml': b'env',
        'scripts/helper.py': b'helper',
        'scripts/local/stage1a_run.py': b'old run',
        'scripts/local/stage1a_prepare.py': b'old prepare',
        'scripts/local/stage1a_guard.ps1': b'old guard',
        'scripts/local/stage1a_closer.ps1': b'old closer',
        'scripts/local/stage1a_hidden.vbs': b'old hardcoded hidden',
        'scripts/local/stage1a_launch.vbs': b'old hardcoded launch',
        'scripts/local/stage1a_compare_real_update.py': b'compare',
        'run_training.py': b'training runner',
        'outputs/sim_validation/speed/ref_speed_table.npz': b'speed-table',
    }
    for relative, content in old_files.items():
        path = previous_runtime / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    manifest = {
        relative: fresh.sha(previous_runtime / relative) for relative in old_files
    }
    manifest_path = previous / 'runtime_manifest.json'
    previous.mkdir(exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2), encoding='utf-8')
    (previous / 'FAILED').write_text('original failed record')
    (previous / 'closer_settings.json').write_text('{"verified": true}')
    (previous / 'original_mappo_agent.py').write_bytes(b'original-agent')
    (previous / 'original_authorized_task.md').write_text('original task')
    base = {'name': 'base', 'episodes': 20, 'seed': 2,
            'algo_params': {'early_stop_coverage': 'last', 'foo': 1},
            'dirs': {'checkpoint_dir': 'old'}}
    old_train = previous_runtime / 'outputs/checkpoints/formation_10kt_1plus108' / prev_tag
    old_train.mkdir(parents=True)
    (old_train / 'base_experiment.yaml').write_text(
        yaml.safe_dump(base, sort_keys=False), encoding='utf-8')
    for arm in ('C', 'E'):
        cfg = dict(base)
        cfg['name'] = f'{prev_tag}_{arm}'
        cfg['algo_params'] = dict(base['algo_params'])
        cfg['algo_params']['early_stop_coverage'] = 'last' if arm == 'C' else 'full'
        cfg['dirs'] = {
            key: f'outputs/{kind}/formation_10kt_1plus108/{prev_tag}/{arm}'
            for key, kind in (('checkpoint_dir', 'checkpoints'),
                              ('results_dir', 'results'),
                              ('figures_dir', 'figures'))
        }
        arm_dir = old_train / arm
        arm_dir.mkdir()
        (arm_dir / 'experiment.yaml').write_text(
            yaml.safe_dump(cfg, sort_keys=False), encoding='utf-8')
        (arm_dir / 'bc_warmstart.pt').write_bytes(bc)
    import hashlib
    preflight = {'path': '/tmp/preflight.json', 'sha256': 'abc',
                 'source_runtime': '/tmp/source'}
    previous_inputs = {
        'capture_tag': 'original_capture', 'train_tag': prev_tag,
        'runtime': fresh.wsl_path(previous_runtime),
        'source_bc_sha256': hashlib.sha256(bc).hexdigest(),
        'original_agent_sha256': fresh.sha(previous / 'original_mappo_agent.py'),
        'runtime_manifest_sha256': fresh.sha(manifest_path),
        'verified_preflight': preflight,
    }
    (previous / 'inputs.json').write_text(json.dumps(previous_inputs), encoding='utf-8')
    before = {str(path.relative_to(previous)): fresh.sha(path)
              for path in previous.rglob('*') if path.is_file()}

    result = fresh.prepare(previous, new_evidence, new_tag, project=repo)
    runtime = new_evidence / 'runtime'
    assert result['runtime'] == fresh.wsl_path(runtime)
    for relative in ('src/model.py', 'configs/env.yaml', 'scripts/helper.py',
                     'run_training.py', 'outputs/sim_validation/speed/ref_speed_table.npz'):
        assert (runtime / relative).read_bytes() == old_files[relative]
    for name in ('stage1a_run.py', 'stage1a_prepare.py', 'stage1a_guard.ps1'):
        assert fresh.sha(runtime / 'scripts/local' / name) == fresh.sha(
            repo / 'scripts/local' / name)
    for legacy in ('stage1a_hidden.vbs', 'stage1a_launch.vbs', 'stage1a_closer.ps1'):
        assert not (runtime / 'scripts/local' / legacy).exists()
    assert (runtime / 'outputs/checkpoints/formation_10kt_1plus108' / new_tag / 'C').is_dir()
    new_inputs = json.loads((new_evidence / 'inputs.json').read_text())
    assert new_inputs['train_tag'] == new_tag
    assert new_inputs['capture_tag'] == 'original_capture'
    assert new_inputs['verified_preflight'] == preflight
    launch = (new_evidence / 'launch.vbs').read_text()
    assert fresh.wsl_path(runtime) in launch
    assert fresh.wsl_path(new_evidence) in launch
    assert '--scheduled --evidence' in launch
    assert '161840' not in launch and 'stage1a_hidden' not in launch
    schedule = (new_evidence / 'schedule.ps1').read_text()
    assert 'stage1a_guard.ps1' in schedule
    assert '-Evidence "' in schedule and 'launch.vbs' in schedule
    assert '161840' not in schedule and 'stage1a_hidden' not in schedule
    after = {str(path.relative_to(previous)): fresh.sha(path)
             for path in previous.rglob('*') if path.is_file()}
    assert after == before
    with pytest.raises(RuntimeError, match='already exists'):
        fresh.prepare(previous, new_evidence, new_tag, project=repo)
    with pytest.raises(RuntimeError, match='existing deployment'):
        fresh.load_worktree_prepare(repo).copy_supervision(runtime)
