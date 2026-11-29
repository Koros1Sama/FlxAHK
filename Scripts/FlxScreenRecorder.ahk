#NoEnv
#SingleInstance Off
#Persistent
#UseHook On
SetBatchLines, -1
CoordMode, Mouse, Screen

; Enable Per-Monitor DPI Awareness v2 for 1:1 physical pixel precision
DllCall("SetThreadDpiAwarenessContext", "Ptr", -4, "Ptr")

#Include %A_ScriptDir%\CyberCapsule.ahk
#Include %A_ScriptDir%\FlxUtils.ahk

OnExit("CleanUpOnExit")

; -------------------------------------------------------------
; 0. IPC / Toggle Check (If recording or selecting is active)
; -------------------------------------------------------------
global g_MyPID := DllCall("GetCurrentProcessId", "UInt")
global g_ActiveLockFile := A_Temp "\flx_rec_active.txt"
global g_SelectLockFile := A_Temp "\flx_rec_select.txt"
global g_SelCmdFile     := A_Temp "\flx_rec_sel_cmd.txt"
global g_CmdFile        := A_Temp "\flx_rec_cmd.txt"
global g_ResultFile     := A_Temp "\flx_rec_result.txt"
global g_StateFile      := A_Temp "\flx_rec_state.txt"
global g_SettingsIni    := A_ScriptDir "\ScreenRecorder.ini"

; Check if an active recording is running -> Toggle STOP!
if FileExist(g_ActiveLockFile) {
    FileRead, lockData, *P65001 %g_ActiveLockFile%
    parts := StrSplit(Trim(lockData), "|")
    activeAhkPid := parts[1] + 0
    activePyPid  := (parts.Length() >= 2) ? (parts[2] + 0) : 0
    ahkAlive := false
    pyAlive := false
    if (activeAhkPid > 0 && activeAhkPid != g_MyPID) {
        Process, Exist, %activeAhkPid%
        ahkAlive := (ErrorLevel != 0)
    }
    if (activePyPid > 0) {
        Process, Exist, %activePyPid%
        pyAlive := (ErrorLevel != 0)
    }
    if (ahkAlive || pyAlive) {
        PlayTickSound()
        WriteFileText(g_CmdFile, "STOP")
        ExitApp
    } else {
        if FileExist(g_ActiveLockFile)
            FileDelete, %g_ActiveLockFile%
    }
}

; Check if selection / choice dialog is already open -> Toggle CANCEL!
if FileExist(g_SelectLockFile) {
    FileRead, selPidRaw, *P65001 %g_SelectLockFile%
    selPid := Trim(selPidRaw) + 0
    if (selPid > 0 && selPid != g_MyPID) {
        Process, Exist, %selPid%
        if (ErrorLevel != 0) {
            PlayTickSound()
            WriteFileText(g_SelCmdFile, "CANCEL")
            Sleep, 250
            Process, Exist, %selPid%
            if (ErrorLevel != 0)
                Process, Close, %selPid%
            if FileExist(g_SelectLockFile)
                FileDelete, %g_SelectLockFile%
            ExitApp
        }
    }
    if FileExist(g_SelectLockFile)
        FileDelete, %g_SelectLockFile%
}

PlayTickSound()

; Verify dependencies (Python + FFmpeg)
global g_PyExe := FindPythonW()
if (g_PyExe = "") {
    ShowCyberCapsule("خطأ في مسجّل الشاشة", "لم يتم العثور على pythonw.exe لتشغيل محرك التسجيل", "خطأ", "F43F5E", 3000)
    ExitApp
}
if (!HasFFmpeg()) {
    ShowCyberCapsule("خطأ في مسجّل الشاشة", "لم يتم العثور على ffmpeg.exe في PATH أو مجلد السكربتات", "خطأ", "F43F5E", 3000)
    ExitApp
}

; Register this process as active selector
FileDelete, %g_SelCmdFile%
FileDelete, %g_SelectLockFile%
FileAppend, %g_MyPID%, %g_SelectLockFile%, UTF-8

; Global State
global g_DynamicCursorActive := false
global g_CursorModified := false
global g_SelectedMode := ""     ; "mp4" or "gif"
global g_IncludeMic := 1
global g_PyPID := 0
global g_IsRecording := false
global g_IsStopping := false
global g_RecStartTick := 0
global g_StopStartTick := 0
global g_RecordedFile := ""
global g_ToastTicksLeft := 0

; GUI handles
global hModeDlg, hModeBord, hMicChkText, hMicBoxFill, hVidDescTxt
global hB1, hB2, hB3, hB4
global hSelHUD, hSelHUDBord, hBtnFullScr, hBtnSelCancel, hSelSizeTxt
global hRecHUD, hRecHUDBord, hRecDotTxt, hRecTimeTxt, hBtnRecStop, hBtnRecCancel
global hToast, hToastBord, hToastCloseBtn, hToastOpenBtn, hToastFolderBtn

IniRead, g_IncludeMic, %g_SettingsIni%, Settings, IncludeMic, 1
g_IncludeMic := (g_IncludeMic = 0 || g_IncludeMic = "0") ? 0 : 1

; -------------------------------------------------------------
; 1. Show Pre-Recording Choice Card (MP4 with Audio vs Silent GIF)
; -------------------------------------------------------------
ShowModeChoiceDialog()
SetTimer, WatchSelectCancelCmd, 60
return

