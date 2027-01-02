***

title: 重大决策记录（ADR）· 2026-12 分卷
date: 2026-12-25
status: active
owner: Owner
supersedes: partial（自 docs/logs/decisions/DECISIONS.md 按时间分页，正文原文照搬）
------------------------------------------------------

# 重大决策记录（ADR）｜2026-12 分卷

> 本页是 [DECISIONS.md](DECISIONS.md) 的分卷，收录 2026-12-02 至 2026-12-25 的 30 条 ADR 正文。正文自原 `DECISIONS.md` 原文照搬，零内容丢失、未改一字；新增 ADR 写入当前最新分卷，分卷接近 200KB 时按时间另开新卷并在索引页登记。
> 原文件中的行号链接（#L…）在分页后不再指向原行，请按 ADR 编号在本页或索引页查阅。

## ADR-101 方法命名：MARL 身份，禁用 "residual RL" 作为方法名/卖点 - 2026-12-02

- **状态**：✅ **owner 2026-12-02 拍板**（原话要点：「我不要 residual RL 了」「我已经开题是 MARL 了」），立即生效。此前若在对话中答应过改名但未落到文件，属口头承诺失效；本条以文件形式固定。
- **决策（四条）**：
  1. **方法身份 = MARL**（3 台机车 = 3 agents，MAPPO）。标题、摘要、关键词、贡献、结论一律以 MARL 作为方法的名词短语。
  2. **"residual" 只作实现描述**：允许出现在"动作如何叠加到基线命令"的公式说明里（`ed = clip(ed_base + 0.5·ed_mod)`），**不得**作为方法名（residual control / residual RL）或卖点。
  3. **低层规则组件统一称 rule-based low-level controller**（规则底层控制器），是方法内部组件（ADR-013/096），**不称**"执行器基线"；M0（仅规则）/ BC（零残差初始化）与 RL 的对照统一标为 **internal ablation**，不得写成 vs baseline。
  4. 论文标题改为 `Multi-Agent Reinforcement Learning for Formation Control ...`；关键词去 `residual control`；章节 `Deterministic Executor` → `Rule-Based Low-Level Controller`。
- **落地（本次已执行）**：`main.tex` 全稿 23 处改写（标题/摘要/关键词/贡献/动作空间/方法节/图注/讨论/结论/局限）；`RESEARCH_POSITIONING §1.2` 加术语块；本条为唯一命名依据。
- **原因**：学位论文开题口径为 MARL；residual RL 是 2018 范式的实现描述（ADR-065 已认定"无架构新颖性"），作为方法名会把工作降格为"已知架构的调参"，并与 owner 的论文叙事冲突。
- **边界**：改名不改变任何实验数据或结论；C8（RL vs 零残差初始化，23.84 → 25.74 m）仍然成立，只是措辞从"vs 执行器"改为"internal ablation"。是否把"留出段峰值 −42 kN"上升为 claim，另立 ADR 决定（需 3 seed 验证）。
- **相关**：ADR-013（分工定位）/ ADR-065（架构无新颖性）/ ADR-096（规则层是内部组件）/ `RESEARCH_POSITIONING §1.2` / `docs/reports/paper_iccar2027/main.tex`。

## ADR-102 MARL 学位论文实验的预注册：方法边界、判据、对照臂与预算（2026-12-03）

- **状态**：✅ 定稿 → **2026-12-03 冻结修订：决策 4 被取代、决策 2/5 修订，开训闸以 ADR-103 为准**（cross-agent 三角色审查触发）。其余条款维持。若需再改须另立 ADR 并说明理由，不得在看到结果后改。
- **决策 1：方法边界**。方法 = 分层系统（规则底层控制器 + 安全层 + 学习层），与 ADR-101 一致。论文的系统结果归于分层系统整体；学习层的贡献只以**配对对照**（学习层 − 规则层）单独报告，不写入系统结果的归因。
- **决策 2：预算与评估**。
  - 每个学习臂：20 次 PPO 更新，`n_env=4`，整程 31 500 步，与 w20 配置相同（约 2.5 M 环境步）。
  - 主读数：第 15 次更新、固定 60 km/h 单集评估（ADR-097）。第 20 次更新作为次要读数一并报告，**不用于选择**。
  - 随机初速只作鲁棒性报告，不作判据。
- **决策 3：seed**。每个学习臂 5 个 seed（0–4），沿用 ADR-042 对 H1/H2 的 5 seed 要求。学习层现有 seed 0/1/2，补跑 seed 3/4。
- **决策 4：学习有效判据**（对照基准 = 规则层，固定 60 km/h 单集，列距误差 24.54 m）。
  - 设 μ 为 5 个 seed 的列距误差均值，σ 为样本标准差（n = 5）。
  - **成功** ⇔ 同时满足：① μ ≤ 24.54 − σ；② 5 个 seed 中至少 4 个列距误差 < 24.54 m；③ 每个 seed 都满足安全门（峰值车钩力 ≤ 1500 kN，band ≥ 90%，零穿透）。
  - 否则判定为**无可检出增益**，如实报告，不作补救性加跑。
- **决策 5：纯 MARL 对照臂**。去掉规则层的幅度部分，学习层直接输出 ED/AB；安全层保留；其余与学习层一致。
  - 初始化：从头训练，**不做 BC 热启动**（没有可模仿的规则输出）。这是与学习层的已知混杂，写入论文局限。
  - 预算、seed、评估与决策 2–3 相同（5 seed，20 次更新，第 15 次更新为主读数）。
  - 判读（预先写定）：
    - 若纯 MARL 臂不满足安全门，或 μ_纯 − μ_学习 > σ_纯：规则层是必要组成，支持 ADR-101/096 的组件定位。
    - 否则：规则层的必要性不足，论文的分层主张需要重新讨论，须另立 ADR。
- **决策 6：Tube MPC 口径**。保持现行口径（控制器侧不建模车钩，ADR-042 附段）。在论文局限中明写。Wang2025 DMPC 替代行**不在本 ADR 范围**，另立。
- **决策 7：数据纪律**。新运行的 `checkpoint_dir` / `results_dir` / `figures_dir` 三个目录同时换新 `run_tag`（红线 4）；metadata 写入权威字段（红线 5）；旧归档不覆盖。
- **G1 六问留痕（红线 6 / §0.8.2）**：
  1. 判据锚：导师确认的默认项 + ADR-042 的 5 seed 要求（有依据）。
  2. 对标：学习臂对应 Hua2024（3 seed，6×10⁵ 步）与 Hu2026（单 seed）；纯 MARL 臂对应 Song2026 的 Standard MAPPO 思路，但**本项目不引入外部算法行**（ADR-098 不变）。
  3. 从头训或奖励面不变的延长：学习臂为现行配置、只换 seed，奖励面不变；纯 MARL 臂为新配置，从头训。
  4. 快评协议写入启动脚本：固定 60 km/h 单集，第 15 次更新。
  5. 塌缩护栏（ADR-070）：沿用现行配置；纯 MARL 臂实现后须单独检查。
  6. closer：本地运行，不涉及云，不适用。若转云须重新走红线 1 与 closer 注册。
- **G3 探针**：纯 MARL 臂的直接动作路径是新机制，正式训练前须先过 12 分钟探针（只检查活性与动作范围，不作峰值判据）。
- **执行约束**：同机串行（已有 seed 3/4 与纯 MARL 5 seed 共 7 次 20 次更新训练，按现有记录每个 seed 约 6–8 小时，合计约 45–55 小时）；超过 5 分钟的长跑用 schtasks 独立进程树。
- **不做**：不修改任何已归档结果；不改 ADR-101 的命名；不新增 DMPC 基线；不把任何单 seed 或 ep20 读数作为主结论。
- **依据**：ADR-042（5 seed）、ADR-097（固定 60 单集判据）、ADR-098（不做外部 MAPPO 行）、ADR-101（方法身份）、ADR-065（能力上限）、`LITERATURE_FINDINGS §13.9`（seed 与预算横向）。

## ADR-103 ADR-102 修订：判据重设计与开训闸（cross-agent 三角色审查触发）- 2026-12-03

- **状态**：✅ 取代 ADR-102 决策 4，修订决策 2/5 与 G1；决策 1/3/6/7 维持。**未过本 ADR 全部闸（修订 4）不得开训**；当前训练未启动。
- **触发**：cross-agent 三角色审查（预注册与逐条裁决见 `CLAIM_EVIDENCE.md`「Cross-agent prereg — ADR-102 立项审查」结果区）。两条致命发现：① ADR-102 决策 4 判据在已有 seed 下**数学不可满足**（s1=24.349 < 24.54 ≤ s2=25.196、s0=25.743 ⇒ "≥4/5"上限 3/5；μ ≤ 24.54−σ 在 s3/s4∈[23,24] 扫描仍不可达）；② 判据的 σ 由已知 seeds 0–2 设计（设计产物 = 裁决工具）。另确认：判据分不开"PPO 学习"与"BC 伪影"（BC 23.84 已低于规则层 24.54）；纯 MARL 臂未定义/未实现/无探针判据；单集读数与规则第 12 条（多集过门）存在口径张力；跨代码状态池化无冻结闸；对照未锁到最终评估工具。
- **修订 1（判据，取代决策 4）**：
  - 对照基准 = **BC 初始化 23.84 m**（学习臂自身初始化，固定归档常数；规则层 24.54 m 并列报告）。理由（C2）：BC 已低于规则层，对 BC 的改善才构成"学习超越模仿"。
  - 主读数：每 seed 第 15 次更新的 fixed-60 单集 `gap_err_mean_abs_m`（ADR-097 口径）；μ5 = 5-seed 均值。
  - **PASS ⇔ μ5 ≤ 22.84 m**（= 23.84 − 1.00；1.00 m = MDE：n=5、单侧 α=0.05、功效 80% ⇒ (t₀.₉₅,₄ + t₀.₈₀,₄)·σ_hist/√5 ≈ 0.96 m，取整 1.00；σ_hist = 0.70 仅作功效规划输入，不作阈值函数）**且每 seed 过安全门**（峰值 ≤1500 kN、band ≥90%、零穿透，定义按 `evaluate_decompose` 现行字段）。PASS 后对最优 seed 跑 `scripts/probes/judge_window_multiset.py` 多集确认（ADR-088），无符号翻转方可写入论文。
  - 每 seed 相对 23.84 的符号计数、逐 pair 列距分解、reward 轨迹（0/5/10/15/20 全程）= **必报诊断**，不作门。
  - 否则判**"在当前奖励面与 20 次更新预算下，学习层相对其 BC 初始化无 ≥1.0 m 列距改善"**（限定语强制，不得写"MARL 无用"）。不补救加跑。ep20-only 正信号 = 待确认信号，不作 claim。
- **修订 2（seed 池化路径，回应 m12 / Meth#1）**：先跑位级等价探针（闸 4.1）。**PASS** ⇒ seeds 0–2 沿用既有 checkpoint，仅在锁定评估工具下复评（不重训，其读数入 5-seed 样本）；**FAIL** ⇒ seeds 0–2 重训（同 seed、新 run_tag）。两条路径的 μ5 口径一致。
- **修订 3（纯 MARL 臂，修订决策 5）**：
  - 动作映射（实现前写死）：`ed_i = clip(0.5·(a_{i,1}+1), 0, 1)`；`ab_i = 1 if a_{i,2} ≥ 0 else 0`；222 s 充风互锁由 env 强制（不变）；安全层、奖励、训练超参与学习臂一致；**实现前审计 obs 各维来源，若含规则层输出特征，置安全默认并在 metadata 记录**。
  - 探针判据（12 min，先于任何长跑）：≥1 整集完成；无 NaN/inf；三列走完全程或到停点；安全层介入率有日志；充风互锁无违例旗标；reward 量级与 M0 训练 reward 同数量级。任一不满足 ⇒ 不启动 5-seed 战役，报告即停。
  - 判据：同 seed 序号配对差 `d_i = gapB_i − gapA_i`。"规则层必要" ⇔ 任一 B seed 破安全门，或 `mean(d) > 0` 且单侧配对 t（α=0.05）显著；否则"必要性未建立（等预算、无 BC、有安全层条件下）"。
- **修订 3 的实现细化（2026-12-03，开训前；不改判据，只固定实现语义）**：  - AB 施加档 = `AB_NOTCH_LEVELS[2]`（−0.20 = 70 kPa）；0 = 缓解。索引 1 是 −0.05，**不是** MIN。
  - direct 模式在 env 侧启用低速强制缓解（`ab_low_speed_release` 默认 true、margin 2 km/h），与 `loco_notch` 安全链同口径。
  - `obs[3]/obs[4]` 置 0 安全默认；协同牵引注入在 direct 模式关闭；不调用规则基线预览。
  - 控制器新方法 `MultiLocoController.get_action_direct_ed_ab`；env 键 `action_mode: direct_ed_ab`；配置 `configs/experiments/formation_ed_ab_3train_1plus108_w20_direct.yaml`（`bc_episodes: 0`）。
  - 验证：`tests/test_direct_ed_ab.py` 6 项通过；`test_fleet_decompose.py`、`test_notch_incr.py`、`test_train_fleet_env.py` 全部通过；direct 配置生效守卫 33 项无死配置。
- **修订 3 的探针结果（2026-12-03，阻塞）**：压力探针（周期 AB）走完全程、零充风违例、安全介入 1 549 次；常规非编队启发式 FAIL（跟随列落后 4.9/11.3 km、reward −176k）；编队感知诊断 FAIL（列距误差 369.5/1 298.6 m、reward −143k，证据 `outputs/logs/adr103/manifest_probe_direct.json`）。结论：**纯 MARL direct ED/AB 臂在当前动作空间（ED∈[0,1] + 二值 AB、无牵引）下无法维持编队**，B 臂结构性不可行 ⇒ 暂停 B 臂，等待方向决策。**不得**用"B 失败"直接推"规则层必要"——预算（20 次更新）与动作空间（无牵引）两个混杂未分离。
- **修订 4（开训闸，全部通过才可开跑）**：
  1. **位级等价探针**：d163394 vs 工作区，同 env seed、同初速、200 步窗，reward/obs 逐位一致（或差异清单 = 0）。
  2. **生效配置守卫**：`scripts/check_env_cfg_effectiveness.py` 对 w20 配置通过（新开关运行时不生效 = 无静默分歧；ADR-077 教训）。
  3. **评估工具锁定**：M0 与 BC 在**当前**评估脚本下复评，复现 24.54 / 23.84（容差 0.01 / 0.02）——旧 JSON 由旧评估代码产出，不得直接当对照。
  4. **manifest**：每次训练登记工作区哈希、配置快照、生效配置探针输出、产物路径、起止时间；无条目不开跑。
  5. **串行次序交错**：A-s3 → B-s0 → A-s4 → B-s1 → B-s2 → B-s3 → B-s4（schtasks 独立进程树，同机串行；>5 分钟长跑不得进 IDE 终端）。
- **修订 5（报告要求）**：终表附逐 pair 分解（C14/M10）；增加**"训练权重强制零输出"评标行**（应 ≈ 24.54；偏差 = 调制通道影响的量化，回应 Meth#9）；负结论措辞按修订 1 限定语；鲁棒性行（5 初速/留出段）继续只作报告并带"单策略、单 seed"标注（M9）。
- **裁决留痕**：三方发现逐条裁决见 `CLAIM_EVIDENCE.md` 结果区（2026-12-03）。误报两条留痕：Meth#4 前半"门不可证伪"（钳制 1000 ≠ 门限 1500，门可失败）；Meth#8 前半"BC 目标不明"（教师动作 = 全零调制，代码有断言）。
- **不做**：不提交工作区未提交改动（归属此前会话，按 `GIT_COMMIT_RULES` 另行处理）；不改任何已归档结果；不换研究方向；不起"第 15 投"以外的任何新训练方向。
- **相关**：ADR-042 / 088 / 096 / 097 / 098 / 101 / 102；`docs/rules/CROSS_AGENT_REVIEW.md`；规则第 12 条（多集过门）与 ADR-097 的口径张力由修订 1 的多集确认步骤衔接。

## ADR-104 A 臂 5-seed 确认先行；纯 MARL 对照臂 B 暂停（动作空间结构性不可行）- 2026-12-04

- **状态**：✅ owner 2026-12-04 选 (a)。
- **触发**：ADR-103 修订 3 的探针结果（2026-12-03）：压力探针 PASS liveness（12.4 min 全程、零充风违例）；常规非编队启发式 FAIL（跟随列落后 4.9/11.3 km、reward −176k）；编队感知诊断 FAIL（列距误差 369.5/1 298.6 m、reward −143k）。结论：direct ED/AB（ED∈[0,1] + 二值 AB、无牵引）在当前动作空间下维持不了编队。
- **决策**：
  1. **B 臂不在本轮运行**。B 的"不可行"作为有据的负结果/可行性发现报告（证据 `outputs/logs/adr103/manifest_probe_direct.json`）；**不得**用 B 的失败直接推"规则层必要"（预算与动作空间两个混杂未分离）。
  2. **A 臂 5-seed 确认**：seeds 0–2 在锁定评估工具下复评（不重训，读数入 5-seed 样本）；seeds 3/4 用 `formation_ed_ab_3train_1plus108_w7edab20.yaml` 从头训（20 次更新、n_env=4、31 500 步、每 seed 自己的 BC 热启动），输出 `outputs/checkpoints/formation_10kt_1plus108/w20_5seed_20261204/s3|s4`（三目录同换）。
  3. 判据沿用 ADR-103 修订 1（对照 BC 23.84 m，μ5 ≤ 22.84 m，每 seed 安全门，PASS 后多集确认）。
  4. B 臂若日后保留，须重新设计动作空间（含牵引）与预算，另立 ADR；不在本轮。
- **开训闸**：4.1/4.2/4.3 已过（位级等价、生效配置、M0/BC 复评）；B 臂 4.4 失败但 B 已移出本轮；A 臂沿用既有 `modulate` 路径，无新机制，无需新探针。**watchdog/closer 必须先注册**（本地长跑心跳），再启动。
- **成本**：A-s3/A-s4 各约 6–8 h，串行约 14–16 h；re-eval 3 × 约 15–20 min。
- **完成判据**：训练 `run.log` 含"训练完成" + `train_history_*.csv` 行数 == 20 + `exit_code.txt == 0`；re-eval exit 0 且读数复现。
- **相关**：ADR-042 / 088 / 097 / 101 / 102 / 103；`outputs/logs/adr103/manifest_probe_direct.json`；`CLAIM_EVIDENCE.md`。
- **更正（2026-12-05，事实层，不改本轮决策）**：上述「动作空间结构性不可行」的前提**不成立**。2026-12-03 的编队探针使用的是 `get_action_direct_ed_ab` 把 ED 裁到 `[0,1]` 的版本（无牵引权限）。环境 `train_env.py:670-672` 本支持 `ed_frac<0` = 牵引且过安全层；放开映射后，同一编队启发式探针全程 49.6 km 最终列距误差 −1.4 / +97.8 m、零充风违例、峰值 1 374.9 kN（`outputs/logs/adr103/probe_traction.json`、`manifest_probe_traction.json`）。⇒「不能维持编队」是映射缺陷所致，不是动作空间的结构限制。B 臂本轮不跑的决策可仍由预算/优先级支撑，但**不得再引用「结构性不可行」作为理由**；探针 band_rate 0.29、为启发式，不得当性能基线。

## ADR-110 阶段 1 预算曲线筛查终止（ep81/120，护栏触发，无正信号）- 2026-12-07

- **状态**：✅ owner 2026-12-07 同意按预注册规则收口（“同意，做你的改动”）。
- **触发**：阶段 1 云窗口（1 seed × 120 轮预算曲线筛查）2026-12-06 17:58 启动；2026-12-07 06:25:36 在 ep82 rollout 触发 `BREAK_LINE`（ep80 全程快评 peak 1 360.4 kN vs ep60 1 261.5 kN，上行 7.84% > 2% 容差）；`exit_code=143`（自停机），非崩溃、非 1 500 kN 破线。closer 06:26:37 停机并复核 `Status=Stopped / StoppedMode=StopCharging`，`CLOSEOUT_OK`。
- **一手读数（本地 fixed-60，主口径）**：

| ep | gap (m) | peak (kN) | band | rear_end | vs BC 23.841 |
|---|---:|---:|---:|---:|---:|
| 20 | 26.027 | 1 300.3 | 100% | 0 | +2.186 |
| 40 | 26.135 | 1 361.8 | 100% | 0 | +2.294 |
| 60 | 26.425 | 1 261.6 | 100% | 0 | +2.584 |
| 80 | 27.725 | 1 315.0 | 100% | 0 | +3.884 |

- **云端快评（护栏口径）**：25.23 → 24.65 → 24.74 → 27.93 m；ep80 与本地同向恶化（27.93 vs 27.73），早前“云端更好”的背离消失；四点 band 100%、rear_end 0。
- **安全/稳定性**：所有评估点 band 100%、rear_end 0、peak < 1 500 ⇒ 安全门通过；失败点是 gap 与峰值上行，不是安全性。reward best ep46 95 595.8；ep47/48 两连击后恢复、ep79 单集 21 343 后回升 ⇒ 无持续塌缩，停训由快评护栏触发。
- **成本**：余额 66.62 → 51.64（可见 14.98 元；~12.5 h × 1.52 ≈ 19 元，滞后结算已基本结束）；实例保持 StopCharging，仅剩磁盘/快照级费用。
- **决策**：
  1. **阶段 1 收口于 ep81**；不 resume、不补 120、不加 seed。120 轮端点未观测，原因是预注册护栏在 ep80 快评后触发，且最近 3 个 checkpoint（40→60→80）不是改善，按 `PROGRESS_2026-12.md` 阶段 1 决策树不满足 160 轮延长条件；这是协议内终止，不是事后选点。
  2. **判决措辞**：该预算曲线**无正信号**；停止加预算/加 seed；阶段 2 pilot 仍可做；**不得写“学习层不行”**，只写“该预算曲线无正信号”。
  3. **论文层**：阶段 1 只作 **1-seed 预算筛查**写入局限（81/120、护栏终止、26.03→27.73 m vs BC 23.84）；不升主 claim；不写“120 轮完整曲线”；不与 5-seed 的 25.17±0.53 当同一分布比较。
- **证据**：`outputs/results/decompose/*stage1_s0_120ep*_ep20/40/60/80.json`；`outputs/results/stage1_s0_120ep_20261206_backup/`（run.log、train_history、metadata、4 个快评 JSON、exit_code、BREAK_LINE）；`outputs/logs/stage1_status.md`。
- **相关**：ADR-042（协议）/ 070（塌缩护栏）/ 071（快评护栏）/ 088（多集判决）/ 103–104（5-seed 与预算）。

## ADR-111 阶段 2 直接臂前置：三档 AB 与 BC 非负规则 ED 限制 - 2026-12-07

