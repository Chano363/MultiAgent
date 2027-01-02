#!/usr/bin/env python3
"""Query OpenAI / Codex 5-hour and weekly rate limits.

Uses the local Codex app-server (``codex app-server --stdio``) and the
existing ``codex login`` session. It does not read or print API keys or
tokens, and it does not make a model request.

Usage:
    python .opencode/scripts/codex_quota.py
    python .opencode/scripts/codex_quota.py --json
    python .opencode/scripts/codex_quota.py --timeout 60
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def redact(text: str) -> str:
    """Remove token-like strings from error output."""
    text = re.sub(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+", "Bearer <redacted>", text)
    text = re.sub(r"sk-[A-Za-z0-9_-]{8,}", "sk-<redacted>", text)
    text = re.sub(r"eyJ[A-Za-z0-9._-]{20,}", "<jwt-redacted>", text)
    return text


class AppServer:
    def __init__(self, codex: str, timeout: float) -> None:
        self.timeout = timeout
        self.proc = subprocess.Popen(
            [codex, "app-server", "--stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=CREATE_NO_WINDOW,
        )
        self._out: queue.Queue[str | None] = queue.Queue()
        self._err: list[str] = []
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self) -> None:
        try:
            assert self.proc.stdout is not None
            for line in self.proc.stdout:
                self._out.put(line)
        finally:
            self._out.put(None)

    def _read_stderr(self) -> None:
        try:
            assert self.proc.stderr is not None
            for line in self.proc.stderr:
                self._err.append(line.rstrip())
                if len(self._err) > 20:
                    self._err.pop(0)
        except Exception:
            pass

    def send(self, message: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def recv(self, timeout: float | None = None) -> dict[str, Any] | None:
        deadline = time.monotonic() + (timeout if timeout is not None else self.timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                line = self._out.get(timeout=remaining)
            except queue.Empty:
                return None
            if line is None:
                return None
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return None

    def wait_for_id(self, request_id: int, timeout: float | None = None) -> dict[str, Any] | None:
        deadline = time.monotonic() + (timeout if timeout is not None else self.timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            message = self.recv(remaining)
            if message is None:
                return None
            if message.get("id") == request_id:
                return message
            # Ignore notifications and unrelated events.

    def stderr_tail(self, lines: int = 6) -> str:
        return redact("\n".join(self._err[-lines:]))

    def close(self) -> None:
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout=2)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def get_rate_limits(codex: str, timeout: float) -> dict[str, Any]:
    server = AppServer(codex, timeout)
    try:
        server.send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "clientInfo": {"name": "opencode-quota", "version": "1.0.0"},
                },
            }
        )
        init = server.wait_for_id(1)
        if init is None:
            detail = server.stderr_tail()
            raise RuntimeError(
                "Codex app-server 没有返回 initialize 响应。"
                + (f"\n{detail}" if detail else "")
            )
        if "error" in init:
            raise RuntimeError(f"initialize 失败: {init['error']}")

        server.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        server.send(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "account/rateLimits/read",
                "params": {},
            }
        )
        response = server.wait_for_id(2)
        if response is None:
            detail = server.stderr_tail()
            raise RuntimeError(
                "Codex app-server 没有返回额度数据。"
                + (f"\n{detail}" if detail else "")
            )
        if "error" in response:
            raise RuntimeError(f"读取额度失败: {response['error']}")
        result = response.get("result")
        if not isinstance(result, dict):
            raise RuntimeError("额度响应格式异常：缺少 result 对象。")
        return result
    finally:
        server.close()


def fmt_duration(minutes: int | None) -> str:
    if not minutes:
        return "?"
    minutes = int(minutes)
    if minutes % 10080 == 0:
        return f"{minutes // 10080} 周"
    if minutes % 1440 == 0:
        return f"{minutes // 1440} 天"
    if minutes % 60 == 0:
        return f"{minutes // 60} 小时"
    return f"{minutes} 分钟"


def window_label(kind: str, window: dict[str, Any] | None) -> str:
    minutes = window.get("windowDurationMins") if window else None
    if minutes and 295 <= int(minutes) <= 305:
        return "5 小时窗口"
    if minutes and 10020 <= int(minutes) <= 10140:
        return "每周窗口"
    prefix = "主" if kind == "primary" else "次"
    return f"{prefix}窗口（{fmt_duration(minutes)}）"


def fmt_reset(timestamp: Any) -> str:
    if not timestamp:
        return "未知"
    try:
        reset_at = datetime.fromtimestamp(int(timestamp)).astimezone()
    except Exception:
        return str(timestamp)
    now = datetime.now().astimezone()
    total = max(0, int((reset_at - now).total_seconds()))
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    if days:
        left = f"{days}d {hours}h"
    elif hours:
        left = f"{hours}h {minutes}m"
    else:
        left = f"{minutes}m"
    return f"{reset_at:%Y-%m-%d %H:%M:%S}（还剩 {left}）"


def window_line(kind: str, window: dict[str, Any] | None) -> str:
    if not window:
        return f"{window_label(kind, None)}: 不可用"
    used = int(window.get("usedPercent", 0))
    used = max(0, min(100, used))
    return (
        f"{window_label(kind, window)}: 已用 {used}% / 剩余 {100 - used}% / "
        f"重置 {fmt_reset(window.get('resetsAt'))}"
    )


def credits_line(snapshot: dict[str, Any]) -> str:
    credits = snapshot.get("credits") or {}
    if credits.get("unlimited"):
        return "credits: 无限"
    if credits.get("hasCredits"):
        return f"credits: {credits.get('balance', '?')}"
    return "credits: 0"


def print_snapshot(title: str, snapshot: dict[str, Any]) -> None:
    plan = snapshot.get("planType") or "unknown"
    print(f"{title}（plan: {plan}）")
    print(f"  {window_line('primary', snapshot.get('primary'))}")
    print(f"  {window_line('secondary', snapshot.get('secondary'))}")
    print(f"  {credits_line(snapshot)}")
    reached = snapshot.get("rateLimitReachedType")
    if reached:
        print(f"  警告: rateLimitReachedType={reached}")


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        blocked = {
            "accountid",
            "account_id",
            "access_token",
            "refresh_token",
            "id_token",
        }
        return {
            key: "<redacted>" if key.lower() in blocked else sanitize(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    return value


def _force_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass


def main() -> int:
    _force_utf8_output()
    parser = argparse.ArgumentParser(
        description="查询 OpenAI / Codex 5 小时与每周额度（使用本机 Codex 登录）"
    )
    parser.add_argument("--json", action="store_true", help="输出脱敏后的原始 JSON")
    parser.add_argument("--timeout", type=float, default=30.0, help="超时秒数，默认 30")
    parser.add_argument("--codex", default=None, help="codex 可执行文件路径")
    args = parser.parse_args()

    codex = args.codex or shutil.which("codex")
    if not codex:
        print(
            "找不到 codex 命令。请先安装 Codex CLI 并运行 `codex login`，"
            "或用 --codex 指定路径。",
            file=sys.stderr,
        )
        return 2
    if not Path(codex).exists():
        print(f"找不到指定的 codex 可执行文件: {codex}", file=sys.stderr)
        return 2

    try:
        result = get_rate_limits(codex, args.timeout)
    except Exception as exc:
        message = redact(str(exc))
        print(message, file=sys.stderr)
        lowered = message.lower()
        if any(token in lowered for token in ("token_expired", "auth", "login", "401", "unauthorized", "token")):
            print(
                "提示：Codex CLI 的登录已过期或失效。它与 OpenCode 里的 ChatGPT / GPT Plus "
                "登录是两套独立凭证——OpenCode 里模型能正常用，不代表 Codex CLI 的登录仍然有效。\n"
                "请运行 `codex login --device-auth`，按提示打开链接并输入一次性代码完成重登，然后重试本插件。",
                file=sys.stderr,
            )
        else:
            print("提示：检查 codex 安装、版本和 --codex 路径。", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(sanitize(result), ensure_ascii=False, indent=2))
        return 0

    main_snapshot = result.get("rateLimits")
    by_id = result.get("rateLimitsByLimitId") or {}

    if isinstance(main_snapshot, dict) and main_snapshot:
        print_snapshot("OpenAI / Codex 额度", main_snapshot)
    elif isinstance(by_id, dict) and by_id:
        for limit_id, snapshot in by_id.items():
            if isinstance(snapshot, dict):
                print_snapshot(f"OpenAI / Codex 额度 [{limit_id}]", snapshot)
    else:
        print("没有拿到 rateLimits。原始响应：")
        print(json.dumps(sanitize(result), ensure_ascii=False, indent=2)[:2000])
        return 0

    allowed = result.get("ordinaryUsageAllowed")
    if allowed is False:
        print("警告: 后端已禁止普通额度使用（ordinaryUsageAllowed=false）。")
    elif allowed is None:
        print("ordinaryUsageAllowed: 未知")

    reset_credits = result.get("rateLimitResetCredits") or {}
    count = reset_credits.get("availableCount")
    if count:
        print(f"重置券: {count}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
