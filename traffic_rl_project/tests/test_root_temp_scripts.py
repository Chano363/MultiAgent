"""根目录临时脚本守卫回归（2026-12-05）。

背景：临时脚本清理已发生过一次（2026-11-22 删 145 个），2026-12-05 根目录
又堆 34 个。把「根目录不得留 tmp_* 脚本/临时产物」锁进收尾门禁，并用本测试
验证守卫既能抓违规、又不误报已留档的 `tmp_envmode.txt` 证据。

规范：`docs/rules/README.md` 纪律 8（临时物即生即清）。
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "check_root_temp_scripts", ROOT / "scripts" / "check_root_temp_scripts.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)


def test_catches_root_tmp_script(tmp_path):
    """根目录出现 tmp_*.py 时必须报错。"""
    (tmp_path / "tmp_leftover.py").write_text("print('x')\n", encoding="utf-8")
    errors = _mod.check(tmp_path)
    assert errors and "tmp_leftover.py" in errors[0], "守卫失效：未检出根目录临时脚本"


def test_allows_tracked_evidence_txt(tmp_path):
    """tmp_envmode.txt 是 tracked 诊断证据，不得误报。"""
    (tmp_path / "tmp_envmode.txt").write_text("env.decompose='loco_notch'\n", encoding="utf-8")
    assert _mod.check(tmp_path) == [], "守卫误报：把诊断证据 txt 当成了临时脚本"


def test_allows_non_temp_files(tmp_path):
    """正常文件不得误报。"""
    (tmp_path / "README.md").write_text("# x\n", encoding="utf-8")
    (tmp_path / "run_training.py").write_text("", encoding="utf-8")
    assert _mod.check(tmp_path) == []


def test_real_root_is_clean():
    """当前项目根目录必须是清理后的合规态（防止再次堆积）。"""
    errors = _mod.check()
    assert errors == [], "根目录临时脚本回退：\n" + "\n".join(errors)
