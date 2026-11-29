#NoEnv
#SingleInstance Force
SendMode Input
SetWorkingDir %A_ScriptDir%

; المسار الفائق السرعة عبر CursorStudio.exe (قبل قراءة ملفات INI أو الواجهات القديمة)
fastStudio := A_ScriptDir "\CursorStudio.exe"
fastArg := (A_Args.Length() >= 1) ? A_Args[1] : ""
if (FileExist(fastStudio)) {
    if (fastArg = "" || fastArg = "X" || fastArg = "x" || fastArg = "/toggle" || fastArg = "toggle") {
        Run, "%fastStudio%" --toggle, %A_ScriptDir%, Hide
        ExitApp
    } else if (fastArg = "/charm" || fastArg = "charm" || fastArg = "/spawn-charm") {
        Run, "%fastStudio%" --charm, %A_ScriptDir%, Hide
        ExitApp
    } else if (fastArg = "/clear-charms" || fastArg = "clear-charms") {
        Run, "%fastStudio%" --clear-charms, %A_ScriptDir%, Hide
        ExitApp
    } else if (fastArg = "/cycle" || fastArg = "cycle" || fastArg = "/next" || fastArg = "next") {
        Run, "%fastStudio%" --cycle, %A_ScriptDir%, Hide
        ExitApp
    } else if (fastArg = "/safe" || fastArg = "safe") {
        Run, "%fastStudio%" --safe, %A_ScriptDir%, Hide
        ExitApp
    } else if (fastArg = "/anime" || fastArg = "anime") {
        Run, "%fastStudio%" --anime, %A_ScriptDir%, Hide
        ExitApp
    } else if (fastArg = "/menu" || fastArg = "menu" || fastArg = "/gui" || InStr(fastArg, "+") || InStr(fastArg, "menu") || InStr(fastArg, "gui")) {
        Run, "%fastStudio%" --tab 0, %A_ScriptDir%
        ExitApp
    } else if (fastArg = "/tuning" || fastArg = "tuning" || fastArg = "/physics" || fastArg = "/dynamics" || fastArg = "/vfx" || fastArg = "/themevfx") {
        Run, "%fastStudio%" --tab 1, %A_ScriptDir%
        ExitApp
    } else if (fastArg = "/charms" || fastArg = "charms") {
        Run, "%fastStudio%" --tab 2, %A_ScriptDir%
        ExitApp
    } else if (fastArg = "/notifs" || fastArg = "notifs" || fastArg = "/vip" || fastArg = "vip") {
        Run, "%fastStudio%" --tab 3, %A_ScriptDir%
        ExitApp
    } else if (fastArg = "/games" || fastArg = "games") {
        Run, "%fastStudio%" --tab 4, %A_ScriptDir%
        ExitApp
    } else if (fastArg = "/hotkeys" || fastArg = "hotkeys") {
        Run, "%fastStudio%" --tab 5, %A_ScriptDir%
        ExitApp
    } else if (fastArg = "/sandbox" || fastArg = "sandbox") {
        Run, "%fastStudio%" --tab 6, %A_ScriptDir%
        ExitApp
    }
}

; ==============================================================================

; CursorSwitcher.ahk - مبدل المؤشرات الذكي المتكامل لبيئة FlxAHK (v2.2)

;

; الميزات:

; 1. زر الطوارئ (Flx + X):

;    تبديل فوري وحقيقي 100% بين الوضع الآمن ووضع الأنمي بحجم ومؤثر كل منهما.

; 2. الوضع الديناميكي التفاعلي (Dynamic Cursor v2.2):

;    - دعم كامل لجميع حالات وأشكال الماوس الـ 14 لكافة الثيمات بدون استثناء.

;    - تحكم مستقل لكل وضع (الآمن / الأنمي) تحت شريط الحجم الخاص به.

;    - تحجيم مباشر متناسق لحظي بدون أي وميض أو ظهور للمؤشر الخام.

;    - حماية مضاعفة ضد اختفاء الماوس بعد السبات (Sleep / Hibernate).

; 3. استوديو المؤشرات المرئي (Flx + Shift + X أو /menu).

; ==============================================================================
global iniFile := A_ScriptDir "\CursorSwitcher.ini"
global previewsDir := A_ScriptDir "\cursor_previews"
global cursorsBaseDir := "D:\Mouse Cursors\Cursors"
global dynDir := A_ScriptDir "\DynamicCursor"
global dynExe := dynDir "\DynamicCursor.exe"
global dynConfig := dynDir "\config\settings.ini"
global safeTheme := "Default"
global animeTheme := "arlecchino"
global safeSize := 32
global animeSize := 32
global safeDynamicCursor := 0
global safeDynamicMode := 0 ; 0 = Stretch, 1 = Rotate
global animeDynamicCursor := 0
global animeDynamicMode := 0 ; 0 = Stretch, 1 = Rotate

; إعدادات فيزياء الحركة التفاعلية والسلاسة
global physPreset := "Balanced"
global physStiffnessClose := 0.24
global physStiffnessMedium := 0.42
global physStiffnessFar := 0.65
global physStretchFactor := 0.025
global physMaxStretch := 2.2
global physTiltFactor := 1.2
global physMaxTilt := 22.0
global physFullscreenAutoHide := 1
global physFullscreenTimeoutMs := 2000
global physClickSquish := 1
global physClickSquishFactor := 0.18
global physClickParticles := 1
global physParticleStyle := 0
global physMotionTrail := 0
global physMotionTrailThreshold := 16.0
global physMotionTrailOpacity := 0.35
global physTooltipAvoidMode := 1
global physCharmFishing := 0
global physCharmPermanent := 0
global physCharmWeight := 1.0
global physShockwaveStyle := 0
global gActiveCursors := []

; تسجيل مراقب رسائل الطاقة لحماية الماوس بعد السبات
OnMessage(0x0218, "OnPowerBroadcast")

; قراءة الإعدادات
IniRead, safeTheme, %iniFile%, Settings, SafeTheme, Default
IniRead, animeTheme, %iniFile%, Settings, AnimeTheme, arlecchino
IniRead, cursorsBaseDir, %iniFile%, Settings, CursorsBaseDir, D:\Mouse Cursors\Cursors
IniRead, safeSize, %iniFile%, Settings, SafeCursorSize, 32
IniRead, animeSize, %iniFile%, Settings, AnimeCursorSize, 32

; قراءة إعدادات الحركة التفاعلية المستقلة
IniRead, legacyDyn, %iniFile%, Settings, DynamicCursor, 0
IniRead, legacyMode, %iniFile%, Settings, DynamicMode, 0
IniRead, safeDynamicCursor, %iniFile%, Settings, SafeDynamicCursor, %legacyDyn%
IniRead, safeDynamicMode, %iniFile%, Settings, SafeDynamicMode, %legacyMode%
IniRead, animeDynamicCursor, %iniFile%, Settings, AnimeDynamicCursor, 0
IniRead, animeDynamicMode, %iniFile%, Settings, AnimeDynamicMode, 0

; قراءة إعدادات فيزياء الحركة التفاعلية (settings.ini هو المصدر الموحد الأساسي عند وجوده)
if (FileExist(dynConfig)) {
    IniRead, physPreset, %iniFile%, Dynamics, Preset, Balanced
    IniRead, physStiffnessClose, %dynConfig%, Physics, StiffnessClose, 0.24
    IniRead, physStiffnessMedium, %dynConfig%, Physics, StiffnessMedium, 0.42
    IniRead, physStiffnessFar, %dynConfig%, Physics, StiffnessFar, 0.65
    IniRead, physStretchFactor, %dynConfig%, Physics, StretchFactor, 0.025
    IniRead, physMaxStretch, %dynConfig%, Physics, MaxStretch, 2.2
    IniRead, physTiltFactor, %dynConfig%, Physics, TiltFactor, 1.2
    IniRead, physMaxTilt, %dynConfig%, Physics, MaxTilt, 22.0
    IniRead, physFullscreenAutoHide, %dynConfig%, Idle, FullscreenAutoHide, 1
    IniRead, physFullscreenTimeoutMs, %dynConfig%, Idle, FullscreenIdleTimeoutMs, 2000
    IniRead, physClickSquish, %dynConfig%, Effects, ClickSquish, 0
    IniRead, physClickSquishFactor, %dynConfig%, Effects, ClickSquishFactor, 0.18
    IniRead, physClickParticles, %dynConfig%, Effects, ClickParticles, 1
    IniRead, physParticleStyle, %dynConfig%, Effects, ParticleStyle, 0
    IniRead, physMotionTrail, %dynConfig%, Effects, MotionTrail, 1
    IniRead, physMotionTrailThreshold, %dynConfig%, Effects, MotionTrailThreshold, 16.0
    IniRead, physMotionTrailOpacity, %dynConfig%, Effects, MotionTrailOpacity, 0.35
    IniRead, physTooltipAvoidMode, %dynConfig%, Tooltip, AvoidMode, 1
    IniRead, physCharmFishing, %dynConfig%, Charm, FishingMode, 1
    IniRead, physCharmPermanent, %dynConfig%, Charm, PermanentMode, 0
    IniRead, physCharmWeight, %dynConfig%, Charm, Weight, 1.0
    IniRead, physShockwaveStyle, %dynConfig%, Charm, ShockwaveStyle, 0
} else {
    IniRead, physPreset, %iniFile%, Dynamics, Preset, Balanced
    IniRead, physStiffnessClose, %iniFile%, Dynamics, StiffnessClose, 0.24
    IniRead, physStiffnessMedium, %iniFile%, Dynamics, StiffnessMedium, 0.42
    IniRead, physStiffnessFar, %iniFile%, Dynamics, StiffnessFar, 0.65
    IniRead, physStretchFactor, %iniFile%, Dynamics, StretchFactor, 0.025
    IniRead, physMaxStretch, %iniFile%, Dynamics, MaxStretch, 2.2
    IniRead, physTiltFactor, %iniFile%, Dynamics, TiltFactor, 1.2
    IniRead, physMaxTilt, %iniFile%, Dynamics, MaxTilt, 22.0
    IniRead, physFullscreenAutoHide, %iniFile%, Dynamics, FullscreenAutoHide, 1
    IniRead, physFullscreenTimeoutMs, %iniFile%, Dynamics, FullscreenIdleTimeoutMs, 2000
    IniRead, physClickSquish, %iniFile%, Dynamics, ClickSquish, 0
    IniRead, physClickSquishFactor, %iniFile%, Dynamics, ClickSquishFactor, 0.18
    IniRead, physClickParticles, %iniFile%, Dynamics, ClickParticles, 1
    IniRead, physParticleStyle, %iniFile%, Dynamics, ParticleStyle, 0
    IniRead, physMotionTrail, %iniFile%, Dynamics, MotionTrail, 1
    IniRead, physMotionTrailThreshold, %iniFile%, Dynamics, MotionTrailThreshold, 16.0
    IniRead, physMotionTrailOpacity, %iniFile%, Dynamics, MotionTrailOpacity, 0.35
    IniRead, physTooltipAvoidMode, %iniFile%, Dynamics, TooltipAvoidMode, 1
    IniRead, physCharmFishing, %iniFile%, Dynamics, CharmFishingMode, 1
    IniRead, physCharmPermanent, %iniFile%, Dynamics, CharmPermanentMode, 0
    IniRead, physCharmWeight, %iniFile%, Dynamics, CharmWeight, 1.0
    IniRead, physShockwaveStyle, %iniFile%, Dynamics, ShockwaveStyle, 0
}

; فحص المعاملات
arg1 := (A_Args.Length() >= 1) ? A_Args[1] : ""
studioExe := A_ScriptDir "\CursorStudio.exe"
if (arg1 = "/charm" || arg1 = "charm" || arg1 = "/spawn-charm") {
    if (!SendDynamicCursorIPC("SPAWN_CHARM")) {
        TrayTip, FlxAHK DynamicCursor, ⚠️ فعّل المؤشر التفاعلي (Dynamic Cursor) أولاً لعرض الميداليات!, 3, 2
    }
    ExitApp
}
if (arg1 = "/clear-charms" || arg1 = "clear-charms") {
    SendDynamicCursorIPC("CLEAR_CHARMS")
    ExitApp
}
isMenuRequested := (arg1 = "/menu" || arg1 = "menu" || arg1 = "/gui" || InStr(arg1, "+") || InStr(arg1, "menu") || InStr(arg1, "gui"))

if (isMenuRequested) {
    if (FileExist(studioExe)) {
        Run, "%studioExe%" --tab 0, %A_ScriptDir%
        ExitApp
    }
    ShowVisualGUI()
    return
}

if (arg1 = "/isolate" || arg1 = "isolate" || arg1 = "/quarantine" || arg1 = "quarantine" || arg1 = "/toggle-quarantine" || arg1 = "toggle-quarantine") {
    ToggleAnimeQuarantine()
    ExitApp
}

if (arg1 = "/tuning" || arg1 = "tuning" || arg1 = "/physics" || arg1 = "/dynamics") {
    if (FileExist(studioExe)) {
        Run, "%studioExe%" --tab 1, %A_ScriptDir%
        ExitApp
    }
    ShowDynamicsTuningGUI()
    return
}

if (arg1 = "/charms" || arg1 = "charms") {
    if (FileExist(studioExe)) {
        Run, "%studioExe%" --tab 2, %A_ScriptDir%
        ExitApp
    }
}

if (arg1 = "/notifs" || arg1 = "notifs" || arg1 = "/vip" || arg1 = "vip") {
    if (FileExist(studioExe)) {
        Run, "%studioExe%" --tab 3, %A_ScriptDir%
        ExitApp
    }
}

if (arg1 = "/games" || arg1 = "games") {
    if (FileExist(studioExe)) {
        Run, "%studioExe%" --tab 4, %A_ScriptDir%
        ExitApp
    }
}

if (arg1 = "/hotkeys" || arg1 = "hotkeys") {
    if (FileExist(studioExe)) {
        Run, "%studioExe%" --tab 5, %A_ScriptDir%
        ExitApp
    }
}

if (arg1 = "/sandbox" || arg1 = "sandbox") {
    if (FileExist(studioExe)) {
        Run, "%studioExe%" --tab 6, %A_ScriptDir%
        ExitApp
    }
    ShowCursorSandboxGUI()
    return
}

if (arg1 = "/vfx" || arg1 = "/themevfx" || arg1 = "themevfx") {
    if (FileExist(studioExe)) {
        Run, "%studioExe%" --tab 1, %A_ScriptDir%
        ExitApp
    }
    ShowThemeVFXMatrixGUI()
    return
}

if (arg1 = "/cycle" || arg1 = "cycle" || arg1 = "/next" || arg1 = "next") {
    CycleNextTheme()
    ExitApp
}

if (arg1 = "/safe" || arg1 = "safe") {
    ApplyThemeMode("Safe")
    ExitApp
}

if (arg1 = "/anime" || arg1 = "anime") {
    ApplyThemeMode("Anime")
    ExitApp
}

if (arg1 = "/init" || arg1 = "init" || arg1 = "/startup" || arg1 = "startup" || arg1 = "/apply" || arg1 = "apply" || arg1 = "/restore" || arg1 = "restore") {
    ApplyThemeMode(GetCurrentActiveMode())
    ExitApp
}