- **状态**：✅ 规则冻结（v7.2 + 2026-12-05 cross-agent 修正）；**2026-12-07 由 ADR-112 修订为四档**（三档 probe band 62.9% fail）；本 ADR 保留为历史口径。
- **触发**：`PROJECT_PIPELINE §0.1` 下一步“阶段 2 前置：三档 AB + BC 非负规则 ED 限制写入 ADR”；v7.2 冻结与 Adversary 2026-12-05 修正见 `PROGRESS_2026-12.md`“阶段 2 前置”。
- **决策**：
  1. **直接臂 AB 三档**：`notch = notch_from_throttle(a2_eff, allow_cyclic=False)`（`src/train_dynamics/braking.py:310`）；若得 `EMERGENCY` 则降为 `SERVICE`。可落三档 = **RELEASE / MIN(70 kPa) / SERVICE(140 kPa)**；`a2 >= 0` = RELEASE。现有 `get_action_direct_ed_ab`（`src/controllers/multi_loco_controller.py:1502`）是二值 MIN/RELEASE；三档属新增代码，必须先实现 + 单测 + 映射审计，再进 pilot。
  2. **BC 目标的符号限制**：`ED_rule >= 0` ⇒ `a1 = clip(ED_rule/ED_max, −1, 1) ∈ [0,1]`；直接×BC 格**没有牵引样本**。“两臂都带牵引”只对动作空间成立，不对 BC 初始化成立。直接×BC 的结论只能写“**非负规则 ED 克隆下的直接臂 pilot**”；若必须测带牵引的 BC，另立 ADR 定义 signed teacher，不得把当前规则映射冒充满幅牵引。
  3. **pilot 口径**：2×2（残差/直接 × BC/从零）；pilot 只写“该配置有无信号”，全量 5 seeds 才写稳定信号；不对动作空间作因果结论；直接×BC 前置 = 本 ADR + 映射审计；残差臂 = R3 牵引变体，不推回 R3。
  4. **映射审计**：记录离散化前后压力差与每 1 000 步切换次数；>50 次/1 000 步 ⇒ 改三档 logits 头，另立 ADR。审计通过前不开训。
- **成本/下一步**：阶段 2 pilot 4 run ≈ 69 元云或本地（v7.2 换算）；云窗口按红线 1 另批规格/单价/总价/墙钟；本 ADR 不启动任何训练。
- **相关**：ADR-042 / 088 / 103 / 104；`PROGRESS_2026-12.md` 2026-12-05“阶段 2 前置”；`docs/knowledge/TRAIN_ENV_SAFETY_KNOWLEDGE_BASE.md`。

## ADR-112 阶段 2 直接臂 AB 修订：三档→四档（CYCLIC 50 kPa 回归）- 2026-12-07

- **状态**：✅ owner 2026-12-07 要求继续；本 ADR 修订 ADR-111 的三档口径，改为四档。
- **触发**：ADR-111 三档 probe FAIL：band **62.9% < 90%**（peak 932.1 kN、rear 0、switches 10.3/1000、route_end 49 600.5 m）；规则教师 **39.7%** 的 AB 步为 CYCLIC(50 kPa)，三档 CYCLIC→MIN(70 kPa) 制动力偏强，速度带崩（`outputs/logs/stage2/probe_direct_ab_three_level.json`）。
- **决策**：
  1. 四档 = **RELEASE / CYCLIC(50 kPa) / MIN(70 kPa) / SERVICE(140 kPa)**；`notch_from_throttle(a2, allow_cyclic=True)`；EMERGENCY→SERVICE。
  2. BC 目标：规则 CYCLIC→a2=-0.05、MIN→-0.15、SERVICE→-0.55、RELEASE→+0.5；映射误差 **0 kPa**。
  3. 配置 `direct_ab_levels: 4`；2×2 设计不变；未过 G3 probe 不开训。
- **证据**：`outputs/logs/stage2/direct_ab_mapping_audit.json`（四档 PASS）；四档 probe **PASS**：band **1.000**、peak **942.2 kN**、rear 0、switches **3.25/1000**、route_end **49 600.5 m**；2×2 于 2026-12-07 18:17 启动（residual_bc 先跑）。
- **相关**：ADR-111（被本 ADR 修订）/ 103 / 104；`docs/reports/stage2_window_20261207_checklist.md`。

## ADR-113 阶段 2 2×2 pilot 收口：3/4 已答 + direct_bc 补跑；口径差补记 - 2026-12-08

- **状态**：✅ 已收口（2026-12-09 01:03，实例 `StopCharging` + `CLOSEOUT_OK`）；本 ADR 记录阶段 2 pilot 的事实、口径差与收口规则；全量投入仍由 owner 决定。
- **触发**：handoff 2026-12-08；2×2 pilot 在 `direct_scratch` ep10 破安全门后停窗，`direct_bc` 因 BC 判据 `|mean|→0` 口径失败未跑。
- **事实**：
  1. `residual_bc` 本地 ep20 27.935 m（vs BC 23.841，+4.094）；`residual_scratch` 55.358（+31.517）；`direct_scratch` ep10 66.608 / peak 1 593.1 / band 0.8487，云端 quick-eval peak 1 761.0 / band 0.8481 ⇒ 破安全门，不引用性能读数。
  2. `direct_bc` 15:31 rc=1 的根因是 BC 判据仍用 modulate 的 `|mean|→0`；`fit_mse 0.00156 < label_var 0.166` 已过。已在 `fleet_spec.py` 加 `_direct_mode` 豁免与 direct 标签分支；2 步冒烟 `pass=true`。
  3. 旧 closer 误停机：旧 tag 的 `exit_code.txt`/`BREAK_LINE` 触发 StopInstance，误杀新窗口；开窗规则 = 新 tag + 清旧 closer 进程 + 清旧 marker。
  4. `direct_bc` BC judge **PASS**（`fit_mse 0.001561 < label_var 0.165933`；`_direct_mode` 豁免 `|mean|`）；ep10 云端 quick-eval **BREAK**（peak **1 516.6 > 1 500**，01:01:37）；本地 fixed-60 ep10 gap **565.862 m**、peak **1 660.58 kN**、band **0.9870** ⇒ 破安全门，不引用性能读数。
  5. seed-100 主臂复核（2026-12-09，本地 0 元）：`residual_bc` ep10 27.017 / ep20 **26.760 m**（vs BC 23.841，**+3.176 / +2.919**），peak 1 391.7 / 1 313.6 kN、band 1.000、rear 0；仍无正信号，安全门通过。只补主臂一格，其余三格仍为 seed 0。
- **判决**：2×2 pilot **4/4 已答**，四格均无正信号；两 direct 格破安全门；BC 先验未救回直接臂。按 §6 阶段 2 闸门，pilot 无正信号 ⇒ **不自动升级全量**（5 seeds × 4 格 ≈346 元）；若 owner 要全量，另立窗口/预算。
- **成本**：约 **3.1 元**（2.0 h × 1.52）；余额 89.28 → 约 86.2。
- **口径差（补记，不追溯改写已跑结果）**：
  1. pilot 实际 **seed 0**，v7.1 冻结登记为 seed 100；四格内部一致，但未按登记执行。
  2. 实际 **20 updates**，v7.1 表按 40 updates 计 69 元；与 ADR-103/104 的 20 次更新主研究一致。
  3. 本轮代码含未提交改动（signed ED、四档 AB、BC 判据修复）；按 pipeline line 407 记录 dirty-tree hash（`outputs/logs/stage2/dirty_tree_20261208.txt`，相关 diff `c4bbed76…`），不提交 git。
- **收口规则**：
  1. pilot 只写“该配置有无信号”；`direct_scratch` 记“破安全门、无信号”，不得当性能读数。
  2. `direct_bc` 补跑按 20 ep / seed 0 / 四档 AB；ep10/20 本地 fixed-60 判有无信号。
  3. 阶段 2 全量（5 seeds × 4 格）须 owner 另行批准；pilot 无正信号不自动升级。
- **预算/工期口径（2026-12-09 核对）**：346 元 = 20 run × 48.2 核时 × 0.359 元/核时，是 v7.1 估算；当前实例 8 vCPU / 1.52 元/h 折合 0.1795 元/核时，同核时约 173 元，按本轮实测约 140–180 元。**未批、非必做**；pilot 无正信号不升级。4–6 周无实测依据，不写承诺。
- **相关**：ADR-111/112；`PROJECT_PIPELINE §0.1/§6`；`PROGRESS_2026-12.md` 2026-12-08 节；`outputs/logs/stage2/dirty_tree_20261208.txt`。

## ADR-114 阶段 3 同条件 MPC R2：适配清单、调参预算与失败归因（返工；reference rerun ≠ R2）- 2026-12-09

> **⛔ 路线已被取代（2026-12-17 ADR-122）**：不再继续把 Song2026 Tube MPC 移植适配为主表 MPC 行；改为本项目自建标准 MPC。以下 R2 清单与旧结果保留为历史/内部参考，**不得充当新主表 MPC 行**。

> **2026-12-09 ADR-115：MPC 对比已从论文正式移除**（Song2026 仅作领域代表算法，主对比 = 同协议 BC / 规则 / 学习）。本 ADR 的 reference / dynamic-gap 结果仅作**内部研究 / future work**，不作论文 claim、不阻塞投稿；同条件 R2 的 env 级 ATP/安全层留 future work。

- **状态**：🔄 **部分完成**（2026-12-09 晚）。`r2_local_20261209` 是外部参考入口 `evaluate_mpc_tube.py` 的复跑（1.0 s / 无 ATP / 自有 ETCS 包络 / 固定 D_DES），**不是** R2；`r2_dyngap_20261209` 已补**动态目标**（`--dynamic-gap`，dynamic 95.031 / rear 665），ATP/安全层已尝试（`r2_safety_20261209`：peak 1 555.9 > 1 500、gap 156.45），但 wrapper 与 L3/AB 冲突，**env 级集成未完成，R2 未定稿**，不得引用为同条件对比。
- **触发**：阶段 2 pilot 收口（ADR-113）；owner 2026-12-09 确认 MPC 自研在役；`PROGRESS_2026-12` 阶段 3 计划（line 120/145/173/193/249）写明 R2 = **同 plant、0.1 s、车钩、ATP、安全层、动态目标**，对称调参，R3↔R2 代价对应，信息隔离，≤20 组/≤50 核时，R1 ±20% 只作实现校验。
- **目标**：把主表 MPC 行从 external reference 升级为同条件 R2；产出可与本文方法同表对照的 R2 读数；R2 差不得写「MPC 不行」，R2 好不得写「优于 MPC」，除非同条件且统计显著。
- **适配清单（逐项状态；未打勾 = R2 未完成）**：
  1. **plant**：✅ `TrainDynamics` MT-2 / Newmark-β / 0.1 s 动力学子步；参考入口已同源。
  2. **控制步**：✅ 参考入口 `DT_DYN=0.1 s`（与 RL 原始步同源）、`DT_MPC=1.0 s`（与 RL `decision_interval=10×0.1 s` 同源）；计数型指标按秒统一（KB §10.9）。
  3. **ATP**：🔄 已尝试 `--safety-layer`（RL `SafetyLayer` 的 ETCS/ATP）；`r2_safety_20261209` ATP=770；但结果 peak 1 555.9 > 1 500，**env 级接入未完成**。
  4. **安全层**：🔄 已尝试 `--safety-layer`（同 RL `SafetyLayer`）；`r2_safety_20261209` 结果 peak **1 555.9** / gap **156.45** / rear **328**，**破安全门**；wrapper 的 net-action 与 MPC L3/AB 语义冲突，**不是有效 R2**；需 env 级集成。
  5. **动态目标 gap**：✅ 已实现 `--dynamic-gap`（控制器跟踪与 RL 同源的 `1.1×d_safe`）；`r2_dyngap_20261209` 结果 dynamic **95.031 m** / peak 270.952、rear **665**、peak 1 384.318 kN、band 96.31%（fixed-target reference：103.113 / 789）。剩余 ATP / 安全层仍未满足。
  6. **初速/起点/剖面**：✅ fixed-60、起点 4 300 m、`shuozhou_ningwuxi_beidaniu_49km`、`max_steps 31500`。
  7. **车钩**：✅ `--coupler mt2`；MPC 内部模型无车钩力、plant 同源，表注写明。
- **已完成的只是外部参考复跑（非 R2）**：`r2_local_20261209`，2 467 控制步 / 13 min / 0 元；fixed gap 140.073 / peak 359.033；dynamic 复算 103.113 / 245.910；peak 1 384.587 kN、band 96.31%、rear 789；与归档 `tube_v3_mt2_20261114_r2` 逐位一致。**这些数字只能作 external reference，不得当 R2。**
- **调参预算**：R2 未开始；按计划 ≤20 组配置、每组 1 次全程评估、连续 3 组无改善早停、≤50 核时；R3 同预算；R1 ±20% 只作实现校验。
- **失败归因**：预算用完仍不收敛、单测不过、与 R1 量级差异无法解释，才算「适配失败」；不得称 MPC 不行。
- **成本**：本轮参考复跑 0 元；R2 实现/调参成本另报，不沿用 346 元。
- **交付**：R2 同条件入口 + 同 plant/0.1 s/ATP/安全层/动态目标 + 调参记录 + 对比表；论文 Table 2 在 R2 完成前保持 external reference；不新增 MPC 贡献 claim。
- **相关**：ADR-094/096/113；`MPC_BASELINE_KNOWLEDGE_BASE.md §10`；`PROGRESS_2026-12` 阶段 3 节；`PROJECT_PIPELINE §0.1/§0.4/§6`。

## ADR-115 论文主对比收口：不设 MPC 对比行；Song2026 仅作领域代表算法引用 - 2026-12-09

> **⛔ 已废止（2026-12-17 ADR-122）**：恢复同环境 MPC 对照，且 MPC 由本项目自建标准实现，不沿用 Song2026 Tube MPC 复现路线。本条以下决定与论文删除 MPC 行的处理仅作历史留档，不再约束新稿。

- **状态**：✅ owner 2026-12-09 决定（对话原话：“那我们就不加 MPC 对比了，只作为重载列车编队领域的代表算法”）。（已被 ADR-122 废止）
- **触发**：MPC 外部参考行条件不对齐（1 s / 无 ATP / 无安全层 / 固定 gap；R1 `song2026_tubempc_复现报告.md` 的 downhill 5.417 m/s / 174.8 m / 947.2 kN vs Song 原文 0.44 / 0.66 / 330.4）。若作为对比，会被 Song 及审稿人质疑“弱化基线”；用户逻辑：复现的 MPC 弱于 Song 原文时，“打败 MPC”不能说明方法好。
- **决策**：
  1. 论文**删除 MPC 对比表**与正文/摘要/结论中的 MPC 数字（103.11 / 100.61 / 140.1 / 1 384.6 / 0.0686）。
  2. Song2026 的 Tube MPC 在 related work 仅作“**重载列车编队领域代表算法**”引用，不作基线、不作对比。
  3. **主对比 = 同协议 BC / 规则 / 学习**（24.54 / 23.84 / 25.17 m）；主 claim = 学习层未超过 BC 的负结果；MPC 同条件对比列入 **future work**。
  4. `CLAIM_EVIDENCE` 移除 C23/C24/C37；C3/C4 改为非对比；`check_claims` **25/25 PASS**（2026-12-10 实测；原记 26/26 为笔误）。
- **影响**：`RESEARCH_POSITIONING.md` 的“主对比 = Tube MPC + 本文方法”在本论文范围内由本 ADR 取代；`PROJECT_PIPELINE §0.1/§0.4` 的 R2 降为 future work/内部诊断；`main.pdf` 6 页，无 MPC 数字。
- **相关**：ADR-042/096/099/114；`main.tex` / `main_zh.md`；`CLAIM_EVIDENCE.md`。

## ADR-116 路线改判：暂停 5×120 长训练，先做学习层可学习性诊断（D1–D4）- 2026-12-13

- **状态**：✅ owner 2026-12-13 拍板（对话原话：“更新当前的计划文档，然后开始执行”）。本条**只改执行顺序与开窗门槛**，不改主判据、不改安全层、不改任何已归档读数；论文口径（ADR-115 不设 MPC 行、ADR-098 不把 Standard MAPPO 放进当前矩阵）在本论文范围内**不变**。
- **触发**：2026-12-12 与指导学长讨论后 owner 提出四点（是否换 CS 领域方法 / 未收敛是否须换收敛模型比较 / 规则层是否过重以致 AB 被“写死” / 是否在同环境直接实现 MPC 与标准 MAPPO）；owner 2026-12-13 要求按“诊断先行”重排并开工。
- **事实（一手，均可复算）**：
  1. **AB 学习通道五种子全程未越阈**：`ed_audit_*_stage05_clip_s[0-4]_r0.npz` 的 `rl_actions[:,:,1]` 极值 0.0168 / 0.0246 / 0.0047 / 0.0107 / 0.0140，`|·|>0.15` 命中 **0** 次；BC 仅 0.0019。⇒ 该通道在确定性评估中一次也没有改变执行指令，与论文「mask AB = 主运行」一致。
  2. **奖励与列距目标不同序**：同为 fixed-60 单集确定性评估，s3 回报 3 073 / gap 25.50 m、s0 15 517 / 25.74 m、s4 26 520 / 25.08 m、BC 27 498 / 23.84 m。⇒ 回报不能单调指示列距优劣。
  3. **长训练同向**：stage1 单 seed 81 轮，评估回报 6 439→21 291→36 401（ep20/40/60）上升，同期 gap 26.027→26.135→26.425，ep80 27.725（ADR-110 记“无正信号”）。⇒ 回报上升与列距恶化同时发生，加轮数不等于接近目标。
  4. **规则组件贡献可检测（阶段 0，同 ckpt 消融）**：去坡度前馈 118.099 m / 1 553.2 kN（破线）、去循环迟滞 132.051 m、GA 回默认 29.184 m / 2 153.1 kN；去 ED-AB 协调 24.410 m / 1 315.0 kN（gap 略好、peak 与安全事件变差）。⇒ 规则层不是可随手删除的薄壳，且 AB 相关组件对结果影响最大。
  5. **直接动作臂未获充分验证**：2×2 pilot 中 `direct_scratch` ep10 peak 1 593.1（云端 1 761.0）、`direct_bc` ep10 1 516.6（云端）/1 660.6（本地），均在 10 轮内破 1 500 kN ⇒ 只能判“该预算/该映射下不安全”，不能当已充分调过的直接动作基线。
  6. **D1 首轮（2026-12-13，随机采样 3000 步）**：AB 均值 −0.0082 / σ 0.0503 ⇒ 阈值 ±0.15 位于 **2.82σ**；40/9000 步·智能体越阈（0.44%），10 次触发请求 **0 放行**，10/10 被 **222 s 充风门**拒绝（refill veto 2503，hold 0，车钩门 0）。⇒ 判据 ② 命中：可达但被门控拒绝（充风门），证据 `outputs/results/diag_20261213/d1_ab_channel_seed0.json`。
  7. **D3 四臂（2026-12-14，3 评估种子均值，base 已与 M0 逐位同源）**：AB 抑制 gap 24.745→**150.548 m**（band 1.000→0.852、安全事件 ×76、ED 被迫 0.736→0.899）；AB 强制提前 gap→**18.562 m** 但 peak **2673.0 kN**、band **0.409**、viol 48.3 万步；ED +0.5 让 gap 24.745→**514.518 m**。⇒ **AB 是列距主导杠杆且权限客观存在**，但“更早/更多 AB”越过 1500 kN 安全线与 2250 kN 紧急门限 ⇒ 安全走廊窄、奖励安全项反向压制；`ed_min` 重跑中。证据 `outputs/results/diag_20261213/d3_summary.json`。
  8. **D3 `ed_min` + D2 修订（2026-12-14）**：`ed_min`（−1,0）gap **38.907 m**、peak 1385.5、band 0.967、reward **+73 210** ⇒ 五臂里**回报最高的一臂列距比 base 差 14.2 m**，而列距最好的一臂（`ab_on` 18.56 m）回报最差（−2.3M）。81 轮逐分量 corr(total, `speed_band`)=**+0.995**（sd 0.805）vs corr(total, `gap_eff`)=+0.771（sd 0.097）⇒ **回报波动由速度带项主导**；五个 seed 学到的 ED 均为负偏置（−0.008…−0.015 = 少制动），方向与“回报升高、列距变差”一致。⇒ 负结果主因 = **奖励在奖励少制动**（D2 判据命中），AB 接口为第二层原因。
  9. **D2b 参考速度表错位（2026-12-14，归档轨迹离线复算）**：base 均速 **59.54 km/h** vs 参考 **63.23 km/h**（−3.69），速度带 **−4.587/步**；`ed_min` 62.29 vs 62.84，−1.466/步；Δ **+87 238**，与整程回报反转同量级。⇒ **参考表比当前规则基线实际速度高 3.7 km/h**，速度带项持续奖励“跑快”，与列距目标反向；BC 学规则层（59.5）、RL 被拉向 63.2，是 BC 23.84→RL 25.17 的结构性原因。分段收益集中在 13.4–26.9 km（+10.5/+13.0/+7.6 每步）。
- **判决（三条齐：可复现证据 + 原计划前提失效 + owner 确认）**：
  1. **暂停 5×120 长训练**。原计划前提 = “20 轮预算不足，加到 120 轮可能改善”；事实 1/3 表明 AB 通道无效是**动作语义与阈值设计**问题（±0.15 阈值距当前策略输出 6–30 倍），不是轮数问题，加轮数只能把“回报更高、列距更差”训练得更稳。
  2. **先做 D1–D4 四项诊断**（定义与判据见下），云端 0 元、本地归档 + 整程确定性评估；读数写 `outputs/results/diag_20261213/`，结论写 `DIAGNOSTICS_2026-12.md`。
  3. **开窗闸**：四项结论齐之前，**不改动作空间语义、不改安全层、不开训练窗、不动主判据**；架构修改须另立 ADR 由 owner 拍板。
  4. **恢复长训练的条件** = 架构修改 ADR 批准 + `PROJECT_PIPELINE §0.8.2` 启动检查单全过 + 收账 closer 已注册且心跳 rc=0（铁律 12）。
  5. **对比矩阵（MPC / Standard MAPPO 同环境）**列为**架构定稿后**的下一阶段候选，届时另立 ADR 并报预算；本条不改变 ADR-098 / ADR-115 的论文口径，也不复活 ADR-114 的 R2 结论。（**2026-12-17 ADR-122 覆盖**：恢复自建标准 MPC 与 Standard MAPPO 同环境对照，不再等待架构定稿，亦不复活 ADR-114 的 Song Tube MPC 复现路线；其余诊断/单因素/安全与开窗闸继续有效。）
- **诊断闸（D1–D4；每项都必须写“判据命中 ⇒ 修什么”）**：
  - **D1 AB 学习通道全链路**：产出「策略输出分布 → |ab_mod|>0.15 命中 → 过充风门(222 s) → 过车钩门(0.6) → 改 `env_final_ab` → 改 gap/peak」六段计数。判据：① 若采样有效幅度（均值±3σ）不覆盖 ±0.15 ⇒ 判“动作语义不可达”，改 AB 动作设计；② 可达但全被门控拒绝 ⇒ 判“权限被门控封死”，改门控语义；③ 放行但轨迹无改善 ⇒ 判“该杠杆无收益”，转 D2/D3。
  - **D2 奖励–目标对齐**：产出逐分量符号表（`train_reward_terms_*.csv`）+ `gap_eff` 平坦区宽度（`actual_gap ∈ [d_safe, d_eff]` 时正项恒 0 且无罚，`src/environments/train_fleet_env.py:2352`）+ 跨臂 reward↔gap 秩相关。判据：存在“gap 改善而回报下降”的可复现区间 ⇒ 判奖励不对齐，奖励重构须拍板；否则问题在探索/优化。
  - **D3 杠杆反事实**：固定 ep15 ckpt、`--force-residual` 强制整程五臂（基线 / AB 全抑制 / AB 提前 / ED 全加 / ED 全减）。判据：某杠杆能改变 gap 且回报同向 ⇒ 有效学习空间；gap 变而回报反向 ⇒ 与 D2 合并判奖励不对齐；杠杆完全无效 ⇒ 该通道不值得学。**反事实读数只作探针，不得当性能基线。**
  - **D4 观测充分性**：核对生效 obs schema。已核：主配置 `formation_relative_speed_obs` 未启 ⇒ obs 12 维、无前车速度/相对速度维（`train_fleet_env.py:537/993/1727`）。判据：跟随列无法区分“间距收敛/发散” ⇒ 补相对速度维（改 schema，拍板）；若可经速度误差间接区分 ⇒ 记局限。
