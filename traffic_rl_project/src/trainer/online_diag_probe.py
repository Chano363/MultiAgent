"""Probe-only online diagnostic run contract (ADR-141/142).

This module validates the pre-registered probe-only tag before any training side
effect.  It never changes training/reward/physics/action semantics; logging hooks
are observation-only and default off for every normal experiment.
"""
import hashlib
import json
import math
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROBE_TAG_RE = re.compile(r'^probe_online_diag_s2_\d{8}_\d{6}$')
SOURCE_TAG = 'dual_rate_e_pair_s2_20261223_234500'
SOURCE_CKPT_REL = 'F/mappo_fleet_ep20_dec_ad2_cp_seed2.pt'
SOURCE_CKPT_SHA256 = '49dfeb91ef1104193283d365021db7d3cb5c14a6b6f34db99cc2383f00861be9'
REFERENCE_TAG = 'dual_rate_e_pair_s2_20261225_014000'
WALL_CAP_HOURS = 8.0
WALL_CAP_SECONDS = WALL_CAP_HOURS * 3600.0
PLANNED_UPDATE_EPS = list(range(21, 41))
SCHEMA = 'probe_online_diag_contract_v1'
MANIFEST_SCHEMA = 'probe_online_diag_manifest_v1'


def _resolve(path):
    p = Path(path)
    return p.resolve() if p.is_absolute() else (PROJECT_ROOT / p).resolve()


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def expected_source_checkpoint():
    return (PROJECT_ROOT / 'outputs/checkpoints/formation_10kt_1plus108'
            / SOURCE_TAG / SOURCE_CKPT_REL).resolve()


def expected_old_reference_checkpoint(ep):
    return (PROJECT_ROOT / 'outputs/checkpoints/formation_10kt_1plus108'
            / REFERENCE_TAG / 'F' / f'mappo_fleet_ep{int(ep)}_dec_ad2_cp_seed2.pt')


def normalized_config_for_digest(cfg):
    from src.trainer.config_schema import cfg_to_dict
    raw = cfg_to_dict(cfg)
    for key in ('name', 'dirs', 'resume', 'resume_weights_only', 'start_ep'):
        raw.pop(key, None)
    return raw


