"""Same-run checkpoint recovery helpers for paired local pilots.

Only a run's own completed checkpoints (matching metadata.done_ep) are eligible.
Resume aligns both arms to the minimum completed episode, trims any ahead arm's
artifacts back to that episode, and leaves existing completed deterministic
evaluations in place.
"""
import csv
import json
import re
import shutil
from pathlib import Path

import torch

_EP_RE = re.compile(r'_ep(\d+)[._]')
_EVAL_DIR_RE = re.compile(r'fixed_ep(\d+)')
_EVAL_JSON_RE = re.compile(r'fixed_ep(\d+)\.json')
_EVAL_FILES = ('result.json', 'trajectory.npz', 'intervals.json')


def _load_meta(path):
    try:
        obj = torch.load(path, map_location='cpu', weights_only=False)
        meta = obj.get('metadata') if isinstance(obj, dict) else None
        return meta if isinstance(meta, dict) else {}
    except Exception:
        return {}


def checkpoint_for_ep(arm_dir, ep):
    """Return a completed checkpoint for this arm/episode, metadata-verified."""
    arm_dir = Path(arm_dir)
    ep = int(ep)
    for pattern in (f'mappo_fleet_ep{ep}_*.pt', f'mappo_fleet_last_ep{ep}_*.pt'):
        for path in sorted(arm_dir.glob(pattern)):
            match = _EP_RE.search(path.name)
            if not match or int(match.group(1)) != ep:
                continue
            meta = _load_meta(path)
            if meta.get('done_ep') == ep:
                return path
    return None


def latest_completed_ep(arm_dir):
    arm_dir = Path(arm_dir)
    eps = set()
    for pattern in ('mappo_fleet_ep*_*.pt', 'mappo_fleet_last_ep*_*.pt'):
        for path in arm_dir.glob(pattern):
            match = _EP_RE.search(path.name)
            if match:
                eps.add(int(match.group(1)))
    for ep in sorted(eps, reverse=True):
        if checkpoint_for_ep(arm_dir, ep) is not None:
            return ep
    return 0


def history_rows(arm_dir):
    files = list((Path(arm_dir) / 'results').glob('train_history_*.csv'))
    if len(files) != 1:
        return -1
    with files[0].open(encoding='utf-8', newline='') as f:
        return sum(1 for _ in csv.DictReader(f))


def eval_complete(arm_dir, name):
    arm_dir = Path(arm_dir)
    report = arm_dir / 'eval' / f'{name}.json'
    out = arm_dir / 'eval' / name
    if not report.is_file() or not out.is_dir():
        return False
    if not all((out / f).is_file() for f in _EVAL_FILES):
        return False
    try:
        payload = json.loads(report.read_text())
        m = payload['results']['decompose_M1_rl']
    except Exception:
        return False
    return bool(
        payload.get('completed')
        and 0 < m.get('peak_coupler_kN', 0) <= 1500
        and m.get('band_rate', 0) >= 0.90
        and m.get('rear_end_steps', 1) == 0
        and m.get('gap_min_m', 0) > 0)


def _truncate_csv(path, ep):
    lines = path.read_text(encoding='utf-8').splitlines(keepends=True)
    if not lines:
        return
    kept = [lines[0]]
    for line in lines[1:]:
        if not line.strip():
            continue
        try:
            number = int(next(csv.reader([line]))[0])
        except Exception:
            kept.append(line)
            continue
        if number <= ep:
            kept.append(line)
    path.write_text(''.join(kept), encoding='utf-8')


def truncate_arm_to_ep(arm_dir, ep):
    """Drop artifacts strictly after completed episode ep for one arm."""
    arm_dir = Path(arm_dir)
    ep = int(ep)
    results = arm_dir / 'results'
    for path in sorted(results.glob('train_*.csv')):
        if path.is_file():
            _truncate_csv(path, ep)
    decisions = results / 'decisions'
    if decisions.is_dir():
        for folder in decisions.glob('ep*'):
            match = re.fullmatch(r'ep(\d+)', folder.name)
            if match and int(match.group(1)) > ep:
                shutil.rmtree(folder, ignore_errors=True)
    for pattern in ('mappo_fleet_ep*_*.pt', 'mappo_fleet_last_ep*_*.pt'):
        for path in arm_dir.glob(pattern):
            match = _EP_RE.search(path.name)
            if match and int(match.group(1)) > ep:
                path.unlink()
    for path in arm_dir.glob('mappo_fleet_best_*.pt'):
        meta = _load_meta(path)
        done = meta.get('done_ep')
        if done is not None and int(done) > ep:
            path.unlink()
    eval_dir = arm_dir / 'eval'
    if eval_dir.is_dir():
        for entry in list(eval_dir.iterdir()):
            match = _EVAL_DIR_RE.fullmatch(entry.name)
            if match and int(match.group(1)) > ep:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink()
                continue
            match = _EVAL_JSON_RE.fullmatch(entry.name)
            if match and int(match.group(1)) > ep:
                entry.unlink()


def prepare_resume(root, arms):
    """Validate and align a paired run to its common completed episode."""
    root = Path(root)
    if (root / 'FINISHED').exists():
        raise RuntimeError('run is already FINISHED; refusing to resume')
    eps = {}
    for arm in arms:
        arm_dir = root / arm
        if not arm_dir.is_dir():
            raise RuntimeError(f'{arm}: arm directory missing')
        rows = history_rows(arm_dir)
        latest = latest_completed_ep(arm_dir)
        if latest < 1:
            raise RuntimeError(
                f'{arm}: no completed RL checkpoint (episode>=1); BC-stage interruption '
                'cannot be resumed from the current checkpoint format')
        if rows != latest:
            raise RuntimeError(
                f'{arm}: train_history rows={rows} does not match latest checkpoint ep={latest}')
        eps[arm] = latest
    common = min(eps.values())
    if common >= 20:
        raise RuntimeError(
            f'both arms already completed {common}/20 updates; no RL resume needed '
            '(finalization/eval repair must be handled separately)')
    sources = {}
    for arm in arms:
        arm_dir = root / arm
        ckpt = checkpoint_for_ep(arm_dir, common)
        if ckpt is None:
            raise RuntimeError(f'{arm}: own checkpoint for episode {common} missing')
        truncate_arm_to_ep(arm_dir, common)
        if history_rows(arm_dir) != common:
            raise RuntimeError(f'{arm}: history alignment failed at ep={common}')
        sources[arm] = ckpt.name
    for path in root.glob('eval_done.ep*.json'):
        match = re.search(r'eval_done\.ep(\d+)\.', path.name)
        if match and int(match.group(1)) > common:
            path.unlink()
    for arm in arms:
        if not eval_complete(root / arm, 'bc'):
            raise RuntimeError(f'{arm}: completed BC evaluation is missing; cannot resume')
    if not eval_complete(root / arms[0], 'rule'):
        raise RuntimeError(f'{arms[0]}: completed rule evaluation is missing; cannot resume')
    missing = []
    for ep in range(5, common + 1, 5):
        for arm in arms:
            if not eval_complete(root / arm, f'fixed_ep{ep:02d}'):
                missing.append([arm, ep])
    return {
        'common_ep': common,
        'latest_before': eps,
        'sources': sources,
        'missing_evals': missing,
    }
