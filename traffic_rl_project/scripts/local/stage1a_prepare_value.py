"""Freeze the approved C/V window without registering or starting any task."""
import argparse
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import yaml

PROJECT = Path(__file__).resolve().parents[2]
WSL_PYTHON = '/home/chano/miniconda3/envs/traffic_rl/bin/python'
KIND = 'value_target_denominator_v3_1'
OVERLAY = (
    'src/algorithms/mappo_agent.py', 'src/trainer/config_schema.py',
    'src/trainer/stage1a_earlystop.py', 'src/trainer/train_runner.py',
    'src/trainer/value_target_observer.py', 'src/trainer/stage1a_value.py',
    'src/trainer/stage1a_value_preflight.py', 'scripts/probes/value_window_replay.py',
    'scripts/local/stage1a_run.py', 'scripts/local/stage1a_guard.ps1',
    'scripts/local/stage1a_prepare_value.py',
)


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def wsl(path):
    value = Path(path).resolve().as_posix()
    return f'/mnt/{value[0].lower()}/{value[3:]}' if ':' in value else value


def write(path, obj):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2, allow_nan=False)


def prepare(args):
    previous = args.previous.resolve()
    evidence = args.evidence.resolve()
    if evidence.exists() or not evidence.name.startswith('stage1a_value_s2_'):
        raise RuntimeError('fresh value-window evidence directory required')
    approval = json.loads(args.authorization.read_text(encoding='utf-8'))
    if approval.get('owner_reply') != '批准上述完整范围':
        raise RuntimeError('full owner authorization required')
    source = previous / 'runtime'
    old_inputs = json.loads((previous / 'inputs.json').read_text())
    old_manifest = json.loads((previous / 'runtime_manifest.json').read_text())
    if sha(previous / 'runtime_manifest.json') != old_inputs['runtime_manifest_sha256']:
        raise RuntimeError('previous source manifest changed')
    evidence.mkdir(parents=True)
    runtime = evidence / 'runtime'
    runtime.mkdir()
    for directory in ('src', 'configs', 'scripts'):
        shutil.copytree(source / directory, runtime / directory,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copy2(source / 'run_training.py', runtime / 'run_training.py')
    for rel, expected in old_manifest.items():
        if not rel.startswith('outputs/sim_validation/'):
            continue
        old_path = source / rel
        if not old_path.is_file():
            old_path = Path(old_inputs['verified_preflight']['source_runtime']) / rel
            if not old_path.is_file():
                old_path = PROJECT / rel
        if sha(old_path) != expected:
            raise RuntimeError(f'frozen validation input differs: {rel}')
        target = runtime / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old_path, target)
    overlay_hashes = {}
    for rel in OVERLAY:
        target = runtime / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT / rel, target)
        overlay_hashes[rel] = sha(target)
    tag = evidence.name
    root = runtime / 'outputs/checkpoints/formation_10kt_1plus108' / tag
    root.mkdir(parents=True)
    old_root = source / 'outputs/checkpoints/formation_10kt_1plus108' / old_inputs['train_tag']
    shutil.copy2(old_root / 'base_experiment.yaml', root / 'base_experiment.yaml')
    base = yaml.safe_load((root / 'base_experiment.yaml').read_text(encoding='utf-8'))
    for arm in ('C', 'V'):
        cfg = copy_config(base, tag, arm)
        for directory in cfg['dirs'].values():
            (runtime / directory).mkdir(parents=True, exist_ok=False)
        arm_root = root / arm
        with (arm_root / 'experiment.yaml').open('x', encoding='utf-8') as stream:
            yaml.safe_dump(cfg, stream, allow_unicode=True, sort_keys=False)
        shutil.copy2(old_root / 'C/bc_warmstart.pt', arm_root / 'bc_warmstart.pt')
        if sha(arm_root / 'bc_warmstart.pt') != old_inputs['source_bc_sha256']:
            raise RuntimeError('wrong BC checkpoint')
    shutil.copy2(args.authorization, root / 'owner_authorization.json')
    shutil.copy2(args.authorization, evidence / 'owner_authorization.json')
    shutil.copy2(PROJECT / 'docs/logs/RESULT.md', evidence / 'authorized_task.md')
    design = PROJECT / (
        'outputs/logs/review/stage1a_value_target_basis_20261229_01/design_v3_1.yaml')
    shutil.copy2(design, evidence / 'design_v3_1.yaml')
    shutil.copy2(source / 'src/algorithms/mappo_agent.py',
                 evidence / 'original_control_agent.py')
    binding = json.loads(Path(old_inputs['verified_preflight']['path'].replace(
        '/mnt/d/', 'D:/')).read_text(encoding='utf-16'))
    original_eval = (Path(old_inputs['verified_preflight']['source_runtime'].replace(
        '/mnt/d/', 'D:/')) / next(iter(binding['bc_originals_sha256'])).rsplit('/', 1)[0])
    original_capture = Path(binding['capture'].replace('/mnt/d/', 'D:/'))
    if sha(original_capture) != binding['capture_sha256']:
        raise RuntimeError('archived real input changed')
    manifest = {}
    for directory in ('src', 'configs', 'scripts'):
        for path in sorted((runtime / directory).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                manifest[path.relative_to(runtime).as_posix()] = sha(path)
    manifest['run_training.py'] = sha(runtime / 'run_training.py')
    for path in sorted((runtime / 'outputs/sim_validation').rglob('*')):
        if path.is_file():
            manifest[path.relative_to(runtime).as_posix()] = sha(path)
    write(evidence / 'runtime_manifest.json', manifest)
    write(root / 'value_runtime_manifest.json', manifest)
    inputs = dict(
        train_tag=tag, capture_tag='archived_real_input_no_new_collection',
        runtime=wsl(runtime), source_runtime=wsl(source),
        source_bc_sha256=old_inputs['source_bc_sha256'],
        source_config_sha256=old_inputs['source_config_sha256'],
        runtime_manifest_sha256=sha(evidence / 'runtime_manifest.json'),
        authorized_task_sha256=sha(evidence / 'authorized_task.md'),
        experiment_kind=KIND, real_capture=wsl(original_capture),
        real_capture_sha256=sha(original_capture),
        original_agent=wsl(evidence / 'original_control_agent.py'),
        bc_original_eval=wsl(original_eval))
    write(evidence / 'inputs.json', inputs)
    spec = importlib.util.spec_from_file_location(
        'fresh_template', PROJECT / 'scripts/local/stage1a_prepare_fresh.py')
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    command = (
        f'exec {WSL_PYTHON} -u scripts/local/stage1a_run.py --scheduled '
        f'--evidence {wsl(evidence)} >> {wsl(evidence)}/run.log 2>&1')
    vbs_command = f'wsl.exe --cd {wsl(runtime)} -e /bin/bash -lc "{command}"'
    (evidence / 'launch.vbs').write_text(
        'Option Explicit\nIf WScript.Arguments.Count <> 0 Then WScript.Quit 2\n'
        'Dim sh\nSet sh = CreateObject("WScript.Shell")\n'
        f'sh.Run "{vbs_command.replace(chr(34), chr(34) * 2)}", 0, False\n',
        encoding='ascii')
    (evidence / 'schedule.ps1').write_text(
        fresh.SCHEDULE_TEMPLATE.replace('WSL_PYTHON_PLACEHOLDER', WSL_PYTHON),
        encoding='ascii')
    write(evidence / 'deployment.json', dict(
        inputs=inputs, overlays=overlay_hashes, prepared=True,
        tasks_registered=False, training_started=False,
        isolation='frozen C numerical tree plus explicitly listed adaptation files'))
    return inputs


def copy_config(base, tag, arm):
    config = yaml.safe_load(yaml.safe_dump(base))
    config['name'] = f'{tag}_{arm}'
    config['algo_params']['early_stop_coverage'] = 'last'
    config['algo_params']['value_target_allocation'] = (
        'legacy' if arm == 'C' else 'conserve_total')
    config['dirs'] = {
        key: f'outputs/{kind}/formation_10kt_1plus108/{tag}/{arm}'
        for key, kind in (('checkpoint_dir', 'checkpoints'),
                          ('results_dir', 'results'), ('figures_dir', 'figures'))}
    return config


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--authorization', type=Path, required=True)
    print(json.dumps(prepare(parser.parse_args()), indent=2))
