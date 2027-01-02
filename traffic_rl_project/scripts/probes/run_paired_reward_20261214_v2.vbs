' Hidden launcher for the optimised-code rerun of the s1/s2/s4 paired batch.
' Directory/log are fresh (paired_reward_20261214_s124_v2); BC is reused and its
' bitwise equivalence is verified by the full-route bc_e0 check.
Set sh = CreateObject("WScript.Shell")
mode = ""
If WScript.Arguments.Count = 1 Then
    If WScript.Arguments(0) <> "extend2" Then WScript.Quit 2
    mode = " extend2"
End If
sh.Run "wsl.exe -e bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/probes/run_paired_reward_20261214.sh" & mode, 0, False