- **不做**：不改已归档结果；不重跑已收口窗口；不据 D3 探针写“MARL 无用”或“规则层多余”；不把 5×120 写成“取消”（它是被闸推迟的预算）。
- **成本**：云 0 元；本地整程评估按 5 次 × 约 15 min 量级；不注册云 closer、不开实例。
- **相关**：ADR-065/098/103/104/110/113/115；`PROJECT_PIPELINE §0.1/§0.2/§0.3/§0.5`；`PROGRESS_2026-12.md`「2026-12-13 迁移」。

### ADR-116 证据更正（2026-12-14，取代上文冲突的读数及归因，保留诊断先行的决定）

- 事实 1、6：ep15 fixed-60 的五个 AB 绝对最大值为 0.0168 / 0.0246 / **0.0147** / 0.0107 / 0.0139，均未越阈。随机探针错误复用尾列审计行和跨列极值，并重复计算动作保持步。撤回“10 次均被充风门拒绝”和 D1 判据②命中；训练期拒绝原因未知。
- 事实 4、7：`--force-residual` 替代策略输出。`ab_on` 三次均在 31 500 步截断，领航位置 26.46 km，18.56 m 不是整程列距；`ab_off` 仍有 AB 指令。撤回“AB 主导”和“安全走廊窄”的推断。`n_seed=3` 表示同一入口三次 rollout，不能当作三个独立训练种子。
- 事实 8、9 及判决第 1 条的因果解释：`ed_min` 与 `base` 的排序反转成立，但五个实际 ep15 模型在 fixed-60 下相对归档 BC 均为回报下降、列距恶化，且 seed 3 的 ED 修正均值为正。0.995 是相关系数；3.69 km/h 是沿 base 轨迹采样的平均速度差。撤回“参考错位是主因”“加轮数只能更差”。D2 的排序冲突只作诊断，不能证明学习机制或排除预算效应。`ref → flat` 还会改变 `ab_cost` 的触发条件。
- 复核路径与适用范围见 `PROGRESS_2026-12.md`「2026-12-14 D1–D3 证据更正」。本附段不授权改变奖励、观测、动作或启动训练。
- **补测（2026-12-14 整程，取代上述“待核”）**：D1 修订探针得越阈 **37/8130（0.46%）**、请求放行 **9/25（36%）**（充风 7 / 车钩 8 / 速度上限 1）⇒ 瓶颈是阈值距离而非门控全拒。D2 实际策略得 Δ(s0−BC) = 速度带 **−0.563/步**、列距项 +0.027、车钩超限 +0.122 ⇒ 回报差几乎全在速度带项，列距项略偏向更差策略。训练 lr **2e-5**、20 轮累计 KL≈**0.1**、81 轮 **0.680** 且列距同向恶化 ⇒ 20 轮结果是小扰动，不能区分“学习变差”与噪声。

### ADR-116 复核附记（2026-12-14，取代上一条补测中的过度归因）

- **D1**：9/25 是保持窗口内至少一步最终指令符合请求的计数；拒绝原因由决策初态推断，缺控制器分支及配对轨迹。探针未记录终点。只确认随机越阈稀少、确定性五种子未越阈。`approx_kl` 是末轮采样估计，跨更新求和不能证明策略仅有小扰动。
- **D2/D3**：ED 负向两臂与零残差按 r0 配对，列距误差 24.541 → 25.033 / 28.174 m，回报上升；正向两臂均缺完整产物。D2 排序冲突有实例，不能据此断言策略梯度方向。真实 s0 相对 BC 两对有效步误差均变大而 `gap_eff` 略升；仅缩放参考跟踪项无法同时排对这两类冻结轨迹。优先复核奖励，具体改法待审批。
- 证据、反例及缺失记录见 `PROGRESS_2026-12.md`「2026-12-14 ED 扫描复核与奖励筛选」。ED 扫描归 D3，D4 仍为观测充分性。沿用 ADR-116 诊断先行、另案审批及暂停长训练的决定。

## ADR-117 本地 seed2 奖励诊断 A/B/C（2026-12-15）

- **授权与范围**：owner 对“新版奖励实现与验证，并在通过启动检查后进行 A/B/C 三组本地配对训练”答“可以开展”。仅探索性调参 pilot，云费用 0。沿用 ADR-116 暂停正式长训和投稿；正式窗口仍需独立 methodologist。D1 确定性越阈稀少，随机门控归因待查，本次只采集分支；D2 同初速排序冲突触发本案；D3 强制残差仅压力测试；D4 显式相对速度缺失，14 维未获本案授权。
- **处理**：由 `formation_ed_ab_3train_1plus108_w7edab20.yaml` 派生，三组均额外扣 `10·max(v_min−v_lead,0)`（速度 m/s，与现行超速项同尺度）。A 其余原式；B 将效率项整体替换为 `−48/150·mean(|gap−1.1·d_safe|)`，仅平均有效列对，均无效则两对用既有 `_fallback_d_safe()`，危险项始终逐对；C 仅在 B 上 `speed_ref_w=0`，保留 `ref` 查表和 AB 成本。权重 24 是看过旧轨迹后的候选。A→B 只解释列距项整体变化，B→C 只解释在 B 下去参考的条件效应；无第四臂，不能估计交互。按 0/1/2 对有效分别记录步数、分量和；检查缺失率、两对有效步 MAE、相对速度、完程时间，防止以目标缺失换分。
- **配对**：同机 CPU 单线程/worker，seed2，完整规则与 12 维残差、原安全执行链。A→B→C 串行，各自重新采集与拟合 BC（6000 epochs，标签零残差），逐张量核对三组 BC policy/value 与确定性基线读数。每臂上限 20 更新 × 4 rollout × 31500 = 252 万原始步，合计 ≤756 万，另计 BC 和 16 次确定性整程；旧机时估计约 16–22 h 训练另加评估，实际用时待测。本地看护 48 h 上限。任一臂失败即中止队列，保留证据，不以旧策略续训。
- **预注册判读**：每臂 BC、ep5/10/15/20 及共享零残差规则均 fixed-60、起点 4300 m、终点 49600 m，评估上限 45000 步；训练预算内完程（≤31500 步）单列检查。报告各点相对自身 BC、完整规则、A 的列距差和时间差，末两点需同向改善且两对无恶化才记正向线索；有时间代价单列，不宣称无代价。四个更新点走 `judge_window_multiset.py --viol-cap 19384`（ADR-089 路线内诊断，非主判据）。不挑 best，不用单点、loss、总分或单种子作扩训/收敛结论，任何结果均停在本预算。若无信号，查逐窗价值、原始/标准化优势、动作请求、实际门控与环境指令，后续改动需另案。
- **§0.8.2 签核**：
  1. 是。owner 批准上述试验；安全口径沿 §0.5，1000 kN 为内部控制目标与超限计数线，1500 kN 为确定性评估上界。
  2. 是。Jing 等 HHG-MAPPO 的 CBTC 虚拟编组把间距作为主要奖励（原文 `docs/papers/03_formation/Jing2025_VCTS_fulltext.txt:1122–1124`），本案借目标优先级；动态 ATP 目标、有效对 L1、取消参考贡献和数值均属本项目试验设计，不是原文参数。
  3. 是。各臂从头做 BC + PPO，启动拒绝 resume 与覆盖配置。
  4. 是。`scripts/local/reward_abc.py` → `run_training.py` → `src/trainer/reward_pilot.py` 同步快评；确定性 peak >1500 kN、领航绝对带 <90%、穿透、未按时完程或产物异常即停。训练轨迹未到终点/穿透拒绝更新；不据随机单集分数止损。
  5. 是。ADR-070 变奖励续训组合已排除，仍执行上述快评；每次采集分量、训练窗口与 GAE 对齐校验。
  6. 是。`MultiAgent_reward_abc_s2_20261215_235413_closer` 本地计划任务已注册，23:56:34 心跳 rc=0；`verify_closer_settings.ps1` 全通过，启动再查真实任务设置和心跳。无云操作。
- **G2/G3**：主判据和方向不变。冻结 `paired_reward_20261215_recovery/bc_e2` 整程 27466 步逐项重放，0/1/2 对有效各 330/3014/24122 步，三组与独立公式逐项最大差 <3e−14；证据 `outputs/logs/review/abc_seed2_20261215/frozen_bc_e2.json`。低速/停车、部分窗、GAE 边界另有测试；23 步采集仅验接口。v0 审查裁决见 `CLAIM_EVIDENCE.md` 本地奖励诊断段。
- **登记**：`outputs/checkpoints/formation_10kt_1plus108/reward_abc_s2_20261215_235413/` 下 `inputs.json` 锁工作树、配置和参考表，`fingerprint.json` 记环境。基准 HEAD `0b7b49925defd8a2332682253bcd4785e5975cdf` 有未提交改动，以实存哈希为准。各臂 `results/{metadata.json,run.log,heartbeat.json,decisions/}`、`eval/`，总控 `supervisor.log`；`scripts/local/reward_abc.ps1` 注册与启动。中断禁止原地重用标签。
- **执行环境变更（2026-12-16 00:19）**：owner 批准整轮迁云并行后，本地试跑在 A 组 BC 拟合阶段按 `STOP` 中止，目录保留 `FAILED` 与 `A/ABORTED_BY_INTERRUPTION.txt`，不引用；研究设计、奖励与判据不变，执行规格、并行调度与收账见 ADR-118。

## ADR-118 ADR-117 seed2 奖励 pilot 迁至单台 32 vCPU 云主机并行（2026-12-16）

- **授权**：owner 要求评估上云方案并说“按照这个计划开始执行”。批准方案 = `ecs.c9i.8xlarge`（32 vCPU / 16 物理核 / 64 GiB，`cn-heyuan-c`）、60 GiB ESSD、现有镜像 `m-f8z09vbg8hj75vimctli`、整轮迁云重做、运行时间上限 10 小时（含回传收尾）、总费用上限 70 元；探针实查该规格按量单价 5.619 元/h（另有 60 GiB 系统盘约 0.084 元/h，历史记录），预计三组并行总耗时 5–8 h、总价 35–55 元。实时价格高于估算时停机先报；不增加训练量，不改变科学判据。
- **与 ADR-117 的关系**：仅替代其“本地、串行、云费用 0”的执行方式。A/B/C 奖励定义、从头 BC、每臂 20 更新 × 4 环境 × 31500 步、预锁 BC/ep5/10/15/20、fixed-60 整程 45000 步上限、安全停止、多集判决与所有结论限制均继承 ADR-117。仍是单种子探索性诊断，不授权正式长训、投稿、观测、AB 权限或云长期使用；正式窗口仍需独立 methodologist。
- **并行配对机制**：三组在同一台实例上各自独立完成 BC 采集与 6000 epochs 拟合（各 4 个 worker 的 `n_env` 保持不变；总并发 3 组 × 4 worker，不是扩大单臂采样），通过 `reward_pilot_parallel` 的 BC 屏障：三组 BC 就绪后逐张量核对 policy/value 完全一致并各自落 `bc_verified.<arm>.json`，然后才做 BC 评估和更新。A 先跑 BC 确定性评估，B/C 等 `A/eval/bc.json` 后逐字段核对一致性；任一臂失败由 `scripts/cloud/reward_abc_cloud.py` 杀掉其余臂进程、写 `ABORTED_BY_INTERRUPTION.txt`/`FAILED`/`BREAK_LINE.txt`，不全队列带病继续。`input_hashes` 锁配置、源码、参考表与 `run_training.py`；未提交工作区的权威溯源是实存 SHA256，不复用旧机读数。
- **运行与收账**：本地 `reward_abc_cloud.py prepare` 生成 `reward_abc_s2_20261216_003558` 并跑起点/配置生效检查；上传后云上 `run` 校验 `.preflight_ok`、`cloud_gate.ok`、输入哈希及 `reward_pilot_parallel=true`，写独立 ledger `outputs/logs/cloud/lifecycle_<tag>.txt`（启动行 `REWARD_ABC_CLOUD_START`，收尾 `reward_abc_rc=`）。开窗前先注册本地双活 closer（`register_closer_pair.ps1 -PullTimeoutS 3600`）+ `billing_guard.py` 绝对时间兜底，均设 10 h 硬截止；closer 的 `pull_artifacts` 改为可校验归档 `.sha256`、支持 `--pull-timeout-s`，回传未验过则正常触发分支不停机重试。云端总控在正常/失败收尾都打包 `artifacts.tar` 与 SHA256 到 `outputs/results/formation_10kt_1plus108/<tag>/`，正常结束写 `exit_code.txt=0`，失败写 `BREAK_LINE.txt`。另起 `instance_watchdog.sh` 看总控 PID/心跳，心跳超时或总控消失写 `DEAD_*.txt` 触发 closer。停机须复核 `Status=Stopped` + `StoppedMode=StopCharging` 并贴回执；停机后本地校验归档 SHA256 并解包验收，清理计划任务。
- **验收与成本边界**：按进程判活与产物判据，不把本地/云端历史读数混引；本轮全部结论仅同机配对。完成标准 = 三臂各 20 更新训练、5 个预锁点评估（含共享规则）、100 个决策窗文件及两组 BC 一致性证据齐全，三组 judge 输出与归档 SHA256 通过，实例已 StopCharging。时间上限 10 h 到点无论是否完成必须停机；若超出 70 元预算红线或实时价格超过方案，停止并记录，不自动续费。训练与评估过程不改源码/配置，所有执行状态记入 `PROGRESS_2026-12.md` 与 `PROJECT_PIPELINE.md`。
- **执行回执（2026-12-16 00:49 核验）**：实例 `i-f8z70xqhbh9rnxjl0ans` / `47.120.11.234` 于 00:42 开通（60 GiB 镜像 `m-f8z09vbg8hj75vimctli`，实查 5.619 元/h）；双活 closer + billing guard 在启动前注册（截止 10:42:40 / 10:43），billing guard 初始发现的参数缺陷已修为直接传参并回读 rc=0 心跳；00:47:12 supervisor PID 4320 启动 A/B/C 三臂 PID 4397–4399，watchdog PID 4975 盯 4320（初次误盯 4397 已即时纠正，无 DEAD/停机动作），三臂处于 `bc_collect` 且 heartbeat 正常；上传 221 项哈希一致、配置与预检通过、`check_all` 门禁通过。
- **机制补修（00:58）**：隐藏计划任务下 Windows OpenSSH 继承无效 stdin 会在认证后挂起，导致 closer 轮询超时；已给 `closer_aliyun_ecs.py` 的 ssh/scp 加 `stdin=subprocess.DEVNULL`（离线隐藏任务对照 3/3 超时 → 3/3 rc=0，约 1 s），仅重启两 closer Python 由 wrapper 以剩余 584 min 自愈，绝对截止仍约 10:42:56，双活日志 rc=0。此为执行层修复，不改训练、判据或已上传冻结代码。
- **执行结果与收账（2026-12-16 04:07 核验）**：三臂训练和全部预锁评估均实际完成（run.log 在 A 03:40:34、B 03:36:36、C 03:37:01 写「训练完成」；各 20 行 history、80 个决策窗文件、BC policy/value 逐张量一致、全部 15 个确定性评估点 completed=true、最高 peak 1328.32 kN、band 1.0、rear 0、两对有效步误差/缺失分层齐全）。但控制脚本收尾误报：`_verify_arm_records` 在 try 内要求各臂 `results/exit_code.txt`，而该文件只在 finally 写，三臂实际 rc=0（ledger 记 `arms={'B':0,'C':0,'A':0}`）却在 03:40:46 抛 `A: nonzero or missing train exit_code` 并写 `FAILED`/`BREAK_LINE`；归档因此缺 `summary.json`/`verification.json`，其余 509 个成员完整。独立事后审计 `outputs/logs/review/abc_seed2_cloud_20261216/posthoc_audit.json` 逐项复核全部产物与判决，不篡改原 supervisor 状态。
- **收账缺陷与停机**：双活 closer 03:41:32 命中 BREAK_LINE 后，因多 glob 的第二个 `outputs/results/decompose/*tag*` 不存在导致 scp 返回 1；主/备虽已各自完整拉回 5,111,316,480 B 的 `artifacts.tar`，`pull_artifacts` 只在 rc=0 后才校验于是循环重试未停机。独立分块校验两副本 SHA256 均等于 `8324f6989f69a9b9417908036857ca18342f1bf2c8009cb2b400229bda14dd68` 后，按批准计划于 04:07 手动 `instance_state_aliyun_ecs.py --stop`，回执 `Status=Stopped / StoppedMode=StopCharging`，并注销 billing guard（两 closer 计划任务已不在任务列表）；04:11 `inventory_aliyun_ecs.py` 复查 cn-heyuan 已 0 台实例（本轮未执行释放命令，原因未核实；至少确认无运行实例）；两副本产生约 10.22GB 公网流量。本轮只读验收未改源码。2026-12-16 后续实现层修复已落地（未重跑实验）：`reward_abc_cloud.py` 新增 `_record_arm_exit_codes`，在三臂全部正常退出后、judge 与 `_verify_group` 之前把真实 rc 原子写入各臂 `results/exit_code.txt`；`closer_aliyun_ecs.py` 的 `pull_artifacts` 改为逐个 glob 调用 scp，仅当 scp 失败且远端经 ssh 确认该 glob 确实无匹配时才跳过，网络/传输失败仍重试，整次无任何回传或 SHA256 不符仍返回失败不停机。`tests/test_reward_abc_cloud.py` 增加 supervisor 时序集成测试与 optional glob、传输失败、全缺失拒绝三项回传测试。主备重复拉取优化也已实现（仅本地测试，未实机演练）：wrapper 给双活 closer 传同一 `pull_receipt_<tag>.json`，`pull_artifacts` 用共享回执旁的文件锁串行回传；先完成且 SHA256 校验通过的一侧发布逐文件大小/SHA256 回执，另一侧在锁内校验源文件后复制到自己的独立产物目录并复核每个文件，跳过公网 scp；回执缺失/损坏或传输失败仍回退逐 glob 重试。相关 closer 注册/触发/幂等/快评守卫与本次测试合计 49 项通过；本轮未开新云窗口。
- **耗时、费用与判读**：实例 00:42–04:07 约 3.417 h；按 5.619+0.084 元/h 估算计算+盘 19.49 元，双份归档流量 10.22GB×0.8 元/GB≈8.18 元，估算合计约 27.66 元（未查实际账单，低于 70 元上限）；BC 三路并发单线程拟合约 50.2 min，训练+同步评估约 109 min/臂（三臂并行）。同机固定-60 列距：BC 三臂同为 24.684 m，规则 25.378 m；A ep5/10/15/20=25.806/24.998/24.439/25.764 m，B=25.390/25.219/25.413/26.384 m，C=24.686/25.138/25.894/24.997 m。三组均未同时满足末两点改善且两对不恶化。多集判决 B vs A = `NO_DISTINGUISHABLE_EFFECT`（中位 Δgap +1.64%，0/4 可区分），C vs B = `FAIL_MULTI`（−1.55%，1/4），C vs A = `FAIL_MULTI`（−1.21%，1/4）；单种子 20 更新内未观察到稳定正向线索，按预注册停在本预算，不扩训，不推论收敛或方向性结论。

## ADR-119 本地 seed2 观测配对 pilot：C 奖励下 12D 与 14D（2026-12-16）

- **授权与范围**：owner 在 ADR-118 复核与下一步建议后明确“拍板了，本地跑”。仅本地 CPU，云费用 0，不新开云实例；不改安全层、动作空间、规则层或奖励权重；不授权正式长训、投稿或算法对比。仍为单种子探索性诊断。
- **处理**：基于 C 组奖励（`gap_eff_shape=valid_l1`、`gap_eff_w=24`、`gap_eff_scale_m=150`、`speed_ref_w=0`、`speed_under_w=10`、保留 `ref` 查表与 AB 成本、`reward_combine=add`）派生两臂：`D0` 为现有 12 维观测 `loco_ed_ab_base12`；`D1` 仅增 `formation_relative_speed_obs=true`，为 14 维 `loco_ed_ab_relative_speed_v1`（本列头部相对前列头部的速度差、前列尾部到本列头部的闭合速度）。两臂各自从头采集并拟合 BC（零残差动作，6000 epochs），到 L1 更新阶段才允许学习残差 ED/AB。因输入维数不同，不要求两臂 BC 权重相同，也不设权重一致屏障；训练与评估元数据分别核验 `observation_schema.dimension`=12/14、`reward_runtime` 相同、seed=2、critic=per_agent。
- **配对与预算**：同机本地 seed2，两臂并发（各 4 worker、单线程，共 8 worker），每臂 20 次更新 × 4 环境 × 31500 步 = 252 万环境步，两臂合计 504 万；另各 5 次预锁确定性整程评估（BC、ep5/10/15/20，fixed-60，起点 4300 m、终点 49600 m、上限 45000 步），D0 额外跑一次共享非参规则评估。本地 48 h 硬上限；强制每 10 s 核冻结输入与本地 closer 心跳，任一臂非零退出或整体失败即终止两臂并写 FAILED；训练轨迹未到终点或穿透拒绝更新（继承 ADR-117/118）。
- **预注册判读**：在更新点（ep5/10/15/20）把 D1 与 D0 按同机同协议配对，同时列出各自相对自身 BC 的变化；主报告为 §0.5 确定性三项安全（peak≤1500 kN、领航绝对带 40–75 km/h 占比≥90%、rear_end_steps=0）、整体列距 MAE、两对列距 MAE 分开、两对相对速度 MAE、两对目标缺失分层、完程时间。正向线索要求 **ep15 与 ep20 两点整体列距均优于 D0，且两对列距 MAE 均不恶化、缺失步数不增加**；四个更新点的 `judge_window_multiset.py --viol-cap 19384` 作路线内诊断，不用单点、随机训练峰值、loss 或单种子宣称收敛。所有读数仅同机有效，不扩训。
- **§0.8.2 G1 签核**：
  1. 判据锚：是。owner 明示授权本地配对；安全口径沿 §0.5（1000 kN 为内部控制目标及超限计数线，1500 kN 为确定性评估上界）。
  2. 文献/机制对标：是。相对速度观测在多智能体编组已有先例：`docs/papers/LITERATURE_FINDINGS.md:210` 记 Song2026 MAPPO 观测含前车相对速度，`:561` 同族编组观测含相对速度；Zhang2021（`REFERENCE_INDEX.md:310`）状态含相对间距/相对速度。本案借其观测信息，差异是保留 MT-2 物理、规则残差执行器和 C 奖励，作为单因素观测诊断。冻结 13 条整程轨迹的 5 s 线性外推 MAE 由 1.986/2.509 m 降至 0.451/0.678 m（两对 13/13 改善），证据 `outputs/logs/review/obs_pair_20261216/preflight_frozen_forecast.json`；14D 环境 reset 形状/有限性及配置生效检查通过。
  3. 从头训：是。两臂均为 fresh BC + RL，拒绝 resume；C 奖励面较 ADR-118 不变，仅 D1 增加两维观测；不采用 ADR-070 禁止的“热启动 + 奖励面变化”组合。
  4. 快评协议已进启动脚本：是。`scripts/local/obs_pair.py` 与 `src/trainer/reward_pilot.py` 在 BC 与每 5 更新做 fixed-60 整程确定性评估，三项安全/完程任一不通过即中止本臂；两臂都完成后由总控复验并写 judge。
  5. 塌缩护栏：是。未续训，BC 后首次更新从零残差出发，`reward_pilot` 保留轨迹终点、穿透、安全与产物完整检查；heartbeat/STOP 每 10 s 检查。
  6. 收账 closer：是。已注册本地任务 `MultiAgent_obs_pair_s2_20261216_135700_closer`，模式 `register` 后 `LastTaskResult=0`，心跳 `closer.ok` 在 13:58:19 落盘；`obs_pair.ps1 -Mode start` 会回查任务设置（电池双项 False / StartWhenAvailable / RestartCount≥3 / MultipleInstances=IgnoreNew）后再注册并启动训练任务 `MultiAgent_obs_pair_s2_20261216_135700`。48 h 绝对上限与 WSL 会话丢失检测在本地 closer 中，无云费用或 billing guard。
