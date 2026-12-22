---
title: 双频追距命令与证据日志
date: 2026-12-19
status: active
owner: 验收方与 DeepSeek
supersedes: null
---

# 命令与证据

按「日期 · 事项名」追加工作目录、环境、命令、退出码、关键输出及原始日志路径。只记录实际执行结果。权限见[执行轮文档白名单](../rules/README.md#执行轮文档白名单)。

## 2026-12-19 · 文档指纹

在 **WSL 仓库根目录**接手和交回时各运行一次。按交接时的工作区字节核对根契约、项目 README 和 docs 全目录，排除三份交接文档和 Python 缓存；不以 HEAD 代替交接基准。非零退出时报告差异，由验收方核对并发改动，不自行重置或更新基准。此检查只检测差异，不锁文件。

```bash
(
  set -eo pipefail
  digest=$(find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | sha256sum)
  echo "$digest"
  test "${digest%% *}" = 2ddb7d8f72b299d9323496c69df36cc2a405d6c74fc6c34095f528270ac575d2
)
```

## 2026-12-19 · 独立复验

WSL，目录 `traffic_rl_project/`，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`。下列命令退出 0，45 项通过。原交付方的测试和烟测日志在 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_B_20261219/`，与此次复跑分开计。

```bash
python -m pytest -q tests/test_fast_chase_dual_rate.py tests/test_follower_traction_handoff.py tests/test_paired_reward_collector.py --disable-warnings --tb=short
```

以下为同一解释器 `python -` 内存夹具的复现条件和输出摘要（退出 0 表示检查完成，发现下列非预期行为）。未调用训练窗口或整程评估。

| 事项 | 最小复现及定位 | 观察 |
|---|---|---|
| 模型与控制来源 | CPU，`torch.manual_seed(12)`，3 × 12 维慢观测、2 维动作、per_agent、间隔 10、dt 0.1、双跟随列。临时保存 learned 后调用普通 `MAPPOAgent.load`；再删除 `dual_rate_signature` 和 `fast_chase.model_signature`，分别加载至 learned、rule。见 `src/trainer/dual_rate.py:249–281`、`src/algorithms/mappo_agent.py:950–980`。 | 三次均接受。评估 `evaluate_decompose.py:1027–1041` 与采集器 `paired_reward_collector.py:261–278` 均按环境开关选择加载器。 |
| 供给及确定性 | `10kt_1plus0`、`long_downhill`、`loco_ed_ab`，启用快通道。rule 环境对 learned 包调用 `attach_fast_provider`；learned 环境用 `DualRateFleetInteraction(deterministic_eval=True, store_fast=False)` 对同一全零观测连续 `act`。 | 前者为 `RuleFastProvider`；后者慢动作 `array_equal=False`。只涉及该交互器，不能推断所有独立评估入口都随机。 |
| 配置 | 对上述 learned 环境调用 `registry._build_agents`，`algo_params` 指定 `critic=per_agent, fast_learning_rate=1e-5`。 | `TypeError: MAPPOAgent.__init__() got an unexpected keyword argument 'fast_learning_rate'`。 |
| 无效样本 | `FastChaseAgent(num_followers=1, device='cpu').compute_gae`，两步零奖励、`done=[0,1]`、`mask=[[1],[0]]`、`V=[[0],[v]]`。 | `v=0` 时有效步优势 0，`v=1000` 时为 999.8999549714794。 |
| 专家数据 | `rows=tile(arange(1024),2)`，8 列均为行标识，`b=rows%2, x=0`，默认 `split_fast_chase_time_blocks`。 | 512 条留出行的标识全部出现在训练集。仅为重复输入反例；旧 H1 配置 `bc_episodes: 1`，未据此断言历史数据泄漏。 |

静态核对：`src/evaluation/evaluate_decompose.py:1065–1086` 的重放只读慢动作；`src/trainer/specs/fleet_spec.py:226–232,369–394,467–474` 按事件追加且允许无快判据；`tests/test_fast_chase_dual_rate.py:614–692` 未对比恢复后的同批更新。以上三项为读码结论。

## 2026-12-19 · 返修复现与验证

工作目录 `traffic_rl_project/`，WSL，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`。日志目录 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_rework_20261219/`。

```bash
python -m pytest -q tests/test_dual_rate_rework.py --disable-warnings
# 修复前退出 1：9 failed（六项反例夹具在旧实现上暴露故障）；日志 before_fix.log
# 修复后退出 0：11 passed；日志 rework_pytest.log

python -m pytest -q tests/test_fast_chase_dual_rate.py tests/test_follower_traction_handoff.py \
  tests/test_train_env.py tests/test_fleet_decompose.py tests/test_p3_discrete_ab.py \
  tests/test_p3_ab_pair.py tests/test_fleet_bc_initial_speed.py tests/test_cover_agent_wiring.py \
  tests/test_formation_observation_schema.py tests/test_logging_metrics.py \
  tests/test_per_agent_critic.py tests/test_paired_reward_collector.py tests/test_handoff_pair.py \
  tests/test_resume.py tests/test_pilot_resume.py tests/test_mappo_train.py \
  tests/test_train_fleet_env.py --disable-warnings
# 退出 0；日志 regression_pytest.log
```

小型集成烟测与反例命令（同一解释器/目录，退出 0，保存至同一日志目录）：

- 串行/并行恢复与双频烟测：`parallel_smoke.log`（2-env 并行 `PAR OK`，学习率/载荷校验通过）、`serial_resume_smoke.log`（1 ep→resume `RUN2 OK`）。
- 采集器两臂：`collector_smoke.log`（rule/learned 5 步 smoke `rc 0`，fast telemetry 键齐全）。
- CLI 错配与重放拒绝：`cli_rejections.log`（双频 `--replay-actions` 返回 1；rule 采集器遇 learned 复合包返回 1）。
- 恢复同批更新最大差：`resume_diff.log`（慢/快 policy、value、optimizer 最大差均为 `0.0`；value_norm/training_step 一致）。
- 受检文件空白与门禁：`whitespace_check.log`（`git_rc=0 py_rc=0`）；`check_all.log`（`[GATE OK]`）。

文档指纹：接手时运行 LOG 指纹命令得到 `2ddb7d8f72b299d9323496c69df36cc2a405d6c74fc6c34095f528270ac575d2`（匹配基准）；交回前再运行时得到 `de7f7dd96edab627ac1515959feb44a800f002d4be55189494526964db4d6a55`（与基准不一致）。本轮未修改白名单外文档；期间观察到 `docs/reports/team_B_submission.md`、`docs/reports/team_A_experiments.md`、`docs/PROJECT_PIPELINE.md` 的修改时间晚于接手，按规则仅报告差异、未覆盖他人改动。

## 返修复验：独立反例

2026-12-19，验收方，WSL，`traffic_rl_project/`，`/home/chano/miniconda3/envs/traffic_rl/bin/python`。将上节两个测试文件列表合并为一次 `python -m pytest -o addopts= -q <18 个文件> --disable-warnings --tb=short`，退出 0，**186 passed in 129.04s**。原始 `before_fix.log` 末尾确有 9 个失败用例；`cli_rejections.log` 只显示返回码和普通输出，以下独立复核了实际拒绝原因。

以下均为 `python -` 临时夹具，退出 0 表示完成检查，含预期外的接受或部分写入。无生产仿真、训练窗口或整程结论。

- **正常恢复**：CPU 单线程，Torch、NumPy、Python 种子均为 115。用 `tests/test_dual_rate_rework.py` 的 `_make_bundle`、`_feed_bundle` 合成样本，更新一次后保存，原实例继续更新后取状态和动作。三种子改为 847，另建实例加载同一文件、同批更新；无手工回拨，两份 `_checkpoint_payload()` 递归核对共 923 个叶值一致，数值均有限，慢随机动作和快动作的 8 个返回字段逐值一致。GAE 用长度 7、12、19（种子同长度）的两列随机奖励、价值、逐列终止及掩码正向展开对照，最大绝对差 `4.44e-16`。
- **配置与入口**：临时复制旧 `handoff_traction_s2_20261218_100404/H1/experiment.yaml`，快开关为真，显式切换 learned/rule，设置快学习率 `1.1e-5`。经 `parse_experiment_yaml` 和 `Registry.build` 读回两臂慢优化器均 `2e-5`；learned 快优化器 `1.1e-5`，rule 无快优化器。用临时 learned 复合包，替换 `evaluation.rollout` 为只读回调并在首步前中止。双频 `--replay-actions` 明确报“只含慢动作开环流”；规则臂误载 learned 包报 `rule-supply arm cannot load a checkpoint containing fast weights`。但采集器 `--rule-only --smoke --max-steps 1 --eval-seed 2` 配匹配的 learned 包和 YAML，进入回调时 `policy(env)` 全零，`env._fast_chase_callback` 为 `LearnedFastProvider`。见 `scripts/probes/paired_reward_collector.py:220–221,261–293`。
- **异常加载**：CPU 单线程，`torch.manual_seed(21)`，每个反例用独立目标实例。对 `_make_bundle()` 的 `_checkpoint_payload()` 深拷贝，逐个变异后临时 `torch.save`，再 `dst.load(path)`；worker 用 `weights_payload()` 和 `load_weights_payload()`。每次记录两套策略首个参数张量与全局 Torch 随机状态。下表“改变”仅列实际对比过的量。

| 单项变异 | 观察 |
|---|---|
| 删除外层 `model_signature`，或删除快侧 `fast_torch_rng_state` 或 `fast_optimizer_state_dict`，或令快侧 `model_signature.v_min=NaN` | 四种均被完整加载接受 |
| 快侧 `fast_policy_state_dict` 首个张量设为 `None` | RuntimeError；慢参数、全局随机状态改变 |
| 快侧 `fast_optimizer_state_dict.param_groups=[]` 或 `fast_torch_rng_state=torch.zeros(1,dtype=torch.uint8)` | 分别 ValueError / RuntimeError；快慢参数、全局随机状态均改变 |
| worker 的快 `policy` 首张量设为 `None` 或快 `torch_rng_state` 换成同一坏值 | 均 RuntimeError；前者慢参数改变，后者快慢参数均改变 |

**重复专家轨迹**：`src/trainer/specs/fast_chase_spec.py:272–299` 把一个分区整个包装成一个签名。以下复现使用与 `fleet_spec.py:238–240` 一致的全局递增步号。仅为合成反例，不据此推定历史实验泄漏。

```python
import numpy as np
from src.trainer.specs.fast_chase_spec import split_fast_chase_time_blocks

for n in (512, 513, 1024, 1280):
    step = np.repeat(np.tile(np.arange(n), 2), 2)
    obs = np.zeros((len(step), 8), np.float32)
    obs[:, 0], obs[:, 7] = step, np.arange(len(step)) % 2
    try:
        d = split_fast_chase_time_blocks(
            obs, step % 2, (step % 7) / 7, raw_step_ids=np.arange(len(step)) // 2)
    except ValueError as exc:
        print(n, exc)
        continue
    a, b = [d[s]["obs"][::2, 0] for s in ("train", "holdout")]
    print(n, len(a), len(b), len(set(a) & set(b)))
```

实测：512 拒绝；513 返回 `1024 2 2`；1024 返回 `1536 512 512`；1280 返回 `2048 512 512`。后三项的留出步全部出现在训练集。

## 交接指纹：逐文件核对

2026-12-19，验收方。前轮接手、交回、复验三次总指纹不同。核实计划已有负责人排期、两份团队文档在工作区；前轮无逐文件快照，不能从总指纹或时间戳确定改动者。原记录保留。以下 **555 个文件的交接快照** 用于本轮接手和交回，取代页首历史命令。WSL 仓库根执行；先核对清单本身，再比较文件列表和每个文件内容。输出差异时只报告，勿重置、覆盖或自行更新清单。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/handoff_traction_20261218/chase_dual_rate_recheck_20261219/protected_docs.sha256
  echo "873840474ab24007ae71d77dc09623a04ad32b59fe8734d8bf35f7555c475ca4  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-19 · 双频返修第二轮

工作目录 `traffic_rl_project/`，WSL，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`。本节日志目录 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_rework_20261219/`。

```bash
# 修复前复现：退出 1，18 failed（20 项夹具中 2 项旧实现已满足）
python -m pytest -q tests/test_dual_rate_rework2.py --disable-warnings > before_fix2.log 2>&1
# 修复后：退出 0，20 passed
python -m pytest -q tests/test_dual_rate_rework2.py --disable-warnings > rework2_pytest.log 2>&1
# 19 个文件合并回归（前轮 18 文件 + 本轮新增夹具）：退出 0
python -m pytest -q tests/test_fast_chase_dual_rate.py tests/test_dual_rate_rework.py \
  tests/test_dual_rate_rework2.py tests/test_follower_traction_handoff.py tests/test_train_env.py \
  tests/test_fleet_decompose.py tests/test_p3_discrete_ab.py tests/test_p3_ab_pair.py \
  tests/test_fleet_bc_initial_speed.py tests/test_cover_agent_wiring.py \
  tests/test_formation_observation_schema.py tests/test_logging_metrics.py \
  tests/test_per_agent_critic.py tests/test_paired_reward_collector.py tests/test_handoff_pair.py \
  tests/test_resume.py tests/test_pilot_resume.py tests/test_mappo_train.py \
  tests/test_train_fleet_env.py --disable-warnings > regression_and_rework_pytest.log 2>&1
```

- 入口测试：临时夹具调 `scripts/probes/paired_reward_collector.py` 四次（`verify_rework2_cli.py`，日志 `rule_only_cli.log`）：learned YAML+learned 包+`--rule-only` 返回 1，原因写入中断标记且含 `--rule-only`/`learned`；纯旧规则路径、显式 rule 臂 `--rule-only`、正常 learned 均返回 0 并产出轨迹。
- 烟测与恢复最大差：`parallel_smoke.log`、`serial_resume_smoke.log`、`collector_smoke.log` 通过；`resume_diff.log` 各模型/优化器最大差 `0.0`。
- 文档逐文件清单：`manifest_check.log` 记录清单自身 SHA-256 `OK` 且 555 个受保护文件 `diff` 返回 0。
- 门禁与空白：`check_all.log` 为 `[GATE OK]`；`whitespace_check.log` 记录 `git_rc=0 py_rc=0`。

## 2026-12-19 · 检查点恢复独立复核

验收方，WSL `traffic_rl_project/`，`/home/chano/miniconda3/envs/traffic_rl/bin/python`，PyTorch 2.5.1+cu121，本机 CPU 单线程和 CUDA。核对 `before_fix2.log` 末尾 18 个失败用例、`rule_only_cli.log` 的明确拒绝原因及三个正常入口，按上方「交接指纹：逐文件核对」实跑，清单自身及 555 个文件一致，退出 0。

**可重复的故障**（仅内存合成样本与临时文件，未开启实验窗口）：

- 正常 CUDA 保存再读：learned 报 `TypeError: RNG state must be a torch.ByteTensor`，目标慢策略首参数已改变。`fast_chase_agent.py:171,740–741,778–779` 的私有生成器在 CPU，校验将状态转到 CPU，但写入时又使用按 CUDA 映射的原张量。rule 复合包读回成功，但改变 CUDA 种子后不能恢复原 CUDA 随机流，下一慢动作不同。`mappo_agent.py:524–525,945–950` 的慢采样在策略设备上，存档只见全局 CPU Torch 状态。结论仅限本机同设备恢复。
- CPU 合成更新一次后，慢/快 Adam 分别有 26/16 项参数状态。旧反例（快随机状态损坏、首权重为 None、空参数组）均在写入前拒绝。快 Adam 首项 `exp_avg` 换成长度 3 张量时，加载成功，到下一合成更新才出现 3 与 8 的维度错误；填 NaN 后更新产生非有限参数。`base_agent.py:56–78` 的临时 Adam 能读入字典不代表动量可用。快权重首元素 NaN 在复合包和 worker 均被接受，确定性 `v_req_mps` 非有限。
- `weights_only=True` 仍读取 `fast_training_step`。设为 None 时加载报错，目标慢权重已改变。仅权重模式应忽略训练计数；恢复完整训练状态才需要该字段。正常 CPU 恢复、仅权重与旧慢包正例可加载。

**复跑命令**：在上述目录，用项目 Python 执行整段。每项独立检查；退出 1 表示至少有一项未过。合成更新复用上一轮夹具。不得把 CUDA 不可用当成通过。

```bash
/home/chano/miniconda3/envs/traffic_rl/bin/python - <<'PY'
import copy, tempfile, runpy, random
from pathlib import Path
import numpy as np
import torch
from src.algorithms.fast_chase_agent import FastChaseAgent
from src.algorithms.mappo_agent import MAPPOAgent
from src.trainer.dual_rate import DualRateFleetAgent

torch.set_num_threads(1)
torch.manual_seed(41)
np.random.seed(41)
random.seed(41)
helpers = runpy.run_path("tests/test_dual_rate_rework2.py")
feed = runpy.run_path("tests/test_dual_rate_rework.py")["_feed_bundle"]

def updated():
    agent = helpers["_bundle"]()
    feed(agent)
    agent.slow.update()
    agent.fast.update()
    return agent

def cuda_bundle(arm):
    slow = MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                      device="cuda", critic="per_agent", decision_interval=10,
                      physics_dt=0.1)
    fast = FastChaseAgent(num_followers=2, device="cuda") if arm == "learned" else None
    return DualRateFleetAgent(slow, fast, arm)

def cuda_roundtrip(arm, path):
    assert torch.cuda.is_available(), "CUDA unavailable"
    torch.manual_seed(27)
    a, b = cuda_bundle(arm), cuda_bundle(arm)
    a.save(path)
    state = torch.cuda.get_rng_state().clone()
    obs = np.ones(36, np.float32)
    expected = a.slow.select_actions(obs)[0]
    if a.fast:
        fast_z = a.fast.act(np.ones((2, 8), np.float32))["z"]
    torch.cuda.manual_seed(849)
    b.load(path)
    assert torch.equal(state, torch.cuda.get_rng_state()), "CUDA RNG not restored"
    assert np.array_equal(expected, b.slow.select_actions(obs)[0]), "slow action drift"
    if b.fast:
        assert np.array_equal(fast_z, b.fast.act(np.ones((2, 8), np.float32))["z"])

def cpu_check(case, path):
    src, dst = updated(), updated()
    worker = case == "worker_nan"
    ck = copy.deepcopy(src.weights_payload() if worker else src._checkpoint_payload())
    f = ck["fast" if worker else "fast_chase"]
    if case in ("moment_shape", "moment_nan"):
        item = next(iter(f["fast_optimizer_state_dict"]["state"].values()))
        if case == "moment_shape":
            item["exp_avg"] = torch.zeros(3)
        else:
            item["exp_avg"].fill_(float("nan"))
    elif case == "weights_only":
        f["fast_training_step"] = None
        torch.save(ck, path)
        dst = helpers["_bundle"]()
        dst.load(path, weights_only=True)
        for side in ("slow", "fast"):
            a, b = getattr(src, side), getattr(dst, side)
            helpers["_equal_nested"](a.policy.state_dict(), b.policy.state_dict())
            assert b.training_step == 0 and not b.optimizer.state
        return
    else:
        sd = f["policy" if worker else "fast_policy_state_dict"]
        next(iter(sd.values())).flatten()[0] = float("nan")
    before = helpers["_capture"](dst)
    fast_before = helpers["_capture_fast"](dst)
    if not worker:
        torch.save(ck, path)
    try:
        dst.load_weights_payload(ck) if worker else dst.load(path)
    except (ValueError, RuntimeError, TypeError):
        helpers["_assert_bundle_unchanged"](before, fast_before, dst)
    else:
        raise AssertionError("invalid state accepted")

failed = []
with tempfile.TemporaryDirectory() as tmp:
    for case in ("rule", "learned", "moment_shape", "moment_nan",
                 "policy_nan", "worker_nan", "weights_only"):
        try:
            check = cuda_roundtrip if case in ("rule", "learned") else cpu_check
            check(case, str(Path(tmp) / (case + ".pt")))
            print(case, "PASS")
        except Exception as error:
            failed.append(case)
            print(case, "FAIL", repr(error))
raise SystemExit(int(bool(failed)))
PY
```

**验收方实跑回执**：上段整段运行退出 1，`rule` 随机状态不一致，`learned` 报 ByteTensor 类型错误，`moment_shape`、`moment_nan`、`policy_nan`、`worker_nan` 均接受了非法状态，`weights_only` 报 `int(None)`。对照回归为「双频返修第二轮」所列 19 文件，在 WSL 的项目 Python 下加 `OMP_NUM_THREADS=1 MKL_NUM_THREADS=1` 和 pytest 参数 `-o addopts= --tb=short`，退出 0，`206 passed in 214.20s`。测试集合不同，七项未计入 206。

## 2026-12-19 · 检查点恢复返修

工作目录 `traffic_rl_project/`，WSL，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`，PyTorch 2.5.1+cu121，本机 CPU 与 CUDA（`torch.cuda.is_available()=True`）。开工与交回各运行上级「交接指纹：逐文件核对」的 555 文件清单，清单自身 SHA-256 `OK`、逐文件 `diff` 无输出，退出 0。本轮不新建输出证据目录，原始输出摘要如下。

```bash
# 接手/交回清单核对（WSL 仓库根）：555 文件一致，退出 0
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/handoff_traction_20261218/chase_dual_rate_recheck_20261219/protected_docs.sha256
  echo "873840474ab24007ae71d77dc09623a04ad32b59fe8734d8bf35f7555c475ca4  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
# 工前复现七用例（将上方「检查点恢复独立复核」代码段原样写入会话临时脚本运行）：
# 退出 1；输出：
# rule FAIL AssertionError('CUDA RNG not restored')
# learned FAIL TypeError('RNG state must be a torch.ByteTensor')
# moment_shape FAIL AssertionError('invalid state accepted')
# moment_nan FAIL AssertionError('invalid state accepted')
# policy_nan FAIL AssertionError('invalid state accepted')
# worker_nan FAIL AssertionError('invalid state accepted')
# weights_only FAIL TypeError("int() argument must be a string, a bytes-like object or a real number, not 'NoneType'")
# 新增回归在旧实现上：退出 1，14 failed / 1 passed in 33.38s
python -m pytest -o addopts= -q tests/test_dual_rate_rework3.py --disable-warnings --tb=short
# 修复后七用例：退出 0；输出：
# rule PASS
# learned PASS
# moment_shape PASS
# moment_nan PASS
# policy_nan PASS
# worker_nan PASS
# weights_only PASS
# 修复后新增回归：退出 0，15 passed in 29.55s
python -m pytest -o addopts= -q tests/test_dual_rate_rework3.py --disable-warnings --tb=short
# 原 19 文件 206 项加新增回归，OMP_NUM_THREADS=1 MKL_NUM_THREADS=1：退出 0，221 passed in 174.88s
python -m pytest -o addopts= -q tests/test_fast_chase_dual_rate.py tests/test_dual_rate_rework.py \
  tests/test_dual_rate_rework2.py tests/test_dual_rate_rework3.py \
  tests/test_follower_traction_handoff.py tests/test_train_env.py tests/test_fleet_decompose.py \
  tests/test_p3_discrete_ab.py tests/test_p3_ab_pair.py tests/test_fleet_bc_initial_speed.py \
  tests/test_cover_agent_wiring.py tests/test_formation_observation_schema.py \
  tests/test_logging_metrics.py tests/test_per_agent_critic.py tests/test_paired_reward_collector.py \
  tests/test_handoff_pair.py tests/test_resume.py tests/test_pilot_resume.py \
  tests/test_mappo_train.py tests/test_train_fleet_env.py --disable-warnings --tb=short
# 项目门禁：退出 0，末行 [GATE OK] 全部守卫通过
bash scripts/check_all.sh
# 空白与 diff 检查：均退出 0，git diff --check 无输出，5 个改动/新增文件 trailing whitespace issues: 0
```

- 新增测试名：`test_cuda_roundtrip_restores_device_and_private_rng`（CUDA，rule/learned）、`test_corrupt_optimizer_momentum_rejected_atomically`（CPU，快慢 Adam 形状/NaN）、`test_nonfinite_weights_rejected_atomically`（CPU，快慢策略/价值与 worker）、`test_weights_only_ignores_invalid_training_counts_but_full_rejects`（CPU）、`test_initial_package_without_momentum_is_valid_and_loadable`（CPU）、`test_cuda_corrupt_rng_state_rejected_atomically`（CUDA）。
- 清单核对输出：`protected_docs.sha256: OK`；`diff` 无输出（555 个受保护文件逐项一致）。门禁输出末行：`[GATE OK] 全部守卫通过`。

## 2026-12-20 · 双频实现验收

验收方独立复跑，WSL `traffic_rl_project/`，PyTorch 2.5.1+cu121，本机 CPU 与 RTX 4050 Laptop GPU。交回时旧清单自身及 555 个受保护文件全部一致。上节交付记录是摘要，未按要求另存修复前后完整日志。原七个故障有验收方前轮实跑记录；本次另存当前版本输出，未倒填改前日志。

证据目录 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_acceptance_20261220/`。下列命令均退出 0：

| 命令或复跑入口 | 结果 | 证据目录内文件 |
|---|---|---|
| 原样执行本页「检查点恢复独立复核」的七用例代码块 | 七项全部 PASS，含 CUDA 两臂；该组与 pytest 覆盖重叠，不累加 | `independent7.log` |
| 用项目 Python 执行上节 20 文件合并 pytest 命令，`OMP_NUM_THREADS=1 MKL_NUM_THREADS=1` | `221 passed in 100.77s` | `regression221.log` |
| 同环境单独跑 `python -m pytest -o addopts= -q tests/test_checkpoint_protocol.py --disable-warnings --tb=short` | `6 passed in 7.65s`，含旧裸包和共享基类 | `protocol.log` |
| 下方合成恢复核对 | CPU、CUDA 各自逐值一致；另在 CPU 上读入 CUDA 存档，快慢策略及价值网络四套权重一致 | `synthetic_resume.py.txt`、`resume.log` |

合成恢复：种子 71，快私有种子 31，批量 2，单轮更新。先更新一次并采样再保存，连续分支再采样、更新和采样；改全局种子为 981 后新建实例，加载后走同样步骤，不手工回拨。比较加载时及第二次更新后的完整复合包、两次随机动作和损失；慢、快 Adam 分别有 26、16 项参数状态，设备内最大差均为 0。未比较不同设备的训练数值，未做生产续训。

```bash
audit=outputs/logs/review/handoff_traction_20261218/chase_dual_rate_acceptance_20261220
sha256sum -c "$audit/checked_files.sha256"
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 /home/chano/miniconda3/envs/traffic_rl/bin/python - < "$audit/synthetic_resume.py.txt"
```

**下一次交接指纹**：验收方同步计划后，与旧快照相比只有 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 变化。以下为新基准，WSL 仓库根目录执行；旧清单只用于追溯。差异只报告，执行方不更新基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/handoff_traction_20261218/chase_dual_rate_acceptance_20261220/protected_docs.sha256
  echo "ee25b7beafbc400031435f8c78cf3d82bce0c56ef51ecdf46ff13445ad5fc0a6  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-20 · 双频 D1–D3 本地探针

工作目录 `traffic_rl_project/`，WSL，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`，PyTorch 2.5.1+cu121，本机 CPU 与 CUDA（`torch.cuda.is_available()=True`）。按本轮批准只执行 D1–D3 本地探针；不执行 D4/D5、训练、整程评估、真实 BC 拟合、云资源或提交推送；未改 `src/`，未新建输出目录，只新增探针脚本并写白名单三份文档。

```bash
# 会话临时输出路径，仓内不保留输出文件
python scripts/probes/chase_dual_rate_d_probe.py \
  --out /mnt/c/Users/chano/AppData/Local/Temp/opencode/d_probe.json
# 退出 0；overall_pass=true（D1/D2/D3 全通过）
python -m py_compile scripts/probes/chase_dual_rate_d_probe.py
# 退出 0
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m pytest -o addopts= -q \
  tests/test_fast_chase_dual_rate.py tests/test_dual_rate_rework.py \
  tests/test_dual_rate_rework2.py tests/test_dual_rate_rework3.py \
  tests/test_follower_traction_handoff.py tests/test_train_env.py tests/test_fleet_decompose.py \
  tests/test_p3_discrete_ab.py tests/test_p3_ab_pair.py tests/test_fleet_bc_initial_speed.py \
  tests/test_cover_agent_wiring.py tests/test_formation_observation_schema.py \
  tests/test_logging_metrics.py tests/test_per_agent_critic.py tests/test_paired_reward_collector.py \
  tests/test_handoff_pair.py tests/test_resume.py tests/test_pilot_resume.py \
  tests/test_mappo_train.py tests/test_train_fleet_env.py --disable-warnings --tb=short
# 退出 0；221 passed in 98.31s
bash scripts/check_all.sh
# 退出 0；末行 [GATE OK] 全部守卫通过
# 新基线 555 文件清单（WSL 仓库根，清单哈希 ee25b7be...）：清单自身 OK，diff 无输出，退出 0
```

**D1 读数**：16 个输入文件 SHA-256 已记录（下表）。`parse_experiment_yaml` 读回 `num_trains=3`、`decision_interval=10`、`v_min=11.111`、`v_max=20.833333333333332`（40/75 km/h）、`target_speed` 派生 57.5 km/h、YAML 无快策略键且默认关闭；显式开启规则供给的环境读回 `follower_chase_fast_policy=True`、`follower_chase_fast_supply='rule'`、`observation_schema.follower_chase_fast_obs_dim=8`。`scripts/check_start_conditions.py --experiment configs/experiments/formation_ed_ab_3train_1plus108.yaml` 退出 0、末行 `[PASS] 起点口径链一致`。§0.8.2 G1 不适用（非训练窗、0 更新、无整程、无云；正式训练窗仍须过闸）；执行闸记录在跑训练/探针进程为空，训练/整程/云授权标志均为 false。

**D2 读数**：生产 YAML `env_cfg`（`max_steps=4`、`record_ed_audit=True`）对照默认无快键与显式 `follower_chase_fast_policy=False`：schema 均无 `follower_chase_fast_policy`/`follower_chase_fast_supply` 键，info 均无 `fast_chase_events`；reset 观测最大差 `0.0`，4 个原始步的观测/奖励/执行动作/审计最大差全部 `0.0`。

**D3 读数（生产配置脚本化快请求 4 步）**：

| 原始步 | 跟随列 | b | v_req_mps → 钳后 | coord_vmin_adj | decoded_v_bound_min | safety_events | actions_modified |
|---:|---:|---:|---|---:|---:|---|---|
| 0 | 1 | 0 | 15.0（关） | 0.0067 | 0.0067 | etcs_ebi | true |
| 0 | 2 | 0 | 15.0（关） | -0.0459 | -0.0459 | etcs_ebi | true |
| 1 | 1 | 1 | 25.8333 → 20.8333 | -0.0203 | 9.7223 | etcs_permitted | true |
| 1 | 2 | 1 | 25.8333 → 20.8333 | 0.0069 | 9.7223 | etcs_permitted | true |
| 2 | 1 | 1 | 16.111 → 16.111 | -0.0161 | 5.0 | etcs_permitted | true |
| 2 | 2 | 1 | 16.111 → 16.111 | 0.0145 | 5.0 | [] | false |
| 3 | 1 | 0 | 15.0（关） | -0.0143 | -0.0143 | etcs_permitted | true |
| 3 | 2 | 0 | 15.0（关） | -0.0139 | -0.0139 | etcs_permitted | true |

- 列序每步 `ti=[1,2]`；全部 8 事件解码公式吻合；`b=0` 负 coord 原样保留；`b=1` 超上限钳到 `v_max−v_min=9.7223`；改幅到 16.111 后解码 5.0；下一步 `b=0` 立即撤销回 coord。
- 同状态配对 `b=0` vs `b=1`（常量 `v_req=v_max`，2 步）：step0 后观测逐值相同；step1 ti1 在相同状态下 `controller_final_ed` `[1.0]`（关）vs `[0.0]`（开），`actual_loco_ed` `[1.0]` vs `[0.75]`，两侧安全事件均 `etcs_permitted`——请求改变控制器并到达实际出力，同时安全层保留最终修正权。安全层例子：step0 ti2 `env_final_ed=[0.0]` 在 `etcs_ebi` 下实际 `actual_loco_ed=[1.0]`；脚本化 step2 ti2 实际牵引力最大 2698.48 N、空气力最大 797.10 N，力字段全部有限。
- 规则 chase 禁用/无 fallback：快策略 `b=0` 4 步与 `follower_chase_lift_ablation=True` 的观测/奖励/执行动作/审计最大差均为 `0.0`；缺 provider 抛 `RuntimeError: ... no rule fallback is allowed`；provider 缺 `b/v_req_mps` 抛 `ValueError: ... missing required field(s) b/v_req_mps`。
- 双频采样 `n=1/9/10/11`：慢决策 `ceil(n/10)`、慢样本行 `3×ceil(n/10)`、快样本行 `2n`（每条快样本形状 `[2,8]`）、末步 done、慢/快奖励和均等于原始步奖励和；`log_prob` 重算最大差 `0.0`，关步占位 z 不影响 log_prob（差 `0.0`），掩码行价值扰动对有效行优势/回报最大差 `0.0` 且掩码行优势 `0.0`；learned 事件 `ti=[1,2]`、事件 log_prob 重算差 `0.0`。
- 串并行/评估/恢复：固定慢动作流 5 步，worker 与串行 fast buffer 均 5 条、最大差 `0.0`；确定性评估重复调用动作/价值/log_prob 逐值一致且全局与快私有 RNG 状态均不变；不同种子新实例载入复合包后下一慢动作、快 `b/z/log_prob` 与归一化计数一致。

**D1 输入 SHA-256**：

```
6224f8c7c8a8da702f20f12c666c736abaad9f9fd9427dce404bd3aa64220058  src/environments/train_fleet_env.py
fc3e332746969530967f2759c54346a2e92cfbde9d2b80a7dc3c1c64dda3a91c  src/trainer/dual_rate.py
2ba2474698f287d9f5015b97c7c282b52c3c0e22d2a8d92b110e0363db74f378  src/algorithms/fast_chase_agent.py
d357f64c8f3776fb75ed4a98f3cf820678ffcc1f8d990d08c440e03dd25d02b6  src/algorithms/mappo_agent.py
60859504c72047c893af7bdfc4f5a966f6e9fd8c62c5ab59a3ddf0d4a04e31bd  src/algorithms/base_agent.py
90ede55245f94860b6edabe2af46f6c44d17f673b45272268cab20ef39634bcd  src/trainer/specs/fast_chase_spec.py
72b2a785953e1af2e781d8f81668e2cee850b93962356d7a539f99cdd06ae89d  src/trainer/parallel_rollout.py
fbd35243311393a626386c37eba48964ce1213025bffbd3143910a52d3ab9417  src/trainer/train_runner.py
a48bc53c2c6955f11b89cce289a05f73ed0eda4deb679353c64a80b45de53b46  src/evaluation/evaluate_decompose.py
9510c92889ec4aab2c21106cc3942675c645eea126f7756be00134a9c57a37cf  scripts/probes/paired_reward_collector.py
0b5f43a94c7b09ae209779c981c3268c9c7e0017ecf00ac10b43f43edc19f393  scripts/probes/chase_dual_rate_d_probe.py
f4961f8baed79d9574ce9bb12e259975899908b77dc617b0d7a2378d9c35f684  configs/experiments/formation_ed_ab_3train_1plus108.yaml
68383221b70378cc952fa2fa0f7cced4da08c750b122acb1d478fb6825429575  tests/test_fast_chase_dual_rate.py
6d8baff20dd0d79f1cbd94d7fc0b09c2048377fba5b2fa289c6a19503b0ed603  tests/test_dual_rate_rework.py
26394d83ee50e78049d6996fa9b03df2e36883fc60fad6664ae4e5363ad3407d  tests/test_dual_rate_rework2.py
b3953bec861c3a1bb13e4c28e380fdc0de111b4f73b69271e18ff063b5dda74b  tests/test_dual_rate_rework3.py
```

**边界**：以上为短本地探针读数，不作峰值/安全、整程或训练判据；D4 短窗、D5 归档/故障分流/整程预算未执行；正式训练窗前仍缺独立 `methodologist`。

## 2026-12-20 · 双频控制权探针复核

验收方只读核查现有交付物，并用模拟数据检验比较器、配对判断和入口分流。未启动实际 D 探针、仿真或训练。原始临时文件已逐字节复制到 `outputs/logs/review/handoff_traction_20261218/chase_dual_rate_d_review_20261220/`：`d_probe.json`（SHA-256 `890497785ea370b3dbbe4086bb7278750e1cc039fea4dfc0cebdbe8a53dfccea`）、`d_probe_stdout.log`（UTF-16，起点检查中文行乱码，以 JSON 为准）。`offline_negative_checks.json` 为本次模拟反例结果，不能当作列车实测数据。

- **来源**：Windows Python `hashlib.sha256` 对照 JSON 与上节 16 项清单，工作区逐项一致；B 验收 22 项文件及证据、555 项文档清单一致。H1 原配置 `outputs/checkpoints/formation_10kt_1plus108/handoff_traction_s2_20261218_100404/H1/experiment.yaml` 的 SHA-256 为 `591b58ec982694a95a4f33456e6e5c7cf3939db2b8a7c74453a963b650bdda4b`。该配置含 `follower_traction_handoff: true`。`chase_dual_rate_d_probe.py:45,74–78,343–350,453–474` 取通用主配置，未传此键；`train_fleet_env.py:619–620,2512–2536` 缺省为关，保留规则补发路径。原报告没有 H1 实例属性读回。
- **复算**：按 `step,ti` 检查 4 步 8 事件及 `b=0` 保留、`b=1` 钳位后取最大值，解码最大差 0；1/9/10/11 步的快慢样本计数和末步终止相符，分支奖励和与原始和的最大差 0。D2 只有两种关闭写法的差值摘要，无法从原始数组重算。
- **配对读数**：`paired_control_probe` 两臂从 step 0 就分别常关、常开；step 0 中列控制器请求已为 1 和 0。step 1 中列 `actual_loco_ed` 为 1 与 0.75，这是送入物理的电制动比例（`train_env.py:787–790,818–820`），不是牛顿值。8 条配对事件的牵引力最大绝对值全部为 0，均未保存电制动力。该步中列空气制动力最大绝对值分别为 811.518 和 811.188 N，前缀不同，不能归因于当步单一请求。2698.482 N 属于另一次 `scripted_control_probe` 的 step 2 尾列，慢动作为零，控制器 ED 为 0，环境 ED 为 −0.005444975；与旧规则注入路径相符。
- **判定器反例**：WSL 项目 Python 用 `ast.parse` 仅取探针的 `_flatten_values`、`_max_diff`、`_force_max`、`_run_paired_control_probe`、`main`，不导入或运行真实环境。分别比较 `[NaN]` 与 `[1.0]`、全零 `(2,2)` 与 `(4,)`、两侧 `None`，均返回 `equal=true`、最大差 0。将配对记录送入模拟环境，保留指令与安全事件，固定观测相同，双方每条记录的牵引、电制动、空气力均为 `[0]、[0]、[100] N`，配对六项仍全真。用三个记录调用的替身依次返回 `pass=False/True/True`，入口返回 1，但实际调用序列仍为 D1、D2、D3。离线脚本第一次漏导入 Torch，补齐后退出 0，以上为成功执行的结果。
- **授权核对**：交付方回执称已获批。现行 ADR-132 与计划仅载 B 授权，脚本 `main` 的 `approved` 是固定字符串，不能据此认定已获授权。补验待负责人确认。

## 2026-12-20 · 双频 D1–D3 补验

工作目录 `traffic_rl_project/`，WSL，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`，PyTorch 2.5.1+cu121，本机 CPU 与 CUDA。按更新后的 [RESULT](RESULT.md)「待确认的补验清单」1–4 重新执行 D1–D3 本地补验；不执行 D4/D5、真实 BC 拟合、训练、整程或云资源。保留验收方离线反例为负测，新增 `tests/test_chase_dual_rate_d_probe.py`。

```bash
# 独立证据目录：outputs/logs/review/chase_dual_rate_d_supplement_20261220/
# 其中 command.txt 记录完整命令（--approval-basis 为负责人 2026-12-20 指示，
# --legacy-env-path 为从 git HEAD 提取的旧路径参考包装，
#  --evidence-dir 为该目录）
/home/chano/miniconda3/envs/traffic_rl/bin/python scripts/probes/chase_dual_rate_d_probe.py \
  --approval-basis "owner 2026-12-20 指示：未通过，文档已更新，重新执行；补验范围按 docs/logs/RESULT.md「待确认的补验清单」1–4（仅 D1–D3 本地探针与对应测试，不授权 D4/D5、训练、整程、BC 拟合或云资源）" \
  --legacy-env-path outputs/logs/review/chase_dual_rate_d_supplement_20261220/reference_train_fleet_env_83b2b53.py \
  --evidence-dir outputs/logs/review/chase_dual_rate_d_supplement_20261220
# 退出 0；evidence_dir/exit_code.txt 内容 0；probe_stdout.log 汇总 overall_pass=true
python -m py_compile scripts/probes/chase_dual_rate_d_probe.py
# 退出 0
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m pytest -o addopts= -q \
  tests/test_fast_chase_dual_rate.py tests/test_dual_rate_rework.py \
  tests/test_dual_rate_rework2.py tests/test_dual_rate_rework3.py \
  tests/test_chase_dual_rate_d_probe.py tests/test_follower_traction_handoff.py \
  tests/test_train_env.py tests/test_fleet_decompose.py tests/test_p3_discrete_ab.py \
  tests/test_p3_ab_pair.py tests/test_fleet_bc_initial_speed.py \
  tests/test_cover_agent_wiring.py tests/test_formation_observation_schema.py \
  tests/test_logging_metrics.py tests/test_per_agent_critic.py \
  tests/test_paired_reward_collector.py tests/test_handoff_pair.py tests/test_resume.py \
  tests/test_pilot_resume.py tests/test_mappo_train.py tests/test_train_fleet_env.py \
  --disable-warnings --tb=short
# 退出 0；232 passed in 109.86s（含新增负测 11 passed）
bash scripts/check_all.sh
# 退出 0；[GATE OK]
# 新基线受保护文档清单（清单哈希 ee25b7be...）：清单自身 OK、diff 无输出、退出 0
```

- 关键哈希：H1 `experiment.yaml` `591b58ec982694a95a4f33456e6e5c7cf3939db2b8a7c74453a963b650bdda4b`；探针脚本 `2387af8caf61fe69227bf72a14ea893a60d8b2d1efa2249f8f3689a371713cf1`；新增负测 `d385e253930d6f8e02b80d988ce45531d95dcc94ff8550efbf406dc60370feb9`；旧路径参考文件 `e1494e63ca97425ab96ceca9f0cb8350c6a4605711731c8397f0838b339306df`（git HEAD `83b2b53eb754cd7091a7b5fd9cd097f4b3bd6454` 的 `train_fleet_env.py`）；证据清单 `evidence_sha256.txt` 自身 SHA-256 `1399c01384f5e0305296b78fc9d1620dbe6eede71302bd2be4655726708be87d`（20 个文件逐项校验通过）。
- **D1**：从 H1 派生 learned/rule 两版配置，差异均只有新增 `follower_chase_fast_policy=true` 与 `follower_chase_fast_supply`；运行时读回 `follower_traction_handoff=True`、`follower_chase_fast_policy=True`、learned/rule 供给、观测维度 8 及 8 字段/单位/时序/位置变换、`v_min=11.111 m/s`、`v_max=20.8333 m/s`（75.0/39.9996 km/h）、`num_trains=3`、`decision_interval=10`、`formation_relative_speed_obs=False`。真实 `LearnedFastProvider` 与 `RuleFastProvider` 回调均挂载读回成功。`check_start_conditions.py` 对 H1 退出 0 `[PASS]`。记录调用方批准依据；脚本无硬编码批准字段。进程检查可用、无冲突；`tests/test_chase_dual_rate_d_probe.py` 锁定 D1 失败、进程检查不可用或冲突时 `skipped_stages=['D2','D3']` 且 D2/D3 调用次数为 0。
- **D2**：三臂（默认省略快键、显式关闭、旧路径参考包装）在 H1 配置、固定零动作、4 步下的 reset 观测/状态与每步观测/奖励/执行动作/审计/状态均逐值一致（严格比较器首个差异为空）；原始数组写入 `d2_raw_records.json` 与 `d2_raw_arrays.npz`，逐字段比较与首个差异写入 `d2_result_and_first_diffs.json`。旧路径参考与新闻两臂导入同一套当前物理/控制/安全模块（各模块哈希见 `d2_result_and_first_diffs.json.legacy_reference.physics_sha256`）。严格比较器负测对 NaN vs 1、NaN vs NaN、Inf vs Inf、形状不符、None vs None、空数组、空列表、缺失键、审计结构不一致均判 `equal=false` 并记录首个差异；新增 pytest 负测覆盖同组反例。
- **D3（H1 固定前缀单点分叉；原始逐事件见 `d3_events.json`，配对差含完整 N 数组见 `d3_pairs.json`）**：

| 场景 | 分叉点（列/步骤）与请求差 | 解码下界差 | 控制器/环境/实际 ED | 原始力配对差（max abs, N） | 判定层 |
|---|---|---|---:|---|---|
| 开 | ti1 / step3：off → on `v_req=16.111` | `0.000762→5.0`（差 4.999） | `1.0→0.389812`（差 0.610188） | 电制动力首项 `-500754.62→-194409.80`，差 306344.83；空气力 0.767；断面力 531226.44；牵引力 0 | 到达物理输入与实际力 |
| 改幅 | ti1 / step3：on 16.111 → on 20.8333 | `5.0→9.7223`（差 4.722） | `0.389812→0`（差 0.389812） | 电制动力 194409.80；空气力 0.697；断面力 430005.36；牵引力 0 | 到达物理输入与实际力 |
| 撤销 | ti1 / step3：on 16.111 → off | `5.0→-0.01434`（差 5.014） | `0.75→1.0`（差 0.25） | 电制动力 125481.37；空气力 0.408；断面力 411096.16；牵引力 0 | 到达物理输入与实际力（双方 `etcs_permitted` 修正后） |
| 保护否决 | ti1 / step1：on 16.111 → on 20.8333 | `5.0→9.7223`（差 4.722） | 控制器/环境指令差 `0.601559→0`；实际 ED 均 `0.75` | 电/空/牵/车钩力全 0 | `etcs_permitted` 安全层将两臂都钳到 0.75，差异被安全层抵消 |
| 尾列控制点 | ti2 / step3：off → on 16.111 | `0.006046→5.0`（差 4.994） | 控制器/环境/实际 ED 均不变（0/0/0.75） | 全 0 | 控制器输出前已抵消 |

- D3 各场景分叉前 reset 观测、状态、控制器历史、全局 torch/numpy/python RNG 状态与分叉前全部事件逐值一致；受控列分叉控制点观测（`obs`/`obs_detail`/`coord_vmin_adj`）一致；请求表仅在指定 `(step,ti)` 单点不同；所有事件含完整非空有限的原值字段（`controller_*`、`env_final_*`、`actual_loco_ed`、`actions_modified`、`safety_events`、`actual_tractive_n`、`actual_ed_n`、`actual_air_n`、`actual_coupler_interface_n`）。牵引力在固定零慢动作下两臂均为 0：H1 牵引 handoff 需要慢策略负 `ed_mod`，本探针不要求快策略越过 H1 产生牵引；H1 下快请求已实际改变电制动力/空气力/断面力原始 N 值。脚本注入在事件中标注 `scripted_injection`；真实快网络为无已训练快权重时的可复现随机初始化 `FastChaseAgent`（seed `20261220`，未训练，权重 SHA-256 `ac5c6d26b370aca7d3d830f706594914162557ec5c8d898a2f1d6b7026313c9a`），经 `LearnedFastProvider` 产出 8 条完整事件并含 log_prob/二值开关；`RuleFastProvider` 产出 8 条事件，与专家标签最大差 0。
- D3 其余机制检查：`n=1/9/10/11` 慢决策/慢样本行/快样本行计数、末步 done 与奖励和一致；`log_prob` 重算差 0、关步占位无关、GAE 掩码行扰动不影响有效行（差 0）；串并行 5 步 fast buffer 最大差 0；确定性评估重复动作/价值/log_prob 一致且 RNG 不变；复合包恢复后慢/快动作与归一化计数一致。
- 证据目录文件：`command.txt`、`exit_code.txt`（0）、`probe_stdout.log`、`probe_stderr.log`、`run_meta.json`、`h1_experiment.yaml`（原始配置副本）、`derived_config_learned.yaml`、`derived_config_rule.yaml`、`config_diff_learned.json`、`config_diff_rule.json`、`input_sha256.json`、`d1_result.json`、`d2_result_and_first_diffs.json`、`d2_raw_records.json`、`d2_raw_arrays.npz`、`d3_result.json`、`d3_events.json`、`d3_pairs.json`、`reference_train_fleet_env_83b2b53.py`、`evidence_sha256.txt`。
- **边界**：短本地 H1 固定前缀机制探针，不作峰值/安全、整程或训练判据；D4 短窗、D5 归档/故障分流/整程预算、真实 BC 拟合、训练、整程与云资源未执行；正式训练窗前仍缺独立 `methodologist`。

## 2026-12-20 · 双频追距补验独立复核

验收方在 WSL 的 `traffic_rl_project/` 下复跑新增测试、重算归档、离线回放网络并注入反例。没有运行列车仿真。原证据为 `outputs/logs/review/chase_dual_rate_d_supplement_20261220/`，独立复核目录为 `outputs/logs/review/chase_dual_rate_d_supplement_review_20261220/`。下列命令对应返修前版本；独立脚本校验原始代码哈希，返修后不能用改过的文件冒充原版本。

```bash
py=/home/chano/miniconda3/envs/traffic_rl/bin/python
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 "$py" -m pytest -o addopts= -q tests/test_chase_dual_rate_d_probe.py --disable-warnings --tb=short
# 退出 0，11 passed in 5.68s
review=outputs/logs/review/chase_dual_rate_d_supplement_review_20261220
set -o pipefail
"$py" "$review/offline_review.py" | tee "$review/offline_review.stdout"
# 退出 0 = 完成复算及反例观测；反例中的 True 代表误放行。Torch 默认 6 线程。
```

- **来源**：20 份证据、26 项输入、7 项共享模块、B 验收 22 项清单均核对一致。旧版包装与 `git show 83b2b53:traffic_rl_project/src/environments/train_fleet_env.py` 逐字节相同。H1 原件和副本相同，派生配置只加两个快键，核对读回与命令、退出码 0、运行元数据。批准依据是交付方在命令和 LOG 记录的负责人补验指示；ADR-132 只批 B，不据此推定 D 后续授权。
- **归档复算**：D2 三臂各 reset 加 4 步 JSON 一致，各 221 个 NPZ 数组同形同类型且字节一致。D3 共 88 条，72 条脚本事件逐项检查请求表、实际单点差、共同前缀、受控列观测与两列配对原值和差；全部事件按 H1 速度带重算解码，四类力形状为 109/109/109/108，有限。控制器历史及随机流以代码、存下的前缀状态摘要和比较记录核对，没有完整快照供独立逐值重算。中列有符号电制动力差见 [RESULT](RESULT.md)；撤销两臂 `etcs_permitted` 均出现，实际 ED 比例 0.75 和 1.0。保护否决两臂均 0.75；尾列控制器均为 0，这两组四类力差均为零。所有牵引力为零。
- **来源区分**：以归档观测重建 seed 20261220 的随机网络，合并权重哈希及 8 次开关、请求、采样量和对数概率逐值一致，开 6 次；独立按专家公式复算规则臂 8 次均关。首次强制 OMP/MKL 单线程复核在权重哈希断言退出 1，按原探针命令默认线程重放通过；不能由此推断跨机结果或学习效果。
- **离线反例**（行号指 `reviewed_sources.zip` 内探针）：D1 第 269 行跳过所有同名命令，模拟 `ps` 同时包含自己和另一探针时返回空表。第 443–451、570–581 行只查文件存在及 HEAD，未在导入前验证旧文件内容。D2 第 829、843–844、851–854、868–899 行按短臂比较，长度错误只写入未参与返回的 `all_equal`，状态放宽空值。用三臂记录替换采集、模拟 schema，原件通过；旧臂少末步已报 5 对 4 仍通过；三臂同将第一步中列电制动力置 None、空气力置空、删尾列审计这三例也分别通过。
- **D3 离线反例**：从真实事件副本重做逐事件检查、配对、分类和 D3 总判定，其他子项复用归档。开启例四类力全改为相同后被正确拒绝。开启和保护否决分别删变体空气力末项，`max_abs_diff=None`，两例仍通过；尾列变体电制动力首项人为加 1 N 也通过。见第 535–567、925–929、1275–1302、1853–1891 行：缺长度约束，保护分支把不可比当作零，尾列只查到控制器/环境。以上故障均为内存注入，原始记录没有这些缺损。
- **复核文件 SHA-256**：`offline_review.py` 为 `73a3ed8e8cacd5066edce30d4cf1bd00cf777dc40469f8810635907c022bfc60`；`offline_review.stdout` 为 `814e11fbb1d0f1d51ae529dea38e1a3a83bbd7cbfcc76875e83b66b6f59963e9`；`reviewed_sources.zip` 保存原探针和对应测试，为 `5a41899e81d15c060c181ba28a2f911b5903e031797b612ff9051f6a2040a33f`。

**下一次交接指纹**：验收方同步计划前，旧基准 `ee25b7be…` 核验通过。同步后 555 项中仅 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 变化。下一轮按以下新清单执行，WSL 仓库根目录运行；差异只报告，执行方不改基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/chase_dual_rate_d_supplement_review_20261220/protected_docs.sha256
  echo "a2f8104bdee27b6b2c83d7ca0999ae6236b728d065dba669ad4e10a8764853d9  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-20 · 双频追距补验返修

工作目录 `traffic_rl_project/`，WSL，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`，PyTorch 2.5.1+cu121。只做离线判定器与合成单测返修；**未启动环境、未重跑探针**，未改 `src/`、原归档、原清单或验收方反例；改动限 `scripts/probes/chase_dual_rate_d_probe.py`、`tests/test_chase_dual_rate_d_probe.py`、新独立证据目录及三份白名单文档。新证据目录 `outputs/logs/review/chase_dual_rate_d_probe_rework_20261220/`。

```bash
# 执行前后新指纹核查（WSL 仓库根）：清单自身及 555 项一致，退出 0
bash /mnt/c/Users/chano/AppData/Local/Temp/opencode/manifest_check_new.sh
# 依赖归档的离线复核（不启动环境/不重跑探针；使用原归档内存副本）：
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
/home/chano/miniconda3/envs/traffic_rl/bin/python scripts/probes/chase_dual_rate_d_probe.py \
  --offline-review-archive outputs/logs/review/chase_dual_rate_d_supplement_20261220 \
  --offline-review-out outputs/logs/review/chase_dual_rate_d_probe_rework_20261220
# 退出 0；offline_review_exit_code.txt=0；D1/D2/D3 offline 全通过
# 独立合成单测（不依赖归档；与上面分开执行）：
/home/chano/miniconda3/envs/traffic_rl/bin/python -m pytest -o addopts= -q \
  tests/test_chase_dual_rate_d_probe.py --disable-warnings --tb=short
# 退出 0；pytest_synthetic.log 为 15 passed
python -m py_compile scripts/probes/chase_dual_rate_d_probe.py
# 退出 0
bash scripts/check_all.sh
# 退出 0；[GATE OK]
# 原归档 chase_dual_rate_d_supplement_20261220/evidence_sha256.txt 校验仍返回 0（只读未改）
```

- 记录的程序/线程设置：离线复核与合成单测均在 `OMP_NUM_THREADS=1 MKL_NUM_THREADS=1` 下执行；`torch_num_threads=1`、`torch_num_interop_threads=6`（见 `thread_settings.json`、`pytest_synthetic_thread_setting.txt`）。依赖归档的离线复核结果在 `offline_review_summary.json`、`offline_negative_checks.json`；合成单测日志/命令/退出码 `pytest_synthetic.log`（15 passed）、`pytest_synthetic_command.txt`、`pytest_synthetic_exit_code.txt`（0）分开存放。
- **D1 复验**：模拟进程表下 `own_pid_only_clean` 得 `[]`；`other_probe_detected` 只报另一探针 PID/命令；`training_and_eval_detected` 报 `run_training.py` 与 `evaluate_decompose.py`；`ps` 抛错时返回不可用 `None`。旧包装固定 SHA-256 `e1494e63…306df` + `git show 83b2b53…` 原字节核对通过；篡改副本判 `legacy_reference_hash_mismatch` + `legacy_reference_git_bytes_mismatch`；含副作用恶意文件在导入前被拦截（哨兵未生成）。入口调用计数：`conflict_process`、`unavailable_process`、`wrong_legacy_reference` 三例均 `D1_pass=false`、`skipped_stages=['D2','D3']`、D2 与 D3 调用均为 0；`d2_failure_skips_d3` 为 D1 通过、D2 失败、`skipped_stages=['D3']`、D2=1、D3=0。
- **D2 复验**：原归档三臂正例 `pass=true`（`all_required_arms_present`、`arms_complete_and_valid`、三组两两 `equal` 均真）。6 个注入负例均按预期拒绝并记录首错：`legacy_arm_missing_last_step` → `arm.legacy_old_path`/`record_count:4!=5`；`all_arms_ed_n_none_step1_middle` → `arm.default.records[1].state.trains[1].ed_n`/`none_value`；`all_arms_air_n_empty_step1_tail` → `…trains[2].air_n`/`empty_array`；`all_arms_drop_tail_audit_step1` → `ed_audit`/`audit_column_count:2!=3`；`all_arms_audit_missing_required_field` → `ed_audit[1].env_final_ed`/`missing_or_none`；`all_arms_state_none_step1` → `state.trains[0].pos`/`none_value`。
- **D3 复验**：原归档 88 条事件正例 `pass=true`；事件数、列序、请求表/实发请求、解码/钳位与力形状全部按 H1 配置校验。10 个注入负例均拒绝并记录首错：开启与保护否决分别截短变体空气力末项 → `shape_mismatch:(108,)!=(109,)`；尾列变体电制动力首项 +1 N → `tail_canceled_at_controller.controller_output_unchanged`；开启四类力全改相同 → `open.reaches_physics_input_and_force`；删事件 → `amplitude.base.count:7!=8`；改实际请求 → `open.base.step0.ti1.request:actual_request_mismatch`；改解码 → `events[54].decoded_v_bound_min:decode_mismatch`；交换列序 → `open.base.column_order:events_order_mismatch`；缺失/None 空气力字段 → `events[14/54].actual_air_n:missing/none_value`。
- **交付哈希**：探针脚本 `fa0d28ab2ec7696c8871cb8c95d4686b77bd44662d237811f3c89083772c697e`；合成测试 `328c2b396682da10a4dc8f4e19c2f51031fe756457c519f92cbb68a5c2b6c7bf`；新证据清单 `evidence_sha256.txt`（19 文件）自身 SHA-256 `6600721aca5bbaecaeaf4327cb1b6558b1e4b2ee7a1173cb4261bf045533020c`。新证据目录文件：`offline_review_command.txt`、`offline_review_stdout.log`、`offline_review_stderr.log`、`offline_review_exit_code.txt`、`offline_review_summary.json`、`offline_negative_checks.json`、`thread_settings.json`、`pytest_synthetic_command.txt`、`pytest_synthetic.log`、`pytest_synthetic_stderr.log`、`pytest_synthetic_exit_code.txt`、`pytest_synthetic_thread_setting.txt`、`manifest_check_intake.log`、`manifest_check_final.log`、`manifest_check_final_exit_code.txt`、`check_all.log`、`check_all_exit_code.txt`、`py_compile_exit_code.txt`、`old_archive_manifest_check_rc.txt`、`evidence_sha256.txt`。
- **边界**：仅离线判定与合成单测，未启动列车仿真、未重跑探针；D4/D5、真实 BC 拟合、训练、整程、云资源与提交推送均未执行；短探针/离线判定不作峰值/安全或整程判据。

## 2026-12-20 · 双频探针默认入口复核

验收方在 `traffic_rl_project/` 下离线复核，未启动环境。原始补验 20 项与返修 19 项清单及其自身哈希均核实；原 26 个输入只有指定探针与测试变化。B 验收 22 项和上次独立复核文件一致。计划所载停点仍适用，555 项文档指纹沿用[上次复核末尾的 WSL 命令](#2026-12-20--双频追距补验独立复核)，清单 SHA-256 `a2f8104bdee27b6b2c83d7ca0999ae6236b728d065dba669ad4e10a8764853d9`。

```bash
# 以下为验收方已执行的命令。review 为只读证据，执行方另选新输出目录。
py=/home/chano/miniconda3/envs/traffic_rl/bin/python
review=outputs/logs/review/chase_dual_rate_d_rework_review_20261220
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 "$py" -m pytest -o addopts= -q tests/test_chase_dual_rate_d_probe.py --disable-warnings --tb=short
# 退出 0，15 passed in 7.72s
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 "$py" scripts/probes/chase_dual_rate_d_probe.py \
  --offline-review-archive outputs/logs/review/chase_dual_rate_d_supplement_20261220 \
  --offline-review-out "$review"
# 退出 0，Torch 1/6 线程；D2 6/6、D3 10/10 反例拒绝。摘要仅错误引用临时路径不同。
set -o pipefail
"$py" "$review/check_entry.py" | tee "$review/entry_results.json"
# 退出 1，10 项中 3 项符合预期。下一轮只读调用 "$py" "$review/check_entry.py"，另存输出。
```

- **默认入口**：`check_entry.py` 以预检替代 D1 的环境读回，模拟 schema 与采集，保留默认 D2、D3 分派。`train_fleet_env.py:2540–2556`、`multi_loco_controller.py:1141` 生成 NumPy 字符串与布尔数组，探针 `:719–731,814` 拷贝时保持数组类型。原归档数值不变，仅恢复审计数组类型后 `:1067–1081` 对 3 臂 × 4 步 × 3 列 × 2 字段共报 72 处错误，首错为默认臂第一步首列 `ab_branch:not_list`；默认入口跳过 D3。换成 JSON 列表后 D2 过，`:2884` 抛 `NameError: name 'probe_d3' is not defined`，分叉调用 0 次。截短规则供给事件也因同一异常中断，未能检验拒绝路径。
- **静态核查**：原 D3 采集体 `:2602–2772` 紧跟 `judge_d3_events` 无条件返回，缺少函数定义；严格事件判定只在离线入口调用。WSL 项目 Python `-m ruff` 不可用；Windows `D:\Anaconda\python.exe -X utf8 -m pyflakes scripts/probes/chase_dual_rate_d_probe.py tests/test_chase_dual_rate_d_probe.py` 退出 1，报告 `:2884` 未定义名称、`:489` 未用变量与 `:2433` 无插值 f-string。
- **其他复现**：模拟同名探针和文件式评估进程均拦截；`scripts/local/run_stage2_seed100.sh:66` 所用模块式评估命令与空表却通过预检。只将开启组变体中列分叉开关由 1 改成 1.5，归档判定仍通过；`:2200,2445` 先转整数再比较。
- **独立目录** `outputs/logs/review/chase_dual_rate_d_rework_review_20261220/`：`check_entry.py` SHA-256 `9e55085db4072dcff044ff5416e76f57426ff61df0823b90e43f08b01f967cc1`，`entry_results.json` 为 `84e4f1ab86cd9634165d6ee21b82ab140d45fd58395873b6634cc0a91ff81126`，返修版探针与测试快照 `reviewed_sources.zip` 为 `c947111d53213c34738490aee5158e86694a79a3547f847f143ddd8345d1d3fa`。这些是离线反例，不是列车仿真结果。

## 2026-12-20 · 双频探针默认入口返修

验收方上轮复核的 10 项中 3 项阻断本轮修复并复验。工作目录 `traffic_rl_project/`，WSL，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`；只做离线/合成验证，**未启动环境、未重跑探针或仿真**；`src/`、原归档、原清单、验收方反例目录只读未改。改动限 `scripts/probes/chase_dual_rate_d_probe.py`、`tests/test_chase_dual_rate_d_probe.py`、新证据目录 `outputs/logs/review/chase_dual_rate_d_entry_rework_20261220/` 与三份白名单文档。

```bash
# 执行前后新指纹核对（WSL 仓库根；清单自身 SHA-256 a2f8104b...，555 项一致，退出 0）
bash /mnt/c/Users/chano/AppData/Local/Temp/opencode/manifest_check_new.sh
# 验收方 check_entry.py 原件只读调用（原 review 目录未写入；stdout 另存新目录）：
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 /home/chano/miniconda3/envs/traffic_rl/bin/python \
  outputs/logs/review/chase_dual_rate_d_rework_review_20261220/check_entry.py
# 退出 0；10/10 项 ok=true（见 check_entry_results.json）
# 依赖原归档的离线复核：
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 /home/chano/miniconda3/envs/traffic_rl/bin/python \
  scripts/probes/chase_dual_rate_d_probe.py \
  --offline-review-archive outputs/logs/review/chase_dual_rate_d_supplement_20261220 \
  --offline-review-out outputs/logs/review/chase_dual_rate_d_entry_rework_20261220
# 退出 0；D1/D2/D3 全通过，D2 6/6、D3 10/10 负例拒绝
# 独立合成单测（不依赖归档）：
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 /home/chano/miniconda3/envs/traffic_rl/bin/python -m pytest \
  -o addopts= -q tests/test_chase_dual_rate_d_probe.py --disable-warnings --tb=short
# 退出 0；22 passed
# 静态未定义名称检查（Windows）：
D:\Anaconda\python.exe -X utf8 -m pyflakes \
  scripts\probes\chase_dual_rate_d_probe.py tests\test_chase_dual_rate_d_probe.py
# 退出 0，无输出
/home/chano/miniconda3/envs/traffic_rl/bin/python -m py_compile \
  scripts/probes/chase_dual_rate_d_probe.py tests/test_chase_dual_rate_d_probe.py
# 退出 0
bash scripts/check_all.sh
# 退出 0；[GATE OK]
# 原归档 evidence_sha256.txt 校验退出 0（只读未改）
```

- **验收脚本逐例结果**（`check_entry_results.json`，全部 `ok=true`，退出 0）：`probe`、`file_eval`、`module_eval`、`empty_ps` 四项实际预检均失败，其中 `empty_ps` 原因为 `process_check_available,no_active_training_conflict`；`json` 与 `numpy` 两例 D2 均通过且 `first=null`、`errors=0`；`nonbinary_request` 失败首错 `events[14].b` / `not_integer:1.5`；`entry_runtime` 与 `entry_json` 均 `overall_pass=true`、退出 0、分叉调用 5 次、`first_d2/first_d3=null`；`entry_short_provider` 总判定失败、退出 1，首错 `events[80].actual_air_n` / `shape_mismatch:(108,)!=(109,)`。
- **D1 修复**：进程扫描同时匹配脚本和模块形式（`evaluate_decompose.py`、`src.evaluation.evaluate_decompose`、训练脚本/模块等），只跳过本进程 PID；空表、仅表头、无可解析 PID 均返回 `None` 作为检查不可用，有效表仅本进程时返回 `[]`；`empty_ps` 预检因此失败。旧路径固定哈希/双字节校验与错误引用不导入保持上轮实现。
- **D2 修复**：`ab_branch`/`clip_mask` 接受 JSON 列表和原生 NumPy 数组，并校验机车数、一维形状、元素类型/非空（`ab_branch` 拒绝空串；`clip_mask` 仅布尔或整数 0/1）；缺失、None、空数组、二维/错长、非有限/错类型拒绝。reset 力数组仅允许 None 或空一维数组；非空须为有限且形状正确的数组。同一三臂数据两种表示经默认入口均通过；6 个归档负例继续全部拒绝并记录首错。
- **D3 修复**：`probe_d3` 从 `judge_d3_events` 返回语句之后拆出为独立函数，采集结束后调用 `judge_d3_events(all_events, scenarios, derived_learned)`；严格判定进入 `checks['strict_event_judge_pass']`、`first_error`、`errors` 与总结果，保留原前缀状态/RNG、采样、串并行、确定性与恢复检查。`_strict_int` 在转换前拒绝非整数/布尔（`b=1.5` → `not_integer:1.5`；步、列、场景步、分叉点、元数据请求同样先验），`_strict_finite_scalar` 拒绝非数值/非有限解码字段。规则供给事件截短一项即使分叉列全对也在事件校验阶段失败。默认入口新增合成成功路径（列表/数组）与规则供给截短失败路径，均不向 `run_pipeline` 传入替代 D2/D3 函数（仅用 `d1_fn` 替代环境预检，内部采集用夹具替代，默认 `probe_d2`/`probe_d3` 真执行）；pytest 22 passed。
- **线程设置**：上述 WSL 命令统一在 `OMP_NUM_THREADS=1 MKL_NUM_THREADS=1` 下运行；记录 `torch_num_threads=1`、`torch_num_interop_threads=6`（见 `thread_settings.json`、`thread_settings_wsl.txt`）。
- **新证据目录** `outputs/logs/review/chase_dual_rate_d_entry_rework_20261220/`：`check_entry_command.txt`、`check_entry_results.json`、`check_entry_stderr.log`、`check_entry_exit_code.txt`（0）、`offline_review_command.txt`、`offline_review_stdout.log`、`offline_review_stderr.log`、`offline_review_exit_code.txt`（0）、`offline_review_summary.json`、`offline_negative_checks.json`、`thread_settings.json`、`thread_settings_wsl.txt`、`pytest_synthetic_command.txt`、`pytest_synthetic.log`（22 passed）、`pytest_synthetic_stderr.log`、`pytest_synthetic_exit_code.txt`（0）、`py_compile_command.txt`、`py_compile_stdout.log`、`py_compile_exit_code.txt`（0）、`static_pyflakes_command.txt`、`static_pyflakes.log`、`static_pyflakes_exit_code.txt`（0）、`manifest_check_intake.log`、`manifest_check_final.log`、`manifest_check_final_exit_code.txt`、`check_all.log`、`check_all_exit_code.txt`、`old_archive_manifest_check.log`、`old_archive_manifest_check_exit_code.txt`（0）、`readonly_input_hashes.json`、`evidence_sha256.txt`。
- **交付哈希**：探针脚本 `563d2fe233bc0acca5eb852e86f0feaa66ca69e293206c9f22fe587478353a32`；合成测试 `0d2eb68dd4aea7a7508c8b52a1812ef4c2ba97dba44b364700e0e39926a8aa22`；验收方原件 `check_entry.py` 仍为 `9e55085db4072dcff044ff5416e76f57426ff61df0823b90e43f08b01f967cc1`；旧归档清单 SHA-256 `1399c01384f5e0305296b78fc9d1620dbe6eede71302bd2be4655726708be87d`。**边界**：仅离线判定、模拟采集与合成测试，未启动列车仿真、未重跑探针；D4/D5、真实 BC 拟合、训练、整程、云资源与提交推送均未执行；短探针/离线判定不作峰值/安全或整程判据。

## 2026-12-20 · 双频追距本地机制验收

**验收方判定：D1–D3 通过，返修结束。** 依据此前 H1 原始机制证据与本轮默认入口离线复验。原始补验 20 项、上次返修 19 项、本次返修 31 项校验一致；本次交付清单 SHA-256 `fbac604a0130fa43046278f6a89da7db22ae58c5e7fe079546a3a41a92c92ea4`。核对交付方只读输入、B 验收 22 项无差异；对比最初 26 项输入，只有约定探针和测试文件变化。独立目录 `outputs/logs/review/chase_dual_rate_d_acceptance_20261220/` 保存入口结果、归档复核、线程设置、源码与独立检查脚本快照，`evidence_sha256.txt` 自身 SHA-256 `bf65d2c4a8faffb61f99f74cf97165d25a9f1998cbcb55cd48b4839d4e56e8fb`。

```bash
# 复验命令，WSL traffic_rl_project/；下列目录为已完成的只读记录，重验另选目录。
py=/home/chano/miniconda3/envs/traffic_rl/bin/python
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
review=outputs/logs/review/chase_dual_rate_d_acceptance_20261220
"$py" outputs/logs/review/chase_dual_rate_d_rework_review_20261220/check_entry.py > "$review/check_entry_results.json"
"$py" scripts/probes/chase_dual_rate_d_probe.py \
  --offline-review-archive outputs/logs/review/chase_dual_rate_d_supplement_20261220 \
  --offline-review-out "$review" > "$review/offline_review_stdout.log"
"$py" -m pytest -o addopts= -q tests/test_chase_dual_rate_d_probe.py --disable-warnings --tb=short
"$py" -m py_compile scripts/probes/chase_dual_rate_d_probe.py tests/test_chase_dual_rate_d_probe.py
```

- 以上均退出 0，Torch 线程 1/6，合成测试 `22 passed in 10.88s`。Windows `D:\Anaconda\python.exe -X utf8 -m pyflakes scripts/probes/chase_dual_rate_d_probe.py tests/test_chase_dual_rate_d_probe.py` 退出 0。独立复验与交付的入口结果、负例、线程设置相同，归档摘要仅故意构造的错误引用临时路径不同。
- 验收方原脚本 10/10 符合预期：同名进程、文件式及模块式评估、空表均中止；列表与数组均零错误；1.5 开关被拒。模拟采集、保留默认 D2/D3 分派，两种格式均完成五次分叉并退出 0。规则供给空气力数组短一项，D3 首错为 `events[80].actual_air_n`，108 对 109，入口返回失败码 1。归档正例通过，D2 6/6、D3 10/10 反例正确拒绝。
- 本轮未重跑仿真。结论限本地接口、历史归档中的单点干预及返修后的离线判定；双频短窗活性和归档预算待负责人批准。下一组建议见 [RESULT](RESULT.md)。

**新交接指纹**：验收方同步计划前旧基准核对通过，更新后 555 项中仅 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 变化。WSL 仓库根目录执行，差异只报告，执行方不改基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/chase_dual_rate_d_acceptance_20261220/protected_docs.sha256
  echo "b91cab5d136eb17068fc7049f841c840e0c7ef7d036e01554f96489a527a84fb  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-20 · 双频 D4 短窗活性与 D5 归档预算

负责人本轮答复“下一次的范围已经确定，全面批准”；执行范围按 `docs/logs/RESULT.md` 顶部 D4/D5（仅本地短窗活性/归档/预算估算；整程、BC 拟合、训练、扩种、云资源和提交推送另批）。工作目录 `traffic_rl_project/`，WSL，解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`，`OMP_NUM_THREADS=1 MKL_NUM_THREADS=1`，Torch `torch_num_threads=1`、`torch_num_interop_threads=6`；新增脚本 `scripts/probes/chase_dual_rate_d4_probe.py`、`scripts/probes/chase_dual_rate_d5_budget.py`，证据目录 `outputs/logs/review/chase_dual_rate_d4_d5_20261220/`。未改 `src/`、D1–D3 原归档或任何旧验收目录。

```bash
# 执行前后按 LOG 新指纹核对（WSL 仓库根；protected_docs.sha256 自身 b91cab5d...a84fb，555 项一致）
bash /mnt/c/Users/chano/AppData/Local/Temp/opencode/d4d5_manifest_check.sh
# D4：同机串行两臂，每臂 3000 物理步，零更新；先进程/起点/产物隔离预检
/home/chano/miniconda3/envs/traffic_rl/bin/python scripts/probes/chase_dual_rate_d4_probe.py \
  --out-dir outputs/logs/review/chase_dual_rate_d4_d5_20261220 \
  --steps 3000 --seed 20261220 \
  --approval-basis 'owner 2026-12-20: 下一次的范围已经确定，全面批准；按 RESULT.md 顶部 D4/D5 批准范围执行（规则供给与未训练快网络各一次，每臂最多 3000 物理步、零更新；D5 归档本次独立目录、复用 D1-D3 证据并给出单臂/两臂整程时间与空间估算；不启动整程、训练、BC 拟合、云资源或提交推送）'
# 退出 0，d4_summary.json overall_pass=true，wall_s=116.43
# D5：归档/复用 D1-D3 证据并估算整程预算（不启动仿真/整程）
/home/chano/miniconda3/envs/traffic_rl/bin/python scripts/probes/chase_dual_rate_d5_budget.py \
  --out-dir outputs/logs/review/chase_dual_rate_d4_d5_20261220 \
  --d1d3-archive outputs/logs/review/chase_dual_rate_d_supplement_20261220 \
  --approval-basis 'owner 2026-12-20: 下一次的范围已经确定，全面批准；按 RESULT.md 顶部 D4/D5 批准范围执行（规则供给与未训练快网络各一次，每臂最多 3000 物理步、零更新；D5 归档本次独立目录、复用 D1-D3 证据并给出单臂/两臂整程时间与空间估算；不启动整程、训练、BC 拟合、云资源或提交推送）'
# 退出 0，d5_summary.json overall_pass=true，missing_items=[]
/home/chano/miniconda3/envs/traffic_rl/bin/python \
  /mnt/c/Users/chano/AppData/Local/Temp/opencode/audit_d4_evidence.py
# d4_evidence_audit.json：两臂各 6000 事件/形状/列序/有限性与 D1-D3 清单 overall_audit_pass=true
/home/chano/miniconda3/envs/traffic_rl/bin/python -m py_compile \
  scripts/probes/chase_dual_rate_d4_probe.py scripts/probes/chase_dual_rate_d5_budget.py
# 退出 0
/home/chano/miniconda3/envs/traffic_rl/bin/python -m pytest -o addopts= -q \
  tests/test_chase_dual_rate_d_probe.py --disable-warnings --tb=short
# 退出 0，22 passed in 11.75s
D:\Anaconda\python.exe -X utf8 -m pyflakes \
  scripts\probes\chase_dual_rate_d4_probe.py scripts\probes\chase_dual_rate_d5_budget.py
# 退出 0
bash scripts/check_all.sh
# 退出 0；[GATE OK]
```

- **D4 条件与读数**：`d4_preflight.json` 进程检查 27 个可解析 PID、活动冲突为空；`check_start_conditions.py` H1 退出 0；输入 12 项运行前后哈希一致；两臂同起点（`start_randomization=4300m`，初速 60 km/h，初始头位 `[4300.0, 2875.32, 1450.64] m`，初始观测/状态与第 0 步慢动作逐值一致），同慢策略 H1 `mappo_fleet_best_dec_ad2_cp_seed2.pt`（`93cf31c2…91ee`，策略状态 `60f88360…b8b0`；元数据 `done_ep=8`），全局/快种子 20261220，零更新。规则臂真实 `RuleFastProvider`（无快参数）：3000 步、慢调用 300、快回调 6000、事件 6000、`b=1` 3155/`b=0` 2845、解码改变 3155、`actions_modified` 1363、`ab_safety_vetoed` 183、安全事件 1610（`etcs_ebi` 576、`etcs_permitted` 787、`coupler_force_limit` 247）、四类非零力事件 1935/4065/4539/6000、`v_req` 越界 0/0、耗时 init 6.928s / env.step 13.999ms / loop 14.669ms / arm 50.95s。未训练快网络臂真实 `LearnedFastProvider` + 新初始化 `FastChaseAgent`（`training_step=0`、优化器空、权重 `35010db1…a727`、快私有种子 20261220）：3000 步、慢调用 300、快回调 6000、事件 6000、`b=1` 4385/`b=0` 1615、解码改变 4097、`actions_modified` 1092、`ab_safety_vetoed` 0、安全事件 1092（`etcs_ebi` 477、`etcs_permitted` 615）、四类非零力事件 1526/4474/3454/6000、`v_req` 越界 0/0、耗时 init 0.357s / env.step 18.478ms / loop 19.201ms / arm 57.98s。两臂逐事件校验全部通过；`v_req` 越上下限均未触发（已如实标注）；接口/权重不兼容、规则回填、列序/采样错、非有限数据、保护异常或提前中断均未发生。
- **D5 归档与预算**：D1–D3 原归档清单（20 项）只读校验通过并整体复制为 `d1d3_*`（21 文件），D1/D2/D3 均 `pass=true`，D3 为 88 事件（72 脚本/8 真实快网络/8 规则）。按 45000 步整程上限（另测 31500 步 H1 YAML 上限，均未启动整程）线性外推：规则单臂 env-step-only 636.88s / 含校验 667.04s / 199,307,373 B；快网络单臂 831.86s / 864.38s / 192,068,452 B；两臂 1468.74s / 1531.42s（24.48/25.52min） / 391,375,825 B；31500 步两臂含校验 1074.18s / 275,171,155 B。预算只基于前 3000 步实测；未覆盖整程后段、保护频率、压缩变化、线路终点与长程内存，不能当作峰值、安全、方法优劣或整程结果。
- **产物与哈希**：D4 脚本 `6be01fea5de5f785c5a3df765084adca144189ee3ff28587ebd8e00b3f3498f1`；D5 脚本 `0710a1adbccb7a187f0b7f34b45a94a0f5914d3ba70b378dd48f852a3267ed90`；`d4_summary.json` `fb8f9ca39aa1044e15cbfef617b11b874e1d534c06b7558372a1a61664cbf364`；`d5_summary.json` `b7e3ab9cb151727663f07ac5db6e179bc8192749cd460e17db77724efd12393f`；`d4_rule_events.npz` `cb2b18a242c52beaac6dc736a14ef902e660c25c5dc25d2f63b92dd00f53933f`；`d4_learned_events.npz` `92871a299fabc86f1f5be87d23125062f813787835754cd4f5b0e91988410c8c`；`d4_evidence_audit.json` `6825cbb0f189582be440d3e18c59ab37821e281c4e1f43ac2c197f2d93d4abbd`；D1–D3 清单 `1399c01384f5e0305296b78fc9d1620dbe6eede71302bd2be4655726708be87d`。证据目录含命令/退出码（D4=0、D5=0）、`d4_preflight.json`、`d4_run_meta.json`、两臂 `meta/steps/events.npz/config`、`d5_summary.json`、`d5_budget.json`、`d5_input_hashes.json`、`d4_evidence_audit.json`、`d1d3_*` 副本、静态/回归/门禁/指纹日志及最终 `evidence_sha256.txt`。
- **边界**：D4 仅本地短窗活性与记录完整性（每臂 3000 步，非整程）；D5 仅归档与线性成本估算（未启动整程）；训练、真实 BC 拟合、扩种、云资源和提交推送均未执行；`FAIL_MULTI`、H1 牵引权、规则专家与 C 挂起原样保留。

## 2026-12-20 · 双频短窗与预算独立验收

**验收方：D4 短窗活性证据成立，D5 归档及修正后的预算验收通过。** 执行范围依据交付方记录的负责人批复，限本地短窗与归档预算。验收方只从归档重建观测、回放策略并核算预算，未启动环境、整程或更新参数。

- `outputs/logs/review/chase_dual_rate_d4_d5_20261220/evidence_sha256.txt` SHA-256 `89e96b5d1fdf87a1d6ed069d332ca6fcbc92e4bfbf051e115b64a16da93aeb0e`，63 项一致；12 项输入与运行前后清单一致，21 份历史副本与 D1–D3 原件一致，B 验收清单、D1–D3 原归档及独立验收目录核对无差异。D4、D5 命令与退出码记录一致，均退出 0。独立运行两脚本的 Windows `pyflakes` 退出 0。
- 独立目录 `outputs/logs/review/chase_dual_rate_d4_d5_acceptance_20261220/`：`review.py`、`review.json`、交付脚本快照 `accepted_sources.zip` 及交接指纹，`evidence_sha256.txt` SHA-256 `cd23ec4afe360359f0f740d07764a76c045999bd6f431e90d498c178dd42a46d`。WSL 项目目录下执行以下命令，退出 0；已归档的标准输出只读。

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 /home/chano/miniconda3/envs/traffic_rl/bin/python \
  outputs/logs/review/chase_dual_rate_d4_d5_acceptance_20261220/review.py
```

- 两臂 H1 初态一致，独立重载慢权重、重算首个慢动作，与两臂一致。其余慢动作核对调用步号与十步保持。每臂 3000 步、300 次慢调用、6000 次快回调。逐步核对中尾顺序、本列推进前头位和前列推进后速度，重建八维观测。规则臂按原精度重算 6000 个开关与速度；网络臂按种子 20261220、Torch 单计算线程重建未训练权重，顺序重采样 6000 次，开关、速度、潜变量、归一化目标及对数概率均逐值一致。
- 从原始数组重算，规则/网络请求开启 3155/4385 次，下界改变 3155/4097 次；开启不等于改变下界。核对解码、保护事件、实际力形状及有限性与非零计数。保护事件 1610/1092 条，覆盖 1303/1068 步，均未触发越界裁剪。两臂 `eval_mode=false`，网络为随机采样；只支持活性、时序和记录覆盖，不能按保护次数评优或裁定安全。
- **预算勘误（替代上节空间估算）**：D5 把整份元数据视作固定开销。按相同 JSON 格式移去逐次快回调和慢决策步号列表，每臂减少 1,980,673 B。按原文件范围，修正量为每臂 `(目标步数/3000−1) × 1,980,673 B`。45000 步规则/网络约 227,036,795/219,797,874 B，合计 **426.13 MiB**；31500 步合计 **298.31 MiB**。两档初始化加记录循环分别为 1531.42/1074.18 s。短窗墙钟 116.43 s，其中 7.53 s 在两臂初始化与循环之外。仅线性估算，未计完整落盘时间、其他归档与压缩率、位数变化，不能当资源上限。原脚本未改，直接使用其空间读数仍会低估。
- **另一项独立估算**：旧路径整程复现按 §4.24/4.32。`outputs/logs/review/handoff_traction_20261218/chase_lift_ablation_20261219/status.json` 十条 `verified` 的 `elapsed_s` 总计 3994.2 s，按均值外推十一条约 73.2 分钟。十个运行目录加计划 §0.1 的 H0 规则目录，结果、轨迹、区间和电制动审计共 2950.26 MiB。旧路径与 D4 的文件集不同。仅为待批范围估算，未复跑。

**新交接指纹**：旧基准核对通过；验收方更新后 555 项中仅 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 改变。WSL 仓库根目录执行，差异只报告，执行方不改基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/chase_dual_rate_d4_d5_acceptance_20261220/protected_docs.sha256
  echo "8792ee2029414b64c7b1d04ffbdbad48ac20a15e7531b53a50d30ae521a20ee9  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-20 · 默认关闭双频旧路径整程复现

工作目录 `traffic_rl_project/`（WSL Ubuntu 24.04），解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`（Python 3.10.20，Torch 2.5.1+cu121）；证据目录 `outputs/logs/review/oldpath_fullroute_repro_20261220/`。共 11 条运行各一次，串行、零更新、零云费；未改 `src/`、冻结输入或历史参照。

启动前在 WSL 仓库根目录核对文档清单（`_manifest_check`，等价命令）：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/chase_dual_rate_d4_d5_acceptance_20261220/protected_docs.sha256
  echo "8792ee2029414b64c7b1d04ffbdbad48ac20a15e7531b53a50d30ae521a20ee9  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

预检命令（退出 0，`logs/preflight.json`：`pass=true`，13 项 `checks` 全 true）：

```bash
/home/chano/miniconda3/envs/traffic_rl/bin/python scripts/probes/oldpath_fullroute_repro.py \
  preflight --out-root outputs/logs/review/oldpath_fullroute_repro_20261220 \
  --approval-text '验收通过，按照下一批建议开始工作（RESULT.md 下一批建议：默认关闭双频的旧路径整程复现）'
```

预检留存：授权原文、`check_start_conditions.py` 三份配置日志（`logs/start_conditions_{H0,H1,M}.log`，均退出 0）、`runtime_default_off` 运行时读回（三配置 `follower_chase_fast_policy=false`、无 fast schema 键）、`config_diff`（仅预期差异）、H1/M `follower_chase_lift_ablation` 状态、`g1_applicability`（§0.8.2 非训练窗不适用逐项答复）、11 条命令行（`logs/commands_planned.txt`）、冻结配置/权重/参考文件 44 项哈希（`logs/preflight.json`）。当前源码树 212 文件（历史 209），SHA-256 `6b193885…9d1489f3`；`paired_reward_collector.py` 当前 `9510c928…c57a37cf`（历史 `8783b9e1…177ba784`）；源码相对历史：8 改（`base_agent.py`、`mappo_agent.py`、`train_fleet_env.py`、`evaluate_decompose.py`、`parallel_rollout.py`、`registry.py`、`fleet_spec.py`、`train_runner.py`）、3 增（`fast_chase_agent.py`、`dual_rate.py`、`fast_chase_spec.py`）、0 删。Torch 线程 `num_threads=1/interop=6`，`OMP/MKL=1`。

调度：初次用 PowerShell `Register-ScheduledTask`（`wscript.exe` → `scripts/probes/run_oldpath_fullroute_repro_20261220.vbs` → `wsl.exe -e bash .../run_oldpath_fullroute_repro_20261220.sh`）启动 H0；因手工设置的周期触发导致 11:45/11:46/11:47 重复启动编排器，均在 `output_isolation` 检查（`run_dir_exists`）退出、未启动任何采集进程。11:49:43 H0 采集退出 0 后，比对器出现 `KeyError: 'ckpt_key'`（预检 schema 未带 `ckpt_key`/`exp_key`），保留 H0 输出并修复比对器后离线重比对（退出 0）。随后 `..._resume` 任务续跑，其一次性触发在 11:57:17 再次拉起编排器，第二次在 `output_isolation` 退出（未起采集、未改输出）。12:11:04 用无触发器的 `..._resume2` 任务续跑；12:08:50 比对器在 `H1_BC__chase_skip` 采集退出 0 后因 `import scripts.probes.chase_design_audit` 报 `ModuleNotFoundError`，修复为按探针目录导入后离线补比对（退出 0），再从 `ep5__orig` 续跑至 `ep20__chase_skip`。三个任务已停止/删除；事件与脚本哈希记于 `logs/recovery_note.json`，未重跑任何仿真条目。每次采集前由编排器复核清单、冻结配置/权重与源码树哈希。

采集命令模板（11 条完整命令见 `logs/commands_planned.txt`；`--out-dir` 均为新目录）：

```bash
/home/chano/miniconda3/envs/traffic_rl/bin/python scripts/probes/paired_reward_collector.py \
  --checkpoint <H0|H1 权重> --experiment <H0/H1/M 配置> \
  --eval-seed 0 --max-steps 45000 --fixed-speed 60.0 --out-dir .../runs/<run> [--rule-only]
```

（H0 用相对路径 + `--rule-only`；H1/M 用绝对 WSL 路径以与参照 `result.json['args']` 逐字段一致。）

| 运行 | 退出 | 耗时 (s) | 终到 (m) | peak (kN) | band | rear | 轨迹/审计 | metadata 协议差 |
|---|---|---|---|---|---|---|---|---|
| H0_rule | 0 | 493.9 | 49600.028 | 1294.179 | 1.0 | 0 | 52/18 条目字节一致 | 0 |
| H1_BC__orig | 0 | 484.0 | 49600.899 | 1384.502 | 1.0 | 0 | 52/18 | 0 |
| H1_BC__chase_skip | 0 | 489.8 | 49600.899 | 1194.523 | 1.0 | 0 | 52/18 | 0 |
| ep5__orig | 0 | 499.6 | 49601.249 | 1303.407 | 1.0 | 0 | 52/18 | 0 |
| ep5__chase_skip | 0 | 502.0 | 49600.676 | 1245.339 | 1.0 | 0 | 52/18 | 0 |
| ep10__orig | 0 | 485.3 | 49600.687 | 1246.346 | 1.0 | 0 | 52/18 | 0 |
| ep10__chase_skip | 0 | 507.2 | 49600.116 | 1185.169 | 1.0 | 0 | 52/18 | 0 |
| ep15__orig | 0 | 483.4 | 49600.086 | 1410.576 | 1.0 | 0 | 52/18 | 0 |
| ep15__chase_skip | 0 | 519.9 | 49600.086 | 1166.431 | 1.0 | 0 | 52/18 | 0 |
| ep20__orig | 0 | 526.8 | 49600.088 | 1303.333 | 1.0 | 0 | 52/18 | 0 |
| ep20__chase_skip | 0 | 511.9 | 49600.088 | 1242.299 | 1.0 | 0 | 52/18 | 0 |

逐条比对细节在 `comparisons/<run>.json`：`result`（含 `reward`、`final_speed_kmh`、`gap_min_m`、`rear_end_steps` 等全部字段）、`endpoint_m`、`route_end_m`、`smoke`、`args`、`intervals.json` 精确相等；轨迹 52 条目与审计 18 条目按 zip 条目压缩字节+CRC 相等（`zip_entry_compressed_bytes_and_crc_equal`）。H0：规则动作全零、`env_final_ed` 27394×3 最大绝对差 `0.0`。五条消融臂（`_ablation_mapping_check` 重建）：`coord_max_abs_diff=0.0`、无 chase 循环失配 0、chase-alternative 失配 train1/train2 为 5437/3202、4048/5535、6109/5921、7987/8507、7452/1943，`no_chase`/`chase` 预测 true 数（H1_BC 13419/7982、9577/6375；ep5 10597/6549、12154/6619；ep10 14377/8268、11451/5530；ep15 15503/7516、12874/4367；ep20 15480/8028、9403/7460）与历史 `validity_*.json` 全部一致。metadata 仅来源版本差异：`collector_sha256` 历史→当前，`source_sha256.*`（H1/M 12 项含 collector，H0 14 项），`protocol_diffs` 全 0；`git_commit` 两侧字段均 `0b7b4992…`（preflight 记录仓库 HEAD `83b2b53e…`），`entry=paired_reward_collector.py`、Python 版本一致。

收尾：`logs/summary.json` state `all_verified`、`overall_pass=true`，11 条耗时合计 5503.8 s；首条启动 11:41:40 至末条结束 13:19:08 墙钟 5848 s（97.5 min < 2 h）。`postrun_report` 复核退出 0：`manifest_prereturn` 通过（`8792ee20…` 555 项）、冻结输入/参考文件重算无差、源码树哈希不变、无活动进程与 oldpath 任务、磁盘余 70.49 GiB。`logs/final_report.json` 汇总 11 条，`logs/postrun_integrity.json` 全部完整性通过；`evidence_sha256.txt` 104 项，自身 SHA-256 `4635e5461a6847f4022c16580e5f69e9fc730073e16b1e0ccd8b3c44c66bf627`（目录 2.9 GB）；脚本最终 SHA-256：`scripts/probes/oldpath_fullroute_repro.py` `065c05ad…b0551d8e`，启动/续跑 VBS+sh 四件哈希记于 `logs/preflight.json`、`logs/postrun_integrity.json`。执行后核对 `protected_docs.sha256` 仍为 `8792ee20…21a20ee9` 且 555 项通过；本批仅改 RESULT/PROCESS/LOG 三份白名单文档。

文档收尾：WSL 项目目录运行 `bash scripts/check_all.sh` 退出 0、`[GATE OK]`（7 个守卫全过；claim 台账 31 条历史 WARN 与文档会话字样 6 条历史 WARN 不阻塞，均非本批新增）。改完三份文档后在 WSL 仓库根目录复核 `protected_docs.sha256`（`8792ee20…21a20ee9`）与 555 项逐文件 `diff` 均通过，退出 0（`MANIFEST_AFTER_DOCS_OK`）。

## 2026-12-20 · 旧路径整程独立验收

**验收方结论：默认关闭双频的 11 条旧路径整程复现通过。** 只读复核原件和交付目录 `outputs/logs/review/oldpath_fullroute_repro_20261220/`，未启动新仿真。独立目录 `outputs/logs/review/oldpath_fullroute_acceptance_20261220/` 含验收脚本、标准输出 `review.json`、源码与调度脚本最终版本快照 `accepted_sources.zip`、新指纹。独立清单 `evidence_sha256.txt` SHA-256 `13cbbc07c6d9bf118a5aec7f2f844fead3b8a13fd2b7f52c77cef021c0c0ca0a`。

```powershell
# Windows，traffic_rl_project/，Python 3.13.5、NumPy 2.1.3，退出 0
D:\Anaconda\python.exe -X utf8 outputs/logs/review/oldpath_fullroute_acceptance_20261220/review.py
```

- 交付清单 104 项无遗漏，历史 44 文件、三份配置、六份权重与预检锁一致。按旧 H0 规则、H1 原臂和消融各五点独立定位两侧目录，逐条核对命令参数、协议、结果全文、区间和终点。三配置默认关闭读回与观测字段一致，H1 与消融配置仅差指定开关。
- 两侧分别解压，逐项比较数组名、形状、类型和完整数据字节。共 302051 个物理步，11 ×（52 轨迹 + 18 审计）= 770 个数组全同。H0 两份动作记录全零，27394 × 3 个环境最终电制动值最大绝对差 0。五条消融的中、尾列映射重建记录与历史 `validity_*.json` 对齐，直接从轨迹复核循环制动步数及切换数；本轮未另建环境重演控制器。
- 按同机、固定初速 60 km/h、确定性、49.6 km、45000 步上限逐条复算。三列每列 108 个车钩断面力绝对最大值、领航头车速度带占比、列间净空非正步数、终点均与结果一致。11 条均完程，最高峰为 H1 ep15 原臂 1410.576 kN，速度带占比均为 100%，穿透均为 0。仅用于旧路径复现，不推及双频开启或学习收益。
- **来源核对**：两侧 `metadata.git_commit` 均为 `0b7b4992…`。本机 `src/metadata.py` 优先读取 `.git_commit`，该文件确为此旧值；实查 `git rev-parse HEAD` 与预检同为 `83b2b53eb754cd7091a7b5fd9cd097f4b3bd6454`。11 份新元数据各自的 212 份源码 SHA-256 均与工作区一致，源码树摘要 `6b19388552b6339e48783f617a1ea600818dc9bbef8c456214367f829d1489f3`，采集器 `9510c92889ec4aab2c21106cc3942675c645eea126f7756be00134a9c57a37cf`。两侧元数据仅源码清单与采集器哈希不同。
- **调度复核与时间勘误**：`orchestrator.log` 有 9 次编排启动，首次任务另触发 5 次（含上节漏列的 11:43、11:44），首次续跑另触发 1 次。两份启动日志共 6 次 `output_isolation/run_dir_exists`，实际采集开始与退出记录按预定 11 条一一交替，退出码全 0。两次离线补比较文件与恢复记录哈希一致。首个编排启动至最终结束为 5848 s；11 条计时合计 5503.77 s。`summary.total_elapsed_s` 约 4375 s 只覆盖最后一次续跑，不能用作整批时长。复查进程与计划任务无相关残留。

**新交接指纹**：旧基准复核通过；验收方同步计划后 555 项中仅 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 改变。WSL 仓库根执行，差异只报告，执行方不改基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/oldpath_fullroute_acceptance_20261220/protected_docs.sha256
  echo "4b0325082b58eb4be3359a22fa58b9e5d2841feb8022d923c9987e9f5ab59b15  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-20 · 双频配对实验 E1–E3 离线准备

工作目录 `traffic_rl_project/`（WSL Ubuntu 24.04），解释器 `/home/chano/miniconda3/envs/traffic_rl/bin/python`（Python 3.10.20，Torch 2.5.1+cu121，NumPy 2.2.5）；证据目录 `outputs/logs/review/chase_dual_rate_e1_e3_prep_20261220/`。授权原文：“E1–E3 已批准：进入配对实验准备（锁定配对实验及学习收益判据；核实专家数据、BC 初始化和留出验证方案；完成训练预算、启动条件及独立方法审查准备）；5–6 有效工时，零训练更新、零云费用，完成后一次交回。”仅执行离线准备，未启动仿真 step、实际快 BC 拟合、训练更新、云调用或计划任务，未改 `src/`、冻结权重/归档或历史输入，未提交推送。

执行前后核对受保护文档清单（555 项，基线 SHA-256 `4b0325082b58eb4be3359a22fa58b9e5d2841feb8022d923c9987e9f5ab59b15`）：

```bash
cd /mnt/d/Code/MultiAgent
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/oldpath_fullroute_acceptance_20261220/protected_docs.sha256
  echo "4b0325082b58eb4be3359a22fa58b9e5d2841feb8022d923c9987e9f5ab59b15  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
  echo "MANIFEST_AFTER_DOCS_OK"
)
```

进程与任务快照：WSL `ps` 无准备/采集/训练相关进程冲突；`prep_run_meta.json` 记录进程检查可解析 26 个 PID、活动冲突为空；Windows 计划任务总数 337，相关任务仅 `w8mul_closer_backup`、`w8mul_closer_primary`（均为 Disabled）；Windows 相关过滤命令 `Get-ScheduledTask | Where-Object { $_.TaskName -match 'chase|handoff|oldpath|w8mul|closer|prep|dual' }` 未见新任务。运行环境 `logs/prep_run_meta.json`：12 vCPU；WSL 内存总计 15.439 GiB、可用 14.648 GiB（结束 14.407 GiB）；磁盘可用 75,586,846,720 B（70.396 GiB，结束 70.395 GiB）；`torch_num_threads=6`、`torch_num_interop_threads=6`、`OMP_NUM_THREADS=null`、`MKL_NUM_THREADS=null`。

离线准备命令（启动 14:41:43，结束 14:46:26，退出 0；脚本 SHA-256 `996dc744fd7072a545e35e0596589d90c28b6e42bacad122af1c1abe7a6064ef`）：

```bash
cd /mnt/d/Code/MultiAgent/traffic_rl_project
/home/chano/miniconda3/envs/traffic_rl/bin/python scripts/probes/chase_dual_rate_e1_e3_prep.py
```

`logs/prep_run_meta.json`：`overall_prep_pass=true`、`design_input_check_pass=true`、`config_diff_only_allowed=true`、`start_conditions_pass=true`；`zero_execution_assertions` 记录 `simulation_env_steps=0`、`bc_fits=0`、`training_updates=0`、`cloud_calls=0`、`scheduled_tasks_registered=0`、`production_src_edits=0`、`historical_inputs_modified=0`、`env_step_calls_e2=0`、`env_step_calls_readback=0`、`offline_torch_checkpoint_load_only=true`。`commands.json` 记录两臂草案配置检查命令均退出 0，日志为 `logs/check_start_conditions_F.log`、`logs/check_start_conditions_R.log`（末行均为 `[PASS] 起点口径链一致`）。`TrainFleetEnv.step` 在准备进程内被禁用，未产生仿真步。

| E1 读数 | 结果 |
|---|---|
| 对照与隔离 | H1 冻结 YAML 为基线（`591b58ec…4bdda4b`）；F/R 差异仅 `name`、三目录、`follower_chase_fast_policy=true`、`follower_chase_fast_supply=learned/rule`；运行时读回 F `learned`、R `rule` 且 `follower_chase_fast_policy=true`，env step 调用 0 |
| 参数与样本开销 | 慢策略 37,508 + 价值 185,347 = 222,855；快策略 36,355 + 价值 9,473 = 45,828（占慢策略 20.56%）；单条完整线路慢样本 8,220，F 快样本 54,788，R 可训练快样本 0（规则回调 54,788）；训练上限每臂 2,520,000 环境步、F 5,040,000 快样本 |
| D4 实测开销（仅短窗活性） | rule env step 均值 0.013998979 s、learned 0.018477896 s、比值 1.3199、差 4.479 ms；3000 步短窗不构成整程吞吐结论 |
| 预列判据与待批 | 冻结 §0.5 硬线（peak≤1500 kN、band≥0.9、rear=0、49.6 km 线路到 49,600 m 完程且 `smoke=false`）；预列 BC/ep5/ep10/ep15/ep20 配对表、末两点与多集判读、目标缺失/共同覆盖/相对速度/请求到出力审计、失败即停条件；新阈值均归入 D1–D7 待负责人/方法学家批准（D7 为正式训练窗前硬阻断） |

| E2 实测项 | 结果 |
|---|---|
| 专家源与行数 | 仅 H0 `eval/rule`（`zero_residual`）；27,394 步 × 中/尾两列 = 54,788 行、8 维观测，NaN 0；H1 只作覆盖核对且 5 个旧 H1 原臂覆盖数与 `R2_expert_labels.json` 中 middle/tail 全字段一致（H1 各臂步数/开关/缺失计入 `e2_bc_data_verification.json`，不混入训练） |
| 标签与端点 | 开关 on 18,024 行（32.90%）、off 36,764 行；`target_valid=false` 3,150 行（开启 2,297 行）；顶端端点 374 行全在中列且全在训练块，底端 0；`labels_from_fast_events` 54,788 行逐行核对 0 失配，`expert_label_from_detail` 一致 |
| 时序块划分 | 连续 512 步时间块 54 个（末块 258 步）：训练块 0–42 共 43 块 = 22,016 步/44,032 行（active 15,222、off 28,810、top 374）；留出块 43–53 共 11 块 = 5,378 步/10,756 行（active 2,802、off 7,954、top 0）；raw step id 唯一、重复签名 0、跨 split 重复 0、split_helper 拒绝重复 |
| 既有 BC 与缺口 | H0/H1 `bc_warmstart_judge.json` 均 `pass=true`、`n_samples=82182`（3 个列车 agent × 27,394 步，非 3 集）、6,000 epochs、无快字段；缺口 E2-G1 缺已批快 BC 判据、G2 未实跑快 BC 拟合、G3 未实跑采集等价性、G4 留出段无顶端端点、G5 原始快 BC 数据未持久化 |

| E3 项 | 结果 |
|---|---|
| 分阶段预算估算 | 旧窗实测 6.4753 h（含暂停与双臂并发）；双频两臂本地总窗估算 8.0–11.0 h，建议 12 h 累计上限偏紧；10 个冻结评估点 1.7–2.2 h / 3.5–4.5 GB；BC 准备 1.5–2.2 h（快 BC 拟合 15–45 min 为估算）；RL 段 6.2–8.5 h；训练产物 4.5–6.0 GB，建议可用磁盘≥12 GiB；两臂训练内存估算 4–6 GiB，建议可用 8 GiB，峰值 RSS 未实测（R8） |
| §0.8.2 / 缺口 | G1 六问：Q1 判据部分待 owner，Q2 对标物待独立方法学家，Q3 从头属性待确认，Q4 双臂编排与确定性快评待实现/演练（`reward_pilot.py`/`handoff_pair.py` 仅支持历史/H0/H1/P3），Q5 ADR-070 护栏适用性待确认且未发现明确续训平台下限检查，Q6 未来窗口 closer 未注册/读回（现有 `w8mul_closer_*` 为 Disabled，G1 Q6 未满足）；G2/G3 待批阈值与新演练；R1–R8 已逐条列在 `e3_prewindow_checklist.json`（含快 BC 未演练、整程双频未测、串并行/续跑未生产尺度演练、方法学家未建） |
| 方法学输入与调度草案 | `e3_methodologist_design_input.yaml` SHA-256 `d3b1a6015d532155e8bdc0740836c214274919ccfeac37605116750a480464b7`；`e3_methodologist_input_check.json` `pass=true`、`top_keys_allowed_only=true`、无结果类顶层键/禁用文本；`methodologist` 未建（D7 阻断）。调度草案仅按需单次启动、无周期/重复触发、互斥锁 + `launch_anchor` 累计计时、结束/中断清理；未注册任何任务 |

证据目录 15 个文件及 SHA-256：

```text
c738e1a159b583e75ee775592c028cd699abd609b2f2d7ab750fe7f072450c79  commands.json
e60d61678e08359884ab3eda36d3f096cc03f7f38d52a1101cab47817c92b0ee  configs/e1_proposed_config_F.yaml
92503ac9e02d9b6206f47472f31e2026300085bbcfbea8a0d4f173ad3a5b342c  configs/e1_proposed_config_R.yaml
1236f42138ac3ac6475d8af1d0f26f19abb921279c983330c5980a4c50e0334a  e1_protocol_draft.json
37b6bff1651f1755a6cff376167efdf300f795364f71c45c3d36def8ba31f0d7  e2_bc_data_verification.json
1bc4604fb55ce810a8095b3489dc874b7c3560e4dbd66cd1396850416afc471d  e2_bc_split_table.csv
a1b813c3cb8d1dc187178d888ac48039a4c7592bdd74641320d2172793bc5842  e3_budget_estimates.json
d3b1a6015d532155e8bdc0740836c214274919ccfeac37605116750a480464b7  e3_methodologist_design_input.yaml
70250657ed1b018210dbe512460ce19d16cad329005cd1d6e3965fa5c748b265  e3_methodologist_input_check.json
aec97f16a7e63beec3c47b912c02b0bce0ed6a91d689b2284d950851946c7333  e3_prewindow_checklist.json
c4d07baa870adf9b6cf4818458f885079ad3ab3721996757fbca688204306d01  e3_scheduler_draft.json
aa0a28f5e24d4c7b39a6ecfc7ec257cd651656041bef9de259b717ffb6d52b00  logs/check_start_conditions_F.log
0789b5173c410f2015aa78f42fa8e67505d2b725b8dcfdd45137e8a40adaa6c0  logs/check_start_conditions_R.log
8e864da2852950668d3705cea8e573dd3a4454681f8b620d4e7bc36dc0fb31f3  logs/input_hashes.json
aef1b1fe1cc22d2f49b8f7c60e6cdb527703c73245d6fb7faabcdba27eb41796  logs/prep_run_meta.json
```

收尾：WSL 仓库根运行 `bash scripts/check_all.sh`，退出 0、`[GATE OK]`（7 个守卫全过；claim 台账 31 条历史 WARN 与文档会话字样 6 条历史 WARN 不阻塞，非本批新增）；改完三份白名单文档后复核 `protected_docs.sha256`（`4b032508…5ab59b15`，555 项）逐文件 `diff` 通过、输出 `MANIFEST_AFTER_DOCS_OK`；无相关残留进程/任务；仓库 HEAD 仍为 `83b2b53eb754cd7091a7b5fd9cd097f4b3bd6454`，未执行 `git add`/`commit`/`push`。执行仅覆盖 E1–E3 离线准备，未越界到 E4 实拟/整程/训练或云资源。

## 2026-12-20 · 双频配对离线准备独立验收

**E1–E3 按勘误通过，仅限离线准备。** 交付目录 `outputs/logs/review/chase_dual_rate_e1_e3_prep_20261220/` 原件保留。验收目录 `outputs/logs/review/chase_dual_rate_e1_e3_acceptance_20261220/` 含独立脚本、两份 JSON、修订设计草案、源码快照和指纹，`evidence_sha256.txt` SHA-256 `de9ec0bb1b59a3b1953d9e23978a2ed87ea5b2d5095d7ba263cf5ead17a8b3c9`。项目目录下执行，均退出 0：

```powershell
$d = 'outputs/logs/review/chase_dual_rate_e1_e3_acceptance_20261220'
D:\Anaconda\python.exe -X utf8 "$d/check_archive.py"
wsl.exe -e env OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 /home/chano/miniconda3/envs/traffic_rl/bin/python "$d/review.py"
D:\Anaconda\python.exe -X utf8 "$d/prepare_review_input.py"
D:\Anaconda\python.exe -X utf8 -m pyflakes scripts/probes/chase_dual_rate_e1_e3_prep.py "$d/prepare_review_input.py" "$d/review.py" "$d/check_archive.py"
```

- **完整性与配置**：逐项核对交付 15 文件、490 份所列输入、212 份源码的树摘要及历史 H0/H1 评估表。另存准备脚本、历史重建辅助脚本、设计检查器与多集判决器哈希。两份 YAML 经正规解析、注册构造环境与智能体，禁止调用 `step`，独立复验两次输出逐字节相同。两臂慢策略和价值网络共 222855 参数，拟合前 26 个张量一致；F 多 45828 参数，快折扣 0.9998999549714793、GAE λ 0.9990009450780426、私有种子 1000005、默认 PPO 学习率 0.00002。仅核实当前构造行为，未批准训练参数。
- **专家数据**：用 H0 初态和原始轨迹，按前列当步、本列前一步构造只读状态，从生产观测与标签函数逐步重算，并用归档协调牵引核对列距误差。54788 行、54 个时间块、两列分段 CSV 全项一致。训练/留出分别 44032/10756 行，开启 15222/2802 行，触顶 374/0 行。快观测成对步签名无重复。H1 五点只反解核对开关和触顶数。留出开关标签熵 0.5735852661、开启行归一化速度方差 0.0143333449，均为描述量，未用留出数据拟合。控制时点不可算 3150 行（其中 2297 行开启），与步后评价缺失 3758 列步时点不同。该留出只检验单轨迹快策略，慢 BC 使用整条轨迹。
- **验收勘误**：`overall_prep_pass` 只汇总指纹、配置差异、起点、设计格式与进程检查。`reward_pilot.py` 的臂名和同步逻辑均未支持 F/R；`fleet_spec.py` 当前快通道总通过条件仅检查训练判读有限及非空，未强制留出表现。串行时不能让第一臂等待尚未启动的第二臂。`judge_window_multiset.py` 还要求可区分点比例达 75%，四点至少三点严格超过 5% 且方向一致；不能只比中位数。自身 BC 增量、同接口差异、绝对表现分别报告，任何新阈值仍待批。修订的 `methodologist_design_draft.yaml` SHA-256 `a3680dbb11ac3800e7762ff57c4fbc6e04ca3139c230ffc103b47899977dd413` 已过 `check_design_file` 顶层格式检查；未建正式审查包、未取得独立方法审查结论。
- **预算勘误**：原 8–11 h 基于两臂并发，设计稿为同机串行。`train_runner.py` 在内联评估前写逐集 `time_s`。旧 H0/H1 各 20 行 CSV 独立求和为 12335.3/12213.7 s。用 H1 作为两臂基准，慢 BC 每臂采集加拟合 4578 s；沿用拟议的 F 快拟合 15–45 min 和十次评估 1.7–2.2 h，各只计一次。F 训练段按旧 H1 的 1.3–1.6 倍，若 R 按原速则合计 12.30–14.31 h，若 R 同倍数则 13.31–16.35 h。历史并发负载与未来串行不同，未计中断、启动等待、资源争用变化，非实测区间或授权上限。真实吞吐、内存及存储仍须实测。未启动拟合、仿真步、训练、调度或云资源。

**新交接指纹**：旧基准通过，验收方更新计划后 555 项中仅 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 改变。WSL 仓库根执行，执行方遇差异只报告，不改基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/chase_dual_rate_e1_e3_acceptance_20261220/protected_docs.sha256
  echo "c2928cef1e9fe37d73ea9bc6a67b6e3ea36e98e7b742ce915c5f279e384904f3  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-20 双频实验 E4 本地最小实现与离线合成验收

在本地工作区完成 E4 范围：双频 F/R 串行编排、BC 产物留存、双频验证/请求审计/共同覆盖/草稿判断、本地调度入口与离线合成验收测试。未运行真实训练、未调用模拟环境 step、未执行真实实验 BC 拟合、未注册计划任务、未使用云资源、未执行 git add/commit/push，也未进行独立方法学审查。D1-D7 仍未获批准，所有判断输出标记为 `DRAFT_ONLY_NOT_APPROVED`，临时目录测试中的 owner/criteria 文件仅作合成夹具，不代表正式批准。既有工作区未提交改动未被回退或归入本批。

改动文件：`src/trainer/reward_pilot.py`（F/R 臂与配置校验、无等待 BC 发布、BC 评估前双侧一致性检查、双频评估协议/请求链审计/安全门、更新阶段前置门与输入哈希）；`src/trainer/specs/fast_chase_spec.py`（拟合前后 RNG 摘要、基率熵/端点覆盖/草稿门控标记，明确 draft_only/approved=false）；`src/trainer/specs/fleet_spec.py`（保留慢策略数据、逐原始步逐列快速标签、权重摘要、时间块切分、采集阶段停靠点与拟合前后 RNG 摘要，草稿门控与产物完整性校验）；`src/trainer/train_runner.py`（双频 collect/fit 阶段停靠点与更新阶段前置门）；新增 `src/trainer/dual_rate_e4.py`（双频 BC 双侧验证、请求到执行链审计、同协议配对/共同覆盖统计、审批与更新门、负向草稿分类）；新增 `scripts/local/dual_rate_pair.py`、`dual_rate_pair.ps1`、`dual_rate_pair.vbs`（串行本地调度、独占锁、不可变启动锚点与累计时限、重复触发拒绝、分阶段停止、中断恢复不覆写已验证产物、更新阶段需批准/判据/产物）；新增 `tests/test_dual_rate_e4.py`（假采集器、合成权重与临时目录经真实调度入口的 10 项验收测试，覆盖正常串行、错臂、权重/慢数据不一致、缺列/跨段重复、重复触发、累计超时、中断恢复、安全/完赛失败、阶段停止与四类负向草稿分类）。

执行命令与退出码（日志均在证据目录）：`manifest_check.sh` 退出码 0（`MANIFEST_OK`，基线 `protected_docs.sha256` SHA-256 `c2928cef1e9fe37d73ea9bc6a67b6e3ea36e98e7b742ce915c5f279e384904f3`，555 项；编辑白名单日志后再次运行通过）；`python -m py_compile ...` 退出码 0；`pyflakes`（新增/改动的 E4 脚本与测试）退出码 0；`python -m pytest tests/test_dual_rate_e4.py -q` 退出码 0（10 项通过）；旧回归 13 个测试文件退出码 0（158 项通过）；`bash scripts/check_all.sh` 退出码 0（`[GATE OK]`）。

已知缺口：D1-D7 未决（D7 仍阻塞正式训练，`fast_learning_rate` 维持隐式回退不变）；采集阶段有意停止后恢复为失败关闭（保留采集产物但不覆写，尚未支持从已保存采集数据直接拟合）；真实训练/评估链路未被本批合成验收实际执行（旧回归通过）；逐对绝对判据需预先批准的 criteria 配置（D6 未决），默认草稿判断不自动沿用历史 viol 上限也不会给出正式阳性通过；任务计划包装脚本未注册、未实机执行，未注册 closer；F/R 完整 PPO 与真实固定点评估未运行；证据目录 `outputs/logs/review/chase_dual_rate_e4_acceptance_20261220/` 含 `e4_summary.json`、`source_hashes.txt`、命令/日志/退出码、前后基线核对日志与 `evidence_sha256.txt`。

## 2026-12-20 · 双频配对入口独立验收

**E4 未通过，原自测不能证明更新前检查与恢复可靠。** 交付证据清单 `3f86085357e945881377189b67c50fdf0f0d7bd665f5c459140f0df807d7b8a6` 已逐项复核，34 项证据、9 项源码与测试均匹配。与 E1–E3 源码快照比较，`src/` 四改一增与回执一致。HEAD `83b2b53eb754cd7091a7b5fd9cd097f4b3bd6454`。独立归档 `outputs/logs/review/chase_dual_rate_e4_independent_20261220/`，`reviewed_files.zip` 保存被审九文件，未改执行方原件。

**重放与范围**（WSL 项目目录，Python 3.10）。下列第一条退出 0 表示成功记录现状，验收看 `review.json` 的逐例行为。临时目录、假采集器、合成权重，禁止实际环境步、真实调度工作进程、Adam 步和两类策略更新。真实 `fleet_spec` 读取内存中 600 组合成事件，F/R 慢数据各 1800 行且相同，F 快标签 1200 行，切分检查通过，止于采集。Windows `D:\Anaconda\python.exe -X utf8 -m pyflakes` 检查独立脚本退出 0。

```bash
d=outputs/logs/review/chase_dual_rate_e4_independent_20261220
py=/home/chano/miniconda3/envs/traffic_rl/bin/python
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
"$py" "$d/review.py"
```

**测试口径复核**：原归档 `pytest_e4.log` 和 `pytest_legacy.log` 分别为 10、158 项，原命令退出 0。独立复核给两组加同一拦截，用上述环境运行下列命令，`pytest.log` 记录 130 通过、38 项均因拦截退出，整体 rc=1。新增 E4 10/10 通过；38 项全部来自旧回归（双频 17、牵引移交 11、双频修复 4、BC 初速 3、P3 2、奖励 1），全部报 `real TrainFleetEnv.step prohibited`。例如 `tests/test_fast_chase_dual_rate.py:82` 真实调用 `env.step`。这是为核对范围而设的拦截，不是旧代码新增 38 项回归失败。交付方“零模拟步”只适用于 E4 合成验收，不适用于完整旧回归；单测调用也不等于启动真实实验。

```bash
read -r -a old < outputs/logs/review/chase_dual_rate_e4_acceptance_20261220/pytest_legacy_command.txt
"$py" -c 'import pytest,sys
from unittest.mock import patch
from src.environments.train_fleet_env import TrainFleetEnv
with patch.object(TrainFleetEnv, "step", side_effect=AssertionError("real TrainFleetEnv.step prohibited")):
    sys.exit(pytest.main(sys.argv[1:]))' tests/test_dual_rate_e4.py "${old[@]:3}" --tb=short
