"""Dual-rate T26 continuation contract (resume ep20 -> ep40, points 25/30/35/40).

The extension is an explicit, source-bound continuation of a finished
dual-rate full window on the same deployment/machine.  It never modifies or
reopens the source tag.  Legacy tags without ``extension.json`` keep the
original episodes=20 and points 5/10/15/20 behavior.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

EXTENSION_SCHEMA = 'dual_rate_extension_v1'
EXTENSION_FILE = 'extension.json'
SOURCE_TAG = 'dual_rate_e_pair_s2_20261223_234500'
SOURCE_COMMIT = 'f167c8186783de09b78256914b42f6d107ef3062'
RESUME_EPISODE = 20
TARGET_EPISODE = 40
UPDATE_POINTS = (25, 30, 35, 40)
EVAL_POINTS = ('bc', 'fixed_ep25', 'fixed_ep30', 'fixed_ep35', 'fixed_ep40')
EVAL_EPS = (0, 25, 30, 35, 40)
LEGACY_UPDATE_POINTS = (5, 10, 15, 20)
LEGACY_EVAL_POINTS = ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20')
LEGACY_EVAL_EPS = (0, 5, 10, 15, 20)
ARMS = ('F', 'R')
_RESUME_RE = re.compile(r'^mappo_fleet_ep(\d+)_dec_ad2_cp_seed2\.pt$')
_EP_RE = re.compile(r'_ep(\d+)[._]')
_BC_EVAL_FILES = ('eval/bc.json', 'eval/bc/result.json',
                  'eval/bc/trajectory.npz', 'eval/bc/intervals.json')
_EP20_EVAL_FILES = ('eval/fixed_ep20.json', 'eval/fixed_ep20/result.json',
                    'eval/fixed_ep20/trajectory.npz', 'eval/fixed_ep20/intervals.json')
_HISTORY_GLOBS = (
    'results/train_history_*.csv', 'results/train_history_*.json',
    'results/train_loss_*.csv', 'results/train_reward_terms_*.csv',
    'results/train_col_coupler_*.csv',
)


def _contract_error(message):
    from src.trainer.dual_rate_e4 import DualRateContractError
    return DualRateContractError(message)


def _root_path(root) -> Path:
    p = Path(root)
    if p.is_absolute():
        return p
    project = Path(__file__).resolve().parents[2]
    cand = project / p
    return cand if cand.exists() else p


def is_extension_root(root) -> bool:
    p = _root_path(root) / EXTENSION_FILE
    return p.is_file() and not p.is_symlink()


def manifest_path(root) -> Path:
    return _root_path(root) / EXTENSION_FILE


def sha_file(path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def update_points_for_root(root):
    return UPDATE_POINTS if is_extension_root(root) else LEGACY_UPDATE_POINTS


def eval_points_for_root(root):
    return EVAL_POINTS if is_extension_root(root) else LEGACY_EVAL_POINTS


def eval_eps_for_root(root):
    return EVAL_EPS if is_extension_root(root) else LEGACY_EVAL_EPS


def target_episodes_for_root(root) -> int:
    return TARGET_EPISODE if is_extension_root(root) else 20


def update_eval_name(ep: int) -> str:
    return f'fixed_ep{int(ep):02d}'


def manifest_sha256(root) -> str:
    p = manifest_path(root)
    if not p.is_file() or p.is_symlink():
        raise _contract_error(f'missing extension manifest: {p}')
    return sha_file(p)


def load_manifest(root):
    p = manifest_path(root)
    if not p.is_file() or p.is_symlink():
        raise _contract_error(f'missing extension manifest: {p}')
    try:
        doc = read_json(p)
    except Exception as exc:
        raise _contract_error(f'invalid extension manifest: {exc}') from exc
    if not isinstance(doc, dict):
        raise _contract_error('extension manifest must be a JSON object')
    return doc


def _require_digest(value, label):
    if not isinstance(value, str) or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        raise _contract_error(f'invalid sha256 for {label}: {value!r}')
    return value


def _require_file(root, rel, expected_sha, label):
    path = Path(root) / rel
    if path.is_symlink() or not path.is_file():
        raise _contract_error(f'missing/alias {label}: {path}')
    actual = sha_file(path)
    if actual != _require_digest(expected_sha, label):
        raise _contract_error(f'{label} changed (sha mismatch): {path}')
    return path


def validate_manifest_shape(root, manifest=None):
    root = _root_path(root)
    doc = load_manifest(root) if manifest is None else manifest
    if not isinstance(doc, dict) or doc.get('schema') != EXTENSION_SCHEMA:
        raise _contract_error('extension manifest schema mismatch')
    if doc.get('tag') != root.name:
        raise _contract_error('extension manifest tag mismatch')
    if doc.get('source_tag') != SOURCE_TAG:
        raise _contract_error(
            f'extension source_tag must be {SOURCE_TAG!r}, got {doc.get("source_tag")!r}')
    source_root = doc.get('source_root')
    if not isinstance(source_root, str) or not source_root.strip():
        raise _contract_error('extension manifest source_root missing')
    src = Path(source_root)
    if src.is_symlink() or not src.is_dir():
        raise _contract_error(f'extension source_root missing/alias: {source_root}')
    src_res = src.resolve()
    root_res = root.resolve()
    if src_res == root_res or src_res in root_res.parents or root_res in src_res.parents:
        raise _contract_error('extension source/target roots must be distinct/non-nested')
    if src_res.parent != root_res.parent or src_res.name != doc.get('source_tag'):
        raise _contract_error('extension source_root must be sibling source tag')
    if doc.get('source_commit') != SOURCE_COMMIT:
        raise _contract_error('extension source_commit mismatch')
    if doc.get('resume_episode') != RESUME_EPISODE:
        raise _contract_error('extension resume_episode must be 20')
    if doc.get('target_episode') != TARGET_EPISODE:
        raise _contract_error('extension target_episode must be 40')
    if list(doc.get('update_points') or []) != list(UPDATE_POINTS):
        raise _contract_error('extension update_points must be [25,30,35,40]')
    if list(doc.get('eval_points') or []) != list(EVAL_POINTS):
        raise _contract_error('extension eval_points mismatch')
    for key in ('source_ep20_checkpoint', 'source_artifacts', 'target_copied_artifacts',
                'source_history', 'source_bc_eval_evidence', 'source_ep20_eval_evidence',
                'source_identity_files'):
        if not isinstance(doc.get(key), dict):
            raise _contract_error(f'extension manifest missing mapping {key}')
    return doc


def validate_approval_binding(root, approval):
    """Require approval.extension to bind the exact extension manifest."""
    root = _root_path(root)
    if not is_extension_root(root):
        if isinstance(approval, dict) and approval.get('extension') is not None:
            raise _contract_error('legacy tag approval must not contain extension fields')
        return None
    manifest = validate_manifest_shape(root)
    ext = approval.get('extension') if isinstance(approval, dict) else None
    if not isinstance(ext, dict):
        raise _contract_error('owner_approval.json missing extension binding')
    required = {
        'manifest_sha256': manifest_sha256(root),
        'source_tag': manifest['source_tag'],
        'source_root': manifest['source_root'],
        'source_commit': manifest['source_commit'],
        'resume_episode': RESUME_EPISODE,
        'target_episode': TARGET_EPISODE,
        'update_points': list(UPDATE_POINTS),
        'eval_points': list(EVAL_POINTS),
    }
    for key, want in required.items():
        got = ext.get(key)
        if key in ('update_points', 'eval_points'):
            if list(got or []) != want:
                raise _contract_error(f'approval.extension.{key} mismatch')
        elif got != want:
            raise _contract_error(f'approval.extension.{key} mismatch')
    return manifest


def validate_criteria_binding(root, criteria):
    if not is_extension_root(root):
        return None
    if not isinstance(criteria, dict):
        raise _contract_error('extension criteria must be a JSON object')
    want = manifest_sha256(root)
    got = criteria.get('extension_manifest_sha256')
    if got != want:
        raise _contract_error('criteria.json extension_manifest_sha256 mismatch')
    return want


def _check_complete_state(path, arm, expected_done_ep):
    """Verify full continuation state (slow + F fast when present) in one checkpoint."""
    try:
        import torch
    except Exception as exc:
        raise _contract_error(f'torch unavailable for checkpoint check: {exc}') from exc
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise _contract_error(f'extension checkpoint missing/alias: {p}')
    payload = torch.load(str(p), map_location='cpu', weights_only=False)
    if not isinstance(payload, dict):
        raise _contract_error(f'extension checkpoint payload invalid: {p}')
    meta = payload.get('metadata')
    if not isinstance(meta, dict) or meta.get('done_ep') != expected_done_ep:
        raise _contract_error(
            f'extension checkpoint done_ep!= {expected_done_ep}: {p}')
    if payload.get('training_step') != expected_done_ep:
        raise _contract_error(
            f'extension checkpoint training_step!= {expected_done_ep}: {p}')
    for key in ('policy_state_dict', 'value_state_dict'):
        st = payload.get(key)
        if not isinstance(st, dict) or not st:
            raise _contract_error(f'extension checkpoint missing {key}: {p}')
    opt = payload.get('optimizer_state_dict')
    if not isinstance(opt, dict) or not opt.get('state') or not opt.get('param_groups'):
        raise _contract_error(f'extension checkpoint optimizer state missing: {p}')
    for key in ('value_norm_mean', 'value_norm_std', 'value_norm_count'):
        val = payload.get(key)
        if (isinstance(val, bool) or not isinstance(val, (int, float))
                or not math.isfinite(float(val))):
            raise _contract_error(f'extension checkpoint missing/finite {key}: {p}')
    if float(payload['value_norm_count']) <= 0:
        raise _contract_error(f'extension checkpoint value_norm_count<=0: {p}')
    for key in ('np_rng_state', 'py_rng_state', 'torch_rng_state'):
        if key not in payload or payload.get(key) is None:
            raise _contract_error(f'extension checkpoint missing RNG state {key}: {p}')
    fast = payload.get('fast_chase')
    if arm == 'F':
        if not isinstance(fast, dict):
            raise _contract_error(f'extension F checkpoint missing fast_chase: {p}')
        if fast.get('fast_training_step') != expected_done_ep:
            raise _contract_error(f'extension F fast_training_step mismatch: {p}')
        for key in ('fast_policy_state_dict', 'fast_value_state_dict'):
            if not isinstance(fast.get(key), dict) or not fast.get(key):
                raise _contract_error(f'extension F missing {key}: {p}')
        fopt = fast.get('fast_optimizer_state_dict')
        if not isinstance(fopt, dict) or not fopt.get('state') or not fopt.get('param_groups'):
            raise _contract_error(f'extension F fast optimizer state missing: {p}')
        for key in ('fast_value_norm_mean', 'fast_value_norm_std', 'fast_value_norm_count'):
            val = fast.get(key)
            if (isinstance(val, bool) or not isinstance(val, (int, float))
                    or not math.isfinite(float(val))):
                raise _contract_error(f'extension F missing/finite {key}: {p}')
        if float(fast['fast_value_norm_count']) <= 0:
            raise _contract_error(f'extension F fast_value_norm_count<=0: {p}')
        for key in ('fast_torch_rng_state', 'fast_np_rng_state'):
            if key not in fast or fast.get(key) is None:
                raise _contract_error(f'extension F missing fast RNG {key}: {p}')
    else:
        if fast is not None:
            raise _contract_error(f'extension R checkpoint must not carry fast state: {p}')
    return payload


def source_ep20_checkpoint(source_root, arm):
    arm_dir = Path(source_root) / arm
    canonical = arm_dir / 'mappo_fleet_ep20_dec_ad2_cp_seed2.pt'
    if canonical.is_symlink() or not canonical.is_file():
        raise _contract_error(
            f'extension source ep20 canonical checkpoint missing: {canonical}')
    if canonical.name != 'mappo_fleet_ep20_dec_ad2_cp_seed2.pt':
        raise _contract_error('extension source ep20 checkpoint name mismatch')
    return canonical


def validate_source(root_or_source, *, manifest=None):
    """Read-only source tag validation for extension manifest creation/execution."""
    if manifest is None:
        manifest = load_manifest(root_or_source)
        root = _root_path(root_or_source)
    else:
        root = _root_path(root_or_source)
    doc = validate_manifest_shape(root, manifest)
    src = Path(doc['source_root'])
    if src.is_symlink() or not src.is_dir():
        raise _contract_error(f'extension source root missing/alias: {src}')
    if not (src / 'FINISHED').is_file() or (src / 'FAILED').exists() or \
            (src / 'STOP').exists() or (src / 'INTERRUPTED').exists():
        raise _contract_error('extension source must be terminal FINISHED without STOP/FAILED/INTERRUPTED')
    for rel, digest in sorted(doc.get('source_identity_files', {}).items()):
        _require_file(src, rel, digest, f'source identity {rel}')
    for arm in ARMS:
        ck = doc['source_ep20_checkpoint'].get(arm)
        if not isinstance(ck, dict):
            raise _contract_error(f'extension manifest missing source ep20 checkpoint {arm}')
        rel = f'{arm}/{ck.get("name")}'
        if ck.get('name') != 'mappo_fleet_ep20_dec_ad2_cp_seed2.pt':
            raise _contract_error('extension source ep20 checkpoint name must be canonical')
        _require_file(src, rel, ck.get('sha256'), f'source ep20 checkpoint {arm}')
        for group in ('source_artifacts', 'source_history', 'source_bc_eval_evidence',
                      'source_ep20_eval_evidence'):
            mapping = doc.get(group, {}).get(arm)
            if not isinstance(mapping, dict) or not mapping:
                raise _contract_error(f'extension manifest {group}/{arm} missing/empty')
            for r, d in sorted(mapping.items()):
                _require_file(src, r, d, f'{group}/{arm}/{r}')
        # full state check for source ep20
        _check_complete_state(src / arm / 'mappo_fleet_ep20_dec_ad2_cp_seed2.pt',
                              arm, RESUME_EPISODE)
    return doc


def validate_target_copied(root, *, manifest=None, full_hash=False):
    root = _root_path(root)
    doc = validate_manifest_shape(root) if manifest is None else validate_manifest_shape(root, manifest)
    for arm in ARMS:
        mapping = doc['target_copied_artifacts'].get(arm)
        if not isinstance(mapping, dict) or not mapping:
            raise _contract_error(f'extension target copied manifest {arm} missing/empty')
        history = doc.get('source_history', {}).get(arm)
        if not isinstance(history, dict):
            raise _contract_error(f'extension source_history {arm} missing/invalid')
        for rel, digest in sorted(mapping.items()):
            p = root / rel
            # Copied history curves are the frozen ep20 baseline at prepare
            # time but are legitimately extended in place by subsequent RL
            # episodes (F first, then R).  Runtime checks therefore require
            # the copied history files to exist as regular files, while the
            # immutable prepare check still verifies their exact bytes.
            if not full_hash and rel in history:
                if p.is_symlink() or not p.is_file():
                    raise _contract_error(
                        f'extension target mutable history missing/alias: {p}')
                continue
            if not full_hash and (rel.endswith('.npz') or rel.endswith('.pt') and
                                  'bc_warmstart.pt' not in rel and
                                  'mappo_fleet_ep20' not in rel):
                # still require file existence/type; huge evidence hashes were
                # verified by prepare and by verify_dual_rate_eval when used
                if p.is_symlink() or not p.is_file():
                    raise _contract_error(f'extension target copied file missing: {p}')
                continue
            _require_file(root, rel, digest, f'target copied {arm}/{rel}')
    return doc


def validate_extension_resume_config(cfg, arm_dir):
    """Strict resume source check for extension update entries."""
    root = Path(arm_dir).parent
    if not is_extension_root(root):
        return None
    raw = str(getattr(cfg, 'resume', '') or '').strip()
    if not raw:
        raise _contract_error('extension update requires explicit own-arm resume checkpoint')
    if raw == 'latest':
        raise _contract_error('extension update forbids --resume latest')
    if bool(getattr(cfg, 'resume_weights_only', False)):
        raise _contract_error('extension update forbids --resume-weights-only')
    target = Path(raw)
    try:
        resolved = target.resolve()
        arm_resolved = Path(arm_dir).resolve()
    except OSError as exc:
        raise _contract_error(f'extension resume path invalid: {exc}') from exc
    if resolved.parent != arm_resolved:
        raise _contract_error(f'extension resume checkpoint must be inside own arm dir: {raw}')
    m = _RESUME_RE.fullmatch(resolved.name)
    if not m:
        raise _contract_error(f'extension resume must use canonical episode checkpoint: {resolved.name}')
    ep = int(m.group(1))
    if ep < RESUME_EPISODE or ep >= TARGET_EPISODE:
        raise _contract_error(f'extension resume episode {ep} outside [20,39]')
    _check_complete_state(resolved, Path(arm_dir).name, ep)
    return resolved


def extension_manifest_payload(*, root, source_root, source_artifacts,
                               source_ep20_checkpoint,
                               source_history, source_bc_eval_evidence,
                               source_ep20_eval_evidence, source_identity_files,
                               target_copied_artifacts):
    return {
        'schema': EXTENSION_SCHEMA,
        'tag': Path(root).name,
        'source_tag': Path(source_root).name,
        'source_root': str(Path(source_root).resolve()),
        'source_commit': SOURCE_COMMIT,
        'resume_episode': RESUME_EPISODE,
        'target_episode': TARGET_EPISODE,
        'update_points': list(UPDATE_POINTS),
        'eval_points': list(EVAL_POINTS),
        'source_ep20_checkpoint': source_ep20_checkpoint,
        'source_artifacts': source_artifacts,
        'source_history': source_history,
        'source_bc_eval_evidence': source_bc_eval_evidence,
        'source_ep20_eval_evidence': source_ep20_eval_evidence,
        'source_identity_files': source_identity_files,
        'target_copied_artifacts': target_copied_artifacts,
    }


def collect_source_files(source_root):
    """Collect deterministic source manifest maps and verify source bindings."""
    src = Path(source_root)
    if src.is_symlink() or not src.is_dir():
        raise _contract_error(f'extension source root missing/alias: {src}')
    if not (src / 'FINISHED').is_file() or (src / 'FAILED').exists() or \
            (src / 'STOP').exists() or (src / 'INTERRUPTED').exists():
        raise _contract_error('source tag is not terminal FINISHED or has terminal failure markers')
    identity_files = {}
    for rel in ('FINISHED', 'owner_approval.json', 'criteria.json',
                'paired_summary.json', 'summary.json', 'verification.json',
                'update_stage_gate.json'):
        p = src / rel
        if not p.is_file() or p.is_symlink():
            raise _contract_error(f'extension source identity file missing/alias: {rel}')
        identity_files[rel] = sha_file(p)
    try:
        approval = read_json(src / 'owner_approval.json')
        if approval.get('tag') != src.name or approval.get('status') != 'APPROVED':
            raise _contract_error('extension source approval tag/status mismatch')
        if str(approval.get('approved_commit', '')).lower() != SOURCE_COMMIT:
            raise _contract_error('extension source approved_commit mismatch')
    except _ContractErrorAlias:
        raise
    except Exception as exc:
        raise _contract_error(f'extension source approval invalid: {exc}') from exc
    source_ep20_ckpts = {}
    source_artifacts = {}
    source_history = {}
    source_bc_eval_evidence = {}
    source_ep20_eval_evidence = {}
    for arm in ARMS:
        arm_dir = src / arm
        ck = source_ep20_checkpoint(src, arm)
        ck_sha = sha_file(ck)
        # verify source ep20 eval report binds this exact checkpoint
        rep_path = arm_dir / 'eval' / 'fixed_ep20.json'
        if not rep_path.is_file() or rep_path.is_symlink():
            raise _contract_error(f'extension source ep20 eval report missing: {arm}')
        rep = read_json(rep_path)
        if rep.get('checkpoint_sha256') != ck_sha:
            raise _contract_error(f'extension source ep20 eval checkpoint mismatch: {arm}')
        source_ep20_ckpts[arm] = {
            'name': ck.name, 'sha256': ck_sha, 'done_ep': RESUME_EPISODE}
        _check_complete_state(ck, arm, RESUME_EPISODE)
        # source BC handoff artifacts
        smap = {}
        try:
            from src.trainer.dual_rate_e4 import handoff_artifact_names
            names = handoff_artifact_names(arm)
        except Exception as exc:
            raise _contract_error(f'cannot resolve handoff artifacts: {exc}') from exc
        for name in names:
            p = arm_dir / name
            if not p.is_file() or p.is_symlink():
                raise _contract_error(f'extension source artifact missing: {arm}/{name}')
            smap[f'{arm}/{name}'] = sha_file(p)
        source_artifacts[arm] = smap
        # history files copied for continuity
        hmap = {}
        seen = set()
        for pattern in _HISTORY_GLOBS:
            for p in sorted(arm_dir.glob(pattern)):
                rel = p.relative_to(arm_dir).as_posix()
                if rel in seen:
                    continue
                seen.add(rel)
                if not p.is_file() or p.is_symlink():
                    raise _contract_error(f'extension source history alias: {arm}/{rel}')
                hmap[f'{arm}/{rel}'] = sha_file(p)
        if not hmap:
            raise _contract_error(f'extension source history missing: {arm}')
        source_history[arm] = hmap
        # BC eval evidence copied as frozen baseline
        bmap = {}
        for rel in _BC_EVAL_FILES:
            p = arm_dir / rel
            if not p.is_file() or p.is_symlink():
                raise _contract_error(f'extension source BC eval missing: {arm}/{rel}')
            bmap[f'{arm}/{rel}'] = sha_file(p)
        source_bc_eval_evidence[arm] = bmap
        # ep20 eval evidence stays in source, bound by hashes
        emap = {}
        for rel in _EP20_EVAL_FILES:
            p = arm_dir / rel
            if not p.is_file() or p.is_symlink():
                raise _contract_error(f'extension source ep20 eval missing: {arm}/{rel}')
            emap[f'{arm}/{rel}'] = sha_file(p)
        source_ep20_eval_evidence[arm] = emap
    # target copied maps are identical bytes for copied artifacts
    target_copied = {}
    for arm in ARMS:
        tm = {}
        tm.update(source_artifacts[arm])
        tm.update(source_history[arm])
        tm.update(source_bc_eval_evidence[arm])
        tm[f'{arm}/mappo_fleet_ep20_dec_ad2_cp_seed2.pt'] = \
            source_ep20_ckpts[arm]['sha256']
        target_copied[arm] = tm
    return {
        'source_ep20_checkpoint': source_ep20_ckpts,
        'source_artifacts': source_artifacts,
        'source_history': source_history,
        'source_bc_eval_evidence': source_bc_eval_evidence,
        'source_ep20_eval_evidence': source_ep20_eval_evidence,
        'source_identity_files': identity_files,
        'target_copied_artifacts': target_copied,
    }


class _ContractErrorAlias(Exception):
    """Internal marker (never raised intentionally; keeps except blocks simple)."""
