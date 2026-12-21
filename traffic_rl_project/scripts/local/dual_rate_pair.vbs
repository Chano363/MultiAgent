Option Explicit
' Dual-rate E4 local launcher inside WSL (draft, not registered by repo state).
' Usage: wscript.exe dual_rate_pair.vbs <tag> <run|resume> <collect|fit|bc_eval|full>
Dim sh, fso, scriptDir, project, python, tag, mode, stopAfter, check, cmd, rc
If WScript.Arguments.Count <> 3 Then WScript.Quit 2
tag = WScript.Arguments(0)
mode = LCase(WScript.Arguments(1))
stopAfter = LCase(WScript.Arguments(2))
If mode <> "run" And mode <> "resume" Then WScript.Quit 2
If stopAfter <> "collect" And stopAfter <> "fit" And stopAfter <> "bc_eval" And stopAfter <> "full" Then WScript.Quit 2
' Dual-rate E4 pair tags: dual_rate_e_pair_s2_YYYYMMDD_HHMMSS (draft, not registered)
Set check = New RegExp
check.Pattern = "^dual_rate_e_pair_s2_[0-9]{8}_[0-9]{6}$"
If Not check.Test(tag) Then WScript.Quit 2
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
project = fso.GetParentFolderName(fso.GetParentFolderName(scriptDir))
If Not fso.FolderExists(project) Then WScript.Quit 2
Set sh = CreateObject("WScript.Shell")
python = sh.Environment("PROCESS")("DUAL_RATE_WSL_PYTHON")
If IsEmpty(python) Or python = "" Then python = "/home/chano/miniconda3/envs/traffic_rl/bin/python"
cmd = "wsl.exe --cd " & Quote(project) & " -e " & Quote(python) & _
      " -u scripts/local/dual_rate_pair.py " & mode & " " & tag & _
      " --stop-after " & stopAfter
rc = sh.Run(cmd, 0, True)
WScript.Quit rc

Function Quote(value)
    Quote = """" & Replace(value, """", "\""") & """"
End Function
