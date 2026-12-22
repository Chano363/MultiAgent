---
title: DeepSeek 执行过程
date: 2026-12-19
status: active
owner: DeepSeek
supersedes: null
---

# 执行过程

按「日期 · 事项名」追加实际完成的操作、影响范围、阻塞及最近可复验位置。命令指向 [LOG](LOG.md)，交付指向 [RESULT](RESULT.md)。不另编章节号，不在此排计划。

## 2026-12-19 · 验收交接

验收方已复跑双频、牵引移交和配对采集器测试，并用独立夹具复核边界。交接基准为包含既有未提交改动的工作区，详见 [LOG](LOG.md)。本次验收未修改训练或评估代码。

## 2026-12-19 · 双频返修

按 [RESULT](RESULT.md) 六项反例先写回归夹具并在旧实现上复现失败（`before_fix.log`，9 failed），随后修复：模型/控制来源加载前校验与 rule/learned 隔离、确定性交互与双频慢动作重放拒绝、`fast_learning_rate` 配置隔离、无效样本 GAE 阻断、按原始步分组的专家时间块/重复拒绝/事件列校验与专家采集恢复、以及恢复后同批合成更新对拍。改动集中在既有双频实现文件及新增 `tests/test_dual_rate_rework.py`；未触碰计划、决策、进度或规则正文，未运行训练、整程、D/E、云资源或提交。当前可恢复位置：修复后返修测试 11 项与既有回归全部通过，烟测/日志在 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_rework_20261219/`；交回内容见 [RESULT](RESULT.md)，命令见 [LOG](LOG.md)。

## 2026-12-19 · 双频返修第二轮

按新的 [RESULT](RESULT.md) 两项退回先补 `tests/test_dual_rate_rework2.py` 并在旧实现复现 18 failed（`before_fix2.log`），随后补全：完整复合包/仅权重/纯旧包的加载前完整性校验与原子拒绝、worker 载荷校验、`--rule-only` 与 learned 快供给冲突的采集器入口拒绝、以及逐原始步组的重复轨迹交叉检测。改动 `base_agent.py`、`mappo_agent.py`、`fast_chase_agent.py`、`dual_rate.py`、`fast_chase_spec.py`、`paired_reward_collector.py` 与新增回归测试；只写白名单三份交接文档。验证：新增 20 项测试、19 个文件合并回归、并行/串行恢复/采集器 smoke、`--rule-only` 入口日志与受保护文档逐文件清单核对；未运行 D/E、整程、训练、云资源或提交。证据在 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_rework_20261219/`，交回内容见 [RESULT](RESULT.md)，命令见 [LOG](LOG.md)。

## 2026-12-19 · 检查点恢复返修

