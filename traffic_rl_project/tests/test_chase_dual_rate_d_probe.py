"""Synthetic unit tests for the D1-D3 probe judges (independent of archives).

Covers:
  * strict comparator negative cases;
  * D1 process-table parsing (self PID vs other probe/training/eval),
    legacy reference byte verification, no import of wrong reference, and
    fail-fast entry call counts;
  * D2 arm completeness/required fields/shapes/finiteness/order checks and
    first-error reporting;
  * D3 per-event order/request/decode/shape checks and strict positive/zero
    force constraints (truncated arrays, missing fields, +1 N tail force).
"""
import copy
import hashlib

import numpy as np
import pytest

from scripts.probes import chase_dual_rate_d_probe as probe


# ---------------------------------------------------------------------------
# comparator
# ---------------------------------------------------------------------------
def test_strict_comparator_rejects_negative_cases():
    negatives = [
        (np.asarray([np.nan]), np.asarray([1.0])),
        (np.asarray([np.nan]), np.asarray([np.nan])),
        (np.asarray([np.inf]), np.asarray([np.inf])),
        (np.zeros((2, 2)), np.zeros(4)),
        (None, None),
        (np.asarray([], dtype=float), np.asarray([], dtype=float)),
        ({'a': np.asarray([1.0])},
         {'a': np.asarray([1.0]), 'b': np.asarray([1.0])}),
        ([], []),
        ({'ti': 0, 'ab_branch': ['neutral']},
         {'ti': 0, 'ab_branch': ['other']}),
    ]
    for left, right in negatives:
        res = probe.compare_values(left, right)
        assert not res['equal'], (left, right)
        assert res['first_diff'] is not None
    positive = probe.compare_values(
        {'a': np.asarray([1.0, 2.0])},
        {'a': np.asarray([1.0, 2.0])})
    assert positive['equal'] and positive['first_diff'] is None
    diff = probe.compare_values(
        {'a': np.asarray([1.0, 2.0])},
        {'a': np.asarray([1.0, 3.0])})
    assert not diff['equal']
    assert diff['first_diff']['path'] == 'root.a[1]'
    assert diff['first_diff']['left'] == 2.0
    assert diff['first_diff']['right'] == 3.0


# ---------------------------------------------------------------------------
# D1 process table / legacy reference / entry fail-fast
# ---------------------------------------------------------------------------
def _synthetic_d1(monkeypatch, tmp_path):
    h1 = tmp_path / 'h1_experiment.yaml'
    h1.write_text('env_cfg: {}\n', encoding='utf-8')
    h1_sha = hashlib.sha256(h1.read_bytes()).hexdigest()
    ref_bytes = b'# synthetic legacy wrapper fixture\n'
    ref = tmp_path / 'reference_legacy.py'
    ref.write_bytes(ref_bytes)
    ref_sha = hashlib.sha256(ref_bytes).hexdigest()
    monkeypatch.setattr(probe, 'H1_YAML', h1)
    monkeypatch.setattr(probe, 'H1_YAML_SHA256', h1_sha)
    monkeypatch.setattr(probe, 'INPUT_FILES', [])
    reader = lambda commit, rel: ref_bytes  # noqa: E731
    return ref, ref_sha, reader


def test_process_table_scanner_and_unavailable(monkeypatch, tmp_path):
    own = 111111
    self_line = f'{own} python scripts/probes/chase_dual_rate_d_probe.py --x'
    other_probe = '222222 python scripts/probes/chase_dual_rate_d_probe.py --x'
    training = '333333 python run_training.py --experiment x.yaml'
    evaluate = '444444 python scripts/evaluation/evaluate_decompose.py --x'
    module_evaluate = (
        '555555 python -m src.evaluation.evaluate_decompose --mode decompose_m1')
    active = probe._active_training_processes(
        process_table='\n'.join(
            [self_line, other_probe, training, evaluate, module_evaluate]),
        own_pid=own)
    assert active == [other_probe, training, evaluate, module_evaluate]
    assert probe._active_training_processes(
        process_table=self_line, own_pid=own) == []
    # Empty, header-only and unparseable tables are unavailable, not clean.
    assert probe._active_training_processes(
        process_table='', own_pid=own) is None
    assert probe._active_training_processes(
        process_table='PID COMMAND\n', own_pid=own) is None
    assert probe._active_training_processes(
        process_table='not-a-pid python run_training.py\n',
        own_pid=own) is None

    def _fail():
        raise RuntimeError('ps unavailable')

    assert probe._active_training_processes(
        process_table=None, own_pid=own, ps_runner=_fail) is None


