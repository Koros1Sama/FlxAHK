#NoEnv
#SingleInstance Force
SendMode Input
#Include %A_ScriptDir%\FlxUtils.ahk

Flx_ReleaseModifiers()
Send, ^+{Left}{Del}
ExitApp
