' Hidden launcher: keeps one wsl.exe session attached for the whole batch,
' so the WSL distro cannot reclaim the python children between arms.
Set sh = CreateObject("WScript.Shell")
mode = ""
If WScript.Arguments.Count = 1 Then
    If WScript.Arguments(0) <> "extend" And WScript.Arguments(0) <> "recover" Then WScript.Quit 2
    mode = " " & WScript.Arguments(0)
End If
sh.Run "wsl.exe -e bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/probes/run_paired_reward_20261214.sh" & mode, 0, False
