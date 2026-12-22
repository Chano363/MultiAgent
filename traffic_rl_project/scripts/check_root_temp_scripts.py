#!/usr/bin/env python3
"""项目根目录临时脚本守卫（R7 机制；2026-12-05 立）。

失败模式：临时脚本用后留在项目根。2026-11-22 已按同一纪律清理过 145 个，
2026-12-05 根目录又堆了 34 个 tmp_* 脚本与 1 个空文件 `=`。只靠人记得清理
必然复发，故把「根目录不得留临时脚本/临时产物」做成收尾门禁的一项。

规则：`docs/rules/README.md` 纪律 8
「临时物即生即清：临时脚本用后即删或移 outputs/，不留在根目录」。

口径（防误报，守卫过严会被绕过）：
  - 只查 `traffic_rl_project/` 根级普通文件，不递归；
  - 只查 `tmp_*` + 脚本/临时产物后缀（与 `.gitignore` 的 tmp 规则一致）；
  - `tmp_envmode.txt` 是 tracked 诊断证据（2026-11-22 清理时明确保留），
    `.txt` 不在扫描后缀内，故不会被误报；
  - outputs/ 布局另有 `check_outputs_layout.py`，本守卫不重复检查。

用法（traffic_rl_project 根目录）：
    python scripts/check_root_temp_scripts.py
退出码：0 = 合规；1 = 根目录残留临时脚本/产物；2 = 根目录缺失。

同类先例：check_outputs_layout.py（产物布局）、check_doc_hygiene.py（文档字样）。
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PREFIX = "tmp_"
# 与根 .gitignore 的 tmp 规则对齐；.txt 可能是诊断证据（如 tmp_envmode.txt），不收。
TEMP_SUFFIXES = {".py", ".sh", ".ps1", ".bat", ".cmd", ".vbs", ".pt", ".yaml", ".yml"}


def check(root: Path = ROOT) -> list:
    """返回违规描述列表；空列表 = 合规。测试可注入临时 root。"""
    if not root.is_dir():
        raise FileNotFoundError(f"根目录不存在: {root}")

    errors = []
    for path in sorted(root.iterdir()):
        if not path.is_file():
            continue
        if path.name.startswith(PREFIX) and path.suffix.lower() in TEMP_SUFFIXES:
            errors.append(
                f"根目录残留临时文件: {path.name}"
                f"（用后即删或移 outputs/，见 docs/rules/README.md 纪律 8）"
            )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="检查项目根目录是否残留 tmp_* 临时脚本/产物")
    parser.parse_args()

    try:
        errors = check()
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}")
        return 2

    for error in errors:
        print(f"[ERROR] {error}")
    if errors:
        print(f"[ROOT-TMP FAIL] 根目录残留 {len(errors)} 个临时文件；"
              f"删除或移到 outputs/ 后重跑。")
        return 1
    print("[OK] 根目录无 tmp_* 临时脚本/产物。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
