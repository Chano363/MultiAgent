Option Explicit
If WScript.Arguments.Count <> 0 Then WScript.Quit 2
Dim sh
Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project/outputs/logs/review/stage1a_earlystop_s2_20261226_161840/runtime -e /home/chano/miniconda3/envs/traffic_rl/bin/python -u scripts/local/stage1a_run.py --scheduled", 0, False
