@echo off
chcp 65001 >nul 2>nul
title Office Agent
cd /d "%~dp0"

echo.
echo   Office Agent
echo.

rem ---------------------------------------------------------------------------
rem This file is ASCII-only on purpose. cmd.exe parses UTF-8 batch files by byte
rem and splits Chinese lines in the middle (a repro: the first Chinese `echo`
rem prints fine, the second dies with "not recognized as an internal or external
rem command"). All Chinese text therefore comes from Python; the one case where
rem Python is not available yet prints through an encoded PowerShell command.
rem
rem To change that message: write the PowerShell script as UTF-16LE, base64 it,
rem and replace the blob in the ENCODED_COMMAND line below.
rem ---------------------------------------------------------------------------

set "LAUNCH_PY="
where py >nul 2>nul && set "LAUNCH_PY=py -3"
if defined LAUNCH_PY goto have_python
where python >nul 2>nul && set "LAUNCH_PY=python"
:have_python
if defined LAUNCH_PY goto run

powershell -NoProfile -ExecutionPolicy Bypass -EncodedCommand CgAkAGgAbwBzAHQALgBVAEkALgBSAGEAdwBVAEkALgBXAGkAbgBkAG8AdwBUAGkAdABsAGUAIAA9ACAAJwBPAGYAZgBpAGMAZQAgAEEAZwBlAG4AdAAnAAoAVwByAGkAdABlAC0ASABvAHMAdAAgACIAIgAKAFcAcgBpAHQAZQAtAEgAbwBzAHQAIAAiACAAIADZj/BTNXURgdiPoWzFiCAAUAB5AHQAaABvAG4ADP8Leo9e0Y0NTneNZWcCMCIAIAAtAEYAbwByAGUAZwByAG8AdQBuAGQAQwBvAGwAbwByACAAWQBlAGwAbABvAHcACgBXAHIAaQB0AGUALQBIAG8AcwB0ACAAIgAiAAoAVwByAGkAdABlAC0ASABvAHMAdAAgACIAIAAgAA5gSE6eUhr/IgAKAFcAcgBpAHQAZQAtAEgAbwBzAHQAIAAiACAAIAAgACAAMQAuACAA2Y8ATmVrGk9TYgBfIABQAHkAdABoAG8AbgAgAJhbUX8LTn2PdZgiAAoAVwByAGkAdABlAC0ASABvAHMAdAAgACIAIAAgACAAIAAyAC4AIAALTn2Pdl6JW8WIAGewZUhyGv8sewBOT1wATppbgYn+UgmQIABBAGQAZAAgAHAAeQB0AGgAbwBuAC4AZQB4AGUAIAB0AG8AIABQAEEAVABIACIACgBXAHIAaQB0AGUALQBIAG8AcwB0ACAAIgAgACAAIAAgADMALgAgAMWIjFuNUcxT+1EATiFrDDAvVKhSIABPAGYAZgBpAGMAZQAgAEEAZwBlAG4AdAANMCIACgBXAHIAaQB0AGUALQBIAG8AcwB0ACAAIgAiAAoAUgBlAGEAZAAtAEgAbwBzAHQAIAAiACAAIAAJY95WZo9TYgBfC059j3WYIgAKAFMAdABhAHIAdAAtAFAAcgBvAGMAZQBzAHMAIAAiAGgAdAB0AHAAcwA6AC8ALwB3AHcAdwAuAHAAeQB0AGgAbwBuAC4AbwByAGcALwBkAG8AdwBuAGwAbwBhAGQAcwAvACIACgA=
pause
exit /b 1

:run
%LAUNCH_PY% "scripts\launch.py" %*
if errorlevel 1 pause
exit /b %ERRORLEVEL%
