# 文档导航地图（唯一索引）

> 本文件是项目**所有文档**的入口。任何查找先来这里；找到 `computer://`/相对链接即可跳转。
> 职责分层、模板、规范见 `docs/rules/README.md`。新建文档先读 `docs/rules/CHECKLIST_NEW_DOC.md`。

## 快速导航

| 想找                   | 去哪                                                                       |
| -------------------- | ------------------------------------------------------------------------ |
| **代码知识库（改码前速查）**     | `docs/knowledge/TRAIN_DYNAMICS_KNOWLEDGE_BASE.md` · `knowledge/TRAIN_ENV_SAFETY_KNOWLEDGE_BASE.md` · `knowledge/RL_TRAINING_EVAL_KNOWLEDGE_BASE.md` · `knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` |
| 项目总览（两阶段脉络 / 快速开始 / 目录结构） | `../README.md`（仓库根，2026-11-12 起总览移到此处） |
| 开工前硬约束（AI agent / 自动化执行入口） | `../AGENTS.md`（仓库根：环境 / 六条硬红线 / 开工前必读表 / 真源优先级；职责边界见 `rules/README.md` §六） |
| 任务清单 / 下一步 / 工程债 | [负责人计划 §〇](PROJECT_PIPELINE.md) · [研究路线](reports/windows/project_research_20261227.md) · [DCG 设计专项](reports/windows/stage1a_branches_20261227.md#p1深度协调图方法设计) |
| 交接与日志 | [RESULT：当前交接与回执](logs/RESULT.md) · [历史交接归档](logs/RESULT_HISTORY.md) · [PROCESS：过程](logs/PROCESS.md) · [PROGRESS：执行流水与验收证据](logs/progress/PROGRESS_2026-12.md) |
| **多 Agent 审查机制 / 架构流水线** | `docs/rules/CROSS_AGENT_REVIEW.md` §十（规则正文）· `docs/logs/progress/MULTIAGENT_PROGRESS_2026-12.md`（执行流水）；入口：`cross-agent-review` skill + `scripts/review/status.py` |
| 研究定位 / 创新点 / 文献库     | `docs/RESEARCH_POSITIONING.md`                                           |
| **技术/公式 → 论文 引用索引**  | `docs/REFERENCE_INDEX.md`（写作速查）                                    |
| **文献讨论成果（证据/口径/机制）** | `docs/papers/LITERATURE_FINDINGS.md`（指标术语对照 · 防追尾机制分级 · ATP 诚实边界 · §七 核心文献结论处不足原文+中译；写 Related Work / 指标表 / GAP 段前读） |
| 论文↔项目验证基准（对照）        | `docs/VALIDATION_BASELINE.md`                                            |
| 验证执行日志（V 系列过程记录）     | `docs/logs/verification/`（按月/按 V 拆分）                               |
| 实验/诊断数据记录（按月拆分）     | `docs/logs/diagnostics/`（`DIAGNOSTICS_YYYY-MM.md`）                      |
| 阶段二执行流水（按月拆分）       | `docs/logs/progress/`（`PROGRESS_YYYY-MM.md`，2026-10-12 自 `PROJECT_PIPELINE.md` 拆出，append-only） |
| 多 Agent 架构执行流水（按月拆分） | `docs/logs/progress/MULTIAGENT_PROGRESS_2026-12.md`（append-only） |
| **新**重大决策记录（ADR）     | `docs/logs/decisions/DECISIONS.md`                                      |
| 踩坑 / 失败教训            | `docs/logs/learnings/LEARNINGS.md`                                      |
| 每日工作日志（timeline）     | `docs/logs/README.md`（→ `.codebuddy/memory/`)                            |
| **目标会议截稿时间**      | `docs/TARGET_CONFERENCE.md`（SSOT：候选会议 + 截稿/通知/会期/出版检索，2027-01-02 官网核实；旧版检索汇总在 `reports/archive/项目介绍和问题简述.md` §8，已冻结） |
| 论文稿 / 投稿            | `docs/submission/`（`paper_iccar2027/` 旧 ICCAR 稿与 claim 证据、`paper_20261119/` 旧分节草稿；均为历史稿，不作现行研究路线依据） |
| 旧论文复现参考（历史）       | `docs/REPRODUCIBILITY.md`                                                |
| **文献库目录清单（文件→元数据）** | `docs/papers/README.md`（新增文献必登记；含主题分类表 + 待补清单 + 子目录结构） |
| 文献 PDF / 信息卡         | `docs/papers/`（按主题分 5 个子目录：`01_coupler_physics/` 车钩与物理仿真 · `02_rl/` 强化学习 · `03_formation/` 列车编队 · `04_safety_mpc/` 安全层/MPC · `05_energy_other/` 节能/其他；重要文献配同名 `.md` 信息卡 + `_fulltext.txt` 全文检索件，信息卡为该文献数据 SSOT；例 `papers/01_coupler_physics/Zhao2022_AirBrakeRefinedModeling_Optimization.md`） |
| 规范 / 模板 / checklist  | `docs/rules/`                                                            |
| 汇报 / 交流材料           | `docs/reports/`（按功能分：`briefs/` 决策简报与导师汇报 · `windows/` 开窗票据与云窗口检查单 · `team/` 队友任务单与交付 · `archive/` 旧调研/项目介绍等非 SSOT 交流文档 · `figures/` 汇报图 · `ppt_talk/` 各次汇报 PPT 与讲稿 · `controller_takeover_20261017/` 历史控制器诊断档案） |
| 旧汇报 PPT / 讲稿        | `docs/reports/ppt_talk/`（`report_20260902` / `20260930` / `20261002`、`midterm_20261018`、`midterm_20261114`；原生成脚本与 node_modules 已按 owner 确认的无用临时脚本清理） |
| 世界模型 / 数字孪生调研（2026-11-07） | `docs/reports/archive/世界模型与数字孪生_调研与答辩叙事_20261107.md`（事实、判断、2 页答辩草稿、短中期路线） |
| 阶段一（无人机编队）存档         | `docs/logs/progress/ARCHIVE_PHASE1_UAV.md`（2026-11-12 自 `PROJECT_PIPELINE.md` 迁出；含收敛数据、遗留问题、早期通用流程。注：`history/` 是阶段二早期代码，不是阶段一成果）      |

