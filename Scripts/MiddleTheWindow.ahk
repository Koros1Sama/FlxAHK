; التحقق من النافذة النشطة وتجاهل سطح المكتب وشريط المهام والنوافذ المكبرة/المصغرة
WinGet, activeID, ID, A
if (!activeID)
    ExitApp

WinGetClass, winClass, ahk_id %activeID%
if (winClass = "Progman" || winClass = "WorkerW"
    || winClass = "Shell_TrayWnd" || winClass = "Shell_SecondaryTrayWnd"
    || winClass = "Windows.UI.Core.CoreWindow")
    ExitApp

WinGet, winState, MinMax, ahk_id %activeID%
if (winState != 0)
    ExitApp

; جلب أبعاد النافذة النشطة حالياً وموقعها
WinGetPos, wX, wY, wW, wH, ahk_id %activeID%
if (wW <= 0 || wH <= 0)
    ExitApp

; حساب نقطة مركز النافذة لمعرفة في أي شاشة تقع (مهم لأصحاب الشاشات المتعددة)
winCenterX := wX + (wW // 2)
winCenterY := wY + (wH // 2)

SysGet, monitorCount, MonitorCount
targetMonitor := 1

; البحث عن الشاشة التي تحتوي على النافذة
Loop, %monitorCount% {
    SysGet, mon, Monitor, %A_Index%
    if (winCenterX >= monLeft && winCenterX <= monRight && winCenterY >= monTop && winCenterY <= monBottom) {
        targetMonitor := A_Index
        break
    }
}

; جلب مساحة العمل للشاشة المستهدفة (المساحة الصافية بدون شريط المهام)
SysGet, workArea, MonitorWorkArea, %targetMonitor%

; حساب إحداثيات المنتصف الدقيقة داخل تلك الشاشة
newX := workAreaLeft + ((workAreaRight - workAreaLeft) // 2) - (wW // 2)
newY := workAreaTop + ((workAreaBottom - workAreaTop) // 2) - (wH // 2)

; تحريك النافذة
WinMove, ahk_id %activeID%,, newX, newY
ExitApp