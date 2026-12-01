#SingleInstance Off
#Persistent
#NoEnv
#MenuMaskKey vkE8      ; منع وميض/ضغطات Ctrl العرضية مع اختصارات Win/Alt في مدير المهام والطرفيات
SendMode Input
#UseHook On          ; لتحسين أداء الاختصارات المعقدة
#InstallKeybdHook    ; لضمان تتبع المفاتيح بشكل جيد
#Warn                ; لتتبع المتغيرات غير المعرفة والأخطاء المحتملة

; الترقية التلقائية إلى مفسر UIAccess (إن وُجد) قبل فرض النسخة المفردة لتفادي خطأ UIPI عند النقر المزدوج
if (!A_IsCompiled && !InStr(A_AhkPath, "_UIA") && !Flx_HasArg("/nouia")) {
    _uiaExe := Flx_FindAhkExe(true)
    if (_uiaExe != "" && InStr(_uiaExe, "_UIA")) {
        _q := Chr(34)
        Run, % _q _uiaExe _q " " _q A_ScriptFullPath _q " /nouia", %A_ScriptDir%, UseErrorLevel
        if (ErrorLevel != "ERROR")
            ExitApp
    }
}
Flx_CloseOtherInstances()
#Warn LocalSameAsGlobal, Off ; إخفاء تحذيرات المتغيرات المحلية اللي تتطابق مع جلوبال
#Warn UseUnsetGlobal, Off     ; إخفاء تحذيرات المتغيرات العامة غير المعينة
;------------------ Global Settings ------------------
iniFile := A_ScriptDir "\Flx_Settings.ini"
scriptsDir := A_ScriptDir "\Scripts"
if !FileExist(scriptsDir) {
    FileCreateDir, %scriptsDir%
}
CustomHotkeys := {}
AdvancedScripts := {}
NoFlxHotkeys := {}
HotkeyConditions := {} ; لتتبع شروط NoFlxHotkeys
AdminHintShown := false
ScriptOptions := {} ; خيارات كل سكربت (تشغيل كمسؤول / مجلد عمل) — قسم [ScriptOptions]
ActivityLogFile := A_ScriptDir "\FlxActivity.log"
global shellAppCache := "" ; سجل نشاط دائم (append-only) لا يُحذف تلقائيًا

IniRead, monitoredFolders, %iniFile%, Settings, MonitoredFolders, F:\Anime,F:\Movies
IniRead, monitoredFoldersWithSub, %iniFile%, Settings, MonitoredFoldersWithSub, F:\Anime
IniRead, excludedFolders, %iniFile%, Settings, ExcludedFolders, %A_Space%
IniRead, processNames, %iniFile%, Settings, ProcessNames, telegram.exe
IniRead, checkInterval, %iniFile%, Settings, CheckInterval, 1000
IniRead, isSecureMode, %iniFile%, Settings, IsSecureMode, 0
IniRead, showActivityNotifications, %iniFile%, Settings, ShowActivityNotifications, 0
IniRead, baseHotkey, %iniFile%, HotkeySettings, BaseKey, SC056
global baseHotkey

InitSecureModeIndicator()

; تسجيل مستقبِل WM_APP من الواجهة (FlxGUI.py) مع السماح بها عبر حدود UIPI لـ UIAccess
DllCall("user32\ChangeWindowMessageFilterEx", "Ptr", A_ScriptHwnd, "UInt", 0x8000, "UInt", 1, "Ptr", 0)
DllCall("user32\ChangeWindowMessageFilter", "UInt", 0x8000, "UInt", 1)
OnMessage(0x8000, "HandleFlxGUIReload")

; في النسخة المُجمَّعة يشير A_AhkPath إلى Flx.exe نفسه (تحقق تجريبيًا)،
; لذا نحل مسار مفسر AutoHotkey الحقيقي مرة واحدة عند الإقلاع
global gAhkExe
gAhkExe := ResolveAhkInterpreter()

; تشغيل موسّع النصوص في الخلفية (يقرأ TextExpander.tsv ويتحدّث تلقائيًا)
global gTextExpanderPID := 0
global gAgyBadgePID := 0
StartTextExpander()
StartAntigravityBadge()
OnExit("Flx_OnExit")

; التحقق من صلاحية baseHotkey
if (!baseHotkey || baseHotkey = "ERROR") {
    InputBox, baseHotkey, إدخال زر Flx, أدخل رمز المفتاح الأساسي (مثل SC056 أو SC029):,, 300, 150,,,, SC056
    if (ErrorLevel || baseHotkey = "") {
        MsgBox, 48, خطأ, لم يتم إدخال زر Flx صالح. سيتم إنهاء السكربت.
        ExitApp
    }
    IniWrite, %baseHotkey%, %iniFile%, HotkeySettings, BaseKey
}