## 文责治理（强规范，写文档前必读）

**SSOT（单一事实源）**
- 每条数据只在产生它的文档出现一次，他处一律用链接引用，**绝不复制粘贴**。
- 新增内容先判断写进哪个角色（判断树见 `rules/README.md` 第四节），不混装、不重复建位。

**追加 / 拆分 / 立论三态**
- **流水**（诊断 / 决策 / 教训 / 日志）：`append-only`，老内容绝不覆盖；新增一律 `### 小节-日期` 追加。
- **立论**（RESEARCH_POSITIONING / 论文 / 规范）：可覆盖式修订，动机存档进 ADR；被推翻的论断原位标 `superseded` 并指向新结果。
- **超阈值拆分**：单文件接近 ~200KB 必须按 `类型/时间` 物理拆分，旧位置留薄 stub（`supersedes` + 索引链接）延续旧链接，并同步登记本文件（导航）。决策分卷由 `scripts/check_decisions_pages.py` 守卫（单卷 ≤200KB、索引存在且链接齐全、ADR 不跨卷重复）；其他文档类型仍按本条人工规范执行。

**自动扫描禁止项（每次改动自查）**
1. **孤儿文件**：不被任何文档索引、无 git 历史的纯重复副本 → 删（如曾有的 `logs/dianostics_backup.md`，与他人字节相同且零引用）。
2. **失效引用**：指向不存在文档的链接 → 删引用行，不为不存在文件建占位页。
3. **构建垃圾**：LaTeX `*.aux` / `*.log`、临时脚本 → 加 `.gitignore`（`*.aux` / `*.log`），不进仓库。
4. **职责重叠**：与 `README.md`（唯一入口）导航重复的索引文件 → 归档并声明"以 README 为准"。导航信息应并入 README 而非另建索引文件。
5. **备份冗余**：文件已被拆分且 git 已跟踪原始大文件（`git log` 可恢复）时，旧整文件快照可删；git 历史就是最终备份。

