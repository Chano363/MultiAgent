"""B1-B5 mechanism, probability, BC-fixture, checkpoint and dual-rate tests."""
import json
import math
import random
from pathlib import Path

import numpy as np
import pytest
import torch

from src.algorithms.fast_chase_agent import (
    FAST_CHASE_OBS_DIM, FAST_CHASE_OBS_FIELDS, FastChaseAgent,
    derive_fast_discounts,
)
from src.algorithms.mappo_agent import MAPPOAgent
from src.environments.train_fleet_env import TrainFleetEnv
from src.train_dynamics.etcs_braking import EbdTarget
from src.trainer import parallel_rollout
from src.trainer.config_schema import ExperimentConfig
from src.trainer.dual_rate import (
    DualRateFleetAgent, DualRateFleetInteraction, LearnedFastProvider,
    RuleFastProvider, attach_fast_provider,
)
from src.trainer.specs.fast_chase_spec import (
    compute_fast_chase_input_standardization,
    expert_label_from_detail, fast_chase_bc_judge, fast_chase_bc_loss,
    fit_fast_chase_bc, labels_from_fast_events, split_fast_chase_time_blocks,
)

_DEFAULT_FAST_INPUT_TRAIN_OBS = np.array([
    [100.0, 5000.0, 15.0, 14.0, 100.0, 1.0, 0.0, 0.0],
    [120.0, 5200.0, 17.0, 15.0, 110.0, 1.0, 1.0, 1.0],
    [90.0, 4800.0, 13.0, 12.0, 90.0, 0.0, 0.0, 1.0],
    [110.0, 5100.0, 16.0, 16.0, 105.0, 1.0, 1.0, 0.0],
], dtype=np.float32)


def _fast_agent(**kwargs):
    agent = FastChaseAgent(**kwargs)
    agent.bind_input_standardization(
        compute_fast_chase_input_standardization(_DEFAULT_FAST_INPUT_TRAIN_OBS))
    return agent


def _fleet(num_trains=3, **overrides):
    cfg = {
        'num_trains': num_trains,
        'consist_preset': '10kt_1plus0',
        'grade_profile': 'long_downhill',
        'target_speed': 20.0,
        'max_steps': 4,
        'decompose': 'loco_ed_ab',
        'record_ed_audit': True,
    }
    cfg.update(overrides)
    return TrainFleetEnv(cfg)


def _fast_provider(state):
    def provider(env, ti, obs, detail, raw_step):
        return dict(state)
    return provider


def test_fast_schema_and_missing_provider_fails_closed():
    env = _fleet(follower_chase_fast_policy=True,
                 follower_chase_fast_supply='rule')
    try:
        schema = env.observation_schema
        assert schema['follower_chase_fast_policy'] is True
        assert schema['follower_chase_fast_obs_dim'] == 8
        assert schema['follower_chase_fast_obs_fields'] == list(FAST_CHASE_OBS_FIELDS)
        assert 'lead_tail_position_m' in schema['follower_chase_fast_position_transform']
        env.reset(options={'speed': 60.0 / 3.6})
        with pytest.raises(RuntimeError, match='fast-chase provider'):
            env.step(np.zeros((env.num_agents, 2), dtype=np.float32))
        # callback missing required fields / invalid values also fail closed
        env.set_fast_chase_provider(lambda *a: {'b': 0})
        with pytest.raises(ValueError, match='missing required'):
            env.step(np.zeros((env.num_agents, 2), dtype=np.float32))
        env.set_fast_chase_provider(lambda *a: {'b': 2, 'v_req_mps': 15.0})
        with pytest.raises(ValueError, match='b must be'):
            env.step(np.zeros((env.num_agents, 2), dtype=np.float32))
    finally:
        env.close()


def test_fast_off_keeps_negative_coord_and_on_clips_and_revokes():
    env = _fleet(follower_chase_fast_policy=True,
                 follower_chase_fast_supply='learned')
    try:
        for ctrl in env.multi_loco_controllers[1:]:
            ctrl.coordination_adj = lambda *a, **k: (0.0, -0.2, 0.0)
        env.reset(options={'speed': 60.0 / 3.6})
        state = {'b': 0, 'v_req_mps': 15.0}
        env.set_fast_chase_provider(_fast_provider(state))
        _o, _r, _te, _tr, info = env.step(np.zeros((env.num_agents, 2),
                                                   dtype=np.float32))
        ev = info['fast_chase_events'][0]
        assert ev['b'] == 0
        assert ev['coord_vmin_adj'] == pytest.approx(-0.2)
        assert ev['decoded_v_bound_min'] == pytest.approx(-0.2)
        assert ev['obs_fields'] == list(FAST_CHASE_OBS_FIELDS)
        # Reversible relative position transform (float64 gap before float32 obs)
        obs = np.asarray(ev['obs'], dtype=np.float32)
        assert float(obs[0]) + float(obs[1]) == pytest.approx(
            ev['obs_detail']['lead_tail_position_m'], abs=0.02)
        # on: v_req above v_max clips to v_max -> max(coord, vmax-vmin)
        state.update({'b': 1, 'v_req_mps': float(env.v_max) + 5.0})
        _o, _r, _te, _tr, info = env.step(np.zeros((env.num_agents, 2),
                                                   dtype=np.float32))
        ev = info['fast_chase_events'][0]
        assert ev['decoded_v_bound_min'] == pytest.approx(
            env.v_max - env.v_min, abs=1e-6)
        # revoke at next raw step: off returns exact coord
        state.update({'b': 0})
        _o, _r, _te, _tr, info = env.step(np.zeros((env.num_agents, 2),
                                                   dtype=np.float32))
        assert info['fast_chase_events'][0]['decoded_v_bound_min'] == pytest.approx(
            -0.2, abs=1e-9)
        # policy request, controller baseline/final, env final, safety & actual ED logged
        assert 'controller_baseline_ed' in ev
        assert 'controller_final_ed' in ev
        assert 'env_final_ed' in ev
        assert 'actual_loco_ed' in ev
        assert 'safety_events' in ev
    finally:
        env.close()


def test_fast_mode_validation_and_rule_supply_decode():
    with pytest.raises(ValueError, match='follower_chase_fast_policy'):
        _fleet(follower_chase_fast_policy=True, action_mode='direct_ed_ab')
    with pytest.raises(ValueError, match='follower_chase_fast_policy'):
        _fleet(follower_chase_fast_policy=True, follower_chase_lift_ablation=True)
    env = _fleet(follower_chase_fast_policy=True,
                 follower_chase_fast_supply='rule')
    try:
        for ctrl in env.multi_loco_controllers[1:]:
            ctrl.coordination_adj = lambda *a, **k: (0.0, -0.1, 0.0)
        env.reset(options={'speed': 60.0 / 3.6})
        env.set_fast_chase_provider(RuleFastProvider(env))
        _o, _r, _te, _tr, info = env.step(np.zeros((env.num_agents, 2),
                                                   dtype=np.float32))
        for ev in info['fast_chase_events']:
            lab = expert_label_from_detail(ev['obs_detail'], env.v_min, env.v_max)
            assert ev['b'] == lab['b']
            expected = (-0.1 if lab['b'] == 0 else
                        max(-0.1, lab['v_req_mps'] - env.v_min))
            assert ev['decoded_v_bound_min'] == pytest.approx(expected, abs=1e-9)
            assert ev['v_req_mps'] == pytest.approx(lab['v_req_mps'])
    finally:
        env.close()


