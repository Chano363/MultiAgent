# MPC_HANDOFF_2026-11-22 · Tube MPC 基线数据交接（可量化验收版）

> **临时交接文档，阅后即删，仓内同时最多一份。** 接手后把仍生效结论迁入正式归宿：计划 → `docs/PROJECT_PIPELINE.md` §0.4，决策 → `docs/logs/decisions/DECISIONS.md`，归因 → `docs/logs/diagnostics/`，迁移完成即删（git 历史可追溯）。
> 本份取代 `MPC_HANDOFF_2026-11-21.md`（已删；其唯一副本事实已迁入 `docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` §10.10）。

---

## 0. 验收总表（先看这张；交付是否完成按此表逐行核对）

| # | 交付物 | 落盘路径 | 完成判据（可机械检查） | 前置 |
|---|---|---|---|---|
| 1 | 正式行复现 | `outputs/results/mpc_baseline/<新run_tag>/result.json` + `trajectory.npz` | §2.4 四个字段与基准行逐位一致（1e-6） | §1 自检 |
| 2 | H1 列距对比表 | `outputs/results/mpc_baseline/<run_tag>/h1_gap_table.md`（或 .json） | §3.2 四项齐 + 固定口径两数复现 | 任务 1 或基准行轨迹 |
| 3 | H2 速度差表 | `outputs/results/mpc_baseline/<run_tag>/h2_speeddiff_table.md` | §4.2 三统计量齐 + 附计算脚本路径 | 同任务 2 |
| 4 | 5 seed 口径 | `docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` §10 新增段 | §5.3 三条关键词 grep 命中 | 无 |
| 5 | 穿透脚注 | `docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` §10.9 | §6.3 三个数字 + 两类语义词命中 | 无 |
| 6 | ATP 列口径 | `docs/logs/decisions/DECISIONS.md` 新增 ADR +（若接入）代码改动 | §7.3 owner 决定留痕 + 对应产物 | owner 批复 |

**总完成判据**：6/6 行全部满足；任务 1/2/3 的路径在仓库相对路径下可 `ls` 到，任务 4/5/6 的文字可 `grep` 到。任一不满足即该行未完成，不接受"基本一致""已说明"这类描述性交付。

---

## 1. 跑之前（环境自检；每项都有命令，全部通过才开工）

### 1.1 代码版本

- 从 `origin/develop` 拉最新代码（75 口径已合入；develop 与 ckb-dev 一致，个人分支不互相合并）。
- 现行口径：`D_DES = 1424.7` m（ADR-068），MPC 入口 `src/evaluation/evaluate_mpc_tube.py` 约 382 行。旧 11-14 口径 `D_DES=1434.5` 已作废。
- 定位一律用 **commit 号 + 仓库相对路径 + run_tag** 三件套；禁止把盘符绝对路径写进代码/配置/文档/提交信息。

### 1.2 参考速度表指纹（最容易错；必须自检）

入口脚本 `evaluate_mpc_tube.py:153` 硬编码从仓库相对路径加载：

```
outputs/sim_validation/phys_validation/refspeed_baseline_20261113_095953/ref_speed_table.npz
```

该 npz 被 `.gitignore` 排除、**不在 git**，pull 后为空。你手里的 `ref_speed_table(1).npz` 必须放到上述路径并改名。放前跑：

```sh
sha256sum outputs/sim_validation/phys_validation/refspeed_baseline_20261113_095953/ref_speed_table.npz
```

| 判据 | 现行 75 口径（通过） | 作废 80 口径（拒绝） |
|---|---|---|
| sha256 | `7c4763382dd02c93c8cecf5081fc3ca89de7fdc6e4c22b6e3e7fe14d69337165` | `39bdfb5221eb61f29453459e9a73094f238427b33ee35bbd848d7fc55b5c9899` |
| 文件大小 | 417622 bytes | 421430 bytes |
| `n_points` | 26070 | 26308 |
| `v_mps` 最大 | **20.83333（75.00 km/h）** | 21.05422（75.80 km/h） |

**通过判据**：sha256 与"现行"列完全一致。对不上即停止，不要硬用——找交接人要现行 npz，或用基线归档 `fleet3_baseline_vmax75_20261113/trajectory.npz` 再生（该归档同样不在 git，需确认本机是否留有）。
**运行时口径**：表内 `v_mps` 已是 m/s，**不得再乘 3.6**（v1 曾误乘致参考线 59→212 km/h、整次作废）。npz 一律不 commit（`.gitignore` 已覆盖，别 `git add -f`）。

### 1.3 完成判据（运行层）

