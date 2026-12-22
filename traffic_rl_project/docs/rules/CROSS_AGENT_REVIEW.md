# Cross-Agent Review（跨代理审查）

> **定位**：论文 claim 与实验证据的**对抗性复核流程**。它补充 `CLAIM_EVIDENCE.md` 的机器闸，不替代它。
> **适用**：论文定稿前、训练窗立项前、claim/判据变更后。**不适用**于日常问答、单次读数、调参过程。
> **一手依据**：2026-12-01 的三层复核（同族 general agent、harness 内 qwen3.8-flash、raw API qwen），
> 结果与误报记录在 `docs/submission/paper_iccar2027/CLAIM_EVIDENCE.md`「Audit additions」。

## 一、为什么需要它

单模型自查有两个已知盲区，`check_claims.py` 也补不了：

1. **证据选择偏差**：审查者（包括主模型）会挑对自己有利的数字写进 payload。
   → 需要能**自己打开归档重算**的代理，而不是只读我给的摘要。
2. **表述歧义**：写的人知道基线是什么，读者不知道。
   → 需要**只看文本和数字、不看我的解释**的代理。

2026-12-01 的实测：raw API 抓到了摘要里 `+13.3%` 的基数歧义（真），但也把安全带和 ±2% 带混成一个（误报）；
工具型代理抓到了「BC 的 reward 27 498 > RL 15 517」（真，训练信号反转）和归档重复，也把 MPC 的 plant 判错（误报）。
**误报和真发现混在一起，所以必须逐条回源码核实**——这是本流程存在的理由。

## 二、三角色（必须分开跑，不能合并成一次「帮我审一下」）

| 角色 | 输入 | 禁止输入 | 产出 |
|---|---|---|---|
| **Replicator**（复算者） | 原始归档路径 + 期望值表（数字，无判定） | 论文、ledger、ADR/诊断、任何叙事文档 | 逐格复算表 + 不一致清单（每项给文件与字段） |
| **Adversary**（对抗者） | claim 原文 + 数字表 + 实验清单（做过/没做） | 主模型的判定、修改后的措辞 | CRITICAL/MAJOR/MINOR，每条附支撑数字 |
| **Methodologist**（方法审稿人） | 实验设计（协议、变量、样本量） | 结果数字 | 「审稿人会要求什么」清单，按优先级 |

角色可以由同一个模型跑，但**prompt 必须不同、输入必须不同**；否则两次输出高度相关，等于同一双眼睛看两遍。

## 三、预注册（跑之前写死）

每次审查开始前，在 `CLAIM_EVIDENCE.md` 追加一段：

- 审查对象（哪几条 claim / 哪个窗口）
- 三个问题（写死，跑完不许改）
- 判定阈值（例如「gap 低于 23.84 m 才算有增益」）
- 参与的角色与模型（provider/model id）
- 预算（调用次数上限）

## 四、盲评与证据纪律

1. **不给结论**：不把 `C8 FAIL` 这类判定写进 payload，防止锚定。
2. **不给散文**：Adversary 读 claim 原句和数字表，不读我写的论证段落。
3. **给清单**：必须附「做过哪些 run、没做哪些对照」，否则它无法发现缺失的基线。
4. **每条发现必须可追溯**：`文件:行` 或「字段 + 数值」，两者都没有的发现不进 ledger。

## 五、裁决（分歧是常态）

发现分三类处理：

| 类型 | 处理 |
|---|---|
| 双方都指出 | 记录为已确认，进 ledger |
| 只有一方指出 | 回源码/归档复核；确认后进 ledger，否掉则记「误报 + 原因」 |
| 与事实冲突（如 plant/metadata） | 以**源码构造对比**为准，不以任何代理的叙述为准 |

**误报必须留痕**，否则下一轮会重复同一条错误。2026-12-01 的两条误报已写入 ledger 的 Audit additions 节。

## 六、与机器闸的接口

```
本地探针/评估 → CLAIM_EVIDENCE.md（claim + 数字 + 反例基线）
             → check_claims.py（漂移/缺基线/FAIL 退出 1）
             → Cross-Agent Review（本文件，里程碑一次）
             → 新发现回填 ledger（带证据指针）→ 再跑 check_claims.py
```

