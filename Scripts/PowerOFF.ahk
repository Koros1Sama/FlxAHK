#NoEnv
#SingleInstance Force
SetBatchLines, -1

Sleep, 50

isSilent := false
for _, arg in A_Args {
    argLow := Format("{:L}", Trim(arg))
    if (argLow = "--silent" || argLow = "/silent" || argLow = "--force" || argLow = "/force") {
        isSilent := true
        break
    }
}

; محاولة إغلاق البرامج والنوافذ المفتوحة بلطف وبالتوازي (بدون إغلاق Flx أو سطح المهام)
WinGet, idList, List
targetIDs := []
Loop, %idList%
{
    thisID := idList%A_Index%
    WinGetClass, winClass, ahk_id %thisID%
    WinGet, thisPID, PID, ahk_id %thisID%

    ; استثناء سطح المكتب وشريط المهام ونوافذ النظام ونوافذ AutoHotkey/Flx
    if (thisPID = A_ScriptPID
        || winClass = "WorkerW" || winClass = "Progman"
        || winClass = "Shell_TrayWnd" || winClass = "Shell_SecondaryTrayWnd"
        || winClass = "Windows.UI.Core.CoreWindow"
        || winClass = "AutoHotkey" || winClass = "AutoHotkeyGUI")
        continue

    WinGetTitle, winTitle, ahk_id %thisID%
    if (winTitle = "")
        continue

    targetIDs.Push(thisID)
}

for _, thisID in targetIDs {
    PostMessage, 0x0010, 0, 0,, ahk_id %thisID%  ; WM_CLOSE غير معطّل
}
if (targetIDs.Length() > 0)
    Sleep, % isSilent ? 2500 : 450

if (isSilent) {
    ; إطفاء إجباري نظيف بعد مهلة الإغلاق اللطيف حتى لا تمنع نوافذ الحفظ المعلّقة (مثل Notepad Save As) إيقاف التشغيل
    Shutdown, 5  ; 1 (Shutdown) + 4 (Force)
    Sleep, 3000
    Run, shutdown.exe /s /f /t 0,, Hide
    ExitApp
}

; سؤال تأكيدي نهائي قبل إيقاف التشغيل الفعلي
; 262180 = 4 (Yes/No) + 32 (Question icon) + 262144 (Always On Top)
MsgBox, 262180, إيقاف التشغيل, هل أنت متأكد من إيقاف تشغيل الكمبيوتر؟

IfMsgBox, Yes
{
    ; إيقاف تشغيل نظيف
    Shutdown, 1
}

ExitApp
