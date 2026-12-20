Option Explicit
Dim sh, tag, mode, check
If WScript.Arguments.Count < 1 Or WScript.Arguments.Count > 2 Then WScript.Quit 2
tag = WScript.Arguments(0)
mode = "run"
If WScript.Arguments.Count = 2 Then mode = WScript.Arguments(1)
If mode <> "run" And mode <> "resume" Then WScript.Quit 2
Set check = New RegExp
check.Pattern = "^(p3_ab_pair_s2_|p3_ab_prior_s2_)[0-9]{8}_[0-9]{6}$"
If Not check.Test(tag) Then WScript.Quit 2
Set sh = CreateObject("WScript.Shell")
If mode = "resume" Then
    sh.Run "wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project -e /home/chano/miniconda3/envs/traffic_rl/bin/python -u scripts/local/p3_ab_pair.py resume " & tag, 0, False
Else
    sh.Run "wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project -e /home/chano/miniconda3/envs/traffic_rl/bin/python -u scripts/local/p3_ab_pair.py run " & tag, 0, False
End If