`check_claims.py` 是硬闸：任一 FAIL 就不许投、不许宣称完成。Cross-Agent 只负责「找漏」，不负责放行。

## 七、成本与配额

- **论文里程碑 ≤ 3 次 Agent 启动**；**claims 里程碑 v0 ≤ 4 次启动**（archive-verifier stage 1 + stage 2、claim-adversary、可选 methodologist）。flash 级模型即可（qwen3.8-flash / glm-5.3-flash 量级）。
- 工具型代理（能读归档）优先于 raw API；raw API 只用于 Methodologist 这种不需要证据访问的角色。
- 调用前把 model id、预估 token、墙钟与成本上限写进预注册，不默认静默花钱。
- 超出启动预算即停；不得用“再补一条”把审查变成无上限迭代。

## 八、已知失败模式

1. **同 prompt 相关**：两个代理拿到同一份指令 → 发现高度重叠，白花钱。
2. **被叙事锚定**：允许读 ADR/诊断/论文 → 复述项目自己的框架（「系统级评估是合法贡献」）。
3. **把元数据当事实**：归档里的 `simulator_model` 字段可能本身就是错的（2026-12-01 的 `cyclic_degrade` 默认值 bug 即此类）。
4. **过度自信的定性判断**：代理会给出「不显著」「噪声内」这类结论，必须用样本量/方差自己算一遍。

## 九、校准记录（2026-12-01）

| 层 | 模型 | 真发现 | 误报 |
|---|---|---|---|
| raw API | qwen3.8-flash | 摘要 `+13.3%` 基数歧义；指标命名冲突 | 安全带 vs ±2% 带 |
| 工具代理 | general（同族） | 3-seed 峰值噪声 > 效应；常数残差可打赢 RL；gap 指标抵消风险 | MPC plant 不同；MPC 行参数 |
| 工具代理 | qwen3.8-flash | BC reward 反转（训练信号错）；归档重复 | 无（漏了 metadata bug） |

结论：**三层都跑、逐条核实**，收益是 2 条真发现 + 1 个真 bug，代价是 1 次人工裁决。值一次里程碑，不值每轮。

## 十、v0 多 Agent 机制（2026-12-05）

v0 把“多 Agent 审查”从 prompt 约定改成权限与脚本硬约束。核心原则：**主 Agent 唯一写作/裁决；审查 Agent 一律只读；机器闸放行，Agent 只找漏。**

> 规则正文在本节；带日期的执行流水 → `docs/logs/progress/MULTIAGENT_PROGRESS_YYYY-MM.md`。入口 = `cross-agent-review` skill + `python scripts/review/status.py`；本节只写规则正文，不写“现在到哪”。

### 10.1 角色

| Agent | 模式 | 输入 | 输出 | 备注 |
|---|---|---|---|---|
| `paper-reviewer` | subagent | `review_packet_paper_current/paper/` | CRITICAL / MAJOR / MINOR JSON | 三角色 Baseline / Condition / Claim，分开跑 |
| `archive-verifier` | subagent | `review_packet_claims_current/replicator/` + `outputs/` + `configs/` | 逐格 MATCH / MISMATCH / UNTRACEABLE JSON | 不跑 shell；计算由 `verify_numbers.py` 完成 |
| `claim-adversary` | subagent | `review_packet_claims_current/adversary/` | CRITICAL / MAJOR / MINOR JSON | severity 是线索等级，不是最终判决 |
| `methodologist` | 未建 | `review_packet_claims_current/methodologist/` | 设计审查清单 | 正式训练窗 go/no-go 前必须建；v0 的兼任审查标“非盲” |

所有审查 Agent 都是 `mode: subagent`、deny-by-default；权限只放行自己的 packet 子目录，禁 shell / edit / webfetch / websearch / subagent。内置 `general`、`explore` 只用于日常检索，不做盲审。

