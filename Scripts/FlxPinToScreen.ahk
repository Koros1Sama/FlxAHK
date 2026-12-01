#NoEnv
#SingleInstance Force
#Persistent
SetBatchLines, -1
CoordMode, Mouse, Screen

; Enable Per-Monitor DPI Awareness v2 for 1:1 physical pixel precision
DllCall("SetThreadDpiAwarenessContext", "Ptr", -4, "Ptr")

#Include %A_ScriptDir%\Gdip.ahk
#Include %A_ScriptDir%\CyberCapsule.ahk
#Include %A_ScriptDir%\FlxUtils.ahk
#Include %A_ScriptDir%\FlxCaptureFX.ahk

OnExit("CleanUpPinExit")

global pToken := Gdip_Startup()
if (!pToken)
    ExitApp

global GOLD_ARGB := 0xFF38BDF8
global BORDER_COLOR := "38BDF8"
global BORDER_THICK := 2

; -------------------------------------------------------------
; 1. Switch to Precision Crosshair (DynamicCursor or Fallback)
; -------------------------------------------------------------
Process, Exist, DynamicCursor.exe
global g_DynamicCursorActive := ErrorLevel ? true : false

if (g_DynamicCursorActive) {
    Flx_NotifyDynamicCursor(5)
} else {
    Flx_SetAllSystemCursorsToCross()
}

; -------------------------------------------------------------
; 2. 4 Selection Border Windows (Transparent Interior + Excluded from Capture)
; -------------------------------------------------------------
global hB1, hB2, hB3, hB4
global hPinHUD, hPinHUDBord
Loop, 4 {
    Gui, SnipB%A_Index%:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhB%A_Index%
    Gui, SnipB%A_Index%:Color, %BORDER_COLOR%
    DllCall("SetWindowDisplayAffinity", "Ptr", hB%A_Index%, "UInt", 0x11)
}

Hotkey, *Esc, CancelPinSnip, On
Hotkey, *RButton, CancelPinSnip, On
Hotkey, *LButton, StartPinDrag, On
SetTimer, PinAutoTimeout, -30000

MouseGetPos, initCurX, initCurY
Flx_PlayActivationFX(initCurX, initCurY, GOLD_ARGB)
ShowPinHUD()
return

; -------------------------------------------------------------
; 3. Mouse Drag Selection Routine
; -------------------------------------------------------------
StartPinDrag:
    Gui, ActFx:Destroy
    HidePinHUD()
    Hotkey, *LButton, Off
    SetTimer, PinAutoTimeout, Off

    MouseGetPos, startX, startY

    Loop, 4 {
        Gui, SnipB%A_Index%:Show, x-100 y-100 w1 h1 NoActivate
    }

    lastW := 0, lastH := 0
    while (GetKeyState("LButton", "P")) {
        MouseGetPos, curX, curY

        rx := (startX < curX) ? startX : curX
        ry := (startY < curY) ? startY : curY
        rw := Abs(curX - startX)
        rh := Abs(curY - startY)

        if (rw > BORDER_THICK && rh > BORDER_THICK) {
            by := ry + rh - BORDER_THICK
            bx := rx + rw - BORDER_THICK

            hDWP := DllCall("BeginDeferWindowPos", "Int", 4, "Ptr")
            hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB1, "Ptr", 0, "Int", rx, "Int", ry, "Int", rw, "Int", BORDER_THICK, "UInt", 0x0250, "Ptr")
            hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB2, "Ptr", 0, "Int", rx, "Int", by, "Int", rw, "Int", BORDER_THICK, "UInt", 0x0250, "Ptr")
            hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB3, "Ptr", 0, "Int", rx, "Int", ry, "Int", BORDER_THICK, "Int", rh, "UInt", 0x0250, "Ptr")
            hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB4, "Ptr", 0, "Int", bx, "Int", ry, "Int", BORDER_THICK, "Int", rh, "UInt", 0x0250, "Ptr")
            DllCall("EndDeferWindowPos", "Ptr", hDWP)

            lastW := rw, lastH := rh
        }
        Sleep, 15
    }

    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }

    if (g_DynamicCursorActive) {
        Flx_NotifyDynamicCursor(-1)
    } else {
        Flx_RestoreAllSystemCursors()
    }

    if (lastW < 8 || lastH < 8) {
        ExitApp
    }

    if (g_DynamicCursorActive)
        Flx_SetDynamicCursorCaptureMode(1, 0)
    Sleep, 25
    pCrop := Gdip_BitmapFromScreen(rx "|" ry "|" lastW "|" lastH)
    if (g_DynamicCursorActive)
        Flx_SetDynamicCursorCaptureMode(0)
    if (!pCrop) {
        ShowCyberCapsule("خطأ في التثبيت", "تعذر التقاط المنطقة المحددة من الشاشة", "خطأ", "F43F5E", 2400)
        ExitApp
    }

    tempImg := A_Temp "\flx_pin_" A_TickCount ".png"
    FileDelete, %tempImg%
    Gdip_SaveBitmapToFile(pCrop, tempImg)
    Gdip_DisposeImage(pCrop)

    if (!FileExist(tempImg)) {
        ShowCyberCapsule("خطأ في التثبيت", "تعذر حفظ صورة القصاصة المؤقتة", "خطأ", "F43F5E", 2400)
        ExitApp
    }

    Flx_PlayCaptureShutterFX(rx, ry, lastW, lastH, GOLD_ARGB)

    pyExe := Flx_FindPythonW()
    if (pyExe = "") {
        pyExe := "pythonw.exe"
    }

    pyScript := A_ScriptDir "\pin_to_screen.py"
    q := Chr(34)
    cmd := q pyExe q " " q pyScript q " " q tempImg q " --x " rx " --y " ry " --w " lastW " --h " lastH " --delete-source"
    Run, %cmd%, %A_ScriptDir%, Hide UseErrorLevel
    ExitApp

