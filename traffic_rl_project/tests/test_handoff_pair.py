"""ADR-129 handoff pilot pair config, BC gate and script guards."""
import json
from pathlib import Path

import pytest
import torch
import yaml

from src.trainer.reward_pilot import (
    HANDOFF_ARMS, _mark_prior_eval, _wait_for_prior_eval, design, input_hashes,
    validate_config, verify_handoff_bc_group,
)
from src.trainer.config_schema import parse_experiment_yaml


def _write_cfg(root, arm):
    path = root / arm / 'experiment.yaml'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(design(root, arm, parallel=True), sort_keys=False))
    return path


def test_handoff_design_only_changes_traction_handoff(tmp_path):
    root = tmp_path / 'handoff_traction_s2_20261218_120000'
    h0, h1 = [design(root, arm, parallel=True) for arm in HANDOFF_ARMS]
    assert h0['env_cfg']['follower_traction_handoff'] is False
    assert h1['env_cfg']['follower_traction_handoff'] is True
    for raw in (h0, h1):
        raw.pop('name')
        raw.pop('dirs')
    assert h0['env_cfg'].pop('follower_traction_handoff') is False
    assert h1['env_cfg'].pop('follower_traction_handoff') is True
    assert h0 == h1
    assert h1['env_cfg']['ab_request_mode'] == 'continuous'
    assert 'ab_prior' not in h1['algo_params']
    with pytest.raises(ValueError, match='selected handoff pair'):
        design(tmp_path / 'other_root', 'H1', parallel=True)


def test_handoff_config_validation_freezes_design(tmp_path):
    root = tmp_path / 'handoff_traction_s2_20261218_120000'
    for arm in HANDOFF_ARMS:
        validate_config(parse_experiment_yaml(_write_cfg(root, arm)))
    path = root / 'H1' / 'experiment.yaml'
    raw = yaml.safe_load(path.read_text())
    raw['env_cfg']['follower_traction_handoff'] = False
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    with pytest.raises(ValueError, match='frozen design'):
        validate_config(parse_experiment_yaml(path))


def test_handoff_input_hashes_include_pair_scripts(tmp_path):
    root = tmp_path / 'handoff_traction_s2_20261218_120000'
    for arm in HANDOFF_ARMS:
        _write_cfg(root, arm)
    hashes = input_hashes(root)
    for key in ('scripts/local/handoff_pair.py', 'scripts/local/handoff_pair.ps1',
                'scripts/local/handoff_pair.vbs', 'scripts/local/hidden_task.vbs'):
        assert key in hashes


def _write_fake_bc(root, arm, *, follower_flag):
    arm_dir = root / arm
    arm_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        'policy_state_dict': {'backbone.0.weight': torch.zeros(2, 2)},
        'value_state_dict': {'value.weight': torch.zeros(2, 2)},
        'metadata': {'kind': 'bc_warmstart', 'follower_traction_handoff': follower_flag},
    }
    torch.save(payload, arm_dir / 'bc_warmstart.pt')
    judge = {
        'kind': 'bc_warmstart', 'num_agents': 3, 'pass': True,
        'follower_traction_handoff': follower_flag,
        'label': ('追随列追距牵引 handoff：规则专家 env_final_ed<0 步映射到 ed_mod='
                  if arm == 'H1' else '[0,0]（零调制 = 复现规则基线）'),
    }
    (arm_dir / 'bc_warmstart_judge.json').write_text(json.dumps(judge))


def test_verify_handoff_bc_group_accepts_interface_specific_bc(tmp_path):
    root = tmp_path / 'handoff_traction_s2_20261218_120000'
    _write_fake_bc(root, 'H0', follower_flag=False)
    _write_fake_bc(root, 'H1', follower_flag=True)
    digests = verify_handoff_bc_group(root)
    assert set(digests) == {'H0', 'H1'}

    judge_path = root / 'H1' / 'bc_warmstart_judge.json'
    judge = json.loads(judge_path.read_text())
    judge['follower_traction_handoff'] = False
    judge_path.write_text(json.dumps(judge))
    with pytest.raises(RuntimeError, match='metadata mismatch'):
        verify_handoff_bc_group(root)


def test_handoff_eval_serialization_markers(tmp_path):
    root = tmp_path / 'handoff_traction_s2_20261218_120000'
    root.mkdir()
    with pytest.raises(RuntimeError, match='timeout waiting for eval'):
        _wait_for_prior_eval(root, 5, 'H1', timeout_s=0)
    _mark_prior_eval(root, 5, 'H1')
    assert not (root / 'eval_done.ep05.H0.json').exists()
    _mark_prior_eval(root, 5, 'H0')
    _wait_for_prior_eval(root, 5, 'H1', timeout_s=0.01)
    (root / 'FAILED').write_text('failed')
    with pytest.raises(RuntimeError, match='stopped before eval'):
        _wait_for_prior_eval(root, 10, 'H1', timeout_s=0.01)


def test_handoff_ps1_vbs_guards():
    root = Path(__file__).resolve().parents[1]
    ps1 = (root / 'scripts/local/handoff_pair.ps1').read_text(encoding='ascii')
    vbs = (root / 'scripts/local/handoff_pair.vbs').read_text(encoding='ascii')
    for needle in ('handoff_traction_s2_', "-Execute 'wscript.exe'", 'hidden_task.vbs',
                   'Owner window approval required', '12h local time cap',
                   'if (Get-ScheduledTask -TaskName $autoresume -ErrorAction SilentlyContinue) {'):
        assert needle in ps1
    assert 'handoff_pair.py run' in vbs and 'handoff_traction_s2_' in vbs


def test_handoff_wbc_design_sets_only_h1_weighting(tmp_path):
    root = tmp_path / 'handoff_wbc_s2_20261218_120000'
    h0 = design(root, 'H0', parallel=True)
    h1 = design(root, 'H1', parallel=True)
    assert h0.get('bc_weight_mode', 'none') == 'none'
    assert h1['bc_weight_mode'] == 'traction_balance'
    for arm in HANDOFF_ARMS:
        validate_config(parse_experiment_yaml(_write_cfg(root, arm)))
    path = root / 'H1' / 'experiment.yaml'
    raw = yaml.safe_load(path.read_text())
    raw['bc_weight_mode'] = 'none'
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    with pytest.raises(ValueError, match='frozen design'):
        validate_config(parse_experiment_yaml(path))