; -------------------------------------------------------------
; Mode Choice Dialog Handlers
; -------------------------------------------------------------
ShowModeChoiceDialog() {
    global hModeDlg, hModeBord, hMicChkText, hMicBoxFill, hVidDescTxt, g_IncludeMic

    dlgW := 490, dlgH := 268
    SysGet, priMon, MonitorPrimary
    SysGet, wa, MonitorWorkArea, %priMon%
    waW := waRight - waLeft
    waH := waBottom - waTop
    dlgX := waLeft + (waW - dlgW) // 2
    dlgY := waTop + (waH - dlgH) // 2

    bordW := dlgW + 2, bordH := dlgH + 2
    bordX := dlgX - 1, bordY := dlgY - 1

    Gui, ModeBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhModeBord
    Gui, ModeBord:Color, 263047
    DllCall("SetWindowDisplayAffinity", "Ptr", hModeBord, "UInt", 0x11)
    Gui, ModeBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% Hide
    WinSet, Region, 0-0 w%bordW% h%bordH% R14-14, ahk_id %hModeBord%

    Gui, ModeDlg:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhModeDlg
    Gui, ModeDlg:Color, 141824
    DllCall("SetWindowDisplayAffinity", "Ptr", hModeDlg, "UInt", 0x11)

    ; Top right Studio accent bar
    Gui, ModeDlg:Add, Progress, -Theme x483 y16 w3 h42 Background38BDF8 Disabled

    ; Header
    Gui, ModeDlg:Font, s12 Bold cF8FAFC, Segoe UI
    Gui, ModeDlg:Add, Text, x22 y16 w450 h26 Right BackgroundTrans, مسجّل الشاشة — اختر وضع التسجيل
    Gui, ModeDlg:Font, s9 Normal c7D88A3, Segoe UI
    Gui, ModeDlg:Add, Text, x22 y44 w450 h20 Right BackgroundTrans, حدّد تسجيل فيديو مع الصوت أم صورة متحركة خفيفة بدون صوت

    ; Card 1: Video with Audio (MP4) - Right side (RTL primary)
    c1X := 254, c1Y := 78, c1W := 214, c1H := 104
    Gui, ModeDlg:Add, Progress, -Theme x%c1X% y%c1Y% w%c1W% h%c1H% Background38BDF8 Disabled
    c1InX := c1X + 1, c1InY := c1Y + 1, c1InW := c1W - 2, c1InH := c1H - 2
    Gui, ModeDlg:Add, Progress, -Theme x%c1InX% y%c1InY% w%c1InW% h%c1InH% Background162234 Disabled
    Gui, ModeDlg:Font, s11 Bold c38BDF8, Segoe UI
    Gui, ModeDlg:Add, Text, % "x" (c1X + 12) " y" (c1Y + 14) " w" (c1W - 24) " h24 Right BackgroundTrans", فيديو بصوت (MP4)
    Gui, ModeDlg:Font, s9 Normal cCBD5E1, Segoe UI
    vidDesc := g_IncludeMic ? "تسجيل الشاشة مع صوت الجهاز وصوتك (المايك)" : "تسجيل الشاشة مع صوت الجهاز فقط (بدون المايك)"
    Gui, ModeDlg:Add, Text, % "x" (c1X + 12) " y" (c1Y + 42) " w" (c1W - 24) " h34 Right BackgroundTrans vhVidDescTxt", %vidDesc%
    Gui, ModeDlg:Font, s8 Bold c7DD3FC, Segoe UI
    Gui, ModeDlg:Add, Text, % "x" (c1X + 12) " y" (c1Y + 78) " w" (c1W - 24) " h18 Left BackgroundTrans", [1 / Enter]
    Gui, ModeDlg:Add, Text, x%c1X% y%c1Y% w%c1W% h%c1H% BackgroundTrans gOnChooseVideo

    ; Card 2: Silent GIF - Left side
    c2X := 22, c2Y := 78, c2W := 214, c2H := 104
    Gui, ModeDlg:Add, Progress, -Theme x%c2X% y%c2Y% w%c2W% h%c2H% BackgroundA855F7 Disabled
    c2InX := c2X + 1, c2InY := c2Y + 1, c2InW := c2W - 2, c2InH := c2H - 2
    Gui, ModeDlg:Add, Progress, -Theme x%c2InX% y%c2InY% w%c2InW% h%c2InH% Background1E182E Disabled
    Gui, ModeDlg:Font, s11 Bold cC084FC, Segoe UI
    Gui, ModeDlg:Add, Text, % "x" (c2X + 12) " y" (c2Y + 14) " w" (c2W - 24) " h24 Right BackgroundTrans", بدون صوت (GIF)
    Gui, ModeDlg:Font, s9 Normal cCBD5E1, Segoe UI
    Gui, ModeDlg:Add, Text, % "x" (c2X + 12) " y" (c2Y + 42) " w" (c2W - 24) " h34 Right BackgroundTrans", صورة متحركة خفيفة وسريعة بدون صوت
    Gui, ModeDlg:Font, s8 Bold cD8B4FE, Segoe UI
    Gui, ModeDlg:Add, Text, % "x" (c2X + 12) " y" (c2Y + 78) " w" (c2W - 24) " h18 Left BackgroundTrans", [2]
    Gui, ModeDlg:Add, Text, x%c2X% y%c2Y% w%c2W% h%c2H% BackgroundTrans gOnChooseGif

    ; Mic toggle row
    Gui, ModeDlg:Add, Progress, -Theme x22 y194 w446 h32 Background1B2030 Disabled
    boxColor := g_IncludeMic ? "22C55E" : "2D3548"
    Gui, ModeDlg:Add, Progress, -Theme x442 y202 w16 h16 Background%boxColor% vhMicBoxFill Disabled
    micLabel := g_IncludeMic ? "المايكروفون مفعّل مع صوت الجهاز  [M]" : "المايكروفون متوقف (صوت الجهاز فقط)  [M]"
    micTxtColor := g_IncludeMic ? "22C55E" : "9BA6BC"
    Gui, ModeDlg:Font, s9 Bold c%micTxtColor%, Segoe UI
    Gui, ModeDlg:Add, Text, x116 y200 w318 h22 Right BackgroundTrans vhMicChkText, %micLabel%
    Gui, ModeDlg:Add, Text, x116 y194 w352 h32 BackgroundTrans gOnToggleMic

    ; Cancel pill inside mic row (left)
    Gui, ModeDlg:Add, Progress, -Theme x28 y198 w76 h24 Background2A1620 Disabled
    Gui, ModeDlg:Font, s9 Bold cFDA4AF, Segoe UI
    Gui, ModeDlg:Add, Text, x28 y201 w76 h20 Center BackgroundTrans gOnCancelModeDlg, إلغاء

    ; Bottom hint
    Gui, ModeDlg:Font, s8 Normal c64748B, Segoe UI
    Gui, ModeDlg:Add, Text, x22 y236 w446 h20 Center BackgroundTrans, 1 للفيديو بصوت  •  2 للـ GIF بدون صوت  •  M لتبديل المايك  •  Esc للإلغاء

    Gui, ModeDlg:Show, x%dlgX% y%dlgY% w%dlgW% h%dlgH% Hide
    WinSet, Region, 0-0 w%dlgW% h%dlgH% R13-13, ahk_id %hModeDlg%

    prevDHW := A_DetectHiddenWindows
    DetectHiddenWindows, On
    WinSet, Transparent, 0, ahk_id %hModeBord%
    WinSet, Transparent, 0, ahk_id %hModeDlg%
    DetectHiddenWindows, %prevDHW%

    Gui, ModeBord:Show, x%bordX% y%bordY% w%bordW% h%bordH%
    Gui, ModeDlg:Show, x%dlgX% y%dlgY% w%dlgW% h%dlgH%

    Loop, 4 {
        alpha := (250 * A_Index) // 4
        WinSet, Transparent, %alpha%, ahk_id %hModeBord%
        WinSet, Transparent, %alpha%, ahk_id %hModeDlg%
        Sleep, 12
    }

    BindModeHotkeys(true)
}