; ------------------------------------------------------------------------------

; زر الطوارئ (Flx + X): تبديل فوري وصامت

; ------------------------------------------------------------------------------
realCurrentMode := GetCurrentActiveMode()

if (realCurrentMode = "Anime") {
    ApplyThemeMode("Safe")

} else {
    ApplyThemeMode("Anime")
}
ExitApp

; ==============================================================================

; دوال تطبيق المؤشرات وإدارة الأوضاع

; ==============================================================================

GetCurrentActiveMode() {
    global iniFile
    IniRead, mode, %iniFile%, Settings, CurrentMode, Safe
    return (mode = "Anime") ? "Anime" : "Safe"
}

ApplyThemeMode(targetMode) {
    global iniFile, dynConfig, safeTheme, animeTheme, safeSize, animeSize
    global safeDynamicCursor, safeDynamicMode, animeDynamicCursor, animeDynamicMode
    global physParticleStyle
    targetMode := (targetMode = "Anime") ? "Anime" : "Safe"
    IniWrite, %targetMode%, %iniFile%, Settings, CurrentMode
    isDyn := (targetMode = "Anime") ? animeDynamicCursor : safeDynamicCursor
    dynM  := (targetMode = "Anime") ? animeDynamicMode : safeDynamicMode
    tTheme := (targetMode = "Anime") ? animeTheme : safeTheme
    tSize  := (targetMode = "Anime") ? animeSize  : safeSize
    eff := GetThemeVFX(tTheme, (targetMode = "Safe"))
    physParticleStyle := eff
    IniWrite, %eff%, %iniFile%, Dynamics, ParticleStyle
    IniWrite, %eff%, %dynConfig%, Effects, ParticleStyle
    swapCode := (targetMode = "Anime") ? 2 : 1
    IniWrite, % (isDyn ? 1 : 0), %dynConfig%, Physics, DynamicEffects
    StartDynamicCursor(dynM, tTheme, tSize, isDyn ? 1 : 0)
    if (isDyn) {
        SendDynamicCursorIPC("SWAP " swapCode)
    }
    return true
}

; ==============================================================================

; وظائف التبديل الدوري السريع بين ثيمات الوضع النشط (Safe أو Anime)

; ==============================================================================

