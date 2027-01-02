"""ADR-130 follow-up: offline BC weighting probe (collect expert dataset).

Collects the exact H1 handoff expert dataset once (same seed/config as the
pilot's warm_start_decompose_bc collection), so weighting candidates can be fit
offline without changing the pilot archive.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.environments.train_fleet_env import TrainFleetEnv  # noqa: E402
from src.trainer.specs.fleet_spec import _handoff_expert_labels  # noqa: E402
from src.utils.seed import set_seed  # noqa: E402

PILOT = ROOT / 'outputs/checkpoints/formation_10kt_1plus108/handoff_traction_s2_20261218_100404'
OUT = ROOT / 'outputs/logs/review/handoff_traction_20261218/bc_weighting'


def _log(path, message):
    line = f'{time.strftime("%Y-%m-%d %H:%M:%S")} {message}'
    print(line, flush=True)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def collect(log_path):
    OUT.mkdir(parents=True, exist_ok=True)
    raw = yaml.safe_load((PILOT / 'H1/experiment.yaml').read_text(encoding='utf-8'))
    env_cfg = dict(raw['env_cfg'])
    sr = env_cfg.get('start_randomization')
    if isinstance(sr, dict) and sr.get('enabled') and sr.get('seed') is None:
        env_cfg['start_randomization'] = dict(sr, seed=int(raw['seed']))
    set_seed(int(raw['seed']))
    env = TrainFleetEnv(env_cfg)
    saved = [env.follower_traction_handoff, env.record_ed_audit,
             [getattr(c, 'audit_ed_requests', False) for c in env.multi_loco_controllers]]
    env.follower_traction_handoff = False
    env.record_ed_audit = True
    for c in env.multi_loco_controllers:
        c.audit_ed_requests = True
    obs_rows, act_rows = [], []
    t0 = time.time()
    try:
        obs, _ = env.reset(options={'speed': float(raw['init_speed_kmh']) / 3.6})
        action = np.zeros((env.num_agents, env.act_dim), dtype=np.float32)
        max_steps = int(raw['bc_max_steps'])
        step = 0
        done = False
        while not done and step < max_steps:
            obs_row = np.asarray(obs, dtype=np.float32).reshape(env.num_agents, -1)
            obs, _r, term, trunc, info = env.step(action)
            label = _handoff_expert_labels(
                env, info, float(env.follower_traction_handoff_coef))
            obs_rows.append(obs_row)
            act_rows.append(label.reshape(-1))
            done = bool(term or trunc)
            step += 1
            if step % 4000 == 0:
                _log(log_path, f'collect progress {step}/{max_steps} elapsed={time.time()-t0:.0f}s')
    finally:
        env.follower_traction_handoff = saved[0]
        env.record_ed_audit = saved[1]
        for c, flag in zip(env.multi_loco_controllers, saved[2]):
            c.audit_ed_requests = flag
        env.close()

    obs_arr = np.asarray(obs_rows, dtype=np.float32).reshape(-1, env.obs_dim)
    act_arr = np.asarray(act_rows, dtype=np.float32).reshape(-1, env.act_dim)
    label_var = float(act_arr.var())
    path = OUT / 'expert_bc_dataset.npz'
    np.savez_compressed(path, obs=obs_arr, acts=act_arr)
    summary = {
        'n_steps': int(len(obs_rows)),
        'n_samples': int(obs_arr.shape[0]),
        'obs_dim': int(obs_arr.shape[1]),
        'act_dim': int(act_arr.shape[1]),
        'label_var': label_var,
        'ed_negative_samples': int((act_arr[:, 0] < -1e-9).sum()),
        'ed_negative_share': float((act_arr[:, 0] < -1e-9).mean()),
        'ed_label_mean_negative': float(act_arr[act_arr[:, 0] < -1e-9, 0].mean()),
        'ed_label_min': float(act_arr[:, 0].min()),
        'ed_label_max': float(act_arr[:, 0].max()),
        'ab_all_zero': bool(np.all(act_arr[:, 1] == 0)),
        'source_experiment': str(PILOT / 'H1/experiment.yaml'),
        'dataset_path': str(path),
        'elapsed_s': round(time.time() - t0, 1),
    }
    (OUT / 'dataset_summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    _log(log_path, 'DATASET_DONE ' + json.dumps(summary, ensure_ascii=False))


def _make_weights(act_np, variant):
    ed = act_np[:, 0]
    neg = ed < -1e-9
    p_neg = float(neg.mean())
    if variant == 'none':
        return None, {'variant': 'none', 'p_neg': p_neg}
    if variant == 'balance':
        if p_neg <= 0.0 or p_neg >= 1.0:
            raise ValueError(f'degenerate traction share: {p_neg}')
        w = np.where(neg, 0.5 / p_neg, 0.5 / (1.0 - p_neg)).astype(np.float32)
    elif variant.startswith('bin'):
        alpha = float(variant[3:])
        if not (alpha > 0):
            raise ValueError(f'invalid binary weight: {alpha}')
        w = np.where(neg, alpha, 1.0).astype(np.float32)
        w = w / w.mean()
    elif variant == 'mag':
        a = np.abs(ed).astype(np.float32)
        denom = float(a.mean())
        if denom <= 0:
            raise ValueError('degenerate magnitude')
        w = (1.0 + a / denom).astype(np.float32)
        w = w / w.mean()
    else:
        raise ValueError(f'unknown weight variant: {variant}')
    stats = {
        'variant': variant,
        'p_neg': p_neg,
        'w_neg': float(w[neg].mean()),
        'w_pos': float(w[~neg].mean()) if (~neg).any() else None,
        'w_ratio': float(w[neg].mean() / w[~neg].mean()) if (~neg).any() else None,
        'w_mean': float(w.mean()),
    }
    return w, stats


def _score_on_expert_decisions(pred_fn, obs_t, act_t, n_total, dec, di):
    import torch
    with torch.no_grad():
        mean, _ = pred_fn(obs_t)
        pred = mean.detach().cpu().numpy()[:, 0].astype(np.float64)
    # obs_t shape [decisions*agents, obs_dim] in decision order? dec_obs is
    # [n_dec, n_agents, obs_dim] flattened; keep loader caller's ordering.
    return pred


def _expert_decision_metrics(pred_actions, n_total, dec, di, env_final_ed):
    """pred_actions: [n_dec, n_agents] deterministic ED action at each window start."""
    import numpy as np
    lab = np.zeros_like(env_final_ed)
    for ti in (1, 2):
        neg = env_final_ed[:, ti] < -1e-9
        lab[:, ti] = np.where(neg, np.clip(env_final_ed[:, ti] / 0.5, -1.0, 0.0), 0.0)
    dec = dec[dec + di <= n_total]
    n = int(dec[-1]) + di
    out = {}
    for ti in (1, 2):
        y = lab[:n, ti]
        p = np.zeros(n)
        for d, s in enumerate(dec):
            s = int(s)
            p[s:s + di] = float(pred_actions[d, ti])
        tr = y < -1e-9
        # windows with traction
        wt = 0
        holds, fits = [], []
        for d, s in enumerate(dec):
            s = int(s)
            yseg = y[s:s + di]
            if np.any(yseg < -1e-9):
                wt += 1
                start = yseg[0]
                holds.append(float(np.mean(np.abs(yseg - start))))
                fits.append(float(np.mean(np.abs(p[s:s + di] - start))))
        out[f'train{ti}'] = {
            'mae_pred_vs_step_all': round(float(np.mean(np.abs(p - y))), 5),
            'mae_pred_vs_step_traction': round(float(np.mean(np.abs(p[tr] - y[tr]))), 5),
            'windows_with_traction': wt,
            'hold_mae_on_traction_windows': round(float(np.mean(holds)), 5) if holds else None,
            'fit_mae_vs_held_on_traction_windows': round(float(np.mean(fits)), 5) if fits else None,
            'mean_pred_boundary_traction': None,
            'mean_label_boundary_traction': None,
            'bias_boundary_traction': None,
            'pred_neg_step_share': round(float((p < -1e-9).mean()), 4),
            'pred_pos_tiny_step_share': round(float(((p > 1e-9) & (p <= 0.02)).mean()), 4),
        }
        # boundary traction windows
        bt_pred, bt_lab = [], []
        for d, s in enumerate(dec):
            s = int(s)
            if y[s] < -1e-9:
                bt_pred.append(float(p[s]))
                bt_lab.append(float(y[s]))
        if bt_pred:
            out[f'train{ti}']['mean_pred_boundary_traction'] = round(float(np.mean(bt_pred)), 5)
            out[f'train{ti}']['mean_label_boundary_traction'] = round(float(np.mean(bt_lab)), 5)
            out[f'train{ti}']['bias_boundary_traction'] = round(
                float(np.mean(bt_pred) - np.mean(bt_lab)), 5)
    return out


def fit(variants, device, epochs, log_path):
    import torch
    from src.algorithms.mappo_agent import MAPPOAgent
    from src.trainer.specs.fleet_spec import BC_LOG_STD_TARGET

    d = np.load(OUT / 'expert_bc_dataset.npz')
    obs_np = d['obs'].astype(np.float32)
    act_np = d['acts'].astype(np.float32)
    n_agents, obs_dim, act_dim = 3, obs_np.shape[1], act_np.shape[1]
    _log(log_path, f'fit data samples={obs_np.shape[0]} obs_dim={obs_dim} act_dim={act_dim} device={device} variants={variants} epochs={epochs}')
    # expert decision states for offline fit diagnostics (from step-2 replay)
    ez = np.load(OUT.parent / 'bc_error_decomposition.npz', allow_pickle=False)
    dec_obs = ez['dec_obs'].astype(np.float32)
    n_dec = dec_obs.shape[0]
    dec_obs_flat = dec_obs.reshape(n_dec * n_agents, obs_dim)
    dec_idx = ez['dec_idx'].astype(np.int64)
    env_final_ed = ez['env_final_ed'].astype(np.float64)
    n_total = int(ez['n_steps'])
    di = int(ez['decision_interval'])

    all_summary = {}
    for variant in variants:
        t0 = time.time()
        set_seed(2)
        agent = MAPPOAgent(
            num_drones=n_agents, obs_per_drone=obs_dim, act_per_drone=act_dim,
            learning_rate=2e-5, gamma=0.999, gae_lambda=0.99, clip_epsilon=0.15,
            entropy_coef=0.005, value_coef=0.5, epochs=10, batch_size=128,
            max_grad_norm=0.5, device=device, critic='per_agent',
            decision_interval=di, physics_dt=0.1,
            ab_request_mode='continuous')
        torch.set_num_threads(1 if device == 'cpu' else torch.get_num_threads())
        if variant == 'window_mean':
            # B1: one sample per complete 10-step decision window using the
            # observation available at the decision boundary (window start)
            # and the arithmetic mean of the expert step labels in the window.
            n_steps_ds = obs_np.shape[0] // n_agents
            obs3 = obs_np.reshape(n_steps_ds, n_agents, obs_dim)
            act3 = act_np.reshape(n_steps_ds, n_agents, act_dim)
            starts_w = np.arange(0, n_steps_ds - di + 1, di)
            offs = starts_w[:, None] + np.arange(di)[None, :]
            obs_fit_np = obs3[starts_w].reshape(-1, obs_dim)
            act_fit_np = act3[offs].mean(axis=1).reshape(-1, act_dim)
            # verify expert-label mapping and window diagnostics against the
            # step-2 replay arrays (same expert trajectory)
            step_stats = {}
            env_f = ez['env_final_ed'].astype(np.float64)
            ctrl_f = ez['controller_final_ed'].astype(np.float64)
            cyc_f = ez['cyclic_braking'].astype(bool)
            label_map = np.zeros((n_steps_ds, n_agents), dtype=np.float64)
            for ti in (1, 2):
                label_map[:, ti] = np.where(
                    env_f[:, ti] < -1e-9,
                    np.clip(env_f[:, ti] / 0.5, -1.0, 0.0), 0.0)
            label_diff = float(np.max(np.abs(label_map[:, :] - act3[:, :, 0])))
            for ti in (1, 2):
                y = label_map[:, ti]
                elig = (~cyc_f[:, ti]) & (ctrl_f[:, ti] <= 1e-9)
                yw = y[offs]
                ew = elig[offs]
                any_t = (yw < -1e-9).any(axis=1)
                all_e = ew.all(axis=1)
                none_e = (~ew).all(axis=1)
                some_e = ew.any(axis=1)
                mixed = some_e & (~all_e)
                step_stats[f'train{ti}'] = {
                    'windows': int(len(starts_w)),
                    'any_traction_windows': int(any_t.sum()),
                    'all_eligible_windows': int(all_e.sum()),
                    'no_eligible_windows': int(none_e.sum()),
                    'mixed_eligibility_windows': int(mixed.sum()),
                    'traction_windows_mixed_eligibility': int((any_t & mixed).sum()),
                    'traction_steps_not_eligible': int(((y < -1e-9) & (~elig)).sum()),
                    'window_mean_label': float(act_fit_np.reshape(
                        len(starts_w), n_agents, act_dim)[:, ti, 0].mean()),
                }
            w_np = None
            wstats = {
                'variant': 'window_mean',
                'window_steps': int(di),
                'complete_windows': int(len(starts_w)),
                'excluded_tail_steps': int(n_steps_ds - int(starts_w[-1]) - di),
                'n_samples': int(obs_fit_np.shape[0]),
                'label_map_max_abs_diff': label_diff,
                'per_follower': step_stats,
            }
            obs_fit = obs_fit_np
            act_fit = act_fit_np
        else:
            w_np, wstats = _make_weights(act_np, variant)
            obs_fit = obs_np
            act_fit = act_np
        obs_t = torch.as_tensor(obs_fit, dtype=torch.float32, device=agent.device)
        act_t = torch.as_tensor(act_fit, dtype=torch.float32, device=agent.device)
        w_t = (None if w_np is None else
               torch.as_tensor(w_np, dtype=torch.float32, device=agent.device))
        opt = torch.optim.Adam(agent.policy.parameters(), lr=5e-3)
        for epoch in range(epochs):
            mean, log_std = agent.policy(obs_t)
            sq = (mean - act_t).pow(2)
            mean_mse = sq.mean() if w_t is None else (sq * w_t[:, None]).mean()
            std_reg = (log_std - BC_LOG_STD_TARGET).pow(2).mean()
            loss = mean_mse + 0.5 * std_reg
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(agent.policy.parameters(), 0.5)
            opt.step()
            if (epoch + 1) % 1000 == 0:
                _log(log_path, f'fit {variant} epoch {epoch+1}/{epochs} loss={loss.item():.6g} mean_mse={mean_mse.item():.6g} elapsed={time.time()-t0:.0f}s')
        with torch.no_grad():
            mean_s, log_std_s = agent.policy(obs_t)
            fit_mse = float(((mean_s - act_t).pow(2).mean()).item())
            weighted_fit_mse = (float(((mean_s - act_t).pow(2) * w_t[:, None]).mean().item())
                                if w_t is not None else fit_mse)
            std_mean = float(log_std_s.mean().exp())
            policy_abs_mean = float(mean_s.abs().mean())
            # expert decision states predictions
            obs_dec_t = torch.as_tensor(dec_obs_flat, dtype=torch.float32, device=agent.device)
            mean_dec, _ = agent.policy(obs_dec_t)
            pred_dec = mean_dec.detach().cpu().numpy()[:, 0].reshape(n_dec, n_agents)
        metrics = _expert_decision_metrics(pred_dec, n_total, dec_idx, di, env_final_ed)
        label_var = float(act_fit.var())
        out_dir = OUT / f'fit_{variant}'
        out_dir.mkdir(parents=True, exist_ok=True)
        pt = out_dir / 'bc_warmstart.pt'
        meta = {
            'kind': 'bc_warmstart',
            'obs_dim': obs_dim, 'act_dim': act_dim, 'num_agents': n_agents,
            'episodes': 1, 'max_steps': 31500, 'bc_epochs': int(epochs),
            'bc_lr': 0.005, 'n_samples': int(obs_fit.shape[0]),
            'bc_loss': float(loss.item()), 'bc_fit_mse': fit_mse,
            'bc_weighted_fit_mse': weighted_fit_mse, 'bc_label_var': label_var,
            'policy_abs_mean': policy_abs_mean, 'policy_std_mean': std_mean,
            'follower_traction_handoff': True,
            'follower_traction_handoff_coef': 0.5,
            'critic': 'per_agent',
            'bc_weight_variant': variant,
            'bc_weight_stats': wstats,
            'training_device': device,
            'source_dataset': str(OUT / 'expert_bc_dataset.npz'),
            'label': ('追距牵引 handoff B1 决策窗均值标签（10 步窗、窗首观测）'
                      if variant == 'window_mean' else
                      '追距牵引 handoff 规则专家 env_final_ed<0 映射到 ed_mod=-traction/0.5，其余 [0,0]'),
        }
        meta['pass'] = bool(np.isfinite(loss.item()) and fit_mse < label_var)
        agent.save(str(pt), metadata=meta)
        (out_dir / 'fit_summary.json').write_text(json.dumps({
            **meta, 'expert_decision_metrics': metrics,
            'train_elapsed_s': round(time.time() - t0, 1),
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        all_summary[variant] = {
            'fit_mse': fit_mse, 'weighted_fit_mse': weighted_fit_mse,
            'policy_abs_mean': policy_abs_mean, 'std_mean': std_mean,
            'w_stats': wstats, 'metrics': metrics,
            'elapsed_s': round(time.time() - t0, 1),
        }
        _log(log_path, f'FIT_DONE {variant} summary=' + json.dumps(all_summary[variant], ensure_ascii=False))
        del opt, agent, obs_t, act_t, w_t
        if device == 'cuda':
            torch.cuda.empty_cache()
    (OUT / 'fit_summary.json').write_text(
        json.dumps(all_summary, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('mode', choices=['collect', 'fit'])
    p.add_argument('--log', default=str(OUT / 'probe.log'))
    p.add_argument('--variants', default='balance')
    p.add_argument('--device', default='cuda')
    p.add_argument('--epochs', type=int, default=6000)
    ns = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if ns.mode == 'collect':
        collect(ns.log)
    elif ns.mode == 'fit':
        fit(ns.variants.split(','), ns.device, ns.epochs, ns.log)


if __name__ == '__main__':
    import traceback
    try:
        main()
    except Exception:
        OUT.mkdir(parents=True, exist_ok=True)
        with open(OUT / 'probe_error.log', 'a', encoding='utf-8') as f:
            f.write(traceback.format_exc() + '\n')
        raise