; Using Virtual Keys (VK..) ensures shortcuts work identically on Arabic AND English keyboards
BindModeHotkeys(enable) {
    state := enable ? "On" : "Off"
    Hotkey, *VK31, OnChooseVideo, %state%        ; 1
    Hotkey, *Numpad1, OnChooseVideo, %state%
    Hotkey, *VK56, OnChooseVideo, %state%        ; V / ر
    Hotkey, *Enter, OnChooseVideo, %state%
    Hotkey, *NumpadEnter, OnChooseVideo, %state%
    Hotkey, *VK32, OnChooseGif, %state%          ; 2
    Hotkey, *Numpad2, OnChooseGif, %state%
    Hotkey, *VK47, OnChooseGif, %state%          ; G / ل
    Hotkey, *VK4D, OnToggleMic, %state%          ; M / ة
    Hotkey, *Esc, OnCancelModeDlg, %state%
}

DestroyModeChoiceDialog() {
    BindModeHotkeys(false)
    Gui, ModeDlg:Destroy
    Gui, ModeBord:Destroy
}

OnToggleMic:
    g_IncludeMic := g_IncludeMic ? 0 : 1
    IniWrite, %g_IncludeMic%, %g_SettingsIni%, Settings, IncludeMic
    boxColor := g_IncludeMic ? "22C55E" : "2D3548"
    GuiControl, ModeDlg:+Background%boxColor%, hMicBoxFill
    micLabel := g_IncludeMic ? "المايكروفون مفعّل مع صوت الجهاز  [M]" : "المايكروفون متوقف (صوت الجهاز فقط)  [M]"
    micColor := g_IncludeMic ? "22C55E" : "9BA6BC"
    Gui, ModeDlg:Font, s9 Bold c%micColor%, Segoe UI
    GuiControl, ModeDlg:Font, hMicChkText
    GuiControl, ModeDlg:, hMicChkText, %micLabel%
    vidDesc := g_IncludeMic ? "تسجيل الشاشة مع صوت الجهاز وصوتك (المايك)" : "تسجيل الشاشة مع صوت الجهاز فقط (بدون المايك)"
    GuiControl, ModeDlg:, hVidDescTxt, %vidDesc%
    return

OnChooseVideo:
    g_SelectedMode := "mp4"
    PlayTickSound()
    DestroyModeChoiceDialog()
    Sleep, 40
    StartRegionSelection()
    return

OnChooseGif:
    g_SelectedMode := "gif"
    PlayTickSound()
    DestroyModeChoiceDialog()
    Sleep, 40
    StartRegionSelection()
    return

OnCancelModeDlg:
    SetTimer, WatchSelectCancelCmd, Off
    DestroyModeChoiceDialog()
    FileDelete, %g_SelectLockFile%
    ExitApp

WatchSelectCancelCmd:
    if FileExist(g_SelCmdFile) {
        FileRead, scmd, *P65001 %g_SelCmdFile%
        if (Trim(scmd) = "CANCEL") {
            SetTimer, WatchSelectCancelCmd, Off
            FileDelete, %g_SelCmdFile%
            FileDelete, %g_SelectLockFile%
            DestroyModeChoiceDialog()
            CancelSelectionCleanly()
        }
    }
    return

; -------------------------------------------------------------
; 2. Region Selection Mode
; -------------------------------------------------------------
StartRegionSelection() {
    global g_DynamicCursorActive, g_CursorModified, g_SelectedMode
    global hB1, hB2, hB3, hB4

    Process, Exist, DynamicCursor.exe
    g_DynamicCursorActive := ErrorLevel ? true : false
    if (g_DynamicCursorActive)
        NotifyDynamicCursor(5)
    else
        SetAllSystemCursorsToCross()
    g_CursorModified := true

    borderColor := (g_SelectedMode = "mp4") ? "38BDF8" : "A855F7"
    Loop, 4 {
        Gui, SnipB%A_Index%:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhB%A_Index%
        Gui, SnipB%A_Index%:Color, %borderColor%
        DllCall("SetWindowDisplayAffinity", "Ptr", hB%A_Index%, "UInt", 0x11)
    }

    ShowSelectionHUD()

    Hotkey, *Esc, CancelSelection, On
    Hotkey, *RButton, CancelSelection, On
    Hotkey, *LButton, OnSelectionClick, On
    Hotkey, *Space, OnChooseFullscreen, On
    Hotkey, *VK46, OnChooseFullscreen, On     ; F / ب (Arabic & English layout-safe)
    SetTimer, AutoSelTimeout, -60000
}

