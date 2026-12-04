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

**Status: BLOCKED (2026-12-01).** C8/C9 fail: the learned residual does not improve
formation over the executor that initialises it.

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
| C8 | Learned residual improves formation over its initialisation | 25.74 m | BC 23.84 m, executor 24.54 m | **FAIL** |
| C9 | Gain attributable to "residual action space" (VI) | — | executor-only ablation | **FAIL** |
| C10 | Training converged in 20 iterations (implied by "trained policy") | reward CV 0.50/0.49/0.59 | not claimed explicitly; evidence says no | **FAIL (must be stated as a limitation)** |

### C8 evidence (fixed-60, seed 0, same checkpoint family)

| Variant | Gap (m) | Peak (kN) | viol |
|---|---:|---:|---:|
| RL ep15 | 25.74 | 1 253.3 | 19 634 |
| BC zero-residual (RL initialisation) | 23.84 | 1 296.8 | 27 538 |
| Executor only (M0) | 24.54 | 1 294.2 | 22 152 |

Five initial speeds: executor 30.21 m / 1 300.5 kN vs RL 30.14 m / 1 322.2 kN.

Reading: the 103 → 25 m improvement is produced by the deterministic executor and the
safety layer. The residual moves the gap by −8% (fixed) to 0% (five speeds) and the peak
by −3% (fixed) to +2% (five speeds); the direction is protocol-dependent.

### C8 five-seed confirmation (2026-12-04)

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

### C10 evidence (training history, three seeds)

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
    {"id": "C8", "comparative": true, "value": 25.74, "tol": 0.01,
     "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
     "path": ["results", "*", "gap_err_mean_abs_m"],
     "baseline": {"value": 23.84, "tol": 0.02,
       "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json",
       "path": ["results", "*", "gap_err_mean_abs_m"]},
     "verdict": "FAIL"},
    {"id": "C9", "comparative": true, "value": 24.54, "tol": 0.02,
     "source": "outputs/results/decompose/eval_decompose_decompose_m0_ms31500_w20_m0_fixed.json",
     "path": ["results", "*", "gap_err_mean_abs_m"],
     "baseline": {"value": 25.74, "tol": 0.01,
       "source": "outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json",
       "path": ["results", "*", "gap_err_mean_abs_m"]},
     "verdict": "FAIL"},
    {"id": "C10", "comparative": false, "value": 0.5, "tol": 0.11,
     "source": "outputs/results/formation_10kt_1plus108/w7edab20_20261128/train_history_dec_ad2_cp_seed0.csv",
     "path": ["csv", "reward", "cv"], "verdict": "FAIL"}
  ]
}
```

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
