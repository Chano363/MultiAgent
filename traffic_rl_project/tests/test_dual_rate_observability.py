"""Observation patch + fast/slow entropy decoupling tests (2026-12-25).

Pins the T26 follow-up requirements:
- independent ``algo_params.fast_entropy_coef`` (fallback to ``entropy_coef``);
- fast per-episode observation fields, reward norm fields and training-limit
  violation context (incl. same-state deterministic actions);
- fixed-sample invariance: observation logging does not change RNG streams or
  the training trajectory/weights.
"""
import copy
import csv
import json
import random

import numpy as np
import pytest
import torch

from src.algorithms.fast_chase_agent import FAST_CHASE_OBS_DIM, FastChaseAgent
from src.algorithms.mappo_agent import MAPPOAgent
from src.environments.train_fleet_env import TrainFleetEnv
from src.trainer import parallel_rollout
from src.trainer.config_schema import ExperimentConfig
from src.trainer.dual_rate import (
    DualRateFleetAgent, DualRateFleetInteraction, LearnedFastProvider,
)
from src.trainer.logger import TrainingLogger
from src.trainer.registry import _build_agents
from src.trainer.specs.fast_chase_spec import (
    compute_fast_chase_input_standardization,
)

_FAST_TRAIN_OBS = np.array([
    [100.0, 5000.0, 15.0, 14.0, 100.0, 1.0, 0.0, 0.0],
    [120.0, 5200.0, 17.0, 15.0, 110.0, 1.0, 1.0, 1.0],
    [90.0, 4800.0, 13.0, 12.0, 90.0, 0.0, 0.0, 1.0],
    [110.0, 5100.0, 16.0, 16.0, 105.0, 1.0, 1.0, 0.0],
], dtype=np.float32)


def _fast_agent(**kwargs):
    agent = FastChaseAgent(**kwargs)
    agent.bind_input_standardization(
        compute_fast_chase_input_standardization(_FAST_TRAIN_OBS))
    return agent


def _env_cfg(**overrides):
    cfg = {
        'num_trains': 3,
        'consist_preset': '10kt_1plus0',
        'grade_profile': 'long_downhill',
        'target_speed': 20.0,
        'max_steps': 12,
        'decompose': 'loco_ed_ab',
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned',
        'record_ed_audit': True,
    }
    cfg.update(overrides)
    return cfg


def _run_cfg(env_cfg, algo_params, seed=2):
    return ExperimentConfig(
        env_type='fleet', algorithm='mappo', action='continuous',
        interaction='mappo_fleet', num_trains=3, decision_interval=10,
        env_cfg=env_cfg, algo_params=algo_params, seed=seed,
    )


def _bundle(seed=17, epochs=1, batch_size=1, entropy_coef=0.005, **kwargs):
    slow = MAPPOAgent(
        num_drones=3, obs_per_drone=12, act_per_drone=2, device='cpu',
        critic='per_agent', decision_interval=10, physics_dt=0.1,
        learning_rate=1e-4, epochs=epochs, batch_size=batch_size,
        entropy_coef=entropy_coef,
    )
    fast = _fast_agent(
        num_followers=2, v_min=11.111, v_max=20.8333, device='cpu',
        epochs=epochs, batch_size=batch_size, rng_seed=seed,
        entropy_coef=entropy_coef, **kwargs)
    return DualRateFleetAgent(slow, fast, supply='learned')


def _rng_snapshot(bundle=None):
    snap = {
        'torch': torch.get_rng_state().clone(),
        'np': np.random.get_state(),
        'py': random.getstate(),
    }
    if bundle is not None and getattr(bundle, 'fast', None) is not None:
        snap['fast_rng'] = bundle.fast._rng.get_state().clone()
        snap['fast_np'] = copy.deepcopy(bundle.fast._np_rng.get_state())
    return snap


def _assert_rng_equal(a, b):
    assert torch.equal(a['torch'], b['torch'])
    assert np.array_equal(a['np'][1], b['np'][1])
    assert a['np'][2:] == b['np'][2:]
    assert a['py'] == b['py']
    if 'fast_rng' in a:
        assert torch.equal(a['fast_rng'], b['fast_rng'])
        assert np.array_equal(a['fast_np'][1], b['fast_np'][1])
        assert a['fast_np'][2:] == b['fast_np'][2:]


