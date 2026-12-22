# MULTIAGENT PROGRESS 2026-12（append-only）

> 多 Agent 架构执行流水；从 `docs/multiagentarch_pipeline.md` 迁入。
> 只追加，不回改；pipeline 文档只保留“现在”和历史指针。

## 2026-12-05 v0 落地

- 新建/更新 3 个审查 Agent：
  - `paper-reviewer`：模型 `qwen3.8-flash`，`steps: 12`，权限收紧到 `review_packet_paper_current/paper/**`，输出 JSON；
  - `archive-verifier`：模型 `qwen3.8-flash`，`steps: 12`，只读 `review_packet_claims_current/replicator/**` + `traffic_rl_project/outputs/**` + `traffic_rl_project/configs/**`；
  - `claim-adversary`：模型 `qwen3.8-flash`，`steps: 10`，只读 `review_packet_claims_current/adversary/**`。
- 新建命令：
  - `/review-paper`（`.opencode/commands/review-paper.md`）；
  - `/review-claims`（`.opencode/commands/review-claims.md`）。
- 新建 `scripts/review/`：
  - `build_review_packet.py`
  - `check_review_packet.py`
  - `verify_numbers.py`
  - `refresh_packet_manifest.py`
  - `validate_review_report.py`
  - `common.py`
  - `schemas/review_report.schema.json`
  - `schemas/verification_report.schema.json`
- 新建 `tests/test_review_pipeline.py`；新增测试 13 passed / 1 skipped（跳过的是 Windows symlink 创建；目录 junction 测试通过）。
- `.opencode/agents|commands|skills|opencode.jsonc` 从 `.gitignore` 放行，纳入版本化范围。
- `docs/rules/CROSS_AGENT_REVIEW.md` 新增 §十（v0 机制：角色、packet、权限、输出契约、预算、校准）。
- 新建 `docs/multiagentarch_pipeline.md`，与 `PROJECT_PIPELINE.md` 并行维护。
- 未提交；工作区保留改动，提交按 `docs/rules/GIT_COMMIT_RULES.md` 单独决定。

## 2026-12-05 运行时验证

- `paper-reviewer`：`strict-paper-review` skill 加载成功；`paper/manuscript.md` 读取成功。
- `claim-adversary`：packet 内 `claims.md` 读取成功；`DECISIONS.md` / `CLAIM_EVIDENCE.md` 被 `permission.rejected` 拒绝。
- `archive-verifier`：`traffic_rl_project/configs/**` 与 `traffic_rl_project/outputs/**` 读取成功；项目根 `README.md` 与 `docs/logs/**` 被拒绝；Temp packet 读取成功。
- 目录 junction：packet 内指向 `docs/` 的 junction 被 checker FAIL（`symlink/junction/reparse point is forbidden`）。
- `check_all.sh` GATE OK。
- 真实归档 smoke：`outputs/results/diagnostics/a4_grade_probe_20261119_baseline/result.json` 的 `peak_coupler_kN = 1093.9263595589844`，与 expected 一致（MATCH）；同 spec 两次运行输出 hash 相同。

细节与 session id 见 `docs/rules/CROSS_AGENT_REVIEW.md` §10.6。

## 2026-12-05 agent-first 入口

- 新增 `cross-agent-review` skill（`.opencode/skills/cross-agent-review/SKILL.md`）：新 build agent 可按任务描述自动发现并加载，内含状态检查、paper/claims 流程、session 核对与常见坑。
- 新增单角色命令：
  - `/paper-baseline`、`/paper-condition`、`/paper-claim`：`agent: paper-reviewer` + `subagent: true`；
  - `/claims-verify`：`agent: archive-verifier` + `subagent: true`；
  - `/claims-challenge`：`agent: claim-adversary` + `subagent: true`。
- 新增 `scripts/review/status.py`：一条命令列出 Agent、命令、packet 状态、下一步和最近 session。
- 新增 `scripts/review/session_info.py`：封装 `opencode session export` / `session list --format json`，输出实际 `agent`、`model`、`cost`、`tokens`；不再要求主 Agent 手写 `opencode api`。
- 入口已写进 `AGENTS.md` 领域地图和 `docs/README.md` 快速导航：先加载 `cross-agent-review` skill，再跑 `status.py`。
- 角色命令尚未端到端实跑；下一步在真实 paper/claims 审查时验证 child session 的实际 `agent` / `model`。

## 2026-12-05 负向测试补齐 + ADR-108 真实 smoke

- 新增负向测试：hard link、嵌套 `outputs/` / `docs/logs/`、npz 来源、`mean_diff` / `ratio`、`jsonschema` fallback。
- 测试结果：`18 passed / 1 skipped`（跳过项为 Windows symlink 创建；目录 junction 测试通过）。
- 修复 `common.forbidden_path_reason`：现在按路径段匹配，`paper/outputs/`、`paper/docs/logs/` 这类嵌套拷贝也会被 checker 拦住。
- 新建 ADR-108 真实 claims stage 1 packet：
  - raw 来源 = `outputs/checkpoints/formation_10kt_1plus108/w20_5seed_20261204/s3/results/run.log`；
  - `verify_numbers.py` 复算 `env_steps_per_run=2,181,200`、`wall_clock_s=21,639.2`，coverage 2/2；
  - `refresh_packet_manifest.py` + `check_review_packet.py --kind claims --stage 1` PASS。
