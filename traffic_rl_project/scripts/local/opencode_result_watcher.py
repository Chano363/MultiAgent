"""Silent terminal-state watcher that wakes an OpenCode session exactly once.

This script is designed to run from Windows Task Scheduler every few minutes.
It stays silent while a training window is running, then posts one concise
prompt to the OpenCode session when FINISHED/FAILED appears. A state file in the
user's temp directory makes notification idempotent.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path


def _opencode_exe():
    candidates = []
    appdata = os.environ.get('APPDATA')
    if appdata:
        candidates.append(Path(appdata) / 'npm/node_modules/@opencode/cli/bin/opencode.exe')
        candidates.append(Path(appdata) / 'npm/opencode.cmd')
    found = shutil.which('opencode')
    if found:
        candidates.append(Path(found))
    for path in candidates:
        if path.is_file():
            return str(path)
    raise FileNotFoundError('opencode executable not found')


def _state_path(tag):
    base = Path(tempfile.gettempdir()) / 'opencode' / 'watchers'
    base.mkdir(parents=True, exist_ok=True)
    return base / f'{tag}.json'


def _log(state_dir, tag, message):
    line = f'{datetime.now(timezone.utc).isoformat()} {message}\n'
    with (state_dir / f'{tag}.log').open('a', encoding='utf-8') as f:
        f.write(line)


def _prompt_for(root):
    tag = root.name
    failed_path = root / 'FAILED'
    failed = failed_path.exists()
    finished = (root / 'FINISHED').exists()
    # Prefer FINISHED if both appear (closer/completion race): the supervisor
    # writes FINISHED only after verification succeeds.
    if finished:
        return (
            f'【自动复核唤醒 · {tag}】该训练窗口已 FINISHED。'
            '请立即核对 verification.json、summary.json、A1-E_vs_A1.json 及'
            ' A1/A1-E 的 eval/*.json、请求/门控/安全审计与产物完整性，'
            '先给用户简短结果汇报（单种子 pilot 不宣称收敛），并更新正式结果记录。'
            '随后按 PROJECT_PIPELINE §0.2 的预注册分流分析下一步'
            '（安全/完程失败即停；请求稀少另研探索；请求充分多被拒查门控；'
            '放行但无改善转信用分配诊断；稳定改善才申请独立种子复核并准备 P5）。'
            '若验收、安全门或产物不通过，停止并报告，不自动重启本窗口。'
            '若验收与安全通过，对分流给出的、已在 owner 既有授权和预注册范围内且'
            '无新增审批的下一步（离线诊断、机制实现/测试及已过 §0.8.2 的本地下一窗口）'
            '直接继续推进，不要仅因等待确认而停机；每一步都先核对对应 ADR、冻结边界、'
            '§0.8.2 与红线，且同一时刻最多 1 条训练。'
            '只有需要新的 owner 决策/审批（新增云实例或预算、正式长训/扩训、投稿、'
            '改变研究范围，或 ADR-122 标准 MPC/Standard MAPPO 基线实现——该项按 ADR-122 '
            '待 owner 确认）时才停下来请示。'
            '汇报末尾提醒用户：本轮全部训练已结束，可以重启以完成 C 盘页面文件移除与 E 盘页面文件切换。'
        )
    if failed:
        try:
            if time.time() - failed_path.stat().st_mtime < 180:
                return None
        except OSError:
            pass
        return (
            f'【自动复核唤醒 · {tag}】该训练窗口出现 FAILED（若同时有 STOP 一并读取）。'
            '请只读检查 FAILED/STOP、两臂 exit_code、ABORTED_BY_INTERRUPTION.txt、'
            'run.log 末尾和心跳时间，判断失败类型；不要改动冻结配置或训练代码。'
            '若属于可恢复中断（无 STOP、未触发 12 h 上限、非安全检查/冻结校验失败、'
            '存在完整 RL checkpoint），直接执行本标签的 '
            '`p3_ab_pair.ps1 -Tag <tag> -Mode resume` 自动续训并简短汇报，不必停在请示；'
            '若不可恢复（如 STOP、无 RL checkpoint、安全检查失败、BC 阶段中断），'
            '保留失败归档、不引用、不换标签自动重开，诊断原因并向用户简短汇报。'
        )
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--session', required=True)
    ap.add_argument('--task-name', default='')
    args = ap.parse_args()
    root = Path(args.root)
    if not root.is_dir():
        return 0
    state_dir = _state_path(root.name).parent
    state = _state_path(root.name)
    if state.is_file():
        return 0
    prompt = _prompt_for(root)
    if prompt is None:
        return 0
    payload = {'text': prompt, 'resume': True, 'delivery': 'queue'}
    exe = _opencode_exe()
    cmd = [exe, 'api', 'post', f'/api/session/{args.session}/prompt',
           '--data', json.dumps(payload, ensure_ascii=False)]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding='utf-8',
            errors='replace', timeout=90)
    except Exception as exc:
        _log(state_dir, root.name, f'notify error: {exc!r}')
        return 1
    if result.returncode != 0:
        _log(state_dir, root.name,
             f'notify failed rc={result.returncode}: {result.stderr.strip()[:500]}')
        return 1
    state.write_text(json.dumps({
        'tag': root.name,
        'session': args.session,
        'notified_at': datetime.now(timezone.utc).isoformat(),
        'marker': 'FAILED' if (root / 'FAILED').exists() else 'FINISHED',
    }, ensure_ascii=False), encoding='utf-8')
    _log(state_dir, root.name, 'notified once via OpenCode API')
    if args.task_name:
        task_name = args.task_name
        if task_name.startswith('\\'):
            task_name = task_name[1:]
        subprocess.run(['schtasks.exe', '/Delete', '/TN', task_name, '/F'],
                       capture_output=True, text=True, timeout=30)
    return 0


if __name__ == '__main__':
    sys.exit(main())
