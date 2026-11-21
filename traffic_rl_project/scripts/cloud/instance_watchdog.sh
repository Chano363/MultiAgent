#!/usr/bin/env bash
# 实例侧看护：只做"防止实例开着空转计费"这一件事。
#
# 三种结局（对应 AGENTS.md「云实例纪律」第 3 条）：
#   A) 心跳超时（进程在但 heartbeat.txt 不更新）→ 杀训练 + 写 DEAD 标记 + 关机
#   B) 训练进程消失但已有 exit_code.txt（正常/异常退出）→ 等本地回传标记（有界）→ 关机
#      ⚠️【2026-11-21 §19.75】**B 分支停机前必须先确认"应评估的整程快评都已跑完"**：
#         训练一结束 `exit_code.txt` 就出现，而**整程快评要 20–24 min** ⇒ 若只看
#         `.pull_done`（本地 closer 回传后才写），GRACE_S(默认 900s=15min) 会**先于**
#         快评完成而超时停机 ⇒ **末集快评被杀掉、读数永久丢失**。
#         实测事故：第 12 投对照侧训练 22:5x 结束 ⇒ 23:0x 实例被停 ⇒ ep4 快评从未启动。
#         ⚠️ 这是同一个坑的**第三个入口**：① 看护脚本退出太早(§19.64 已修)
#            ② 本地 closer 停机判据与快评无关(§19.73 已修) ③ **本 watchdog 的 GRACE 超时**
#         ⇒ 三处必须都修，只修一处不够。
#   C) 训练进程消失且无 exit_code.txt（被外部杀）→ 写 DEAD 标记 + 关机
#
# 关机两级（2026-11-18 服务器端 closer 增强，一手依据见 docs/CLOSER_SERVER_SIDE_ASSESSMENT.md）：
#   第一道 = 实例内 API 自停机 self_stop_ecs.sh（RAM 角色免 AK，StopInstance --StoppedMode
#            StopCharging）→ 实例自己完成"停费"，不依赖本地 Windows 在线。
#   第二道 = 本地 closer API 停机（2026-11-18 ep10 实弹修订：原来是 OS poweroff，
#            但按量实例 OS 关机不停费，且 ssh 一断 closer 就读不到 BREAK_LINE/exit_code/
#            DEAD 标记，只能空等到 deadline = 数小时白烧。三结局里训练已杀/已退出，
#            无失控进程需要 poweroff 止血）。本地 closer 带 --abort-glob 是 G1 第 6 问硬闸。
# 三种结局判据（心跳超时/进程退出/无退出码）完全不变——只换执行方式，不引入新误杀面。
set -uo pipefail

RESULTS=""; PID=""; RUN_TAG=""; STALE_S=1800; GRACE_S=900; LEDGER=/dev/null
# 【2026-11-21 §19.75】整程快评还在跑时的等待上限（秒）——必须 > 单次整程快评墙钟(20–24 min)
QUICK_EVAL_WAIT_S=${QUICK_EVAL_WAIT_S:-3600}
SELF_STOP="${SELF_STOP_SCRIPT:-/root/traffic_rl_project/scripts/cloud/self_stop_ecs.sh}"
while [ $# -gt 0 ]; do
  case "$1" in
    --results-dir) RESULTS="$2"; shift 2;;
    --run-tag) RUN_TAG="$2"; shift 2;;
    --train-pid) PID="$2"; shift 2;;
    --stale-s) STALE_S="$2"; shift 2;;
    --grace-s) GRACE_S="$2"; shift 2;;
    --quick-eval-wait-s) QUICK_EVAL_WAIT_S="$2"; shift 2;;
    --ledger) LEDGER="$2"; shift 2;;
    *) echo "未知参数 $1"; exit 2;;
  esac
done
[ -n "$RESULTS" ] && [ -n "$PID" ] || { echo "缺 --results-dir/--train-pid"; exit 2; }

HB="$RESULTS/heartbeat.txt"
log() { echo "$(date -Is) $*" | tee -a "$LEDGER"; }
quick_eval_pending() {
  """返回"整程快评尚未全部完成"的说明；已完成返回空串。

  ⚠️【2026-11-21 §19.75】与本地 closer 的判据**同源同逻辑**（§19.73）：
     应评估集号 = {EVERY, 2·EVERY, …} ∩ [1, 最终集数]
       EVERY      ← 快评看护日志 `watch_start … every=N`
       最终集数   ← 训练历史 CSV 最后一行 episode
       已完成集号 ← `.quick_eval_done`（每行一个）
     ⚠️ 不能只判"标记非空"：事故现场标记里已有 ep2，只判非空仍会丢 ep4。
  """
  [ -n "${RUN_TAG:-}" ] || return 0
  local root="/root/traffic_rl_project"
  local qlog="$root/outputs/logs/cloud/quick_eval_${RUN_TAG}.log"
  local every last
  every=$(grep -oE 'every=[0-9]+' "$qlog" 2>/dev/null | tail -1 | cut -d= -f2)
  last=$(tail -1 "$RESULTS"/train_history_*_seed0.csv 2>/dev/null | cut -d, -f1)
  [ -n "$every" ] && [ -n "$last" ] || return 0
  case "$every$last" in (*[!0-9]*) return 0;; esac
  [ "$every" -gt 0 ] && [ "$last" -gt 0 ] || return 0
  local done_list missing
  done_list=$(cat "$RESULTS/.quick_eval_done" 2>/dev/null | tr -d '
' | sed 's/$/,/')
  missing=""
  local e
  for ((e=every; e<=last; e+=every)); do
    case ",$done_list," in
      *",$e,"*) : ;;
      *) missing="$missing $e" ;;
    esac
  done
  if [ -n "$missing" ]; then
    echo "整程快评未完成（应评估集:$missing；EVERY=$every 最终集=$last 已完成:$done_list）"
    return 0
  fi
  return 1
}

