"""§19.78 判决器：**信号幅度 vs 同协议集间波动带 vs 浮点噪声带**（三量对比，零机时零费用）。

**为什么需要这个脚本**（诊断 §19.77 的三项待做 ①②，ADR-087 遗留）
    第 12 投的终局判决暴露了一个比"干预面③ 失败"更基础的问题：
    **同协议、同配置、只换集号的读数本身就会大幅摆动**
    （评估态列距极差带：云端口径 54.3% / 本地官方口径 n=7 为 78.5%；
      训练态列距 25.8%；评估态超限步 152%）
    ⇒ 而第 12 投的干预效应是 **+24.8% / −34.1%** ⇒ **效应量与噪声带同阶、且方向随机**
    ⇒ **任何"单集读数好/坏 ⇒ 这个 ckpt/干预好/坏"的推断都不成立**。

    现有判据体系里只有**两个**噪声基准：
      · 浮点噪声带（§19.48 / §19.49，实测 1 ULP 漂移、跨机漂移）
      · **缺**：同协议集间波动带（本脚本补上）
    ⇒ `judge_primary_metric_sensitivity.py` 的 `drift/signal` 比值只回答
      "浮点噪声 vs 指标自身的集间极差"，**没有**回答
      "干预效应 vs 集间波动带" ⇒ **缺一个分母**。

**三个量的定义（全部落在"评估态指标的相对单位"上，同量纲可比）**

- **信号幅度 signal_amplitude** = 训练期候选信号 s 对评估态指标 M 的可分辨幅度。
  主口径（amp_split）：按 s 的中位数把 7 集切成"高 s 组 / 低 s 组"，取两组 M 中位数之差
  ÷ M 中位数。来源：本脚本（`analyze_primary_metric_correlation.py` 的读数
  + 本地官方口径评估产物）。
- **集间波动带 episode_band** = 同协议零差异下，M 在集与集之间的相对极差
  `(max−min)/median`。来源：本地官方口径 ep1–ep7（n=7，**主**）；
  云端 W4 口径 ep2/4/6（n=3，**对照**）；训练态 ep1–ep7。
- **浮点噪声带 float_band** = 1 ULP 策略输入扰动造成的 M 相对变化。
  来源：`outputs/logs/adr083_float_probe/primary_metric_sensitivity.json`（§19.48 P1 探针）。

**判读规则（前置写死，代码常量，改数据不改规则）**
    R1 **关联真实**：精确置换检验双侧 p ≤ `PERM_ALPHA`（n=7 全枚举 5040 次，不抽样）
    R2 **稳健**：留一法符号稳定 **且** 控制"集号"的偏相关与原相关同号
       **且** 样本外预测力为正（留一法 skill > 0，即"用其余 6 集拟合后预测该集"比"用其余 6 集的均值"更准）
       （集号 = 训练推进顺序；两者都随集号漂移 ⇒ 原始相关可能是"共同趋势"而非预测力）
    R3 **不被浮点噪声淹没**：信号幅度 > 该指标的浮点噪声带
    R4 **相对集间波动可分辨**：信号幅度 > 该指标的集间波动带

    ⇒ **R1∧R2∧R3∧R4 = "字面读法下的可用"**（§19.77 待做① 的字面表述）；
    ⇒ **R1∧R2∧R3 = "可用（可作止损靶子/弱先验）"**（工程读法）。

**信号幅度的两种口径（为什么主口径不是"留一法预测极差"）**
    · **amp_split（主口径）**：按 s 的中位数把 7 集切成"高 s 组 / 低 s 组"，
      取两组 M 中位数之差 ÷ M 中位数 ⇒ **稳健**，不受杠杆点影响。
    · **amp_loo_range（辅助口径）**：留一法线性拟合 s→M 后 7 个样本外预测值的相对极差。
      ⚠️ **它会被杠杆点放大**：实测 `reward ~ gap_err_mean_abs_m` 的 amp_loo_range = 113.9%
      （看起来"幅度巨大"），但同一样本的**样本外 skill = −3.875**（预测力为负）
      ⇒ 那个"巨大幅度"是外推爆炸，**不是预测力**。
      ⇒ 故 amp_loo_range **不得单独**用于任何判决，只作参考并须与 skill 同读。
    ⇒ **R3 / R4 一律用 amp_split**；**R2 必须含 skill > 0**。

**为什么两种读法都要报**（诚实性，不是和稀泥）
    R4 在**族内**（信号与 M 取自同一批集）**在数学上几乎不可能成立**：
    任何族内信号能分辨的幅度 ≤ M 的集间极差本身 ⇒ 字面读法会把**所有**候选一律判不可用，
    那是**定义上的必然**，不是判决。因此本脚本**两个都报**：
    字面读法的结果本身就是"该规则不可直接使用"的证据，
    而工程读法给出可操作的分级。⇒ **下一投的过门判据因此改为多集**（见
    `judge_window_ab.py` 的多集判决与 `docs/rules/EXECUTION_RULES.md` 第 12 条）。

**⚠️ 证据边界**
    · n = 7（族内）⇒ 只作**方向性判决**，**不得主张统计显著之外的强度**；
    · 集间波动带按"极差"估计 ⇒ 点少时**偏大**，是**量级估计**；
    · 本脚本**不跑仿真**、**不产出任何峰值/安全判据**，**不产出论文口径数值**（红线 5）；
    · 跨机读数**不得**互引（§19.42 / EXECUTION_RULES 第 1 条）⇒ 本脚本只做**同机同协议**比较。
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "probes"))

import analyze_primary_metric_correlation as pm  # noqa: E402

# ---------------------------------------------------------------- 前置写死的判读阈值
PERM_ALPHA = 0.05          # R1：精确置换检验双侧显著性
FLOAT_BAND_FLOOR = 0.05    # ⚠️ 只用于 A/B 判决器的"相对差可区分门槛"，**不**用作浮点噪声带下限
                            #    （实测 1 ULP 漂移对 band_rate 只有 0.066%，若强行抬到 5% 会把小量级
                            #      指标的"幅度 vs 噪声"比较判成噪声主导 ⇒ 口径污染）
EPS_MIN_PAIRED = 2         # 效应量级判据所需的最小配对集数

DEFAULT_SENS = ROOT / "outputs/logs/adr083_float_probe/primary_metric_sensitivity.json"
DEFAULT_OUT = ROOT / "outputs/logs/adr083_primary_metric_corr/signal_noise_budget.json"

# 评估态口径量 → (浮点探针键, 本地官方口径表键, 云端 W4 口径键, 方向)
#   方向："越小越好" / "越大越好"（只用于说明，不做优劣判断）
METRICS = {
    "gap_err_mean_abs_m": ("gap_err_mean_abs_m", "eval_gap_err_mean_abs_m",
                           "gap_err_mean_abs_m", "越小越好"),
    "gap_err_peak_abs_m": ("gap_err_peak_abs_m", "eval_gap_err_peak_abs_m",
                            "gap_err_peak_abs_m", "越小越好"),
    "band_rate": ("band_rate", "eval_band_rate", "band_rate", "越大越好"),
    "gap_min_m": ("gap_min_m", "eval_gap_min_m", "gap_min_m", "越大越好"),
    "peak_coupler_kN": ("peak_coupler_kN", "eval_peak_kN",
                        "peak_coupler_kN", "越小越好"),
}

# §19.47 的三个核心相关性（本脚本必须逐条回答"扣除集间波动后是否仍显著"）
SIGNAL_1947 = [
    ("term_speed_band_sum", "gap_err_mean_abs_m"),
    ("term_speed_band_sum", "gap_err_peak_abs_m"),
    ("term_speed_band_sum", "band_rate"),
]


# ---------------------------------------------------------------- 统计工具

def _rank(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def _pearson(a, b):
    n = len(a)
    if n < 3:
        return None
    ma = sum(a) / n
    mb = sum(b) / n
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((y - mb) ** 2 for y in b))
    if sa == 0 or sb == 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb)


def _spearman(a, b):
    if len(a) != len(b) or len(a) < 3:
        return None
    return _pearson(_rank(a), _rank(b))


def _exact_perm_p(a, b):
    """精确置换检验（双侧）：枚举 b 的全部 n! 个排列，无抽样、无随机种子。"""
    if len(a) != len(b) or len(a) < 3:
        return None
    ra = _rank(a)
    obs = abs(_pearson(ra, _rank(b)) or 0.0)
    hit = 0
    total = 0
    for perm in itertools.permutations(range(len(b))):
        bp = [b[i] for i in perm]
        v = abs(_pearson(ra, _rank(bp)) or 0.0)
        total += 1
        if v >= obs - 1e-12:
            hit += 1
    return hit / total if total else None


def _loo_spearman(a, b):
    out = []
    for k in range(len(a)):
        idx = [i for i in range(len(a)) if i != k]
        r = _spearman([a[i] for i in idx], [b[i] for i in idx])
        if r is not None:
            out.append(r)
    return out


def _partial_corr_ctrl_episode(a, b):
    """控制"集号"（= 训练推进顺序）的偏相关：两边先对集号做线性去趋势，再算相关。

    理由：训练期量与评估态量**都随集号漂移** ⇒ 原始秩相关可能只是"共同趋势"，
    换成任何新窗口就不成立 ⇒ 必须把"集号趋势"扣掉再看。
    """
    n = len(a)
    if n < 4:
        return None
    e = [float(i + 1) for i in range(n)]
    ra, rb = _rank(a), _rank(b)

    def _resid(y):
        my = sum(y) / n
        me = sum(e) / n
        num = sum((x - me) * (v - my) for x, v in zip(e, y))
        den = sum((x - me) ** 2 for x in e)
        slope = num / den if den else 0.0
        return [v - my - slope * (x - me) for x, v in zip(e, y)]

    return _pearson(_resid(ra), _resid(rb))


def _loo_predictions(s, m):
    """留一法线性拟合 s→m，返回 7 个样本外预测值与基线（均值）残差平方和。"""
    n = len(s)
    preds, sse_model, sse_base = [], 0.0, 0.0
    for k in range(n):
        idx = [i for i in range(n) if i != k]
        xs = [s[i] for i in idx]
        ys = [m[i] for i in idx]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        den = sum((x - mx) ** 2 for x in xs)
        slope = (sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den) if den else 0.0
        pred = my + slope * (s[k] - mx)
        preds.append(pred)
        sse_model += (m[k] - pred) ** 2
        sse_base += (m[k] - my) ** 2
    skill = (1.0 - sse_model / sse_base) if sse_base else None
    return preds, sse_model, sse_base, skill


def _median_split_amplitude(s, m):
    """按 s 的中位数切成高/低两组，取两组 M 中位数之差 ÷ M 中位数。

    稳健口径：只用组中位数 ⇒ 不受杠杆点与个别极端值影响
    （对比：留一法线性外推的极差会被杠杆点放大，见 docstring 的实测反例）。
    """
    n = len(s)
    if n < 4:
        return None, None
    order = sorted(range(n), key=lambda i: s[i])
    half = n // 2
    low_idx = set(order[:half])
    hi_idx = set(order[-half:])
    m_med = statistics.median(m)
    if not m_med:
        return None, None
    m_lo = statistics.median([m[i] for i in sorted(low_idx)])
    m_hi = statistics.median([m[i] for i in sorted(hi_idx)])
    return abs(m_hi - m_lo) / abs(m_med), m_med


def _rel_spread(vals):
    """相对极差 (max−min)/median。"""
    vals = [v for v in vals if isinstance(v, (int, float))]
    if len(vals) < 2:
        return None
    med = statistics.median(vals)
    if not med:
        return None
    return (max(vals) - min(vals)) / abs(med)


# ---------------------------------------------------------------- 数据装载

def _load_float_bands(sens_path: Path):
    """浮点噪声带：1 ULP（±1 取较大者）造成的相对变化。"""
    if not sens_path.is_file():
        return {}, None
    d = json.loads(sens_path.read_text(encoding="utf-8"))
    by_u = {r.get("ulps"): r for r in d.get("results", [])}
    if 0 not in by_u:
        return {}, None
    base = by_u[0]
    out = {}
    for m, (key, _lt, _ct, _dir) in METRICS.items():
        b = base.get(key)
        if not isinstance(b, (int, float)) or not b:
            continue
        worst = 0.0
        for u, r in by_u.items():
            if u == 0:
                continue
            v = r.get(key)
            if isinstance(v, (int, float)):
                worst = max(worst, abs(v - b) / abs(b))
        out[m] = worst          # 实测值，**不加下限**（下限会污染小量级指标）
        out[m + "__raw_1ulp"] = worst
    return out, sens_path


def _cloud_values(decompose_dir: Path, metric: str, eps=(2, 4, 6)):
    """云端 W4 窗口快评读数（n=3），作为集间波动带的对照口径。"""
    vals = []
    for ep in eps:
        hits = sorted(decompose_dir.glob(
            f"*w4nincrgatecaprel_w4full_20261120_det_ep{ep}.json"))
        if not hits:
            continue
        d = json.loads(hits[0].read_text(encoding="utf-8"))
        m = (d.get("results") or {}).get("decompose_M1_rl") or {}
        v = m.get(metric)
        if isinstance(v, (int, float)):
            vals.append(v)
    return vals


# ---------------------------------------------------------------- 主流程

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sens", default=str(DEFAULT_SENS), help="浮点敏感度探针产物")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--train-dir", default=None)
    ap.add_argument("--eval-glob", default=None)
    ap.add_argument("--label", default="local")
    args = ap.parse_args()

    tr, terms = pm.load_train(args.train_dir)
    ev = pm.load_eval(args.eval_glob)
    train_cands, eval_main, eval_eng = pm.build_vectors(tr, terms, ev)
    eps = pm.EPISODES

    # ---- 三个噪声基准 ----
    float_bands, sens_path = _load_float_bands(Path(args.sens))

    local_bands, local_values = {}, {}
    for m, (fk, _lk, _ck, _dir) in METRICS.items():
        vals = [float(ev[ep][fk]) for ep in eps if fk in ev[ep]]
        local_values[m] = vals
        local_bands[m] = _rel_spread(vals)

    decompose_dir = ROOT / "outputs/results/decompose"
    cloud_bands, cloud_values = {}, {}
    for m, (_fk, _lk, ck, _dir) in METRICS.items():
        vals = _cloud_values(decompose_dir, ck)
        cloud_values[m] = vals
        cloud_bands[m] = _rel_spread(vals) if len(vals) >= 2 else None

    train_bands = {}
    for name, col in (("gap_err_mean", "gap_err_mean"), ("peak_coupler_kN", "peak_coupler_kN"),
                      ("violations", "violations")):
        train_bands[name] = _rel_spread([float(tr[ep][col]) for ep in eps])

    # ---- 每个候选训练期信号 × 每个评估态指标 ----
    signals_out = {}
    for sname, svec in train_cands.items():
        s_spread = _rel_spread(svec)
        per_metric = {}
        for mname, mvec in eval_main.items():
            rho = _spearman(svec, mvec)
            perm_p = _exact_perm_p(svec, mvec)
            loo = _loo_spearman(svec, mvec)
            part = _partial_corr_ctrl_episode(svec, mvec)
            preds, _sse_m, _sse_b, skill = _loo_predictions(svec, mvec)
            mvec_l = [float(ev[ep][METRICS[mname][0]]) for ep in eps]
            med = statistics.median(mvec_l)
            swing_loo = ((max(preds) - min(preds)) / abs(med)) if med else None
            swing, _m_med = _median_split_amplitude(svec, mvec_l)

            sign_stable = bool(loo) and (all(x > 0 for x in loo) or all(x < 0 for x in loo))
            same_sign_as_partial = (rho is not None and part is not None
                                    and (rho > 0) == (part > 0))
            skill_pos = (skill is not None and skill > 0.0)
            fb = float_bands.get(mname)
            eb = local_bands.get(mname)

            r1 = (perm_p is not None and perm_p <= PERM_ALPHA)
            r2 = bool(sign_stable and same_sign_as_partial and skill_pos)
            r3 = (swing is not None and fb is not None and swing > fb)
            r4 = (swing is not None and eb is not None and swing > eb)

            per_metric[mname] = {
                "rho": None if rho is None else round(rho, 4),
                "perm_p_exact": None if perm_p is None else round(perm_p, 4),
                "loo_min": None if not loo else round(min(loo), 4),
                "loo_max": None if not loo else round(max(loo), 4),
                "loo_sign_stable": sign_stable,
                "partial_rho_ctrl_episode": None if part is None else round(part, 4),
                "partial_same_sign": same_sign_as_partial,
                "loo_skill_score": None if skill is None else round(skill, 4),
                "signal_amplitude_rel": None if swing is None else round(swing, 4),
                "signal_amplitude_loo_range_rel": (None if swing_loo is None
                                                   else round(swing_loo, 4)),
                "float_band_rel": None if fb is None else round(fb, 4),
                "episode_band_rel": None if eb is None else round(eb, 4),
                "explained_frac_of_episode_band": (
                    None if (swing is None or not eb) else round(swing / eb, 4)),
                "rules": {
                    "R1_association_real": r1,
                    "R2_robust": r2,
                    "R3_above_float_noise": r3,
                    "R4_above_episode_band": r4,
                    "usable_literal_R1R2R3R4": bool(r1 and r2 and r3 and r4),
                    "usable_practical_R1R2R3": bool(r1 and r2 and r3),
                },
            }
        signals_out[sname] = {
            "train_spread_rel": None if s_spread is None else round(s_spread, 4),
            "vs": per_metric,
        }

    # ---- §19.47 三条核心相关性的逐条回答 ----
    verdict_1947 = []
    for sname, mname in SIGNAL_1947:
        rec = signals_out.get(sname, {}).get("vs", {}).get(mname)
        if rec is None:
            verdict_1947.append({"signal": sname, "metric": mname, "status": "MISSING"})
            continue
        verdict_1947.append({
            "signal": sname,
            "metric": mname,
            "rho_1947": rec["rho"],
            "perm_p_exact": rec["perm_p_exact"],
            "R1_association_real": rec["rules"]["R1_association_real"],
            "partial_rho_ctrl_episode": rec["partial_rho_ctrl_episode"],
            "R2_robust": rec["rules"]["R2_robust"],
            "signal_amplitude_rel": rec["signal_amplitude_rel"],
            "float_band_rel": rec["float_band_rel"],
            "episode_band_rel": rec["episode_band_rel"],
            "R3_above_float_noise": rec["rules"]["R3_above_float_noise"],
            "R4_above_episode_band": rec["rules"]["R4_above_episode_band"],
            "usable_literal": rec["rules"]["usable_literal_R1R2R3R4"],
            "usable_practical": rec["rules"]["usable_practical_R1R2R3"],
        })

    out = {
        "label": args.label,
        "rule": {
            "PERM_ALPHA": PERM_ALPHA,
            "FLOAT_BAND_FLOOR": FLOAT_BAND_FLOOR,
            "signal_amplitude": "按 s 的中位数切成高/低两组，取两组 M 中位数之差 ÷ M 中位数（中位数切分稳健口径）",
            "signal_amplitude_loo_range": "辅助口径：留一法线性拟合的样本外预测极差 ÷ M 中位数（会被杠杆点放大，不得单独用于判决）",
            "episode_band": "同协议零差异下 M 的相对极差 (max−min)/median（主口径：本地官方 ep1–ep7）",
            "float_band": "1 ULP 策略输入扰动造成的 M 相对变化（±1 取较大者），**实测值不加下限**",
            "R1": "精确置换检验双侧 p ≤ 0.05（n=7 全枚举 5040 次，无抽样）",
            "R2": "留一法符号稳定 且 控制集号的偏相关与原相关同号",
            "R3": "信号幅度 > 浮点噪声带",
            "R4": "信号幅度 > 集间波动带（字面读法；族内数学上几乎不可能成立，见脚本 docstring）",
        },
        "sources": {
            "train_dir": str(args.train_dir or pm.DEFAULT_TRAIN_DIR),
            "eval_glob": args.eval_glob or pm.DEFAULT_EVAL_GLOB,
            "float_sens": str(sens_path) if sens_path else None,
        },
        "bands": {
            "eval_local_official_n7": local_bands,
            "eval_cloud_w4_n3": cloud_bands,
            "train_n7": train_bands,
            "float_1ulp": {k: v for k, v in float_bands.items() if not k.endswith("__raw_1ulp")},
            "float_1ulp_raw": {k.replace("__raw_1ulp", ""): v
                               for k, v in float_bands.items() if k.endswith("__raw_1ulp")},
        },
        "values": {
            "eval_local_official_n7": local_values,
            "eval_cloud_w4_n3": cloud_values,
        },
        "signals": signals_out,
        "verdict_19_47_three": verdict_1947,
        "caveats": [
            "n=7（族内）⇒ 只作方向性判决，不得主张统计显著之外的强度。",
            "集间波动带按极差估计 ⇒ 点少时偏大 ⇒ 是量级估计，不是置信区间。",
            "跨机读数不得互引（§19.42）⇒ 本脚本只做同机同协议比较；云端口径只作对照量级。",
            "本脚本不跑仿真、不产出任何峰值/安全判据、不得当论文口径（红线 5）。",
        ],
    }
    outp = Path(args.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 打印 ----
    print("=== 噪声基准（相对 %）===")
    print(f"{'指标':<22}{'集间带(本地n=7)':>18}{'集间带(云端n=3)':>18}{'浮点带(1ULP)':>16}")
    for m in METRICS:
        lb = local_bands.get(m)
        cb = cloud_bands.get(m)
        fb = float_bands.get(m)
        print(f"{m:<22}"
              f"{(f'{lb*100:.1f}%' if lb is not None else '—'):>18}"
              f"{(f'{cb*100:.1f}%' if cb is not None else '—'):>18}"
              f"{(f'{fb*100:.1f}%' if fb is not None else '—'):>16}")
    print()
    print("=== 候选信号 × 评估态指标（幅度 / 三条规则）===")
    for sname, srec in signals_out.items():
        for mname, rec in srec["vs"].items():
            r = rec["rules"]
            flags = ("R1" if r["R1_association_real"] else "..") + \
                    ("R2" if r["R2_robust"] else "..") + \
                    ("R3" if r["R3_above_float_noise"] else "..") + \
                    ("R4" if r["R4_above_episode_band"] else "..")
            print(f"{sname:<24}~{mname:<22} rho={rec['rho']:+.3f} p={rec['perm_p_exact']:.4f} "
                  f"partial={rec['partial_rho_ctrl_episode']:+.3f} "
                  f"amp={rec['signal_amplitude_rel']*100:6.1f}% "
                  f"float={rec['float_band_rel']*100:5.1f}% ep={rec['episode_band_rel']*100:6.1f}% "
                  f"[{flags}]")
    print()
    print("=== §19.47 三条核心相关性：扣除集间波动后是否仍显著 ===")
    for v in verdict_1947:
        print(f"  {v['signal']} ~ {v['metric']}: rho={v['rho_1947']} "
              f"perm_p={v['perm_p_exact']} R1={v['R1_association_real']} "
              f"partial(控集号)={v['partial_rho_ctrl_episode']} R2={v['R2_robust']} "
              f"amp={v['signal_amplitude_rel']} R3={v['R3_above_float_noise']} "
              f"R4={v['R4_above_episode_band']} ⇒ 字面可用={v['usable_literal']} "
              f"工程可用={v['usable_practical']}")
    print(f"\n[写出] {outp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