```

**阻断反例（均限合成夹具）**：

- `train_runner.py:152–158,188–222`：真实注册构造、保存及加载初始权重。无批准，普通恢复调用更新检查一次，被慢权重不匹配拦下；只把阶段换成 `collect` 或 `fit`，检查调用均为零，均到达课程解析并被独立探针截停。恢复关闭预热，原本设在预热分支的阶段退出失效。未运行训练循环。
- `dual_rate_e4.py:450–522`：双侧 BC 正例通过，删掉批准及判据文件会拒绝。但保留合成批准，判据仅剩 `{"approved":true}` 仍过门。依次单独换成坏轨迹、空结果、错臂标记、错权重摘要、协议失败、请求审计失败，六例仍过更新检查。`audit_dual_rate_eval` 还接受全零重复步号、越界 x、错误解码下界、缺 `fast_safety_events` 的四例；其 `safety_events_present` 写死为真。解码正本见 `train_fleet_env.py:2310–2315`，采集字段见 `paired_reward_collector.py:149–208`。
- `dual_rate_pair.py:318–325,536–720`：F 拟合期间写 STOP 仍派发 R；已有 BC 评估停靠点，重复启动虽被拒绝却写入 FAILED，合法恢复随后被拒；20 集权重配 19 行历史时恢复参数回落到 BC 纯权重。采集停靠后拟合明确拒绝，按披露的限制保留。静态核对：第 351 行无时限等待，阶段间才核时；第 298–304 行会删残缺评估；第 489 行先派发更新再补评，最后一集缺评估时还须处理 `resume.py:87` 已达总集数的拒绝。PowerShell 第 24、51 行恢复启动的是仅携带标签的任务，VBS 第 5、14–16 行默认 `run` 且不等退出。包装脚本未注册或执行。

**交接**：按 [RESULT](RESULT.md) 顶部原范围返修。复验后建议冻结可复现单元。只读核对发现 `src/trainer/dual_rate.py`、`src/trainer/pilot_resume.py`、`src/algorithms/fast_chase_agent.py`、`scripts/probes/paired_reward_collector.py` 等必要依赖尚未跟踪。当前不宜只提交九文件，也不得整树收录。未暂存、提交或推送。

**独立证据 SHA-256**（归档目录内）：

```text
fbe24170d1b5d13dbab5967378963844afd0b70998f7b977c1448037d7ab2562  reviewed_files.zip
d25a33624f7ac087f5544723d5d0a7d7692fd6a68126cf3a2198ee0a17d4c889  review.py
472e5496c703007713fa5ce09de9db5cf722501a95f2768fbe340ba03e09d055  review.json
f4a505756330273ec49e6310f0fc46602817fb0fcd5b588cc6ac217e707d2ed3  pytest.log
```

**新交接指纹**：旧基准核对通过，验收方改计划后 555 项仅 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 变化。下列命令从 WSL 仓库根执行。执行方遇差异只报告，不改基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/chase_dual_rate_e4_independent_20261220/protected_docs.sha256
  echo "0353c03a78eb2c2a02d1413099e795e2f416bfe029c2d8a3b61e3e543c66e621  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-20 双频配对 E4 返修与离线复验

按 [RESULT](../RESULT.md) 顶部三组返修任务与 [独立验收](LOG.md#L932) 阻断项，在本地完成 E4 范围返修，未新增研究任务；未运行真实训练、未调用模拟环境 `step`、未做真实实验 BC 拟合、未注册任务、未使用云资源、未执行 `git add/commit/push`，未做独立方法学审查。旧独立验收目录只读未改。

返修内容：
1. **训练入口与更新条件**：`run_training.py` 与 `TrainRunner.run()` 在 `os.makedirs`、心跳、metadata、env 构建、load 之前经 `dual_rate_entry_guard` 拒绝未知 `DUAL_RATE_STAGE`、`--resume` 与 `collect`/`fit` 矛盾组合、合成验收目录误入真实执行；合成目录的 `--resume` 更新路径仍先调用同一更新检查一次再拒绝，无训练副作用。`approval_status`/`validate_approved_criteria` 要求完整已批判据：`approved=true` 单独存在、缺 `absolute_gate` 字段、字段无效/布尔、草稿状态/草稿标记、错 tag/arms 均拒绝；草稿 BC 结论不替代批准。非合成临时夹具在截断的 `TrainRunner.run()` 中于课程解析前调用同一更新检查一次。
2. **逐点复核评估证据**：新增共享 `verify_dual_rate_eval`/`write_eval_markers`，新评估（`evaluate_checkpoint`）、恢复复用、更新前门禁与固定点完成检查共用。逐点核对对应臂与时点 checkpoint payload、SHA-256、原始 `result.json`、`trajectory.npz`、`intervals.json`、摘要重算、协议、请求到执行链审计与安全门；损坏/空结果/错臂/错权重/协议或审计失败均拒绝，已核验文件或标记改动即停。审计核对两步列行数、连续唯一步号、`b` 开关、`v_req` 界、F 归一化请求与速度映射、R 规则供给、解码下界公式、安全事件记录及控制器/环境/实际出力数组；允许保护层依法否决/修改请求。合成采集器与正例按生产字段构造；仍拒绝增加/缺失跟随列与跨段重复。
3. **停止与恢复**：调度准入检查只读，重复触发/终态/STOP/输入变化拒绝时不新增 `FAILED`、不改任何文件（测试比较完整文件集合并验证拒绝后可合法恢复）；锁 pid 仅通过准入后写入。每次派发前与受监管子进程内检查 STOP 与同一 `launch_anchor` 累计时限，超限终止进程组并收回退出码；F 拟合期间 STOP 不启动 R。严格 `_update_resume_args` 拒绝 20 集权重配 19 行历史与已满 20 集重开，不回退 BC 纯权重；最后更新完成但缺固定点评估时只从可核验 checkpoint 补缺项，不派发训练 worker，不覆写已核验产物；不完整未核验评估移入隔离保留而不删除；采集停靠后拟合仍明确拒绝并保留采集产物；PS1 恢复动作带 `resume`，VBS 同步等待并 `WScript.Quit rc` 传递退出码。

改动文件：`src/trainer/dual_rate_e4.py`、`src/trainer/reward_pilot.py`、`src/trainer/train_runner.py`、`run_training.py`、`src/trainer/specs/fast_chase_spec.py`、`scripts/local/dual_rate_pair.py`、`dual_rate_pair.ps1`、`dual_rate_pair.vbs`、`tests/test_dual_rate_e4.py`（18 项）、新增 `tests/_fake_dual_rate_collector.py`。

命令与退出码（全部记录于证据目录 `outputs/logs/review/chase_dual_rate_e4_rework_20261220/`）：
- `manifest_before`：退出码 0（MANIFEST_OK）
- `py_compile`：退出码 0（0）
- `pyflakes`：退出码 0（0）
- `pytest_e4`：退出码 0（18 passed）
- `pytest_legacy`：退出码 0（158 passed）
- `rework_probe`：退出码 0（40/40 cases pass）
- `wrapper_offline`：退出码 0（overall_pass true）
- `check_all`：退出码 0（[GATE OK]）
- `rework_probe.json`：`overall_pass=true`，40 项（40 通过）；`wrapper_offline_check.json` 含 PS1 AST/动作检查与临时 VBS 退出码 7 传递。
- `pyflakes.log`：新增/改动 E4 文件与测试退出码 0。
- 收尾门禁 `bash scripts/check_all.sh` 退出码 0（`[GATE OK]`）；改完三份白名单文档后复核 `protected_docs.sha256`（新基线 SHA-256 `0353c03a78eb2c2a02d1413099e795e2f416bfe029c2d8a3b61e3e543c66e621`，555 项）通过、LOG 末尾指纹检查通过、再跑门禁通过，`evidence_sha256.txt` 记录目录清单。
- 版本冻结只读候选：`readonly_freeze_candidate.json`（未暂存、未提交、未推送；列出未跟踪依赖、需拆混改文件和排除项）。

已知限制：D1–D7 仍未批（`fast_learning_rate` 默认回退未改）；真实整程训练/评估未运行；采集停靠后不提供离线拟合器（按披露限制保留）；旧回归包含实际调用模拟环境 `step` 的单元测试，单独计数，不计入 E4 零模拟步证据；任务计划包装未注册未实机执行，closer 未注册。**停止于离线复验交付。**

## 2026-12-20 · 双频入口与对照证据复验

**E4 返修仍未通过。** [交接单](RESULT.md)顶部列出剩余范围。交付目录 `outputs/logs/review/chase_dual_rate_e4_rework_20261220/` 下 `evidence_sha256.txt`（`5c1d8d93ed9687fb1728ba9c58faf0969035a06e12d9c9107ea24ec1692978ef`）45 项、`source_hashes.txt`（`d76ed94ab0995f9d26713cb24753ab1f63534e71377d430853c9e9ab0ee3da5b`）11 项逐件匹配。交付侧专项 18、旧回归 158 均有通过日志与 rc=0；旧回归包含环境步。独立加环境步拦截运行全套专项在 230 s 被工具中止（rc=143，无完整结果），查交付原日志耗时 521.36 s，未重启整套。单独重放交付探针 **40/40 通过**，含批准及标记篡改、重复启动后恢复、F 停止不启动 R、历史缺行与末点补评；只用合成数据，无真实训练或模拟步。包装脚本以交付离线回执为限。

**复现**：WSL 项目目录，独立目录 `d` 的 `reviewed_files.zip` 保存原 11 文件及采集器、双频代理、配置解析器。下列 Python 命令各 rc=0，后两项输出的是实际行为，退出码不是判定。Windows `D:\Anaconda\python.exe -X utf8 -m pyflakes` 检查独立脚本 rc=0。重放时用新临时路径，勿覆盖归档。

```bash
d=outputs/logs/review/chase_dual_rate_e4_rework_independent_20261220
src=outputs/logs/review/chase_dual_rate_e4_rework_20261220
py=/home/chano/miniconda3/envs/traffic_rl/bin/python
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
tmp=$(mktemp -d)
"$py" "$src/rework_probe.py" --out "$tmp/probe.json"
"$py" "$d/review.py" > "$tmp/review.json"
"$py" "$d/crosscheck.py" > "$tmp/crosscheck.json"
```

- **入口**：非合成标记临时目录、真实注册构造和初始权重，无实验批准。`review.json`：`resume + collect/fit` 均先拒绝；正常恢复调共同检查一次并被缺少合规 BC 拦住。只改 `reward_pilot=false`，更新与空阶段均零次检查到达课程解析，已在此截停。`dual_rate_e4.py:96–125` 识别配对，`train_runner.py:52,216–220` 又以可覆盖的开关决定是否验证配置和批准。`dual_rate_pair.py:407–414` 正常调度更新走空阶段。`crosscheck.json` 验证 CLI 同样在被截停前尝试创建日志目录。另测无恢复来源的显式更新触及 BC 采集入口，已在采集前截停。
- **慢决策周期**：已标记产物改动能拒绝。首次标记前，以 63 步、10 步一决策、7 个决策、末段 3 步及按生产函数汇总的奖励项为正对照。分别改周期、决策数、尾段、原始参数，或将参数、分段和奖励全部改为每步决策，五例均被接受。`dual_rate_e4.py:1206–1216` 仅检查步数和周期为正。生产格式见 `paired_reward_collector.py:126,247,302–314`。
- **规则供给**：核对 D4 归档事件哈希，离线通过生产 `Recorder.arrays(10)` 重组快事件，其他列用占位值，仅验证事件审计。F/R 各 6000 条通过，重复步号拒绝。R 全部与控制时点双精度规则逐条相符；第 235 步尾列保持观测和开关，将请求由 17.514331035929725 改为 14 m/s，依式同步改解码下界，审计仍通过。`dual_rate_e4.py:967–970,1037` 只排除有限学习输出，未核实规则。规则来源 `dual_rate.py:36–41`、`fast_chase_spec.py:64–93`。此反例只涉及临时副本；不表示原 R 运行错用规则。
- **冻结**：只读对照 `git ls-tree -r --name-only 83b2b53 -- .` 与候选，实际 `input_hashes` 依赖的 `scripts/local/reward_abc.py`、同名 `.ps1` 与 `.vbs`、`scripts/cloud/reward_abc_cloud.py` 均未列入且不在 HEAD。两项候选测试还直接导入未列入的 `scripts/probes/chase_dual_rate_d_probe.py`、`scripts/local/p3_ab_pair.py`。文件与外部速度表哈希见 `crosscheck.json`；这是已知缺项，尚未验证独立检出可复现。未暂存、提交、推送或注册任务。

**独立归档 SHA-256**：

```text
bfee192cc8f7792d31e355b954fd0b28466767e6df116b906bcef6b25df53de4  reviewed_files.zip
6c68e02d13582c62d604df4098a6459a2ceb6bfb8572755521f7ae69192478e3  review.py
4f8eceecb4d8bd0dbbf51a430493c50d77e929af1e6f73db9228ae8cf8fd7a64  review.json
ad5a288f8b94827b27b3a04f4bb7d83faf490afcce7c80f1491ded2651a99274  crosscheck.py
2d0f74abeffd693ece35cf1929b622ccbc1496784342188c19846ff15b61377a  crosscheck.json
653882d763a046a22e5fa0913791f116a3b07fbbd1d935ef07c41a3534363203  probe.json
584720b68ea13b252e0d7ffd9767fc48523538ba70b4c3fb25bab62d74add104  probe.log
```

**新交接指纹**：旧指纹已核对，555 项仅验收方维护的 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 变化。WSL 仓库根执行；执行方如遇差异只报告，不重建或覆盖基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/chase_dual_rate_e4_rework_independent_20261220/protected_docs.sha256
  echo "ce575adf974aad89e6c22870d1ee94c1354846169a67d44f97fc765c477191f2  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-20 · 双频入口与对照证据复验返修

**E4 第二轮返修完成，`round2_probe` 32/32 通过。** 范围限 [RESULT](../RESULT.md) 顶部三项反例与冻结清单补全，无新研究任务；未跑真实训练/环境步/真实采集拟合、未用云资源、未注册任务、未执行 git 暂存/提交/推送，未做独立方法学审查。旧独立归档只读未改。新证据目录 `outputs/logs/review/chase_dual_rate_e4_final_rework_20261220/`。

改动：`src/trainer/dual_rate_e4.py`（实际配置入口/恢复来源门、慢周期与分段求和校验、R `obs_detail` 重算与观测一致性审计）、`src/trainer/train_runner.py`（实际双频路径无条件共同更新检查）、`scripts/probes/paired_reward_collector.py`（保存 `fast_obs_detail_json`）、`tests/_fake_dual_rate_collector.py`（生产格式正例含慢周期分段与观测细节）、`tests/test_dual_rate_e4.py`（新增入口绕过、63 步周期反例、R 阈值/裁剪/篡改/安全否决与 D4 归档重放测试）。

```bash
# 全部日志/命令/退出码在证据目录；WSL 项目目录，OMP/MKL=1
bash outputs/logs/review/chase_dual_rate_e4_final_rework_20261220/manifest_check.sh  # 0, MANIFEST_OK (555, ce575adf...)
python -m py_compile ...  # 0
python -m pyflakes ...  # 0
python -m pytest -o addopts= -q tests/test_dual_rate_e4.py <group1 13 nodes>  # 0, 13 passed in 49.53s
python -m pytest -o addopts= -q tests/test_dual_rate_e4.py <group2 5 functions/6 items>  # 0, 6 passed in 142.39s
python -m pytest -o addopts= -q tests/test_dual_rate_e4.py <group3 3 nodes>  # 0, 3 passed in 70.48s
python -m pytest -o addopts= -q tests/test_p3_ab_pair.py tests/test_handoff_pair.py tests/test_fast_chase_dual_rate.py tests/test_dual_rate_rework.py tests/test_dual_rate_rework2.py tests/test_dual_rate_rework3.py tests/test_chase_dual_rate_d_probe.py tests/test_pilot_resume.py tests/test_follower_traction_handoff.py tests/test_fleet_bc_initial_speed.py tests/test_reward_abc.py tests/test_reward_abc_cloud.py tests/test_paired_reward_collector.py  # 0, 158 passed in 93.52s (contains env.step unit tests, listed separately)
python outputs/logs/review/chase_dual_rate_e4_final_rework_20261220/round2_probe.py --out .../round2_probe.json  # 0, 32/32
python outputs/logs/review/chase_dual_rate_e4_final_rework_20261220/freeze_indirect_check.py  # 0, no missing local imports
bash scripts/check_all.sh  # 0, [GATE OK]
```

- **入口**：`reward_pilot=false` 覆盖加本臂恢复在 CLI 与运行入口的 update/空阶段均先拒绝；开关、臂、目录、未知阶段、`resume+collect/fit`、无恢复或错臂恢复、关闭快开关均拒绝且完整文件集合不变、无预热/课程解析；非合成夹具在合法本臂 BC 恢复的空阶段与 update 均到共同更新检查一次（随后被缺 BC 组拦下）。
- **慢周期**：共享校验核对原始 args、`metadata.eval_args`、`intervals.json` 与 `decision_reward_terms`；63 步正例 7 次决策/尾段 3 步通过；错误周期/计数/尾段/参数/全套自洽 1 步与缺分段项均拒绝；新评估错误周期不写标记，恢复认领复用同检查。
- **R 规则**：审计从 `obs_detail` JSON 校验位置/间距与 `fast_obs` 一致并重算 `expert_label_from_detail` 的开关/请求，再核解码；25m 阈值等/略高、限幅、合法否决通过；翻开关/替换请求并同步下界拒绝；D4 归档经 `Recorder.arrays` 重放 F/R 各 6000 事件通过，R 第 235 步尾列替换 14 m/s 被拒。
- **冻结清单**：新增 4 个输入哈希依赖脚本与 2 个直接测试导入脚本；外部速度表路径/哈希单列不纳入 Git；HEAD+候选核对无缺项，22 个未跟踪 Python 候选文件间接导入无缺项；14 个必需混改文件与单独 handoff/paired-pilot 文件区分标注；只读未暂存/提交/推送。
- **收尾**：`source_hashes.txt` 记录源码/测试哈希；改白名单文档后 `manifest_after.log`、`fingerprint_check.log`、`check_all_after_logs.log` 及 `evidence_sha256.txt` 结果见证据目录与 `e4_round2_summary.json`。**停止于离线返修交付。**

## 2026-12-20 · 双频配对入口离线终验

**E4 离线通过，关闭三项阻断和候选清单补缺。** 未批准真实采集、拟合、评估或训练，未做独立方法审查、注册任务、使用云资源或暂存、提交、推送。`DRAFT_ONLY_NOT_APPROVED`。下一步见 [RESULT](RESULT.md)。

- **交付核对**：`outputs/logs/review/chase_dual_rate_e4_final_rework_20261220/` 的 `evidence_sha256.txt`（`32674bc76db0c19246160f9550c38235bc1ef63439ab3a4f4cc3a641c6fb58b3`）45 项与 `source_hashes.txt`（`27d3a36f73464bf9ff03fbc1d9080e7616f7519530367921ed3f9fb71aad50cb`）10 项一致。与上轮验收快照比，改动恰为回执五文件。交付旧回归 158 通过，含模拟环境步，未计为本次独立重跑。
- **独立重放**：下列命令各 rc=0。`round2_probe.py` 重放 32/32。`replay.py` 核实上轮两个独立脚本的哈希后复用原用例，仅为旧事件补回归档的 `obs_detail`。`reward_pilot=false` 在空阶段和更新阶段均先拒绝，CLI 未创建目录，运行入口未进入预热或课程解析；正常本臂恢复到达共同检查一次，缺双侧 BC 被拦截。63 步正例通过，五个慢周期反例均拒绝。另取历史 H0、H1 冻结 BC 的原始参数、区间及奖励分量复算，分别 2740、2741 次慢决策，尾段 9、6 步，分段和一致。D4 F/R 各 6000 条快事件通过生产记录器和审计；R 第 235 步尾列改成 14 m/s 并同步改解码，按规则速度不符拒绝。`replay.json` SHA-256 `2e23f02abb7f81b3bf2fd516a2cf1ed35ffdad99a0b6050dc062e55225e12718`。
- **隔离复核**：每组使用全新临时目录，以 `git archive 83b2b53eb754cd7091a7b5fd9cd097f4b3bd6454` 导出代码、配置、测试，再覆盖候选 41 个完整文件（26 个未跟踪、1 个入口、14 个必需混改文件）。只补入核过哈希的外部速度表和 D4 两份归档事件。清空 `PYTHONPATH`，核对导入位置，拦截 `TrainFleetEnv.step`。三组分别 13、6、3 项通过，合计 22 项，21 个测试函数无漏项、无重复，含一项双参数用例。三次覆盖文件和外部输入哈希相同。已补的六项依赖及三个预检脚本均可定位。Windows `D:\Anaconda\python.exe -X utf8 -m pyflakes` 检查两个独立脚本 rc=0。
- **冻结边界**：完整候选可运行上述离线测试，未验证拆分后版本或实际物理步。`freeze_check.json` 核对 213 份源码，隔离版与工作区候选外的差异中 157 份仅换行，另有 `src/train_dynamics/train.py`、`braking.py` 与 `src/evaluation/evaluate_mpc_tube.py`。前两份工作区源码的哈希与 E1–E3 `accepted_sources.zip`、H0/H1 `eval/bc/result.json` 以及 `outputs/results/perf_verify_20261214/bc_e0_final/result.json` 的源码清单一致；与 HEAD 不同。该性能优化的单例 `bitwise_compare.json` 为真，不据此外推新训练。建议单列动力学前置版本，停用的 Tube MPC 不并入。拆分后按实际候选重新核对来源与必要测试。

**终验证据**：`outputs/logs/review/chase_dual_rate_e4_final_independent_20261220/`，`evidence_sha256.txt` SHA-256 `43f971da90924a1bba1abbc24603c2d3fe2e7a22c5bb92f352544e45c40cae8d`，13 项逐一复核。`candidate.zip` 为这 41 个文件的验收快照，不是待提交补丁。WSL 项目目录复现如下；隔离脚本独占创建各组回执，先将其复制到同级新目录，按组串行执行。需要相同 HEAD、工作区候选与外部输入。

```bash
d=outputs/logs/review/chase_dual_rate_e4_final_independent_20261220
src=outputs/logs/review/chase_dual_rate_e4_final_rework_20261220
py=/home/chano/miniconda3/envs/traffic_rl/bin/python
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
out=$(mktemp -d outputs/logs/review/e4_replay_XXXXXXXX)
cp "$d/isolate.py" "$out/"
"$py" "$src/round2_probe.py" --out "$out/probe.json"
"$py" "$d/replay.py" > "$out/replay.json"
"$py" "$out/isolate.py" 1
"$py" "$out/isolate.py" 2
"$py" "$out/isolate.py" 3
```

**新交接指纹**：验收前核对上一基准通过；验收方更新后 555 项仅 `traffic_rl_project/docs/PROJECT_PIPELINE.md` 改变。以下从 WSL 仓库根执行；执行方遇差异只报告，不改基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/chase_dual_rate_e4_final_independent_20261220/protected_docs.sha256
  echo "ef852bae47ed6572ee307ff619bdaace185b94a76b14cd4dbc2e3489ccc9113e  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-20 · 双频冻结范围与 D1–D7 只读核对

**只读交付冻结范围、14 混改文件逐 hunk 归属与 D1–D7 决策表；未批准、未改代码/E4/正本或归档，未暂存/提交/推送，未运行实验/注册任务/使用云资源。** 证据 `outputs/logs/review/dual_rate_freeze_scope_20261220/`（主报告 `freeze_scope_report.json`、`hunk_scope.json`、`review_checks.json`、指纹/门禁日志）。

- 起点 HEAD `83b2b53` 与终验 `group1.json` 41 文件哈希全匹配；14 混改文件 165 hunk：145 纳入、14 排除、6 不可拆（精确行子段与依赖损失见 `hunk_scope.json`；4 个为纯行尾 hunk）。
- 顺序与前置：① 动力学优化 `train_dynamics/train.py`/`braking.py` 独立前置（与 E1–E3/H0/H1/性能结果源哈希相符、≠HEAD；不回退、不混双频；排除停用 Tube MPC `evaluate_mpc_tube.py`）→ ② 先前配对通用依赖 → ③ 双频实现 → ④ 必需测试。外部速度表与 D4 learned/rule 两份事件按哈希单列、不进 Git。
- D1–D7 全部待批/待建（D1 fast LR/系数、D2 快 BC 判据/6000 epochs、D3 增量与 F-vs-R、D4 45000 vs 31500 完程上限、D5 H0 参照、D6 绝对判据/旧 19384 不继承、D7 独立 methodologist `MISSING`）；未设新阈值、未代审。
- 串行估算约 12.3–14.3 h 与 13.3–16.4 h（四点均 >12h，非实测/非已批）；内部锚点累计 12h 不复位；`dual_rate_pair.ps1` 任务时限 14h、STOP 文案固定 12h、check 过期写 STOP 仍 exit 0；`.vbs` 同步并透传 rc。
- 核验：证据目录 `verify_report.py` 19/19（rc=0）；文档前后 `manifest_check.sh` 针对基线 `ef852bae...113e`（555 项）`MANIFEST_OK`；`check_all.sh` `[GATE OK]`。**停止于交回只读范围，待 owner 实际差异复核、行级拆分/范围/预算/包装器批准及 D1–D7 决策后再议本地冻结。**

## 2026-12-20 · 双频冻结范围独立复核

**裁定：只读调查按以下勘误验收。原清单不足以独立复现其列出的测试，改用修正清单申请本地冻结。** `ckb-dev` 基点 `83b2b53eb754cd7091a7b5fd9cd097f4b3bd6454`，暂存区空。未启动真实 BC、评估或训练，未注册任务或提交。E4 离线验收和 H1 `FAIL_MULTI` 不变。

**证据**：`outputs/logs/review/dual_rate_freeze_scope_20261220/` 的 19 份文件全部对上清单，清单 SHA-256 `f8f0d7e797bcfeab4abc95f88ca4862a560b6e42adc3c3b3ebd342248108fbea`。在内存中重放 `verify_report.py` 到写文件前，19/19 与回执相同。独立证据在同级 `dual_rate_freeze_scope_independent_20261220/`，7 份证据的清单 SHA-256 `0a654490d74bd24da7a6363f8622ef7e3be8f3dd08b0883aef9423ee8e823e89`；`adjusted_scope.json` SHA-256 `03a6da22db355efe98203fce4a57307ae4df6fb31c1e55b411b5980ea69aedb6`。文档指纹另列。

**差异复建**：复核 E4 `group1.json` 41 个文件、3 个输入和 `git diff -U0` 全部 165 个区间。WSL 临时目录按基点 `git archive` 提取 `src scripts tests configs run_training.py pytest.ini pyproject.toml`。14 个混改文件从基点按旧行号倒序替换；145 个纳入段跳过 4 个非实质段，14 个排除段保留原文，6 个混合段只拼接 `subranges` 的纳入行。其余文件按原始字节复制。两份动力学源码与 E1–E3 源包、H0/H1 的 BC 及性能归档哈希相同，与基点不同。停用的 Tube MPC 改动排除。通用依赖与双频层共有 12 个重复的“文件＋差异段”键，前层已引用后层模块；建议动力学单独提交，其余组成一个可验证单元。

| 隔离复验（禁止 `TrainFleetEnv.step`） | 结果与证据 |
|---|---|
| 41 个候选加两份动力学源码、原 3 项输入 | `candidate_result.json` 记录哈希与命令，`tests/test_dual_rate_e4.py` 22/22 通过。 |
| `test_inputs.json` 所列 3 项额外回归 | `before.log` 3 项失败；补 `scripts/local/p3_ab_pair.ps1`、`p3_ab_pair.vbs` 和归档 H1 `experiment.yaml` 后 `supplemented.log` 2 过 1 败。 |
| 再带入速度表同目录的 `ref_speed_meta.json` | `supplemented_meta.log` 3/3 通过。元数据已在 HEAD 且工作区逐字节相同，缺失是选择性打包漏带。真实环境构造也需要它。 |

**修正范围**：`adjusted_scope.json` 的 `code` 共 45 项（动力学 2、其余 43）；`external` 是复验需要的 5 项输入，其中 1 项基点已有，4 项取自外部归档，均不加入拟提交差异。上述 22 项和 3 项分别在两套输入下执行，未跑全部历史回归。Windows Pyflakes 扫描候选源码未见未定义名，仍报未用导入、局部变量及重定义（含拆分后闲置的 `weight_t`）；不能作为静态检查全绿或提交前检查已通过的凭证。实际提交前依 Git 规则 §四逐项检查。

**实验设计复核（均未批准）**：对照 `chase_dual_rate_e1_e3_acceptance_20261220/methodologist_design_draft.yaml`、实际构造和调度路径。禁止真实步进和 Adam 更新，在修正候选中由 `reward_pilot.design` 生成配置，经解析与 `Registry.build` 构造 CPU 环境。F/R 均开启 H1 牵引和双频接口；F 为 learned，R 为 rule 且无快策略优化器。

- **D1、D2**：F 快 PPO 实际学习率 `2e-5`、10 轮、批量 128，完整参数见 `adjusted_scope.json` 的 `runtime`。BC 另用默认学习率 `0.005`；当前快 BC 沿用慢 BC 的 6000 轮。把合成 F 的快 BC 留出判定改为失败，单臂验证即拒绝。草案条件实际阻断拟合验收，必须在首次拟合前决定。`--stop-after fit` 早于双臂一致性核验，不能据此宣布两臂初始化一致。
- **D3–D5**：F 对自身 BC 看快慢联合更新，F 对 R 看整体供给差异；草案增益条件不能替代多集判决。评估采集上限 45000 步，`completed` 还限 31500 步，双频安全检查用 `route_complete`；整程验收前须明确超出 31500 步到站如何判读。当前串行只调度 F/R，旧 H0 是归档参照。
- **D6、D7**：草案将 `viol` 暂作诊断，更新入口却要求已批准的 `viol_cap`，绝对判定也使用它。不沿用旧上限。`scripts/review/status.py` 仍报独立 `methodologist` 缺失，正式训练窗受阻。
- **执行边界**：`dual_rate_pair.py` 的 `--stop-after` 缺省为 `full`，Windows 启动和恢复均未传阶段参数；启动检查文件存在不等于内容已获批准。串行四种估算约 12.3–14.3 h、13.3–16.4 h，均超过首次启动起累计 12 h 的默认上限，部分超过任务时限 14 h。恢复不重置累计时间；包装脚本超时写固定 12 h 文案，`check` 可返回 0。不得按此启动分阶段实验或自行延时。

**交接指纹**：验收前旧基准通过，验收方更新后 555 项仅计划页改变。以下从 WSL 仓库根执行；执行方遇差异只报告，不改基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_freeze_scope_independent_20261220/protected_docs.sha256
  echo "f25b40fe9028d18843f26d1adccc4e23b8bd337ae36616d1e3db840f2310b53b  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-20 · 双频本地冻结两次提交

- 开工：`check_manifest_round.sh` 对独立验收基线 `protected_docs.sha256`（SHA-256 `f25b40fe9028d18843f26d1adccc4e23b8bd337ae36616d1e3db840f2310b53b`，555 项）输出 `OK` / `MANIFEST_INTAKE_OK`。
- 隔离候选：`D:\Anaconda\python.exe -X utf8 prepare_isolated_tree.py`（临时目录）核对 adjusted_scope 45 个 code 哈希全匹配、external 5 项匹配；WSL 隔离树中 `run_isolated_e4.py` 22 passed（83.99s），`run_isolated_misc.py` 3 passed（7.05s）；规范化候选复验 22 passed（73.46s）、3 passed（5.47s）；动力学守卫 `pytest ... test_train_dynamics.py test_braking_propagation.py test_coupler_numba_parity.py test_grade_profile.py` 61 passed（26.47s）。
- 提交前守卫：`check_agents_links.py` rc=0；`check_outputs_layout.py` rc=0；提交 1 `py_compile` rc=0；提交 2 `py_compile` 37 py 文件 rc=0；`git diff --cached --check` 无输出。
- 本地提交：
  - `d33c2826938b005196a7ce921d0f8da2c63d4f0b` `chore(dynamics): 冻结既有动力学与制动性能优化`（2 files, +305/-47；pre-commit `check_all.sh` `[GATE OK]`）
  - `8c4c1898a6df1fe35f436f81e027dbb9849edf17` `feat(dual-rate): 冻结双频实现、共同依赖与配套测试`（43 files, +17953/-85；pre-commit `check_all.sh` `[GATE OK]`）
- 提交后核对：`verify_commit_scope.py 1` 2 files / EOL normalized match；`verify_commit_scope.py 2` 43 files / EOL normalized match（10 EOL-only）；`git diff --cached --name-only` 空；工作区 45 项哈希前后一致（未触碰工作区）。
- 提交树隔离复验：从 `8c4c189` 提取的树运行 E4 22 passed（65.91s）、补充 3 passed（4.14s）、动力学 54 passed/7 skipped（7.99s；隔离树未带 xlsx 源数据）。
- 收尾：`git status --short` 5203 行（既有残留 + 8 个候选文件保留排除段/EOL 余项），`git diff --cached` 空；`check_manifest_round.sh` 输出 `MANIFEST_INTAKE_OK`；`bash scripts/check_all.sh` 收尾 `[GATE OK]` rc=0。未启动实验、未注册任务、未使用云资源、未推送。

## 2026-12-20 · 双频提交与首次拟合入口独立复核

**裁定：两次本地冻结通过。当前工作区不得直接作为实验版本。** 核对 `83b2b53 → d33c282 → 8c4c189` 的父链、全仓差异路径、`git diff --check` 和暂存区。按原子段从基点重建候选，先验原始 SHA-256，再按 CRLF → LF 核对实际 blob。第一笔仅动力学 2 个文件，第二笔双频 43 个文件，分别有 2、10 份换行规范化，内容无漂移。前次 41 项工作区哈希与 5 项复验输入均相符。8 个候选文件在工作区仍有差异，其中 3 个仅尾部空白，另 5 个包含排除改动。未覆盖这些差异。

**独立复验**：从 `8c4c1898a6df1fe35f436f81e027dbb9849edf17` 用 `git archive` 提取源码、脚本、配置、测试和已有线路 xlsx、速度表元数据；另按哈希带入 4 项归档输入。WSL `traffic_rl` 环境，临时目录运行。`outputs/logs/review/dual_rate_commit_independent_20261220/verification.json` 记录参数、提交树 45 项哈希与日志哈希，文件 SHA-256 `365ef8bf04890a4f79abcb0e8f1b8796c2d96a9720f59ba7e70a4b38761aa460`。

- `dynamics.log`：列车动力学、制动传播、车钩数值一致性、线路表共 61 passed，rc=0。此前跳过的 7 项已实际执行；线路表在提交树内。
- `dual.log`：E4 专项 22 项和前轮补充回归 3 项，合计 25 passed，rc=0。禁止 `TrainFleetEnv.step`，没有真实采集、拟合、评估或 PPO。

**首次运行前的独立检查**：证据见 `outputs/logs/review/dual_rate_admission_independent_20261220/`。非合成预检只在临时提交树内执行，进程派发由替身截断；恢复反例使用原测试的合成权重、数据和模拟时钟。未创建正式标签或批准文件，未注册任务。

| 检查 | 实际结果与处理 |
|---|---|
| `prepare.log`、`receipt.json` | `prepare` 退出 0，F/R 起点检查通过，各有 43 项配置读回一致、5 项别名警告。229 项输入未含速度表元数据、三份预检脚本或版本覆盖文件。预检仅确认配置和当前输入，不能证明使用的是获批版本。 |
| 版本来源 | 工作区 `src.metadata.git_commit()` 实读 `0b7b49925defd8a2332682253bcd4785e5975cdf`；项目目录 `.git_commit` 优先于 Git。该旧版本是 HEAD 祖先，但 `git diff --shortstat 0b7b499 8c4c189 -- src configs run_training.py` 有 23 个文件差异。无 Git 信息的临时归档返回空串。不能只改版本字符串；真实运行需干净、可核对的部署与相同工作目录。 |
| 首次派发 | 非合成标记的临时树没有批准和判据文件，`approval_status.ok=false`。用替身调用调度 `main(['run', tag])`，已写 `started`、计时锚点并请求 `F/fit`，在替身处拦截。`dual_rate_entry_guard` 也接受合法配置的 `fit`。这证明缺少首次拟合授权检查，未证明 PPO 入口失守。Windows 首启只核文件存在及启动开关，启动与恢复都未传停点，VBS 固定指向主工作区。 |
| `fit_boundary.json` | 补充前轮表述：调度器的拟合停点早于其自身双侧检查，但正常第二臂会在 `synchronize_bc` 先查双侧并写标记。合成正常组验证通过。模拟 R 中断且仅留残缺慢数据时，恢复尝试重新派发 R；在写回前截断，未实际覆盖。 |
| `adopt_boundary.json` | 模拟 R 已写完产物、尚未同步即中断。正常、慢数据错、慢策略权重错三组恢复均认领 R、无重复拟合，均写 `STOPPED_AFTER_fit` 且无 `bc_pair_verified.json`。随后单独执行双侧验证，仅正常组通过。现有评估前检查仍拦矛盾组；拟合停点本身尚不能作一致性回执。 |

三份复现 JSON 均内含探针。`receipt.json` SHA-256 `66f30b1d20618162a603423953797d3a673ad4c9f6a8721f6f5929c24b32d82a`；`fit_boundary.json` `2e5311a1f971a5f75de924e5ab7c907932312cb441a898a0b7369525dd2fabc9`；`adopt_boundary.json` `a59ef0dc756f372a0c7e24ba2d5ffff7d927a375cf6082c5134f0482ce4dcb55`。复用时在临时目录内重建输入，只替换真实派发，不得向主工作区的实验目录运行探针。

**决策顺序（建议，未批准）**：

- 首次只验证初始化。单独 `collect` 停下后不能用保存数据续拟合，已有测试锁定拒绝行为。建议新标签一次串行执行 F、R 的采集与拟合，双臂核验即停。快 BC 轮数和留出条件先交 D2 审查；现行 6000 轮是与慢 BC 共用的配置，不是优化结论。固定一次配方，不按留出结果调轮数。缺触顶样本就报告未检验。依据 `chase_dual_rate_e1_e3_acceptance_20261220/check_archive.json`，两臂 BC 部分约 2.8–3.3 h，仅供估算，未含等待与中断。记录时间、内存、样本、权重及随机流，不能从拟合通过推断闭环安全。
- BC 整程前定 D4：分别报告 45000 步内到站及是否在 31500 步内到站，不以二者互代。暂停仍计入同一累计时限；同标签后续阶段须有独立授权和足够余量。全程串行四种估算均超过默认 12 h，不以分段重置解决。
- PPO 前定 D1、D3、D5、D6：显式锁定快优化器参数；自身 BC 增量与供给策略差异分别判断；建议保留历史 H0 为归档参照；超限计数是否设门及依据必须先解决。D7：`scripts/review/status.py` 仍报 `methodologist MISSING`。先按审查规则 §10.5 核对校准资格，再组织独立方法审查。设计草案不能代替审查意见。正式窗口仍须过计划 §0.8.2。原 H1 `FAIL_MULTI` 不变。

**交接指纹**：上一基准验证通过，555 项仅计划页变化。从 WSL 仓库根执行，差异只报告，不覆盖基准。

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_commit_independent_20261220/protected_docs.sha256
  echo "d7201e3a62c2e5a677c06492a7082d6bf886173faacefe6cabbd1c790bb6a165  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-21 · 首次 BC 夜间连续任务交接

验收方核对基点 `8c4c189`、暂存区为空、上一基准通过。已核实用于复现的三个探针、隔离测试回执及 H0/H1 共 11 条轨迹的三件套路径。任务在 [RESULT 顶部](RESULT.md)，以负责人给执行方的本轮指令为准。执行方若遇单项受阻，记录最小反例并继续独立项；不要为等待答复挂起整轮。新基准 555 项，仅计划页变化。开工和收尾均从 WSL 仓库根执行：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_assignment_20261221/protected_docs.sha256
  echo "5f05d52ea3535e4da9218a4ab0648346fc579f2482dfb42c98d276bf455b592c  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-21T01:19:02+08:00 · 首次 BC 夜间连续任务：分阶段入口修复与隔离验收（工作项 1–2）

- **范围与候选**：仅在既有双频本地入口/共享检查/原专项测试上修改 5 文件（`scripts/local/dual_rate_pair.py`、`.ps1`、`.vbs`，`src/trainer/dual_rate_e4.py`，`tests/test_dual_rate_e4.py`）；相对 `8c4c189` 的隔离补丁 `candidate.patch` SHA-256 `4ce95e2e6095e5ec75550b3f9bd757558c3fd4e6c4640f2eb34bc7016d721371`，未暂存/提交/推送，保留工作区原有差异。
- **实现**：显式 `--stop-after`（Python/PS1/VBS 均无默认 full）；准备/派发/直接入口共用版本、冻结输入（速度表元数据/预检脚本/双率入口/双臂配置/`.git_commit`）与批准（标签/双臂/提交/阶段/累计时限）核对；fit-only 不要求 criteria、不得评估或更新；更新保留既有 approval_status/criteria 检查；`STOPPED_AFTER_fit` 前统一 `verify_dual_rate_bc_group` 与双臂标记核对；完整产物核验认领、残缺/篡改拒绝保留现场；锚点完整性/时钟回拨与到期前/恰好/超时判定；CLI 退出码 0/1/2/3/4/5 区分。
- **隔离验收**：用 `git archive 8c4c189 traffic_rl_project/{src,scripts,tests,configs,run_training.py,pytest.ini,pyproject.toml}` + 只读速度表/D4 归档副本 + `candidate.patch` 重建隔离仓库并提交（fixture HEAD `9b09f4f24d2c65323119766adaa32f8e32d8d447`，冻结路径 dirty=0；`__pycache__` 由 HEAD `.gitignore` 忽略）。命令 `~/.miniconda3/envs/traffic_rl/bin/python -m pytest -o addopts='' -q tests/test_dual_rate_e4.py` → rc=0，**31 passed in 50.17s**（日志 `isolated_pytest.log`，退出码 `isolated_pytest.exit`）。
- **未打补丁的真实版本路径探针**：隔离仓库内 `python /mnt/c/.../actual_probe.py`（真实 git HEAD/metadata/冻结输入，无版本 monkeypatch；合成夹具仅替身拟合）→ rc=0，`git_commit=metadata_git_commit`、`frozen_source_clean=true`、`prepare inputs=233`、fit-only 通过直接入口、update 被拒、F/R 各一次拟合、pair marker/双臂 marker/`STOPPED_AFTER_fit` 齐且无 criteria；同一探针在含空格部署根 `/tmp/.../deploy with space/traffic_rl_project`（fixture HEAD `58fa0be610e68711b9d58db316c4a274bfc2bdd4`）→ rc=0。证据 `isolated_actual_probe.json`、`isolated_space_probe.json`。
- **Windows 包装/参数验证**：PowerShell 解析 0 错误；含空格路径 fixture 中 PS1 缺停点/缺 LaunchApproved/缺 owner_approval/缺 anchor 分别返回 2/5/5/5（未触任务 API）；VBS 经 WScript 参数验证非法数量/模式/停点/标签均退出 2，WSL 命令替身实跑 `run/resume + --stop-after collect/fit/bc_eval/full` 原样传参并回传替身退出码 0/3/4/5（覆盖空格路径转义）；证据 `win_wrapper_validation.txt`。未注册/启动任何系统计划任务或真实训练/仿真/采集/拟合/评估。
- **新增测试**：版本/输入漂移与批准 schema 零写入拒绝；fit-only 与越权续跑；正常拟合停点 markers/group；慢数据/权重错不写 pair/stop；三处中断（R未开始/R完成未同步/R残缺）认领/拒绝与既有标记篡改；到期前/恰好/超时/伪造锚点/回拨；CLI 退出码与错误退出；包装契约。


## 2026-12-21T01:27:29+08:00 · 首次 BC 夜间连续任务：工作项 3–4 离线只读分析

- **工作项 3（快 BC 留出集常数算术）**：读取 `outputs/logs/review/chase_dual_rate_e1_e3_acceptance_20261220/methodologist_design_draft.yaml`、`review.py`、`outputs/logs/review/chase_dual_rate_e1_e3_prep_20261220/e2_bc_split_table.csv` 与 H0 `/H0/eval/rule`，临时内联脚本（不在项目内新增工具）`python /mnt/c/.../e3_compute.py` exit=0，elapsed 12 s；证据 `e3_holdout_constant_analysis.json`、`e3_holdout_constant_groups.csv`、`e3_switch_blocks.csv`、`e3_holdout_constant_analysis.log`。投影 obs/b/x 哈希与 `review.json` 的三项哈希逐位一致（0 环境步）；54 块/切分边界 22016 与 `e2_bc_split_table.csv` 4 行全字段匹配（csv/e2 均 match=true）。训练/留出（middle/tail/merged）：p_train=0.3219/0.3695/0.3457、p_holdout=0.2125/0.3085/0.2605；H_holdout=0.5173/0.6179/0.5736 nats；active x mean train=0.7257/0.6526/0.6866、holdout=0.8209/0.7646/0.7876；var holdout=0.00909/0.01665/0.01433。训练常数在留出：CE=0.5468/0.6261/0.5904 与 CE−H_hold=+0.0295/+0.0082/+0.0168 nats；μ_train 常数 MSE=0.01815/0.02920/0.02452 与 MSE−Var_hold=+0.00906/+0.01255/+0.01019（偏差平方项），故训练常数严格劣于留出自身事后最优常数。目标不可算（控制时点 target_valid=false）3150 行，其中 train middle/tail 926/1638（on 845/954）、holdout 171/415（on 130/368），fallback 仍给出有限 b/x 并计入分母；推进后缺失 `safe_gap_m` 非有限 3758 个值（中/尾 1461/2297，涉及 3417 步），与标签缺失分开。触顶 active 374 全在 train middle，留出 0；代码保护核对（p=0/1 熵=0、无 active 时 active_mse=0 且仅在 active_count==0 时 draft_pass、`max(x_var,1e-12)+1e-15` 下限、holdout active 空组 fail-closed、holdout top=0→endpoint_generalization=untested、严格 `<`）。开关切换：train middle/tail 1016/1338、holdout 278/304，逐块闭合（`e3_switch_blocks.csv`），切分边界 22015→22016 两列均无切换；末块 258 步。合并会掩盖中/尾列基率与均值差异（合并方差含 0.00133/0.00076 列间均值项），留出 0 触顶故端点泛化未检验。
- **工作项 4（11 条旧轨迹列距抵消与缺失）**：仅按顺序读 `handoff_traction_s2_20261218_100404/{H0,H1}/eval/{rule,bc,fixed_ep05,ep10,ep15,ep20}` 三件套中的 `result.json`/`intervals.json`/`trajectory.npz` 的两数组；临时内联脚本 `python /mnt/c/.../h4_compute.py` exit=0，elapsed 3 s；证据 `h4_offset_missing_analysis.json`、`h4_offset_missing_model_strata.csv`、`h4_comparison_table.csv`、`h4_offset_missing_analysis.log`。11/11 三件套齐全、协议检查 0 问题（eval_seed0/decision_interval10/max_steps45000/init60/production_newmark/route49600/endpoint≥route/smoke=false/safety三线），H0 rule policy=zero_residual、其余 deterministic；所有文件 checkpoint/experiment SHA-256 与 metadata 相符；11 条共享同一 `source_sha256`/collector/simulator/physics/reward_runtime，但每条 result metadata 无 hostname/machine/platform 字段（仅归档级 `fingerprint.json` 记录 LAPTOP-4P7ATC4B/WSL2/i5-13420H；机器绑定属缺项）。用 1.1 系数与 `gap_air`/`safe_gap_m` 重算官方值，11 条与 `result.json` 残差 ≤1.8e-13 m；去抵消（逐对绝对值的同分母全步均值）比官方高 1.440–1.758 m（全部来自 k=2 有效对相反符号步），k=0 步 199–349 步/模型按原式贡献 0（非真实零误差），k=1 无抵消；各模型分层闭合残差 <1e-12。13 组比较（H0 4 点对自身 BC、H1 4 点对自身 BC、H1 对 H0 BC+4 点）：官方方向在去抵消与共同有效聚合口径下 13/13 未反转；逐对共同有效只有 H0_ep10 tail 反转（自身有效 MAE ep10 28.979 < BC 29.141，共同有效 29.448 > BC 29.330，差 +0.280 m）。重点：H1 ep15/ep20 相对自身 BC 官方改善 −5.04%/−11.54%，去抵消 −1.212/−2.848 m、共同有效官方（非空步）−1.049/−2.816 m，且两对 MAE 在自身/共同口径均改善，保留为学习线索；但 H1 ep5/ep10 官方改善由尾列抵消/交换、中列 MAE 均变差（ep10 官方 −0.77% 而中列自身 +2.892/common +2.236），属最强反例；H1 vs H0 四点官方方向 −7.02%/+2.03%/−5.20%/−11.99% 且共同/去抵消方向同号，但归档 `H1_vs_H0.json` 仍为 `FAIL_MULTI`（1/4 通过、需 ≥3），保留不改判；所有步号对齐仅是原始步索引的时间对齐，不同轨迹闭环状态不同。未改主指标、阈值、种子或轮数；未来 F/R 同报官方 gap、逐对 MAE/缺失、共同有效覆盖与 MAE、去抵消与有效对分层诊断、relative speed、peak/band/rear_end/gap_min/endpoint/viol/reward/time。


## 2026-12-21T01:34:04+08:00 · 首次 BC 夜间连续任务：收尾与最终验收口径

- **最终隔离验证据（覆盖早前同候选构建日志）**：为补跑补充回归/旧入口回归与补入只读 fixture 后重建隔离树；最终 fixture HEAD 见 `isolated_build.txt`（`d3e258f5ed49292b1512ea3ef3405f0c70fd9cd8`），空格部署副本 HEAD 见 `isolated_space_build.txt`（`dcce5e7b774a32e43bb3ac7bf56ca3438fdab377`）；`tests/test_dual_rate_e4.py` **31 passed in 47.33s**（`isolated_pytest.log`/`.exit` rc=0）、补充回归 **3 passed in 3.73s**（`isolated_supplemental.log`/`.exit` rc=0）、受影响非双频旧入口 5 文件 **32 passed in 9.12s**（`isolated_oldentry.log`/`.exit` rc=0）、实际版本正常/空格路径探针 rc=0（`isolated_actual_probe.json`/`isolated_space_probe.json`）。首次补跑失败原因为隔离树缺只读 `docs/PROJECT_PIPELINE.md` 与外部 `H1/experiment.yaml` fixture（非候选代码失败），补入只读副本后复跑通过；前条记录的 `9b09…`/`50.17s` 等为候选早期同内容构建，以本条及最终 `evidence_sha256.txt` 为准。
- **最终门禁/指纹**：`bash scripts/check_all.sh` rc=0（`[GATE OK]` 7 守卫，既有 WARN 非阻塞）；`protected_docs.sha256` 固定 SHA-256 `5f05d52e…b592c` 核对 OK（555 项，`MANIFEST_FINAL_OK`）；`repro/final_git_check.py` 记录暂存 0、status 5203→5208 新增仅 5 个目标文件行、HEAD 仍 `8c4c189`、`candidate.patch` 与当前工作区 diff 逐字节相同；证据清单 `evidence_sha256.txt`（46 项）及 `commands.json` 已生成。未新建项目工具/报告/调度器；未做真实运行/注册/云/Git 写操作；收尾后停止，不等待 8 小时窗口。

## 2026-12-21 · 首次 BC 夜间交付独立复核

**裁定：归档分析通过；启动和恢复退修。当前候选不予提交，不放行真实 BC。** [退修单](RESULT.md)限执行边界。没有改动候选源码、已存归档或项目 Git 历史。

证据目录 `outputs/logs/review/dual_rate_bc_independent_20261221/`，19 项证据清单 `evidence_sha256.txt` 的 SHA-256 为 `b1df4fc984fee648919d9db2475e33150ecf3162cd00f29c130214bb560866fb`。另存本次文档指纹。DeepSeek 原清单 46 项逐一验真，5 个文件的 `git diff --binary` 与 `candidate.patch` 逐字节一致（SHA-256 `4ce95e2e6095e5ec75550b3f9bd757558c3fd4e6c4640f2eb34bc7016d721371`）。

**独立复验**：从 `8c4c189` 提取提交树，应用补丁并核对文件哈希，在含空格路径的临时 Git 库运行。`fixture.json`、`regression.json` 记录输入及实跑命令。专项 31 passed、补充 3 passed、旧入口 32 passed，均 rc=0；补充中两项也在旧入口套件内。原验证脚本 `actual_probe.py` 使用真实 Git 与元数据，但跳过了外部预检，执行的是合成权重替身。本次 `entry_probe.txt` 和 `worker_probe.txt` 使用真实预检、真实授权解析及隔离夹具许可，拦截所有真实步进、拟合和评估。`setup.txt` 是临时树构造片段；各复现片段仅在对应的隔离环境使用。

| 证据 | 复现结果 |
|---|---|
| `entry.json`、`entry.log` | 非合成预检成功，冻结 233 项输入。调度器无批准、申请越权均返回 5，未传停点返回 2。合法拟合仅向替身派发 F/R 各一次，真实双侧验证后停。调度恢复遇 STOP 返回 3、到期返回 4。直接执行训练入口：有批准但缺启动凭据时先写 `F/results/run.log` 再拒绝；拟合已停、存在 STOP、时限已过三种情形都到达环境构造前的截断点。 |
| `worker.json` | 拟合完成且已有 STOP 时，直接进 `run_training.py` 实际触及 BC 调用一次，在函数入口截断。仅拟合许可下，直接调 `reward_pilot.evaluate_checkpoint` 请求启动评估；取其参数在同进程检查 `paired_reward_collector.main`，后者创建评估目录并走到构造环境前的截断点。没有启动评估进程或真实拟合。检查位置：`dual_rate_e4.py:620–623`、`reward_pilot.py:505–544`、`paired_reward_collector.py:241–265`。 |
| `recovery.json` | 完整 R 可无重复派发认领，慢数据错、权重错、同阶段拟合残缺均拒绝。但 R 仅有残缺慢数据时改选 `collect` 恢复会再次派发 R，已在写回前截断。组标记仅把 `slow_weights_bitwise_equal` 改成 false，保留原摘要，仍写成功停点。核验期间写入 STOP 或模拟 3600 秒上限已过去 3601 秒，仍写成功停点。`supervise_process` 单独测试：计时锚点缺失或损坏均调用了进程替身并返回 0；不代表正常调度首次检查也能通过。见 `dual_rate_pair.py:502–512,601–609,885–888`、`dual_rate_e4.py:738–768`。 |
| `ps.json`、`ps_stubs.txt` | Windows 在临时目录执行原 PS1，Git、任务与进程查询均以命令替身隔离。正常首启/恢复传递正确，越权评估被拒。首启已有 STOP、恢复批准时限由 1 h 改为 2 h 而锚点仍为 1 h 时，均调用改任务和启动替身并返回 0。下游 Python 仍能拦截，不能据此声称真实任务已运行。 |

**归档验收**：

- `holdout.json`：在隔离树用上轮独立投影方法重建 H0 规则轨迹 54788 行，零仿真步，三数组哈希、四行切分表、六组统计及 108 行切换块均相符。训练常数在留出段的开关交叉熵 0.590392、开启目标 MSE 0.024522，留出自身最优常数分别是 0.573585、0.014333。差值说明两段分布有别；事后常数按定义占优，不能由此推断模型拟合效果。374 个触顶标签只在中列第 18、38 块（从 0 计），留出无触顶。控制时点目标不可算 3150 行，推进后缺失 3758 个值。D2 仍待批准。
- `archive.json`：从原 `handoff_traction_s2_20261218_100404` 的 11 条轨迹复算，核对 33 份文件记录、权重和配置、评估 seed0、固定 60 km/h、45000 步上限与共同来源。训练 seed2，逐条机器标识缺失。列距残差最大约 1.78×10⁻¹³ m；去抵消后增加 1.440–1.758 m。13 组共 403 个数值核对通过，聚合方向均保持；仅 H0 ep10 对自身 BC 的尾列由 −0.162 m 变为共同有效 +0.118 m。H1 ep15/20 两对均改善，ep5/10 中列变差。时间对齐不等于同状态，单种子不能证明稳定增益。原 `FAIL_MULTI` 仅 1/4 通过，要求至少 3/4。

**后续限制**：`validate_anchor_authorization` 锁定首次批准的阶段上限。仅批准 `fit` 后，改批准上限再 `resume` 会被拒；首次拟合前应说明已有权重如何供另批评估使用，不能提前代批 `full`。D1–D7 的决定与方法审查均不由本次回归替代。

**交接指纹**：旧基准通过，555 项仅计划页变化。开工与收尾从 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_independent_20261221/protected_docs.sha256
  echo "73fddadc73b07c18ba04d59388dd47f528c307fb42e6ce5ce7c0f325a20c9631  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-21T02:46:14+08:00 · 首次 BC 入口退修与复验：三组修复、反例对照与隔离回归

- **开工与旧候选复现**：核对保护清单 `dual_rate_bc_independent_20261221/protected_docs.sha256`（pinned `73fddadc…c9631`，555 项 `MANIFEST_INTAKE_OK`）、HEAD `8c4c189`、分支 `ckb-dev`、暂存区 0、状态行 5208；WSL 无活动进程/Windows 无新增运行任务（`intake.json`）。在 8c4c189 + `dual_rate_bc_overnight_20261221_000710/candidate.patch` 的隔离树复跑原探针（`old_*_probe.out`，rc=0）：复现 `direct_without_launch`/`direct_after_fit`/`direct_STOP`/`direct_expired` 写入 `F/results/run.log` 且到达 registry、fit-only 直接评估派发 collector 并创建 `F/eval/bc`、`partial_downgrade` 恢复重派 R collect、`moved_stop`/`deadline` 仍写成功停点、`pair_conflict` 仅改标志仍成功、锚点缺失/损坏仍派发子进程（rc=0）。
- **修复与正反例（相同隔离夹具复跑）**：最终含空格路径隔离树（`/tmp/dual_rate repair acceptance 20261221`，真实 Git/metadata、非合成真实预检，HEAD `3b944f9df9f954765e9177bb8e4ea468f239e279`、冻结路径 dirty=0）`final_entry_probe.out`、`final_worker_probe.out`、`final_recovery_probe.out` 均 rc=0：
  - 组1（训练/评估同授权）：direct 无启动凭据/拟合已停/STOP/到期均 `reached_registry=false, changed=[]`；正常 `dp.main run --stop-after fit` 实跑真实预检后仅向 F/R 拟合替身各派发一次且 pair/fit 标记齐；fit-only 直接 `evaluate_checkpoint` 与 collector CLI 均在派发/建目录前以“exceeds approved stage 'fit'”拒绝（`eval_call` 拒绝、无 `eval_dir`、`bc_attempts=0`）；专项新增正例证明获准 `bc_eval` 评估可到达 `supervise_process` 与 `evaluation.make_env` 替身；直接 `run_training.py`/`TrainRunner` 的缺凭据/STOP/到期/回拨/已停/partial/collect-marked 反例均在日志/目录/BC 前拒绝且字节不变。
  - 组2（恢复保护与双臂回执）：`partial_downgrade` 与同阶段 fit 恢复均 `resume_calls=[]`、异常 `partial/incomplete BC/collect artifacts present (['R:partial'])...`、全树快照逐字节不变；R 完整未同步可认领、尚未开始臂可补一次、正常/valid_adopt 仍成功；`moved_stop` 与 `deadline`（含 exact=3600 参数测试）不再写 `STOPPED_AFTER_fit`/pair/R marker，分别返回 STOP（STOP=true）与 timeout（STOP=true）；`pair_conflict` 及 flag/missing/samples 变体因 `bc_pair_verified.json` 与重算完整 group 不等在写成功停点前拒绝，标记字节保留；`assert_update_stage_allowed` 同检查；F marker 缺字段在恢复前读-only 拒绝。
  - 组3（停止计时贯穿）：`supervise_process`/`guard_dispatch` 在锚点缺失/损坏/回拨时派发前拒绝（`dispatch=0`），运行中丢失/损坏/回拨终止进程组并失败；拟合核验期间注入 STOP、恰好到期、超时均不写 `STOPPED_AFTER_fit`/pair marker 且返回对应失败；Windows PS1 命令替身（`ps_probe_results.json`）：正常 start/resume rc=0 并传 run/resume fit 参数，start_STOP/resume_STOP rc=3 无 SIMULATED ACTION/SET/START，resume_cap_mismatch（批准2h vs 锚点1h）rc=5 无任务改动，resume_overreach rc=5。
- **隔离回归与交付**：`repair_complete.patch`（相对 `8c4c189` 重建，SHA-256 `49ca448354b78a4d36d2abcb42222fc390f879adac2fa55c6f5786f89bacd971`，7 文件：5 个上轮文件 + `reward_pilot.py` 仅 3 行评估门 + `paired_reward_collector.py` 4 行入口门，未带入 WBC 排除段）与 `repair_incremental.patch`（相对上轮候选，SHA-256 `12acf1e6aa29fde520ca0e6763c16a8e894547c702bced5af4fdf3d969a83f39`）均通过 apply 检查；`final_pytest.log` **43 passed in 52.82s**（rc=0）、`final_supplemental.log` **3 passed in 3.50s**、`final_oldentry.log` **32 passed in 9.21s**；最终 git 状态相对 intake 5208→5209 仅新增 `M traffic_rl_project/scripts/probes/paired_reward_collector.py` 一行，暂存 0、HEAD/分支未变、`reward_pilot.py` 既有排除段未动；门禁 `check_all.sh` rc=0（`[GATE OK]`），保护指纹 `MANIFEST_FINAL_OK`。证据清单 `evidence_sha256.txt` 67 项，SHA-256 `643d03f977c547e4f0c18fa56022a5fee22a96c6c773396cf1def828b4af7c27`。

## 2026-12-21 · 双频调度与周期评估独立复核

**裁定：原反例通过；候选暂不提交。** 当前调度没有约束到实际执行的臂和阶段，周期评估又误拒正常加载后的配置。下一轮只修这两处，交接见 [RESULT 顶部](RESULT.md)。以下均为隔离验证，权重、审批和轨迹来自测试夹具，没有真实采集、拟合、评估、PPO 或系统任务操作。

**版本和复现**：逐项核对 `outputs/logs/review/dual_rate_bc_repair_20261221_020927/` 的 67 项清单，摘要与交回一致。分别从 `8c4c189` 应用完整补丁、夜间补丁加增量，七文件 SHA-256 全部相同。主工作区按 LF 对比仅 `reward_pilot.py` 多出原 WBC 排除段，见 `excluded.diff`。独立证据目录 `outputs/logs/review/dual_rate_bc_repair_independent_20261221/`，29 项 `evidence_sha256.txt` 的 SHA-256 为 `d37e1f26edf2097d33fa929d79b035e6232ed5384a6c5f057c230ea3e746f549`，保护清单另存。沿用 `dual_rate_bc_independent_20261221/setup.txt` 的临时 Git 树构造片段，使用本轮 `fixture.json` 和完整补丁，隔离路径含空格。`fixture.json` 中 `manifest` 字段继承夜间清单，七文件以 `patch`、`increment` 和 `files` 为准。

| 证据 | 独立实得 |
|---|---|
| `regression.json`、三份测试日志 | 专项 43、补充 3、旧入口 32 全过；补充有两项与旧入口重合。Windows `ps.json` 七例均符合预期，正常两例触发命令替身，五个拒绝例无任务修改或启动调用。 |
| `entry.json`、`worker.json`、`recovery.json` | 无权限、无启动凭据、已停、STOP、到期均在环境构造前拒绝，直接入口快照不变。残缺 R 改采集或仍拟合均零重派；完整组可认领。双臂回执矛盾、数据或权重不符、核验期间停止或到期均不能成功。缺失或损坏计时锚点零派发。 |
| `pilot.json` | 非合成预检 233 项，调度至真实 CLI 和训练器，在 BC 函数处截断。F→R 各一次，均 1 集、31500 步上限、6000 轮配置，环境分别读到 learned/rule，保留牵引权，元数据版本匹配。只批拟合时直接采集器未建评估目录、未构造环境，修改批准阶段后恢复返回 5，快照不变。 |
| `compat_compare.json`、`active.json` | `fit:F` 时 R 通过入口并触及 BC 替身一次；F 改为 collect 也通过入口检查。夹具批准上限为 full、实际停在 fit 时，直接评估能触及派发替身。只批 fit 时仍会拒绝评估。原因见 `dual_rate_e4.py:681–709,771–773,829–847`，只核启动凭据和批准上限，评估还允许阶段停点。 |
| `active_probe.txt`、`active.log`、`active.json` | 走真实 fit 停点与 resume，替身采集器生成合成证据，两臂真实更新前检查通过即截断。按正式命名和 `done_ep` 构造 5/10/15/20 权重。加载前配置 8/8 到达评估派发替身，加载后 8/8 报 `pilot requires the frozen design without overrides`。单独保留任一变化也均被拒：训练器补入起点 seed=2、载入后关闭 warm_start（`train_runner.py:81–83,167,563`），而新评估门重用启动校验（`dual_rate_e4.py:746–748`、`reward_pilot.py:188–196`）。这是入口兼容性验证，未实际运行四次更新点。 |

早期 `compat*` 片段手动模拟恢复状态，只用于定位；`dispatch.log` 是初版夹具替换采集器路径后触发冻结输入检查，预检正确拒绝。最终 `active_probe.txt` 在派发处截断，不改冻结输入和停点。后续复验以最终片段为准。

### 首次实验的决定顺序与建议（均未批准）

**拟合前先解决权重复用。** 推荐保留只到拟合的原授权，后续由独立批准的新标签读取原双臂证据。首次即批 full 会提前授予评估和更新权限，且暂停计时；重新拟合则增加成本，不能保证复用同一初始化。最小方案要求：原目录只读、两臂全量重验，绑定来源标签、版本、配置、样本、权重、核验回执和新阶段；新三目录隔离，禁止重采重拟和改写 checkpoint 元数据。原时限与用时留痕，新阶段需明确批准额度和总累计上限，不能用换标签续时；同标签暂停仍计时。原证据不完整、版本无法对齐或预算不明即停。当前仅核可行性，未授权开发新入口或执行。

| 决定 | 建议、依据与停点 |
|---|---|
| D2 · 拟合前 | 建议一次固定 6000 轮、学习率 0.005，沿用现有调用，避免新增搜索或人为削弱初始化；这是现有配方，不是最优性证据。先确认慢数据与权重逐位一致、快慢随机流隔离；F 按时间留出，要求损失和梯度有限、开关交叉熵低于本次留出基准熵、开启目标 MSE 低于本次开启标签方差，保留端点，无留出端点标未验证。逐列核对确定性开关和实际抬升；若专家有开启而策略全关，建议暂停判读、先查行为，不自动调参。`dual_rate_e4.py:1297–1304` 已把草案失败用作阻断，须先批准口径；不能把草案通过写成接管成功。 |
| D4 · 整程前 | 建议训练和 BC 采集仍限 31500 步；固定 60 km/h 评估按 45000 步上限、到达 49600 m 且非短窗判完程。另列实际步数和是否超训练时域，迟到须解释，不以旧 `completed` 覆盖双频 `route_complete`。所有点执行 §0.5 安全门和动作审计。 |
| D1 · 更新前 | 建议锁定原快 PPO 默认组合：学习率 0.00002、10 轮、批量 128、裁剪 0.15、熵系数 0.005、价值系数及梯度范数上限各 0.5。开窗复核运行时优化器；首轮不搜参。 |
| D3、D5 · 看结果前 | 建议沿用设计草案作为探索性判读：各臂独立比较自身 BC，四点相对改善中位数至少 5%、末两点均改善，逐对 MAE 和缺失不退化；F 对 R 四点齐，至少三点差异绝对值超过 5% 且可区分点同向有利、中位差低于 −5%，另过多集绝对门。分母非正或证据缺失不判正。F 对自身是联合更新增量，F 对 R 是整体供给策略差异。首轮不加 H0 第三臂，完整规则、H0 BC 和历史 H0/H1 分列；无同期 H0 不判替代原系统。 |
| D6 · 更新前 | §0.5 安全门与多集绝对门分列。建议保留至少 3/4 同时通过；列距上限、相对峰值容差及超限计数上限须有本协议依据并预批。`viol` 不等于穿透，当前完整更新要求数值上限，不能填旧数或极大占位值；若改为仅诊断须先裁决判据和实现，未定则停止在更新前。 |
| D7 · 正式训练前 | 按 `CROSS_AGENT_REVIEW.md` §10.5 核对三角色校准资格，再以无结果设计包独立审查，未具备条件不放行。按 §0.8.2 逐项留痕。串行估算见 `chase_dual_rate_e1_e3_acceptance_20261220/check_archive.json`：BC 部分约 2.79–3.29 h，全流程约 12.30–16.35 h。用实际分项耗时、峰值内存和任务上限重估，估算不作授权。 |

**D2 反例**：`switch_probe.txt`、`switch.json` 仅借用历史留出行数和类别数，人工构造正例开启概率 0.4、负例 0.1、开启目标完全拟合；训练与梯度回执为占位夹具。调用现有草案判据，交叉熵 0.316612 低于 0.573585，开启目标 MSE 为 0，草案通过。但 `fast_chase_agent.py:302–305` 以 logit ≥ 0 开启，10756 行预测开启为 0，专家开启标签有 2802 行。该例只证明损失不能推出确定性动作，不是模型结果，也不提供新的数值阈值。

**交接指纹**：接手时旧基准 555 项一致，更新后仅计划页变化。开工与收尾从 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_repair_independent_20261221/protected_docs.sha256
  echo "0940eacb1ebc1907d5ce8d2dc0de0fba271cb1682faefbb910865e7339fba44d  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-21T11:54:13+08:00 · 双频调度与周期评估兼容性：修复、隔离回归与只读核查

- **开工核对**：保护清单 `dual_rate_bc_repair_independent_20261221/protected_docs.sha256`（固定 `0940eacb1ebc1907d5ce8d2dc0de0fba271cb1682faefbb910865e7339fba44d`）`OK`/`MANIFEST_INTAKE_OK`；HEAD `8c4c189…`、分支 `ckb-dev`、暂存 0、状态行 5209；WSL 无活动进程、Windows 无匹配计划任务；`repair_complete.patch` `49ca4483…d971`、`repair_incremental.patch` `12acf1e6…3f39`、旧 `candidate.patch` `4ce95e2e…1371` 哈希核对一致（`intake.json`、`intake_wsl.log`、`git_status_intake.txt`）。
- **修前复现（旧七文件候选，含空格 `/tmp/dual_rate dispatch old 20261221`，真实非合成预检 233 项）**：`repro/run_old_baseline.sh` rc=0（22s）；`old_baseline_probe.out` 复现 fit:F 期间 R/F 阶段错配与同臂重复均放行、fit 停点直接评估到 `collector sentinel`、真实加载后 F/R×4 周期评估全部因配置误拒。
- **修复与开发回归**：`dev_run.sh` 隔离树 `tests/test_dual_rate_e4.py` **47 passed in 97.83s**（rc=0，最终由隔离验收重跑）；`py_compile`/`bash scripts/check_all.sh` 通过；未改物理/动作/安全/奖励/配方/判据/预算。
- **最终隔离验收（含空格 `/tmp/dual_rate dispatch acceptance 20261221/repo`，HEAD `1549bb18eb55780d8015ea456ab281c32b6495b0`，真实 Git/元数据/非合成预检，冻结路径 dirty=0）**：`repro/final_acceptance.sh` rc=0；`final_pytest.exit` rc=0（**47 passed in 80.43s**）、`final_supplemental.exit` rc=0（**3 passed in 4.07s**）、`final_oldentry.exit` rc=0（**32 passed in 10.17s**）、`final_dispatch_probe.exit` rc=0（20s，`final_dispatch_probe.receipt.json`：派发错配/旧 token/停点评估拒绝、F→R/两次恢复、8/8 周期评估达 collector 替身、10 评估点通过验证、`FINISHED`/`DRAFT_ONLY_NOT_APPROVED`、9 个负例 0 collector 调用、负例根非合成预检 233 项）。
- **只读核查**：`D:\Anaconda\python.exe .../repro/readonly_analysis.py` rc=0 -> `readonly_analysis.json`；`inspect_d4_archive.py` rc=0 仅读取 D4 归档键/行数与 scope；无归档写入、无新项目工具。
- **交付校验**：`repro/build_dispatch_patches.sh` rc=0 -> `dispatch_complete.patch` SHA `cf099510f3eda1aafbffa3c94cb6ddf6f383349ea899f32b54f78502ed1dfe09`、`dispatch_incremental.patch` SHA `da49fa48fc229c62e7a0c0af73c85f66c1bd8eae8b7d6cc88bc5ae6fd12f1854`；两路重建 9 文件哈希一致（`patch_build.txt`、`fixture.json`）。
- **收尾**：`bash scripts/check_all.sh` rc=0（`check_all_final.log`，`[GATE OK]`）；保护清单 `repro/final_manifest.sh` rc=0（`final_manifest_check.log`，`MANIFEST_FINAL_OK`）；`repro/final_git_check_dispatch.py` 记录暂存 0、HEAD/分支未变、状态相对 intake 仅新增 `run_training.py` 与 `train_runner.py` 两行、无意外文件（`git_final_state.json`、`git_status_final.txt`、`git_diff_cached_final.txt`）；证据清单 `evidence_sha256.txt`；文档仅追加 RESULT 回执、PROCESS 恢复点、LOG 命令；停止。

## 2026-12-21 · 双频执行候选独立验收

**裁定：本轮两项执行修复通过离线功能验收。建议单独批准一次本地冻结。** 提交前还需整理三行 Python 行宽并验证等价。当前 HEAD 为 `8c4c189`，暂存区为空，主工作区 `.git_commit` 仍指向旧版本 `0b7b499`，不能作为实验部署。未提交、推送、注册任务、使用云或运行真实拟合、整程评估和训练。

**证据索引**：`outputs/logs/review/dual_rate_dispatch_20261221_110512/` 交回清单 45/45 一致，清单 SHA-256 `e6ced706c3b3e7c8c946eabe6b65df4941981f9451b40b7e578d1d61083580c1`。独立证据 `outputs/logs/review/dual_rate_dispatch_independent_20261221/`，14 项 `evidence_sha256.txt` 的 SHA-256 `ccb7935b6395f5fbb736d70e4940c8e20a0c0febe0825d576441d04e178b8edc`，保护清单另存。

- **候选重建**：`8c4c189` 加完整补丁与上轮七文件候选加增量在两个临时目录逐文件比对，九文件一致。完整补丁 `cf099510f3eda1aafbffa3c94cb6ddf6f383349ea899f32b54f78502ed1dfe09`。按 LF 对比主工作区，唯一差异为 `reward_pilot.py` 的五段原加权 BC 内容，见 `fixture.json`、`excluded.diff`。编译七个 Python 文件通过，原测试函数均保留，新增四项。含空格路径独立回归专项 47、补充 3、旧入口 32 全过，补充两项与旧入口重合，命令见 `regression.json`。手查完整补丁新增 Python 行：`dual_rate_e4.py:457,458,463` 长度 117、125、108，提交前只允许分行及必要括号，按 [RESULT](RESULT.md) 核对语法树和回归。
- **进程边界**：`boundary_probe.txt` 在临时 Git 树中从真实预检开始，冻结 233 项，沿用候选采集器路径；仅在实际发起子进程时插入测试截断。协调器、四个工作进程和十个采集器共 15 个独立 PID。两臂 CLI→训练器各进入一次 BC 替身，读到 learned/rule 和 H1 牵引权；从各自合成权重真实加载，过更新前检查立即截断。由实际代理保存带模拟进度的周期权重，真实采集器入口完成派发验证即截断，测试替身补齐合成证据。BC 两点由协调器派发，ep5/10/15/20 八点分别由本臂工作进程派发，10/10 核验通过，两次恢复后无派发残留，最终仅 `DRAFT_ONLY_NOT_APPROVED`。此处夹具从开始就允许 full，不代表只批 fit 可以升级。
- **反例**：`success/trace.ndjson` 记录 `fit:F` 期间 R 拟合、F 改采集、拟合停点未恢复直接评估均拒绝。两臂各五个反例（错误起点种子、重开 BC、缺加载回执、错集、跨臂）均在合法周期派发前拒绝，未消耗后续合法派发。全部进程在隔离库，环境步进、优化器更新和真实采集均被截断。

### 权重复用与开关检查的最小范围

**新标签交接仍须明确批准和实现。** `reuse_probe.txt` / `reuse.json` 用两个真实预检的临时标签和合成权重核查。原标签只批拟合，直接转评估被拒；新标签直接引用旧 checkpoint 被本臂路径检查拒绝。将 F 的 9 个、R 的 5 个产物分别复制到新标签相应臂，原文件无变化，重算双臂核验内容完全相同，但普通首启正确拒绝已有拟合产物。证明现有内容核验可复用，不能把内容核验当作跨标签执行授权。

建议在首次拟合前单独审定最小交接：只接受已成功停在 fit 的完整来源；新授权绑定源和目标标签、同机同提交、冻结输入、两臂逐文件摘要、阶段和累计限额。新标签从空目录开始，先核验再逐字节复制，原证据只读，重算双臂结果；不复制批准、启动锚点和运行标志，不重写内嵌元数据。已用时间和总上限须可追溯，暂停计时口径由负责人事前确认。新标签最多执行另批 BC 整程，禁重新采集、拟合和更新。缺件、版本变化、预算不可核或重复导入均停止。后续 PPO 独立审批。方案未实施。

**无需为确定性抬升诊断先改物理或扩展标签。** 当前无真实双频拟合产物，不能报告拟合后的开关率。未来可用 F 权重、按时间留出的 `obs/ti/b/gap_err_m` 逐行确定性推理，按中、尾列统计开关混淆矩阵。`gap_err_m` 取控制时点 float64，不能用 float32 观测相减替代。`coordination_adj` 的下界仅依赖列距误差，按冻结增益和限幅还原；开启时取协调下界与限幅请求相对最低速度偏移的较大值，关闭时保留协调下界。分别报开启、抬升和开启但未抬升次数。

验证依据：用九文件候选所在隔离树的标签函数、协调函数及两臂归档运行时速度，复算 `chase_dual_rate_d4_d5_20261220/` 两组各 3000 步、每步两列。12000 个事件的协调下界和解码下界最大绝对差均为 0。未训练网络的中列开启 2226 次但抬升 2112 次，尾列开启 2159 次但抬升 1985 次；共 288 次开启未抬升。归档与候选整文件有历史差异，核对了相关函数及逐事件数值，未主张全树同版。初版复核因循环内重复解压超时，改为一次读取所需数组后复核通过。短窗仅证明还原可行和两个计数不能互代。拟合后在专家状态上旁算仍不证明闭环生效；实际出力和安全需另批整程核验。沿用上节 D1–D7 待批建议。

**交接指纹**：上一基准 555 项一致，本轮仅计划页变化。开工与收尾从 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_dispatch_independent_20261221/protected_docs.sha256
  echo "0e6d9d2fd7dad50eea0583e4e2546fe4d7a4b818cdd452b48a498dc027df7a87  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-21T12:52:47+08:00 · 双频执行修复本地冻结：核对、整理、隔离验证与一次本地提交

- **范围与开工**：按 RESULT 顶部冻结单及负责人“已经批复”授权执行；固定保护清单 `dual_rate_dispatch_independent_20261221/protected_docs.sha256` pinned `0e6d9d2f…7a87` 555 项 `MANIFEST_INTAKE_OK`；HEAD `8c4c189…`、分支 `ckb-dev`、暂存 0、状态 5211；WSL 无活动进程、Windows 无匹配任务；`dispatch_complete.patch` `cf099510…1dfe09`、夹具/回归/边界/复用/排除段哈希核对一致（`repro/intake.sh`、`intake_wsl.log`）。
- **候选重建与排除段**：`wsl bash repro/precheck_candidate.sh` rc=0；隔离树九文件与夹具一致；主工作区八文件按 LF 与夹具逐字节一致；`reward_pilot.py` 工作区与候选差异分隔段与独立 `excluded.diff` 相同（`precheck_build.txt`、`precheck_reconstruction.json`、`workspace_vs_candidate_reward_pilot.diff`、`excluded_diff_hunks_match=true`）。
- **允许的整理与最终补丁**：`wsl bash repro/build_final_patch.sh` rc=0；仅 `validate_anchor_authorization` 原 457/458/463 行（117/125/108）分行，后无 >100 行（max 98），`ast.dump(include_attributes=False)` 相等，其余八文件不变；`final_freeze_complete.patch` SHA `65edef70…da9e0`；`line_width_only.diff`、`line_width_check.json`、`final_patch_build.txt`、`fixture.json`。
- **最终树验证**：`wsl bash repro/final_validation.sh` rc=0：在 `/tmp/dispatch freeze final 20261221/repo`（HEAD `0052cbe9…26b8`，dirty_frozen=0）`git apply --whitespace=error` 后九文件哈希全符；`py_compile` 七文件 rc=0；专项 47 passed 77.08s、补充 3 passed 3.99s、旧入口 32 passed 9.88s；`boundary_probe.txt` rc=0 69s，`boundary_trace.ndjson`/`boundary_summary.json` 记录 3 边界、2 拟合替身、2 真实加载、10 个采集器入口、2 错配拒绝、10 个负例、1 停点拒绝、10 点核验/2 恢复（`final_pytest.log/.exit`、`final_supplemental.log/.exit`、`final_oldentry.log/.exit`、`boundary_probe.out/.err/.exit`、`final_tree_*.txt/json`）。
- **暂存与一次提交**：`python stage_freeze.py` 仅暂存 9 文件（混合 `reward_pilot.py` 用干净候选 blob，保留工作区 WBC 排除段），索引 blob SHA 全等最终夹具，`git diff --cached --check` rc=0；提交前 `bash scripts/check_all.sh` rc=0（`pre_commit_check_all.log/.exit`）；执行 `git commit -m "fix(dual-rate): 绑定分阶段派发并修复恢复后的周期评估"`（未用 `--no-verify`），`commit.exit` rc=0，`commit.log` 显示 pre-commit 门禁 `[GATE OK]`，提交 `b0a04b66d64b0abb9cdfedd1fc251a968f200701`。提交后 `python repro/post_commit_check.py`：父 `8c4c189…`、单父、9 文件哈希全等夹具、暂存 0、状态 5211→5203 仅少 8 个目标行、`reward_pilot.py` 仍保留且排除段与独立 diff 一致（`post_commit_state.json`、`git_status_post_commit.txt`、`git_show_head_stat.txt`、`workspace_vs_head_reward_pilot.diff`）。
- **收尾**：文档仅追加 RESULT 回执/PROCESS/LOG；`wsl bash repro/final_manifest.sh` rc=0 `MANIFEST_FINAL_OK`（`final_manifest_check.log`）；`bash scripts/check_all.sh` rc=0（`check_all_final.log/.exit`）；`python repro/final_git_state.py` 复核最终 HEAD/父/9 文件/暂存/状态（`final_git_state.json`）；证据清单 `evidence_sha256.txt`。未推送、未改写历史、未绕过 hook；无真实仿真/采集/拟合/评估/训练/任务注册/云操作。停止。

## 2026-12-21 · 双频执行冻结独立复验

**技术验收通过，冻结单关闭。** `ckb-dev` 本地 `b0a04b66d64b0abb9cdfedd1fc251a968f200701`，唯一父提交 `8c4c1898a6df1fe35f436f81e027dbb9849edf17`。执行方在 RESULT、LOG 转述负责人“已经批复”；当前验收上下文未见单独原始批复，不能据此扩大权限。`git ls-remote --heads origin refs/heads/ckb-dev` 读回 `34d5ec4c8517fc6d318a49bb770d4a46951b5433`，本地领先 63 个提交。无双频在跑窗口、匹配计划任务或正式双频输出标签。主工作区 `.git_commit` 仍为 `0b7b499…`，不得直接用于实验。

- **交付**：`outputs/logs/review/dual_rate_dispatch_freeze_20261221_124459/` 清单 60/60 一致，清单 SHA-256 `4841eeba40ac014d42a44ad3cce30280e9c9d53b17e8ac7b3b7dedad95f96ca4`。`commit.log` 有正常 hook 及 `[GATE OK]`。将开工状态按 UTF-16 读回，与提交后及本轮 `git status --short` 比对，5211→5203，只少八个预期文件行。暂存为空；`reward_pilot.py` 相对提交的五个原加权 BC 差异段与前次 `excluded.diff` 一致。
- **独立证据**：`outputs/logs/review/dual_rate_freeze_independent_20261221/`，12 项 `evidence_sha256.txt` 的 SHA-256 `c3ebd78bbdca93352cedf9f6040307d11216d8b876b8b65d589ffe9e653f6321`，保护指纹另存。从项目目录以 WSL `/home/chano/miniconda3/envs/traffic_rl/bin/python` 运行该目录 `verify.txt`、`compare.txt`，最终均 rc=0。前者初稿误将工作文件与自身比较，改用 Git blob 对比工作文件；后者初稿截取旧片段时漏了摘要函数，补齐后重跑。两次均为复核片段问题。
- **提交树**：从父版本分别应用已验收补丁及最终补丁，文件范围与提交完全相符。八个文件逐字节相同；`dual_rate_e4.py` 只在两处时限判断分行加括号，整文件语法树一致，最长 98 字符。直接检出 `b0a04b6` 至含空格临时路径，核对五个外部输入、九个文件、七个 Python 编译、实际 HEAD 与元数据一致且冻结路径干净，见 `commit.json`。`regression.json` 三组分别 47、3、32 全过，补充组两项重合，不累加为独立用例数。
- **进程核验**：`trace.ndjson` 中 15 个不同 PID，协调器派发两次 BC 采集器入口，两个更新替身各派发本臂四个周期入口，10/10 核验，恢复两次，阶段结束无派发残留。错臂/错阶段、停点直评和每臂五类负例合计 13 次拒绝。仅测试夹具从开始就模拟允许 full，终态 `DRAFT_ONLY_NOT_APPROVED`。使用合成权重，截断真实环境步进、拟合、评估及优化器更新。

### 跨标签交接提案（待批）

`compare.json`：对同一干净提交做两次独立预检，各 233 项，231 个共同输入逐字节相同；余下两份逐臂配置各自匹配本标签生成值，仅实验名、checkpoint/results/figures 三目录不同。F 9 件、R 5 件合成产物独立复制后双臂重验一致，源目录文件清单和内容未变。原标签提级、目标直读旧路径和目标预放产物后普通首启均拒绝。**建议先解决复用，再投入一次实际拟合**：先拟合后改执行代码会破坏同提交要求；重复拟合不能证明复用了同一组权重。

建议仅在既有配对入口增加一种显式交接，开发与真实执行分批批准：

1. 只接收同机同部署、同一干净提交、仅批 fit 且正常停在 fit 的完整源。只读核源授权、启动锚、停点、两臂与成对回执、运行环境和全量输入；有活动写入、矛盾标记、已评估、缺件或不一致就拒绝。目标从全新标签独立预检，逐臂仅允许上述四项随标签确定地变化。源、目标均须重算，禁止直接忽略整个目录配置。
2. 独立授权绑定两标签、提交、输入、14 件摘要、源停点、时限及唯一目标阶段 `bc_eval`。目标在受控启动中复制并重验，不写源、不用链接、不改权重或内嵌元数据，不带入原批准、锚点及运行标志。仅在全部一致后发布目标回执，缺件、错臂、重复或半途失败不得回退采集/拟合；原普通首启和恢复限制保留。验收只用替身，要求两次合法 BC 评估入口、零拟合与更新、失败零派发、源摘要不变。
3. **计时建议**：原标签启动到正式 fit 停点计入用时，同标签暂停照计。最后一次计时检查早于停点，不能单拿最后读数扣账。两次独立授权之间的人工审查间隔建议单列，须负责人明示同意后才可扣除。目标可用秒数不超过“另批目标限额”与“获批累计总额减来源已用”中的较小值；从新锚点起含复制、暂停与恢复。源超时、时间倒退、预算或间隔口径不明、额度用尽即拒绝。新标签不自动获得新一整份预算。方案未实施，PPO 后续另议。

**拟合条件复核（D2 待批）**：沿用[原建议](#首次实验的决定顺序与建议均未批准)，一次固定配方，不做搜索。`b0a04b6` 实际检查见 `fast_chase_spec.py:445–490` 和 `dual_rate_e4.py:1728–1759`。开启目标 MSE 的代码比较值含 `max(方差, 1e-12) + 1e-15`，方差退化时不能据此声称优于常量预测。`fleet_spec.py:713–740` 的总表通过不等于留出草案通过；协调器每臂拟合后立即重验，F 失败时不能假定已经有 R。建议按中、尾列分开审查确定性开关和下界抬升，专家有抬升而该列无命中时停在诊断，缺支持样本标未验证。该旁算不证明闭环接管；整程前另定 D4，正式更新前仍需独立方法审查及 §0.8.2。执行轮只做 [RESULT](RESULT.md) 顶部离线核查。

**交接指纹**：接手时上一基准 555 项一致；本轮仅计划页变化。开工与收尾从 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_freeze_independent_20261221/protected_docs.sha256
  echo "ebcea5b2e364329af7df11a92164d4bd04e4540d302be717407a4e14c43e4041  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-21 · 首次 BC 工作顺序与交接指纹

按负责人“there's no need to approval, just plan”，跨标签交接已列入 `PROJECT_PIPELINE.md` §0.1 拟合前准备，不单列审批事项。前文提案的技术约束供计划引用。当前交接范围为 [RESULT](RESULT.md) 顶部离线核查。本次只调整计划与交接说明，旧指纹 555 项中仅计划页变化。以下为最新核对命令：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_freeze_independent_20261221/protected_docs_bc_plan.sha256
  echo "5d509a7f10332deb5ffb097a3248901f7d6423512b8a2f99cbab6072013c8288  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-21 · 首次 BC 的逐列动作与停点核查

- **范围与基点**：离线完成 RESULT 顶部三项核查；HEAD `b0a04b66d64b0abb9cdfedd1fc251a968f200701`、分支 `ckb-dev` 未变，暂存区 0；保护文档清单 `outputs/logs/review/dual_rate_freeze_independent_20261221/protected_docs_bc_plan.sha256` 固定 `5d509a7f10332deb5ffb097a3248901f7d6423512b8a2f99cbab6072013c8288` 555 项收尾核对通过（`final_manifest_check.log`）；未做 Git 写操作、真实步进/采集/拟合/评估/训练、系统任务或云操作。
- **证据目录**：`outputs/logs/review/dual_rate_bc_action_audit_20261221_150228/`（`item1_actions.json`、`item2_counts.json`、`item3_failures.json`、`item3_log_audit.json`、`holdout_input_manifest.json`、`required_inputs.json`、`repro/`、`recompute_verify_20261221/`、`recompute_verified_f_smoke/`、`commands.json`、`final_manifest_check.log`、`check_all_final.log`、`git_final_state.json`、`evidence_sha256.txt`）。
- **命令与退出码**（均只读代码/归档；证据目录内脚本与输出不触达主源码）：
  - `wsl.exe -e bash /mnt/d/Code/MultiAgent/traffic_rl_project/outputs/logs/review/dual_rate_bc_action_audit_20261221_150228/repro/intake.sh`：rc=0；`intake_wsl.log` 记录 `MANIFEST_INTAKE_OK` 及 9 个关键归档输入哈希。
  - `wsl.exe -e bash .../repro/run_item12_dev.sh`：rc=0（`item12_run.exit`: elapsed_s=24）；输出 `item1_actions.json`、`item2_counts.json`、`holdout_input_manifest.json`。
  - `wsl.exe -e bash .../repro/run_item3_dev.sh`：rc=0（`item3_run.exit`: elapsed_s=11）；输出 `item3_failures.json`、`item3_log_audit.json`。
  - `wsl.exe -e bash .../repro/recompute_readonly.sh .../recompute_verify_20261221`：rc=0（`recompute_summary.json`: `item12_rc=0` 25s、`item3_rc=0` 6s；状态哈希、逐列计数、反例、日志审计字段与主证据逐项一致；27 项输入哈希核对见 `recompute_inputs_check.log`）。
  - `wsl.exe -e bash .../repro/test_future_verified_f_recompute.sh`：rc=0；`recompute_verified_f_smoke/verified_f_readonly_recompute.json`（合成 verified pair 根只读复算路径冒烟，非真实拟合效果）。
  - `bash scripts/check_all.sh`：rc=0（`check_all_final.log`/`check_all_final.exit` 为收尾运行记录）。
- **关键读数**：合成 F 固定种子 20261221 后，正式 `load_for_evaluation` / `load(weights_only=False)` / `load(weights_only=True)` 状态一致（SHA-256 `4229c2cb…ec8a47c`），120 行逐列单行调用失配 0；人工样本四类与 D4 解码核对（rule/learned 各 6000 事件，公式逐位相等、最大差 0）通过。H0 留出边界 22016..27393（5378 步/10756 行，中/尾各 5378 行）与 E2 分表一致；合成 F 在 H0 留出全关，中/尾策略开启 0、专家开启 1143/1659、漏抬 1143/1659、双方交集 0、策略抬升分母 0 标 `unverified`；D4 历史 learned 留出 952 步/1904 行（中/尾各 952）另报：双方交集 248/496、漏抬 94/256、误抬 431/144、开启未抬升 22/51，闭合全部 true。失败三例分别触发于 `dual_rate_e4.py:1658`、`:1735`、`:1816`，均写 `FAILED`、保留现场且二次恢复被拒；中断恢复对照中 F 单臂标记合法复用、不重派 F。H0/H1 存档日志采集耗时 338s/337s 明示，拟合耗时仅可由完成行时间戳差得 4241.212s/4241.097s，无独立快臂拟合耗时或峰值内存字段；最低成本外部记录用 `/usr/bin/time -v`（当前 WSL 可用）包装各阶段子进程，或 `wait4`/`resource` 及 `/proc/<pid>/status VmHWM`。
- **文档**：仅追加本页 `RESULT.md` 回执、`PROCESS.md` 恢复点与 `LOG.md` 本条；证据清单见同目录 `evidence_sha256.txt`。停止。

## 2026-12-21 · 首次 BC 动作与停点独立复验

**裁定**：合成权重重载、历史逐列动作核数、三类失败与中断对照通过。交付的 `recompute_verified_f_readonly.py` 明示以 H0 归档为样本，接受为历史参考；尚缺 F 自身留出集复算。已将此独立项与跨标签最小交接合并到 [RESULT](RESULT.md) 顶部工作单。无真实双频拟合结果，不能由合成夹具推断策略接管或学习增益。

- **复验范围**：`ckb-dev` / `b0a04b66d64b0abb9cdfedd1fc251a968f200701`，暂存空，开工状态与冻结后逐行一致，未见在跑进程或匹配计划任务。`outputs/logs/review/dual_rate_bc_action_audit_20261221_150228/` 交付清单 49/49、复算输入 27/27 一致；清单 SHA-256 `f515b31ed5e85ac730b5a461fbf54715e41d7af89090e591a4c1b1e32337efcc`。独立证据 `outputs/logs/review/dual_rate_bc_action_independent_20261221/`，15 项清单 SHA-256 `d833eed6d2c9c9346dcef57f31d67b929355e16dbaae6493d9c15734dee9de69`，保护清单另存。
- **复现**：WSL 项目目录下 `bash <交付目录>/repro/recompute_readonly.sh <独立目录>/replay` 和 `/home/chano/miniconda3/envs/traffic_rl/bin/python <独立目录>/check.txt` 最终均 rc=0，重跑用新目录。四份结果递归比较，27 个不同值仅涉及当次保存文件摘要、临时路径、计时或停止时间；动作、计数、重载张量摘要及失败分流一致。失败夹具中部分标签文件摘要也变化，不能声称所有文件跨次逐字节一致。初次独立对照额外指定单线程时张量摘要与交付不同，改用原复算环境后相符；没有做差异归因，下面两组读数直接使用同一物理文件。
- **独立反例**：`check.txt` 在临时检出的实际提交树，用固定 `torch.manual_seed(20261221)` 与正式调度器的合成 worker 生成完整拟合停点，重新核验组标记。F 快网络摘要 `4229c2cb4dc3eef95fb66c6e24aba9e7f1297dab0f13165590827ed51ec8a47c`。从该 F 自带的标签和切分读取原始步 512 起的 1024 行，正式加载后逐行确定性开启中列 272、尾列 248。随后运行交付复算片段，读同一 checkpoint，在 H0 历史步 22016 起的 10756 行两列各开启 0 次，复现原表。前后源目录快照相同，见 `check.json` 的 `own`、`historical`。夹具用网络自身生成标签，不能把零错配当拟合质量。两组差异说明输入来源必须明确，未证明未来真实 F 与 H0 一定不同。
- **解码与覆盖**：独立按两份 D4 元数据速度和控制时点误差复算 12000 事件，协调和解码下界逐值相等，严格抬升与增量超过 `1e-9` 的计数在这些事件一致。历史未训练随机快策略留出段，中/尾列开关混淆及抬升交集 248/496、漏抬 94/256、误抬 431/144 复核一致。H0 观测和标签三摘要与早先独立重建一致；10756 行中 586 行目标无效、其中 498 行专家仍开启，须单列回退状态，不静默删行。
- **失败与计时**：`replay/item3_failures.json` 的两组 F 拒绝只派发 F；慢权重不一致派发 F、R 后拒绝。三次均无可用双臂停点，恢复拒绝且现场未变。中断对照仅重派 R。第一例模拟完成后单臂总表为假，在协调器拒绝；实际 `fleet_spec.py` 也可能在写判据后由 worker 先抛错，不能据此承诺所有失败都有权重文件。独立读 H0/H1 原日志，采集跨度 337.683/336.993 秒、慢拟合相关日志跨度 4241.212/4241.097 秒。外部计时只能覆盖所包进程；同一 fit 进程内的采集、慢拟合、快拟合不能靠一次 `/usr/bin/time -v` 精确拆分，最大常驻集也不是全进程树同时占用峰值。

**交接指纹**：上一基准 555 项通过，更新后仅计划页变化。开工与收尾从 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_action_independent_20261221/protected_docs.sha256
  echo "2ae0b70e17e2ef49ab0777aa5d5e5ccc23832d02e545024dd61e86c497bea60b  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-21 · 双臂 BC 权重交接与自身留出复算

- **范围与交付**：基点 `b0a04b66d64b0abb9cdfedd1fc251a968f200701`、分支 `ckb-dev`；证据目录 `outputs/logs/review/dual_rate_bc_transfer_20261221_155418/`；候选补丁 `candidate.patch`（SHA-256 `7b1f0fc714fdd063b6fc00d848e40dfb374d7c59a0a5fca970658cc34fdbf169`，4 文件：`src/trainer/dual_rate_e4.py`/`scripts/local/dual_rate_pair.py`/`scripts/local/dual_rate_pair.ps1`/`tests/test_dual_rate_e4.py`），应用至 LF 后逐文件摘要见 `applied_tree_files.sha256`；未暂存/提交/推送；未做真实步进/采集/拟合/评估/训练/任务注册/云操作。
- **机制**：在既有配对入口 `owner_approval.json` 增加显式 `handoff`（源标签/提交/两边输入摘要/源停点与锚点摘要/14 件产物摘要/累计总额/阶段间等待口径），目标只允许 `stop_after=bc_eval`；源须唯一 fit 停点、无后续痕迹与活动锁、完整单臂 marker 与双臂重算一致；目标在锁内独立逐字节复制 14 件并复核、生成自己的锚点/单臂 marker/pair marker/`handoff_verified.json`，不复制源批准/锚点/运行标志；导入失败保留现场并写 `FAILED`，无回执，不进入评估或回退采集/拟合；恢复不重导、不重派已核验点。计时按源锚点到 `stage_stop.json.stopped_at`、阶段间等待策略 `counted`/`excluded_authorized_review`，有效上限 `min(本阶段上限, 累计剩余)` 写入目标锚点并由 Python 与 PS1 检查。
- **命令与退出码**：
  - `wsl.exe -e bash .../repro/intake.sh`：rc=0，`MANIFEST_INTAKE_OK`（固定 `2ae0b70e…`）、HEAD `b0a04b6`、暂存 0、状态 5203、无活动进程。
  - `wsl.exe -e bash .../repro/build_candidate_patch.sh`：rc=0，候选补丁 SHA `7b1f0fc7…bf169`。
  - `wsl.exe -e bash .../repro/final_validation.sh main`：rc=0；`candidate.patch` 应用到含空格隔离树 commit `2386ac53…`、`dirty_frozen=0`；compile rc=0；专项 `58 passed in 97.54s`（rc=0）、补充 `3 passed in 4.06s`、旧入口 `32 passed in 9.55s`、`boundary_probe.txt` rc=0（63s，10 采集器入口/2 恢复/2 错配拒绝；`boundary_summary.json`）。
  - `wsl.exe -e bash .../repro/final_validation.sh probe`：rc=0（58s）；真实 `prepare` 预检源/目标各 233 项，目标 F/R 各一次子进程采集器入口（collector guard ok，PIDs 不同），零 worker/零更新，14 件字节一致，源快照不变；反例（降级/预放/半复制/源篡改）拒绝原因见 `probe_summary.json`；`delivery.json` 汇总。
  - `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .../repro/validate_ps1.ps1`：rc=0 `PS1_PARSE_OK`。
  - `python .../repro/recompute_f_own_holdout.py <pair_root> <out_json>`：源/目标各 rc=0，输出 `own_holdout_source/target.json`（相同 checkpoint/state/labels/split/逐行输出/逐列计数；留出 1024 行、中列开启 238、尾列 284；H0 不参与且隔离树无 H0 规则轨迹）；覆盖/写入源内/缺件/篡改 split 反例 rc≠0 且无输出。
- **未覆盖项**：无真实拟合产物/真实整程；F 自身留出仅合成夹具验证；未真实注册/启动 Windows 计划任务（PS1 仅语法解析，既有包装静态回归通过，Python 同 effective cap 检查）；磁盘满/OS 崩溃未演练；真实交接批准未生成。收尾指纹/门禁/暂存区/证据清单见同目录 `final_manifest_check.log`、`check_all_final.log`、`git_final_state.json`、`commands.json`、`evidence_sha256.txt`。停止。

## 2026-12-21 · 双臂 BC 交接独立复验

**裁定：正常交接与自身留出复算通过；来源完整性、计时、恢复和 Windows 查询退修。** [下一轮交接单](RESULT.md) 只处理以下反例，并行准备首次 fit 清单。现有合成证据不能判断实际初始化质量、闭环接管或学习收益。

**范围与复现**：`ckb-dev` / `b0a04b66d64b0abb9cdfedd1fc251a968f200701`，暂存空，较冻结后状态只增加候选四文件。主目录 `.git_commit` 仍为 `0b7b499…`。`outputs/logs/review/dual_rate_bc_transfer_20261221_155418/` 下清单 47/47，清单 SHA-256 `f8d12e06d7504c615fd937d678cad9c56deaf3b78ccdf44943ebdec17a3df34c`。补丁 `7b1f0fc7…bf169` 在基点通过 `git apply --cached --check --whitespace=error`；隔离应用后四文件与交付摘要及主目录 LF 内容一致。独立证据目录 `outputs/logs/review/dual_rate_bc_transfer_independent_20261221/`（下称本目录），40 项 `evidence_sha256.txt` 的 SHA-256 `5e7f59f3d10c46d28466b598ba6dce3598ef5d061949b4ce1dea80fd2da2b96b`，保护清单另存。

- **回归**：从仓库基点导出代码到含空格 WSL 临时 Git 树，沿用交付 `repro/final_validation.sh main` 的输入与命令，改用独立临时路径、只读候选和独立输出，核对应用后四文件。`regression/` 编译、专项 58、补充 3、旧入口 32、进程探针均 rc=0；补充有两项重合。冻结路径前后干净；15 个 PID、10 个采集器入口、两次恢复，常规替身终态 `DRAFT_ONLY_NOT_APPROVED`。
- **正常交接**：WSL 项目目录以 `/home/chano/miniconda3/envs/traffic_rl/bin/python <本目录>/recheck.txt review` 运行，rc=0。该片段以交付探针为底，固定合成权重生成种子，另加 `extra.txt`，最终执行内容见 `review/probe.txt`。真实预检各 233 项，F→R 两个不同采集器子进程通过入口鉴权，计算由替身截断。目标零训练 worker，14 件字节相同且各自与源不是同一文件，源快照不变。降级、预放、半复制、篡改来源的对照符合预期。
- **自身留出**：隔离环境无 H0 规则轨迹。固定 `torch.manual_seed(20261221)`，复现上轮快网络 `4229c2cb…8a47c`。独立重载并逐行复算原步 512–1023 的 1024 行，与交付片段在源和目标的开关、连续输出、请求速度及概率组合摘要相同（`a77ac7cf…8ddfe`）。中/尾列开启 272/248，混淆与抬升计数一致。交付原夹具 238/284 使用另一组权重。两组均为合成自标注，零错分不作性能证据。

**阻断反例**（均在临时目录，不改历史证据）：

1. `review/independent.json`：删除源 `gate.ok` 或 `elapsed_cumulative.json`、将源累计计时置为达限且 `exceeded=true`、把正式停点前移到启动时再绑定新摘要、单独放入 `F/results/train_history_fleet_seed2.json`，五种情况预检均放行。正常对照最后读数 2.043513 秒，正式停点 2.044154 秒。应以正式停点扣账，并以最后计时检验矛盾，不能要求两者相等。见候选 `dual_rate_e4.py:942–1086`。
2. `review/independent.json` 另有三个异常恢复通过预检。再以 `recheck.txt dispatch` 运行协调器入口，rc=0 表示复现成功。见 `dispatch/dispatch.json`：源计时已达限却仍调用 F 评估替身；将源恢复原样后，正常恢复记到 120 秒，再传入启动后 10 秒，读数被覆盖为 10 秒并再次调用替身。将目标 R 权重换成源文件硬链接亦派发 F；恢复独立副本后放入 `STOPPED_AFTER_full`，该标记被删且派发 F。均在评估函数入口主动中断，没有运行数值评估。入口演示为连续注入；修复验收应逐例使用独立正常起点。见 `dual_rate_pair.py:144–158,1013–1018,1052–1074`、`dual_rate_e4.py:1372–1427,2079–2157`。
3. Windows 项目目录 `D:\Anaconda\python.exe -X utf8 <本目录>/check_wrapper.txt` rc=0。`windows_check.json`：临时最小夹具，模拟启动后 300 秒正常写入阶段停点、7200 秒查询。只调用 `.ps1 -Mode check`，fit、bc_eval 和无停点的运行对照均 rc=4 并新增 STOP。查询分支仅排除 FINISHED/FAILED，事后查询也可能使来源被拒。只验证查询行为，没有注册任务或运行真实窗口。

**保护指纹**：接手前 555 项通过；本轮更新后只变更计划页。执行前后在 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_transfer_independent_20261221/protected_docs.sha256
  echo "b279cf77314cefc183f5261480415c7766112d8630612a992dac961ec6c2c142  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```


