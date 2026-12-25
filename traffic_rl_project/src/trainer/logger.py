"""YOLO 式训练日志系统（TrainingLogger）。

对标 Ultralytics (YOLO) 的训练日志体验，供统一训练框架 TrainRunner 驱动：

- 终端实时进度表（tqdm）：每集一行刷新 ep / reward / peakCoupler / viol / loss / 耗时
- TensorBoard scalars：每集 reward/peakCoupler/viol/loss/KL 曲线，跨 seed 可合并对比
- 每集 CSV append：不等 log_interval，逐集落盘（对标 YOLO 的 results.csv）
- last.pt：每集快照中间权重（对标 YOLO 的 weights/last.pt），异于 best.pt

设计原则：
1. 零强依赖——tensorboard/tqdm 缺任一都降级为"终端 print + CSV"，训练绝不因日志崩。
2. 不改数据口——指标数据全由 TrainRunner 传入，本模块只负责"展示 + 落盘"。
3. 逐集高频调用是它的本职，不要在外部做"每 N 集才调"。
"""
import os
import csv
import json
import logging
from pathlib import Path

import numpy as np

logger = logging.getLogger('TrainingLogger')

# 奖励分量固定列序（与 TrainFleetEnv._calculate_reward 的 reward_term 键一致；
# 固定列序而非动态表头，保证续训 append 与跨 run 合并可比）。
# 【2026-11-21 §19.70】新增 `gap_spread`（干预面③ 第二段）——
# ⚠️ **为什么必须在这里加**：ADR-086 承诺"两段同窗失败时靠训练期分量落盘判断
#   是哪一段在起作用"，而该落盘的列就是由本元组决定的 ⇒ 漏加 ⇒ **承诺落空**
#   （实测已发生：第 12 投首次运行的 CSV 里 `gap_eff_sum` 有 70 万量级、
#   却没有 `gap_spread` 列 ⇒ 第二段的贡献完全不可见）。
# ⚠️ 兼容性：读取端一律按**列名**索引（`csv.DictReader`）⇒ 加列不影响旧解析；
#   续训时旧行缺该列 ⇒ DictReader 给 None ⇒ 读取方需用 `.get(col, 0)` 兜底。
TERM_KEYS = ('speed_band', 'rel_anchor', 'speed_over', 'gap_eff', 'gap_danger',
             'gap_spread',
             'coupler_peak', 'coupler_over', 'ab_cost', 'ed_cost',
             # ⚠️【2026-11-21】补齐两个**一直缺列**的分量（守卫
             #   `test_every_env_reward_term_is_in_terms_csv_columns` 查出）：
             #   `notch_smooth`（切换幅度罚）——第 9 投配置里 `notch_smooth_w: 5.0`
             #   **是开的** ⇒ 训练期有实际贡献却**从未落盘** ⇒ 分量分析时
             #   "各分量之和"与 `total_sum` 有缺口（实测比值 0.993–1.010，非 1）。
             #   `pressure_gradient`（制动缸压梯度罚）——默认 0（恒零），但一旦有
             #   配置打开就同样会"算得出、看不见" ⇒ 一并补上。
             'notch_smooth', 'pressure_gradient', 'speed_under')
REWARD_NORM_GROUPS = {
    'gap': ('gap_eff', 'gap_danger', 'gap_spread'),
    'coupler': ('coupler_peak', 'coupler_over'),
    'speed': ('speed_band', 'rel_anchor', 'speed_over', 'speed_under'),
    'cost': ('ab_cost', 'ed_cost', 'notch_smooth', 'pressure_gradient'),
}
FAST_POLICY_COLUMNS = (
    'fast_rollout_decisions', 'fast_expected_decisions',
    'fast_valid_decision_fraction', 'fast_learned_decisions',
    'fast_rule_decisions', 'fast_switch_rate_rollout',
    'fast_noise_std_mean', 'fast_noise_std_std',
    'fast_log_std_mean', 'fast_log_std_std',
    'fast_sample_entropy_mean', 'fast_sample_entropy_std',
    'fast_update_entropy', 'fast_approx_kl', 'fast_approx_kl_mean',
    'fast_optimizer_steps', 'fast_update_applied', 'fast_training_step',
    'fast_policy_loss', 'fast_value_loss', 'fast_total_loss',
    'fast_true_objective', 'fast_grad_norm',
    'fast_value_norm_mean', 'fast_value_norm_std',
    'fast_switch_rate_update', 'fast_active_fraction',
)


