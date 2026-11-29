; FlxCaptureFX.ahk — تأثيرات GDI+ البصرية الموحّدة بأسلوب Flx Studio (يتطلب تضمين Gdip.ahk مسبقًا)

; -------------------------------------------------------------------
; 1. تأثير تأكيد الالتقاط (Studio Capture Shutter Flash + Corner Brackets + Vector Check)
; يظهر فوراً فوق المنطقة المُلتقَطة ليؤكد بصرياً وصوتياً أنه تم التقاط اللقطة
; -------------------------------------------------------------------
Flx_PlayCaptureShutterFX(x, y, w, h, accentARGB := 0xFF38BDF8) {
    if (w < 16 || h < 16)
        return

    rgb := accentARGB & 0x00FFFFFF
    soundDone := Flx_ScriptsDir() "\assets\ui_soft_done.wav"
    if FileExist(soundDone)
        SoundPlay, %soundDone%

    Gui, ShutterFx:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x80000 +E0x20 +HwndhSh
    DllCall("SetWindowDisplayAffinity", "Ptr", hSh, "UInt", 0x11)
    Gui, ShutterFx:Show, x%x% y%y% w%w% h%h% NoActivate

    hbm := CreateDIBSection(w, h)
    hdc := CreateCompatibleDC()
    obm := SelectObject(hdc, hbm)
    G := Gdip_GraphicsFromHDC(hdc)
    Gdip_SetSmoothingMode(G, 4)

    cx := w * 0.5
    cy := h * 0.5
    bracketLen := (w < h ? w : h) // 5
    if (bracketLen > 28)
        bracketLen := 28
    if (bracketLen < 10)
        bracketLen := 10
    showBadge := (w >= 68 && h >= 68)

    steps := 14
    Loop, %steps% {
        t := A_Index / steps
        inv := 1.0 - t
        easeOut := 1.0 - (inv * inv)
        fadeAlpha := (t < 0.35) ? 1.0 : ((1.0 - t) / 0.65)
        if (fadeAlpha < 0.0)
            fadeAlpha := 0.0

        Gdip_GraphicsClear(G)

        ; 1. Soft crisp camera-shutter flash across captured rectangle (quick 0..40% decay)
        if (t <= 0.45) {
            flashA := Round(92 * (1.0 - (t / 0.45)))
            if (flashA > 0) {
                pFlash := Gdip_BrushCreateSolid((flashA << 24) | 0xFFFFFF)
                Gdip_FillRectangle(G, pFlash, 2, 2, w - 4, h - 4)
                Gdip_DeleteBrush(pFlash)
            }
        }

        ; 2. Subtle hairline frame
        frameA := Round(175 * fadeAlpha)
        if (frameA > 4) {
            pFrame := Gdip_CreatePen((frameA << 24) | rgb, 1.5)
            Gdip_DrawRectangle(G, pFrame, 1, 1, w - 3, h - 3)
            Gdip_DeletePen(pFrame)
        }

        ; 3. Precision machined L-shaped corner brackets locking inward
        inset := Round(2 + (1.0 - easeOut) * 6)
        brA := Round(245 * fadeAlpha)
        if (brA > 4) {
            pBr := Gdip_CreatePen((brA << 24) | rgb, 3)
            x1 := inset, y1 := inset
            x2 := w - 1 - inset, y2 := h - 1 - inset
            ; Top-Left
            Gdip_DrawLine(G, pBr, x1, y1, x1 + bracketLen, y1)
            Gdip_DrawLine(G, pBr, x1, y1, x1, y1 + bracketLen)
            ; Top-Right
            Gdip_DrawLine(G, pBr, x2, y1, x2 - bracketLen, y1)
            Gdip_DrawLine(G, pBr, x2, y1, x2, y1 + bracketLen)
            ; Bottom-Left
            Gdip_DrawLine(G, pBr, x1, y2, x1 + bracketLen, y2)
            Gdip_DrawLine(G, pBr, x1, y2, x1, y2 - bracketLen)
            ; Bottom-Right
            Gdip_DrawLine(G, pBr, x2, y2, x2 - bracketLen, y2)
            Gdip_DrawLine(G, pBr, x2, y2, x2, y2 - bracketLen)
            Gdip_DeletePen(pBr)
        }

        ; 4. Centered minimal Studio glass circle + clean vector checkmark (zero emoji)
        if (showBadge) {
            r := 21.0 + (easeOut * 2.0)
            bgA := Round(228 * fadeAlpha)
            ringA := Round(235 * fadeAlpha)
            chkA := Round(255 * fadeAlpha)
            if (bgA > 4) {
                pBg := Gdip_BrushCreateSolid((bgA << 24) | 0x141824)
                Gdip_FillEllipse(G, pBg, cx - r, cy - r, r * 2, r * 2)
                Gdip_DeleteBrush(pBg)

                pRing := Gdip_CreatePen((ringA << 24) | rgb, 2.0)
                Gdip_DrawEllipse(G, pRing, cx - r, cy - r, r * 2, r * 2)
                Gdip_DeletePen(pRing)

                pChk := Gdip_CreatePen((chkA << 24) | 0xF8FAFC, 2.6)
                Gdip_DrawLine(G, pChk, cx - 7, cy + 0.5, cx - 2, cy + 5.5)
                Gdip_DrawLine(G, pChk, cx - 2, cy + 5.5, cx + 8, cy - 5.5)
                Gdip_DeletePen(pChk)
            }
        }

        UpdateLayeredWindow(hSh, hdc, x, y, w, h, 255)
        Sleep, 16
    }

    SelectObject(hdc, obm)
    DeleteObject(hbm)
    DeleteDC(hdc)
    Gdip_DeleteGraphics(G)
    Gui, ShutterFx:Destroy
}

