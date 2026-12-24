import json
from pathlib import Path

import pytest
import torch

from src.trainer import dual_rate_e4 as e4
from src.trainer import dual_rate_extension as ext


def _write_ckpt(path, arm, ep=20, **overrides):
    payload = {
        'dual_rate_signature': {
            'kind': 'dual_rate_fleet',
            'supply': 'learned' if arm == 'F' else 'rule',
        },
        'metadata': {'done_ep': ep},
        'training_step': ep,
        'policy_state_dict': {'w': torch.zeros(1)},
        'value_state_dict': {'w': torch.zeros(1)},
        'optimizer_state_dict': {
            'state': {0: {'step': torch.tensor(1.0)}},
            'param_groups': [{'lr': 2e-5}],
        },
        'value_norm_mean': 0.0,
        'value_norm_std': 1.0,
        'value_norm_count': 1.0,
        'np_rng_state': ('MT19937', [1]),
        'py_rng_state': (3, (1,)),
        'torch_rng_state': torch.zeros(1, dtype=torch.uint8),
    }
    if arm == 'F':
        payload['fast_chase'] = {
            'fast_policy_state_dict': {'w': torch.zeros(1)},
            'fast_value_state_dict': {'w': torch.zeros(1)},
            'fast_optimizer_state_dict': {
                'state': {0: {'step': torch.tensor(1.0)}},
                'param_groups': [{'lr': 2e-5}],
            },
            'fast_training_step': ep,
            'fast_value_norm_mean': 0.0,
            'fast_value_norm_std': 1.0,
            'fast_value_norm_count': 1.0,
            'fast_torch_rng_state': torch.zeros(1, dtype=torch.uint8),
            'fast_np_rng_state': ('MT19937', [1]),
        }
    payload.update(overrides)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(payload, str(path))
    return path


def _manifest(tmp_path, tag='dual_rate_e_pair_s2_20261224_010000'):
    src = tmp_path / ext.SOURCE_TAG
    tgt = tmp_path / tag
    src.mkdir()
    tgt.mkdir()
    (src / 'FINISHED').write_text('done\n', encoding='utf-8')
    manifest = {
        'schema': ext.EXTENSION_SCHEMA,
        'tag': tag,
        'source_tag': ext.SOURCE_TAG,
        'source_root': str(src),
        'source_commit': ext.SOURCE_COMMIT,
        'resume_episode': ext.RESUME_EPISODE,
        'target_episode': ext.TARGET_EPISODE,
        'update_points': list(ext.UPDATE_POINTS),
        'eval_points': list(ext.EVAL_POINTS),
        'source_ep20_checkpoint': {},
        'source_artifacts': {},
        'target_copied_artifacts': {},
        'source_history': {},
        'source_bc_eval_evidence': {},
        'source_ep20_eval_evidence': {},
        'source_identity_files': {},
    }
    (tgt / 'extension.json').write_text(json.dumps(manifest), encoding='utf-8')
    return src, tgt, manifest


def test_extension_profile_is_root_scoped(tmp_path):
    src, tgt, _ = _manifest(tmp_path)
    legacy = tmp_path / 'dual_rate_e_pair_s2_20261220_010000'
    legacy.mkdir()
    assert ext.update_points_for_root(tgt) == ext.UPDATE_POINTS
    assert ext.eval_points_for_root(tgt) == ext.EVAL_POINTS
    assert ext.target_episodes_for_root(tgt) == 40
    assert ext.update_points_for_root(legacy) == ext.LEGACY_UPDATE_POINTS
    assert ext.eval_points_for_root(legacy) == ext.LEGACY_EVAL_POINTS
    assert ext.target_episodes_for_root(legacy) == 20


def test_extension_manifest_shape_and_approval_binding(tmp_path):
    src, tgt, manifest = _manifest(tmp_path)
    doc = ext.validate_manifest_shape(tgt)
    assert doc['tag'] == tgt.name
    bad = dict(manifest)
    bad['source_tag'] = 'dual_rate_e_pair_s2_20261223_000000'
    with pytest.raises(e4.DualRateContractError):
        ext.validate_manifest_shape(tgt, bad)
    bad = dict(manifest)
    bad['source_root'] = str(src.parent / 'elsewhere' / ext.SOURCE_TAG)
    with pytest.raises(e4.DualRateContractError):
        ext.validate_manifest_shape(tgt, bad)
    appr = {
        'extension': {
            'manifest_sha256': ext.manifest_sha256(tgt),
            'source_tag': manifest['source_tag'],
            'source_root': manifest['source_root'],
            'source_commit': manifest['source_commit'],
            'resume_episode': 20,
            'target_episode': 40,
            'update_points': list(ext.UPDATE_POINTS),
            'eval_points': list(ext.EVAL_POINTS),
        }
    }
    assert ext.validate_approval_binding(tgt, appr)['tag'] == tgt.name
    bad_appr = {'extension': dict(appr['extension'], target_episode=60)}
    with pytest.raises(e4.DualRateContractError):
        ext.validate_approval_binding(tgt, bad_appr)
    # Legacy approvals with extension fields are rejected.
    legacy = tmp_path / 'dual_rate_e_pair_s2_20261220_010001'
    legacy.mkdir()
    with pytest.raises(e4.DualRateContractError):
        ext.validate_approval_binding(legacy, appr)