ShowSelectionHUD() {
    global g_SelectedMode, hSelHUD, hSelHUDBord, hBtnFullScr, hBtnSelCancel, hSelSizeTxt

    accent := (g_SelectedMode = "mp4") ? "38BDF8" : "A855F7"
    pillBg := (g_SelectedMode = "mp4") ? "152538" : "221832"
    badge  := (g_SelectedMode = "mp4") ? "MP4 بصوت" : "GIF صامت"

    hudW := 664, hudH := 48
    SysGet, priMon, MonitorPrimary
    SysGet, pri, Monitor, %priMon%
    priW := priRight - priLeft
    hudX := priLeft + (priW - hudW) // 2
    hudY := priTop + 20

    bordW := hudW + 2, bordH := hudH + 2
    bordX := hudX - 1, bordY := hudY - 1

    Gui, SelHUDBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhSelHUDBord
    Gui, SelHUDBord:Color, 263047
    DllCall("SetWindowDisplayAffinity", "Ptr", hSelHUDBord, "UInt", 0x11)
    Gui, SelHUDBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% NoActivate
    WinSet, Region, 0-0 w%bordW% h%bordH% R12-12, ahk_id %hSelHUDBord%

    Gui, SelHUD:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhSelHUD
    Gui, SelHUD:Color, 141824
    DllCall("SetWindowDisplayAffinity", "Ptr", hSelHUD, "UInt", 0x11)

    ; Right-edge Studio vertical accent bar
    Gui, SelHUD:Add, Progress, -Theme x657 y10 w3 h28 Background%accent% Disabled

    ; Cancel button (left)
    Gui, SelHUD:Add, Progress, -Theme x12 y10 w64 h28 Background2A1620 Disabled
    Gui, SelHUD:Font, s9 Bold cFDA4AF, Segoe UI
    Gui, SelHUD:Add, Text, x12 y14 w64 h20 Center BackgroundTrans vhBtnSelCancel, إلغاء

    ; Fullscreen button
    Gui, SelHUD:Add, Progress, -Theme x82 y10 w114 h28 Background17243A Disabled
    Gui, SelHUD:Font, s9 Bold c%accent%, Segoe UI
    Gui, SelHUD:Add, Text, x82 y14 w114 h20 Center BackgroundTrans vhBtnFullScr, الشاشة كاملة

    ; Guidance / live dimensions
    Gui, SelHUD:Font, s9 Normal cE2E8F0, Segoe UI
    Gui, SelHUD:Add, Text, x202 y14 w344 h20 Center BackgroundTrans vhSelSizeTxt, اسحب لتحديد منطقة • انقر على نافذة • F للشاشة كاملة

    ; Badge pill (right)
    Gui, SelHUD:Add, Progress, -Theme x552 y10 w96 h28 Background%pillBg% Disabled
    Gui, SelHUD:Font, s9 Bold c%accent%, Segoe UI
    Gui, SelHUD:Add, Text, x552 y14 w96 h20 Center BackgroundTrans, %badge%

    Gui, SelHUD:Show, x%hudX% y%hudY% w%hudW% h%hudH% NoActivate
    WinSet, Region, 0-0 w%hudW% h%hudH% R11-11, ahk_id %hSelHUD%
}

HideSelectionHUD() {
    Gui, SelHUD:Destroy
    Gui, SelHUDBord:Destroy
}

OnSelectionClick:
    MouseGetPos, downX, downY, hWinUnder, hCtrlUnder, 2
    if (hWinUnder = hSelHUD || hWinUnder = hSelHUDBord) {
        if (hCtrlUnder = hBtnFullScr) {
            KeyWait, LButton, T0.5
            goto, OnChooseFullscreen
        } else if (hCtrlUnder = hBtnSelCancel) {
            KeyWait, LButton, T0.5
            goto, CancelSelection
        }
        return
    }

    startX := downX
    startY := downY
    BORDER_THICK := 2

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
            GuiControl, SelHUD:, hSelSizeTxt, % "الأبعاد المحددة: " rw " × " rh
        }
        Sleep, 15
    }

    if (lastW >= 24 && lastH >= 24) {
        capX := rx, capY := ry, capW := lastW, capH := lastH
    } else {
        ; Single click -> select target root window (or monitor if desktop/shell)
        hRoot := DllCall("GetAncestor", "Ptr", hWinUnder, "UInt", 2, "Ptr")
        if (!hRoot)
            hRoot := hWinUnder
        WinGetClass, winCls, ahk_id %hRoot%
        if (winCls = "Progman" || winCls = "WorkerW" || winCls = "Shell_TrayWnd" || winCls = "Shell_SecondaryTrayWnd") {
            GetMonitorRectAt(downX, downY, capX, capY, capW, capH)
        } else {
            VarSetCapacity(rect, 16, 0)
            DllCall("GetWindowRect", "Ptr", hRoot, "Ptr", &rect)
            capX := NumGet(rect, 0, "Int")
            capY := NumGet(rect, 4, "Int")
            capW := NumGet(rect, 8, "Int") - capX
            capH := NumGet(rect, 12, "Int") - capY
        }
    }

    BeginRecording(capX, capY, capW, capH, hWinUnder)
    return

OnChooseFullscreen:
    MouseGetPos, mx, my, hWinUnder
    GetMonitorRectAt(mx, my, capX, capY, capW, capH)
    BeginRecording(capX, capY, capW, capH, hWinUnder)
    return

AutoSelTimeout:
CancelSelection:
    CancelSelectionCleanly()
    ExitApp