def test_fast_entropy_coef_decouples_defaults_and_validation():
    env_cfg = _env_cfg()
    env = TrainFleetEnv(env_cfg)
    try:
        # Missing key: fast falls back to slow entropy_coef (zero regression).
        torch.manual_seed(11)
        np.random.seed(11)
        random.seed(11)
        base = _build_agents(env, _run_cfg(env_cfg, {
            'critic': 'per_agent', 'learning_rate': 2e-4,
            'fast_learning_rate': 1e-5, 'entropy_coef': 0.005,
            'epochs': 1, 'batch_size': 1,
        }), 'cpu')
        assert base.slow.entropy_coef == pytest.approx(0.005)
        assert base.fast.entropy_coef == pytest.approx(0.005)

        # Explicit fast_entropy_coef changes ONLY the fast agent's coefficient.
        torch.manual_seed(11)
        np.random.seed(11)
        random.seed(11)
        split = _build_agents(env, _run_cfg(env_cfg, {
            'critic': 'per_agent', 'learning_rate': 2e-4,
            'fast_learning_rate': 1e-5, 'entropy_coef': 0.005,
            'fast_entropy_coef': 0.0, 'epochs': 1, 'batch_size': 1,
        }), 'cpu')
        assert split.slow.entropy_coef == pytest.approx(0.005)
        assert split.fast.entropy_coef == pytest.approx(0.0)

        # Explicit fast-only coefficient does not leak into the slow agent.
        torch.manual_seed(11)
        np.random.seed(11)
        random.seed(11)
        other = _build_agents(env, _run_cfg(env_cfg, {
            'critic': 'per_agent', 'learning_rate': 2e-4,
            'fast_learning_rate': 1e-5, 'entropy_coef': 0.005,
            'fast_entropy_coef': 0.02, 'epochs': 1, 'batch_size': 1,
        }), 'cpu')
        assert other.slow.entropy_coef == pytest.approx(0.005)
        assert other.fast.entropy_coef == pytest.approx(0.02)

        for bad in (-0.1, float('nan'), float('inf'), '0.01', True):
            with pytest.raises(ValueError, match='fast_entropy_coef'):
                _build_agents(env, _run_cfg(env_cfg, {
                    'critic': 'per_agent', 'learning_rate': 2e-4,
                    'entropy_coef': 0.005, 'fast_entropy_coef': bad,
                    'epochs': 1, 'batch_size': 1,
                }), 'cpu')
    finally:
        env.close()


def test_fast_entropy_coef_construction_and_sampling_rng_neutral():
    env_cfg = _env_cfg()
    env = TrainFleetEnv(env_cfg)
    try:
        def build(extra):
            torch.manual_seed(123)
            np.random.seed(123)
            random.seed(123)
            ap = {'critic': 'per_agent', 'learning_rate': 2e-4,
                  'fast_learning_rate': 1e-5, 'entropy_coef': 0.005,
                  'epochs': 1, 'batch_size': 1}
            ap.update(extra)
            return _build_agents(env, _run_cfg(env_cfg, ap), 'cpu')

        fallback = build({})
        explicit = build({'fast_entropy_coef': 0.005})
        zero = build({'fast_entropy_coef': 0.0})
        # Initial weights and RNG streams are identical regardless of fast entropy.
        for other in (explicit, zero):
            for key, val in fallback.slow.policy.state_dict().items():
                assert torch.equal(
                    val, other.slow.policy.state_dict()[key])
            for key, val in fallback.fast.policy.state_dict().items():
                assert torch.equal(
                    val, other.fast.policy.state_dict()[key])
        obs = np.zeros((2, FAST_CHASE_OBS_DIM), dtype=np.float32)
        std_meta = compute_fast_chase_input_standardization(_FAST_TRAIN_OBS)
        for other in (fallback, explicit, zero):
            other.fast.policy.set_input_standardization(std_meta)
        torch.manual_seed(999)
        np.random.seed(999)
        random.seed(999)
        rng_before = _rng_snapshot(fallback)
        a = fallback.fast.act(obs, deterministic=False)
        b = explicit.fast.act(obs, deterministic=False)
        c = zero.fast.act(obs, deterministic=False)
        for out in (a, b, c):
            assert np.array_equal(a['b'], out['b'])
            assert np.array_equal(a['z'], out['z'])
            assert np.array_equal(a['log_prob'], out['log_prob'])
            assert np.array_equal(a['log_std'], out['log_std'])
            assert np.array_equal(a['noise_std'], out['noise_std'])
        # Only the fast private sampling stream advanced; slow/global streams did not.
        assert torch.equal(torch.get_rng_state(), rng_before['torch'])
        assert np.array_equal(np.random.get_state()[1], rng_before['np'][1])
        assert random.getstate() == rng_before['py']
    finally:
        env.close()


