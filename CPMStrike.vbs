Set sh = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
dir = fs.GetParentFolderName(WScript.ScriptFullName)
sh.Run "pythonw.exe """ & dir & "\scripts\d187_launcher_v2.py""", 0, False
