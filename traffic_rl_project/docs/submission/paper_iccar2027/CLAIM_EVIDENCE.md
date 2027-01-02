# Paper claim ledger — ICCAR 2027 manuscript（历史稿）

> 本台账绑定旧 ICCAR 稿，只用于该稿的追溯，不约束或代表现行研究路线；现行研究定位见[研究定位](../../RESEARCH_POSITIONING.md)。

**Purpose.** Every quantitative or comparative sentence in `main.tex` must point to an
archived artefact and, if it is comparative, to the *strongest non-method baseline*
measured under the same protocol. A claim without that baseline is not allowed to
appear in the abstract, results, or conclusion.

Run `python docs/submission/paper_iccar2027/check_claims.py` before every compile.
The script re-derives each value from the archive and fails on drift, on a missing
baseline, or on any claim marked `FAIL`.

Milestone cross-agent reviews follow `docs/rules/CROSS_AGENT_REVIEW.md` (three roles,
pre-registered questions, every finding traceable to a file or a number).

**Status: PASS (2026-12-12).** C8/C9/C10 are withdrawn as positive claims and are
reported as negative results/limitations; C16 records the five-seed negative result and
C17 the pure-MARL feasibility finding. The 2026-12-10 revision adds C38--C51 for the
pair-wise gap decomposition, the ATP-margin shortfall, and the safety-event units.
The 2026-12-11 wording pass adds C123--C167 (Gap$_{\rm pair}$ test, the rule-only
holdout baseline, the common five-speed peak/margin records, the BC holdout
evaluation, the fixed-60 rule/BC baseline rows, and the supplemental
overspeed/safety-event/iteration values) and updates C108/C109 to the BC holdout
peak and margin.

## Claims

| ID | Claim (where) | Value | Strongest same-protocol baseline | Verdict |
|---|---|---|---|---|
| C2 | Seed-0 fixed-60 gap 25.74 m (system result) | 25.74 m | — | PASS |
| C3 | Peak 1 253.3 kN ≤ 1 500 (safety gate) | 1 253.3 kN | — | PASS |
| C4 | Relative speed error 0.0275; seeds 0.0267–0.0278 | 0.0275 | — | PASS |
| C5 | Seed-0 five-speed mean gap 30.14 m | 30.14 m | executor 30.21 m | PASS (neutral, reported as robustness only) |
| C6 | Five training seeds: 25.17 ± 0.53 m (0/5 below BC) | 25.17 m | BC 23.84 m | PASS as seed-spread claim; see C8 |
| C7 | Holdout gap +13.3% (V-C) | 34.16 m | — (descriptive) | PASS |
| C8 | Learned modulation improves formation over its initialisation | 25.74 m | BC 23.84 m, executor 24.54 m | **WITHDRAWN** — reported as negative result (C16) |
| C9 | Gain attributable to "residual action space" (VI) | — | executor-only ablation | **WITHDRAWN** — no gain observed (C16) |
| C10 | Training converged in 20 iterations (implied by "trained policy") | reward CV 0.50/0.49/0.59 | not claimed explicitly | **WITHDRAWN** — reported as a 20-update limitation |
| C16 | Five-seed negative result: 25.17 ± 0.53 m, 0/5 below BC 23.84 m | 25.17 m | BC 23.84 m | PASS (negative result reported) |
| C17 | Pure-MARL direct arm: third train final head 44 856 m (leader 49 601 m; 4.7 km behind) | 44 856 m | — (feasibility probe) | PASS (descriptive) |
| C18 | Worst observed peak: 1 403.0 kN (five-speed); holdout worst 1 402.2 kN | 1 402.96 kN | — (safety record) | PASS |
| C19 | Rule-only M0 gap 24.54 m (internal reference) | 24.54 m | — (internal) | PASS |
| C20 | Safety-layer events, seed 0 fixed-60 | 16 052 | — | PASS |
| C21 | Episode 5 steps above 1 000 kN | 20 274 | — | PASS |
| C22 | Episode 15 steps above 1 000 kN | 19 634 | — | PASS |
| C25 | Five-seed peak mean 1 315.4 kN | 1 315.35 kN | — | PASS |
| C26 | Five-seed peak SD 50.8 kN | 50.86 kN | — | PASS |
| C27 | 5-seed × 5-speed overall gap 32.36 m | 32.36 m | — | PASS |
| C28 | BC 5-speed mean gap 30.70 m | 30.70 m | — | PASS |
| C29 | M0 5-speed mean gap 30.21 m | 30.21 m | — | PASS |
| C30 | Learned − BC paired difference at five speeds +1.66 m | 1.66 m | — | PASS |
| C31 | Paired t at 25 runs 1.55; speed-level n=5 t(4)=1.20, p=0.30 (both not significant) | 1.55 | — | PASS |
| C32 | Budget-screen ep20 gap 26.03 m (1-seed, limitation) | 26.03 m | BC 23.84 m | PASS (1-seed screen) |
| C33 | Budget-screen ep80 gap 27.73 m; 81/120, guard-terminated | 27.73 m | BC 23.84 m | PASS (1-seed screen) |
| C34 | Stage-2 direct×scratch ep10 local peak 1 593.1 kN, band 0.8487 (safety failure) | 1 593.1 kN | — | PASS (pilot, safety failure) |
| C35 | Stage-2 direct×BC ep10 local peak 1 660.6 kN, gap 565.86 m (safety failure) | 1 660.6 kN | — | PASS (pilot, safety failure) |
| C36 | Seed-100 `residual_bc` ep20 gap 26.760 m (no signal) | 26.760 m | BC 23.84 m | PASS (1-seed screen) |

### C8 evidence (withdrawn positive claim; fixed-60, seed 0, same checkpoint family)

| Variant | Gap (m) | Peak (kN) | viol |
|---|---:|---:|---:|
| RL ep15 | 25.74 | 1 253.3 | 19 634 |
| BC zero-residual (RL initialisation) | 23.84 | 1 296.8 | 27 538 |
| Executor only (M0) | 24.54 | 1 294.2 | 22 152 |

Five initial speeds: executor 30.21 m / 1 300.5 kN vs RL 30.14 m / 1 322.2 kN.

Reading: the 103 → 25 m improvement is produced by the deterministic executor and the
safety layer. The residual moves the gap by −8% (fixed) to 0% (five speeds) and the peak
by −3% (fixed) to +2% (five speeds); the direction is protocol-dependent.

### C16 five-seed negative result (C8 withdrawn, 2026-12-04)

Fixed-60 ep15 evaluations, seeds 0–4, all under the pinned eval script:

| seed | gap (m) | peak (kN) | band | rear-end |
|---|---:|---:|---:|---:|
| 0 | 25.74 | 1 253.3 | 1.0 | 0 |
| 1 | 24.35 | 1 369.6 | 1.0 | 0 |
| 2 | 25.20 | 1 366.4 | 1.0 | 0 |
| 3 | 25.50 | 1 291.4 | 1.0 | 0 |
| 4 | 25.08 | 1 296.1 | 1.0 | 0 |
| **mean** | **25.17 ± 0.53** | 1 315.4 | 1.0 | 0 |

0/5 seeds beat the BC initialization (23.84 m); the pre-registered ADR-103 criterion
(μ5 ≤ 22.84 m, every seed through the safety gate) therefore returns **NO_DETECTABLE_GAIN**.
Scoped conclusion: no ≥1.0 m gap improvement over the BC initialization at this reward
surface and 20-update budget. Source: `outputs/results/decompose/adr103_5seed_summary.json`;
manifest: `outputs/logs/adr103/manifest_a_only.json`.

### C10 evidence (withdrawn claim; training history, three seeds)

- Reward coefficient of variation 0.50 / 0.49 / 0.59; gap last-5 mean is 4.2 / 6.0 / 4.7 m
  *worse* than the first-5 mean; seed 0 and seed 1 exceed 1 500 kN in training rollouts.
- Fixed-60 results are flat across ep5/ep15/ep20 (25.68 / 25.74 / 25.91 m), so the selected
  checkpoint sits on a plateau created by the executor, not by an improving policy.

### C32–C33 budget screen (2026-12-07)

The stage-1 budget screen used the same reward, executor, and fixed-60 protocol as the
main result, with one seed and a planned 120 iterations. The run completed 81 iterations
and was terminated during ep82 by the pre-registered peak-rise guard (ep80 quick
evaluation: 1 360.4 kN vs 1 261.5 kN at ep60, +7.84% > 2%). Local fixed-60 gap:

| ep | gap (m) | peak (kN) | band | rear-end |
|---|---:|---:|---:|---:|
| 20 | 26.027 | 1 300.3 | 1.0 | 0 |
| 40 | 26.135 | 1 361.8 | 1.0 | 0 |
| 60 | 26.425 | 1 261.6 | 1.0 | 0 |
| 80 | 27.725 | 1 315.0 | 1.0 | 0 |

BC initialization: 23.84 m. The pre-registered gate is 22.84 m (BC −1.0 m). No checkpoint
approached the gate; the curve is monotone worsening. Sources:
`outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage1_stage1_s0_120ep_20261206_ep20.json`
and `..._ep80.json`; guard/exit evidence in
`outputs/results/stage1_s0_120ep_20261206_backup/BREAK_LINE.txt` and `exit_code.txt`.
Scope: one seed, a screen only; not a second five-seed confirmation, and not a claim
that MARL cannot work.

### D2/D3 revision numbers (2026-12-10)

The 2026-12-10 English review flagged the ATP-margin statement, the safety-event units,
and the pair-wise cancellation. The values below are derived from the archived seed-0
trajectory and the archived eval JSONs; no new simulation was run for this table.

| Item | Value | Source |
|---|---|---|
| Mean-then-absolute gap (archived) | 25.74 m | `eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json` |
| Pair-wise MAE (finite pairs) | 27.08 m | `paper_d2_d3_rl_seed0.json` |
| Same-sign pair fraction | 71.4% | same |
| Skipped pair-steps (ETCS distance undefined) | 6.6% | same |
| Pair-wise MAE with 117.0 m fallback | 28.29 m | same |
| Steps below instantaneous ETCS distance | 630 (63 s, 2.3%) | same |
| Maximum ATP deficit | 2.9 m | same |
| Minimum gap, five seeds | 110.2--116.5 m | five seed eval JSONs |
| Safety events, seed 0 | 16,052 = 11,274 service + 4,239 emergency + 539 coupler + 0 overspeed | `eval_..._w20ep15fixed_s0.json` |
| Coupler > 1,000 kN | 19,634 vehicle-steps = 0.22% of 8.97M platoon vehicle-steps | same |
| Nominal d_safe | 117.0 m at 57.5 km/h; 125.9 m at 60 km/h | `paper_numbers_20261210.json` |

