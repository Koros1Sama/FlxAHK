; ============================================================================
; AntigravityBadge.ahk — Minimal Top-Center Accent Line for Antigravity
; Draws a sleek 5px solid rounded line (~1/5 window width) at the top-center
; of the active Antigravity window to distinguish Pro 1 / Pro 2 / Pro 3 / Free.
; Works reliably even when Antigravity runs as Administrator (uses
; PROCESS_QUERY_LIMITED_INFORMATION + SbieApi_QueryProcess + UIAccess).
; ============================================================================
#NoEnv
#SingleInstance Force
#Persistent
#NoTrayIcon
SetBatchLines, -1
ListLines, Off

; Load SbieDll.dll once for sub-millisecond sandbox box lookup
global gSbieDll := DllCall("LoadLibrary", "Str", "C:\Program Files\Sandboxie-Plus\SbieDll.dll", "Ptr")

; BoxName -> Hex Accent Color
global gColors := {}
gColors["__HOST__"] := "3B82F6"  ; Pro 1 (sahool)         — Blue
gColors["AgyPro2"]  := "00FF88"  ; Pro 2 (KorosSama4)     — Green
gColors["AgyPro3"]  := "FFAA00"  ; Pro 3 (lameesaa2008)   — Orange
gColors["AgyPro4"]  := "B84DFF"  ; Pro 4                  — Purple
gColors["AgyFree"]  := "02F6F6"  ; Free  (littlefighter2) — Cyan

global gGuiHwnd := 0
global gVisible := false
global gCurrentKey := ""
global gLastX := -99999, gLastY := -99999, gLastW := -1

CreateLineGui()

; Event hook for instant (<10ms) switching between Antigravity windows
global gWinEventCb := RegisterCallback("OnWinEvent", "F")
global gHookFg := DllCall("user32\SetWinEventHook"
    , "UInt", 0x0003, "UInt", 0x0003
    , "Ptr", 0, "Ptr", gWinEventCb
    , "UInt", 0, "UInt", 0
    , "UInt", 0x0002, "Ptr")

SetTimer, SyncLinePosition, 160
OnExit("CleanupLine")

UpdateLine()
return

; ----------------------------------------------------------------------------
CreateLineGui() {
    global gGuiHwnd
    ; -DPIScale for exact physical coords; click-through (+E0x20), non-activating (+E0x08000000)
    Gui, AgyLine:New, +HwndgGuiHwnd -DPIScale -Caption +ToolWindow +AlwaysOnTop +E0x20 +E0x08000000
    Gui, AgyLine:Color, 3B82F6
}

OnWinEvent(hWinEventHook, event, hwnd, idObject, idChild, dwEventThread, dwmsEventTime) {
    SetTimer, DeferredLineUpdate, -15
}

DeferredLineUpdate:
    UpdateLine()
return

SyncLinePosition:
    UpdateLine()
return

; Works on Elevated (Admin) processes even from a non-elevated/UIAccess script!
GetProcessNameSafe(pid) {
    if (!pid)
        return ""
    hProc := DllCall("kernel32\OpenProcess", "UInt", 0x1000, "Int", 0, "UInt", pid, "Ptr") ; PROCESS_QUERY_LIMITED_INFORMATION
    if (!hProc)
        return ""
    VarSetCapacity(pathBuf, 1024, 0)
    size := 512
    ok := DllCall("kernel32\QueryFullProcessImageNameW", "Ptr", hProc, "UInt", 0, "Str", pathBuf, "UInt*", size)
    DllCall("kernel32\CloseHandle", "Ptr", hProc)
    if (!ok || pathBuf = "")
        return ""
    SplitPath, pathBuf, fileName
    return fileName
}

QuerySandboxBoxName(pid) {
    global gSbieDll
    if (!gSbieDll || !pid)
        return ""
    VarSetCapacity(boxBuf, 128, 0)
    rc := DllCall("SbieDll.dll\SbieApi_QueryProcess"
        , "Ptr", pid
        , "Str", boxBuf
        , "Ptr", 0
        , "Ptr", 0
        , "Ptr", 0
        , "Int")
    return (rc = 0 && boxBuf != "") ? boxBuf : ""
}

