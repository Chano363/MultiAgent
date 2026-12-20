Option Explicit
Dim sh, tag, check
If WScript.Arguments.Count <> 1 Then WScript.Quit 2
tag = WScript.Arguments(0)
Set check = New RegExp
check.Pattern = "^reward_abc_s2_[0-9]{8}_[0-9]{6}$"
If Not check.Test(tag) Then WScript.Quit 2
Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project -e /home/chano/miniconda3/envs/traffic_rl/bin/python -u scripts/local/reward_abc.py run " & tag, 0, False