Reading: the archived gap metric is the time mean of the absolute mean over pairs; the
pair-wise recomputation changes the absolute level by +5.2% but not the ordering. The
ATP-margin statement is not a gate: the gate is peak/band/penetration, and the paper now
reports the margin shortfall separately. The 16,052 events are agent-level event counts,
not unique decision steps; 19,634 is a vehicle-step count, not a step count.

### D4 learned-action audit (2026-12-10)

The seed-0 action audit (`ed_audit_decompose_M1_rl_ms31500_paper_rl_audit_r0.npz`) records
per-decision actions. The learned policy uses only the ED channel:

| Channel | Learned policy | BC initialization |
|---|---|---|
| mean $\lvert ed_{\mathrm{mod}}\rvert$ | 0.00626 | 0.01473 |
| $ed_{\mathrm{mod}}$ range | $-0.01503$ to $-0.00014$ | $-0.01648$ to $-0.01360$ |
| saturation ($\lvert ed\rvert\ge0.99$) | 0 | 0 |
| mean $\lvert ab_{\mathrm{mod}}\rvert$ | 0.00990 | 0.000798 |
| $ab_{\mathrm{mod}}$ gate crossings ($\pm0.15$) | 0 | 0 |

Reading: neither policy saturates, and neither uses the AB gate. The learned policy learns
a small, more variable negative ED bias; the BC policy is an almost constant negative ED
bias. The lever-isolation ablation (one seed, fixed 60) confirms the channel:

| Run | Gap (m) | Peak (kN) | Min gap (m) | Safety events | Viol |
|---|---:|---:|---:|---:|---:|
| Learned (both levers) | 25.7427 | 1 253.3 | 110.24 | 16 052 | 19 634 |
| Mask AB | 25.7427 | 1 253.3 | 110.24 | 16 052 | 19 634 |
| Mask ED | 24.5411 | 1 294.2 | 114.89 | 15 547 | 22 152 |
| Rule baseline | 24.5411 | 1 294.2 | 114.89 | 15 547 | 22 152 |
| BC initialization | 23.8407 | 1 296.8 | 114.89 | 16 821 | 27 538 |

Mask AB is bit-identical to the learned run; mask ED is bit-identical to the rule
baseline. The learned effect is therefore the small ED bias, not an air-brake policy. The
BC-vs-rule difference (-0.70 m) and the learned-vs-BC difference (+1.90 m) are both ED-bias
effects; the sign is not monotonic in the bias magnitude, which points to a timing effect.
These are one-seed descriptive ablations, not a second five-seed confirmation.

### Fourth-round revision (2026-12-11)

The 2026-12-11 wording pass corrected the margin attribution and added the archived
rule-only holdout baseline. No new simulation was run.

| Item | Value | Source |
|---|---|---|
| Rule-only holdout gap, five runs | 34.037 m | `outputs/results/decompose/eval_decompose_decompose_m0_ms31500_rand_p1_holdout_m0_ep*.json` |
| Rule-only holdout worst peak | 1 463.042 kN (37.0 kN margin; different profile) | same |
| BC holdout gap, five runs | 34.956 m | `..._m1_ms31500_rand_w20_5x5_holdout_bc_e*.json` |
| BC holdout worst peak | 1 532.222 kN (breaches the 1 500 kN gate; margin −32.222 kN) | same |
| BC holdout minima | 101.773–106.255 m | same |
| Learned minus BC holdout gap | −0.800 m (learned better) | derived |
| Rule five-speed worst peak | 1 320.405 kN (179.6 kN margin) | `..._m0_ms31500_rand_w20_5x5_m0_e*.json` |
| BC five-speed worst peak | 1 454.483 kN (45.5 kN margin) | `..._m1_ms31500_rand_w20_5x5_bc_e*.json` |
| Learned five-speed worst peak | 1 402.961 kN (97.0 kN margin) | `..._m1_ms31500_rand_w20ep15_s*.json` |
| Five-speed mean peaks (rule/BC/learned) | 1 300.507 / 1 365.785 / 1 322.233 kN | derived |
| Learned holdout gap, five runs | 34.156 m | `..._m1_ms31500_rand_w20ep15_holdout_ep*.json` |
| Rule minus learned holdout gap | −0.118 m | derived |
| Gap$_{\rm pair}$ difference vs BC | +1.532 m (SD 0.433) | `paper_pairwise_multirun.json` |
| Gap$_{\rm pair}$ one-sample test | $t(4)=7.91$, $p=0.0014$ | derived (reported table values give 7.88) |
| Initial gap error at 60 km/h | −9.8 m (128.7 vs 138.5 m) | `paper_numbers_20261210.json` |
| Minimum-gap veto threshold | 0.1 m (penetration guard) | `src/environments/train_env.py` (`target_gap * 0.1`, default target_gap 1.0) |

Reading: the holdout is a harder condition for all arms. The learned arm (34.16 m) is
0.80 m better than BC (34.96 m) and 0.12 m worse than rule (34.04 m), so the fixed-60
ranking does not transfer; the BC initialization also breaches the 1,500 kN gate on this
set (1,532.2 kN), while the learned and rule holdouts do not. The rule-only and BC
holdout peaks are different-profile records, not mixed into the common five-speed
comparison. On the common five-speed set the margins are 179.6 kN (rule), 45.5 kN (BC),
and 97.0 kN (learned); the learned 25-run margin is 56.5 kN. The binding same-condition
margin is BC 45.5 kN.

## Machine-readable block

