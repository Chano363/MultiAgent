Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash -lc ""bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/local/run_mpc_dyngap_local.sh""", 0, False
