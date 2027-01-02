"""C/V contract, observation neutrality and failure propagation."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch
import yaml

from src.algorithms.mappo_agent import MAPPOAgent
from src.trainer import stage1a_earlystop as stage
from src.trainer.config_schema import parse_experiment_yaml
from src.trainer.early_stop_observer import EarlyStopObserver
from src.trainer.stage1a_value import KIND
from src.trainer.value_target_observer import ValueTargetObserver, digest


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    base = dict(seed=2, episodes=20, algo_params={'critic': 'per_agent'},
                algorithm='mappo', interaction='mappo_fleet')
    root = Path('outputs/checkpoints/formation_10kt_1plus108/'
                'stage1a_value_s2_20261230_010000')
    root.mkdir(parents=True)
    base_path = root / 'base_experiment.yaml'
    base_path.write_text(yaml.safe_dump(base), encoding='utf-8')
    monkeypatch.setattr(stage, 'BASE_SHA256', stage.sha256_file(base_path))
    for arm in ('C', 'V'):
        path = root / arm
        path.mkdir()
        (path / 'bc_warmstart.pt').write_bytes(b'fixture')
        (path / 'experiment.yaml').write_text(
            yaml.safe_dump(stage.derive_config(base, root.name, arm)), encoding='utf-8')
    monkeypatch.setattr(stage, 'BC_SHA256', stage.sha256_file(root / 'C/bc_warmstart.pt'))
    project = Path(stage.__file__).resolve().parents[2]
    rel = 'src/trainer/stage1a_value.py'
    manifest = root / 'value_runtime_manifest.json'
    manifest.write_text(json.dumps({rel: stage.sha256_file(project / rel)}))
    authorization = root / 'owner_authorization.json'
    authorization.write_text(json.dumps({'owner_reply': '批准上述完整范围'}))
    check = dict(overall_pass=True, experiment_kind=KIND,
                 runtime_manifest_sha256=stage.sha256_file(manifest),
                 authorization_sha256=stage.sha256_file(authorization),
                 selector_verification_sha256='a' * 64)
    (root / 'value_preflight.json').write_text(json.dumps(check))
    return root


def receipt(root, arm):
    result = dict(
        arm=arm, phase='train', preflight_pass=True, closer_verified=True,
        bc_sha256=stage.BC_SHA256,
        experiment_sha256=stage.sha256_file(root / arm / 'experiment.yaml'),
        experiment_kind=KIND,
        preflight_sha256=stage.sha256_file(root / 'value_preflight.json'),
        authorization_sha256=stage.sha256_file(root / 'owner_authorization.json'),
        runtime_manifest_sha256=stage.sha256_file(root / 'value_runtime_manifest.json'),
        selector_verification_sha256='a' * 64)
    (root / 'launch_receipt.json').write_text(json.dumps(result))
    cfg = parse_experiment_yaml(root / arm / 'experiment.yaml')
    cfg.resume = str(root / arm / 'bc_warmstart.pt')
    cfg.resume_weights_only = True
    return cfg


def test_new_arms_share_last_coverage_legacy_ce_preserved():
    base = {'algo_params': {}}
    tag = 'stage1a_value_s2_20261230_010000'
    for arm, allocation in (('C', 'legacy'), ('V', 'conserve_total')):
        cfg = stage.derive_config(base, tag, arm)
        assert cfg['algo_params'] == dict(
            early_stop_coverage='last', value_target_allocation=allocation)
    old = stage.derive_config(base, 'stage1a_earlystop_s2_20261230_010000', 'E')
    assert old['algo_params'] == {'early_stop_coverage': 'full'}
    with pytest.raises(ValueError):
        stage.derive_config(base, tag, 'E')


def test_formal_entry_accepts_valid_control_but_not_unstarted_candidate(window):
    stage.validate_training(receipt(window, 'C'))
    cfg = receipt(window, 'V')
    with pytest.raises(RuntimeError, match='completed C'):
        stage.validate_training(cfg)
    (window / 'C_COMPLETE.json').write_text('{}')
    stage.validate_training(cfg)


@pytest.mark.parametrize('field,value', [
    ('early_stop_coverage', 'full'),
    ('value_target_allocation', 'legacy'),
])
def test_runtime_override_rejected(window, field, value):
    cfg = receipt(window, 'V')
    cfg.algo_params[field] = value
    with pytest.raises(RuntimeError):
        stage.validate_training(cfg)


@pytest.mark.parametrize('field', ['selector_verification_sha256', 'preflight_sha256',
                                 'runtime_manifest_sha256', 'authorization_sha256',
                                 'experiment_kind'])
def test_missing_binding_rejected(window, field):
    cfg = receipt(window, 'C')
    path = window / 'launch_receipt.json'
    raw = json.loads(path.read_text())
    raw.pop(field)
    path.write_text(json.dumps(raw))
    with pytest.raises(RuntimeError):
        stage.validate_training(cfg)


def make_agent(allocation='legacy'):
    return MAPPOAgent(3, 2, 1, critic='per_agent', epochs=2, batch_size=8,
                      early_stop_coverage='last', value_target_allocation=allocation)


def fill(agent):
    for i in range(24):
        state = np.full(6, i / 30., dtype=np.float32)
        action, logp = agent.select_actions(state)
        agent.store_transition(state, action, -100. if i < 6 else -1., logp,
                               i % 6 == 5, agent.get_value(state))


def test_observer_is_numerically_neutral_and_records_real_candidate_steps(tmp_path):
    torch.set_num_threads(1)
    torch.manual_seed(2)
    np.random.seed(2)
    original = make_agent()
    fill(original)
    source = copy.deepcopy(original)
    (tmp_path / 'C').mkdir()
    (tmp_path / 'V').mkdir()
    original.early_stop_observer = EarlyStopObserver('C', tmp_path / 'old.jsonl')
    torch_rng = torch.get_rng_state().clone()
    numpy_rng = np.random.get_state()
    old_metrics = original.update()
    old_state = digest(original._checkpoint_payload())
    original.early_stop_observer.close()
    control = copy.deepcopy(source)
    control.early_stop_observer = ValueTargetObserver('C', tmp_path / 'C/events.jsonl')
    torch.set_rng_state(torch_rng)
    np.random.set_state(numpy_rng)
    new_metrics = control.update()
    assert new_metrics == old_metrics
    assert digest(control._checkpoint_payload()) == old_state
    control.early_stop_observer.close()
    candidate = make_agent('conserve_total')
    candidate._restore_checkpoint(source._checkpoint_payload())
    for key in ('states', 'actions', 'log_probs', 'rewards', 'dones', 'values', 'terms'):
        setattr(candidate, 'buffer_' + key, copy.deepcopy(getattr(source, 'buffer_' + key)))
    candidate.early_stop_observer = ValueTargetObserver(
        'V', tmp_path / 'V/events.jsonl', tmp_path / 'C/events.jsonl')
    torch.set_rng_state(torch_rng)
    np.random.set_state(numpy_rng)
    candidate.update()
    obs = candidate.early_stop_observer
    assert obs.exercised_updates == 1
    assert 'raw_target_sha256' in obs.first_differences
    assert 'value_gradient' in obs.first_differences
    assert 'value_after' in obs.first_differences
    obs.close()


def test_initial_input_mismatch_rejected(tmp_path):
    control = make_agent()
    fill(control)
    observer = ValueTargetObserver('C', tmp_path / 'C.jsonl')
    states = torch.tensor(np.asarray(control.buffer_states))
    actions = torch.tensor(np.asarray(control.buffer_actions))
    logp = torch.tensor(np.asarray(control.buffer_log_probs))
    observer.begin_update(control, states, actions, logp)
    observer.stream.close()
    candidate = make_agent('conserve_total')
    fill(candidate)
    second = ValueTargetObserver('V', tmp_path / 'V.jsonl', tmp_path / 'C.jsonl')
    with pytest.raises(RuntimeError, match='input/state mismatch'):
        second.begin_update(candidate, states, actions, logp)
    second.stream.close()


def test_evaluation_state_change_is_rejected(tmp_path, monkeypatch):
    cfg = SimpleNamespace(checkpoint_dir=tmp_path / 'stage1a_value_s2_20261230_010000/C')
    cfg.checkpoint_dir.mkdir(parents=True)
    agent = make_agent()
    composite = SimpleNamespace(slow=agent)
    def mutate(*_):
        agent.value_norm.mean += 1
    monkeypatch.setattr(stage, 'evaluate_checkpoint', mutate)
    with pytest.raises(RuntimeError, match='changed training state'):
        stage.evaluate_preserving_state(cfg, composite, 5, 'fixture.pt')
