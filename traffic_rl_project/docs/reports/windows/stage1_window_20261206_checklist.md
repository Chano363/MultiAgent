# 阶段 1 云窗口检查单（2026-12-06，owner 已批四件套）

> 目的：阶段 1 预算曲线，1 seed × 120 episodes，fixed-60 主端点第 120 轮。
> 本单是 G1 六问留痕；任一“否”不得开训。

## 0. 四件套（owner 2026-12-06 批准）

| 项 | 值 |
|---|---|
| 规格 | `ecs.c9i.2xlarge`（8 vCPU / 4 物理核 / 16 GiB） |
| 镜像 | `m-f8z09vbg8hj75vimctli`（`traffic_rl_env_20261126`） |
| 单价 | 1.436 + 0.084 = **1.52 元/h** |
| 内容 | 1 seed × 120 episodes；quick eval 每 20 集；本地 fixed-60 评估 ep20/40/60/80/100/120 |
| 总价 | **≤60 元**（cap；余额 71.36 元，留 ≥11 元） |
| 墙钟 | **≤40 h**（含启动/收账；训练按 20 集 6.4 h 外推约 38 h） |
| 评估 | 云端 quick eval 只作安全护栏；**主端点用本地 fixed-60**，与 BC 23.84 同机 |

## 1. G1 六问

1. **判据锚**：阶段 1 闸门 = 第 120 轮 fixed-60 gap 超 BC 23.84 ≥1.0 m 且过安全门（peak ≤1500 / band ≥90% / 零穿透）；依据 `PROGRESS_2026-12.md` v7.2 / 闸门表。**是**。
2. **文献对标**：MAPPO 训练预算曲线 + BC 初始化；本窗口只延长同一配方（20→120 episodes），不引入新机制。**是**。
3. **从头训/纯延长**：同一 reward / action / prior，纯延长；ADR-070 禁的是“热启动 + 奖励面变化”，本窗口不适用；BC warmstart 仍为同一配方。**是**。
4. **确定性快评协议**：云端 `cover_quick_eval_watch.sh` 每 20 集跑一次（peak ≤1500 / band ≥0.85 / 零穿透 / peak 上行 ≤2% 即破线）；本地 ep20/40/…/120 各跑 fixed-60（`--init_speed_kmh 60 --n_seed 1 --eval_seed 0 --decision_interval 10`）；第 120 轮为主端点。**是**。
5. **塌缩护栏**：ADR-070 适用（长续训）；护栏 = 云端 quick eval 破线 + `instance_watchdog` 心跳 + closer 的 `BREAK_LINE/DEAD` abort + 本地 30 分钟汇报盯 `train_history`；若 reward 连续 2 集低于前 5 集中位数 50%，停训并从最近健康 checkpoint `--resume` ≤10 集（owner 预授权一次）。**是**。
6. **closer**：开实例后立刻 `register_closer_pair.ps1`（primary+backup，deadline 2400 min），`verify_closer_settings.ps1` 读回电池双项 False / `StartWhenAvailable=True` / `RestartCount>=3` / `MultipleInstances=IgnoreNew`；closer 不在位不得开始训练。**已执行（2026-12-06 17:55）**：`stage1_120_closer_primary` + `stage1_120_closer_backup` 均 Running（Interactive+trigger）；verify 读回 `RestartCount=3`、`StartWhenAvailable=true`、`MultipleInstances=IgnoreNew`、电池双项 false、`all_pass=true`。

## 2. 启动顺序

1. `prepare_upload.sh --config formation_ed_ab_3train_1plus108_w7edab20.yaml`
2. `preflight_payload.sh --config ... --episodes 120 --seed 0 --ckpt-dir ...`
3. 开通实例（`provision_aliyun_ecs.py --image m-f8z09vbg8hj75vimctli --type ecs.c9i.2xlarge --disk 60`）
4. 注册 closer + verify（回执贴回本节）
5. rsync 代码 + `.preflight_ok` + `.upload_payload`
6. `instance_bootstrap.sh`（RUN_ID=stage1_s0_120ep_20261206，EPISODES=120，COVER_QUICK_EVAL=1，COVER_EVAL_EVERY=20）
7. 本地 `run_lifecycle.ps1` + checkpoint 轮询/本地 fixed-60 评估
8. 结束：pull → 本地 ep120 评估 → stop 复核 `StoppedMode=StopCharging` → 释放

## 3. 停机/失败

- 训练异常：保留产物，标 ABORTED，不引用；closer 停机；本地核查。
- 塌缩：停训、保留、`--resume` 最近健康 checkpoint ≤10 集；仍失败则关窗。
- 超时/超预算：closer deadline 2400 min 硬停；本地 `run_lifecycle -MaxHours 40` 兜底。
