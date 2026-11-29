#NoEnv
#SingleInstance Force
#Include %A_ScriptDir%\FlxUtils.ahk

; نلتقط النص المحدد مؤقتاً (مع حماية الطرفيات وتحرير مفاتيح التعديل) ثم نرجّع حافظة المستخدم كما كانت
sel := Flx_GrabSelection(0.3, false)

if (Trim(sel) = "")
    ExitApp

; نمرر النص عبر ملف مؤقت لتفادي مشاكل الاقتباس والأسطر الجديدة في سطر الأوامر
tmpFile := A_Temp "\FlxQR_" A_ScriptPID ".txt"
FileDelete, %tmpFile%
FileAppend, %sel%, %tmpFile%, UTF-8

pythonPath := Flx_FindPythonW()
if (pythonPath = "")
    pythonPath := "pythonw.exe"
; استخدام مسار ديناميكي بدلاً من مسار ثابت ليعمل السكربت حتى لو تغير مكان المجلد
scriptPath := A_ScriptDir "\qr_display.py"
q := Chr(34)
command := q pythonPath q " -u " q scriptPath q " --file " q tmpFile q

Run, %command%
ExitApp