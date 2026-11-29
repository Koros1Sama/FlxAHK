#Requires AutoHotkey v2.0
#SingleInstance Force

#Include *i C:\Program Files\AutoHotkey\UX\inc\EnableUIAccess.ahk
#Include *i C:\Program Files\AutoHotkey\UX\inc\ShellRun.ahk

; يفعّل ميزة UI Access الرسمية للنسخة v1 (AutoHotkeyU64_UIA.exe)
; ويحدّث مهمة الإقلاع FlxAHK_FastStartup باقتباس سليم ومسار مطبّع
; ويعيد تشغيل Flx.ahk بمستوى Medium + UIAccess (بدون وراثة Admin) عبر ShellRun.

ahkDir := RegRead("HKLM\SOFTWARE\AutoHotkey", "InstallDir", A_ProgramFiles "\AutoHotkey")
ahkDir := RTrim(ahkDir, "\")
baseExe := ahkDir "\AutoHotkeyU64.exe"
uiaExe := ahkDir "\AutoHotkeyU64_UIA.exe"

if !FileExist(baseExe) {
    MsgBox "لم يتم العثور على مفسر AutoHotkey v1 (64-bit) في:`n" baseExe, "FlxAHK UI Access", "Icon!"
    ExitApp 1
}

if !A_IsAdmin {
    q := Chr(34)
    try {
        Run "*RunAs " q A_AhkPath q " " q A_ScriptFullPath q
    } catch {
        ExitApp 1
    }
    ExitApp 0
}

try {
    needBuild := !FileExist(uiaExe) || (EnableUIAccess_Verify(uiaExe) != 0)
    if needBuild {
        ; إغلاق أي نسخة تعمل حالياً من AutoHotkeyU64_UIA.exe قبل النسخ لتفادي قفل الملف
        Loop 10 {
            pid := ProcessExist("AutoHotkeyU64_UIA.exe")
            if !pid
                break
            try ProcessClose pid
            Sleep 150
        }
        FileCopy baseExe, uiaExe, true
        EnableUIAccess(uiaExe)
        if (EnableUIAccess_Verify(uiaExe) != 0) {
            throw Error("فشل التحقق من التوقيع الرقمي لـ " uiaExe)
        }
    }
} catch as e {
    MsgBox "تعذّر تفعيل UI Access:`n" e.Message, "FlxAHK UI Access", "Icon!"
    ExitApp 1
}

; تطبيع مسار مجلد المشروع الرئيسي (بدون Scripts\..)
SplitPath A_ScriptDir, , &repoRoot
repoRoot := RTrim(repoRoot, "\")
flxScript := repoRoot "\Flx.ahk"

; إنشاء/تحديث مهمة الإقلاع السريع FlxAHK_FastStartup باستخدام Base64 -EncodedCommand لمنع سقوط الاقتباسات
psText := "$ErrorActionPreference='Stop';"
    . "$act=New-ScheduledTaskAction -Execute '" StrReplace(uiaExe, "'", "''") "' "
    . "-Argument '" Chr(34) StrReplace(flxScript, "'", "''") Chr(34) "' "
    . "-WorkingDirectory '" StrReplace(repoRoot, "'", "''") "';"
    . "$t=Get-ScheduledTask -TaskName 'FlxAHK_FastStartup' -EA SilentlyContinue;"
    . "if($t){Set-ScheduledTask -TaskName 'FlxAHK_FastStartup' -Action $act|Out-Null}"
    . "else{"
    . "$tr=New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME;"
    . "$st=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 4 -MultipleInstances IgnoreNew;"
    . "$pr=New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited;"
    . "Register-ScheduledTask -TaskName 'FlxAHK_FastStartup' -Action $act -Trigger $tr -Settings $st -Principal $pr -Force|Out-Null"
    . "}"

b64 := EncodeUtf16Base64(psText)
RunWait "powershell.exe -NoProfile -WindowStyle Hidden -EncodedCommand " b64, , "Hide"

; إغلاق أي نسخ قديمة من Flx.ahk / TextExpander.ahk قبل الإطلاق النظيف بمستوى Medium + UIAccess
DetectHiddenWindows true
for _, needle in ["Flx.ahk", "TextExpander.ahk"] {
    for hwnd in WinGetList("ahk_class AutoHotkey") {
        title := ""
        try title := WinGetTitle(hwnd)
        if InStr(title, needle)
            try WinClose(hwnd)
    }
}
Sleep 250

; تشغيل Flx.ahk عبر ShellRun (جلسة Explorer العادية -> Medium + UIAccess بدون Admin)
if FileExist(flxScript) {
    q := Chr(34)
    try {
        ShellRun(uiaExe, q flxScript q, repoRoot)
    } catch {
        RunWait "powershell.exe -NoProfile -WindowStyle Hidden -Command Start-ScheduledTask -TaskName 'FlxAHK_FastStartup'", , "Hide"
    }
}

MsgBox "تم تفعيل وضع UI Access بنجاح!`nيعمل FlxAHK وموسّع النصوص الآن بمستوى Medium + UIAccess داخل مدير المهام والنوافذ الإدارية.", "FlxAHK", "Iconi T4"
ExitApp 0

EncodeUtf16Base64(str) {
    bytes := StrPut(str, "UTF-16") - 2
    buf := Buffer(bytes, 0)
    StrPut(str, buf, "UTF-16")
    outLen := 0
    DllCall("Crypt32\CryptBinaryToStringW", "Ptr", buf, "UInt", bytes, "UInt", 0x40000001, "Ptr", 0, "UInt*", &outLen)
    outBuf := Buffer(outLen * 2, 0)
    DllCall("Crypt32\CryptBinaryToStringW", "Ptr", buf, "UInt", bytes, "UInt", 0x40000001, "Ptr", outBuf, "UInt*", &outLen)
    return StrGet(outBuf, "UTF-16")
}