def test_default_off_schema_has_no_fast_keys_and_no_events():
    env = _fleet()
    try:
        schema = env.observation_schema
        assert 'follower_chase_fast_policy' not in schema
        env.reset(options={'speed': 60.0 / 3.6})
        _o, _r, _te, _tr, info = env.step(np.zeros((env.num_agents, 2),
                                                   dtype=np.float32))
        assert 'fast_chase_events' not in info
    finally:
        env.close()


def test_fast_agent_action_probability_endpoints_masks_and_entropy():
    agent = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                           device='cpu', epochs=1, batch_size=1)
    obs = np.zeros((2, FAST_CHASE_OBS_DIM), dtype=np.float32)
    out = agent.act(obs, deterministic=True)
    assert out['b'].shape == (2,)
    assert np.all((out['v_req_mps'] >= agent.v_min)
                  & (out['v_req_mps'] <= agent.v_max))
    assert np.all(np.isfinite(out['log_prob']))
    assert np.all(np.isfinite(out['entropy']))

    # Off branch must not depend on placeholder z; on branch does depend on z.
    obs_t = torch.as_tensor(np.zeros((2, FAST_CHASE_OBS_DIM), dtype=np.float32))
    logits, mu, log_std = agent.policy(obs_t)
    b_off = torch.zeros(2)
    z_a = torch.zeros(2)
    z_b = torch.full((2,), 3.0)
    lp_a, ent_a, *_ = agent._joint_log_prob_and_entropy(logits, mu, log_std, b_off, z_a)
    lp_b, ent_b, *_ = agent._joint_log_prob_and_entropy(logits, mu, log_std, b_off, z_b)
    assert torch.allclose(lp_a, lp_b, atol=0, rtol=0)
    assert torch.allclose(ent_a, ent_b, atol=0, rtol=0)
    b_on = torch.ones(2)
    lp_on_a, *_ = agent._joint_log_prob_and_entropy(logits, mu, log_std, b_on, z_a)
    lp_on_b, *_ = agent._joint_log_prob_and_entropy(logits, mu, log_std, b_on, z_b)
    assert not torch.allclose(lp_on_a, lp_on_b)

    # Independent frozen-parameter ratio check: recomputed ratio is 1.
    lp_now, _ = agent.get_log_prob_and_entropy(obs, out['b'], out['z'])
    # deterministic action was not the sampled b/z pair necessarily; use act sample
    sample = agent.act(obs, deterministic=False)
    lp1, _ = agent.get_log_prob_and_entropy(obs, sample['b'], sample['z'])
    lp2, _ = agent.get_log_prob_and_entropy(obs, sample['b'], sample['z'])
    assert np.allclose(lp1, lp2, atol=0, rtol=0)
    assert np.allclose(lp1, sample['log_prob'], atol=1e-6, rtol=1e-6)
    # joint entropy identity H(B)+P(B=1)*H(X|B=1)
    ent_b, hx = agent._entropy_terms(logits, mu, log_std)
    _, joint_ent, *_ = agent._joint_log_prob_and_entropy(
        logits, mu, log_std, torch.zeros(2), torch.zeros(2))
    assert torch.allclose(joint_ent, ent_b + torch.sigmoid(logits) * hx,
                          atol=0, rtol=0)

    # Extreme logits/endpoints finite loss and gradient.
    extreme = torch.tensor([[1000.0, 0.0, -4.0], [-1000.0, 0.0, 2.0]],
                           dtype=torch.float32, requires_grad=True)
    logits_e = extreme[:, 0]
    mu_e = extreme[:, 1]
    ls_e = torch.clamp(extreme[:, 2], -4.0, 2.0)
    lp_e, ent_e, *_ = agent._joint_log_prob_and_entropy(
        logits_e, mu_e, ls_e, torch.tensor([0.0, 1.0]), torch.tensor([0.0, 1.0]))
    loss_e = -(lp_e + ent_e).sum()
    assert torch.isfinite(loss_e)
    loss_e.backward()
    assert torch.isfinite(extreme.grad).all()


def test_fast_agent_gae_masks_dones_and_finite_update():
    agent = _fast_agent(num_followers=2, epochs=2, batch_size=4, device='cpu')
    values = np.array([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], dtype=float)
    rewards = np.array([1.0, 1.0, 1.0], dtype=float)
    dones = np.array([0.0, 1.0, 0.0], dtype=float)
    masks = np.array([[1, 0], [1, 1], [0, 1]], dtype=bool)
    adv, ret = agent.compute_gae(rewards, values, dones, masks)
    assert adv.shape == values.shape and ret.shape == values.shape
    assert np.isfinite(adv).all() and np.isfinite(ret).all()
    assert np.all(adv[~masks] == 0.0)
    # masked-out entries keep value target and are excluded from normalization
    assert np.allclose(ret[~masks], values[~masks])
    assert np.all(np.isfinite(ret))

    for step in range(4):
        obs = np.random.RandomState(step).randn(2, FAST_CHASE_OBS_DIM).astype(np.float32)
        out = agent.act(obs)
        agent.store_transition(obs, out['b'], out['z'], 1.0, out['log_prob'],
                               False, out['value'],
                               masks=np.array([True, step % 2 == 0]))
    m = agent.update()
    assert np.isfinite(m['total_loss']) and np.isfinite(m['policy_loss'])
    assert np.isfinite(m['fast_switch_rate'])


def test_fast_bc_mapping_endpoint_negative_and_all_off_fixture():
    env = _fleet(follower_chase_fast_policy=True,
                 follower_chase_fast_supply='rule')
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        env.set_fast_chase_provider(RuleFastProvider(env))
        _o, _r, _te, _tr, info = env.step(np.zeros((env.num_agents, 2),
                                                   dtype=np.float32))
        labels = labels_from_fast_events(info['fast_chase_events'],
                                         env.v_min, env.v_max)
        assert labels['obs'].shape[1] == 8
        assert labels['b'].shape[0] == 2
        # direct detail mapping preserves original float64 precision
        det = dict(info['fast_chase_events'][0]['obs_detail'])
        det['lead_tail_minus_self_head_m'] = det['target_effective_gap_m'] + 25.0
        assert expert_label_from_detail(det, env.v_min, env.v_max)['b'] == 0
        det['lead_tail_minus_self_head_m'] = det['target_effective_gap_m'] + 25.0001
        assert expert_label_from_detail(det, env.v_min, env.v_max)['b'] == 1
        det['lead_head_speed_mps'] = 100.0
        lab = expert_label_from_detail(det, env.v_min, env.v_max)
        assert lab['clipped_high'] is True
        assert lab['v_req_mps'] == pytest.approx(env.v_max)
    finally:
        env.close()

    agent = _fast_agent(num_followers=2, device='cpu')
    obs = np.zeros((5, 8), dtype=np.float32)
    b = np.array([0, 1, 1, 0, 1], dtype=np.int64)
    x = np.array([0.0, 1.0, 0.5, 0.0, 1.0], dtype=np.float64)
    loss, parts = fast_chase_bc_loss(agent, obs, b, x)
    assert torch.isfinite(loss)
    assert parts['active_count'] == 3 and parts['top_endpoint_count'] == 2
    fit = fit_fast_chase_bc(agent, obs, b, x, epochs=2, lr=1e-2)
    assert np.isfinite(fit['loss']) and np.isfinite(fit['active_x_mse'])
    judge = fast_chase_bc_judge(agent, obs, b, x)
    assert judge['finite'] is True and judge['active_count'] == 3
    # all-off batch must have finite loss/gradient (target branch masked)
    b_off = np.zeros(5, dtype=np.int64)
    loss_off, parts_off = fast_chase_bc_loss(agent, obs, b_off, x)
    assert torch.isfinite(loss_off) and parts_off['all_off_batch'] is True
    assert parts_off['active_count'] == 0
    loss_off.backward()
    assert all(p.grad is None or torch.isfinite(p.grad).all()
               for p in agent.policy.parameters())
    # x=1 endpoint is retained (not deleted) and normalized-speed regression works
    judge_off = fast_chase_bc_judge(agent, obs, b_off, x)
    assert judge_off['finite'] is True and judge_off['active_count'] == 0


