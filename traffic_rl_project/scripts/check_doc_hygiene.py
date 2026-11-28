#!/usr/bin/env python3
"""正式文档会话性字样守卫（机器守卫，不靠人审记忆）。

失败模式（owner 2026-11-25 明确纠偏过）：agent 把对话性指称（"本次会话" /
"本会话"）写进正式文档——这类字样脱离会话后没有语义，读者无法回溯，
且把"会话内临时结论"冒充成"沉淀事实"。

口径（防误报，守卫过严会被绕过）：
  - 禁语只收**纯对话指称**：本次会话 / 本会话 / 本次对话 / 当前会话 / 当前对话。
    "上一轮 / 本轮 / 新对话"**不在禁语内**——诊断日志与复核报告里它们
    大量指**实验轮次**（如"上一轮再制动被阻"），一概禁会误报成灾。
  - ERROR 范围 = 高张力正式文档（rules / knowledge / 顶层导航与立论文档）。
  - WARN 范围 = docs 其余（logs / reports 等过程记录，append-only，不改史），
    只提示不计入退出码——否则门禁上线即 FAIL，必被绕过。

用法（traffic_rl_project 根目录）：
    python scripts/check_doc_hygiene.py
退出码：0 = 合规（含仅有 WARN）；1 = 正式文档有违规；2 = 扫描路径缺失。

同类先例：check_pipeline_status.py（体量）、check_agents_links.py（引用卫生）。
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 纯对话指称（含标点边界不算，正文出现即中）。刻意排除"上一轮/本轮"（实验轮次语义）。
BANNED_PATTERNS = ("本次会话", "本会话", "本次对话", "当前会话", "当前对话")

# ERROR 范围：相对 ROOT 的路径或 glob（docstring 里的清单 = 守卫自己的规范）。
ERROR_GLOBS = (
    "docs/rules/**/*.md",
    "docs/knowledge/**/*.md",
    "docs/PROJECT_PIPELINE.md",
    "docs/RESEARCH_POSITIONING.md",
    "docs/VALIDATION_BASELINE.md",
    "docs/REFERENCE_INDEX.md",
    "docs/README.md",
    "docs/TARGET_CONFERENCE.md",
    "docs/REPRODUCIBILITY.md",
    "AGENTS.md",
    "README.md",
)

# 其余 docs/**/*.md 归 WARN（过程记录，append-only）。
WARN_ROOT_GLOB = "docs/**/*.md"


def _scan_paths(root: Path, patterns) -> list:
    seen = set()
    for pat in patterns:
        for p in sorted(root.glob(pat)):
            if p.is_file() and p.suffix.lower() == ".md":
                seen.add(p.resolve())
    return sorted(seen)


def check(root: Path = ROOT):
    """返回 (errors, warns)。errors 非空 ⇒ 退出码 1。测试可注入临时 root。"""
    errors, warns = [], []
    error_files = {p.resolve() for p in _scan_paths(root, ERROR_GLOBS)}
    all_doc_files = set(_scan_paths(root, (WARN_ROOT_GLOB,))) | error_files

    for path in sorted(all_doc_files):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            errors.append(f"[READ-FAIL] {path}: {e}")
            continue
        rel = path.relative_to(root).as_posix()
        is_error_scope = path in error_files
        for lineno, line in enumerate(text.splitlines(), start=1):
            for pat in BANNED_PATTERNS:
                if pat in line:
                    msg = f"会话性字样「{pat}」"
                    snippet = line.strip()[:80]
                    if is_error_scope:
                        errors.append(f"[ERROR] {rel}:{lineno} {msg} ⇒ {snippet}")
                    else:
                        warns.append(f"[WARN] {rel}:{lineno} {msg} ⇒ {snippet}")
                    break  # 同一行命中多禁语只报一次
    return errors, warns


def main() -> int:
    parser = argparse.ArgumentParser(description="正式文档会话性字样守卫")
    parser.add_argument("--help-list", action="store_true", help="打印禁语清单与范围")
    args = parser.parse_args()
    if args.help_list:
        print("BANNED:", ", ".join(BANNED_PATTERNS))
        print("ERROR scope:", "; ".join(ERROR_GLOBS))
        print("WARN scope:", WARN_ROOT_GLOB, "（其余 docs）")
        return 0

    errors, warns = check()
    for w in warns:
        print(w)
    for e in errors:
        print(e)
    if errors:
        print(f"[DOC-HYGIENE FAIL] 正式文档存在会话性字样 {len(errors)} 处，"
              f"改为日期锚定表述（如「2026-11-25 会话真增量」）后重跑。")
        return 1
    print(f"[OK] 文档会话性字样合规（ERROR 范围 0 处；WARN {len(warns)} 处为过程记录，不计入）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
