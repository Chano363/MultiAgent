Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash -lc ""bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/cloud/poll_stage1_checkpoints.sh 47.115.212.163 stage1_s0_120ep_20261206""", 0, False
