"""阶段 0.5 映射审计：裁剪步统计 + 反事实对比 + 50 决策步窗口归因。

输入：evaluate_decompose.py --record-ed-audit 产出的 ed_audit_*.npz。
默认只统计 clip-on 测量；给 --clip-off / --open-on / --open-off 时做反事实对比。
只读，不跑仿真。"""
import argparse
import glob
import json
import os
import re

import numpy as np

BINS = (0.001, 0.01, 0.05, 0.1)
GRADE_BINS = ((-100, -10), (-10, -5), (-5, 0), (0, 5), (5, 100))


def _tag(path):
    name = os.path.basename(path)
    m = re.search(r'stage05_(?:clip|noclip|openon|openoff)_([a-z0-9]+)_r\d+\.npz$', name)
    return m.group(1) if m else name


def load(path):
    d = np.load(path)
    return {k: d[k] for k in d.files}


def _grade_bin(g):
    if not np.isfinite(g):
        return 'nan'
    for lo, hi in GRADE_BINS:
        if lo <= g < hi:
            return f'[{lo},{hi})'
    return 'other'


def summarize(d, tag, decision_interval=10):
    req = d['requested_ed']
    base = d['baseline_ed']
    cfin = d['controller_final_ed']
    envfin = d['env_final_ed']
    clip = req < 0.0
    upper_clip = req > 1.0
    n_steps, n_agents = req.shape
    dec = slice(None, None, max(int(decision_interval), 1))
    clip_dec = clip[dec]
    gap_abs = np.abs(d['gap_err_mean'])
    out = {
        'tag': tag,
        'steps': int(n_steps),
        'agents': int(n_agents),
        'mean_abs_gap_m': float(np.mean(gap_abs)),
        'mean_signed_gap_m': float(np.mean(d['gap_err_mean'])),
        'peak_coupler_kN': float(np.max(d['coupler_peak_kN'])),
        'band_rate': float(np.mean(d['band'])),
        'clip_steps_any': int(np.any(clip, axis=1).sum()),
        'clip_fraction_any': float(np.any(clip, axis=1).mean()),
        'clip_fraction_all_cells': float(clip.mean()),
        'clip_fraction_any_decision': float(np.any(clip_dec, axis=1).mean()),
        'clip_fraction_all_cells_decision': float(clip_dec.mean()),
        'upper_clip_steps_any': int(np.any(upper_clip, axis=1).sum()),
        'upper_clip_fraction': float(upper_clip.mean()),
        'per_agent': {},
        'bins': {},
        'ed': {
            'baseline_mean': float(np.mean(base)),
            'requested_mean': float(np.mean(req)),
            'controller_final_mean': float(np.mean(cfin)),
            'env_final_mean': float(np.mean(envfin)),
            'requested_min': float(np.min(req)),
            'baseline_min': float(np.min(base)),
        },
        'coord_overlap': {},
        'safety_events_total': float(d['safety_events_cum'][-1])
        if len(d['safety_events_cum']) else 0.0,
    }
    for k in range(n_agents):
        r = req[:, k]
        c = r < 0.0
        r_dec = req[dec, k]
        dct = {
            'clip_fraction': float(c.mean()),
            'clip_fraction_decision': float((r_dec < 0.0).mean()),
            'clip_steps': int(c.sum()),
            'clip_fraction_ge_0.01': float((r <= -0.01).mean()),
            'clip_fraction_ge_0.01_decision': float((r_dec <= -0.01).mean()),
            'clip_fraction_ge_0.05': float((r <= -0.05).mean()),
            'clip_fraction_ge_0.1': float((r <= -0.1).mean()),
            'requested_min': float(np.min(r)),
            'baseline_min': float(np.min(base[:, k])),
            'baseline_mean': float(np.mean(base[:, k])),
            'requested_mean': float(np.mean(r)),
            'final_min': float(np.min(cfin[:, k])),
            'env_final_min': float(np.min(envfin[:, k])),
        }
        out['per_agent'][str(k)] = dct
        for b in BINS:
            key = f'|req|>={b}'
            out['bins'].setdefault(key, 0)
            out['bins'][key] += int((r <= -b).sum())
    # 协同牵引覆盖：裁剪步中 env_final 仍为 0（裁剪生效）或被注入覆盖（<0）
    coord = d['coord_traction']
    n_trains = coord.shape[1] if coord.ndim == 2 else 1
    for k in range(min(n_agents, n_trains)):
        c = clip[:, k]
        if not c.any():
            out['coord_overlap'][str(k)] = {
                'clip_steps': 0, 'coord_positive': 0, 'env_final_zero': 0,
                'env_final_negative': 0}
            continue
        out['coord_overlap'][str(k)] = {
            'clip_steps': int(c.sum()),
            'coord_positive': int((c & (coord[:, k] > 0)).sum()),
            'env_final_zero': int((c & (envfin[:, k] == 0.0)).sum()),
            'env_final_negative': int((c & (envfin[:, k] < 0.0)).sum()),
        }
    return out