def test_legacy_reference_verify_and_blocked_import(monkeypatch, tmp_path):
    ref, ref_sha, reader = _synthetic_d1(monkeypatch, tmp_path)
    good = probe.verify_legacy_reference(
        ref, expected_sha=ref_sha, git_reader=reader)
    assert good['verified'] and good['hash_match'] and good['git_bytes_match']
    bad = tmp_path / 'bad_reference.py'
    bad.write_bytes(ref.read_bytes() + b'#tamper\n')
    bad_res = probe.verify_legacy_reference(
        bad, expected_sha=ref_sha, git_reader=reader)
    assert not bad_res['verified']
    assert 'legacy_reference_hash_mismatch' in bad_res['errors']
    assert 'legacy_reference_git_bytes_mismatch' in bad_res['errors']
    sentinel = tmp_path / 'imported.txt'
    malicious = tmp_path / 'malicious.py'
    malicious.write_text(
        'from pathlib import Path\n'
        f'Path({str(sentinel)!r}).write_text("imported")\n', encoding='utf-8')
    cls, mod = probe._load_legacy_env_class(malicious)
    assert cls is None and mod is None and not sentinel.exists()


def test_entry_call_counts_fail_fast(monkeypatch, tmp_path):
    ref, ref_sha, reader = _synthetic_d1(monkeypatch, tmp_path)
    own = 111111
    self_line = f'{own} python scripts/probes/chase_dual_rate_d_probe.py --x'
    other_probe = '222222 python scripts/probes/chase_dual_rate_d_probe.py --x'
    bad_ref = tmp_path / 'wrong_reference.py'
    bad_ref.write_bytes(b'wrong bytes\n')

    def _fail():
        raise RuntimeError('ps unavailable')

    scenarios = {
        'process_conflict': dict(
            legacy_env_path=str(ref), process_table=self_line + '\n' + other_probe,
            own_pid=own, git_reader=reader, legacy_expected_sha=ref_sha),
        'process_unavailable': dict(
            legacy_env_path=str(ref), ps_runner=_fail, own_pid=own,
            git_reader=reader, legacy_expected_sha=ref_sha),
        'wrong_reference': dict(
            legacy_env_path=str(bad_ref), process_table=self_line, own_pid=own,
            git_reader=reader, legacy_expected_sha=ref_sha),
    }
    for name, kwargs in scenarios.items():
        calls = {'D2': 0, 'D3': 0}

        def _d1_fn(basis, lg, _kwargs=kwargs):
            return probe.d1_preflight(basis, **_kwargs)

        def _d2_fn(lg, _calls=calls):
            _calls['D2'] += 1
            return {'pass': True}

        def _d3_fn(_calls=calls):
            _calls['D3'] += 1
            return {'pass': True}

        p = probe.run_pipeline(
            'synthetic basis', d1_fn=_d1_fn, d2_fn=_d2_fn, d3_fn=_d3_fn)
        assert not p['D1']['pass'], name
        assert p['skipped_stages'] == ['D2', 'D3'], name
        assert calls == {'D2': 0, 'D3': 0}, name

    # clean synthetic preflight passes using actual process table and hash/git checks
    clean = probe.d1_preflight(
        'synthetic basis', str(ref), process_table=self_line, own_pid=own,
        git_reader=reader, legacy_expected_sha=ref_sha)
    assert clean['pass'], clean['checks']
    # D2 failure skips D3 (actual D2 judge, synthetic mutated records)
    calls = {'D2': 0, 'D3': 0}
    cfg = _syn_cfg()
    bad_records = _syn_d2_records()
    bad_records['legacy_old_path'] = bad_records['legacy_old_path'][:-1]

    def _d1_clean(basis, lg):
        return probe.d1_preflight(
            basis, str(ref), process_table=self_line, own_pid=own,
            git_reader=reader, legacy_expected_sha=ref_sha)

    def _d2_fail(lg):
        calls['D2'] += 1
        res = probe.evaluate_d2_records(bad_records, steps=4, env_cfg=cfg)
        res['stage'] = 'D2'
        return res

    def _d3_count():
        calls['D3'] += 1
        return {'pass': True}

    p = probe.run_pipeline(
        'synthetic basis', d1_fn=_d1_clean, d2_fn=_d2_fail, d3_fn=_d3_count)
    assert not p['D2']['pass']
    assert p['skipped_stages'] == ['D3']
    assert calls == {'D2': 1, 'D3': 0}


def test_h1_config_derivation_only_adds_fast_keys(monkeypatch):
    raw = {'env_cfg': {
        'follower_traction_handoff': True, 'num_trains': 3,
        'consist_preset': '10kt_1plus0',
    }}
    monkeypatch.setattr(probe, '_h1_raw', lambda: raw)
    derived, original, changed = probe._derive_h1_config('learned')
    assert original['follower_traction_handoff'] is True
    assert set(changed) == {
        'follower_chase_fast_policy', 'follower_chase_fast_supply'}
    assert derived['follower_chase_fast_policy'] is True
    assert derived['follower_chase_fast_supply'] == 'learned'
    for key in original:
        if key not in changed:
            assert derived[key] == original[key]


