---
description: 论文盲审 v0：建 packet、过 checker、三角色 paper-reviewer、裁决
---

按 `docs/rules/CROSS_AGENT_REVIEW.md` 的论文盲审流程执行，不要合并成一次“帮我审一下”。

## 1. 建 packet

如果 `review_packet_paper_current/` 已存在且内容正确，跳过；否则用：

```bash
python scripts/review/build_review_packet.py \
  --kind paper --topic <topic> \
  --manuscript <manuscript.md|.tex|.pdf> \
  --numbers <numbers.csv> \
  --inventory <run_inventory.md> \
  --protocol <protocol.md> \
  --force
```

packet 只能含 `paper/manuscript.*`、`numbers.csv`、`run_inventory.md`、`protocol.md`；禁止 ADR / PROGRESS / DIAGNOSTICS / CLAIM_EVIDENCE / PIPELINE。

## 2. 硬前置

```bash
python scripts/review/check_review_packet.py --kind paper
```

FAIL 就不许启动 Agent；先修 packet。

## 3. 三角色分开跑

单角色直接运行（推荐，命令自己起 child session）：

```text
/paper-baseline <packet root>
/paper-condition <packet root>
/paper-claim <packet root>
```

也可以由主 Agent 用 `paper-reviewer` 手动起子会话；每次新开 session，不要 resume 同一个。

1. **Baseline Auditor**：摘要、主表、表题、headline 数字 → 每个数字的最强同条件基线；最强基线不在同表/同段 → CRITICAL。
2. **Condition Auditor**：`protocol.md` + 每个对比方法 → 条件表；未在同段披露的差异 → MAJOR。
3. **Claim Auditor**：贡献列表、结论、摘要 → 每条 claim 的证据；未训练/未消融/单 seed/单剖面 → 降级或删除。

每个 prompt 写死：

```text
本轮角色 = <Baseline Auditor|Condition Auditor|Claim Auditor>。
只读 C:/Users/chano/AppData/Local/Temp/opencode/review_packet_paper_current/paper/；禁止读 packet 之外的任何文件。
输出只含 JSON（schema_version / role / packet_id / review_role / findings / summary / unknowns）。
findings 最多 20 条；每条 evidence 至少给 line、field、value 之一。
```

## 4. 校验与裁决

每份报告先过：

```bash
python scripts/review/validate_review_report.py <report.json> --require-lead
```

JSON 不合规时：同一 session 只要求“重排为 JSON、不改内容”一次；第二次仍不合规则标 `INVALID_OUTPUT`（registry 状态，报告不采纳），停止该角色，不无限重试。

三份报告回来后，主 Agent 做裁决表：

```text
finding | source | 双方都指出 / 单方指出 / 与事实冲突 | 裁决 | 动作
```

- 双方都指出 → confirmed；
- 单方指出 → 回源码/归档复核；
- 与事实冲突 → 以源码构造为准；
- 误报写进 `CLAIM_EVIDENCE.md` 的 false-positive 记录。

## 5. 收尾

- 若 claim 或论文数字有改动：回填 `CLAIM_EVIDENCE.md`，然后：
  ```bash
  cd traffic_rl_project
  python docs/submission/paper_iccar2027/check_claims.py
  bash scripts/check_all.sh
  ```
- 记录三份报告的 session id、prompt hash、packet hash；用 `python scripts/review/session_info.py <sessionID>` 核对实际 `agent` / `model` / `cost`。
- 不做提交；提交按 `docs/rules/GIT_COMMIT_RULES.md` 单独决定。
