---
description: Claim / 训练窗审查 v0：预注册、两阶段数字核对、claim 对抗、裁决
---

按 `docs/rules/CROSS_AGENT_REVIEW.md` 执行。v0 固定三路：`archive-verifier` 两阶段 + `claim-adversary` 一路；`methodologist` 尚未独立建 Agent，`claim-adversary` 兼任时只能用于校准，不能作为正式训练窗 go/no-go 的唯一设计审查。

## 1. 预注册（先写死，跑完不改）

在 `docs/submission/paper_iccar2027/CLAIM_EVIDENCE.md` 追加一段：

- 审查对象（哪条 claim / 哪个训练窗）；
- Q1 复算、Q2 对抗、Q3 设计（如适用）；
- 判定阈值；
- 角色与模型；
- 预算：v0 每次 claims 里程碑最多 4 次 Agent 启动（verifier stage 1、verifier stage 2、adversary、可选 methodologist）。

## 2. 建 stage 1 packet

```bash
python scripts/review/build_review_packet.py \
  --kind claims --stage 1 --topic <topic> \
  --sources <sources.json> --scope <scope.md> \
  --claims <claims.md> --adversary-numbers <numbers.csv> \
  --adversary-inventory <inventory.md> \
  --force
```

`replicator/` 只放 `sources.json`、`scope.md`；`adversary/` 只放 claim 原文、数字表、实验清单。禁止 ADR / PROGRESS / DIAGNOSTICS / CLAIM_EVIDENCE / PIPELINE。

## 3. 确定性复算 + 硬前置

```bash
python scripts/review/verify_numbers.py \
  --spec C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current/replicator/sources.json \
  --out C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current/replicator/recomputed.json

python scripts/review/refresh_packet_manifest.py --kind claims --stage 1
python scripts/review/check_review_packet.py --kind claims --stage 1
```

`verify_numbers.py` 只读 `outputs/` 和 `configs/`，不读 summary；`check_review_packet.py` FAIL 就不许启动 Agent。

## 4. Stage 1：来源核对

直接运行（命令自己起 child session）：

```text
/claims-verify C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current
```

或由主 Agent 启动 `archive-verifier`，只读 `C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current/replicator/`：

```text
Stage 1。核对 recomputed.json 每一行能否追溯到 sources.json 的原始字段。
聚合值只核对输入与公式元数据，标 AUDIT_ONLY，不要自己重算。
输出只含 verification JSON；rows 最多 50 条。
```

报告保存为 `stage1_report.json`，先跑：

```bash
python scripts/review/validate_review_report.py stage1_report.json --role archive-verifier
```

报告冻结并记 hash；不得在看到 expected 后再改。

## 5. Stage 2：差异核对 + 对抗审查

```bash
python scripts/review/build_review_packet.py \
  --kind claims --stage 2 --topic <topic> --from-current \
  --expected <expected.csv> --stage1-report <stage1_report.json> \
  --force

python scripts/review/check_review_packet.py --kind claims --stage 2
```

直接运行（命令自己起 child session）：

```text
/claims-verify C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current
/claims-challenge C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current
```

或由主 Agent 并行启动两路：

1. `archive-verifier` Stage 2：核对 `recomputed`、`expected`、`delta`、`verdict` 是否自洽；Stage 1 的 `UNTRACEABLE` 不得被改成 MATCH。
2. `claim-adversary`：只读 `C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current/adversary/`；找反例、缺失基线、口径混用、不可归因；输出 CRITICAL/MAJOR/MINOR。

两份报告都过：

```bash
python scripts/review/validate_review_report.py <report.json> --require-lead
```

JSON 不合规时：同一 session 只要求“重排为 JSON、不改内容”一次；第二次仍不合规则标 `INVALID_OUTPUT`（registry 状态，报告不采纳），停止该角色，计入预算，不无限重试。

## 6. 裁决与收尾

裁决表：

```text
finding | source | 双方都指出 / 单方指出 / 与事实冲突 | 裁决 | 动作 | ledger_id
```

- 单方指出 → 回源码/归档复核；adversary 的 severity 只是线索等级，不是最终判决。
- 与事实冲突 → 以源码构造为准。
- 误报写进 `CLAIM_EVIDENCE.md` 的 false-positive 记录。
- 更新 `CLAIM_EVIDENCE.md` 后：
  ```bash
  cd traffic_rl_project
  python docs/submission/paper_iccar2027/check_claims.py
  bash scripts/check_all.sh
  ```
- 记录每个 session 的 prompt hash、packet hash；用 `python scripts/review/session_info.py <sessionID>` 核对实际 `agent` / `model` / `cost` / `tokens`（不只看 frontmatter）。
- 不做提交；提交按 `docs/rules/GIT_COMMIT_RULES.md` 单独决定。
