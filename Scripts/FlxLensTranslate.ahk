#NoEnv
#SingleInstance Force
#Persistent
#UseHook On
#InstallMouseHook
#InstallKeybdHook
SetBatchLines, -1
CoordMode, Mouse, Screen

; Enable Per-Monitor DPI Awareness v2 for 1:1 physical pixel precision
DllCall("SetThreadDpiAwarenessContext", "Ptr", -4, "Ptr")

#Include %A_ScriptDir%\Gdip.ahk
#Include %A_ScriptDir%\CyberCapsule.ahk
#Include %A_ScriptDir%\FlxUtils.ahk
#Include %A_ScriptDir%\FlxCaptureFX.ahk

OnExit("CleanUpLensExit")

; Close any currently visible lens_overlay.py window before capturing so it never pollutes the screenshot
CloseExistingOverlay()

; Initialize GDI+
global pToken := Gdip_Startup()
if (!pToken)
    ExitApp

; -------------------------------------------------------------
; Colors & Constants (Flx Studio Cobalt for Google Lens)
; -------------------------------------------------------------
global ACCENT_ARGB  := 0xFF58A6FF
global BORDER_COLOR := "58A6FF"
global MODE_BADGE   := "عدسة Google"
global BORDER_THICK := 2

; -------------------------------------------------------------
; 1. Switch to Precision Crosshair (Matches DynamicCursor & FlxAHK Tools)
; -------------------------------------------------------------
Process, Exist, DynamicCursor.exe
global g_DynamicCursorActive := ErrorLevel ? true : false
global g_CursorModified := false

if (g_DynamicCursorActive) {
    Flx_NotifyDynamicCursor(5)
} else {
    Flx_SetAllSystemCursorsToCross()
}
g_CursorModified := true

; -------------------------------------------------------------
; 2. 4 Selection Border Windows (Zero Black Screen + Excluded from Capture via 0x11)
; -------------------------------------------------------------
global hB1, hB2, hB3, hB4
global hLensHUD, hLensHUDBord, hBtnFullScr, hBtnCancel, hLensHintTxt
Loop, 4 {
    Gui, SnipB%A_Index%:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhB%A_Index%
    Gui, SnipB%A_Index%:Color, %BORDER_COLOR%
    DllCall("SetWindowDisplayAffinity", "Ptr", hB%A_Index%, "UInt", 0x11)
}

; -------------------------------------------------------------
; 3. Selection Guidance HUD & Hotkeys
; -------------------------------------------------------------
ShowLensHUD()

Hotkey, *Esc, CancelLensSnip, On
Hotkey, *RButton, CancelLensSnip, On
Hotkey, *LButton, OnLensClickOrDrag, On
Hotkey, *Enter, OnLensFullscreenKey, On
Hotkey, *NumpadEnter, OnLensFullscreenKey, On
Hotkey, *Space, OnLensFullscreenKey, On
Hotkey, *VK46, OnLensFullscreenKey, On ; F / ب
SetTimer, LensAutoTimeout, -45000

MouseGetPos, initCurX, initCurY
Flx_PlayActivationFX(initCurX, initCurY, ACCENT_ARGB)
return

