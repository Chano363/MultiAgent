Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash -lc ""bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/cloud/poll_stage2_checkpoints.sh""", 0, False