# ---------------------------------------------------------------------------
# D2 synthetic records and judge
# ---------------------------------------------------------------------------
def _syn_cfg():
    return {
        'consist_preset': '10kt_1plus0', 'num_trains': 3,
        'formation_relative_speed_obs': False, 'decompose': 'loco_ed_ab',
        'v_min': 11.111, 'v_max': 75.0 / 3.6,
    }


def _syn_d2_arm(steps=4, n_veh=101):
    records = [{
        'reset_obs': np.zeros((3, 12), dtype=float),
        'reset_state': {
            'steps': 0, 'safety_events_env': 0,
            'trains': [
                {'pos': np.zeros(n_veh), 'vel': np.zeros(n_veh),
                 'tractive_n': None, 'ed_n': None, 'air_n': None}
                for _ in range(3)
            ],
        },
    }]
    for s in range(1, steps + 1):
        audit = []
        for ti in range(3):
            audit.append({
                'ti': ti,
                'baseline_ed': [0.0], 'requested_ed': [0.0],
                'controller_final_ed': [0.0], 'env_final_ed': [0.0],
                'baseline_ab': [0.0], 'ab_branch': ['neutral'],
                'env_final_ab': [0.0], 'clip_mask': [False],
                'coord_traction': 0.0, 'grade_permille': 0.0,
            })
        records.append({
            'obs': np.zeros((3, 12), dtype=float), 'reward': 0.0,
            'terminated': False, 'truncated': False,
            'executed_actions': np.zeros((3, 2), dtype=float),
            'ed_audit': audit,
            'state': {
                'steps': s, 'safety_events_env': 0,
                'trains': [
                    {'pos': np.zeros(n_veh), 'vel': np.zeros(n_veh),
                     'tractive_n': np.zeros(n_veh),
                     'ed_n': np.zeros(n_veh), 'air_n': np.zeros(n_veh)}
                    for _ in range(3)
                ],
            },
            'has_fast_events': False,
        })
    return records


def _syn_d2_records():
    return {arm: _syn_d2_arm()
            for arm in ('default', 'explicit_off', 'legacy_old_path')}


def test_d2_audit_fields_accept_json_and_native_arrays():
    cfg = _syn_cfg()
    for representation in ('list', 'numpy'):
        records = _syn_d2_records()
        if representation == 'numpy':
            for arm in records.values():
                for rec in arm[1:]:
                    for row in rec['ed_audit']:
                        row['ab_branch'] = np.asarray(
                            row['ab_branch'], dtype='U16')
                        row['clip_mask'] = np.asarray(
                            row['clip_mask'], dtype=bool)
        res = probe.evaluate_d2_records(records, steps=4, env_cfg=cfg)
        assert res['pass'], (representation, res['first_error'])


def test_d2_audit_fields_reject_bad_values():
    cfg = _syn_cfg()
    cases = {
        'branch_missing': lambda r: [
            r[a][1]['ed_audit'][0].pop('ab_branch') for a in r],
        'branch_empty': lambda r: [
            r[a][1]['ed_audit'][0].__setitem__(
                'ab_branch', np.asarray([], dtype='U16')) for a in r],
        'branch_wrong_dim': lambda r: [
            r[a][1]['ed_audit'][0].__setitem__(
                'ab_branch', np.asarray([['neutral']], dtype='U16'))
            for a in r],
        'branch_wrong_len': lambda r: [
            r[a][1]['ed_audit'][0].__setitem__(
                'ab_branch', ['neutral', 'extra']) for a in r],
        'branch_wrong_type': lambda r: [
            r[a][1]['ed_audit'][0].__setitem__(
                'ab_branch', np.asarray([1.0])) for a in r],
        'clip_missing': lambda r: [
            r[a][1]['ed_audit'][0].pop('clip_mask') for a in r],
        'clip_empty': lambda r: [
            r[a][1]['ed_audit'][0].__setitem__(
                'clip_mask', np.asarray([], dtype=bool)) for a in r],
        'clip_wrong_dim': lambda r: [
            r[a][1]['ed_audit'][0].__setitem__(
                'clip_mask', np.asarray([[True]], dtype=bool)) for a in r],
        'clip_wrong_type': lambda r: [
            r[a][1]['ed_audit'][0].__setitem__(
                'clip_mask', np.asarray([np.nan])) for a in r],
    }
    for name, mutate in cases.items():
        records = _syn_d2_records()
        mutate(records)
        res = probe.evaluate_d2_records(records, steps=4, env_cfg=cfg)
        assert not res['pass'], name
        assert res['first_error'] is not None, name


