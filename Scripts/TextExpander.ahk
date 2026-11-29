#NoEnv
#SingleInstance force
#Persistent
#NoTrayIcon
SendMode Input
SetWorkingDir %A_ScriptDir%
FileEncoding, UTF-8

; موسّع النصوص — يقرأ الاختصارات من TextExpander.tsv والخيارات من TextExpander.ini
; ويعيد التحميل تلقائيًا عند أي تعديل من الواجهة (بدون إعادة تشغيل).

global TE_TSV := A_ScriptDir "\TextExpander.tsv"
global TE_INI := A_ScriptDir "\TextExpander.ini"
global TE_Enabled := true
global TE_Immediate := false
global ExpansionText := {}
global RegisteredKeys := []
global LastTsvSig := ""
global LastIniSig := ""

LoadOptions()
ReloadExpansions()
LastTsvSig := GetFileSig(TE_TSV)
LastIniSig := GetFileSig(TE_INI)
SetTimer, TE_Watch, 800
return

GetFileSig(path) {
    if !FileExist(path)
        return ""
    FileGetTime, t, %path%, M
    FileGetSize, s, %path%
    return t . "|" . s
}

TE_Watch:
    changed := false
    tsvSig := GetFileSig(TE_TSV)
    if (tsvSig != LastTsvSig) {
        LastTsvSig := tsvSig
        changed := true
    }
    iniSig := GetFileSig(TE_INI)
    if (iniSig != LastIniSig) {
        LastIniSig := iniSig
        changed := true
    }
    if (changed) {
        LoadOptions()
        ReloadExpansions()
    }
return

LoadOptions() {
    global TE_INI, TE_Enabled, TE_Immediate
    enabled := "ERROR"
    immediate := "ERROR"
    if FileExist(TE_INI) {
        IniRead, enabled, %TE_INI%, Options, Enabled, ERROR
        IniRead, immediate, %TE_INI%, Options, Immediate, ERROR
        ; احتياط: إذا كُتب الملف بـ UTF-8 مع BOM فقد يفشل IniRead في إيجاد [Options]
        if (enabled = "ERROR" || immediate = "ERROR") {
            FileRead, rawIni, %TE_INI%
            rawIni := LTrim(rawIni, Chr(0xFEFF))
            inOpts := false
            Loop, Parse, rawIni, `n, `r
            {
                line := Trim(A_LoopField)
                if (line = "" || SubStr(line, 1, 1) = ";")
                    continue
                if (SubStr(line, 1, 1) = "[" && SubStr(line, 0) = "]") {
                    inOpts := (StringLower(SubStr(line, 2, StrLen(line) - 2)) = "options")
                    continue
                }
                if (!inOpts || !InStr(line, "="))
                    continue
                eq := InStr(line, "=")
                k := StringLower(Trim(SubStr(line, 1, eq - 1)))
                v := StringLower(Trim(SubStr(line, eq + 1)))
                if (k = "enabled" && enabled = "ERROR")
                    enabled := v
                else if (k = "immediate" && immediate = "ERROR")
                    immediate := v
            }
        }
    }
    if (enabled = "ERROR")
        enabled := "1"
    if (immediate = "ERROR")
        immediate := "0"
    enLow := StringLower(enabled)
    imLow := StringLower(immediate)
    TE_Enabled := (enLow = "1" || enLow = "true" || enLow = "yes")
    TE_Immediate := (imLow = "1" || imLow = "true" || imLow = "yes")
}

StringLower(s) {
    StringLower, out, s
    return out
}

ReloadExpansions() {
    global TE_TSV, TE_Enabled, TE_Immediate, ExpansionText, RegisteredKeys
    DisableAll()
    ExpansionText := {}
    if (!TE_Enabled)
        return
    if !FileExist(TE_TSV)
        return
    Loop, Read, %TE_TSV%
    {
        line := A_LoopReadLine
        if (Trim(line) = "")
            continue
        tabPos := InStr(line, "`t")
        if (!tabPos)
            continue
        abbrev := SubStr(line, 1, tabPos - 1)
        if (abbrev = "" || StrLen(abbrev) > 40)
            continue
        replacement := UnescapeField(SubStr(line, tabPos + 1))
        key := ":X" . (TE_Immediate ? "*" : "") . ":" . abbrev
        try {
            Hotstring(key, "FlxExpand", "On")
        } catch {
            continue
        }
        ExpansionText[key] := replacement
        ExpansionText["@" . abbrev] := replacement
        RegisteredKeys.Push(key)
    }
    try Hotstring("Reset")
}

DisableAll() {
    global RegisteredKeys
    for _, key in RegisteredKeys {
        try Hotstring(key, "FlxExpand", "Off")
    }
    RegisteredKeys := []
}

UnescapeField(text) {
    text := StrReplace(text, "\\", Chr(1))
    text := StrReplace(text, "\n", "`n")
    text := StrReplace(text, "\t", A_Tab)
    text := StrReplace(text, Chr(1), "\")
    return text
}

FlxExpand() {
    global ExpansionText
    key := A_ThisHotkey
    text := ""
    if (ExpansionText.HasKey(key))
        text := ExpansionText[key]
    else {
        ; احتياط: استخراج الاختصار من الاسم الدائم مهما كان ترتيب الخيارات
        abbrev := RegExReplace(key, "^:[^:]*:")
        if (ExpansionText.HasKey("@" . abbrev))
            text := ExpansionText["@" . abbrev]
    }
    if (text = "")
        return
    lines := StrSplit(text, "`n")
    Loop % lines.Length() {
        SendInput, % "{Text}" . lines[A_Index]
        if (A_Index < lines.Length())
            SendInput, {Enter}
    }
}
