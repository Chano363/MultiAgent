---
description: 论文盲审 Baseline Auditor（child session，agent=paper-reviewer）
agent: paper-reviewer
subagent: true
---

本轮角色 = Baseline Auditor。

Packet root: $1
如果 $1 为空，使用 `C:/Users/chano/AppData/Local/Temp/opencode/review_packet_paper_current`。

只读 `<packet root>/paper/`；禁止读 packet 之外的任何文件。
按 `strict-paper-review` 的 Baseline Auditor 规则：每个 headline 数字找最强同条件基线；最强基线不在同表/同段 → CRITICAL。

输出只含 JSON（schema_version / role / packet_id / stage / review_role / findings / summary / unknowns）。
findings 最多 20 条；每条 evidence 至少给 line、field、value 之一。