## 2026-12-21 · 双臂 BC 交接计时与恢复检查、首次仅拟合清单（完成）

- **范围**：`ckb-dev` / `b0a04b6` / 暂存 0。新增证据目录 `outputs/logs/review/dual_rate_bc_recovery_20261221_224404/`；保护清单固定 `b279cf77314cefc183f5261480415c7766112d8630612a992dac961ec6c2c142` 核对见 `intake_wsl.log`、`final_manifest_check.log`。仅追加 RESULT/PROCESS/LOG；未做 Git 写操作、真实步进/采集/拟合/评估/训练、任务注册/启动或云操作。
- **修前旧候选证据**：`wsl.exe -e bash .../repro/run_probe_iso.sh old <旧 candidate.patch> old .../old_failures.json` rc=0（70s）；结果 `old_failures.json` 记录五类来源完整性反例与目标回退/硬链接/冲突/孤立停点均到达评估替身（`PairInterrupted`、`evaluator_calls` 非空、`target_changed=true`，回退后 `elapsed_after=10.0`）；旧 Windows `repro/windows_check_probe.py old_dual_rate_pair.ps1 old_windows_check.json` rc=0，记录 fit/bc_eval 正常停点过上限 rc=4 + 新增 `STOP`，冲突/孤立/残缺/损坏停点 rc=0（冲突过上限 rc=4+`STOP`）。
- **修复后命令与退出码**：`D:\Anaconda\python.exe .../repro/build_patches.py` rc=0 -> `candidate.patch` SHA-256 `56f20130c30e889d0612116e7ae30e78739d3fe4a2dddbfe8116b691a876cb0d`、`recovery_delta.patch` SHA-256 `bed141d14051f87f22982cbec8fcc18ffa4f0cb8ab89d496c954737dc8c060e9`，应用完整补丁到干净基点四文件逐字节一致；`wsl.exe -e bash .../repro/final_validation.sh` rc=0（HEAD `c180fb5a15dfeb4dcfe61633d5a8728708e283de`，`dirty_frozen=0`/`dirty_after_tests=0`，`compile_candidate.exit` rc=0，`final_pytest.exit` rc=0 75 passed 114.57s，`final_supplemental.exit` rc=0 3 passed 4.01s，`final_oldentry.exit` rc=0 32 passed 9.88s，`boundary_probe.exit` rc=0 63s；`boundary_summary.json` 10 个采集器入口、2 次恢复）；`wsl.exe -e bash .../repro/run_probe_iso.sh fixed .../candidate.patch fixed .../recovery_acceptance.json` rc=0（65s；源五类与目标四类全部拒绝、评估/worker 零调用、目标与源快照不变、回退计时保持 120s；合法交接 14 件独立、F/R 各一次采集器入口不同 PID、零 worker/FAILED）；`D:\Anaconda\python.exe -X utf8 .../repro/windows_check_probe.py scripts/local/dual_rate_pair.ps1 windows_check_fixed.json` rc=0（fit/bc_eval 正常停点过上限 rc=0 无 STOP、running_timeout rc=4+STOP、冲突/残缺/损坏 rc=5 且快照不变）；`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .../repro/validate_ps1.ps1` rc=0 `PS1_PARSE_OK`。`first_bc_fit_checklist.json` 记录首次仅拟合清单；未写入新阈值或启动授权。
- **收尾**：保护清单（`dual_rate_bc_transfer_independent_20261221/protected_docs.sha256`，固定 `b279cf77…c142`）与门禁 `bash scripts/check_all.sh` 结果见 `final_manifest_check.log`、`check_all_final.log`/`check_all_final.exit`；HEAD/分支/暂存区/状态见 `git_final_state.json`（暂存 0，仅 4 文件修复差异），证据摘要见 `evidence_sha256.txt`、`commands.json`。停止。