def test_d2_synthetic_positive_and_negative_cases():
    cfg = _syn_cfg()
    res = probe.evaluate_d2_records(_syn_d2_records(), steps=4, env_cfg=cfg)
    assert res['pass'], res['first_error']

    negatives = {
        'legacy_missing_step': lambda r: r.__setitem__(
            'legacy_old_path', r['legacy_old_path'][:-1]),
        'all_arms_ed_n_none': lambda r: [
            r[a][1]['state']['trains'][1].__setitem__('ed_n', None)
            for a in r],
        'all_arms_air_n_empty': lambda r: [
            r[a][1]['state']['trains'][2].__setitem__('air_n', []) for a in r],
        'all_arms_audit_missing_column': lambda r: [
            r[a][1]['ed_audit'].pop() for a in r],
        'all_arms_audit_field_missing': lambda r: [
            r[a][1]['ed_audit'][1].pop('env_final_ed') for a in r],
        'all_arms_state_none': lambda r: [
            r[a][1]['state']['trains'][0].__setitem__('pos', None)
            for a in r],
        'all_arms_obs_shape': lambda r: [
            r[a][1].__setitem__('obs', np.zeros((3, 11))) for a in r],
        'all_arms_state_order': lambda r: [
            r[a][1]['state'].__setitem__('steps', 9) for a in r],
    }
    for name, mutate in negatives.items():
        rec = _syn_d2_records()
        mutate(rec)
        res = probe.evaluate_d2_records(rec, steps=4, env_cfg=cfg)
        assert not res['pass'], name
        assert res['first_error'] is not None, name


# ---------------------------------------------------------------------------
# D3 synthetic events and judge
# ---------------------------------------------------------------------------
def _syn_event(origin, scenario, arm, step, ti, b, vreq, coord,
               ctrl=0.0, env_ed=0.0, actual=0.0, ed_force=-100.0,
               air_force=-10.0, coupler_force=50.0, safety=None,
               actions_modified=False, n_veh=101, n_cpl=100):
    vmin, vmax = 11.111, 75.0 / 3.6
    clip = float(np.clip(vreq, vmin, vmax))
    decoded = coord if b == 0 else max(coord, clip - vmin)
    ev = {
        'step': step, 'ti': ti, 'column': 'middle' if ti == 1 else 'tail',
        'obs_fields': list(probe.FAST_CHASE_OBS_FIELDS),
        'obs': [0.0] * probe.FAST_CHASE_OBS_DIM,
        'obs_detail': {'x': 1.0},
        'b': int(b), 'v_req_mps': float(vreq),
        'v_req_clipped_mps': None if b == 0 else clip,
        'coord_vmin_adj': float(coord),
        'decoded_v_bound_min': float(decoded),
        'controller_baseline_ed': [float(ctrl)],
        'controller_baseline_ab': [0.0],
        'controller_final_ed': [float(ctrl)],
        'env_final_ed': [float(env_ed)],
        'env_final_ab': [0.0],
        'actual_loco_ed': [float(actual)],
        'actions_modified': bool(actions_modified),
        'ab_safety_vetoed': False,
        'safety_events': list(safety or []),
        'actual_tractive_n': [0.0] * n_veh,
        'actual_ed_n': [float(ed_force)] * n_veh,
        'actual_air_n': [float(air_force)] * n_veh,
        'actual_coupler_interface_n': [float(coupler_force)] * n_cpl,
        'event_origin': origin,
    }
    if scenario is not None:
        ev.update({'scenario': scenario, 'arm': arm,
                   'scenario_step': step, 'fork_ti': None})
    return ev


