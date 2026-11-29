#Include %A_ScriptDir%\FlxUtils.ahk
if (Flx_IsShellWindow("A"))
    ExitApp

WinSet, Transparent, 255, A
WinSet, Transparent, OFF, A
ExitApp