def test_fast_discounts_and_composite_checkpoint_roundtrip(tmp_path):
    d = derive_fast_discounts(0.999, 0.99, 10, 0.1, 0.1)
    assert d['fast_gamma'] == pytest.approx(0.9998999549714793)
    assert d['fast_gae_lambda'] == pytest.approx(0.9990009450780426)
    assert d['fast_policy_horizon_steps'] == pytest.approx(909.91810737, rel=1e-6)

    slow = MAPPOAgent(num_drones=2, obs_per_drone=8, act_per_drone=2,
                      device='cpu', critic='per_agent', decision_interval=10,
                      physics_dt=0.1, learning_rate=1e-4, epochs=1, batch_size=2)
    fast = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                          device='cpu', epochs=1, batch_size=2)
    bundle = DualRateFleetAgent(slow, fast, supply='learned')
    # composite save has slow payload + fast_chase
    p = tmp_path / 'composite.pt'
    bundle.save(str(p), metadata={'kind': 'test'})
    raw = torch.load(p, map_location='cpu', weights_only=False)
    assert 'fast_chase' in raw and raw['dual_rate_signature']['supply'] == 'learned'
    fast2 = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                           device='cpu', epochs=1, batch_size=2)
    bundle2 = DualRateFleetAgent(slow, fast2, supply='learned')
    bundle2.load(str(p))
    obs = np.zeros((2, 8), dtype=np.float32)
    assert np.array_equal(slow.select_actions(np.zeros((2, 8), dtype=np.float32).flatten(),
                                             deterministic=True)[0],
                          bundle2.slow.select_actions(
                              np.zeros((2, 8), dtype=np.float32).flatten(),
                              deterministic=True)[0])
    a1 = fast.act(obs, deterministic=True)
    a2 = fast2.act(obs, deterministic=True)
    assert np.allclose(a1['v_req_mps'], a2['v_req_mps'])
    assert np.allclose(a1['log_prob'], a2['log_prob'])
    # weights_only strips both optimizers/value_norm counts consistently
    p2 = tmp_path / 'composite_wo.pt'
    bundle.save(str(p2))
    raw2 = torch.load(p2, map_location='cpu', weights_only=False)
    fast3 = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                           device='cpu', epochs=1, batch_size=2,
                           learning_rate=1e-4)
    slow3 = MAPPOAgent(num_drones=2, obs_per_drone=8, act_per_drone=2,
                       device='cpu', critic='per_agent', decision_interval=10,
                       physics_dt=0.1, learning_rate=1e-4, epochs=1, batch_size=2)
    bundle3 = DualRateFleetAgent(slow3, fast3, supply='learned')
    bundle3.load(str(p2), weights_only=True)
    assert np.allclose(fast3.act(obs, deterministic=True)['v_req_mps'],
                       fast.act(obs, deterministic=True)['v_req_mps'])
    # learned wrapper refuses checkpoint without fast_chase (no silent reinit)
    slow_only = tmp_path / 'slow_only.pt'
    slow.save(str(slow_only))
    with pytest.raises(ValueError, match='no fast_chase'):
        bundle2.load(str(slow_only))


def test_rule_supply_has_no_fast_agent_and_missing_fast_errors():
    slow = MAPPOAgent(num_drones=2, obs_per_drone=8, act_per_drone=2,
                      device='cpu', critic='per_agent', decision_interval=10,
                      physics_dt=0.1, epochs=1, batch_size=2)
    bundle = DualRateFleetAgent(slow, None, supply='rule')
    env = _fleet(follower_chase_fast_policy=True,
                 follower_chase_fast_supply='rule')
    try:
        attach_fast_provider(env, bundle, deterministic=True, store=False)
        assert isinstance(env._fast_chase_callback, RuleFastProvider)
    finally:
        env.close()
    env2 = _fleet(follower_chase_fast_policy=True,
                  follower_chase_fast_supply='learned')
    try:
        with pytest.raises(RuntimeError, match='requires a loaded FastChaseAgent'):
            attach_fast_provider(env2, bundle, deterministic=True, store=False)
        with pytest.raises(ValueError, match='conflicts with env'):
            env2.set_fast_chase_provider(RuleFastProvider(env2))
    finally:
        env2.close()


def test_dual_rate_interaction_serial_observe_and_fast_update():
    # Small synthetic bundle: slow agent + fast agent, real small env.
    slow = MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                      device='cpu', critic='per_agent', decision_interval=10,
                      physics_dt=0.1, epochs=1, batch_size=1)
    fast = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                          device='cpu', epochs=1, batch_size=1)
    bundle = DualRateFleetAgent(slow, fast, supply='learned')
    env = _fleet()
    try:
        env.follower_chase_fast_policy = True
        env.follower_chase_fast_supply = 'learned'
        env._fast_chase_callback = None
        inter = DualRateFleetInteraction(bundle, env, num_agents=env.num_agents,
                                         act_dim=env.act_dim, decision_interval=10)
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        env_act, value, aux = inter.act(obs)
        for step in range(10):
            nxt, r_step, term, trunc, info = env.step(env_act)
            done = bool(term or trunc or step == 9)
            inter.observe_raw_step(r_step, done, info)
            obs = nxt
        inter.observe(env._get_obs_decomposed(), env_act, value, obs, 1.0,
                      True, info, aux)
        metrics = inter.end_episode()
        assert 'fast_update' in metrics or 'fast_total_loss' in metrics
        assert fast.training_step >= 1
    finally:
        env.close()


