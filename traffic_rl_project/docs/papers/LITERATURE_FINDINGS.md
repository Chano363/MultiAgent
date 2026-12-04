---
title: 文献讨论成果（逐篇证据 + 指标口径 + 防追尾机制 + ATP 诚实边界）
date: 2026-10-12
status: active
owner: Owner + Agent
supersedes: 无（新建；`docs/RESEARCH_POSITIONING.md` §1.7 的「机制对照」「指标术语对齐」两小节正文迁入本文件并扩写，原位留指针）
---



> **角色**：文献讨论的**证据层**——每条结论都带本地文件与行号，可逐行复核。  
> **分工**：立论**结论**（能说到哪一步、怎么写进论文）以 [`RESEARCH_POSITIONING.md`](../RESEARCH_POSITIONING.md) §1.2 / §1.5 / §1.6 / §1.7 为准；本文件只回答"**依据是什么、在哪一行、方向别写反**"。两者冲突时以立论文档为准。  
> **何时读**：写 Related Work / 安全章节 / 指标表 / 评估图表标签前；核对某条文献结论的原始出处时；写 Introduction 的 GAP 段或回应"前人不足"时先看 §七（原文 + 中译 + 行号）。

## 目录

- [一、来源分级（读本文每一行的前提）](#一来源分级读本文每一行的前提)
- [二、指标术语对照（项目指标 → 论文用词 → 行号 → 方向）](#二指标术语对照项目指标--论文用词--行号--方向)
- [三、同类型论文的防追尾机制对照](#三同类型论文的防追尾机制对照)
- [四、ATP 诚实边界的证据链（代码锚 + 修复方案）](#四atp-诚实边界的证据链代码锚--修复方案)
- [五、论文可写的安全证据清单](#五论文可写的安全证据清单)
- [六、其余文献结论：只给指针，不复制](#六其余文献结论只给指针不复制)
- [七、核心文献结论处的不足（原文 + 中译 + 行号）](#七核心文献结论处的不足原文--中译--行号)
- [八、阈值口径与降峰杠杆](#八阈值口径与降峰杠杆2026-11-12-二轮在线检索)
- [九、编队类文献的参考速度怎么定](#九编队类文献的参考速度怎么定2026-11-12-三轮检索)
- [十、与验证台账的分工（写文档前先看这张表）](#十与验证台账的分工写文档前先看这张表)
- [十一、W4 六连败后的文献对标复盘](#十一w4-六连败后的文献对标复盘2026-11-17-litcheck--两篇-wang-文全文细读)
- [十二、W4-v21 退化归因的对症文献对标](#十二w4-v21-退化归因的对症文献对标2026-11-18-检索)
- [十三、领域对比维度横向表（2026-11-19 一手全文抽取）](#十三领域对比维度横向表2026-11-19-一手全文抽取)

---

## 一、来源分级（读本文每一行的前提）

每条结论标注来源等级，**等级不同，可写进论文的强度不同**。

| 等级    | 含义                                                  | 标记          | 写进论文的强度                                               |
| :---- | :-------------------------------------------------- | :---------- | :---------------------------------------------------- |
| **P** | 本地文献原文，已定位到 `文件:行号`，可逐行打开复核                         | `[P 文件:行号]` | 可直接引述（引号或转述均可）                                        |
| **W** | **在线原文 / 摘要 / 表格**，可复核 URL，**无本地全文**（2026-11-12 新增） | `[W URL]`   | 只能引**已在该页读到**的句子或表内数字；**禁止**据摘要推断全文结论，**禁止**写 `文件:行号` |
| **C** | 本项目代码/配置的实现事实，已定位到代码锚                               | `[C 路径:行号]` | 只能写"我们实现为…"，**不是**文献贡献                                |
| **I** | 由 P/C 推出的判断，文献未明写                                   | `[I]`       | **必须**在论文里标为讨论/推测，**禁止**写成文献结论                        |

三条纪律：

1. **P 未核实 = 不许用**。Grep 无命中时改用 Glob/LS 列目录确认，再下"不存在"的结论（PDF 提取文本会断词，如 `indica-tor`，须用宽松正则 + 读上下文）。
2. **C 不冒充 P**。ATP 分层、四条自辩、缺口描述全是本项目实现与判断，不是任何论文的结论。
3. **I 不冒充 C/P**。本文所有 `[I]` 条目在论文里只能进 Discussion / Limitations / Future Work。
4. **W 不冒充 P**（2026-11-12 加）。在线检索页只能支撑"该页写明了这句话/这个数"；**不得**据此声称读过全文，不得写行号，也不得把摘要里的一句推广成该文的结论。W 级条目一律登记在 `REFERENCE_INDEX.md` §阈值组追加组。

|                                                           |                                                                        |
| --------------------------------------------------------- | ---------------------------------------------------------------------- |
| **本轮一次关键复核（P 级，2026-10-12）**：全库 \`docs/papers/\*\*/\*.txt | *.md`检索`safety violation rate\` = **0 命中** ⇒ 该词**不是任何本地文献用词**，属自造词，禁用。 |

---

## 二、指标术语对照（项目指标 → 论文用词 → 行号 → 方向）

> 用途：写指标表、图表轴标签、Related Work 用词时**对齐文献原词**，不自造词。  
> ⚠️ **方向列不能写反**——`1/TTC`、`TET`、`TIT` 三个都是**越小越安全**，直觉上容易记成"越大越安全"。

| 本项目指标    | 文献原词（英文）                              | 一手出处                                                                                                                        | 方向（好在哪边）                                                                      |
| :------- | :------------------------------------ | :-------------------------------------------------------------------------------------------------------------------------- | :---------------------------------------------------------------------------- |
| 列距误差     | `spacing error`                       | Guo2025 `:43`（−8.3%）、Hu2026 `:1234`（±5% 达标）、Song2026 `:78`（收敛 0.66 m）                                                       | 越小越好                                                                          |
| 保持安全距离   | `safe distance`                       | Guo2025 `:63`、`:569`；Hu2026 `:189`                                                                                          | 保持即可                                                                          |
| 不碰撞      | `collision avoidance`（写成**约束**，非指标）   | Hu2026 `:566`                                                                                                               | 满足即可（0 违反）                                                                    |
| 速度误差     | `velocity error`                      | Hu2026 `:1234`（±2% 达标）；Song2026 `:78`（0.44 m/s）                                                                             | 越小越好                                                                          |
| 车头时距     | `time headway` / 可变车头时距 `VTH`         | Guo2025 `:262`、`:368`                                                                                                       | — （策略参数）                                                                      |
| 碰撞风险     | `TTC` / `1/TTC`                       | Guo2025 `:832`（"critical safety indicator"）、`:834`（**higher 1/TTC = 风险更高**）、`:840`（临界阈值 = **3 s**，取自 Yuanzheng et al. 2023） | **1/TTC 越小越安全**；TTC 越大越安全                                                     |
| 暴露型碰撞时间  | `TET`（time-exposed TTC）               | Guo2025 `:1105-1125`（表 6）、`:1147-1153`                                                                                      | **越小越安全**（`:1152-1153`："higher TIT and TET … potentially compromised safety"） |
| 积分型碰撞时间  | `TIT`（time-integrated TTC）            | 同上                                                                                                                          | **越小越安全**                                                                     |
| 车钩力      | `coupler force (kN)`（本项目口径 = **断面力**） | 本地编队类文献**无同类多列车钩指标** `[I]`                                                                                                  | ≤ 1000 kN（硬底线，[ADR-018](../logs/decisions/DECISIONS.md)）                      |
| ATP 触发次数 | 无对应词（本项目主表安全指标）                       | 实现键 `safety_events` `[C]`                                                                                                   | **越少越好**；= 控制失败次数（[§1.7](../RESEARCH_POSITIONING.md)）                         |

**用词裁定（已定稿，勿再议）**：

- 主表安全指标 = **ATP 触发次数**（`safety_events`）。
- 通称"安全违约（列距 < 5 m）" = `constraint violation`，**仅用于历史图表**，不进主表。
- 自造词「**追尾步数**」已从评估与图表删除（根因：2026-09 的决策只落在被 ADR-022 删除的旧入口，现行入口已补）→ 见 [`DIAGNOSTICS_2026-10.md`](../logs/diagnostics/DIAGNOSTICS_2026-10.md)「指标口径修复-2026-10-12」。
- 评估打印标签统一：车钩超限 / ATP 触发次数 / 空气制动步 / 速度带内占比 / 列距误差·最小列距（= spacing error / min spacing）。
- 训练进度行 `pkCpl/viol/band` 是**日志缩写**，不进主表、不进论文。

---

## 三、同类型论文的防追尾机制对照

> 用途：回答"同行怎么防追尾、我们的保证属于哪一档、论文怎么写才不失真"。  
> 分级只看**保证强度**（有无数学/优化层硬约束），不看新旧。

### 3.1 总表

| 论文                     | 机制                                                              | 保证强度                          | 一手出处                                                                                                        |
| :--------------------- | :-------------------------------------------------------------- | :---------------------------- | :---------------------------------------------------------------------------------------------------------- |
| Li2024                 | CBF + CLF，安全约束经 QP 求解                                           | **硬**，有数学证明                   | `Li2024_CBF_fulltext.txt:82-90`（CBF/CLF→QP）、`:166-168`（**Definition 4 Forward Invariant Set**）              |
| Li2025                 | 高阶 CBF（HOCBF），同族方法                                              | **硬**，有数学证明                   | `Li2025_HOCBF_fulltext.txt:1-3`（题名：High Order Control Barrier Functions）                                    |
| Song2026               | Tube-MPC：鲁棒管束 + 严格间距约束进优化器                                      | **硬**，有界                      | `Song2026_TubeMPC_fulltext.txt:77-79`（spacing 收敛 0.66 m、speed 0.44 m/s）                                     |
| Hu2026                 | 安全距离进 reward 与约束，`collision avoidance` 作评价                      | **软**                         | `Hu2026_PMMASAC_fulltext.txt:189`、`:369-372`、`:566`、`:1234`                                                 |
| Guo2025                | 可变车头时距（VTH）共识 + 1/TTC、TET、TIT 指标证据                              | **软**（指标证据）                   | `Guo2025_MARL_PlatoonConsensus.txt:262`、`:832-848`、`:1105-1153`                                             |
| Zhang2021              | APF 势场**写进奖励**                                                  | **软**                         | `Zhang2021_MADRL_TrainPlatoon.txt:152-158`                                                                  |
| Wang2025（CCDC，多列 DMPC） | 追踪间隔 `D_i ≥ D_min` **进 MPC 硬约束**；车钩力同样进硬约束 `\|f_in\| ≤ 2000 kN` | **硬**（优化层约束，无稳定性证明章节）         | `Wang2025_CCDC_DMPC_VC_HeavyHaul_fulltext.txt:443-453`（12e/12f）、`:404-407`（"both are the hard constraints"） |
| Ma2025（ITSC，多列 MARL）   | 最小间隔按相对制动距离算 + **双层安全：安全保护曲线定动作范围 + 动作掩码**；越限另有罚项 Θ             | **半硬**（动作级过滤，信号安全口径；**无车钩力**） | `Ma2025_MADDPG_HeavyHaulGroup_fulltext.txt:565-576`（dual-layer safety）、`:530-534`（奖励与罚项）                    |

### 3.2 分篇要点

**Li2024（CBF/CLF+QP）** — 硬保证的样板。CBF 处理安全、CLF 处理指数稳定，两者合起来把带约束最优控制**化成 QP**（`:82-90`），安全性由 **Forward Invariant Set**（前向不变性，`:166-168`）给出数学背书：只要初始状态在安全集内，之后永远在安全集内。

**Li2025（HOCBF）** — Li2024 同族（高阶版本），处理相对速度/高阶状态约束更自然。**注意**：这是同一研究线的后续，引用时不要当成两个独立证据源。

**Song2026（Tube-MPC）** — 硬保证的另一条路：用"管"包住不确定扰动，优化器里写死严格间距约束，闭环误差有界。实测收敛到 spacing 0.66 m / speed 0.44 m/s（`:77-79`）。**这是唯一"含车钩力约束"的多列工作**，引用边界见 §1.2 + ADR-030。

**Hu2026（MARL 虚拟耦合）** — 安全靠 reward 项 + 约束表达，`collision avoidance` 只作为评价语（`:566`）。达标判据写作 `spacing error within ±5%` + `velocity error within ±2%`（`:1234`）——**这个 ±5% 可以直接借来当我们的达标阈值口径**。

**Guo2025（MARL 编队）** — 用 VTH 共识（`:262`）维持间距，安全**证据**用 1/TTC + TET + TIT（不是硬约束）。三个方向都要记住：`:834` 明确 higher 1/TTC = 风险高；`:1152-1153` 明确 higher TET/TIT = 安全性受损；`:840` 临界 TTC 阈值 = 3 s。

**Zhang2021（APF 势场）** — 势场**写进奖励**（`:152-158`）提供先验。**本项目已判"生搬硬套"并禁用**，理由：对方场景 = 地铁平直 / 单质点 / 忽略车钩力 / 无坡度，可自由正负加速；本项目 = 朔黄长大下坡 + 循环制动，向下可制动、向上无牵引。出处见 [DECISIONS.md:98](../logs/decisions/DECISIONS.md)、[DIAGNOSTICS\_2026-08.md:209-213](../logs/diagnostics/DIAGNOSTICS_2026-08.md)。

### 3.3 我们的定位（结论指针）

层2 + 层3 **比 MARL 同行硬**，**比 CBF 类少一个数学证明** ⇒ 论文写法 = 工程硬保证（ATP 不可释放 + 零穿透断言）+ TTC/TET 可比指标，**CBF 列 future work**（`safety_layer.py` 已预留接口，不占正文）。立论结论以 [§1.7](../RESEARCH_POSITIONING.md) 为准。

> **⚠️ 2026-10-20 限定（C-LIT-05 全文核验后）**："比 MARL 同行硬"**不能对 Ma2025 说**——Ma2025 已有动作掩码 + 安全保护曲线（信号级动作过滤）。可主张的差异只在**保证对象**：我方 `enforce_coupler` 硬约束的是**车钩力（物理量，≤1000 kN）**，Ma2025 的掩码只约束速度/间距（其单质点模型无车钩力）。因此"硬保证通道"这条 delta 必须写成"**车钩力**硬保证"，不得写成"只有我们有硬机制"。

---

## 四、ATP 诚实边界的证据链（代码锚 + 修复方案）

> §1.7 给**逐字口径**（论文里能怎么写）；本节给**证据链**（为什么只能这么写、改哪一行、改完能升级到什么口径）。  
> 四层分工（层0 RL 定策 / 层1 ETCS 规则前瞻 / 层2 EBI 硬介入 / 层3 事后断言）与"编队不能只靠 ATP 的四条"见 [§1.7](../RESEARCH_POSITIONING.md)，此处不复制。

### 4.1 缺口 1：`d_safe` 隐含"前车不减速"

- **代码锚** `[C]`：`src/environments/train_fleet_env.py::_atp_safe_gap` 里 `EbdTarget(speed_mps=lead_v)` —— 安全距离曲线的**目标速度取前车当前速度**。
- **含义** `[I]`：EP 曲线按"前车保持当前速度"生成 ⇒ 只要前车真不减速（或只缓减速），本车就有足够距离；**前车紧急制动时，该曲线不构成保证**。
- **修前口径（只能这么写）**："对前车**保持速度 / 缓减速**安全"。
- **修法**：目标速度改 `max(lead_v − a_assumed·t, 0)`，`a_assumed` 用已标定实测紧急减速度 **0.38–0.43 m/s²**（最保守可取 0）。
- **修后口径（才能这么写）**："对前车**紧急制动**安全"。

### 4.2 配套缺口 2：只有位置–速度曲线，没有 closing-rate 监督

- 现状 `[C]`：ETCS 层只看"本车位置相对目标距离曲线"，不看**相对速度**。
- 后果 `[I]`：两车快速接近但尚未越线时，无任何提前动作。
- 建议：补 **1/TTC 阈值触发 service brake**（阈值可对标 Guo2025 `:840` 的 3 s；方向 = 1/TTC 越小越安全，触发逻辑别写反）。

### 4.3 影响面与时机（⚠️ 待拍板）

- 修缺口 + 补 TTC/TET **会改变 ATP 触发次数** ⇒ 历史评估数值不再严格可比。
- ⇒ 宜在 **1400 ep × 5 seed 主训练开跑前**一次性切干净口径。
- 状态：🟡 **待用户拍板**（截至 2026-10-12 未决）。

---

## 五、论文可写的安全证据清单

> 每条 = 指标 + **方向** + 口径来源。方向写反 = 结论反了，故单列一栏。

| 证据        | 口径 / 阈值                                | 方向                  | 出处                                                                                               |
| :-------- | :------------------------------------- | :------------------ | :----------------------------------------------------------------------------------------------- |
| ATP 触发次数  | `safety_events`（主表安全指标）                | **越少越好** = 控制失败次数越少 | [§1.7](../RESEARCH_POSITIONING.md) `[C]`                                                         |
| 零穿透断言     | `assert rear_end_steps == 0`（非 0 该行作废） | 必须为 0               | [§1.7](../RESEARCH_POSITIONING.md) `[C]`                                                         |
| 断面车钩力     | ≤ **1000 kN** 硬底线                      | **越小越安全**，破线 = 失败   | [ADR-018](../logs/decisions/DECISIONS.md)（口径）、[ADR-011](../logs/decisions/DECISIONS.md)（MT-2 统一） |
| 列距误差      | `spacing error`，可借 Hu2026 的 **±5%** 达标 | 越小越好                | `Hu2026_PMMASAC_fulltext.txt:1234`                                                               |
| 最小列距      | `min spacing`                          | 越大越好                | 本项目评估字段 `[C]`                                                                                    |
| 速度带内占比    | `band`（速度带一致）                          | 越大越好                | 本项目评估字段 `[C]`                                                                                    |
| 碰撞风险      | `1/TTC`，临界阈值 **3 s**                   | **越小越安全**           | `Guo2025:834`、`:840`                                                                             |
| 暴露/积分碰撞时间 | `TET` / `TIT`                          | **越小越安全**           | `Guo2025:1152-1153`                                                                              |
| 速度误差      | `velocity error`（可借 ±2%）               | 越小越好                | `Hu2026:1234`                                                                                    |

**归因铁律**：安全**不归功 MARL**（ADR-014/021）。MARL 拿"少触发、少超限"，ATP 拿"最后一道不失守"。

---

## 六、其余文献结论：只给指针，不复制

> 这些结论**已有权威出处**，本文件不再复制正文（复制 = 双份登记必然漂移）。查原文走下表。

| 主题                                                      | 去哪读                                                                                                                             |
| :------------------------------------------------------ | :------------------------------------------------------------------------------------------------------------------------------ |
| 车钩力入模的文献空白边界（哪些工作确实忽略了车钩力、哪些没有）                         | [`RESEARCH_POSITIONING.md`](../RESEARCH_POSITIONING.md) §1.2 + ADR-030                                                          |
| 车钩力定位（硬安全层 + 观测上下文 + 受控超限项）                             | `RESEARCH_POSITIONING.md` §1.6 + ADR-014 / ADR-021                                                                              |
| 车钩统一 MT-2（QKX100 移除）                                    | ADR-011                                                                                                                         |
| 指标口径 = 断面力（非每车净力）                                       | ADR-018                                                                                                                         |
| APF 势场禁用（"生搬硬套"判定全文）                                    | [DECISIONS.md:98](../logs/decisions/DECISIONS.md)、[DIAGNOSTICS\_2026-08.md:209-213](../logs/diagnostics/DIAGNOSTICS_2026-08.md) |
| ETCS 制动曲线（EBI/SBI 单调表 + searchsorted）来源 = ERA 2020      | [`REFERENCE_INDEX.md:67`](../REFERENCE_INDEX.md)                                                                                |
| 最短充风 222 s 的出处与 `ab_min_refill_s` 落地                    | [`REFERENCE_INDEX.md:29`](../REFERENCE_INDEX.md)、`:144`；Zhang2024 `:250-255` / `:287-295`（式 (9) `t_{b,j+1} − t_{r,j} ≥ T_a`）    |
| `ab_min_hold_s` 文献检索**负结果**（全文/规章/实测均无可用出处 ⇒ 默认 0.0；**边界：只否证"AB 最短保持时长"这一个参数，不等于"缓解/施加时序无锚"，见下行**）    | [`DIAGNOSTICS_2026-10.md`](../logs/diagnostics/DIAGNOSTICS_2026-10.md)「检索-2026-10-01」                                           |
| **缓解/施加时序的实车规程锚**（2026-11-19 核查补录，与上行**不同参数**，不推翻上行）：赵紫宁2022 循环制动关键节点操纵要求 =「尽量在**缓坡段**缓解；缓解时**逐渐增大电制动力并保持 50 s 以上**；缓解后再缓慢调整电制力至目标值」，量化实现为「缓解点前后各约 600 m 保持电制力不变」；另 Ma2025 约束 (14) AB 施加期间电制动必须并发、(17) 缸压衰减期速度不得低于最小缓解门限、(18)–(19) 施加/缓解时机参数 | 一手：`01_coupler_physics/Zhao2022_AirBrakeRefinedModeling_Optimization_fulltext.txt:2829-2839`、`:2851-2856`（信息卡 `..._Optimization.md:339/345`）；`03_formation/Ma2025_MADDPG_HeavyHaulGroup_fulltext.txt:401-418`。机制层结论 → ADR-074 附段三 P1/P2′ |
| MPC 对比 = 同仿真器/环境/坡度数据/调参力度（ADR-037 废止逐线重标定 Regime A 协议） | ADR-037、ADR-022（`NMPCController` 唯一基线）                                                                                          |
| 训练/评估/总训练量三条时域不可混                                       | ADR-017                                                                                                                         |
| 文献 → 技术点 → 本地文件的速查表                                     | [`REFERENCE_INDEX.md`](../REFERENCE_INDEX.md)                                                                                   |
| 文献全清单（题名 / DOI / 用途）                                    | [`docs/papers/README.md`](README.md)                                                                                            |

---

## 七、核心文献结论处的不足（原文 + 中译 + 行号）

> **用途**：写 Introduction / Related Work 的 GAP 段、回应"前人不足"质疑、对照论文 Limitations 时，按行引用。  
> **读表前提**：来源分级（P/C/I）与三条纪律见本文 §一；立论措辞只认 [`RESEARCH_POSITIONING.md`](../RESEARCH_POSITIONING.md) §1.2，事实措辞只认 [`CLAIM_LEDGER.yaml`](../CLAIM_LEDGER.yaml)。  
> **两类不足必须分清**：
>
> - **自陈** = 作者在结论 / future work 里自己写下的局限 → 可引为 "the authors acknowledge / 原文自陈"。
> - **全文核实** = 作者未写、我方据全文核读得出（如"奖励与观测均不含车钩力"）→ 论文里只写**可核事实**，**禁止**写"作者忽视/未意识到车钩力"。  
>   **原文保真**：英文按本地提取文本逐词照录（PDF 断词、合并词已还原空格，未改字词）；中文文献为 PDF 提取文本，**已去字间空格，未改字词**；长引文用 `…` 明确省略。  
>   **禁**：写"首次/首创"，禁"文献都忽略"，否定命题一律写"据系统检索未见"（覆盖敞口见 [`NEGATIVE_SEARCH_2026-10-20.md`](../logs/verification/NEGATIVE_SEARCH_2026-10-20.md)）。


### 7.1 英文文献（原文 + 中译）

| # | 文献（本地文件） | 结论主张（要点） | 结论处的不足：英文原文 | 中文翻译 | 类型 | 证据（文件:行号） |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | **Song2026 MAPPO**（群组 MAPPO，C-LIT-02）`03_formation/Song2026_MAPPO_fulltext.txt` | 全数据驱动框架在安全、速度同步、能耗、平稳性上显著优于传统方法（结论 1–3 条） | 结论段**无任何 limitation / future work 陈述**。全文核实（决策目标）："The total reward r<sub>t</sub><sup>i</sup> for agent i at time t is defined as the weighted sum of three sub-reward terms: cooperative tracking, safety potential field guidance, and operational energy efficiency."；观测："o<sub>i</sub><sup>t</sup> = [v<sub>i</sub>(t), a<sub>i</sub>(t), Δv<sub>i,i−1</sub>(t), Δs<sub>i,i−1</sub>(t), e<sub>v,i</sub>(t), φ(s<sub>i</sub>(t))]" | 「智能体 i 在时刻 t 的总奖励定义为其三项子奖励的加权和：协同跟踪、安全势场引导与运行能耗。」；「第 i 个智能体的局部观测 = [本车速度、加速度、与前车相对速度、与前车相对间距、速度误差、线路特征]」 | 全文核实（无自陈） | `:1533-1558`（结论）、`:356-364`（奖励）、`:233-243`（观测）、`:1376-1379`（车钩力仅作评价） |
| 2 | **Wang2025 CCDC DMPC**（多列虚拟耦合，C-LIT-04）`03_formation/Wang2025_CCDC_DMPC_VC_HeavyHaul_fulltext.txt` | 多列 DMPC 达同速度、最小追踪间隔、最小列内力与能耗；随机扰动下仍有效 | "It will be our future work to further consider the highly nonlinear operation process of heavy-haul trains, and to propose a virtual coupling strategy that is more suitable for the cooperative operation of HHT group with long formations." | 「进一步考虑重载列车高度非线性的运行过程，并提出更适合长编组重载列车群组协同运行的虚拟耦合策略，将是我们未来的工作。」 | 自陈（future work） | `:751-767`（结论全段） |
| 3 | **Ma2025 GO-MADDPG**（多列车组 MARL，C-LIT-05）`03_formation/Ma2025_MADDPG_HeavyHaulGroup_fulltext.txt` | MIQP 参考速度 + 改进 MARL 给出各车驾驶曲线，3 列仿真验证有效可行 | "Future research will focus on the integrated rescheduling of timetables and collaborative optimization of speed curves for train groups, aiming to eliminate the hierarchical architecture between these two aspects and enhance the overall operational efficiency of heavy-haul railways."（全文为单质点动力学，结论与 future work **均未涉车钩力**） | 「未来研究将聚焦时刻表重排与群组速度曲线协同优化的一体化，以消除两者之间的分层架构，提升重载铁路整体运行效率。」 | 自陈（future work）+ 全文核实（单质点） | `:689-708`（结论）、`:339-345`、`:365-372`（单质点动力学） |
| 4 | **Guo2025 LSTM-MAPPO 车队共识**`03_formation/Guo2025_MARL_PlatoonConsensus.txt` | MARL + 共识控制维持编队内部一致性与对外部车的耦合关系；间距误差 −8.3% | "While the LSTM-MAPPO framework enhances platoon coordination, three limitations persist: first, homogeneous assumptions misrepresent mixed fleets. Second, V2X uncertainties degrade decision synchronization. Third, labeled data dependency limits scenario generalization." | 「尽管 LSTM-MAPPO 框架提升了编队协同，但仍有三点局限：其一，同质化假设无法刻画混合车队；其二，V2X 不确定性会削弱决策同步；其三，对标注数据的依赖限制了场景泛化。」 | 自陈（limitations） | `:1201-1232`（结论与未来工作段） |
| 5 | **Hu2026 PM-MASAC**（高铁虚拟编组 MARL）`03_formation/Hu2026_PMMASAC_fulltext.txt` | Mamba 增强状态表征 + CTDE，在跟踪精度、舒适性、稳态间距合规上优于 MASAC/MADDPG/MATD3 | "In terms of simulation environment modeling for data-driven training, future research could be extended in two directions. First, adopting a multi-mass model that captures inertial effects between carriages to enable finer motion control. Second, moving beyond simulation-based modeling to directly leverage real train operational data for training agents and learning control policies." | 「在面向数据驱动训练的仿真环境建模方面，未来研究可从两个方向扩展：其一，采用能够刻画车厢间惯性效应的多质点模型，以实现更精细的运动控制；其二，超越基于仿真的建模，直接利用真实列车运行数据训练智能体并学习控制策略。」 | 自陈（future work；即承认现模型不含车厢间惯性/车钩力） | `:1769-1804`（结论全段） |
| 6 | **Li2024 CBF/CLF-QP**（虚拟耦合安全控制）`03_formation/Li2024_CBF_fulltext.txt` | CBF + CLF 化约束优化为 QP，两车 VC 可达期望间距并保证安全 | "Future work will extend the proposed control method to more complex scenarios in the VC, such as the convoy entering or leaving the station, unexpected braking by the leader, as well as other realistic line profiles. …"（安全保证对象 = 相对距离，无车钩力） | 「未来工作将把所提控制方法扩展到虚拟编组中更复杂的场景，例如编队进站或出站、前车意外制动，以及其他真实线路纵断面。……」 | 自陈（future work） | `:647-654` |
| 7 | **Zhang2024 DQN 循环制动**（长大下坡，C-LIT-08）`02_rl/Zhang2024_DQN_CyclicBraking_Downhill.txt` | DQN + 优先经验回放生成满足约束的速度曲线，为长大下坡循环制动提供参考 | 模型层："In this study, the interaction forces between the cars are not taken into account when calculating the additional resistance."；自陈层："However, during the research phase, we failed to comprehensively consider all environmental factors that could affect braking effectiveness. In particular, weather conditions (such as temperature, humidity and wind speed), track conditions (such as track flatness and friction coefficient) and variations in train load were not within the scope of our research." | 「本研究在计算附加阻力时未考虑车辆之间的相互作用力。」；「然而在研究阶段，我们未能全面考虑所有可能影响制动效果的环境因素。特别是天气条件（温度、湿度、风速）、线路条件（轨道平顺性与摩擦系数）以及列车载荷变化，均不在本研究范围内。」 | 自陈（模型假设 + limitation） | `:151-156`（模型）、`:1007-1039`（结论与不足） |
| 8 | **Zhang2024 Q-Learning 循环制动**`02_rl/Zhang2024_QLearning_fulltext.txt` | 有限 Q 表 + 状态离散化，最小空走距离/最大效率的循环制动策略 | "During the operation of heavy haul trains, various factors such as track gradient, train formation, and on-board mass exert diverse forces on each train. However, in this study, the forces of the interactions between carriages were not considered in the calculation of additional resistance."；未来工作："the impacts of other environmental factors … should be further explored—for example, considering different weather conditions, track conditions, or train load conditions" | 「重载列车运行中，线路坡度、编组方式与车辆自重等因素会对列车施加多种作用力。然而本研究中，在计算附加阻力时未考虑车厢之间的相互作用力。」；「未来应进一步研究其他环境因素对循环空气制动方法的影响，例如不同天气条件、线路条件或列车载荷条件。」 | 自陈（模型假设 + future work） | `:128-133`、`:713-738` |
| 9 | **Wang2026 分层 RL**（单列重载长距离，C-LIT-03）`02_rl/Wang2026_hierRL_fulltext.txt` | 事件驱动任务分解 + D3QN 子策略，车钩力限制在 1100 kN，收敛回合数较全局训练提升近 40% | "However, more substantial environmental variations may still require retraining or online fine-tuning, which will be investigated in future work. Future research directions include extending this framework to heterogeneous multi-locomotive coordination scenarios and designing more scenario-specific tasks to achieve efficient parallel optimization." | 「然而，更显著的环境变化仍可能需要重新训练或在线微调，这将在未来工作中研究。未来方向包括把该框架扩展到异构多机车协同场景，并设计更多场景化任务以实现高效的并行优化。」 | 自陈（future work；对象为单列 340 km 线路） | `:1285-1352` |
| 10 | **Si2025 Dueling-DQN**（长陡下坡驾驶策略）`02_rl/Si2025_DuelingDQN_fulltext.txt` | 计及空气制动力时滞的多质点模型 + Dueling DQN，较 DQN 提速并缩短空气制动总时长 | "In order to improve the efficiency of model training, the following two measures are taken: the choice of time granularity is large, and 13 trailers are regarded as one section for processing, which leads to the reduction of simulation accuracy. These two problems need to be solved in the future work, and the actual train operation strategy should be further considered." | 「为提高模型训练效率，采取了两项措施：时间粒度取值较大，且把 13 辆货车合并为一个区段处理，这导致仿真精度下降。这两个问题需在后续工作中解决，实际列车运行策略也需进一步考虑。」 | 自陈（limitation） | `:608-624` |
| 11 | **Zhang2026 JAS 分布式制动**（车钩力补偿）`04_safety_mpc/Zhang2026_JAS_CouplerCompensation.txt` | 车钩力补偿器把带车钩力的列车模型降为车队模型，各车本地 CPU 独立设计控制器 | **注意：这不是该文自身的不足，而是它对 MPC 路线的批评**——"However, MPC requires solving a quadratic programming problem using methods such as those described in [19]-[21]. This makes it difficult to meet the real-time computational and memory requirements for implementing the controller in long heavy-haul trains. … In fact, all existing controllers based on a centralized (holistic) design scheme share these limitations and must be redesigned when car masses change." | 「然而，MPC 需要借助 [19]-[21] 之类的方法求解二次规划问题，这使其难以满足在长编组重载列车上实现该控制器所需的实时计算与内存要求。……事实上，所有基于集中式（整体式）设计方案的控制方法都存在这些局限，并且在车辆质量改变时必须重新设计。」 | 第三方批评（非自陈） | `:122`（引言）；该文自身结论节本地文本缺失（提取仅至 §II） |

### 7.2 中文文献（原文直引，无需翻译）

| # | 文献（本地文件） | 结论主张（要点） | 结论处的不足：中文原文 | 类型 | 证据（文件:行号） |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 12 | **Song2026 Tube-MPC**（虚拟编组 + 传统空气制动，C-LIT-01）`03_formation/Song2026_TubeMPC_fulltext.txt` | 平缓坡道速度误差 0.44 m/s、间距误差 0.66 m；长大下坡最大车钩力约 330.4 kN，远低于 1500 kN 阈值 | 「然而，MPC 在求解优化问题时计算规模较大，尤其在面对列车规模扩大、运行环境更加复杂的情况下，时效性难以保障。未来可从多个角度入手进行优化，如引入快速求解器、高效近似算法、分布式并行优化策略、稀疏优化方法等，从而显著降低在线计算开销。此外，还可探索基于强化学习策略的预测控制方法，如基于深度强化学习的 MPC 近似策略，进一步提升系统的响应速度与自适应能力……」 | 自陈（limitation + future work） | `:2976-3013`（结论全段，含 4 条结论与不足段） |
| 13 | **Li2025 FSMPC + HMM**（地铁精准停车）`04_safety_mpc/Li2025_FSMPC_BrakeNotch.txt` | FSMPC + HMM 预测电空转换点，停车误差 ≤10 cm | 「然而，本研究存在一定的局限性，例如在仿真过程中未考虑复杂线路环境下的地铁车辆制动的影响，可能导致结果的适用范围受到限制。此外，仅选取了某一段线路，对该线路下的地铁车辆的制动过程进行分析，可能会影响结果的普遍性。」（场景为地铁平直线路，仅作"结论处自陈局限"的写法对照，不作对标） | 自陈（limitation） | `:213-218` |
| 14 | **刘博阳2022**（制动力判断标准与纵向冲动，C-DIFF-01 一手支撑）`01_coupler_physics/刘博阳2022_制动力判断标准_fulltext.txt` | 列尾压强显著影响缓解拉钩力；制动力判断须纳入列尾压强 | 「现行制动力判断方式中未考虑列车管压强分布对列车制动性能的影响，仅依靠试闸时列车的走行距离和降速情况判断列车制动力强弱」；「现行制动力判断方式不足主要表现在：①列车运行至 k20+500 时，在前序操纵中已经施加两次空气制动，由于缓解过程中再充风时间不同造成列车管压强分布在……」 | 指出"现有现场判据"的不足（非其自身不足） | `:236-240`、`:273-276`、`:446-450` |
| 15 | **赵紫宁2022**（空气制动精细建模，模型层）`01_coupler_physics/Zhao2022_AirBrakeRefinedModeling_Optimization_fulltext.txt` | 牵规等效模型不能表征 2 万吨组合编组制动力发挥全过程，需精细化建模 | 「面对 2 万吨组合编组重载列车，牵规简化等效模型已无法正确的表征空气制动力发挥的完整过程。针对目前基于精细化模型进行机理分析的评估方法研究较少的问题，并且为了保证操纵策略优化结果的正确性和有效性，开展空气制动过程精细化建模是很有必要的。」 | 指出"现有模型"的不足（非决策方法不足） | `:260-265`；另见目录 `:195`「3.1 牵规空气制动等效模型局限性分析」 |

### 7.3 我方核读、无自陈原文的（引用时必须标明"核读"）

| # | 文献 | 结论覆盖不到之处 | 证据 |
| :--- | :--- | :--- | :--- |
| 16 | **Lu2025 NMPC**（单列多机车协同，MPC 基线来源）`04_safety_mpc/Cooperative-NMPC…pdf` + 信息卡 | 对象为**单列内多机车**，无列间耦合；216 货车聚合为 8 组 + 2 机车 = 10 质点，非逐车车钩力 | 信息卡 `04_safety_mpc/Lu2025_CooperativeNMPC_MultiLoco.md:36-38`（原文 PDF 6 页本地，作者未写 limitation 段） |
| 17 | **Song2026 MAPPO**（同 7.1 第 1 行） | 车钩力**不进奖励、不进观测**，仅作 3.2.3 评价指标（峰值约 300 kN） | `Song2026_MAPPO_fulltext.txt:356-364`、`:233-243`、`:1376-1379` |

### 7.4 无全文、无法摘"结论处不足"的邻居（禁止据此写"作者自陈"）

| 文献 | 证据等级 | 现状 |
| :--- | :--- | :--- |
| 高济康2025《基于动态规划和深度强化学习的重载列车群组运行优化》（C-LIT-12） | 万方题录 + 摘要 | 摘要称可减小群组最大车钩力；**车钩力进奖励还是仅作评价未知**，无全文 |
| 谌墨2024《基于多智能体强化学习的虚拟编组列车协同控制方法》（C-LIT-13） | 万方详情页 | 关键词计数"车钩力 = 0"；无全文 |
| Wang2025 IEEE ICIRT（单列，车钩力进 reward，C-LIT-07） | 摘要 | 有 −9.64% / −28.77% 数值，无全文 |
| Fang2025 IEEE ISPA（C-LIT-06）、清华学位论文（C-LIT-09）、王建华2023（C-LIT-10）、多列车 DRL 学位论文（C-LIT-11） | 摘要/题录 | 同上 |

### 7.5 与本文件其余各节的接口：对应立论五问 (c) 三条不足

| 立论不足（`RESEARCH_POSITIONING.md` §1.0 Q3） | 本节支撑行 |
| :--- | :--- |
| ① 多列学习线里车钩力要么缺席、要么只是软目标 | 7.1 第 1、3、5 行（缺车钩力 / 现模型无车厢惯性）＋ 7.2 第 12 行、7.3 第 16 行（有硬约束但来自 MPC） |
| ② 有硬约束的方法不会学习（策略来自在线优化、在线计算规模大） | 7.1 第 2 行、7.2 第 12 行自陈（MPC 在线计算规模大 / 长编组需进一步建模）＋ 7.1 第 11 行第三方对 MPC 实时性的批评 |
| ③ 单列车内多智能体 ≠ 多列车组 | 7.1 第 7–10 行（单列 RL 全部）＋ 7.3 第 16 行（单列多机车 NMPC） |

**剩余空格（C-GAP-01）唯一可主张的交集**：多列车组（智能体粒度 = 列车）× 车钩力进入 RL 决策目标 × MARL —— 写"据系统检索未见"，见 `CLAIM_LEDGER.yaml` C-GAP-01 与 [`NEGATIVE_SEARCH_2026-10-20.md`](../logs/verification/NEGATIVE_SEARCH_2026-10-20.md)。

## 八、阈值口径与降峰杠杆（2026-11-12 二轮在线检索）

> **用途**：回答三个会被审稿人追问的问题 ——「1000 kN 凭什么」「分档报是不是自创」「降峰该动哪个旋钮」。
> **来源等级**：本节全部为 **W 级**（在线可复核，无本地全文），除 Fu2019（有本地 PDF）。登记表见 [`REFERENCE_INDEX.md`](../REFERENCE_INDEX.md) §阈值组追加组。**不得**写行号。

### 8.1 阈值性质：1000 / 1500 是「建议值」，不是标准

| 事实 | 出处 | 论文可用措辞 |
| :--- | :--- | :--- |
| 「**目前尚无相应的国家标准或铁道部标准**，铁道科学研究院建议：紧急制动 ≤2250 kN、正常运行（除紧急制动外）≤1000 kN、纵向加速度 ≤1 g」 | [W 西南交大硕士论文 §2.5](https://www.renrendoc.com/p-31581722.html) | 「现行做法采用铁科院建议值」 |
| 建议性指标四条：正常运行 ≤1000、常用全制动 ≤1500、从控机车偏转角 ≤6°、安全性评定 ≤2250 | [W 朔黄 2 万 t 车钩受力分析与应用](https://www.chinacaj.net/SBMT/201805/408617.pdf) | 「按工况分档的建议性指标」 |
| 1000（正常运行）/2250（紧急制动）；评价模型 = 超限计数 `F_NUM=Σβi`（γ∈0.75~1）+ `F̄_MAX`（多次运行最大拉钩力均值）+ 加权 `f_s` | [W Fu2019, 自动化学报](https://aas.net.cn/cn/article/pdf/preview/10.16383/j.aas.c190223.pdf)；本地 `01_coupler_physics/Fu2019_CouplerConstraint_HeavyHaul.pdf` | 「安全评价模型沿用 Fu2019 的超限计数口径」 |
| 2250 有国标依据：*Standard on Strength Design and Accreditation Test of Railway Vehicles (1996)* | W Chang2023, Railway Sciences 2(4):495-513, doi:10.1108/RS-09-2023-0028 | 「2250 为车辆强度鉴定规范限值」 |

**结论（可写进论文）**：本项目把 1000 作**内部目标**属「采用比现行建议值更严的自定指标」，**不是**「满足国标」。反之，把 1000 说成强制标准会被直接反驳。

**结论（禁止写法）**：「满足 1000 kN 标准」「达到国标要求」；「≤1000 / 1000–1200 / >1200」被称为「文献通行分档」——这三个分界在检索范围内**无逐字对应**，属本项目表述（`[I]`）。

### 8.2 降峰杠杆一：减少循环制动次数（三条独立证据，方向一致）

| 证据 | 数字 | 出处 |
| :--- | :--- | :--- |
| 4 万 t，大秦 K275–K325，4 次 vs 5 次循环 | 压钩 **1161.5 → 849.7 kN（−27%）**；拉钩 1483.0 → 1436.6 kN（基本不变） | [W 郭刚2026, 中国铁道科学 47(4):171-182](https://cjournal.hep.com.cn/1001-4632/CN/10.3969/j.issn.1001-4632.2026.04.13) 表 9 |
| 2 万 t，四把闸 → 两把闸 | 最大拉钩 **−32.1%**、压钩 **−11.4%** | W《2 万吨重载组合列车操纵优化研究》铁道机车车辆 |
| 双制动气管 vs 单管 | 循环约 6 → 4 次；压钩 2057.3 → 1682.4、拉钩 2067.5 → 1295.7 kN | W 专利 CN109969220B |

**注意效应方向**：郭刚2026 显示**减少次数主要降压缩、几乎不降拉伸**（拉钩 1483→1436.6）。因此本杠杆对「压钩主导」的场景有效；若本项目峰值以拉伸为主，效果需另验。

**与实测的一致性**：朔黄人工优化的主要措施也是「制动次数 19 → 12」（`REFERENCE_INDEX` §阈值组）；《空电联合缓解性能》（重庆理工大学学报 2017）亦报告「空电联合的循环次数与最大车钩力均小于纯空气制动」。四条线索同向。

**`[I]` 边界**：以上全部是**操纵/参数/硬件层面**的证据，**没有任何一篇**把「循环次数」写进 RL 的优化目标。写成「以循环次数为目标的 RL」即属自创，须标 `[I]` 并说明是本文延伸。

**本杠杆对本项目已排除**（2026-11-12 实测，`verification/50_编队协同.md` V14）：S2-v3 每列 AB 施加 **8 次**，已少于朔黄人工优化后的 12 次，无压缩空间。故此节只作背景，不作待办。

### 8.3 降峰杠杆二：缓解与拉压转换相位（与我们的观测同向）

| 事实 | 出处 | 与本项目的关系 |
| :--- | :--- | :--- |
| 「车钩力峰值主要出现在**制动缓解与拉压转换阶段**，纵向力可达 **1100~1300 kN**」 | W《循环制动动态车钩力下车钩强度校核》机械设计与研究 2026(4):378-385（国能朔黄 + 华东交大） | **本项目 1280 kN 正落在该区间**——说明量级正常，不是模型失真 |
| 「最大车钩力超过 1000 kN **主要发生在缓解后**」；「机车再生力较小，对减小列车车钩受力起到促进作用」；「后部车辆缓解后向前涌动、前部车辆受再生制动作用处于压缩状态，形成**前阻后涌**」 | P `01_coupler_physics/张二田2021_朔黄2万t车钩力_fulltext.txt:318, :353` | 缓解相位是主战场，与三项诊断的 D2 直接对应 |
| 把缓解前后 ED 力**降到 13%**，最大车钩力降 208~245 kN（21%~23.9%）。⚠️ **初始值原文两处不一致**：正文 `:876` 写 *"the electric brake force after releasing is **70%∼80%**"*，表 3 `:936` 写 *"Electric brake force before and after releasing **30%∼70%**"* → 引用时必须同时注明，不得只取一边 | P `01_coupler_physics/He2025_CyclicGA_fulltext.txt:876, :885, :936` | 缓解窗口内 ED **宜弱**，不是宜强（本项目实测的适用性见 `verification/30_缓解期ED与降峰.md` V04：**机制不同构，不可移植**） |
| 缓解性能随缓解速度增加而**变差** | W《空电联合制动缓解性能》重庆理工大学学报 2017 | 与 He2025「提高缓解速度至 40 km/h 改善」**表面矛盾** → 只写「存在区间依赖」，不作单向结论 |
| 凸形变坡常用制动最大拉钩 1933.4 / 2106.9 kN **超 1500**，但「调整制动位置或仅采用电制动可使其回归安全阈值内」 | W 郭刚2026 结论(2) | **如实报超限 + 给补救路径**是领域常规写法，不是我们的发明 |

### 8.4 动作空间：AB 时机有先例，AB 减压量档位没有

| 做法 | 先例 | 强度 |
| :--- | :--- | :--- |
| RL 决定「是否施加空气制动」（二值）+ ED 连续档位 | P `02_rl/Wang2026_hierRL_fulltext.txt:668-690`（组合制动任务 `a_b=[u′,u_b]`，`u_b∈{0,1}`） | 有先例 |
| RL 动作含「空气制动决策 / 制动时机」 | W Wang2025 ICIRT（doi:10.1109/ICIRT66379.2025.11216684，拉钩 −9.64%/压钩 −28.77%）；W 河南科技 2025,52(22):34-43 | 有先例 |
| **RL 决定 AB 减压量档位**（本项目 −0.40 / −0.20 / −0.05，ADR-065） | 检索范围内**未见** | **本项目延伸（`[I]`）** |

**写法要求**：「RL 参与空气制动决策」照前人；「减压量档位级动作」必须写成我们的扩展，且不得列入核心创新点（ADR-034 不可主张清单）。

**本项目实测补充**（`verification/20_制动参数.md` V02）：S2-v3 在四档动作空间中只用 `{−0.05, 0}`，其中 `−0.05` = CYCLIC 50 kPa = 朔黄表 3 循环档。**这与文献完全一致，不是"档位退化"**；若因使用率低而去加奖励引导用 70/140 kPa，会把策略推离文献做法。

### 8.5 对比行的范式边界：Tube-MPC 把 AB 当扰动，不决策 AB

> **为什么单列一节**：这决定「Tube-MPC 对比行能比什么」，也决定阶段 1 的负结果该怎么解释。全部为 **P 级**（本地全文 `03_formation/Song2026_TubeMPC_fulltext.txt`）。

| 事实 | 位置 |
| :--- | :--- |
| 编组为**单元列车 i = 1,2,…,I**，**为各单元列车的机车**设计协同控制器；实验为 3 个单元列车（表 5 按「列车 1/2/3 机车」分行） | `:196, :201-206, :2763-2770` |
| 控制量是**机车控制向量** `u(i,j)`（牵引/电制动力）；AB 力**不作为决策变量** | `:1786-1793, :1798` |
| AB 的处理方式：把「空气制动力−坡道阻力」的失配建模为**有界不确定与扰动** `w`，「并提出**以电制动进行补充修正**」；「本文采用**固定管压降**的空气制动力，因此……扰动 `w` 是有界的」 | `:196-200, :1522-1526` |
| 平缓坡报告：最大车钩力 **330.4 kN**（限值 1500 的约 22%）；速度误差 0.234 / 0.343 / 0.741 m/s（均值 0.44）；间距误差 0.227 / 0.51 / 1.244 m（均值 0.66） | `:2589-2600, :2763-2770` |
| **长大下坡只写「最大车钩力仍低于 1500 kN，但安全裕度显著降低」，未给数值**；同时「控制力更频繁接近牵引/制动约束边界」 | `:2792-2796` |

**可直接写进论文的两条**：

1. **范式归位**：Tube-MPC 与 Wang2026 分属两个范式 —— Wang2026 让 RL **决策 AB 是否施加**（二值），Tube-MPC 把 AB 当成**有界扰动、只调 ED 补偿**。本项目的 `mask-ab / mask-ed` 两行正好落在这个坐标上：`mask-ed ≡ M0` 说明「只调 ED」等价于规则层，`mask-ab ≡ M1` 说明「不给 AB 决策权」时增益归零。
2. **对比行的指标边界**：原文**报数**的可比项是**速度跟踪误差、间距误差**；**车钩力原文未报数**（长大下坡段只给定性描述「仍低于 1500、裕度显著降低」）。若论文并列车钩力，必须同时附编组吨位、跟踪强度与列距口径（见下「复现现状」），否则等于拿不同吨位、不同跟踪强度比大小。

**复现现状（2026-11-12 核实，`origin/zba` 分支，未合并入本分支）**：已完成完整复现，源与结论只在 `MPC-baseline/song2026_tubempc/复现报告.md` 定义，本处只记口径关系、不复述数据表。

- **复现口径**：论文模型是 **9 质点**（每单元列车 = 机车 + 2 个货车组），控制器误差状态仅 **4 维** `[s_e1,v_e1,s_e2,v_e2]`，H=5、T=1 s、凝聚 QP（SLSQP）。因此「Tube-MPC 状态维数过高、无法复现」不成立，**不可作为不做对比行的理由**。
- **被控对象同源**：该复现直接驱动本项目 `TrainDynamics`（逐车 55 质点 + MT-2 车钩 + Newmark-β），物理层未改，仅控制器换为 Tube-MPC。**物理同源，控制器不同**。
- **朔黄真实线路结果（其 v2 版）**：车钩力峰值 **686 / 840 / 684 kN**，平均最大速度误差 **5.63 m/s**，平均最大间距误差 **351.4 m**，覆盖 51.8 km。
- **与本项目 1280 kN 不可直接并列**，三条口径差异必须同时列出：① 编组为其 3 列 × 5600 t（1 台 HXD1 + 54 辆 C80），本项目 3 列 × 10988 t（1+0，108 辆），**约 1.96 倍**；② 其速度跟踪误差 5.63 m/s（相对 18 m/s 目标约 31%），接近「放弃跟踪换平滑」，本项目速度带内占比 100%；③ 其列间期望间距 2000 m，本项目规则层为数十米量级。
- **公平对比的唯一路径**：在同一 `TrainFleetEnv`、同编组、同列距下接入 Tube-MPC。上述复现绕过了 `TrainFleetEnv` 的 ATP/safety_layer，直接驱动单列，与官方评估入口非同环境。

**`[I]` 边界（必须标）**：「Tube-MPC 范式在长大下坡下车钩力必然恶化」是**推断**，对方原文只说「安全裕度显著降低」未给数；复现结果反而得到更低的峰值（但以编组减半、跟踪放宽为代价）。因此**不得**写「本文车钩力优于 Tube-MPC」或反之，只能写「两者在编组与跟踪口径上不可直接比较，待同口径实验」。

**线路口径（2026-11-12 修正，原判断有误）**：主训练剖面 `shuozhou_ningwuxi_beidaniu_49km` **本身就是真实线路数据**（来源 `reference/simulation/data_line/朔黄铁路_完整线路信息表_表3表4补充版.xlsx` 的「统一线路表」，宁武西 K15.9 → 北大牛 K65.5，49.6 km，50 段，见 `grade_profile.py:380-395`）。上述复现用的是同一条朔黄线的 `line_grade.xlsx`（58 段、53.5 km），**属同一线路的不同数据文件与切段**，不是另一条线。因此「Tube-MPC 对比行需先解决线路不同源」不成立。
`synthetic` 仅指 `long_downhill_35km` / `long_downhill_50km` 两个**设计剖面**（用于验证协同价值随下坡长度的依赖），它们不承担「域外真实剖面」角色。ADR-042 中「35 km 域外真实剖面」的表述宜澄清为：**真实剖面已具备（49.6 km），35 km 是补充的设计剖面**。

**对阶段 1 判读的影响**：若阶段 1 落在 1280–1340（ADR-066 判「绝对档位无净收益」），这一结果不是「什么都没做到」，而是把「AB 从固定扰动升级为档位决策」的边际收益量化到区间内 —— 恰是 8.5 第 1 条那条坐标上的一个实测点。负结果按下述写法保留，不当作路线失败。

### 8.6 本节的分级裁定（写论文时按此归位）

| 可写为文献结论（P/W） | 只能写「本项目」（I） |
| :--- | :--- |
| 1000/1500 为建议值、2250 有国标；阈值按工况分档 | 「≤1000 / 1000–1200 / >1200」三档分界 |
| 峰值出现在缓解与拉压转换阶段，量级 1100–1300 | 「本项目峰值落在该区间即属正常」的推断 |
| 减少循环次数可降压钩（−27% / −11.4% / 6→4 次） | 「以循环次数为 RL 优化目标」 |
| AB 施加时机可作为 RL 动作 | 「AB 减压量档位作为 RL 动作」 |
| 报最大值 + 平均最大 + 超限计数（Fu2019 模型） | 把三档说成「评价体系」 |
| **Tube-MPC 把 AB 作有界扰动、只调 ED 补偿**（§8.5） | 「该范式必然恶化车钩力」；「车钩力可与本文并列比较」 |

## 九、编队类文献的参考速度怎么定（2026-11-12 三轮检索）

> **用途**：回答「编队/虚拟连挂文献的目标速度取多少」——是取速度带中点，还是贴限速。
> **分级**：P = 本地全文 + 行号；W = 在线可复核 URL（不写行号）；C = 本项目归纳。
> **样本边界**：P 级 4 篇 + W 级 4 条（去重后 6 篇），归纳只在此范围内成立。

### 9.1 重载编队：巡航取「贴限速」的定值

| 设定 | 数值 | 分级 / 出处 |
| :--- | :--- | :--- |
| 虚拟编组协同巡航：6 列重载单元列车于 50 km 内收敛至**目标速度 75 km·h⁻¹**；速度域 40~120 km/h 时运能 +18%~28% | **75 = 线路限速本身** | W《基于多智能体的重载列车虚拟编组协同巡航控制》（[国家科技期刊平台](https://opaj.napstic.cn/periodicalArticle/0120240100316778)） |
| MAPPO 重载列车组：vref(t) 五阶段 —— 0 → 升 **19.5 m/s（70.2 km/h）** → 恒速 → 降 **11.1 m/s（40 km/h）** → 恒速 | 高速巡航 70.2；低速 40 | P `03_formation/Song2026_MAPPO_fulltext.txt:684-702`（Table 1） |
| 同上：领航车「依全局参考指令与线路限速信息决策」；跟踪误差 `e_v,i = vref(t) − v_i(t)`；奖励项 `(v_i − vref)²` 用于「遵守线路限速」 | 目标是**时变剖面**，非标量 | P 同上 `:229-232, :252, :383-387` |
| 虚拟连挂 consensus：参考速度 vd 序列 40 → **70（cruise velocity）** → 50 → 30 → 50 → 70 | 巡航 70（= 限速 −5） | W doi:[10.1080/00207179.2025.2564448](https://www.tandfonline.com/doi/full/10.1080/00207179.2025.2564448) |
| 虚拟连挂稳定性分析：vref = 40 → 70 km/h | 巡航 70 | W [Unipa 全文 PDF](https://iris.unipa.it/retrieve/f51a5f86-5ba4-42c1-a2fb-f09ba3895ea4/Cooperative%20control%20and%20stability%20analysis%20for%20virtual%20coupling%20of%20rail%20vehicles%20%281%29.pdf) |
| 双层优化虚拟编组：速度范围 0–70 km/h | 上限 70 | W [DOAJ](https://doaj.org/article/a4778031cb9c440e980de9e35f570356) |

### 9.2 高铁编队与重载虚拟连挂的跟踪目标

| 设定 | 分级 / 出处 |
| :--- | :--- |
| PMMASAC 编队：leader 参考速度覆盖 **245 / 300 / 350 km/h**（高铁典型运营速度） | P `03_formation/Hu2026_PMMASAC_fulltext.txt:1541` |
| DMPC 重载 VC：lead 跟踪 optimal reference speed，约束 `0 ≤ v ≤ v_lim` | P `03_formation/Wang2025_CCDC_DMPC_VC_HeavyHaul_fulltext.txt:337, :382` |
| Tube-MPC 重载 VC：跟踪 target speed profile，两场景（缓坡 / 长大下坡） | P `03_formation/Song2026_TubeMPC_fulltext.txt:79` |
| 多机车协同 NMPC 长大下坡：多目标含 speed tracking accuracy、coupler force、speed limits、actuator constraints | W [IEEE doc 11216780](https://ieeexplore.ieee.org/document/11216780/references) |

### 9.3 结论（C 级归纳，样本内）

1. 编队文献的「目标速度」几乎都是**时变参考剖面 `vref(t)`** 或**分段目标速度**，不是单一常数；
2. 其**巡航段取值一律贴运营上限**：重载 **75（= 限速）** 或 **70（= 限速 −5）**；高铁 245–350（线路目标速度）；
3. **检索范围内未出现「取速度带中点」的写法**（如 $(v_{min}+v_{max})/2$）。

⚠️ 因样本仅 6 篇，**不得**写「编队文献通行取 70–75」；只能写「本文检索到的编队文献中，巡航目标取 70–75（贴限速）」。

### 9.4 与本项目的差异（事实对照，不含判决）

| 项 | 本项目 | 文献惯例 |
| :--- | :--- | :--- |
| 奖励跟踪目标 | `speed_band_shape: ref` → `ref_speed_table.npz`（规则基线剖面） | `vref(t)` / target speed profile |
| `target_speed` 用途 | `obs[0]` 零点 + `_fallback_d_safe` 基准（`train_fleet_env.py:1062, :1009`） | 即跟踪目标本身 |
| 取值 | $(v_{min}+v_{max})/2=(40+80)/2=$ **60 km/h** | **70–75** |
| `v_max` | 80（代码默认值，`train_fleet_env.py:169`） | 与限速表不符：`speed_limit.xlsx` 最高 **75** |

**要点**：文献把「参考速度」**直接当跟踪目标**；本项目把它拆成两层 —— 跟踪目标在 ref 表，`target_speed` 退化为观测标定与间距基准。因此「本项目 `target_speed`=60」**不能**直接与文献的「巡航 70–75」对表，须先说明二者不同层；若要按文献惯例提高巡航水平，改的是 **ref 表**（由规则基线重生成），不是调 `target_speed`。

详见 `DIAGNOSTICS_2026-11.md`「S2-v3 定稿评估」与限速口径待办（`PROJECT_PIPELINE.md` §〇）。

**判决指针**：上表末行「`v_max` 80 与限速表不符」已在 `verification/10_限速与速度带.md` V01 闭合（判：改）；「初速 60 是否偏离惯例」见同卷 V12（判：不单独改，与 V01 一并定）。

***

## 十、与验证台账的分工（写文档前先看这张表）

本文件按**主题**组织文献证据；「我们依赖的某条假设是否成立、不成立要不要改代码」是另一套问题，独立为 [`verification/LEDGER.md`](verification/LEDGER.md)（2026-11-12 新建，14 条 V01–V14）。

**判定规则**——写任何一段文献结论前，先问它属于哪一类：

| 内容类型 | 例子 | 写在哪 |
| :--- | :--- | :--- |
| 文献原文、行号、P/W 分级 | 「杨辉2020 表 2：−516 kN（压钩）」 | **本文件** |
| 论文措辞边界（能写/禁写/`[I]` 标注） | 「1000 不得写成国标」 | **本文件** |
| 事实对照（我们与文献差在哪，不含判决） | §9.4 差异表 | **本文件** |
| 假设成立与否 + 要不要改代码/协议 | 「`v_max` 应取 75」 | **verification** |
| 本项目实测数据（telemetry / 评估产物） | 「跟随列 4/8 次 AB 只有 0.1 s」 | **verification** |
| 改动成本、验证判据、执行顺序 | 「改 YAML，11 min 对照」 | **verification** |

**已建立的交叉指针**（避免同一结论两处漂移）：

| 本文件小节 | 对应台账条目 |
| :--- | :--- |
| §8.2 减少循环次数 | V14（已实测排除：8 次 < 朔黄 12 次） |
| §8.3 缓解期 ED | V04（判：机制不同构，13% 不可移植） |
| §8.4 AB 减压量档位 | V02（判：两档即文献做法，不是退化） |
| §9.4 参考速度 / `v_max` | V01（`v_max` 改 75）、V12（初速不单独改） |
| §四 ATP 诚实边界（closing-rate 缺口） | V10（奖励无 closing-rate 项，Δv≥3 km/h 时峰值 +30%） |

**一次已发生的漂移（教训）**：He2025 缓解前后 ED 力，本文件 §8.3 曾写 30%∼70%、台账 V04 曾写 70%∼80%，两边各引原文一处。查证后确认为**原文自身不一致**（正文 `:876` 70–80%，表 3 `:936` 30–70%）。⇒ 同一事实只允许在一个位置"定义"，另一处必须引用并注明不一致，不得各取一边。

***

<!-- 该文档整理/压缩于 2026-10-12；§七 并入于 2026-10-29（原独立文件 LITERATURE_GAPS.md 取消，零内容丢失）；§八 并入于 2026-11-12（二轮在线检索，新增 W 级）；§九 并入于 2026-11-12（三轮检索：编队参考速度，P 4 + W 4） -->

## 十一、W4 六连败后的文献对标复盘（2026-11-17，litcheck + 两篇 Wang 文全文细读）

> 触发：owner 两问——「车钩力别人做得出来，为什么我们做不出来」与「读了海量文献为什么还解决不了问题」。本节 = 把文献从「写作素材/判据锚」转用为「方法设计对标物」的第一次系统性尝试。**此前 W4 六个版本的机制变更全部在自家奖励面内打转，从未与文献的具体设计做过对照——这是本节要修正的用法。**

### 11.1 量级定位（绝对值不可比的证据链闭合）

| 口径 | 最大拉/压钩力 (kN) | 来源 |
| :--- | :--- | :--- |
| 大秦线 2 万吨循环制动实测 | >1500 / 接近 2000 | 微信综述引国铁试验（C 级来源） |
| 朔黄 2 万吨司机实车 | 1276 / 1500 | Wang2023 表 9（B 级，实车数据） |
| 朔黄 2 万吨 RL 优化后 | 1162 / 1260 | Wang2023 表 9 |
| MTC-HRL 仿真 | 315 / −302 | Wang2026（其动力学产力比实测低 5×，**仅限内比**） |
| **本项目规则层单独运行（M0）** | — / **1294** | 归档评估；**非对照基线**（ADR-096：规则层是本文方法内部组件，此值仅作物理量级定位） |
| **本项目 RL 最好（v3 ep60）** | — / **1332** | 归档评估 |

⇒ 本项目峰值与真实 2 万吨司机操纵同量级（litcheck 结论成立）；「peak ≤1200」的锚（自家 residual 基线 1280 再压 7%）**无外部文献依据**，文献界锚定的是各自基线或结构安全限（1100/1500/2250）。

### 11.2 方法设计对标（文献怎么做 vs 我们怎么做）

| 设计点 | Wang2023（同组前作） | Wang2026 MTC-HRL | 本项目现状 | 差距判定 |
| :--- | :--- | :--- | :--- | :--- |
| 车钩力进奖励？ | **否**（明确：算进单步奖励训练太贵）；平稳性 = 级位切换幅度罚 | 是（最大值/限值之比） | 直接罚（COUPLER_PEAK_W 有界饱和项；v20 调权重即塌） | **我们唯一把车钩力当主奖励项的——恰是六连败里最脆的通道** |
| 动作空间 | 级位增量 ±3（限 ±12） | 电制动比例连续 21 档 + 空压 on/off 整型（混合） | 绝对档位 + 90 s 保持（ab_notch_hold_s） | 文献验证的增量动作更平滑；我们 hold 是硬约束 |
| 空气制动 on/off | **派生**（级位越限 + 充风 ≥180 s） | 整型动作 | 档位策略内部 | 派生化可降维 |
| 制动性能时变性 | BP 预测（LKJ 实车数据，75% <100 kN）——核心 contribution | 未建模 | **未建模** | 差距 = 卖点素材（real-world effect） |
| 任务分解 | 无（单区段 81 km） | 事件驱动分段 + DP 调度（10 km 分段最优） | 无（单episode 31500 步） | 架构级差距，收敛效率差 40–50% |
| 算法 | Q-learning + 经验池 | D3QN + DP 顶层 | MAPPO（多智能体） | 我们的差异化 = 多列协同，非劣势 |

### 11.3 「读了海量文献为什么没解决问题」的归因（制度修正）

1. **用途偏了**：文献被服务于 Related Work 写作与判据锚定（LITERATURE_FINDINGS §一–九 都是），**从未被翻译成管线改造项**——Wang2026 全文 10-11 就抽好（§七 C-LIT-03），任务分解架构当时已记录，但 W4 迭代中从未对照。
2. **判据锚无复核机制**：「peak ≤ 自家基线再压 7%」在 ADR 里立了之后，六连败期间无人回头问「这个锚有没有文献依据」——直到 owner 今天质问才补做（§11.1）。
3. **知识在库里、不在决策流程里**：今天上午「ATP 死穴、D2 期望收益接近零」的判断与库内已有分析（本项目 1280 落在文献正常区间、分层架构先例）相矛盾，检索新文献才「重新发现」。
4. **修正（待 owner 确认后入 ADR）**：①新机制提案必答三问——文献谁做过/差在哪/我们借什么（对标物进 ADR）；②判据锚变更或 D 类方向决策前，强制重读 LITERATURE_FINDINGS 相关节；③读文献产出新增「对管线的映射」必填字段（如 §11.2 表）。

### 11.4 对 M1 剩余窗口的含义（供 owner 决策，不替拍板）

- (d) 架构窗口的**缩水版施工图**已齐：级位增量动作 + 切换幅度罚替代直接车钩罚（Wang2023）、派生空压 on/off、分段奖励权重调度（MTC-HRL 缩水版）。均为换机制 ⇒ 从头训，合法。
- 判据重审（ADR-071 草案待立）：peak 换锚（结构限 1500/1000 口径 或 相对改善幅度口径二选一）；ATP 降级为观测指标（文献无此口径，自家安全层架构产物）；band 保留。

## 十二、W4-v21 退化归因的对症文献对标（2026-11-18 检索）

> 触发：W4-v21 唯一投 ep10 后退化，训练侧 CSV 归因显示**优化信号全绿**（熵 2.67→5.08 单调升、grad_norm 1.56–1.91、KL 0.07–0.14 无尖峰），但**间隙保持（gap_eff）ep20 断崖 + 速度锚定（rel_anchor）单调降 + 超速惩罚反改善** = 策略在奖励分项间做交换。本节按 §11.3 制度修正③，为每条文献强制填「对管线的映射」。**全部为一手 arXiv/期刊页核实（作者/年份/ID 逐项对过），但均为跨领域（LLM / 机器人 / 控制）机制对标，非重载列车同场景证据——引用时必须标跨域，禁止写成"列车领域已证实"。** 本节不替 owner 拍板。

| 文献（一手核实） | 领域 / 层级 | 与本次退化的对标点 | 对管线的映射（§11.3 必填字段） |
|---|---|---|---|
| **Amodei et al. 2016**《Concrete Problems in AI Safety》，arXiv:1606.06565（DOI 10.48550/arXiv.1606.06565），§"avoiding reward hacking" | AI 安全 / **一手经典** | 明确把"含错误目标函数"列为事故源之一，reward hacking 与 Goodhart 律同源：**代理奖励被强力优化后会与真实目标脱钩** | 提供**术语与框架**：我们观测的"超速惩罚改善但速度带精度牺牲"本质是 reward hacking 的选择性优化。用于论文讨论节的失效模式命名，**不是修复方案** |
| **Skalse et al. 2022/2025v2**《Defining and Characterizing Reward Hacking》，arXiv:2209.13085 | AI 安全 / **一手理论** | 形式化定义：代理 unhackable ⟺ 增大代理期望回报永不降低真实期望回报；**对全部随机策略，两奖励函数 unhackable 当且仅当其中之一为常数** ⇒ 严格无 hack 的线性奖励不可能 | 提供**判据层的清醒边界**：不要指望靠"把 reward 项调好"根除漂移（理论上不可免）。支撑"须靠确定性快评守门"而非"调权重一次性解决"的架构选择 |
| **Zhang et al. 2025/2026v3**《Revisiting Entropy Regularization (AER)》，arXiv:2510.10959 | LLM RLVR / **一手实证** | 实测关系 $\mathcal{R}=-a\exp(\mathcal{H})+b$（性能以熵为代价购买）；**熵系数过大 → entropy explosion → 训练不稳/性能退化**；主张熵维持"低于初值、适中"的区间 + 自适应系数 | 直接对标我们**熵一路升到 5.08 且策略退化**——熵单调升不是健康信号，而是"探索过头换性能"的嫌疑。**动作**：若走"调配方"路线，把熵系数/目标熵区间列为首要怀疑对象，改固定系数为自适应/设目标熵上限；需 G1 + ADR |
| **Mysore et al. 2020/2021**《How to Train your Quadrotor (RE+AL)》，arXiv:2012.06656，**ACM TCPS 5(4) 2021, DOI 10.1145/3466618** | 机器人连续控制 / **一手 + 正式期刊** | 加性标量化 $r_t=\sum_k w_k r_k$ 的缺陷：特定权重导致"agent exploits one component at the cost of others"、竞争目标相互抵消、可忽略部分目标；提出**乘性组合（几何平均）**使任一目标塌了无法被其他补偿 | 最贴近我们病根的一篇：**我们的 reward 就是加性多分项，gap/speed/rel_anchor 竞争 ⇒ 出现"牺牲速度精度换少超速"完全在预料内**。动作：把"加性→乘性/目标归一化"列为"调权重"路线的一个**具体候选机制**（换机制 ⇒ 从头训，合法），非简单调 $w_k$ |
| **Lu et al. 2026**《Uncovering Cross-Objective Interference》，arXiv:2602.06869 | LLM 对齐 / **一手理论+实证** | 形式化 cross-objective interference：标量化训练只改善部分目标、其余退化；局部协方差律（目标改善/退化一阶取决于其 reward 与标量化分数的协方差符号），提出 COVER 单侧提权控制器 | 提供**"调权重"路线的算法化参考**：从"手动扫 $w_k$"升级为"按协方差符号单边提权"，与我们"奖励分项拉扯"的诊断精确对应。跨领域，只借思想不搬代码 |
| **Xu et al. 2026**《Understanding and Preventing Entropy Collapse (OPEFO)》，arXiv:2605.11491 | LLM RLVR / **一手实证** | 从 token 级熵流视角统一解释熵塌缩，指出熵正则"无差别增熵、后期可能过度增长且可能压制 advantage 信号致退化" | 与 AER 互证：**熵正则不是单调有益，过度增熵本身致退化**。作 AER 的佐证条目，引用以 AER 为主、此篇为辅 |

**对两条候选路线的文献裁定（供 ADR 取舍，不替拍板）**：

1. **"调训练配方（LR/熵）"路线**——文献支撑充分（AER + OPEFO 两篇一手实证）：熵过高确实会换来性能退化，且固定系数脆弱、宜自适应/设目标熵区间。我们熵升到 5.08 正是可核查的异常信号。**注意**：跨 LLM/RLVR 领域，映射到 MAPPO 连续控制属机制类比，须从头训验证，不得当同场景结论。
2. **"调平滑罚权重 / 奖励结构"路线**——文献支撑更贴机制本身（RE+AL 乘性组合 + COVER 协方差提权）：问题被定性为**加性标量化下竞争目标的结构性缺陷**，而非某个权重没调好；Skalse 理论进一步说明"调权重根治"在一般情形下不可能。**含义**：若选这条，宜改奖励**组合方式**（乘性/归一化/协方差自适应）而非继续手扫 $w_k$——后者正是 §0.8.1 A 类"扫参无支配解"的老路。
3. **共同结论**：两篇熵文献 + reward hacking 理论 + 多目标 interference 都指向同一件事——**继续用加性固定权重 + 依赖训练 rollout 健康假象，是重复失败模式**；无论选哪条路线，都必须保留"每 N 集确定性快评守门"（v20/v21 已两次实证有效），这与 §0.8.2 G1 第 4 问一致。


---

## 十三、领域对比维度横向表（2026-11-19 一手全文抽取）

> **用途**：写 Related Work 的"同行如何对比"段、确定主表该报哪些指标、以及回应"为什么不比 XX"。
> **性质**：全部为**一手全文抽取**（本地 `*.txt`/`fulltext`），行号即各文件内行号；P 级。
> **动机**：§二 已有"指标术语对照"、§三 已有"防追尾机制对照"，但**缺"各论文拿什么跟谁比"的横向总表**
> ⇒ 本节补这一缺口。抽取脚本 `tmp_scan_papers.py`/`tmp_extract_cmp.py`（root `tmp_*.py`，只在工作树）。

### 13.1 各论文的对比对象与报告指标

| 论文 | 对比对象（跟谁比） | 报告指标 | 一手出处 |
| :--- | :--- | :--- | :--- |
| **Wang2023**（同组前作，RL 操纵优化） | **司机驾驶 / 实车数据** | 运行时间、最大拉钩力、最大压钩力、纵向冲动 | `:28-29`、`:832-834`（−63 s / −8.93% / −16.00%） |
| **Wang2026** MTC-HRL（层级 RL） | **Standard D3QN**（单智能体 RL 同族基线） | 平均/最大**拉钩力**、平均/最大**压钩力**、能耗、收敛步数与时间 | TABLE 4 `:1222-1228`；FIGURE 15 `:1221`；收敛 `:1269-1275` |
| **Zhang2024** DQN（循环制动） | **Q-learning**（同组另一算法） | 制动性能对比表 | `:971-976`（Table 4） |
| **Hu2026** PMMASAC（编队） | **MATD3 等 MARL 算法**（baseline algorithms） | `spacing error`（±5% 达标）、`velocity error`（±2%）、`collision avoidance`（评价语） | `:1342`、`:500`、`:1234` |
| **Guo2025**（MARL 编队共识） | **其它车头时距策略** | 平均 `spacing error`（−8.3%）、`1/TTC`、`TET`、`TIT` | `:43`、`:1136`、`:832-848`、`:1105-1153` |
| **Ma2025**（多列 MADDPG 重载） | ① **非解耦策略** ② **普通 MADDPG** | 运行效率（travel time）、能耗（+2.03% 效率 / +1.21% 能耗）、奖励收敛曲线 | `:598-601`、`:641-650`、`:659-688` |
| **Song2026 MAPPO**（APF-MAPPO 重载列车组） | **Standard MAPPO**（同算法基线） | **四个维度**：训练收敛 / 跟踪精度 / 运行安全 / 能耗；间距误差（310 m → ~130 m，**−58%**）、**内部纵向车钩力** | `:58-61`、`:709-711`、`:1194-1199`、`:1378` |
| **Song2026** Tube-MPC | （无算法基线；原文**报数项**有限） | 速度跟踪误差、间距误差（0.44 / 0.66 m）；**车钩力原文未报数** | §8.5 `:2589-2600`、`:2763-2770`、`:2792-2796` |
| **Wang2025** CCDC（多列 DMPC） | （MPC 家族内部比较） | 追踪间隔硬约束 + **车钩力硬约束 `|f_in| ≤ 2000 kN`** | `:443-453` |

### 13.2 领域指标的六个家族（归纳，可直接用于 Related Work 的指标段）

| 家族 | 常见表述 | 方向 | 谁用 |
| :--- | :--- | :--- | :--- |
| ① 编队几何 | `spacing error` / `net spacing` / `safe distance` | 越小越好 | Hu2026、Guo2025、Song2026×2、Wang2025 |
| ② 速度跟踪 | `velocity error` / `speed tracking error` | 越小越好 | Hu2026、Song2026×2、Wang2023 |
| ③ 安全（软证据） | `1/TTC`、`TET`、`TIT`、`collision avoidance` | 1/TTC·TET·TIT **越小越安全**；collision avoidance 为**约束**非指标 | Guo2025、Hu2026 |
| ④ 车钩力 | `coupler force`（本地编队类文献**无同类多列车钩指标**） | ≤1000 kN 硬底线 | Wang2023、Wang2026、Song2026-MAPPO、Wang2025 |
| ⑤ 能耗 | energy consumption | 越小越好 | Wang2026、Ma2025、Song2026-MAPPO |
| ⑥ 效率 | travel time | 越小越好 | Wang2023、Ma2025 |

⚠️ **口径要点**：③ 的三个指标方向容易记反（`1/TTC`/`TET`/`TIT` 都是**越小越安全**，见 §二 警示行）；
④ 的"本地编队类文献无同类多列车钩指标"是 `[I]` 级结论（§二表），**引用时不得扩大**。

### 13.3 对比范式分三类——我们的位置在第三类

| 范式 | 谁用 | 对比对象 | 对本项目的含义 |
| :--- | :--- | :--- | :--- |
| ① **与人工/实车比** | Wang2023 | 司机驾驶 | 我们无实车对照；其 **−8.93% 最大拉钩力** 曾作 ADR-071 判据锚；**2026-11-29 ADR-099 退役 1180 目标**，现仅作文献量级参考，不作现行判据 |
| ② **与同算法简化版比**（消融式） | Wang2026（D3QN）、Zhang2024（Q-learning）、Hu2026（MATD3）、Ma2025（非解耦 / 普通 MADDPG）、Song2026-MAPPO（Standard MAPPO） | 自己的简化版 | **我们不设独立消融列**（ADR-042：真实运营中不存在"三列群组各自独立运行"的工况）。⚠️ 审稿人若要求，回应预案 = 结构性论证（ADR-042），**不得**补做不可运行的独立组 |
| ③ **与模型优化范式比** | **本项目** | **Tube MPC**（优化范式代表） | **主 claim 所在**（相对 Tube MPC 的编队指标收益 + 达标口径，ADR-042 × ADR-096） |

⇒ **领域主流是 ②，我们是 ③**：这不是我们的短板，而是问题性质不同（真实运营无"同算法简化版"的可运行工况）。但 ③ 的代价是**必须赢过 Tube MPC**，且**不能靠车钩力取胜**（§1.6 禁列）⇒ 只能靠 ① 编队几何 + ② 速度跟踪两个家族取胜。

> **⚠️ 2026-11-28 ADR-096 修订**：上表旧版把对照写成「规则层 1294 + Tube MPC」并把规则层列为**基线的另一半**。
> 该写法已废止——规则层是本文方法的内部执行器与安全兜底（ADR-013/065），在文献里同类的规则/启发式层
> 也都是**方法组件**（Jing2025 的 heuristic guidance）或**消融项**（Hu2026 §4.4），**没有作对照行的先例**（§13.7 一手核验）。

### 13.4 `Song2026 MAPPO`：与本项目重合度最高的一篇（Related Work 须正面处理）

**该文事实**：`03_formation/Song2026_MAPPO_fulltext.txt`（DOI 前缀 10.61951/SciencepaperOnline.202605.0114）。
多列独立重载列车组成运行组（虚拟编组 / V2V / CBTC 背景），MAPPO + **势场安全引导奖励** + 多目标优化奖励；
动作 = 连续标量 `u_i ∈ [−1,1]`（正=牵引开度，负=空压/动态制动等级）；观测 = 净间距 `Δs_{i,i−1}`、
相对速度 `Δv`、相对参考速度误差 `e_v`、线路特征 `ϕ(s)`（坡度/曲线半径/限速）。

**逐项重合度**：

| 维度 | Song2026 MAPPO | 本项目 | 判定 |
| :--- | :--- | :--- | :--- |
| 算法 | MAPPO | MAPPO | **同** |
| 观测 | 净间距 + 相对速度 + 速度跟踪误差 + 线路特征 | 列距误差 obs[10] + 相对速度 obs[11] + 级位等 | **高度重合** |
| 奖励三项 | 速度跟踪误差 + **列距保持误差** + **相对速度误差**（Eq.5，权重 α1/α2/α3） | `speed_band` + `gap_eff` + `rel_anchor` | **几乎逐项对应** ⇒ **我们的奖励项选择不是创新点，不得作卖点主张** |
| 安全机制 | **势场引导奖励（软约束）**；原文自陈 "soft constraints of reward functions … cannot mathematically guarantee hard physical constraints"（`:134`） | **车钩力断面力硬顶 + veto 式安全层** | **可主张的差异（我们回应了它自陈的缺口）** |
| 车钩力 | 作为安全指标（内部纵向车钩力，`:1378`） | 同（断面力口径，硬约束） | 同为指标，但保证强度不同 |
| 对比对象 | **Standard MAPPO**（同算法基线） | 规则层 + Tube MPC（传统方法） | **范式不同**（见 13.3） |
| 间距口径 | 期望间距 **~2 km**（经济巡航间距），误差 310→130 m | `d_eff` = **128.7 m** | **量纲口径不同 ⇒ 数字不可并列**（其 130 m ≈ 其期望的 6.5%；我们的 495 m ≈ 期望的 385%） |
| 场景 | 虚拟编组 + 自建纵向动力学模型 | 朔黄**真实**纵断面 49.6 km + 10 988 t×3 列 + MT-2 钩缓（含缓解波传播与分段衰减）+ 曲线附加阻力 | 物理与工况不同源 |
| 长大下坡循环制动 | 无（参考速度剖面驱动） | 核心工况；AB 充风时序 222 s、派生与缓解相位 | 我们独有 |

**⇒ 对论文的三条硬约束**：
1. **奖励三项的选择不得作创新主张**（与 Song2026 几乎逐项对应）；可主张的差异在**组合方式**（协方差单边提权 vs 加性固定权重 vs 势场引导）与**约束保证强度**。
2. **其"软约束无法数学保证硬物理约束"的自陈**（`:134`）是我们安全层 delta 的**正面引用依据**——但须写成"该文自陈其势场奖励属软约束"，**不得写成"同行做不到"**（Ma2025 已有动作掩码，见 §3.3 C-LIT-05 限定）。
3. **其间距数字不得与我们的并列**：期望间距差 15 倍（2 km vs 128.7 m），必须先声明口径。

### 13.5 领域内"峰值不作胜出主张"的先例（支撑本项目 §1.6 口径）

Wang2026（最接近本项目范式的一篇）的对比表中，**其"更优"方法的最大拉钩力 315.67 kN 高于基线 D3QN 的 177.77 kN（+77%）、最大压钩力 −301.96 vs −240.16 kN**，论文原文的解释是：在非空气制动段"由于速度与准点目标优先级更高，本方法采用更大的控制输出与更频繁的切换，因此这些段的钩力增加，可解释为**以部分乘坐舒适性换取显著的提速改善**；但总钩力仍约束在 1000 kN 内（`:1242-1250`）。

⇒ **领域内主流做法即：改进方法的车钩力峰值可高于基线，只要总钩力受控、并明确说明这是"以舒适换效率"的权衡。** 这与本项目 §1.6"车钩力只作底线达成记录、不作对比胜出主张"一致，且**给了我们可引用的先例**（不必自己承担"为何不比峰值"的说服成本）。
⚠️ 但**不得反向使用**：本文 peak 若最终不优于基线，仍按 §1.6 只报底线达成，不写成胜负。

### 13.6 本节暴露的缺口（待补，勿当已完成）

- **未覆盖**：Song2026-MAPPO 的完整数值表（能耗/安全/收敛的逐项数值未抄录）、Li2024/2025（CBF）的对比实验设置、Fu2019、Lu2025 等的对比对象未逐篇抽取（§二/§三 已有其指标与机制层面的记录）。
- **已补（2026-11-28，§13.7）**：Jing2025、Si2025、Hua2024 的对比对象已逐篇抽取；同时补齐「规则/启发式层在文献中的位置」整条线。
- **已补（2026-12-03，§13.9）**：seed 数量与训练预算的横向对照。本项目现为 3 seed（§19.96）；ADR-042 要求 H1/H2 为 5 seed 显著性，**尚未满足**，这是主表写法的硬前提。
- **未做**：Song2026-MAPPO 与我们的编组规模/线路逐项口径差（间距期望、编组吨位、线路）正式对照表（§8.5 已为 Tube-MPC 立同型对照，可照其体例补）。

### 13.7 2026-11-28 复检：**没有**以循环制动规则层作对照行的先例（ADR-096 的文献依据）

> **触发**：owner 2026-11-28 拍板「规则层已经不是组件（对照物）了，所以没有在主表中存在的意义；文献也没有跟循环制动进行对比的」。
> 本节用本地**一手全文**逐篇核实该判断——不是为了给结论找理由，而是确定「我们的对照集有没有偏离领域惯例」。

| 论文 | 对照行（跟谁比） | 规则/启发式在文中的位置 | 一手出处 |
| :--- | :--- | :--- | :--- |
| **Zhang2024**（Q-learning，长大下坡循环制动） | **无外部对照行**：只比不同入口速度 / 超参组 | 讨论循环制动规则，但**不作对照行** | `:654-671`、Table 5 `:699`、`:114` |
| **Jing2025**（VCTS，混合启发式 MAPPO） | **MAA3C**（学习算法） | 启发式 = **方法内部状态引导**，`heuristic usage rate` 0.3 起衰减；自述"超越单用启发式" | `:622-645`、`:856-916`、`:1021-1024`、`:1260-1262` |
| **Si2025**（Dueling DQN） | **DQN**（同族算法） | — | `:569-570`、`:617` |
| **Hu2026**（PMMASAC） | **MATD3 / MADDPG / MAPPO / MASAC**（学习族） | 组件移除 = **ablation**（PER / Mamba） | `:1342-1347`、`:1373-1389` |
| **Song2026 MAPPO** | **Standard MAPPO** | PID 只在 related work 作方法局限性讨论 | `:58-61`、`:709-711`、`:87-96` |
| **Wang2026**（MTC-HRL） | **D3QN**（单智能体 RL） | — | `:1206-1228`、`:1269-1275` |
| **Ma2025**（多列 MADDPG） | 非解耦策略 / 普通 MADDPG | — | `:598-601`、`:641-650` |
| **Hua2024**（MARL CACC，CAV 编队） | 学习族内部比较 | `rule-based` 仅作**相关工作的方法类别**，不是对照行 | `:63-87` |
| **Wang2025 CCDC**（多列 DMPC） | MPC 家族内部 | — | `:443-453` |

**结论（四条，均为一手抽取 / 摘要级核实）**：

1. **决定性的单篇**：与本书任务最接近的 Zhang2024（同一工况：长大下坡 + 循环空气制动 + RL）**根本没有外部对照行**，
   只比自己的入口速度/超参数组合 ⇒「必须拿循环制动规则当基线」不是领域惯例。
2. **规则/启发式层在文献里的两种合法身份**：**方法内部引导**（Jing2025）或**消融项**（Hu2026 §4.4）；
   **本地库内没有一篇**把它单列为独立对照行。
3. **反例（2026-11-28 联网补检，必须并列写，否则「没有先例」会被证伪）**：
   Zhang 等 2025《Optimization Study of Pneumatic–Electric Combined Braking Strategy for 30,000-ton Heavy-Haul Trains》
   （Actuators 14(1):40，DOI `10.3390/act14010040`，CC-BY）**比了"conventional / traditional braking strategy"**——
   摘要原文：*"The two proposed braking strategies reduce the maximum longitudinal forces by 20.27% and 47.83%, respectively,
   compared to conventional approaches."*，其"传统策略"= 三机车电制动力**同步施加**（其优化 = 90/300/300 kN + 30 s 延迟）。
   ⇒ 性质判定：这是**同一方法族内的参数/策略变体对照**（范式 ②），**不是**拿一套行业循环制动规则层当外部基线；
   且它是优化研究（非 RL），没有速度带/列距/达标率一类编队指标。
4. **「rule-based」只作为相关工作的方法类别**出现（Hua2024，且是 CAV 编队而非重载循环制动）。
⇒ 精确表述应为：**本地库 35 篇与联网抽检中，未见把"循环制动规则层"当作独立基线方法（含编队指标评测）的先例；
已有的是"传统参数策略 vs 优化参数策略"的同族变体对照（Zhang2025）**。ADR-096 的"规则层是方法组件、不作基线"与此一致，
但**不能写成"文献从不与传统策略比较"**——那句是错的。

### 13.8 泛化口径：文献没有"劣化有界"的阈值，跨线零微调也几乎没有先例

- **Hu2026 §4.7** 的泛化实验 = 四个**训练中未见的工况**（CR / SR / DA / RRS），报绝对值与基线对照，
  **未预设任何劣化阈值**（`:1524-1563`、Table 8 `:1565`）。
- **本地全文库 35 篇中没有跨线/未见线路零微调的评估**：检索 `unseen line` / `different line` / `cross-line` /
  `zero-shot` / `out-of-distribution` / `OOD`，唯一相关命中是 Song2026 对 OOD 风险的**定性**讨论（`:135`）
  与一篇抓取文献参考文献里的零样本 sim-to-real（`:1591`）。
- **±5% / ±2% 的身份**：Hu2026 里它是**稳态耦合判据**（既作全局奖励触发线 `:500`，又作评价口径 `:1234`
  "spacing error within ±5% and velocity error within ±2%"），**不是泛化界限**。

⇒ 对本项目 H3 的直接含义：**「域外劣化有界」在文献里没有可引用的阈值**，任何 X% 都是本项目自定协议（必须标注、不可写成文献口径）。
更稳的写法是**沿用同一 ±5%/±2% 判据**在留出段上判"是否仍在稳态带内"——本项目留出段 `gap_err_mean` 57.9 m，
按 `d_eff=128.7 m` 的 5% ≈ 6.4 m 换算（**推定口径**，与 Hu2026 的相对误差定义对齐），远不在带内。

- **相关**：§二（指标术语）、§三（防追尾机制与保证强度）、§8.5（Tube-MPC 对比行口径边界）、§8.6（可写/不可写裁定）、§11.2（方法设计对标表）；`RESEARCH_POSITIONING.md` §1.6（claim 定调）、§1.7（安全边界）、`DECISIONS.md` ADR-096。


---

### 13.9 训练预算、seed 与车钩力位置（本地 MARL 全文横向，2026-12-03）

> **范围**：只记 §13.1 / §13.7 未覆盖的三个维度——训练预算、seed 报告、车钩力位置。对比对象见 §13.1 / §13.7，此处不重复。
> **行号**：各文件 `docs/papers/03_formation/*_fulltext.txt` 内行号（Jing2025 为近似行段）。

| 论文 | 场景 | 训练预算（原文单位） | 环境步（换算） | seed | 车钩力位置 |
|---|---|---|---|---|---|
| Song2026 MAPPO | 重载群组 | 2000 episodes；约 1200 后趋稳（`:718`、`:721`、`:806`） | 未报 | 全文未报 seed | 进**模型**（非线性弹簧-阻尼，`:191`）与**安全指标**（`:1378`），不进奖励 |
| Zhang2021 MADRL | 列车编队（虚拟耦合） | 200 episodes，每集数百步（`:805`、`:908`） | 未报 | 未报 | 无（虚拟耦合，`:58`） |
| Ma2025 GO-MADDPG | 重载群组 | Table II 上限版式错位，未能从文本核实 | — | 单次对比，无 seed（`:596–688`） | 无（单质点；全文未涉） |
| Hu2026 PM-MASAC | 高铁虚拟编组 | 800 采样 episode，每集 ≤2000 步（`:1208–1211`） | 上限约 1.6 M（推定，未核每集是否满额） | **固定 seed 58，单 seed**（`:1220`） | 无；自陈未建车厢间惯性（future work） |
| Hua2024 BDC-MARL | CACC 汽车编队 | 6×10⁵ 步（`:531`） | 6×10⁵ | 训练 3 seed；评估 50 seed（`:539`、`:665`） | 无 |
| Jing2025 HHG-MAPPO | VCTS（CBTC） | 78–80 次迭代；每迭代 20 步/集、10 次策略更新；target 每 200 集更新（迭代数段约 `:1075–1080`） | 未报 | min–max 带覆盖多 seed，数量未报（`:1120`） | 未见 |
| Guo2025 LSTM-MAPPO | CAV 车队 | 收敛约 340 epoch（`:819`） | 未报 | 未报 | 无（车辆） |

**结论与口径规则**：

1. **文献的"集"不可直接比较**。有的是 episode，有的是迭代，有的只报步数。比较只能用"环境步 + 更新次数 + seed 数"三者。
2. **本项目的"20 集"实为 20 次 PPO 更新**。配置 `episodes: 20` 对应一次更新，每次更新跑 `n_env=4` 条整程轨迹（`src/trainer/train_runner.py`），w20 共约 2.52 M 环境步（见 `PROGRESS_2026-12.md` §0.1）。`PROJECT_PIPELINE.md` R6 写的"20 集 × 31 500 步 = 630 000 步"与此不一致，待核是哪一批配置。
3. **禁止写"20 集 vs 2000 集"**。可写的是："20 次更新（约 2.5 M 环境步）下策略未收敛，结论限定于该预算"。
4. **seed**：本项目 3 seed；文献里单 seed（Hu2026、Ma2025）与未报告（Song2026、Zhang2021）并不少见，但 ADR-042 对 H1/H2 要求 5 seed，**本项目尚未满足**。
5. **车钩力**：本批 7 篇中，只有 Song2026 把车钩力放进模型与安全指标，且不进奖励；其余 6 篇要么没有车钩力（虚拟耦合 / 车辆 / 单质点），要么未见。与 C-GAP-01 的"车钩力进 RL 决策目标"空格一致。

---

## 十四、2026-11-25 联网系统检索：方法类别与可迁移边界（三方向交叉，非单篇结论）

> 检索方式：三个不同方向各一次联网检索（① 空气制动时滞建模+RL；② MARL 车钩力降幅；③ CBF/安全滤波+车钩力），交叉比对十余篇，按"方法类别 / 指标口径 / 场景"三要素记录。本节只记**检索到的事实与边界**，不构成机制结论、不构成方向拍板、不构成开机许可。

### 14.1 有明确钩力降幅的成果——都是单智能体，不能记到 MARL 头上

| 文献 | 方法类别 | 指标口径 | 场景 |
|:--|:--|:--|:--|
| ICIRT 2025（`10.1109/ICIRT66379.2025.11216684`） | **单智能体 DQN** + 简化动力学 + 多参数空气制动等效模型 + 循环制动约束 | 最大**拉力** −9.64%、最大**压力** −28.77% | 2 万 t、200+ 辆、长大下坡循环制动，仿真 |
| Wang2026 MTC-HRL（`10.1049/itr2.70254`） | 分层（事件驱动分段 + 子策略并行 + 顶层 DP） | **收敛速度 +40%**、钩力限制 1100 kN | 单列、340 km 真实线路，仿真 |

**边界**：40% 是收敛收益不是钩力降幅；9.64%/28.77% 是单智能体结果。拉钩力与压钩力降幅差 3 倍，引用时必须分开，不得写"最大车钩力降低 X%"。

### 14.2 真多智能体 + 车钩力的公开工作——无量化降幅

- **清华学位论文《基于深度强化学习的货运列车自动驾驶控制方法研究》**（`newetds.lib.tsinghua.edu.cn`，sysId 266610）：针对重载货运**巡航段多机车同步控制车钩力过大**，提出 **IDS（延时经验采样）+ IDQN（独立深度 Q 学习）** 的多智能体异步控车——主控机车车钩力信息经经验回放池的延时采样传播给从控机车。**定性**提升巡航控车性能，**未给降幅数字**。场景 = 巡航段，与本项目长大下坡循环制动不同。
- 专利 CN120178720A：分层多智能体 + PPO，细化到车辆级异步制动，依赖 **ECP**（电控空气制动）硬件；定性表述、无数字。
- 开源复现 `Chano363/MultiAgent`（即本项目早期形态）：MAPPO + 规则 ATP，≤1000 kN 硬约束下间距 −23% / 能耗 −19%；**车钩力只作约束被守住，无相对基线降幅**；学生项目、未同行评审。

**检索缺口**：公开范围内**未检索到**同时满足"真多智能体 + 明确车钩力降幅 + 实车验证"三项的成果。这是文献层面的空白，不是本项目已填补的空白。

### 14.3 时滞建模的共识与量化锚

- **分车段异质化时滞是当前精度增量**：Liu Q. 等（*Control Engineering Practice* 2025, 163:106392）用贝叶斯优化估计**每节车辆各自**未知时滞，嵌入多质点机理模型 + 滑窗 LSTM 补偿未建模动态；指出传统模型"把各车时滞当作相等"是通病。
- 量级锚（不同编组/线路，**跨文献不得直接换算**）：制动波速建议 180–250 m/s；实测减压 50 kPa 时 163 m/s、100 kPa 时 202 m/s；列尾延时 2→4 s ⇒ 压钩力 +25.24% / 拉钩力 +14%；可控列尾延时 3 s 改善同步性；尾部充风装置使最大拉钩力 780→489 kN（−37%）；制动缸活塞行程 190 vs 145 mm ⇒ 压钩力降 33–36% 但制动距离增 34–37%。
- 减压量双重作用（大秦 2 万 t，一维等温管道传播 + 多质点）：减压 50→170 kPa 时拉伸/压缩峰 346.64/357.73 → 2319.98/2499.56 kN；峰值**时域集中在缓解阶段**、空间上随减压量从从控机车邻近向中部迁移。
- **对本项目的可迁移性边界**：本项目 `braking.py` 已有传播波速、段间 C_β 衰减（赵紫宁表 5-5）、L6 列尾压强梯度；"分车段异质化时滞"尚未建模，但需要实车/高保真流体仿真数据，零机时无法补齐（与 §11.2"制动性能时变性缺 LKJ 实车数据"同型）。

### 14.4 CBF/安全滤波路线：车钩力硬约束的公开空白

- Li/Tong/Giua（ITSC 2025，`10.1109/ITSC60802.2025.11423090`）：VC 跟随，RBD 安全定义 + **HOCBF** + 序列 QP，分散式、实时；动机是**规避机械车钩**，车钩力是被绕开的问题而非被约束的目标。
- Zhu/Li/Xiao/Gan（ICoCTA 2025，`10.1109/ICoCTA66834.2025.11337246`）：**最贴近"车钩力约束"**——用弹簧-阻尼模型把车钩力约束转成车厢状态约束，再用**统一屏障函数**做约束变换，接自适应滑模；**是约束变换，不是 QP 安全滤波**。
- 中文 CBF 重载虚拟编组（《铁道科学与工程学报》2025, 22(10)）：只做安全间距约束，明确提到车钩断裂风险但**未写成约束**。
- **理论警示**：Choi 等（arXiv:2508.07684）指出 CBF 单边约束可保证状态安全却导致**内部状态发散**，给出 CBF 最小相位条件——正对应"间距安全但车钩力持续增长"的风险。
- **公开空白**：未检索到把"车钩力约束"直接写成 CBF 并构成 QP 安全滤波的已发表工作；ICoCTA2025 是中间步骤，且其 QP 参数/车钩力上下限未能从公开摘要核实。

### 14.5 对本项目的净含义（检索事实层，不是方向建议）

1. 本项目创新点（多列群组 × 车钩力进 RL 目标 × MARL）在公开文献中**确有占位空白**（14.2 的检索缺口），但空白存在不等于我们的方案已填——主表 H1/H2 数未齐（见 §10）。
2. IDS+IDQN 是唯一同时贴"多智能体 + 车钩力 + 时滞"三特征的公开工作，但**巡航段**、无降幅、全文未获取；不得仅凭摘要当施工图依据。
3. 时滞分车段异质化、缓解阶段峰值、CBF 车钩力硬约束是三个文献可锚的增量点，但前两个缺数据、第三个在公开范围内无成熟先例——与 §11.2 对标表"未搬运件"的可执行性结论（诊断 §19.86）一致。

**证据边界**：全部来自公开摘要/检索结果页，部分 IEEE 会议论文仅索引页可见（HOCBF 相对阶、QP 参数、车钩力上下限未核实）；跨文献数值编组/线路/模型精度不同，不得横向换算；本节只记检索事实与边界，不产出判据、不改已定决策。