## 2026-12-21 · BC 恢复与拟合清单独立复验

**裁定**：入场退修通过。运行中仍能倒扣累计时间，候选暂不冻结。首次拟合清单的速度表摘要有误，以本节勘误为准。[下一轮任务](RESULT.md) 只处理共用计时和清单核实。本轮使用模拟时钟与合成权重，没有真实拟合或整程结果。

**证据和范围**：`ckb-dev` / `b0a04b66d64b0abb9cdfedd1fc251a968f200701`，暂存空；相对上次本地冻结状态仅增四个预期文件。`outputs/logs/review/dual_rate_bc_recovery_20261221_224404/` 的清单 48/48 通过，清单 SHA-256 `cd1f7fe297e1d187acf0f4f325ece71813d95bbf59bebf08b3ce69cba5be6165`。新候选 `56f20130…6cb0d` 与旧候选加 `recovery_delta.patch` 在隔离导出树逐文件相同，四个文本文件与工作区 LF 内容一致，新增行无超 100 字符。独立证据在 `outputs/logs/review/dual_rate_bc_recovery_independent_20261221/`，45 件 `evidence_sha256.txt` 的 SHA-256 `f60dc68bb63185d33b99ec06b6dddc5e363b190c5bf65453d18037d7f99c7f18`，保护清单另存。

