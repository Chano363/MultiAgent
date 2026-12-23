"""Focused tests for reviewed fit+C -> full chain handoff and D4 completion gates."""
import copy
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest
import yaml

import scripts.local.dual_rate_pair as dp
from src.trainer import dual_rate_e4 as e4
from src.trainer import dual_rate_chain as chain

FIT_TAG = 'dual_rate_e_pair_s2_20261220_120001'
C_TAG = 'dual_rate_e_pair_s2_20261220_120002'
TAG = 'dual_rate_e_pair_s2_20261220_120003'
SRC_COMMIT = 'a' * 40
SRC_TREE = 'b' * 40
TGT_COMMIT = 'c' * 40
TGT_TREE = 'd' * 40
CHANGED = ['traffic_rl_project/src/trainer/dual_rate_chain.py']


def _sha(text_or_path):
    if isinstance(text_or_path, (str, Path)) and Path(text_or_path).is_file():
        return hashlib.sha256(Path(text_or_path).read_bytes()).hexdigest()
    return hashlib.sha256(str(text_or_path).encode()).hexdigest()


def _write_cfg(root, arm, *, name_tag, explicit_fast):
    arm_dir = Path(root) / arm
    arm_dir.mkdir(parents=True, exist_ok=True)
    doc = {
        'name': f'{name_tag}_{arm}',
        'algorithm': 'mappo',
        'algo_params': {'learning_rate': 2e-5, 'gamma': 0.999},
        'env_cfg': {'follower_chase_fast_policy': True},
        'dirs': {
            'checkpoint_dir': str(arm_dir),
            'results_dir': str(arm_dir / 'results'),
            'figures_dir': str(arm_dir / 'figures'),
        },
    }
    if explicit_fast:
        doc['algo_params']['fast_learning_rate'] = 2e-5
    (arm_dir / 'experiment.yaml').write_text(
        yaml.safe_dump(doc, sort_keys=False), encoding='utf-8')


def _eval_doc(*, n=27400, completed=True, endpoint=49601.0):
    return {
        'checkpoint_sha256': '1' * 64,
        'evidence_sha256': '2' * 64,
        'report': {
            'steps': n,
            'endpoint_m': endpoint,
            'route_end_m': 49600.0,
            'smoke': False,
            'route_complete': endpoint >= 49600.0,
            'completed': completed,
            'results': {'decompose_M1_rl': {
                'gap_err_mean_abs_m': 24.0, 'peak_coupler_kN': 1300.0,
                'band_rate': 0.99, 'rear_end_steps': 0, 'gap_min_m': 110.0,
                'viol': 24000.0, 'reward': -1.0}},
        },
        'intervals_step_count': n,
        'raw_result': {
            'gap_err_mean_abs_m': 24.0, 'peak_coupler_kN': 1300.0,
            'band_rate': 0.99, 'rear_end_steps': 0, 'gap_min_m': 110.0,
            'viol': 24000.0, 'reward': -1.0},
        'raw_endpoint_m': endpoint,
        'raw_route_end_m': 49600.0,
        'raw_smoke': False,
    }


