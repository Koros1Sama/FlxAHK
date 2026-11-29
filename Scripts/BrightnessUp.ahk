try {
    brightness := GetBrightness()
    if (brightness = "")
        throw Exception("WMI brightness unavailable")
    newBrightness := brightness + 10
    if (newBrightness > 100)
        newBrightness := 100
    if (!SetBrightness(newBrightness))
        throw Exception("WMI set brightness failed")
    ToolTip, تم رفع السطوع إلى %newBrightness%`%
} catch {
    ToolTip, لا يمكن التحكم بالسطوع عبر WMI لهذه الشاشة
}
Sleep, 1000
ToolTip
ExitApp

GetBrightness() {
    try {
        objWMIService := ComObjGet("winmgmts:\\.\root\WMI")
        colItems := objWMIService.ExecQuery("Select * from WmiMonitorBrightness")
        for item in colItems
            return item.CurrentBrightness
    }
    return ""
}

SetBrightness(val) {
    try {
        objWMIService := ComObjGet("winmgmts:\\.\root\WMI")
        colItems := objWMIService.ExecQuery("Select * from WmiMonitorBrightnessMethods")
        for item in colItems {
            item.WmiSetBrightness(1, val)
            return true
        }
    }
    return false
}