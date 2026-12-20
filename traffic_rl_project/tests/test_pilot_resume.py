"""Same-run checkpoint recovery for paired local pilots."""
import csv
import json
from pathlib import Path

import pytest
import torch
import yaml

from src.trainer.config_schema import parse_experiment_yaml
from src.trainer.pilot_resume import (
    checkpoint_for_ep, eval_complete, history_rows, latest_completed_ep,
    prepare_resume, truncate_arm_to_ep,
)
from src.trainer.reward_pilot import design, validate_config


def _write_cfg(root, arm):
    path = root / arm / 'experiment.yaml'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(design(root, arm, parallel=True), sort_keys=False))
    return path


def _eval_payload():
    return {
        'results': {'decompose_M1_rl': {
            'peak_coupler_kN': 1300.0, 'band_rate': 1.0,
            'rear_end_steps': 0, 'gap_min_m': 110.0}},
        'completed': True,
    }


def _make_arm(root, arm, episodes, *, own_eval=()):
    arm_dir = root / arm
    results = arm_dir / 'results'
    results.mkdir(parents=True, exist_ok=True)
    hist = results / 'train_history_dec_ad2_cp_seed2.csv'
    with hist.open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['episode', 'reward', 'peak_coupler_kN', 'violations', 'total_loss_k',
                    'time_s', 'gap_err_mean', 'gap_min_m', 'overspeed_car_steps',
                    'speed_mean_kmh', 'route_end_traj_hits'])
        for ep in range(1, episodes + 1):
            w.writerow([ep, -1, 1300, 1, 0.1, 60, 25, 110, 0, 60, 4])
    for ep in range(1, episodes + 1):
        torch.save({'metadata': {'done_ep': ep}},
                   arm_dir / f'mappo_fleet_ep{ep}_dec_ad2_cp_seed2.pt')
        d = results / 'decisions' / f'ep{ep:02d}'
        d.mkdir(parents=True, exist_ok=True)
        (d / 'marker.txt').write_text(str(ep))
    for name in ('bc', 'rule'):
        eval_dir = arm_dir / 'eval' / name
        eval_dir.mkdir(parents=True, exist_ok=True)
        for fname in ('result.json', 'trajectory.npz', 'intervals.json'):
            (eval_dir / fname).write_text('{}' if fname.endswith('.json') else 'x')
        (arm_dir / 'eval' / f'{name}.json').write_text(json.dumps(_eval_payload()))
    for ep in sorted(set(own_eval or ())):
        name = f'fixed_ep{ep:02d}'
        eval_dir = arm_dir / 'eval' / name
        eval_dir.mkdir(parents=True, exist_ok=True)
        for fname in ('result.json', 'trajectory.npz', 'intervals.json'):
            (eval_dir / fname).write_text('{}' if fname.endswith('.json') else 'x')
        (arm_dir / 'eval' / f'{name}.json').write_text(json.dumps(_eval_payload()))
    return arm_dir


def _fixture_pair(tmp_path, eps_a1, eps_a1e, *, own_eval_a1=(), own_eval_a1e=()):
    root = tmp_path / 'p3_ab_prior_s2_20261217_120000'
    _make_arm(root, 'A1', eps_a1, own_eval=own_eval_a1)
    _make_arm(root, 'A1-E', eps_a1e, own_eval=own_eval_a1e)
    return root


def test_prepare_resume_aligns_to_common_episode_and_keeps_eval(tmp_path):
    root = _fixture_pair(tmp_path, 6, 5, own_eval_a1=(5,))
    info = prepare_resume(root, ('A1', 'A1-E'))
    assert info['common_ep'] == 5
    assert info['latest_before'] == {'A1': 6, 'A1-E': 5}
    assert info['sources'] == {
        'A1': 'mappo_fleet_ep5_dec_ad2_cp_seed2.pt',
        'A1-E': 'mappo_fleet_ep5_dec_ad2_cp_seed2.pt'}
    assert history_rows(root / 'A1') == 5
    assert history_rows(root / 'A1-E') == 5
    assert latest_completed_ep(root / 'A1') == 5
    assert not (root / 'A1' / 'results' / 'decisions' / 'ep06').exists()
    assert (root / 'A1' / 'results' / 'decisions' / 'ep05').exists()
    assert eval_complete(root / 'A1', 'fixed_ep05') is True
    assert eval_complete(root / 'A1-E', 'fixed_ep05') is False
    assert ['A1-E', 5] in info['missing_evals']


def test_prepare_resume_refuses_finished_or_no_rl_checkpoint(tmp_path):
    root = _fixture_pair(tmp_path, 2, 2)
    (root / 'FINISHED').write_text('done')
    with pytest.raises(RuntimeError, match='already FINISHED'):
        prepare_resume(root, ('A1', 'A1-E'))
    (root / 'FINISHED').unlink()
    for arm in ('A1', 'A1-E'):
        for p in (root / arm).glob('mappo_fleet_ep*.pt'):
            p.unlink()
    with pytest.raises(RuntimeError, match='no completed RL checkpoint'):
        prepare_resume(root, ('A1', 'A1-E'))


def test_validate_config_allows_only_own_full_checkpoint_resume(tmp_path):
    root = tmp_path / 'p3_ab_prior_s2_20261217_120000'
    path = _write_cfg(root, 'A1')
    (root / 'A1' / 'mappo_fleet_ep5_dec_ad2_cp_seed2.pt').write_bytes(b'ckpt')
    cfg = parse_experiment_yaml(path)
    cfg.resume = str(root / 'A1' / 'mappo_fleet_ep5_dec_ad2_cp_seed2.pt')
    validate_config(cfg)
    cfg.resume_weights_only = True
    with pytest.raises(ValueError, match='full checkpoint'):
        validate_config(cfg)
    cfg.resume_weights_only = False
    outside = tmp_path / 'other.pt'
    outside.write_bytes(b'x')
    cfg.resume = str(outside)
    with pytest.raises(ValueError, match='own arm checkpoint'):
        validate_config(cfg)
    a0 = _write_cfg(tmp_path / 'p3_ab_pair_s2_20261217_120000', 'A0')
    cfg0 = parse_experiment_yaml(a0)
    cfg0.resume = str(tmp_path / 'p3_ab_pair_s2_20261217_120000' / 'A0' / 'x.pt')
    (tmp_path / 'p3_ab_pair_s2_20261217_120000' / 'A0' / 'x.pt').write_bytes(b'x')
    validate_config(cfg0)
