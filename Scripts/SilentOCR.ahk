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

; Register clean exit handler immediately
OnExit("CleanUpOnExit")

; Initialize GDI+
global pToken := Gdip_Startup()
if (!pToken)
    ExitApp

; -------------------------------------------------------------
; Colors & Constants (Flx Studio Sky Theme for OCR)
; -------------------------------------------------------------
global NEON_CYAN     := 0xFF38BDF8
global BORDER_COLOR  := "38BDF8"
global BORDER_THICK  := 2

; -------------------------------------------------------------
; 1. Switch to Precision Crosshair (Matches Win+Shift+S & DynamicCursor)
; -------------------------------------------------------------
Process, Exist, DynamicCursor.exe
global g_DynamicCursorActive := ErrorLevel ? true : false

if (g_DynamicCursorActive) {
    Flx_NotifyDynamicCursor(5) ; Force Crosshair role in DynamicCursor.exe
} else {
    Flx_SetAllSystemCursorsToCross() ; Fallback to system cursor only if DynamicCursor is not running
}

; -------------------------------------------------------------
; 2. 4 Selection Border Windows (Zero Black Screen! 100% Transparent Interior)
; -------------------------------------------------------------
global hB1, hB2, hB3, hB4
Loop, 4 {
    Gui, SnipB%A_Index%:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhB%A_Index%
    Gui, SnipB%A_Index%:Color, %BORDER_COLOR%
    DllCall("SetWindowDisplayAffinity", "Ptr", hB%A_Index%, "UInt", 0x11)
}

; -------------------------------------------------------------
; 3. Hotkeys & Timers (Zero Tooltips, Zero White Boxes)
; -------------------------------------------------------------
Hotkey, *Esc, CancelSnip, On
Hotkey, *RButton, CancelSnip, On
Hotkey, *LButton, StartDrag, On
SetTimer, AutoTimeout, -30000 ; 30s auto cancel timeout

; Play Futuristic Cursor Activation Pulse (Instant Sci-Fi Feedback!)
PlayFlxInitFX:
MouseGetPos, initCurX, initCurY
Flx_PlayActivationFX(initCurX, initCurY, NEON_CYAN)
return

; -------------------------------------------------------------
; 4. Mouse Drag Selection Routine
; -------------------------------------------------------------
StartDrag:
    Gui, ActFx:Destroy
    Hotkey, *LButton, Off
    SetTimer, AutoTimeout, Off
    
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
    
    ; 1. Clean up borders immediately
    Loop, 4 {
        Gui, SnipB%A_Index%:Destroy
    }
    
    ; 2. Restore system cursors immediately
    if (g_DynamicCursorActive) {
        Flx_NotifyDynamicCursor(-1) ; Revert DynamicCursor to auto
    } else {
        Flx_RestoreAllSystemCursors()
    }
    
    ; Tiny drag / accidental click (< 8px) -> cancel cleanly
    if (lastW < 8 || lastH < 8) {
        ExitApp
    }
    
    ; 3. Fast capture cropped area directly from live screen (exclude DynamicCursor from capture)
    Flx_SetDynamicCursorCaptureMode(1, 35)
    pCrop := Gdip_BitmapFromScreen(rx "|" ry "|" lastW "|" lastH)
    Flx_SetDynamicCursorCaptureMode(0)
    if (!pCrop) {
        ExitApp
    }
    
    tempImg := A_Temp "\flx_snip_ocr.png"
    tempOut := A_Temp "\flx_ocr_out.txt"
    FileDelete, %tempImg%
    FileDelete, %tempOut%
    
    Gdip_SaveBitmapToFile(pCrop, tempImg)
    Gdip_DisposeImage(pCrop)
    
    ; 4. Play Futuristic Cyber Laser Scan & Particle Burst Effect!
    Flx_PlayCyberScanFX(rx, ry, lastW, lastH, NEON_CYAN)
    
    ; 5. Launch Python OCR Engine silently via pythonw.exe
    pyExe := Flx_FindPythonW()
    if (pyExe = "")
        pyExe := "pythonw.exe"
    
    pyScript := A_ScriptDir "\silent_ocr.py"
    q := Chr(34)
    cmd := q pyExe q " " q pyScript q " " q tempImg q " --out " q tempOut q
    RunWait, %cmd%, %A_ScriptDir%, Hide UseErrorLevel
    
    ; 6. Read Result
    resultText := ""
    if (FileExist(tempOut)) {
        FileRead, resultText, *P65001 %tempOut%
    }
    
    FileDelete, %tempImg%
    FileDelete, %tempOut%
    
    resultText := Trim(resultText)
    if (resultText != "") {
        Clipboard := resultText
        ShowCyberCapsule("تم نسخ النص بنجاح", resultText, "OCR", BORDER_COLOR, 2600)
    } else {
        ShowCyberCapsule("لم يتم تمييز أي نص", "تأكد من وضوح الحروف داخل مربع التحديد", "تنبيه", "F59E0B", 2200)
    }
    
    ExitApp

; -------------------------------------------------------------
; Cancellation & Cleanup Handlers
; -------------------------------------------------------------
AutoTimeout:
CancelSnip:
    Gui, ActFx:Destroy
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

CleanUpOnExit(ExitReason, ExitCode) {
    global pToken, g_DynamicCursorActive
    Flx_SetDynamicCursorCaptureMode(0)
    Flx_NotifyDynamicCursor(-1)
    if (!g_DynamicCursorActive)
        Flx_RestoreAllSystemCursors()
    if (pToken)
        Gdip_Shutdown(pToken)
}
