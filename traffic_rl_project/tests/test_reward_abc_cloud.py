import hashlib
import importlib.util
import json
import threading
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
import yaml

from src.trainer.config_schema import parse_experiment_yaml
from src.trainer.reward_pilot import design, synchronize_bc, validate_config, verify_bc_group


def _fake_bc(arm_dir, value):
    arm_dir.mkdir(parents=True, exist_ok=True)
    torch.save({
        'policy_state_dict': {'w': torch.tensor([float(value)])},
        'value_state_dict': {'v': torch.tensor([1.0])},
    }, arm_dir / 'bc_warmstart.pt')


def test_parallel_design_and_validation(tmp_path):
    for arm in 'ABC':
        p = tmp_path / arm / 'experiment.yaml'
        p.parent.mkdir()
        p.write_text(yaml.safe_dump(design(tmp_path, arm, parallel=True)))
        cfg = parse_experiment_yaml(p)
        validate_config(cfg)
        assert cfg.reward_pilot_parallel is True
    mismatch = yaml.safe_load((tmp_path / 'A' / 'experiment.yaml').read_text())
    mismatch['episodes'] = 19
    (tmp_path / 'A' / 'experiment.yaml').write_text(yaml.safe_dump(mismatch))
    with pytest.raises(ValueError, match='frozen'):
        validate_config(parse_experiment_yaml(tmp_path / 'A' / 'experiment.yaml'))


def test_bc_group_requires_bitwise_equal(tmp_path):
    for arm in 'ABC':
        _fake_bc(tmp_path / arm, 1.0)
    assert set(verify_bc_group(tmp_path)) == {'A', 'B', 'C'}
    _fake_bc(tmp_path / 'C', 2.0)
    with pytest.raises(RuntimeError, match='BC initialization mismatch'):
        verify_bc_group(tmp_path)


def test_parallel_bc_barrier_three_threads(tmp_path):
    for arm in 'ABC':
        _fake_bc(tmp_path / arm, 1.0)
    errors = []
    results = {}

    class Cfg:
        pass

    def run(arm):
        cfg = Cfg()
        cfg.checkpoint_dir = str(tmp_path / arm)
        try:
            results[arm] = synchronize_bc(cfg)
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(a,)) for a in 'ABC']
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)
    assert not errors
    assert set(results) == {'A', 'B', 'C'}
    assert all(res[arm] for res in results.values() for arm in 'ABC')


def _load_closer():
    import sys

    cloud_dir = Path(__file__).resolve().parents[1] / 'scripts' / 'cloud'
    if str(cloud_dir) not in sys.path:
        sys.path.insert(0, str(cloud_dir))
    spec = importlib.util.spec_from_file_location(
        'closer_aliyun_ecs', cloud_dir / 'closer_aliyun_ecs.py')
    closer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(closer)
    return closer


def test_closer_pull_sha256_verification(tmp_path):
    closer = _load_closer()
    archive = tmp_path / 'artifacts.tar'
    archive.write_bytes(b'evidence')
    digest = hashlib.sha256(b'evidence').hexdigest()
    (tmp_path / 'artifacts.tar.sha256').write_text(f'{digest}  artifacts.tar\n')
    assert closer._verify_pulled_sha256(str(tmp_path))
    archive.write_bytes(b'corrupt')
    assert not closer._verify_pulled_sha256(str(tmp_path))


def _pull_fixture(tmp_path, monkeypatch, closer):
    pull_dir = tmp_path / 'pulled'
    pull_dir.mkdir()
    archive = pull_dir / 'artifacts.tar'
    archive.write_bytes(b'evidence')
    digest = hashlib.sha256(b'evidence').hexdigest()
    (pull_dir / 'artifacts.tar.sha256').write_text(f'{digest}  artifacts.tar\n')
    (tmp_path / 'scp.exe').write_bytes(b'')
    monkeypatch.setattr(closer, '_ssh_exe', lambda: str(tmp_path / 'ssh.exe'))
    sleeps = []
    monkeypatch.setattr(closer.time, 'sleep', lambda seconds: sleeps.append(seconds))
    args = Namespace(ip='127.0.0.1', pull_dir=str(pull_dir),
                     pull_glob=['/remote/results/tag/*', '/remote/decompose/*tag*'],
                     pull_timeout_s=5)
    return args, sleeps