def test_fast_update_true_objective_and_zero_stats():
    obs = np.random.RandomState(5).randn(2, FAST_CHASE_OBS_DIM).astype(np.float32)
    agents = {}
    snaps = {}
    for name, coef in (('with_ent', 0.005), ('no_ent', 0.0)):
        agent = _fast_agent(num_followers=2, device='cpu', epochs=1,
                            batch_size=2, rng_seed=77, entropy_coef=coef,
                            value_coef=0.5)
        for step in range(4):
            o = obs + 0.01 * step
            out = agent.act(o, deterministic=False)
            agent.store_transition(o, out['b'], out['z'], 1.0 + 0.1 * step,
                                   out['log_prob'], bool(step == 3), out['value'])
        snaps[name] = _rng_snapshot()
        agents[name] = agent
    m_ent = agents['with_ent'].update()
    m_no = agents['no_ent'].update()
    for m, coef in ((m_ent, 0.005), (m_no, 0.0)):
        assert m['optimizer_steps'] >= 1
        assert m['update_applied'] == 1.0
        assert np.isfinite(m['true_objective'])
        expected = (m['policy_loss'] + 0.5 * m['value_loss']
                    - coef * m['entropy'])
        assert m['true_objective'] == pytest.approx(expected, rel=1e-5, abs=1e-6)
        assert m['total_loss'] == pytest.approx(
            m['policy_loss'] + m['value_loss'], rel=1e-5, abs=1e-6)
    # Both private fast shuffle streams advanced identically; global untouched.
    assert torch.equal(torch.get_rng_state(), snaps['with_ent']['torch'])
    assert np.array_equal(agents['with_ent']._np_rng.get_state()[1],
                          agents['no_ent']._np_rng.get_state()[1])
    # Entropy coefficient changes the gradient/weights, not sampling.
    fast_w_ent = agents['with_ent'].policy.state_dict()
    fast_w_no = agents['no_ent'].policy.state_dict()
    assert any(not torch.equal(fast_w_ent[k], fast_w_no[k])
               for k in fast_w_ent)
    zero = agents['with_ent']._zero_stats()
    for key in ('true_objective', 'optimizer_steps', 'update_applied',
                'approx_kl_mean', 'fast_switch_rate', 'fast_active_fraction'):
        assert key in zero and zero[key] == 0.0


def _make_interaction(env):
    bundle = _bundle()
    inter = DualRateFleetInteraction(
        bundle, env, num_agents=env.num_agents, act_dim=env.act_dim,
        decision_interval=10)
    return bundle, inter


def test_interaction_emits_fast_observation_metrics():
    env = TrainFleetEnv(_env_cfg(max_steps=10))
    try:
        _bundle_obj, inter = _make_interaction(env)
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        inter.set_log_context(episode=3, trajectory_index=1)
        env_act, value, aux = inter.act(obs)
        ep_r = 0.0
        for step in range(10):
            nxt, r_step, term, trunc, info = env.step(env_act)
            done = bool(term or trunc or step == 9)
            inter.observe_raw_step(r_step, done, info)
            ep_r += r_step
            obs = nxt
        inter.observe(None, env_act, value, obs, ep_r, True, info, aux)
        metrics = inter.end_episode()
        assert metrics['fast_rollout_decisions'] == 20
        assert metrics['fast_expected_decisions'] == 20
        assert metrics['fast_valid_decision_fraction'] == pytest.approx(1.0)
        assert metrics['fast_learned_decisions'] == 20
        assert metrics['fast_noise_std_mean'] > 0.0
        assert np.isfinite(metrics['fast_noise_std_std'])
        assert np.isfinite(metrics['fast_log_std_mean'])
        assert np.isfinite(metrics['fast_sample_entropy_mean'])
        assert 0.0 <= metrics['fast_switch_rate_rollout'] <= 1.0
        assert metrics['fast_update_applied'] == 1.0
        assert metrics['fast_optimizer_steps'] >= 1.0
        assert metrics['fast_training_step'] == 1
        assert np.isfinite(metrics['fast_true_objective'])
        assert np.isfinite(metrics['fast_approx_kl_mean'])
        assert metrics['fast_active_fraction'] == pytest.approx(1.0)
        assert isinstance(metrics['limit_events'], list)
    finally:
        env.close()