```json
{
  "claims": [
    {"id": "C2", "comparative": false, "value": 25.74, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "*", "gap_err_mean_abs_m"], "verdict": "PASS"},
    {"id": "C3", "comparative": false, "value": 1253.3, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "*", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C4", "comparative": false, "value": 0.0275, "tol": 0.0002,
     "source": "outputs/results/decompose/w20_3seed_h2.json",
     "path": ["seeds", "seed0", "h2_rel_mean_abs"], "verdict": "PASS"},
    {"id": "C5", "comparative": true, "value": 30.14, "tol": 0.02,
     "source_glob": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_rand_w20ep15_s*.json",
     "path": ["results", "*", "gap_err_mean_abs_m"], "agg": "mean",
     "baseline": {"value": 30.21, "tol": 0.02,
       "source_glob": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_rand_w20m0_s*.json",
       "path": ["results", "*", "gap_err_mean_abs_m"], "agg": "mean"},
     "verdict": "PASS"},
    {"id": "C6", "comparative": false, "value": 25.17, "tol": 0.02,
     "source": "outputs/results/decompose/adr103_5seed_summary.json",
     "path": ["mu_gap_m"], "verdict": "PASS"},
    {"id": "C7", "comparative": false, "value": 34.16, "tol": 0.02,
     "source_glob": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_rand_w20ep15_holdout_ep*.json",
     "path": ["results", "*", "gap_err_mean_abs_m"], "agg": "mean", "verdict": "PASS"},
    {"id": "C16", "comparative": true, "value": 25.17, "tol": 0.02,
     "source": "outputs/results/decompose/adr103_5seed_summary.json",
     "path": ["mu_gap_m"],
     "baseline": {"value": 23.84, "tol": 0.02,
       "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json",
       "path": ["results", "*", "gap_err_mean_abs_m"]},
     "verdict": "PASS"},
    {"id": "C17", "comparative": false, "value": 44856.374, "tol": 0.1,
     "source": "outputs/logs/adr103/probe_direct_ed_ab_formation.json",
     "path": ["final_heads_m", 2], "verdict": "PASS"},
    {"id": "C18", "comparative": false, "value": 1402.96, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_rand_w20ep15_s2.json",
     "path": ["results", "*", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C19", "comparative": false, "value": 24.54, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_w20_m0_fixed.json",
     "path": ["results", "*", "gap_err_mean_abs_m"], "verdict": "PASS"},
    {"id": "C20", "comparative": false, "value": 16052, "tol": 1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "*", "safety_events"], "verdict": "PASS"},
    {"id": "C21", "comparative": false, "value": 20274, "tol": 1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep5fixed_s0.json",
     "path": ["results", "*", "viol"], "verdict": "PASS"},
    {"id": "C22", "comparative": false, "value": 19634, "tol": 1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "*", "viol"], "verdict": "PASS"},
    {"id": "C25", "comparative": false, "value": 1315.35, "tol": 0.1,
     "source": "outputs/results/decompose/adr103_5seed_summary.json",
     "path": ["mean_peak_kN"], "verdict": "PASS"},
    {"id": "C26", "comparative": false, "value": 50.86, "tol": 0.2,
     "source": "outputs/results/decompose/adr103_5seed_summary.json",
     "path": ["sd_peak_kN"], "verdict": "PASS"},
    {"id": "C27", "comparative": false, "value": 32.36, "tol": 0.02,
     "source": "outputs/results/decompose/w20_5x5_summary.json",
     "path": ["overall_gap_mean"], "verdict": "PASS"},
    {"id": "C28", "comparative": false, "value": 30.70, "tol": 0.02,
     "source": "outputs/results/decompose/w20_5x5_summary.json",
     "path": ["bc_5speed_mean"], "verdict": "PASS"},
    {"id": "C29", "comparative": false, "value": 30.21, "tol": 0.02,
     "source": "outputs/results/decompose/w20_5x5_summary.json",
     "path": ["m0_5speed_mean"], "verdict": "PASS"},
    {"id": "C30", "comparative": false, "value": 1.66, "tol": 0.02,
     "source": "outputs/results/decompose/w20_5x5_summary.json",
     "path": ["bc_paired_diff_mean"], "verdict": "PASS"},
    {"id": "C31", "comparative": false, "value": 1.55, "tol": 0.02,
     "source": "outputs/results/decompose/w20_5x5_summary.json",
     "path": ["bc_paired_t"], "verdict": "PASS"},
    {"id": "C32", "comparative": true, "value": 26.027, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage1_stage1_s0_120ep_20261206_ep20.json",
     "path": ["results", "*", "gap_err_mean_abs_m"],
     "baseline": {"value": 23.84, "tol": 0.02,
       "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json",
       "path": ["results", "*", "gap_err_mean_abs_m"]},
     "verdict": "PASS"},
    {"id": "C33", "comparative": true, "value": 27.725, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage1_stage1_s0_120ep_20261206_ep80.json",
     "path": ["results", "*", "gap_err_mean_abs_m"],
     "baseline": {"value": 23.84, "tol": 0.02,
       "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json",
       "path": ["results", "*", "gap_err_mean_abs_m"]},
     "verdict": "PASS"},
    {"id": "C34", "comparative": false, "value": 1593.1, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_stage2_2x2f_20261208_direct_scratch_ep10.json",
     "path": ["results", "decompose_M1_rl", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C35", "comparative": false, "value": 1660.58, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_stage2_2x2g_20261208_direct_bc_ep10.json",
     "path": ["results", "decompose_M1_rl", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C36", "comparative": true, "value": 26.760, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_stage2_2x2h_20261209_seed100_residual_bc_ep20.json",
     "path": ["results", "decompose_M1_rl", "gap_err_mean_abs_m"],
     "baseline": {"value": 23.84, "tol": 0.02,
       "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json",
       "path": ["results", "*", "gap_err_mean_abs_m"]},
     "verdict": "PASS"},
    {"id": "C38", "comparative": false, "value": 27.08, "tol": 0.01,
     "source": "outputs/logs/local/paper_d2_d3_rl_seed0.json",
     "path": ["pair_mae_finite_m"], "verdict": "PASS"},
    {"id": "C39", "comparative": false, "value": 0.714, "tol": 0.001,
     "source": "outputs/logs/local/paper_d2_d3_rl_seed0.json",
     "path": ["same_sign_fraction_both_finite"], "verdict": "PASS"},
    {"id": "C40", "comparative": false, "value": 0.0665, "tol": 0.0002,
     "source": "outputs/logs/local/paper_d2_d3_rl_seed0.json",
     "path": ["skipped_fraction"], "verdict": "PASS"},
    {"id": "C41", "comparative": false, "value": 28.29, "tol": 0.01,
     "source": "outputs/logs/local/paper_d2_d3_rl_seed0.json",
     "path": ["pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C42", "comparative": false, "value": 630, "tol": 1,
     "source": "outputs/logs/local/paper_d2_d3_rl_seed0.json",
     "path": ["below_d_safe_any_steps"], "verdict": "PASS"},
    {"id": "C43", "comparative": false, "value": 2.899, "tol": 0.01,
     "source": "outputs/logs/local/paper_d2_d3_rl_seed0.json",
     "path": ["below_max_deficit_m"], "verdict": "PASS"},
    {"id": "C44", "comparative": false, "value": 110.24, "tol": 0.01,
     "source": "outputs/logs/local/paper_d2_d3_rl_seed0.json",
     "path": ["gap_min_m"], "verdict": "PASS"},
    {"id": "C45", "comparative": false, "value": 116.54, "tol": 0.01,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["min_gap_five_seeds_max_m"], "verdict": "PASS"},
    {"id": "C46", "comparative": false, "value": 117.0, "tol": 0.1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["d_safe_band_mid_m"], "verdict": "PASS"},
    {"id": "C47", "comparative": false, "value": 125.9, "tol": 0.1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["d_safe_start_60kmh_m"], "verdict": "PASS"},
    {"id": "C48", "comparative": false, "value": 11274, "tol": 1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["safety_etcs_service_seed0"], "verdict": "PASS"},
    {"id": "C49", "comparative": false, "value": 4239, "tol": 1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["safety_etcs_emergency_seed0"], "verdict": "PASS"},
    {"id": "C50", "comparative": false, "value": 539, "tol": 1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["safety_coupler_release_seed0"], "verdict": "PASS"},
    {"id": "C51", "comparative": false, "value": 0.002189, "tol": 0.00001,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["coupler_viol_vehicle_step_fraction_seed0"], "verdict": "PASS"},
    {"id": "C52", "comparative": false, "value": 0.00626, "tol": 0.00005,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["rl", "ed_abs_mean"], "verdict": "PASS"},
    {"id": "C53", "comparative": false, "value": 0.00990, "tol": 0.00005,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["rl", "ab_abs_mean"], "verdict": "PASS"},
    {"id": "C54", "comparative": false, "value": 0.0, "tol": 1e-9,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["rl", "ab_suppress_frac"], "verdict": "PASS"},
    {"id": "C55", "comparative": false, "value": 0.01473, "tol": 0.00005,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["bc", "ed_abs_mean"], "verdict": "PASS"},
    {"id": "C56", "comparative": false, "value": 0.000798, "tol": 0.00001,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["bc", "ab_abs_mean"], "verdict": "PASS"},
    {"id": "C57", "comparative": false, "value": 0.0, "tol": 1e-9,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["rl", "ab_trigger_frac"], "verdict": "PASS"},
    {"id": "C58", "comparative": false, "value": 0.016484, "tol": 0.00001,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["bc", "ed_abs_max"], "verdict": "PASS"},
    {"id": "C59", "comparative": false, "value": 0.015030, "tol": 0.00001,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["rl", "ed_abs_max"], "verdict": "PASS"},
    {"id": "C60", "comparative": true, "value": 24.5411, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_paper_mask_ed.json",
     "path": ["results", "decompose_M1_rl", "gap_err_mean_abs_m"],
     "baseline": {"value": 24.5411, "tol": 0.01,
       "source": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_paper_m0_audit.json",
       "path": ["results", "decompose_M0_rule", "gap_err_mean_abs_m"]},
     "verdict": "PASS"},
    {"id": "C61", "comparative": false, "value": 1294.1789, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_paper_mask_ed.json",
     "path": ["results", "decompose_M1_rl", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C62", "comparative": true, "value": 25.7427, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_paper_mask_ab.json",
     "path": ["results", "decompose_M1_rl", "gap_err_mean_abs_m"],
     "baseline": {"value": 25.7427, "tol": 0.01,
       "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_paper_rl_audit.json",
       "path": ["results", "decompose_M1_rl", "gap_err_mean_abs_m"]},
     "verdict": "PASS"},
    {"id": "C63", "comparative": false, "value": 1253.2786, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_paper_mask_ab.json",
     "path": ["results", "decompose_M1_rl", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C64", "comparative": false, "value": -1.2016, "tol": 0.01,
     "source": "outputs/logs/local/paper_d4_ablation.json",
     "path": ["diff_mask_ed_vs_rl_gap_m"], "verdict": "PASS"},
    {"id": "C65", "comparative": false, "value": 0.7004, "tol": 0.01,
     "source": "outputs/logs/local/paper_d4_ablation.json",
     "path": ["diff_mask_ed_vs_bc_gap_m"], "verdict": "PASS"},
    {"id": "C66", "comparative": false, "value": 0.0, "tol": 1e-9,
     "source": "outputs/logs/local/paper_d4_ablation.json",
     "path": ["diff_mask_ab_vs_rl_gap_m"], "verdict": "PASS"},
    {"id": "C67", "comparative": false, "value": 1.198, "tol": 0.01,
     "source": "outputs/logs/local/paper_5x5_stats.json",
     "path": ["t_df4"], "verdict": "PASS"},
    {"id": "C68", "comparative": false, "value": 0.297, "tol": 0.002,
     "source": "outputs/logs/local/paper_5x5_stats.json",
     "path": ["p_value"], "verdict": "PASS"},
    {"id": "C69", "comparative": false, "value": 0.0, "tol": 1e-9,
     "source": "outputs/logs/local/paper_d4_ablation.json",
     "path": ["diff_mask_ed_vs_m0_gap_m"], "verdict": "PASS"},
    {"id": "C70", "comparative": false, "value": 0.0, "tol": 1e-9,
     "source": "outputs/logs/local/paper_d4_ablation.json",
     "path": ["diff_mask_ab_vs_rl_peak_kN"], "verdict": "PASS"},
    {"id": "C71", "comparative": false, "value": 25.2239, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["bc", "pair_mae_finite_m"], "verdict": "PASS"},
    {"id": "C72", "comparative": false, "value": 26.1108, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["m0", "pair_mae_finite_m"], "verdict": "PASS"},
    {"id": "C73", "comparative": false, "value": 25.9860, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["s1b", "pair_mae_finite_m"], "verdict": "PASS"},
    {"id": "C74", "comparative": false, "value": 26.5189, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["s2b", "pair_mae_finite_m"], "verdict": "PASS"},
    {"id": "C75", "comparative": false, "value": 26.9246, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["s3", "pair_mae_finite_m"], "verdict": "PASS"},
    {"id": "C76", "comparative": false, "value": 26.6874, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["s4", "pair_mae_finite_m"], "verdict": "PASS"},
    {"id": "C77", "comparative": false, "value": 0.025915, "tol": 0.00001,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["bc", "rel_speed_mean_abs"], "verdict": "PASS"},
    {"id": "C78", "comparative": false, "value": 0.026385, "tol": 0.00001,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["m0", "rel_speed_mean_abs"], "verdict": "PASS"},
    {"id": "C79", "comparative": false, "value": 599, "tol": 1,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["bc", "below_d_safe_steps"], "verdict": "PASS"},
    {"id": "C80", "comparative": false, "value": 617, "tol": 1,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["m0", "below_d_safe_steps"], "verdict": "PASS"},
    {"id": "C81", "comparative": false, "value": 3.577, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["bc", "below_max_deficit_m"], "verdict": "PASS"},
    {"id": "C82", "comparative": false, "value": 2.704, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["m0", "below_max_deficit_m"], "verdict": "PASS"},
    {"id": "C83", "comparative": false, "value": 1443.515, "tol": 0.1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["worst_25run_peak_kN"], "verdict": "PASS"},
    {"id": "C84", "comparative": false, "value": 56.485, "tol": 0.1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["gate_margin_at_worst25_kN"], "verdict": "PASS"},
    {"id": "C85", "comparative": false, "value": 94.18, "tol": 0.1,
     "source": "outputs/logs/local/paper_d2_d3_rl_seed0.json",
     "path": ["d_safe_at_min_m"], "verdict": "PASS"},
    {"id": "C86", "comparative": false, "value": 106.69, "tol": 0.05,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["five_speed_s0", "gap_min_m"], "verdict": "PASS"},
    {"id": "C87", "comparative": false, "value": 101.33, "tol": 0.05,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["holdout_e0", "gap_min_m"], "verdict": "PASS"},
    {"id": "C88", "comparative": false, "value": 764, "tol": 1,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["five_speed_s0", "below_steps"], "verdict": "PASS"},
    {"id": "C89", "comparative": false, "value": 644, "tol": 1,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["holdout_e4", "below_steps"], "verdict": "PASS"},
    {"id": "C90", "comparative": false, "value": 3.239, "tol": 0.01,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["holdout_e2", "max_deficit_m"], "verdict": "PASS"},
    {"id": "C91", "comparative": false, "value": 0.1656, "tol": 0.0002,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["clip_mask_fraction_rl_seed0"], "verdict": "PASS"},
    {"id": "C92", "comparative": false, "value": 26.2611, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["bc", "pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C93", "comparative": false, "value": 27.2984, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["m0", "pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C94", "comparative": false, "value": 28.2884, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["rl_s0", "pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C95", "comparative": false, "value": 27.1530, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["s1b", "pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C96", "comparative": false, "value": 27.6008, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["s2b", "pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C97", "comparative": false, "value": 27.9920, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["s3", "pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C98", "comparative": false, "value": 27.9330, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["s4", "pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C99", "comparative": false, "value": 27.7934, "tol": 0.01,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["mean_pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C100", "comparative": false, "value": 0.4334, "tol": 0.001,
     "source": "outputs/logs/local/paper_pairwise_multirun.json",
     "path": ["sd_pair_mae_all_with_fallback_m"], "verdict": "PASS"},
    {"id": "C101", "comparative": false, "value": 28.2752, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_stage2_2x2b_20261207_residual_bc_ep10.json",
     "path": ["results", "decompose_M1_rl", "gap_err_mean_abs_m"], "verdict": "PASS"},
    {"id": "C102", "comparative": false, "value": 1313.3045, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_stage2_stage2_2x2b_20261207_residual_bc_ep10.json",
     "path": ["results", "decompose_M1_rl", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C103", "comparative": false, "value": 1454.483, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_rand_w20_5x5_bc_e0.json",
     "path": ["results", "decompose_M1_rl", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C104", "comparative": false, "value": 1320.405, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_rand_w20_5x5_m0_e0.json",
     "path": ["results", "decompose_M0_rule", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C105", "comparative": false, "value": 11767, "tol": 1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["overspeed_64_4_car_steps"], "verdict": "PASS"},
    {"id": "C106", "comparative": false, "value": 0.001922, "tol": 0.00001,
     "source": "outputs/logs/local/paper_d4_action_stats.json",
     "path": ["bc", "ab_abs_max"], "verdict": "PASS"},
    {"id": "C107", "comparative": false, "value": 539, "tol": 1,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["five_speed_s2", "below_steps"], "verdict": "PASS"},
    {"id": "C108", "comparative": false, "value": 1532.222, "tol": 0.1,
     "source": "outputs/logs/local/paper_bc_holdout_summary_20261211.json",
     "path": ["bc", "summary", "worst_peak_kN"], "verdict": "PASS"},
    {"id": "C109", "comparative": false, "value": -32.222, "tol": 0.1,
     "source": "outputs/logs/local/paper_bc_holdout_summary_20261211.json",
     "path": ["bc", "summary", "margin_kN"], "verdict": "PASS"},
    {"id": "C110", "comparative": false, "value": 114.8935, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_paper_bc_audit.json",
     "path": ["results", "decompose_M1_rl", "gap_min_m"], "verdict": "PASS"},
    {"id": "C111", "comparative": false, "value": 114.8936, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_paper_m0_audit.json",
     "path": ["results", "decompose_M0_rule", "gap_min_m"], "verdict": "PASS"},
    {"id": "C112", "comparative": false, "value": 13092, "tol": 1,
     "source": "outputs/logs/local/paper_numbers_20261210.json",
     "path": ["safety_unique_steps_seed0"], "verdict": "PASS"},
    {"id": "C113", "comparative": false, "value": 902.712, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "decompose_M1_rl", "train_peak_coupler_kN", 0], "verdict": "PASS"},
    {"id": "C114", "comparative": false, "value": 1253.279, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "decompose_M1_rl", "train_peak_coupler_kN", 2], "verdict": "PASS"},
    {"id": "C115", "comparative": false, "value": 3.305, "tol": 0.01,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["five_speed_s1", "max_deficit_m"], "verdict": "PASS"},
    {"id": "C116", "comparative": false, "value": 117.472, "tol": 0.01,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["five_speed_s4", "gap_min_m"], "verdict": "PASS"},
    {"id": "C117", "comparative": false, "value": 477, "tol": 1,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["holdout_e3", "below_steps"], "verdict": "PASS"},
    {"id": "C118", "comparative": false, "value": 916.869, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_adr103_repin_s1.json",
     "path": ["results", "decompose_M1_rl", "train_peak_coupler_kN", 0], "verdict": "PASS"},
    {"id": "C119", "comparative": false, "value": 902.167, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_adr103_repin_s2.json",
     "path": ["results", "decompose_M1_rl", "train_peak_coupler_kN", 0], "verdict": "PASS"},
    {"id": "C120", "comparative": false, "value": 914.042, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_5seed_s3_fixed.json",
     "path": ["results", "decompose_M1_rl", "train_peak_coupler_kN", 0], "verdict": "PASS"},
    {"id": "C121", "comparative": false, "value": 891.438, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_5seed_s4_fixed.json",
     "path": ["results", "decompose_M1_rl", "train_peak_coupler_kN", 0], "verdict": "PASS"},
    {"id": "C122", "comparative": false, "value": 107.898, "tol": 0.01,
     "source": "outputs/logs/local/paper_atp_sets.json",
     "path": ["holdout_e4", "gap_min_m"], "verdict": "PASS"},
    {"id": "C123", "comparative": false, "value": 7.9, "tol": 0.05,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["gappair_t_df4"], "verdict": "PASS"},
    {"id": "C124", "comparative": false, "value": 0.0014, "tol": 0.0002,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["gappair_p"], "verdict": "PASS"},
    {"id": "C125", "comparative": false, "value": 34.037, "tol": 0.01,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["rule_holdout_mean_gap_m"], "verdict": "PASS"},
    {"id": "C126", "comparative": false, "value": -0.118, "tol": 0.01,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["holdout_rule_minus_learned_m"], "verdict": "PASS"},
    {"id": "C127", "comparative": false, "value": 1463.042, "tol": 0.1,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["rule_holdout_worst_peak_kN"], "verdict": "PASS"},
    {"id": "C128", "comparative": false, "value": 1320.405, "tol": 0.1,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["rule_five_speed_worst_peak_kN"], "verdict": "PASS"},
    {"id": "C129", "comparative": false, "value": 179.595, "tol": 0.1,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["rule_five_speed_margin_kN"], "verdict": "PASS"},
    {"id": "C130", "comparative": false, "value": 1300.507, "tol": 0.1,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["rule_five_speed_mean_peak_kN"], "verdict": "PASS"},
    {"id": "C131", "comparative": false, "value": 1365.785, "tol": 0.1,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["bc_five_speed_mean_peak_kN"], "verdict": "PASS"},
    {"id": "C132", "comparative": false, "value": 1322.233, "tol": 0.1,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["learned_five_speed_mean_peak_kN"], "verdict": "PASS"},
    {"id": "C133", "comparative": false, "value": 101.308, "tol": 0.01,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["rule_holdout_min_gap_min_m"], "verdict": "PASS"},
    {"id": "C134", "comparative": false, "value": 107.710, "tol": 0.01,
     "source": "outputs/logs/local/paper_revision_stats_20261211.json",
     "path": ["rule_holdout_min_gap_max_m"], "verdict": "PASS"},
    {"id": "C135", "comparative": false, "value": 34.956, "tol": 0.01,
     "source": "outputs/logs/local/paper_bc_holdout_summary_20261211.json",
     "path": ["bc", "summary", "mean_gap_m"], "verdict": "PASS"},
    {"id": "C136", "comparative": false, "value": 101.773, "tol": 0.01,
     "source": "outputs/logs/local/paper_bc_holdout_summary_20261211.json",
     "path": ["bc", "summary", "min_gap_min_m"], "verdict": "PASS"},
    {"id": "C137", "comparative": false, "value": 106.255, "tol": 0.01,
     "source": "outputs/logs/local/paper_bc_holdout_summary_20261211.json",
     "path": ["bc", "summary", "min_gap_max_m"], "verdict": "PASS"},
    {"id": "C138", "comparative": false, "value": -0.800, "tol": 0.01,
     "source": "outputs/logs/local/paper_bc_holdout_summary_20261211.json",
     "path": ["learned_minus_bc_holdout_m"], "verdict": "PASS"},
    {"id": "C139", "comparative": false, "value": 23.8407, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json",
     "path": ["results", "decompose_M1_rl", "gap_err_mean_abs_m"], "verdict": "PASS"},
    {"id": "C140", "comparative": false, "value": 1296.826, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json",
     "path": ["results", "decompose_M1_rl", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C141", "comparative": false, "value": 1294.179, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_w20_m0_fixed.json",
     "path": ["results", "decompose_M0_rule", "peak_coupler_kN"], "verdict": "PASS"},
    {"id": "C142", "comparative": false, "value": 114.8935, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json",
     "path": ["results", "decompose_M1_rl", "gap_min_m"], "verdict": "PASS"},
    {"id": "C143", "comparative": false, "value": 114.8936, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_w20_m0_fixed.json",
     "path": ["results", "decompose_M0_rule", "gap_min_m"], "verdict": "PASS"},
    {"id": "C144", "comparative": false, "value": 8509, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["overspeed_s0"], "verdict": "PASS"},
    {"id": "C145", "comparative": false, "value": 34239, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["overspeed_s4"], "verdict": "PASS"},
    {"id": "C146", "comparative": false, "value": 32.3591, "tol": 0.01,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["five_speed_gap_mean_m"], "verdict": "PASS"},
    {"id": "C147", "comparative": false, "value": 7.4925, "tol": 0.01,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["five_speed_gap_sd_m"], "verdict": "PASS"},
    {"id": "C148", "comparative": false, "value": 1.6565, "tol": 0.01,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["bc_paired_diff_mean_m"], "verdict": "PASS"},
    {"id": "C149", "comparative": false, "value": 5.3410, "tol": 0.01,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["bc_paired_diff_sd_m"], "verdict": "PASS"},
    {"id": "C150", "comparative": false, "value": 0.995, "tol": 0.001,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["bc_band_min"], "verdict": "PASS"},
    {"id": "C151", "comparative": false, "value": 0.996, "tol": 0.001,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["rule_band_min"], "verdict": "PASS"},
    {"id": "C152", "comparative": false, "value": 1326.384, "tol": 0.1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["five_speed_peak_mean_kN"], "verdict": "PASS"},
    {"id": "C153", "comparative": false, "value": 1285.403, "tol": 0.1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["iter5_peak_kN"], "verdict": "PASS"},
    {"id": "C154", "comparative": false, "value": 25.682, "tol": 0.01,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["iter5_gap_m"], "verdict": "PASS"},
    {"id": "C155", "comparative": false, "value": 1354.633, "tol": 0.1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["iter20_peak_kN"], "verdict": "PASS"},
    {"id": "C156", "comparative": false, "value": 25.913, "tol": 0.01,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["iter20_gap_m"], "verdict": "PASS"},
    {"id": "C157", "comparative": false, "value": 15547, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["rule_fixed_safety_events"], "verdict": "PASS"},
    {"id": "C158", "comparative": false, "value": 16821, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["bc_fixed_safety_events"], "verdict": "PASS"},
    {"id": "C159", "comparative": false, "value": 4251, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["rule_fixed_ebi"], "verdict": "PASS"},
    {"id": "C160", "comparative": false, "value": 4112, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["bc_fixed_ebi"], "verdict": "PASS"},
    {"id": "C161", "comparative": false, "value": 0, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["rule_fixed_overspeed"], "verdict": "PASS"},
    {"id": "C162", "comparative": false, "value": 0, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["bc_fixed_overspeed"], "verdict": "PASS"},
    {"id": "C163", "comparative": false, "value": 22152, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["rule_fixed_viol"], "verdict": "PASS"},
    {"id": "C164", "comparative": false, "value": 27538, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["bc_fixed_viol"], "verdict": "PASS"},
    {"id": "C165", "comparative": false, "value": 54297, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["learned_5speed_overspeed_total"], "verdict": "PASS"},
    {"id": "C166", "comparative": false, "value": 52587, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["rule_5speed_overspeed_total"], "verdict": "PASS"},
    {"id": "C167", "comparative": false, "value": 54735, "tol": 1,
     "source": "outputs/logs/local/paper_extra_stats_20261212.json",
     "path": ["bc_5speed_overspeed_total"], "verdict": "PASS"}
  ]
}
```

