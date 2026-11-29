#SingleInstance Off
SetWorkingDir %A_ScriptDir%

; مسار VLC
VLCPath := "C:\Program Files (x86)\VideoLAN\VLC\vlc.exe"
if !FileExist(VLCPath)
    VLCPath := "C:\Program Files\VideoLAN\VLC\vlc.exe"
if !FileExist(VLCPath) {
    MsgBox, 48, خطأ, لم يتم العثور على مشغل VLC!
    ExitApp
}
HistoryFile := A_ScriptDir "\VlcHistory.ini"
PlaylistFile := ""
OnExit, Cleanup

; أولاً: إذا مُرِّر مجلد عبر الوسيطة (من واجهة متابعة الأنمي) نستخدمه مباشرة
TargetPath := ""
if (A_Args.Length() >= 1 && FileExist(A_Args[1])) {
    FileGetAttrib, _passedAttr, % A_Args[1]
    if InStr(_passedAttr, "D")
        TargetPath := A_Args[1]
}

; وإلا: الحصول على المسار (ملف أو مجلد) من الحافظة أو مستكشف الملفات
if (TargetPath = "") {
    TargetPath := GetPathFromClipboard()
    if (TargetPath = "" || !FileExist(TargetPath)) {
        TargetPath := GetActiveExplorerPath()
    }
}
; التحقق إذا كان المسار هو سطح المكتب نفسه أو لم يتم تحديد شيء
TargetPath := RTrim(TargetPath, "\")
if (TargetPath = "" || TargetPath = RTrim(A_Desktop, "\") || TargetPath = RTrim(A_DesktopCommon, "\")) {
    IniRead, LastActiveFolder, %HistoryFile%, Global, LastActiveFolder, %A_Space%
    
    if (LastActiveFolder != "" && FileExist(LastActiveFolder)) {
        ; نعتمد دائماً على النسخة الخاصة بنا، فلا دخل لأي نافذة VLC أخرى
        TargetPath := LastActiveFolder
    } else {
        MsgBox, لم يتم العثور على سجل لأنمي سابق لفتحه من سطح المكتب!
        ExitApp
    }
}

FolderPath := TargetPath
; تحديث آخر مجلد نشط بشكل عام
IniWrite, %FolderPath%, %HistoryFile%, Global, LastActiveFolder

; قراءة آخر ملف تم تشغيله (إن وجد) من الذاكرة
IniRead, LastPlayed, %HistoryFile%, Folders, %FolderPath%, %A_Space%

; إذا مُرِّر اسم ملف معين كبداية تشغيل (من واجهة متابعة الأنمي) نستخدمه مباشرة
PassedStartFile := (A_Args.Length() >= 2 && A_Args[2] != "") ? A_Args[2] : ""
if (PassedStartFile != "") {
    LastPlayed := PassedStartFile
}

; جلب كل ملفات الفيديو في المجلد
FileList := ""
VideoExts := "mp4,mkv,avi,rmvb,flv,webm,wmv,mov"
Loop, Files, %FolderPath%\*.*, F
{
    if A_LoopFileExt in %VideoExts%
    {
        FileList .= A_LoopFileName "`n"
    }
}

; إذا لم توجد ملفات فيديو، نبحث في مجلد فرعي وحيد أو بشكل متفرع في مجلدات المواسم المتعددة
if (FileList = "") {
    SubFolderCount := 0
    SingleSubFolder := ""
    Loop, Files, %FolderPath%\*.*, D
    {
        SubFolderCount++
        SingleSubFolder := A_LoopFilePath
    }
    
    if (SubFolderCount == 1) {
        FolderPath := SingleSubFolder
        IniWrite, %FolderPath%, %HistoryFile%, Global, LastActiveFolder
        if (PassedStartFile = "")
            IniRead, LastPlayed, %HistoryFile%, Folders, %FolderPath%, %A_Space%
        
        Loop, Files, %FolderPath%\*.*, F
        {
            if A_LoopFileExt in %VideoExts%
            {
                FileList .= A_LoopFileName "`n"
            }
        }
    } else if (SubFolderCount > 1) {
        Loop, Files, %FolderPath%\*.*, FR
        {
            if A_LoopFileExt in %VideoExts%
            {
                relPath := SubStr(A_LoopFileFullPath, StrLen(FolderPath) + 2)
                FileList .= relPath "`n"
            }
        }
    }
}

if (FileList = "") {
    MsgBox, لا توجد ملفات فيديو مدعومة في هذا المجلد.
    ExitApp
}
FileList := Trim(FileList, "`n")

; الترتيب المنطقي للويندوز
Sort, FileList, F LogicalCmp

VideoFiles := []
Loop, Parse, FileList, `n
{
    if (A_LoopField != "")
        VideoFiles.Push(A_LoopField)
}

FileCount := VideoFiles.Count()

; إنشاء مصفوفة ثانية مرتبة حسب طول الاسم (من الأطول للأقصر) لتفادي تداخل الأسماء
VideoFilesByLength := []
for k, v in VideoFiles
    VideoFilesByLength.Push(v)

MaxIndex := VideoFilesByLength.Count()
Loop % MaxIndex {
    i := A_Index
    Loop % MaxIndex - i {
        j := A_Index
        if (StrLen(VideoFilesByLength[j]) < StrLen(VideoFilesByLength[j+1])) {
            temp := VideoFilesByLength[j]
            VideoFilesByLength[j] := VideoFilesByLength[j+1]
            VideoFilesByLength[j+1] := temp
        }
    }
}

; البحث عن رقم (Index) آخر حلقة
StartIndex := 1
for index, file in VideoFiles {
    SplitPath, file, _baseName
    if (file = LastPlayed || _baseName = LastPlayed) {
        StartIndex := index
        break
    }
}

; بناء ترتيب التشغيل ابتداءً من نقطة التوقف ثم الالتفاف للبداية
OrderedFiles := []
Loop % FileCount - StartIndex + 1
    OrderedFiles.Push(VideoFiles[StartIndex + A_Index - 1])
Loop % StartIndex - 1
    OrderedFiles.Push(VideoFiles[A_Index])

; بناء سطر الأوامر بأسماء نسبية (من داخل مجلد الحلقات) لتقليل طوله
CommandLineArgs := ""
for i, f in OrderedFiles
    CommandLineArgs .= """" f """ "

; الحماية من حد طول سطر الأوامر في ويندوز (~32767 حرفاً): عند تجاوزه نحول إلى ملف قائمة مؤقت بنفس الترتيب
RunArgs := CommandLineArgs
if (StrLen(CommandLineArgs) > 30000) {
    PlaylistFile := A_Temp "\FlxVlcPlaylist_" A_ScriptPID ".m3u"
    m3uContent := "#EXTM3U`n"
    for i, f in OrderedFiles
        m3uContent .= FolderPath "\" f "`n"
    FileDelete, %PlaylistFile%
    FileAppend, %m3uContent%, %PlaylistFile%, UTF-8
    RunArgs := """" PlaylistFile """"
}

; تشغيل VLC: --no-one-instance يفتح نسخة مستقلة تماماً لهذا السكربت حتى لا تتداخل مع أي VLC آخر
; و$u لإجبار عرض اسم الملف الصافي في العنوان (تُستعمل لمطابقة السجل)
Run, "%VLCPath%" --no-one-instance --input-title-format="$u" %RunArgs%, %FolderPath%, , VLCPid

if (VLCPid = "") {
    ExitApp
}

; الانتظار حتى تظهر نافذة النسخة التي شغّلناها نحن فقط (عبر الـ PID)
WinWait, ahk_pid %VLCPid%, , 15
if (ErrorLevel) {
    ExitApp
}

; حلقة مراقبة خفيفة: نراقب نسختنا فقط عبر الـ PID، ونتوقف فوراً عند إغلاقها
; ولا نشغل مطابقة أسماء الملفات إلا عند تغيّر عنوان النافذة (لتوفير المعالج والطاقة)
LastTitle := ""
Loop {
    ; التوقف فوراً عند إغلاق نسختنا دون أي انتظار زائد
    if !WinExist("ahk_pid " VLCPid) {
        break
    }
    
    WinGetTitle, this_title, ahk_pid %VLCPid%
    
    ; تجاهل عناوين VLC العامة أو الفارغة
    if (this_title = "" || this_title = "VLC media player" || this_title = "مشغّل الوسائط VLC" || InStr(this_title, "Direct3D")) {
        Sleep, 3000
        continue
    }
    
    ; إن لم يتغيّر العنوان فلا داعي لأي معالجة إضافية
    if (this_title = LastTitle) {
        Sleep, 3000
        continue
    }
    LastTitle := this_title
    
    this_title := StrReplace(this_title, "%20", " ") ; تحويل المسافات المشفرة إلى مسافات عادية
    
    for index, file in VideoFilesByLength {
        SplitPath, file, _baseMatch
        if InStr(this_title, _baseMatch) {
            IniWrite, %_baseMatch%, %HistoryFile%, Folders, %FolderPath%
            
            ; تنظيف السجل إذا تجاوز 50 مجلد (حذف أقدم مدخل من أعلى القائمة)
            IniRead, AllFolders, %HistoryFile%, Folders
            StrReplace(AllFolders, "`n", "`n", FolderCount)
            if (FolderCount >= 50) {
                Loop, Parse, AllFolders, `n
                {
                    if (A_Index == 1) {
                        StringSplit, KeyPair, A_LoopField, =
                        IniDelete, %HistoryFile%, Folders, %KeyPair1%
                        break
                    }
                }
            }
            
            break
        }
    }
    
    Sleep, 3000
}
ExitApp