单角色命令：`/paper-baseline`、`/paper-condition`、`/paper-claim`、`/claims-verify`、`/claims-challenge`。它们在 frontmatter 里写 `agent=<对应审查 Agent>` + `subagent: true`，由命令系统直接起 child session；主 Agent 不需要手动拼 `subagent` 调用。

### 10.2 Packet 与硬前置

固定当前包路径，不按轮次生成配置：

```text
C:/Users/chano/AppData/Local/Temp/opencode/review_packet_paper_current/
  manifest.json
  paper/{manuscript.*,numbers.csv,run_inventory.md,protocol.md,packet_meta.json}

C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current/
  manifest.json
  replicator/{sources.json,scope.md,recomputed.json[,expected.csv,stage1_report.json],packet_meta.json}
  adversary/{claims.md,numbers.csv,inventory.md[,design.md],packet_meta.json}
  methodologist/{design.yaml,packet_meta.json}   # 可选；结构化白名单
```

脚本（在 `traffic_rl_project/` 根目录运行）：

```bash
python scripts/review/build_review_packet.py ...      # 建包 + manifest + hash
python scripts/review/verify_numbers.py ...           # 只读 outputs/configs 的确定性复算
python scripts/review/refresh_packet_manifest.py ...  # 生成 recomputed/stage1 后刷新 manifest
python scripts/review/check_review_packet.py ...      # 硬前置；FAIL 不启动 Agent
python scripts/review/validate_review_report.py ...   # JSON 契约校验
python scripts/review/status.py                       # Agent/命令/packet/下一步/最近 session
python scripts/review/session_info.py <sessionID>     # 实际 agent/model/cost/tokens
python scripts/review/session_registry.py --ids ... --out ...  # 批量记录实际执行者
```

`packet_meta.json` 由 builder 写入每个角色目录，审查 Agent 从这里取 `packet_id`；`manifest.json` 留在 packet 根，不开放给审查 Agent。

`check_review_packet.py` 必须拦住：manifest 与文件不一致、hash 不匹配、extra file、symlink/junction/hard link、路径穿越、`ADR-*` / `CLAIM_EVIDENCE.md` / `docs/logs` / `docs/reports` / `outputs` 拷贝、methodologist 设计包里的结果字段。负向测试在 `tests/test_review_pipeline.py`。

paper packet 优先放 `.md` / `.tex`；`.pdf` 只在前两者不可用时使用，并先做一次读取 smoke（不同模型对 PDF 的支持不同）。

### 10.3 两阶段数字核对

1. Stage 1：`sources.json` 只列 raw 来源与字段；`verify_numbers.py` 生成 `recomputed.json`；`refresh_packet_manifest.py` 后过 checker；`archive-verifier` 只核对来源与公式元数据，聚合值标 `AUDIT_ONLY`。
2. Stage 2：把 `expected.csv` 与冻结的 `stage1_report.json` 加入 packet；`archive-verifier` 核对 `recomputed / expected / delta / verdict` 自洽；Stage 1 的 `UNTRACEABLE` 不得改成 `MATCH`。
3. Stage 1/2 共享同一个 `packet_id`：Stage 2 从 Stage 1 manifest 继承 `packet_id / created_at`；builder 拒绝 `stage1_report.packet_id` 不匹配的混合阶段，checker 强校验。

`verify_numbers.py` 的 raw 口径：`result.json`、`intervals.json`、`trajectory.npz`、`metadata.json`、`train_history*.json`、`run.log`、运行配置 YAML；`*_summary.json`、图、`recomputed.csv` 属 derived，不得作为来源。输出记录 Python/NumPy/Pandas/SciPy 版本、`git_commit`、`git_dirty` 与源文件 SHA-256；同机同输入、同工作区状态下两次运行必须逐位相同。跨机器只按规则第 7 条引“是否破线 + 量级”。

### 10.4 输出契约与会话记录