## Cross-agent prereg — ICCAR 中文稿审查（2026-12-04）

- **触发**：P4 里程碑（论文定稿前）。对象 = `docs/submission/paper_iccar2027/main_zh.md`（中文审核稿，对应 `main.tex` commit `9d41db7`）及其中全部数字。
- **三个问题（写死）**：
  - **Q1 Replicator**：主表 / 5-seed / 留出段 / B 臂的数字能否从归档逐格复算一致？给出逐格表与不一致清单。
  - **Q2 Adversary**：这份稿子有哪些过度主张、混淆或缺失对照？按 CRITICAL/MAJOR/MINOR，每条附条款或数字。
  - **Q3 Methodologist**：只看设计（不给结果数字），方法审稿人会要求什么？按优先级。
- **判定阈值**：Q1 用台账容差（gap ±0.01/±0.02 m、peak ±0.1 kN）；Q2/Q3 为清单产出。
- **角色与模型**：3 个工具代理（同族 general），prompt 与输入互不相同；无付费 API。
- **盲评**：Q1 禁读 `docs/reports`、`docs/logs`、`docs/papers`、`docs/knowledge`；Q2 只给中文稿 + 数字表 + 实验清单，禁读台账/ADR/本模型判定；Q3 只给设计描述，不给结果数字。
- **裁决**：按 `docs/rules/CROSS_AGENT_REVIEW.md` §五；结果回填本节下方。
- **结果区（2026-12-04 回填；按 §五裁决）**

