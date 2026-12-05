# PROGRESS 2026-12（append-only）

## 2026-12-01 迁移批：PROJECT_PIPELINE §0.1 归档

> 迁移原因：§0.1 只写「现在」，w20 训练 / 3-seed / 口径修正的过程正文按 §〇 读法迁入本文件。
> 结论摘要仍在 `PROJECT_PIPELINE §0.1`，证据在 `DIAGNOSTICS_2026-11.md §19.95/§19.95.1/§19.96`
> 与 `docs/reports/paper_iccar2027/CLAIM_EVIDENCE.md`。

### 0.1 在跑（同一时刻最多 1 条）

| 项 | 值 |
|---|---|---|
| 任务 | 本地 `w7edab20_20261128` 20 集训练已完成（2026-11-29 14:23，best ep15）；23 集评估链已结束（2026-11-30 00:07:43，DONE），读数见 `DIAGNOSTICS §19.95`；ADR-100 验证项 ep15 留出段 5 集已完成（2026-11-30 13:14:39，DONE），读数见 `DIAGNOSTICS §19.95.1`；**3-seed 稳健性（seed 1–2，seed0 已有）**：首启 2026-11-30 17:03 被计划任务终止（0x8007042B，无 ckpt；`w20_s1_20261130/ABORTED_BY_INTERRUPTION.txt` 已留痕）；修复 StopOnIdleEnd/电池设置后 retry `w20_seeds12b_20261130` 于 18:54 启动（`outputs/logs/w20_seeds12b_20261130.log`，ETA ~11.5 h）；已注册 watchdog `w20_seeds12b_watchdog_20261201`（2026-12-01 01:00 起每 30 min × 24 h：训练在跑则跳过，进程死则从最新 ckpt 续训，完成则 DONE），无需手动触发。同一 w20 配置、只换 seed、从头训，各 2.52M env-steps/20 updates；训练后 fixed-60 评估（stop line peak>1500 或 band<0.90），无云 closer，无云费。**口径修正（2026-12-01）**：训练脚本按训练 reward 存 "best"，seed0 恰好 = ep15，但 s1b 的 best 落在 ep3、s2b 落在 ep5（BC 热启动期 reward 峰值）⇒ 三个种子的 "best" 不是同一训练阶段，不能进同一张种子表；论文口径是固定 iteration 15（seed0 已按 ep5/ep15/ep20 比较后选定，不做事后逐种子挑选）。故注册 `w20_ep15eval_20261201`（2026-12-01 09:55 ONCE：先等训练/评估退出、禁用 30 min watchdog，再把 best 口径 JSON 改名 `*_epbest.json` 留档，最后对 s1b/s2b 各评估 ep15，suffix `_w20_s<b>_ep15_fixed`，汇总由 `scripts/probes/summarize_w20_seeds.py` 完成、含 checkpoint 必须是 ep15 的校验）。**训练已完成**：s1b 02:26、s2b 08:42（均 rc=0，各 20/20）；best 口径评估峰值 s1b 1387.4 kN（ep3）/ s2b 1255.6 kN（ep5），JSON 已改名 `*_epbest.json` 留档、不作论文读数。ep15 统一口径读数（fixed-60）：seed0 25.74 m / 1 253.3 kN、s1b 24.35 m / 1 369.6 kN、s2b 25.20 m / 1 366.4 kN ⇒ gap 25.10 ± 0.70 m、peak 1 329.8 ± 66.3 kN、H2 0.0273 ± 0.0005（±2% 带 57.7 ± 1.3%），band 全 1.0、零穿透、三 seed 全过门；论文 main.tex 已按此更新（含 3 行种子表 `tab:trainseed`）。往期投次与归因的完整正文已迁至 `docs/logs/progress/PROGRESS_2026-11.md`（append-only）；结论见 ADR-085~100 / `DIAGNOSTICS_2026-11.md` §19.73–19.95。 |
| 下一步 | **① P2 已定（ADR-100）**：H3 保留为小劣化结论——安全后果量保持、列距劣化约 13%（旧 ckpt 67%），不主张泛化保持。**② 列距 ±5% 已定（ADR-100）**：不作主 claim 过门项，仅作 H3 的 Hu2026 稳态对照。**③ peak 只作安全约束 ≤1500 kN，不再是目标/卖点（ADR-099；1180 已退役）**；w20 采用 ep15、弃 ep20，不再开 peak 窗口（§19.95）。**④ ep15 留出段复跑已完成（§19.95.1）：gap +13.3%、peak +1.8%、band 1.0、零穿透；H3 改为「小劣化/可接受代价」；下一步写主表/H3**。claim 靶子按 **ADR-096**（只对 Tube MPC + 安全门）。**净空轴消融不做**：eval 下初始间距恒为 `d_eff`，且"人为间距偏移"已于 2026-08-20 按场景错误移除（§19.93.8 末段），不再列入下一步。 |

