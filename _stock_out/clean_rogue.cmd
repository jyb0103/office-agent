@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\Lenovo\office-agent\_stock_out\clean_rogue.ps1"
echo exit=%errorlevel% >> "C:\Users\Lenovo\office-agent\_stock_out\clean_rogue.log"