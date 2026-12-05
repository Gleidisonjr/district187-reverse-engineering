@echo off
setlocal
title District 187 - Clean Restart

echo [1/4] Matando TheRaw.exe + TheRawServer.exe + mock server antigo...
taskkill /F /IM TheRaw.exe   >nul 2>&1
taskkill /F /IM TheRawServer.exe >nul 2>&1

:: Kill python processes running the mock server (by command line)
for /f "tokens=2 delims=," %%a in ('wmic process where "name='python.exe' and CommandLine like '%%d187-mock-server%%'" get ProcessId /format:csv 2^>nul ^| findstr /r "[0-9]"') do (
    echo    -> matando mock server PID %%a
    taskkill /F /PID %%a >nul 2>&1
)

echo [2/4] Aguardando portas 12000/27888 liberarem...
timeout /t 3 /nobreak >nul

echo [3/4] Verificando portas...
netstat -ano | findstr ":12000 :27888" >nul
if %errorlevel% equ 0 (
    echo    [!] ainda tem algo nas portas:
    netstat -ano | findstr ":12000 :27888"
) else (
    echo    [+] portas limpas
)

echo [4/4] Subindo stack via launch_game.bat...
call "%~dp0launch_game.bat"

endlocal
