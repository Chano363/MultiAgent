"""守卫：closer 必须在**快评全部跑完**后才停机（§19.73 缺陷修复）。

⚠️ **实测事故（第 12 投干预侧，2026-11-21）**：
  训练 21:28:37 正常结束（4 集全跑完）⇒ bootstrap 写 `exit_code.txt`
  ⇒ closer 判据命中（marker 出现）⇒ **21:31:43 立刻回传 + 停机**
  ⇒ 而 ep4 的整程快评（需 20–24 min）**还没开始** ⇒ 该集读数**永久丢失**。

根因：closer 的完成判据只有"marker 出现 / 退出码行凑满"，**都与快评是否跑完无关**。
（第 11 投窗口 B 丢对照读数是同一个根因的另一面：当时修的是**看护脚本**，
  没修 **closer 的停机判据** ⇒ 同一个坑踩了两次。）

⇒ 本守卫锁三件事：
  ① closer 有 `--quick-eval-dir` / `--quick-eval-log` 参数且**逐集核对**；
  ② 判据逻辑：应评估集号 = {EVERY, 2·EVERY, …} ∩ [1, 最终集数]，
     **缺任一集 ⇒ 不停机**（只判"标记非空"是不够的 —— 事故现场标记里已有 ep2）；
  ③ 注册脚本与 wrapper **确实把参数传下去**（否则改了也不生效）。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLOSER = ROOT / "scripts/cloud/closer_aliyun_ecs.py"
REGISTER = ROOT / "scripts/cloud/register_closer_pair.ps1"
WRAPPER = ROOT / "scripts/cloud/closer_wrapper_resilient.ps1"


def _judge(every_s: str, last_s: str, done_s: str) -> list[int]:
    """closer 判据的等价实现（逐集核对）。返回缺失的集号列表。"""
    if not every_s or not last_s:
        return []
    try:
        every, last = int(every_s), int(last_s)
    except ValueError:
        return []
    if every <= 0 or last <= 0:
        return []
    done = {x.strip() for x in done_s.split(",") if x.strip()}
    expected = list(range(every, last + 1, every))
    return [e for e in expected if str(e) not in done]


def test_closer_has_quick_eval_parameters():
    src = CLOSER.read_text(encoding="utf-8")
    assert "--quick-eval-dir" in src, "closer 缺 --quick-eval-dir 参数"
    assert "--quick-eval-log" in src, "closer 缺 --quick-eval-log 参数（读 EVERY 必需）"
    assert "def quick_eval_pending" in src, "closer 缺 quick_eval_pending 判据函数"


def test_judgement_is_per_episode_not_just_nonempty():
    """核心：必须**逐集核对**，不能只判"标记文件非空"。

    事故现场：`.quick_eval_done` 里**已有 ep2**，但 ep4 没评估 ⇒
    若只判非空 ⇒ 会误认为"快评已完成"⇒ 仍然丢 ep4 读数。
    """
    # 事故现场：EVERY=2、最终集 4、只完成 ep2 ⇒ 必须判"缺 ep4"
    assert _judge("2", "4", "2,") == [4], "事故现场必须判出缺 ep4"
    # 全部完成 ⇒ 不缺
    assert _judge("2", "4", "2,4,") == []
    # 只跑到 ep2 就结束（最终集=2）⇒ 不缺
    assert _judge("2", "2", "2,") == []
    # 训练刚开始、读不到 EVERY/LAST ⇒ 不阻塞（不误卡）
    assert _judge("", "", "") == []
    # 漏 ep2 只做了 ep4 ⇒ 必须判出缺 ep2
    assert _judge("2", "4", "4,") == [2]


def test_closer_waits_instead_of_stopping_when_pending():
    """命中停机判据但快评未完成 ⇒ **必须跳过停机、继续轮询**。"""
    src = CLOSER.read_text(encoding="utf-8")
    assert "pending = quick_eval_pending(args)" in src, "closer 未调用快评完成判据"
    # 命中后必须走"continue"分支（继续轮询）而不是停机
    m = re.search(r"pending\s*=\s*quick_eval_pending\(args\)(.{0,600})", src, re.S)
    assert m, "未找到 pending 判定分支"
    branch = m.group(1)
    assert "continue" in branch, (
        "快评未完成时必须 continue（继续轮询等待），不得继续走停机分支")
    assert branch.index("continue") < branch.find("触发停机") if "触发停机" in branch else True, (
        "continue 必须发生在停机动作之前")


def test_break_line_abort_still_stops_immediately():
    """破线（`--abort-glob`）时**不得**被快评判据阻塞（破线要立刻停机省钱）。"""
    src = CLOSER.read_text(encoding="utf-8")
    assert "ABORT:" in src, "破线标记解析丢失"
    # 破线是 trigger_met 里的**第一个**返回分支 ⇒ 早于 marker / exit 行
    i_abort = src.index('return True, f"失败/破线标记出现')
    i_done = src.index('return True, "done marker 出现"')
    assert i_abort < i_done, "破线必须优先于 done marker 判定"
    # 且快评判据只在 trigger_met **命中之后**才检查（不阻塞破线路径）
    assert "hit, why = trigger_met(args)" in src
    assert src.index("hit, why = trigger_met(args)") < src.index("pending = quick_eval_pending")


def test_parameters_are_wired_through_registration():
    """注册脚本与 wrapper 必须把参数传下去（否则改了也不生效）。"""
    reg = REGISTER.read_text(encoding="utf-8")
    wrap = WRAPPER.read_text(encoding="utf-8")
    assert "quick_eval_dir" in reg, "注册脚本未生成 quick_eval_dir"
    assert "quick_eval_log" in reg, "注册脚本未生成 quick_eval_log（读 EVERY 必需）"
    assert "--quick-eval-dir" in wrap, "wrapper 未传 --quick-eval-dir"
    assert "--quick-eval-log" in wrap, "wrapper 未传 --quick-eval-log"


# ------------------------------------------------------------------
# 【2026-11-21 §19.75】第三个停机入口：实例侧 watchdog 的 GRACE 超时
# ------------------------------------------------------------------


def test_watchdog_has_quick_eval_guard():
    """实例侧 watchdog 必须在停机前确认"整程快评已跑完"。

    ⚠️ **同一个坑的三个入口**（只修一处不够）：
      ① 看护脚本退出太早（§19.64 已修）
      ② 本地 closer 停机判据与快评无关（§19.73 已修）
      ③ **实例侧 watchdog 的 GRACE 超时**（本条，实测：训练结束 15 min 后
         GRACE_S=900s 到期 ⇒ 停机 ⇒ 而整程快评需 20–24 min ⇒ 末集快评被杀）
    """
    src = (ROOT / "scripts/cloud/instance_watchdog.sh").read_text(encoding="utf-8")
    assert "quick_eval_pending" in src, (
        "watchdog 缺快评完成判据 ⇒ 训练一结束 GRACE 超时就会停机、杀掉正在跑的整程快评")
    assert "--run-tag" in src, (
        "watchdog 缺 --run-tag ⇒ 无法定位快评看护日志（读不到 every=N）")
    assert "QUICK_EVAL_WAIT_S" in src, (
        "watchdog 缺整程快评等待上限 ⇒ 默认 900s < 单次整程快评墙钟(20–24min)")
    assert "WAIT_CAP" in src, (
        "watchdog 的等待上限必须随'快评未完成'动态放宽")


def test_bootstrap_passes_run_tag_to_watchdog():
    """bootstrap 必须把 `--run-tag` 传给 watchdog（否则判据形同虚设）。"""
    src = (ROOT / "scripts/cloud/instance_bootstrap.sh").read_text(encoding="utf-8")
    assert "--run-tag" in src, "bootstrap 未向 watchdog 传 --run-tag"
    assert "--quick-eval-wait-s" in src, "bootstrap 未向 watchdog 传 --quick-eval-wait-s"


def test_all_three_shutdown_entrypoints_are_guarded():
    """三处停机入口必须**都**有快评完成判据（防止再漏一处）。"""
    watch = (ROOT / "scripts/cloud/cover_quick_eval_watch.sh").read_text(encoding="utf-8")
    closer = (ROOT / "scripts/cloud/closer_aliyun_ecs.py").read_text(encoding="utf-8")
    wdog = (ROOT / "scripts/cloud/instance_watchdog.sh").read_text(encoding="utf-8")
    assert "train_finished" in watch, "入口① 看护脚本丢失 train_finished 判据"
    assert "quick_eval_pending" in closer, "入口② closer 丢失快评判据"
    assert "quick_eval_pending" in wdog, "入口③ watchdog 丢失快评判据"


def test_done_marks_newlines_are_converted_to_commas():
    """§19.80：.quick_eval_done 是**每行一个集号**，closer 读时必须换行转逗号。

    第13投实弹暴露：`tr -d '\n'` 把 "2\n4\n" 变成 "24" ⇒ closer 读到 ['24']
    ⇒ 与应评估集 [2,4] 永不匹配 ⇒ 破线后无限等待、实例空转计费
    ⇒ 最后手动停机止损。此守卫锁死正确分隔符。
    """
    src = (ROOT / "scripts/cloud/closer_aliyun_ecs.py").read_text(encoding="utf-8")
    assert r"tr '\n' ','" in src, "closer 必须用 tr 换行转逗号 保留集边界"
    # 只检查实际读取命令（done_list 赋值行）不得用 tr -d；注释里说明旧 bug 是允许的
    assert "done_list=$(cat " in src
    done_line = next(ln for ln in src.splitlines() if "done_list=$(cat " in ln)
    assert r"tr -d '\n'" not in done_line, "读取命令不得用 tr -d 删除换行"


def test_done_marks_real_format_parses_correctly():
    """看护写 "2\n4\n"，经 tr '\n' ',' 后 closer 应解析出 {2,4}，无缺集。"""
    watch = (ROOT / "scripts/cloud/cover_quick_eval_watch.sh").read_text(encoding="utf-8")
    assert 'echo "$ep" >> "$done_marks"' in watch, "看护写 done 格式变了，守卫需同步"
    raw_done = "2\n4\n"
    # closer 的读法：tr '\n' ',' → "2,4," → split(",") → {'2','4'}
    done = {x.strip() for x in raw_done.replace("\n", ",").split(",") if x.strip()}
    expected = [e for e in range(2, 6, 2)]  # EVERY=2, last=5 → [2,4]
    missing = [e for e in expected if str(e) not in done]
    assert missing == [], f"真实 done 格式解析出错，缺 {missing}"
