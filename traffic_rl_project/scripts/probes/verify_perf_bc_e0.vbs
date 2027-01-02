' Hidden launcher for the full-route bitwise verification run.
Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/probes/verify_perf_bc_e0.sh", 0, False
