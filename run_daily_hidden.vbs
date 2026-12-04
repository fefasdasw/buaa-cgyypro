Dim fso, sh, d, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
d = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = d
cmd = "cmd.exe /c """ & d & "\run_daily.bat"""
sh.Run cmd, 0, False