def test_dual_rate_serial_parallel_equivalence_with_injected_actions():
    """Fixed slow+fast action stream gives identical deterministic physical outputs."""
    def run_once():
        env = _fleet(follower_chase_fast_policy=True,
                     follower_chase_fast_supply='rule', max_steps=4)
        try:
            env.reset(options={'speed': 60.0 / 3.6})
            env.set_fast_chase_provider(_fast_provider({'b': 1, 'v_req_mps': 16.0}))
            rows = []
            for _ in range(4):
                o, r, te, tr, info = env.step(np.zeros((env.num_agents, 2),
                                                       dtype=np.float32))
                rows.append((np.asarray(o).copy(), float(r),
                             np.asarray(info['fast_chase_events'][0]['obs']).copy()))
            return rows
        finally:
            env.close()
    a = run_once()
    b = run_once()
    for (oa, ra, fa), (ob, rb, fb) in zip(a, b):
        assert np.array_equal(oa, ob)
        assert ra == rb
        assert np.array_equal(fa, fb)


def test_fast_gae_chain_and_column_isolation():
    agent = _fast_agent(num_followers=2, device='cpu', epochs=1, batch_size=1)
    # two episodes separated by done at t=2; two follower columns
    vals = np.array([[1.0, 10.0], [2.0, 20.0], [3.0, 30.0],
                     [4.0, 40.0], [5.0, 50.0]], dtype=float)
    rew = np.array([1.0, 1.0, 1.0, 1.0, 1.0])
    dones = np.array([0.0, 0.0, 1.0, 0.0, 1.0])
    masks = np.ones_like(vals, dtype=bool)
    raw, ret = agent.compute_gae(rew, vals, dones, masks)
    # GAE resets across done boundary: first chain unaffected by second chain values
    vals2 = vals.copy()
    vals2[3:, :] = 999.0
    raw2, ret2 = agent.compute_gae(rew, vals2, dones, masks)
    assert np.array_equal(raw[:3], raw2[:3])
    norm = agent.normalize_advantages_by_chain(raw, dones, masks)
    norm2 = agent.normalize_advantages_by_chain(raw2, dones, masks)
    assert np.array_equal(norm[:3], norm2[:3])
    # Changing column 1 must not alter column 0 normalization
    raw3 = raw.copy()
    raw3[:, 1] = raw3[:, 1] * 3.0 + 7.0
    norm3 = agent.normalize_advantages_by_chain(raw3, dones, masks)
    assert np.allclose(norm3[:, 0], norm[:, 0])


@pytest.mark.parametrize('n_steps', [1, 9, 10, 11])
def test_dual_rate_tail_window_sample_counts(n_steps):
    slow = MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                      device='cpu', critic='per_agent', decision_interval=10,
                      physics_dt=0.1, epochs=1, batch_size=1000)
    fast = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                          device='cpu', epochs=1, batch_size=1000)
    bundle = DualRateFleetAgent(slow, fast, supply='learned')
    env = TrainFleetEnv({
        'num_trains': 3, 'consist_preset': '10kt_1plus0',
        'grade_profile': 'long_downhill', 'target_speed': 20.0,
        'max_steps': n_steps, 'decompose': 'loco_ed_ab',
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned',
    })
    try:
        inter = DualRateFleetInteraction(bundle, env, num_agents=3,
                                         act_dim=2, decision_interval=10)
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        step = 0
        done = False
        slow_decisions = 0
        fast_raw_steps = 0
        raw_reward = 0.0
        while not done and step < n_steps:
            env_act, value, aux = inter.act(obs)
            slow_decisions += 1
            acc = 0.0
            term = trunc = False
            info = None
            for _ in range(10):
                nxt, r_step, term, trunc, info = env.step(env_act)
                acc += r_step
                raw_reward += r_step
                step += 1
                fast_raw_steps += 1
                _raw_done = bool(term or trunc or step >= n_steps)
                inter.observe_raw_step(r_step, _raw_done, info)
                if term or trunc or step >= n_steps:
                    break
            done = bool(term or trunc or step >= n_steps)
            inter.observe(obs, env_act, value, nxt, acc, done, info, aux)
            obs = nxt
        # slow sample count = 3 * ceil(n/10); fast = 2 * n raw follower samples
        assert slow_decisions == int(math.ceil(n_steps / 10.0))
        assert len(slow.buffer_states) == slow_decisions
        assert len(fast.buffer_states) == n_steps
        assert fast.buffer_states[0].shape == (2, 8)
        assert fast.buffer_dones[-1] is True
        assert np.isclose(sum(slow.buffer_rewards), raw_reward, atol=1e-9)
        assert np.isclose(sum(fast.buffer_rewards), raw_reward, atol=1e-9)
    finally:
        env.close()


def test_dual_rate_weights_payload_roundtrip(tmp_path):
    slow = MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                      device='cpu', critic='per_agent', decision_interval=10,
                      physics_dt=0.1, epochs=1, batch_size=2)
    fast = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                          device='cpu', epochs=1, batch_size=2)
    bundle = DualRateFleetAgent(slow, fast, supply='learned')
    payload = bundle.weights_payload()
    assert 'slow' in payload and 'fast' in payload
    slow2 = MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                       device='cpu', critic='per_agent', decision_interval=10,
                       physics_dt=0.1, epochs=1, batch_size=2)
    fast2 = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                           device='cpu', epochs=1, batch_size=2)
    bundle2 = DualRateFleetAgent(slow2, fast2, supply='learned')
    bundle2.load_weights_payload(payload)
    x = np.zeros((2, 8), dtype=np.float32)
    assert np.allclose(fast.act(x, deterministic=True)['v_req_mps'],
                       fast2.act(x, deterministic=True)['v_req_mps'])
    s = np.zeros((3, 12), dtype=np.float32).flatten()
    assert np.array_equal(slow.select_actions(s, deterministic=True)[0],
                          slow2.select_actions(s, deterministic=True)[0])


def test_fast_independent_rng_streams_and_update_do_not_touch_slow_rng():
    torch.manual_seed(1234)
    np.random.seed(1234)
    random.seed(1234)
    t0 = torch.get_rng_state().clone()
    n0 = np.random.get_state()
    p0 = random.getstate()
    fast = _fast_agent(num_followers=2, device='cpu', epochs=1, batch_size=4,
                          rng_seed=99)
    assert torch.equal(torch.get_rng_state(), t0)
    n1 = np.random.get_state()
    assert np.array_equal(n1[1], n0[1]) and n1[2:] == n0[2:]
    assert random.getstate() == p0
    obs = np.random.RandomState(5).randn(2, FAST_CHASE_OBS_DIM).astype(np.float32)
    out = fast.act(obs, deterministic=False)
    assert torch.equal(torch.get_rng_state(), t0)
    n2 = np.random.get_state()
    assert np.array_equal(n2[1], n0[1]) and n2[2:] == n0[2:]
    assert random.getstate() == p0
    # Reseeding the private fast stream reproduces the same action sample.
    fast.reseed_sampling(77)
    a1 = fast.act(obs, deterministic=False)
    fast.reseed_sampling(77)
    a2 = fast.act(obs, deterministic=False)
    assert np.array_equal(a1['b'], a2['b'])
    assert np.array_equal(a1['z'], a2['z'])
    assert np.array_equal(a1['log_prob'], a2['log_prob'])
    # Fast PPO minibatch shuffling must not touch the global numpy stream.
    for _ in range(4):
        o = np.random.RandomState(11).randn(2, FAST_CHASE_OBS_DIM).astype(np.float32)
        o2 = fast.act(o, deterministic=False)
        fast.store_transition(o, o2['b'], o2['z'], 1.0, o2['log_prob'], False,
                              o2['value'])
    torch_state_before_update = torch.get_rng_state().clone()
    np_state_before_update = np.random.get_state()
    py_state_before_update = random.getstate()
    fast.update()
    assert torch.equal(torch.get_rng_state(), torch_state_before_update)
    n3 = np.random.get_state()
    assert np.array_equal(n3[1], np_state_before_update[1])
    assert random.getstate() == py_state_before_update