**Replicator（`ses_dbef3c443ffemN2B3QRxsEZ79j`）**：17/17 数字 MATCH，无漂移。附三条：① MPC gap 有两套口径——`h1_h2_metrics.json` 的 `fixed.mean_abs=140.0734`、`dynamic.mean_abs=103.1126`，论文引 dynamic（103.11），`result.json` 的 gap 字段是 fixed（140.07），同一次 run 约差 37 m；② 5-seed 的 0.53/50.86 是样本 SD（ddof=1），numpy 默认 `std()` 会得 0.47/45.49，属 ddof 伪差；③ 17 个结果 JSON 的 `metadata.git_commit` 全是 `d163394`（23 提交之前），当前 HEAD `9d41db7`，不得当同代码证据。

**Methodologist（`ses_dbef3c43dffeoKJSt65BNjQjaZ`，10 条）与 Adversary（`ses_dbef3c43fffe2LOmbMOj2xG8Oa`，C1–C6/M1–M8/N1）裁决**：

| 发现 | 来源 | 裁决 |
|---|---|---|
| 纯 MARL 臂"同等预算"从未训练，探针是启发式，预算限定无意义 | Adv C1 · Meth #4 | **确认**——删"同等预算"，改为未训练可行性探针 |
| 峰值聚合混用：摘要 1 253.3 是五 seed 最小值；五初速逐 run 峰值最大 **1 402.96**、留出段最大 **1 402.15**；安全余量不是 247 kN 而是约 97 kN | Adv C2 | **确认（回源）**——摘要/表须报最坏观测值 |
| MPC 103.11 与 100.61/140.1 未对齐窗口；103.11 为全程 dynamic 均值，100.61 为首次穿透前；75% 依赖口径 | Adv C3 | **确认**——补窗口定义；不得把不同窗口当同条件 |
| 主表用 seed 0，而 ep15 正是在 seed 0 上选的；seed0 不是独立确认，且峰值最低 | Adv C4 · Meth #3 | **确认**——标注 seed0 为协议锚，五 seed 表才是确认 |
| "改善来自规则低层 + 安全层"无消融；safety_events 有数（s0 16 052 / BC 16 821 / M0 15 547）但未报；peak/安全带行加粗像胜出 | Adv C5 · Meth #4/#5 | **确认**——补介入计数、去粗/表注；无消融则限定归因 |
| 五 seed 是 5/5 变差（+1.90/+0.51/+1.36/+1.66/+1.24，均值 +1.33，SD 0.53，单样本 t≈5.6），"无可检出增益"说轻了 | Adv C6 | **确认**——改为"一致退化；预注册 ≥1 m 增益未达到" |
| 安全门/穿透定义：min 列距 110–114 m < d_safe 117 m；"零穿透"是 gap<0，与 MPC 789 对步同义；速度带未数值定义 | Adv M1 · Meth #5 | **确认**——定义穿透/速度带，补 min gap 说明 |
| 主表缺 rule-only；BC 23.84 比 headline 25.74 更好 | Adv M2 · Meth #4 | **部分确认**——ADR-096 禁止把规则层当外部基线；在内部表加 M0 行，不进主表 |
| 留出段聚合 +13.3% 掩盖单初速 +47.9%；训练/留出链区是否互斥未写 | Adv M3 · Meth #10 | **确认**——补最坏初速与互斥声明 |
| H2 无单位/归一化；±2% band 参照未定义；BC 无 H2 | Adv M4 | **确认（定义）**——H2 按前车速度归一化、band 定义；BC H2 未存 |
| MPC 只写"沿用架构"，无 horizon/权重/调参；1 s 步长未做 0.1 s 对照 | Adv M5 · Meth #1 | **确认（限定）**——补"参考配置、非同条件调优"局限 |
| 负结果原因：奖励面 vs 优化器欠调（LR 2e-5/clip 0.15/20 更新）未分离；minibatch 步数口径歧义 | Adv M6 · Meth #6/#8 | **确认（限定）**——报总梯度步数，声明 LR/steps 未扫 |
| B 臂"落后 2.0/4.7 km"与"gap 误差 369.5/1 298.6 m"是两个量（头位偏移 vs 相对 d_eff） | Adv M7 | **确认**——分别定义 |
| 用 seed 离散（5 seed 固定 60）与初速离散（1 seed×5 初速）比较"主要变异来源"不成立 | Adv M8 | **确认**——删/限定该句 |
| ep5 "超限更差"未定义：ep5 viol 20 274 > ep15 19 634（1000 kN 内部目标） | Adv N1 | **确认**——写明 viol 口径与数 |
| 集中式价值头与配置 `critic: per_agent` 冲突 | Meth #9（自查） | **确认**——已改中英文稿为 per-agent value heads |
| "BC = 零调制 = rule-only" | Adv M2 | **部分误报**：BC 是零调制的近似克隆，rule-only 是 M0（24.54）；"BC 比 headline 好"成立 |
| "安全层无任何测量" | Adv C5 | **部分误报**：safety_events 有数（未在稿中报），不是无测量 |
| "H2 与 57% 算术不相容" | Adv M4 | **部分误报**：缺归一化定义；按归一化 H2=2.75%，57% band 可相容 |

**处置**：以下属"文字可修"（不改数据）：C1/C2/C3/C4/C5/C6、M1/M2/M3/M4/M5/M6/M7/M8/N1、per-agent critic。以下需新实验、本轮只能写进局限：多集评估（n=1）、MPC 同安全层/0.1 s 对拍、组件消融（规则/安全/学习）、更大预算、逐 seed 留出段。**尚未改稿**；等 owner 确认是否按此清单改写。

## Cross-model check (2026-12-01)

Blind Devil's-Advocate call to qwen3.8-flash (DashScope OpenAI-compatible endpoint). Payload =
numbers + experiment inventory + verbatim claims; our own verdicts were withheld.

- **False positive (CRITICAL)**: "the gate requires band >= 90% but seed 0 reports 57%" -- caused by
  our naming collision between the safety band and the +/-2% relative-speed band. Disposition: the
  paper now defines both metrics explicitly and the abstract says "100% of steps inside the allowed
  speed band".
- **Valid presentation risk (CRITICAL)**: the holdout "+13.3%" sits next to the fixed-60 25.74 m and
  reads as +32.7%. Disposition: abstract and conclusion now state the matched base (30.14 m, five
  initial speeds) explicitly.
- **Wording (MAJOR)**: "five initial speeds confirm robustness" overstated a tie with the executor;
  changed to "are consistent with".
- **Already covered (MAJOR)**: paired statistics, pre-registered seeds, and the safety-layer
  explanation -- these are C8/C10 and the limitations.

Net: the cross-model call reproduced the ledger FAILs and added one presentation bug; it also
produced one false positive. It is a redundancy layer, not an oracle.

## Audit additions (2026-12-01, cross-agent)

Two independent agents (same-family `general` and `qwen3.8-flash`) re-derived the numbers from
`outputs/` with no access to this ledger or the paper. Results:

- **C11 "same plant" claim -- VERIFIED TRUE, metadata was wrong.** Both the RL environment and the
  Tube-MPC entry build the same 109-vehicle MT-2 plant with `cyclic_degrade=True`
  (`coupler k = 1.89e7`, `preload = 2e5`, `free_len = 12`), verified by direct construction. The
  MPC archive's metadata string said `cyclic_degrade=False` because `simulator_model()` defaulted
  the key to False while `TrainDynamics` defaults to True. Fixed the default in `src/metadata.py`.
  Remaining real difference: integration step (MPC 1.0 s vs our 0.1 s) -- now disclosed in the
  paper's protocol sentence.
- **C12 peak is inside seed noise -- FAIL.** Three-seed peak mean 1 329.8 kN vs executor 1 294.2 kN;
  seed SD 66.3 kN exceeds the best-seed gain 40.9 kN. The seed-0 peak advantage cannot be resolved
  with n = 3 (roughly two dozen seeds would be needed at 80% power).
- **C13 a constant residual matches or beats the learned one -- FAIL.** Fixed-60 probes:
  p0 all-zero 24.54 m / viol 22 152; p1 followers +0.25 32.12 m / peak 1 276.9;
  p2 followers -0.25 25.10 m / peak 1 388.9; p3 leader +0.25 26.19 m / **viol 15 057** (vs RL
  19 634); p4 leader -0.25 36.43 m / viol 32 801. No constant direction improves gap; p3 beats the
  learned policy on coupler violations without any training.
- **C14 gap metric definition -- NOTE.** `gap_err_mean_abs_m` is the time mean of
  `|mean over pairs|`, not the mean of per-pair absolute errors, so opposite-signed pair errors can
  cancel. Both sides use the same definition (`compute_mpc_h1_h2.py` mirrors it), so the comparison
  is metric-consistent, but a per-pair supplement should be reported.