; -------------------------------------------------------------------
; 2. تأثير الالتقاط والمسح الدقيق (Studio Scan Frame — بديل راقٍ لليزر القديم)
; -------------------------------------------------------------------
Flx_PlayCyberScanFX(x, y, w, h, neonColor) {
    if (w < 20 || h < 20)
        return

    rgb := neonColor & 0x00FFFFFF
    Gui, CyberFx:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x80000 +E0x20 +HwndhFx
    DllCall("SetWindowDisplayAffinity", "Ptr", hFx, "UInt", 0x11)
    Gui, CyberFx:Show, x%x% y%y% w%w% h%h% NoActivate

    hbmF := CreateDIBSection(w, h)
    hdcF := CreateCompatibleDC()
    obmF := SelectObject(hdcF, hbmF)
    GF := Gdip_GraphicsFromHDC(hdcF)
    Gdip_SetSmoothingMode(GF, 4)

    bracketLen := (w < h ? w : h) // 5
    if (bracketLen > 24)
        bracketLen := 24
    if (bracketLen < 8)
        bracketLen := 8

    steps := 10
    Loop, %steps% {
        t := A_Index / steps
        fade := (t < 0.7) ? 1.0 : ((1.0 - t) / 0.3)
        if (fade < 0.0)
            fade := 0.0

        Gdip_GraphicsClear(GF)

        ; Brief initial shutter flash on first 3 frames
        if (A_Index <= 3) {
            flA := Round(64 * (1.0 - ((A_Index - 1) / 3.0)))
            pFl := Gdip_BrushCreateSolid((flA << 24) | 0xFFFFFF)
            Gdip_FillRectangle(GF, pFl, 2, 2, w - 4, h - 4)
            Gdip_DeleteBrush(pFl)
        }

        ; Clean precision outer hairline + corner brackets
        fA := Round(190 * fade)
        pBox := Gdip_CreatePen((fA << 24) | rgb, 1.5)
        Gdip_DrawRectangle(GF, pBox, 1, 1, w - 3, h - 3)
        Gdip_DeletePen(pBox)

        bA := Round(245 * fade)
        pBr := Gdip_CreatePen((bA << 24) | rgb, 2.5)
        x2 := w - 2, y2 := h - 2
        Gdip_DrawLine(GF, pBr, 1, 1, 1 + bracketLen, 1)
        Gdip_DrawLine(GF, pBr, 1, 1, 1, 1 + bracketLen)
        Gdip_DrawLine(GF, pBr, x2, 1, x2 - bracketLen, 1)
        Gdip_DrawLine(GF, pBr, x2, 1, x2, 1 + bracketLen)
        Gdip_DrawLine(GF, pBr, 1, y2, 1 + bracketLen, y2)
        Gdip_DrawLine(GF, pBr, 1, y2, 1, y2 - bracketLen)
        Gdip_DrawLine(GF, pBr, x2, y2, x2 - bracketLen, y2)
        Gdip_DrawLine(GF, pBr, x2, y2, x2, y2 - bracketLen)
        Gdip_DeletePen(pBr)

        ; Subtle glass sweep line (no harsh laser/dots)
        sweepY := Round(h * t)
        trailH := 16
        if (sweepY > 2) {
            trTop := (sweepY > trailH) ? (sweepY - trailH) : 2
            trH := sweepY - trTop
            trA := Round(42 * fade)
            pTr := Gdip_BrushCreateSolid((trA << 24) | rgb)
            Gdip_FillRectangle(GF, pTr, 2, trTop, w - 4, trH)
            Gdip_DeleteBrush(pTr)

            lnA := Round(210 * fade)
            pLn := Gdip_CreatePen((lnA << 24) | 0xE2E8F0, 1.5)
            Gdip_DrawLine(GF, pLn, 2, sweepY, w - 3, sweepY)
            Gdip_DeletePen(pLn)
        }

        UpdateLayeredWindow(hFx, hdcF, x, y, w, h, 255)
        Sleep, 15
    }

    SelectObject(hdcF, obmF)
    DeleteObject(hbmF)
    DeleteDC(hdcF)
    Gdip_DeleteGraphics(GF)
    Gui, CyberFx:Destroy
}