CancelSelectionCleanly() {
    global g_SelectLockFile
    SetTimer, AutoSelTimeout, Off
    SetTimer, WatchSelectCancelCmd, Off
    Hotkey, *Esc, CancelSelection, Off
    Hotkey, *RButton, CancelSelection, Off
    Hotkey, *LButton, OnSelectionClick, Off
    Hotkey, *Space, OnChooseFullscreen, Off
    Hotkey, *VK46, OnChooseFullscreen, Off
    HideSelectionHUD()
    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }
    RestoreCursor()
    FileDelete, %g_SelectLockFile%
}

; -------------------------------------------------------------
; 3. Start Recording Session
; -------------------------------------------------------------
BeginRecording(capX, capY, capW, capH, hWinTarget := 0) {
    global g_SelectedMode, g_IncludeMic, g_PyExe, g_PyPID, g_MyPID
    global g_ActiveLockFile, g_SelectLockFile, g_CmdFile, g_ResultFile, g_StateFile
    global g_IsRecording, g_IsStopping, g_RecStartTick, g_CaptureModeApplied, hB1, hB2, hB3, hB4

    SetTimer, AutoSelTimeout, Off
    SetTimer, WatchSelectCancelCmd, Off
    Hotkey, *Esc, CancelSelection, Off
    Hotkey, *RButton, CancelSelection, Off
    Hotkey, *LButton, OnSelectionClick, Off
    Hotkey, *Space, OnChooseFullscreen, Off
    Hotkey, *VK46, OnChooseFullscreen, Off

    HideSelectionHUD()
    RestoreCursor()
    FileDelete, %g_SelectLockFile%

    ; Clamp to virtual screen bounds
    SysGet, vLeft, 76
    SysGet, vTop, 77
    SysGet, vWidth, 78
    SysGet, vHeight, 79

    if (capX < vLeft) {
        capW -= (vLeft - capX)
        capX := vLeft
    }
    if (capY < vTop) {
        capH -= (vTop - capY)
        capY := vTop
    }
    if (capX + capW > vLeft + vWidth)
        capW := (vLeft + vWidth) - capX
    if (capY + capH > vTop + vHeight)
        capH := (vTop + vHeight) - capY

    ; Enforce even dimensions for libx264 / yuv420p
    capW := (capW // 2) * 2
    capH := (capH // 2) * 2

    if (capW < 32 || capH < 32) {
        Loop, 4 {
            Gui, SnipB%A_Index%:Destroy
        }
        ShowCyberCapsule("منطقة صغيرة جداً", "يرجى تحديد مساحة أكبر من 32×32 بكسل", "تنبيه", "FF9800", 2200)
        ExitApp
    }

    ; Position glowing border JUST OUTSIDE capture region (and excluded via 0x11)
    t := 2
    bx1 := capX - t, by1 := capY - t, bw := capW + (t * 2), bh := capH + (t * 2)
    hDWP := DllCall("BeginDeferWindowPos", "Int", 4, "Ptr")
    hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB1, "Ptr", 0, "Int", bx1, "Int", by1, "Int", bw, "Int", t, "UInt", 0x0250, "Ptr")
    hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB2, "Ptr", 0, "Int", bx1, "Int", capY + capH, "Int", bw, "Int", t, "UInt", 0x0250, "Ptr")
    hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB3, "Ptr", 0, "Int", bx1, "Int", by1, "Int", t, "Int", bh, "UInt", 0x0250, "Ptr")
    hDWP := DllCall("DeferWindowPos", "Ptr", hDWP, "Ptr", hB4, "Ptr", 0, "Int", capX + capW, "Int", by1, "Int", t, "Int", bh, "UInt", 0x0250, "Ptr")
    DllCall("EndDeferWindowPos", "Ptr", hDWP)

    ; Determine clean prefix from target window
    prefix := "Screen"
    if (hWinTarget) {
        WinGet, procName, ProcessName, ahk_id %hWinTarget%
        if (procName != "") {
            SplitPath, procName,,,, procNoExt
            if (procNoExt != "" && procNoExt != "explorer")
                prefix := procNoExt
        }
    }

    ; Prepare IPC files
    FileDelete, %g_CmdFile%
    FileDelete, %g_ResultFile%
    FileDelete, %g_StateFile%

    pyScript := A_ScriptDir "\screen_recorder.py"
    q := Chr(34)
    micFlag := (g_SelectedMode = "mp4" && g_IncludeMic) ? 1 : 0
    cmdLine := q g_PyExe q " " q pyScript q " --mode " g_SelectedMode " --region " capX " " capY " " capW " " capH " --mic " micFlag " --prefix " q prefix q " --cmd " q g_CmdFile q " --result " q g_ResultFile q " --state " q g_StateFile q

    ; Force DynamicCursor visible in screen recording (WDA_NONE)
    g_CaptureModeApplied := true
    Flx_SetDynamicCursorCaptureMode(2, 35)

    Run, %cmdLine%, %A_ScriptDir%, Hide, g_PyPID
    if (!g_PyPID) {
        Loop, 4 {
            Gui, SnipB%A_Index%:Destroy
        }
        ShowCyberCapsule("خطأ في التشغيل", "تعذر بدء محرك التسجيل", "خطأ", "F43F5E", 2600)
        ExitApp
    }

    FileDelete, %g_ActiveLockFile%
    FileAppend, % g_MyPID "|" g_PyPID, %g_ActiveLockFile%, UTF-8

    g_IsRecording := true
    g_IsStopping := false
    g_RecStartTick := A_TickCount

    ShowRecordingHUD()
    SetTimer, UpdateRecHUD, 250
    SetTimer, WatchRecorderProcess, 80
}