- **登记与执行边界**：标签 `obs_pair_s2_20261216_135700`，根 `outputs/checkpoints/formation_10kt_1plus108/obs_pair_s2_20261216_135700/`；`inputs.json` 锁 223 项（src、配置、采集器、judge、obs_pair 脚本与参考表），`fingerprint.json` 记环境；D0/D1 各含 `experiment.yaml`、`results/`、`eval/`、`console.log`，总控写 `summary.json`、`verification.json`、`D1_vs_D0.json` 与 `supervisor.log`。启动后训练/评估闭包不改文件；中断目录留 `FAILED`/`ABORTED_BY_INTERRUPTION`，不引用。回执与结果在 `PROGRESS_2026-12.md` 同节补记。
- **启动回执（2026-12-16 14:00 核验）**：`obs_pair.ps1 -Mode register` 注册 `MultiAgent_obs_pair_s2_20261216_135700_closer`，13:58:17 `LastTaskResult=0`，13:58:19 `closer.ok` 心跳；`-Mode start` 通过任务设置/心跳回查后写 `launched`（13:59:56），14:00:15 总控 PID 639 启动，14:00:18 `started`，D0 PID 728 / D1 PID 729，两边 14:00:30 心跳均为 `phase=bc_collect | ep=0/20`；两个本地计划任务均为 Ready、训练由隐藏 VBS 拉起的 WSL 长会话承载。无云调用、无外部费用。
- **结果（2026-12-16 22:16 完成，22:28 人工核验）**：`FINISHED` 与 `verification.json` 均在位（两臂 exit_code=0，总控 22:16:15 完成验收）；两臂各 20 行 history、80 个决策窗文件、preseed eval 全部齐全，metadata 的 observation schema 分别为 12D `loco_ed_ab_base12` / 14D `loco_ed_ab_relative_speed_v1`，reward_runtime 均为 C 组；BC 采集各 27,394 步约 404–406 s，BC 拟合约 101 min，单臂 RL+评估耗时 D0 369.7 min / D1 359.0 min，总墙钟 14:00–22:16 约 8.27 h，本地云费用 0。确定性整程列距（m）：D0 BC **23.562**，D0 ep5/10/15/20 = 26.878/25.037/26.138/25.981；D1 BC **24.657**，D1 ep5/10/15/20 = 26.199/24.656/24.858/27.951；共享规则 24.541。两臂全部确定性评估点 completed=true、band=1.0、rear=0、peak≤1500 kN（最高 1341.01 kN 为 D0 BC）；所有更新点整体列距均未优于自身 BC（D1 ep10 24.656 与 BC 24.657 基本持平）。两对列距 MAE 显示交换：D1 ep10/ep15 第一对 21.434/21.445 m 优于自身 BC 23.061 m，但第二对 30.271/30.304 m 劣于 BC 29.211 m，ep20 恶化至 24.553/33.663 m。D1 vs D0 多集判决 = **FAIL_MULTI**：中位配对差 −2.02%（低于 5% 测量地板），4 配对集中仅 1/4 可区分（ep20 +7.58%，方向反转为 D1 更差），逐集绝对判据 1/4 通过（需 ≥3）。预注册正向线索未成立（ep15 整体列距及两对 MAE 均优于 D0，但总缺失步数 3770 对 D0 3700 增加 70；且 ep20 整体列距 27.951 m 对 D0 25.981 m 反向变差）。随机训练轨迹峰值 D0 1 次超过 1500 kN（max 1528.6）、D1 6 次（max 1799.2）；不作过门依据但记录在案。结论：在 seed2、20 更新单种子探索预算内，增加两维相对速度观测未产生稳定优于 12 维或自身 BC 的控制收益；不扩训、不宣称收敛。完成收尾后两个本地计划任务已由 closer 清理（复查 tasks absent）；本次未配置自动唤醒读取机制，结果由用户询问后人工核验。

## ADR-120 P3.3 本地 seed2 空气制动离散请求配对 pilot：A0 连续残差 vs A1 三类离散请求（2026-12-17）

- **授权与范围**：owner 在 P3.1–P3.2 实现与机制验证完成后回复“允许”，批准按已确认规格启动 P3.3 本地配对 pilot。仅本地 CPU，云费用 0，不新开或更改云实例；保留安全层、规则层、C 奖励、12 维观测、优化器与既有门控，不授权正式长训、投稿、算法对比或扩训。仍为单种子探索性诊断。
- **处理**：基于主配置 `formation_ed_ab_3train_1plus108_w7edab20.yaml` 派生 A0/A1：A0 为现行 C 奖励 + 12D + 连续 ED/AB 残差；A1 仅新增 `env_cfg.ab_request_mode: discrete`，AB 列表为 `FOLLOW=0.0 / APPLY=-1.0 / SUPPRESS=+1.0` 三类请求，env 校验后映射到既有控制器调制接口；ED 仍为连续残差。A1 离散 AB 头以预注册匹配先验初始化，不对全 FOLLOW 演示硬蒸馏；两臂各自从头采集并拟合 BC（6000 epochs），共享主干/ED 权重经 BC 屏障逐张量核验一致，A1 仅额外保留先验 AB 头。安全层、规则层、奖励、观测与阈值/门控均未改。
- **配对与预算**：同机本地 seed2，两臂并发（各 4 个 n_env 并行 worker、单线程，共 8 worker），每臂 20 次更新 × 4 环境 × 31500 步 = 252 万环境步，两臂合计 504 万；另各 5 次预锁确定性整程评估（BC、ep5/10/15/20，fixed-60，起点 4300 m、终点 49600 m、上限 45000 步），A0 额外跑一次共享非参规则评估。本地 12 h 硬上限（预计 8–10 h）；强制每 10 s 核冻结输入与本地 closer 心跳，任一臂非零退出或整体失败即终止两臂并写 FAILED；训练轨迹未到终点或穿透拒绝更新。
- **预注册判读**：在更新点（ep5/10/15/20）把 A1 与 A0 按同机同协议配对，同时列出各自相对自身 BC 的变化；主报告为 §0.5 确定性三项安全（peak≤1500 kN、领航绝对带 40–75 km/h 占比≥90%、rear_end_steps=0）、整体列距 MAE、两对列距 MAE 分开、相对速度 MAE、目标缺失分层、完程时间；按列、按决策窗口另核对请求类别 → 门控分支/规则拒绝 → 环境指令 → 实际制动（A1 决策 trace 记 `ab_request_class`、`ab_branch`、安全标志与 `actual_loco_ed`）。正向线索要求 ep15 与 ep20 两点整体列距均优于 A0，且两对列距 MAE 均不恶化、缺失步数不增加；结果分流沿用 P3 计划（请求稀少则另研探索、请求充分多被拒绝则改门控职责、放行但无改善则进 P4、稳定改善则复核并准备 P5、确定性破线则停止该方案）。四个更新点以 `judge_window_multiset.py --viol-cap 19384` 作路线内诊断，不用单点、随机训练峰值、loss 或单种子宣称收敛。
- **§0.8.2 G1 签核**：
  1. 判据锚：是。owner 明示“允许”批准 P3.3；安全口径沿 §0.5（1000 kN 内部控制目标及超限计数线，1500 kN 为确定性评估上界）。
  2. 文献/机制对标：是。Wang2026 电制动比例按 0.1 离散且组合制动为离散 ED + 二值 AB，提供离散制动动作表达先例；Ma2025 为连续力 + 动作掩码。本案借其离散动作表达问题，差异是保留 MT-2 物理、既有规则/安全层与连续 ED 残差，仅比较 AB 请求表达（三分类请求），作为单因素动作设计诊断；P3.1–P3.2 机制验证 17 项通过（请求映射、门控/安全审计、采样动作与 log_prob 一致、clamp 边界、BC 共享权重与确定性可比、探索分布与非零 AB 头梯度、checkpoint 兼容）。
  3. 从头训：是。A0/A1 均 fresh BC + RL，拒绝 resume；相对 D0/C 不改变奖励面与观测，仅 A1 改变 AB 请求表示；不采用 ADR-070 禁止的“热启动 + 奖励面变化”组合。
  4. 快评协议已进启动脚本：是。`scripts/local/p3_ab_pair.py` 与 `src/trainer/reward_pilot.py` 在 BC 与每 5 更新做 fixed-60 整程确定性评估，peak>1500 kN、速度带<90%、穿透、未按时完程或产物异常任一不通过即中止本臂；BC 屏障 `verify_p3_bc_group` 逐张量核验 A0/A1 共享权重与 A1 先验头；两臂完成后由总控复验并写 judge/summary。
  5. 塌缩护栏：是。未续训，BC 后首次更新从零残差/先验 AB 头出发；`reward_pilot` 保留轨迹终点、穿透、安全与产物完整检查；heartbeat/STOP 每 10 s 检查；A1 决策 trace 记录请求/分支/安全字段供结果分流。
  6. 收账 closer：是。`verify_closer_settings.ps1` 对 `scripts/local/p3_ab_pair.ps1` 读回全过（电池双项 False / StartWhenAvailable=True / RestartCount=3 / MultipleInstances=IgnoreNew，2026-12-17 01:32:38）；已以 schtasks 注册本地任务 `MultiAgent_p3_ab_pair_s2_20261217_013306_closer`，注册后 `LastTaskResult=0`，`closer.ok` 心跳于 01:34:34 落盘；`p3_ab_pair.ps1 -Mode start` 回查任务设置/心跳后再注册并启动训练任务 `MultiAgent_p3_ab_pair_s2_20261217_013306`；12 h 绝对上限与 WSL 会话丢失检测在本地 closer 中，无云费用或 billing guard。
- **登记与执行边界**：标签 `p3_ab_pair_s2_20261217_013306`，根 `outputs/checkpoints/formation_10kt_1plus108/p3_ab_pair_s2_20261217_013306/`；`inputs.json` 锁 223 项（src、配置、采集器、judge、p3_ab_pair 脚本与参考表），`fingerprint.json` 记环境；两臂各含 `experiment.yaml`、`results/`、`eval/`、`console.log`，总控写 `summary.json`、`verification.json`、`A1_vs_A0.json` 与 `supervisor.log`。启动后训练/评估闭包不改文件；中断目录留 `FAILED`/`ABORTED_BY_INTERRUPTION`，不引用。回执与结果在 `PROGRESS_2026-12.md` 同节补记。
- **启动回执（2026-12-17 01:36–01:45 核验）**：`p3_ab_pair.ps1 -Mode start` 通过任务设置与 closer 心跳回查后写 `launched`（01:35:53），01:36:00 总控 PID 741 启动并写 `started`（01:36:02）；A0 PID 753 / A1 PID 754 于 01:36:14 心跳均为 `phase=bc_collect`，BC 采集各 27,394 步（A0 410 s / A1 427 s），01:43:04 / 01:43:21 进入 6000 epochs BC 拟合；两个本地计划任务均为 Ready，closer 心跳 01:43:35，总控 01:45:24 心跳 alive=true。无云调用、无外部费用。
- **结果与分流（2026-12-17 07:23:29 完成，用户询问后人工读取）**：总控自动写出 `FINISHED`、`summary.json`、`verification.json`（两臂 exit_code=0，BC 门禁通过）与 `A1_vs_A0.json`，实际墙钟约 5.8 h；本轮未配置 OpenCode automation 唤醒会话，故无主动推送（旧会话的自动唤醒来自 `tools.automation` 的定时 prompt，不属于训练/closer 脚本）。确定性 fixed-60 列距（m）：两臂 BC 同为 23.562；A0 ep5/10/15/20=26.878/25.037/26.138/25.981；A1=26.098/27.394/28.064/26.489；规则 24.541。A1 仅 ep5 优于 A0，ep10/15/20 分别差 +9.41%/+7.37%/+1.95%；judge `FAIL_MULTI`（中位 +4.66% 即 A1 更差，2/4 可区分需 ≥3，绝对判据 0/4）。全部确定性点完程、band=1.0、rear=0、峰值 <1500 kN（A1 最高 1395.6 kN），但 A1 四点峰值全高于 A0、四点 viol 24164/27838/20658/22087 全超路线内锚 19384；随机训练 A1 有 7/20 集峰值 >1500 kN（最高 1911.4 kN，ep8），A0 仅 1/20（1528.6 kN，ep10）。机制分析（`outputs/logs/review/p3_ab_pair_20261217/mechanism_analysis.json`）：A1 654,777 次智能体决策中 FOLLOW 652,063（99.585%）、APPLY 1,765（0.270%）、SUPPRESS 949（0.145%），非 FOLLOW 仅 0.415%（A0 连续越阈 0.352%）；确定性五个评估点 A1 请求全为 FOLLOW/neutral；A1 AB 头至 ep20 仅轻微漂移（权重 Frobenius 0.274，零特征概率 FOLLOW 0.99710 / APPLY 0.00159 / SUPPRESS 0.00132，近初始先验）；决策起点 APPLY 中 branch apply 234/1765、baseline_match 611、coupler_veto 560、refill_veto 330、source_veto 30；SUPPRESS 中 suppress 266/949、baseline_match 645、speed_veto 38。按预注册分流结论：**离散请求仍极少 → 单独研究探索机制**（不进 P4，不扩训、不宣称收敛）；下一步先做零成本离线诊断与探索机制提案，经 owner 批准后再实现/开窗。

## ADR-121 P3.4 离散 AB 探索先验本地配对 pilot：A1 原始先验 vs A1-E 探索先验（2026-12-17）

- **授权与范围**：owner 先批准 P3.4 先验配置、机制测试和本地预检；在预检完成后明确要求立即启动本地配对，以避免机器空转。仅本地 CPU，云费用 0；只改离散 AB 头的初始偏置，保持 C 奖励、12 维观测、连续 ED 残差、共享主干、BC、优化器、完整规则与安全层不变。不授权正式长训、投稿、算法对比、扩训或自动中断后重启；单种子 pilot 不宣称收敛。
- **处理**：沿用 P3.3 A1 的离散 AB 请求与同源 fresh BC。A1 使用 D0 首批 32,964 次智能体决策统计的匹配先验（FOLLOW/APPLY/SUPPRESS 0.99727/0.001486/0.001244）；A1-E 通过 `algo_params.ab_prior=explore` 将初始化改为 0.80/0.10/0.10。两臂共享主干、连续 ED 头、log_std、value 和优化器初始状态；BC 后只允许 `ab_head.bias` 不同，`ab_head.weight` 为零，确定性评估仍用原始 logits 的 argmax。两个工作臂均走离散 AB 路径，A1-E 初始主动请求概率约提高到原先验的 73 倍，是待检验探索点，不作为安全有效性的预设。
- **预算与预注册判读**：同机本地 seed2，两臂并发，各 20 更新 × 4 环境 × ≤31500 步；各预锁 BC、ep5/10/15/20 的 fixed-60 整程确定性评估与共享规则评估。正向线索要求 ep15/ep20 整体列距均优于 A1、两对列距 MAE 均不恶化且缺失步数不增加；报告整体/逐对列距、相对速度、目标缺失、完程与三项安全。任一确定性点峰值 >1500 kN、速度带 <90%、rear_end>0、穿透、未完程或产物异常即中止该臂。另按训练、决策与逐列统计请求、门控分支及实际 ED/AB 审计；请求率增加不能替代控制收益。四个更新点以 `judge_window_multiset.py --viol-cap 19384` 作路线内诊断，不以单种子宣称收敛。
- **§0.8.2 G1 签核**：
  1. 判据锚：是。owner 2026-12-17 要求立即启动 P3.4，沿用已预注册的安全与完程判据。
  2. 文献/机制对标：是。Wang2026/Ma2025 提供离散或受约束制动动作表达先例；Andrychowicz 等 2020《What Matters In On-Policy Reinforcement Learning?》指出初始动作分布对训练表现的重要影响，本案借用该初始分布问题，差异是只校准离散 AB 头的类别先验并保留完整规则/安全层。P3.4 预检机制测试 61 项通过。
  3. 从头训：是。两臂各自 fresh BC + RL，拒绝 resume；奖励面与观测不变，仅 A1-E 的 AB 初始先验改变。
  4. 快评协议已进启动脚本：是。`scripts/local/p3_ab_pair.py` 与 `src/trainer/reward_pilot.py` 在 BC 与每 5 更新做 fixed-60 整程确定性评估，未达安全/完程/产物检查即中止；总控写 summary、verification、judge。
  5. 塌缩护栏：是。BC 屏障检查共享权重一致、AB 头零权重和匹配先验；A1/E 两臂 BC 确定性评估先核对结果一致再开始 RL；训练期保留心跳、STOP、轨迹终点与穿透检查，决策 trace 记录请求、门控和安全字段。
  6. 收账 closer：是。已注册 `MultiAgent_p3_ab_prior_s2_20261217_135737_closer`，设置回读全过，`LastTaskResult=0` 且 `closer.ok` 心跳在位；指向启动会话的 OpenCode 复核任务 `aut_282d5e6db001DB1xrfguNAP96U` 经启动脚本只读核验为 active、每 30 分钟、目标为本标签；`review.json` 与 `launched` 已落盘。
- **执行边界与启动回执**：标签 `p3_ab_prior_s2_20261217_135737`，根 `outputs/checkpoints/formation_10kt_1plus108/p3_ab_prior_s2_20261217_135737/`；`inputs.json` 锁 223 项。总控 PID 648，A1 PID 716 / A1-E PID 717 于 2026-12-17 15:10:36–15:10:57 均在运行，均为 `phase=bc_collect`；本地计划任务与 closer 均为 Ready，无云调用、无外部费用。启动后训练/评估闭包不改文件；中断目录留 `FAILED`/`ABORTED_BY_INTERRUPTION`，不引用。

## ADR-122 方向恢复：同环境恢复自建标准 MPC 与 Standard MAPPO 对照；废止 ADR-098/115 的排除决定（2026-12-17）

- **状态**：✅ owner 2026-12-17 与学长讨论后拍板：“重新把 mpc 和 mappo 搬回来，这个也是你认可了的。旧的 adr 要废止。mpc 我们自己实现一个标准的，而不是复现别人的，mappo 也要是标准的。” 本条即刻生效，并优先于以下旧条款；后续改变需 owner 新拍板。
- **废止与取代**：
  1. **ADR-115 废止**：不再执行“论文不设 MPC 对比行 / MPC 同条件对比留 future work”；恢复同环境 MPC 对照。旧稿基于“无 MPC 行”的对比范围声明待新基线结果后重写，不追改历史归档。
  2. **ADR-098 废止**：不再执行“Standard MAPPO 基线不做”；恢复 Standard MAPPO 同环境对照。旧 ADR-098 的部署/成本论证仅作历史背景。
  3. **ADR-114 的 Song2026 Tube MPC 移植 R2 作为主表 MPC 行的路线终止**：旧 `evaluate_mpc_tube.py`、`src/mpc_baseline/tube_mpc.py` 与 `tube_v3_mt2_*` / `r2_*` 结果仅作历史与内部参考，**不作新主表 MPC 行**；不再沿其 ATP/安全包装器继续适配。
  4. **ADR-116 其余约束继续有效**：诊断先行、单因素筛选、安全/完程停训线、开窗须 owner 批准与 §0.8.2 检查均不变；5×120 长训练及其余未授权窗口仍暂停，P3.4 已启动窗口不改预注册。仅“同环境算法对比须待架构定稿后另案”的排程限制由本条解除：现按 ADR-122 恢复为正式基线条目，可作为下一步独立任务推进。
- **两个基线的最小定义（先按此执行；后续修改定义属新拍板）**：
  1. **自建标准 MPC**：本项目从零实现的标准滚动时域 MPC（receding-horizon optimal control），**不移植、不复制 Song2026 Tube MPC 代码/参数/状态构造/求解器，也不以旧 Tube MPC 数字充当对照**。在官方工况上与本文方法同环境评估：3 列万吨 1+0（10 988 t/列、MT-2）、49.6 km 朔黄剖面、起点 4300 m、初速 60 km/h、控制步 1.0 s（10×0.1 s）、`route_end_m=49600`、同一参考速度表。MPC 在每个控制时刻用可验证的预测模型滚动求解有限时域最优控制，目标含速度参考跟踪、列间间距误差、相对速度与控制量/平滑代价，显式施加速度带、间距、执行器能力等状态/输入约束，输出经主仓控制器可执行的牵引/电制动（及必要的空气制动）机车级指令；预测模型只使用当刻及已知线路信息，不得偷看未来轨迹。预测模型、视界、权重、约束、求解器与求解失败回退方案须在实现配置/ADR 附段中冻结并落权威 metadata；若控制接口与安全层语义冲突，先修接口并做小冒烟与单测，不得把实现失败归为“MPC 不行”或“MPC 胜出”。MPC 采用确定性求解、单次整程按现有 MPC 口径报告（含 `solve_ms_mean`/成功率），与随机 MAPPO 的多种子评估按同一指标口径比较。
  2. **Standard MAPPO（标准算法基线）**：使用标准 MAPPO 的**共享 actor + 集中式标量 critic**（global state，`critic='centralized_scalar'`，不使用 per-agent value head）；与本文方法共用同一 12 维观测、同一动作接口（连续 ED 残差 + 离散 AB 请求/现有主链配置）、同一奖励、同一安全层、同一 BC 初始化、同一训练预算与固定-60 确定性评估/停训协议。与现行 `critic='per_agent'` 主方法只保留 critic 结构的单因素差异，不另加 per-agent critic、P4 信用分配或推理侧规则特调。若以后要定义“去掉规则层/编队观测”的另类标准 MAPPO，须另立 ADR，不得与本基线混名。
- **恢复后的对比与主张边界**：恢复本文方法、自建标准 MPC、Standard MAPPO 的同条件主对照；规则/BC 继续作为同协议内部归因参照，按 ADR-096 的方法组件身份处理。最终主 claim、主指标、H1/H2 及显著性条款在首个同条件结果出来后由 owner 确认，本条不预设胜出结论；在新基线产出前，论文与回复不得声称本文方法优于标准 MPC 或 Standard MAPPO，也不得把旧 ADR-115/098 排除期数字重新包装成新对照。
- **执行顺序与冻结边界**：P3.4 原窗口 `p3_ab_prior_s2_20261217_135737`（ADR-121）已于 17:48 因宿主机虚拟内存告警/WSL 会话丢失中断，见 ADR-123；ADR-124 的第三轮窗口为 `p3_ab_prior_s2_20261217_200249`，其 `inputs.json` 冻结 `src/**`、配置与监督脚本，冻结期内不改这些文件、不在本机另行抢占训练算力，也不改其预注册。**P3.4 完成后的先决动作是按 §0.2 预注册分流验收并分析结果；ADR-122 的标准 MPC/Standard MAPPO 是独立基线条目，不与 P3.4 结果自动串联，待 owner 确认方向后再实现**。推进时先完成标准 MPC 与 Standard MAPPO 的配置/代码/单元测试和小冒烟（G3），冻结输入并过 §0.8.2 检查，再分别做同环境评估/配对窗口；新窗口的本地/云端规格、预算与是否并行须按红线 1 和现行审批另行报批。标准 MPC 基线与 Standard MAPPO 的代码路径应避免与仍在跑窗口的闭包冲突。
- **同步面**：已同步更新 `RESEARCH_POSITIONING.md`（§1.0 Q5、§1.5.1、§1.6）、`PROJECT_PIPELINE.md`（§0.1/§0.2、§0.3、§0.5）、`docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md`、`docs/reports/paper_iccar2027/README.md` 与 `PROGRESS_2026-12.md`；旧 ADR-098/114/115 原文加废止/被取代指针，历史归档不删除。

