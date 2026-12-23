"""Reviewed fit + bc_eval -> full chain handoff contract for dual-rate follow-up.

This module implements the one-time cross-deployment continuation contract
authorized by RESULT A1-A5 / ADR-134.  It binds three tags and roots, source
and target commits/trees, two completed-stage anchor/stop pairs, the 14 fit
artifacts, raw bc_eval evidence from the C tag, configs, frozen inputs and
cumulative time.  Source tags are verified by running the ORIGINAL deployment's
own code in a subprocess; the target recomputes independently.  Symlinks,
aliases, path escapes, hardlinks and unreviewed changed paths are rejected.
Old fit->bc_eval handoff behavior is untouched.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import dual_rate_e4 as e4

CHAIN_SCHEMA = 'dual_rate_chain_handoff_v1'
CHAIN_RECEIPT_SCHEMA = 'dual_rate_chain_verified_v1'
WAIT_POLICIES = ('counted', 'excluded_authorized_review')
_EVAL_FILES = ('eval/bc.json', 'eval/bc/result.json',
               'eval/bc/trajectory.npz', 'eval/bc/intervals.json')
CHAIN_FIELDS = frozenset({
    'schema',
    'fit_tag', 'fit_root', 'fit_commit', 'fit_tree',
    'fit_anchor_sha256', 'fit_stop_sha256',
    'fit_anchor_created_epoch', 'fit_stop_epoch', 'fit_elapsed_s',
    'fit_inputs_sha256', 'fit_experiment_digests',
    'c_tag', 'c_root', 'c_commit', 'c_tree',
    'c_anchor_sha256', 'c_stop_sha256',
    'c_anchor_created_epoch', 'c_stop_epoch', 'c_elapsed_s',
    'c_inputs_sha256', 'c_experiment_digests',
    'c_handoff_verified_sha256', 'c_eval_evidence_digests',
    'artifact_digests',
    'target_commit', 'target_tree', 'target_inputs_sha256',
    'target_experiment_digests',
    'source_deployment_root', 'source_deployment_root_whitelist',
    'target_deployment_root', 'target_root_whitelist',
    'approved_changed_paths',
    'cumulative_total_hours', 'inter_stage_wait_policy',
})
CHAIN_OPTIONAL_FIELDS = frozenset({'probe', 'failed_attempts'})
_FAILED_ATTEMPT_FIELDS = frozenset({
    'tag', 'root', 'anchor_sha256', 'anchor_created_epoch',
    'terminal_marker', 'terminal_sha256', 'terminal_epoch', 'elapsed_s',
})
CHAIN_RECEIPT_FIELDS = frozenset({
    'schema', 'target_tag', 'target_commit', 'target_tree',
    'fit_tag', 'fit_root', 'fit_commit', 'fit_tree',
    'fit_anchor_sha256', 'fit_stop_sha256',
    'c_tag', 'c_root', 'c_commit', 'c_tree',
    'c_anchor_sha256', 'c_stop_sha256', 'c_handoff_verified_sha256',
    'artifact_digests', 'c_eval_evidence_digests',
    'c_eval_mode', 'c_eval_target_digests', 'c_eval_consistency',
    'source_consumed_s', 'failed_attempts_consumed_s', 'probe_consumed_s',
    'cumulative_total_s', 'target_stage_cap_s', 'effective_wall_cap_s',
    'limited_by', 'inter_stage_wait_policy', 'created_at',
})
_PROBE_FIELDS = frozenset({
    'tag', 'root', 'anchor_sha256', 'stop_sha256',
    'anchor_created_epoch', 'stop_epoch', 'elapsed_s',
})
# Only scheduling / audit / timing / explicit equal-LR / tests may differ between
# source commit 0f3e25a5 and the reviewed follow-up deployment commit.
REVIEWED_CHANGED_PATHS = frozenset({
    'traffic_rl_project/src/trainer/dual_rate_e4.py',
    'traffic_rl_project/src/trainer/dual_rate_chain.py',
    'traffic_rl_project/src/trainer/reward_pilot.py',
    'traffic_rl_project/scripts/local/dual_rate_pair.py',
    'traffic_rl_project/scripts/local/dual_rate_pair.ps1',
    'traffic_rl_project/tests/test_dual_rate_e4.py',
    'traffic_rl_project/tests/test_dual_rate_chain_handoff.py',
})


def _sha_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


def _require_sha(value, label):
    if not isinstance(value, str) or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        raise e4.DualRateContractError(f'{label} must be lowercase 64-hex sha256')
    return value


def _run_git(repo_dir, *args, timeout=60):
    p = subprocess.run(['git', '-C', str(repo_dir), *args],
                       capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise e4.DualRateContractError(
            f'git {" ".join(args)} failed in {repo_dir}: {p.stderr.strip()[:400]}')
    return p.stdout.strip()


def _git_toplevel(project_root):
    return Path(_run_git(project_root, 'rev-parse', '--show-toplevel')).resolve()


def git_identity(project_root):
    top = _git_toplevel(project_root)
    commit = _run_git(top, 'rev-parse', 'HEAD').lower()
    tree = _run_git(top, 'rev-parse', 'HEAD^{tree}').lower()
    return top, commit, tree


def _norm_config(raw):
    doc = copy.deepcopy(raw)
    doc.pop('name', None)
    doc.pop('dirs', None)
    return doc


def _compare_explicit_equal_lr(source_raw, target_raw, arm):
    s = copy.deepcopy(source_raw)
    t = copy.deepcopy(target_raw)
    sp = s.get('algo_params') or {}
    tp = t.get('algo_params') or {}
    if 'fast_learning_rate' not in tp:
        raise e4.DualRateContractError(
            f'target {arm} config lacks explicit fast_learning_rate')
    target_fast = tp.pop('fast_learning_rate')
    if isinstance(target_fast, bool) or not _finite(target_fast) or float(target_fast) <= 0:
        raise e4.DualRateContractError(f'target {arm} fast_learning_rate invalid')
    if 'fast_learning_rate' in sp:
        source_fast = sp.pop('fast_learning_rate')
        if not _finite(source_fast) or float(source_fast) != float(target_fast):
            raise e4.DualRateContractError(
                f'{arm} explicit fast_learning_rate differs from source')
    else:
        slow_lr = sp.get('learning_rate')
        if not _finite(slow_lr) or float(slow_lr) != float(target_fast):
            raise e4.DualRateContractError(
                f'{arm} explicit fast_learning_rate is not equal to source slow learning_rate')
    if json.dumps(_norm_config(s), sort_keys=True) != json.dumps(_norm_config(t), sort_keys=True):
        raise e4.DualRateContractError(
            f'target {arm} config differs beyond name/dirs/explicit equal learning rate')
    return float(target_fast)


def _abs_against(project_root, val):
    p = Path(val)
    return p.resolve() if p.is_absolute() else (Path(project_root) / p).resolve()


def _validate_config_dirs(root, arm, cfg_raw, project_root):
    path = Path(root) / arm
    dirs = cfg_raw.get('dirs') or {}
    expected = {
        'checkpoint_dir': path,
        'results_dir': path / 'results',
        'figures_dir': path / 'figures',
    }
    for k, want in expected.items():
        val = dirs.get(k)
        if not isinstance(val, str) or _abs_against(project_root, val) != want.resolve():
            raise e4.DualRateContractError(
                f'{root.name}/{arm} dirs.{k} alias/mismatch: {val!r}')
    if cfg_raw.get('name') != f'{root.name}_{arm}':
        raise e4.DualRateContractError(
            f'{root.name}/{arm} tag-derived name mismatch: {cfg_raw.get("name")!r}')


def _validate_source_configs_against_target(fit_root, c_root, target_root,
                                             source_deployment_root,
                                             target_deployment_root):
    import yaml
    loaded = {}
    for label, root, proj in (
            ('fit', Path(fit_root), Path(source_deployment_root)),
            ('c', Path(c_root), Path(source_deployment_root)),
            ('target', Path(target_root), Path(target_deployment_root))):
        for arm in e4.DUAL_RATE_ARMS:
            p = root / arm / 'experiment.yaml'
            if p.is_symlink() or not p.is_file():
                raise e4.DualRateContractError(
                    f'chain {label} {arm} experiment.yaml missing/alias')
            raw = yaml.safe_load(p.read_text(encoding='utf-8'))
            if not isinstance(raw, dict):
                raise e4.DualRateContractError(f'chain {label} {arm} yaml invalid')
            _validate_config_dirs(root, arm, raw, proj)
            loaded[(label, arm)] = raw
    for arm in e4.DUAL_RATE_ARMS:
        # fit vs C must differ only by tag-derived name/dirs
        if json.dumps(_norm_config(loaded[('fit', arm)]), sort_keys=True) != json.dumps(
                _norm_config(loaded[('c', arm)]), sort_keys=True):
            raise e4.DualRateContractError(
                f'chain fit/C configs differ beyond name/dirs: {arm}')
        _compare_explicit_equal_lr(loaded[('fit', arm)], loaded[('target', arm)], arm)
    return {label: {arm: _sha_file(Path(root) / arm / 'experiment.yaml')
                    for arm in e4.DUAL_RATE_ARMS}
            for label, root in (('fit', fit_root), ('c', c_root), ('target', target_root))}


_SOURCE_HELPER = r'''
import hashlib, json, os, subprocess, sys
from pathlib import Path
dep, root, stage, out = map(str, sys.argv[1:5])
os.chdir(dep)
sys.path.insert(0, dep)
from src.trainer import dual_rate_e4 as e4

def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()

def git(*args):
    return subprocess.check_output(['git', '-C', dep, *args], text=True).strip()

r = Path(root)
info = e4.collect_runtime_version()
auth = e4.validate_stage_authorization(r, stage)
anchor_p = r / 'launch_anchor.json'
stop_p = r / 'stage_stop.json'
anchor = e4._read_json(anchor_p)
stop = e4._read_json(stop_p)
e4.validate_anchor_authorization(anchor, auth)
group = e4.verify_dual_rate_bc_group(r)
e4.validate_pair_marker(r, group, require=True)
for arm in e4.DUAL_RATE_ARMS:
    if e4.validate_bc_arm_marker(r, arm) is None:
        raise RuntimeError(f'missing arm marker: {arm}')
stop_ep = e4._iso_utc_epoch(stop.get('stopped_at'), 'source stop')
anchor_ep = float(anchor['created_epoch'])
if stop_ep < anchor_ep - 1e-6:
    raise RuntimeError('source stop precedes anchor')
out_doc = {
    'ok': True,
    'stage': stage,
    'tag': r.name,
    'root': str(r.resolve()),
    'deployment_root': str(Path(dep).resolve()),
    'git_commit': git('rev-parse', 'HEAD'),
    'git_tree': git('rev-parse', 'HEAD^{tree}'),
    'runtime_version': info,
    'approved_commit': auth['approved_commit'],
    'approved_stop_after': auth['approved_stop_after'],
    'wall_cap_hours': auth['wall_cap_hours'],
    'anchor': anchor,
    'stop': stop,
    'anchor_sha256': sha(anchor_p),
    'stop_sha256': sha(stop_p),
    'anchor_created_epoch': anchor_ep,
    'stop_epoch': stop_ep,
    'elapsed_s': max(0.0, stop_ep - anchor_ep),
    'inputs_sha256': e4.canonical_json_sha256(e4._read_json(r / 'inputs.json')),
    'experiment_digests': {
        arm: sha(r / arm / 'experiment.yaml') for arm in e4.DUAL_RATE_ARMS},
    'artifact_digests': {
        arm: {name: sha(r / arm / name) for name in e4.handoff_artifact_names(arm)}
        for arm in e4.DUAL_RATE_ARMS},
    'group': group,
}
if stage == 'fit':
    e4._validate_handoff_source_traces(r)
    if not (r / 'STOPPED_AFTER_fit').is_file():
        raise RuntimeError('fit source missing STOPPED_AFTER_fit')
    if stop.get('stage') != 'fit':
        raise RuntimeError('fit source stage_stop not fit')
else:
    if not (r / 'STOPPED_AFTER_bc_eval').is_file():
        raise RuntimeError('C source missing STOPPED_AFTER_bc_eval')
    if stop.get('stage') != 'bc_eval':
        raise RuntimeError('C source stage_stop not bc_eval')
    for bad in ('FAILED', 'STOP', 'INTERRUPTED', 'FINISHED'):
        if (r / bad).exists():
            raise RuntimeError(f'C source has unexpected terminal marker {bad}')
    if auth.get('handoff') is None:
        raise RuntimeError('C source approval lacks handoff')
    e4.validate_handoff_receipt(r, auth['handoff'])
    hv = r / 'handoff_verified.json'
    out_doc['c_handoff_verified_sha256'] = sha(hv)
    evals = {}
    raw_files = {}
    for arm in e4.DUAL_RATE_ARMS:
        ev = e4.verify_dual_rate_eval(r, arm, 'bc', require_marker=True)
        rep = ev['report']
        raw = e4._read_json(r / arm / 'eval/bc/result.json')
        intervals = e4._read_json(r / arm / 'eval/bc/intervals.json')
        evals[arm] = {
            'checkpoint_sha256': ev['checkpoint_sha256'],
            'evidence_sha256': ev['evidence_sha256'],
            'report': {
                'steps': rep.get('steps'),
                'endpoint_m': rep.get('endpoint_m'),
                'route_end_m': rep.get('route_end_m'),
                'smoke': rep.get('smoke'),
                'route_complete': rep.get('route_complete'),
                'completed': rep.get('completed'),
                'results': rep.get('results'),
            },
            'intervals_step_count': intervals.get('step_count'),
            'raw_result': raw.get('result'),
            'raw_endpoint_m': raw.get('endpoint_m'),
            'raw_route_end_m': raw.get('route_end_m'),
            'raw_smoke': raw.get('smoke'),
        }
        raw_files[arm] = {rel: sha(r / arm / rel) for rel in (
            'eval/bc.json', 'eval/bc/result.json',
            'eval/bc/trajectory.npz', 'eval/bc/intervals.json')}
    out_doc['c_eval_evidence_digests'] = raw_files
    out_doc['c_eval'] = evals
Path(out).write_text(json.dumps(out_doc, ensure_ascii=False, sort_keys=True), encoding='utf-8')
'''


def validate_source_via_original(deployment_root, root, stage):
    """Run original deployment code in subprocess to validate fit/C source."""
    deployment_root = Path(deployment_root).resolve()
    root = Path(root).resolve()
    if deployment_root.is_symlink() or root.is_symlink():
        raise e4.DualRateContractError('chain source deployment/tag root symlink rejected')
    if deployment_root == root or not str(root).startswith(str(deployment_root) + os.sep):
        raise e4.DualRateContractError('chain source root escapes deployment root')
    fd, out_path = tempfile.mkstemp(prefix='dual_rate_chain_src_', suffix='.json')
    os.close(fd)
    try:
        p = subprocess.run(
            [sys.executable, '-B', '-X', 'utf8', '-c', _SOURCE_HELPER,
             str(deployment_root), str(root), stage, out_path],
            cwd=str(deployment_root), capture_output=True, text=True, timeout=180)
        if p.returncode != 0:
            msg = (p.stderr or p.stdout or '')[-1200:]
            raise e4.DualRateContractError(
                f'original-deployment source validation failed ({stage} {root.name}): {msg}')
        doc = json.loads(Path(out_path).read_text(encoding='utf-8'))
        if doc.get('ok') is not True:
            raise e4.DualRateContractError(f'original-deployment source validation not ok: {root.name}')
        return doc
    finally:
        try:
            os.unlink(out_path)
        except OSError:
            pass


def _check_d4_from_source_eval(eval_doc, arm):
    rep = eval_doc.get('report') or {}
    raw_result = eval_doc.get('raw_result') or {}
    n = eval_doc.get('intervals_step_count')
    if isinstance(n, bool) or not isinstance(n, int) or not (0 < n <= 31500):
        raise e4.DualRateContractError(f'C source {arm}: steps {n!r} outside 0<n<=31500')
    if eval_doc.get('raw_smoke') is not False or rep.get('smoke') is not False:
        raise e4.DualRateContractError(f'C source {arm}: smoke is not false')
    endpoint = eval_doc.get('raw_endpoint_m')
    route_end = eval_doc.get('raw_route_end_m')
    if not _finite(endpoint) or not _finite(route_end) or float(endpoint) < max(49600.0, float(route_end)):
        raise e4.DualRateContractError(f'C source {arm}: endpoint unreached')
    if rep.get('route_complete') is not True or rep.get('completed') is not True:
        raise e4.DualRateContractError(f'C source {arm}: route_complete/completed not true')
    if rep.get('steps') != n:
        raise e4.DualRateContractError(f'C source {arm}: report steps != intervals')
    expected_completed = bool(float(endpoint) >= 49600.0 and n <= 31500)
    if rep.get('completed') is not expected_completed:
        raise e4.DualRateContractError(f'C source {arm}: completed inconsistent')
    rm = ((rep.get('results') or {}).get('decompose_M1_rl')
          if isinstance(rep.get('results'), dict) else None)
    if not isinstance(rm, dict) or not isinstance(raw_result, dict):
        raise e4.DualRateContractError(f'C source {arm}: metrics missing')
    if json.dumps(rm, sort_keys=True) != json.dumps(raw_result, sort_keys=True):
        raise e4.DualRateContractError(f'C source {arm}: report/raw metrics differ')
    for key in ('gap_err_mean_abs_m', 'peak_coupler_kN', 'band_rate',
                'rear_end_steps', 'gap_min_m', 'viol', 'reward'):
        if not _finite(rm.get(key)):
            raise e4.DualRateContractError(f'C source {arm}: metric missing/invalid {key}')
    if not (0.0 < float(rm['peak_coupler_kN']) <= 1500.0):
        raise e4.DualRateContractError(f'C source {arm}: peak outside (0,1500]')
    if float(rm['band_rate']) < 0.90:
        raise e4.DualRateContractError(f'C source {arm}: band_rate < 0.90')
    if int(rm['rear_end_steps']) != 0:
        raise e4.DualRateContractError(f'C source {arm}: rear_end_steps != 0')
    if float(rm['gap_min_m']) <= 0.0:
        raise e4.DualRateContractError(f'C source {arm}: gap_min_m <= 0')
    return rm


def _validate_root_whitelist(chain, target_root, runtime_info):
    src_dep = chain.get('source_deployment_root')
    tgt_dep = chain.get('target_deployment_root')
    src_wl = chain.get('source_deployment_root_whitelist')
    tgt_wl = chain.get('target_root_whitelist')
    for label, val in (('source_deployment_root', src_dep),
                       ('target_deployment_root', tgt_dep)):
        if not isinstance(val, str) or not Path(val).is_absolute():
            raise e4.DualRateContractError(f'chain {label} must be absolute')
        p = Path(val)
        if p.is_symlink() or p.resolve() != p:
            raise e4.DualRateContractError(f'chain {label} symlink/alias/escape rejected')
    if not isinstance(src_wl, list) or src_wl != [src_dep]:
        raise e4.DualRateContractError(
            'chain source_deployment_root_whitelist must contain exact source root')
    if not isinstance(tgt_wl, list) or tgt_wl != [tgt_dep]:
        raise e4.DualRateContractError(
            'chain target_root_whitelist must contain exact target root')
    if str(runtime_info.get('deployment_root')) != str(Path(tgt_dep).resolve()):
        raise e4.DualRateContractError(
            'chain target deployment root differs from runtime deployment_root')
    if str(target_root.parent.parent.parent.parent.resolve()) != str(Path(tgt_dep).resolve()):
        # target_root = <dep>/outputs/checkpoints/formation_10kt_1plus108/<tag>
        raise e4.DualRateContractError('chain target root escapes approved target deployment')
    if target_root.is_symlink() or target_root.resolve() != target_root:
        raise e4.DualRateContractError('chain target root symlink/alias rejected')
    for key in ('fit_root', 'c_root'):
        raw = chain.get(key)
        if not isinstance(raw, str) or not Path(raw).is_absolute():
            raise e4.DualRateContractError(f'chain {key} must be absolute')
        p = Path(raw)
        if p.is_symlink() or p.resolve() != p:
            raise e4.DualRateContractError(f'chain {key} symlink/alias/escape rejected')
        if p == target_root or str(p).startswith(str(target_root) + os.sep) or \
                str(target_root).startswith(str(p) + os.sep):
            raise e4.DualRateContractError(f'chain {key} overlaps target root')
        try:
            p.parent.parent.parent.parent.relative_to(Path(src_dep))
        except Exception as exc:
            raise e4.DualRateContractError(f'chain {key} escapes approved source root') from exc
    fit_root = Path(chain['fit_root'])
    c_root = Path(chain['c_root'])
    if fit_root == c_root or fit_root.is_relative_to(c_root) or c_root.is_relative_to(fit_root):
        raise e4.DualRateContractError('chain fit/C roots must be distinct and non-nested')
    for key, root in (('fit_root', fit_root), ('c_root', c_root)):
        if root.name != chain.get('fit_tag' if key == 'fit_root' else 'c_tag'):
            raise e4.DualRateContractError(f'chain {key} basename/tag mismatch')


def _validate_probe(chain, target_root, runtime_info):
    probe = chain.get('probe')
    if probe is None:
        return None
    if not isinstance(probe, dict) or set(probe.keys()) != _PROBE_FIELDS:
        raise e4.DualRateContractError('chain probe fields missing/extra')
    root = Path(probe['root'])
    tgt_dep = Path(chain['target_deployment_root'])
    if not root.is_absolute() or root.is_symlink() or root.resolve() != root:
        raise e4.DualRateContractError('chain probe root absolute/symlink rejected')
    if root == target_root or str(root).startswith(str(target_root) + os.sep) or \
            str(target_root).startswith(str(root) + os.sep):
        raise e4.DualRateContractError('chain probe root overlaps target root')
    try:
        root.parent.parent.parent.parent.relative_to(tgt_dep)
    except Exception as exc:
        raise e4.DualRateContractError('chain probe root escapes target deployment') from exc
    anchor_p = root / 'launch_anchor.json'
    stop_p = root / 'stage_stop.json'
    if not anchor_p.is_file() or not stop_p.is_file() or anchor_p.is_symlink() or stop_p.is_symlink():
        raise e4.DualRateContractError('chain probe anchor/stop missing/alias')
    if _sha_file(anchor_p) != _require_sha(probe.get('anchor_sha256'), 'probe anchor'):
        raise e4.DualRateContractError('chain probe anchor hash mismatch')
    if _sha_file(stop_p) != _require_sha(probe.get('stop_sha256'), 'probe stop'):
        raise e4.DualRateContractError('chain probe stop hash mismatch')
    anchor = _read_json(anchor_p)
    stop = _read_json(stop_p)
    a_ep = e4._iso_utc_epoch(anchor.get('created_at'), 'probe anchor created_at')
    s_ep = e4._iso_utc_epoch(stop.get('stopped_at'), 'probe stop stopped_at')
    if not math.isclose(a_ep, float(probe.get('anchor_created_epoch', -1)), rel_tol=0, abs_tol=1.0):
        raise e4.DualRateContractError('chain probe anchor epoch mismatch')
    if not math.isclose(s_ep, float(probe.get('stop_epoch', -1)), rel_tol=0, abs_tol=1.0):
        raise e4.DualRateContractError('chain probe stop epoch mismatch')
    elapsed = max(0.0, s_ep - a_ep)
    if not math.isclose(elapsed, float(probe.get('elapsed_s', -1)), rel_tol=0, abs_tol=1e-3):
        raise e4.DualRateContractError('chain probe elapsed mismatch')
    return probe


def _validate_failed_attempts(chain, target_root, runtime_info):
    raw = chain.get('failed_attempts')
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise e4.DualRateContractError('chain failed_attempts must be a list')
    out = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict) or set(item.keys()) != _FAILED_ATTEMPT_FIELDS:
            raise e4.DualRateContractError('chain failed attempt fields missing/extra')
        root = Path(item['root'])
        if not root.is_absolute() or root.is_symlink() or root.resolve() != root:
            raise e4.DualRateContractError('chain failed attempt root absolute/symlink rejected')
        if root == target_root or str(root).startswith(str(target_root) + os.sep) or \
                str(target_root).startswith(str(root) + os.sep):
            raise e4.DualRateContractError('chain failed attempt root overlaps target root')
        if root.name != item['tag'] or root.name in seen:
            raise e4.DualRateContractError('chain failed attempt tag/duplicate invalid')
        seen.add(root.name)
        # A failed attempt lives under the approved source deployment root.
        try:
            root.parent.parent.parent.parent.relative_to(Path(chain['source_deployment_root']))
        except Exception as exc:
            raise e4.DualRateContractError('chain failed attempt escapes source deployment') from exc
        anchor_p = root / 'launch_anchor.json'
        if not anchor_p.is_file() or anchor_p.is_symlink():
            raise e4.DualRateContractError('chain failed attempt anchor missing/alias')
        if _sha_file(anchor_p) != _require_sha(item['anchor_sha256'], 'failed attempt anchor'):
            raise e4.DualRateContractError('chain failed attempt anchor hash mismatch')
        marker = str(item.get('terminal_marker'))
        if marker not in ('FAILED', 'STOP', 'INTERRUPTED'):
            raise e4.DualRateContractError('chain failed attempt terminal_marker invalid')
        term_p = root / marker
        if not term_p.is_file() or term_p.is_symlink():
            raise e4.DualRateContractError('chain failed attempt terminal marker missing/alias')
        if _sha_file(term_p) != _require_sha(item['terminal_sha256'], 'failed attempt terminal'):
            raise e4.DualRateContractError('chain failed attempt terminal hash mismatch')
        anchor = _read_json(anchor_p)
        a_ep = float(anchor['created_epoch'])
        t_ep = e4._iso_utc_epoch(anchor.get('created_at'), 'failed attempt anchor created_at')
        if not math.isclose(a_ep, t_ep, rel_tol=0, abs_tol=1.0):
            raise e4.DualRateContractError('chain failed attempt anchor epoch inconsistent')
        if not math.isclose(a_ep, float(item.get('anchor_created_epoch', -1)), rel_tol=0, abs_tol=1.0):
            raise e4.DualRateContractError('chain failed attempt anchor epoch mismatch')
        term_ep = float(term_p.stat().st_mtime)
        if not math.isclose(term_ep, float(item.get('terminal_epoch', -1)), rel_tol=0, abs_tol=2.0):
            raise e4.DualRateContractError('chain failed attempt terminal epoch mismatch')
        elapsed = max(0.0, term_ep - a_ep)
        if not math.isclose(elapsed, float(item.get('elapsed_s', -1)), rel_tol=0, abs_tol=2.0):
            raise e4.DualRateContractError('chain failed attempt elapsed mismatch')
        out.append({**item, 'elapsed_s': elapsed})
    return out


def validate_chain_handoff(root, chain, *, approval, parsed_approval,
                           runtime_info, prepared):
    root = Path(root)
    if not isinstance(chain, dict):
        raise e4.DualRateContractError('owner_approval.json chain_handoff must be object')
    keys = set(chain.keys())
    if not CHAIN_FIELDS.issubset(keys) or not keys.issubset(CHAIN_FIELDS | CHAIN_OPTIONAL_FIELDS):
        raise e4.DualRateContractError(
            'owner_approval.json chain_handoff fields missing/extra: '
            f'missing={sorted(CHAIN_FIELDS - keys)} extra={sorted(keys - CHAIN_FIELDS - CHAIN_OPTIONAL_FIELDS)}')
    if chain.get('schema') != CHAIN_SCHEMA:
        raise e4.DualRateContractError('chain_handoff schema mismatch')
    if parsed_approval['approved_stop_after'] != 'full':
        raise e4.DualRateContractError('chain target approval must authorize full only')
    _validate_root_whitelist(chain, root, runtime_info)
    _, target_commit, target_tree = git_identity(runtime_info['deployment_root'])
    if chain.get('target_commit') != target_commit or target_commit != parsed_approval['approved_commit'].lower():
        raise e4.DualRateContractError('chain target commit mismatch')
    if chain.get('target_tree') != target_tree:
        raise e4.DualRateContractError('chain target tree mismatch')
    if chain.get('target_deployment_root') != str(Path(runtime_info['deployment_root']).resolve()):
        raise e4.DualRateContractError('chain target deployment root mismatch')
    if not isinstance(prepared, dict) or prepared.get('tag') != root.name:
        raise e4.DualRateContractError('chain target prepared tag mismatch')

    fit_root = Path(chain['fit_root'])
    c_root = Path(chain['c_root'])
    src_dep = Path(chain['source_deployment_root'])
    # Root/tag exact naming checks
    if fit_root.name != chain.get('fit_tag') or c_root.name != chain.get('c_tag'):
        raise e4.DualRateContractError('chain fit/C tag/root naming mismatch')
    for key in ('fit_tag', 'c_tag'):
        if re.fullmatch(e4.DUAL_RATE_TAG_RE, str(chain.get(key))) is None:
            raise e4.DualRateContractError(f'chain {key} invalid')

    # Source deployment original-code subprocess validation (same old commit for fit+C)
    fit_src = validate_source_via_original(src_dep, fit_root, 'fit')
    c_src = validate_source_via_original(src_dep, c_root, 'bc_eval')
    for label, src in (('fit', fit_src), ('c', c_src)):
        if src.get('deployment_root') != str(src_dep.resolve()):
            raise e4.DualRateContractError(f'chain {label} source deployment root mismatch')
        if src.get('git_commit') != chain.get(f'{label}_commit'):
            raise e4.DualRateContractError(f'chain {label} commit mismatch')
        if src.get('git_tree') != chain.get(f'{label}_tree'):
            raise e4.DualRateContractError(f'chain {label} tree mismatch')
        if src.get('tag') != chain.get(f'{label}_tag'):
            raise e4.DualRateContractError(f'chain {label} tag mismatch')
        if src.get('root') != str((fit_root if label == 'fit' else c_root).resolve()):
            raise e4.DualRateContractError(f'chain {label} root mismatch')
        if src.get('anchor_sha256') != _require_sha(chain.get(f'{label}_anchor_sha256'), f'{label} anchor'):
            raise e4.DualRateContractError(f'chain {label} anchor hash mismatch')
        if src.get('stop_sha256') != _require_sha(chain.get(f'{label}_stop_sha256'), f'{label} stop'):
            raise e4.DualRateContractError(f'chain {label} stop hash mismatch')
        if not math.isclose(float(src['anchor_created_epoch']),
                            float(chain.get(f'{label}_anchor_created_epoch', -1)),
                            rel_tol=0, abs_tol=1e-3):
            raise e4.DualRateContractError(f'chain {label} anchor epoch mismatch')
        if not math.isclose(float(src['stop_epoch']),
                            float(chain.get(f'{label}_stop_epoch', -1)),
                            rel_tol=0, abs_tol=1e-3):
            raise e4.DualRateContractError(f'chain {label} stop epoch mismatch')
        if not math.isclose(float(src['elapsed_s']),
                            float(chain.get(f'{label}_elapsed_s', -1)),
                            rel_tol=0, abs_tol=1e-3):
            raise e4.DualRateContractError(f'chain {label} elapsed mismatch')
        if src.get('inputs_sha256') != _require_sha(chain.get(f'{label}_inputs_sha256'), f'{label} inputs'):
            raise e4.DualRateContractError(f'chain {label} inputs digest mismatch')
        if src.get('experiment_digests') != chain.get(f'{label}_experiment_digests'):
            raise e4.DualRateContractError(f'chain {label} experiment digests mismatch')
        expected_stage = 'fit' if label == 'fit' else 'bc_eval'
        if src.get('approved_commit') != src.get('git_commit') or \
                src.get('approved_stop_after') != expected_stage:
            raise e4.DualRateContractError(f'chain {label} source approval stage mismatch')
    if fit_src['approved_stop_after'] != 'fit' or c_src['approved_stop_after'] != 'bc_eval':
        raise e4.DualRateContractError('chain source approval stage mismatch')
    if fit_src['git_commit'] != c_src['git_commit'] or fit_src['git_tree'] != c_src['git_tree']:
        raise e4.DualRateContractError('chain fit/C source commit/tree mismatch')
    if fit_src['artifact_digests'] != chain.get('artifact_digests'):
        raise e4.DualRateContractError('chain 14-artifact digests mismatch')
    if fit_src.get('group') != c_src.get('group'):
        raise e4.DualRateContractError('chain fit/C BC group mismatch')
    if c_src.get('c_handoff_verified_sha256') != _require_sha(
            chain.get('c_handoff_verified_sha256'), 'c_handoff_verified_sha256'):
        raise e4.DualRateContractError('chain C handoff receipt hash mismatch')
    if c_src.get('c_eval_evidence_digests') != chain.get('c_eval_evidence_digests'):
        raise e4.DualRateContractError('chain C raw eval evidence digests mismatch')
    if not isinstance(chain.get('c_eval_evidence_digests'), dict) or \
            set(chain['c_eval_evidence_digests']) != set(e4.DUAL_RATE_ARMS):
        raise e4.DualRateContractError('chain c_eval_evidence_digests arms mismatch')
    # Independently verify D4 on C source evidence
    for arm in e4.DUAL_RATE_ARMS:
        _check_d4_from_source_eval(c_src['c_eval'][arm], arm)
        expected_files = set(chain['c_eval_evidence_digests'][arm])
        required = set(_EVAL_FILES)
        if expected_files != required:
            raise e4.DualRateContractError(f'chain C eval evidence files incomplete/extra: {arm}')
    if fit_src['elapsed_s'] >= fit_src['wall_cap_hours'] * 3600.0:
        raise e4.DualRateTimeoutError('chain fit source elapsed reached cap')
    if c_src['elapsed_s'] >= c_src['wall_cap_hours'] * 3600.0 or c_src['wall_cap_hours'] > 2.0 + 1e-9:
        raise e4.DualRateTimeoutError('chain C elapsed/cap invalid')
    # Source config compatibility against target prepared configs
    cfg_digests = _validate_source_configs_against_target(
        fit_root, c_root, root, src_dep,
        Path(runtime_info['deployment_root']).resolve())
    if cfg_digests['fit'] != chain.get('fit_experiment_digests') or \
            cfg_digests['c'] != chain.get('c_experiment_digests') or \
            cfg_digests['target'] != chain.get('target_experiment_digests'):
        raise e4.DualRateContractError('chain config digests mismatch')
    target_inputs = _read_json(root / 'inputs.json')
    if e4.canonical_json_sha256(target_inputs) != _require_sha(
            chain.get('target_inputs_sha256'), 'target_inputs_sha256'):
        raise e4.DualRateContractError('chain target inputs digest mismatch')
    # Cross-commit reviewed diff allowlist
    changed = [x for x in _run_git(_git_toplevel(runtime_info['deployment_root']),
                                   'diff', '--name-only', fit_src['git_commit'],
                                   target_commit).splitlines() if x.strip()]
    if sorted(changed) != sorted(chain.get('approved_changed_paths') or []):
        raise e4.DualRateContractError(
            f'chain approved_changed_paths differ from actual git diff: {changed}')
    if not set(changed).issubset(REVIEWED_CHANGED_PATHS):
        raise e4.DualRateContractError(
            f'chain diff includes unreviewed paths: {sorted(set(changed) - REVIEWED_CHANGED_PATHS)}')
    if _run_git(_git_toplevel(runtime_info['deployment_root']),
                'merge-base', '--is-ancestor', fit_src['git_commit'], target_commit) is None:
        # merge-base returns empty stdout on success; command failure raises above
        pass
    probe = _validate_probe(chain, root, runtime_info)
    failed_attempts = _validate_failed_attempts(chain, root, runtime_info)
    failed_consumed = sum(float(x['elapsed_s']) for x in failed_attempts)
    consumed = float(fit_src['elapsed_s']) + float(c_src['elapsed_s']) + failed_consumed + (
        float(probe['elapsed_s']) if probe is not None else 0.0)
    cumulative_hours = chain.get('cumulative_total_hours')
    if not _finite(cumulative_hours) or float(cumulative_hours) <= 0:
        raise e4.DualRateContractError('chain cumulative_total_hours invalid')
    if chain.get('inter_stage_wait_policy') not in WAIT_POLICIES:
        raise e4.DualRateContractError('chain inter_stage_wait_policy invalid')
    total_s = float(cumulative_hours) * 3600.0
    stage_s = float(parsed_approval['wall_cap_hours']) * 3600.0
    remaining = total_s - consumed
    if remaining <= 0:
        raise e4.DualRateTimeoutError('chain cumulative budget exhausted')
    effective = min(stage_s, remaining)
    return {
        'schema': CHAIN_SCHEMA,
        'fit_tag': fit_src['tag'], 'fit_root': str(fit_root.resolve()),
        'fit_commit': fit_src['git_commit'], 'fit_tree': fit_src['git_tree'],
        'fit_anchor_sha256': fit_src['anchor_sha256'],
        'fit_stop_sha256': fit_src['stop_sha256'],
        'fit_anchor_created_epoch': fit_src['anchor_created_epoch'],
        'fit_stop_epoch': fit_src['stop_epoch'],
        'fit_elapsed_s': fit_src['elapsed_s'],
        'fit_inputs_sha256': fit_src['inputs_sha256'],
        'fit_experiment_digests': fit_src['experiment_digests'],
        'c_tag': c_src['tag'], 'c_root': str(c_root.resolve()),
        'c_commit': c_src['git_commit'], 'c_tree': c_src['git_tree'],
        'c_anchor_sha256': c_src['anchor_sha256'],
        'c_stop_sha256': c_src['stop_sha256'],
        'c_anchor_created_epoch': c_src['anchor_created_epoch'],
        'c_stop_epoch': c_src['stop_epoch'],
        'c_elapsed_s': c_src['elapsed_s'],
        'c_inputs_sha256': c_src['inputs_sha256'],
        'c_experiment_digests': c_src['experiment_digests'],
        'c_handoff_verified_sha256': c_src['c_handoff_verified_sha256'],
        'c_eval_evidence_digests': c_src['c_eval_evidence_digests'],
        'artifact_digests': fit_src['artifact_digests'],
        'c_eval_source': c_src['c_eval'],
        'source_bc_group': fit_src['group'],
        'target_commit': target_commit, 'target_tree': target_tree,
        'target_inputs_sha256': chain['target_inputs_sha256'],
        'target_experiment_digests': chain['target_experiment_digests'],
        'source_deployment_root': str(src_dep.resolve()),
        'target_deployment_root': str(Path(runtime_info['deployment_root']).resolve()),
        'approved_changed_paths': sorted(changed),
        'source_consumed_s': float(fit_src['elapsed_s']) + float(c_src['elapsed_s']),
        'failed_attempts_consumed_s': float(failed_consumed),
        'failed_attempts': failed_attempts,
        'probe_consumed_s': float(probe['elapsed_s']) if probe is not None else 0.0,
        'probe': probe,
        'cumulative_total_s': total_s,
        'target_stage_cap_s': stage_s,
        'effective_wall_cap_s': float(effective),
        'limited_by': 'stage' if stage_s <= remaining else 'cumulative',
        'inter_stage_wait_policy': chain['inter_stage_wait_policy'],
        'target_root': str(root.resolve()),
    }


def chain_timing(info, *, anchor=None, now=None):
    if not isinstance(info, dict) or info.get('schema') != CHAIN_SCHEMA:
        raise e4.DualRateContractError('chain timing info missing')
    consumed = (float(info['source_consumed_s'])
                + float(info.get('failed_attempts_consumed_s', 0.0))
                + float(info['probe_consumed_s']))
    total = float(info['cumulative_total_s'])
    stage = float(info['target_stage_cap_s'])
    remaining = total - consumed
    if remaining <= 0:
        raise e4.DualRateTimeoutError('chain cumulative budget exhausted')
    effective = min(stage, remaining)
    return {
        'source_consumed_s': consumed,
        'failed_attempts_consumed_s': float(info.get('failed_attempts_consumed_s', 0.0)),
        'cumulative_total_s': total,
        'target_stage_cap_s': stage,
        'remaining_total_s': remaining,
        'effective_wall_cap_s': effective,
        'limited_by': 'stage' if stage <= remaining else 'cumulative',
        'inter_stage_wait_policy': info['inter_stage_wait_policy'],
    }


def chain_anchor_payload(info, timing):
    return {
        'schema': CHAIN_SCHEMA,
        'fit_tag': info['fit_tag'], 'fit_root': info['fit_root'],
        'fit_commit': info['fit_commit'], 'fit_tree': info['fit_tree'],
        'fit_anchor_sha256': info['fit_anchor_sha256'],
        'fit_stop_sha256': info['fit_stop_sha256'],
        'c_tag': info['c_tag'], 'c_root': info['c_root'],
        'c_commit': info['c_commit'], 'c_tree': info['c_tree'],
        'c_anchor_sha256': info['c_anchor_sha256'],
        'c_stop_sha256': info['c_stop_sha256'],
        'c_handoff_verified_sha256': info['c_handoff_verified_sha256'],
        'artifact_digests_sha256': e4.canonical_json_sha256(info['artifact_digests']),
        'c_eval_evidence_digests_sha256': e4.canonical_json_sha256(info['c_eval_evidence_digests']),
        'source_consumed_s': float(timing['source_consumed_s']),
        'failed_attempts_consumed_s': float(timing.get('failed_attempts_consumed_s', 0.0)),
        'probe_consumed_s': float(info['probe_consumed_s']),
        'cumulative_total_s': float(timing['cumulative_total_s']),
        'target_stage_cap_s': float(timing['target_stage_cap_s']),
        'effective_wall_cap_s': float(timing['effective_wall_cap_s']),
        'limited_by': timing['limited_by'],
        'inter_stage_wait_policy': timing['inter_stage_wait_policy'],
    }


def chain_anchor_equal(actual, expected):
    if not isinstance(actual, dict) or set(actual.keys()) != set(expected):
        return False
    for k, want in expected.items():
        got = actual.get(k)
        if isinstance(want, str):
            if not isinstance(got, str) or got != want:
                return False
        else:
            if not _finite(got) or not math.isclose(float(got), float(want),
                                                     rel_tol=0, abs_tol=1e-3):
                return False
    return True


def validate_chain_fresh_target(root, info, *, allow_launch_markers=False):
    root = Path(root)
    allowed_root = {
        'prepared.json', 'inputs.json', 'gate.ok', 'fingerprint.json',
        'owner_approval.json', 'criteria.json', 'run.lock',
    }
    if allow_launch_markers:
        allowed_root |= {
            'launch_anchor.json', 'started', 'launched',
            'supervisor_heartbeat.json', 'elapsed_cumulative.json',
        }
    unexpected = []
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            unexpected.append(rel + ' (symlink)')
            continue
        if path.is_dir():
            if rel not in ('F', 'R'):
                unexpected.append(rel + '/')
            continue
        if rel in allowed_root:
            continue
        parts = rel.split('/')
        if len(parts) == 2 and parts[0] in e4.DUAL_RATE_ARMS and parts[1] == 'experiment.yaml':
            continue
        unexpected.append(rel)
    if unexpected:
        raise e4.DualRateContractError(
            'chain target pre-import state is not clean: ' + ', '.join(unexpected[:8]))
    return True


def copy_verified_file(src, dst, expected_sha):
    src = Path(src)
    dst = Path(dst)
    if src.is_symlink() or not src.is_file():
        raise e4.DualRateContractError(f'chain source file missing/alias: {src}')
    if dst.is_symlink() or dst.exists():
        raise e4.DualRateContractError(f'chain target file already exists: {dst}')
    if _sha_file(src) != expected_sha:
        raise e4.DualRateContractError(f'chain source file digest mismatch: {src}')
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f'.{dst.name}.{os.getpid()}.chain.tmp')
    if tmp.exists() or tmp.is_symlink():
        raise e4.DualRateContractError(f'chain temp file exists: {tmp}')
    with tmp.open('xb') as f:
        f.write(src.read_bytes())
        f.flush()
        os.fsync(f.fileno())
    if _sha_file(tmp) != expected_sha:
        raise e4.DualRateContractError(f'chain copied temp digest mismatch: {tmp}')
    os.replace(tmp, dst)
    if dst.is_symlink() or _sha_file(dst) != expected_sha:
        raise e4.DualRateContractError(f'chain copied target digest mismatch: {dst}')
    try:
        if dst.stat().st_ino == src.stat().st_ino and dst.stat().st_dev == src.stat().st_dev:
            raise e4.DualRateContractError(f'chain target hardlinked to source: {dst}')
    except OSError:
        pass
    return dst


def validate_chain_source_unchanged(info):
    fit_root = Path(info['fit_root'])
    c_root = Path(info['c_root'])
    # Recheck anchor/stop/artifacts and raw eval hashes on both sources; no writes.
    if _sha_file(fit_root / 'launch_anchor.json') != info['fit_anchor_sha256']:
        raise e4.DualRateContractError('chain fit source anchor changed')
    if _sha_file(fit_root / 'stage_stop.json') != info['fit_stop_sha256']:
        raise e4.DualRateContractError('chain fit source stop changed')
    if _sha_file(c_root / 'launch_anchor.json') != info['c_anchor_sha256']:
        raise e4.DualRateContractError('chain C source anchor changed')
    if _sha_file(c_root / 'stage_stop.json') != info['c_stop_sha256']:
        raise e4.DualRateContractError('chain C source stop changed')
    if _sha_file(c_root / 'handoff_verified.json') != info['c_handoff_verified_sha256']:
        raise e4.DualRateContractError('chain C handoff receipt changed')
    for arm in e4.DUAL_RATE_ARMS:
        for name, digest in info['artifact_digests'][arm].items():
            p = fit_root / arm / name
            if p.is_symlink() or not p.is_file() or _sha_file(p) != digest:
                raise e4.DualRateContractError(f'chain fit source artifact changed: {arm}/{name}')
        for rel, digest in info['c_eval_evidence_digests'][arm].items():
            p = c_root / arm / rel
            if p.is_symlink() or not p.is_file() or _sha_file(p) != digest:
                raise e4.DualRateContractError(f'chain C source eval evidence changed: {arm}/{rel}')
    return True


def build_chain_receipt(root, info, *, c_eval_mode, c_eval_target_digests,
                        c_eval_consistency, created_at):
    timing = chain_timing(info)
    return {
        'schema': CHAIN_RECEIPT_SCHEMA,
        'target_tag': Path(root).name,
        'target_commit': info['target_commit'],
        'target_tree': info['target_tree'],
        'fit_tag': info['fit_tag'], 'fit_root': info['fit_root'],
        'fit_commit': info['fit_commit'], 'fit_tree': info['fit_tree'],
        'fit_anchor_sha256': info['fit_anchor_sha256'],
        'fit_stop_sha256': info['fit_stop_sha256'],
        'c_tag': info['c_tag'], 'c_root': info['c_root'],
        'c_commit': info['c_commit'], 'c_tree': info['c_tree'],
        'c_anchor_sha256': info['c_anchor_sha256'],
        'c_stop_sha256': info['c_stop_sha256'],
        'c_handoff_verified_sha256': info['c_handoff_verified_sha256'],
        'artifact_digests': info['artifact_digests'],
        'c_eval_evidence_digests': info['c_eval_evidence_digests'],
        'c_eval_mode': c_eval_mode,
        'c_eval_target_digests': c_eval_target_digests,
        'c_eval_consistency': c_eval_consistency,
        'source_consumed_s': timing['source_consumed_s'],
        'failed_attempts_consumed_s': timing.get('failed_attempts_consumed_s', 0.0),
        'probe_consumed_s': float(info['probe_consumed_s']),
        'cumulative_total_s': timing['cumulative_total_s'],
        'target_stage_cap_s': timing['target_stage_cap_s'],
        'effective_wall_cap_s': timing['effective_wall_cap_s'],
        'limited_by': timing['limited_by'],
        'inter_stage_wait_policy': timing['inter_stage_wait_policy'],
        'created_at': created_at,
    }


def validate_chain_receipt(root, info, *, require=True):
    root = Path(root)
    path = root / 'chain_verified.json'
    if not path.is_file():
        if require:
            raise e4.DualRateContractError('missing chain_verified.json before full execution')
        return None
    if path.is_symlink():
        raise e4.DualRateContractError('chain_verified.json must not be symlink')
    try:
        data = _read_json(path)
    except Exception as exc:
        raise e4.DualRateContractError('invalid chain_verified.json') from exc
    if not isinstance(data, dict) or set(data.keys()) != CHAIN_RECEIPT_FIELDS:
        raise e4.DualRateContractError('chain_verified.json fields incomplete/extra')
    if data.get('schema') != CHAIN_RECEIPT_SCHEMA or data.get('target_tag') != root.name:
        raise e4.DualRateContractError('chain receipt schema/tag mismatch')
    for key in ('target_commit', 'target_tree', 'fit_tag', 'fit_root', 'fit_commit',
                'fit_tree', 'fit_anchor_sha256', 'fit_stop_sha256',
                'c_tag', 'c_root', 'c_commit', 'c_tree', 'c_anchor_sha256',
                'c_stop_sha256', 'c_handoff_verified_sha256'):
        if data.get(key) != info.get(key):
            raise e4.DualRateContractError(f'chain receipt {key} mismatch')
    if data.get('artifact_digests') != info.get('artifact_digests'):
        raise e4.DualRateContractError('chain receipt artifact digests mismatch')
    if data.get('c_eval_evidence_digests') != info.get('c_eval_evidence_digests'):
        raise e4.DualRateContractError('chain receipt C eval evidence digests mismatch')
    if data.get('c_eval_mode') not in ('adopted_verified', 'recomputed_target'):
        raise e4.DualRateContractError('chain receipt c_eval_mode invalid')
    if not isinstance(data.get('c_eval_target_digests'), dict):
        raise e4.DualRateContractError('chain receipt c_eval_target_digests invalid')
    anchor_p = root / 'launch_anchor.json'
    if not anchor_p.is_file() or anchor_p.is_symlink():
        raise e4.DualRateContractError('chain target launch_anchor.json missing/alias')
    anchor = _read_json(anchor_p)
    if anchor.get('tag') != root.name:
        raise e4.DualRateContractError('chain target anchor tag mismatch')
    expected_timing = chain_timing(info, anchor=anchor)
    expected_anchor = chain_anchor_payload(info, expected_timing)
    if not chain_anchor_equal(anchor.get('chain_handoff'), expected_anchor):
        raise e4.DualRateContractError('chain target anchor chain_handoff fields mismatch')
    for arm in e4.DUAL_RATE_ARMS:
        for name, digest in info['artifact_digests'][arm].items():
            p = root / arm / name
            if p.is_symlink() or not p.is_file() or _sha_file(p) != digest:
                raise e4.DualRateContractError(
                    f'chain target artifact missing/changed: {arm}/{name}')
            try:
                if p.stat().st_nlink > 1:
                    raise e4.DualRateContractError(
                        f'chain target artifact hardlinked/multiple links: {arm}/{name}')
            except OSError:
                pass
        for rel, digest in data['c_eval_target_digests'].get(arm, {}).items():
            p = root / arm / rel
            if p.is_symlink() or not p.is_file() or _sha_file(p) != digest:
                raise e4.DualRateContractError(
                    f'chain target eval evidence missing/changed: {arm}/{rel}')
    group = e4.verify_dual_rate_bc_group(root)
    if not e4._strict_json_equal(group, info['source_bc_group']):
        raise e4.DualRateContractError('chain target recomputed BC group differs from source')
    for arm in e4.DUAL_RATE_ARMS:
        ev = e4.verify_dual_rate_eval(root, arm, 'bc', require_marker=True)
        if data['c_eval_target_digests'].get(arm, {}).get('eval/bc.json') != ev['files'].get('eval/bc.json'):
            raise e4.DualRateContractError(f'chain target eval report digest mismatch: {arm}')
    return data
