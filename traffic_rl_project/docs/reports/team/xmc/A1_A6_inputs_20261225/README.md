# 队友交接说明：A1–A6 对照与核查资料（2026-12-25）

对应任务单：`traffic_rl_project/docs/reports/team/team_A_experiments.md`。本包由负责人侧整理，供你完成 A1–A6 使用。

## 一、范围说明

- **两种正式对照由你负责实现和交付**：
  - A1：自建标准 MPC 方案核对表与实现（按 ADR-122；不用旧 Tube MPC / NMPC 代用）；
  - A2：Standard MAPPO 与主方法差异表与实现（共享 actor + 集中式标量 critic，逐项核对接口冲突）；
  - A5：对照实现复核单（对你的 A1、A2 实现逐项补代码位置、测试/运行记录与同物理/同安全约束证据）。
- 因此，**Standard MAPPO 的配置/入口/运行记录、标准 MPC 的实现/配置/运行记录由你实现后产出，本包不包含它们的已完成版本，这是正常的**。本包提供的是负责人的定义、计划、主方法配置、历史样例和现有归档入口，作为你设计与核查的输入。
- A3（历史结果样表）、A4（可复用绘图脚本）、A6（02-15 冻结归档独立核算）所需输入也在本包说明。

## 二、提供的资料（对应优先补齐清单）

### 1. ADR-122 正式文本

文件：`01_ADR-122.md`（逐字摘录）。
来源：`docs/logs/decisions/DECISIONS_2026-12.md` 第 336–349 行（2026-12-25 决策记录分卷后的位置；旧行号指针已同步修正为该卷）。

内容要点：废止 ADR-098/115 的排除决定，恢复“本文方法 + 本项目自建标准 MPC + Standard MAPPO”同环境对照；明确两种基线的最小定义与执行边界。新同条件结果产出前不得写优于两种基线的正向主张。

### 2. 负责人计划 §0.2、§0.5

文件：
- `02_PROJECT_PIPELINE_0.2_0.5_20261225.md`（§0.2 与 §0.5 逐字摘录）；
- `02_PROJECT_PIPELINE_full_20261225.md`（计划全文副本）。

要点：§0.2 的 01-05 核对两种对照接口、按 ADR-122 解决动作/频率/价值网络定义冲突；01-31 冻结方法并验收两种正式对照实现；02-15 冻结正式结果。§0.5 给出主判据（peak ≤1500 kN、band ≥90%、零穿透）、评估协议（固定起点 60 km/h 单集确定性整程）与主表口径。

### 3. 主方法当前配置

文件：
- `configs/F_T23_experiment.yaml`（F 臂：学习快供给 `follower_chase_fast_supply: learned`）；
- `configs/R_T23_experiment.yaml`（R 臂：规则快供给 `follower_chase_fast_supply: rule`）；
- `configs/legacy_paper_w7edab20.yaml`（2026-12-12 论文旧稿 Table 2 的来源配置，仅作历史样例/旧主表核对，不是 ADR-122 后的新主方法配置）。

说明：
- F/R 两臂配置除 `name`、三输出目录与 `follower_chase_fast_supply` 外逐字段相同；关键项：`critic: per_agent`、`ab_request_mode: continuous`、`follower_traction_handoff: true`、`follower_chase_fast_policy: true`、`decision_interval: 10`、`n_env: 4`、`episodes: 20`、`seed: 2`、`device: cpu`。
- 这是**当前双频主线的配置快照，不是最终冻结版本**：方法计划 01-31 才冻结；之后若有新 ADR/配置，以新冻结版本为准。
- T26 延长窗 `dual_rate_e_pair_s2_20261225_014000` 的配置相比 T23 源标签只改 `name`、`episodes: 40` 与三个输出目录（已逐行比对）。

### 4. 指定历史样例 run（供 A3；仅演示）

**指定运行**：seed 0，`w7edab20_20261128`（配置 `configs/legacy_paper_w7edab20.yaml`；fixed-60；49.6 km；起点 4300 m；初速 60 km/h；`max_steps=31500`；`decision_interval=10`；`eval_seed=0`）。该运行同时有自身 BC、ep5/ep15/ep20 固定工况评估与训练历史，ep15 行即当前旧稿 Table 2 的 seed 0 行。

