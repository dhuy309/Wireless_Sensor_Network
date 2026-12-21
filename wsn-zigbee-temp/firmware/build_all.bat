@echo off
REM Wrapper bypasses Windows PowerShell Restricted ExecutionPolicy
REM Usage:
REM   build_all.bat                  (builds gateway + relay1 + leaf3)
REM   build_all.bat relay1           (builds Node 1 Relay)
REM   build_all.bat leaf3 flash COM5 (flashes Node 3 Leaf to COM5)

set TARGET=%1
if "%TARGET%"=="" set TARGET=all

set ACTION=%2
if "%ACTION%"=="" set ACTION=build

set PORT=%3

if "%PORT%"=="" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_all.ps1" -Target %TARGET% -Action %ACTION%
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_all.ps1" -Target %TARGET% -Action %ACTION% -Port %PORT%
)
