---
name: plan-grilling
description: 对一份计划、决策或想法做穷追式盘问（设计树 + 分轮提问 + 每题给推荐答案），用于拍板前的压力测试。当用户说"拷问我/grill me/压力测试这个方案/帮我想清楚"时使用。
---

# Plan Grilling（计划盘问）

> **来源**：自 `.trae/skills/plan-grilling` 移植（2026-11-28）。

Interview the user relentlessly until you reach a shared understanding. Map this as a **design tree**: every decision branches into the decisions that hang off it.

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are already settled: the questions you can ask _now_ without guessing at answers you haven't heard yet. Ask the whole frontier in one round: number each question and give your recommended answer. Then wait for the user's answers before the next round.

Format a round like so:

```
**Q1** - **<question title>**: <question body, might be multiple paragraphs, including multiple choices>

➡️ <your recommended answer>

---

**Q2** - **<question title>**: <question body, might be multiple paragraphs, including multiple choices>

➡️ <your recommended answer>
```

Rules:

- Ask only the frontier; do not ask about decisions whose prerequisites are unsettled.
- Always give a recommendation with the reason, and name the counter-risk.
- Keep rounds small enough to answer in one pass.
- Stop when the tree is settled; then summarize the decided tree in one compact block.

> 与本仓决策纪律的关系：本技能只负责把问题问清楚；真正改判据/方向仍须按 `docs/rules/EXECUTION_RULES.md` §决策权限 走（该拍板的拍板，该立 ADR 的立 ADR）。
