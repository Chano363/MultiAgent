#!/usr/bin/env python3
"""决策记录分页体量守卫（docs/README.md 超阈值拆分规则的机器化）。

目的（失败模式）：`docs/logs/decisions/DECISIONS.md` 曾增长到约 642KB / 3060 行，
直到 owner 发现才拆分——因为旧收尾门禁只查 PROJECT_PIPELINE §〇 体量，不查决策分卷。
本守卫锁定：
  1. `DECISIONS.md` 索引页 ≤ 50KB；分卷 `DECISIONS_*.md` 每页 ≤ 200KB；
  2. 每个分卷都在索引页中有链接；
  3. 同一 ADR 编号不得跨分卷重复（防止拆分时复制两份）。

用法（traffic_rl_project 根目录）：
    python scripts/check_decisions_pages.py
退出码：0 = 合规；1 = 存在超限/漏索引/重复；2 = 目录缺失。
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELDIR = Path("docs") / "logs" / "decisions"
MAX_PAGE_BYTES = 200_000
MAX_INDEX_BYTES = 50_000
ADR_HEAD_RE = re.compile(r"^##\s+ADR-(\d+(?:\.\d+)?)\b", flags=re.M)
LINK_RE = re.compile(r"\]\((DECISIONS_[^)]+\.md)\)")


def check(root: Path = ROOT) -> list:
    decisions_dir = root / RELDIR
    index = decisions_dir / "DECISIONS.md"
    if not decisions_dir.is_dir() or not index.is_file():
        return [f"决策目录或索引缺失: {index}"]
    pages = sorted(decisions_dir.glob("DECISIONS*.md"))
    errors = []
    for p in pages:
        size = p.stat().st_size
        limit = MAX_INDEX_BYTES if p.name == "DECISIONS.md" else MAX_PAGE_BYTES
        if size > limit:
            errors.append(
                f"{p.name} 体量 {size} B > 上限 {limit} B；"
                "达到阈值前按时间拆分并在索引页登记"
            )
    index_text = index.read_text(encoding="utf-8")
    linked = set(LINK_RE.findall(index_text))
    page_names = {p.name for p in pages}
    for name in sorted(page_names - {"DECISIONS.md"}):
        if name not in linked:
            errors.append(f"索引页 DECISIONS.md 缺分卷链接: {name}")
    for name in sorted(linked):
        if name not in page_names:
            errors.append(f"索引页 DECISIONS.md 链接指向不存在的分卷: {name}")
    seen = {}
    for p in pages:
        text = p.read_text(encoding="utf-8")
        for m in ADR_HEAD_RE.finditer(text):
            seen.setdefault(m.group(1), []).append(p.name)
    for adr, where in sorted(seen.items()):
        if len(where) > 1:
            errors.append(f"ADR-{adr} 跨分卷重复: {', '.join(where)}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    errors = check()
    if errors:
        print(f"[FAIL] 决策记录分页不合规 {len(errors)} 项:")
        for e in errors[:30]:
            print(f"  - {e}")
        return 1
    pages = sorted((ROOT / RELDIR).glob("DECISIONS*.md"))
    largest = max((p.stat().st_size, p.name) for p in pages)
    print(
        f"[OK] 决策记录分页合规（{len(pages)} 卷，最大 {largest[0]} B / {largest[1]} "
        f"≤ {MAX_PAGE_BYTES} B；索引 { (ROOT / RELDIR / 'DECISIONS.md').stat().st_size } B）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