## ADR-123 P3.4 首次窗口内存故障与同规格重启（2026-12-17）

- **触发**：owner 在首次 P3.4 窗口失败核查后明确“重新开始做”。首次窗口 `p3_ab_prior_s2_20261217_135737` 于 17:48:24 被 closer 写 `STOP`/`FAILED`，两臂留下 `ABORTED_BY_INTERRUPTION.txt`；本目录整体保留为失败归档，**不引用其中任何 BC checkpoint 或中间产物，不释放旧标签**。
- **故障证据与根因**：17:48:12 总控仍有正常心跳；17:48:09–13 两臂刚保存 BC 评估的 `ed_audit` 文件、尚未写 `eval/bc.json`/`result.json`；**Windows System 日志 17:48:14 记录 `Application Popup` Id 26“Virtual Memory Minimum Too Low”**，17:48:15–17 Hyper-V 记录 WSL 虚拟机网卡暂停/断开/删除；17:48:24 closer 找不到 `wsl.exe` 宿主进程，按本地 closer 规则写 `WSL session lost`。两臂 `run.log` 无 Python 错误；不是结果检查误报，直接原因是宿主机虚拟内存耗尽导致 WSL 会话整个消失，卡在两臂 BC 确定性整程评估收尾。
- **重启用保护（只改评估调度，不改科学口径）**：`src/trainer/reward_pilot.py` 对 PRIOR_ARMS 配对增加整程评估串行屏障 `_wait_for_prior_eval` / `_mark_prior_eval`：控制臂 A1 完成同更新点评估后写 `eval_done.epXX.A1.json`，A1-E 才启动同名更新点评估；等待期间检测 `FAILED`/`STOP` 或 7200 s 超时即报错。BC/ep5/10/15/20 的评估内容、判据、配置、seed2、预算、双臂名称与 BC 权重核验均不变，仅降低两套整程评估同时组装轨迹的内存峰值。`scripts/local/p3_ab_pair.py` 的 `expected_wall_hours` 调为 8–10。`tests/test_p3_ab_pair.py` 10 项通过。
- **新窗口与启动回执**：新标签 `p3_ab_prior_s2_20261217_185229`，根 `outputs/checkpoints/formation_10kt_1plus108/p3_ab_prior_s2_20261217_185229/`；prepare 通过两臂起点链与各 40 项配置生效检查，`inputs.json` 锁 223 项（含新串行评估代码）。18:54 注册 closer `MultiAgent_p3_ab_prior_s2_20261217_185229_closer`（Ready，`LastTaskResult=0`、`closer.ok` 在位），创建 OpenCode 复核 `aut_283a3aa6a001olC09PphAhJcWo`（每 30 分钟，启动会话 `ses_d9096e1d8ffeIGT0QOnygf9H4P`，首次 19:24:31，active）并经 `-Mode review` 核验；18:54:46 写 `launched`，18:55:10 写 `started`。总控 PID 653，A1 PID 721 / A1-E PID 722，18:55:20 心跳 `alive=true`，两臂均于 18:55:24 进入 `phase=bc_collect`；预计 8–10 h，12 h 硬上限，云费用 0。
- **§0.8.2 承接线**：本窗口为 ADR-121 同规格重跑，判据锚、文献/机制对标、从头 BC、快评协议、塌缩护栏均沿用 ADR-121；第 6 问 closer 为新任务并已回读 `Ready`/`LastTaskResult=0`/心跳在位，OpenCode 复核已按启动脚本核验。当前训练闭包冻结不改；P3.4 完成后再按 ADR-122 实现标准 MPC 与 Standard MAPPO，不在此期间改源码。

## ADR-124 P3.4 第二窗口合盖睡眠中断与 closer 心跳恢复宽限重启（2026-12-17）

- **触发**：owner 对第二轮 `p3_ab_prior_s2_20261217_185229` 再次失败追问“又失败了？？？？”。该窗口于 19:47:06 失败，`FAILED=RuntimeError('local closer heartbeat stale')`，`STOP` 未出现；两臂 `exit_code=-15`、`ABORTED_BY_INTERRUPTION.txt`，止于 6000 epochs BC 拟合（无 BC checkpoint/history/eval/summary/verification）。目录保留为失败归档、不引用，不复用旧标签。
- **根因（与 ADR-123 内存故障不同）**：Windows System 日志显示 **19:32:51 Kernel-Power Id 506：系统进入睡眠，原因 `Lid`**；**19:46:17 Kernel-Power Id 507：退出睡眠，原因 `Lid`**。睡眠期间 closer 不运行，`closer.ok` 停在 19:30:12；唤醒后 19:46:22 总控 `check_inputs()` 发现心跳超过 900 s，立即按保护逻辑终止两臂并写 `FAILED`（19:47:06）。两臂 `run.log` 无 Python 异常，无内存告警；不是算法/结果检查错误。
- **保护强化（只改监督恢复时机，不改科学口径）**：`scripts/local/p3_ab_pair.py` 增加 `_check_closer_heartbeat` 全局“stale 首次时刻”记录；启动时仍严格校验 900 s 新鲜度，运行循环 `check_inputs(root, allow_closer_grace=True)` 对已 stale 的心跳给予 **300 s 恢复宽限**，期间若 closer 恢复写 `closer.ok` 则清零继续，超过 300 s 仍 stale 才抛 `local closer heartbeat stale`；12 h 硬上限与 `STOP` 检查不变。`tests/test_p3_ab_pair.py` 新增宽限/超时/恢复用例，全部 **11 项通过**。不改 seed2、配置、奖励、观测、BC、预算、判据和串行评估协议。
- **第三窗口与启动回执**：新标签 `p3_ab_prior_s2_20261217_200249`，根 `outputs/checkpoints/formation_10kt_1plus108/p3_ab_prior_s2_20261217_200249/`；prepare 通过两臂起点链与各 40 项配置检查，`inputs.json` 锁 223 项。20:06 注册 closer `MultiAgent_p3_ab_prior_s2_20261217_200249_closer`（Ready、`LastTaskResult=0`、`closer.ok` 在位），创建 OpenCode 复核 `aut_283e5fad5001oclChBT5MmAk32`（每 30 分钟，启动会话 `ses_d9096e1d8ffeIGT0QOnygf9H4P`，首次 20:36:56，active）并核验；20:07:15 写 `launched`，20:08:16 写 `started`。总控 PID 567，A1 PID 772 / A1-E PID 773，20:08:24 心跳 `alive=true`，两臂 20:08:39 进入 `phase=bc_collect`；预计 8–10 h，12 h 硬上限，本地 CPU、云费用 0。
- **执行提醒**：合盖睡眠仍会暂停训练并消耗 12 h 墙钟预算（睡眠期间无进展）；300 s 宽限仅防止唤醒瞬间被 closer stale 误杀。长时间无人值守时建议保持合盖不休眠/插电并确保散热，或由 owner 调整本机电源策略；本次未改系统电源设置。

## ADR-125 配对 pilot 同 run 断点续训机制（2026-12-17）

- **触发与停窗**：owner 指出“这是你写的训练脚本……我的应用场景可能会造成电脑断电，我不希望我的时间被浪费”，要求停掉当前第三轮并补同 run 续训机制。第三轮 `p3_ab_prior_s2_20261217_200249` 于 20:51 以 `STOP=owner requested stop to add same-run checkpoint resume` 中止，写 `FAILED=RuntimeError('local closer requested stop')`、两臂 `exit_code=-15` 与 `ABORTED_BY_INTERRUPTION.txt`；停在 BC 拟合阶段（无 BC checkpoint、无 RL 逐集 checkpoint/history/eval），按失败归档保留、不引用。
- **恢复机制（同一 run 自己的 checkpoint）**：
  1. 新增 `src/trainer/pilot_resume.py`：只认本臂目录内 `metadata.done_ep` 与文件名轮次一致的完整 checkpoint；两臂对齐到共同已完成的最小 RL 轮次 `common_ep`；对领先臂回退删除 `ep>common_ep` 的 checkpoint、逐集 CSV 行、决策 trace、评估目录/JSON 与 `eval_done` 标记，并校验 `train_history` 行数；保留已完成且安全的 `bc`/`rule` 与 `fixed_epNN` 评估；缺少或未完成的安全评估列入恢复前串行补评清单。拒绝已 `FINISHED`、无 RL checkpoint、评估不安全、配置/输入冻结哈希不一致以及显式 STOP/12 h 上限后的恢复。
  2. `reward_pilot.validate_config`：仅 P3 配对臂允许 `cfg.resume`，且必须是本臂目录内的完整 checkpoint（禁止 `resume_weights_only`、禁止 `start_ep`/其他覆盖）；恢复后仍走统一 `run_training.py --resume <own checkpoint>`，由原框架恢复 policy/value/优化器/RNG/value_norm 与 done_ep。
  3. `scripts/local/p3_ab_pair.py` 新增 `resume_prepare` / `resume` 模式；`scripts/local/p3_ab_pair.ps1 -Mode resume` 会停止旧 closer/任务、同步运行 `resume_prepare`、清理旧失败标记（先保留到验证通过）、写 `resumed_at` 作为新 12 h 墙钟锚、重新注册 closer 并等待新鲜心跳、注册训练任务；`p3_ab_pair.vbs` 支持 `run`/`resume` 两模式。`resume.json` 记录恢复前标记、共同轮次、来源 checkpoint 与待补评项；恢复前若缺失/不完整 `fixed_epNN` 评估，由总控按 A1→A1-E 串行补跑且 `eval_done` 幂等。
  4. 自动恢复：新窗口启动时注册登录触发的 `MultiAgent_<tag>_autoresume`（调用 `p3_ab_pair.ps1 -Mode resume`；若已有 WSL 训练进程或已 `FINISHED` 立即退出），配合登录后任务调度；quiet watcher 对 `FAILED` 的首次通知延迟 180 s，避免与自动恢复的 `resume_prepare` 竞态。安全/校验失败或 `STOP` 属不可恢复失败，`resume_prepare` 拒绝续训。
- **边界**：当前只在**至少完成第 1 个 RL 更新**后可用；BC 拟合中断（尚未产出 RL checkpoint）仍必须从头开始；中断时正在执行但尚未完成的单集进度会丢失，仅回到最近完整 checkpoint；两臂轮次不一致时以较小者为准回退；若两臂都已完成 20/20，本模式不处理收尾，需另行补评/汇总。旧失败标签不复用。
- **新窗口与启动回执**：tag `p3_ab_prior_s2_20261217_211516`；prepare 通过两臂起点链与各 40 项配置检查，`inputs.json` 锁 224 项（含恢复机制）。21:18 注册 closer `MultiAgent_p3_ab_prior_s2_20261217_211516_closer`、自动恢复任务 `MultiAgent_p3_ab_prior_s2_20261217_211516_autoresume` 与安静唤醒任务 `MultiAgent_ocwatch_p3_ab_prior_s2_20261217_211516`（均 Ready）；临时启动校验 automation `aut_284275f9100175r9rJ0uk0aOX5` 已在启动后暂停，`review.json` 已落盘。21:19:04 写 `launched`，21:19:40 写 `started`；总控 PID 672，A1 PID 747 / A1-E PID 748，21:19:42 心跳 `alive=true`；本地 CPU、云费用 0。
- **验证**：`tests/test_pilot_resume.py` 新增 3 项（对齐/回退/保留评估、拒绝 FINISHED/无 checkpoint、仅本臂完整 checkpoint 校验），并与 `test_p3_ab_pair.py`、`test_resume.py`、`test_p3_discrete_ab.py` 合计 **45 项通过**；`p3_ab_pair.ps1` PowerShell 解析 0 错误。

## ADR-126 P3.4 第四窗口因误回退失败与第五窗口重启（2026-12-17）

- **触发与失败事实**：第四窗口 `p3_ab_prior_s2_20261217_211516` 启动后，21:22:06 OpenCode 发生一次 `session.revert.stage` 并于 21:27:48 提交回退，将 21:22:09–26 写入/修改的同 run 续训代码（`pilot_resume.py`、`reward_pilot.py`、`p3_ab_pair.py`、`p3_ab_pair.ps1`、`p3_ab_pair.vbs`、`opencode_result_watcher.py`、`test_pilot_resume.py` 及相关文档）一并回滚；该窗口于 21:22:13 因 `RuntimeError('frozen pilot inputs changed')` 在 BC 采集阶段失败，两臂无 RL checkpoint，目录保留为失败归档、不引用。owner 明确要求“不要回退，我点错了”。
- **恢复动作**：从 OpenCode snapshot 对象库（根树 `72f0be159f3c36c6b081ea25113018cbf302351e`）逐字节恢复上述 10 个文件，未使用 `git checkout/reset`，未触碰 outputs、历史清理结果与无关配置。恢复后 `input_hashes()` 与 `211516/inputs.json` 全量 224 项一致；`tests/test_pilot_resume.py`、`tests/test_p3_ab_pair.py`、`tests/test_resume.py`、`tests/test_p3_discrete_ab.py` 共 45 项通过；`bash scripts/check_all.sh` 全部守卫通过。宿主机保护仍在位：合盖不休眠、`E:` 页面文件 16–32 GB 已在线。
- **第五窗口与启动回执**：新标签 `p3_ab_prior_s2_20261217_215302`，prepare 通过起点链与每臂 40 项配置检查，`inputs.json` 锁 224 项；清理了指向失败标签 `211516` 的遗留 `autoresume` 任务。21:54 注册 closer `MultiAgent_p3_ab_prior_s2_20261217_215302_closer`（Ready、`LastTaskResult=0`、`closer.ok` 在位），创建并核验启动校验 automation `aut_284488a6e001JKXDKpl6ebcTHn`（核验后暂停），21:55:27 写 `launched`、21:55:35 写 `started`。总控 PID 1156，A1 PID 1168 / A1-E PID 1169；21:56:43 总控心跳 `alive=true`，两臂 21:56:41 处于 `phase=bc_collect`。同时注册自动续训任务 `MultiAgent_p3_ab_prior_s2_20261217_215302_autoresume` 与安静唤醒任务 `MultiAgent_ocwatch_p3_ab_prior_s2_20261217_215302`（均 Ready，watcher `LastTaskResult=0`）。预计 8–10 h，12 h 硬上限，本地 CPU、云费用 0。
- **边界**：P3.4 科学口径、判据、预算与冻结闭包不变；旧失败窗口 `135737`/`185229`/`200249`/`211516` 均不引用。窗口完成或失败后仍按 `PROJECT_PIPELINE §0.2` 预注册分流；ADR-122 标准 MPC / Standard MAPPO 为独立基线条目，待结果分析与 owner 确认后实现。

## ADR-127 P3.4 终态后的自动推进边界纠正（2026-12-17）

- **触发**：owner 指出此前已明确要求“尽可能压榨机器时间，评估完通过就自动继续下一项”，质疑为何当前机制在窗口结束后仍准备停下请示。核查确认：此前 `opencode_result_watcher.py` 的唤醒词同时写了“不要自动启动新的训练窗口”和“不要把 ADR-122 当作自动下一步”，把 ADR-122 的独立边界与 §0.2 的预注册分流误扩展为**所有下一步都只能汇报并等待确认**；实际只落地了“终态一次性唤醒”，没有落地 owner 要求的“验收通过后在已授权范围内自动继续”。
- **机制纠正（只改外部 watcher 唤醒词，不改当前冻结闭包）**：`scripts/local/opencode_result_watcher.py` 的 FAILED 分支改为：先核对 STOP、exit_code、ABORTED_BY_INTERRUPTION、run.log 与心跳；若属于可恢复中断（无 STOP、未触发 12 h、非安全检查/冻结校验失败、存在完整 RL checkpoint），直接执行本标签 `p3_ab_pair.ps1 -Tag <tag> -Mode resume` 自动续训，不必停在请示；不可恢复失败保留归档、诊断并报告，不自动换标签重开。FINISHED 分支改为：完成验收、安全/门控/产物审计、简短汇报与正式记录后，按 `PROJECT_PIPELINE §0.2` 预注册分流；验收与安全通过后，凡属 owner 既有授权和预注册范围、无需新增审批的下一步（离线诊断、机制实现与测试、已过 `§0.8.2` 的本地下一窗口），直接继续推进，不能只因等待确认而停机；仍须逐项核对对应 ADR、冻结边界、`§0.8.2` 与红线，同一时刻最多 1 条训练。
- **仍需请示的边界**：新增云实例/预算、正式长训/扩训、投稿、改变研究范围，以及 ADR-122 的标准 MPC / Standard MAPPO 基线实现（ADR-122 原文要求 P3.4 结果分析后由 owner 确认，属独立基线条目）仍需 owner 明确决策/授权；若 owner 希望把 ADR-122 也纳入自动队列，需另行明确授权。不可恢复失败和安全/产物不通过不得自动重启。
- **影响面与核验**：`opencode_result_watcher.py` 不在当前窗口 `215302/inputs.json` 的 224 项冻结输入内，修改不影响正在运行的 P3.4；watcher 计划任务下次轮询直接使用新提示词，无需重启训练。恢复/续训逻辑与 P3.4 科学口径不变；当前窗口继续在 BC 采集，验收后按上述边界自动推进。

## ADR-128 P3.4 第五窗口完成结果、分流与 closer 收尾竞态修正（2026-12-18）

- **验收与安全**：第五窗口 `p3_ab_prior_s2_20261217_215302` 于 2026-12-18 03:51:39 完成，两臂 exit_code=0，`verification.json` ok=true 且 BC 摘要一致，各 20/20 训练、20 行 history、80 决策窗文件、BC/ep05/ep10/ep15/ep20/共享 rule 评估齐全；所有确定性评估点 `band_rate=1.0`、`rear_end_steps=0`、`gap_min_m≥110.3 m`、峰值 ≤1500 kN（最高 A1 ep15 1395.6 kN）。墙钟约 5.94 h，本地 CPU 云费用 0；单种子 pilot 不宣称收敛。
- **结果与预注册分流**：固定-60 列距（m）BC 23.562，A1 ep05/10/15/20=26.098/27.394/28.064/26.489，A1-E=27.615/26.355/26.667/27.607，规则 24.541；`A1-E_vs_A1` 多集判决 `FAIL_MULTI`（中位 +0.2%、可区分 1/4、绝对判据通过 1/4）。预注册正向线索未成立：ep15 A1-E 整体与两对 MAE/缺失均优，但 ep20 整体反向 +4.2%、第二对 MAE 33.381 对 30.875 恶化、缺失 2151 对 2140 增加。训练非 FOLLOW 采样 A1-E 25.01%（逐集 20.2%→32.8%，A1 0.41%），但确定性 5 个评估点两臂共 41,100 决策全 FOLLOW/neutral；AB 头 bias 几乎停在初始先验、权重范数仅 0.107（A1-E best ep11）。分流：安全/完程通过；确定性请求仍未生效，训练探索被 baseline_match/门控大量吸收且未形成稳定控制收益，进入离线诊断（探索先验只增采样噪声、确定性 Argmax 未随优势移动的信用分配与门控结构），不自动开新窗、不扩训；ADR-122 标准 MPC/Standard MAPPO 仍待 owner 确认后实现。
- **closer 收尾竞态**：watcher 被 `FAILED` 唤醒，但根目录同时有 `FINISHED`。时间戳为 FINISHED 03:51:39.824、STOP 03:51:40.786、FAILED 03:51:40.812：closer 每 3 分钟检查在总控完成 judge/summary/verification 前读到尚无 FINISHED 且无 wsl 进程，误写 `WSL session lost`；实际产物完整，未 resume，任务均已清理；误写标记原样移存 `closer_race_markers_20261218/`，根目录终态 FINISHED，失败证据保留。
- **机制修正（解冻后）**：`scripts/local/p3_ab_pair.ps1 -Mode check` 判定 WSL 丢失前最多等 30 s 复查 FINISHED/FAILED/host 进程；closer/autoresume 注册动作统一改为 `wscript.exe + hidden_task.vbs` 静默执行并同步 guard；`opencode_result_watcher.py` 在 FINISHED 与 FAILED 同存时优先 FINISHED。`tests/test_p3_ab_pair.py` 11 项通过，PowerShell 解析 0 错误，watcher `py_compile` 通过。

## ADR-129 规则层职责重构首项：跟随列追距牵引移交策略（阶段 0.5，2026-12-18）

- **状态与授权**：owner 2026-12-18 要求“按照这份计划开始工作”并随后明确“全部授权”，批准 ADR-129 预注册配对、本地窗口与预算（云费用 0）；本条冻结动作语义、BC 标签、机制实现与 pilot preflight（tag `handoff_traction_s2_20261218_100404`，inputs 225 项）。
- **机理发现（离线审计）**：P3.4 第五窗口归档显示，跟随列实际牵引占比（`train{i}_tractive_n` 任一车 >1 N 的列步数/总步数）自身 BC 为 13.50%/22.06%、规则-only 12.12%/23.43%，训练后 A1/A1-E 各点仅 0.22%–0.92%；`coordination_adj` 的 `coord_traction>0` 仍占约 80%–85%，但原环境注入条件是 `final_edab[k,0] ≤ 1e-9`，训练后策略的微小正 ED 残差（阻断步 `controller_final_ed` 中位约 0.0045–0.0126、最大约 0.016）在 88%–94% 的规则零 ED 候选步阻断注入。策略 ED 残差原被裁剪到 [0,1]，无法自行发出牵引。
- **冻结动作语义**：仅移交跟随列追距牵引通道。新增 env_cfg 键 `follower_traction_handoff`（默认 `false` = 现行路径逐位不变）；开启时要求 `decompose='loco_ed_ab'`、`action_mode='modulate'`、非 `rule_param_probe`、`mask_lever != 'ed'`。当 `ti>0`、`_traction_allowed`、`not ctrl._cyclic_braking` 且控制器 final ED ≤1e-9 时，策略 `ed_mod<0` 经环境映射为负 ED/牵引 `final_ed = 0.5 · clip(ed_mod, -1, 0)`（幅度上限 0.5 与原 `LEAN_MAX_TRACTION` 一致）；`ed_mod>=0` 保持原 residual 映射；规则 `coordination_traction` 仍计算并审计但不再后置注入、补发或覆盖；领航列、循环制动/AB、速度带/chase 线、领航迁就、充风/互锁、ATP 与车钩安全层保持原样；策略可通过下一决策改动作幅度或回 0 撤销。观测仍为 12D（已含列距误差/前列速度/制动状态），不新增观测。
- **BC 标签定义**：专家 = 完整规则确定性 rollout（`handoff=False` 的规则注入模式；采集期间临时开启 `ed_audit` 并恢复），对已移交通道按规则专家 `env_final_ed<0` 的步映射 `ed_mod = clip(env_final_ed / 0.5, -1, 0)`（其余 0），AB 标签仍为 0/FOLLOW；不再用全零残差代替该通道教学目标。BC 元数据记录 `follower_traction_handoff=true`，判据在 handoff 模式改验 `fit_mse < label_var`（不套用全零均值阈值）；未移交通道与默认路径零回归。
- **实现与验证**：`src/environments/train_fleet_env.py` 加配置投递、validation、schema 标记与跟随列负 ED 映射；`src/trainer/specs/fleet_spec.py` 加专家标签映射、临时专家采集/恢复与 handoff BC 判据；`scripts/probes/follower_traction_handoff_probe.py` 为 G3 机制探针。新增 `tests/test_follower_traction_handoff.py` 6 项（规则注入关闭、策略发出/调整/撤销、循环制动守卫、安全层最终取消权、配置校验、专家标签与 BC warmstart），连同既有相关测试共 **89 项通过**；`py_compile` 通过。
- **G3 探针（6000 原始步、production 配置、固定 60 km/h、仅机制不作安全/峰值判据）**：三段各 2000 步：零动作段规则建议 1981/2000 步但注入/执行负 ED/实际牵引均 0；策略负动作段 eligible 1122 步全部按动作执行（action_mismatch=0），实际牵引 656 步 >1 N；策略撤销段规则建议 1944/2000 步但负 ED/执行牵引均 0。四检查全 true，结果存 `outputs/logs/review/follower_traction_handoff_20261218/probe.json`。
- **预注册配对草案（待 owner 批复窗口/预算后启动）**：沿用同机 seed2 模板，两臂 = 新架构 `follower_traction_handoff=true`（BC 用规则追距牵引标签） vs 原架构 `follower_traction_handoff=false`（BC 零残差），仅此单因素；每臂 20 更新 × 4 环境 × ≤31500 步（上限 252 万环境步），预锁各自 BC 与 ep5/10/15/20 fixed-60 整程评估。先核接口生效（策略负 ED 与实际牵引占比恢复、规则无补发），再按 §0.2/ADR-088 报整体/逐对列距、目标缺失、相对速度、完程时间与安全三线；安全或完程失败即停，稳定线索才申请独立种子复核与长训。owner 已以“全部授权”批准上述预注册配对、窗口与预算；preflight 已完成，pilot tag `handoff_traction_s2_20261218_100404` 于 2026-12-18 10:05:17 `launched`、10:05:31 总控启动（PID 617，H0 693 / H1 694），启动回执与后续结果见 `PROGRESS_2026-12.md`。

