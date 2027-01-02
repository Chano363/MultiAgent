#!/usr/bin/env bash
# 收尾门禁：一次跑完全部机器守卫，任一 FAIL 即整体 FAIL（rules/README.md R7）。
# 用法（traffic_rl_project 根目录）：
#   bash scripts/check_all.sh           # 跑全部
#   bash scripts/check_all.sh --list    # 只列出守卫清单（供测试/审计用，不执行）
# 退出码：0 = 全绿（或 --list 成功）；1 = 至少一个守卫失败；2 = 脚本自身错误。
set -u
cd "$(dirname "$0")/.." || exit 2

# 无参、可无条件判定的收尾守卫——新增此类守卫必须同步加入此处，
# tests/test_gate_integrity.py 会校验"清单 ⊆ 实际脚本"且每个都 --help 可跑。
# 注意：check_env_cfg_effectiveness.py（扫全配置有已知 WARN，退出码 1 属历史态）
# 与 check_start_conditions.py（必须 --experiment 参数）是**专项检查**，不是收尾守卫，
# 不纳入本门禁——否则每次收尾必 FAIL，门禁会被绕过（大厂经验："常被绕过的钩子不该是钩子"）。
GUARDS="check_agents_links.py check_claim_ledger.py check_outputs_layout.py check_pipeline_status.py check_decisions_pages.py check_doc_hygiene.py check_root_temp_scripts.py check_team_paths.py"

if [ "${1:-}" = "--list" ]; then
    printf '%s\n' $GUARDS
    exit 0
fi

# 跨环境解析 Python（实测 2026-11-25）：
#   - Windows Git Bash 下 hook 用 D:/Anaconda/python.exe（AGENTS.md 约定）
#   - WSL 下该 Windows 路径不存在；裸 python3 缺 PyYAML，须用项目 conda env traffic_rl
# 两侧都必须能跑，否则一侧提交会被 rc=127 全拦——守卫自身失效比无守卫更糟
# （policy-as-code 教训：没验证过的门禁会拦合法操作、进而被绕过）。
_pick_py() {
    if [ -n "${PYTHON:-}" ]; then echo "$PYTHON"; return 0; fi
    if [ -f "D:/Anaconda/python.exe" ]; then echo "D:/Anaconda/python.exe"; return 0; fi
    for cand in "$HOME/miniconda3/envs/traffic_rl/bin/python" \
                "$HOME/anaconda3/envs/traffic_rl/bin/python" \
                "$(command -v python3 || true)" \
                "$(command -v python || true)"; do
        [ -n "$cand" ] && [ -x "$cand" ] && { echo "$cand"; return 0; }
    done
    return 1
}
PY="$(_pick_py)" || {
    echo "[GATE FAIL] 未找到可用 Python（Windows: D:/Anaconda/python.exe；WSL: conda env traffic_rl 或 python3）" >&2
    exit 2
}
rc=0
for guard in $GUARDS; do
    echo "===== $guard ====="
    PYTHONIOENCODING=utf-8 "$PY" "scripts/$guard"
    s=$?
    if [ "$s" -ne 0 ]; then
        echo "[GATE FAIL] $guard 退出码 $s"
        rc=1
    fi
done

if [ "$rc" -eq 0 ]; then
    echo "[GATE OK] 全部守卫通过（${GUARDS}）"
else
    echo "[GATE FAIL] 收尾门禁未通过，修正后重跑；不得在 FAIL 状态下继续。"
fi
exit "$rc"
