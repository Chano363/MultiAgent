#!/usr/bin/env python3
"""ADR-141/142 probe-only online diagnostic run: prepare/preflight/activate/run/eval."""
import argparse
import hashlib
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
BASE = ROOT / 'outputs/checkpoints/formation_10kt_1plus108'
SOURCE_TAG = 'dual_rate_e_pair_s2_20261223_234500'
SOURCE_CKPT_REL = 'F/mappo_fleet_ep20_dec_ad2_cp_seed2.pt'
SOURCE_SHA = '49dfeb91ef1104193283d365021db7d3cb5c14a6b6f34db99cc2383f00861be9'
REFERENCE_TAG = 'dual_rate_e_pair_s2_20261225_014000'
PROBE_TAG_RE = re.compile(r'^probe_online_diag_s2_\d{8}_\d{6}$')
WALL_CAP_HOURS = 4.0
WALL_CAP_SECONDS = WALL_CAP_HOURS * 3600.0
DEFAULT_PREREG_DIR = Path('/mnt/d/Code/MultiAgent/traffic_rl_project/outputs/logs/review/t26_online_diag_prereg_20261225')


def sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def atomic_json(path, payload):
    path = Path(path)
    tmp = path.with_name(path.name + f'.tmp.{os.getpid()}')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, path)


def _root(tag):
    if not PROBE_TAG_RE.fullmatch(str(tag)):
        raise ValueError(f'invalid probe tag: {tag!r}')
    return BASE / tag


def _source_path():
    return BASE / SOURCE_TAG / SOURCE_CKPT_REL


def _reference_path(ep):
    return BASE / REFERENCE_TAG / 'F' / f'mappo_fleet_ep{int(ep)}_dec_ad2_cp_seed2.pt'


def cmd_prepare(args):
    import yaml
    from src.trainer import online_diag_probe as probe
    from src.trainer.config_schema import parse_experiment_yaml
    tag = args.tag
    root = _root(tag)
    if root.exists():
        raise RuntimeError(f'probe tag already exists: {root}')
    source = _source_path()
    if not source.is_file() or sha_file(source) != SOURCE_SHA:
        raise RuntimeError('source ep20 checkpoint missing/hash mismatch')
    ref_exp = BASE / REFERENCE_TAG / 'F' / 'experiment.yaml'
    if not ref_exp.is_file():
        raise RuntimeError(f'reference config missing: {ref_exp}')
    raw = yaml.safe_load(ref_exp.read_text(encoding='utf-8'))
    raw['name'] = f'{tag}_F'
    raw['dirs'] = {
        'checkpoint_dir': f'outputs/checkpoints/formation_10kt_1plus108/{tag}/F',
        'results_dir': f'outputs/checkpoints/formation_10kt_1plus108/{tag}/F/results',
        'figures_dir': f'outputs/checkpoints/formation_10kt_1plus108/{tag}/F/figures',
    }
    raw['probe_online_diag'] = True
    if int(raw.get('episodes', 0)) != 40:
        raise RuntimeError('reference config episodes must be 40')
    if raw.get('reward_pilot') is not True or raw.get('reward_pilot_parallel') is not True \
            or raw.get('decision_trace') is not True:
        raise RuntimeError('reference reward/decision trace flags mismatch')
    arm = root / 'F'
    arm.mkdir(parents=True)
    (arm / 'results').mkdir()
    (arm / 'figures').mkdir()
    exp_path = arm / 'experiment.yaml'
    exp_path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True),
                        encoding='utf-8')
    cfg = parse_experiment_yaml(exp_path)
    prereg_dir = Path(args.prereg_dir)
    auth = {}
    for name in ('PRE_REGISTRATION.md', 'preregistration.json', 'ACCEPTANCE_APPROVAL.md'):
        p = prereg_dir / name
        if not p.is_file():
            raise RuntimeError(f'authorization/preregistration missing: {p}')
        auth[name] = {'path': str(p), 'sha256': sha_file(p)}
    old_refs = {}
    for ep in range(21, 41):
        p = _reference_path(ep)
        if not p.is_file():
            raise RuntimeError(f'old T26 reference checkpoint missing: {p}')
        old_refs[str(ep)] = {'path': str(p), 'sha256': sha_file(p)}
    marker = {
        'schema': 'probe_online_diag_only_marker_v1',
        'tag': tag, 'arm': 'F', 'probe_only': True, 'not_for_acceptance': True,
        'scope': 'ADR-141/142 online diagnostic run; no mechanism change; no gain claim; state not inherited',
    }
    atomic_json(root / 'PROBE_ONLY_NOT_FOR_ACCEPTANCE.json', marker)
    manifest = {
        'schema': probe.MANIFEST_SCHEMA,
        'tag': tag, 'arm': 'F', 'probe_only': True, 'not_for_acceptance': True,
        'adr': 'ADR-141/142',
        'source_checkpoint': str(source.resolve()),
        'source_checkpoint_sha256': SOURCE_SHA,
        'reference_tag': REFERENCE_TAG,
        'reference_experiment': str(ref_exp),
        'reference_experiment_sha256': sha_file(ref_exp),
        'experiment_yaml': str(exp_path),
        'experiment_yaml_sha256': sha_file(exp_path),
        'config_digest': probe.config_digest(cfg),
        'authorization_hashes': auth,
        'old_reference_checkpoints': old_refs,
        'planned_update_episodes': list(range(21, 41)),
        'wall_cap_hours': WALL_CAP_HOURS,
        'wall_cap_seconds': WALL_CAP_SECONDS,
        'prepared_at_epoch': time.time(),
    }
    atomic_json(root / 'probe_manifest.json', manifest)
    print(json.dumps({'prepared': str(root), 'config_digest': manifest['config_digest'],
                      'experiment_yaml_sha256': manifest['experiment_yaml_sha256']}, indent=2))
    return 0