按验收方检查点恢复独立复核，接手与交回各核对 555 文件清单通过。先复现 LOG 七用例：改前七项全失败；补充 `tests/test_dual_rate_rework3.py` 后在旧实现上 14 failed / 1 passed。随后修复四处恢复链路：快策略私有生成器恢复改用校验返回的 CPU 字节克隆；慢策略在 CUDA 保存、校验并恢复 `torch_cuda_rng_state`（`torch_rng_device` 标记实际采样设备，保留旧 CPU 包兼容）；Adam 动量按参数组与参数顺序显式校验形状和有限性，模型/worker 权重拒绝非有限值；显式仅权重路径剥离快慢训练计数等训练状态，完整恢复仍拒绝无效计数。改动 `base_agent.py`、`mappo_agent.py`、`fast_chase_agent.py`、`dual_rate.py` 并新增回归测试；只写白名单三份交接文档，未新建输出目录。验证：LOG 七用例改后全通过，新增 15 项通过，原 206 项加新增合并回归 221 passed，门禁 `[GATE OK]`，空白与清单核对通过；原始输出嵌在 [LOG](LOG.md#2026-12-19--检查点恢复返修)。未运行 D/E、整程评估、真实 BC 拟合、训练窗口、云资源或提交。交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频 D1–D3 本地探针

按本轮批准范围连续执行 D1–D3（不执行 D4/D5、训练、整程评估、BC 拟合或云资源）。新增 `scripts/probes/chase_dual_rate_d_probe.py`，未改 `src/`，未新建输出目录；探针退出 0、`overall_pass=true`。D1：记录 16 个输入文件哈希，读回主 YAML 配置及显式开启规则供给的运行时字段/schema，`check_start_conditions.py` 通过，§0.8.2 开训闸不适用且无在跑训练进程；D2：生产配置默认关与显式关四步观测/奖励/动作/审计逐值一致，无快键与快事件；D3：验证列序点开/改幅/撤销、负 coord 保留、速度带限幅、规则 chase 禁用且缺 provider/字段无 fallback、同状态配对请求改变控制器与实际 ED、安全层最终否决与实际力字段、双频采样/掩码/log_prob/GAE、串并行对拍、确定性评估与复合材料恢复。复跑既有 20 文件回归 221 passed（98.31s），探针 `py_compile`、门禁 `[GATE OK]`、新基线 555 文件清单受保护文件核对均通过。读数见 [LOG](LOG.md#2026-12-20--双频-d1d3-本地探针)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频 D1–D3 补验

按更新后的 [RESULT](RESULT.md)「待确认的补验清单」1–4 重做 D1–D3 本地探针，不执行 D4/D5、真实 BC 拟合、训练、整程或云资源；保留前一版离线反例作为负测（新增 `tests/test_chase_dual_rate_d_probe.py` 11 项）。重写 `scripts/probes/chase_dual_rate_d_probe.py`：D1 从归档 H1 `experiment.yaml` 派生配置并记录差异/哈希/运行时 H1 开关/快供给/观测/速度带，覆盖真实 learned 与 rule 回调，脚本注入单独标注，记录调用方批准依据并移除硬编码批准；前置/进程检查失败立即退出，D2/D3 调用用测试锁定为零。D2 增加独立旧路径夹具（git HEAD `83b2b53` 的 `train_fleet_env.py` 包装导入当前同一套物理/控制/安全模块），与默认/显式关闭三臂 4 步原始数组/审计/状态逐值一致，严格比较器拒绝 NaN/Inf/形状/None/空数组/缺键/审计结构差异，原始数组与首个差异写入证据目录。D3 在 H1 下固定初始状态/随机流/慢动作/分叉前请求，逐场景只在一个跟随列一个控制点改变请求，验证开、改幅、撤销到达实际 ED 与物理力（电制动力与空气力/断面力原始 N 配对差），保护否决场景定位在 `etcs_permitted` 安全层（实际 ED 均 0.75、力差 0），尾列控制点定位在控制器输出前抵消；脚本注入、随机初始化真实快网络（seed 20261220，权重哈希）与规则供给对照分开报告。证据独立目录 `outputs/logs/review/chase_dual_rate_d_supplement_20261220/`（原始配置、派生配置与差异、脚本/输入哈希、命令与退出码、D2 原始数组、D3 逐事件与配对差、`evidence_sha256.txt`），探针退出 0、`overall_pass=true`；新增 11 项与既有 221 项合并回归 `232 passed in 109.86s`；`py_compile`、门禁 `[GATE OK]`、新基线受保护文档清单核对均通过。读数见 [LOG](LOG.md#2026-12-20--双频-d1d3-补验)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频追距补验离线返修

按新的 [RESULT](RESULT.md) 顶部任务只修判定器与测试：不启动环境、不重跑探针、不改 `src/`、原归档/原清单/验收方反例只读。`scripts/probes/chase_dual_rate_d_probe.py`：D1 进程扫描改为纯函数可注入模拟进程表，只排除本进程 PID，识别另一同名探针及训练/评估进程，不可用返回中止；旧路径包装导入前核对固定 SHA-256 与 `git show 83b2b53` 原字节，错误引用拒绝且不导入。D2 新增逐臂完整性校验（reset+全部步骤、步序、三列审计身份、必需字段/形状/有限性，reset 仅力允许空）与严格比较，长度错误进入最终判定；D3 新增离线事件判定 `judge_d3_events`，按 H1 配置校验全部事件列序/数量/请求表与实发请求/解码/四类力形状与有限性，配对差缺失或形状不符不再按 0 处理；保护否决与尾列抵消强制实际 ED 与四类力有效零差并分别保留保护介入/控制器输出证据，正例强制物理输入与电制动力差同时存在。新增 `run_offline_review` 离线模式与合成单测 `tests/test_chase_dual_rate_d_probe.py`（15 项）。独立证据目录 `outputs/logs/review/chase_dual_rate_d_probe_rework_20261220/`：离线复核（原归档内存副本）退出 0，D1/D2/D3 全通过，D2 负例 6/6、D3 负例 10/10 按预期拒绝并记录首错；合成 pytest 15 passed、退出 0；Torch 线程 `num_threads=1/interop=6`、OMP/MKL=1 已记录；命令、退出码、哈希、逐例预期/实际与首错均在目录内。门禁 `[GATE OK]`，执行前后按 LOG 新指纹 `a2f8104b…` 清单核对通过。读数见 [LOG](LOG.md#2026-12-20--双频追距补验返修)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频探针默认入口返修

按 [RESULT](RESULT.md) 顶部默认入口复核单修复三项阻断，只改原探针、对应测试、新独立证据目录和三份白名单文档；不启动环境或重跑探针，`src/`、原归档、原清单、验收方反例目录均未改。D2：`_validate_audit_branch_and_mask` 让 `ab_branch`/`clip_mask` 接受同语义 JSON 列表与原生 NumPy 数组，并校验机车数、一维形状、元素类型/非空；保留缺失、None、空、二维/错长、非有限与错类型拒绝。D3：把误落在 `judge_d3_events` 返回后的采集代码恢复为独立 `probe_d3`；`probe_d3` 末尾调用同一 `judge_d3_events`，判定结果进入 D3 `checks`、`first_error` 与总结果，保留前缀状态/RNG、采样、串并行、确定性与恢复检查；`_strict_int`/`_strict_finite_scalar` 先校验整数（二值、步、列、场景步、分叉点及元数据请求）再使用；`ab_branch` 同时拒绝空字符串；reset 力数组拒绝非空标量/错误形状。D1：进程扫描补 `src.evaluation.evaluate_decompose` 等模块形式，空表、仅表头、无可解析 PID 返回不可用。合成测试 `tests/test_chase_dual_rate_d_probe.py` 增至 22 项：覆盖原生数组/列表双表示、D2 审计坏值、D3 整数/布尔/元数据先验、规则供给事件截短，以及经默认 D2/D3 分派的成功与坏事件失败路径（不向入口传替代 D2/D3 函数）。独立证据目录 `outputs/logs/review/chase_dual_rate_d_entry_rework_20261220/`：验收方 `check_entry.py` 原件 10/10 `ok=true`、退出 0；离线归档复核退出 0（D1/D2/D3 通过，负例 6/6 与 10/10 拒绝）；pytest 22 passed、退出 0；`pyflakes` 与 `py_compile` 退出 0；门禁 `[GATE OK]`；前后指纹核对与旧归档清单校验通过；Torch 线程 `num_threads=1/interop=6`、OMP/MKL=1。读数见 [LOG](LOG.md#2026-12-20--双频探针默认入口返修)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频 D4 短窗活性与 D5 归档预算

按负责人本轮“下一次的范围已经确定，全面批准”，执行 [RESULT](RESULT.md) 顶部已列明的 D4/D5，不越界到整程、BC 拟合、训练、扩种、云资源或提交推送。新增本地探针脚本 `scripts/probes/chase_dual_rate_d4_probe.py`（D4）与 `scripts/probes/chase_dual_rate_d5_budget.py`（D5），证据统一写入新的扁平独立目录 `outputs/logs/review/chase_dual_rate_d4_d5_20261220/`；未改 `src/`、D1–D3 原归档或旧验收目录。D4 先过进程表扫描（27 个可解析 PID、活动冲突为空）、`check_start_conditions.py`（H1，退出 0）、批准依据留痕与产物隔离预检，然后同机串行运行规则供给和未训练快网络两臂，每臂 3000 物理步、零更新。两臂慢策略同为 H1 `mappo_fleet_best_dec_ad2_cp_seed2.pt`（SHA-256 `93cf31c2…91ee`，策略状态哈希 `60f88360…b8b0`），初始状态/观测、头位 `[4300.0, 2875.32, 1450.64]` 与第 0 步慢动作逐值一致；规则臂用真实 `RuleFastProvider`（无快参数），快网络臂用重新初始化 `FastChaseAgent`（`training_step=0`、优化器空、权重哈希 `35010db1…a727`、私有种子 20261220）经真实 `LearnedFastProvider`；每步 10 慢决策间隔、2 个跟随列事件，累计每臂慢调用 300、快回调 6000、事件 6000，并逐一校验步号、`ti=[1,2]` 中尾列顺序、请求/裁剪/解码、保护字段与事件、控制/环境/实际 ED、四类实际力形状（109/109/109/108）与有限性、provider 类型及无脚本/规则回填。规则臂 `b=1` 3155、保护事件 1610（`etcs_ebi` 576 / `etcs_permitted` 787 / `coupler_force_limit` 247），快网络臂 `b=1` 4385、保护事件 1092（`etcs_ebi` 477 / `etcs_permitted` 615）；两臂 `v_req` 越上下限均 0 次（未触发如实标注），四类实际力均有非零事件记录。D5 独立审计 NPZ 与逐步 JSON 两臂各 6000 条事件通过 `d4_evidence_audit.json`，随后校验并整体复制 D1–D3 归档 21 个文件为 `d1d3_*`（原清单 20 项无坏项，D1/D2/D3 均通过、D3 88 事件），归档命令/退出码/耗时/运行读回/逐列事件与哈希，并以 45000 步整程上限（另列 H1 YAML 31500 步）做线性外推：规则单臂 636.88/667.04 s、199.3 MB；快网络单臂 831.86/864.38 s、192.1 MB；两臂 1468.74/1531.42 s、391.4 MB（31500 步两臂 1074.18 s、275.2 MB）；仅作成本估算，不作峰值/安全/方法或整程判据。D4/D5 退出码均 0；`py_compile`、`pyflakes`、既有 22 项回归、`check_all.sh` `[GATE OK]` 与执行前后新指纹 `b91cab5d…a84fb` 核对均通过。读数见 [LOG](LOG.md#2026-12-20--双频-d4-短窗活性与-d5-归档预算)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 默认关闭双频旧路径整程复现

按负责人“验收通过，按照下一批建议开始工作”执行 [RESULT](RESULT.md) 顶部已批准的旧路径复现。新增本地编排/比对脚本 `scripts/probes/oldpath_fullroute_repro.py` 及 `run_`/`resume_oldpath_fullroute_repro_20261220.{sh,vbs}`，输出全部写入新的独立目录 `outputs/logs/review/oldpath_fullroute_repro_20261220/`；未改 `src/`、冻结权重/配置或历史参照，零训练更新、零云费用。preflight 核对受保护文档清单（`8792ee20…21a20ee9`，555 项）、配置/权重/参照文件哈希、预计划命令与历史 args 一致、`check_start_conditions.py` 三份配置均退出 0、运行时读回三份环境双频快策略关闭且 schema 无快键、配置差异仅预期键、进程/任务名/磁盘余量检查，逐项记录 §0.8.2 不适用依据；随后经 `schtasks` + VBS 以 WSL 长会话串行执行 11 条（`paired_reward_collector.py`，固定 60 km/h、`--eval-seed 0`、`--max-steps 45000`；H0 加 `--rule-only`）。每条完成即比对 `result`/`endpoint_m`/`route_end_m`/`smoke`/`args`、`intervals.json`、metadata 协议字段、轨迹 52 数组与审计 18 数组原始 zip 条目字节+CRC，并执行 H0 `env_final_ed` 零差与五条消融映射重建核对。执行中三件仅涉调度/比对器的事件（初次任务重复触发、续跑任务延时触发各在 `output_isolation` 退出未起采集；比对器两次异常分别致 H0 与 `H1_BC__chase_skip` 产物离线补比对）已修脚本、保留现场并记入 `logs/recovery_note.json`，未重跑任何一条；每次开跑前复核清单/冻结输入/源码树哈希。最终 11/11 退出 0、`all_verified`、`overall_pass=true`；墙钟 5848 s（97.5 min < 2 h），11 条逐值一致，含 H0 27394 步 `env_final_ed` 最大差 0 与 5 条消融映射与历史 validity 全等。收尾生成 `logs/final_report.json`、`logs/postrun_integrity.json`、`evidence_sha256.txt`（104 项，`4635e546…c66bf627`），复核源码树/参照/清单不变并确认无残留进程或任务。读数见 [LOG](LOG.md#2026-12-20--默认关闭双频旧路径整程复现)，交回见 [RESULT](RESULT.md)。

## 2026-12-20 · 双频配对实验 E1–E3 离线准备

按负责人批准的“E1–E3 已批准：进入配对实验准备（锁定配对实验及学习收益判据；核实专家数据、BC 初始化和留出验证方案；完成训练预算、启动条件及独立方法审查准备）；5–6 有效工时，零训练更新、零云费用，完成后一次交回”执行离线准备，未启动仿真 step、实际快 BC 拟合、训练更新、云调用或任务注册，未改 `src/`、冻结权重/归档或历史输入。修复并运行新增的本地只读准备脚本 `scripts/probes/chase_dual_rate_e1_e3_prep.py`（SHA-256 `996dc744fd7072a545e35e0596589d90c28b6e42bacad122af1c1abe7a6064ef`），证据统一写入新的独立目录 `outputs/logs/review/chase_dual_rate_e1_e3_prep_20261220/`，写入 E1 协议草案与 F/R 隔离配置、E2 专家数据/留出核对和分块表、E3 开窗清单/预算/调度草案/无结果字段的方法学设计输入及校验，以及命令、输入哈希与运行快照共 15 个文件。脚本用 `TrainFleetEnv.step` 禁用断言和离线读回记录零执行；运行前后按 `oldpath_fullroute_acceptance_20261220/protected_docs.sha256` 核对 555 项通过（基线 `4b032508…5ab59b15`），进程检查无冲突，相关既有 closer 任务保持 Disabled，无新任务。E1 完成 H1 基线克隆配置差异只许字段校验、F/R 运行时读回（`fast_policy=true`、F `supply=learned`、R `supply=rule`、零 env step）与预算/样本/判据草案（所有新阈值仍待 D1–D7 裁决，未把夹具默认值或草案当批准标准）；E2 用 H0 `eval/rule` 逐行实测 54,788 行/27,394 步、8 维观测、无 NaN、开关 18,024 行（32.90%）、目标缺失 3,150 行、顶端 374 行全在中列训练块、标签重建 0 失配，54 个连续 512 步时间块训练 43/留出 11（22,016 vs 5,378 步）且无重复/跨 split 重复，既有 H0/H1 BC 判定均 `pass=true`、`n_samples=82182`（3 个列车 agent ×27,394 步）且无快字段，登记 E2-G1..G5；E3 生成 8.0–11.0 h 两臂预算与资源边界、§0.8.2 G1 六问/G2/G3、R1–R8 演练缺口及方法学设计输入校验 `pass=true`（无结果类顶层键/禁用文本），并确认当前双臂编排缺失（E4 需求）、独立 `methodologist` 未建、closer 未为未来窗口注册。未发现需回改脚本产物的实质错误；阻塞仅为独立方法学家审查、E4 编排/演练与 owner 对待批判据的决策，均不属于本轮执行范围。当前可复验位置为证据目录 `logs/prep_run_meta.json`（`overall_prep_pass=true`）、`logs/input_hashes.json` 与 `e3_methodologist_input_check.json`；命令、读数与文件哈希见 [LOG](LOG.md)，交回见 [RESULT](RESULT.md)。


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

- 读取更新后的 `docs/logs/RESULT.md` 顶部任务、`LOG.md` 末尾指纹和 E4 终验证据；按 AGENTS 要求复核 E1–E3 草案（`methodologist_design_draft.yaml` v2、`e1_protocol_draft.json`）、E1–E3 验收/预算/清单证据、终验 `group1.json` 与 `freeze_check.json`、E1–E3/H0/H1/性能归档及 14 混改文件源码。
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