def _make_fixture(tmp_path, monkeypatch):
    src_dep = tmp_path / 'src_deploy'
    tgt_dep = tmp_path / 'tgt_deploy'
    fit_root = src_dep / 'outputs/checkpoints/formation_10kt_1plus108' / FIT_TAG
    c_root = src_dep / 'outputs/checkpoints/formation_10kt_1plus108' / C_TAG
    tgt_root = tgt_dep / 'outputs/checkpoints/formation_10kt_1plus108' / TAG
    for root, tag_name, explicit in ((fit_root, FIT_TAG, False),
                                     (c_root, C_TAG, False),
                                     (tgt_root, TAG, True)):
        for arm in ('F', 'R'):
            _write_cfg(root, arm, name_tag=tag_name, explicit_fast=explicit)
    (tgt_root / 'prepared.json').write_text(
        json.dumps({'tag': TAG}), encoding='utf-8')
    (tgt_root / 'inputs.json').write_text(
        json.dumps({'target': 1}, sort_keys=True), encoding='utf-8')

    art = {arm: {name: _sha(f'{arm}:{name}') for name in e4.handoff_artifact_names(arm)}
           for arm in ('F', 'R')}
    group = {'digests': {'F': {'x': 'e' * 64}, 'R': {'x': 'e' * 64}}}
    fit_src = {
        'ok': True, 'stage': 'fit', 'tag': FIT_TAG, 'root': str(fit_root),
        'deployment_root': str(src_dep), 'git_commit': SRC_COMMIT,
        'git_tree': SRC_TREE, 'runtime_version': {},
        'approved_commit': SRC_COMMIT, 'approved_stop_after': 'fit',
        'wall_cap_hours': 4.0, 'anchor_sha256': '3' * 64,
        'stop_sha256': '4' * 64, 'anchor_created_epoch': 1000.0,
        'stop_epoch': 2000.0, 'elapsed_s': 1000.0,
        'inputs_sha256': _sha('fit-inputs'),
        'experiment_digests': {arm: _sha(fit_root / arm / 'experiment.yaml') for arm in ('F', 'R')},
        'artifact_digests': art, 'group': group,
    }
    evaldig = {arm: {rel: _sha(f'{arm}:{rel}') for rel in (
        'eval/bc.json', 'eval/bc/result.json', 'eval/bc/trajectory.npz',
        'eval/bc/intervals.json')} for arm in ('F', 'R')}
    c_src = {
        'ok': True, 'stage': 'bc_eval', 'tag': C_TAG, 'root': str(c_root),
        'deployment_root': str(src_dep), 'git_commit': SRC_COMMIT,
        'git_tree': SRC_TREE, 'runtime_version': {},
        'approved_commit': SRC_COMMIT, 'approved_stop_after': 'bc_eval',
        'wall_cap_hours': 2.0, 'anchor_sha256': '5' * 64,
        'stop_sha256': '6' * 64, 'anchor_created_epoch': 3000.0,
        'stop_epoch': 3500.0, 'elapsed_s': 500.0,
        'inputs_sha256': _sha('c-inputs'),
        'experiment_digests': {arm: _sha(c_root / arm / 'experiment.yaml') for arm in ('F', 'R')},
        'artifact_digests': art, 'group': group,
        'c_handoff_verified_sha256': '7' * 64,
        'c_eval_evidence_digests': evaldig,
        'c_eval': {arm: _eval_doc() for arm in ('F', 'R')},
    }
    chain_doc = {
        'schema': chain.CHAIN_SCHEMA,
        'fit_tag': FIT_TAG, 'fit_root': str(fit_root),
        'fit_commit': SRC_COMMIT, 'fit_tree': SRC_TREE,
        'fit_anchor_sha256': fit_src['anchor_sha256'],
        'fit_stop_sha256': fit_src['stop_sha256'],
        'fit_anchor_created_epoch': 1000.0, 'fit_stop_epoch': 2000.0,
        'fit_elapsed_s': 1000.0, 'fit_inputs_sha256': fit_src['inputs_sha256'],
        'fit_experiment_digests': fit_src['experiment_digests'],
        'c_tag': C_TAG, 'c_root': str(c_root),
        'c_commit': SRC_COMMIT, 'c_tree': SRC_TREE,
        'c_anchor_sha256': c_src['anchor_sha256'],
        'c_stop_sha256': c_src['stop_sha256'],
        'c_anchor_created_epoch': 3000.0, 'c_stop_epoch': 3500.0,
        'c_elapsed_s': 500.0, 'c_inputs_sha256': c_src['inputs_sha256'],
        'c_experiment_digests': c_src['experiment_digests'],
        'c_handoff_verified_sha256': c_src['c_handoff_verified_sha256'],
        'c_eval_evidence_digests': evaldig,
        'artifact_digests': art,
        'target_commit': TGT_COMMIT, 'target_tree': TGT_TREE,
        'target_inputs_sha256': e4.canonical_json_sha256({'target': 1}),
        'target_experiment_digests': {
            arm: _sha(tgt_root / arm / 'experiment.yaml') for arm in ('F', 'R')},
        'source_deployment_root': str(src_dep),
        'source_deployment_root_whitelist': [str(src_dep)],
        'target_deployment_root': str(tgt_dep),
        'target_root_whitelist': [str(tgt_dep)],
        'approved_changed_paths': list(CHANGED),
        'cumulative_total_hours': 24.0,
        'inter_stage_wait_policy': 'excluded_authorized_review',
    }
    parsed = {'approved_stop_after': 'full', 'approved_commit': TGT_COMMIT,
              'wall_cap_hours': 24.0}
    runtime_info = {'deployment_root': str(tgt_dep)}

    def fake_source(dep, root, stage):
        return fit_src if stage == 'fit' else c_src

    monkeypatch.setattr(chain, 'validate_source_via_original', fake_source)
    monkeypatch.setattr(chain, 'git_identity', lambda _root: (tgt_dep, TGT_COMMIT, TGT_TREE))

    def fake_git(_root, *args, timeout=60):
        if args and args[0] == 'diff':
            return '\n'.join(CHANGED) + '\n'
        return ''

    monkeypatch.setattr(chain, '_run_git', fake_git)
    return {
        'fit_root': fit_root, 'c_root': c_root, 'target_root': tgt_root,
        'chain': chain_doc, 'approval': {}, 'parsed': parsed,
        'runtime_info': runtime_info,
    }