**通过项**：WSL 项目目录以 `/home/chano/miniconda3/envs/traffic_rl/bin/python <独立目录>/isolate.txt` 分别带 `regression`、`verify`、`fit` 参数串行执行，均 rc=0，表示复现完成。片段固定本轮补丁及证据目录，不可原位重跑；复用时在新目录适配候选、新夹具与断言。临时树 HEAD `c180fb5a…` 只标识测试夹具。

- `regression/`：编译通过，专项 75、补充 3、旧入口 32 全过，补充中两项重合；15 个 PID、10 个采集器入口、2 次恢复，常规路径终态 `DRAFT_ONLY_NOT_APPROVED`。Windows 用 `D:\Anaconda\python.exe -X utf8 <交付目录>/repro/windows_check_probe.py scripts/local/dual_rate_pair.ps1 <独立目录>/windows.json`，rc=0。临时目录八例与交付逐项一致，正常停点查询不写 STOP，运行超时仍拦截。
- `verify/result.json`：复用交付探针，源停点回拨反例改为退至启动时刻，消除对夹具耗时超过一秒的依赖。五例来源、四例恢复全部在派发前拒绝，文件快照不变；恢复请求从 120 秒退至 10 秒被拒，保留 120 秒。合法目标 14 件独立且逐字节一致，F、R 各一次合法采集器替身入口，零训练 worker。
- `verify/clock.json` 的 `pause60`：候选原测试把 `+60` 改为 `+10`。独立测试使用同一模拟时钟覆盖协调器、评估入口及子进程授权。F 已核验、R 在评估函数入口中断，暂停 60 秒后只补 R；未重新复制，原 F 结果、权重、锚点和交接回执不变，最终累计 60 秒。见 `clock.txt` 和 `verify/executed.txt`。