ShowRecordingHUD() {
    global g_SelectedMode, g_IncludeMic, hRecHUD, hRecHUDBord, hRecDotTxt, hRecTimeTxt, hBtnRecStop, hBtnRecCancel

    accent := (g_SelectedMode = "mp4") ? "00E5FF" : "E040FB"
    modeTag := (g_SelectedMode = "mp4") ? (g_IncludeMic ? "MP4 + Mic" : "MP4") : "GIF"

    hudW := 386, hudH := 44
    SysGet, priMon, MonitorPrimary
    SysGet, pri, Monitor, %priMon%
    priW := priRight - priLeft
    hudX := priLeft + (priW - hudW) // 2
    hudY := priTop + 14

    bordW := hudW + 2, bordH := hudH + 2
    bordX := hudX - 1, bordY := hudY - 1

    Gui, RecHUDBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhRecHUDBord
    Gui, RecHUDBord:Color, 263047
    DllCall("SetWindowDisplayAffinity", "Ptr", hRecHUDBord, "UInt", 0x11)
    Gui, RecHUDBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% NoActivate
    WinSet, Region, 0-0 w%bordW% h%bordH% R12-12, ahk_id %hRecHUDBord%

    Gui, RecHUD:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhRecHUD
    Gui, RecHUD:Color, 141824
    DllCall("SetWindowDisplayAffinity", "Ptr", hRecHUD, "UInt", 0x11)

    ; Cancel button (left)
    Gui, RecHUD:Add, Progress, -Theme x10 y8 w66 h28 Background2A1620 Disabled
    Gui, RecHUD:Font, s9 Bold cFDA4AF, Segoe UI
    Gui, RecHUD:Add, Text, x10 y12 w66 h20 Center BackgroundTrans vhBtnRecCancel gOnRecCancel, إلغاء

    ; Stop & Save button
    Gui, RecHUD:Add, Progress, -Theme x82 y8 w92 h28 Background132820 Disabled
    Gui, RecHUD:Font, s9 Bold c22C55E, Segoe UI
    Gui, RecHUD:Add, Text, x82 y12 w92 h20 Center BackgroundTrans vhBtnRecStop gOnRecStop, إيقاف وحفظ

    ; Mode tag
    Gui, RecHUD:Font, s9 Bold c38BDF8, Segoe UI
    Gui, RecHUD:Add, Text, x180 y12 w78 h20 Center BackgroundTrans, %modeTag%

    ; Elapsed timer
    Gui, RecHUD:Font, s10 Bold cF8FAFC, Segoe UI
    Gui, RecHUD:Add, Text, x260 y11 w84 h22 Center BackgroundTrans vhRecTimeTxt, 00:00

    ; Clean pulsing red dot indicator (right)
    Gui, RecHUD:Font, s11 Bold cF43F5E, Segoe UI
    Gui, RecHUD:Add, Text, x348 y10 w24 h22 Center BackgroundTrans vhRecDotTxt, ●

    Gui, RecHUD:Show, x%hudX% y%hudY% w%hudW% h%hudH% NoActivate
    WinSet, Region, 0-0 w%hudW% h%hudH% R11-11, ahk_id %hRecHUD%
}

HideRecordingHUD() {
    Gui, RecHUD:Destroy
    Gui, RecHUDBord:Destroy
}

UpdateRecHUD:
    if (!g_IsRecording)
        return
    if (g_IsStopping) {
        if (g_StopStartTick > 0 && (A_TickCount - g_StopStartTick) > 30000) {
            ; Safety timeout if ffmpeg/python ever hangs >30s during stop
            if (g_PyPID) {
                Process, Exist, %g_PyPID%
                if (ErrorLevel)
                    Process, Close, %g_PyPID%
            }
        }
        return
    }
    if FileExist(g_StateFile) {
        FileRead, stRaw, *P65001 %g_StateFile%
        if (Trim(stRaw) = "PROCESSING") {
            EnterProcessingUI()
            return
        }
    }
    elapsedSec := (A_TickCount - g_RecStartTick) // 1000
    mins := elapsedSec // 60
    secs := Mod(elapsedSec, 60)
    timeStr := Format("{:02d}:{:02d}", mins, secs)
    GuiControl, RecHUD:, hRecTimeTxt, %timeStr%

    blink := Mod((A_TickCount - g_RecStartTick) // 500, 2)
    GuiControl, RecHUD:, hRecDotTxt, % (blink = 0) ? "●" : "○"
    return

OnRecStop:
    if (g_IsStopping)
        return
    PlayTickSound()
    WriteFileText(g_CmdFile, "STOP")
    EnterProcessingUI()
    return

OnRecCancel:
    if (g_IsStopping)
        return
    PlayTickSound()
    WriteFileText(g_CmdFile, "CANCEL")
    EnterProcessingUI(true)
    return

EnterProcessingUI(isCancel := false) {
    global g_IsStopping, g_SelectedMode, g_StopStartTick
    if (g_IsStopping)
        return
    g_IsStopping := true
    g_StopStartTick := A_TickCount
    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }
    GuiControl, RecHUD:, hRecDotTxt, ...
    msg := isCancel ? "جارٍ الإلغاء..." : (g_SelectedMode = "mp4" ? "جارٍ الحفظ..." : "تحويل GIF...")
    GuiControl, RecHUD:, hRecTimeTxt, %msg%
}

WatchRecorderProcess:
    Process, Exist, %g_PyPID%
    if (!ErrorLevel) {
        SetTimer, WatchRecorderProcess, Off
        SetTimer, UpdateRecHUD, Off
        if (g_CaptureModeApplied) {
            Flx_SetDynamicCursorCaptureMode(0)
            g_CaptureModeApplied := false
        }
        g_IsRecording := false
        FileDelete, %g_ActiveLockFile%
        HideRecordingHUD()
        Loop, 4 {
            Gui, SnipB%A_Index%:Destroy
        }

        res := ""
        if FileExist(g_ResultFile)
            FileRead, res, *P65001 %g_ResultFile%
        res := Trim(res)

        if (res = "CANCELLED" || res = "") {
            ShowCyberCapsule("تم إلغاء التسجيل", "لم يتم حفظ أي ملف", "تنبيه", "F59E0B", 1800)
            ExitApp
        }

        parts := StrSplit(res, "|")
        if (parts[1] = "OK" && parts.Length() >= 2) {
            filePath := parts[2]
            durStr   := (parts.Length() >= 3) ? parts[3] : ""
            sizeStr  := (parts.Length() >= 4) ? parts[4] : ""
            ShowCornerResultToast(filePath, durStr, sizeStr)
        } else {
            errMsg := (parts.Length() >= 2) ? parts[2] : "حدث خطأ أثناء التسجيل"
            ShowCyberCapsule("فشل التسجيل", errMsg, "خطأ", "F43F5E", 3000)
            ExitApp
        }
    }
    return