**改文档走 review**
- 重要文档随代码进 git，只提交经确认的改动；导航登记在增删文档时同步。
- 复用模板：计划 / 失败 / 经验分别用 `rules/TEMPLATE_*.md`。

## 文档全集（按角色）

### 主文档（active）

| 文档                                | 角色                           | 状态     |
| --------------------------------- | ---------------------------- | ------ |
| `knowledge/TRAIN_DYNAMICS_KNOWLEDGE_BASE.md` | 代码知识库：列车动力学仿真引擎             | active |
| `knowledge/TRAIN_ENV_SAFETY_KNOWLEDGE_BASE.md` | 代码知识库：编队训练环境与安全层           | active |
| `knowledge/RL_TRAINING_EVAL_KNOWLEDGE_BASE.md` | 代码知识库：RL 训练评估框架            | active |
| `knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md`  | 代码知识库：MPC 对比基线（**现行对照 = 自建标准 MPC + Standard MAPPO，不再复现 Tube MPC/NMPC；口径以 `PROJECT_PIPELINE.md` §0.5 与 `DECISIONS.md` ADR-122/133 为准；本文顶部覆盖说明与 §10 旧 NMPC/Tube MPC 仅历史/内部参考**） | active |
| `PROJECT_PIPELINE.md`             | **仅 §〇 写现状**（覆盖式修订）；§一/§二 只放历史与流水的索引                           | active |
| `multiagentarch_pipeline.md` | —（已删除，2026-12-19；规则看 `rules/CROSS_AGENT_REVIEW.md` §十，流水看 `logs/progress/MULTIAGENT_PROGRESS_2026-12.md`） | removed |
| `RESEARCH_POSITIONING.md`         | 研究定位与现行路线（当前唯一版本） | active |
| `REFERENCE_INDEX.md`              | 引用索引（技术/公式→论文，写作速查）          | active |
| `papers/LITERATURE_FINDINGS.md`   | 文献讨论成果：逐篇证据 + 指标术语对照 + 防追尾机制分级 + ATP 诚实边界 + §七 核心文献结论处的不足（原文/中译/行号）（`RESEARCH_POSITIONING.md` §1.7 的证据层） | active |
| `VALIDATION_BASELINE.md`          | 验证基准对照（2026-09-01 已拆 V日志/诊断） | active |
| `logs/decisions/DECISIONS.md`     | 决策记录索引（ADR 正文按时间分卷：`DECISIONS_2026-08_09.md` / `DECISIONS_2026-10.md` / `DECISIONS_2026-11A.md` / `DECISIONS_2026-11B.md` / `DECISIONS_2026-12.md`；append-only） | active |
| `logs/RESULT_HISTORY.md`          | 历史交接与回执归档，不作授权或执行依据 | archived |
| `PROJECT_PIPELINE_HISTORY.md`     | 旧负责人计划、历史窗口、旧工程债与旧路线归档，不作执行依据 | archived |
| `RESEARCH_POSITIONING_HISTORY.md` | 旧版立论文档归档，只作历史文献与认识追溯 | archived |
| `logs/progress/PROGRESS_2026-08.md` / `PROGRESS_2026-09.md` / `PROGRESS_2026-10.md` / `PROGRESS_2026-11.md` | 阶段二执行流水（按月拆分，append-only；**一切带日期的计划/执行条目只在此处**，`PROJECT_PIPELINE.md` 只留索引） | active |
| `logs/progress/MULTIAGENT_PROGRESS_2026-12.md` | 多 Agent 架构执行流水（append-only） | active |
| `logs/diagnostics/DIAGNOSTICS_2026-08.md` / `DIAGNOSTICS_2026-09.md` / `DIAGNOSTICS_2026-09B.md` / `DIAGNOSTICS_2026-10.md` / `DIAGNOSTICS_2026-11.md` | 实验/诊断数据（按月拆分 + 体积拆分，append-only）       | active |
| `logs/verification/VERIFICATION_LOGS_V1.md` / `VERIFICATION_LOGS_V2.md` / `VERIFICATION_LOGS_V4.md` / `VERIFICATION_LOGS_V5.md` / `VERIFICATION_LOGS_V6.md` | V 系列验证执行日志（按 V 拆分，append-only） | active |
| `logs/verification/NEGATIVE_SEARCH_2026-11-08.md` | 车钩力峰值 <1000 kN 的反证检索台账（检索式/通道/召回/边界） | active |
| `logs/learnings/LEARNINGS.md`     | 踩坑 / 失败教训（append-only）                               | active |
| （ITSC_PAPER.md/.tex/.pdf 已删除） | 论文稿随目标会议更换移除（2026-10-19），重写时新建 | removed |
| `REPRODUCIBILITY.md`              | 旧论文与旧实验复现参考（历史） | archived |
| `TARGET_CONFERENCE.md`            | 目标会议截稿时间表（SSOT，2027-01-02 官网核实；过期条目已清除） | active |

