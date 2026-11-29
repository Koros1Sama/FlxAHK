; -------------------------------------------------------------
; Flx Studio Floating Notification Capsule (Midnight Cobalt UI)
; Clean, emoji-free, anti-slop studio toast for FlxAHK scripts
; -------------------------------------------------------------
Flx_NormalizeStudioAccent(accentHex) {
    StringUpper, h, accentHex
    h := StrReplace(h, "#", "")
    if (h = "00E5FF" || h = "00B0FF")
        return "38BDF8"
    if (h = "00E676" || h = "00C853")
        return "22C55E"
    if (h = "FF9800" || h = "FFD600" || h = "FFC107")
        return "F59E0B"
    if (h = "FF1744" || h = "FF5252")
        return "F43F5E"
    if (h = "E040FB")
        return "A855F7"
    if (StrLen(h) != 6)
        return "38BDF8"
    return h
}

Flx_StudioBadgeBg(accentHex) {
    if (accentHex = "22C55E")
        return "132820"
    if (accentHex = "F59E0B")
        return "292112"
    if (accentHex = "F43F5E")
        return "2A1620"
    if (accentHex = "A855F7")
        return "221832"
    if (accentHex = "EC4899")
        return "2B1626"
    return "152538"
}

Flx_StripSlopSymbols(str) {
    ; Remove decorative emojis / dingbats while preserving Arabic, Latin, digits, punctuation
    ; Note: AHK v1 PCRE runs in UTF-8 mode (never use UTF-16 surrogates \x{D800}-\x{DFFF})
    out := RegExReplace(str, "[\x{1F000}-\x{1FFFF}\x{2600}-\x{27BF}\x{2300}-\x{23FF}\x{FE0E}\x{FE0F}]", "")
    if (ErrorLevel)
        out := str
    out2 := RegExReplace(out, "\s{2,}", " ")
    if (!ErrorLevel)
        out := out2
    return Trim(out)
}

ShowCyberCapsule(title, text, badge, accentHex := "38BDF8", displayMs := 2400) {
    acc := Flx_NormalizeStudioAccent(accentHex)
    badgeBg := Flx_StudioBadgeBg(acc)
    cleanTitle := Flx_StripSlopSymbols(title)
    cleanBadge := Flx_StripSlopSymbols(badge)
    cleanPreview := Flx_StripSlopSymbols(StrReplace(StrReplace(text, "`r", " "), "`n", " "))
    if (StrLen(cleanPreview) > 64)
        cleanPreview := SubStr(cleanPreview, 1, 61) . "..."

    capW := 468, capH := 76
    SysGet, priMon, MonitorPrimary
    SysGet, pri, Monitor, %priMon%
    priW := priRight - priLeft
    capX := priLeft + (priW - capW) // 2
    capY := priTop + 36

    ; 1. Subtle Studio Hairline Border (#23293A)
    bordW := capW + 2, bordH := capH + 2
    bordX := capX - 1, bordY := capY - 1
    Gui, CyberCapBord:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhCapBord
    Gui, CyberCapBord:Color, 263047
    DllCall("SetWindowDisplayAffinity", "Ptr", hCapBord, "UInt", 0x11)
    Gui, CyberCapBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% Hide
    WinSet, Region, 0-0 w%bordW% h%bordH% R12-12, ahk_id %hCapBord%

    ; 2. Main Midnight Cobalt Surface (#141824)
    Gui, CyberCap:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x20 +HwndhCap
    Gui, CyberCap:Color, 141824
    DllCall("SetWindowDisplayAffinity", "Ptr", hCap, "UInt", 0x11)

    ; Right-edge glowing vertical accent bar (Cursor Studio signature)
    Gui, CyberCap:Add, Progress, -Theme x461 y12 w3 h52 Background%acc% Disabled

    ; Clean tinted badge pill on the left
    if (cleanBadge != "") {
        Gui, CyberCap:Add, Progress, -Theme x14 y14 w78 h24 Background%badgeBg% Disabled
        Gui, CyberCap:Font, s9 Bold c%acc%, Segoe UI
        Gui, CyberCap:Add, Text, x14 y17 w78 h20 Center BackgroundTrans, %cleanBadge%
    }

    ; Crisp Studio title (right-aligned for RTL)
    Gui, CyberCap:Font, s10 Bold cF8FAFC, Segoe UI
    Gui, CyberCap:Add, Text, x100 y15 w350 h22 Right BackgroundTrans, %cleanTitle%

    ; Subtle muted subtitle / preview
    Gui, CyberCap:Font, s9 Normal c9BA6BC, Segoe UI
    Gui, CyberCap:Add, Text, x14 y43 w436 h22 Right BackgroundTrans, %cleanPreview%

    Gui, CyberCap:Show, x%capX% y%capY% w%capW% h%capH% Hide
    WinSet, Region, 0-0 w%capW% h%capH% R11-11, ahk_id %hCap%

    soundDone := A_ScriptDir "\assets\ui_soft_done.wav"
    if FileExist(soundDone)
        SoundPlay, %soundDone%

    prevDHW := A_DetectHiddenWindows
    DetectHiddenWindows, On
    WinSet, Transparent, 0, ahk_id %hCapBord%
    WinSet, Transparent, 0, ahk_id %hCap%
    DetectHiddenWindows, %prevDHW%

    Gui, CyberCapBord:Show, x%bordX% y%bordY% w%bordW% h%bordH% NoActivate
    Gui, CyberCap:Show, x%capX% y%capY% w%capW% h%capH% NoActivate

    ; Smooth fade-in
    Loop, 5 {
        alpha := (248 * A_Index) // 5
        WinSet, Transparent, %alpha%, ahk_id %hCapBord%
        WinSet, Transparent, %alpha%, ahk_id %hCap%
        Sleep, 14
    }

    Sleep, %displayMs%

    ; Smooth fade-out
    Loop, 5 {
        alpha := 248 - ((248 * A_Index) // 5)
        WinSet, Transparent, %alpha%, ahk_id %hCapBord%
        WinSet, Transparent, %alpha%, ahk_id %hCap%
        Sleep, 14
    }

    Gui, CyberCap:Destroy
    Gui, CyberCapBord:Destroy
}
