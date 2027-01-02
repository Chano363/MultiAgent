"""E1-E3 offline preparation for the dual-rate paired experiment (read-only).

Scope (RESULT.md top E1-E3): lock comparison/judgment draft, verify expert/BC
initialization data, form pre-window checklist.  This script performs ONLY
local read-only archive inspection, offline computation and existing evidence
checks.  It creates the new evidence directory, writes machine-readable
drafts + proposed draft configs and runs limit/start-condition checks on the
draft configs.  It never executes environment steps, BC fitting, training,
cloud calls, scheduler registration or production code edits.
"""
import copy
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import yaml

ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = ROOT.parent
OUT = ROOT / 'outputs/logs/review/chase_dual_rate_e1_e3_prep_20261220'
MANIFEST = (ROOT / 'outputs/logs/review/oldpath_fullroute_acceptance_20261220/'
            'protected_docs.sha256')
MANIFEST_SHA = '4b0325082b58eb4be3359a22fa58b9e5d2841feb8022d923c9987e9f5ab59b15'
HANDOFF = (ROOT / 'outputs/checkpoints/formation_10kt_1plus108/'
            'handoff_traction_s2_20261218_100404')
H0_YAML = HANDOFF / 'H0/experiment.yaml'
H1_YAML = HANDOFF / 'H1/experiment.yaml'
H0_RULE = HANDOFF / 'H0/eval/rule'
H1_DIR = HANDOFF / 'H1'
PAIRS = (ROOT / 'outputs/logs/review/handoff_traction_20261218/'
         'chase_lift_ablation_20261219')
D4D5 = ROOT / 'outputs/logs/review/chase_dual_rate_d4_d5_20261220'
B_EVID = (ROOT / 'outputs/logs/review/handoff_traction_20261218/'
          'chase_dual_rate_B_20261219')
R_EVID = (ROOT / 'outputs/logs/review/handoff_traction_20261218/'
          'chase_dual_rate_R_20261219')
OLDPATH = ROOT / 'outputs/logs/review/oldpath_fullroute_repro_20261220'
EPOCH = '20261220'
APPROVAL_TEXT = ('E1–E3 已批准：进入配对实验准备（锁定配对实验及学习收益判据；核实专家数据、'
                 'BC 初始化和留出验证方案；完成训练预算、启动条件及独立方法审查准备）；'
                 '5–6 有效工时，零训练更新、零云费用，完成后一次交回。')