def config_digest(cfg):
    payload = json.dumps(normalized_config_for_digest(cfg), sort_keys=True,
                         separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def validate_probe_entry(cfg, *, entry='guard'):
    """Fail closed unless this is the pre-registered probe-only F run."""
    if not bool(getattr(cfg, 'probe_online_diag', False)):
        raise ValueError('probe entry requires probe_online_diag=true')
    ckpt_dir = _resolve(cfg.checkpoint_dir)
    root = ckpt_dir.parent
    arm = ckpt_dir.name
    if not PROBE_TAG_RE.fullmatch(root.name):
        raise ValueError(
            f'probe tag must match probe_online_diag_s2_<YYYYMMDD_HHMMSS>: {root.name!r}')
    base = (PROJECT_ROOT / 'outputs/checkpoints/formation_10kt_1plus108').resolve()
    if root.parent != base:
        raise ValueError(f'probe tag root must be inside {base}: {root}')
    if arm != 'F':
        raise ValueError(f'probe arm directory must be F, got {arm!r}')
    if str(getattr(cfg, 'name', '')) != f'{root.name}_F':
        raise ValueError('probe config name must equal <tag>_F')
    if _resolve(cfg.results_dir) != (ckpt_dir / 'results').resolve():
        raise ValueError('probe results_dir must be <tag>/F/results')
    if _resolve(cfg.figures_dir) != (ckpt_dir / 'figures').resolve():
        raise ValueError('probe figures_dir must be <tag>/F/figures')
    for key, expected in (
            ('reward_pilot', True), ('reward_pilot_parallel', True),
            ('decision_trace', True), ('warm_start', True),
            ('n_env_parallel', True), ('random_init_speed', False)):
        if bool(getattr(cfg, key, None)) is not expected:
            raise ValueError(f'probe config {key} must be {expected}')
    for key, expected in (
            ('seed', 2), ('episodes', 40), ('n_env', 4), ('log_interval', 1),
            ('decision_interval', 10), ('init_speed_kmh', 60.0)):
        if getattr(cfg, key, None) != expected:
            raise ValueError(f'probe config {key}={getattr(cfg, key, None)!r} != {expected!r}')
    if str(getattr(cfg, 'device', '')).lower() != 'cpu':
        raise ValueError('probe device must be cpu')
    if int(getattr(cfg, 'omp_num_threads', 0) or 0) != 1:
        raise ValueError('probe omp_num_threads must be 1')
    env_cfg = dict(getattr(cfg, 'env_cfg', {}) or {})
    required_env = {
        'num_trains': 3, 'consist_preset': '10kt_1plus108',
        'grade_profile': 'shuozhou_ningwuxi_beidaniu_49km',
        'v_max': 20.833333333333332, 'v_min': 11.111,
        'max_steps': 31500, 'route_end_m': 49600,
        'coupler_force_limit_n': 1000000.0,
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned',
        'follower_traction_handoff': True,
        'formation_relative_speed_obs': False,
        'ab_request_mode': 'continuous',
        'reward_combine': 'add', 'gap_eff_shape': 'valid_l1',
        'gap_eff_w': 24.0, 'gap_eff_scale_m': 150.0,
        'speed_ref_w': 0.0, 'speed_under_w': 10.0,
        'record_ed_audit': True, 'reward_term_log': True,
    }
    for k, v in required_env.items():
        if env_cfg.get(k) != v:
            raise ValueError(f'probe env_cfg.{k}={env_cfg.get(k)!r} != {v!r}')
    algo = dict(getattr(cfg, 'algo_params', {}) or {})
    required_algo = {
        'learning_rate': 2e-5, 'fast_learning_rate': 2e-5,
        'gamma': 0.999, 'gae_lambda': 0.99, 'critic': 'per_agent',
        'clip_epsilon': 0.15, 'entropy_coef': 0.005, 'value_coef': 0.5,
        'epochs': 10, 'batch_size': 128, 'max_grad_norm': 0.5,
    }
    for k, v in required_algo.items():
        if algo.get(k) != v:
            raise ValueError(f'probe algo_params.{k}={algo.get(k)!r} != {v!r}')
    if algo.get('fast_entropy_coef') not in (None, 0.005):
        raise ValueError('probe fast_entropy_coef must be absent (fallback 0.005)')
    # Probe-only markers and manifests.
    marker = _read_json(root / 'PROBE_ONLY_NOT_FOR_ACCEPTANCE.json')
    if not isinstance(marker, dict) or marker.get('probe_only') is not True \
            or marker.get('not_for_acceptance') is not True \
            or marker.get('tag') != root.name:
        raise ValueError('invalid PROBE_ONLY_NOT_FOR_ACCEPTANCE.json')
    manifest = _read_json(root / 'probe_manifest.json')
    if not isinstance(manifest, dict) or manifest.get('schema') != MANIFEST_SCHEMA:
        raise ValueError('invalid probe manifest schema')
    if manifest.get('tag') != root.name or manifest.get('arm') != 'F' \
            or manifest.get('probe_only') is not True \
            or manifest.get('not_for_acceptance') is not True:
        raise ValueError('probe manifest identity/flags mismatch')
    exp_yaml = ckpt_dir / 'experiment.yaml'
    if not exp_yaml.is_file() or _sha256_file(exp_yaml) != manifest.get(
            'experiment_yaml_sha256'):
        raise ValueError('probe experiment.yaml missing or hash mismatch')
    if config_digest(cfg) != manifest.get('config_digest'):
        raise ValueError('probe config differs from pre-registered frozen digest')
    source = expected_source_checkpoint()
    if not source.is_file() or _sha256_file(source) != SOURCE_CKPT_SHA256:
        raise ValueError('approved source ep20 checkpoint missing/changed')
    if manifest.get('source_checkpoint') != str(source) \
            or manifest.get('source_checkpoint_sha256') != SOURCE_CKPT_SHA256:
        raise ValueError('probe manifest source checkpoint binding mismatch')
    if manifest.get('planned_update_episodes') != PLANNED_UPDATE_EPS \
            or manifest.get('wall_cap_hours') != WALL_CAP_HOURS:
        raise ValueError('probe manifest planned episodes/wall cap mismatch')
    if str(getattr(cfg, 'resume', '') or '').strip() == '':
        raise ValueError('probe update requires explicit source ep20 resume')
    if _resolve(cfg.resume) != source:
        raise ValueError(f'probe resume must equal approved source ep20: {cfg.resume}')
    if bool(getattr(cfg, 'resume_weights_only', False)):
        raise ValueError('probe forbids weights-only resume')
    if int(getattr(cfg, 'start_ep', -1) or -1) != -1:
        raise ValueError('probe forbids start_ep override')
    preflight = _read_json(root / 'probe_preflight_ok.json')
    if not isinstance(preflight, dict) or preflight.get('all_checks_pass') is not True:
        raise ValueError('probe preflight not passed')
    closer = _read_json(root / 'probe_closer_registration.json')
    if not isinstance(closer, dict) or closer.get('heartbeat_rc') != 0 \
            or closer.get('settings_all_pass') is not True \
            or closer.get('task_registered') is not True:
        raise ValueError('probe closer registration/settings/heartbeat not verified')
    if not (root / 'gate.ok').is_file() or not (root / 'launched').is_file():
        raise ValueError('probe gate.ok/launched launch receipt missing')
    anchor = _read_json(root / 'launch_anchor.json')
    created = anchor.get('created_epoch') if isinstance(anchor, dict) else None
    if not isinstance(created, (int, float)) or isinstance(created, bool) \
            or not math.isfinite(float(created)) or float(created) <= 0:
        raise ValueError('probe launch_anchor.json invalid')
    if abs(float(anchor.get('wall_cap_s', 0.0)) - WALL_CAP_SECONDS) > 1e-6:
        raise ValueError('probe launch anchor wall cap mismatch')
    return {
        'schema': SCHEMA, 'tag': root.name, 'arm': 'F',
        'probe_only': True, 'not_for_acceptance': True,
        'source_checkpoint': str(source), 'source_checkpoint_sha256': SOURCE_CKPT_SHA256,
        'planned_update_episodes': list(PLANNED_UPDATE_EPS),
        'wall_cap_seconds': WALL_CAP_SECONDS, 'entry': entry,
    }


def _value_mismatch(a, b, path):
    """Return list of first-level mismatch descriptions (exact numeric state)."""
    try:
        import numpy as np
        import torch
    except Exception:
        np = torch = None
    if torch is not None and torch.is_tensor(a) or torch is not None and torch.is_tensor(b):
        if not (torch.is_tensor(a) and torch.is_tensor(b)):
            return [f'{path}: tensor/non-tensor']
        if tuple(a.shape) != tuple(b.shape) or a.dtype != b.dtype:
            return [f'{path}: shape/dtype {tuple(a.shape)}/{a.dtype} vs '
                    f'{tuple(b.shape)}/{b.dtype}']
        if not torch.equal(a.detach().cpu(), b.detach().cpu()):
            return [f'{path}: tensor values differ']
        return []
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a.keys()) != set(b.keys()):
            return [f'{path}: keys differ {sorted(set(a) ^ set(b))[:8]}']
        out = []
        for k in sorted(a.keys()):
            out.extend(_value_mismatch(a[k], b[k], f'{path}.{k}'))
            if len(out) >= 8:
                break
        return out
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if type(a) is not type(b) or len(a) != len(b):
            return [f'{path}: sequence type/length differs']
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out.extend(_value_mismatch(x, y, f'{path}[{i}]'))
            if len(out) >= 8:
                break
        return out
    if np is not None and isinstance(a, np.ndarray) or np is not None and isinstance(b, np.ndarray):
        if not (isinstance(a, np.ndarray) and isinstance(b, np.ndarray)):
            return [f'{path}: ndarray/non-ndarray']
        if a.shape != b.shape or a.dtype != b.dtype or not np.array_equal(a, b):
            return [f'{path}: ndarray values/shape differ']
        return []
    try:
        eq = (a == b)
        if np is not None:
            if isinstance(eq, (bool, np.bool_)) and bool(eq):
                return []
        elif isinstance(eq, bool) and eq:
            return []
    except Exception:
        pass
    return [f'{path}: scalar differs {a!r} vs {b!r}']


def compare_checkpoint_numerical_state(probe_path, reference_path):
    """Compare all numerical/state fields excluding metadata-only differences."""
    import torch
    a = torch.load(str(probe_path), map_location='cpu', weights_only=False)
    b = torch.load(str(reference_path), map_location='cpu', weights_only=False)
    if not isinstance(a, dict) or not isinstance(b, dict):
        return ['checkpoint root is not a dict']
    mismatches = []
    keys = (set(a.keys()) | set(b.keys())) - {'metadata'}
    for key in sorted(keys):
        if key not in a or key not in b:
            mismatches.append(f'{key}: missing on one side')
            continue
        mismatches.extend(_value_mismatch(a[key], b[key], key))
        if len(mismatches) >= 16:
            break
    return mismatches