def _syn_d3_data():
    vmin, vmax = 11.111, 75.0 / 3.6
    off = {'b': 0, 'v_req_mps': 15.0}
    mid = {'b': 1, 'v_req_mps': vmin + 5.0}
    top = {'b': 1, 'v_req_mps': vmax}
    specs = {
        'open': dict(fork_step=0, fork_ti=1, prefix=off, base=off, variant=mid),
        'amplitude': dict(fork_step=0, fork_ti=1, prefix=off, base=mid,
                          variant=top),
        'revoke': dict(fork_step=0, fork_ti=1, prefix=off, base=mid,
                       variant=off),
        'protection_override': dict(fork_step=0, fork_ti=1, prefix=off,
                                    base=mid, variant=top),
        'tail_canceled_at_controller': dict(fork_step=0, fork_ti=2, prefix=off,
                                            base=off, variant=mid),
    }
    events = []
    meta = {}
    for name, spec in specs.items():
        fstep, fti = spec['fork_step'], spec['fork_ti']
        tables = {'base': {}, 'variant': {}}
        for arm in ('base', 'variant'):
            req_fork = spec[arm]
            for s in range(fstep + 1):
                for ti in (1, 2):
                    req = req_fork if (s == fstep and ti == fti) \
                        else spec['prefix']
                    tables[arm][f'{s},{ti}'] = req
                    req_use = req
                    if name == 'open':
                        actual, ed_f = (0.5, -100.0) if arm == 'base' \
                            else (0.4, -80.0)
                        ctrl = env_ed = actual
                        safety = []
                        modified = False
                    elif name == 'amplitude':
                        actual, ed_f = (0.4, -80.0) if arm == 'base' \
                            else (0.0, 0.0)
                        ctrl = env_ed = actual
                        safety = []
                        modified = False
                    elif name == 'revoke':
                        actual, ed_f = (0.4, -80.0) if arm == 'base' \
                            else (0.5, -100.0)
                        ctrl = env_ed = actual
                        safety = []
                        modified = False
                    elif name == 'protection_override':
                        ctrl = (0.6015586 if arm == 'base' else 0.0)
                        env_ed = ctrl
                        actual, ed_f = 0.75, -75.0
                        safety = ['etcs_permitted']
                        modified = True
                    else:  # tail canceled at controller
                        ti_eff = ti
                        if ti_eff == 1:
                            req_use = spec['prefix']
                        ctrl = env_ed = 0.0
                        actual, ed_f = 0.75, -75.0
                        safety = ['etcs_permitted']
                        modified = True
                    ev = _syn_event(
                        'scripted_injection', name, arm, s, ti,
                        req_use['b'], req_use['v_req_mps'], 0.001,
                        ctrl=ctrl, env_ed=env_ed, actual=actual,
                        ed_force=ed_f, air_force=-10.0,
                        coupler_force=50.0, safety=safety,
                        actions_modified=modified)
                    if name == 'tail_canceled_at_controller' and ti == 2:
                        ev['fork_ti'] = fti
                        if arm == 'base':
                            ev['b'] = 0
                            ev['v_req_mps'] = 15.0
                            ev['v_req_clipped_mps'] = None
                            ev['decoded_v_bound_min'] = 0.001
                        else:
                            ev['b'] = 1
                            ev['v_req_mps'] = (vmin + 5.0)
                            ev['v_req_clipped_mps'] = vmin + 5.0
                            ev['decoded_v_bound_min'] = 5.0
                    if ev.get('fork_ti') is None:
                        ev['fork_ti'] = fti
                    events.append(ev)
        meta[name] = {
            'fork_step': fstep, 'fork_ti': fti,
            'prefix_request': spec['prefix'],
            'base_request': spec['base'],
            'variant_request': spec['variant'],
            'base_request_table': tables['base'],
            'variant_request_table': tables['variant'],
            'fork_prestep_check': {'equal': True},
        }
    for origin in ('real_fast_network', 'rule_provider'):
        for s in range(4):
            for ti in (1, 2):
                events.append(_syn_event(
                    origin, None, None, s, ti, 0, 15.0, 0.001,
                    ctrl=0.2, env_ed=0.2, actual=0.2, ed_force=-50.0))
    return events, meta


def _find_syn_event(events, scenario, arm, step=0, ti=1):
    return next(e for e in events
                if e.get('scenario') == scenario and e.get('arm') == arm
                and int(e['step']) == step and int(e['ti']) == ti)


def test_d3_synthetic_positive_and_negative_cases():
    cfg = _syn_cfg()
    events, meta = _syn_d3_data()
    res = probe.judge_d3_events(copy.deepcopy(events), copy.deepcopy(meta), cfg)
    assert res['pass'], res['first_error']

    def run_negative(mutator):
        evs = copy.deepcopy(events)
        m = copy.deepcopy(meta)
        mutator(evs, m)
        return probe.judge_d3_events(evs, m, cfg)

    # truncated air array in open
    def trunc_open(evs, m):
        ev = _find_syn_event(evs, 'open', 'variant')
        ev['actual_air_n'] = ev['actual_air_n'][:-1]

    assert not run_negative(trunc_open)['pass']

    # truncated air array in protection override
    def trunc_protect(evs, m):
        ev = _find_syn_event(evs, 'protection_override', 'variant')
        ev['actual_air_n'] = ev['actual_air_n'][:-1]

    assert not run_negative(trunc_protect)['pass']

    # tail variant electric force +1 N must fail
    def tail_plus_one(evs, m):
        ev = _find_syn_event(evs, 'tail_canceled_at_controller', 'variant',
                             ti=2)
        ev['actual_ed_n'] = [ev['actual_ed_n'][0] + 1.0] + ev['actual_ed_n'][1:]

    assert not run_negative(tail_plus_one)['pass']

    # open all four forces equal must fail positive constraint
    def open_forces_equal(evs, m):
        b = _find_syn_event(evs, 'open', 'base')
        v = _find_syn_event(evs, 'open', 'variant')
        for key in probe.D3_FORCE_FIELDS:
            v[key] = copy.deepcopy(b[key])

    assert not run_negative(open_forces_equal)['pass']

    # missing field / None / wrong decode / wrong request / wrong order/count
    def missing_field(evs, m):
        _find_syn_event(evs, 'open', 'variant').pop('actual_air_n')

    assert not run_negative(missing_field)['pass']

    def none_field(evs, m):
        _find_syn_event(evs, 'protection_override', 'variant')[
            'actual_air_n'] = None

    assert not run_negative(none_field)['pass']

    def wrong_decode(evs, m):
        ev = _find_syn_event(evs, 'protection_override', 'variant')
        ev['decoded_v_bound_min'] = float(ev['decoded_v_bound_min']) + 1.0

    assert not run_negative(wrong_decode)['pass']

    def wrong_request(evs, m):
        ev = _find_syn_event(evs, 'open', 'base')
        ev['v_req_mps'] = 15.5

    assert not run_negative(wrong_request)['pass']

    def delete_event(evs, m):
        idx = next(i for i, e in enumerate(evs)
                   if e.get('scenario') == 'open' and e.get('arm') == 'base')
        evs.pop(idx)

    assert not run_negative(delete_event)['pass']

    def wrong_order(evs, m):
        idx = next(i for i, e in enumerate(evs)
                   if e.get('scenario') == 'amplitude'
                   and e.get('arm') == 'base')
        evs[idx], evs[idx + 1] = evs[idx + 1], evs[idx]

    assert not run_negative(wrong_order)['pass']


