"""Tests for the stage 1a training-entry contract."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import torch
import yaml

from src.algorithms.mappo_agent import MAPPOAgent
from src.trainer import stage1a_earlystop as stage
from src.trainer.config_schema import parse_experiment_yaml
from src.trainer.dual_rate_e4 import dual_rate_entry_guard


def test_entry_requires_frozen_inputs_and_preflight_receipt(tmp_path, monkeypatch):
    project = Path(__file__).resolve().parents[1]
    base = yaml.safe_load((project / 'configs/experiments/'
                           'formation_ed_ab_3train_1plus108.yaml').read_text(
                               encoding='utf-8'))
    monkeypatch.chdir(tmp_path)
    tag = 'stage1a_earlystop_s2_20261226_123456'
    root = Path('outputs/checkpoints/formation_10kt_1plus108') / tag
    arm = root / 'C'
    arm.mkdir(parents=True)
    base_file = root / 'base_experiment.yaml'
    base_file.write_text(yaml.safe_dump(base), encoding='utf-8')
    bc = arm / 'bc_warmstart.pt'
    bc.write_bytes(b'fixture bc')
    monkeypatch.setattr(stage, 'BASE_SHA256', stage.sha256_file(base_file))
    monkeypatch.setattr(stage, 'BC_SHA256', stage.sha256_file(bc))
    experiment = arm / 'experiment.yaml'
    experiment.write_text(yaml.safe_dump(stage.derive_config(base, tag, 'C')),
                          encoding='utf-8')
    cfg = parse_experiment_yaml(experiment)
    cfg.resume = str(bc)
    cfg.resume_weights_only = True
    with pytest.raises(FileNotFoundError):
        dual_rate_entry_guard(cfg)
    receipt = {
        'arm': 'C', 'phase': 'train', 'preflight_pass': True, 'closer_verified': True,
        'experiment_sha256': stage.sha256_file(experiment),
        'bc_sha256': stage.BC_SHA256,
    }
    (root / 'launch_receipt.json').write_text(json.dumps(receipt), encoding='utf-8')
    assert dual_rate_entry_guard(cfg) == ('update', False, False)
    (root / 'STOP').write_text('stop', encoding='utf-8')
    with pytest.raises(RuntimeError, match='receipt invalid'):
        dual_rate_entry_guard(cfg)


def test_real_update_comparator_smoke_with_synthetic_capture(tmp_path):
    project = Path(__file__).resolve().parents[1]
    torch.manual_seed(7)
    np.random.seed(7)
    agent = MAPPOAgent(num_drones=3, obs_per_drone=2, act_per_drone=1,
                       batch_size=4, epochs=2)
    for i in range(5):
        state = np.full(6, i / 10, dtype=np.float32)
        action, logp = agent.select_actions(state)
        agent.store_transition(state, action, float(i), logp, i == 4,
                               agent.get_value(state))
    names = ('states', 'actions', 'log_probs', 'rewards', 'dones', 'values', 'terms')
    capture = {
        'checkpoint': agent._checkpoint_payload(),
        'buffers': {key: getattr(agent, f'buffer_{key}') for key in names},
        'dimensions': {
            'num_drones': 3, 'obs_per_drone': 2, 'act_per_drone': 1,
            'device': 'cpu', 'decision_interval': 1, 'physics_dt': 0.1,
        },
        'algo_params': {'batch_size': 4, 'epochs': 2},
        'trajectory_lengths': [1, 1, 1, 2],
    }
    capture_path = tmp_path / 'capture.pt'
    torch.save(capture, capture_path)
    out = tmp_path / 'comparison'
    subprocess.run([
        sys.executable, str(project / 'scripts/local/stage1a_compare_real_update.py'),
        '--capture', str(capture_path),
        '--original-module', str(project / 'src/algorithms/mappo_agent.py'),
        '--output-dir', str(out),
    ], cwd=project, check=True, capture_output=True, text=True)
    assert json.loads((out / 'comparison.json').read_text())['status'] == 'PASS'
