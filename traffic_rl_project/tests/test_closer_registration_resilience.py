"""Static guard for the closer/billing-guard SCHEDULTASK registration scripts.

Root cause guarded (2026-11-20 idle-burn incident): register_closer_pair.ps1
registered both closers with NO -Trigger and Interactive logon. Once the
wrapper process died with the interactive session, the tasks turned Ready and
never came back (all 4 historical closer tasks found dead). Self-heal inside
the wrapper cannot help if the wrapper itself is gone.

These tests assert the registration scripts keep the three resilience
properties, so a future edit cannot silently drop them again:
  1. periodic repetition trigger (dead wrapper is re-launched within minutes);
  2. MultipleInstances=IgnoreNew (no duplicate python while one is running);
  3. privileged-logon attempt with Interactive fallback (S4U / SYSTEM), so the
     guard works whenever the session permits and degrades safely otherwise;
  4. billing guard exists and is pure-API (no ssh) with its own trigger;
  5. both scripts are ASCII-only (PS 5.1 mis-decodes BOM-less UTF-8 and breaks
     parsing -- a Chinese comment actually caused a silent registration failure
     during the fix, see diagnostics 19.32.3).

SECOND incident guarded (2026-11-20 19:53, diagnostics 19.33): the closer pair
was terminated mid-window (LastTaskResult=0x800703E3, NumberOfMissedRuns=3),
14 min before the window broke its guard line -- abort-glob then had nobody
left to run it, and the instance was stopped by hand. Settings-level causes:
battery-stop defaults, StartWhenAvailable=False, RestartCount=0. Tests 6-8
below lock those down; test 9/10 cover the wrapper (fail fast on an
unreadable config instead of spinning a self-heal loop, and keep per-run_tag
log files so two windows never interleave their traces).
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts" / "cloud"

CLOSER_REG = SCRIPTS / "register_closer_pair.ps1"
BILLING_REG = SCRIPTS / "register_billing_guard.ps1"
BILLING_GUARD = SCRIPTS / "billing_guard.py"
WRAPPER = SCRIPTS / "closer_wrapper_resilient.ps1"
VERIFY_PS1 = SCRIPTS / "verify_closer_settings.ps1"


@pytest.fixture(scope="module")
def closer_src() -> str:
    return CLOSER_REG.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def billing_src() -> str:
    return BILLING_REG.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def wrapper_src() -> str:
    return WRAPPER.read_text(encoding="utf-8")


def test_scripts_ascii_only():
    """PS 5.1 解析：**BOM-less 且含非 ASCII** 才会解析失败（实测，2026-11-22）。

    ⚠️ **约束的准确形式（此前写错过，这里更正）**：
    原守卫断言"三个注册脚本必须**纯 ASCII**"。那**过严**，但不是错——它安全。
    真正会出事的是 **BOM-less + 非 ASCII**：PS 5.1 按系统 ANSI 代码页（中文 Windows = GBK）
    误解码中文 ⇒ 产生真实的解析错误。**实测**（`run_lifecycle.ps1` 同一份内容）：
      · 带 UTF-8 BOM ⇒ `parse OK`
      · 去掉 BOM（中文保留）⇒ **10 个解析错误**（如"表达式或语句中包含意外的标记"）
    ⇒ 带 BOM 的 UTF-8 脚本是**安全**的（`run_lifecycle.ps1` / `run_w4cover_closer.ps1`
      一直带 BOM 且一直正常工作）⇒ **不能把"含非 ASCII"本身判为失败**。

    ⇒ 本守卫改为检验**真正的危险条件**，并覆盖 `scripts/cloud/` 下**全部** .ps1：
      · **BOM-less 脚本 ⇒ 必须纯 ASCII**（这是 §19.32.3 静默注册失败事故的成因）；
      · **带 BOM 脚本 ⇒ 允许非 ASCII**（PS 5.1 能正确按 UTF-8 解码）。
    ⇒ 同时**保留**"注册脚本必须纯 ASCII"这条更严的现状（它们本来就该是 ASCII）。

    **为什么覆盖面要扩到目录级**：原实现只查三个文件 ⇒ `closer_wrapper_resilient.ps1`
    的中文注释（同样由 ADR-085 §19.73 那次修复引入）**漏网** ⇒ 同一条约束被绕过。
    """
    cloud_dir = ROOT / "scripts" / "cloud"
    ps1_files = sorted(cloud_dir.glob("*.ps1"))
    assert ps1_files, "找不到 scripts/cloud/*.ps1（守卫自身失效？）"

    for p in ps1_files:
        raw = p.read_bytes()
        has_bom = raw[:3] == b"\xef\xbb\xbf"
        non_ascii = [b for b in raw if b > 0x7F]
        if has_bom:
            # 带 BOM：PS 5.1 按 UTF-8 解码 ⇒ 非 ASCII 安全
            continue
        assert not non_ascii, (
            f"{p.name} 是 BOM-less 且含非 ASCII 字节 {non_ascii[:8]!r} "
            "⇒ PS 5.1 会按 ANSI 代码页误解码并产生解析错误（§19.32.3 事故成因）；"
            "修法：改写为 ASCII 注释，或给文件加 UTF-8 BOM")

    # 注册脚本保持"纯 ASCII"（更严的现状，§19.32.3 事故后确立）
    for p in (CLOSER_REG, BILLING_REG, VERIFY_PS1, WRAPPER):
        raw = p.read_bytes()
        bad = [b for b in raw if b > 0x7F]
        assert not bad, f"{p.name} contains non-ASCII bytes {bad[:8]!r}"


def test_closer_has_repetition_trigger(closer_src):
    assert "-Trigger" in closer_src
    assert "New-ScheduledTaskTrigger" in closer_src
    assert "-RepetitionInterval" in closer_src
    assert "-RepetitionDuration" in closer_src


def test_closer_ignore_new_instances(closer_src):
    assert "MultipleInstances" in closer_src and "IgnoreNew" in closer_src


def test_closer_tracks_remaining_deadline(closer_src):
    """Wrapper recomputes remaining minutes from the absolute deadline on each
    (re)start, so a self-heal can never extend the billing window."""
    wrapper = (SCRIPTS / "closer_wrapper_resilient.ps1").read_text(encoding="utf-8")
    assert "deadlineAbs" in wrapper
    assert "TotalMinutes" in wrapper
    assert "remain" in wrapper


def test_closer_privileged_logon_with_fallback(closer_src):
    assert "S4U" in closer_src
    # register itself must be inside try (S4U principal creation succeeds but
    # Register fails on non-admin sessions -- that was a silent-failure trap).
    assert "fallback Interactive" in closer_src


def test_billing_guard_registration_exists(billing_src):
    assert "-Trigger" in billing_src
    assert "-RepetitionInterval" in billing_src
    assert "MultipleInstances" in billing_src and "IgnoreNew" in billing_src


def test_billing_guard_is_pure_api():
    src = BILLING_GUARD.read_text(encoding="utf-8")
    assert "StopInstance" in src and "DescribeInstances" in src
    # no ssh subprocess: the whole point is survival when ssh is unavailable.
    assert "subprocess" not in src
    assert "stop-after" in src


def test_billing_guard_iso_deadline_validated(billing_src):
    """ISO 'T' separator is validated (schtasks argument splitting hazard)."""
    assert "\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}" in billing_src


@pytest.mark.parametrize("src_name", ["closer", "billing"])
def test_registration_allows_battery_and_makes_up_missed_triggers(src_name):
    """Second idle-burn incident (diagnostics 19.33): a battery switch stopped the
    running task (DisallowStartIfOnBatteries / StopIfGoingOnBatteries default
    TRUE) and a missed trigger was never made up (StartWhenAvailable default
    FALSE), so the guard stayed down until the deadline."""
    src = CLOSER_REG.read_text(encoding="utf-8") if src_name == "closer" else BILLING_REG.read_text(encoding="utf-8")
    assert "-AllowStartIfOnBatteries" in src
    # -AllowStartIfOnBatteries alone only clears DisallowStartIfOnBatteries;
    # StopIfGoingOnBatteries (stop the RUNNING task on battery) needs its own switch.
    assert "-DontStopIfGoingOnBatteries" in src
    assert "-StartWhenAvailable" in src
    assert "-RestartCount" in src


@pytest.mark.parametrize("src_name", ["closer", "billing"])
def test_registration_task_has_restart_count(src_name):
    src = CLOSER_REG.read_text(encoding="utf-8") if src_name == "closer" else BILLING_REG.read_text(encoding="utf-8")
    assert "-RestartCount 3" in src


def test_wrapper_fails_fast_on_unreadable_config(wrapper_src):
    """A missing/incomplete config used to become [int]$null = 0 -> deadline in
    the past -> python exits rc=2 -> wrapper spun a 20s self-heal loop forever
    (the ZTEST leftover that polluted the closer logs). It must exit instead."""
    assert "FATAL: cannot read config" in wrapper_src
    assert "FATAL: config incomplete" in wrapper_src
    # the fail-fast must happen BEFORE the self-heal loop is entered
    assert wrapper_src.index("FATAL: config incomplete") < wrapper_src.index("while ($true)")


def test_wrapper_log_files_are_run_tag_scoped(wrapper_src):
    """Two windows (or a leftover drill) used to share closer_primary_*.log ->
    interleaved traces made a healthy window look like it was restarting 350x."""
    assert "closer_${tag}_${Role}" in wrapper_src
    assert "closer_${Role}_wrapper_trace.log" not in wrapper_src
    assert "closer_${Role}.log" not in wrapper_src
