' Hidden launcher for the FINAL full-route bitwise verification build.
Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/probes/verify_perf_bc_e0_final.sh", 0, False
