#!/usr/bin/env bash
# ADR-104 local long-run watchdog/closer (heartbeat + dead-run detection).
set -u
cd /mnt/d/Code/MultiAgent/traffic_rl_project || exit 90
STATE=outputs/logs/adr103/campaign_state.txt
HB=outputs/logs/adr103/watchdog_heartbeat.json

if [ -f outputs/logs/adr103/a_only.done ]; then
  printf '{"at":"%s","status":"done"}\n' "$(date -Iseconds)" > "$HB"
  exit 0
fi
if [ ! -f "$STATE" ]; then
  printf '{"at":"%s","status":"idle_no_campaign"}\n' "$(date -Iseconds)" > "$HB"
  exit 0
fi

cur=$(grep '^current=' "$STATE" | cut -d= -f2)
dir=$(grep '^dir=' "$STATE" | cut -d= -f2)
pid=$(pgrep -f 'run_training.py' | head -1 || true)
rows=0
if [ -n "${dir:-}" ]; then
  hist=$(ls "$dir"/train_history_*.csv "$dir"/results/train_history_*.csv 2>/dev/null | head -1 || true)
  if [ -n "${hist:-}" ]; then
    rows=$(wc -l < "$hist")
  fi
fi
if [ -n "${pid:-}" ]; then
  printf '{"at":"%s","status":"alive","current":"%s","pid":"%s","history_rows":%s}\n' \
    "$(date -Iseconds)" "$cur" "$pid" "$rows" > "$HB"
  exit 0
fi
if [ -n "${dir:-}" ] && [ ! -f "$dir/exit_code.txt" ]; then
  printf '{"at":"%s","status":"dead_no_exit_code","current":"%s","dir":"%s"}\n' \
    "$(date -Iseconds)" "$cur" "$dir" > "$HB"
  printf 'watchdog: run_training.py gone and %s/exit_code.txt missing at %s\n' \
    "$dir" "$(date -Iseconds)" > "$dir/DEAD_$(date +%Y%m%d_%H%M%S).txt"
  exit 1
fi
printf '{"at":"%s","status":"between_runs","current":"%s"}\n' \
  "$(date -Iseconds)" "$cur" > "$HB"
exit 0