def test_fast_log_prob_jacobian_transformed_distribution_and_entropy_error():
    from torch.distributions import Normal, TransformedDistribution
    from torch.distributions.transforms import SigmoidTransform

    agent = _fast_agent(num_followers=2, device='cpu')
    obs = np.zeros((2, FAST_CHASE_OBS_DIM), dtype=np.float32)
    logits, mu, log_std = agent.policy(torch.as_tensor(obs))
    b = np.array([0, 1], dtype=np.int64)
    # Extreme placeholder z for the off switch must not affect its log_prob.
    z = np.array([123.0, 0.35], dtype=np.float32)
    lp_agent, ent_agent = agent.get_log_prob_and_entropy(obs, b, z)
    lp_off_other, _ = agent.get_log_prob_and_entropy(
        obs, b, np.array([-999.0, 0.35], dtype=np.float32))
    assert lp_agent[0] == pytest.approx(lp_off_other[0], abs=0, rel=0)
    # Independent (b,x) density in x = sigmoid(z) space.
    lp_b = -torch.nn.functional.binary_cross_entropy_with_logits(
        logits, torch.tensor([0.0, 1.0]), reduction='none')
    normal = Normal(mu.double(), torch.exp(log_std.double()))
    x = torch.sigmoid(torch.tensor([0.35], dtype=torch.double))
    trans = TransformedDistribution(
        Normal(mu[1].double(), torch.exp(log_std[1].double())),
        [SigmoidTransform()])
    logp_x_transformed = trans.log_prob(x)[0]
    z_for_x = torch.log(x / (1.0 - x))
    logp_x_direct = normal.log_prob(z_for_x)[1] - (
        torch.nn.functional.logsigmoid(z_for_x)
        + torch.nn.functional.logsigmoid(-z_for_x))[0]
    assert float(logp_x_transformed) == pytest.approx(float(logp_x_direct), abs=1e-10)
    expected_on = lp_b[1] + logp_x_transformed
    assert float(lp_agent[1]) == pytest.approx(float(expected_on), rel=1e-5, abs=1e-5)
    assert float(lp_agent[0]) == pytest.approx(float(lp_b[0]), rel=1e-6, abs=1e-6)
    # Jacobian/entropy numerical check against dense-grid integration.
    for logit_v, mu_v, ls_v in [(0.7, 0.2, -0.3), (-1.2, -0.5, -1.0),
                                (1.5, 1.0, 0.3)]:
        eb, hx = agent._entropy_terms(
            torch.tensor([logit_v]), torch.tensor([mu_v]), torch.tensor([ls_v]))
        sigma = math.exp(ls_v)
        zg = np.linspace(mu_v - 9.0 * sigma, mu_v + 9.0 * sigma, 20001)
        pz = np.exp(-0.5 * ((zg - mu_v) / sigma) ** 2) / (
            math.sqrt(2.0 * math.pi) * sigma)
        log_jac = -np.logaddexp(0.0, -zg) - np.logaddexp(0.0, zg)
        hx_num = -np.trapezoid(pz * (np.log(pz + 1e-300) - log_jac), zg)
        assert float(hx) == pytest.approx(float(hx_num), abs=2e-4)
        joint = eb + torch.sigmoid(torch.tensor(logit_v)) * hx
        assert float(joint) == pytest.approx(float(eb) + float(
            torch.sigmoid(torch.tensor(logit_v))) * float(hx), abs=1e-6)
    # Frozen parameters: recomputed log_prob equals stored sample; ratio = 1.
    sample = agent.act(obs, deterministic=False)
    lp_re, _ = agent.get_log_prob_and_entropy(obs, sample['b'], sample['z'])
    assert np.allclose(lp_re, sample['log_prob'], atol=1e-6, rtol=1e-6)
    ratio = np.exp(lp_re - sample['log_prob'])
    assert np.allclose(ratio, 1.0, atol=1e-6, rtol=1e-6)


def test_fast_checkpoint_resume_restores_both_streams_and_weights_only(tmp_path):
    def _make_bundle():
        slow = MAPPOAgent(num_drones=2, obs_per_drone=8, act_per_drone=2,
                          device='cpu', critic='per_agent', decision_interval=10,
                          physics_dt=0.1, learning_rate=1e-4, epochs=1, batch_size=1)
        fast = _fast_agent(num_followers=1, device='cpu', epochs=1,
                              batch_size=1, rng_seed=13)
        return DualRateFleetAgent(slow, fast, 'learned')

    torch.manual_seed(22)
    np.random.seed(22)
    random.seed(22)
    bundle = _make_bundle()
    # Put non-empty optimizer/value_norm state in both slow and fast agents.
    s_obs = np.zeros((2, 8), dtype=np.float32).flatten()
    s_lp = bundle.slow.select_actions(s_obs, deterministic=False)[1]
    for _ in range(2):
        bundle.slow.store_transition(s_obs, np.zeros(4, dtype=np.float32), 1.0,
                                     s_lp, False, np.zeros(2, dtype=np.float32))
    bundle.slow.update()
    for i in range(2):
        o = np.random.RandomState(100 + i).randn(1, FAST_CHASE_OBS_DIM).astype(np.float32)
        out = bundle.fast.act(o, deterministic=False)
        bundle.fast.store_transition(o, out['b'], out['z'], 1.0, out['log_prob'],
                                     False, out['value'])
    bundle.fast.update()
    assert bundle.slow.optimizer.state and bundle.fast.optimizer.state
    assert bundle.fast.value_norm.count > 0
    p = tmp_path / 'dual.pt'
    bundle.save(str(p))
    saved_torch = torch.get_rng_state().clone()
    # Original continuation (after save) is the expected resumed next action.
    slow_next_orig = bundle.slow.select_actions(s_obs, deterministic=False)[0]
    f_obs = np.zeros((1, FAST_CHASE_OBS_DIM), dtype=np.float32)
    fast_next_orig = bundle.fast.act(f_obs, deterministic=False)
    # Load into a fresh pair under a completely different global seed.
    torch.manual_seed(999)
    np.random.seed(999)
    random.seed(999)
    bundle2 = _make_bundle()
    bundle2.load(str(p))
    assert torch.equal(torch.get_rng_state(), saved_torch)
    slow_next_resumed = bundle2.slow.select_actions(s_obs, deterministic=False)[0]
    fast_next_resumed = bundle2.fast.act(f_obs, deterministic=False)
    assert np.array_equal(slow_next_orig, slow_next_resumed)
    assert np.array_equal(fast_next_orig['b'], fast_next_resumed['b'])
    assert np.array_equal(fast_next_orig['z'], fast_next_resumed['z'])
    assert np.array_equal(fast_next_orig['log_prob'], fast_next_resumed['log_prob'])
    assert len(bundle2.fast.optimizer.state) == len(bundle.fast.optimizer.state)
    assert bundle2.fast.value_norm.count == bundle.fast.value_norm.count
    # weights_only must reset both optimizers/value stats and still load weights.
    bundle3 = _make_bundle()
    bundle3.load(str(p), weights_only=True)
    assert not bundle3.slow.optimizer.state
    assert not bundle3.fast.optimizer.state
    assert bundle3.fast.value_norm.count == 0
    # deterministic policy weights are equal after weights_only (value_norm is reset)
    f_det_orig = bundle.fast.act(f_obs, deterministic=True)
    f_det_wo = bundle3.fast.act(f_obs, deterministic=True)
    assert np.allclose(f_det_orig['v_req_mps'], f_det_wo['v_req_mps'])
    assert np.allclose(f_det_orig['log_prob'], f_det_wo['log_prob'])
    with torch.no_grad():
        raw_v1 = bundle.fast.value(torch.as_tensor(f_obs)).item()
        raw_v2 = bundle3.fast.value(torch.as_tensor(f_obs)).item()
    assert raw_v1 == pytest.approx(raw_v2, abs=1e-7)
    # Explicit arm/schema distinction fails closed.
    rule_bundle = DualRateFleetAgent(_make_bundle().slow, None, 'rule')
    with pytest.raises(ValueError, match='supply'):
        rule_bundle.load(str(p))
    rule_path = tmp_path / 'rule.pt'
    rule_bundle.save(str(rule_path))
    with pytest.raises(ValueError, match='supply'):
        _make_bundle().load(str(rule_path))
    bad = torch.load(p, map_location='cpu', weights_only=False)
    bad['fast_chase']['model_signature']['schema'] = 'bad_schema'
    bad_path = tmp_path / 'bad_schema.pt'
    torch.save(bad, bad_path)
    with pytest.raises(ValueError, match='schema'):
        _make_bundle().load(str(bad_path))


