Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash -lc ""bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/launchers/stage2/run_stage2_probe.sh""", 0, False
