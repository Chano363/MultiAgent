Option Explicit
Dim sh, argv
Set sh = CreateObject("WScript.Shell")
If WScript.Arguments.Count <> 0 Then WScript.Quit 2
argv = "wscript.exe //B //Nologo ""D:\Code\MultiAgent\traffic_rl_project\scripts\local\stage1a_hidden.vbs"""
sh.Run argv, 0, False