def test_fast_bc_time_block_split_endpoints_and_rng_isolation():
    agent = _fast_agent(num_followers=2, device='cpu', epochs=1,
                           batch_size=4, rng_seed=3)
    rng = np.random.RandomState(8)
    obs = rng.randn(100, FAST_CHASE_OBS_DIM).astype(np.float32)
    b = np.array([1 if i % 3 == 0 else 0 for i in range(100)], dtype=np.int64)
    x = np.zeros(100, dtype=np.float64)
    x[b == 1] = 0.7
    x[0] = 1.0  # retained top endpoint
    split = split_fast_chase_time_blocks(obs, b, x, block_steps=20,
                                         train_fraction=0.8)
    assert split['schema'] == 'contiguous_time_blocks_v1'
    assert split['n_blocks'] == 3 and split['split_block'] == 2
    assert split['train']['counts']['steps'] == 40
    assert split['holdout']['counts']['steps'] == 10
    assert split['train']['counts']['rows'] == 80
    assert split['holdout']['counts']['rows'] == 20
    assert split['train']['counts']['top_endpoint'] == 1
    assert split['holdout']['counts']['top_endpoint'] == 0
    assert set(split['train']['row_indices']).isdisjoint(
        set(split['holdout']['row_indices']))
    torch.manual_seed(12)
    np.random.seed(12)
    random.seed(12)
    t_before = torch.get_rng_state().clone()
    n_before = np.random.get_state()
    py_before = random.getstate()
    fit = fit_fast_chase_bc(
        agent, split['train']['obs'], split['train']['b'], split['train']['x'],
        epochs=3, lr=1e-2, seed=4)
    judge_train = fast_chase_bc_judge(
        agent, split['train']['obs'], split['train']['b'], split['train']['x'])
    judge_holdout = fast_chase_bc_judge(
        agent, split['holdout']['obs'], split['holdout']['b'],
        split['holdout']['x'])
    assert np.isfinite(fit['loss']) and fit['top_endpoint_count'] == 1
    assert judge_train['finite'] and judge_train['top_endpoint_count'] == 1
    assert judge_holdout['finite']
    assert torch.equal(torch.get_rng_state(), t_before)
    n_after = np.random.get_state()
    assert np.array_equal(n_after[1], n_before[1])
    assert random.getstate() == py_before
    # Off rows with x=1 are not counted as active trained endpoints.
    loss, parts = fast_chase_bc_loss(
        agent, obs[:4], np.zeros(4, dtype=np.int64), np.ones(4, dtype=np.float64))
    assert torch.isfinite(loss) and parts['all_off_batch']
    assert parts['top_endpoint_count'] == 0 and parts['active_count'] == 0


def test_env_audit_fields_forces_schema_units_and_rule_old_path_parity():
    cfg = {'num_trains': 3, 'consist_preset': '10kt_1plus0',
           'grade_profile': 'long_downhill', 'target_speed': 20.0,
           'max_steps': 4, 'decompose': 'loco_ed_ab', 'record_ed_audit': True}
    old = TrainFleetEnv(dict(cfg))
    fast_env = TrainFleetEnv(dict(
        cfg, follower_chase_fast_policy=True,
        follower_chase_fast_supply='rule'))
    try:
        schema = fast_env.observation_schema
        assert schema['follower_chase_fast_obs_units']['lead_tail_minus_self_head_m'] == 'm'
        assert 'pre_t' in schema['follower_chase_fast_obs_timing']['self_head_position_m']
        assert schema['follower_chase_fast_obs_dtype'] == 'float32'
        for env in (old, fast_env):
            for tr in env.trains:
                tr.dynamics.trace_forces = True
        old.reset(options={'speed': 60.0 / 3.6})
        fast_env.reset(options={'speed': 60.0 / 3.6})
        fast_env.set_fast_chase_provider(RuleFastProvider(fast_env))
        zeros = np.zeros((3, 2), dtype=np.float32)
        for _ in range(4):
            o1, r1, te1, tr1, i1 = old.step(zeros)
            o2, r2, te2, tr2, i2 = fast_env.step(zeros)
            assert np.array_equal(o1, o2)
            assert abs(r1 - r2) < 1e-12
            assert (te1, tr1) == (te2, tr2)
            assert np.array_equal(i1['executed_actions'], i2['executed_actions'])
            ev = i2['fast_chase_events'][0]
            assert ev['controller_baseline_ab'] is not None
            assert ev['actual_tractive_n'] is not None
            assert ev['actual_ed_n'] is not None
            assert ev['actual_air_n'] is not None
            assert ev['actual_coupler_interface_n'] is not None
            assert 'safety_events' in ev
    finally:
        old.close()
        fast_env.close()