poweroff_now() {
  local reason="${1:-watchdog}"
  log "shutdown_requested reason=$reason"
  sync
  # 第一道：实例内 API 自停机（RAM 角色免 AK，StopInstance --StoppedMode StopCharging）。
  # 成功 = 已确认 Stopped+StopCharging = 已停费，无需 OS poweroff，也不必等本地。
  if [ -f "$SELF_STOP" ] && bash "$SELF_STOP" "$reason" >>"$LEDGER" 2>&1; then
    log "self_stop_verified reason=$reason：实例已 API 停机并复核 StopCharging"
    return 0
  fi
  # 【2026-11-18 ep10 实弹补】不再 OS poweroff：按量实例 OS 关机不停费，且 ssh 断后
  # 本地 closer 读不到 BREAK_LINE/exit_code/DEAD 标记，只能空等到 deadline（数小时白烧）。
  # 三结局里训练进程已被杀/已退出，没有失控进程要止血；保持 OS 存活让 closer 读标记 →
  # API stop + StopCharging 复核（SERVER_OPS 铁律 12 四道触发）。
  log "self_stop_unavailable reason=$reason → 等本地 closer API 停机（不 OS poweroff，保 ssh 可读标记）"
  return 1
}

log "watchdog_start pid=$PID stale=${STALE_S}s grace=${GRACE_S}s"

while true; do
  # A) 心跳超时
  if [ -f "$HB" ]; then
    AGE=$(( $(date +%s) - $(stat -c %Y "$HB") ))
    if [ "$AGE" -gt "$STALE_S" ]; then
      log "DEAD_HEARTBEAT age=${AGE}s"
      echo "DEAD_HEARTBEAT age=${AGE}s at $(date -Is)" \
        > "$RESULTS/DEAD_$(date +%Y%m%d_%H%M%S).txt"
      kill -TERM "$PID" 2>/dev/null
      sleep 20
      kill -KILL "$PID" 2>/dev/null
      poweroff_now "DEAD_HEARTBEAT"
      exit 0
    fi
  fi

  # B/C) 进程消失
  if ! kill -0 "$PID" 2>/dev/null; then
    if [ -f "$RESULTS/exit_code.txt" ]; then
      RC=$(tr -d '\r\n' < "$RESULTS/exit_code.txt")
      log "train_exit rc=$RC：等本地回传（上限 ${GRACE_S}s）"
      WAITED=0
      # ⚠️【2026-11-21 §19.75】等待上限随"整程快评是否还在跑"动态调整：
      #   整程快评需 20–24 min > GRACE_S(900s=15min) ⇒ 若按固定上限，必在快评完成前停机。
      #   ⇒ 快评未完成时，把上限放宽到 QUICK_EVAL_WAIT_S（默认 3600s = 1h，足够任何整程快评），
      #     并在每轮日志里说明在等什么；**破线（BREAK_LINE）与 DEAD 标记仍立即停机**。
      WAIT_CAP=$GRACE_S
      while [ "$WAITED" -lt "$WAIT_CAP" ]; do
        [ -f "$RESULTS/.pull_done" ] && { log "pull_done 已到，立即关机"; break; }
        QMSG=$(quick_eval_pending || true)
        if [ -n "$QMSG" ]; then
          if [ "$WAIT_CAP" -lt "$QUICK_EVAL_WAIT_S" ]; then
            WAIT_CAP=$QUICK_EVAL_WAIT_S
            log "快评未完成（$QMSG）⇒ 等待上限放宽到 ${WAIT_CAP}s"
          fi
        fi
        sleep 30; WAITED=$((WAITED + 30))
      done
      [ -f "$RESULTS/.pull_done" ] || log "PULL_GRACE_TIMEOUT ${WAIT_CAP}s：产物仍在实例磁盘上，先关机止血"
      poweroff_now "train_exit_rc_${RC}"
    else
      log "DEAD_NO_EXIT_CODE"
      echo "DEAD_NO_EXIT_CODE at $(date -Is)" \
        > "$RESULTS/DEAD_$(date +%Y%m%d_%H%M%S).txt"
      poweroff_now "DEAD_NO_EXIT_CODE"
    fi
    exit 0
  fi
  sleep 60
done
