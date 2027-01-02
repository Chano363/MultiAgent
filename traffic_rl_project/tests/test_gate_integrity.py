"""收尾门禁的完整性 + 有效性回归（2026-11-25，R7 机制层）。

背景：项目早有 7 个 scripts/check_*.py 守卫 + 128 个测试，但存在两个缺口：
  ① 没有统一入口，且有人新建门禁时只收了 3/7 个守卫 —— 本测试锁死清单一致；
  ② 守卫本身可能变摆设（§0.3 曾堆到 71 KB 无人发现）—— 本测试用合成违规输入
     验证守卫确实 FAIL（大厂经验："经常被绕过的钩子就不该是钩子"）。

规范：docs/rules/README.md R7（规则必须可机器判定）。
"""
import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJ_PARENT = ROOT.parent
BASH = "bash"


def load_guard(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------- ① 门禁完整性：收录的守卫 == 实际存在的守卫 ----------

def test_gate_lists_only_real_guards():
    """门禁清单里的每个守卫都必须真实存在（防列了不存在的脚本）。"""
    listed = set(
        subprocess.run(
            [BASH, "scripts/check_all.sh", "--list"],
            cwd=ROOT, capture_output=True, text=True, check=True,
            encoding="utf-8", errors="replace",
        ).stdout.split()
    )
    actual = {p.name for p in (ROOT / "scripts").glob("check_*.py")}
    assert listed, "门禁清单为空 —— 收尾门禁形同虚设"
    assert listed <= actual, f"门禁列了不存在的守卫: {listed - actual}"


def test_team_gate_checks_both_sides_of_moves_and_branch_review(tmp_path):
    guard = load_guard("check_team_paths")
    guard.ROOT = tmp_path
    git = guard.git
    git("init", "-q")
    shared = tmp_path / "shared.md"
    shared.write_text("original")
    git("add", ".")
    git("-c", "user.name=test", "-c", "user.email=test@example.org",
        "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
    package = tmp_path / "traffic_rl_project/docs/reports/team/xmc/A4"
    package.mkdir(parents=True)
    target = package / "复图.py"
    shared.rename(target)
    git("add", "-A")
    assert list(guard.violations("xmc-dev", "--cached")) == ["shared.md"]
    git("restore", "--staged", "--worktree", "shared.md")
    assert not list(guard.violations("xmc-dev", "--cached"))
    for branch in ("zba-dev", "zba"):
        assert list(guard.violations(branch, "--cached")) == [
            target.relative_to(tmp_path).as_posix()
        ]
    git("-c", "user.name=test", "-c", "user.email=test@example.org",
        "-c", "commit.gpgsign=false", "commit", "-qm", "delivery")
    assert list(guard.violations("zba-dev", "HEAD~1...HEAD"))
    assert not list(guard.violations("xmc-dev", "HEAD~1...HEAD"))


def test_team_development_is_personal_but_not_algorithm_specific(tmp_path):
    guard = load_guard("check_team_paths")
    guard.ROOT = tmp_path
    guard.git("init", "-q")
    project = tmp_path / "traffic_rl_project"
    for owner in ("xmc", "zba", "xmc-other"):
        for path in ("mpc/model.py", "mappo/check.py", "configs/local.yaml",
                     "adapters/fleet.py", "tests/test_interface.py"):
            file = project / "tools/team" / owner / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("fixture")
    shared = project / "src/environments/train_fleet_env.py"
    shared.parent.mkdir(parents=True)
    shared.write_text("fixture")
    guard.git("add", ".")
    for branch, owner in (("xmc-dev", "xmc"), ("zba-dev", "zba"), ("zba", "zba")):
        blocked = set(guard.violations(branch, "--cached"))
        assert len(blocked) == 11
        assert shared.relative_to(tmp_path).as_posix() in blocked
        assert not any(f"/team/{owner}/" in path for path in blocked)


def test_specialized_checks_are_not_in_gate():
    """有参/已知 WARN 的专项检查不得进收尾门禁（否则门禁必 FAIL 被绕过）。"""
    listed = set(
        subprocess.run(
            [BASH, "scripts/check_all.sh", "--list"],
            cwd=ROOT, capture_output=True, text=True, check=True,
            encoding="utf-8", errors="replace",
        ).stdout.split()
    )
    assert "check_start_conditions.py" not in listed, "需 --experiment 的专项检查不应进收尾门禁"
    assert "check_env_cfg_effectiveness.py" not in listed, "有已知 WARN 的专项扫描不应进收尾门禁"


def test_gate_entry_exists_and_is_executable_as_bash():
    """门禁入口必须是可由 bash 调用的脚本（不是文档里的建议）。"""
    gate = ROOT / "scripts" / "check_all.sh"
    assert gate.is_file(), "收尾门禁入口 scripts/check_all.sh 不存在"
    r = subprocess.run(
        [BASH, "scripts/check_all.sh", "--list"], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    assert r.returncode == 0, f"门禁入口不可执行: {r.stderr}"


# ---------- ② 守卫有效性：合成违规必须被抓（防止摆设守卫） ----------

def test_pipeline_guard_catches_oversized_section(tmp_path):
    """§0.3 体量超阈值时必须 FAIL（历史：曾堆到 71 KB）。"""
    mod = load_guard("check_pipeline_status")
    bad = "### 0.1 在跑\n\n| 项 | 值 |\n|---|---|\n| 任务 | 无 |\n\n"
    bad += "### 0.2 执行顺序\n\n| 块 | 状态 | 指针 |\n|---|---|---|\n| W0 | 完成 | 见流水 |\n\n"
    bad += "### 0.3 挂起\n\n" + ("| 历史正文 | 触发 | 出处 |\n" * 400)
    bad += "\n### 0.4 决策遗留\n"
    fake = tmp_path / "PIPE_bad.md"
    fake.write_text(bad, encoding="utf-8")
    original = mod.PIPELINE
    try:
        mod.PIPELINE = fake
        errors = mod.check()
        assert isinstance(errors, list) and any("体量" in e for e in errors), (
            "守卫未能检出 §0.3 体量超标 —— 该守卫已失效"
        )
    finally:
        mod.PIPELINE = original


def test_pipeline_guard_catches_done_marker_without_pointer(tmp_path):
    """完成态流水滞留「现在」节（且非指针行）时必须 FAIL。"""
    mod = load_guard("check_pipeline_status")
    bad = (
        "### 0.1 在跑\n\n| 项 | 值 |\n|---|---|\n"
        "| 任务 | 第 12 投已收官，终局判决 UNSTABLE_DIRECTION |\n\n"
        "### 0.2 执行顺序\n\n| 块 | 状态 | 指针 |\n|---|---|---|\n| W0 | 完成 | 见流水 |\n\n"
        "### 0.3 挂起\n\n| 事项 | 触发 | 出处 |\n|---|---|---|\n| W5 | W4 通过 | 铁律 10 |\n\n"
        "### 0.4 决策遗留\n"
    )
    fake = tmp_path / "PIPE_done.md"
    fake.write_text(bad, encoding="utf-8")
    original = mod.PIPELINE
    try:
        mod.PIPELINE = fake
        errors = mod.check()
        assert isinstance(errors, list) and any("完成态流水" in e for e in errors), (
            "守卫未能检出完成态流水滞留 —— 该守卫已失效"
        )
    finally:
        mod.PIPELINE = original


def test_pipeline_guard_allows_pointer_line_mentioning_old_turn(tmp_path):
    """合法指针行提到旧投次不得误报（防守卫过严被绕过）。"""
    mod = load_guard("check_pipeline_status")
    good = (
        "### 0.1 在跑\n\n| 项 | 值 |\n|---|---|\n"
        "| 任务 | 无在跑项。第 12 投已收官，正文已迁至 PROGRESS |\n\n"
        "### 0.2 执行顺序\n\n| 块 | 状态 | 指针 |\n|---|---|---|\n| W0 | 完成 | 见流水 |\n\n"
        "### 0.3 挂起\n\n| 事项 | 触发 | 出处 |\n|---|---|---|\n| W5 | W4 通过 | 铁律 10 |\n\n"
        "### 0.4 决策遗留\n"
    )
    fake = tmp_path / "PIPE_good.md"
    fake.write_text(good, encoding="utf-8")
    original = mod.PIPELINE
    try:
        mod.PIPELINE = fake
        errors = mod.check()
        assert not any("完成态流水" in e for e in errors), (
            "守卫误报合法指针行 —— 过严的守卫会被团队绕过"
        )
    finally:
        mod.PIPELINE = original


def test_doc_hygiene_guard_catches_session_deixis_in_formal_doc(tmp_path):
    """正式文档含对话指称（"本次会话"）必须 FAIL（owner 2026-11-25 纠偏项）。"""
    mod = load_guard("check_doc_hygiene")
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "x.md").write_text("# 规则\n本次会话我们决定 A。\n", encoding="utf-8")
    original = mod.ERROR_GLOBS
    try:
        mod.ERROR_GLOBS = ("rules/*.md",)
        errors, _ = mod.check(tmp_path)
        assert errors and "ERROR" in errors[0], "守卫失效：未检出正式文档会话性字样"
    finally:
        mod.ERROR_GLOBS = original


def test_doc_hygiene_guard_allows_round_semantics(tmp_path):
    """"上一轮/本轮"在诊断语境指实验轮次，不得误报（守卫过严会被绕过）。"""
    mod = load_guard("check_doc_hygiene")
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "ok.md").write_text(
        "上一轮再制动被阻原因：准入前力过大。本轮未放开门槛。\n", encoding="utf-8"
    )
    original = mod.ERROR_GLOBS
    try:
        mod.ERROR_GLOBS = ("rules/*.md",)
        errors, _ = mod.check(tmp_path)
        assert errors == [], f"实验轮次语义被误报: {errors}"
    finally:
        mod.ERROR_GLOBS = original


def test_decisions_guard_catches_oversized_page_missing_link_and_duplicate(tmp_path):
    """决策分卷超 200KB、缺索引链接、跨卷重复 ADR 都必须 FAIL。"""
    mod = load_guard("check_decisions_pages")
    d = tmp_path / "docs/logs/decisions"
    d.mkdir(parents=True)
    (d / "DECISIONS.md").write_text(
        "# index\n[DECISIONS_2026-12.md](DECISIONS_2026-12.md)\n", encoding="utf-8"
    )
    page = d / "DECISIONS_2026-12.md"
    page.write_text("## ADR-001 a\n" + "x" * 200_001, encoding="utf-8")
    errs = mod.check(tmp_path)
    assert any("体量" in e and "DECISIONS_2026-12.md" in e for e in errs)
    extra = d / "DECISIONS_2026-11.md"
    extra.write_text("## ADR-002 b\n", encoding="utf-8")
    errs = mod.check(tmp_path)
    assert any("缺分卷链接" in e and "DECISIONS_2026-11.md" in e for e in errs)
    extra.write_text("## ADR-001 b\n", encoding="utf-8")
    (d / "DECISIONS.md").write_text(
        "# index\n[DECISIONS_2026-12.md](DECISIONS_2026-12.md)\n"
        "[DECISIONS_2026-11.md](DECISIONS_2026-11.md)\n",
        encoding="utf-8",
    )
    errs = mod.check(tmp_path)
    assert any("ADR-001 跨分卷重复" in e for e in errs)


# ---------- ③ 历史回归：真实状态必须合规 ----------

def test_real_pipeline_section_is_clean():
    """当前 PROJECT_PIPELINE §〇 必须是合规指针态（迁移后状态不回退）。"""
    mod = load_guard("check_pipeline_status")
    errors = mod.check()
    assert errors == [], f"§〇 状态回退: {errors}"


def test_real_formal_docs_have_no_session_deixis():
    """当前正式文档必须无会话性字样（ERROR 范围 0 处；logs/reports 的 WARN 不算）。"""
    mod = load_guard("check_doc_hygiene")
    errors, _ = mod.check()
    assert errors == [], f"正式文档会话性字样回退: {errors}"


def test_real_decisions_pages_are_compliant():
    """真实决策分卷须 ≤200KB、索引链接齐、不跨卷重复。"""
    mod = load_guard("check_decisions_pages")
    errors = mod.check()
    assert errors == [], f"决策分卷不合规: {errors}"
