# 重载列车群组协同控制（Train Fleet RL）

研究面向**长大下坡重载列车编队**的多智能体强化学习协同控制。每列列车为一个智能体，在牵引、电制动及经授权的操纵上学习协同；保留真实的空气制动传播、充风、车钩动力学和安全约束。研究不预先限定 MAPPO，动作空间、时间尺度、观测、协同机制与算法均可由证据驱动重构。

| 项 | 值 |
| :--- | :--- |
| 研究对象 | 朔黄线 49.6 km 真实剖面；3 列万吨级 `1+0` 编组（每列 1 机车 + 108 货车，10988 t），共 3 个智能体 |
| 主配置 | `configs/experiments/formation_ed_ab_3train_1plus108.yaml` |
| 安全底线 | 车钩断面力绝对峰值 ≤1500 kN、领航速度带内率 ≥90%、零穿透、最小净空为正；1000 kN 仅内部目标 |
| 方法设计 | [深度协调图（DCG）](docs/reports/windows/stage1a_branches_20261227.md#p1深度协调图方法设计)：检验相邻联合动作价值能否改善两对列距 |
| 后续对照 | 主方法出现可重复正信号后，再冻结本项目自建标准 MPC 与 Standard MAPPO 的同环境比较；当前无胜出主张 |

**现在在做什么 → [`docs/PROJECT_PIPELINE.md`](docs/PROJECT_PIPELINE.md)；研究定位与路线 → [`docs/RESEARCH_POSITIONING.md`](docs/RESEARCH_POSITIONING.md) · [`docs/reports/windows/project_research_20261227.md`](docs/reports/windows/project_research_20261227.md)。** 本文件不复述状态，也不写“下一步”。

## 阶段脉络

本项目早期曾用于无人机编队（阶段一）和旧版 MAPPO 实验；这些内容已归档，不作现行研究路线或代码依赖。当前只维护重载列车编队多智能体强化学习研究；历史内容见 [`docs/logs/progress/ARCHIVE_PHASE1_UAV.md`](docs/logs/progress/ARCHIVE_PHASE1_UAV.md) 和文档归档区。

## 环境与运行

环境：WSL2 Ubuntu + conda 环境 `traffic_rl`（Python 3.10，GPU 训练，不重复安装）。当前没有可直接启动的训练或长跑授权，不要按旧命令开跑；任何新仿真、训练、评估或实验必须按 [`docs/PROJECT_PIPELINE.md`](docs/PROJECT_PIPELINE.md) 的当前任务单和审批执行。

```bash
source ~/miniconda3/etc/profile.d/conda.sh && conda activate traffic_rl
cd /mnt/d/Code/MultiAgent/traffic_rl_project
```

长跑**不要**从 IDE 内置终端起进程（客户端关闭会连带杀掉 WSL 进程）。启动、判活、产物三件与输出目录规则见 [`docs/rules/EXECUTION_RULES.md`](docs/rules/EXECUTION_RULES.md) 和根 `AGENTS.md`。评估与开发命令按当前任务单冻结版本使用，不沿用旧主配置的默认调用。

## 目录结构

```
run_training.py          # 训练入口
configs/experiments/     # 当前正式配置；探针配置不入库
src/
├── train_dynamics/      # 纵向动力学（NeTrainSim 公式、车钩、制动力）
├── environments/        # Gym 封装（train_fleet_env.py = 主环境）
├── controllers/         # 规则 / 安全保护 / MPC 等底层控制器
├── algorithms/          # 现有 MAPPO 实现与后续算法
├── trainer/             # 训练循环、配置 schema、rollout
├── evaluation/          # 评估与诊断脚本
├── networks/ utils/
tests/                   # pytest
scripts/                 # 运维与校验脚本
docs/                    # 全部文档，入口 docs/README.md
outputs/                 # 实验产物（不入库，勿提交、勿覆盖历史）
history/ reference/      # 历史与外部参考代码（不参与当前构建）
```

## 三个会让你白跑一天的点

1. **`outputs/` 不入库，clone 下来是空的。** 复评/重绘前先确认已有归档目录，没有就按当前任务申请运行，不自动重训。
2. **三个输出目录要一起换。** 只改 `checkpoint_dir`、不管 `results_dir` / `figures_dir`，后两者会落回主配置路径并覆写历史产物。冒烟与调试也必须整套重定向。
3. **YAML 键名写错不会报错。** `config.get(k, default)` 可能悄悄使用默认值；改完配置先核对实际生效值与运行时证据，不能只看配置里写了什么。

硬约束（长跑不得挂 IDE、验证默认整程、改动验收口径）见根 [`AGENTS.md`](../AGENTS.md)；执行规范见 [`docs/rules/EXECUTION_RULES.md`](docs/rules/EXECUTION_RULES.md)。

## 文档入口

读书顺序：**本文件 → `docs/PROJECT_PIPELINE.md` → `docs/rules/EXECUTION_RULES.md`**，查东西去 [`docs/README.md`](docs/README.md)（唯一索引）。

| 想找 | 去哪 |
| :--- | :--- |
| 当前任务、边界、暂缓项 | [`docs/PROJECT_PIPELINE.md`](docs/PROJECT_PIPELINE.md) |
| 研究定位 / 当前假设 / 候选方法 | [`docs/RESEARCH_POSITIONING.md`](docs/RESEARCH_POSITIONING.md) · [`docs/reports/windows/project_research_20261227.md`](docs/reports/windows/project_research_20261227.md) |
| 当前实验与交接 | [`docs/reports/windows/stage1a_branches_20261227.md`](docs/reports/windows/stage1a_branches_20261227.md) · [`docs/logs/RESULT.md`](docs/logs/RESULT.md) |
| 干活前必读的规范与易错点 | [`docs/rules/EXECUTION_RULES.md`](docs/rules/EXECUTION_RULES.md) |
| 改码前速查（动力学 / 安全 / 训练 / MPC） | [`docs/knowledge/`](docs/knowledge/) |
| 踩坑与决策记录 | [`docs/logs/learnings/LEARNINGS.md`](docs/logs/learnings/LEARNINGS.md) · [`docs/logs/decisions/DECISIONS.md`](docs/logs/decisions/DECISIONS.md) |
