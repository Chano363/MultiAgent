---
description: Claims 数字核对（child session，agent=archive-verifier）
agent: archive-verifier
subagent: true
---

Packet root: $1
如果 $1 为空，使用 `C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current`。

只读 `<packet root>/replicator/`、`traffic_rl_project/outputs/`、`traffic_rl_project/configs/`；禁止读 `docs/logs/`、`docs/reports/`、`docs/submission/`、`CLAIM_EVIDENCE.md`、`DECISIONS.md`、`ADR-*`。

判断阶段：
- 若 `<packet root>/replicator/expected.csv` 与 `stage1_report.json` 存在 → Stage 2；
- 否则 → Stage 1。

Stage 1 核对 `recomputed.json` 每一行的来源与公式元数据；聚合值标 `AUDIT_ONLY`，不要自己重算。
Stage 2 核对 `recomputed / expected / delta / verdict` 自洽；Stage 1 的 `UNTRACEABLE` 不得改成 `MATCH`。

输出只含 verification JSON；rows 最多 50 条。
