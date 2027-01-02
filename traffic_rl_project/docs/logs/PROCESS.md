---
title: DeepSeek 执行过程
date: 2026-12-19
status: active
owner: DeepSeek
supersedes: null
---

# 执行过程

按「日期 · 事项名」追加实际完成的操作、影响范围、阻塞及最近可复验位置。命令指向 [进度流水](progress/PROGRESS_2026-12.md)，交付指向 [RESULT](RESULT.md)。不另编章节号，不在此排计划。

## 2026-12-19 · 验收交接

验收方已复跑双频、牵引移交和配对采集器测试，并用独立夹具复核边界。交接基准为包含既有未提交改动的工作区，详见 [LOG](progress/PROGRESS_2026-12.md)。本次验收未修改训练或评估代码。

## 2026-12-19 · 双频返修

按 [RESULT](RESULT.md) 六项反例先写回归夹具并在旧实现上复现失败（`before_fix.log`，9 failed），随后修复：模型/控制来源加载前校验与 rule/learned 隔离、确定性交互与双频慢动作重放拒绝、`fast_learning_rate` 配置隔离、无效样本 GAE 阻断、按原始步分组的专家时间块/重复拒绝/事件列校验与专家采集恢复、以及恢复后同批合成更新对拍。改动集中在既有双频实现文件及新增 `tests/test_dual_rate_rework.py`；未触碰计划、决策、进度或规则正文，未运行训练、整程、D/E、云资源或提交。当前可恢复位置：修复后返修测试 11 项与既有回归全部通过，烟测/日志在 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_rework_20261219/`；交回内容见 [RESULT](RESULT.md)，命令见 [LOG](progress/PROGRESS_2026-12.md)。

## 2026-12-19 · 双频返修第二轮

按新的 [RESULT](RESULT.md) 两项退回先补 `tests/test_dual_rate_rework2.py` 并在旧实现复现 18 failed（`before_fix2.log`），随后补全：完整复合包/仅权重/纯旧包的加载前完整性校验与原子拒绝、worker 载荷校验、`--rule-only` 与 learned 快供给冲突的采集器入口拒绝、以及逐原始步组的重复轨迹交叉检测。改动 `base_agent.py`、`mappo_agent.py`、`fast_chase_agent.py`、`dual_rate.py`、`fast_chase_spec.py`、`paired_reward_collector.py` 与新增回归测试；只写白名单三份交接文档。验证：新增 20 项测试、19 个文件合并回归、并行/串行恢复/采集器 smoke、`--rule-only` 入口日志与受保护文档逐文件清单核对；未运行 D/E、整程、训练、云资源或提交。证据在 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_rework_20261219/`，交回内容见 [RESULT](RESULT.md)，命令见 [LOG](progress/PROGRESS_2026-12.md)。

## 2026-12-19 · 检查点恢复返修

