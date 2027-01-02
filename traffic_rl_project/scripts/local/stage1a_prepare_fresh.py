"""Prepare a fresh stage 1a label from the previous frozen runtime.

This is a preparation-only replacement for the historical per-evidence
prepare_fresh.py. It never registers or starts a scheduled task.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import yaml

PROJECT = Path(__file__).resolve().parents[2]
WSL_PYTHON = '/home/chano/miniconda3/envs/traffic_rl/bin/python'

SCHEDULE_TEMPLATE = r'''param([Parameter(Mandatory=$true)][ValidateSet('plan','register','start')][string]$Mode)
$ErrorActionPreference = 'Stop'
$e = $PSScriptRoot
$info = Get-Content -LiteralPath "$e\inputs.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$prefix = "MultiAgent_$($info.train_tag)_s1a"
$guard = "${prefix}_guard"
$guardPs = "$e\runtime\scripts\local\stage1a_guard.ps1"
$launch = "$e\launch.vbs"
$guardArg = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $guardPs + '" -Evidence "' + $e + '" -Mode check'
$startArg = '//B //Nologo "' + $launch + '"'
if ($Mode -eq 'plan') {
    if (!(Test-Path -LiteralPath $guardPs) -or !(Test-Path -LiteralPath $launch)) {
        throw 'Generated launch or guard wrapper is missing'
    }
    [ordered]@{
        evidence = $e; runtime = $info.runtime
        guard_task = $guard; start_task = $prefix
        guard_wrapper = $guardPs; guard_action = $guardArg
        launch_file = $launch; start_action = $startArg
        guard_wrapper_sha256 = (Get-FileHash -LiteralPath $guardPs -Algorithm SHA256).Hash
        launch_sha256 = (Get-FileHash -LiteralPath $launch -Algorithm SHA256).Hash
    } | ConvertTo-Json -Depth 10
    exit 0
}
$user = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
if ($Mode -eq 'register') {
    if ((Get-ScheduledTask -TaskName $prefix -ErrorAction SilentlyContinue) -or
        (Get-ScheduledTask -TaskName $guard -ErrorAction SilentlyContinue)) {
        throw 'Fresh task name already exists'
    }
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -WakeToRun -StartWhenAvailable -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -Hidden
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(3) `
        -RepetitionInterval (New-TimeSpan -Minutes 3) -RepetitionDuration (New-TimeSpan -Days 7)
    $guardAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $guardArg
    Register-ScheduledTask -TaskName $guard -Action $guardAction -Trigger $trigger `
        -Settings $settings -Principal $user | Out-Null
    $once = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -Hidden
    $startAction = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument $startArg
    Register-ScheduledTask -TaskName $prefix -Action $startAction -Settings $once `
        -Principal $user | Out-Null
    Export-ScheduledTask -TaskName $guard |
        Set-Content -LiteralPath "$e\guard_task.xml" -Encoding Unicode
    Export-ScheduledTask -TaskName $prefix |
        Set-Content -LiteralPath "$e\start_task.xml" -Encoding Unicode
    Start-ScheduledTask -TaskName $guard
    Write-Output 'Guard registered and triggered; formal training not started'
    exit 0
}
if (Test-Path -LiteralPath "$e\launched") { throw 'Already launched' }
$g = Get-ScheduledTask -TaskName $guard
$gi = Get-ScheduledTaskInfo -TaskName $guard
$settings = $g.Settings
$heartbeatPath = "$e\closer.ok"
if (!(Test-Path -LiteralPath $heartbeatPath)) { throw 'Heartbeat missing' }
$hb = Get-Content -LiteralPath $heartbeatPath -Raw -Encoding UTF8 | ConvertFrom-Json
$actual = Get-Content -LiteralPath "$e\guard_task_runs.jsonl" -Tail 1 | ConvertFrom-Json
$boot = (& wsl.exe -e cat /proc/sys/kernel/random/boot_id).Trim()
$nowText = & wsl.exe --cd $info.runtime -e WSL_PYTHON_PLACEHOLDER `
    -c "import time; print(repr(time.clock_gettime(time.CLOCK_BOOTTIME)))"
if ($LASTEXITCODE -ne 0) { throw 'Cannot read reader CLOCK_BOOTTIME' }
$age = [double]$nowText.Trim() - [double]$hb.boottime_s
if ($gi.LastTaskResult -ne 0 -or $g.State -ne 'Ready' -or $hb.rc -ne 0 -or
    $hb.writer -ne 'stage1a_guard' -or $hb.clock_source -ne 'CLOCK_BOOTTIME' -or
    !$hb.boot_id -or $hb.boot_id -ne $boot -or $age -lt 0 -or $age -gt 180 -or
    $actual.rc -ne 0 -or $actual.receipt.checked_at -ne $hb.checked_at -or
    $settings.DisallowStartIfOnBatteries -or $settings.StopIfGoingOnBatteries -or
    !$settings.WakeToRun -or !$settings.StartWhenAvailable -or
    $settings.RestartCount -lt 3 -or $settings.MultipleInstances -ne 'IgnoreNew' -or
    $g.Actions.Arguments -notlike ('*' + $guardPs + '*') -or
    $g.Actions.Arguments -notlike ('*' + $e + '*')) {
    throw 'Independent guard settings, actual return code or heartbeat invalid'
}
[ordered]@{verified = $true; guard_result = 0; task_name = $prefix
    guard_last_run = $gi.LastRunTime.ToString('o'); heartbeat = $hb
    heartbeat_monotonic_age_s = $age
    actual_task_run = $actual; guard_action = $g.Actions.Arguments
    guard_executable = $g.Actions.Execute
    settings = [ordered]@{battery_start = $settings.DisallowStartIfOnBatteries
        battery_stop = $settings.StopIfGoingOnBatteries; wake = $settings.WakeToRun
        start_when_available = $settings.StartWhenAvailable
        restart_count = $settings.RestartCount
        multiple_instances = [string]$settings.MultipleInstances}
} | ConvertTo-Json -Depth 10 |
    Set-Content -LiteralPath "$e\closer_settings.json" -Encoding UTF8
New-Item -ItemType File -Path "$e\launched" -Value (Get-Date -Format o) -ErrorAction Stop | Out-Null
Start-ScheduledTask -TaskName $prefix
Write-Output "Started one-shot $prefix with verified independent guard"
'''


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def wsl_path(path):
    path = Path(path).resolve()
    if os.name == 'nt':
        drive = path.drive[:1].lower()
        if not drive:
            raise RuntimeError('evidence and runtime must be on a local drive')
        rest = path.as_posix().split(':', 1)[1].lstrip('/')
        return f'/mnt/{drive}/{rest}'
    if not path.is_absolute():
        raise RuntimeError('expected an absolute path')
    return path.as_posix()


def write_json(path, payload):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)


def load_worktree_prepare(project=PROJECT):
    path = Path(project) / 'scripts/local/stage1a_prepare.py'
    spec = importlib.util.spec_from_file_location('stage1a_prepare_current', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(previous, evidence, tag, project=PROJECT):
    """Create an unregistered deployment from a previous frozen evidence tree."""
    previous = Path(previous).resolve()
    evidence = Path(evidence).resolve()
    project = Path(project).resolve()
    if not tag or Path(tag).name != tag:
        raise RuntimeError('invalid new label')
    if evidence.exists():
        raise RuntimeError('fresh deployment destination already exists')
    if evidence.name != tag:
        raise RuntimeError('new label must match evidence directory name')
    if not (previous / 'FAILED').is_file():
        raise RuntimeError('previous run is not the expected FAILED run')
    if not ((previous / 'closer_settings.json').is_file()
            or (previous / 'guard_settings.json').is_file()):
        raise RuntimeError('previous guard receipt is missing')
    previous_runtime = previous / 'runtime'
    previous_inputs = json.loads((previous / 'inputs.json').read_text(encoding='utf-8'))
    previous_tag = previous_inputs['train_tag']
    manifest_path = previous / 'runtime_manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if sha(manifest_path) != previous_inputs['runtime_manifest_sha256']:
        raise RuntimeError('previous frozen manifest hash mismatch')
    if sha(previous / 'original_mappo_agent.py') != previous_inputs['original_agent_sha256']:
        raise RuntimeError('previous original implementation hash mismatch')
    if not previous_inputs.get('verified_preflight'):
        raise RuntimeError('previous accepted preflight binding is missing')

    evidence.mkdir(parents=True)
    runtime = evidence / 'runtime'
    runtime.mkdir()
    for name in ('src', 'configs', 'scripts'):
        shutil.copytree(previous_runtime / name, runtime / name,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copy2(previous_runtime / 'run_training.py', runtime / 'run_training.py')

    # Overlay repaired supervision immediately after the old scripts are copied
    # and before copying SPEED_TABLE/creating runtime outputs/. The historical
    # frozen numerical files remain byte-identical and are checked below.
    if (runtime / 'outputs').exists():
        raise RuntimeError('fresh runtime unexpectedly has outputs before supervision')
    worktree_prepare = load_worktree_prepare(project)
    supervision = worktree_prepare.copy_supervision(runtime)
    if (runtime / 'outputs').exists():
        raise RuntimeError('supervision copy created runtime outputs')
    compile((runtime / 'scripts/local/stage1a_run.py').read_bytes(),
            'stage1a_run.py', 'exec')

    for name, expected in manifest.items():
        if not name.startswith('outputs/sim_validation/'):
            continue
        source = previous_runtime / name
        if not source.is_file():
            fallback = previous_inputs['verified_preflight'].get('source_runtime')
            candidate = Path(fallback) / name if fallback else None
            if candidate is None or not candidate.is_file():
                raise RuntimeError(f'missing frozen validation input: {name}')
            source = candidate
        if sha(source) != expected:
            raise RuntimeError(f'frozen validation input differs: {name}')
        target = runtime / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    shutil.copy2(manifest_path, evidence / 'runtime_manifest.json')
    shutil.copy2(previous / 'original_mappo_agent.py', evidence / 'original_mappo_agent.py')
    originals = previous / 'original_authorized_task.md'
    if not originals.is_file():
        originals = previous / 'authorized_task.md'
    shutil.copy2(originals, evidence / 'original_authorized_task.md')
    shutil.copy2(project / 'docs/logs/RESULT.md', evidence / 'authorized_task.md')
    current = project / 'outputs/logs/review/current_stage1a.json'
    if current.is_file():
        shutil.copy2(current, evidence / 'previous_current_stage1a.json')

    old_train = (previous_runtime / 'outputs/checkpoints/formation_10kt_1plus108'
                 / previous_tag)
    new_train = (runtime / 'outputs/checkpoints/formation_10kt_1plus108' / tag)
    new_train.mkdir(parents=True)
    shutil.copy2(old_train / 'base_experiment.yaml', new_train / 'base_experiment.yaml')
    base = yaml.safe_load((new_train / 'base_experiment.yaml').read_text(encoding='utf-8'))
    configs = {}
    for arm in ('C', 'E'):
        text = (old_train / arm / 'experiment.yaml').read_text(encoding='utf-8')
        text = text.replace(previous_tag, tag)
        cfg = yaml.safe_load(text)
        expected = dict(base)
        expected['name'] = f'{tag}_{arm}'
        expected['algo_params'] = dict(base['algo_params'])
        expected['algo_params']['early_stop_coverage'] = 'last' if arm == 'C' else 'full'
        expected['dirs'] = {
            key: f'outputs/{kind}/formation_10kt_1plus108/{tag}/{arm}'
            for key, kind in (('checkpoint_dir', 'checkpoints'),
                              ('results_dir', 'results'),
                              ('figures_dir', 'figures'))
        }
        if cfg != expected or cfg['episodes'] != 20 or cfg['seed'] != 2:
            raise RuntimeError(f'frozen recipe changed: {arm}')
        for directory in cfg['dirs'].values():
            (runtime / directory).mkdir(parents=True, exist_ok=False)
        checkpoint = new_train / arm
        (checkpoint / 'experiment.yaml').write_text(text, encoding='utf-8')
        shutil.copy2(old_train / arm / 'bc_warmstart.pt',
                     checkpoint / 'bc_warmstart.pt')
        if sha(checkpoint / 'bc_warmstart.pt') != previous_inputs['source_bc_sha256']:
            raise RuntimeError('frozen BC does not match')
        configs[arm] = {
            'experiment_sha256': sha(checkpoint / 'experiment.yaml'),
            'bc_sha256': sha(checkpoint / 'bc_warmstart.pt'),
            'dirs': cfg['dirs'],
        }

    production = {}
    for name, expected_hash in manifest.items():
        if name.startswith(('outputs/', 'scripts/local/stage1a_')):
            continue
        actual = sha(runtime / name)
        if actual != expected_hash:
            raise RuntimeError(f'frozen implementation differs: {name}')
        production[name] = actual

    inputs = dict(previous_inputs)
    inputs.update({
        'train_tag': tag,
        'runtime': wsl_path(runtime),
        'authorized_task_sha256': sha(evidence / 'authorized_task.md'),
        'runtime_manifest_sha256': sha(evidence / 'runtime_manifest.json'),
        'verified_preflight': dict(previous_inputs['verified_preflight']),
    })
    write_json(evidence / 'inputs.json', inputs)

    command = (
        f'exec {WSL_PYTHON} -u scripts/local/stage1a_run.py --scheduled '
        f'--evidence {wsl_path(evidence)} >> {wsl_path(evidence)}/run.log 2>&1'
    )
    vbs_command = f'wsl.exe --cd {wsl_path(runtime)} -e /bin/bash -lc "{command}"'
    vbs = (
        'Option Explicit\n'
        'If WScript.Arguments.Count <> 0 Then WScript.Quit 2\n'
        'Dim sh\nSet sh = CreateObject("WScript.Shell")\n'
        f'sh.Run "{vbs_command.replace(chr(34), chr(34) * 2)}", 0, False\n'
    )
    (evidence / 'launch.vbs').write_text(vbs, encoding='ascii')
    schedule = SCHEDULE_TEMPLATE.replace(
        'WSL_PYTHON_PLACEHOLDER', WSL_PYTHON).replace('\r\n', '\n')
    (evidence / 'schedule.ps1').write_text(schedule, encoding='ascii')

    write_json(evidence / 'deployment.json', {
        'train_tag': tag,
        'previous_failed_evidence': wsl_path(previous),
        'source_runtime': wsl_path(previous_runtime),
        'runtime': wsl_path(runtime),
        'production_sha256': production,
        'configs': configs,
        'supervision_source_and_copy_sha256': supervision,
        'preflight': inputs['verified_preflight'],
        'start_from_frozen_BC': True,
        'no_training_started_by_preparation': True,
        'tasks_registered': False,
        'current_registration_changed': False,
    })
    shutil.copy2(Path(__file__), evidence / 'prepare_fresh.py')
    write_json(evidence / 'prepared.json', {
        'evidence': tag,
        'runtime': wsl_path(runtime),
        'explicit_launch': wsl_path(evidence / 'launch.vbs'),
        'explicit_guard_wrapper': wsl_path(runtime / 'scripts/local/stage1a_guard.ps1'),
        'tasks_registered': False,
        'ready_for_separate_authorization': True,
        'prepared_at': datetime.now().isoformat(),
    })
    return {'evidence': tag, 'runtime': wsl_path(runtime), 'configs': configs}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--project', type=Path, default=PROJECT)
    args = parser.parse_args(argv)
    print(json.dumps(prepare(args.previous, args.evidence, args.tag, args.project),
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
