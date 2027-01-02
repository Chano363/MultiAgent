Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash -lc ""bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/launchers/paper/run_paper_bc_holdout.sh""", 0, False