- 每个 Agent 只输出 fenced JSON，字段见 `scripts/review/schemas/`；Markdown 表只是人读视图。
- `findings` 最多 20 条，`rows` 最多 50 条；超出即截断并在 `summary/issues` 写明。
- 每条发现 `evidence` 至少给 `line`、`field`、`value` 之一；`status` 由 Agent 写 `lead`，主 Agent 复核后改 `confirmed / false_positive / needs_source`。
- 记录每个 session 的实际 `agent` 与 `model`（用 `python scripts/review/session_info.py <sessionID>` 核对，不只看 frontmatter）、prompt hash、packet hash、成本、裁决。只记 session id 不够复现。
- JSON 不合规时：同一 session 只要求“重排为 JSON、不改内容”一次；第二次仍不合规则标 `INVALID_OUTPUT`（registry 状态，报告不采纳），停止该角色，计入预算，不得无限重试。

### 10.5 校准与 go/no-go

校准集用 2026-12-01 的 C11–C13 或 ADR-108 云端预算数字。先写死指标：

- 已知真发现召回 ≥ 3/5（权限看不到的证据标 out of scope，不算 FN）；
- 误报 ≤ 1 条/轮且误报比例 ≤ 20%；
- `UNTRACEABLE` < 10%；
- 成本、人工裁决时间不超过预注册上限。

先跑 v0 三角色；达不到阈值就不扩 `methodologist`。正式训练窗决策必须加独立 `methodologist`，不能只用 `claim-adversary` 的非盲兼任。

**2026-12-05 真实归档 smoke**：对 `outputs/results/diagnostics/a4_grade_probe_20261119_baseline/result.json` 的 `peak_coupler_kN` 做单行复算，读数 1093.9263595589844，与 expected 一致（MATCH）；同 spec 两次运行输出 hash 相同。该 smoke 只验证链路，不构成任何论文 claim。

### 10.6 版本化

`.opencode/agents/`、`.opencode/commands/`、`.opencode/skills/` 与 `.opencode/opencode.jsonc` 已从 `.gitignore` 放行；packet 脚本、schema、测试在 `traffic_rl_project/scripts/review/` 与 `tests/`。Agent 配置里的路径改动必须与脚本/文档同步，换机器后先跑权限探针。

**2026-12-05 本机权限探针**：`claim-adversary` 读 `review_packet_claims_current/adversary/claims.md` 成功；读 `docs/logs/decisions/DECISIONS.md` 与 `docs/submission/paper_iccar2027/CLAIM_EVIDENCE.md` 均被 `permission.rejected` 拒绝（session `ses_dba3f5bfaffeS7I7VCFVDuZDv7`）。探针报告通过 JSON 契约校验。该结果只证明本机当前配置，换机器/改权限后必须重跑。

**2026-12-05 权限边界实测**：临时探针读 `traffic_rl_project/configs/experiments/formation_ed_ab_3train_1plus108.yaml` 成功；读 `traffic_rl_project/outputs/results/diagnostics/a4_grade_probe_20261119_baseline/result.json` 成功（`peak_coupler_kN=1093.9263595589844`）；读项目根 `traffic_rl_project/README.md` 与 `docs/logs/decisions/DECISIONS.md` 均返回 `permission.rejected`；读 Temp packet `review_packet_claims_current/replicator/sources.json` 成功（session `ses_dba3a814dffe4WfRqC0kRwVd4W`、`ses_dba39f69dffe4BBu28JcT01AyU`、`ses_dba3bc155ffe7sk8yr3Y3ut6yO`）。**项目内路径必须用 workspace-relative 形式（`traffic_rl_project/outputs/**`、`traffic_rl_project/configs/**`）；绝对 `D:\...` 在该版本不命中**；Temp 路径用绝对反斜杠。该差异是运行时事实，不是文档推断。workspace root 必须是 `D:\Code\MultiAgent`；若从 `traffic_rl_project/` 直接打开 OpenCode，相对路径不命中。

**2026-12-05 paper-reviewer 探针**：项目级 `skill strict-paper-review deny` 存在时，`paper-reviewer` 的 agent 级 allow 生效；`strict-paper-review` skill 加载成功，packet `paper/manuscript.md` 读取成功（session `ses_dba39d6ccffe42Wkmxk7xmS8Nt`）。说明“全局 deny + agent 级 allow”的权限合并顺序符合预期。