完整源路径、数值与哈希见 `sample_run/seed0_manifest.json`。核心数据（路径相对 `traffic_rl_project/`）：

| 行 | eval JSON（`outputs/results/decompose/`） | gap 误差 (m) | peak (kN) | band | 穿透步 |
|---|---|---:|---:|---:|---:|
| 自身 BC | `eval_decompose_decompose_m1_ms31500_w20_bc_fixed.json` | 23.840688 | 1296.826 | 1.0 | 0 |
| ep5 | `eval_decompose_decompose_m1_ms31500_w20ep5fixed_s0.json` | 25.682000 | 1285.403 | 1.0 | 0 |
| ep15 | `eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json` | 25.742725 | 1253.279 | 1.0 | 0 |
| ep20 | `eval_decompose_decompose_m1_ms31500_w20ep20fixed_s0.json` | 25.913168 | 1354.633 | 1.0 | 0 |
| ep10 | 归档无对应 fixed-60 JSON | `NA` | `NA` | `NA` | `NA` |
| 规则参照 | `eval_decompose_decompose_m0_ms31500_w20_m0_fixed.json` | 24.541095 | 1294.179 | 1.0 | 0 |

- 训练历史：`outputs/results/formation_10kt_1plus108/w7edab20_20261128/train_history_dec_ad2_cp_seed0.csv` / `.json`、`metadata.json`；日志 `outputs/logs/w7edab20_20261129.log`。
- 5 种子旧稿来源：见 `sample_run/seed0_manifest.json` 的 `paper_table2_five_seed_sources`（seed1 `w20_s1b_20261130`、seed2 `w20_s2b_20261130`、seed3/4 `w20_5seed_20261204/s3|s4`）。
- **保留的缺口/矛盾**：
  1. ep10 checkpoint 存在但固定工况评估文件缺失，样表必须写 `NA` 并注明原因，不得填 0 或补造；
  2. 旧评估 JSON 的 `metadata.critic` 记 `centralized_scalar`，而同一运行的训练 metadata 与配置为 `critic: per_agent`；主方法 critic 核对以训练配置/训练 metadata 为准，并把该不一致列入 A2/A5 检查；
  3. 旧结果 `metadata.git_commit` 记 `d163394`（旧戳残留）；复现说明记实际 HEAD 为 `9fe8a9d`，另一份审查记录写当时 HEAD 为 `9d41db7`，两者不一致，旧数字仅作历史样例，不能当同代码证据或新同条件对照；
  4. 样例仅演示，不混入正式表。

### 5. 正式主表当前版本与图表原始数据

当前稿副本：
- `references/paper_main.tex`、`references/paper_main_zh.md`、`references/paper_README.md`（源：`docs/submission/paper_iccar2027/`，日期 2026-12-12）。

注意：**这是 ADR-122（12-17）之前的旧稿**，Table 2/3 没有 MPC / Standard MAPPO 行；README 明写本稿未改、不得用于新对照或胜出主张。ADR-122 后的新正式主表尚未产生，计划 02-15 冻结后重出。

当前稿两张图的原始数据（对应旧稿）：
- `training_curve.pdf`：`outputs/results/formation_10kt_1plus108/w7edab20_20261128/train_history_dec_ad2_cp_seed0.csv` / `.json`，以及 ep5/ep15/ep20 fixed-60 eval JSON。
- `runtime_formation.pdf`：`outputs/results/decompose/eval_decompose_decompose_m1_ms31500_w20ep15fixed_s0.json` 与 `trajectory_decompose_M1_rl_ms31500_w20ep15fixed_s0_r0.npz`；派生汇总 `outputs/logs/local/paper_d2_d3_rl_seed0.json`。
- 仓库内未检索到生成这两张论文 PDF 的绘图脚本（`outputs/figures/training/make_ppt_figures.py` 仅生成 PPT 历史图）；A4 的可复用绘图脚本由你按任务单重写。
- 正式图表原始数据需等 02-15 冻结归档后替换，目前不存在。

