#NoEnv
#SingleInstance Force
SendMode Event
SetBatchLines, -1
SetMouseDelay, 10

if (!WinActive("ahk_exe Antigravity.exe"))
    ExitApp

iniFile := A_ScriptDir "\AntigravityGroupToggle.ini"
iconFile := A_ScriptDir "\assets\agy_filter_icon.png"

CoordMode, Mouse, Screen
CoordMode, Pixel, Screen
CoordMode, ToolTip, Screen

; إعادة معايرة موقع أيقونة الفلتر يدوياً عند تمرير /calibrate
if (A_Args.Length() >= 1 && A_Args[1] = "/calibrate") {
    CalibrateFilterIcon(iniFile)
    ExitApp
}

MouseGetPos, origX, origY

; 1. البحث التلقائي عن أيقونة الفلتر عبر ImageSearch (تعمل مهما تغير ارتفاع القائمة)
filterX := ""
filterY := ""
if FileExist(iconFile) {
    ImageSearch, foundX, foundY, 150, 80, 380, 980, *45 %iconFile%
    if (ErrorLevel = 0) {
        filterX := foundX + 8
        filterY := foundY + 7
    }
}

; في حال عدم تطابق الصورة (مثلاً الماوس واقف فوقها)، نستخدم المعايرة أو القيمة الافتراضية (240, 464)
if (filterX = "" || filterY = "") {
    IniRead, filterX, %iniFile%, Config, FilterX, 240
    IniRead, filterY, %iniFile%, Config, FilterY, 464
}

; 2. نقر أيقونة الفلتر لفتح القائمة
MouseMove, %filterX%, %filterY%, 0
Sleep, 25
Click, %filterX%, %filterY%
Sleep, 160

; 3. تحريك الماوس تدريجياً فوق Group By لضمان التقاط Chromium/React للـ Hover وفتح القائمة الفرعية
groupByX1 := filterX + 45
groupByX2 := filterX + 95
groupByY  := filterY + 36
MouseMove, %groupByX1%, %groupByY%, 0
Sleep, 30
MouseMove, %groupByX2%, %groupByY%, 3
Sleep, 180

; 4. فحص مكان علامة الصح (✓) في القائمة الفرعية لمعرفة الوضع الحالي بدقة
chkX1  := filterX + 480
chkX2  := filterX + 510
projY1 := filterY + 26
projY2 := filterY + 46

PixelSearch, px, py, %chkX1%, %projY1%, %chkX2%, %projY2%, 0xDCDCDC, 105, Fast RGB
if (ErrorLevel = 0) {
    ; علامة الصح موجودة أمام Project حالياً -> التحويل إلى None
    nextMode := "None"
    targetY  := filterY + 162
} else {
    ; علامة الصح ليست أمام Project -> التحويل إلى Project
    nextMode := "Project"
    targetY  := filterY + 36
}

targetX := filterX + 370
MouseMove, %targetX%, %targetY%, 2
Sleep, 25
Click, %targetX%, %targetY%
Sleep, 40

; إرجاع الماوس لمكانه الأصلي
MouseMove, %origX%, %origY%, 0
IniWrite, %nextMode%, %iniFile%, Config, LastMode

ToolTip, % "Group By: " nextMode
Sleep, 850
ToolTip
ExitApp

CalibrateFilterIcon(iniFile) {
    ToolTip, ضع الماوس فوق أيقونة الفلتر بجانب Conversations ثم اضغط كليك يسار (أو Esc للإلغاء)
    Loop {
        if GetKeyState("Esc", "P") {
            ToolTip
            return
        }
        if GetKeyState("LButton", "P") {
            KeyWait, LButton
            MouseGetPos, mx, my
            IniWrite, %mx%, %iniFile%, Config, FilterX
            IniWrite, %my%, %iniFile%, Config, FilterY
            ToolTip, % "تم حفظ موقع الفلتر: (" mx ", " my ")"
            Sleep, 1200
            ToolTip
            return
        }
        Sleep, 25
    }
}