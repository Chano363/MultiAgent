"""守卫：开窗前置检查脚本存在且能区分"本窗口任务"与"旧窗口任务"（§19.73）。

⚠️ 这两个坑都**不是第一次踩**：
  ① 旧窗口 closer 未注销 ⇒ 新窗口开机瞬间被误停机
     （第 11 投踩过、第 12 投又踩一次）；
  ② closer 未带快评完成判据 ⇒ 训练一结束就杀掉正在跑的整程快评
     （第 11 投窗口 B 丢对照读数、第 12 投干预侧丢 ep4 读数，**同一根因**）。

⇒ 把"开新窗口前的清理与配置"做成**可执行检查**，不靠临场记忆。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/probes/check_window_open_preconditions.py"


def test_script_exists_and_is_executable():
    assert SCRIPT.exists(), "开窗前置检查脚本不存在"
    src = SCRIPT.read_text(encoding="utf-8")
    assert "--task-prefix" in src, (
        "脚本必须有 --task-prefix 参数 —— 任务名用短前缀（-TaskPrefix），"
        "只按完整 tag 过滤会把**本窗口自己的** closer 误判成旧任务（假阳性）")


def test_script_runs_and_reports_all_checks():
    r = subprocess.run([sys.executable, str(SCRIPT), "--run-tag", "w6test_dryrun",
                        "--task-prefix", "w6test", "--dry-run"],
                       capture_output=True, text=True, timeout=180)
    out = r.stdout or ""
    assert "检查①" in out and "检查②" in out and "检查③" in out, (
        f"四项检查未全部输出：\n{out}")
    assert "检查④" in out, "缺少检查④（护栏参数透传）"


def test_script_checks_both_known_pits():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "旧窗口" in src, "必须检查旧窗口收账任务残留（§19.73 缺陷②）"
    assert "quick_eval_dir" in src and "quick_eval_log" in src, (
        "必须检查 closer 是否带快评完成判据（§19.73 缺陷①）")


def test_closer_registration_produces_the_judgement_fields():
    """注册脚本必须产出 `quick_eval_dir` / `quick_eval_log` 两个字段。"""
    reg = (ROOT / "scripts/cloud/register_closer_pair.ps1").read_text(encoding="utf-8")
    assert "quick_eval_dir" in reg, "注册脚本未产出 quick_eval_dir"
    assert "quick_eval_log" in reg, "注册脚本未产出 quick_eval_log"