def test_fast_off_matches_old_lift_ablation_with_negative_coord_and_protections():
    cfg = {'num_trains': 3, 'consist_preset': '10kt_1plus0',
           'grade_profile': 'long_downhill', 'target_speed': 20.0,
           'max_steps': 3, 'decompose': 'loco_ed_ab',
           'record_ed_audit': True}
    ablate = TrainFleetEnv(dict(cfg, follower_chase_lift_ablation=True))
    fast_env = TrainFleetEnv(dict(
        cfg, follower_chase_fast_policy=True,
        follower_chase_fast_supply='rule'))
    try:
        for env in (ablate, fast_env):
            for ctrl in env.multi_loco_controllers[1:]:
                ctrl.coordination_adj = lambda *a, **k: (0.0, -0.23, 0.0)
        ablate.reset(options={'speed': 60.0 / 3.6})
        fast_env.reset(options={'speed': 60.0 / 3.6})
        fast_env.set_fast_chase_provider(
            _fast_provider({'b': 0, 'v_req_mps': 19.0}))
        zeros = np.zeros((3, 2), dtype=np.float32)
        for _ in range(3):
            o1, r1, te1, tr1, i1 = ablate.step(zeros)
            o2, r2, te2, tr2, i2 = fast_env.step(zeros)
            assert np.array_equal(o1, o2)
            assert r1 == pytest.approx(r2, abs=1e-12)
            assert (te1, tr1) == (te2, tr2)
            assert np.array_equal(i1['executed_actions'], i2['executed_actions'])
            for ev in i2['fast_chase_events']:
                assert ev['b'] == 0
                assert ev['coord_vmin_adj'] == pytest.approx(-0.23)
                assert ev['decoded_v_bound_min'] == pytest.approx(-0.23)
    finally:
        ablate.close()
        fast_env.close()


def test_dual_rate_worker_rollout_matches_serial_fixed_actions_and_imports(tmp_path):
    env_cfg = {
        'num_trains': 3, 'consist_preset': '10kt_1plus0',
        'grade_profile': 'long_downhill', 'target_speed': 20.0,
        'max_steps': 5, 'decompose': 'loco_ed_ab',
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned',
        'record_ed_audit': True,
    }

    def _bundle():
        slow = MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                          device='cpu', critic='per_agent', decision_interval=10,
                          physics_dt=0.1, epochs=1, batch_size=1)
        fast = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                              device='cpu', epochs=1, batch_size=1, rng_seed=5)
        return DualRateFleetAgent(slow, fast, 'learned')

    worker_bundle = _bundle()
    payload = worker_bundle.weights_payload()
    cfg = ExperimentConfig(seed=2, decision_interval=10)
    env = TrainFleetEnv(env_cfg)
    # Worker-equivalent setup: inter.act is overridden only to inject a fixed
    # slow action stream; fast actions still use the real provider callback.
    fixed_slow = np.zeros((3, 2), dtype=np.float32)
    inter = DualRateFleetInteraction(worker_bundle, env, num_agents=3, act_dim=2,
                                     decision_interval=10)
    inter.act = lambda obs: (fixed_slow, np.zeros(3, dtype=np.float32),
                             (np.zeros((3, 12), dtype=np.float32),
                              np.zeros((3, 2), dtype=np.float32),
                              np.zeros(3, dtype=np.float32)))
    old_w = dict(parallel_rollout._W)
    try:
        parallel_rollout._W.clear()
        parallel_rollout._W.update(env=env, agent=worker_bundle, inter=inter,
                                   cfg=cfg)
        init_mps = 60.0 / 3.6
        res = parallel_rollout._rollout_once(
            payload, init_mps, 5, 123)
        fast_buf = res['fast_buffer']
        assert len(fast_buf) == 5 and len(res['transitions']) == 1
        trans = res['transitions'][0]
        assert trans[4] is True  # slow done on truncated tail
        assert len(fast_buf) == 5 and fast_buf[-1][5] is True
    finally:
        parallel_rollout._W.clear()
        parallel_rollout._W.update(old_w)
        env.close()

    # Serial env with the same fixed actions and same independent fast seed.
    env2 = TrainFleetEnv(dict(env_cfg))
    bundle2 = _bundle()
    bundle2.load_weights_payload(payload)
    inter2 = DualRateFleetInteraction(bundle2, env2, num_agents=3, act_dim=2,
                                      decision_interval=10)
    try:
        inter2.act = lambda obs: (fixed_slow, np.zeros(3, dtype=np.float32),
                                  (np.zeros((3, 12), dtype=np.float32),
                                   np.zeros((3, 2), dtype=np.float32),
                                   np.zeros(3, dtype=np.float32)))
        torch.manual_seed(123)
        np.random.seed(123)
        random.seed(123)
        bundle2.reseed_fast_sampling((123 + 104729) % (2 ** 31 - 1))
        env2.max_steps = 5
        obs, _ = env2.reset(options={'speed': 60.0 / 3.6})
        serial_buf = []
        acc = 0.0
        for i in range(5):
            nxt, r_step, term, trunc, info = env2.step(fixed_slow)
            acc += r_step
            done = bool(term or trunc or i == 4)
            inter2.observe_raw_step(r_step, done, info)
            if done:
                break
        serial_buf = bundle2.export_fast_buffer()
        assert len(serial_buf) == len(fast_buf)
        for a, b in zip(fast_buf, serial_buf):
            assert np.array_equal(a[0], b[0])
            assert np.array_equal(a[1], b[1])
            assert np.allclose(a[2], b[2])
            assert a[3] == pytest.approx(b[3], abs=1e-9)
            assert np.allclose(a[4], b[4], atol=1e-6, rtol=1e-6)
            assert a[5] == b[5]
            assert np.allclose(a[6], b[6], atol=1e-6)
            assert np.array_equal(a[7], b[7])
        # importing worker fast buffer into a parent bundle supports PPO update
        parent = _bundle()
        parent.load_weights_payload(payload)
        parent.import_fast_buffer(fast_buf)
        assert len(parent.fast.buffer_states) == 5
        metrics = parent.fast.update()
        assert np.isfinite(metrics['total_loss'])
        assert parent.fast.training_step == 1
    finally:
        env2.close()


def test_fast_ppo_all_off_placeholder_invariance_and_masks():
    def _run(placeholder_z):
        agent = _fast_agent(num_followers=2, device='cpu', epochs=1,
                               batch_size=2, rng_seed=21)
        obs = np.zeros((2, FAST_CHASE_OBS_DIM), dtype=np.float32)
        b = np.array([0, 0], dtype=np.int64)
        lp, _ent = agent.get_log_prob_and_entropy(
            obs, b, np.array([placeholder_z, -placeholder_z], dtype=np.float32))
        # switch-only log_prob must not depend on placeholder z
        lp_ref, _ = agent.get_log_prob_and_entropy(
            obs, b, np.zeros(2, dtype=np.float32))
        assert np.array_equal(lp, lp_ref)
        for i in range(3):
            z = np.array([placeholder_z + i, -placeholder_z - i], dtype=np.float32)
            agent.store_transition(
                obs, b, z, 1.0, lp, False, np.zeros(2, dtype=np.float32),
                masks=np.array([True, i % 2 == 0]))
        m = agent.update()
        return agent, m

    a1, m1 = _run(0.25)
    a2, m2 = _run(7.5)
    assert np.isfinite(m1['total_loss']) and np.isfinite(m2['total_loss'])
    assert m1['total_loss'] == pytest.approx(m2['total_loss'], abs=1e-6)
    assert m1['fast_switch_rate'] == 0.0
    for p1, p2 in zip(a1.policy.parameters(), a2.policy.parameters()):
        assert torch.allclose(p1, p2, atol=1e-7)


