# 每日工作日志入口（timeline）

> 工作日志（当天做了什么、卡在哪、踩了什么坑）统一记录在 **`.codebuddy/memory/YYYY-MM-DD.md`**，
> 每日一篇、当天追加、不覆盖**（这是其既有规范，也是工具约定，故不迁移）。本文件是指南针式入口。

## 为什么放 `.codebuddy/memory/`
- 既有约定 + 工具(token 记忆)读取，迁移会破坏工具集成。
- 它承接"**当天流水**"；"**正式结论/数据/决策**"仍按角色写进 `docs/*`（见 rules README 判断树）。

## 每日日志怎么写（最佳实践）
| 段落 | 写什么 |
|---|---|
| 今日目标 | 一行为开头（可对应 PIPELINE 条目）|
| 进展 | 做了什么、跑了什么命令、关键结果数值 |
| 卡点/踩坑 | 简短现象；**正式深层根因走** `docs/logs/learnings/LEARNINGS.md` |
| 明日 / 下一步 | 待办回填到 `PROJECT_PIPELINE.md` 计划 |

## 本目录还有什么

| 目录/文件 | 内容 |
|---|---|
| `progress/PROGRESS_YYYY-MM.md` | 阶段二**执行流水**（2026-10-12 自 `docs/PROJECT_PIPELINE.md` 按月迁出；append-only） |
| 原 `LOG.md`（已并入） | 2026-12-19～25 命令与证据原样并入 `progress/PROGRESS_2026-12.md`「原 LOG.md 并入」节；2026-12-25 起不再维护独立 `LOG.md`，新命令/证据写任务证据目录 |
| `diagnostics/` `decisions/` `learnings/` `verification/` | 诊断 / 决策 / 踩坑 / 验证日志（见 `docs/rules/README.md` 角色表） |

## 已有日志
| 文件 | 日期 |
|---|---|
| `.codebuddy/memory/2026-08-12.md` ~ `2026-08-31.md` | 历史日更（14 天）|

> 检索：`docs`(结论) ↔ `logs`(流水) 配合用；结论级信息一律到 `docs` 找，本目录只有流水。

<!-- 该文档整理/压缩于 2026-10-01 -->