@pytest.mark.parametrize('mutation', [
    'missing_force', 'none_force', 'empty_force', 'nan_force',
    'none_loco_ed', 'empty_loco_ed', 'missing_obs_detail',
])
def test_event_validation_rejects_incomplete_records(mutation):
    ev = _syn_event('rule_provider', None, None, 0, 1, 1, 16.0, 0.0,
                    ctrl=0.5, env_ed=0.5, actual=0.5, n_veh=101,
                    n_cpl=100)
    cfg = _syn_cfg()
    shapes = probe._expected_env_shapes(cfg)
    assert probe._validate_d3_event(ev, 0, shapes, cfg['v_min'],
                                    cfg['v_max']) == []
    if mutation == 'missing_force':
        ev.pop('actual_ed_n')
    elif mutation == 'none_force':
        ev['actual_tractive_n'] = None
    elif mutation == 'empty_force':
        ev['actual_air_n'] = []
    elif mutation == 'nan_force':
        ev['actual_ed_n'] = [float('nan')] * len(ev['actual_ed_n'])
    elif mutation == 'none_loco_ed':
        ev['actual_loco_ed'] = None
    elif mutation == 'empty_loco_ed':
        ev['actual_loco_ed'] = []
    elif mutation == 'missing_obs_detail':
        ev.pop('obs_detail')
    assert probe._validate_d3_event(ev, 0, shapes, cfg['v_min'],
                                    cfg['v_max']), mutation


def test_request_tables_only_one_point_differs():
    base = {}
    variant = {}
    for s in range(4):
        for ti in (1, 2):
            req = {'b': 0, 'v_req_mps': 15.0}
            base[f'{s},{ti}'] = dict(req)
            variant[f'{s},{ti}'] = dict(req)
    variant['3,1'] = {'b': 1, 'v_req_mps': 16.111}
    diff = [k for k in sorted(base) if base[k] != variant[k]]
    assert diff == ['3,1']


def test_d3_strict_integer_validation_before_conversion():
    cfg = _syn_cfg()
    events, meta = _syn_d3_data()
    res = probe.judge_d3_events(copy.deepcopy(events), copy.deepcopy(meta), cfg)
    assert res['pass'], res['first_error']

    def run(mutator):
        evs = copy.deepcopy(events)
        m = copy.deepcopy(meta)
        mutator(evs, m)
        return probe.judge_d3_events(evs, m, cfg)

    def set_b(evs, m):
        _find_syn_event(evs, 'open', 'variant')['b'] = 1.5

    def set_bool_b(evs, m):
        _find_syn_event(evs, 'open', 'variant')['b'] = True

    def set_step_float(evs, m):
        _find_syn_event(evs, 'open', 'variant')['step'] = 0.0

    def set_ti_float(evs, m):
        _find_syn_event(evs, 'open', 'variant')['ti'] = 1.0

    def set_scenario_step_float(evs, m):
        _find_syn_event(evs, 'open', 'variant')['scenario_step'] = 0.0

    def set_event_fork_ti_float(evs, m):
        _find_syn_event(evs, 'open', 'variant')['fork_ti'] = 1.0

    def set_meta_request_b_float(evs, m):
        m['open']['prefix_request']['b'] = 1.5

    def set_meta_fork_ti_float(evs, m):
        m['open']['fork_ti'] = 1.5

    def set_meta_fork_step_float(evs, m):
        m['open']['fork_step'] = 0.0

    for name, mutate in (
            ('event_b_float', set_b),
            ('event_b_bool', set_bool_b),
            ('event_step_float', set_step_float),
            ('event_ti_float', set_ti_float),
            ('event_scenario_step_float', set_scenario_step_float),
            ('event_fork_ti_float', set_event_fork_ti_float),
            ('meta_request_b_float', set_meta_request_b_float),
            ('meta_fork_ti_float', set_meta_fork_ti_float),
            ('meta_fork_step_float', set_meta_fork_step_float)):
        bad = run(mutate)
        assert not bad['pass'], name
        assert bad['first_error'] is not None, name


def test_d3_rule_provider_truncated_event_fails():
    cfg = _syn_cfg()
    events, meta = _syn_d3_data()
    target = next(e for e in events
                  if e.get('event_origin') == 'rule_provider')
    target['actual_air_n'] = target['actual_air_n'][:-1]
    res = probe.judge_d3_events(events, meta, cfg)
    assert not res['pass']
    assert res['first_error']['path'].endswith('actual_air_n')
    assert 'shape_mismatch' in res['first_error']['reason']


