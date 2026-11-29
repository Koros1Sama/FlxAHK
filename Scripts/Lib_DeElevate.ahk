; =========================================================================
; Lib_DeElevate.ahk — تشغيل البرامج والملفات والروابط بصلاحيات المستخدم العادي
; عبر واجهة Windows Explorer COM (IShellDispatch2.ShellExecute) حتى لو كان
; FlxAHK يعمل كمسؤول (Admin) أو بصلاحيات UIAccess.
; =========================================================================

Flx_ShellExecuteDeElevated(file, args := "", workDir := "", verb := "", showCmd := 1) {
    try {
        shellWindows := ComObjCreate("Shell.Application").Windows
        if (!shellWindows)
            return false
        VarSetCapacity(_hwnd, 4, 0)
        desktop := shellWindows.FindWindowSW(0, "", 8, ComObj(0x4003, &_hwnd), 1)
        if (!desktop)
            return false
        ; SID_STopLevelBrowser = {4C96BE40-915C-11CF-99D3-00AA004AE837}
        ; IID_IShellBrowser    = {000214E2-0000-0000-C000-000000000046}
        ptlb := ComObjQuery(desktop, "{4C96BE40-915C-11CF-99D3-00AA004AE837}", "{000214E2-0000-0000-C000-000000000046}")
        if (!ptlb)
            return false
        psv := 0
        hr := DllCall(NumGet(NumGet(ptlb + 0) + 15 * A_PtrSize), "Ptr", ptlb, "Ptr*", psv)
        if (hr != 0 || !psv) {
            ObjRelease(ptlb)
            return false
        }
        VarSetCapacity(IID_IDispatch, 16, 0)
        NumPut(0x00020400, IID_IDispatch, 0, "Int64")
        NumPut(0x46000000000000C0, IID_IDispatch, 8, "Int64")
        pdisp := 0
        hr2 := DllCall(NumGet(NumGet(psv + 0) + 15 * A_PtrSize), "Ptr", psv, "UInt", 0, "Ptr", &IID_IDispatch, "Ptr*", pdisp)
        ObjRelease(psv)
        ObjRelease(ptlb)
        if (hr2 != 0 || !pdisp)
            return false
        shell := ComObj(9, pdisp, 1).Application
        if (!shell)
            return false
        shell.ShellExecute(file, args, workDir, verb, showCmd)
        return true
    } catch {
        return false
    }
}

Flx_RunAsStandardUser(command, workDir := "", showCmd := 1) {
    cmd := Trim(command)
    if (cmd = "")
        return false

    ; احترام الطلب الصريح للتشغيل كمسؤول (*RunAs)
    if (RegExMatch(cmd, "i)^\*RunAs\s+")) {
        Run, %cmd%, %workDir%, UseErrorLevel
        return (ErrorLevel != "ERROR")
    }

    target := ""
    args := ""

    ; 1. مسار محاط بعلامتي اقتباس: "C:\...\App.exe" arg1 arg2
    if (SubStr(cmd, 1, 1) = """") {
        qEnd := InStr(cmd, """", false, 2)
        if (qEnd > 2) {
            target := SubStr(cmd, 2, qEnd - 2)
            args := Trim(SubStr(cmd, qEnd + 1))
        }
    }

    ; 2. مسار ملف أو مجلد كامل موجود على القرص (حتى لو احتوى على مسافات بدون اقتباس)
    if (target = "") {
        unq := Trim(cmd, " `t""")
        if (FileExist(unq)) {
            target := unq
            args := ""
        }
    }

    ; 3. بروتوكولات وروابط (https://, tg://, shell:, ms-settings:, mailto:, ftp://)
    if (target = "" && RegExMatch(cmd, "i)^((?:https?|ftp|tg|mailto|ms-settings|shell):[^\s]*)(?:\s+(.*))?$", mProto)) {
        target := mProto1
        args := Trim(mProto2)
    }

    ; 4. ملف تنفيذي أو اختصار بامتداد معروف متبوع بوسائط (مثل explorer.exe shell:appsFolder\...)
    if (target = "" && RegExMatch(cmd, "i)^(.+?\.(?:exe|bat|cmd|lnk|msc|com|msi|vbs|ps1|url))(?:\s+(.*))?$", mBin)) {
        target := Trim(mBin1, " `t""")
        args := Trim(mBin2)
    }

    ; 5. fallback: فصل عند أول مسافة (أوامر مثل notepad, calc, control)
    if (target = "") {
        sp := InStr(cmd, " ")
        if (sp > 0) {
            target := SubStr(cmd, 1, sp - 1)
            args := Trim(SubStr(cmd, sp + 1))
        } else {
            target := cmd
            args := ""
        }
    }

    ; تحديد مجلد العمل الافتراضي ليكون مجلد التطبيق نفسه (وليس مجلد FlxAHK)
    effDir := workDir
    if (effDir = "" && target != "") {
        attr := FileExist(target)
        if (attr != "" && !InStr(attr, "D")) {
            SplitPath, target, , targetDir
            if (targetDir != "")
                effDir := targetDir
        }
    }

    ; التنفيذ الآمن عبر Explorer COM (يضمن Elevated=0 و UIAccess=0 و Integrity=0x2000)
    if (Flx_ShellExecuteDeElevated(target, args, effDir, "", showCmd))
        return true

    ; fallback آمن في حال لم يكن Explorer متاحاً
    Run, %cmd%, %effDir%, UseErrorLevel
    return (ErrorLevel != "ERROR")
}