- **C15 archival duplication -- MINOR.** The M0 five-speed set is stored three times (bit-identical);
  the s1b/s2b training histories live under `checkpoints/.../results/` rather than
  `outputs/results/formation_10kt_1plus108/`.

Agent disagreements are part of the record: the same-family agent claimed a different MPC plant and
misread the MPC row's `consist`/`max_steps` from legacy JSONs; the qwen agent missed the metadata
bug but found that the BC policy's *reward* (27 498) is far above the RL policy's (15 517), i.e. the
training signal moved the policy away from its own objective.

Audit sessions (resumable by session id from the subagent tool): same-family general =
`ses_dce7d3dc8ffe3RfN6cqlwiv4Ch`; qwen3.8-flash = `ses_dce6eb9ddffepMLEJ4EXI11Ib2`.

## Cross-agent prereg — ADR-102 立项审查（2026-12-03）

- **触发**：`docs/rules/CROSS_AGENT_REVIEW.md` §适用「训练窗立项前」。对象 = `docs/logs/decisions/DECISIONS.md` ADR-102（预注册全文）及其引用的全部数字。
- **三个问题（写死，跑完不许改）**：
  - **Q1 Replicator**：ADR-102 引用的数字能否从归档逐格复算一致？产出逐格表 + 不一致清单（每项给文件与字段）。
  - **Q2 Adversary**：这份预注册执行后，有哪些会产生错误结论（假阳性"学习有效"/假阴性"学习无效"/不可归因）的漏洞？按 CRITICAL/MAJOR/MINOR，每条附具体条款或数字。
  - **Q3 Methodologist**：只看实验设计（不给任何结果数字），方法审稿人会在结果被接受前要求什么？按优先级。
- **判定阈值**：Q1 沿用机器块容差（gap ±0.01/±0.02 m、peak ±0.1 kN）；Q2/Q3 为清单产出，无数值阈值。
- **角色与模型**：3 个工具代理（同族 general，harness 默认模型），prompt 与输入互不相同；无付费 API（§七配额内）。
- **盲评**（§四）：Q1 禁读 docs/reports、docs/logs、docs/papers、docs/knowledge 与一切叙事文档；Q2 只给预注册决策文本 + 数字表 + 实验（已做/未做）清单，不给本模型任何判定；Q3 只给设计描述（协议、变量、样本量、判据结构），不给结果数字。
- **裁决**（§五）：结果回填本节下方；双方都指出的直接确认；单方指出的回源码复核；与事实冲突的以源码构造对比为准。误报留痕。
- **结果区（2026-12-03 回填；按 §五裁决）**

**Replicator**：11/11 数字复算一致。R4 误报留痕：代理把 R2 的期望值（23.84）误抄入 R4 行；按源文件复核 `w20_3seed_summary.json` mean=25.0958 ≈ 期望 25.10（容差内）⇒ MATCH。附带：① 汇总标准差键名为 `sd`（非 `std`）；② M0 五初速读数存三份位级相同副本（= 已有 C15，非新发现）。

**Adversary（14 条）× Methodologist（10 条）裁决**：

| 发现 | 来源 | 裁决 |
|---|---|---|
| 决策 4 判据在已有 seed 下**数学不可满足**（s1=24.349、s2=25.196 ⇒ ≥2 seed ≥ 24.54，"≥4/5"上限 3/5；μ−σ 在 s3/s4∈[23,24] 扫描仍不可达） | Adv C1 | **确认（本人复算）——致命** |
| 判据由已知 seeds 0–2 的 σ 设计（设计产物 = 裁决工具） | Adv m13 | **确认——致命** |
| 判据分不开"PPO 学习"与"BC 伪影"（BC 23.84 已低于规则层 24.54；对照应为 BC） | Adv C2 · 自查#1 | 确认 |
| 纯 MARL 臂语义未定义、未实现、无探针判据；必要性判定双向可错 | Adv C3 · Meth #3 · 自查#4 | 确认 |
| 单集读数 vs 规则第 12 条（多集过门）/ADR-097 张力；fixed-60 与初速/留出段符号翻转已归档 | Adv C4 | 确认 |
| σ 既是阈值又是效应门槛；合取判据罚异质改善（反例 {25.74, 23.0×4} 判负） | Adv M5 · Meth #7 | 确认（本人复算反例） |
| ep15 锚定对 ep20 效应失明；last-5 劣化已归档 | Adv M6 | 确认 |
| 安全门 ③ 判别力弱（viol 不设防；训练破线但 eval 过门） | Adv M7 | 确认 |
| A-vs-B 方差口径非配对、单向 | Adv M8 · Meth #7 | 确认 |
| 鲁棒性行单 seed 无判据，可与判据通过共存 | Adv M9 | 确认 |
| 聚合列距不分协同/常数偏置（p2 探针 25.10 ≈ 3-seed 均值 25.096） | Adv M10 · C14 | 确认 |
| reward 与判据指标反向排序；负结论语义必须限定 | Adv M11 | 确认 |
| 跨代码状态池化、无冻结条款 | Adv m12 · Meth #1 · 自查#3 | 确认 |
| band/穿透/门评估范围未写进预注册 | Adv m14 · Meth #4 后半 | 确认 |
| MDE/预算充分性缺失 | Meth #2 · 自查#2 | 确认 |
| 对照（M0/BC）未锁到最终评估工具 | Meth #5 | 确认（eval 脚本 173 行未提交，旧 JSON 由旧码产出） |
| 指标公式/scope/全程曲线未写 | Meth #6 | 部分确认（公式代码有定义，ADR 未写） |
| BC 目标语义不明 | Meth #8 | **部分误报**：`fleet_spec.py` 教师动作 = 全零调制且有断言（目标明确）；"拟合不精确未写明"部分成立 |
| 强制零对照行缺失 | Meth #9 | 部分确认：p0 探针（全零）≡ M0（24.54 / viol 22 152）已存在；"训练权重强制零"变体未做 |
| 安全门不可证伪（钳制 = 门限） | Meth #4 前半 | **误报**：`safety_layer.py` 正常钳制 = 1000 kN（紧急 2250），≠ 门限 1500；训练 rollout 曾破 1500 ⇒ 门可失败 |
| 交错次序 / manifest | Meth #10 | 确认（P2） |

**处置**：ADR-102 决策 4 判据不可执行（致命两条）⇒ 冻结，另立 **ADR-103**（判据重设计 + 开训闸）。自查四条疑点全部被代理独立证实（#1=C2、#2=Meth#2、#3=m12、#4=C3）。训练未启动。

## Cross-agent prereg — 云端预算方案立项审查（2026-12-05，拟 ADR-108）

- **触发**：`docs/rules/CROSS_AGENT_REVIEW.md` §适用「训练窗立项前」+ 用户 2026-12-05 原话「这个方案需要多agent审核，毕竟投入的不少」。对象 = 拟开云窗口的**预算与实验设计**（不是已完成读数）。
- **候选方案（送审的全部选项，不预置推荐）**：
  - **P1 B-fair**：PA-Mod（per-agent MAPPO + 规则调制，5 seeds 已有）+ Std-Mod（Standard MAPPO = `critic: centralized_scalar` + 同规则调制，5 seeds 缺）；20 updates、`n_env=4`、BC warm start、fixed-60 评估；目的 = per-agent vs standard 算法变体对比。
  - **P2 PA-Direct**：per-agent MAPPO 直接 `[drive, ab]`（正=牵引、负=电制动，无规则幅度、无 BC），5 seeds × 40 updates + fixed-60/5×5 评估；目的 = 学习层能否独立维持编队。
  - **P3 只改写**：零算力，把已有系统级结果写成主结论。
- **三个问题（写死，跑完不许改）**：
  - **Q1 Replicator**：由归档的实测耗时（`run.log` 的「训练完成，耗时 21639.2s」、ep1→ep20 时间戳、BC 1410 s）与 `SERVER_OPS.md §5.1` 已记录单价，逐格复算 P1/P2 的 core-hours、墙钟、费用；核对「330 物理核时 / 120 元 / 4–5 h / 25.2M env-steps」四个数字。产出逐格表 + 不一致清单（文件:字段）。
  - **Q2 Adversary**：在既有数字下，P1 / P2 各自最可能产出**假阳性**（把噪声当算法效应）或**假阴性**（有效应但判不出）的具体机制是什么？哪个 P 能在预算内改变论文里的哪一条 claim？给 CRITICAL/MAJOR/MINOR，每条附数字。
  - **Q3 Methodologist**：只看设计（协议、变量、样本量、对照结构，不给结果数字），方法审稿人会对 P1、P2 各要求什么？20 updates / 5 seeds / BC 初始化 / 同机同码 的充分性如何？按优先级列「必须补 / 可辩护 / 不必」。
- **判定阈值**：Q1 费用 ±10%、墙钟 ±15%、core-hours ±10%，超出即 MAJOR；Q2/Q3 为清单产出，无数值阈值。既有一致性阈值不变（gap ±0.02 m、peak ±0.1 kN）。
- **角色与模型**：3 个工具代理（同族 general，harness 默认模型），prompt 与输入互不相同；无付费 API（§七配额内）。
- **盲评**（§四）：Q1 只给归档路径 + 单价表 + 待核数字，禁读 `docs/reports`、`docs/logs`、`docs/knowledge`、`docs/papers` 与一切叙事文档；Q2 只给本节目录的方案描述 + 数字表 + 实验清单，不给本模型任何判定或推荐；Q3 只给设计描述，不给结果数字与费用。
- **裁决**（§五）：结果回填本节下方；双方都指出直接确认；单方指出的回源码/归档复核；与事实冲突的以源码构造对比为准；误报留痕。
- **结果区（2026-12-05 回填；按 §五裁决）**

**Q1 Replicator（算术）——四条口头数字三条偏高，全部复算确认**

| 待核 | 复算 | 依据 | 裁决 |
|---|---|---|---|
| 25.2M env-steps | 21.81M（训练）/ 22.37M（+BC+评估） | `run.log:164` 2 181 200 步/run；实际 27 265 步/集 ≠ `max_steps` 31 500 | **确认偏高 15.5%** |
| 330 物理核时 | 246.6 实际 / 318 计费@1.2 | 330 = 错步数 × 1.2 损耗的产物 | **确认偏高 34%** |
| 6 h/run | 6.40 h（RL 6.011 + BC 采集 0.39） | `run.log:161` 21 639.2 s；`run.log:13` 1 410 s | **确认偏低 6.5%**（BC 预训练 6000 epochs 未计时，真实更长） |
| 4–5 h 墙钟（5×8xlarge） | ≥6.40 h；要 4.5–5 h 需云端单核快 1.28–1.42× | 单 run 墙钟不随同机加跑缩短；无云端同协议实测 | **UNVERIFIED，不可当承诺** |
| 约 120 元 | 115.91（5×4xlarge）/ 120.88（10×2xlarge）/ 181.41（4×8xlarge） | `SERVER_OPS.md:162-165` | **仅在低成本分配下成立** |

