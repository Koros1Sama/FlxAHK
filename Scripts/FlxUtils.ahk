; FlxUtils.ahk — دوال مشتركة خفيفة لسكربتات FlxAHK (بدون اعتماديات رسومية / GDI+)

Flx_ScriptsDir() {
    SplitPath, A_LineFile,, _uDir
    if (!A_IsCompiled && _uDir != "" && FileExist(_uDir "\FlxUtils.ahk"))
        return _uDir
    if (FileExist(A_ScriptDir "\Scripts\FlxUtils.ahk"))
        return A_ScriptDir "\Scripts"
    return A_ScriptDir
}

Flx_HasArg(flag) {
    global A_Args
    StringLower, want, flag
    for _, arg in A_Args {
        StringLower, lowArg, arg
        if (lowArg = want)
            return true
    }
    return false
}

Flx_FindAhkExe(preferUIA := true) {
    dirs := []
    RegRead, installDir, HKLM\SOFTWARE\AutoHotkey, InstallDir
    if (!ErrorLevel && installDir != "")
        dirs.Push(RTrim(installDir, "\"))
    progDef := A_ProgramFiles "\AutoHotkey"
    if (dirs.Length() = 0 || dirs[1] != progDef)
        dirs.Push(progDef)

    names := preferUIA
        ? ["AutoHotkeyU64_UIA.exe", "AutoHotkeyU32_UIA.exe", "AutoHotkeyU64.exe", "AutoHotkeyU32.exe", "AutoHotkeyA32.exe", "AutoHotkey.exe"]
        : ["AutoHotkeyU64.exe", "AutoHotkeyU32.exe", "AutoHotkeyA32.exe", "AutoHotkey.exe"]

    for _, d in dirs {
        for _, n in names {
            cand := d "\" n
            if FileExist(cand)
                return cand
        }
    }
    return ""
}

Flx_FindPythonExe(exeName := "pythonw.exe") {
    localBest := ""
    bestVer := ""
    EnvGet, localApp, LOCALAPPDATA
    if (localApp != "") {
        Loop, Files, %localApp%\Programs\Python\Python*, D
        {
            cand := A_LoopFileFullPath "\" exeName
            if (FileExist(cand) && A_LoopFileName > bestVer) {
                bestVer := A_LoopFileName
                localBest := cand
            }
        }
        if (localBest != "")
            return localBest
    }

    for _, hive in ["HKCU", "HKLM"] {
        Loop, Reg, %hive%\SOFTWARE\Python\PythonCore, K
        {
            RegRead, instPath, %hive%\SOFTWARE\Python\PythonCore\%A_LoopRegName%\InstallPath
            if (!ErrorLevel && instPath != "") {
                cand := RTrim(instPath, "\") "\" exeName
                if FileExist(cand)
                    return cand
            }
        }
    }

    EnvGet, pathVar, PATH
    Loop, Parse, pathVar, `;
    {
        dir := Trim(A_LoopField, """ ")
        if (dir = "")
            continue
        cand := RTrim(dir, "\") "\" exeName
        if FileExist(cand)
            return cand
    }

    sDir := Flx_ScriptsDir()
    sibling := sDir "\..\.venv\Scripts\" exeName
    if FileExist(sibling)
        return sibling
    return ""
}

Flx_FindPythonW() {
    return Flx_FindPythonExe("pythonw.exe")
}

Flx_FindPython() {
    return Flx_FindPythonExe("python.exe")
}

Flx_SendDynamicCursorIPC(cmd) {
    if (SubStr(cmd, 0) != "`n")
        cmd .= "`n"
    VarSetCapacity(replyBuf, 256, 0)
    bytesRead := 0
    ok := DllCall("CallNamedPipeA"
        , "AStr", "\\.\pipe\DynamicCursorIPC"
        , "AStr", cmd
        , "UInt", StrLen(cmd)
        , "Ptr", &replyBuf
        , "UInt", 255
        , "UInt*", bytesRead
        , "UInt", 250)
    return (ok != 0)
}

Flx_NotifyDynamicCursor(role) {
    if (Flx_SendDynamicCursorIPC("FORCE " role "`n"))
        return true
    forceFile := Flx_ScriptsDir() "\DynamicCursor\config\force_role.txt"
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
    return true
}

Flx_SetAllSystemCursorsToCross() {
    static ocr := [32512, 32513, 32514, 32515, 32516, 32642, 32643, 32644, 32645, 32646, 32648, 32649, 32650]
    hCrossShared := DllCall("LoadCursor", "Ptr", 0, "Ptr", 32515, "Ptr")
    for _, id in ocr {
        hCopy := DllCall("CopyImage", "Ptr", hCrossShared, "UInt", 2, "Int", 0, "Int", 0, "UInt", 0, "Ptr")
        if (hCopy)
            DllCall("SetSystemCursor", "Ptr", hCopy, "UInt", id)
    }
}

Flx_RestoreAllSystemCursors() {
    DllCall("SystemParametersInfo", "UInt", 0x0057, "UInt", 0, "Ptr", 0, "UInt", 0)
}

Flx_IsShellWindow(winTitle := "A") {
    WinGetClass, activeClass, %winTitle%
    if (activeClass = "Progman" || activeClass = "WorkerW" || activeClass = "Shell_TrayWnd" || activeClass = "Shell_SecondaryTrayWnd")
        return true
    return false
}

Flx_IsConsoleWindow(winTitle := "A") {
    WinGet, exeName, ProcessName, %winTitle%
    WinGetClass, clsName, %winTitle%
    StringLower, exeLow, exeName
    if (exeLow = "windowsterminal.exe" || exeLow = "cmd.exe" || exeLow = "powershell.exe" || exeLow = "pwsh.exe" || exeLow = "wezterm-gui.exe" || exeLow = "alacritty.exe" || exeLow = "conemu64.exe" || exeLow = "conemu.exe" || exeLow = "mintty.exe" || exeLow = "putty.exe")
        return true
    if (clsName = "ConsoleWindowClass" || clsName = "CASCADIA_HOSTING_WINDOW_CLASS" || clsName = "VirtualConsoleClass" || clsName = "mintty" || clsName = "PuTTY")
        return true
    return false
}

Flx_ReleaseModifiers() {
    ; تحرير المفاتيح اللاصقة بعد اختصارات مثل Flx+Shift حتى لا يتحول ^c إلى ^+c (أو ^v إلى ^+v)
    Send, {Blind}{Shift Up}{Alt Up}{LWin Up}{RWin Up}
}

Flx_SendCopyShortcut(winTitle := "A") {
    isConsole := Flx_IsConsoleWindow(winTitle)
    Flx_ReleaseModifiers()
    Sleep, 15
    if (isConsole)
        Send, ^{Insert}
    else
        Send, ^c
}

Flx_GrabSelection(waitSec := 0.35, fallbackToClipboard := false) {
    saved := ClipboardAll
    Clipboard := ""
    Flx_SendCopyShortcut("A")
    ClipWait, %waitSec%
    sel := Clipboard
    Clipboard := saved
    saved := ""
    if (Trim(sel) != "")
        return sel
    if (fallbackToClipboard)
        return Clipboard
    return ""
}

; Temporary DynamicCursor capture-visibility override (zero visual flicker on user monitor):
;   mode = 1 -> force hidden in screen capture (WDA_EXCLUDEFROMCAPTURE)
;   mode = 2 -> force visible in screen capture (WDA_NONE)
;   mode = 0 -> restore user config default
Flx_SetDynamicCursorCaptureMode(mode := 0, settleMs := 0) {
    capFile := A_ScriptDir "\DynamicCursor\config\capture_exclude.txt"
    if (Flx_SendDynamicCursorIPC("CAPTURE_EXCLUDE " mode "`n")) {
        if (mode = 0 && FileExist(capFile))
            FileDelete, %capFile%
        return true
    }
    hOverlay := DllCall("FindWindow", "Str", "CursorOverlayClass", "Ptr", 0, "Ptr")
    if (!hOverlay) {
        hwndFile := A_ScriptDir "\DynamicCursor\config\overlay.hwnd"
        if FileExist(hwndFile) {
            FileRead, rawHwnd, %hwndFile%
            hOverlay := Trim(rawHwnd) + 0
        }
    }
    sent := 0
    if (hOverlay) {
        ; WM_SET_CAPTURE_EXCLUDE = WM_USER + 16 = 0x0410 (instant <1ms for UIAccess callers)
        sent := DllCall("PostMessage", "Ptr", hOverlay, "UInt", 0x0410, "Ptr", mode, "Ptr", 0)
    }
    if (sent) {
        if (mode = 0 && FileExist(capFile))
            FileDelete, %capFile%
        if (settleMs > 0)
            Sleep, %settleMs%
        return true
    }
    ; Non-UIA fallback via config\capture_exclude.txt (polled every 32ms by DynamicCursor)
    if (mode = 1 || mode = 2) {
        if FileExist(capFile)
            FileDelete, %capFile%
        FileAppend, %mode%, %capFile%
        if (settleMs > 0) {
            waitMs := (settleMs < 65) ? 65 : settleMs
            Sleep, %waitMs%
        }
    } else {
        if FileExist(capFile)
            FileDelete, %capFile%
    }
    return true
}
