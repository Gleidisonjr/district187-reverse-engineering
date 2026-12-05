@echo off
setlocal
title CPM Strike - Launcher (Offline and Dedicated)

echo =====================================================================
echo   CPM Strike - Ultra HD ^& High-FPS Edition
echo   Engine: LithTech Jupiter EX (Direct3D 9)
echo   Visuals: HD Textures Mounted (HD1-HD6) + Ultra Settings
echo   Performance: MaxFPS 0 (Uncapped / 144Hz+) + VSync Off
echo   Language: English Interface ^& Audio
echo   Network: 127.0.0.1:12000 (Local Dedicated Hermit Server)
echo =====================================================================
echo.

:: 1. Compatibility Layer
set __COMPAT_LAYER=RunAsInvoker
set "CLIENT_DIR=%~dp0targets\district-187\client-rebirth"

:: 1.5 Firewall: garantir que UDP 27888 e os executaveis do jogo nao sejam bloqueados
netsh advfirewall firewall show rule name="D187 UDP 27888 In" >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] Adicionando regras de firewall para D187...
    netsh advfirewall firewall add rule name="D187 UDP 27888 In"  protocol=UDP dir=in  localport=27888 action=allow >nul 2>&1
    netsh advfirewall firewall add rule name="D187 UDP 27888 Out" protocol=UDP dir=out remoteport=27888 action=allow >nul 2>&1
    netsh advfirewall firewall add rule name="D187 TheRaw"       program="%CLIENT_DIR%\TheRaw.exe"       dir=in action=allow >nul 2>&1
    netsh advfirewall firewall add rule name="D187 TheRawServer" program="%CLIENT_DIR%\TheRawServer.exe" dir=in action=allow >nul 2>&1
    echo [+] Regras de firewall adicionadas.
) else (
    echo [+] Regras de firewall D187 ja existem.
)

:: 2. Check / Start Local Hermit Server (TCP 12000)
echo [*] Verificando Servidor Hermit local na porta 12000...
netstat -ano | findstr ":12000" | findstr "LISTENING" >nul
if %errorlevel% equ 0 goto HERMIT_ALREADY_UP
    echo [*] Subindo Servidor Hermit em segundo plano...
    :: --sentinel-map-id 20032: workaround para bug no serializador CQ_CreateRoom
    :: (VA 0x10131F70 em GameClient.dll nao propaga selecao do dropdown da UI).
    :: Quando o cliente envia 20032 (default UI DeadWood1 alias), o servidor
    :: mantem o mapa do launcher. CQ_ChangeMapInfo dentro da sala continua funcional.
    start "D187 Hermit Server" /min python -u "%~dp0scripts\d187-mock-server.py" --sentinel-map-id 20032
:HERMIT_ALREADY_UP

:: Poll ate a porta 12000 estar LISTENING (max 15 tentativas, 1s cada)
set /a _tries=0
:WAIT_HERMIT
    netstat -ano | findstr ":12000" | findstr "LISTENING" >nul
    if %errorlevel% equ 0 goto HERMIT_OK
    set /a _tries+=1
    if %_tries% geq 15 goto HERMIT_TIMEOUT
    timeout /t 1 /nobreak >nul
    goto WAIT_HERMIT
:HERMIT_TIMEOUT
    echo [!] AVISO: Hermit Server nao respondeu em 15s - verifique a janela "D187 Hermit Server".
    goto HERMIT_DONE
:HERMIT_OK
    if %_tries% gtr 0 echo [+] Servidor Hermit ativo na porta 12000 ^(aguardou %_tries%s^).
    if %_tries% equ 0 echo [+] Servidor Hermit ja estava ativo na porta 12000.
:HERMIT_DONE