def _runtime_like_d2_records(records):
    records = copy.deepcopy(records)
    for arm in records.values():
        for rec in arm:
            if 'ed_audit' not in rec:
                continue
            for row in rec['ed_audit']:
                for key, val in list(row.items()):
                    if isinstance(val, list):
                        dtype = ('U16' if key == 'ab_branch'
                                 else (bool if key == 'clip_mask' else None))
                        row[key] = np.asarray(val, dtype=dtype)
    return records


def _syn_probe_scenario(spec, slow_actions=None, seeds=None):
    name = spec['name']
    fstep = int(spec['fork_step'])
    fti = int(spec['fork_ti'])
    prefix = spec['prefix_request']
    base_req = spec['base_request']
    variant_req = spec['variant_request']

    def outputs(arm, s, ti):
        is_ctrl = (s == fstep and ti == fti)
        if name in ('open', 'amplitude', 'revoke'):
            if not is_ctrl:
                return dict(ctrl=0.5, env_ed=0.5, actual=0.5,
                            ed_force=-100.0, safety=[], modified=False)
            if name == 'open':
                actual, ed_force = ((0.5, -100.0) if arm == 'base'
                                    else (0.4, -80.0))
            elif name == 'amplitude':
                actual, ed_force = ((0.4, -80.0) if arm == 'base'
                                    else (0.0, 0.0))
            else:
                actual, ed_force = ((0.4, -80.0) if arm == 'base'
                                    else (0.5, -100.0))
            return dict(ctrl=actual, env_ed=actual, actual=actual,
                        ed_force=ed_force, safety=[], modified=False)
        if name == 'protection_override':
            ctrl = (0.6015586 if (not is_ctrl or arm == 'base') else 0.0)
            return dict(ctrl=ctrl, env_ed=ctrl, actual=0.75,
                        ed_force=-75.0, safety=['etcs_permitted'],
                        modified=True)
        return dict(ctrl=0.0, env_ed=0.0, actual=0.75, ed_force=-75.0,
                    safety=['etcs_permitted'], modified=True)

    events_by = {}
    tables = {'base': {}, 'variant': {}}
    steps_data = {'base': [], 'variant': []}
    for arm in ('base', 'variant'):
        for s in range(fstep + 1):
            step_evs = []
            for ti in (1, 2):
                if s == fstep and ti == fti:
                    req = variant_req if arm == 'variant' else base_req
                else:
                    req = prefix
                out = outputs(arm, s, ti)
                ev = _syn_event(
                    'scripted_injection', name, arm, s, ti,
                    req['b'], req['v_req_mps'], 0.001,
                    ctrl=out['ctrl'], env_ed=out['env_ed'],
                    actual=out['actual'], ed_force=out['ed_force'],
                    safety=out['safety'],
                    actions_modified=out['modified'])
                ev['fork_ti'] = fti
                ev['scenario_step'] = s
                events_by[(arm, s, ti)] = ev
                step_evs.append(ev)
                tables[arm][f'{s},{ti}'] = {
                    'b': int(req['b']), 'v_req_mps': float(req['v_req_mps'])}
            steps_data[arm].append({'step': s, 'events': step_evs})
    paired = {}
    flags = {}
    for ti in (1, 2):
        same = bool(ti == fti or fti == 2)
        flags[str(ti)] = same
        paired[str(ti)] = probe._paired_event_diff(
            events_by[('base', fstep, ti)],
            events_by[('variant', fstep, ti)], same)
    classification = probe._classify_pair(paired[str(fti)])
    key = f'{fstep},{fti}'
    return {
        'name': name,
        'description': spec['description'],
        'provider_kind': 'scripted_injection',
        'fork_step': fstep,
        'fork_ti': fti,
        'prefix_request': copy.deepcopy(prefix),
        'base_request': copy.deepcopy(base_req),
        'variant_request': copy.deepcopy(variant_req),
        'request_diff_keys': [key],
        'expected_request_diff_key': key,
        'slow_actions': (probe._jsonable(slow_actions)
                         if slow_actions is not None else []),
        'seeds': dict(seeds or {}),
        'prefork_checks': [{'step': -1, 'equal': True}],
        'fork_prestep_check': {'step': fstep, 'equal': True},
        'prefix_state_digests': {},
        'paired_events': paired,
        'paired_same_state_flags': flags,
        'classification': classification,
        'structural_checks': {
            'prefork_prefix_equal': True,
            'fork_prestep_state_equal': True,
            'fork_controlled_column_obs_equal': True,
            'request_tables_differ_only_one_point': True,
        },
        'base_steps_data': steps_data['base'],
        'variant_steps_data': steps_data['variant'],
        'base_request_table': tables['base'],
        'variant_request_table': tables['variant'],
    }