## 2026-12-01～12-03 迁移批：HANDOFF_20261202 迁入（append-only）

> 来源：根目录 `HANDOFF_20261202.md`（临时交接，迁完即删）。结论分流：计划 → PIPELINE §0.1；判决 → `DIAGNOSTICS §19.97`；命名 → ADR-101；审查 → `CLAIM_EVIDENCE.md` Audit additions + `CROSS_AGENT_REVIEW.md §九`。

### 12-01 cross-agent 三层审查（结论）

- 三层：raw API `qwen3.8-flash` 盲评（只给数字、实验清单、claim 原句）；工具代理同族 `general`（只读 `outputs/`，禁读论文/ADR）；工具代理 `qwen3.8-flash`（同禁令）。
- 真 bug：`simulator_model()` 的 `cyclic_degrade` 默认值为 False，已修（`src/metadata.py`，19 项测试通过）；**旧归档 metadata 仍写 False，实际物理为 True**（构造对比核实）。不得信归档 metadata 的该字段。
- 误报：两个 band 混为一个（"57% < 90% 门槛"）；MPC plant 不同（实为 metadata 字段错）。
- 落地：流程 `CROSS_AGENT_REVIEW.md`；记录 `CLAIM_EVIDENCE.md` Audit additions（两个 subagent session id 可 resume）。

### 12-02 L3 三组配方 pilot（判决）

- V1 27.27 m / 1 318.2 kN；V2 25.08 m / 1 302.6 kN；V3 24.83 m / 1 470.2 kN（ep12 fixed-60，各 12 集）；BC 23.84 / 执行器 24.54 均优。判据（gap < 23.84 且 peak ≤ 1500）全部不满足 ⇒ 按 §0.8.5 预注册规则转 A。详见 `DIAGNOSTICS §19.97`。
- 论文 `main.tex` 6 页，32 refs，编译通过；已做修正：3 种子表、消融口径、13.3% 基数、指标定义、MPC 1 s/步说明、字体。
- **未做（阻断 P3）**：内部消融表未进正文；归因句（`main.tex` 约第 228、231 行）仍写"MARL 改善编队"，与数据冲突；C8/C9/C10 为 FAIL。`check_claims.py` 当前 `BLOCKED: C8, C9, C10`（退出码 1）。

### 12-02 命名争议（未决）

- 12-02 已把全稿 "residual" 改为 MARL（23 处）+ ADR-101 + `RESEARCH_POSITIONING §1.2` 术语块。
- owner 随后说"我不是让你改名，不要改动论文"。是否保留改名、或只回退命名部分，**待 owner 确认**（见 PIPELINE §0.1）。

### 资源

- 云费 0 元，余额 71.55 元；未开任何实例。
- 同机串行：L3 串行跑完；若并行需 owner 豁免。
- 本地 200 集单 seed（B 方案）估算：本地约 60 h / 0 元；云端约 86 元（余额不足），须先改奖励权重再跑，判据 ep150–200 gap < 23.84。

