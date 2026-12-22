***

title: 重大决策记录（ADR）
date: 2026-09-01
status: active
owner: Owner
------------

# 重大决策记录（Architecture Decision Records）

> **为什么**：固定"为什么这么做、考虑过哪些选项、选谁、代价是什么"，防 AI/人几个月后无法还原决策上下文。
> append-only：废弃决策标 `superseded` 加新条目，**不篡改已写入旧决策**。

## ADR 模板

```
## ADR-编号 决策标题 - 日期
- 状态：决策 / 实施 / 修订 / superseded
- 背景（动机、约束）/ 选项与权衡 / 结论（选 X，理由）/ 后果（验证结果、新约束）/ 相关（PIPELINE / 诊断 / LEARNINGS 链接）
- **SSOT 联动（必查）**：若本决策改变立论口径 → 落 ADR 当次同步核对/覆盖 `docs/RESEARCH_POSITIONING.md` 对应节（先例：ADR-022 覆盖 §1.6 基线表述），并在「相关」写明；改完在本文件核对清单打钩即视为联动完成
```

## 已补录的历史决策（ADR-002 \~ ADR-007）

> 2026-09-01 从各诊断/验证章节提炼补录 ADR-002~007（限速区间\[40,80] / 加速度动作空间 / 分层架构重构 / 方案A回退+废弃APF / 公平DQN / 简化MPC双策略）；其余较细决策仍散落在 `VALIDATION_BASELINE.md` / `DIAGNOSTICS.md` / `VERIFICATION_LOGS.md` 各小节（留痕来源）。

***

## ADR-008 引入 ARIS 跨模型审阅通道（Auto-claude-code-research-in-sleep）- 2026-09-02

- 状态：实施
- 背景：论文重构期需**独立第二模型**对抗性审单模型自审盲区偏袒；scholar-search MCP 仅能检索、不能裁决型评审。
- 选项与权衡：
  - A. 复制 ARIS skills 进项目 `.trae/skills/`：污染项目、升级难同步
  - B. `@` 引用 ARIS 仓库（不复制），MCP 配 `llm-chat` 接 OpenAI 兼容端点（TRAE 无 codex MCP；Minimal 依赖仅 httpx，`D:\Anaconda\python.exe`），reviewer=OpenRouter `minimax/minimax-m3:free`（与 executor deepseek 跨族）→ 选用
- 结论：选 B。跨族对抗评审（`family_relation=different`）对 [ITSC_PAPER.md](traffic_rl_project/docs/ITSC_PAPER.md) 独立戳中 3 条硬伤（title-内层失配 / fair-MPC strawman / 证据薄）。
- 后果：
  - 集成遇 TRAE 密钥遮罩坑（`sk-...` env 被替换成 `\u2026`），已用 `LLM_CRED_FILE`<本地 key 文件路径>绕开（[server.py L52-72](Auto-claude-code-research-in-sleep/mcp-servers/llm-chat/server.py#L52-L72)）
  - 评审结论反哺论文：标题改 "Hierarchical Hybrid MARL"、补 "MPC+规则内层" 公平基线、20km/5 列结果补全指标升独立小节
  - 新依赖约束：OpenRouter 公端点 `independence_verified=unverified`；更严格独立需私有部署 ump/challenge 端点
- 相关：`docs/logs/diagnostics/DIAGNOSTICS_2026-09.md`（诊断-2026-09-02-ARIS 试点）；`docs/docs/logs/progress/PROGRESS_2026-09.md` ARIS 条目；ARIS 仓库 `docs/TRAE_ARIS_RUNBOOK_CN.md`

## 条目区

## ADR-001 文档规范化治理（Docs-as-Code） - 2026-09-01

- 状态：实施
- 背景：`VALIDATION_BASELINE.md` 膨胀至 177KB（验证基准+诊断+踩坑混装）；根目录残留临时脚本；文档无规范模板、无统一导航；阶段一/ITSC 衍生版职责不清。
- 选项与权衡：
  - A. 物理切碎重排所有大文件 → 打断历史链接、可发现性丢失，信息"在但找不到"，违背"信息不丢"
  - B. 治理层 + 导航 + front-matter + 归档标记 + 承接文件（选用）→ 历史原样保留，新增走规范，链接不断
- 结论：选 B。**信息安全的判据是"可发现性 + 可复现"**，不是"物理落到哪个文件"。
- 后果：
  - 新建 `docs/rules/`（规范+3 模板+checklist）、`docs/records/DIAGNOSTICS.md+DECISIONS.md`、`docs/logs/README.md`、`docs/README.md`（导航地图）
  - 根目录临时脚本移 `docs/archive/scripts/`（原文保留），`server_editable.py` → `tools/`
  - 阶段一与 ITSC 衍生版标 `status: archived`（不移路径，防碎链）
  - `VALIDATION_BASELINE.md` 顶部加导航头 + 承接说明，正文不删
- 相关：`docs/rules/TEMPLATE_*.md`、`docs/README.md`；工作日志 `.codebuddy/memory/2026-09-01.md`

## ADR-002 限速区间 \[45,65] → \[40,80] - 2026-08-17

- 状态：实施
- 背景：用户质疑限速区间不能仅凭 1-2 篇论文取；需核对研究对象/研究问题/行业标准。
- 选项与权衡：
  - \[45,65]（樊运新3万吨参数）：吨位与对象（1万吨朔黄线）不一致，物理不可行（已验证车钩力超限540次/掉速）
  - \[40,80]（Zhang2024 + 行业规则 + 《重载铁路设计规范》）：上限80=朔黄线实际线路限速；下限40=2万吨最小缓解速度
- 结论：改 \[40,80]。依据：线路/行业标准与研究对象一致 + 物理验证（第1层成功，车钩力150kN/速度71km/h）。
- 后果：`train_fleet_env.py` v_max 65→80、v_min 45→40；82 测试过。
- 相关：`docs/logs/verification/VERIFICATION_LOGS_V5.md`（V5.24）

## ADR-003 动作空间：目标速度 → 目标加速度 - 2026-08-15

- 状态：实施（后被 ADR-004 分层架构取代第1层策略，但"控加速度能学"原则保留）
- 背景：列间 RL 用"目标速度"动作，但长大下坡物理极限(16.7m/s)低于目标(20m/s)→动作饱和、Reward 无区分度→策略不学习（KL早停=0、best 不更新）。
- 选项与权衡：
  - 目标速度：动作被物理锁死，RL 学无可学（诊断：动作+1/+0 60步奖励与末速完全相同）
  - 目标加速度：直接影响物理，有真实学习区分度（对齐 Zhang2021/Hua2024）
- 结论：改用目标加速度 `a∈[-max_accel,max_accel]`（方案B）。Reward 单调改善40%（-885→-546），列间 MARL 首次真正学习协同制动。
- 代价：加速度更激进致 peakCoupler 偶尔超 1000kN（viol~1）。
- 相关：`docs/logs/verification/VERIFICATION_LOGS_V5.md`（V5.10）

## ADR-004 最终架构：放弃"RL 学单列循环制动"→ 分层（第1层规则 + 第2层 RL 阈值协同）- 2026-08-22

- 状态：实施（论文核心结构）
- 背景：RL 学单列循环制动结构性失败（缓解波长时延6s→PPO信用分配失效 + 车钩力多体耦合→探索即爆炸）。论文/行业标准均用规则循环制动。
- 选项与权衡：
  - RL 学单列循环制动：失败（时长/信用分配+碰撞）
  - 分层：第1层规则循环制动（领域最优 523kN）+ 第2层 RL 只做阈值协同（v_max_adj/v_min_adj ±5km/h，不动 throttle）
- 结论：分层重构（`HierarchicalController`）。协同增量 M1(+33494) vs M3(-76548) = **+110042**；M1 追尾0/车钩力864kN/间距182m 全健康，M3 追尾392。
- 后果：成为论文核心创新点；83 测试过。
- 相关：`docs/logs/diagnostics/DIAGNOSTICS_2026-08.md`（诊断-2026-08-22 最终战略分层重构）

## ADR-005 方案A 人为坡段错开 → 回退；废弃 APF 势场控制器 - 2026-08-20

- 状态：已回退
- 背景：方案A（`start_offset_m` 中段起步 + `spacing_m` 静态坡段错开）制造人为相位差，偏离"各列同坡段起步、随间距自然产生动态相位差"方针；前列/后列缓解不同步→车钩力持续超限(1218-1226kN)+M1 不收敛。
- 选项与权衡：
  - 引入 Zhang2021/Guo2025 APF 势场控制器：生搬硬套（对方=地铁平直/单质点/忽略车钩力/无坡度，可自由±加速；长大下坡向下可制动、向上无牵引）
  - 移除人为错开，恢复普通场景（各列同坡段起步）
- 结论：废弃 APF，回退移除 `start_offset_m`/`spacing_m`。正确分层 = 列间 RL 宏观协同 + 列内规则循环制动 + 车钩力安全层。35 测试过，无回归。
- 相关：`docs/logs/diagnostics/DIAGNOSTICS_2026-08.md`（诊断-2026-08-20 E25 方案A / 回退方案A）

## ADR-006 引入公平 DQN baseline（M-DQN-fair）消解审稿质疑 - 2026-08-23

- 状态：实施
- 背景：主结果用朴素 M-DQN（Zhang2024 式：学单列循环制动、无安全层、无协同）对标，审稿人可质疑"DQN 输是因为没协同/没安全层而非 DQN 不如 MAPPO"。
- 选项与权衡：
  - 保持朴素 DQN：公平性不足，结论易被击穿
  - 补同架构公平 DQN：第1层规则循环制动 + 车钩力安全层（与 M1/M3/M4 完全相同），第2层换每列独立 DQN 输出离散 coor_adj（同 obs/reward，完全同架构）
- 结论：引入 M-DQN-fair。完整评估仍追尾229步(固定65)/89.2±109.4(随机化)，与 M3 相当、远不如 M1(MAPPO, 0追尾)；车钩力守住900kN（证明安全层生效，排除干扰）。
- 相关：`docs/logs/diagnostics/DIAGNOSTICS_2026-08.md`（诊断-2026-08-23 公平DQN baseline）

## ADR-007 简化 MPC baseline 双策略（Yang2025 参考线 + 公平 DQN 主基线）- 2026-08-23

- 状态：实施
- 背景：需对标 MPC 范式，但完整多质点 QP MPC 复现代价高。
- 选项与权衡：
  - 用简化 MPC 作严格公平对比：预测模型粗糙+无车钩力约束编码，不公平
  - 双策略：主 baseline 用公平 DQN（干净）；Yang2025 作文献参考线引用其单列 MPC 数据；说明"完整 MPC 复现为未来工作"
- 结论：采用双策略。诚实呈现简化 MPC 在多列协同的固有挑战（需精确车钩力预测模型），但不冒充公平对比。
- 相关：`docs/logs/diagnostics/DIAGNOSTICS_2026-08.md`（诊断-2026-08-23 简化 MPC 协同 baseline）

## ADR-009 智能体分解重构：多机车分布式动力 × 电空双制动分工（融合） - 2026-09-02

- 状态：决策（方向已定，待仿真器改动方收尾后实施）
- 背景：导师批评"3 列 1+0 群组叫多智能体不合适"——1+0 每列仅 1 台动力源，"列车当智能体"本质是 3 条曲线宏观优化，'多智能体' 名不符实（宋宗莹2026 同风险）。需重构智能体分解，锚定在**物理独立动力源**上。
- 选项与权衡：
  - A. 1+0→1+1/多机车分布式动力：多台物理动力源牵引/电制动/缓解错峰分配=真多智能体（Tang2020/姚小沛2013/赵紫宁2022/樊运新2024）。优点：物理锚定扎实；代价：改编组+多机车协同训练。
  - B. 电制动/空气制动分离为双智能体：同一列内 ED(连续)/AB(离散) 分工决策（Yu2022，电空联合制动，Actuators 11(6)145）。优点：列内即多智能体、不依赖多车；风险：需论证为何不单策略多输出头。
  - C. A×B 融合（选用）：多机车作"体"、每机车同时决策电/空制动→列内真多智能体分工，与既有分层兼容。最扎实；代价最大，需彻底重构编组+环境+训练。
  - D. 先不做仅立论：工作量最小，但无法回应导师批评、无法产出新结果。
- 结论：选 C（融合）。渐进式：立论（本文档+RESEARCH_POSITIONING 1.3.1）→ 仿真器稳定后编组改造 → 短训冒烟 → 全量训练。
- 可行性（2026-09-02 确认）：`TrainConsist.vehicles` 按序 + `locomotive_indices` + `LocomotiveParams` → 多机车原生支持；ED/AB 已分离 + `ab_sources` 多源。改动面集中于 `train_env.py` 编组 + 动作空间，不涉积分核心。
- 代价/风险：动作空间维度上升（每机车独立电/空决策）→ 样本复杂度上升、训练更久；需论证"多机车+电空分离"相比"单机+单控"的**增量收益**才能立住（预期：错峰缓解降车钩力）。
- 暂缓原因：`train_env.py`/`train.py`/`coupler.py`/`tractive.py` 为他人改仿真的未提交（M）状态，不冲突不改造。
- 相关：`docs/RESEARCH_POSITIONING.md`（1.3.1 立论）；`docs/PROJECT_PIPELINE.md`（立项）；`docs/logs/diagnostics/`

## ADR-009.1 阶段方案修订：空电分工（B）先行、多机车（A）后叠 - 2026-09-03

- 状态：决策（修订 ADR-009 实施路径，聚焦"空气制动难优化如何解决"）
- 背景：①导师提醒"空气制动很难优化"；②用户确认先解决"空气制动难优化"技术问题，搁置论文措辞；③emergence 实验证伪"标准 RL 学精细错峰时序"（共享策略收敛对称解）；④A×B 全自由度融合训练风险高。
- 结论：**C（融合）降级为最终目标；本阶段先做 B（空电分工），且先单列 1 机车（不绑多机车）；A（多机车=智能体）后叠**。理由：解决"空气制动难优化"不需要多机车，单列即可更快验证；多机车是"多智能体锚定"的独立目标，可解耦后置。
- **空电分工技术方案（4 层）**：
  1. **规则化档位**：AB 档位由规则循环制动触发（超上限→SERVICE、低于下限→缓解、紧急→EMERGENCY），不进连续优化（第 1 层已做）。
  2. **ED 优先 + AB 兜底**：ED 连续（即时、无波速、功率+粘着约束）承担主制动；AB 仅当 ED 不足（需求减速度 > ED 上限）或失效时按规则档位补位——把难优化的 AB 使用量压到最小。
  3. **AB 状态作观测**：暴露 `train.py` 的 `_air_brake_releasing`（缓解剩余）、`_brake_segment`（段序号）、充风状态进 obs，让策略"感知"AB 动态而非"预测"它。
  4. **RL 只学宏观分配**：RL 学"当前用多少 ED / 是否触发 AB / 协同偏移"，不学 AB 连续档位（若未来要学，用离散动作空间匹配 AB 离散性）。
- 验证前提：验证"多次循环制动下空电分工有效性"需足够循环制动次数 → **评估时域须升级为完整 23.8km**（当前 3000 步只覆盖 ~5km，见 WP2）。
- 门控：环境冒烟 → 短训验证"ED 优先、不足转 AB"分配可学 → 通过才全量训练；失败止损并记录（DIAGNOSTICS）。
- 相关：`docs/logs/diagnostics/DIAGNOSTICS_2026-09.md`（emergence 证伪 / MPC 缩放）；`.trae/documents/plan_2026-09-03_空气制动难优化解决-空电分工.md`

## ADR-010 主轴回调：多列 platoon + 车钩力为底线，ED/AB 分工与 1+1 降级为增强；MPC 对比采用 Regime A/B - 2026-09-05

- 状态：决策
- 背景：消融（`mask_lever`）证明单列 1+1 下"ED 够用、多源 AB 低冲动"→ 单杠杆可刷标量分，AB+ED 分工"意义不大"（ED 杠杆=车钩力安全、AB 杠杆=吞吐；AB-only 在标量 reward 反超双杠杆）。若把 1+1 电空分工当论文主线，消融会尴尬、立论不成立。
- 选项与权衡：
  - A. 继续以"单列 1+1 电空分工"为主线，强化吞吐/冲量奖励（②）：改动小，但抽象向上游仍是"分工必要性"被消融拷问。
  - B. **回调主轴（选用）**：以**多列 platoon + 队内车钩力≤1000kN + 安全列距**为不可逾越底线；ED/AB 分工、1+1 为**锦上添花/增强**，不当论文主线。MARL 的卖点 = 多列下"不协同则失步/追尾、车钩力越限"，协同 + 车钩异构鲁棒是真正价值。对比 MPC 采用 Regime A/B（见下）。
- 结论：选 B。核心立论放在**多列 + 车钩力 + 列距**交汇处；ED/AB 分工保留为真物理杠杆（增强），不再单独立论。
- **MPC 对比 Regime A/B（配套规范）**【整体 SUPERSEDED 2026-10-16，ADR-037：Regime A 协议废止，当前口径见 ADR-037；以下原文仅作历史】：MPC 预测模型是通用物理、坡度只是输入馈给，**不按坡道换 MPC 模型**。分两 regime——A（每线重喂正确 `grade_at`，公平标定，用于 main/E1 滚动窗/E3 模型精度）；B（不重辨识、专演"不泛化"，**必须声明 no-re-identification**，只用于 E4 跨线/E4-H 车钩异构）。论文 Protocol 逐实验标 A/B，否则视为对比失公允。
- **异构性泛化（E4-H）**：每个车钩/每列车物理参数不同（实例异构 ≠ 数学离散）；当前 `train.py` 用单套共用 `CouplerParams`（齐次），须改逐车钩/逐列车独立参数 + 分布抽样 + held-out 评估（`--hetero`，默认齐次零回归）作为泛化卖点；对位 MPC 锁单套参数 → 偏差下越限。
- 后果：
  - 论文/实验以多列 platoon（3×1+1=6 智能体）为主线，21/35km 剖面 + 车钩异构演变 E1–E4-H 实验矩阵（详见计划：`.trae/documents/plan_2026-09-05_多列platoon重构与MPC对比异质泛化.md`）。
  - ED/AB 分工 + `mask_lever` 消融结论保留为"增强层证据"，不承担主线叙事。
- 相关：`docs/research/RESEARCH_POSITIONING.md`（SSOT：主轴与底线 / MPC Regime A/B / 车钩异构）；ADR-009 / 009.1（机制决策，地位降级为增强）；根 `AGENTS.md`「规范性问题」

## ADR-011 车钩缓冲器统一回 MT-2（移除机车 QKX100 弹性胶泥分区）- 2026-09-07

- 状态：决策（已完成实施）
- 背景：R0 建模（2026-09-06）为机车引入 QKX100 弹性胶泥缓冲器分区（月牙形两段刚度 + 胶泥幂律阻尼 C|v|^n + F_d + f），与货车 MT-2 摩擦式并置。问题：① 成熟论文主流是"分车型归一对"（同一编组常用单一缓冲器类型，如 MT-2 + 个体差异），机车叠 QKX100 属简化研究域里少见的双类型并置；② QKX100 的 C/n/F_d/f/k1/k2 为形状标定值（文献未给正文拟合常数），5 个无独立敏感性扫描的标定参数会被审稿人质疑边界与诚实性；③ 车钩异构（E4-H）卖点本就走"逐车钩物理参数抽样"，统一回 MT-2 后仍保留个体差异空间。
- 选项与权衡：
  - A. **统一回 MT-2（选用）**：全列（含机车-货车连挂钩）均用 MT-2 摩擦式（Stribeck 750/500 kN、v_er=0.2、2270 kN 饱和），彻底移除 QKX100。贴合成熟论文范式、消除 5 个无解析值标定参数、降低可投性风险；代价是放弃对机车胶泥缓冲器特性的显式刻画（对 1 万吨单机牵引编组的车钩力主轴影响有限）。
  - B. 保留双类型并置：保留更多物理细节，但引入难以诚实标定的参数、偏离主流范式，被审稿拷问风险高。
- 结论：选 A，统一回 MT-2。这是对 R0（2026-09-06）车钩地基改进的**收口简化**：保留 R0 的 Stribeck 摩擦、卸载刚度复核（MT-2=1.0）、循环段间衰减、两段式缓解排气等有效物理，仅移除机车胶泥分区。
- 后果：
  - 代码层：`params.py`（移除 buffer_type/k2_nm/knee_x_m/viscous_c/viscous_n_exp/static_damp_n 与 qkx100_params）、`coupler.py`、`train.py`（齐次默认全列 MT-2，含机车-货车连挂钩）已同步清理；训练/绘图 metadata physics 串更新。
  - 测试层：删除 QKX100 相关测试，派发断言改为"全列统一 MT-2（2270 kN）"。
  - 文档层：`VALIDATION_BASELINE.md` 对 R0 之 C（QKX100）小节打 superseded 标注；本 ADR 为该决策的出处。
  - 历史产物：R0 后（2026-09-06）产出的含 QKX100 分区的结果（若存在）须附建模版本声明，不得与统一后直接混比。
- 相关：R0 建模（`docs/VALIDATION_BASELINE.md`「地基级建模体检 R0」）；ADR-010（车钩异构泛化 E4-H，个体差异空间保留）

## ADR-012 主轴收敛为「列车编队 + 两层融合 MARL（T-MARL）」；单列车 decompose 降级为列内层机制 - 2026-09-08

- 状态：决策（已立项实施）
- 背景：规划文档一度把**单列车 decompose 换架构**当成主线，与项目主轴（**列车编队 + 多智能体强化学习**）冲突（用户明确纠正：主战场是重载列车群组协同控制，t-marl 两层融合才是正题，我完全没提过单列车作为主轴）。同时历史代号（M1/M2/M3）含义歧义（M2=车钩力擦除已被移除并并入安全层消融），必须换成语义代号，统一全项目口径。
- 主轴定义（T-MARL，两层融合）：
  - **编队层（列车级）**：多列 MARL 协同，每列万吨级列车=智能体，保持安全列距 → 生成宏观驾驶曲线。编队层**已历史跑通**（2026-08 协同增量 +110042、10 seed 稳定），但属 R0 旧物理、checkpoint 空 → **真实缺口 = MT-2 统一物理重跑/重评**（不是"从未跑通"）。
  - **列内层（机车级）**：列内多机车分布式动力，每机车=智能体，ED（连续）/AB（离散档位）分工（详见 ADR-009/009.1 机制）。
  - **单列车 1+0 独立分解 = 方向性偏差**，从主战场移除，降级为"列内层机制"的实验记录，不承担论文主线证据链。
- 语义代号统一（SSOT，全项目文档/沟通用）：
  - **D-RL**：分布式动力 + MAPPO 决策；**D-Rule**：分布式动力 + 规则控制；**S-Loco**：单机车规则基线（纯规则 0 训练，仅 MT-2 重评，作架构增量锚点 M0 vs single=+74%）。
  - **M-MARL**（编队协同，旧 M1）、**No-C**（无协同，旧 M3）、车钩力擦除消融（旧 M2，已并入安全层消融）、**ED-only/AB-only**（杠杆隔离消融）、**1+0 MAPPO**（mt2_l1，非主证据链，不引用）。
  - **M1/M2/M3 数字代号全部废止**，文档/实验/沟通一律语义代号。
- 选项与权衡：A. 维持单列车 decompose 主线（能快速产出单列结果，但与"群组协同"研究定位相悖、无法回应导师"多智能体名不符实"批评）；B. **回调两层融合主轴（选用）**（对齐 AGENTS.md / RESEARCH_POSITIONING 既有定位，编队层历史资产可复用，单列车仅留机制证据）。
- 结论：选 B。两大可复现落地（本文档为出处）：
  1. **文档对齐**：`RESEARCH_POSITIONING.md` 加主轴共识 banner、`ITSC_PAPER.md` 加定位偏差声明（单列车降级）、`PROJECT_PIPELINE.md` 加代号图例（M1/M3/M2 → M-MARL/No-C/车钩力擦除消融，历史章节按图例读、不批量改写）、`DECISIONS.md` 本 ADR 立项。
  2. **结果可复现**：`src/metadata.py` 新增 `simulator_model` 型号串（NeTrainSim-multibody|coupler=MT-2|braking=ED+AB-relief-wave + simcase/编组/坡度/cyclic_degrade）；`train_runner/train_fleet/train_cyclic_braking` 经 `extra` 落超参；`evaluate_decompose/evaluate_l1_long/evaluate_l1_rule_baseline` 评估结果 JSON 内嵌 metadata（git_commit/physics_version/simulator_model/全物理配置/seed/checkpoint），按时间戳归档不覆盖旧文件。凡是产出论文数据的脚本都必须走该机制，实验数值以 metadata.json 为准。
- 后果：① 训练/评估脚本统一仿真实型号 + 超参可复现（已完成并 smoke 验证，见 ADR-011 后 metadata 机制）；② 后续新增实验线一律语义代号 + 走 `metadata`；③ 编队层 MT-2 重跑为当前真实执行起点（空 checkpoint 补齐）。
- 相关：ADR-010（主轴回调多列 platoon + 车钩力底线）；ADR-009/009.1（列内层分布式动力 × 电空分工机制）；`docs/RESEARCH_POSITIONING.md` / `docs/ITSC_PAPER.md` / `docs/PROJECT_PIPELINE.md`；根 `AGENTS.md`「阶段二研究定位 / 规范性问题」

> **修订（2026-09-08，ADR-013）**：ADR-012 将主线表述为"编队层 RL + 列内层 RL **两层叠加**（T-MARL）"——该"两套 RL 层叠加"框架被 ADR-013 废止/修订（编队=唯一目的、单套 formation-aware RL=唯一手段）。本 ADR 其余内容（语义代号统一 SSOT、metadata 可复现机制）延续有效。

## ADR-013 主线回归「编队=最终目的，MARL=手段」；仅保留单套 formation-aware RL（机车级 ED/AB），废止"两层 RL 叠加" - 2026-09-08

- 状态：决策（立项实施）
- 背景：ADR-012 把主线表述为"两层融合 MARL（T-MARL）= 编队层 RL（列车级）+ 列内层 RL（机车级）叠加"，导致**两套 RL 长期并存**（`platoon_mappo` 编队层阈值 RL + `decompose_loco_ed_ab` 机车级 ED/AB RL），规范与代码互相矛盾：主线表述把两个 RL 层当"要叠加融合"的目标（**主动制造**两套并存）；同时 `decompose_loco_ed_ab.yaml` 为 `num_trains:1` 单列车、无编队上下文，文档却已判其为"方向性偏差"→ 代码与文档不同步。用户明确纠偏：**论文主线是"编队"（多列重载列车群组协同控制），多智能体只是实现编队的手段**；长期把"多智能体"当目的、或同时保留两套 RL，是方向性错误。
- 选项与权衡：
  - A. 保留"编队层 RL + 列内层 RL 两层叠加"：两个 RL 权威点抢同一批牵引/制动执行器 → 信用分配模糊、编队失稳（已观测列间串级震荡），且论文讲不清"智能体到底是谁"。
  - B. **编队=唯一目的，单套 formation-aware RL=唯一手段（选用）**：目的 = 多列编队在长大下坡保持安全列距 + 速度带一致 + 车钩力 ≤1000kN；手段 = 机车级 ED/AB 分工（每机车=agent，ED 连续 / AB 离散档位），但 RL 以**编队为上下文**（每机车 obs 含前列间距误差/相对速度/前方坡度/群组车钩力，reward 以编队目标为主）—— 编队目标由这一套 RL 承载，不再设第二套"编队层阈值 RL"层。
- 结论：选 B。具体落地（本 ADR 为出处）：
  1. **废止**"编队层（列车级）RL + 列内层（机车级）RL 叠加"表述；编队层阈值 RL（`hierarchical`，每列车输出 `coor_adj`）下线废弃。
  2. **一套 RL**：formation-aware 机车级 ED/AB decompose（`num_trains≥3` 编队上下文 × 每列机车=agent）。
  3. **现存单列车 R0 decompose**（`decompose_loco_ed_ab.yaml`, num_trains=1）＝偏差产物，仅作"列内分工机制"实验记录保留、不承主线、不得当主结果；config 标 deprecated。
  4. 终止后台 `platoon_mappo`（编队层阈值 RL）训练并清理残留（已执行）。
- 后果：
  - 文档统一：`RESEARCH_POSITIONING.md` 主线段落去"两层叠加"表述+banner 对齐"编队=目的、MARL=手段"；统一"层级"命名反转为一套；`ITSC_PAPER.md` / `PROJECT_PIPELINE.md` 同步措辞；根 `AGENTS.md` 同步单 RL 落位。
  - 代码：`decompose_loco_ed_ab.yaml` 标 deprecated；后续只训 formation-aware 变体（并入编队上下文）。
  - 旧叙事（编队层阈值 RL、两套 RL 叠加、"编队协同增量 +110042 由编队层 RL 承载"）不再作为当前主线证据引用；编队协同结果改由 formation-aware 机车级 RL 承载后重跑（MT-2 物理）。
- 相关：ADR-012（T-MARL，本 ADR 修订其"两层"框架、保留其列内机制与语义代号/可复现机制）；ADR-010（多列 platoon + 车钩力 + 列距 = 底线，与本 ADR 一致）；ADR-009/009.1（列内层分布式动力 × 电空分工机制）；`docs/RESEARCH_POSITIONING.md` §1.3 / `docs/ITSC_PAPER.md` / `docs/PROJECT_PIPELINE.md`；根 `AGENTS.md`

## ADR-014 立论定调：免重辨识 claim + 车钩力=约束 + 动作结构 Q 固化 - 2026-09-09

- 状态：决策
- 背景：论文立论需一个"扛部署"的可量刑差异化 claim。导师口径"把车钩力保持在 1000kN 以内"经辨析 = "约束"而非"优化目标"；claim 不应与 MPC 比"控制品质"（MPC 在保真车钩+长大下坡已证明能把车钩力压到 330kN，宋宗莹 2026，正面拼品质基本会输），而应比"谁扛得住部署"（免调参迁移 vs 每线重标定+在线求解）。
- 选项与权衡：
  - 选项 A 车钩力=优化目标（reward）：→ 必须与 MPC 在车钩力品质上正面竞争，面对有 330kN 实证的 MPC 基本会输，claim 动摇。
  - 选项 B 车钩力=安全约束+观测上下文：→ 不与 MPC 拼品质、拼"免重辨识部署"，claim 站得住。**【选此】**
  - 泛化方向：主训练已切 53km 真实朔黄；跨线目标应为**域外真实剖面（20/35km）**而非 23.8（23.8 是已拟合过的合成锚、"见过"了，无跨线泛化证明力）。
- 结论：
  - **claim**：同一环境/安全层/53km 下，免重辨识 D-RL 跨线守住底线（车钩力≤1000kN、不越 ATP、列距不破界），对公平 MPC=需重标定/失配/耦合区求解失败。不与 MPC 比控制品质，只比扛部署。
  - **车钩力 = 硬安全层 + 观测上下文，不进 reward**（约束语言，原则性定稿）。
  - **动作结构 Q 固化**：`get_action_decomposed` 规则循环制动 + 逐机车 RL 调制 `[ed_mod,ab_mod]`。claim 落"协同调制"层；规则层管单车安全制动、RL 管多车编队协同。
  - **主指标**：跨线免调参级联失败率 / MPC 求解失败次数 / **ATP 触发次数**（替代"追尾"——安全层已杜绝物理追尾）。补遗：车钩力/列距/速度带/求解耗时。
  - **放弃 SAC/QMIX/DQN-fair 主表**（claim 不依赖 RL 算法选择，仅 Related Work 一句）；ED/AB 隔离、No-ETCS、No-C 不进正文（接续 ADR-013 删除项）。
- 后果：立论口径写入 `RESEARCH_POSITIONING.md` §1.6（**覆盖式修订** ADR-010 已过时"23→35km"假设）；运行时规范待落到 `EXECUTION_RULES.md`；`ITSC_PAPER.md` 手感及主表待对齐。
- 相关：ADR-013（formation-aware 机车级 ED/AB=唯一 RL 手段）；ADR-010（多列 platoon+车钩力+列距=底线）；§1.6；宋宗莹 2026（MPC 330kN 靶点）

## ADR-015 编队目标改"相对列距锚定"以解除 53km 物理性发散 - 2026-09-10

- 状态：决策（实施中）
- 背景：53km 主训练（`shuozhou_real_53km`，3×1+1，curriculum→36000 步）在历史奖励（逐列锚**绝对**速度带 v_center=20m/s + 全局 `rel_vel_penalty`=std(全列速度)）下发散。发散短训 35ep 完整复现：ep1-16 正常（R≈4-6k，车钩力≤900kN，viol=0），**ep17 起持续崩塌**至 -5万~-33万、车钩力 1400-1760kN、violation 100-1824。根因（`trace_53km_rule` 规则裸跑亦发散）是**物理性**的：初始列距 ≈1.34km（列车长1.14km+动态间距200m）使各列同时位于 53km 不同相对坡段 → 各自平衡速度不同 → **绝对速度带一致性物理不可达**（位置差→坡度差→速度差→间距扩大正反馈）。
- 选项与权衡（`AskUserQuestion`，用户选 1）：
  - 选项 1 **改编队目标为相对列距锚定**【选此】：领航列(ti==0)仍锚绝对带（编队节奏），跟随列(ti>0)镜像前列可行轨迹（相对速度 + 相对列距 gap）。删全局绝对同速惩罚。物理可收敛（同坡序相位差，非绝对同速）。
  - 选项 2 接受发散为诚实负结果（重构"安全层+规则层扛部署"叙事，RL 只做短期调节）。
  - 选项 3 先做收敛性研究再定训练域。
- 结论：
  - `train_fleet_env.py::_calculate_reward_decomposed`：`speed_band_reward` 仅作用于领航列；跟随列新增 `rel_anchor_reward`（相对前列速度镜像，尺度 3m/s、权重 2.0）；删除全局 `rel_vel_penalty`(std 全列速度)。新增常量 `REL_ANCHOR_SPD_SCALE/W`。控制侧（leader 迁就尾列 / follower 级联追前列）不动。
  - **初步诊断（发散短训 40ep，方向1，2026-09-10）**：ep17 单次短暂 -41216（viol=0，车钩力 807kN）后 **ep18-20 立即恢复 +5200~6300**、车钩力维持 ≤1031kN、viol 仅两天单点——与旧奖励"ep17 起持续崩塌"形成对照，**方向1 解除终端发散**。ep21-40 长时程最终确认见 `DIAGNOSTICS_2026-09.md`。
- 后果：若长时程确认收敛，则任务3「主训练 D-RL 53km 全量 5 seed」按新奖励推进；主对比/跨线/消融复用本 env（reward 口径一致）。
- 相关：ADR-014（claim/动作结构 Q/车钩力=约束）；预研日志见 `docs/logs/diagnostics/DIAGNOSTICS_2026-09.md`
- **2026-09-10 长时程复核（supersede 上"初步诊断 positive"之短-中时程乐观面）**：40ep 诊断至 ep30 数据证实——相对锚定只修好短-中时程（≤1000 步，ep17→18-20 恢复 +5~6.3k），**长时程（2000-3000 步，ep21-30）仍发散**：coupler 1200-1735kN、viol 数百、reward ±。方向1 单独不构成 53km 全程收敛；车钩力底线保障的"更硬手段"（09-09 已留待用户决策）成为下一步必选项。明细见 `DIAGNOSTICS_2026-09.md`「诊断-2026-09-10-发散根因」。
- **2026-09-10 方向2（车钩力惩罚强化）验证失败 + 回滚（supersede 09-09"更硬手段"的 reward 化实现）**：30ep 短训（`diag_53km_coupler_pen`，奖励改本步全列真实峰值 + 破线二次硬惩罚 `-80·ov²` + `0.9×limit` 早触发）实测 ep0-15 稳定（车钩力 522-917kN）但 **ep16 起间歇性溃败**（1505-1699kN、viol 482、reward -88787）。且该杠杆本身**违反 SSOT**：车钩力定位 = 硬安全层 enforce≤1000kN + 观测上下文，**不进 reward、不作最小化对象**（RESEARCH_POSITIONING §1.3）。`-80·ov²` 量纲（|−80| >> 带内收益 ~6）直接放大 value 目标震荡、KL 频繁早停。**已回滚**：`train_fleet_env.py` 恢复车钩力为观测塑形（用本步全列真实峰值 `_step_coupler_peak_n`），移除二次硬惩罚，破线回归由底层 enforce_coupler 硬安全层兜底。
  - **最终诊断结论（2026-09-10）**：破线根因 = **训练不稳定 / 间歇性策略坍塌**（best ckpt 在 ep12 车钩力 804kN 安全，后续更新把策略学崩），而非策略固有发散（规则基线 53km 裸跑仅 793kN）。下一步**不再在 reward 层打补丁**，转**修训练稳定性**（校验 lr/entropy/KL 早停是否适配新奖励量纲），重跑 30ep 短训验证 ep21-30 收敛后才谈 5-seed 主训练。

## ADR-016 MPC 对比只保留 Regime A（逐线公平标定），废止 Regime B（不重辨识）- 2026-09-16
> **【SUPERSEDED 2026-10-16，ADR-037】**：本 ADR 的 Regime A 协议（逐线重喂 `grade_at` + 在线标定 b0）**已整体废止**，"免重辨识成本" claim 已由 ADR-032 废止。当前对比口径见 ADR-037。以下原文仅作历史。

- 状态：决策（覆盖式修订 ADR-010/ADR-014 的 Regime B 相关部分）
- 背景：原规范（ADR-010 §mpc、ADR-014）设 Regime B「MPC 不重辨识 → 专演不泛化、失配」，作为跨线立论补充。辨析后暴露非对称硬伤：**D-RL 携带 53km 训练所得策略跨线（仅不微调），而 Regime B 的 MPC 却不携带 53km 源域标定（`grade_at=None` → 回退前5车平均坡度）**——一个保源域学习成果、一个连源域图纸都删，对象不对称，审稿一句"不公平/strawman"即危险。且"MPC 不标定即失配→须重标定"属重载列车换线必做符规标定的领域常识，**无需本论文重复证明**，占用篇幅却无增量信息。
- 选项与权衡（用户定夺，选 1）：
  - 选项 1 **只留 Regime A，删 B**【选此】：MPC 每条测试线重喂该线 `grade_at` + 在线标定 b0（每线公平标定）；D-RL 策略严格零微调跨线。立论改押"**免重辨识成本**"：以零重标定代价的 MARL，达到 MPC 逐线专门重标定后的同档性能（实测 MARL 泛化 ≈ 重标定 MPC）。
  - 选项 2 保留 A+B：需为 B 的公平性辩护并承担篇幅与 strawman 争议，与"篇幅少、claim 干净"目标相悖。
- 结论：
  - **对比协议只保留 Regime A**：MPC 每线注入正确 `grade_at`（剖面图纸）+ 在线 b0 标定；**不做 no-re-identification、不演失配**。
  - **D-RL 严格零微调跨线**，文中公开声明"MARL no fine-tuning on target line"。
  - **claim 从"扛部署（MPC 失配 vs 免调参）"reframe 为"免重辨识成本"**：MARL 以零重标定代价 ≈ MPC 需逐线重标定后才有的性能。
  - **不证明、不依赖**"MPC 不标定会失配"——此结论不写入论证（领域常识，不占篇幅）。
  - **主指标随 reframe 调整**：对齐"成本"口径——MARL 跨线零微调（声明）、MPC 每线重标定（量化标定代价：`solve_times`/辨识所需步数或数据）；ATP 触发/车钩力/列距落地率作底线达成证据，非"谁控得准"。
  - **Protocol 逐实验标 A**（无 B，故不再需要 A/B 双标）。
- **标定成本量化（2026-09-16 补，SSOT 口径见 RESEARCH_POSITIONING §1.6「标定成本量化口径」）**：口径 1 先验注入量清单表（主证，必做）+ 口径 2 标定预算曲线（视觉证据，篇幅允许再加）+ 口径 3 `solve_times` 求解代价（现成数据，顺手补）；口径 4 b0 改 RLS/KF 辨识收敛时间不做。量化对象 = **先验注入量**（`grade_at` 图纸），非计算耗时（b0 在线差分免费）。
- **车钩异构（E4-H）明确退出立论（2026-09-16 补）**：ADR-016 收窄 claim 后与主 claim（免重辨识成本）无关；`--hetero` 仅代码可选鲁棒性、默认齐次零回归，不作泛化卖点、不进正文主表。SSOT 处 `RESEARCH_POSITIONING.md` §1.5 E4-H 节已标 SUPERSEDED、AGENTS.md 同步。
- 后果：`RESEARCH_POSITIONING.md` §1.5「MPC 对比 Regime A/B」改写为只留 A；§1.6 立论与跨线方向（L184 B 模式）按 reframe 覆盖修订；`AGENTS.md`「规范性问题」同步删除 B 表述；跨线评测入口须显式控制 `grade_at` 注入（避免 `compute_actions_from_env` 的 `grade_profile` 自动重建把 B 悄悄变 A 或偷到目标域）。
- 相关：ADR-010（Regime A/B 原判据，本 ADR 覆盖其 B）、ADR-014（claim/动作结构 Q/车钩力=约束，本 ADR 覆盖其"失配求解失败"依赖）、RESEARCH_POSITIONING §1.5/§1.6

## ADR-017 训练时域与评估时域解耦；训练量达标为硬要求 - 2026-09-16

- 状态：决策
- 背景：既有计划/配置写"主训练 36000 步 / 53km 多段 1200 步评估拼接覆盖"，自相矛盾且误导。经 7 篇同领域论文原始文献交叉验证，正反给出统一口径。
- 概念澄清（SSOT 级）：
  - **三条独立维度**：①单条 rollout 时域（on-policy 经验窗口）；②评估时域（覆盖剖面）；③总训练量（episodes/steps 预算）。不可混为一谈。
  - **on-policy（MAPPO/PPO，本项目）**：更新须用"当前策略刚采的 rollout"，窗口越长数据新鲜度/自举误差越差 → 单条只能短窗口。实证：Guo2025 LSTM-MAPPO horizon 1024/512、Zhang2021 ~1200；本项目 `curriculum` 上限 1200 步达标。
  - **off-policy（DQN 等）**：体验回放不要求新鲜轨迹 → 单条可全长（Zhang2024 单集 15 步跑完 23.8km，Δt=100s，总训 10 万 episodes；Δt 大只是刻意压步数，非必需）。
  - **成熟范式（on-policy）**：训练=短窗口，评估=独立完整剖面单独跑（Guo2025 用 combined trip 训练 1024 窗口、NEDC 完整剖面评估 ~3900 步）。`dt` 小不是障碍（Guo2025 dt=0.1 照样完整剖面评估）。
  - **训练量现状不足**：本项目 ~120 episodes/seed，同类 on-policy 论文 Guo2025 用 1400 episodes、Hua2024 用 6×10⁵ 总步。**补足=保窗口、增 episodes**，非拉长窗口。
- 结论：
  1. **训练时域 = 短窗口**（curriculum ≤1200），绝不设 36k 全程（重引入 on-policy 长时程自举误差滚雪球不收敛）。
  2. **评估时域 = 独立完整剖面**（35km 等目标剖面单独跑全程），**不做"多段 1200 步拼接覆盖"**。
  3. **跨线方向正确**：长且复杂剖面（53km）训练 → 未见过剖面（35km）验证；验证剖面须满足"未在训练见过 + 落训练状态分布内"。短/简单训练 → 复杂验证（反向）错误，因 OOD 失守。
  4. **总训练量达标为硬要求**：收敛 ≠ 训练充分。120 episodes 不足，目标对齐同类 on-policy 论文量级。
- 后果：`docs/docs/logs/progress/PROGRESS_2026-09.md` ADR-014 阶段1 加 superseded 注明时域修正；`RESEARCH_POSITIONING.md` 若含"全程/拼接"表述依此覆盖修订；`AGENTS.md` 规范性问题区补本条指针。
- **执行闭环（2026-10-01）**：主训练配置 `configs/experiments/formation_ed_ab_3train_1plus1.yaml` 曾**未达本条硬要求**（`episodes: 120`、缺 `n_env`/`warm_start`/`long_eval_*`、注释仍留"多段 1200 步拼接覆盖"旧表述；`env_cfg.max_steps: 36000` 注释误标"53km 全程训练"）。已按本条对齐并验证：`episodes: 1400`（§4）+ `n_env: 4` / `parallel_traj_len: 0`（§1）+ `warm_start: true`（BC 热启动）+ `long_eval_interval: 50` / `long_eval_steps: 36000`（§2 完整剖面独立评估）+ `max_steps` 注释更正为"env 截断上限 / 评估口径（训练时域由 curriculum 决定，`TrainRunner` 每集覆盖）"。验证方式 = `--episodes 2` 覆盖短训（exit 0），`metadata.json` 实测上述字段全部生效（criterion：CLI 覆盖生效 ⇒ YAML 值可被正确解析）。**快速迭代用 `--episodes N` 覆盖，勿改 YAML 主值**。详见 `docs/logs/progress/PROGRESS_2026-10.md` 四改造「本轮补齐的完整性缺口」⑧、`REPRODUCIBILITY.md` §十。
- 相关：ADR-013（formation-aware RL=唯一手段）、ADR-014（claim/动作结构 Q）、ADR-016（免重辨识成本、跨线 Regime A）；文献实证见 `docs/papers/`（Zhang2024/Guo2025/Zhang2021/Hua2024）

## ADR-018 车钩力口径统一（断面力）+ 安全层对 AB 的"减"权限（治本落地） - 2026-09-30

- **状态**：决策（已落地 + 已回归验证）
- **⚠️ 修订（2026-10-01）**：**第 3 条（AB 新增源闸门）的"效力"表述被 [ADR-020](#adr-020-修订-adr-018-第-3-条效力表述ab-新增源闸门在确定性驱动策略上是-no-op并否决削减已发-ab-源方向---2026-10-01) 修订**——X1 判别性实验证明该闸门在**确定性驱动策略**上是 **no-op**（生产 ckpt on/off 轨迹逐位相同），只在**采样探索态**下部分有效且仍破 1000 kN。第 1 条（断面力口径统一）不受影响，仍为生效基准。原文保留不删。
- **背景**：`诊断-2026-09-30-100ep破线根因` 定位两个**代码级根因**——① 训练/评估/违规计数/安全门控读"**每车净力**"（`_coupler_forces()`），与项目实测基准"**单钩断面力**"（`coupler_interface_forces()`）混用 → 少报约 7.8×，且在拉压交界处叠加/抵消造成误判；② 安全层对 AB **无物理权限**：逐机车 `ab_sources` 在安全层之前组装、绕过安全层，安全层钳制仅下调 `ed_throttle`，两个 AB 闸门反应式且读净力，叠加 AB 波 ~5s 传播滞后 ⇒"≤1000kN 硬兜底"名不副实（实证：AB 首现 t=0 → 首破 t=901，滞后 90.1s）。
- **决策**：
  1. **指标口径唯一化**：车钩力"**门控 / 违规计数 / 评估指标**"一律用 `coupler_interface_forces()`（单钩断面力，SSOT）；新增 `coupler_interface_forces_per_vehicle()`（长度 n 的每车断面力视图）供安全层 / 门控按车索引取值。
  2. **obs 与 reward 刻意保留每车净力口径**（代码内显式注释说明）——避免作废既有 checkpoint（5-seed 主训练 + `ab_gate100`），使 1200 步回归可在**既有权重**上复测。净力口径此后仅用于"内部积分 + obs + reward 塑形"。
  3. **安全层新增对 AB 的"减"权限**：`SafetyLayer.ab_new_source_veto()` —— 反应式（当前每车断面力峰值 ≥ `0.6·limit`）+ 预测式（按"列长 / 波速 / dt"外推 `horizon` 步峰值 ≥ `0.9·limit`）⇒ **禁止本步新增 AB 源**；只禁新增、**不撤销**已建立的制动源（避免制造缓解冲击）。
  4. **消除死代码**：`MultiLocoController._safety`（从未被调用）删除；车钩力源头门控改为直接咨询 `train_env.safety`。
- **验证**（`诊断-2026-09-30-治本改造回归验证`，同一 1200 步窗口 / seed2000）：四场景**全部 0 步破线**（full 1238.4→**783.4 kN**、no_traction 1242.3→**955.2 kN**、no_rl 767.7 不变、no_ab 870.1→769.0）；**闸门开/关隔离对照**确认闸门贡献（17/35→0 步）与口径统一的行为贡献（124→17 步）；速度控制未受损（<40 km/h 比例 42.8%→3.4%）。
- **后果 / 待办**：① 抑制 AB 不均匀缓解（列尾拉力来源，逐机车错峰缓解）；② **1400ep 全量 5-seed 重训** + 完整剖面评估（接受探索瞬态）。**现有 5-seed / `ab_gate100` 产物未作废**（obs/reward 未改），但其"违规计数"若由旧代码产生需按断面力口径**重算**。全部改造**尚未 git 提交**。
- **相关**：`docs/logs/diagnostics/DIAGNOSTICS_2026-09B.md`（诊断-2026-09-30 两节）；`docs/logs/learnings/LEARNINGS.md` LRN-20260930-001/002/003；ADR-013（formation-aware 机车级 ED/AB = 唯一 RL 手段）、ADR-014（车钩力 = 约束，不进 reward）。

## ADR-019 统一训练框架续训（resume）改造：总目标集数语义 + 完整状态恢复 - 2026-09-30

- **状态**：实施（已落地 + 单测 + 端到端冒烟验证）
- **背景**：统一训练框架 `run_training.py` → `TrainRunner` 的旧 `--resume` 是"半成品"，三个硬伤：
  1. **静默从头重训**：`if resume_pt and Path(resume_pt).exists()` —— 路径写错/文件不存在直接跳过加载，**不报错、直接白跑数小时**。现实复现：`docs/docs/logs/progress/PROGRESS_2026-09.md` 记载 5-seed 长训"原 launch resume 源已 MISS"（`final_seed{0..4}` 停在 ep 992/992/521/661/671）。
  2. **集数语义混乱**：`--episodes` = "再跑 N 集"，须人工算剩余（诊断记录曾致 seed2 超跑到 ep70）。
  3. **进度/历史/最优态不恢复**：`TrainingLogger._init_csv` 与 `save_training_artifacts` **全量覆写** CSV/JSON/学习曲线 PNG ⇒ 曲线只剩续训段；`best` 只从**新** `results_dir` 的 history 读 ⇒ 换目录即丢。
- **选项与权衡**：
  - 集数语义：A. 保持"再跑 N 集"+ 人工 `--override start_ep`（易错，已致超跑） / **B. `--episodes` 按「总目标集数」解释（选用）** → 与"训到 1400ep"的表述一致，零心算。
  - 恢复范围：C. 一律只加载权重（丢优化器动量，跨物理才需要）/ **D. 默认恢复完整训练状态 + `--resume-weights-only` 显式退出（选用）** → 满足"同物理续训"与"旧物理 → ADR-018 新物理迁移"两种需求。
- **结论**：选 **B + D**，改动全部落在统一框架内（legacy `train_fleet.py` / `train_cyclic_braking.py` 不在范围）。
  1. 新增 `src/trainer/resume.py`：`resolve_checkpoint`（**路径不存在抛 `FileNotFoundError`**，禁止静默从头；支持具体文件 / `latest|last` / 目录取最新 `_ep{N}`）、`plan_run_episodes`（总目标语义；目标 ≤ 已训 → 抛错并提示用 `start_ep` 校正）、`read_progress`（`done_ep` 优先级 `start_ep` > `metadata.done_ep` > 源 history 行数 > 文件名 `_ep{N}`）、`load_source_history`（拼接源目录既有曲线）。
  2. **进度内嵌 checkpoint**：`_ckpt_meta_now(done_ep, best_reward)` 把 `done_ep` / `best_reward` / `long_eval_best` / `resume_from` 动态写进**每个** `.pt` ⇒ 权重单文件即可续训、可溯源（对标 YOLO `best.pt`）。
  3. **RNG 随 checkpoint 存取**（`np` / `py` / `torch`）⇒ 完整续训在确定性 env 下可复现。
  4. `--resume-weights-only`：剥离 `optimizer_state_dict` / `value_norm_*` / `reward_rms_*` / RNG（`BaseRLAgent._WEIGHTS_ONLY_STRIP`），适配 `final_seed` 旧物理 → ADR-018 新物理迁移。
  5. `TrainingLogger` 续训**不截断**既有 CSV、tqdm `initial=已训集数`；`episode_rewards/peak_coupler/violations` 以源 history 为初值 append ⇒ 学习曲线连续。
  6. list-agent（`coor_dqn`）续训**直接报错**（该产线已下线，避免隐性错配）。
- **验证**：
  - **单测** `tests/test_resume.py`（14 项）：路径不存在抛错 / `latest` 选取（best 不参与）/ 总集数语义 / 进度优先级 / 历史拼接 / `weights_only` 重置优化器与 value_norm / RNG 往返（含 CUDA 回归）。
  - **全量回归** `pytest tests/ -q` → **192 passed**（原 172 基线 + 20 新增，0 回归）。
  - **端到端冒烟**（小窗口 60 步，`/tmp/rs2`、`/tmp/rs3`）：1 ep → `--resume --episodes 3` 输出"**已训 1 ep，目标总 3 ep，本轮跑 2 ep**"、CSV **3 行连续**（ep1/2/3）、`best` 继承（+400.5 未重置）；`--resume latest` 三信号一致（`metadata.done_ep=3` / history 3 行 / 文件名 `ep3`）；路径不存在 → `FileNotFoundError`（不再静默重训）；`--resume-weights-only` 正常。
  - **冒烟中修掉的两处真实缺陷**（详见 LEARNINGS）：① `device=cuda` 下 `torch.get_rng_state()` 经 `map_location=cuda` 变成 GPU ByteTensor → `set_rng_state` 抛 `TypeError`（补 `.cpu()`）；② logger 的 `ckpt_meta` lambda 用**自增前**的 `global_ep` → `last.pt` 内嵌 `done_ep` 比文件名少 1（改 `global_ep + 1`）。
- **后果 / 待办**：① legacy 训练入口不享受本改造（如需须另行迁移）；② "续训 `final_seed{0..4}` best 到 1400ep" 现可安全执行（建议新输出目录 `final_seed{N}_v2` 防覆盖）；③ 本次改动**尚未 git 提交**。
- **相关**：`docs/docs/logs/progress/PROGRESS_2026-09.md` P3「训练框架续训改造 - 2026-09-30」；`docs/logs/diagnostics/DIAGNOSTICS_2026-09B.md`「诊断-2026-09-30-续训框架端到端验证」；`docs/logs/learnings/LEARNINGS.md` LRN-20260930-004/005/006。

## ADR-020 修订 ADR-018 第 3 条效力表述：AB 新增源闸门在确定性驱动策略上是 no-op；并否决"削减已发 AB 源"方向 - 2026-10-01

- **状态**：决策（已实验裁决；**不改代码**，只修订效力表述 + 方向取舍 + 验收规程）
- **背景**：ADR-018 第 3 条引入 AB 新增源闸门（`AB_ADD_SOURCE_MAX_RATIO=0.6` + `AB_MAX_CONCURRENT_ADD=1` + `SafetyLayer.ab_new_source_veto`），其"验证"来自 **100ep 短训玩具 ckpt** 的末段峰值改善（980.9 kN / viol≈0）——**未做 on/off 隔离对照**，**未在生产权重上验证**。补做判别性实验 X1/X4（`docs/logs/diagnostics/DIAGNOSTICS_2026-09B.md`「诊断-2026-09-30-X1/X4 判别性实验」）。
- **证据**（1200 步窗口 / `shuozhou_real_53km` 起始段 / 断面力口径 / `seed=2000` / DI=10）：
  1. **闸门在生产 ckpt 上是 no-op**：`final_seed0_v2/last_ep1043` 闸门 on/off 同为 **761.0 kN / 0 破线**；`final_seed1_v2/last_ep1043` 同为 **627.1 kN / 0 破线**（轨迹逐位相同）；玩具 ckpt 确定性 639.5 (on) / 628.1 (off)。
  2. **仅采样探索态有效且不足**：玩具 ckpt 1165.6 (on) vs 1268.9 (off)——−103 kN / −7 破线步，**但仍破 1000 kN**。
  3. **机制确证（在飞波锁）**：把"新增 AB 源"锁死 → 1268.9 → **777.1 kN / 0 破线**，与闸门开关无关；代价 = 1199/1200 步全锁、**AB 杠杆失效**（≈规则基线 768.1）⇒ 只证明病根，不是解。
  4. **反事实否定（削减已发 AB 源）**：1268.9 → **1323.5 kN / 103 破线步**（撤销 334 次）⇒ "缓解—再制动"循环恶化冲击。
- **决策**：
  1. **修订 ADR-018 第 3 条的效力表述**：该闸门的**有效域 = "RL 新增 AB 源"通道 ∩ 策略实际使用的动作子集**；规则基线循环制动触发的 AB 源**不经过闸门**。**禁止**再把闸门写作"已在生产策略上验证有效 / 已守住 ≤1000 kN"。**代码保留**（对"会用 AB 杠杆的策略"仍有防护价值，且是 `ab_gate100` 复现条件），但降级为**可选防护**，**不再承担 ≤1000 kN 的保证**。
  2. **否决"削减已发 AB 源"方向**（实验反证恶化），不进入任何设计或论文。
  3. **"在飞波锁"仅作机制确证工具**，不作解决方案（废掉 AB 杠杆与 ADR-013 的"机车级 ED/AB 分工"冲突）。
  4. **安全/兜底机制验收新规程（强制）**：①必须给出 **on/off 隔离对照**（量化机制自身贡献，而非"开了之后变好"）；②必须**在目标分布（确定性驱动策略）上**给结论，**探索态效果不得当作部署保证**；③必须声明机制的**有效域**（它约束哪些动作、策略是否真走这些动作）。
  5. **≤1000 kN 的当前保证来源**：断面力口径统一（ADR-018 第 1 条，仍生效）+ 底层规则层自身；若需更强保证，候选新机制 = ①约束 AB 源**时空分布**（按列车位置错峰 / 单位长度源密度上限）②"新增源"改为 **RL 与规则共同决定的有界配额** ③在断面力口径下对 **AB 相关动作做投影**（ED 已有投影，AB 无）——需另立实验裁决。
- **后果 / 待办**：① 论文"安全"叙事的落点从"闸门"回到"**口径统一 + 底层规则确定性执行**"；② **全剖面（53km）D-RL vs D-Rule 头对头评估在当前物理/口径下尚不存在**（历史对比位于 `outputs/deprecated/`，属旧物理 → 不可引用）⇒ 列为下一步第一优先；③ git 提交待确认。
- **⚠️ 更正（2026-10-01，同日后补）**：上面第 ② 条**表述过强**。事后全仓复查：**(a)** 现存 D-RL **@53km** 的评估**并非只存在于 `deprecated/`**——`outputs/results/decompose/` 下有多份 `decompose_m1_*_53km`（`ep841`(5 seed) / `ep1623` / `ep1521` / `best_s0` / `best_s1` / `ep2265`），均 `physics_version=29569dcaf78a`；**(b)** 结论方向与"缺证据"相反——**`last` 权重守得住红线且不输规则层**：`ep841` 824.6 kN / band 97.1% / 末速 61.2 km/h / reward +221k；`ep1623` 863.5 / 99.7% / 72.0；`ep1521` 928.7 / 99.4% / 64.1（规则层 `827.5 / 98.4% / 50.5 / −145k`）；**破线的都是"选错权重/训练不足"**：`best`（训练窗口 reward 选优）1682.5 / 1250.9、`ep120` 1162.1、`ep2265`(seed0 退化 ED 蠕行 `ab_steps=0`) 1248.0。**(c) 仍真正缺失的**只有：现行 **断面力口径 + 修好的 viol 计数**下重算的两行（M0 规则 / M1 `last`），以及 **`--mask_lever ab`（收走 RL 的 AB 新增源通道）的对照**。修正确认本条核心决策（闸门不作保证）**不变**，但"缺头对头证据"的说法作废，且不得再把 53km 破线归因于架构。
- **相关**：ADR-018（被修订原文，已在原位标修订指向本条）、ADR-013（RL 定策 + 底层确定性执行）、ADR-014（车钩力=约束，不进 reward）、ADR-016（免重辨识成本 claim）；`LEARNINGS.md` LRN-20260930-009（采样态不可复现）/ LRN-20260930-010（闸门 no-op）。

## ADR-021 「MARL 破线」根因归因后的改造方向与优先级（车钩力进目标 / AB 时间约束 / 信用分配修复） - 2026-10-01

- **状态**：方向决策 → **2026-10-01 执行更新：代码已落地（A/D/C/B 四处，见本节末「执行闭环」）；机制 on/off 已按 ADR-020 规程验证；P0 三行与 AB 通道裁定见「执行闭环」**
- **背景**：判定"当前 MARL 不行"（长剖面破 1000 kN、不敌规则层）。`诊断-2026-10-01-「MARL 不行」根因归因`（`docs/logs/diagnostics/DIAGNOSTICS_2026-10.md`）以**代码锚 + 既有资产**归因出断点，并**否证**"AB 用量↔峰值单调相关"；同文件「调研-2026-10-01」确认各断点均有成熟文献解法。
- **证据**（摘要，全文见诊断条目）：
  1. **奖励**：车钩力 shaping 上限 **−0.4** vs 速度带 **+6/列**（`train_fleet_env.py:739/766`），且 `−80·ov²` 超限跳变已回滚（`:757-760`）⇒ 破线 / 不破线在目标里几乎不可区分；`needy 无 AB → −0.5`（`:822-824`）反向倒逼用 AB。
  2. **AB 通路**：`ab_sources` 在安全层之前组装（`train_env.py:474-491`），安全层只回写 `ed_throttle`（`:522-524`）⇒ AB 无 ≤1000 kN 兜底。
  3. **闸门**：有效域仅"RL 新增 AB 源"，且在确定性驱动策略上 **no-op**（X1；ADR-020）。
  4. **信用分配**：标量 advantage 广播（`mappo_agent.py:464-465`）+ 视界 **17 s**（γλ=0.9405）≪ 物理滞后 **90 s**。
  5. **否证**：`s0_ep1623` `ab_steps=10753` → 863.5 kN / band 99.7%（安全）；`best_s1` `ab_steps=6591` → 1250.9 kN（破线）⇒ 决定破线的是**新增源时空分布**，不是用量。
- **候选方向与权衡**：
  - **方向 A｜AB 最小充风时间进动作空间**（Zhang2024）：在 `MultiLocoController` / 规则层令两源间隔 ≥ 最小充风时间。**成本最低、不动 RL 结构**，直接抑制"缓解—再制动"循环。风险：可能与"下坡须及时加闸"冲突，验收须确认不牺牲 band。
  - **方向 B｜per-agent advantage 修复信用分配**（COMA / PRD-MAPPO）：把 `:464-465` 的广播标量改为 per-agent，并把视界拉到 ≥ 滞后窗口（n-step / λ）。直击断点 5；风险=改动算法核心 → 需重训。
  - **方向 C｜车钩力进目标（受控的非线性超限项）**：恢复"超限"非线性但**控量纲**（避免 2026-09-10 的 value 震荡 / KL 早停），或按 Tang2020/Wang2025 多目标加权。**限"超限项"，不作"均值最小化"**。
  - **方向 D｜安全层升级为预测式 safety filter 并接管 AB**（Wabersich & Zeilinger 2021）：给 AB 真"减"权限 + 预测式（覆盖 ≈90 s 滞后）+ 新增源时空配额。最根本；但文献警示 filter 与策略解耦会振荡（Pfrommer 2022），与 X4-b 同源 ⇒ 必须处理一致性。
- **决策**：
  1. **优先级排序（先零成本、后架构改动）**：
     - **P0（先做，零架构改动、不涉重训）**：① 在现行**断面力口径 + 修好的 viol 计数**下重算 53km 的 M0（规则）/ M1（`last`）两行；② 做 **`--mask_lever ab`**（收走 RL 的 AB 新增源通道）对照 → 判定"AB 通道对最终性能是净正还是净负"。
     - **P1**：方向 A（AB 最小充风时间，成本最低）。
     - **P2**：方向 B（信用分配修复）。
     - **P3**：方向 C / D **二选一**（车钩力进目标 vs 预测式 safety filter），由 P0/P1 结果裁决。
  2. **修订 ADR-014「车钩力不进 reward」的绝对表述**：允许**"超限"非线性项**进目标（量纲受控），前提是**不作均值最小化**、且安全叙事**不归功于 MARL**（ADR-014 / `RESEARCH_POSITIONING.md` §1.6 立论边界不变）。
  3. **AB 通路的安全权限缺口必须补**（方向 D 的核心，独立于是否采用完整 filter）：安全层对 AB 须与 ED **对称**地具备"投影 / 减"权限——这是 ADR-018"≤1000 kN 硬兜底"名实相符的前提。
  4. **禁止**把"在飞波全锁"当解决方案（ADR-020）；**禁止**"撤销已发 AB 源"（X4-b 反证恶化）。
  5. **验收沿用 ADR-020 第 4 条规程**：任何新安全机制必须 **on/off 隔离对照** + **在确定性驱动策略上**给结论 + **声明有效域**。
- **后果 / 待办**：① P0 两件事列为**下一步第一优先**（不涉重训，且是"是否值得重训"的判据）；② 任一方向落地后须按 ADR-017 补 **1400ep × 5 seed** 重训 + 完整剖面评估；③ 立论侧 `RESEARCH_POSITIONING.md` §1.6「车钩力定位」已加"待修订（ADR-021）"标记；④ 教训记入 `LEARNINGS.md` LRN-20261001-002。
- **相关**：ADR-014（被修订的"不进 reward"绝对表述）、ADR-018 / ADR-020（AB 权限与闸门）、ADR-017（训练量）；`docs/logs/diagnostics/DIAGNOSTICS_2026-10.md`（根因 + 文献调研）。

### ADR-021 执行闭环（2026-10-01）—— 四改造落地 + P0 裁定

- **规格**：`.trae/specs/implement-literature-informed-fixes/`（已获批执行）。**留痕 SSOT** = `docs/logs/diagnostics/DIAGNOSTICS_2026-10.md`「改造-2026-10-01-文献四改造落地」+「诊断-2026-10-01-P0 三行基线与 AB 通道裁定」两节。
- **① 四方向落地（代码）**：

  | 方向 | 落点 | 关键参数 |
  | :--- | :--- | :--- |
  | **A** AB 最小充风时间 | `src/controllers/multi_loco_controller.py::_ab_gate`（逐机车源时序状态机） | `ab_min_refill_s=222.0`（有实测出处）；`ab_min_hold_s=0.0`（**待核实**，默认不激活） |
  | **D** 安全层禁新增 AB 源 | `src/environments/train_env.py::_step_decomposed`（`protect()` 之后）+ `train_fleet_env.py` 跨列聚合计数 | 复用 `SafetyLayer.ab_new_source_veto`（反应式 `≥0.6·limit` / 预测式 `≥0.9·limit`） |
  | **C** 车钩力受控超限项 | `src/environments/train_fleet_env.py`（`REWARD_SCHEMA='v2-bounded-overlimit-section-force'`；峰值口径改**断面力**） | `−6.0·min(peak_norm−1, 2.0)`，上界 **−12.0** |
  | **B** per-agent advantage + 信用视界 | `src/algorithms/mappo_agent.py`（`critic` 枚举 / N 维价值头 / per-agent GAE / 去广播）；`src/trainer/registry.py`；`src/metadata.py`；`src/evaluation/evaluate_decompose.py::probe_critic_mode` | 主 YAML `critic: per_agent`、`γ=0.999`、`λ=0.99` ⇒ 视界 **91.0 s ≥ 90 s** 物理滞后 |

- **② P0 完成（ADR-021 决策 1 的 P0，零架构改动、不涉重训）**：53km / 36000 步 / 确定性 / 同 ckpt `last_ep1623` / 同 seed，**现行断面力口径**（`physics_version=1eab36352fd3`）：

  | 行 | 断面力峰值 | 破线（车厢·步） | AB 源·步 | band 率 | 末速 |
  | :--- | ---: | ---: | ---: | ---: | ---: |
  | M0 规则基线 | 812.87 kN | 0 | 3212 | 98.01% | 46.27 km/h |
  | M1 RL 全通道 | 1643.49 kN | 77 | 7656 | 91.58% | 73.67 km/h |
  | M1 RL **仅 ED**（`--mask_lever ab`） | **1037.50 kN** | 44 | **1105** | 95.85% | 56.89 km/h |

- **③ AB 通道裁定（旧权重）= 净负**：收走 RL 的 AB 新增源通道后峰值 **−606 kN（−36.9%）**、破线 **−33**、band **+4.27 pt**、AB 用量 **−85.6%**，reward **−345340 → −160384**。
  - **判定**：在**旧权重**上，RL 新增的那 ≈6551 步 AB（7656−1105）就是把峰值从 1038 抬到 1643 kN 的部分 ⇒ **"RL 用 AB 换性能"在当前目标/算法下不成立**。
  - **⚠️ 不据此改架构（刻意不做的事）**：**不**把 AB 从 RL 动作空间收走、**不**改 ADR-013 的"机车级 ED/AB 分工"结构。理由：本裁定测的是**旧目标**（"多用 AB 得速度带奖励"）训出的策略；C + B 改了目标与信用分配后，"RL 能否**有用地**用 AB"并未被否定。**在重训前砍掉一个动作维度，等于永久失去再验证的机会**。
  - **重训后的复核义务**：按 C+B 重训后**必须重做同一 `--mask_lever ab` 对照**，再裁定 AB 通道去留（保留为可消融项 / 收走 / 或转为"有界配额"）。这是本裁定的**条件性结论**，不是终局。
  - **不受影响的部分**：D（安全层对 AB 的禁新增权限）与 A（充风门）**继续保留**——它们是安全/物理约束，不依赖 RL 是否用 AB。
  - **另一条硬结果**：M1-maskab **仍破线**（1037.50 kN / 44 步）⇒ **单靠收通道不足以守住 ≤1000 kN**，必须叠加 C + B 后重训。
- **④ D 的"梯度投影臂"经证明不可达，已删除（纯重构、零行为变化）**：`scale<0.5`（⇔ ratio>0.9）恒被 `ab_new_source_veto`（阈值 0.6，且 `p0 ≡ ratio·limit`、恒 ≥0）抢先 ⇒ 该臂、计数键 `ab_safety_downgraded`、以及**靠猴补关掉 veto 才通过**的那条误导性单测一并移除；新增源码级断言防回流。**含义**：veto 阈值停在 0.6 时 AB 无法表达渐变投影，真·梯度 AB 权限须连同阈值一并重定 → 归入**完整预测式 safety filter**。
- **⑤ 验收（ADR-020 第 4 条规程，全部在确定性驱动策略上）**：A on/off 12000 步（AB 用量 −42.3%、峰值 926.95→914.37 kN、band 不变、0 破线）；D on/off 12000 步（env 侧真丢弃 35/12000 步、峰值逐位相同 ⇒ **D = 安全保证而非性能杠杆**）；C 解析核对（0/0/−3.0/−12.0/−12.0 与 `−6·min(pn−1,2)` 一致）；B 端到端冒烟（`critic=per_agent` / `reward_schema=v2-bounded-overlimit-section-force` 落 metadata、视界打印 91.0 s 覆盖 90 s）。
  - **A 的完整有效域（全剖面对照得出，修正表述）**：`_ab_gate` 装在**控制器**里、**对"新增 AB 源"一视同仁**（不分规则层 / RL 层）。证据：**纯规则轨迹**（M0，RL 全程 0）改动前 vs 改动后**逐位相同**（−288742 / 812.87 kN / 0 破线 / AB 3212 / band 98.01%）⇒ A 不触发，因为**规则层自己的循环制动排程本就满足 222 s 充风窗**（印证 `VALIDATION_BASELINE.md:201` 张二田 S6）；而**RL 从 ED 通道扰动轨迹后**（M1-maskab）A 就连带拦到"被扰动后的规则层 AB 排程"（AB 步 1441→1105，−23.3%），全通道更达 −52.9%。
    ⇒ 准确表述：**A 的有效域 = "在 222 s 充风窗内请求新增 AB 源"这一动作，与来源无关；纯规则轨迹恰好不触发，轨迹被 RL 扰动后必然触发**。**禁止**再写作"A 只管 RL 通道 / 规则层不受影响"。论文叙事 = "把**充风纪律**变成硬约束，使 RL 无法为短期速度收益破坏它"。
  - ⚠️ **A 在全剖面上的净效应是"混合"，不是纯改善（必须与 C+B 一起用）**：三个配置一致显示 —— A **总是压低 AB 用量**（M1 −52.9% / 仅 ED −23.3% / M0 0），但**在 RL 参与的两个配置里都使峰值升高、band 变差**（M1：1350 → 1643.49 kN，+21.7%；band 99.62% → 91.58%，−8.04 pt。仅 ED：1023 → 1037.50 kN；band 97.07% → 95.85%）。破线步数则符号不一致（M1 905 → 77 大降；仅 ED 21 → 44 反升）。物理解读：旧权重靠 AB 保速度带，A 掐掉 RL 的 AB 新增源后策略"想用却用不了"⇒ 控速变差并在个别时刻出现更高峰值。⇒ **A 的价值必须叠加 C（车钩力进目标）+ B（信用分配修复）重训后才可能兑现**。**窗口口径警示**：12000 步 A on/off 表的"峰值略降"**只在首 1200 s 成立**，全剖面上符号反转（LRN-20261001-008）。
  - **未分离残余**：上述全剖面对照是"A(+D)"而非"A 单独"（冻结副本不含 D 的 env 侧否决；D 在 12000 步与 M0 行上均表现为 no-op，全剖面贡献未单独量化）。
- **⑥ 强制边界**：**C 改 reward 口径 + B 改训练算法 ⇒ 全部旧 ckpt 失效**，任何最终性能结论**必须**按 ADR-017 跑 **1400 ep × 5 seed** 重训 + 独立完整剖面评估后才成立。本节 P0 三行仅作**方向性判据**。
- **⑦ 遗留 / 长久计划**（见 `docs/logs/progress/PROGRESS_2026-10.md`）：① 按 C+B 重训（1400 ep × 5 seed）并出主表 —— **🟡 seed0 已于 2026-10-01 启动**（`scripts/launchers/launch_retrain_adr021_seed0.sh` ⇒ `outputs/checkpoints/formation/adr021_1400ep_seed0/`，登记见 `REPRODUCIBILITY.md` §十 / `docs/logs/progress/PROGRESS_2026-10.md` 长久计划 1）；② `ab_min_hold_s` 与 `ab_min_refill_s=222 s` 的实车核实 —— **`ab_min_hold_s` 已文献结案（2026-10-01，负结果：无运行期最小保持时长出处 ⇒ 保持 0.0 不激活；见 `DIAGNOSTICS_2026-10.md`「检索-2026-10-01」+ `REFERENCE_INDEX.md` 落地映射）；`ab_min_refill_s=222 s` 已由两独立来源同量级佐证（张二田 S6 实测 222 s + 大秦线报道 ≈210 s），仅余"实车数据正式核实"一项**需线下获取实车记录，非本环境可完成**；③ 完整预测式 safety filter（含 veto 阈值与梯度 AB 权限、来源感知、filter/策略一致性，Pfrommer 2022）；④ **立论侧已同步**：`RESEARCH_POSITIONING.md` §1.6「车钩力定位」的"待修订"标记已改为**"已修订并落地"**（含 `−6·min(pn−1,2)` / 上界 −12 / 仍不作均值最小化）；`AGENTS.md` 同项同步；`ITSC_PAPER.md` 已加**【2026-10-01 口径/目标/算法三重变更声明】**（正文旧数值不得作现行结果引用）。**待重训裁定的只是"该超限项权重是否保留/放大"**，不再是措辞修订。
- **相关**：ADR-014 / ADR-018 / ADR-020（被本闭环修订执行面）、ADR-013（RL 定策 + 底层执行）、ADR-017（训练量）；`docs/REFERENCE_INDEX.md`（四改造的文献→代码映射）；`LEARNINGS.md` LRN-20261001-006（冻结副本事故）/ -007（不可达梯度臂）/ -008（短窗口结论不可外推 + 有效域判定）。

## ADR-022 MPC 对比基线唯一化为 NMPC；删除 fair / 简化 MPC 及其旧评估脚本 - 2026-10-01

- **状态**：决策（**覆盖式修订 ADR-016 / `RESEARCH_POSITIONING.md` §1.6 中"对比基线 = `fair_mpc_controller`"的指名**；ADR-016 的 **Regime A 协议本身不变**）
- **背景**：仓库里长期并存**三个** MPC，命名与锚点混乱：
  1. `FairMPCController`（`fair_mpc_controller.py`）——列内**聚合列模型** + 车钩力**代理** + scipy SLSQP；被 `RESEARCH_POSITIONING.md` §1.6 指名为主表 MPC；且是 `evaluate_decompose --mpc_type` 的**默认值**；
  2. `NMPCController`（`nmpc_controller.py`，2026-09-17 立项）——列内**集中质量(lumped)多体** + **MT-2 符号化车钩** + 车钩力 ≤1000 kN 硬约束 + casadi/IPOPT；其立项口径明写"**替换粗糙 FairMPCController**…不要留粗糙 MPC 当靶子，目标是 MARL 效果达到与成熟 MPC 相当"；
  3. `MPCController`（`mpc_controller.py`）——简化线性 MPC，`--mpc_simple`；全仓（含全部历史结果 JSON）**从未启用**。
  ⇒ 现状是"**文档锚 A、默认跑 A、立项口径要换 B**"，且 A 还是被明确判为"粗糙靶子"的那条；另叠加当日审计出的 fair 路径**桥接量纲错配**（见 `DIAGNOSTICS_2026-10.md`「修复-2026-10-01d」，已修，但该类控制器本就是待替换对象）。用户裁定：**"只留 nmpc，其他的都删除"**。
- **选项与权衡**：
  - 选项 1 **维持三者并存**：命名/锚点继续混乱，主表取值实际由 CLI 默认值决定（与"默认值不得静默决定协议"直接冲突）。
  - 选项 2 **只留 NMPC，另两个 `git mv` 到 `archive/`**：符合"历史代码资产进 archive"规范，但**保留死代码与"副本与生产并行演化"风险**（正是 LRN-20261001-017 的成因形态）。
  - 选项 3 **只留 NMPC，彻底删除（含依赖旧脚本的评估/制图链）**【**选此**，用户裁定】：消除命名歧义与"粗糙靶子"风险；代价 = 丧失 fair 基线的现成复现能力（靠 git 历史 + 本 ADR 记录动机与判据）。
- **决策**：
  1. **唯一 MPC 对比基线 = `NMPCController`**（casadi + IPOPT；列内集中质量(lumped)多体 + MT-2 符号化车钩 ≤1000 kN 硬约束；Regime A 逐线重喂 `grade_at` + 在线标定 b0）。
  2. **删除** `src/controllers/fair_mpc_controller.py`（`FairMPCController`）与 `src/controllers/mpc_controller.py`（`MPCController`）。
  3. `evaluate_decompose.py` 收敛为 **nmpc-only**：去 `fair` / `mpc_simple` 分支；移除 `--mpc_simple` 与随之失效的 `--mpc_enforce_coupler`；**`--mpc_type` 保留为单值枚举 `{'nmpc'}`（默认 `nmpc`）** —— 保留只为让既有文档命令（显式带 `--mpc_type nmpc`）按原样可复现，**不再是"默认值静默决定协议"**（LRN-20261001-011）。
  4. **删除依赖旧脚本的评估/制图链**：`src/evaluation/evaluate_m1_m3_long.py`、`make_m1m3_figures.py`、`make_5train_fig.py`、`eval_phys2_m1_5seed.py`、`eval_phys2_5train.py`、`eval_dqn_multitrain.py`。这些脚本承载的 **M1/M3/M4 旧语义代号已废止**，不再作现行路径。
  5. **术语统一（防"乱其名字"）**：`nmpc_controller.py` 所述"多体" = **集中质量(lumped)多体**（`n_lump` 块/列），**不是**逐车 ~101 节全耦合多体；文件头已加术语声明与 ADR 指针。
- **后果 / 待办**：
  - **SSOT 覆盖式修订**：`RESEARCH_POSITIONING.md` §1.6 的 `fair_mpc_controller` 指名 → 改为 `NMPCController`；`AGENTS.md` / `docs/README.md` / `REPRODUCIBILITY.md` / `PROJECT_PIPELINE.md` / `EXECUTION_RULES.md` 等现行路径同步。
  - ⚠️ **MPC 行历史数值全部作废**（控制器更换 + 桥接口径已修）⇒ 主表须按 Regime A 重跑（显式 `--mpc_type nmpc`）。
  - `requirements.txt` 中的 `scipy` 在 `src/` 内**已无引用**（原仅 fair/simple 用）⇒ 暂留，避免连带风险；如需精简另议。
  - `history/**` 内引用 `evaluate_m1_m3_long` 的旧脚本成为**悬空引用**（历史区，按设计不复现）；`outputs/deprecated/**`、`outputs/results/decompose/*.json` 等历史结果**原样保留**。
  - **未裁决项（不变）**：① 主表 D-RL 行取 `last_ep1400` 还是 `best`；② `1400ep × 5 seed` 的算力（单机 ≈58 天，减量 vs 并行）；③ **NMPC 的制动深度受"两重上限"约束** —— (a) `accel_lo=-0.75` ⇒ 期望 ED 上限 0.75，而规则层/RL 的 ED 可达 1.0；(b) 桥接的 ±0.5 ED 调制权限带（实测 300 步窗口中 NMPC 有 **455 次**越权被 clip，historical fair 行为 0）。二者都是**控制器/接口参数**而非桥接错误，且 (b) 的带宽与 D-RL **完全相同** ⇒ 放宽须同步评估 D-RL 的同一限制，勿造新的不对称。
- **验证（实跑）**：`check_agents_links.py` ⇒ `[OK] … 23 个已有 ADR`；定向测试 46 passed；`--mode mpc --mpc_type nmpc --max_steps 300` ⇒ `viol 0 / band 100% / meanED 0.512 / 求解 74ms均值 / 桥接越权请求 455 步·机车`（求解成本较已删除的 fair/SLSQP 快约 9× ⇒ 53km MPC 行 ≈0.74 h/seed）。
- **相关**：ADR-016（其 MPC 指名被本 ADR 覆盖；Regime A 协议延续）、ADR-007（简化 MPC baseline 的引入，其产物由本 ADR 删除）、ADR-021（四改造 + AB 通道裁定）；`DIAGNOSTICS_2026-10.md`「修复-2026-10-01d」+「删除-2026-10-01」；`LEARNINGS.md` **LRN-20261001-017**。

## ADR-023 ED 调制带宽放宽为全幅（`ed_mod_coef` 0.5 → 1.0）；带宽只由控制器默认值唯一定义 - 2026-10-02

- **状态**：决策（**覆盖式修订** ADR-022「未裁决项③(b)」与 `DIAGNOSTICS_2026-10.md`「删除-2026-10-01」的"±0.5 权限带对 NMPC 偏窄"待裁决项；ADR-021 的 A/B/C/D 四改造、reward schema、信用视界口径**不变**）
- **背景**：ADR-022 验证时实测唯一 MPC 基线 NMPC 行出现 `桥接越权请求 455 步·机车`（300 步 × 3 列 × 2 机车 = 1800 个"机车-步"机会，≈25%，非偶发）。根因 = decompose 通道的**动作权限带宽**：`final_ed = clip(baseline_ed + ed_mod_coef(0.5)·ed_mod, 0, 1)` ⇒ 可交付 ED 仅 = 规则基线 ± 0.5；而 MPC 桥接的期望 ED ∈ [0, 0.75]（受 `accel_lo=-0.75` 约束）、规则基线 ∈ [0, 1] ⇒ 二者之差可达 **1.0 > 0.5** ⇒ 请求被 clip（截到边界而非丢弃）。用户裁定：**"放宽 ① 吧，这个只是作为一个 baseline，所以细节不重要，你自主决策即可"**。
- **选项与权衡**：
  - 选项 1 **只放宽 MPC 侧**（桥接输出 `|ed_mod| > 1`）：不动 D-RL，但制造**新不对称**（MPC 带宽 > D-RL 带宽），与 ADR-016 "不失公允"口径冲突 ⇒ 否。
  - 选项 2 **保持 0.5、仅在论文声明**：省一次重训，但把"作者自己的 baseline 被自己的接口卡住"留在审稿人视野内（strawman 反质疑），且四分之一的请求交付失真 ⇒ 否。
  - 选项 3 **全局放宽为全幅 `ed_mod_coef = 1.0`**【**选此**】：`ed_mod ∈ [-1,1]` 恰好覆盖全部可达差（`|Δ| ≤ 1.0`）⇒ 桥接零截断；**两个通道（MPC 与 D-RL）权限依旧完全相同**（对称，不是只放宽 MPC）。
- **决策**：
  1. `MultiLocoController.get_action_decomposed` 的 `ed_mod_coef` 默认值 **0.5 → 1.0**。这是全仓**唯一改点位**（无任何调用方显式传该参数）⇒ 训练与评估同时生效，不存在"训练按 A、评估按 B"。
  2. **带宽只由控制器默认值唯一定义**：`evaluate_decompose.ED_MOD_COEF` 从**硬编码镜像常量**改为 `inspect.signature(...).default` 派生 —— 消灭 LRN-20261001-017 同族的"两处并行演化 ⇒ 静默失配"。
  3. `build_metadata` 新增键 `ed_mod_coef`（**动作空间语义**：换值即换策略含义，同一 ckpt 行为不同）⇒ 历史运行可比对。
  4. **不改** `accel_lo = -0.75`（ADR-022 未裁决项③(a)）：它是**控制器自身**的制动深度参数，且 0.75 m/s² 电制动已大于最陡 −10‰ 的重力分量（≈0.098 m/s²），物理上不是瓶颈 ⇒ 保持原值并在此**登记为已声明差异**（规则层 ED 可达 1.0 vs NMPC 期望 ED ≤ 0.75）；若日后要彻底对齐另立 ADR。
- **后果 / 待办**：
  - ⚠️ **动作空间语义变更 ⇒ 按旧带宽（0.5）产出的 D-RL 训练与评估数值对新口径失效**。本次已**主动停掉** seed0 长训（PID 673，ep55/1400，elapsed 5h22m）并按新口径**重启**（新输出目录 `adr023_1400ep_seed0`）；旧目录 `adr021_1400ep_seed0` 的 55 集产物**原样保留**（不覆盖、不删除），按"旧带宽口径、待重跑"标注。
  - `P0 三行基线`、`AB 通道裁定（--mask_lever ab）` 等基于**旧 ckpt + 旧带宽**的结论一并作废，随 A/B/C/D 重训后的复核同批重做（见 `docs/logs/progress/PROGRESS_2026-10.md` 长久计划）。
  - 放宽的是**决策可见的动作范围，不是安全边界**：安全仍由 SafetyLayer（ETCS 限速/防追尾）、车钩力安全层（`enforce_coupler`）、`_coupler_throttle_scale`、AB 充风门与单步并发门共同约束。
- **验证（实跑）**：`evaluate_decompose --mode mpc --mpc_type nmpc --max_steps 300 --n_seed 1` ⇒ `桥接越权请求 **0** 步·机车`（改前 455），其余指标几乎不变（`reward +2221 / peak 318kN / viol 0 / band 100% / meanED 0.500 / 末速 73.4km/h / 求解 69ms 均值 / fail 0`）；定向测试 **39 passed**；全量回归与 `check_agents_links.py` 见 `DIAGNOSTICS_2026-10.md`「放宽-2026-10-02」。
- **相关**：ADR-022（其未裁决项③(b) 由本 ADR 裁决）、ADR-021（reward / 信用视界改造，动作语义按其口径继续）、ADR-009.1（decompose 动作结构）、ADR-016（Regime A 不失公允口径）；`DIAGNOSTICS_2026-10.md`「放宽-2026-10-02」；`LEARNINGS.md` LRN-20261001-017（同族：镜像常量 / 跨通道语义搬迁）。

## ADR-024 ED 调制带宽回退为半幅（`ed_mod_coef` 1.0 → 0.5）：放宽对 MPC 无收益、对 RL 有害 - 2026-10-02

- **状态**：决策（**覆盖式修订** ADR-023 决策 1「带宽 0.5 → 1.0」；ADR-023 决策 2/3/4（派生常量、metadata 键、`accel_lo` 保持）**继续有效**，不回退）
- **背景**：ADR-023 放宽带宽的唯一动机是消除 NMPC 桥接的"越权请求"截断（455→0，已达成）。但随后**完整剖面 A/B 实测**显示该放宽**得不偿失**：
  1. **对 MPC 无可用收益**：53km 完整剖面（36000 步）MPC 裸跑 `reward −813 642 / band 61.98% / 求解 fail 1936`，加规则内层护盾（M3，`--mpc_inner_rule_cyclic`）后 `fail 1936→0`、ATP 事件 3.94M→622k、band 61.98%→71.04%，但 `reward −3 635 838`、末速 40.5 km/h（擦下限）—— 两种配置**都远弱于规则基线**（D-Rule `+92 950 / band 97.28%`）。⇒ 放宽带宽并未让 NMPC 变得可用；"越权请求归零"只是观测指标改善（且 MPC 细节按 ADR-023 原话"不承担立论"）。
  2. **对 RL 明确有害**：除 `ed_mod_coef` 外**完全同构**的两次长训 A/B 对照 —— 旧口径（0.5）ep51–55 `peak 826–906 kN / viol 0` **连续零破线**；新口径（1.0）同区间 `peak 1188–1390 kN / viol 327–694`。新 run 的四次 53km 长程评估仅 ep150 一次达标（`viol 0 / band 99.9% / 末速 68.0`），ep50/100/200 均不达标，ep200 末速崩至 **30.3 km/h**（远低于下限 40）⇒ 训练**振荡不稳**。根因：`ed_mod = 1.0` 允许策略**整幅撤销规则层的 ED**（Δ=−1.0），在长下坡上直接击穿 1000 kN 底线。
- **选项与权衡**：
  - 选项 1 **保持 1.0 并继续长训**：给策略更长时间/更稳探索，但每次长程评估周期机时代价高，且 A/B 已显示结构性伤害（可整幅撤销 ED）而非随机波动 ⇒ 否。
  - 选项 2 **回退 0.5**【**选此**】：恢复 ADR-023 之前的稳定训练（旧口径 ep51 起连续零破线），代价 = NMPC 桥接重新出现 ~25% 越权截断（仅影响 MPC baseline 细节，不承担立论，已在 `DIAGNOSTICS` 记录为观测指标）。
  - 选项 3 **改成非对称**（RL=0.5、MPC=1.0）：再次制造通道不对称，违反 ADR-016 不失公允口径 ⇒ 否。
- **决策**：
  1. `MultiLocoController.get_action_decomposed` 的 `ed_mod_coef` 默认值 **1.0 → 0.5**（仍是全仓唯一改点位；`evaluate_decompose.ED_MOD_COEF` 与 `metadata.ed_mod_coef` 均**派生**，自动跟随，无需手改）。
  2. **保留 ADR-023 的两项结构性改进**：派生常量（消灭镜像常量失配）+ metadata 键 `ed_mod_coef`（动作空间语义可比对历史）。
  3. **保留** `accel_lo = -0.75` 与"MPC 期望 ED 上限 0.75 < 规则/RL 可达 1.0"这一**已声明差异**（ADR-023 决策 4 不变）。
  4. 「桥接越权请求」计数**保留为观测指标**（不再作为调整带宽的依据）；MPC 主表行评估时如实记录，论文中不作 strawman 讨论。
- **后果 / 待办**：
  - ⚠️ **动作空间语义再次变更 ⇒ 一切按 1.0 口径产出的 D-RL 训练/评估数值对新口径失效**。本次已**停掉** `adr023_1400ep_seed0` 长训（ep205/1400，elapsed 14h20m）并按 0.5 口径**重启**（新输出目录 `adr024_1400ep_seed0`）；`adr023_1400ep_seed0` 与 `adr021_1400ep_seed0` 产物**原样保留**（不覆盖、不删除），分别标注"1.0 口径、已回退""0.5 口径、旧 reward/结构"。
  - 主表两行 baseline（D-Rule / MPC）在 0.5 口径下的数值**待与新 ckpt 同批重跑**（本次 `_adr023_*` 结果按"1.0 口径"存档，可作 ADR-023 宽带的对照证据）。
  - M3 消融（MPC + 规则内层护盾）结论**不受本回退影响**：它测的是 MPC 是否缺内层护盾，与新 ckpt 无关，结论可留用（`fail 1936→0`、ATP 事件降 6×，但更保守、末速擦下限）。
- **验证（实跑）**：定向测试 **39 passed**（`test_metric_accounting` / `test_fleet_decompose` / `test_nmpc_controller`，含饱和计数测试按 0.5 口径重写为"U=−0.4 不越界 / U=−0.75 越界"二态对照）；全量回归与 `check_agents_links.py` 见 `DIAGNOSTICS_2026-10.md`「回退-2026-10-02」。
- **相关**：ADR-023（其决策 1 由本 ADR 覆盖，决策 2/3/4 保留）、ADR-022（未裁决项③(b) 的完整轨迹：0.5 → 1.0 → 0.5）、ADR-021（reward/信用视界，不受影响）、ADR-016（不失公允口径）；`DIAGNOSTICS_2026-10.md`「放宽-2026-10-02」「冒烟与基线-2026-10-02」「回退-2026-10-02」；`LEARNINGS.md` LRN-20261001-017。

<!-- 该文档整理/压缩于 2026-10-01 -->

## ADR-025 训练震荡根因修复（AB 新增源否决覆盖 90s 滞后 + ValueNorm 指数遗忘 + KL 早停判据标准化） - 2026-10-03

- **状态**：决策（代码已落地 + 回归通过 + **沙盒 80 ep 验证：震荡消除、完整剖面达标**）
- **背景**：`adr024_1400ep_seed0`（ed_mod_coef=0.5 口径）长训至 **ep341** 呈现**严重震荡且越练越差**，已按用户裁定**停训**（优雅 SIGINT，ep340 ckpt 保留）。日志量化（682 条回合记录）：
  - 干净回合（viol=0）占比 **62%(ep0-49) → 22%(50-99) → 16%(300-341)**；峰值>1200kN 占比 34%→**63%**。
  - `value_norm.std` 在 **ep50 前后从 ~4118 阶跃到 ~11515，此后不再回落**；KL 早停几乎每回合触发。
  - 坏回合特征：pkCpl **1.6~1.8 MN**、viol 2~4 万、`gap_min` 出现**负值**（物理上不该发生）⇒ 单回合回报 ≈ **-34000**。
- **根因（三条，按因果顺序）**：
  1. **激励不对称（上游）**：速度带正奖励稠密（领航列 **+6.0/步**），车钩力项权重仅 **0.2**、超限项封顶 **-12/步** ⇒"压着 1000 kN 上限换速度带"仍是局部最优，RL 缺"守线"梯度（继承 `诊断-2026-10-01` 断点 1，未治本）。
  2. **坏模式自我强化（下游直接机制）**：一次暴力 AB 爆发 → 极端负回报 → **P(S|G) 双峰** → 全程 Welford 的 `ValueNorm` 尺度被早期极端回报**永久抬高** → 归一化失真 + KL 早停常态化 → 策略更新被压制、退不出坏模式 → 脏回合占比随训练上升。
  3. **动作权限（触发源）**：`SafetyLayer.ab_new_source_veto` 的预测式时域取 **"列长/波速≈6s"**（波到达时间），而实测 **AB 首现→车钩力首破 ≈90.1s** 是**力建立滞后**，两者被混同 ⇒ 预测式 horizon 过短，拦不住滞后峰值（安全层只钳"指令"、不撤已建立 AB 源，故滞后峰值照冲）。
- **决策（三项最小改动）**：
  1. **AB 新增源否决覆盖真实滞后**（`src/safety_layer.py`）：新增物理参数 `coupler_veto_lag_s=90.0`（新增源→峰值建立滞后），预测式 `horizon = lag_s/dt`（取代"列长/波速"）；预测式需 **≥max(30s, 半个时域)** 历史才启用（防短历史噪声被 90s 外推放大成"全禁 AB"）。`coupler_veto_lag_s=0` 回退旧口径。反应式阈值 `0.6`、预测式 margin `0.9` **不变**。
  2. **`ValueNorm` 支持指数遗忘**（`src/algorithms/mappo_agent.py`）：`ValueNorm(decay=...)`，每次 update 先把历史有效样本数乘 `decay`；agent 默认 `value_norm_decay=0.98`（半衰期≈34 次更新）。`decay=1.0` = 旧全历史 Welford（零回归）。
  3. **KL 早停判据标准化**（`src/algorithms/mappo_agent.py`）：`approx_kl` 由 `mean((Δlogp)²)`（**平方差**、非 KL、量纲随 log-prob 尺度漂移）改为标准 PPO 一阶估计 **`mean(Δlogp)`**（近似 KL(π_old‖π_new)）；阈值语义 `target_kl*1.2` 不变。
- **刻意不做**：① **不动奖励权重**（激励侧"贴上限跑"的治本留待第二步，避免一次改太多、丧失因果归因）；② **不从 RL 收走 AB 动作维度**（ADR-021 已裁定不在重训前砍动作空间）；③ 不做任何"布尔 debug 开关"，沙盒以**独立剖面 + 独立配置**承载。
- **验证（实跑）**：
  - 全量回归 **`tests/` 244 passed**（含 `test_safety_layer` / `test_ab_refill_and_safety_authority` / `test_grade_profile` / `test_per_agent_critic` / `test_metric_accounting`）。
  - 否决行为差异（合成上升峰值 100→500 kN @1000 N/步，当前 500 kN 未到反应式 600 kN 阈）：**旧口径预测式 veto=False，新口径 veto=True** ⇒ 新闸门确实更早封住滞后峰值。
- **后果 / 待办**：
  - ⚠️ 训练效果**尚未验证**：须按主口径重跑并**监控干净率轨迹**（ep50/ep100 应与旧 run 的 22%/16% 对照改善）；若仍震荡，进入奖励侧修改（第二步）。
  - 新增**训练方法调试沙盒**剖面 `shuozhou_real_53km_slice16k`（53km 的 21.06–37.02km 切片≈15.7km，物理/编组/安全层与主口径一致）与配置 `configs/experiments/_debug_train_method_slice16k.yaml`。⚠️ **纪律：沙盒只作方法迭代，结果不得进正文主表**（ADR-017 §3）。
  - 沙盒**不缩短单集窗口**（保持 curriculum ≤1200 步=120s ≥90s 滞后）：否则 90s 滞后峰值不出现，测不到真机制。故沙盒的加速来自"更短的完整剖面评估（12000 vs 36000 步）"，非单集。
- **相关**：ADR-017（训练/评估时域，沙盒纪律依据）、ADR-018（AB 减权限，本 ADR 修其预测时域口径）、ADR-021（信用分配/reward 定位，"不动奖励"的依据）、ADR-024（被停训的口径）；`DIAGNOSTICS_2026-10.md`「停训-2026-10-03」。

## ADR-026 编队间距奖励改"ATP 对齐两段式"（贴安全底线跑、间距尽量小） - 2026-10-04

- **状态**：决策（代码已落地 + 单测/形状核对通过；**训练效果待沙盒 A/B**）
- **用户目标（原话）**："保证车钩力不破线的同时，运输效率尽量大，也就是说维持一个安全高效的间距，间距小但是不至于触发 ATP。"
- **背景（实测，同剖面 15.7km 切片）**：RL(best ep80) 最小列距 **19.0 m**、列距误差 80.3/357.2 m，**且峰值(880>788)、band(93.12%<99.78%)、末速(49.3<55.4) 全面输给规则基线**（规则最小列距 87.4 m）⇒ RL 的调制**把间距搞坏**，非场景问题。
- **根因（代码级）**：旧间距奖励 = `+1.0·exp(-(ge/140)²)` 小高斯丘（对固定 VCTS 200 m 双向惩罚）+ `max(-2(80-gap)², -200)` **饱和**势场 + 一次性 `-10` 碰撞项。缺陷：① **无"贴紧"奖励**（200 m 目标与"越小越好"相悖）；② **危险区无梯度**（gap≤70 m 后恒为 −200）；③ 间距权重（≤1.0/对）远小于速度带（6.0/列）。
- **关键事实**：ATP 对间距的判据**不是固定距离，是 ETCS 制动曲线**——后列须在追上前列尾前降到前列当前速度（`train_fleet_env.py:503-508` 注入 `EbdTarget(kind='gap')`），边界 = `EtcsBrakingCurve.braking_distance`（含制动建立期 + 坡度）。
- **决策**：
  1. **d_safe(t) = ETCS 制动距离**（`TrainFleetEnv._atp_safe_gap` 复用 `etcs_curve.braking_distance`）——**奖励底线与 ATP 介入线同源**，"小但不触发 ATP"逐字兑现。
  2. **效率目标 `d_eff = GAP_EFF_MARGIN(1.1)·d_safe`**（10% 裕量，用户选定）。
  3. **效率项** `+GAP_EFF_W(3.0)·max(0, 1-(gap-d_eff)/GAP_EFF_SCALE_M(150))`：gap≥d_eff 时越接近 d_eff 越高，再大衰减到 0。
  4. **危险项** `-GAP_DANGER_W(60.0)·((d_safe-gap)/d_safe)²`，`gap<d_safe` 时生效、**不封顶**（取代旧 −200 饱和）。
  5. `REWARD_SCHEMA` → `'v3-atp-aligned-gap'`；保留硬安全层（ETCS EBI / min_gap / 车钩钳制）与车钩力机制（ADR-021 超限项**不动**）。
- **文献依据**：Guo2025 式5（安全距离随速度动态变化）／Zhang2021（设点 + 越界悬崖式奖惩）／Hua2024 式2（平滑跟踪项 + 独立防撞项）。已登记 `docs/REFERENCE_INDEX.md`。
- **验证（已做）**：① 定向 `pytest` **44 passed**（`test_coupler_reward_overlimit` 断言同步 v3）；② 奖励形状核对（stub `d_safe=100`，相对 gap=110）：gap 120→+2.8、200→+1.2、≥260→0、90→−0.6、50→−15.0、10→−48.6 ⇒ 效率项单调递减、危险项陡且**不封顶**，符合设计。
- **未决 / 待办**：⚠️ **训练效果待验证**：同配置同 seed 的沙盒 A/B（旧 v2 奖励 80 ep vs 新 v3 奖励 80 ep），判据 = **最小列距贴近 d_safe 且不低于、band 不掉、峰值 ≤1000、且三项 ≥ 规则基线**。reward 语义变更 ⇒ 旧 ckpt 全部失效（须重训）；沙盒结果仍**不得进正文主表**（ADR-017 §3）。
- **相关**：ADR-017（沙盒纪律）、ADR-021（车钩力超限项，本 ADR 不动）、ADR-025（同期稳定性修复）、ADR-018（列距为编队底线指标）；`DIAGNOSTICS_2026-10.md`「沙盒结果-2026-10-04」。

## ADR-027 ATP 制动不可被车钩力缓和放掉（安全层规则重排） - 2026-10-04

- **状态**：决策（代码已落地 + 定向回归通过 + 全量 **245 passed**；**沙盒训练效果待验证**）
- **用户质疑（原话）**："负间距是什么意思？追尾了？ATP 干什么吃的"／"改成CTCS的ATP会改善这个问题吗？不能追尾啊，这证明ATP没有多大作用"
- **背景（实测）**：v3 间距奖励沙盒（`_debug_gapv3_slice16k`，80 ep）ep21–24 `gap_min` 64/155/147/54 m 好转，但 **ep25 仍出现 `gap_min −53 m` + 单回合 R −9,185,419 + vstd 17105** ⇒ v3 降低了负间距频率、**未根除**，与 ADR-025 的"坏模式自我强化"同一签名。
- **根因（代码级，`src/safety_layer.py` `protect()`）**：规则施加顺序 = ETCS（规则0）→ 反应式超速（规则1）→ 车钩力缓和（规则2）→ 间距（规则3）。规则 2 在 `coupler_override='release'`（fleet 子环境默认、未显式传参）下把制动**钳回 0**；因它在 ETCS **之后**，会把 ATP 刚下的制动**放掉**。形成**自毁闭环**：
  后列刹不住逼近前列 → 列间受压车钩破 1000 kN → 车钩力规则 release 放掉 ETCS 电制动（AB 紧急建立需 ~10 s）→ 后列在下坡失去即时制动继续下探 ⇒ **间距穿负**。
- **澄清（换 CTCS 解决不了）**：CTCS-2/3 与 ETCS 的 ATP 同族（目标距离制动曲线 + SBI/EBI 介入），换标只换参数不换机制；问题不在制式，在**本实现的规则优先级**。
- **决策（最小改动：规则施加顺序 = 优先级）**：`protect()` 改为 **A 车钩力缓和 → B 间距防挤压 → C 反应式超速 → D ETCS（前瞻）**；后施加者用 `np.minimum` 覆盖前者 ⇒ **ETCS 制动最后施加、不可被放掉**。规则语义/阈值/`coupler_override` 行为**均不变**（唯一变化 = ATP 制动不再被覆盖）。
- **刻意不做**：① 不改 `coupler_override` 默认值（Layer-1 单列 release 语义保留；单列无 ETCS 目标 ⇒ 行为零变化）；② 不改 ETCS 曲线参数/建立期假设；③ 不动奖励。
- **验证（已做）**：
  - 定向回归 `tests/test_safety_layer.py::test_safety_atp_brake_not_released_by_coupler_rule`：ETCS EBI（目标 50 m）+ 车钩 1200 kN + 默认 release ⇒ 断言紧急制动**保留**（`corrected ≤ -0.9`），且两条规则均命中。
  - 全量 `tests/` **245 passed**（既有 `test_safety_coupler_force_limit_blocks_braking_release_default` 仍通过：无 ETCS 时 release 语义不变）。
- **待办 / 验证**：沙盒重跑 `_debug_gapv3_atpfix_slice16k`（同配置同 seed）监控 `gap_min<0` 是否归零、vstd 是否不再被单回合放大；判据 = 与 v3 基线对照 + 峰值/band/最小列距**三项 ≥ 规则基线**。
- **相关**：ADR-025（同期稳定性，同一"坏模式自我强化"签名）、ADR-026（间距奖励）、ADR-018（断面力口径）、ADR-017（沙盒纪律）；`DIAGNOSTICS_2026-10.md`「负间距根因-2026-10-04」。

### ADR-027 修订（2026-10-04 同日）—— 原"自毁闭环"根因假设被证据推翻

- **证据（逐位一致）**：修复版沙盒 `_debug_gapv3_atpfix_slice16k`（同配置同 seed + 新安全层）跑出的 ep20/ep25 与修复前**逐位一致**：
  - ep25 修复前/后均为 `R -9185419 | pkCpl 880kN | viol 0 | loss 1.743 | vloss 1.742 | vstd 17106 | gap_min -53m`；
  - ep20 修复前/后均为 `R -2961 | pkCpl 846kN | viol 0 | loss 3.421 | vloss 3.411`。
- **推论**：这两条负间距轨迹**从未走到"车钩力规则放掉 ATP 制动"的代码分支**（否则重排必然改变动作、轨迹不可能逐位相同）⇒ 原"自毁闭环"根因**不成立**。
- **保留**：规则重排（A 车钩→B 间距→C 超速→D ETCS）+ 回归单测**保留**——ATP 优先级语义更正确、且**零回归**（245 passed）；但**不得**再宣称它"解决了负间距"。
- **修正后的致因链**：负间距回合 R≈-9.18e6 的真正放大器是**间距危险项在穿透时退化为"米²"**（`over` 分母塌缩），见 **ADR-028**。负间距**本身**（虚拟穿透）为何发生仍**未决**。

## ADR-028 间距危险项穿透炸裂修复（`d_safe→0` 使 `over` 退化为"米²"） - 2026-10-04

- **状态**：决策（代码已落地 + 定向回归通过；**沙盒重跑待验证**）
- **背景（实测）**：`_debug_gapv3_atpfix_slice16k` ep25 `gap_min −53 m` + `R −9,185,419` + `vstd 17105`；ep26–45 vstd 仅从 17k 缓降到 ~10.5k。该单集巨负值比正常回合（+3000~+7000）大 **3 个数量级** ⇒ 污染 ValueNorm（ADR-025 的 `decay=0.98` 不足以快速回落）⇒ 后续数十集 advantage 被压缩、训练停滞。
- **根因（代码级，`src/environments/train_fleet_env.py` `_calculate_reward_decomposed`）**：
  - `_atp_safe_gap(i)` 在 `lead_tail <= head`（即 `actual_gap<=0`，穿透）时**恒返 0.0**；
  - 危险项原式 `over = (d_safe − actual_gap) / max(d_safe, 1.0)`；`d_safe=0` ⇒ 分母 = **1.0 米** ⇒ `over = |actual_gap|`（穿透**米数**）⇒ `over²` 是"米²"，`−60·53² ≈ −1.7e5/步`；
  - 单步穿透持续 ~54 步即 ≈ −9.18e6，与实测 ep25 回报**量级吻合**。
  - 本质 bug：`over` 本应是**无量纲比值**（0~1+），分母塌缩到 1.0 m 时退化成米。
- **决策（最小改动）**：危险项分母加固定参考尺度 `GAP_DANGER_REF_M = 100.0`（m）：`denom = d_safe if d_safe > 1.0 else GAP_DANGER_REF_M`。**非穿透路径（d_safe>1）行为逐位不变**；穿透时 `over` 保持无量纲、量级有界（53 m ⇒ over=0.53 ⇒ ≈ −16.9/步）。
- **schema**：`REWARD_SCHEMA` `'v3-atp-aligned-gap'` → **`'v4-atp-aligned-gap'`**（reward 语义在穿透路径改变 ⇒ 按 ADR-026 同款纪律，旧 v3 结果与新 run 不可直接比较）。
- **刻意不做**：① 不改 `GAP_DANGER_W`（危险项仍陡、保留"不封顶"精神，只是不再无量纲炸裂）；② 不引入 reward clipping（治标，且截断真实大惩罚梯度）；③ 不动 ADR-026 效率项与硬安全层。
- **验证（已做）**：定向回归 `tests/test_train_fleet_env.py::test_fleet_gap_danger_penalty_bounded_on_penetration`（两对 53 m 穿透 ⇒ 断言 `reward > −3000`；修复前 ≈ −3.4e5）。
- **待办 / 验证**：沙盒重跑监控 —— `gap_min<0` 时单集 `|R|` 是否回到 ~1e4 量级、`vstd` 是否不再阶跃到 1e4+。
- **未决（另案）**：负间距**本身**（虚拟穿透）为何发生——ADR-027 的权限假设已排除，仍需定向诊断（加载 ckpt 复现 ep20/ep25，逐步记录 ETCS 是否介入 / 制动是否被放掉 / 速度-坡度-间距趋势）。
- **相关**：ADR-026（间距奖励）、ADR-025（ValueNorm 遗忘）、ADR-027（本 ADR 即其修订指向）、ADR-017（沙盒纪律）；`DIAGNOSTICS_2026-10.md`「负间距根因-2026-10-04」。

## ADR-029 虚拟穿透根因修复：牵引必须进入安全层 + EBI 紧急不被动作 AB 源压过 - 2026-10-04

- **状态**：决策（代码已落地 + 定向回归通过 + 全量 **248 passed** + 定向压测探针由穿透转安全；**沙盒重跑待验证**）
- **背景（未决问题）**：ADR-027 的"自毁闭环"假设被逐位一致证据推翻后，负间距**本身**（虚拟穿透）为何发生仍**未决**。本轮以**定向压测探针**（单列 decompose，合成更慢前列，gap0=300 m，−12‰ 陡坡，80→54 km/h，全长 3000 步）复现并定位根因。
- **决定性证据（三档后列动作对照，同场景）**：

  | 后列动作 | 最小间距 | 穿透 | EBI 步数 |
  | --- | --: | :--: | --: |
  | 全牵引 `[-1,0]` | **−65.3 m** | **是** | 2316/3000 |
  | 惰行 `[0,0]` | +82.5 m | 否 | 1354/3000 |
  | 全制动 `[1,-1]` | +192.2 m | 否 | 205/3000 |

  ⇒ **牵引是唯一穿透因子**；EBI 已触发（2316 步）却压不住间距 ⇒ 怀疑"安全层无法取消牵引"。
- **根因（代码级，`src/environments/train_env.py` `_step_decomposed`）**：原投影把**牵引动作映射为 0**（`proj_throttle[loco] = -max(act[k,0],0)`，牵引仅取负深度）⇒ **牵引从不进入安全层**，与 `protect()` 约定（`>0`=牵引、`<0`=制动）不符。后果：安全层规则 A(车钩力缓和)/B(间距防挤压)/D(ETCS EBI) 声称的"抑制/禁止加速"对牵引**全部落空**——EBI 触发时列车仍满牵引，"边牵引边紧急制动"，下坡重力+牵引共同加速 ⇒ 虚耦合穿透。
- **次因（同源缺陷）**：`step_vehicles_ed_ab` 中 **`ab_sources` 优先级高于 `ab_command`**（`train.py:556-559`）⇒ 动作已发 AB 源（MIN/SERVICE）时，EBI 的紧急升级被**静默丢弃**，紧急制动降级为动作档位。
- **决策（最小改动，3 处编辑，均在 `_step_decomposed`）**：
  1. `proj_throttle` 改为**带符号**投影：牵引以**正号**进入安全层（`>0`=牵引），使规则 A/B 能置 0 取消、规则 C/D 能用 `np.minimum` 覆盖为制动；制动/ED 深度逻辑不变。
  2. ETCS EBI 触发时**清空 `ab_sources`**，只发车头 `ab_command=EMERGENCY`（沿波速传全列），确保紧急不被动作源压过。
  3. 安全层修正后的 `proj_throttle` **回写** `throttle`（`min(throttle, max(proj,0))`）与 `ed_throttle`（`min(ed_throttle, max(−proj,0))`）——牵引被安全层压到 ≤0 时 `throttle` 必须同步归零，否则牵引绕过安全层。
- **刻意不做（延后，先验证再定）**：① EBI **无迟滞 latch**（chattering 可能在撤销步 release 刚下的 AB，建立期 4.68 s 建不满）；② EBI **不强制把 ED 打满**（现 `min()` 只封顶不加深）。两项待沙盒重跑判据决定是否追加。
- **验证（已做）**：
  - 定向回归（`tests/test_fleet_decompose.py`）：`test_etcs_ebi_cancels_traction_and_forces_emergency`（满牵引+极近慢目标 ⇒ `throttle.max()≤0` 且 `ab_command==EMERGENCY`）、`test_etcs_ebi_emergency_overrides_action_ab_sources`（动作发 SERVICE 源 ⇒ 紧急压过、`ab_sources` 清空）。**2 passed**。
  - 压测探针重跑（同场景）：全牵引档 **−65.3 m → +75.4 m**（穿透=否）；惰行 +82.5 m、全制动 +192 m 行为不变（零回归）。
  - 全量 `tests/` **248 passed**（编队路径 `TrainFleetEnv._step_decomposed_fleet` 经子环境 `decompose` 委托到本路径，修复对训练生效）。
- **待办 / 验证**：沙盒重跑 `_debug_gapv4_*`（或 v3 同配置）监控 `gap_min<0` 是否归零、vstd 是否无阶跃；判据 = 与规则基线对照 + 峰值/band/最小列距三项 ≥ 规则基线。
- **相关**：ADR-028（穿透放大器，本 ADR 修其**上游成因**）、ADR-027（权限假设被推翻，本 ADR 为真正权限根因）、ADR-026（间距奖励）、ADR-017（沙盒纪律）；`DIAGNOSTICS_2026-10.md`「负间距根因-2026-10-04 · 定案（ADR-029）」；`src/environments/train_env.py` `_step_decomposed`、`tests/test_fleet_decompose.py`。

### ADR-029 验证结果（2026-10-04 同日）—— 训练级确认根除虚拟穿透

- **运行**：沙盒 `_debug_gapv5_adr029_slice16k`（与 v3/v4 **同配置同 seed 0**，仅含 ADR-029 src 修复）；启动器 `scripts/launchers/launch_debug_gapv5_adr029_seed0.sh`，日志 `outputs/logs/diagnostics/log_debug_gapv5_adr029_slice16k_seed0_20261004.txt`；**80 ep / 183.8 min**。
- **判据一（穿透根除，决定性）**：**全 80 集 `gap_min<0` 出现 0 次**（最小 `gap_min` = **46 m @ep33**）。对照 v3/v4 修复前同 seed 对应回合：**ep20 −7 m → +166 m；ep25 −53 m → +143 m**（ep22 +96 m、ep33 +46 m 等均正）。
- **判据二（vstd 不中毒）**：`vstd` 全程稳定在 **819→~2,105**（ep25 = 2,106），**无阶跃到 1e4+**（v3 曾阶跃 17,105）。
- **判据三（性能）**：best reward **9,015.77**、末段平均车钩力峰值 **859.9 kN**、末集 ep80 `pkCpl 1045kN / viol 1 / gap_min 105m`。
- **结论**：ADR-029 在**训练级**确认**根除虚拟穿透**（`gap_min<0` 由 v3/v4 的多回合转为 0）。**遗留（另案，非穿透）**：车钩力仍有零星破线（ep31 `pkCpl 1017kN / viol 2`、ep80 `1045kN / viol 1`）——属车钩力控制精度问题，与本 ADR 修的空间穿透不同轴。
- **仍延后未做**：EBI 迟滞 latch、EBI 强制 ED 打满（现只封顶不加深）——本轮 0 穿透说明现有修复已足够守间距，暂不追加。
- **证据边界**：沙盒（`slice16k`）为方法迭代，按 ADR-017 §3 **不进正文主表**；主口径 53km/1400ep 复核仍需另跑。

## ADR-030 诊断方法定调 +「改法须文献对齐」：AB 充风计时进观测（替代拉长窗口）；车钩力 claim 收窄 - 2026-10-07

- **状态**：决策（原则固化 + 代码已落地 `obs_dim 11→12` + 定向回归 32 passed；冒烟运行中；**主口径复核未做**）
- **背景（为什么"诊断了很多轮仍无结论"）**：把责任归到**方法论**，不是缺第 N 个改法：
  1. **进攻方向选错**：为覆盖 AB 最小充风 222 s 的长滞后，一直在**拉长单条 rollout 窗口**（1200→2500/3000 步），而这是最易溃散的一条路；
  2. **多变量同改**：ADR-021/025/026/027/028/029 每轮把"奖励 + 安全层 + ValueNorm"一起动，**无法归因**；
  3. **无可信基线**：不知道 3 seed 的正常波动带宽，"改好/改坏"分不清信号与噪声。
- **决策（三条原则，写死以后照做）**：
  1. **改法必须文献对齐**：动代码前先在文献里找**同一失效模式的解法**，再落地；禁止"先改再看"。
  2. **单变量 + 受控基线**：固定配置；一次只改**一个**变量；改动前后须能对同一症状指标比较。
  3. **不 overclaim**：立论表述必须与文献实况一致（见下"claim 收窄"）。
- **落地（本轮唯一变量）**：把 **AB 充风计时编码进观测**，替代"拉长窗口"——
  - `train_fleet_env._get_obs_decomposed` 新增 `obs[a, 11] = clip(距上次 AB 释放的充风时长 / ab_min_refill_s, 0, 1)`；`obs_dim 11→12`（`src/environments/train_fleet_env.py` L320 / L670-674）。
  - **文献依据**：Wang2026（IET ITS，重载长大下坡分层 RL）把**累计缓解时间 t_r** 与最大车钩力 f_c 编进状态（`Wang2026_hierRL_fulltext.txt` L631），Si2025（Dueling DQN）状态含 AB 阶段、Zhang2024 约束最小充风时间——即**学界用"状态编码"而非"拉长窗口"处理长时制动滞后**。
  - 口径 = 把 222 s 长时约束做成**可观测量**，让策略在**短窗（≤1200 步，ADR-017 §1）**下即可感知，避免为它拉长 horizon。
- **claim 收窄（防被审稿人一击即破）**：
  - 不能说"文献都忽略车钩力"。**Wang2026（2026）已在单列重载长大下坡 RL 中显式含车钩力**（安全限值 1100 kN，进奖励与状态）；**Song2026 的多列虚拟编组 Tube-MPC 显式含车钩力约束**（±1500 kN，峰值 330.4 kN）。
  - 真正的空白仍是 **"多列群组 × 车钩力 × MARL"** 的交集（Wang2026 单列、Song2026 是 MPC 非 MARL）；立论应表述为"把凭证从单列挪到多列群组"，而非"别人不管车钩力"。→ 待办：`RESEARCH_POSITIONING.md` §1.2 补 Wang2026/Song2026 两条限定。
- **文献对齐的改进项候选（下次单变量对照用）**：
  - MARL：① AB 历史/计时进状态（本 ADR，已落地）；② 序列/预测模块替代长窗口（Hu2026 的 Mamba 状态预测，针对长序列依赖）；③ 分层 / 空间分段（Wang2026）；④ 课程式奖励权重 + 优先经验回放（Hu2026）。
  - MPC 基线：① 车钩力显式进代价与约束函数（Song2026）；② Tube/补偿器抗 AB 时滞（Song2026）；③ 循环制动 GA 寻优作额外对照（He2025，车钩力降 21–23.9%）。
- **验证（已做）**：`tests/test_fleet_decompose.py`（形状/取值域）、`test_train_fleet_env.py`、`test_train_env.py` **32 passed**；冒烟（`--episodes 2`，输出重定向 `outputs/smoke/_smoke/adr030_*`）运行中。
- **刻意不做**：本轮**不动**奖励、安全层、地平线（保持单变量）；受控基线（3 seed + 统一症状口径）待本变量冒烟通过后另立规格。
- **相关**：`DIAGNOSTICS_2026-10.md`「文献对齐-2026-10-07」（逐篇差异与可借鉴项，append-only）；ADR-017（训练时域 ≤1200 步）；ADR-021（车钩力进目标的口径）；`src/environments/train_fleet_env.py`、`tests/test_fleet_decompose.py`；文献 `docs/papers/02_rl/Wang2026_hierRL_fulltext.txt`、`Song2026_TubeMPC_fulltext.txt`、`Hu2026_PMMASAC_fulltext.txt`、`He2025_CyclicGA_fulltext.txt`、`Si2025_DuelingDQN_fulltext.txt`、`Zhang2024_QLearning_fulltext.txt`。


## ADR-031 车钩物理口径切换：容嘉欣2025 图4(b) 查表 + 速度法 sign(Δv)（废止 Stribeck 解析式）；step_vehicles 积分统一 Newmark - 2026-10-12

- **状态**：决策（已落地：`coupler.py` / `train.py` / `params.py` / `nmpc_controller.py` 改完；车钩专项 51 测试 + 全量回归通过；曲线对照与开环对照已归档出图；**旧 checkpoint 重评未做**）
- **背景（两轮外部反馈）**：导师①"车速完全不符合预期，震荡太厉害"→ 开环对照（`verify_rong2025_openloop.py`）判别锅在控制器；②"装载缓释曲线也是错的"→ 定量诊断（`DIAGNOSTICS_2026-10.md`「修复-2026-10-11」）出旧模型根因：`tanh(s_dv/0.05)` 方向因子 × Stribeck 幅值**双重削减**，准静态 0.01 m/s 下摩擦只剩 19.7%，迟滞环面积仅为文献 1/5.3（23193 vs 62091 kN·mm）。
- **决策**：经用户确认，换用学姐推荐的**容嘉欣2025《更大牵引质量重载列车动力学建模与仿真分析》机械 52(7):57-64 图4(b) 货车 MT-2** 口径：
  1. **fl/fu 数字化查表**（400dpi 渲染 + 网格标定，读数误差 ±30 kN；fl(83mm)=2270 kN 锚定 MT-2 额定阻抗）；
  2. **速度法选支**：f0=(fl+fu)/2，f = f0 − sign(s_e·Δv)·(fl−fu)/2（加载→fl、卸载→fu、Δv=0→f0）；摩擦幅值不随速度衰减，只由方向选支（`dir_sm = tanh(s_e·dv/ε)` 平滑近似）；
  3. `friction_v_eps` 0.05→0.002（准静态 0.01 m/s 即 99.99% 分支分离）；NMPC 侧 `v_eps = max(ε, 0.05)` 下限保护 IPOPT。
- **连带修复（数值稳定性，唯一真 bug）**：`train.py::step_vehicles` 旧半隐式 Euler（dt=0.1）在新模型 0–10mm 段局部斜率 ~43 kN/mm（旧线性 18.9）下车钩链振荡指数发散（`test_grade_updates_with_position` 实证：3 步撞刚性限位爆炸）→ 改为 **≤0.01s 子步 + Newmark-β 隐式积分**，与 `step_vehicles_ed_ab` 同源，消除两条积分路径的稳定性差异。
- **测试基准重标定（3 项，均为新物理真实响应，非回归）**：
  - S4：−6‰ 缓坡缓解峰值 1248 kN = fl(47mm) 查表值（旧 659 kN 是 Stribeck 衰减失真产物）→ 断言 1000→1300 kN；
  - L1：拉钩力 1847/1553/1349 kN **反单调**（弱制动→缓解拉伸行程大→查表 fl 高段），旧"单调递增"是旧 Stribeck 模型标定 → 保留"峰值出现于缓解段"机理断言（L3）+ 量级区间 400–2200 kN；
  - decompose：缓解后 −2‰ 坡度 + Davis 阻力净减速 ≈ −0.01 m/s² 为真实物理 → 改"速度不塌缩（v>20 m/s）+ 缓解 15s 钩力 <300 kN"双断言。
- **验证**：装载缓释曲线对照（分支分离 772.4 vs 文献 772.5 kN；迟滞环 61894 vs 62091 kN·mm = **1.00×**，最大偏差 加载 20.9/卸载 7.9 kN）；容嘉欣图8/图9 开环对照重跑（归档 `rong2025_openloop_20261012_001654`）；全量 `pytest tests/ -q` 除既有 `outputs/deprecated/results_mpc_baseline/` 未登记外 **0 失败**。
- **影响与待办**：**旧 checkpoint 在新物理下数值不可直接引用**（两侧物理同源铁律），重评另案（用户已同意"随后"）；S4 主表"缓坡不超限"的 claim 措辞需按 1300 kN 新口径复核（实车 1000 kN 含液体缓冲器因素，仿真器纯 MT-2 摩擦缓冲器）。
- **相关**：`DIAGNOSTICS_2026-10.md`「诊断-2026-10-11-外部反馈两问」「修复-2026-10-12-装载缓释曲线」；ADR-011（MT-2 统一，不变）；ADR-018（断面力口径，不变）；`REFERENCE_INDEX.md` 容嘉欣2025 条目 + `docs/refs.bib` `rong2025_heavyhaul_dynamics`；产物 `outputs/sim_validation/figures/mt2_coupler/`、`outputs/sim_validation/phys_validation/mt2_load_release_cmp_20261012_001039/`。

## ADR-032 立论重构：废止"免重辨识成本"claim，改押"编队上下文协同增益"；主表四行（含 NMPC） - 2026-10-12

- **状态**：决策 + 已落地（`RESEARCH_POSITIONING.md` §1.6 覆盖式修订；`AGENTS.md` / `rules/EXECUTION_RULES.md` 免重辨识节 / `knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` / `REPRODUCIBILITY.md` 指针同步；`tasks.md` #9 关闭）
- **背景（grill-me 拷打会话，2026-10-12，用户亲自处决旧 claim）**：
  1. **成本差不可量化**：标定成本"人天清单表"无可靠可引出处；且**坡度图纸天然先于线路运营存在**（不存在"先通车再补测坡度"），同门指出 MPC 本无"缺坡度数据"问题——免重辨识的事实前提不成立；
  2. **叙事不算学术贡献**：省工程标定功夫是工程收益，不构成 research claim；
  3. ADR-016 删除 Regime B 后，claim 失去"MPC 不重辨识失配"这一（本就）不占篇幅的支撑，仅剩的成本叙事也塌了。
- **决策**：
  1. **废止** ADR-014/ADR-016 的"免重辨识成本"主 claim，连带废止 §1.6「标定成本量化口径」口径 1–4（口径 4 本就"不做"）。
  2. **新主 claim（M1，唯一必做）= 编队上下文协同增益**：面向长大下坡多列重载列车群组，**以编队为上下文**的机车级 MARL 协同调制，相比**列车独立决策**（编队上下文遮蔽消融组，新增训练）与 **D-Rule**，显著改善列距误差（spacing error）与速度带一致性，车钩力 ≤1000kN 落地率不劣化。
  3. **主表四行**：D-RL（独立）/ D-RL（formation）/ D-Rule / **NMPC**。NMPC 进表依据：① 领域标准方法（本地库先例 = Zhang & Zhuan 2014 ECP-MPC 开山、Lu2025 多机车协同 NMPC〔本项目基线来源〕、Yang2025 朔黄 NMPC 循环制动同场景、Liu2022 ATO）；② 导师点名。**Regime A 逐线公平标定协议（ADR-016）与 NMPC 唯一基线（ADR-022）不变**，但 NMPC 行**不承载 claim**——claim 证据来自消融列。同类论文调研佐证：同域重载/列车 RL 四篇（Zhang2024/Si2025/Wang2026/Hu2026）均不比 MPC；比 MPC 的先例 = Guo2025（道路车队，其场景标准控制器即 MPC）。
  4. **证伪与止损**：独立组先 **1 seed 冒烟**，编队增益（列距/速度带）不显著即止损（转降级策略：改 claim 或换对照），不烧满 5 seed 预算。
  5. **辅证储备（不入本轮 claim）**：**M2** = 跨线零微调 + 车辆参数变化泛化轴（`long_downhill_20km/35km` 剖面就绪后并入；导师范畴）；**M3** = 分层架构安全段（ATP 缺口 1/2 **主训练开跑前一次修**，见 `LITERATURE_FINDINGS.md` §4.3；架构叙述、不承载 claim）。
  6. **达标口径**：spacing error **±5%** / velocity error **±2%** 借 Hu2026（`Hu2026_PMMASAC_fulltext.txt:1234`）；主表安全指标 = ATP 触发次数（口径 SSOT = `LITERATURE_FINDINGS.md` §2）。
- **保留不变**：编队三底线（多列编队 + 车钩力 ≤1000kN + 安全列距）、单套 formation-aware RL 落位（ADR-013）、Regime A 公平标定（ADR-016）、NMPC 唯一基线（ADR-022）、D-RL 跨线严格零微调协议（降为 M2 储备）、安全不归功 MARL（ADR-014/021）、断面力口径（ADR-018）、训练/评估时域三维度（ADR-017）。
- **相关**：ADR-014（旧 claim 源头）、ADR-016（免重辨识 reframe + Regime A，协议部分仍生效）、ADR-022、ADR-013、ADR-030（claim 措辞收窄）；证据调研 = 2026-10-12 会话对比设计调研（本地 10 篇精读 + 网络 5 源）。

## ADR-033 真空白表述精确化 + Wang2025 归组修正 + 禁用"绝对首创" - 2026-10-13

- **状态**：决策 + 已落地（`RESEARCH_POSITIONING.md` §1.2 表行 28/30 与收窄注 33/35、`AGENTS.md` 立论段、`PROJECT_PIPELINE.md` 立论条 覆盖式修订）
- **背景（2026-10-13 首创性质疑会话，用户要求"只搜几个关键词"核验）**：
  1. 用户担心"多列群组 × 车钩力 × MARL 真空白"被夸大——做编组的工作物理模型里可能考虑车钩力但不写进 RL 目标；
  2. 5 组关键词网络检索 + 本地库一手反查，核验中发现 **§1.2 表自相矛盾**：行 28 把 Wang2025 与 Zhang2024/Liu2021 并列写"明确忽略车钩力"，但 `REFERENCE_INDEX.md:37` 与 `DIAGNOSTICS_2026-10.md:136/178` 一致记 Wang2025（ICIRT, DOI 10.1109/ICIRT66379.2025.11216684）车钩力**已进 reward 多目标**（拉 −9.64%/压 −28.77%）；
  3. 原文核对：那句 "interaction forces between cars are not taken into account" 仅出自 `Zhang2024_DQN_CyclicBraking_Downhill.txt:153` → **行 28 属误列**。
- **核验命中（边界全景）**：
  - **Song2026 MAPPO**（宋宗莹等，中国科技论文在线，`03_formation/Song2026_MAPPO_HeavyHaulGroup.html`）：**多列群组 + MARL**，但车钩力**不进奖励/指标**（奖励 = 势场安全引导 + 速度同步 + 牵引能耗；页面全文无"车钩/coupler"）→ **最接近的对手**；
  - Song2026 Tube-MPC：多列 + 车钩约束，但 MPC 非 RL；Wang2025 ICIRT / Wang2026 / Tang2020：车钩进 RL 目标，但单列；
  - 网络新初筛（未精读，标待核）：IEEE 11487264（虚拟耦合 MAPPO 制动）、MDPI Electronics 15-01823（高速虚拟耦合 MASAC）、IEEE 11245469（单列车厢级势场+DRL）——均无"多列+车钩进 RL 目标"证据。
- **决策**：
  1. **Wang2025 ICIRT 从"忽略车钩力"组移至边界组**（单列、车钩进 reward），引用误列修正；Liu2021 无本地一手，标注保留按同组引用；
  2. **真空白精确化为 "多列群组 × 车钩力进 RL 目标 × MARL"**（原 "× 车钩力 ×" 未区分"物理建模"与"进 RL 目标"，会被 Song2026 MAPPO 这类工作顶破）；
  3. **论文措辞纪律：禁用"绝对首创"，写"据系统检索未见"**（检索无命中 ≠ 不存在，证据纪律）；已知边界四篇（Wang2025/Wang2026 单列、Song2026 Tube-MPC 非 RL、Song2026 MAPPO 车钩不进目标）在 §1.2 主动引用划界；
  4. **安全三层归因维持不变**（ADR-014/021）：底线 ≤1000kN = 安全层（不归功 MARL）；MARL 安全价值 = 峰值更低 + 安全层介入频率更低（可量化，进消融对比）；列距/速度带 = 编队上下文 + MARL（主 claim 领域）。
- **相关**：ADR-030（claim 收窄源头）、ADR-032（主 claim）、ADR-014/021（安全归因）。

## ADR-034 论文对比体系定稿：三范式定义 + 主表重构（NMPC 退表 / Formation-MPC 进表）+ 不可主张清单 + 三项不加 + H1–H3 预注册 - 2026-10-13

- **状态**：决策 + 已落地（`RESEARCH_POSITIONING.md` §1.6 覆盖式修订、`AGENTS.md` 规范性问题段同步）
- **背景（grill-me 拷问会话续，2026-10-13，用户多轮挑战立论漏洞）**：
  1. 用户三连问："标准 RL 为什么做不到？其他虚拟编组论文怎么可能没有编队观测？我们是应用还是改进标准算法？"——暴露"标准方法"无定义、"唯一差别是编队观测"站不住；
  2. 一手核验：Wang2026 全文（动作空间 L660-690 / 奖励 L708-715 / 1100kN 三处措辞 L22/L1203/L1315）、刘博阳2022 信息卡、Zhang2024 约束集、Hu2026/Zhang2021 贡献段；
  3. 用户纠正两处我的错误：①"MPC 逐线标定=部署负担"违反 ADR-032 定稿（图纸天然存在）②"软通道无论文做硬机制"当**前人缺点**属拿我们的目标审判别人 = 稻草人；
  4. Wang2026 撞车发现：同 1+1 编组、同 ED 21 级离散 + AB 0/1 混合动作、同 f_c 进状态、同 AB 最小充风时间（已登记借鉴 Zhang2024）。
- **决策**：
  1. **"标准方法"= 三范式**（从事实文献推导，非主观定义）：①行业规则/驾驶规程（刘博阳2022 试闸判据 + 张二田2021 实测 + Zhang2024 循环制动血统）②模型优化（MPC/MILP：Fu2019 / Lu2025 / Song2026 Tube-MPC）③RL（单列 DQN/DDQN → 多列 vanilla MARL）。**"标准方法做不了"的精确表述**：不是算法不行，是四个场景硬需求（车钩硬底线 / 90s 充风时滞决策频率 / 编队上下文观测 / 异构动作）无一能被"原样泛化、零附加机制"满足。
  2. **主表重构（覆盖 ADR-032 决策 3 的"四行含 NMPC"）**：
     - **NMPC 退出主表**→ related work 文本，措辞"方法与场景不匹配，忠实复现不成立"（忠实复现解决不了本场景问题、改动则失去权威性——用户裁定自建变体无说服力）；
     - **新增 Formation-MPC 行**：following Song2026 虚拟编组 MPC 架构、**显式关掉车钩约束**（送编队自由度 = 防稻草人核心论据）；公允标定三条件 = 同仿真器 + 逐线喂坡度图纸（Regime A 公平标定协议，**非成本/劣势叙事**）+ 同档调参力度；**写作红线：只主张编队指标（列距/速度带）胜出，绝不主张车钩指标胜出**（他们缺的正是车钩约束，赢车钩是废话）；
     - **最终主表**：D-Rule / 单列 RL 范式行 / Formation-MPC / D-RL(formation) + **D-RL(独立) 消融列（claim 唯一承载）**；防守句式 "all comparisons hold the algorithm fixed to isolate the contribution of the formation-aware formulation"。
  3. **贡献表述去首创化公式**（四篇一手文献核验，无一篇用"首次/first/to the best of our knowledge"）："机制 + 与具体基线对照（Unlike / Compared to / 与XX基准相比）+ 量化收益"；ADR-033 决策 3（禁"绝对首创"、写"据系统检索未见"）不变。
  4. **Wang2026 撞车清单（不可主张，写作红线）**：机车级 ED/AB 分工、车钩进状态/奖励、AB 最小充风——**均不得写为创新点**；可主张 delta 收敛为两条 = **多列群组 MARL + 硬保证通道（安全层）**（与 ADR-033 真空白边界吻合）。
  5. **承诺等级论证的定位**：软承诺（"Simulation results demonstrate that..."——证据挂靠 runs：Wang2026 摘要/结果/结论三处均如此）vs 硬承诺（证据挂靠机制：约束写进优化 / 安全层 by construction）——**只用于解释我们自己为什么加安全层，不作前人缺点**（前人从未承诺硬保证，批评其"没机制"= 稻草人，用户裁定）。**前人缺点收敛为一条**：前人局限于单列场景，无人在多列车组层面处理车钩力（描述性空白，衔接 ADR-033）。
  6. **规则层定位与措辞**：血统 = 文献锚定（三把闸/试闸判据：刘博阳2022 §二、张二田2021；浅档分级对齐"最小常用制动"）+ 自研调参（ADR-026 原话）+ 三条闭环反馈分支（接近上限预缓和 / `SafetyLayer.protect()` / AB 禁新增源 veto）为我们所加；措辞只许 **"literature-anchored rule baseline"，禁 "industry standard"**。规则范式盲区的文献论据 = **刘博阳2022 §3**：三列车试闸判据全过、列尾压强差 8 kPa（司机不可感知），第一把闸缓解时最大拉钩力 742→1337 kN（+80%）——代理判据与车钩力真值之间的结构性盲区。
  7. **三项不加（实验裁剪）**：
     - **不做安全层关断消融**（用户否决）：规则层/安全层非贡献物，不证价值；纯 RL 直控 1439 kN 失败实证（`src/controllers/low_level_controller.py` L75-L79 注释）仅作架构动机文字；
     - **不加外部 MARL 算法行**：自建外部实现 = 稻草人风险（用户已用同一逻辑枪毙自建 NMPC 变体）；Song2026/Zhang2021 基线均为自己 vanilla 版或更弱方法，领域无外部算法行标配；防守句式替代，审稿人点名时 revision 补；
     - **不加单智能体参照行**：裸比混淆四变量（信息量 / 联合动作探索难度 / 奖励结构 / 网络容量），归因不干净；why-MARL 用结构性论证（分散执行可部署性 + 逐机车信用分配 + 规模可扩展性）；revision 预案同上。
  8. **分维度对比结构**：多列编队 × 车钩主表与单列车钩维度**分开，不跨维度合并**；**单列车钩附录 = 防御展品**（对照 Wang2026/Tang2020 软通道形态：f_c 仅状态编码 + reward 加权、无安全层；只作架构形态对照与承诺等级说明，**无胜负主张**）——防"你们单列车钩不如软通道方法"攻击（三篇编组论文基线全是算法，无人与单列比）。
  9. **H1–H3 预注册（预期效果可证伪化）**：**H1** formation 观测相对独立观测，列距违规/列距误差显著下降；**H2** 两组车钩超限 = 0 且 formation 峰值更低（MARL 安全价值 = 峰值更低 + 安全层介入频率更低，ADR-033 决策 4 口径）；**H3** 旅行时间/能耗不劣于 D-Rule（安全不以效率崩塌为代价）。达标口径 ±5%/±2% 借 Hu2026（ADR-032 决策 6 不变）。
  10. **写作组装项**：论文加"前人效果量化表"（Wang2026 1100kN/均值 72.82/−105.91 kN、Song2026、Hu2026、Zhang2024；数据已在 `REFERENCE_INDEX.md` 与 §1.2，纯组装活）。
- **保留不变**：编队三底线与单套 formation-aware RL 落位（ADR-013）、Regime A 公平标定协议（ADR-016，**成本叙事仍废止**）、断面力口径（ADR-018）、训练/评估时域三维度（ADR-017）、主 claim = 编队上下文协同增益 + 1 seed 冒烟止损（ADR-032）、真空白表述与安全三层归因（ADR-033）、受控超限项（ADR-021）。
- **相关**：ADR-032（主 claim 与四行主表的被覆盖方）、ADR-033（真空白边界 / 禁首创）、ADR-016（Regime A）、ADR-026（规则层自研调参出处）、ADR-013（两层 RL 废止背景）。

### ADR-034 补录（2026-10-13 同日）—— Song2026 MAPPO 全文入库，三项核验 + 决策 5 的动机锚升级

- **触发**：用户下载宋宗莹2026 原文全文 PDF（20 页，中国科技论文在线 DOI 10.61951/SciencepaperOnline.202605.0114），已重命名入库 `docs/papers/03_formation/Song2026_MAPPO_HeavyHaulGroup.pdf`（`.html` 保留为旧摘要页存档），三处登记（papers/README、REFERENCE_INDEX、refs.bib）同步。
- **一手核验（此前仅凭 HTML 页面，现升级为全文一手）**：
  1. **奖励 = 三段加权**（§2.2：cooperative tracking + safety potential field guidance + operational energy efficiency，式 6/7/8），**无任何车钩项**——"车钩力不进目标"由 PDF 全文坐实（中文"车钩"0 命中；safety reward = 势场 U(d)，只管间距）；
  2. **基线 = 标准 MAPPO 基准**（摘要"与标准的多智能体近端策略优化基准相比"），全文**无消融**（"消融"0 命中）、**无安全层**（"安全层"0 命中）——决策 7 中"领域无外部算法行/消融标配"的判断进一步坐实；
  3. **⚠️ 决定性发现（动机锚升级）**：其 Introduction 自述挑战 1 原文——*"classic RL relies on the 'soft constraints' of reward functions, **which cannot mathematically guarantee hard physical constraints such as coupler forces**. In exploration phases or Out-of-Distribution (OOD) scenarios, this can easily lead to prohibited actions, violating the 'Fail-Safe' criterion of industrial control."*
- **对决策 5 的影响（不推翻，升级）**：仍不将"软通道无硬机制"写作前人缺点（对方未作硬承诺），但**"硬保证通道"delta 的动机锚从"我方自述"升级为"最接近对手自述的领域公认挑战"**——论文写法：引 Song2026 自述挑战 1 作动机（引用其承认的 open problem，非批评其工作），再给我们的确定性安全层作答。**零稻草人风险**：对手论文自己说软约束不行，我们补硬机制 = 应答而非审判。
- **状态**：证据补录 + 登记完成；决策 1–10 均不变。

## ADR-035 研究对象编组对齐朔黄线实际运营：万吨首/尾 1+1 → 2 万吨头/中部 1+1（`20kt_1plus108_1plus108`）- 2026-10-13

- **状态**：决策 + 已落地（主训练 YAML、`RESEARCH_POSITIONING.md` §研究对象/§1.1/§1.4、`AGENTS.md`、`evaluate_decompose.py`、`test_physics_governance.py`、`physics_governance.py` 注释同步）
- **背景（学姐建议 + 调查核验，2026-10-13）**：
  1. 学姐意见 = "最好用现实中已经在运营的编组模式"；用户问"头尾 1+1 可以吗"。
  2. 调查结论（一手 = `张二田2021_朔黄2万t车钩力_fulltext.txt` + `Zhao2022` 全文 + `Zhang2024_DQN` 全文 §4.1 + 网络核实）：**朔黄线实际运营编组 = 头车 + 108 C80 + 中部车 + 108 C80 + 可控列尾（2 万吨「1+1」，2016 起常态化、破 10 万列）**；3 万吨「1+1+1+1」= 4 机车（头+中×2+尾，2025 常态化）。**"头尾双机车、无中部机车"的万吨编组在朔黄线无运营先例**（尾部补机仅见于宝成秦岭/嫩林线等区段临时加挂）。
  3. **同类论文编组逐位一致**：Zhang2024 DQN（"1 HXD1 + 108 freight cars + 1 HXD1 + 108 freight cars"）、Zhao2022（同型「1+1」）、张二田2021（实车同型）——我们原 `10kt_1plus1`（1+94+1 头尾）与全部对标文献不同构，审稿可质疑编组真实性。
- **选项与权衡**：① 每列 2 万吨头/中部（逐位对齐文献，立论 SSOT 研究对象改口径）② 保留万吨仅移机车到中部（改动最小但吨位仍无运营先例）③ 先冒烟后改文档。**用户拍板 = ①**。
- **结论**：主训练编组切 `consist_preset: 20kt_1plus108_1plus108`（预设已存在，`train_env.py:73`，原为编组规模效应验证而建）；每列 = 头/中部双机车（index [0,109]）+ 216 货车 ≈ 21976 t（与张二田实车 21600 t 同量级）；3 列群组 = 6 机车智能体不变（`loco_indices` 从编组定义动态推导，decompose/观测/奖励结构零代码改动）。
- **后果（⚠️ 执行影响，均待重跑）**：
  1. **旧 checkpoint 全部失效**（编组规模/观测归一化随编组变），主训练须重跑；YAML 其余参数（curriculum/γ/BC/long_eval）暂不动，冒烟若发散再按 ADR-017 调参纪律处理。
  2. **物理量级变化**：单列 2 万吨循环制动车钩力实测锚 = 均值 1021 kN / 峰值 1429 kN（张二田 S1）——预期超限频率上升，安全层介入更频繁；这反而**强化**"车钩力在长大下坡群组中不可忽略"的立论。
  3. **术语联动**：论文"1+1"从此**双义须区分**——单列内部 = 朔黄实际运营组合列车（头+中部机车）；列间 = 虚拟耦合群组（本项目编队对象）。
  4. `20kt_1plus1_validation`（赵紫宁参数版）保留作验证专用，不作研究对象；`10kt_1plus1` 预设保留（历史 runs 复现用），不再作主实验。
- **SSOT 联动**：`RESEARCH_POSITIONING.md` 研究对象行 / §1.1 / §1.4 已覆盖式修订（动机存本 ADR）；`AGENTS.md` 研究对象行同步；日志类（DIAGNOSTICS/PROGRESS/LEARNINGS 历史条目）按 append-only 不改。
- **相关**：ADR-009（智能体分解重构，1+1 起源）、ADR-013（RL 落位不变）、ADR-017（重训时域纪律）、张二田2021（编组与实车锚）、Zhang2024（对标编组）、Zhao2022（同型编组）。

## ADR-036 2 万吨车钩力指标档位化：1000（正常运行/优化目标）/ 1500（制动工况验收）/ 2250（安全硬顶） - 2026-10-14

- **状态**：决策 + 文档层已落地；代码门限（安全层 enforce、reward limit）为**待执行项**
- **背景**：研究对象切 2 万吨（ADR-035）后，原"车钩力 ≤1000 kN = 不可逾越底线"对 2 万吨长大下坡循环制动场景是否合适需复核。用户指出"指标须看编组与场景，不能直接和 Song2026 比"——**正确**：Song2026 用弹簧-阻尼钩缓模型（无 MT-2 迟滞/游间）、完整运行周期场景、编组参数不同源，其 ±1000 kN 只能作"文献存在以 1000 为控制目标"的事实背书，**不进指标论证链**。
- **证据结构（场景匹配一手源，全部为 2 万吨）**：
  1. **靳新元2018**（朔黄公司，2 万 t 动态试验，编组与 `20kt_1plus108_1plus108` 同款）§2.2.1 评定指标**分工况分档**：常用/全制动 ≤1500 kN；正常运行 ≤1000 kN；从控机车偏转角 ≤6°；安全性评定 ≤2250 kN。
  2. **张二田2021**（朔黄 2 万 t，19 趟）：长大下坡峰值均值 1021 / 最大 1429 kN，**11/19 超 1000 但 <1500**；≤−7‰ 缓坡全程 <1000（R3）。
  3. **王鼎2023**（大秦线 2 万 t，46 趟）：正常运行最大车钩力恒 < 安全限值 2250 kN。
  4. **Fu2019**：1000/2250（正常/紧急）两档，与靳新元分档同族互证。
  → 一致结论：**1000 kN 是正常运行档判据，不是制动工况判据；制动工况运营判据 = 1500 kN，绝对安全顶 = 2250 kN**（MT-2 钩缓饱和 2270 kN@83mm 为物理顶，与之吻合）。
- **选项与权衡**：① 维持 1000 全工况硬顶（比运营标准严；规则层应力窗实测峰 2000–4800 kN，−9.4‰ 循环制动下达不到，硬压只能牺牲速度带 → 速度带指标崩）② 弃 1000 只用 2250（安全叙事弱化、失文献可比性）③ **档位化**：1000 保留为优化目标/正常运行指标，制动工况验收改 1500，安全层硬执行顶格 2250（对齐运营标准 + 实车锚）。**用户拍板 = ③**。
- **结论**：指标论证链只锚 靳新元2018 + 张二田2021 + 王鼎2023 + Fu2019；Song2026 不进指标论证链，论文与其对比（Formation-MPC 行）须显式声明车钩模型/工况/编组差异。编队目标三件套措辞相应档位化，"≤1000 kN"表述必须带工况档限定。
- **后果（⚠️ 执行影响）**：
  1. **代码待改**（不在本 ADR 内执行；须与编队线负责人同步 + train.py 物理联审）：安全层 `enforce_coupler` 门限 1000→1500（制动工况）+ 2250 顶格；reward `peak_norm` 的 `coupler_force_limit_n` 常量与超限项阈值随之。**调整前训练/评估仍按旧 1000 门限跑，两档结果不得混比**。
  2. 单列车钩力训练计划验收线：≤900 kN（1000 留 10%）→ **≤1350 kN（1500 留 10%）**，同时报告 1000 档（正常运行目标）达成率。
  3. 论文措辞：不得暗示"2 万 t 实车制动恒 ≤1000"（张二田实车直接反证）。
  4. `RESEARCH_POSITIONING.md` §1.5（底线 + 车钩力定位）与 `AGENTS.md` 对应条目已就地修订（动机存本 ADR）。
- **SSOT 联动**：`RESEARCH_POSITIONING.md` §1.5；`REFERENCE_INDEX.md`（新增靳新元2018 行 + bibtex key + 三处登记）；`docs/papers/01_coupler_physics/靳新元2018_朔黄2万t长大下坡车钩受力.md`（新建卡）；`docs/refs.bib`（`jin2018_shuohuang20kt`）；`.trae/documents/single-train-coupler-rl-plan.md`（验收线）。
- **相关**：ADR-014（车钩力定位）、ADR-018（断面力口径）、ADR-021（超限非线性项）、ADR-035（2 万吨编组切换——本 ADR 为其指标配套）。


## ADR-037 废止 MPC"逐线重喂坡度图纸 + 在线标定 b0"对比协议（Regime A），对比口径改为同环境同数据同调参 - 2026-10-16

- **状态**：决策 + 文档层已落地（AGENTS.md / RESEARCH_POSITIONING.md §1.5/§1.6 / 
ules/EXECUTION_RULES.md / knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md / knowledge/TRAIN_DYNAMICS_KNOWLEDGE_BASE.md / REPRODUCIBILITY.md / docs/README.md / papers/LITERATURE_FINDINGS.md 覆盖式修订；历史日志 logs/progress/ logs/diagnostics/ ppt_talk/ 原样保留仅作历史）
- **背景（2026-10-16 用户裁定）**："MPC 每条线喂正确坡度图纸（逐线重喂 grade_at + 在线标定 b0）"这类表述**已被证实是错误观点，极易误导**，须全仓剔除而非仅改单个文档。ADR-032 已证伪其前提（坡度图纸天然先于运营存在，MPC 本无"缺坡度数据"问题），但 Regime A 协议文字本身（ADR-016）仍残留在立论/执行/知识库多处，本轮一并废止。
- **决策**：
  1. **废止 Regime A 协议本身**（ADR-016），不再有"逐线重喂 grade_at/在线标定 b0/逐线公平标定"任何协议或表述；"免重辨识成本"叙事维持 ADR-032 废止状态（不复活）。
  2. **当前 MPC 对比口径**：所有方法共用同一仿真器、同一环境与坡度数据、同档调参力度；坡度是 MPC 预测模型的**固有输入**（=命令+g·坡度+b0，图纸天然先于运营存在），既不作为"给足信息的优势"也不作为"重标定的劣势"叙事。
  3. **D-RL 跨线严格零微调**（"no fine-tuning on target line"）不变，作为 M2 储备协议继续有效。
  4. **历史不追改**：logs/progress/、logs/diagnostics/、ppt_talk/report_*/OUTLINE.md 等历史/演示产物按 append-only 保留原文字；仅当前立论与执行口径文档覆盖式修订。
- **后果**：EXECUTION_RULES.md 第 4 条"protocol 标注 re-identification"的标注要求随协议废止不再执行；MPC 基线代码 NMPCController 的 grade_at 读入行为不变（本就是固有输入），仅文档口径变更，**无代码改动**。
- **相关**：ADR-016（被本 ADR 废止）、ADR-010（Regime A/B 原出处）、ADR-032（成本叙事废止，前提证伪）、ADR-034（Formation-MPC 公允三条件中的"逐线喂图纸"表述由本 ADR 修正）。

## ADR-038 主对比表移除"单列 RL 范式行" - 2026-10-17

- **状态**：决策 + 文档层已落地（RESEARCH_POSITIONING.md §1.6 / AGENTS.md / docs/tasks.md / docs/杂项 两份对位文档覆盖式修订或加注；历史日志 logs/ 原样保留仅作历史）。
- **背景（2026-10-17 用户裁定）**：ADR-034 主表含"单列 RL 范式行"（预期 = 按 Zhang2024 论文设计在本仿真器上实现的单列 RL）。用户裁定移除，理由：本项目并未复刻该文献实现；若以自研网络逐列单独训练充当该行，本质 = 本方法拆掉协同成分，与 D-RL(独立) 消融列高度重复（一个遮编队观测、一个连训练都分开），**行标签与实现对不上，比少一行更糟**；与 NMPC 退表同理，自建变体无说服力。
- **决策**：
  1. **主表结构改为**：D-Rule / Formation-MPC / D-RL（formation）+ **D-RL（独立）消融列（claim 唯一承载，不变）**——由四行降为三行 + 消融列。
  2. **文献单列 RL（Zhang2024 / Liu2021 / Wang2026 等）降为 related work 文本**：只作范式描述与边界对照（措辞纪律沿 ADR-030/034："据系统检索未见"、不可主张清单不变），不占主表行、不作为可比基线实现。
  3. **RL 范式的现场代表 = 本文 D-RL 自身**；why-MARL 仍用结构性论证（ADR-034 三项不加不变）。
  4. **历史不追改**：logs/progress、logs/diagnostics、杂项讨论记录等历史/流水产物按 append-only 保留原文字；仅当前立论与口径文档覆盖式修订。
- **后果**：H1–H3 预注册、防守句式 "all comparisons hold the algorithm fixed..."、Formation-MPC 写作红线（只主张编队指标）均**不变**；对比实现工作量减少（无需实现单列 RL 行）；**无代码改动**。
- **SSOT 联动**：`RESEARCH_POSITIONING.md` §1.6（主表结构 / 主 claim 基线列举 / 主对比结构三处）；`AGENTS.md` 主表条目；`docs/tasks.md` 第 9 条；`docs/杂项/项目介绍和问题简述.md`（主对比行）；`docs/杂项/文献整理_论文方向讨论_20261016.md`（追加注记）。
- **相关**：ADR-034（原主表结构，被本 ADR 部分修订）、ADR-032（主 claim 不变）、ADR-030（文献边界措辞不变）、ADR-034 NMPC 退表裁定（同一逻辑：自建变体无说服力）。

## ADR-039 主研究编组改为三列万吨级1+0单元 - 2026-10-17

- 用户确认：每列1机车+108货车，三列共3个机车智能体；覆盖ADR-035的当前研究对象，保留历史两万吨试验。
- 预设 `10kt_1plus108`：沿用当前188t机车、100t货车参数，每列10988t，109辆；不是精确10000t，也不声称车型参数已与文献逐项对齐。
- 当前主配置：`configs/experiments/formation_ed_ab_3train_1plus108.yaml`。旧1+0的100节预设和两万吨配置保留，不改变其语义。
- 49.6km线路、单套formation-aware机车级ED/AB架构保留；新结果与旧两万吨资产隔离。旧6智能体权重不可直接作为新3智能体模型恢复。
- 继承的初速、充风时间、课程参数、安全门限均非新编组已验证结论；不按吨位自动缩放门限。先做单列、三列原生接口与底层规则验证，再训练。本文决策不证明该编组符合实际运营许可。


## ADR-040 万吨三列方案车钩力统一验收指标恢复1000kN - 2026-10-17

- 用户明确要求“指标换回1000kN”；覆盖ADR-036在当前ADR-039研究方案中的1500kN制动验收口径。
- 当前主配置 `formation_ed_ab_3train_1plus108.yaml` 显式设置 `env_cfg.coupler_force_limit_n: 1000000.0`，避免依赖默认值。该值传至列内环境、机车控制器、奖励归一化和超限统计；断面力绝对值峰值按1000kN验收，超过即未达标。
- 不再将1350/1500kN作为当前方案的通过标准。不额外引入900kN强制验收线；预留裕量若作诊断须另行注明。
- 本次改变验收指标，不将紧急保护触发阈值自动改为1000kN；紧急保护与验收是不同语义。安全层存在不代表1000kN已得到数学或实验保证。
- 旧两万吨配置、原始结果与历史档位原样保留，仅作历史，不能据其峰值声称当前方案通过。当前万吨三列效果须重新验证。

## ADR-041 实验矩阵单列维度全线移除（单列车钩附录废止 + 单列 RL 训练线终止） - 2026-10-18

- **状态**：决策 + 文档层已落地（RESEARCH_POSITIONING.md §1.6 / AGENTS.md / docs/tasks.md / HANDOFF_2026-10-17.md P3 加注 / `.trae/documents/single-train-coupler-rl-plan.md` 头部标终止；历史日志 logs/ 与 ADR 原文 append-only 不改）。
- **背景（2026-10-18 用户裁定，承接 2026-10-17 学长指导）**：学长指导第 6 条明确"三列必须基于群体跑（要基于定义），**没有必要做单列 RL**"；第 8 条指出应关注**群组运行的协同优势**而非车钩力单列表现。ADR-038 已移主表"单列 RL 范式行"，但实验矩阵仍残留两处单列项：① ADR-034 决策 8 的"单列车钩附录（防御展品）"；② 单列车钩力 RL 训练任务线（`.trae/documents/single-train-coupler-rl-plan.md`，其定位"充当主表单列 RL 范式行 + 与队友编队策略拼接"已被 ADR-038 与学长指导双重否定）。用户裁定：单列的东西全部移出实验矩阵。
- **决策**：
  1. **单列车钩附录（ADR-034 决策 8 防御展品）废止**：论文不再设"单列车钩维度"分册；对"单列车钩不如软通道方法"类攻击的防线改为 related work 文本（承诺等级说明，沿 ADR-034 决策 5 口径：软/硬通道只解释自家架构）+ 不可主张清单，不占实验与篇幅。
  2. **单列车钩力 RL 训练线终止**：`single_20kt_coupler_rulecal.yaml` 不再作 RL 训练入口（`run_training.py` 单列开训不再执行）；该线两个既有目的（充当单列 RL 范式行 / 单列策略与编队策略拼接）均不成立——编队上下文由 formation 主线一体承载（ADR-013），单列 RL 无落位。
  3. **明确保留（非实验矩阵项）**：**单列场景作为规则层标定试验台**（`rule-layer-operating-calibration-plan.md` P0–P3、A–AG 轮继续有效）——被标定的列内规则循环制动为编队线共用资产，标定属工程前置非论文实验；`single_20kt_coupler_rulecal.yaml` 保留为该标定专用配置（三列 1+108 方案的对应配置见 ADR-039 的 `single_10kt108_coupler_rulecal.yaml`，以队友落地为准）。
  4. **不变**：文献单列 RL = related work 文本（ADR-038）；D-RL（独立）消融列 = 多列独立决策，非单列，不变；H1–H3、防守句式、Formation-MPC 红线不变。
- **后果**：对比实现工作量进一步减少（无单列 RL 训练、无单列附录）；HANDOFF_2026-10-17 P3 待办中"single_20kt 开训实测"一项作废，P2 规则层标定达标后的下一 RL 训练 = formation 主线（三列 1+108，ADR-039）；**无物理与代码改动**（配置文件保留，仅用途降级）。
- **SSOT 联动**：`RESEARCH_POSITIONING.md` §1.6（分维度对比结构句覆盖修订）；`AGENTS.md`（最新 ADR 指针 + 主表条目补注）；`docs/tasks.md` 第 9 条；`docs/HANDOFF_2026-10-17.md` §6 加注；`.trae/documents/single-train-coupler-rl-plan.md` 头部标终止。
- **相关**：ADR-038（主表移除单列 RL 行，本 ADR 为其收尾）、ADR-039/ADR-040（三列 1+0 编组与 1000 kN 验收，本 ADR 落地时已合入 develop）、ADR-034（决策 5/8，被本 ADR 部分修订）、ADR-013（唯一 RL 落位=formation-aware，本 ADR 的立论依据）。

## ADR-042 废除独立消融列，核心命题改为相对传统基线的编队指标收益 - 2026-10-19

- **状态**：决策 + 文档层已落地（`RESEARCH_POSITIONING.md` §1.6/§1.5 覆盖修订、`AGENTS.md`、`docs/PROJECT_PIPELINE.md`、`docs/杂项/项目介绍和问题简述.md`、TRAIN_ENV_SAFETY / MPC_BASELINE 知识库、`docs/rules/EXECUTION_RULES.md`、`docs/REPRODUCIBILITY.md`、`ppt_talk/midterm_20261018/OUTLINE.md`；历史日志与旧版 PPT 归档不改）。
- **背景（2026-10-19 用户拍板）**：原核心 claim"编队上下文协同增益"（ADR-032）以 D-RL（独立）消融列为唯一证据承载。用户裁定废除独立消融，理由：① **真实运营场景不存在"三列群组各自独立运行"的工况**——虚拟编组的业务前提就是协同运行，独立组不是真实可对照的运行模式；② 独立消融把研究命题强行从"多列协同控制优于传统方法"扭到"编队信息增益分解"，偏离工程命题、说明不了核心问题。同期实验矩阵最终版确定：主对比场景**物理关闭车钩力**、只比编队指标；基线明确为 Tube MPC（Song2026 管式预测控制架构，即 ADR-034 之 Formation-MPC 的具体形态，车钩约束显式关闭）；跨线泛化升格为正式组别。
- **决策**：
  1. **废除 D-RL（独立）消融列**：退出实验矩阵，不再作为 claim 证据；观测屏蔽的代码能力保留（工程开关），不进论文主实验；被审稿人要求时的回应预案 = "真实运营无此运行模式，对比聚焦传统基线横向比较"（结构性论证，revision 预案，不作主表行）。
  2. **核心 claim 覆盖修订**：由"编队上下文协同增益（消融承载，ADR-032）"改为**"相对传统基线的编队指标收益"**——formation-aware 机车级 MARL 相比规则基线（D-Rule）与 Tube MPC，显著改善列距保持与列间速度差收敛；车钩力 ≤1000 kN 由安全防护架构保证，**不作对比胜出主张**。
  3. **主对比场景物理关闭车钩力**：三方法在关闭车钩力物理的同一剖面上只比编队指标（列距、列间速度差）；车钩力验收由本方法安全架构（规则循环制动 + 安全防护逻辑）与前期方案 49.6 km 全程评估（峰值 956 kN，须带"前期方案"标注，ADR-039 隔离令）承载，不进主对比评估。
  4. **跨线泛化升格正式组别**：训 49.6 km → 测 35 km（域外真实剖面），本文方法严格零微调（原 M2 储备并入矩阵）。
  5. **H1–H3 预注册覆盖**：H1 = 主对比列距保持优于两基线；H2 = 列间速度差收敛优于两基线；H3 = 跨线泛化性能保持（劣化有界）。原 ADR-034 的 H1（formation vs 独立）/H2（车钩超限对比）随消融废除一并废止。
  6. **证伪与止损更新**：废止"独立组 1 seed 冒烟"条款；新止损 = 主对比不优于规则基线时，先迭代规则层参数与奖励设计再重评。
  7. **"三项不加"沿革**（ADR-034）：安全层关断消融、外部 MARL 算法行、单智能体参照行仍不加，登记 revision 预案。
- **后果**：对比实验工作量下降（少一组同规模训练/评估）；claim 证据结构简化为"与两类传统基线对比 + 跨线保持"；"编队上下文"保留为方法设计概念（观测与 formation-aware 命名不变），不再作增益分解主张。
- **SSOT 联动**：`RESEARCH_POSITIONING.md` §1.6（覆盖修订）/§1.5（主对比结构、主指标）/§1.4 研究问题句；`AGENTS.md`（MPC 对比口径行 + 车钩异构行）；`docs/PROJECT_PIPELINE.md`；`docs/杂项/项目介绍和问题简述.md`（实验矩阵表 + 核心观点）；`docs/knowledge/TRAIN_ENV_SAFETY_KNOWLEDGE_BASE.md`、`docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md`；`docs/rules/EXECUTION_RULES.md`；`docs/REPRODUCIBILITY.md`。
- **相关**：ADR-032（旧 claim，被本 ADR 覆盖）、ADR-034（主表结构/H1–H3，被本 ADR 覆盖修订）、ADR-037（MPC 公允三条件，继续有效）、ADR-039/ADR-040（编组与 1000 kN 验收，继续有效）、ADR-041（单列维度移除，本 ADR 延续其矩阵收敛方向）。

### ADR-042 附段（2026-11-14 17:37 owner 拍板，2026-11-18 补落痕）：主对比被控对象改 MT-2，"物理关闭车钩力"改述为"控制器侧关闭车钩模型"

- **背景（一手实测，判死依据）**：Tube MPC 按决策 3 在 `--coupler zero`（零阻抗）下跑不通——零车钩短窗中机车-货车组速度差最低 **−23.6 m/s**（列车解体），600 步实际轨迹的 SLSQP 成功率仅 **2.9%**（平均 5.86 次多起点/步）；车钩阻抗置零后机车与其货车组之间不再有有效头距约束，被控对象在物理上散开，MPC 的误差状态与列间包络同时失去前提。`outputs/results/mpc_baseline/tube_v3_zero_20261114` / `_r2` / `_r3` **三投全无 `result.json`**（红线 2/5：不得引用）。
- **决策**：
  1. **MPC 主对比改用 MT-2 被控对象**：三方法（D-Rule / Tube MPC / D-RL）在同一 MT-2 物理、同一剖面上对比，列车不解体，"同仿真器同物理"的同源性自动成立（ADR-037 公允三条件不破坏）。
  2. **MPC 仍然不建模、不约束车钩力**——关闭的是**控制器侧的车钩模型**，不是物理。决策 3 原文"主对比场景**物理关闭车钩力**"自此一律改述为"**控制器侧关闭车钩模型**"；论文与 ADR 引用旧句式时须带本附段。
  3. **车钩主张仍不进主表**（决策 2 的"只主张编队指标、绝不主张车钩胜出"、决策 3 后半"车钩力红线由安全架构单独承载"均不变）。MT-2 下读到的车钩力仅作物理诊断，metadata 已显式标记 `coupler_reporting = mt2_physical_diagnostic_not_mpc_claim`。
- **未变**：决策 1（废独立消融）、决策 4（跨线泛化）、决策 5（H1/H2）、决策 7（三项不加）；本附段只替换主对比场景的车钩口径描述，不改实验矩阵结构。
- **后果与同步留痕（2026-11-18）**：`RESEARCH_POSITIONING.md` §1.5/§1.6、`PROJECT_PIPELINE.md`（顶部横幅 + §0.2 口径纪律第 2 条）、`REPRODUCIBILITY.md`、`docs/杂项/项目介绍和问题简述.md`、`docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md`（§1 与新增 §10）逐处改述；`DECISIONS.md` 其余历史 ADR 正文与历史诊断日志按 append-only 原则**不篡改**。
- **正式 MPC 对照行**：`outputs/results/mpc_baseline/tube_v3_mt2_20261114_r2/`（2026-11-14 18:10 完成，2467 决策步跑满 `full_route=true`）——peak **1384.6 kN** / band **96.31%** / `rear_end_steps` **789**（物理穿透）/ 头距误差均值 140.1 m、峰值 359.0 m / 末速 59.4 km/h / SLSQP 成功率 100%（6.17 ms/步）。**该是"对照行"不是"通过行"**：peak 高于规则基线 1294、band 低于 100%、且出现无碰撞模型下的列间穿透。数字口径、`rear_end_steps` vs `viol` 语义分家、作废产物清单 → `MPC_BASELINE_KNOWLEDGE_BASE.md` §10。
- **相关**：ADR-042（本附段替换其决策 3 的场景描述口径）、ADR-033/034（不比车钩写作红线，继续有效）、ADR-037（公允三条件）、ADR-062（NMPC 代码删除，与本附段无关）、`MPC_HANDOFF_2026-11-14.md`（原始记录，内容已全量迁入 `MPC_BASELINE_KNOWLEDGE_BASE.md` §10 后按「阅后即删」删除；基线版原文 `git show 65db1bf:traffic_rl_project/MPC_HANDOFF_2026-11-14.md`，其 §0 复核段未提交、只以 §10.2–§10.5 形态留存）。

## ADR-043 编队奖励重构 v6：13 项收敛为 6 个文献槽位，删车钩均值项 - 2026-10-20

- **状态**：决策 + 文档层落地（本 ADR / `knowledge/TRAIN_ENV_SAFETY_KNOWLEDGE_BASE.md` §4/§6 / `REFERENCE_INDEX.md` / `logs/diagnostics/DIAGNOSTICS_2026-10.md`）；代码改动（`src/environments/train_fleet_env.py` + 2 测试文件）随本 ADR 同批落地。
- **背景（2026-10-20 用户拍板）**：编队线奖励经历次训练事故补丁累积至 13 项，远超同类编队 RL 文献（本地 8 篇 + 网络补 5 篇精读，普遍 3–5 项目标项，约束下沉动作空间/安全层）。用户要求按文献槽位收敛。**Wang2026 一手 PDF 复核结论**：其车钩项 `Rf = −exp(−f_c,max/F_c,max)` 原文确为如此（此前"疑 OCR 漏 `(1−)`"的判断被一手证据推翻），该式 `f` 越小罚越重、单调方向与"车钩力约束"目的相反，**不可照抄**。
- **决策**：
  1. **速度槽**：领航列带内由"中心峰 `+6·(1−0.9δ)`"改**平顶 `+5`**（对齐 Zhang2024 式22 `Rd=+5`）；带外比例罚与超速硬罚**保留不合并**——复核算得"并入"会把超速罚由约 −8.6 削至约 −3.6 /(m/s)，与 v1"贴上限超速"教训冲突。
  2. **跟随列槽**：相对速度镜像 + 绝对线速兜底保留（Guo2025 leader/follower 异构奖励有先例）。
  3. **间距槽**：效率项 + 危险项保留（ADR-026 两段式；形状与 Song2026 倒数势场、Hua2024 ReLU 近距罚同型）。
  4. **车钩槽**：**删均值项** `−0.2·mean(obs[:,5])`（无文献锚，且口径为每车净力 ≠ 断面力 SSOT）——**部分推翻 ADR-021"不动 mean 权重"**；峰值比项改 **`−w_f·(1−exp(−p̂))`**（取 Wang2026 式17 同型有界饱和形、修正其单调方向），与 ADR-021 超限项 `−6·min(p̂−1,2)` 并联。
  5. **删 a² 项**（原误标"舒适"）：文献一致用 `jerk²`，且 Song2026 明写 jerk 与车钩力变化率直接相关——jerk 是车钩力的代理，本项目已直接量测断面力车钩力，**不加 jerk**（代理冗余）。
  6. **删追尾趋势罚与追尾硬罚**：危险项 `−60·õ²` 已不封顶；文献对碰撞的普遍处理 = 大罚 + 终止。
  7. **电空分工槽保留**：AB 需求罚锚由 Zhang2024 式22 补强为 Wang2026 式16 `Rb` 充风约束（与本项目 obs[11] 充风就绪度 ADR-030 同源）；ED 微成本保留。
- **后果**：`REWARD_SCHEMA` v5 → **v6**；v5 与 v6 结果**不可比，须重训**；奖励由 13 项收敛为 **6 槽位**（领航速度 / 跟随速度 / 间距效率 / 间距危险 / 车钩 / 电空分工）；新参数（平顶 `+5`、峰值比权重 `w_f`）随重训标定。历史 v5 归档与日志 append-only 不改。
- **SSOT 联动**：`knowledge/TRAIN_ENV_SAFETY_KNOWLEDGE_BASE.md` §4（奖励构成表 / 车钩项行）+ §6（奖励叙事）；`REFERENCE_INDEX.md`（新增"公式借鉴"行）；`logs/diagnostics/DIAGNOSTICS_2026-10.md`（改造记录）。
- **相关**：ADR-021（mean 权重被本 ADR 部分推翻；超限项及其上界 −12 保留）、ADR-026（间距两段式保留）、ADR-028（危险项穿透有界化保留）、ADR-014 / ADR-018（车钩力定位与断面力口径不变）、ADR-030（AB 充风就绪度观测）。

## ADR-044 立论级事实单一副本 + 渲染覆盖 + 临时工具文档豁免 - 2026-10-20

- **状态**：决策 + **已落地**（台账 `docs/CLAIM_LEDGER.yaml`、守卫 `scripts/check_claim_ledger.py` / `scripts/render_claims.py`、负结果台账 `docs/logs/verification/NEGATIVE_SEARCH_2026-10-20.md`、SSOT `RESEARCH_POSITIONING.md` §1.2/§1.6 覆盖修订、`AGENTS.md` 指针、`docs/README.md` 登记）
- **背景（2026-10-20 核验会话）**：用户指出"文献表述错误伴随项目几乎整个生命周期"，定性为**项目级失误、影响全部立论**。核验确认 Song2026 Tube-MPC **显式建模车钩力**（多质点动力学含车钩力、多目标代价含车钩力抑制、约束 ±1500 kN、长大下坡工况、峰值 330.4 kN = 限值 22%，本地全文 `docs/papers/03_formation/Song2026_TubeMPC_fulltext.txt:23-26 / 28-32 / 1400-1406`），据此全仓 16 处"无车钩力建模"类表述作废（**属文献事实纠错，不涉立论变更**）。
- **根因（6 条，均有留痕证据）**：
  1. **R1 否定命题用最弱证据**：ADR-033 据 `Song2026_MAPPO_HeavyHaulGroup.html`**摘要页**断言"页面全文无车钩/coupler"；
  2. **R2 全文入库未回验**：`REFERENCE_INDEX.md:51` 记全文 2026-10-13 入库，该判断未按全文复核；
  3. **R3 知识未传导（最严重）**：`DIAGNOSTICS_2026-10.md:1227`（10-07）已记"Song2026 TubeMPC 建模车钩力=是（±1500 kN）"，6 天后 ADR-034 仍写"无人在多列车组层面处理车钩力"，§1.2 至今写"几乎空白"；
  4. **R4 关键词偏置**：检索以 coupler 为中心，摘要用 `in-train force` 的 CCDC2025 DMPC、通篇不提车钩的 Ma2025 ITSC（GO-MADDPG，多列 MARL）被漏；
  5. **R5 检到却填错格**：`DIAGNOSTICS_2026-10.md:1429` 把 CCDC2025 DMPC 列入"车钩力进 MPC 代价项"，`:1434` 又写"多列 × 机械车钩力硬约束=空白（CCDC2025 无机械车钩）"——同节自我否证；
  6. **R6 无负结果台账**：每次复核从零开始，"没找到"不可审计、无法发现上次排除错了。
  - **结构性诊断**：事实被**抄写**在散文里 → 多副本 → **一个约束只要有两个入口就等于没有约束**；叠加规章通胀稀释权威，导致"该遵循的被绕过、装饰性规则天天拦人"。
- **决策**：
  1. **单一副本**：立论级事实的权威措辞只存在于 `docs/CLAIM_LEDGER.yaml`（字段：`statement` / `polarity` / `grade` / `evidence`（file+lines+anchor）/ `external_doi` / `search_ledger` / `ssot`）。**其它非临时文档禁止复述事实，只许引用 claim id**（如"见 §1.2 C-LIT-01"）。
  2. **渲染覆盖（消灭"抄写"动作）**：SSOT 用受控区块 `<!-- claim:ID begin/end -->` 承载事实，`scripts/render_claims.py` 从台账生成；手改区块 → `[DRIFT]`，`--write` 直接覆盖。**追认原则：被覆盖的区块不可能被绕过**（与 `outputs/` 不许覆写历史同类约束）。
  3. **证据分级与否定命题门槛**：A = 本地全文一手 / B = 摘要级或闭源 / C = 推断。**否定命题（空白 / 未见 / 无人）必须 grade=A 且挂 `search_ledger` 文件**，否则校验器 ERROR；措辞上限 = **"据系统检索未见（截至 <日期>，通道 <c>）"**，禁用"空白/首创/首次"。
  4. **负结果台账**：`docs/logs/verification/NEGATIVE_SEARCH_YYYY-MM-DD.md`——检索式 / 通道 / 年份 / 命中数 / 逐条排除理由 / **未覆盖通道声明**。缺此文件不得写否定结论。
  5. **临时工具文档豁免（用户 2026-10-20 裁定）**：`ppt_talk/**` 与 `docs/杂项/**` 与 PPT 大纲同质 = **临时工具文档**——① 允许事实重复、不保证严谨（校验器只记 WARN）；② **不得作证据源**（`evidence`/`ssot` 指向即 ERROR）；③ **查阅资料与立论引用时禁止检索这些目录**；④ **未经 owner 允许禁止修改**（`--check-protected` 用 git 脏文件检测，`--strict` 升 ERROR）。
  6. **合入门禁三件套**：`pytest tests/ -q` + `check_agents_links.py` + (`check_claim_ledger.py` && `render_claims.py`)，任一非 0 不许合入。
  7. **写入面约束**：agent 只允许写 `outputs/` 与 `docs/logs/`；台账与 SSOT 的改动须 owner 签（脚本防不住"有写权限的 agent"，只能靠权限面）。
- **同批修复（本次）**：清除 `AGENTS.md`(3) / `RESEARCH_POSITIONING.md`(6) / `PROJECT_PIPELINE.md`(1) / `MPC_BASELINE_KNOWLEDGE_BASE.md`(1) 共 **11 处**禁用措辞（另 4 处位于 `docs/杂项/`、2 处位于 `ppt_talk/`，按决策 5 保留）；§1.2 表 3 行改为"已有占位 + 见 C-LIT-xx"，边界段改为 9 个渲染区块；新增台账条目 C-LIT-07（Wang2025 ICIRT）、C-LIT-08（Zhang2024 原句 / Liu2021 无一手）。
- **校验结果**：`check_agents_links` → OK（44 个 ADR）；`check_claim_ledger` → **ERROR 0 / WARN 16**（历史日志 10 + 杂项 4 + PPT 2，均属豁免；另 1 条否定命题等级提示）；`render_claims` → 9 区块与台账一致。
- **遗留**：C-LIT-04/05/06 仍为 B 级（摘要级 / 闭源）；`C-GAP-01` 状态 `pending_cn_channel`——**CNKI/万方未跑**，故论文措辞只能是"英文通道据系统检索未见"；Ma2025 ITSC 闭源待核（其 MIQP"safety constraints"是否含车钩力未知）。
- **SSOT 联动**：`RESEARCH_POSITIONING.md` §1.2（表 + 渲染区块 + 措辞纪律）/ §1.6（Tube MPC 口径改指针）；`AGENTS.md`（最新 ADR 指针、§规范性问题两处）；`docs/README.md`（登记台账 + 负结果台账）；`PROJECT_PIPELINE.md`；`knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md`。
- **相关**：ADR-030 / ADR-033（真空白边界，本 ADR 只补机制不改边界）；ADR-034（不可主张清单，继续有效）；ADR-042（实验矩阵，继续有效）；ADR-043（奖励 v6，无冲突）。

## ADR-045 中文库核验落地：万方通道打通 + 真空白收窄为三要素交集 - 2026-10-20

- **状态**：决策 + 已落地（`CLAIM_LEDGER.yaml` 新增 C-LIT-09~13、C-GAP-01 改写；`RESEARCH_POSITIONING.md` §1.2 渲染区块 14 条；`logs/verification/NEGATIVE_SEARCH_2026-10-20.md` 增中文通道两节）
- **背景（2026-10-20 工具链 + 核验）**：用户要求自行解决浏览器自动化。实测：`npx` 引导脚本损坏（`npm/node_modules/npx/index.js` 缺失），改用 **Python Playwright**（`pip install playwright` + 镜像下载 Chromium 1248）成功。通道可行性实测：**CNKI 被滑块验证拦截**（`knn.cnki.net` → `/verify/home?captchaType=blockPuzzle`，页面无检索框）、**百度学术同样被安全验证拦截**、**万方智搜可正常返回结构化结果**；维普可访问但检索式语义漂移。
- **核验命中（关键）**：
  1. **C-LIT-12 高济康（华东交通大学 2025 硕士）**《基于动态规划和深度强化学习的重载列车群组运行优化》：基于虚拟编组建立**群组运行模型 + 群组动态安全间隔**，翟方法求解组内多质点动力学，**EWM-DQN 群组多目标优化**，朔黄真实数据仿真**减小群组列车最大车钩力**并降能耗/提平稳/压缩追踪距离。**单智能体 DQN + 动态规划，非 MARL**。
  2. **C-LIT-13 谌墨（北京交通大学 2024 硕士）**《基于多智能体强化学习的虚拟编组列车协同控制方法》：CTDE + MADDPG，VCTS 协同控制；详情页关键词计数 **车钩力 = 0**，不涉机械车钩力。
  3. C-LIT-09 清华学位论文（IDS+IDQN 多机车、车钩力信息传播，单列车内）、C-LIT-10 王建华2023、C-LIT-11 万方多列车 DRL（节能/无车钩）。
- **决策**：
  1. **"车钩力进 RL 目标"这半格空白作废**——C-LIT-12 已占位（多列车组 + RL + 车钩力为优化目标之一）。全仓不得再写"无人在多列车组层面处理车钩力 / 车钩力进 RL 目标是空白"。
  2. **`C-GAP-01` 收窄为三要素交集**：「多列车组（智能体粒度 = 列车）× 车钩力进 RL 决策目标 × MARL」；最近邻三篇各缺一角（12 缺 MARL / 13 缺车钩力 / Song2026 Tube-MPC 非 RL）。状态升级为 `verified_three_channels`（S2 + arXiv + 万方），词条等级仍 **B**。
  3. **论文措辞定稿方向**（三条线各自走到边界，不是"没人做车钩力"）："multi-train RL with coupler force in the objective (Gao 2025, single-agent DQN) / multi-train MARL without coupler force (Chen 2024; Song 2026b; Ma 2025) / multi-train MPC with a hard coupler constraint (Song 2026a) —— 据系统检索未见三者同时满足者"。
  4. **通道纪律**：CNKI 结构性不可得（滑块），中文侧以万方题录为准并标注"题录级"；负结果台账必须写明未覆盖通道。
- **待核（升格前必须做）**：C-LIT-12 全文——车钩力是否进 DQN 奖励项 `r_t`；若已进，则"车钩力进 RL 目标"连 MARL 侧的 delta 也受压，`C-GAP-01` 需再次收窄，且触发 ADR-034 不可主张清单复核。
- **后果**：`RESEARCH_POSITIONING.md` §1.2 的立论差异由"加入车钩力"彻底改为"**把车钩力凭证从单列/单智能体挪到多列车组 × 多智能体**"（原表述本已被 ADR-030/033 收窄，本 ADR 提供了首个中文一手占位证据）。
- **相关**：ADR-030 / ADR-033（真空白边界，本 ADR 首次发现触碰该边界的实证）；ADR-034（若 C-LIT-12 车钩力进奖励落地，需复核不可主张清单）；ADR-044（台账机制，本次变更即在其机制下发生）。

## ADR-046 两篇邻居全文核验落地：C-LIT-04 硬约束纠错 + C-LIT-05 单质点确认 - 2026-10-20

- **状态**：决策 + 已落地（`CLAIM_LEDGER.yaml` C-LIT-04/05 升 grade A 并改判、C-GAP-01 最近邻补全；`RESEARCH_POSITIONING.md` §1.2 区块经 `render_claims.py --write` 重渲染；`docs/papers/03_formation/` 新增 PDF + fulltext 各 2 份；`papers/README.md`、`REFERENCE_INDEX.md`、`refs.bib` 三处登记；`NEGATIVE_SEARCH_2026-10-20.md` 追加"全文核验补记"节；`DIAGNOSTICS_2026-10.md` 追加同题小节）。
- **背景**：ADR-045 遗留"C-LIT-04/05 仍为 B 级、Ma2025 闭源待核"。用户自出版社下载两篇全文，并指出"若不人工看全文，投稿前会被错误表述带进去"。核验发现的**不是措辞瑕疵，而是方向相反的误判**：C-LIT-04 被写成"车钩力只进代价项、非硬约束"，而全文 (10e)/(12e) 恰是 ±2000 kN 硬约束（原文自述 "both are the hard constraints"）；C-LIT-05 被写成"闭源、车钩力是否入模未知"，而全文为单质点模型、通篇无车钩力。
- **决策**：
  1. **C-LIT-04 改判并升 A**：多列 DMPC = n 质点 + n−1 车钩弹簧-阻尼（工程取 d=0），车钩力**同时**进代价项与**硬约束**（±2000 kN）；5 列 × 2 万 t（2×HXD2 + 214 C80B、2.7 km）、大秦线、fence 法邻车并刚体降阶。全仓禁止再写"CCDC2025 DMPC 车钩力非硬约束 / 无机械车钩"。
  2. **C-LIT-05 升 A**：Ma2025 = 3 列重载群组 + GO-MADDPG（MARL）+ MIQP，**车辆为单质点模型**，车钩力不进状态/奖励/约束/结果指标 → 坐实「多列车组 × MARL，缺车钩力」，属反例侧的**英文全文级**证据。
  3. **C-GAP-01 三要素结论不变**，仅补全最近邻：缺 MARL 侧 = C-LIT-12；缺车钩力侧 = C-LIT-13（中文题录级）+ C-LIT-05（英文全文级）；非 RL 侧 = C-LIT-01 Song2026 Tube-MPC（±1500 kN）+ C-LIT-04 CCDC2025 DMPC（±2000 kN）。
  4. **全文抽取规范（工具层）**：IEEE 双栏 PDF 必须按**词级坐标分栏**重抽（`extract_words` 后按 x0 切栏再按 top 归行）；默认 `extract_text` 会把两栏交错，产生"读起来像原文、实为跨栏拼接"的假内容。本轮两篇 fulltext 均按此生成并在台账登记行号锚点。
  5. **MPC 基线备选（待决项，本轮不改实验矩阵）**：Wang2025 的 DMPC 形态可作为主表 MPC 行的第二参照（更贴近工程标准：多列 + 车钩硬约束 + 2 万 t 级）。是否替换由 owner 拍板；若替换，会连带改写"主对比物理关闭车钩力"的口径与防守句式，故不在本轮动手。
- **后果**：立论侧"多列层面对付车钩力"已无任何空白可主张（MPC 侧两个独立先例）；剩余唯一空格 = **MARL × 车钩力进 RL 决策目标**，措辞仍锁"据系统检索未见"。同类风险新增一条机械护栏：**禁止仅凭摘要页/题录页断言"某文献有没有建模"**（已属 FORBIDDEN 规则族，由 `check_claim_ledger.py` 守卫）。
- **连带收窄（"硬保证通道"的表述边界）**：C-LIT-05 全文显示 Ma2025 已有**动作掩码 + 安全保护曲线**双层安全（信号级动作过滤）。故"我们有硬保证、对手只有软奖励"对 Ma2025 **不成立**；ADR-034 的两条可主张 delta 中，"硬保证通道"必须限定为**保证对象 = 车钩力（≤1000 kN 物理量）**，而非泛指"有硬机制"。写作红线：对比 Ma2025 只谈"车钩力是否入目标/入硬保证"，不谈"谁更安全"。
- **相关**：ADR-030 / ADR-033（claim 收窄史）、ADR-044（台账 + 渲染机制）、ADR-045（中文通道与三要素收窄，本 ADR 关闭其遗留项）；`C-LIT-01/02`（Song2026 两篇的正确表述，ADR-045 已改）。

## ADR-047 创新点重述：对比—定位—启示（有效创新叙述层） - 2026-11-01

- **状态**：决策 + 已落地（`RESEARCH_POSITIONING.md` 新增 §1.2.1；`ppt_talk/midterm_20261018/OUTLINE.md` 页 2/页 4 更正 + 拍板 #27）。
- **背景**：① ADR-044/045/046 三轮文献纠错后，"多列群组 × 车钩力 × MARL"粗粒度空白被顶破一半——C-LIT-12 占"车钩力进 RL 目标（缺 MARL）"、C-LIT-04 占"多列 + 机械车钩力硬约束（非 RL）"，剩余空格收窄为三要素交集（C-GAP-01）；② 用户引入"会议有效创新"框架（创新分层：较小增量 → 新方法/新数据 → 显著扩展 → 新方法范式；会议评审要求创新可清晰识别、与会议层次和验证强度匹配），要求按该框架重述核心创新点并同步 PPT 大纲；③ PPT 页 2 仍残留"现有多列方法普遍缺车钩力约束"旧表述（ADR-045 已禁），需一并更正。
- **决策**：
  1. **可主张 delta 不变（ADR-034 两条）**，本轮只改"叙述层"：每条 delta 按"相对于什么而新（对比锚点）→ 带来什么启示（可讨论、可检验的命题）→ 检验设计（H1/H2 预注册）"组织；§1.2 渲染区块（事实层）不动。
  2. **Delta 1 叙述 = 问题设置层**："学习不生成循环制动时序，只在既定充风—制动—缓解节奏内做列间再分配"（对比锚点：多列学习类 C-LIT-02/05/13 把底层抽象为连续可调量；单列 RL C-LIT-03/08 无列间维度）；启示性命题 = 强时序约束分布式系统中，学习型协同的有效作用域是"约束内的再分配"而非"约束的重新生成"。
  3. **Delta 2 叙述 = 架构分工层**："硬保证对象 = 车钩力物理量（≤1000 kN，运行时确定性强制），学习层不背书安全"；启示性命题 = 安全约束分解原则（哪些决策由确定性逻辑锁定、哪些交给学习）；与 Ma2025 动作掩码的区别变量 = 约束对象是**物理量**而非信号量（落实 ADR-046 连带收窄）。
  4. **明确不作为创新点主张**："耦合感知奖励"式约束处理增量（自家车钩力擦除消融显示 RL 是否考虑车钩力无差异 + ADR-034 禁写清单）；车钩力—编队性能权衡（更紧间距 vs 更大钩力波动）只作 Discussion 问题提出，待主对比数据产出后再定能否升级。
  5. **PPT 更正**：页 2 主结论与文案改检索事实口径；页 4 两条创新点改对比定位式；最近邻备答补 Ma2025（四邻居各缺一角 + MPC 侧 C-LIT-01/04 两个硬约束先例）。
- **后果**：叙述层与事实层分离后，若后续 C-LIT 再纠错，§1.2.1 的对比锚点须同步复核；主 claim 仍为 ADR-042"相对传统基线的编队指标收益"，本 ADR 不改变实验矩阵与指标。
- **相关**：ADR-034 / ADR-042 / ADR-044 / ADR-045 / ADR-046；`CLAIM_LEDGER.yaml` C-GAP-01。

## ADR-048 生产积分器改为机械子步 0.0025 s（保留原 Newmark 公式） - 2026-11-04

- **状态**：决策 + 已落地（`src/train_dynamics/train.py` 新增类属性 `mechanical_max_step=0.0025`，`_advance_control_once` 在 0.01 s 气动子步内对力学方程细分；`src/evaluation/solver_registry.py` 的 `runtime_solver_record` 增记 `newmark_mechanical_max_step`）。
- **背景（事实）**：单列 70 km/h 冷起点 30 s 阶梯实验（同一控制器、同一冷起点）显示，生产 `h=0.01 s` 的 Picard-Newmark 每控制步 10 个力学子步中约 99%（2964/3000）打满 30 次迭代仍未收敛，随后回退到欠松弛态；车钩峰值 917.12 kN。固定记录输入的步长收敛序列（10 s 窗口）为 865.82 → 812.98 → 728.12 → 727.45 kN（h=0.01/0.005/0.0025/0.00125），即生产口径相对 h/8 参考高估 19.0%，h=0.0025 仅高 0.09%。同窗口 30 s 单列耗时：生产 0.0674 s/控制步，h=0.0025 为 0.0305 s/控制步（子步数 ×4，但每个子步 1 次迭代即满足判据，净耗时反而下降）。
- **逐项归因（事实）**：
  - 只抬迭代上限：历史诊断 max_iter=200 仍 2965/3000 未收敛、峰值更高（本轮按用户指示不重跑）。
  - 只换判据为界面力残差（Picard，0.01 N）：峰值 933.67 kN，2978/3000 未收敛，平均末端残差 989 kN → 仅改判据无效；h=0.01 下 Picard 根本达不到 0.01 N。
  - 只把 Picard 换解析切线 Newton（判据仍为位移 1e-5、h=0.01）：峰值 715.75 kN，0/3000 未收敛，平均 2.95 次迭代，0.0373 s/控制步 → 有效。
  - 只细化步长（公式/判据不变，h=0.0025）：峰值 729.18 kN，0/12000 未收敛，1.0 次迭代，0.0305 s/控制步 → 有效且最便宜。
  - 组合版（Newton + 力残差 0.01 N + 自适应步长）：峰值 719.05 kN，每次控制步 96.4 个接受半步、3.55 次拒绝，0.2885 s/控制步 → 有效但约 10 倍成本。
- **结论**：选"只细化步长"作为生产默认：保持 `β=1/4, γ=1/2` 的同一 Newmark 公式、同一 Picard 与同一位移判据，仅把力学子步上限由 0.01 s 改为 0.0025 s；气动波速/充风仍按 0.01 s 推进，不改变制动时序物理（ADR-011 车钩参数不变）。不引入新积分实现；Newton 与自适应误差控制保留为诊断显式开关。设 `mechanical_max_step=0.01` 可复现旧生产口径。
- **后果**：
  1. `src/train_dynamics/` 源码哈希变化 → 旧 fleet checkpoint 的 `native_source_hashes` 校验失效，旧 checkpoint 不可续跑；所有零 RL/基线结果需在 0.0025 s 口径下重跑，旧归档车钩峰值不可与新结果直接比较（单列 30 s 量级差约 19%）。
  2. metadata 必须同时记录 `solver=production_newmark` 与 `newmark_mechanical_max_step`；不得把 0.0025 口径写成新 solver 名称，也不得静默替换回 0.01。
  3. 论文实验矩阵（ADR-042）主对比与跨线实验全部按新口径重跑；已有 `publication_archive/` 与 round 归档保持原标签不动（D4），仅在引用时标注口径。
- **复现证据（相对仓库根）**：`traffic_rl_project/outputs/sim_validation/phys_validation/solver_ladder_single70_20261104/`（production_300、fine_300、picard_force_300、newton_displacement_300、error_controlled_300b、production_subcycle_300）；`traffic_rl_project/outputs/sim_validation/phys_validation/solver_reference_single70_20261104/convergence.json`。
- **相关**：ADR-011（车钩统一 MT-2）、ADR-017（训练/评估时域）、ADR-018（车钩力口径）、ADR-021（车钩力定位）、`docs/rules/EXECUTION_RULES.md`「生产与诊断必须同一数值实现」。

## ADR-049 起点条件规范化 + 三列主工况初速下调至 70 km/h - 2026-11-04

- **状态**：决策（D2 定案）+ 实验入口已按此执行；`train_fleet_env.reset` 的默认起点仍待同步（当前以评估入口显式参数落地）。
- **背景（事实）**：
  1. 三列 80 km/h 冷起点零 RL 全程未通过，且历史短窗累计出现 **329 次安全事件**。成因已定位为**起点条件**，不是设备/仿真故障：`init_speed_kmh: 80.0` 与 `env_cfg.v_max: 22.2222 m/s` 恰相等，安全层按 `vel >= max_speed_mps - 1e-6` 判 overspeed，3 列 × 109 辆在 t=0 即计入超速；跟随列车起点位于 km<0（编队以后车为基准向后排布），不在 ETCS 覆盖区，触发 `etcs_permitted`。
  2. 物理缺口：单机车满 ED 约 547 kN，而 49.6 km 长大下坡维持 80 km/h 所需约 903 kN；循环制动周期内掉速不可避免。`ab_min_refill_s = 222.0`（张二田 S6 充风门，文献锚）进一步限制 AB 源复用节奏。
- **决策**：
  1. **起点条件（硬约束）**：评估/训练的冷起点初速必须 **严格小于 `v_max`**（建议 `init_speed_kmh ≤ v_max_kmh − 1.0`，即 ≤79 km/h，留数值余量）；跟随列车的初始车头位置必须 **≥ km0**（落在 ETCS 覆盖区）。实现方式二选一：① 整编队沿剖面整体前移一个编队长度（领航列随之少跑等长距离，口径须注明）；② 将 ETCS 覆盖下界延伸到编组尾部。当前采用 ①。
  2. **三列主工况初速 80 → 70 km/h**（代价最低的备选，见下表），编组 `10kt_1plus108`、目标列距、充风门、车钩限值均不变。
  3. 新工况结果落**新目录**，不覆盖 `publication_archive/` 与既有 round 归档；metadata 必须记录 `init_speed_kmh`、起点整体偏移、编组与 `solver + newmark_mechanical_max_step`。
  4. **归档标签不改**（D4）：现有 80 km/h 冷起点归档保持原标签，引用时必须注明"旧起点口径"。
- **备选工况代价排序（低 → 高）**：

  | # | 方案 | 代价 | 牵动的论文设定 / 归档可比性 |
  |---|---|---|---|
  | 1 | 初速 80 → 70 km/h | 最低（改一个入口参数） | 主工况初速设定；起步段峰值与安全事件口径变化；旧 80 km/h 归档不可直接比 |
  | 2 | 加大初始间距（每对 +200 m 起） | 低（改布置参数） | 初始编队长度与 gap 指标起点；"安全列距"叙事不变，但初始相位差与旧归档不同 |
  | 3 | 放宽充风门 `ab_min_refill_s` 222 → 更小 | 高（改规则层物理参数） | 破坏 222 s 文献锚（张二田 S6），须补文献或标为假设；规则层行为不可与单列标定复用 |
  | 4 | 缩短编组（1+108 → 1+54） | 最高（改研究对象） | 与 ADR-039/040 研究对象（10988 t）不一致，全部归档与训练配置需重建，不建议 |

- **后果**：
  1. 70 km/h 冷起点三列结果的"通过/不通过"只在该工况下成立，不得写成"80 km/h 工况达标"。
  2. 论文主对比（ADR-042）须统一采用本 ADR 的起点口径；旧归档车钩峰值与安全事件数不可与新口径混表。
  3. 若 70 km/h 仍不通过，按上表依次尝试方案 2，方案 3/4 须先补文献或改研究对象，需另行决策。
- **复现证据（相对仓库根）**：
  - 单列 70 km/h 全程（ADR-048 定案子步口径）：`traffic_rl_project/outputs/sim_validation/phys_validation/single_production_subcycle_70kmh_full_20261104/run/result.json` —— `full_route_completed=true`、峰值 937.05 kN、violations 0、over 1000 kN 无、`max_vehicle_speed_kmh=80.34`（86 个列车步进超 80 km/h，安全层介入）、0 未收敛子步（1 227 000 机械子步，最大位移残差 5.87e-6 m）。
  - 三列 70 km/h 全程（本 ADR 工况）：`traffic_rl_project/outputs/sim_validation/phys_validation/fleet3_production_subcycle_70kmh_full_20261104/run/result.json` —— 在 t=103.5 s、行进 1.77 km 处车钩峰值 **1005.11 kN** 越 1000 kN 触发诊断早停，`full_route_completed=false`；超速列车步进 0，`negative_gap_steps=0`，未收敛子步 0。数值侧健康（残差 6.78e-6 m、平均迭代 1.0），**越线属规则层策略/工况问题而非求解器数值问题**。
  - 对照旧 80 km/h 冷起点（未做起点规范）：`traffic_rl_project/outputs/sim_validation/phys_validation/fleet_production_edramp02_80kmh_full_20261104/run/result.json` —— t=301.5 s、5.91 km 处峰值 1007.99 kN 早停，safety_events 329（含初始 3×109 辆超速判定）。
- **相关**：ADR-039（三列 1+0 研究对象）、ADR-040（1000 kN 验收）、ADR-048（求解器口径）、ADR-017（训练/评估时域）。

### ADR-049 补充（方案 2：加大初始列距）- 2026-11-05

- **状态**：已实施（实验入口），不改运行期 `target_gap`。
- **依据（事实）**：用环境同源 ETCS 曲线（`src/train_dynamics/etcs_braking.py`，减速度速度档 40/60/80 km/h = 0.426/0.401/0.382 m/s²、制动建立时间 = 车列长 1297 m ÷ 250 m/s ≈ 5.19 s、最陡下坡 −12‰）计算：70 km/h 在起点 km2.8 处的 EBD 制动距离 **693 m**（ADR-026 效率口径 1.1× = **763 m**）；80 km/h 为 912 m（1.1× = 1003 m）。旧的初始车头—车尾间距 100 m 仅为该值的 14%，故 `min_gap` 监督从第 1 秒起持续触发。
- **改动**：初始列距由 100 m 加大到 **700 m**（每对 +600 m，`--gap-offset-m 600`），取"≥ d_safe 的最小整百值"；编队初始总长变为 2×(1297+700) = **3994 m**，起点整体前移量相应由 2800 m 改为 **4000 m**，保证尾列车头 ≥ km0。
- **影响**：
  1. 只改**初始条件**，运行期目标列距（`target_gap`/headway 动态间距）不变，编队控制目标与论文"安全列距"叙事不变。
  2. 初始相位与旧归档不同，峰值与安全事件数不可与 100 m 初始间距的归档直接比；新结果另立目录。
  3. 领航列起点随之前移到 km4.0，实际覆盖 km4.0→49.6（46.6 km），论文口径须注明。
- **待验证**：新工况三列全程零 RL 的 `route_completed`、峰值、均速与安全事件分类计数（overspeed / etcs / min_gap）。
- **全程基线（不早停，2026-11-05）**：`traffic_rl_project/outputs/sim_validation/phys_validation/fleet3_production_subcycle_70kmh_full_unstopped_20261104/run/result.json` —— `full_route_completed=true`、均速 58.2 km/h、`max_vehicle_speed_kmh=80.86`、0 未收敛（378 万机械子步、残差 7.5e-6 m）。**有效路段（领航列 ≤ 49.6 km）峰值 1288.5 kN**（t=1846.7 s、km33.6、中列第 47 号车钩）；三列有效峰值 916.5 / 1288.5 / 1228.3 kN。全程记录峰值 1479.8 kN 出现在 km50.1，**已越出剖面终点、不作数**。安全事件分类（按车·步计）：overspeed 16634 / etcs_permitted 7339 / etcs_ebi 3695 / coupler_force_limit 14 / min_gap 0。⇒ 加大初始间距只解决起步段，**中后段循环制动压缩波才是主峰**。
- **复现（规划）**：`traffic_rl_project/outputs/sim_validation/phys_validation/fleet3_gap700_production_70kmh_full_20261105/`。

### ADR-049 补充修订（初始净空口径 800 m，2026-11-05）

- **口径定义（事实，代码依据）**：`--gap-offset-m X` 加在"动态基准间距"上（`src/environments/train_fleet_env.py` L142-147：`target_gap 100 m` + `headway_s 5.0 s × target_speed`；本工况实测基准 **185.27 m**）。该量是**前车最后一节车与后车第一节车之间的净空**；绝对净空 = 185.27 + X；车头—车头间距 = 列车计算长度 1294.06 m + 绝对净空。
- **取值修订（推导链，事实）**：70 km/h 的 EBD 制动距离 **693 m** → 项目 1.1× 效率口径 **763 m** → 决策取整为**净空下限 800 m**（800/763 = 1.049，余量 37 m ≈ 4.9%）。700 m 仅为 763 m 的 91.7%，属"刚好刹住、无余量"。严格 800 m 对应 `X = 615`（800.3 m）；本轮取 `X = 700` ⇒ **绝对净空 885.27 m**（763 m 的 1.160 倍，较 800 m 下限多 85 m ≈ 11%）。
- **自洽性（事实）**：编队总长 = 2 × (1294.06 + 885.27) = **4358.7 m**；`--start-m 4450` ⇒ 尾列车头 = 4450 − 4358.7 = **+91.3 m ≥ km0**；与重跑 `step=1` 的领航车头 4451.9 m 一致。
- **裁定（用户选项 2：口径差异，不是参数取错）**：净空 885 m 同时满足 ≥763 m（1.1×）与 ≥800 m（决策下限），**本重跑可直接作为主结果**；引用时必须写"初始净空 885 m（`--gap-offset-m 700`）"，**不得写"800 m"**，也不得出现"800 目标 / 885 实测"式含混表述。

- **状态**：已实施（实验入口）。700 m 轮**保留为对照记录**，不删除、不覆盖。
- **700 m 轮结果（事实，对照）**：`traffic_rl_project/outputs/sim_validation/phys_validation/fleet3_gap700_production_70kmh_full_20261105/run/result.json`
  - `full_route_completed=true`、`elapsed_s=3137.0`、均速 57.78 km/h、`max_vehicle_speed_kmh=80.63`；0 未收敛（376 万机械子步、最大位移残差 7.60e-6 m、平均迭代 1.0）；墙钟 2456.5 s（0.0783 s/控制步）。
  - 有效路段峰值 **1236.0 kN**（t=1778.4 s、33.01 km、中列第 44 号断面）；三列 922.0 / 1236.0 / 1147.4 kN；>1000 kN 记录 1100 行；记录峰值 1425.0 kN 在 km50.2 越出剖面终点，不作数。
  - 安全事件（车·步计）：coupler_force_limit 1296 / min_gap 0 / overspeed 14185 / etcs_ebi 3457 / etcs_permitted 6403。
  - **口径缺陷（事实，须更正上节措辞）**：`--gap-offset-m 600` 的实际初始车头—车尾净距为 **785 m**（基础间距 185 m + 偏移 600 m），而非上节所写的"700 m"；起点 4000 m 小于实际编队总长 ≈4165 m，尾列车头 t=0 位于 −158.7 m（越出 km0），与 ADR-049 决策 1 的"跟随列车车头 ≥ km0"硬约束不符。
- **编号口径更正**：上节"中列第 47 号车钩"是数组下标（0-based），1-based 应为**第 48 个断面**；本轮溯源统一按 1-based 书写。
- **影响**：只改初始条件；运行期 `target_gap` 不变；覆盖 km4.45→49.6（45.15 km），论文口径须注明；与 185 m / 785 m 初始净空归档不可直接比。
- **有效范围（事实 + 推断）**：初始净空 185.3 m → 起步段峰值 1254.5 kN、主峰 1288.5 kN；净空 785.3 m → 主峰 1236.0 kN。**间距只影响起步段，主峰仅降 ~4%（1288.5→1236.0），不构成对主峰的修复**；主峰机制见 `docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「主峰相位溯源-2026-11-05」。
- **两轮角色（用户决定 2026-11-05）**：
  - **主结果 = 净空 800.3 m**：`--gap-offset-m 615`，编队总长 2×(1294.06+800.3)=**4188.7 m**，`--start-m 4290`（尾列车头 +101.3 m ≥ km0），目录 `traffic_rl_project/outputs/sim_validation/phys_validation/fleet3_gap800_strict_production_70kmh_full_20261105/`。
  - **对照 = 净空 885.3 m**：`--gap-offset-m 700`，`--start-m 4450`，目录 `traffic_rl_project/outputs/sim_validation/phys_validation/fleet3_gap800_production_70kmh_full_rerun_20261105/`（已跑完/在跑）。
  - 主结果引用写"初始净空 800 m（`--gap-offset-m 615`）"；对照写"初始净空 885 m（`--gap-offset-m 700`）"。被中断的首轮目录已标 `ABORTED_BY_INTERRUPTION.txt`，不作结果引用。
- **885 m 对照轮结果（事实，2026-11-05）**：`full_route_completed`（31392 控制步、elapsed 3139.2 s）、均速 57.34 km/h、`max_vehicle_speed_kmh=80.28`、0 未收敛（376.7 万机械子步、残差 7.46e-6 m、平均迭代 1.0、0.0781 s/控制步）；**有效峰值 1255.2 kN**（t=1328.8 s、26.65 km、中列第 39 断面）；三列 1054.0 / 1255.2 / 1250.9 kN；>1000 kN 记录 820 行；安全事件（车·步）coupler 569 / min_gap 0 / overspeed 17257 / etcs_ebi 3742 / etcs_permitted 5477；`min_gap_m=78.8`、`negative_gap_steps=0`。
  - 峰值时刻四元组：ED −725.3 / −557.8 / −276.5 kN；AB RELEASE / EMERGENCY / RELEASE；循环相位 False / True / False；速度 40.5 / 52.7 / 44.5 km/h（与 100 m 轮 t=1846.7 s 的机制不同，主峰仍 >1000 kN）。
  - 病灶统计（与 100 m 轮基线同口径）：中列 veto 行占比 **36.57%**；被否决时段均值 **792.2 kN** / p95 **1053.1** / >1000 占比 **6.63%**（基线 792.8 / 1038.4 / 6.34%）。

## ADR-050【草案·未生效】训练方案口径调整 - 2026-11-05

> ⚠️ **状态：草案，未生效，待用户确认**。本 ADR 不修改 `configs/experiments/*.yaml`，不改变任何正在运行的配置。仅为把文献口径整理成可评审方案。

- **提案（文献口径）**：
  1. 决策步 = **1 s**（0.1 s 仿真步 × frame skip 10）。现行 `decision_interval: 10` 与 `dt: 0.1` 已等价，**此项无需改代码**，只是把"步"的计数单位统一到决策步。
  2. 每集 = **3600 决策步**（= 3600 s 全剖面）。折合 env 步 = 36000，与现行 `max_steps: 36000` **数值相同**。
  3. 课程：**600 s → 1800 s → 3600 s**（三档递进）。现行 `curriculum: 36000:0` = 从第 0 集起直接全剖面，**无课程**。
  4. BC 热启动 **200–500 集，且必须为全长集（每集 3600 s）**；不采用"课程短集做 BC"的折中。现行 `bc_episodes: 1` / `bc_max_steps: 36000`。
  5. 总环境步数目标 **1–3×10⁷**。现行 1400 集 × 36000 = **5.04×10⁷**，约为上限的 1.7–5 倍。
  6. 并行 **8–32 环境**。现行 `n_env: 4`（`n_env_parallel: true`）。
- **逐项对照**：

  | 项 | 现行生效（`configs/experiments/formation_ed_ab_3train_1plus108.yaml`） | 草案提案 | 是否需改 YAML |
  |---|---|---|---|
  | 每集 horizon | `max_steps: 36000` env 步 = 3600 s | 3600 决策步 = 3600 s | 值不变，语义统一 |
  | 课程 | `curriculum: 36000:0`（无课程） | 600→1800→3600 s 三档 | 需改 |
  | 集数 | `episodes: 1400`（总 5.04×10⁷ env 步） | 按 1–3×10⁷ 反推 ≈ 278–833 集 | 需改 |
  | BC | 1 集 × 36000 步 | 200–500 **全长集**（每集 3600 s） | 需改（且须等规则层验收） |
  | 并行 | `n_env: 4` | 8–32 | 需改（受本机核数/显存约束） |
  | 评估间隔 | `long_eval_interval: 0`（关闭） | 未提议变更；若恢复课程则须重新开启 | 待定 |
- **影响清单（推断，须逐条验证）**：
  1. **已有 checkpoint 全部不等价**：ADR-048 已改变源码哈希与数值口径，若再叠加课程与集数变化，`outputs/checkpoints/formation_10kt_1plus108/fullprof_20261021/` **不能作效果基线，也不能作"链路跑通"证据**——2026-11-08 核对（DIAGNOSTICS_2026-11 小节（十三））：该目录只有 `metadata.json` + `run.log`，无 `.pt`、无训练历史；`run.log` 停在 BC 预训练结束（BC loss −2.406）之后，**RL 循环一次都未进入**（死因是 `curriculum: 36000:0` 被 YAML 1.1 解析成六十进制整数 2 160 000，已修复）。唯一可用信息是 BC 采集段的求解器计时（1 集 36 000 步 / 3 421 s ≈ 0.095 s/步）。
  2. **归档可比性**：集数从 1400 降到 ~280–830 后，"训练量"维度与旧归档不可比；任何论文中的"训练步数/样本量"叙述须重写。
  3. **BC 合法性前置条件**：BC 教师来自规则基线零调制行为，规则层三列主工况尚未通过（见 ADR-049）→ BC 200–500 集在本 ADR 生效前**不具备合法性**，必须等 `route_completed` 达标。
  4. **论文设定**：课程 600 s 起步会改变早期训练场景覆盖，若论文声称"全程 49.6 km 训练"须注明课程分档；并行 8–32 与"单机训练"叙述可能冲突。
  5. **算力**：≈0.095 s/env 步（3 列）→ 1×10⁷ 步 ≈ 264 单核小时；8–32 并行需实机核数与内存评估。该计时**唯一来源是 10-21 作废板次的 BC 采集段**（计时有效，但该轮本身无任何可引用结果，见第 1 条）。
- **不改动项**：奖励 schema（v6）、动作空间、观测维度、求解器口径均不变。
- **相关**：ADR-017（1400 集硬要求与短窗训练/独立评估）、ADR-048（求解器）、ADR-049（工况与起点）。

## ADR-051【草案·未生效】奖励速度带规格（贴近允许速度） - 2026-11-05

> ⚠️ **状态：草案，未生效**。**用户决定（2026-11-05）：暂不启用**；保持 `speed_band_mode: fixed`（项目当前无该字段，等价于 fixed），不改生效权重、不改观测。草案仅留档备查，后续不再主动建议启用。

- **现状（事实）**：`src/environments/train_fleet_env.py` L1151-1152 令 `v_center = 0.5*(v_min+v_max)`（=60 km/h）、`band_half = 0.5*(v_max-v_min)`（=±20 km/h），中心与半宽来自 YAML 固定 `v_min/v_max`，**不随 ETCS 允许速度变化**；带内平顶 +5（L1159-1161，无梯度），带外 `-0.2*(norm_dev-1)*100`（L1163），越 `v_max` 另加硬罚（L1166-1167）。规则层循环制动门 65/50 km/h（YAML L60-61）把运行窗口压在 50–65，故实测稳在 60。
- **规格（字段级 diff）**：

  | 字段 | 现行 | 提案 | 说明 |
  |---|---|---|---|
  | `v_top` | `v_max`（固定 22.222 m/s） | `min(v_max, v_etcs_permitted(t) − 制动距离余量)` | 上缘随 ETCS 允许速度动态变化 |
  | `v_bot` | `v_min`（固定 11.111 m/s） | 不变 | 下限仍按文献/规则 |
  | 带内奖励 | 常数 `+5` | `+5 * clip((v - v_bot)/(v_top - v_bot), 0, 1)`（或指数形式） | 越接近上缘正奖越多；保留 Zhang2024 式22 的 +5 量级 |
  | 带外（高于上缘） | `-0.2*(norm_dev-1)*100` + `-5*(v-v_max)` | `-c_lin*(v - v_top)` 连续负奖 + `-c_hard` 硬罚 | 连续项给梯度，硬罚抑制持续越线 |
  | 观测 | 速度误差锚固定 `target_speed`（L141/L919） | 建议同步改为 `v - v_top` | 否则策略看不到上缘变化 |
  | 开关 | 无 | 新增配置 `speed_band_mode: fixed \| etcs_top`，默认 `fixed`（零回归） | 可开关 |
- **需标定参数**：`margin_brake_m`（制动距离余量，建议初值 100–200 m，按 70 km/h d_safe≈693 m 的 15–30%取）、带内增益形式与斜率、`c_lin`、`c_hard`、是否指数衰减及其尺度。
- **风险（推断）**：上缘贴近允许速度会压缩速度裕度，在物理缺口工况（满 ED 547 kN < 80 km/h 需求 903 kN）下可能诱发更频繁的 AB 循环与更高车钩峰值；须与 ADR-049 的工况验收一起评估。
- **相关**：ADR-043（v6 奖励槽位与 +5 依据）、ADR-026（间距效率与 ATP 同源）、ADR-049（工况）。

## ADR-052 规则层诊断开关：否决期 ED 回升放大（C4）- 2026-11-05

- **状态**：已实施（**诊断开关，默认关闭**；`ed_veto_recovery_boost=1.0` 与原行为逐位一致）。**验证结果：已实测无效（峰值 +7.5%），按判据放弃，开关保留默认关闭。**
- **背景**：主峰溯源（`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「主峰相位溯源-2026-11-05」）显示 t=1846.7 s 峰值时刻中列 `new_source_veto=True`、ED 仅输出约 72%（−393 kN / 额定 −547 kN），中列同时没有可用新增 AB 源，是主峰的直接放大器之一。
- **选项与权衡**：
  - A. 取消 ED 回升速率限制 → 可能生成新的纵向冲量（ADR-021 引入限制的初衷），风险高；
  - B. **否决期内把 ED 回升上限放大到 2×，仍封顶 1.0 并受车钩安全层约束（选用）**；
  - C. 不动 → 保留已定位病灶。
- **结论**：选 B。ED 不是空气制动源，**不触发** `ab_new_source_veto` 与 222 s 充风门；AB 准入、充风门、`enforce_coupler` 全部不变。
- **实现**：`src/controllers/multi_loco_controller.py` 新增构造参数 `ed_veto_recovery_boost`（默认 1.0，`>=1.0` 校验）；在 ED 回升限幅之后、`_previous_ed` 记录之前执行：`if boost>1.0 and ab_add_vetoed: final[:,0] = min(final[:,0]*boost, 1.0)`。`src/environments/train_fleet_env.py` 读取 env 键同名（默认 1.0）；诊断入口通过 `--override ed_veto_recovery_boost=2.0` 启用。
- **后果 / 验证口径**：单改、全程（`route_completed` + 有效峰值 <1000 kN + 峰值前后 30 s 的相位差/速度离散改善）；**必须同时报**中列 `new_source_veto` 行占比、被否决时段车钩均值/p95，与 B 基线 **792.8 / 1038.4 / 6.34%** 对比；若峰值下降但峰位迁移，须报迁移到的列车与车钩号。
- **风险（推断）**：① ED 抬升会改变中部机车前部压缩/后部拉伸，峰位可能迁移；② 逼近车钩硬限时安全层硬裁可能产生限幅抖动；③ 若无效则按"记录后放弃"处理。
- **口径更正（2026-11-05，事实）**：上条"72% = −393/−547 kN"的**分母错**。885 m 对照轮峰值时刻领航列 ED 实测 **−725.3 kN**，说明单列 ED 权限上限高于 −547 kN；B 峰值时刻中列 −393 kN 应按实测权限表述（约 54%），**"否决期 ED 未打满"的机制判断不变**，C4 实现不受影响。
- **实测结果（2026-11-05，事实，全程单改）**：`fleet3_c4_edboost2_strict800_rerun_20261105`（三件齐，生产 Newmark，70 km/h / 1+108 / 49.6 km / 严格 800 m）峰值 **1411.0 kN**（t=572.4 s、**尾列第 53 断面**、相位 `B|V|B`、三列 ED 全部打满），相对基线 1312.9 kN **+7.5%**；峰位由中列第 44 断面（t=1354.1 s）迁移到尾列中部；中列 veto 行占比 31.26%→**35.52%**、被否决时段均值 756.3→**778.0 kN**、p95 1011.4→**1062.9 kN**、>1000 占比 5.45%→**7.53%**。**不满足 `<1000 kN` 判据 → 无效，放弃**；开关保留默认关闭，不进入后续候选。详见 `docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「C4 规则层单改结果（否决期 ED 回升 2×）」与「代理指标失效记录」。
- **相关**：ADR-021（ED 回升限制）、ADR-036（车钩档位）、ADR-049（工况）、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`。

## ADR-053 规则层诊断开关：C1 缓解错峰 / C3 充风判据纳入列距 / C5 速度协整 - 2026-11-05

- **状态**：已实施（**三个诊断开关，默认全关 = 零回归**）。**活性校验（2026-11-06，6000 步）三项全部通过**：C1 首次分叉 row 264 / t=26.5 s（尾列首次缓解延迟 60 s）、C3 row 2429 / t=243.0 s（净空 946.9 m 使充风门限缩短 5.51 s）、C5 row 685 / t=68.6 s（中列有符号速度超差触发）。**C1 全程单改结果（`fleet3_c1_stagger30_strict800_full_20261106`）：峰值 1296.0 kN（−1.3%，且由基线的压缩翻为拉伸），但 `|v尾−v领航|` 均值 7.09→**12.42 km/h**、中列-尾列净空最大 1008.7→**1841.5 m**、尾列 **17%** 时间 <40 km/h ⇒ **按编队指标判据无效/不利方向，开关保留默认关闭**。C3 / C5 全程单改轮次在串行队列中，结果待归档。
- **背景**：B 溯源给出主峰三因素（相位差 118.9 s、否决/充风差 0.5 s、速度离散 8.5 km/h）。C4 已落（ADR-052），C1/C3/C5 对应另外三环。
- **实现位置与默认值**：

| 项 | 开关键（env_cfg） | 默认 | 参数 | 作用点 |
|---|---|---|---|---|
| C1 缓解错峰 | `cyclic_release_stagger_per_train_s` / 控制器 `cyclic_release_stagger_s` | `0.0` | 每列递增延迟（s/列）+ 全局附加延迟（s） | `multi_loco_controller.py` 循环制动释放跃迁处：速度达缓解门后**保持制动** `delay/dt` 步 |
| C3 充风判据纳入列距 | `gap_aware_refill` + `refill_gap_reference_m` / `refill_gap_relax_max_s` / `refill_gap_relax_span` | `False` / `800.0` / `0.0` / `1.0` | 净空超出参考值的比例 → 门限最多缩短 `refill_gap_relax_max_s` | `_refill_gate_s()`，`_ab_gate` 使用；**222 s 锚不动**（只会因净空富余而缩短，不会加长/取消） |
| C5 速度协整 | `follower_speed_conformance` + `speed_conformance_tol_kmh` / `gain` / `max` | `False` / `1.8` / `0.20` / `0.30` | 容差、每 km/h 超差的 ED 增量、单步 ED 增量上限 | `_step_decomposed` 收尾：`|v_self−v_lead|>tol` 时先收牵引、再按增量加 ED，封顶 −1.0 |

- **C5 容差依据（事实）**：`AB_SUPPRESS_MARGIN_MPS = 0.5 m/s = 1.8 km/h`（控制器现有缓解抑制裕度），故默认容差取 1.8 km/h，不另造数。
- **编队接口（事实）**：`train_fleet_env.py` 在每步给跟随列设置 `formation_clear_gap_m`（前车尾−本车头）、`formation_leader_speed_kmh`、`formation_release_delay_s`；开关关闭时控制器不读取（`getattr` 缺省 None），行为逐位不变。
- **不触碰的约束（事实）**：AB 禁新增源、222 s 充风基值、`enforce_coupler`、ETCS/ATP 全部保留最终裁量；C3 只允许"净空富余时提前缓解"，不放宽安全上限。
- **验证口径**：单改、全程；`route_completed` + 有效峰值 <1000 kN + 峰值前后 30 s 相位/速度离散改善；每项都要报峰值时刻三列 ED/AB/相位/速度四元组，与 B 基线（t=1846.7 s：领航 ED −543/AB RELEASE、中列 ED −393/AB SERVICE/veto、尾列 62.6 km/h）对照。
- **风险（推断）**：C1 延迟缓解可能抬高整体温度/车速（缓解滞后→制动更久→速度更低，需看是否触发 overspeed/低速）；C3 提前缓解可能增加低充风下的二次压缩；C5 强制速度跟随可能把压缩转移到尾列或前部。
- **相关**：ADR-021、ADR-036、ADR-049、ADR-052、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`。

## ADR-054 规则层诊断开关：前部列制动前馈（C6）- 2026-11-05

- **状态**：**已实施 + 已实测无效且方向不利（2026-11-06 定案：放弃 C6，开关保留默认关闭 = 零回归）**。**实测（rerun4 全程，修复后真实生效）**：`route_completed=True`、峰值 **1371.4 kN**（基线 1312.9 kN，**+4.5%**）、峰位由中列第 44 断面（t=1354.1 s）迁到中列第 38 断面（t=1324.8 s）、均速 57.38→**63.06 km/h（+5.68）**、`overspeed_train_steps` 199→**3286（16.5 倍）**、中列 veto 行 >1000 占比 5.45%→**2.14%**。判据（峰值不降）**不通过**；三项观测中两项（均速、超速）**方向不利**——实质是**把编队跑松（整体提速、放松跟踪），不是把车钩力压下来**，峰值仅随峰位迁移而抬高。→ **C6 放弃，不叠加进相位组合表主路径**。
- **第二轮预案已取消（事实 + 理由存档）**：原预案只把 `duration_s` 改 **146.0**（覆盖四轮局部峰提前量分布的 p90=146.8 s）。**不执行该轮**，理由：C4 轮实测提前量为 **243.8 s**，超出 p90=146.8 s 与最大值 149.1 s 的覆盖范围；即 `duration_s=146.0` 在该轮峰位前早已失效，无法验证"延长作用窗是否降峰"，跑该轮只会再消耗约一次全程机时而无判别力。**该预案保留为历史记录，不再排入队列**。
- **依据（事实）**：严格 800 m 主结果峰值四元组（t=1354.1 s）显示领航/中列 ED 仅 −23.6 / 0.0 kN、AB 均 RELEASE、循环相位仅尾列为 True、尾列速度最高（53.2 vs 41.2/43.7 km/h）→ "尾列单独制动、前两列空转滑行"的编队内拉伸/压缩。
- **开关键与参数（env_cfg，全部默认关闭/中性）**：

| 键 | 默认 | 含义 |
|---|---|---|
| `leader_brake_feedforward` | `False` | 总开关 |
| `leader_brake_ff_hold_s` | `2.0` | 触发需持续秒数（0 = 立即） |
| `leader_brake_ff_duration_s` | `10.0` | 每次触发的 ED 下限作用窗（秒） |
| `leader_brake_ff_ed_low_frac` | `0.20` | 后部列 ED 低于该比例视为"近零滑行"（触发条件之一） |
| `leader_brake_ff_ed_floor_frac` | `0.25` | 前部列必须建立的最小 ED（占 ED 归一化权限） |
| `leader_brake_ff_scope` | `immediate` | 生效列范围：`immediate`=仅紧邻前方一列；`all`=前方所有列 |

- **触发条件**：后部列 AB 已建立（任一 AB 源 `_ab_on`）**或** 后部列 ED 均值 < `ed_low_frac`，持续 `hold_s` 秒。
- **实现位置**：控制器 `_step_decomposed` 收尾（C5 之后）执行 `final[:,0] = max(min(final[:,0], -floor_frac), -1.0)`；`train_fleet_env.py` 每步按 scope 写入 `formation_rear_braking` / `formation_rear_ed_frac`（来自 `multi_loco_controllers[j]._ab_on` / `._previous_ed`）。
- **不触碰的约束（事实）**：只动 ED（非 AB 源），AB 禁新增源、222 s 充风门、`enforce_coupler`、ETCS/ATP 全部保留裁量。
- **风险（推断）**：① 前部列被迫制动会拉低整体速度，可能增加 overspeed 的"低速侧"或 etcs 触发；② 前部 ED 下限会在领航列制造额外压缩，峰位可能前移；③ 持续触发会造成 ED 抖动（`_previous_ed` 已记录下限值，回升限制会跟上）。
- **验证口径**：与其余 C 系列同一工况（净空 800.27 m、`--gap-offset-m 615`、`--start-m 4290`），对照 **1312.9 kN** 基线；单改全程；`route_completed` + 有效峰值 <1000 kN + 峰值四元组逐环归因 + 相位组合表更新。
- **参数标定依据（2026-11-05，实测）**——C6 首轮不采用初值，改用按提前量定标的一组：
  - 四轮峰值处的"尾列制动起点 → 峰值"提前量：185 m 基线 **128.4 s**、785 m **80.7 s**、885 m **0.0 s**、800 m 主结果 **79.2 s**。
  - 四轮全部 `>1200 kN` 局部峰（n=75）提前量分布：**p10 0.0 s / 中位 72.0 s / p90 146.8 s / 最大 149.1 s**（计算见 `docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「尾列制动起点相对峰值的提前量」）。
  - **首轮取值**：`hold_s=1.0`、`duration_s=80.0`、`floor_frac=0.25`、`scope=immediate`。理由：80 s 覆盖中位段（72 s），`hold` 只做去抖（1 s），下限与作用范围不动，保证"只调时间参数一组"。
  - **历史初值（保留，不删）**：`hold_s=2.0`、`duration_s=10.0`；按上表，10 s 窗在峰值前约 60 s 即失效，故首轮直接跳过该组，不再单独跑。
  - **第二轮预案（仅在首轮无效时启用）【已取消 2026-11-06，见状态行】**：只把 `duration_s` 改 **146.0**（覆盖 p90），`hold_s=1.0`、`floor_frac`、`scope` 不变；每轮只动一组参数，不叠加。
- **相关**：ADR-049、ADR-052、ADR-053、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`。

## ADR-055 车钩力准静态可达下界：1+108 在 70 km/h 下不具备 EBD 包络能力 - 2026-11-06

- **状态**：已计算并登记（**纯计算，不占机时，未改动任何开关/配置**）。结论：**"3 列 × 1+108、70 km/h、含 −12‰ 与 EBD 要求"的 1000 kN 目标 = 结构上不可达**；只在"不要求 EBD/紧急权限、单步制动权限 ≤0.284 m/s²"的受限包络内才可达。
- **口径与模型（事实）**：准静态、逐车刚体、全列同一减速度，断面力 `C_k = S_m[k+1]·a − S_B[k+1] + S_FG[k+1] + S_R[k+1]`；制动波 `delay=距离/200（常用）或 250（紧急）`；编组 1+108 = 10 988 t / 1 317 m；牵规 `β_c·φ_h·K_h`（`K_h=161.5 kN`，70 km/h `φ_h=0.2443`）；Davis 与 `_davis_params` 同式；坡度取 `shuozhou_ningwuxi_beidaniu_49km` 全程 20 m 扫描。解析项 = `0.25·M·b`（波瞬态）+ `Σ_rear m g(ī−i)`（坡度差分）。近似 = 无车钩动态/无超调、波期位置冻结、出波即满出力、机车与货车同 `K_h`、不计充风约束。
- **数值（70 km/h / 1+108，下界 kN）**：匀速保持 −12‰（b=0.0845）**437**；CYCLIC(50 kPa) **386**；MIN(70 kPa) **599**；SERVICE(140 kPa) **1003.9**；EMERGENCY **1270.3**；EBD（不含坡度，b=0.3913）**1279.3**；EBD+−12‰坡度（b=0.5091）**1602.6**。坡度差分全程峰值 **216.6 kN @ s≈24.34 km**（列车头在 −1.5‰、尾压在 −10.9‰，跨 9.4‰）。
- **临界式（事实，可代数复算）**：`下界 ≈ 0.25·M·b + 216.6` ⇒ **b_crit=(1000−216.6)/(0.25×10 988)=0.284 m/s²**；SERVICE 的 0.2935 恰越过该线。
- **速度敏感性（事实）**：50/60/70/80 km/h → SERVICE 1047.4/1024.0/1003.9/986.4、EMERG 1328.3/1297.1/1270.3/1246.9、EBD+坡度 1661.1/1629.6/1602.6/1579.0 ⇒ **速度区间只值 −4.9%~+3.7%，不是有效杠杆**。
- **规则层可行的两条（事实+推断）**：① 单步拆两段（SERVICE 1003.9→**604.3 kN，−40%**）；② 常规调速只用 CYCLIC+ED（0.066+0.038=0.104 > −12‰ 所需 0.085）。③ 不在 s≈24.3–26.1 km 坡度差分峰叠加整档制动。**紧急制动只能作兜底**（其地板 ≥1270 kN）。
- **物理侧改动（事实）**：**编组 1+108→1+1（两制动源）**：SERVICE 1004→**701**、EMERG 1270→**899**、EBD 1279→**894**、EBD+坡度 1603→**1124**（改善 ~30%）；⇒ 对"EBD 不含坡度"已 ≤1000，对"EBD+坡度"仍差 124 kN（推断：3 源可到 ~0.80 MN，待算）。**速度区间改动**：仅 −4.9%~+3.7%，**不足以解决**。
- **对既有结果的定位（推断，量级有事实支撑）**：实测峰值 1312.9 / 1371.4 kN 落在 EBD（1279）与 EBD+坡度（1603）之间，峰位里程与坡度差分峰一致 ⇒ **C1/C3/C5/C6 只能挪峰位不能降峰，是"制动权限地板 + 坡度差分"的必然结果**，不是开关调度问题。
- **不做的事**：本节完成前不新增任何控制器开关/参数组合的全程实验；不以"挪峰位"为降峰判据。若确认 EBD 包络必须满足，则 1+108 @70 km/h 结构性不可行，唯一物理侧出路 = 改编组（≥2 制动源）。
- **相关**：ADR-014/021/036（车钩力定位与档位）、ADR-042（主 claim 口径）、ADR-053/054（C 系列开关）、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「车钩力准静态可达下界」。

### ADR-055 复核状态（2026-11-08 追加，不改上文任何数值）

- **降级**：本 ADR 的**解释性结论**"3 列 × 1+108、70 km/h、含 −12‰ 与 EBD 要求的 1000 kN = 结构上不可达"**降级为待复核**，**不得**作为答辩口径，也**不得**写入论文/材料。
- **反证（事实）**：`docs/logs/verification/NEGATIVE_SEARCH_2026-11-08.md` 已查到 ≥3 条 <1000 kN 报道（胡晓宇 2022：1+108+1+108、12‰、918/810 kN；大秦 3 万吨试验单断面压钩力 966 kN；He 2025：2 万吨、780 kN）。
- **同上文数值的关系（事实）**：准静态下界表**本身不支撑"不可达"**——同表 `MIN(70 kPa)=599 kN` 已低于 1000；"不可达"只成立于**"必须保留 EBD/紧急权限"**这一附加前提（SERVICE 1003.9 / EBD 1279.3 / EBD+坡度 1602.6）。
- **引用纪律**：引用本条必须同时写明前提口径（"若须守 EBD 包络"），**禁止**概括成"单制动源物理不可达"。

## ADR-056 分段施加的制动距离代价与编组侧包络表；1000 kN 口径留白待定 - 2026-11-06

- **状态**：已计算并登记（**纯计算，不占机时、未改开关/配置/验收判据**）；**分级施加开关不实现，等口径拍板**。
- **背景（承接 ADR-055）**：ADR-055 给出"1+108 @70 km/h 若须 EBD 权限则结构性不可行"，并指出两条出路（分段施加 / 增加制动源）。本轮补上"分段施加愿不愿付距离"与"编组要改到什么程度"两笔账。
- **口径澄清（事实，先定语义再判读）**：`A_safe(v,d)=A_brake_safe(v)+A_gradient(d)`，70 km/h @−12‰ 为 `0.382 + (−0.1177) = 0.2643`；坡度只进"距离项"、不提升可用减速度。EBD 的 0.382 是**紧急制动能力**保证值，SERVICE（0.2935）**本就不在 EBD 距离承诺之内** ⇒ "SERVICE 停不进 EBD 距离"不是违规；日常调速的合法性由 **ATP 速度监督**（`v_allowed` 由 EBD 曲线反推）决定。
- **数值（距离，起 70 km/h@−12‰，D_EBD=801.8 m）**：单次 SERVICE 140 kPa **1 020.2 m（−218.3）**；2×70 kPa 间隔 3/5/8/10 s → **1 060.0/1 086.3/1 125.3/1 151.1 m**；单次紧急 **696.0 m（+105.8）**；紧急两段 5 s **756.9 m（+45.0）**；参考 140 kPa+ED **787.4 m（+14.4）**。
- **数值（峰值，同算例）**：单次 SERVICE 809.2 / 995.7 kN（起点 / s≈26.04 km）；2×70 gap3 **483.2/675.9**；gap≥5 **414.5/594.6**（**间隔 ≥5 s 峰值完全饱和，再拉长只付距离**，5→10 s 多付 64.8 m）；单次紧急 1 074.3/1 263.2；紧急两段 5 s 541.8/733.4。
- **二元结论（按口径分列，不选边）**：**口径 A（动作自身须停进 EBD 距离）**——SERVICE 路线**不可行且距离先破**（任何分段都差 218–349 m）；紧急路线**可行**，窗口 = 间隔约 **3–8 s**（<3 s 峰值破、>8 s 距离破）。**口径 B（EBD 仅为安全兜底、调速率由 ATP 提前量监督）**——**可行**：SERVICE 两段各 70 kPa 间隔 **3–5 s**，峰值 483/676（gap3）、415/595（gap≥5），距离代价仅 **+39.8/+66.1 m**（+3.9%/+6.5%），且不改变安全层紧急能力。
- **编组侧（新增表，1/2/3 制动源 × 四类包络；同一解析式、s∈[22,31] km 扫 50 m）**：1 源 1+108（10 988 t/1 317 m）436.4 / 1 016.4 / 1 252.6 / **1 575.5**；2 源 1+54+1+54（11 176 t/1 338 m）325.3 / 744.3 / 920.3 / **1 161.1**；3 源 1+36+1+36+1+36（11 364 t/1 359 m）297.1 / 556.2 / 685.5 / **863.1**。
- **结论**：① **"3 源能否接近 0.80 MN" = 能到 0.863 MN**（差 8%），到 0.80 需 4 源（~0.65 MN，**推断未算**）；② **守"全套包络（EBD+坡度）"必须 ≥3 源**（2 源差 161 kN、1 源差 575 kN），代价 = 编组 +3.4% 质量、+42 m 车长、结构改变研究对象；③ **守"常规调速包络"单源 1+108 已满足**（386–599 kN，余量 1.7–2.6 倍）。
- **留白（与指令第 4 条一致）**：1000 kN 守"全套包络"还是"常规调速包络"**由用户定**；在此之前**不写任何一条为"已达标"，不改验收判据**（仍为 `< 1312.9 kN` 有效峰值 + `route_completed`）。两种口径各自的下界与所需条件已并列写入诊断节。
- **不做的事**：不实现分级施加开关、不跑其活性校验/全程（结论依赖口径）；不新增其它参数组合穷举；不动 ED / 222 s 充风门 / 安全层。
- **相关**：ADR-055（下界模型）、ADR-014/021/036（车钩力定位）、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「分段施加的制动距离代价与编组侧补算」。

### ADR-056 复核状态（2026-11-08 追加，不改上文数值）

- **降级**：本条"守全套包络（EBD+坡度）**必须 ≥3 源**"是**准静态模型下的条件结论**，**待复核**；不得写成"单制动源物理不可达"。
- **依据（事实）**：`docs/logs/verification/NEGATIVE_SEARCH_2026-11-08.md` 已查到 ≥3 条 <1000 kN 报道（其中胡晓宇 2022 为 2 源、He 2025 为 2 万吨运营编组、大秦 3 万吨为 4 源），说明 ≥2 源确有实绩；但**本项目的"单源 + 三列 800 m 严格净空"组合在检索范围内无对照**，既无正面也无反证。
- **引用纪律**：引用本条必须带"若须守 EBD+坡度包络"前提，并区分"文献编组为多源"这一事实差异。

## ADR-057 C7 分级施加落地（默认关闭）；口径 B 为推定、非决议；六开关汇总表入档 - 2026-11-07

- **状态**：已实施（开关默认关闭）＋ 待用户确认口径（**推定 B，未成决议**）。
- **背景**：ADR-056 给出口径分歧（A 动作须停进 EBD 距离 / B EBD 仅作安全兜底、调速率受 ATP 提前量监督）并把口径留白。上级指示按 B 落地"分级施加"，同时要求：**B 未获用户明示前不得写成"已达标"**，C7 只做开关生效性验证。
- **本轮实施（事实）**：
  - `src/environments/train_env.py` 新增 `_ab_staged_command()` 与配置 `ab_staged_apply`（默认 `False`）、`ab_staged_gap_s`（默认 `3.0`）：SERVICE（140 kPa）首步降为 MIN（70 kPa），gap 秒后原样放行 SERVICE，触发 `train.py` 既有 notch 升级波（`_air_brake_upgrade_pending`）；**EMERGENCY 一律不拆**；只改 AB 指令，不碰 ED、不碰 222 s 充风门、不碰安全层。
  - `train_fleet_env.py` 透传两个键（`tr_cfg`）。
  - 单元级：`SERVICE→MIN`(0–3 s)→`SERVICE`(>3 s)、EMERGENCY 复位、RELEASE 复位 —— 已验证。
  - 诊断节 §八 第 1 条"分级施加暂不实现"为**当时状态**，由本条覆盖。
- **口径属性（关键，防误记）**：**口径 B 是推定采纳，不是用户明示决议**。ADR-056 的"留白待定"仍有效。因此：
  1. C7 的 6000 步活性校验只回答"开关是否生效"（首次分叉行号/时刻、AB 管压轨迹与断面力最大差）；
  2. **不写任何"口径 B 下达标"**，不改验收判据（`< 1312.9 kN` + `route_completed`）；
  3. 若用户改口守全套包络 → **C7 立即停**，转"3 制动波源编组"测算（下界 863.1 kN，编组 +3.4% 质量 / +42 m，ADR-056 表）。
- **新增归档（事实）**：诊断节新增「六开关（C1–C6）全程实测汇总」表——基线 1312.88 / 199 / 57.38 / 78.4 m / 27 140；C1 1295.99（−1.3%，超速 ×3）、C2 无作用对象、C3 1312.88（0%）、C4 1410.99（+7.5%）、C5 1817.73（+38.5%）、C6 1371.44（+4.5%，超速 ×16.5）。**六个开关全部只挪峰位/改编队松紧，无一降低 `b`**，与 ADR-055 下界（1003.9 / 1252.6 / 1575.5 kN）互相印证，作为论文"不做控制器微调"的直接依据。
- **后果**：C7 全程是否排入，取决于用户口径确认与活性校验结果；在此之前不排全程、不新增其它参数组合穷举。
- **相关**：ADR-055/056、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「六开关汇总」「口径 B 的推定属性与 C7 的定位」。

### ADR-057 补充-2026-11-07 · C7 6000 步活性校验结果（只验开关，不构成达标结论）

- **归档（事实）**：`fleet3_c7_staged_live6000_off_20261107`（开关关）与 `fleet3_c7_staged_gap3_live6000_20261107`（`ab_staged_apply=true`、`ab_staged_gap_s=3.0`），两轮同参、三件齐（`result.json` + `trajectory.npz` + `intervals.json`）。
- **开关生效性（过关）**：首次 AB 指令分叉 = **step 1752（175.3 s）**，第 2 列车 OFF `SERVICE` → ON `MIN`；断面力首次分叉 step 1783（滞后约 3.1 s）；管压系数分叉后 60 步内最大 Δβ = 0.0161。即"分级 + notch 升级波"链路真实工作，未绕过 ED / 充风门 / 安全层。
- **无结论（纪律）**：仅 600 s / 约 10.2 km 窗口、规则层固定策略，非全程剖面 → **不写"口径 B 下达标"、不写"C7 有效/无效"**，验收判据不变（`< 1312.9 kN` + `route_completed`）。
- **窗口内事实（只记录，不解释为机制）**：峰值 OFF 1073.82 / ON 1249.85 kN（+176.0）；超速步 199 → 235；`violations` 335 → 3 173；均速 63.85 → 64.08 km/h；最小净空 159.0 → 164.1 m；跟随列末速更低（16.17/15.84 → 14.07/13.43 km/h）。
- **后续**：按口径 B → 可排全程；用户改守全套包络 → C7 立即停，转 3 波源编组测算（ADR-056 表：863.1 kN）。

### ADR-057 补充-2026-11-07（二）· 时间分级方向废止，C7-S 空间分级落地；窗口判据未通过

- **方向更正（用户裁定，采纳）**：C7 的 600 s 负信号（+176 kN）不是"开关无效"，而是**实现方向错**——时间分级（全体先 70 kPa、gap 后放行 140 kPa）经 notch 升级波最终仍收敛到同一 b，只多一次跃变。**废止时间分级作为降峰手段**（`ab_staged_apply` 保留为已实现开关，但不再作为降峰候选）。
- **架构核对结论**：制动档位/管压/有效压力**均为每车独立数组**（`train.py:236, 599, 827-834`），但旧入口只有"源 + 波速传播"、多源硬编码双向 → 物理上支持空间分级、接口上不支持。**新增** `_apply_air_brake_command(stop_idx=)` + `TrainDynamics.apply_air_brake_zones(zones)` + `step_vehicles_ed_ab(ab_zones=)`；env 新增 `ab_zone_apply` / `ab_zone_count`（默认关，零回归）。
- **C7-S 实测（`fleet3_c7s_zone2_live6000_20261107`，k=2 前 SERVICE / 后 MIN，OFF 复用旧基线）**：首次分叉 step 1752（175.3 s），断面力分叉 step 1817；`physical_ab` 的段间档位差异持续 **163 个控制步**（非单步差）；600 s 峰值 **1105.20 kN** vs OFF **1073.82 kN（+31.4 kN）**；超速步 175（−24）、均速 63.96、净空 167.3 m（+8.3）、`safety_events` 16 774（−1 024）。
- **判据（用户增补，现已成为小窗口通行的硬门槛）**：600 s 窗口峰值**不得高于** OFF 基线 1073.82 kN → **未通过** → **不进入全程实验**；该归档仅作方向证据，不得引用为降峰结论。
- **假设 vs 实测（入 DIAGNOSTICS 表）**：k=2/3/4 的"用户公式"619.7/485.3/418.2（隐含非满段不制动）；70 kPa 下限 818.6/750.6/716.5；50 kPa 下限 711.1/607.2/555.2；实测 k=2 = 1105.2。**结论：单靠 k=2 前后二分不够，后续只做小窗口分配变体（k=3/4、后段改 50 kPa、前后反转）。**
- **3 波源编组方案**：`1+36+1+36+1+36`（机车 0/37/74，111 辆、11 364 t / 1 359 m、下界 863.1 kN）与论文改写清单已入 DIAGNOSTICS；属**研究对象变更**，须用户决策，未改任何 YAML/代码。
- **相关**：ADR-013（每台机车=智能体）、ADR-055/056、DIAGNOSTICS「C7-S 活性校验」「3 波源编组方案」。

### ADR-057 补充-2026-11-07（三）· k=3 两个变体：仅"后段 70 kPa"边际过窗口判据；50 kPa 因动态超调转差

- **实现（参数化，默认关）**：新增 `ab_zone_rear_notch`（`'min'` 默认 / `'cyclic'`，非法值构造期 `ValueError`），由 `_ab_zone_command()` 决定段 0 之外的档位；`train_fleet_env.py` 透传。段 0 固定 SERVICE；EMERGENCY 不分区；每段自段首发波、止于段末；不碰 ED / 222 s 充风门 / 安全层。构造期校验：k=3 → 段 `(0,37)/(37,73)/(73,109)`，`ab_active` 全列覆盖。
- **实测（6000 步，OFF 复用 `fleet3_c7_staged_live6000_off_20261107`，判据 = 窗口峰值 ≤ 1073.82 kN）**：

| 配置 | 归档 | 窗口峰值 kN | vs OFF | 准静态等效 | 实测/准静态**（口径已由补充（四）更正，本列作废）** | 判定 |
|---|---|---|---|---|---|---|
| k=3 后 MIN | `fleet3_c7s_zone3_min_live6000_20261107` | **1064.39** | **−9.4** | 750.6 | 1.418 | **通过（边际）** |
| k=3 后 CYCLIC | `fleet3_c7s_zone3_cyclic_live6000_20261107` | **1171.27** | **+97.5** | 607.2 | 1.929 | **不通过** |

- **副作用（同判据一并核对）**：k3-MIN 超速步 170（OFF 199）、均速 63.92（−0.1%）、净空 161.8 m（+2.8）、`violations` 92（OFF 335）→ 均不恶化；k3-CYCLIC 超速步 205（+6）、净空 152.6 m（−6.4）、`violations` 1 353（约 4 倍）→ 同时恶化。
- **首次分叉（两变体一致）**：`physical_ab` 首差 **step 1752（175.3 s）**；断面力差 >1 kN 于 step 1753/1754，>50 kN 于 step 1788/1796。组间档位共存 3 272 步（最长连续 2 678，k3-MIN）/ 2 782 步（最长连续 2 604，k3-CYCLIC）。
- **关键事实（比值分解）**：准静态等效随 k 与档位下调逐级下降（1003.9 → 818.6 → 750.6 → 607.2 kN），但动态超调同步上涨（69.9 → 286.6 → 313.8 → 564.1 kN）；**净变化 k2 +31.4、k3-MIN −9.4、k3-CYCLIC +97.5**。即"档位细分"带来的准静态收益被列内制动梯度造成的段界压缩力吃回。
- **k=3 不等于三档**：后两段共用同一后段档位，实际互异档位数仍为 2；k 的真实作用只是把 SERVICE 段由 1/2 缩到 1/3。若要真正的多档梯度，须给每段配不同档位。
- **口径更正**：补充（二）中"前 54 / 后 55"实为**前 55 / 后 54**（`divmod(109,2)` 段 0 多取 1）；"163 个控制步 / 断面力分叉 step 1817"阈值未记录，统一口径重算为 **2 093 步（最长连续 1 672）/ 力差 >1 kN 于 step 1754**。峰值与判定不变。
- **判定与待决**：仅 k3-MIN 具备排全程资格，但优势仅 0.9%（峰在 t = 570.3 s，近窗口末端）→ **是否排全程由用户决定**；k2 与 k3-CYCLIC 归档仅作方向证据。**本轮未跑任何全程；3 波源编组方案不动。**
- **相关**：ADR-055（下界结论）、ADR-056（编组包络）、DIAGNOSTICS「C7-S k=3 两个变体」。

### ADR-057 补充-2026-11-07（四）· k3-MIN 全程不通过；超调分解指向 ED/AB 协调而非制动波前

- **运行（事实）**：`fleet3_c7s_zone3_min_strict800_full_20261107`，`--steps 45000 --trains 3 --speed 70 --profile shuozhou_ningwuxi_beidaniu_49km --start-m 4290 --gap-offset-m 615 --finish-m 49600 --stop-on-coupler-kn 0`，三件齐；31 338 控制步、`elapsed_s=3133.8`、`full_route_completed=true`、均速 57.52 km/h、3 760 560 机械子步、0 未收敛、位移残差 7.56e-6 m、wall 2421.1 s。
- **四项判据（基线 = `fleet3_gap800_strict_production_70kmh_full_20261105`）**：`route_completed` true ✓；**有效峰值 1148.4 kN（−12.5%）** ✓；**超速步 278 vs 199（+39.7%）** ✗；**`min_gap_m` 75.10 vs 78.44（−3.34 m）** ✗ ⇒ **全程不通过（2/4 退化）**。峰值虽降，但代价明确，按既定判据不得写作"通过"。
- **两个峰值口径（必须分列）**：有效路段（领航头 ≤ 49.6 km）**1148.4 kN @ t=1443.2 s、尾列第 9 断面**（b=0.2601，`emergency` 58 车 + `min` 51 车，峰断面 `bpc=0.566` 波在途 ⇒ **EMERGENCY 波瞬态峰，非稳态分布峰**；准静态等效 931.1、超调 +217.2；相位 `V|R|B`）；不限路段（含越线后）**1246.6 kN @ t=2868.1 s、尾列第 25 断面**（= `result.json.summary.peak_kn`）。**引用时不得拿 1246.6 当有效峰值。**
- **窗口峰 1064.39（t=570.3 s）定位（事实）**：540–600 s 1064.4 / 600–660 s 942.1 / 660–720 s 1057.4 / 480–540 s 1032.4 ⇒ **是局部峰，不是主峰提前**（主峰晚 872.9 s，峰位由第 36 断面迁至第 9 断面）。
- **逐 100 s 超调（b=0.1961 稳态块，8 样本）**：+309.2 / +169.9 / +317.6 / +277.0 / +266.3 / +291.2 / +240.9 / +346.9，均值 **+277.4**、σ≈55 ⇒ **随相位波动，不是恒定值**；窗口内 313.8（前节）/309.2（按峰步实际 b 重算）属该区间偏高位置，未越界。b=0.3600（EMERGENCY）稳态块超调全为负；`b≈0` 时段剔除（常数项 216.6 无物理含义）。
- **分解方法与口径（本轮新增，纯分析未占机时）**：准静态部分改用**刚体解** `C_j = Σ_{i≤j}(m_i·a_r − T_i)`（容纳列内档位阶跃与车型分布），动态残差 `Σ_{i≤j} m_i(a_i − a_r)`；符号由动量平衡标定（准稳态步误差 0.0024 m/s²）。**峰瞬间不可精确分解**：峰步同一检验误差 0.307 m/s²（≈400 kN），故改为峰邻域 ±0.5 s 平均 + 单列"无法归因"。
- **k3-MIN 峰值四分（占瞬时峰值 1064.4）**：刚体/准静态（含**段界档位阶跃 + 坡度分布**）**446.3 kN（41.9%）**；持续相对加速度 **201.2（18.9%）**；亚秒波动（ED 往复 + 波前迁移）**260.3（24.5%）**；0.1 s 采样闭合差 **156.6（14.7%）**。
- **归因（事实）**：峰断面 **j=36 恰为段界（前 37 SERVICE / 后 72 MIN）**，峰时 `bpc` 全 1.000、压力变化率 0 ⇒ 波早已走完；71 个 ≥800 kN 断面峰中，波前沿 Δt 中位 **91 s**（不是波前峰），AB 指令 5.1 s vs 零假设 5.1 s（49%/49%，无关联），ED 斜坡 6.3 s vs 17.1 s（48%/27%，约 1.8 倍，有关联）；峰上升段紧随 ED 由 −538 回落至 −300 之后 1.0–1.4 s。
- **结论（推断）**：`313.8` 的可辨识动态来源是 **ED 与空气制动交替介入**，**制动波沿列传播不是峰值时刻的驱动项** ⇒ **下一个杠杆落在 ED/AB 协调**，多波源编组变更暂不成为首选；另有 41.9% 静态部分来自**段间档位差（0.149）本身**，属分配设计问题，与波前/ED 均无关。
- **推断边界**：以上为时序相关 + 量级一致性，非逐事件力分解；缺 0.0025 s 子步级逐断面力/加速度、逐车 ED/AB 指令时间戳，且 `controller_release_force_target_kn` / `controller_ed_hold_steps` 归档全 `nan`/0。
- **口径更正（三处）**：前节"实测/准静态 = 1.070/1.350/1.418/1.929"分母与峰时实际档位不匹配——OFF 与 k3-CYCLIC 峰发生在 EMERGENCY（b=0.3600），正确界 1205.5 kN，重算为 −131.7 / −34.2（均不构成超调），k2 +283.1、k3min +309.2；**"k3-CYCLIC 超调 +564.1"不成立**，其不通过依据改为峰值 1171.27 > 1073.82、超速 205 > 199、净空 152.6 < 159.0。
- **待决**：多波源编组改动仍等用户决策；k3-CYCLIC 判失败不重试；不再新增档位分配变体；本轮未改任何代码默认值（`ab_zone_apply` 仍默认关）。
- **相关**：ADR-055/056、ADR-014/021/036（车钩力定位）、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「C7-S k3-MIN 全程 + 动态超调分解」。

### ADR-057 补充-2026-11-07（五）· "紧急时禁用分区"前提不成立、缺陷实现已撤销；ED/AB 无交接空窗；档位细分静态收益有限

- **第 1 项前提核对（事实）**：k3-MIN 全程有效峰值 t=1443.2 s 的 "emergency 58 + min 51" 是**整列紧急波在途的瞬态剖面**：1441.2 s 16 车、1443.2 s 58 车、1445.7 s **109 车全 emergency**（峰后 2.5 s 波到列尾）。env 侧 `_ab_zone_command` 在 EMERGENCY 时本已返回 `None`（紧急期间不产生新分区命令），在途 MIN 波只会被更强档位升级 ⇒ **"分区在紧急时未失效"这一前提与归档事实不符**。
- **缺陷实现与撤销（事实）**：commit d9dae8b 在"分区→紧急"转换步清空 `_air_brake_pending`/`_air_brake_upgrade_pending`/`_air_brake_upgrade_delay` 以图重发整列波。单元复现：清空后 `_apply_air_brake_command(EMERGENCY, 0)` **入队 0 车**（源车已是 EMERGENCY，`train.py` 1094-1096 的源车秩条件为假）；6000 步窗口（`..._emgoverride2_live6000_20261107`）t=228.4–234.7 s 紧急波**冻结在 23 车**、后 72 车保持 MIN，EMERGENCY 命令时长 28.0 s → 60.2 s。⇒ 未实现"整列同一档位"，属**安全退化**，已 `git revert`（37f77e7），默认路径与 k3-MIN 逐位相同。
- **判据（事实）**：k3-MIN 基线窗口**本身已三项全过**（峰值 1064.4 ≤ 1073.82、超速 170 ≤ 199、净空 161.83 ≥ 159.0）；缺陷构建 1028.0 / 170 / 181.02 虽数值通过，但来源是紧急波冻结、后段少制动 6.3 s，**不得作为该改动的通过证据**，其归档不得引用。
- **第 2 项结论（事实 + 推断）**：38 个 ED 显著回落事件（幅度中位 124.1 kN、速率 1154.6 kN/s、回落到 439.4 kN 下限、事件时 AB 到位率中位 1.00）；17 个 ≥800 kN 局部峰中 83% 峰时 AB 到位率 ≥0.3、9 个峰 ED 落在 300.1–300.2 kN 下限；"ED 先撤、AB 未到"疑似空窗 n=19 且**全在缓解/自由运行相、0 个恢复 AB≥0.5** ⇒ **不存在交接空窗**，ED 回落时序开关（限幅/联动）**依据不成立、不实现**；推断上一节的 ED 相关实为"ED 到 −300 kN 下限 + AB 全列到位"共位，若做 ED/AB 协调，杠杆是 **AB 全到位时的 ED 幅值下限**。
- **第 3 项结论（事实）**：静态刚体解（c=0.1488 kN/(kPa·车)）现状 k3 段界阶跃 **246.5 kN**；4–6 档（ΔP 14–24 kPa）可压到 **164.5–183.2 kN**，代价为平均制动 +10–12%；保平均制动则尾档 48 kPa < MIN(70)。相对窗口峰 1064.4 仅 6–8% ⇒ **单靠档位细分不足以跨过 1000 kN，不排仿真**。
- **口径更正（补充）**：上一节"41.9% / 446.3 kN 静态段界阶跃"为刚体解合计，其中纯空气档位阶跃按本轮标定约 **246.5 kN**，其余约 200 kN 来自 ED 点力项与坡度分布；引用不得把 446.3 当"纯档位阶跃"。
- **未做（遵守边界）**：多波源编组、k3-CYCLIC 重试、档位分配变体穷举均未做；本轮未改任何默认值（`ab_zone_apply` 仍默认关）。
- **相关**：ADR-055/056、ADR-014/021/036、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「C7-S 紧急优先（第 1 项）：前提核对、实现缺陷与撤销；ED/AB 交接分析；档位细分静态估算」。

### ADR-057 补充-2026-11-08（六）· AB 全列到位时抬升 ED 下限（默认关）；400 kN 过窗口判据、450 kN 证伪；400 kN 已排全程

- **决策**：新增诊断开关 `ed_floor_ab_ready`（默认 **false**，零回归），仅在 AB 全列到位率 ≥ `ed_floor_ab_ready_ratio`（默认 0.9）时把循环期 ED 恒持下限由 300 kN 抬到 `ed_floor_ab_ready_kn`（默认 400）；其余时段保持 300 kN。实现落 `src/controllers/multi_loco_controller.py`（`_ab_arrival_ratio` / `_cyclic_ed_floor_kn`）两处同源替换（循环基线分支 + decompose 最终 floor 恢复），`src/environments/train_fleet_env.py` 透传，`src/evaluation/diagnose_low_level_control.py` 归档 `controller_ed_floor_kn`。ED 不新增 AB 源、不触碰充风门，抬高后仍经车钩力安全层与粘着/功率饱和。
- **依据（事实）**：17 个 ≥800 kN 窗口中 9 个峰时 ED 恰在 300.1–300.2 kN 下限且 AB 全列到位（上一节补充（五）第 2 项）；即制动需求被整体推给 AB，b 偏大。
- **窗口实测（6000 步，同参）**：ED400 → 峰值 **1048.59 kN**（k3-MIN 1064.39，−1.5%）、超速 170（=k3-MIN）、净空 161.96（≥161.83）、`violations` 92→**26**；ED450 → 峰值 **1070.52 kN（+6.1，退化）**、`violations` 119。分支进入 **12 240 车·步**（train0/1/2 占 91.3% / 77.5% / 35.2%）。生效期 |ED| 均值 437–491 kN、中位 438–485 kN。
- **判读**：**ED400 三项窗口判据同时满足 ⇒ 准予排全程**（已启动 `..._edfloor400_full_20261108`）；**ED450 不通过、不排全程**。400→450 有效 ED 分布几乎相同（400 已在多数高速步把分位顶到饱和），450 仅中列多约 50 kN 而峰值反而变大 ⇒ 该杠杆的有效自由度是"能否顶到饱和"，不是"限值再抬多少"（推断：ED 对峰值净效应非单调，中列继续加力加剧列间速度差）。
- **边界**：窗口不是全程验收；默认值未改（`ed_floor_ab_ready=false`）；全程结果出来前不得写"降峰达成"或"进入 1000 kN"。
- **相关**：`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「小节-2026-11-08（三）」；ADR-014/021/036；`docs/logs/STATUS_2026-11-08.md`。

### ADR-057 补充-2026-11-08（七）· ED400 全程结果：有效峰 1183.9 kN，判不通过，开关保持默认关

- **结果（事实）**：`..._edfloor400_full_20261108` 三列全程有效峰（领航头 ≤ 49.6 km）**1183.9 kN**，高于 k3-MIN 的 **1148.4 kN（+3.1%）**；有效段 >1000 kN 步数 381→**473**、断面步次 2 254→**3 134**。峰位由「尾列第 9 断面、t=1443.3 s」迁到「**中列第 34 断面、t=1344.7 s**」。超速 278→170、净空 75.10→80.88 m、`violations` 8 104→6 460、均速 +0.82 km/h。
- **判定（决策）**：**ED400 全程不通过**（峰值劣于基线且 >1000 kN）。运营类指标改善不能抵扣峰值判据。开关 `ed_floor_ab_ready` **保持默认 false，不晋升**；不排 450 kN 全程（其 6000 步窗口已证伪）。
- **教训**：600 s 窗口的峰值收益（1048.59，−1.5%）**不可外推为全程结论**；ED 下限的有效自由度是"把 ED 顶到饱和"，400 kN 已饱和，继续抬（450）只会加剧列间速度差。剩余实质杠杆回到档位细分（静态峰收益 6–8%）。
- **相关**：`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「小节-2026-11-08（四）」；`docs/logs/STATUS_2026-11-08.md`。

### ADR-057 补充-2026-11-08（八）· C 组两开关（ED 撤除时序 / 速度差协同收敛）全程均不通过，峰值在"两处结合部"间迁移

- **背景（承接（五）（七））**：结构性结论 = 峰值集中于缓解瞬态 +「一列 ED 满 / 一列 ED 空」。本轮把它转成两个**独立、默认关**的规则开关，用户给定三条硬约束：①禁止单侧加刹（C4 轮 1411.0 kN 反例）；②不碰紧急档位（紧急是 EBI 的结果，不是控制手段）；③默认关 = 逐位不变。
- **实现（决策）**：
  - `ed_release_timing_guard`（默认 false）：ED 撤除时序**状态约束**——本列发生撤 ED 事件（上一步 ED ≥0.30、本步 ≤0.05）且相邻列 ED ≥0.80 时，否决全撤、保住 50% 一档，至相邻列退出满 ED 或 20 s 持有窗到期；到期后须真正退出制动才重新解锁。做法同 `ab_gate` 否决标志，非限幅。
  - `speed_convergence_share`（默认 false）：|Δv| 超 1.8 km/h 时 `u = min(0.20·Δv, 0.30)` 按 `lead_share`(0.50) 分配——前车侧**只减 ED**（不新增 AB、不转牵引），后车侧加 ED；夹在两列之间的列两个角色同时生效。比例依据：ED 无延迟、无纵向冲动，AB 沿 1297 m 列需 ≈5.2 s 才到尾部；0.5 等额使每侧扰动减半，参数留 0.3–0.7 扫描。
  - 共用编队快照在**本步决策前一次采样**（各列上一步已提交 ED + 队首速度），三列看到同一份，无循环内先后偏差、无未来信息；两开关都关时整体跳过。**只动 ED**，不新增 AB 源、不改档位、不碰充风门/`new_source_veto`/车钩力安全层。
- **活性校验（6000 步，只作活性）**：窗口峰值 1064.39→(a) 1032.44 / (b) 1016.35，超速 170→171 / 313，净空 161.83 / →161.83 / 180.78。分叉时刻吻合：OFF 首现「一满一空 + RELEASE ≥20 s」= **82.1 s**，(a) 首次保位 = **76.4 s**（提前 5.7 s，正是撤 ED 那一步）；(b) 生效 52.3% 步、未满足份额 53.6%。**窗口 600 s 未覆盖主峰（1 344–1 443 s）⇒ 窗口数值不得作判据。**
- **全程结果（事实）**：判据 = `route_completed` + 有效峰 <1148.4 + 超速 ≤278 + 净空 ≥75.10。
  - (a) `..._edguard_full_20261108`：有效峰 **1191.1 kN**（+42.7，t=1344.1 s、**中列 #36**）、超速 **171**、净空 **80.39**、violations 3 401、均速 58.27 ⇒ **3/4，不通过**。峰时中列 ED 0.75 + SERVICE，**无 EMERGENCY**。
  - (b) `..._convshare_full_20261108`：有效峰 **1155.9 kN**（+7.5，t=1874.8 s、尾列 #45）、超速 **313**、净空 **83.12**、violations 3 466、均速 59.79 ⇒ **2/4，不通过**。峰时尾列 60.8 km/h + EMERGENCY。
- **判定（决策）**：两开关**均为分裂结果，保持默认 false、不晋升、不调参重跑**，报用户裁定（按 k3-MIN 先例不自行处置）。**单靠 ED 侧规则无法把全程峰值压到 1000 kN**：峰值在「尾列 #9 @1443 s（EBI 型）」与「中列 #34–36 @1344 s（纯制动压缩型）」之间迁移，任何"只加/只减制动"的杠杆压住一处即暴露另一处——与 ADR-055 下界、ADR-057（六）（七）同向。
- **教训**：①"禁止单侧加刹"能避免 C4 式压缩点迁移，但**不能避免峰值在结合部之间迁移**——问题不是"动几侧"，而是"只动 ED"；②等额分配下"前车减 ED"的加速效应会压过"后车加制动"，编队整体更快（均速 +2.27 km/h），超速判据反而失守（与 C5 的"只动后车"是同一枚硬币的两面）。
- **相关**：`src/controllers/multi_loco_controller.py`；`src/environments/train_fleet_env.py`；`tests/test_remote_ed_and_speed_share.py`；`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「小节-2026-11-08（六）」；`docs/logs/STATUS_2026-11-08.md`；ADR-055/056。

## ADR-058 规则层定位定稿：安全兜底 + BC 起点；峰值优化移交 RL；目标锁定"单源 1000 kN" - 2026-11-08

- **状态**：生效。
- **背景**：规则层侧已完成 15 轮整程单变量实验（C1–C7、空间分区 k3 系列、ED 侧两开关、70 kPa 档位轮、朔黄时序策略包），峰值区间 **1 148.4–1 500.7 kN**，**无一达到 1000 kN**；同时文献复核（`docs/logs/verification/NEGATIVE_SEARCH_2026-11-08.md`）查到 ≥3 条 <1000 kN 实绩，**推翻**"单源 1000 结构上不可达"这一解释性结论（ADR-055/056 已原位标"待复核"）。
- **用户决议（2026-11-08，不可让）**：目标 = **1000 kN**；**保持单制动源 1+108**；**不改多源编组**。
- **决策**：
  1. **废除**"规则层必须自己把全程峰值做到 1000 kN 以下才允许开训"这一前置条件（ADR-050 相关表述同步失效）。
  2. **规则层 = 安全兜底 + BC 起点**：职责是 ①守住硬约束（车钩力安全层 ≤1000/2250、ATP/ETCS、最小净空不劣化）；②给 RL 一个合法、可复现、默认全关的起点策略（全关基线：**1 312.9 kN / 超速 199 / 最小净空 78.44 m / route ✓**）。**峰值优化交给 RL**，规则层不再以压峰为 KPI。
  3. **开训两项前提（保留，不因本条失效）**：
     - P1（不退化）：BC 起点四项判据不得在后继改动中退化（`route_completed` / 有效峰 ≤ 1 312.9 / 超速 ≤ 199 / 净空 ≥ 78.44）。
     - P2（奖励有效性）：奖励必须**真能**驱动峰值优化——`coupler_peak` 实测占比 1.45% 不具此能力，已按实测把 `COUPLER_PEAK_W` 0.3 → **2.5**（实测口径占比 **10.9%**，反推值 2.26）。
  4. **C 组开关（C1/C3/C4/C5/C6/C7）保持默认 false、不晋升**（均为分裂结果，见 ADR-053/054/057 与（六））。`service_reduction_kpa` 新增为**默认 `None`（= 140 kPa 零回归）**的可配键，与 `ab_staged_apply`、`cyclic_release_kmh` 同属"参数化时序"能力，供 RL/后续实验调用，不进主训练默认值。
- **支撑事实（本轮三读数，整程）**：
  | 轮次 | 有效峰 | 超速 | 最小净空 | 均速 | 判据 |
  |---|---|---|---|---|---|
  | 全关基线 | 1 312.9 | 199 | 78.44 | 57.38 | 基准 |
  | k3-MIN（空间分区） | **1 148.4** | 278 | 75.10 | — | 3/4（规则层最好） |
  | 70 kPa（档位） | 1 318.5 | 287 | 76.25 | 58.00 | 1/4 |
  | C7 分级施加 | 1 500.7 | 235 | 76.36 | — | 1/4 |
  | 朔黄时序策略包 | **1 238.0** | **2 063** | **93.23** | **64.21** | 3/4（超速破） |
- **关键判读（事实 → 推断）**：
  - **事实**：规则层压峰与守速**互相拆台**——时序策略包把峰降 74.9 kN，代价是均速 +6.83 km/h、超速 ×10.4、单车最高 81.24 km/h（破 80 上限）。
  - **事实**：奖励侧 `speed_band` 在带内**恒为 +5.000（占比 54%）**，不带速度梯度；`coupler_peak` 仅 1.45%。
  - **推断**：上述两条**互为因果**——规则层只有"档位/缓解速度"两个旋钮，缺"何时少制动而不超速"的时间维度；而奖励又不对带内速度给梯度。⇒ 压峰必须由**能在时间维度分配 ED/AB 的策略**来做，即 RL；规则层做不到不是能力不足，而是**动作空间维度不够**。
  - **边界（未做）**：未跑"关 ETCS 重跑"的对照（仅做剔除统计）；未改速度带形态（需用户决策）；未做 50 kPa；未做多源。
- **后果**：①训练可以用**全关基线**作为 BC 起点启动（不受"规则层未达 1000"阻塞）；②论文/答辩中**禁止**出现"单源不可达 <1000"表述；③若要进一步解释"为何别人 780–966 kN"，可用"多源 vs 单源"这一**编组差异事实**（静态下界 −30%）+ "无三列 800 m 净距耦合"这一**场景差异**，不得归因为"MARS 做不到"。
- **相关**：ADR-050（开训规模口径）、ADR-055/056（已标待复核）、ADR-057（C7）、`docs/logs/diagnostics/DIAGNOSTICS_2026-11.md`「小节-2026-11-08（九）」、`docs/logs/verification/NEGATIVE_SEARCH_2026-11-08.md`、`docs/logs/STATUS_2026-11-08.md`。

## ADR-059 车钩超限项权重 6→15（schema v8）：梯度交换比修正，支撑 ADR-058 峰值目标 - 2026-11-09

- **状态**：生效（自下一次训练运行起；在跑 `trial40_v7` 不受影响，其结果按 v7 口径归档）。
- **背景**：ADR-058 已把"峰值优化移交 RL"并锁定目标 **1000 kN**（用户决议，不可让；用户 2026-11-09 重申"当然需要压到 1000"）。但 v7 权重下超限带梯度经核算**不足以承担该职责**。
- **证据**（梯度账 + 实证）：
  1. **梯度账（事实）**：`coupler_peak`（−4.7·(1−e^{−p̂})，饱和形）在 p̂≈1.45 处边际梯度仅 ~1.1/1000 kN，1300–1600 kN 运行带内近乎平坦；`coupler_over` 线性 −6/1000 kN ⇒ 合计 ~7.1/1000 kN。压峰 1450→1000 每峰值步仅挣 ~3.3 分；而头车偏离 v_ref 5 km/h 即损失 5~20 分/步、偏离持续数百步（一个制动段），峰值步每充风周期仅数十步 ⇒ **交换比不利**，"早而缓的分配制动"在目标里不划算。
  2. **实证（trial40_v7 前 30 集）**：20 集窗峰值 1392→1458 kN（持平微升）、超速（车·步）降 ~60%、violations +24%——优化器先收割速度合规的便宜梯度，未碰车钩，与梯度账预测一致。
  3. **判据①预判**：按本 ADR 补充块的 20 集窗口判据（末窗 ≤ 暖机窗 −10%），trial40 大概率不通过。
- **决策**（单变量，其余一切不动）：
  1. `COUPLER_OVER_W` **6.0 → 15.0**（`src/environments/train_fleet_env.py`；线性有界形态与 `COUPLER_OVER_CAP=2.0` 不变，上界 −12 → −30）。
  2. `REWARD_SCHEMA` → **`v8-overlimit-w15`**；v7 与 v8 结果**不可比**，各自归档、不得混比。
  3. **已考虑并排除**（留痕）：峰值项超限段陡化（与超限项线性分支冗余，且构成双变量）；新增均值项（出 ADR-021"不作均值最小化"边界，维持不变）；削弱速度/间距项（编队指标 = ADR-042 论文主张，不可让）。
- **量级安全性（推断 + 先例）**：上界 −30/步仍远小于已回滚的 `−80·ov²`（二次、无界趋势，ov=2 即 −320）；`speed_over`（10/km/h、不封顶）日常即达 −100 量级，value 尺度有先例；KL 早停与 ValueNorm 仍是护栏。
- **验收与升级路径**：v8 40 集探针（配方与 trial40 完全一致，仅此权重不同；串行排队自动接续，`MultiAgent_trial40v8`），判据①–④见本 ADR 补充块：
  - 通过（峰值窗口趋势向下且 violations 不同向上升）→ 续 200 集 → 1000 集；
  - 不通过 → 问题升级为**可达性**而非权重（仿真器内已知最好 = 规则层 k3-MIN 1148.4 kN），需用户在"接受次优峰值"与"重新辨析单源决议"之间拍板（ADR-058 决议未变前不改编组）。
- **阶段门判据①–④全文（2026-11-10 自退役交接文档 §10.4 迁入，SSOT 就地生效）**：逐集指标通道 = `reward` / `peak_coupler_kN` / `violations` / `gap_err_mean` / `gap_min_m` / `overspeed_car_steps` / `speed_mean_kmh` / `time_s`（+ `reward_term_log=true` 的 9 项 `term_sums`）。
  1. **判据①「峰值随集数的曲线」**：按 **20 集窗口**统计 `peak_coupler_kN` 均值与中位数；通过 = **末窗 ≤ 暖机窗（第 21–40 集）−10%**，且**无"连续 3 窗单调上升"**（发散前兆）。`1 000 kN` 只是最终达标线，阶段门不要求达标、只要求趋势正确。峰值曲线与 `violations` 曲线必须**同向下降**；若峰值降而 `violations` 升，判为假改善。
  2. **判据②「超速是否随峰值下降而上升」**：`ovs_rate = overspeed_car_steps / (3×109×steps)`（旧口径基线 0.1596%）；若某窗 `peak_mean` 下降 ≥5% 而同窗 `ovs_rate` 相对暖机窗上升 ≥50%（或越过基线），该窗判为**"以降峰换超速"**，**不得作为改善证据**；必须同时报 `speed_mean_kmh`，以区分"降峰靠整体减速"（均速掉）与"降峰靠更优制动力分配"（均速不动或上升）。
  3. **辅助判据③**：逐窗奖励分量占比——`coupler_peak` 占比下降必须伴随 `rel_anchor` / `gap_eff` **不塌陷**（塌陷 = 编队先坏，属另一种退化）。
  4. **判据④（用户新增硬约束）「峰值与 `violations` 必须同向」**：若某窗 `peak_coupler_kN` 下降但 `violations` 明显上升（≥ 暖机窗 +50%），该窗**一律不算改善**，即使判据①②都通过。
  5. **分段报（强制）**：每集都在 `route_end_m=49 600 m` 截断，须同时报 `head_position_m` / `route_end_traj_hits` 确认真的到末端；**未到末端（被 `max_steps` 砍断）的集单独标注，不得混进改善统计**。
- **训练运行的"完成"判据（2026-11-10 补，纠正 launcher 缺陷）**：训练任务**不得**沿用单列仿真的"三件套（`result.json` + `trajectory.npz` + `intervals.json`）"判完成——训练从不写 `result.json`。正确判据 = `run.log` 出现 `训练完成` **且** `train_history_*.csv` 行数 == `--episodes` **且** `exit_code.txt == 0`；三者不齐才允许写 `ABORTED_BY_INTERRUPTION.txt`。**事实依据**：2026-11-10 核查发现 `trial40_v7_20261109_010809` 实际 40/40 跑满、`exit_code=0`、看护记 `FINISHED`，却被 launcher 用 `result.json` 误标 `ABORTED_BY_INTERRUPTION.txt`（已就地纠正为完成态）。
- **同步落点**：`RESEARCH_POSITIONING.md` §1.6（−15.0/−30.0 + 归因改"硬顶/兜底"）；`AGENTS.md` 车钩力定位指针；`tests/test_coupler_reward_overlimit.py`（断言 −7.5/−30.0，3 passed）。
- **相关**：ADR-014/021（均值最小化边界，不动）、ADR-036（档位）、ADR-042（主张边界）、ADR-058（峰值优化移交 RL）；梯度账全文见本轮对话记录（2026-11-09）。

## ADR-060 线路数据全量入模：逐段限速 + 曲线阻力 + 表3 司机操纵基线 - 2026-11-09

- **状态**：决策（v8/探针在跑不受影响，按旧口径收账；新口径从 BC 重基线起）。
- **背景**：用户指令"肯定要动啊，这些东西要全部用上"——对 49.6 km 剖面源表（`reference/simulation/data_line/朔黄铁路_完整线路信息表_表3表4补充版.xlsx`，4 sheets/20 列）逐字段核实后发现仅 3 项入模（坡度 50 段 / 表4 选区段 / 里程截断），且存在**硬矛盾**：
  1. **限速**：段内实际限速 **75 km/h（44 km）+ 70 km/h（5.8 km）**，现行 `v_max=80`（对齐 Zhang2024"线路限速 80"）**高于线路限速**——审稿人拿源表一查即穿。
  2. **曲线阻力**：段内 **32 处曲线、最小 R=400 m**，未入模；曲线阻力 ≈1.7‰ 坡度当量（下坡时是天然减速项），缺它使制动需求**偏高**——是 1313/1605 vs 实车 945 差距的物理侧成分。
  3. **表3 制动/缓解位置**（真实司机操纵规程）：段内仅 **3–4 次制动、减压 50 kPa、触发 58–70 km/h**——与王蒙 2024 试验的 50 kPa 一致；现行 BC rel54 协议（减压 **70 kPa** + 缓解 54 km/h，override 落档）仍重于实录一档，是"平均状态低"的操纵侧最大解释。
  4. **实际速度列**：司机实际轨迹 32.6–68.6 km/h（全程未碰 80）——未作对照。
- **决策**（全部采纳）：
  1. **逐段限速生效**：`GradeProfile` 增加 `limit_at(m)` 接口（内置 75/70 分段表），env 的 v_max 逐位化、ATP 线速、奖励超线速项、规则层循环触发上限**全部联动**（触发上限 = 限速 − margin，margin 为 GA 旋钮）。
  2. **曲线阻力入模**：附加阻力增加曲线项 **w_r = 600/(R−55) N/kN**（TB/T 1407 系），曲率取逐 0.1 km 段（R=400 → 1.74 N/kN）；**物理 fingerprint 升级**，新归档与旧归档分口径。
  3. **表3 → "实测司机操纵基线"**：里程锚定循环制动轨迹（在 km X 制动、减压 50 kPa、km Y 缓解），产司机基线评估行（对照 Fu2019"司机驾驶"基线做法）；实际速度列作该基线的**验证对照**（仿真器复现司机速度轨迹的贴合度 = 仿真器有效性证据）。
  4. **口径分界**：trial40_v7/v8、阶梯探针（恒坡 −9.4‰，不受限速/曲线影响）、云 GA（15:15 出）= **旧口径**归档（GA 结果仍证明优化空间存在性）；**新口径**从 BC 重基线起 → GA 重跑 → v9 训练。
- **后果**：新旧口径归档**不可直接互比**（两侧物理同源铁律）；预期新 BC 峰值**低于** 1605.6（曲线阻力减速 + 限速压触发带），1000 kN 可达性边际改善；规则层触发逻辑变更使 BC 协议保真常量需重标定（GA gen0 自检用新常量）。
- **同步落点**：`VALIDATION_BASELINE.md`（物理口径）、`TRAIN_DYNAMICS_KNOWLEDGE_BASE.md`（曲线阻力）、GA 脚本旋钮表（trigger 改相对限速偏移）；表3/王蒙进 `REFERENCE_INDEX`（ADR-061 阶梯汇合时一并登记）。
- **相关**：ADR-002（v_max=80 出处，部分修订）、ADR-036（档位不动）、ADR-058/059（峰值目标与权重，不动）；源表核实记录见 `.codebuddy/memory/2026-11-09.md`。

## ADR-061 删除拍脑袋间距参考线，编队间距统一到 ATP 同源体系（_formation_ref_gap） - 2026-11-09

- **状态**：决策（已全部落地执行，26 个相关测试过；探针 R_sim 出来后双阶梯汇合数字以诊断日志补记）。
- **背景**：用户连环追问 `target_gap=100 m / headway=5 s` 参考线的出处，要求**外部独立文献锚**（严禁本项目文档互证）。扩大检索（Muniandi 2020 / Wu 2024 / 包神 3.5 万吨实测 / Song2026）后确认：
  1. Shift2Rail TD2.8 virtual coupling 的主流安全间距范式 = **"制动距离内运行"**（Muniandi 2020, IET ITS 14(6):611-619, DOI 10.1049/iet-its.2019.0694，一手全文确认）；
  2. VC headway 设计族 = "常数最小间距 + 速度比例动态分量"，重载场景 time headway 更优（Wu 2024, ASME JDSMC 146(4):041008, DOI 10.1115/1.4065401）；
  3. **100 m / 5 s 无任何直接文献数值锚**（属拍脑袋参数）；"half the service braking distance" 经一手核实**不存在**于 Muniandi 2020 全文，不引用；
  4. 包神 3.5 万吨重载群组国家实测（2025-12-08，重车追踪 1091 m / 空车 943 m @ 60 km/h，科技日报+央视网独立报道）与本环境初始净空 885 m 同量级，可作非循环外部锚。
  同时本项目奖励体系 gap_eff/gap_danger 本就以 **d_eff = 1.1×d_safe（ETCS 曲线）**为目标——100 m 参考线从不进奖励，只作诊断参考/初始布置基准/obs 归一参考，属**冗余且无锚**的第二口径。
- **决策**：
  1. **全删 100 m / 5 s 参考线**（`target_gap`/`headway_s`/`_dynamic_gap()`），编队间距统一到 `_formation_ref_gap(i) = GAP_EFF_MARGIN(1.1) × d_safe`（ATP 同源，与奖励 gap_eff 目标一致，消灭双口径）。
  2. **fallback**：朔黄陡坡下 EBD 数学发散（净减速 ≤ 坡度加速，物理正确行为）⇒ `_fallback_d_safe = v²/(2×1.5) + 2v`（简化制动模型，物理同源）；主链参考 220 m → **190.7 m**（−13%，行为连续）。
  3. **论文三层主张**：安全间距 = 1.1×EBD（比 Shift2Rail VC"制动距离内"更保守，引 Muniandi/Wu2024）；初始净空 885 m 对照包神实测 943–1091 m（非循环外部锚）；编队凝聚目标不再使用固定米数。
- **改动面**：`train_fleet_env.py`（13 处 `_dynamic_gap` 调用改 `_formation_ref_gap`；势场惩罚改用真实间距，消除 obs[1] 反推耦合）、`physics_config.py`、主 YAML、`diagnose_low_level_control.py`、`evaluate_fleet.py`、`train_fleet.py`（legacy，`--target_gap` 传入即报错）、GA 旋钮表、tests 4 文件（布置参考断言改 `_formation_ref_gap()`；randomization 偏移 −180 → −120 保持"紧间距触发 EBI"意图）。
- **后果**：⚠️ 旧 checkpoint 的 obs 归一化与新 obs[1] 分布不匹配（参考值变了）→ v8 resume 早期集 reward 波动大属预期，或接受差异直接进 v9；阶梯汇合（王蒙 945 + 张二田带 + 探针 R_sim）等探针归档出数后在诊断日志补记。
- **相关**：ADR-026（ATP 对齐两段式，本决策是其延伸收敛）、ADR-036（车钩档位不动）、ADR-048/049（初始净空 885 m 不动）。

## ADR-062 NMPC 代码全量移除 - 2026-11-09

- **状态**：决策（已执行，验证全绿）。
- **背景**：ADR-042 已宣布 NMPC 退出主表（"方法与场景不匹配，忠实复现不成立"，仅留 related work 文本）；用户指令"NMPC 完全没用了，可以全部移除相关逻辑"。确认 **NMPC（casadi+IPOPT 经典 NMPC）与 Tube MPC（Song2026 主基线，代码侧尚未实现，仅文献占位）是独立两物**，删 NMPC 不影响未来 Tube MPC 实现。
- **决策**：全删 NMPC 逻辑链——`src/controllers/nmpc_controller.py`、`tests/test_nmpc_controller.py`、`evaluate_decompose.py` 的 mpc 桥接（~260 行：import/挂载/动作函数/CLI 参数/--mode mpc 枚举/结果行）、`dump_eval_traj.py` mpc 字段与分支、`test_metric_accounting.py` 中 NMPC stub 测试 12 个（①⑤ 口径回归测试保留）、`params.py` 相关注释改"NMPC 已移除（ADR-062）"。
- **验证**：`test_metric_accounting` 8/8 过；全量 729 测试 727 过 / 2 失败（经甄别为 ADR-061 布置参考变更的 pre-existing 失败，已修复，与本手术零交集）；grep nmpc 全仓零命中；casadi 不在 requirements。
- **后果**：evaluation 的 `--mode mpc` 不再存在（旧脚本传入即 argparse 报错，属预期迁移）；MPC 主基线 = Tube MPC（following Song2026），实现排期不变。
- **同步落点**：`MPC_BASELINE_KNOWLEDGE_BASE.md` 标注 NMPC 代码已删除。
- **相关**：ADR-042（NMPC 退出主表）、ADR-037（MPC 对比口径）。




## ADR-063 车钩超限项权重 15→60：修复"超限经济中性"——v0→v9 无进展根因 - 2026-11-11

- **状态**：决策（代码/测试已落地，冒烟验证进行中）。
- **背景**：v9 L1 云训（seed0 ep1-20 全剖面 41.1 万步/集）reward 分量实测（DIAGNOSTICS_2026-11 当日条目）：正项工资 ≈ +7.07/步（rel_anchor 3.62 + gap_eff 3.45，已拿满 90%），车钩平均税 -2.29/步（平均 p̂≈0.67）。**决定性定量**：ADR-059 的 15.0 下超限步（p̂=1.43 → over=0.43）仅罚 -6.5/步 < 工资 +7.07 → **车钩冲破 1000 kN 在经济上中性（冲高步净 +0.5）**。冲高是低频事件，线性 per-step 罚摊薄后（-0.06/步）毫无威慑。此为 v0→v9 所有训练曲线平庸（peak 1428→1532 不降、overspeed 失控、BC 起点被带偏）的统一根因。
- **决策**：COUPLER_OVER_W 15.0 → 60.0（REWARD_SCHEMA 'v8-overlimit-w15' → 'v9-overlimit-w60'）。超限步 -25.8/步，净 -18.7/步（亏 2.6 步工资），超限在经济上不可行。**形态不变**（线性 + CAP=2 封顶，上界 -120）：规避 ADR-043 回滚的 -80·ov² 教训（平方+无界+每步爆炸）；且 speed_over（10/km/h 不封顶）日常可达 -100 量级，value 尺度有先例。
- **零回归面**：仅一个标量常量；不动物理/规则层/观测/BC 标签生成；其余奖励项全部不动（speed_band ref 形态的深负是 RL 未贴参考的**表现**而非设计缺陷，v10 冒烟后单独归因，避免多变量混淆）。旧 ckpt 不跨 schema 复用（BC warm-start 重建）。
- **验证**：tests/test_coupler_reward_overlimit.py 更新（1.5×→-30.0、限幅→-120.0）；reward/coupler 相关测试套件回归中；本地 1 集全剖面冒烟（判据：①超限步 over 罚显著转深负 ②KL 无早停 ③物理/规则层行为零变化）。
- **相关**：ADR-058（峰值目标移交 RL）、ADR-059（6→15，本次是其延续修正）、ADR-043（形态）、DIAGNOSTICS_2026-11 当日条目（根因证据）。

## ADR-064 训练预算与决策间隔口径重建：废止"1400 集"硬指标，改以 env-steps/更新次数 + 验收指标饱和判据定档 - 2026-11-11

- **状态**：决策（口径原则即刻生效；**具体档位待 ADR-064 附带的 pilot 实验结果定**）。**部分覆盖 ADR-017 §"总训练量达标为硬要求"中的 1400 集数值**（该条的方法论原则"训练量需达标"仍有效，被废止的是"以 1400 这个数字为达标线"）。
- **背景（口径漂移的完整链条，均为本轮一手核实）**：
  1. ADR-017（2026-09-16）引 Guo2025「用 1400 episodes」补足训练量。**本轮在 `docs/papers/03_formation/Guo2025_MARL_PlatoonConsensus.txt` 参数表中核实 Guo2025 实际为 `Experience horizon 1024 / 512`、`Clip 0.2`、`Entropy loss 0.01`** —— 即 1400 集是**固定短 horizon（512–1024 步/集）**口径下的集数。
  2. 2026-10-21 训练时域改为全剖面（`curriculum: "31500:0"` + `route_end_m` 截断），单集变为 **≈10.28 万原始步（4 轨迹 × 25 703 步）/ 13.3–13.4 min**（v10 L1 实测）。集数**未随之换算**，实际样本量相对 ADR-017 意图放大 **≈21×**。
  3. 同期 YAML 注释推出「n_env=4 并行 ⇒ 3.4 min/集、1400 集 ≈79 h≈3.3 天」——**该推算错误**：13.4 min 已是并行后的整集墙钟，并行提高吞吐不缩短单集；实测 1400 集 = **312.7 h ≈ 13.0 天/seed**（低估 4×）。三处文档对同一量给出 3.3 / 10.6 / 13.0 天三个互斥数字，SSOT 已漂移。
  4. v10 L1 实测：10 集 loss 0.400→0.080（−80%）但 `peak_coupler` 稳定在 1334–1510 kN（均值 1397），**学习在发生而验收指标不动**；KL 在 10 集内早停 3 次（epoch 4/10、6/10、8/10）⇒ 单次更新吸收 10 万步已饱和。
- **文献证据（本轮 22 篇在线检索 + 本地全文核实，清单见 `REFERENCE_INDEX.md`「ADR-064 训练设置证据组」）**：
  - **同领域每集步数分布**：Zhang2024 DQN ≈15（Δt=100 s）、Zhang2024 Q-learning ≈10（1e6 交互/1e5 集）、Si2025 70（700 s 窗、Δt=10 s、2.5×10⁵ 集）、Jing2025 20、Zhang2021 ≈200、Guo2025 512/1024、PLOS-ONE Huang2025 ≈5 050（Δ=0.02 s、约 80 集收敛）。**区间 10–5 050；本项目 10 281 处于高端，此前"数量级离群"的表述过度，已更正**。
  - **集数量级**：文献主流 10³–10⁵（Tang2026/MAPPO 1e4、Zhang2024 1e4–1e5、Si2025 2.5e5、Wang2026 2500–5000、Song2026 2000、Guo2025 1400、Zhang2021 200）。**核心差距在"总更新次数"：本项目 30 次（计划 1400），文献 80–2.5×10⁵。**
  - **决策间隔不是越细越好（定量）**：Kalyanakrishnan 2021《An Analysis of Frame-skipping in RL》Acrobot/Sarsa(λ)/8 000 集：γ=0.9 时 d=1 为 −123.1 而 d=2 恶化到 **−346.6**；γ=0.999 时 d=1 为 −95.8、**d=3 最优 −72.7**。⇒ **放大 d 是净收益的前提是 γ 同步放大**，否则反向恶化（本文并给"惯性代价" `Δ_M ≤ 4R_max` 上界与 `‖V*−V*_{M_d}‖` 的 γ^d 型界）。Karimi2022（IROS）给出换算口径 `γ=exp(−τ·dt)`、`τ=−log(γ_base)/dt_base`。Treven2024（NeurIPS）实测控制时长可学后交互 200→24（−88%）且性能不降、标准 SAC 在高频下显著变差。Patel 2025（ICLR）指出慢频率的难点是"序列内每个原始动作都要有学习信号"。
  - **episode 长度可自适应**：AELA（arXiv 2505.19637）用"先短后长 + 熵驱动"加速收敛，机理=同数据量下短集切出更多轨迹、探索多样、避免在 dead-end 状态空转。
  - **状态是否含绝对位置不是领域约束**：Zhang2024（`P_k`）、Si2025（`X_k`）、Wang2026（`x`）、Huang2025（位置+速度+剩余时间）含；**Hua2024（`[v, v_diff, vh, d, u]`）、Zhang2021（`(δ,ν)` 相对间距/相对速度）不含**。⇒ 本项目 `obs[6]/obs[9]` 的绝对里程是**设计选择**，不是必须，它才是"训练必须全长"的根源。
- **决策（四条原则 + 一条换算口径）**：
  1. **可比量唯一化**：训练量一律同时报 **episodes × 平均每集步数 = 总 env-steps**，以及**梯度更新次数**。禁止只报集数（本 ADR 的病根）。
  2. **`episodes` 不再是硬指标**：YAML 中 `episodes` 降级为"运行预算"，达标判据改由验收指标饱和曲线决定。
  3. **饱和判据用验收指标，不得用 reward**：以 `peak_coupler_kN` / `violations` / 编队指标的 10 集滑动窗口为准 —— 连续 2 窗不改善且斜率 <5%/窗 ⇒ 判饱和；`best` 连续 15 集未刷新作辅助。理由：本项目 reward 被 `speed_band` 主导（实测 −5.7k～−160k 波动直接决定 reward 排序），用它判饱和等于自欺。
  4. **改善必须超出多 seed 组间带宽**（3–5 seed 的 SD），否则视为噪声。
  5. **决策间隔与折扣联合换算（保留物理视界 91 s）**：现行 `decision_interval=10`（=frame-skip d=10, dt=0.1 s）配 `γ=0.999/λ=0.99` ⇒ 有效视界 91 决策步 = 91 s ≈ 空气制动波滞后，**该自洽性成立，不改**。若调整决策间隔 dt 秒，须同时重算：`γ` 按 `exp(−τ·dt)`（τ=−ln(0.999)/1.0），`λ` 按目标视界 91 s 反解 —— dt=5 s ⇒ γ≈0.995/λ≈0.950；dt=10 s ⇒ γ≈0.990/λ≈0.899。**禁止只改 dt 不改 γ/λ**（即 Frame-skipping 文献中 γ=0.9/d=2 的失败组合）。
- **待定（本 ADR 不拍死）**：具体训练档位（集数 × 每集长度 × 决策间隔）由 pilot 实验定，档位候选与成本见下条「pilot 协议」；若饱和点对应总 env-steps 远超预算，则改走"obs 局部化（去绝对里程）"另一条线（另立 ADR）。
- **pilot 协议（排队执行，与在跑长训串行，禁并发）**：同 seed、同 BC 起点权重（`bc_warmstart.pt` + `--resume-weights-only`）、各 40 集，三组：
  | 组 | decision_interval | 每集 | 起点 | 目的 |
  |---|---|---|---|---|
  | E0 基线 | 10（1 s） | 全长 2 570 s | 4 300 固定 | 复用 v10 L1 实测，不重跑 |
  | E1 | 100（10 s） | 700 s（7 000 原始步） | 随机 4 300–46 000 | 贴 Si2025 口径 |
  | E2 | 100（10 s） | 700 s | 4 300 固定 | 隔离"随机起点"的贡献 |
  判据：① `peak_coupler`/`violations` 相对 E0 不退化（>105% 即否决）；② KL 早停频率下降；③ 40 集内是否出现 peak 下行斜率（E0 在 30 集内从未出现）；④ E1 vs E2 量化随机起点的代价/收益。单组成本 ≈ 40×54 s（n_env=4）≈ 40 min，两组 ≈ 1.5 h。
- **后果 / 待办**：① YAML 注释的 4× 机时错误与 `episodes: 1400` 的"必须、不接受减量"表述须在本次 L1 收口后更正（**训练在跑期间冻结闭包，不得改**）；② pilot 结果回填本 ADR 后定档；③ `PROJECT_PIPELINE.md` §4.3.5「规模训练 1400 集」改为"档位待 ADR-064 pilot 定"。
- **相关**：ADR-017（被本 ADR 部分覆盖的 1400 集数值）、ADR-063（v10 L1 的 W=60，本轮数据来源）、ADR-042（跨线零微调，与 obs 绝对里程冲突，另案）、`docs/REFERENCE_INDEX.md`（22 篇映射）、`LEARNINGS.md` LRN-20261111-003（照抄单篇集数不换算口径的教训）。
- **执行闭环（2026-11-12，后补）**：待办 ③ 已执行 —— §4.3.5 段 3 的「1400 集」已划除并改标"档位待 pilot 定"，原文按月经迁至 `docs/logs/progress/PROGRESS_2026-11.md`；`SERVER_OPS.md` 中 358 h/515 元/89 h/600 元 的未批准参考值同时作废。**训练量档位仍未定**（pilot 已中止），现行口径见 `PROJECT_PIPELINE.md` §〇 0.3。待办 ① 仍挂 ⏸（训练闭包冻结）。

## ADR-065 架构定位更正：现行"RL 定策 + 底层安全执行"= constrained residual RL（2018 范式），能力上限 = base；据此升级为档位级 RL - 2026-11-11

- **状态**：决策（定位与方向即刻生效；**代码改造与验证按 §实施顺序执行**）。**部分修订 ADR-013 的执行形态**（"单套 RL + 底层规则执行"的**分层结构保留**，但"RL 只做调制"这一动作语义废止）；**ADR-013 其余内容（编队=目的、单套 RL=手段、禁两层 RL 叠加）不变**。
- **背景（事实链，全部本轮一手核实）**：
  1. **十轮训练从未达标**：v0→v10 各版本 `peak_coupler` 在 1200–1530 kN 徘徊，**没有一次 <1000**。
  2. **近期确定性口径同样不达标**：`fleet3_bc_adr060_full_20261110` = 1315.60 kN；同轮 GA knob 优化 = **1163.69 kN**（−11.6%，viol 2053）；`fleet3_gap800_strict_production...20261105` = 1312.88 kN；D-Rule GA best v60 = 1332.98 kN。⇒ 区间 **1163–1333**。
  3. **v10 seed0 ep13 确定性全程评估（2026-11-11 21:22 起，实测）**：peak **1280 kN** @25200/31500 步、越限 **13 482**、速度带 100%。⇒ **确定性也守不住，且中途恶化（1188→1202→1280）**。用户"从来没低于 1000"的判断成立。
  4. **规则层已是极限**：12 旋钮 GA 全局搜索的最优也停在 1163.69 kN，超线 16%。
- **诊断（本 ADR 的核心结论）**：现行架构在数学上等价于 **constrained residual RL** —— 论文范式由 Silver et al. 2018《Residual Policy Learning》（MIT）与 Johannink et al. 2019《Residual Reinforcement Learning for Robot Control》（Berkeley Levine 组 + Siemens, ICRA）提出，定义为 `final action = base action + residual`，并明确其变体为"把 residual 限幅到 base 输出的一定比例，形成围绕经典控制的 exploration tube"。我们的实现逐字对应：`final_ed = clip(baseline_ed + 0.5·ed_mod)`（`train_fleet_env._step_decomposed`），base = `MultiLocoController` 规则循环制动排程。
  - **该范式的固有边界**（文献原文定位）：residual 只做 *fine-grained corrections*，**不改变 base 的结构性决策**。⇒ **峰值下限 = base 的能力上限 = 1163.69 kN**，与训练量、奖励权重、episode 数无关。
  - **这也解释了全部异常**：① 加 `COUPLER_OVER_W`（15→60）无效——只改 residual 的方向，改不了 base 相位；② KL 在 epoch 4–8 频繁早停——residual 撞 ±0.5 边界，梯度被 clip；③ loss 降 80% 而 peak 不动——tube 内已无更多可学；④ 加集数无效——表达力固定。
- **⚠️ 新颖性更正（用户 2026-11-11 直接指出）**：**"RL 定策 + 底层安全执行"不构成任何架构新颖性**。它 = residual RL（2018），是 robotics 的标准做法（constrained residual RL 即其安全变体）。此前文档（含本会话早期表述）把它当作卖点或"会因升级而失去的优势"，**均为错误**。⇒ **本路线没有"可失去的新颖性"，只有可换来的能力**。该表述列入**不可主张清单**（见下）。
- **决策**：
  1. **废止"RL 只做 ED/AB 调制"的动作语义**，升级为**档位级控制**：动作 = 每机车 `[ed_cmd, ab_notch ∈ {0,…,N}]`，**0 = 缓解**，使策略能直接决定循环制动的**施加/缓解相位**（这才是压峰的杠杆）。
  2. **规则层降级为安全否决通道（veto）**，不再担任排程者：保留 ①车钩 ≤1000 kN 硬约束（`enforce_coupler`）②最短充风 222 s 纪律（ADR-018/020 的 `new_source_veto`）③ETCS/ATP。RL 越界动作被否决时**必须计量**（触发计数、否决后轨迹偏离量），作为"硬保证通道"的可测证据。
  3. **实施顺序（成本由低到高，逐级止损）**：
     - **S1 参数化探针**（1–2 天，~10 元）：让 RL 输出 3–5 个**规则层参数**（缓解阈值/再制动触发/目标速度带/ED 增率），规则层按新参数执行。判据：若确定性峰值仍 ≥1160 ⇒ 参数空间无效，直接进 S2，不再调参。
     - **S2 档位级改造**（2–3 天）：动作映射改写 + veto 接口 + 单测/300 步冒烟。
     - **S3 小规模验证**（1–2 天，20–30 元）：60 集 × 2 seed，看确定性峰值是否出现下行斜率。
     - **S4 正式训练**（3–5 天，50–100 元）：60–100 集 × 3–5 seed + 确定性评估。判据：**≤1000 kN（首选）/ ≤1100（可接受，转叙事降档）/ >1100 且无下行（判物理上限，停止追加预算）**。
- **贡献重新定位（路线升级后仍然成立的 delta，按强度排序）**：
  1. **三要素交集**（ADR-045 C-GAP-01）：「多列车组（智能体粒度=列车）× 车钩力进 RL 决策目标 × MARL」——最近邻三篇各缺一角（高济康2025 缺 MARL / 谌墨2024 缺车钩力 / Song2026 非 RL）。**不依赖架构新颖性**。
  2. **档位级 MARL × 多列编队**：本轮核实的档位级直控工作（Zhang2024、Tang2020、清华博士论文 IDS+IDQN、中文 DQN 8 档、河南科技2025）**全部是单列车或单列车内多机车**，多列车编队下的档位级协同**据系统检索未见**。⚠️ **该主张须先补专项负结果检索**（`docs/logs/verification/NEGATIVE_SEARCH_YYYY-MM-DD.md` + `search_ledger`），否则只能写"据系统检索未见（截至日期，通道 X）"。
  3. **否决式安全层的可测证据**：veto 触发率、否决后偏离、无越限残留——把"硬承诺"从叙事变成计量（ADR-034 允许的两条 delta 之一）。
  4. **residual 上限的实证**：同仿真器/同 base/同口径的四行确定性对比（M0 纯规则 / M1 residual 全通道 / mask-ED / mask-AB）+ v0→v10 十轮曲线 ⇒ "长大下坡循环制动场景下，residual-on-rule 的峰值上限由 base 排程决定"这一结论，30+ 篇同类工作无系统报道（它们都在单列直控范式内，不必面对此问题）。
- **不可主张清单（在本 ADR 与 ADR-034 基础上追加）**：
  - **"RL 定策 + 底层安全执行"的分层架构本身**（= residual RL 2018，非本项目创新）；
  - 机车级 ED/AB 分工、车钩力进状态/奖励、AB 最小充风（ADR-034 原有，继续有效）；
  - "首次/首创"类措辞（一律改"据系统检索未见"）。
- **与 ADR-013 的关系（明确边界）**：ADR-013 禁的是"编队层 RL + 列内层 RL 两套叠加抢同一执行器"——本 ADR **不违背**：仍只有一套 RL；只是把它的动作语义从"增量调制"改为"档位直选"，规则层从"排程者"变"否决者"。ADR-013 的"编队=目的、MARL=手段""单套 RL"两条主线不变。
- **后果 / 待办**：① S1 探针需先确认规则层参数是否可在 episode 中途变更（若只能 reset 时设定，则退化为"每集一组参数"，时序调整能力受限——**须先核实再动手**）；② 本文档涉及的 obs 绝对里程问题另立 ADR（跨线 H3 前置）；③ `AGENTS.md` / `RESEARCH_POSITIONING.md` 中把"RL 定策 + 底层安全执行"当结构卖点的表述，需在文档修订窗口内改为中性描述 + 指向本 ADR。
- **相关**：ADR-013（执行形态被本 ADR 部分修订）、ADR-042（主 claim 不受影响：仍为编队指标，车钩 ≤1000 是门槛而非卖点）、ADR-034（不可主张清单，本 ADR 追加一项）、ADR-063（W=60 无效的解释）、ADR-064（训练预算口径）、ADR-045（C-GAP-01 三要素交集）、`LEARNINGS.md` LRN-20261111-004（跨物理版本引用教训）。

## ADR-066 主路线冻结与阶段化：四阶段顺序 + 修订门槛 - 2026-11-12

- **状态**：决策（**主路线即刻冻结**）。本 ADR 是后续执行的唯一顺序依据；ADR-065 的 S1/S2 已执行完毕（1 失效、1 失败、1 崩溃），其"实施顺序"一节被本 ADR 的阶段化取代，其余内容（架构定位、不可主张清单）继续有效。
- **背景（为什么要冻结）**：2026-11-11 至 11-12 的 24 小时内，执行方向被连续临时修改 5 次（S1 参数化 → S1-v2 尺度重标定 → S2 绝对档位 → S2-v2 档位保持 → 试图重写精简控制器），每次都在**未完成前一阶段判据**时切换，导致：① 已跑数据无法接到下一阶段（对照关系断裂）；② 训练资产（v10 ep14、S2 ep41）语义失效；③ 部分改动（如新建 `simple_cyclic.py`、新建 `docs/MASTER_PLAN.md`）未经批准且违反文档治理，已回滚。用户 2026-11-12 明确要求："做一个大的规划，后面发现的东西不可以打乱原来的规划，除非有非常充分的证据"。
- **决策一：主路线四阶段（顺序不可跳）**
  | 阶段 | 内容 | 通过判据 | 成本 |
  |---|---|---|---|
  | **1（当前）** | 修 `get_action_notch` 档位保持语义（只约束「施加→施加」，缓解不受约束；修 S2-v2 ep42 崩溃根因），跑 20 集 | 确定性峰值 < 1280 | 0 元 / ~6 h |
  | 2 | 阶段 1 通过则 3–5 seed × 20 集确认，产出「逐循环峰值均值」与「超 1000 占比」 | 多 seed 均值稳定且优于 M1 | ~40 元 |
  | 3 | 若阶段 1/2 未达标：**奖励结构重构**（超限惩罚从占 1% 提升为主导层，见 DIAGNOSTICS 的 reward_terms 实测） | 确定性峰值 < 1280 | 0 元 / ~1 天 |
  | 4 | 按实际达成选论文口径（≤1000 / 1000–1200 / >1200 三档，见后果） | — | 0 元 |
- **决策二：修订门槛（三条缺一不可）**：任何对本文阶段顺序的修改，必须 ① 附可复现证据（脚本 + 数据 + 归档路径，落在 `DIAGNOSTICS_2026-11.md`）；② 明确指出"原规划哪一条判据失效"（例如"阶段 1 判据 <1280 在 XX 条件下不成立"）；③ 经用户确认。**未满足者一律按原顺序继续**。
- **决策三：禁止事项**：① 新建主路线未列出的实验入口/控制器/env 文件；② 为凑指标改口径（特别是把峰值换成时程均值——朔黄 806 是"逐循环最大值平均"，不是均值，见 VALIDATION_BASELINE 与 2026-11-12 检索）；③ 跨阶段跳步（如阶段 1 未判直接做阶段 3）；④ 新建文档不登记 `docs/README.md`。
- **决策四：口径纪律（阶段 4 前置约束）**：论文主指标**必须是 maximum（峰值）**，与 Wang2026「maximum…constrained within 1100 kN」、Tang2020、Zhang2024 一致；「逐循环峰值均值 / 超 1000 占比」只作**补充栏**，用于对标朔黄 806/10.7%，不得替代主指标。
- **后果 / 待办**：① 每阶段结束后在 `PROJECT_PIPELINE.md` 对应小节更新状态（不另立进度源）；② 阶段 1 若失败，**不得当场改方向**，按阶段 3 执行；③ 已确立的十条事实（规则层 GA 极限 1163.69、M0/M1/S2 三档确定性峰值、AB 通道零贡献、S1 探针失效、S2 两轮失败原因、1000 kN 的工况出处、朔黄 806/10.7%、文献 1100/212、奖励结构 103% vs 1%）见 `DIAGNOSTICS_2026-11.md`，本 ADR 不重复抄录。
- **相关**：ADR-065（架构定位，实施顺序被本 ADR 取代）、ADR-064（训练预算口径）、ADR-042（主 claim）、ADR-034（不可主张清单）、`DIAGNOSTICS_2026-11.md`（十条事实的数据来源）、`PROJECT_PIPELINE.md`（阶段 1 任务条目）。

---

## ADR-067 执行序重排：口径与判据先于训练，七块串行主线取代 ADR-066 四阶段顺序 - 2026-11-13

- **状态**：决策（**取代 ADR-066 决策一的四阶段「顺序」**；ADR-066 决策二（三条修订门槛）、决策三（禁止事项）、决策四（主指标必须是 maximum）**继续有效**）。ADR-049 决策 2（初速 70）的**前提已失效**，其结论不再适用；ADR-049 决策 1（初速须严格小于 `v_max`、跟随列车头位 ≥ km0）继续有效。
- **背景（三层错位，各有可指认的证据）**：
  1. **口径层三套并存**：`ADR-049`（2026-11-04）定三列主工况初速 **70**；`configs/experiments/formation_ed_ab_3train_1plus108.yaml:162` 是 **60**（2026-11-10 改，未走 ADR）；而现行参考速度表 `outputs/sim_validation/phys_validation/refspeed_baseline_20261111_090221/ref_speed_table.npz` 首点 `s_m=4301.7 m → 59.1 km/h`（2026-11-11 生成，**已按 60 口径重做过**）；同 YAML `:112–113` 的注释却仍写"参考表首点即该处 ⇒ 初速 70 km/h 与 v_ref(4300)=69.2 km/h 相差 0.8"。⇒ **数值层已自洽于 60，过时的是注释与 ADR-049 的前提**（旧起点为净空 885 m / 起点 4450 m，见 ADR-049 补充修订）。
  2. **判据层三个主判据同时有效**：`ADR-040` **≤1000 kN**（验收）、`PROJECT_PIPELINE §0.2a` **≤1200 kN**（可投稿下限）、`ADR-066` 序 0 **<1280 kN**（阶段门）。同一结果在三套口径下可被判"达成"或"未达成"，⇒ **任何进步都可被重新解释**。
  3. **计划层内部矛盾**：`§0.2` 序 5「重训 20 集」所要训练的动作空间，已在序 1d 被判定**终止**（`DIAGNOSTICS_2026-11.md` V16：主因 D = 动作空间三处机制缺口）。另：ADR-064 pilot（序 2）2026-11-11 立案至 11-13 **零执行**；§0.3 挂起 12 项 + §0.6 工程债 3 项 + `HANDOFF_2026-11-13.md §13` 再加 3 项 ⇒ **18 项并行、无串行约束**。
- **关键事实（本次核实，写入以供后续强制遵守）**：初速**不是自由旋钮**，与 `v_max` 构成一条硬链——

  | 环节 | 代码依据 |
  |---|---|
  | `target_speed = (v_min + v_max)/2` | `src/environments/train_fleet_env.py:172` |
  | `d_safe = target_speed²/(2×1.5) + 2·target_speed` | 同文件 `:1008-1017`（`_fallback_d_safe`） |
  | `d_eff = 1.1 × d_safe` | 同文件 `:1019-1030`（`_formation_ref_gap`，`GAP_EFF_MARGIN=1.1`） |
  | **初始净空 = `_formation_ref_gap()`**（评估态不采样偏移） | 同文件 `:739`（`gaps = np.full(n-1, self._formation_ref_gap())`） |

  由此，起点自洽的必要条件为 `d_safe(v_start) ≤ d_eff`：

  | `v_max` | `target_speed` | `d_eff` | 反解 `v_start` 上界 | 60 是否合法 |
  |---|---|---|---|---|
  | 80（现行） | 60 km/h | **138.5 m** | **63.4 km/h** | ✅ 裕量 3.4 |
  | 75（V01 拟改） | 57.5 km/h | **128.6 m** | **60.7 km/h** | ⚠️ 裕量仅 0.7，62 越界 |

  ⇒ **`v_max` 与 `v_start` 必须同批变更**；单独改任一个都会使起点条件重新不自洽。另附一条**口径更正**：`HANDOFF_2026-11-13.md §11.1` 称"起点列间距约 1434 m 而运行期最小列距 118–138 m，差 10 倍"——1434.5 m 是**车头—车头间距**（= 列车计算长度 1294.06 m + 初始净空 138.5 m = 1432.6 m，差 1.9 m 为头位取整），与运行期**最小净空** 118–138 m 同一量级，**不存在 10 倍差异**。这一口误是 §11.1 全部困惑的来源。
- **决策一：六量同批锁死（W0，先于任何训练）**：`v_max` / `target_speed` / `d_eff` / 起点里程（`start_randomization.min_m=max_m`）/ `init_speed_kmh` / 参考速度表 由**同一份 ADR 一次定完**，并落地为可执行校验 `scripts/check_start_conditions.py`（把上表写成断言，任一不满足直接报错）。**分两次改 = 两次全部数字作废**，故禁止。
- **决策二：七块串行主线（顺序不可跳，取代 ADR-066 四阶段顺序）**：

  | 块 | 内容 | 前置 | 成本（实测依据） | 出口判据 |
  |---|---|---|---|---|
  | **W0** | 口径锁死 + 校验脚本 + 清 YAML 过时注释 + 序 1b 代码提交 | 无 | 3 h | 校验脚本通过；YAML 内不再并存两套口径注释 |
  | **W1** | telemetry 三路观测（分段坡度 / 实际缸压 / 实际制动力）+ 判据唯一化落 ADR | W0 | 8 h（含 2 次旧 ckpt 复评，各 12 min） | 三路字段落盘；§0.5 只剩一个主判据 |
  | **W2** | **机制裁决**（分水岭）：用 W1 观测判 36.5 km 停车归因 | W1 | 4 h（2 次探针 24 min + 分析） | 按决策五的二选一出口，**必须写明观测条件** |
  | **W3** | 规则基线定稿：缓解速度细扫 4 组 + 公平基线数 | W2 | 3 h（4 × 12 min） | 主表基线数定稿并可复现 |
  | **W4** | 训练（一次性）：E1/E2 各 20 集 × 31500 步 = 630 000 env-steps + 各一次确定性评估 + 独立控制对照组 | W3 | 11.5 h（15 min/集实测；策略全程评估 25–28 min） | 决策三的唯一主判据 |
  | **W5** | 3 seed 确认 | W4 通过 | 40 元 | 均值 + **极差**（不只报均值） |
  | **W6** | 论文：主表 / 消融 / 方法节 / 讨论 | W5 或 W4 失败分支 | 6 天 | — |

  成本实测依据：训练 15 min/集（`outputs/checkpoints/.../stage1_s2v3_*/mappo_fleet_last_ep56→ep61` 时间戳 18:52/19:08/19:23/19:38/19:53/20:09）；规则层全程评估 11–12 min（`outputs/results/decompose/*_v19_rel58/rel62/stag30.json`，08:22/08:33/08:46）；策略全程评估 25–28 min（同目录 `*_v13_minbrake` 21:55 → `*_notch_fix` 22:23）。
- **决策三：主判据唯一化（≤1200 kN）**：论文主判据 = **确定性峰值 ≤ 1200 kN**（`§0.2a`）。理由：规则层 12 旋钮 GA 的 in-sample oracle 上界 **1163.69 kN** 正落在该线内 ⇒ 主表自带同场景对照；且 `ADR-040` 的 ≤1000 属"铁科院建议值更严的内部目标"，作为**目标值如实报未达成**，不与可行性判断混写（`§0.2a` 口径纪律③）。`ADR-066` 的 <1280 降为**中间进度门**（"优于 M1 的 1280.2"），不再作终点判据。⇒ 三个数不再并存：一个主判据 + 一个目标值 + 一个进度门。
- **决策四：终止 5 项（不再挂起、不再排期）**：① `§0.3` V07 复现杨辉2020 表 2 工况（仿真器文献校验不做，锚点改用朔黄 806 kN / 10.7%）；② Tube MPC 同源化重跑（改为"单列一节引用"，前置 2 天+ 不进关键路径）；③ 跨线泛化 H3（无真实纵断面数据，synthetic 不作正文证据）；④ 规则层 12 旋钮 GA 重搜（1163.69 按 oracle 上界引用）；⑤ ADR-064 独立 pilot 1.5 h（训练量档位问题并入 W4 的 E1/E2 两组一并回答）。**推后而非终止**：`§0.6` 工程债 D1（`.git` 重写）/ D2（拆仓）/ D3（14 GB 清理），触发条件改为"W4 出数之后"。
- **决策五：W2 的分水岭出口（唯一允许分支处，必须先于观测写下）**：
  - 若 36.5 km 处坡度 ≥ −8‰ **且**实际缸压 > 0 ⇒ **机制问题** ⇒ 落地 `§0.3` 三条修复（低速强制缓解 / ED 下限放 0 / 量化死区扩到 0.10）后探针复评 12 min，再进 W3。
  - 若坡度 < −8‰ **且**缸压 = 0 **且**实际制动力 = 0 ⇒ **坡道本身带不动** ⇒ 档位级路线立即终止，主线切「协同」卖点，W4 改为"协同 vs 三列独立控制"对照，不再追车钩力峰值。
- **决策六：修订门槛（沿用 ADR-066 决策二，新增一条）**：沿用三条（可复现证据 / 指明原判据失效 / 用户确认）；**新增第四条：口径类变更（决策一六量中任一）必须同批提交，单项变更一律驳回**。
- **ADR-066 决策二三条门槛——本次逐条对照**：

  | 门槛 | 本次证据 |
  |---|---|
  | ① 可复现证据 | 训练 15 min/集（ckpt 时间戳逐集可查）、评估 11–12 / 25–28 min（json 落盘时间）、ref 表首点 59.1 km/h（`npz` 直读）、初始净空 = `_formation_ref_gap()`（`train_fleet_env.py:739`）、三条机制缺口（V16/V17/V18 归档路径见 `DIAGNOSTICS_2026-11.md`） |
  | ② 原判据失效 | ADR-066 阶段 1 判据 "<1280" 的**适用对象**（档位级 20 集）已被序 1d 判终止（V16 主因 D），判据无适用对象；ADR-040 的 ≤1000 与 §0.2a 的 ≤1200 并存，使"是否达成"无唯一解释（本次由决策三收敛） |
  | ③ 用户确认 | 2026-11-13 08:56 用户："我认为重排工期是有必要的"；08:59 用户："按照你的建议继续，不要管这两个日期了。把重拍的和要砍得排进 projectpipeline" |

- **ADR-066 四阶段的去向（不废止其判据精神，只重排顺序）**：阶段 1（档位级 20 集 + <1280）→ 已判负，由 W2 机制裁决取代；阶段 2（3–5 seed）→ W5；阶段 3（奖励结构重构）→ 降为 **W4 未达判据时的条件分支**，不再作独立阶段；阶段 4（选论文口径）→ 已由决策三提前定案（≤1200），W6 直接采用。
- **后果 / 待办**：① `PROJECT_PIPELINE.md §0.2` 已按本 ADR 覆盖为 W0–W6，`§0.1` 在跑改为"无 + 下一步 W0"；② `§0.5` 判据三合为一；③ `§0.3` 移除决策四的 5 项、`§0.6` D1–D3 触发条件改为 W4 之后；④ 本 ADR 的未闭环待办登记 `§0.4`；⑤ **未完成 W0 之前，任何新产生的峰值数字只能标"临时值"**，不得进主表、不得进对外材料。
- **相关**：ADR-066（四阶段顺序被本 ADR 取代，决策二/三/四继续有效）、ADR-049（决策 2 前提失效）、ADR-064（pilot 并入 W4）、ADR-040（≤1000 降为目标值）、ADR-061（`_formation_ref_gap` 的定义来源）、`DIAGNOSTICS_2026-11.md`（V16–V19）、`HANDOFF_2026-11-13.md`（三层错位与 §11.1 口误更正的事实来源）。

---

## ADR-068 W0 六量定案：`v_max=75` / `target_speed=57.5` / 初始净空 128.7 m / 初速 60 - 2026-11-13

- **状态**：决策（W0 的交付物，直接落实 ADR-067 决策一「六量同批」）。依据全部是**已完成并闭合的文献核实**（`papers/verification/10_限速与速度带.md` 的 V01 / V08 / V12），本次只补一条 V12 未量化的裕量核算。
- **背景**：`v_max=80` 无依据（V01）。80 的来源链路是：`train_fleet_env.py` 代码默认值 `80.0/3.6` 自注"线路限速" → YAML 抄成 `22.22222222222222` → `DECISIONS.md:66` 断言成"朔黄线实际线路限速"。它有文献影子但不适用：`Zhang2024:798` 写 *"The speed limit on this line was 80 km/h"*，但那篇的剖面是**朔黄线龙宫—北大牛 23.8 km 段**（10–12‰）；本项目用的是**宁武西—北大牛 49.6 km**，该段限速表四段最高 **75**，全表无 80 段。
- **六量取值（同批生效，禁止单独改任一项）**：

  | 量 | 取值 | 依据 |
  |---|---|---|
  | `v_max` | **75 km/h** | V01 §3：80 不成立，取分段表最高 75。**注意：限速本身已按段**——ADR-060（2026-11-09）落地后 `_line_vmax_for(ti) = min(v_max, 段限速)` 已供**超速计数**（`train_fleet_env.py:1187,1532`）、**奖励 speed_band / speed_over 越线判定**、**循环制动触发门**（`multi_loco_controller.py:523`）三处联动。故 `v_max` 标量在此架构里的角色是**全局上界**，取 75（= 全表最高段）即正确值，**不需要也不应该把 `v_max` 本身分段** |
  | 分段限速的处置 | 按段，不改 | 实测四段：0–4250=70、4250–23950=**75**、23950–25450=**70**、25450+=75（`grade_profile.py:335-340`）。起点 4300 m 落在 75 段 ⇒ 标量取 75 与起点段一致。全程仅 1.5 km 的 70 段，由 `_line_vmax_for` 的 `min()` 自动降门 |
  | `target_speed` | **57.5 km/h**（= (40+75)/2） | `train_fleet_env.py:172` 自动派生；V01 §4.3 |
  | `d_safe`（target 口径） | **117.0 m** | `_fallback_d_safe`：v²/3 + 2v，v = 15.972 m/s |
  | `d_eff` = 初始净空 | **128.7 m** | `GAP_EFF_MARGIN=1.1` × 117.0；且 reset 时初始间距直接取 `_formation_ref_gap()`（`:739`） |
  | `init_speed_kmh` | **60** | V12 §3：60/75 = 0.80，对上 `Zhang2024:824` 的 65/80 = **0.81**；不取杨辉2020 `:440` 的 0.95（75.9/80），因该文起点已在坡段中、列车已达运行速度，本项目从 4300 m 固定起点冷起步 |
  | 起点里程 | **4300 m**（`start_randomization.min_m=max_m=4300`） | 保持不变；ref 表重生成后须复核该处 `v_ref`（见验收项③） |
  | 参考速度表 | **重生成**，首点应 ≈57.5 | V01 §4.3；生成器 `scripts/gen_ref_speed_table.py` |

- **本次新增的量化（V12 §4 只写了"余量被同时收紧"，未给数）**：`d_safe(60 km/h) = 125.9 m`，而 `d_eff(75 口径) = 128.7 m` ⇒ **起步净空裕量 = 2.8 m / 2.1%**（80 口径下同一初速是 9.1%）。这个 2.1% 是「最小但合法」，不是欠裕量——`d_eff` 相对 `target_speed` 的 `d_safe` 本已含 10% 冗余，两层叠加后仍为正。**但它是本套口径下最薄的一处**，故列为强验收项（见下）。
- **为何不降到 57.5 或 58 以换回裕量**：57.5/75 = 0.767、58/75 = 0.773，两者都**无文献锚点**，写进论文时无法回答"为什么是这个初速"；而 0.80 有 `Zhang2024:824` 直接对照。**宁可留 2.1% 裕量并用冒烟实测守住它，也不换一个无法辩护的初速。**
- **连带影响（必须同步做，否则口径又裂）**：① 历史 ckpt 全部作废（`target_speed`/`d_eff`/`obs[0]` 基准全变）；② ref 表重生成；③ **超速统计无需改**——V01 §4.2 所列"改按分段"在 ADR-060 已闭合（fleet 层 `train_fleet_env.py:1187,1532` 走 `_line_vmax_for`；V01 当初核的是内层 `train_env.py:468`，未覆盖 fleet 层），W0 只需实测确认一次；④ `v_min=40` 不动（V08 判带宽 35 km/h 足够：文献实际只用 23–26 km/h 就完成循环制动排相位）。
- **为什么 `target_speed` / `d_eff` 保持标量、不随段变**（这是本条唯一"不按段"的地方，须写明理由）：`target_speed=57.5` 比所有段限速（70/75）低 **12.5–17.5 km/h**，按段变不产生任何安全收益；但它若按段变，会同时把 `d_eff`（初始净空，`reset` 时算一次）、`obs[0]`（速度误差基准）、奖励 `speed_band` 中心全部变成时变量 ⇒ 属**改机制**（阶段 3 范畴），不是改口径。**分工**：安全判据按段（`_line_vmax_for`），训练目标用标量（`target_speed`）。
- **W0 验收项（三条全过才算 W0 完成）**：① `scripts/check_start_conditions.py`（已落地，现行配置 exit 0）断言 `d_safe(v_start) ≤ d_eff`、`v_start < v_max`、`v_ref(起点)` 与初速差 ≤5 km/h；② **600 步冒烟**（仅活性校验，不作峰值判据，符合 EXECUTION_RULES 红线 3）：后列起步不触发 ATP 满制动、`peak < 1000 kN`、三列速度不跌破 `v_min`；③ **ref 表重生成**并记录 4300 m 处 `v_ref`（注意：`gen_ref_speed_table.py` 的输入是含 `vehicle_positions_m` / `head_speed` 的 `trajectory.npz`，须先有一次产出该文件的新口径基线跑；`evaluate_decompose.py` 只写 json，不产 `trajectory.npz`）。
- **若冒烟失败（后列 ATP 触发）**：按「先取观测再改」的纪律，降 `v_start` 到 58（裕量 7.8%）并**在 V12 追加一条负结果记录**，不再回头改 `v_max`——`v_max=75` 的证据链（分段限速表）比初速强得多。
- **执行记录（2026-11-13 09:44–10:05，W0 落地，三条验收全过）**：
  - **配置**：主 YAML `v_max=20.8333`（75 km/h）、`speed_ref_table` 指向新表；24 个旧口径探针 YAML 加 `⛔ 旧口径 v_max=80` 存档横幅（不改其内容，仅供历史复现）。
  - **新口径基线**（参考表的数据源，**非论文基线**）：`outputs/sim_validation/phys_validation/fleet3_baseline_vmax75_20261113/`，26070 步 / 2607 s，领航列到 49601 m（≥ `route_end_m` 49600，实际跑完）。跑时 `--override speed_band_shape=flat` 以绕开旧表加载校验。**该归档的 peak 1299.2 kN / viol 11939 / min_gap 117.9 m 属 `diagnose_low_level_control.py` 入口，与 `evaluate_decompose --mode decompose_m0` 的 M0（1311.2）**不同入口、不可并列**；论文基线仍须在 W3 用 `evaluate_decompose` 同入口重跑。
  - **参考表**：`refspeed_baseline_20261113_095953`（26070 点，50.15–75.00 km/h，clamp 687 点，均值 62.55；meta 记 `source_v_max_kmh=75`、`clamp_upper_mps=20.8333`）。
  - **验收①**：`scripts/check_start_conditions.py` → `exit 0 [PASS]`（起点 4300 m 处 `v_ref=59.1`，与初速差 −0.9 km/h）。
  - **验收②（600 步冒烟，取自同一基线 `trajectory.csv`）**：起步 peak **924.6 kN**（<1000 ✅）；三列速度起于 60.01 / 60.00 / 58.83，60 s 末为 64.68 / 63.27 / 60.15（下坡加速，无一跌破 `v_min`）；**`min_gap` 最小 128.692 m，恰等于 `d_eff`，全程未被压缩**；车钩超限增量 0。⇒ **2.1% 裕量实测可用**，后列未被 ATP 拖慢。
  - **未定项（不装懂）**：起步 600 步内 `safety_events` 增量 **55**，`trajectory.csv` 只存总数、**类型未分类**。因同期速度未掉、净空未缩、超限为 0，暂判为提示类；**不构成判据，也不写成结论**。
  - **口径变化的已知后果**：`overspeed_train_steps` 由旧口径 0 变为 **1278 车·步 / 26070 步 = 4.9%**——`v_max` 降到 75 后，75 段瞬时 75.9 km/h 也计入超速，属 V01 预告的"超速判据变严"，不是退化。
- **相关**：ADR-067（六量同批的授权来源）
- **⛔ 更正（2026-11-13 23:35，决策四②撤回重述）**：决策四②「Tube MPC 同源化重跑终止（改为单列一节引用）」**表述错误，予以撤回**。`ADR-042`（2026-10-19 用户拍板）明确**基线 = 规则层 D-Rule 与 Tube MPC 两类**，H1/H2 均要求"优于两基线"——**Tube MPC 行是主表必需对照，从未被任何 ADR 删除**。正确表述：`zba` 分支复现的 plant 与主仓不同源 ⇒ **同源化改造（约 2 天，把 tube MPC 控制器接入主仓 NeTrainSim 物理 + 桥接口径）是必做前置**，完成前任何 MPC 数字不得进主表；**终止的是"绕过同源化直接引用 zba 数字"这条捷径**，不是 Tube MPC 对比本身。同源化时机 = W4/W5 出数后、W6 写作前，本地代码工作可与训练并行。
、ADR-049（决策 2 的 70 由此正式废止）、ADR-060（循环触发按段限速已实现）、`papers/verification/10_限速与速度带.md`（V01 / V08 / V12）、`papers/02_rl/Zhang2024_DQN_CyclicBraking_Downhill.txt:798,824`、`papers/01_coupler_physics/yanghui2020.txt:440`。

## ADR-069 虚拟穿透"停车蠕行极限环"根因定案与 EBI 停车保持修复（`ebi_stop_hold_mps`） - 2026-11-16

- **状态**：决策 + **已落地（2026-11-16 13:45）**：代码 + 单元回归 + 透传冒烟 + W4-v17 行为探针（09:33 通过）+ 文献/工程惯例依据（13:05）+ v4 ckpt 12k 零回归对照（13:12 通过）+ **`ebi_stop_hold_mps: 0.5` 已写入主配置（默认开）** + 蠕行前兆报警已实现 + **③ terminate 已实现（默认关）且重训已获批启动（W4-v19，60 集进行中）**。
- **背景**：W4-v11 ep60 确定性评估触发守卫 `rear_end_steps=11168`（HANDOFF_2026-11-16 §0），无有效 JSON。ADR-027/028/029 修的是旧奖励版本的穿透；本轮是压力梯度罚重训后的新行为分支，归因任务由 handoff 明确（"先做奖励分量与行为轨迹的因果归因"）。
- **归因（6000 步定向复现，`tmp_w4v11_pendiag.py`，`outputs/results/diagnostics/w4v11_pendiag6k_20261116.npz`）**：
  - **行为链**：0–1500 步三列全缓解（relFrac≈0、ED≈0.85 扛坡）沿 −10‰ 主坡加速贴 75 上限、列距拉开至 200+ m → ~1614 步列车 1 **骑上 EBI 边界**（v=74.2 vs EBI 限 74.6 km/h）被扰动越线 → 全列 EMERGENCY（安全层动作正确，ADR-029 生效）→ 90 s 内 74→0 km/h 停死（−10‰ 上净减速仅 ≈0.23 m/s²）→ 列车 2 被 EBI 连锁制动（499 步 EMERGENCY），在 gap=16 m 处停住。
  - **穿透机制（本 ADR 定案）**：列车 2 停稳后 `v_head=0` 低于 EBI 触发线（ebi≈0.36 km/h），规则 D 停判 ⇒ RL 每拍命令 AB 缓解把已建立的 EMERGENCY 放掉（emg 109→0、缸压→0.000、relf→0），ED 仅 ≈0.08 扛不住 −10‰ ⇒ 以 <0.1 km/h **蠕行**逼近前列尾部；蠕速超 EBI 线后 EMERGENCY 再触发、再被放掉，形成"蠕行—触发—放掉"极限环，每循环前移一小段（gap 16→2.3 m / 3400 步）；全程 31500 步中最终越过列车 1 尾部 → 实际列距 ≤0 持续 11168 步（越过后 EBI 目标 = 前列速度 ≈0，蠕行极限环维持重叠）。
  - **附带**：列车 2 制停瞬间内部压钩 **2504 kN**（> 2250 kN 紧急顶），列车 1 2058 kN。
  - **历史对照**：ADR-029 的"牵引进安全层"修复在位生效（EMERGENCY 期间牵引被压住，executed ed 全程 ≥0）；其收口时明确延后的"**EBI 迟滞 latch、EBI 强制 ED 打满**"（本文件 ADR-029 验证节"仍延后未做"）即本次穿透的制度性缺口——当时"80 集 0 穿透故暂不追加"的前提被 v11 的骑线行为分支打破。
- **决策（最小改动，默认关零回归）**：
  1. 安全层规则 D 新增 **EBI 停车保持**（构造参 `ebi_stop_hold_mps`，默认 None）：EBI 允许速度 ≤ 阈值（探针取 0.5 m/s）时**无条件保持 EMERGENCY**（不等 v_head > ebi 才触发），直至 ebi 抬升（前列驶离/间距重建）。事件规则名 `etcs_ebi_stop_hold`；在 `train_env.py` 接入 EMERGENCY AB 提升与 ED 强制深度（后者即 ADR-029 延后项"EBI 强制 ED 打满"在停车态的落地）。
  2. **非穿透路径零回归**：hold 分支置于 EBI/SBI 触发之后（最低优先级），超 EBI/SBI 的行为逐位不变；flag 默认关。
- **验证**：
  - 单元回归：`tests/test_etcs_braking.py` 新增 3 项（hold 强制 EMERGENCY / 默认关零回归 / 优先级不变）。
  - 行为探针：`tmp_w4v17_hold_diag.py` + `_probe_loco_notch_v17_ebihold_vmax75.yaml`（= v16 + flag），同 v11 ep60 ckpt 8000 步。**结果（2026-11-16 09:33，通过）**：全程 **gap>0**（`first_penetration_step=-1`）；列车 2 蠕行止于保持线并**冻结在 6.33 m 净空**（未修复对照同窗口收窄到 2.3 m 且持续收缩）；`etcs_ebi_stop_hold` 事件 4824 步；EMERGENCY 全列保持、缸压 1.00 满值不放掉（未修复时 0.000 与 0–2 节震荡）。对照判据三项全过。留痕 `outputs/results/diagnostics/w4v17_ebihold8k_20261116.{npz,json}`、日志 `outputs/logs/diagnostics/w4v17_hold_diag_20261116.log`。注意：v11 策略本身的行为（三列塌缩/低速）不变——本修复只封物理盲区，不救 v11；v11 维持拒绝。
  - **待办（已收口）**：v4 ckpt 12k 对照 **通过（2026-11-16 13:12，`tmp_w4v18_hold_v4diag.py` + `_probe_loco_notch_v18_ebihold_v4ckpt.yaml`）**：12000 步 `stop_hold_ev_steps=0`（hold 分支在 v4 路径零触发）、`first_penetration_step=-1`、min_gap pair2 = 128.6886840433981 与既有 v4 12k 评估（`..._traindiag12k.json`）**逐位一致** ⇒ 分支不可达 + 零回归实证成立。留痕 `outputs/results/diagnostics/w4v18_ebihold12k*_20261116.json`、日志 `outputs/logs/diagnostics/w4v18_hold_v4_20261116.log`。据此 owner 授权口径（"查文献，或根据工程最佳实践来"）**flag 默认开已落主配置**；历史配置/代码构造默认仍 None（零回归）。
- **蠕行前兆报警落地（ADR-069 ④，2026-11-16 13:20）**：`evaluate_decompose.py` 新增逐对指标 `standstill_creep_alert_steps / standstill_creep_first_step / standstill_creep_closed_m`——后列 v<0.15 m/s 且列距收缩 >1 mm/步 即计报警（停稳列车列距不变，收缩 = 蠕行特征）；报警 >0 打印 ALERT 但不作废评估行（穿透才作废）。回归 `tests/test_metric_accounting.py::test_rollout_standstill_creep_alert_metric`。
- **明确不做（本轮）**：训练侧"列距 ≤0 即 terminate"（大罚+终止属文献惯例，但为 MDP 改动须重训，须 Owner 拍板另案）；评估前兆指标（停车蠕行报警）另案。
- **文献/工程惯例依据（2026-11-16 13:05 增补；回应 owner"查文献，或按工程最佳实践"）**：
  - **EBI 停车保持（flag 默认开依据）**：三个独立来源一致指向"紧急制动施加后必须保持到停稳、且满足缓解条件方可缓解；停稳后应施加空气制动并防溜"——① 团体标准《重载铁路列车运行控制系统 总体技术要求》（2025，ttbz.org.cn 在线文本，编号待回验原文，grade B）：§6.11.2 车载 ATP 输出紧急制动后"**当列车停车且满足缓解条件时**"方提示允许缓解；§6.11.3 重载 <20 km/h 取消紧急制动输出仅限"站内停车、**防溜控制**、退行防护"三例外——本工况（坡上短停 + 停后防蠕）属防护例外，hold 与之相容；§6.11.4 "<30 km/h 停车过程中**不应缓解空气制动**"；§6.11.5 "检测列车已停稳，**应施加空气制动**"；§6.12 "停车防护应防止列车移动"。② LKJ2000 运用惯例（铁道职培知识库，grade B）："紧急制动**必须停车才可缓解**……没有中途缓解条件""先停稳、不缓解、查原因、报调度"。③ ERA ETCS 制动曲线（仓内全文 grade A，`papers/04_safety_mpc/ERA_2020_Introduction_to_ETCS_Braking_Curves.pdf`）：EBI 属预防型"parachute"介入，停车监督（stopping supervision）曲线可越过 EoA 延至 SvL——**监督不因停稳而终止**。结论：现行规则 D"v=0 即停判"与 ATP 工程惯例相悖，**flag 默认开的依据成立**；程序前置 = ① 对照通过 + 按红线 5（同 ckpt 同 seed 复跑 20 集）完成安全层行为改动验收。
  - **列距≤0 terminate（补回依据）**：ADR-043 决策 6 自记（基于 13 篇精读）："**文献对碰撞的普遍处理 = 大罚 + 终止**"。当前 MDP 对实际接触既无终止也无硬罚（ADR-028 将穿透代价有界化），与文献惯例**背离**。**决议：补回"列距 ≤0 → terminate + 终止大罚"——已实现（13:40）**：`train_fleet_env.py` 两条 step 路径新增 `rear_end_terminate`（构造开关，**默认关零回归**）+ 固定常量 `REAR_END_TERMINAL_PENALTY=200`（不进调参面；量级先例 = speed_over 日常 -100/步）；info 新增 `rear_end` / `rear_end_terminated`。回归 `tests/test_fleet_decompose.py::test_rear_end_terminate_on_and_off` + `::test_rear_end_no_false_positive_normal_gap`。**重训已获批并启动（13:45）**：W4-v19（v4 机制 + hold + terminate，从 v4 ep60 权重热启动 60 集 + 自动 31500 步全程评估，本地后台；配置 `_probe_loco_notch_v19_terminate_vmax75.yaml`，tag `w4v19_terminate_20261116`）。注意：评估入口 `assert rear_end_steps == 0` 守卫不变——terminate 只改训练 MDP，评估仍以穿透即作废。
  - **停车蠕行前兆报警**：评估诊断留痕属工程惯例，成本极低，建议随下一次 `evaluate_decompose.py` 改动一并实现。**（已于 13:20 实现，见上）**
- **W4-v19 终验（ADR-069 全项收口，2026-11-17 02:00）**：60 新集训练完成（云端 c9i.2xlarge，ep61–120，621 s/集，零异常），31500 步全程确定性评估（本地复跑，`eval_decompose_decompose_m1_ms31500_w4v19_det_ep120.json`）：
  - **修复实证成立**：全程 `gap>0`（min **5.8 m**）、`rear_end` 断言通过——**零穿透**；蠕行报警 pair1 首步 29097、仅 9 步、累计收缩 **0.082 m** 即被 hold 摁住（对照 v11 同窗口：穿透 11168 步、min gap 2.3 m 持续收缩直至穿）。stop-hold 在一次比 v11 更严重的策略塌缩中兜住了最坏结局；蠕行前兆报警实战触发、指标链路工作正常。**①②③④ 全部收口**。
  - **v19 拒绝**：三判据全败——peak **2382 kN**（判 ≤1200）、ATP **195 351**（判 ≤2×15 547，超 12.6×）、band **13.56%**（判 ≥90%）、末速 0、越限 464 918。塌缩形态与 v11 几乎相同（~4000–6300 步崩、逐列 peak 中列 2382 顶）。
  - **归因模式（指向下一阶段）**：v11（压力梯度罚）塌、v19（terminate+hold）塌、v4（裸 v9 机制，band 99.78%）不塌；terminate 罚全程**零触发**（从不穿透）⇒ 塌缩根因**不在奖励项**，两次"从 v4 ep60 热启动续训 60 集"均塌 ⇒ 主嫌疑 = **resume 热启动训练本身**（`--resume-weights-only` 优化器重置后的策略漂移 / ep60→ep120 对训练分布过拟合）。该归因另案（W4 主线），不在本 ADR 展开。
- **相关**：ADR-027/028/029（旧穿透三连修复）、ADR-029 验证节延后项、HANDOFF_2026-11-16、DIAGNOSTICS_2026-11「W4-v11 穿透根因复现与归因」。

## ADR-070 热启动塌缩归因（D1 定案）：resume 本身非充分条件，"热启动 + 机制/奖励变更 + 长续训"组合脆弱 - 2026-11-17

- **状态**：归因定案（纯评估零训练，途径 a；实验总耗时 ≈2.5 h 本地，零云支出）。
- **背景**：W4-v19 拒绝后（ADR-069 终验），PROJECT_PIPELINE §0.7 立案 D1"热启动塌缩归因"，嫌疑 = `--resume-weights-only` 热启动训练本身。本 ADR 以 v11 链冻结权重演化曲线（7 ckpt × 31500 步确定性评估）+ 热启动链交叉对照定案。
- **事实链厘清（纠正 ADR-069 的两处记录错误）**：
  1. **热启动源**：v11 从 **w4 ep40**（`tmp_w4v11_pressgrad_train.sh`）、v19 从 **v3 ep60**（`tmp_w4v19_cloud_train.sh`）热启动——非"两次都从 v4 ep60"。真实版本链：w4(ep1–40 从头训) → v3(ep41–60, ed_idle_zero) → v19(ep61–120, hold+terminate)；v11(ep41–60, pressgrad) 与 v3 同源平行分支。
  2. **"v4 当前最好 band 99.78%"的实际载体 = v3 ep60 ckpt**（`w4v4_full` 评估 args 实证），"v4"系命名漂移。v11 ep60 此前**从未产出确定性评估**（2026-11-16 崩在穿透 assert）。
- **实验（D1-a 演化曲线）**：v11 链 7 ckpt（ep40 锚点 + ep41/44/48/52/56/60）× v11 训练配置（`_probe_loco_notch_v16_pressgrad_vmax75.yaml`）× 31500 步 × eval_seed 0；`evaluate_decompose.py` 新增 `--allow-rear-end`（归因放行穿透，**默认关保持守卫**，放行结果禁进主表）。结果与逐点判读见 `DIAGNOSTICS_2026-11.md`「诊断-2026-11-17-D1」（ep40/41 band 100% → ep44 band 10.46% 深塌 → ep44–60 全部 band <16% 无恢复 → ep60 穿透 11168 步精确复现历史 assert 拦截值）。
- **归因定案（三条证据）**：
  1. **塌缩时标 = 热启动后 2–4 集（ep42–44，≈63k–126k env-steps）**：非"第一集即塌"、非"渐进漂移"，2–4 集内 band 100%→10% 崩塌且**不可逆**。
  2. **resume-weights-only / 优化器重置不是充分条件**：v3 与 v11 同源（w4 ep40）、同 resume 机制、同 20 集窗口，v3（ed_idle_zero）**不塌**（v3 ep60 = band 99.78%）、v11（pressgrad 罚 w=20）3 集内崩 ⇒ 单变量指向 **pressgrad 奖励项引导**。ADR-069"塌缩根因不在奖励项"的判断**更正**——其对照（v4/裸 v9）不在热启动链上，混杂变量；ADR-069 §终验"主嫌疑 = resume 热启动训练本身"按本 ADR 降级。
  3. **v19 无 pressgrad 仍塌** ⇒ 塌缩非 pressgrad 特有；v19 的变更 = hold（安全层行为改变 rollout 分布）+ terminate + 60 集长窗口。⇒ **共同模式 = "热启动 + 机制/奖励变更 + 长续训"组合脆弱**：变更改变 rollout 分布/奖励面，热启动策略被快速带偏且在该配置下不可逆。
- **附带发现（评估协议缺陷，须补制度）**：**训练 rollout 指标对确定性塌完全盲**——v11 训练 CSV 20 集 peak 1400–1600 / gap_min 恒 = d_eff / 无任何塌缩迹象，而确定性评估 ep44 起 band <16%。探索噪声掩盖确定性策略崩塌。⇒ 制度：凡机制/奖励变更的续训，**每 N 集插一次确定性快评**；训练 rollout 指标不得作为策略健康判据。
- **决策（对 M1 剩余 ≤2 训练窗口的硬约束）**：
  1. **禁止**"resume-weights-only + 换奖励项/换安全层行为"的热启动续训；
  2. 热启动仅允许**机制冻结**（只调非行为参数：权重、系数类）；
  3. 换机制一律**从头训**（先例：w4 ep1–40 从头训 40 集稳定无塌）；
  4. 续训窗口内插确定性快评（判据：band 不低于源 ckpt 水平的 80% 即停）。
- **可选后续（不阻塞）**：ep42/43 精确定位塌缩集（12 min/点）；resume 带优化器状态（非 weights-only）对照。
- **相关**：ADR-069（终验与更正）、DIAGNOSTICS_2026-11「诊断-2026-11-17-D1」、PROJECT_PIPELINE §0.7 D1/M1。

## ADR-071 判据重审：peak 换锚文献相对改善口径、ATP 降级为观测指标、band 保留 - 2026-11-17

- **状态**：立案生效。owner 2026-11-17 授权："你有文献，不需要我拍板"——依据 = 诊断-2026-11-17-litcheck + `LITERATURE_FINDINGS.md` §11.1/§11.2 文献事实链，不再等拍板。
- **⚠️ 2026-11-29 口径更新（ADR-099）**：决议一的 `peak ≤1180 kN` 目标线**退役**；现行主判据 peak 项统一为 `≤1500 kN` 安全线，`band ≥90%` 与零穿透保留。本条历史正文不回改。
- **背景**：ADR-067 决策三定的三判据（peak ≤1200 / ATP ≤2× 基线 31 094 / band ≥90%）中，前两条经文献核查均无外部依据：peak 的锚是"自家基线 1294 再压 7%"（跨文献绝对值不可比——MTC-HRL 仿真产力比大秦实测低 5×；1100 kN 是其安全限值非成绩）；ATP 是自家 EBI 安全层架构产物（文献无此口径），且 ATP 触发与车钩尖峰物理耦合——用自家架构选择惩罚自己。owner 亦明示三判据系 AI 起草而非 owner 指定。
- **决议一（peak 换锚，数值不变、依据更换）**：目标线 **peak ≤1180 kN**，锚 = Wang2023（朔黄 2 万吨实车，同组同工况族）RL 相对改善口径——拉钩力 1276→1162（**−8.93%**）作用于规则基线 1294 → 1179。**安全线 peak ≤1500 kN**（大秦 2 万吨循环制动实测运营上界），超此线 = 不安全，无论其他判据一律不可投。原 ≤1200 的"自家基线再压 7%"口径废止。
- **决议二（ATP 降级）**：ATP 触发次数降为**观测指标**，不作过关门；主表照报数字 + 安全层介入构成分析。保留两条硬安全门不变：① **零穿透**（rear_end_steps == 0，物理安全）；② **安全线 peak ≤1500**。
- **决议三（band 保留）**：band ≥90% 保留——速度带跟踪有运营口径依据，文献亦有速度跟踪目标，争议最小。
- **对 W4/W5 的效力**：W4 出口判据替换为「peak ≤1180 且 band ≥90% 且零穿透且 peak ≤1500 安全线」；W5 同口径按均值计。§0.5 与 §0.2 W4 行已同步。
- **依据指针**：`LITERATURE_FINDINGS.md` §11.1（量级对照表）、§11.2（方法对标表）、诊断-2026-11-17-litcheck；Wang2023 信息卡 `docs/papers/02_rl/WangJianhua2023_RL操纵优化_长大下坡.md`。

## ADR-072 W4-v21 缩水版架构（文献对标施工图）+ G1 检查单留痕 - 2026-11-17

- **状态**：立案生效（§0.8.3 第 1–3 步执行依据）。**换机制 ⇒ 从头训**（ADR-070 约束③，合法；从头训无塌缩机制适用面）。
- **G1 训练窗口启动检查单（五问留痕）**：
  1. 判据锚有文献依据？——**是**（ADR-071：peak 锚 Wang2023 −8.93% 相对改善；ATP 已降级）。
  2. 文献对标物？——**是**：Wang2023（同组前作，级位增量 ±3 限幅 + 切换幅度罚，车钩力明确不进奖励，实车验证 −8.93%/−16.0%）；借其"间接通道"设计；差异 = 我们是多列 MAPPO（差异化卖点，保留）。
  3. 从头训或纯延长？——**从头训**（换机制）。
  4. 快评协议？——pilot 每 2 集 + 正式每 10 集确定性快评（v9 口径 31500 步），停训线 band <85% 或穿透或 peak 上行（§0.8.3）。
  5. 塌缩机制适用？——**不适用**（从头训无热启动；pilot 拦截首次塌缩窗口）。
- **改动集（全部开关默认关 = 零回归；v21 配置组合开）**：
  1. `ed_rate_limit_notches`（ED 增量限幅，对标 ±3 级/决策步）：>0 时 RL 的 ED 输出解读为级位增量，每决策步 ED 深度变化 ≤ `notches/20`，内部积分 + clip [0,1]；
  2. `notch_smooth_w`（切换幅度罚，替代直接车钩罚的主通道）：罚 |Δed| + AB 变档；**车钩力退出奖励**（`coupler_peak_w: 0`，文献路径——Wang2023 明确车钩力进单步奖励训练太贵且 v20 证明直接罚通道脆弱）；
  3'. 车钩力退出奖励的精确口径：峰值塑形项退出（`coupler_peak_w: 0`），**受控超限罚（coupler_over）保留**为安全兜底（防平滑通道不足时峰值漂向安全线）；文献严格口径为全零，本取舍留 v21 证据再议。
  3. AB 派生化**不做**（本窗口）：现有 AB 通道已有 4 档 + 90 s 保持 + 222 s 充风门控 + 安全层兜底，整体推翻风险 > 收益；Wang2026 的整型 AB 亦只是其选项之一。留待 v21 证据支持再议。
- **执行序（§0.8.3）**：① 代码 + 单测 + 600 步冒烟 + 开关关零回归对照 → ② 4 集 pilot + 逐 2 集快评（≈3 元）→ ③ 放行后 40–60 集从头训唯一一投（≈15 元），每 10 集快评破线即杀。
- **判决判据**：pilot band ≥85% 且无穿透；终验 = ADR-071 新四条。任一失败 → D2（不再有"再试一版"）。
- **相关**：ADR-070/071、PROJECT_PIPELINE §0.8、LITERATURE_FINDINGS §11.2。

## ADR-073 W4-v21 退化归因后续路线定案：选 B 改奖励组合方式（owner 委托推荐）+ G1 六问留痕 - 2026-11-18

- **状态**：✅ **实现完成、开训前置全过（2026-11-18）/ ⏳ 待开机执行**。三次核查—拍板—实现闭环：① 乘性不可直接套用；② COVER 缺 per-step 数据链；③ owner 锁定"补 per-step + 只对 3 正项提权"⇒ 已实现。G1 六问于 2026-11-18 重签全"是"（见文末附段），600 步冒烟 + 同 seed 逐位一致实证通过。**未开机、未改判据（ADR-071 四条不变）**。owner 2026-11-18 "按你的建议继续"→ 授权开第 4 投；开机仍须 closer 与开机同一动作序列（G1 第 6 问）。详见诊断「B路线代码可行性核查」续段 1/2/3。
- **背景**：W4-v21 唯一投止于 ep20（快评护栏正确击杀，非训满）。退化归因（2026-11-18 短开机拉 CSV，一手数据归档 `outputs/results/diagnostics/w4v21_train_csv/`）结论：**优化信号全绿**——熵 2.67→5.08 单调升、grad_norm 1.56–1.91、approx_kl 0.07–0.14 无尖峰、policy_loss 近零，排除熵塌缩/优化器发散；**先拐头的是间隙保持**（`gap_err_mean` ep14 起抬升、ep20 断崖 360.8；`gap_eff` ~117k→99k）+ **速度锚定单调降**（`rel_anchor` 327k→314k，超速惩罚反改善）= 策略在加性奖励分项间做交换。源：`DIAGNOSTICS_2026-11.md`「诊断-2026-11-18-W4-v21」。
- **三问骨架（对应 §0.8.2 G1 第 2 问：谁做过、差在哪、借什么）**——按两条候选路线分别填，全部一手核实、**跨域机制对标非列车同场景证据**：

  | 路线 | ① 谁做过（一手） | ② 差在哪（跨域边界，禁写成同场景证据） | ③ 借什么（对管线的具体动作） |
  |---|---|---|---|
  | **A 调训练配方（LR / 熵系数）** | Zhang et al.《Revisiting Entropy Regularization》arXiv:2510.10959（实测 $\mathcal{R}=-a\exp(\mathcal H)+b$，熵系数过大 → entropy explosion → 性能退化，主张自适应/目标熵区间）；Xu et al.《OPEFO》arXiv:2605.11491（熵正则过度增熵压制 advantage 信号致退化，佐证） | 两篇均 **LLM RLVR 离散 token 熵**；我们是 **MAPPO 连续控制**，熵口径不同 ⇒ 机制类比，须从头训验证 | 若选 A：**固定熵系数 → 自适应 / 设目标熵上限**列为首要怀疑对象（我们熵升到 5.08 是可核查异常信号），LR 次之。属奖励面外的训练配方变更，仍按从头训处理更稳 |
  | **B 改奖励结构（组合方式）** | Mysore et al.《How to Train your Quadrotor》arXiv:2012.06656（ACM TCPS 5(4) 2021, DOI 10.1145/3466618）：加性 $r_t=\sum_k w_k r_k$ 致命缺陷 = "exploits one component at the cost of others"，提**乘性组合（几何平均）**；Lu et al.《COVER》arXiv:2602.06869：按协方差符号单边提权 | 四旋翼单 agent / LLM 对齐 vs 我们**多列 MAPPO**；借组合算子思想，**不搬代码**。最贴近我们病根但仍是跨域 | 若选 B：**加性 → 乘性 / 目标归一化 / 协方差自适应**列为具体候选机制，替代手扫 $w_k$（后者 = §0.8.1 A 类"扫参无支配解"老路）。换机制 ⇒ 从头训（ADR-070 约束③） |

- **决议（Agent 推荐，owner 委托授权）：选 B 路线——改奖励组合方式，不并行 A**。具体 = 把现行**加性标量化** reward 改为**抗分项交换**的组合算子（首选 Mysore 2021 乘性/几何平均；备选 Lu 2026 协方差符号单边提权；目标归一化作最小改动兜底）。属换机制 ⇒ **从头训**（ADR-070 约束③）。A 路线（调 LR/熵系数）不并行、不先做，列入 B 失败后的备查。
- **为什么选 B 不选 A（理由 + 依据）**：
  1. **症状对位**：归因先拐头的是 `gap_eff` 掉 + `rel_anchor` 掉 + `speed_over` 反改善——三个分项此消彼长，正是加性标量化 $r_t=\sum_k w_k r_k$ 的结构性症状（Mysore 2021 一手原文 "exploits one component at the cost of others"）。B 直接改病因所在；A 调 LR/熵系数不碰组合方式，症状大概率重演。
  2. **理论边界**：Skalse 2022 形式化——靠"把 reward 项调好"根除漂移在一般情形不可能；A 本质仍在同一加性结构内调参，不跳出该边界。
  3. **熵是结果非原因（推断，标记清楚）**：熵 2.67→5.08 单调升，但 grad/KL 全绿、policy_loss 近零，优化信号健康；按 AER/OPEFO 的"熵过高致退化"反推，若熵是因，应见策略发散或探索异常——实际未见。**推断**：本轮熵升更可能是"策略分项竞争下找不到更优确定性解"的伴生现象，非退化主因。此为推断非定案，故 A 不先做。
  4. **文献层级**：B 的 Mysore 2021 有正式期刊（ACM TCPS）+ 真实机器人控制，比 A 的两篇纯 LLM RLVR 更贴近连续控制；但全部跨域，须从头训验证。
- **反方风险（如实列出，不隐藏）**：
  - 乘性/几何平均在任一奖励项接近 0 或为负时梯度不稳（$w_k$ 全正才等价于几何平均的正定性）；我们 reward 含惩罚项（`speed_over` 为负贡献），**直接套乘性有符号/零点风险**，实现时须先定归一化与正负项处理，这是 B 的最大技术不确定点。
  - 换机制 ⇒ 从头训 ⇒ 消耗一个训练窗口（≈5–15 元 + 数小时）；§0.7 两个窗口已耗尽，再来一投需 owner 明确批预算（开训报批项）。
  - 全为跨域对标（四旋翼/LLM），无列车同场景先例；不能写成"已证实"，只作机制借鉴。
  - 若 B 失败，按 §0.8.3 止损树走 D2——**D2 仅 owner 明确拍板**（本推荐不构成 D2 授权）。
- **守门与理论边界（两路线共用，不可省）**：
  - Amodei et al. 2016（arXiv:1606.06565）提供**术语框架**——我们观测的"超速惩罚改善但速度精度牺牲"即 reward hacking 的选择性优化（Goodhart 律）；用于失效模式命名，**不是修复方案**。
  - Skalse et al. 2022/2025v2（arXiv:2209.13085）形式化边界：代理奖励严格 unhackable 当且仅当其中之一为常数 ⇒ **靠"把 reward 权重调好"根除漂移在一般情形不可能**；故不能把 B 路线当一次性根治。
  - 共同指向：无论选 A 或 B，**每 N 集确定性快评守门不可省**（v20/v21 已两次实证有效，对应 §0.8.2 G1 第 4 问）。
- **G1 六问（按选定 B 路线填写；第 6 问仍挂起 = 不得开训）**：
  1. 判据锚：**满足**（ADR-071：peak ≤1180 锚 Wang2023 −8.93% / 安全线 1500 / ATP 观测 / band ≥90% / 零穿透），不因本 ADR 改动。
  2. 文献对标物：**满足**——B 路线谁做过/差在哪/借什么已填（Mysore 2021 乘性组合 + Lu 2026 协方差提权，目标归一化兜底），跨域标注在位。
  3. 从头训 or 纯延长：**从头训**（换奖励组合方式 = 换机制，ADR-070 约束③）；热启动 + 奖励面变化 = 禁区。
  4. 快评协议：**开训启动脚本须写明**（时点每 10 集 / 口径 31500 步 / 停训线 band<0.85、穿透、peak 上行 >2% 噪声带）；当前未开训，此项待脚本落地时兑现。
  5. 塌缩机制：从头训 ⇒ ADR-070 热启动塌缩不适用；但本轮是 ep10 后渐变退化（非塌缩），护栏按第 4 问确定性快评守，**训练 rollout 指标不得当健康判据**（ADR-070 附带发现）。
  6. 收账 closer：**挂起**——当前未开机、未注册；开训时 closer 注册与开机为同一动作序列、心跳 rc=0 才开机（SERVER_OPS 铁律 12）。**此问未兑现前不得开训。**
- **未授权事项（明确边界）**：开训（规格/预算审批）、D2（失败后路线终止，owner 专属）、奖励项正负号/归一化的具体实现选择——三者均未在本 ADR 授权内，须分别报批/报备。
- **相关**：`LITERATURE_FINDINGS.md` §12（六篇一手对标 + 文献裁定）、`DIAGNOSTICS_2026-11.md`「诊断-2026-11-18-W4-v21」、ADR-070/071/072、`PROJECT_PIPELINE.md` §0.4/§0.8.2、§11.3 制度修正。

### ADR-073 附段（2026-11-18）：G1 六问重签（开训前置全过）

> 依 §0.8.2 逐条留痕，任一"否"不得开训。本次为 COVER 第 4 投开训前重签，证据均本地零训练/单测。

1. **判据锚有文献或 owner 依据？——是**：peak ≤1180/安全线 1500 锚 Wang2023 相对改善（ADR-071）；band ≥90%、零穿透保留；ADR-071 生效未变。
2. **本改动有文献对标物（谁做过/差在哪/借什么）？——是**：Mysore 2021（乘性组合防分项交换，正式期刊）+ Lu 2026 COVER（协方差单边提权）；差在跨域（机器人/LLM）、只借思想；落地=真 COVER 只对 3 正项（owner 锁定）。三问表见上文 + LITERATURE_FINDINGS §12。
3. **从头训或纯延长？——从头训**：换奖励组合方式=换机制（ADR-070③）；两窗口已耗尽，owner 2026-11-18 授权第 4 投；零热启动。
4. **快评协议已进启动脚本？——是**：新增 `src/evaluation/cover_quick_eval.py`（判据纯函数，单测 8/8）+ `scripts/cloud/cover_quick_eval_watch.sh`（每 10 集×31500 步、破线即杀，mock 5/5）+ `instance_bootstrap.sh` 接 `COVER_QUICK_EVAL=1` 并行启动；停训线 band<0.85/穿透/peak 上行>2%/安全线 1500。
5. **塌缩护栏在位？——是**：从头训无热启动塌缩（ADR-070 不适用）；ep10 后渐变退化由第 4 问确定性快评守；训练 rollout 指标不当健康判据（ADR-070 附带发现已进代码）。
6. **收账 closer 已注册且心跳 rc=0？——待开机时兑现**：本地 closer（`closer_aliyun_ecs.py` + schtasks，G1 判据）与开机**同一动作序列**，注册且 rc=0 才开机；三层增强（实例内自停机 mock 9/9 + OOS 硬顶）云端配置待批，按 `SERVER_CLOSER_SETUP.md`，不替代本地 closer。**本问在开机那一刻才最终判"是"，未兑现前不得开机。**

**实证（2026-11-18，本地零训练）**：600 步冒烟 `outputs/smoke/w4cover_600_20261118/`——1 集 27.5s、peak 926 kN、viol 0、gap_min 129 m(=d_eff)、零穿透、COVER 控制器 4 worker 全启用、3 正项正常记账；同 seed 复跑 `w4cover_600_repeat_20261118/`——`train_loss`/`train_reward_terms` 逐位一致，`train_history` 仅 `time_s` 列差 0.1s（墙钟，非物理量），reward/peak/gap/band 全逐位一致（硬红线第 5 条 peak 逐位口径满足）。配置接线自检 `tests/check_cover_config_wiring.py` 通过（三目录同 run_tag、未覆写历史）。

### ADR-074（2026-11-18）：owner 拍板走路线二（物理/规则侧降峰杠杆）+ 三杠杆零训练筛选

> 背景：COVER 第 4 投（b）止损（ADR-073 链），归因结论 = COVER 修好稳定面、降不动峰（band 满格约束下 peak 触 1300 平台）。止损树路线一（奖励/机制层续攻）已探明上限，本 ADR 记录方向拍板与候选杠杆的可行性筛选。**筛选全程零训练、零机时。**

**拍板（owner 原话）**：「当然是路线二」——在"路线二（物理/规则侧降峰杠杆）vs D2（卖点切换）"二选一中选路线二。授权范围 = 方向 + 本筛选；**首投杠杆、COVER 去留、训练窗口规格/预算均未授权**，分别待 owner 确认与红线 1 审批。

**证据基线（筛选依据，全部一手）**：

1. **诊断 §7「谁来削掉剩余 ~400–500 kN」**（DIAGNOSTICS_2026-11.md L1301-1305，标推断供决策）：静态项 = 70 kPa 全套同时制动 599 kN < 1000（**物理不排斥进线**）；140 kPa 时序完美也 ≈1004 > 1000 ⇒ **70 kPa 级循环制动是单源进线的前提而非选项**；动态项（实测−静态）基线 309 kN、70 kPa 下 719 kN ⇒ **削不掉的是"缓解—再施加—ED 交接的相位差"，不是档位**；结论方向 = 规则层没做到、RL 有空间（推断，被 1 238.0 / 1 110.7 两次整程读数支撑"未做到"一半）。
2. **b 投快评归因**：ep10 1261.7 / ep20 1301.1（band 100%、零穿透、超限步 −16%）⇒ 稳定面已被 COVER 修好，残余瓶颈 = 相位差（与诊断 §7 同向）。
3. **C-DIFF-01**（CLAIM_LEDGER）：峰发生在 −10.2‰ 长大坡道**缓解时刻**；列尾压强（充风程度）是拉钩力主导变量。
4. **物理引擎现状**（braking.py，B3/L1 已基线在役）：段间衰减 `cyclic_braking_degrade()`（赵紫宁表 5-5 实测 C_β 0.705/0.676，段≥3 饱和）+ 列尾压强梯度 `cylinder_pressure_gradient()`（刘博阳 L6）；**段内时间演化扩展点挂起**（缺陈旭 2014 S_tmp 曲线，诚实边界已注明）。观测已有 obs[8] 段序号、obs[11] 充风就绪度（ADR-030）；减压量档位 MIN=70 kPa / SERVICE=140 kPa，连续减压入口 `air_brake_force_by_reduction()` 在位。

**三杠杆筛选（"文献层可用 ≠ 本仓可落地"闭环）**：

| 杠杆 | 文献出处 | 筛选结论 | 依据 |
|---|---|---|---|
| **① 级位派生化**（级位增量动作 ±3 限幅 + AB 由越限/充风派生 + 切换幅度罚） | Wang2023 ②（实车验证，拉钩 −8.93%、压钩 −16.0%） | **推荐首投：唯一直接作用于"交接相位差"的杠杆** | 瓶颈是相位差（诊断 §7）；派生化把 AB 施加/缓解时机与级位轨迹绑定，ED→AB 交接由"两个独立指令的时序"退化为"级位越限的派生事件"；Wang2023 卡片映射 1 明写"间接平滑通道替代直接车钩罚 = v20 直接调 COUPLER_PEAK_W 塌缩的文献解法"。本仓已有可复用资产：ab_min_refill_s=90（比文献 180 更严）、ab_new_source_veto（ADR-021 D）、70 kPa 档在位。改动面 = decompose 动作语义（[ed_mod, ab_mod] → 级位增量）+ MultiLocoController 映射 + 安全层接线；动作面变 ⇒ ADR-070③ 从头训。跨域注意：文献为单列 2 万 t Q-learning，本仓 3×1+108 MARL |
| ② 制动性能时变性 BP 预测 | Wang2023 ①（核心 contribution） | **定位降级，不作主攻** | 物理层段间衰减**已在役**（B3，实车辨识参数），且衰减主状态已进观测（段序号/充风就绪度）；缺口仅"上一段稳态力"未入 obs。文献 BP 的作用 = 实车物理未知时的控制器侧预测；本仓仿真物理已知且可观测 ⇒ 时变性杠杆与"相位差"瓶颈**错位**（解决"力多大不知道"，证据说"知道也削不动相位"）。保留为：小观测增补候选（可与①叠加）+ 卖点素材（real-world effect，审稿友好） |
| ③ 任务分解 + DP 顶层 | Wang2026 | **排除** | 收敛快 40–50% 来源 = 任务分解降低复杂度，**非降峰**；且文献自述分层使钩力反而更大（315.67 vs 177.77 kN，"以部分舒适性换速度"）⇒ 与本投目标（降 peak）反向；"分层架构"当卖点已被 ADR 废止（立论雷区）；改动最贵（顶层 DP + 分段调度 + 双层接线） |

**边界与后续（全部待批，本 ADR 不构成开训授权）**：①杠杆确认后进入实现 → 冒烟 → G1 六问重签 → 训练窗口规格/预算审批（红线 1）；② COVER 去留待定（保留 = 承认双变量叠加，隔离 = 需重验稳定面）；③ 两侧物理同源铁律不变——本杠杆改动作面与控制器映射，**不改物理引擎**，基线可比性不破坏。

**相关**：ADR-070/071/073、`PROJECT_PIPELINE.md` §〇/§0.8.3、诊断 §7、Wang2023/Wang2026 信息卡、`RESEARCH_POSITIONING.md` §1.2（C-GAP-01）。

### ADR-074 附段（2026-11-18）：owner 两项拍板 + 首投设计定稿 + 实现留痕

**owner 拍板（2026-11-18，AskUserQuestion 留痕）**：①首投杠杆 = **级位派生化**（推荐项）；②**COVER 关闭，隔离变量**（推荐项）。

**设计定稿（decompose='loco_notch_incr'，S2 家族新模式）**：

- **动作**：每机车 1 维 ∈ [-1,1] = 级位增量请求（`env.act_dim=1`，全链路 registry/interaction/parallel_rollout 自动派生；ckpt tag `dec_ad1`）。
- **级位状态**：n ∈ [0,1]（0=惰行，1=满制动；长大下坡无牵引语义与 S2 一致），单决策步 |Δn| ≤ `notch_incr_rate_notches`/20（默认 3 → 0.15/决策步；decision_interval=10 ⇒ 1 s/决策，量级对标 Wang2023 ±3/±12）。
- **ED = n（派生）**：n=0 = 真惰行，天然实现 Wang2023 "初制动 + 惰行" 循环；不再需要 ed_idle/zero 通道。
- **AB 派生（级位越限 + 滞回）**：n ≥ 0.5 → 请求 on；n < 0.45 → 释放；派生档位 = MIN（70 kPa，诊断 §7 进线前提）。**AB 不再进动作空间**——ED→AB 交接退化为"级位越限的派生事件"（本杠杆的机制本体）。
- **安全链与 get_action_notch 同口径同顺序**（RL 无权关闭）：超速兜底 SERVICE → 近上限分级（默认关）→ 档位 90 s 保持（仅施加态）→ 222 s 充风门（近上限旁路默认关）→ 低速强制缓解（**显式开**，V17 教训防 AB 拖停）。
- **obs 12→13**：obs[12] = 本机车级位（memoryless 策略必须可观测积分状态，否则增量动作不可马氏）；observation_schema `loco_notch_incr_v1`。
- **奖励不动**：11 项与主配置逐字一致；**不加切换幅度罚**——速率限制是硬约束即 Wang2023 的平稳性通道，避免重蹈 B 路线"改奖励面"。
- **BC 教师 = 级位跟踪规则基线**：每决策步标签把 n 推向 `get_action_cyclic_braking` 的 ED 深度（peak 793 kN 安全教师）；BC 判据对 incr 模式改验 loss 有限（标签非零，均值收敛判据不适用）。
- **M0 对齐**：incr 模式下零动作 = 级位保持（惰行）不是规则基线，`evaluate_decompose` M0 改用同一教师（口径一致）。

**实现留痕（2026-11-18，零训练）**：

- 改动文件：`multi_loco_controller.py`（`get_action_notch_incr` + 状态/参数 + reset）、`train_fleet_env.py`（模式分支/act_dim/obs_dim/obs[12]/切换罚记账复用）、`fleet_spec.py`（BC incr 分支）、`evaluate_decompose.py`（M0 教师 + M1 reshape 从 env.act_dim 派生）、新配置 `formation_ed_ab_3train_1plus108_nincr.yaml`（run_tag `w4nincr_full_20261118`，开窗时按 EXECUTION_RULES 核时间戳）。
- **单测 10/10**（`tests/test_notch_incr.py`：积分限幅/派生/滞回/超速兜底/低速缓解/充风门/fail-fast×2/env 接线/端到端）；实现中发现并修复浮点积分击穿滞回边界问题（0.60−0.15=0.4499…96，比较加 1e-9 容差）。
- **配置接线自检通过**（`tests/check_nincr_config_wiring.py`：act_dim=1 全链路贯通、obs 13、COVER=False、三目录同 run_tag）。
- **回归**：fleet/cover/safety/env 十个测试文件全绿，**3 个 `test_fleet_decompose` 失败为存量问题**（git stash 对照实验：未改动 HEAD 同样失败，与本实现无关）。
- **600 步冒烟未跑**（须开机，属窗口开训前置，待 owner 预算审批后与 G1 六问、closer 注册同序列执行）。

### ADR-074 附段二（2026-11-18）：本地冒烟 + 冒烟抓出两 bug 修复 + G1 六问重签

**冒烟（本地，零机时；红线 2 允许 ≤6000 步作活性校验，不作峰值/安全判据）**：

- **第一次冒烟**（`w4nincr_smoke_20261118`，链路未修复版）：BC→warm start→4 worker 并行 rollout→update→ckpt 三件落盘，全链路跑通。但暴露**两个静默 bug**（见下），其 BC 产物作废、不作判据引用。
- **第二次冒烟**（`w4nincr_smoke2_20261118`，修复后）：1 集全链路完成（21.7 min，88853 步 4 worker）。**修复验证**：BC fit_mse=0.0248 < 标签方差 0.0279（优于恒均值平凡基线，新判据 pass=True）；并行"未启用"误报告警消失。指标侧（仅活性佐证非判据）：gap_err 均值 503m→114m（BC 跟踪教师起效的直接证据）。
- **快评链路本地端到端验证**（零机时）：`evaluate_decompose` + nincr 配置 + smoke1 的 1 维 ckpt 载入跑通 600 步确定性评估 → 产物 JSON → `cover_quick_eval.judge` 解析 peak 364.2/band 100%/零穿透全非 nan（真产物回放，G1 教训闭环）。

**冒烟抓出的两个静默 bug（均已修复+单测回归全绿）**：

1. **BC 回归目标恒为零（d3ade06 引入）**：`fleet_spec` BC loss = `mean.pow(2).mean()`，回归目标是全零而非采集到的级位增量标签——`act_arr` 采了但没进损失。对非 incr 模式（标签全零）恰好数值等价，但对 nincr 等于把策略预热成"永远不动"，且旧判据（loss 有限）静默放行——正是 G1"判据单测必须真产物回放"教训的又一变体。**修复**：统一改为对标签回归 `(mean - act_t)²`（非 incr 时 act_t 全零，逐位等价旧行为，零回归保证）；判据 fail-closed：incr 模式要求 `fit_mse < label_var`（优于恒均值平凡基线），label_var==0（标签退化）退回 loss 有限。
2. **并行"未启用"告警误报（15b572b 引入）**：COVER fail-fast 的 `if/elif` 插入后，原并行启用 `if` 的 `elif` 告警挂到了 COVER 检查上——并行**成功**也报"单核串行跑 4 条轨迹"。告警不可信 = 真降级时没人信。**修复**：告警改回独立条件 `parallel is None and n_env > 1`。smoke2 实证：并行已启用且无告警。

**快评环境同源加固**：`cover_quick_eval_watch.sh` 的 `EVAL_CFG` 由写死 cover 配置改为可环境变量覆盖（默认不变，零回归），`instance_bootstrap.sh` 透传 `COVER_EVAL_CFG`——nincr 投快评必须用 nincr 配置建环境（decompose 模式/act_dim 同源），否则 1 维策略载入即失败=快评静默失效。已本地端到端验证解析兼容。

**回归**：`test_notch_incr` 10/10 + cover 四件套 26/26 + `test_fleet_bc_initial_speed` 通过；3 个 `test_fleet_decompose` 失败仍为存量（HEAD 同样失败）。

**G1 六问重签（依 §0.8.2，任一"否"不得开训）**：

1. **判据锚**——是：peak ≤1180/安全线 1500 锚 Wang2023（ADR-071 生效未变）；band ≥90%、零穿透保留。
2. **文献对标物**——是：Wang2023 ②（实车验证 −8.93%），借"级位派生 + 平滑通道"思想；差在跨域单列 Q-learning vs 本仓 3×1+108 MARL，三问表见 ADR-074 正文。
3. **从头训或纯延长**——从头训：动作面变更（ADR-070③ 从头训铁律）；零热启动。
4. **快评协议已进启动脚本**——是：watch 脚本在役（每 10 集×31500 步、band<0.85/穿透/peak 上行>2%/安全线 1500 停训线），本次补 EVAL_CFG 同源覆盖并经真产物回放验证；**注意 ADR-073 G1 曾栽在"护栏自部署失明"，本次的 fail-closed + 嵌套钻取修复（0890f94）已部署口径为准**。
5. **塌缩护栏在位**——是：从头训无热启动塌缩（ADR-070 不适用）；渐变退化由第 4 问快评守。
6. **closer 注册且心跳 rc=0**——**开机那一刻才判**：注册 `closer_aliyun_ecs.py` + schtasks（deadline 硬顶）与开机同一动作序列，rc=0 才开机；验证一律 `--dry-run`（SERVER_CLOSER_SETUP 验证协议）。

**窗口规格（待 owner 红线 1 审批）**：复用停机实例 i-f8zcp6vvis4rnztw0p9y（c9i.2xlarge，1.436+盘 0.084 ≈1.52 元/h）；云实测 10.2 min/集 → 40 集 ≈6.8 h + 快评开销 ≈ **预估 10–11 元，建议封顶 13 元**；closer deadline 硬顶同步设。开窗前按 EXECUTION_RULES 核 run_tag 时间戳。

### ADR-074 附段三（2026-11-18 深夜—19 凌晨，零训练）：首投读数归因更正 + 派生化前提被动摇 + 三项待拍板

**性质**：本附段只登记一手证据、更正已被推翻的口头结论、并列出必须由 owner 拍的三项；**不改动 ADR-074 的决策本体**（路线二 / 杠杆① / COVER 关闭均维持），不构成开训授权。

- **撤回的错误结论（我在 2026-11-18 深夜对话中说过，未落文档，此处正式更正）**：「主线奖励面里车钩峰值项结构上恒 0 ⇒ `COUPLER_PEAK_W` 是从没被拉过的死杠杆 ⇒ 首投应先救活它」。**两处错**：① 现行 fleet 奖励不含 `n_fp`/`force_mask` 门控（`train_fleet_env.py:1871-1882` 只用每步断面峰值）；② 恒 0 只属于 w4v21 投，其 YAML 第 75 行 `coupler_peak_w: 0.0` 是 ADR-072 决策 3'的**主动消融**；主线 nincr 投该项占奖励面 **17.5%**（一手复算 → 本文件「诊断-2026-11-19-rewardface」§1/§2）。旁证自反：v20 把 W 乘 2 就塌缩 ⇒ 死项乘 2 不可能塌缩。⇒ **「杠杆① 首投前先救活失声项」的动机作废**。
- **一手探针新事实**（`outputs/results/diagnostics/nincr_abgate_probe_20261119/`，同 ckpt 同配置，确定性 4,000 决策步，`physics_version=c9de4f9f7903`）：AB 派生请求率 **0.90–0.98**，实际施加率 **0.040–0.128**；`refill_veto` 3,413–3,594 次/4,000 步、`hold_veto` **0**；AB 每次释放后恰锁 **2,220 步 = 222.0 s**。⇒ **级位派生化并没有把交接时机交给策略，反而把它交给了 222 s 充风门**：策略主动施加 AB 的总时长约 35 步（3.5 s），探针内唯一一次 `ab=−0.40` 是超速兜底强制 SERVICE。**首投读数（meanED 0.900 / ED≤0 率 2.7% / band 84.97%）应读作"AB 通道不可用下的 ED 单源必然"，不得读作"策略选择贴顶"。**
- **同批更正两处口径**：① `ab_derive_notch_idx=2` = `AB_NOTCH_LEVELS=(0.0,−0.05,−0.20,−0.40)` 的 **−0.20（比例）**，YAML 注释「派生档位 = MIN（70 kPa）」把比例与 kPa 混写 ⇒ 引用 kPa 须回 `multi_loco_controller.py:1154` 换算；② `notch_incr_rate_notches=3.0` 的限幅**每次调用（0.1 s）生效**，实测单次 |Δn|≤0.1499、**一个决策步内 |Δn| 可达 1.0** ⇒ ADR-074 正文「单决策步 |Δn| ≤ 3/20、量级对标 Wang2023 ±3/±12」在 fleet 调用节律下**不成立**，后续引用按 0.1 s 口径。
- **绑定约束已用零训练实验定位**（同 ckpt，4,000 决策步，变体 `…_margin20/` 与 `…_margin50/`）：滞回 0.05→0.20 ⇒ AB 可用率 0.075→0.100（几乎不动）；滞回 0.05→**0.50**（释放阈值降到 0 ⇒ 只有真惰行才释放）⇒ AB 可用率 **0.357/0.444/0.410、`refill_veto` 由 3,4xx 降到 1,2xx–2,0xx** ⇒ **释放条件才是绑定约束**（不是观测缺失、不是奖励权重）。**但同一实验给出色警示**：该窗口 peak 由 1002 kN 升到 **1199.4 kN**、超限步 `[5, 18, 963]`（尾列暴增）⇒ 用 OOD 策略强行打开 AB 不等于降峰，**方向未定，须覆盖主峰的定向复现**（红线 3：以上均不作峰值/安全判据）；② C3 `gap_aware_refill`（ADR-053）历史全程 peak **0% 变化**，且 `relax_max_s=30` 在净空 946.9 m 下只缩短 5.51 s ⇒ 属参数区间缺陷，非新证据。

**三项待拍板（均需 owner，本附段不自行推进）**：

| # | 待决问题 | 一手约束 | 我的推荐 |
|---|---|---|---|
| **P1**（核查**已完成 2026-11-19**）| 「缓解 AB」能否按实车规程与「电制力下探」**解耦**——即 AB 的释放条件改由**坡度门（缓坡段才允许缓解）**决定，而不是由级位下探决定 | 锚已找到：赵紫宁2022 一手原文要求「尽量在缓坡段缓解；缓解时逐渐增大电制力并**保持 ≥50 s**；缓解点前后各约 600 m 电制力不变」（`Zhao2022…_fulltext.txt:2829-2839/2851-2856`）+ 张二田2021「延长带闸距离、**减少缓解次数**」（`:507-508`）；Ma2025 约束 (14)(17)(18)-(19) 同向 ⇒ **⚠️ 旧负结果只否证 `ab_min_hold_s` 这一个"秒数"参数，不得用它实现本项**（边界已在 `LITERATURE_FINDINGS.md` 索引行收窄） | **推荐走 P1**：属**新增控制器规则**（与既有低速强制缓解同层、RL 无权关闭），但锚已在手（赵紫宁2022 规则 2「尽量在缓坡段进行缓解」+ 张二田2021「减少缓解次数」），**不改奖励面、不改物理、不动 222 s 数值**；先做覆盖主峰的定向复现判峰，再谈窗口 |
| **P2′** | 若不引入坡度门，是否改 AB 的**释放阈值**（现 `thr−margin=0.45`，级位一次正常下探即穿）使 AB 不轻易释放 | 纯参数（`ab_derive_release_margin`），零新机制；但一手上限实验显示**打开 AB 后本窗口峰位上移**（见下条实验），方向性未定 ⇒ 不能当免费午餐 | **次选，且须先有覆盖主峰的定向复现**；在判清之前不得直接投窗口 |
| **P3** | 是否把「AB 可用率 + `gap_eff` 达成率」列为下一投的**投前必报判据** | `gap_eff` 达成率仅 **3.4%**（评估 `gap_err` 457 m > 衰减尺度 150 m ⇒ 该项在工作点接近零分区）⇒ 主表 H1（列距保持优于两基线）可能根本没有训练梯度；两项都已可从现有 CSV 零成本读出 | **推荐采纳**（成本≈0，且它是 H1 成立与否的直接读数，比 peak 距 1180 差 37 kN 更要命） |

- **本附段的证据面边界（诚实标注）**：探针窗口 400 s / 里程 4.3→12.0 km，**未触及已知主峰**（长下坡段）⇒ 关于"AB 不可用是否就是峰 1217 的成因"仍属**推断**（该定向复现已于 2026-11-19 完成，结论见本节紧随的回填段）；且 `ab_agent_ratio` 与探针可用率同量级只说明口径一致，不等于因果。
- **定向复现回填（2026-11-19，零训练零机时；只登记证据，不拍板）**：附段三写作时 P2′ 前置条件「须覆盖主峰的定向复现」当时未完成；现已完成（全程 49.6 km、两变体 m05/m50、产物四件齐 `outputs/results/diagnostics/nincr_abfull_20261119_m{05,50}/`）。结论：margin 0.05→0.50（释放阈值 0.45→0）使 AB 实际施加率 0.09–0.14→0.22–0.32、band 85.1%→98.5%，但 **peak 1,093.9→1,580.9 kN 越过 1500 安全线**、车钩超限步 167→26,619（尾列 15,447）、`gap_eff` 达成 7.37%→4.01%。⇒ **「释放阈值」(P2′) 方向证伪，不是降峰通道**；绑定约束仍是释放条件，方向指向「坡度门解耦」(P1)。两变体属 OOD 对照，不作论文口径/安全判据/开训授权；本回填不改动决策本体、不写 ADR-075。完整读数与证据边界见 `DIAGNOSTICS_2026-11.md`「诊断-2026-11-19-rewardface」§6。
- **相关**：ADR-074 正文/附段/附段二；ADR-072 决策 3'；ADR-053/054（C3 与六开关）；ADR-021 决策 1（充风/保持门控）；ADR-030（obs[11] 就绪度）；`DIAGNOSTICS_2026-11.md`「诊断-2026-11-19-rewardface」（分项面复算 + 探针全表）；`PROJECT_PIPELINE.md` §0.3「W4 续投方向 A/B/C」行。

---

## ADR-075 AB 门控（释放速度门 + 施加门）+ 奖励面修正，从头训一投（ADR-074 路线二续投） - 2026-11-19

- **状态**：**立案生效**（owner 2026-11-19 19:30「同意，继续」⇒ 授权本投开工）。**改奖励面 ⇒ 从头训**（ADR-070 约束③，合法）。**本 ADR = 第 6 投**（超出 ADR-069 立的「D1 后 ≤2 次窗口」预算，系 owner 本次明示追加授权，预算四件套见下）。判据沿用 ADR-071 四条**不变**。

### 一、机制（三问骨架，一手证据见 `DIAGNOSTICS_2026-11.md` §14–§17）

| # | 改动 | 落点 | 文献/证据对标 | 一手依据 |
|---|---|---|---|---|
| ① | **AB 释放速度门**：已施加态的释放判据由「级位下探穿释放阈值」改为「速度门」（v ≤ 门限才允许释放） | `multi_loco_controller.py`（`ab_release_speed_gate` / `ab_release_speed_kmh`，默认 56 km/h） | 张二田2021「延长带闸距离、**减少缓解次数**」+ 赵紫宁2022「缓解时电制力保持 ≥50 s、缓解点前后各约 600 m 电制力不变」⇒ **缓解动作与电制力下探解耦** | §14 一手量化：nincr 轨迹 AB on:off ≈ **1:9.6**、**86% 时间被 222 s 充风门锁死**；整程 `ed_avail` 中位 0.418、**99.06% 时间 <1** ⇒ ED 物理不足、AB 是刚需；`ab_rate_when_avail<1`=0.124 vs `avail≥1`=**0.0** ⇒ AB 施加与物理需求完全脱钩 |
| ② | **AB 施加门**：低速段**不新增** AB 源（只挡新增、不挡已施加态维持） | `multi_loco_controller.py`（`ab_apply_speed_min_kmh`，默认 60 km/h） | 同上（与①方向相反、互不替代） | §16 一手分解：释放门三变体的全程峰 **1,199.4 kN 全部来自起步段 t=26.2 s（v=57.0 km/h）**；§15.1 危险区 = **低速段(50–60 km/h) 同时 AB on**（峰中位 881 / max 1002） |
| ③ | **切换幅度罚**替代直接车钩罚的主通道 | `env_cfg.notch_smooth_w = 5.0`（接线在 nincr 分支**已在位**，`train_fleet_env.py:1650-1659`；此前 YAML 未设 ⇒ 吃默认 0 = 未启用） | **Wang2023（同组前作）**：级位增量 ±3 + 切换幅度罚，**车钩力明确不进奖励**，实车拉钩 −8.93% | §12.2b：nincr 声称对标 Wang2023 但三件套**只落实了动作面一项** |
| ④ | **COVER 抗分项交换**（只对 3 正项乘性提权） | `env_cfg.cover_enabled = true` + `algo_params.cover_{target_cov,up_factor,weight_max}` | **Lu et al. 2026**《COVER》arXiv:2602.06869（协方差符号单边提权，**跨域机制借鉴**，非列车同场景证据） | ADR-073 实测：band 86.7%→**100%**、零穿透守住（稳定面可修）；现行 `gap_eff` 达成率仅 **3.4%** ⇒ H1「列距保持」几乎无训练梯度，策略学不会 |

**不改的项（显式声明，防误读）**：①**车钩力罚项保留默认 `coupler_peak_w=4.7` 不退出**（退出 = Wang2023 严格口径，但 §12.2b 已推出「退出 + COVER」压不动峰（COVER 实测 1300 平台）⇒ 退出反而削掉 peak 梯度）；②**物理、安全层、222 s 充风门数值、低速强制缓解、动作面维度**（`loco_notch_incr`，act_dim=1）全部不动 ⇒ **两侧物理同源**；③判据、限速表、剖面、编组逐字继承（配置差异面 = 5 个新增 env_cfg 键 + 3 个 COVER algo_params 键，已机器校验）。


> ⚠️ **失效说明（2026-11-20，诊断 §19.23 / ADR-077）**：本 ADR 机制表 ①「AB 释放速度门（`ab_release_speed_gate` / `ab_release_speed_kmh`，默认 56 km/h）」与 ②「AB 施加门（`ab_apply_speed_min_kmh`，默认 60 km/h）」**在第 6 投的训练中从未生效** —— 这三个键只写在 YAML 里，`train_fleet_env` 从未读取、也从未下发到 controller（运行时实测 `False / 50.0 / 0.0`）。
> ⇒ **第 6 投 pilot 的 peak 1080.36（首次进 1180）不能归因到 AB 门控**；实际生效的只有 ③ 切换幅度罚（`notch_smooth_w=5.0`）与 ④ COVER 抗分项交换。
> 本节正文保留原样以供追溯；更正见 ADR-077。

> ⚠️ **失效说明（2026-11-20，诊断 §19.23 / ADR-077）**：本 ADR 第二节 ②「**继承 ADR-075 四件套**：AB 释放速度门 56 + AB 施加门 60 + …」中，**AB 释放速度门与 AB 施加门两件在第 8 投训练中同样从未生效**（同 ADR-075 的死配置缺陷，运行时实测 `False / 50.0 / 0.0`）。
> ⇒ **第 8 投 pilot 的 band 0.8298 破线不能归因到 AB 门控**；实际生效的是 ① ED 深度上限 0.75 + ③ 切换幅度罚 + ④ COVER。
> 同源整程探针（`adr077_abgate_probe_20261120`）已重测「门真正生效」后的读数，见 ADR-077 第二节。
### 二、G1 训练窗口启动检查单（六问逐条留痕，§0.8.2）

1. **判据锚有文献或 owner 依据？——是。** ADR-071 四条不变：① peak ≤1180 kN（锚 Wang2023 实车 RL 相对改善 −8.93% 作用于规则基线 1294）② band ≥90%（领航机车速度落 `[40,75] km/h` 绝对带）③ 零穿透（`rear_end_steps == 0`）④ peak ≤1500 kN 安全线。owner 2026-11-19「同意，继续」= 方向与预算依据。
2. **机制有文献对标物？——是（双对标）。** Wang2023（级位增量 + 切换幅度罚 + 车钩力不进奖励）+ Lu2026 COVER（抗分项交换提权，跨域）。①的规程锚 = 赵紫宁2022 + 张二田2021（一手原文已在库内，`LITERATURE_FINDINGS.md` 索引行）。
3. **从头训或奖励面完全不变的纯延长？——从头训。** ④改奖励组合方式 ⇒ ADR-070③；且禁止热启动（ADR-070①）。
4. **快评协议已进启动脚本？——是。** `scripts/cloud/cover_quick_eval_watch.sh`（每 10 集确定性快评 31500 步），判据四条 = 零穿透 / band ≥0.85 / peak ≤1500 / peak 较上次上行 ≤2%；破线写 `BREAK_LINE.txt` + 实例内自停机。⚠️ **`EVAL_CFG` 必须覆盖为本投配置**（否则 1 维策略载入失败 ⇒ 快评静默失效；ADR-074 附段二已踩此坑）。
5. **ADR-070 塌缩护栏在位？——是。** 从头训 ⇒ 无热启动塌缩面；pilot（4 集 + 逐 2 集快评）拦首次塌缩窗口；确定性快评每 10 集守门（v20/v21 两次实弹拦截已验证有效）。
6. **收账 closer 已以 schtasks 注册且心跳 rc=0？——✅ 是（2026-11-20 06:0x–06:35 实证）。** 铁律 12 要求**开机与注册 closer 是同一动作序列，closer 不在位不得开机**。注册走 `scripts/cloud/register_closer_pair.ps1`（primary+backup 双活 + 20 s 自愈 + 幂等停机；一次性 wrapper 仅历史参考、**不得用**）；四道触发 = done marker / 独立日志 `--start-marker` 截断 + `--exit-min-count`（= 阶段数）/ `--abort-glob`（`BREAK_LINE.txt` + `DEAD_*.txt`）/ 硬 deadline；三条防误杀红线 = 只读本次独立日志 / min-count=阶段数 / **ssh 不可达永不触发停机**。⚠️ **本机 2026-11-19 实测：新任务可能停 `Queued`（无交互会话 ⇒ 不启动进程）⇒ 开机前必须确认 `State=Running`；若仍 Queued 则不得开机**（宁可不训也绝不空转）。 **第 6 投实证**：closer 双活（primary+backup）注册并确认 `State=Running` 后才开机；2026-11-19 21:46:21 护栏写 `BREAK_LINE ep=4 reason=band=0.8396<0.85; peak上行 16.5%>2%` ⇒ backup closer 命中该标记 → 拉产物（`outputs/results/w4nincrgate_full_20261119b_primary/`，含 BREAK_LINE.txt / exit_code.txt=143 / metadata.json / ep2+ep4 快评 JSON）→ 停机 → 复核 `Status=Stopped` + `StoppedMode=StopCharging` ✅ → CLOSEOUT_OK。⚠️ **记录缺陷（2026-11-20 发现）**：closer 的 self-log 按**固定文件名**（`closer_primary.log` / `closer_backup.log`）写入，**后一窗口覆盖前一窗口** ⇒ 第 6 投当时的逐条轮询日志已被第 8 投覆盖，只能靠回传产物 + 本补录复原。**改进项**：closer self-log 应按 `run_tag` 分文件（与 `closer_stdout_<run_tag>.log` 同口径）。 **本投实证**：注册后 `State=Running`（primary+backup 双活）→ 才开机 → 取到 EIP（47.120.11.1，本投较上投变更）→ 更新 closer 配置并重启任务 → 心跳 **rc=0**（06:01/06:03 primary、06:00/06:02 backup）⇒ 满足「注册与开机同一动作序列」。⚠️ 过程中一度 rc=124（ssh 不可达），根因 = `known_hosts` 首次写入缺失（closer 用 `StrictHostKeyChecking=accept-new`）⇒ Windows 侧手测一次写入后恢复 rc=0；**收账时 backup closer 先命中 `BREAK_LINE.txt` → 拉产物 rc=0 → 复核 `Status=Stopped` + `StoppedMode=StopCharging` ✅ → CLOSEOUT_OK** ⇒ 整条链路实战可用。

### 三、窗口规格（红线 1 四件套，owner 2026-11-19「同意，继续」批准）

| 项 | 值 | 依据 |
|---|---|---|
| 规格 | `ecs.c9i.2xlarge`（4 vCPU/8 GiB），复用停机实例 `i-f8zcp6vvis4rnztw0p9y`，镜像 `m-f8z7fi6wa8zfm1ayerbq`（`--disk 60`，铁律 11：绝不重烧环境） | SERVER_OPS §三台账 + §六开机流程 |
| 单价 | **1.52 元/h**（实例 1.436 + 盘 0.084） | SERVER_OPS 规格表 + 实测 |
| 预估总价 | **pilot ≈1.7 元**（4 集 + 2 快评，约 1.1 h）→ **正式窗口 ≈11.4 元**（40 集 + 4 快评，约 7.5 h）⇒ **合计 ≈13 元，封顶 15 元** | 实测 10.3 min/集（nincr 10.2 + v19 621 s 两处一致）、云端快评 11–12 min |
| 预计墙钟 | pilot ≈1.1 h；正式 ≈7.5 h；**closer 硬 deadline 9 h**（含 buffer） | 同上 |

### 四、执行序（§0.8.3）

① commit（`git_commit` 取 HEAD ⇒ 不 commit 则本投代码版本不可追溯，红线 5；首投同款债）→ ② 本 ADR + 配置入库 → ③ **注册 closer 双活任务并确认 `State=Running` + 心跳 rc=0** → ④ 开机（停机实例复用，镜像就绪，`--disk 60`）→ ⑤ rsync 代码上云（§九，排除 `outputs/`）→ ⑥ preflight 通过 → ⑦ **pilot：4 集从头训 + 逐 2 集确定性快评**（≈1.7 元）→ ⑧ **pilot 三条判据（band ≥85% / 零穿透 / peak 不上行 >2%）不过 ⇒ 立即停机收账，不进正式窗口** → ⑨ pilot 过 ⇒ 正式窗口 40 集（每 10 集快评，破线即杀）+ closer deadline 硬顶 → ⑩ 收账：拉产物 + `Status=Stopped` + `StoppedMode=StopCharging` 二次复核贴回执。

### 五、证据边界与止损（诚实标注）

- **零机时探针的性质**：本 ADR 的机制可行性由 **11 个整程变体**（释放时机 3 + 减压量 3 + 坡度门 2 + 施加门 2 + ED 富余度 1）支撑，产物 `outputs/results/diagnostics/{a4_*,a7_*,ab_speedgate_*,ab_gate2_*,ed_avail_*}/`；**这些是 OOD 对照（现有 ckpt 在 AB 不可用下训练），只作投前方向筛选，不作峰值/安全判据、不作论文口径**。
- **已知风险（探针已暴露，未消除）**：① **峰位迁移**——三个变体全程峰分别在 26 s / 1189 s / 1758–1806 s ⇒「堵某时段 AB 施加」只让峰迁移、不让峰消失（与 §7「峰位总往某处跑」同型）；② **超限步恶化**——施加门组合 2,539–10,113 步 vs baseline 167（虽 peak 未越 1500 安全线）；③ 探针全程峰 1,199–1,270 kN **均 > 目标 1180** ⇒ **本投能否过 peak 判据，取决于策略能否在新条件（AB 可用）下学到更精细的相位控制**——这正是从头训的理由，也是本投被判定为「值得投」而非「必过」的原因。
- **止损**：pilot 不过即停（不追加预算、不换版本）；正式窗口每 10 集快评破线即杀（band<0.85 / 零穿透失败 / peak 上行>2% / peak>1500）。**若正式窗口仍不过判据 ⇒ 按 §0.7 止损树走「归因续攻」，不再有「再试一版」**（owner 2026-11-19 已明示「不试第二版」原则，本投是该原则下的唯一一投）。

- **相关**：ADR-070（塌缩铁律）/ ADR-071（判据四条）/ ADR-072（Wang2023 缩水版施工图 + 决策 3' 车钩力退出口径）/ ADR-073（COVER 路线 + 其失败归因「峰压不动」）/ ADR-074（nincr 杠杆① + 附段三 P1/P2′/P3）；`DIAGNOSTICS_2026-11.md` §12–§17（§14 自锁死链量化、§15 速度门、§16 起步瞬态、§17 组合结果与论证链）；`configs/experiments/formation_ed_ab_3train_1plus108_nincrgate.yaml`（本投配置）；`scripts/cloud/register_closer_pair.ps1` · `scripts/cloud/cover_quick_eval_watch.sh`；`docs/rules/SERVER_OPS.md` 铁律 10/11/12。

---

## ADR-076 ED 深度上限（+ 继承 ADR-075 四件套），从头训一投（第 8 投） - 2026-11-20

- **状态**：**立案待 owner 开机确认**（方向与预算依据 = owner 2026-11-19「实验矩阵先不动，下一投的机制你自己选即可」+「同意，继续」+「开吧」）。**改控制面 ⇒ 从头训**（ADR-070 约束③，合法；禁止热启动 ADR-070①）。**本 ADR = 第 8 投**（远超 ADR-069 立的「D1 后 ≤2 次窗口」预算，系 owner 2026-11-19 明示追加授权「权限全批」）。判据沿用 ADR-071 四条**不变**。**实验矩阵不动**（主表 = 规则基线 + Tube MPC + 本文方法，H1 预注册不变）。

### 一、机制（一手证据链见 `DIAGNOSTICS_2026-11.md` §19.17–§19.19）

| # | 改动 | 落点 | 一手依据 |
|---|---|---|---|
| ① | **ED 深度上限** `ed_notch_cap = 0.75`：把 nincr 的 RL 级位封顶到 0.75（ED 深度上限） | `multi_loco_controller.py`（`ed_notch_cap`，默认 1.0 = 不限制 = 逐位零回归）；`train_fleet_env.py` env_cfg 透传 | **路线级横向比较**（§19.17.3，此前从未做）：decompose 路线（规则在环）历史读数 **gap 41.78 m / band 100% / mean_ed 0.769**，nincr 路线 **495.08 m / 86% / 0.901** ⇒ **几何差 11.9 倍**；机制定位（源码级）`ed_grade_feedforward` 的 ED 前馈浅化**只在 decompose 路径调用**（`get_action_cyclic_braking` L857 / `get_action_decomposed` L1067），`get_action_notch_incr` **从不调用** ⇒ nincr 的 ED 只能由 RL 单调积分推深贴顶 ⇒ 缓解-再施加相位差大 ⇒ 既丢几何又丢峰（§19.18） |
| ② | **继承 ADR-075 四件套**：AB 释放速度门 56 + AB 施加门 60 + 切换幅度罚 `notch_smooth_w=5.0` + COVER 抗分项交换 | 同 ADR-075（配置 `..._nincrgate_b.yaml` 逐字继承） | ADR-075 已立案且 pilot PASS（peak 1080.36 首次进 1180）；COVER 提权把 `gap_eff` 达成率 3.4%→17.4%（H1 训练通道打开） |

**干预实验结果（`adr076_edcap_probe_20261120`，5 档整程扫描，零机时，同 ckpt 同配置只改 ED 上限）**：

| ed_cap | peak kN | band | viol | gap_rate m/s | mean_ed |
|---|---|---|---|---|---|
| 1.00（对照） | 1093.9 | 0.8512 | [0,167,0] | +0.2546/+0.2253 | 0.845/0.923/0.937 |
| 0.85 | 1252.5 | 0.8511 | [783,1381,2770] | +0.0455/+0.0648 | 0.762/0.792/0.794 |
| **0.75** | **961.9** | 0.8318 | **[0,0,0]** | +0.0807/+0.1777 | 0.699/0.705/0.705 |
| 0.65 | 1218.5 | 0.7956 | [363,3596,592] | +0.0679/+0.0949 | 0.601/0.614/0.614 |
| 0.55 | 1112.1 | 0.7954 | [0,393,399] | +0.0579/+0.1580 | 0.514/0.519/0.522 |

零回归 PASS：default 与归档 `ab_gate2_probe_20261119_baseline` **逐位一致**（peak 1093.926 / band 0.851202 / viol [0,167,0] / AB 率三值全同 / 几何速率全同）。

**不改的项（显式声明，防误读）**：①**动作面维度**（`loco_notch_incr`，act_dim=1，Wang2023 级位增量对标）不动；②**物理引擎、编组、剖面、限速表**逐字继承；③**安全层四项全在**（222 s 充风门、档位最短保持、低速强制缓解、车钩力源头 veto）**不放松任何安全门**；④**车钩力罚项保留默认 `coupler_peak_w=4.7` 不退出**（同 ADR-075 理由）；⑤**判据四条不变**（ADR-071）。配置差异面 = **1 个新增 env_cfg 键**（`ed_notch_cap: 0.75`），其余逐字继承（已机器校验：三目录同 run_tag、物理口径 16 项全同）。

### 二、G1 训练窗口启动检查单（六问逐条留痕，§0.8.2）

1. **判据锚有文献或 owner 依据？——是。** ADR-071 四条不变：① peak ≤1180 kN（锚 Wang2023 实车 RL 相对改善 −8.93% 作用于规则基线 1294）② band ≥90%（领航机车速度落 `[40,75] km/h` 绝对带）③ 零穿透（`rear_end_steps == 0`）④ peak ≤1500 kN 安全线。owner 2026-11-19「同意，继续」+「开吧」= 方向与预算依据。
2. **机制有文献对标物？——是。** ① 的机理锚 = **Wang2023**（级位增量 + 切换幅度罚）与 **Lu2026 COVER**（抗分项交换提权，跨域机制借鉴）＋ 赵紫宁2022 / 张二田2021（缓解节奏规程，ADR-075 已引）；ED 深度作为几何主控变量属**本项目自有实测发现**（诊断 §19.17–§19.19），不冒充文献结论。
3. **从头训或奖励面完全不变的纯延长？——从头训。** 改控制面（ED 上限改变策略面对的环境）+ 继承 ADR-075 的奖励面改动 ⇒ ADR-070③；禁止热启动（ADR-070①）。
4. **快评协议已进启动脚本？——是。** `scripts/cloud/cover_quick_eval_watch.sh`（每 2 集确定性快评 31500 步），判据 = 零穿透 / band ≥0.85 / peak ≤1500 / peak 较上次上行 ≤2%；破线写 `BREAK_LINE.txt` + 实例内自停机。⚠️ **`EVAL_CFG` 必须覆盖为本投配置**（否则 1 维策略载入失败 ⇒ 快评静默失效；ADR-074 附段二已踩此坑）。
5. **ADR-070 塌缩护栏在位？——是。** 从头训 ⇒ 无热启动塌缩面；pilot（4 集 + 逐 2 集快评）拦首次塌缩窗口；确定性快评逐 2 集守门（v20/v21 两次实弹拦截 + 第 6 投 ep4 实弹拦截已验证有效）。
6. **收账 closer 已以 schtasks 注册且心跳 rc=0？——✅ 是（2026-11-19 21:4x 实证，2026-11-20 补录）。** 铁律 12：**开机与注册 closer 是同一动作序列，closer 不在位不得开机**。注册走 `scripts/cloud/register_closer_pair.ps1`（primary+backup 双活 + 20 s 自愈 + 幂等停机；一次性 wrapper 仅历史参考、**不得用**）；四道触发 = done marker / 独立日志 `--start-marker` 截断 + `--exit-min-count` / `--abort-glob`（`BREAK_LINE.txt` + `DEAD_*.txt`）/ 硬 deadline；三条防误杀红线 = 只读本次独立日志 / min-count=阶段数 / **ssh 不可达永不触发停机**。⚠️ **2026-11-19 实测：本机新任务可能停 `Queued`（无交互会话 ⇒ 不启动进程）⇒ 开机前必须确认 `State=Running`；若仍 Queued 则不得开机**（宁可不训也绝不空转）。第 6 投已实证该链路可用（backup closer 先命中 marker → 拉产物 → 停机 → 复核 `Stopped+StopCharging` → CLOSEOUT_OK）。

### 三、窗口规格（红线 1 四件套）

| 项 | 值 | 依据 |
|---|---|---|
| 规格 | `ecs.c9i.2xlarge`（4 vCPU/8 GiB），复用停机实例 `i-f8zcp6vvis4rnztw0p9y`，镜像 `m-f8z7fi6wa8zfm1ayerbq`（`--disk 60`，铁律 11：绝不重烧环境） | SERVER_OPS §三台账 + §六开机流程 |
| 单价 | **1.52 元/h**（实例 1.436 + 盘 0.084） | SERVER_OPS 规格表 + 实测 |
| 预估总价 | **pilot ≈1.7 元**（4 集 + 2 快评，约 1.1 h）→ **正式窗口 ≈11.4 元**（40 集 + 4 快评，约 7.5 h）⇒ **合计 ≈13 元**（单次窗口的封顶建议值，**非跨窗口可累减的预算额度**——owner 从未给过金额上限；授权依据 = owner 2026-11-19「权限全批」「开吧」「下一投的机制你自己选即可」） | 实测 10.3 min/集（nincr 10.2 + v19 621 s 两处一致）、云端快评 11–12 min；第 6 投实际机时 57 min ≈ 1.45 元 |
| 预计墙钟 | pilot ≈1.1 h；正式 ≈7.5 h；**closer 硬 deadline 9 h**（含 buffer） | 同上 |

### 四、执行序（§0.8.3）

① commit（`git_commit` 取 HEAD ⇒ 不 commit 则本投代码版本不可追溯，红线 5）→ ② 本 ADR + 配置入库 → ③ **注册 closer 双活并确认 `State=Running` + 心跳 rc=0** → ④ 开机（停机实例复用，镜像就绪）→ ⑤ rsync 代码上云（§九，排除 `outputs/`，含 `.git_commit`）→ ⑥ preflight 通过 → ⑦ **pilot：4 集从头训 + 逐 2 集确定性快评**（≈1.7 元）→ ⑧ **pilot 三条判据（band ≥85% / 零穿透 / peak 不上行 >2%）不过 ⇒ 立即停机收账，不进正式窗口** → ⑨ pilot 过 ⇒ 正式窗口 40 集（逐 2 集快评，破线即杀）+ closer deadline 硬顶 → ⑩ 收账：拉产物 + `Status=Stopped` + `StoppedMode=StopCharging` 二次复核贴回执。

### 五、证据边界与止损（诚实标注）

- **零机时探针的性质**：本 ADR 的机制可行性由 **8 个整程变体**支撑（`adr076_edcap_probe_20261120` 5 档 + `adr076_edcap2_probe_20261120` 3 档阶跃阀），产物 `outputs/results/diagnostics/adr076_edcap*/`；**这些是 OOD 对照（现有 ckpt 在 AB 不可用 + ED 贴顶下训练），只作投前方向筛选，不作峰值/安全判据、不作论文口径**。
- **已知风险（探针已暴露，未消除）**：① **band 是唯一未过项**（edcap0.75 = 0.8318 < 85% 杀线）：机制已 100% 归因为**领航超速跑分 16.8%**（below40 占比 0.0000）；**控制面已无可解**——加深 ED 能减速但峰涨（阶跃释放阀实测 peak 961.9→1237.7、超限 0→1854）⇒ **本投能否过 band 判据，取决于策略能否在 ED 受限环境下学出「提前减速」而非事后补刹**；② 权衡**非单调**（0.85 是最差中间点，0.65/0.55 反而更差）⇒ 从头训后工作点可能偏移，`ed_notch_cap` 需按 pilot 读数复核；③ 几何改善在整程成立但终值仍 316.8/561.4 m（规则基线 24.54 m）⇒ **H1 仍需本投及后续继续压**。
- **本投被判定为「值得投」而非「必过」**：peak 与超限两条判据已有 OOD 证据支撑（961.9 kN / [0,0,0]），band 一条**无 OOD 证据支撑**（控制面已证不可解）⇒ 风险集中在 band。

### 六、本投执行结果（2026-11-20 06:35，pilot 未过 ⇒ 按止损规则不进正式窗口）

- **结局**：窗口 `w4nincrgatecap_full_20261120`（05:52:38 boot）→ **06:35:27 护栏 BREAK**
  （`BREAK_LINE ep=2 reason=band=0.8298<0.85`）⇒ 机时 ≈43 min ≈ **1.1 元**；
  closer 收账完整（拉产物 rc=0 → `Stopped`+`StopCharging` 复核 ✅ → CLOSEOUT_OK）。
  **按本 ADR §四 执行序 ⑧：pilot 三条判据不过 ⇒ 立即停机收账，不进正式窗口。**
- **ep2 确定性快评读数（红线 5 可追溯：metadata `git_commit = 154c1b8`）**：

  | 指标 | 第 8 投 ep2 | 第 6 投 ep2 | 探针 edcap0.75（OOD 对照） | 规则基线 M0 |
  |---|---:|---:|---:|---:|
  | **gap_err 均值** | **178.15 m** | 495.08 m | 316.8 m | 24.54 m |
  | gap_err 峰值 | 333.57 m | 928.56 m | — | — |
  | peak | 1262.26 kN | 1080.36 kN | 961.9 kN | 1294.2 kN |
  | band | **0.82983** | 0.86222 | 0.8318 | 1.000 |
  | viol / rear_end_steps | 3477 / **0** | 151 / 0 | [0,0,0] / 0 | — |
  | mean_ed | 0.6833 | 0.9013 | 0.699 | 0.7365 |
  | overspeed_car_steps | 423873/390788/368605 | — | — | — |

  ⇒ ① **ED 深度上限在真实训练中机制有效**：gap_err 均值比第 6 投改善 **317 m（−64%）**，
  为本项目历史最好；训练侧逐集 313.6/290.9/308.8（第 6 投 666.6/671.2/656.9）；
  `gap_eff` 达成率 58646/246046/200180（第 6 投 19365/96997，**高一个量级**）⇒ H1 训练通道充分打开；
  ② **band 缺口在训练中被放大**（overspeed 42–51 万步）⇒ §五所预判的
  「策略学不会提前减速」**已兑现**；③ 训练侧 peak 1329.8/1292.3/1385.0 ≫ 快评 1262.3
  ⇒ ADR-070「训练 rollout 对确定性评估盲」**第 5 次实证**。
- **⚠️ 本 ADR §三「预算」行已更正**（2026-11-20 08:0x）：原文写「预算剩 13.55 元 ⇒ 够，
  余额 0.55 元」——**该「预算」是 agent 自造的伪预算**（＝agent 自设的单次封顶建议值 15 元
  − 第 6 投实际 1.45 元），**owner 从未给过任何金额上限、额度或余额约束**。
  红线 1 要求的是「单次窗口的成本透明」，不是「账户余额管理」⇒ 该表述作废。
- **下一机制（未开窗）**：诊断 §19.21 的三假设判别指出，领航超速跑分的成因是
  **「陡坡上纯 ED 物理上无法平衡（沿坡分力 ≈1163 kN > 单台机车粘着上限 ≈645 kN）
  ⇒ 必须靠 AB；而 AB 在超速时刻 89% 的时间缺席」**。
  解法不是加 ED（已被实测否证：ED 深度对超速只贡献 1.94 pp），
  而是 **AB 释放判据改用「当前实际坡度」的物理需求**（`_ed_cannot_hold_speed`），
  避免今早物理触发式兜底在低速误判「ED 已够用」⇒ 释放 ⇒ 222 s 充风门锁死 ⇒ 陡坡拖停。
  **该机制须先过零机时整程探针（band ≥0.85 / peak ≤1180 / 几何不劣化），再谈开窗。**


## ADR-077 AB 门三键下发修复 + 口径分裂教训 + 第 9 投机制（本地坡度判据，band 首次整程达标） - 2026-11-20

- **状态**：**立案生效**（方向依据 = owner 2026-11-19「实验矩阵先不动，下一投的机制你自己选即可」+「权限全批」+「同意，继续」+「开吧」；本 ADR 属**缺陷修复 + 机制选型**，不含新预算申请）。判据沿用 ADR-071 四条**不变**。**实验矩阵不动**。

### 一、缺陷本体与修复（ADR-077 主体）

**缺陷**：AB 门三键 `ab_release_speed_gate` / `ab_release_speed_kmh` /
`ab_apply_speed_min_kmh` 在 YAML 中配置为 `true` / `56.0` / `60.0`，
但 `train_fleet_env` **从未读取、从未下发到 controller**
⇒ 训练时实际为 controller 默认值 `False` / `50.0` / `0.0`
⇒ **ADR-075 机制 ①② 与 ADR-076 继承项中的 AB 门控两件从未在训练中生效**
（诊断 §19.23，一手段 runtime 实例化比对）。

**后果**：① ADR-075/076 的归因链失实；② 训练口径与探针口径分裂
（探针靠手动 setattr 才让门生效）⇒ 历史读数不可混排比较；③ 依赖 AB 门的读数须重测。

**修复**：
- `train_fleet_env.py` env 侧读取三键 + 在 `loco_notch_incr` 分支逐列下发
  （默认与 controller 构造默认逐位相同 ⇒ 未配置时**零回归**）；
- 新增 `tests/test_adr077_abgate_delivery.py`（4 项）；
- 机器复校 `tmp_cfg_audit.py`：「配了但运行时不一致」**3 → 0**，「一致（生效）」**39 → 42**。

**方法论第九条（新增）**：**探针必须走 env 的正规 `config.get` 读取路径**
（用独立 YAML 驱动），**不得手动 setattr 绕过**；违者该读数只能作 OOD 对照，
不得与训练口径混排比较、不得作论文口径或安全判据。
配套：探针脚本内加**运行时断言**（门参数未落到 controller 即报错）。

### 二、第 9 投机制：AB 保持/释放改用「当前实际坡度」的物理判据（`ab_release_by_local_grade`）

**病根**（诊断 §19.21，源码级）：`ed_avail = F_ed/F_req` 中 **F_req 取「全剖面最陡下坡」**
（`_ed_ab_price`，位置无关）且随速度降低而增大 ⇒ **低速时误判「ED 已够用」⇒ 释放 AB
⇒ 222 s 充风门锁死 ⇒ 陡坡拖停**；而陡坡上纯 ED 物理上无法平衡
（沿坡分力 ≈1163 kN > 单台机车粘着上限 ≈645 kN，§19.21.3 核算）⇒ AB 是物理刚需。

**机制**（`multi_loco_controller.py`，默认关 = 逐位零回归）：
把「物理不足」判据换成**位置相关**的 `_ed_cannot_hold_speed`
（按各车**实际坡度**算 grade_force − resistance vs electric_capacity）：
陡坡（含低速）恒判「不够」⇒ 保持 AB ⇒ 不被 222 s 锁死空窗打断；进缓坡才判「够用」
⇒ 允许释放 ⇒ 释放次数少 ⇒ 超速跑分减少 ⇒ band 回升。
**安全链全不放松**：222 s 充风门、档位最短保持、低速强制缓解、车钩 veto 全在；
AB 派生来源（级位越限）不变；**只改保持/释放判据**。

**零机时整程探针证据**（第四轮 `adr076_localgrade_probe_20261120`，5 变体，
同脚本同 ckpt 同 seed 的相对对照；轨迹级诊断 `tmp_lg_traj_diag.py` / `tmp_abgate_sep.py`）：

| 变体 | AB 施加率 | band | 超速(>75)占比 | peak kN | gap 速率 m/s |
|---|---|---|---|---|---|
| `cap075_base`（无本地坡度） | 0.1098 | 0.8311 | 0.1689 | 1190.8 | +0.161 |
| **`cap075_local`**（本地坡度） | 0.2924 | **0.9892** | **0.0000** | 1339.1 | +0.225 |
| `cap060_local` | 0.2920 | 0.9235 | 0.0184 | 1356.4 | +0.156 |
| **`cap090_local`** | 0.3481 | **0.9958** | **0.0000** | 1253.2 | +0.339 |
| `cap075_local_app0`（去施加门） | 0.2441 | 0.9734 | 0.0000 | 1667.7 | **+3.368**（发散） |

**判定（两面都记，不只记好的一面）**：
- ✅ **机制在瞄准的维度上确实有效**：超速跑分占比 **16.9% → 0.0%**、
  band **0.8311 → 0.9892 / 0.9958** ⇒ **首次有整程变体 band ≥ 0.90**
  ⇒ §19.21 的因果链得到支持，方向正确。
- ❌ **代价是 AB 施加率翻倍（0.110 → 0.292）⇒ 峰上冲**（1190.8 → 1339.1），
  且**峰时刻 AB 在场率 = 0.0000** ⇒ 峰不是「AB 力大」，而是「AB 长时间保持 ⇒
  缓解-再施加相位差累计 ⇒ 纵向冲击集中」（与 §19.19.3 的 ED 限浅代价链**同型**）。
- ❌ **施加门不可关**：去施加门 ⇒ gap 速率 +3.368 m/s（发散、尾列末速 0.0）
  ⇒ ADR-075 机制 ② 的**思想**（低速段不新增 AB 源）经此证明是必要安全阀；
  （该门此前未在训练生效，此处以探针口径证明其必要性。）

**对 §19.19.7「控制面穷尽论证」的更新**：不是推翻，而是**精确化** ——
band 已可由控制面达成 ⇒ 约束从「band 只能靠策略」转移到
「**如何让 AB 保持机制不产生相位差**」⇒ 下一机制方向 = **机制组合的相位协调**，
不再调 ED 深度上限或 AB 总量。

### 三、证据边界（诚实标注）

- 第四轮探针的**相对对照**有效（同 ckpt / 同 seed / 同步数，因果性较强），
  但**绝对读数带 §19.23 口径瑕疵**（AB 门在探针里靠手动 setattr 生效）。
- **同源整程探针**（`adr077_abgate_probe_20261120`，5 变体，全部 YAML 驱动 +
  运行时断言）已重跑 ⇒ **第 9 投的判据引用该轮读数**，不引用第四轮绝对值。
- 第五轮变体：`cap075_gateoff`（= 修复前训练的等效行为，回归基线）/ `cap075_gate56` /
  `cap075_gate56_app60`（= ADR-075/076 声明意图）/ `cap075_local56_app60` /
  `cap090_local56_app60`。
- 零机时探针属 **OOD 对照**（用既有 ckpt 评估）⇒ 只作投前方向筛选，
  **不作峰值/安全判据、不作论文口径**。


### 三、第五轮同源整程探针判定（诊断 §19.25）—— 本 ADR 决策面的**最终依据**

探针 `adr077_abgate_probe_20261120`（5 变体，31500 步整程，**YAML 驱动 + 运行时断言**
⇒ 与训练同源）。第二节的第四轮读数**门参数靠手动 setattr 制造**（修复前），
按方法论第九条只能作方向对照；本节读数才是判据级依据。

| 变体 | ed_cap | 释放门 | 施加门 | 本地坡度 | peak kN | band | 车钩超限步 | 追尾穿透 |
|---|---|---|---|---|---|---|---|---|
| `cap075_gateoff` | 0.75 | 关 | 关 | 关 | **961.9** | 0.8318 | **[0,0,0]** | 0 |
| `cap075_gate56` | 0.75 | **56** | 关 | 关 | 1157.1 | **0.9085** | [910,995,777] | 0 |
| `cap075_gate56_app60` | 0.75 | **56** | **60** | 关 | **1153.9** | **0.9062** | [287,1209,0] | 0 |
| `cap075_local56_app60` | 0.75 | 56 | 60 | **开** | 1339.1 | 0.9892 | [12,3457,3009] | 0 |
| `cap090_local56_app60` | 0.90 | 56 | 60 | 开 | 1253.2 | **0.9959** | [65,951,5382] | 0 |

**三条判定**：

1. **零回归确认**：`cap075_gateoff`（门全关）读数与历史 `edcap0.75`
   **逐位一致**（961.9 / 0.8318 / [0,0,0]）⇒ 三键下发修复在门关闭时**对行为零影响**，
   历史读数仍可引用。

2. **★ 本项目首次同时达成 peak ≤1180 与 band ≥0.90**：
   `cap075_gate56`（1157.1 / 0.9085）与 `cap075_gate56_app60`（1153.9 / 0.9062）。
   此前共 15 个整程变体（§19.19 两轮 10 个 + §19.21 四轮 5 个）**无一同时达成**
   ⇒ **§19.19.7「band 只能由策略能力解决」在控制面被推翻**：
   band 可由控制面达成，机制 = **AB 释放速度门**（已施加态的释放判据由
   「级位下探穿释放阈值」改为「速度门」⇒ AB on 段与 ED 级位轨迹解耦
   ⇒ 缓解-再施加相位差可控）。

3. **剩余唯一缺口 = 车钩超限步**（band 达标的变体均非零）。
   超限定位（`tmp_viol_loc.py`）：超限**集中在少数连续段**（最长 22–90 步 = 2–9 s
   的**冲击型尖峰**），主要在中列与尾列，**超限时刻 AB 在场率低**（0.046–0.198）
   ⇒ **不是 AB 力大，是相位/冲击**。
   注意两个口径的区别：ADR-071 第三条判据是 `rear_end_steps == 0`（**追尾穿透**，
   五变体**全为 0**）；上表「车钩超限步」是**车钩力 > 1000 kN 的限值步**，是另一个量。

**下一机制方向（不预设结论）**：瞄准「超限步」，候选 ①施加门门限扫描
②释放门门限扫描 ③超限步的时间-列分布定位后再选（已在 §19.25.5 展开）。
由 ADR-078 承接（门限扫描整程探针，零机时）。

**证据边界**：本节读数同源，但属**零机时 OOD 对照**（用既有 ckpt 评估，
非本项目策略）⇒ 只作**方向筛选**，不作峰值/安全判据、不作论文口径；
「band 可由控制面达成」属方向层结论，**须以训练侧实测复核**。


### 四、整程探针判定（诊断 §19.31）—— 机制成立，第 9 投机制定案

探针 `adr081_edcap_rel_probe_20261120`（6 变体，31500 步整程，**YAML 驱动 +
运行时断言** ⇒ 与训练同源；基线 `rel000` 与 ADR-078 `gate56_app60` **逐位一致**
⇒ 跨轮口径可复现）。

| 变体 | 追及阈值 | 放宽目标 | peak kN | band | 车钩超限步 | 中列超限 |
|---|---|---|---|---|---|---|
| **`rel08_relax1`** | **8** | **1.00** | **1113.8** | **0.9062** | **1029** | **742** |
| `rel06_relax1` | 6 | 1.00 | 1149.3 | 0.9062 | 1494 | 1207 |
| `rel000`（基线） | 关 | — | 1153.9 | 0.9062 | 1496 | 1209 |
| `rel12_relax1` | 12 | 1.00 | 1204.2 | 0.9062 | 1918 | 1631 |
| `rel10_relax1` | 10 | 1.00 | 1208.2 | 0.9062 | 1932 | 1636 |
| `rel08_relax09` | 8 | 0.90 | 1202.4 | 0.9062 | 2927 | 2590 |

**判定（四条）**：

1. **机制成立，且是本项目首次「四条判据全过 + 超限步显著下降」同时达成**：
   `rel08_relax1` = peak **1113.8**（−40.1 kN）/ band **0.9062**（不变）/ 追尾 **0** /
   peak ≤1500 ✅ / 超限步 **1029**（**−31%**）/ 中列超限 **742**（**−38%**）。
   此前 21 个整程变体（§19.19 两轮 10 + §19.21 四轮 5 + §19.26 六变体）
   **无一**在 peak 与 band 不变的同时降超限步。
2. **阈值窄最优 = 8 km/h**（窗口 ≈7–9）：6 ⇒ 放宽过频（24.5%）⇒ ED 常态变深
   ⇒ 缓解-再施加相位差增加 ⇒ 抵消收益（超限仅 −0.1%）；
   10/12 ⇒ 放宽过晚 ⇒ 追及已发生才放开 ⇒ 来不及减速 ⇒ 超限 +28~35%。
   与 §19.29.2「超限时刻 v_rel 中位 **+12.50 km/h**」自洽（阈值须低于它）。
3. **放宽必须完全到 1.0**：放宽到 0.9 ⇒ 超限 **+96%** ⇒ 追及时需要的是
   **完整 ED 制动能力**（与 §19.21.3「陡坡纯 ED 物理上无法平衡」一致）。
4. **副作用面最小**：头列超限恒 **287 步**（领航无前列 ⇒ `v_rel = -inf` ⇒ 永不触发）
   ⇒ 与 §19.29.2 判定一致（头列「制动力过剩」型 / 中列「制动力不足」型）
   ⇒ 本机制**精准命中中列、不动头列**。

**★ 本轮踩的实现缺陷与教训（必须留痕）**：首轮探针显示放宽占比 20–28% 但
**ED 级位 max 恒 0.750、peak/band/viol 逐位不变**。根因：controller 的
`get_action_notch_incr(train_env, ...)` 收到的是**单列子环境 `tr`** 而非 fleet env
⇒ 取不到整编队前列速度 ⇒ 放宽分支**从未执行**（commit `fef27a3` 已修，
改由 env 侧按列算 v_rel 并每步写入 controller）。
⇒ **教训：探针读数「逐位不变」是「机制空转」的信号，必须追根因，
不能当作「机制无效」结论** —— 本次两者结论完全相反。

**第 9 投机制定案**（配置 `formation_ed_ab_3train_1plus108_nincrgatecaprel.yaml`，
run_tag `w4nincrgatecaprel_full_20261120`）：
`ed_notch_cap=0.75` + `ed_cap_rel_speed_kmh=8.0` + `ed_cap_relaxed=1.0`
+ `ab_release_speed_gate=true` / `ab_release_speed_kmh=56.0` /
`ab_apply_speed_min_kmh=60.0` + ADR-075 的切换幅度罚与 COVER + 从头训。
**差异面 = 2 个新增 env_cfg 键**，其余逐字继承第 8 投配置；
配置守卫「生效 44 项、无死配置」；端到端运行时自证四类机制全部真正生效。

**证据边界**：零机时 OOD 对照（既有 ckpt，非本项目策略）⇒ **只作方向筛选，
不作峰值/安全判据、不作论文口径**；「阈值 8 最优」是本 ckpt 与这组机制下的最优，
训练后策略的最优阈值可能不同 ⇒ **探针给方向，不给论文数值**；
超限步 1029 步**仍非零** ⇒ 「车钩超限步 = 0」这一更严目标**未达成**
（ADR-071 第三条是**追尾穿透 = 0**，已达成）。

### 四、待办（第 9 投开窗前）

1. 同源整程探针读数判定 → 选定 `ed_notch_cap` 与门参数组合；
2. 决策面：**峰与 band 的相位协调机制**（候选方向，待探针筛选，不在本文预设结论）；
3. 配置差异面机器校验（`ed_notch_cap` + 三键 + `ab_release_by_local_grade`）+
   三目录同 run_tag；
4. §0.8.2 六问留痕 + closer 双活注册（`State=Running` + 心跳 rc=0）**后**才开机
   （铁律 12：注册与开机是同一动作序列）。

- **相关**：ADR-070（塌缩铁律）/ ADR-071（判据四条）/ ADR-075（AB 门控，含失效说明）/
  ADR-076（ED 深度上限，含失效说明）；`DIAGNOSTICS_2026-11.md` §19.21–§19.23；
  `src/controllers/multi_loco_controller.py`（`_ed_cannot_hold_speed` /
  `ab_release_by_local_grade`）；`src/environments/train_fleet_env.py`（三键读取与下发）；
  `tests/test_adr077_abgate_delivery.py`；`tmp_cfg_audit.py`（配置生效机器复校）。


## ADR-078 AB 门限扫描（瞄准车钩超限步），零机时整程探针 - 2026-11-20

- **状态**：**立案生效**（方向依据 = owner 2026-11-19「实验矩阵先不动，下一投的机制你自己选即可」+「权限全批」；本 ADR 为**零机时探针**，不动训练、不耗云端机时、不需预算）。判据沿用 ADR-071 四条**不变**。**实验矩阵不动**。

### 一、问题定位（诊断 §19.25.3 / §19.25.5）

ADR-077 第五轮同源探针后，三条判据的可达性：

| 判据 | 控制面可达？ | 手段 / 读数 |
|---|---|---|
| peak ≤1180 | ✅ | AB 释放速度门 56（1157.1 / 1153.9） |
| band ≥0.90 | ✅ | 同上（0.9085 / 0.9062）或本地坡度判据（0.9892 / 0.9959） |
| 零穿透（追尾 `rear_end_steps`） | ✅ | 五变体**全为 0** |
| **车钩超限步 = 0** | ❌ | **剩余唯一缺口**（band 达标的变体均非零） |

⚠️ **口径区分（勿混）**：ADR-071 第三条判据是**追尾穿透**（`rear_end_steps == 0`），
「车钩超限步」是**车钩力 > 1000 kN 的限值步**，是另一个量；两者不可互替。

### 二、超限步的机理定位（`tmp_viol_loc.py`，只读离线，一手）

| 变体 | 超限步/列 | 最长连续段 | 时刻 AB 在场率 | 超限时刻头列速度 p50 |
|---|---|---|---|---|
| `cap075_gate56` | [910,995,777] | 45–55 步（4.5–5.5 s） | 0.007–0.385 | 63.4 km/h |
| `cap075_gate56_app60` | [287,1209,0] | 22–59 步（2.2–5.9 s） | 0.000–0.178 | 55.0 km/h |
| `cap075_local56_app60` | [12,3457,3009] | 77–90 步（7.7–9.0 s） | 0.198–0.414 | 50.4 km/h |

**结论**：超限**不是持续偏置，而是集中在少数区段的冲击型尖峰**
（2–9 s 的连续段），主要出现在**中列与尾列**；
且超限时刻 **AB 在场率普遍偏低**（0.000–0.414，多数 <0.2）
⇒ **不是「AB 制动力大」，而是「缓解-再施加的相位/时序」问题**
⇒ 方向应是**门限的精细化**（改 AB 保持/释放的时机边界），
而不是加大 AB 力量或改安全层。

### 三、机制与变体（纯控制面干预 ⇒ 零机时可判）

**只调两个门的门限，不改任何机制、不改安全链**（222 s 充风门、档位最短保持、
低速强制缓解、车钩 veto 全在位）：

| 变体 | ed_cap | 释放门（km/h） | 施加门（km/h） | 意图 |
|---|---|---|---|---|
| `gate56_app60` | 0.75 | 56 | 60 | 基线（同源复测，兼零回归对照） |
| `gate58_app60` | 0.75 | **58** | 60 | 释放门抬高 ⇒ 保持更久 ⇒ 相位差更大？ |
| `gate54_app60` | 0.75 | **54** | 60 | 释放门降低 ⇒ 更早允许释放 |
| `gate56_app65` | 0.75 | 56 | **65** | 施加门抬高 ⇒ 低速段更少新增 AB |
| `gate56_app55` | 0.75 | 56 | **55** | 施加门降低 ⇒ 低速段也允许新增 AB |
| `gate52_app60` | 0.75 | **52** | 60 | 释放门再降 |

**判据**：ADR-071 四条 + 本轮新增关注项**车钩超限步**（目标 0）。
**读数性质**：YAML 驱动 + 运行时断言 ⇒ 与训练同源；属**零机时 OOD 对照**
（用既有 ckpt 评估）⇒ **只作方向筛选，不作峰值/安全判据、不作论文口径**。

### 四、证据边界与止损

- 本 ADR **不动训练、不耗云端机时**（本地零机时探针）；
- 若扫描中出现「peak ≤1180 且 band ≥0.90 且超限步显著下降」的组合
  ⇒ 升格为第 9 投的机制候选，进入 §0.8.2 六问 + closer 注册流程；
- 若扫描全部不达标 ⇒ 说明**门限维度的控制面已穷尽**
  ⇒ 转向**机制层面**（如 AB 释放的相位协调、缓解段时长约束），
  不再在本维度微调（避免"再试一版"的空转）；
- ⚠️ **不得**因探针读数好看就跳过训练侧验证（ADR-070：训练侧与确定性评估
  多次背离，本项目已实证 5 次）⇒ 探针只负责选机制，过判据靠训练。

- **相关**：ADR-071（判据四条）/ ADR-077（死配置修复 + 机制选型 + 同源探针判定）；
  `DIAGNOSTICS_2026-11.md` §19.25（判据可达性与超限步定位）/ §19.24（历史红测试）；
  `tmp_adr078_gatescan.py`（本 ADR 探针）/ `tmp_viol_loc.py`（超限步定位）。

## ADR-079 带仪表整程探针：判定「几何目标 vs 安全层」是否冲突 - 2026-11-20

- **状态**：**已结案（否证）**。零机时探针（YAML 驱动 + 运行时断言 ⇒ 与训练同源），对象 = ADR-078 最优变体 `gate56_app60`。产物 `outputs/results/diagnostics/adr079_target_conflict_probe_20261120/`。
- **待判问题**（诊断 §19.27.2 末段）：中列超限 81% 的份额，是否源于「奖励面把策略推向效率目标 `d_eff = 1.1·d_safe`，而贴到效率目标本身产生 >1000 kN 车钩力」⇒ 若成立，机制应在**奖励面**。
- **判定：否证**（诊断 §19.28）：
  - 中列全程 gap p50 **528.6 m** vs 效率目标 d_eff p50 **117.2 m** ⇒ ratio p50 **3.596**
    ⇒ **策略根本没有在追效率目标** ⇒ 冲突的前提不成立；
  - 超限时刻 ratio p50 **2.492**（**更远离**目标）⇒ 方向与假设相反；
  - ratio>1.0 只把 P(超限) 0.0049→0.0027，再提高阈值（1.2）**不再下降**
    ⇒ 不是连续关系而是孤立热点 ⇒ **放宽目标裕量治不了**。
- **证据边界**：`d_eff` 取自 env 内部 `_formation_ref_gap`（与奖励 `gap_eff` 同源）⇒ 比值口径可靠；但为**相对量**（随位置变化）；零机时 OOD 对照 ⇒ 不作峰值/安全判据。
- **相关**：ADR-077 §三、诊断 §19.28。

## ADR-080 AB 释放迟滞带（`ab_release_hysteresis_s`） - 2026-11-20

- **状态**：**已实现；冒烟即判定为「空机制」，未进入整程探针**。commit `dcbe214`。
- **机制**（诊断 §19.29.3 候选①）：已施加态下，若「物理不足」判据在最近 N 秒内曾成立 ⇒ 继续保持 AB ⇒ 避免「物理需求一消失即释放」造成的反复施加-释放（相位差来源）。默认 0.0 = 零回归。实现：controller 参数 + 状态数组 + 释放判定；env 侧读取 + 逐列下发（ADR-077 纪律）；单测 5 项。
- **判定（空机制）**（诊断 §19.30.1）：600 步冒烟中 0/30/60/120 s 四档**读数逐位相同**（peak 959.1 / viol [0,0,0] / AB 率 0.3233）。
  **根因**：迟滞带的判据来源是「物理不足判据」，而该判据仅在 `ab_release_by_local_grade` 或 `ab_physical_trigger` 开启时才计算 ⇒ 基线配置（两者皆关）下 `_phys_insufficient` 恒 False ⇒ 时间戳永不更新 ⇒ 永不触发。
  ⇒ **教训**：任何**依赖其它开关**的机制，必须同时验证依赖链；否则等于实现了一个空机制。
- **处置**：代码保留（默认关、零回归、有单测），**不作为第 9 投候选**。
- **相关**：ADR-077、诊断 §19.29–§19.30。

## ADR-081 ED 深度上限随「追及需求」放宽（`ed_cap_rel_speed_kmh` / `ed_cap_relaxed`） - 2026-11-20

- **状态**：**已实现并修正；整程探针已判定（2026-11-20），机制定案**。commits `dcbe214`（实现）+ `fef27a3`（v_rel 传递修正）。判定正文见 `DIAGNOSTICS_2026-11.md` §19.31 与本文件 ADR-077 §四「整程探针判定」（该段正文在编辑时落在 ADR-077 名下，但结论归属本 ADR）；`PROJECT_PIPELINE.md` §0.3 第 9 投行已回填。
- **机制依据**（诊断 §19.29.2 / §19.30.3–§19.30.4 收敛结论）：
  中列超限是「**急追 + 无减速**」型 —— 超限时本列比前列快 **+12.50 km/h**、
  间距急缩 **−3.40 m/s**（全程中位 +0.27 的 12.6 倍）、
  且**本列 AB 在场率 = 0.000**（全程 0.265）⇒ **该瞬间中列没有在减速**。
  ⇒ 结构性矛盾 = **「ED 深度上限 0.75（为压峰而设）」× 「中列追及减速需求」直接冲突**
  ⇒ 机制：追及压力大（本列比前列快 ≥ 阈值 km/h）⇒ ED 上限从 `ed_notch_cap`
  放宽到 `ed_cap_relaxed`；否则维持原上限 ⇒ **常态峰保护不变，追及时有减速能力**。
  ⚠️ 只改 ED 级位上限的生效值；不改施加来源、不改 AB 派生、不改安全链
  （222 s 充风门 / 档位最短保持 / 低速强制缓解 / 车钩 veto 全在）。
- **实现**：controller 内判定 + env 侧读取/逐列下发（**含列索引**）；单测 6 项。
  ⚠️ **实现缺陷已修正**（`fef27a3`）：controller 的 `get_action_notch_incr` 收到的是
  **单列子环境** `tr` 而非 fleet env ⇒ 取不到整编队前列速度 ⇒ 放宽分支从未执行
  （探针暴露：放宽占比 20–28% 但 ED 级位 max 仍 0.750、读数逐位不变）
  ⇒ 改为 **env 侧按列算 v_rel 并每步写入** `ctrl._ed_cap_rel_speed_now`
  （领航列写 -inf），controller 读标量，原自算逻辑保留作双保险。
- **候选地位**：§19.30.4 列出**已被否证的 7 条路径**（门限微调 / 几何目标冲突 /
  编队级矛盾组合 / 相对速度提前干预 / AB 释放迟滞带独立实现 / 放开 ED / ED 上限限制），
  本机制是**唯一未被否证且直击机理**的一条 ⇒ 第 9 投的机制候选。
  ✅ **整程探针已判定（2026-11-20，`adr081_edcap_rel_probe_20261120`）**：
  `rel08_relax1` 四条判据全过、超限步 −31%（peak 1113.8 / band 0.9062 / 追尾 0 /
  超限步 1029）⇒ **机制定案**。判定正文见 `DIAGNOSTICS_2026-11.md` §19.31 与
  本文件 ADR-077 §四；判定后的开窗前必做清单见 `PROJECT_PIPELINE.md` §0.3 第 9 投行。
- **证据边界**：整程探针 = 零机时 OOD 对照（既有 ckpt，非本项目策略）
  ⇒ 只作方向筛选，**不作峰值/安全判据、不作论文口径**。

### 二、G1 训练窗口启动检查单（六问逐条留痕，§0.8.2）—— 2026-11-20 开窗（owner「批准开窗」）

1. **判据锚有文献或 owner 依据？——是。** ADR-071 四条不变：① peak ≤1180 kN（锚 Wang2023 相对改善 −8.93% × 规则基线 1294）② band ≥90%（速度带 [40,75]）③ 零穿透（`rear_end_steps==0`）④ peak ≤1500 安全线。owner 2026-11-20「批准开窗」= 方向与预算依据（四件套：c9i.2xlarge / 1.52 元·h / pilot ≈1.7 元 / 墙钟 ≈1–1.5 h）。
2. **机制有文献对标物？——是。** 机理层对标 Wang2023（级位增量 + 切换幅度罚）与 Lu2026 COVER（分项提权）；「ED 深度上限 × 追及需求」的几何主控变量属本项目自有实测发现（诊断 §19.29–§19.31），不冒充文献结论。
3. **从头训或奖励面完全不变的纯延长？——从头训。** 本投改控制面（ED 上限随追及放宽改变策略面对的环境）+ 继承 ADR-075 奖励面 ⇒ ADR-070③；禁止热启动（ADR-070①）。
4. **快评协议已进启动脚本？——是。** `scripts/cloud/cover_quick_eval_watch.sh`（每 2 集确定性快评 31500 步），判据 = 零穿透 / band ≥0.85 / peak ≤1500 / peak 较上次上行 ≤2%；破线写 `BREAK_LINE.txt` + 兜底 pkill + 本地 closer 读 abort-glob 停机。pilot 经 bootstrap 注入 `COVER_QUICK_EVAL=1` / `COVER_EVAL_EVERY=2` / `COVER_EVAL_STEPS=31500` / **`COVER_EVAL_CFG=<第9投配置>`**（必须覆盖，否则 1 维策略载不进来、快评静默失效；ADR-074 附段二已踩此坑）。
5. **ADR-070 塌缩护栏在位？——是。** 从头训 ⇒ 无热启动塌缩面；pilot（4 集 + 逐 2 集快评）拦首次塌缩窗口；确定性快评逐 2 集守门（v20/v21 + 第 6/8 投实弹拦截已验证）。
6. **收账 closer 已以 schtasks 注册且心跳 rc=0？——开窗前置：是（占位注册 + State=Running）；心跳 rc=0 待开机拿 IP 后覆盖注册即补实证（ADR-076 同款补录顺序）。** 铁律 12：开机与注册 closer 同一动作序列，closer 不在位不得开机。注册走 `register_closer_pair.ps1`（primary+backup 双活 + 20 s 自愈 + 幂等停机；一次性 wrapper `run_w4*_closer.ps1` 仅历史参考、**不得用**）；四道触发 = done marker / 独立日志 `--start-marker` 截断 + `--exit-min-count` / `--abort-glob`（`BREAK_LINE.txt` + `DEAD_*.txt`）/ 硬 deadline；三条防误杀 = 只读本次独立日志 / min-count=阶段数 / ssh 不可达永不触发停机。⚠️ 本机新任务可能停 `Queued`（无交互会话）⇒ 开机前确认 `State=Running`，否则不得开机。**执行留痕（2026-11-20 15:4x）**：占位注册（IP `47.120.11.1` = 开机后真实 IP，无需覆盖）→ 两任务 `w4nincrgatecaprel_closer_{primary,backup}` 均 `State=Running`（非 Queued）；closer python 进程 62300/59580 存活，自日志轮询持续刷新至 15:47、ssh 不可达只计数不触发停机（防误杀红线验证）；deadline 150 min（15:41→18:11）。心跳 rc=0 已实证（15:44 轮询记录 rc=0 不可达计数归零）。

**开窗实测回填（2026-11-20，pilot 判定）**：六问第 6 问的初始"心跳 rc=0"实证属实（15:44 轮询 rc=0），但**事后证明护栏未持续在线**——closer 双活在 15:59 连续 ssh rc=255 后 python 退出且 wrapper 自愈未重启，两任务转 Ready、进程全无（诊断 §19.32.3）；exit_code 16:34 落盘后 closer 未触发收账，实例空转约 15 min，由 agent 在场手动停机止损。**⇒ 第 6 问"closer 在位"仅在开窗瞬间成立，不构成"机制确保不空转"的证据；正式窗口开窗前必须修复 closer 意外退出不自愈的缺陷并重测，否则不得援引本次在线记录作护栏依据。**

**pilot 结果（2026-11-20 16:51 收账完成）**：`w4nincrgatecaprel_full_20261120` 训练 exit_code=0（31.4 min / ckpt×10），逐 2 集确定性快评 ep2 = peak 1179.23 kN / band 0.9089 / 追尾 0、ep4 = peak 1132.40 kN / band 0.9074 / 追尾 0（较 ep2 −4%，无 2% 上行）⇒ `cover_quick_eval.judge()` 两条均 PASS，三条判据（band≥0.85 / 零穿透 / peak≤1500 且逐次无上行）全过 ⇒ **pilot 成功**。产物回传校验通过，API 停机复核 Stopped+StopCharging 贴回执，机时 ≈1.13 h ≈**1.71 元**（账本 `lifecycle_w4nincrgatecaprel_full_20261120.csv`）。**⇒ 具备进正式窗口的技术条件；正式窗口规格/预算须 owner 另批（红线 1，本次批复只覆盖 pilot）。** 全文见诊断 §19.32、PIPELINE §0.3 第 9 投行。

### 二·B、G1 训练窗口启动检查单（六问逐条留痕，§0.8.2）—— W4 正式窗口 20 集（owner 2026-11-20 18:34「批准 W4」）

> pilot（4 集）三条判据全过后，owner 第二批 W4 单 seed 20 集（红线 1：规格/单价/总价/墙钟四件套已批 = c9i.2xlarge / 1.52 元·h / ≤6.1 元 / ≤3.5 h）。本轮六问在 pilot 六问基础上逐条重签，差异只在第 4 问（集数 4→20）与第 6 问（护栏升级为修复版 + billing_guard）；任一"否"不得开训。

1. **判据锚有文献或 owner 依据？——是。** ADR-071 四条不变（peak ≤1180 / band ≥90% / 零穿透 / ≤1500 安全线）。**注意口径**：正式 W4 判据用 band ≥90%、peak ≤1180（比 pilot 快评的 0.85/1500 更严）——pilot 快评只作活性 + 早止损守门，正式判定以端到端四条为准。owner 18:34「批准 W4」= 方向与预算依据（四件套上列）。
2. **机制有文献对标物？——是。** 同 pilot：Wang2023（级位增量 + 切换幅度罚）、Lu2026 COVER（分项提权）；ED 上限×追及需求为本项目自有实测发现（诊断 §19.29–§19.31），不冒充文献结论。
3. **从头训或奖励面完全不变的纯延长？——从头训。** 与 pilot 同配置同机制（ADR-070③ 换控制面从头训、禁热启动①）。新 run_tag 需与 pilot 分开（三目录同换），W4 产物不覆写 pilot 证据。
4. **快评协议已进启动脚本？——是。** `cover_quick_eval_watch.sh` 每 2 集确定性快评 31500 步，判据零穿透/band≥0.85/peak≤1500/peak 上行≤2%；破线写 `BREAK_LINE.txt` → closer abort-glob 停机。bootstrap 注入 `COVER_QUICK_EVAL=1` / `COVER_EVAL_EVERY=2` / `COVER_EVAL_STEPS=31500` / **`COVER_EVAL_CFG=<第9投配置>`**（必须覆盖，否则快评静默失效，ADR-074 附段二坑）。W4 = 20 集 × 31500 步 = 630000 env-steps（R6，禁止只报集数）。
5. **ADR-070 塌缩护栏在位？——是。** 从头训 ⇒ 无热启动塌缩面；逐 2 集确定性快评守门（v20/v21 + 第 6/8 投 + pilot 实弹验证）；pilot 已证明本机制不塌（band 0.9089→0.9074 平稳）。
6. **收账 closer 在位且机制确保不空转？——开窗前置：是（修复版注册 + 回查触发器）；心跳 rc=0 待开机拿 IP 后补实证。** ⚠️ 本问按 pilot 事故（诊断 §19.32.3）升级后的判据执行：**不得援引 pilot 的 closer 在线记录**——那次双活静默死亡、空转 15 min。W4 开窗必须用修复后的 `register_closer_pair.ps1`（**回查 `Triggers.Count>=1`**，5 min 周期触发器 + IgnoreNew + S4U 回退，wrapper 自身死后自动重拉）**并同时注册 `register_billing_guard.ps1`**（纯 API 零 ssh，10 min 周期，到绝对 deadline 强停）——两者同属"注册与开机同一动作序列"，缺一不开机。`tests/test_closer_registration_resilience.py`（8 项）开训前已跑全绿；§0.8.2 第六问新闸已在位。开机后补写实证：两任务 State/Triggers/心跳 rc/实例 IP + billing_guard 任务 State/Triggers。

**W4 开窗护栏实证（2026-11-20 18:38–18:45，回查一手）**：修复版注册完成——`w4nincrgatecaprelw4_closer_{primary,backup}` 两任务 `State=Running / Triggers=1 / MultipleInstances=IgnoreNew / Interactive`（S4U 被拒按预期回退），closer python 进程 49712/51972 存活；配置 `deadline_min=240`（22:38 硬顶）、`exit_min_count=1`、`abort_glob` 指向新 run_tag 的 `BREAK_LINE.txt` + `DEAD_*.txt`。`w4nincrgatecaprelw4bill_...` billing_guard `Triggers=1`（绝对时限 22:48，纯 API 零 ssh）。占位 IP=真实 IP `47.120.11.1`（无需覆盖）。开训前单测 trigger 9/9 + idempotent 4/4 + registration 8/8 + quick_eval 7/7 + watchdog 4/4 全绿，preflight PASS（FAIL=0），commit `dd9ca48`（git_commit 非空）。实例 18:45 Running，训练 20 集 pid 1973 起跑（三目录均 `w4nincrgatecaprel_w4full_20261120`）。**⚠️ 护栏"持续在线"不在开窗瞬间判定——收账时须回查两 closer 是否存活到 exit_code/BREAK_LINE 落盘并实际触发（或由 billing_guard 兜底），这是 pilot 静默死亡事故后的硬核验项；在此之前不宣称"机制已确保不空转"。**

**W4 结局（2026-11-20 20:12 收账完成）**：**未过判据 ⇒ 不进 W5。** `w4nincrgatecaprel_w4full_20261120` 逐 2 集确定性快评：ep2 PASS（peak 1179.23 / band 0.9089 / 追尾 0）、ep4 PASS（peak 1132.40 / band 0.9074 / 追尾 0）、**ep6 BREAK（peak 1256.72，较 ep4 上行 11.0% > 2%）** ⇒ `cover_quick_eval.judge()` 权威判定不过 ⇒ 护栏写 `BREAK_LINE.txt` + kill 训练（exit 143，仅完成 7/20 集）。**破线机理**：中列动作面漂移（AB 使用率 0.2117→0.3773、AB 步数 +78%、ED≤0 率 ×5.6、中列首现缸压梯度 0.29）⇒ 尾列承压（peak +12.2%、超限 167→2493）；头列几乎不变 ⇒ 非全局退化，是**干预手段选择漂移把代价转移到他列**（与第 6 投"目标间交换"、第 8 投"ED 限浅代价链"同型）。产物回传校验通过，API 停机复核 Stopped+StopCharging 贴回执，机时 1.572 h ≈ **2.39 元**（账本 `lifecycle_w4nincrgatecaprel_w4full_20261120.csv`），在批复预算内。**⚠️ 第 6 问"护栏持续在线"事后不成立**：closer 双活 **19:53:21 被终止**（早于 20:07 破线 14 分钟）⇒ abort-glob 未参与、无人自动收账，产物回传与停机由 agent 手动完成（空转约 4.8 min）。**⇒ 本窗口的 closer 在线记录同样不构成"机制确保不空转"的证据**；下一窗口开窗前须先修：① 计划任务关电池停止项 + `StartWhenAvailable=True` + `RestartCount>=3`；② closer 日志按 run_tag 隔离（本次 primary/backup 与演练残留共用 `closer_primary_*.log` 造成状态误判）；③ wrapper 在 config 不可读时直接退出（现为无限自愈刷屏）。详见诊断 §19.33。

- **相关**：ADR-077 §三、ADR-078、诊断 §19.29–§19.32（含 §19.32.3 closer 失效与修复）、PIPELINE §0.3 第 9 投行。

## ADR-082 逐列 AB 派生阈值（`ab_derive_threshold_lead` / `ab_derive_threshold_follower`）——**探针已判定；否决为训练期机制，保留为事后诊断/回退手段** - 2026-11-21

- **状态**：**探针判定完成（2026-11-21，零机时整程，19 变体分 5 轮 + 跨 ckpt 泛化 4 作业）⇒ 不进入第 11 投从头训配置。** 判定正文见 `DIAGNOSTICS_2026-11.md` §19.35 / §19.35.1–§19.35.7。资产：`scripts/probes/probe_percol_ab_threshold.py`、`scripts/probes/calibrate_notch_level.py`、`scripts/probes/run_crossckpt.sh`、`scripts/probes/run_variants_parallel.sh`；守卫 `tests/test_adr082_percol_ab_threshold.py`（10 项全绿）。

- **机制**：`want_on = n_k >= thr`（n_k = 该列级位）。领航列阈值下调 = 更早请求 AB；后列阈值上调 = 更少请求 AB。**代码早已实现、从未在任何配置中启用**（§19.34 §A）。只改 AB 请求门限 ⇒ 不改 ED/AB 物理、不改动作面、不改奖励面、不改安全层 ⇒ 两侧物理同源。

- **首轮踩坑（两个探针缺陷，均已修并加守卫）**：① 探针断言写成 `got is None or ...` ⇒ **下发失败反而放行**（ADR-077「配置声明 ≠ 运行时生效」的同族变体）；② 阈值是在 `_step_decomposed_fleet`（**step 内**）下发给 ctrl 的，构造期断言恒为 None ⇒ 断言必须放在第一次 step 之后。已改为严格相等 + 拆成 env 侧 / step 后 ctrl 侧两层，守卫 `test_adr082_percol_ab_threshold.py` 锁死。

- **首轮"无效"的真因 = 干预点饱和（不是机制失效）**：n_k 被 `ed_notch_cap=0.75` 顶住 ⇒ **任何 ≤0.72 的阈值与默认 0.5 判定完全等价** ⇒ base/bias_b/c/d/e 五个变体 trajectory.npz **md5 逐位相同**。§19.34「逐列阈值对 AB 施加量有完全控制权」**作废**（该表述仅在后列侧、且需阈值越过饱和值时成立）。⇒ **纪律：选干预点前必须先量被干预标量的真实分布**（`calibrate_notch_level.py` 提供此能力）。

- **【⚠️ §19.48 幅度降级，2026-11-21】** 本条的数字**幅度**（peak −21.7% / viol −26%）**不得再作为结论引用**（同机同码仅 1 ULP 扰动即产生 −14.9% 峰值漂移 ⇒ 幅度与浮点噪声同量级）；**机制结论与结构事实不受影响**（`foll=0.90` 使后列少请求、AB 分配 lead_share 0.2863→0.3690 逼近规则基线 0.39、逐列 peak 首次均衡 [1138.1, 1157.4, 1130.3]、band 不降、追尾 0）⇒ 只能表述为**"`foll=0.90` 与 base 有可区分的差异，方向为峰值/超限下降且逐列承压结构被消除"**。
- **越过饱和后机制有效（同环境相对比较，ep6 ckpt）**：`foll=0.90` ⇒ peak 1478.85→**1157.39（−21.7%）**、viol 5143→**3814（−26%）**、band 0.9067 不降、追尾 0、逐列 peak 首次均衡 [1138.1, 1157.4, 1130.3]、AB 分配 lead_share 0.2863→0.3690（逼近规则基线 0.39）。**重复性验证**：同参数独立重跑 md5 逐位相同。**"领航早请求"已证伪**（lead=0.05 ⇒ viol +51%、gap_err p0 +254%）⇒ 机制语义定稿 = **后列少请求、领航不动**。

- **❌ 否决理由（决定性负向结果）**：**跨 ckpt 泛化失败，收益反号**。同一 `foll=0.90` 在 ep2 上 peak **+6.5%** / viol **+196%**，ep4 上 peak **+5.4%** / viol **+48%**，仅 ep6 上 −21.7% / −26%。⇒ 原因：**ep6 的「中列独高 + 尾列承压」是训练漂移到第 6 集才出现的形态，ep2/ep4 尚未出现**（ep2/ep4 的 base peak 仅 1170 上下，本无可降之峰）；用一个针对 ep6 形态的机制去动 ep2/ep4 只会制造新的相位差与冲击。**⇒ 该机制是 ep6 的事后诊断/回退手段，不是可从 ep1 引入的训练期机制。**

- **证据边界**：全部读数为**零机时整程评估**（既有 ckpt + 确定性快评），属 OOD 对照 ⇒ 只作方向筛选，**不作峰值/安全判据、不作论文口径**；跨环境绝对阈值不可引用（§19.34 §B 纪律），本 ADR 的一切对比均为**同环境内 base vs 变体**。

- **对第 11 投的影响（方向候选，**待 owner 拍板**，本 ADR 不自行改方向**）**：既然「中列 AB 分配漂移」只在 ep6 才出现、训练早期不存在 ⇒ 正确对策**不是**引入全程生效的分配偏置，而是**在训练中检测到该形态漂移时及时止损 / 回退到 ep4 形态**（ep4 peak 1168.79 / viol 2649 / band 0.9061 均优于 ep6，且 ep4 是 §19.33 快评 PASS 集）。⇒ 第 11 投若还要做，其机制应指向「**抑制 ep6 式的动作面漂移**」而非「重排 AB 分配」。**【2026-11-21 补充，见诊断 §19.41】该候选的实现前提已被明确化：候选的"读现有训练期标量 → 设阈值 → 止损"版实现被正面否证**（W4 ep1–ep7：破线代价型四指标与评估态 peak 的秩相关**全部为负**，训练期 peak 项 −0.679、coupler_over −0.536、violations −0.464、overspeed −0.393 ⇒ **方向是反的**；唯一同向的奖励分量 `gap_eff`（+0.571）虽把破线集 ep6 排进前 2，但排序混着评估态正常的 ep7 与 PASS 集 ep4 ⇒ **区分度不足、不能单独止损**；ep6 训练期 viol/ab_cost/overspeed 三项全集最低却评估态 peak 最高）⇒ 候选成立的前提是三条：① 训练期新增**逐列**指标落盘；② **先证明逐列量在评估态破线集上确有信号**（需带落盘的重训窗口，须 owner 按红线 1 批复）；③ 判据多指标联合 + 后果量且落在与破线同步的一侧（不得在 ep3 上误杀）。**【同轮补充，诊断 §19.41 稳健性 + 可分性】** 留一法显示四个负相关**从不变号**（非离群点驱动），但 bootstrap CI 随重采样设置漂移 ⇒ **n=7 下不得主张任何显著性**；且唯一同向的 `gap_eff` 存在**排序矛盾**——ep7 的 gap_eff（163375）**高于** ep6（158666），而 ep7 的评估 peak（1185.81）**低于** ep6（1478.85）⇒ **任何单阈值都无法把破线集 ep6 与评估态正常的 ep7 分开**（是排序矛盾，不是精度问题）⇒ **在线止损版候选在现有落盘上不可实现**：既无正向后验，也无可用的后果代理（训练期 peak/viol 是全局量，与评估态逐列超限不是一回事）⇒ **候选成立条件收敛为**：① 训练期新增逐列落盘；② **先证明逐列量在评估态破线集上有信号、且能区分 ep6 与 ep7**（需带落盘的重训窗口，须 owner 按红线 1 批复）；③ 判据以后果量为主、形态量为辅（§19.42：形态量跨机器会翻转）。**⇒ 副产物：ckpt 选择/早停不得用训练期标量，须用同源确定性整程快评。****【2026-11-21 修订，诊断 §19.44：前提②的评估态侧已验证 ⇒ 未知项收窄】** 零机时用既有本地官方口径 ep1–ep7 产物判定"逐列量能否把破线集 ep6 与评估态 peak 正常的 ep7 分开"（工具 `scripts/probes/analyze_percolumn_discrim.py`）：**① 前提②在评估态侧成立**——`col1_peak_kN`（中列逐列 peak）/ `col1_viol_steps`（中列逐列超限）/ `spread_col_peak_kN`（逐列 peak 极差）三者均把 ep6 排**第 1**、ep7 排第 3–4，**误杀集为空**（连 ep3 都不误杀）⇒ "逐列量无信号"被否证；**② 但增量极小**——全局基线 `GLOBAL_total_peak_kN` 同样满足全部要求（ep6 第 1 / ep7 第 3 / 误杀集空），且 `max_col_peak_kN` **恒等于**总 peak、`sum_col_viol_steps` **恒等于**总 viol（探针已显式标注别名关系，防"换个写法"当新信息）⇒ **评估态侧逐列分解相对总 peak 无可用增量**；**③ 头列 / 尾列逐列 peak 与超限完全无区分力**（ep6 分别排第 7、第 6，比 ep7 还差）⇒ 逐列判据必须绑中列或"列间离散度"，而 §19.42 已证"哪一列承压"跨机器会翻转 ⇒ **列身份不是可跨机器固化的靶子**，只有 `spread_col_peak_kN` 兼具合分性与非列身份表述；**④ 越线类逐列量区分度弱**（`col1_overspeed_car_steps` 误杀 [2,4,5]、ep6 仅排第 4）⇒ 干净的是**车钩力类**（peak / 超限步），与"车钩力是 ep6 的失效面"一致。**⇒ 前提②改写为**：**训练期**落盘的**车钩力类逐列量**须与**评估态同口径量**同向、且能区分 ep6 与 ep7（**评估态侧的可分性已证成立**，要验的是**训练期的同向性**）—— **仍然需要一次带落盘的重训窗口（须 owner 按红线 1 批复），本轮不构成否证、也不构成拍板**。守卫 `tests/test_adr083_percolumn_discrim.py`（6 项全绿）。**【2026-11-21 补充，诊断 §19.45：前提①已实现 ⇒ 通道就位】** 前提①（"训练期新增逐列指标落盘"）此前在**数据上不存在**（训练期只落盘**总** peak / 总 viol）⇒ 已实现该通道：**env 侧**新增两个 episode 计数器（`_ep_col_peak_coupler_n` / `_ep_col_coupler_viol_steps`，`__init__` + `_reset_once` 两处初始化 ⇒ 每集清零），在 `_step` 与 `_step_decomposed_fleet` 两处**复用已算出的 `interface`** 逐列累计（**零额外仿真成本**），`info` 新增 `col_peak_coupler_kN` / `col_coupler_viol_steps`；**trainer 侧**（`src/trainer/train_fleet.py`）收集为 per-episode 列表并随 `save_training_artifacts(..., col_peak_coupler=, col_violations=)` 落盘，**续训路径同步恢复**；**产物侧**`train_history_{tag}.json` 增两键（变长结构不破坏既有 schema）+ 另写独立 `train_col_coupler_{tag}.csv`（既有 CSV 列数冻结）。口径与评估侧**严格一致**（断面力 `max(abs(coupler_interface_forces()))`、超限 `count(abs(iface) > coupler_force_limit_n)`、单位 kN）⇒ 满足 §19.44"同口径"要求。守卫 `tests/test_adr083_col_observer.py`（8 项全绿，含**动态只读性检验**：额外多调一次 `coupler_interface_forces()` 后 15 步轨迹**逐位相同** ⇒ 纯观测无副作用）+ 端到端冒烟 `scripts/probes/smoke_col_dump.py`（2 集 × 60 步、3 列，链路贯通）。**⇒ 前提①已就位**：下一次带落盘的重训窗口可直接产出同向性检验所需数据；**同向性本身仍未验**（仍需窗口 + owner 按红线 1 批复四件套），**本条不构成对第 11 投方向的拍板**。 **【2026-11-21 修订，诊断 §19.47：把相关性分析对准**主指标**，靶子改变】** owner 指出"车钩力压下来之后一直在做列距"——主 claim（ADR-042 / RESEARCH_POSITIONING §1.6）是**编队指标收益**（列距保持 + 列间速度差收敛），车钩峰值只作**工程口径底线**、不作对比胜出主张；而 §19.41 的相关性分析**只对峰值做过** ⇒ 其结论不能外推到主指标。**重做结果（工具 `scripts/probes/analyze_primary_metric_correlation.py`，产出 `outputs/logs/adr083_primary_metric_corr/primary_metric_corr.json`，n=7 留一法）**：**① 代价型训练期标量在主指标上同样反向**——`gap_err_mean` ~ 评估态 gapMean = **−0.571**、`gap_min_m` ~ 评估态 gapMin = **−0.723**，均留一法稳定反号 ⇒ **在线止损在主指标口径上同样不成立**（此前只在峰值口径被否）；**② 主指标口径下最稳的稳定同向信号 = 奖励分量 `term_speed_band_sum`**⚠️ **2026-11-21 §19.52 修正**：本条原写"唯一"不准确——`term_coupler_peak_sum` 也是 LOO 稳定同向（~gapMean **+0.679** / ~gapPeak +0.464 / ~band +0.402）⇒ 改为"**最稳**的同向信号"；**§19.47 的靶子结论不变**（`speed_band_sum` 三项相关性均最强 + 已在既有落盘）。（~gapMean **+0.821** / ~gapPeak **+0.857** / ~band **+0.670**，LOO 全稳定），且它**已在既有落盘 `train_reward_terms_*.csv` 里 ⇒ 不需要任何新通道**；**③ `gap_eff_sum` 是"车钩—几何权衡"指示器、不是列距质量指示器**（~peak/viol 同向 +0.571/+0.714，却 ~列距主指标反向 −0.786/−0.670）⇒ 与 §19.41 的"gap_eff 唯一同向"印象**不可混用**（那只在峰值口径成立）；**④ ep6 在主指标上不是最差集**（ep6 gapMean 725.8 排第 4、gapPeak 1301.5 排第 3、band 0.9067 正常、零穿透；真正最差是 ep1 gapMean 983.4 / gapPeak 1899.2）⇒ **"ep6 破线 ⇒ 窗口判失败"是拿工程口径卡主指标口径的证据链**。**⇒ 候选前提的修订**：① **逐列落盘不再是止损的前置**（`speed_band_sum` 已在既有落盘；逐列通道保留为诊断通道）；② 前提②改写为"**训练期速度带奖励分量与评估态主指标同向，且能跨 seed 跨集数成立**"（评估态侧可分性已证：单阈值 `speed_band_sum` 命中主指标最差集 ep1 且**误杀集为空**；⚠️ n=7 且 ep1 属训练早期未收敛集（reward −72230）⇒ 可能只抓到"没收敛"，**跨 seed 验证是新窗口首要任务**）；③ 判据改为**以 `speed_band_sum` 为主**，且**主指标口径与工程口径分别记、分别判**，不得互相冒充。守卫 `tests/test_adr083_primary_metric.py`（7 项全绿）。 **【2026-11-21 补充，诊断 §19.45 补记：判据执行器就位】** 已实现**训练期同向性检验工具** `scripts/probes/analyze_train_col_collinearity.py`：输入 = 训练期落盘 `train_history_*.json`（含 §19.45 新增逐列键）+ 本地官方口径 ep1–ep7 评估态产物；输出 = 逐集对照表 / 训练期量×评估态量的 Spearman 秩相关 / 单阈值可分性（命中 ep6？放过 ep7？误杀集含 ep3 硬约束）/ 边界声明。守卫 `tests/test_adr083_train_col_tool.py`（6 项全绿，含**缺逐列键必须显式报错**——防止'无数据'被误读成'无相关'）。**⇒ 窗口数据到位后一条命令出判决；当前判决仍未出**（训练期逐列数据尚不存在，仍需 owner 按红线 1 批复四件套）。

- **未解释观测（已于 2026-11-21 闭环，见诊断 §19.38；结论不变；2026-11-21 二次更正机理表述）**：ep2 上施加 `foll=0.90` 后**尾列 AB 率反升**（0.3073→0.4523）、**lead_share 反降**（0.2842→0.2372），方向与 ep6 相反。**闭环后的机理**：① AB 段一律终止于 **56.0 km/h**（复算 97 段中 93.8% 命中）⇒ 阈值只管"何时进入"，退出权归释放速度门；② `p_ab_applied` 是**状态机占据率**、不是请求率；③ ep2 上尾列剩余 3 段 AB 落在**长坡度位置**上（两段 421.4 s / 487.7 s，decel 仅 0.043 / 0.036 km/h/s）⇒ 每段拖 220–488 s ⇒ 占据率反升 ⇒ 尾列承压、viol +196%；④ `lead_share` 下降是**分母效应**（领航 AB 步数 0.1847→0.1848 未变）。**【口径更正】本条目初版写作"AB 段时长由强/弱档决定，减速速率差约 10 倍"，该论断已被受控对照证伪并更正**：匹配触发车速（72–76 km/h）后强档中位 0.422 km/h/s、弱档中位 0.389 km/h/s，**仅差约 8%**；长段的真正成因是**路线坡度位置**，非档位。**⇒ 由此加固本 ADR**：0.90 是 ep6 上"尾列 AB 段恰好不落在长坡度位置"这一**特定耦合结果**的产物，跨 ckpt 不可复现 ⇒ **若日后要做成训练期机制，必须同时控制"AB 段持续时长/坡度位置"这一变量，并在每个候选 ckpt 上先标定"尾列 AB 段时长分布与 >300 s 超长段占比"。**

- **相关**：ADR-077 §三（ADR-077 教训）、ADR-081（ep6 漂移机制）、诊断 §19.33（ep6 破线归因）/ §19.34（探针设计）/ §19.35（探针判定全链）。

## ADR-083 跨机器评估读数的机制层追查——**代码同源由推断升级为实证；线程序与 JIT 目标 ISA 被实测排除；浮点放大系数改为实测待补** - 2026-11-21

- **状态**：**部分收口**（零机时零费用，全程未开云端窗口）。已确立：① 代码同源的三重旁证核验法；② 排除两个浮点候选层；③ 放大系数须实测的纪律。**未闭合**：跨机器 17.7% 差异的**具体放大层仍未定位**（剩余候选：其它浮点实现细节差异——库版本 / libm / 其它归约次序），放大系数整程实测**运行中**（计划任务 `MultiAgent_ADR083_amp`，产出 `outputs/logs/adr083_float_probe/amplification_probe.json`）。正文见 `DIAGNOSTICS_2026-11.md` §19.43。

- **动因**：诊断 §19.42 判决"差异来源 = 跨机器"，但**登记了未闭合项**——具体是求解器归约顺序 / 并行度 / BLAS 线程数 / GPU 非确定性哪一层在放大。该项不闭合，则"云端快评能否充当本地判据"永远悬空。

- **已确立 ①：代码同源从"推断"升级为"实证"**。§19.42 第一步的理由是"配置 `nincrgatecaprel.yaml` 由 `b14e2bd`（11-20 15:13）才新建 ⇒ 云端代码必含 ADR-076/077/080/081"——属**由配置创建时间反推代码**的间接推断。现找到**直接旁证**：仓库根 `.preflight_ok`（`prepare_upload.sh` 生成、随代码 rsync 上云、未入 git）记 **`commit=1bb7b02` / `preflight_ok_at=2026-11-20T18:43:29`** ⇒ 这就是**实际上云的代码 commit**；提交祖先核验确认 ADR-076（`4a96d40`）/ ADR-077（`fb005d9`）/ ADR-080+081（`dcbe214`）/ ADR-081 修正（`fef27a3`）/ 第 9 投配置（`b14e2bd`）**全在 `1bb7b02` 祖先链上**；且 `git diff --stat 1bb7b02 HEAD -- src/ configs/` **仅 `src/metadata.py`**（纯 provenance）⇒ **数值路径逐文件相同**。
  ⇒ **顺带定位了 `metadata.git_commit` 失真的具体成因**：该字段写于 `154c1b8`（11-20 05:52）时的 `metadata.py`，其 `git_commit()` 实现是"`git rev-parse HEAD` 优先、失败才读 `.git_commit`"；云端 `.git` 是部署残留 ⇒ `rev-parse` **成功但返回过期值** ⇒ 字段显示 `154c1b8` 而实际运行 `1bb7b02`（`c675e05` 21:36 已改为 `.git_commit` 优先，诊断一致）。

- **已确立 ②：两个浮点候选层被实测排除**（`scripts/probes/probe_float_order.py` / `probe_numba_isa.py`）：
  - **线程序 / BLAS 线程归约顺序**：torch 线程 **1/2/4/8/16/默认(6)** 六档下，**与评估入口同源**的策略前向输出 **md5 唯一**（`dc324208b1387f4f`），各档线程内重复亦稳定 ⇒ **线程序不是放大层**。
  - **numba JIT 目标 ISA**（本地 i5-13420H = AVX2 无 AVX512；云端 `ecs.c9i.2xlarge` = Xeon Ice Lake/Sapphire Rapids = AVX512）：`NUMBA_CPU_NAME` 强制 **generic / skylake / icelake / sapphirerapids / 默认** 五目标（每目标独立 `NUMBA_CACHE_DIR` 防缓存假阴性）编译同一车钩力内核 ⇒ **输出 md5 唯一**（`dec0a0f14dd075dd`）、逐元素 max|Δ| = 0 ⇒ **ISA 不是放大层**。
  ⇒ **纪律**：讨论"跨机器为何差 17.7%"时**不得再指向这两项**（§19.42 候选清单已相应更新）。

- **已确立 ③：机制层的正确问法是"微差要多大才够"，且必须实测**。定位到"差在哪一位"对工程结论并非必要；真正要回答的是：**1 ULP 量级微差在 31500 步闭环编组动力学里能放大成多少？** 探针 `scripts/probes/probe_amplification.py` 在观测上施加 ULP 档位扰动（`np.nextafter` 逐次推进）跑整程、量测峰值漂移曲线。**冒烟（600 步，仅脚本自检，非判据）**：0 ULP ⇒ 1113.0388 kN、**1 ULP ⇒ 1125.0012 kN（+1.075%）** ⇒ 放大极为迅速。**整程 4 档结果待补** ⇒ **在结果落盘前不得主张"浮点微差足以解释 17.7%"**。

- **未闭合（登记）**：跨机器差异的**具体放大层仍未定位**（剩余候选：numpy/torch 版本实现细节、libm 版本、其它归约次序）；**放大系数整程曲线待补**。⇒ 若日后要让云端读数充当判据，**必须先闭合此项**（否则云端快评与本地快评不可互相裁决）。

- **对既有结论的影响**：**无一条既有结论被推翻**。§19.42（差异=跨机器、形态跨机会翻转）、§19.41（训练期标量不可作止损判据、ckpt 选择须用同源整程快评）**全部不变**；本 ADR 只是把 §19.42 的代码同源段**从推断升级为实证**、并把未闭合项**缩小**（排除两项候选）。

- **相关**：诊断 §19.40 / §19.41 / §19.42 / §19.43；规则 `EXECUTION_RULES.md` §评估读数的机器口径与形态可迁移性；守卫 `tests/test_adr083_cross_machine_mechanism.py`（8 项全绿）。

- **【2026-11-21 修订，诊断 §19.48：放大系数**第一批整程结果**出 ⇒ 跨机 17.7% 差异在机制层收口，但"幅度类"结论被收窄】** 放大系数探针（`scripts/probes/probe_amplification.py`，同机同码同参同 ckpt 同入口，只在策略输入观测上施加 ULP 档位扰动、跑整程 31500 步）**已出 0/1 ULP 两档**：0 ULP ⇒ peak **1478.8515764313 kN / viol 5143 / 24953 步**（与 §19.35 的 ep6 基线**逐位一致**，零回归自证）；**1 ULP ⇒ peak 1258.9060186688 kN（−219.95 kN / −14.9%）、viol 3400（−33.9%）、24955 步**。**三条判决**：**① §19.43(4) 预写的判读规则命中**——"1 ULP → 百分之十量级"成立 ⇒ **跨机器 17.7% 差异（本地 1478.85 vs 云端 1256.72）完全落在"浮点微差 + 闭环混沌放大"的可解释范围内** ⇒ **机制层就此收口（不再定位到具体哪一位）**，但这**不等于已定位根因**（根因需两机指纹逐项比对，另一条未闭合项）。**② ⚠️ 反向冲击：幅度类相对结论被收窄**——§19.34 的 base（1478.85）与 §19.35 的 ep6 基线**逐位相同**（同一条轨迹），而 1 ULP 即 −14.9% ⇒ §19.34 的主要幅度结论（`bias_n` "−21.7%"）与已实测的浮点噪声幅度（14.9%）仅差约 1.45 倍 ⇒ **不得再主张"改进 21.7%"这一幅度强度**；同理 §19.33 的 ep4→ep6 "peak 上行 +11.0% ⇒ BREAK"在**峰值口径**上不足以自证是策略退化（**但裁决方向不受影响**——§19.47 已独立证明 ep6 在主指标上本非最差集）。**机制存在性结论不受影响**（`foll=0.90` 使后列少请求、AB 分配逼近规则基线、逐列 peak 首次均衡——结构事实不受浮点噪声影响）⇒ **"有没有作用"与"好多少"必须分开陈述**。**③ §19.47 的主指标结论面临同一种威胁，已另开探针**——§19.47 的"`term_speed_band_sum` 是主指标口径**最稳**的稳定同向信号（+0.821/+0.857/+0.670；⚠️ §19.52 修正"唯一"措辞）"**完全建立在评估态读数上**，故新建 `scripts/probes/probe_primary_metric_sensitivity.py`（与放大探针同源同口径，唯一差别是**同时产出主指标口径读数** `band_rate`/`gap_err_mean_abs_m`/`gap_err_peak_abs_m`/`gap_min_m`/追尾步数，采集口径与官方 `evaluate_decompose.py` 逐项一致），**判读规则前置写死**：主指标漂移 ≫ §19.47 信号幅度 ⇒ **§19.47 结论不可用、第 11 投止损判据须另找抗噪信号**；≪ ⇒ §19.47 结论不受威胁、可继续作靶子。守卫 `tests/test_adr083_primary_metric_sensitivity.py`（5 项全绿）；计划任务 `MultiAgent_ADR083_primarysens`（排在 followup 队列之后、同机串行）。**新增执行纪律三条**：**(a)** 凡"X 比 Y 好 N%"的结论，若 N 与"同机同码仅 1 ULP 扰动"的漂移幅度同量级 ⇒ **只能表述为"X 与 Y 有可区分的差异"，不得表述为"改善 N%"**；**(b)** 机制存在性 vs 改进强度**必须分开陈述**，报告不得混用；**(c)** 主指标口径与工程口径的漂移带**分别记、分别判**，不得互相冒充。**证据边界**：只掌握**一个非零扰动点**（10/100 ULP 待补）⇒ **不得**据此拟合"放大系数 vs ULP"函数或外推；扰动施加在**策略输入观测**上 ⇒ 度量的是输入端微差→闭环分叉→后果量漂移的**整体敏感度**，**不区分**是哪一层实现差异造成的；本节**不推翻** §19.41/§19.47 的方向性结论，但**收窄**其可主张的幅度；全程**零云端机时零费用**。**【同条补充，10 ULP 档出 + 单向扰动的设计局限】** 探针曲线截至 10 ULP：**0 ULP ⇒ 1478.85 / 1 ULP ⇒ 1258.91（−14.9%）/ 10 ULP ⇒ 1170.73 kN（−20.8%）、viol 2459（−52.2%）**，单调下降；**10 ULP 已低于云端官方读数 1256.72**，而 **1 ULP 与之仅差 2.2 kN（0.17%）** ⇒ **跨机 17.7% 差异落在 1–10 ULP 区间内**，与"1 ULP 级微差足以解释"一致。⚠️ **但探针扰动为全体元素同向朝 +inf ⇒ 单调曲线本身无法区分"混沌放大"与"系统性偏置"** ⇒ 必须跑**反向档位**：双向结果不同（非镜像）⇒ 路径依赖（混沌成立）；相同 ⇒ 单调系统性效应，**此时不得称"混沌放大"**。⇒ **已补**：主指标敏感度探针 `scripts/probes/probe_primary_metric_sensitivity.py` 支持负档位（默认 `0,1,-1`），双向条款已写进判读规则并由守卫钉住（`tests/test_adr083_primary_metric_sensitivity.py` 7 项全绿，含"负档位是必跑项"）。⚠️ **在反向档位出结果前，"混沌放大"这一措辞仍属待验证**（本条其余判决不依赖该解释，仍然成立）。

- **【2026-11-21 修订，诊断 §19.49：跨机主指标漂移带实测（零机时）⇒ §19.47 的三个相关性不是"三次验证"，而是"一次稳健验证 + 两次脆弱验证"】** 真实跨机差异**早有现成配对实测**（同一 ckpt / 同参数 / 同代码，云端机与本地机各跑一次整程确定性快评 ⇒ 零新增机时）。工具 `scripts/probes/analyze_cross_machine_band.py`（产出 `outputs/logs/adr083_primary_metric_corr/cross_machine_band.json`；本地 = §19.47 用的本地官方口径 ep1–ep7 批次，云端 = W4 窗口快评；配对 ckpt = ep2/ep4/ep6）。**逐集配对差（云端−本地）与跨机漂移带（max）**：`peak_coupler_kN` **15.0%** / `viol` **70.2%**（工程口径）；**`band_rate` 仅 0.15%** / **`gap_min_m` 仅 0.02%** / **`gap_err_mean_abs_m` 高达 53.5%** / `gap_err_peak_abs_m` 28.1%（主指标口径）。**集间秩稳定性**：`peak_coupler_kN` 与 `gap_min_m` 稳定；`viol`、`band_rate`、`gap_err_mean_abs_m`（**最好/最差完全翻转**：本地 [4,2,6] → 云端 [6,2,4]）、`gap_err_peak_abs_m` **均不稳定**。**三条判决**：**① 主指标口径内部的跨机稳健性极不均匀**（`band_rate` ±0.15% vs `gap_err_mean_abs_m` ±53.5%，差两个数量级）⇒ **"主指标"不是一块整体**；⇒ **§19.47 的三个相关性中只有 `term_speed_band_sum` ~ `band_rate`（+0.670）建立在跨机鲁棒的量上**，`~gap_err_mean_abs_m`（+0.821）与 `~gap_err_peak_abs_m`（+0.857）**建立在跨机最不稳的两个量上**。**② §19.47 的判决 (a)(b)(c) 全部不变**（它用的是**本地官方口径**，内部一致性不受跨机差异影响）⇒ 受影响的只是**搬运性**：结论**不可**连同 gapErrMean/gapPeak 的具体数值搬到另一台机器。**③ ⚠️ 第 11 投新增零成本前置动作**：第 11 投窗口在**云端**开，而 §19.47 的标定在**本地** ⇒ **本地标定只能当先验，不能当判据** ⇒ **开窗后必须先在云端机重跑 ep1–ep7 官方快评标定**（§19.47 分析器直接可复用、输入换成云端产物），**再**在云端训练窗口上验证信号；另注 `gap_err_mean_abs_m` 的集间最好/最差在跨机下**完全翻转** ⇒ **ckpt 选择必须在同一台机器上完成**（与 §19.42 纪律②同向，且这条**落在主指标口径上**，比 §19.42 的峰值口径形态翻转更强）。**与 §19.48 的分工**：§19.48 测**同机受控浮点扰动**（威胁"同一台机器上读数是否可重复"），§19.49 测**真实跨机差异**（威胁"换台机器是否可比"）⇒ **二者都必须测，不得互相替代**。守卫 `tests/test_adr083_cross_machine_band.py`（7 项全绿）。**证据边界**：**n=3 配对 ckpt** ⇒ 只作幅度量级判断，**不得主张统计显著**，**不得**拟合漂移带随"策略离常态距离"的关系；本节**不产出任何峰值/安全判据**（云端/本地读数仍不得互引）；**不推翻** §19.47 任何判决，只**收窄其可搬运范围**；全程**零新增机时零费用**。

- **【2026-11-21 修订，诊断 §19.51：主指标口径的全库横切盘点 ⇒ 当前"最好结果"在列距上是同协议最差档，第 11 投靶子建议由"压峰值"改为"保峰值 + 拉回列距"】** owner 指出"车钩力压下来之后不就在做列距吗"⇒ 分析重心由峰值移到**列距/速度带**。对全库官方整程快评做**同源筛选**（`consist_preset=10kt_1plus108` + `physics_version=c9de4f9f7903` + `max_steps=31500` + 零穿透 + 字段齐备 ⇒ **n=44**）横切重算：**① 第 9 投窗口（ep2/4/6 + `adr083_official` ep1）在列距上是全库最差档之一**——`gap_err_mean` **598–983 m**，比列距最好档（`cmp_m1_maskab` / `stage1_det` / `w4v4_full` 的 **41.8–55.6 m**）**差 11–23 倍**；**② 优势只在峰值**（1132–1257 kN，比列距最好档低 6–20%）；**③ `gap_min_m` 两者相同（≈127 m）** ⇒ 差异是**分布形态**（持续散开 vs 常态贴近），不是"被挤穿"。**④ 轨迹直证散开为真**：用本地已有官方轨迹的**真实** `gap_min_m`（不依赖 `d_safe` 参考线 ⇒ 排除"参考线漂移"伪解释），真实列距从 128.7 m 张开到 1300–1800 m（峰值 2585 m），**全程 87–94% 的步 >300 m**，且**在前 5% 就开始发散**。**⑤ 机制早被项目自己定位、但闸没开**：`train_fleet_env.py` 注释与 ADR-076 已写明 nincr 路线 AB 分配方向相反（领航 9% / 中尾 14% vs 规则基线 39% / 4–6%）⇒ **后列自己慢下来撑开净空**；ADR-076 留了四个开关，W4 配置**只开了 `ed_notch_cap: 0.75`**，另三个（`ab_chase_gap_guard` / `ab_physical_trigger` / `ed_feedforward_cap`）**从未出现在配置里 ⇒ 确定未生效**（属**配置缺失**，非 ADR-077 式死配置）。⚠️ **接线核实补正（本轮一手 grep）**：`ed_feedforward_cap`（env:326 → ctrl:1878 → use:1537）与 `ab_physical_trigger`（env:353 → ctrl:1902 → use:1649）**接线完整、开配置即可用**；但 **`ab_chase_gap_guard` 一族只把配置读进 env 属性、全仓无任何使用点** ⇒ **属死代码（未接线），即使打开也不产生行为**，第 11 投若试这一路**须先补接线**，不是加一行配置能启用的。**⚠️ 口径排除**：20kt 规则基线（1294 kN / band 1.0 / gap_err_mean 24.54 m）**编组不同源** ⇒ 列距读数**不得与 10kt 行并排**；MPC 行列距参照亦不同源（MPC KB §10.4 已记）。**⇒ 靶子建议改**：第 11 投不再以"压峰值"为主目标，而以"**峰值不劣于第 9 投窗口、同时把列距拉回早期档量级（~940 m → ~50–130 m）**"为主目标，对应机制开关 = ADR-076 那三个未开的。**⚠️ 分层统计（§19.51.3b）**：按 `observation_schema` 分层后，**列距优势与 schema 完全共变且分布零重叠**——`loco_ed_ab_base12`（n=29，绝对 ED/AB 调制）`gap_err_mean` **中位 60.8 m / 最小 41.8**；`loco_notch_incr_v1`（n=15，第 9 投整族，增量级位）**中位 651.1 / 最小 472.1**；峰值方向相反（1179.2 vs 1457.5 kN 中位）⇒ 与项目自有根因分析（nincr 不读 `v_min_adj`、不调 `ed_grade_feedforward` ⇒ 几何收敛能力丢失）同向。⚠️ **共变 ≠ 因果**（不同配置 + 不同动作空间 + 不同 ckpt，非受控对照）⇒ **不得断言"换 schema 就能拿到 42 m 列距"**。**⇒ 第 11 投有两个干预面且代价不同**：① 回 `ed_ab` schema（历史带 42–61 m 列距，但放弃增量级位通道）；② 在 `notch_incr` 内补 ADR-076 通道（保留动作空间，`ab_chase_gap_guard` 须先接线）——**两者都须干预实验证实，本节不排优劣**。**⚠️ 奖励面量化根源（§19.51.3d）**：`GAP_EFF_SCALE_M = 150.0`（**硬编码常量、非配置键**，`train_fleet_env.py:114`）⇒ `gap_eff` 奖励的零分区阈值 = `d_eff + 150 ≈ 278.7 m`，而第 9 投实际列距实测 **584–940 m**（超出 2.1–3.4 倍）⇒ **`gap_eff` 项在第 9 投全程几乎恒为 0 ⇒ 奖励面看不见"散开"**。这与项目自己的 §18 诊断（"尺度失配 150 vs 实测 584 m ⇒ 该项 96.5% 时间恒零 ⇒ 只能靠 COVER 提权硬拽，而提权正是交换来源"）**跨期双源吻合**。⇒ **第 11 投的第 ② 干预面必须包含尺度修正**（否则只开 AB 通道不动尺度，散开拉不回来）；⚠️ 但改它是**改机制**（须改代码、触发从头训、走 §0.8.2 与 ADR-070 检查），**不适用** §19.50 的"零差异继承"；且 §18 已证 COVER 提权救不了它。**⇒ 这也解释了"回 `ed_ab` schema"为何值得测**：`ed_ab` 族实际列距 42–61 m（远低于 278.7 m 阈值）⇒ 其 `gap_eff` **有梯度** ⇒ 良好列距与奖励面尺度**自洽**。**证据边界**：读代码 + 代入实测值的推导，**非干预实验** ⇒ "调到 600 m 就能拉回列距"是**待验证假设**（§18 候选 B，未做同协议 AB 实测）。**证据边界**：n=44 含多策略族 ⇒ Spearman（`peak~gapMean=+0.293` / `peak~band=−0.544` / `band~gapMean=−0.534`）**只作方向性描述、不得主张显著**；"开闸能拉回列距"目前是**待验证假设**（有 §19.13.3/§19.14.2/§19.17.3 先验支持，但**无同协议 AB 实测**），须由第 11 投干预实验证实或否证；**本节不构成对第 11 投的拍板**（方向属 owner）；**不否定第 9 投的峰值成果**（1132.4 kN 是真实物理成果），只主张它**以列距为代价换取**且该代价此前未被量化；全程**零新增机时零费用**。守卫 `tests/test_adr083_gap_primary_metric_sweep.py`（7 项全绿）。

- **【2026-11-21 修订，诊断 §19.48 四档补全（100 ULP 出）⇒ 漂移量在 1 ULP 后**不再随扰动幅度单调增大**，浮点噪声下界由 −14.9% 收紧到 −20.8%，"放大系数"措辞降级】** 探针四档已齐：**0 ULP ⇒ 1478.8515764313 kN / viol 5143 / 24953 步（与 ep6 基线逐位一致）；**1 ULP ⇒ 1258.9060186688（−14.9%）/ viol 3400（−33.9%）**；**10 ULP ⇒ 1170.7331906612（−20.8%）/ viol 2459（−52.2%）**；**100 ULP ⇒ 1188.2765763081（−19.6%）/ viol 2502（−51.3%）/ 24966 步**。⚠️ **新信息（此前只掌握两个点时不成立）**：从 1 ULP 到 10 ULP 只多漂 5.9 个百分点，**再把扰动放大 10 倍反而回到 −19.6%**（比 10 ULP 高 17.5 kN），`viol` 亦略升 ⇒ **后果量漂移在 1 ULP 处即接近量级上限、之后基本持平** ⇒ **不符合"扰动越大、后果量越被放大"的比例放大型叙事**，更符合"**任何非零微差都把闭环轨迹切到另一分支、分支间峰值差是一个离散量（本例约 290–308 kN，约 −20%）**"的分岔读法；且与 §19.34 自记的"扫描曲线锯齿、峰值归属列在中列↔尾列跳变（离散门限导致分岔）"**同源** ⇒ 机制层解释统一为"**离散门限 + 分岔**"，而非"连续放大"。**三条后果**：**① 幅度类相对结论的浮点噪声下界由 −14.9% 上调到 −20.8%** ⇒ 凡"改善 N%"且 **N ≤ 20.8%** 一律降级为"**与基准有可区分的差异**"（§19.34 的 `bias_n` −21.7% 仅高于该下界 0.9 个百分点 ⇒ 依旧不可区分，机制存在性结论不受影响）；**② "放大系数"不再作为可用措辞**（无单调放大、无稳定比例）⇒ 统一改称"**扰动—后果量漂移的敏感度曲线**"，且**不得**据此拟合函数或外推；**③ 本条不改变 §19.48 三条原判决的方向**，但把"跨机 17.7% 差异落在 1–10 ULP 区间"这一读数**加强**为"任何非零量级微差都足以把结果切到相距约 20% 的另一分支"。**证据边界**：四档**全部为单向扰动（+ULP）**、点数仅四 ⇒ **不得**拟合、不得外推、不得声称"存在放大系数"；**反向档位（−1 ULP）未出前，"分岔（路径依赖）"与"系统性偏置"仍不可区分**（判读规则已前置写死，见主指标敏感度探针）。全程**零云端机时零费用**。

- **【2026-11-21 修订，诊断 §19.53：探针 C（策略前向的 CPU ISA 路径）出结果 ⇒ 跨机差异的根因候选从四条收窄到一条"MKL 走哪条 ISA 路径"，且已实测它产生 1 ULP 级动作差】** 探针 `scripts/probes/probe_torch_isa_path.py`（同机、同 ckpt、同一次策略前向，只改 ISA 派发开关 `ATEN_CPU_CAPABILITY` / `DNNL_CPU_CAPABILITY` / `MKL_*`）**成功 9 / 10 档**（`aten_avx512` 子进程 rc=-4，本机无 AVX512 硬件）：**ATen（default / AVX2 / SSE4.1）与 DNNL（AVX2 / SSE4.1 / AVX512）六档的动作 md5 全部逐位相同**（`dc324208b1387f4f`），**MKL 强制 AVX2 亦逐位相同**，**唯独 MKL 强制 SSE4.2 一档不同**（`56bb457aab560bbc`，`max_abs_diff = 5.960464477539063e-08` = **float32 的 1 eps ⇒ 严格意义上的 1 ULP**，动作第三位 `-0.838377058506012` → `-0.8383769989013672`）⇒ ① **策略前向确实对 CPU ISA 路径敏感（`isa_sensitive = true`），但敏感点唯一且是"降级"而非"升级"** ⇒ 该策略网络走 **MKL GEMM 路径**，MKL 的 ISA 派发会改变归约次序 ⇒ **归约次序存在一条此前未排除的实现层来源**（与 §19.43 排除的"线程数导致的归约次序"不矛盾）；② **与 §19.48 量级接上**：探针 C 的动作差是 **1 eps**，§19.48 实测"策略输入 1 ULP 扰动 ⇒ 整程峰值漂移 −14.9%"⇒ 一条**完整机制链**成立：**跨机 CPU ISA / MKL 派发差异 ⇒ 策略前向 1 ULP 级动作差 ⇒ 闭环轨迹分岔 ⇒ 整程峰值漂移约 −15% ⇒ 观测到的跨机 17.7% 差异**（⚠️ 链条末环尚未在真实跨机上验证）；③ **闭合只剩一个零机时成本的动作：在云端机上跑一次同一探针** ⇒ 判读**前置写死**：云端 default 档 md5 **若 = `56bb457aab560bbc`** ⇒ **根因即定位到"MKL ISA 派发"这一具体机制**（从"可被解释"升级为"已定位"）；**若仍 = `dc324208b1387f4f`** ⇒ ISA 不是根因，候选须再向下收窄，**不得**回头宣称已定位 ⇒ **该动作在第 11 投开窗后于云端实例内执行即可（评估级、秒级、零额外训练与费用），优先级高于任何训练动作**。**证据边界**：9 成功档 / 1 崩溃档；差异样本 = 1 个动作向量（3 维中 1 维差 1 ULP）⇒ 可主张"存在 1 ULP 级差异"，**不可**主张幅度分布、不可拟合"ISA 档位→幅度"关系；**本机无 AVX512 硬件** ⇒ AVX512 档只说明"回退后与谁相同"，不能替代云端实测；"敏感点唯一"是**本机（AVX2）+ 本 ckpt + 本网络形状**下的结论，**不得外推**；本节**不产出任何峰值/安全判据**、**不推翻** §19.43 的两项排除（它定位的是第三条路径）、**不推翻** §19.41/§19.47 的方向性结论；全程**零云端机时零费用**。守卫 `tests/test_adr083_torch_isa_path_probe.py`。

- **【2026-11-26 修订，诊断 §19.91：m0 规则行编组误标更正 ⇒ "20kt 规则基线编组不同源不得并排"排除撤回，D-Rule 10kt 同源对照行恢复资格】** 本条目 §19.51 修订块内的"⚠️ 口径排除：20kt 规则基线（1294 kN / band 1.0 / gap_err_mean 24.54 m）编组不同源 ⇒ 列距读数不得与 10kt 行并排"，经 owner 两次质疑（"已经有了""不可能没数据"）追查后**确认建立在一个 metadata 缺陷上**：`evaluate_decompose.run_consist()` 的回退值硬编码 `20kt_1plus108_1plus108`（ADR-035 残留），而 `--experiment` 路径下 `make_env` 实际用 YAML `env_cfg.consist_preset`（`_probe_rule_untuned_vmax75.yaml` 明写 `10kt_1plus108`）构造 env ⇒ **11-13 批 m0 规则行（`w3_untuned_vmax75` / `w3_m0_vmax75` / `cmp_m0_retry` / `v19_rel58/62/stag30` 等）实际跑 10kt、metadata 误标 20kt**——ADR-077"配置声明≠运行时生效"的镜像案例（那次配置写了没生效，这次运行时对了、metadata 写错）。**裁决证据**：同码权威重跑 `m0_10kt_full_20261126`（显式 `--consist-preset 10kt_1plus108`，metadata 标签正确）四指标与 `w3_untuned` **逐位一致**（gap_err 24.54/174.9 m、peak 1294.2 kN、viol 22152、band 1.0）⇒ 反向证实误标。**处置**：① 上述排除**撤回**，24.54 m 行恢复同编组对照资格；② `run_consist` 已修（优先级 CLI > --experiment YAML env_cfg > 回退 + WARN），契约测试 `tests/test_physics_governance.py` 7/7 过；③ **但 24.5 vs RL 25.44/26.88 的对比仍是单集读数，按规则第 12 条不得过门**，须走 ADR-088 多集判决器定性"真劣/噪声带内"。**引用纪律**：引用 w3 系行编组口径时以本修订 + §19.91 为准，不得再引"20kt 不同源"旧排除。全文 → 诊断 §19.91。

## ADR-084 第 11 投方向：干预面②为主线，③第二阶段，①对照/回退 - 2026-11-21

- **【2026-11-21 决策，ADR-084：第 11 投方向 = 干预面②为主线（`notch_incr` 内接入规则物理触发 AB 兜底）+ 干预面③ 按文献正确做法作为第二阶段 + 干预面① 仅作对照/回退；红线 1 四件套按 owner 批复执行（双窗口干预实验）】** **决策来源**：owner 2026-11-21 明确"方向看不懂、不要 owner 排版；agent 若不清楚就查文献" ⇒ **本条方向由 agent 依「项目内部根因 + 一手文献」作出，owner 已批复四件套**。
  **① 主线 = 干预面②**（配置草案 `configs/experiments/formation_ed_ab_3train_1plus108_nincrgatecaprel_colgap.yaml`，`env_cfg` 差异面恰 2 键：`ab_physical_trigger: true` + `ab_physical_avail_threshold: 0.99`；`ed_notch_cap` 逐字继承 0.75 ⇒ 差异面只落在 AB 通道上）。**依据**：(a) **项目根因直接对应**——§19.51.4 已定位 nincr 路线 AB 分配方向相反（领航 9% / 中尾 14% vs 规则基线 39% / 4–6%）⇒ 减速义务落到后列 ⇒ 后列自己慢下来撑开净空；`ab_physical_trigger` 把规则基线的**物理触发兜底**接入 nincr（只做加法，不绕开 222 s 充风门 / 低速强制缓解 / 车钩 veto），**是三个干预面中唯一直接作用于该根因的开关**；(b) **外部一手对标**——虚拟编组主流混合架构即"**规则算约束、RL 在约束内决策**"（西南交大 SAC 协同制动：以安全制动模型生成的**安全限制速度作为奖励约束项**；Expert-Prior RL：用专家策略先验正则化 RL）；本项目本身已有同构先验（BC 教师 = 级位跟踪规则基线）⇒ **干预面②不是自创结构，而是与文献主流结构一致**；(c) **代价最小**：纯配置、**不改动作面、不改物理、不改奖励面** ⇒ 两侧物理同源、不弃第 7–9 投的机制积累。
  **② 干预面②内部取舍**：`ed_feedforward_cap` **降级为受控对比项**（源码注释实测"陡坡前馈反解 = 1.0（饱和）⇒ 封顶无效"⇒ 系数 ≥1 时对 nincr 的 ED 无约束；系数 <1 时退化为常数上限，而 `ed_notch_cap: 0.75` 第 9 投已开且列距仍差）⇒ **主线只开 `ab_physical_trigger`**。
  **③ 第二阶段 = 干预面③，且实现方式按文献改写（不再"放大尺度常数"）**：§19.51.3d 记录的 `GAP_EFF_SCALE_M = 150.0` 硬编码 ⇒ `gap_eff` 零分区阈值 ≈ 278.7 m，而第 9 投实测列距 584–940 m ⇒ **`gap_eff` 全程恒零**。⚠️ **一手文献（C-LIT-15，PM-MASAC 全文，Hu2026 *Electronics* 15(9):1823）明确指出这类情形是要避免的 "misleading or ineffective reward signals"，并给出正确改法：间距奖励按 `d_target` 归一化 + 有界映射 + 越界置零** ⇒ **第 11 投不得按"把 150 改成 600"实施**；若进入第二阶段，正确改法是**按 `d_target` 归一化的有界项**（改代码 ⇒ 从头训 ⇒ 走 §0.8.2 与 ADR-070），**且必须与主线分窗口**，不得混窗（否则读不出因果）。
  **④ 干预面①（回 `loco_ed_ab_base12` schema）仅作对照/回退**：它要放弃第 7–9 投的机制积累，且其"42–61 m 列距能否在现版本代码下复现"**尚待 §19.51.3c 复跑结论** ⇒ **在复跑结果出来前不作主线**。
  **⑤ 窗口设计（双窗口，同机串行）**：**窗口 A** = 干预面②（开闸）；**窗口 B** = 同机同协议**不开闸**对照。⚠️ 对照侧**必须**在同一台云端机、同一窗口协议内新训（§19.49：`gap_err_mean_abs_m` 跨机漂移 ±53.5%、集间最好/最差在跨机下完全翻转 ⇒ 拿第 9 投窗口的旧读数当对照**不可比**）。
  **⑥ 判据（前置写死，二者须同时成立）**：`gap_err_mean` 拉回 **~50–130 m 量级**（第 9 投 = 598–983 m）**且** 峰值**不劣于 1257 kN 量级**、`band_rate` 不降、零穿透 ⇒ 只满足其一 ⇒ 该干预面被证伪。
  **⑦ 红线 1 四件套（owner 2026-11-21 批复）**：规格 `ecs.c9i.2xlarge`（8 vCPU / 16 GB，与第 9 投同规格）、单价约 **1.52 元·小时**、预算 **≤8.6 元**、预计墙钟 **≤5.6 h**（双窗口；单窗口 1.572 h 训练 + 逐 2 集确定性快评约 1.2 h）。
  **⑧ 开窗前必做（顺序不可跳）**：等 §19.54 队列两条前置结果（**主指标敏感度探针** = §19.47 靶子是否在量噪声；**`ed_ab` 复跑** = 干预面①是否可用）⇒ §0.8.2 六问填表 ⇒ **同序列注册 closer 双活 + `Triggers.Count>=1` 回查 + `verify_closer_settings.ps1` 属性读回 + 心跳 rc=0**（铁律 12：注册与开机是同一动作序列，closer 不在位不得开机）⇒ 云端重标定 + **云端探针 C（`run_cloud_isa_probe.sh`，秒级，根因闭合）** ⇒ 才可开机。
  **证据边界**：本条为**方向层决策**，依据为项目内部诊断 + 一手文献（均已入 `CLAIM_LEDGER` C-LIT-14/15/16 与 `REFERENCE_INDEX`）；**干预面②能否真正拉回列距仍属待验证假设**，须由本窗口的干预实验证实或否证；本条**不产出任何峰值/安全判据**，**不构成论文口径数值**。

- **【2026-11-21 修订，ADR-084 方向修订：干预面② `ab_physical_trigger` 被证伪（REVERSED）⇒ 新主线 = 干预面③（奖励面尺度可配 + 权重标定）；干预面①降为带代价备选】** **证据**（同机同协议 ep2 配对，阈值前置写死）：A（开闸）`gap_err_mean_abs_m` **2400.3 m** vs B（同机对照，不开闸）**735.9 m** ⇒ **+226% 显著更差**；峰值 1395.1 vs 1351.7（+3.2%）；车钩超限步 14002 vs 3247（×4.3）；A 侧 `mean_ed` 0.531、末速 40.8 km/h。**机制**：`ab_physical_trigger` 语义为"ED 物理不足 ⇒ 保持 AB"且**不区分列** ⇒ 后列 ED 可用性更低 ⇒ 后列多刹车 ⇒ 净空被撑大 ⇒ **与项目根因链（领航承担减速 ⇒ 几何收敛）方向相反**。⇒ **可复用判据（写死）**：**兜底类开关必须先问"它是否区分列"——不区分列的兜底会放大几何发散**。**新主线（干预面③）**：把 `GAP_EFF_SCALE_M`（原 150.0 硬编码）改为**可配置键 `gap_eff_scale_m`（默认仍 150 ⇒ 零回归）**，量纲分析（同源 48 条）定**可行尺度 [900, 1200] m**（工作区间 584–940 m 在 s=150 时 0% 有梯度、s ≥ 740 时 100%；已达标样本 gap<d_eff 不受影响）⇒ 正对准"该惩罚的被惩罚、不动已经好的"；⚠️ **尺度与权重须同批标定**（否则从"看不见散开"变成"只看散开"），且改奖励面 ⇒ **改机制 ⇒ 从头训**（ADR-070 适用、§0.8.2 六问重答）。**顺带三条更正**：① **"gap_eff 全程恒零"表述不准确**（§19.51.3d）——评估态整程下几乎恒零（**中后期散开段无分辨力**），但训练期**早期**非零（占 total 8%–37%）⇒ 干预面③ 的前提成立；② **训练/评估列距落差不是口径差异**——探针（同 ckpt/同配置/同确定性动作，唯一变量 `eval_mode`）显示 **A/B 逐位相同（359.58 m）**、`eval_mode` 贡献 **0.0 m** ⇒ 落差是**同轨迹时间演化**（前 4000 步 ≈360 m → 整程 725.8 m、峰值 9561 m），独立印证 §19.51.3；③ **Hu2026 的 `d_target` 归一化公式在本工况不可照抄**（对散开样本恒零，只奖励已达标样本）⇒ 可迁移的是"有界归一 + 权重占比 + 阶段调度"的方法论，**尺度须按实测重标**。**干预面①**（回 `ed_ab` schema）保留为**带明确代价的备选**（同机复跑列距 25.24 m 仍成立，但超限步 ×7.3）。**红线 1 四件套批复仍在有效期**（`ecs.c9i.2xlarge` / 1.52 元·小时 / ≤8.6 元 / ≤5.6 h），本轮两窗口实耗 ≈3.6 元。**证据边界**：A/B 配对只覆盖 **ep2 一个集**（A 因破线止于 ep2、B 因预算压到 2 集）⇒ 结论方向明确（+226% 远超一切噪声带）但**集数少**；**不得**据此对其他干预面下结论；所有读数**不得**直接当论文口径（红线 5）。

## ADR-085 第 11 投判决：干预面②被证伪，主线转③ - 2026-11-21

- **【2026-11-21 执行结果，ADR-085：第 11 投实测判决 = 干预面②被证伪（效果与目标相反）⇒ 干预面②关闭、主线转干预面③（奖励面间距项尺度 150 → 600 m，纯配置），第 12 投待开窗】** **判决依据（同一台云端机器、同参数、同代码、同物理、同编组、同评估协议的 A/B 配对；阈值在数据到手前已写死进判决器）**：干预侧（开 `ab_physical_trigger`）列距均值 **2400.3 m** vs 同机对照（不开闸）**735.9 m** ⇒ **+226%，远超一切噪声带 ⇒ 判决 REVERSED（不是"没效果"，是"效果与目标相反"）**；车钩超限步 14002 vs 3247（×4.3）；峰值 1395.1 vs 1351.7 kN（+3.2%，落在 2% 容差外但不显著）；干预侧牵引深度 0.531（比纯规则路线 0.769 还浅）、末速 40.8 km/h。**机制（因果已闭合）**：`ab_physical_trigger` 的语义是"牵引力物理不足 ⇒ 保持空气制动"，**它不指定哪一列** ⇒ 后列牵引力可用性更低 ⇒ 后列刹得更多 ⇒ 净空被撑大；牵引深度被压浅 ⇒ 全编队走不动 ⇒ 越走越散。⇒ **可复用判据（写死）**：**兜底类开关必须先问"它是否区分列"——不区分列的兜底会把减速义务摊到后列，放大而不是收敛编队间距**；同时**开关清单必须三栏记：接线完整 / 机制有效 / 已验证，后两栏不能由第一栏推出**。**主线（干预面③）的最终形态（经整程同机标定，§19.68）= 两段式，本窗口只做第一段**：第一段"有界归一、尺度 `gap_eff_scale_m: 600`"（**纯配置、零代码**；量级与 `coupler_peak` 同档、不喧宾夺主；非零步占比 56.3%；**已达标样本（间距 < 141 m）完全不受影响**）；第二段"严重散开的无上界惩罚"**需新增奖励项 ⇒ 改代码 ⇒ 必须分批、不与第一段混做**。⚠️ **改法的一处诚实修正**：文献（Hu2026 PM-MASAC）的 `d_target` 归一化公式**在本工况不可照抄**（本项目误差相对参考线是数倍级 ⇒ 对"正在散开"的样本恒为零，只奖励已达标样本）⇒ **可迁移的是"有界归一 + 权重占比 + 阶段调度"的方法论，尺度必须按本项目实测散开量级重新标定**（量纲分析给可行区间 [900, 1200] m）。**干预面①（回 `ed_ab` 观测方案）降级为"带明确代价的备选"**（同机复跑列距 25.24 m 仍成立，但车钩超限步 19384 = 对照的 7.3 倍 ⇒ 属"用超限换几何"，若走此路判据必须加超限步上限）。**第 12 投的窗口设计与判据（前置写死）**：干预侧（尺度 600，其余逐字继承第 9 投）vs **同机同协议**对照侧（缺省 150）⇒ 读数对；**判据 = 列距均值 ≤130 m 且 峰值不劣（容差 2%）且 车钩超限步不暴涨（≤5143），三者须同时成立**（最后一条来自干预面①的教训，防止"用超限换几何"被判成功）。**开窗前置**：改奖励面 = 改机制 ⇒ 从头训 ⇒ **ADR-070 适用、§0.8.2 六问须重答** + closer 双活与 billing_guard 重新注册（铁律 12：注册与开机是同一动作序列）+ **红线 1 四件套须重新批复**（窗口边界已过；本轮实耗 ≈3.6 元，原批复 ≤8.6 元）。**证据边界**：A/B 只配对了 ep2 一个集（干预侧因破线止于 ep2、对照侧因预算压到 2 集）⇒ **方向明确但集数少**；**不得**据此对另两个干预面下结论；**本条不产出任何峰值/安全判据**，读数不得直接当论文口径（红线 5）。**成本**：两窗口实耗 ≈3.6 元（批复 ≤8.6 元）；实例已停机并复核 `Status=Stopped / StoppedMode=StopCharging`；收账任务全部注销，无残留计费。

## ADR-086 干预面③第二段实现完成，第 12 投改两段同窗 - 2026-11-21

- **【2026-11-21 修订，ADR-086：干预面③ 第二段（严重散开的无上界惩罚）实现完成 ⇒ 第 12 投改为「两段同窗」；owner 决定"两段都做完再开一个窗口"】** **第二段设计**：新增奖励项 `gap_spread`（默认权重 0 ⇒ **逐位零回归**），形状 = `-w·(gap − 阈值)/阈值`，**线性、不封顶**；阈值 `gap_spread_threshold_m` 显式优先、留空则**自动取「第一段覆盖边界」= `d_eff + gap_eff_scale_m`** ⇒ **两段无缝衔接**（742 m 处第一段刚归零、第二段刚好起罚）。**⚠️ 一处设计修正（标定实测推翻初版）**：初版按「与 `gap_danger` 对称」写成平方，实测在最坏样本（间距 7154 m）处单对罚 **74.9** ⇒ 远超其它项单步量级（speed_band 3.47 / coupler_peak 1.75）⇒ **喧宾夺主** ⇒ **改为线性**（同点 8.66×W，量级合适且仍不封顶）。⇒ **可复用判据（写死）：形状按"被罚量的性质"选，不按"对称性"选**——危险项罚「穿透」（罕见须重罚 ⇒ 平方）、本项罚「散开」（连续量应平滑 ⇒ 线性）。**权重标定**（同源 48 条读数，脚本 `scripts/probes/calibrate_w12_two_stage.py`）：可选 W ∈ [0.1, 0.3, 0.5]，**不喧宾夺主上限 = 2×speed_band 单步 = 6.93** ⇒ **取 0.5**（单对最大罚 4.32、与其它项同档）；**已达标段（间距 < d_eff ≈ 141.6 m）第二段均值恒为 0** ⇒ 两段都**不动已经好的样本**。**运行时自证（ADR-077 纪律）**：默认路径与显式关闭**逐位相同**（零回归）；阈值降到 180 m（短窗内真实可达）⇒ **触发 699/1200 步**（非死代码）；默认阈值（742 m）下短窗**触发 0 次**（阈值语义正确）——三条同时成立才说明实现可信。**归因保障**：奖励分量落盘新增 `gap_spread` 列 ⇒ **两段同窗失败时可判断是哪一段在起作用**。**第 12 投最终形态**：干预侧 `env_cfg` 差异面 = **恰 2 键**（`gap_eff_scale_m: 600.0` + `gap_spread_w: 0.5`）；对照侧 **零差异**（两键都缺省 ⇒ 全默认 ⇒ 逐位不变）。**⚠️ 两段同窗的已知代价**：失败时无法直接区分是哪一段导致 ⇒ 归因靠分量落盘；若失败，**下一步是分别开**（不是继续调参）。**证据边界**：本条为**奖励面形状设计与量纲标定 + 短窗运行时自证** ⇒ **不产出任何峰值/安全判据**，也**不能**推出"两段合起来能拉回列距"（那只能由云端 A/B 窗口回答）；全程**零云端机时零费用**。

- **【2026-11-21 20:25，红线 1 四件套批复（owner "继续"）：第 12 投开窗授权】** **批复内容**：规格 `ecs.c9i.2xlarge`（8 vCPU / 16 GB，**复用既有实例** `i-f8zcp6vvis4rnztw0p9y`，免新建、免装环境）、单价约 **1.52 元·小时**、**预估总价 ≤3.4 元**、**预计墙钟 ≤2.2 h**（双窗口各 4 集 + 每 2 集一次整程确定性快评，31500 步；按实测墙钟：训练 4 集 ≈0.4 h + 2 次快评 ≈0.7 h ⇒ 单窗口 ≈1.1 h）。⚠️ **额度核对**：owner 2026-11-21 上一轮批复 **≤8.6 元 / ≤5.6 h**，第 11 投实耗 **3.6 元** ⇒ 剩余 **5.0 元** ⇒ 本投 3.4 元**落在批复额度内**，且**规格与单价均未变** ⇒ 属同一批复范围内的续投，**无需新的额度申请**。**窗口内容**：干预侧 `configs/experiments/formation_ed_ab_3train_1plus108_nincrgatecaprel_gapscale600.yaml`（`env_cfg` 差异面 **恰 2 键**：`gap_eff_scale_m: 600.0` + `gap_spread_w: 0.5`）vs 同机同协议对照侧 `..._gapscale600_ctrl.yaml`（**零差异**，两键都缺省 ⇒ 全默认 ⇒ 逐位不变）。**判据（前置写死，数据到手后不得改）**：列距均值 ≤130 m **且** 峰值不劣（容差 2%）**且** 车钩超限步 ≤5143 ⇒ **三者须同时成立**（由 `scripts/probes/judge_window_ab.py` 判决）。⚠️ **两段同窗的已知代价**：失败时分不清是哪一段导致 ⇒ 归因靠训练期奖励分量落盘（`gap_eff` / `gap_spread` 两列，通道在位且有守卫锁死）；若失败，**下一步是分别开**（不是继续调参）。**开窗前置（全部已在开窗前完成并留痕）**：§0.8.2 六问逐条留痕（票据 `docs/reports/adr085_window12_checklist.md`）+ 零机时前提验证 `PRECONDITION_HOLDS` + 运行时自证（零回归逐位相同 / 非死代码 / 阈值语义正确）+ 死配置守卫（干预侧 46 项 / 对照侧 44 项全生效）+ 上云预检 PASS（FAIL=0）+ 守卫 16 项与相关回归 114 项全绿。**证据边界**：本条为**开窗授权与执行记录**，不含任何物理量结论；窗口产出的一切读数**不得**直接当论文口径（红线 5：须同 ckpt 同 seed 复跑 20 集、peak 逐位相同）。

## ADR-087 第 12 投终局判决：UNSTABLE_DIRECTION，干预面③关闭 - 2026-11-22

- **【2026-11-22 00:20，ADR-087：第 12 投终局判决 = `UNSTABLE_DIRECTION` ⇒ 干预面③ 关闭（不是"被证伪"，是"读数不稳定且工程口径为负"）；同时确立一条优先级更高的结论：同协议集间波动带（评估态列距 54.3%、超限 152%）**大于**干预效应 ⇒ 单集快评不可靠，下一投的过门判据必须改为多集】** **终局读数**（同机同协议，两对配对 {ep2, ep4}；A = 干预侧 `gap_eff_scale_m: 600` + `gap_spread_w: 0.5`，B = 对照侧两键全缺省）：ep2 列距 A 789.72 vs B 633.00（**+24.8%，更差**）、超限 1849 vs 2260（−18.2% 更好）、峰值 1165.6 vs 1179.2；ep4 列距 A **619.37** vs B 940.35（**−34.1%，更好**）、峰值 A **1343.09** vs B 1132.40（**+18.6%**）、超限 A **4492** vs B 789（**×5.7**）。⇒ **逐集方向完全相反 ⇒ 判决器（已按 §19.74 补记加逐集方向稳定性检查）判 `UNSTABLE_DIRECTION`**；⚠️ **中位数会给出 −10.4%（看似干预有效）—— 这正是被稳定性检查拦下的"把反号压成一个确定结论"的陷阱**。
**归因（训练期分量落盘，ADR-086 的归因保障首次派上用场）**：`gap_eff` ≈ 对照侧 × **21.9** ⇒ **第一段确实生效**（奖励面真的看得见散开）⇒ 干预不是空操作；`gap_spread`（第二段）**全程 0**（训练态列距未达 742 m 阈值）⇒ **第二段未参与** ⇒ 列距方向可归因于第一段。
**⇒ 对干预面③ 的处置**：**关闭**。理由三条：① 两对读数方向相反、效应量与噪声带同阶 ⇒ **既不能判"成立"也不能判"被证伪"**，只能判"读数不稳定"；② **即使只看工程口径的峰值与超限**，干预面③ 在 ep4 上也是**负面**的（峰值 1132→1343 kN 逼近 1500 安全线、超限 789→4492）；③ 干预面①（回 `ed_ab` 观测方案）同机复跑列距 25.24 m 仍成立（**唯一已知能拿到小列距的路径**），代价是超限步 ×7.3（须写进判据）⇒ 干预面①**相对更值得下一投**，但**不得**在波动带问题解决前就开。
**⚠️ 更高优先级的结论（ADR-087 的真正价值）**：用第 9 投族（零差异基线）既有产物量化"同协议集间波动带" ⇒ **评估态列距 54.3%**（ep2 633.0 / ep4 940.4 / ep6 598.7）、**评估态超限 152%**（2260 / 789 / 4219）、**训练态列距 25.8%**（ep1–ep7：499.5–634.6）⇒ **集间带大于干预效应（24.8% / 34.1%）** ⇒ **单集快评读数不能当判据** ⇒ 直接冲击项目里多个既有单集机制（§19.47 止损靶子判读、§19.41 训练期标量止损候选、ADR-070 逐 2 集快评防塌缩、历次"某集四判据全过即通过"）⇒ **下一投之前必须先做零机时功课**：① 判据比值补一个分母（`drift/signal` 只覆盖浮点噪声、**未覆盖集间波动**）；② 回查 §19.47 三个相关性扣除集间波动后是否仍显著；③ **过门判据改为多集**（连续 2 集或集间中位数）。⇒ **正面支持**：训练态比评估态稳定得多（25.8% vs 54.3%）⇒ §19.47 用**训练期**量作止损靶子的方向是对的。
**证据边界**：终局读数为**同机同协议两对配对**⇒ "不稳定"是事实，但**幅度**受"仅两对"限制；集间带基于评估态仅 3 集 ⇒ 极差带是**量级估计**（点少偏大）；**不产出任何峰值/安全判据**；所有读数**不得**直接当论文口径（红线 5）。**成本**：第 12 投两窗口 + 两次补跑实测 ≈ **7 元**（批复 ≤8.6 元）；实例已停机并复核 `Stopped + StopCharging`。

## ADR-088 集间波动带成为判据的第三个基准；§19.47 三个相关性收窄为一条；过门判据改为多集 - 2026-11-22

- **状态**：**已生效**（零机时零费用，全程未开云端窗口）。三项前置功课（ADR-087 遗留）全部做完。**未产生任何新的峰值/安全判据，未改动任何物理或训练代码。**

- **动因**：第 12 投终局判决（ADR-087）暴露的不只是"干预面③ 失败"，而是一个更基础的问题：**同协议、同配置、只换集号的读数本身就会大幅摆动**（评估态列距极差带：云端口径 54.3%、本地官方口径 n=7 为 78.5%；评估态超限步 152%；训练态列距 25.8%），而第 12 投的干预效应只有 +24.8% / −34.1% ⇒ **效应量与噪声带同阶且方向随机** ⇒ **单集快评读数不能当判据**。同时 §19.58 的 `drift/signal` 比值只覆盖了浮点噪声，**没有覆盖集间波动** ⇒ 判据体系缺一个分母。

- **决策一：判据体系补上第三个基准 —— 同协议集间波动带。** 三个基准全部落在"评估态指标的相对 %"上、同一量纲可比（诊断 §19.78(1)）：**集间带**（本地官方口径 n=7：gap_err_mean **78.5%** / gap_err_peak 54.1% / band_rate 0.3% / gap_min 0.3% / peak 28.5%）、**浮点带**（1 ULP 实测：1.7% / **40.2%** / 0.1% / 0.006% / 14.9%）、**训练态集间带**（gap_err_mean **25.8%**）。⇒ **列距类指标的主导不确定性是集间波动而非浮点噪声**；而 `gap_err_peak` 的浮点带高达 40.2% ⇒ **该口径几乎不可作幅度判断**。

- **决策二：§19.47 的"三个相关"收窄为一条。** 用精确置换检验（n=7 全枚举 5040 次）+ 控制集号的偏相关 + 样本外 skill 三重检验回查（诊断 §19.78(2)）：**只有 `term_speed_band_sum ~ gap_err_mean_abs_m`（rho +0.821 / 置换 p=0.0341 / 控集号偏相关 +0.670 / 幅度 44.5%）站得住**；`~ gap_err_peak` 的幅度淹没在 40.2% 的浮点带里 ⇒ 不可用；`~ band_rate` 不显著（p=0.1159）⇒ 不可用。⇒ **§19.47/§19.52 的"最稳的同向信号（+0.821/+0.857/+0.670）"须按本条收窄**。⇒ **正面确认**：~gap_err_mean 未被推翻 ⇒ §19.47 用**训练期量**做止损靶子的方向成立（训练态集间带 25.8% ≪ 评估态 78.5%）⇒ 但只能作**弱先验 + 跨集聚合**用，**不得作单集判据**。

- **决策三：过门判据改为多集（新增判决器 `scripts/probes/judge_window_multiset.py`）。** 规则前置写死：G0 配对集数 ≥ 3（否则 `INSUFFICIENT_PAIRS`）→ G1 **可区分集**（效应量超测量地板 5% 的集）逐集方向一致（否则 `UNSTABLE_DIRECTION`）→ G2 逐集绝对三判据（列距 ≤130 m、峰值不劣 >2%、超限步 ≤5143）→ G3 通过比例 ≥ 75% → G4 配对效应量中位超测量地板。**⚠️ 口径澄清（防误引）**：**集间带与配对效应量不相除** —— 配对差 A_i − B_i 是同机、同 seed、同协议、只差干预的量（第 12 投实测对照侧**逐位复现基线**）⇒ 配对差在测量上没有噪声地板（地板是浮点噪声），集号主效应已在配对中消去 ⇒ 拿集间带当配对差的分母会得出"配对差 30% < 集间带 54% ⇒ 不显著"的**错误**结论；集间带的作用是**禁止单集判据**（G0/G1/G3），不是分母。**用第 12 投真实读数回放判 `INSUFFICIENT_PAIRS`** ⇒ 与 ADR-087 不产生追溯性矛盾。

- **决策四：下一投的窗口规模与判据形式随之收紧（下一投开窗时必须满足）。** ① 过门需 ≥3 个配对集 ⇒ 单窗口至少训 4–6 集（每 2 集一次整程快评）⇒ **预算与墙钟须按此重算**，不得沿用第 12 投的"4 集/窗口"；② 列距目标不能只挂一个集，须"≥75% 的集同时满足三条绝对判据"；③ 止损靶子只剩 `speed_band_sum ~ gap_err_mean` 一条，且**必须先在窗口所在的那台机器上重标定**（§19.49 的同机纪律）。

- **一条方法论教训（写死）**：**"信号幅度"若用留一法线性外推的极差，会被杠杆点放大**。实测 `reward ~ gap_err_mean` 的外推极差 113.9%（看似极强），但样本外 skill = **−3.875**（预测力为负）⇒ 那个"巨大幅度"是外推爆炸。⇒ 主幅度口径必须是**按信号中位数切分高/低组、比较两组指标中位数**（稳健）；外推极差只作参考、不得单独用于判决；**样本外 skill > 0 必须写进规则**。

- **决策五（附带）：PS 5.1 的危险条件是「BOM-less + 非 ASCII」，不是「非 ASCII」本身**（诊断 §19.78.1）。全量回归暴露一个**既有**失败项（中文注释由上一轮提交 `1589bea` 引入，原守卫只查三个文件 ⇒ `closer_wrapper_resilient.ps1` 漏网）。用**真实 PS 5.1 解析器**做受控对照（同一份内容、只改 BOM）：**带 BOM ⇒ parse OK；去 BOM 保留中文 ⇒ 10 个解析错误** ⇒ **带 BOM 的 UTF-8 脚本是安全的**（PS 5.1 能正确按 UTF-8 解码）⇒ `run_lifecycle.ps1`（1239 非 ASCII 字节）一直带 BOM 且一直正常，**从来不是** §19.32.3 静默注册失败事故的成因。⇒ 处置：① 两个 PS1 脚本的中文注释**改写为 ASCII**；② **守卫改为检验真正的危险条件并扩到目录级**（BOM-less ⇒ 必须纯 ASCII；带 BOM ⇒ 允许非 ASCII），同时保留"四个注册/包装脚本必须纯 ASCII"这条更严的现状；③ **修法优先级写死**：改 ASCII 注释 > 加 BOM，**不得**用加 BOM 消掉一条真约束。**可复用判据**：凡"某编码在 X 解释器下会炸"的断言，**必须做一次受控对照再定条件**，否则守卫会既误报又漏报。

- **相关**：诊断 §19.77（三项待做的由来）/ §19.78 / §19.78.1（本轮执行）；ADR-087（第 12 投终局判决）；规则 `EXECUTION_RULES.md` 第 12 条（多集过门）；守卫 `tests/test_adr088_signal_noise_budget.py`（10 项）+ `tests/test_adr088_multiset_gate.py`（10 项）+ `tests/test_closer_registration_resilience.py`（扩到目录级，14 项全绿）。

- **证据边界**：全部读数来自**仓内既有产物**（第 9 投族官方口径 ep1–ep7 评估 + W4 训练期落盘 + §19.48 浮点探针产物）⇒ **零新增机时零费用**；n=7 ⇒ 只作方向性判决、不得主张显著之外的强度；集间带按极差估计 ⇒ 点少偏大 ⇒ 量级估计；跨机读数未混用（云端口径仅作对照量级）；**不产出任何峰值/安全判据**；读数**不得**直接当论文口径（红线 5）。


## ADR-089 第 13 投判据锚重审：`viol` 绝对上限跨 schema 不可搬运；纠正 §19.60 的"贴得紧"解释；定案 R3-fixed 路线内相对判据 - 2026-11-22

- **状态**：**核查完成、判据锚已定案 R3-fixed**。owner 2026-11-22 明示"这些不需要我决策"⇒ 按 `EXECUTION_RULES.md` §决策权限"**拍板项必须给建议，不能只给选项**"履行建议义务后，由 agent 依本 ADR 已写全的实测 + 源码 + 反方风险证据定案（上一轮把 R1/R2/R3 三选一原样退回属过度请示，已纠）。**红线 1 云实例花费不在下放范围**，仍须单独批复四件套。本 ADR **不构成开机许可**，**未开云端窗口、零机时零费用、未改任何物理或训练代码**。

- **动因**：ADR-088 做完三项前置功课后，第 13 投（干预面①，回 `loco_ed_ab_base12` 观测方案）只剩 owner 的红线 1 批复。开窗前须先确认：现行多集判据能否用于该路线？核查结论 = **不能照用**。

- **决策一：现行 `viol` 绝对上限 `VIOL_CAP=5143` 对 ed_ab 路线不可用。** 全库同源筛选 35 行（§19.79(1)）：ed_ab 族 n=14 的 `viol` 中位 52654，低列距子集 n=9 的 `viol` 最小 19384 = 上限的 3.8 倍 ⇒ **族内最好样本都过不了** ⇒ 照此判窗会把"判据锚错配"误记成"干预失败"。`5143` 来自第 9 投 nincr 窗口量级 ⇒ **跨 schema 不可搬运**（本轮一手证明）。

- **决策二：纠正 §19.60 的"贴得紧换超限"解释。** 两族 `gap_min` 中位几乎相同（122.3 vs 127.2 m，差 4.9 m），`viol` 却差 20 倍；逐列拆解显示 ed_ab 的超限**全部集中在中列+尾列**（头列恒 0：`[0, 8535, 10849]`），对照侧三列均衡 ⇒ 高超限的载体是**后列分配**，不是几何贴紧。⇒ §19.60 的"`gap_min` 110.60 vs 127.05 ⇒ 贴得紧"应收窄为**个例观察**，不得作路线级解释。该纠正与 ADR-076 / §19.13.3 的后列分配根因同向。

- **决策三：列距优势有明确机制载体（源码级）。** `v_min_adj`（追距通道）**只在 `loco_ed_ab` 路径被 `get_action_cyclic_braking` 读取**；nincr 的 `get_action_notch_incr` 接收该参数但函数体 276 行内从不使用 ⇒ 通道在级位派生化时丢失；`ab_chase_gap_guard` 一族仅读进 env 属性、全仓无使用点 = **死代码**，须先接线才能启用。⇒ ed_ab 的 25 m 列距是机制结果，不是偶然读数。

- **决策四（已定案 R3-fixed）：判据三方案，定案"路线内相对判据"。** R1 绝对上限照旧 ⇒ 结构性判死，且不会产生有效证据 ⇒ **否决**；R2 锚文献实车峰值（张二田 1429 kN / 赵紫宁 1195.8 kN）⇒ 量纲不同（kN vs 步数），**不可换算**，只能支撑 peak≤1500 硬线 ⇒ **否决**；**R3-fixed（定案）**：配对集≥3 + 逐集 gap≤130 m / **peak≤1500 kN 绝对硬线** / band≥0.85 / 零穿透 / **`viol ≤ 19384`（ed_ab 族低列距子集的历史最好读数，`edab_v10_ep13`）** + 通过≥75% + 效用中位>5% 地板。
  - **⚠️ 自我修正（必须留痕）**：初版 R3 写的是"viol **不劣于同机对照侧**（nincr ~2649）"——这与 R1 **自相矛盾**：ed_ab 的 viol 天然高 20 倍，"不劣于对照"仍是**结构性判死**，只是换了个说法重现 R1 的错误。2026-11-22 修正为**路线内历史最好 19384**。含义 = "回 ed_ab 后，后列分配不得比已知最好水平更差"：既非跨 schema 搬运（19384 来自 ed_ab 族自身），又保住 §19.60"不许用超限恶化换几何"的约束。
  - **理由**：19384 是 ed_ab 族低列距子集的历史最好（§19.79）；peak 硬线不让渡；gap/band/零穿透/配对效应沿 ADR-085/088 不变。⚠️ 可行域存在（gap≤150 且 peak≤1500 的样本 n=5）⇒ 该路线不是绝对不可行；但这 5 个样本 viol 全部 >19384 ⇒ **靠挑 ckpt 绕不开 viol**，判据必须改。

- **相关**：诊断 §19.79（本轮执行）/ §19.60（被纠正的解释）；ADR-088（多集判据与配对差无噪声地板）；ADR-076 / §19.13.3（后列分配根因）；ADR-071（1500 安全线锚）；规则 `EXECUTION_RULES.md` §决策权限（"拍板项必须给建议、不能只给选项"，owner 下放后 agent 定案）; 工具 `scripts/probes/analyze_edab_viol_coupling.py` + `scripts/probes/design_window13_criteria.py`；守卫 `tests/test_adr089_edab_viol_coupling.py`（12 项全绿）。

- **证据边界**：全部读数来自**仓内既有产物与源码核查**（同源 n=35：ed_ab 14 / nincr 21），**零新增机时零费用**；n 小只作方向性判断、不主张统计显著；跨机读数未混用；**不产出任何新的峰值/安全判据**；读数不得直接当论文口径（红线 5）；**本 ADR 不构成开机许可**。

## ADR-090 第 13 投终局：干预侧小列距稳固复现但超限全超路线内锚 ⇒ 不开对照侧止损；closer 集号解析 bug 修复 - 2026-11-22

- **状态**：**已收官**。owner 批复红线 1 四件套后开干预侧单窗口，ep4 破线护栏正确击杀；基于证据**主动不开对照侧**止损。全程未开第二个窗口，实测 ≈2.4 元（批复 ≤7.0 元）；实例已 `Stopped + StopCharging`，closer/guard 全部注销。

- **决策一：干预面①（回 ed_ab 方案）的小列距能力已稳固复现。** 从头训 6 集（止于 ep5）的两次整程快评：ep2 列距 **26.88 m** / ep4 列距 **25.43 m**，与 §19.60 历史 ckpt 复跑的 25.24 m 同档 ⇒ "回 ed_ab 能拿到 25 m 级列距"从"历史读数可搬运"升级为"**现代码从头训独立复现**"。这是本投的正面结论。

- **决策二：但代价维度独立超门，故不开对照侧。** 定案判据 R3-fixed 的 G2-viol = `viol ≤ 19384`（ed_ab 族低列距子集历史最好）；本投两集 viol **20693 / 20397 全部超锚**（较好的 ep4 也超 5%）。且 ep4 峰值 1256→1342 kN（上行 6.8% > 2% 护栏）触发 `BREAK_LINE`，训练被正确击杀（exit 143）。**`viol` 是 A 侧绝对量、与对照无关** ⇒ 配对对照不会改变"两集全超锚"的结论；G0 又要求配对集 ≥3（现 A 侧完整集不足）⇒ 开对照侧只会多花 ≈3 元而不可能产生过门证据 ⇒ **主动止损不开**。逐列超限 `[0, 8131, 12562]` / `[0, 10023, 10374]` 再现后列分配形态（§19.79）。

- **决策三：修复 closer 集号解析 bug（本轮实弹暴露的编排层缺陷）。** 破线后 closer 等待"快评完成"时把 `.quick_eval_done`（每行一个集号 `2\n4\n`）用 `tr -d '\n'` 读成 `"24"` ⇒ 解析为 `{'24'}`，与应评估集 `[2,4]` 永不匹配 ⇒ closer 无限等待、实例空转计费。已手动停机止损 + 回传产物；修法 `tr -d '\n'` → `tr '\n' ','`；守卫 `tests/test_adr085_closer_quick_eval_guard.py` 加 2 项锁死真实 done 格式（7 项全绿）。⇒ **可复用教训**：收账链每个判据都必须用**真实产物格式回放验证**，不能只看源码里有判据名——§19.73 修的是判据缺失/指错对象，这次是判据的字符串解析错，同族新变体。

- **处置对干预面清单的影响**：干预面①（回 ed_ab）虽有稳固的小列距能力，但**代价门（viol）两集全超历史最好** ⇒ 与②③一起，**三个干预面均未产出过门证据**。⇒ 下一投方向须 owner 拍板（自主不作方向变更）；候选：① 在 ed_ab 路线上专攻后列分配以压 viol（须零机时机制分析与接线核实）；② 转 §0.8.3 止损树从文献缺失件续攻。**本 ADR 不构成方向拍板**。

- **相关**：诊断 §19.79（判据核查）/ §19.80（本投执行）；ADR-089（R3-fixed 判据定案）；ADR-088（多集判据）；票据 `docs/reports/adr089_window13_checklist.md`；配置 `formation_ed_ab_3train_1plus108_w7edab.yaml`（提交 `d163394`）；工具 `scripts/cloud/launch_w13_a.sh`（提交 `2fddcdb`）；守卫 `tests/test_adr085_closer_quick_eval_guard.py`（7 项）。

- **证据边界**：单侧 2 集快评 ⇒ 只作"代价超门"方向性判断、不主张统计显著；读数不得直接当论文口径（红线 5）；不产出任何新的峰值/安全判据。

## ADR-092 奖励面联合优化候选：`coupler_over_w` 提为可配键（默认零回归）；×10 运行时自证通过 ⇒ 下一个训练窗口的唯一有据候选 - 2026-11-22

- **状态**：**零机时设计与自证完成，未开训练窗口**（红线 1 云实例花费须另行确认；本 ADR 不构成开机许可）。

- **动因**：第 13 投后，§19.81/§19.82 证明"训好后调控制参数"的两条路径全红灯（chase 削弱、leader 迁就均是二值交换、无中间态）；§19.83 进一步查明根因 = **ep2 策略是奖励面的最优解而非没学好**：整程分量里 `gap_eff` +101701 而 `coupler_over` 仅 −10545（10.4%），且后者被 decision_interval=10 稀释 10 倍 ⇒ 奖励面用 ~10:1 诱导"贴紧擦线"。

- **决策一：`coupler_over_w` 从硬编码常量提为可配键**，默认 = 原常量 60（逐位零回归）；使用点改读实例属性（ADR-077 死配置纪律）。守卫 5 项全绿。

- **决策二：候选配置** `formation_ed_ab_3train_1plus108_w7edab_overw600.yaml`：在 ed_ab 路线上把 `coupler_over_w: 600`（×10），run_tag `w8overw600_20261122`（三目录同换，不覆写第 13 投产物）。配置守卫 32 项生效无死配置、起点口径 PASS。

- **决策三：运行时自证通过**（ADR-077 纪律，不能只凭配置写了就声称生效）。用回传 ep2 ckpt 跑整程：`coupler_over` 从 −10545（w60）→ **−105451（w600）恰 ×10**，其余项逐位不变（`coupler_peak` −65512.2、`gap_eff` +101701.5、gap 26.13 m 全同）⇒ 键真生效。旧策略的整程总奖励由 +740 翻转为 −94166 ⇒ **训练信号方向确实改变**。

- **判读边界（必须写明）**：×10 是**同一旧策略的离线重算**（一阶量级 N>9.6），不是新策略的表现；新策略会重新优化，可能找到"适度贴紧+少擦线"的解，也可能塌缩。**是否真能同时拿到小列距与低 viol，必须从头训验证**——这是零机时能做的最后一步，到此为止。

- **为什么这是唯一有据的下一个候选**：其余四条已全封死——① chase 削弱（§19.81 红灯）；② leader 迁就（§19.82 红灯，最好 308 m/1163 kN）；③ 第 9 投峰值机制接 ed_ab（§19.81 源码核实 `get_action_decomposed` 285 行内读 0 次，死配置）；④ 加罚权重到原顶格（§18 已证无效）。只有本条有"量级失衡"的一手分量证据 + 运行时自证。

- **开窗前须做（不因方向已定而跳过）**：§0.8.2 六问重答（改奖励面 ⇒ 从头训、ADR-070 适用）+ 红线 1 四件套确认 + closer 双活注册读回 + 前置检查与 `w7edab_START` 类 marker 补写（第 13 投已验证需要）+ **收账判据用修好的集号解析**（§19.80）。判据：优先看 viol 是否落到 19384 锚内、列距是否保持 ≤130 m、峰值不越 1500。

- **相关**：诊断 §19.81/§19.82/§19.83；ADR-088（多集判据）/ ADR-089（R3-fixed 路线内锚）/ ADR-090（第 13 投收官）；配置 `formation_ed_ab_3train_1plus108_w7edab_overw600.yaml`；探针 `probe_chase_sweep.py` / `probe_gap_eff_scale_sweep.py`；产物 `outputs/logs/adr091_chase_sweep/*.json`、`outputs/logs/adr092_runtime_selfproof/full_w600.json`；守卫 `test_adr091_chase_config.py`（5 项）。

- **证据边界**：本地同 ckpt 同参，量级/方向可用，绝对数值不可搬云端（§19.49）；不产出任何峰值/安全判据；读数不得直接当论文口径（红线 5）；全程零新增云端机时零费用。

## ADR-093 主表准入判据澄清：不需要"车钩力+列距全面超越 MPC"；我发现前几轮把不可直接比较的口径当成了自造硬门 - 2026-11-22

- **状态**：**立论口径澄清（一手真源核对），零机时零费用**。本 ADR 纠正的是**我自己**在第 13 投后设的判据前提，不改任何已拍板决策。

- **用户之问**："我们需要在车钩力和列距全面超越 MPC 才有资格写进主表吗？" —— **答：不需要，而且项目规则明确禁止这样主张。**

- **决策一（一手依据）：对 MPC 只比编队指标、绝不比车钩。** ADR-034 决策 2 写死：Formation-MPC 行"**只主张编队指标（列距/速度带）胜出，绝不主张车钩指标胜出**（他们缺的正是车钩约束，赢车钩是废话）"；ADR-042 决策 2 把核心 claim 覆盖为"**相对传统基线的编队指标收益**"，H1=列距保持优于两基线、H2=列间速度差收敛优于两基线；ADR-042 附段：正式 MPC 行 `tube_v3_mt2_20261114_r2` 是**对照行非通过行**（peak 1384.6 / band 96.31% / **穿透 789 步**）。车钩卖点挂的是**另一组对照**（默认规则 1315.6 / GA oracle 1163.69，判据 `peak ≤1200`，§0.2a），不是 MPC。

- **决策二（我自己的错误）：把跨口径量当硬门，是自造高门槛。** 我第 13 投后把 `gap_err_mean_abs_m ≤130 m` 当成必须过的门，并据此判"二值互斥、无解"。但 `MPC_BASELINE_KNOWLEDGE_BASE.md:247` 一手核实：MPC 侧 `gap_err = gap_head − D_DES(1424.7 m)`（**固定参照**），我们侧 `gap − 1.1·d_safe`（**动态 ATP 净空**），**只在 70 km/h 附近重合、速度一偏离就分叉**，该文件明写"**不得直接并排 140.1 / 24.5 / 457.1 这三个数**"。⇒ 130 m 门既不是主表 H1 的原判据（H1 = "统一到动态 d_eff 后优于两基线"），也不是对 MPC 140.1 m 的同口径比较。**我用一个不可比较的量给自己设了卡，第 13 投的"红灯"结论因此不能上升到"主表无解"。**

- **决策三（下一步优先级重排）**：主表能否成立的真正前置 = **H1 统一口径重算**（把 MPC 侧固定参照与我们侧动态 d_eff 统一后重算列距对比）。此事**零机时可做**（两侧产物均在磁盘），优先级**高于** ADR-092 的奖励权重 ×10 从头训候选。在重算完成前，不因"gap 308 m"就判定列距维度失败。

- **证据边界**：全部来自一手真源（ADR-034/042、`RESEARCH_POSITIONING.md` §1.5/1.6、`MPC_BASELINE_KNOWLEDGE_BASE.md` §10 与 :247），不改任何已拍板决策；本节不构成新实验结论、不构成开机许可。

- **ADR-093 补录（同日，H1 严格重算的数据可得性核查）**：尝试在现有产物上做 H1 动态口径重算，结论 = **缺数据、不得补齐**。MPC 正式行 `tube_v3_mt2_20261114_r2/trajectory.npz` 只存头列（`s_head`/`v_head`，7401 点）+ `gap_lead`（固定 1424.7 参照，4934 有效）+ `gap_air_lead`（净空，均值 180.5 m / 中位 214.2 m / 范围 −309.2~491.3 m），**没有三列各自逐时刻位置/速度** ⇒ 无法算动态 `d_safe = braking_distance(v_follow, v_lead, grade)`（`train_fleet_env.py:1374`）⇒ 严格 H1 重算需**重跑 MPC 并落三列逐时刻轨迹**。此项是**产物缺口**不是指标劣势，成本低（评估级重跑）且优先于任何从头训。
  - **不依赖口径即可成立的事实**：MPC 正式行 `rear_end_steps=789` / `min_gap_m=−309.2`（物理穿透）；我们 ed_ab ep2 `rear_end_steps=0` / `gap_min=112.4 m`。这是**零穿透 vs 穿透**的定性差异，不受固定/动态参照口径影响，可作主表 H1 的辅助证据（但按 ADR-042 附段，MPC 那行仍是"对照行非通过行"）。

- **ADR-093 补录（用户问"昨天 MPC 交接文档要求产出什么、是否包含 H1 重算"的核查）**：`MPC_HANDOFF_2026-11-21.md` 要求的产出**只有一条**——按 75 口径（`D_DES=1424.7`）跑一次标准全程 MPC 评估 `evaluate_mpc_tube.py --coupler mt2 --max_steps 31500 --seed 0`，落 `result.json` + `trajectory.npz`、`full_route==true`、用新 run_tag；文档主体是**版本坑 + 参考速度表指纹核对**（75 口径 sha256 `7c4763…`、禁 npz 进 git）。**它不包含、也不可能包含今晚才产生的 H1 动态口径重算需求**。该需求源于 ADR-093：正式行 `tube_v3_mt2_20261114_r2` 的 `trajectory.npz` 只存头列 `s_head`/`v_head` + `gap_lead`/`gap_air_lead`，**缺三列逐时刻位置/速度** ⇒ 算不了动态 `d_safe` ⇒ 严格 H1 需额外重跑一次并落三列轨迹。⇒ 交接文档要求的"标准对照行"**已完成**（正式行在位）；今晚的"三列轨迹"是**新增需求**，两者必须分开记，避免误判"已覆盖"。另注：该 HANDOFF 按其第 3 行规则属临时件、迁入正式归宿后应删，当前仍在工作区（untracked，队友文件，本 agent 未改动）。

- **⚠️ ADR-093 再补录（自我纠错，同日 21:2x）：上一条"缺三列逐时刻轨迹、需重跑 MPC"是误判，数据其实齐备。** 核查 `tube_v3_mt2_20261114_r2/trajectory.npz` 的行结构：`t` 有 2467 个唯一值、`s_head`/`v_head` 各 7401 行 = **每步 3 行、按列 0/1/2 交错**（t=1 的三行 s=4300.00/2875.30/1450.60，gap_lead=nan/1424.70/1424.70，第一步三列头距恰为 D_DES=1424.7）。⇒ `s_head` 是**三列各自的头位置**、`v_head` 是**三列各自的速度**，`gap_lead`/`gap_air_lead` 是列1/列2 相对前列的头距/净空（列0 为 nan）。动态 `d_safe` 所需的 follower/lead 速度、位置**全部可得**，H1 统一口径重算**不需要重跑 MPC、不需要改 evaluate_mpc_tube.py**。上一条"缺数据"结论作废（保留原文以留痕纠错过程）。⇒ 交接文档无需新增"落三列轨迹"要求；原 11-21 交接文档要求的标准对照行已完成且数据充分。

## ADR-094 MPC 行 ATP 列口径定稿：主表不设列、标 `N/A`（不改入口、不重跑） - 2026-11-25

- **状态**：**owner 已拍板**（2026-11-25 在「主表不设该列 / 接入 ATP 并重跑」二选一中选前者），零机时零费用，不改任何代码或产物。

- **问题**：独立 Tube MPC 入口 `src/evaluation/evaluate_mpc_tube.py` 没有 ATP 计数实现；正式行
  `outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck/result.json` 的
  `summary.atp_interventions = null`、`atp_metric_note = not_available_in_independent_tube_mpc_entry`。
  主表若照搬规则基线 ATP 列会制造一个不存在的横比。

- **决策（owner 口径）**：**主表对 MPC 行不设 ATP 列，该格标 `N/A`**；表注写明「独立 Tube MPC
  入口未接 ATP，`atp_interventions=null`；不与规则基线 ATP 15547 次横向比较」。
  `null` 表示**指标不可得**，不得解读为「0 次」或「ATP 未触发」。

- **依据**：① `MPC_BASELINE_KNOWLEDGE_BASE.md` §10.4 一手记录 `atp_interventions=null` 且明写
  「不得与规则基线 15547 / D-RL 横向比较」；② ADR-042 附段：MPC 行是对照行非通过行；
  ③ owner 2026-11-25 明确选择「主表不设该列」，不批准改入口与重跑。

- **不做什么**：不改 `evaluate_mpc_tube.py`、不新增 ATP 逻辑、不重跑全程；不把
  `rear_end_steps=789`（物理穿透）当 `viol`（车钩超限）；MPC 的 5 seed 口径按知识库
  §10.9.0「确定性求解、单次即充分」处理。

- **相关**：`docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` §10.9 第 1 条、§10.4、§10.9.0；
  §19.87 同码复现留痕；`MPC_HANDOFF_2026-11-25.md` 任务 6 派活。

- **证据边界**：本 ADR 是**口径决定**，不产生新物理量、不改变判据；读数不得直接当论文口径
  （红线 5：同 ckpt 同 seed 复跑 20 集、peak 逐位相同）。

## ADR-095 第 14 投机制包：奖励组合 加性→乘性（RE+AL）+ coupler_over_w ×10 从头训 - 2026-11-27

- **状态**：**已判负（2026-11-27 pilot 收账，§19.92）**。pilot `w8mul_20261127`：训练 rc=0 完成，但 viol 24685/25711（较第 13 投 +19.3%/+26.1%）、peak ep2 +7.7%、ep4 相邻上行 7.2% 触发快评破线设计内自停；gap 持平。机制方向**不进正式窗**。证据边界：跨实例读数按规则第 7 条只引"是否破线 + 量级"，不作同机逐位判决。设计与自证留痕（下方正文）保留为历史记录。红线 1 四件套批复（2026-11-27："通过，允许使用镜像开机"）；本 ADR 同时作为 §0.8.2 六问留痕。**不构成任何后续窗口的授权。**
- **动因**：① 多集判决 REVERSED（2026-11-27，ADR-088 判决器 `judge_window_multiset.py`，D-Rule m0 与 RL edab ep2 各 5 seed `--random_init_speed` 同 seed 同初速严格配对，10/10 集 EXIT=0）：4/5 集 RL 列距劣于 D-Rule、配对差 ep0 +50.3% / ep1 +29.8% / ep2 +2.1% / ep3 +18.4% / ep4 +13.2%，中位 +18.4% > 5% 测量地板，G0/G1/G4 全过 ⇒ **"RL 列距 25.4 vs 24.5 是噪声"的退路正式关闭，加性标量化"竞争目标相互补偿"的结构性缺陷被判据层坐实**。② 第 13 投终局（ADR-090）：viol 20693/20397 全超路线内锚 19384；§19.83 根因 = 奖励面 10:1 诱导"贴紧擦线"。
- **决策（机制包，全部进第 14 投窗口）**：
  1. **`reward_combine: mul`**：三正项（speed_band / rel_anchor / gap_eff）改乘性几何平均（RE+AL 型，Mysore et al. 2021, ACM TCSS, DOI 10.1145/3466618）——任一正项塌缩不可被其他项补偿；达成度口径与加性项归一化内核完全同源（band=1−min(x²,CAP)、rel=1−rel²、gap=1−(gap−d_eff)/scale），乘积前 clip 到 [floor,1]（floor=0.02，RE+AL 同款防整积归零）；R_SCALE=15.0 不变；**罚项通道保持加性**（安全底线不走乘性）。默认值 `'add'`，加性路径零回归（见运行时自证①）。
  2. **`coupler_over_w: 600`**（ADR-092 携带，×10）：60→600 与 gap_eff 量级对齐。
  3. **COVER off**：乘性本身即抗交换（antithetical），双重复权纠缠归因；`reward_combine` 与 `cover_enabled` / `segment_reward_weights` 在 env init 互斥闸强制。
  4. **熵系数维持 0.005**（归因干净；AER/OPEFO 熵自适应为后备候选，不在本投）。
- **实现**：`src/environments/train_fleet_env.py`（达成度收集 + 求和乘性分支 + init 四道闸：非法值 / 非 ref 形态 / cover 互斥 / 分段权重互斥）；`configs/experiments/formation_ed_ab_3train_1plus108_w8mul.yaml`（三目录同换 `w8mul_20261127`；参考表指向 11-25 带元数据表 `refspeed_baseline_20261125_191448`——与权威表 `20261113_095953` 数组级逐位一致已验证，仅 npz 容器哈希差异，顺带消除 SERVER_OPS §15 死配置坑）。
- **守卫**：`tests/test_reward_multiplicative.py` 6/6 过（满达成 = R_SCALE 精确复现 / 单目标塌缩不可补偿 / 罚项保持加性 / 四道闸 / 配置真实下发）；`check_env_cfg_effectiveness` 无死配置；`check_all.sh` [GATE OK]。
- **运行时自证（2026-11-27 本地同机三件）**：同 ckpt（第 13 投 ep2）同参（31500 步 / seed 0 / 固定起点 60 km/h）双评估 E1（add，`tmp_w7edab_multiset_config.yaml`）与 E2（mul，w8mul 配置），两配置 diff 仅机制键（name/dirs/注释除外）：
  1. **E2 与 E1 物理指标逐位一致**（peak_coupler 1323.5654319510827 / gap 26.13427273508318/243.19903055382576 / viol 23978 / band 1.0 / rear_end 0 / 全部逐列车钩与安全分项，全精度逐位相同）⇒ 乘性分支不动动力学与安全层；
  2. **唯一差异字段 = reward**：740.1153792710846（add）→ −109509.09723084675（mul）⇒ 键真生效；深负 = 旧策略 23978 超限步在 ×600 罚项下如实爆掉，正合"塌缩不可补偿"设计；
  3. **env 属性直读探针**（走正规 config.get 路径构造，无 setattr）：w8mul → `reward_combine='mul'` / `coupler_over_w=600.0`；w7edab → `'add'` / `60.0`（零侧扰）⇒ ADR-077 纪律的运行时证据。
  - **证据边界**：云端 det_ep2（peak 1256.2 / viol 20693）与本地 E1/E2 只作量级对照（gap 26.1 vs 26.9、peak +5.4%、双零穿透、band 1.0 同档），**不作逐位判据**——规则第 7 条跨机器不可逐位互引；det_ep2/ep4 为云端读数，§19.91 三方单集表中 RL 侧系云端口径，已由同机多集判决（本 ADR 动因①）取代。
- **§0.8.2 六问留痕**：① 判据锚有依据 = ADR-089 R3-fixed（gap≤130 / peak≤1500 硬线 / band≥0.85 / 零穿透 / viol≤19384）+ ADR-088 多集过门，判据层零新拍板；② 机制有文献对标物 = RE+AL（DOI 10.1145/3466618）+ COVER/AER/OPEFO（后备）；③ 从头训（warm_start BC → RL，非热启动续训），符合 ADR-070"换机制一律从头训"；④ 快评协议已进启动脚本 = bootstrap `COVER_QUICK_EVAL=1 EVERY=2 EVAL_STEPS=31500 EVAL_CFG=本投配置`（W7 同款）；⑤ ADR-070 塌缩护栏在位 = 从头训 + 逐 2 集确定性快评（band/gap 双护栏 GAP_MAX_ABS_M=1300 / GAP_RISE_TOL=0.30）+ 实例 watchdog + closer 双活；⑥ closer 已以 `register_closer_pair.ps1` 注册且心跳 rc=0、与开机同序列（新实例 ID/IP 显式传入，billing_guard 绝对 deadline 同批注册）。
- **红线 1 四件套（owner 已批复 2026-11-27）**：规格 ecs.c9i.2xlarge（镜像 `traffic_rl_env_20261126` = m-f8z09vbg8hj75vimctli 重开）；单价 1.52 元/h（实付口径）；预估总价 pilot（4 集 + 2 快评）≈1.8 元 + 正式（20 集 + 逐 2 集快评）≈6 元，合计批复 ≤10 元；预计墙钟 pilot ≈1.2h、正式 ≈4h。
- **相关**：ADR-088（多集判决器）/ ADR-089 R3-fixed（判据锚）/ ADR-090（第 13 投终局）/ ADR-092（coupler_over_w 运行时自证）/ ADR-070（塌缩）/ 诊断 §19.91（m0 编组误标更正）；`LITERATURE_FINDINGS.md` §12（RE+AL 检索）。

## ADR-096 claim 靶子出清：D-Rule 退出主表与 claim——规则层回归「方法内部组件」身份 - 2026-11-28

- **状态**：**owner 2026-11-28 拍板，立即生效**。原话要点：「之前 D-Rule 是作为组件存在的，现在规则层已经不是组件了，所以没有在主表中存在的意义。文献也没有跟循环制动进行对比的。」本条是「D-Rule 已出清」的**唯一口径锚点**；此前只在对话与 `HANDOFF_20261128.md` 中出现、未立案。
- **背景（为什么原来有这一行）**：ADR-042（2026-10-19）把主对比定为「规则基线 / Tube MPC / 本文方法」三行，前提是**规则层可被当作一个外部对照方法**。此后两条事实链改变了这个前提：
  1. **规则层身份已变**：循环制动规则执行器 + `safety_layer` 是**本文方法的内部组件**（ADR-013 机位分工、ADR-065 constrained residual RL：`final_ed = clip(baseline_ed + 0.5·ed_mod)`）⇒ 把它单独当"基线行"，等于拿方法的**一部分**与**整体**比较，属范畴错误。
  2. **外部锚缺失**：本地 35 篇一手全文 + 2026-11-28 联网抽检中，**未见把循环制动规则层当作独立基线方法（含编队指标评测）的先例**；唯一的"传统策略"对照是 Zhang2025（Actuators 14:1:40）的**同族参数变体**对照（同步施加 vs 90/300/300 kN + 30 s 延迟），不是规则层基线（`LITERATURE_FINDINGS.md` §13.7，含反例并列）。
- **决策（四条，全部生效）**：
  2. **主表结构**：`Tube MPC` 行 + `本文方法` 行 + **达标口径**（`peak` / `band` / 零穿透 / `viol` 路线内锚）。**D-Rule 行退出主表**——ADR-042 的「三行」自此记为「两行 + 达标口径」。ADR-094 的「缺格标 `N/A`、不得为补格新增指标」等主表治理条款**继续有效**，本条只改行定义。
     - **改序四条门槛的落实留痕**：① **可复现证据** = ADR-095 动因①（同机同 seed 配对的多集判决，10/10 集 EXIT=0）/ 诊断 §19.93.1（H2）/ §19.93.4（留出段）；② **原判据失效** = 「vs 规则层」这条对照既无外部锚（据系统检索未见同类基线口径）又属范畴错误（组件 vs 整体）；③ **用户确认** = 2026-11-28 owner 拍板（本条状态行原话）；④ **六量同批** = 本条**不涉及**六量（`v_max` / `target_speed` / `d_eff` / 起点里程 / `init_speed` / 参考表）中的任何一个，也不改任何阈值、物理量、入口或评估协议 ⇒ 无需六量重定，`scripts/check_start_conditions.py` 断言不受影响。
  2. **claim 措辞**：只主张「相对 **Tube MPC** 的编队指标收益（列距 / 列间速度差）」+「对达标口径报达成」。**禁写**「优于规则基线 / D-Rule」「相对传统基线的编队指标收益（括号里带 D-Rule）」。达标口径 ±5%/±2% 借 Hu2026 的口径不变。
  3. **M0 / 规则层单独运行读数的身份**：降为**内部机制诊断**（用于实现层归因：RL 调制相对规则层单独运行做了什么、留出段劣化能否归因于地形）。**不进主表、不作 claim 判据、不作"优/劣于基线"的表述、不得反推"应回到规则基线靶子"**。
  4. **历史 append-only**：既有「vs D-Rule」的诊断节、ADR 原文、历史日志**不改写**；本条登记为它们口径状态的权威出处。
- **依据分级（防拿实测层改方向层）**：本决策属**方向层**——依据是规则层的身份（ADR-013/065）+ owner 拍板 + 文献锚缺失。下列实测读数只作"为什么这条对照不可用"的**旁证**，不是改方向的主依据：
  - ADR-095 动因①：2026-11-27 多集判决（同机同 seed 严格配对，`judge_window_multiset.py`）显示 RL 列距**劣于**规则层单独运行（配对差中位 +18.4%）⇒ 若保留该行，主表将长期呈现"本文方法在 H1 上劣于自己的组件"，而该比较语义本就不可定义；
  - 诊断 §19.93.1：H2 列间速度差对规则层打平至略劣（相对 mean +6.2%，峰值方向逐集不稳定）；
  - 诊断 §19.93.4：留出段零微调 5 集 vs 训练段 5 集（列距 +67% 均值 / +55% 峰值，H2 +31%，peak 持平，零穿透）。
- **影响面（本次已同步的位置）**：
  - `RESEARCH_POSITIONING.md`：§1.0 Q5（主对比）、§1.2.1（检验设计）、§1.5（一句话主 claim）、§1.5.1 后的收益条目、§1.6（核心 claim 主张 / 实验矩阵 / H1–H3 预注册 / 证伪止损 / 主 claim 证据 / 主对比结构 / 主指标）；
  - `PROJECT_PIPELINE.md`：§0.5「主对比三行」→「两行 + 达标口径」；§0.8.4 P1 行不再写「D-Rule + RL」；
  - `docs/REPRODUCIBILITY.md` 主对比命令口径；`docs/VALIDATION_BASELINE.md` 的 D-Rule 对照表述；
  - `docs/papers/LITERATURE_FINDINGS.md` §11.1 量级表该行加"非对照基线"注；`docs/knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` §10.8 对照纪律；
  - `DIAGNOSTICS_2026-11.md` §19.93.1 措辞（该节新增，直接按本条写）；
  - 机器守卫：`scripts/check_claim_ledger.py` 的 FORBIDDEN 增加已退役措辞模式（命中非历史文档即 ERROR）。
- **反对意见与回应（owner 邀请"攻击我"）**：
  - **反方 1「去掉规则基线是不是挑了对自己有利的对照」**：不是。领域惯例（`LITERATURE_FINDINGS.md` §13.7 一手全文逐篇核验 + 联网抽检）是：
    对照行全是**同族方法/模型优化范式**（Hu2026 的 MATD3/MADDPG/MAPPO/MASAC、Song2026-MAPPO 的 Standard MAPPO、
    Wang2026 的 D3QN、Si2025 的 DQN、Ma2025 的普通 MADDPG、Wang2025 的 MPC 家族），规则/启发式层出现时一律是
    **方法内部引导**（Jing2025 的 heuristic guidance）或**消融项**（Hu2026 §4.4）；最接近本方任务的 Zhang2024
    （长大下坡+循环制动+RL）**连外部对照行都没有**。唯一的"传统策略"对照是 Zhang2025 的**同族参数变体**（同步施加
    vs 90/300/300 kN + 30 s 延迟），不是规则层基线。⇒ 本条是向领域惯例靠拢，不是删掉一个不利行。
  - **反方 2「删掉对自己不利的行，是挑结果」**：风险成立，故本条把"不利读数"的处置写死——它们**不是被删除**，而是**降级为内部诊断并保留在诊断日志里**（§19.93.1 / ADR-095 动因① / §19.93.4），任何人可复算；只是不再具备 claim 靶子身份。判据层并未因此放松：达标口径（peak/band/零穿透）与 vs Tube MPC 的比较**一项不少**。
  - **反方 3「规则层真的是组件吗，还是我们把它做成组件了」**：事实层面成立（ADR-013/065 就是把它做成残差执行器的），所以这条决策的正当性来自**设计本身**，不是来自结果好坏。若要恢复该行，必须先重新论证「规则层是外部方法」，再走改序四条门槛（可复现证据 / 原判据失效 / owner 确认 / 口径类变更六量同批）。
- **待办（不阻塞本条生效）**：论文草稿 `docs/reports/paper_20261119/{00_outline,06_experiments}.md` 的 H1 表述与对照行已按本条改（D-Rule 行标出清、H1 只对 Tube MPC）；论文正文重写时再统一校一遍。`docs/杂项/*` 与 `ppt_talk/*` 为受保护/临时文档（禁改），只按台账 WARN 处理。
- **相关**：ADR-042（原三行口径，被本条行定义取代）/ ADR-094（主表治理，继续有效）/ ADR-013、ADR-065（规则层身份）/ ADR-095 动因①（多集判决）/ ADR-088（多集判决器）/ 诊断 §19.51、§19.93。

## ADR-097 评估协议定稿：达标判定用固定 60 单集，随机初速只作鲁棒性报告（破 1500 必须单列） - 2026-11-28

- **状态**：**owner 2026-11-28 拍板**（原话要点：「主判据协议固定吧，或者看看其他文献怎么做的」）。本条定"用哪个协议回答哪个问题"，**不改任何物理量、阈值或判据数值**。
- **⚠️ 2026-11-29 口径更新（ADR-099）**：本条引用的 `peak ≤1180` 条目**退役**，达标判定只保留 `peak ≤1500` 安全线 + band + 零穿透；协议本身（固定 60 单集判定、随机 5 集只作鲁棒性）不变。
- **背景**：同一 ckpt / 同配置 / 同 seed 0 下，两种协议给出**不同后果量**——固定起点 60 km/h 峰值 **1323.6 kN**（`≤1500` 通过、`>1180` 未达）；随机初速 5 集（55–75）中 4/5 集 `>1180`、**1/5 集 `>1500`**（ep0 = 1517.6 kN，0.7 s 瞬态，归因见 `DIAGNOSTICS` §19.93.7）。协议不写明 ⇒ "是否达标"有两个答案（§19.93.5）。
- **决策（四条）**：
  1. **达标判定**（§0.5 四条：peak ≤1180 / band ≥90% / 零穿透 / peak ≤1500）**一律在固定起点 60 km/h、单集确定性、49.6 km 整程**下给出；该口径与训练起点同源（`start_randomization.min_m = max_m = 4300`），逐位可复现。
  2. **5 seed 随机初速 55–75（ADR-016 鲁棒性协议）** 只用于：① **鲁棒性报告**；② H1/H2 的 **5 seed 显著性**（ADR-042 §1.6 要求）。**不用于达标判定**。
  3. **破线披露义务**：随机协议下任何 `peak > 1500` 必须**单列**（逐集值 + 峰值时刻 + 归因指针），**不得**用固定口径的数字覆盖或淡化；引用任何"达标/未达标"必须注明协议。
  4. **报告模板**：主表达标列 = 固定口径；鲁棒性（随机初速 5 集）另设一段/一列，逐集报 peak / band / 零穿透 / viol。
- **依据**：① 领域惯例——Hu2026 在**固定场景**报指标、把未见工况单列为泛化分析；Zhang2024 按**入口速度分组**报同一策略；两者都不把"随机化起点"当作达标判定口径；② 自家可复现性——固定口径单集确定性、可逐位复现（§19.93.7 两条 RUN 均 Δ=0），随机协议本质是采样，单集读数不得当判据（规则第 12 条）。
- **影响面**：`PROJECT_PIPELINE.md` §0.5（新增协议条）、§0.3（本行结案）、`DIAGNOSTICS` §19.93.5（读数与协议问题）；`RESEARCH_POSITIONING.md` §1.5/§1.6 的 5 seed 要求不变（显著性仍用随机协议）。
- **边界**：本条**不**把 1517.6 kN 判为"可接受"，也**不**判"当前不可投"——它只规定"哪个口径回答哪个问题"；是否可投仍按 §0.5 四条 + 协议判定。

## ADR-098 Standard MAPPO 基线：不做（2026-11-28，owner 授权研判后定案）

> **⛔ 已废止（2026-12-17 ADR-122）**：恢复 Standard MAPPO 同环境对照，不再以 claim 为系统级为由排除。以下原文仅作历史留档；现行定义与执行按 ADR-122。

- **状态**：**已定案：不做**（已被 2026-12-17 ADR-122 废止）。owner 2026-11-28 明确「Standard MAPPO 我之前是问你要不要做」，即授权由本 agent 研判；结论 = **不纳入实验矩阵**。
- **⚠️ 2026-11-29 口径更新（ADR-099）**：本条「真缺口 = peak（5/5 集 >1180）」的表述随 1180 退役失效；结论「不做 Standard MAPPO」不变，理由以「claim 是系统级、不承载算法级增量」为准。
- **理由（四条，按权重）**：
  1. **claim 是系统级的**：ADR-096 后 claim = 相对 **Tube MPC** 的编队指标收益 + 达标口径，**不主张"我方 MAPPO 构造优于标准 MAPPO"**这类算法级增量 ⇒ 该基线不承载任何 claim。
  2. **定义陷阱**：本方法的动作是规则层之上的残差调制（ADR-013/065）。"Standard MAPPO"只有两种落法——**去掉规则层**（= 档位级动作空间路线，ADR-065 的另一支、ADR-067 挂起项，**是另一条方法线，不是基线**）或**保留规则层只去编队观测/奖励**（= 消融，ADR-042/096 明确不进主表，最多 Appendix）。
  3. **成本**：一个完整训练窗（R6：20 集 × 31500 步，按 seed 报；ADR-095 正式窗量级 ≈6 元/4 h per seed）⇒ 5 seed ≈30 元 / 2 天量级，且须重走 §0.8.2 六问 + 红线 1。
  4. **不解决真缺口**：当前缺口是 peak（5/5 集 >1180），加任何基线都不改变这个数。
- **何时应重开**：若将来要写"算法/构造级增量"主张，须先**写死"标准"的定义**（同 env / 同动作空间 / 同观测）、给出预算批复、另立 ADR；届时再开。文献惯例参考 `LITERATURE_FINDINGS.md` §13.7（Hu2026 用 MATD3/MADDPG/MAPPO/MASAC、Song2026 用 Standard MAPPO——都是"同族算法"基线，前提是它们的动作空间不依赖规则层）。
- **相关**：ADR-042 / ADR-096（claim 与主表行定义）；ADR-065 / ADR-067（档位级路线）；§0.3（本行结案）。

## ADR-099 主判据 peak 目标 1180 退役：统一为 ≤1500 kN 安全线；peak 不再作为卖点 - 2026-11-29

- **状态**：✅ **owner 2026-11-29 拍板，立即生效**。原话要点：「1180同步到文档 <= 1500kN」「peak 不是卖点」。
- **决策（三条）**：
  1. **1180 kN 目标退役**：`peak ≤1180 kN` 不再作为主判据、目标线或缺口口径。现行主判据的 peak 项统一为 **`peak ≤1500 kN`（安全线）**；`band ≥90%`、零穿透保留。ADR-071 的四条判据自此收敛为三条（peak ≤1500 / band ≥90% / 零穿透），ATP 仍为观测指标。
  2. **peak 不作卖点**：车钩力/peak 只作**安全约束与达成记录**，不进入 claim、不作对比胜出主张、不作主表卖点；主 claim 仍为「相对 Tube MPC 的编队指标收益 + 达标口径」（ADR-042/096）。2026-11-13「两个卖点 = 协同 + 车钩力」中的车钩力一条**退役**，只保留协同/编队指标。
  3. **历史不回改**：ADR-071、ADR-097、ADR-098、`DIAGNOSTICS` §19.93.* 等历史正文保留原文；本条登记其 1180 口径状态，诊断侧新增 §19.94 说明读法。凡引用旧文中的「>1180」只可读作相对峰值描述，**不得**读作「未达标」；只有 `>1500` 才是安全线破线。
- **依据**：owner 2026-11-29 直接拍板。1180 原为 ADR-071 以 Wang2023 −8.93% 相对改善作用于当时基线（1294 kN）的**内部目标**，不是文献硬标准；本项目 claim 是系统级编队指标（ADR-096/098），peak 只承载安全约束。ADR-098 的结论（不做 Standard MAPPO）不变，但其「真缺口=peak 5/5 >1180」的表述随本条失效——peak 不再是缺口，理由回到「claim 是系统级、不承载算法级增量」。
- **影响面（本次同步）**：`PROJECT_PIPELINE.md` §0.1/§0.5/§0.8.4；`RESEARCH_POSITIONING.md` §1.6；`LITERATURE_FINDINGS.md` §11.1 的 Wang2023 锚注；`DIAGNOSTICS_2026-11.md` 新增 §19.94；ADR-071/097/098 加状态指针。历史日志与旧报告不改。
- **不做**：不重跑任何实验、不改任何产物、不把 1180 替换成另一个自造目标；不因本条改变物理、阈值、入口或评估协议。
- **相关**：ADR-042（claim 靶子）/ ADR-071（1180 原锚）/ ADR-096（对照行出清）/ ADR-097（协议定稿）/ ADR-098（Standard MAPPO 不做）。

## ADR-100 P2 与列距 ±5% 收口：H3 保留为小劣化结论（ep15 复跑 +13.3%）；±5% 不作主 claim 门 - 2026-11-30

- **状态**：✅ **agent 依据文献与诊断定案，立即生效**。owner 2026-11-30 明确：「这些不是我定的，是你读完文献之后你自己定的」⇒ 本条不再把技术判断推回 owner；owner 的权限保留在预算/方向层，不在这些口径细节上。2026-11-30 ep15 留出段复跑后，决策一的 H3 措辞更新为「小劣化」。
- **决策一（P2）**：H3 保留，但改述为**小劣化结论**——「域外零微调下，安全后果量保持（peak 1346 ≤1500、band=1.0、零穿透），列距 +13.3%（34.16 vs 30.14 m）、峰值 +1.8%；不主张泛化性能保持，也不再写「显著劣化」」。旧 ckpt 的 +67.4% 保留为历史对照（ckpt-specific），不再代表当前方法。
- **决策二（列距 ±5%）**：`spacing ±5%` **不作主 claim 的过门项**。它只作 Hu2026 的稳态对照，用来在 H3 里说明「留出段不在 ±5% 带内」；主 claim 仍是相对 Tube MPC 的编队指标收益 + 安全门（peak ≤1500 / band ≥90% / 零穿透）。`velocity ±2%` 同样降为描述性对照，不单独作过门。
- **决策三（w20 checkpoint）**：采用 **ep15**，弃 **ep20（last）**；不再开 peak 窗口。依据 = 2026-11-30 23 集评估：ep15 固定 60 peak 1253.3、随机 5 集 max 1403、band 0.998、零穿透；ep20 固定 60 1354.6、随机 max 1442、gap 31.5，均差于 ep15。peak 只作安全线（ADR-099），不是卖点。
- **依据（一手）**：① P2 材料 = `DIAGNOSTICS` §19.93.4（旧 ckpt：gap 34.58→57.89 m，+67.4%，5/5 同向；peak +0.3%、band 1.0、零穿透；H2 +31%）+ §19.95.1（ep15 复跑：gap 30.14→34.16 m，+13.3%；peak 1322→1346，+1.8%；band 1.0、零穿透）；② 文献 = `LITERATURE_FINDINGS` §13.8（无「劣化有界」阈值；±5%/±2% 是 Hu2026 稳态耦合判据，不是泛化界）；③ ±5% 数值 = 5%×`d_eff=128.7 m` ⇒ 6.4 m，新 ep15 训练段 30.1 m（4.7×）、留出段 34.16 m（5.3×）；旧 ckpt 留出段 57.9 m（9×）；④ w20 读数 = 本 ADR 决策三 / `DIAGNOSTICS` §19.95。
- **不再做的事**：不再把 P2/±5% 列为「待 owner 拍板」；不再开 peak 窗口；不再写「泛化性能保持」；不再用 5% 判主 claim 通过/不通过。
- **验证（已执行）**：2026-11-30 ep15 留出段 5 集（同 P1 协议，本地零云费）已完成，读数追加 `DIAGNOSTICS` §19.95.1：gap 34.16 m（+13.3% vs 训练 30.14）、peak 1346（+1.8%）、band 1.0、零穿透；旧 ckpt 的 +67.4% 是 ckpt-specific。H3 改述为「小劣化/可接受代价」，不主张保持，也不再写「显著劣化」；±5% 仍不作门（34.16 vs 6.4 m）。
- **相关**：ADR-042 / ADR-096（claim 与主表）/ ADR-097（协议）/ ADR-099（peak 只作安全线）/ `DIAGNOSTICS` §19.93.4 / §19.95 / §19.95.1。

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
