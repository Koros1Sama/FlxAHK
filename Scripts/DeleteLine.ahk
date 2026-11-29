#NoEnv
#SingleInstance Force
SendMode Input
#Include %A_ScriptDir%\FlxUtils.ahk

Flx_ReleaseModifiers()
Send, {End}+{Home}{Del}{Del}
ExitApp