def test_limit_violation_event_contains_actions_deterministic_and_noise():
    env = TrainFleetEnv(_env_cfg(max_steps=4))
    try:
        _bundle_obj, inter = _make_interaction(env)
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        inter.set_log_context(episode=5, trajectory_index=2)
        env_act, value, aux = inter.act(obs)
        nxt, r_step, term, trunc, info = env.step(env_act)
        rng_before = _rng_snapshot()
        bad_info = dict(info)
        bad_info['step_coupler_peak_n'] = 1.6e6
        bad_info['head_position_m'] = 1234.5
        inter.observe_raw_step(r_step, False, bad_info)
        _assert_rng_equal(rng_before, _rng_snapshot())
        events = inter.export_observation_stats()['limit_events']
        assert len(events) == 1
        ev = events[0]
        assert ev['schema'] == 'training_limit_violation_v1'
        assert ev['episode'] == 5 and ev['trajectory_index'] == 2
        assert ev['threshold_kN'] == pytest.approx(1500.0)
        assert ev['peak_kN'] == pytest.approx(1600.0)
        assert ev['raw_step_index'] == 0 and ev['time_s'] > 0.0
        assert ev['head_position_m'] == pytest.approx(1234.5)
        assert ev['slow_sampled_action'] is not None
        assert ev['slow_deterministic_action'] is not None
        assert 'action' in ev['slow_deterministic_action']
        assert len(ev['fast_events']) == 2
        for fe in ev['fast_events']:
            assert fe['sampled']['b'] in (0, 1)
            assert fe['sampled']['switch_state'] in ('on', 'off')
            assert np.isfinite(fe['sampled']['v_req_mps'])
            assert np.isfinite(fe['sampled']['noise_std'])
            assert np.isfinite(fe['sampled']['log_std'])
            assert np.isfinite(fe['sampled']['entropy'])
            assert fe['deterministic'] is not None
            assert fe['deterministic']['b'] in (0, 1)
            assert np.isfinite(fe['deterministic']['v_req_mps'])
            assert fe['deterministic']['noise_std'] == pytest.approx(
                np.exp(fe['deterministic']['log_std']), rel=1e-5)
        # Same/lower peak does not add another event; a new record high does.
        inter._record_observation(bad_info)
        assert len(inter.export_observation_stats()['limit_events']) == 1
        higher = dict(bad_info)
        higher['step_coupler_peak_n'] = 1.7e6
        inter._record_observation(higher)
        evs = inter.export_observation_stats()['limit_events']
        assert len(evs) == 2 and evs[-1]['peak_kN'] == pytest.approx(1700.0)
    finally:
        env.close()