Cleanup:
    if (PlaylistFile != "" && FileExist(PlaylistFile))
        FileDelete, %PlaylistFile%
return

#Include %A_ScriptDir%\FlxUtils.ahk

LogicalCmp(a, b, offset) {
    return DllCall("shlwapi.dll\StrCmpLogicalW", "WStr", a, "WStr", b, "Int")
}

GetPathFromClipboard() {
    ; دعم سطح المكتب ومستكشف الملفات
    if (WinActive("ahk_class CabinetWClass") || WinActive("ahk_class ExplorerWClass") || WinActive("ahk_class Progman") || WinActive("ahk_class WorkerW")) {
        ClipboardOld := ClipboardAll
        Clipboard := ""
        Flx_ReleaseModifiers()
        Sleep, 20
        Send {Ctrl down}
        Sleep 50
        Send {c down}
        Sleep 50
        Send {c up}
        Send {Ctrl up}
        ClipWait, 1
        copyErr := ErrorLevel
        rawClip := Clipboard
        Clipboard := ClipboardOld
        ClipboardOld := ""
        if (!copyErr && rawClip != "") {
            SelectedPath := ""
            Loop, Parse, rawClip, `n, `r
            {
                cand := Trim(A_LoopField)
                if (cand != "") {
                    SelectedPath := cand
                    break ; نأخذ أول مسار غير فارغ حتى عند تحديد عدة عناصر
                }
            }
            if (SelectedPath != "" && FileExist(SelectedPath)) {
                FileGetAttrib, attrib, %SelectedPath%
                if InStr(attrib, "D")
                    return SelectedPath
            }
        }
    }
    return ""
}

GetActiveExplorerPath() {
    WinGet, activeWin, ID, A
    try {
        for window in ComObjCreate("Shell.Application").Windows {
            if (window.HWND = activeWin) {
                return window.Document.Folder.Self.Path
            }
        }
    }
    return ""
}