def test_closer_pull_handles_absent_optional_glob(tmp_path, monkeypatch):
    closer = _load_closer()
    args, _ = _pull_fixture(tmp_path, monkeypatch, closer)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        remote = [arg for arg in argv if arg.startswith('root@')]
        assert len(remote) == 1
        if 'decompose' in remote[0]:
            return SimpleNamespace(returncode=1, stderr='No such file or directory')
        return SimpleNamespace(returncode=0, stderr='')

    monkeypatch.setattr(closer.subprocess, 'run', fake_run)
    monkeypatch.setattr(closer, 'ssh', lambda ip, cmd, timeout=25: (0, ''))
    assert closer.pull_artifacts(args)
    assert len(calls) == 2
    assert closer._verify_pulled_sha256(str(args.pull_dir))


def test_closer_pull_does_not_skip_transport_failure(tmp_path, monkeypatch):
    closer = _load_closer()
    args, sleeps = _pull_fixture(tmp_path, monkeypatch, closer)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=1, stderr='connection timed out')

    monkeypatch.setattr(closer.subprocess, 'run', fake_run)
    monkeypatch.setattr(closer, 'ssh', lambda ip, cmd, timeout=25: (255, ''))
    assert not closer.pull_artifacts(args)
    assert len(calls) == 3
    assert len(sleeps) >= 2


def test_closer_pull_rejects_all_absent_globs(tmp_path, monkeypatch):
    closer = _load_closer()
    args, _ = _pull_fixture(tmp_path, monkeypatch, closer)
    monkeypatch.setattr(
        closer.subprocess, 'run',
        lambda argv, **kwargs: SimpleNamespace(returncode=1, stderr='No such file'))
    monkeypatch.setattr(closer, 'ssh', lambda ip, cmd, timeout=25: (0, ''))
    assert not closer.pull_artifacts(args)


def test_closer_pull_receipt_reuses_verified_archive(tmp_path, monkeypatch):
    closer = _load_closer()
    (tmp_path / 'scp.exe').write_bytes(b'')
    monkeypatch.setattr(closer, '_ssh_exe', lambda: str(tmp_path / 'ssh.exe'))
    receipt = tmp_path / 'pull_receipt.json'
    first_dir = tmp_path / 'role_primary'
    first_dir.mkdir()
    archive = first_dir / 'artifacts.tar'
    archive.write_bytes(b'evidence')
    digest = hashlib.sha256(b'evidence').hexdigest()
    (first_dir / 'artifacts.tar.sha256').write_text(f'{digest}  artifacts.tar\n')
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        remote = [arg for arg in argv if arg.startswith('root@')]
        assert len(remote) == 1
        if 'decompose' in remote[0]:
            return SimpleNamespace(returncode=1, stderr='No such file or directory')
        return SimpleNamespace(returncode=0, stderr='')

    monkeypatch.setattr(closer.subprocess, 'run', fake_run)
    monkeypatch.setattr(closer, 'ssh', lambda ip, cmd, timeout=25: (0, ''))
    globs = ['/remote/results/tag/*', '/remote/decompose/*tag*']
    primary = Namespace(ip='127.0.0.1', pull_dir=str(first_dir), pull_glob=globs,
                        pull_timeout_s=5, pull_receipt=str(receipt),
                        pull_lock_wait_s=0)
    assert closer.pull_artifacts(primary)
    assert len(calls) == 2
    assert receipt.is_file()
    calls_before_reuse = len(calls)
    second_dir = tmp_path / 'role_backup'
    backup = Namespace(ip='127.0.0.1', pull_dir=str(second_dir), pull_glob=globs,
                       pull_timeout_s=5, pull_receipt=str(receipt),
                       pull_lock_wait_s=0)
    assert closer.pull_artifacts(backup)
    assert len(calls) == calls_before_reuse
    assert (second_dir / 'artifacts.tar').read_bytes() == b'evidence'
    assert (second_dir / 'artifacts.tar.sha256').is_file()
    assert closer._verify_pulled_sha256(str(second_dir))


def test_closer_pull_invalid_receipt_falls_back_to_download(tmp_path, monkeypatch):
    closer = _load_closer()
    (tmp_path / 'scp.exe').write_bytes(b'')
    monkeypatch.setattr(closer, '_ssh_exe', lambda: str(tmp_path / 'ssh.exe'))
    pull_dir = tmp_path / 'role_backup'
    pull_dir.mkdir()
    (pull_dir / 'artifacts.tar').write_bytes(b'evidence')
    digest = hashlib.sha256(b'evidence').hexdigest()
    (pull_dir / 'artifacts.tar.sha256').write_text(f'{digest}  artifacts.tar\n')
    receipt = tmp_path / 'pull_receipt.json'
    receipt.write_text(json.dumps({'key': 'stale', 'source_dir': str(tmp_path / 'gone'),
                                   'files': [{'path': 'artifacts.tar', 'size': 1,
                                              'sha256': 'bad'}]}))
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=0, stderr='')

    monkeypatch.setattr(closer.subprocess, 'run', fake_run)
    args = Namespace(ip='127.0.0.1', pull_dir=str(pull_dir),
                     pull_glob=['/remote/results/tag/*'], pull_timeout_s=5,
                     pull_receipt=str(receipt), pull_lock_wait_s=0)
    assert closer.pull_artifacts(args)
    assert len(calls) == 1
    published = json.loads(receipt.read_text())
    assert published['key'] != 'stale'
    assert any(item['path'] == 'artifacts.tar' for item in published['files'])


