"""开窗前检查：拦截两个已实测踩过的编排层坑（§19.73）。

⚠️ **这两个坑都不是第一次踩**：
  ① **旧窗口 closer 未注销** ⇒ 新窗口开机瞬间被旧 closer 误停机
     （marker 指向旧窗口的 `exit_code.txt`，该文件在云端磁盘上依然存在）
     —— 第 11 投踩过（窗口 B 的 closer 因 `exit_code.txt` 已存在而立刻停机）、
     第 12 投又踩了一次（窗口 A 的 closer 把窗口 B 刚开机的实例停了）。
  ② **closer 未带快评完成判据** ⇒ 训练一结束就停机，**杀掉正在跑的整程快评**
     —— 第 11 投窗口 B 丢对照读数、第 12 投干预侧丢 ep4 读数（**同一个根因**，
     上轮只修了看护脚本、没修 closer ⇒ 等于同一个坑踩了两次）。

⇒ 本脚本把"开新窗口前的清理与配置"做成**可执行的前置检查**，不靠临场记忆。

用法（本地 Windows PowerShell 或 WSL bash 均可）：
    python scripts/probes/check_window_open_preconditions.py --run-tag <新窗口 tag>
    python scripts/probes/check_window_open_preconditions.py --run-tag <tag> --dry-run

退出码：0 = 全部通过；1 = 有 FAIL（不得开机）。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLOSER_CFG_DIR = ROOT / "outputs/logs/cloud"


def _ps(task_names: list[str]) -> dict:
    """查 Windows 计划任务状态（存在则返回其信息）。"""
    out = {}
    for name in task_names:
        try:
            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command",
                 f"(Get-ScheduledTask -TaskName '{name}' -ErrorAction SilentlyContinue)"
                 f" | Select-Object -ExpandProperty State"],
                capture_output=True, text=True, timeout=40)
            st = (r.stdout or "").strip().splitlines()
            out[name] = st[-1].strip() if st else ""
        except Exception:
            out[name] = ""
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-tag", required=True, help="即将开的新窗口 run_tag")
    ap.add_argument("--task-prefix", default="",
                    help="本窗口 closer 任务名的短前缀（register_closer_pair.ps1 的 "
                         "-TaskPrefix，逗号分隔）⇒ 用于把**本窗口自己的**收账任务"
                         "与旧窗口任务区分开（否则假阳性）")
    ap.add_argument("--dry-run", action="store_true", help="只检查不改动")
    args = ap.parse_args()

    tag = args.run_tag
    results = []

    def ok(name, detail):
        results.append((True, name, detail))

    def bad(name, detail):
        results.append((False, name, detail))

    # ---------- 检查①：旧窗口的 closer 是否还挂着 ----------
    # 判定：新窗口 tag 之外、名字里含 closer/guard 且仍在 Running 的任务。
    try:
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command",
             "Get-ScheduledTask | Where-Object { "
             "($_.TaskName -like '*closer*' -or $_.TaskName -like 'billing_guard*') "
             "-and $_.State -eq 'Running' } | "
             "ForEach-Object { $_.TaskName }"],
            capture_output=True, text=True, timeout=60)
        running = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
    except Exception as e:
        running = []
        bad("检查① 无法枚举计划任务", f"{e}（请人工确认）")

    # ⚠️ 判"旧任务"必须**认得本窗口自己的任务名** —— 任务名用的是**短前缀**
    #   （register_closer_pair.ps1 的 -TaskPrefix，如 `w6gapB`），**不是完整 tag**
    #   ⇒ 只按 `tag not in name` 过滤会把**当前窗口自己的 closer**误判成旧任务（假阳性）。
    # ⇒ 判据：任务名里既不含完整 tag、也不含任何"当前窗口任务名前缀" ⇒ 才算旧任务。
    prefixes = {p.strip() for p in args.task_prefix.split(",") if p.strip()}
    def _is_current(name: str) -> bool:
        if tag in name:
            return True
        # 短前缀匹配（长度 ≥3，避免 `w6` 这类过短前缀误吞所有任务）
        return any(len(pre) >= 3 and pre in name for pre in prefixes)

    stale = [t for t in running if not _is_current(t)]
    if stale:
        bad("检查① 存在**旧窗口**的收账任务（仍在 Running）",
            f"{stale} ⇒ 开机瞬间会被旧 closer 误停机（§19.73 缺陷②）；"
            f"处置：先注销它们，或改用**新 tag 前缀**注册")
    else:
        ok("检查① 无旧窗口收账任务残留",
            f"Running 的收账任务：{running or '（无）'}（本窗口前缀：{prefixes or '未指定'}）")

    # ---------- 检查②：新窗口的 closer 配置是否带快评完成判据 ----------
    cfg_path = CLOSER_CFG_DIR / f"closer_{tag}.json"
    if cfg_path.exists():
        try:
            # ⚠️ 用 utf-8-sig 兼容带 BOM 的配置文件
            #   （实测踩到：某些编辑器/工具写出的 UTF-8 BOM 会让 json.loads 直接抛错
            #     ⇒ closer 读配置失败 ⇒ 收账链断掉）
            d = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        except Exception as e:
            bad("检查② closer 配置无法解析", f"{cfg_path}: {e}")
        else:
            qd = d.get("quick_eval_dir") or ""
            ql = d.get("quick_eval_log") or ""
            if qd and ql:
                ok("检查② closer 已带快评完成判据",
                   f"quick_eval_dir={qd} / quick_eval_log={ql}")
            else:
                bad("检查② closer **缺**快评完成判据",
                    f"quick_eval_dir={qd!r} / quick_eval_log={ql!r}"
                    " ⇒ 训练一结束就会停机、杀掉正在跑的整程快评（§19.73 缺陷①）；"
                    "处置：重新注册（register_closer_pair.ps1 已内置该参数）")
    else:
        bad("检查② 找不到新窗口的 closer 配置",
            f"{cfg_path} 不存在 ⇒ 收账任务尚未注册（不得开机）")

    # ---------- 检查③：closer 源码里判据函数在位 ----------
    closer_src = (ROOT / "scripts/cloud/closer_aliyun_ecs.py").read_text(encoding="utf-8")
    if "def quick_eval_pending" in closer_src and "--quick-eval-dir" in closer_src:
        ok("检查③ closer 源码含快评判据实现", "quick_eval_pending + --quick-eval-dir 均在位")
    else:
        bad("检查③ closer 源码缺快评判据实现",
            "quick_eval_pending / --quick-eval-dir 不在源码里（代码版本过旧？）")

    # ---------- 检查④：护栏阈值配置存在（列距恶化护栏必须已定阈值） ----------
    # ⚠️ 列距护栏是**恶化护栏**（不许塌），阈值须在开窗前定死；
    #   判据 = 票据/配置里是否已写明 GAP_MAX_ABS_M 与 GAP_RISE_TOL。
    guard_cfg = CLOSER_CFG_DIR / f"closer_{tag}.json"
    if guard_cfg.exists():
        txt = guard_cfg.read_text(encoding="utf-8")
        # 从云端 bootstrap 的透传约定反查：护栏阈值在启动时以环境变量下发，
        # 本地能查到的权威来源是**开窗票据**（阈值写在那里）。
        ticket = ROOT / "docs/reports/windows/adr085_window12_checklist.md"
        has_thresholds = False
        if ticket.exists():
            tt = ticket.read_text(encoding="utf-8")
            has_thresholds = ("GAP_MAX_ABS_M" in tt and "GAP_RISE_TOL" in tt)
        if has_thresholds:
            ok("检查④ 列距恶化护栏阈值已写死",
               "GAP_MAX_ABS_M / GAP_RISE_TOL 均在开窗票据中（启动时以环境变量下发）")
        else:
            bad("检查④ 列距恶化护栏阈值未写死",
                "开窗票据里找不到 GAP_MAX_ABS_M / GAP_RISE_TOL ⇒ 窗口内无法判『列距在恶化』")
    else:
        bad("检查④ 无法检查护栏阈值", f"{guard_cfg} 不存在")

    # ---------- 检查⑤：判决器与判据在位 ----------
    print("=" * 66)
    print(f"开窗前置检查 | 新窗口 tag = {tag} | {'DRY-RUN（不改动）' if args.dry_run else ''}")
    print("=" * 66)
    n_fail = 0
    for passed, name, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}")
        print(f"         {detail}")
        if not passed:
            n_fail += 1
    # ---------- 检查⑤：判决器在位（否则拿到读数也出不了判决） ----------
    judge = ROOT / "scripts/probes/judge_window_ab.py"
    if judge.exists():
        jt = judge.read_text(encoding="utf-8")
        if "GAP_TARGET" in jt or "target" in jt.lower():
            ok("检查⑤ A/B 判决器在位且含阈值", str(judge.relative_to(ROOT)))
        else:
            bad("检查⑤ A/B 判决器疑似缺阈值", "判决器里找不到目标阈值定义")
    else:
        bad("检查⑤ A/B 判决器不存在", str(judge))

    print("-" * 66)
    if n_fail:
        print(f"结论：**{n_fail} 项 FAIL ⇒ 不得开机**（§19.73 两个坑都实测踩过）")
        return 1
    print("结论：全部通过 ⇒ 可开机（仍须：注册 closer + 属性读回 + 重跑预检）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