UpdateLine() {
    global gGuiHwnd, gColors, gVisible, gCurrentKey, gLastX, gLastY, gLastW

    fgHwnd := DllCall("user32\GetForegroundWindow", "Ptr")
    if (!fgHwnd || fgHwnd = gGuiHwnd) {
        if (!fgHwnd && gVisible)
            HideLine()
        return
    }

    pid := 0
    DllCall("user32\GetWindowThreadProcessId", "Ptr", fgHwnd, "UInt*", pid)
    procName := GetProcessNameSafe(pid)
    if (procName != "Antigravity.exe") {
        if (gVisible)
            HideLine()
        return
    }

    if (DllCall("user32\IsIconic", "Ptr", fgHwnd)) {
        if (gVisible)
            HideLine()
        return
    }

    VarSetCapacity(rc, 16, 0)
    if (!DllCall("user32\GetWindowRect", "Ptr", fgHwnd, "Ptr", &rc))
        return
    wx := NumGet(rc, 0, "Int")
    wy := NumGet(rc, 4, "Int")
    wr := NumGet(rc, 8, "Int")
    wb := NumGet(rc, 12, "Int")
    ww := wr - wx
    wh := wb - wy
    if (ww < 400 || wh < 250) {
        if (gVisible)
            HideLine()
        return
    }

    isMax := DllCall("user32\IsZoomed", "Ptr", fgHwnd)
    boxName := QuerySandboxBoxName(pid)
    key := (boxName != "" && gColors.HasKey(boxName)) ? boxName : "__HOST__"

    ; Exact 1/5 of window width, sleek 5px solid line centered at top edge
    lineW := Round(ww * 0.20)
    if (lineW < 180)
        lineW := 180
    if (lineW > 420)
        lineW := 420
    lineH := 5

    topY := (isMax && wy < 0 && wy > -24) ? 0 : wy
    centerX := wx + (ww - lineW) // 2

    if (key != gCurrentKey) {
        col := gColors[key]
        Gui, AgyLine:Color, %col%
        gCurrentKey := key
    }

    if (!gVisible || centerX != gLastX || topY != gLastY || lineW != gLastW) {
        Gui, AgyLine:Show, NoActivate x%centerX% y%topY% w%lineW% h%lineH%
        DllCall("user32\SetWindowPos", "Ptr", gGuiHwnd, "Ptr", -1, "Int", centerX, "Int", topY, "Int", lineW, "Int", lineH, "UInt", 0x0010)
        if (lineW != gLastW) {
            ; Flush top edge, softly rounded bottom tips
            hRgnTop := DllCall("gdi32\CreateRectRgn", "Int", 0, "Int", 0, "Int", lineW, "Int", 2, "Ptr")
            hRgnRnd := DllCall("gdi32\CreateRoundRectRgn", "Int", 0, "Int", 0, "Int", lineW + 1, "Int", lineH + 1, "Int", 6, "Int", 6, "Ptr")
            DllCall("gdi32\CombineRgn", "Ptr", hRgnRnd, "Ptr", hRgnRnd, "Ptr", hRgnTop, "Int", 2)
            DllCall("gdi32\DeleteObject", "Ptr", hRgnTop)
            DllCall("user32\SetWindowRgn", "Ptr", gGuiHwnd, "Ptr", hRgnRnd, "Int", 1)
        }
        gVisible := true
        gLastX := centerX
        gLastY := topY
        gLastW := lineW
    }
}

HideLine() {
    global gVisible
    Gui, AgyLine:Hide
    gVisible := false
}

CleanupLine(ExitReason, ExitCode) {
    global gHookFg, gSbieDll
    if (gHookFg)
        DllCall("user32\UnhookWinEvent", "Ptr", gHookFg)
    if (gSbieDll)
        DllCall("FreeLibrary", "Ptr", gSbieDll)
}