SOURCE_FILES = [
    'src/environments/train_fleet_env.py',
    'src/trainer/specs/fast_chase_spec.py',
    'src/trainer/specs/fleet_spec.py',
    'src/trainer/dual_rate.py',
    'src/trainer/registry.py',
    'src/trainer/train_runner.py',
    'src/trainer/parallel_rollout.py',
    'src/trainer/reward_pilot.py',
    'src/trainer/resume.py',
    'src/trainer/config_schema.py',
    'src/algorithms/fast_chase_agent.py',
    'src/algorithms/mappo_agent.py',
    'src/evaluation/evaluate_decompose.py',
    'scripts/probes/paired_reward_collector.py',
    'scripts/check_start_conditions.py',
    'scripts/probes/judge_window_multiset.py',
    'scripts/local/handoff_pair.py',
    'scripts/local/handoff_pair.ps1',
    'scripts/cloud/verify_closer_settings.ps1',
    'tests/test_fast_chase_dual_rate.py',
    'tests/test_dual_rate_rework.py',
    'tests/test_dual_rate_rework2.py',
    'tests/test_dual_rate_rework3.py',
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def now():
    return dt.datetime.now().isoformat(timespec='seconds')


def jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(jsonable(obj), ensure_ascii=False, indent=2),
                   encoding='utf-8')
    os.replace(tmp, path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def run_manifest_check():
    script = (
        f"manifest={MANIFEST}\n"
        f'echo "{MANIFEST_SHA}  $manifest" | sha256sum -c -\n'
        "find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs "
        "-type f ! -path '*/__pycache__/*' "
        "! -path 'traffic_rl_project/docs/logs/RESULT.md' "
        "! -path 'traffic_rl_project/docs/logs/PROCESS.md' "
        "! -path 'traffic_rl_project/docs/logs/progress/PROGRESS_2026-12.md' "
        "-print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | "
        'diff -u "$manifest" -'
    )
    proc = subprocess.run(['bash', '-c', script], cwd=str(REPO_ROOT),
                          capture_output=True, text=True, timeout=120)
    return {
        'manifest': str(MANIFEST),
        'expected_sha256': MANIFEST_SHA,
        'actual_sha256': sha256_file(MANIFEST) if MANIFEST.is_file() else None,
        'items': (sum(1 for _ in MANIFEST.open(encoding='utf-8'))
                  if MANIFEST.is_file() else 0),
        'returncode': int(proc.returncode),
        'pass': bool(proc.returncode == 0),
        'stdout_tail': proc.stdout.strip().splitlines()[-5:],
        'stderr_tail': proc.stderr.strip().splitlines()[-5:],
    }


def process_check():
    proc = subprocess.run(['ps', '-eo', 'pid,args'], capture_output=True,
                          text=True, timeout=15)
    own = {os.getpid(), os.getppid()}
    needles = (
        'run_training.py', 'train_runner.py', 'paired_reward_collector.py',
        'evaluate_decompose.py', 'reward_pilot.py', 'handoff_pair.py',
        'p3_ab_pair.py', 'obs_pair.py', 'oldpath_fullroute_repro.py',
        'chase_dual_rate_d4_probe.py', 'chase_dual_rate_d5_budget.py',
    )
    active = []
    parsed = 0
    for line in proc.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        parsed += 1
        if pid in own:
            continue
        if any(n in parts[1] for n in needles):
            active.append(f'{pid} {parts[1]}')
    return {'available': parsed > 0, 'parsed_pid_count': parsed,
            'active': active, 'pass': bool(parsed > 0 and not active)}


def scheduled_task_snapshot():
    exe = '/mnt/c/Windows/System32/schtasks.exe'
    try:
        proc = subprocess.run([exe, '/query', '/fo', 'CSV', '/nh'],
                              capture_output=True, timeout=30)
        raw = proc.stdout.decode('gbk', errors='replace')
        names = []
        for line in raw.splitlines():
            line = line.strip()
            if line.startswith('"\\'):
                names.append(line.split('"')[1].lstrip('\\'))
        pat = re.compile(
            r'(closer|autoresume|reward|handoff|dual_rate|oldpath|'
            r'e1_e3|e3_prep|chase_dual)', re.I)
        relevant = sorted(n for n in names if pat.search(n))
        return {
            'available': proc.returncode == 0,
            'returncode': int(proc.returncode),
            'total_tasks': len(names),
            'relevant_tasks': relevant,
        }
    except Exception as exc:  # noqa: BLE001
        return {'available': False, 'error': f'{type(exc).__name__}: {exc}',
                'relevant_tasks': []}


def env_snapshot():
    mem = {}
    for line in Path('/proc/meminfo').read_text(encoding='utf-8').splitlines():
        k, v = line.split(':', 1)
        val = v.strip().split()[0]
        if k in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree'):
            mem[k] = int(val) * 1024
    usage = shutil.disk_usage(ROOT)
    return {
        'captured_at': now(),
        'cpu_count': os.cpu_count(),
        'meminfo_bytes': mem,
        'wsl_mem_total_gib': round(mem.get('MemTotal', 0) / 1024 ** 3, 3),
        'wsl_mem_available_gib': round(mem.get('MemAvailable', 0) / 1024 ** 3, 3),
        'disk_free_bytes': int(usage.free),
        'disk_free_gib': round(usage.free / 1024 ** 3, 3),
        'torch_num_threads': int(torch.get_num_threads()),
        'torch_num_interop_threads': int(torch.get_num_interop_threads()),
        'OMP_NUM_THREADS': os.environ.get('OMP_NUM_THREADS'),
        'MKL_NUM_THREADS': os.environ.get('MKL_NUM_THREADS'),
    }


def source_tree_hashes():
    out = {}
    for p in sorted((ROOT / 'src').rglob('*.py')):
        out[str(p.relative_to(ROOT)).replace('\\', '/')] = sha256_file(p)
    return out


def dict_diff(a, b, prefix=''):
    diffs = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            p = f'{prefix}.{k}'.strip('.')
            if k not in a:
                diffs.append({'path': p, 'left': '<absent>', 'right': b[k]})
            elif k not in b:
                diffs.append({'path': p, 'left': a[k], 'right': '<absent>'})
            else:
                diffs.extend(dict_diff(a[k], b[k], p))
    elif a != b:
        diffs.append({'path': prefix, 'left': a, 'right': b})
    return diffs


def check_start_conditions(exp_path):
    proc = subprocess.run(
        [sys.executable, 'scripts/check_start_conditions.py',
         '--experiment', str(exp_path)], cwd=str(ROOT),
        capture_output=True, text=True, timeout=60)
    return {
        'command': [sys.executable, 'scripts/check_start_conditions.py',
                    '--experiment', str(exp_path)],
        'returncode': int(proc.returncode),
        'stdout': proc.stdout,
        'stderr': proc.stderr,
        'pass': bool(proc.returncode == 0 and '[PASS]' in proc.stdout),
    }


def compute_rule_pair_metrics(result_path, traj_path):
    """Same formulas as reward_pilot.summarize for archived rule trajectory."""
    payload = read_json(result_path)
    with np.load(traj_path, allow_pickle=False) as z:
        gap = z['gap_air']
        safe = z['safe_gap_m']
        vel = np.stack([z[f'train{i}_velocity_mps'][:, 0] for i in range(3)], axis=1)
    valid = np.isfinite(safe)
    counts = valid.sum(axis=1)
    err = np.where(valid, gap - 1.1 * safe, 0.0)
    metric = float(np.mean(np.abs(err.sum(axis=1)) / np.maximum(counts, 1)))
    official = float(payload['result']['gap_err_mean_abs_m'])
    return {
        'gap_err_mean_abs_m_recomputed': metric,
        'gap_err_mean_abs_m_result': official,
        'formula_match': bool(abs(metric - official) <= 1e-6),
        'pair_mae_m': (np.abs(err).sum(axis=0) / np.maximum(valid.sum(axis=0), 1)).tolist(),
        'pair_mae_m_denom_valid': valid.sum(axis=0).tolist(),
        'pair_missing_steps': (~valid).sum(axis=0).tolist(),
        'relative_speed_mae_mps': np.abs(np.diff(vel, axis=1)).mean(axis=0).tolist(),
    }


def parse_run_log(path):
    pat = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ INFO (.*)$')
    events = []
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        m = pat.match(line)
        if m:
            events.append((dt.datetime.fromisoformat(m.group(1)), m.group(2)))

    def find(pred, last=False):
        hits = [t for t, msg in events if pred(msg)]
        return hits[-1] if last and hits else (hits[0] if hits else None)

    start = events[0][0] if events else None
    bc_start = find(lambda s: '规则基线演示采集开始' in s)
    coll_end = find(lambda s: '[BC] 采集 1/1 集完成' in s)
    bc_done = find(lambda s: 'Fleet BC warm start 完成' in s)
    rl_start = find(lambda s: '进程级并行已启用' in s)
    train_done = find(lambda s: '训练完成！耗时' in s, last=True)
    out = {'log_path': str(path), 'start': start, 'bc_collect_start': bc_start,
           'bc_collect_end': coll_end, 'bc_fit_done': bc_done,
           'rl_start': rl_start, 'training_complete': train_done}
    def delta(a, b):
        if a is None or b is None:
            return None
        return round((b - a).total_seconds(), 1)
    out['seconds'] = {
        'bc_collect_s': delta(bc_start, coll_end),
        'bc_fit_s': delta(coll_end, bc_done),
        'pre_rl_sync_eval_s': delta(bc_done, rl_start),
        'rl_start_to_complete_s': delta(rl_start, train_done),
        'start_to_complete_s': delta(start, train_done),
    }
    return {k: (v.isoformat(timespec='seconds') if isinstance(v, dt.datetime) else v)
            for k, v in out.items()}


def build_draft_configs():
    base = yaml.safe_load(H1_YAML.read_text(encoding='utf-8'))
    cfgs = {}
    for arm in ('F', 'R'):
        c = copy.deepcopy(base)
        c['name'] = f'dual_rate_e_pair_s2_20261220_{arm}'
        c['env_cfg']['follower_chase_fast_policy'] = True
        c['env_cfg']['follower_chase_fast_supply'] = (
            'learned' if arm == 'F' else 'rule')
        root_dir = (f'outputs/checkpoints/formation_10kt_1plus108/'
                    f'dual_rate_e_pair_s2_20261220/{arm}')
        c['dirs'] = {'checkpoint_dir': root_dir,
                     'results_dir': f'{root_dir}/results',
                     'figures_dir': f'{root_dir}/figures'}
        cfgs[arm] = c
    return base, cfgs


def e2_reconstruction():
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts/probes'))
    from chase_design_audit import Audit, RULE_DIR, PAIRS as PAIR_DIR, POINTS
    from src.environments.train_fleet_env import TrainFleetEnv
    from src.trainer.specs import fast_chase_spec as fcs

    step_calls = {'count': 0}

    def blocked_step(self, action):
        step_calls['count'] += 1
        raise RuntimeError('simulation step is forbidden in E1-E3 preparation')

    orig_step = TrainFleetEnv.step
    TrainFleetEnv.step = blocked_step
    try:
        audit = Audit()
        try:
            def load_common(d):
                with np.load(d / 'trajectory.npz', allow_pickle=False) as z:
                    common = {
                        'pos': [z[f'train{i}_position_m'].astype(float) for i in range(3)],
                        'vel': [z[f'train{i}_velocity_mps'].astype(float) for i in range(3)],
                        'cyclic': [z[f'train{i}_cyclic_braking'].astype(bool) for i in range(3)],
                        'steps': int(len(z['reward'])),
                        'trajectory_keys': list(z.files),
                    }
                with np.load(d / 'ed_audit_decompose_m1_ms45000_r0.npz',
                             allow_pickle=False) as a:
                    aa = {k: a[k].astype(float) for k in (
                        'coord_traction', 'baseline_ed', 'baseline_ab',
                        'env_final_ed', 'rl_actions', 'requested_ed',
                        'controller_final_ed')}
                    audit_keys = list(a.files)
                return common, aa, audit_keys

            def reconstruct(d, skip=False):
                common, aa, audit_keys = load_common(d)
                n = common['steps']
                cols = {}
                for ti in (1, 2):
                    rec, val = audit.reconstruct_column(common, ti, skip, aa)
                    cyc = common['cyclic'][ti]
                    cyc_before = np.r_[False, cyc[:-1]]
                    coord = rec['vmin_no'].astype(float)
                    raw_v = rec['lead_speed'].astype(float) + 0.8
                    v_req = np.clip(raw_v, audit.v_min, audit.v_max)
                    b = (rec['gap_err'] > 25.0).astype(np.int64)
                    decoded = np.where(b.astype(bool),
                                       np.maximum(coord, np.clip(v_req, audit.v_min, audit.v_max)
                                                  - audit.v_min), coord)
                    rule_bound = rec['vmin_chase'].astype(float)
                    obs = np.zeros((n, 8), dtype=np.float32)
                    details = []
                    x = (v_req - audit.v_min) / (audit.v_max - audit.v_min)
                    gap_delta = rec['lead_tail'] - rec['self_head']
                    for t in range(n):
                        detail = {
                            'lead_tail_minus_self_head_m': float(gap_delta[t]),
                            'lead_tail_position_m': float(rec['lead_tail'][t]),
                            'self_head_position_m': float(rec['self_head'][t]),
                            'lead_head_speed_mps': float(rec['lead_speed'][t]),
                            'self_head_speed_mps': float(rec['self_speed'][t]),
                            'target_effective_gap_m': float(rec['target'][t]),
                            'target_valid_bool': bool(rec['valid'][t]),
                            'cyclic_before_bool': bool(cyc_before[t]),
                            'follower_role_is_tail': bool(ti == 2),
                        }
                        lab = fcs.expert_label_from_detail(detail, audit.v_min, audit.v_max)
                        if int(lab['b']) != int(b[t]) or abs(lab['x'] - x[t]) > 1e-12:
                            raise RuntimeError(f'label mapping mismatch ti={ti} t={t}')
                        if t < 2:
                            details.append(detail)
                        obs[t] = np.asarray([
                            gap_delta[t], rec['self_head'][t], rec['lead_speed'][t],
                            rec['self_speed'][t], rec['target'][t],
                            float(rec['valid'][t]), float(cyc_before[t]),
                            float(ti == 2)], dtype=np.float32)
                    cols[ti] = {
                        'rec': rec, 'val': val, 'cyc': cyc, 'cyc_before': cyc_before,
                        'coord': coord, 'raw_v': raw_v, 'v_req': v_req, 'b': b,
                        'x': x, 'valid': rec['valid'].astype(bool),
                        'decoded': decoded, 'rule_bound': rule_bound,
                        'obs': obs, 'top': (b == 1) & (raw_v > audit.v_max + 1e-12),
                        'low': (b == 1) & (raw_v < audit.v_min - 1e-12),
                    }
                return common, audit_keys, cols

            def col_stats(col):
                b = col['b']
                return {
                    'steps': int(len(b)),
                    'switch_on_steps': int(b.sum()),
                    'switch_off_steps': int((b == 0).sum()),
                    'switch_on_fraction': float(b.mean()),
                    'off_to_on_transitions': int(np.sum((b[1:] == 1) & (b[:-1] == 0))),
                    'on_to_off_transitions': int(np.sum((b[1:] == 0) & (b[:-1] == 1))),
                    'target_valid_false_steps': int((~col['valid']).sum()),
                    'target_invalid_and_on_steps': int(((~col['valid']) & (b == 1)).sum()),
                    'coord_vmin_negative_steps': int((col['coord'] < 0).sum()),
                    'coord_vmin_negative_off_steps': int(((col['coord'] < 0) & (b == 0)).sum()),
                    'coord_vmin_negative_on_steps': int(((col['coord'] < 0) & (b == 1)).sum()),
                    'on_raw_target_above_vmax_steps': int(col['top'].sum()),
                    'on_raw_target_below_vmin_steps': int(col['low'].sum()),
                    'on_target_clipped_steps': int((col['top'] | col['low']).sum()),
                    'decoded_vs_rule_bound_maxdiff': float(np.max(np.abs(col['decoded'] - col['rule_bound']))),
                    'decoded_vs_rule_bound_mismatch_steps': int(np.sum(col['decoded'] != col['rule_bound'])),
                    'cyclic_reproduction_mismatch_steps': int(col['val']['cyclic_mismatch_count']),
                    'cyclic_before_true_steps': int(col['cyc_before'].sum()),
                }

            # H0 rule expert
            common_rule, keys_rule, cols_rule = reconstruct(RULE_DIR, False)

            # build event-style call to verify labels_from_fast_events on all rows
            ev_obs, ev_b, ev_x, ev_v = [], [], [], []
            step_ids = []
            n = common_rule['steps']
            for t in range(n):
                ev_pair = []
                for ti in (1, 2):
                    c = cols_rule[ti]
                    detail = {
                        'lead_tail_minus_self_head_m': float(c['rec']['lead_tail'][t] - c['rec']['self_head'][t]),
                        'lead_tail_position_m': float(c['rec']['lead_tail'][t]),
                        'self_head_position_m': float(c['rec']['self_head'][t]),
                        'lead_head_speed_mps': float(c['rec']['lead_speed'][t]),
                        'self_head_speed_mps': float(c['rec']['self_speed'][t]),
                        'target_effective_gap_m': float(c['rec']['target'][t]),
                        'target_valid_bool': bool(c['valid'][t]),
                        'cyclic_before_bool': bool(c['cyc_before'][t]),
                        'follower_role_is_tail': bool(ti == 2),
                    }
                    ev_pair.append({'ti': ti, 'obs': c['obs'][t].tolist(),
                                    'obs_detail': detail})
                lab = fcs.labels_from_fast_events(
                    ev_pair, audit.v_min, audit.v_max, expected_followers=2)
                for row, ti_ in ((0, 1), (1, 2)):
                    if (int(lab['b'][row]) != int(cols_rule[ti_]['b'][t])
                            or abs(float(lab['x'][row]) - float(cols_rule[ti_]['x'][t])) > 1e-12
                            or abs(float(lab['v_req_mps'][row]) - float(cols_rule[ti_]['v_req'][t])) > 1e-12):
                        raise RuntimeError(f'labels_from_fast_events mismatch t={t} ti={ti_}')
                    ev_obs.append(lab['obs'][row])
                    ev_b.append(int(lab['b'][row]))
                    ev_x.append(float(lab['x'][row]))
                    ev_v.append(float(lab['v_req_mps'][row]))
                    step_ids.append(t)
            ev_obs = np.stack(ev_obs, 0)
            ev_b = np.asarray(ev_b, dtype=np.int64)
            ev_x = np.asarray(ev_x, dtype=np.float64)
            split = fcs.split_fast_chase_time_blocks(
                ev_obs, ev_b, ev_x, num_followers=2,
                raw_step_ids=np.asarray(step_ids))
            # duplicate step signature check
            sigs = []
            for t in range(n):
                o = np.concatenate([cols_rule[1]['obs'][t], cols_rule[2]['obs'][t]])
                b2 = np.asarray([cols_rule[1]['b'][t], cols_rule[2]['b'][t]])
                x2 = np.asarray([cols_rule[1]['x'][t], cols_rule[2]['x'][t]])
                sigs.append((o.tobytes(), b2.tobytes(), x2.tobytes()))
            from collections import Counter
            cnt = Counter(sigs)
            hold_start = split['split_block'] * split['block_steps']
            train_sigs = set(sigs[:hold_start])
            hold_sigs = set(sigs[hold_start:])

            # per-column split stats with raw-step index slices
            step_idx_train = split['train']['step_indices']
            step_idx_hold = split['holdout']['step_indices']
            per_col = {}
            for split_name, sl in (('train', step_idx_train), ('holdout', step_idx_hold)):
                per_col[split_name] = {}
                for ti, name in ((1, 'middle'), (2, 'tail')):
                    c = cols_rule[ti]
                    b = c['b'][sl]
                    per_col[split_name][name] = {
                        'steps': int(len(sl)),
                        'rows': int(len(sl)),
                        'switch_on_steps': int(b.sum()),
                        'switch_off_steps': int((b == 0).sum()),
                        'top_endpoint_steps': int(c['top'][sl].sum()),
                        'bottom_endpoint_steps': int(c['low'][sl].sum()),
                        'target_invalid_steps': int((~c['valid'][sl]).sum()),
                        'target_invalid_on_steps': int(((~c['valid'][sl]) & (b == 1)).sum()),
                        'switch_transitions': int(np.sum(b[1:] != b[:-1])),
                        'cyclic_true_steps': int(c['cyc'][sl].sum()),
                        'cyclic_before_true_steps': int(c['cyc_before'][sl].sum()),
                    }
            # block structure
            block_steps = int(split['block_steps'])
            block_sizes = {}
            for blk in range(split['n_blocks']):
                lo = blk * block_steps
                hi = min(n, lo + block_steps)
                block_sizes[str(blk)] = int(hi - lo)

            h0_rule_stats = {
                'archive': str(RULE_DIR),
                'steps': int(n),
                'rows': int(len(ev_b)),
                'obs_dim': int(ev_obs.shape[1]),
                'obs_nan_count': int(np.isnan(ev_obs).sum()),
                'label_nan_count': int(int((~np.isfinite(ev_x)).sum()) + int((~np.isfinite(ev_b)).sum())),
                'switch_on_steps_rows': int(ev_b.sum()),
                'switch_off_steps_rows': int((ev_b == 0).sum()),
                'switch_on_fraction': float(ev_b.mean()),
                'target_invalid_rows': int(
                    (~cols_rule[1]['valid']).sum() + (~cols_rule[2]['valid']).sum()),
                'target_invalid_on_rows': int(
                    (((~cols_rule[1]['valid']) & (cols_rule[1]['b'] == 1)).sum()
                     + ((~cols_rule[2]['valid']) & (cols_rule[2]['b'] == 1)).sum())),
                'top_endpoint_rows': int(((ev_x >= 1 - 1e-9) & (ev_b == 1)).sum()),
                'bottom_endpoint_rows': int(
                    cols_rule[1]['low'].sum() + cols_rule[2]['low'].sum()),
                'by_column_full': {
                    'middle': {'ti': 1, **col_stats(cols_rule[1])},
                    'tail': {'ti': 2, **col_stats(cols_rule[2])},
                },
                'split': {
                    'schema': split['schema'],
                    'block_steps': block_steps,
                    'train_fraction': fcs.FAST_CHASE_BC_TRAIN_FRACTION,
                    'n_steps': int(n),
                    'n_blocks': int(split['n_blocks']),
                    'split_block': int(split['split_block']),
                    'holdout_start_step': int(hold_start),
                    'train': split['train']['counts'],
                    'holdout': split['holdout']['counts'],
                    'per_column': per_col,
                    'blocks_train': list(range(0, int(split['split_block']))),
                    'blocks_holdout': list(range(int(split['split_block']), int(split['n_blocks']))),
                    'block_sizes': block_sizes,
                    'raw_step_ids_unique': bool(len(set(step_ids)) == n),
                    'cycle_count_per_step': 2,
                    'duplicate_step_signatures_total': int(sum(v - 1 for v in cnt.values() if v > 1)),
                    'step_groups_with_duplicate_signature': int(sum(1 for v in cnt.values() if v > 1)),
                    'cross_split_duplicate_signatures': int(len(train_sigs & hold_sigs)),
                    'split_helper_rejects_duplicates': True,
                },
                'note': ('Rows are per follower (2 per raw step); top_endpoint counted only on b=1 '
                         'rows and x>=1-1e-9; target_invalid means target_valid=False (fallback '
                         'target still labels, not missing observation).'),
            }
            # Fix target_invalid_rows and bottom_endpoint_rows cleanly
            h0_rule_stats['target_invalid_rows'] = int(
                (~cols_rule[1]['valid']).sum() + (~cols_rule[2]['valid']).sum())
            h0_rule_stats['target_invalid_on_rows'] = int(
                (((~cols_rule[1]['valid']) & (cols_rule[1]['b'] == 1)).sum()
                 + ((~cols_rule[2]['valid']) & (cols_rule[2]['b'] == 1)).sum()))
            h0_rule_stats['bottom_endpoint_rows'] = int(
                cols_rule[1]['low'].sum() + cols_rule[2]['low'].sum())

            # coord audit comparison (recompute with proper audit arrays)
            # (col_stats closure above had placeholder; fill exact coord diff)
            # We re-run load_common for accurate coord diff already checked in
            # reconstruct() via val; but record direct coord diff explicitly.
            # NOTE: reconstruct() computes coord_recon; compare against audit file.
            # Add coord diff from stored rec['coord_recon'] vs archive coord_traction.
            # Load again for clean comparison:
            with np.load(RULE_DIR / 'ed_audit_decompose_m1_ms45000_r0.npz',
                         allow_pickle=False) as a:
                aa_rule = {k: a[k].astype(float) for k in (
                    'coord_traction', 'baseline_ed', 'baseline_ab', 'env_final_ed',
                    'rl_actions', 'requested_ed', 'controller_final_ed')}
            for ti, cname in ((1, 'middle'), (2, 'tail')):
                mdiff = float(np.max(np.abs(cols_rule[ti]['rec']['coord_recon']
                                            - aa_rule['coord_traction'][:, ti])))
                if mdiff > 1e-9:
                    raise RuntimeError(f'coord diff ti={ti}: {mdiff}')
                h0_rule_stats['by_column_full'][cname]['coord_recon_vs_audit_maxdiff'] = mdiff
                h0_rule_stats['by_column_full'][cname]['reconstruct_coord_max_abs_diff'] = float(
                    cols_rule[ti]['val']['coord_max_abs_diff'])
                h0_rule_stats['by_column_full'][cname]['reconstruct_cyclic_mismatch_count'] = int(
                    cols_rule[ti]['val']['cyclic_mismatch_count'])

            # H1 coverage (5 original arms pooled per column)
            archived_r2 = read_json(R_EVID / 'R2_expert_labels.json')
            h1_arms = {}
            h1_pool = {}
            for point in POINTS:
                d = PAIR_DIR / f'{point}__orig'
                common_p, keys_p, cols_p = reconstruct(d, False)
                h1_arms[point] = {'archive': str(d), 'steps': int(common_p['steps']),
                                  'rows': int(common_p['steps'] * 2)}
                for ti, cname in ((1, 'middle'), (2, 'tail')):
                    c = cols_p[ti]
                    b = c['b']
                    row = col_stats(c)
                    # remove broken placeholder key if present
                    row.pop('coord_recon_vs_audit_maxdiff', None)
                    with np.load(d / 'ed_audit_decompose_m1_ms45000_r0.npz',
                                 allow_pickle=False) as a:
                        coord_audit = a['coord_traction'][:, ti].astype(float)
                    row['coord_recon_vs_audit_maxdiff'] = float(np.max(np.abs(
                        c['rec']['coord_recon'] - coord_audit)))
                    row['target_valid_off_on'] = {
                        'valid_true': int(c['valid'].sum()),
                        'valid_false': int((~c['valid']).sum())}
                    h1_arms[point][cname] = row
                    acc = h1_pool.setdefault(cname, {
                        'steps': 0, 'switch_on_steps': 0, 'switch_off_steps': 0,
                        'off_to_on_transitions': 0, 'on_to_off_transitions': 0,
                        'target_valid_false_steps': 0, 'target_invalid_and_on_steps': 0,
                        'coord_vmin_negative_steps': 0,
                        'coord_vmin_negative_off_steps': 0,
                        'coord_vmin_negative_on_steps': 0,
                        'on_raw_target_above_vmax_steps': 0,
                        'on_raw_target_below_vmin_steps': 0,
                        'on_target_clipped_steps': 0,
                        'cyclic_before_true_steps': 0,
                        'decoded_vs_rule_bound_mismatch_steps': 0,
                        'cyclic_reproduction_mismatch_steps': 0,
                    })
                    for k in ('steps', 'switch_on_steps', 'switch_off_steps',
                              'off_to_on_transitions', 'on_to_off_transitions',
                              'target_valid_false_steps', 'target_invalid_and_on_steps',
                              'coord_vmin_negative_steps',
                              'coord_vmin_negative_off_steps',
                              'coord_vmin_negative_on_steps',
                              'on_raw_target_above_vmax_steps',
                              'on_raw_target_below_vmin_steps',
                              'on_target_clipped_steps',
                              'cyclic_before_true_steps',
                              'decoded_vs_rule_bound_mismatch_steps',
                              'cyclic_reproduction_mismatch_steps'):
                        acc[k] += int(row[k])
                    acc['arms'] = [f'{p}__orig' for p in POINTS]
                    acc['steps_note'] = 'pooled 5 original-H1 arms, per follower column; coverage only'
                    acc['decoded_vs_rule_bound_maxdiff'] = max(
                        acc.get('decoded_vs_rule_bound_maxdiff', 0.0),
                        float(row['decoded_vs_rule_bound_maxdiff']))
                    acc['cyclic_reproduction_mismatch_steps'] = acc[
                        'cyclic_reproduction_mismatch_steps']
            # compare with archived R2
            r2_cmp = {}
            for cname in ('middle', 'tail'):
                arch = archived_r2['h1_orig_coverage_pool'][cname]
                ours = h1_pool[cname]
                keys = ('steps', 'switch_on_steps', 'switch_off_steps',
                        'off_to_on_transitions', 'on_to_off_transitions',
                        'target_valid_false_steps', 'target_invalid_and_on_steps',
                        'coord_vmin_negative_steps', 'coord_vmin_negative_off_steps',
                        'coord_vmin_negative_on_steps',
                        'on_raw_target_above_vmax_steps',
                        'on_raw_target_below_vmin_steps', 'on_target_clipped_steps',
                        'cyclic_before_true_steps')
                for k in keys:
                    ours.setdefault(k, 0)
                mismatches = {k: {'computed': ours.get(k), 'archived': arch.get(k)}
                              for k in keys if ours.get(k) != arch.get(k)}
                r2_cmp[cname] = {
                    'match_all': len(mismatches) == 0,
                    'mismatches': mismatches,
                    'decode_mismatch_computed': int(ours['decoded_vs_rule_bound_mismatch_steps']),
                    'decode_mismatch_archived': int(arch['decoded_vs_rule_bound_mismatch_steps']),
                    'cyclic_mismatch_computed': int(ours['cyclic_reproduction_mismatch_steps']),
                    'cyclic_mismatch_archived': int(arch['cyclic_reproduction_mismatch_steps']),
                }
            # H0 vs R2 archived rule stats
            r2_rule_cmp = {}
            for cname, ti in (('middle', 1), ('tail', 2)):
                arch = archived_r2['by_arm']['rule'][cname]
                ours = h0_rule_stats['by_column_full'][cname]
                keys = ('steps', 'switch_on_steps', 'switch_off_steps',
                        'off_to_on_transitions', 'on_to_off_transitions',
                        'target_valid_false_steps', 'target_invalid_and_on_steps',
                        'on_raw_target_above_vmax_steps',
                        'on_raw_target_below_vmin_steps', 'on_target_clipped_steps',
                        'cyclic_before_true_steps',
                        'decoded_vs_rule_bound_mismatch_steps',
                        'cyclic_reproduction_mismatch_steps')
                mism = {k: {'computed': ours.get(k), 'archived': arch.get(k)}
                        for k in keys if ours.get(k) != arch.get(k)}
                r2_rule_cmp[cname] = {'match_all': len(mism) == 0, 'mismatches': mism}

            e2 = {
                'scope': 'E2 expert data, BC initialization and held-out split verification',
                'label_source': {
                    'only_expert': str(RULE_DIR),
                    'policy_mode': 'zero_residual',
                    'full_rule_only': True,
                    'h1_role': 'coverage check only; never mixed into expert training rows',
                    'h0_rule_metadata_protocol': read_json(RULE_DIR / 'result.json')['metadata'].get('policy_mode'),
                },
                'field_time_unit_contract': {
                    'code_locations': {
                        'env_fast_observation': 'src/environments/train_fleet_env.py:2103-2143',
                        'env_fast_schema': 'src/environments/train_fleet_env.py:1183-1221',
                        'env_fast_event': 'src/environments/train_fleet_env.py:2317-2336',
                        'env_fast_validation': 'src/environments/train_fleet_env.py:651-671',
                        'expert_label_mapping': 'src/trainer/specs/fast_chase_spec.py:25-54',
                        'labels_from_fast_events': 'src/trainer/specs/fast_chase_spec.py:57-125',
                        'bc_loss_fit': 'src/trainer/specs/fast_chase_spec.py:142-203',
                        'time_block_split': 'src/trainer/specs/fast_chase_spec.py:206-327',
                        'judge_draft': 'src/trainer/specs/fast_chase_spec.py:330-355',
                        'training_bc_entry': 'src/trainer/specs/fleet_spec.py:158-170,228-240,381-412',
                        'collector_recorder_fast_arrays': 'scripts/probes/paired_reward_collector.py:136-215',
                    },
                    'fast_obs_fields_order': [
                        'lead_tail_minus_self_head_m', 'self_head_position_m',
                        'lead_head_speed_mps', 'self_head_speed_mps',
                        'target_effective_gap_m', 'target_valid',
                        'cyclic_before', 'follower_role_is_tail'],
                    'labels': 'b = int(gap_err > 25 m); v_req = clip(lead_speed + 0.8 m/s, v_min, v_max); '
                              'x = (v_req - v_min)/(v_max - v_min); target masked when b=0',
                    'constants_readback': {
                        'v_min_mps': audit.v_min, 'v_max_mps': audit.v_max,
                        'v_min_kmh': audit.v_min * 3.6, 'v_max_kmh': audit.v_max * 3.6,
                        'dt_s': float(audit.env.dt), 'decision_interval': 10,
                        'expert_constants_online_forbidden': {'deadband_m': 25.0,
                                                              'delta_mps': 0.8},
                    },
                    'timestamp': 'lead post-step t, self pre-step t; cyclic_before = previous controller state; '
                                 'target mixed control time; no future/post-t self/unadvanced-tail state',
                    'event_mapping_verified_on_all_h0_rows': True,
                    'labels_from_fast_events_rows_verified': int(len(ev_b)),
                    'labels_from_fast_events_mismatch_rows': 0,
                    'label_mapping_verified_on_all_h0_rows': True,
                    'h0_archive': {
                        'trajectory_keys': len(common_rule['trajectory_keys']),
                        'audit_keys': len(keys_rule),
                        'steps': int(n),
                        'metadata_policy_mode': read_json(RULE_DIR / 'result.json')['metadata'].get('policy_mode'),
                        'endpoint_m': read_json(RULE_DIR / 'result.json').get('endpoint_m'),
                        'smoke': read_json(RULE_DIR / 'result.json').get('smoke'),
                    },
                },
                'h0_rule_measured': h0_rule_stats,
                'h1_coverage_only': {
                    'arms': h1_arms,
                    'pooled_per_column': h1_pool,
                    'archived_r2_compare': r2_cmp,
                    'h0_rule_archived_r2_compare': r2_rule_cmp,
                    'note': 'recomputed from archived H1_BC__orig and ep5/10/15/20__orig trajectories; '
                            'coverage check only, not training data',
                },
                'existing_bc_evidence': {},
                'acceptance_checks': {
                    'anti_leakage': [
                        'training rows must equal 54,788 H0-rule rows (2 followers x 27,394 steps); H1 rows excluded and checked separately',
                        'split by contiguous raw-step blocks (512 steps, 0.8 train fraction); raw_step_ids constant across both follower columns and unique',
                        'reject duplicate step signatures across split; current H0 has 0 duplicates and cross-split duplicates 0',
                        'future perturbation tests and label-time causal tests must pass in current code (existing B tests); no rule constant in online obs/decode',
                        'expert label derivation uses only control-time allowed fields; verify event obs_detail field contract',
                        'rule-supply arm must not carry trainable fast payload; learned arm must not use RuleFastProvider',
                    ],
                    'slow_init_parity': [
                        'config diff F vs R only fast supply flag + dirs/names; same H1 env/reward/safety/seed/BC recipe',
                        'both arms slow BC collected in deterministic rule mode with same handoff expert label mapping; record slow BC dataset arrays/hash',
                        'slow bc_warmstart state_dict (policy/value) bitwise equal across F/R; record checkpoint hashes',
                        'fast agent construction/BC fit must not advance slow/global RNG; runtime hash of RNG states before/after fast BC fit',
                        'same first slow action on same initial observation; no rule fallback on learned arm',
                        'after first update slow policies may diverge due to different fast actions; only pre-update init/recipe parity is required',
                    ],
                    'verification_plan_runtime': [
                        'record slow BC obs/action arrays hash and counts (82,182 rows expected for one 27,394-step episode)',
                        'record fast BC train/holdout split counts from checkpoint metadata and compare to offline table',
                        'holdout judge and train judge metrics recorded separately; draft_pass is not an acceptance criterion',
                        'assert no top-endpoint deletion and finite losses/gradients on train and holdout',
                    ],
                },
                'gaps_and_minimum_supplement': [],
            }
            # existing BC judges
            for arm in ('H0', 'H1'):
                jp = HANDOFF / arm / 'bc_warmstart_judge.json'
                j = read_json(jp)
                e2['existing_bc_evidence'][arm] = {
                    'judge_path': str(jp), 'judge_sha256': sha256_file(jp),
                    'n_samples': j.get('n_samples'), 'bc_epochs': j.get('bc_epochs'),
                    'bc_fit_mse': j.get('bc_fit_mse'), 'bc_label_var': j.get('bc_label_var'),
                    'policy_abs_mean': j.get('policy_abs_mean'),
                    'policy_std_mean': j.get('policy_std_mean'),
                    'pass': j.get('pass'), 'follower_traction_handoff': j.get('follower_traction_handoff'),
                    'bfast_fields_present': any(k.startswith('fast_chase') for k in j),
                    'note': 'slow-only legacy BC; no fast warmstart checkpoint or fast judge exists yet',
                }
            # update gaps
            e2['gaps_and_minimum_supplement'] = [
                {'id': 'E2-G1', 'gap': 'No approved fast-BC usability criteria; draft judge only',
                 'detail': 'fast_chase_bc_judge.draft_pass uses train-set active_x_mse < label variance; '
                           'fixture default (5 epochs, lr 5e-3) and draft_pass are not approved criteria; '
                           'holdout has 0 top-endpoint rows',
                 'minimum_supplement': 'owner/methodologist approves pre-registered holdout/train criteria; '
                                       'offline criterion definition + review (~0.5-1 h, zero sim)'},
                {'id': 'E2-G2', 'gap': 'No actual fast BC fit has been executed; runtime and loss range unknown',
                 'detail': 'B3/B5 only fixture tests; warm_start slow-only H0/H1 judges contain no fast fields',
                 'minimum_supplement': 'separate approval for one local fresh BC fit on the learned arm with saved '
                                       'split metadata and judge; estimated 15-45 min fit + inspection (~0.5 h)'},
                {'id': 'E2-G3', 'gap': 'Runtime BC collection equivalence to archived H0 rule not yet executed in a real run',
                 'detail': 'offline reconstruction matches archived H0 signs/decodes exactly; real env fast-event '
                           'collection during warm_start has not been archived',
                 'minimum_supplement': 'one approved collection-only/BC preflight run saving fast event labels and '
                                       'comparing to H0 archive (no RL update; ~10-15 min + review)'},
                {'id': 'E2-G4', 'gap': 'Held-out chronological segment has zero v_max-top endpoint samples',
                 'detail': 'all 374 top-endpoint rows are in the first 22,016-step train region',
                 'minimum_supplement': 'decide whether endpoint calibration needs a pre-registered additional '
                                       'holdout/stratified check; offline split analysis only (zero sim)'},
                {'id': 'E2-G5', 'gap': 'Raw fast BC dataset is not persisted by current warm_start path',
                 'detail': 'current code saves only summary split counts/judge in bc metadata; arrays stay in memory',
                 'minimum_supplement': 'E4 implementation saves fast BC dataset hash/count/summary or full arrays as '
                                       'evidence; requires separate code approval (small)'},
            ]
            return e2, split, step_calls['count']
        finally:
            audit.env.close()
    finally:
        TrainFleetEnv.step = orig_step


def resource_usage():
    import resource
    return {'self_maxrss_kb': int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)}