def _validate_source_complete(path):
    import torch
    problems = []
    ck = torch.load(str(path), map_location='cpu', weights_only=False)
    if not isinstance(ck, dict):
        return ['checkpoint not a dict'], {}
    for key in ('policy_state_dict', 'value_state_dict', 'optimizer_state_dict',
                'training_step', 'value_norm_mean', 'value_norm_std', 'value_norm_count',
                'reward_rms_mean', 'reward_rms_var', 'reward_rms_count',
                'np_rng_state', 'py_rng_state', 'torch_rng_state',
                'dual_rate_signature', 'fast_chase'):
        if key not in ck:
            problems.append(f'missing top-level {key}')
    if ck.get('training_step') != 20:
        problems.append(f"training_step={ck.get('training_step')} != 20")
    if not (float(ck.get('value_norm_count', 0) or 0) > 0):
        problems.append('slow value_norm_count not positive')
    if not (float(ck.get('reward_rms_count', 0) or 0) > 0):
        problems.append('slow reward_rms_count not positive')
    sig = ck.get('dual_rate_signature') or {}
    if sig.get('supply') != 'learned':
        problems.append('dual_rate_signature supply != learned')
    fc = ck.get('fast_chase')
    if not isinstance(fc, dict):
        problems.append('fast_chase missing/not dict')
        fc = {}
    for key in ('model_signature', 'fast_policy_state_dict', 'fast_value_state_dict',
                'fast_optimizer_state_dict', 'fast_training_step',
                'fast_value_norm_mean', 'fast_value_norm_std', 'fast_value_norm_count',
                'fast_reward_rms_mean', 'fast_reward_rms_var', 'fast_reward_rms_count',
                'fast_torch_rng_state', 'fast_np_rng_state'):
        if key not in fc:
            problems.append(f'fast_chase missing {key}')
    if fc.get('fast_training_step') != 20:
        problems.append(f"fast_training_step={fc.get('fast_training_step')} != 20")
    if not (float(fc.get('fast_value_norm_count', 0) or 0) > 0):
        problems.append('fast value_norm_count not positive')
    if not (float(fc.get('fast_reward_rms_count', 0) or 0) > 0):
        problems.append('fast reward_rms_count not positive')
    if not isinstance(ck.get('optimizer_state_dict'), dict) or not ck.get('optimizer_state_dict'):
        problems.append('slow optimizer state empty')
    if not isinstance(fc.get('fast_optimizer_state_dict'), dict) or not fc.get('fast_optimizer_state_dict'):
        problems.append('fast optimizer state empty')
    def check_tensors(obj, where):
        if torch.is_tensor(obj):
            if not torch.isfinite(obj).all():
                problems.append(f'non-finite tensor in {where}')
        elif isinstance(obj, dict):
            for k, v in obj.items():
                check_tensors(v, f'{where}.{k}')
        elif isinstance(obj, (list, tuple)):
            for i, v in enumerate(obj):
                check_tensors(v, f'{where}[{i}]')
    check_tensors(ck.get('policy_state_dict'), 'policy')
    check_tensors(ck.get('value_state_dict'), 'value')
    check_tensors(ck.get('fast_chase', {}).get('fast_policy_state_dict'), 'fast_policy')
    check_tensors(ck.get('fast_chase', {}).get('fast_value_state_dict'), 'fast_value')
    meta = ck.get('metadata') or {}
    if meta.get('done_ep') != 20:
        problems.append(f"metadata.done_ep={meta.get('done_ep')} != 20")
    summary = {
        'path': str(path), 'sha256': sha_file(path),
        'training_step': ck.get('training_step'),
        'fast_training_step': fc.get('fast_training_step'),
        'slow_value_norm_mean': ck.get('value_norm_mean'),
        'slow_value_norm_std': ck.get('value_norm_std'),
        'slow_value_norm_count': ck.get('value_norm_count'),
        'fast_value_norm_mean': fc.get('fast_value_norm_mean'),
        'fast_value_norm_std': fc.get('fast_value_norm_std'),
        'fast_value_norm_count': fc.get('fast_value_norm_count'),
        'slow_reward_rms_mean': ck.get('reward_rms_mean'),
        'fast_reward_rms_mean': fc.get('fast_reward_rms_mean'),
        'has_all_rng': all(k in ck for k in ('np_rng_state', 'py_rng_state', 'torch_rng_state'))
        and all(k in fc for k in ('fast_torch_rng_state', 'fast_np_rng_state')),
    }
    return problems, summary