; -------------------------------------------------------------
; 4. Bottom-Right Corner Studio Action Toast (Open Video / Open Path)
; -------------------------------------------------------------
ShowCornerResultToast(filePath, durStr, sizeStr) {
    global g_SelectedMode, g_RecordedFile, g_ToastTicksLeft
    global hToast, hToastBord, hToastCloseBtn, hToastOpenBtn, hToastFolderBtn

    g_RecordedFile := filePath
    SplitPath, filePath, fileName

    accent := (g_SelectedMode = "mp4") ? "38BDF8" : "A855F7"
    badgeBg := (g_SelectedMode = "mp4") ? "152538" : "221832"
    badge  := (g_SelectedMode = "mp4") ? "فيديو MP4" : "صورة GIF"
    openLabel := (g_SelectedMode = "mp4") ? "فتح الفيديو" : "فتح الصورة"

    toastW := 412, toastH := 128
    SysGet, priMon, MonitorPrimary
    SysGet, wa, MonitorWorkArea, %priMon%
    toastX := waRight - toastW - 18
    toastY := waBottom - toastH - 18

    bordW := toastW + 2, bordH := toastH + 2
    bordX := toastX - 1, bordY := toastY - 1

    Gui, ToastBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhToastBord
    Gui, ToastBord:Color, 263047
    Gui, ToastBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% Hide
    WinSet, Region, 0-0 w%bordW% h%bordH% R12-12, ahk_id %hToastBord%

    Gui, Toast:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +HwndhToast
    Gui, Toast:Color, 141824

    ; Right-edge Studio vertical accent bar
    Gui, Toast:Add, Progress, -Theme x405 y12 w3 h104 Background%accent% Disabled

    ; Top Row: Close on left, Badge pill + Title on right
    Gui, Toast:Font, s9 Bold c7D88A3, Segoe UI
    Gui, Toast:Add, Text, x12 y12 w26 h22 Center BackgroundTrans vhToastCloseBtn gOnToastClose, ×

    Gui, Toast:Add, Progress, -Theme x42 y12 w78 h22 Background%badgeBg% Disabled
    Gui, Toast:Font, s8 Bold c%accent%, Segoe UI
    Gui, Toast:Add, Text, x42 y15 w78 h18 Center BackgroundTrans, %badge%

    Gui, Toast:Font, s10 Bold cF8FAFC, Segoe UI
    Gui, Toast:Add, Text, x126 y12 w268 h22 Right BackgroundTrans, تم حفظ التسجيل بنجاح

    ; Middle Row: Filename & metadata
    if (StrLen(fileName) > 42)
        dispName := SubStr(fileName, 1, 39) . "..."
    else
        dispName := fileName

    Gui, Toast:Font, s9 Bold cCBD5E1, Segoe UI
    Gui, Toast:Add, Text, x14 y42 w380 h20 Right BackgroundTrans, %dispName%

    meta := ""
    if (durStr != "")
        meta .= "المدة: " durStr
    if (sizeStr != "")
        meta .= (meta != "" ? "  •  " : "") "الحجم: " sizeStr
    meta .= (meta != "" ? "  •  " : "") "تم النسخ للحافظة"

    Gui, Toast:Font, s8 Normal c7D88A3, Segoe UI
    Gui, Toast:Add, Text, x14 y62 w380 h18 Right BackgroundTrans, %meta%

    ; Bottom Row: Action Buttons (Open Video | Open Folder)
    btnY := 86, btnH := 30
    openBg := (g_SelectedMode = "mp4") ? "1E3A5F" : "2B1D42"
    Gui, Toast:Add, Progress, -Theme x210 y%btnY% w184 h%btnH% Background%accent% Disabled
    Gui, Toast:Add, Progress, % "-Theme x211 y" (btnY + 1) " w182 h" (btnH - 2) " Background" openBg " Disabled"
    Gui, Toast:Font, s9 Bold cF0F4FF, Segoe UI
    Gui, Toast:Add, Text, % "x210 y" (btnY + 5) " w184 h20 Center BackgroundTrans vhToastOpenBtn gOnToastOpenVideo", %openLabel%

    Gui, Toast:Add, Progress, -Theme x14 y%btnY% w184 h%btnH% Background31394F Disabled
    Gui, Toast:Add, Progress, % "-Theme x15 y" (btnY + 1) " w182 h" (btnH - 2) " Background1C2131 Disabled"
    Gui, Toast:Font, s9 Bold cD8DFEE, Segoe UI
    Gui, Toast:Add, Text, % "x14 y" (btnY + 5) " w184 h20 Center BackgroundTrans vhToastFolderBtn gOnToastOpenFolder", فتح المسار

    Gui, Toast:Show, x%toastX% y%toastY% w%toastW% h%toastH% Hide
    WinSet, Region, 0-0 w%toastW% h%toastH% R11-11, ahk_id %hToast%

    soundDone := A_ScriptDir "\assets\ui_soft_done.wav"
    if FileExist(soundDone)
        SoundPlay, %soundDone%

    prevDHW := A_DetectHiddenWindows
    DetectHiddenWindows, On
    WinSet, Transparent, 0, ahk_id %hToastBord%
    WinSet, Transparent, 0, ahk_id %hToast%
    DetectHiddenWindows, %prevDHW%

    Gui, ToastBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% NoActivate
    Gui, Toast:Show, x%toastX% y%toastY% w%toastW% h%toastH% NoActivate

    Loop, 5 {
        alpha := (250 * A_Index) // 5
        WinSet, Transparent, %alpha%, ahk_id %hToastBord%
        WinSet, Transparent, %alpha%, ahk_id %hToast%
        Sleep, 15
    }

    g_ToastTicksLeft := 60
    SetTimer, ToastCountdownTick, 150
}

