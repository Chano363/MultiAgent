' Hidden launcher for the same-window legacy-vs-optimised A/B measurement.
Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/probes/perf_ab_rollout.sh 2000", 0, False