def _validate(fx, doc=None, parsed=None):
    return chain.validate_chain_handoff(
        fx['target_root'], fx['chain'] if doc is None else doc,
        approval=fx['approval'], parsed_approval=fx['parsed'] if parsed is None else parsed,
        runtime_info=fx['runtime_info'],
        prepared={'tag': TAG})


def test_chain_positive_and_tamper_rejections(tmp_path, monkeypatch):
    fx = _make_fixture(tmp_path, monkeypatch)
    info = _validate(fx)
    assert info['fit_tag'] == FIT_TAG and info['c_tag'] == C_TAG
    assert info['effective_wall_cap_s'] == 24 * 3600.0 - 1500.0
    assert info['limited_by'] == 'cumulative'
    base = fx['chain']

    def clone():
        return copy.deepcopy(base)

    def expect(mutator, prefix):
        d = clone()
        mutator(d)
        with pytest.raises(Exception, match=prefix):
            _validate(fx, d)

    expect(lambda d: d.__setitem__('fit_commit', 'f' * 40), 'commit mismatch')
    expect(lambda d: d.__setitem__('fit_tree', 'f' * 40), 'tree mismatch')
    expect(lambda d: d['artifact_digests']['F'].__setitem__('bc_warmstart.pt', '0' * 64),
           'artifact digests mismatch')
    expect(lambda d: d['artifact_digests'].__setitem__('F', d['artifact_digests']['R']),
           'artifact digests mismatch')
    expect(lambda d: d['c_eval_evidence_digests']['F'].pop('eval/bc.json'),
           'raw eval evidence digests mismatch')
    expect(lambda d: d.__setitem__('fit_root', str(fx['target_root'])),
           'overlaps target root|escapes approved source|tag/root')
    expect(lambda d: d.__setitem__('target_inputs_sha256', '0' * 64),
           'target inputs digest mismatch')
    expect(lambda d: d.__setitem__('approved_changed_paths', ['traffic_rl_project/src/algorithms/fast_chase_agent.py']),
           'approved_changed_paths differ')
    expect(lambda d: d.__setitem__('cumulative_total_hours', 0.3),
           'cumulative budget exhausted')
    expect(lambda d: d.__setitem__('source_deployment_root_whitelist', ['/tmp/evil']),
           'source_deployment_root_whitelist')
    expect(lambda d: d.__setitem__('c_handoff_verified_sha256', '0' * 64),
           'C handoff receipt hash mismatch')
    # C D4 negative evidence: 31501 / unreached / missing files
    fx_bad = copy.deepcopy(fx)
    fx_bad['chain'] = clone()
    # mutate returned C source metric only by monkeypatching source provider
    orig = chain.validate_source_via_original
    def bad_source(dep, root, stage):
        doc = copy.deepcopy(orig(dep, root, stage))
        if stage == 'bc_eval':
            doc['c_eval']['F'] = _eval_doc(n=31501, completed=False)
        return doc
    monkeypatch.setattr(chain, 'validate_source_via_original', bad_source)
    with pytest.raises(Exception, match='outside 0<n<=31500'):
        _validate(fx)
    monkeypatch.setattr(chain, 'validate_source_via_original', orig)
    # target config missing explicit fast_learning_rate rejected
    cfg_p = fx['target_root'] / 'F' / 'experiment.yaml'
    raw = yaml.safe_load(cfg_p.read_text(encoding='utf-8'))
    raw['algo_params'].pop('fast_learning_rate')
    cfg_p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding='utf-8')
    with pytest.raises(Exception, match='lacks explicit fast_learning_rate'):
        _validate(fx)