### 治理层（rules）

| 文档                             | 用途                              |
| ------------------------------ | ------------------------------- |
| `rules/README.md`              | 规范总览 + 角色表 + 判断树                |
| `rules/TEMPLATE_WORKPLAN.md`   | 现行工作计划模板（写入 §〇 原位更新，含取舍五问简版） |
| `rules/TEMPLATE_FAILURE.md`    | 记录失败/踩坑模板                       |
| `rules/TEMPLATE_EXPERIENCE.md` | 沉淀可复用经验模板                       |
| `rules/CHECKLIST_NEW_DOC.md`   | 新建/修改文档清单                       |
| `rules/EXECUTION_RULES.md`     | 执行规范（原 PIPELINE 七）              |
| `rules/GIT_COMMIT_RULES.md`    | Git 提交规范（时机 / 粒度 / 提交前检查 / 历史整理须授权） |
| `rules/SERVER_OPS.md`          | **云服务器操作手册**（本机环境清单 / 资源台账 / 逐命令流程 / 凭据 / 计费模型 / 三种收尾与彻底清理 / 已知坑） |
| `logs/decisions/DECISIONS.md`  | 决策记录索引（ADR）
| `logs/decisions/DECISIONS_2026-08_09.md` / `DECISIONS_2026-10.md` / `DECISIONS_2026-11A.md` / `DECISIONS_2026-11B.md` / `DECISIONS_2026-12.md` | 决策记录分卷（按时间拆分，append-only） |
| `logs/diagnostics/DIAGNOSTICS_2026-08.md` / `DIAGNOSTICS_2026-09.md` / `DIAGNOSTICS_2026-09B.md` / `DIAGNOSTICS_2026-10.md` / `DIAGNOSTICS_2026-11.md` | 实验/诊断数据（按月 / 体积拆分） |
| `logs/verification/VERIFICATION_LOGS_V1.md` / `VERIFICATION_LOGS_V2.md` / `VERIFICATION_LOGS_V4.md` / `VERIFICATION_LOGS_V5.md` / `VERIFICATION_LOGS_V6.md` | V 系列验证执行日志（按 V 拆分） |
| `logs/verification/NEGATIVE_SEARCH_2026-11-08.md` | 车钩力峰值 <1000 kN 反证检索台账 |
| `logs/learnings/LEARNINGS.md`  | 踩坑 / 失败教训                        |
| `logs/README.md`               | 工作日志入口（指向 `.codebuddy/memory/`） |

### 归档区（archived，保留不删，标 status: archived）