按验收方检查点恢复独立复核，接手与交回各核对 555 文件清单通过。先复现 LOG 七用例：改前七项全失败；补充 `tests/test_dual_rate_rework3.py` 后在旧实现上 14 failed / 1 passed。随后修复四处恢复链路：快策略私有生成器恢复改用校验返回的 CPU 字节克隆；慢策略在 CUDA 保存、校验并恢复 `torch_cuda_rng_state`（`torch_rng_device` 标记实际采样设备，保留旧 CPU 包兼容）；Adam 动量按参数组与参数顺序显式校验形状和有限性，模型/worker 权重拒绝非有限值；显式仅权重路径剥离快慢训练计数等训练状态，完整恢复仍拒绝无效计数。改动 `base_agent.py`、`mappo_agent.py`、`fast_chase_agent.py`、`dual_rate.py` 并新增回归测试；只写白名单三份交接文档，未新建输出目录。验证：LOG 七用例改后全通过，新增 15 项通过，原 206 项加新增合并回归 221 passed，门禁 `[GATE OK]`，空白与清单核对通过；原始输出嵌在 [LOG](progress/PROGRESS_2026-12.md#2026-12-19--检查点恢复返修)。未运行 D/E、整程评估、真实 BC 拟合、训练窗口、云资源或提交。交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频 D1–D3 本地探针

按本轮批准范围连续执行 D1–D3（不执行 D4/D5、训练、整程评估、BC 拟合或云资源）。新增 `scripts/probes/chase_dual_rate_d_probe.py`，未改 `src/`，未新建输出目录；探针退出 0、`overall_pass=true`。D1：记录 16 个输入文件哈希，读回主 YAML 配置及显式开启规则供给的运行时字段/schema，`check_start_conditions.py` 通过，§0.8.2 开训闸不适用且无在跑训练进程；D2：生产配置默认关与显式关四步观测/奖励/动作/审计逐值一致，无快键与快事件；D3：验证列序点开/改幅/撤销、负 coord 保留、速度带限幅、规则 chase 禁用且缺 provider/字段无 fallback、同状态配对请求改变控制器与实际 ED、安全层最终否决与实际力字段、双频采样/掩码/log_prob/GAE、串并行对拍、确定性评估与复合材料恢复。复跑既有 20 文件回归 221 passed（98.31s），探针 `py_compile`、门禁 `[GATE OK]`、新基线 555 文件清单受保护文件核对均通过。读数见 [LOG](progress/PROGRESS_2026-12.md#2026-12-20--双频-d1d3-本地探针)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频 D1–D3 补验

按更新后的 [RESULT](RESULT.md)「待确认的补验清单」1–4 重做 D1–D3 本地探针，不执行 D4/D5、真实 BC 拟合、训练、整程或云资源；保留前一版离线反例作为负测（新增 `tests/test_chase_dual_rate_d_probe.py` 11 项）。重写 `scripts/probes/chase_dual_rate_d_probe.py`：D1 从归档 H1 `experiment.yaml` 派生配置并记录差异/哈希/运行时 H1 开关/快供给/观测/速度带，覆盖真实 learned 与 rule 回调，脚本注入单独标注，记录调用方批准依据并移除硬编码批准；前置/进程检查失败立即退出，D2/D3 调用用测试锁定为零。D2 增加独立旧路径夹具（git HEAD `83b2b53` 的 `train_fleet_env.py` 包装导入当前同一套物理/控制/安全模块），与默认/显式关闭三臂 4 步原始数组/审计/状态逐值一致，严格比较器拒绝 NaN/Inf/形状/None/空数组/缺键/审计结构差异，原始数组与首个差异写入证据目录。D3 在 H1 下固定初始状态/随机流/慢动作/分叉前请求，逐场景只在一个跟随列一个控制点改变请求，验证开、改幅、撤销到达实际 ED 与物理力（电制动力与空气力/断面力原始 N 配对差），保护否决场景定位在 `etcs_permitted` 安全层（实际 ED 均 0.75、力差 0），尾列控制点定位在控制器输出前抵消；脚本注入、随机初始化真实快网络（seed 20261220，权重哈希）与规则供给对照分开报告。证据独立目录 `outputs/logs/review/chase_dual_rate_d_supplement_20261220/`（原始配置、派生配置与差异、脚本/输入哈希、命令与退出码、D2 原始数组、D3 逐事件与配对差、`evidence_sha256.txt`），探针退出 0、`overall_pass=true`；新增 11 项与既有 221 项合并回归 `232 passed in 109.86s`；`py_compile`、门禁 `[GATE OK]`、新基线受保护文档清单核对均通过。读数见 [LOG](progress/PROGRESS_2026-12.md#2026-12-20--双频-d1d3-补验)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频追距补验离线返修

按新的 [RESULT](RESULT.md) 顶部任务只修判定器与测试：不启动环境、不重跑探针、不改 `src/`、原归档/原清单/验收方反例只读。`scripts/probes/chase_dual_rate_d_probe.py`：D1 进程扫描改为纯函数可注入模拟进程表，只排除本进程 PID，识别另一同名探针及训练/评估进程，不可用返回中止；旧路径包装导入前核对固定 SHA-256 与 `git show 83b2b53` 原字节，错误引用拒绝且不导入。D2 新增逐臂完整性校验（reset+全部步骤、步序、三列审计身份、必需字段/形状/有限性，reset 仅力允许空）与严格比较，长度错误进入最终判定；D3 新增离线事件判定 `judge_d3_events`，按 H1 配置校验全部事件列序/数量/请求表与实发请求/解码/四类力形状与有限性，配对差缺失或形状不符不再按 0 处理；保护否决与尾列抵消强制实际 ED 与四类力有效零差并分别保留保护介入/控制器输出证据，正例强制物理输入与电制动力差同时存在。新增 `run_offline_review` 离线模式与合成单测 `tests/test_chase_dual_rate_d_probe.py`（15 项）。独立证据目录 `outputs/logs/review/chase_dual_rate_d_probe_rework_20261220/`：离线复核（原归档内存副本）退出 0，D1/D2/D3 全通过，D2 负例 6/6、D3 负例 10/10 按预期拒绝并记录首错；合成 pytest 15 passed、退出 0；Torch 线程 `num_threads=1/interop=6`、OMP/MKL=1 已记录；命令、退出码、哈希、逐例预期/实际与首错均在目录内。门禁 `[GATE OK]`，执行前后按 LOG 新指纹 `a2f8104b…` 清单核对通过。读数见 [LOG](progress/PROGRESS_2026-12.md#2026-12-20--双频追距补验返修)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频探针默认入口返修

按 [RESULT](RESULT.md) 顶部默认入口复核单修复三项阻断，只改原探针、对应测试、新独立证据目录和三份白名单文档；不启动环境或重跑探针，`src/`、原归档、原清单、验收方反例目录均未改。D2：`_validate_audit_branch_and_mask` 让 `ab_branch`/`clip_mask` 接受同语义 JSON 列表与原生 NumPy 数组，并校验机车数、一维形状、元素类型/非空；保留缺失、None、空、二维/错长、非有限与错类型拒绝。D3：把误落在 `judge_d3_events` 返回后的采集代码恢复为独立 `probe_d3`；`probe_d3` 末尾调用同一 `judge_d3_events`，判定结果进入 D3 `checks`、`first_error` 与总结果，保留前缀状态/RNG、采样、串并行、确定性与恢复检查；`_strict_int`/`_strict_finite_scalar` 先校验整数（二值、步、列、场景步、分叉点及元数据请求）再使用；`ab_branch` 同时拒绝空字符串；reset 力数组拒绝非空标量/错误形状。D1：进程扫描补 `src.evaluation.evaluate_decompose` 等模块形式，空表、仅表头、无可解析 PID 返回不可用。合成测试 `tests/test_chase_dual_rate_d_probe.py` 增至 22 项：覆盖原生数组/列表双表示、D2 审计坏值、D3 整数/布尔/元数据先验、规则供给事件截短，以及经默认 D2/D3 分派的成功与坏事件失败路径（不向入口传替代 D2/D3 函数）。独立证据目录 `outputs/logs/review/chase_dual_rate_d_entry_rework_20261220/`：验收方 `check_entry.py` 原件 10/10 `ok=true`、退出 0；离线归档复核退出 0（D1/D2/D3 通过，负例 6/6 与 10/10 拒绝）；pytest 22 passed、退出 0；`pyflakes` 与 `py_compile` 退出 0；门禁 `[GATE OK]`；前后指纹核对与旧归档清单校验通过；Torch 线程 `num_threads=1/interop=6`、OMP/MKL=1。读数见 [LOG](progress/PROGRESS_2026-12.md#2026-12-20--双频探针默认入口返修)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频 D4 短窗活性与 D5 归档预算

按负责人本轮“下一次的范围已经确定，全面批准”，执行 [RESULT](RESULT.md) 顶部已列明的 D4/D5，不越界到整程、BC 拟合、训练、扩种、云资源或提交推送。新增本地探针脚本 `scripts/probes/chase_dual_rate_d4_probe.py`（D4）与 `scripts/probes/chase_dual_rate_d5_budget.py`（D5），证据统一写入新的扁平独立目录 `outputs/logs/review/chase_dual_rate_d4_d5_20261220/`；未改 `src/`、D1–D3 原归档或旧验收目录。D4 先过进程表扫描（27 个可解析 PID、活动冲突为空）、`check_start_conditions.py`（H1，退出 0）、批准依据留痕与产物隔离预检，然后同机串行运行规则供给和未训练快网络两臂，每臂 3000 物理步、零更新。两臂慢策略同为 H1 `mappo_fleet_best_dec_ad2_cp_seed2.pt`（SHA-256 `93cf31c2…91ee`，策略状态哈希 `60f88360…b8b0`），初始状态/观测、头位 `[4300.0, 2875.32, 1450.64]` 与第 0 步慢动作逐值一致；规则臂用真实 `RuleFastProvider`（无快参数），快网络臂用重新初始化 `FastChaseAgent`（`training_step=0`、优化器空、权重哈希 `35010db1…a727`、私有种子 20261220）经真实 `LearnedFastProvider`；每步 10 慢决策间隔、2 个跟随列事件，累计每臂慢调用 300、快回调 6000、事件 6000，并逐一校验步号、`ti=[1,2]` 中尾列顺序、请求/裁剪/解码、保护字段与事件、控制/环境/实际 ED、四类实际力形状（109/109/109/108）与有限性、provider 类型及无脚本/规则回填。规则臂 `b=1` 3155、保护事件 1610（`etcs_ebi` 576 / `etcs_permitted` 787 / `coupler_force_limit` 247），快网络臂 `b=1` 4385、保护事件 1092（`etcs_ebi` 477 / `etcs_permitted` 615）；两臂 `v_req` 越上下限均 0 次（未触发如实标注），四类实际力均有非零事件记录。D5 独立审计 NPZ 与逐步 JSON 两臂各 6000 条事件通过 `d4_evidence_audit.json`，随后校验并整体复制 D1–D3 归档 21 个文件为 `d1d3_*`（原清单 20 项无坏项，D1/D2/D3 均通过、D3 88 事件），归档命令/退出码/耗时/运行读回/逐列事件与哈希，并以 45000 步整程上限（另列 H1 YAML 31500 步）做线性外推：规则单臂 636.88/667.04 s、199.3 MB；快网络单臂 831.86/864.38 s、192.1 MB；两臂 1468.74/1531.42 s、391.4 MB（31500 步两臂 1074.18 s、275.2 MB）；仅作成本估算，不作峰值/安全/方法或整程判据。D4/D5 退出码均 0；`py_compile`、`pyflakes`、既有 22 项回归、`check_all.sh` `[GATE OK]` 与执行前后新指纹 `b91cab5d…a84fb` 核对均通过。读数见 [LOG](progress/PROGRESS_2026-12.md#2026-12-20--双频-d4-短窗活性与-d5-归档预算)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 默认关闭双频旧路径整程复现

按负责人“验收通过，按照下一批建议开始工作”执行 [RESULT](RESULT.md) 顶部已批准的旧路径复现。新增本地编排/比对脚本 `scripts/probes/oldpath_fullroute_repro.py` 及 `run_`/`resume_oldpath_fullroute_repro_20261220.{sh,vbs}`，输出全部写入新的独立目录 `outputs/logs/review/oldpath_fullroute_repro_20261220/`；未改 `src/`、冻结权重/配置或历史参照，零训练更新、零云费用。preflight 核对受保护文档清单（`8792ee20…21a20ee9`，555 项）、配置/权重/参照文件哈希、预计划命令与历史 args 一致、`check_start_conditions.py` 三份配置均退出 0、运行时读回三份环境双频快策略关闭且 schema 无快键、配置差异仅预期键、进程/任务名/磁盘余量检查，逐项记录 §0.8.2 不适用依据；随后经 `schtasks` + VBS 以 WSL 长会话串行执行 11 条（`paired_reward_collector.py`，固定 60 km/h、`--eval-seed 0`、`--max-steps 45000`；H0 加 `--rule-only`）。每条完成即比对 `result`/`endpoint_m`/`route_end_m`/`smoke`/`args`、`intervals.json`、metadata 协议字段、轨迹 52 数组与审计 18 数组原始 zip 条目字节+CRC，并执行 H0 `env_final_ed` 零差与五条消融映射重建核对。执行中三件仅涉调度/比对器的事件（初次任务重复触发、续跑任务延时触发各在 `output_isolation` 退出未起采集；比对器两次异常分别致 H0 与 `H1_BC__chase_skip` 产物离线补比对）已修脚本、保留现场并记入 `logs/recovery_note.json`，未重跑任何一条；每次开跑前复核清单/冻结输入/源码树哈希。最终 11/11 退出 0、`all_verified`、`overall_pass=true`；墙钟 5848 s（97.5 min < 2 h），11 条逐值一致，含 H0 27394 步 `env_final_ed` 最大差 0 与 5 条消融映射与历史 validity 全等。收尾生成 `logs/final_report.json`、`logs/postrun_integrity.json`、`evidence_sha256.txt`（104 项，`4635e546…c66bf627`），复核源码树/参照/清单不变并确认无残留进程或任务。读数见 [LOG](progress/PROGRESS_2026-12.md#2026-12-20--默认关闭双频旧路径整程复现)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频配对实验 E1–E3 离线准备

按负责人批准的“E1–E3 已批准：进入配对实验准备（锁定配对实验及学习收益判据；核实专家数据、BC 初始化和留出验证方案；完成训练预算、启动条件及独立方法审查准备）；5–6 有效工时，零训练更新、零云费用，完成后一次交回”执行离线准备，未启动仿真 step、实际快 BC 拟合、训练更新、云调用或任务注册，未改 `src/`、冻结权重/归档或历史输入。修复并运行新增的本地只读准备脚本 `scripts/probes/chase_dual_rate_e1_e3_prep.py`（SHA-256 `996dc744fd7072a545e35e0596589d90c28b6e42bacad122af1c1abe7a6064ef`），证据统一写入新的独立目录 `outputs/logs/review/chase_dual_rate_e1_e3_prep_20261220/`，写入 E1 协议草案与 F/R 隔离配置、E2 专家数据/留出核对和分块表、E3 开窗清单/预算/调度草案/无结果字段的方法学设计输入及校验，以及命令、输入哈希与运行快照共 15 个文件。脚本用 `TrainFleetEnv.step` 禁用断言和离线读回记录零执行；运行前后按 `oldpath_fullroute_acceptance_20261220/protected_docs.sha256` 核对 555 项通过（基线 `4b032508…5ab59b15`），进程检查无冲突，相关既有 closer 任务保持 Disabled，无新任务。E1 完成 H1 基线克隆配置差异只许字段校验、F/R 运行时读回（`fast_policy=true`、F `supply=learned`、R `supply=rule`、零 env step）与预算/样本/判据草案（所有新阈值仍待 D1–D7 裁决，未把夹具默认值或草案当批准标准）；E2 用 H0 `eval/rule` 逐行实测 54,788 行/27,394 步、8 维观测、无 NaN、开关 18,024 行（32.90%）、目标缺失 3,150 行、顶端 374 行全在中列训练块、标签重建 0 失配，54 个连续 512 步时间块训练 43/留出 11（22,016 vs 5,378 步）且无重复/跨 split 重复，既有 H0/H1 BC 判定均 `pass=true`、`n_samples=82182`（3 个列车 agent ×27,394 步）且无快字段，登记 E2-G1..G5；E3 生成 8.0–11.0 h 两臂预算与资源边界、§0.8.2 G1 六问/G2/G3、R1–R8 演练缺口及方法学设计输入校验 `pass=true`（无结果类顶层键/禁用文本），并确认当前双臂编排缺失（E4 需求）、独立 `methodologist` 未建、closer 未为未来窗口注册。未发现需回改脚本产物的实质错误；阻塞仅为独立方法学家审查、E4 编排/演练与 owner 对待批判据的决策，均不属于本轮执行范围。当前可复验位置为证据目录 `logs/prep_run_meta.json`（`overall_prep_pass=true`）、`logs/input_hashes.json` 与 `e3_methodologist_input_check.json`；命令、读数与文件哈希见 [LOG](progress/PROGRESS_2026-12.md)，交回见 [RESULT](RESULT.md)。


## 2026-12-20 — 双频实验 E4 本地最小实现与离线合成验收

按 E4 交接范围只改现有训练/评估/本地调度与测试，新增 `src/trainer/dual_rate_e4.py`、`scripts/local/dual_rate_pair.py`（及 `.ps1`/`.vbs` 草稿包装）、`tests/test_dual_rate_e4.py`，修改 `reward_pilot.py`、`fast_chase_spec.py`、`fleet_spec.py`、`train_runner.py`。实现 F/R 隔离配置、串行无互等编排、BC 产物与 RNG/权重/切分留存、BC 双侧一致性检查在评估之前执行、评估同协议与请求到执行链审计、四固定点共同覆盖、审批/判据/产物缺失时拒绝进入更新阶段、重复触发与累计超时拒绝、中断恢复不覆写已验证产物、草稿判断与四类负向分类。验证全部使用假采集器、合成权重与临时目录，经真实调度入口执行；未运行真实训练、未调用 env.step、未做真实实验 BC 拟合、未注册任务、未用云资源、未做 git 提交，未做独立方法学审查。测试命令与退出码记录在 `outputs/logs/review/chase_dual_rate_e4_acceptance_20261220/`：E4 新测试 10 项通过（退出码 0），旧回归 158 项通过（退出码 0），`py_compile` 与 `pyflakes` 退出码 0，`bash scripts/check_all.sh` 为 `[GATE OK]`（退出码 0）；编辑白名单日志前后均通过 `protected_docs.sha256`（`c2928cef…84904f3`，555 项）核对。判断仅草稿，D1-D7 未决；已知缺口见同目录 `e4_summary.json`。


## 2026-12-20 — 双频配对 E4 返修与离线复验

按 RESULT 顶部三组要求完成本地返修：入口早拒与完整批准/判据校验；共享逐点评估证据复核（权重/时点/原始结果/轨迹/区间/摘要/协议/审计/安全/标记不可变）；只读准入重复拒绝不写 FAILED；STOP/累计时限派发前与子进程监管、进程组回收退出码；严格恢复参数匹配、ep20 缺评估只补核验缺项、不完整评估隔离保留；PS1 恢复模式与 VBS 退出码传递。用假采集器、合成权重、临时目录离线验收；E4 测试 18 项、旧回归 158 项、`rework_probe` 40/40、`py_compile`/`pyflakes` 与包装离线检查、`check_all.sh` 均退出 0。证据目录 `outputs/logs/review/chase_dual_rate_e4_rework_20261220/`，关键哈希见同目录 `source_hashes.txt`，汇总见 `e4_rework_summary.json`；编辑白名单日志前后 `protected_docs.sha256`（`0353c03a…c66e621`，555 项）核对通过。冻结候选清单 `readonly_freeze_candidate.json` 只读，未暂存提交；真实训练、任务注册、云资源、推送均未做。


## 2026-12-20 — 双频入口与对照证据返修（第二轮）

- 入口改为按实际 F/R 配置识别（不依赖可被覆盖的 `reward_pilot` 开关或仅目录名），在日志/环境/预热/课程解析前拒绝开关、臂、目录、阶段与恢复来源矛盾；合法空阶段/更新恢复仍到达共同检查。
- 首次评估标记前由共享校验核对冻结 10 步慢决策周期、63 步 7 次决策/尾段 3 步与分段奖励求和；新评估与恢复认领共用，五种单项/自洽错误均拒绝。
- 采集器保留控制时点 `obs_detail` 双精度数据；R 审计重建观测并用 `expert_label_from_detail` 重算开关/请求后再查解码，覆盖阈值、裁剪、合法安全否决及 D4 6000 事件重放与第 235 步尾列替换反例。
- 只读冻结候选补齐 4 个输入哈希依赖脚本与 2 个直接测试导入脚本，外部速度表仅列路径/哈希，间接导入与混改拆分核对通过；未暂存/提交/推送。
- 新证据目录 `outputs/logs/review/chase_dual_rate_e4_final_rework_20261220/`；E4 22 项分 3 组通过（13+6+3），旧回归 158 项通过，`round2_probe` 32/32，静态检查/门禁/受保护文档前后核对通过。


## 2026-12-20 · 双频冻结范围与 D1–D7 只读核对

- 读取更新后的 `docs/logs/RESULT.md` 顶部任务、`PROGRESS_2026-12.md` 末尾指纹和 E4 终验证据；按 AGENTS 要求复核 E1–E3 草案（`methodologist_design_draft.yaml` v2、`e1_protocol_draft.json`）、E1–E3 验收/预算/清单证据、终验 `group1.json` 与 `freeze_check.json`、E1–E3/H0/H1/性能归档及 14 混改文件源码。
- 用 `git diff -U0 83b2b53eb754cd7091a7b5fd9cd097f4b3bd6454 -- <14 files>` 完整列出 165 个 hunk，逐项按源码/调用/测试依赖给出 `include`/`exclude`/`unsplittable`；对 6 个不可拆 hunk 标出所需/排除的精确新行子段和排除后缺失依赖。
- 生成 `outputs/logs/review/dual_rate_freeze_scope_20261220/freeze_scope_report.json`、`hunk_scope.json`、`verify_report.py`、`review_checks.json`（19/19 通过）；静态核对 41 overlay 哈希、3 个外部输入哈希、E1–E3/H0/H1/性能源文件哈希、D1–D7 待批状态、串行预算与包装器时限。
- 运行 `python -X utf8 outputs/logs/review/dual_rate_freeze_scope_20261220/verify_report.py`（rc=0）、文档前后 `manifest_check.sh`（rc=0，`MANIFEST_OK`，555 项）、`bash scripts/check_all.sh`（rc=0，`[GATE OK]`）；日志与哈希见同目录。
- 未修改 `src/`、测试、`docs/PROJECT_PIPELINE.md`、决策/知识库或历史证据目录；未运行真实训练/仿真/BC 拟合/评估；未注册计划任务或使用云资源；未产生新判据或批准 D1–D7；未 git add/commit/push。


## 2026-12-20 · 双频本地冻结两次提交

- 开工核对独立验收指纹 `f25b40fe…0b53b`（555 项）通过；按 `adjusted_scope.json` 隔离重建 45 个 code 文件（14 个混改文件按 `hunk_scope.json` 的实质纳入段与 6 组混合段保留子段重建），与 adjusted_scope 逐文件哈希对齐；外部 5 项核对通过但不进 Git。
- 在隔离树运行 E4 专项 22/22、补充回归 3/3；规范化候选复验 22/22、3/3；动力学相关守卫 61 passed；提交前引用/产物守卫与 `py_compile` 均 rc=0。
- 提交 1 `d33c2826938b005196a7ce921d0f8da2c63d4f0b`（2 文件，+305/-47）经 pre-commit 门禁通过；提交 2 `8c4c1898a6df1fe35f436f81e027dbb9849edf17`（43 文件，+17953/-85）经 pre-commit 门禁通过；提交后逐 blob 规范化核对一致，工作区 45 项哈希前后未变，未覆盖排除段。
- 提交后从 commit `8c4c189` 隔离树复验 E4 22/22、补充 3/3、动力学 54 passed/7 skipped（隔离树缺 xlsx 数据）；收尾再核 `protected_docs.sha256` 与 `check_all.sh` 通过。
- 实验未启动，D1–D7 未批准/待建，未修改 `src/`（仅按授权提交已有范围）、未改计划/决策/知识库、未注册任务、未使用云资源、未推送；工作区余项与 8 个保留排除段/EOL 的文件见 RESULT 回执。


## 2026-12-21 · 首次 BC 夜间连续任务（进行中）

- 工作项 1–2 已完成并落盘；可恢复位置：候选补丁 5 文件（`scripts/local/dual_rate_pair.py/.ps1/.vbs`、`src/trainer/dual_rate_e4.py`、`tests/test_dual_rate_e4.py`），隔离证据在 `outputs/logs/review/dual_rate_bc_overnight_20261221_000710/`（`candidate.patch`、`isolated_pytest.log`、`isolated_actual_probe.json`、`isolated_space_probe.json`、`win_wrapper_validation.txt`）。
- 下一步：工作项 3 快 BC 留出集常数交叉熵/MSE 分析（用 `chase_dual_rate_e1_e3_acceptance_20261220/methodologist_design_draft.yaml`、`review.py`、E1–E3 prep CSV 与 H0 `eval/rule`）；随后工作项 4 的 11 条历史轨迹列距抵消/共同有效分析；最后收尾门禁与 RESULT 回执。未修改计划/决策/知识库/物理/配方/判据，未做 Git 写操作、真实仿真/采集/拟合/评估/训练/注册/云操作。


## 2026-12-21 · 首次 BC 夜间连续任务（工作项 3–4 完成）

- 工作项 3/4 已完成并落盘；可恢复位置：证据文件 `e3_holdout_constant_analysis.{json,log,csv}`、`e3_holdout_constant_groups.csv`、`e3_switch_blocks.csv`、`h4_offset_missing_analysis.{json,log}`、`h4_offset_missing_model_strata.csv`、`h4_comparison_table.csv` 均在 `outputs/logs/review/dual_rate_bc_overnight_20261221_000710/`；下一步仅收尾（隔离补充回归、门禁/指纹/暂存区核对、RESULT 回执与证据哈希清单）。未重跑/改写历史归档，未做训练/拟合/评估/云操作/Git 写操作。


## 2026-12-21 · 首次 BC 夜间连续任务收尾

- 四个工作项与 RESULT 顶部回执已完成；证据目录 `outputs/logs/review/dual_rate_bc_overnight_20261221_000710/`（含 `candidate.patch`、`commands.json`、`evidence_sha256.txt`、`repro/`）。收尾核对门禁 rc=0、保护文档 555 项 OK、暂存区 0、工作区相对 intake 仅新增 5 个目标文件行、HEAD/分支未变；未做 Git 写操作或真实实验；停止。


## 2026-12-21T02:46:14+08:00 · 首次 BC 入口退修与复验（完成）

- 三组修复及回归已连续完成并停止；可恢复位置/完整证据：`outputs/logs/review/dual_rate_bc_repair_20261221_020927/`（`repair_complete.patch`、`repair_incremental.patch`、`patch_build.txt`、`final_*`、`old_*`、`ps_probe_results.json`、`commands.json`、`evidence_sha256.txt` 67 项，清单 SHA-256 `643d03f977c547e4f0c18fa56022a5fee22a96c6c773396cf1def828b4af7c27`）；本轮回执追加于 RESULT 末尾。代码仅本地工作区未暂存/未提交，未做真实仿真/采集/拟合/评估/训练/注册/云操作或 Git 写操作；保留既有排除段。
- 收尾核对已完成；后续不再扩展工作或等待。只批拟合后的权重复用限制及仅报方案见 RESULT 回执。


## 2026-12-21T11:54:13+08:00 · 双频调度与周期评估兼容性（完成，可恢复位置）

- **工作项 1 完成**：共享派发绑定与四入口校验写入 `dual_rate_e4.py` / `dual_rate_pair.py` / `run_training.py` / `train_runner.py` / `reward_pilot.py` / `paired_reward_collector.py`；证据 `dual_rate_dispatch_20261221_110512/old_baseline_probe.out` 与 `final_dispatch_probe.out`、`final_dispatch_probe.receipt.json`。
- **工作项 2 完成**：运行期派生配置白名单、加载回执、checkpoint 身份前置核验与采集器派生 token；证据 `final_dispatch_probe.receipt.json`、`final_pytest.log`（47 passed）、`final_supplemental.log`（3 passed）、`final_oldentry.log`（32 passed）。
- **只读核查完成**：`readonly_analysis.json`（switch 损失/确定性区分、现存拟合产物缺件、新标签权重复用冲突与累计时间/证据缺口）；未实现交接、未改判据、未重做归档分析。
- **最终交接物**：`dispatch_complete.patch`（cf0995…1dfe09）、`dispatch_incremental.patch`（da49fa…12f1854）、`fixture.json`、`patch_build.txt`；同目录 `final_space_build.txt` 记录含空格隔离树 HEAD `1549bb18…495b0`、`dirty_frozen=0`；收尾门禁/指纹/暂存区见 `check_all_final.log`、`final_manifest_check.log`、`git_final_state.json`。连续任务已结束，不再扩展或等待。


## 2026-12-21T12:52:47+08:00 · 双频执行修复本地冻结（完成，本地提交一次）

- **冻结前/整理/验证/提交四步完成**：范围 9 文件；唯一允许整理仅 `dual_rate_e4.py::validate_anchor_authorization` 三行分行（AST 相同，>100 行 3→0）；最终补丁 `final_freeze_complete.patch` SHA `65edef70301b611d147c59dea6445cd65719cbb64e0c6e8ef5eb3492774da9e0`；隔离验证专项 47/补充 3/旧入口 32/边界探针 10 采集器入口全部通过。
- **本地提交**：`b0a04b66d64b0abb9cdfedd1fc251a968f200701`（父 `8c4c189…`，分支 `ckb-dev`，9 文件 blob 全符最终夹具，暂存区 0，仅 `reward_pilot.py` 保留排除段差异）；正常 pre-commit hook 门禁通过；未推送、未改写历史。
- **证据目录**：`outputs/logs/review/dual_rate_dispatch_freeze_20261221_124459/`；可恢复接续位置为收尾核对（`final_manifest_check.log`、`check_all_final.log`、`final_git_state.json`、`evidence_sha256.txt`）。冻结任务已完成，停止。


## 2026-12-21 · 首次 BC 的逐列动作与停点核查（完成，可恢复位置）

- 三项离线核查与收尾均完成，证据目录 `outputs/logs/review/dual_rate_bc_action_audit_20261221_150228/`：`item1_actions.json`、`item2_counts.json`、`item3_failures.json`、`item3_log_audit.json`、`holdout_input_manifest.json`、`required_inputs.json`、`repro/`（含 `recompute_readonly.sh`、`recompute_verified_f_readonly.py`、`required_inputs.sha256`）、`recompute_verify_20261221/`、`recompute_verified_f_smoke/`、`commands.json`、`evidence_sha256.txt`。
- 合成 F 夹具固定 `torch.manual_seed(20261221)`，正式重载/逐列单行/人工边界样本与 D4 解码核对通过；H0 时间切分边界 22016..27393 与 E2 分表一致，合成 F 在 H0 留出全关（零分母标 `unverified`），D4 历史 learned 留出单列另报；失败三例与中断恢复对照、H0/H1 日志采集/拟合耗时与峰值内存缺项及外部记录方法已记录。
- 仅追加文档，未改源码、配置、测试、计划、决策、归档，未暂存/提交/推送，未做真实步进、采集、拟合、评估、训练、任务注册或云操作。收尾门禁/指纹/暂存区核对见证据目录 `check_all_final.log`、`final_manifest_check.log`、`git_final_state.json`。


## 2026-12-21 · 双臂 BC 权重交接与自身留出复算（完成，可恢复位置）

- 跨标签 BC 交接实现（4 文件候选补丁 `outputs/logs/review/dual_rate_bc_transfer_20261221_155418/candidate.patch`，SHA-256 `7b1f0fc714fdd063b6fc00d848e40dfb374d7c59a0a5fca970658cc34fdbf169`）及计时/拒绝/恢复验证完成；真实预检隔离探针 rc=0，专项 58 passed、补充 3 passed、旧入口 32 passed、边界探针 rc=0，PS1 解析 rc=0。
- F 自身留出集一次性只读复算片段在证据目录 `repro/recompute_f_own_holdout.py`，仅读已核验 pair 根 F 自身 labels/split/checkpoint；合成源/目标同状态哈希/同输入逐行输出一致，覆盖拒绝/缺失/篡改反例；未使用历史 H0。
- 证据目录含 `delivery.json`、`probe_summary.json`、`own_holdout_source/target.json`、`applied_tree_files.sha256`、测试与探针日志；仅追加文档，未提交/推送，未做真实步进、采集、拟合、评估、训练、任务注册或云操作；收尾核对见 `check_all_final.log`、`final_manifest_check.log`、`git_final_state.json`、`evidence_sha256.txt`。


## 2026-12-21 · 双臂 BC 交接计时与恢复检查（完成，恢复位置）

- 起点 `b0a04b6` / `ckb-dev` / 暂存 0；工作区仅 4 个允许文件产生本次修复（其余历史差异未纳入），保护指纹开工 `b279cf77…c142` 通过。
- 旧候选复现已留证：`outputs/logs/review/dual_rate_bc_recovery_20261221_224404/old_failures.json`（真实预检/合成权重/协调器入口，五类来源完整性与三类恢复反例均被旧代码放行）及 `old_windows_check.json`（正常停点过上限 rc=4+STOP、冲突/残缺停点伪装完成）。
- 修复实现仅 4 文件：`src/trainer/dual_rate_e4.py`（来源 gate/elapsed/历史校验、目标回执独立副本与计时、单调水位、阶段停点唯一校验）、`scripts/local/dual_rate_pair.py`（恢复预检先校验停点/回执/计时水位，拒绝前零写入）、`scripts/local/dual_rate_pair.ps1`（`Get-StopState` 与 `-Mode check` 分支）、`tests/test_dual_rate_e4.py`（新增 17 项历史反例/评估入口测试；一处旧恢复夹具时钟从 `+60s` 改为 `+10s` 以符合新的真实时钟单调水位口径）。
- 收尾验证：`repro/final_validation.sh` 隔离树 rc=0（专项 75、补充 3、旧入口 32、boundary rc=0），`repro/run_probe_iso.sh fixed candidate.patch fixed recovery_acceptance.json` rc=0，Windows `repro/windows_check_probe.py` 结果 `windows_check_fixed.json`，`repro/validate_ps1.ps1` 输出 `PS1_PARSE_OK`。
- 证据目录 `outputs/logs/review/dual_rate_bc_recovery_20261221_224404/`：`candidate.patch`（SHA `56f20130…a876cb0d`）、`recovery_delta.patch`（SHA `bed141d1…c060e9`）、`applied_tree_files.sha256`、`final_tree_build.txt`、`old_failures.json`、`recovery_acceptance.json`、`old_windows_check.json`、`windows_check_fixed.json`、`first_bc_fit_checklist.json`、`boundary_summary.json`、`final_*`/`boundary_*`/`compile_*` 日志、`repro/`、收尾 `final_manifest_check.log`/`check_all_final.log`/`git_final_state.json`/`commands.json`/`evidence_sha256.txt`。
- 未提交/暂存/推送；未做真实步进、采集、拟合、评估、训练、任务注册/启动、云操作；未改计划、编号与其他文档。停止。


## 2026-12-22 · 运行中倒扣时间修复、统一时钟反例与首次仅拟合清单（完成，恢复位置）

- 起点 `b0a04b6` / `ckb-dev` / 暂存 0；工作区仅 4 个允许文件变化。证据目录 `outputs/logs/review/dual_rate_bc_clock_20261222_000631/`；完整候选 `candidate.patch`（SHA-256 `aa80313c…38d5c`），相对本轮起点 `56f20130…cb0d` 的修复差异 `clock_delta.patch`（SHA-256 `0a0af6f1…c6a0`，仅 `dual_rate_e4.py` 与 `tests/test_dual_rate_e4.py`）。
- 修复：`check_cumulative_timeout` 先复用 `validate_elapsed_continuity` 再写回（首次建账/已有记录回退拒绝且不改小原值/达限写 `STOP`），`validate_launch_credentials` 默认墙钟入口与 `supervise_process` 派生前/轮询统一水位校验，回退回收进程组；不动授权、等待口径或源扣账终点。
- 测试：`tests/test_dual_rate_e4.py` 新增 `_unified_clock` 统一协调器/评估入口/采集器替身时钟并恢复 `+60s` 暂停，专项 80 passed；`old/fixed_clock_probe.json` 覆盖 fit 120→10、正常 180、目标 120→10 F 后 R 前停止、暂停 60 只补 R 不重导；`recovery_acceptance.json` 九个原反例仍拒绝、正常交接 14 件独立源不变；`boundary_summary.json` 10 采集器入口/2 恢复。
- 清单：`first_bc_fit_checklist.json` 修订版（保留原件）；真实 `prepare` rc=0，233 项 inputs 逐项原始字节一致，速度表 `429b249d…9134` 与冻结记录一致，版本来源/两臂三目录/配方/ D2 差异/分阶段待决与资源边界、回归专用夹具区分及既有 F 自留出复算片段指针均写入；`checklist_inputs_audit.json` 保存逐项审计。
- 收尾：`py_compile` rc=0；专项 80/补充 3/旧入口 32/boundary rc=0；Windows `windows_check_fixed.json` 与 `PS1_PARSE_OK`；保护清单固定 `5dd9deba…81446` 通过、`bash scripts/check_all.sh` `[GATE OK]`、暂存 0、HEAD/分支未变；`git_final_state.json`、`commands.json`、`final_manifest_check.log`、`check_all_final.log`、`evidence_sha256.txt`。未提交/推送，无真实拟合/评估/训练/云/任务注册；停止。


## 2026-12-22 · 首次 BC 动作证据与判读边界（完成，恢复位置）

- 起点 `b0a04b6` / `ckb-dev` / 暂存 0；未改源码/测试/配置/阈值。证据目录 `outputs/logs/review/dual_rate_bc_interpretation_20261222_033218/`；三个一次性只读脚本 `repro/task1_fit_interpretation.py`、`repro/task2_d4_event_links.py`、`repro/task3_design_vs_judgment.py` 及 `repro/build_input_manifest.py` 均 rc=0；结果 `task1_fit_interpretation.json`、`task2_d4_event_links.json`、`task3_design_vs_judgment.json`、`input_manifest.json`。
- 任务 1：保留已验收 F 自身留出复算边界（中尾各 512 行、混淆 272/0/0/240 与 248/0/0/264、缺失 0、闭合 true；合成自标注非真实拟合）；说明全关但 loss gate 可过、on 但无抬升、无开启标签 gate 拒、方差退化可过但不可报优于常数、无端点 gate 过但标 untested；区分 F 单臂失败与双臂已核验现场。
- 任务 2：12,000 条 D4 事件（3000 原始步×2 列×2 臂）解码 max abs diff=0、全闭合；rule lift 3155（lift 无牵引 1533、未 lift 有牵引 313），learned lift 4097（2721/150），并计安全修正/AB veto、最终请求与实际牵引/制动力；记录原始步/时点/单位；learned provider/权重 metadata 与有限输出检查同逐事件网络复算的边界分开。
- 任务 3：核对设计、`dual_rate_e4.py` 与 `judge_window_multiset.py`；最小算例覆盖 5% 浮点边界、非正分母、缺测、安全失败、逐对与整体相反、共同覆盖为空、绝对门未定（classification 为空需人工复核）、R peak=0 的 ZeroDivisionError；`classify` 不因 coverage 不可用改变分类；列分阶段证据缺口。
- 收尾：`freeze_scope_check.json` 四文件 LF 与独立 freeze_scope 一致；保护清单固定 `55d80d9b…5252` 通过、`bash scripts/check_all.sh` `[GATE OK]`、暂存 0、HEAD/分支未变；`commands.json`、`git_final_state.json`、`final_manifest_check.log`、`check_all_final.log`、`evidence_sha256.txt`。仅追加三份文档；未暂存/提交/推送，无真实步进/采集/拟合/评估/训练/云/任务；停止。

## 2026-12-22 · 首次拟合开窗条件、独立方法审查资格与分阶段缺口（完成，恢复位置）

- 起点 `b0a04b6` / `ckb-dev` / 暂存 0；只读，未改源码/测试/配置/阈值、未建审批/标签/工具、未跑仿真/拟合/评估/训练/任务/云。证据目录 `outputs/logs/review/dual_rate_bc_readiness_20261222_040938/`；一次性只读片段 `repro/collect_readonly_metrics.py`、`repro/build_input_manifest.py`、`repro/freeze_scope_check.py`、`repro/intake_check.sh` 及 `repro/final_checks.sh`；产物 `inventory_metrics.json`、`input_manifest.json`（58项）、`task1_stage_readiness.json`、`task2_reviewer_qualification.json`、`task3_first_fit_one_page.json`、`freeze_scope_check.json`、`intake_check.log`、`windows_tasks_check.json`。
- 任务 1：分清仅拟合（代码 `stop_after=fit`，需owner批准但不需要criteria；强制慢judge/F草案gate/RNG/双臂一致；§0.8.2与D7适用性无明文豁免→待裁决；D2未批、干净部署/批准/任务/资源记录缺失）、复用权重整程评估（handoff仅`bc_eval`、D4 cap/到达待定、无真实双频整程）、正式更新（Stage3更新门前才读取并强制approved criteria四项绝对门，D1–D7/§0.8.2均未闭合）。D4短窗仅活性/provider链；默认关闭11条旧路径整程只证旧路径回归，不证双频整程/拟合/更新。
- 任务 2：按§10.5库存三角色历史记录。未找到C11–C13/ADR-108预写指标校准；`paper-reviewer` r4/r5各39条有报告但无token/费用/人工时间与校准真值召回；`archive-verifier` ADR-108无原报告、ABC 4行2 MATCH 2 UNTRACEABLE(50%)、registry时长/cost有；`claim-adversary` ADR-108原报告缺、ABC 5条3确认+1部分+1误报(20%)；`methodologist`未建。结论：校准不通过/不可判，正式训练窗阻塞。
- 任务 3：压成一页固定配方、拟合前必决定项、首轮可实测、失败即停、边界阶段表与最短顺序；共同覆盖为空/5%临界仅影响正式更新判读，上游安全拒绝影响整程与各更新点评估，均核对原始轨迹/result字段，不重跑反例。D1/D3/D6/覆盖口径/D5可在更新前解决；D2拟合前，D4整程前；D7仅拟合适用待裁决但正式更新前必办。
- 收尾：`freeze_scope_check.json` all_match=true；保护清单固定 `79aa4bf…23c7`、`MANIFEST_FINAL_OK`、`bash scripts/check_all.sh` `[GATE OK]`；HEAD/分支未变、暂存0、WSL活动进程NONE、Windows仅旧Disabled任务。证据 `commands.json`/`git_final_state.json`/`final_manifest_check.log`/`check_all_final.log`/`evidence_sha256.txt`。仅追加三份文档；停止。

## 2026-12-22 · 双频方法与正式对照公平性核查（完成，恢复位置）

- 起点 `b0a04b6` / `ckb-dev` / 暂存 0；只读，未改源码/测试/配置/判据/计划/既有归档，未建文档/编号/审批/标签，未跑仿真/训练/评估/多Agent/外部服务/任务/云，无 git 写操作。证据目录 `outputs/logs/review/dual_rate_comparability_20261222_104544/`；一次性只读脚本 `repro/build_evidence.py`、`repro/freeze_scope_check.py`、`repro/intake_check.sh`、`repro/final_checks.sh`；产物 `task1_standard_mappo_vs_dual.json`、`task2_mpc_interface.json`、`task3_calibration_prescoring.json`、`calibration_source_check.json`、`input_manifest.json`（69项）、`freeze_scope_check.json`、`intake_check.log`、`windows_tasks_check.json`。
- 任务 1：列出 Standard MAPPO 差异表；确认当前 F/R 用 `critic: per_agent`、continuous AB、双频 F learned/R rule fast；连续/离散 AB 不是命名差异；F 有独立 fast local value/optimizer/GAE；改慢 critic 联动 value 输出/GAE/advantage normalization/value loss/ValueNorm；完整 BC checkpoint 因 value 形状不能逐位同。以 R 为母版只改 critic 可作为固定规则快供给下的最小候选但不能冒充 F 的单因素；F 保留快通道不是标准单频 MAPPO，删快通道则多因素。ADR-122/133 的 AB 口径、快通道、BC初始化定义及 MPC 安全层旧句需 owner 重定。
- 任务 2：列出主链当前状态/已知线路/禁止未来量，领航/中/尾逐列指令单位/方向/时间戳/1s ZOH/限幅及安全 veto 链；重点指出 0.1s v_bound_min 与1s MPC不同频、复用规则/get_action_decomposed 会被规则替代、direct路径双层门控/绕过env安全层两种风险；建议最小入口为 `TrainFleetEnv._step_decomposed_fleet` 入口1s缓存、绕规则与快追距、仍走 `tr.step` 安全链，需owner先定安全层与快通道口径；给出失败/回退记录、对拍例和共同评估字段。旧Tube/NMPC未作来源/数字。
- 任务 3：仅库存C11–C13或ADR-108。C11–C13字面3项<5分母，C11需src不可由archive-verifier读、paper/claim无raw；C12/C13原始数值可核但推断需契约/中性包；C14/C15扩充仍有代码/比较缺口。ADR-108五项中A1/A3 raw可见、A2/A5需docs/rules价格规格/提案假设且无price-card entry、A4为缺失证据；run.log两段训练记录/行号漂移需冻结。结论现有材料不能形成三角色有效盲分母；未运行校准/未建包/未改角色；给计分样例与停点，成本/人工上限留空；建议ADR-108 Q1+中性材料/上限或扩C11–C15并解可见性。
- 收尾：`freeze_scope_check.json` all_match=true；保护清单固定 `dd426c42…7db8`/`MANIFEST_FINAL_OK`、`bash scripts/check_all.sh` `[GATE OK]`；HEAD/分支未变、暂存0、WSL活动进程NONE、Windows仅旧Disabled任务；`commands.json`/`git_final_state.json`/`final_manifest_check.log`/`check_all_final.log`/`evidence_sha256.txt`。仅追加三份文档；停止。

## 2026-12-22 · 首次双频拟合资源记录与已评估权重进入更新（完成，恢复位置）

- 起点 `b0a04b6` / `ckb-dev` / 暂存 0；只读，未改源码/测试/配置/判据/计划/队友文件/既有归档，未建项目工具/审批/标签/任务，未跑仿真/拟合/评估/训练/多Agent/外部服务/云，无 git 写操作。证据目录 `outputs/logs/review/dual_rate_fit_reuse_20261222_112701/`；证据脚本 `repro/intake_check.sh`、`repro/build_evidence.py`、`repro/freeze_scope_check.py`、`repro/final_checks.sh`、`repro/run_gate.sh`、`repro/final_git_state.py`、`repro/build_evidence_hash.py`；产物 `task1_fit_resource_timing.json`、`task2_weight_eval_reuse.json`、`archive_timing.json`、`input_manifest.json`、`freeze_scope_check.json`、`intake_check.log`、`windows_tasks_check.json`。非四文件按 b0a04b6 Git 行号，input_manifest 记录工作区字节差异。
- 任务 1：明确总控→fit 子进程（单进程内慢/快拟合，F/R 串行）与标记/退出码/预算规则；用旧 H0/H1 示范采集/拟合/退出/续跑关联，指出 heartbeat.elapsed 7307/7928.6 只是续跑段、并发无内存字段、不能替代 anchor/外部记录；给出不改候选的外部 /proc VmHWM 单进程峰值与同时 RSS/PSS 采样步骤、失败/暂停/恢复/超限计法、无法拆快慢只报整臂及漏采风险。
- 任务 2：逐项核 F/R 原始权重/标签/judge/RNG、eval 记录/markers、版本/来源、计时凭证与运行记录复用；handoff 只复制 14 件 fit 文件不复制 eval；bc_eval 无逐臂墙钟/退出码/内存；同 tag full 审批从头存在时可用 bc_warmstart.pt --resume-weights-only 复用原权重（网络权重原样，optimizer/ValueNorm/RNG/training_step 重置）且旧 eval 经 marker 校验采纳、anchor 不复位；但 fit-only→handoff bc_eval 后请求 update/full 被 `validate_stage_authorization` 的 handoff 仅 bc_eval 规则在最早授权入口拒绝，且无新 tag 导入入口；需 owner/ADR 选择同 tag full 路径或另批合规衔接，本轮不改代码/不新开入口。失败例与防重拟/防重评/防扩权/防预算重置建议见 JSON。
- 收尾：`freeze_scope_check.json` all_match=true、HEAD/分支未变、暂存0；`bash scripts/check_all.sh` `[GATE OK]` rc=0；Windows仅旧Disabled、WSL无相关活动进程。**保护清单异常**：开工初检 e10cdc…0b8cd5 的 557 项通过；11:37:41 外部进程修改 docs/PROJECT_PIPELINE.md、CLAIM_LEDGER.yaml、README.md 并重组 docs/reports 文件后，交回按同一清单比对出现差异（diff 见 `intake_check.log`/`final_manifest_check.log`），本轮未改受保护文件、不重建清单，待验收确认；`evidence_sha256.txt` 由脚本生成并复核。未覆盖/不可判同上；停止。

## 2026-12-22 · 首次拟合前资源采样短演练（完成，恢复位置）

- 起点 `5ebde7a` / `ckb-dev` / 暂存 0；初始清单 `ba76136…0ea7c` 通过、四文件与独立 `freeze_scope.json` LF 全符；初检 `intake_check.log/.exit` 和终检分开保存。只读项目，仅用 WSL `/tmp/dual_rate_sampling_drill_20261222_123633_final3` 下普通 Python 父子进程合成演练；未启动真实实验/项目入口/任务/云，无 git 写操作。
- 证据目录 `outputs/logs/review/dual_rate_fit_sampling_20261222_123633/`；一次性复现脚本 `repro/drill.py`、`repro/analyze_drill.py`，汇总 `drill_report.json`/`drill_summary.json`，原始记录 `raw/`（最终 55 文件）和 `raw_attempt1/`（首次采到短进程的对照），最终总合成 13.894 s（<120 s；首轮 14.109 s，累计仍 <2 min）。结果：正常 F/R 采样 VmHWM 与自记峰值差 0、同轮树 RSS/PSS 峰值分列（45.625/35.287 MiB），短进程 0.209 s 漏采标 null/UNKNOWN；恢复场景 `started` 旧 PID 717、lock 新身份 719/starttime 138500、anchor 单值、暂停 2.001 s/5 空样本、两段退出 0；非零退出(3/7)和缺退出记录均判 NOT_SUCCESS。未建立长期工具；真实开窗路径替换与采样误差见 `drill_report.json`；停止。

## 2026-12-22 · 首次拟合 Windows 启动与退出回执最小修正（完成，恢复位置）

- 起点 `5ebde7a` / `ckb-dev` / 暂存 0；初检保护清单 `a085a420…5b4b`（558 项）与四文件独立 `freeze_scope.json` 全符；主工作区只读，仅在含空格路径的 Windows 临时副本 `/mnt/c/Users/chano/AppData/Local/Temp/dual rate fit launch work 20261222_132310/repo` 改 `scripts/local/dual_rate_pair.ps1` 与 `tests/test_dual_rate_e4.py`；未注册/启动真实任务或实验，无 git 写操作。
- 证据目录 `outputs/logs/review/dual_rate_fit_launch_20261222_132310/`；补丁 `candidate_launch_fix.patch` SHA-256 `f8073f1a97810f456070101b44982216d98b0b483a1737e2aa45b4513efef63a`；`before_after_summary.json`、`patch_apply_check.txt`、`raw_stub/stub_acceptance.json` 与 `raw_stub/artifacts/`、`temp_targeted_pytest.log`（`6 passed, 77 deselected in 52.61s`, exit 0）、`windows_tasks_check.json`、`ps1_parse_check.txt`、`intake_check.log/.exit`。ps1 修改：任务动作经 `hidden_task.vbs` 外层立即返回，内层 PowerShell `-Mode launch` 同步调原 VBS、写按 tag/mode/stop/attempt 的回执并保留真实 rc；start/resume 输出 AttemptId；新增 verify 严格拒缺失/旧/不匹配并保留非零 rc。测试保留原 VBS 同步断言，新增 Windows 任务动作 stub 与 temp VBS 实测：12 动作矩阵四停点全保留、外层 0.555s 先返回内层存活、rc0/7、缺失/旧回执/重复触发/重复 attempt 均拒成功。替身不证明真实任务存活或独立收尾就绪。停止。


## 2026-12-22 · 启动回执返修完成（交接隔离、原子占用、派发绑定；交回即停）

- 范围与版本：`ckb-dev` / HEAD `5ebde7a` / 暂存 0；初检保护清单 `54649e5…9314`（558 项）与四文件 `freeze_scope.json` LF 摘要全部匹配，`intake_check.log` exit=0，无活动双频进程；只改临时副本 `scripts/local/dual_rate_pair.ps1`、`tests/test_dual_rate_e4.py`，旧临时副本与主工作区四文件未动。
- 实现：状态根移到标签及两臂之外 `outputs/checkpoints/formation_10kt_1plus108/.dual_rate_launch_state/<deployment_key>/<tag>/`，派发授权 `dispatches/<attempt>.json`、尝试占用 `attempts/<attempt>/claim.json`、临时/回执同目录、标签 active lock；`CreateNew` 原子占用同一尝试与标签重叠，成功后写完整回执并释放 lock，中断无回执保留 lock/claim。`start/resume` 写带版本/批准摘要/模式/停点/到期时间的派发授权；仅 `register` 不写授权；`launch` 先核授权、当前 HEAD/metadata/批准/干净路径、模式/停点/恢复锚点/墙钟上限且拒绝过期后才占用并启动同步 VBS；`verify` 严格校验完整字段集、身份、版本/批准/授权摘要对应、时间顺序、成功码与字段冲突，保留 0/非零退出码并明确 `EXPERIMENT_COMPLETE=false`。
- 证据：`outputs/logs/review/dual_rate_fit_launch_repair_20261222_162705/`；补丁 `candidate_launch_repair.patch` SHA `6852f8ec…30b2`，干净副本 apply-check/hash 匹配（`patch_apply_check.txt`、`patch_apply_full_check.txt`）；pytest 14 passed/76 deselected 390.52s；Windows 替身 `raw_stub/stub_acceptance.json` `all_pass=true`（含动作矩阵 12、正常/非零、并发 rc0/7、中断占用、授权负例、verify 畸形回执、交接预检前中后与合成假采集器流程）；保护清单终检 `MANIFEST_FINAL_OK`、`[GATE OK]`、暂存 0、主工作区四文件仍为冻结候选。
- 边界：替身命令使用临时 VBS/任务 cmdlet 桩，未注册/启动真实任务、真实 WSL 会话或实验，不能证明真实任务存活或独立收尾；未跑无关全量测试；交回即停。

## 2026-12-22 · 恢复路径跨系统修复完成（WSL 原始锚点可恢复；冻结候选交回）

- 范围与起点：`ckb-dev` / HEAD `5ebde7a` / 暂存 0；初检保护清单 `2d90db6…3024`（558 项）内容比对通过、`freeze_scope_check.json` all_match=true、四文件冻结候选、无活动双频进程。全新含空格临时副本 `/mnt/c/Users/chano/AppData/Local/Temp/dual rate resume path work 20261222_192013/repo` 从 Git 基点叠加四文件，只应用上一轮 `candidate_launch_repair.patch` 后修复；只改 `scripts/local/dual_rate_pair.ps1` 与 `tests/test_dual_rate_e4.py`，不改锚点、Python 授权/时钟/交接检查，不改 VBS/隐藏启动/训练入口。
- 修复：新增 Windows/WSL 规范目录比较辅助。Windows 原生锚点用存在目录 + `Resolve-Path` 规范化后忽略大小写比较；POSIX/WSL 锚点用默认 `wsl.exe -e wslpath -u <project>` 转 WSL 路径，再分别对部署路径与锚点路径执行 `wsl.exe -e realpath -e -- <path>` 规范化后精确比较；wsl 自身 stderr 提示通过局部 `ErrorActionPreference=Continue` 处理而不影响失败拒绝，转换失败、空输出、非绝对路径、目录不存在与真正异目录均返回 `deployment_root_mismatch`。Windows 原生路径对照保留。
- 先红后绿与分组：修复前用 WSL 候选 Python 函数在含空格临时夹具生成原始锚点并跑 `resume -> launch -> verify`，`pytest_red_wsl_anchor` 37 秒、exit 1，精确失败于 `deployment_root_mismatch`；修复后按功能分 9 组同机串行（均 exit 0、每组 <5 分钟）：`group1_wrapper_matrix` 4 项 41s、`group2_launch_receipts` 3 项 70s、`group3a_handoff_regression` 2 项 127s、`group3b_ps1_handoff` 1 项 190s、`group4_concurrency` 2 项 54s、`group5_interrupt_verify` 2 项 56s、`group6_launch_auth` 1 项 40s、`group7_wsl_fit_resume` 1 项 51s、`group8_wsl_handoff_bc_eval` 1 项 98s；每组选择、日志、退出码与时长在 `test_groups.json` 与 `pytest_*.log/.exit/.duration_s`。
- 原始验收：`repro/run_resume_path_acceptance.sh` rc=0、`raw_resume_path/resume_path_acceptance.json` `all_pass=true`：8 例（fit WSL 同目录正例、Windows 原生对照、同名真实异目录、缺失路径、过期派发、过期启动、跨标签 bc_eval 正例、跨标签有效时限过期）；正例启动一次并 `verify` 0，负例不启动替身且每例锚点前后 SHA 一致；bc_eval 正例锚点保留 source_elapsed 3600s、wait 600s、cumulative 5400s、stage cap 7200s、effective cap 1200s；有效时限过期用例在 stage cap 内仍因 effective cap 1200s 被拒并在派发阶段退出 4。
- 冻结候选：`candidate_resume_path_fix.patch`（相对原四文件候选，统一 LF、无尾部空行，SHA-256 `08d7b97375361db3b9f4cf27bc47906eaeac0c013d6804c3654bcebaae133cd2`，100496 字节）；改后 ps1 `3d18ad98…898b`、tests `2fe5f726…eaf` LF 摘要；最小干净候选与完整 Git 基点+四文件干净副本 `git apply --check --whitespace=error` rc=0，应用后四文件摘要逐项匹配。`ps1_parse_check.txt` `PS1_PARSE_OK`。终检保护清单 `MANIFEST_FINAL_OK`、`[GATE OK]`、暂存 0、主工作区四文件仍为冻结候选。
- 边界：任务 cmdlet 与 VBS 为替身，未注册/启动真实任务、未运行真实实验或训练入口，未跑无关全量测试；替身不证明真实任务存活/会话持久/独立收尾。冻结候选交回即停。


## 2026-12-22 · 离线长单批次断点：优先完成首次拟合阻断项（进行中）

- 批次目录：`outputs/logs/review/dual_rate_offline_batch_20261222_210913/`（唯一批次，不另开）。已完成：原保护清单 `c768b889…d2b` 与独立候选/树/四文件/速度表初检（`outputs/initial_checks.json`、`inputs.sha256`、`outputs/setup.out`）；历史归档 11+10 位置清点与重复轨迹识别（`outputs/historical_inventory.json/.csv`，`outputs/10a.out`，11 归档位置 + 10 消融位置，5 对 H1 原版与消融原版重复轨迹；eligibility 脚本字段映射已修正、待复跑确认）；按新优先级已完成 `fit_blockers.json`（SHA-256 `930a21106e3118d9e80f38993fd11c4708821b02c402d02cf79323cf3eae938b`），列出 7 项拟合前阻断/待裁决（G3 新机制探针或冻结评估、D2 固定配方与快 BC 判据、仅拟合快评适用性、ADR-070 塌缩保护适用性、独立方法审查适用性、独立收尾 closer 注册读回、干净提交部署/真实 prepare/owner fit-only 批准），并复用现有 D4/解释/留出/资源演练证据；`outputs/fit_priority_manifest_check.log` 核新保护清单 `a804d465…f3a`（558 项）`MANIFEST_FIT_PRIORITY_OK`、暂存 0、HEAD `5ebde7a`。本轮未运行真实准备/拟合/评估/任务，仅离线。
- 下一步：先按 `fit_blockers.json` 向验收方交回阻断结论（不自行放行）；继续本批其他离线独立项（历史指标/覆盖/时间线、专家数据、短窗事件与合成递推、失败与判读反例、开窗依据文献）、每组补 PROCESS/LOG、最终一次交包。当前仅维护 `RESULT.md`/`PROCESS.md`/`PROGRESS_2026-12.md`，不改计划/决策/编号/AGENTS.md。


## 2026-12-22 · 离线长单批次：历史、专家数据、短窗、合成、故障、反例、开窗与独立复算（离线完成，恢复位置）

- 批次目录：`outputs/logs/review/dual_rate_offline_batch_20261222_210913/`（唯一批次目录，旧输出与初始 `inputs.sha256` 保留为 `inputs_initial.sha256`）。本轮仅追加三份文档、只在批次目录写产物；未运行真实 prepare、环境步、真实拟合/评估/训练/PPO 更新/扩种/云/外部服务/任务注册/提交/推送。环境 WSL2 `traffic_rl` Python 3.10.20 / numpy 2.2.5 / torch 2.5.1+cu121；同机串行。
- 已完成组（命令均为 `wsl.exe -e bash -lc '/home/chano/miniconda3/envs/traffic_rl/bin/python -B -X utf8 <repro脚本> > <outputs输出> 2> <outputs错误>; echo $? > <outputs退出码>'`，最终退出码均 0；原始日志在组内 `outputs/`）：
  1. 历史归档/指标/覆盖/时间线：`repro/10a_inventory_and_duplicates.py`（71.66s）+ `repro/10b_metrics_coverage_views.py`（453.44s）-> `outputs/historical_inventory.json/.csv`、`outputs/historical_metrics_views.json`。11 归档 + 10 消融，21 项全 eligible，三件套齐；5 对重复轨迹（H1 BC/四点与原版消融）去重后 16 条独立轨迹。21 项指标复算对照 result.json 最大差 9.66e-13；17 组对比/34 pair cell；实例 direction_flip=4、overall_better_single_pair_worse=3、zero_common=0；`missing_increase` 22 项实为 B_valid>A_valid（命名有误导，已在 `outputs/independent_recompute.json` 记 caveat，不按“缺失增加”引用）。
  2. 专家数据：`repro/20_expert_data.py`（19.47s）-> `outputs/expert_data_analysis.json`。H0 规则重建 54,788 行（train 44,032 + holdout 10,756；54 个 512 步块、末块 258 步；27394 步）；obs/b/x SHA-256 与已接受 E2 完全一致，标签失配 0；可见输入碰撞全为 0，不同请求同解码 0；留出无触顶标（0），loss/takeover 常数基线及已接受全关损失反例复用；仅 H0 规则为 F 类数据，H1/消融只作覆盖对照。
  3. 短窗事件链：`repro/30_events_segments.py`（2.07s）-> `outputs/short_window_event_segments.json`。复用 D4 归档 3000 步/臂、零更新；按列拆开关、抬升、牵引请求、实际出力、安全修正/AB veto、无出力段；段长与逐行计数闭合全部 true（rule 中/尾 switch_on 1314/1841，learned 2226/2159）；两臂分叉后不作同状态因果比较。
  4. 合成时钟/信用分配/快动作：`repro/31_synthetic_clock_and_fast.py`（6.02s）-> `outputs/synthetic_clock_credit_fast_action.json`。六项 GAE/掩码/done/拼接案例与独立手算最大差均 0；极端端点夹具 b=[0,1]、x=[0,1]、v 限幅、有限 log_prob/entropy 通过；全局 torch/numpy RNG 与权重前后不变；Gauss-Hermite 熵与稠密数值积分差记录约 4e-3 nats（不藏）。
  5. 拟合停止与残缺故障注入：`repro/40_failure_injection.py`（61.7s）-> `outputs/failure_injection.json`。临时合成目录+已有测试夹具运行时版本 stub+fake worker 覆盖 9 例：F 写权重前失败不派 R；权重写后核验缺件报错且保留权重；F 完成后 R 中断恢复只派 R、F 文件哈希不变；慢数据/权重/pair 不一致写 FAILED 且不写 pair/stop；留出切分错位精确拒绝（`fast labels split holdout_counts.steps mismatch`）；缺标记但双臂产物完整时零 worker 重新核验采纳、缺件则 partial 拒绝；双臂完整写 pair/STOPPED_AFTER_fit 且无 eval/update。所有合成临时目录已删除，未创建真实标签/批准/任务。
  6. 遗漏检查：`repro/45_coverage_audit.py`（<1s）-> `outputs/test_coverage_audit.json`。候选测试静态 AST 清点 98 个测试函数（`test_dual_rate_e4.py` 72 + `test_fast_chase_dual_rate.py` 26），映射关键分支与批内定向离线检查；静态审查后无未覆盖项。因候选测试含环境 step/合成 PPO 更新，本批不执行 pytest，仅执行自编纯函数/合成夹具脚本。
  7. 比较判读反例集：`repro/50_counterexamples.py`（43.8s）-> `outputs/comparison_counterexamples.json`。覆盖单对零共同覆盖、部分重叠方向反转、仅长尾差异、R gap/peak 零分母、名义 ±5% 与相邻可表示浮点、末两点单对恶化、安全失败与另一点缺测、迟到 40000 步与未完程、零共同覆盖不影响分类；按 verified_eval_pipeline / common_coverage_helper / metric_injection_classifier_only / safety_gate_helper 分层。关键反例：严格边界一个 ULP 翻转可区分计数（exact n_dist=1 -> nextbelow 4、positive_cue=true）；安全失败在 `verify_dual_rate_eval` 先行拒绝（`F/fixed_ep15: safety/completion evidence gate failed`），verified 路径 classifier 只报 missing，`hard_safety_failure` 分支仅 metric 注入可见；迟到 40000 步被 `_safety_gate_from_report` 接受而未完程拒绝。D3–D6 待裁决选项与影响写 JSON，未写批准/正式判决。
  8. 开窗依据核实：`repro/60_window_evidence_audit.py`（3.12s）-> `outputs/window_evidence_audit.json`。核对 `PROJECT_PIPELINE.md:252-264` G1 六问/G2/G3、`DECISIONS.md` ADR-070/088/122/127/131/132/133、`CROSS_AGENT_REVIEW.md` §10.5 与候选源码；本地 `docs/papers` 54 个 txt/md 原始文本中未找到慢快异步、BC 初始化、条件连续策略、时间块留出的直接外部依据（记录邻近文件行与非支持边界；不把项目 checklist/历史当外部文献）。D4/D5 仅每臂 3000 步、零更新、无整程且与候选冻结树 7/9 源哈希不同，无 `dual_rate_e_pair_s2_` 真实目录；G3 12 min 探针/冻结整程评估缺失。B1–B7 拟合前缺口和三列（拟合前/整程前/更新前）已列；ADR-133 1500 kN 与标准 MPC/MAPPO、ADR-122、ADR-132、ADR-088 已决事项不重开。
  9. 统一复核/独立复算/反方：`repro/70_independent_recompute.py`（9.02s）-> `outputs/independent_recompute.json`。独立从原 result.json、H0 规则原始轨迹（27394 步）与 D4 原始事件复算：官方指标最大差 9.66e-13（peak/gap_min 0），H0 规则 gap mean 24.541095348570938、peak 1294.1788518455714 kN、gap_min 114.89358346494919 m 与记录完全一致；覆盖恒等式残差 0.0012269375635645119 与记录一致；专家行数/闭合/标签/损失公式复核；D4 逐事件计数与 segment counts 全匹配；合成/故障/反例分层布尔均过；D4 源哈希 2 同 7 异，tag 目录空，直接文献支持全 false。逐项列 falsification records 与证据层边界。
- 复核入口：`repro/verify_artifacts.py --group all`（只读，输出 9 组 overall_pass=true，`outputs/verify_artifacts_all.json`，exit=0）；最终 `index.json`、`inputs.sha256`（另留 `inputs_initial.sha256`）、`outputs/candidate_tree_files.sha256`、`evidence_sha256.txt`、终检日志见本批 outputs。阻塞：真实首次拟合仍 `ready_to_launch_real_fit=false`（见 `fit_blockers.json`），D3–D6 与 §0.8.2 问题待 owner/methodologist 裁决；下一步只做最终校验与一次总回执。


## 2026-12-23 · 离线长单总回执与终检（完成，交回即停）

- 批次 `outputs/logs/review/dual_rate_offline_batch_20261222_210913/` 全部离线组已完成：历史/专家/短窗/合成/故障注入/遗漏静态审查/反例/开窗依据/独立复算；统一 `index.json`、`inputs.sha256`（633 项，另存原 `inputs_initial.sha256`）、`outputs/candidate_tree_files.sha256`（601 项，临时导出已被系统清理、由初始清单重建）、`evidence_sha256.txt` 83 文件（SHA-256 `d6025b0513c3b1bbea40bdbd73f7dc890aaee6300a8bd1047541d4982c02fee4`）；`ready_to_launch_real_fit=false`、B1–B7 阻塞未变。终检日志：`outputs/check_all_final.log/.exit` `[GATE OK]`、`outputs/protected_manifest_final.log/.exit` pinned `a804d465…f3a` 通过、`outputs/staged_final.txt/.exit` 暂存 0/HEAD `5ebde7a`/`ckb-dev`、`outputs/inputs_final_check.log/.exit` 全 OK、`outputs/verify_artifacts_all.json` 9 组全 true。未执行真实 prepare/fit/eval/训练/PPO/扩种/云/任务/提交；无新批准或正式判决。下一步无离线事项，交回即停。


## 2026-12-23T00:48:12+08:00 · 真实执行启动：候选提交/推送、干净部署 prepare、本地 fit 已启动（运行中，断点）

- 授权：owner 在本会话明确表示「真实 prepare、拟合、评估、训练、PPO、扩种、云、任务注册、提交推送 继续做，我授权了」，并「批准」云规格 `ecs.c9i.4xlarge`（16 vCPU/32 GiB，2.831 元/h + 40 GiB ESSD ~0.084 元/h ≈2.915 元/h，累计 16 h 上限，预估 ≤46.6 元）。
- 已完成 Git：候选四文件从 `5ebde7a` 仅应用冻结补丁一次，`git apply --cached --whitespace=error` 后 `git write-tree`=`4c2cd2d3610b519101b40187869732ad6632f2e5`，提交 `9d295c907e4a97a53b600d9397370497e79cefff`（`ckb-dev`），pre-commit `check_all.sh` `[GATE OK]`；已推送 `origin/ckb-dev`（`b0a04b6..9d295c9`）。主工作区旧差异未动。
- 干净部署：`git worktree add --detach /mnt/d/Code/MultiAgent_dual_rate_run 9d295c9`，修正 worktree `.git` 为相对路径以兼容 WSL/Windows git；补外部速度表与 `ref_speed_meta.json`；真实 `prepare dual_rate_e_pair_s2_20261223_004405` rc=0，`inputs=233`，`synthetic=False`，`git_commit=metadata_git_commit=9d295c9...`，冻结路径 dirty=0。证据 `outputs/logs/review/dual_rate_real_run_20261223_004405/`（`prepare.out/.err/.exit`、`tag.txt`、`timestamp.txt`）。
- 拟合批准文件：在部署根写 `owner_approval.json`（owner_approved=true、tag/arms/commit 匹配、stage=fit、wall_cap_hours=4.0；fit-only 不需 criteria.json），并由候选 `validate_stage_authorization(root,'fit')` 验证 `AUTH_OK`。副本存 `outputs/logs/review/dual_rate_real_run_20261223_004405/owner_approval.json`。
- 本地 fit 启动：Windows 调度任务 `MultiAgent_dual_rate_e_pair_s2_20261223_004405` 已注册；`-Mode start -StopAfter fit -LaunchApproved` rc=0，attempt `20261223_004715_390_run_28976_86039241`；`dual_rate_pair.py run <tag> --stop-after fit` 与 `F/console.log` 已运行，根出现 `started/launched/launch_anchor/run.lock/heartbeat`，F collection 已开始（进程/PID 见 `launch_processes_at_start.txt`、`root_at_start.txt`）。未在 IDE 前台跑长任务；当前仍运行中，未完成。
- 未做/边界：未开云实例、未注册云 closer/billing_guard、未补齐 G3 12min 探针/独立方法审查记录（按 owner 直接授权启动本地 fit；后续整程/PPO/扩种/云前按 owner 指示继续）；没有新的真实结果读数。


## 2026-12-23T02:49:49+08:00 · 真实本地 fit 首启失败（终态，禁止 resume）

- `dual_rate_e_pair_s2_20261223_004405`：F 臂 00:47:33 启动、BC 采集 00:54:56 完成、warm start 02:10:46 完成、fast fit 02:45:01 完成并保存；02:45:02–05 核验失败，根写 `FAILED`（`RuntimeError: dual-rate F fast BC draft holdout gate failed`），`F/worker_exit_code.txt=1`，receipt `inner_returncode=1`。距锚点 7052.552 s（<14400 s）；`STOPPED_AFTER_fit`/`stage_stop.json`/arm/pair 验证标记均未写；R 未启动，仅有 `experiment.yaml`。
- 直接阻断：`F/bc_warmstart_judge.json` 的 `fast_chase_bc_gate.pass=false`；唯一失败项 `holdout_active_x_mse_below_label_variance=false`（0.03782765194773674 vs 0.014333344935149199）；train 通过（0.03416998311877251 < 0.036913900937594654）；holdout top_endpoint=0（train 374）、endpoint_generalization=untested；gate 标 draft_only/D2 待裁决但被代码 `src/trainer/dual_rate_e4.py:2802-2803` 硬性要求。
- 证据与现场：部署根 `D:\Code\MultiAgent_dual_rate_run	raffic_rl_project\outputs\checkpoints
ormation_10kt_1plus108\dual_rate_e_pair_s2_20261223_004405`；证据 `D:\Code\MultiAgent	raffic_rl_project\outputs\logs
eview\dual_rate_real_run_20261223_004405\`（`failure_forensics.json`、`watcher_server.log`、`cleanup_tasks.txt`、`watcher_automation.json`）。
- 处置：watcher automation `aut_29eae1145001YbHxLJOuyIbZGl` 已 `done`；02:47:51 已停止并注销 `MultiAgent_dual_rate_fit_watch_server` 与 `MultiAgent_dual_rate_e_pair_s2_20261223_004405`，无相关进程、端口关闭。按规则 `FAILED` 禁止 resume，不重跑/不覆盖/不伪造标记/不开云；待 owner/methodologist 裁决 D2 后再决定是否新建 tag。收尾门禁输出见证据目录 `check_all_final.log` / `check_all_final.exit`。


## 2026-12-23T10:16:49+08:00 · 首次拟合失败后的速度响应诊断（只读完成，交回）

- 按 RESULT 顶部当前单执行：证据目录 `outputs/logs/review/dual_rate_speed_diagnosis_20261223_100208/`，复现脚本 `repro/01_intake_and_data.py`、`02_network_sensitivity.py`、`03_synthesis.py`、`04_verify_outputs.py`、`05_finalize.py`、`run_all.sh`；04 与 05 复核/终检退出 0，命令与耗时见 `commands.json`。只用原 F 权重、标签与切分，未替换历史 H0。
- 主要结果：首层速度列方差份额 train 0.002608%/holdout 0.042123%，位置 99.56%/96.01%；输出对 lead speed 中位 ∂v_req/∂lead 仅 -0.004136/-0.002470（专家 1 的 0.41%/0.25%）；`LN1` 后速度敏感性骤降且 tanh 饱和仅约 3%–5%；train 自身 R² 7.43%、输出/目标方差比 5.49%，holdout MSE 0.037828、bias -5.43 km/h 占 MSE 63.69%，位置 KS 0.98、联合 active 覆盖仅 1/2802 行落在 train 占格。
- 边界：仅只读前向/输入微分；未改源码/配置/判据，未重训、未开环境/评估/训练/云/任务、未提交推送；最小修复（训练切分统计的输入标准化）仅 `minimal_fix_proposal.json` 提案，未实施未批准。
- 收尾：`verify_summary.json` 89 checks PASS；保护清单 558 项 rc=0；`bash scripts/check_all.sh` 输出/退出码保存到证据目录 `check_all_final.log`、`check_all_final.exit`（结果以该两文件为准）。


## 2026-12-23 · 快策略八字段输入标准化候选实现与隔离验证（完成，交回即停）

- 起点 `ckb-dev` / HEAD `9d295c907e4a97a53b600d9397370497e79cefff` / 树 `4c2cd2d3610b519101b40187869732ad6632f2e5` / 暂存 0；主工作区源码/测试/部署/原 `FAILED`/历史证据只读，仅在临时副本实现，只追加 `RESULT.md`/`PROCESS.md`/`PROGRESS_2026-12.md`。证据目录 `outputs/logs/review/dual_rate_input_standardization_20261223_125942/`；候选补丁 `candidate.patch`（SHA-256 `abd0fa22e310d20e93f7a56216224eb6bac90deabeeca79bacdfd326f4daac83`，LF、119,669 B，五源文件 + 五既有测试 + 一新测试共 11 文件）；`before_after_summary.json` 记录逐文件前后原始/LF 摘要与字节数，无意外改动文件。
- 实现：训练段全部原始行 float64 mean/总体 std、floor `1e-6`、常量/下限列/边界/摘要只算一次并绑定为不可训练 float64 buffer；仅快策略首层 Linear 前做一次 float64 仿射归一化并转 float32；未绑定 fail-closed；BC fit/judge、确定/随机动作、概率重算、保存/仅权重/完整恢复/评估加载、并行/跨进程 worker 权重分发均校验并绑定；E4 从原始训练切分独立重算并核对 checkpoint/judge/fast judge/collect；旧 F/缺失/错配/篡改原子拒绝；默认关闭、R、既有非 F 历史路径不变；未改训练配方/阈值/切分/D2/物理安全/专家公式，未重训。
- 验证：13 个短组同机串行全部 rc=0（最长 167.1 s，`raw_tests_summary.json` 记 188 passed / 1 skipped；skip 为隔离副本缺外部 `d4_rule_events.npz`；10 项未改启动器测试列 `unverified.json`）；新增 10 项及既有回归全覆盖输入标准化、变量传播、hook、保存/重载、跨进程、旧/篡改拒绝、BC 入口与真实 F 只读复算。真实 F（只读 labels/split，不加载旧权重）：labels `b03e2b2f...`、split `24df8c0a...`、44,032 训练行/10,756 留出行、切分边界 43×512×2 匹配、两列与 `b=0` 行均纳入、39 项检查全 PASS、摘要 `e56945b7...`、只变留出不变/只变训练改变/全量不同。第二份全新克隆 `git apply --check --whitespace=error` + `git apply` rc=0、11/11 改后文件哈希相符、`bash scripts/check_all.sh` 与新增测试复跑 rc=0。命令/时长/退出码/日志见 `commands.json`、`raw_tests/`、`second_copy/`；保护清单初终检、主工作区 check_all、git_state、全量 `evidence_sha256.txt` 在证据目录；未运行真实环境/采集/拟合/评估/PPO/云/任务/提交/推送，交回即停。

## 2026-12-23T14:26:13+08:00–14:53:54+08:00 · T1–T4 长单：T1 冲突绑定修复与隔离提交（完成；T2 进行中）

- 单入口：`outputs/logs/review/dual_rate_standardized_fit_20261223_143122/`；`effective_time.json` 记录累计有效工作秒数。主工作区源码/测试/配置/旧部署/历史证据只读，未改工作树、暂存、HEAD、未提交未推送。
- T1 修复（临时克隆分支 `feat/dual-rate-std-t1`，commit `0f3e25a5a4262b51f73c088e5b0f256eb8651814`，tree `84aa71ce59e06071d2a1193ea600cc403f099c15`；主仓已 fetch 同名本地分支）：首次绑定允许，同值按 canonical digest 幂等无写入，已绑定不同统计在任何写入前抛 `ValueError('fast chase input standardization already bound to different statistics')`；复合完整恢复在慢网恢复前即校验并拒绝；E4 原始训练切分独立重算兜底保持；旧 F 缺失元数据继续拒绝。
- T1 证据：`T1/candidate_T1.patch`（SHA-256 `7ca882b25f41423e932f0227a21200397c9301715c9fe957bdc0c61edb013013`，138,266 B，11 文件）；`before_after_T1.json`；`t1_commands.json` 记录 5 组同机串行测试（35.8/15.6/20.5/9.4/19.1 s，全部 rc=0，含 `test_fast_chase_input_standardization.py`、fast dual-rate、rework 1–3、d probe、E4 verification/D4）；`T1/independent_probe_T1.py/json` 对 worker/eval/full/weights/bind 五入口验证首次绑定、冲突拒绝、状态全保留，`all_pass=true`。
- 进度：T1 段 14:26:13–14:53:54 计 1661 s；当前 T2 段自 14:55:37 起（干净部署 `D:\Code\MultiAgent_dual_rate_std_run`、外部速度表/入口/运行时版本检查通过，独立收尾任务与 `verify_closer_settings.ps1` 已核，G3 探针任务 `MultiAgent_dual_rate_std_g3_probe` 已启动运行中）。有效累计 1661 s，剩余 171139 s；下一入口：G3 探针结束核验并生成 `T2/evidence_0_8_2.json`，随后 T3 prepare/approval/fit。

## 2026-12-23T14:55:37+08:00–15:43:19+08:00 · T2 完成与 T3 真实 fit-only 启动

- T2（14:55:37–15:39:16，计 2619 s）：独立干净部署 `D:\Code\MultiAgent_dual_rate_std_run`（HEAD `0f3e25a5a4262b51f73c088e5b0f256eb8651814`、tree `84aa71ce59e06071d2a1193ea600cc403f099c15`、dirty tracked 0；外部速度表两文件与主工作区同哈希；入口 cwd、Python 3.10.20、运行时版本 `runtime_version_problem=null`；证据 `T2/deployment_check.json`）。独立收尾任务 `MultiAgent_dual_rate_std_fit_closeout` 与探针收尾任务均按 `register_closeout_task.ps1` 注册、`verify_closer_settings.ps1` 回读、心跳 rc=0；探针结束清理回执 `T2/probe_cleanup.json`。
- G3 探针：失败尝试 1–3 保留在 `T2/probe_g3_attempt1_preflight_failed`、`probe_g3_attempt2_root`、`probe_g3_attempt3_root`（分别因探针路径闸门、env_cfg 脚本参数、补测 rollout 传参错误；不伪报通过）。第 4 次新标签 `dual_rate_e_pair_s2_20261223_152700` 经 schtasks 独立任务运行 15:25:44–15:37:44（720.006 s，exit 0，实际墙钟 725 s），真实 F 配置采集 31,500 步/1 集、82,182 慢样本、54,788 快样本（训练 44,032/留出 10,756，切分 43×512×2 与原 F 相同），标准化摘要 `e56945b7066a3cf85479a6cc2bcd012564f8b2e690c109525f39ed0e380bbee7` 与原始切分重算一致；首层输入恰好一次变换 44,032×8 且与公式逐位相等、5 次调用全有限；fast fit loss/grad 有限（1 epoch 慢判读 pass=false 如实记录为探针已知项）；full 与 weights-only 重载动作/log_prob 逐位相等；额外真实环境 rollout 28,014 步/56,028 事件有限。8 项 required checks 全 true，标记 `probe_only=true`、`not_for_acceptance=true`，根目录写 `PROBE_ONLY_NOT_FOR_ACCEPTANCE.txt`，权重/状态不继承给真实标签。`T2/probe_g3/probe_complete.json`、`probe_result_check.json`、`T2/evidence_0_8_2.json`（SHA-256 `1a710ecce2e9d794465461589f2e72a89d756b35642cec3f584fd4ae27cb83df`，含一手文献 4 篇与 §0.8.2 六问逐条证据）。
- T3（自 15:39:30 起）：新唯一标签 `dual_rate_e_pair_s2_20261223_153930`，正规 `dual_rate_pair.py prepare` rc=0（23 s，inputs=233，synthetic=false，两臂配置校验通过、三目录隔离、外部速度表与指纹已生成）。新生成 `owner_approval.json`（fit-only、approved_stages=[collect,fit]、stop_after=fit、wall_cap_hours=4.0、approved_commit=0f3e25a5...，SHA-256 `13906c85d297e0d3b600e1f03d17814b1b96e6758b79a2c9bc235fce05321e53`），部署侧 `validate_stage_authorization(root,'fit')` 通过、`full` 被拒（`requested stop_after='full' exceeds approved stage 'fit'`），证据 `T3/authorization_check.json`。首次 `-Mode start` 被部署 git alternates 的 WSL 路径警告（Windows git 在 ErrorActionPreference=Stop 下转成错误）拒绝，未写任何标签标记；仅将部署 `.git/objects/info/alternates` 改为相对路径 `../../../MultiAgent/.git/objects`（同一对象库，HEAD/tree 与源码不变，证据 `T3/deployment_git_alternates_fix.json`），随后干净通过。
- T3 调度与启动：独立收尾任务 `MultiAgent_dual_rate_std_fit_closeout` 已注册并回读（battery false/false、StartWhenAvailable=true、RestartCount=3/PT1M、MultipleInstances=IgnoreNew、triggers=1、心跳 heartbeat_rc=0，`T3/closeout_state/registration_readback.json`）；训练任务 `MultiAgent_dual_rate_e_pair_s2_20261223_153930` 无触发器/IgnoreNew，`-StopAfter fit -LaunchApproved` 于 15:43:19 创建 `launch_anchor.json`（wall_cap_hours=4.0、wall_cap_s=14400、approved_stop_after=fit）与 `started`/`launched`，launch attempt `20261223_154300_329_run_33428_e5f6358e`；F worker PID 736（run_training.py，CPU 运行中）、协调器 PID 614，`F/console.log` 已进入 BC 采集（31500 步/1 集）。证据 `T3/launch_action_initial.json`、`T3/launch_action.json`、`T3/snapshots/snap_20261223_154429.json`。
- 当前累计有效 4280 s（T1 1661 + T2 2619），T3 自 15:39:30 起计时中；剩余 168520 s（未含 T3 进行中秒数）。下一入口：持续低负载监测 F→R fit-only 至终态/硬停（不并跑重 CPU 任务；回执先落 `PROCESS`/`RESULT` 末尾），T3 终态后再集中执行 T5–T18 与 T4 交接。

## 2026-12-23T16:44:00+08:00 · T3 F 采集完成、慢 BC 拟合中；离线 T5–T18 证据脚本与部分只读结果（进行中）

- T3/F：采集于 15:49:06 完成（332 s，82,182 慢样本、54,788 快样本、44,032 训练行/10,756 留出行；`bc_fast_labels.npz` SHA-256 `b03e2b2fb5e4b7dd4c5355e6b0a57037a548fa40c8632806ea607d528cfb407d` 与旧 F 逐字节相同，`bc_fast_split.json` `24df8c0a...` 相同），随后进入 6000 epochs 慢 BC warm start（PID 736 单核约 92% CPU）；截至 16:43 仍在运行，无 FAILED/STOP。协调器 PID 614，独立收尾心跳持续 rc=0。
- 只读离线进度（均在证据目录下，未改主仓/部署代码）：T7 已审计 11 臂×20 集×4 worker=880 份 decisions（`t7_worker_audit_880.csv`、`t7_result.json`、`t7_enrichment.json`；奖励项闭合全真，route_end 880/880，H1 跟随 ED std ~0.145 vs 其他臂 ~0.05，A1 臂 11 个集低于 0.40 牵引负向比例但无一臂信号归零）；T8 已清点 462 个权重位置（原始文件 462 唯一/张量状态仅 175 唯一，172 组张量重复；仅 H1 协议与原始 12 维观测数据匹配，42 个 H1 位置完成固定输入相邻集动作漂移/翻转/价值复算；60 评估位置与 30 消融位置三件套齐全）；T10 连续开关时间线混淆（中列 recall 0.759、尾列 0.713，碎片化 568/596 段）；T11 固定状态四组合解码下界分解（恒等式残差 ≤1.8e-15，记录策略复算逐位相等，规则自洽 6000/6000）；T12/T13/T16 已完成旧 F 只读版本（新 F 版本待拟合落盘后复跑）；T14 快慢对齐（300 慢决策/6000 快事件闭合，10 项故障注入含截断/终止/跨 worker 重置/错拍/交换/重复/漏事件全部定位）；T15 双频 GAE/回报/ValueNorm 核验（fast γ=0.99989995, λ=0.99900095；手算/显式求和残差 ~1e-16，双列共享奖励重复计数因子 2.0）；T17 15 对 30 条消融整程轨迹事件提取（8 对反例，覆盖时间/里程对齐与局部窗口和全程排序变化，全程最大值保留，缺段不补零）。
- 有效时间：截至 16:44 T3 段进行中约 3870 s，累计约 8150 s，剩余约 164650 s；下一入口：等待 F 慢/快 BC 完成并落盘 `bc_warmstart.pt`/`bc_fast_judge.json`；终态即写 T4 回执并在同机运行 T5/T6/T9/T12/T13/T16/T18 新 F 核验。

## 2026-12-23T19:35:00+08:00 · T4 即时交账：T3 fit-only 双臂正常停在 STOPPED_AFTER_fit（无失败点）

- 实际时间链：anchor `2026-12-23T15:43:19.414408+08:00` → F 采集 15:49:06（332 s）→ F 慢 BC 完成约 17:16 → F fast fit/checkpoint/judge 17:59:43（F arm 核验 17:59:51）→ R 采集 18:07:42（451 s）→ R 慢 BC 完成/落盘 19:30:50（R arm 核验 19:30:56）→ `bc_pair_verified.json` 19:30:51 → `stage_stop.json` `stopped_at=2026-12-23T19:30:55.800824+08:00` → `STOPPED_AFTER_fit` 19:30:56。launch receipt inner_returncode=0（wrapper_pid 34680 / inner_pid 33400，inner_started 15:43:01 / inner_ended 19:30:59），F/R `worker_exit_code.txt` 均 0；无 FAILED/STOP/INTERRUPTED。
- 用时/预算：`elapsed_cumulative.json` elapsed_s `13656.367344379425` s（3 h 47 min 36 s）< cap 14400 s（4 h），exceeded=false，剩余 743.633 s；首次启动累计口径未重置，暂停/切换无换标签续时。停止阶段 = fit（F/R frozen BC retained; no BC eval/PPO）。
- F 核验（D2 原值原逻辑硬停，draft_only/approved=false 未改）：`bc_fast_judge.json` proposed_gate.pass=true，8 项 checks 全 true，endpoint_generalization=untested、holdout_top_endpoint=0；fit loss=0.0015256846、switch_bce=0.0014818137、active_x_mse=4.387e-05、gradients_finite=true、rng_isolated=true；train loss=0.001796675、switch_bce=0.001752594、active_x_mse=4.408123e-05 vs label_var 0.0369139；holdout loss=0.019434538、switch_bce=0.017790472 vs base_rate_entropy 0.573585；holdout active_x_mse=0.001644065 < label_var 0.0143333（旧 F 为 0.037827652 > 0.0143333）。
- R 核验：rule-supply 无 fast 权重（`R/bc_warmstart.pt` 923,552 B，R 无 bc_fast_judge）；`bc_warmstart_judge.json` pass=true，bc_epochs=6000、bc_lr=0.005、n_samples=82,182、bc_loss=0.000114539、bc_fit_mse=0.000120919 < bc_label_var=0.002664480、draft_criteria_only=true。
- 双臂与资源：`bc_pair_verified.json` 核验 F/R slow_data_sha256 同为 `6806780393d1...`、slow_n_samples=82,182、slow_weights_bitwise_equal=true、slow_data_equal=true、rng_isolated F/R 均 true、fast_labels_sha256 `530332e5...`；F checkpoint SHA-256 `2808ab7011316e7148f2d5c455a0dd22c631ad0b7bf5daf3431ca61556555c94`，R checkpoint SHA-256 `c422d58d9b783e36f83edc6e55b0d745c892591b7b4d043e1bf4466dc2b6b8a9`；F/R 运行期 PID 614/736（F）/2572（R），峰值 RSS 约 1.06 GiB，单核 CPU 约 92%，无并发长任务；终态后无 WSL 训练进程。
- 交接/清理回执：证据路径 `outputs/logs/review/dual_rate_standardized_fit_20261223_143122/`（`T3/snapshots/snap_20261223_193329.json`、`T3/closeout_state/closeout_result.json` 记 terminal=STOPPED_AFTER_fit、`T4/terminal_receipt.json`、`T4/cleanup_receipt.json`）；19:35:08 已注销 `MultiAgent_dual_rate_e_pair_s2_20261223_153930` 与 `MultiAgent_dual_rate_std_fit_closeout` 两计划任务（注销前均 Ready/LastResult=0，注销后均不存在），WSL 相关进程为空，全部根目录/部署/证据保留不删。独立收尾心跳在终态前持续 rc=0。
- 边界：未启动/未授权 `bc_eval`、真实 PPO、扩种、云、提交或推送；旧 `dual_rate_e_pair_s2_20261223_004405` 保持 FAILED 未复用；训练完成 ≠ 闭环/安全/泛化通过；holdout 已观察且 endpoint_generalization=untested。T3 有效段 15:39:30–19:30:56 计 13886 s，累计有效 18166 s，剩余 154634 s；下一入口：立即执行 T5/T6/T9/T12/T13/T16/T18 新 F 核验与 T5–T18 汇总回执。

## 2026-12-23T20:00:01+08:00 · T5–T18 离线核验与最终门禁（全部可做项完成交付；工时缺口如实报告）

- 新 F 核验完成：T5（旧新 F 同数据/切分/标签/慢数据逐数组相同，统计重算 digest `e56945b7...`；新 F holdout active_x_mse 0.00164406 < label_var 0.01433334，旧 F 0.03782765 失败；v_req MSE 3.5756→0.1554、bias -1.509→+0.126、slope 0.0315→1.0108；开关/速度分解 -0.01785/-0.03618；D4 固定状态解码下界均值 4.849→4.045）、T6（生产加载器全 54,788 行与独立前向输出逐位一致、log_prob 4.77e-7，D4 离线请求变化 5470/6000、规则自洽 6000/6000，90 条历史整程 0 条可完整重建 8 字段控制时点观测）、T9（新归档 fit 验证通过、bc_eval/full 未授权被拒；同臂 F/R 加载成功；合成换统计/错切分/串臂/超时/旧失败权重全部拒绝；D1 新对象 optimizer 空/ValueNorm 0/1/0/RNG 隔离/概率重算 4.7e-12；D3–D6 仍待业主裁决）、T12/T13/T16 新 F 复跑（速度局部响应由旧 F ~3e-4 提升到 +1.9/-1.2/+3.1 m/s per m/s；随机速度展宽均值 4.87 m/s；梯度 FD 误差 0.8%、权重/优化器/RNG 未变）、T18 独立重建关键表一致并给出唯一优先动作=提交证据等待另行授权。
- 其余离线项：T7 11 臂 880 worker 文件审计与逐集跟随牵引信号追踪（H1 ED std ~0.145 vs 其他 ~0.05，无归零）；T8 462 权重位置（175 唯一张量/172 重复组）+60 评估 +30 消融三件套清点；T10 开关时间线混淆与碎片化；T11 四组合下界分解恒等式残差 ≤1.8e-15；T14 快慢对齐/故障定位 10 项；T15 双频 GAE/回报/ValueNorm 核验；T17 15 对消融整程事件提取 8 对反例（全程与局部/早停/零填充/时间-里程排序变化）。
- 最终门禁：`bash scripts/check_all.sh` rc=0 `[GATE OK]`、保护清单 558 项 rc=0、主仓 `ckb-dev`/`9d295c9`/树 `4c2cd2d`/暂存 0、所有探针/训练/收尾计划任务注销、WSL 相关进程无；证据目录 `outputs/logs/review/dual_rate_standardized_fit_20261223_143122/`（`T1/`–`T18/`、`commands.json`、`evidence_sha256.txt`、`check_all_final.log/.exit`、`protected_manifest_final.log/.exit`、`tasks_and_processes_final.json`、`git_state_final.txt`）。
- 有效实做：T1 1661 + T2 2619 + T3 13886 + T4–T18 1745 = **19911 s**，要求 172800 s，**缺口 152889 s**；全部可做 T1–T18 已尝试交付，如实报缺口，不标 48h 完成；不启动 `bc_eval`/PPO/扩种/云/推送。

## 2026-12-23T21:19:27+08:00 · 接续单启动（ADR-134 / RESULT 顶部 A1–A5，先做 C）

- 新证据根 `outputs/logs/review/dual_rate_followup_20261223_211700/`。已核：主仓 `ckb-dev`/`9d295c9`/暂存 0；部署 `D:\Code\MultiAgent_dual_rate_std_run\traffic_rl_project` 提交 `0f3e25a5`、树 `84aa71ce`、冻结路径干净；558 项保护清单 `1884ff...` 全通过；执行单原文 SHA-256 `6d58a14aaba8f0129ed043a8ee96726efaa43384e26229e37f75bff720ac09e0` 与 LOG 一致；ADR-134 hash `20a1848a...`；CLAIM_EVIDENCE hash `a8915459...`；无相关计划任务与进程；源 fit 标签 `dual_rate_e_pair_s2_20261223_153930` `STOPPED_AFTER_fit`，`validate_stage_authorization('fit')`、双臂组/标记/14 件产物核验通过，源 elapsed 13656.386 s（按 stage_stop − anchor）、inputs 233、inputs 摘要 `3ab73471...`、stop/anchor 摘要 `fc6ccb2e...`/`4f6d5220...`。`baseline/T0_stdout.log`、`baseline/source_validation.json`。
- 当前累计有效工时仍为 19911 s，距 172800 s 缺 152889 s；后续按有效区间并集追加。下一入口：C 新兄弟标签 `prepare` → 临时镜像正反例 → 原子写 handoff 审批（bc_eval, stage 2h, cumulative 24h, policy=excluded_authorized_review）→ 真实路径重验 → 收尾任务注册回读心跳 → 计划任务启动 `bc_eval`。不等待回复。

- 2026-12-23T21:33:41+08:00：C 已通过独立计划任务启动。新标签 `dual_rate_e_pair_s2_20261223_212100`；`C/prepare` rc=0 19 s，inputs=233；临时镜像 16 个正反例全部符合预期（正例通过，full/update、草稿、错标签/提交/摘要/超时/篡改/缺件等全拒）；真实目标原子写入 `owner_approval.json`（SHA `40b1c893...`，bc_eval、stage 2h、total 24h、policy=excluded_authorized_review），真实路径 `validate_stage_authorization('bc_eval')` 通过、full/update 被拒、fresh target 检查通过；独立收尾/D4 监视任务 `MultiAgent_dual_rate_followup_c_closeout` 设置校验 all_pass、心跳 rc=0；训练任务注册回读 triggers=0/IgnoreNew；启动 attempt `20261223_213340_571_run_39192_b75700f8`，start rc=0；WSL 总控进程已起，源标签未改。下一入口：监视 C 终态/阶段审计，同时隔离实现 B 与校准/审查准备。

- 2026-12-23T21:50:43+08:00：C 尝试 1（标签 `dual_rate_e_pair_s2_20261223_212100`）硬阻断并保留现场。首错：外部收尾/D4 监视脚本在 F 评估报告落盘瞬间因跨 Windows/WSL 文件可见性竞态误写 `STOP`（21:50:14.792），总控随后报 `DualRateStopError('STOP present; refusing further dispatch')` 并写 `FAILED`（21:50:43.839）；R 未启动，F 报告后独立复核 D4 实际合法（steps 27406, endpoint 49600.899, peak 1365.116, band 1.0, rear 0, gap_min 110.882, completed=true）。旧标签不重开，证据快照 `C/attempt1_failed/`，耗时 967.898 s 计入 24 h 总账。已修复监视脚本：运行中缺件一律 pending、不凭缺件写 STOP；自身 STOP 不当作终态；已有 closeout 不被重复触发覆盖。
- 2026-12-23T22:02:27+08:00：C 尝试 2 启动。新标签 `dual_rate_e_pair_s2_20261223_220000`（源 fit 仍 `...153930`，同提交 `0f3e25a5`）；`prepare` rc=0 18 s，inputs=233；临时镜像 16 个正反例全部符合预期；真实目标 `owner_approval.json` SHA `15ffefce...`，bc_eval/stage 2h/total 24h/policy=excluded_authorized_review，真实路径验证通过且 full/update 被拒；收尾任务 `MultiAgent_dual_rate_followup_c_closeout_attempt2` 设置/心跳 rc=0，训练任务无触发器/IgnoreNew，start rc=0，attempt `20261223_220226_454_run_39836_83d39223`；WSL 总控已启动。下一入口：等待 C_run2 终态，同时继续 B 隔离实现与测试。


## 2026-12-23T23:33+08:00 — C 通过；B/G3/方法学/full 审批就绪

- C 尝试 2（`dual_rate_e_pair_s2_20261223_220000`）于 22:31:23 完成 `STOPPED_AFTER_bc_eval`，F/R D4 独立复核 through；C 尝试 1 `FAILED` 现场保留；两尝试耗时 967.898 s、1686.458 s 已入账。
- 校准通过（三角色报告校验）；methodologist v1–v5 审查完成，v5 结论 GO（F-01 条件）；v6 修订在开窗前关闭 F-01/F-02/F-03/F-04/F-06 并记录 SHA；报告/包在 `calibration/`。
- B 隔离分支提交 `ca3e1d9`，完整 e4+chain 测试 exit 0（97 项，1 skipped）；B 新部署 `D:\Code\MultiAgent_dual_rate_followup_run` clean；G3 探针通过 32.112 s；full 目标 `dual_rate_e_pair_s2_20261223_231000` prepare/审批/镜像正反例/真实链校验全通过。
- 下一入口：注册 full 独立收尾任务（全 5 点 D4 监视，设置回读 + 心跳 rc0）→ 注册/启动 full（`-StopAfter full -LaunchApproved`）→ 监控每点 evaluate/verify/update，按 A4 处理失败/STOP；48 h 有效工时仍按证据区间并集追加。


## 2026-12-23T23:57+08:00 — full 尝试 1 失败修复；尝试 2 已进入 F 臂 PPO

- 尝试 1 `..._231000` 在 `chain_handoff` 因 fresh-target 检查误把启动标记当脏文件而 FAILED（未训练）；现场保留并归档，时间计入。
- 修复提交 `f167c818`（允许导入时最小启动标记集合；严格预检不变；回归测试 4/4 通过），部署更新 clean。
- 尝试 2 `..._234500` prepare/镜像正反例/真实链校验通过；独立收尾任务设置与心跳 rc0；23:52:54 启动，`chain_verified` adopted_verified，BC between-arms D4 ok，23:56:28 进入 `update:F`（--resume weights-only）。当前等待 F 臂 20 集与各固定点评估；关注收尾心跳与 SToP。


## 2026-12-24T07:58+08:00 — T23 终态与 T24 独立收尾

- T23 `dual_rate_e_pair_s2_20261223_234500` 07:29:37 落盘 `FINISHED`；两臂各 20/20 集、五个评估点全部完成。独立收尾心跳与结果 `full/attempt2/closeout_state/closeout_result.json`：violations_count=0、d4_between_arms_ok=true、d4_exit_ok=true、stop_written_by_watcher=false。
- T24 只读复核：`full/T24_verify_independent.py` 生成 `full/T24_independent_verification.json`（overall_ok=true，10/10 点 verify+D4 通过，10/10 动作审计 ok）；`full/run_duplicate_eval_F_ep05.py` 经独立计划任务重做第 5 次更新点整程评估，轨迹/审计 SHA 与原点逐位一致，结果主体一致（仅绝对路径字段不同），`bitwise_identical=true`。
- 独立裁决：修正 `full/adjudicate_full.py` 两处臂指标键检查（旧输出留档 `full/final_adjudication_buggy_v0.json`）后重跑，`final_adjudication.json` 分类 `COVERAGE_CONFLICT`（四后 BC 点官方差值与共同覆盖差值方向不一致；W_F/W_R 描述性 false，C_rel/GateAbs/C false；10 点无缺失、无安全/完成/审计失败）。训练日志多集峰值 >1500 kN 作为不利观察留档，非评估点安全门；评估点峰值最高 1485.18 kN。
- 清理：T23 训练与收尾任务 07:39 注销（`full/attempt2/cleanup_receipt.json`）；重复评估任务完成后注销；当前任务为空、WSL 无相关进程（`full/T24_cleanup_receipt.json`）；失败现场全部保留。
- 下一步入口：三份允许文档追加、跑 `bash scripts/check_all.sh` 与保护清单比对并留回执；完成后删除本任务对应的自动监控。


## 2026-12-24T09:30+08:00 — T25 离线收尾完成（证据目录 T25/）

- 证据目录 `outputs/logs/review/dual_rate_followup_20261223_211700/T25/`；只读既有原件，未重训/调参/扩种/云/新任务/改判据；旧交付 `dual_rate_standardized_fit_20261223_143122/T1–T18` 与 `dual_rate_followup_20261223_211700/final_adjudication.json` 只读复用。
- 列距聚合：`T25_analyze_gap.py` → `T25_gap_aggregation_decomposition.json`、`T25_gap_metrics_by_point_arm.csv`、`T25_pair_missing_tail.csv`、`T25_contrast_decomposition.csv`。官方实现复算与 result.json 最大差 1.85e-13、与 T24 共同覆盖差 0；分解闭包残差 0；mask/order 拆分见 JSON `definition` 与 `components`；逐对缺失/尾段明细见 CSV。
- 精确比例/敏感性：`T25_exact_ratios.py` → `T25_exact_ratios_and_thresholds.json`（Decimal 原始串；W_F/W_R/C_rel/GateAbs/C、D4、19384 敏感性）。
- 训练越线：`T25_trace_training_overshoots.py` → `T25_training_overshoot_log.json`（F ep7/11/15、R ep3/6/15/17/19 共 8/40；run.log 行号/时间/CSV/JSON 全精度值均记录）。
- T1–T18 补缺：`T25_full_rechecks_core.py`（T6 F 五点 273,966 行前向、T14 十点对齐、T15 reward 闭包）、`T25_full_rechecks_actions.py`（T10 同状态召回、T11 下限分解、T13 暴露）、`T25_full_rechecks_sensitivity.py`（T12 梯度/FD、T13 概率）、`T25_archive_inventory_T7_T8_T15.py`（160 决策文件/84 权重文件/T15 实窗闭包）、`T25_build_index.py` → `T25_T1_T18_index.json`。T6/T10/T11/T12/T13/T14/T15 新 full 原件重算，T1–T5/T7–T9/T16–T18 复用冻结成果并对拍 full 终态/交接/清理。
- 缺口/分流：生产加载器 full 新权重重建、T13 全窗随机积分/分位数、T8 新权重固定输入相邻行为、全窗逐更新原始梯度未做/未归档；历史慢端八字段不可重建；holdout 已观察/端点 untested；设计文字 v_min/列距定义与实现差异保留未改判据。T24 分类 `COVERAGE_CONFLICT` 不变；下一步由负责人明确。
- 门禁：`bash scripts/check_all.sh` rc=0（`T25/check_all_T25.log`）；保护清单原始 diff exit=1（`T25/protected_manifest_T25.log`），除排除的 RESULT/PROCESS/LOG 外仅 `docs/PROJECT_PIPELINE.md` 一行变化（owner 本轮 §0.1 更新所致），其余受保护文档一致，差异清单见 `T25_protected_manifest_assessment.json`；产物哈希 `T25_evidence_sha256.txt`、`T25_artifact_manifest.json`。


## 2026-12-24T13:03+08:00 · T26 本地双臂 ep20→ep40 续训启动与首次真实更新

- 依据 `docs/logs/RESULT.md` 顶部 T26 单执行；隔离部署 `D:\Code\MultiAgent_dual_rate_followup_run\traffic_rl_project` 分支 `feat/dual-rate-extension` 提交 `2332b93aa800d2706f84e544a7a2a3b9a1b4d6be`；新增 source-bound extension 合同/profile、动态 25/30/35/40 评估与恢复校验，扩展单测与关键 e4/chain 定向回归通过，`py_compile` rc=0。证据根 `outputs/logs/review/dual_rate_extension_20261224_123000/`。
- 新标签 `dual_rate_e_pair_s2_20261224_123900`：`prepare --extension-from dual_rate_e_pair_s2_20261223_234500` rc=0；extension manifest SHA-256 `055449f6bf01d2e2b41d51cfb04b8fffd931c5278374e500acedae31412deb2c`；preflight `all_checks_pass=true`（两臂 ep20 权重与源评估一致、完整恢复包/优化器/ValueNorm/RNG/快端统计/20 行历史齐全，best 排除，ADR-070 护栏通过）；真实 criteria/owner_approval 校验通过（criteria SHA-256 `eb332e231c79fd8632d7238d0fe41cacb8f81a8b0989bd2293f6f6419eb8b3fe`、approval SHA-256 `c4e70a46479e652aea430e893cbf6a12aab0312558e73b50070bed03d4c3a6de`）。
- 启动前证据：独立 methodologist 子代理审查 extension design packet（`T26_methodologist_review.json`）结论 `GO_WITH_CONDITIONS`，要求均为文档/声明条件，已在 `T26_launch_record.json` 逐项关闭；G1/G2 证据 `T26_g1_g2_evidence.json`；授权记录 `T26_authorization_record.json`。独立收尾任务按 25/30/35/40 五点注册，回读设置通过并见 `attempt1/closeout_state/registration_readback_v2.json`。首次注册误用旧 ep05-20 点名，已在无任何新评估点时发现并纠正；旧状态保留在 `closeout_state_wrong_points*`，训练任务未受影响。
- 启动：`T26_setup_and_launch.ps1` rc=0，根锚点/launch marker 于 12:45:03 落地；12:46:27 进入 `update:F`，`run_training.py --resume .../F/mappo_fleet_ep20_dec_ad2_cp_seed2.pt` 从 ep20 完整恢复（日志显示 `已训 20 ep，目标 40 ep，本轮跑 20 ep`、`已加载 ep20 ... weights_only=False`）。
- 首次真实更新：F ep21 于 12:59:34–35 完成并保存；checkpoint 元数据 `done_ep=21`、`training_step=21`、优化器 26 项、快端 `fast_training_step=21` / 16 项、ValueNorm 非初值、`resume_done_ep=20`；回执 `T26_first_update_receipt.json`（SHA-256 `960224f5df4dbc958cad90f5de482f452a4ff6387466a46c63ece473ed2a30c5`），`first_update_landed=true`。收尾心跳 `heartbeat_rc=0`、`terminal=null`、`violations_count=0`，BC between-arms ok，25/30/35/40 pending。
- 当前断点：F ep22 运行中；训练总控继续自动执行 F ep25/30/35/40 评估与后续更新、再串行 R。下一步监控收尾心跳/D4 与四点评估，若 STOP/FAILED 立即保留现场；终态后补 RESULT 终态回执与清理回执。无调参、扩种、云或追加。


## 2026-12-24T17:40+08:00 · T26 尝试 1 失败定位、修复提交与尝试 2 启动

- 尝试 1 `dual_rate_e_pair_s2_20261224_123900` FAILED：F 完整完成 ep40 + 四个固定点且全验证；R 恢复 ep20 后在更新入口被 `validate_target_copied` 误拒——把 F 训练后追加的 `F/results/train_history_dec_ad2_cp_seed2.csv` 当不可变复制件。closeout `violations_count=4` 为 R 四点缺证，非安全违例；现场保留未改。
- 修复提交 `b9fde40b40da543f1087d072e0dc6a2a99004289`（`feat/dual-rate-extension`）：运行时将 manifest `source_history` 文件视为可变历史（存在/普通文件检查），`full_hash=True` prepare 校验仍全哈希；不可变 BC 产物/评估证据/ep20 checkpoint 保持全哈希。新增回归测试；`tests/test_dual_rate_extension.py` 5 passed；`py_compile` rc=0；尝试 1 现场只读验证修复行为通过。
- 尝试 2 新标签 `dual_rate_e_pair_s2_20261224_173200`：`prepare --extension-from dual_rate_e_pair_s2_20261223_234500` rc=0（153.3 s，inputs=236，manifest `7a93d2c8...`）；`T26_attempt2_preflight.py` all_checks_pass=true；`T26_attempt2_build_approval.py --write-real` rc=0（新 commit 绑定，criteria `5998a02d...`、approval `96de4df7...`，7 项镜像全通过）。
- 独立收尾先注册验证（`attempt2/closeout_state`：settings all_pass、 heartbeat_rc=0、points bc+fresh 25/30/35/40；状态心跳正常）→ 训练任务注册（无触发/IgnoreNew）→ `setup_launch` rc=0，锚点 17:37:33；17:39:09 进入 `update:F`，F PID 845 从 ep20 完整恢复（PID 620 总控）。当前断点：F ep21→40 进行中；旧标签只读；automation 已切到新标签并恢复。


## 2026-12-25T00:45+08:00 · T26 尝试 2 失败与 Astra 交接断点

- 尝试 2 `dual_rate_e_pair_s2_20261224_173200`（部署 `b9fde40`）：F 完成 ep40 及四点全部验证通过；R 完成 ep21–35、`fixed_ep25/30` 验证通过，`fixed_ep35` 采集器启动即因计时账本竞态被终止，R ep36–40 未跑；00:18:10 落盘 `FAILED`，closeout `violations_count=2`（缺 R fixed35/40，非安全违例），`stop_written_by_watcher=false`。进程全部退出，训练/收尾任务 Ready，automation 已暂停。
- 根因：`supervise_process` 轮询与 `guard_dispatch` 并发读写 `elapsed_cumulative.json`；先采样 `now` 后读到新写入的 `elapsed_s=24037.613`，与旧 `now` 的 `24037.228` 比较误报 0.385 s 回退。非物理/安全/D4 失败，非实际时钟倒退。
- 待 Astra：确认修复并发计时账本校验（加锁+锁内采样，保留真回退/超时/STOP 拒绝，补回归）及选择路径 A（新标签尝试 3 全量重跑）或路径 B（窄范围恢复尝试 2 的 F/R 已完成进度，需裁决 failed tag/审批锚点恢复规则）。未改代码、未重跑、未清理现场。
- 证据/交接：`outputs/logs/review/dual_rate_extension_20261224_123000/attempt2/T26_attempt2_failure_handoff.json`；`RESULT.md` 页末已写入完整交接段；`PROGRESS_2026-12.md` 页末记录读取与暂停命令。恢复入口：等 Astra 答复后从本断点继续。


## 2026-12-25T01:55+08:00 · T26 计时并发修复、attempt3 导入与启动断点

- 计时修复提交 `034c608`（仅 `dual_rate_e4.py` / `dual_rate_pair.py` / `tests/test_dual_rate_e4.py`）：跨进程锁基于 `launch_anchor.json` inode（不新增文件），锁内重采样时钟；真实回退/超时/STOP 语义务保留。独立 schtasks 全量双测 `102 passed, 1 skipped in 1630.59s`（exit=0），测试任务已注销；与 `b9fde40` 数值路径 diff 为空，补丁存 `attempt3/timing_fix_vs_b9fde40.patch`。
- 新标签 `dual_rate_e_pair_s2_20261225_014000` prepare rc=0（130.3 s，inputs=236，manifest `1004c24e...`）；导入 attempt2 进度 75 文件/2.29 GB（F ep40+40 行+4 点，R ep35+35 行+2 点），共享验证器重写新标记，attempt2 快照前后不变；导入清单 `attempt3/T26_attempt3_import_manifest.json`。
- 预检首跑因脚本快照哈希口径 bug 失败，修正后 `all_checks_pass=true`（初检保留 `*_initial_failed.*`）；真实审批/镜像全过（commit `034c608`，criteria `9037d5cd...`，approval `72c2d90d...`）；closer `MultiAgent_dual_rate_extension_closeout_attempt3` 设置回读 all_pass、心跳 rc0、违规 0；训练任务 schtasks 启动，锚点 01:52:57，`update:F` 验证阶段 01:54:22（PID 612）。
- 下一入口：等 F 验证收账完成 → R `fixed_ep35` 评估通过 → R 从自身 ep35 恢复 ep36→40 并补 `fixed_ep40`；首个 R 新更新 ep36 落盘后追加回执。旧 attempt1/attempt2/源标签只读；automation `dual_rate_extension_20261225_014000_30min` active，下次 02:22。


### 2026-12-25T02:15+08:00 · T26 attempt3 首个 R 新更新断点

- F：`update:F` 重验四点完成，`arm_update_verified.F.json` 01:56:42；无 F 训练。
- R：`fixed_ep35` 02:05:06 验证通过（`eval_verified.R.fixed_ep35.json`）→ 02:05:38 从自身 ep35 完整恢复 → 02:06:13 ep36 rollout → 02:13:34 保存 `R/mappo_fleet_ep36_dec_ad2_cp_seed2.pt`（历史 37 行）→ 02:13:35 进入 ep37 rollout。首个 R 新更新回执 `attempt3/T26_attempt3_first_R_update_receipt.json`。
- 当前断点：R ep36→40 训练中（PID 1025，总控 PID 612），随后 `fixed_ep40` 评估、最终收尾；automation 02:22 巡检；现场/旧标签只读未改。

## 2026-12-25T08:21+08:00 · T26 attempt3 终态断点（已 FINISHED）

- 终态：`dual_rate_e_pair_s2_20261225_014000` 于 02:55:05 落盘 `FINISHED`，无 FAILED/STOP/INTERRUPTED；closeout `terminal=FINISHED`、`violations_count=0`、`stop_written_by_watcher=false`、`exit_checked=true`、`d4_between_arms_ok=true`、`d4_exit_ok=true`，五点 `between_arms_ok` 全 true；计时账本 `elapsed_s=3544.8044 s`、`exceeded=false`（cap 172800 s），watcher elapsed 3803.102 s。
- 沿用/新产生：导入 attempt2 原件 75 文件 / 2,291,101,714 B（F ep21–40+四点证据+历史、R ep21–35+两点证据+历史），清单 `all_checks_pass=true`、源快照前后不变；新产生 R `fixed_ep35`、R ep36–40 与 `fixed_ep40`、全部 10 个新评估标记与新臂标记。共享验证器 10/10 点全过；10 个 eval marker 文件哈希 10/10 匹配；F ep20/ep40、R ep20/ep35–40 完整状态深检通过；R ep35→40 恢复链（`done_ep=35`、目标 40、本轮 5 ep、`weights_only=False`）核实。
- 指标分流：D4 10/10 通过（band 1.0、rear 0、peak≤1384.5019、gap_min≥110.8818、endpoint≥49600.1353、steps≤27435）；D3 F/R 均 fail（中位 -4.758%/+4.380%，末两点不满足），D6 fail（3/4 可区分但全正，中位 +10.391%），绝对门 2/4 fail；新四点 ep25/ep30 official 与 common-mask/pair 方向冲突 ⇒ `coverage_conflict=true`，阻塞 supply claim。`draft_judgment` 的 `no_positive_cue` 仅草稿；`criteria.json` 为 APPROVED 原阈值，独立复算无正向增益、不自动追加。
- 相对 ep20 与覆盖/峰值、逐对缺失/共同覆盖、训练越线已写入 `attempt3/T26_attempt3_final_adjudication.json` 与 RESULT 页末；新窗口训练越线 F ep22/33/36/37/38、R ep26/40（R ep40=1537.2 kN）与旧 ep1–20 越线分列；D4 评估全过不等于训练全程安全。
- 清理：`attempt3/T26_attempt3_cleanup_receipt.json`（08:11:54）记录 5 个任务注销、`remaining_matching_tasks=0`、WSL/Windows 无残留进程、automation paused、FINISHED 保留且产物只读保留；08:21 复核任务 0 命中、WSL `pgrep` rc=1。文档更新后运行 `bash scripts/check_all.sh`。
- 下一入口：无在跑任务；T26 attempt3 已结束，等待 owner 决定后续方向。未授权新训练/扩种/云资源；不自动追加、不代签新批准。


## 2026-12-25T18:25+08:00 · T26 后续观测补丁、固定输入噪声复算与熵键解耦断点

- 隔离部署 `D:\Code\MultiAgent_dual_rate_followup_run\traffic_rl_project` 分支 `feat/dual-rate-observability` 提交 `2c47ee67528ffbee1362b971da5e8d42256b161e`（基于 `034c608`）：观测补丁 + `fast_entropy_coef` 解耦（`src/trainer/{registry,dual_rate,logger,parallel_rollout,train_runner}.py`、`src/algorithms/fast_chase_agent.py`、`src/environments/train_fleet_env.py` 的纯观测 `step_coupler_peak_n`、`tests/test_dual_rate_observability.py`）；代码工作区 clean，无训练/云/推送动作。
- 证据根 `outputs/logs/review/t26_followup_obs_20261225/`：`offline_fast_noise_recompute.py`（rc=0）、`validate_obs_patch_invariance.py`（rc=0，`all_pass=true`）、`fast_noise_fixed_inputs_summary.json`、`fast_noise_fixed_inputs_per_episode.csv`、`fixed_input_outputs_main_ep01_40.npz`、`archive_inventory.json`、`commands.json`、`test_summary.json`、`pytest_full.out`、`pytest_retry_ps1.out`、`git_*.txt`。
- 复算断点：主序列 ep1–40 全量/训练/留出固定输入读数已落盘；全量 `noise_std_mean` 0.9396→2.1883（ρ +0.9985）、`log_std_mean` -0.2365→0.2313（ρ +0.9927），但 holdout 切分 `noise_std_mean` 斜率 -0.005915/ρ -0.6520，且全量 `entropy_mean` -0.1248→-0.3359（ρ -0.9826）⇒ 前提读数在切分间分裂，不预注册熵窗，按 ADR-136 停报并建议重排候选。旧 attempt1/2 ep21–40 已复算；缺规范 checkpoint 的标签与规则供给 R 臂标缺/N/A；旧在线逐集快策略字段无法补回。
- 测试：新观测测试 8 passed；定向回归 44 passed、18 passed、2 passed；独立 `MultiAgent_t26_obs_patch_tests` 全量 `159 passed, 1 skipped, 1 failed`（PS1 计时断言 1.556<1.5 环境抖动，单测复跑 passed），任务与临时 `.cmd` 已删除，无残留进程。
- 下一入口：停在首窗前提闸与预注册/审批前；等待 owner/Astra 审阅分裂读数及候选重排建议。未启动训练、未注册训练任务、未扩种、未开云、未推送；证据见上述目录及 RESULT 页末回执。
- 门禁：`bash scripts/check_all.sh` 在文档追加后运行，日志/退出码见证据目录 `check_all_post_docs.log/.exit`。


## 2026-12-25T19:20+08:00 · T26 阶段 0 学习信号离线诊断（A1–A5）完成断点

- 按 RESULT 顶部 ADR-137/ADR-138 当前执行单执行阶段 0，只读现有 T26 attempt3/源归档（F/R ep1–40 训练日志、decisions、checkpoint、固定评估轨迹、BC 标签/权重），无训练/环境步进/优化器/云/推送/代码改动。证据目录 `outputs/logs/review/t26_stage0_diagnostics_20261225/`：`A1_reward_terms_decomp.py`、`A2_returns_gae_audit.py`、`A3_fast_value_calibration.py`、`A4_bc_speed_response.py`、`A5_noise_split_attribution.py`、`build_stage0_summary.py` 及各自 `.out/.err/.exit`、JSON/CSV、`stage0_summary.json`（逐项支持证据/最强反例/可排除解释/仍缺证据）、`commands.json`、`evidence_sha256.txt`；A1–A5 脚本均 exit=0。
- 关键断点：A1 无 F 训练期 ADR-073 分项交换签名，而固定评估 F−R 总差几乎全来自 `gap_eff` 且 ep25→40 扩大（训练 gap_eff 改善 vs 评估 gap 变差）；A2 慢 GAE 递推/边界/标准化吻合（rel 1.35e-5、边界反例 max 7948.5），共享奖励 3×慢/2×快为设计非跨链错计，慢优势连续性两臂随时间下降（F `lag1 0.9737→0.9658`、run `47.7→17.3`；R `0.9762→0.9727`、`43.7→21.4`），在线快 buffer 缺失；A3 快 ValueNorm `mean -10561→-74145`/`std 10329→34665` 与慢端同向，固定评估校准 corr 0.90–0.93、R² ep25 -1.644→ep40 0.601、负偏 -13k~-34k；A4 当前标准化 BC active-x MSE 比为 train 0.00119/holdout 0.1147，lead-speed 中位响应 1.144/1.260 m/s per m/s、观测斜率 0.1020/0.1040（专家 0.102856），旧 BC 速度失敏已被标准化修复；A5 log_std train `-0.224→0.455` vs holdout `-0.286→-0.684`，位置平移 +2.15 sd、clamp-high ep40 10.25% vs 0.028%，位置重叠内最近邻匹配仍 train `+0.336` vs holdout `-0.638`（85.45% train>holdout），但分箱非单调且旧在线状态缺失。
- 闸门/下一入口：现有归档不能唯一锁定单一机制，按 ADR-137 阶段 1 定位不清不预注册任何训练窗；停在首窗机制选择闸，等待 owner/Astra 审阅（阶段 1a 规则托底慢策略等均需另行预注册）。未启动训练/云/扩种/推送，未注册任务；部署仓库仍 `feat/dual-rate-observability` 提交 `2c47ee6` 干净，旧归档未改。
- 文档/门禁：已追加 RESULT/PROCESS/LOG 并同步 `PROJECT_PIPELINE.md §0.1` 为阶段 0 完成态；随后运行 `bash scripts/check_all.sh`，日志/退出码保存到阶段 0 证据目录 `check_all_stage0.log/.exit`。


## 2026-12-25T19:55+08:00 · ADR-139 阶段 0 补项 A6（零训练区段/位置分解）完成断点

- 按 ADR-139 第 1 项执行只读零训练区段/位置分解，无训练/env.step/optimizer/云/推送/代码改动；证据目录 `outputs/logs/review/t26_stage0_segment_decomp_20261225/`：`A6_segment_position_decomposition.py`、`A6_segment_decomposition_summary.json`、`A6_bin_metrics_2km.csv`/`_5km.csv`、`A6_F_minus_R_bins_2km.csv`、`A6_value_bias_bins_2km.csv`/`_5km.csv`、`A6.out/.err/.exit`（exit=0）、`commands.json`、`evidence_sha256.txt`。
- 关键断点：18 条 F/R 固定评估轨迹重算 gap 指标与 `result.json` 最大差 `2.52e-13`，A3 价值偏差复算与 A3 摘要最大差 `7.28e-12`。训练支撑代理 = BC 专家观测头车位置 `1450.64–39258.38 m`，尾段 > `39258.38 m`（约 22.9% 步）。F−R gap 差 bc `+0.764` → ep40 `+4.567 m`，退化变化 `+3.803 m`，训练支撑内贡献 `+2.883`（75.8%）、尾段 `+0.920`（24.2%）；ep40 尾段绝对 gap 误差低于支撑内（F `22.58 vs 29.83`、R `17.19 vs 25.50 m`），bc 同向；退化集中于中段 20–25 km（F 29.2 vs R 12.4，贡献 +1.91）、40–45 km（贡献 +1.01）、30–35 km（+0.64）等，构成项近零。ep40 A3 快价值偏差支撑内 `−10792`、尾段 `−19866`；2 km 分箱 `|bias|` 与 F gap_abs Spearman `0.285`、与 `|F−R delta|` `0.447`，与退化区段不重合。排除纯尾段集中、全区均匀退化、价值负偏与 gap 退化同区段；仍缺在线训练逐位置分布/在线快信号/多种子评估。
- 闸门/下一入口：ADR-139 第 1 项完成并交回；第 2 项阶段 1a 预注册仍未创建（A6 未锁定单一慢侧/共享机制，按 ADR-137/139 定位不清不预注册任何训练窗、不启动训练），等待 owner/Astra 指定阶段 1a 单机制与“慢策略站稳/可用基线”判据。部署仓库保持 `feat/dual-rate-observability` 提交 `2c47ee6` 干净，旧归档未改；未启动训练/注册任务/云/扩种/推送。
- 文档/门禁：已追加 RESULT/PROCESS/LOG 并同步 `PROJECT_PIPELINE.md §0.1`；随后运行 `bash scripts/check_all.sh`，日志/退出码保存到 A6 证据目录 `check_all_post_docs.log/.exit`。


## 2026-12-25T20:32+08:00 · ADR-140 A7（退化区段快动作失效离线分解）完成断点

- 按 ADR-140 第 1 项执行零训练同状态快动作分解，无训练/env.step/optimizer/云/推送/代码改动；证据目录 `outputs/logs/review/t26_a7_fast_action_failure_20261225/`：`A7_fast_action_failure_decomp.py`、`A7_summary.json`、`A7_same_state_segments_5km.csv`、`A7_same_state_bins_2km.csv`、`A7_same_state_point_robustness.csv`、`A7_checkpoint_drift_5km.csv`、`A7_recorded_trajectory_segments.csv`、`A7_state_distribution_segments.csv`、`A7.out/.err/.exit`（exit=0）、`commands.json`、`evidence_sha256.txt`。
- 校验：规则重算在 ep25–40 两臂 219,204 行与 R 记录 `fast_b/v_req` 完全一致（b 失配 0、v_req 最大差 0）；ep40 学习确定性输出在 F ep40 轨迹与记录 b 失配 0、v_req 最大差 `4.77e-6`。
- 关键断点：20–25 km 同状态（F/R 状态源）开关率学习 `0.414/0.214` vs 规则 `0.412/0.216`、一致率 `99.47%/99.40%`；同时开帧 `v_req` 学习比规则低 `0.73/0.51 m/s`，学习开帧请求仅比前列速度高 `0.07/0.25 m/s`（规则 `0.79/0.77 m/s`），`51%/32%` 开帧请求 ≤ 前列速度；全帧下界偏移差 `−0.28/−0.12 m/s`，同时开帧抬升差 `−0.73/−0.51 m/s`；coord 均值 `0.13/0.05`、协调下界主导开帧比例 0。固定 ep40 状态 20–25 km 同时开帧 `v_req` 差从 BC `+0.05/−0.26` 漂移至 ep40 `−0.73/−0.51`，开关一致率全程 `99.4%–99.8%`；ep25–40 各状态集复现。最强反例：欠请求全线路普遍，幅度最大在 10–15/15–20 km（`−1.44/−1.43`、`−1.52/−1.75 m/s`）而非退化最大的 20–25 km；20–25 km F 状态 `gap_err_control` 均值/标准差 `33.2/40.2 m` vs R `12.5/19.3 m`、开关率 `0.414 vs 0.216`、cyclic `0.228 vs 0.135`，记录轨迹 F 实际牵引 `69.4 vs 29.1 N`、动作修改率 `0.376 vs 0.410`、AB 否决 0 但 gap `29.2 vs 12.4 m` ⇒ 慢状态分叉与快动作偏差混杂。排除开关逻辑错误、协调下界主导、BC 初始化欠请求、安全层修改/AB 否决导致失效；仍缺 env.step 反事实闭环、在线快信号与多种子。
- 闸门/下一入口：A7 找到可复现快供给欠请求/欠抬升缺陷但未干净锁定 20–25 km 退化单一机制，且阶段 1a 为规则快供给只训慢策略；按 ADR-140 第 3 项分流停报 owner，申请带观测在线诊断运行的破局授权（探针级、无机制改动、无增益主张，预注册 + ADR-070 塌缩护栏 + closer 注册心跳 rc=0）。未获授权前不预注册训练窗、不启动训练/探针/云；部署仓库保持 `feat/dual-rate-observability` 提交 `2c47ee6` 干净，旧归档未改。
- 文档/门禁：已追加 RESULT/PROCESS/LOG 并同步 `PROJECT_PIPELINE.md §0.1`；随后运行 `bash scripts/check_all.sh`，日志/退出码保存到 A7 证据目录 `check_all_post_docs.log/.exit`。


## 2026-12-25T21:00+08:00 · ADR-141 带观测在线诊断运行预注册草案交付断点

- 按 ADR-141 第 2 项起草并交付预注册草案，状态 `DRAFT_FOR_ACCEPTANCE_REVIEW`；交付物 `outputs/logs/review/t26_online_diag_prereg_20261225/PRE_REGISTRATION.md` 与 `preregistration.json`；未改代码、未建分支/标签、未注册任务、未启动训练/探针/云，旧归档只读。
- 预注册要点：仅 F 臂学习供给，配置语义与 T26 F 一致（仅加默认关闭观测与探针隔离目录），产物标 `probe-only / not-for-acceptance` 不继承正式窗；起点为源标签 `dual_rate_e_pair_s2_20261223_234500/F/mappo_fleet_ep20_dec_ad2_cp_seed2.pt`（SHA-256 `49dfeb91...`）完整状态恢复（核慢/快权重+优化器+ValueNorm+RewardRMS+全部 RNG+输入标准化，禁 latest/best/仅权重/重拟合），只跑 ep21–ep25 共 5 次更新；预计训练约 36 min + ep25 一次确定性 fixed-60 探针快评 12–15 min，总约 1 h，技术墙钟上限 2 h。
- 采集与验证：在线快逐 raw-step transition（obs、动作分布、value_denorm/raw、reward/done/mask、gae_raw/return/advantage_normalized/return_norm_target、逐步位置、coord/decoded/lift 等）+ 慢侧 decision_trace 全字段并补位置/gap/速度；预启动固定样本日志开/关中性测试 + 字段/GAE 复算一致；ep21–ep25 慢/快数值状态须逐项等价旧 T26 F ep21–ep25（不比较合法不同 metadata 名/提交/恢复路径），首次不等价立即停机报告。
- 停止与门槛：正常到 ep25+快评+收尾即停；硬停止含完整状态/中性/匹配回放失败、NaN/Inf、入口 STOP/FAILED/超时、ADR-070 护栏（ep25 快评 band < 0.8×源 ep20 或破既有 1500 kN/穿透/未完程安全线）、墙钟超 2 h、closer 心跳非 0；1500 kN 训练越线逐集单列观测不另立阈值；ADR-070 护栏、独立 closer 注册+设置回读+心跳 rc=0、>5 min schtasks、本地单 seed、不上云/不扩种/不推送均不豁免。
- 下一入口：等待验收方核可预注册；核可前零动作。文档/门禁：已追加 RESULT/PROCESS/LOG 并同步 `PROJECT_PIPELINE.md §0.1`；随后运行 `bash scripts/check_all.sh`，日志/退出码保存到预注册目录 `check_all_post_docs.log/.exit`。

## 2026-12-25T21:30+08:00 · ADR-142 验收方核可预注册（ep21–40）断点

- 验收方逐条核对预注册草案满足 ADR-141 边界、无技术阻塞，**予以核可**（`APPROVED_WITH_BOUNDED_AMENDMENT`）；凭证 `outputs/logs/review/t26_online_diag_prereg_20261225/ACCEPTANCE_APPROVAL.md`，裁定 ADR-142。按 owner"跑长一些、减少交互"指示有界修订：时长 ep21–25 → **ep21–40**、技术墙钟 2h→4h、ADR-070 护栏快评点 ep25→ep40；其余边界一律不变（探针级/无机制改动/无增益主张/probe-only 不继承、本地单 seed、不上云/不扩种/不推送、预注册/护栏/closer/云红线不豁免、观测中性+匹配回放闸扩至 ep21–40、1500 kN 逐集单列）。
- 下一入口：执行方按核可+修订实现纯观测补丁→固定样本中性/字段测试→探针标签+ep20 完整状态核验→closer 注册+设置回读+心跳 rc=0→schtasks 启动 ep21–40→ep40 探针快评→交在线数据+核验清单给验收方分析。**验收方不跑脚本/探针**；未启动训练/探针、未注册任务、未动云。探针后验收方分析能否锁定机制→阶段 1a/1b 预注册，仍不能→停报 owner。
- 文档/门禁：已同步 RESULT 顶部执行单与 `PROJECT_PIPELINE.md §0.1`、决策索引 ADR-142；随后运行 `bash scripts/check_all.sh`。


## 2026-12-25T22:55+08:00 · ADR-142 探针首跑失败现场、比较器修复与墙钟阻断

- 隔离分支 `feat/t26-online-diag-probe`：提交 `577eb9e`（纯观测补丁/探针脚本/测试），随后提交 `091a3ec` 修复匹配比较器对 `np.float64`/`np.bool_` 标量相等误判。固定样本中性测试 `invariance_result.json all_pass=true`；`tests/test_dual_rate_observability.py` 8 passed、`tests/test_online_diag_probe.py` 3 passed。
- 首跑标签 `probe_online_diag_s2_20261225_222435`：`prepare`/`preflight`/closer 注册设置回读心跳 rc=0 后启动，ep21 正常完成并写 online_diag（4 worker 约 10 MB/个）；`2026-12-25T22:47:08+08:00` 被 match gate 写 `FAILED`（train_rc=1、elapsed=1298.8 s）。现场保留；根因是 4 条 `np.float64` 同值标量比较误判（比较器只认 Python bool），修复后复验 ep21 检查点与旧 F ep21 逐非 metadata 字段 **0 处不等**、reward 均 `-321248.18`；非训练扰动/安全失败。诊断见 `outputs/logs/review/t26_online_diag_run_20261225/run_failure_20261225_2247.json`。
- 清理与状态：两个探针计划任务（training/closeout）已注销；无残留 `online_diag_probe.py`/`run_training.py`；自动化 `aut_2ad9cf1bc001NwKTPmk85wd8x0` paused；旧 T26/源标签与失败标签均只读保留。未启动第二次探针、未云/扩种/推送。
- 墙钟阻断：ADR-142 核可 4 h，但旧 F ep21–40 核心 13,806.7 s + ep40 快评 ~527 s 已约 14,333 s，本次 ep21 实测 1,190.7 s（旧 ep21 944.8 s）⇒ 按当前速度预期超 4 h；执行方不自行放宽。等待验收方/owner 有界修订墙钟（建议 8 h）并确认允许以修复后提交、同一批准源 ep20 新建第二探针标签；失败标签不复用。
- 下一入口：等待墙钟修订/重启确认；文档门禁 `bash scripts/check_all.sh` 收尾日志/退出码存 `outputs/logs/review/t26_online_diag_run_20261225/check_all_post_docs.log/.exit`。

## 2026-12-26 · ADR-142 第二次运行归档核验与 A8 分析交接

- 预注册目录 `OWNER_AMENDMENT_20261225_8H.md` 已记录 8 h 修订和新标签授权。首跑 `222435` 保留失败记录。第二次 `probe_online_diag_s2_20261225_235907` 的 `probe_completion.json` 与 `outputs/logs/review/t26_online_diag_run_20261225/run2/closeout_state/closeout_result.json` 确认 02:58:37（北京时间）正常结束。ep21–40 数值匹配 20/20，ep40 整程护栏通过；训练越线五集见 RESULT 顶部。无需重启。
- 下一入口：执行方先按 RESULT 顶部交慢策略早停核验及单因素对照设计，12-26 至 12-27 判断能否推进。A8 预注册 §7 的只读统计及收尾核验并行整理，补交任务清理证据和 `bash scripts/check_all.sh` 回执。验收方已核对文本归档、更新计划，未执行脚本或逐行复算二进制轨迹。尚未预注册新训练窗。

## 2026-12-26T10:15+08:00 · A8 核验与慢侧早停交付断点

- A8 只读核验与离线分析完成并交回 `outputs/logs/review/t26_a8_online_diag_analysis_20261226/`（`A8_ANALYSIS_REPORT.md`、`A8_integrity_checklist.json`、`A8_advantage_update_summary.json`、`A8_segment_value_summary.json`、`A8_overlimit_summary.json` 及 CSV、脚本、`commands.json`、`evidence_sha256.txt`）。20 集×4 worker、raw steps 2,193,629、快跟随列决策 4,387,258、慢决策 219,402、快更新 20 次；13,197 条核验断言 0 失败；匹配回放 20/20。`fast_update_entropy` 20 行空值保留；计时三来源分列；`.git_commit` 旧戳 0b7b499 vs 实际 HEAD 3fe8eac 已记 provenance 警示。
- 关键结果：低请求相对规则在 15–20/20–25 km 优势更低（全量标准化差 20–25 middle -0.309/tail -0.187），30–35/40–45 局部转正，det_clip 差小；ep31–35 vs ep36–40 方向不一致；更新前前向最大误差 3.58e-6/2.03e-6/4.23e-6；固定输入策略漂移与访问状态漂移方向相反；30–35 km 在线 tail |gap_err| 183.1 m、慢奖励/决策 -364.9 远大于 20–25（25.5 m / -58.7）；A3 固定评估负偏（ep40 -12,872）不在在线同口径均匀重现（快全量 +273、分组变号；慢 +9,332）；五集越线 94 全部越线步 vs 36 条刷新峰值记录（58 非记录步缺慢确定性动作）；R 可用 25 集 missing pair-steps 347,252、双对共同有效 2,412,582，probe F 20 集 missing 254,536、共同有效 1,964,382；仅 F 有在线快观测。
- 慢侧早停专项：源 R 提交 f167c81 与现行 `mappo_agent.py` 文本一致；最后 minibatch 统计触发 12 次（11 次早于 epoch10），ep7/8/5 末批 1/2/30 决策、epoch1/4/1，合计跳过 73 epoch/6267 minibatch step；轮内快照/整批 old-new logprob 缺，整批反事实标不可核；probe F ep21–40 亦触发 12 次、跳 80 epoch 且匹配回放 20/20。`SLOW_EARLY_STOP_DESIGN_DRAFT.md` 交单变量对照设计（同快照/同时点/同公式/同阈值 0.012、固定规则供给、同 BC 起点、本地 seed2），未预注册、未改码、未开机。
- 清理与边界：两个探针计划任务已注销、无残留 python 进程（`run2/cleanup_receipt.json` 更新 `wsl_probe_processes=[]`）；旧归档/首跑失败标签未改；未训练/未探针/未评估/未云/未扩种/未推送。
- 下一入口：等待验收方审阅 A8 报告与慢侧早停设计草案，决定是否推进阶段 1a 单机制预注册/方法审查；文档门禁 `bash scripts/check_all.sh` 日志/退出码见 `outputs/logs/review/t26_a8_online_diag_analysis_20261226/check_all_post_docs.log/.exit`。

## 2026-12-26 · 验收方复核 A8

- 结束离线排查。末批早停已定位为阶段 1a 可检验机制，整批是否同样触发仍未知。原 A8 门禁退出码 0；草案对匹配标志的误述及四位小数核对见 RESULT 顶部。
- 下一入口：按 RESULT 顶部一次交预注册草案、独立方法审查材料、实施验证方案和更新后的文档门禁回执。未批准改码或开训。


## 2026-12-26T12:29+0800 · 阶段 1a 早停预注册 v11 与方法审查停止点

- 交付 `outputs/logs/review/t26_stage1a_earlystop_prereg_20261226/`：`PRE_REGISTRATION.md`、`preregistration.json`、`methodologist_design.yaml`、`VERIFICATION_PLAN.md`、`STARTUP_CONDITIONS_CHECKLIST.md`、`EVIDENCE_ERRATA.md`、`REVIEW_RESPONSE.md`、v1–v11 设计/审查包与报告、`commands.json`、`delivery_manifest.json`、`evidence_sha256.txt`、`check_all_post_docs.log/.exit`。
- 预注册草案 v11 状态 `DRAFT_FOR_ACCEPTANCE_REVIEW_V11_BLOCKED_BY_METHOD_REVIEW`；设计范围：本地 seed2、串行 C→E、两组 20 集×4 轨迹、同 R 冻结行为克隆起点、固定规则快供给、只训慢策略、C 末批统计 vs E 同快照整批统计、阈值 0.012、BC/ep5/10/15/20 固定 60 km/h 49.6 km 整程 D4 与 ADR-140 平台要求；12 h 上限与启动条件均待批未执行。
- 独立 `methodologist` 共 11 轮无结果设计包审查；最新 v11 packet `claims_stage1a-earlystop-design-v11_2026-12-26T04:21:33Z` 结论 0 CRITICAL、4 MAJOR、8 MINOR、3 NOTE，审查未通过。4 MAJOR：终态标签缺 C07 平台失败槽位；31500 步完程余量缺证据且单点失败删失整窗；墙钟漏中途评估/预检运行；近阈值带单向刀锋有效分歧。停止迭代并交回验收方/owner 决定再修订或停方向。
- 未改源码/训练配置；未建训练标签、未注册任务、未训练/评估/探针/云、未扩种、未推送；旧归档只读。独立 `LOG.md` 已停用，命令/证据见任务目录与进度流水。文档门禁 `bash scripts/check_all.sh` 日志/退出码见证据目录 `check_all_post_docs.log/.exit`。下一入口：等待验收方/owner 对 v11 审查阻断与是否继续修订的书面决定。

## 2026-12-26 · 验收方裁定第 11 版退修

- 第 11 版交付门禁退出码 0，独立报告仍有四项主要问题。已核对原 R 五点步数和均速，最小余量 4077 步；历史数据仅供可行性核对。预注册未核可。
- 下一入口：执行方按 RESULT 顶部一次修订第 12 版、一次独立复审，附逐项回应、边界样例、文档门禁回执后停报。未授权实现、预检运行、注册或开训。

## 2026-12-26 · 阶段 1a v12 集中修订与一次独立复审停止点

- v12 当前载体：`methodologist_design_v12.yaml`、`preregistration_v12.json`、`boundary_examples.json`、`consistency_check_v12.json`、`methodologist_review_v12.json`、`session_info_methodologist_v12.txt`；v11 原件与 v12 版本快照均保留。设计只改变早停统计覆盖范围（C 末批、E 整批），阈值 `0.012`、同快照/同时点/同公式/同 PPO/同规则快供给/同 BC 起点保持不变；固定评估为 3 次共享 BC 重复 + 两臂各 4 点 = 11 次整程评估。
- 已落实验收要求：`PLATFORM_C07_NOT_MET` 与逐项判定/全失败原因；完整性失败 `HARD_STOP`（`INTEGRITY_C06_FAIL`）；新窗 BC 首次重复 D4 全过且 `steps≤29925`，记录实测步数/实测均速，禁止由终点里程推均速；七项同一累计时钟纸面预算合计 10.7 h，历史 182 分钟含 ep05/ep10/ep15/ep20 四次评估、不含 BC，审批拆为纸面预算→实施/有界预检许可→实测复估/启动授权，12 h 未批且 >12 h 退回；闭合近阈值 `[0.0119,0.0121]` 任一统计落带即 `NEAR_THRESHOLD_INDETERMINATE`，第 10 轮只计数，`1e-12` 不作分类带。
- 独立复审 `claims_stage1a-earlystop-design-v12_2026-12-26T06:29:13Z` 结论为 **0 CRITICAL、10 MAJOR、6 MINOR、3 NOTE，未通过**。主要问题：R07/R11/R06/R03–R05 边界夹具内部矛盾；更新恒等式与复合终态路由缺口；C 先 E 后的 cross-arm 检查实时/终局节奏和两进程 bitwise 训练可复现性预检未闭环；±1e-4 带未锚定统计离散度且缺 no-rescue 样例；M=0.5 m 单回合时间索引边距与位置混淆/噪声校准、0.012 可达性预筛不足。报告已 schema 校验，审查后未改设计包。
- 未改源码/训练配置；未实施、未运行有界预检、未建标签、未注册任务、未训练/评估/探针/云、未扩种、未推送。独立 `LOG.md` 已停用；本轮命令与证据以任务目录 `commands.json`、日志和 `PROGRESS_2026-12.md` 对应条目为准。下一入口：等待验收方/owner 对 v12 报告 10 条 MAJOR 的书面处置；本轮停止，不自行进入 v13。更新文档门禁日志/退出码见证据目录 `check_all_post_docs.log/.exit`。

## 2026-12-26 · 验收方核对第 12 版

- 原交付文档门禁退出码 0。复核 R07、R11 输入相互矛盾，R06 漏诊断标志；预注册未通过。工程实现及真实预检均未开始。
- 按 RESULT 顶部执行单一次交回隔离合成测试、只读实施准备、修正预算和文档门禁。原包只读；禁自动重审、改训练链路或启动真实运行。

## 2026-12-26 · owner 澄清本地无时间上限，执行入口改为训练单

- 上条隔离任务已撤销。验收方将本地单因素预注册和复审处置写入 RESULT 顶部；执行方实施后通过必要检查即可直接训练，无需再交预算或单独工程验收。保留安全、完整性和收尾保护。此处记录派单，未确认实际启动。

## 2026-12-27 · 阶段 1a 启动、独立监护与进度识别修复

- 先核正式进程、配置归属与产物：C 完整到第 2 集，第 3 集仅开始心跳，E 未开始；现场只有误触发的根目录调度器，未终止现场进程，异常收尾测试仅针对隔离的假子进程。保存相关任务和实际脚本后，禁用旧周期入口及主启动任务，保留并修复独立监护。
- 调度器全生命周期进程锁、只检查收尾的监护、真实返回码与单一心跳写入者已部署到任务实际调用路径。去掉启动器心跳、失败自动重启和补跑；新增心跳异常分类与写入者/时间/版本记录，不放宽原时限。自愈脚本移到冻结副本外，旧清单未改，生产源码、配置和 Python 文件集合核对通过。
- 原样本补一次实际版本更新比对通过，正式 C 第 1 集完整慢状态吻合；三次原始整程只读复核通过，入口改为复用。第 2 集完整数值状态载入校验通过，但入口、历史、观察器和后续并行采样连续性仍不足以证明等价续训；保留中断标记，不续训或启动 E。
- 监督与旧早停回归 44 项通过，Windows 挂载文件系统同样通过；独立监护连续返回 0，无新采集或正式训练启动。原 OpenCode 定时器后续不可列出，保存原定义后按原周期/到期时间重建只读巡检。证据、实际版本、任务回读与门禁回执见 RESULT 页末及进度流水；临时修复单原件保存在证据目录，临时文档移除。未改正式计划、判据或实验配方，未提交推送。

## 2026-12-27 · 上一新标签心跳误判中止，owner 批准再开新标签

- 上一新标签 `stage1a_earlystop_s2_20261227_162720` 在 16:53 因心跳文件修改时间超前被误判为 `negative_age`，协调器写入 `FAILED` 并标记中断；C 第 1 集完整、第 2 集中断，E 未开始。该证据目录与旧记录保持只读，不复用、不拼接。原关机归因已撤回，底层时间偏差原因未证实。
- owner 22:55 明确批准“开一个新标签继续”，另开 `stage1a_earlystop_s2_20261227_225555`，从同一冻结 BC 重训 C、E 各 20 集串行；原配方、判据、安全停点与预检复用不变，不开发断训协议、不增加工程验证或通用审查。
- 新证据由上一冻结副本创建新标签部署；生产源码/配置/BC 逐项核对清单哈希。新独立监护注册、设置回读和真实心跳验证通过后启动一次性 C 任务；`startup_receipt.json` 记录真实 C 进程、第 1 集采样、种子 2、规则快供给及从 BC 重新起点；E 等待 C 完成串行进入。上一失败标签独立监护已禁用，当前登记切换至新标签，半小时只读巡检已更新标签并恢复。收尾门禁 `bash scripts/check_all.sh` 回执见新证据目录。

## 2026-12-27 · 按 owner 裁定新标签重训，不开发续训协议

- owner 明确放弃等价续训开发，批准保留旧中断记录，用全新目录从同一冻结 BC 重训 C、E 各 20 集串行，不增加工程验证或通用审查。
- 新标签 `stage1a_earlystop_s2_20261227_162720` 使用独立冻结副本和三个新输出目录；数值源码与配方继承已验收副本，未从工作区取训练实现，未继承旧两集进度。启动适配仅接入已通过预检回执的指纹复用，不重新采集、更新比对或重复整程审计。
- 新独立监护注册、设置回读与实际心跳返回 0 后，通过一次性计划任务启动正式 C。启动回执核到第 1 集采样、元数据及真实进程；E 等待串行切换。旧启动任务与旧监护均禁用，旧证据保留；当前登记指向新标签。未运行新测试套件或通用审查，未上云或提交推送；原安全停点与固定整程评估保留。

## 2026-12-28 · 心跳误判最小修复，交回待验收

- 按临时单仅修心跳计时和准备复制路径。两次故障均由文件修改时间超前触发误停，关机归因撤回；单调年龄改用同启动标识的 `CLOCK_BOOTTIME`，仍保留 900 秒上限、失联/跨启动/坏来源/负年龄及 STOP 保护，墙上时间与文件时间仅诊断。
- Windows 挂载盘隔离测试 70 项全过；两次原始时间差回放通过，单调时间为显式模拟、不冒充实测。只复制监护脚本的准备步骤及隔离 Windows 包装程序实际调用验证通过；旧副本、任务与当前登记不改，989 份受保护文件摘要一致。
- 证据集中在 `outputs/logs/review/stage1a_heartbeat_repair_20261228_010101/`。正式训练未运行，最新 C 5 集保留、固定评估未完成、E 未启动，巡检保持暂停。正式计划、配方、判据未改；未启动训练/评估/采集/云，未提交推送。文档门禁回执见同目录 `check_all.log` 和 `check_all.exit`。临时单原件已保存，工作文档待验收完成后移除。

## 2026-12-28 · 心跳修复补项（准备顺序与新入口）交回

- `scripts/local/stage1a_prepare.py` 调整 `main()`：`copy_supervision()` 在任何创建 `runtime/outputs/` 的复制（包括速度表）之前执行；保留已登记/已有输出拒写保护，并从新副本移除旧启动脚本。新增 `scripts/local/stage1a_prepare_fresh.py` 作为后续新标签准备入口：保留冻结数值实现和预检，复制旧脚本后覆盖修复版监护，生成显式新副本/新证据的 `launch.vbs` 与 `schedule.ps1`；历史脚本和旧副本未改。
- 隔离区从 `stage1a_earlystop_s2_20261227_225555` 准备 `stage1a_earlystop_s2_20261228_isolated01`，含速度表复制，任务未注册；`schedule.ps1 -Mode plan`、隔离 Windows 监护包装程序真实返回 0 与 `CLOCK_BOOTTIME` 心跳均指向同一副本并显式传入隔离证据目录。旧目录拒写检查未改任何文件；989 份受保护文件、任务快照和当前登记不变，无训练/监护进程。
- `tests/test_stage1a_supervision.py` 72 项通过（旧 70 + 新 2）；`bash scripts/check_all.sh` 退出码 0，日志/退出码存于证据目录 `check_all.supplement.log`、`check_all.supplement.exit`。正式训练未运行，巡检保持暂停，不重跑 C/E、不补评/采集/上云/提交推送；临时修复单待验收后移除。

## 2026-12-28 · 心跳修复验收后新标签启动

- owner 验收通过修复及补项后，按新入口 `scripts/local/stage1a_prepare_fresh.py` 生成独立标签 `stage1a_earlystop_s2_20261228_195324` 及冻结运行副本；`seal_authorization.py` 封存当前授权文本，保留冻结算术、BC、速度表、C/E 各 20 集配方与预检绑定。旧标签证据、失败与中断产物未改。
- `schedule.ps1 -Mode register` 注册新 `s1a_guard` 与一次性 `s1a` 任务并触发独立监护；真实回执返回 0，心跳 `CLOCK_BOOTTIME`，设置与动作均指向新副本和新证据目录。随即 `schedule.ps1 -Mode start` 通过监护校验并启动一次性主任务；`record_start.py` 保存 `startup_receipt.json`，核到正式 C PID 738 已在第 1 集 rollout，元数据为种子 2、规则快供给、从冻结 BC 纯权重新起点，`preflight_reused.json` 显示预检复用且未重新采集，E 未开始。
- 旧 `225555` 的启动与独立监护任务已禁用；`current_stage1a.json` 指向新标签；半小时只读巡检已更新提示并恢复 active（下次约 20:03），终态或异常时暂停；不启动训练/评估/云或提交推送。文档门禁由 `finish_launch.py` 写入 `check_all.log`、`check_all.exit` 与 `launch_delivery.json`。临时修复工作单已移除。

## 2026-12-29 · 阶段 1a 验收与接续位置

- `195324` 的 C 完成，E 第 10 集固定整程车钩力超线，已按协议停机。心跳与部署修复在正式运行中生效。半小时巡检已暂停，独立监护保留。旧标签和本轮原始产物均保留。
- [验收意见](RESULT.md#阶段-1a-验收结论)及[原始记录索引、判定与逐对复核](progress/PROGRESS_2026-12.md#2026-12-29-阶段-1a-终态与验收证据)已接收临时原因文档的有效内容。接续点是 BC 与 C 末两个固定点的中列制动和两对净空记录；不得从 E 的失败点续训或将历史启动回执当作新授权。

## 2026-12-29 · 中列制动归档分析执行交回

- 已执行 BC/C 第15、20集的请求、缓解、互锁和实际出力核对；局部里程对齐分解净空与动态目标，并完成全线中列循环入场事件的描述性匹配与反向例检索。原始输入前后摘要相同；证据目录 `outputs/logs/review/stage1a_middle_braking_archive_20261229_01/`，详见[执行回执](progress/PROGRESS_2026-12.md#2026-12-29-中列制动与两对列距归档执行回执)。
- C 在重点段追距开关已开启，但制动触发分支先于缓解；BC 短暂缓解后的新增空气制动又受互锁约束。净空变化与目标变化均参与两对误差交换。尚无同状态因果证据，不把此项扩成快策略训练；按原计划达到“执行差异、反例或缺口交回”停点。未改正式计划、判据、源码、训练配置或原始归档，未启动仿真、训练、云或提交推送。

## 2026-12-29 · 价值目标分摊开训依据与独立审查接续点

- 按新计划完成 C 的 80 条慢决策轨迹复算，原始 GAE、标准化优势和旧拟合目标逐元素一致；均分在 20 条触发轨迹中改善 19 条、恶化 1 条，整体绝对偏差相对采样折扣回报减小约 0.291%，排除最大贡献轨迹后方向仍成立。多数偏差在分摊前已经存在，不推定学习收益。证据 `outputs/logs/review/stage1a_value_target_basis_20261229_01/`，[依据及反例](progress/PROGRESS_2026-12.md#2026-12-29-分摊候选训练依据复算与设计审查阻断)。
- 已封存仅改分母的设计草案及无结果数字的设计包，packet checker 通过。独立 `methodologist` 会话因配置模型不可用而启动失败，没有审查报告；实际角色、模型与失败回执已保存。接续为恢复可用独立审查并处理意见，不重做中列制动诊断或上述复算；未修改训练实现、注册监护或开训，实施与正式启动授权仍缺。

## 2026-12-29 · 指定模型恢复审查与设计修订

- owner 指定的模型已解析并以 `alibaba-cn/qwen3.8-flash` 实际执行独立审查。第 1 版报告已保存和过契约校验，4 项 MAJOR 逐项裁决后形成第 2 版；保留四点 D4 与原授权边界，不采纳将 ep05/10 排除所有门判的建议。[修订与证据](progress/PROGRESS_2026-12.md#2026-12-29-独立设计审查恢复与第-2-版修订)。
- 第 2 版只读设计包 checker 通过，独立新会话 `ses_d3f71922bffeXBdrl78cH3NGbS` 复审已启动；尚未按复审放行或改训练代码。82 份原始输入不变，未重做诊断、未执行仿真、优化器更新、任务注册或训练。

## 2026-12-29 · 第 2 版意见收口与第 3 版有界复核

- 第 2 版报告返回 5 项 MAJOR；已补中断处置、删除未定义暴露闸、补量化呈报约束并完成既有缓冲的浮点检查。实际目标先 float64 修正和归一化再转 float32，触发段没有 no-op；共享归一化会同时影响未触发段的拟合张量，已披露为下游联动。[完整裁决和依据](progress/PROGRESS_2026-12.md#2026-12-29-第-2-版复审交回与最终有界修订)。
- 第 3 版 checker 及 14 项文档一致性检查通过，最终有界独立复核会话 `ses_d3f68c5ffffezXlUDOsWlNchuI` 已启动。不将 conditional go 等同于批准；训练实现、状态性预检、任务注册与正式启动仍未执行。

## 2026-12-29 · 最终比较分支定点核对

- 第 3 版实质性问题仅剩逐对比较对象未写死；已在第 3.1 版限定 15/20 各点、同窗对照同列对、原值相等与零额外缺测规则，补逐臂平台、软平台失败停续、逐段/整缓冲守恒及公式唯一性。17 项合成/一致性检查通过。[具体边界](progress/PROGRESS_2026-12.md#2026-12-29-最终设计审查的定点文字收口)。
- 原报告行号格式经唯一一次整理后过契约。第 3.1 版包已过 checker，仅读该分支的确认交回原独立审查会话，不重开全设计审查；未改训练实现或执行运行。下一执行授权仍须 owner 明确，不能以方法设计认可替代。

## 2026-12-29 · 独立设计审查收口后的停点

- 最后 MAJOR 已由原独立审查者确认闭合，分支报告过契约；其余文字修订、数值凭证、冻结双对公式静态核对及合成检查已封存。[设计收尾](progress/PROGRESS_2026-12.md#2026-12-29-独立设计审查收口等待实施授权)状态为等待 owner 实施授权，不再重开设计审查或归档诊断。
- 建议下一步仅批准分母实现和离线核验，不含正式训练；真实配置生效、边缘分支、优势/RNG、指标同源以及后续监护/启动仍按既定链条验收。当前训练源码/配置、运行任务均未动，未开训。

## 2026-12-29 · 分母有限实施与离线核验完成

- 已按 owner 最新“批准”落地仅分母选择器和正规配置校验，默认旧行为；真实 parser/registry/复合慢 agent 对全部 80 条 C 归档轨迹的目标、优势、随机状态与修正质量检查通过，103 项输入摘要未变。生产改动仅 `mappo_agent.py`、`config_schema.py`，原早停、奖励、物理、安全和其他工作区改动保留。
- 最终可复验位置：`outputs/logs/review/stage1a_value_target_implementation_20261229_03/runtime_selector_verification.json`，构建摘要 `688d16b7…606d15d97`；禁止环境/反向传播/优化器执行的回归 51 passed、零禁用调用。首个探针校验入口错误与旧续训测试合成优化器执行偏差分别保留原目录和 `scope_deviation.json`，不冒称整个会话零优化器步。
- 当前停点为实施交回验收；未注册任务或正式开训，不转阶段、不扩种、不上云、不提交推送。启动仍需实现验收、适用 BC/评估器同机预检、监护检查与另行明确授权；[完整回执](RESULT.md#执行方--验收方--分母实施与必要离线核验交回2026-12-29)及[命令记录](progress/PROGRESS_2026-12.md#2026-12-29-分母有限实施与离线核验)。

## 2026-12-29 · 分摊实施验收

- [验收方复算](progress/PROGRESS_2026-12.md#2026-12-29-分摊实施独立验收)接受分母实现及受限离线复验，原测试越权记录保留。旧训练入口的第二组早停和快照判定与新设计不符，旧预检也绑定旧实现。接续见[验收意见](RESULT.md#价值目标分摊实施验收)；尚未授权入口适配、状态性预检、任务注册或正式训练。

## 2026-12-30 · 分摊完整范围批准与正式入口适配

- owner 回复“批准上述完整范围”，已写入 RESULT，覆盖入口适配、必要有状态预检、独立监护注册，以及全部检查通过后的正式启动；本地 C/V 串行各 20 集，训练种子 2、同冻结 BC、规则快供给、同末批早停，只改分母。不扩种、上云、自动重跑或提交推送。
- 正式入口与实际更新记录已适配，原 C/E 校验保留。入口/观察器/分母/原监护合并回归 132 项通过。新标签 `stage1a_value_s2_20261230_030554` 已从冻结 C 数值树隔离准备，显式叠加本次白名单；未注册新任务、未做本窗真实预检或训练。旧阶段 1a 任务均已禁用并保存回读。
- 可恢复位置：新证据 `deployment.json`、`inputs.json`、`runtime_manifest.json` 与准备证据 `stage1a_value_adaptation_20261230_030554/final_pytest.xml`。下一顺序为门禁、独立监护注册/设置回读/同启动周期心跳，再在独立一次性任务中重放可信原四轨迹更新输入与当前构建整程 BC；全部通过后按批准进入 C。不重采已有可信输入，不沿用旧源码绑定的更新比对结论。

## 2026-12-30 · 分摊窗口独立监护及有状态预检已启动

- 门禁全过后，新标签的独立监护与一次性主任务已注册；监护真实返回 0，电池双项关闭、唤醒/可用后启动开启、失败重试 3、忽略重复实例均回读合格。同 boot 的 CLOCK_BOOTTIME 心跳校验后，通过隐藏 VBS 与附着 WSL 长会话启动，不在 IDE 子进程树中运行。
- 已用实际进程核实唯一调度器 PID 690 和归档更新预检子进程 PID 724，工作目录与冻结运行副本一致；**此处是预检启动，不是正式训练启动**。回执 `stage1a_value_s2_20261230_030554/supervised_start_receipt.json`。预检全过后由已批调度器进入 C，不另行等待批准；失败不重启或换标签。
- 回执核对任务 `aut_2c3406167001rN4viFRowIVwpB` 已登记，每十五分钟只核状态、阶段转换与终态；独立三分钟机器监护仍承担实时拒绝和收尾。正式 C 首集采样、固定点及终态须另以实际产物和进程确认。
- 随后归档四轨迹更新预检以真实子退出码 0 完成，耗时 76.19 s；旧 C 与新 C 的完整指标及更新后模型/优化器/归一化/RNG 摘要相同，候选目标实际进入优化器且状态改变，原优势逐位相同。回执 `real_batch_replay/selector_verification.json`。当前唯一数值子进程转为 PID 767 的整程 BC 复核，尚未进入正式 C；未重复采样原缓冲。

## 2026-12-30 · 分摊对照 C 正式开训核实

- 03:38 核实两项有状态预检均真实退出 0。当前构建整程 BC 27406 步、峰值 1384.5019 kN、带内率 1.0、零穿透，官方列距误差 25.742958162678573 m；与可信原件轨迹和官方结果逐值一致，三件及摘要核验通过。旧三次重复确定性只在此核对后承接。
- 调度器已于北京时间 03:31:47 启动正式 C，03:32 进入第 1 集采样。现场为唯一总控 PID 690、训练 PID 904 及四个采样 worker；父子关系、cwd、argv、启动身份与冻结副本相符。元数据为 `legacy`/`last`，来源绑定实际构建/预检/批准摘要；所有冻结文件当前摘要仍一致，独立监护返回 0。
- 真实开训凭证 `outputs/logs/review/stage1a_value_s2_20261230_030554/formal_start_verified.json`，只读核验脚本同目录 `verify_formal_start.py` 退出 0。V 未开始，首集尚无已完成更新或固定点评估；不把采样中误作训练完成。按批准串行继续，未另行启动、重跑、改码或改判据。

## 2026-12-30 · C 第 5 集固定整程复核通过

- 第 5 集固定整程三件、报告与对应检查点摘要通过只读核验：27394 步，峰值 1303.4071 kN、带内率 1.0、零穿透、最小净空 110.1659 m；官方列距误差 24.992702012530394 m。222 项评估源码和完整构建清单相符，评估前后训练状态摘要一致。
- 凭证为新证据 `verified_C_ep05.json`；同目录 `verify_fixed_point.py --arm C --ep 5` 退出 0。只确认固定点安全、完程及完整性，不判末两点平台或收益。现场核实 C 已完成 7 集并进入第 8 集采样，唯一训练进程及四个 worker 活跃，监护 rc=0；V 未开始，训练越线与固定 D4 分列。

## 2026-12-30 · C 第 10 集固定整程复核通过

- 第 10 集三件、报告与检查点来源均通过只读核验：27423 步，峰值 1246.3464 kN、带内率 1.0、零穿透、最小净空 110.8938 m；官方误差 25.54440343720705 m。评估前后训练状态不变，222 项评估源码及完整构建仍一致，凭证 `verified_C_ep10.json`。
- C 当前第 12 集采样，原唯一总控/训练/worker 链和独立监护正常；V 未开始。第 5、10 点均通过 D4，但尚无末两点平台或候选收益结论。未启动、重跑或调整任务。

## 2026-12-30 · C 第 15 集固定整程复核通过

- 27397 步，峰值 1272.9760 kN、带内率 1.0、零穿透、最小净空 112.7910 m；官方误差 25.42161783280792 m，低于共享 BC 25.742958162678573 m。三件、检查点、源码/构建及评估前后状态核验通过，凭证 `verified_C_ep15.json`；不以单个末点宣布平台通过。
- 现场为原唯一总控/训练/四 worker，监护正常，C 第 16 集采样，V 未开始。按原预算继续，平台仍待第 20 点，无新启动或调整。

## 2026-12-30 · C 完成平台复现，V 已按原调度启动

- C 完成 20 条训练历史和 20 次更新，127 条内轮记录，训练完成日志及真实子退出码 0 齐全。第 20 点 27391 步、峰值 1245.3045 kN、带内率 1.0、零穿透；官方误差 25.44544732989319 m，与第 15 点均低于共享 BC，四点 D4/完整性均通过，因此本窗 C 复现预定平台。训练越线仍单列，不表述为训练全程安全。
- 原唯一调度器于北京时间 05:57:22 串行启动 V（PID 2082），当前第 2 集采样；同冻结 BC、`conserve_total`/`last`、原构建/预检绑定和监护均核实。首批共同输入相同，优势相同，改变的拟合目标已进入完成更新；首次价值梯度/权重差在第 1 步，策略梯度/权重差在第 33 步，共同固定输入确定性输出差在第 43 步。这只说明路径实际改变，不判收益。
- 只读凭证 `verified_C_ep20.json` 与 `C_complete_V_start_verified.json`。本次核对没有新启动或重跑，V 是已批准调度器的原串行下一臂；继续原固定点评估及停止协议。

## 2026-12-30 · V 第 5、第 10 集固定整程复核通过

- 只读核验 V 第 5 点：27397 步，峰值 1297.4663 kN、带内率 1.0、零穿透、最小净空 119.9700 m，官方列距误差 25.329921016781366 m；三件、检查点、222 项源码、完整构建摘要及评估前后状态全部一致。凭证 `verified_V_ep05.json`。
- 第 10 点：27387 步，峰值 1286.7904 kN、带内率 1.0、零穿透、最小净空 118.5696 m，官方误差 25.24449060311654 m；来源与完整性同样通过。凭证 `verified_V_ep10.json`。两点均只确认固定点 D4/完整性，不提前判定平台或收益。
- 现场 V 训练进程 2082 及原父子链、独立监护同 boot、rc=0；当时处于第 14 集采样。无终态标记、无新启动或重跑，未改运行代码与判据；训练越线仍按原记录单列。

## 2026-12-30 · V 第 15 集固定整程复核通过

- 第 15 点三件、对应检查点、222 项源码、完整构建摘要及评估前后状态核验通过，凭证 `verified_V_ep15.json`：27411 步，峰值 1319.4818 kN、带内率 1.0、零穿透、最小净空 110.3799 m；官方列距误差 25.684603210533908 m。
- 冻结终态描述性提交分支要求在 15、20 两点均严格低于同点 C 与共享 BC。V 第 15 点官方误差低于共享 BC 25.742958 m，但高于 C 第 15 点 25.421618 m；两对 MAE 与整数缺测也非逐项不劣，因此该合取分支已不成立。此事实不构成提前停止：仍按原批准完成窗口与第 20 点，再按终态表分类并保留 C。
- 现场 V 训练及监护正常，已进入第 16 集采样；无终态标记、无新启动、重跑或扩展。本次只核固定点安全/完整性与已冻结描述性条件，不改判据。

## 2026-12-30 · 分母筛查终态：两臂完程，保留 C

- C/V 各完成 20 集与 20 次更新（内轮记录 127/144）、完成日志及真实子退出码 0；原调度结束写入 `FINISHED` 与 `terminal_report.json`，无 `FAILED`/`STOP`，独立监护终态为 `formal_training_not_running`、rc=0、无异常。V 第 20 点只读核验通过：27401 步，峰值 1320.9310 kN、带内率 1.0、零穿透，官方误差 24.274235 m。八次固定整程的 D4/完整性、222 项源码、构建与评估前后状态均通过，凭证 `terminal_verified.json` 与八个 `verified_*.json`。
- 两臂均在 15/20 点不高于共享 BC 平台，V 分母路径 20 次更新均实际行使；但描述性提交分支要求两点均严格优于同点 C 且两对 MAE、缺测逐项不劣，V 第 15 点官方误差高于 C 且两项未全通过，第 20 点则三项全部优于 C。冻结终态表因此判为 `INCONCLUSIVE_OR_CONFLICTING_RETAIN_C`：保留既有 C，不提交采用审查、不扩训，不作收益结论。
- 训练采样峰值 C 有 5 集、V 有 3 集超过 1500 kN（逐事件记录 19/10 条），原样保留并单列，不混同固定 D4 或新设停点。收尾已更新正式记录、跑门禁，暂停核对接续任务并禁用本标签一次性启动与独立监护任务；未重跑、扩窗、扩种或提交推送。

## 2026-12-30 · 12 月 31 日验收项材料核对

- 按计划 §0.2 的 12 月 31 日验收项核对已有材料，只读检查，未启动仿真、训练或评估，未重拟合、改代码、配置或判据，未提交或推送。
- 拟合与留出：核 `dual_rate_e_pair_s2_20261223_234500` 的 `bc_pair_verified.json`、`F/bc_fast_judge.json`、`F/bc_fast_split.json`、`R/bc_warmstart_judge.json` 及 `F/eval/bc.json`、`R/eval/bc.json`，并核 `dual_rate_standardized_fit_20261223_143122/T5/t5_result.json` 的中尾列留出。结论为**通过（仅限已有材料核对）**：真实 F 快 BC 属专家输入拟合、留出仅 draft 草案且端点样本 0 条；整程 BC 点含自身缺测，不能替代留出；缺项单列，不触发重拟合，保留规则快供给。12 月 21 日合成/未训练审计边界已核，不能混作真实 F 证据。
- 队友 A1：清点 `docs/reports/team/xmc/`、`docs/reports/team/zba/`、`tools/team/xmc/`、`tools/team/zba/`，仅见参考包、输入包与 `.gitkeep`，无正式交付、实现、测试或运行记录，判**待输入**；参考包不计交付。已按 `task2_mpc_interface.json`、`task1_standard_mappo_vs_dual.json`、`A1_A6_inputs_20261225/README.md` 列出逐项待核与 1 月 5 日接口差异。
- 学院 B1 与会议 B2：无学院通知原件、B1 一页表或 B2 三会证据包，分别判**待输入**；书面截止、凭证、评语、补交规则、逐会全文/时区/出版/EI/费用等待核问题已列，余量未知不填零。未对外发信、缴费或投稿。
- 详细证据位置、逐项清单与对照缺口写入 `docs/logs/progress/PROGRESS_2026-12.md`；验收意见与缺口摘要同步写入 `docs/logs/RESULT.md`。
- 文档更新后运行 `bash scripts/check_all.sh`，退出码 0，回执 `outputs/logs/review/stage1a_acceptance_20261230_01/check_all.log`。

## 2026-12-30 · 跟随列牵引控制权与学习增量核验

按 owner 更新后的计划只读核已有归档，不重跑、不扩窗、不扩种、不上云、不提交推送、不自动采用 V，保留 C 与规则快供给。

- 新建 `outputs/logs/review/stage1a_follower_traction_authority_20261230_01/` 并写只读 `analyze.py`（仅 numpy/json/csv/hashlib；不导入仿真、策略或优化器），对同窗 C15、C20、BC 及过程对照 C05、C10 逐 run 读取 `trajectory.npz`、`ed_audit_decompose_m1_ms45000_r0.npz`、`result.json`、`intervals.json`；运行前后记录输入 SHA-256。
- 首次运行因内部变量名复用触发 `TypeError: unhashable type: numpy.ndarray`；仅修正分析脚本内部变量命名后重跑，未改数据、训练/评估代码或配置。最终运行输出：事件 160 行、释放转换 150 行、5 km 对齐 40 行，输入 SHA-256 前后一致。命令：`& 'D:\Anaconda\python.exe' -X utf8 'traffic_rl_project\outputs\logs\review\stage1a_follower_traction_authority_20261230_01\analyze.py'`。
- 关键核对：5 个 run 的元数据同源（experiment/collector/physics/simulator 摘要一致、规则快供给、确定性）、动作变化全在 10 的倍数步、`fast_*` 与审计字段逐位一致、`env_final_ed` 仅在手控窗口为 0.5·em、循环内无负 env 指令、`env_final_ed>=0` 时实际牵引恒为 0、安全修改与牵引取消完全对应；`verification.json` 的 `overall_ok=true`。
- 产出：`report.json`（逐 run/列控制链统计、5 km 分箱、缺测、释放转换、5 km 对齐与 S/D 分对分解）、`events.csv`（长牵引段、受限段、限制区间与反例）、`release_transitions.csv`、`alignment_5km.csv`、`alignment_both_pairs_5km.csv`、`input_sha256_before/after.json`、`verification.json`。
- 结论写入 `docs/logs/RESULT.md`（顶部接续回执）与 `docs/logs/progress/PROGRESS_2026-12.md`（逐时段数据与缺口）；未新增运行、未启动牵引撤销专项或阶段 1b。
- 文档更新后运行 `bash scripts/check_all.sh`，回执保存为 `outputs/logs/review/stage1a_follower_traction_authority_20261230_01/check_all.log`。

### 验收回查

验收方已独立复算并关闭本项。上文“安全修改与牵引取消完全对应”仅限环境已发牵引指令的步；其余修正及来源见[独立验收](progress/PROGRESS_2026-12.md#2026-12-30-跟随列牵引控制权独立验收)。原始轨迹和执行方分析产物保留，未追加运行。

## 2026-12-30 · 慢策略训练分叉核验

按更新后的交接单，只做本地归档只读核对与离线复算；不加载训练流程、不构造环境采样、不运行优化器、不重评、不改代码或配置、不注册任务、不上云、不提交推送。保留 C 与规则快供给。

- 新建 `outputs/logs/review/stage1a_branch_divergence_20261230_01/` 并写只读 `analyze.py`（仅用 numpy/json/csv/hashlib/torch 读 checkpoint 张量，不导入仿真、策略或优化器模块）。逐文件记录输入前后 SHA-256（`input_sha256_before/after.json`，前后未变）；读取 H1/C 全 20 集 checkpoint、全部 decisions worker 文件、训练 history/loss/奖励分项 CSV、BC/第 5/10/15/20 固定整程 trajectory/audit/result/interval 与 `inputs.json`/`runtime_manifest.json`/`resume.json`/`H1_vs_H0.json`。
- 关键核对：H1/C 的 BC 数值张量一致（文件字节因 schema 元数据不同）；ep1–11 checkpoint 的 policy/value/optimizer/value_norm/reward_rms/RNG 数值状态一致（ep11 优化器 step 均 5063）；第 1–11 集 4 worker 全部共有决策字段逐位一致；ep12 起 checkpoint 各组件数值状态不同；ep12 4 worker 决策 0 action/value 相同且前 10 原始步 executed/baseline 相同，但决策 0 的 reward/terms 已不同、决策 1 起 action 首差 10⁻⁴ 量级、原始步 10 起 executed 首差；BC/第 5/10 固定整程逐位一致，第 15/20 集长度与数组不同。固定点官方指标复算与结果一致，全部完程、band_rate=1、rear_end=0、车钩峰值<1500 kN。
- 代码与版本核对：核心物理/控制文件（`train_env.py`、`multi_loco_controller.py`、`safety_layer.py`、`train_dynamics/train.py`、`braking.py`、`metadata.py`、`resume.py` 等）H1/C 哈希相同；15 个共有文件哈希不同（清单见 report），H1 只有 `inputs.json` 哈希无源码副本、在现有 git 历史未找到对应 blob，H1 `git_commit` 仅作记录不单独作版本结论；C 有 `runtime/src` 副本且与 `runtime_manifest.json` 匹配。C 运行时 `TrainDynamics.set_initial` 不刷新 `grade`、`TrainFleetEnv._reset_once` 不补刷、`step_vehicles_ed_ab` 步末才刷新，与“ep12 决策 0 动作相同但 reward 不同”一致；H1 旧源码不可逐行核对，该机制保留为强候选/推断。
- 产出：`report.json`（来源/配置/恢复证据、20 集 checkpoint 与 decisions 对比、ep12 逐 worker 首差、训练历史、固定整程指标/对齐/控制链/首差）、`training_ep12_first_diff.csv`、`training_episodes_compare.csv`、`eval_runs_metrics.csv`、`eval_alignment_5km.csv`、`eval_control_5km.csv`、`verification.json`（`overall_ok=true`）、`input_sha256_before/after.json`。
- 结论写入 `docs/logs/RESULT.md` 顶部接续回执与 `docs/logs/progress/PROGRESS_2026-12.md` 同名小节；未启动新运行、未恢复训练、未提议或启动新实验；保留 H1 对 H0 原判 `FAIL_MULTI` 和 C 平台结论，未改判。
- 文档更新后运行 `bash scripts/check_all.sh`，退出码 0，回执 `outputs/logs/review/stage1a_branch_divergence_20261230_01/check_all.log`。

## 2026-12-30 · 起点与前对退化核验

按交接单只做本地冻结源码、线路表与既有评估原件静态读取和离线复算；未构造或步进环境、未策略推理、未重评/训练、未改代码或配置、未注册任务、未上云、未提交或推送。保留 C 与规则快供给。

- 新建 `outputs/logs/review/stage1a_start_and_frontgap_20261230_01/` 并写只读 `analyze.py`（仅 numpy/json/csv/hashlib，不导入环境、策略或优化器）。逐文件记录输入前后 SHA-256（`input_sha256_before/after.json` 未变），复核 C 冻结清单 448 项全匹配；读取线路剖面 `grade_profile.py`、`train.py`/`train_env.py`/`train_fleet_env.py` 冻结源码、`multi_loco_controller.py`、`metadata.json`、C 决策 ep01/ep11/ep12 四 worker，以及 BC/C05/C10/C15/C20/H05/H10/H15/H20 固定整程 trajectory/audit/result。
- 起点表：`start_table.csv`、`start_terminal_bounds.csv`、`start_consist_expected.csv`、`c_training_decisions_summary.csv`。核 ep1/ep12 首决策位置一致、ep11 总原始步与末窗/完程标记；按当前位置独立查表，分列新建与复用路径推导值（末位置用末速+剩余窗+a_max=2.0 m/s² 的区间，跨段列多值），首步实际读值因无积分前快照标缺失，未用固定评估步后记录回填。
- 区段与控制：`alignment_100m.csv`、`range_summary_100m.csv`、`segments_100m.csv`、`keypoints.csv`、`range_direction_1m.csv`、`segment_1m_checks.csv`、`missing_intervals.csv`、`control_timeline_18_21km.csv`、`control_event_intervals.csv`、`traction_opportunity_mid.csv`、`safety_transfer_metrics.csv`、`comparison_selected.csv`。逐对计算 15–20/20–25/25–30/30–35 km 与整程；保留全部连续正负段、缺测原始 gap/dv、三列动作/循环/保护/实际出力时间轴和车钩两口径计数。
- 关键结果：C15/C20 前对 20–25 km 均 +18.583/+15.600 m，H15/H20 为 −3.220/−3.567 m，C05/C10 为 +16.347/+18.123 m；C 前对最大连续正段为 19.1–20.4（C15）/19.2–20.4（C20），逐米全正；事件上 C 中列 19.00–19.08 km 起循环并施加实际空气制动，BC/H1 实际空气制动到 20.02–20.07 km 才起；18–20.5 km 无可牵引余量却未请求的步；缺测目标未插值，门控原因与单动作因果未判。
- 产出 `report.json`、`verification.json`（`overall_ok=true`，输入前后 SHA 未变、448 项清单匹配、官方指标复算一致、owner 车钩两口径值全匹配、六 run 预期方向通过、全部完程/rear0）、上述 CSV 与 `analyze.out`；结论写入 `docs/logs/RESULT.md` 顶部接续回执和 `docs/logs/progress/PROGRESS_2026-12.md#2026-12-30-起点与前对退化核验`。未新增运行、未改判据或启动修复。
- 文档更新后运行 `bash scripts/check_all.sh`，回执保存为 `outputs/logs/review/stage1a_start_and_frontgap_20261230_01/check_all.log`。

## 2026-12-30 · 中列循环制动时序核验

按交接单顶部“中列循环制动时序”只做本地冻结整程归档只读核对与离线复算；未构造或步进环境、未策略推理、未重评/训练、未改代码或配置、未注册任务、未上云、未提交或推送。保留 C 与规则快供给。

- 新建 `outputs/logs/review/stage1a_mid_cyclic_timing_20261230_01/` 并写只读 `analyze.py`（仅 numpy/json/csv/hashlib，不导入环境、策略或优化器）。逐文件记录输入前后 SHA-256（`input_sha256_before/after.json` 未变），复核 C 冻结清单 448 项全匹配；读取 C 的 `bc_build_check`/`fixed_ep05/10/15/20` 与 H1 的 `fixed_ep15/20` 的 trajectory/audit/result、冻结控制/环境/快追距规格源码和配置。
- 原始步锚点与门控：`main_event_summary_all.csv`、`pre_event_windows.csv`、`pre_event_raw_steps.csv`、`pre_event_18_5_to_window.csv`、`trace_18_5_summary.csv`、`main_event_gate_steps.csv`、`h1_common_main_steps.csv`。用冻结源码+归档控制时刻 `fast_obs_detail_json` 重算有效触发/释放门、`v_min_adj`/`v_max_adj`、充风与保护字段；对 C 五个 run 主事件前后共 71–694 原始步验算循环状态预测 0 失配，前提和未舍入门槛值保留在 CSV。H1 无 `fast_*` 字段，仅列共有字段并把有效门/抬升/否决标缺失。
- 事件与反例：`all_mid_cyclic_events.csv`（C/BC 共 70 段中列循环事件，含 1–2 步短段，不设长短筛选）、`counterexamples.csv`、`report.json`。统计：64 段循环内有 `b=1` 仍持续制动；7 段无快抬升按 50 km/h 基础释放门退出（退出时实际空气力仍约 −2472～−2809 kN）；54 段指令结束后实际空气力仍 <−50 kN（C 四个主事件退出后连续 154 步，post50 仍约 −288 kN）。主事件两对 gap/target 及 post50 后果、H1 共有字段锚点均入 `report.json`。
- 关键结论：C 主段首段 env AB 指令 575–593 步，首段内 b=1 在触发门成立之后开启；因步前中列头速仅略高于 65 km/h，控制器先判触发，b=1 将释放门抬高到约 69–73 km/h 也不能退出，直到头速略低于 65 km/h 才退出。BC 首段 8857–8864 于 8865 由抬升在头速 64.884 km/h 释放并再入（充风 1.5 s、环境 0），后续保护路径与实际空气力到 20.066 km 才起；H1 两末点首段 0.4/0.3 s 且 fast 字段缺失。18.5 km 回溯时各 run 已不同初态；三窗内 C 实际牵引为 0，更早牵引脉冲由慢负 ED 在 baseline ED=0 时形成但不能当作同状态可干预差。未满足验收分流条件，按规则记录限制并停止，未提出新时序/学习假设。
- 产出 `report.json`、`verification.json`（`overall_ok=true`：输入前后 SHA 未变、448 项清单匹配、上轮原始步锚点一致、门控预测零失配、H1 无 fast 字段、主 C 段保护/否决为零、BC 首次否决 7 步）、上述 CSV 与 `analyze.out`；结论写入 `docs/logs/RESULT.md` 顶部接续回执和 `docs/logs/progress/PROGRESS_2026-12.md#2026-12-30-中列循环制动时序核验`。未新增运行、未改判据或启动修复。
- 文档更新后运行 `bash scripts/check_all.sh`，回执保存为 `outputs/logs/review/stage1a_mid_cyclic_timing_20261230_01/check_all.log`。

## 2026-12-30 · 首次重置实测

按 RESULT 顶部单独批准执行最小核验；只做本地隔离副本、构造一次 C 环境、重置一次，不步进、不建策略/加载权重、不改代码或配置、不重评/训练、不注册任务、不上云、不提交或推送。

- 新建 `outputs/logs/review/stage1a_first_reset_measure_20261230_01/`，从冻结 runtime 复制 `src/configs/scripts/run_training.py`、精确 C `experiment.yaml` 及速度参考表到 `runtime_copy/`；原件未改。核 448 项冻结清单原件与隔离副本全匹配、449 个预置文件摘要与原件一致。正式解析 C 配置并复现 `train_runner` 的 `start_randomization.seed=2` 注入，与归档 metadata 配置无差异；首集首条轨迹种子按冻结并行公式得 2000006，与 archived ep01/worker0 一致，初速 60 km/h。
- 在隔离副本内 `set_seed(2)` 后构造 `TrainFleetEnv(cfg.env_cfg)`，记录构造后状态；再 `set_seed(2000006)` 调用一次 `env.reset(seed=2000006, options={'speed':60/3.6})` 并记录返回状态；脚本无 `env.step`。构造后三列均 0..−1296 m、速度 0、坡度 −1.5‰/直线，与独立静态解析 50 坡段/32 曲线表逐车查表一致（不符 0/0）。重置返回三列位置/速度与归档首决策逐位一致（车头 4300/2875.3208603898147/1450.6417207796294 m，60 km/h），但全部车仍为 −1.5‰/inf；独立查表不符坡度 109/109/76（合计294/327）、曲线43/89/40（合计172/327），首个差异分别为列车0 #0/4300/−1.5→−10.2、#37/3856/inf→800；列车1 #0/2875.321/−1.5→−6.2、#9/2767.321/inf→400；列车2 #0/1450.642/−1.5→−1.3、#0/inf→400。逐车表 `constructed_vehicles.csv`、`reset_vehicles.csv`。
- 静态复核共用范围：`TrainDynamics.set_initial`/`set_initial_speed` 不刷新 grade/curve，`TrainFormationEnv.reset` 和 `TrainFleetEnv._reset_once` 摆车不刷新，步末才刷新；影响新建/复用以及所有 `TrainFleetEnv.reset` 调用方，具体修复与验收另批。未测复用、H1 历史状态、首次积分后或后续步。
- **执行偏差与补收**：首轮脚本完成一次构造和一次重置、写出两份逐车 CSV 后，写 `measurement.json` 时因 `rnd()` 未处理 numpy ndarray 序列化失败；保留 `analyze.out` 错误日志和 `measurement_partial_first_run.json`，另写只读 `summarize_saved.py` 从已写 CSV 与静态输入生成最终 `measurement.json`/`verification.json`/摘要，未再次构造或重置环境。隔离副本仅新增 Numba 导入产生的 4 个 `__pycache__` 缓存文件，预置源码/配置摘要未变。`verification.json` `overall_ok=true`。
- 结论写入 `RESULT.md` 顶部接续回执与 `PROGRESS_2026-12.md#2026-12-30-首次重置实测`；未改代码/配置、未启动修复、重评或训练，按约定一次交回即停。文档门禁 `bash scripts/check_all.sh` 回执保存为 `outputs/logs/review/stage1a_first_reset_measure_20261230_01/check_all.log`。

## 2026-12-30 · 线路重置长任务

按交接单顶部新任务完成 A–E 本地范围；证据 `outputs/logs/review/stage1a_reset_impact_20261230_221139/`，索引 `E_index.md`。未上云、未训练/优化器更新、未扩种、未切换检查点、未改主工作区实现、未提交推送；525 个原件前后 SHA-256 不变。

- A：只读/离线完成 A1 调用与读值表、A2 327 车逐车力差（三列总合力差 `+723065.260/+622379.195/+67595.274 N`，质量加权加速度差 `+0.065804993/+0.056641718/+0.006151736 m/s²`，33 辆未受影响）、A3 C/V 160 决策记录与固定点原件/适用表、A4 C ep20 固定评估字段与命令映射。A4 核出 20 集回归只有规则文字，无可执行定义/种子清单，D 只按固定点协议单对诊断。
- B：两个全新隔离副本；正式并行无 seed 调用复现重置错位（坡度 294/327、曲线 172/327），固定评估模式同；构造/重置/首控制/积分入口/步末快照与 `B_*_arrays.npz` 保存；观测/控制器路由读按位置查表且与候选同输入相同，首个差异在预积分路线力；一次真实积分后再重置仍错位（1 辆坡度）；合成跨段单测 4/3 不符（合成例）。
- C：候选仅在 `TrainDynamics.set_initial` 设置位置后调用既有 `_update_grade_from_profile()`（`C_candidate.patch`，只改此文件）；新测试原版 6/8 失败、候选 8/8 通过；16 个既有相关测试两版均 194/194 通过；门禁 `C_check_all.log` rc=0；候选错位归零。
- D：固定点单对诊断（`60 km/h/eval seed 0/--max-steps 45000`），原版逐位复现归档峰值 `1245.3044820055397 kN`/步数 `27391`/端点 `49601.39500633439 m`；候选峰值 `1344.3549579305356 kN`（+99.0505 kN，位置改变）、步数 `27388`；峰值逐位相同不成立，按规则不采用候选，原版保留。D 启动检查单/监护设置读回/真实心跳/清理回查齐（`D_preflight.json`、`D_guard_settings.json`、`D_guard_task_runs.jsonl`、`D_cleanup.json`）；实耗原版 1066.27 s、候选 950.55 s、合计 2016.82 s；未做 20 集/20 对回归。
- E：结论与未运行项、若另批更换物理版本的 BC/训练/固定点重建估算写入 `RESULT.md` 顶部唯一回执、`PROGRESS_2026-12.md#2026-12-30-线路重置长任务`、`E_index.md`；最终门禁 `E_check_all.log`。

## 2026-12-31 · 物理版本变更准备（离线）

按 RESULT 顶部“物理版本变更准备”专项只做本地静态读取/离线复算；未构造环境、未加载策略推理、未运行测试/仿真、未改实现配置或判据、未注册任务、未训练重评、未上云、未提交推送。

- [交回目录](../../outputs/logs/review/stage1a_physics_transition_20261231_001410/)含前后摘要、四项分表、`analyze_item3.py` 和复算 CSV、决策摘要、`verification.json`、`check_all.log`。执行方已运行 `bash scripts/check_all.sh`。
- 已交验收规则追溯、C 的 BC 来源与误载风险、两对误差和安全代价、重建条件与估算。未改物理版本、判据或实验矩阵。按[独立验收](progress/PROGRESS_2026-12.md#2026-12-31-物理版本变更准备独立验收)订正：R 自行采集拟合，H1 仅作历史参照；两版均未越安全线。原估算低估了拟合和重复整程成本。

## 2026-12-31 · 新物理版本下重建主方法 C 第 0 步静态准备（离线）

按 RESULT 顶部新任务只做第 0 步只读入口核对与收尾；未获批准，未进入第 1–4 步，未构造环境、未改实现或配置、未运行测试/仿真、未注册任务、未训练/评估、未上云、未提交推送。

- 新建 `outputs/logs/review/stage1a_physics_rebuild_20261231_103808/`；写 `hash_step0_inputs.py` 并生成前后输入摘要（137 项，计入本月进度、两块 R 原件、H1 参照与旧冻结关键文件）；写 `step0_entry_diff_table.json/md`、`step0_resource_estimate.json`、`task_scope.md`、`status.json`、`verification.json`。
- 入口差异表覆盖 R 采集与拟合（`dual_rate_pair.py`→`run_training.py`/`warm_start_decompose_bc`，固定 F/R 双臂、旧标签/哈希、采集 451 s、拟合 6000 轮）、BC 起点整程（`paired_reward_collector.py` 旧 161840 `bc_replay_1..3` 与 value `bc_build_check`）、C 准备（`stage1a_prepare*.py` 硬编码旧 R 源/BC/预检/双臂/授权字面量）与 C 起训（`stage1a_run.py` 双臂循环、旧 EVIDENCE/BC_SHA、旧预检复用、旧 checkpoint resume 与续跑路径、固定点评估）；每步列实际入口/行号、旧标签与硬编码、替换来源、失败出口与必备回执。
- 重点风险表列旧资产误载、双臂自动启动、旧预检/回执复用、中断续跑/重复启动、监护/收尾与现成单臂入口缺口及阻断/验证样例；交待审命令占位与资源估算（旧物理墙钟、磁盘约 3–4 GB、8–10 GB 余量、CPU 4 并行、内存未记录）。原件保持只读。
- 收尾静态回查无训练/评估进程在跑、旧 stage1a 计划任务均 Disabled；输入前后摘要与门禁结果写入 `verification.json`/`check_all.log`。结论同步 `RESULT.md` 当前节唯一回执和 `PROGRESS_2026-12.md#2026-12-31-新物理版本下重建主方法-c--第-0-步静态准备`；未改物理版本/判据/实现或写正式决策。