## ADR-130 ADR-129 追随牵引移交配对 pilot 结果、分流与续训记录（2026-12-18）

- **验收与安全**：pilot `handoff_traction_s2_20261218_100404` 于 2026-12-18 16:33:46 FINISHED；两臂 exit_code=0、`verification.json` ok=true、各 20/20 训练、21 行 history、80 个决策文件、BC/固定 ep5/10/15/20 与 H0 rule 评估齐全；所有确定性评估点 completed=true、band=1.0、rear=0、gap_min≥109.3 m、peak≤1500 kN（最高 H1 ep15 1410.6 kN）。本窗口含一次 owner 主动关机：14:06:56 autoresume 因自身任务重注册报 `ResourceExists` 中断，14:20:44 从共同 ep11 手工恢复（H0 由 ep12 回退 ep11），16:33:46 完成；本地 CPU、云费用 0；单种子不宣称收敛。
- **固定-60 列距（m）**：H0 BC 23.562、ep5/10/15/20=26.878/25.037/25.787/25.874；H1 BC 25.743、ep5/10/15/20=24.993/25.544/24.445/22.773；共享规则 24.541。`H1_vs_H0` 多集判决 **FAIL_MULTI**：中位配对差 −6.1%（H1 更好）、可区分集 3/4（ep5 −7.0%、ep15 −5.2%、ep20 −12.0%；ep10 +2.0%），但逐集绝对判据仅 1/4（只有 ep10）通过：viol cap 19384 下 H1 ep5/15/20=19789/27921/19942，ep15 peak 1410.6 比 H0 1252.7 高 12.6%；因此不得按 PASS 过门。
- **接口生效审计**：H1 实际牵引占比（两跟随列）ep5–ep20=11.7%–12.7% / 22.3%–23.4%（约 BC 12.37%/21.98%），H0=0.83%/1.07%（ep5）、9.37%/18.95%（ep10）、8.51%/17.67%（ep15）、0.65%/1.55%（ep20）；H1 `executed_negative_ed_share`=16.8%–29.0%；规则 `coord_suggestion_share` 仍约 77%–86% 但不再补发/覆盖。移交机制按设计生效；H1 的 BC gap 25.743 m 差于 H0 BC 23.562 m，提示 BC 专家标签代价需诊断。
- **分流与下一步**：安全/完程通过、接口生效确认；judge formal `FAIL_MULTI`、单种子，不进入长训、不宣称稳定增益/收敛。按 §0.2 进入离线诊断（优先查 ep15 H1 峰值/超限升高、ep20 缺失步数升高、H1 BC 相对 H0 BC 的退化来源与两对列距贡献），再据证据评估是否提出独立种子复核/预注册；后续窗口与预算须 owner 批复，不自动开新窗。
- **收尾**：quiet watcher 16:34:44 写 FINISHED 状态并自删任务；closer 16:35:45 清理训练/autoresume/closer 任务（剩余 0）；半小时监控 automation `aut_287897353001Sf9158XsejIBmD` 已暂停。已知运维缺陷：`handoff_pair.ps1 -Mode resume` 未先注销旧 autoresume 任务，后续窗口启动前修正。

## ADR-131 H1 牵引移交：结束 BC 微调，转向原策略的学习收益诊断（2026-12-18）

- **权限与范围**：owner 委托决定 §4.4 后续方向、H1 牵引权限及 C 是否单独开展。沿用 ADR-116、ADR-129/130 的诊断与验证边界，本项仅使用本地归档，云费用 0。
- **决定**：保留 H1 跟随列自主牵引和现有安全层。结束权重与标签微调，不采纳加权或 B1 替换方案。下一项为原 H1 的离线动作归因，暂不移交其他职责，不开训练窗。
- **依据**：冻结 BC 的替换试验只测更新前表现，不能检验 RL 的增量。原 H1 四个预锁点的列距误差均小于自身 BC，只有 ep20 同时小于完整规则与 H0 BC。存在学习线索，也存在较弱起点放大表观收益、超限和目标缺失的风险。复算、反例与证据路径见 `PROGRESS_2026-12.md`「H1 牵引移交复核与下一步建议」§4.5。
- **判读**：初始化验证安全、完程与实际控制权限；可学习性须看更新后相对自身 BC 的多点变化；能否替代原系统须同时看完整规则、H0 BC 与同期 H0。专家对照用于检验系统表现，不将“初始化必须先胜过专家”推广为所有 RL 研究的前置要求。原试配预注册、`FAIL_MULTI`、安全门和开窗要求保持有效。
- **C 暂缓**：匹配后尚无一致的撤销时序证据。仅在 §4.5 所列同列、跨检查点、可比工况下的时序信号成立后，才另案预注册冻结策略的整程单因素诊断。独立种子复核及新窗口也须另行审查和审批。
- **执行回查（2026-12-18，§4.6–4.7）**：离线归因完成。策略负 ED 残差既可调低电制动请求，也可经 H1 映射产生牵引。原归档无法单独确定牵引对 RL 增量的贡献；中列重复超限未达到 C 的触发条件。按原分流保留 H1、停止升级。`PROJECT_PIPELINE.md` §0.2 所列冻结策略牵引消融为待批建议，不属于本条已授权的归档复核。
- **后续回查（2026-12-19，§4.8–4.12）**：整程与条件牵引消融各完成 10 次本地冻结评估。整程去牵引时四个更新点相对 BC 的列距改善均反转；仅屏蔽指定区段与工况的尾列牵引时，预注册区段差量两正两负。按原分流停止该工况归因，保留 H1 和 `FAIL_MULTI`，C 仍挂起。下一步速度带控制权审计建议见 `PROJECT_PIPELINE.md` §0.2，不构成新窗口或规则移交授权。
- **速度带下界审计回查（2026-12-19，§4.12–4.13）**：原 H1 BC 与 ep5/10/15/20 五条原轨迹逐列全步复原成功（`coord_traction` 与 `cyclic_braking` 均零不符）；同状态旁算仅去掉 `chase` 抬升后，五个预锁点×中/尾的退出循环制动判断翻转 **135 次**（原 150 次释放中的全部 135 次高速度释放；前速 60.97–65.00 km/h，原阈值 61.58–68.20 vs 去 `chase` 50.0 km/h）。按 §4.12 第 3 条满足提案条件：仅提案另案 fixed-60 单因素闭环验证，未授权实施、消融、规则移交、训练或扩种；证据见 `PROGRESS_2026-12.md` §4.13 与 `speed_band_chase_audit_20261219/`。
- **审计复核（2026-12-19，§4.14）**：135 次翻转与原轨迹切换索引相符。有效下界同时进入坡度 ED 前馈，拟议闭环配对检验的是 `chase` 下界抬升的整体作用。退出循环制动的判断与实际制动力需分别报告；预算、判读与分流草案见 `PROGRESS_2026-12.md` §4.14，仍待审批。
- **`chase` 5×2 验证回查（2026-12-19，§4.15–4.16）**：按 §4.14 方案完成 5×2 本地串行评估（0 训练更新、0 云费用）；五个 O 原臂逐值复现归档，五个 M 跳过两跟随列 `chase` 下界抬升经复原核验（no-chase 循环状态零不符，chase 同状态 1943–8507 步/列不符）。整程 gap O→M（m）：BC 25.743→216.416、ep5 24.993→170.997、ep10 25.544→275.703、ep15 24.445→249.009、ep20 22.773→281.574；四更新点 D 均正（+146.00~+258.80 m），两对 MAE 与共同覆盖支持退化，安全三线全过。按 §4.14 第 5 条停分支①：**保留 `chase` 规则作专家，另议有界策略替代设计**；未授权训练、规则移交、扩种或新窗，C 继续挂起。证据见 `PROGRESS_2026-12.md` §4.16 与 `chase_lift_ablation_20261219/`。
- **只读复核（2026-12-19，§4.17）**：M 目标缺失减少，退化的是共同有效步上的逐对列距误差。完整规则和 H1 原臂均存在同一决策间隔内多次切换，首步开关保持不能逐步等价。复算入口 `scripts/probes/review_chase_archive.py`。分支①及授权边界不变，设计待批项见 `PROJECT_PIPELINE.md` §0.2。
- **A 组批复（2026-12-19）**：针对本次提请的 `PROJECT_PIPELINE.md` §0.2 A1–A8 全部离线研究任务，owner 原话：“全部批准，在文档里标明即可，我会让deepseek工作”。由 DeepSeek 从 A1 连续执行至 A8，组内无需再次审批。范围为归档与源码只读分析、方法依据核对、设计与预注册草案，0 新仿真、0 训练更新、0 云费用。B 组实现、D 组探针、E 组配对分别另批，C 继续挂起。
- **A1–A8 交付回查（2026-12-19，§4.18–4.25）**：只读审计完成；10 臂归档/配置/时间轴/专家标签锁定，目标跳变、三套输入可见性与逐列交叉统计见 `outputs/logs/review/handoff_traction_20261218/chase_design_A_20261219/`。结论：在当前 1 s 动作/0.1 s 下界更新与 12 维观测接口下，同秒保持、逐步反馈等候选无法同时排除规则代决与时序泄漏，且无泄漏的完整规则专家标签不可因果表达；按 §0.2 退回，**明确否决当前接口候选，不以更弱 BC 放行**。保留 `chase` 规则作专家及 H1 牵引权，`FAIL_MULTI` 不变，C 继续挂起；未授权/未执行 B、D、E，未启动训练、规则移交或扩种，云费用 0。
- **A8 委托裁决（2026-12-19，§4.26）**：结束现行 1 s 保持接口的移交尝试，选择一次局部接口设计复审。仅提频仍有列序时差；只审“原慢动作 1 s，跟随列在各自控制时点每 0.1 s 由可训练策略决定追距开关与有界目标”这一候选。R1–R6 任务见 `PROJECT_PIPELINE.md` §0.2。设计复审不构成新动作语义实施、移交、探针、评估窗或训练授权；保留现行 H1、规则专家、`FAIL_MULTI` 和 C 挂起状态。
- **R1–R6 设计复审回查（2026-12-19，§4.27–4.32）**：只读完成；完整规则与 H1 O 的 0.1 s 快策略标签与解码零不符（H0 rule 解得 `v_bound_min` 最大差 0；H1 五点仅覆盖、不混训练样本）；8 维允许字段与列序时间轴锁定，关闭保留负协调下界、开启速度带内限幅；双频慢/快独立 PPO 采样、掩码、GAE/折扣、终止与串并行/评估/恢复契约及同接口规则供给对照设计闭合。唯一建议 `PROCEED_TO_B_ONLY`：仅提请 owner 批准 B 实现与单测；D 探针/整程、E 训练与云预算另批，正式训练窗前须补建独立 `methodologist`。当前未改源码/未仿真/未训练/0 云费用；保留 H1、规则专家、`FAIL_MULTI`，C 继续挂起。

## ADR-132 双频追距接口：批准 B1–B5 默认关闭实现与测试（2026-12-19）