def _reward_norm_columns():
    cols = ['episode', 'n_steps', 'distance_m', 'distance_km']
    for key in REWARD_NORM_GROUPS:
        cols += [f'{key}_terms_sum', f'{key}_terms_per_step',
                 f'{key}_terms_per_km']
    cols += ['other_terms_sum', 'other_terms_per_step', 'other_terms_per_km',
             'total_sum', 'total_per_step', 'total_per_km']
    for k in TERM_KEYS:
        cols += [f'{k}_sum', f'{k}_per_step', f'{k}_per_km']
    return cols


class TrainingLogger:
    def __init__(
        self,
        log_dir: str,          # 结果目录（CSV dst）
        figures_dir: str,       # 图目录（未用，保留接口）
        checkpoint_dir: str,    # last.pt 落点
        tag: str,               # 实验代号（csv/tb 命名的 tag，与 history_tag 一致）
        seed: int = 0,
        total_episodes: int = 200,
        ckpt_meta=None,         # 传给 last.pt 的权威 metadata（dict 或 callable()->dict）
        save_fn=None,           # callable(path, metadata) —— 由外部绑定 agents.save
        tb: bool = True,        # 尝试启动 TensorBoard
        initial: int = 0,       # 续训：tqdm 起始进度（已训集数）
        resume: bool = False,   # 续训：不截断既有 CSV（保留旧行）
        fast_policy_log: bool = False,     # 快策略逐集观测（dual-rate F）
        reward_norm_log: bool = False,     # 奖励项逐集 norm（总量/步/里程）
        limit_violation_log: bool = False, # 训练越线事件 JSONL
    ):
        self.log_dir = Path(log_dir)
        self.checkpoint_dir = Path(checkpoint_dir)
        self.tag = tag
        self.seed = seed
        self.total = total_episodes
        self.ckpt_meta = ckpt_meta
        self.save_fn = save_fn
        self.initial = int(initial)
        self.resume = bool(resume)
        self._csv_path = (self.log_dir / f"train_history_{tag}.csv").as_posix()
        # 【2026-09-30 X2】优化器诊断单独落盘（value_loss / entropy / KL / value_norm），
        # 使"训练后期 value 发散"可证伪。**独立文件**而非给 train_history 加列：
        # 后者会让既有 CSV（旧 8 列 schema）与续训 append 的行列数不一致。
        self._loss_csv_path = (self.log_dir / f"train_loss_{tag}.csv").as_posix()
        # 【2026-11-10 判据③通道】奖励分量逐集落盘（独立文件，理由同上：既有 CSV 列数冻结）。
        # 旧实现只在训练结束时把分量的全程累计打印一次日志 → 无法按 20 集窗口评估
        # "车钩峰值项占比降而 rel_anchor/gap_eff 不塌陷"（判据③），也无法事后复算。
        self._terms_csv_path = (self.log_dir / f"train_reward_terms_{tag}.csv").as_posix()
        # 【ADR-083 / 诊断 §19.44】逐列车钩力量通道（**独立文件**，理由同上：既有 CSV
        # 列数冻结）。落每列的 peak(kN) 与超限步数，使"训练期逐列量能否与评估态
        # 同向"这一候选前提②可在下一次重训窗口内直接判定（否则只能事后猜）。
        # ⚠️ 只写文件，不影响控制/学习路径（零物理改动）。
        self._col_csv_path = (self.log_dir / f"train_col_coupler_{tag}.csv").as_posix()
        self.fast_policy_log = bool(fast_policy_log)
        self.reward_norm_log = bool(reward_norm_log)
        self.limit_violation_log = bool(limit_violation_log)
        self._fast_csv_path = (self.log_dir / f"train_fast_policy_{tag}.csv").as_posix()
        self._norm_csv_path = (self.log_dir / f"train_reward_terms_norm_{tag}.csv").as_posix()
        self._limit_jsonl_path = (self.log_dir / f"train_limit_violations_{tag}.jsonl").as_posix()
        self._num_trains = 0   # 由首行落盘时确定（续训时沿用既有列数）

        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._init_csv()
        self._init_loss_csv()
        self._init_terms_csv()
        self._init_col_csv()
        self._init_observation_csvs()

        # ---- tqdm 实时进度表（YOLO 风格的滚动行） ----
        self._tqdm = None
        self._use_tqdm = False
        try:
            from tqdm import tqdm
            if save_fn is not None and tb:  # 正常完整模式才开进度条
                self._tqdm = tqdm(total=total_episodes, initial=self.initial,
                                  desc=f"[RL·{tag}]", unit='ep', dynamic_ncols=True)
                self._use_tqdm = True
        except Exception as e:
            logger.info(f"[log] 终端进度条不可用（降级 print）：{e}")

        # ---- TensorBoard scalars ----
        self._writer = None
        if tb:
            try:
                from torch.utils.tensorboard import SummaryWriter
                tb_dir = self.log_dir.parent / 'tensorboard'
                self._writer = SummaryWriter(log_dir=tb_dir.as_posix())
                logger.info(f"[log] TensorBoard logs → {tb_dir}；查看：tensorboard --logdir={tb_dir.parent}")
            except Exception as e:
                logger.info(f"[log] TensorBoard 不可用（降级，训练继续）：{e}")
                self._writer = None

    # ------------------------------------------------------------------ #
    def _init_csv(self):
        # 续训时保留旧行（append）；首次训练全量覆写，避免残留旧数据。
        if not self.resume or not Path(self._csv_path).exists():
            Path(self._csv_path).parent.mkdir(parents=True, exist_ok=True)
            with open(self._csv_path, 'w', newline='', encoding='utf-8') as f:
                w = csv.writer(f)
                w.writerow(['episode', 'reward', 'peak_coupler_kN', 'violations',
                            'total_loss_k', 'time_s', 'gap_err_mean', 'gap_min_m',
                            'overspeed_car_steps', 'speed_mean_kmh',
                            'route_end_traj_hits'])

    def _init_loss_csv(self):
        """优化器诊断 CSV（X2）。续训保留旧行；首次训练覆写。"""
        if not self.resume or not Path(self._loss_csv_path).exists():
            with open(self._loss_csv_path, 'w', newline='', encoding='utf-8') as f:
                csv.writer(f).writerow([
                    'episode', 'value_loss', 'policy_loss', 'entropy', 'approx_kl',
                    'grad_norm', 'value_norm_mean', 'value_norm_std', 'total_loss'])

    def _init_terms_csv(self):
        """奖励分量 CSV（2026-11-10）。续训保留旧行；首次训练覆写。

        ⚠️【2026-11-21】**续训时的列兼容**：本文件曾多次增列（ADR-085 加 `gap_spread`、
        本次加 `notch_smooth` / `pressure_gradient`）。若续训时沿用旧表头（9 个分量），
        而写行时按新 `TERM_KEYS`（11 个分量）拼 ⇒ **旧行的 `total_sum` 会被错位读成
        某个分量**（按列名读的解析器也会取到错的值）⇒ 续训前后的 CSV 不可混读。
        ⇒ 修法：**沿用旧表头并按旧表头的列名组装行**（新分量在旧表头里没有 ⇒ 不写）
        ⇒ 旧行与新行都能按各自表头正确解析；代价是**续训期间新分量不落盘**
        （首次训练才是完整列集）。
        """
        self._terms_cols = None
        if self.resume and Path(self._terms_csv_path).exists():
            try:
                with open(self._terms_csv_path, 'r', encoding='utf-8-sig') as f:
                    head = next(csv.reader(f), None)
                if head:
                    self._terms_cols = [h.strip() for h in head]
            except Exception:
                self._terms_cols = None
        if not self.resume or not Path(self._terms_csv_path).exists():
            with open(self._terms_csv_path, 'w', newline='', encoding='utf-8') as f:
                csv.writer(f).writerow(['episode', 'n_steps']
                                       + [f'{k}_sum' for k in TERM_KEYS]
                                       + ['total_sum'])
            self._terms_cols = (['episode', 'n_steps']
                                + [f'{k}_sum' for k in TERM_KEYS]
                                + ['total_sum'])
        if not self.resume or not Path(self._terms_csv_path).exists():
            with open(self._terms_csv_path, 'w', newline='', encoding='utf-8') as f:
                csv.writer(f).writerow(['episode', 'n_steps']
                                       + [f'{k}_sum' for k in TERM_KEYS]
                                       + ['total_sum'])

    def _init_col_csv(self):
        """逐列车钩力量 CSV（ADR-083 / §19.44）。续训保留旧行；首次训练覆写。

        列数 = 1(episode) + 1(n_steps) + 2×n_cols(peak_kN / viol_steps)。
        n_cols 由首行落盘时确定并写入表头；续训时若文件已存在，沿用其列数
        （避免续训前后表头不一致 ⇒ 解析失败）。
        """
        if self.resume and Path(self._col_csv_path).exists():
            try:
                with open(self._col_csv_path, 'r', encoding='utf-8') as f:
                    header = next(csv.reader(f))
                self._num_trains = max(
                    0, (len(header) - 2) // 2)
            except Exception:
                self._num_trains = 0
            return
        with open(self._col_csv_path, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerow(['episode', 'n_steps'])

    def _init_observation_csvs(self):
        """Observation patch files (2026-12-25).

        Independent files (legacy CSV column counts stay frozen).  Resume keeps
        existing headers/append semantics like the reward-terms channel.
        """
        self._fast_cols = None
        self._norm_cols = None
        if self.fast_policy_log:
            if self.resume and Path(self._fast_csv_path).exists():
                try:
                    with open(self._fast_csv_path, 'r', encoding='utf-8-sig') as f:
                        head = next(csv.reader(f), None)
                    if head:
                        self._fast_cols = [h.strip() for h in head]
                except Exception:
                    self._fast_cols = None
            if self._fast_cols is None:
                self._fast_cols = ['episode'] + list(FAST_POLICY_COLUMNS)
                with open(self._fast_csv_path, 'w', newline='', encoding='utf-8') as f:
                    csv.writer(f).writerow(self._fast_cols)
        if self.reward_norm_log:
            if self.resume and Path(self._norm_csv_path).exists():
                try:
                    with open(self._norm_csv_path, 'r', encoding='utf-8-sig') as f:
                        head = next(csv.reader(f), None)
                    if head:
                        self._norm_cols = [h.strip() for h in head]
                except Exception:
                    self._norm_cols = None
            if self._norm_cols is None:
                self._norm_cols = _reward_norm_columns()
                with open(self._norm_csv_path, 'w', newline='', encoding='utf-8') as f:
                    csv.writer(f).writerow(self._norm_cols)
        if self.limit_violation_log:
            if not (self.resume and Path(self._limit_jsonl_path).exists()):
                with open(self._limit_jsonl_path, 'w', encoding='utf-8'):
                    pass

    # ------------------------------------------------------------------ #
    def log_col_coupler(self, ep: int, col_peak_kN, col_viol_steps, steps: int) -> None:
        """逐集落盘**逐列**车钩力量（ADR-083 / §19.44，候选前提①的落盘通道）。

        `col_peak_kN[i]` = 第 i 列本集断面力峰值（kN）；`col_viol_steps[i]` = 第 i 列
        本集超限**步数**（口径与评估侧 `train_peak_coupler_kN` / `train_coupler_viol`
        对齐）。只写文件，不影响控制/学习路径（零物理改动、零额外仿真成本）。

        表头在首次落盘时按列数写入；后续集沿用（列数不应变）。
        """
        peaks = [float(x) for x in (col_peak_kN or [])]
        viols = [int(x) for x in (col_viol_steps or [])]
        n = min(len(peaks), len(viols))
        peaks, viols = peaks[:n], viols[:n]
        if n == 0:
            return
        if self._num_trains != n:
            # 列数变化（首集确定列数 / 理论上不应变）⇒ 重写表头后追加本行
            self._num_trains = n
            with open(self._col_csv_path, 'w', newline='', encoding='utf-8') as f:
                w = csv.writer(f)
                w.writerow(['episode', 'n_steps']
                           + [f'col{i}_peak_kN' for i in range(n)]
                           + [f'col{i}_viol_steps' for i in range(n)])
        with open(self._col_csv_path, 'a', newline='', encoding='utf-8') as f:
            row = [int(ep), int(steps)]
            row += [f"{p:.6g}" for p in peaks]
            row += [int(v) for v in viols]
            csv.writer(f).writerow(row)

    # ------------------------------------------------------------------ #
    def log_episode(self, ep: int, reward: float, peak_coupler_kN: float,
                    violations: int, total_loss: float = 0.0, elapsed: float = 0.0,
                    gap_err_mean: float = 0.0, gap_min_m: float = 0.0,
                    value_loss: float = 0.0, policy_loss: float = 0.0,
                    entropy: float = 0.0, approx_kl: float = 0.0,
                    grad_norm: float = 0.0, value_norm_mean: float = 0.0,
                    value_norm_std: float = 0.0,
                    overspeed_car_steps: int = 0, speed_mean_kmh: float = 0.0,
                    route_end_traj_hits: int = -1):
        """逐集调用：写 CSV 行 + 刷终端行 + 写 TB 标量。

        value_loss/policy_loss/entropy/approx_kl/grad_norm/value_norm_* 为【X2 2026-09-30】
        新增的优化器诊断量，单独写 `train_loss_{tag}.csv` + TB（见 `_loss_csv_path`）。
        overspeed_car_steps / speed_mean_kmh 为【2026-11-08】新增的两列（追加在 CSV 末尾）：
        超速车·步（任一车 > 线路限速即计 1，逐集累计）+ 领航列平均速度，用于判定
        "车钩力峰值下降是否以超速上升为代价"。
        route_end_traj_hits 为【2026-11-08 截断判据】：本集 n_env 条轨迹中"跑到剖面末端"
        （route_end_reached=True）的条数；== n_env 才算未被 max_steps 砍断，不足则该集
        **不计入改善统计**。-1 = 本次运行未记录（旧归档向后兼容）。
        """
        # CSV（每集一行，实时）
        # 【2026-11-08 修复】time_s = **本集墙钟耗时**（秒），由调用方传入 elapsed。
        # 旧实现写 `time.time()`（绝对时间戳 ≈1.79e9），按集估时长会被彻底误导：
        # 2026-11-08 的 200 集阶段门首集实测 44.9 min/集，CSV 却记成 1794149724.7。
        with open(self._csv_path, 'a', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow([int(ep), f"{float(reward):.2f}", f"{float(peak_coupler_kN):.1f}",
                        int(violations), f"{float(total_loss):.3f}", f"{float(elapsed):.1f}",
                        f"{float(gap_err_mean):.1f}", f"{float(gap_min_m):.1f}",
                        int(overspeed_car_steps), f"{float(speed_mean_kmh):.1f}",
                        int(route_end_traj_hits)])

        # 优化器诊断 CSV（X2：value 发散可证伪）
        with open(self._loss_csv_path, 'a', newline='', encoding='utf-8') as f:
            csv.writer(f).writerow([
                int(ep), f"{float(value_loss):.6g}", f"{float(policy_loss):.6g}",
                f"{float(entropy):.6g}", f"{float(approx_kl):.6g}",
                f"{float(grad_norm):.6g}", f"{float(value_norm_mean):.6g}",
                f"{float(value_norm_std):.6g}", f"{float(total_loss):.6g}"])

        # 终端（每集刷新）
        msg = (f"Ep {ep}/{self.total} | R {reward:+.0f} | "
               f"pkCpl {peak_coupler_kN:.0f}kN | viol {violations} | loss {total_loss:.3f} | "
               f"vloss {value_loss:.3f} | KL {approx_kl:.3f} | vstd {value_norm_std:.2f} | "
               f"gap_err {gap_err_mean:+.0f}m | gap_min {gap_min_m:.0f}m | "
               f"ovs {overspeed_car_steps} | vavg {speed_mean_kmh:.1f}km/h | "
               f"end {route_end_traj_hits}")
        if self._use_tqdm and self._tqdm is not None:
            self._tqdm.set_postfix_str(msg)
            self._tqdm.update(1)
        else:
            logger.info(msg)

        # TensorBoard
        if self._writer is not None:
            try:
                t = int(ep)
                self._writer.add_scalar('reward', reward, t)
                self._writer.add_scalar('peak_coupler_kN', peak_coupler_kN, t)
                self._writer.add_scalar('violations', violations, t)
                self._writer.add_scalar('total_loss', total_loss, t)
                self._writer.add_scalar('gap_err_mean', gap_err_mean, t)
                self._writer.add_scalar('gap_min_m', gap_min_m, t)
                # 【2026-11-08 取舍判据】
                self._writer.add_scalar('overspeed_car_steps', overspeed_car_steps, t)
                self._writer.add_scalar('speed_mean_kmh', speed_mean_kmh, t)
                self._writer.add_scalar('route_end_traj_hits', route_end_traj_hits, t)
                # 【X2】优化器诊断标量
                self._writer.add_scalar('value_loss', value_loss, t)
                self._writer.add_scalar('policy_loss', policy_loss, t)
                self._writer.add_scalar('entropy', entropy, t)
                self._writer.add_scalar('approx_kl', approx_kl, t)
                self._writer.add_scalar('grad_norm', grad_norm, t)
                self._writer.add_scalar('value_norm_mean', value_norm_mean, t)
                self._writer.add_scalar('value_norm_std', value_norm_std, t)
            except Exception as e:
                logger.info(f"[log] TB write 跳过：{e}")

    # ------------------------------------------------------------------ #
    def log_reward_terms(self, ep: int, terms: dict, steps: int) -> None:
        """逐集落盘奖励分量累计值（2026-11-10，判据③通道）。

        `terms` = 本集各分量**累计值**（n_env 并行轨迹已在父进程合并；单位与 reward 同），
        `steps` = 本集累计步数（含 n_env 各轨迹）。除以 steps 得每步均值；
        各项绝对值占比即可按 20 集窗口统计"车钩峰值项占比是否下降"。
        只写文件，不影响控制/学习路径。
        """
        cols = getattr(self, '_terms_cols', None) or (
            ['episode', 'n_steps'] + [f'{k}_sum' for k in TERM_KEYS] + ['total_sum'])
        with open(self._terms_csv_path, 'a', newline='', encoding='utf-8') as f:
            row = []
            for c in cols:
                if c == 'episode':
                    row.append(int(ep))
                elif c == 'n_steps':
                    row.append(int(steps))
                elif c == 'total_sum':
                    row.append(f"{float(sum(terms.values())):.6g}")
                else:
                    k = c[:-4] if c.endswith('_sum') else c
                    row.append(f"{float(terms.get(k, 0.0)):.6g}")
            csv.writer(f).writerow(row)

    # ------------------------------------------------------------------ #
    @staticmethod
    def _fmt_num(value):
        if value is None:
            return ''
        if isinstance(value, (bool, np.bool_)):
            return '1' if bool(value) else '0'
        if isinstance(value, (int, np.integer)):
            return str(int(value))
        try:
            val = float(value)
        except (TypeError, ValueError):
            return ''
        if not np.isfinite(val):
            return ''
        return f"{val:.8g}"

    def log_fast_policy(self, ep: int, metrics: dict) -> None:
        """逐集落盘快策略（及其观测补丁）指标，独立 CSV（不改既有列）。"""
        if not self.fast_policy_log:
            return
        cols = self._fast_cols or (['episode'] + list(FAST_POLICY_COLUMNS))
        row = []
        for c in cols:
            if c == 'episode':
                row.append(int(ep))
            else:
                row.append(self._fmt_num(metrics.get(c)))
        with open(self._fast_csv_path, 'a', newline='', encoding='utf-8') as f:
            csv.writer(f).writerow(row)
        if self._writer is not None:
            try:
                t = int(ep)
                for c in ('fast_noise_std_mean', 'fast_log_std_mean',
                          'fast_sample_entropy_mean', 'fast_update_entropy',
                          'fast_true_objective', 'fast_approx_kl',
                          'fast_switch_rate_rollout', 'fast_switch_rate_update',
                          'fast_active_fraction', 'fast_optimizer_steps'):
                    val = metrics.get(c)
                    if val is not None:
                        try:
                            fv = float(val)
                        except (TypeError, ValueError):
                            continue
                        if np.isfinite(fv):
                            self._writer.add_scalar(c, fv, t)
            except Exception as e:
                logger.info(f"[log] TB fast-policy write 跳过：{e}")

    def log_reward_terms_norm(self, ep: int, terms: dict, steps: int,
                              distance_m: float) -> None:
        """逐集落盘奖励分项：总量 / 每步均值 / 按里程（km）归一均值。

        与既有 `train_reward_terms_{tag}.csv`（只有 _sum）并存；间距项
        (`gap_eff`, `gap_danger`, `gap_spread`) 与车钩力项 (`coupler_peak`,
        `coupler_over`) 各自成组，避免混算。`distance_m` = 本集各轨迹
        领航列头车位移之和（与 terms/_sum 的聚合口径一致）；`_per_km` 以
        `distance_m/1000` 为分母，距离为 0 时留空。
        """
        if not self.reward_norm_log:
            return
        vals = {k: float(terms.get(k, 0.0)) for k in TERM_KEYS}
        total = sum(float(v) for k, v in terms.items() if k != 'total')
        n_steps = int(steps)
        dist_m = float(distance_m)
        dist_km = dist_m / 1000.0 if dist_m > 0 else None

        def mean_per_step(x):
            return x / n_steps if n_steps > 0 else None

        def mean_per_km(x):
            return x / dist_km if (dist_km is not None and dist_km > 0) else None

        grouped = {}
        for group, keys in REWARD_NORM_GROUPS.items():
            grouped[group] = sum(vals.get(k, 0.0) for k in keys)
        grouped_total = sum(grouped.values())
        other = total - grouped_total
        table = {
            'episode': int(ep), 'n_steps': n_steps, 'distance_m': dist_m,
            'distance_km': dist_km,
        }
        for group, val in list(grouped.items()) + [('other', other)]:
            table[f'{group}_terms_sum'] = val
            table[f'{group}_terms_per_step'] = mean_per_step(val)
            table[f'{group}_terms_per_km'] = mean_per_km(val)
        table['total_sum'] = total
        table['total_per_step'] = mean_per_step(total)
        table['total_per_km'] = mean_per_km(total)
        for k in TERM_KEYS:
            v = vals[k]
            table[f'{k}_sum'] = v
            table[f'{k}_per_step'] = mean_per_step(v)
            table[f'{k}_per_km'] = mean_per_km(v)
        cols = self._norm_cols or _reward_norm_columns()
        row = []
        for c in cols:
            if c == 'episode':
                row.append(int(table['episode']))
            elif c == 'n_steps':
                row.append(int(table['n_steps']))
            else:
                row.append(self._fmt_num(table.get(c)))
        with open(self._norm_csv_path, 'a', newline='', encoding='utf-8') as f:
            csv.writer(f).writerow(row)

    def log_limit_violations(self, ep: int, events) -> None:
        """训练越线（1500 kN 观测安全线）事件逐条追加 JSONL。"""
        if not self.limit_violation_log or not events:
            return
        with open(self._limit_jsonl_path, 'a', encoding='utf-8') as f:
            for rec in events:
                if not isinstance(rec, dict):
                    continue
                item = dict(rec)
                if item.get('episode') is None:
                    item['episode'] = int(ep)
                f.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + '\n')

    # ------------------------------------------------------------------ #
    def save_last(self, global_ep: int, best_path_name: str) -> str:
        """快照中间权重 last.pt（YOLO weights/last 语义）。global_ep 用于命名。"""
        if self.save_fn is None:
            return ''
        try:
            p = str(Path(self.checkpoint_dir) / f"mappo_fleet_last_ep{global_ep}_{self.tag}_seed{self.seed}.pt")
            meta = self.ckpt_meta() if callable(self.ckpt_meta) else self.ckpt_meta
            self.save_fn(p, meta)
            return p
        except Exception as e:
            logger.warning(f"[log] last.pt 保存失败（训练继续）：{e}")
            return ''

    # ------------------------------------------------------------------ #
    def close(self):
        if self._tqdm is not None:
            self._tqdm.close()
        if self._writer is not None:
            try:
                self._writer.close()
            except Exception:
                pass