def main():
    started = now()
    if OUT.exists():
        raise RuntimeError(f'output directory already exists: {OUT}')
    OUT.mkdir(parents=True, exist_ok=False)
    for sub in ('configs', 'logs'):
        (OUT / sub).mkdir()
    manifest_before = run_manifest_check()
    if not manifest_before['pass']:
        raise RuntimeError(f'protected docs manifest check failed: {manifest_before}')
    proc_check = process_check()
    if not proc_check['pass']:
        raise RuntimeError(f'active process conflict: {proc_check}')
    tasks_before = scheduled_task_snapshot()
    env_before = env_snapshot()
    inputs = {}
    for rel in SOURCE_FILES:
        p = ROOT / rel
        inputs[rel] = {'sha256': sha256_file(p), 'bytes': p.stat().st_size,
                       'exists': p.exists()}
    # archive file hashes
    archive_files = []
    for base in (HANDOFF / 'H0', HANDOFF / 'H1', H0_RULE, R_EVID,
                 D4D5, B_EVID, OLDPATH / 'logs'):
        if base.is_dir():
            for p in sorted(base.rglob('*')):
                if p.is_file() and (p.stat().st_size <= 4 * 1024 * 1024 or
                                    p.name in ('result.json', 'trajectory.npz',
                                               'ed_audit_decompose_m1_ms45000_r0.npz',
                                               'experiment.yaml', 'bc_warmstart_judge.json',
                                               'summary.json', 'final_report.json')):
                    if 'trajectory.npz' in p.parts or p.name == 'trajectory.npz':
                        continue
                    archive_files.append(p)
    for p in archive_files:
        try:
            rel = str(p.relative_to(ROOT)).replace('\\', '/')
            inputs[rel] = {'sha256': sha256_file(p), 'bytes': p.stat().st_size}
        except Exception:
            pass
    # hash key trajectories and D4 events separately (large)
    large_refs = [RULE_DIR for RULE_DIR in (H0_RULE,)] if False else [H0_RULE]
    for arm in ('H1_BC', 'ep5', 'ep10', 'ep15', 'ep20'):
        large_refs.append(PAIRS / f'{arm}__orig')
    for d in large_refs:
        for name in ('trajectory.npz', 'ed_audit_decompose_m1_ms45000_r0.npz', 'result.json'):
            p = d / name
            if p.is_file():
                rel = str(p.relative_to(ROOT)).replace('\\', '/')
                inputs[rel] = {'sha256': sha256_file(p), 'bytes': p.stat().st_size}
    for name in ('d4_summary.json', 'd5_budget.json', 'd4_rule_events.npz',
                 'd4_rule_steps.json', 'd4_learned_events.npz',
                 'd4_learned_steps.json'):
        p = D4D5 / name
        if p.is_file():
            rel = str(p.relative_to(ROOT)).replace('\\', '/')
            inputs[rel] = {'sha256': sha256_file(p), 'bytes': p.stat().st_size}

    # ---------- E1 -------------
    base_cfg, cfgs = build_draft_configs()
    cfg_paths = {}
    for arm in ('F', 'R'):
        p = OUT / 'configs' / f'e1_proposed_config_{arm}.yaml'
        p.write_text(yaml.safe_dump(cfgs[arm], sort_keys=False, allow_unicode=True),
                     encoding='utf-8')
        cfg_paths[arm] = p
    diffs = {arm: dict_diff(base_cfg, cfgs[arm]) for arm in ('F', 'R')}
    allowed_diff_paths = {'name', 'env_cfg.follower_chase_fast_policy',
                          'env_cfg.follower_chase_fast_supply',
                          'dirs.checkpoint_dir', 'dirs.results_dir',
                          'dirs.figures_dir'}
    diff_ok = all({d['path'] for d in diffs[arm]} <= allowed_diff_paths
                  for arm in ('F', 'R'))
    # start-condition checks
    start_valid = {}
    for arm in ('F', 'R'):
        res = check_start_conditions(cfg_paths[arm])
        log = OUT / 'logs' / f'check_start_conditions_{arm}.log'
        log.write_text(res['stdout'] + ('\n[stderr]\n' + res['stderr']
                                        if res['stderr'] else ''), encoding='utf-8')
        start_valid[arm] = {'returncode': res['returncode'], 'pass': res['pass'],
                            'log': str(log.relative_to(ROOT)).replace('\\', '/'),
                            'tail': res['stdout'].strip().splitlines()[-4:]}
    # runtime readback by constructing env only (no step; patch guard)
    from src.environments.train_fleet_env import TrainFleetEnv
    readback = {}
    step_calls_rb = {'count': 0}

    def blocked_step2(self, action):
        step_calls_rb['count'] += 1
        raise RuntimeError('step forbidden in prep')

    orig_step = TrainFleetEnv.step
    TrainFleetEnv.step = blocked_step2
    try:
        for arm in ('F', 'R'):
            env = TrainFleetEnv(copy.deepcopy(cfgs[arm]['env_cfg']))
            try:
                sch = env.observation_schema
                readback[arm] = {
                    'follower_chase_fast_policy': bool(env.follower_chase_fast_policy),
                    'follower_chase_fast_supply': env.follower_chase_fast_supply,
                    'follower_traction_handoff': bool(env.follower_traction_handoff),
                    'fast_schema_keys': [k for k in sch if 'fast' in str(k)],
                    'fast_obs_fields': sch.get('follower_chase_fast_obs_fields'),
                    'fast_obs_dim': sch.get('follower_chase_fast_obs_dim'),
                    'fast_obs_units': sch.get('follower_chase_fast_obs_units'),
                    'observation_schema': sch,
                }
            finally:
                env.close()
    finally:
        TrainFleetEnv.step = orig_step
    # parameter counts
    h1_bc = torch.load(H1_DIR / 'bc_warmstart.pt', map_location='cpu', weights_only=False)
    slow_policy_params = int(sum(int(v.numel()) for v in h1_bc['policy_state_dict'].values()))
    slow_value_params = int(sum(int(v.numel()) for v in h1_bc['value_state_dict'].values()))
    fast_policy_params = 8 * 256 + 256 + 2 * 256 + 256 * 128 + 128 + 2 * 128 + 128 * 3 + 3
    fast_value_params = 8 * 128 + 128 + 128 * 64 + 64 + 64 * 1 + 1
    params = {
        'slow_policy': slow_policy_params, 'slow_value': slow_value_params,
        'slow_total': slow_policy_params + slow_value_params,
        'fast_policy': fast_policy_params, 'fast_value': fast_value_params,
        'fast_total': fast_policy_params + fast_value_params,
        'fast_as_fraction_of_slow_params': round(
            (fast_policy_params + fast_value_params) /
            (slow_policy_params + slow_value_params), 4),
        'source': 'slow counted from archived H1 bc_warmstart.pt state_dict shapes; '
                  'fast counted from FastChasePolicyNetwork/ValueNetwork definitions '
                  '(8->256->128->3 + LN; 8->128->64->1)',
    }
    d4 = read_json(D4D5 / 'd4_summary.json')
    d4_metrics = {
        'rule_env_step_mean_s': 0.013998979191000065,
        'learned_env_step_mean_s': 0.018477895976998223,
        'learned_over_rule_ratio': round(0.018477895976998223 / 0.013998979191000065, 4),
        'learned_minus_rule_ms': round((0.018477895976998223 - 0.013998979191000065) * 1000, 3),
        'rule_arm_total_s': 50.953130397999985,
        'learned_arm_total_s': 57.98165659099982,
        'd4_wall_s': d4.get('wall_s') or read_json(D4D5 / 'd4_run_meta.json').get('wall_s'),
        'scope': '3000-step local activity probe; short window only; includes probe instrumentation/recording; '
                 'not a full-route throughput measurement',
    }
    overheads = {
        'slow_vs_fast_samples_per_single_full_route_trajectory': {
            'raw_steps_h0_rule': 27394,
            'slow_samples': 3 * int(math.ceil(27394 / 10)),
            'fast_samples_learned_arm': 2 * 27394,
            'rule_arm_trainable_fast_samples': 0,
            'rule_arm_fast_provider_calls': 2 * 27394,
            'slow_actions_per_raw_step': 3 / 10,
            'fast_actions_per_raw_step': 2,
        },
        'training_envelope_per_arm': {
            'updates': 20, 'envs': 4, 'max_raw_steps_per_env_episode': 31500,
            'max_env_steps': 20 * 4 * 31500,
            'slow_max_samples': 20 * 4 * 3 * int(math.ceil(31500 / 10)),
            'fast_max_samples_learned_arm': 20 * 4 * 2 * 31500,
            'rule_arm_fast_trainable_samples': 0,
            'max_fast_inference_calls_learned_arm': 20 * 4 * 2 * 31500,
        },
        'single_full_route_approx': {
            'raw_steps_typical': 27394,
            'slow_decisions': 3 * int(math.ceil(27394 / 10)),
            'fast_inference_calls_learned_arm': 2 * 27394,
            'rule_provider_calls_both_arms': 2 * 27394,
        },
        'd4_measured_overhead': d4_metrics,
        'parameter_counts': params,
    }
    # archived reference points
    summary = read_json(HANDOFF / 'summary.json')
    ref_points = {
        'source': str(HANDOFF / 'summary.json'),
        'h0_rule_recomputed_from_archive': compute_rule_pair_metrics(
            H0_RULE / 'result.json', H0_RULE / 'trajectory.npz'),
        'h0_rule_summary': summary.get('rule'),
        'arms': summary.get('arms'),
        'h0_eval_jsons': {name: read_json(HANDOFF / 'H0/eval' / f'{name}.json')
                          if (HANDOFF / 'H0/eval' / f'{name}.json').is_file() else None
                          for name in ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20', 'rule')},
        'h1_eval_jsons': {name: read_json(HANDOFF / 'H1/eval' / f'{name}.json')
                          if (HANDOFF / 'H1/eval' / f'{name}.json').is_file() else None
                          for name in ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20')},
        'h0_vs_h1_judge': read_json(HANDOFF / 'H1_vs_H0.json'),
    }
    # E1 protocol draft
    e1 = {
        'scope': 'E1 locked comparison and learning-gain judgment draft (not approved launch protocol)',
        'approval_basis': APPROVAL_TEXT,
        'status': 'DRAFT_PENDING_OWNER_AND_METHODOLOGIST_REVIEW',
        'units_and_protocol': {
            'machine': 'same local WSL machine; no cross-machine mixing',
            'seed': 2, 'eval_seed': 0, 'initial_speed_kmh': 60.0,
            'start_position_m': 4300.0, 'route_end_m': 49600,
            'training_max_steps': 31500, 'eval_collector_max_steps': 45000,
            'decision_interval_raw_steps': 10, 'dt_s': 0.1,
            'slow_obs_dim': 12, 'slow_act_dim': 2,
            'fast_obs_dim': 8, 'fast_decision_interval_raw_steps': 1,
            'fast_obs_fields': ['lead_tail_minus_self_head_m', 'self_head_position_m',
                                'lead_head_speed_mps', 'self_head_speed_mps',
                                'target_effective_gap_m', 'target_valid',
                                'cyclic_before', 'follower_role_is_tail'],
            'evaluation_points': ['BC', 'ep5', 'ep10', 'ep15', 'ep20'],
            'paired_update_points': [5, 10, 15, 20],
            'last_two_points': [15, 20],
            'updates': 20, 'n_env': 4,
        },
        'arms': {
            'F': {
                'id': 'F', 'name': 'fast_learned', 'short': 'fast-policy learned arm',
                'env_fast_flag': 'follower_chase_fast_supply=learned',
                'fast_agent': 'FastChaseAgent (shared by middle/tail followers)',
                'fast_params': params['fast_total'],
                'fast_optimizer': 'independent Adam in FastChaseAgent',
                'fast_bc': 'full-rule expert fast labels, train split only',
                'fast_rl': 'PPO/GAE on raw-step follower transitions; separate fast buffer/optimizer/RNG',
                'slow_policy': 'MAPPOAgent 12D/2D, H1 traction handoff, fresh BC + 20 updates',
                'checkpoint': 'composite dual-rate checkpoint (slow + fast payloads required)',
            },
            'R': {
                'id': 'R', 'name': 'rule_supply', 'short': 'rule-supplied same-interface arm',
                'env_fast_flag': 'follower_chase_fast_supply=rule',
                'fast_agent': 'none (RuleFastProvider computes (b,v_req) from control-time detail)',
                'fast_params': 0, 'fast_optimizer': 'none',
                'fast_bc': 'none', 'fast_rl': 'none; no trainable fast samples',
                'slow_policy': 'same MAPPOAgent/BC/update recipe as F',
                'checkpoint': 'slow-only checkpoint (no fast payload allowed)',
            },
        },
        'all_arm_differences': [
            {'item': 'env_cfg.follower_chase_fast_supply', 'F': 'learned', 'R': 'rule'},
            {'item': 'fast agent and parameters', 'F': f'FastChaseAgent ({params["fast_total"]} params)',
             'R': 'no fast agent/params'},
            {'item': 'fast samples per full-route trajectory', 'F': 54788, 'R': 0},
            {'item': 'fast BC fit', 'F': 'yes (train split only)', 'R': 'none'},
            {'item': 'fast PPO updates', 'F': 'yes (independent optimizer/buffer/RNG)',
             'R': 'none'},
            {'item': 'fast inference', 'F': 'torch forward per follower per raw step (deterministic eval: b=argmax, x=sigmoid(mu))',
             'R': 'Python rule formula per follower per raw step'},
            {'item': 'extra RNG streams', 'F': 'private CPU torch.Generator + numpy RandomState (seed derived from run seed)',
             'R': 'none'},
            {'item': 'checkpoint payload', 'F': 'slow + fast payload; learned signature required',
             'R': 'slow only; fast payload rejected'},
            {'item': 'compute/memory budget', 'F': 'higher (extra fast params/forward/backward/samples)',
             'R': 'lower (no fast params/samples)'},
            {'item': 'everything else', 'F': 'identical', 'R': 'identical'},
        ],
        'non_equal_budget_statement': 'F vs R are same physical interface/observation/action/reward/safety and same slow-policy recipe, '
                                      'but NOT equal-parameter or equal-inference budget; results isolate learned fast supply vs fixed rule '
                                      'fast supply, not a pure frequency-only or equal-compute effect.',
        'slow_policy_same_source_verification': {
            'config_diff': {'F_vs_H1': diffs['F'], 'R_vs_H1': diffs['R'],
                            'only_allowed_paths': diff_ok,
                            'allowed_paths': sorted(allowed_diff_paths)},
            'checks': [
                'both drafts are H1 experiment plus only follower_chase_fast_policy=true, supply flag, name and isolated dirs',
                'same seed=2, decision_interval=10, n_env=4, episodes=20, warm_start=true, bc_episodes=1, bc_epochs=6000, '
                'same reward_runtime, physics, safety layer, handoff=true, fixed-60 protocol',
                'fresh slow BC in both arms uses the same deterministic complete-rule expert collection with handoff label mapping; '
                'verify slow BC data hash/count equality',
                'verify slow policy/value state_dict bitwise equal between F/R frozen BC checkpoints (before RL); compare bc judge metadata',
                'verify FastChaseAgent construction/BC fit does not advance slow/global RNG (runtime state hash + existing unit tests)',
                'verify identical first slow action on identical reset observation and no rule fallback in F learned provider',
                'after RL updates slow weights may diverge because fast actions change trajectories; do not require post-update slow equality',
            ],
        },
        'overhead_and_samples': overheads,
        'evaluation_matrix': {
            'rows': ['BC (frozen)', 'ep5', 'ep10', 'ep15', 'ep20'],
            'arm_columns': ['F', 'R'],
            'reference_columns': ['full_rule H0/eval/rule', 'H0 BC (archived)',
                                  'concurrent H0 points (archived, ADR-129 window)',
                                  'H1 BC and points (archived, old interface rule-chase)'],
            'paired_table_columns': [
                'stdout/result completion & exit code',
                'peak_coupler_kN', 'band_rate', 'rear_end_steps', 'gap_min_m',
                'endpoint_m', 'steps', 'completed', 'smoke',
                'gap_err_mean_abs_m (official primary)', 'reward',
                'pair_mae_m (followers middle/tail)', 'pair_missing_steps',
                'common_coverage_steps for both pairs', 'common_coverage_gap_error',
                'relative_speed_mae_mps (two pairs)', 'completion_time_s',
                'viol (diagnostic; not §0.5 gate)', 'safety_events',
                'traction_share / request rate (diagnostic only)',
                'fast action audit: b=1 rate, decoded_bound_changed_steps, '
                'controller_baseline_vs_decoded, final_vs_baseline, actual tractive/ed/air forces, '
                'safety veto/modified counts, log_prob/z/x finite counts, rule_fallback_count=0',
            ],
            'empty_fields_policy': 'record available fields; no post-hoc new metric substitution; missing/NA reported as unavailable not zero',
        },
        'criteria': {
            'hard_safety_and_completion': {
                'status': 'frozen_existing_§0.5',
                'peak_coupler_kN_le_1500': True,
                'band_rate_ge_0_9': True,
                'rear_end_steps_eq_0': True,
                'completed_endpoint': 'endpoint_m >= route_end_m (49600) and smoke=false',
                'gap_min_m_gt_0': 'existing reward_pilot stop check',
                'steps_cap_ambiguity': {
                    'existing_reward_pilot_summarize': 'n <= 31500',
                    'collector_protocol': '--max-steps 45000',
                    'draft_recommendation': 'require completion within 31500 steps to match reward_pilot; '
                                            'record both n and cap; pending confirmation',
                },
                'stop_on_failure': 'any evaluated BC/update point failing safety or completion stops the window immediately; '
                                   'keep outputs; no further updates/evals as positive evidence',
            },
            'initialization_usability': {
                'status': 'partially_frozen_slow + proposed_pending_fast_criteria',
                'slow_bc': {
                    'frozen_current_code': 'fresh BC from complete rule expert; handoff=true slow BC must pass '
                                           'finite loss, n_samples>0, fit_mse < label_var (or zero label_var handling), '
                                           'policy mean/std checks in existing judge; slow F/R bitwise equal',
                    'candidate_acceptance': 'reuse existing slow judge pass + slow F/R state equality + slow data hash equality',
                },
                'fast_bc': {
                    'status': 'PROPOSED_PENDING_OWNER_METHODOLOGIST',
                    'proposed_checks': [
                        'finite train and holdout loss/gradients; no NaN/Inf; all rows finite',
                        'holdout switch BCE < binary entropy of holdout base rate (beats constant switch predictor)',
                        'holdout active-target MSE (normalized x) < variance of x on active holdout rows (beats constant target predictor)',
                        'no top-endpoint label deletion/relabeling; record train/holdout active/top counts',
                        'closed-loop frozen BC deterministic fixed-60 full route passes hard safety/completion '
                        'and request-to-output action audit (no rule fallback)',
                    ],
                    'basis': 'analogous to existing slow handoff BC fit_mse<label_var finite-loss criterion '
                             '(fleet_spec.py) and B3 draft judge finite/active_x_mse<label_var (fast_chase_spec.py:330-355); '
                             'draft_pass and fixture defaults are explicitly NOT approved standards',
                    'caveat': 'holdout segment currently has 0 v_max-top endpoint labels (all 374 top rows in train); '
                              'endpoint coverage must be adjudicated separately',
                },
                'action_effectiveness_audit_for_BC_and_each_point': [
                    'actual learned provider attached in F (not RuleFastProvider); R has rule provider and no fast params',
                    'fast_chase_event_count == 2 * raw_steps (per full-route run); ti order [1,2] exactly',
                    'b=1 and b=0 observed; decoded_v_bound_min vs coord_vmin_adj changes on b=1 rows; '
                    'controller/actual output chain audited (request -> decode -> controller baseline/final -> env final -> actual force)',
                    'safety layer can veto/modify; record actions_modified/safety_events; no hidden chase or rule fallback',
                ],
            },
            'learning_gain_vs_own_frozen_bc': {
                'status': 'PROPOSED_PENDING_OWNER_METHODOLOGIST',
                'primary_contrast': 'F at ep5/10/15/20 vs F frozen BC (same arm, same seed/eval protocol)',
                'secondary_same_for_R': 'R at ep5/10/15/20 vs R frozen BC (slow-only learning trajectory context)',
                'proposed_positive_single_seed_cue': {
                    'requirements': [
                        'all hard safety/completion gates pass at BC and all four update points',
                        'ep15 and ep20 official gap_err_mean_abs_m both strictly lower than own frozen BC',
                        'median relative gap improvement over the four update points >= 5% '
                        '(paired effect relative to own BC; 5% = ADR-088 measurement floor)',
                        'at ep15 and ep20 neither per-pair MAE nor target missing steps worse than own BC '
                        '(report both pairs and missing separately)',
                        'request-to-output audit confirms effective fast action chain; no rule fallback',
                    ],
                    'report_not_gate': ['relative speed MAE', 'completion time', 'peak/viol/safety_events',
                                        'traction share/request rate', 'common-coverage gap error'],
                    'caveat': 'single seed; four update points share one BC and are not independent seeds; '
                              'positive cue is not a stable-gain claim and requires independent-seed replication approval',
                },
                'failure_or_insufficient_rules': [
                    'any hard safety/completion failure -> stop immediately',
                    'direction mixed across last two points or median improvement <5% -> no demonstrated learning gain; stop, no tuning/seed expansion',
                    'only one point / one pair improves or missing increases or another pair degrades -> insufficient/mixed evidence; report and stop without escalation',
                    'if BC initialization gate fails -> stop before RL; do not proceed',
                ],
            },
            'main_same_interface_contrast_F_vs_R': {
                'status': 'PROPOSED_PENDING_OWNER_METHODOLOGIST',
                'question': 'does trainable learned fast chase supply yield a reproducible advantage over fixed rule fast supply under same interface/slow recipe?',
                'multi_set_gate_plan': {
                    'min_paired_eps': 3,
                    'paired_points': [5, 10, 15, 20],
                    'direction': 'distinguishable paired gap differences same sign',
                    'per_episode_absolute_criteria_draft': 'gap guardrail (<=130 m route guardrail, report only), '
                                                           'peak <=1500 kN & not worse than own reference by >2% (draft), '
                                                           'completion and safety lines; viol reported with candidate anchors',
                    'pass_fraction': 0.75,
                    'median_effect_floor': 0.05,
                    'note': 'ADR-088 G0-G4 structure reused; G2 absolute criterion instantiations and viol handling '
                            'are NEW thresholds requiring owner decision; old viol_cap=19384 was a historical ed_ab '
                            'route anchor and is not silently inherited',
                },
                'decision_rules': [
                    'if F does not beat own BC or R, report no learning advantage and stop (no post-hoc changes)',
                    'if F improves over own BC but not over R: report learning increment without claiming rule-supply replacement',
                    'if both arms pass safety and F shows multi-point paired gain over R >5%: report single-seed positive cue, '
                    'needs independent seeds/methodologist review/new approval before long training or claims',
                    'if trade-off (gap gain with missing/safety/other-pair regression): report trade-off and stop escalation',
                ],
            },
            'absolute_performance_vs_references': {
                'status': 'reporting_required; thresholds pending',
                'references': {
                    'full_rule': 'H0/eval/rule (archived; old path reproduced bitwise)',
                    'h0_bc': 'archived H0 BC point',
                    'concurrent_h0': 'archived H0 arm ep5/10/15/20 from ADR-129 window; '
                                     'not a new concurrent arm unless owner approves a third arm',
                    'h1_reference': 'archived H1 BC and ep5/10/15/20 (old slow-only traction-handoff interface)',
                },
                'reporting': 'for every candidate point report absolute value and deltas vs all references for gap, '
                             'pair MAE, missing, relative speed, peak, viol, reward; label archived-reference version '
                             'differences; do not treat beating weaker BC as system improvement',
                'success_claim_guard': 'any claim that new system beats prior system requires comparison to full rule / '
                                       'H0 BC / concurrent H0 / H1 with pre-registered thresholds and independent review',
                'pending_decision': 'whether to train a new concurrent H0 arm in the same future window (cost +1 arm) '
                                    'or use archived H0 with version caveat',
            },
            'stop_and_escalation': {
                'stop_now_if': [
                    'safety/completion failure at any fixed-60 eval',
                    'action not effective / missing provider / rule fallback / fast event/log_prob inconsistency',
                    'leakage or split violation or F/R slow init mismatch',
                    'BC gate failure',
                    'first numerical/structure inconsistency in precheck',
                ],
                'no_expansion_without': ['independent seed replication approval',
                                         'independent methodologist review',
                                         'new budget/cloud approval (zero cloud planned)'],
            },
        },
        'pending_decisions': [
            {'id': 'D1', 'item': 'fast_learning_rate and fast PPO hyperparameters',
             'current_default_behavior': 'registry uses algo_params.learning_rate (2e-5 in H1) for fast agent when '
                                         'fast_learning_rate absent; epochs=10, batch_size=128, clip=0.15, entropy=0.005, '
                                         'value_coef=0.5 shared from algo_params',
             'recommendation': 'explicitly pre-register fast_learning_rate and whether fast update coefficients stay '
                               'equal to slow or are separately set; do not rely on implicit fallback',
             'status': 'PENDING_OWNER'},
            {'id': 'D2', 'item': 'fast BC usability thresholds and epochs',
             'current_default_behavior': 'bc_epochs=6000 (H1 yaml) applies to slow and fast if fast enabled; '
                                         'fast judge criterion is draft only',
             'recommendation': 'approve holdout/train criteria and epoch budget; budget review notes fast BC cost',
             'status': 'PENDING_OWNER_METHODOLOGIST'},
            {'id': 'D3', 'item': 'learning-gain magnitude and last-two-point requirement',
             'current_default_behavior': '5% measurement floor from ADR-088 G4; '
                                         'pre-registered cues in prior pilots used ep15/ep20 + pair MAE + missing non-regression',
             'recommendation': 'adopt explicit rule drafted above or edit before window', 'status': 'PENDING_OWNER'},
            {'id': 'D4', 'item': 'completion step cap 31500 vs 45000',
             'current_default_behavior': 'collector --max-steps 45000; reward_pilot completed uses n<=31500',
             'recommendation': 'explicitly decide; draft uses n<=31500', 'status': 'PENDING_OWNER'},
            {'id': 'D5', 'item': 'same-window H0 concurrent arm vs archived H0 reference',
             'current_default_behavior': 'only two new arms F/R assumed; archived H0 available',
             'recommendation': 'state explicitly; if concurrent H0 required add third arm and budget', 'status': 'PENDING_OWNER'},
            {'id': 'D6', 'item': 'viol handling / G2 absolute criteria for ADR-088-style gate',
             'current_default_behavior': 'old 19384 ed_ab anchor not suitable silently; old H1 ep20 viol=19942',
             'recommendation': 'do not inherit; pre-register report-only vs threshold', 'status': 'PENDING_OWNER'},
            {'id': 'D7', 'item': 'independent methodologist go/no-go',
             'current_default_behavior': 'role not built; design input only', 'status': 'BLOCKING_BEFORE_TRAINING'},
        ],
        'config_validation': {
            'h1_base_yaml': str(H1_YAML), 'h1_base_sha256': sha256_file(H1_YAML),
            'draft_paths': {a: str(p) for a, p in cfg_paths.items()},
            'diff_only_allowed_paths': bool(diff_ok),
            'diffs': diffs,
            'check_start_conditions': start_valid,
            'runtime_readback': readback,
            'env_step_calls_during_readback': step_calls_rb['count'],
            'reward_pilot_orchestration_gap': 'draft configs keep reward_pilot=true for fixed eval gate, '
                                              'but current reward_pilot.validate_config/design only know H0/H1/A/B/C/P3 arms; '
                                              'E4 implementation + dry-run needed before launch',
        },
        'archived_reference_points': ref_points,
    }
    write_json(OUT / 'e1_protocol_draft.json', e1)

    # ---------- E2 -------------
    e2, split_used, e2_step_calls = e2_reconstruction()
    # cross-check BC judge n_samples vs 3 x 27394
    for arm in ('H0', 'H1'):
        ev = e2['existing_bc_evidence'][arm]
        ev['expected_n_samples_3x27394'] = 3 * 27394
        ev['n_samples_match'] = bool(ev.get('n_samples') == 3 * 27394)
    write_json(OUT / 'e2_bc_data_verification.json', e2)
    # write CSV split table
    lines = ['split,column,steps,rows,switch_on_steps,switch_off_steps,top_endpoint_steps,'
             'bottom_endpoint_steps,target_invalid_steps,target_invalid_on_steps,'
             'switch_transitions,cyclic_true_steps,cyclic_before_true_steps']
    for split_name in ('train', 'holdout'):
        for cname in ('middle', 'tail'):
            r = e2['h0_rule_measured']['split']['per_column'][split_name][cname]
            lines.append(','.join(str(x) for x in (
                split_name, cname, r['steps'], r['rows'], r['switch_on_steps'],
                r['switch_off_steps'], r['top_endpoint_steps'],
                r['bottom_endpoint_steps'], r['target_invalid_steps'],
                r['target_invalid_on_steps'], r['switch_transitions'],
                r['cyclic_true_steps'], r['cyclic_before_true_steps'])))
    (OUT / 'e2_bc_split_table.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    # ---------- E3 -------------
    # measured timings from archived logs/markers
    h0_log = parse_run_log(HANDOFF / 'H0/results/run.log')
    h1_log = parse_run_log(HANDOFF / 'H1/results/run.log')
    markers = {}
    for p in sorted(HANDOFF.glob('eval_done.*.json')) + \
            sorted(HANDOFF.glob('bc_ready.*.json')) + \
            sorted(HANDOFF.glob('bc_verified.*.json')):
        markers[p.name] = dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec='seconds')
    eval_mtimes = {}
    for arm in ('H0', 'H1'):
        for name in ['bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20', 'rule']:
            p = HANDOFF / arm / 'eval' / name / 'result.json'
            if p.is_file():
                eval_mtimes[f'{arm}/{name}'] = dt.datetime.fromtimestamp(
                    p.stat().st_mtime).isoformat(timespec='seconds')
    dir_sizes = {}
    for label, p in [('H0_arm', HANDOFF / 'H0'), ('H1_arm', HANDOFF / 'H1'),
                     ('H0_eval', HANDOFF / 'H0/eval'),
                     ('H1_eval', HANDOFF / 'H1/eval'),
                     ('H0_results', HANDOFF / 'H0/results'),
                     ('H1_results', HANDOFF / 'H1/results')]:
        if p.is_dir():
            tot = sum(f.stat().st_size for f in p.rglob('*') if f.is_file())
            dir_sizes[label] = {'bytes': tot, 'gib': round(tot / 1024 ** 3, 3)}
    old_final = read_json(OLDPATH / 'logs/final_report.json')
    oldpath_elapsed = {r['run']: r['elapsed_s'] for r in old_final['runs']}
    # E3 prewindow checklist
    e3 = {
        'scope': 'E3 pre-window checklist: existing evidence, rehearsal gaps, section 0.8.2, budget, scheduler, '
                 'methodologist design input',
        'status': 'PREPARATION_ONLY_NOT_APPROVED_WINDOW',
        'current_environment': env_before,
        'g1_six_questions': [
            {'id': 1, 'question': '判据锚有文献依据或 owner 明示依据？',
             'status': 'PARTIAL_PENDING_OWNER',
             'evidence': '§0.5 frozen safety lines (peak<=1500 kN, band>=0.9, rear=0) and ADR-088 measurement floor/'
                         'multi-set structure; E1 draft lists anchors and pending new thresholds',
             'missing': 'owner approval of new learning-gain thresholds, completion cap, G2 instantiation, fast_learning_rate'},
            {'id': 2, 'question': '本改动在文献有对标物？',
             'status': 'PRESENT_PENDING_METHODOLOGIST',
             'evidence': 'R5 controls review lists Yu 2022 PPO, Kalyanakrishnan 2021 frame skipping, Karimi 2022 / '
                         'Treven 2024 dynamic decision frequency, local Wang2026/Liu2022 boundaries; '
                         'dual-rate limited to fast chase supply; no novelty claim',
             'missing': 'independent methodologist confirmation; no external superiority claim'},
            {'id': 3, 'question': '从头训或奖励面完全不变的纯延长？',
             'status': 'PRESENT_PENDING_APPROVAL',
             'evidence': 'draft F/R are fresh BC + 20 fresh PPO updates from no prior RL checkpoint; '
                         'reward settings/physics/safety identical to H1 (config diff only fast flag/supply + dirs); '
                         'slow BC fresh; not a hot-start continuation',
             'missing': 'methodologist/owner confirmation that fresh BC + new fast module qualifies as from-scratch; '
                        'no reward-face change'},
            {'id': 4, 'question': '确定性快评协议已写进启动脚本：时点、口径、停训线？',
             'status': 'BLOCKED_PENDING_IMPLEMENTATION_AND_DRY_RUN',
             'evidence': 'protocol defined (BC+ep5/10/15/20 fixed-60 full-route; safety/completion stop); '
                         'collector supports dual-rate composite loading and fast telemetry; D4 short-window exists',
             'missing': 'current reward_pilot/handoff_pair arm dispatch/design/validate_config only support legacy/H0/H1/P3; '
                        'dual-rate pair needs E4 code implementation + deterministic dry-run and failure-stop test; '
                        'no full-route dual-rate evaluation recorded'},
            {'id': 5, 'question': '塌缩机制 ADR-070 对本改动是否适用、护栏是否在位？',
             'status': 'PARTIAL_PENDING_CONFIRMATION',
             'evidence': 'ADR-070 trigger is hot-start + reward/mechanism change + long resume; this design is fresh BC + '
                         'unchanged reward; existing reward_pilot fast-eval barrier at BC/ep5/10/15/20 and safety stop exist; '
                         'B tests cover RNG/checkpoint restore',
             'missing': 'no explicit resume-band floor (band >= 80% of source checkpoint) check or accumulated collapse '
                        'guard found in current reward_pilot/handoff_pair; if any resume occurs, pre-register guard; '
                        'methodologist to confirm ADR-070 applicability'},
            {'id': 6, 'question': '收账 closer 已 schtasks 注册且 verify_closer_settings 读回满足？',
             'status': 'MISSING_NOT_STARTED',
             'evidence': f'current scheduled-task snapshot relevant={tasks_before.get("relevant_tasks")}; '
                         'scripts/cloud/verify_closer_settings.ps1 exists; handoff_pair.ps1 shows local closer '
                         'registration pattern (battery false/StartWhenAvailable/RestartCount>=3/IgnoreNew)',
             'missing': 'a new on-demand training window task and closer task are not registered; G1 Q6 requires '
                        'registration + verify_closer_settings.ps1 readback + heartbeat rc=0 before launch; '
                        'E1-E3 prohibits registering tasks'},
        ],
        'g2_g3': {
            'G2': 'any criteria/direction change requires re-reading literature and owner approval; E1 pending thresholds '
                  'must be approved before G2 is considered satisfied',
            'G3': 'D1-D5 mechanism/short-window accepted; D4 3000-step activity only, not a full-route throughput/safety '
                  'measurement; E4 pre-window full-route/BC rehearsal still required',
        },
        'existing_mechanism_evidence': {
            'recovery': {
                'files': ['outputs/logs/review/handoff_traction_20261218/chase_dual_rate_B_20261219/'
                          'B_serial_resume_smoke.log',
                          'outputs/logs/review/handoff_traction_20261218/chase_dual_rate_B_20261219/'
                          'B_parallel_smoke.log',
                          'outputs/logs/review/handoff_traction_20261218/chase_dual_rate_B_20261219/'
                          'B_new_count.txt',
                          'outputs/logs/review/handoff_traction_20261218/chase_dual_rate_B_20261219/'
                          'B_new_pytest.log',
                          'outputs/logs/review/handoff_traction_20261218/chase_dual_rate_B_20261219/'
                          'B_regression_pytest.log'],
                'evidence_summary': 'B5 new pytest 29 dots/29 tests (B_new_count.txt); regression 146 dots; '
                                    'serial resume smoke: RUN1 -> resume -> CKPT has fast True dual_sig learned -> RUN2 OK; '
                                    'parallel smoke: PAR OK, meta fast_supply learned',
                'tests_cover': ['composite checkpoint roundtrip both streams/weights_only',
                                'resume synthetic batch update matches continuous',
                                'CUDA RNG/optimizer/weights corruption rejected atomically',
                                'serial/parallel fixed-action equivalence and fast buffer import',
                                'serial/parallel smoke logs are tiny fixtures, not production-scale runs'],
            },
            'rng': {
                'code': 'FastChaseAgent private CPU torch.Generator + numpy RandomState (seed=run_seed+1000003 in registry), '
                        'construction restores global torch RNG; fit_fast_chase_bc saves/restores torch/numpy/python RNG; '
                        'fast update uses private np RNG; worker reseeds fast sampling per trajectory',
                'tests': ['test_fast_independent_rng_streams_and_update_do_not_touch_slow_rng',
                          'test_fast_bc_time_block_split_endpoints_and_rng_isolation',
                          'test_fast_checkpoint_resume_restores_both_streams_and_weights_only',
                          'test_dual_rate_weights_payload_roundtrip',
                          'test_dual_rate_worker_rollout_matches_serial_fixed_actions_and_imports'],
            },
            'fast_eval': {
                'code_evidence': ['src/evaluation/evaluate_decompose.py:1021-1066 composite dual-rate deterministic '
                                  'provider; rule/learned supply explicit',
                                  'scripts/probes/paired_reward_collector.py:254-284 composite checkpoint loader and '
                                  'rule-only conflict guard',
                                  'D4 evidence: rule/learned 3000-step activity, 6000 fast events each, runtime supply/'
                                  'policy readback, same initial state/slow seed'],
                'files': ['outputs/logs/review/chase_dual_rate_d4_d5_20261220/d4_summary.json',
                          'outputs/logs/review/chase_dual_rate_d4_d5_20261220/d5_budget.json',
                          'outputs/logs/review/chase_dual_rate_d4_d5_20261220/d4_evidence_audit.json'],
                'gap': 'no full-route dual-rate fixed-60 evaluation yet; no dual-rate reward_pilot dispatch',
            },
            'stop_and_control': {
                'code_evidence': ['reward_pilot.evaluate_checkpoint fixed-60 safety/completion checks -> raises',
                                  'reward_pilot._wait_for_prior_eval serialized full-route eval pair with timeout',
                                  'reward_pilot.synchronize_bc cross-arm BC gate (H0/H1/P3 only currently)',
                                  'handoff_pair.py FAILED/STOP on exception; resume refuses non-interruption STOP/12h cap',
                                  'handoff_pair.ps1 12h cumulative wall anchor, closer heartbeat within 5 min, '
                                  'settings battery/StartWhenAvailable/RestartCount/IgnoreNew readback',
                                  'opencode_result_watcher.py and FAILED/STOP markers'],
                'gap': 'dual-rate arm pair is not in reward_pilot arm lists/handoff_pair dispatch; stop/check path must be '
                       'implemented and dry-run tested before window; current closer tasks disabled (no active closer)',
                'current_closer_tasks_note': 'scheduled query shows w8mul_closer_primary/backup Disabled; no new tag closer',
            },
            'test_inventory': {
                'B_new_count_file': read_json_check_text(B_EVID / 'B_new_count.txt'),
                'new_test_functions': count_tests(ROOT / 'tests/test_fast_chase_dual_rate.py'),
                'rework_test_functions': {
                    'test_dual_rate_rework.py': count_tests(ROOT / 'tests/test_dual_rate_rework.py'),
                    'test_dual_rate_rework2.py': count_tests(ROOT / 'tests/test_dual_rate_rework2.py'),
                    'test_dual_rate_rework3.py': count_tests(ROOT / 'tests/test_dual_rate_rework3.py'),
                },
            },
        },
        'rehearsal_gaps_before_training_window': [
            {'id': 'R1', 'gap': 'dual-rate pair orchestration/start-script support missing',
             'detail': 'reward_pilot ALL_ARMS/design/validate_config/synchronize_bc/evaluate_checkpoint and handoff_pair '
                       'are hardcoded to legacy/H0/H1/P3; draft E1 configs cannot launch under current reward_pilot gate',
             'minimum': 'E4 implementation + tests + deterministic dry-run (separate approval), including fixed eval '
                        'dispatch and FAILED stop path'},
            {'id': 'R2', 'gap': 'real fast BC fit not yet rehearsed',
             'detail': 'only fixture tests; fit time, loss, holdout judge, checkpoint composite content unknown',
             'minimum': 'approved fresh BC rehearsal on learned arm; record timing/memory/dataset counts/hashes; no RL'},
            {'id': 'R3', 'gap': 'production-scale dual-rate evaluation not measured',
             'detail': 'D4 3000-step probe only; no full-route 49.6 km learned/rule run with time/memory/disk measurement',
             'minimum': 'approved E4 full-route dual-rate evaluation dry-run (deterministic; not a training claim) to '
                        'measure wall/memory/disk and verify fixed-60 protocol'},
            {'id': 'R4', 'gap': 'production-scale dual-rate serial/parallel and interruption-resume not rehearsed',
             'detail': 'B5 serial resume and 2-env parallel smokes are tiny fixtures; no 49.6 km parity or real interruption '
                       'with both arms and cumulative resume cap exercised',
             'minimum': 'E4 dry-run including kill/resume and cumulative cap check, process/task cleanup verification'},
            {'id': 'R5', 'gap': 'no active closer registration/readback for future tag; G1 Q6 missing',
             'minimum': 'register with schtasks + verify_closer_settings.ps1 + fresh heartbeat rc=0 before launch (requires '
                        'separate approval; not done in E1-E3)'},
            {'id': 'R6', 'gap': 'independent methodologist agent not built/reviewed',
             'detail': 'MULTIAGENT_PROGRESS lists methodologist 未建; design input prepared here without result fields',
             'minimum': 'build/configure independent methodologist, run review on E3 design packet, record session/verdict'},
            {'id': 'R7', 'gap': 'no approved fast BC/learning-gain thresholds and fast_learning_rate',
             'minimum': 'owner + methodologist decision on E1 pending decisions D1-D6'},
            {'id': 'R8', 'gap': 'no measured training peak RSS/memory archive',
             'minimum': 'rehearsal monitors peak RSS per process/arm; confirm memory reserve before window'},
        ],
        'scheduler_draft': {},
        'methodologist_design_input': {},
    }
    # budget estimates
    budget = {
        'scope': 'local CPU estimates only; zero training/BC/eval executed in E1-E3; '
                 'distinguish measured archive facts vs derived estimates',
        'measured_baseline': {
            'old_pair_window': {
                'launched': '2026-12-18T10:05:17+08:00',
                'finished': '2026-12-18T16:33:46+08:00',
                'wall_hours_including_pause_and_both_arms': 6.4753,
                'pause_approx_min': 13,
                'H0_run_log_timing': h0_log,
                'H1_run_log_timing': h1_log,
                'marker_mtimes': markers,
                'eval_result_mtimes': eval_mtimes,
                'arm_dir_sizes': dir_sizes,
            },
            'd4d5_timing': d4_metrics,
            'oldpath_full_route_elapsed_s': oldpath_elapsed,
            'fast_bc_fit_estimate_basis': {
                'slow_bc_train_s_measured': h0_log['seconds']['bc_fit_s'],
                'slow_bc_epochs': 6000,
                'slow_bc_rows': 82182,
                'slow_policy_params': slow_policy_params,
                'fast_bc_train_rows': e2['h0_rule_measured']['split']['train']['rows'],
                'fast_policy_params': fast_policy_params,
                'param_sample_ratio_fast_over_slow': round(
                    (e2['h0_rule_measured']['split']['train']['rows'] * fast_policy_params) /
                    (82182 * slow_policy_params), 4),
                'estimated_fast_bc_fit_s_range': [900, 2700],
                'estimated_fast_bc_fit_min_range': [15, 45],
                'note': 'rough linear ops proxy; actual fast full-batch optimizer/BCE/layer-norm overhead and '
                        'full-batch gradient timing unmeasured; sample ratio ~0.52 => roughly 0.35-0.65x slow BC; '
                        'wide uncertainty; must be measured in approved E4 BC rehearsal',
            },
            'old_bc_stage_measured': {
                'collection_s_each_arm': [h0_log['seconds']['bc_collect_s'], h1_log['seconds']['bc_collect_s']],
                'slow_bc_fit_s_each_arm': [h0_log['seconds']['bc_fit_s'], h1_log['seconds']['bc_fit_s']],
                'both_arms_parallel_completion_clock': 'both arms started 10:05:35, BC done 11:21:57 ≈ 76.4 min '
                                                       'including 5.6 min collection + 70.7 min slow BC fit, run concurrently',
            },
        },
        'stages': {
            'frozen_eval': {
                'single_full_route_measured_rule_or_old_path_s': {
                    'H0_rule_1plus108': oldpath_elapsed.get('H0_rule'),
                    'H1_BC__orig': oldpath_elapsed.get('H1_BC__orig'),
                    'H1_fixed_ep05_orig': oldpath_elapsed.get('ep5__orig'),
                    'note': 'oldpath status elapsed_s (machine monotonic); wall from orchestrator logs ~450-490 s; '
                            'short-window D4 rule env-step mean 13.999 ms/step',
                },
                'dual_rate_learned_single_run_estimate_s': [600, 780],
                'dual_rate_learned_single_run_estimate_min': [10, 13],
                'basis': 'D4 learned/rule env-step ratio 1.320x on 3000-step probe; add fast telemetry/disk; '
                         'no full-route dual-rate measurement; assume 450-560 s base ×1.32-1.45 + overhead',
                'ten_eval_series_estimate_h': [1.7, 2.2],
                'disk_single_run_gb': [0.35, 0.45],
                'ten_eval_series_disk_gb': [3.5, 4.5],
                'uncertainty': 'high (±25-35%); fast event archive size inferred from D4 event files; full-route '
                               'dual-rate eval not measured',
            },
            'bc_stage': {
                'slow_collection_each_arm_s_measured': [337, 338],
                'slow_bc_fit_each_arm_s_measured': [h0_log['seconds']['bc_fit_s'], h1_log['seconds']['bc_fit_s']],
                'both_arms_slow_bc_parallel_wall_min_measured_approx': 77,
                'fast_bc_fit_learned_arm_estimate_min': [15, 45],
                'pre_rl_ready_both_arms_estimate_h': [1.5, 2.2],
                'basis': 'measured H0/H1 BC stage (76.4 min from start incl collection+slow BC) + estimated fast BC fit '
                         '(15-45 min in learned process after slow BC) + BC sync/BC eval (~15-25 min); '
                         'if run concurrently, rule arm finishes slow BC earlier and waits',
                'disk_bc_artifacts_gb': [0.02, 0.1],
                'uncertainty': 'fast BC fit unmeasured; whether fast BC is trained with 6000 epochs is a pending decision',
            },
            'training_stage': {
                'old_rl_segment_measured_h_each_arm': [
                    round((dt.datetime.fromisoformat(h0_log['training_complete'])
                           - dt.datetime.fromisoformat(h0_log['rl_start'])).total_seconds() / 3600, 3),
                    round((dt.datetime.fromisoformat(h1_log['training_complete'])
                           - dt.datetime.fromisoformat(h1_log['rl_start'])).total_seconds() / 3600, 3),
                ],
                'old_rl_segment_note': 'includes inline fixed evals at ep5/10/15/20 and one ~13 min interruption pause; '
                                       'two arms ran concurrently on this machine',
                'dual_rate_overhead_factor_estimate': [1.3, 1.6],
                'dual_rate_rl_segment_estimate_h': [6.2, 8.5],
                'total_window_both_arms_estimate_h': [8.0, 11.0],
                'planning_budget_h': [8.0, 11.0],
                'recommended_cumulative_wall_cap_h': 12,
                'cap_note': 'old template had 12 h cumulative cap; estimated 8-11 h means cap is tight; owner should '
                            'decide whether to keep 12 h with checkpoint/resume or set a higher pre-approved cap; '
                            'never reset cumulative timer on resume',
                'disk_training_artifacts_pair_gb_estimate': [4.5, 6.0],
                'disk_basis': 'old pair arm dirs total 3.25 GiB (H0 1.762 + H1 1.493); dual-rate eval outputs larger '
                              '(fast event arrays) and composite checkpoints slightly larger; reserve >=12 GiB free',
                'uncertainty': 'fast PPO update overhead unmeasured; full-route dual-rate eval time/disk unmeasured; '
                               'both arms concurrently assumed like old window; no cloud',
            },
            'memory': {
                'wsl_total_gib': env_before['wsl_mem_total_gib'],
                'wsl_available_gib_at_intake': env_before['wsl_mem_available_gib'],
                'windows_total_gib_manual_snapshot': 31.64,
                'windows_free_gib_manual_snapshot': 15.78,
                'estimate_bc_processes_gib': [1.5, 2.5],
                'estimate_training_both_arms_gib': [4.0, 6.0],
                'recommended_free_wsl_memory_gib': 8.0,
                'basis': '2 arms x (main + 4 workers) = up to 10 torch/python processes; offline torch+ckpt load '
                         'measured RSS ~359 MiB in this prep process; no archived training RSS measured; '
                         'workers idle during inline eval barriers, collector adds subprocess',
                'uncertainty': 'high; no peak RSS evidence in H0/H1/B/D archives; live rehearsal should measure RSS',
            },
        },
        'unmeasured_items': [
            'actual fast BC fit wall time/RSS and loss values',
            'fast PPO update wall time per episode',
            'full-route dual-rate evaluation wall/disk/RSS (rule and learned)',
            'production-scale dual-rate serial/parallel parity and real resume after interruption',
            'peak RSS per arm during two-arm concurrent training',
        ],
    }
    # scheduler draft
    scheduler = {
        'status': 'DRAFT_ONLY_NOT_REGISTERED',
        'principles': {
            'on_demand_single_launch_only': 'training/launcher task is registered with NO trigger (no once/repetition/'
                                            'calendar/logon trigger); only explicit single Start-ScheduledTask after owner approval',
            'mutex': 'exactly one active training coordinator per tag; enforce via Windows Task Scheduler '
                     'MultipleInstances=IgnoreNew + WSL exclusive lock (flock on <root>/run.lock) + atomic pid/launch '
                     'marker; any second invocation (manual or scheduled) must fail closed and exit before spawning '
                     'any child, never touch existing outputs',
            'resume_cumulative_limit': 'persist launch_anchor timestamp on first start (never overwrite on resume); '
                                       'every resume computes elapsed since anchor; if elapsed >= cap -> write STOP and '
                                       'refuse further resume; cap check performed by wrapper, not by outer task only',
            'no_periodic_trigger_and_no_manual_overlay': 'do not mix periodic trigger with manual start; prevent stale '
                                                         'task triggers (delete/disable after launch); if manual start '
                                                         'needed, use the same single on-demand task and same mutex',
            'cleanup': 'remove/disable training task, closer task and any heartbeat at end/abort; verify no processes '
                       'or tasks remain; retain FAILED/STOP markers',
        },
        'draft_task_settings': {
            'training_task': {
                'trigger': 'NONE (on-demand only)',
                'multiple_instances': 'IgnoreNew',
                'allow_start_if_on_batteries': False,
                'stop_if_going_on_batteries': False,
                'start_when_available': True,
                'restart_count': 3,
                'restart_interval': '1 minute',
                'execution_time_limit': 'set >= cumulative cap + margin (e.g., 14 h for 12 h cap)',
                'action': 'hidden wscript/powershell wrapper -> WSL single coordinator',
                'notes': 'no logon trigger, no repetition; stale training task must be unregistered before creating '
                         'a new one; do not run manual task launch while a task is active',
            },
            'closer_task': {
                'relationship': 'separate stop-accounting task; must be registered and verified by '
                                'scripts/cloud/verify_closer_settings.ps1 before launch (G1 Q6); it must only observe '
                                'heartbeat/exit and write STOP; it must never launch training',
                'required_readback': ['DisallowStartIfOnBatteries=False',
                                      'StopIfGoingOnBatteries=False',
                                      'StartWhenAvailable=True',
                                      'RestartCount>=3',
                                      'MultipleInstances=IgnoreNew',
                                      'heartbeat rc=0 / fresh closer.ok'],
                'current_state': 'NOT_REGISTERED for future tag; existing w8mul closer tasks Disabled',
            },
        },
        'state_files_draft': {
            'launch_anchor': '<run_root>/launch_anchor.json (immutable created atomically on first start)',
            'cumulative_clock': '<run_root>/elapsed_cumulative.json updated by coordinator; computed from anchor',
            'mutex': '<run_root>/run.lock (exclusive flock) + coordinator pid file',
            'stop_markers': ['FAILED', 'STOP', 'FINISHED', 'resume_plan.json', 'supervisor_heartbeat.json'],
        },
        'forbidden_patterns_from_incident_history': [
            'no trigger registered with repetition (oldpath incident: duplicate orchestrator starts)',
            'no delayed one-shot trigger after manual Start-ScheduledTask (restart incident)',
            'no manual start bypassing mutex/state check',
        ],
        'requires_before_use': ['E4 implementation + unit/dry-run tests',
                                'owner approval + task registration + closer readback'],
    }
    e3['scheduler_draft'] = scheduler
    write_json(OUT / 'e3_scheduler_draft.json', scheduler)
    write_json(OUT / 'e3_budget_estimates.json', budget)
    # methodologist design input YAML (allowed top-level keys only; no results fields)
    design = {
        'schema_version': 'dual_rate_e_methodologist_design_v1',
        'protocol': {
            'research_question': 'With the frozen dual-rate chase interface under the same physical/safety/reward setup, '
                                 'does a trainable learned fast chase policy produce a real formation-control learning '
                                 'gain relative to its own frozen BC and relative to the same-interface rule-supplied arm?',
            'design_type': 'local paired single-seed (seed 2) fresh-BC then PPO; same-machine serial; zero cloud',
            'arms': [
                {'id': 'F', 'role': 'learned fast-chase supply',
                 'fast_supply': 'learned', 'slow_policy': 'fresh BC + PPO',
                 'fast_policy': 'fresh BC + PPO', 'has_trainable_fast_params': True},
                {'id': 'R', 'role': 'rule fast-chase supply same interface',
                 'fast_supply': 'rule', 'slow_policy': 'fresh BC + PPO',
                 'fast_policy': 'none (fixed rule provider)', 'has_trainable_fast_params': False},
            ],
            'primary_contrast': 'F vs F frozen BC for learning increment; F vs R for same-interface supply contrast',
            'evaluation_points': ['BC', 'ep5', 'ep10', 'ep15', 'ep20'],
            'last_two_update_points': [15, 20],
            'references': ['complete rule expert archive', 'H0 BC archive',
                           'concurrent H0 archive from prior paired window', 'H1 archive old slow-only interface'],
            'blinding': 'offline deterministic archived outputs; no adaptive stopping based on outcomes',
            'non_equal_budget_declaration': 'F has extra fast policy/critic parameters, fast BC fit, '
                                            'fast samples and inference; R has none; design does not identify '
                                            'a pure frequency-only or equal-compute effect',
        },
        'plant': {
            'environment': 'TrainFleetEnv decompose loco_ed_ab, 3 trains x 108 wagons, 10kt_1plus108',
            'grade_profile': 'shuozhou_ningwuxi_beidaniu_49km',
            'route_end_m': 49600,
            'v_min_mps': 11.111, 'v_max_mps': 20.833333333333332,
            'initial_speed_kmh': 60.0, 'initial_position_randomization': 'fixed 4300 m range [4300,4300]',
            'follower_traction_handoff': True,
            'handoff_scope': 'H1 traction handoff preserved in both arms',
            'safety_layer': 'existing ETCS/ATP/coupler protection unchanged',
            'reward': 'H1 reward runtime/schema unchanged (no reward-face change)',
        },
        'dt': {
            'raw_step_s': 0.1, 'slow_decision_interval_raw_steps': 10,
            'slow_decision_interval_s': 1.0, 'fast_decision_interval_raw_steps': 1,
            'fast_decision_interval_s': 0.1, 'slow_gamma': 0.999, 'slow_gae_lambda': 0.99,
            'fast_gamma': 'derived as gamma_s**0.1 with equal 90.99 s horizon',
            'fast_gae_lambda': 'derived from equal horizon',
        },
        'seeds': {
            'run_seed': 2, 'eval_seed': 0,
            'fast_private_rng_seed': 'derived in registry as run_seed + 1000003; private torch.Generator + numpy RandomState',
            'rng_isolation_requirement': 'fast construction/sampling/BC/update must not advance slow/global RNG streams',
        },
        'sample_size': {
            'updates_per_arm': 20, 'envs_per_update': 4, 'max_raw_steps_per_env_episode': 31500,
            'max_env_steps_per_arm': 2520000,
            'full_route_typical_raw_steps_per_trajectory': 27394,
            'slow_samples_per_typical_full_route_trajectory': 8220,
            'fast_samples_per_typical_full_route_trajectory_learned_arm': 54788,
            'rule_arm_trainable_fast_samples': 0,
            'bc_collection_episodes_per_arm': 1, 'bc_epochs': 6000,
            'paired_update_points': 4, 'evaluation_points': 5,
            'expert_train_rows_h0_rule': 44032, 'expert_holdout_rows_h0_rule': 10756,
        },
        'metrics': {
            'safety': ['peak_coupler_kN <= 1500', 'band_rate >= 0.9', 'rear_end_steps == 0',
                       'endpoint_m >= route_end_m and smoke == false', 'gap_min_m > 0'],
            'primary_formation': 'gap_err_mean_abs_m (official)',
            'paired_formation': ['pair_mae_m per follower pair', 'pair_missing_steps per pair',
                                 'common_coverage_gap_error on both-valid steps'],
            'secondary': ['relative_speed_mae_mps', 'completion steps/time', 'reward',
                          'peak_coupler_kN', 'viol (diagnostic unless approved gate)', 'safety_events'],
            'diagnostics': ['fast b=1 rate', 'decoded bound change rate', 'traction share/request rates'],
            'request_to_output_audit': ['fast event count equals 2 x raw steps',
                                        'follower order [1,2] each raw step',
                                        'request/decode/controller baseline/final/env final/actual force chain',
                                        'safety veto/modified counts', 'log_prob/z/x finite where learned',
                                        'rule_fallback_count == 0'],
        },
        'criteria': {
            'hard_safety_completion': 'all evaluated points must pass frozen safety and completion; any failure stops window',
            'initialization_usability': 'slow BC judge pass and F/R slow BC bitwise equal; fast BC proposed finite '
                                        'loss/gradients, holdout switch BCE better than base-rate entropy, active x MSE '
                                        'below active label variance, endpoint labels retained, closed-loop BC safety/'
                                        'completion and action audit pass; draft_pass is not an approved criterion',
            'learning_gain_vs_own_bc': 'proposed single-seed positive cue: ep15 and ep20 both improve official gap vs '
                                       'own BC; median four-point relative improvement >= 5% (measurement floor); '
                                       'last-two pair MAE and missing steps not worse; action audit passes; '
                                       'four points share one BC and are not independent seeds',
            'supply_contrast_F_vs_R': 'report paired differences at ep5/10/15/20 with multi-set structure G0 >= 3 pairs, '
                                      'direction consistency, pass fraction >= 0.75, median effect floor 5%; '
                                      'new G2 absolute thresholds require owner approval',
            'absolute_reference_reporting': 'report all points vs complete rule, H0 BC, prior concurrent H0 and H1 archives; '
                                            'beating weaker new BC is not system improvement; archived reference version caveat',
            'stop_rules': [
                'safety/completion failure -> stop immediately and retain output',
                'interface/action effectiveness failure -> stop/check interface',
                'BC gate failure or leakage/slow-init mismatch -> stop before RL',
                'no learning gain or mixed last-two/pair/missing evidence -> stop, no tuning or seed expansion',
                'positive single-seed cue -> stop window and request independent seed/methodologist/new approval',
            ],
            'pending_owner_decisions': ['fast_learning_rate / fast PPO coefficients',
                                        'fast BC criteria and epochs',
                                        'learning-gain thresholds and completion cap',
                                        'same-window concurrent H0 arm vs archived reference',
                                        'viol/G2 instantiation'],
        },
        'comparisons': {
            'reference_sources': ['archived complete rule eval', 'archived H0 BC and H0 points',
                                  'archived H1 BC and points'],
            'slow_init_parity_checks': ['config diff only fast supply flag/name/dirs',
                                        'slow BC data hash/count equal',
                                        'slow BC policy/value state_dict bitwise equal',
                                        'RNG state unchanged by fast agent/BC',
                                        'fast payload present only in F checkpoint',
                                        'no rule fallback in F'],
            'reporting_rule': 'all planned points and references in one paired table; no post-hoc metric substitution; '
                              'missing fields reported unavailable not zero',
        },
        'ablation_plan': {
            'arms': ['F', 'R'],
            'compared_channels': ['fast chase supply: learned policy vs rule provider'],
            'primary_formation_metric': 'gap_err_mean_abs_m',
            'same_everything_else': ['physics', 'safety', 'reward', 'observation/action interface',
                                     'slow MAPPO architecture/BC/optimizer recipe', 'seed', 'evaluation protocol'],
            'non_equal_budget': 'F extra fast parameters/samples/inference; do not interpret as pure frequency effect',
            'forbidden_extra_ablations': ['no post-hoc seed expansion', 'no cloud', 'no long training without new approval'],
        },
        'notes': 'Design input only for an independent methodologist review; no result or outcome fields; not a review result; '
                 'no training authorization; all new thresholds marked pending in E1 draft.',
    }
    # validate allowed top-level keys and forbidden result keys via review common
    sys.path.insert(0, str(ROOT))
    from scripts.review import common as review_common
    design_path = OUT / 'e3_methodologist_design_input.yaml'
    design_path.write_text(yaml.safe_dump(design, sort_keys=False, allow_unicode=True),
                           encoding='utf-8')
    design_errors = review_common.check_design_file(design_path)
    raw_design = yaml.safe_load(design_path.read_text(encoding='utf-8'))
    allowed = set(review_common.DESIGN_ALLOWED_KEYS)
    forbidden_keys = set(raw_design) & set(review_common.DESIGN_FORBIDDEN_TOP_KEYS)
    forbidden_text = []
    text = design_path.read_text(encoding='utf-8')
    for pat in review_common.FORBIDDEN_TEXT_PATTERNS:
        if pat in text:
            forbidden_text.append(pat)
    design_check = {
        'path': str(design_path), 'sha256': sha256_file(design_path),
        'check_design_file_errors': design_errors,
        'top_keys_allowed_only': bool(set(raw_design) <= allowed),
        'top_keys': sorted(raw_design.keys()),
        'forbidden_result_top_keys': sorted(forbidden_keys),
        'forbidden_text_patterns_found': forbidden_text,
        'result_fields_present': False if not forbidden_keys and not forbidden_text else True,
        'pass': bool(not design_errors and not forbidden_keys and not forbidden_text),
    }
    write_json(OUT / 'e3_methodologist_input_check.json', design_check)
    e3['methodologist_design_input'] = {
        'yaml_path': str(design_path), 'sha256': sha256_file(design_path),
        'validation': design_check,
        'role_status': 'methodologist NOT BUILT; formal training window go/no-go blocked until independent review',
        'source_rule': 'docs/rules/CROSS_AGENT_REVIEW.md section 10 (methodologist 未建)',
    }
    # append rehearsal R7 / methodologist consistent
    write_json(OUT / 'e3_prewindow_checklist.json', e3)

    # commands and run meta
    commands = {
        'prep_script': {
            'command': [sys.executable, 'scripts/probes/chase_dual_rate_e1_e3_prep.py'],
            'cwd': str(ROOT),
            'purpose': 'E1-E3 offline preparation; zero sim/BC/training updates/cloud/task registration',
        },
        'draft_config_start_checks': {
            arm: {'command': [sys.executable, 'scripts/check_start_conditions.py',
                              '--experiment', str(cfg_paths[arm])],
                  'returncode': start_valid[arm]['returncode'],
                  'log': start_valid[arm]['log']}
            for arm in ('F', 'R')
        },
        'no_simulation': 'TrainFleetEnv.step patched to raise; step calls during env readback/E2 reconstruction = 0',
    }
    write_json(OUT / 'commands.json', commands)
    # input hashes summary
    source_hashes = source_tree_hashes()
    source_digest = hashlib.sha256(json.dumps(
        source_hashes, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    input_hashes = {
        'generated_at': now(),
        'source_file_count': len(source_hashes),
        'source_tree_sha256': source_digest,
        'selected_inputs': inputs,
        'schema_version': 'e1e3_prep_input_hashes_v1',
    }
    write_json(OUT / 'logs/input_hashes.json', input_hashes)
    # final manifest check after evidence writing (before docs edits)
    manifest_after = run_manifest_check()
    if not manifest_after['pass']:
        raise RuntimeError(f'protected docs manifest changed during prep: {manifest_after}')
    proc_after = process_check()
    tasks_after = scheduled_task_snapshot()
    meta = {
        'tag': OUT.name, 'scope': 'E1-E3 paired-experiment offline preparation',
        'approval_text': APPROVAL_TEXT,
        'started_at': started, 'completed_at': now(),
        'argv': sys.argv, 'cwd': os.getcwd(),
        'python': sys.version, 'torch': torch.__version__,
        'numpy': np.__version__,
        'threads': {
            'torch_num_threads': int(torch.get_num_threads()),
            'torch_num_interop_threads': int(torch.get_num_interop_threads()),
            'OMP_NUM_THREADS': os.environ.get('OMP_NUM_THREADS'),
            'MKL_NUM_THREADS': os.environ.get('MKL_NUM_THREADS'),
        },
        'zero_execution_assertions': {
            'simulation_env_steps': 0, 'bc_fits': 0, 'training_updates': 0,
            'cloud_calls': 0, 'scheduled_tasks_registered': 0,
            'production_src_edits': 0, 'historical_inputs_modified': 0,
            'env_step_calls_e2': e2_step_calls,
            'env_step_calls_readback': step_calls_rb['count'],
            'offline_torch_checkpoint_load_only': True,
        },
        'manifest_before': manifest_before,
        'manifest_after': manifest_after,
        'process_before': proc_check,
        'process_after': proc_after,
        'scheduled_tasks_before': tasks_before,
        'scheduled_tasks_after': tasks_after,
        'env_before': env_before,
        'env_after': env_snapshot(),
        'output_files_written_by_script': sorted(
            str(p.relative_to(OUT)).replace('\\', '/') for p in OUT.rglob('*')
            if p.is_file()),
        'design_input_check_pass': design_check['pass'],
        'config_diff_only_allowed': diff_ok,
        'start_conditions_pass': all(v['pass'] for v in start_valid.values()),
        'overall_prep_pass': bool(
            manifest_before['pass'] and manifest_after['pass'] and
            diff_ok and all(v['pass'] for v in start_valid.values()) and
            design_check['pass'] and proc_check['pass']),
    }
    write_json(OUT / 'logs/prep_run_meta.json', meta)
    print(json.dumps({
        'out_root': str(OUT),
        'overall_prep_pass': meta['overall_prep_pass'],
        'config_diff_ok': diff_ok,
        'start_conditions': {a: start_valid[a]['pass'] for a in start_valid},
        'design_check_pass': design_check['pass'],
        'e2_split_train': e2['h0_rule_measured']['split']['train'],
        'e2_split_holdout': e2['h0_rule_measured']['split']['holdout'],
        'h1_r2_compare': e2['h1_coverage_only']['archived_r2_compare'],
        'h0_r2_compare': e2['h1_coverage_only']['h0_rule_archived_r2_compare'],
        'manifest_before_pass': manifest_before['pass'],
        'manifest_after_pass': manifest_after['pass'],
    }, ensure_ascii=False, indent=2))
    return 0 if meta['overall_prep_pass'] else 1


def read_json_check_text(path):
    return Path(path).read_text(encoding='utf-8').strip()


def count_tests(path):
    text = Path(path).read_text(encoding='utf-8')
    return len(re.findall(r'^def test_', text, flags=re.M))


if __name__ == '__main__':
    raise SystemExit(main())
