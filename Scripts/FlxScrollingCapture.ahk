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

; Register clean exit handler immediately
OnExit("CleanUpOnExit")

; Initialize GDI+ for Studio capture confirmation FX
global pToken := Gdip_Startup()

; Global Variables
global g_DynamicCursorActive := false
global pyPID := 0
global cmdFile := A_Temp "\flx_scroll_cmd.txt"
global outFile := A_Temp "\flx_scroll_out.txt"
global scrollReqFile := A_Temp "\flx_scroll_req.txt"
global speedFile := A_Temp "\flx_scroll_speed.txt"
global cfgFile := A_ScriptDir "\ScrollingCapture.ini"
global g_speedMode := "fast"
global g_isScrolling := false
global g_finishRequested := false
global g_scrollStartTick := 0
global capX := 0, capY := 0, capW := 0, capH := 0
global hB1, hB2, hB3, hB4
global hScrollHUD, hScrollHUDBord, hScrollBadgeTxt, hScrollMsgTxt, hScrollSpeedBtn, hScrollAccentBar, hScrollSpeedBg
global hSelHUD, hSelHUDBord, hSelBadgeTxt, hSelMsgTxt, hSelSpeedBtn, hSelAccentBar, hSelSpeedBg
global BORDER_COLOR := "38BDF8"
global BORDER_THICK := 2
global selectedPoints := []
global markerHwnds := []
global isCustomRegion := false
global rx := 0, ry := 0, lastW := 0, lastH := 0

; Load last user-preferred scroll speed (fast | medium | slow)
IniRead, savedSpeed, %cfgFile%, Settings, SpeedMode, fast
StringLower, savedSpeed, savedSpeed
if (savedSpeed = "fast" || savedSpeed = "medium" || savedSpeed = "slow")
    g_speedMode := savedSpeed

; -------------------------------------------------------------
; 1. Switch to Precision Crosshair (Matches Win+Shift+S & DynamicCursor)
; -------------------------------------------------------------
Process, Exist, DynamicCursor.exe
g_DynamicCursorActive := ErrorLevel ? true : false

if (g_DynamicCursorActive) {
    Flx_NotifyDynamicCursor(5) ; Force Crosshair role in DynamicCursor.exe
} else {
    Flx_SetAllSystemCursorsToCross()
}

; -------------------------------------------------------------
; 2. 4 Selection Border Windows (Transparent Interior + Excluded from Capture via 0x11)
; -------------------------------------------------------------
Loop, 4 {
    Gui, SnipB%A_Index%:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhB%A_Index%
    Gui, SnipB%A_Index%:Color, %BORDER_COLOR%
    DllCall("SetWindowDisplayAffinity", "Ptr", hB%A_Index%, "UInt", 0x11)
}

; -------------------------------------------------------------
; 3. Initial Non-Blocking Guidance HUD & Hotkeys for Selection
; -------------------------------------------------------------
ShowSelectionHUD()

Hotkey, *Esc, CancelSelection, On
Hotkey, *RButton, CancelSelection, On
Hotkey, *LButton, OnSelectionClick, On
Hotkey, *Space, OnStartMultiScroll, On
Hotkey, *Enter, OnStartMultiScroll, On
Hotkey, *Tab, OnToggleSpeed, On
SetTimer, AutoTimeout, -60000 ; 60s selection timeout
return

