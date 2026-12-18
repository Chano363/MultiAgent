Option Explicit
' Run a background command with no console window (WindowStyle 0).
' Usage: wscript.exe //B //Nologo hidden_task.vbs <exe> [arg1 ...]
Dim sh, cmd, i, a, q
If WScript.Arguments.Count < 1 Then WScript.Quit 2
cmd = ""
For i = 0 To WScript.Arguments.Count - 1
    a = WScript.Arguments(i)
    If InStr(a, " ") > 0 Or InStr(a, """") > 0 Or a = "" Then
        q = Replace(a, """", "\""")
        cmd = cmd & " """ & q & """"
    Else
        cmd = cmd & " " & a
    End If
Next
cmd = Mid(cmd, 2)
Set sh = CreateObject("WScript.Shell")
sh.Run cmd, 0, False
