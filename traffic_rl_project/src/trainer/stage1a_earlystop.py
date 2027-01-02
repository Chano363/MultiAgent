"""Stage 1a C/E integration; this module cannot authorize its own launch."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import torch
import yaml

from src.trainer.config_schema import cfg_to_dict, parse_experiment_yaml
from src.trainer.dual_rate_e4 import audit_dual_rate_eval, check_eval_protocol
from src.trainer.early_stop_observer import EarlyStopObserver


TAG = re.compile(r'^stage1a_earlystop_s2_\d{8}_\d{6}$')
VALUE_TAG = re.compile(r'^stage1a_value_s2_\d{8}_\d{6}$')
BC_SHA256 = 'c422d58d9b783e36f83edc6e55b0d745c892591b7b4d043e1bf4466dc2b6b8a9'
BASE_SHA256 = '9cc35d3c4cc3a7f89da4a3837772ceef9bece146622116d6995501c32bab2f5e'
POINTS = (5, 10, 15, 20)


def is_stage1a(cfg):
    path = Path(cfg.checkpoint_dir)
    return ((path.name in ('C', 'E') and bool(TAG.fullmatch(path.parent.name)))
            or (path.name in ('C', 'V') and bool(VALUE_TAG.fullmatch(path.parent.name))))


def is_value_window(cfg):
    return bool(VALUE_TAG.fullmatch(Path(cfg.checkpoint_dir).parent.name))


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def derive_config(base, tag, arm):
    """Only change identity, isolated destinations and early-stop coverage."""
    value_window = bool(VALUE_TAG.fullmatch(tag))
    if not ((value_window and arm in ('C', 'V'))
            or (TAG.fullmatch(tag) and arm in ('C', 'E'))):
        raise ValueError('invalid stage1a tag or arm')
    config = yaml.safe_load(yaml.safe_dump(base))
    config['name'] = f'{tag}_{arm}'
    config['algo_params']['early_stop_coverage'] = (
        'last' if value_window or arm == 'C' else 'full')
    if value_window:
        config['algo_params']['value_target_allocation'] = (
            'legacy' if arm == 'C' else 'conserve_total')
    config['dirs'] = {
        key: str(Path('outputs') / kind / 'formation_10kt_1plus108' / tag / arm)
        for key, kind in (
            ('checkpoint_dir', 'checkpoints'), ('results_dir', 'results'),
            ('figures_dir', 'figures'))
    }
    return config


def validate_training(cfg):
    """Reject mismatched or unapproved invocations before training starts."""
    if not is_stage1a(cfg):
        raise ValueError('not a stage1a configuration')
    path = Path(cfg.checkpoint_dir)
    root, arm = path.parent, path.name
    value_window = is_value_window(cfg)
    base_path = root / 'base_experiment.yaml'
    experiment = path / 'experiment.yaml'
    bc = path / 'bc_warmstart.pt'
    if sha256_file(base_path) != BASE_SHA256 or sha256_file(bc) != BC_SHA256:
        raise RuntimeError('frozen input hash mismatch')
    base = yaml.safe_load(base_path.read_text(encoding='utf-8'))
    raw = yaml.safe_load(experiment.read_text(encoding='utf-8'))
    if raw != derive_config(base, root.name, arm):
        raise RuntimeError('stage1a experiment differs from frozen source')
    raw_parsed = parse_experiment_yaml(experiment)
    raw_dict = cfg_to_dict(raw_parsed)
    actual = cfg_to_dict(cfg)
    actual['resume'] = raw_dict.get('resume', '')
    actual['resume_weights_only'] = raw_dict.get('resume_weights_only', False)
    actual['start_ep'] = raw_dict.get('start_ep', -1)
    if actual != raw_dict:
        raise RuntimeError('stage1a runtime overrides are forbidden')
    if (not cfg.resume_weights_only or Path(cfg.resume).resolve() != bc.resolve()
            or cfg.start_ep != -1):
        raise RuntimeError('stage1a must start from its own frozen BC weights')
    receipt = json.loads((root / 'launch_receipt.json').read_text(encoding='utf-8'))
    if value_window:
        from src.trainer.stage1a_value import validate_value_receipt
        validate_value_receipt(cfg, receipt)
    capture = os.environ.get('STAGE1A_CAPTURE_ONLY') == '1'
    phase_ok = (receipt.get('phase') == 'capture' and arm == 'C'
                if capture else
                receipt.get('phase') == 'train' and receipt.get('preflight_pass') is True)
    if (receipt.get('arm') != arm or not phase_ok
            or receipt.get('closer_verified') is not True
            or receipt.get('experiment_sha256') != sha256_file(experiment)
            or receipt.get('bc_sha256') != BC_SHA256
            or (root / 'STOP').exists() or (root / 'FAILED').exists()):
        raise RuntimeError('stage1a launch receipt invalid or stop requested')
    if arm in ('E', 'V') and not (root / 'C_COMPLETE.json').is_file():
        raise RuntimeError('second arm requires a completed C run')


def capture_real_update(cfg, agents, results):
    """Preserve the actual first rollout immediately before its slow update."""
    slow = getattr(agents, 'slow', None)
    if slow is None or getattr(agents, 'supply', None) != 'rule':
        raise RuntimeError('capture requires the rule-supply dual-rate agent')
    if len(results) != 4 or any(not item['route_end'] or item['gap_min'] <= 0
                                for item in results):
        raise RuntimeError('capture requires four complete non-penetrating trajectories')
    buffer_names = ('states', 'actions', 'log_probs', 'rewards', 'dones', 'values', 'terms')
    payload = {
        'checkpoint': slow._checkpoint_payload(),
        'buffers': {key: getattr(slow, f'buffer_{key}') for key in buffer_names},
        'dimensions': {
            'num_drones': slow.num_drones, 'obs_per_drone': slow.obs_per_drone,
            'act_per_drone': slow.act_per_drone, 'device': str(slow.device),
            'decision_interval': slow.decision_interval, 'physics_dt': slow.physics_dt,
        },
        'algo_params': dict(cfg.algo_params),
        'trajectory_lengths': [len(item['transitions']) for item in results],
    }
    output = Path(cfg.checkpoint_dir) / 'real_update_capture.pt'
    with output.open('xb') as stream:
        torch.save(payload, stream)
        stream.flush()
        os.fsync(stream.fileno())
    return output


def attach_observer(cfg, agents):
    path = Path(cfg.checkpoint_dir)
    slow = getattr(agents, 'slow', None)
    if slow is None or getattr(agents, 'supply', None) != 'rule':
        raise RuntimeError('stage1a requires the rule-supply dual-rate agent')
    arm, root = path.name, path.parent
    if is_value_window(cfg):
        from src.trainer.value_target_observer import ValueTargetObserver
        expected = 'legacy' if arm == 'C' else 'conserve_total'
        if (slow.early_stop_coverage != 'last'
                or slow.value_target_allocation != expected):
            raise RuntimeError('wrong runtime allocation/early-stop selector')
        output = path / 'allocation_events.jsonl'
        control = root / 'C/allocation_events.jsonl' if arm == 'V' else None
        slow.early_stop_observer = ValueTargetObserver(arm, output, control)
        return slow.early_stop_observer
    output = path / 'early_stop_epochs.jsonl'
    control = root / 'C' / 'early_stop_epochs.jsonl' if arm == 'E' else None
    slow.early_stop_observer = EarlyStopObserver(arm, output, control)
    return slow.early_stop_observer


def evaluate_checkpoint(cfg, ep, filename):
    return _evaluate_checkpoint(cfg, ep, filename)


def evaluate_preserving_state(cfg, agents, ep, filename):
    if not is_value_window(cfg):
        return evaluate_checkpoint(cfg, ep, filename)
    from src.trainer.value_target_observer import training_state
    before = training_state(agents.slow)
    try:
        return evaluate_checkpoint(cfg, ep, filename)
    finally:
        after = training_state(agents.slow)
        path = Path(cfg.checkpoint_dir) / 'evaluation_state_checks.jsonl'
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(ep=ep, before=before, after=after,
                                         unchanged=before == after)) + '\n')
        if before != after:
            raise RuntimeError('evaluation changed training state or RNG')


def _evaluate_checkpoint(cfg, ep, filename):
    """Run the established official collector, and stop on any D4 failure."""
    if ep not in POINTS:
        raise ValueError(f'unexpected stage1a evaluation episode: {ep}')
    from src.trainer.reward_pilot import summarize

    path = Path(cfg.checkpoint_dir)
    checkpoint = path / filename
    if not checkpoint.is_file():
        raise RuntimeError('fixed-point checkpoint missing')
    payload = torch.load(checkpoint, map_location='cpu', weights_only=False)
    if not isinstance(payload, dict) or (payload.get('metadata') or {}).get('done_ep') != ep:
        raise RuntimeError('fixed-point checkpoint episode mismatch')
    out = path / 'eval' / f'fixed_ep{ep:02d}'
    command = [
        sys.executable, 'scripts/probes/paired_reward_collector.py',
        '--experiment', str(path / 'experiment.yaml'), '--checkpoint', str(checkpoint),
        '--eval-seed', '0', '--fixed-speed', '60', '--max-steps', '45000',
        '--out-dir', str(out),
    ]
    subprocess.run(command, check=True)
    summary = summarize(out, cfg.env_cfg)
    protocol = check_eval_protocol(out / 'result.json', 'R', env_cfg=cfg.env_cfg)
    audit = audit_dual_rate_eval(
        out, 'R', v_min=float(cfg.env_cfg.get('v_min', 11.111)),
        v_max=float(cfg.env_cfg.get('v_max', 20.833333333333332)))
    summary['protocol'] = protocol
    summary['request_to_output_audit'] = audit
    report = out.with_suffix('.json')
    with report.open('x', encoding='utf-8') as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2, allow_nan=False)
    metric = summary['results']['decompose_M1_rl']
    if not (summary['checkpoint_sha256'] == sha256_file(checkpoint)
            and protocol.get('ok') and summary['route_complete'] and summary['completed']
            and 0 < metric['peak_coupler_kN'] <= 1500
            and metric['band_rate'] >= 0.90 and metric['rear_end_steps'] == 0
            and metric['gap_min_m'] > 0):
        raise RuntimeError(f'stage1a fixed-point D4 failure: {report}')
