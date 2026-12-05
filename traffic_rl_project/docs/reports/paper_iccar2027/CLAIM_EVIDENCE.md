# Paper claim ledger — ICCAR 2027 manuscript

**Purpose.** Every quantitative or comparative sentence in `main.tex` must point to an
archived artefact and, if it is comparative, to the *strongest non-method baseline*
measured under the same protocol. A claim without that baseline is not allowed to
appear in the abstract, results, or conclusion.

Run `python docs/reports/paper_iccar2027/check_claims.py` before every compile.
The script re-derives each value from the archive and fails on drift, on a missing
baseline, or on any claim marked `FAIL`.

Milestone cross-agent reviews follow `docs/rules/CROSS_AGENT_REVIEW.md` (three roles,
pre-registered questions, every finding traceable to a file or a number).

**Status: PASS (2026-12-04).** C8/C9/C10 are withdrawn as positive claims and are
reported as negative results/limitations; C16 records the five-seed negative result and
C17 the pure-MARL feasibility finding.

## Claims

| ID | Claim (where) | Value | Strongest same-protocol baseline | Verdict |
|---|---|---|---|---|
| C1 | Tube MPC dynamic gap (V-B) | 103.11 m | — (baseline row itself) | PASS |
| C2 | Ours reduces gap 103.11 → 25.74 (abstract, V-B) | 25.74 m | executor 24.54 m, BC 23.84 m | PASS as system claim; see C8 |
| C3 | Peak 1 253.3 kN ≤ 1 500 (abstract, V-B) | 1 253.3 kN | MPC 1 384.6 kN | PASS |
| C4 | H2 0.0686 → 0.0275; seeds 0.0267–0.0278 | 0.0275 | MPC 0.0686 | PASS |
| C5 | Five initial speeds: gap 30.14 m | 30.14 m | executor 30.21 m | PASS (neutral, reported as robustness only) |
| C6 | Five training seeds: 25.17 ± 0.53 m (0/5 below BC) | 25.17 m | BC 23.84 m | PASS as seed-spread claim; see C8 |
| C7 | Holdout gap +13.3% (V-C) | 34.16 m | — (descriptive) | PASS |
| C8 | Learned modulation improves formation over its initialisation | 25.74 m | BC 23.84 m, executor 24.54 m | **WITHDRAWN** — reported as negative result (C16) |
| C9 | Gain attributable to "residual action space" (VI) | — | executor-only ablation | **WITHDRAWN** — no gain observed (C16) |
| C10 | Training converged in 20 iterations (implied by "trained policy") | reward CV 0.50/0.49/0.59 | not claimed explicitly | **WITHDRAWN** — reported as a 20-update limitation |
| C16 | Five-seed negative result: 25.17 ± 0.53 m, 0/5 below BC 23.84 m | 25.17 m | BC 23.84 m | PASS (negative result reported) |
| C17 | Pure-MARL direct arm: third train final head 44 856 m (leader 49 601 m; 4.7 km behind) | 44 856 m | — (feasibility probe) | PASS (descriptive) |
| C18 | Worst observed peak across five-speed/holdout: 1 403.0 kN | 1 402.96 kN | — (safety record) | PASS |
| C19 | Rule-only M0 gap 24.54 m (internal reference) | 24.54 m | — (internal) | PASS |
| C20 | Safety-layer events, seed 0 fixed-60 | 16 052 | — | PASS |
| C21 | Episode 5 steps above 1 000 kN | 20 274 | — | PASS |
| C22 | Episode 15 steps above 1 000 kN | 19 634 | — | PASS |
| C23 | MPC pre-penetration gap 100.61 m | 100.61 m | — (window) | PASS |
| C24 | MPC fixed-reference gap 140.1 m | 140.07 m | — (window) | PASS |
| C25 | Five-seed peak mean 1 315.4 kN | 1 315.35 kN | — | PASS |
| C26 | Five-seed peak SD 50.8 kN | 50.86 kN | — | PASS |
| C27 | 5-seed × 5-speed overall gap 32.36 m | 32.36 m | — | PASS |
| C28 | BC 5-speed mean gap 30.70 m | 30.70 m | — | PASS |
| C29 | M0 5-speed mean gap 30.21 m | 30.21 m | — | PASS |
| C30 | Learned − BC paired difference at five speeds +1.66 m | 1.66 m | — | PASS |
| C31 | Paired t at five speeds 1.55 (not significant) | 1.55 | — | PASS |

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

## Machine-readable block

```json
{
  "claims": [
    {"id": "C1", "comparative": false, "value": 103.11, "tol": 0.01,
     "source": "outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck/h1_h2_metrics.json",
     "path": ["dynamic", "mean_abs"], "verdict": "PASS"},
    {"id": "C2", "comparative": true, "value": 25.74, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "*", "gap_err_mean_abs_m"],
     "baseline": {"value": 24.54, "tol": 0.01,
       "source": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_w20_m0_fixed.json",
       "path": ["results", "*", "gap_err_mean_abs_m"]},
     "verdict": "PASS"},
    {"id": "C3", "comparative": true, "value": 1253.3, "tol": 0.1,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "*", "peak_coupler_kN"],
     "baseline": {"value": 1384.59, "tol": 0.1,
       "source": "outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck/result.json",
       "path": ["summary", "peak_coupler_kN"]},
     "verdict": "PASS"},
    {"id": "C4", "comparative": true, "value": 0.0275, "tol": 0.0002,
     "source": "outputs/results/decompose/w20_3seed_h2.json",
     "path": ["seeds", "seed0", "h2_rel_mean_abs"],
     "baseline": {"value": 0.0686, "tol": 0.0002,
       "source": "outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck/trajectory.npz",
       "path": ["npz", "v_head", "relative_mean_abs"]},
     "verdict": "PASS"},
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
    {"id": "C23", "comparative": false, "value": 100.61, "tol": 0.01,
     "source": "docs/REPRODUCIBILITY.md", "literal": "100.61", "verdict": "PASS"},
    {"id": "C24", "comparative": false, "value": 140.07, "tol": 0.01,
     "source": "outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck/h1_h2_metrics.json",
     "path": ["fixed", "mean_abs"], "verdict": "PASS"},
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
     "path": ["bc_paired_t"], "verdict": "PASS"}
  ]
}
```

## Cross-agent prereg — ICCAR 中文稿审查（2026-12-04）

- **触发**：P4 里程碑（论文定稿前）。对象 = `docs/reports/paper_iccar2027/main_zh.md`（中文审核稿，对应 `main.tex` commit `9d41db7`）及其中全部数字。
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
