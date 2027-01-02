"""Plot the rear gap and the timing of the reference-score difference."""
import argparse
import json
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
COLORS = {'bc': '#14679b', 's3': '#ca5018'}


def curves(root, summary, name):
    path = root / name
    if (path / 'ABORTED_BY_INTERRUPTION.txt').exists():
        raise ValueError(f'{path}: interrupted run')
    arm = summary['arms'][name]
    with np.load(path / 'trajectory.npz', allow_pickle=False) as data:
        x = data['train0_position_m'][:, 0] / 1000
        gap = data['gap_air'][:, 1]
        opening = (data['train1_velocity_mps'][:, -1] - data['train2_velocity_mps'][:, 0]) * 3.6
        terms = data['reward_terms']
        keys = data['reward_term_names'].tolist()
    if (len(x) != arm['steps'] or x[-1] < 49.6 or np.any(np.diff(x) <= 0)
            or not np.allclose(terms.sum(axis=0), [arm['terms'][key] for key in keys],
                               rtol=0, atol=1e-6)):
        raise ValueError(f'{path}: inconsistent with the verified summary or route')
    score = np.cumsum(terms[:, keys.index('speed_band')]) / 1000
    score -= score[np.searchsorted(x, 28) - 1]
    return x, gap, opening, score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    parser.add_argument('--root', type=Path,
                        default=ROOT / 'outputs/results/paired_reward_20261214')
    parser.add_argument('--seeds', nargs=2, type=int, default=(0, 1))
    args = parser.parse_args()
    report = json.loads(args.summary.read_text(encoding='utf8'))
    out = ROOT / 'outputs/sim_validation/figures/paired_reward'
    out.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({'text.color': '#132c40', 'axes.labelcolor': '#132c40',
                         'axes.spines.top': False, 'axes.spines.right': False,
                         'axes.spines.left': False, 'axes.edgecolor': '#c4cdd2',
                         'xtick.color': '#375469', 'ytick.color': '#375469',
                         'xtick.major.size': 0, 'ytick.major.size': 0})
    fig, axes = plt.subplots(3, 2, sharex=True, sharey='row', figsize=(12, 8),
                             gridspec_kw={'height_ratios': [1.25, 1, 1]})
    fig.subplots_adjust(left=.098, right=.975, bottom=.115, top=.825, hspace=.20, wspace=.09)
    fig.text(.06, .95, 'Rear clearance and cumulative reference-speed reward',
             fontsize=18, weight='bold')
    fig.text(.06, .905, 'Paired full-route evaluations  |  MAPPO seed 3, episode 15',
             fontsize=11, color='#476175')
    for col, seed in enumerate(args.seeds):
        speed = report['arms'][f'bc_e{seed}']['initial_speed_kmh']
        axes[0, col].set_title(f'Initial speed {speed:.2f} km/h', loc='left',
                               fontsize=12, weight='bold', pad=10)
        for axis in axes[:, col]:
            axis.grid(axis='y', color='#e2e8ec', lw=.8)
            axis.axvspan(30, 32, color='#f8e9c7', alpha=.65, lw=0)
            axis.axvspan(35, 40, color='#e4f1ed', alpha=.65, lw=0)
            axis.set_xlim(28, 40)
        for tag, color in COLORS.items():
            x, gap, opening, score = curves(args.root, report, f'{tag}_e{seed}')
            selected = (x >= 28) & (x <= 40)
            for row, y in enumerate((gap, opening, score)):
                axes[row, col].plot(x[selected], y[selected], color=color,
                                    lw=1.25 if row == 1 else 1.9)
            at32 = np.interp(32, x, gap)
            axes[0, col].scatter(32, at32, s=28, color=color, zorder=4)
            axes[0, col].annotate(f'{at32:.0f} m', (32, at32), xytext=(9, 1),
                                  textcoords='offset points', color=color, weight='bold')
        axes[0, col].margins(y=.15)
        axes[1, col].axhline(0, color='#415568', lw=.8, ls='--')
        axes[2, col].set_xlabel('Leader position (km)')
    for axis, label in zip(axes[:, 0], ('Middle-to-rear\nclearance (m)',
                                        'Gap opening\nspeed (km/h)',
                                        'Reference score since\nkm 28 (thousand points)')):
        axis.set_ylabel(label, labelpad=10)
    fig.legend([Line2D([0], [0], color=v, lw=3) for v in COLORS.values()], ['BC', 'MAPPO'],
               loc='upper right', bbox_to_anchor=(.98, .93), ncol=2, frameon=False)
    fig.text(.06, .027, 'Shaded sections: km 30–32 and 35–40. Positive opening speed means '
             'the middle train tail is moving faster than the rear locomotive.', color='#476175')
    fig.savefig(out / f'rear_gap_e{args.seeds[0]}_e{args.seeds[1]}.png', dpi=150)
    plt.close(fig)


if __name__ == '__main__':
    main()