| 文档                                                          | 说明                                     |
| ----------------------------------------------------------- | -------------------------------------- |
| （原 `ITSC_PAPER.tex` / `.pdf`）                            | 论文源稿，已删除（2026-10-19 目标会议更换），见 git 历史 |
| `logs/RESULT_HISTORY.md` | 历史交接单、验收回执与旧任务单。现行交接只看 `logs/RESULT.md`；不得据归档恢复已关闭任务或授权 |
| `PROJECT_PIPELINE_HISTORY.md` | 旧负责人计划、历史窗口、旧路线和工程债归档。现行计划只看 `PROJECT_PIPELINE.md` |
| `RESEARCH_POSITIONING_HISTORY.md` | 旧版研究定位、创新论证和历史证据链。现行研究定位只看 `RESEARCH_POSITIONING.md` |
| `reports/windows/archive_project_research_20261227.md` / `archive_stage1a_branches_20261227.md` | 旧研究路线和实验分支归档，只作历史追溯；当前路线看 `reports/windows/project_research_20261227.md` 与 `stage1a_branches_20261227.md` |
> 历史交接/会议备忘（`HANDOFF_*`、`GROUP_MEETING_TALK_PLAN.md`、`HUMAN_TODO.md`，含原"现存唯一交接文档" `HANDOFF_2026-10-17.md`）均已删除，任务全部并入 `PROJECT_PIPELINE.md`；需要时从 git 历史恢复。
> **2026-11-16 补删**：`HANDOFF_2026-11-12/13/14/16.md` 四份已按 AGENTS.md「HANDOFF 生命周期」规矩删除（阅后即删、仓内最多一份，现存唯一为队友的 `MPC_HANDOFF_2026-11-14.md`）。其结论已归宿：计划/待办 → `PROJECT_PIPELINE.md` §〇/§0.4（ADR-069 行）；决策 → `DECISIONS.md` ADR-069；归因 → `DIAGNOSTICS_2026-11.md`「W4-v11 穿透根因复现与归因」。下文各文档中残留的 `HANDOFF_2026-11-1x §n` 引用是**历史出处**（内容已迁），需原文时 `git show HEAD~1:./HANDOFF_2026-11-16.md` 追溯。**不得再作为计划来源**。
> **2026-11-18 深夜启动、2026-11-19 凌晨收口**：上面那句"现存唯一为队友的 `MPC_HANDOFF_2026-11-14.md`"已过期——该件的仍生效内容全部迁入正式归宿后删除：实现现状 / 代码地图 / 正式数字 / 作废产物 / 场景参数卡 → `knowledge/MPC_BASELINE_KNOWLEDGE_BASE.md` **§10**；owner 2026-11-14 17:37 拍板（MPC 主对比用 MT-2 被控对象，"物理关闭车钩力"改述"控制器侧关闭车钩模型"）→ `logs/decisions/DECISIONS.md` **ADR-042 附段**；顺带更正「穿透 576」误标（实为车钩**超限**步，`rear_end_steps=0`）与 `band_rate` 口径 → `PROJECT_PIPELINE.md` §0.1/§0.5 + `DIAGNOSTICS_2026-11.md`。**本轮结束时仓内无任何 HANDOFF 文件**；其后 **2026-11-19 上午另建唯一一份 `HANDOFF_2026-11-19.md`**（整程 AB 对照的活口登记在里头，迁移完成即删）；规则上限仍是「最多同时一份」，不是「必须有一份」。基线版原文 `git show 65db1bf:traffic_rl_project/MPC_HANDOFF_2026-11-14.md`（其工作树 §0 复核段未提交，内容已全量迁入 MPC KB §10.2–§10.5）。现行状态只看 `PROJECT_PIPELINE.md` §〇。规则层标定数据看 `outputs/sim_validation/phys_validation/rulecal_*/` 与 `single108_*` 归档。

### 归档区（已有，保持）

| 路径                      | 说明              |
| ----------------------- | --------------- |
| `docs/papers/`          | 文献 PDF + 提取数据   |

> 归档 = 标记 + 导航归类 + git 冻结。路径**不移动**（避免打断链接），仅 front matter 标 `archived`，正文原样保留。

