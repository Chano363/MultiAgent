"""Recompute diagnostic reward alternatives from existing evaluation archives.

This is an offline analysis, not an evaluation or a training entry point. It
never alters an environment, a policy, or the source archive. Per-pair ATP
targets are reconstructed with the configured environment's braking curve.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.evaluation.evaluate_decompose import make_env  # noqa: E402
from src.train_dynamics.etcs_braking import EbdTarget  # noqa: E402


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def candidate_scores(reward, speed_sum, eff_sum, error, safe_gap, actual_gap,
                     gap_weight, gap_scale):
    """Calculate fixed-trajectory additive counterfactuals, not policy values."""
    if gap_scale <= 0 or np.any(safe_gap <= 0):
        raise ValueError("gap scale and safety distances must be positive")
    ramp = np.where(
        error < 0,
        gap_weight * np.clip((actual_gap - safe_gap) / (0.1 * safe_gap), 0, 1),
        0,
    ).sum()
    l1 = (-gap_weight * np.abs(error) / gap_scale).sum()
    return {
        'original': float(reward),
        'no_reference': float(reward - speed_sum),
        'ramp': float(reward + ramp),
        'no_reference_ramp': float(reward - speed_sum + ramp),
        'l1': float(reward - eff_sum + l1),
        'no_reference_l1': float(reward - speed_sum - eff_sum + l1),
    }


def rescore(result_file, trajectory_file, terms_file=None):
    from src.environments.train_fleet_env import GAP_EFF_MARGIN

    payload = json.loads(result_file.read_text(encoding='utf8'))
    args = argparse.Namespace(**payload['args'])
    if args.n_seed != 1:
        raise ValueError("expected exactly one rollout, not an aggregate")
    result = next(iter(payload['results'].values()))
    row = result['per_seed'][0]
    env = make_env('decompose', args)
    try:
        if env.reward_combine != 'add' or env.speed_band_shape != 'ref':
            raise ValueError("counterfactual formulas require additive ref reward")
        with np.load(trajectory_file, allow_pickle=False) as data:
            position = data['s_head']
            velocity = data['v_head']
            gap = data['gap_air']
        if (position.ndim != 2 or position.shape != velocity.shape
                or gap.shape != (len(position), position.shape[1] - 1)
                or len(position) == 0):
            raise ValueError("inconsistent trajectory shapes")
        if not (np.isfinite(position).all() and np.isfinite(velocity).all()
                and np.isfinite(gap).all()):
            raise ValueError("non-finite trajectory")
        if env.route_end_m is None or position[-1, 0] < env.route_end_m:
            raise ValueError("trajectory did not reach the route endpoint")
        for s in position[:, 0]:
            weights = env._segment_weights(float(s)) or {}
            if any(float(weights.get(k, 1.0)) != 1.0
                   for k in ('speed_band', 'gap_eff')):
                raise ValueError("segment reward multipliers not supported")
        if any(float(getattr(env, 'cover_multipliers', {}).get(k, 1.0)) != 1.0
               for k in ('speed_band', 'gap_eff')):
            raise ValueError("cover reward multipliers not supported")
        n, pairs = gap.shape
        safe = np.full_like(gap, np.nan, dtype=float)
        for t in range(n):
            for p in range(pairs):
                i = p + 1
                if gap[t, p] <= 0:
                    safe[t, p] = 0.0
                    continue
                target = EbdTarget(
                    position_m=position[t, i] + gap[t, p],
                    speed_mps=velocity[t, p], kind='gap')
                d = env.etcs_curve.braking_distance(
                    velocity[t, i], position[t, i], target)
                if np.isfinite(d):
                    safe[t, p] = d
        valid = np.isfinite(safe)
        signed = gap - GAP_EFF_MARGIN * safe
        count = valid.sum(axis=1)
        measured = np.abs(
            np.where(valid, signed, 0).sum(axis=1) / np.maximum(count, 1)
        ).mean()
        if not np.isclose(measured, row['gap_err_mean_abs_m'], atol=1e-7, rtol=0):
            raise ValueError("recomputed archived gap metric does not match")
        effective_safe = np.where(valid, safe, env._fallback_d_safe())
        error = gap - GAP_EFF_MARGIN * effective_safe
        eff = env.gap_eff_w * np.where(
            error >= 0, np.maximum(0, 1 - error / env.gap_eff_scale_m), 0)
        ref = np.interp(position[:, 0], env._ref_s_m, env._ref_v_mps)
        speed = env.speed_ref_w * (
            1 - np.minimum(
                ((velocity[:, 0] - ref) / env.speed_ref_band_mps) ** 2,
                env.speed_ref_cap))
        validation = None
        if terms_file is not None:
            terms = json.loads(terms_file.read_text(encoding='utf8'))
            if (terms['checkpoint'] != args.checkpoint
                    or terms['experiment'] != args.experiment
                    or terms['steps_done'] != n):
                raise ValueError("reward-term probe protocol differs")
            for value, key in ((row['reward'], 'total'),
                               (speed.sum(), 'speed_band'),
                               (eff.sum(), 'gap_eff')):
                if not np.isclose(value, terms['terms_sum'][key], atol=1e-6, rtol=0):
                    raise ValueError(f"reward component {key} does not match")
            validation = {'file': str(terms_file), 'sha256': sha256(terms_file)}
        scores = candidate_scores(
            row['reward'], speed.sum(), eff.sum(), error, effective_safe, gap,
            env.gap_eff_w, env.gap_eff_scale_m)
        pair_mae = [
            float(np.abs(signed[:, p][valid[:, p]]).mean())
            if valid[:, p].any() else None for p in range(pairs)
        ]
        return {
            'result_file': str(result_file), 'result_sha256': sha256(result_file),
            'trajectory_file': str(trajectory_file),
            'trajectory_sha256': sha256(trajectory_file),
            'archive_metadata': payload.get('metadata'),
            'archive_args': payload['args'],
            'experiment_sha256': sha256(Path(args.experiment)),
            'analysis_code_sha256': sha256(Path(__file__)),
            'reward_terms_validation': validation,
            'caveat': 'Fixed trajectory diagnostic; not a rollout under altered reward.',
            'steps': n, 'endpoint_m': float(position[-1, 0]),
            'gap_metric_m': float(measured), 'pair_valid_mae_m': pair_mae,
            'pair_invalid_steps': (~valid).sum(axis=0).tolist(),
            'all_pairs_invalid_steps': int((count == 0).sum()),
            'speed_reference_sum': float(speed.sum()),
            'gap_efficiency_sum': float(eff.sum()),
            'peak_coupler_kN': row['peak_coupler_kN'],
            'band_rate': row['band_rate'], 'rear_end_steps': row['rear_end_steps'],
            'scores': scores,
        }
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result', type=Path, required=True)
    parser.add_argument('--trajectory', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--terms', type=Path, help='optional same-rollout reward terms')
    args = parser.parse_args()
    # Refuse to overwrite or create output before input checks and computation.
    if args.output.exists():
        raise FileExistsError(args.output)
    report = rescore(args.result, args.trajectory, args.terms)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write('\n')
    print(json.dumps(report['scores'], indent=2))


if __name__ == '__main__':
    main()