def window_attribution(clip_d, off_d, tag, decision_interval=10, window_decisions=50):
    """50 决策步非重叠窗口；用开环 clip-on/off 的逐步 gap 差归因。

    返回 coverage 比例与按开窗步坡度分箱的 C_b（原始步求和 / T_total）。
    """
    req = clip_d['requested_ed']
    clip = req < 0.0
    n_steps = len(clip)
    covered = np.zeros(n_steps, dtype=bool)
    windows = []
    i = 0
    while i < n_steps:
        if clip[i].any():
            j = min(n_steps, i + decision_interval * window_decisions)
            covered[i:j] = True
            trains = np.where(clip[i])[0]
            g = clip_d['grade_permille'][i, trains[0]] if len(trains) else np.nan
            windows.append((i, j, _grade_bin(float(g))))
            i = j
        else:
            i += decision_interval
    g_on = np.abs(clip_d['gap_err_mean'])
    g_off = np.abs(off_d['gap_err_mean'])
    n = min(len(g_on), len(g_off))
    delta = g_on[:n] - g_off[:n]
    by_bin = {}
    for s, e, b in windows:
        e = min(e, n)
        by_bin.setdefault(b, 0.0)
        by_bin[b] += float(np.sum(delta[s:e]))
    by_bin = {k: v / max(n, 1) for k, v in by_bin.items()}
    return {
        'tag': tag,
        'coverage_fraction': float(covered.mean()),
        'n_windows': len(windows),
        'window_decisions': window_decisions,
        'attribution_by_grade_bin': by_bin,
        'open_loop_mean_abs_gap_delta_m': float(np.mean(delta)),
    }


def compare(on, off, tag):
    n = min(len(on['gap_err_mean']), len(off['gap_err_mean']))
    d = np.abs(on['gap_err_mean'][:n]) - np.abs(off['gap_err_mean'][:n])
    return {
        'tag': tag,
        'on_mean_abs_gap_m': float(np.mean(np.abs(on['gap_err_mean'][:n]))),
        'off_mean_abs_gap_m': float(np.mean(np.abs(off['gap_err_mean'][:n]))),
        'delta_m': float(np.mean(d)),
        'max_abs_step_delta_m': float(np.max(np.abs(d))),
        'on_peak_kN': float(np.max(on['coupler_peak_kN'][:n])),
        'off_peak_kN': float(np.max(off['coupler_peak_kN'][:n])),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dir', default='outputs/results/decompose')
    p.add_argument('--glob', default='ed_audit_decompose_M1_rl_ms31500_stage05_clip_*.npz')
    p.add_argument('--clip-off', nargs='*', default=[],
                   help='clip-off 闭环 npz（可多份，按 tag 配对）')
    p.add_argument('--open-on', nargs='*', default=[], help='开环 clip-on npz')
    p.add_argument('--open-off', nargs='*', default=[], help='开环 clip-off npz')
    p.add_argument('--out', default='outputs/results/decompose/stage05_ed_audit_summary.json')
    args = p.parse_args()

    paths = sorted(glob.glob(os.path.join(args.dir, args.glob)))
    if not paths:
        raise SystemExit(f'无输入：{os.path.join(args.dir, args.glob)}')
    rows = []
    for path in paths:
        d = load(path)
        rows.append(summarize(d, _tag(path)))
    summary = {'clip_on': rows}

    if args.clip_off:
        offs = {_tag(x): load(x) for x in args.clip_off}
        comps = []
        for path in paths:
            t = _tag(path)
            if t not in offs:
                continue
            comps.append(compare(load(path), offs[t], t))
        summary['closed_loop_counterfactual'] = comps

    if args.open_on and args.open_off:
        ons = {_tag(x): load(x) for x in args.open_on}
        offs = {_tag(x): load(x) for x in args.open_off}
        wins = []
        for t, on in ons.items():
            if t not in offs:
                continue
            wins.append(window_attribution(on, offs[t], t))
        summary['open_loop_windows'] = wins

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2, default=str)

    print(f"{'tag':<6} {'steps':>6} {'clipAny%':>9} {'clipDec%':>9} {'>=1%dec':>8} "
          f"{'>=1%all':>8} {'gapAbs':>8} {'peak':>7} {'EDreq_min':>9}")
    for r in rows:
        print(f"{r['tag']:<6} {r['steps']:>6} {r['clip_fraction_any']*100:>8.2f}% "
              f"{r['clip_fraction_any_decision']*100:>8.2f}% "
              f"{r['per_agent'].get('0', {}).get('clip_fraction_ge_0.01_decision', 0)*100:>7.2f}% "
              f"{r['bins'].get('|req|>=0.01', 0)/max(r['steps']*r['agents'],1)*100:>7.2f}% "
              f"{r['mean_abs_gap_m']:>8.3f} {r['peak_coupler_kN']:>7.1f} "
              f"{r['ed']['requested_min']:>9.4f}")
    print(f"已保存: {args.out}")
    if summary.get('closed_loop_counterfactual'):
        print('闭环反事实：')
        for c in summary['closed_loop_counterfactual']:
            print(f"  {c['tag']}: on {c['on_mean_abs_gap_m']:.3f} / "
                  f"off {c['off_mean_abs_gap_m']:.3f} / Δ {c['delta_m']:+.3f} m")
    if summary.get('open_loop_windows'):
        print('开环窗口：')
        for w in summary['open_loop_windows']:
            print(f"  {w['tag']}: coverage {w['coverage_fraction']*100:.1f}% / "
                  f"windows {w['n_windows']} / Δgap {w['open_loop_mean_abs_gap_delta_m']:+.3f} m")


if __name__ == '__main__':
    main()
