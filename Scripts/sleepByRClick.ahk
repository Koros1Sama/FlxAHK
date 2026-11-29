#SingleInstance Force
#Persistent

ToolTip, [كليك يمين: سكون (Sleep)] | [سهم يسار: إسبات (Hibernate)]
SetTimer, CheckTime, 15000
return

CheckTime:
ToolTip
ExitApp
return

RButton::
ToolTip
MsgBox, 4, تأكيد السكون, إدخال الجهاز في وضع السكون (Sleep)؟`n`nاضغط Yes للمتابعة أو No للإلغاء.
IfMsgBox, Yes
    DllCall("PowrProf\SetSuspendState", "int", 0, "int", 0, "int", 0)
ExitApp

Left::
ToolTip
MsgBox, 4, تأكيد الإسبات, إسبات الجهاز (Hibernate)؟`n`nاضغط Yes للمتابعة أو No للإلغاء.
IfMsgBox, Yes
    DllCall("PowrProf\SetSuspendState", "int", 1, "int", 0, "int", 0)
ExitApp
