Option Explicit
Dim sh, tag, mode, check
If WScript.Arguments.Count < 1 Or WScript.Arguments.Count > 2 Then WScript.Quit 2
tag = WScript.Arguments(0)
mode = "run"
If WScript.Arguments.Count = 2 Then mode = WScript.Arguments(1)
If mode <> "run" And mode <> "resume" Then WScript.Quit 2
' Supported tags: handoff_traction_s2_YYYYMMDD_HHMMSS or handoff_wbc_s2_YYYYMMDD_HHMMSS
Set check = New RegExp
check.Pattern = "^(handoff_traction_s2|handoff_wbc_s2)_[0-9]{8}_[0-9]{6}$"
If Not check.Test(tag) Then WScript.Quit 2
Set sh = CreateObject("WScript.Shell")
If mode = "resume" Then
    sh.Run "wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project -e /home/chano/miniconda3/envs/traffic_rl/bin/python -u scripts/local/handoff_pair.py resume " & tag, 0, False
Else
    sh.Run "wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project -e /home/chano/miniconda3/envs/traffic_rl/bin/python -u scripts/local/handoff_pair.py run " & tag, 0, False
End If
