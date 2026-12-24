@echo off
whoami /groups | findstr /i "S-1-16 S-1-5-32-544" > C:\Users\Lenovo\office-agent\_stock_out\elev_out.txt 2>&1
echo done >> C:\Users\Lenovo\office-agent\_stock_out\elev_out.txt