CycleNextTheme() {
    global iniFile, safeTheme, animeTheme, safeSize, animeSize, dynConfig
    global safeDynamicCursor, safeDynamicMode, animeDynamicCursor, animeDynamicMode
    global physParticleStyle
    currMode := GetCurrentActiveMode()
    currentThemeId := (currMode = "Anime") ? animeTheme : safeTheme
    currentSize    := (currMode = "Anime") ? animeSize  : safeSize
    currentDynMode := (currMode = "Anime") ? animeDynamicMode : safeDynamicMode
    isDyn          := (currMode = "Anime") ? animeDynamicCursor : safeDynamicCursor
    list := GetThemeList(currMode)
    if (list.Length() = 0)
        return
    ; تحديد موقع الثيم الحالي في القائمة (المطابقة الدقيقة أولاً لتجنب التداخل بين ellen-joe و chibi و pixel)
    currentIndex := 0
    cleanCurrent := StrReplace(currentThemeId, "/", "\")

    Loop, % list.Length() {
        cleanItem := StrReplace(list[A_Index].id, "/", "\")

        if (cleanItem = cleanCurrent) {
            currentIndex := A_Index
            break
        }
    }
    ; محاولة ثانوية إذا لم تنجح المطابقة الدقيقة (مثل اختلاف المسار الفرعي)

    if (currentIndex = 0) {

        Loop, % list.Length() {
            cleanItem := StrReplace(list[A_Index].id, "/", "\")

            if (InStr(cleanCurrent, cleanItem) || InStr(cleanItem, cleanCurrent)) {
                currentIndex := A_Index
                break
            }
        }
    }
    ; الانتقال للثيم التالي بشكل دوري
    nextIndex := (currentIndex >= list.Length() || currentIndex = 0) ? 1 : (currentIndex + 1)
    newTheme := list[nextIndex]
    ; حفظ وتطبيق الثيم الجديد ونمط مؤثر النقر المتناسق معه تلقائياً
    eff := GetThemeVFX(newTheme.id, (currMode = "Safe"))
    physParticleStyle := eff
    IniWrite, %eff%, %iniFile%, Dynamics, ParticleStyle
    IniWrite, %eff%, %dynConfig%, Effects, ParticleStyle

    if (currMode = "Anime") {
        animeTheme := newTheme.id
        IniWrite, % newTheme.id, %iniFile%, Settings, AnimeTheme

    } else {
        safeTheme := newTheme.id
        IniWrite, % newTheme.id, %iniFile%, Settings, SafeTheme
    }
    swapCode := (currMode = "Anime") ? 2 : 1
    IniWrite, % (isDyn ? 1 : 0), %dynConfig%, Physics, DynamicEffects
    StartDynamicCursor(currentDynMode, newTheme.id, currentSize, isDyn ? 1 : 0)
    if (isDyn) {
        SendDynamicCursorIPC("SWAP " swapCode)
    }
}

GetThemeList(category) {
    global iniFile
    list := []

    if (category = "Safe") {
        list.Push({"id": "Default", "name": "Windows Aero"})
        list.Push({"id": "Point.er Pack\Point.er White", "name": "Point.er White"})
        list.Push({"id": "Point.er Pack\Point.er Black", "name": "Point.er Black"})
        list.Push({"id": "DIM v4 - InfraRed", "name": "DIM InfraRed"})
        list.Push({"id": "DIM Violet", "name": "DIM Violet"})

    } else {
        IniRead, isIso, %iniFile%, Settings, AnimeIsolated, 0

        if (!isIso) {
            list.Push({"id": "ellen-joe", "name": "Ellen Joe"})
            list.Push({"id": "ellen-joe-chibi", "name": "Ellen (Chibi)"})
            list.Push({"id": "ellen-joe-pixel", "name": "Ellen (Pixel)"})
            list.Push({"id": "kurumi-tokisaki", "name": "Kurumi Tokisaki"})
            list.Push({"id": "furina-genshin-impact\Windows", "name": "Furina (Genshin)"})
        }
        list.Push({"id": "arlecchino", "name": "Arlecchino"})
        list.Push({"id": "Hollow Knight - Hornet Cursor", "name": "Hornet (Hollow)"})
    }
    ; إضافة أي ثيمات مثبتة ديناميكياً من قسم [InstalledThemes]
    IniRead, installedSection, %iniFile%, InstalledThemes
    if (category = "Anime") {
        IniRead, isIsoList, %iniFile%, Settings, AnimeIsolated, 0
    } else {
        isIsoList := 0
    }

    if (installedSection != "ERROR" && installedSection != "") {
        Loop, Parse, installedSection, `n, `r

        {

            if (InStr(A_LoopField, "=")) {
                tParts := StrSplit(A_LoopField, "=")
                tId := Trim(tParts[1])
                meta := StrSplit(Trim(tParts[2]), "|")
                tCat := (meta.Length() >= 1) ? meta[1] : "Anime"
                tName := (meta.Length() >= 2) ? meta[2] : tId

                if (tCat = category) {
                    if (category = "Anime" && isIsoList && tId != "arlecchino" && !InStr(tId, "Hornet")) {
                        continue
                    }
                    alreadyExists := false

                    for _, existing in list {

                        if (existing.id = tId) {
                            alreadyExists := true
                            break
                        }
                    }

                    if (!alreadyExists) {
                        list.Push({"id": tId, "name": tName})
                    }
                }
            }
        }
    }
    return list
}

GetLogicalCursorBaseSize(physSize) {
    dpi := (A_ScreenDPI > 0) ? A_ScreenDPI : 96
    baseSz := Round(physSize * 96 / dpi)
    if (baseSz < 32)
        baseSz := 32
    if (baseSz > 96)
        baseSz := 96
    return baseSz
}

ApplyThemeByName(themeName, cursorSize := 32) {
    global gActiveCursors
    if (cursorSize < 32)
        cursorSize := 32
    ; 1. تحديث قيمة الحجم في الريجستري (محسوبة بنسبة 96 DPI لمنع التضخم المضاعف)
    regBaseSize := GetLogicalCursorBaseSize(cursorSize)
    RegWrite, REG_DWORD, HKCU, Control Panel\Cursors, CursorBaseSize, %regBaseSize%
    ; 2. كتابة مسارات المؤشرات وتجهيز قائمة gActiveCursors
    if (themeName = "Default" || themeName = "Windows Default" || themeName = "")
        success := ApplyDefaultWindowsTheme()
    else
        success := ApplyCustomThemeFromDir(themeName)
    ; 3. التحجيم الفعلي الحقيقي لجميع الحالات الـ 14 مباشرة عبر SetSystemCursor

    for _, item in gActiveCursors {

        if (item.ocr > 0 && item.path && FileExist(item.path)) {
            ScaleRealCursor(item.path, cursorSize, item.ocr)
        }
    }
    ; 4. تحريك خفي لتحديث المؤشر فقط إذا لم يكن المستخدم يضغط الماوس حالياً

    if (!GetKeyState("LButton", "P")) {
        MouseMove, 1, 0, 0, R
        MouseMove, -1, 0, 0, R
    }
    return success
}

ScaleRealCursor(filePath, size, ocrId) {
    if (!filePath || !FileExist(filePath))
        return false
    ; IMAGE_CURSOR = 2, LR_LOADFROMFILE = 0x0010
    hCur := DllCall("LoadImage", "Ptr", 0, "Str", filePath, "UInt", 2, "Int", size, "Int", size, "UInt", 0x0010, "Ptr")

    if (hCur) {
        DllCall("SetSystemCursor", "Ptr", hCur, "UInt", ocrId)
        return true
    }
    return false
}

GetThemeDynamicFolder(themeId) {
    global iniFile, dynDir
    IniRead, isIso, %iniFile%, Settings, AnimeIsolated, 0
    if (isIso) {
        if InStr(themeId, "chibi") || InStr(themeId, "pixel") || InStr(themeId, "ellen") || InStr(themeId, "kurumi") || InStr(themeId, "furina")
            return "arlecchino"
        topPart := StrSplit(themeId, "\")[1]
        if (!FileExist(dynDir "\themes\" themeId "\pointer.png") && FileExist("D:\Mouse Cursors\Hidden_Anime_Backup\" topPart))
            return "arlecchino"
    }
    if FileExist(dynDir "\themes\" themeId "\pointer.png")
        return themeId
    if InStr(themeId, "White")
        return "Point.er White"
    if InStr(themeId, "Black")
        return "Point.er Black"
    if InStr(themeId, "InfraRed")
        return "DIM InfraRed"
    if InStr(themeId, "Violet")
        return "DIM Violet"
    if InStr(themeId, "chibi")
        return "ellen-joe-chibi"
    if InStr(themeId, "pixel")
        return "ellen-joe-pixel"
    if InStr(themeId, "ellen")
        return "ellen-joe"
    if InStr(themeId, "kurumi")
        return "kurumi-tokisaki"
    if InStr(themeId, "furina")
        return "furina-genshin-impact"
    if InStr(themeId, "arlecchino")
        return "arlecchino"
    if InStr(themeId, "Hornet") || InStr(themeId, "Hollow")
        return "hornet"
    if FileExist(dynDir "\themes\" themeId)
        return themeId
    return "Default"
}

SyncThemeToDynamicCursor(themeId) {
    global dynDir
    folderName := GetThemeDynamicFolder(themeId)
    srcDir := dynDir "\themes\" folderName
    configDir := dynDir "\config"

    if !FileExist(srcDir) {
        genScript := A_ScriptDir "\..\generate_all_theme_assets.py"

        if FileExist(genScript) {
            pyC := Flx_FindPython()
            if (pyC = "")
                pyC := "python.exe"
            RunWait, "%pyC%" "%genScript%", %A_ScriptDir%, Hide
        }
    }

    if FileExist(srcDir) {
        FileCopy, %srcDir%\*.png, %configDir%, 1

        if FileExist(srcDir "\theme.ini") {
            FileCopy, %srcDir%\theme.ini, %configDir%\theme.ini, 1
        }
    }
}

SendDynamicCursorIPC(cmd) {
    pipeName := "\\.\pipe\DynamicCursorIPC"
    hPipe := DllCall("CreateFile", "Str", pipeName, "UInt", 0x40000000, "UInt", 0, "Ptr", 0, "UInt", 3, "UInt", 0, "Ptr", 0, "Ptr")
    if (hPipe = -1) {
        DllCall("WaitNamedPipe", "Str", pipeName, "UInt", 150)
        hPipe := DllCall("CreateFile", "Str", pipeName, "UInt", 0x40000000, "UInt", 0, "Ptr", 0, "UInt", 3, "UInt", 0, "Ptr", 0, "Ptr")
    }
    if (hPipe != -1) {
        cmdStr := cmd . "`n"
        bytes := StrPut(cmdStr, "UTF-8") - 1
        VarSetCapacity(buf, bytes + 1, 0)
        StrPut(cmdStr, &buf, bytes, "UTF-8")
        DllCall("WriteFile", "Ptr", hPipe, "Ptr", &buf, "UInt", bytes, "UInt*", written, "Ptr", 0)
        DllCall("CloseHandle", "Ptr", hPipe)
        return true
    }
    return false
}

WaitDynamicCursorIPC(timeoutMs := 3000) {
    pipeName := "\\.\pipe\DynamicCursorIPC"
    startTick := A_TickCount
    while ((A_TickCount - startTick) < timeoutMs) {
        if DllCall("WaitNamedPipe", "Str", pipeName, "UInt", 50)
            return true
        Sleep, 30
    }
    return false
}

StartDynamicCursor(mode := 0, theme := "", size := 32, dynEffects := -1) {
    global dynExe, dynDir, dynConfig, safeTheme, safeSize, animeTheme, animeSize
    global safeDynamicMode, animeDynamicMode, safeDynamicCursor, animeDynamicCursor
    global physParticleStyle, iniFile
    if (!FileExist(dynExe))
        return
    curr := GetCurrentActiveMode()

    if (theme = "") {
        theme := (curr = "Anime") ? animeTheme : safeTheme
        size  := (curr = "Anime") ? animeSize  : safeSize
        mode  := (curr = "Anime") ? animeDynamicMode : safeDynamicMode
    }
    if (dynEffects = -1) {
        dynEffects := (curr = "Anime") ? (animeDynamicCursor ? 1 : 0) : (safeDynamicCursor ? 1 : 0)
    }
    ; 1. مزامنة مجلد الثيم للمحرك (نسخ صور الـ 14 دوراً)
    SyncThemeToDynamicCursor(theme)
    ; 1.2 تحديث نمط مؤثرات النقر (VFX) ليتوافق دائماً وتلقائياً مع الثيم المختار
    physParticleStyle := GetThemeVFX(theme, (curr = "Safe"))
    IniWrite, %physParticleStyle%, %iniFile%, Dynamics, ParticleStyle
    IniWrite, %physParticleStyle%, %dynConfig%, Effects, ParticleStyle
    ; 2. الحفاظ على settings.ini كمصدر وحيد عند وجوده (وكتابته فقط في أول تشغيل)
    if (!FileExist(dynConfig)) {
        ApplyAndBroadcastPhysics(false)
    }
    IniWrite, %mode%, %dynConfig%, Physics, SimulationMode
    IniWrite, %dynEffects%, %dynConfig%, Physics, DynamicEffects
    IniWrite, %size%, %dynConfig%, Appearance, CursorSize
    IniWrite, %theme%, %dynConfig%, Appearance, ActiveThemeName
    ; 2.5 تحديث الريجستري (الحجم ومسارات الثيم بنسبة 96 DPI لمنع التضخم المضاعف في UAC / النظام)
    regBaseSize := GetLogicalCursorBaseSize(size)
    RegWrite, REG_DWORD, HKCU, Control Panel\Cursors, CursorBaseSize, %regBaseSize%
    if (theme = "Default" || theme = "Windows Default" || theme = "")
        ApplyDefaultWindowsTheme()
    else
        ApplyCustomThemeFromDir(theme)
    ; 3. إذا كان المحرك قيد التشغيل بالفعل، نرسل أمر التفعيل/السكون وإعادة التحميل اللحظي وتحديث الحجم عبر الـ Named Pipe
    if (SendDynamicCursorIPC("PAUSE 0")) {
        SendDynamicCursorIPC("DYNAMIC " dynEffects)
        SendDynamicCursorIPC("CMD 1002")
        SendDynamicCursorIPC("SIZE " size " 1")
        return
    }
    ; 4. تشغيل الأداة وانتظار جاهزية قناة الاتصال المباشرة (عبر حاجز UIAccess)
    Run, "%dynExe%", %dynDir%
    if (WaitDynamicCursorIPC(3000)) {
        SendDynamicCursorIPC("PAUSE 0")
        SendDynamicCursorIPC("DYNAMIC " dynEffects)
        SendDynamicCursorIPC("SIZE " size " 1")
    } else {
        DllCall("SystemParametersInfo", "UInt", 0x2029, "UInt", 0, "Ptr", regBaseSize, "UInt", 0)
        DllCall("SystemParametersInfo", "UInt", 0x0057, "UInt", 0, "Ptr", 0, "UInt", 2)
        ApplyThemeByName(theme, size)
    }
}

StopDynamicCursor() {
    Process, Exist, DynamicCursor.exe

    if (ErrorLevel) {
        ; Send QUIT_SILENT via Named Pipe so DynamicCursor shuts down and restores preloaded cursors cleanly
        SendDynamicCursorIPC("QUIT_SILENT")
        Process, WaitClose, DynamicCursor.exe, 1.5
        Process, Exist, DynamicCursor.exe

        if (ErrorLevel) {
            SendDynamicCursorIPC("CLOSE")
            Process, WaitClose, DynamicCursor.exe, 1
        }
        Process, Exist, DynamicCursor.exe

        if (ErrorLevel) {
            Process, Close, DynamicCursor.exe
            Process, WaitClose, DynamicCursor.exe, 1
            DllCall("SystemParametersInfo", "UInt", 0x0057, "UInt", 0, "Ptr", 0, "UInt", 2)
        }
    }
}

HideWindowsCursors() {
    global dynDir
    invCur := dynDir "\invisible.cur"
    if (!FileExist(invCur))
        return
    ocrList := [32512, 32649, 32513, 32514, 32515, 32516, 32642, 32643, 32644, 32645, 32646, 32648, 32650, 32651]

    for _, ocr in ocrList {
        ScaleRealCursor(invCur, 32, ocr)
    }
}

OnPowerBroadcast(wParam, lParam) {
    global safeTheme, safeSize, animeTheme, animeSize
    global safeDynamicCursor, safeDynamicMode, animeDynamicCursor, animeDynamicMode
    ; PBT_APMSUSPEND = 0x0004

    if (wParam = 0x0004) {
        curr := GetCurrentActiveMode()
        tTheme := (curr = "Anime") ? animeTheme : safeTheme
        tSize  := (curr = "Anime") ? animeSize  : safeSize
        ApplyThemeByName(tTheme, tSize)
    }
    ; PBT_APMRESUMEAUTOMATIC = 0x0012, PBT_APMRESUMESUSPEND = 0x0007

    else if (wParam = 0x0012 || wParam = 0x0007) {
        Sleep, 600
        curr := GetCurrentActiveMode()
        isDyn := (curr = "Anime") ? animeDynamicCursor : safeDynamicCursor

        if (isDyn) {
            dynM   := (curr = "Anime") ? animeDynamicMode : safeDynamicMode
            tTheme := (curr = "Anime") ? animeTheme : safeTheme
            tSize  := (curr = "Anime") ? animeSize  : safeSize
            StartDynamicCursor(dynM, tTheme, tSize)

        } else {
            tTheme := (curr = "Anime") ? animeTheme : safeTheme
            tSize  := (curr = "Anime") ? animeSize  : safeSize
            ApplyThemeByName(tTheme, tSize)
        }
    }
    return true
}

ApplyDefaultWindowsTheme() {
    global gActiveCursors
    gActiveCursors := []
    defDir := "C:\Windows\cursors"
    defaultList := [ {"reg": "Arrow", "ocr": 32512, "file": "aero_arrow.cur"}
                   , {"reg": "Hand", "ocr": 32649, "file": "aero_link.cur"}
                   , {"reg": "IBeam", "ocr": 32513, "file": "beam_r.cur"}
                   , {"reg": "Wait", "ocr": 32514, "file": "aero_busy.ani"}
                   , {"reg": "Crosshair", "ocr": 32515, "file": "cross_r.cur"}
                   , {"reg": "UpArrow", "ocr": 32516, "file": "aero_up.cur"}
                   , {"reg": "SizeNWSE", "ocr": 32642, "file": "aero_nwse.cur"}
                   , {"reg": "SizeNESW", "ocr": 32643, "file": "aero_nesw.cur"}
                   , {"reg": "SizeWE", "ocr": 32644, "file": "aero_ew.cur"}
                   , {"reg": "SizeNS", "ocr": 32645, "file": "aero_ns.cur"}
                   , {"reg": "SizeAll", "ocr": 32646, "file": "aero_move.cur"}
                   , {"reg": "No", "ocr": 32648, "file": "aero_unavail.cur"}
                   , {"reg": "AppStarting", "ocr": 32650, "file": "aero_working.ani"}
                   , {"reg": "Help", "ocr": 32651, "file": "aero_helpsel.cur"}
                   , {"reg": "NWPen", "ocr": 0, "file": "aero_pen.cur"} ]

    for _, item in defaultList {
        p := defDir "\" item.file

        if FileExist(p) {
            RegWrite, REG_SZ, HKCU, Control Panel\Cursors, % item.reg, %p%
            if (item.ocr > 0)
                gActiveCursors.Push({"ocr": item.ocr, "path": p})
        }
    }
    RegWrite, REG_SZ, HKCU, Control Panel\Cursors, Pin,
    RegWrite, REG_SZ, HKCU, Control Panel\Cursors, Person,
    RegWrite, REG_SZ, HKCU, Control Panel\Cursors, , Windows Default
    RegWrite, REG_DWORD, HKCU, Control Panel\Cursors, Scheme Source, 2
    return true
}

ApplyCustomThemeFromDir(themeRelPath) {
    global cursorsBaseDir, gActiveCursors
    gActiveCursors := []
    targetFolder := cursorsBaseDir "\" themeRelPath
    if !FileExist(targetFolder)
        return false
    ; مسح أي قيم متبقية لأدوار إضافية من ثيمات سابقة لمنع بقاء مؤشرات قديمة بالريجستري
    RegWrite, REG_SZ, HKCU, Control Panel\Cursors, NWPen,
    RegWrite, REG_SZ, HKCU, Control Panel\Cursors, Pin,
    RegWrite, REG_SZ, HKCU, Control Panel\Cursors, Person,

    infPath := FindInfFile(targetFolder)
    if (!infPath)
        return ApplyCustomCursorsFuzzy(targetFolder, themeRelPath)
    SplitPath, infPath,, infDir
    strings := ParseInfStrings(infPath)
    roleMap := [ {"reg": "Arrow", "ocr": 32512, "keys": ["pointer"]}
               , {"reg": "Hand", "ocr": 32649, "keys": ["link", "hand"]}
               , {"reg": "IBeam", "ocr": 32513, "keys": ["text"]}
               , {"reg": "Wait", "ocr": 32514, "keys": ["busy"]}
               , {"reg": "Crosshair", "ocr": 32515, "keys": ["precision", "cross"]}
               , {"reg": "UpArrow", "ocr": 32516, "keys": ["alternate", "uparrow"]}
               , {"reg": "SizeNWSE", "ocr": 32642, "keys": ["dgn1", "sizenwse"]}
               , {"reg": "SizeNESW", "ocr": 32643, "keys": ["dgn2", "sizenesw"]}
               , {"reg": "SizeWE", "ocr": 32644, "keys": ["horz", "sizewe"]}
               , {"reg": "SizeNS", "ocr": 32645, "keys": ["vert", "sizens"]}
               , {"reg": "SizeAll", "ocr": 32646, "keys": ["move", "sizeall"]}
               , {"reg": "No", "ocr": 32648, "keys": ["unavailable", "unavailiable", "no"]}
               , {"reg": "AppStarting", "ocr": 32650, "keys": ["working", "work"]}
               , {"reg": "Help", "ocr": 32651, "keys": ["help"]}
               , {"reg": "NWPen", "ocr": 0, "keys": ["handwriting", "hand", "nwpen"]}
               , {"reg": "Pin", "ocr": 0, "keys": ["pin", "location"]}
               , {"reg": "Person", "ocr": 0, "keys": ["person"]} ]
    appliedCount := 0

    for idx, item in roleMap {
        regKey := item.reg
        ocrId := item.ocr
        fileName := ""

        for _, k in item.keys {

            if (strings.HasKey(k) && strings[k] != "") {
                fileName := strings[k]
                break
            }
        }

        if (fileName != "") {
            curPath := infDir "\" fileName

            if FileExist(curPath) {
                RegWrite, REG_SZ, HKCU, Control Panel\Cursors, %regKey%, %curPath%
                appliedCount++
                if (ocrId > 0)
                    gActiveCursors.Push({"ocr": ocrId, "path": curPath})
            }
        }
    }
    schemeName := strings.HasKey("scheme_name") ? strings["scheme_name"] : themeRelPath
    RegWrite, REG_SZ, HKCU, Control Panel\Cursors, , %schemeName%
    RegWrite, REG_DWORD, HKCU, Control Panel\Cursors, Scheme Source, 1
    return (appliedCount > 0)
}

ApplyCustomCursorsFuzzy(targetFolder, themeRelPath) {
    global gActiveCursors
    gActiveCursors := []
    allFiles := []
    Loop, Files, %targetFolder%\*.ani, R
        allFiles.Push({"path": A_LoopFileFullPath, "name": A_LoopFileName, "ext": "ani"})
    Loop, Files, %targetFolder%\*.cur, R
        allFiles.Push({"path": A_LoopFileFullPath, "name": A_LoopFileName, "ext": "cur"})
    if (allFiles.Length() = 0)
        return false

    fuzzyMap := [ {"reg": "AppStarting", "ocr": 32650, "pats": ["work", "appstart", "background"]}
                , {"reg": "No", "ocr": 32648, "pats": ["unavail", "no", "forbid", "ban", "block"]}
                , {"reg": "SizeNWSE", "ocr": 32642, "pats": ["dgn1", "nwse", "diag1", "diagonal1"]}
                , {"reg": "SizeNESW", "ocr": 32643, "pats": ["dgn2", "nesw", "diag2", "diagonal2"]}
                , {"reg": "SizeWE", "ocr": 32644, "pats": ["horz", "horizontal", "sizewe", "ew"]}
                , {"reg": "SizeNS", "ocr": 32645, "pats": ["vert", "vertical", "sizens", "ns"]}
                , {"reg": "SizeAll", "ocr": 32646, "pats": ["move", "sizeall", "drag"]}
                , {"reg": "Crosshair", "ocr": 32515, "pats": ["precision", "cross", "aim"]}
                , {"reg": "IBeam", "ocr": 32513, "pats": ["text", "beam", "ibeam"]}
                , {"reg": "Help", "ocr": 32651, "pats": ["help", "question"]}
                , {"reg": "Wait", "ocr": 32514, "pats": ["busy", "wait", "load", "spin"]}
                , {"reg": "Hand", "ocr": 32649, "pats": ["link", "hand", "finger"]}
                , {"reg": "UpArrow", "ocr": 32516, "pats": ["alternate", "uparrow", "alt"]}
                , {"reg": "Arrow", "ocr": 32512, "pats": ["pointer", "normal", "arrow", "default"]} ]

    appliedCount := 0
    matchedArrow := false
    for _, item in fuzzyMap {
        bestPath := ""
        bestScore := -1
        for _, f in allFiles {
            StringLower, lname, % f.name
            for pIdx, pat in item.pats {
                if InStr(lname, pat) {
                    score := (100 - pIdx) * 10 + (f.ext = "ani" ? 5 : 0)
                    if (score > bestScore) {
                        bestScore := score
                        bestPath := f.path
                    }
                    break
                }
            }
        }
        if (bestPath != "") {
            RegWrite, REG_SZ, HKCU, Control Panel\Cursors, % item.reg, %bestPath%
            gActiveCursors.Push({"ocr": item.ocr, "path": bestPath})
            appliedCount++
            if (item.ocr = 32512)
                matchedArrow := true
        }
    }
    if (!matchedArrow) {
        fallbackPath := allFiles[1].path
        RegWrite, REG_SZ, HKCU, Control Panel\Cursors, Arrow, %fallbackPath%
        gActiveCursors.Push({"ocr": 32512, "path": fallbackPath})
        appliedCount++
    }
    RegWrite, REG_SZ, HKCU, Control Panel\Cursors, , %themeRelPath%
    RegWrite, REG_DWORD, HKCU, Control Panel\Cursors, Scheme Source, 1
    return (appliedCount > 0)
}

FindInfFile(themeDir) {
    if FileExist(themeDir "\install.inf")
        return themeDir "\install.inf"
    if FileExist(themeDir "\Install.inf")
        return themeDir "\Install.inf"
    if FileExist(themeDir "\.Install.inf")
        return themeDir "\.Install.inf"
    if FileExist(themeDir "\(Installer).inf")
        return themeDir "\(Installer).inf"
    Loop, Files, %themeDir%\*.inf
        return A_LoopFileFullPath
    if FileExist(themeDir "\Windows\install.inf")
        return themeDir "\Windows\install.inf"
    if FileExist(themeDir "\Windows\Install.inf")
        return themeDir "\Windows\Install.inf"
    Loop, Files, %themeDir%\*.inf, R
    {
        if !InStr(A_LoopFileFullPath, "\Static\")
            return A_LoopFileFullPath
    }
    Loop, Files, %themeDir%\*.inf, R
        return A_LoopFileFullPath
    return ""
}

ParseInfStrings(infPath) {
    strings := {}
    FileRead, content, %infPath%
    if ErrorLevel
        return strings
    inStrings := false
    Loop, Parse, content, `n, `r

    {
        line := Trim(A_LoopField)
        if (line = "" || SubStr(line, 1, 1) = ";")
            continue

        if RegExMatch(line, "i)^\s*\[Strings\]") {
            inStrings := true
            continue
        }

        if (inStrings && RegExMatch(line, "^\s*\[")) {
            inStrings := false
            break
        }

        if (inStrings) {
            pos := InStr(line, "=")

            if (pos > 1) {
                k := Trim(SubStr(line, 1, pos - 1))
                v := Trim(SubStr(line, pos + 1))
                v := Trim(v, """ ")
                StringLower, k, k
                strings[k] := v
            }
        }
    }
    return strings
}

; ==============================================================================

; استوديو المؤشرات المرئي (Visual Studio GUI)

; ==============================================================================

ShowVisualGUI() {
    global
    CheckAndRunAutoInstaller()
    currentMode := GetCurrentActiveMode()
    modeDisplay := (currentMode = "Anime") ? "Active: [Anime]" : "Active: [Safe]"
    safeList := [ {"id": "Default", "name": "Windows Aero", "pic": "default.png", "x": 42}
                , {"id": "Point.er Pack\Point.er White", "name": "Point.er White", "pic": "pointer_white.png", "x": 166}
                , {"id": "Point.er Pack\Point.er Black", "name": "Point.er Black", "pic": "pointer_black.png", "x": 286}
                , {"id": "DIM v4 - InfraRed", "name": "DIM InfraRed", "pic": "dim_infrared.png", "x": 406}
                , {"id": "DIM Violet", "name": "DIM Violet", "pic": "dim_violet.png", "x": 530} ]
    IniRead, isIso, %iniFile%, Settings, AnimeIsolated, 0

    if (isIso) {
        animeList := [ {"id": "arlecchino", "name": "Arlecchino", "pic": "arlecchino.png", "x": 166, "y": 285}
                     , {"id": "Hollow Knight - Hornet Cursor", "name": "Hornet (Hollow)", "pic": "hornet.png", "x": 406, "y": 285} ]

    } else {
        animeList := [ {"id": "ellen-joe", "name": "Ellen Joe", "pic": "ellen_joe.png", "x": 65, "y": 255}
                     , {"id": "ellen-joe-chibi", "name": "Ellen (Chibi)", "pic": "ellen_joe_chibi.png", "x": 212, "y": 255}
                     , {"id": "ellen-joe-pixel", "name": "Ellen (Pixel)", "pic": "ellen_joe_pixel.png", "x": 359, "y": 255}
                     , {"id": "kurumi-tokisaki", "name": "Kurumi Tokisaki", "pic": "kurumi.png", "x": 506, "y": 255}
                     , {"id": "furina-genshin-impact\Windows", "name": "Furina (Genshin)", "pic": "furina.png", "x": 65, "y": 338}
                     , {"id": "arlecchino", "name": "Arlecchino", "pic": "arlecchino.png", "x": 212, "y": 338}
                     , {"id": "Hollow Knight - Hornet Cursor", "name": "Hornet (Hollow)", "pic": "hornet.png", "x": 359, "y": 338} ]
    }
    ; قراءة وتثبيت الثيمات المضافة تلقائياً عبر AutoInstall
    IniRead, installedSection, %iniFile%, InstalledThemes

    if (installedSection != "ERROR" && installedSection != "") {
        Loop, Parse, installedSection, `n, `r

        {

            if (InStr(A_LoopField, "=")) {
                tParts := StrSplit(A_LoopField, "=")
                tId := Trim(tParts[1])
                meta := StrSplit(Trim(tParts[2]), "|")
                tCat := (meta.Length() >= 1) ? meta[1] : "Anime"
                tName := (meta.Length() >= 2) ? meta[2] : tId
                tPic := (meta.Length() >= 3) ? meta[3] : "default.png"
                alreadySafe := false

                for _, it in safeList {

                    if (it.id = tId) {
                        alreadySafe := true
                        break
                    }
                }
                alreadyAnime := false

                for _, it in animeList {

                    if (it.id = tId) {
                        alreadyAnime := true
                        break
                    }
                }

                if (!alreadySafe && !alreadyAnime) {

                    if (tCat = "Safe") {
                        safeList.Push({"id": tId, "name": tName, "pic": tPic, "x": 42 + (Mod(safeList.Length(), 5) * 122)})

                    } else if (!isIso || tId = "arlecchino" || InStr(tId, "Hornet")) {
                        rowIdx := Floor(animeList.Length() / 4)
                        colIdx := Mod(animeList.Length(), 4)
                        animeList.Push({"id": tId, "name": tName, "pic": tPic, "x": 65 + (colIdx * 147), "y": 255 + (rowIdx * 83)})
                    }
                }
            }
        }
    }
    Gui, CursorGUI:Destroy
    Gui, CursorGUI:+AlwaysOnTop -MaximizeBox
    Gui, CursorGUI:Color, 1F1F1F, 1F1F1F
    ; العنوان وشريط الحالة
    Gui, CursorGUI:Font, s11 Bold cWhite, Segoe UI
    Gui, CursorGUI:Add, Text, x16 y12 w350 h24, FlxAHK Cursor Studio
    Gui, CursorGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, CursorGUI:Add, Text, x380 y14 w220 h20 Right vStatusLabel, %modeDisplay%
    ; --------------------------------------------------------------------------
    ; 1. قسم الوضع الآمن
    ; --------------------------------------------------------------------------
    Gui, CursorGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, CursorGUI:Add, GroupBox, x16 y40 w588 h180,  Safe Cursors [Safe]

    for idx, item in safeList {
        x := item.x
        picPath := previewsDir "\" item.pic
        Gui, CursorGUI:Add, Picture, x%x% y62 w48 h48 Center gOnSafeItemClick vSafePic_%idx%, %picPath%
        name := item.name
        tx := x - 22
        color := (safeTheme = item.id) ? "c58A6FF Bold" : "cE0E0E0 Normal"
        Gui, CursorGUI:Font, s8 %color%, Segoe UI
        Gui, CursorGUI:Add, Text, x%tx% y114 w92 h28 Center gOnSafeItemClick vSafeTxt_%idx%, %name%
    }
    ; شريط حجم المؤشر الآمن
    Gui, CursorGUI:Font, s9 Normal cAAAAAA, Segoe UI

    Gui, CursorGUI:Add, Text, x30 y150 w120 h22, Safe Cursor Size:
    Gui, CursorGUI:Add, Slider, x150 y146 w270 h30 vSafeSlider Range32-96 Line8 Page16 ToolTipBottom gOnSafeSliderChange, %safeSize%
    Gui, CursorGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, CursorGUI:Add, Text, x435 y150 w140 h22 vSafeSizeText, %safeSize% px
    ; خيارات الحركة التفاعلية للوضع الآمن
    safeChkState := (safeDynamicCursor ? "Checked" : "")
    safeRadStretch := (safeDynamicMode = 0 ? "Checked" : "")
    safeRadRotate := (safeDynamicMode = 1 ? "Checked" : "")
    Gui, CursorGUI:Font, s8 Bold c58A6FF, Segoe UI
    Gui, CursorGUI:Add, CheckBox, x30 y184 w170 h22 vSafeDynCheck gOnSafeDynCheckChange %safeChkState%, Enable Dynamic Effect
    Gui, CursorGUI:Font, s8 Normal cE0E0E0, Segoe UI
    Gui, CursorGUI:Add, Radio, Group x205 y184 w120 h22 vSafeDynModeStretch gOnSafeDynModeChange %safeRadStretch%, Fluid Stretch
    Gui, CursorGUI:Add, Radio, x330 y184 w145 h22 vSafeDynModeRotate gOnSafeDynModeChange %safeRadRotate%, 3D Tilt / Rotate
    Gui, CursorGUI:Font, s8 Bold c58A6FF, Segoe UI
    Gui, CursorGUI:Add, Button, x485 y182 w105 h24 gOnOpenDynamicsStudio, ⚙ Tuning...
    ; --------------------------------------------------------------------------
    ; 2. قسم مؤشرات الأنمي والألعاب
    ; --------------------------------------------------------------------------
    groupTitle := isIso ? "  Anime Cursors [Active: 🔒 Quarantined / 2 Allowed] " : "  Anime & Gaming Cursors [Anime] "
    groupColor := isIso ? "cFF5555" : "cFF79C6"
    Gui, CursorGUI:Font, s9 Bold %groupColor%, Segoe UI
    Gui, CursorGUI:Add, GroupBox, x16 y230 w588 h265, %groupTitle%

    for idx, item in animeList {
        x := item.x
        y := item.y
        picPath := previewsDir "\" item.pic
        Gui, CursorGUI:Add, Picture, x%x% y%y% w48 h48 Center gOnAnimeItemClick vAnimePic_%idx%, %picPath%
        name := item.name
        tx := x - 31
        ty := y + 50
        color := (animeTheme = item.id) ? "cFF79C6 Bold" : "cE0E0E0 Normal"
        Gui, CursorGUI:Font, s8 %color%, Segoe UI
        Gui, CursorGUI:Add, Text, x%tx% y%ty% w110 h24 Center gOnAnimeItemClick vAnimeTxt_%idx%, %name%
    }
    ; شريط حجم مؤشر الأنمي
    Gui, CursorGUI:Font, s9 Normal cAAAAAA, Segoe UI

    Gui, CursorGUI:Add, Text, x30 y420 w120 h22, Anime Cursor Size:
    Gui, CursorGUI:Add, Slider, x150 y416 w270 h30 vAnimeSlider Range32-96 Line8 Page16 ToolTipBottom gOnAnimeSliderChange, %animeSize%
    Gui, CursorGUI:Font, s9 Bold cFF79C6, Segoe UI
    Gui, CursorGUI:Add, Text, x435 y420 w140 h22 vAnimeSizeText, %animeSize% px
    ; خيارات الحركة التفاعلية لمؤشرات الأنمي
    animeChkState := (animeDynamicCursor ? "Checked" : "")
    animeRadStretch := (animeDynamicMode = 0 ? "Checked" : "")
    animeRadRotate := (animeDynamicMode = 1 ? "Checked" : "")
    Gui, CursorGUI:Font, s8 Bold cFF79C6, Segoe UI
    Gui, CursorGUI:Add, CheckBox, x30 y458 w170 h22 vAnimeDynCheck gOnAnimeDynCheckChange %animeChkState%, Enable Dynamic Effect
    Gui, CursorGUI:Font, s8 Normal cE0E0E0, Segoe UI
    Gui, CursorGUI:Add, Radio, Group x205 y458 w120 h22 vAnimeDynModeStretch gOnAnimeDynModeChange %animeRadStretch%, Fluid Stretch
    Gui, CursorGUI:Add, Radio, x330 y458 w145 h22 vAnimeDynModeRotate gOnAnimeDynModeChange %animeRadRotate%, 3D Tilt / Rotate
    Gui, CursorGUI:Font, s8 Bold cFF79C6, Segoe UI
    Gui, CursorGUI:Add, Button, x485 y456 w105 h24 gOnOpenDynamicsStudio, ⚙ Tuning...
    ; --------------------------------------------------------------------------
    ; 3. شريط الأزرار السفلية
    ; --------------------------------------------------------------------------
    Gui, CursorGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, CursorGUI:Add, Button, x16 y504 w140 h34 gOnGUIPanicSwap, ⚡ Panic Swap
    Gui, CursorGUI:Add, Button, x166 y504 w140 h34 gOnOpenDynamicsStudio, 🎛 Dynamics Studio
    Gui, CursorGUI:Add, Button, x316 y504 w140 h34 gOnOpenSandbox, 🔍 Fullscreen Sandbox
    Gui, CursorGUI:Add, Button, x466 y504 w138 h34 gOnGUIOpenAutoInstall, 📥 Auto-Install Drop
    isoBtnText := isIso ? "🔓 استعادة الأنمي" : "🔒 عزل الأنمي (Backup)"
    isoBtnColor := isIso ? "c50FA7B" : "cFF5555"
    Gui, CursorGUI:Add, Button, x16 y546 w140 h32 gOnOpenThemeVFXMatrix, 🎨 Theme VFX
    Gui, CursorGUI:Add, Button, x166 y546 w140 h32 gOnGUIOpenFolder, 📁 Cursors Folder
    Gui, CursorGUI:Font, s9 Bold %isoBtnColor%, Segoe UI
    Gui, CursorGUI:Add, Button, x316 y546 w140 h32 gOnToggleAnimeQuarantine, %isoBtnText%
    Gui, CursorGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, CursorGUI:Add, Button, x466 y546 w138 h32 gOnGUIClose, ✕ Close Window
    Gui, CursorGUI:Show, w620 h590, FlxAHK Cursor Studio
}

UpdateGUIHighlights() {
    global safeList, animeList, safeTheme, animeTheme

    Loop, % safeList.Length() {
        isMatch := (safeTheme = safeList[A_Index].id)
        c := isMatch ? "58A6FF" : "E0E0E0"
        b := isMatch ? "Bold" : "Normal"
        Gui, CursorGUI:Font, s8 %b% c%c%, Segoe UI
        GuiControl, Font, SafeTxt_%A_Index%
    }

    Loop, % animeList.Length() {
        isMatch := (animeTheme = animeList[A_Index].id)
        c := isMatch ? "FF79C6" : "E0E0E0"
        b := isMatch ? "Bold" : "Normal"
        Gui, CursorGUI:Font, s8 %b% c%c%, Segoe UI
        GuiControl, Font, AnimeTxt_%A_Index%
    }
}

; ------------------------------------------------------------------------------

; أحداث التفاعل مع الواجهة

; ------------------------------------------------------------------------------

OnSafeItemClick:
    RegExMatch(A_GuiControl, "\d+", idxMatch)

    if (idxMatch > 0 && idxMatch <= safeList.Length()) {
        chosen := safeList[idxMatch].id
        safeTheme := chosen
        IniWrite, %chosen%, %iniFile%, Settings, SafeTheme
        ApplyThemeMode("Safe")
        GuiControl, Text, StatusLabel, Active: [Safe]
        UpdateGUIHighlights()
    }
return

OnAnimeItemClick:
    RegExMatch(A_GuiControl, "\d+", idxMatch)

    if (idxMatch > 0 && idxMatch <= animeList.Length()) {
        chosen := animeList[idxMatch].id
        animeTheme := chosen
        IniWrite, %chosen%, %iniFile%, Settings, AnimeTheme
        ApplyThemeMode("Anime")
        GuiControl, Text, StatusLabel, Active: [Anime]
        UpdateGUIHighlights()
    }
return

OnSafeDynCheckChange:
    GuiControlGet, dynVal,, SafeDynCheck
    safeDynamicCursor := dynVal
    IniWrite, %dynVal%, %iniFile%, Settings, SafeDynamicCursor
    IniWrite, %dynVal%, %iniFile%, Settings, DynamicCursor

    if (GetCurrentActiveMode() = "Safe") {

        if (dynVal) {
            StartDynamicCursor(safeDynamicMode, safeTheme, safeSize)

        } else {
            StopDynamicCursor()
            ApplyThemeByName(safeTheme, safeSize)
        }
    }
return

OnSafeDynModeChange:
    GuiControlGet, rStretchVal,, SafeDynModeStretch
    safeDynamicMode := rStretchVal ? 0 : 1
    IniWrite, %safeDynamicMode%, %iniFile%, Settings, SafeDynamicMode
    IniWrite, %safeDynamicMode%, %iniFile%, Settings, DynamicMode

    if (safeDynamicCursor && GetCurrentActiveMode() = "Safe") {
        IniWrite, %safeDynamicMode%, %dynConfig%, Physics, SimulationMode
        SendDynamicCursorIPC("CMD 1002")
    }
return

OnAnimeDynCheckChange:
    GuiControlGet, dynVal,, AnimeDynCheck
    animeDynamicCursor := dynVal
    IniWrite, %dynVal%, %iniFile%, Settings, AnimeDynamicCursor

    if (GetCurrentActiveMode() = "Anime") {

        if (dynVal) {
            StartDynamicCursor(animeDynamicMode, animeTheme, animeSize)

        } else {
            StopDynamicCursor()
            ApplyThemeByName(animeTheme, animeSize)
        }
    }
return

OnAnimeDynModeChange:
    GuiControlGet, rStretchVal,, AnimeDynModeStretch
    animeDynamicMode := rStretchVal ? 0 : 1
    IniWrite, %animeDynamicMode%, %iniFile%, Settings, AnimeDynamicMode

    if (animeDynamicCursor && GetCurrentActiveMode() = "Anime") {
        IniWrite, %animeDynamicMode%, %dynConfig%, Physics, SimulationMode
        SendDynamicCursorIPC("CMD 1002")
    }
return

OnSafeSliderChange:
    GuiControlGet, newSafeVal,, SafeSlider
    safeSize := newSafeVal
    GuiControl, Text, SafeSizeText, %newSafeVal% px

    if (GetCurrentActiveMode() = "Safe" && safeDynamicCursor) {
        SendDynamicCursorIPC("SIZE " newSafeVal " 0")
    }
    SetTimer, ApplySafeSizeDebounced, -150
return

ApplySafeSizeDebounced:
    IniWrite, %safeSize%, %iniFile%, Settings, SafeCursorSize

    if (GetCurrentActiveMode() = "Safe") {
        regBaseSize := GetLogicalCursorBaseSize(safeSize)
        RegWrite, REG_DWORD, HKCU, Control Panel\Cursors, CursorBaseSize, %regBaseSize%
        IniWrite, %safeSize%, %dynConfig%, Appearance, CursorSize
        SendDynamicCursorIPC("SIZE " safeSize " 1")
    }
return

OnAnimeSliderChange:
    GuiControlGet, newAnimeVal,, AnimeSlider
    animeSize := newAnimeVal
    GuiControl, Text, AnimeSizeText, %newAnimeVal% px

    if (GetCurrentActiveMode() = "Anime") {
        SendDynamicCursorIPC("SIZE " newAnimeVal " 0")
    }
    SetTimer, ApplyAnimeSizeDebounced, -150
return

ApplyAnimeSizeDebounced:
    IniWrite, %animeSize%, %iniFile%, Settings, AnimeCursorSize

    if (GetCurrentActiveMode() = "Anime") {
        regBaseSize := GetLogicalCursorBaseSize(animeSize)
        RegWrite, REG_DWORD, HKCU, Control Panel\Cursors, CursorBaseSize, %regBaseSize%
        IniWrite, %animeSize%, %dynConfig%, Appearance, CursorSize
        SendDynamicCursorIPC("SIZE " animeSize " 1")
    }
return

OnGUIPanicSwap:
    curr := GetCurrentActiveMode()

    if (curr = "Anime") {
        ApplyThemeMode("Safe")
        GuiControl, Text, StatusLabel, Active: [Safe]

    } else {
        ApplyThemeMode("Anime")
        GuiControl, Text, StatusLabel, Active: [Anime]
    }
    UpdateGUIHighlights()
return

OnGUIOpenFolder:
    global cursorsBaseDir
    Run, explorer.exe "%cursorsBaseDir%"
return

OnGUIClose:

CursorGUIClose:

CursorGUIEscape:
    curr := GetCurrentActiveMode()
    isDyn := (curr = "Anime") ? animeDynamicCursor : safeDynamicCursor

    if (!isDyn) {
        StopDynamicCursor()
    }
    ExitApp
return

; ==============================================================================

; استوديو فيزياء الحركة التفاعلية (Dynamics Studio GUI & Physics Management)

; ==============================================================================

OnOpenDynamicsStudio:
    ShowDynamicsTuningGUI()
return

ApplyAndBroadcastPhysics(broadcast := true) {
    global iniFile, dynConfig
    global physPreset, physStiffnessClose, physStiffnessMedium, physStiffnessFar
    global physStretchFactor, physMaxStretch, physTiltFactor, physMaxTilt
    global physFullscreenAutoHide, physFullscreenTimeoutMs
    global physClickSquish, physClickSquishFactor, physClickParticles, physParticleStyle
    global physMotionTrail, physMotionTrailThreshold, physMotionTrailOpacity, physTooltipAvoidMode, physCharmFishing, physCharmPermanent, physCharmWeight, physShockwaveStyle
    ; 1. حفظ في CursorSwitcher.ini
    IniWrite, %physPreset%, %iniFile%, Dynamics, Preset
    IniWrite, %physStiffnessClose%, %iniFile%, Dynamics, StiffnessClose
    IniWrite, %physStiffnessMedium%, %iniFile%, Dynamics, StiffnessMedium
    IniWrite, %physStiffnessFar%, %iniFile%, Dynamics, StiffnessFar
    IniWrite, %physStretchFactor%, %iniFile%, Dynamics, StretchFactor
    IniWrite, %physMaxStretch%, %iniFile%, Dynamics, MaxStretch
    IniWrite, %physTiltFactor%, %iniFile%, Dynamics, TiltFactor
    IniWrite, %physMaxTilt%, %iniFile%, Dynamics, MaxTilt
    IniWrite, %physFullscreenAutoHide%, %iniFile%, Dynamics, FullscreenAutoHide
    IniWrite, %physFullscreenTimeoutMs%, %iniFile%, Dynamics, FullscreenIdleTimeoutMs
    IniWrite, %physClickSquish%, %iniFile%, Dynamics, ClickSquish
    IniWrite, %physClickSquishFactor%, %iniFile%, Dynamics, ClickSquishFactor
    IniWrite, %physClickParticles%, %iniFile%, Dynamics, ClickParticles
    IniWrite, %physParticleStyle%, %iniFile%, Dynamics, ParticleStyle
    IniWrite, %physMotionTrail%, %iniFile%, Dynamics, MotionTrail
    IniWrite, %physMotionTrailThreshold%, %iniFile%, Dynamics, MotionTrailThreshold
    IniWrite, %physMotionTrailOpacity%, %iniFile%, Dynamics, MotionTrailOpacity
    IniWrite, %physTooltipAvoidMode%, %iniFile%, Dynamics, TooltipAvoidMode
    IniWrite, %physCharmFishing%, %iniFile%, Dynamics, CharmFishingMode
    IniWrite, %physCharmPermanent%, %iniFile%, Dynamics, CharmPermanentMode
    IniWrite, %physCharmWeight%, %iniFile%, Dynamics, CharmWeight
    IniWrite, %physShockwaveStyle%, %iniFile%, Dynamics, ShockwaveStyle
    ; 2. كتابة إلى settings.ini الخاص بمحرك DynamicCursor
    IniWrite, %physStiffnessFar%, %dynConfig%, Physics, StiffnessFar
    IniWrite, %physStiffnessMedium%, %dynConfig%, Physics, StiffnessMedium
    IniWrite, %physStiffnessClose%, %dynConfig%, Physics, StiffnessClose
    IniWrite, %physStretchFactor%, %dynConfig%, Physics, StretchFactor
    IniWrite, %physMaxStretch%, %dynConfig%, Physics, MaxStretch
    IniWrite, %physTiltFactor%, %dynConfig%, Physics, TiltFactor
    IniWrite, %physMaxTilt%, %dynConfig%, Physics, MaxTilt
    IniWrite, %physFullscreenAutoHide%, %dynConfig%, Idle, FullscreenAutoHide
    IniWrite, %physFullscreenTimeoutMs%, %dynConfig%, Idle, FullscreenIdleTimeoutMs
    IniWrite, %physClickSquish%, %dynConfig%, Effects, ClickSquish
    IniWrite, %physClickSquishFactor%, %dynConfig%, Effects, ClickSquishFactor
    IniWrite, %physClickParticles%, %dynConfig%, Effects, ClickParticles
    IniWrite, %physParticleStyle%, %dynConfig%, Effects, ParticleStyle
    IniWrite, %physMotionTrail%, %dynConfig%, Effects, MotionTrail
    IniWrite, %physMotionTrailThreshold%, %dynConfig%, Effects, MotionTrailThreshold
    IniWrite, %physMotionTrailOpacity%, %dynConfig%, Effects, MotionTrailOpacity
    IniWrite, %physTooltipAvoidMode%, %dynConfig%, Tooltip, AvoidMode
    IniWrite, %physCharmFishing%, %dynConfig%, Charm, FishingMode
    IniWrite, %physCharmPermanent%, %dynConfig%, Charm, PermanentMode
    IniWrite, %physCharmWeight%, %dynConfig%, Charm, Weight
    IniWrite, %physShockwaveStyle%, %dynConfig%, Charm, ShockwaveStyle
    ; 3. إرسال أمر التحديث اللحظي للمحرك إذا كان قيد التشغيل

    if (broadcast) {
        SendDynamicCursorIPC("CMD 1002")
    }
}

ApplyPreset(presetName) {
    global
    physPreset := presetName

    if (presetName = "Esports") {
        physStiffnessClose := 1.0
        physStiffnessMedium := 1.0
        physStiffnessFar := 1.0
        physStretchFactor := 0.005
        physMaxStretch := 1.15
        physTiltFactor := 0.3
        physMaxTilt := 6.0
        physFullscreenAutoHide := 1
        physFullscreenTimeoutMs := 1500
        desc := "🎮 Esports: استجابة فورية 100% (1:1 Raw Tracking) بدون أي تأخير، لألعاب التصويب والمنافسات."
    }

    else if (presetName = "Balanced") {
        physStiffnessClose := 0.24
        physStiffnessMedium := 0.42
        physStiffnessFar := 0.65
        physStretchFactor := 0.025
        physMaxStretch := 2.20
        physTiltFactor := 1.2
        physMaxTilt := 22.0
        physFullscreenAutoHide := 1
        physFullscreenTimeoutMs := 2000
        desc := "⚖ Balanced: حركة فيزيائية طبيعية ومرنة، توازن مثالي للعمل اليومي المريح."
    }

    else if (presetName = "Jelly") {
        physStiffnessClose := 0.14
        physStiffnessMedium := 0.28
        physStiffnessFar := 0.50
        physStretchFactor := 0.040
        physMaxStretch := 2.80
        physTiltFactor := 1.8
        physMaxTilt := 35.0
        physFullscreenAutoHide := 1
        physFullscreenTimeoutMs := 2500
        desc := "🍮 Ultra Jelly: انسيابية عالية جداً ومطاطية مرحة لشخصيات ومؤشرات الأنمي."
    }

    else if (presetName = "Subtle") {
        physStiffnessClose := 0.32
        physStiffnessMedium := 0.55
        physStiffnessFar := 0.80
        physStretchFactor := 0.015
        physMaxStretch := 1.50
        physTiltFactor := 0.8
        physMaxTilt := 15.0
        physFullscreenAutoHide := 1
        physFullscreenTimeoutMs := 2000
        desc := "✨ Subtle: حركة هادئة ومدروسة بأقل تمطط وميلان لتفادي التشتيت أثناء التركيز."
    }
    stiffSliderVal := Round(physStiffnessClose * 100)
    stiffLabel := (stiffSliderVal >= 100) ? "100% (فوري 1:1)" : (stiffSliderVal "% (استجابة)")
    stretchSliderVal := Round(physStretchFactor * 1000)
    tiltSliderVal := Round(physMaxTilt)
    timeoutSliderVal := Round(physFullscreenTimeoutMs / 1000)
    GuiControl, DynGUI:, DynStiffSlider, %stiffSliderVal%
    GuiControl, DynGUI:, DynStretchSlider, %stretchSliderVal%
    GuiControl, DynGUI:, DynTiltSlider, %tiltSliderVal%
    GuiControl, DynGUI:, DynTimeoutSlider, %timeoutSliderVal%
    GuiControl, DynGUI:, DynAutoHideCheck, %physFullscreenAutoHide%
    GuiControl, DynGUI:Text, DynPresetDesc, %desc%
    GuiControl, DynGUI:Text, DynStiffText, %stiffLabel%
    GuiControl, DynGUI:Text, DynStretchText, %stretchSliderVal% (تمطط)
    GuiControl, DynGUI:Text, DynTiltText, %tiltSliderVal%° (أقصى ميلان)
    GuiControl, DynGUI:Text, DynTimeoutText, %timeoutSliderVal% ثواني
    ApplyAndBroadcastPhysics(true)
}

ShowDynamicsTuningGUI() {
    global
    stiffSliderVal := Round(physStiffnessClose * 100)
    stretchSliderVal := Round(physStretchFactor * 1000)
    tiltSliderVal := Round(physMaxTilt)
    timeoutSliderVal := Round(physFullscreenTimeoutMs / 1000)
    Gui, DynGUI:Destroy
    Gui, DynGUI:+AlwaysOnTop -MaximizeBox
    Gui, DynGUI:Color, 1F1F1F, 1F1F1F
    ; العنوان وشريط الحالة
    Gui, DynGUI:Font, s11 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, Text, x18 y12 w380 h24, FlxAHK Dynamics Studio
    Gui, DynGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, DynGUI:Add, Text, x400 y14 w170 h20 Right, Live Tuning ⚡
    ; قسم الأوضاع الجاهزة (Presets)
    Gui, DynGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, DynGUI:Add, GroupBox, x16 y40 w556 h105,  Presets (الأوضاع الجاهزة)
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, Button, x30 y62 w120 h32 gOnDynPresetEsports, 🎮 Esports
    Gui, DynGUI:Add, Button, x165 y62 w120 h32 gOnDynPresetBalanced, ⚖ Balanced
    Gui, DynGUI:Add, Button, x300 y62 w120 h32 gOnDynPresetJelly, 🍮 Ultra Jelly
    Gui, DynGUI:Add, Button, x435 y62 w120 h32 gOnDynPresetSubtle, ✨ Subtle
    currentDesc := "⚖ Balanced: حركة فيزيائية طبيعية ومرنة، توازن مثالي للعمل اليومي المريح."
    if (physPreset = "Esports")
        currentDesc := "🎮 Esports: أقصى سرعة واستجابة فورية بدون أي تأخير، مناسب للألعاب الحماسية."
    else if (physPreset = "Jelly")
        currentDesc := "🍮 Ultra Jelly: انسيابية عالية جداً ومطاطية مرحة لشخصيات ومؤشرات الأنمي."
    else if (physPreset = "Subtle")
        currentDesc := "✨ Subtle: حركة هادئة ومدروسة بأقل تمطط وميلان لتفادي التشتيت أثناء التركيز."
    else if (physPreset = "Custom")
        currentDesc := "🛠️ وضع مخصص (Custom): تم تعديل إعدادات الفيزياء يدوياً."
    Gui, DynGUI:Font, s8 Italic cCCCCCC, Segoe UI
    Gui, DynGUI:Add, Text, x30 y104 w525 h30 vDynPresetDesc, %currentDesc%
    ; قسم الضبط اليدوي الدقيق
    Gui, DynGUI:Font, s9 Bold cFF79C6, Segoe UI
    Gui, DynGUI:Add, GroupBox, x16 y155 w556 h295,  Manual Fine-Tuning (الضبط اليدوي الدقيق)
    ; 1. السلاسة والاستجابة
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI

    Gui, DynGUI:Add, Text, x30 y180 w220 h20, Responsiveness / الاستجابة والسلاسة:
    Gui, DynGUI:Font, s8 Normal c888888, Segoe UI
    Gui, DynGUI:Add, Text, x30 y200 w400 h16, (كلما زادت القيمة زادت سرعة اللحاق، وكلما قلت زادت نعومة الحركة)
    stiffLabel := (stiffSliderVal >= 100) ? "100% (فوري 1:1)" : (stiffSliderVal "% (استجابة)")
    Gui, DynGUI:Add, Slider, x30 y220 w390 h30 vDynStiffSlider Range10-100 Line5 Page10 ToolTipBottom gOnDynStiffSliderChange, %stiffSliderVal%
    Gui, DynGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, DynGUI:Add, Text, x435 y224 w145 h22 vDynStiffText, %stiffLabel%
    ; 2. المرونة والتمطط
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI

    Gui, DynGUI:Add, Text, x30 y255 w220 h20, Elastic Stretch / المرونة والتمطط:
    Gui, DynGUI:Font, s8 Normal c888888, Segoe UI
    Gui, DynGUI:Add, Text, x30 y275 w400 h16, (قوة استطالة المؤشر وانسيابيته التفاعلية عند التحريك السريع)
    Gui, DynGUI:Add, Slider, x30 y295 w390 h30 vDynStretchSlider Range5-50 Line5 Page10 ToolTipBottom gOnDynStretchSliderChange, %stretchSliderVal%
    Gui, DynGUI:Font, s9 Bold cFF79C6, Segoe UI
    Gui, DynGUI:Add, Text, x435 y299 w125 h22 vDynStretchText, %stretchSliderVal% (تمطط)
    ; 3. زاوية الميل ثلاثي الأبعاد
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI

    Gui, DynGUI:Add, Text, x30 y330 w220 h20, 3D Tilt Angle / زاوية الميل ثلاثي الأبعاد:
    Gui, DynGUI:Font, s8 Normal c888888, Segoe UI
    Gui, DynGUI:Add, Text, x30 y350 w400 h16, (أقصى درجة ميلان ديناميكي للمؤشر يميناً ويساراً مع اتجاه الحركة)
    Gui, DynGUI:Add, Slider, x30 y370 w390 h30 vDynTiltSlider Range0-45 Line5 Page10 ToolTipBottom gOnDynTiltSliderChange, %tiltSliderVal%
    Gui, DynGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, DynGUI:Add, Text, x435 y374 w125 h22 vDynTiltText, %tiltSliderVal%° (أقصى ميلان)
    ; 4. الإخفاء عند السكون بملء الشاشة
    chkState := (physFullscreenAutoHide ? "Checked" : "")
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, CheckBox, x30 y408 w300 h22 vDynAutoHideCheck gOnDynAutoHideCheckChange %chkState%, Fullscreen Auto-Hide (إخفاء عند السكون)
    Gui, DynGUI:Add, Slider, x330 y405 w140 h30 vDynTimeoutSlider Range1-10 Line1 Page2 ToolTipBottom gOnDynTimeoutSliderChange, %timeoutSliderVal%
    Gui, DynGUI:Font, s9 Bold cFF79C6, Segoe UI
    Gui, DynGUI:Add, Text, x480 y408 w80 h22 vDynTimeoutText, %timeoutSliderVal% ثواني
    ; 5. المؤثرات التفاعلية والنبضات (Micro-Interactions & FX)
    Gui, DynGUI:Font, s9 Bold c50FA7B, Segoe UI
    Gui, DynGUI:Add, GroupBox, x16 y450 w556 h272,  Micro-Interactions & FX (المؤثرات التفاعلية والنبضات)
    squishChk := (physClickSquish ? "Checked" : "")
    squishSliderVal := Round(physClickSquishFactor * 100)
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, CheckBox, x30 y475 w260 h22 vDynSquishCheck gOnDynFxChange %squishChk%, تأثير النقر المطاطي (Click Squish)
    Gui, DynGUI:Add, Slider, x295 y472 w175 h30 vDynSquishSlider Range5-35 Line5 Page5 ToolTipBottom gOnDynFxChange, %squishSliderVal%
    Gui, DynGUI:Font, s9 Bold c50FA7B, Segoe UI
    Gui, DynGUI:Add, Text, x480 y475 w80 h22 vDynSquishText, %squishSliderVal%`% (انضغاط)
    particlesChk := (physClickParticles ? "Checked" : "")
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, CheckBox, x30 y515 w160 h22 vDynParticlesCheck gOnDynFxChange %particlesChk%, جزيئات النقر (Click FX)
    styleIdx := physParticleStyle + 1
    Gui, DynGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, DropDownList, x195 y512 w365 vDynParticleStyleDDL Choose%styleIdx% AltSubmit gOnDynFxChange, 🦈 1. عضة القرش ورذاذ الماء (Ellen Shark)|🌊 2. أمواج وفقاعات مائية (Hydro Bubbles)|⚔️ 3. ضربة المنجل القرمزية (Crimson X-Slash)|🕸️ 4. رماح وخيوط الحرير (Hornet Silk)|✨ 5. شرارات الأنمي (Classic Sparks)|⭕ 6. حلقات نقية فقط (Minimal Ring)
    trailChk := (physMotionTrail ? "Checked" : "")
    trailSliderVal := Round(physMotionTrailOpacity * 100)
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, CheckBox, x30 y555 w260 h22 vDynTrailCheck gOnDynFxChange %trailChk%, شبح السرعة العالية (Motion Ghosting)
    Gui, DynGUI:Add, Slider, x295 y552 w175 h30 vDynTrailSlider Range10-70 Line5 Page10 ToolTipBottom gOnDynFxChange, %trailSliderVal%
    Gui, DynGUI:Font, s9 Bold cFF79C6, Segoe UI
    Gui, DynGUI:Add, Text, x480 y555 w80 h22 vDynTrailText, %trailSliderVal%`% (طيف)
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, Text, x30 y595 w190 h22, تفادي التلميحات (Tooltips):
    tipAvoidIdx := (physTooltipAvoidMode >= 0 && physTooltipAvoidMode <= 2) ? (physTooltipAvoidMode + 1) : 2
    Gui, DynGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, DropDownList, x225 y592 w335 vDynTooltipAvoidDDL Choose%tipAvoidIdx% AltSubmit gOnDynFxChange, ⛔ معطّل (Off - بدون تغيير)|👻 تلاشي ناعم (Fade - مفضّل لقراءة النص)|🔍 تصغير مؤقت (Shrink - مع ثبات رأس المؤشر)
    fishingChk := (physCharmFishing ? "Checked" : "")
    permChk := (physCharmPermanent ? "Checked" : "")
    weightSliderVal := Round(physCharmWeight * 100)
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, CheckBox, x30 y628 w330 h22 vDynCharmFishingCheck gOnDynFxChange %fishingChk%, 🪢 خيط مطاطي تفاعلي طويل (تفاعل مع النوافذ)
    Gui, DynGUI:Add, CheckBox, x30 y656 w330 h22 vDynCharmPermanentCheck gOnDynFxChange %permChk%, ✨ ميدالية دائمة معلّقة بالمؤشر (Ctrl+Alt+M لإضافة المزيد)
    Gui, DynGUI:Font, s8 Bold c50FA7B, Segoe UI
    Gui, DynGUI:Add, Button, x368 y626 w124 h52 gOnDynTestCharm, ✨ +إضافة ميدالية`n(اضغط للمزيد)
    Gui, DynGUI:Font, s8 Bold cFF79C6, Segoe UI
    Gui, DynGUI:Add, Button, x496 y626 w64 h52 gOnDynClearCharms, 🧹 مسح
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, Text, x30 y688 w190 h22, ⚖️ ثقل الميدالية (Weight):
    Gui, DynGUI:Add, Slider, x225 y684 w245 h30 vDynCharmWeightSlider Range30-250 Line10 Page25 ToolTipBottom gOnDynFxChange, %weightSliderVal%
    Gui, DynGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, DynGUI:Add, Text, x478 y688 w85 h22 vDynCharmWeightText, %weightSliderVal%`% (ثقل)
    ; زر مصفوفة مؤثرات الأشكال والشخصيات
    Gui, DynGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, DynGUI:Add, Button, x16 y728 w556 h30 gOnOpenThemeVFXMatrix, 🎨 تخصيص مؤثرات النقر لكل شكل وشخصية (Theme VFX Matrix)...
    ; تنبيه المعاينة الفورية
    Gui, DynGUI:Font, s8 Italic cAAAAAA, Segoe UI
    Gui, DynGUI:Add, Text, x18 y764 w550 h18 Center, 💡 Ctrl+Alt+M لإضافة ميداليات متصادمة (Ctrl+Alt+Shift+M لمسحها).
    ; أزرار التحكم السفلية
    Gui, DynGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, DynGUI:Add, Button, x80 y790 w190 h34 gOnDynResetDefaults, 🔄 استعادة الافتراضي
    Gui, DynGUI:Add, Button, x310 y790 w190 h34 gOnDynClose, ✕ إغلاق النافذة
    Gui, DynGUI:Show, w588 h836, FlxAHK - Dynamics Studio
}

OnDynPresetEsports:
    ApplyPreset("Esports")
return

OnDynPresetBalanced:
    ApplyPreset("Balanced")
return

OnDynPresetJelly:
    ApplyPreset("Jelly")
return

OnDynPresetSubtle:
    ApplyPreset("Subtle")
return

OnDynStiffSliderChange:
    GuiControlGet, sVal, DynGUI:, DynStiffSlider

    if (sVal >= 100) {
        physStiffnessClose := 1.0
        physStiffnessMedium := 1.0
        physStiffnessFar := 1.0
        stiffLabel := "100% (فوري 1:1)"

    } else {
        physStiffnessClose := Round(sVal / 100.0, 2)
        medCalc := Round(physStiffnessClose * 1.35, 2)
        physStiffnessMedium := (medCalc > 1.0) ? 1.0 : medCalc
        farCalc := Round(physStiffnessClose * 1.80, 2)
        physStiffnessFar := (farCalc > 1.0) ? 1.0 : farCalc
        stiffLabel := sVal "% (استجابة)"
    }
    physPreset := "Custom"
    GuiControl, DynGUI:Text, DynPresetDesc, 🛠️ وضع مخصص (Custom): تم تعديل الإعدادات يدوياً.
    GuiControl, DynGUI:Text, DynStiffText, %stiffLabel%
    ApplyAndBroadcastPhysics(true)
return

OnDynStretchSliderChange:
    GuiControlGet, sVal, DynGUI:, DynStretchSlider
    physStretchFactor := Round(sVal / 1000.0, 3)
    physMaxStretch := Round(1.1 + (sVal / 50.0) * 1.7, 2)
    physPreset := "Custom"
    GuiControl, DynGUI:Text, DynPresetDesc, 🛠️ وضع مخصص (Custom): تم تعديل الإعدادات يدوياً.
    GuiControl, DynGUI:Text, DynStretchText, %sVal% (تمطط)
    ApplyAndBroadcastPhysics(true)
return

OnDynTiltSliderChange:
    GuiControlGet, sVal, DynGUI:, DynTiltSlider
    physMaxTilt := sVal * 1.0
    physTiltFactor := Round(sVal / 18.0, 2)
    physPreset := "Custom"
    GuiControl, DynGUI:Text, DynPresetDesc, 🛠️ وضع مخصص (Custom): تم تعديل الإعدادات يدوياً.
    GuiControl, DynGUI:Text, DynTiltText, %sVal%° (أقصى ميلان)
    ApplyAndBroadcastPhysics(true)
return

OnDynTimeoutSliderChange:
    GuiControlGet, sVal, DynGUI:, DynTimeoutSlider
    physFullscreenTimeoutMs := sVal * 1000
    physPreset := "Custom"
    GuiControl, DynGUI:Text, DynPresetDesc, 🛠️ وضع مخصص (Custom): تم تعديل الإعدادات يدوياً.
    GuiControl, DynGUI:Text, DynTimeoutText, %sVal% ثواني
    ApplyAndBroadcastPhysics(true)
return

OnDynAutoHideCheckChange:
    GuiControlGet, chkVal, DynGUI:, DynAutoHideCheck
    physFullscreenAutoHide := chkVal
    ApplyAndBroadcastPhysics(true)
return

OnDynResetDefaults:
    ApplyPreset("Balanced")
return

OnDynClose:

DynGUIClose:

DynGUIEscape:
    Gui, DynGUI:Destroy

    if (!WinExist("FlxAHK Cursor Studio")) {
        ExitApp
    }
return

OnDynFxChange:
    GuiControlGet, chkSquish, DynGUI:, DynSquishCheck
    GuiControlGet, sSquish, DynGUI:, DynSquishSlider
    GuiControlGet, chkPart, DynGUI:, DynParticlesCheck
    GuiControlGet, sStyle, DynGUI:, DynParticleStyleDDL
    GuiControlGet, chkTrail, DynGUI:, DynTrailCheck
    GuiControlGet, sTrail, DynGUI:, DynTrailSlider
    GuiControlGet, sTipAvoid, DynGUI:, DynTooltipAvoidDDL
    GuiControlGet, chkFishing, DynGUI:, DynCharmFishingCheck
    GuiControlGet, chkPermanent, DynGUI:, DynCharmPermanentCheck
    GuiControlGet, sWeight, DynGUI:, DynCharmWeightSlider
    physClickSquish := chkSquish
    physClickSquishFactor := Round(sSquish / 100.0, 2)
    physClickParticles := chkPart

    if (sStyle >= 1 && sStyle <= 6) {
        physParticleStyle := sStyle - 1
    }
    if (sTipAvoid >= 1 && sTipAvoid <= 3) {
        physTooltipAvoidMode := sTipAvoid - 1
    }
    physCharmFishing := chkFishing
    physCharmPermanent := chkPermanent
    physCharmWeight := Round(sWeight / 100.0, 2)
    physMotionTrail := chkTrail
    physMotionTrailOpacity := Round(sTrail / 100.0, 2)
    GuiControl, DynGUI:Text, DynSquishText, %sSquish%`% (انضغاط)
    GuiControl, DynGUI:Text, DynTrailText, %sTrail%`% (طيف)
    GuiControl, DynGUI:Text, DynCharmWeightText, %sWeight%`% (ثقل)
    ApplyAndBroadcastPhysics(true)
return

OnDynTestCharm:
    if (!SendDynamicCursorIPC("SPAWN_CHARM")) {
        TrayTip, FlxAHK DynamicCursor, ⚠️ فعّل المؤشر التفاعلي (Dynamic Cursor) أولاً لعرض الميداليات!, 3, 2
    }
return

OnDynClearCharms:
    SendDynamicCursorIPC("CLEAR_CHARMS")
return

OnOpenSandbox:
    ShowCursorSandboxGUI()
return

OnGUIOpenAutoInstall:
    autoDir := "D:\Mouse Cursors\AutoInstall"
    FileCreateDir, %autoDir%\Safe
    FileCreateDir, %autoDir%\Anime
    Run, explorer.exe "%autoDir%"
    TrayTip, FlxAHK AutoInstall, 📁 ضع الثيمات في مجلد Safe أو مجلد Anime ثم أعد فتح الواجهة لتثبيتها تلقائياً!, 4, 1
return

CheckAndRunAutoInstaller(showFeedback := false) {
    autoDir := "D:\Mouse Cursors\AutoInstall"
    if (!FileExist(autoDir))
        return 0
    hasNew := false
    ; فحص الملفات والمجلدات المباشرة مع استبعاد الملفات النظامية ومجلدات النظام
    Loop, Files, %autoDir%\*.*, F
    {
        if (A_LoopFileName != "install_log.txt" && !InStr(A_LoopFileName, "README") && A_LoopFileName != "desktop.ini") {
            hasNew := true
            break
        }
    }
    if (!hasNew) {
        Loop, Files, %autoDir%\*, D
        {
            if (A_LoopFileName != "Safe" && A_LoopFileName != "Anime" && A_LoopFileName != "Installed" && A_LoopFileName != "_Failed" && SubStr(A_LoopFileName, 1, 6) != "_temp_") {
                hasNew := true
                break
            }
        }
    }

    for _, catDir in ["Safe", "Anime"] {
        if (hasNew)
            break
        Loop, Files, %autoDir%\%catDir%\*.*, FD
        {
            if (A_LoopFileName != "desktop.ini" && SubStr(A_LoopFileName, 1, 6) != "_temp_" && A_LoopFileName != "_Failed") {
                hasNew := true
                break
            }
        }
    }

    if (hasNew) {
        installerScript := A_ScriptDir "\auto_installer.py"
        if (!FileExist(installerScript))
            installerScript := A_ScriptDir "\..\auto_installer.py"

        if (FileExist(installerScript)) {
            outLog := A_Temp "\flx_autoinstall.log"
            pyC := Flx_FindPython()
            if (pyC = "")
                pyC := "python.exe"
            RunWait, %ComSpec% /c "%pyC%" "%installerScript%" > "%outLog%" 2>&1,, Hide
            exitCode := ErrorLevel
            installedCount := 0
            failedCount := 0
            if FileExist(outLog) {
                FileRead, logContent, %outLog%
                if RegExMatch(logContent, "SUCCESS:(\d+)", mSucc)
                    installedCount := mSucc1 + 0
                if RegExMatch(logContent, "FAILED:(\d+)", mFail)
                    failedCount := mFail1 + 0
            }
            if (exitCode = 0 && installedCount > 0) {
                TrayTip, FlxAHK Auto-Installer, ✅ تم تثبيت %installedCount% ثيمات جديدة بنجاح!, 3, 1
                return installedCount
            } else if (exitCode != 0 || failedCount > 0) {
                TrayTip, FlxAHK Auto-Installer, ⚠️ فشل تثبيت %failedCount% ثيم (راجع install_log.txt أو AutoInstall\_Failed), 4, 2
            } else if (showFeedback) {
                TrayTip, FlxAHK Auto-Installer, ℹ️ لم يتم العثور على ثيمات جديدة صالحة للتثبيت, 3, 1
            }
        }

    } else if (showFeedback) {
        TrayTip, FlxAHK Auto-Installer, ℹ️ لا توجد ملفات جديدة في مجلد AutoInstall, 3, 1
    }
    return 0
}

ShowCursorSandboxGUI() {
    global
    currentMode := GetCurrentActiveMode()
    activeTheme := (currentMode = "Anime") ? animeTheme : safeTheme
    SysGet, MonW, 0
    SysGet, MonH, 1
    Gui, SandboxGUI:Destroy
    Gui, SandboxGUI:+AlwaysOnTop -Caption +ToolWindow -DPIScale
    Gui, SandboxGUI:Color, 121216, 121216
    ; 1. Top Bar (Ultra-slim 32px height to maximize canvas)
    Gui, SandboxGUI:Font, s9 Bold c58A6FF, Segoe UI
    themeLabel := "🔍 استوديو المعاينة الشاملة (12 Zones Sandbox)  |  الثيم النشط: [" activeTheme "] (" currentMode ")"
    Gui, SandboxGUI:Add, Text, x14 y7 w750 h20 vSandboxThemeLabel, %themeLabel%
    Gui, SandboxGUI:Font, s8 Italic c888888, Segoe UI
    Gui, SandboxGUI:Add, Text, x770 y8 w450 h20 Center, (حرّك الماوس فوق أي بلاطة للمعاينة الفورية والضغط المطاطي)
    btnX := MonW - 250
    Gui, SandboxGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, SandboxGUI:Add, Button, x%btnX% y4 w115 h26 gOnSandboxToggleMode, ⚡ Safe / Anime
    btnExitX := MonW - 125
    Gui, SandboxGUI:Add, Button, x%btnExitX% y4 w115 h26 gOnSandboxClose, ✕ إغلاق (Esc)
    ; 2. Grid Setup (4 Columns x 3 Rows = 12 Zones)
    marginL := 10
    marginT := 34
    gapX := 8
    gapY := 8
    availW := MonW - (marginL * 2) - (gapX * 3)
    availH := MonH - marginT - (gapY * 2) - 8
    colW := Floor(availW / 4)
    rowH := Floor(availH / 3)
    zones := [ {"title": "1. السهم الأساسي (Normal Select)", "sub": "المؤشر القياسي للتصفح والنقر", "role": 0, "ocr": 32512}
             , {"title": "2. مؤشر اليد والروابط (Link / Hand)", "sub": "التفاعل مع الروابط والأزرار", "role": 1, "ocr": 32649}
             , {"title": "3. تحديد النصوص (Text / I-Beam)", "sub": "تحرير وتحديد الأكواد والنصوص", "role": 2, "ocr": 32513}
             , {"title": "4. مؤشر التصويب (Crosshair)", "sub": "التصويب والدقة الهندسية", "role": 5, "ocr": 32515}
             , {"title": "5. الانتظار والتحميل (Busy / Wait)", "sub": "معاينة أنيميشن التحميل الكامل", "role": 3, "ocr": 32514}
             , {"title": "6. العمل بالخلفية (Working)", "sub": "السهم المتزامن مع التحميل", "role": 4, "ocr": 32650}
             , {"title": "7. تحريك النوافذ (Move / Size All)", "sub": "الأسهم الأربعة للتحريك الحر", "role": 11, "ocr": 32646}
             , {"title": "8. تحجيم أفقي (Horizontal Resize)", "sub": "سهمي التحجيم يميناً ويساراً", "role": 9, "ocr": 32644}
             , {"title": "9. تحجيم عمودي (Vertical Resize)", "sub": "سهمي التحجيم للأعلى والأسفل", "role": 10, "ocr": 32645}
             , {"title": "10. تحجيم قطري 1 (Diagonal NW-SE)", "sub": "تحجيم الزاوية المائلة الرئيسية", "role": 7, "ocr": 32642}
             , {"title": "11. تحجيم قطري 2 (Diagonal NE-SW)", "sub": "تحجيم الزاوية المائلة العكسية", "role": 8, "ocr": 32643}
             , {"title": "12. غير متاح والمساعدة (No / Help)", "sub": "إشارة المنع وعلامة المساعدة", "role": 12, "ocr": 32648} ]
    g_SandboxRects := []

    Loop, 12 {
        idx := A_Index
        item := zones[idx]
        col := Mod(idx - 1, 4)
        row := Floor((idx - 1) / 4)
        zx := marginL + (col * (colW + gapX))
        zy := marginT + (row * (rowH + gapY))
        g_SandboxRects.Push({"x1": zx, "y1": zy, "x2": zx + colW, "y2": zy + rowH, "role": item.role, "ocr": item.ocr})
        Gui, SandboxGUI:Font, s8 Bold c58A6FF, Segoe UI
        t := "  " item.title "  "
        Gui, SandboxGUI:Add, GroupBox, x%zx% y%zy% w%colW% h%rowH%, %t%
        descX := zx + 12
        descY := zy + 22
        descW := colW - 24
        Gui, SandboxGUI:Font, s7 Italic c777777, Segoe UI
        subT := item.sub
        Gui, SandboxGUI:Add, Text, x%descX% y%descY% w%descW% h16 Center, %subT%
        playX := zx + 12
        playY := zy + 42
        playW := colW - 24
        playH := rowH - 52
        Gui, SandboxGUI:Font, s8 Normal cAAAAAA, Segoe UI
        Gui, SandboxGUI:Add, Text, x%playX% y%playY% w%playW% h%playH% Center +0x200, حرّك الماوس وانقر هنا لتجربة الشكل والارتداد 🎯
    }
    OnMessage(0x0020, "OnSandboxSetCursor")
    Gui, SandboxGUI:Show, x0 y0 w%MonW% h%MonH%, Cursor Sandbox
}

OnSandboxSetCursor(wParam, lParam, msg, hwnd) {
    global g_SandboxRects
    static s_lastRole := -999
    CoordMode, Mouse, Screen
    MouseGetPos, mx, my
    currentRole := -1
    currentOcr := 32512

    for _, z in g_SandboxRects {

        if (mx >= z.x1 && mx <= z.x2 && my >= z.y1 && my <= z.y2) {
            currentRole := z.role
            currentOcr := z.ocr
            break
        }
    }

    if (currentRole != s_lastRole) {
        s_lastRole := currentRole
        SendDynamicCursorIPC("FORCE " . (currentRole == -1 ? 255 : currentRole))
    }

    if (currentOcr > 0) {
        hCur := DllCall("LoadCursor", "Ptr", 0, "Ptr", currentOcr, "Ptr")

        if (hCur) {
            DllCall("SetCursor", "Ptr", hCur)
        }
    }
    return true
}

OnSandboxClose:

SandboxGUIClose:

SandboxGUIEscape:
    Gui, SandboxGUI:Destroy
    OnMessage(0x0020, "")
    SendDynamicCursorIPC("FORCE 255")

    if (!WinExist("FlxAHK Cursor Studio") && !WinExist("FlxAHK - Dynamics Studio")) {
        ExitApp
    }
return

OnSandboxToggleMode:
    curr := GetCurrentActiveMode()
    target := (curr = "Anime") ? "Safe" : "Anime"
    ApplyThemeMode(target)
    activeTheme := (target = "Anime") ? animeTheme : safeTheme
    GuiControl, SandboxGUI:Text, SandboxThemeLabel, 🔍 استوديو المعاينة الشاملة (12 Zones Sandbox)  |  الثيم النشط: [%activeTheme%] (%target%)
return

; ==============================================================================

; مصفوفة مؤثرات النقر للثيمات والأشكال (Theme VFX Matrix)

; ==============================================================================

OnOpenThemeVFXMatrix:
    ShowThemeVFXMatrixGUI()
return

GetThemeVFX(themeId, isSafe := false) {
    global iniFile
    IniRead, autoSwitch, %iniFile%, ThemeVFX, AutoThemeVFX, 1

    if (!autoSwitch) {
        IniRead, curStyle, %iniFile%, Dynamics, ParticleStyle, 0
        return curStyle
    }

    if (isSafe) {
        IniRead, safeVFX, %iniFile%, ThemeVFX, SafeDefault, 5
        return (safeVFX != "ERROR" && safeVFX != "") ? safeVFX : 5
    }
    safeKey := RegExReplace(themeId, "[=\[\]\\]", "_")
    IniRead, savedVFX, %iniFile%, ThemeVFX, %safeKey%, -1
    if (savedVFX >= 0 && savedVFX <= 5)
        return savedVFX
    ; Smart Default
    StringLower, lowerTheme, themeId
    if (InStr(lowerTheme, "ellen"))
        return 0  ; Shark & Water
    else if (InStr(lowerTheme, "furina") || InStr(lowerTheme, "water") || InStr(lowerTheme, "hydro"))
        return 1  ; Hydro Waves & Bubbles
    else if (InStr(lowerTheme, "arlecchino") || InStr(lowerTheme, "kurumi") || InStr(lowerTheme, "crimson"))
        return 2  ; Crimson X-Slash
    else if (InStr(lowerTheme, "hornet") || InStr(lowerTheme, "hollow") || InStr(lowerTheme, "silk"))
        return 3  ; Hornet Silk Needles
    else
        return 4  ; Classic Anime Sparks
}

ShowThemeVFXMatrixGUI() {
    global
    IniRead, autoSwitch, %iniFile%, ThemeVFX, AutoThemeVFX, 1
    autoChk := (autoSwitch ? "Checked" : "")
    vSafe := GetThemeVFX("Safe", true)
    vEllen := GetThemeVFX("ellen-joe", false)
    vFurina := GetThemeVFX("furina-genshin-impact", false)
    vArlec := GetThemeVFX("arlecchino", false)
    vKurumi := GetThemeVFX("kurumi-tokisaki", false)
    vHornet := GetThemeVFX("Hollow Knight - Hornet Cursor", false)
    IniRead, vOther, %iniFile%, ThemeVFX, DefaultAnime, 4
    if (vOther = "ERROR" || vOther = "")
        vOther := 4
    sIdxSafe   := vSafe + 1
    sIdxEllen  := vEllen + 1
    sIdxFurina := vFurina + 1
    sIdxArlec  := vArlec + 1
    sIdxKurumi := vKurumi + 1
    sIdxHornet := vHornet + 1
    sIdxOther  := vOther + 1
    vfxList := "🦈 1. عضة القرش ورذاذ الماء (Ellen Shark)|🌊 2. أمواج وفقاعات مائية (Hydro Bubbles)|⚔️ 3. ضربة المنجل القرمزية (Crimson X-Slash)|🕸️ 4. رماح وخيوط الحرير (Hornet Silk)|✨ 5. شرارات الأنمي (Classic Sparks)|⭕ 6. حلقات نقية فقط (Minimal Ring)"
    Gui, VFXGUI:Destroy
    Gui, VFXGUI:+AlwaysOnTop -MaximizeBox -DPIScale
    Gui, VFXGUI:Color, 181920, 181920
    ; 1. الهيدر وشريط العنوان
    Gui, VFXGUI:Font, s11 Bold c58A6FF, Segoe UI
    Gui, VFXGUI:Add, Text, x20 y16 w560 h24, 🎨 مصفوفة مؤثرات النقر لكل شخصية وثيم (Theme VFX Matrix)
    Gui, VFXGUI:Font, s8 Normal c999999, Segoe UI
    Gui, VFXGUI:Add, Text, x20 y42 w560 h18, حدد المؤثر الفيزيائي الخاص بكل شكل أو شخصية. يتم التطبيق الفوري عند اختيار الثيم!
    Gui, VFXGUI:Font, s9 Bold c50FA7B, Segoe UI
    Gui, VFXGUI:Add, CheckBox, x20 y66 w500 h22 vVFXAutoCheck %autoChk%, تفعيل التبديل التلقائي للمؤثرات مع تغيير الثيم (Auto-Sync)
    ; 2. مجموعة المؤشرات الآمنة
    Gui, VFXGUI:Font, s9 Bold c58A6FF, Segoe UI
    Gui, VFXGUI:Add, GroupBox, x16 y94 w568 h64,  🛡️ الوضع الآمن (Safe Themes - خيار موحد لكافة المؤشرات)
    Gui, VFXGUI:Font, s8 Bold cE0E0E0, Segoe UI

    Gui, VFXGUI:Add, Text, x30 y122 w230 h20, المؤشرات الآمنة والافتراضية:
    Gui, VFXGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, VFXGUI:Add, DropDownList, x265 y118 w305 vVFXSafeDDL Choose%sIdxSafe% AltSubmit gOnVFXLivePreview, %vfxList%
    ; 3. مجموعة ثيمات الأنمي والشخصيات
    Gui, VFXGUI:Font, s9 Bold cFF79C6, Segoe UI
    Gui, VFXGUI:Add, GroupBox, x16 y166 w568 h284,  🎭 ثيمات الأنمي والشخصيات (Anime Characters & Themes)
    Gui, VFXGUI:Font, s8 Bold cE0E0E0, Segoe UI

    Gui, VFXGUI:Add, Text, x30 y194 w230 h20, 🦈 Ellen Joe (النسخ الثلاث):
    Gui, VFXGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, VFXGUI:Add, DropDownList, x265 y190 w305 vVFXEllenDDL Choose%sIdxEllen% AltSubmit gOnVFXLivePreview, %vfxList%
    Gui, VFXGUI:Font, s8 Bold cE0E0E0, Segoe UI

    Gui, VFXGUI:Add, Text, x30 y234 w230 h20, 🌊 Furina (Genshin Impact):
    Gui, VFXGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, VFXGUI:Add, DropDownList, x265 y230 w305 vVFXFurinaDDL Choose%sIdxFurina% AltSubmit gOnVFXLivePreview, %vfxList%
    Gui, VFXGUI:Font, s8 Bold cE0E0E0, Segoe UI

    Gui, VFXGUI:Add, Text, x30 y274 w230 h20, ⚔️ Arlecchino (The Knave):
    Gui, VFXGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, VFXGUI:Add, DropDownList, x265 y270 w305 vVFXArlecchinoDDL Choose%sIdxArlec% AltSubmit gOnVFXLivePreview, %vfxList%
    Gui, VFXGUI:Font, s8 Bold cE0E0E0, Segoe UI

    Gui, VFXGUI:Add, Text, x30 y314 w230 h20, 🕰️ Kurumi Tokisaki (Date A Live):
    Gui, VFXGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, VFXGUI:Add, DropDownList, x265 y310 w305 vVFXKurumiDDL Choose%sIdxKurumi% AltSubmit gOnVFXLivePreview, %vfxList%
    Gui, VFXGUI:Font, s8 Bold cE0E0E0, Segoe UI

    Gui, VFXGUI:Add, Text, x30 y354 w230 h20, 🕸️ Hornet (Hollow Knight):
    Gui, VFXGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, VFXGUI:Add, DropDownList, x265 y350 w305 vVFXHornetDDL Choose%sIdxHornet% AltSubmit gOnVFXLivePreview, %vfxList%
    Gui, VFXGUI:Font, s8 Bold cE0E0E0, Segoe UI

    Gui, VFXGUI:Add, Text, x30 y394 w230 h20, ✨ أي ثيم إضافي أو مثبت جديداً:
    Gui, VFXGUI:Font, s8 Bold cWhite, Segoe UI
    Gui, VFXGUI:Add, DropDownList, x265 y390 w305 vVFXOtherDDL Choose%sIdxOther% AltSubmit gOnVFXLivePreview, %vfxList%
    ; 4. تنبيه المعاينة الفورية والأزرار
    Gui, VFXGUI:Font, s8 Italic cAAAAAA, Segoe UI
    Gui, VFXGUI:Add, Text, x20 y460 w560 h18 Center, 💡 انقر بالماوس في أي مكان لتجربة المؤثر مباشرة في نفس اللحظة!
    Gui, VFXGUI:Font, s9 Bold cWhite, Segoe UI
    Gui, VFXGUI:Add, Button, x30 y486 w170 h34 gOnVFXSave, 💾 حفظ وتطبيق
    Gui, VFXGUI:Add, Button, x215 y486 w170 h34 gOnVFXResetDefaults, 🔄 استعادة الافتراضي
    Gui, VFXGUI:Add, Button, x400 y486 w170 h34 gOnVFXClose, ✕ إغلاق النافذة
    Gui, VFXGUI:Show, w600 h538, FlxAHK - Theme VFX Matrix
}

OnVFXLivePreview:
    GuiControlGet, chosenIdx, VFXGUI:, %A_GuiControl%

    if (chosenIdx >= 1 && chosenIdx <= 6) {
        tempStyle := chosenIdx - 1
        IniWrite, %tempStyle%, %dynConfig%, Effects, ParticleStyle
        SendDynamicCursorIPC("CMD 1002")
    }
return

OnVFXSave:
    GuiControlGet, autoChk, VFXGUI:, VFXAutoCheck
    GuiControlGet, sSafe, VFXGUI:, VFXSafeDDL
    GuiControlGet, sEllen, VFXGUI:, VFXEllenDDL
    GuiControlGet, sFurina, VFXGUI:, VFXFurinaDDL
    GuiControlGet, sArlec, VFXGUI:, VFXArlecchinoDDL
    GuiControlGet, sKurumi, VFXGUI:, VFXKurumiDDL
    GuiControlGet, sHornet, VFXGUI:, VFXHornetDDL
    GuiControlGet, sOther, VFXGUI:, VFXOtherDDL
    IniWrite, %autoChk%, %iniFile%, ThemeVFX, AutoThemeVFX

    if (sSafe) {
        valSafe := sSafe - 1
        IniWrite, %valSafe%, %iniFile%, ThemeVFX, SafeDefault
    }

    if (sEllen) {
        valEllen := sEllen - 1
        IniWrite, %valEllen%, %iniFile%, ThemeVFX, ellen-joe
        IniWrite, %valEllen%, %iniFile%, ThemeVFX, ellen-joe-chibi
        IniWrite, %valEllen%, %iniFile%, ThemeVFX, ellen-joe-pixel
    }

    if (sFurina) {
        valFurina := sFurina - 1
        IniWrite, %valFurina%, %iniFile%, ThemeVFX, furina-genshin-impact
        IniWrite, %valFurina%, %iniFile%, ThemeVFX, furina-genshin-impact_Windows
    }

    if (sArlec) {
        valArlec := sArlec - 1
        IniWrite, %valArlec%, %iniFile%, ThemeVFX, arlecchino
    }

    if (sKurumi) {
        valKurumi := sKurumi - 1
        IniWrite, %valKurumi%, %iniFile%, ThemeVFX, kurumi-tokisaki
    }

    if (sHornet) {
        valHornet := sHornet - 1
        IniWrite, %valHornet%, %iniFile%, ThemeVFX, Hollow_Knight_-_Hornet_Cursor
    }

    if (sOther) {
        valOther := sOther - 1
        IniWrite, %valOther%, %iniFile%, ThemeVFX, DefaultAnime
    }
    currMode := GetCurrentActiveMode()
    currTheme := (currMode = "Anime") ? animeTheme : safeTheme
    eff := GetThemeVFX(currTheme, (currMode = "Safe"))
    physParticleStyle := eff
    IniWrite, %eff%, %iniFile%, Dynamics, ParticleStyle
    IniWrite, %eff%, %dynConfig%, Effects, ParticleStyle
    SendDynamicCursorIPC("CMD 1002")
    Gui, VFXGUI:Destroy

    if (!WinExist("FlxAHK Cursor Studio") && !WinExist("FlxAHK - Dynamics Studio")) {
        ExitApp
    }
return

OnVFXResetDefaults:
    GuiControl, VFXGUI:, VFXAutoCheck, 1
    GuiControl, VFXGUI:Choose, VFXSafeDDL, 6       ; Minimal Ring
    GuiControl, VFXGUI:Choose, VFXEllenDDL, 1      ; Shark & Water
    GuiControl, VFXGUI:Choose, VFXFurinaDDL, 2     ; Hydro Waves & Bubbles
    GuiControl, VFXGUI:Choose, VFXArlecchinoDDL, 3 ; Crimson X-Slash
    GuiControl, VFXGUI:Choose, VFXKurumiDDL, 3     ; Crimson X-Slash
    GuiControl, VFXGUI:Choose, VFXHornetDDL, 4     ; Hornet Silk
    GuiControl, VFXGUI:Choose, VFXOtherDDL, 5      ; Classic Sparks
    Gosub, OnVFXSave
return

OnVFXClose:

VFXGUIClose:

VFXGUIEscape:
    Gui, VFXGUI:Destroy
    currMode := GetCurrentActiveMode()
    currTheme := (currMode = "Anime") ? animeTheme : safeTheme
    eff := GetThemeVFX(currTheme, (currMode = "Safe"))
    physParticleStyle := eff
    IniWrite, %eff%, %dynConfig%, Effects, ParticleStyle
    SendDynamicCursorIPC("CMD 1002")

    if (!WinExist("FlxAHK Cursor Studio") && !WinExist("FlxAHK - Dynamics Studio")) {
        ExitApp
    }
return

; ============================================================================

; AGENT NOTIFIER CHARMS INTERACTION (ANTIGRAVITY & OPENCODE)

; ============================================================================

NotifyAgentCharm(agentName, state := 1) {
    agentId := (agentName = "antigravity" || agentName = "ag") ? 1 : ((agentName = "opencode" || agentName = "oc") ? 2 : 0)
    SendDynamicCursorIPC("CHARM " agentId " " state)
}

ClearAgentCharms() {
    SendDynamicCursorIPC("CHARM 0 0")
}

OnToggleAnimeQuarantine:
    ToggleAnimeQuarantine()
    ShowVisualGUI()
return

ToggleAnimeQuarantine(silent := false) {
    global iniFile, cursorsBaseDir, dynDir, animeTheme
    IniRead, isIso, %iniFile%, Settings, AnimeIsolated, 0
    hiddenBackupDir := "D:\Mouse Cursors\Hidden_Anime_Backup"
    hiddenDynBackupDir := dynDir "\themes_hidden_backup"
    targetList := ["ellen-joe", "ellen-joe-chibi", "ellen-joe-pixel", "furina-genshin-impact", "kurumi-tokisaki"]

    if (isIso) {
        ; === وضع الاستعادة: إعادة كافة الثيمات من الباك اب (الأساسية والمثبتة تلقائياً) إلى المجلدات النشطة ===
        Loop, Files, %hiddenBackupDir%\*, D
        {
            src1 := A_LoopFileFullPath
            dst1 := cursorsBaseDir "\" A_LoopFileName
            FileMoveDir, %src1%, %dst1%, 2
        }
        Loop, Files, %hiddenDynBackupDir%\*, D
        {
            src2 := A_LoopFileFullPath
            dst2 := dynDir "\themes\" A_LoopFileName
            FileMoveDir, %src2%, %dst2%, 2
        }
        FileRemoveDir, %hiddenBackupDir%
        FileRemoveDir, %hiddenDynBackupDir%
        IniWrite, 0, %iniFile%, Settings, AnimeIsolated

        if (!silent) {
            TrayTip, FlxAHK Cursors, 🔓 تم استعادة كافة مؤشرات الأنمي بنجاح!, 3, 1
        }

    } else {
        ; === وضع العزل: نقل الثيمات الأساسية والمثبتة تلقائياً إلى الباك اب الخارجي ===
        FileCreateDir, %hiddenBackupDir%
        FileCreateDir, %hiddenDynBackupDir%
        quarantinedIds := {}
        dynTargets := []
        for _, t in targetList
            dynTargets.Push(t)

        IniRead, installedSection, %iniFile%, InstalledThemes
        if (installedSection != "ERROR" && installedSection != "") {
            Loop, Parse, installedSection, `n, `r
            {
                if (InStr(A_LoopField, "=")) {
                    tParts := StrSplit(A_LoopField, "=")
                    tId := Trim(tParts[1])
                    meta := StrSplit(Trim(tParts[2]), "|")
                    tCat := (meta.Length() >= 1) ? meta[1] : "Anime"
                    if (tCat != "Safe" && tId != "arlecchino" && !InStr(tId, "Hornet")) {
                        topFolder := StrSplit(tId, "\")[1]
                        targetList.Push(topFolder)
                        dynTargets.Push(tId)
                        dynFolder := GetThemeDynamicFolder(tId)
                        if (dynFolder != "Default")
                            dynTargets.Push(dynFolder)
                        quarantinedIds[tId] := true
                    }
                }
            }
        }

        for _, t in targetList {
            src1 := cursorsBaseDir "\" t
            dst1 := hiddenBackupDir "\" t

            if FileExist(src1) {
                FileMoveDir, %src1%, %dst1%, 2
            }
        }
        for _, dt in dynTargets {
            src2 := dynDir "\themes\" dt
            dst2 := hiddenDynBackupDir "\" dt

            if FileExist(src2) {
                FileMoveDir, %src2%, %dst2%, 2
            }
        }
        IniWrite, 1, %iniFile%, Settings, AnimeIsolated
        ; التأكد من أن ثيم الأنمي النشط حالياً هو ثيم مسموح به (Arlecchino أو Hornet)
        isBuiltinQuarantined := (InStr(animeTheme, "ellen") || InStr(animeTheme, "furina") || InStr(animeTheme, "kurumi") || InStr(animeTheme, "chibi") || InStr(animeTheme, "pixel"))
        if (isBuiltinQuarantined || quarantinedIds.HasKey(animeTheme) || !FileExist(cursorsBaseDir "\" animeTheme)) {
            animeTheme := "arlecchino"
            IniWrite, arlecchino, %iniFile%, Settings, AnimeTheme

            if (GetCurrentActiveMode() = "Anime") {
                ApplyThemeMode("Anime")
            }
        }

        if (!silent) {
            TrayTip, FlxAHK Cursors, 🔒 تم عزل مؤشرات الأنمي ونقلها للباك اب بنجاح!, 3, 1
        }
    }
}
#Include %A_ScriptDir%\FlxUtils.ahk