"""Bitwise comparison of two trajectory archives (performance refactor check).

Compares every array in ``trajectory.npz`` with ``np.array_equal`` and the
numeric payload of ``result.json`` exactly. Only fields that are expected to
change with source code (source hashes) may differ; they are reported, never
ignored silently.
"""
import argparse
import json
from pathlib import Path

import numpy as np

IGNORED_METADATA = {
    'source_sha256',          # code hash necessarily changes
    'collector_sha256',      # unchanged but kept separate
}


def compare_npz(old_path, new_path):
    with np.load(old_path, allow_pickle=False) as old, \
            np.load(new_path, allow_pickle=False) as new:
        old_keys, new_keys = set(old.files), set(new.files)
        if old_keys != new_keys:
            return {'insufficient': True,
                    'missing': sorted(old_keys - new_keys),
                    'extra': sorted(new_keys - old_keys)}
        rows = {}
        for key in sorted(old_keys):
            a, b = old[key], new[key]
            if a.shape != b.shape:
                rows[key] = {'equal': False, 'shape': [list(a.shape), list(b.shape)]}
                continue
            # NaN 占位（如 safe_gap_m 不可算的步）位置相同即视为一致：
            # np.array_equal 默认把 NaN != NaN 判为不等。
            equal = bool(np.array_equal(a, b, equal_nan=a.dtype.kind == 'f'))
            item = {'equal': equal}
            if not equal:
                finite = np.isfinite(a) & np.isfinite(b)
                if a.dtype.kind in 'fiu':
                    diff = np.abs(a.astype(float) - b.astype(float))
                    item['max_abs_diff'] = (float(np.max(diff[finite]))
                                            if finite.any() else None)
                item['mismatch_elements'] = int(np.count_nonzero(
                    ~(a == b) if a.dtype.kind != 'f' else
                    ~((a == b) | (np.isnan(a) & np.isnan(b)))))
            rows[key] = item
        return rows


def compare_result(old_json, new_json):
    old = json.loads(old_json.read_text(encoding='utf8'))
    new = json.loads(new_json.read_text(encoding='utf8'))
    out = {}
    out['result_equal'] = old['result'] == new['result']
    out['endpoint_equal'] = old['endpoint_m'] == new['endpoint_m']
    out['route_end_equal'] = old['route_end_m'] == new['route_end_m']
    out['args_equal'] = old['args'] == new['args']
    meta_old = {k: v for k, v in old['metadata'].items()
                if k not in IGNORED_METADATA}
    meta_new = {k: v for k, v in new['metadata'].items()
                if k not in IGNORED_METADATA}
    out['metadata_equal'] = meta_old == meta_new
    if not out['metadata_equal']:
        out['metadata_diff_keys'] = sorted(
            k for k in set(meta_old) | set(meta_new)
            if meta_old.get(k) != meta_new.get(k))
    if not out['result_equal']:
        out['result_diff'] = {
            k: [old['result'].get(k), new['result'].get(k)]
            for k in set(old['result']) | set(new['result'])
            if old['result'].get(k) != new['result'].get(k)}
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('old_dir', type=Path)
    parser.add_argument('new_dir', type=Path)
    parser.add_argument('--out', type=Path, default=None)
    args = parser.parse_args()
    arrays = compare_npz(args.old_dir / 'trajectory.npz',
                         args.new_dir / 'trajectory.npz')
    result = compare_result(args.old_dir / 'result.json',
                            args.new_dir / 'result.json')
    if isinstance(arrays, dict) and 'insufficient' in arrays:
        arrays_equal = False
    else:
        arrays_equal = all(v['equal'] for v in arrays.values())
    summary = {
        'old_dir': str(args.old_dir),
        'new_dir': str(args.new_dir),
        'bitwise_equal': bool(arrays_equal and result['result_equal']
                              and result['endpoint_equal']
                              and result['route_end_equal']
                              and result['args_equal']),
        'arrays': arrays,
        'result': result,
    }
    text = json.dumps(summary, indent=2)
    print(text)
    target = args.out or (args.new_dir / 'bitwise_compare.json')
    target.write_text(text, encoding='utf8')
    if not summary['bitwise_equal']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