; تحميل الاختصارات البسيطة مع شروط النافذة
IniRead, customKeys, %iniFile%, CustomHotkeys
if (customKeys = "ERROR") {
    customKeys := ""
}
Loop, Parse, customKeys, `n
{
    if (A_LoopField = "")
        continue
    KeyValue := StrSplit(A_LoopField, "=")
    if (KeyValue.Length() >= 2) {
        keyCond := Trim(KeyValue[1])
        keyCond := StrReplace(keyCond, """", "")
        action := Trim(SubStr(A_LoopField, InStr(A_LoopField, "=") + 1))
        if (InStr(keyCond, ";")) {
            keyCond := StrReplace(keyCond, ";", "VKBA")
        }
        SplitKeyCond := StrSplit(keyCond, "|")
        key := SplitKeyCond[1]
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : ""
        fullKey := key . (winCondition ? "|" . winCondition : "")
        if (CustomHotkeys.HasKey(fullKey)) {
            continue
        }
        CustomHotkeys[fullKey] := action
    }
}

; تحميل السكربتات المتقدمة مع شروط النافذة
IniRead, advScripts, %iniFile%, AdvancedScripts
if (advScripts = "ERROR") {
    advScripts := ""
}
Loop, Parse, advScripts, `n
{
    if (A_LoopField = "")
        continue
    KeyValue := StrSplit(A_LoopField, "=")
    if (KeyValue.Length() >= 2) {
        keyCond := Trim(KeyValue[1])
        keyCond := StrReplace(keyCond, """", "")
        scriptPath := Trim(SubStr(A_LoopField, InStr(A_LoopField, "=") + 1))
        if (InStr(keyCond, ";")) {
            keyCond := StrReplace(keyCond, ";", "VKBA")
        }
        SplitKeyCond := StrSplit(keyCond, "|")
        key := SplitKeyCond[1]
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : ""
        fullKey := key . (winCondition ? "|" . winCondition : "")
        if (AdvancedScripts.HasKey(fullKey)) {
            continue
        }
        if (RegExMatch(Trim(scriptPath), "i)^@CursorStudio(?:\s|$)")) {
            if (ResolveCursorStudioExe() != "") {
                AdvancedScripts[fullKey] := scriptPath
            } else {
                MsgBox, 48, تحذير, تعذر العثور على CursorStudio.exe للسكربت: %scriptPath%
            }
            continue
        }
        SplitScriptAndArgs(scriptPath, scriptRel, scriptArgs)
        fullPath := ResolveAhkActionPath(scriptRel)
        if FileExist(fullPath) {
            AdvancedScripts[fullKey] := scriptPath
        } else {
            MsgBox, 48, تحذير, ملف السكربت غير موجود: %scriptPath%
        }
    }
}

; تحميل الاختصارات بدون Flx مع شروط النافذة
IniRead, noFlxKeys, %iniFile%, NoFlx
if (noFlxKeys = "ERROR") {
    noFlxKeys := ""
}
Loop, Parse, noFlxKeys, `n
{
    if (A_LoopField = "")
        continue
    KeyValue := StrSplit(A_LoopField, "=")
    if (KeyValue.Length() >= 2) {
        keyCond := Trim(KeyValue[1])
        keyCond := StrReplace(keyCond, """", "")
        action := Trim(SubStr(A_LoopField, InStr(A_LoopField, "=") + 1))
        if (InStr(keyCond, ";")) {
            keyCond := StrReplace(keyCond, ";", "VKBA")
        }
        SplitKeyCond := StrSplit(keyCond, "|")
        key := SplitKeyCond[1]
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : ""
        fullKey := key . (winCondition ? "|" . winCondition : "")
        if (NoFlxHotkeys.HasKey(fullKey)) {
            continue
        }
        NoFlxHotkeys[fullKey] := action
        if (!HotkeyConditions.HasKey(key)) {
            HotkeyConditions[key] := {}
        }
        HotkeyConditions[key][fullKey] := winCondition
        try {
            ; تعريف الاختصار مع شرط النافذة إذا وجد
            if (winCondition) {
                Hotkey, IfWinActive, %winCondition%
                Hotkey, %key%, ExecuteNoFlxHotkeyConditional, On
                Hotkey, IfWinActive  ; إعادة تعيين السياق
            } else {
                Hotkey, IfWinActive
                Hotkey, %key%, ExecuteNoFlxHotkeyConditional, On
            }
        } catch e {
            Hotkey, IfWinActive
            MsgBox, 48, خطأ, فشل تعريف الاختصار بدون Flx عند التحميل: %key%`nالسبب: %e%
        }
    }
}

; تحميل خيارات السكربتات (تشغيل كمسؤول / مجلد عمل)
IniRead, scriptOptLines, %iniFile%, ScriptOptions
if (scriptOptLines != "ERROR" && scriptOptLines != "") {
    Loop, Parse, scriptOptLines, `n
    {
        if (A_LoopField = "")
            continue
        eq := InStr(A_LoopField, "=")
        if (eq > 1) {
            optKey := SubStr(A_LoopField, 1, eq - 1)
            optVal := SubStr(A_LoopField, eq + 1)
            if (Trim(optKey) != "")
                ScriptOptions[optKey] := optVal
        }
    }
}

; إعادة تعريف الاختصارات بناءً على baseHotkey (بعد تحميل جميع البيانات من الإعدادات)
ReloadHotkeys("")

; تهيئة وتطبيق مؤشر الماوس المحفوظ تلقائياً عند إقلاع Flx (مع تفضيل CursorStudio المستقل)
studioExe := ResolveCursorStudioExe()
if (studioExe != "") {
    Run, "%studioExe%" --init,, Hide UseErrorLevel
} else {
    cursorScript := A_ScriptDir "\Scripts\CursorSwitcher.ahk"
    if (FileExist(cursorScript) && gAhkExe != "") {
        Run, "%gAhkExe%" "%cursorScript%" /init,, Hide UseErrorLevel
    }
}

ResolveCursorStudioExe() {
    RegRead, regExe, HKCU\Software\FlxEcosystem\CursorStudio, StudioExe
    if (!ErrorLevel && regExe != "" && FileExist(regExe))
        return regExe
    localExe := A_ScriptDir "\Scripts\CursorStudio.exe"
    if (FileExist(localExe))
        return localExe
    return ""
}

TryRunCursorStudioSpec(rawSpec) {
    trimmed := Trim(rawSpec)
    if (!RegExMatch(trimmed, "i)^@CursorStudio(?:\s+(.*))?$", m))
        return false
    studioExe := ResolveCursorStudioExe()
    if (studioExe = "") {
        MsgBox, 48, خطأ, تعذر العثور على CursorStudio.exe لتنفيذ: %trimmed%
        return true
    }
    args := Trim(m1)
    if (args = "" || InStr(args, "--tab")) {
        Run, "%studioExe%" %args%,, UseErrorLevel
    } else {
        Run, "%studioExe%" %args%,, Hide UseErrorLevel
    }
    return true
}

; البحث عن الاختصار المخصص للنافذة النشطة قبل السقوط للاختصار العام
FindActiveWindowFullKey(dict, baseKey, preferredCond := "") {
    if (preferredCond != "") {
        directKey := baseKey . "|" . preferredCond
        if (dict.HasKey(directKey))
            return directKey
    }
    prefix := baseKey . "|"
    prefixLen := StrLen(prefix)
    for fullK in dict {
        if (SubStr(fullK, 1, prefixLen) = prefix) {
            cond := Trim(SubStr(fullK, prefixLen + 1))
            if (cond != "" && WinActive(cond))
                return fullK
        }
    }
    return ""
}

; تنفيذ الاختصارات بدون Flx مع التحقق من الشرط
ExecuteNoFlxHotkeyConditional:
    global NoFlxHotkeys, HotkeyConditions, scriptsDir
    keyPressed := A_ThisHotkey
    WinGet, activeExe, ProcessName, A
    currentWinCondition := activeExe ? "ahk_exe " . activeExe : ""
    fullKeyDefault := keyPressed

    ; أولوية الشرط المخصص (ahk_exe أو عنوان/فئة نافذة) قبل العام
    usedKey := FindActiveWindowFullKey(NoFlxHotkeys, keyPressed, currentWinCondition)
    if (usedKey != "") {
        action := NoFlxHotkeys[usedKey]
        LogActivity(keyPressed, "noflx", action, currentWinCondition)
    } else if (NoFlxHotkeys.HasKey(fullKeyDefault)) {
        usedKey := fullKeyDefault
        action := NoFlxHotkeys[fullKeyDefault]
        LogActivity(keyPressed, "noflx", action, currentWinCondition)
    } else {
        ; إذا لم يكن هناك اختصار مطابق، نترك المفتاح يمر بشكل طبيعي
        return
    }

    ; تنفيذ الإجراء
    if (!RunResolvedNoFlxAction(action, usedKey, true)) {
        ExecuteSingleAction(action)
    }
return

;------------------ ربط الواجهة الجديدة (PySide6) ------------------
; (التسجيل الفعلي لـ OnMessage تم نقله إلى قسم التنفيذ التلقائي أعلى الملف
; لأنه هنا بعد return كان كودًا ميتًا لا يُنفَّذ)
HandleFlxGUIReload(wParam, lParam, msg, hwnd) {
    if (wParam = 0x464C58) {
        SetTimer, DoFlxGUIReload, -50
        return 1
    }
    if (wParam = 0x464C53) {
        Suspend, % (lParam ? "On" : "Off")
        return 1
    }
}

DoFlxGUIReload:
    Reload
return

; واجهة PySide6 — ضغطة أولى تُظهرها، وضغطة ثانية تخفيها (تبقى مقيمة في جوار النظام)
OpenFlxGUI:
    savedMatchMode := A_TitleMatchMode
    SetTitleMatchMode, 2
    guiHwnd := WinExist("FlxAHK ahk_exe pythonw.exe")
    if (!guiHwnd)
        guiHwnd := WinExist("FlxAHK ahk_exe python.exe")
    SetTitleMatchMode, %savedMatchMode%
    if (guiHwnd) {
        ; مفتوحة الآن — نخفيها (الإغلاق الفعلي من قائمة جوار النظام)
        WinClose, ahk_id %guiHwnd%
        return
    }
    guiPyFile := A_ScriptDir "\Scripts\FlxShow.py"
    if FileExist(guiPyFile) {
        pyW := Flx_FindPythonW()
        if (pyW = "")
            pyW := "pythonw.exe"
        Run, "%pyW%" "%guiPyFile%", %A_ScriptDir%\Scripts, UseErrorLevel
        if (ErrorLevel = "ERROR") {
            pyC := Flx_FindPython()
            if (pyC = "")
                pyC := "python.exe"
            Run, "%pyC%" "%guiPyFile%", %A_ScriptDir%\Scripts, UseErrorLevel
        }
        if (ErrorLevel = "ERROR") {
            MsgBox, 48, خطأ, لم يتم العثور على Python لتشغيل الواجهة:`n%guiPyFile%
        }
    } else {
        MsgBox, 48, خطأ, ملف الواجهة غير موجود: %guiPyFile%
    }
return

;------------------ Hotkeys ------------------

; تعريف الاختصار الإضافي Ctrl+Win+= (وكذلك Ctrl+Win+Shift+=) لفتح الواجهة الحديثة
^#=::
^#+=::
Gosub, OpenFlxGUI
return

;------------------ Functions ------------------
#Include %A_ScriptDir%\Scripts\FlxUtils.ahk

OpenInteractiveMode:
    global baseHotkey
    ; التحقق مما إذا كانت الواجهة مفتوحة بالفعل
    IfWinExist, قائمة الاختصارات
    {
        Gui, InteractiveMenu:Destroy
        return
    }
    ; إذا لم تكن مفتوحة، افتحها
    Gui, InteractiveMenu:Destroy  ; تدمير أي نسخة قديمة للتأكد
    Gui, InteractiveMenu:Color, 2D2D2D
    Gui, InteractiveMenu:Font, c000000 s10, Segoe UI
    Gui, InteractiveMenu:Add, Text, x10 y10 w300 h25 Center cFFD700, اختر اختصارًا
    Gui, InteractiveMenu:Add, ListBox, x10 y40 w300 h230 vSelectedHotkey gExecuteFromMenu, % GenerateHotkeyListForMenu()
    Gui, InteractiveMenu:Show, w320 h270, قائمة الاختصارات
return

GenerateHotkeyListForMenu() {
    global CustomHotkeys, AdvancedScripts, NoFlxHotkeys, baseHotkey
    list := ""
    ; CustomHotkeys
    for fullKey, action in CustomHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        condition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : ""
        displayText := baseHotkey " & " . key . " - " . action . (condition ? " (" . condition . ")" : "")
        list .= displayText . "|"
    }
    ; AdvancedScripts
    for fullKey, scriptPath in AdvancedScripts {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        condition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : ""
        displayText := baseHotkey " & " . key . " - " . scriptPath . (condition ? " (" . condition . ")" : "")
        list .= displayText . "|"
    }
    ; NoFlxHotkeys
    for fullKey, action in NoFlxHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        condition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : ""
        displayText := key . " - " . action . (condition ? " (" . condition . ")" : "")
        list .= displayText . "|"
    }
    return RTrim(list, "|")
}

ExecuteFromMenu:
    global CustomHotkeys, AdvancedScripts, NoFlxHotkeys, baseHotkey, scriptsDir
    Gui, InteractiveMenu:Submit, NoHide
    if (SelectedHotkey = "") {
        return  ; لا تفعل شيئًا إذا لم يتم اختيار شيء
    }
    SplitHotkey := StrSplit(SelectedHotkey, " - ")
    if (SplitHotkey.Length() < 2) {
        MsgBox, 48, خطأ, تنسيق الاختصار غير صالح.
        return
    }
    keyDisplay := SplitHotkey[1]
    actionOrScript := SplitHotkey[2]
    
    ; استخراج الشرط إذا كان موجودًا
    condition := ""
    if (InStr(actionOrScript, "(")) {
        conditionStart := InStr(actionOrScript, "(")
        conditionEnd := InStr(actionOrScript, ")",, -1)
        condition := SubStr(actionOrScript, conditionStart + 1, conditionEnd - conditionStart - 1)
        actionOrScript := Trim(SubStr(actionOrScript, 1, conditionStart - 1))
    }
    
    ; تحديد ما إذا كان الاختصار يستخدم Flx أم لا
    isFlx := InStr(keyDisplay, baseHotkey " & ")
    key := isFlx ? StrReplace(keyDisplay, baseHotkey " & ") : keyDisplay
    fullKey := StrReplace(key, ";", "VKBA") . (condition ? "|" . condition : "")

    ; إغلاق الواجهة أولاً
    Gui, InteractiveMenu:Destroy
    
    ; إضافة تأخير 70 مللي ثانية للسماح للنافذة السابقة بأن تصبح نشطة
    Sleep, 70

    ; تنفيذ الاختصار بناءً على مصدره
    if (isFlx && CustomHotkeys.HasKey(fullKey)) {
        action := CustomHotkeys[fullKey]
        ExecuteSingleAction(action)
    } else if (isFlx && AdvancedScripts.HasKey(fullKey)) {
        scriptPath := AdvancedScripts[fullKey]
        if (!TryRunCursorStudioSpec(scriptPath)) {
            SplitScriptAndArgs(scriptPath, scriptRel, extraArgs)
            fullPath := ResolveAhkActionPath(scriptRel)
            if FileExist(fullPath) {
                RunAhkScript(fullPath, fullKey, extraArgs)
            } else {
                MsgBox, 48, خطأ, ملف السكربت غير موجود: %fullPath%
            }
        }
    } else if (!isFlx && NoFlxHotkeys.HasKey(fullKey)) {
        action := NoFlxHotkeys[fullKey]
        if (!RunResolvedNoFlxAction(action, fullKey, true)) {
            ExecuteSingleAction(action)
        }
    } else {
        MsgBox, 48, خطأ, الاختصار غير معرف: %fullKey%
    }
return

CancelInteractiveMenu:
    Gui, InteractiveMenu:Destroy
return

OpenCustomHotkeysGUI() {
    global iniFile, CustomHotkeys, AdvancedScripts, baseHotkey, NoFlxHotkeys, scriptsDir
    Gui, CustomHotkeys:Destroy
    Gui, CustomHotkeys:Color, 2D2D2D
    Gui, CustomHotkeys:Font, cFFFFFF s10, Segoe UI
    Gui, CustomHotkeys:Add, Tab3, x0 y0 w650 h450, أساسي|متقدم
    Gui, CustomHotkeys:Tab, أساسي
    Gui, CustomHotkeys:Add, Text, x20 y50 w610 h30 Center cFFD700, إدارة الاختصارات بسهولة
    Gui, CustomHotkeys:Add, Text, x20 y90 w150 h25, المفتاح (مثل T أو \):
    Gui, CustomHotkeys:Add, Edit, x180 y90 w150 h25 vHotkeyKey c000000 Background424242,
    Gui, CustomHotkeys:Add, Text, x340 y90 w300 h50 cA0A0A0, يمكن استخدام رموز مثل = أو , أيضاً
    Gui, CustomHotkeys:Add, CheckBox, x20 y120 w60 h25 vUseFlx Checked, Flx
    Gui, CustomHotkeys:Add, CheckBox, x90 y120 w60 h25 vUseCtrl, Ctrl
    Gui, CustomHotkeys:Add, CheckBox, x160 y120 w60 h25 vUseShift, Shift
    Gui, CustomHotkeys:Add, CheckBox, x230 y120 w60 h25 vUseAlt, Alt
    Gui, CustomHotkeys:Add, CheckBox, x300 y120 w60 h25 vUseWin, Win
    Gui, CustomHotkeys:Add, Text, x20 y150 w150 h25, النافذة النشطة (اختياري):
    Gui, CustomHotkeys:Add, Edit, x180 y150 w300 h25 vWinCondition c000000 Background424242,
    Gui, CustomHotkeys:Add, Button, x490 y150 w80 h25 gBrowseWinCondition, تصفح
    Gui, CustomHotkeys:Add, Button, x20 y180 w150 h40 gAddAppHotkey, فتح تطبيق
    Gui, CustomHotkeys:Add, Button, x20 y230 w150 h40 gOpenTextInput, إرسال نص
    Gui, CustomHotkeys:Add, Button, x340 y180 w150 h40 gOpenFileHotkey, فتح ملف 
    Gui, CustomHotkeys:Add, Button, x180 y180 w150 h40 gOpenFolderHotkey, فتح مجلد
    Gui, CustomHotkeys:Add, Button, x180 y230 w150 h40 gOpenHotkeyManagerGUI, إدارة الاختصارات
    Gui, CustomHotkeys:Tab, متقدم
    Gui, CustomHotkeys:Add, Text, x20 y50 w610 h30 Center cFFD700, خيارات متقدمة
    Gui, CustomHotkeys:Add, Text, x20 y75 w150 h50, زر الFlx (مثل SC056):
    Gui, CustomHotkeys:Add, Edit, x180 y90 w150 h25 vBaseHotkeyInput c000000 Background424242, %baseHotkey%
    Gui, CustomHotkeys:Add, Button, x340 y90 w150 h25 gSaveBaseHotkey, حفظ زر الFlx
    Gui, CustomHotkeys:Add, Text, x20 y110 w150 h50, المفتاح (مثل T) او اضغط اكتشاف:
    Gui, CustomHotkeys:Add, Edit, x180 y120 w150 h25 vAdvHotkeyKey c000000 Background424242,
    Gui, CustomHotkeys:Add, Button, x340 y120 w100 h25 gDetectKey, اكتشاف المفتاح
    Gui, CustomHotkeys:Add, Text, x450 y120 w190 h50 cA0A0A0, يمكن استخدام رموز مثل = أو , أيضاً
    Gui, CustomHotkeys:Add, CheckBox, x20 y150 w60 h25 vAdvUseFlx Checked, Flx
    Gui, CustomHotkeys:Add, CheckBox, x90 y150 w60 h25 vAdvUseCtrl, Ctrl
    Gui, CustomHotkeys:Add, CheckBox, x160 y150 w60 h25 vAdvUseShift, Shift
    Gui, CustomHotkeys:Add, CheckBox, x230 y150 w60 h25 vAdvUseAlt, Alt
    Gui, CustomHotkeys:Add, CheckBox, x300 y150 w60 h25 vAdvUseWin, Win
    Gui, CustomHotkeys:Add, Text, x20 y180 w150 h25, النافذة النشطة (اختياري):
    Gui, CustomHotkeys:Add, Edit, x180 y180 w300 h25 vAdvWinCondition c000000 Background424242,
    Gui, CustomHotkeys:Add, Button, x490 y180 w80 h25 gBrowseWinConditionAdv, تصفح
    Gui, CustomHotkeys:Add, Text, x20 y210 w150 h25, السكربت (كود AHK كامل):
    Gui, CustomHotkeys:Add, Edit, x180 y210 w300 h80 vAdvHotkeyScript c000000 Background424242 Multi,
    Gui, CustomHotkeys:Add, Button, x490 y210 w80 h25 gBrowseAdvAction, تصفح
    Gui, CustomHotkeys:Add, Text, x20 y300 w150 h25, اختر سكربت موجود:
    Gui, CustomHotkeys:Add, DropDownList, x180 y300 w300 h25 R10 vSelectedScript c000000 Background424242 gLoadSelectedScript, % GetScriptList()
    Gui, CustomHotkeys:Add, Button, x490 y300 w80 h25 gLoadSelectedScript, تحميل
    Gui, CustomHotkeys:Add, Button, x180 y340 w100 h30 gAddAdvHotkey, إضافة
    Gui, CustomHotkeys:Add, Button, x340 y340 w100 h30 gOpenHotkeyManagerGUI, إدارة الإختصارات
    Gui, CustomHotkeys:Show, w650 h450, إدارة الاختصارات
}

GetScriptList() {
    global scriptsDir
    scriptList := ""
    Loop, Files, %scriptsDir%\*.ahk
    {
        SplitPath, A_LoopFileName,,,, scriptName  ; يُرجع الاسم بدون .ahk
        scriptList .= scriptName "|"
    }
    return RTrim(scriptList, "|")
}

LoadSelectedScript:
    Gui, CustomHotkeys:Submit, NoHide
    if (SelectedScript != "") {
        fullPath := scriptsDir "\" SelectedScript ".ahk"
        if FileExist(fullPath) {
            FileRead, scriptContent, %fullPath%
            GuiControl, CustomHotkeys:, AdvHotkeyScript, %scriptContent%  ; عرض المحتوى للتحقق فقط
        } else {
            MsgBox, 48, خطأ, السكربت غير موجود: %fullPath%
        }
    }
return

BrowseWinCondition:
BrowseWinConditionAdv:
    ; تقديم البيانات الحالية للحفاظ على القيمة
    Gui, CustomHotkeys:Submit, NoHide
    ; إخفاء الواجهات الخاصة بالنوافذ المعنية مؤقتًا
    Gui, CustomHotkeys:Hide
    Gui, HotkeyManager:Hide

    MsgBox, 64, تعليمات, انقر على النافذة التي تريد اختيارها بعد الضغط على "موافق". سيتم إخفاء واجهات الاختصارات مؤقتًا للسماح بالاختيار.
    KeyWait, LButton, D T10
    if (ErrorLevel) {
        MsgBox, 48, خطأ, لم يتم النقر على أي نافذة خلال 10 ثوانٍ.
        Gui, CustomHotkeys:Show
        Gui, HotkeyManager:Show
        return
    }
    MouseGetPos,,, windowID
    WinGet, activeExe, ProcessName, ahk_id %windowID%
    if (activeExe) {
        condition := "ahk_exe " . activeExe
        if (A_ThisLabel = "BrowseWinCondition") {
            GuiControl, CustomHotkeys:, WinCondition, %condition%
        } else {
            GuiControl, CustomHotkeys:, AdvWinCondition, %condition%
        }
    } else {
        MsgBox, 48, خطأ, لم يتم العثور على عملية مرتبطة بالنافذة المختارة.
    }
    ; إعادة إظهار الواجهات التي أُخفيت
    Gui, CustomHotkeys:Show
    Gui, HotkeyManager:Show
return

SaveBaseHotkey:
    global baseHotkey, iniFile, CustomHotkeys, AdvancedScripts
    Gui, CustomHotkeys:Submit, NoHide
    if (BaseHotkeyInput = "") {
        MsgBox, 48, خطأ, يرجى إدخال مفتاح أساسي.
        return
    }
    oldBaseHotkey := baseHotkey
    baseHotkey := BaseHotkeyInput
    IniWrite, %baseHotkey%, %iniFile%, HotkeySettings, BaseKey
    ReloadHotkeys(oldBaseHotkey)
    MsgBox, 64, تم, تم تغيير زر الFlx إلى %baseHotkey% وإعادة تعريف الاختصارات بنجاح!
return

; في النسخة المُجمَّعة A_AhkPath يشير إلى الملف التنفيذي نفسه فلا يصلح
; لتشغيل ملفات ahk خارجية — نبحث عن تثبيت AutoHotkey حقيقي.
ResolveAhkInterpreter() {
    if (!A_IsCompiled)
        return A_AhkPath
    return Flx_FindAhkExe(true)
}

SplitScriptAndArgs(rawSpec, ByRef scriptRel, ByRef extraArgs := "") {
    rawSpec := Trim(rawSpec)
    if (rawSpec = "" || RegExMatch(rawSpec, "i)^(?:run|send(?:input|play|event)?)(?=[\s,])")) {
        scriptRel := rawSpec
        extraArgs := ""
        return false
    }
    if (RegExMatch(rawSpec, "i)^""?([^""]+?\.ahk)""?(?:\s+(.*))?$", m)) {
        scriptRel := Trim(m1)
        extraArgs := Trim(m2)
        return true
    }
    scriptRel := rawSpec
    extraArgs := ""
    return false
}

ResolveAhkActionPath(scriptRel) {
    global scriptsDir
    if (InStr(scriptRel, "\") = 1 || InStr(scriptRel, ":") = 2)
        return scriptRel
    direct := A_ScriptDir "\" scriptRel
    if (FileExist(direct))
        return direct
    return scriptsDir "\" scriptRel
}

RunResolvedNoFlxAction(action, hk := "", warnMissing := false) {
    if (!SplitScriptAndArgs(action, scriptRel, extraArgs))
        return false
    fullPath := ResolveAhkActionPath(scriptRel)
    if (FileExist(fullPath)) {
        RunAhkScript(fullPath, hk, extraArgs)
    } else if (warnMissing) {
        MsgBox, 48, خطأ, ملف السكربت غير موجود: %fullPath%
    }
    return true
}

HasFlxBindingForBaseKey(targetBaseKey) {
    global CustomHotkeys, AdvancedScripts
    StringUpper, want, targetBaseKey
    for existingKey in CustomHotkeys {
        k := RegExReplace(StrSplit(existingKey, "|")[1], "[+^!#]")
        StringUpper, kUp, k
        if (kUp = want)
            return true
    }
    for existingKey in AdvancedScripts {
        k := RegExReplace(StrSplit(existingKey, "|")[1], "[+^!#]")
        StringUpper, kUp, k
        if (kUp = want)
            return true
    }
    return false
}

RunAhkScript(fullPath, hk := "", extraArgs := "") {
    global gAhkExe, scriptsDir, ScriptOptions, AdminHintShown
    if (gAhkExe = "") {
        MsgBox, 48, خطأ, لا يوجد تثبيت AutoHotkey على الجهاز لتشغيل ملفات السكربت الخارجية:`n(النسخة المُجمَّعة Flx.exe لا تشغّلها بنفسها)`n`n%fullPath%
        return
    }
    ; خيارات السكربت: تشغيل كمسؤول (*RunAs) ومجلد العمل
    runAs := false
    workDir := scriptsDir
    if (ScriptOptions.HasKey(hk)) {
        for i, part in StrSplit(ScriptOptions[hk], "|") {
            if (part = "admin=1")
                runAs := true
            else if (InStr(part, "dir=") = 1 && StrLen(part) > 4)
                workDir := SubStr(part, 5)
        }
    }
    ; لا نستخدم *RunAs: كان يطلب UAC في كل ضغطة. السكربت يرث صلاحيات Flx
    ; نفسها — ومن يحتاج صلاحيات فعلية يشغّل Flx.exe كمسؤول مرة واحدة.
    if (runAs && !IsProcessElevated() && !AdminHintShown) {
        AdminHintShown := true
        TrayTip, FlxAHK, % "السكربت " hk " مضبوط على «مسؤول»، ولن يطلب UAC.`nلتشغيله بصلاحيات فعلية: شغّل Flx.exe كمسؤول.", 8
    }
    if (extraArgs != "")
        Run, %gAhkExe% "%fullPath%" %extraArgs%, %workDir%, UseErrorLevel
    else if (hk != "")
        Run, %gAhkExe% "%fullPath%" "%hk%", %workDir%, UseErrorLevel
    else
        Run, %gAhkExe% "%fullPath%", %workDir%, UseErrorLevel
    if (ErrorLevel = "ERROR") {
        MsgBox, 48, خطأ, فشل تشغيل السكربت: %fullPath%`nرمز: %A_LastError%
    }
}

IsProcessElevated() {
    static TOKEN_QUERY := 0x0008, TokenElevation := 20
    hProcess := DllCall("GetCurrentProcess", "Ptr")
    hToken := 0
    if !DllCall("OpenProcessToken", "Ptr", hProcess, "UInt", TOKEN_QUERY, "Ptr*", hToken)
        return false
    VarSetCapacity(elevated, 4, 0)
    ok := DllCall("GetTokenInformation", "Ptr", hToken, "Int", TokenElevation, "Ptr", &elevated, "UInt", 4, "UInt*", returned)
    DllCall("CloseHandle", "Ptr", hToken)
    return ok && (elevated != 0)
}

Flx_CloseOtherInstances() {
    prevDHW := A_DetectHiddenWindows
    DetectHiddenWindows, On
    WinGet, list, List, ahk_class AutoHotkey
    Loop, %list% {
        hwnd := list%A_Index%
        if (hwnd = A_ScriptHwnd)
            continue
        WinGetTitle, t, ahk_id %hwnd%
        if (InStr(t, "Flx.ahk") || InStr(t, "Flx.exe"))
            WinClose, ahk_id %hwnd%
    }
    DetectHiddenWindows, %prevDHW%
}

Flx_OnExit(ExitReason, ExitCode) {
    global gTextExpanderPID, gAgyBadgePID
    if (ExitReason = "Reload")
        return
    prevDHW := A_DetectHiddenWindows
    DetectHiddenWindows, On
    if (gTextExpanderPID)
        WinClose, ahk_pid %gTextExpanderPID%
    if (gAgyBadgePID)
        WinClose, ahk_pid %gAgyBadgePID%
    WinGet, list, List, ahk_class AutoHotkey
    Loop, %list% {
        hwnd := list%A_Index%
        WinGetTitle, t, ahk_id %hwnd%
        if (InStr(t, "TextExpander.ahk") || InStr(t, "AntigravityBadge.ahk"))
            WinClose, ahk_id %hwnd%
    }
    DetectHiddenWindows, %prevDHW%
}

StartAntigravityBadge() {
    global gAhkExe, scriptsDir, gAgyBadgePID
    if (gAhkExe = "")
        return
    badgeScript := scriptsDir . "\AntigravityBadge.ahk"
    if !FileExist(badgeScript)
        return
    Run, %gAhkExe% "%badgeScript%", %scriptsDir%, UseErrorLevel, gAgyBadgePID
}

StartTextExpander() {
    global gAhkExe, scriptsDir, gTextExpanderPID
    if (gAhkExe = "")
        return
    teScript := scriptsDir . "\TextExpander.ahk"
    if !FileExist(teScript)
        return
    Run, %gAhkExe% "%teScript%", %scriptsDir%, UseErrorLevel, gTextExpanderPID
}

; سجل النشاط الدائم — سطر لكل تنفيذ، بصيغة قابلة للتحليل لاحقًا:
; time | key | kind | action [| window-condition]
LogActivity(key, kind, action, winCondition := "") {
    global ActivityLogFile, showActivityNotifications
    FormatTime, _ts,, yyyy-MM-dd HH:mm:ss
    _action := StrReplace(action, "`n", " ")
    _action := StrReplace(_action, "`r", " ")
    _line := _ts . " | " . key . " | " . kind . " | " . _action
    if (winCondition != "")
        _line .= " | " . winCondition
    _line .= "`r`n"
    FileAppend, %_line%, %ActivityLogFile%, UTF-8
    if (showActivityNotifications = "1") {
        TrayTip, FlxAHK, %key%`n%_action%, 2
    }
}

ReloadHotkeys(oldBaseHotkey) {
    global baseHotkey, CustomHotkeys, AdvancedScripts, NoFlxHotkeys
    ; تعطيل الاختصارات القديمة لـ CustomHotkeys و AdvancedScripts
    for fullKey in CustomHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := SplitKeyCond[1]
        baseKey := RegExReplace(key, "[+^!#]")
        try {
            Hotkey, % oldBaseHotkey " & " . baseKey, Off
        } catch e {
            ; تجاهل الأخطاء إذا لم يكن معرفًا
        }
    }
    for fullKey in AdvancedScripts {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := SplitKeyCond[1]
        baseKey := RegExReplace(key, "[+^!#]")
        try {
            Hotkey, % oldBaseHotkey " & " . baseKey, Off
        } catch e {
            ; تجاهل الأخطاء
        }
    }
    ; تعطيل الاختصارات الثابتة القديمة
    if (oldBaseHotkey != "") {
        for _, suffix in ["", " & -", " & D", " & ,", " & =", " & c"] {
            try {
                Hotkey, % oldBaseHotkey . suffix, Off
            } catch e {
                ; تجاهل الأخطاء
            }
        }
    }
    ; تفعيل الاختصارات الجديدة لـ CustomHotkeys و AdvancedScripts
    for fullKey in CustomHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := SplitKeyCond[1]
        baseKey := RegExReplace(key, "[+^!#]")
        try {
            Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
        } catch e {
            MsgBox, 48, خطأ, فشل تعريف الاختصار: %baseHotkey% & %baseKey%`nالسبب: %e%
        }
    }
    for fullKey in AdvancedScripts {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := SplitKeyCond[1]
        baseKey := RegExReplace(key, "[+^!#]")
        try {
            Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
        } catch e {
            MsgBox, 48, خطأ, فشل تعريف السكربت المتقدم: %baseHotkey% & %baseKey%`nالسبب: %e%
        }
    }
    ; تفعيل الاختصارات الثابتة الجديدة مع احترام أي ربط للمستخدم (ويتم الارتداد لها في ExecuteHotkey)
    try {
        Hotkey, %baseHotkey%, BaseHotkeyLabel, On
        if (!HasFlxBindingForBaseKey("-")) {
            Hotkey, % baseHotkey " & -", OpenInteractiveMode, On
        }
        if (!HasFlxBindingForBaseKey("D")) {
            Hotkey, % baseHotkey " & D", ToggleSecureMode, On
        }
        if (!HasFlxBindingForBaseKey(",")) {
            Hotkey, % baseHotkey " & ,", OpenSettings, On
        }
        if (!HasFlxBindingForBaseKey("=") && !HasFlxBindingForBaseKey("VKBB")) {
            Hotkey, % baseHotkey " & =", OpenFlxGUI, On
        }
        if (!HasFlxBindingForBaseKey("C")) {
            Hotkey, % baseHotkey " & c", CycleCursorTheme, On
        }
    } catch e {
        MsgBox, 48, خطأ, فشل تعريف اختصارات Flx الأساسية:`nالسبب: %e%
    }
}

DetectKey:
    Gui, CustomHotkeys:+Disabled
    detectedKey := ""
    Loop, 255 {
        scanCode := Format("SC{:03X}", A_Index)
        if GetKeyState(scanCode, "P") {
            detectedKey := scanCode
            break
        }
        vkCode := Format("VK{:02X}", A_Index)
        if GetKeyState(vkCode, "P") {
            detectedKey := vkCode
            break
        }
    }
    if (detectedKey = "") {
        keyDetectTimedOut := 0
        SetTimer, CheckKeyTimeout, 10000
        Loop {
            if (keyDetectTimedOut)
                break
            Loop, 255 {
                scanCode := Format("SC{:03X}", A_Index)
                if GetKeyState(scanCode, "P") {
                    detectedKey := scanCode
                    break 2
                }
                vkCode := Format("VK{:02X}", A_Index)
                if GetKeyState(vkCode, "P") {
                    detectedKey := vkCode
                    break 2
                }
            }
            Sleep, 50
        }
    }
    SetTimer, CheckKeyTimeout, Off
    if (detectedKey = "") {
        MsgBox, 48, خطأ, لم يتم الضغط على أي مفتاح خلال 10 ثوانٍ.
    } else {
        detectedKey := RegExReplace(detectedKey, "[+^!#]")
        GuiControl, CustomHotkeys:, AdvHotkeyKey, %detectedKey%
    }
    Gui, CustomHotkeys:-Disabled
return

CheckKeyTimeout:
    keyDetectTimedOut := 1
return

GenerateHotkeyList() {
    global CustomHotkeys, AdvancedScripts, NoFlxHotkeys
    hotkeyList := ""
    for fullKey, action in CustomHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := SplitKeyCond[1]
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        hotkeyList .= key . " | " . winCondition . " = " . action . " (Flx)`n"
    }
    for fullKey, script in AdvancedScripts {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := SplitKeyCond[1]
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        hotkeyList .= key . " | " . winCondition . " = " . script . " (Flx)`n"
    }
    for fullKey, action in NoFlxHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := SplitKeyCond[1]
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        hotkeyList .= key . " | " . winCondition . " = " . action . " (NoFlx)`n"
    }
    return hotkeyList
}

AddAppHotkey:
    Gui, CustomHotkeys:Submit, NoHide
    if (HotkeyKey = "") {
        MsgBox, 48, خطأ, يرجى إدخال مفتاح.
        return
    }
    modifierPrefix := (UseFlx ? "" : "") . (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "")
    key := modifierPrefix . HotkeyKey
    fullKey := key . (WinCondition ? "|" . WinCondition : "")
    if (UseFlx && (CustomHotkeys.HasKey(fullKey) || AdvancedScripts.HasKey(fullKey))) {
        oldAction := CustomHotkeys[fullKey] ? CustomHotkeys[fullKey] : AdvancedScripts[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %WinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    } else if (!UseFlx && NoFlxHotkeys.HasKey(fullKey)) {
        oldAction := NoFlxHotkeys[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %WinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    }
    ; نافذة اختيار طريقة الإضافة
    Gui, AppInput:Destroy
    Gui, AppInput:Color, 2D2D2D
    Gui, AppInput:Font, cFFFFFF s10, Segoe UI
    Gui, AppInput:Add, Text, x20 y20 w300 h25, اختر طريقة إضافة التطبيق:
    Gui, AppInput:Add, Button, x20 y50 w150 h30 gBrowseAppFile, اختيار ملف تطبيق
    Gui, AppInput:Add, Button, x180 y50 w150 h30 gManualAppInput, إدخال أمر يدوي
    Gui, AppInput:Add, Button, x100 y90 w100 h30 gCancelAppInput, إلغاء
    Gui, AppInput:Show, w340 h130, إضافة تطبيق للاختصار
return

BrowseAppFile:
    Gui, AppInput:Destroy
    FileSelectFile, selectedFile, 3, , اختر تطبيقًا لفتحه, Executable Files (*.exe)
    if (selectedFile != "") {
        Gui, CustomHotkeys:Submit, NoHide
        if (UseFlx) {
            oldHotkeyCount := CustomHotkeys.Count()
            AddHotkey(HotkeyKey, "Run " . selectedFile, UseCtrl, UseShift, UseAlt, UseWin, UseFlx, WinCondition)
            if (CustomHotkeys.Count() > oldHotkeyCount || CustomHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                MsgBox, 64, تم, تمت إضافة الاختصار بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار.
            }
        } else {
            oldHotkeyCount := NoFlxHotkeys.Count()
            AddNoFlxHotkey(HotkeyKey, "Run " . selectedFile, UseCtrl, UseShift, UseAlt, UseWin, WinCondition)
            if (NoFlxHotkeys.Count() > oldHotkeyCount || NoFlxHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                MsgBox, 64, تم, تمت إضافة الاختصار بدون Flx بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار بدون Flx.
            }
        }
    }
return

ManualAppInput:
    Gui, AppInput:Destroy
    Gui, ManualInput:Destroy
    Gui, ManualInput:Color, 2D2D2D
    Gui, ManualInput:Font, cFFFFFF s10, Segoe UI
    Gui, ManualInput:Add, Text, x20 y20 w300 h25, أدخل أمر التشغيل (مثل explorer.exe shell:...):
    Gui, ManualInput:Add, Edit, x20 y50 w400 h25 vManualCommand c000000 Background424242,
    Gui, ManualInput:Add, Button, x170 y80 w100 h30 gSaveManualCommand, حفظ
    Gui, ManualInput:Add, Button, x280 y80 w100 h30 gCancelManualInput, إلغاء
    Gui, ManualInput:Show, w440 h120, إدخال أمر يدوي
return

SaveManualCommand:
    Gui, ManualInput:Submit
    if (ManualCommand != "") {
        Gui, CustomHotkeys:Submit, NoHide
        if (UseFlx) {
            oldHotkeyCount := CustomHotkeys.Count()
            AddHotkey(HotkeyKey, "Run " . ManualCommand, UseCtrl, UseShift, UseAlt, UseWin, UseFlx, WinCondition)
            if (CustomHotkeys.Count() > oldHotkeyCount || CustomHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                Gui, ManualInput:Destroy
                MsgBox, 64, تم, تمت إضافة الاختصار بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار.
                Gui, ManualInput:Destroy
            }
        } else {
            oldHotkeyCount := NoFlxHotkeys.Count()
            AddNoFlxHotkey(HotkeyKey, "Run " . ManualCommand, UseCtrl, UseShift, UseAlt, UseWin, WinCondition)
            if (NoFlxHotkeys.Count() > oldHotkeyCount || NoFlxHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                Gui, ManualInput:Destroy
                MsgBox, 64, تم, تمت إضافة الاختصار بدون Flx بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار بدون Flx.
                Gui, ManualInput:Destroy
            }
        }
    } else {
        MsgBox, 48, خطأ, يرجى إدخال أمر تشغيل.
    }
return

CancelManualInput:
    Gui, ManualInput:Destroy
return

CancelAppInput:
    Gui, AppInput:Destroy
return

OpenTextInput:
    Gui, CustomHotkeys:Submit, NoHide
    if (HotkeyKey = "") {
        MsgBox, 48, خطأ, يرجى إدخال مفتاح.
        return
    }
    modifierPrefix := (UseFlx ? "" : "") . (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "")
    key := modifierPrefix . HotkeyKey
    fullKey := key . (WinCondition ? "|" . WinCondition : "")
    if (UseFlx && (CustomHotkeys.HasKey(fullKey) || AdvancedScripts.HasKey(fullKey))) {
        oldAction := CustomHotkeys[fullKey] ? CustomHotkeys[fullKey] : AdvancedScripts[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %WinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    } else if (!UseFlx && NoFlxHotkeys.HasKey(fullKey)) {
        oldAction := NoFlxHotkeys[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %WinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    }
    Gui, TextInput:Destroy
    Gui, TextInput:Color, 2D2D2D
    Gui, TextInput:Font, cFFFFFF s10, Segoe UI
    Gui, TextInput:Add, Text, x20 y20 w150 h25, أدخل النص لإرساله:
    Gui, TextInput:Add, Edit, x180 y20 w300 h25 vTextToSend c000000 Background424242,
    Gui, TextInput:Add, Text, x20 y50 w460 h20 cA0A0A0, ملاحظة: يمكنك أيضًا إدخال إيموجي مثل 😊 أو 👍 هنا
    Gui, TextInput:Add, Button, x180 y80 w100 h30 gSaveTextHotkey, حفظ
    Gui, TextInput:Add, Button, x290 y80 w100 h30 gCancelTextInput, إلغاء
    Gui, TextInput:Show, w500 h120, إرسال نص للاختصار
return

SaveTextHotkey:
    Gui, TextInput:Submit
    if (TextToSend != "") {
        Gui, CustomHotkeys:Submit, NoHide
        if (UseFlx) {
            oldHotkeyCount := CustomHotkeys.Count()
            AddHotkey(HotkeyKey, "Send " . TextToSend, UseCtrl, UseShift, UseAlt, UseWin, UseFlx, WinCondition)
            fullKey := (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "") . HotkeyKey . (WinCondition ? "|" . WinCondition : "")
            if (CustomHotkeys.Count() > oldHotkeyCount || CustomHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                Gui, TextInput:Destroy
                MsgBox, 64, تم, تمت إضافة الاختصار بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار.
                Gui, TextInput:Destroy
            }
        } else {
            oldHotkeyCount := NoFlxHotkeys.Count()
            AddNoFlxHotkey(HotkeyKey, "Send " . TextToSend, UseCtrl, UseShift, UseAlt, UseWin, WinCondition)
            fullKey := (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "") . HotkeyKey . (WinCondition ? "|" . WinCondition : "")
            if (NoFlxHotkeys.Count() > oldHotkeyCount || NoFlxHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                Gui, TextInput:Destroy
                MsgBox, 64, تم, تمت إضافة الاختصار بدون Flx بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار بدون Flx.
                Gui, TextInput:Destroy
            }
        }
    } else {
        MsgBox, 48, خطأ, يرجى إدخال نص.
        Gui, TextInput:Destroy
    }
return

CancelTextInput:
    Gui, TextInput:Destroy
return

OpenFileHotkey:
    Gui, CustomHotkeys:Submit, NoHide
    if (HotkeyKey = "") {
        MsgBox, 48, خطأ, يرجى إدخال مفتاح.
        return
    }
    modifierPrefix := (UseFlx ? "" : "") . (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "")
    key := modifierPrefix . HotkeyKey
    fullKey := key . (WinCondition ? "|" . WinCondition : "")
    if (UseFlx && (CustomHotkeys.HasKey(fullKey) || AdvancedScripts.HasKey(fullKey))) {
        oldAction := CustomHotkeys[fullKey] ? CustomHotkeys[fullKey] : AdvancedScripts[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %WinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    } else if (!UseFlx && NoFlxHotkeys.HasKey(fullKey)) {
        oldAction := NoFlxHotkeys[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %WinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    }
    FileSelectFile, selectedFile, 3, , اختر ملفًا لفتحه, All Files (*.*)
    if (selectedFile != "") {
        if (UseFlx) {
            oldHotkeyCount := CustomHotkeys.Count()
            AddHotkey(HotkeyKey, "Run " . selectedFile, UseCtrl, UseShift, UseAlt, UseWin, UseFlx, WinCondition)
            if (CustomHotkeys.Count() > oldHotkeyCount || CustomHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                MsgBox, 64, تم, تمت إضافة الاختصار لفتح الملف بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار.
            }
        } else {
            oldHotkeyCount := NoFlxHotkeys.Count()
            AddNoFlxHotkey(HotkeyKey, "Run " . selectedFile, UseCtrl, UseShift, UseAlt, UseWin, WinCondition)
            if (NoFlxHotkeys.Count() > oldHotkeyCount || NoFlxHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                MsgBox, 64, تم, تمت إضافة الاختصار بدون Flx لفتح الملف بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار بدون Flx.
            }
        }
    }
return

OpenFolderHotkey:
    Gui, CustomHotkeys:Submit, NoHide
    if (HotkeyKey = "") {
        MsgBox, 48, خطأ, يرجى إدخال مفتاح.
        return
    }
    modifierPrefix := (UseFlx ? "" : "") . (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "")
    key := modifierPrefix . HotkeyKey
    fullKey := key . (WinCondition ? "|" . WinCondition : "")
    if (UseFlx && (CustomHotkeys.HasKey(fullKey) || AdvancedScripts.HasKey(fullKey))) {
        oldAction := CustomHotkeys[fullKey] ? CustomHotkeys[fullKey] : AdvancedScripts[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %WinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    } else if (!UseFlx && NoFlxHotkeys.HasKey(fullKey)) {
        oldAction := NoFlxHotkeys[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %WinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    }
    Gui, FolderInput:Destroy
    Gui, FolderInput:Color, 2D2D2D
    Gui, FolderInput:Font, cFFFFFF s10, Segoe UI
    Gui, FolderInput:Add, Text, x20 y20 w150 h25, أدخل مسار المجلد:
    Gui, FolderInput:Add, Edit, x180 y20 w300 h25 vFolderPath c000000 Background424242,
    Gui, FolderInput:Add, Button, x490 y20 w80 h25 gBrowseFolder, تصفح
    Gui, FolderInput:Add, Button, x180 y60 w100 h30 gSaveFolderHotkey, حفظ
    Gui, FolderInput:Add, Button, x290 y60 w100 h30 gCancelFolderInput, إلغاء
    Gui, FolderInput:Show, w600 h100, فتح مجلد للاختصار
return

BrowseFolder:
    Gui, FolderInput:Submit, NoHide
    FileSelectFolder, selectedFolder, , 3, اختر مجلدًا لفتحه
    if (selectedFolder != "") {
        GuiControl, FolderInput:, FolderPath, %selectedFolder%
    }
return

SaveFolderHotkey:
    Gui, FolderInput:Submit
    if (FolderPath != "") {
        Gui, CustomHotkeys:Submit, NoHide
        if (UseFlx) {
            oldHotkeyCount := CustomHotkeys.Count()
            AddHotkey(HotkeyKey, "Run " . FolderPath, UseCtrl, UseShift, UseAlt, UseWin, UseFlx, WinCondition)
            fullKey := (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "") . HotkeyKey . (WinCondition ? "|" . WinCondition : "")
            if (CustomHotkeys.Count() > oldHotkeyCount || CustomHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                Gui, FolderInput:Destroy
                MsgBox, 64, تم, تمت إضافة الاختصار بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار.
                Gui, FolderInput:Destroy
            }
        } else {
            oldHotkeyCount := NoFlxHotkeys.Count()
            AddNoFlxHotkey(HotkeyKey, "Run " . FolderPath, UseCtrl, UseShift, UseAlt, UseWin, WinCondition)
            fullKey := (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "") . HotkeyKey . (WinCondition ? "|" . WinCondition : "")
            if (NoFlxHotkeys.Count() > oldHotkeyCount || NoFlxHotkeys.HasKey(fullKey)) {
                GuiControl, CustomHotkeys:, HotkeyKey,
                GuiControl, CustomHotkeys:, WinCondition,
                GuiControl, CustomHotkeys:, UseFlx, 1
                GuiControl, CustomHotkeys:, UseCtrl, 0
                GuiControl, CustomHotkeys:, UseShift, 0
                GuiControl, CustomHotkeys:, UseAlt, 0
                GuiControl, CustomHotkeys:, UseWin, 0
                Gui, FolderInput:Destroy
                MsgBox, 64, تم, تمت إضافة الاختصار بدون Flx بنجاح!
            } else {
                MsgBox, 48, خطأ, فشل إضافة الاختصار بدون Flx.
                Gui, FolderInput:Destroy
            }
        }
    } else {
        MsgBox, 48, خطأ, يرجى إدخال مسار مجلد أو اختيار واحد.
        Gui, FolderInput:Destroy
    }
return

CancelFolderInput:
    Gui, FolderInput:Destroy
return
AddAdvHotkey:
    global AdvancedScripts, iniFile, baseHotkey, scriptsDir, NoFlxHotkeys
    Gui, CustomHotkeys:Submit, NoHide
    if (AdvHotkeyKey = "") {
        MsgBox, 48, خطأ, يرجى إدخال مفتاح.
        return
    }
    modifierPrefix := (AdvUseFlx ? "" : "") . (AdvUseCtrl ? "^" : "") . (AdvUseShift ? "+" : "") . (AdvUseAlt ? "!" : "") . (AdvUseWin ? "#" : "")
    key := modifierPrefix . AdvHotkeyKey
    fullKey := key . (AdvWinCondition ? "|" . AdvWinCondition : "")
    
    ; التحقق من وجود الاختصار مسبقًا
    if (AdvUseFlx && (CustomHotkeys.HasKey(fullKey) || AdvancedScripts.HasKey(fullKey))) {
        oldAction := CustomHotkeys[fullKey] ? CustomHotkeys[fullKey] : AdvancedScripts[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %AdvWinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    } else if (!AdvUseFlx && NoFlxHotkeys.HasKey(fullKey)) {
        oldAction := NoFlxHotkeys[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %AdvWinCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
    }

    if (AdvUseFlx) {
        ; [الكود الحالي لـ Flx يبقى كما هو]
        if (SelectedScript != "") {
            scriptPath := "Scripts\" SelectedScript ".ahk"
            fullScriptPath := scriptsDir "\" SelectedScript ".ahk"
            if (!FileExist(fullScriptPath)) {
                MsgBox, 48, خطأ, السكربت المختار غير موجود: %fullScriptPath%
                return
            }
            ; حذف الإدخال القديم إذا كان موجودًا
            if (AdvancedScripts.HasKey(fullKey)) {
                IniDelete, %iniFile%, AdvancedScripts, %fullKey%
            }
            IniWrite, %scriptPath%, %iniFile%, AdvancedScripts, %fullKey%
            AdvancedScripts[fullKey] := scriptPath
            baseKey := RegExReplace(key, "[+^!#]")
            try {
                Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
            } catch e {
                MsgBox, 48, خطأ, فشل تعريف السكربت المتقدم: %baseHotkey% & %baseKey%`nالسبب: %e%
                return
            }
        }
        ; إذا تم إدخال سكربت يدويًا في حقل النص
        else if (AdvHotkeyScript != "") {
            defaultScriptName := AdvHotkeyKey
            InputBox, scriptName, إدخال اسم السكربت, أدخل اسمًا للسكربت (بدون .ahk):,, 300, 150,,,, %defaultScriptName%
            if (ErrorLevel || scriptName = "") {
                return
            }
            if (SubStr(scriptName, -3) != ".ahk") {
                scriptName .= ".ahk"
            }
            scriptPath := "Scripts\" scriptName
            fullScriptPath := scriptsDir "\" scriptName
            for existingKey, existingPath in AdvancedScripts {
                if (existingPath = scriptPath && existingKey != fullKey) {
                    MsgBox, 48, خطأ, اسم السكربت %scriptName% مستخدم بالفعل لاختصار آخر.`nيرجى اختيار اسم مختلف.
                    return
                }
            }
            FileDelete, %fullScriptPath%
            FileAppend, %AdvHotkeyScript%, %fullScriptPath%, UTF-8
            if (ErrorLevel) {
                MsgBox, 48, خطأ, فشل حفظ السكربت في: %fullScriptPath%
                return
            }
            if (AdvancedScripts.HasKey(fullKey)) {
                oldScriptPath := AdvancedScripts[fullKey]
                if (oldScriptPath != scriptPath) {
                    FileDelete, % A_ScriptDir "\" oldScriptPath
                }
                IniDelete, %iniFile%, AdvancedScripts, %fullKey%
            }
            IniWrite, %scriptPath%, %iniFile%, AdvancedScripts, %fullKey%
            AdvancedScripts[fullKey] := scriptPath
            baseKey := RegExReplace(key, "[+^!#]")
            try {
                Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
            } catch e {
                MsgBox, 48, خطأ, فشل تعريف السكربت المتقدم: %baseHotkey% & %baseKey%`nالسبب: %e%
                return
            }
        } else {
            MsgBox, 48, خطأ, يرجى إدخال سكربت أو اختيار واحد من القائمة.
            return
        }
        
        ; إعادة تعيين الحقول بعد الإضافة
        GuiControl, CustomHotkeys:, AdvHotkeyKey,
        GuiControl, CustomHotkeys:, AdvHotkeyScript,
        GuiControl, CustomHotkeys:, AdvWinCondition,
        GuiControl, CustomHotkeys:, AdvUseFlx, 1
        GuiControl, CustomHotkeys:, AdvUseCtrl, 0
        GuiControl, CustomHotkeys:, AdvUseShift, 0
        GuiControl, CustomHotkeys:, AdvUseAlt, 0
        GuiControl, CustomHotkeys:, AdvUseWin, 0
        GuiControl, CustomHotkeys:, SelectedScript, % "|" GetScriptList()
        MsgBox, 64, تم, تمت إضافة السكربت المتقدم بنجاح!
    } else {
        ; إضافة اختصار بدون Flx
        oldHotkeyCount := NoFlxHotkeys.Count()
        if (SelectedScript != "") {
            scriptPath := SelectedScript ".ahk"  ; بدون "Scripts\" هنا
            fullScriptPath := scriptsDir "\" scriptPath
            if (!FileExist(fullScriptPath)) {
                MsgBox, 48, خطأ, السكربت المختار غير موجود: %fullScriptPath%
                return
            }
            AddNoFlxHotkey(AdvHotkeyKey, scriptPath, AdvUseCtrl, AdvUseShift, AdvUseAlt, AdvUseWin, AdvWinCondition)
        } else if (AdvHotkeyScript != "") {
            AddNoFlxHotkey(AdvHotkeyKey, AdvHotkeyScript, AdvUseCtrl, AdvUseShift, AdvUseAlt, AdvUseWin, AdvWinCondition)
        } else {
            MsgBox, 48, خطأ, يرجى إدخال سكربت أو اختيار واحد من القائمة.
            return
        }
        if (NoFlxHotkeys.Count() > oldHotkeyCount || NoFlxHotkeys.HasKey(fullKey)) {
            GuiControl, CustomHotkeys:, AdvHotkeyKey,
            GuiControl, CustomHotkeys:, AdvHotkeyScript,
            GuiControl, CustomHotkeys:, AdvWinCondition,
            GuiControl, CustomHotkeys:, AdvUseFlx, 1
            GuiControl, CustomHotkeys:, AdvUseCtrl, 0
            GuiControl, CustomHotkeys:, AdvUseShift, 0
            GuiControl, CustomHotkeys:, AdvUseAlt, 0
            GuiControl, CustomHotkeys:, AdvUseWin, 0
            GuiControl, CustomHotkeys:, SelectedScript, % "|" GetScriptList()
            MsgBox, 64, تم, تمت إضافة الاختصار بدون Flx بنجاح!
        } else {
            MsgBox, 48, خطأ, فشل إضافة الاختصار بدون Flx.
        }
    }
return

BrowseAdvAction:
    Gui, CustomHotkeys:Submit, NoHide
    FileSelectFile, selectedFile, 3, , اختر ملف سكربت AHK, AutoHotkey Scripts (*.ahk)
    if (selectedFile != "") {
        FileRead, scriptContent, %selectedFile%
        GuiControl, CustomHotkeys:, AdvHotkeyScript, %scriptContent%
    }
return

OpenHotkeyManagerGUI:
    global CustomHotkeys, AdvancedScripts, NoFlxHotkeys, scriptsDir
    Gui, HotkeyManager:Destroy
    Gui, HotkeyManager:Color, 2D2D2D
    Gui, HotkeyManager:Font, cFFFFFF s10, Segoe UI
    Gui, HotkeyManager:Add, Text, x20 y20 w540 h25, قائمة الاختصارات:
    Gui, HotkeyManager:Add, Edit, x20 y50 w440 h25 vSearchTerm gSearchHotkeys c000000 Background424242,
    Gui, HotkeyManager:Add, Button, x470 y50 w90 h25 gSearchHotkeys, بحث
    Gui, HotkeyManager:Add, ListView, x20 y80 w540 h200 vHotkeyList gHotkeyListEvent -Multi +Grid +LV0x10000 Background2D2D2D, المفتاح|النافذة|الإجراء|النوع
    Gui, HotkeyManager:Add, Button, x20 y290 w150 h30 gManageUnusedScripts, إدارة السكربتات غير المستخدمة
    Gui, HotkeyManager:Add, Button, x180 y290 w100 h30 gDeleteSelectedHotkeys, حذف المحدد
    Gui, HotkeyManager:Add, Button, x300 y290 w100 h30 gEditSelectedHotkey, تعديل
    Gui, HotkeyManager:Add, Button, x420 y290 w100 h30 gCancelHotkeyManager, إلغاء
    for fullKey, action in CustomHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        LV_Add("", key, winCondition, action, "بسيط (Flx)")
    }
    for fullKey, script in AdvancedScripts {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        SplitScriptAndArgs(script, scriptRel, scriptArgs)
        fullPath := ResolveAhkActionPath(scriptRel)
        displayScript := FileExist(fullPath) ? script : script . " (غير موجود)"
        LV_Add("", key, winCondition, displayScript, "متقدم (Flx)")
    }
    for fullKey, action in NoFlxHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        if (SplitScriptAndArgs(action, scriptRel, scriptArgs)) {
            fullPath := ResolveAhkActionPath(scriptRel)
            displayAction := FileExist(fullPath) ? action : action . " (غير موجود)"
        } else {
            displayAction := action
        }
        LV_Add("", key, winCondition, displayAction, "بسيط (NoFlx)")
    }
    LV_ModifyCol(1, 50)
    LV_ModifyCol(2, 100)
    LV_ModifyCol(3, 340)
    LV_ModifyCol(4, 50)
    Gui, HotkeyManager:Show, w650 h330, إدارة الاختصارات
return

ManageUnusedScripts:
    global AdvancedScripts, scriptsDir
    Gui, UnusedScripts:Destroy
    Gui, UnusedScripts:Color, 2D2D2D
    Gui, UnusedScripts:Font, cFFFFFF s10, Segoe UI
    Gui, UnusedScripts:Add, Text, x20 y20 w540 h25, السكربتات غير المستخدمة في أي اختصار:
    Gui, UnusedScripts:Add, ListBox, x20 y50 w540 h200 vUnusedScriptList c000000 Background424242, % GetUnusedScriptList()
    Gui, UnusedScripts:Add, Button, x180 y260 w100 h30 gDeleteSelectedUnusedScript, حذف المحدد
    Gui, UnusedScripts:Add, Button, x300 y260 w100 h30 gCancelUnusedScripts, إلغاء
    Gui, UnusedScripts:Show, w600 h300, إدارة السكربتات غير المستخدمة
return

GetUnusedScriptList() {
    global CustomHotkeys, AdvancedScripts, NoFlxHotkeys, scriptsDir
    usedScripts := {}
    for _, dictRef in [AdvancedScripts, NoFlxHotkeys, CustomHotkeys] {
        for fullKey, action in dictRef {
            if (SplitScriptAndArgs(action, scriptRel, _args) || dictRef = AdvancedScripts) {
                SplitPath, scriptRel,,,, baseName
                StringLower, baseLow, baseName
                if (baseLow != "")
                    usedScripts[baseLow] := true
            }
        }
    }
    scriptList := ""
    Loop, Files, %scriptsDir%\*.ahk
    {
        SplitPath, A_LoopFileName,,,, scriptName
        StringLower, lowName, scriptName
        if (lowName = "gdip" || lowName = "cybercapsule" || lowName = "flxutils" || lowName = "flxcapturefx" || lowName = "textexpander" || lowName = "enableflxuia")
            continue
        if (!usedScripts.HasKey(lowName)) {
            scriptList .= scriptName "|"
        }
    }
    return RTrim(scriptList, "|")
}

DeleteSelectedUnusedScript:
    Gui, UnusedScripts:Submit, NoHide
    if (UnusedScriptList = "") {
        MsgBox, 48, خطأ, يرجى تحديد سكربت لحذفه.
        return
    }
    fullPath := scriptsDir "\" UnusedScriptList ".ahk"
    MsgBox, 4, تأكيد, هل تريد حذف السكربت "%UnusedScriptList%"؟
    IfMsgBox, Yes
    {
        FileDelete, %fullPath%
        if (ErrorLevel) {
            MsgBox, 48, خطأ, فشل حذف السكربت: %fullPath%
        } else {
            GuiControl, UnusedScripts:, UnusedScriptList, % GetUnusedScriptList()
            MsgBox, 64, تم, تم حذف السكربت بنجاح!
        }
    }
return

CancelUnusedScripts:
    Gui, UnusedScripts:Destroy
return

CancelHotkeyManager:
    Gui, HotkeyManager:Destroy
return

SearchHotkeys:
    Gui, HotkeyManager:Submit, NoHide
    LV_Delete()
    for fullKey, action in CustomHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        if (SearchTerm = "" || InStr(key, SearchTerm) || InStr(winCondition, SearchTerm) || InStr(action, SearchTerm)) {
            LV_Add("", key, winCondition, action, "بسيط (Flx)")
        }
    }
    for fullKey, script in AdvancedScripts {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        if (SearchTerm = "" || InStr(key, SearchTerm) || InStr(winCondition, SearchTerm) || InStr(script, SearchTerm)) {
            LV_Add("", key, winCondition, script, "متقدم (Flx)")
        }
    }
    for fullKey, action in NoFlxHotkeys {
        SplitKeyCond := StrSplit(fullKey, "|")
        key := StrReplace(SplitKeyCond[1], "VKBA", ";")
        winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : "غير محدد"
        if (SearchTerm = "" || InStr(key, SearchTerm) || InStr(winCondition, SearchTerm) || InStr(action, SearchTerm)) {
            LV_Add("", key, winCondition, action, "بسيط (NoFlx)")
        }
    }
    LV_ModifyCol(1, 50)
    LV_ModifyCol(2, 100)
    LV_ModifyCol(3, 340)
    LV_ModifyCol(4, 50)
return

HotkeyListEvent:
    if (A_GuiEvent = "DoubleClick") {
        row := LV_GetNext(0)
        if (row) {
            LV_GetText(selectedKey, row, 1)
            LV_GetText(selectedWinCondition, row, 2)
            LV_GetText(type, row, 4)
            fullSelectedKey := StrReplace(selectedKey, ";", "VKBA") . (selectedWinCondition != "غير محدد" ? "|" . selectedWinCondition : "")
            Gosub, EditSelectedHotkey
        }
    }
return

EditSelectedHotkey:
    row := LV_GetNext(0)
    if (!row) {
        MsgBox, 48, خطأ, يرجى تحديد اختصار لتعديله.
        return
    }
    LV_GetText(selectedKey, row, 1)
    LV_GetText(selectedWinCondition, row, 2)
    LV_GetText(actionOrScript, row, 3)
    LV_GetText(type, row, 4)
    fullSelectedKey := StrReplace(selectedKey, ";", "VKBA") . (selectedWinCondition != "غير محدد" ? "|" . selectedWinCondition : "")
    baseKey := RegExReplace(selectedKey, "[+^!#]")
    Gui, EditHotkey:Destroy
    Gui, EditHotkey:Color, 2D2D2D
    Gui, EditHotkey:Font, cFFFFFF s10, Segoe UI
    Gui, EditHotkey:Add, Text, x20 y20 w150 h25, المفتاح:
    Gui, EditHotkey:Add, Edit, x180 y20 w150 h25 vNewKey c000000 Background424242, %baseKey%
    Gui, EditHotkey:Add, CheckBox, x20 y50 w60 h25 vUseFlx Checked, Flx
    Gui, EditHotkey:Add, CheckBox, x90 y50 w60 h25 vUseCtrl, Ctrl
    Gui, EditHotkey:Add, CheckBox, x160 y50 w60 h25 vUseShift, Shift
    Gui, EditHotkey:Add, CheckBox, x230 y50 w60 h25 vUseAlt, Alt
    Gui, EditHotkey:Add, CheckBox, x300 y50 w60 h25 vUseWin, Win
    Gui, EditHotkey:Add, Text, x20 y80 w150 h25, النافذة النشطة (اختياري):
    Gui, EditHotkey:Add, Edit, x180 y80 w300 h25 vNewWinCondition c000000 Background424242, % (selectedWinCondition != "غير محدد" ? selectedWinCondition : "")
    Gui, EditHotkey:Add, Button, x490 y80 w80 h25 gBrowseWinConditionEdit, تصفح
    if (InStr(type, "بسيط")) {
        Gui, EditHotkey:Add, Text, x20 y110 w150 h25, الإجراء:
        Gui, EditHotkey:Add, Edit, x180 y110 w300 h25 vNewAction c000000 Background424242, %actionOrScript%
    } else {
        Gui, EditHotkey:Add, Text, x20 y110 w150 h25, السكربت:
        Gui, EditHotkey:Add, Edit, x180 y110 w300 h100 vNewAction c000000 Background424242 Multi, %actionOrScript%
        SplitScriptAndArgs(actionOrScript, scriptRel, _args)
        fullPath := ResolveAhkActionPath(scriptRel)
        if FileExist(fullPath) {
            FileRead, scriptContent, %fullPath%
            GuiControl, EditHotkey:, NewAction, %scriptContent%
        }
        Gui, EditHotkey:Add, Text, x20 y220 w150 h25, اختر سكربت موجود:
        Gui, EditHotkey:Add, DropDownList, x180 y220 w300 h25 R10 vSelectedScript c000000 Background424242 gLoadSelectedScriptEdit, % GetScriptList()
        Gui, EditHotkey:Add, Button, x490 y220 w80 h25 gLoadSelectedScriptEdit, تحميل
    }
    Gui, EditHotkey:Add, Button, x180 y260 w100 h30 gSaveEditedHotkey, حفظ
    Gui, EditHotkey:Add, Button, x290 y260 w100 h30 gCancelEditHotkey, إلغاء
    Gui, EditHotkey:Add, Button, x400 y260 w100 h30 gDeleteFromEditHotkey, حذف
    if (InStr(type, "متقدم")) {
        Gui, EditHotkey:Add, Button, x180 y300 w100 h30 gOpenScriptLocation, فتح الموقع
    }
    ; تعيين حالة مفاتيح التعديل
    if (InStr(fullSelectedKey, "^"))
        GuiControl, EditHotkey:, UseCtrl, 1
    if (InStr(fullSelectedKey, "+"))
        GuiControl, EditHotkey:, UseShift, 1
    if (InStr(fullSelectedKey, "!"))
        GuiControl, EditHotkey:, UseAlt, 1
    if (InStr(fullSelectedKey, "#"))
        GuiControl, EditHotkey:, UseWin, 1
    if (InStr(type, "NoFlx"))
        GuiControl, EditHotkey:, UseFlx, 0
    else
        GuiControl, EditHotkey:, UseFlx, 1
    Gui, EditHotkey:Show, w600 h340, تعديل الاختصار
return

LoadSelectedScriptEdit:
    Gui, EditHotkey:Submit, NoHide
    if (SelectedScript != "") {
        fullPath := scriptsDir "\" SelectedScript ".ahk"
        if FileExist(fullPath) {
            FileRead, scriptContent, %fullPath%
            GuiControl, EditHotkey:, NewAction, %scriptContent%  ; عرض المحتوى للتحقق فقط
        } else {
            MsgBox, 48, خطأ, السكربت غير موجود: %fullPath%
        }
    }
return

BrowseWinConditionEdit:
    ; تقديم البيانات الحالية للحفاظ على القيمة
    Gui, EditHotkey:Submit, NoHide
    
    ; متغيرات لتتبع حالة النوافذ (true إذا كانت مفتوحة، false إذا لم تكن)
    EditHotkeyVisible := false
    CustomHotkeysVisible := false
    HotkeyManagerVisible := false
    
    ; التحقق من النوافذ المفتوحة باستخدام معرفات دقيقة
    Gui, EditHotkey:+LastFound
    if (WinExist("تعديل الاختصار ahk_id " WinExist()))
        EditHotkeyVisible := true
    
    Gui, CustomHotkeys:+LastFound
    if (WinExist("إدارة الاختصارات ahk_id " WinExist()))
        CustomHotkeysVisible := true
    
    Gui, HotkeyManager:+LastFound
    if (WinExist("إدارة الاختصارات ahk_id " WinExist()))
        HotkeyManagerVisible := true
    
    ; إخفاء جميع النوافذ المعنية مؤقتًا
    Gui, EditHotkey:Hide
    Gui, CustomHotkeys:Hide
    Gui, HotkeyManager:Hide

    MsgBox, 64, تعليمات, انقر على النافذة التي تريد اختيارها بعد الضغط على "موافق". سيتم إخفاء واجهات الاختصارات مؤقتًا للسماح بالاختيار.
    KeyWait, LButton, D T10
    if (ErrorLevel) {
        MsgBox, 48, خطأ, لم يتم النقر على أي نافذة خلال 10 ثوانٍ.
        ; إعادة إظهار النوافذ التي كانت مفتوحة فقط
        if (CustomHotkeysVisible)
            Gui, CustomHotkeys:Show
        if (HotkeyManagerVisible)
            Gui, HotkeyManager:Show
        if (EditHotkeyVisible)
            Gui, EditHotkey:Show
        return
    }
    
    ; الحصول على النافذة التي تم النقر عليها
    MouseGetPos,,, windowID
    WinGet, activeExe, ProcessName, ahk_id %windowID%
    if (activeExe) {
        condition := "ahk_exe " . activeExe
        GuiControl, EditHotkey:, NewWinCondition, %condition%
    } else {
        MsgBox, 48, خطأ, لم يتم العثور على عملية مرتبطة بالنافذة المختارة.
    }
    
    ; إعادة إظهار النوافذ التي كانت مفتوحة فقط
    if (CustomHotkeysVisible)
        Gui, CustomHotkeys:Show
    if (HotkeyManagerVisible)
        Gui, HotkeyManager:Show
    if (EditHotkeyVisible)
        Gui, EditHotkey:Show
return

OpenScriptLocation:
    global AdvancedScripts, fullSelectedKey
    scriptPath := AdvancedScripts[fullSelectedKey]
    if (scriptPath != "") {
        SplitScriptAndArgs(scriptPath, scriptRel, _args)
        fullPath := ResolveAhkActionPath(scriptRel)
        SplitPath, fullPath,, dir
        if (!Flx_ShellExecuteDeElevated("explorer.exe", """" . dir . """"))
            Run, explorer.exe "%dir%"
    } else {
        MsgBox, 48, خطأ, لا يمكن العثور على موقع السكربت.
    }
return

SaveEditedHotkey:
    Gui, EditHotkey:Submit
    if (NewKey = "") {
        MsgBox, 48, خطأ, يرجى إدخال مفتاح.
        Gui, EditHotkey:Destroy
        return
    }
    newKey := StrReplace(NewKey, ";", "VKBA")
    modifierPrefix := (UseFlx ? "" : "") . (UseCtrl ? "^" : "") . (UseShift ? "+" : "") . (UseAlt ? "!" : "") . (UseWin ? "#" : "")
    fullNewKey := modifierPrefix . newKey . (NewWinCondition ? "|" . NewWinCondition : "")
    if (fullNewKey != fullSelectedKey) {
        if (UseFlx && (CustomHotkeys.HasKey(fullNewKey) || AdvancedScripts.HasKey(fullNewKey))) {
            oldAction := CustomHotkeys[fullNewKey] ? CustomHotkeys[fullNewKey] : AdvancedScripts[fullNewKey]
            MsgBox, 4, تحذير, المفتاح %fullNewKey% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
            IfMsgBox, No
                return
        } else if (!UseFlx && NoFlxHotkeys.HasKey(fullNewKey)) {
            oldAction := NoFlxHotkeys[fullNewKey]
            MsgBox, 4, تحذير, المفتاح %fullNewKey% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
            IfMsgBox, No
                return
        }
    }
    if (InStr(type, "Flx") && !InStr(type, "NoFlx")) {
        if (InStr(type, "بسيط")) {
            DeleteHotkeyAction(fullSelectedKey)
            if (UseFlx) {
                AddHotkey(newKey, NewAction, UseCtrl, UseShift, UseAlt, UseWin, UseFlx, NewWinCondition)
            } else {
                AddNoFlxHotkey(newKey, NewAction, UseCtrl, UseShift, UseAlt, UseWin, NewWinCondition)
            }
        } else {
            DeleteAdvancedScript(fullSelectedKey)
            if (UseFlx) {
                if (SelectedScript != "") {
                    ; استخدام السكربت الموجود من القائمة المنسدلة
                    scriptPath := "Scripts\" SelectedScript ".ahk"
                    fullScriptPath := scriptsDir "\" SelectedScript ".ahk"
                    if (!FileExist(fullScriptPath)) {
                        MsgBox, 48, خطأ, السكربت المختار غير موجود: %fullScriptPath%
                        return
                    }
                    IniWrite, %scriptPath%, %iniFile%, AdvancedScripts, %fullNewKey%
                    AdvancedScripts[fullNewKey] := scriptPath
                    baseKey := RegExReplace(newKey, "[+^!#]")
                    try {
                        Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
                    } catch e {
                        MsgBox, 48, خطأ, فشل تعريف السكربت المتقدم: %baseHotkey% & %baseKey%`nالسبب: %e%
                        return
                    }
                } else if (NewAction != "") {
                    ; إدخال سكربت يدويًا
                    defaultScriptName := newKey
                    InputBox, scriptName, إدخال اسم السكربت, أدخل اسمًا للسكربت (بدون .ahk):,, 300, 150,,,, %defaultScriptName%
                    if (ErrorLevel || scriptName = "") {
                        return
                    }
                    if (SubStr(scriptName, -3) != ".ahk") {
                        scriptName .= ".ahk"
                    }
                    scriptPath := "Scripts\" scriptName
                    fullScriptPath := scriptsDir "\" scriptName
                    for existingKey, existingPath in AdvancedScripts {
                        if (existingPath = scriptPath && existingKey != fullNewKey) {
                            MsgBox, 48, خطأ, اسم السكربت %scriptName% مستخدم بالفعل لاختصار آخر.`nيرجى اختيار اسم مختلف.
                            return
                        }
                    }
                    FileDelete, %fullScriptPath%
                    FileAppend, %NewAction%, %fullScriptPath%, UTF-8
                    if (ErrorLevel) {
                        MsgBox, 48, خطأ, فشل حفظ السكربت في: %fullScriptPath%
                        return
                    }
                    IniWrite, %scriptPath%, %iniFile%, AdvancedScripts, %fullNewKey%
                    AdvancedScripts[fullNewKey] := scriptPath
                    baseKey := RegExReplace(newKey, "[+^!#]")
                    try {
                        Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
                    } catch e {
                        MsgBox, 48, خطأ, فشل تعريف السكربت المتقدم: %baseHotkey% & %baseKey%`nالسبب: %e%
                        return
                    }
                } else {
                    MsgBox, 48, خطأ, يرجى إدخال سكربت أو اختيار واحد من القائمة.
                    return
                }
            } else {
                AddNoFlxHotkey(newKey, NewAction, UseCtrl, UseShift, UseAlt, UseWin, NewWinCondition)
            }
        }
    } else {
        DeleteNoFlxHotkey(fullSelectedKey)
        if (UseFlx) {
            if (InStr(type, "بسيط")) {
                AddHotkey(newKey, NewAction, UseCtrl, UseShift, UseAlt, UseWin, UseFlx, NewWinCondition)
            } else {
                if (SelectedScript != "") {
                    scriptPath := "Scripts\" SelectedScript ".ahk"
                    fullScriptPath := scriptsDir "\" SelectedScript ".ahk"
                    if (!FileExist(fullScriptPath)) {
                        MsgBox, 48, خطأ, السكربت المختار غير موجود: %fullScriptPath%
                        return
                    }
                    IniWrite, %scriptPath%, %iniFile%, AdvancedScripts, %fullNewKey%
                    AdvancedScripts[fullNewKey] := scriptPath
                    baseKey := RegExReplace(newKey, "[+^!#]")
                    try {
                        Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
                    } catch e {
                        MsgBox, 48, خطأ, فشل تعريف السكربت المتقدم: %baseHotkey% & %baseKey%`nالسبب: %e%
                        return
                    }
                } else if (NewAction != "") {
                    defaultScriptName := newKey
                    InputBox, scriptName, إدخال اسم السكربت, أدخل اسمًا للسكربت (بدون .ahk):,, 300, 150,,,, %defaultScriptName%
                    if (ErrorLevel || scriptName = "") {
                        return
                    }
                    if (SubStr(scriptName, -3) != ".ahk") {
                        scriptName .= ".ahk"
                    }
                    scriptPath := "Scripts\" scriptName
                    fullScriptPath := scriptsDir "\" scriptName
                    for existingKey, existingPath in AdvancedScripts {
                        if (existingPath = scriptPath && existingKey != fullNewKey) {
                            MsgBox, 48, خطأ, اسم السكربت %scriptName% مستخدم بالفعل لاختصار آخر.`nيرجى اختيار اسم مختلف.
                            return
                        }
                    }
                    FileDelete, %fullScriptPath%
                    FileAppend, %NewAction%, %fullScriptPath%, UTF-8
                    if (ErrorLevel) {
                        MsgBox, 48, خطأ, فشل حفظ السكربت في: %fullScriptPath%
                        return
                    }
                    IniWrite, %scriptPath%, %iniFile%, AdvancedScripts, %fullNewKey%
                    AdvancedScripts[fullNewKey] := scriptPath
                    baseKey := RegExReplace(newKey, "[+^!#]")
                    try {
                        Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
                    } catch e {
                        MsgBox, 48, خطأ, فشل تعريف السكربت المتقدم: %baseHotkey% & %baseKey%`nالسبب: %e%
                        return
                    }
                } else {
                    MsgBox, 48, خطأ, يرجى إدخال سكربت أو اختيار واحد من القائمة.
                    return
                }
            }
        } else {
            AddNoFlxHotkey(newKey, NewAction, UseCtrl, UseShift, UseAlt, UseWin, NewWinCondition)
        }
    }
    Gui, EditHotkey:Destroy
    Gosub, OpenHotkeyManagerGUI
    MsgBox, 64, تم, تم تعديل الاختصار بنجاح!
return

CancelEditHotkey:
    Gui, EditHotkey:Destroy
return

DeleteFromEditHotkey:
    MsgBox, 4, تأكيد, هل تريد حذف الاختصار "%selectedKey%" مع شرط النافذة "%selectedWinCondition%"؟
    IfMsgBox, Yes
    {
        ; استخدام نفس الطريقة في DeleteSelectedHotkeys للتفريق بين الأنواع
        if (InStr(type, "NoFlx"))
        {
            DeleteNoFlxHotkey(fullSelectedKey)
        }
        else if (InStr(type, "بسيط"))
        {
            DeleteHotkeyAction(fullSelectedKey)
        }
        else if (InStr(type, "متقدم"))
        {
            DeleteAdvancedScript(fullSelectedKey)
        }
        Gui, EditHotkey:Destroy
        Gosub, OpenHotkeyManagerGUI
        MsgBox, 64, تم, تم حذف الاختصار بنجاح!
    }
return

DeleteSelectedHotkeys:
    selectedRows := []
    Loop {
        row := LV_GetNext(row ? row : 0)
        if (!row)
            break
        LV_GetText(key, row, 1)
        LV_GetText(winCondition, row, 2)
        LV_GetText(type, row, 4)
        fullKey := StrReplace(key, ";", "VKBA") . (winCondition != "غير محدد" ? "|" . winCondition : "")
        selectedRows.Push({Key: fullKey, Type: type})
    }
    count := selectedRows.Length()
    if (count = 0) {
        MsgBox, 48, خطأ, يرجى تحديد اختصار واحد على الأقل.
        return
    }
    MsgBox, 4, تأكيد, هل تريد حذف %count% عناصر محددة؟
    IfMsgBox, Yes
    {
        for index, item in selectedRows {
            if (InStr(item.Type, "NoFlx")) {
                DeleteNoFlxHotkey(item.Key)
            } else if (InStr(item.Type, "بسيط")) {
                DeleteHotkeyAction(item.Key)
            } else if (InStr(item.Type, "متقدم")) {
                DeleteAdvancedScript(item.Key)
            }
        }
        Gosub, OpenHotkeyManagerGUI
        MsgBox, 64, تم, تم حذف العناصر المحددة بنجاح!
    }
return

DeleteHotkeyAction(fullKey) {
    global iniFile, CustomHotkeys, baseHotkey
    IniDelete, %iniFile%, CustomHotkeys, %fullKey%
    CustomHotkeys.Delete(fullKey)
    SplitKeyCond := StrSplit(fullKey, "|")
    key := SplitKeyCond[1]
    baseKey := RegExReplace(key, "[+^!#]")
    if (!HasFlxBindingForBaseKey(baseKey)) {
        try {
            Hotkey, % baseHotkey " & " . baseKey, Off
        } catch e {
            ; تجاهل الأخطاء إذا لم يكن الاختصار معرفًا
        }
    }
}

DeleteAdvancedScript(fullKey) {
    global iniFile, AdvancedScripts, baseHotkey
    IniDelete, %iniFile%, AdvancedScripts, %fullKey%
    AdvancedScripts.Delete(fullKey)
    SplitKeyCond := StrSplit(fullKey, "|")
    key := SplitKeyCond[1]
    baseKey := RegExReplace(key, "[+^!#]")
    if (!HasFlxBindingForBaseKey(baseKey)) {
        try {
            Hotkey, % baseHotkey " & " . baseKey, Off
        } catch e {
            ; تجاهل الأخطاء
        }
    }
}

DeleteNoFlxHotkey(fullKey) {
    global iniFile, NoFlxHotkeys, HotkeyConditions
    IniDelete, %iniFile%, NoFlx, %fullKey%
    SplitKeyCond := StrSplit(fullKey, "|")
    key := SplitKeyCond[1]
    winCondition := SplitKeyCond.Length() > 1 ? SplitKeyCond[2] : ""
    NoFlxHotkeys.Delete(fullKey)
    if (HotkeyConditions.HasKey(key)) {
        HotkeyConditions[key].Delete(fullKey)
        if (HotkeyConditions[key].Count() = 0)
            HotkeyConditions.Delete(key)
    }
    try {
        if (winCondition != "") {
            Hotkey, IfWinActive, %winCondition%
            Hotkey, %key%, Off
            Hotkey, IfWinActive
        } else {
            Hotkey, IfWinActive
            Hotkey, %key%, Off
        }
    } catch e {
        Hotkey, IfWinActive
    }
}

AddHotkey(key, action, useCtrl := 0, useShift := 0, useAlt := 0, useWin := 0, useFlx := 1, winCondition := "") {
    global iniFile, CustomHotkeys, baseHotkey
    if (key = ";") {
        key := "VKBA"
    } else {
        key := Format("{:U}", key)
    }
    modifierPrefix := (useCtrl ? "^" : "") . (useShift ? "+" : "") . (useAlt ? "!" : "") . (useWin ? "#" : "")
    fullKey := modifierPrefix . key . (winCondition ? "|" . winCondition : "")
    if (CustomHotkeys.HasKey(fullKey)) {
        oldAction := CustomHotkeys[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %winCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
        DeleteHotkeyAction(fullKey)
    } else if (AdvancedScripts.HasKey(fullKey)) {
        oldScript := AdvancedScripts[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %winCondition% مستخدم بالفعل كسكربت متقدم:`n%oldScript%`nهل تريد استبداله؟
        IfMsgBox, No
            return
        DeleteAdvancedScript(fullKey)
    }
    IniWrite, %action%, %iniFile%, CustomHotkeys, %fullKey%
    CustomHotkeys[fullKey] := action
    baseKey := RegExReplace(key, "[+^!#]")
    try {
        Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
    } catch e {
        MsgBox, 48, خطأ, فشل تعريف الاختصار: %baseHotkey% & %baseKey%`nالسبب: %e%
    }
}

AddAdvancedScript(key, script, useCtrl := 0, useShift := 0, useAlt := 0, useWin := 0, defaultName := "", winCondition := "") {
    global iniFile, AdvancedScripts, scriptsDir, baseHotkey
    if (key = ";") {
        key := "VKBA"
    } else {
        key := Format("{:U}", key)
    }
    modifierPrefix := (useCtrl ? "^" : "") . (useShift ? "+" : "") . (useAlt ? "!" : "") . (useWin ? "#" : "")
    fullKey := modifierPrefix . key . (winCondition ? "|" . winCondition : "")
    defaultValue := defaultName ? defaultName : key
    InputBox, scriptName, إدخال اسم السكربت, أدخل اسمًا للسكربت (بدون .ahk):,, 300, 150,,,, %defaultValue%
    if (ErrorLevel || scriptName = "") {
        return 0
    }
    if (SubStr(scriptName, -3) != ".ahk") {
        scriptName .= ".ahk"
    }
    scriptPath := "Scripts\" scriptName
    fullScriptPath := scriptsDir "\" scriptName
    for existingKey, existingPath in AdvancedScripts {
        if (existingPath = scriptPath && existingKey != fullKey) {
            MsgBox, 48, خطأ, اسم السكربت %scriptName% مستخدم بالفعل لاختصار آخر.`nيرجى اختيار اسم مختلف.
            return 0
        }
    }
    FileDelete, %fullScriptPath%
    FileAppend, %script%, %fullScriptPath%, UTF-8
    if (ErrorLevel) {
        MsgBox, 48, خطأ, فشل حفظ السكربت في: %fullScriptPath%
        return 0
    }
    if (AdvancedScripts.HasKey(fullKey)) {
        oldScriptPath := AdvancedScripts[fullKey]
        if (oldScriptPath != scriptPath) {
            FileDelete, % A_ScriptDir "\" oldScriptPath
        }
        IniDelete, %iniFile%, AdvancedScripts, %fullKey%
    }
    IniWrite, %scriptPath%, %iniFile%, AdvancedScripts, %fullKey%
    AdvancedScripts[fullKey] := scriptPath
    baseKey := RegExReplace(key, "[+^!#]")
    try {
        Hotkey, % baseHotkey " & " . baseKey, ExecuteHotkey, On
    } catch e {
        MsgBox, 48, خطأ, فشل تعريف السكربت المتقدم: %baseHotkey% & %baseKey%`nالسبب: %e%
        return 0
    }
    return 1
}

AddNoFlxHotkey(key, action, useCtrl := 0, useShift := 0, useAlt := 0, useWin := 0, winCondition := "") {
    global iniFile, NoFlxHotkeys, HotkeyConditions, scriptsDir
    if (key = ";") {
        key := "VKBA"
    } else {
        key := Format("{:U}", key)
    }
    modifierPrefix := (useCtrl ? "^" : "") . (useShift ? "+" : "") . (useAlt ? "!" : "") . (useWin ? "#" : "")
    fullKey := modifierPrefix . key . (winCondition ? "|" . winCondition : "")
    
    ; التحقق مما إذا كان الإجراء سكربتًا
    if (InStr(action, "`n") || SplitScriptAndArgs(action, scriptRel, scriptArgs)) {
        ; حالة السكربت الموجود مسبقًا (مسار ملف مع أو بدون معاملات)
        if (!InStr(action, "`n") && SplitScriptAndArgs(action, scriptRel, scriptArgs)) {
            ; تحديد المسار الكامل
            fullScriptPath := ResolveAhkActionPath(scriptRel)
            if (!FileExist(fullScriptPath)) {
                MsgBox, 48, خطأ, ملف السكربت غير موجود: %fullScriptPath%
                return
            }
            scriptPath := action  ; استخدام المسار كما هو
        }
        ; حالة كود سكربت يدوي (متعدد الأسطر)
        else if (InStr(action, "`n")) {
            defaultValue := key
            InputBox, scriptName, إدخال اسم السكربت, أدخل اسمًا للسكربت (بدون .ahk):,, 300, 150,,,, %defaultValue%
            if (ErrorLevel || scriptName = "") {
                return
            }
            if (SubStr(scriptName, -3) != ".ahk") {
                scriptName .= ".ahk"
            }
            scriptPath := "Scripts\" scriptName
            fullScriptPath := scriptsDir "\" scriptName
            
            ; التحقق من عدم وجود تعارض في اسم السكربت
            for existingKey, existingAction in NoFlxHotkeys {
                if (existingAction = scriptPath && existingKey != fullKey) {
                    MsgBox, 48, خطأ, اسم السكربت %scriptName% مستخدم بالفعل لاختصار آخر.`nيرجى اختيار اسم مختلف.
                    return
                }
            }
            
            ; كتابة السكربت إلى ملف
            FileDelete, %fullScriptPath%
            FileAppend, %action%, %fullScriptPath%, UTF-8
            if (ErrorLevel) {
                MsgBox, 48, خطأ, فشل حفظ السكربت في: %fullScriptPath%
                return
            }
        }
        
        ; التعامل مع استبدال السكربت القديم إذا كان موجودًا
        if (NoFlxHotkeys.HasKey(fullKey)) {
            oldAction := NoFlxHotkeys[fullKey]
            SplitScriptAndArgs(oldAction, oldRel, _oldArgs)
            SplitScriptAndArgs(scriptPath, newRel, _newArgs)
            if (oldRel != newRel && oldRel != "") {
                oldResolved := ResolveAhkActionPath(oldRel)
                stillUsed := false
                for ek, ea in NoFlxHotkeys {
                    if (ek != fullKey && SplitScriptAndArgs(ea, eRel, _ea) && ResolveAhkActionPath(eRel) = oldResolved)
                        stillUsed := true
                }
                for ek, ea in AdvancedScripts {
                    if (SplitScriptAndArgs(ea, eRel, _ea) && ResolveAhkActionPath(eRel) = oldResolved)
                        stillUsed := true
                }
                if (!stillUsed && FileExist(oldResolved))
                    FileDelete, %oldResolved%
            }
            IniDelete, %iniFile%, NoFlx, %fullKey%
        }
        
        action := scriptPath  ; تحديث الإجراء ليكون المسار
    }
    
    ; التعامل مع الإجراءات البسيطة أو السكربتات
    if (NoFlxHotkeys.HasKey(fullKey)) {
        oldAction := NoFlxHotkeys[fullKey]
        MsgBox, 4, تحذير, المفتاح %key% مع شرط النافذة %winCondition% مستخدم بالفعل:`n%oldAction%`nهل تريد استبداله؟
        IfMsgBox, No
            return
        DeleteNoFlxHotkey(fullKey)
    }
    
    IniWrite, %action%, %iniFile%, NoFlx, %fullKey%
    NoFlxHotkeys[fullKey] := action
    
    if (!HotkeyConditions.HasKey(modifierPrefix . key)) {
        HotkeyConditions[modifierPrefix . key] := {}
    }
    HotkeyConditions[modifierPrefix . key][fullKey] := winCondition
    
    try {
        if (winCondition) {
            Hotkey, IfWinActive, %winCondition%
            Hotkey, % modifierPrefix . key, ExecuteNoFlxHotkeyConditional, On
            Hotkey, IfWinActive
        } else {
            Hotkey, IfWinActive
            Hotkey, % modifierPrefix . key, ExecuteNoFlxHotkeyConditional, On
        }
    } catch e {
        Hotkey, IfWinActive
        MsgBox, 48, خطأ, فشل تعريف الاختصار بدون Flx: %fullKey%`nالسبب: %e%
    }
}

ExecuteHotkey:
    global CustomHotkeys, AdvancedScripts, baseHotkey, scriptsDir
    keyPressed := StrReplace(A_ThisHotkey, baseHotkey " & ")
    ctrlState := GetKeyState("Ctrl", "P")
    shiftState := GetKeyState("Shift", "P")
    altState := GetKeyState("Alt", "P")
    winState := GetKeyState("LWin", "P") || GetKeyState("RWin", "P")
    modifierPrefix := (ctrlState ? "^" : "") . (shiftState ? "+" : "") . (altState ? "!" : "") . (winState ? "#" : "")
    baseKey := modifierPrefix . keyPressed
    WinGet, activeExe, ProcessName, A
    currentWinCondition := activeExe ? "ahk_exe " . activeExe : ""
    fullKeyDefault := baseKey
    ; الأولوية دائمًا للاختصار المخصص للنافذة النشطة (سكربت أو بسيط) قبل العام
    advWinKey := FindActiveWindowFullKey(AdvancedScripts, baseKey, currentWinCondition)
    simpleWinKey := (advWinKey != "") ? "" : FindActiveWindowFullKey(CustomHotkeys, baseKey, currentWinCondition)
    if (advWinKey != "") {
        scriptPath := AdvancedScripts[advWinKey]
        if (RegExMatch(Trim(scriptPath), "i)^@CursorStudio(?:\s|$)")) {
            LogActivity(baseHotkey " & " baseKey, "advanced", scriptPath, currentWinCondition)
            TryRunCursorStudioSpec(scriptPath)
        } else {
            SplitScriptAndArgs(scriptPath, scriptRel, extraArgs)
            fullPath := ResolveAhkActionPath(scriptRel)
            if FileExist(fullPath) {
                LogActivity(baseHotkey " & " baseKey, "advanced", scriptPath, currentWinCondition)
                RunAhkScript(fullPath, advWinKey, extraArgs)
            } else {
                MsgBox, 48, خطأ, ملف السكربت غير موجود: %fullPath%
            }
        }
    }
    else if (simpleWinKey != "") {
        action := CustomHotkeys[simpleWinKey]
        LogActivity(baseHotkey " & " baseKey, "simple", action, currentWinCondition)
        ExecuteSingleAction(action)
    }
    else if (AdvancedScripts.HasKey(fullKeyDefault)) {
        scriptPath := AdvancedScripts[fullKeyDefault]
        if (RegExMatch(Trim(scriptPath), "i)^@CursorStudio(?:\s|$)")) {
            LogActivity(baseHotkey " & " baseKey, "advanced", scriptPath, currentWinCondition)
            TryRunCursorStudioSpec(scriptPath)
        } else {
            SplitScriptAndArgs(scriptPath, scriptRel, extraArgs)
            fullPath := ResolveAhkActionPath(scriptRel)
            if FileExist(fullPath) {
                LogActivity(baseHotkey " & " baseKey, "advanced", scriptPath, currentWinCondition)
                RunAhkScript(fullPath, fullKeyDefault, extraArgs)
            } else {
                MsgBox, 48, خطأ, ملف السكربت غير موجود: %fullPath%
            }
        }
    }
    else if (CustomHotkeys.HasKey(fullKeyDefault)) {
        action := CustomHotkeys[fullKeyDefault]
        LogActivity(baseHotkey " & " baseKey, "simple", action, currentWinCondition)
        ExecuteSingleAction(action)
    }
    else if (modifierPrefix = "") {
        ; ارتداد للوظائف المدمجة عند وجود اختصارات معدّلة/مشروطة على نفس المفتاح
        if (keyPressed = "-")
            Gosub, OpenInteractiveMode
        else if (keyPressed = "D")
            ToggleSecureMode()
        else if (keyPressed = ",")
            OpenSettings()
        else if (keyPressed = "=" || keyPressed = "VKBB")
            Gosub, OpenFlxGUI
        else if (keyPressed = "C")
            Gosub, CycleCursorTheme
    }
return

ExecuteSingleAction(action) {
    action := Trim(action)
    if (RegExMatch(action, "i)^Run(?:[\s,]+)(.+)$", mRun)) {
        command := Trim(mRun1)
        targetPath := command
        if (SubStr(command, 1, 1) = """") {
            qPos := InStr(command, """", false, 2)
            if (qPos > 2)
                targetPath := SubStr(command, 2, qPos - 2)
        } else if (RegExMatch(command, "i)^(.+?\.(?:exe|bat|cmd|lnk|msc|ahk))(?:\s|$)", mExe)) {
            targetPath := mExe1
        }
        targetPath := StrReplace(Trim(targetPath, " `t"""), "/", "\")

        if (InStr(FileExist(targetPath), "D")) {
            if (!Flx_ShellExecuteDeElevated("explorer.exe", """" . targetPath . """")) {
                Run, explorer.exe "%targetPath%", , UseErrorLevel
                if (ErrorLevel = "ERROR") {
                    MsgBox, 48, خطأ, فشل فتح المجلد: %targetPath%`nرمز: %A_LastError%
                }
            }
            return
        }

        ; الحصول على المسار الكامل للتطبيق
        fullPath := targetPath

        ; التحقق من النافذة المركزة فقط (مع تطبيع الاقتباس/الشرطة المائلة)
        WinGet, activeFullPath, ProcessPath, A
        WinGet, activeID, ID, A
        if (fullPath != "" && activeFullPath = fullPath) {
            WinMinimize, ahk_id %activeID%
            return
        }

        ; البحث عن النافذة إذا لم تكن مركزة
        WinGet, processList, List
        found := false
        targetID := ""
        if (fullPath != "") {
            Loop, %processList% {
                thisID := processList%A_Index%
                WinGet, thisPath, ProcessPath, ahk_id %thisID%
                if (thisPath = fullPath) {
                    found := true
                    targetID := thisID
                    break
                }
            }
        }

        if (found) {
            WinGet, thisState, MinMax, ahk_id %targetID%
            if (thisState = -1) {
                WinRestore, ahk_id %targetID%
            }
            WinActivate, ahk_id %targetID%
        } else if (RegExMatch(targetPath, "i)\.ahk$") && FileExist(targetPath) && gAhkExe != "") {
            _extraArgs := ""
            if (RegExMatch(command, "i)^(?:""[^""]+""|\S+?\.ahk)\s+(.*)$", _mArg))
                _extraArgs := " " . Trim(_mArg1)
            Run, "%gAhkExe%" "%targetPath%"%_extraArgs%, , UseErrorLevel
            if (ErrorLevel = "ERROR") {
                MsgBox, 48, خطأ, فشل تشغيل السكربت: %targetPath%`nرمز: %A_LastError%
            }
        } else {
            if (!Flx_RunAsStandardUser(command)) {
                MsgBox, 48, خطأ, فشل تشغيل: %command%`nرمز: %A_LastError%
            }
        }
    } else if (RegExMatch(action, "i)^Send(?:[\s,]+)(.+)$", mSend)) {
        command := Trim(mSend1)
        Send, %command%
    } else if (InStr(action, "WinMinimize") = 1) {
        if (!IsShellDesktopOrTaskbar("A"))
            WinMinimize, A
    } else if (InStr(action, "WinMaximize") = 1) {
        if (!IsShellDesktopOrTaskbar("A"))
            WinMaximize, A
    } else if (InStr(action, "WinClose") = 1) {
        if (!IsShellDesktopOrTaskbar("A"))
            WinClose, A
    } else {
        try {
            if (!Flx_RunAsStandardUser(action)) {
                MsgBox, 48, خطأ, فشل تنفيذ الأمر: %action%`nرمز: %A_LastError%
            }
        } catch e {
            MsgBox, 48, خطأ, الأمر غير مدعوم أو غير صالح: %action%`nالسبب: %e%
        }
    }
}

IsShellDesktopOrTaskbar(winTitle := "A") {
    WinGetClass, activeClass, %winTitle%
    return (activeClass = "Progman" || activeClass = "WorkerW" || activeClass = "Shell_TrayWnd" || activeClass = "Shell_SecondaryTrayWnd")
}

;------------------ Additional Hotkeys and Functions ------------------

ToggleSecureMode() {
    global isSecureMode, checkInterval, processNames, iniFile
    isSecureMode := !isSecureMode
    IniWrite, %isSecureMode%, %iniFile%, Settings, IsSecureMode
    if (isSecureMode) {
        WinGet, activeWindow, ID, A
        Gui, SecureModeIndicator:Show, NoActivate
        processList := StrSplit(processNames, ",")
        for index, proc in processList {
            proc := Trim(proc)
            if (proc = "")
                continue
            Process, Exist, %proc%
            if (ErrorLevel) {
                Process, Close, %proc%
            }
        }
        SetTimer, CheckSecureMode, %checkInterval%
        WinActivate, ahk_id %activeWindow%
    } else {
        Gui, SecureModeIndicator:Hide
        SetTimer, CheckSecureMode, Off
    }
}

CheckSecureMode:
    global isSecureMode, processNames
    if (isSecureMode) {
        processList := StrSplit(processNames, ",")
        for index, proc in processList {
            proc := Trim(proc)
            if (proc = "")
                continue
            Process, Exist, %proc%
            if (ErrorLevel) {
                Process, Close, %proc%
            }
        }
        CloseMonitoredFolders()
    }
return

CloseMonitoredFolders() {
    global monitoredFolders, monitoredFoldersWithSub, excludedFolders, shellAppCache
    ; نُخزّن كائن Shell ونعيد استخدامه بدل إنشائه في كل دورة فحص (توفير موارد)
    try {
        if !IsObject(shellAppCache)
            shellAppCache := ComObjCreate("Shell.Application")
        windows := shellAppCache.Windows
    } catch {
        shellAppCache := ""
        return
    }
    folderList := StrSplit(monitoredFolders, ",")
    folderListWithSub := StrSplit(monitoredFoldersWithSub, ",")
    excludedList := StrSplit(excludedFolders, ",")

    for window in windows {
        try {
            windowFolder := window.document.Folder.Self.Path
        } catch {
            continue
        }
        currentFolder := Trim(windowFolder, " `t`r`n\\")
        if (currentFolder = "")
            continue
        StringLower, currentFolder, currentFolder

        ; التحقق من المجلدات المستثناة (مع مطابقة حدود المجلد ومنع المطابقة الفارغة)
        for index, excluded in excludedList {
            excluded := Trim(excluded, " `t`r`n\\")
            if (excluded = "")
                continue
            StringLower, excluded, excluded
            if (currentFolder = excluded || InStr(currentFolder, excluded "\") = 1) {
                continue 2 ; تخطي هذه النافذة إذا كانت في مجلد مستثنى
            }
        }

        ; التحقق من المجلدات المراقبة بدون تفرعات
        for index, folder in folderList {
            targetFolder := Trim(folder, " `t`r`n\\")
            if (targetFolder = "")
                continue
            StringLower, targetFolder, targetFolder
            if (currentFolder = targetFolder) {
                window.Quit()
                break
            }
        }

        ; التحقق من المجلدات المراقبة مع تفرعاتها
        for index, folder in folderListWithSub {
            targetFolder := Trim(folder, " `t`r`n\\")
            if (targetFolder = "")
                continue
            StringLower, targetFolder, targetFolder
            if (currentFolder = targetFolder || InStr(currentFolder, targetFolder "\") = 1) {
                window.Quit()
                break
            }
        }
    }
}

OpenSettings() {
    global monitoredFolders, monitoredFoldersWithSub, excludedFolders, processNames, checkInterval
    Gui, GuiSettings:Destroy
    Gui, GuiSettings:Color, 2D2D2D
    Gui, GuiSettings:Font, cFFFFFF s10, Segoe UI
    Gui, GuiSettings:Add, Text, x10 y10 w530 h30 Center cFFD700, إعدادات السكربت
    Gui, GuiSettings:Add, Text, x10 y50 w200 h25, المجلدات المراقبة (بدون تفرعات):
    Gui, GuiSettings:Add, Edit, x220 y50 w300 h25 vMonFolders c000000 Background424242, %monitoredFolders%
    Gui, GuiSettings:Add, Button, x530 y50 w80 h25 gBrowseFolders, تصفح
    Gui, GuiSettings:Add, Text, x10 y85 w200 h25, المجلدات المراقبة (مع تفرعات):
    Gui, GuiSettings:Add, Edit, x220 y85 w300 h25 vMonFoldersWithSub c000000 Background424242, %monitoredFoldersWithSub%
    Gui, GuiSettings:Add, Button, x530 y85 w80 h25 gBrowseFoldersWithSub, تصفح
    Gui, GuiSettings:Add, Text, x10 y155 w200 h25, العمليات المراقبة (افصل بفواصل):
    Gui, GuiSettings:Add, Edit, x220 y155 w300 h25 vProcNames c000000 Background424242, %processNames%
    Gui, GuiSettings:Add, Button, x530 y155 w80 h25 gBrowseProcesses, تصفح
    Gui, GuiSettings:Add, Text, x10 y120 w200 h25, المجلدات المستثناة (مع تفرعات):
    Gui, GuiSettings:Add, Edit, x220 y120 w300 h25 vExclFolders c000000 Background424242, %excludedFolders%
    Gui, GuiSettings:Add, Button, x530 y120 w80 h25 gBrowseExcludedFolders, تصفح
    Gui, GuiSettings:Add, Text, x10 y190 w200 h25, فترة الفحص (بالملي ثانية):
    Gui, GuiSettings:Add, Edit, x220 y190 w300 h25 vChkInterval c000000 Background424242, %checkInterval%
    Gui, GuiSettings:Add, Button, x260 y235 w100 h30 gSaveSettings, حفظ
    Gui, GuiSettings:Add, Button, x370 y235 w100 h30 gCancelSettings, إلغاء
    Gui, GuiSettings:Font, cA0A0A0 s8
    Gui, GuiSettings:Add, Text, x10 y275 w620 h20 Center, استخدم الفواصل لفصل المجلدات والعمليات، أو زر التصفح للإضافة
    Gui, GuiSettings:Show, w630 h300, إعدادات السكربت
    
}

; واجهة مؤشر وضع التسريع
InitSecureModeIndicator() {
    global isSecureMode, checkInterval
    Gui, SecureModeIndicator:New, +LastFound +AlwaysOnTop +ToolWindow -Caption +E0x20
    Gui, SecureModeIndicator:Color, 000000
    WinSet, TransColor, 000000
    Gui, SecureModeIndicator:Font, s12 cFFFFFF, Arial
    Gui, SecureModeIndicator:Add, Text, BackgroundTrans, وضع التسريع
    WinSet, Transparent, 150
    ; تحديد الإحداثيات دائمًا
    if (isSecureMode) {
        Gui, SecureModeIndicator:Show, x0 y0 w100 h30 NoActivate
        SetTimer, CheckSecureMode, %checkInterval%
    } else {
        ; تحديد الإحداثيات قبل الإخفاء لضمان الموقع الصحيح عند الإظهار لاحقًا
        Gui, SecureModeIndicator:Show, x0 y0 w100 h30 NoActivate
        Gui, SecureModeIndicator:Hide
        SetTimer, CheckSecureMode, Off
    }
}


BrowseFolders:
    Gui, GuiSettings:Submit, NoHide
    FileSelectFolder, selectedFolder, , 3, اختر مجلدًا للمراقبة
    if (selectedFolder != "") {
        if (MonFolders = "")
            GuiControl, GuiSettings:, MonFolders, %selectedFolder%
        else
            GuiControl, GuiSettings:, MonFolders, %MonFolders%,%selectedFolder%
    }
return

BrowseFoldersWithSub:
    Gui, GuiSettings:Submit, NoHide
    FileSelectFolder, selectedFolder, , 3, اختر مجلدًا للمراقبة مع تفرعاته
    if (selectedFolder != "") {
        if (MonFoldersWithSub = "")
            GuiControl, GuiSettings:, MonFoldersWithSub, %selectedFolder%
        else
            GuiControl, GuiSettings:, MonFoldersWithSub, %MonFoldersWithSub%,%selectedFolder%
    }
return

BrowseExcludedFolders:
    Gui, GuiSettings:Submit, NoHide
    FileSelectFolder, selectedFolder, , 3, اختر مجلدًا لاستثنائه
    if (selectedFolder != "") {
        if (ExclFolders = "")
            GuiControl, GuiSettings:, ExclFolders, %selectedFolder%
        else
            GuiControl, GuiSettings:, ExclFolders, %ExclFolders%,%selectedFolder%
    }
return

BrowseProcesses:
    Gui, GuiSettings:Submit, NoHide
    FileSelectFile, selectedFile, 3, , اختر عملية للمراقبة, Executable Files (*.exe)
    if (selectedFile != "") {
        SplitPath, selectedFile, fileName
        if (ProcNames = "")
            GuiControl, GuiSettings:, ProcNames, %fileName%
        else
            GuiControl, GuiSettings:, ProcNames, %ProcNames%,%fileName%
    }
return

SaveSettings:
    global monitoredFolders, monitoredFoldersWithSub, excludedFolders, processNames, checkInterval, iniFile
    Gui, GuiSettings:Submit, NoHide
    monitoredFolders := MonFolders
    monitoredFoldersWithSub := MonFoldersWithSub
    excludedFolders := ExclFolders
    processNames := ProcNames
    if (ChkInterval != "" && RegExMatch(ChkInterval, "^\d+$"))
        checkInterval := ChkInterval
    else {
        MsgBox, 48, تحذير, يجب أن تكون فترة الفحص عددًا صحيحًا.
    }
    IniWrite, %monitoredFolders%, %iniFile%, Settings, MonitoredFolders
    IniWrite, %monitoredFoldersWithSub%, %iniFile%, Settings, MonitoredFoldersWithSub
    IniWrite, %excludedFolders%, %iniFile%, Settings, ExcludedFolders
    IniWrite, %processNames%, %iniFile%, Settings, ProcessNames
    IniWrite, %checkInterval%, %iniFile%, Settings, CheckInterval
    Gui, GuiSettings:Destroy
return

CancelSettings:
    Gui, GuiSettings:Destroy
return


BaseHotkeyLabel:
    WinGetClass, active_class, A
    if (active_class = "Progman" || active_class = "WorkerW") {
        Gosub, PressN
    } else {
        IniRead, _flxTapCycle, %iniFile%, HotkeySettings, StandaloneFlxTapCycle, 1
        if (_flxTapCycle = 1) {
            Gosub, CycleCursorTheme
        } else {
            Gosub, OpenInteractiveMode
        }
    }
return

PressN:
    send, ^+!n
return

CycleCursorTheme:
    studioExe := ResolveCursorStudioExe()
    if (studioExe != "") {
        Run, "%studioExe%" --cycle,, Hide UseErrorLevel
    } else {
        cursorScript := A_ScriptDir "\Scripts\CursorSwitcher.ahk"
        if (FileExist(cursorScript) && gAhkExe != "") {
            Run, "%gAhkExe%" "%cursorScript%" /cycle,, Hide UseErrorLevel
        }
    }
return

#Include %A_ScriptDir%\Scripts\Lib_DeElevate.ahk