- **授权来源与范围**：owner 在 R6 交付后委托“文档更新，继续给建议或者给授权”。据此采纳 `PROCEED_TO_B_ONLY`，授权 DeepSeek 按 `PROGRESS_2026-12.md` §4.27–4.33 和 `PROJECT_PIPELINE.md` §0.2 连续完成 B1–B5。允许改相关环境、策略、训练/评估链路、配置校验、元数据和测试；允许本地单元测试及小型确定性集成测试（含合成批次的梯度、保存恢复与串并行对拍）。当前状态为已批待实施。
- **依据与取舍**：旧 1 s 接口无法逐步表达秒内切换。列序时点的八字段能构造专家动作，离线解码与重建下界一致；这足以检验实现，不证明策略拟合或闭环接管。只给中、尾列增加共享的 0.1 s 快策略，慢动作仍为 1 s。默认关闭时保留旧接口、旧 checkpoint 与数值路径。快策略臂、规则供给对照、旧消融模式显式区分；策略臂缺权重、回调或必要字段必须报错，不得回填专家动作。
- **冻结边界**：只替代跟随列额外下界抬升的供给，关闭时完整保留协调下界，开启时按 §4.27 解码。规则阈值与追速偏置只用于专家、规则对照及旧路径。保留 H1 牵引权、协调上限、领航迁就、单列控制、物理、奖励及全部安全保护。§4.33 对精度、概率、端点与测试的澄清优先于 §4.30–4.32 简写。
- **停止边界**：B5 汇总 diff、测试回执、未验证项、D 预注册与成本后停。发现泄漏、规则代决、默认路径漂移、采样/恢复不一致时先在 B 范围内修复并复验；需改动作语义、安全边界或判据则停下报批。D 探针与整程复现、实验性 BC 拟合、E 训练、正式切换、扩种、云资源及提交推送均不在授权内。`FAIL_MULTI` 不变，C 继续挂起。
- **B1–B5 交付回查（2026-12-19，§4.34–4.38）**：按 ADR-132 完成默认关闭双频接口、列序回调与审计、`FastChaseAgent`/BC 夹具、串并行采样/评估/采集器链路与复合 checkpoint/恢复；29 项新测试及 146 项既有回归测试通过，串行 resume、2-env 并行和两臂 collector 小烟测通过（日志 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_B_20261219/`）。默认关闭旧路径逐值回归、快慢独立 RNG、动作概率/熵/端点/掩码与 arm/schema fail-closed 均有测试；未执行 D 探针/整程、E 训练/BC 拟合、云资源或提交推送。B5 停止点：待 owner 决定是否另批 D（预注册与 16–19 h 估算见 §4.38）；正式训练窗前仍需独立 `methodologist`。

## ADR-133 立论口径收口：验收安全线 = 1500 kN；对照基线 = 自建标准 MPC + Standard MAPPO，不再复现 Tube MPC/NMPC（2026-12-19）

- **状态与授权**：✅ owner 2026-12-19 对 `RESEARCH_POSITIONING.md` 与后续决策冲突的两项裁定直接答复。原话要点：「1. 1500 kN」「2. 相对自实现MPC和标准MAPPO作为基线，不再尝试复现 Tube MPC 或 NMPC」。本条立即生效，仅同步文档口径；不改代码、配置、物理、评测阈值或历史产物，不启动实验、训练或云资源。
- **决策一（验收安全线 = 1500 kN）**：主判据 peak 项统一为**车钩力断面力绝对峰值 ≤1500 kN 安全线**（承 ADR-099）；`≤1000 kN` 仅保留为**内部目标/达成记录**（未达成如实报），不再作统一验收口径、过门线或对比胜出依据；ADR-040 的单一 ≤1000 kN 验收表述退役，`§0.4` 的 1500/1000 待办关闭。原 §1.5/§1.6/§1.7 及顶部注释中的旧「≤1000 kN 硬底线/统一验收」表述改述为现行安全线（≤1180 kN 目标线仍退役）。
- **决策二（现行对照基线）**：现行同环境对照只认**本项目自建标准 MPC 与 Standard MAPPO**（定义/冻结按 ADR-122；Standard MAPPO = 共享 actor + centralized scalar critic，其余同 12 维观测/动作接口/奖励/安全层/BC 与预算的单因素对照）；**不再尝试复现 Song2026 Tube MPC 或 NMPC**（ADR-114 的 Tube MPC 移植路线已停用、NMPC 代码已按 ADR-062 删除）；两者仅在 Related Work 作文献叙述，不作主表基线。新同条件结果产出前不得写优于自建标准 MPC 或 Standard MAPPO 的正向主张。
- **同步落点**：`RESEARCH_POSITIONING.md` 顶部、§1.2/§1.2.1/§1.3/§1.5/§1.6/§1.7 与文献表中冲突旧句（旧口径标历史或以现行口径覆盖）；`PROJECT_PIPELINE.md` §0.4/§0.5；导航 `AGENTS.md` / `docs/README.md` / `REFERENCE_INDEX.md`。ADR-040/042/062/096/099/114/122 等历史 ADR、诊断/日志正文不回改，按 append-only 保留。
- **不做**：不重跑评估、不改历史数字、不修改安全层/评测代码、不把标准 MPC 与 Standard MAPPO 的实现或窗口纳入本条授权（仍按 ADR-122 独立推进与审批）。
- **相关**：ADR-040（原 1000 验收）、ADR-042（旧主 claim）、ADR-062（NMPC 删除）、ADR-096（内部组件不作基线）、ADR-099（1500 安全线/卖点退役）、ADR-114（Tube MPC 移植停用）、ADR-122（自建标准 MPC + Standard MAPPO 恢复）。

## ADR-134 双频 seed2：先整程验收，再条件启动本地 PPO（2026-12-23）

- **授权**：Owner 针对两份交接明确“owner全部批准，并且需要给ds留出自主决策空间”。验收方据此决定本窗口路径、判据和资源分配。新权限只对新标签生效；原批准、失败、停点、锚点均原样保留。正文及操作细则见 [RESULT 顶部 A1–A5](../RESULT.md)。
- **路径**：`dual_rate_e_pair_s2_20261223_153930` 已有双臂拟合停点。先 C（原提交冻结整程），通过后优先 B（复用权重的受检交接），B 在正式启动前无法安全实现才准 A（完整从头一次）。仅一个正式 full 窗。保留 F 学习供给、R 规则供给、H1 权限、原物理/奖励/安全层、本机 CPU seed2、各臂 20 更新 × 4 环境 × 至多 31500 步，BC 与 ep5/10/15/20 固定 60 起速整程。
- **判读**：采用本次交接 D1–D6 推荐数值。45000 为采集上限，实际到终点且 ≤31500 步为完程，逐点守 §0.5 硬线。按 ADR-131 分开自身增量和供给策略差。5% 仅为多点探索性区分门槛。四点至少三点同时满足 F 列距 MAE ≤130 m、相对 R 峰值增幅 ≤2%、累计超限计数 ≤30000。采纳既有轨迹范围之外的宽限值作内部筛查，30000 是实际约束，不是安全标准。另报 19384 敏感性，不改旧 `FAIL_MULTI`。无同期 H0 不判替代。本条不改变论文立论、正式对照或安全线。
- **边界**：准许必要的隔离实现、测试、本地提交、干净部署、审查角色、任务注册及清理。正式更新前必须按 §0.8.2 和审查规则 §10.5 取得证据，条件齐即继续。失败保留现场，可继续独立分析与工程修复，禁止用重拟、换标签续时或改门槛掩盖失败。扩种、云、推送及正式长训不在本地配对范围内。

## ADR-135 T26 后续优化路线：补观测、单因数试验与五项方向批准（2026-12-25）

- **授权来源与范围**：owner 2026-12-25 审阅 R 臂、F 臂说明及重订计划后明确批准：补齐三项观测（快策略每回合过程指标、奖励按步与按里程归一、训练越线与探索动作对应），并批准五个优化方向——改动作输出结构、自适应噪声与偏离约束、快慢策略更新分开、价值估计与信用分配调整、整理奖励口径；要求写入文档。本条仅登记方向批准与后续计划，不启动训练、不改代码、不改判据、安全线或论文口径。
- **依据**：T26 attempt3 终态见 [RESULT](../RESULT.md) 页末与 `PROGRESS_2026-12.md` §4.39：D4 10/10 但 D3、D6 与绝对门未过，无稳定学习增益；快策略探索噪声上升、确定性拟合退化、慢策略偏离早停与训练/评估不同向等诊断已记录。F 臂为可学习快供给（慢策略 1 s、快策略 0.1 s），R 臂为同接口规则供给对照；F 对 R 是整体供给方案比较，不是等参数、等计算预算的单因素学习效应。
- **重订计划**：
  1. **最小观测补丁（不训练）**：只加三类能决定下一步的字段——快策略每回合探索噪声标准差、熵、新旧策略偏离、实际更新次数、策略与价值损失、真实优化目标、开启请求比例、有效动作比例；奖励项回合总量、每步均值、按里程归一均值，间距项与车钩力项分开；训练越线的回合、时刻或位置、峰值、当时慢/快动作、开关状态、请求速度、探索噪声，并附同状态确定性动作对照。用固定样本验证新增日志不改变随机流和训练轨迹；旧归档能复算的复算，不能补回的明确标缺。
  2. **第一训练窗——快策略熵项单因数试验**：新标签、本地资源、种子 2、F/R 同窗；从同一冻结行为克隆起点重训，不接旧失败检查点。F 臂只把快策略熵系数单独设为 0，慢策略与 R 臂不变。先跑 20 回合完整训练，在第 5/10/15/20 回合做固定整程评估，沿用既有判据与 1500 kN 安全线；若方向有效，再按新预注册延长至 40 回合。读三层：安全与完程；固定整程评估相对自身起点和 R 臂；快策略噪声是否停止上升、确定性拟合是否停止退化。
  3. **按第一窗结果分流**：噪声受控且评估改善，先复核稳定性，再谈扩窗或扩种，不直接声明收益；噪声受控但评估不改善，转快慢更新预算分开；噪声仍上升，转自适应噪声与偏离约束，仍无效再做有界输出结构与概率修正；安全或完程失败，停止该方向并保留越线与动作对照，不扩窗。
  4. **后续候选顺序（可被分流覆盖）**：快慢更新预算分开；自适应噪声与偏离约束；有界输出结构加概率修正；价值估计与信用分配调整；奖励口径归一先作诊断，确需改奖励面时最后单独预注册。
  5. **统一门槛**：每个训练窗只改一个机制，R 臂同窗对照，训练越线单独披露，单种子不作为最终结论，正式开窗前完成预注册与启动前检查。安全线 1500 kN、既有判据、物理与安全层、评估协议保持不变；不自动追加、不扩种、不上云、不推送；新机制不得改写旧归档或历史失败记录。

## ADR-136 T26 后续路线细化：首窗前提条件化 + 熵键解耦与噪声复算前置（2026-12-25）

- **状态**：修订（细化 ADR-135 的首窗排序与前置；五项方向批准、观测补丁与统一门槛保留）。
- **授权来源**：owner 2026-12-25 要求"按审核结论重新制定计划并写入相关文档"。本条仅登记排序细化与前置工程，不启动训练、不改判据/安全线/物理/评估协议/论文口径，不扩大 ADR-135 已批的五个方向。
- **背景（审核发现，均一手核对）**：
  1. **首窗前提未证实**：ADR-135 首窗（快策略熵项归零）压在"快策略探索噪声上升"上，其「依据」称该诊断"已记录"，但所引 `PROGRESS_2026-12.md §4.39` 只含 D3/D6/绝对门失败与训练越线，无噪声/熵诊断。代码侧：逐集落盘 `log_episode` 只写慢策略 entropy/KL/value_loss（`train_runner.py:508-514`）；快策略 `fast_entropy` 在 `end_episode` 算出（`dual_rate.py:547`）但未落盘；快策略 `log_std` 仅存于权重、无逐集时间序列；`decision_trace.py` 无快策略噪声/熵字段。ADR-135 item 1 本身把"快策略每回合探索噪声标准差/熵/偏离"列为需新增字段，佐证当前不在归档。⇒ "确定性评估退化"有据（F 确定性 gap BC 26.51→ep25 24.75→ep40 28.17 m），但"探索噪声上升"无逐集记录，可从 ep1–40 保存检查点前向复算、尚未算过。
  2. **与方向层先例的张力**：`DECISIONS_2026-11A.md`（W4-v21 归因，ADR-073 背景，约 L757）曾推断"熵是结果非原因……伴生现象"，据此选 B（改奖励组合）不选 A（调 LR/熵）、"A 不先做"。新首窗把熵干预放第一，须正面回应该先例或给出快策略熵为因的新证据（那是慢策略/旧动作空间结论，不能直接套用，但按"先读已定稿再开口"纪律须交代）。
  3. **单因素实现缺口**：`registry.py:90` 快策略 `entropy_coef` 与慢策略共用同一配置键（`registry.py:67` 亦传慢），无独立 `fast_entropy_coef`。"F 快熵=0、慢不变"无法靠改配置直接实现；naive 设 `entropy_coef=0` 会连慢熵一起归零、污染单因素。须先解耦。
  4. **排序与失败 signature（推断，非定论）**：T26 数据为 F 随训练逐步劣化、R 改善（D6 差 +0.35%→+19.35%），更直接指向学习信号/信用分配/奖励口径失配或 BC 初始化差（速度诊断：首次失败权重训练段几乎不响应前列速度），而非典型熵爆炸。原排序把信用分配/奖励置末位，仅在噪声前提成立时合理。
- **结论（重订计划，细化 ADR-135）**：
  1. **观测补丁 + 噪声前提复算（不训练）**：保留并强化 ADR-135 item 1 的三类新增字段；**并必须**用保存的 ep1–40 检查点在固定输入上离线复算快策略 `log_std`/熵/确定性输出轨迹，产出"噪声是否随训练上升"的可复核读数（旧归档能复算的复算、不能补回的标缺）；固定样本验证新增日志不改随机流/训练轨迹。
  2. **前置工程——解耦快/慢熵键（不训练）**：新增独立 `fast_entropy_coef`（缺省回退 `entropy_coef`、零回归），快/慢熵分开下发；随机流中性 + 零回归测试；未解耦前不得声称"只动快策略熵"。隔离实现 + 测试。
  3. **首窗前提闸（条件化）**：仅当步骤 1 复算**证实**快策略探索噪声随训练上升，才预注册"快策略熵项归零"首窗（新标签/本地/种子 2/F-R 同窗/同一冻结 BC 从头重训/F 只设快熵 0、慢与 R 不变/先 20 回合、5/10/15/20 固定整程/沿用既有判据与 1500 kN 安全线）。**若噪声未上升或证据不足，不预注册熵窗**，改按数据 signature 重排首窗候选（优先学习信号/信用分配/奖励口径诊断）并报 owner。新增"前提被证伪"分支（ADR-135 item 3 原分流只覆盖熵窗跑完后的结果）。
  4. **熵窗预注册必含**：① 同种子同 BC 的 matched-episode 对照（新 F(ent=0) ep5/10/15/20 对旧 F(ent=0.005, T25) 同点）作最干净单因素读数；② 最小可检测效应与 20 集灵敏度说明（明显退化在 ep20→40、ep1→20 温和，20 集零结果不得干净证伪熵假设，必要时按新预注册延长至 40）；③ 对 11 月"熵是症状非病因"先例的正面回应；④ 读三层：安全与完程 / 固定整程相对自身起点、R 臂与 matched-episode 旧 F / 快策略噪声是否停止上升、确定性拟合是否停止退化。
  5. **统一门槛（继承 ADR-135 item 5）**：每窗单机制、R 同窗、训练越线单列、单种子不作结论、预注册 + §0.8.2 六问 + ADR-070 护栏 + closer schtasks 注册且心跳 rc=0 后才开机；不自动追加/扩种/上云/推送；不改写旧归档与历史失败记录。
- **后果/边界**：ADR-135 五项方向批准、观测补丁、统一门槛继续有效；其 item 2/3 的"首窗=熵项、无条件"被本条条件化取代。ADR-135「依据」中"噪声上升……已记录"按 append-only 保留原文、以本条"待复算证实"为准。代码改动仅在步骤 2 隔离实现，不在本条落地。
- **SSOT 联动**：本条不改立论口径/安全线/对照定义 ⇒ `RESEARCH_POSITIONING.md` 无需改动；`PROJECT_PIPELINE.md §0.1` 与 `RESULT.md` 顶部执行单已同步更新。
- **相关**：ADR-135 / ADR-134 / ADR-070 / ADR-073（11 月熵先例）/ ADR-088 / `PROJECT_PIPELINE.md §0.8.2` / `RESULT.md` 顶部 / `outputs/logs/review/dual_rate_extension_20261224_123000/attempt3/T26_attempt3_final_adjudication.json`。

## ADR-137 T26 首窗重排：采纳分裂读数前提闸，转学习信号/奖励离线诊断先行（2026-12-25）

- **状态**：决策（解决 ADR-136 前提闸的停报；首窗由"熵项条件化"重排为"学习信号/信用分配/奖励口径离线诊断先行"，熵项后置）。
- **授权来源**：owner 2026-12-25 对下一步计划明确"默认全部授权"，要求写入文档、不需执行具体任务；同日追加指示 **§0.8.2 开训检查单接受通用授权豁免**（本条计划范围内开训不再单独重走 G1–G3 检查单）。本条登记授权与重排后的计划；不启动训练、不改判据/安全线/物理/评估协议/论文口径。**云红线（规格/单价/总价/墙钟）不豁免、作为执行前置保留**；本计划阶段 0 不上云，阶段 2 若上云另批。
- **背景（前置三步已执行并一手核验）**：
  1. ADR-136 步骤 1/2 已交付：观测补丁 + `fast_entropy_coef` 解耦，部署分支 `feat/dual-rate-observability` 提交 `2c47ee6`；随机流/轨迹中性 `obs_patch_invariance_result.json all_pass=true`；ep1–40 固定输入噪声复算 40/40（+ attempt1/2 ep21–40），证据 `outputs/logs/review/t26_followup_obs_20261225/`，`offline_recompute.exit=0`、收尾门禁 exit 0。
  2. **前提读数分裂**（`fast_noise_fixed_inputs_summary.json`）：全量速度目标噪声 σ=exp(log_std) ep1→40 `0.940→2.188`（×2.17，ρ+0.998）、训练切分 `0.952→2.536`（×2.47，ρ+0.999）上升；但 holdout 切分 `0.887→0.766`（×0.85，ρ−0.652）下降；联合熵所有切分下降（全量 ρ−0.983）。⇒ 非"探索爆炸"，"快策略熵项归零"首窗前提不成立，按 ADR-136 前提闸不预注册熵窗。
  3. **复算局限（如实）**：固定输入=共享 BC 专家观测，非策略自身 rollout 在线分布；旧在线快策略逐集字段缺失无法补回（已标缺）。观测补丁已使未来训练可落在线噪声。
  4. **数据 signature（推断，非定论）**：F 相对 R 逐步劣化（D6 +0.35%→+19.35%）、联合熵下降、留出噪声下降，更指向学习信号/信用分配/奖励口径失配或 BC 初始化差，呼应 ADR-073"熵是症状非病因"。
- **结论（重排后的下一步计划）**：
  1. **阶段 0——学习信号离线诊断（不训练、不上云，当前唯一执行项）**：定位 F 相对 R 劣化的最早可验证环节，独立可并行、受阻转独立项：A1 奖励分项逐集分解（`gap_eff`/车钩/速度/cost，间距与车钩分组），查分项此消彼长（ADR-073 signature），新窗用 `train_reward_terms_norm`、ep1–40 从归档复算；A2 快/慢回报与 GAE 递推复核（T15 式），查快策略优势信号连贯性/共享奖励跨链误计；A3 快价值头校准 / ValueNorm 漂移；A4 BC 初始化质量（快 BC 对前列速度响应，速度诊断在当前 BC 重查）；A5 train/holdout 噪声分裂归因（log_std 头对 8 维输入依赖，判断上升是否训练分布特异）。每项交支持证据 + 最强反例 + 可排除解释 + 仍缺证据。
  2. **阶段 1——首窗机制选择闸**：按阶段 0 定位选首窗单机制——奖励分项交换→奖励组合重构（乘性/COVER，ADR-073/Mysore/Lu；改奖励面须从头训 + 单独预注册）；优势/信用分配失配→价值估计与信用分配调整；BC 差→先修 BC。熵项维持后置（联合熵下降）。定位不清不预注册任何训练窗。
  3. **阶段 2——训练窗（若阶段 1 证成，另行预注册后启动）**：新标签/本地/种子 2/F-R 同窗/同一冻结 BC 从头重训；预注册 + ADR-070 护栏 + closer schtasks 注册且心跳 rc=0 后才开机（§0.8.2 开训检查单按 owner 通用授权豁免，不再单独重走）；预注册必含 ADR-136 步骤 4（matched-episode 旧 F 对照、最小可检测效应与 20 集灵敏度说明、对 11 月熵先例的正面回应）。
  4. **统一门槛（继承 ADR-135/136）**：每窗单机制、R 同窗、训练越线单列、单种子不作结论；1500 kN 安全线/既有判据/物理/安全层/评估协议不变；不自动追加/扩种/上云/推送；不改写旧归档与历史失败记录。
  5. **遗留**：PS1 计时断言 fail（`1.556<1.5`，环境抖动、单测复跑通过、不在补丁路径）标 flaky 跟踪；观测补丁在部署分支，合并主工作区需另行授权。
- **后果/边界**：本条为计划与授权登记，owner 明示不需执行具体任务；阶段 0 离线项与阶段 2 训练窗的实际执行另行按本计划推进。ADR-136 前提闸的"证伪/证据不足→重排"分支由本条落地；熵键解耦既成，若日后熵窗获证成，实现前置不再是障碍。
- **SSOT 联动**：本条不改立论口径/安全线/对照定义 ⇒ `RESEARCH_POSITIONING.md` 无需改动；`PROJECT_PIPELINE.md §0.1` 与 `RESULT.md` 顶部执行单已同步更新。
- **相关**：ADR-135 / ADR-136 / ADR-134 / ADR-070 / ADR-073 / ADR-088 / `PROJECT_PIPELINE.md §0.8.2` / `RESULT.md` 顶部 / `outputs/logs/review/t26_followup_obs_20261225/` / `outputs/logs/review/dual_rate_extension_20261224_123000/attempt3/T26_attempt3_final_adjudication.json`。

## ADR-138 T26 后续首窗前置顺序：先规则供给托底慢策略，再冻结慢策略验证快通道，再联合微调（2026-12-25）

- **状态**：修订（补充 ADR-137 的阶段 1/2 前置顺序；阶段 0 离线诊断、五项方向批准与统一门槛保留）。
- **授权来源**：owner 2026-12-25 要求将“先以规则供给托底让慢策略站稳，再冻结慢策略验证快通道增量，最后联合微调”写入计划文档。本条仅登记顺序与前置边界，不启动训练、不改代码、判据、安全线、物理/安全层或论文口径。
- **依据/问题**：ADR-137 的阶段 1/2 仍允许直接进入快慢同窗训练。若慢策略自身在规则快供给下尚未站稳（T26 规则供给对照臂亦未达到原学习判据），直接学习快通道会把慢侧的奖励、信用分配、初始化问题与快侧高频追距问题混在一起，后续难以归因。快慢分层职责与时间尺度不同，先建可用的慢策略基线更稳。
- **补充顺序**：
  1. **阶段 0 不变**：当前唯一执行项仍是学习信号/信用分配/奖励口径离线诊断，不训练、不上云。
  2. **阶段 1a——规则供给托底、慢策略先站稳**：快通道固定使用规则供给，不训练快策略；只训练慢策略，并按阶段 0 定位每次只修一个慢侧/共享机制。按既有固定整程评估、安全线与完程门槛判定，不另立阈值；慢策略未站稳前不得进入快通道学习或联合训练。
  3. **阶段 1b——冻结慢策略、单独验证快通道**：仅当慢策略达到可用基线且剩余差距可归因于固定规则供给的秒内追距响应不足时，冻结慢策略权重，只训练快策略；与同冻结慢策略的规则供给基线在同等评估下对照，单独预注册，不得同时解冻慢策略。
  4. **阶段 1c——联合微调**：仅当冻结慢策略下快通道相对规则供给显示稳定增量后，才在另行预注册的训练窗解冻慢策略做联合微调，复核整体收益、安全与完程。
  5. **统一门槛不变**：每窗单机制、同窗对照、训练越线单列、单种子不作最终结论；原预注册、塌缩护栏、收尾注册与心跳要求按 ADR-137 及既有规则执行（§0.8.2 豁免与云红线口径沿 ADR-137）；不自动追加、扩种、上云、推送。
- **边界/后果**：阶段 0 定位不清，或慢策略在规则供给下未站稳，不开启快通道学习；若规则供给本身已足够，不必然进入阶段 1b/1c。ADR-137 阶段 2 的联合双窗安排由本条前置顺序细化，未获另行预注册不得直接执行。
- **SSOT 联动**：`PROJECT_PIPELINE.md §0.1`、`RESULT.md` 顶部执行单已同步；`RESEARCH_POSITIONING.md` 无需改动。
- **相关**：ADR-135 / ADR-136 / ADR-137 / ADR-073 / `PROJECT_PIPELINE.md §0.8.2` / `RESULT.md` 顶部。

## ADR-139 阶段 0 诊断后下一步：阶段 1a 规则托底慢策略 + 零训练区段分解追查训练-评估背离（2026-12-25）

- **状态**：计划细化（落实 ADR-137 阶段 0 完成后的阶段 1 闸，衔接 ADR-138 阶段 1a 顺序；阶段 0 结论与五项方向批准保留）。
- **授权来源**：owner 2026-12-25 指示"直接写入计划文档即可，不需要确认"。本条仅登记下一步计划与前置，不启动训练、不改代码、判据、安全线、物理/安全层、评估协议或论文口径。
- **背景（阶段 0 已完成并一手核验）**：A1–A5 脚本 exit 全 0、阶段 0 门禁 exit 0、`no_training_or_optimizer=true`、旧归档未改；证据 `outputs/logs/review/t26_stage0_diagnostics_20261225/`。
  1. **排除项（收窄假设空间）**：A4——当前标准化 BC 质量强（active-x MSE/标签方差 train 0.0012 / holdout 0.1147，前列速度中位响应 1.14/1.26 m/s per m/s vs 专家 1.0，观测斜率 0.102/0.104 vs 专家 0.1029；旧版速度失敏不可复现）⇒ **BC 初始化差不是首要瓶颈**；A2——慢 GAE 独立复算 rel 1.35e-5、边界探针、逐 agent 标准化吻合，共享奖励 3×慢/2×快为设计非跨链误计 ⇒ **GAE/边界实现错被排除**（但共享奖励稀释逐列信用）；A1——F 训练期 gap_eff/rel_anchor/speed_over 都改善、仅车钩罚略增 ⇒ **ADR-073 分项交换签名在 F 上不被支持**；A3——校准 corr 0.90–0.93、R² 从 −1.64(ep25) 到 0.60(ep40)、ValueNorm 漂移与慢端同向 ⇒ **快价值头塌缩/快端独有 scale bug 被排除**（仍留 −13k~−34k 负偏）；A5——log_std 上升输入依赖、train/holdout 特异、位置支撑差大（holdout 位置 +2.15σ、仅 7.54% 与训练重叠）但非唯一、clamp-high 有贡献 ⇒ **全局均匀增噪被排除**。
  2. **未解候选（推断，非定论）**：(1) 训练-评估背离/分布漂移——F 训练奖励改善而固定整程评估 gap 变差，F−R gap_eff 差从 BC −0.325 扩至 ep40 −1.595（A1+A5）；(2) 快价值 return-scale 负偏（A3）。**注意**：旧归档只存慢决策轨迹，未存在线快 transition/value/advantage，无法核快优势信号连贯性。
  3. **A5 细节**：在真实评估策略状态上 log_std 其实上升（−0.0335→0.1924，81.86% 状态在训练位置区间），与固定专家输入 holdout 下降不一致 ⇒"holdout 噪声降"部分是专家输入按时间切尾段的产物；**联合熵在所有切分下降，前提闸"不开熵窗"仍成立**。
- **结论（下一步计划）**：
  1. **阶段 0 补项——零训练区段/位置分解（先做或并行）**：用现有固定评估轨迹把 F−R gap 退化按线路区段/位置分解，检验"尾段/训练支撑外状态集中"假设；核对 A3 价值负偏是否与退化区段重合；不训练、不上云。
  2. **阶段 1a（下一步可执行方向）**：按 ADR-138，快通道固定规则供给、只训练慢策略；**启动前须预注册"慢策略站稳/可用基线"判据**（沿用既有固定整程 + 1500 kN 安全线 + 完程门槛，不另立阈值，但写明达到什么算站稳，避免事后解释）；按阶段 0 定位每次只修一个慢侧/共享机制；预注册后按既有门槛启动。
  3. **在线快信号缺口排入规划**：阶段 1a 快通道为规则、不产生快学习信号；在线快 advantage/价值缺口只能在阶段 1b（冻结慢、训快）或一次带观测的诊断运行补上；**不得以固定输入代理当作在线信号**。
  4. **暂缓**：奖励组合重构窗与快通道窗——A1 不支持 F 的分项交换，ADR-073 乘性/COVER 路线进一步后置；快通道学习按 ADR-138 等慢基线站稳；熵项维持后置（联合熵下降）。
  5. **口径与遗留**：§0.8.2 开训检查单的豁免是 owner 明示、已记入 ADR-137，且**有界**——预注册、ADR-070 塌缩护栏、closer 注册 + 心跳 rc=0、云红线（规格/单价/总价/墙钟）均**未豁免**，保留；观测补丁在部署分支（`2c47ee6`）合并主工作区需另行授权；PS1 计时 flaky 已跟踪；不改写旧归档与历史失败记录。
- **后果/边界**：本条为计划登记，不启动训练、不改代码/判据/安全/物理；阶段 1a 训练窗须另行预注册后按既有门槛启动；阶段 1a 结论不成立时不自动进入 1b/1c。
- **SSOT 联动**：不改立论口径/安全线/对照定义 ⇒ `RESEARCH_POSITIONING.md` 无需改动；`PROJECT_PIPELINE.md §0.1` 与 `RESULT.md` 顶部执行单已同步更新。
- **相关**：ADR-135 / ADR-136 / ADR-137 / ADR-138 / ADR-073 / ADR-070 / ADR-088 / `PROJECT_PIPELINE.md §0.8.2` / `RESULT.md` 顶部 / `outputs/logs/review/t26_stage0_diagnostics_20261225/`。

## ADR-140 验收方裁定：A6 后仍定位不唯一 → 派 A7 退化区段快动作失效离线分解；预定义"慢策略站稳/可用基线"口径（2026-12-25）

- **状态**：验收方裁定 + 派单（落实 ADR-139 阶段 1a 闸；owner 委托验收方决定机制与口径）。
- **授权来源**：owner 2026-12-25 明确"你就是验收方，按照你的理解和计划执行即可，owner 没什么看法"，并厘清**验收方职责 = 写文档 + 分析结果，具体跑脚本/开训练由执行方做**。本条为验收方据 A1–A6 分析作出的裁定与派单，不启动训练、不改代码、判据、安全线、物理/安全层、评估协议或论文口径。
- **背景（A6 已交并一手核验）**：A6 脚本与门禁 exit 0、18 条两臂固定评估轨迹重算与原结果最大差 2.52e-13、价值偏差复算与 A3 摘要最大差 7.28e-12；证据 `outputs/logs/review/t26_stage0_segment_decomp_20261225/`。A6 排除：① 纯尾段/训练支撑外集中（约 75.8% 退化在 BC 训练位置支撑内，尾段绝对列距误差两臂均最低）；② 全程均匀退化（退化集中中段个别区间，最大 20–25 km：F 29.2 vs R 12.4 m）；③ 价值负偏与列距退化同区段（偏差最负在尾段/40–45 km，分箱相关仅中等）。**剩余线索 = 特定中段区间规则快供给明显更好**；但 F/R 慢策略各自训练已分叉，F−R 是整体供给方案差，不能干净归因到快或慢——是线索非定位。
- **裁定**：
  1. **仍定位不唯一 ⇒ 维持"定位不清不预注册任何训练窗"**。不强行指定一个无唯一证据支撑的慢侧/共享机制去开阶段 1a，避免无据单因素改动重演空窗。
  2. **派 A7（零训练离线，执行方执行、验收方分析）**：在 A6 的最大退化区段（尤其 20–25 km）做**快动作失效分解**——用现有固定评估轨迹，**同状态**对比学习快供给 vs 规则快供给的开关/抬升/速度请求/协调下界，定位"学习快供给在这些区段到底做错了什么"。这是开训练前最后一个便宜的离线角度。每项交支持证据 + 最强反例 + 可排除解释 + 仍缺证据；不训练、不 env.step、不优化器，旧归档只读。**注意混杂**：F/R 慢策略分叉，须用同状态快对比隔离快供给；若仍不能干净定位，如实说明、不硬凑。
  3. **预定义"慢策略站稳/可用基线"口径（owner 委托，验收方定）**：规则快供给下、慢策略从冻结 BC 起训、种子 2 本地；预注册各固定整程（fixed-60）点 **D4 安全 + 完程全过**，且**末两点列距不劣于自身 BC**（不劣化平台）；明确**弱于**完整 D3/D6 学习增益判据，只作"可用平台基线"、不作增益主张。供阶段 1a 一旦机制定位即套用，不另立安全阈值。
  4. **分流**：A7 若锁定单一机制 → 按该机制走阶段 1a 预注册（单机制、R 同窗、上述站稳口径）；A7 仍不能定位 → 停报 owner，申请**带观测在线诊断运行**的破局授权（探针级、无机制改动、无增益主张、预注册 + 护栏 + closer），补在线快信号 + 逐步位置后再定位。
  5. **口径与遗留沿 ADR-139**：预注册、ADR-070 塌缩护栏、closer 注册 + 心跳 rc=0、云红线均未豁免；观测补丁在部署分支合并主工作区需另行授权；PS1 计时 flaky 跟踪；不改写旧归档与历史失败记录。
- **后果/边界**：本条为验收方裁定 + 派单，不启动训练；A7 由执行方执行、验收方只分析结果与写文档。阶段 1a 训练窗仍须机制定位后另行预注册。
- **SSOT 联动**：不改立论口径/安全线/对照定义 ⇒ `RESEARCH_POSITIONING.md` 无需改动；`PROJECT_PIPELINE.md §0.1` 与 `RESULT.md` 顶部执行单已同步。
- **相关**：ADR-135 / ADR-136 / ADR-137 / ADR-138 / ADR-139 / ADR-073 / ADR-070 / ADR-088 / `RESULT.md` 顶部 / `outputs/logs/review/t26_stage0_segment_decomp_20261225/`。

## ADR-141 验收方批准有界破局授权：带观测在线诊断运行（探针级、无机制改动、无增益主张）（2026-12-25）

- **状态**：验收方授权裁定（落实 ADR-140 第 3 项分流"仍不能定位 → 申请带观测在线诊断运行破局授权"分支）。
- **授权来源**：owner 2026-12-25 委托验收方裁定（"你就是验收方，按照你的理解和计划执行即可，owner 没什么看法"；并厘清验收方职责 = 写文档 + 分析结果，执行由执行方做）。A7 已交并一手核验、分流前提成立，验收方据 ADR-140 批准本次**有界**破局授权。本条不启动训练（由执行方按预注册执行）、不改判据、安全线、物理/安全层、评估协议或论文口径。
- **背景（A7 已交并一手核验）**：A7 脚本与门禁 exit 0；规则重算 ep25–40 两臂 219,204 行与 R 记录 `fast_b/v_req` 完全一致（b 失配 0、v_req 最大差 0），ep40 学习确定性输出 b 失配 0、v_req 最大差 4.77e-6。A7 找到**可复现快供给欠请求/欠抬升缺陷**：20–25 km 同状态同时开帧学习 v_req 比规则低 0.73/0.51 m/s，学习开帧请求仅比前列速度高 0.07/0.25 m/s（规则 0.79/0.77），51%/32% 开帧请求低于前列速度；BC 时 +0.05/−0.26 → ep40 −0.73/−0.51（RL 期漂移、非 BC 继承）；开关一致率 99.4–99.8%。排除开关逻辑错、协调下界主导、BC 初始化欠请求、安全层修改/AB 否决。**但**最强反例：欠请求全线路普遍、幅度最大在 10–15/15–20 km（−1.44/−1.52 m/s）而非退化最大的 20–25 km（−0.73），且 20–25 km F/R 状态强分叉（gap_err_control 均值 33.2 vs 12.5 m、开关率 0.414 vs 0.216）⇒ 快动作映射 alone 不能干净解释 20–25 km 集中；仍缺 env.step 反事实、在线快信号、多种子。**分流前提成立**：未干净锁定单一机制、未给阶段 1a 所需慢侧/共享机制。
- **裁定（批准有界破局授权）**：
  1. **批准一次带观测在线诊断运行**：目的 = 补 A1–A7 反复缺失的**在线快策略 transition/advantage/value + 训练逐步位置 + 慢侧信号**，以定位"欠请求为何在 RL 期出现、快优势信号是否在强化它"。**探针级、无机制改动（熵/奖励/物理/动作权限不变）、无增益主张**；产物标 `probe-only / not-for-acceptance`，权重/状态不继承给正式窗。
  2. **预注册必含（执行方起草、验收方核）**：目的与定位问题；配置（学习快供给 F 臂）；**起点与时长论证**——欠请求在 RL 期才显现，须说明从 BC 短训能否捕获、或从某完整状态检查点带观测恢复有限集；若恢复须核完整状态/优化器/ValueNorm/RNG，禁仅权重；采集字段清单；停止条件；探针后如何再定位。
  3. **安全与执行门槛（不豁免）**：ADR-070 塌缩护栏在位；独立收尾 closer 以 schtasks 注册、设置回读 + 心跳 rc=0 后才开机；>5 min 走 schtasks 独立进程树（不在 IDE 终端）；1500 kN 安全线观测；本地、单种子、不上云、不推送、不自动追加/扩种。§0.8.2 G1–G3 沿 ADR-137 owner 通用授权豁免，但**预注册/护栏/closer/云红线不豁免**。
  4. **探针后再定位**：执行方交在线信号后，验收方分析能否锁定单一机制；能 → 按该机制属慢/快走阶段 1a 或 1b 预注册；仍不能 → 停报 owner 作战略决策，**不自动升级更多训练**。
  5. **诚实边界**：本探针是**观测性**的，补在线信号；**不直接回答 env.step 反事实**（"把学习 v_req/抬升提到规则水平能否闭合 20–25 km gap"）——那是干预性实验，若需要另行授权；不得把观测读数当因果闭环结论。
- **后果/边界**：本条为授权裁定，不启动训练；执行方按预注册执行、验收方只分析结果与写文档。授权**仅限本次有界探针**，不构成后续训练窗的概括授权。
- **SSOT 联动**：不改立论口径/安全线/对照定义 ⇒ `RESEARCH_POSITIONING.md` 无需改动；`PROJECT_PIPELINE.md §0.1` 与 `RESULT.md` 顶部执行单已同步。
- **相关**：ADR-135 / ADR-136 / ADR-137 / ADR-138 / ADR-139 / ADR-140 / ADR-070 / ADR-073 / ADR-088 / `RESULT.md` 顶部 / `outputs/logs/review/t26_a7_fast_action_failure_20261225/`。

## ADR-142 验收方核可带观测在线诊断预注册，并按 owner 指示把时长延至 ep21–40（2026-12-25）

- **状态**：验收方核可 + 有界修订（落实 ADR-141 第 2 项"预注册执行方起草、验收方核"）。
- **授权来源**：owner 2026-12-25"已经完成注册"，并指示"如果不是技术阻塞，你可以把单次任务留下的长一些，减少我们的交互次数"。验收方核对预注册草案满足 ADR-141 边界、无技术阻塞，予以核可；并按 owner 指示把时长从 ep21–25 延至 ep21–40（一次跑全漂移、减少交互）。本条不启动训练（执行方按核可执行）、不改判据、安全线、物理/安全层、评估协议或论文口径。
- **核可结论**：预注册草案（`t26_online_diag_prereg_20261225/PRE_REGISTRATION.md` / `preregistration.json`）满足 ADR-141 全部边界——探针级/无机制改动/无增益主张/`probe-only` 不继承；目的与定位问题（在线快优势是否强化低请求）；配置冻结（F 学习供给、与 T26 F 学习语义一致、仅加默认关闭观测与探针隔离目录）；起点 ep20 完整状态恢复论证（核慢/快权重+优化器+ValueNorm+RewardRMS+全部 RNG+输入标准化，禁 latest/best/仅权重/重拟合）；采集字段（在线快 raw-step transition + 慢侧 decision_trace 补位置）；观测中性固定样本测试 + ep 匹配回放闸；停止条件；安全门槛（ADR-070/closer 注册回读心跳/schtasks/1500 kN/本地单 seed 不上云）；探针后再定位分流；诚实边界（不答 env.step 反事实）。**予以核可**。
- **有界修订（按 owner"跑长一些、减少交互"指示，无技术阻塞）**：
  1. **时长 ep21–25 → ep21–40（20 次更新）**：A7 示欠请求 ep20 −0.39 → ep40 −0.73 m/s 持续增长、最大退化在 ep40；一次跑全漂移更可能锁定机制、避免 ep21–25 后再交互延长。匹配回放闸参照扩至旧 T26 F ep21–40（attempt3 已存 ep26–40，执行方补其数值状态参照；仍按数值状态逐项比、不比合法不同的元数据）。
  2. **技术墙钟上限 2 h → 4 h**（ep21–40 约 2.4 h + ep40 快评）；上限仅技术保护、不作学习判据。
  3. **ADR-070 护栏快评点 ep25 → ep40**（探针末点，band ≥ 0.8×源 ep20 fixed_ep20）；匹配回放已保证复现旧非塌缩轨迹，单末点快评足够。
  4. **其余边界一律不变**：探针级/无机制改动/无增益主张/`probe-only` 不继承；本地单 seed CPU；不上云/不扩种/不推送/不自动追加；预注册/护栏/closer/云红线不豁免；观测中性 + 匹配回放闸（任一集数值状态不等价即停）；1500 kN 训练越线逐集单列。
- **执行**：执行方按核可 + 修订实现纯观测补丁 → 固定样本中性/字段测试 → 探针标签/起点核验 → closer 注册 + 设置回读 + 心跳 rc=0 → schtasks 启动 ep21–40 → ep40 快评 → 交在线数据 + 核验清单给验收方分析。**验收方不跑脚本/探针**。
- **探针后**：验收方分析能否锁定单一机制；能 → 按机制属慢/快走阶段 1a 或 1b 另行预注册；仍不能 → 停报 owner 作战略决策，不自动升级更多训练/扩种/云。
- **后果/边界**：本条为核可 + 有界修订，仍限本次探针，不构成后续训练窗概括授权。
- **SSOT 联动**：不改立论口径/安全线/对照定义 ⇒ `RESEARCH_POSITIONING.md` 无需改动；`PROJECT_PIPELINE.md §0.1` 与 `RESULT.md` 顶部执行单已同步。
- **相关**：ADR-141 / ADR-140 / ADR-139 / ADR-138 / ADR-137 / ADR-070 / `RESULT.md` 顶部 / `outputs/logs/review/t26_online_diag_prereg_20261225/`。

## ADR-143 研究路线与现行文档重定：多智能体强化学习方向固定、算法不限 MAPPO（2026-12-31）

- **状态**：决策；owner 明确“题目已经定下来了就是强化学习，并不一定选用 MAPPO，可以在强化学习框架内批判性推翻原有工作”，并要求“更新任务文档，RESULT.md里不需要维护日期，按照文档职责把其他立论或者研究路线相关文档同样更新，后续工作不希望被历史包袱影响”。
- **背景**：旧 MAPPO 双频、早停、价值分摊和弱化 BC 的重复微调未形成稳定学习增益；新物理版本 C 的第 15 集已落后自身 BC。历史路线与未关闭窗口的规则堆在现行文档中，容易把已关闭实验当约束。同时，强化学习作为研究方向不变，不能把旧实现失败外推为整个方向失败。
- **结论**：
  1. 研究方向固定为长大下坡重载列车编队多智能体强化学习；算法、动作空间、时间尺度、观测、协同机制与价值结构均可按证据重构，不限定 MAPPO。
  2. 当前只推进[中尾列联合动作交互实验](../reports/windows/stage1a_branches_20261227.md#中尾列联合动作交互实验)：在完整 BC 同一状态下比较单列与联合牵引请求，检验邻车动作是否改变本列动作排序。它筛选机制，不直接选定或启动新算法。
  3. 现行文档按职责更新：[RESULT](../RESULT.md) 只保留当前交接与本轮回执且不记日期；历史交接、旧研究定位、旧路线/实验分支分别归档到历史文件，不作授权或执行依据。立论、研究路线、专项、负责人计划和导航只反映当前任务与边界。
  4. 安全线、同一物理/协议、完整 BC 参照、逐对/缺测/安全代价报告、预注册和审批约束不变；不重开旧 MAPPO 调参、弱化 BC、早停/分母/快慢策略微调或阶段 1b。
- **后果与边界**：本决策不批准新仿真、训练、改动实现、扩种、上云或对外主张；联合动作实验运行需另批。历史证据、ADR 与原始归档只追加不覆盖，不据归档恢复已关闭任务。
- **SSOT 联动**：已覆盖式更新 [研究定位](../../RESEARCH_POSITIONING.md)、[研究路线](../reports/windows/project_research_20261227.md)、[实验专项](../reports/windows/stage1a_branches_20261227.md)、[负责人计划](../../PROJECT_PIPELINE.md)、[文档导航](../../README.md) 与 [交接单](../RESULT.md)；历史版本见各自归档入口。
- **相关**：ADR-122 / ADR-133 / ADR-138 / ADR-140 / ADR-142；Deep Coordination Graphs（Boehmer et al., ICML 2020）仅作后续方法候选文献，不是当前结论。

## ADR-144 深度协调图进入方法设计，原半幅实验停止（2027-01-01）

- **状态**：负责人同意按 P0–P4 调整计划。替代 ADR-143 结论第 2 条的任务顺序，保留强化学习方向、同源比较、安全和审批边界。
- **依据与取舍**：[半幅实验复核](../RESULT.md#当前接续中尾列联合动作交互实验)仅供探索。同一请求幅度在不同制动阶段对应不同的实际牵引和电制动冲量。旧接口两处未见整程排序翻转，不能据此排除新动作集上的协同，也不能证明 DCG 有效。继续筛旧动作不能直接回答新方法的边际贡献。
- **决策**：P0 一次性勘误，P1 同步开始深度协调图（DCG）完整设计。撤销将旧实验两处同列翻转作为设计或原型立项的必要条件。以同接口、同预算的无边价值模型检验相邻边贡献，以完整 BC 检验总体收益。允许出现无收益的结论。
- **边界**：P2 最小原型、P3 学习与安全验证、P4 多种子与正式对照列入计划，分别审查和批准。本次仅推进离线勘误与设计；未授权改码、仿真、训练、改变操纵权限、扩种、上云或发布主张。旧实验的合规裁决不变。
- [x] **联动**：[研究定位](../../RESEARCH_POSITIONING.md)、[研究路线](../../reports/windows/project_research_20261227.md)、[负责人计划](../../PROJECT_PIPELINE.md)、[执行专项](../../reports/windows/stage1a_branches_20261227.md)与[交接单](../RESULT.md)同步。

## ADR-145 DCG 本地验证授权与 P4 进入条件（2027-01-01）

- **授权**：负责人在 V2 验收后指示“继续工作，批准你的一切请求，继续调用Opencode CLI完成P4”。按已提交的 [P3 V2](../../reports/windows/p3_preregistration_20270101.md) §2.5 C1–C15 推荐 A 执行，冻结原文 SHA-256 `44637b3e3562bcf809812de609027280f91eb4464d702e6da8fdf2880f1fe372`，文内待批标记保留为送审历史。允许隔离实现、预检、探针及通过前置检查后的本地训练评估。此授权覆盖 ADR-144 的阶段审批要求，保留阶段次序和验收条件。
- **依据与代价**：复读文献汇总 §13.3，采用同任务算法消融，三列物理编组保持完整。完整 BC 检验含节拍差的总体收益，独立同信息无边及容量臂检验交互和容量解释。每臂八集只是早期筛查，首点可能更新不足。三臂连同探针、诊断和必要的一次 BC 补评合计最多 1,701,000 步，新增产物上限 40 GB。冻结物理取已核验隔离版；安全硬线不变。阈值授权不等于已有文献实证。
- **启动检查**：G2 已记录。G1 第 1–3 项按本决策、Boehmer 等的 DCG 机制与三臂从头训练设计核定；第 4–6 项须验启动脚本、塌缩保护和独立监护实物，G3 须取得探针回执。未通过禁止开训。任一物理硬停或数据链失效按 V2 停止。
- **P4**：允许并行准备方案和离线工具；只有 P3 同时支持总体收益与协同贡献，且证据、预算和安全均合格，才能按审查冻结的协议扩种和消融。重复性过门才进入标准 MPC 与 Standard MAPPO 正式对照。缺证、无收益或不稳定即停止对应推进。无云费用、生产合并或发布授权。

## ADR-146 DCG 受限探索：本地验证至开训前（2027-01-01）

- **授权**：负责人选择“批准至可训练（推荐）”。ADR-145 硬停窗口保持关闭。独立审查、预注册通过后，新标签隔离实现及本地验证，至正式开训前止。禁止继承旧权重、回放、优化器或运行状态；无正式训练、未训练整程诊断、P4、云资源或生产改动授权。
- **变更与依据**：三学习臂统一限制跨档，保留回退。遇紧急制动、部分车辆空气制动激活或最近一秒车钩断面力绝对峰值达到 800 kN，撤销本列学习器额外请求至窗末。保留规则控制、ATP/ETCS 优先级及步后 1500 kN 硬线。依据 [Ma 等原文](../../papers/03_formation/Ma2025_MADDPG_HeavyHaulGroup_fulltext.txt#L565) 的动作范围与掩码思想；该文针对速度和间距。800 kN 取现有控制器 0.8 倍普通阈值的起点，经负责人批准用于探索限制。撤销可能引起出力变化、削弱协同机会，安全性未证。旧探针首次更新前硬停，直接原因不明。
- **预算与停止**：本地固定注入及三臂短闭环合计 ≤75,000 原始步，每臂 ≤25,000 步，短闭环每臂 ≤12 分钟；独立更新探针 ≤150,000 步；必要的同机完整 BC 补评一次 ≤45,000 步。合计 ≤270,000 步、新增产物 ≤40 GB，预计 1–3 小时。预检、明确的启动依据、独立监护和权威元数据逐阶段验收。任何硬停立即关闭，保留触发步及各槽部分窗，不重试。更新探针仅验收 2,000 条接收、1,000 次更新和一次同步。新窗口正式训练需另批。

## ADR-147 DCG 受限探索协议冻结与裁决（2027-01-01）

- **冻结**：`docs/reports/windows/dcg_safe_preregistration_20270101.md`（SHA-256 `12b3ec45e1fe9691faaa558ea631f75decb1f7554f01e2588ab9d0fe0d4318e7`）与审查包 `outputs/logs/review/dcg_safe_review02/design_delta.json`（`67c37e1f7d77cb430d0ff2f7b1ce6712ff9a84f63c547a139ca611f82cb91e72`）冻结。最终独立审查提出的两项范围/表述已修正：本轮仅验证 DCG 更新链，NoEdge 与容量臂仅前向活性；本窗口 BC 补评以 31500 步为入口并与完程门一致，不续跑 45000。唯一一次 BC 补评计入本轮 270000 步和 40 GB 上限内。
- **保留限制**：旧主判据的时间平均官方误差与速度/周期差异混淆，本轮不作学习收益或控制目标主张；正式训练及任何对外比较前须另行审查，不在本窗口擅改原判据。风险遥测异常的停止码/半径、BC 可比字段与学习臂 N/A 拆分、预算与正向放行 S9 以冻结审查包为准。
- **边界**：本轮正向放行仅说明 DCG 接口/更新链和三臂前向活性可进入另行批准的正式训练；正式训练、四点快评、未训练整程诊断、P4 与云资源仍不在授权内。所有真实探针完成后仍须按 S9 逐项验收，任一 `STOP_*` 即关闭，不补跑。

## ADR-148 受限探索第一轮窗口 NO-GO 与第二轮修复（2027-01-01）

- **第一轮关闭**：`safe_pre01` 预检通过；`safe_inj01` 固定注入在第 15 个原始步因合法 `AirBrakeNotch.MIN` 不在白名单被适配器记为 `STOP_INTERFACE/risk_telemetry_invalid`，无物理越线。按 S9 第一轮窗口 NO-GO 并关闭，现场只读保留。
- **修复与续行**：仅将 `MIN` 加入合法档位白名单，复制为 `dcg_safe_impl02` 并重新冻结候选清单；物理、安全层、动作/奖励/掩码/撤销/随机流/停止线与 S1–S9 全部不变。负责人已授权持续推进至可训练；第二轮使用全新标签与独立 closer，已消耗 15 步计入总预算，剩余可用总量 ≤269,985 步、新增产物 ≤40 GB。第一轮失败窗口不重试；第二轮任一 `STOP_*` 仍立即关闭 NO-GO。

## ADR-149 受限探索真实预热探针 STOP_SAFETY：本轮关闭（2027-01-01）

- **事实**：第四轮窗口 `safe4_*` 预检、固定注入（43 步）与三臂短闭环（各 300 步、零更新）通过；`safe4_warm01` 在槽 0 中列 B step 25006（累计原始步 25,007）断面力 1504.13 kN 超过 1500 kN 硬线，触发 `STOP_SAFETY/peak_coupler_exceeded`，触发窗口请求及有效动作均为 `[2,2,2]`，B/C 已为 109 辆车紧急制动；探针接收 914 纯窗、拒收 86 混合窗（8.6%）、更新 0、同步 0。现场触发步与两槽部分窗已落盘，独立收账已注销并核验关闭。
- **裁决**：按冻结 S9 判定第四轮窗口 NO-GO 并关闭。累计消耗 51,095 原始步，剩余预算不继续使用；不运行 BC 补评，不重跑或续训。当前“仅约束残差请求、保留紧急制动与执行层优先级”的设计不能防止紧急制动传播期间的 1500 kN 越线；继续同设计无依据。
- **下一步边界**：任何新设计（更早的状态风险、探索动作集调整或执行层/安全机制修改）必须单独预注册、独立审查并获 owner 新批准，不得在已关闭窗口内自动续跑；P4、正式训练与云资源仍不在授权内。

## ADR-150 零残差基线整程诊断新窗口（2027-01-01）

- **复核勘误（以下原记录保留，以本条为准）**：冻结协议上限为 630 窗，实跑 547 个完整窗加 40 步末窗。预热与零残差结果不同，不能据此确定紧急制动传播是越线原因。ADR-149 所述保护介入与峰值上升也仅为时序关联。已关闭预算不结转。

- **结果（2027-01-01）**：`base_run01` 单轨迹 `a=[2,2,2]` 诊断在 27,390 个原始步到达终点（49600.48 m），峰值 **1236.81 kN**、速度带率 1.0、零穿透、最小净空 113.02 m、548 个完整窗口审计齐全，`status OK`。该结果只说明本 reset seed/固定起点/冻结物理下的零残差基线可守住 1500 kN，不证明其他种子/工况安全。
- **对比**：第四轮预热 B 列在探索后第 25,007 步峰值 1504.13 kN；同种子零残差基线安全，说明越线来自探索引入的状态变化与随后的紧急制动传播，不是基线本身必然越线。下一步须依据两条轨迹离线设计更早的状态风险/动作限制并独立审查；不直接重跑预热。

- **授权与目的**：负责人选择“批准零残差基线诊断（推荐）”。在全新窗口、单一隔离轨迹上验证不学习、不探索、三列每个 5 s 宏窗固定 a=2（零残差/保留基线）时，冻结物理/控制器/ETCS 是否仍会越过 1500 kN；仅作诊断，不更新、不加载权重、不产生学习或协同结论。
- **冻结协议**：`docs/reports/windows/dcg_safe_baseline_prereg_20270101.md`（SHA-256 `bff6e03b2c675d1c6fcb6d5b351fc13ca73f3577937bcf794d7a680c88cc233f`）。条件：隔离 `dcg_safe_impl02`（候选不变）、dcg train 模式、同第四轮预热槽0 ep0 的独立 reset seed、初速 60 km/h、起点 4300 m、最多 63 个宏窗/31,500 原始步；独立 closer/guard 新标签；逐原始步审计与触发步保存；越线立即 `STOP_SAFETY` 关闭且不重跑。新增产物 ≤10 GB，预计约 30–45 min；与原四轮已耗 51,095 步合计仍不超过 270,000 步上限。正式训练、学习更新、未训练诊断、P4 与云资源不在授权内。

## ADR-151 保留 DCG，先核查示范兼容性与可执行的联合动作（2027-01-01）

- **授权**：负责人批准沿用 DCG，按示范初始化、动作执行能力、受约束探索、学习验证、协同消融的顺序推进，具体任务交 DeepSeek，验收方独立复核。沿用本地隔离、正式开训前停止、不上云的边界。旧任务名与旧预算不复用。
- **取舍**：前两次探索均在更新前停止，尚无学习失败证据。保留链式图、三臂对照、完整 BC、物理与安全权限。优先复用已有轨迹；先验证动作、时间尺度、状态、奖励和终止能否逐项对应。缺任一证据均不入池，不把连续动作取整、窗内平均或重复零动作当作协同示范。
- **执行**：先做离线统计与合成检查。示范不兼容时保留完整 BC 为独立参照，考察在原生 DCG 接口采集零残差及单列、相邻双列配对样本的可行性。以相同决策前历史筛选，不用后续峰值或收益选点。合法动作、实际出力和因果收益分别核验。若动作被覆盖、支持不足或无法保留安全证据，停止升级并记录原因。
- **边界**：本条不作为运行凭证。任何新真实窗口先独立预注册、审查并落实预算、硬停与监护；不放宽 1500 kN 硬线，不恢复旧窗、生产合并、正式训练或对外主张。