**同一个运行中计时缺口，两个实测后果**：

1. `fit/fit.json`：同一源标签内 F 返回时累计 120 秒，R 进入时读回 120 秒。正常 R 返回时 180 秒，正式停点扣账约 180 秒。独立异常组在 R 返回时回拨至第 10 秒，生成了早于 F 核验时间的正式 fit 停点及成对回执。新标签仅做交接预检，按显式排除审查间隔的模拟口径，接受来源并仅扣 10 秒。此例全程没有调用恢复。
2. `verify/clock.json` 的 `during_F_rollback`：目标合法恢复至 120 秒，F 评估替身返回前读回 120 秒，随即回拨至第 10 秒。R 仍通过子进程入口，写出成功评估停点，末次累计仅 10 秒。候选 `dual_rate_e4.py:2403–2435` 的写回用启动锚点直接重算、覆盖先前记录，后续入口只能看到较小值。`dual_rate_pair.py:708–710,1123–1126` 为对应阶段返回后的检查点。上述为受控回拨反例，不表示真实机器发生了回拨。

**首次拟合清单勘误**：

- `checklist_audit.json`、`verify/inputs.json`：本次预检 233 项逐件核对。原清单六个具名摘要中五个匹配干净树；`outputs/sim_validation/phys_validation/refspeed_baseline_20261125_191448/ref_speed_table.npz` 长 417622 字节，原文件 SHA-256 **`429b249d6fa688dccf1cca688c03e3d2b6c2af562c96241bb4a5ffd6ab909134`**，与前次冻结 `dual_rate_freeze_independent_20261221/commit.json` 和实际预检一致。在内存把三处 CRLF 字节对改为 LF 恰好得到清单的 `81307366…8269c`，不能拿该值验二进制。原件未改。脚本摘要应以实际部署字节为准；`.git_commit` 可不存在，若存在不得覆盖为旧版本。主工作区仍有旧戳。
- `verify/F.yaml`、`R.yaml` 与调用链：seed2、CPU、每臂 1 集、31500 步上限、6000 轮；`fleet_spec.py:125,549–552` 默认学习率 0.005，F 快拟合复用轮数与学习率。`fast_chase_spec.py:457–468` 的开启目标比较为 `MSE < max(方差, 1e-12) + 1e-15`，与严格低于方差有区别。拟合阶段在每臂的 worker 内采集，不派发整程评估采集器。自身留出复算先验双臂及成对回执，正常 fit 源无需目标交接回执。仅有 F 时不可套用双臂通过流程。
- 估算核对 E3 归档：BC 2.79–3.29 h，完整串行 12.30–16.35 h，均非实测或获批限额。按[决定顺序](#首次实验的决定顺序与建议均未批准)区分 D2、整程与更新前条件；§0.8.2 及独立方法审查的适用要求保留。冻结、真实窗口与所有后续阶段均未因本轮复验取得授权。

**保护指纹**：接手前 555 项一致；更新后仅计划页变化。执行前后在 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_recovery_independent_20261221/protected_docs.sha256
  echo "5dd9deba2832122bef4a4a531bafd276d3089357ea52683a23f94e6b68a81446  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-22 · 共用计时修复、统一时钟验证与首次仅拟合清单（交回证据）

- **范围与交付**：`ckb-dev` / HEAD `b0a04b6` / 暂存 0；证据目录 `outputs/logs/review/dual_rate_bc_clock_20261222_000631/`；`candidate.patch`（相对 `b0a04b6` 四文件，SHA-256 `aa80313c201180e2d95accfcd8898ad80b2f8f40cd6550f257665e7651138d5c`，2747 行）、`clock_delta.patch`（相对本轮起点旧候选 `56f20130…cb0d`，SHA-256 `0a0af6f1dfbec93301ac5251682aa7f4381c80c23a2b6fd3575f3d8ca6fcc6a0`，仅 e4 与测试两文件）。应用至 LF 逐文件摘要 `applied_tree_files.sha256`：`dual_rate_e4.py` `2fdefad3…4e685`、`dual_rate_pair.py` `ff4bfbaa…e5301`、`dual_rate_pair.ps1` `a6eafbb6…4711`、`test_dual_rate_e4.py` `a5100097…f83`。未暂存/提交/推送；无真实步进/采集/拟合/评估/训练/任务注册/云操作。
- **共用计时**：`e4.check_cumulative_timeout`（行 2402 起）写回前调用 `validate_elapsed_continuity`：首次合法建账（无 `elapsed_cumulative.json`）直接写入；已有记录先校验标签/锚点/上限/超限状态及单调水位，锚点后回退抛 `DualRateContractError` 且不改写原文件、不写 `STOP`、不写成功停点（`FAILED` 回执允许）；当前确实达到上限才写 `exceeded=true`+`STOP`+`DualRateTimeoutError`。`validate_launch_credentials` 对默认墙钟（`clock=None`）也调用连续性校验；`supervise_process` 在派生前与轮询中均做连续性校验，回退时终止并回收进程组、保留原水位。协调器 `guard_dispatch`/评估入口/采集器 guard 共用同一路径；原授权、两种等待口径与源扣账终点未变。
- **统一时钟与反例**：测试新增 `_unified_clock`/`_ControlledTime` 及 autouse `_unify_execute_clock`（`e4.time`/`dp.time`/`dp.execute` 同一模拟钟；采集器替身 guard 子进程经 `UNIFIED_TEST_EPOCH` 使用同一 epoch），恢复旧测试 `+60s` 暂停并断言 elapsed=60；新增 5 项（共享写回/默认墙钟/达限、监督回退回收、fit 回退与正常 180、目标 F 后回退 R 前停止、已有交接恢复测试加采集器 guard）。`repro/clock_probe.py` 在旧/新候选隔离树（含空格、真实 prepare/合成权重、截断计算）运行：
  - `old_clock_probe.exit` rc=0 elapsed_s=48，`old_clock_probe.json`：`fit.rollback_10` 旧候选成功停 fit、`elapsed_s=10.0`、`STOPPED_AFTER_fit=true`；`clock.during_F_rollback` 旧候选 `bc_eval`、`seen=[F@0,F@120,R@10]`、collectors `[F,R]`、elapsed `10.0`、成功停点。
  - `fixed_clock_probe.exit` rc=0 elapsed_s=39，`fixed_clock_probe.json`：`fit.rollback_10` error `cumulative elapsed rollback rejected: recorded 120.000s > current 10.000s`、elapsed 保持 120.0、`FAILED=true`、`STOPPED_AFTER_fit=false`、`bc_pair_verified=false`、无 R/F 停点；`fit.normal_180` elapsed 180.0、停点 180s、源扣账 `179.99999976s`（浮点 ISO 微秒取整）；`clock.pause60` `seen=[F@0,R@0,R@60]`、collectors `[F,R]` 不同 PID、elapsed 60.0、停点 true、FAILED false、14 件/回执/锚点/F 评估未变、源不变；`clock.during_F_rollback` `seen=[F@0,F@120]`、collectors `[F]`、elapsed 120.0、`FAILED=true`、无 bc_eval 停点/无 R eval、F eval 存在、14 件/回执/锚点不变、源不变；逐时点读数见 `readings`/`before_rewind`，前后文件快照见 `snapshot_before_resume`/`snapshot_after_resume`。
- **真实 prepare 清单实核**：`repro/run_checklist.sh` -> `checklist_prepare.exit` rc=0 elapsed_s=6；含空格干净树（`/tmp/dual rate bc clock checklist 20261222/repo`，HEAD `a5898ee8…610e`）仅 Git 基点+候选+速度表/meta 外部输入；真实 `dp.prepare(synthetic=False)` rc=0，产出仅 6 个预检文件，无 `owner_approval.json`/启动/停点。`checklist_inputs_audit.json` 逐项 233/233 磁盘原始字节匹配，分类 229 Git 运行输入+2 外部+2 生成配置；速度表原始 SHA-256 `429b249d6fa688dccf1cca688c03e3d2b6c2af562c96241bb4a5ffd6ab909134` 与上次冻结/独立 verify 一致，覆盖旧清单 LF 归一化误值 `81307366…`；meta `0b8742cf…e8be6`；版本 `prepared.runtime_version` 一致、无 `.git_commit` 旧戳；F/R 三目录与仅 supply 差异；实际配方/ D2 差异/分阶段待决/资源边界/回归夹具区分/自带 F 留出复算片段指针写入 `first_bc_fit_checklist.json`；`prepared_*.json/yaml` 保留。
- **回归命令与退出码**（隔离含空格树，fixture commit `d0036d08…a234f`，`dirty_frozen=0`/`dirty_after_tests=0`；`final_tree_build.txt`、`applied_tree_files.sha256`）：
  - `wsl.exe -e bash .../repro/final_validation.sh compile|pytest|small|boundary`（拆分运行，各次重建相同候选树）：`compile_candidate.exit` rc=0；`final_pytest.exit` rc=0 elapsed_s=123（`final_pytest.log`: **80 passed in 119.11s**）；`final_supplemental.exit` rc=0 elapsed_s=6（3 passed in 4.10s）；`final_oldentry.exit` rc=0 elapsed_s=11（32 passed in 9.80s）；`boundary_probe.exit` rc=0 elapsed_s=67，`boundary_summary.json` keys/counts 10 collector 点、2 次恢复、F/R loaded 与 fit 供给 learned/rule、10 点 verified。
  - `wsl.exe -e bash .../repro/run_clock_probe_iso.sh old|fixed` 上述；`wsl.exe -e bash .../repro/run_recovery_probe_iso.sh fixed .../candidate.patch fixed .../recovery_acceptance.json` rc=0 elapsed_s=57（`fixed_recovery_probe.exit`）：九反例 `missing_source_gate`/`missing_source_elapsed`/`source_exceeded`/`stop_before_last_check_rebound`/`source_update_history_json`/`rewind_120_to_10`/`resume_hardlink_R`/`resume_conflicting_stop`/`resume_orphan_stop` 均为 `DualRateContractError`/`DualRateTimeoutError` 拒绝；`positive_handoff` stage=bc_eval、14 件独立字节等、源不变、worker 0、collector F/R 各一次 PID 1249/1262。
  - `D:\Anaconda\python.exe -X utf8 .../repro/windows_check_probe.py scripts/local/dual_rate_pair.ps1 .../windows_check_fixed.json` rc=0（fit/bc_eval 正常停点过上限 rc=0 无 `STOP`；running_timeout rc=4+`STOP`；冲突/残缺/损坏 rc=5 快照不变）；`powershell ... validate_ps1.ps1` rc=0 `PS1_PARSE_OK`；`D:\Anaconda\python.exe .../repro/build_patches.py` rc=0 上述两补丁哈希；`D:\Anaconda\python.exe .../repro/final_git_state.py` rc=0 -> `git_final_state.json`（HEAD `b0a04b6`、分支 `ckb-dev`、暂存 0、四文件修改、`.git_commit` 旧 `0b7b499…`、manifest/gate rc0）。
  - 环境现象：WSL `systemd-timesyncd` 初始同步期间两次 boundary 尝试（合并 `all` 与单 `boundary`）在监督轮询读到真实钟回退 `14.115s>13.849s`、`34.739s>33.976s` 并按新水位 fail-closed 拒绝；退避时钟稳定后 `boundary_probe.exit` rc=0（67s），未改容差。
- **收尾**：`repro/final_checks.sh` rc=0（`final_manifest_check.log`: pinned manifest sha256 `5dd9deba…81446` OK、`MANIFEST_FINAL_OK`；`check_all_final.log`: `[GATE OK]`，`check_all_final.exit` `rc=0`）；证据清单 `evidence_sha256.txt`、`commands.json`、`git_final_state.json`。文档仅追加 RESULT 回执、PROCESS 恢复点与本 LOG 节；停止。

## 2026-12-22 · 运行计时与部署输入独立验收

**通过，结束执行工具开发。** 拟合和评估在运行中均能拒绝从已记录的 120 秒退到 10 秒。检查针对已落盘计时，沿用 1 毫秒容差；不据此保证两次记录之间的每次系统时钟波动都能发现。四文件可进入冻结环节。尚无真实双频 BC、整程或 PPO 结果。下一轮见 [RESULT](RESULT.md)，只核实验判读。

**证据**：以下目录相对 `outputs/logs/review/`。交付 `dual_rate_bc_clock_20261222_000631/` 清单 71/71，SHA-256 `188ccfebd516db26fd27b818805d178bf62203a139eb143a127872a343553fda`。独立目录 `dual_rate_bc_clock_independent_20261222/` 清单 45/45，SHA-256 `42276b6206fde4f836d32b3262811fa706d360f033750c85be4db3d04427ccb0`，保护指纹另存。WSL 项目目录用 `/home/chano/miniconda3/envs/traffic_rl/bin/python` 依次执行独立目录的 `replay.txt regression`、`inputs.txt`、`replay.txt verify`、`replay.txt fit`，均 rc=0。片段复用上次独立隔离与反例脚本，目录已占用，复验另建目录。拟合、评估与更新计算均已截断。

| 独立证据 | 结果 |
|---|---|
| `regression/` | 完整补丁与 `56f20130…6cb0d` 加本轮差异逐文件一致。编译、专项 80、补充 3、旧入口 32 全过，补充与旧入口重合两项。常规路径 15 个进程、10 次采集器入口、2 次恢复，终态仍为草案。PS1 与上轮相同，本轮交付的 Windows 八例输出与上次独立结果逐字节一致。 |
| `fit/fit.json` | R 进入时已有 120 秒。退到 10 秒后保留 120 秒并报失败，无成对回执和成功停点。正常到 180 秒，交接预检按正式停点扣约 180 秒。 |
| `verify/clock.json` | 目标恢复到 120 秒后 F 返回时回拨，前后计时内容相同，只有 F 进入采集器，未派发 R，无成功停点。正常暂停 60 秒后仅补 R，累计 60 秒；源、14 件副本、锚点、交接回执和原 F 结果不变。 |
| `verify/result.json` | 五个来源和四个恢复反例均在派发前拒绝，快照不变。正常交接 14 件独立且字节相同，源不变，F/R 各一次采集器入口、零拟合进程，停在 `bc_eval`。 |
| `inputs/supervision.json` | 两个独立真实子进程写出 PID 后分别触发受控回拨与恰好达限，均收到 SIGTERM，退出码 −15，PID 确认消失。回拨原文件逐字节不变且无 STOP；达限记录 180 秒、超时和 STOP。 |

**冻结核对**：`intake.json`、`freeze_scope.json`。`ckb-dev`，基点 `b0a04b66d64b0abb9cdfedd1fc251a968f200701`，暂存空。对照上次冻结后的工作区仅新增四处预期修改。完整 `candidate.patch` SHA-256 `aa80313c201180e2d95accfcd8898ad80b2f8f40cd6550f257665e7651138d5c`，本轮增量 `clock_delta.patch` SHA-256 `0a0af6f1dfbec93301ac5251682aa7f4381c80c23a2b6fd3575f3d8ca6fcc6a0` 仅改共用计时和测试。候选新增行未超 100 字符。

- 只含 `src/trainer/dual_rate_e4.py`、`scripts/local/dual_rate_pair.py`、同名 `.ps1` 和 `tests/test_dual_rate_e4.py`。逐层只读核对原 Git 树和四个文件的 Git 内容摘要，推算替换后整仓树为 **`f506b415038c6e6b8ba573a8cac404ae39d7c4fd`**。这是树号，不能作提交号。取得冻结权限后核对父提交、实际四文件差异和树号；不带入主工作区其余历史差异。未在主仓暂存、提交或推送。
- **部署清单勘误**：`inputs/verified.json` 与 `inputs/reconciliation.json` 优先于交付清单中的分类。`git ls-tree` 确认 `ref_speed_meta.json` 已在基点，交付方因局部导出未带该目录才手工复制。独立导出直接取 Git 元数据，仅补 `outputs/sim_validation/phys_validation/refspeed_baseline_20261125_191448/ref_speed_table.npz`，原始 SHA-256 `429b249d6fa688dccf1cca688c03e3d2b6c2af562c96241bb4a5ffd6ab909134`。项目内无测试、文档、D4 或 H1 夹具，真实 `prepare` 只产出六件预检文件。**230 件 Git 输入 + 1 件外部二进制 + 2 件生成配置**逐件与磁盘字节匹配；去掉隔离根路径后同标签与交付 233/233 相同。两臂仅名称、三目录与供给方式不同。
- 交付回执中预检树与回归树混用：交付预检 `a5898ee8…`、回归 `d0036d08…`，独立预检 `cff9052a…`、回归 `e8bcd9bf…`，均只标识夹具。实际用冻结提交的干净部署新建标签，重新核对生成配置和三目录；`.git_commit` 可缺省，存在须与实际 HEAD 一致。主工作区旧戳 `0b7b499…` 不可带入。核对 WSL 时间同步；执行方报告的两次早期回拨未在本轮独立回归中重现。

**拟合条件仍待确定**：按[分阶段建议](#首次实验的决定顺序与建议均未批准)核对。建议固定 seed2、CPU、每臂一集上限 31500 步、学习率 0.005、6000 轮，一次 F→R。开启目标实际检查为 `MSE < max(方差, 1e-12) + 1e-15`，退化时不能宣称优于方差基准。F 草案判据失败会阻断当前流程；通过也只能继续核验。原留出复算片段需同版 `tests/test_dual_rate_e4.py` 和 pytest，先验双臂及成对回执，正常拟合源无需交接回执。保留中尾列开关混淆、实际抬升和开启未抬升，留出无端点标未验证。

**运行边界**：BC 串行估算 2.79–3.29 小时，不是时限或实测。实际开窗前核对 §0.8.2、阶段授权与预算。记录各臂进程起止和可观测峰值内存；分段日志跨度不能代替独立快拟合时间，单进程峰值不代表全树同时峰值。交接需同机同提交新标签，按拟合正式停点扣账，明确等待是否计入；目标时限取阶段上限和累计余额较小者。同标签暂停照计。正式训练前仍缺独立方法审查；原 H1 `FAIL_MULTI` 保留。

**保护指纹**：接手 555 项一致，更新后仅计划页变化。开工与收尾在 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_clock_independent_20261222/protected_docs.sha256
  echo "55d80d9b3a8d2a2564be7795501808a91ac970afd714a7ebecaaea4393aa5252  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-22 · 首次 BC 动作证据与判读边界（交回证据）

- **范围与交付**：`ckb-dev` / HEAD `b0a04b6` / 暂存 0；只读复核，未改源码/测试/配置/判据/阈值。证据目录 `outputs/logs/review/dual_rate_bc_interpretation_20261222_033218/`；`repro/` 一次性只读片段不建项目工具。`freeze_scope_check.json`：`freeze_scope.json` SHA-256 `c55811a9…df95`，四文件 LF 摘要与 `dual_rate_bc_clock_independent_20261222/freeze_scope.json` 全符（HEAD/分支匹配、暂存 0）；`windows_tasks_check.txt`=NO_MATCHING_DUAL_RATE_TASKS，WSL `final_manifest_check.log` 活动进程 NONE。
- **命令与退出码**（WSL `/home/chano/miniconda3/envs/traffic_rl/bin/python`，cwd `traffic_rl_project/`，`OMP/MKL_NUM_THREADS=1`，`PYTHONDONTWRITEBYTECODE=1`；均只读归档/夹具，无真实步进/拟合/评估/训练）：
  - `python outputs/logs/review/dual_rate_bc_interpretation_20261222_033218/repro/task1_fit_interpretation.py <ev>` -> `task1_run.exit` rc=0，`task1_run.out/.err`，`task1_fit_interpretation.json`。关键：accepted own holdout source/target 相等 true；switch 逻辑反例 judge/gate 均 pass、predicted_on=0；no-active holdout judge pass=true/gate=false（fail closed）；train-no-active edge gate pass=true（代码差异）；退化 var=0 MSE=2.27e-13 gate pass、3e-6 MSE=8.88e-12 fail；no-endpoint gate pass、untested；`column_metrics` policy_on=2/lift=1/on_no_lift=1、全闭合；失败现场取自 `item3_failures.json`（sha 在 JSON）。
  - `python .../repro/task2_d4_event_links.py <ev>` -> `task2_run.exit` rc=0，`task2_d4_event_links.json`。12000 事件（2 arm×3000 raw×2 col）；两臂事件/元数据/step/config/summary 哈希与 summary 一致；decode max diff=0；rule lift 3155（lift_no_tractive 1533/765+768、no_lift_tractive 313/151+162、actions_modified 1363、lift_actions_modified 313、ab_veto 183 全 tail）; learned lift 4097（2721/1527+1194、150/63+87、b_on_no_lift 288/114+174、actions_modified 1092、lift_actions_modified 763、ab_veto 0）；各格分母闭合 true；最终请求/出力交叉、分歧行（每类前 40/25）及 provider 元数据/限制见 JSON；`event_semantics` 记录 raw step/dt/control 时点/单位（m/s、N、无量纲 ED/AB/LocoED、safety flags）。
  - `python .../repro/task3_design_vs_judgment.py <ev>` -> `task3_run.exit` rc=0，`task3_design_vs_judgment.json`。设计/实现/多集判决器位置与差异，own BC 5% 边界 pass、pair-worse/missing-worse 拦截、nonpositive/missing/safety 输出、absolute gate 边界 exact pass/over fail/unapproved met=null、R peak=0 `ZeroDivisionError`、coverage empty n_both=0 & unequal_tail=1、classify no-gate `classification=null`、coverage unavailable 仍 `joint_positive_cue_draft`、floating 5% boundary path 敏感均已记录。
  - `python .../repro/build_input_manifest.py` -> rc=0，`input_manifest.json`（40 文件 raw/LF sha256；含 design、accepted holdout、recompute snippet、failure item、D4 全归档、D4 probe、相关源码/测试与 H1 配置/权重）。
  - `python .../repro/freeze_scope_check.py` -> rc=0，`freeze_scope_check.json`（all_match true）。
  - `wsl.exe -e bash .../repro/final_checks.sh` -> `final_manifest_check.log`（pinned manifest 55d80d9b…5252 OK、`MANIFEST_FINAL_OK`、WSL active NONE）`check_all_final.log`/`check_all_final.exit`（rc=0，`[GATE OK]`）；`commands.json`、`git_final_state.json`、`evidence_sha256.txt` 见同目录。
- **输入摘要**：`input_manifest.json` 逐文件 raw 与 LF sha；典型：design draft `a3680dbb…d413`，recompute snippet sha 见 `task1_fit_interpretation.json`，`dual_rate_e4.py` raw `20f42cd5…3ef`/LF `2fdefad3…4e685`（与 freeze_scope 一致），`judge_window_multiset.py` `b0046355…f1402`，D4 rule events `cb2b18a2…933f`、learned events `92871a29…10c8c`，H1 checkpoint `93cf31c2…91ee`。无法判断事项见各 JSON `limitations`/`evidence_boundary` 与 RESULT 回执；文档仅追加 RESULT/PROCESS/LOG，停止。

## 2026-12-22 · 动作重放和判读边界独立验收

**验收通过，以下述勘误为准。** D4 未训练快网络可逐事件重放。抬升与牵引并非一一对应；草案分类不能作为正式判决。协调器 `scripts/local/dual_rate_pair.py:1107,1126,1161` 在仅拟合和仅 BC 评估停点均早于更新后分类返回。四文件冻结范围不变。正式判读前须明确覆盖和边界口径，不能靠换阈值、四舍五入或选择性删点得到正结果。未启动新实验、评估或正式审查。

**证据**：以下目录相对 `outputs/logs/review/`。`dual_rate_bc_interpretation_20261222_033218/` 交付 34/34，清单 SHA-256 `fa705f2a9c188c6575fd3d46521a894ad672895d3bd542a1e01d3d61f6f4bba3`，输入原始字节 40/40 匹配。`dual_rate_bc_interpretation_independent_20261222/` 独立清单 11/11，SHA-256 `4cd9399fb888e9d389da38202c0520101649465e916908b7e9491d53ad3a9a99`。`ckb-dev` / `b0a04b6`，四文件与上轮冻结清单一致，暂存空。

**来源勘误**：`chase_dual_rate_d4_d5_20261220/` 中没有单独保存快网络权重，但有 H1 慢策略检查点和种子。`scripts/probes/chase_dual_rate_d4_probe.py:720,732,799` 顺序为加载慢策略、构造快网络、环境 reset。`mappo_agent.py:1140–1145` 完整加载恢复 Torch 随机状态，`fast_chase_agent.py:168–183` 快网络初始化使用当时全局状态，动作采样另用私有流。因此不能用裸种子初始化差异归因于 reset。

- `archive.json`：本机 CPU，Torch 2.5.1+cu121，读取 `93cf31c2…91ee` 的 H1 检查点，加载后的 Torch 状态逐字节等于检查点保存值。按 D4 摘要算法，裸种子 `20261220` 得 `ad490d91…b5dd`，完整加载后得 `35010db1059258c8d19b5352877ddb6b5dce6cbdfde7e6e728befdf409dfa727`，与 D4 一致。依原始步及中尾列顺序逐行喂归档观测，私有种子 `20261220`，随机采样，6000 行的开关、速度请求、归一化目标、采样隐变量、对数概率全部逐字节相同。规则臂按控制时点明细重建 6000 行，开关与速度请求逐字节相同。无需环境重置或步进。该结论限这次回放，不能据此断言任意有限输出均来自网络。
- `counts.json`：按臂和列独立复核共 224 个计数与比率，回查 260 条示例记录（类别间可重复）。每臂 3000 原始步、两跟随列，抬升指解码下界超过协调下界 1e-9 m/s，有牵引指任一车辆牵引力大于零。每行分母 3000 事件。

| 供给与列 | 开启未抬升 | 抬升总数 | 抬升无牵引 | 未抬升有牵引 | 牵引请求未出力 / 牵引请求 |
|---|---:|---:|---:|---:|---:|
| 规则·中 | 0 | 1314 | 765 | 151 | 332 / 1032 |
| 规则·尾 | 0 | 1841 | 768 | 162 | 287 / 1522 |
| 未训练网络·中 | 114 | 2112 | 1527 | 63 | 286 / 934 |
| 未训练网络·尾 | 174 | 1985 | 1194 | 87 | 232 / 1110 |

**时点与安全信号**：前列更新后、本列更新前取得快观测和请求；本列步进后补记动作修正、实际出力，不能把整条记录都当作决策输入。`train_env.py:688–710,774–785` 中 `actions_modified` 比较安全投影前后的带符号指令；空气制动新源否决另记。规则尾列 183 次否决均没有该修正标记。两臂合计 1137 次环境牵引请求未出力均伴随该修正标记，未见无牵引请求却有牵引力。上述为同一步共现，不能归因于单个通道。单种子短窗仅供核对动作来源与链路，不判安全、学习或系统优劣。

**拟合判读**：两份合成自身留出逐列与原件一致。独立内存例重现 2802 个开启标签、预测全关仍过损失草案；留出无开启时单项可过而综合拒绝；训练无开启但留出有开启的虚构结果可通过综合函数；方差为零时 MSE 2.27e-13 可过，8.88e-12 不过。代码通过不推出优于常数或实际接管。无留出端点仍是未验证。F 单臂失败保留现场，不套用要求双臂回执的复算。

**正式判读前的实证缺口**（`judgment.json`、`pairs.json`，均为合成报告，阈值仅为测试输入）：

1. **无共同覆盖仍能报联合正向草案。** 每点 60 步、两列各自有效 30 步。对照两臂有效时段一致；反例 F 仅后半有效、R 仅前半有效。十份单臂报告和标记经原核验器通过，五个时点的两对列车共同有效步全为零。覆盖结果顶层可读、逐对共同误差不可用，分类仍与对照同为 `joint_positive_cue_draft`。本例只变测试轨迹生成时的缺失位置，没有替换覆盖或分类函数。原交付全缺一臂的简例会被 `dual_rate_e4.py:3709` 拒绝，不能单独说明此事。
2. **5% 边界**：直接计算 `(95−100)/100` 不满足严格超过 5%。从轨迹汇总得到 94.99999999999999 和 99.99999999999999，比例为 −0.05000000000000001。两个名义边界点因此被计入，使可区分点数从按名义值的 1 变为 3，得到联合正向草案。应保留原值和算式，事前决定判读口径。绝对门未定时另一例主分类为空、配对正向为假，不算正式过门。
3. **安全拒绝不能按普通缺测处理。** R 峰值为 0 或 1501 kN 时，原核验 `dual_rate_e4.py:3770–3771` 先拒绝，单独重读分类时 `:3854–3858` 将异常转成缺测，结果是 `missing_measurement`。零分母异常仅在直接给绝对门辅助函数传入零峰值时复现。实际核对以原始结果和首次拒绝原因优先。完整十点配对另证：整体改善但末点单对 MAE 或缺失恶化时，F 对自身不通过，仍可能只胜 R。

**复现**：项目目录下 WSL `/home/chano/miniconda3/envs/traffic_rl/bin/python -B` 加独立目录 `archive.txt`、`isolated.txt`、`isolated.txt pairs`，Windows `D:\Anaconda\python.exe -X utf8` 加 `counts.txt`。隔离树 `dd982d86…` 为临时夹具。首次主工作区试建合成夹具因旧版本戳被拒，首次调整已核验夹具被防覆写检查拒绝；终版各例独立生成。计数片段首版漏写否决字段别名已修正。首组单对恶化例同时缺 R 末点，单对结论以 `pairs.json` 完整十点复核为准。最终四份输出均齐，复验时须另存新目录。

**下一步**：按 [RESULT](RESULT.md) 仅核实开窗缺项与历史审查资格。D1–D7 未获批；多种子证据用于稳定性，不能倒置成首次仅拟合的既有实测前提。独立方法审查与 §0.8.2 要求保留。接手保护指纹 555 项一致，更新后仅计划页变化。开工与收尾在 WSL 仓库根核对：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_interpretation_independent_20261222/protected_docs.sha256
  echo "79aa4bf20f8abe2ebf425b707da064a48b7b633aff7a4b5f58d256d1ea2123c7  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-22 · 首次拟合开窗条件、独立方法审查资格与分阶段缺口（交回证据）

- **范围与交付**：`ckb-dev` / HEAD `b0a04b6` / 暂存 0；只读，无源码/测试/配置/阈值改动，无批准/标签/工具创建，无仿真/拟合/评估/训练/任务/云，无暂存/提交/推送。证据目录 `outputs/logs/review/dual_rate_bc_readiness_20261222_040938/`：`input_manifest.json`（58项 raw/LF sha256）、`inventory_metrics.json`、`task1_stage_readiness.json`、`task2_reviewer_qualification.json`、`task3_first_fit_one_page.json`、`freeze_scope_check.json`、`intake_check.log`、`windows_tasks_check.json`、`repro/`、`commands.json`、`git_final_state.json`、`final_manifest_check.log`、`check_all_final.log`、`evidence_sha256.txt`。
- **命令与退出码**：
  - `collect_readonly_metrics`：`D:\Anaconda\python.exe -X utf8 .../repro/collect_readonly_metrics.py` rc=0 -> `inventory_metrics.out/.err`、`inventory_metrics.json`；统计 paper-report findings/severity/evidence，ABC registry时间/tokens/cost，stage1/2 verdicts，contract hashes。
  - `D:\Anaconda\python.exe -X utf8 .../repro/build_input_manifest.py` rc=0 -> `input_manifest.json`（58 hashed, missing=[], `input_manifest.out/.err`）。
  - `D:\Anaconda\python.exe -X utf8 .../repro/freeze_scope_check.py` rc=0 -> `freeze_scope_check.json`（四文件LF全符、HEAD/分支匹配、staged=0；`freeze_scope_check.out/.err`）。
  - `wsl.exe -e bash .../repro/intake_check.sh` -> `intake_check.log/.exit` rc=0：固定 manifest `79aa4bf…23c7` OK、`MANIFEST_INTAKE_OK`、WSL active NONE、HEAD `b0a04b6`、`ckb-dev`、staged=0、四文件修改状态。
  - `Get-ScheduledTask` 快照 -> `windows_tasks_check.json`：仅旧 billing_guard_w8mul_20261127、w8mul_closer_primary/backup，全部 Disabled；无 dual_rate/handoff/reward 新任务。
  - `wsl.exe -e bash .../repro/final_checks.sh` -> `final_manifest_check.log`（pinned manifest `79aa4bf…23c7` OK、`MANIFEST_FINAL_OK`、WSL active NONE）、`check_all_final.log`/`check_all_final.exit` rc=0 `[GATE OK]`。
- **关键行号证据**：`PROJECT_PIPELINE.md:24,34-35,57,251-263`；`RESULT.md:15-21`；`AGENTS.md:41`；`EXECUTION_RULES.md:189,260`；`CROSS_AGENT_REVIEW.md:85-108,165-176`；`MULTIAGENT_PROGRESS_2026-12.md:6-97`；`CLAIM_EVIDENCE.md:712-751,753-807,809-850,852-906,908-994,996-1007`；`dual_rate_e4.py:198-297,336-456,2717-2906,2909-2931,2965-3026,3079-3099,3917-3967,3996-4250`；`dual_rate_pair.py:1030-1161`；`fast_chase_spec.py:383-505`；`LOG.md:790-797,1659-1687`。无法判断/未覆盖：真实双频拟合/评估/更新未发生；C11–C13/ADR-108校准无执行记录；仅拟合适用§0.8.2/D7范围、D1–D7与预算待裁决；原报告缺失与ABC非校准集已在 `task2` 说明；停止。

## 2026-12-22 · 首次拟合条件独立验收

**通过的是缺项核查，尚不具备开跑条件。** `outputs/logs/review/dual_rate_bc_readiness_20261222_040938/` 交付 31/31 齐全，清单 SHA-256 `d3892f5d623c4ace566f2e4595017273ef6c62a8e89d2c35ed4f3d12436fd9f5`。58 个输入中 55 个当前字节相同，三份交替记录按追加前长度还原末尾换行后，原始及 LF 摘要均匹配。独立目录 `outputs/logs/review/dual_rate_bc_readiness_independent_20261222/`，清单 SHA-256 `f49f0333e66fa3c3f5e346092cf5c53923398d83200bed34227f653b7cfa8ca2`。仓库根用 `D:\Anaconda\python.exe -B -X utf8` 执行该目录 `recount.txt`，退出 0，接手时输出存 `recount.json`。这是改计划和交接单之前的快照，后续版本不能当原输入重验。

**版本和阶段勘误**：

- 分支 `ckb-dev`，HEAD `b0a04b6`，暂存空。较上次冻结状态仅多四个预期修改，LF 摘要逐项一致。主工作区还有旧戳和历史修改。用 `git show` 复核基点的 `src/trainer/reward_pilot.py` 和 `src/trainer/specs/fleet_spec.py`，两文件与工作区整文件均不同。基点配置 `formation_ed_ab_3train_1plus108_w7edab20.yaml:156–167` 为每臂 1 集、6000 轮、31500 步上限，基点 `fleet_spec.py:125,527` 默认学习率 0.005 并传给快拟合。建议 D2 沿用一次固定配方，草案损失通过仍须分列核实开关与解码抬升；有正例却全关先停，不重拟。以上是代码和建议，不是实跑或批准。
- **更正 PROCESS 的“Stage3 更新门前才读取”。** 候选 `scripts/local/dual_rate_pair.ps1:140–145` 先查 `full` 判据文件存在；`dual_rate_pair.py:981,1044–1048` 锁前、锁后预检都调用 `dual_rate_e4.py:441–446`，`full` 已校验批准内容、绝对门四字段及取值。`:1130–1138`（调度脚本）在更新前再查，训练子入口 `dual_rate_e4.py:2266` 也复核。仅 `fit` 和 `bc_eval` 的启动不以 PPO 判据为前提；不能等完整运行看到 BC 结果才填判据。
- **后续更新没有现成交接入口。** `dual_rate_e4.py:412–429,468,1176,1193` 和调度脚本 `:1083–1091` 限制源为仅拟合、目标为仅评估，原启动锚锁定范围。另批更新本身不能把这两个标签变成 `full`。整程通过且决定推进更新时，须先解决如何验证并复用同一对权重、原评估及累计用时。不得重拟、修改旧锚或提前给完整权限；此项不阻断拟合准备。
- **整程与判读**：基点 `reward_pilot.py:527,558–569` 采集上限 45000 步，双频先查 `route_complete` 与安全，失败可先报 `Fixed-60 safety/completion stop`；候选 `dual_rate_e4.py:3742–3747,3770–3771` 另核 `completed` 是否符合 31500 步定义及安全证据。两种失败保留原始报告、轨迹和首次异常。建议在看闭环结果前锁比较方案，逐对检查共同有效步；无交集不作优势解释，5% 临界保留全精度及边界敏感性。正式口径仍待定。

**启动规则与方法审查**：§0.8.2 和根契约要求训练/评估逐项留痕。建议仅拟合也先逐问核对；对不更新阶段的快评、塌缩保护、D7 适用性明确记录依据和裁决，不默认免除。D4 短窗每臂 3000 步，只验活性；旧路径关闭复现不能替代新机制冻结评估。G3 是否满足仍待确认。ADR-102 第六问曾对本地记不适用，但 ADR-117/119/120/121 有本地独立收尾任务和回读实证。当前 `dual_rate_pair.ps1:226–236` 注册的是运行任务，`dual_rate_pair.py:953–960` 写的是总控心跳；两者均不能证明本次独立收尾在位。接手时无相关 WSL 运行进程，Windows 只见旧禁用任务。未落实适用要求、实际提交、新标签权限和累计时限前不启动。

**三角色复算**：r4/r5 各 39 条线索，严重度分别 3/18/18、2/20/17，不等于已知真发现。ABC 两阶段是相同四行，各 2 MATCH、2 UNTRACEABLE，后者占 50%；第二阶段 `coverage=4/4` 不能替代逐行判决。本次另按 `adjudicated_numbers.csv` 读回四项来源摘要及原始值均合，不追授历史角色命中。`CLAIM_EVIDENCE.md:1007` 对 A1–A5 为三确认、一部分确认、一误报，明确误报占 1/5。注册表两次核数与一次对抗的会话跨度合计分别 140.520、66.332 秒，输出分别 11757、5443 tokens，成本字段均 0，不能推出人工用时或预算达标。指定校准集的可见真值、召回和事前上限证据不足，结论是**未证实通过**，不能据此断言历史上从未运行。`.opencode/agents/` 仅有三个既有角色。正式训练前先过 §10.5，再建独立方法审查角色并审无结果设计。

**交接**：基点 `reward_pilot.py:103–105` 双频配置选择连续 AB 请求和快供给，ADR-122 最小定义写离散 AB 请求。按 [RESULT](RESULT.md) 查实际动作语义和两种正式对照能否公平比较，另做校准可行性设计。未变更判据或批准范围。接手保护清单 555 项，更新后仅计划变化。开工和交回在 WSL 仓库根核验：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_bc_readiness_independent_20261222/protected_docs.sha256
  echo "dd426c4273d6d67dfe506e0010bc4b2bdc186d945d31db2f8c2b8881a8167db8  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-22 · 双频方法与正式对照公平性核查（交回证据）

- **范围与交付**：`ckb-dev` / HEAD `b0a04b6` / 暂存 0；只读，未改源码/测试/配置/判据/计划/既有归档，未建文档/编号/审批/标签，未跑多Agent/外部服务/实验/任务/云，无 git 写操作。证据目录 `outputs/logs/review/dual_rate_comparability_20261222_104544/`：`task1_standard_mappo_vs_dual.json`、`task2_mpc_interface.json`、`task3_calibration_prescoring.json`、`calibration_source_check.json`、`input_manifest.json`（69项 raw/LF sha256）、`freeze_scope_check.json`、`intake_check.log`、`windows_tasks_check.json`、`repro/`、`commands.json`、`git_final_state.json`、`final_manifest_check.log`、`check_all_final.log`、`evidence_sha256.txt`。
- **命令与退出码**：
  - `D:\Anaconda\python.exe -X utf8 .../repro/build_evidence.py` rc=0 -> `calibration_source_check.json`、`input_manifest.json`（69 hashed, missing=[]）、`build_evidence.out/.err`；C12 computed mean/sd/gain、C13 p0-p4、C11 metadata False/True、ADR108 run.log lines/hashes。
  - `wsl.exe -e bash .../repro/intake_check.sh` rc=0 -> `intake_check.log/.exit`：pinned manifest `dd426c42…7db8` OK、`MANIFEST_INTAKE_OK`、WSL active NONE、HEAD `b0a04b6`、`ckb-dev`、staged=0。
  - `D:\Anaconda\python.exe -X utf8 .../repro/freeze_scope_check.py` rc=0 -> `freeze_scope_check.json`（四文件LF全符、HEAD/分支匹配、staged=0）。
  - `Get-ScheduledTask` 快照 -> `windows_tasks_check.json`：仅旧 billing_guard_w8mul_20261127、w8mul_closer_primary/backup，全部 Disabled；无新 dual_rate/handoff/reward 任务。
  - `wsl.exe -e bash .../repro/final_checks.sh` -> `final_manifest_check.log`（pinned `dd426c42…7db8` OK、`MANIFEST_FINAL_OK`、WSL active NONE）、`check_all_final.log`/`.exit` rc=0 `[GATE OK]`。
- **关键行号证据**：`DECISIONS.md:2930-2942,3030-3044`；`RESEARCH_POSITIONING.md:1,64-65,351-365`；`PROJECT_PIPELINE.md:22-24,32-35,57,63,145-154`；`RESULT.md:11-21`；`e1_proposed_config_F/R.yaml:7,63-66`；`reward_pilot.py:96-115,188-214`；`mappo_agent.py:23-52,144-265,325-355,398-412,493-534,556-571,604-641,749-840,930-959`；`fast_chase_agent.py:1-14,35-45,52-96,124-207,241-322,332-418,458-577,623-649`；`dual_rate.py:26-97,169-257,501-550`；`dual_rate_e4.py:653-659`；`train_env.py:430-457,640-789,815-825`；`train_fleet_env.py:1125-1148,1932-1976,2047-2052,2084-2143,2145-2606`；`multi_loco_controller.py:277-281,1082-1191,1344-1371,1555-1611`；`safety_layer.py:216-375`；`braking.py:314-335`；`evaluate_decompose.py:52-73,522-525,603-613,1039-1067`；`train_runner.py:366-380`；`CROSS_AGENT_REVIEW.md:165-176`；`CLAIM_EVIDENCE.md:773-807,852-906`；`common.py:38-49`；`verify_numbers.py:111-123`。无法判断/未覆盖：定义冲突待owner裁决；校准未运行/无有效盲分母；真实基线实现/评估/训练/云/任务均未发生；停止。

## 2026-12-22 · 对照材料交接与双频分工

按 owner 分工，正式对照由队友实现。验收方已将 `outputs/logs/review/dual_rate_comparability_20261222_104544/` 的两份接口分析逐字节复制到 `docs/reports/team/xmc/A1_A2_20261222/`，原件保留。队友从[任务单](../reports/team_A_experiments.md#交付清单)接收，DeepSeek 只接 [RESULT](RESULT.md) 顶部双频主线，不能修改队友包。当前是本地文件交接，尚未提交或推送。

- 原清单 SHA-256 `1c5cf249baa003bf6200babba16274843db677e299a1f134878eb6e0e17fc152`，26 项校验一致。接手前 69 个输入中 66 项原始字节相符，三份交替记录按追加前长度还原末尾换行后相符。两份副本与原始哈希一致。输入清单记录的是工作区摘要：`reward_pilot.py`、`fleet_spec.py`、`train_fleet_env.py`、`multi_loco_controller.py` 均与 `git show b0a04b6:…` 的 LF 摘要不同。两表作为设计参考，非已冻结实现或真实运行证明。
- 盲校准结论保留为“现有材料不能直接计分”。§10.5 排除角色不可见证据，不能把不可见项直接计为漏报。回执算例有误：若总数 5、排除 2，条件分母是 3，命中 2 即 2/3，与交付 JSON 一致；2/4、3/4 对应排除 1。此勘误不指定新阈值或授予资格。未跑校准、未建包或角色，费用和人工上限仍未定。
- 接手时原指纹 555 项通过。变更仅计划、队友任务单及两份新增资料，新指纹 557 项。开工和收尾在 WSL 仓库根执行：

```bash
(
  set -eo pipefail
  manifest=traffic_rl_project/outputs/logs/review/dual_rate_comparability_independent_20261222/protected_docs.sha256
  echo "e10cdc5563e8f7eeef2f6316d8eaee703eec8ac74580aabde8cce405970b8cd5  $manifest" | sha256sum -c -
  find AGENTS.md traffic_rl_project/README.md traffic_rl_project/docs -type f \
    ! -path '*/__pycache__/*' ! -path 'traffic_rl_project/docs/logs/RESULT.md' \
    ! -path 'traffic_rl_project/docs/logs/PROCESS.md' ! -path 'traffic_rl_project/docs/logs/LOG.md' \
    -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | diff -u "$manifest" -
)
```

## 2026-12-22 · 首次双频拟合资源记录与已评估权重进入更新（交回证据）

- **范围与交付**：`ckb-dev` / HEAD `b0a04b6` / 暂存 0；只读，未改源码/测试/配置/判据/计划/队友文件/既有归档，未建项目工具/审批/标签/任务，未跑仿真/拟合/评估/训练/多Agent/外部服务/云，无 git 写操作。证据目录 `outputs/logs/review/dual_rate_fit_reuse_20261222_112701/`：`task1_fit_resource_timing.json`、`task2_weight_eval_reuse.json`、`archive_timing.json`、`input_manifest.json`、`freeze_scope_check.json`、`windows_tasks_check.json`、`commands.json`、`git_final_state.json`、`final_manifest_check.log`、`check_all_final.log`、`evidence_sha256.txt`、`repro/`。
- **关键核对**：任务1 用 H0/H1 原始 `run.log` 行1/9/10/11/12/15 示范：采集 338/337s（timestamp差 337.683/336.993s）、慢拟合 4241.212/4241.097s、checkpoint 4241.612/4241.580s；两臂 `exit_code.txt`/`verification.json`=0，但 `supervisor_heartbeat.json` 仅 H0 exit_code、`heartbeat.elapsed_s` 7307.0/7928.6 是 14:21 续跑段而非首次锚点累计（run.log 首末 22658.281/23279.870s）；H0/H1 并发、slow-only、无 fast、无内存字段（`archive_timing.json`）。任务2 核对现有入口：fit 产物 14 件、handoff 仅 bc_eval 且不复制 eval、同 tag full 审批下 update 用 `bc_warmstart.pt --resume-weights-only` 不重拟/重用 marker，split fit-only→handoff bc_eval 后在 update 授权入口被拒且无新 tag 导入；bc_eval 无逐臂计时/内存凭证。
- **命令与结果**：
  - `D:\Anaconda\python.exe -X utf8 .../repro/build_evidence.py` rc=0 → `archive_timing.json`、`input_manifest.json`；显示 reward_pilot/train_runner/fleet_spec/parallel_rollout/run_training 工作区字节与 b0a04b6 Git 不同（已按 Git 行号）。
  - `wsl.exe -e bash .../repro/intake_check.sh` 开工初检按 `e10cdc…0b8cd5` 固定清单通过（`MANIFEST_INTAKE_OK`）；收尾重跑因 11:37:41 外部修改 docs（PROJECT_PIPELINE/CLAIM_LEDGER/README 及 docs/reports 移动）出现 diff（保留 `intake_check.log`，exit=1）；未改受保护文件。
  - `freeze_scope_check.py` rc=0 `all_match=true`；Windows scheduled task 快照仅 billing_guard_w8mul_20261127、w8mul_closer_primary/backup 全 Disabled；`wsl final_checks.sh`、`run_gate.sh` rc=0（`[GATE OK]`）；`final_git_state.py`、`build_evidence_hash.py`、`sha256sum -c evidence_sha256.txt` 见最终日志/标准输出。保护清单差异与真实无运行/内存缺项均保留，不重建清单；停止。