### 6. 固定的 commit、配置与随机种子（主方法/旧稿已有部分）

| 对象 | commit | 配置 | 训练/评估随机种子 | 说明 |
|---|---|---|---|---|
| 双频 T23 源标签 | `f167c8186783de09b78256914b42f6d107ef3062`（部署仓） | `configs/F_T23_experiment.yaml` SHA-256 `25c91da6…`；`R_…` `9cc35d3c…` | 训练 seed 2；评估 seed 0 | 标签 `dual_rate_e_pair_s2_20261223_234500`；F/R 各 20 更新；`device: cpu`；归档在部署仓 |
| 双频 T26 attempt3 | `034c608ffb1035c7fd26c12efec7d52aba09ed9f`（部署仓）；源 ep20 来自 `f167c818…` | 同上，`episodes: 40` | 训练 seed 2；评估 seed 0 | 标签 `dual_rate_e_pair_s2_20261225_014000`；FINISHED（draft judgment，非正式主结果） |
| 观测补丁分支 | `2c47ee6`（部署仓 `feat/dual-rate-observability`） | — | — | 仅后续观测探针用，不属于 T23/T26 训练数值路径 |
| 旧论文 12-12 主结果 | `metadata.git_commit=d163394…`（旧戳残留；实际记录不一致，见上） | `configs/legacy_paper_w7edab20.yaml` | 训练 seeds 0–4；评估 seed 0 | 仅历史，不作新对照 |
| 标准 MPC / Standard MAPPO | 由你实现后冻结 | 由你实现后冻结 | 由你实现后冻结 | 按任务单 A1/A2/A5 产出 |