ToastCountdownTick:
    MouseGetPos,,, hHover
    if (hHover = hToast || hHover = hToastBord) {
        if (g_ToastTicksLeft < 15)
            g_ToastTicksLeft := 15
        return
    }
    g_ToastTicksLeft -= 1
    if (g_ToastTicksLeft <= 0) {
        SetTimer, ToastCountdownTick, Off
        CloseToastAndExit()
    }
    return

OnToastOpenVideo:
    SetTimer, ToastCountdownTick, Off
    if (g_RecordedFile != "" && FileExist(g_RecordedFile)) {
        Run, "%g_RecordedFile%"
    }
    CloseToastAndExit()
    return

OnToastOpenFolder:
    SetTimer, ToastCountdownTick, Off
    if (g_RecordedFile != "" && FileExist(g_RecordedFile)) {
        Run, explorer.exe /select`,"%g_RecordedFile%"
    } else if (g_RecordedFile != "") {
        SplitPath, g_RecordedFile,, dirOnly
        if FileExist(dirOnly)
            Run, explorer.exe "%dirOnly%"
    }
    CloseToastAndExit()
    return

OnToastClose:
    SetTimer, ToastCountdownTick, Off
    CloseToastAndExit()
    return

CloseToastAndExit() {
    global hToast, hToastBord
    Loop, 5 {
        alpha := 250 - ((250 * A_Index) // 5)
        try WinSet, Transparent, %alpha%, ahk_id %hToastBord%
        try WinSet, Transparent, %alpha%, ahk_id %hToast%
        Sleep, 15
    }
    Gui, Toast:Destroy
    Gui, ToastBord:Destroy
    ExitApp
}

; -------------------------------------------------------------
; 5. Utility & Cleanup Functions
; -------------------------------------------------------------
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

FindPythonW() {
    return Flx_FindPythonW()
}

HasFFmpeg() {
    EnvGet, pathVar, PATH
    Loop, Parse, pathVar, `;
    {
        p := Trim(A_LoopField, """ ") . "\ffmpeg.exe"
        if FileExist(p)
            return true
    }
    if FileExist(A_ScriptDir "\ffmpeg.exe") || FileExist(A_ScriptDir "\bin\ffmpeg.exe")
        return true
    if FileExist("C:\Program Files\ShareX\ffmpeg.exe")
        return true
    return false
}

PlayTickSound() {
    soundTick := A_ScriptDir "\assets\ui_soft_tick.wav"
    if FileExist(soundTick)
        SoundPlay, %soundTick%
}

WriteFileText(path, text) {
    f := FileOpen(path, "w", "UTF-8-RAW")
    if (IsObject(f)) {
        f.Write(text)
        f.Close()
        return true
    }
    try {
        if FileExist(path)
            FileDelete, %path%
        FileAppend, %text%, %path%, UTF-8-RAW
        return true
    }
    return false
}

SetAllSystemCursorsToCross() {
    static ocr := [32512, 32513, 32514, 32515, 32516, 32642, 32643, 32644, 32645, 32646, 32648, 32649, 32650]
    hCrossShared := DllCall("LoadCursor", "Ptr", 0, "Ptr", 32515, "Ptr")
    for _, id in ocr {
        hCopy := DllCall("CopyImage", "Ptr", hCrossShared, "UInt", 2, "Int", 0, "Int", 0, "UInt", 0, "Ptr")
        if (hCopy)
            DllCall("SetSystemCursor", "Ptr", hCopy, "UInt", id)
    }
}

RestoreAllSystemCursors() {
    DllCall("SystemParametersInfo", "UInt", 0x0057, "UInt", 0, "Ptr", 0, "UInt", 0)
}

RestoreCursor() {
    global g_DynamicCursorActive, g_CursorModified
    if (!g_CursorModified)
        return
    g_CursorModified := false
    if (g_DynamicCursorActive)
        NotifyDynamicCursor(-1)
    else
        RestoreAllSystemCursors()
}

NotifyDynamicCursor(role) {
    forceFile := A_ScriptDir "\DynamicCursor\config\force_role.txt"
    tempFile := A_Temp "\DynamicCursor_force_role.txt"
    if (role >= 0) {
        if FileExist(forceFile)
            FileDelete, %forceFile%
        FileAppend, %role%, %forceFile%
    } else {
        if FileExist(forceFile)
            FileDelete, %forceFile%
        if FileExist(tempFile)
            FileDelete, %tempFile%
    }
}

CleanUpOnExit(ExitReason, ExitCode) {
    global g_MyPID, g_ActiveLockFile, g_SelectLockFile, g_SelCmdFile, g_CmdFile, g_ResultFile, g_StateFile, g_PyPID, g_CaptureModeApplied
    if (g_CaptureModeApplied) {
        Flx_SetDynamicCursorCaptureMode(0)
        g_CaptureModeApplied := false
    }
    RestoreCursor()

    if FileExist(g_SelectLockFile) {
        FileRead, sp, *P65001 %g_SelectLockFile%
        if ((Trim(sp) + 0) = g_MyPID)
            FileDelete, %g_SelectLockFile%
    }
    if FileExist(g_ActiveLockFile) {
        FileRead, ap, *P65001 %g_ActiveLockFile%
        parts := StrSplit(Trim(ap), "|")
        if ((parts[1] + 0) = g_MyPID) {
            FileDelete, %g_ActiveLockFile%
            if (g_PyPID) {
                Process, Exist, %g_PyPID%
                if (ErrorLevel)
                    Process, Close, %g_PyPID%
            }
        }
    }
}
