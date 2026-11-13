#Requires AutoHotkey v2.0
#NoTrayIcon
hProc := DllCall("GetCurrentProcess", "ptr")
hTok := 0
DllCall("Advapi32\OpenProcessToken", "ptr", hProc, "uint", 0x02000000, "ptr*", &hTok)
hDup := 0
DllCall("Advapi32\DuplicateTokenEx", "ptr", hTok, "uint", 0x02000000, "ptr", 0, "int", 2, "int", 1, "ptr*", &hDup)
si := Buffer(104, 0)
NumPut("uint", 104, si, 0)
pi := Buffer(24, 0)
cmd := Buffer(2048, 0)
StrPut('"C:\Users\KorosSama\Documents\GitHub\FlxAHK\Scripts\DynamicCursor\DynamicCursor.exe" --uia-spawned', cmd, "UTF-16")
ok := DllCall("Advapi32\CreateProcessAsUserW", "ptr", hDup, "ptr", 0, "ptr", cmd, "ptr", 0, "ptr", 0, "int", 0, "uint", 0, "ptr", 0, "wstr", "C:\Users\KorosSama\Documents\GitHub\FlxAHK\Scripts\DynamicCursor", "ptr", si, "ptr", pi)
if (ok) {
    DllCall("CloseHandle", "ptr", NumGet(pi, 0, "ptr"))
    DllCall("CloseHandle", "ptr", NumGet(pi, 8, "ptr"))
}
DllCall("CloseHandle", "ptr", hDup)
DllCall("CloseHandle", "ptr", hTok)
ExitApp