:: 2.2 Start ApexGuard stub (shared memory emulator)
::      GameClient.dll tem secoes .s2fk / .s2mk / .s2fp com hooks inline
::      que esperam Local\ApexRing_* shared memory inicializada pelo
::      ApexGuard.dll (renomeado .disabled). Sem o stub, os hooks hit
::      dangling pointers e TheRaw.exe crasha silenciosamente pos-login
::      (sem WER dump, sem conexao TCP ao Hermit). Ref: notes/d187-apexguard-s2-320-dx-proxy.md
tasklist /FI "IMAGENAME eq python.exe" /FO CSV /NH 2>nul | findstr /I "apexguard" >nul
if %errorlevel% neq 0 (
    tasklist /FI "IMAGENAME eq python3.13.exe" /FO CSV /NH 2>nul | findstr /I "apexguard" >nul
)
if %errorlevel% equ 0 goto APEXGUARD_ALREADY_UP
    echo [*] Subindo ApexGuard stub ^(shared memory Local\ApexRing_*^)...
    if not exist "%~dp0sessions" mkdir "%~dp0sessions"
    start "D187 ApexGuard Stub" /min python -u "%~dp0scripts\apexguard_stub.py"
    timeout /t 1 /nobreak >nul
:APEXGUARD_ALREADY_UP

:: 2.5 Check / Start Native LithTech Dedicated Server Host (UDP 27888)
set "SERVER_HOST_EXE=%CLIENT_DIR%\TheRawServer.exe"
tasklist /FI "IMAGENAME eq TheRawServer.exe" /NH | findstr /I "TheRawServer.exe" >nul
if %errorlevel% equ 0 goto RAW_SERVER_ALREADY_UP
    if exist "%SERVER_HOST_EXE%" (
        echo [*] Subindo TheRawServer.exe ^(UDP 27888, Worlds\Arrival.World00p^)...
        if not exist "%~dp0sessions" mkdir "%~dp0sessions"
        :: stdout vai pra sessions\theraw_play.log para que o watcher detecte 'packet ID 11'
        start "D187 LithTech Dedicated Server" /D "%CLIENT_DIR%" /min cmd /c ""%SERVER_HOST_EXE%" --world Worlds\Arrival.World00p --port 27888 > "%~dp0sessions\theraw_play.log" 2>&1"
        timeout /t 3 /nobreak >nul
    )
:RAW_SERVER_ALREADY_UP

:: 3. Ensure FMOD Runtime SoundBanks & Tables are extracted on disk
set "NEED_FMOD=0"
if not exist "%CLIENT_DIR%\Game\FMOD\Data\TotalSound.fev" set "NEED_FMOD=1"
if not exist "%CLIENT_DIR%\Game\FMOD\Data\MainWeapon.fsb" set "NEED_FMOD=1"
if not exist "%CLIENT_DIR%\Game\FMOD\Table\MainWeapon.csv" set "NEED_FMOD=1"
if "%NEED_FMOD%"=="1" (
    echo [*] Extraindo bancos de audio FMOD...
    python "%~dp0scripts\extract_fmod_runtime.py"
)

