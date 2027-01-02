"""Version-bound receipts for the approved denominator-only C/V window."""
import json
from pathlib import Path

from src.trainer.stage1a_earlystop import sha256_file

KIND = 'value_target_denominator_v3_1'


def validate_value_receipt(cfg, receipt):
    root = Path(cfg.checkpoint_dir).parent
    runtime = Path(__file__).resolve().parents[2]
    preflight = root / 'value_preflight.json'
    authorization = root / 'owner_authorization.json'
    manifest = root / 'value_runtime_manifest.json'
    if (receipt.get('experiment_kind') != KIND
            or receipt.get('preflight_sha256') != sha256_file(preflight)
            or receipt.get('authorization_sha256') != sha256_file(authorization)
            or receipt.get('runtime_manifest_sha256') != sha256_file(manifest)):
        raise RuntimeError('value-window receipt missing or bound to wrong build')
    check = json.loads(preflight.read_text(encoding='utf-8'))
    if (check.get('overall_pass') is not True
            or check.get('experiment_kind') != KIND
            or check.get('runtime_manifest_sha256') != sha256_file(manifest)
            or check.get('authorization_sha256') != sha256_file(authorization)
            or receipt.get('selector_verification_sha256') != check.get(
                'selector_verification_sha256')):
        raise RuntimeError('value-window preflight is not valid for this launch')
    approval = json.loads(authorization.read_text(encoding='utf-8'))
    if approval.get('owner_reply') != '批准上述完整范围':
        raise RuntimeError('full value-window authorization missing')
    for name, expected in json.loads(manifest.read_text(encoding='utf-8')).items():
        path = runtime / name
        if not path.is_file() or path.is_symlink() or sha256_file(path) != expected:
            raise RuntimeError(f'value-window build changed: {name}')
    if (cfg.algo_params.get('early_stop_coverage') != 'last'
            or cfg.algo_params.get('value_target_allocation') != (
                'legacy' if Path(cfg.checkpoint_dir).name == 'C' else 'conserve_total')):
        raise RuntimeError('value-window selector or early-stop mismatch')
