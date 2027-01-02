"""Local default-off old-path full-route reproduction (RESULT next-batch scope).

Preflight locks inputs/config/source and records process, start-condition,
0.8.2 applicability, output isolation, disk and wall-clock checks.  Run mode
executes the 11 frozen full-route evaluations serially through the original
``paired_reward_collector.py`` entry, compares every completed run immediately
against its historical reference (result/endpoint/args/intervals/trajectory/
ed-audit arrays + metadata diff), verifies H0 expert env_final_ed and M
ablation mapping reconstruction, and stops at the first difference or missing
artifact.  It never edits production code or historical inputs.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import torch
import yaml

ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = ROOT.parent
OUT_ROOT_DEFAULT = ROOT / 'outputs/logs/review/oldpath_fullroute_repro_20261220'
HANDOFF = (ROOT / 'outputs/checkpoints/formation_10kt_1plus108/'
           'handoff_traction_s2_20261218_100404')
H0_YAML = HANDOFF / 'H0/experiment.yaml'
H1_YAML = HANDOFF / 'H1/experiment.yaml'
M_YAML = (ROOT / 'outputs/logs/review/handoff_traction_20261218/'
          'chase_lift_ablation_20261219/experiment_chase_skip.yaml')
PAIRS = ROOT / 'outputs/logs/review/handoff_traction_20261218/chase_lift_ablation_20261219'
H0_RULE = HANDOFF / 'H0/eval/rule'
MANIFEST = (ROOT / 'outputs/logs/review/chase_dual_rate_d4_d5_acceptance_20261220/'
            'protected_docs.sha256')
MANIFEST_SHA256 = '8792ee2029414b64c7b1d04ffbdbad48ac20a15e7531b53a50d30ae521a20ee9'
EXPECTED_CONFIG_SHA = {
    'H0': 'fb3ae95283528b6e78cc39d0bc3becfc499b7160698528380f6bed32755624ac',
    'H1': '591b58ec982694a95a4f33456e6e5c7cf3939db2b8a7c74453a963b650bdda4b',
    'M': 'acd70c723f028047169d2547cb369803369058fdc4a079ddab0167db9305090a',
}
EXPECTED_CHECKPOINTS = {
    'H0_BC': 'c4bcf2d3590365dd9b372cf3f84fbed1c21ac02af02e4bd8fec0abd507fa8be8',
    'H1_BC': 'ed6ce37058a4c81629860f2a5f7c6fd94dec48409fb713a8c20ba7ca86047432',
    'ep5': 'd0d763d5d3c7f5544aa70de5c1e35521dd61c8c99ca2d6f81b8d54262ce29455',
    'ep10': '0190a0f1a3e027b02435f4fc7d04d39a9b7e63ff6910bcf3a0e9beaf7ae564ba',
    'ep15': 'a548c063029654919a5485a4a08b42055f32f40d0852d325975c0a3bdd72635a',
    'ep20': '00e1a30bd7f3b654f75de69295f56ec83f220580fd5001964025c4ceff533282',
}
HISTORICAL_COLLECTOR_SHA = '8783b9e10690d746632596c7eb82daaf0b37e911af75c879d223ac3b177ba784'
HISTORICAL_COMMIT = '0b7b49925defd8a2332682253bcd4785e5975cdf'
HISTORICAL_ELAPSED_S = 3994.2
WALL_LIMIT_S = 2 * 3600
RUN_TIMEOUT_S = 20 * 60
RESERVE_BYTES = 5 * 1024 ** 3
EXPECTED_FILES = (
    'result.json', 'trajectory.npz', 'intervals.json',
    'ed_audit_decompose_m1_ms45000_r0.npz',
)
METADATA_ALLOWED_DIFF = (
    'source_sha256', 'collector_sha256', 'git_commit', 'entry', 'python',
)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, Path):
        return str(obj)
    if torch.is_tensor(obj):
        return obj.detach().cpu().tolist()
    if isinstance(obj, (bool, int, float, str)) or obj is None:
        return obj
    if callable(obj):
        return f'<callable:{getattr(obj, "__name__", type(obj).__name__)}>'
    return repr(obj)


def _atomic_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(_jsonable(obj), ensure_ascii=False, indent=2),
                   encoding='utf-8')
    os.replace(tmp, path)


def _read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _now():
    return dt.datetime.now().isoformat(timespec='seconds')


def _run_key_specs():
    specs = []

    def add(name, point, arm, ckpt_key, exp_key, exp_rel, ckpt_rel, skip):
        ref = H0_RULE if point == 'H0_rule' else PAIRS / f'{point}__{arm}'
        specs.append({
            'name': name, 'point': point, 'arm': arm,
            'ckpt_key': ckpt_key, 'exp_key': exp_key,
            'ckpt_rel': ckpt_rel, 'exp_rel': exp_rel,
            'ref_dir': str(ref),
            'arg_paths': 'relative' if point == 'H0_rule' else 'absolute',
            'rule_only': point == 'H0_rule', 'skip': bool(skip),
            'expected_policy_mode': (
                'zero_residual' if point == 'H0_rule' else 'deterministic'),
        })

    add('H0_rule', 'H0_rule', 'rule', 'H0_BC', 'H0',
        'outputs/checkpoints/formation_10kt_1plus108/'
        'handoff_traction_s2_20261218_100404/H0/experiment.yaml',
        'outputs/checkpoints/formation_10kt_1plus108/'
        'handoff_traction_s2_20261218_100404/H0/bc_warmstart.pt',
        False)
    for point, suffix, ckpt_name in (
            ('H1_BC', 'bc_warmstart.pt', 'bc_warmstart.pt'),
            ('ep5', 'mappo_fleet_ep5_dec_ad2_cp_seed2.pt',
             'mappo_fleet_ep5_dec_ad2_cp_seed2.pt'),
            ('ep10', 'mappo_fleet_ep10_dec_ad2_cp_seed2.pt',
             'mappo_fleet_ep10_dec_ad2_cp_seed2.pt'),
            ('ep15', 'mappo_fleet_ep15_dec_ad2_cp_seed2.pt',
             'mappo_fleet_ep15_dec_ad2_cp_seed2.pt'),
            ('ep20', 'mappo_fleet_ep20_dec_ad2_cp_seed2.pt',
             'mappo_fleet_ep20_dec_ad2_cp_seed2.pt')):
        for arm, skip in (('orig', False), ('chase_skip', True)):
            exp_rel = (
                str(M_YAML.relative_to(ROOT)).replace('\\', '/') if skip
                else str(H1_YAML.relative_to(ROOT)).replace('\\', '/'))
            ckpt_rel = (
                'outputs/checkpoints/formation_10kt_1plus108/'
                f'handoff_traction_s2_20261218_100404/H1/{ckpt_name}')
            add(f'{point}__{arm}', point, arm, point, 'M' if skip else 'H1',
                exp_rel, ckpt_rel, skip)
    return specs


RUN_SPECS = _run_key_specs()


def _source_hashes():
    out = {}
    for p in sorted((ROOT / 'src').rglob('*.py')):
        out[str(p.relative_to(ROOT)).replace('\\', '/')] = _sha256_file(p)
    return out


def _dict_diff(old, new, prefix=''):
    diffs = []
    if isinstance(old, dict) and isinstance(new, dict):
        for k in sorted(set(old) | set(new)):
            p = f'{prefix}.{k}'.strip('.')
            if k not in old:
                diffs.append({'path': p, 'left': '<absent>', 'right': new[k]})
            elif k not in new:
                diffs.append({'path': p, 'left': old[k], 'right': '<absent>'})
            else:
                diffs.extend(_dict_diff(old[k], new[k], p))
    elif isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for i, (a, b) in enumerate(zip(old, new)):
            diffs.extend(_dict_diff(a, b, f'{prefix}[{i}]'))
    elif old != new:
        diffs.append({'path': prefix, 'left': old, 'right': new})
    return diffs


def _manifest_check():
    script = (
        f'manifest={MANIFEST}\n'
        f'echo "{MANIFEST_SHA256}  $manifest" | sha256sum -c -\n'
        'find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs '
        '-type f ! -path \'*/__pycache__/*\' '
        '! -path \'traffic_rl_project/docs/logs/RESULT.md\' '
        '! -path \'traffic_rl_project/docs/logs/PROCESS.md\' '
        '! -path \'traffic_rl_project/docs/logs/progress/PROGRESS_2026-12.md\' '
        '-print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | '
        'diff -u "$manifest" -')
    proc = subprocess.run(['bash', '-c', script], cwd=str(REPO_ROOT),
                          capture_output=True, text=True, timeout=120)
    return {
        'manifest': str(MANIFEST), 'expected_sha256': MANIFEST_SHA256,
        'actual_sha256': _sha256_file(MANIFEST) if MANIFEST.is_file() else None,
        'returncode': int(proc.returncode),
        'pass': bool(proc.returncode == 0),
        'stdout_tail': proc.stdout.strip().splitlines()[-5:],
        'stderr_tail': proc.stderr.strip().splitlines()[-5:],
    }


def _process_check():
    try:
        proc = subprocess.run(['ps', '-eo', 'pid,args'], capture_output=True,
                              text=True, check=True, timeout=15)
        out = proc.stdout
    except Exception as exc:
        return {'available': False, 'error': f'{type(exc).__name__}: {exc}',
                'active': [], 'parsed_pid_count': 0}
    needles = (
        'run_training.py', 'train_runner.py', 'reward_pilot.py',
        'obs_pair.py', 'handoff_pair.py', 'p3_ab_pair.py',
        'paired_reward_collector.py', 'evaluate_decompose.py',
        'src.evaluation.evaluate_decompose', 'chase_dual_rate_d_probe.py',
        'chase_dual_rate_d4_probe.py', 'chase_dual_rate_d5_budget.py',
        'oldpath_fullroute_repro.py',
    )
    own = os.getpid()
    active = []
    parsed = 0
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        parsed += 1
        if pid == own:
            continue
        if any(n in parts[1] for n in needles):
            active.append(f'{pid} {parts[1]}')
    return {'available': parsed > 0, 'active': active,
            'parsed_pid_count': parsed, 'error': None}


def _scheduled_task_check(task_name):
    exe = '/mnt/c/Windows/System32/schtasks.exe'
    try:
        proc = subprocess.run([exe, '/query', '/fo', 'CSV', '/nh'],
                              capture_output=True, timeout=30)
        names = []
        raw_text = proc.stdout.decode('gbk', errors='replace')
        for line in raw_text.splitlines():
            line = line.strip()
            if line.startswith('"\\'):
                names.append(line.split('"')[1].lstrip('\\'))
        return {
            'returncode': int(proc.returncode), 'available': proc.returncode == 0,
            'total_tasks': len(names), 'target_present': task_name in names,
            'target_name': task_name,
            'oldpath_tasks': sorted(n for n in names if 'oldpath' in n.lower()),
        }
    except Exception as exc:
        return {'available': False, 'error': f'{type(exc).__name__}: {exc}',
                'target_present': None, 'oldpath_tasks': []}


def _config_and_checkpoints_lock():
    out = {'configs': {}, 'checkpoints': {}, 'errors': []}
    for key, path, exp in (('H0', H0_YAML, EXPECTED_CONFIG_SHA['H0']),
                           ('H1', H1_YAML, EXPECTED_CONFIG_SHA['H1']),
                           ('M', M_YAML, EXPECTED_CONFIG_SHA['M'])):
        actual = _sha256_file(path) if path.is_file() else None
        out['configs'][key] = {
            'path': str(path), 'sha256': actual, 'expected_sha256': exp,
            'match': bool(actual == exp),
        }
        if actual != exp:
            out['errors'].append(f'config_hash:{key}:{actual}!={exp}')
    ckpt_paths = {
        'H0_BC': HANDOFF / 'H0/bc_warmstart.pt',
        'H1_BC': HANDOFF / 'H1/bc_warmstart.pt',
        'ep5': HANDOFF / 'H1/mappo_fleet_ep5_dec_ad2_cp_seed2.pt',
        'ep10': HANDOFF / 'H1/mappo_fleet_ep10_dec_ad2_cp_seed2.pt',
        'ep15': HANDOFF / 'H1/mappo_fleet_ep15_dec_ad2_cp_seed2.pt',
        'ep20': HANDOFF / 'H1/mappo_fleet_ep20_dec_ad2_cp_seed2.pt',
    }
    run_inputs_path = PAIRS / 'run_inputs.json'
    run_inputs = _read_json(run_inputs_path)
    h0_ref_result = H0_RULE / 'result.json'
    h0_ref_meta = (_read_json(h0_ref_result).get('metadata', {})
                   if h0_ref_result.is_file() else {})
    for key, path in ckpt_paths.items():
        actual = _sha256_file(path) if path.is_file() else None
        exp = EXPECTED_CHECKPOINTS[key]
        if key == 'H0_BC':
            hist = h0_ref_meta.get('checkpoint_sha256')
        else:
            hist = (run_inputs.get('checkpoints', {}).get(key, {}) or {}).get('sha256')
        out['checkpoints'][key] = {
            'path': str(path), 'sha256': actual, 'expected_sha256': exp,
            'historical_run_inputs_sha256': hist,
            'match': bool(actual == exp and hist == exp),
        }
        if not out['checkpoints'][key]['match']:
            out['errors'].append(f'checkpoint_hash:{key}:{actual}!={exp}')
    return out


def _config_diff_lock():
    cfg = {
        'H0': yaml.safe_load(H0_YAML.read_text(encoding='utf-8')),
        'H1': yaml.safe_load(H1_YAML.read_text(encoding='utf-8')),
        'M': yaml.safe_load(M_YAML.read_text(encoding='utf-8')),
    }
    d_h0_h1 = _dict_diff(cfg['H0'], cfg['H1'])
    d_h1_m = _dict_diff(cfg['H1'], cfg['M'])
    # Only expected top-level name/dirs differences plus env_cfg handoff.
    h0_h1_expected = {
        'name', 'dirs.checkpoint_dir', 'dirs.results_dir', 'dirs.figures_dir',
        'env_cfg.follower_traction_handoff',
    }
    h1_m_expected = {'env_cfg.follower_chase_lift_ablation'}
    changed_h0_h1 = {d['path'] for d in d_h0_h1}
    changed_h1_m = {d['path'] for d in d_h1_m}
    no_fast_keys = all(
        'follower_chase_fast_policy' not in (c.get('env_cfg') or {}) and
        'follower_chase_fast_supply' not in (c.get('env_cfg') or {})
        for c in cfg.values())
    return {
        'H0_vs_H1_diffs': d_h0_h1,
        'H1_vs_M_diffs': d_h1_m,
        'H0_vs_H1_only_expected': bool(changed_h0_h1 <= h0_h1_expected),
        'H1_vs_M_only_ablation_key': bool(changed_h1_m == h1_m_expected),
        'no_fast_policy_keys_in_configs': bool(no_fast_keys),
        'pass': bool(
            changed_h0_h1 <= h0_h1_expected and
            changed_h1_m == h1_m_expected and no_fast_keys),
        'configs': cfg,
    }


def _runtime_default_off_readback():
    from src.environments.train_fleet_env import TrainFleetEnv
    results = {}
    for key, path in (('H0', H0_YAML), ('H1', H1_YAML), ('M', M_YAML)):
        raw = yaml.safe_load(path.read_text(encoding='utf-8'))
        env = TrainFleetEnv(copy.deepcopy(raw['env_cfg']))
        try:
            schema = env.observation_schema
            results[key] = {
                'follower_chase_fast_policy': bool(
                    getattr(env, 'follower_chase_fast_policy', False)),
                'follower_chase_fast_supply_attr': getattr(
                    env, 'follower_chase_fast_supply', None),
                'follower_chase_lift_ablation': bool(
                    getattr(env, 'follower_chase_lift_ablation', False)),
                'follower_traction_handoff': bool(
                    getattr(env, 'follower_traction_handoff', False)),
                'schema_keys': sorted(schema.keys()),
                'schema_has_fast_keys': any(
                    'fast' in str(k) for k in schema.keys()),
            }
        finally:
            env.close()
    ok = all(
        r['follower_chase_fast_policy'] is False and
        r['schema_has_fast_keys'] is False
        for r in results.values())
    ok &= (results['H0']['follower_traction_handoff'] is False and
           results['H0']['follower_chase_lift_ablation'] is False and
           results['H1']['follower_traction_handoff'] is True and
           results['H1']['follower_chase_lift_ablation'] is False and
           results['M']['follower_traction_handoff'] is True and
           results['M']['follower_chase_lift_ablation'] is True)
    return {'envs': results, 'pass': bool(ok)}


def _start_conditions(out_root):
    rows = {}
    for key, path in (('H0', H0_YAML), ('H1', H1_YAML), ('M', M_YAML)):
        rel = str(path.relative_to(ROOT)).replace('\\', '/')
        log = out_root / 'logs' / f'start_conditions_{key}.log'
        proc = subprocess.run(
            [sys.executable, 'scripts/check_start_conditions.py',
             '--experiment', rel], cwd=str(ROOT),
            capture_output=True, text=True, timeout=60)
        log.write_text(proc.stdout + ('\n[stderr]\n' + proc.stderr
                                      if proc.stderr else ''),
                       encoding='utf-8')
        rows[key] = {
            'experiment': rel, 'returncode': int(proc.returncode),
            'pass': bool(proc.returncode == 0 and '[PASS]' in proc.stdout),
            'log': str(log.relative_to(ROOT)).replace('\\', '/'),
            'tail': proc.stdout.strip().splitlines()[-5:],
        }
    return {'rows': rows, 'pass': all(v['pass'] for v in rows.values())}


def _g1_applicability():
    questions = [
        ('判据锚有文献依据或 owner 明示依据？',
         '不适用：本项目为冻结权重的本地旧路径评估/复现，不是训练窗；判据仅为逐值复现历史归档，owner 本轮已批准执行。'),
        ('本改动在文献有对标物？',
         '不适用：零代码改动、零训练、零新机制；仅对当前默认关闭双频的代码做回归复现。'),
        ('是「从头训」或「奖励面完全不变的纯延长」？',
         '不适用：无训练、无优化器更新、无 reward 变更；仅确定性评估。'),
        ('确定性快评协议已写进启动脚本？',
         '适用但已满足于本评估范围：固定 60 km/h、eval_seed=0、49.6 km 整程、45000 步上限、decision_interval=10，逐条比对。'),
        ('塌缩机制（ADR-070）护栏是否在位？',
         '不适用：无训练更新与后续 episode；无塌缩可能。'),
        ('收账 closer 已注册并读回满足？',
         '不适用：零云实例/零云费用/无云上长跑；本地调度由 schtasks + VBS 管理并在收尾删除。'),
    ]
    return {
        'applicable': False,
        'reason': ('非训练窗：冻结权重本地整程评估、0 更新、0 云费用；'
                   '按 §4.15 先例 G1 开训六问不适用；仍执行输入锁/进程/起点/产物隔离检查。'),
        'questions': [
            {'id': i + 1, 'question': q, 'assessment': a}
            for i, (q, a) in enumerate(questions)
        ],
    }


def _reference_file_hashes():
    out = {}
    for spec in RUN_SPECS:
        d = Path(spec['ref_dir'])
        row = {'ref_dir': str(d), 'files': {}, 'missing': []}
        for name in EXPECTED_FILES:
            p = d / name
            if not p.is_file():
                row['missing'].append(name)
                continue
            row['files'][name] = {
                'bytes': p.stat().st_size, 'sha256': _sha256_file(p),
            }
        out[spec['name']] = row
    return out


def _planned_command(spec, out_root):
    ckpt_arg = spec['ckpt_rel']
    exp_arg = spec['exp_rel']
    if spec['arg_paths'] == 'absolute':
        ckpt_arg = str(ROOT / ckpt_arg)
        exp_arg = str(ROOT / exp_arg)
    out_dir = out_root / 'runs' / spec['name']
    cmd = [
        sys.executable, 'scripts/probes/paired_reward_collector.py',
        '--checkpoint', ckpt_arg, '--experiment', exp_arg,
        '--eval-seed', '0', '--max-steps', '45000',
        '--fixed-speed', '60.0', '--out-dir', str(out_dir),
    ]
    if spec['rule_only']:
        cmd.append('--rule-only')
    return cmd


def preflight(out_root, approval_text):
    out_root = Path(out_root)
    if not out_root.is_absolute():
        out_root = (ROOT / out_root).resolve()
    errors = []
    checks = {}
    checks['approval_basis_nonempty'] = bool(
        approval_text and str(approval_text).strip())
    if not checks['approval_basis_nonempty']:
        errors.append('approval_basis_empty')
    checks['output_root_is_new'] = not out_root.exists()
    if not checks['output_root_is_new']:
        errors.append(f'output_root_exists:{out_root}')
    out_root.mkdir(parents=True, exist_ok=True)
    for sub in ('logs', 'runs', 'comparisons'):
        (out_root / sub).mkdir(exist_ok=True)
    (out_root / 'logs' / 'authorization.txt').write_text(
        str(approval_text).strip() + '\n', encoding='utf-8')
    manifest = _manifest_check()
    (out_root / 'logs' / 'manifest_check_intake.log').write_text(
        '\n'.join(manifest['stdout_tail'] + manifest['stderr_tail']) + '\n',
        encoding='utf-8')
    _atomic_json(out_root / 'logs' / 'manifest_check_intake.json', manifest)
    checks['manifest_pass'] = manifest['pass']
    if not manifest['pass']:
        errors.append('manifest_failed')
    process = _process_check()
    checks['process_check_pass'] = bool(
        process['available'] and not process['active'])
    if not checks['process_check_pass']:
        errors.append('process_check_failed')
    task_check = _scheduled_task_check('MultiAgent_oldpath_fullroute_repro_20261220')
    checks['task_name_absent'] = bool(task_check.get('target_present') is False)
    if not checks['task_name_absent']:
        errors.append('scheduled_task_name_conflict')
    frozen = _config_and_checkpoints_lock()
    checks['frozen_inputs_locked'] = bool(not frozen['errors'])
    if frozen['errors']:
        errors.extend(frozen['errors'])
    cfg_diff = _config_diff_lock()
    checks['config_diff_only_expected_keys'] = bool(cfg_diff['pass'])
    if not cfg_diff['pass']:
        errors.append('config_diff_unexpected')
    readback = _runtime_default_off_readback()
    checks['runtime_fast_default_off'] = bool(readback['pass'])
    if not readback['pass']:
        errors.append('runtime_default_off_failed')
    startcond = _start_conditions(out_root)
    checks['start_conditions_pass'] = bool(startcond['pass'])
    if not startcond['pass']:
        errors.append('start_conditions_failed')
    current_source = _source_hashes()
    run_inputs = _read_json(PAIRS / 'run_inputs.json')
    hist_source = run_inputs.get('source_sha256') or {}
    source_changes = {
        'changed': sorted(k for k in set(current_source) & set(hist_source)
                          if current_source[k] != hist_source.get(k)),
        'removed': sorted(set(hist_source) - set(current_source)),
        'added': sorted(set(current_source) - set(hist_source)),
    }
    collector_path = ROOT / 'scripts/probes/paired_reward_collector.py'
    collector_sha = _sha256_file(collector_path)
    checks['historical_reference_present'] = bool(
        _read_json(PAIRS / 'status.json').get('state') == 'all_done' and
        _read_json(PAIRS / 'status.json').get('runs'))
    if not checks['historical_reference_present']:
        errors.append('historical_reference_incomplete')
    ref_hashes = _reference_file_hashes()
    checks['reference_files_present'] = all(
        not row['missing'] for row in ref_hashes.values())
    if not checks['reference_files_present']:
        errors.append('reference_files_missing')
    # Verify planned args/path style match reference result.args exactly.
    arg_errors = []
    for spec in RUN_SPECS:
        ref = _read_json(Path(spec['ref_dir']) / 'result.json')
        ckpt_arg = spec['ckpt_rel']
        exp_arg = spec['exp_rel']
        if spec['arg_paths'] == 'absolute':
            ckpt_arg = str(ROOT / ckpt_arg)
            exp_arg = str(ROOT / exp_arg)
        if ref['args'].get('checkpoint') != ckpt_arg:
            arg_errors.append(f'{spec["name"]}:checkpoint_arg')
        if ref['args'].get('experiment') != exp_arg:
            arg_errors.append(f'{spec["name"]}:experiment_arg')
        if ref['args'].get('max_steps') != 45000 or \
                ref['args'].get('init_speed_kmh') != 60.0 or \
                ref['args'].get('eval_seed') != 0 or \
                ref['args'].get('random_init_speed') is not False or \
                ref['args'].get('decision_interval') != 10:
            arg_errors.append(f'{spec["name"]}:protocol_args')
    checks['planned_args_match_reference'] = not arg_errors
    if arg_errors:
        errors.extend(arg_errors)
    specs = []
    for spec in RUN_SPECS:
        cmd = _planned_command(spec, out_root)
        specs.append({
            'name': spec['name'], 'point': spec['point'], 'arm': spec['arm'],
            'ckpt_key': spec['ckpt_key'], 'exp_key': spec['exp_key'],
            'ref_dir': spec['ref_dir'], 'skip': spec['skip'],
            'rule_only': spec['rule_only'],
            'expected_policy_mode': spec['expected_policy_mode'],
            'checkpoint_path': str(ROOT / spec['ckpt_rel']),
            'experiment_path': str(ROOT / spec['exp_rel']),
            'out_dir': str(out_root / 'runs' / spec['name']),
            'command': cmd,
            'command_string': ' '.join(cmd),
        })
    usage = shutil.disk_usage(ROOT)
    estimated_new_bytes = sum(
        sum(f['bytes'] for f in row['files'].values())
        for row in ref_hashes.values())
    checks['disk_reserve_5gib'] = bool(
        usage.free >= RESERVE_BYTES + estimated_new_bytes)
    if not checks['disk_reserve_5gib']:
        errors.append('disk_reserve_failed')
    thread_info = {
        'torch_num_threads': int(torch.get_num_threads()),
        'torch_num_interop_threads': int(torch.get_num_interop_threads()),
        'OMP_NUM_THREADS': os.environ.get('OMP_NUM_THREADS'),
        'MKL_NUM_THREADS': os.environ.get('MKL_NUM_THREADS'),
        'python': sys.version,
        'torch': torch.__version__,
        'cuda_available': bool(torch.cuda.is_available()),
    }
    budget = {
        'historical_elapsed_s_sum_10': HISTORICAL_ELAPSED_S,
        'estimated_11_runs_linear_s': HISTORICAL_ELAPSED_S / 10 * 11,
        'estimated_11_runs_linear_min': HISTORICAL_ELAPSED_S / 10 * 11 / 60,
        'wall_cap_s': WALL_LIMIT_S,
        'wall_cap_hours': WALL_LIMIT_S / 3600,
        'estimated_trajectory_reference_bytes': estimated_new_bytes,
        'disk_free_bytes_before': int(usage.free),
        'reserve_bytes': RESERVE_BYTES,
    }
    planned = {
        'scope': {
            'task': '默认关闭双频的旧路径整程复现',
            'approval_text': str(approval_text).strip(),
            'result_scope_ref': 'docs/logs/RESULT.md 顶部下一批建议',
            'run_count': len(specs), 'zero_updates': True,
            'zero_cloud_cost': True, 'local_cpu_only': True,
            'full_route_protocol': {
                'init_speed_kmh': 60.0, 'route_end_m': 49600,
                'max_steps': 45000, 'decision_interval': 10,
                'eval_seed': 0,
            },
        },
        'runs_order': [s['name'] for s in specs],
        'runs': specs,
        'authorization_text': str(approval_text).strip(),
        'historical_reference': {
            'pairs_dir': str(PAIRS), 'h0_rule_dir': str(H0_RULE),
            'run_inputs_sha256': _sha256_file(PAIRS / 'run_inputs.json'),
            'status_sha256': _sha256_file(PAIRS / 'status.json'),
            'historical_elapsed_s_sum': HISTORICAL_ELAPSED_S,
        },
        'frozen_inputs': frozen,
        'config_diff': {
            'H0_vs_H1_diffs': cfg_diff['H0_vs_H1_diffs'],
            'H1_vs_M_diffs': cfg_diff['H1_vs_M_diffs'],
            'H0_vs_H1_only_expected': cfg_diff['H0_vs_H1_only_expected'],
            'H1_vs_M_only_ablation_key': cfg_diff['H1_vs_M_only_ablation_key'],
            'no_fast_policy_keys_in_configs': cfg_diff[
                'no_fast_policy_keys_in_configs'],
        },
        'runtime_default_off': readback,
        'start_conditions': startcond,
        'g1_applicability': _g1_applicability(),
        'process_check': process,
        'scheduled_task_check': task_check,
        'manifest_check': manifest,
        'frozen_input_hashes': {
            'configs': frozen['configs'],
            'checkpoints': frozen['checkpoints'],
            'collector_path': str(collector_path),
            'current_collector_sha256': collector_sha,
            'historical_collector_sha256': HISTORICAL_COLLECTOR_SHA,
            'collector_changed_from_historical': bool(
                collector_sha != HISTORICAL_COLLECTOR_SHA),
            'current_source_file_count': len(current_source),
            'current_source_tree_sha256': hashlib.sha256(
                json.dumps(current_source, sort_keys=True,
                           separators=(',', ':')).encode()).hexdigest(),
            'historical_source_file_count': len(hist_source),
            'source_diff_vs_historical': source_changes,
            'current_git_head': subprocess.run(
                ['git', 'rev-parse', 'HEAD'], cwd=str(REPO_ROOT),
                capture_output=True, text=True, check=True).stdout.strip(),
            'historical_git_commit': HISTORICAL_COMMIT,
            'reference_files': ref_hashes,
        },
        'threads': thread_info,
        'budget': budget,
        'out_root': str(out_root),
        'checks': checks,
        'errors': errors,
        'pass': bool(not errors and all(checks.values())),
        'created_at': _now(),
        'script_hashes': {
            'oldpath_fullroute_repro.py': _sha256_file(Path(__file__).resolve()),
            'launcher_sh': (
                _sha256_file(ROOT / 'scripts/probes/'
                             'run_oldpath_fullroute_repro_20261220.sh')
                if (ROOT / 'scripts/probes/'
                    'run_oldpath_fullroute_repro_20261220.sh').is_file()
                else None),
            'launcher_vbs': (
                _sha256_file(ROOT / 'scripts/probes/'
                             'run_oldpath_fullroute_repro_20261220.vbs')
                if (ROOT / 'scripts/probes/'
                    'run_oldpath_fullroute_repro_20261220.vbs').is_file()
                else None),
        },
    }
    _atomic_json(out_root / 'logs' / 'preflight.json', planned)
    (out_root / 'logs' / 'commands_planned.txt').write_text(
        '\n'.join(f'{s["name"]}: {s["command_string"]}' for s in specs) + '\n',
        encoding='utf-8')
    print(json.dumps({
        'mode': 'preflight', 'pass': planned['pass'], 'errors': errors,
        'out_root': str(out_root), 'runs': len(specs),
        'checks': checks,
    }, ensure_ascii=False, indent=2))
    return 0 if planned['pass'] else 1


def _exact_json_diff(a, b, path='root'):
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a.keys()) != set(b.keys()):
            return {'path': path, 'reason': 'dict_keys_mismatch',
                    'left': sorted(map(str, a.keys())),
                    'right': sorted(map(str, b.keys()))}
        for k in sorted(a.keys()):
            d = _exact_json_diff(a[k], b[k], f'{path}.{k}')
            if d:
                return d
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return {'path': path, 'reason': 'list_length_mismatch',
                    'left': len(a), 'right': len(b)}
        for i, (x, y) in enumerate(zip(a, b)):
            d = _exact_json_diff(x, y, f'{path}[{i}]')
            if d:
                return d
        return None
    if isinstance(a, bool) != isinstance(b, bool):
        return {'path': path, 'reason': 'type_mismatch',
                'left': a, 'right': b}
    if isinstance(a, float) and isinstance(b, float) and \
            math.isnan(a) and math.isnan(b):
        return None
    if a != b:
        return {'path': path, 'reason': 'value_mismatch',
                'left': a, 'right': b}
    return None


def _read_raw_entry(file_obj, info):
    file_obj.seek(info.header_offset)
    hdr = file_obj.read(30)
    if len(hdr) != 30:
        raise ValueError('truncated zip local header')
    sig, ver, flag, comp, tm, dt_, crc, csize, usize, fnlen, extralen = \
        struct.unpack('<4s5H3L2H', hdr)
    if sig != b'PK\x03\x04':
        raise ValueError('bad zip local header signature')
    file_obj.seek(info.header_offset + 30 + fnlen + extralen)
    data = file_obj.read(info.compress_size)
    if len(data) != info.compress_size:
        raise ValueError('truncated zip compressed entry')
    return data


def _first_array_diff(a, b):
    same_shape = a.shape == b.shape
    if not same_shape:
        return {'path': f'shape:{list(a.shape)}!={list(b.shape)}',
                'reason': 'shape_mismatch'}
    if a.dtype != b.dtype:
        return {'path': f'dtype:{a.dtype}!={b.dtype}',
                'reason': 'dtype_mismatch'}
    if a.dtype.kind in 'fc':
        eq = np.array_equal(a, b, equal_nan=True)
    else:
        eq = np.array_equal(a, b)
    if eq:
        return None
    if a.dtype.kind in 'fc':
        nan_a = np.isnan(a)
        nan_b = np.isnan(b)
        bad = ~((a == b) | (nan_a & nan_b))
    else:
        bad = a != b
    flat = int(np.flatnonzero(bad.reshape(-1))[0])
    idx = np.unravel_index(flat, a.shape)
    left = a[idx]
    right = b[idx]
    if a.dtype.kind in 'fc':
        finite = np.isfinite(a) & np.isfinite(b)
        diff = np.abs(a.astype(float) - b.astype(float))
        max_abs = float(np.max(diff[finite])) if finite.any() else None
    else:
        max_abs = None
    return {'path': f'{list(idx)}',
            'reason': 'value_mismatch',
            'index': [int(x) for x in idx],
            'left': _jsonable(left), 'right': _jsonable(right),
            'max_abs_diff_over_array': max_abs}


def _compare_npz(old_path, new_path):
    old_path, new_path = Path(old_path), Path(new_path)
    out = {
        'old': str(old_path), 'new': str(new_path),
        'equal': False, 'method': None, 'first_diff': None,
        'old_entries': [], 'new_entries': [],
    }
    if not old_path.is_file() or not new_path.is_file():
        out['first_diff'] = {'path': 'file', 'reason': 'missing_npz'}
        return out
    try:
        with zipfile.ZipFile(old_path, 'r') as zo, \
                zipfile.ZipFile(new_path, 'r') as zn:
            old_infos = {i.filename: i for i in zo.infolist()}
            new_infos = {i.filename: i for i in zn.infolist()}
            out['old_entries'] = sorted(old_infos)
            out['new_entries'] = sorted(new_infos)
            if set(old_infos) != set(new_infos):
                out['first_diff'] = {
                    'path': 'npz.entries', 'reason': 'entry_set_mismatch',
                    'missing_in_new': sorted(set(old_infos) - set(new_infos)),
                    'extra_in_new': sorted(set(new_infos) - set(old_infos)),
                }
                return out
            with open(old_path, 'rb') as fo, open(new_path, 'rb') as fn:
                raw_mismatch = None
                for name in sorted(old_infos):
                    io, in_ = old_infos[name], new_infos[name]
                    if io.file_size != in_.file_size or io.CRC != in_.CRC:
                        raw_mismatch = name
                        break
                    if _read_raw_entry(fo, io) != _read_raw_entry(fn, in_):
                        raw_mismatch = name
                        break
                if raw_mismatch is None:
                    out.update({
                        'equal': True,
                        'method': 'zip_entry_compressed_bytes_and_crc_equal',
                        'entry_count': len(old_infos),
                        'entry_names': sorted(old_infos),
                    })
                    return out
            out['raw_entry_mismatch_first'] = raw_mismatch
    except Exception as exc:
        out['first_diff'] = {
            'path': 'npz.zip_read', 'reason': f'{type(exc).__name__}: {exc}'}
        return out
    # Fallback: decompress and compare every array value/shape/dtype.
    arrays = {}
    first = None
    try:
        with np.load(old_path, allow_pickle=False) as zo, \
                np.load(new_path, allow_pickle=False) as zn:
            old_keys, new_keys = set(zo.files), set(zn.files)
            if old_keys != new_keys:
                out['first_diff'] = {
                    'path': 'npz.entries', 'reason': 'entry_set_mismatch',
                    'missing_in_new': sorted(old_keys - new_keys),
                    'extra_in_new': sorted(new_keys - old_keys),
                }
                return out
            for key in sorted(old_keys):
                a, b = zo[key], zn[key]
                item = {
                    'shape_old': list(a.shape), 'shape_new': list(b.shape),
                    'dtype_old': str(a.dtype), 'dtype_new': str(b.dtype),
                }
                diff = _first_array_diff(a, b)
                item['equal'] = diff is None
                if diff is not None:
                    item['first_diff'] = diff
                    if first is None:
                        first = {'path': f'{key}.{diff["path"]}',
                                 'reason': diff.get('reason'),
                                 'detail': diff}
                arrays[key] = item
    except Exception as exc:
        out['first_diff'] = {
            'path': 'npz.array_read', 'reason': f'{type(exc).__name__}: {exc}'}
        return out
    out.update({
        'equal': first is None, 'method': 'array_value_compare',
        'entry_names': sorted(old_keys), 'arrays': arrays,
        'first_diff': first,
    })
    return out


def _ablation_mapping_check(new_dir, ref_validity_path=None):
    import importlib
    probes_dir = str(Path(__file__).resolve().parent)
    if probes_dir not in sys.path:
        sys.path.insert(0, probes_dir)
    cda = importlib.import_module('chase_design_audit')
    audit = cda.Audit()
    try:
        d = Path(new_dir)
        with np.load(d / 'trajectory.npz', allow_pickle=False) as z:
            pos = [z[f'train{i}_position_m'].astype(float) for i in range(3)]
            vel = [z[f'train{i}_velocity_mps'].astype(float) for i in range(3)]
            cyc = [z[f'train{i}_cyclic_braking'].astype(bool)
                   for i in range(3)]
        with np.load(d / 'ed_audit_decompose_m1_ms45000_r0.npz',
                     allow_pickle=False) as a:
            aa = {k: a[k].astype(float)
                  for k in ('coord_traction', 'baseline_ed')}
        common = {'pos': pos, 'vel': vel, 'cyclic': cyc}
        history = (_read_json(ref_validity_path).get('mapping_reconstruction')
                   if ref_validity_path and Path(ref_validity_path).is_file()
                   else None)
        out = {'available': True, 'train1': {}, 'train2': {},
               'history_file': (str(ref_validity_path)
                                if ref_validity_path else None),
               'history_compare': {}, 'pass': True}
        for ti in (1, 2):
            rec, val = audit.reconstruct_column(common, ti, True, aa)
            key = f'train{ti}'
            row = {
                'steps': int(len(cyc[ti])),
                'coord_max_abs_diff': float(val['coord_max_abs_diff']),
                'coord_mismatch_count_gt_1e9': int(
                    val['coord_mismatch_count_gt_1e9']),
                'no_chase_cyclic_mismatch_count': int(
                    val['cyclic_mismatch_count']),
                'chase_cyclic_mismatch_count': int(
                    rec['alt_mismatch'].sum()),
                'no_chase_pred_true_count': int(
                    rec['cyclic_pred_actual'].sum()),
                'chase_pred_true_count': int(rec['cyclic_pred_alt'].sum()),
                'cyclic_state_switch_count': int(np.count_nonzero(
                    cyc[ti][1:] != cyc[ti][:-1])),
                'same_state_flip_count': int(rec['alt_mismatch'].sum()),
                'first_same_state_flip_step': (
                    int(np.flatnonzero(rec['alt_mismatch'])[0])
                    if rec['alt_mismatch'].any() else None),
                'actual_braking_true_count': int(cyc[ti].sum()),
            }
            out[key] = row
            if row['coord_max_abs_diff'] != 0.0 or \
                    row['no_chase_cyclic_mismatch_count'] != 0 or \
                    row['chase_cyclic_mismatch_count'] <= 0:
                out['pass'] = False
            if history is not None:
                h = history.get(key) or {}
                hcmp = {}
                for k in row:
                    if k in h:
                        hcmp[k] = bool(row[k] == h[k])
                        if row[k] != h[k]:
                            out['pass'] = False
                out['history_compare'][key] = hcmp
        return out
    finally:
        audit.env.close()


def compare_run(spec, out_root, lock, exit_code, elapsed_s, stdout_log,
                stderr_log):
    name = spec['name']
    new_dir = Path(out_root) / 'runs' / name
    ref_dir = Path(spec['ref_dir'])
    out = {
        'run': name, 'point': spec['point'], 'arm': spec['arm'],
        'ref_dir': str(ref_dir), 'new_dir': str(new_dir),
        'exit_code': int(exit_code), 'elapsed_s': float(elapsed_s),
        'stdout_log': str(stdout_log), 'stderr_log': str(stderr_log),
        'pass': False, 'first_diff': None, 'errors': [],
        'files_present': {}, 'new_file_hashes': {},
        'reference_file_hashes': {},
        'metadata_diff': {}, 'schema': {},
        'safety_and_completion': {}, 'array_comparisons': {},
        'ablation_mapping': None,
    }
    ref_hashes = (lock.get('frozen_input_hashes', {})
                  .get('reference_files', {}).get(name, {}).get('files', {}))
    out['reference_file_hashes'] = ref_hashes
    if exit_code != 0:
        out['errors'].append(f'process_exit_code:{exit_code}')
    for fname in EXPECTED_FILES:
        p = new_dir / fname
        present = p.is_file()
        out['files_present'][fname] = present
        if not present:
            out['errors'].append(f'missing:{fname}')
        else:
            out['new_file_hashes'][fname] = {
                'bytes': p.stat().st_size, 'sha256': _sha256_file(p)}
    for marker in ('ABORTED_BY_INTERRUPTION.txt', 'SMOKE_ONLY.txt'):
        if (new_dir / marker).exists():
            out['errors'].append(f'marker_present:{marker}')
    if out['errors']:
        out['first_diff'] = {'path': out['errors'][0], 'reason': 'artifact'}
        return out
    ref_result_path = ref_dir / 'result.json'
    new_result_path = new_dir / 'result.json'
    ref_rec = _read_json(ref_result_path)
    new_rec = _read_json(new_result_path)
    # Top-level fields.
    for key in ('result', 'endpoint_m', 'route_end_m', 'smoke', 'args'):
        d = _exact_json_diff(ref_rec.get(key), new_rec.get(key), key)
        if d:
            out['first_diff'] = d
            out['errors'].append(f'diff:{d["path"]}')
            return out
    out['result_equal'] = True
    out['endpoint_m'] = new_rec['endpoint_m']
    out['route_end_m'] = new_rec['route_end_m']
    out['args_equal'] = True
    out['smoke'] = new_rec['smoke']
    # Metadata: exact protocol fields + separate allowed version/path diffs.
    m_ref, m_new = ref_rec['metadata'], new_rec['metadata']
    md_diffs = _dict_diff(m_ref, m_new)
    out['metadata_diff'] = {
        'all_diff_paths': [d['path'] for d in md_diffs],
        'allowed_version_path_diffs': [
            d for d in md_diffs if d['path'].split('.')[0] in
            METADATA_ALLOWED_DIFF],
        'protocol_diffs': [
            d for d in md_diffs if d['path'].split('.')[0] not in
            METADATA_ALLOWED_DIFF],
    }
    src_ref = m_ref.get('source_sha256') or {}
    src_new = m_new.get('source_sha256') or {}
    out['metadata_diff']['source_changed'] = sorted(
        k for k in set(src_ref) & set(src_new) if src_ref[k] != src_new[k])
    out['metadata_diff']['source_removed'] = sorted(set(src_ref) - set(src_new))
    out['metadata_diff']['source_added'] = sorted(set(src_new) - set(src_ref))
    if out['metadata_diff']['protocol_diffs']:
        out['first_diff'] = out['metadata_diff']['protocol_diffs'][0]
        out['errors'].append('metadata_protocol_diff')
        return out
    if m_new.get('policy_mode') != spec['expected_policy_mode']:
        out['first_diff'] = {
            'path': 'metadata.policy_mode',
            'left': spec['expected_policy_mode'],
            'right': m_new.get('policy_mode')}
        out['errors'].append('policy_mode_mismatch')
        return out
    ckpt_key = spec.get('ckpt_key') or (
        'H0_BC' if spec['name'] == 'H0_rule' else spec['point'])
    exp_key = spec.get('exp_key') or (
        'H0' if spec['name'] == 'H0_rule' else
        ('M' if spec.get('skip') else 'H1'))
    expected_ckpt = EXPECTED_CHECKPOINTS[ckpt_key]
    expected_exp = EXPECTED_CONFIG_SHA[exp_key]
    if m_new.get('checkpoint_sha256') != expected_ckpt:
        out['first_diff'] = {
            'path': 'metadata.checkpoint_sha256',
            'left': expected_ckpt, 'right': m_new.get('checkpoint_sha256')}
        out['errors'].append('checkpoint_sha_mismatch')
        return out
    if m_new.get('experiment_sha256') != expected_exp:
        out['first_diff'] = {
            'path': 'metadata.experiment_sha256',
            'left': expected_exp, 'right': m_new.get('experiment_sha256')}
        out['errors'].append('experiment_sha_mismatch')
        return out
    out['schema'] = {
        'observation_schema_equal': m_ref.get('observation_schema') ==
        m_new.get('observation_schema'),
        'reward_schema_equal': m_ref.get('reward_schema') ==
        m_new.get('reward_schema'),
        'observation_schema_new': m_new.get('observation_schema'),
        'policy_mode': m_new.get('policy_mode'),
        'fast_policy_absent_from_observation_schema': not any(
            'fast' in str(k) for k in (m_new.get('observation_schema') or {})),
    }
    if not (out['schema']['observation_schema_equal'] and
            out['schema']['reward_schema_equal'] and
            out['schema']['fast_policy_absent_from_observation_schema']):
        out['first_diff'] = {'path': 'metadata.observation_schema',
                             'reason': 'schema_diff'}
        out['errors'].append('schema_diff')
        return out
    # Intervals exact.
    d = _exact_json_diff(_read_json(ref_dir / 'intervals.json'),
                         _read_json(new_dir / 'intervals.json'),
                         'intervals')
    if d:
        out['first_diff'] = d
        out['errors'].append('intervals_diff')
        return out
    out['intervals_equal'] = True
    # Safety + completion (new output).
    res = new_rec['result']
    safety = {
        'completed': bool(new_rec['smoke'] is False and
                          new_rec['endpoint_m'] >= new_rec['route_end_m']),
        'peak_coupler_kN': float(res['peak_coupler_kN']),
        'peak_le_1500': bool(float(res['peak_coupler_kN']) <= 1500.0),
        'band_rate': float(res['band_rate']),
        'band_ge_0p9': bool(float(res['band_rate']) >= 0.9),
        'rear_end_steps': int(res['rear_end_steps']),
        'zero_penetration': bool(int(res['rear_end_steps']) == 0),
        'gap_min_m': float(res['gap_min_m']),
        'gap_err_mean_abs_m': float(res['gap_err_mean_abs_m']),
    }
    out['safety_and_completion'] = safety
    if not (safety['completed'] and safety['peak_le_1500'] and
            safety['band_ge_0p9'] and safety['zero_penetration']):
        out['first_diff'] = {'path': 'safety_and_completion',
                             'reason': 'failed', 'value': safety}
        out['errors'].append('safety_or_completion_failed')
        return out
    # Arrays: trajectory + audit.
    traj_cmp = _compare_npz(ref_dir / 'trajectory.npz',
                            new_dir / 'trajectory.npz')
    out['array_comparisons']['trajectory'] = {
        k: v for k, v in traj_cmp.items() if k not in ('old_entries', 'new_entries')
    }
    if not traj_cmp['equal']:
        out['first_diff'] = {'file': 'trajectory.npz',
                             'detail': traj_cmp.get('first_diff')}
        out['errors'].append('trajectory_diff')
        return out
    audit_cmp = _compare_npz(
        ref_dir / 'ed_audit_decompose_m1_ms45000_r0.npz',
        new_dir / 'ed_audit_decompose_m1_ms45000_r0.npz')
    out['array_comparisons']['ed_audit'] = {
        k: v for k, v in audit_cmp.items() if k not in ('old_entries', 'new_entries')
    }
    if not audit_cmp['equal']:
        out['first_diff'] = {'file': 'ed_audit.npz',
                             'detail': audit_cmp.get('first_diff')}
        out['errors'].append('audit_diff')
        return out
    # Rule arm explicit checks.
    if spec['rule_only']:
        with np.load(new_dir / 'trajectory.npz', allow_pickle=False) as z:
            actions = z['actions']
            out['rule_actions_all_zero'] = bool(not actions.any())
        if not out['rule_actions_all_zero']:
            out['first_diff'] = {'path': 'trajectory.actions',
                                 'reason': 'rule_actions_nonzero'}
            out['errors'].append('rule_actions_nonzero')
            return out
        with np.load(ref_dir / 'ed_audit_decompose_m1_ms45000_r0.npz',
                     allow_pickle=False) as ar, \
                np.load(new_dir / 'ed_audit_decompose_m1_ms45000_r0.npz',
                        allow_pickle=False) as an:
            er, en = ar['env_final_ed'], an['env_final_ed']
            out['h0_env_final_ed'] = {
                'steps': int(en.shape[0]),
                'shape': list(en.shape),
                'max_abs_diff': float(np.max(np.abs(er - en))),
                'exact_equal': bool(np.array_equal(er, en)),
            }
        if not (out['h0_env_final_ed']['steps'] == 27394 and
                out['h0_env_final_ed']['max_abs_diff'] == 0.0 and
                out['h0_env_final_ed']['exact_equal']):
            out['first_diff'] = {'path': 'h0.env_final_ed',
                                 'value': out['h0_env_final_ed']}
            out['errors'].append('h0_env_final_ed_diff')
            return out
    # M ablation mapping reconstruction + historical validity compare.
    if spec['skip']:
        validity_path = PAIRS / f'validity_{name}.json'
        mapping = _ablation_mapping_check(new_dir, validity_path)
        out['ablation_mapping'] = mapping
        if not mapping['pass']:
            out['first_diff'] = {'path': 'ablation_mapping',
                                 'value': mapping}
            out['errors'].append('ablation_mapping_failed')
            return out
    # All checks passed.
    out['pass'] = True
    return out


def _write_status(out_root, status):
    _atomic_json(Path(out_root) / 'logs' / 'status.json', status)
    _atomic_json(Path(out_root) / 'logs' / 'heartbeat.json', {
        'updated_at': _now(), 'state': status.get('state'),
        'current_run': status.get('current_run'),
        'runs_verified': sum(
            1 for v in (status.get('runs') or {}).values()
            if v.get('state') == 'verified'),
        'run_count': len(RUN_SPECS),
        'current_pid': status.get('current_pid'),
        'current_elapsed_s': status.get('current_elapsed_s'),
    })


def _verify_lock_unchanged(out_root, lock):
    errs = []
    manifest = _manifest_check()
    if not manifest['pass']:
        errs.append('manifest_changed')
    frozen = _config_and_checkpoints_lock()
    if frozen['errors']:
        errs.extend(frozen['errors'])
    cur_source = _source_hashes()
    cur_digest = hashlib.sha256(json.dumps(
        cur_source, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if cur_digest != lock['frozen_input_hashes']['current_source_tree_sha256']:
        errs.append('source_changed_since_preflight')
    return errs, manifest


def run(out_root, task_name='MultiAgent_oldpath_fullroute_repro_20261220',
        resume=False):
    out_root = Path(out_root)
    if not out_root.is_absolute():
        out_root = (ROOT / out_root).resolve()
    pre = _read_json(out_root / 'logs' / 'preflight.json')
    if not pre.get('pass'):
        print('preflight not pass', json.dumps(pre.get('errors')))
        return 1
    specs = {s['name']: s for s in pre['runs']}
    order = pre['runs_order']
    lock = {
        'frozen_input_hashes': {
            'reference_files': pre['frozen_input_hashes']['reference_files'],
            'current_source_tree_sha256': pre['frozen_input_hashes'][
                'current_source_tree_sha256'],
        },
    }
    started_wall = time.monotonic()
    started_at = _now()
    if resume:
        old_status_path = out_root / 'logs' / 'status.json'
        if old_status_path.is_file():
            old_status = _read_json(old_status_path)
            started_at = old_status.get('started_at') or started_at
    status = {
        'tag': out_root.name, 'started_at': started_at,
        'order': order, 'runs': {}, 'state': 'running',
        'overall_pass': False, 'first_failure': None,
        'resumed': bool(resume), 'resumed_at': _now() if resume else None,
    }
    if resume:
        for name in order:
            comp_path = out_root / 'comparisons' / f'{name}.json'
            run_dir = out_root / 'runs' / name
            if comp_path.is_file() and run_dir.is_dir() and all(
                    (run_dir / f).is_file() for f in EXPECTED_FILES):
                comp = _read_json(comp_path)
                if comp.get('pass'):
                    status['runs'][name] = {
                        'state': 'verified',
                        'returncode': comp.get('exit_code'),
                        'elapsed_s': comp.get('elapsed_s'),
                        'comparison': str(comp_path),
                        'first_diff': None,
                        'comparison_pass': True,
                        'resumed_from_existing': True,
                    }
    _write_status(out_root, status)
    log_lines = []

    def log(msg):
        line = f'[{_now()}] {msg}'
        log_lines.append(line)
        with open(out_root / 'logs' / 'orchestrator.log', 'a',
                  encoding='utf-8') as f:
            f.write(line + '\n')

    log(f'START tag={out_root.name} runs={len(order)} resume={resume}')
    overall_pass = True
    for idx, name in enumerate(order, 1):
        spec = specs[name]
        run_dir = out_root / 'runs' / name
        if status['runs'].get(name, {}).get('state') == 'verified':
            log(f'SKIP_VERIFIED {idx}/{len(order)} {name} (resume)')
            continue
        errs, manifest = _verify_lock_unchanged(out_root, pre)
        if errs:
            overall_pass = False
            status['first_failure'] = {
                'run': name, 'stage': 'input_lock', 'errors': errs}
            break
        if time.monotonic() - started_wall > WALL_LIMIT_S:
            overall_pass = False
            status['first_failure'] = {
                'run': name, 'stage': 'wall_cap', 'errors': ['wall_limit']}
            break
        usage = shutil.disk_usage(ROOT)
        if usage.free < RESERVE_BYTES:
            overall_pass = False
            status['first_failure'] = {
                'run': name, 'stage': 'disk', 'errors': ['reserve_5gib']}
            break
        if run_dir.exists():
            overall_pass = False
            status['first_failure'] = {
                'run': name, 'stage': 'output_isolation',
                'errors': [f'run_dir_exists:{run_dir}']}
            break
        process = _process_check()
        if not process['available'] or process['active']:
            overall_pass = False
            status['first_failure'] = {
                'run': name, 'stage': 'process',
                'errors': ['process_check', process]}
            break
        cmd = spec['command']
        stdout_log = out_root / 'logs' / f'{name}.stdout.log'
        stderr_log = out_root / 'logs' / f'{name}.stderr.log'
        env = dict(os.environ)
        env['OMP_NUM_THREADS'] = '1'
        env['MKL_NUM_THREADS'] = '1'
        env['PYTHONUNBUFFERED'] = '1'
        t0 = time.monotonic()
        status['current_run'] = name
        status['current_elapsed_s'] = 0.0
        status['runs'][name] = {
            'state': 'running', 'returncode': None, 'elapsed_s': None,
            'command': cmd,
        }
        _write_status(out_root, status)
        log(f'START {idx}/{len(order)} {name}')
        rc = None
        timed_out = False
        with open(stdout_log, 'w', encoding='utf-8') as fout, \
                open(stderr_log, 'w', encoding='utf-8') as ferr:
            proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env,
                                    stdout=fout, stderr=ferr)
            status['current_pid'] = proc.pid
            while True:
                rc = proc.poll()
                elapsed = time.monotonic() - t0
                status['current_elapsed_s'] = elapsed
                if rc is not None:
                    break
                if elapsed > RUN_TIMEOUT_S or \
                        time.monotonic() - started_wall > WALL_LIMIT_S:
                    timed_out = True
                    proc.kill()
                    rc = proc.wait()
                    break
                if int(elapsed) % 5 == 0:
                    _write_status(out_root, status)
                time.sleep(1)
        elapsed_s = time.monotonic() - t0
        status['current_pid'] = None
        if timed_out:
            overall_pass = False
            status['runs'][name].update({
                'state': 'failed_timeout', 'returncode': rc,
                'elapsed_s': elapsed_s, 'reason': 'timeout_or_wall_cap'})
            status['first_failure'] = {
                'run': name, 'stage': 'timeout', 'returncode': rc,
                'elapsed_s': elapsed_s}
            log(f'TIMEOUT {name} rc={rc} elapsed={elapsed_s:.1f}s')
            break
        log(f'COLLECTOR_END {name} rc={rc} elapsed={elapsed_s:.1f}s')
        comparison = compare_run(
            spec, out_root, lock, int(rc), elapsed_s, stdout_log, stderr_log)
        comp_path = out_root / 'comparisons' / f'{name}.json'
        _atomic_json(comp_path, comparison)
        if comparison['pass']:
            status['runs'][name].update({
                'state': 'verified', 'returncode': int(rc),
                'elapsed_s': elapsed_s, 'comparison': str(comp_path),
                'first_diff': None,
                'comparison_pass': True,
            })
            log(f'VERIFIED {name} rc={rc} elapsed={elapsed_s:.1f}s '
                f'peak={comparison["safety_and_completion"]["peak_coupler_kN"]:.3f} '
                f'band={comparison["safety_and_completion"]["band_rate"]:.4f} '
                f'rear={comparison["safety_and_completion"]["rear_end_steps"]}')
        else:
            overall_pass = False
            status['runs'][name].update({
                'state': 'failed', 'returncode': int(rc),
                'elapsed_s': elapsed_s, 'comparison': str(comp_path),
                'first_diff': comparison.get('first_diff'),
                'errors': comparison.get('errors', []),
                'comparison_pass': False,
            })
            status['first_failure'] = {
                'run': name, 'stage': 'comparison_or_exit',
                'returncode': int(rc), 'elapsed_s': elapsed_s,
                'first_diff': comparison.get('first_diff'),
                'errors': comparison.get('errors', [])}
            log(f'FAILED {name} rc={rc} first={comparison.get("first_diff")}')
            break
        _write_status(out_root, status)
    if overall_pass and len(status['runs']) == len(order) and all(
            v.get('state') == 'verified' for v in status['runs'].values()):
        status['state'] = 'all_verified'
        status['overall_pass'] = True
    else:
        status['state'] = 'stopped'
        status['overall_pass'] = False
    status['finished_at'] = _now()
    status['total_elapsed_s'] = time.monotonic() - started_wall
    status['current_run'] = None
    _write_status(out_root, status)
    summary = {
        'tag': out_root.name, 'state': status['state'],
        'overall_pass': status['overall_pass'],
        'started_at': status['started_at'],
        'finished_at': status['finished_at'],
        'total_elapsed_s': status['total_elapsed_s'],
        'total_elapsed_min': status['total_elapsed_s'] / 60,
        'order': order,
        'runs': status['runs'],
        'first_failure': status.get('first_failure'),
        'all_11_verified': bool(
            len(status['runs']) == len(order) and all(
                v.get('state') == 'verified' for v in status['runs'].values())),
        'scope': pre['scope'],
        'authorization_text': pre['authorization_text'],
        'preflight_pass': pre['pass'],
        'frozen_inputs': pre['frozen_inputs'],
        'checks': pre['checks'],
        'script_hashes': pre.get('script_hashes'),
    }
    _atomic_json(out_root / 'logs' / 'summary.json', summary)
    log(f'END state={status["state"]} overall_pass={status["overall_pass"]} '
        f'elapsed={status["total_elapsed_s"]:.1f}s')
    print(json.dumps({
        'tag': out_root.name, 'state': status['state'],
        'overall_pass': status['overall_pass'],
        'verified': sum(1 for v in status['runs'].values()
                        if v.get('state') == 'verified'),
        'total': len(order),
        'total_elapsed_s': status['total_elapsed_s'],
        'first_failure': status.get('first_failure'),
    }, ensure_ascii=False, indent=2))
    return 0 if status['overall_pass'] else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=('preflight', 'run'))
    ap.add_argument('--out-root', type=Path, default=OUT_ROOT_DEFAULT)
    ap.add_argument('--approval-text', default='')
    ap.add_argument('--resume', action='store_true')
    ns = ap.parse_args()
    if ns.mode == 'preflight':
        return preflight(ns.out_root, ns.approval_text)
    return run(ns.out_root, resume=bool(ns.resume))


if __name__ == '__main__':
    raise SystemExit(main())