本人回核：`run.log:161` = 21 639.2 s、`:164` = 2 181 200 步、`:13` = 1 410 s / 27 394 步，全部一致。

**Q2 Adversary——确认 / 误报**

| 发现 | 裁决 |
|---|---|
| MDE₈₀ = 1.07 m（未配对 n=5）、0.76 m（ρ=0.5）；Δ=0.5 m 时 power≈25% | **确认（本人复算）**：3.195 × 0.53 × √(2/5) = 1.07 m |
| 评测指标 = \|两对误差均值\|，两对 ±50 m 可抵消为 0 | **确认**：`evaluate_decompose.py:519-521` 先 `info['gap_err_mean']` 再 `abs()`；训练奖励却是逐对 `gap_eff` |
| 安全层在 ≥1000 kN 时按 `coupler_override=release` 把制动置 0 | **确认**：`safety_layer.py:293-310` + 配置 `coupler_override: release`；M0 峰值 1 394.2 kN ⇒ 最需制动区间正是动作被删区间 |
| 20 updates = 配置自记 1400 集的 1.43% | **确认**：`w7edab20.yaml` 注释「必须 1400 集」与 `episodes: 20` 并存 |
| P2 四重混淆（40 vs 20、从零 vs BC、direct vs 调制、安全网兜底） | **确认**（与 Meth 独立同结论） |
| **「BC 23.84 vs M0 24.54 的 0.70 m 是协议不同源（v_max/参考表/初始间距）」** | **误报（按原表述）**：两份归档 `git_commit=d163394` 相同、`entry`/`args` 逐字段相同（同 YAML、同 31 500 步、同 seed、同 60 km/h）、physics 元数据相同。差异来自 BC 的微小非零调制改变了 AB 迟滞相位（中列 AB 步数 1 527→885），不是协议差。**但底层担忧升级为确认**：执行器对千分之一量级的 ED 扰动会改变 AB 相位并移动 0.70 m，说明 0.5–1 m 效应处在「相位噪声」量级 |
| 「学习层有害」只对 BC 显著（t=5.65），对 M0 不显著（+0.63，t≈2.69，p≈0.055） | **确认**：由同一份 5-seed 归档复算 |
| 5×5 paired sd=5.34 ⇒ 配对被打断 | **UNVERIFIED**：可能来自条件异质（不同初速下符号不同），需逐条件 delta 才能判 |
| MPC 103.11 vs 25.17 用学习臂当系统结果 | **部分确认**：系统级行可改用 BC 23.84（零调制初始化）更一致；MPC 仍非同条件 |

**Q3 Methodologist——设计裁决**

- P1 只能作「固定短预算的描述性/非劣效比较」，不能「证明 per-agent 更优」；要 superiority 须 10 seeds/臂，且先算 MDE。**确认**。
- P2 现设计不可归因；要做因果结论必须 2×2（规则幅度 × BC 先验）× 5 seeds × 40 updates = 20 runs。**确认**。
- 单剖面 + 单留出段不能写「泛化」；最小可辩护 = ≥2 条不相交剖面 × ≥5 初速 × ≥5 seeds。**确认**。
- 运行时校验两臂只差 critic 结构（配置写了 ≠ 生效）为 P0；本人已核 `mappo_agent.py:259-270`：策略网络完全同一份，价值网络仅 `output_dim` 1 vs `num_agents` 不同。**机制成立，仍需运行时读回**。

**本次审查新发现（三方均未提）**

- 归档 `metadata.physics.physics.v_max_mps = 22.222`（80 km/h），而现行 YAML 写 `20.833`（75 km/h），BC/M0/RL 三份归档一致。⇒ 要么元数据字段来自旧默认（元数据失真，ADR-077 同类），要么评估实际按 80 km/h 跑。**须运行时探针确认后才能引用绝对数值**；因三臂同值，臂间比较不受影响。

**处置（2026-12-05）**：**不批准本次云窗口**。理由：P1 5 seeds 欠功效（MDE 1.07 m），10 seeds 约 180–230 元仍只测 critic 变体；P2 可归因版本约 450–500 元且正结果概率低。改为 0 元本地闸（见 `PROGRESS_2026-12.md` 同日条目）：① 从既有归档重算 `mean|gap_err|` 与 \|mean\| 的差；② 训练权重强制零调制评估；③ 1 seed × 80 updates 曲线。闸门判据写死：80 updates 仍不越过 BC ⇒ 不再用增加 seed 或云预算解决，转系统级正结论。

## Cross-agent prereg — ICCAR paper round 4 (2026-12-11)

- **触发**：第四轮措辞修订后，对当前 packet 做一次三角色盲审。对象 = `review_packet_paper_current`（packet_id `paper_iccar2027_r4_2026-12-11T12:16:02Z`，manuscript sha256 `f603585b…c8a01`）。
- **三个问题（写死，跑完不许改）**：
  - **Q1 Baseline Auditor**：每个 headline 数字是否有同条件、同表/同段的最强基线？缺 → CRITICAL。
  - **Q2 Condition Auditor**：plant / 步长 / seeds / 指标 / 对比条件是否逐方法披露？缺 → MAJOR。
  - **Q3 Claim Auditor**：每条 claim 的证据是否覆盖未训练/未消融/单 seed/单剖面？缺 → 降级或删除。
- **判定阈值**：CRITICAL 阻塞投稿；MAJOR 必须修复或书面反驳；MINOR 不阻塞。
- **角色与模型**：`paper-reviewer` ×3（同族，prompt 级角色分离）；只读 packet `paper/`，禁读 ADR/进度/诊断/claim 台账。
- **裁决**：按 `docs/rules/CROSS_AGENT_REVIEW.md` §五；结果回填本节下方。
- **结果区（2026-12-11 回填；按 §五裁决）**

**执行**：

| 角色 | session | agent / model | 报告 |
|---|---|---|---|
| Baseline | `ses_d9af728b1ffeUZNi29Aqbr5VZG` | `paper-reviewer` / `opencode-go/qwen3.8-flash` | `outputs/logs/review/paper_r4_20261211_baseline.json` |
| Condition | `ses_d9af728b0ffeE6Xz1Fdfcanjq8` | `paper-reviewer` / `opencode-go/qwen3.8-flash` | `outputs/logs/review/paper_r4_20261211_condition.json` |
| Claim | `ses_d9af728abffein7WlKD9KGzeD5` | `paper-reviewer` / `opencode-go/qwen3.8-flash` | `outputs/logs/review/paper_r4_20261211_claim.json` |

三份报告均通过 `validate_review_report.py --require-lead`。

**裁决（CRITICAL/MAJOR）**：

| 发现 | 裁决 | 处置 |
|---|---|---|
| Baseline P1：摘要把 rule 的 holdout 峰值 1,463.0 与 learned/BC 的五速度峰值混用，同条件排序反向（五速度：rule 1,320.4 / BC 1,454.5 / learned 1,403.0；裕量 179.6/45.5/97.0） | **CRITICAL 确认** | 摘要与 V-B 改用共同五速度三元组；1,463.0 只在 V-C/Table III 作为“不同剖面、单独报告”的记录，不进入三元组 |
| Baseline P2 / Claim P7：用 rule 作 holdout 泛化对照并写“profile effect rather than learned-policy failure”，但 rule 无可训练参数、BC holdout 未跑 | **CRITICAL 确认** | 降级为“与剖面驱动的退化一致；BC holdout 未跑，不能排除学习策略特有泛化效应”；补逐初速符号交叉 |
| Condition P1 / Claim P4：checkpoint 15 在 seed 0 按最低 peak 选出，seed 0 受选择偏袒 | **MAJOR 确认** | 摘要与 Table II caption 明写选择规则、seed 0 selection-favored、seeds 1–4 同迭代不选择 |
| Condition P2 / Claim P3：Gap_pair 混用 s1b/s2b 归档与 seed 3–4 重跑，t 检验口径未标 | **MAJOR 确认** | 同句标为 descriptive、混合来源；注明表值 7.88 / 未舍入 7.91 |
| Claim P2：动作统计仅 seed 0，却推广到 25-run 臂 | **MAJOR 确认** | V-B 与 limitations 明写 action audit 仅 seed 0 |
| Claim P5：摘要 “enforces 222 s” 无违例计数 | **MAJOR 确认** | 改为 “implements”；limitations 注明无独立充风违例计数 |
| Claim P6：stage-2 残差格与主臂不可直接互推 | **MAJOR 确认** | V-E 与 limitations 明写独立 10 轮 pilot |
| Claim P8：“timing effect” 由两个消融点写成因果 | **MAJOR 确认** | 改为 candidate explanation，不称 mechanism |
| Baseline P3/P4/P8/P9/P10、Claim P1、Condition P3：摘要缺 rule/BC 裕量基线、gate 通过无条件化、无外部 model-based 基线、direct 臂无同表对照 | **MAJOR 确认** | 摘要补 rule/BC 617/599 步与 2.7/3.6 m、初始 −9.8 m、同机/固定起点限定、direct 臂 10 轮单种子定位、内部基线声明 |

**未处置（需新实验或后续轮次）**：BC holdout 已完成（5 个初速，34.96 m，最坏 1,532.2 kN，突破安全门），结果已回填；seeds 1–4 动作统计与至少一个非选择 seed 的 ED/AB 掩蔽消融；packet `numbers.csv` 孤儿 claim 清理已通过重生成 numbers.csv 处理；标题剖面范围收紧（英文标题已改为单编组/单下坡）。**本轮结论**：2 条 CRITICAL 已在 `main.tex`/`main_zh.md` 修复；第二轮三角色复核见 round 5。

## Cross-agent prereg — ICCAR paper round 5 (2026-12-12)

- **触发**：BC holdout 完成后的验证轮。对象 = `review_packet_paper_current`（packet_id `paper_iccar2027_r5_2026-12-11T16:40:04Z`），稿件为修订后 `main.tex`。
- **三个问题（写死，跑完不许改）**：
  - **Q1 Baseline Auditor**：摘要/主表每个 headline 数字是否有同条件、同表/同段的最强基线？缺 → CRITICAL。
  - **Q2 Condition Auditor**：plant / 步长 / seeds / 指标 / 对比条件是否逐方法披露？缺 → MAJOR。
  - **Q3 Claim Auditor**：每条 claim 的证据是否覆盖未训练/未消融/单 seed/单剖面？缺 → 降级或删除。
- **判定阈值**：CRITICAL 阻塞投稿；MAJOR 必须修复或书面反驳；MINOR 不阻塞。
- **角色与模型**：`paper-reviewer` ×3（同族，prompt 级角色分离）；只读 packet `paper/`。
- **结果区（2026-12-12 回填；按 §五裁决）**