- 以 `result.json` 为准，检查 `summary.full_route == true`。
- MPC 入口**只产 `result.json` + `trajectory.npz` 两件、不产 `intervals.json`**——缺第三件不是中断。
- `--max_steps 600`（约 50 s）只作冒烟，**不得当峰值或安全判据**；正式出数用全程 31500 步（约 24 min）。
- metadata 由 `build_metadata` 自动落，**不要手改**。
- 长跑（>5 min）用 `schtasks` 独立进程树，不挂 IDE 终端；判活用 `pgrep` / `ps`，**不看日志末行**。中断目录保留并写 `ABORTED_BY_INTERRUPTION.txt`，不得引用。
- `--out_dir` 用新 run_tag，不复用历史目录；禁止往 `outputs/` 根级落盘。开跑前按 `docs/PROJECT_PIPELINE.md` §0.8.2 检查单逐项留痕，任一"否"不得开跑。

### 1.4 基准行（所有对比的参照）

`outputs/results/mpc_baseline/tube_v3_mt2_20261114_r2/`，`full_route=true`、2467 个控制步、两件齐。其 `summary` 关键值（任务 1 验收基准）：

| 字段 | 值 |
|---|---|
| `peak_coupler_kN` | 1384.5872234835117 |
| `band_rate` | 0.9631130928252939 |
| `gap_err_mean_abs_m` | 140.0733805519945 |
| `rear_end_steps` | 789 |

---

## 2. 任务 1：正式行复现（要跑）

**做什么**：用 §8 命令、**新 run_tag**（如 `tube_v3_mt2_repro_YYYYMMDD`），seed 0，全程 31500 步。

**产出物**：`outputs/results/mpc_baseline/<新run_tag>/result.json` + `trajectory.npz`。

**完成判据**：新行 `summary` 的 `peak_coupler_kN` / `band_rate` / `gap_err_mean_abs_m` / `rear_end_steps` 四字段与 §1.4 表逐位一致（容差 1e-6）。自检命令：

```sh
python -c "import json; a=json.load(open('outputs/results/mpc_baseline/<新run_tag>/result.json'))['summary']; b=json.load(open('outputs/results/mpc_baseline/tube_v3_mt2_20261114_r2/result.json'))['summary']; k=['peak_coupler_kN','band_rate','gap_err_mean_abs_m','rear_end_steps']; print([(x,a[x],b[x],abs(a[x]-b[x])) for x in k])"
```

四项差值均 < 1e-6 即通过。不一致先查 §1.2 指纹与 pull 的 commit，**不要改参数凑数**。

---

## 3. 任务 2：H1 列距保持 —— 统一到动态 d_eff 口径（算 + 产表）

**为什么**：基准行 `gap_err_mean_abs_m = 140.073` 是**对固定 D_DES=1424.7 m 头距**的误差；主表 H1 要求与 RL 侧（对动态 ATP 净空 `d_eff = 1.1·d_safe`）可比。`MPC_BASELINE_KNOWLEDGE_BASE.md:247` 明写"不得直接并排 140.1 / 24.5 / 457.1 这三个数"。

**做什么**：从基准行（或任务 1 复现行）`trajectory.npz` 重算列距误差，统一到动态 d_eff 口径。行结构：`t`/`s_head`/`v_head` 各 7401 行 = 每步 3 行、按列 0/1/2 交错；`gap_lead` = 头距（列 0 为 nan）、`gap_air_lead` = 净空。动态 `d_eff` 算法见 `src/environments/train_fleet_env.py:1374`（`_atp_safe_gap = EtcsBrakingCurve.braking_distance(v_follow, head, EbdTarget(lead_tail, v_lead))`，`d_eff = 1.1·d_safe`）。

**产出物**：`outputs/results/mpc_baseline/<run_tag>/h1_gap_table.md`（或 .json），含四项：

| 必须包含的字段 | 值 / 说明 |
|---|---|
| ① 固定参照口径 `gap_err_mean` / `gap_err_peak` | 须为 140.073 / 359.033（可复现基准） |
| ② 动态 d_eff 口径 `gap_err_mean` / `gap_err_peak` | 若不可算，写 `不可算：<缺哪个量>`，不得留空或硬凑 |
| ③ 两者差异 | 数值或明确说明为何不可比 |
| ④ 参照口径说明 | 固定 D_DES vs 动态 d_eff，供主表脚注 |

**完成判据**：四项齐全；①的两个数能复现；数据来源 run_tag 与轨迹行号可追溯；②若为"不可算"必须写出缺失量的名字。缺任一项即未完成。

---

## 4. 任务 3：H2 列间速度差收敛（算 + 产表）

**做什么**：从同一轨迹 `v_head`（每步三列速度）算列间速度差收敛指标。

**产出物**：`outputs/results/mpc_baseline/<run_tag>/h2_speeddiff_table.md`，含：

| 必须包含的字段 | 定义 |
|---|---|
| 列间速度差均值 | `mean_t( |v_i − v_{i-1}| )`，i=1,2 |
| 列间速度差峰值 | `max_t( |v_i − v_{i-1}| )` |
| 列间速度差末值 | 最后一步的 `|v_i − v_{i-1}|` |
| 收敛判读 | 基于上述三量的明确结论（收敛/不收敛/判据） |
| 数据来源 | run_tag + 计算脚本路径（或完整命令） |

