from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import torch
import yaml

from src.environments.train_fleet_env import TrainFleetEnv
from src.trainer.config_schema import parse_experiment_yaml
from src.trainer.decision_trace import save_trace
from src.trainer.parallel_rollout import _worker_init, _weights_payload, _rollout_once, _W
from src.trainer.reward_pilot import design, validate_config


def test_valid_pair_l1_and_danger():
    env = TrainFleetEnv(design(Path('fixture'), 'B')['env_cfg'])
    try:
        env.reset(options={'speed': 60 / 3.6})
        for i, gap in enumerate([90., 130.]):
            env.trains[i].dynamics.pos[-1] = env._train_heads[i + 1] + gap

        def score(distances):
            with patch.object(env, '_atp_safe_gap', side_effect=distances):
                env._calculate_reward_decomposed(0, 0.)
            return env._last_reward_terms

        both = score([100., 100.])
        assert both['gap_eff'] == pytest.approx(-6.4)  # opposite signs do not cancel
        assert both['gap_danger'] < 0
        single = score([None, 110.])
        assert single['gap_eff'] == pytest.approx(-2.88)
        assert single['gap_danger'] < 0  # missing target still receives safety penalty
        fb = env._fallback_d_safe() * 1.1
        assert score([None, None])['gap_eff'] == pytest.approx(
            -0.16 * (abs(90 - fb) + abs(130 - fb)))
    finally:
        env.close()


@pytest.mark.parametrize('arm', ['A', 'B', 'C'])
def test_low_speed_and_ab_demand(arm):
    env = TrainFleetEnv(design(Path('fixture'), arm)['env_cfg'])
    try:
        env.reset(options={'speed': 60 / 3.6})
        for v in [0., env.v_min - 1, env.v_min, env._ref_lookup() + 2]:
            env.trains[0].dynamics.vel[0] = v
            total = env._calculate_reward_decomposed(0, 0.)
            terms = env._last_reward_terms
            assert terms['speed_under'] == pytest.approx(-10 * max(0., env.v_min - v))
            assert terms['ab_cost'] == (-0.5 if v > env._ref_lookup() + 1.5 else 0)
            assert total == pytest.approx(sum(x for k, x in terms.items() if k != 'total'))
            if arm == 'C':
                assert terms['speed_band'] == 0
    finally:
        env.close()


@pytest.mark.parametrize('arm, name, dim', [
    ('D0', 'loco_ed_ab_base12', 12),
    ('D1', 'loco_ed_ab_relative_speed_v1', 14),
])
def test_observation_pilot_design_and_runtime_obs(tmp_path, arm, name, dim):
    path = tmp_path / arm / 'experiment.yaml'
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(design(tmp_path, arm)))
    cfg = parse_experiment_yaml(path)
    validate_config(cfg)
    env = TrainFleetEnv(design(tmp_path, arm)['env_cfg'])
    try:
        assert env.obs_dim == dim
        assert env.observation_schema['name'] == name
        assert env.observation_schema['dimension'] == dim
        assert env.formation_relative_speed_obs == (arm == 'D1')
        obs, _ = env.reset(options={'speed': 60 / 3.6})
        assert obs.shape[-1] == dim
        assert np.isfinite(obs).all()
        if arm == 'D1':
            assert env.observation_schema['appended_fields'] == [
                'head_relative_speed_mps', 'tail_closing_speed_mps']
            assert np.all(obs[0, -2:] == 0)
    finally:
        env.close()


def test_observation_pilot_rejects_weight_parallel_mode(tmp_path):
    path = tmp_path / 'D1' / 'experiment.yaml'
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(design(tmp_path, 'D1')))
    raw = yaml.safe_load(path.read_text())
    raw['reward_pilot_parallel'] = True
    path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match='frozen observation pilot'):
        validate_config(parse_experiment_yaml(path))


def test_pilot_blocks_resume(tmp_path):
    path = tmp_path / 'A' / 'experiment.yaml'
    path.parent.mkdir()
    path.write_text(yaml.safe_dump(design(tmp_path, 'A')))
    cfg = parse_experiment_yaml(path)
    validate_config(cfg)
    cfg.resume = 'latest'
    with pytest.raises(ValueError, match='frozen'):
        validate_config(cfg)


def test_decision_trace_real_worker_partial_window(tmp_path):
    # Fixture only: two short trajectories and a miniature update, no training artifacts.
    path = tmp_path / 'fixture.yaml'
    path.write_text(yaml.safe_dump(design(tmp_path, 'C')))
    cfg = parse_experiment_yaml(path)
    cfg.algo_params.update(batch_size=4, epochs=1)
    torch.manual_seed(2)
    _worker_init(cfg)
    agent = _W['agent']
    try:
        results = [_rollout_once(_weights_payload(agent), 60 / 3.6, 13, s) for s in [1, 2]]
        for res in results:
            for transition in res['transitions']:
                agent.store_transition(*transition)
        agent.trace_update = {}
        agent.update()
        save_trace(cfg, 1, results, agent.trace_update)
        for worker in range(2):
            file = Path(cfg.results_dir) / 'decisions/ep01' / f'worker{worker}.npz'
            with np.load(file) as z:
                assert z['window_steps'].tolist() == [10, 3]
                assert z['ab_branch'].shape == (13, 3)
                assert z['executed'].shape == (13, 3, 2)
                assert z['advantage'].shape == (2, 3)
                np.testing.assert_allclose(z['gae_raw'][-1], z['reward'][-1] - z['value'][-1])
                assert z['terms'][:, z['term_names'].tolist().index('speed_band')].sum() == 0
    finally:
        _W['env'].close()
        _W.clear()
