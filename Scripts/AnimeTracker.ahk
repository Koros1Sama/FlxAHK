#NoEnv
#SingleInstance Off
SetWorkingDir %A_ScriptDir%
#Include %A_ScriptDir%\FlxUtils.ahk
; واجهة متابعة الأنمي (Python/PySide6) — تُفتح بلا نافذة أوامر
pyExe := Flx_FindPythonW()
if (pyExe = "")
    pyExe := "pythonw.exe"
q := Chr(34)
Run, % q pyExe q " " q A_ScriptDir "\AnimeTracker.py" q, %A_ScriptDir%
ExitApp
