# 阶段 2 2×2 pilot 云窗口检查单（2026-12-07，owner 已批预算）

> 目的：残差/直接 × BC/从零 四格 pilot，只回答“该配置有无信号”；不做统计 claim。
> 本单是 G1 六问留痕；任一“否”不得开训。前置代码 = ADR-111（三档 AB + BC 非负 ED）。

## 0. 四件套（owner 2026-12-07 批准）

| 项 | 值 |
|---|---|
| 规格 | `ecs.c9i.2xlarge`（8 vCPU / 4 物理核 / 16 GiB），复用 `i-f8zewl8wqofxn9vsuyjv` |
| 镜像 | `m-f8z09vbg8hj75vimctli`（`traffic_rl_env_20261126`） |
| 单价 | 1.436 + 0.084 = **1.52 元/h** |
| 内容 | probe（三档 AB 规则教师，全程）+ 4 cells × 20 episodes（seed 0）；quick-eval 每 10 集；本地 fixed-60 ep10/20 每 cell |
| 总价 | **≤69 元**（cap；余额 111.64 元） |
| 墙钟 | **≤40 h**（probe ~13 min + 4 × 4–6.4 h + 评估/收账） |
| 评估 | 云端 quick-eval 只作安全护栏；主端点用本地 fixed-60（与 BC 23.84 同机） |

## 1. G1 六问

1. **判据锚**：pilot 只写“该配置有无信号”；信号 = ep20 fixed-60 gap 相对同臂基线有方向、且不破安全门；不做“优于 BC”统计 claim。依据 `PROJECT_PIPELINE §0.1` 阶段 2 行 + ADR-103/104。**是**。
2. **文献对标**：残差 RL（Silver2018 / Johannink2019）与直接动作臂；四档 AB 的离散化对标 ADR-112；2×2 设计来自 2026-12-05 Methodologist 审查（规则幅度 × BC 先验）。**是**。
3. **从头训/纯延长**：2×2 同时含 from-scratch（residual_scratch / direct_scratch）与 BC 热启动（residual_bc / direct_bc）；奖励面不变；四档 AB 是动作离散化，已过 ADR-112 映射审计（`outputs/logs/stage2/direct_ab_mapping_audit.json`）与 G3 全程 probe。**是**。
4. **确定性快评协议**：云端 `cover_quick_eval_watch.sh` 每 10 集（ep10/ep20）跑 31500 步；peak ≤1500 / band ≥0.85 / 零穿透 / peak 上行 ≤2% 即破线；本地 fixed-60 ep10/20 每 cell（`--init_speed_kmh 60 --n_seed 1 --eval_seed 0 --decision_interval 10`）。**是**。
5. **塌缩护栏**：ADR-070 适用；云端 quick-eval 破线 + root watchdog 心跳 + closer `BREAK_LINE/DEAD` abort；若 reward 连续 2 集低于前 5 中位数 50%，停该 cell，保留产物，不盲目重跑。**是**。
6. **closer**：开实例后立刻注册 primary+backup（deadline 2400 min），`verify_closer_settings.ps1` 读回电池双项 False / `StartWhenAvailable=True` / `RestartCount>=3` / `MultipleInstances=IgnoreNew`；closer 不在位不得开始训练。**执行中，回执见本节追加**。

## 2. 启动顺序

1. `prepare_upload.sh --config formation_ed_ab_3train_1plus108_stage2_direct_scratch.yaml`
2. 对 4 个 stage2 配置各跑一次 `preflight_payload.sh --episodes 20 --seed 0 --ckpt-dir ...`
3. `instance_state_aliyun_ecs.py --start i-f8zewl8wqofxn9vsuyjv`（拿新公网 IP）
4. `register_closer_pair.ps1 -RunTag stage2_2x2_20261207 -Ip <IP> -DeadlineMin 2400 -StartMarker stage2_2x2_START -TaskPrefix stage2_2x2 -ExitPattern 'stage2_done=' -ExitMinCount 1 -ExtraPullGlob '/root/traffic_rl_project/outputs/results/formation_10kt_1plus108/stage2_2x2_20261207_*'`
5. `verify_closer_settings.ps1`（all_pass=true）
6. rsync 代码 + `.preflight_ok` + `.upload_payload`；核对远端 `.git_commit`
7. tmux 启动 `scripts/cloud/stage2_start.sh`
8. 本地轮询：每 cell 的 quick-eval 日志 + 本地 fixed-60 ep10/20；收账后 StopCharging 复核

## 3. 停机/失败

- probe FAIL：写 `BREAK_LINE`，窗口停止，不开 4 cells。
- cell BREAK_LINE / rc≠0：停窗口，保留产物，不引用该 cell 读数。
- 超时/超预算：closer deadline 2400 min 硬停；root watchdog 心跳超时自停。
- 收账：closer 回传 → 本地 fixed-60 → `Status=Stopped / StoppedMode=StopCharging` 复核。

## 4. 成本与依据（AGENTS.md 要求）

- **收益**：回答 ADR-104 留下的“动作空间 vs 预算”混淆；四格 pilot 是阶段 2 全量前的唯一低成本筛查。
- **依据**：ADR-103/104/111；2026-12-05 Methodologist 的 2×2 设计；traction probe PASS（最终头位偏移 −1.4 / +97.8 m）；三档 AB 映射审计 PASS。
- **预期**：pilot 只作“有无信号”，正结果概率不高；不承诺性能。

## 5. 执行回执（2026-12-07 13:08）

- closer 注册：`stage2_2x2_closer_primary/backup` Running；`verify_closer_settings.ps1` 读回 `all_pass=true`（12:58）。
- 实例启动 12:58，IP 47.115.212.163；13:01:42 `stage2_2x2_START`；probe 13:01–13:08。
- **G3 probe FAIL**：`band_rate=0.629 < 0.90`（peak 932.1 kN、rear 0、switches 10.3/1000 均过；route_end 49600.5 到达）。原因：规则教师 39.7% 的 AB 步是 CYCLIC(50 kPa)，三档映射到 MIN(70 kPa)，制动力偏强 ⇒ 速度带崩。
- 窗口按预注册停止：`BREAK_LINE probe_fail rc=1`；**未开任何训练**；closer 13:10:54 复核 `Status=Stopped / StoppedMode=StopCharging`，CLOSEOUT_OK。
- 成本：实例运行约 12 min，<0.5 元；余额 111.64。
- **结论**：ADR-111 的三档 AB（RELEASE/MIN/SERVICE）不能作为 direct arm 的可行离散化；**已按 ADR-112 改四档（RELEASE/CYCLIC/MIN/SERVICE，映射误差 0）**，四档 probe **PASS**：band 1.000、peak 942.2 kN、rear 0、switches 3.25/1000、route_end 49 600.5 m；2×2 于 18:17:06 启动（residual_bc 先跑）。
- **SSH 事故（2026-12-07 17:2x）**：本地公网 IP 变为 `103.151.173.207`，安全组只放行旧 IP `120.244.110.105/32` ⇒ SSH 全超时、closer 读不到实例；已加 `103.151.173.207/32` 的 22 端口规则并恢复。17:22 那次停机原因未完全定位；本次窗口已恢复 SSH 并重启，poller 已在跑。