def test_observation_logger_new_files_and_default_disabled(tmp_path):
    log = TrainingLogger(
        log_dir=str(tmp_path / 'on'), figures_dir=str(tmp_path / 'on'),
        checkpoint_dir=str(tmp_path / 'on'), tag='ut', seed=0,
        total_episodes=1, tb=False, save_fn=None,
        fast_policy_log=True, reward_norm_log=True, limit_violation_log=True)
    metrics = {
        'fast_rollout_decisions': 8, 'fast_expected_decisions': 8,
        'fast_valid_decision_fraction': 1.0, 'fast_learned_decisions': 8,
        'fast_rule_decisions': 0, 'fast_switch_rate_rollout': 0.375,
        'fast_noise_std_mean': 0.5, 'fast_noise_std_std': 0.01,
        'fast_log_std_mean': -0.693, 'fast_log_std_std': 0.02,
        'fast_sample_entropy_mean': 1.1, 'fast_sample_entropy_std': 0.03,
        'fast_update_entropy': 1.2, 'fast_approx_kl': 0.01,
        'fast_approx_kl_mean': 0.011, 'fast_optimizer_steps': 4.0,
        'fast_update_applied': 1.0, 'fast_training_step': 1,
        'fast_policy_loss': 0.2, 'fast_value_loss': 0.3,
        'fast_total_loss': 0.5, 'fast_true_objective': 0.35,
        'fast_grad_norm': 0.4, 'fast_value_norm_mean': 10.0,
        'fast_value_norm_std': 2.0, 'fast_switch_rate_update': 0.375,
        'fast_active_fraction': 1.0,
    }
    log.log_fast_policy(ep=1, metrics=metrics)
    terms = {
        'speed_band': 10.0, 'rel_anchor': 4.0, 'speed_over': -2.0,
        'gap_eff': -100.0, 'gap_danger': -20.0, 'gap_spread': -5.0,
        'coupler_peak': -30.0, 'coupler_over': -10.0,
        'ab_cost': -3.0, 'ed_cost': -7.0,
        'notch_smooth': -1.0, 'pressure_gradient': -2.0, 'speed_under': -4.0,
    }
    log.log_reward_terms_norm(ep=1, terms=terms, steps=10, distance_m=2000.0)
    log.log_limit_violations(ep=1, events=[{'peak_kN': 1600.0}])
    log.close()

    fast_rows = list(csv.DictReader(open(
        tmp_path / 'on' / 'train_fast_policy_ut.csv', encoding='utf-8')))
    assert len(fast_rows) == 1
    assert float(fast_rows[0]['fast_true_objective']) == pytest.approx(0.35)
    assert float(fast_rows[0]['fast_noise_std_mean']) == pytest.approx(0.5)
    norm_rows = list(csv.DictReader(open(
        tmp_path / 'on' / 'train_reward_terms_norm_ut.csv', encoding='utf-8')))
    assert len(norm_rows) == 1
    row = norm_rows[0]
    assert float(row['gap_terms_sum']) == pytest.approx(-125.0)
    assert float(row['coupler_terms_sum']) == pytest.approx(-40.0)
    assert float(row['total_sum']) == pytest.approx(-170.0)
    assert float(row['gap_terms_per_step']) == pytest.approx(-12.5)
    assert float(row['gap_terms_per_km']) == pytest.approx(-62.5)
    assert float(row['coupler_terms_per_km']) == pytest.approx(-20.0)
    assert float(row['gap_eff_per_step']) == pytest.approx(-10.0)
    lines = (tmp_path / 'on' / 'train_limit_violations_ut.jsonl').read_text(
        encoding='utf-8').strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])['episode'] == 1

    off = TrainingLogger(
        log_dir=str(tmp_path / 'off'), figures_dir=str(tmp_path / 'off'),
        checkpoint_dir=str(tmp_path / 'off'), tag='ut', seed=0,
        total_episodes=1, tb=False, save_fn=None)
    off.log_fast_policy(ep=1, metrics=metrics)
    off.log_reward_terms_norm(ep=1, terms=terms, steps=10, distance_m=2000.0)
    off.log_limit_violations(ep=1, events=[{'peak_kN': 1600.0}])
    off.close()
    for name in ('train_fast_policy_ut.csv', 'train_reward_terms_norm_ut.csv',
                 'train_limit_violations_ut.jsonl'):
        assert not (tmp_path / 'off' / name).exists()


