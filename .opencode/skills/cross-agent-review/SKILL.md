---
name: Cross-Agent Review
description: 多 Agent 审查流水线：建 packet、过 checker、跑 paper/claims 审查、裁决与 session 记录。当用户说跑多 Agent 审查、cross-agent 校准、复核 claim、论文盲审时使用；不用于日常问答或单次读数。
---

# Cross-Agent Review

> 规则正文：`traffic_rl_project/docs/rules/CROSS_AGENT_REVIEW.md` §十  
> 历史流水：`traffic_rl_project/docs/logs/progress/MULTIAGENT_PROGRESS_YYYY-MM.md`

## 0. 先看状态

在 `traffic_rl_project/` 下运行：

```bash
python scripts/review/status.py
```

它会列出已注册 Agent、命令、packet 状态、下一步和最近 session。**不要先猜命令；先看这个输出。**

## 1. 论文审查

```bash
cd traffic_rl_project

python scripts/review/build_review_packet.py \
  --kind paper --topic <topic> \
  --manuscript <main.tex|main.md|main.pdf> \
  --numbers <numbers.csv> \
  --inventory <run_inventory.md> \
  --protocol <protocol.md> \
  --force

python scripts/review/check_review_packet.py --kind paper
```

checker PASS 后，直接运行三个角色命令（每个命令自己起 child session，不需要主 Agent 手动调 `subagent`）：

```text
/paper-baseline C:/Users/chano/AppData/Local/Temp/opencode/review_packet_paper_current
/paper-condition C:/Users/chano/AppData/Local/Temp/opencode/review_packet_paper_current
/paper-claim C:/Users/chano/AppData/Local/Temp/opencode/review_packet_paper_current
```

每份报告先过：

```bash
python scripts/review/validate_review_report.py <report.json> --require-lead
```

## 2. Claim 审查

Stage 1：

```bash
python scripts/review/build_review_packet.py \
  --kind claims --stage 1 --topic <topic> \
  --sources <sources.json> --scope <scope.md> \
  --claims <claims.md> --adversary-numbers <numbers.csv> \
  --adversary-inventory <inventory.md> \
  --force

python scripts/review/verify_numbers.py \
  --spec C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current/replicator/sources.json \
  --out C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current/replicator/recomputed.json

python scripts/review/refresh_packet_manifest.py --kind claims --stage 1
python scripts/review/check_review_packet.py --kind claims --stage 1
```

然后：

```text
/claims-verify C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current
```

Stage 2：

```bash
python scripts/review/build_review_packet.py \
  --kind claims --stage 2 --topic <topic> --from-current \
  --expected <expected.csv> --stage1-report <stage1_report.json> \
  --force

python scripts/review/check_review_packet.py --kind claims --stage 2
```

然后：

```text
/claims-verify C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current
/claims-challenge C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current
```

## 3. 记录实际执行者

子 Agent 返回后，用 session id 核对实际 `agent` / `model`：

```bash
python scripts/review/session_info.py <sessionID>
```

- `agent` 必须是 `paper-reviewer` / `archive-verifier` / `claim-adversary`；
- 如果显示 `build`，说明没有真正启动子 Agent；
- 不要只凭主 Agent 的总结判断。

批量落 registry：

```bash
python scripts/review/session_registry.py --ids <ses_a> <ses_b> --out <registry.json>
```

## 4. 边界与常见坑

- 主 Agent 不是盲审者；不要用自己的判断替代子 Agent 的报告。
- paper 三角色在 v0 共享 `review_packet_paper_current/paper/`，是 prompt 级角色区分，不是权限级盲评。需要绝对隔离时，顺序重建 packet，或新建三个专用 Agent（新 session）。
- `methodologist` 尚未建；正式训练窗 go/no-go 前必须补。
- workspace root 必须是 `D:\Code\MultiAgent`；项目内权限用 `traffic_rl_project/...` 相对路径，Temp 用绝对路径。
- 不要在没有预注册 / 预算时开跑；不要未经授权 commit。
- `session_info.py` 已封装官方 CLI；正常流程不需要手写 `opencode api`。
