#NoEnv
#SingleInstance Force
SetBatchLines, -1
CoordMode, Mouse, Screen

exePath := "C:\Program Files (x86)\Everything\Everything.exe"
if !FileExist(exePath) {
    exePath := "C:\Program Files\Everything\Everything.exe"
}

; 1. إذا كانت نافذة Everything هي النافذة النشطة حالياً، قم بتصغيرها فوراً (Toggle Down / ينزل)
WinGet, activeFullPath, ProcessPath, A
WinGet, activeID, ID, A
WinGetClass, activeClass, ahk_id %activeID%
if (activeFullPath = exePath || activeClass = "EVERYTHING" || WinActive("ahk_exe Everything.exe")) {
    WinMinimize, ahk_id %activeID%
    ExitApp
}

; 2. فحص ما إذا كان هناك نص محدد حالياً في النافذة النشطة
ClipSaved := ClipboardAll
Clipboard := ""

; تجنّب إرسال Ctrl+C داخل الطرفيات حتى لا يُرسل SIGINT للتطبيق الجاري
WinGet, activeExeName, ProcessName, A
StringLower, activeExeLower, activeExeName
isConsoleWin := (activeExeLower = "windowsterminal.exe" || activeExeLower = "cmd.exe"
    || activeExeLower = "powershell.exe" || activeExeLower = "pwsh.exe"
    || activeExeLower = "conemu64.exe" || activeExeLower = "conemu.exe"
    || activeExeLower = "mintty.exe" || activeExeLower = "wezterm-gui.exe"
    || activeExeLower = "alacritty.exe")

; تحرير أزرار التعديل وإرسال اختصار النسخ المناسب
if (isConsoleWin) {
    SendInput, {Blind}{Shift Up}{Alt Up}{LWin Up}{RWin Up}{Ctrl Down}{Insert}{Ctrl Up}
} else {
    SendInput, {Blind}{Shift Up}{Alt Up}{LWin Up}{RWin Up}{Ctrl Down}c{Ctrl Up}
}
ClipWait, 0.18, 0

rawText := Clipboard
Clipboard := ClipSaved
ClipSaved := ""

selText := Trim(rawText, " `t`r`n")

if (selText != "") {
    ; --- الحالة أ: يوجد نص مظلل -> فتحه في Everything مباشرة مع البحث ---
    if !FileExist(exePath) {
        MsgBox, 48, خطأ, لم يتم العثور على Everything.exe في:`n%exePath%
        ExitApp
    }

    ; استبدال الأسطر والمسافات الزائدة بمسافة واحدة
    selText := Trim(RegExReplace(selText, "[\r\n\t]+", " "))

    ; حد أقصى لطول البحث لمنع تجاوز حد سطر أوامر الويندوز
    if (StrLen(selText) > 300) {
        selText := SubStr(selText, 1, 300)
    }

    q := Chr(34)
    ; الهروب من علامات التنصيص وفق محلل سطر أوامر Everything
    cleanQuery := StrReplace(selText, q, q . q . q)

    cmdLine := q . exePath . q . " -search " . q . cleanQuery . q
    Flx_RunAsStandardUser(cmdLine)

    WinWait, ahk_class EVERYTHING, , 2.5
    if (!ErrorLevel) {
        WinGet, targetID, ID, ahk_class EVERYTHING
        WinGet, thisState, MinMax, ahk_id %targetID%
        if (thisState = -1)
            WinRestore, ahk_id %targetID%
        WinActivate, ahk_id %targetID%
    }
    ExitApp
}

; --- الحالة ب: لا يوجد نص مظلل -> تطبيق تقنية الإظهار / التنشيط ---
WinGet, targetID, ID, ahk_class EVERYTHING
if (!targetID)
    WinGet, targetID, ID, ahk_exe Everything.exe

if (targetID) {
    WinGet, thisState, MinMax, ahk_id %targetID%
    if (thisState = -1) {
        WinRestore, ahk_id %targetID%
    }
    WinActivate, ahk_id %targetID%
} else {
    if !FileExist(exePath) {
        MsgBox, 48, خطأ, لم يتم العثور على Everything.exe في:`n%exePath%
        ExitApp
    }
    q := Chr(34)
    cmdLine := q . exePath . q
    Flx_RunAsStandardUser(cmdLine)
    WinWait, ahk_class EVERYTHING, , 2.5
    if (!ErrorLevel) {
        WinActivate, ahk_class EVERYTHING
    }
}
ExitApp

#Include %A_ScriptDir%\Lib_DeElevate.ahk