def test_learned_fast_event_log_prob_is_action_density_not_safety_output():
    slow = MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                      device='cpu', critic='per_agent', decision_interval=10,
                      physics_dt=0.1, epochs=1, batch_size=1)
    fast = _fast_agent(num_followers=2, v_min=11.111, v_max=20.8333,
                          device='cpu', epochs=1, batch_size=1, rng_seed=7)
    bundle = DualRateFleetAgent(slow, fast, 'learned')
    env = _fleet(follower_chase_fast_policy=True,
                 follower_chase_fast_supply='learned', max_steps=2)
    try:
        env.set_fast_chase_provider(LearnedFastProvider(fast, env,
                                                        deterministic=False,
                                                        store=False))
        env.reset(options={'speed': 60.0 / 3.6})
        _o, _r, _te, _tr, info = env.step(np.zeros((env.num_agents, 2),
                                                   dtype=np.float32))
        for ev in info['fast_chase_events']:
            assert ev['log_prob'] is not None
            assert ev['actual_loco_ed'] is not None
            assert ev['env_final_ed'] is not None
            lp_re, _ = fast.get_log_prob_and_entropy(
                np.asarray(ev['obs'], dtype=np.float32),
                np.asarray([ev['b']], dtype=np.int64),
                np.asarray([ev['z']], dtype=np.float32))
            assert ev['log_prob'] == pytest.approx(float(lp_re[0]), abs=1e-5)
    finally:
        env.close()


def test_fast_observation_column_order_causality_and_reversible_transform():
    env = _fleet(follower_chase_fast_policy=True,
                 follower_chase_fast_supply='rule', max_steps=2)
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        pre_pos = [float(tr.dynamics.pos[0]) for tr in env.trains]
        pre_vel = [float(tr.dynamics.vel[0]) for tr in env.trains]
        pre_cyclic = [bool(c._cyclic_braking)
                      for c in env.multi_loco_controllers]
        env.set_fast_chase_provider(
            _fast_provider({'b': 1, 'v_req_mps': 16.0}))
        _o, _r, _te, _tr, info = env.step(np.zeros((env.num_agents, 2),
                                                   dtype=np.float32))
        ev_mid, ev_tail = info['fast_chase_events']
        assert (ev_mid['ti'], ev_tail['ti']) == (1, 2)
        assert ev_mid['column'] == 'middle' and ev_tail['column'] == 'tail'
        md, td = ev_mid['obs_detail'], ev_tail['obs_detail']
        # middle: own pre-t state; preceding leader post-t state.
        assert md['self_head_position_m'] == pytest.approx(pre_pos[1], abs=1e-9)
        assert md['self_head_speed_mps'] == pytest.approx(pre_vel[1], abs=1e-9)
        assert md['lead_tail_position_m'] == pytest.approx(
            float(env.trains[0].dynamics.pos[-1]), abs=1e-9)
        assert md['lead_head_speed_mps'] == pytest.approx(
            float(env.trains[0].dynamics.vel[0]), abs=1e-9)
        assert md['cyclic_before_bool'] == pre_cyclic[1]
        assert md['follower_role_is_tail'] is False
        # tail: own pre-t state; middle post-t state (advanced earlier this step).
        assert td['self_head_position_m'] == pytest.approx(pre_pos[2], abs=1e-9)
        assert td['self_head_speed_mps'] == pytest.approx(pre_vel[2], abs=1e-9)
        assert td['lead_tail_position_m'] == pytest.approx(
            float(env.trains[1].dynamics.pos[-1]), abs=1e-9)
        assert td['lead_head_speed_mps'] == pytest.approx(
            float(env.trains[1].dynamics.vel[0]), abs=1e-9)
        assert td['cyclic_before_bool'] == pre_cyclic[2]
        assert td['follower_role_is_tail'] is True
        for ev in (ev_mid, ev_tail):
            d = ev['obs_detail']
            assert d['timestamp'] == 'lead post-step t / self pre-step t'
            assert d['lead_tail_minus_self_head_m'] == pytest.approx(
                d['lead_tail_position_m'] - d['self_head_position_m'], abs=1e-9)
            obs = np.asarray(ev['obs'], dtype=np.float32)
            recovered = float(obs[1]) + float(obs[0])
            assert recovered == pytest.approx(d['lead_tail_position_m'], abs=0.02)
            # The target is formed at control time from the same ETCS-safe gap.
            assert d['target_valid_bool'] is True
            d_safe = env.etcs_curve.braking_distance(
                d['self_head_speed_mps'], d['self_head_position_m'],
                EbdTarget(position_m=d['lead_tail_position_m'],
                          speed_mps=d['lead_head_speed_mps'], kind='gap'))
            assert d['target_effective_gap_m'] == pytest.approx(
                1.1 * float(d_safe), abs=1e-9)
    finally:
        env.close()


def test_future_perturbation_does_not_change_current_middle_fast_observation():
    def _run(perturb_tail):
        env = _fleet(follower_chase_fast_policy=True,
                     follower_chase_fast_supply='rule', max_steps=2)
        try:
            env.reset(options={'speed': 60.0 / 3.6})
            env.set_fast_chase_provider(
                _fast_provider({'b': 1, 'v_req_mps': 16.0}))
            if perturb_tail:
                # Unadvanced trailing train position is future information for
                # the middle column's control time and must not enter its obs.
                # (Leader speed accommodation uses tail *speed* at pre-t; that
                # speed is an allowed leader-controller input, not a direct
                # fast-observation field.)
                env.trains[2].dynamics.pos[:] += 17.0
                env._train_heads[2] += 17.0
            _o, _r, _te, _tr, info = env.step(
                np.zeros((env.num_agents, 2), dtype=np.float32))
            return info['fast_chase_events'][0]
        finally:
            env.close()

    a = _run(False)
    b = _run(True)
    assert np.array_equal(np.asarray(a['obs']), np.asarray(b['obs']))
    assert a['obs_detail'] == b['obs_detail']
    assert a['b'] == b['b'] and a['v_req_mps'] == b['v_req_mps']


def test_expert_label_float64_precision_and_archive_style_no_cast_before_subtract():
    # float32 casting of positions before subtraction yields exactly 25.0
    # (not >25); float64 relative subtraction yields 25.0001 => b=1.
    detail = {'lead_tail_position_m': 4425.0001,
              'self_head_position_m': 4300.0,
              'target_effective_gap_m': 100.0,
              'lead_head_speed_mps': 15.0,
              'target_valid_bool': True}
    lab = expert_label_from_detail(detail, 11.111, 20.8333)
    assert lab['b'] == 1
    assert lab['gap_err_m'] == pytest.approx(25.0001, abs=1e-9)
    naive = ((np.float32(detail['lead_tail_position_m'])
              - np.float32(detail['self_head_position_m'])).astype(np.float64)
             - np.float32(detail['target_effective_gap_m']))
    assert not (naive > 25.0)
    # Relative delta detail and absolute positions give identical labels.
    detail2 = dict(detail)
    detail2.pop('lead_tail_position_m'); detail2.pop('self_head_position_m')
    detail2['lead_tail_minus_self_head_m'] = (
        detail['lead_tail_position_m'] - detail['self_head_position_m'])
    assert expert_label_from_detail(detail2, 11.111, 20.8333) == lab
