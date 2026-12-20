Option Explicit
Dim sh, tag, mode, check
If WScript.Arguments.Count < 1 Or WScript.Arguments.Count > 2 Then WScript.Quit 2
tag = WScript.Arguments(0)
mode = "run"
If WScript.Arguments.Count = 2 Then mode = WScript.Arguments(1)
If mode <> "run" And mode <> "resume" Then WScript.Quit 2
' Dual-rate E4 pair tags: dual_rate_e_pair_s2_YYYYMMDD_HHMMSS (draft, not registered)
Set check = New RegExp
check.Pattern = "^dual_rate_e_pair_s2_[0-9]{8}_[0-9]{6}$"
If Not check.Test(tag) Then WScript.Quit 2
Set sh = CreateObject("WScript.Shell")
Dim rc
If mode = "resume" Then
    rc = sh.Run("wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project -e /home/chano/miniconda3/envs/traffic_rl/bin/python -u scripts/local/dual_rate_pair.py resume " & tag, 0, True)
Else
    rc = sh.Run("wsl.exe --cd /mnt/d/Code/MultiAgent/traffic_rl_project -e /home/chano/miniconda3/envs/traffic_rl/bin/python -u scripts/local/dual_rate_pair.py run " & tag, 0, True)
End If
WScript.Quit rc
