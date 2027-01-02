"""Freeze one local stage 1a deployment without starting a workload."""

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import yaml

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from src.trainer.stage1a_earlystop import (  # noqa: E402
    BASE_SHA256, BC_SHA256, derive_config, sha256_file,
)

SOURCE_ROOT = (PROJECT / 'outputs/checkpoints/formation_10kt_1plus108/'
               'dual_rate_e_pair_s2_20261223_234500/R')
SPEED_TABLE = Path('outputs/sim_validation/phys_validation/'
                    'refspeed_baseline_20261125_191448/ref_speed_table.npz')
SUPERVISION_FILES = ('stage1a_run.py', 'stage1a_prepare.py', 'stage1a_guard.ps1')
LEGACY_ENTRY_FILES = ('stage1a_closer.ps1', 'stage1a_hidden.vbs', 'stage1a_launch.vbs')


def copy_supervision(runtime):
    """Overlay current supervision, never inherit it from an old frozen run.

    This copy-only step is also usable for isolated deployment verification.
    Registered runtimes and directories with workload outputs are immutable.
    Legacy launch/registration helpers (including the hard-coded old hidden
    launcher) are removed from fresh runtimes; new deployments get an explicit
    per-evidence launch command instead.
    """
    runtime = Path(runtime).resolve()
    if (runtime == PROJECT.resolve()
            or (runtime.parent / 'inputs.json').exists()
            or (runtime / 'outputs').exists()):
        raise RuntimeError('cannot replace supervision in an existing deployment')
    target_dir = runtime / 'scripts/local'
    target_dir.mkdir(parents=True, exist_ok=True)
    for name in LEGACY_ENTRY_FILES:
        (target_dir / name).unlink(missing_ok=True)
    hashes = {}
    for name in SUPERVISION_FILES:
        source = PROJECT / 'scripts/local' / name
        target = target_dir / name
        shutil.copy2(source, target)
        hashes[f'scripts/local/{name}'] = sha256_file(source)
        if sha256_file(target) != hashes[f'scripts/local/{name}']:
            raise RuntimeError(f'supervision deployment mismatch: {name}')
    return hashes


def file_manifest(root):
    return {
        str(path.relative_to(root)): sha256_file(path)
        for path in sorted(root.rglob('*')) if path.is_file()
    }


def main():
    base = SOURCE_ROOT / 'experiment.yaml'
    bc = SOURCE_ROOT / 'bc_warmstart.pt'
    if sha256_file(base) != BASE_SHA256 or sha256_file(bc) != BC_SHA256:
        raise RuntimeError('source R frozen inputs do not match expected hashes')
    stamp = datetime.now().replace(microsecond=0)
    capture_tag = stamp.strftime('stage1a_earlystop_s2_%Y%m%d_%H%M%S')
    train_tag = (stamp + timedelta(seconds=1)).strftime(
        'stage1a_earlystop_s2_%Y%m%d_%H%M%S')
    evidence = PROJECT / 'outputs/logs/review' / capture_tag
    evidence.mkdir(parents=True, exist_ok=False)
    runtime = evidence / 'runtime'
    runtime.mkdir()
    for directory in ('src', 'configs'):
        shutil.copytree(PROJECT / directory, runtime / directory,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    # SPEED_TABLE lives under outputs/, so supervision must be copied before
    # any output path exists or the immutable-deployment guard rejects it.
    copy_supervision(runtime)
    for relative in (
            'run_training.py', 'scripts/probes/paired_reward_collector.py',
            'scripts/local/stage1a_compare_real_update.py', str(SPEED_TABLE)):
        target = runtime / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT / relative, target)
    source = subprocess.check_output([
        'git', 'show', 'HEAD:traffic_rl_project/src/algorithms/mappo_agent.py',
    ], cwd=PROJECT.parent)
    (evidence / 'original_mappo_agent.py').write_bytes(source)
    shutil.copy2(PROJECT / 'docs/logs/RESULT.md', evidence / 'authorized_task.md')
    base_config = yaml.safe_load(base.read_text(encoding='utf-8'))
    for tag, arms in ((capture_tag, ('C',)), (train_tag, ('C', 'E'))):
        root = runtime / 'outputs/checkpoints/formation_10kt_1plus108' / tag
        root.mkdir(parents=True, exist_ok=False)
        shutil.copy2(base, root / 'base_experiment.yaml')
        for arm in arms:
            derived = derive_config(base_config, tag, arm)
            for directory in derived['dirs'].values():
                (runtime / directory).mkdir(parents=True, exist_ok=False)
            arm_dir = root / arm
            shutil.copy2(bc, arm_dir / 'bc_warmstart.pt')
            (arm_dir / 'experiment.yaml').write_text(
                yaml.safe_dump(derived, sort_keys=False, allow_unicode=True),
                encoding='utf-8')
    tree = file_manifest(runtime)
    (evidence / 'runtime_manifest.json').write_text(
        json.dumps(tree, sort_keys=True, indent=2), encoding='utf-8')
    info = {
        'capture_tag': capture_tag, 'train_tag': train_tag,
        'runtime': str(runtime), 'source_bc_sha256': BC_SHA256,
        'source_config_sha256': BASE_SHA256,
        'original_agent_sha256': hashlib.sha256(source).hexdigest(),
        'authorized_task_sha256': sha256_file(evidence / 'authorized_task.md'),
        'runtime_manifest_sha256': sha256_file(evidence / 'runtime_manifest.json'),
        'head': subprocess.check_output(['git', 'rev-parse', 'HEAD'],
                                        cwd=PROJECT.parent, text=True).strip(),
    }
    (evidence / 'inputs.json').write_text(
        json.dumps(info, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(info, ensure_ascii=False))


if __name__ == '__main__':
    main()
