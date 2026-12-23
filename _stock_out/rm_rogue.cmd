@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\Lenovo\office-agent\_stock_out\rm_rogue.ps1"
echo rm_exit=%errorlevel% >> "C:\Users\Lenovo\office-agent\_stock_out\clean_rogue.log"