:: 3.5 Profile sanity check + auto-backup: profile corrompida causa 0xC0000005
::      ACCESS VIOLATION pos-login (TheRaw.exe conecta Hermit, fecha socket,
::      crasha sem dialog). Sintoma: autotest reporta "FAIL: TheRaw.exe exited
::      early (code=3221225477)".
::      Strategy:
::        1. Se Profile000.gdb corrompida (tamanho fora de 1KB..100KB) → renomear
::           e, se existir Profile000.gdb.safe, restaurar dela
::        2. Se Profile000.gdb saudavel → backup como Profile000.gdb.safe para
::           recuperacao em futuros crashes
set "PROFILE_FILE=%CLIENT_DIR%\Profiles\Profile000.gdb"
set "PROFILE_SAFE=%CLIENT_DIR%\Profiles\Profile000.gdb.safe"
if exist "%PROFILE_FILE%" (
    :: Profile valida tipicamente tem ~11KB (11644B).
    for %%I in ("%PROFILE_FILE%") do set "PROF_SIZE=%%~zI"
    setlocal enabledelayedexpansion
    if !PROF_SIZE! LSS 1024 (
        echo [!] Profile000.gdb muito pequena ^(!PROF_SIZE! bytes^) - suspeita de corrupcao
        move /Y "%PROFILE_FILE%" "%PROFILE_FILE%.corrupt_%RANDOM%" >nul 2>&1
        if exist "%PROFILE_SAFE%" (
            echo [+] Restaurando Profile000.gdb do backup Profile000.gdb.safe
            copy /Y "%PROFILE_SAFE%" "%PROFILE_FILE%" >nul 2>&1
        )
    ) else if !PROF_SIZE! GTR 102400 (
        echo [!] Profile000.gdb muito grande ^(!PROF_SIZE! bytes^) - suspeita de corrupcao
        move /Y "%PROFILE_FILE%" "%PROFILE_FILE%.corrupt_%RANDOM%" >nul 2>&1
        if exist "%PROFILE_SAFE%" (
            echo [+] Restaurando Profile000.gdb do backup Profile000.gdb.safe
            copy /Y "%PROFILE_SAFE%" "%PROFILE_FILE%" >nul 2>&1
        )
    ) else (
        :: Profile saudavel — faz backup caso algum crash futuro corrompa
        copy /Y "%PROFILE_FILE%" "%PROFILE_SAFE%" >nul 2>&1
    )
    endlocal
)

:: 3.7 GameClient.dll URL corruption auto-fix.
::      Regressao 2026-12-04: patch defeituoso de alguma Fase 18+ zerou 2 bytes
::      em .rdata, corrompendo URLs "https://s2rebirth.com/..." (byte 'h' -> \0).
::      Sintoma: cliente trava apos click TAMAM, UI nunca transiciona do login.
::      Script valida md5 do DLL e aplica fix idempotente. Ref:
::      notes/d187-login-regression-fixed-2bytes.md
echo [*] Verificando integridade do GameClient.dll...
python "%~dp0scripts\d187_fix_gameclient_urls.py" >nul 2>&1

:: 3.8 Menu.gfx/swf integrity: mod de Flash SWF de Fase 18+ quebrou o layout
::      da tela de login (botao TAMAM some). Restore idempotente dos backups
::      originais (md5 91e4e018).
echo [*] Verificando integridade do Menu.gfx/swf...
python "%~dp0scripts\d187_restore_menu_gfx.py" >nul 2>&1

:: 4. Launch Client
if not exist "%CLIENT_DIR%\TheRaw.exe" (
    echo [ERRO] TheRaw.exe nao encontrado em: %CLIENT_DIR%
    pause
    exit /b 1
)

taskkill /f /im TheRaw.exe >nul 2>&1

echo [*] Inicializando TheRaw.exe via Frida exception shield...
:: Shield previne crash silencioso pos-login: Process.setExceptionHandler
:: suprime DBG_PRINTEXCEPTION_C que o handler interno do game escalaria para
:: TerminateProcess. Validado 2026-12-03 — TheRaw.exe sobrevive sob shield.
:: Ref: scripts/d187_launch_with_exception_shield.py
start "D187 Game (Exception Shield)" /D "%~dp0" /min python -u "%~dp0scripts\d187_launch_with_exception_shield.py"

:: 5. Auto-fix: force Flash LoadingDialog_Close after F5 to unblock renderer
::    Background watcher polls TheRawServer log for 'packet ID 11' (first in-match
::    UDP update) then invokes Frida to call CDispatch_Flash_LoadingDialog_Close.
::    Without this, the Scaleform loading overlay never dismisses and the 3D
::    world stays hidden behind it even though the engine is fully in-world.
start "D187 Renderer Unlock Watcher" /min python -u "%~dp0scripts\d187_render_unlock_watcher.py"

echo [+] Jogo disparado!
echo [+] Renderer-unlock watcher ativo em segundo plano.
echo =====================================================================