; -------------------------------------------------------------
; 4. Cleanup Handlers (Helpers moved to FlxUtils / FlxCaptureFX)
; -------------------------------------------------------------
PinAutoTimeout:
CancelPinSnip:
    Gui, ActFx:Destroy
    HidePinHUD()
    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }
    if (g_DynamicCursorActive) {
        Flx_NotifyDynamicCursor(-1)
    } else {
        Flx_RestoreAllSystemCursors()
    }
    if (GetKeyState("LButton", "P"))
        KeyWait, LButton, T1.0
    ExitApp

ShowPinHUD() {
    global hPinHUD, hPinHUDBord, BORDER_COLOR
    hudW := 496, hudH := 44
    SysGet, priMon, MonitorPrimary
    SysGet, pri, Monitor, %priMon%
    priW := priRight - priLeft
    hudX := priLeft + (priW - hudW) // 2
    hudY := priTop + 24

    bordW := hudW + 2, bordH := hudH + 2
    bordX := hudX - 1, bordY := hudY - 1

    Gui, PinHUDBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhPinHUDBord
    Gui, PinHUDBord:Color, 263047
    DllCall("SetWindowDisplayAffinity", "Ptr", hPinHUDBord, "UInt", 0x11)
    Gui, PinHUDBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% NoActivate
    WinSet, Region, 0-0 w%bordW% h%bordH% R12-12, ahk_id %hPinHUDBord%

    Gui, PinHUD:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhPinHUD
    Gui, PinHUD:Color, 141824
    DllCall("SetWindowDisplayAffinity", "Ptr", hPinHUD, "UInt", 0x11)
    Gui, PinHUD:Add, Progress, -Theme x489 y8 w3 h28 Background%BORDER_COLOR% Disabled
    Gui, PinHUD:Add, Progress, -Theme x406 y8 w76 h28 Background152538 Disabled
    Gui, PinHUD:Font, s9 Bold c%BORDER_COLOR%, Segoe UI
    Gui, PinHUD:Add, Text, x406 y12 w76 h20 Center BackgroundTrans, تثبيت
    Gui, PinHUD:Font, s9 Normal cE2E8F0, Segoe UI
    Gui, PinHUD:Add, Text, x12 y12 w388 h20 Center BackgroundTrans, اسحب لتحديد أي منطقة على الشاشة • Esc أو زر أيمن للإلغاء
    Gui, PinHUD:Show, x%hudX% y%hudY% w%hudW% h%hudH% NoActivate
    WinSet, Region, 0-0 w%hudW% h%hudH% R11-11, ahk_id %hPinHUD%
}

HidePinHUD() {
    Gui, PinHUD:Destroy
    Gui, PinHUDBord:Destroy
}

CleanUpPinExit(ExitReason, ExitCode) {
    global pToken, g_DynamicCursorActive
    HidePinHUD()
    if (g_DynamicCursorActive)
        Flx_SetDynamicCursorCaptureMode(0)
    Flx_NotifyDynamicCursor(-1)
    if (!g_DynamicCursorActive)
        Flx_RestoreAllSystemCursors()
    if (pToken)
        Gdip_Shutdown(pToken)
}