def _provider_result(kind, *, corrupt=False):
    events = []
    for s in range(4):
        for ti in (1, 2):
            events.append(_syn_event(
                kind, None, None, s, ti, 0, 15.0, 0.001,
                ctrl=0.2, env_ed=0.2, actual=0.2, ed_force=-50.0))
    if corrupt and kind == 'rule_provider':
        events[0]['actual_air_n'] = events[0]['actual_air_n'][:-1]
    return {
        'pass': True,
        'checks': {'fixture': True},
        'metadata': {'provider_kind': kind},
        'max_rule_expert_label_diff': 0.0,
        'events': events,
        'steps_data': [],
    }


def _patch_probe_for_default_entry(monkeypatch, *, representation='list',
                                   corrupt_rule=False):
    cfg = _syn_cfg()
    monkeypatch.setattr(probe, '_h1_raw', lambda: {'env_cfg': copy.deepcopy(cfg)})

    class FakeSchemaEnv:
        observation_schema = {}

        def close(self):
            pass

    monkeypatch.setattr(probe, 'TrainFleetEnv', lambda _cfg: FakeSchemaEnv())
    monkeypatch.setattr(
        probe, 'verify_legacy_reference',
        lambda _path: {'verified': True, 'hash_match': True,
                       'git_bytes_match': True, 'errors': [],
                       'actual_sha256': '0' * 64})
    monkeypatch.setattr(
        probe, '_load_legacy_env_class',
        lambda _path: (object, 'fixture_legacy_env'))
    records = _syn_d2_records()
    if representation == 'numpy':
        records = _runtime_like_d2_records(records)
    arm_iter = iter([
        copy.deepcopy(records[name])
        for name in ('default', 'explicit_off', 'legacy_old_path')
    ])
    monkeypatch.setattr(
        probe, '_run_d2_arm',
        lambda _env_cls, _env_cfg, steps=4: next(arm_iter))
    fork_calls = {'count': 0}

    def fake_fork(spec, _derived_cfg, slow_actions, seeds):
        fork_calls['count'] += 1
        return _syn_probe_scenario(spec, slow_actions, seeds)

    monkeypatch.setattr(probe, '_run_scripted_fork', fake_fork)
    monkeypatch.setattr(
        probe, '_run_network_provider_probe',
        lambda kind, _cfg: _provider_result(kind, corrupt=corrupt_rule))
    monkeypatch.setattr(
        probe, '_run_sampling_gae_probe', lambda: {'pass': True})
    monkeypatch.setattr(
        probe, '_run_serial_eval_resume_probe',
        lambda: {
            'serial_parallel': {'buffer_equal': True},
            'deterministic_eval': {
                'actions_equal': True, 'value_equal': True,
                'log_prob_equal': True, 'rng_unchanged': True},
            'resume': {
                'slow_action_equal': True, 'fast_b_equal': True,
                'fast_z_equal': True, 'fast_log_prob_equal': True,
                'value_norm_equal': True},
        })

    def fake_d1(basis, _legacy_path):
        return {
            'pass': True,
            'stage': 'D1',
            'checks': {'synthetic_preflight': True},
            'approval_basis': basis,
            'execution_gate': {
                'process_check_available': True,
                'no_process_conflict': True,
                'active_training_processes': [],
            },
        }

    return fake_d1, fork_calls


@pytest.mark.parametrize('representation', ['list', 'numpy'])
def test_default_entry_d2_d3_dispatch_success(monkeypatch, representation):
    fake_d1, fork_calls = _patch_probe_for_default_entry(
        monkeypatch, representation=representation, corrupt_rule=False)
    # Deliberately no d2_fn/d3_fn: exercise the default D2/D3 dispatch.
    result = probe.run_pipeline(
        'synthetic basis', legacy_env_path='synthetic-legacy', d1_fn=fake_d1)
    assert result['D2'] is not None and result['D2']['pass'], \
        result['D2'].get('first_error')
    assert result['D3'] is not None and result['D3']['pass'], \
        result['D3'].get('first_error')
    assert result['D3']['event_judge']['pass']
    assert fork_calls['count'] == 5
    assert result['overall_pass'] is True
    assert result['exit_code'] == 0


def test_default_entry_rule_provider_truncation_fails(monkeypatch):
    fake_d1, fork_calls = _patch_probe_for_default_entry(
        monkeypatch, representation='list', corrupt_rule=True)
    result = probe.run_pipeline(
        'synthetic basis', legacy_env_path='synthetic-legacy', d1_fn=fake_d1)
    assert result['D2'] is not None and result['D2']['pass']
    assert result['D3'] is not None
    assert result['D3']['pass'] is False
    assert result['D3']['first_error']['path'].endswith('actual_air_n')
    assert 'shape_mismatch' in result['D3']['first_error']['reason']
    assert result['D3']['event_judge']['pass'] is False
    assert fork_calls['count'] == 5
    assert result['overall_pass'] is False
    assert result['exit_code'] == 1