; -------------------------------------------------------------
; 4. Selection Click / Drag / Multi-Field Handler
; -------------------------------------------------------------
OnSelectionClick:
    MouseGetPos, downX, downY, hWinUnder, hCtrlUnder, 2
    ; Clicking the floating Selection HUD toggles Scroll Speed without starting capture
    if (hWinUnder && (hWinUnder = hSelHUD || hWinUnder = hSelHUDBord)) {
        KeyWait, LButton, T1.0
        CycleScrollSpeed()
        return
    }
    isMultiAdd := GetKeyState("Ctrl", "P") || GetKeyState("Shift", "P")

    if (isMultiAdd) {
        ; User wants to add this field to multi-column scrolling list
        KeyWait, LButton
        selectedPoints.Push({x: downX, y: downY, hWin: hWinUnder, hCtrl: hCtrlUnder})
        ptIdx := selectedPoints.Length()

        ; Create small 24x24 neon circle marker on screen (invisible to screenshots via 0x11)
        mX := downX - 12
        mY := downY - 12
        Gui, Marker%ptIdx%:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhMarker
        Gui, Marker%ptIdx%:Color, 22C55E
        DllCall("SetWindowDisplayAffinity", "Ptr", hMarker, "UInt", 0x11)
        Gui, Marker%ptIdx%:Font, s9 Bold c0F1219, Segoe UI
        Gui, Marker%ptIdx%:Add, Text, x0 y2 w24 h20 Center, %ptIdx%
        Gui, Marker%ptIdx%:Show, x%mX% y%mY% w24 h24 NoActivate
        WinSet, Region, 0-0 w24 h24 R24-24, ahk_id %hMarker%
        markerHwnds.Push(hMarker)

        UpdateSelectionHUD("تم تحديد (" . ptIdx . ") حقول • Ctrl+نقر لإضافة حقل • انقر على الأخير أو مسافة للبدء", "محدد", "22C55E")
        return
    }

    ; Normal click without Ctrl/Shift
    if (selectedPoints.Length() > 0) {
        ; User previously added fields with Ctrl+Click, and now clicked the final field!
        KeyWait, LButton
        isDup := false
        for _, pt in selectedPoints {
            if (Abs(pt.x - downX) < 50 && Abs(pt.y - downY) < 50) {
                isDup := true
                break
            }
        }
        if (!isDup)
            selectedPoints.Push({x: downX, y: downY, hWin: hWinUnder, hCtrl: hCtrlUnder})
        isCustomRegion := false
        SetTimer, StartCaptureWorkflow, -1
        return
    }

    ; No previous fields: Normal Drag or Single-Click selection
    startX := downX
    startY := downY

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

    if (lastW >= 18 && lastH >= 18) {
        ; User dragged a custom region!
        isCustomRegion := true
        selectedPoints.Push({x: rx + (lastW // 2), y: ry + (lastH // 2), hWin: hWinUnder, hCtrl: hCtrlUnder})
        SetTimer, StartCaptureWorkflow, -1
        return
    } else {
        ; Single click on 1 window/control!
        isCustomRegion := false
        selectedPoints.Push({x: startX, y: startY, hWin: hWinUnder, hCtrl: hCtrlUnder})
        SetTimer, StartCaptureWorkflow, -1
        return
    }
    return

OnStartMultiScroll:
    if (selectedPoints.Length() > 0) {
        isCustomRegion := false
        SetTimer, StartCaptureWorkflow, -1
    }
    return

OnToggleSpeed:
    CycleScrollSpeed()
    return

; -------------------------------------------------------------
; 5. Launch Scrolling Capture Session
; -------------------------------------------------------------
StartCaptureWorkflow:
    Hotkey, *LButton, Off
    Hotkey, *Space, Off
    Hotkey, *Enter, Off
    SetTimer, AutoTimeout, Off

    ; Hide Selection Guidance HUD
    HideSelectionHUD()

    ; Destroy all point marker GUIs
    for _, hM in markerHwnds {
        Gui, %hM%:Destroy
    }
    markerHwnds := []

    if (isCustomRegion) {
        ; Use dragged region bounds directly
        wLeft := rx
        wTop := ry
        cW := lastW
        cH := lastH
    } else {
        ; Find enclosing window bounds covering all selected fields
        VarSetCapacity(rect, 16, 0)
        hTarget := selectedPoints[1].hCtrl
        cW := 0, cH := 0
        if (hTarget && selectedPoints.Length() == 1) {
            DllCall("GetWindowRect", "Ptr", hTarget, "Ptr", &rect)
            wLeft := NumGet(rect, 0, "Int")
            wTop := NumGet(rect, 4, "Int")
            wRight := NumGet(rect, 8, "Int")
            wBottom := NumGet(rect, 12, "Int")
            cW := wRight - wLeft
            cH := wBottom - wTop
        }
        if (!hTarget || cW < 150 || cH < 150 || selectedPoints.Length() > 1) {
            hTarget := DllCall("GetAncestor", "Ptr", selectedPoints[1].hWin, "UInt", 2, "Ptr") ; GA_ROOT = 2
            if (!hTarget)
                hTarget := selectedPoints[1].hWin
            if (hTarget) {
                DllCall("GetWindowRect", "Ptr", hTarget, "Ptr", &rect)
                wLeft := NumGet(rect, 0, "Int")
                wTop := NumGet(rect, 4, "Int")
                wRight := NumGet(rect, 8, "Int")
                wBottom := NumGet(rect, 12, "Int")
                cW := wRight - wLeft
                cH := wBottom - wTop
            }
        }

        ; Enclose any selected points that might extend outside
        for _, pt in selectedPoints {
            if (pt.x < wLeft)
                wLeft := pt.x - 20
            if (pt.x > wRight)
                wRight := pt.x + 20
            if (pt.y < wTop)
                wTop := pt.y - 20
            if (pt.y > wBottom)
                wBottom := pt.y + 20
        }
        cW := wRight - wLeft
        cH := wBottom - wTop

        if (cW < 50 || cH < 50) {
            Loop, 4 {
                Gui, SnipB%A_Index%:Destroy
            }
            RestoreCursor()
            ExitApp
        }

        rx := wLeft
        ry := wTop
        lastW := cW
        lastH := cH
    }

    ; Clamp to virtual screen boundaries
    SysGet, vLeft, 76   ; SM_XVIRTUALSCREEN
    SysGet, vTop, 77    ; SM_YVIRTUALSCREEN
    SysGet, vWidth, 78  ; SM_CXVIRTUALSCREEN
    SysGet, vHeight, 79 ; SM_CYVIRTUALSCREEN

    if (rx < vLeft) {
        lastW -= (vLeft - rx)
        rx := vLeft
    }
    if (ry < vTop) {
        lastH -= (vTop - ry)
        ry := vTop
    }
    if (rx + lastW > vLeft + vWidth)
        lastW := (vLeft + vWidth) - rx
    if (ry + lastH > vTop + vHeight)
        lastH := (vTop + vHeight) - ry

    if (lastW < 50 || lastH < 50) {
        Loop, 4 {
            Gui, SnipB%A_Index%:Destroy
        }
        RestoreCursor()
        ExitApp
    }

    ; Show neon borders around active scrolling area during capture
    by := ry + lastH - BORDER_THICK
    bx := rx + lastW - BORDER_THICK

    hDWP := DllCall("BeginDeferWindowPos", "Int", 4, "Ptr")
    hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB1, "Ptr", 0, "Int", rx, "Int", ry, "Int", lastW, "Int", BORDER_THICK, "UInt", 0x0250, "Ptr")
    hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB2, "Ptr", 0, "Int", rx, "Int", by, "Int", lastW, "Int", BORDER_THICK, "UInt", 0x0250, "Ptr")
    hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB3, "Ptr", 0, "Int", rx, "Int", ry, "Int", BORDER_THICK, "Int", lastH, "UInt", 0x0250, "Ptr")
    hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB4, "Ptr", 0, "Int", bx, "Int", ry, "Int", BORDER_THICK, "Int", lastH, "UInt", 0x0250, "Ptr")
    DllCall("EndDeferWindowPos", "Ptr", hDWP)

    ; Inner capture coordinates (inside border)
    capX := rx + BORDER_THICK
    capY := ry + BORDER_THICK
    capW := lastW - (BORDER_THICK * 2)
    capH := lastH - (BORDER_THICK * 2)

    ; Build click position arguments
    clickArgs := ""
    if (isCustomRegion) {
        scrollX := capX + (capW // 2)
        scrollY := capY + (capH // 2)
        clickArgs := scrollX . " " . scrollY
    } else {
        for _, pt in selectedPoints {
            clickArgs .= pt.x . " " . pt.y . " "
        }
    }
    clickArgs := Trim(clickArgs)

    ; Activate target window
    hMainWin := selectedPoints[1].hWin
    if (hMainWin) {
        WinActivate, ahk_id %hMainWin%
        Sleep, 40
    }

    ; Restore normal cursor
    RestoreCursor()

    ; Ensure trigger keys are released before arming early-stop hotkeys
    if (GetKeyState("LButton", "P"))
        KeyWait, LButton, T1.0
    if (GetKeyState("Space", "P"))
        KeyWait, Space, T1.0
    if (GetKeyState("Enter", "P"))
        KeyWait, Enter, T1.0

    ; Disable selection cancel hotkeys
    Hotkey, *Esc, CancelSelection, Off
    Hotkey, *RButton, CancelSelection, Off

    g_isScrolling := true
    g_finishRequested := false
    g_scrollStartTick := A_TickCount

    ; Show Floating Scrolling HUD
    ShowScrollingHUD(selectedPoints.Length())

    ; Enable Interactive Scrolling Hotkeys (fresh timer thread so rebinding always succeeds)
    Hotkey, *Esc, OnCancelScroll, On
    Hotkey, *RButton, OnCancelScroll, On
    Hotkey, *LButton, OnFinishScrollClick, On
    Hotkey, *Space, OnFinishScroll, On
    Hotkey, *Enter, OnFinishScroll, On
    Hotkey, *Tab, OnToggleSpeed, On

    ; Prepare Command, Output, Speed & UIA Scroll-IPC files
    FileDelete, %cmdFile%
    FileDelete, %outFile%
    FileDelete, %scrollReqFile%
    WriteTextAtomic(speedFile, g_speedMode)

    ; Launch Python Scrolling Capture Engine in background
    pyExe := Flx_FindPythonW()
    if (pyExe = "")
        pyExe := "pythonw.exe"

    pyScript := A_ScriptDir "\silent_scroll.py"
    q := Chr(34)
    customFlag := isCustomRegion ? "--custom-region" : ""
    cmdLine := q pyExe q " " q pyScript q " --region " capX " " capY " " capW " " capH " --click-pos " clickArgs " " customFlag " --cmd " q cmdFile q " --out " q outFile q " --scroll-req " q scrollReqFile q " --speed " g_speedMode " --speed-file " q speedFile q

    ; Hide DynamicCursor from scrolling screen captures (zero flicker on monitor)
    Flx_SetDynamicCursorCaptureMode(1, 35)

    Run, %cmdLine%, %A_ScriptDir%, Hide, pyPID

    ; Start Monitoring Timer (25ms so UIA scroll-IPC & early-stop execute with minimal latency)
    SetTimer, CheckScrollDone, 25
    return

; -------------------------------------------------------------
; 6. Interactive Scrolling Event Handlers
; -------------------------------------------------------------
OnFinishScrollClick:
    MouseGetPos, , , hClickWin
    if (hClickWin && (hClickWin = hScrollHUD || hClickWin = hScrollHUDBord)) {
        CycleScrollSpeed()
        return
    }
    TriggerFinishScroll()
    return

OnFinishScroll:
    TriggerFinishScroll()
    return

TriggerFinishScroll() {
    global g_finishRequested, cmdFile, scrollReqFile, hScrollHUD, hScrollBadgeTxt, hScrollMsgTxt, hScrollAccentBar
    if (g_finishRequested)
        return
    g_finishRequested := true
    Hotkey, *LButton, Off
    Hotkey, *Space, Off
    Hotkey, *Enter, Off
    Hotkey, *Tab, Off
    ; Drop any pending scroll wheel event immediately so zero extra scroll occurs
    if (FileExist(scrollReqFile))
        FileDelete, %scrollReqFile%
    WriteTextAtomic(cmdFile, "FINISH")
    ; Instant visual confirmation on HUD
    if (hScrollHUD) {
        GuiControl, ScrollHUD:, hScrollBadgeTxt, جارٍ الدمج
        GuiControl, ScrollHUD:, hScrollMsgTxt, تم إيقاف التمرير — جارٍ دمج اللقطة ونسخها للحافظة...
        GuiControl, ScrollHUD:+Background22C55E, hScrollAccentBar
    }
}

WriteTextAtomic(path, text) {
    try {
        f := FileOpen(path, "w", "UTF-8-RAW")
        if (IsObject(f)) {
            f.Write(text)
            f.Close()
            return true
        }
    }
    try {
        FileDelete, %path%
        FileAppend, %text%, %path%
    }
    return false
}

SpeedLabel(mode) {
    if (mode = "slow")
        return "بطيء  [Tab]"
    if (mode = "medium")
        return "متوسط  [Tab]"
    return "سريع  [Tab]"
}

SpeedAccent(mode) {
    if (mode = "slow")
        return "F59E0B"
    if (mode = "medium")
        return "58A6FF"
    return "38BDF8"
}

SpeedPillBg(mode) {
    if (mode = "slow")
        return "292112"
    if (mode = "medium")
        return "17243A"
    return "152538"
}

CycleScrollSpeed() {
    global g_speedMode, g_isScrolling, g_finishRequested, cfgFile, speedFile
    global hSelHUD, hSelSpeedBtn, hSelAccentBar, hSelSpeedBg
    global hScrollHUD, hScrollSpeedBtn, hScrollAccentBar, hScrollSpeedBg
    if (g_finishRequested)
        return
    if (g_speedMode = "fast")
        g_speedMode := "medium"
    else if (g_speedMode = "medium")
        g_speedMode := "slow"
    else
        g_speedMode := "fast"

    IniWrite, %g_speedMode%, %cfgFile%, Settings, SpeedMode
    lbl := SpeedLabel(g_speedMode)
    acc := SpeedAccent(g_speedMode)
    pbg := SpeedPillBg(g_speedMode)

    if (g_isScrolling) {
        WriteTextAtomic(speedFile, g_speedMode)
        if (hScrollHUD) {
            GuiControl, ScrollHUD:+Background%acc%, hScrollAccentBar
            GuiControl, ScrollHUD:+Background%pbg%, hScrollSpeedBg
            Gui, ScrollHUD:Font, s9 Bold c%acc%, Segoe UI
            GuiControl, ScrollHUD:Font, hScrollSpeedBtn
            GuiControl, ScrollHUD:, hScrollSpeedBtn, %lbl%
        }
    } else if (hSelHUD) {
        GuiControl, SelHUD:+Background%acc%, hSelAccentBar
        GuiControl, SelHUD:+Background%pbg%, hSelSpeedBg
        Gui, SelHUD:Font, s9 Bold c%acc%, Segoe UI
        GuiControl, SelHUD:Font, hSelSpeedBtn
        GuiControl, SelHUD:, hSelSpeedBtn, %lbl%
    }
}

OnCancelScroll:
    SetTimer, CheckScrollDone, Off
    g_isScrolling := false
    Hotkey, *Esc, Off
    Hotkey, *RButton, Off
    Hotkey, *LButton, Off
    Hotkey, *Space, Off
    Hotkey, *Enter, Off
    Hotkey, *Tab, Off

    WriteTextAtomic(cmdFile, "CANCEL")
    if (pyPID) {
        Process, Close, %pyPID%
    }
    FileDelete, %scrollReqFile%
    FileDelete, %speedFile%
    HideScrollingHUD()
    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }
    ShowCyberCapsule("تم إلغاء التمرير", "لم يتم حفظ أو نسخ أي شيء", "تنبيه", "F59E0B", 1800)
    ExitApp

CheckScrollDone:
    ; Safety-net physical key check (in case an app swallows a hotkey) after 250ms debounce
    if (!g_finishRequested && (A_TickCount - g_scrollStartTick) > 250) {
        if (GetKeyState("Space", "P") || GetKeyState("Enter", "P")) {
            TriggerFinishScroll()
        }
    }

    ; Service UIA mouse_event IPC requests ONLY while not finishing
    if (FileExist(scrollReqFile)) {
        if (g_finishRequested) {
            FileDelete, %scrollReqFile%
        } else {
            FileRead, reqLine, %scrollReqFile%
            FileDelete, %scrollReqFile%
            reqParts := StrSplit(Trim(reqLine), ",")
            if (reqParts.Length() = 4) {
                DllCall("mouse_event", "UInt", reqParts[1] + 0, "Int", reqParts[2] + 0, "Int", reqParts[3] + 0, "UInt", reqParts[4] + 0, "UPtr", 0)
            }
        }
    }

    Process, Exist, %pyPID%
    if (!ErrorLevel) {
        SetTimer, CheckScrollDone, Off
        g_isScrolling := false
        Hotkey, *Esc, Off
        Hotkey, *RButton, Off
        Hotkey, *LButton, Off
        Hotkey, *Space, Off
        Hotkey, *Enter, Off
        Hotkey, *Tab, Off
        Flx_SetDynamicCursorCaptureMode(0)
        FileDelete, %scrollReqFile%
        FileDelete, %speedFile%
        HideScrollingHUD()
        Loop, 4 {
            Gui, SnipB%A_Index%:Destroy
        }

        resultText := ""
        if (FileExist(outFile)) {
            FileRead, resultText, *P65001 %outFile%
        }
        resultText := Trim(resultText)

        if (resultText = "CANCELLED" || resultText = "") {
            ShowCyberCapsule("تم إلغاء التمرير", "لم يتم حفظ أو نسخ أي شيء", "تنبيه", "F59E0B", 1800)
        } else if (resultText = "FAILED_CLIPBOARD") {
            ShowCyberCapsule("خطأ في الحافظة", "تعذر وضع الصورة المدمجة في الحافظة", "خطأ", "F43F5E", 2400)
        } else {
            ; Clear Studio shutter confirmation flash right over the captured region!
            if (pToken && capW >= 24 && capH >= 24)
                Flx_PlayCaptureShutterFX(capX, capY, capW, capH, 0xFF22C55E)
            ShowCyberCapsule("تم نسخ لقطة التمرير بنجاح", resultText, "تمرير", "38BDF8", 2600)
        }
        ExitApp
    }
    return

; -------------------------------------------------------------
; 7. Floating Selection & Scrolling Studio HUDs (Midnight Cobalt)
; -------------------------------------------------------------
ShowSelectionHUD() {
    global hSelHUD, hSelHUDBord, hSelBadgeTxt, hSelMsgTxt, hSelSpeedBtn, hSelAccentBar, hSelSpeedBg, g_speedMode
    hudW := 664, hudH := 46
    SysGet, priMon, MonitorPrimary
    SysGet, pri, Monitor, %priMon%
    priW := priRight - priLeft
    hudX := priLeft + (priW - hudW) // 2
    hudY := priTop + 24

    bordW := hudW + 2, bordH := hudH + 2
    bordX := hudX - 1, bordY := hudY - 1
    acc := SpeedAccent(g_speedMode)
    pbg := SpeedPillBg(g_speedMode)
    spLbl := SpeedLabel(g_speedMode)

    Gui, SelHUDBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhSelHUDBord
    Gui, SelHUDBord:Color, 263047
    DllCall("SetWindowDisplayAffinity", "Ptr", hSelHUDBord, "UInt", 0x11)
    Gui, SelHUDBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% NoActivate
    WinSet, Region, 0-0 w%bordW% h%bordH% R12-12, ahk_id %hSelHUDBord%

    Gui, SelHUD:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhSelHUD
    Gui, SelHUD:Color, 141824
    DllCall("SetWindowDisplayAffinity", "Ptr", hSelHUD, "UInt", 0x11)

    ; Right-edge Studio vertical accent bar
    Gui, SelHUD:Add, Progress, -Theme x657 y9 w3 h28 Background%acc% vhSelAccentBar Disabled

    ; Speed pill (left, clickable)
    Gui, SelHUD:Add, Progress, -Theme x12 y9 w118 h28 Background%pbg% vhSelSpeedBg Disabled
    Gui, SelHUD:Font, s9 Bold c%acc%, Segoe UI
    Gui, SelHUD:Add, Text, x12 y13 w118 h20 Center BackgroundTrans vhSelSpeedBtn, %spLbl%

    ; Center guidance text
    Gui, SelHUD:Font, s9 Normal cE2E8F0, Segoe UI
    Gui, SelHUD:Add, Text, x136 y13 w424 h20 Center BackgroundTrans vhSelMsgTxt, انقر لحقل • Ctrl+نقر لعدة حقول • اسحب لمنطقة

    ; Right mode badge pill
    Gui, SelHUD:Add, Progress, -Theme x566 y9 w82 h28 Background152538 Disabled
    Gui, SelHUD:Font, s9 Bold c38BDF8, Segoe UI
    Gui, SelHUD:Add, Text, x566 y13 w82 h20 Center BackgroundTrans vhSelBadgeTxt, تمرير

    Gui, SelHUD:Show, x%hudX% y%hudY% w%hudW% h%hudH% NoActivate
    WinSet, Region, 0-0 w%hudW% h%hudH% R11-11, ahk_id %hSelHUD%
}

UpdateSelectionHUD(text, badge := "محدد", accentHex := "22C55E") {
    global hSelHUD, hSelAccentBar
    GuiControl, SelHUD:, hSelBadgeTxt, %badge%
    GuiControl, SelHUD:, hSelMsgTxt, %text%
    GuiControl, SelHUD:+Background%accentHex%, hSelAccentBar
}

HideSelectionHUD() {
    global hSelHUD, hSelHUDBord
    Gui, SelHUD:Destroy
    Gui, SelHUDBord:Destroy
    hSelHUD := 0, hSelHUDBord := 0
}

ShowScrollingHUD(fieldCount := 1) {
    global hScrollHUD, hScrollHUDBord, hScrollBadgeTxt, hScrollMsgTxt, hScrollSpeedBtn, hScrollAccentBar, hScrollSpeedBg, g_speedMode
    hudW := 684, hudH := 46
    SysGet, priMon, MonitorPrimary
    SysGet, pri, Monitor, %priMon%
    priW := priRight - priLeft
    hudX := priLeft + (priW - hudW) // 2
    hudY := priTop + 24

    bordW := hudW + 2, bordH := hudH + 2
    bordX := hudX - 1, bordY := hudY - 1
    acc := SpeedAccent(g_speedMode)
    pbg := SpeedPillBg(g_speedMode)
    spLbl := SpeedLabel(g_speedMode)

    badgeText := (fieldCount > 1) ? ("تمرير (" . fieldCount . ")") : "تمرير"

    Gui, ScrollHUDBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhScrollHUDBord
    Gui, ScrollHUDBord:Color, 263047
    DllCall("SetWindowDisplayAffinity", "Ptr", hScrollHUDBord, "UInt", 0x11)
    Gui, ScrollHUDBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% NoActivate
    WinSet, Region, 0-0 w%bordW% h%bordH% R12-12, ahk_id %hScrollHUDBord%

    Gui, ScrollHUD:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhScrollHUD
    Gui, ScrollHUD:Color, 141824
    DllCall("SetWindowDisplayAffinity", "Ptr", hScrollHUD, "UInt", 0x11)

    ; Right-edge Studio vertical accent bar
    Gui, ScrollHUD:Add, Progress, -Theme x677 y9 w3 h28 Background%acc% vhScrollAccentBar Disabled

    ; Speed pill (left, clickable live)
    Gui, ScrollHUD:Add, Progress, -Theme x12 y9 w118 h28 Background%pbg% vhScrollSpeedBg Disabled
    Gui, ScrollHUD:Font, s9 Bold c%acc%, Segoe UI
    Gui, ScrollHUD:Add, Text, x12 y13 w118 h20 Center BackgroundTrans vhScrollSpeedBtn, %spLbl%

    ; Center instruction
    Gui, ScrollHUD:Font, s9 Normal cE2E8F0, Segoe UI
    Gui, ScrollHUD:Add, Text, x136 y13 w434 h20 Center BackgroundTrans vhScrollMsgTxt, مسافة (Space) أو نقرة يسار للتوقف والحفظ • Esc للإلغاء

    ; Right mode badge pill
    Gui, ScrollHUD:Add, Progress, -Theme x576 y9 w92 h28 Background152538 Disabled
    Gui, ScrollHUD:Font, s9 Bold c38BDF8, Segoe UI
    Gui, ScrollHUD:Add, Text, x576 y13 w92 h20 Center BackgroundTrans vhScrollBadgeTxt, %badgeText%

    Gui, ScrollHUD:Show, x%hudX% y%hudY% w%hudW% h%hudH% NoActivate
    WinSet, Region, 0-0 w%hudW% h%hudH% R11-11, ahk_id %hScrollHUD%
}

HideScrollingHUD() {
    global hScrollHUD, hScrollHUDBord
    Gui, ScrollHUD:Destroy
    Gui, ScrollHUDBord:Destroy
    hScrollHUD := 0, hScrollHUDBord := 0
}

; -------------------------------------------------------------
; 8. Cancellation & Cleanup Handlers
; -------------------------------------------------------------
AutoTimeout:
CancelSelection:
    Hotkey, *Tab, Off
    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }
    HideSelectionHUD()
    for _, hM in markerHwnds {
        Gui, %hM%:Destroy
    }
    markerHwnds := []
    RestoreCursor()
    if (GetKeyState("LButton", "P"))
        KeyWait, LButton, T1.0
    ExitApp

RestoreCursor() {
    global g_DynamicCursorActive
    if (g_DynamicCursorActive)
        Flx_NotifyDynamicCursor(-1)
    else
        Flx_RestoreAllSystemCursors()
}

CleanUpOnExit(ExitReason, ExitCode) {
    global pToken, g_DynamicCursorActive, pyPID, cmdFile, outFile, scrollReqFile, speedFile, markerHwnds
    Flx_SetDynamicCursorCaptureMode(0)
    RestoreCursor()
    if (pyPID) {
        Process, Exist, %pyPID%
        if (ErrorLevel)
            Process, Close, %pyPID%
    }
    HideSelectionHUD()
    HideScrollingHUD()
    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }
    for _, hM in markerHwnds {
        Gui, %hM%:Destroy
    }
    if (pToken)
        Gdip_Shutdown(pToken)
    FileDelete, %cmdFile%
    FileDelete, %outFile%
    FileDelete, %scrollReqFile%
    FileDelete, %speedFile%
}
