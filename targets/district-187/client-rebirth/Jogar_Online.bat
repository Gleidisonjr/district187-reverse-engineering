@echo off
setlocal
title District 187 - S2 Rebirth Online

set __COMPAT_LAYER=RunAsInvoker
set "DIR=%~dp0"

echo =====================================================================
echo   District 187: Sin Streets - S2 Rebirth Online
echo   Servidor: 179.61.147.154:12000
echo   Registro: https://s2rebirth.com/kayit
echo =====================================================================
echo.

:: Regras de firewall (roda silenciosamente, precisa de admin uma vez)
netsh advfirewall firewall show rule name="D187 Online" >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] Configurando firewall...
    netsh advfirewall firewall add rule name="D187 Online" program="%DIR%TheRaw.exe" dir=in action=allow >nul 2>&1
    netsh advfirewall firewall add rule name="D187 Online Out" program="%DIR%TheRaw.exe" dir=out action=allow >nul 2>&1
)

:: Extrai audio FMOD se necessario
if not exist "%DIR%Game\FMOD\Data\TotalSound.fev" (
    echo [*] Extraindo audio...
    python "%DIR%..\..\..\..\scripts\extract_fmod_runtime.py" >nul 2>&1
)

:: Lanca o jogo apontando para o servidor oficial
taskkill /f /im TheRaw.exe >nul 2>&1
cd /d "%DIR%"

echo [*] Abrindo jogo...
start "" "TheRaw.exe" ^
    -arch game ^
    -archcfg Default.archcfg ^
    -windowtitle "District 187: Sin Streets" ^
    +gs_ip 179.61.147.154 ^
    +gs_port 12000 ^
    +windowed 1 ^
    +ScreenWidth 1920 ^
    +ScreenHeight 1080 ^
    +FlashDevMode 1

echo [+] Jogo iniciado! Faca login com sua conta do s2rebirth.com
echo.
pause