def test_observation_logging_invariance_fixed_sample(tmp_path):
    def run(enable_obs):
        torch.manual_seed(2026)
        np.random.seed(2026)
        random.seed(2026)
        env = TrainFleetEnv(_env_cfg(max_steps=10))
        try:
            bundle = _bundle(seed=17)
            inter = DualRateFleetInteraction(
                bundle, env, num_agents=env.num_agents, act_dim=env.act_dim,
                decision_interval=10)
            inter.set_log_context(episode=1, trajectory_index=0)
            if not enable_obs:
                inter._record_observation = lambda info: None
            else:
                # Force the training-limit branch so deterministic comparisons
                # are executed; they must not consume/advance any RNG stream.
                inter._training_limit_n = -1e-9
                inter._traj_peak_force_n = -1.0
            obs, _ = env.reset(options={'speed': 60.0 / 3.6})
            env_act, value, aux = inter.act(obs)
            traj = []
            ep_r = 0.0
            for step in range(10):
                nxt, r_step, term, trunc, info = env.step(env_act)
                done = bool(term or trunc or step == 9)
                inter.observe_raw_step(r_step, done, info)
                traj.append((np.asarray(obs).copy(), np.asarray(env_act).copy(),
                             float(r_step), np.asarray(nxt).copy()))
                ep_r += r_step
                obs = nxt
            inter.observe(None, env_act, value, obs, ep_r, True, info, aux)
            metrics = inter.end_episode()
            if enable_obs:
                log = TrainingLogger(
                    log_dir=str(tmp_path / 'active'),
                    figures_dir=str(tmp_path / 'active'),
                    checkpoint_dir=str(tmp_path / 'active'), tag='ut', seed=0,
                    total_episodes=1, tb=False, save_fn=None,
                    fast_policy_log=True, reward_norm_log=True,
                    limit_violation_log=True)
                log.log_fast_policy(ep=1, metrics=metrics)
                log.log_reward_terms_norm(ep=1, terms={'gap_eff': -1.0},
                                          steps=10, distance_m=100.0)
                log.log_limit_violations(ep=1, events=metrics.get('limit_events'))
                log.close()
                assert metrics.get('limit_events')
            return {
                'traj': traj,
                'slow_policy': {k: v.detach().clone() for k, v in
                                bundle.slow.policy.state_dict().items()},
                'slow_value': {k: v.detach().clone() for k, v in
                               bundle.slow.value.state_dict().items()},
                'fast_policy': {k: v.detach().clone() for k, v in
                                bundle.fast.policy.state_dict().items()},
                'fast_value': {k: v.detach().clone() for k, v in
                               bundle.fast.value.state_dict().items()},
                'slow_step': bundle.slow.training_step,
                'fast_step': bundle.fast.training_step,
                'rng': _rng_snapshot(bundle),
            }
        finally:
            env.close()

    a = run(True)
    b = run(False)
    assert a['slow_step'] == b['slow_step'] == 1
    assert a['fast_step'] == b['fast_step'] == 1
    assert len(a['traj']) == len(b['traj']) == 10
    for ra, rb in zip(a['traj'], b['traj']):
        assert np.array_equal(ra[0], rb[0])
        assert np.array_equal(ra[1], rb[1])
        assert ra[2] == rb[2]
        assert np.array_equal(ra[3], rb[3])
    for key in ('slow_policy', 'slow_value', 'fast_policy', 'fast_value'):
        assert set(a[key]) == set(b[key])
        for name in a[key]:
            assert torch.equal(a[key][name], b[key][name]), f'{key}/{name}'
    _assert_rng_equal(a['rng'], b['rng'])


def test_parallel_worker_returns_observation_stats_and_distance():
    env_cfg = _env_cfg(max_steps=5)
    env = TrainFleetEnv(env_cfg)
    bundle = _bundle(seed=5)
    payload = bundle.weights_payload()
    cfg = ExperimentConfig(seed=2, decision_interval=10)
    inter = DualRateFleetInteraction(
        bundle, env, num_agents=env.num_agents, act_dim=env.act_dim,
        decision_interval=10)
    old_w = dict(parallel_rollout._W)
    try:
        parallel_rollout._W.clear()
        parallel_rollout._W.update(env=env, agent=bundle, inter=inter, cfg=cfg)
        res = parallel_rollout._rollout_once(
            payload, 60.0 / 3.6, 5, 123,
            context={'episode': 4, 'trajectory_index': 1})
        assert 'fast_obs_stats' in res
        stats = res['fast_obs_stats']['obs_stats']
        assert stats['decisions'] == 10
        assert stats['learned_decisions'] == 10
        assert res['distance_m'] > 0.0
        # limit event context carried from worker
        assert isinstance(res['fast_obs_stats']['limit_events'], list)
    finally:
        parallel_rollout._W.clear()
        parallel_rollout._W.update(old_w)
        env.close()
