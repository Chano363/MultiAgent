"""P3 local paired pilot design, BC gates, and script guards."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch
import yaml

from src.algorithms.mappo_agent import AB_PRIOR_PROBS, MAPPOAgent
from src.trainer.config_schema import parse_experiment_yaml
from src.trainer.registry import Registry
from src.trainer.reward_pilot import (
    P3_ARMS, PRIOR_ARMS, _mark_prior_eval, _wait_for_prior_eval,
    design, input_hashes, require_prior_launch, synchronize_bc,
    validate_config, verify_p3_bc_group,
)
from src.trainer.specs.fleet_spec import warm_start_decompose_bc


def _write_cfg(root, arm, *, parallel=True):
    path = root / arm / 'experiment.yaml'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(design(root, arm, parallel=parallel), sort_keys=False))
    return path


def test_p3_design_only_changes_ab_request_mode(tmp_path):
    a0 = design(tmp_path, 'A0', parallel=True)
    a1 = design(tmp_path, 'A1', parallel=True)
    assert a0['env_cfg']['ab_request_mode'] == 'continuous'
    assert a1['env_cfg']['ab_request_mode'] == 'discrete'
    assert a0['env_cfg']['formation_relative_speed_obs'] is False
    assert a1['env_cfg']['formation_relative_speed_obs'] is False
    assert a0['reward_pilot_parallel'] is True and a1['reward_pilot_parallel'] is True
    for key in ('name', 'dirs'):
        a0.pop(key)
        a1.pop(key)
    assert a0['env_cfg'].pop('ab_request_mode') == 'continuous'
    assert a1['env_cfg'].pop('ab_request_mode') == 'discrete'
    assert a0 == a1


def test_p3_config_validation_freezes_design_and_requires_bc_gate(tmp_path):
    for arm in P3_ARMS:
        path = _write_cfg(tmp_path, arm, parallel=True)
        cfg = parse_experiment_yaml(path)
        validate_config(cfg)
    bad = parse_experiment_yaml(tmp_path / 'A0' / 'experiment.yaml')
    bad.env_cfg['ab_request_mode'] = 'discrete'
    with pytest.raises(ValueError, match='frozen design'):
        validate_config(bad)
    path = tmp_path / 'A1' / 'experiment.yaml'
    raw = yaml.safe_load(path.read_text())
    raw['reward_pilot_parallel'] = False
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    with pytest.raises(ValueError, match='reward_pilot_parallel=true'):
        validate_config(parse_experiment_yaml(path))


def _write_fake_bc(root, arm, *, metadata=True, ab_weight_zero=True,
                   prior_bias=True, shared_value=1.0, extra_shared=None):
    path = root / arm / 'bc_warmstart.pt'
    path.parent.mkdir(parents=True, exist_ok=True)
    shared = {
        'backbone.0.weight': torch.full((2, 2), shared_value),
        'mean_layer.weight': torch.full((2, 2), 0.1),
        'mean_layer.bias': torch.zeros(2),
        'log_std_layer.weight': torch.full((2, 2), 0.2),
        'log_std_layer.bias': torch.zeros(2),
    }
    if extra_shared:
        shared.update(extra_shared)
    policy = dict(shared)
    if arm == 'A1':
        policy['ab_head.weight'] = torch.zeros(2, 3) if ab_weight_zero else torch.full((2, 3), 0.1)
        bias = torch.log(torch.tensor(AB_PRIOR_PROBS)) if prior_bias else torch.zeros(3)
        policy['ab_head.bias'] = bias
    payload = {
        'policy_state_dict': policy,
        'value_state_dict': {'network.0.weight': torch.full((2, 2), shared_value)},
    }
    if metadata:
        payload['metadata'] = ({'ab_request_mode': 'discrete', 'ab_head_preserved': True}
                               if arm == 'A1' else {'kind': 'bc_warmstart'})
    torch.save(payload, path)
    return path


def test_verify_p3_bc_group_shared_weights_and_prior(tmp_path):
    _write_fake_bc(tmp_path, 'A0')
    _write_fake_bc(tmp_path, 'A1')
    digests = verify_p3_bc_group(tmp_path)
    assert set(digests) == {'A0', 'A1'}
    assert all(len(v) == 64 for v in digests.values())

    bad = tmp_path / 'bad1'
    _write_fake_bc(bad, 'A0')
    _write_fake_bc(bad, 'A1', shared_value=2.0)
    with pytest.raises(RuntimeError, match='weight mismatch'):
        verify_p3_bc_group(bad)

    bad2 = tmp_path / 'bad2'
    _write_fake_bc(bad2, 'A0')
    _write_fake_bc(bad2, 'A1', ab_weight_zero=False)
    with pytest.raises(RuntimeError, match='zero-prior'):
        verify_p3_bc_group(bad2)

    bad3 = tmp_path / 'bad3'
    _write_fake_bc(bad3, 'A0')
    _write_fake_bc(bad3, 'A1', prior_bias=False)
    with pytest.raises(RuntimeError, match='prior mismatch'):
        verify_p3_bc_group(bad3)

    bad4 = tmp_path / 'bad4'
    _write_fake_bc(bad4, 'A0')
    _write_fake_bc(bad4, 'A1', metadata=False)
    with pytest.raises(RuntimeError, match='metadata mismatch'):
        verify_p3_bc_group(bad4)


def test_synchronize_bc_p3_gate_uses_a0_a1_markers(tmp_path):
    _write_fake_bc(tmp_path, 'A0')
    _write_fake_bc(tmp_path, 'A1')
    # Pretend the other arm is already ready so A0 can traverse both barriers.
    (tmp_path / 'bc_ready.A1.json').write_text(json.dumps({'arm': 'A1'}))
    (tmp_path / 'bc_verified.A1.json').write_text(json.dumps({'arm': 'A1'}))
    cfg = SimpleNamespace(checkpoint_dir=str(tmp_path / 'A0'))
    digests = synchronize_bc(cfg)
    assert set(digests) == {'A0', 'A1'}
    assert (tmp_path / 'bc_ready.A0.json').is_file()
    assert (tmp_path / 'bc_verified.A0.json').is_file()


def test_p3_input_hashes_include_pilot_scripts(tmp_path):
    _write_cfg(tmp_path, 'A0', parallel=True)
    _write_cfg(tmp_path, 'A1', parallel=True)
    hashes = input_hashes(tmp_path)
    for key in ('scripts/local/p3_ab_pair.py', 'scripts/local/p3_ab_pair.ps1',
                'scripts/local/p3_ab_pair.vbs'):
        assert key in hashes
    for key in ('scripts/local/obs_pair.py',):
        assert key not in hashes


def test_p3_ps1_uses_required_scheduler_settings():
    root = Path(__file__).resolve().parents[1]
    text = (root / 'scripts' / 'local' / 'p3_ab_pair.ps1').read_text(encoding='ascii')
    for needle in ('-AllowStartIfOnBatteries', '-DontStopIfGoingOnBatteries',
                   '-StartWhenAvailable', '-RestartCount 3', '-MultipleInstances IgnoreNew',
                   'p3_ab_pair.vbs', 'hidden_task.vbs', '12h local time cap'):
        assert needle in text
    assert 'AddSeconds(30)' in text
    vbs = (root / 'scripts' / 'local' / 'p3_ab_pair.vbs').read_text(encoding='ascii')
    assert 'p3_ab_pair_s2_' in vbs and 'scripts/local/p3_ab_pair.py run' in vbs
    hidden = (root / 'scripts' / 'local' / 'hidden_task.vbs').read_text(encoding='ascii')
    assert 'sh.Run cmd, 0, False' in hidden


def test_prior_pair_frozen_design_and_launch_boundary(tmp_path):
    root = tmp_path / 'p3_ab_prior_s2_20261217_120000'
    baseline, explore = [design(root, a, parallel=True) for a in PRIOR_ARMS]
    assert explore['algo_params'].pop('ab_prior') == 'explore'
    for raw in (baseline, explore):
        raw.pop('name')
        raw.pop('dirs')
    assert baseline == explore
    with pytest.raises(ValueError, match='selected P3 pair'):
        design(root, 'A0', parallel=True)
    cfg = parse_experiment_yaml(_write_cfg(root, 'A1-E'))
    validate_config(cfg)
    cfg.algo_params.pop('ab_prior')
    with pytest.raises(ValueError, match='frozen design'):
        validate_config(cfg)
    with pytest.raises(ValueError, match='ab_prior'):
        MAPPOAgent(3, 12, 2, ab_prior='explore')
    with pytest.raises(ValueError, match='ab_prior'):
        MAPPOAgent(3, 12, 2, ab_request_mode='discrete', ab_prior='unknown')
    for flag in ('gate.ok', 'launched'):
        (root / flag).touch()
    with pytest.raises(RuntimeError, match='review.json'):
        require_prior_launch(root)
    receipt = dict(tag=root.name, session='ses_test', id='aut_test',
                   status='paused', launch_approved=True)
    (root / 'review.json').write_text(json.dumps(receipt))
    with pytest.raises(RuntimeError, match='OpenCode review'):
        require_prior_launch(root)
    receipt['status'] = 'active'
    (root / 'review.json').write_text(json.dumps(receipt))
    require_prior_launch(root)


def test_closer_heartbeat_grace_survives_resume_then_requires_refresh(tmp_path):
    from scripts.local.p3_ab_pair import _check_closer_heartbeat
    root = tmp_path / 'tag'
    root.mkdir()
    hb = root / 'closer.ok'
    hb.write_text('old')
    old_t = 1_000_000.0
    os.utime(hb, (old_t - 1_000, old_t - 1_000))
    with pytest.raises(RuntimeError, match='local closer heartbeat stale'):
        _check_closer_heartbeat(root, now=old_t, grace_s=0)
    _check_closer_heartbeat(root, now=old_t, grace_s=300)
    _check_closer_heartbeat(root, now=old_t + 299, grace_s=300)
    with pytest.raises(RuntimeError, match='local closer heartbeat stale'):
        _check_closer_heartbeat(root, now=old_t + 301, grace_s=300)
    os.utime(hb, (old_t + 301, old_t + 301))
    _check_closer_heartbeat(root, now=old_t + 301, grace_s=0)


def test_prior_pair_serializes_full_route_evals(tmp_path):
    root = tmp_path / 'p3_ab_prior_s2_20261217_120000'
    root.mkdir()
    with pytest.raises(RuntimeError, match='timeout waiting for eval'):
        _wait_for_prior_eval(root, 0, 'A1-E', timeout_s=0)
    # control arm does not wait; it publishes the marker after its eval finishes
    _wait_for_prior_eval(root, 0, 'A1', timeout_s=0)
    _mark_prior_eval(root, 0, 'A1-E')  # treatment must not publish the turn
    with pytest.raises(RuntimeError, match='timeout waiting for eval'):
        _wait_for_prior_eval(root, 0, 'A1-E', timeout_s=0)
    _mark_prior_eval(root, 0, 'A1')
    _wait_for_prior_eval(root, 0, 'A1-E', timeout_s=0.1)
    (root / 'FAILED').write_text('failed')
    with pytest.raises(RuntimeError, match='stopped before eval'):
        _wait_for_prior_eval(root, 5, 'A1-E', timeout_s=0.1)


def test_prior_pair_real_bc_barrier_and_reload(tmp_path):
    root = tmp_path / 'p3_ab_prior_s2_20261217_120000'
    actions = []
    for arm, prior in zip(PRIOR_ARMS, (AB_PRIOR_PROBS, (0.8, 0.1, 0.1))):
        cfg = parse_experiment_yaml(_write_cfg(root, arm))
        torch.manual_seed(cfg.seed)
        np.random.seed(cfg.seed)
        env, agent, _ = Registry.build(cfg, 'cpu')
        try:
            warm_start_decompose_bc(agent, env, episodes=1, bc_epochs=500,
                                    max_steps=5, init_speed=60 / 3.6, save_dir=root / arm)
            obs, _ = env.reset(options={'speed': 60 / 3.6})
            flat = obs.flatten()
            actions.append(agent.select_actions(flat, deterministic=True)[0])
            assert np.all(actions[-1][1::2] == 0)
            logits = agent.policy(agent._batch_obs(flat))[2]
            np.testing.assert_allclose(logits.softmax(-1)[0].detach().numpy(), prior, atol=1e-7)
        finally:
            env.close()
    np.testing.assert_array_equal(*actions)
    assert set(verify_p3_bc_group(root)) == set(PRIOR_ARMS)
    for stem in ('bc_ready', 'bc_verified'):
        (root / f'{stem}.A1.json').write_text('{}')
    assert set(synchronize_bc(cfg)) == set(PRIOR_ARMS)
    path = root / 'A1-E/bc_warmstart.pt'
    restored = MAPPOAgent(3, 12, 2, critic='per_agent', ab_request_mode='discrete')
    restored.load(str(path))
    torch.testing.assert_close(restored.policy.ab_head.bias.softmax(0),
                               torch.tensor([0.8, 0.1, 0.1]))
    saved = torch.load(path, weights_only=False, map_location='cpu')
    saved['policy_state_dict']['ab_head.bias'] = torch.tensor(AB_PRIOR_PROBS).log()
    torch.save(saved, path)
    with pytest.raises(RuntimeError, match='prior mismatch'):
        verify_p3_bc_group(root)


def test_explore_worker_samples_match_controller_and_log_prob(tmp_path):
    from src.trainer.parallel_rollout import _W, _rollout_once, _weights_payload, _worker_init
    root = tmp_path / 'p3_ab_prior_s2_20261217_120000'
    cfg = parse_experiment_yaml(_write_cfg(root, 'A1-E'))
    torch.manual_seed(2)
    _worker_init(cfg)
    try:
        agent = _W['agent']
        result = _rollout_once(_weights_payload(agent), 60 / 3.6, 203, 2)
        trace = result['decision_trace']
        classes = trace['ab_request_class'][::cfg.decision_interval]
        assert set(np.unique(classes)) == {b'follow', b'apply', b'suppress'}
        for i, (flat, action, _, lp, *_) in enumerate(result['transitions']):
            np.testing.assert_allclose(agent.get_log_prob(flat, action), lp, atol=1e-6)
            requested = [{0: b'follow', -1: b'apply', 1: b'suppress'}[a]
                         for a in action.reshape(-1, 2)[:, 1]]
            np.testing.assert_array_equal(classes[i], requested)
    finally:
        _W['env'].close()
        _W.clear()