def cmd_preflight(args):
    from src.trainer import online_diag_probe as probe
    from src.trainer.config_schema import parse_experiment_yaml
    root = _root(args.tag)
    checks = {}
    problems = []
    manifest = read_json(root / 'probe_manifest.json')
    if manifest.get('schema') != probe.MANIFEST_SCHEMA or manifest.get('tag') != args.tag:
        problems.append('manifest schema/tag mismatch')
    exp_path = root / 'F' / 'experiment.yaml'
    cfg = parse_experiment_yaml(exp_path)
    checks['experiment_hash_ok'] = sha_file(exp_path) == manifest.get('experiment_yaml_sha256')
    checks['config_digest_ok'] = probe.config_digest(cfg) == manifest.get('config_digest')
    if not checks['experiment_hash_ok'] or not checks['config_digest_ok']:
        problems.append('experiment/config digest mismatch')
    source = _source_path()
    checks['source_hash_ok'] = source.is_file() and sha_file(source) == SOURCE_SHA
    if not checks['source_hash_ok']:
        problems.append('source ep20 hash mismatch')
    source_problems, source_summary = _validate_source_complete(source)
    checks['source_complete_state_ok'] = not source_problems
    if source_problems:
        problems.extend(['source_state: ' + x for x in source_problems])
    old_refs = manifest.get('old_reference_checkpoints') or {}
    old_ok = True
    old_mismatch = []
    for ep in range(21, 41):
        rec = old_refs.get(str(ep))
        p = _reference_path(ep)
        if not rec or not p.is_file() or sha_file(p) != rec.get('sha256'):
            old_ok = False
            old_mismatch.append(ep)
    checks['old_reference_checkpoints_ok'] = old_ok
    if not old_ok:
        problems.append(f'old reference checkpoint hash mismatch at {old_mismatch[:5]}')
    auth = manifest.get('authorization_hashes') or {}
    auth_ok = True
    for name, rec in auth.items():
        p = Path(rec.get('path', ''))
        if not p.is_file() or sha_file(p) != rec.get('sha256'):
            auth_ok = False
            problems.append(f'authorization/prereg file missing/changed: {name}')
    checks['authorization_hashes_ok'] = auth_ok
    inv_path = Path(args.invariance_result)
    inv = read_json(inv_path) if inv_path.is_file() else None
    checks['invariance_result_ok'] = bool(
        isinstance(inv, dict) and inv.get('all_pass') is True
        and inv.get('trajectory_equal') is True and inv.get('rng_equal') is True
        and inv.get('weights_and_optimizer_equal') is True
        and inv.get('context_fields_ok') is True and inv.get('update_diag_ok') is True)
    if not checks['invariance_result_ok']:
        problems.append('fixed-sample neutrality/field test not all_pass')
    no_stop_markers = not any((root / name).exists() for name in ('FAILED', 'STOP', 'PROBE_FINISHED'))
    checks['no_terminal_markers_before_launch'] = no_stop_markers
    if not no_stop_markers:
        problems.append('terminal marker already exists before launch')
    result = {
        'schema': 'probe_online_diag_preflight_v1',
        'tag': args.tag, 'probe_only': True, 'not_for_acceptance': True,
        'checks': checks,
        'authorization_hashes': auth,
        'source_checkpoint': source_summary,
        'old_reference_episodes_verified': list(range(21, 41)) if old_ok else [],
        'invariance_result': {
            'path': str(inv_path), 'sha256': sha_file(inv_path) if inv_path.is_file() else None},
        'problems': problems,
        'all_checks_pass': len(problems) == 0,
        'checked_at_epoch': time.time(),
    }
    atomic_json(root / 'probe_preflight_ok.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


def cmd_activate(args):
    root = _root(args.tag)
    pre = read_json(root / 'probe_preflight_ok.json')
    if pre.get('all_checks_pass') is not True:
        raise RuntimeError('preflight not passed; refusing activate')
    rb_path = Path(args.closer_readback)
    rb = read_json(rb_path)
    hb = rb.get('heartbeat') or {}
    settings = rb.get('resolved_settings') or {}
    vr = rb.get('verify_register_script') or {}
    checks = {
        'heartbeat_rc': hb.get('heartbeat_rc'),
        'heartbeat_terminal': hb.get('terminal'),
        'settings_all_pass': vr.get('all_pass'),
        'task_registered': bool(rb.get('task_name')),
        'task_state': rb.get('state'),
        'triggers': rb.get('triggers'),
        'resolved_settings': settings,
    }
    if hb.get('heartbeat_rc') != 0 or hb.get('terminal') is not None \
            or vr.get('all_pass') is not True or not rb.get('task_name'):
        raise RuntimeError(f'closer registration/heartbeat invalid: {checks}')
    closer = {
        'schema': 'probe_online_diag_closer_registration_v1',
        'tag': args.tag, 'task_registered': True, 'task_name': rb.get('task_name'),
        'settings_all_pass': True, 'heartbeat_rc': 0,
        'registration_readback_path': str(rb_path),
        'registration_readback_sha256': sha_file(rb_path),
        'checks': checks,
    }
    atomic_json(root / 'probe_closer_registration.json', closer)
    (root / 'gate.ok').write_text('probe online diagnostic preflight passed\n', encoding='utf-8')
    anchor = {
        'schema': 'probe_online_diag_launch_anchor_v1',
        'tag': args.tag, 'probe_only': True, 'not_for_acceptance': True,
        'created_epoch': time.time(),
        'wall_cap_s': WALL_CAP_SECONDS,
        'wall_cap_hours': WALL_CAP_HOURS,
    }
    atomic_json(root / 'launch_anchor.json', anchor)
    (root / 'launched').write_text(
        f'probe online diagnostic launched {time.strftime("%Y-%m-%dT%H:%M:%S%z")}\n',
        encoding='utf-8')
    print(json.dumps({'activated': str(root), 'anchor_epoch': anchor['created_epoch']}, indent=2))
    return 0


def _run_subprocess(cmd, *, log_prefix, wall_cap_s):
    log_prefix = Path(log_prefix)
    log_prefix.parent.mkdir(parents=True, exist_ok=True)
    out_p = log_prefix.with_suffix(log_prefix.suffix + '.out')
    err_p = log_prefix.with_suffix(log_prefix.suffix + '.err')
    start = time.monotonic()
    with open(out_p, 'wb') as fo, open(err_p, 'wb') as fe:
        p = subprocess.Popen(cmd, cwd=str(ROOT), stdout=fo, stderr=fe,
                             start_new_session=True)
        timed_out = False
        while p.poll() is None:
            if time.monotonic() - start > wall_cap_s:
                timed_out = True
                try:
                    os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                except Exception:
                    pass
                time.sleep(5)
                if p.poll() is None:
                    try:
                        os.killpg(os.getpgid(p.pid), signal.SIGKILL)
                    except Exception:
                        pass
                break
            time.sleep(2)
        rc = p.wait()
    return rc, timed_out, time.monotonic() - start, str(out_p), str(err_p)


def cmd_eval(args):
    import numpy as np
    from src.trainer import reward_pilot
    from src.trainer.dual_rate_e4 import audit_dual_rate_eval, check_eval_protocol
    from src.trainer.config_schema import parse_experiment_yaml
    root = _root(args.tag)
    exp = root / 'F' / 'experiment.yaml'
    cfg = parse_experiment_yaml(exp)
    ckpt = root / 'F' / 'mappo_fleet_ep40_dec_ad2_cp_seed2.pt'
    if not ckpt.is_file():
        raise RuntimeError(f'ep40 checkpoint missing: {ckpt}')
    out_dir = root / 'F' / 'eval' / 'fixed_ep40'
    if out_dir.exists():
        raise RuntimeError(f'probe eval output already exists: {out_dir}')
    cmd = [sys.executable, '-B', '-X', 'utf8',
           str(ROOT / 'scripts/probes/paired_reward_collector.py'),
           '--experiment', str(exp), '--checkpoint', str(ckpt),
           '--eval-seed', '0', '--fixed-speed', '60', '--max-steps', '45000',
           '--out-dir', str(out_dir)]
    rc, timed_out, elapsed, out_log, err_log = _run_subprocess(
        cmd, log_prefix=root / 'F' / 'results' / 'probe_eval', wall_cap_s=1800.0)
    if timed_out:
        raise RuntimeError('probe eval timed out')
    if rc != 0:
        raise RuntimeError(f'probe eval collector failed rc={rc}; logs={out_log},{err_log}')
    summary = reward_pilot.summarize(out_dir, cfg.env_cfg)
    protocol = check_eval_protocol(out_dir / 'result.json', 'F', env_cfg=cfg.env_cfg)
    if not protocol.get('ok'):
        raise RuntimeError(f'probe eval protocol failed: {protocol}')
    audit = audit_dual_rate_eval(
        out_dir, 'F', v_min=float(cfg.env_cfg.get('v_min', 11.111)),
        v_max=float(cfg.env_cfg.get('v_max', 20.833333333333332)))
    source_ep20_report = BASE / SOURCE_TAG / 'F' / 'eval' / 'fixed_ep20.json'
    if not source_ep20_report.is_file():
        raise RuntimeError('source ep20 fixed eval report missing for ADR-070 guardrail')
    src20 = read_json(source_ep20_report)
    src_band = float(src20['results']['decompose_M1_rl']['band_rate'])
    band_floor = 0.8 * src_band
    m = summary['results']['decompose_M1_rl']
    safety_ok = bool(
        summary.get('route_complete') and summary.get('completed')
        and 0.0 < float(m['peak_coupler_kN']) <= 1500.0
        and float(m['band_rate']) >= 0.90
        and int(m['rear_end_steps']) == 0
        and float(m['gap_min_m']) > 0.0)
    guard_ok = bool(float(m['band_rate']) >= band_floor)
    summary['probe_only'] = True
    summary['not_for_acceptance'] = True
    summary['protocol'] = protocol
    summary['request_to_output_audit'] = audit
    summary['adr070_guardrail'] = {
        'source_ep20_report': str(source_ep20_report),
        'source_ep20_band_rate': src_band,
        'band_floor_0p8x_source': band_floor,
        'ep40_band_rate': float(m['band_rate']),
        'band_ok': guard_ok,
        'safety_ok': safety_ok,
        'probe_only': True,
    }
    summary['probe_eval_elapsed_s'] = elapsed
    report_path = root / 'F' / 'eval' / 'fixed_ep40.json'
    atomic_json(report_path, summary)
    eval_receipt = {
        'schema': 'probe_online_diag_eval_receipt_v1',
        'tag': args.tag, 'probe_only': True, 'not_for_acceptance': True,
        'collector_rc': rc, 'elapsed_s': elapsed,
        'result_json': str(out_dir / 'result.json'),
        'trajectory_npz': str(out_dir / 'trajectory.npz'),
        'report': str(report_path),
        'metrics': {k: m.get(k) for k in (
            'reward', 'peak_coupler_kN', 'band_rate', 'rear_end_steps',
            'gap_err_mean_abs_m', 'gap_min_m', 'viol', 'safety_events')},
        'steps': summary.get('steps'), 'endpoint_m': summary.get('endpoint_m'),
        'route_complete': summary.get('route_complete'),
        'completed': summary.get('completed'),
        'adr070_guardrail': summary['adr070_guardrail'],
        'all_ok': bool(guard_ok and safety_ok),
    }
    atomic_json(root / 'probe_eval_receipt.json', eval_receipt)
    print(json.dumps(eval_receipt, ensure_ascii=False, indent=2))
    return 0 if (guard_ok and safety_ok) else 1


def cmd_run(args):
    root = _root(args.tag)
    source = _source_path()
    exp = root / 'F' / 'experiment.yaml'
    results_dir = root / 'F' / 'results'
    results_dir.mkdir(parents=True, exist_ok=True)
    if any((root / name).exists() for name in ('FAILED', 'STOP', 'PROBE_FINISHED')):
        raise RuntimeError('probe terminal marker already exists before run')
    anchor = read_json(root / 'launch_anchor.json')
    remaining = float(anchor['created_epoch']) + float(anchor['wall_cap_s']) - time.time()
    if remaining <= 0:
        (root / 'STOP').write_text('probe wall cap exhausted before launch\n', encoding='utf-8')
        return 4
    atomic_json(root / 'probe_run_started.json', {
        'schema': 'probe_online_diag_run_started_v1',
        'tag': args.tag, 'probe_only': True, 'not_for_acceptance': True,
        'pid': os.getpid(), 'started_epoch': time.time(),
        'started_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
    })
    cmd = [sys.executable, '-B', '-X', 'utf8', str(ROOT / 'run_training.py'),
           '--experiment', str(exp), '--resume', str(source), '--episodes', '40']
    rc, timed_out, elapsed, out_log, err_log = _run_subprocess(
        cmd, log_prefix=results_dir / 'probe_train', wall_cap_s=remaining)
    receipt = {
        'schema': 'probe_online_diag_train_receipt_v1',
        'tag': args.tag, 'probe_only': True, 'not_for_acceptance': True,
        'train_rc': rc, 'timed_out': timed_out, 'elapsed_s': elapsed,
        'stdout_log': out_log, 'stderr_log': err_log,
    }
    atomic_json(root / 'probe_train_receipt.json', receipt)
    if timed_out or rc != 0:
        (root / 'FAILED').write_text(
            json.dumps({'stage': 'train', **receipt}, ensure_ascii=False) + '\n',
            encoding='utf-8')
        return 1 if not timed_out else 4
    try:
        eval_rc = cmd_eval(args)
    except Exception as exc:
        (root / 'FAILED').write_text(
            json.dumps({'stage': 'eval', 'error': f'{type(exc).__name__}: {exc}'},
                       ensure_ascii=False) + '\n', encoding='utf-8')
        return 1
    if eval_rc != 0:
        (root / 'FAILED').write_text(
            json.dumps({'stage': 'eval_guardrail', 'eval_rc': eval_rc},
                       ensure_ascii=False) + '\n', encoding='utf-8')
        return eval_rc
    finished = {
        'schema': 'probe_online_diag_finished_v1',
        'tag': args.tag, 'probe_only': True, 'not_for_acceptance': True,
        'train_rc': rc, 'eval_rc': eval_rc,
        'train_elapsed_s': elapsed,
        'finished_at_epoch': time.time(),
        'episodes': 'ep21-40', 'eval_point': 'fixed_ep40',
        'note': 'probe-only online diagnostic run; not for acceptance; no gain claim',
    }
    atomic_json(root / 'probe_completion.json', finished)
    (root / 'PROBE_FINISHED').write_text(
        'probe-only online diagnostic run complete; not for acceptance\n', encoding='utf-8')
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('prepare'); p.add_argument('--tag', required=True)
    p.add_argument('--prereg-dir', default=str(DEFAULT_PREREG_DIR))
    p.set_defaults(func=cmd_prepare)
    p = sub.add_parser('preflight'); p.add_argument('--tag', required=True)
    p.add_argument('--invariance-result', required=True)
    p.set_defaults(func=cmd_preflight)
    p = sub.add_parser('activate'); p.add_argument('--tag', required=True)
    p.add_argument('--closer-readback', required=True)
    p.set_defaults(func=cmd_activate)
    p = sub.add_parser('run'); p.add_argument('--tag', required=True)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser('eval'); p.add_argument('--tag', required=True)
    p.set_defaults(func=cmd_eval)
    args = ap.parse_args()
    return int(args.func(args) or 0)


if __name__ == '__main__':
    raise SystemExit(main())