def test_extension_resume_requires_complete_canonical_episode_state(tmp_path):
    src, tgt, _ = _manifest(tmp_path)
    arm_dir = tgt / 'F'
    ck = _write_ckpt(arm_dir / 'mappo_fleet_ep20_dec_ad2_cp_seed2.pt', 'F', 20)
    cfg = type('C', (), {'resume': str(ck), 'resume_weights_only': False})()
    assert ext.validate_extension_resume_config(cfg, arm_dir) == ck.resolve()

    # weights-only, best, non-canonical and wrong parent are rejected
    for name in ('mappo_fleet_best_dec_ad2_cp_seed2.pt',
                 'mappo_fleet_last_ep20_dec_ad2_cp_seed2.pt',
                 'bc_warmstart.pt'):
        p = arm_dir / name
        if not p.exists():
            _write_ckpt(p, 'F', 20)
        with pytest.raises(e4.DualRateContractError):
            ext.validate_extension_resume_config(
                type('C', (), {'resume': str(p), 'resume_weights_only': False})(),
                arm_dir)
    with pytest.raises(e4.DualRateContractError):
        ext.validate_extension_resume_config(
            type('C', (), {'resume': str(ck), 'resume_weights_only': True})(),
            arm_dir)
    outside = _write_ckpt(tmp_path / 'other' / ck.name, 'F', 20)
    with pytest.raises(e4.DualRateContractError):
        ext.validate_extension_resume_config(
            type('C', (), {'resume': str(outside), 'resume_weights_only': False})(),
            arm_dir)
    # Missing slow optimizer state fails.
    bad = _write_ckpt(arm_dir / 'mappo_fleet_ep21_dec_ad2_cp_seed2.pt', 'F', 21,
                      optimizer_state_dict={'state': {}, 'param_groups': []})
    with pytest.raises(e4.DualRateContractError):
        ext.validate_extension_resume_config(
            type('C', (), {'resume': str(bad), 'resume_weights_only': False})(),
            arm_dir)
    # R with fast state fails.
    rdir = tgt / 'R'
    rbad = _write_ckpt(rdir / 'mappo_fleet_ep20_dec_ad2_cp_seed2.pt', 'F', 20)
    with pytest.raises(e4.DualRateContractError):
        ext.validate_extension_resume_config(
            type('C', (), {'resume': str(rbad), 'resume_weights_only': False})(),
            rdir)


def test_extension_absolute_gate_uses_new_points(tmp_path):
    src, tgt, _ = _manifest(tmp_path)
    metrics = {'F': {}, 'R': {}}
    for ep in (25, 30, 35, 40):
        point = f'fixed_ep{ep:02d}'
        metrics['F'][point] = {'gap_err_mean_abs_m': 50.0, 'peak_coupler_kN': 1000.0,
                               'viol': 20000}
        metrics['R'][point] = {'gap_err_mean_abs_m': 60.0, 'peak_coupler_kN': 1000.0,
                               'viol': 20000}
    criteria = {'approved': True, 'absolute_gate': {
        'approved': True, 'gap_target_max_m': 130.0,
        'peak_not_worse_tol': 0.02, 'viol_cap': 30000, 'pass_fraction': 0.75}}
    gate = e4._absolute_gate(metrics, criteria, root=tgt)
    assert gate['available'] is True
    assert [row['ep'] for row in gate['rows']] == [25, 30, 35, 40]
    assert gate['n_pass'] == 4
    assert gate['met'] is True


def test_extension_runtime_allows_only_copied_history_to_grow(tmp_path):
    src, tgt, _ = _manifest(tmp_path)
    f_hist = 'F/results/train_history_dec_ad2_cp_seed2.csv'
    f_imm = 'F/bc_weight_stats.json'
    r_hist = 'R/results/train_history_dec_ad2_cp_seed2.csv'
    r_imm = 'R/bc_weight_stats.json'
    contents = {
        f_hist: 'ep,reward\n20,-1.0\n',
        f_imm: '{"immutable":true}\n',
        r_hist: 'ep,reward\n20,-2.0\n',
        r_imm: '{"immutable":true}\n',
    }
    for rel, text in contents.items():
        p = tgt / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    manifest = ext.load_manifest(tgt)
    manifest['source_history'] = {
        'F': {f_hist: ext.sha_file(tgt / f_hist)},
        'R': {r_hist: ext.sha_file(tgt / r_hist)},
    }
    manifest['target_copied_artifacts'] = {
        'F': {f_hist: ext.sha_file(tgt / f_hist),
              f_imm: ext.sha_file(tgt / f_imm)},
        'R': {r_hist: ext.sha_file(tgt / r_hist),
              r_imm: ext.sha_file(tgt / r_imm)},
    }
    (tgt / ext.EXTENSION_FILE).write_text(json.dumps(manifest), encoding='utf-8')
    # The prepare-time check still binds all copied bytes exactly.
    ext.validate_target_copied(tgt, full_hash=True)
    ext.validate_target_copied(tgt)
    # F training legitimately appends to its history curve; runtime accepts
    # this mutable growth while the full prepare check would reject it.
    with open(tgt / f_hist, 'a', encoding='utf-8') as fh:
        fh.write('21,-0.9\n')
    ext.validate_target_copied(tgt)
    with pytest.raises(e4.DualRateContractError):
        ext.validate_target_copied(tgt, full_hash=True)
    # Immutable copied BC artifact tampering and missing mutable history fail.
    (tgt / f_imm).write_text('{"tampered":true}\n', encoding='utf-8')
    with pytest.raises(e4.DualRateContractError):
        ext.validate_target_copied(tgt)
    (tgt / f_imm).write_text(contents[f_imm], encoding='utf-8')
    (tgt / f_hist).unlink()
    with pytest.raises(e4.DualRateContractError):
        ext.validate_target_copied(tgt)
