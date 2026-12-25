"""Read-only alignment of raw controller decisions and the actual MAPPO update."""
from pathlib import Path

import numpy as np


class DecisionTrace:
    def __init__(self, env, seed):
        if not env.record_ed_audit or not env.reward_term_log or env.decompose != 'loco_ed_ab':
            raise ValueError('trace requires loco_ed_ab, record_ed_audit and reward_term_log')
        self.seed = seed
        self.names = None
        self.terms = []
        self.valid = []
        self.executed = []
        self.baseline = []
        self.branches = []
        self.decision_head_position_m = []
        self.decision_speed_kmh = []
        self.decision_gap_err_mean = []
        self.decision_gap_min_m = []
        self.decision_raw_step_index = []
        self.discrete = getattr(env, 'ab_request_mode', 'continuous') == 'discrete'
        if self.discrete:
            self.request_classes = []
            self.safety_modified = []
            self.safety_vetoed = []
            self.safety_event_counts = []
            self.safety_rules = []

    def record_decision(self, env, raw_step_index):
        """Observation-only pre-decision position/gap/speed (no state change)."""
        heads = [float(tr.dynamics.pos[0]) for tr in env.trains]
        speeds = [float(tr.dynamics.vel[0]) * 3.6 for tr in env.trains]
        try:
            gap_err, gap_min = env._gap_metrics()
        except Exception:
            gap_err, gap_min = float('nan'), float('nan')
        self.decision_head_position_m.append(heads)
        self.decision_speed_kmh.append(speeds)
        self.decision_gap_err_mean.append(float(gap_err))
        self.decision_gap_min_m.append(float(gap_min))
        self.decision_raw_step_index.append(int(raw_step_index))

    def decision_arrays(self):
        return dict(
            decision_head_position_m=np.asarray(self.decision_head_position_m, dtype=float),
            decision_speed_kmh=np.asarray(self.decision_speed_kmh, dtype=float),
            decision_gap_err_mean=np.asarray(self.decision_gap_err_mean, dtype=float),
            decision_gap_min_m=np.asarray(self.decision_gap_min_m, dtype=float),
            decision_raw_step_index=np.asarray(self.decision_raw_step_index, dtype=np.int64),
        )

    def record(self, env, info):
        terms = env._last_reward_terms
        if self.names is None:
            self.names = tuple(terms)
        if tuple(terms) != self.names:
            raise RuntimeError('reward schema changed during rollout')
        rows = info['ed_audit']
        if [row['ti'] for row in rows] != list(range(env.num_trains)):
            raise RuntimeError('missing or misaligned controller audit')
        self.terms.append(tuple(terms.values()))
        self.valid.append(env.last_valid_gap_count)
        self.executed.append(info['executed_actions'])
        self.baseline.append([(ed, ab) for row in rows
                              for ed, ab in zip(row['baseline_ed'], row['baseline_ab'])])
        self.branches.append([b for row in rows for b in row['ab_branch']])
        if self.discrete:
            self.request_classes.append(
                [str(c) for row in rows for c in row['ab_request_class']])
            for key, dst in (('safety_actions_modified', self.safety_modified),
                             ('safety_ab_vetoed', self.safety_vetoed)):
                dst.append([bool(row.get(key, False))
                            for row in rows for _ in row['baseline_ed']])
            self.safety_event_counts.append(
                [int(row.get('safety_event_count', 0))
                 for row in rows for _ in row['baseline_ed']])
            self.safety_rules.append([str(row.get('safety_rules', '')) for row in rows])

    def arrays(self, interval):
        starts = np.arange(0, len(self.terms), interval)
        out = dict(
            term_names=self.names, seed=self.seed,
            window_steps=np.diff(np.append(starts, len(self.terms))),
            terms=np.add.reduceat(np.asarray(self.terms), starts, axis=0),
            # Raw-step arrays; cumulative window_steps gives the exclusive end indices.
            valid_pairs=np.asarray(self.valid, dtype=np.uint8),
            executed=np.asarray(self.executed), baseline=np.asarray(self.baseline),
            ab_branch=np.asarray(self.branches, dtype='S16'),
        )
        if self.discrete:
            out.update(
                ab_request_class=np.asarray(self.request_classes, dtype='S16'),
                safety_actions_modified=np.asarray(self.safety_modified, dtype=np.uint8),
                safety_ab_vetoed=np.asarray(self.safety_vetoed, dtype=np.uint8),
                safety_event_count=np.asarray(self.safety_event_counts, dtype=np.int64),
                safety_rules=np.asarray(self.safety_rules, dtype='S256'),
            )
        out.update(self.decision_arrays())
        return out


def save_trace(cfg, ep, results, update):
    """Worker order is buffer order. Never infer raw GAE from winsorized targets."""
    if not {'value', 'gae_raw', 'advantage', 'target', 'reward', 'done', 'action'} <= update.keys():
        raise RuntimeError('missing MAPPO update')
    if not all(np.isfinite(x).all() for x in update.values()):
        raise RuntimeError('nonfinite training signal')
    out = Path(cfg.results_dir) / 'decisions' / f'ep{ep:02d}'
    out.mkdir(parents=True, exist_ok=False)
    start = 0
    for worker, result in enumerate(results):
        trace = result['decision_trace']
        stop = start + len(result['transitions'])
        part = {k: v[start:stop] for k, v in update.items()}
        totals = trace['terms'][:, trace['term_names'].index('total')]
        if (len(totals) != stop - start or not part['done'][-1] or part['done'][:-1].any()
                or not np.allclose(totals, part['reward'], rtol=1e-10, atol=1e-8)):
            raise RuntimeError('decision trace does not match MAPPO buffer')
        np.savez_compressed(out / f'worker{worker}.npz', **trace, **part,
                            route_end=result['route_end'], gap_min=result['gap_min'])
        start = stop
    if start != len(update['reward']):
        raise RuntimeError('unaccounted transitions')
