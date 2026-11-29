#NoEnv
#SingleInstance Force
SetBatchLines, -1

WinGet, activePID, PID, A
if (!activePID || activePID = A_ScriptPID)
    ExitApp

WinGetClass, activeClass, A
WinGet, activeExe, ProcessName, A
StringLower, activeExeLower, activeExe

; حماية غلاف ويندوز (سطح المكتب / شريط المهام): لا نقتل explorer.exe كعملية كاملة أبداً
if (activeClass = "Progman" || activeClass = "WorkerW"
    || activeClass = "Shell_TrayWnd" || activeClass = "Shell_SecondaryTrayWnd"
    || activeClass = "Windows.UI.Core.CoreWindow") {
    ExitApp
}
if (activeExeLower = "explorer.exe") {
    WinClose, A
    WinWaitClose, A, , 0.4
    if (ErrorLevel)
        WinKill, A
    ExitApp
}

Process, Close, %activePID%
if (ErrorLevel) {
    Process, WaitClose, %activePID%, 0.4
    if (!ErrorLevel)
        ExitApp
}

; محاولة إغلاق قسرية عبر taskkill في حال فشل Process, Close أو تأخرت العملية
RunWait, taskkill /F /PID %activePID%, , Hide UseErrorLevel
Process, WaitClose, %activePID%, 0.5
if (ErrorLevel) {
    ; العملية تعمل بصلاحيات مسؤول — طلب تأكيد صريح قبل الإنهاء عبر UAC
    MsgBox, 4, FlxAHK — صلاحيات مرتفعة, تعذّر إغلاق (%activeExe%) بالصلاحيات العادية لأنها تعمل كمسؤول.`nهل تريد إنهاءها الآن بصلاحيات مسؤول (UAC)؟
    IfMsgBox, Yes
    {
        try {
            RunWait, *RunAs taskkill /F /PID %activePID%, , Hide UseErrorLevel
        }
    }
}
ExitApp