**执行**：

| 角色 | session | agent / model | 报告 |
|---|---|---|---|
| Baseline | `ses_d9a05badbffeWcVYGDPTDN2c0N` | `paper-reviewer` / `opencode-go/qwen3.8-flash` | `outputs/logs/review/paper_r5_20261212_baseline.json` |
| Condition | `ses_d9a05badaffeNsgfofAbWGf7th` | `paper-reviewer` / `opencode-go/qwen3.8-flash` | `outputs/logs/review/paper_r5_20261212_condition.json` |
| Claim | `ses_d9a05bad6ffei1LQXYgIgMDO9P` | `paper-reviewer` / `opencode-go/qwen3.8-flash` | `outputs/logs/review/paper_r5_20261212_claim.json` |

三份报告均通过 `validate_review_report.py --require-lead`。

**裁决（CRITICAL/MAJOR）**：

| 发现 | 裁决 | 处置 |
|---|---|---|
| Baseline P1（CRITICAL）：60→59.3 的 BC/rule 峰值差写成 +157.7/+26.2，实际取自 66.9 km/h 档；同档为 BC +63.6、rule −31.8 | **CRITICAL 确认** | 已改为 +63.6/−31.8（1,296.8→1,360.4 / 1,294.2→1,262.4），并改为“learned swing larger than either baseline” |
| Baseline P2（CRITICAL）：标题/摘要称 system-level evaluation，但无外部 model-based 锚点 | **CRITICAL 确认** | 英文/中文标题收窄为 “Same-Condition Evaluation and Attribution”；摘要明写 “All baselines are internal (rule and BC); no external model-based baseline is included” |
| Condition P1：`The rule-only holdout is a different profile` 错标 all-holdout 条件 | **MAJOR 确认** | 改为 “All holdout runs use K149–K199, not the fixed-60/five-speed profile” |
| Condition P2：rule/BC holdout 的 “five runs” 未定义统计单元 | **MAJOR 确认** | 明写 “one deterministic policy at the same five initial speeds” / “same one-policy, five-speed protocol” |
| Condition P3：1,326.4 kN 均值无聚合域 | **MAJOR 确认** | 改为 “mean peak 1,326.4 kN over the same 25 runs”；补 C152 |
| Condition P4 / Baseline P4：摘要 101.3 m 未标臂、pair-wise 未列 rule 27.30 | **MAJOR 确认** | 摘要补 rule 27.30、learned/rule/BC 留出最小间距 101.3/101.3/101.8 m、rule/BC 固定工况 114.9 m |
| Condition P5：peak 均值混入 seed-0 选择偏置 | **MAJOR 确认** | V-C 明写 seed-0 peak selection-favored，五种子 peak 均值混合一选四未选 |
| Condition P6 / Baseline P7：C36 20 迭代 residual-BC 26.76 m 未报 | **MAJOR 确认** | V-E 补 “20-iteration residual-BC screen (seed 100) 26.76 m / 1,313.6 kN, separate seed, not part of 2×2” |
| Condition P7：stage-1 26.03 vs 主 25.91 条件差未闭合 | **MAJOR 确认** | 改为 “separate seed-0 120-iteration screen (different run)” 并报相对变化 +1.70 m |
| Claim P1：与 Baseline P1 同一 swing 错误 | **MAJOR 确认** | 同上，已用同档数字 |
| Claim P2：ED-only/AB 失效仅 seed-0 证据 | **MAJOR 确认** | 摘要改为 “learned air-brake modulation never fires in the audited run”；贡献句改为 seed-0 audit 口径 |
| Claim P3：seeds 0–4 “identical configuration / seed only difference” 超出 packet 证据 | **MAJOR 确认** | 改为 “same configuration and BC initialization as recorded; seeds 1–2 and 3–4 run in separate windows; seed is the intended difference” |
| Baseline P5：安全层事件无 rule/BC 对照 | **MAJOR 确认** | V-B 补 fixed-60 counts：rule 15,547、BC 16,821（EBI 4,251/4,112） |
| Baseline P6：五速超速计数无基线/来源 | **MAJOR 确认** | 补 C144/C145（8,509/34,239，来源 `safety_overspeed_by_train`）；rule/BC 五速超速在 packet 中另列 |
| Baseline P3：Table III 缺 rule/BC 行 | **MAJOR 确认** | Table III 增加 “BC holdout worst peak 1,532.2” 行；caption 列 rule/BC gap |
| Baseline P10 / P11：BC/rule 固定工况数字无台账；Gap_pair “paired” 口径 | **MAJOR 确认** | 补 C139–C143（BC 23.8407/1,296.826/114.8935；rule 1,294.179/114.8936）；V-A 改称 seed-level vs single BC episode |
| Baseline P12：贡献 1 “full system” 含未消融安全层 | **MAJOR 确认** | 贡献 1 改为 “integrated system”，明写安全层未消融、不作层贡献 |
| Claim P8：formation-aware 能力性措辞 | **MINOR 确认** | 改为 “locomotive-level MARL controller with formation-aware observations” |
| Condition P9 / Claim P9：摘要 “air-brake gate inactive” 会被读成全系统 | **MINOR 确认** | 改为 “learned air-brake modulation never fires in the audited run” |
| Condition P12 / Claim P4：per-speed 47.6/40.4 被标成 speed 2/3 | **MINOR 确认** | 改为 59.3/55.8 km/h |
| Condition P8：veto 句混用 fixed-60 与 five-speed 范围 | **MINOR 确认** | 保留 106–117 m，但上下文已分节说明；下一轮可拆条件 |
| 仍开放：references.bib 未入 packet；Table II 未加 min-gap/below 列；222 s 无独立违例计数；C17/C36 死台账行 | — | 下一轮 packet 卫生 / 可选实验 |

**本轮结论**：2 条 CRITICAL 已修复（同档 swing 数字、标题/摘要收窄）；MAJOR 中除“references.bib 入 packet、Table II 增列、222 s 计数”三项属 packet/实验扩展外，均已在 `main.tex`/`main_zh.md` 落实。`main.pdf` 8 页，`main_zh.pdf` 10 页，check_claims 155/155 PASS，check_all GATE OK。

## Cross-agent prereg — 本地奖励诊断 A/B/C（2026-12-15）

- 对象：已获 owner 同意的 seed2 配对 pilot；只诊断，不能放行正式训练、投稿或泛化主张。
- Q1 自有 BC 与 ep15 的列距、累计回报能否从原始单次结果逐格追溯？容差各 0.001 m、0.01 分。
- Q2 对照、共同保护、目标缺失与终止是否会让两项消融不可归因？Q3 哪些条件下不能将结果解释为学习收益？
- v0：`archive-verifier` 两阶段、`claim-adversary` 一次（Q2/Q3 非盲），均 `opencode-go/qwen3.8-flash`；最多 3 个会话，预估合计 30k tokens、10 分钟，限已有额度，新增费用上限 0 元。无独立 methodologist，正式窗口决策仍阻塞。
- 未解决的数字不一致或 CRITICAL 阻塞 pilot；MAJOR 修正或逐条给证据，MINOR 记录。审核不能替代启动检查。

**裁决（2026-12-15）**：`outputs/logs/review/abc_seed2_20261215/` 保存原包、两阶段及对抗报告、`hashes.json` 和 `registry.json`。实际执行者均与预注册一致，3 份报告契约通过，cost=0；第一阶段同会话仅重排一次。

- Q1：两阶段均 B0/B1 MATCH、R0/R1 UNTRACEABLE（审查者未读到 ep15 原始行，保留原判）；复算者指出两次历史归档版本字段不同，确认，只作历史选种线索。主审另核原文 `per_seed[0]`：BC 第 338/224 行、ep15 第 330/216 行；两文件 SHA256 与报告相符，四格均在预注册容差内。两条 checkpoint 同属 `w20_s2b_20261130`，训练种子 2、评估种子 0、固定 60。详见 `adjudicated_numbers.csv`。
- A1 确认并补表：原送审表缺口径。B0/R0 是列距逐步绝对误差均值（m），B1/R1 是单程回报总和（分）。A2 误报：跨单位相除不是前后变化；源字段不同，无数百倍跳变。A3 确认事后选种，五对明细见 `PROGRESS_2026-12.md` 自有 BC 段，只作探索。A4 部分确认，按有效对数分层，A→B 仅解释整个列距项，B→C 仅解释该背景下参考项，第四臂缺失限制交互推断。A5 确认：本次全新 BC 只在三臂内部核对，历史值不作分母。未解决 CRITICAL 数为零。

## Cross-agent prereg — 双频 seed2 开窗前校准与设计审查（2026-12-23，未执行）

对象：本页 2026-12-05 云端预算方案 Q1 五条历史主张用于校准；另用 ADR-134 对应的无结果设计包审查 F/R 实验。材料严格隔离。本节不产生论文主张。

1. 哪些步数、用时、核时和费用字段能由原始归档、方案和历史价格逐格复核？由 `archive-verifier` 两阶段核来源和数值，按原始精度复算，末位显示取整容差为半个显示单位。
2. 哪些陈述混同上限和实测、遗漏成本或缺同协议支持？`paper-reviewer` 仅看中性原稿片段与证据表，`claim-adversary` 仅看主张、数字与实验清单；两者独立。答案、旧审稿报告和日志叙事不得入包。
3. 通过校准后，独立 `methodologist` 只看设计：两种比较能否回答各自问题，判据、共同覆盖、早停、初始化及累计预算有无结果选择风险？可推翻结论的设计缺陷未关闭不放行。

各角色优先 `opencode-go/qwen3.8-flash`，仅用现有免增费额度；不可用可换同档已配免增费模型，启动前在对应证据记录（`docs/logs/progress/PROGRESS_2026-12.md` 或该批证据目录）冻结实际 provider/model、预估 tokens、时间、预算、角色和包摘要，事后按 session 核对。每批 paper ≤3 次、claims ≤4 次（含两阶段、对抗和通过后方法审查），含重排；合计 ≤120000 tokens、墙钟 ≤120 分钟、人工裁决 ≤60 分钟、增量费用 0。允许一次独立预注册的技术无效批次替换，仅限未见答案的权限、格式或基础设施故障；有效评分失败不得重抽。

预先逐项固定可见性、真值及计分映射。三角色合并按五项去重，至少命中 3/5；不可见不能算命中，若全组无法覆盖五项先补材料，不缩分母。按可核查的独立发现去重计误报，≤1 条且占全部已裁决发现 ≤20%；归档角色正式核对数值格 `UNTRACEABLE` 占比严格 <10%，封包前固定格表，不加无关格稀释。零分母、记录缺失、泄题或超限均不通过。方法审查须单独记录，校准不得代替。
