"""Bound the new C/V launch to actual replay, BC and frozen source receipts."""
import json
import sys
from pathlib import Path

import numpy as np

from src.trainer.stage1a_earlystop import sha256_file
from src.trainer.stage1a_value import KIND


def write(path, payload):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)


def run_preflight(evidence, root, inputs, run_child):
    """Called under the scheduled coordinator and its independent monitor."""
    runtime = Path(__file__).resolve().parents[2]
    replay = evidence / 'real_batch_replay'
    command = [
        sys.executable, '-u', 'scripts/probes/value_window_replay.py',
        '--capture', inputs['real_capture'],
        '--original', inputs['original_agent'],
        '--root', str(root), '--out', str(replay),
    ]
    run_child('value_real_batch_preflight', command)
    verified = json.loads((replay / 'selector_verification.json').read_text())
    if verified.get('overall_pass') is not True:
        raise RuntimeError('value replay failed')
    # One current-build full BC replay; reuse prior repeated determinism only
    # after comparing ALL original trajectory arrays and the full official result.
    from src.trainer.config_schema import parse_experiment_yaml
    from scripts.local.stage1a_run import (
        collector_command, exact_trajectories, validate_bc,
    )
    arm = root / 'C'
    config = arm / 'experiment.yaml'
    cfg = parse_experiment_yaml(config)
    bc_out = arm / 'eval/bc_build_check'
    run_child('value_bc_build_check',
              collector_command(config, arm / 'bc_warmstart.pt', bc_out),
              partial_dir=bc_out)
    current = validate_bc(bc_out, cfg)
    previous = Path(inputs['bc_original_eval'])
    exact_trajectories(previous, bc_out)
    old = json.loads((previous / 'result.json').read_text())
    new = json.loads((bc_out / 'result.json').read_text())
    old_intervals = json.loads((previous / 'intervals.json').read_text())
    new_intervals = json.loads((bc_out / 'intervals.json').read_text())
    if (old['result'] != new['result'] or old_intervals != new_intervals
            or current['steps'] > 29925):
        raise RuntimeError('current BC evaluation differs from frozen original')
    # Existing environment/controller/physics and evaluation sources are unchanged.
    frozen = Path(inputs['source_runtime'])
    same_sources = {}
    for directory in ('src/environments', 'src/controllers', 'src/train_dynamics',
                      'src/evaluation'):
        for source in sorted((runtime / directory).rglob('*.py')):
            rel = source.relative_to(runtime)
            if sha256_file(source) != sha256_file(frozen / rel):
                raise RuntimeError(f'inference/physics source changed: {rel}')
            same_sources[str(rel)] = sha256_file(source)
    receipt = dict(
        overall_pass=True, experiment_kind=KIND, baseline=current,
        current_bc_result_sha256=sha256_file(bc_out / 'result.json'),
        bc_reference_scalar=current['results']['decompose_M1_rl']['gap_err_mean_abs_m'],
        bc_original=str(previous), current_bc=str(bc_out),
        prior_repeated_bc_scope='original repetitions plus exact current-build trajectory '
                                'and result match; no blanket implementation waiver',
        unchanged_inference_sources=same_sources,
        authorization_sha256=sha256_file(root / 'owner_authorization.json'),
        runtime_manifest_sha256=sha256_file(root / 'value_runtime_manifest.json'),
        selector_verification_sha256=sha256_file(replay / 'selector_verification.json'),
        replay=verified,
        startup_checks=dict(
            safety_criteria='owner-approved design_v3_1; D4 and existing collapse guards',
            mechanism_basis='aggregate-mass conservation invariant and completed design review',
            fresh_start='same BC weights; fresh optimizer/normalizer; unchanged reward',
            fixed_evaluation='5/10/15/20 immediate child-process full-route evaluation',
            monitor='registered/read back with same-boot rc=0; checked before every child',
            g3='real archived four-trajectory update replay on current build plus full BC',
            no_new_waiver=True))
    write(root / 'value_preflight.json', receipt)
    return receipt


def terminal_report(root, baseline):
    """Report a bounded screen only; never adopt or extend automatically."""
    bc = baseline['results']['decompose_M1_rl']['gap_err_mean_abs_m']
    rows = {}
    platform = {}
    for arm in ('C', 'V'):
        rows[arm] = {}
        for ep in (5, 10, 15, 20):
            path = root / arm / 'eval' / f'fixed_ep{ep:02d}.json'
            rows[arm][ep] = json.loads(path.read_text())
        platform[arm] = all(
            rows[arm][ep]['results']['decompose_M1_rl']['gap_err_mean_abs_m'] <= bc
            for ep in (15, 20))
    summaries = {arm: json.loads((root / arm / 'allocation_summary.json').read_text())
                 for arm in ('C', 'V')}
    exercised = summaries['V']['exercised_updates'] > 0
    comparisons = []
    for ep in (15, 20):
        c, v = rows['C'][ep], rows['V'][ep]
        cv = c['results']['decompose_M1_rl']['gap_err_mean_abs_m']
        vv = v['results']['decompose_M1_rl']['gap_err_mean_abs_m']
        required = [cv, vv, bc] + c['pair_mae_m'] + v['pair_mae_m']
        finite = all(type(x) in (int, float) and np.isfinite(x) for x in required)
        missing_valid = all(
            type(x) is int and x >= 0
            for arm in (c, v) for x in arm['pair_missing_steps'])
        comparisons.append(dict(
            ep=ep, finite=finite, official_strict=bool(finite and vv < cv and vv < bc),
            pair_mae_not_worse=bool(finite and all(
                a <= b for a, b in zip(v['pair_mae_m'], c['pair_mae_m']))),
            missing_not_worse=bool(missing_valid and all(
                a <= b for a, b in zip(v['pair_missing_steps'], c['pair_missing_steps'])))))
    concordant = all(all(row[k] for k in (
        'finite', 'official_strict', 'pair_mae_not_worse', 'missing_not_worse'))
                     for row in comparisons)
    if not platform['C']:
        decision = 'CONTROL_PLATFORM_NOT_REPRODUCED_RETAIN_C'
    elif not exercised:
        decision = 'MECHANISM_UNEXERCISED_RETAIN_C'
    elif not platform['V']:
        decision = 'CANDIDATE_PLATFORM_NOT_MET_RETAIN_C'
    elif concordant:
        decision = 'SUBMIT_FOR_SEPARATE_OWNER_ADOPTION_REVIEW_NOT_ADOPTED'
    else:
        decision = 'INCONCLUSIVE_OR_CONFLICTING_RETAIN_C'
    return dict(decision=decision, platform=platform, mechanism_exercised=exercised,
                comparisons=comparisons, baseline=bc, summaries=summaries,
                automatic_adoption=False, automatic_extension=False)