; -------------------------------------------------------------------
; 3. تأثير تنشيط المؤشر الدقيق (Studio Minimal Focus Ring — بدون نقاط عشوائية)
; -------------------------------------------------------------------
Flx_PlayActivationFX(cx, cy, neonColor) {
    size := 112
    x := cx - (size // 2)
    y := cy - (size // 2)

    soundTick := Flx_ScriptsDir() "\assets\ui_soft_tick.wav"
    if FileExist(soundTick)
        SoundPlay, %soundTick%

    Gui, ActFx:New, -Caption +AlwaysOnTop +ToolWindow -DPIScale +E0x80000 +E0x20 +HwndhAct
    DllCall("SetWindowDisplayAffinity", "Ptr", hAct, "UInt", 0x11)
    Gui, ActFx:Show, x%x% y%y% w%size% h%size% NoActivate

    hbm := CreateDIBSection(size, size)
    hdc := CreateCompatibleDC()
    obm := SelectObject(hdc, hbm)
    G := Gdip_GraphicsFromHDC(hdc)
    Gdip_SetSmoothingMode(G, 4)

    localCx := size * 0.5
    localCy := size * 0.5
    rgb := neonColor & 0x00FFFFFF

    steps := 10
    Loop, %steps% {
        if (GetKeyState("LButton", "P"))
            break

        Gdip_GraphicsClear(G)
        t := A_Index / steps
        inv := 1.0 - t
        ease := 1.0 - (inv * inv)
        alpha := Round(220 * inv)
        if (alpha < 0)
            alpha := 0

        radius := 10.0 + (ease * 36.0)
        pHalo := Gdip_CreatePen(((alpha // 3) << 24) | rgb, 4.0)
        Gdip_DrawEllipse(G, pHalo, localCx - radius, localCy - radius, radius * 2, radius * 2)
        Gdip_DeletePen(pHalo)

        pRing := Gdip_CreatePen((alpha << 24) | rgb, 1.8)
        Gdip_DrawEllipse(G, pRing, localCx - radius, localCy - radius, radius * 2, radius * 2)
        Gdip_DeletePen(pRing)

        UpdateLayeredWindow(hAct, hdc, x, y, size, size, 255)
        Sleep, 14
    }

    SelectObject(hdc, obm)
    DeleteObject(hbm)
    DeleteDC(hdc)
    Gdip_DeleteGraphics(G)
    Gui, ActFx:Destroy
}
