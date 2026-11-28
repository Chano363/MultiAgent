#!/usr/bin/env python3
"""PROJECT_PIPELINE.md §〇 状态节体量守卫（机器守卫，不靠人记得迁流水）。

目的（失败模式）：§〇 定位 =「全项目唯一『现在』，只有这一节描述现在，
过程流水 append-only 写到 logs/progress/PROGRESS_YYYY-MM.md，本文档不再承载流水正文」。
历史上每投终止时把结论/读数/归因直接追加进 0.1/0.2/0.3 的格子，从未迁出，
导致 §0.3 单节膨胀到 71 KB，违反自己的定位却无人拦截。

本脚本只做机械判定，不读内容对错：
  1. §0.1/§0.2/§0.3 每节字节数 > 阈值 ⇒ ERROR（完成态正文应已迁走）
  2. 这些节内出现「完成态关键词 + 具体投次」⇒ ERROR（流水未迁）
  3. 表格里出现「只有 1 列的行」（正文挤进一个单元格）⇒ ERROR（畸形行）

用法（traffic_rl_project 根目录）：
    python scripts/check_pipeline_status.py
退出码：0 = 合规；1 = §〇 有违规；2 = 文件缺失/结构异常。

同类先例：check_agents_links.py（引用卫生）、check_outputs_layout.py（产物布局）。
"""
import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "docs" / "PROJECT_PIPELINE.md"

# 每节体量上限（字节）。2026-11-26 清理后实测：0.1≈0.6KB / 0.2≈2.0KB / 0.3≈3.0KB /
# 0.4≈1.4KB / 0.5≈4.8KB / 0.6≈8.2KB / 0.7≈2.0KB / 0.8≈6.9KB。留 ~2 倍余量。
# 超过即认为「描述性 / 防御性正文」又堆回来了（0.4 = ADR 转述、0.6/0.8 = 已结过程叙述）。
SECTION_LIMITS = {
    "0.1": 5000, "0.2": 7000, "0.3": 5000,
    "0.4": 3000, "0.5": 8000, "0.6": 14000, "0.7": 4500, "0.8": 12000,
}

# §0.4 是「一行一 ADR 待办 + 指针」，单行过长即是在转述 ADR 正文（owner 2026-11-26 口径）。
ROW_LIMITS = {"0.4": 220}

# 完成态关键词：这些词 + 具体投次/日期出现在「现在」节 = 流水没迁。
DONE_MARKERS = ["已收官", "已止损", "终局判决", "已判负", "已否决", "已证伪", "已关闭", "已判定"]
TURN_MARKERS = ["第 \\d+ 投", "w\\d+_", "^20\\d\\d-\\d\\d"]


def get_sections(text: str):
    """返回 {节号: 正文}；按 ### 0.x 标题切分。"""
    parts = re.split(r"^### (0\.\d)[^\n]*$", text, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def check():
    errors = []
    if not PIPELINE.exists():
        print(f"[ERROR] 文件不存在: {PIPELINE}")
        return 2
    text = PIPELINE.read_text(encoding="utf-8")
    sections = get_sections(text)
    for key in SECTION_LIMITS:
        if key not in sections:
            errors.append(f"§{key} 缺失（标题格式应为 '### 0.x ...'）")
            continue
        body = sections[key]
        size = len(body.encode("utf-8"))
        if size > SECTION_LIMITS[key]:
            errors.append(f"§{key} 体量 {size} B > 上限 {SECTION_LIMITS[key]} B —— 完成态正文应迁至 logs/progress/")
        for line in body.splitlines():
            # 指针行（含"已迁至/去向/见 PROGRESS"）提到旧投次是合法的，跳过
            is_pointer = any(t in line for t in ("已迁至", "已原样迁", "去向", "见 `PROGRESS", "见 `docs/logs/progress", "→ `PROGRESS", "正文已迁"))
            if not is_pointer and any(m in line for m in DONE_MARKERS) and any(
                re.search(p, line) for p in TURN_MARKERS
            ):
                errors.append(f"§{key} 含完成态流水: {line[:60]}…")
            if line.startswith("|") and line.count("|") < 3:
                errors.append(f"§{key} 畸形表格行（单列）: {line[:60]}…")
    return errors


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.parse_args()
    errors = check()
    if isinstance(errors, int):
        return errors
    if errors:
        print(f"[FAIL] PROJECT_PIPELINE §〇 状态节违规 {len(errors)} 项:")
        for e in errors[:30]:
            print(f"  - {e}")
        if len(errors) > 30:
            print(f"  … 另 {len(errors)-30} 项")
        return 1
    print("[OK] PROJECT_PIPELINE §〇 体量与流水合规（0.1/0.2/0.3 均为指针态）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