**完成判据**：三统计量齐 + 收敛判读 + 脚本可复跑；口径与 RL 侧一致（同三列、同 49.6 km 剖面）。缺任一项即未完成。

---

## 5. 任务 4：5 seed 口径定稿（写知识库，不跑）

**背景**：`RESEARCH_POSITIONING.md` §1.5 写"主对比 5 seed 显著性"，但 MPC 是确定性 SLSQP，`--seed` 只写 metadata、不影响求解（seed 0/1/2… 轨迹逐位相同）⇒ 对 MPC 跑 5 seed 无意义。

**做什么**：定稿 5 seed 与确定性 MPC 的口径关系，写入知识库 §10（不跑数）。

**产出物**：`docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` §10 新增一段定稿文字。

**完成判据**：三条关键词 grep 命中，命令在仓库根跑：

```sh
grep -n "确定性求解" docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md
grep -n "单次即充分" docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md
grep -n "5 seed.*RL\|RL.*5 seed" docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md
```

三条均有命中即通过；文字须明确"MPC 行标注确定性求解、单次即充分，5 seed 要求只适用于 RL 侧"。

---

## 6. 任务 5：789 步穿透脚注定稿（写知识库，不跑）

**背景**：基准行 `min_gap_m = −309.158` / `rear_end_steps = 789` 是**无碰撞模型下的列间物理穿透**（TrainDynamics 未阻止），不是车钩超限。按 ADR-042 附段，MPC 行是**对照行不是通过行**；引用须并列 peak 1384.6 / band 96.31% / 789 穿透三点。§10.9 第 2 条"脚注如何披露，未定稿"。

**做什么**：定稿 §10.9 的穿透脚注文字（不跑数）。

**产出物**：`docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` §10.9 的定稿脚注文字。

**完成判据**：数字与语义词 grep 命中：

```sh
grep -n "1384.6\|1384.59" docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md
grep -n "96.31" docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md
grep -n "789" docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md
grep -n "物理穿透" docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md
grep -n "超限" docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md
```

五条均命中，且脚注明确区分 `viol`（车钩超限）与 `rear_end_steps`（物理穿透）、写明步数口径换算（MPC 1.0 s/步、RL 0.1 s/步 ⇒ 789 穿透 = 789 s），即通过。

---

## 7. 任务 6：ATP 列口径（先问 owner，再产出）

**背景**：MPC 入口未接 ATP，`summary.atp_interventions = null`（显式拒绝）。要么接入、要么主表对 MPC 行明确不设该列（§10.9 第 1 条）。

**做什么**：先取得 owner 口径决定，再按决定产出对应交付（不擅自改入口）。

**产出物**：`docs/logs/decisions/DECISIONS.md` 新增一条 ADR 记录 owner 决定；若决定接入，附 `evaluate_mpc_tube.py` 的代码改动与新的 `result.json`；若不设列，附知识库说明文字。

**完成判据**：ADR 新增且含 owner 批复留痕 + 对应产物（代码改动或说明文字）到位。**不要擅自改入口脚本**。

---

## 8. 运行命令（任务 1 用）

```sh
# 从仓库根 traffic_rl_project/ 执行
python src/evaluation/evaluate_mpc_tube.py \
  --out_dir outputs/results/mpc_baseline/<新run_tag> \
  --coupler mt2 --max_steps 31500 --seed 0
```

---

## 9. 三个"不要做"（做了即返工）

1. **不要跑 5 个 seed**：确定性求解，`--seed` 只写 metadata，跑 1–4 与 seed 0 逐位相同（口径见任务 4）。
2. **不要跑跨线 35 km**：MPC 入口 `S_END=49600`、`grade_profile` 固定（`evaluate_mpc_tube.py:47`），不支持；跨线泛化是 D-RL 侧组别。要支持需先改代码，不在本交接内。
3. **不要因缺 `intervals.json` 判中断**：MPC 入口只产两件（§1.3）。

---

## 10. 口径红线（引用时必守）

- 主表 MPC 行**只主张编队指标（列距/速度带）胜出，绝不主张车钩指标胜出**（ADR-034/042；MPC 控制器侧不建模车钩约束，赢车钩是废话）。
- 核心 claim = **相对传统基线的编队指标收益**；H1 = 统一口径后列距保持优于 D-Rule 与 Tube MPC，H2 = 列间速度差收敛优于两基线。
- 引用数值/文献先查 `docs/REFERENCE_INDEX.md` 与 `docs/VALIDATION_BASELINE.md`；禁止用本项目自己的历史当外部标准；读数不得直接当论文口径（红线 5：须同 ckpt 同 seed 复跑 20 集、peak 逐位相同）。