## 2026-12-04 A 臂 5-seed 收口、论文改写与 P4 审查

- **A 臂确认完成**：seeds 0–4 固定 60 ep15 评估为 25.74 / 24.35 / 25.20 / 25.50 / 25.08 m；μ = 25.17 ± 0.53 m，0/5 低于 BC 23.84 m（均值 +1.33 m，SD 0.53，单样本 t≈5.6），安全门全过。判决 `NO_DETECTABLE_GAIN`（`outputs/results/decompose/adr103_5seed_summary.json`）。
- **B 臂暂停**（ADR-104）：压力/常规/编队感知三轮探针显示 direct ED/AB（ED∈[0,1]+二值 AB、无牵引）维持不了编队（跟随列落后 2.0/4.7 km）；只作可行性负结果，不据此推"规则层必要"。
- **论文改写**：中英文稿改为"系统级评估 + 负结果"，6 页；C8/C9/C10 撤回，C16–C26 新增；`check_claims.py` 18/18、`check_all.sh` GATE OK。commits `9d41db7`（初版改写）、`60b7b40`（按 cross-agent 裁决修正）。
- **P4 cross-agent**：Replicator 17/17 数字 MATCH；Methodologist/Adversary 确认 MPC 不对称、n=1、seed0 选点、无组件消融、峰值聚合、5/5 退化、穿透定义、holdout 最坏初速、B 臂两个量等；已改文字并在局限写明需新实验项（多集、MPC 同条件、消融、更大预算、逐 seed 留出段）。
- **云费 0**；未开实例。

## 2026-12-05 ADR-105 5×5 多集评估

- 30 集（seed 0–4 × eval_seed 0–4 + BC 5 + M0 5），all exit 0，约 8 h 本地，0 元。
- per-seed 均值：30.14 / 30.75 / 30.95 / 38.46 / 31.50 m；overall 32.36 ± 7.49 m，peak 1 326.4 kN；安全门全过。
- BC 30.70 m，M0 30.21 m；learned−BC 配对 +1.66 ± 5.34 m，t=1.55 ⇒ 五初速不显著；fixed-60 的 5/5 退化是协议特定。
- 论文补五 seed×五初速句、移除逐初速表以保 6 页；台账 C27–C31；`check_claims.py` 23/23、`check_all.sh` GATE OK。

### 12-05 事故：A-only once 任务二次触发（已收口）

- **事实**：A-only 的 `schtasks` 任务（`/sc once /ST 23:59`）在 12-04 23:59 再次触发，重复训练 seeds 3/4：s3 的 ep1–20 与 `bc_warmstart.pt` 被覆写；s4 的 ep1–14 被覆写（ep15–20 仍是原始文件）；10:07 在 s4 ep14 处停止。
- **证据链核查**：s3 重复 checkpoint 的 fixed-60 评估**逐位复现**原始 25.5003007 / 1291.3808；s3 的 5×5 评估（02:41–03:50）早于 04:58 的覆写，使用原始 checkpoint；s4 的 fixed/5×5 评估（12-04 13:07 与 12-05 04:08–05:17）均早于 s4 重复训练（06:52 起），使用原始 ep15。**证据数值未失真**；但 s3 的原始 checkpoint 文件已丢失，当前文件是行为等价的重训版。
- **holdout 5×5**：启动后约 1 分钟被停止，无输出文件，未污染。
- **处置（机制）**：删除本轮全部 ADR103/104/105/106 once 任务；A-only/5×5/holdout 启动器加 `done` 重入保护 + **原子 `mkdir` lock**，并在结束时 `schtasks /Delete` 自删；holdout 用已过去的 `/ST` + 启动后立刻删任务；后续 once 任务不得留到预定时刻。
- **2026-12-05 判定**：holdout 5×5（ADR-106）属冗余（描述性、不改变结论、约 8 h），已停止、无结果，不进论文/台账；5×5 训练剖面评估保留。