## 核心思想 → 文档映射（思想级索引）

> 想找"某个核心思想/主张在哪"，先看这节；想找"某类文档"，看上面的快速导航。
>
> ⚠️ **本表只作索引，不含口径定义**。任何数值/判据/结论以对应 ADR 与 `RESEARCH_POSITIONING.md` 为准；
> 表中已删除一批过期数值（1400 ep / 11.7 天每 seed 等，见 git），**不得从本表引用任何数字**。

| 核心思想 / 主张                                                           | 主要出处                                                                                                  |
| ------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| **主轴与底线**：多列编队 + 队内车钩力峰值 ≤1500 kN、安全列距与零穿透；1000 kN 仅内部目标 | [研究定位](RESEARCH_POSITIONING.md) §1.5；根 `AGENTS.md` |
| **研究定位 / 当前假设**：深度协调图能否兼顾两对列距 | [研究定位](RESEARCH_POSITIONING.md) §1.2；[设计任务单](reports/windows/stage1a_branches_20261227.md#p1深度协调图方法设计)；[方法设计](reports/windows/project_research_20261227.md#三dcg-方法设计)；[ADR-144](logs/decisions/DECISIONS_2026-12.md) |
| **现行方法框架**：物理与安全边界沿用；动作、时间尺度、协同机制与算法可在证据下重构；旧 MAPPO 微调不作为主线 | [研究定位](RESEARCH_POSITIONING.md) §1.3；[ADR-143](logs/decisions/DECISIONS_2026-12.md) |
| **现行计划与交接**：只做当前任务、边界与停止条件 | [负责人计划](PROJECT_PIPELINE.md) · [研究路线](reports/windows/project_research_20261227.md) · [交接单](logs/RESULT.md) |
| **指标与文献依据**（写 Related Work、指标表、图表标签前） | [文献讨论成果](papers/LITERATURE_FINDINGS.md) · [研究定位](RESEARCH_POSITIONING.md) §1.5–§1.7 |
| **立论事实的措辞与台账**（引文献事实、写“空白/未见”前必读） | [CLAIM_LEDGER.yaml](CLAIM_LEDGER.yaml) + [文献讨论成果](papers/LITERATURE_FINDINGS.md) + [研究定位](RESEARCH_POSITIONING.md) §1.2；守卫 `scripts/check_claim_ledger.py` |
| **验证基准 / 旧复现 / 文献库** | [验证基准](VALIDATION_BASELINE.md) · [旧复现参考](REPRODUCIBILITY.md) · [文献库导航](papers/README.md) · [引用索引](REFERENCE_INDEX.md) |
| **踩坑与决策** | [执行教训](logs/learnings/LEARNINGS.md) · [决策记录](logs/decisions/DECISIONS.md) |
| **多 Agent 审查流水线** | [审查规范](rules/CROSS_AGENT_REVIEW.md) §十；流水 [MULTIAGENT_PROGRESS](logs/progress/MULTIAGENT_PROGRESS_2026-12.md) |

<!-- 该文档整理/压缩于 2026-10-01 -->

### 底层控制器实验交接档案（2026-10-14 ~ 10-20）

> 带日期的执行记录已于 2026-11-12 迁出，**正文见 `logs/progress/PROGRESS_2026-10.md`**（本文件只留导航）。

- [归档说明与重画命令](../outputs/sim_validation/phys_validation/controller_repair_20261014/README.md)：37 个完成运行、原始轨迹/结果元数据/源码快照、冻结候选和原报告；非正式已验收控制器。
- [文件清单与 SHA256](../outputs/sim_validation/phys_validation/controller_repair_20261014/publication_manifest.json)；图片位于 `../outputs/sim_validation/figures/controller_repair_20261014/`。
- [归档总索引（95 份报告 + 11 个数据目录）](../publication_archive/20261101/INDEX.md)
- 后续流程（不可跳过）：问题前完整状态 → 同工况局部对比 → 有明确改善后再线路验收；阶段验收出图，样式调整复用原数据。