def test_closer_pull_lock_busy_does_not_stop_or_download(tmp_path, monkeypatch):
    closer = _load_closer()
    calls = []
    monkeypatch.setattr(closer.subprocess, 'run',
                        lambda argv, **kwargs: calls.append(argv))
    monkeypatch.setattr(closer, '_acquire_pull_lock', lambda path, wait_s: None)
    args = Namespace(ip='127.0.0.1', pull_dir=str(tmp_path / 'pulled'),
                     pull_glob=['/remote/results/tag/*'], pull_timeout_s=5,
                     pull_receipt=str(tmp_path / 'pull_receipt.json'),
                     pull_lock_wait_s=0)
    assert not closer.pull_artifacts(args)
    assert not calls


def test_wrapper_wires_shared_pull_receipt():
    wrapper = (Path(__file__).resolve().parents[1] / 'scripts' / 'cloud'
               / 'closer_wrapper_resilient.ps1').read_text(encoding='utf-8')
    assert "'--pull-receipt', $pullReceipt" in wrapper
    assert 'pull_receipt_${tag}.json' in wrapper
    assert '${tag}_${Role}' in wrapper


def test_reward_cloud_records_exit_codes_before_verification(tmp_path, monkeypatch):
    closer_spec = importlib.util.spec_from_file_location(
        'reward_abc_cloud',
        Path(__file__).resolve().parents[1] / 'scripts' / 'cloud' / 'reward_abc_cloud.py')
    cloud = importlib.util.module_from_spec(closer_spec)
    closer_spec.loader.exec_module(cloud)

    class Proc:
        def __init__(self, cmd, **kwargs):
            self.pid = 123
            self._log = kwargs['stdout']
            self._log.write('fake arm\n')
            self._alive = True

        def poll(self):
            return 0

        def wait(self, timeout=None):
            self._alive = False
            return 0

    root_base = tmp_path / 'checkpoints'
    res_base = tmp_path / 'results'
    log_dir = tmp_path / 'logs'
    tag = 'reward_abc_s2_20261216_010101'
    root = root_base / tag
    (root / 'cloud_gate.ok').parent.mkdir(parents=True)
    (root / 'cloud_gate.ok').write_text('ok')
    for arm in 'ABC':
        exp = root / arm / 'experiment.yaml'
        exp.parent.mkdir(parents=True)
        exp.write_text('name: fake\n')
    (root / 'inputs.json').write_text('{}')
    (tmp_path / '.preflight_ok').write_text('ok')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cloud, 'ROOT_BASE', root_base)
    monkeypatch.setattr(cloud, 'RES_BASE', res_base)
    monkeypatch.setattr(cloud, 'LOG_DIR', log_dir)
    monkeypatch.setattr(
        cloud, 'parse_experiment_yaml',
        lambda path: SimpleNamespace(reward_pilot_parallel=True))
    monkeypatch.setattr(cloud, 'validate_config', lambda cfg: None)
    monkeypatch.setattr(cloud, 'input_hashes', lambda path: {})
    monkeypatch.setattr(cloud.subprocess, 'Popen', Proc)
    monkeypatch.setattr(cloud.subprocess, 'run',
                        lambda *args, **kwargs: SimpleNamespace(returncode=0))

    def fake_run(*args):
        args = [str(arg) for arg in args]
        out = Path(args[args.index('--out') + 1])
        out.write_text('{}')

    monkeypatch.setattr(cloud, '_run', fake_run)
    monkeypatch.setattr(cloud, '_summary', lambda path: {'arms': {}, 'judges': {}})
    monkeypatch.setattr(cloud, '_package', lambda path, resdir: 123)

    verified = {}

    def check_group(path):
        verified['codes'] = {
            arm: (path / arm / 'results' / 'exit_code.txt').read_text().strip()
            for arm in 'ABC'
        }

    monkeypatch.setattr(cloud, '_verify_group', check_group)
    cloud.run(tag)
    assert verified['codes'] == {'A': '0', 'B': '0', 'C': '0'}
    assert (root / 'verification.json').is_file()
    assert (res_base / tag / 'exit_code.txt').read_text().strip() == '0'
    assert not (root / 'FAILED').exists()
    assert not (res_base / tag / 'BREAK_LINE.txt').exists()