; -------------------------------------------------------------
; 4. Click (Fullscreen) / Drag (Region) Selection Routine
; -------------------------------------------------------------
OnLensClickOrDrag:
    Gui, ActFx:Destroy
    MouseGetPos, downX, downY, hWinUnder, hCtrlUnder, 2

    ; Handle clicks directly on the top guidance HUD
    if (hWinUnder = hLensHUD || hWinUnder = hLensHUDBord) {
        if (hCtrlUnder = hBtnFullScr) {
            KeyWait, LButton, T0.5
            goto, OnLensFullscreenKey
        } else if (hCtrlUnder = hBtnCancel) {
            KeyWait, LButton, T0.5
            goto, CancelLensSnip
        }
        return
    }

    DisableSelectionHotkeys()
    startX := downX
    startY := downY

    Loop, 4 {
        Gui, SnipB%A_Index%:Show, x-100 y-100 w1 h1 NoActivate
    }

    lastW := 0, lastH := 0
    rx := startX, ry := startY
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
            GuiControl, LensHUD:, hLensHintTxt, % "الأبعاد المحددة: " rw " × " rh " px"
        }
        Sleep, 15
    }

    TearDownSelectionUI()

    if (lastW >= 18 && lastH >= 18) {
        ; Dragged custom region -> composite onto the enclosing monitor (or virtual screen if spanning monitors)
        centerX := rx + (lastW // 2)
        centerY := ry + (lastH // 2)
        GetMonitorRectAt(centerX, centerY, monX, monY, monW, monH)

        ; If drag extends outside a single monitor, capture virtual screen instead
        if (rx < monX || ry < monY || (rx + lastW) > (monX + monW) || (ry + lastH) > (monY + monH)) {
            SysGet, monX, 76
            SysGet, monY, 77
            SysGet, monW, 78
            SysGet, monH, 79
        }

        relX := rx - monX
        relY := ry - monY
        if (relX < 0)
            relX := 0
        if (relY < 0)
            relY := 0
        if (relX + lastW > monW)
            lastW := monW - relX
        if (relY + lastH > monH)
            lastH := monH - relY

        LaunchLensTranslation(monX, monY, monW, monH, true, relX, relY, lastW, lastH, rx, ry)
    } else {
        ; Single click (no drag) -> translate the ENTIRE monitor under cursor!
        GetMonitorRectAt(downX, downY, monX, monY, monW, monH)
        LaunchLensTranslation(monX, monY, monW, monH, false)
    }
    ExitApp

OnLensFullscreenKey:
    Gui, ActFx:Destroy
    DisableSelectionHotkeys()
    MouseGetPos, mx, my
    TearDownSelectionUI()
    GetMonitorRectAt(mx, my, monX, monY, monW, monH)
    LaunchLensTranslation(monX, monY, monW, monH, false)
    ExitApp

; -------------------------------------------------------------
; 5. Capture & Launch Python Lens Overlay Engine
; -------------------------------------------------------------
LaunchLensTranslation(monX, monY, monW, monH, hasCrop := false, cropX := 0, cropY := 0, cropW := 0, cropH := 0, absRx := 0, absRy := 0) {
    global ACCENT_ARGB

    Flx_SetDynamicCursorCaptureMode(1, 35)
    pFull := Gdip_BitmapFromScreen(monX "|" monY "|" monW "|" monH)
    Flx_SetDynamicCursorCaptureMode(0)
    if (!pFull) {
        ShowCyberCapsule("خطأ في الالتقاط", "تعذر التقاط الشاشة للترجمة", "خطأ", "F43F5E", 2400)
        return
    }

    tempImg := A_Temp "\flx_lens_cap_" A_TickCount ".png"
    FileDelete, %tempImg%
    Gdip_SaveBitmapToFile(pFull, tempImg)
    Gdip_DisposeImage(pFull)

    if (!FileExist(tempImg)) {
        ShowCyberCapsule("خطأ في الالتقاط", "تعذر حفظ لقطة الشاشة المؤقتة", "خطأ", "F43F5E", 2400)
        return
    }

    ; Play clean Studio capture & scan confirmation FX
    if (hasCrop && cropW >= 24 && cropH >= 24) {
        Flx_PlayCyberScanFX(absRx, absRy, cropW, cropH, ACCENT_ARGB)
    }

    pyExe := Flx_FindPythonW()
    if (pyExe = "")
        pyExe := "pythonw.exe"

    pyScript := A_ScriptDir "\lens_overlay.py"
    q := Chr(34)
    cmd := q pyExe q " " q pyScript q " --image " q tempImg q " --mon-rect " monX " " monY " " monW " " monH " --delete-source"
    if (hasCrop) {
        cmd .= " --crop " cropX " " cropY " " cropW " " cropH
    }

    Run, %cmd%, %A_ScriptDir%, Hide UseErrorLevel
    if (ErrorLevel = "ERROR") {
        FileDelete, %tempImg%
        ShowCyberCapsule("تعذر تشغيل العدسة", "تحقق من توفر Python و PySide6", "خطأ", "F43F5E", 2600)
    }
}

; -------------------------------------------------------------
; 6. Top Floating Guidance HUD (Flx Studio Midnight Cobalt)
; -------------------------------------------------------------
ShowLensHUD() {
    global hLensHUD, hLensHUDBord, hBtnFullScr, hBtnCancel, hLensHintTxt
    global BORDER_COLOR, MODE_BADGE

    hudW := 668, hudH := 48
    MouseGetPos, mx, my
    GetMonitorRectAt(mx, my, monX, monY, monW, monH)
    hudX := monX + (monW - hudW) // 2
    hudY := monY + 20

    bordW := hudW + 2, bordH := hudH + 2
    bordX := hudX - 1, bordY := hudY - 1

    Gui, LensHUDBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhLensHUDBord
    Gui, LensHUDBord:Color, 263047
    DllCall("SetWindowDisplayAffinity", "Ptr", hLensHUDBord, "UInt", 0x11)
    Gui, LensHUDBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% NoActivate
    WinSet, Region, 0-0 w%bordW% h%bordH% R12-12, ahk_id %hLensHUDBord%

    Gui, LensHUD:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhLensHUD
    Gui, LensHUD:Color, 141824
    DllCall("SetWindowDisplayAffinity", "Ptr", hLensHUD, "UInt", 0x11)

    ; Right-edge Studio vertical accent bar
    Gui, LensHUD:Add, Progress, -Theme x661 y10 w3 h28 Background%BORDER_COLOR% Disabled

    ; Cancel button (left)
    Gui, LensHUD:Add, Progress, -Theme x12 y10 w64 h28 Background2A1620 Disabled
    Gui, LensHUD:Font, s9 Bold cFDA4AF, Segoe UI
    Gui, LensHUD:Add, Text, x12 y14 w64 h20 Center BackgroundTrans +HwndhBtnCancel, إلغاء

    ; Fullscreen button
    Gui, LensHUD:Add, Progress, -Theme x82 y10 w112 h28 Background17243A Disabled
    Gui, LensHUD:Font, s9 Bold c%BORDER_COLOR%, Segoe UI
    Gui, LensHUD:Add, Text, x82 y14 w112 h20 Center BackgroundTrans +HwndhBtnFullScr, الشاشة كاملة

    ; Guidance / live dimensions
    Gui, LensHUD:Font, s9 Normal cE2E8F0, Segoe UI
    Gui, LensHUD:Add, Text, x200 y14 w340 h20 Center BackgroundTrans vhLensHintTxt, اسحب لتحديد منطقة • نقرة للشاشة كاملة • Esc للإلغاء

    ; Mode Badge pill (right)
    Gui, LensHUD:Add, Progress, -Theme x546 y10 w108 h28 Background152538 Disabled
    Gui, LensHUD:Font, s9 Bold c%BORDER_COLOR%, Segoe UI
    Gui, LensHUD:Add, Text, x546 y14 w108 h20 Center BackgroundTrans, %MODE_BADGE%

    Gui, LensHUD:Show, x%hudX% y%hudY% w%hudW% h%hudH% NoActivate
    WinSet, Region, 0-0 w%hudW% h%hudH% R11-11, ahk_id %hLensHUD%
}

HideLensHUD() {
    Gui, LensHUD:Destroy
    Gui, LensHUDBord:Destroy
}

; -------------------------------------------------------------
; 7. Helpers & Cleanup
; -------------------------------------------------------------
CloseExistingOverlay() {
    pidFile := A_Temp "\flx_lens_overlay.pid"
    if FileExist(pidFile) {
        FileRead, oldPidRaw, *P65001 %pidFile%
        oldPid := Trim(oldPidRaw) + 0
        if (oldPid > 0) {
            Process, Exist, %oldPid%
            if (ErrorLevel != 0) {
                Process, Close, %oldPid%
                Sleep, 40
            }
        }
        FileDelete, %pidFile%
    }
}

GetMonitorRectAt(px, py, ByRef outX, ByRef outY, ByRef outW, ByRef outH) {
    SysGet, monCount, MonitorCount
    Loop, %monCount% {
        SysGet, m, Monitor, %A_Index%
        if (px >= mLeft && px < mRight && py >= mTop && py < mBottom) {
            outX := mLeft, outY := mTop, outW := mRight - mLeft, outH := mBottom - mTop
            return
        }
    }
    SysGet, priMon, MonitorPrimary
    SysGet, pri, Monitor, %priMon%
    outX := priLeft, outY := priTop, outW := priRight - priLeft, outH := priBottom - priTop
}

DisableSelectionHotkeys() {
    SetTimer, LensAutoTimeout, Off
    Hotkey, *Esc, CancelLensSnip, Off
    Hotkey, *RButton, CancelLensSnip, Off
    Hotkey, *LButton, OnLensClickOrDrag, Off
    Hotkey, *Enter, OnLensFullscreenKey, Off
    Hotkey, *NumpadEnter, OnLensFullscreenKey, Off
    Hotkey, *Space, OnLensFullscreenKey, Off
    Hotkey, *VK46, OnLensFullscreenKey, Off
}

TearDownSelectionUI() {
    HideLensHUD()
    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }
    RestoreLensCursor()
}

RestoreLensCursor() {
    global g_DynamicCursorActive, g_CursorModified
    if (!g_CursorModified)
        return
    g_CursorModified := false
    if (g_DynamicCursorActive) {
        Flx_NotifyDynamicCursor(-1)
    } else {
        Flx_RestoreAllSystemCursors()
    }
}

LensAutoTimeout:
CancelLensSnip:
    Gui, ActFx:Destroy
    DisableSelectionHotkeys()
    TearDownSelectionUI()
    if (GetKeyState("LButton", "P"))
        KeyWait, LButton, T1.0
    ExitApp

CleanUpLensExit(ExitReason, ExitCode) {
    global pToken
    Flx_SetDynamicCursorCaptureMode(0)
    HideLensHUD()
    RestoreLensCursor()
    if (pToken)
        Gdip_Shutdown(pToken)
}