- 已启动 `archive-verifier` Stage 1 审查该 packet；session id 与结果待回填。
- `session_registry.py` 用既有 `claim-adversary` session 手工验证，能输出实际 `agent` / `model` / `cost` / `tokens`。

### 2026-12-05 ADR-108 Stage 1 结果与修复

- 第一次 Stage 1：2/2 MATCH，但发现两个真问题：
  1. `packet_id` 无法从 `replicator/` 读到（manifest 在 packet 根，权限不允许），agent 标了 `UNTRACEABLE`；
  2. 文本 regex 依赖 `op=last` 才避开中间行（`dt=0.1s`、`1410s`），格式漂移会静默取错值。
- 修复 1：builder 现在在每个角色目录写 `packet_meta.json`（`packet_id / kind / stage / topic / created_at`）；checker 校验它与 manifest 一致；Agent 从自己的 `packet_meta.json` 取 `packet_id`。
- 修复 2：`verify_numbers.py` 的 text source 支持 `encoding`；ADR-108 spec 用 UTF-8 + 中文锚点（`绝对占比（([0-9]{7}) 步`、`耗时 ([0-9]+\\.[0-9]+)s`）替代裸 `op=last` 正则；复算仍为 2/2。
- 第二次 Stage 1：`packet_id=claims_adr108_calib_2026-12-05T12:35:12Z`；2/2 MATCH；agent 仍指出 hash 无法在只读会话中独立重算，以及同一 `run.log` 含两次训练记录，`final` 语义依赖 `op=last`。
- Stage 1 报告保存为 `review_packet_claims_current/replicator/stage1_report.json`，通过 `validate_review_report.py --role archive-verifier`。
- 已用 `verify_numbers.py --expected expected.csv` 生成 Stage 2 的 `recomputed.json`，`refresh_packet_manifest.py` 后建 Stage 2 packet；`check_review_packet.py --kind claims --stage 2` PASS。
- 已启动 Stage 2 `archive-verifier` 与 `claim-adversary`；结果待回填。

### 2026-12-05 ADR-108 Stage 2 + adversary 结果

- Stage 2 `archive-verifier`（session `ses_db9c98391ffe336B8dnyXz7JQF`）：2/2 MATCH；确认 `recomputed` / `expected` / `delta` / `verdict` 自洽；原始 `run.log:194/197` 重读一致。
- Stage 2 agent 发现一个机制问题：`stage1_report.json` 的 `packet_id`（12:35:12）与 Stage 2 manifest `packet_id`（12:38:09）不同。修复：Stage 2 现在继承 Stage 1 的 `packet_id/created_at`（同一次审查两个阶段共享一个 packet identity）；checker 强校验 `stage1_report.packet_id == manifest.packet_id`，builder 拒绝混合阶段。
- `claim-adversary`（session `ses_db9c9838affedY6FUP8Zlzpz6d`）：12 条 lead（4 CRITICAL / 7 MAJOR / 1 NOTE），核心：
  - A1：4–5 h 墙钟无同协议实测（CRITICAL）；
  - A2/A3/A8：330 核时 / 120 元无实例规格、吞吐、单价来源（CRITICAL/MAJOR）；
  - A4：25.2M 是 P1+P2 合计还是每阶段未定义（CRITICAL）；
  - A5/A6：4–5 h 与 4.5–5.0 h 口径不一；6 h/run 与 4–5 h 墙钟同句矛盾（MAJOR）；
  - A7：6 h 可能是 20-update 本地 run 外推（MAJOR）；
  - A9/A10：env-steps 计数口径未定义；整张预算表 source 全是 proposal（MAJOR）；
  - A11/A12：5-seed 无逐 seed 耗时；25.2M/2.52M 精确 10 倍，属目标值而非测量值（MINOR/NOTE）。
- **主 Agent 裁决（只做桥接，不替代盲审）**：
  - C1：raw `2,181,200 steps/run × 10 = 21.812M`，相对 25.2M 偏低 15.5% ⇒ **确认偏高**（与既有 review 一致）。
  - C2：raw `21,639.2 s = 6.011 h`；BC 采集 `1,410 s = 0.392 h` ⇒ `6.403 h`，相对 6 h偏低 6.5% ⇒ **确认偏低**；4–5 h 仍 **UNVERIFIED**。
  - C3：330 核时 / 120 元在当前 packet 内 **UNTRACEABLE**——不是误报，是 packet 缺实例规格与单价卡；不能凭 proposal 自述过门。
  - 结论：本轮属于“提案自述 vs raw 归档”的校准，不是开窗批准；C1/C2 的算术桥接由主 Agent 完成，C3 需补 price/spec card 后重跑。
- 机制缺口（下一轮修）：
  - `claim-adversary` 只看到 proposal numbers，没有 `raw_values.csv`；25.2M→21.81M 的精确差必须由主 Agent 桥接。应考虑把 `recomputed.json` 的关键行复制到 `adversary/raw_values.csv`。
  - cost/spec 类 claim 需要 `price_card.md` / `protocol.md`（只放单价、规格、计费口径，不放叙事），否则 Replicator/Adversary 只能判“无源”。
- `session_registry.py` 可把上述三个 session 落 registry；cost=0（本地 opencode-go），token 以 session export 为准。