def test_d4_completion_gate_and_fresh_target(tmp_path):
    base = _eval_doc()
    assert e4._safety_gate_from_report(base['report']) is True
    bad_n = copy.deepcopy(base['report'])
    bad_n['steps'] = 31501
    assert e4._safety_gate_from_report(bad_n) is False
    bad_end = copy.deepcopy(base['report'])
    bad_end['endpoint_m'] = 49599.0
    assert e4._safety_gate_from_report(bad_end) is False
    bad_missing = copy.deepcopy(base['report'])
    bad_missing.pop('completed')
    assert e4._safety_gate_from_report(bad_missing) is False
    # fresh target accepts only prepared files (no preplaced eval/critic markers)
    root = tmp_path / 'fresh'
    for arm in ('F', 'R'):
        (root / arm).mkdir(parents=True)
        (root / arm / 'experiment.yaml').write_text('a: 1\n', encoding='utf-8')
    for f in ('prepared.json', 'inputs.json', 'gate.ok', 'owner_approval.json',
              'criteria.json', 'fingerprint.json'):
        (root / f).write_text('{}', encoding='utf-8')
    assert chain.validate_chain_fresh_target(root, {}) is True
    # Launch writes anchor/receipt markers before chain import; strict preflight
    # still rejects them, while the import-time check permits only those markers.
    for name in ('launch_anchor.json', 'started', 'launched',
                 'supervisor_heartbeat.json', 'elapsed_cumulative.json'):
        (root / name).write_text('{}', encoding='utf-8')
    with pytest.raises(Exception, match='not clean'):
        chain.validate_chain_fresh_target(root, {})
    assert chain.validate_chain_fresh_target(
        root, {}, allow_launch_markers=True) is True
    (root / 'F' / 'eval').mkdir()
    with pytest.raises(Exception, match='not clean'):
        chain.validate_chain_fresh_target(root, {}, allow_launch_markers=True)


def test_update_start_uses_weights_only(tmp_path):
    arm_dir = tmp_path / 'F'
    (arm_dir / 'results').mkdir(parents=True)
    (arm_dir / 'bc_warmstart.pt').write_bytes(b'x')
    (arm_dir / 'results' / 'train_history_0.csv').write_text('header\n', encoding='utf-8')
    args = dp._update_resume_args(arm_dir)
    assert args == ['--resume', str(arm_dir / 'bc_warmstart.pt'), '--resume-weights-only']


def test_chain_copy_rejects_symlinks_alias_and_existing(tmp_path):
    src = tmp_path / 'src.bin'
    src.write_bytes(b'payload')
    digest = _sha(src)
    link = tmp_path / 'link.bin'
    os.symlink(src, link)
    with pytest.raises(Exception, match='missing/alias'):
        chain.copy_verified_file(link, tmp_path / 'dst1', digest)
    dst = tmp_path / 'dst2'
    chain.copy_verified_file(src, dst, digest)
    with pytest.raises(Exception, match='already exists'):
        chain.copy_verified_file(src, dst, digest)
    with pytest.raises(Exception, match='digest mismatch'):
        chain.copy_verified_file(src, tmp_path / 'dst3', '0' * 64)