- 双频主线原始归档位置：`D:\Code\MultiAgent_dual_rate_followup_run\traffic_rl_project\outputs\checkpoints\formation_10kt_1plus108\`（WSL：`/mnt/d/Code/MultiAgent_dual_rate_followup_run/traffic_rl_project/...`）。T23 的 F/R 各有 `bc/fixed_ep05/10/15/20` 五套评估（`result.json` + `trajectory.npz` + `intervals.json`），T26 继续补 `fixed_ep25/30/35/40`；原始轨迹单条约 360 MB，只读路径引用，不复制进交付包。
- 主仓当前 HEAD `9d295c9`；本包文档来自 2026-12-25 工作区，源文件哈希见各文件头与 `SHA256SUMS.txt`。

### 7. 接口参考分析（A1/A2 实现与差异表参考）

- `references/task1_standard_mappo_vs_dual.json`：Standard MAPPO 与双频 F/R 接口的差异分析、最小可行方案建议、反例与待确认文本。
- `references/task2_mpc_interface.json`：主链可用状态、已知线路信息、禁止未来量、逐列指令语义、时序/安全权限链、最小接入建议与验收字段。

这些是**交接输入/建议，不是正式定义，也不计为你的验收成果**。其中列出的建议项不替代 ADR-122 和负责人拍板。

### 8. 同一物理与安全约束的核查入口

等你的两种基线实现并运行后，核对“确实在同一物理和安全约束下运行”的可查字段：
- 共享环境与物理：`TrainFleetEnv.step` → `_step_decomposed_fleet` → `TrainFormationEnv._step_decomposed` → `TrainDynamics.step_vehicles_ed_ab`；
- 安全层与门控：`SafetyLayer.protect`、`ab_new_source_veto`、控制器层 AB 门控（是否保留需先确认）；
- 归档证据：metadata 的 physics/safety 配置、请求→最终动作→实际出力逐层审计字段、`safety_events` / `actions_modified` / `actual_loco_ed` 等（`references/task2_mpc_interface.json` 的 `physical_force_authority_chain` 与 `common_evaluation_fields` 已列）。

现有双频 F/R 运行只是主方法/规则供给对照，不是 Standard MAPPO 或标准 MPC 的运行记录；旧 Tube MPC/NMPC 结果已停用，不能进新主表（ADR-122/133）。

## 三、实现前需向负责人确认的定义问题（尚未定稿）

以下不是“缺资料”，而是 ADR-122 文本与现行主链/实现之间需要负责人拍板的定义点；你在 A1/A2 核对表中列出并提请确认即可，未确认前不要自行改写定义：

1. Standard MAPPO 的 AB 请求用连续（`continuous`，现行 F/R 强制）还是离散（另一套 Hybrid 头 + prior）。
2. Standard MAPPO 是否保留双频快通道（8 维 0.1 s 快观测/快动作/快价值/快 BC/快 PPO）；还是单频慢 12 维；若以 R（规则供给）为母版只改 scalar critic，它只回答 R 口径慢 critic 效应，不能直接当与 F 的单因素对照。
3. “同一 BC 初始化”的口径：`per_agent` 输出 3 维 vs `centralized_scalar` 输出 1 维，完整 checkpoint 无法逐位相同；需明确同数据/同 policy 权重/同 recipe，value 头另行初始化并记录。
4. 自建标准 MPC 是否只过 `TrainFleetEnv` 的 `SafetyLayer.protect`，还是也保留 `MultiLocoController` 层的 222 s 充风/保持等 AB 门控；接口与安全层语义先定，再实现、小冒烟和单测。

## 四、当前暂缺或无法确认的项（如实列出）

- 主方法最终配置/最终方法方案：计划 01-31 冻结，当前只有双频主线配置快照。
- ADR-122 后的正式主表、02-15 完整冻结归档：计划 2027-02-15 才冻结，A6 截止 02-18。
- 当前旧稿两张图的原始绘图脚本：仓库内未找到，A4 由你重写。
- 旧稿主结果的实际固定 commit：现有记录不一致（见上）；仅能作历史样例。
- 旧稿评估 metadata 的 critic 类型与训练配置/训练 metadata 不一致：需按训练配置核对并记录，现有文件无法单独判定原因。
- 历史样例 ep10 固定工况评估缺失：样表写 `NA`。
- 标准 MAPPO 与标准 MPC 的配置/运行记录：按分工由你实现后产出，本包没有。

## 五、使用边界与交付

- 本包与 `outputs/` 归档为只读参考；不要修改公共 `src/`、`configs/`、`docs/`、`outputs/` 与负责人文件。个人代码与交付包放 `tools/team/xmc/`、`docs/reports/team/xmc/` 下。
- 交付包按任务单要求组织（如 `A1_20261231/`、`A2_20270105/`、`A3_20270110/`、`A4_20270120/`、`A5_20270131/`、`A6_20270218/`），附结论、来源、复现步骤、未决项；不要把整份原始轨迹或模型副本放进交付包，引用相对路径和字段即可。
- 暂存后运行 `python traffic_rl_project/scripts/check_team_paths.py`，收尾跑门禁 `bash scripts/check_all.sh`。
- 任务单数据检查方法：每行保存方法、机器、版本、种子、检查点、工况、指标、单位、原值、源文件相对路径和字段/计算式；缺失写 `NA` 和原因；`result.json`、`trajectory.npz`、`intervals.json` 及权威 metadata 缺一不可，中断目录/短窗/协议不一致结果单列，不进正式整程统计，跨机器不做直接配对。

## 六、包内文件清单

```
README.md                                 本说明
01_ADR-122.md                             ADR-122 逐字摘录
02_PROJECT_PIPELINE_0.2_0.5_20261225.md   计划 §0.2/§0.5 逐字摘录
02_PROJECT_PIPELINE_full_20261225.md      计划全文副本
configs/F_T23_experiment.yaml             双频主线 F 臂配置（学习快供给）
configs/R_T23_experiment.yaml             双频主线 R 臂配置（规则快供给）
configs/legacy_paper_w7edab20.yaml        12-12 旧稿主方法配置（仅历史样例）
references/task1_standard_mappo_vs_dual.json  Standard MAPPO 差异/冲突分析（12-22 交接输入）
references/task2_mpc_interface.json       标准 MPC 接口与安全层分析（12-22 交接输入）
references/paper_main.tex                 12-12 英文旧稿
references/paper_main_zh.md               12-12 中文旧稿
references/paper_README.md                12-12 稿范围说明
sample_run/seed0_manifest.json            指定历史样例的源路径、数值与哈希
SHA256SUMS.txt                            本包文件哈希
```
