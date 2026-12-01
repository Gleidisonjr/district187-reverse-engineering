@echo off
REM ============================================================================
REM  District 187 - Live Capture Pipeline (Anti-Cheat Safe)
REM  Captura passiva via pktmon (kernel driver) - invisivel ao ApexGuard.
REM  Alvo: 179.61.147.154:13000 (TCP, cifra Hermit)
REM ============================================================================

setlocal EnableDelayedExpansion
chcp 65001 >nul 2>&1
title D187 Live Capture

REM ---- 1) Check admin ----
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo [ERRO] Este script precisa rodar como ADMINISTRADOR.
    echo        Clique com o botao DIREITO neste .bat e escolha
    echo        "Executar como administrador".
    echo.
    echo Pressione qualquer tecla para fechar...
    pause >nul
    exit /b 1
)

REM ---- 2) Diretorios e timestamp ----
set "PROJECT_ROOT=%~dp0.."
pushd "%PROJECT_ROOT%" >nul
set "CAPTURE_DIR=%PROJECT_ROOT%\targets\district-187\live_capture"
if not exist "%CAPTURE_DIR%" mkdir "%CAPTURE_DIR%"

for /f "tokens=2 delims==" %%a in ('wmic OS Get localdatetime /value 2^>nul') do set "dt=%%a"
set "TS=!dt:~0,4!!dt:~4,2!!dt:~6,2!_!dt:~8,2!!dt:~10,2!!dt:~12,2!"

set "ETL_FILE=%CAPTURE_DIR%\d187_live_!TS!.etl"
set "PCAP_FILE=%CAPTURE_DIR%\d187_live_!TS!.pcapng"
set "JSONL_FILE=%CAPTURE_DIR%\d187_live_!TS!.jsonl"
set "LOG_FILE=%CAPTURE_DIR%\d187_live_!TS!.log"
set "TARGET_IP=179.61.147.154"
set "TARGET_PORT=13000"

echo ============================================================================
echo   DISTRICT 187 - LIVE CAPTURE PIPELINE (ANTI-CHEAT SAFE)
echo ============================================================================
echo   Alvo       : %TARGET_IP%:%TARGET_PORT%
echo   Timestamp  : !TS!
echo   ETL        : %ETL_FILE%
echo   PCAP       : %PCAP_FILE%
echo   JSONL      : %JSONL_FILE%
echo   LOG        : %LOG_FILE%
echo ============================================================================
echo.

echo [DIAG] Iniciando log de diagnostico em %LOG_FILE%
echo === d187_live_capture.bat START %date% %time% === > "%LOG_FILE%"

REM ---- 3) Hard reset pktmon ----
echo [1/5] Resetando estado do pktmon (stop + unload driver)...
echo. >> "%LOG_FILE%"
echo --- Step 1: Reset --- >> "%LOG_FILE%"
pktmon stop >> "%LOG_FILE%" 2>&1
pktmon filter remove >> "%LOG_FILE%" 2>&1
pktmon unload >> "%LOG_FILE%" 2>&1
pktmon start --capture --pkt-size 0 --file-name "%TEMP%\_pktmon_dummy.etl" >nul 2>&1 && pktmon stop >nul 2>&1
del /q "%TEMP%\_pktmon_dummy.etl" 2>nul

REM ---- 4) Add filter ----
echo [2/5] Adicionando filtro para %TARGET_IP% (TCP)...
echo. >> "%LOG_FILE%"
echo --- Step 2: Filter Add --- >> "%LOG_FILE%"
pktmon filter add "D187_Live" -i %TARGET_IP% -t TCP >> "%LOG_FILE%" 2>&1
if %errorlevel% neq 0 (
    echo [ERRO] Falha ao adicionar filtro pktmon.
    echo        Veja %LOG_FILE% para detalhes.
    echo.
    echo Pressione qualquer tecla para fechar...
    pause >nul
    exit /b 2
)
echo    Filtro OK.

REM ---- 5) Start capture ----
echo [3/5] Iniciando captura em ETL (buffer circular 2 GB)...
echo. >> "%LOG_FILE%"
echo --- Step 3: Start Capture --- >> "%LOG_FILE%"
pktmon start --capture --pkt-size 0 --file-name "%ETL_FILE%" --file-size 2048 --comp all --flags 0x1F >> "%LOG_FILE%" 2>&1
if %errorlevel% neq 0 (
    echo [ERRO] Falha ao iniciar pktmon.
    echo        Veja %LOG_FILE% para detalhes.
    echo.
    type "%LOG_FILE%"
    pktmon filter remove >> "%LOG_FILE%" 2>&1
    echo.
    echo Pressione qualquer tecla para fechar...
    pause >nul
    exit /b 3
)
echo    Captura ATIVA.

echo.
echo ----------------------------------------------------------------------------
echo   JOGUE AGORA no servidor oficial S2 Rebirth.
echo.
echo   Para capturar o MAXIMO de opcodes, abra cada menu uma vez:
echo     * Friends (NMessanger::NFriend)
echo     * Mail Box (NMailBox)
echo     * Clan (NGuild)
echo     * Tournament (NTournament)
echo     * Lucky Shop (NMatchup::NLucky)
echo     * Shop (NHangar::NShop)
echo     * Achievements (NAchivement)
echo     * Character Creation (NAccount::NCharCreate)
echo     * Quick Match / Advertise (NMatchup::NInvite/QuickMatch)
echo.
echo   Entre em pelo menos 1 sala, mande mensagens, troque de time.
echo ----------------------------------------------------------------------------
echo.
echo   ^>^>^> Quando terminar, aperte ENTER para parar e decifrar ^<^<^<
echo.
pause >nul

REM ---- 6) Stop capture ----
echo [4/5] Parando captura e fazendo flush para disco...
echo. >> "%LOG_FILE%"
echo --- Step 4: Stop --- >> "%LOG_FILE%"
pktmon stop >> "%LOG_FILE%" 2>&1
pktmon filter remove >> "%LOG_FILE%" 2>&1
timeout /t 2 /nobreak >nul

if not exist "%ETL_FILE%" (
    echo [ERRO] ETL nao gerado: %ETL_FILE%
    echo.
    type "%LOG_FILE%"
    echo.
    echo Pressione qualquer tecla para fechar...
    pause >nul
    exit /b 4
)

for %%f in ("%ETL_FILE%") do echo    ETL salvo: %%~zf bytes

REM ---- 7) Convert ETL -> PCAPNG ----
echo [5/5] Convertendo ETL -^> PCAPNG...
echo. >> "%LOG_FILE%"
echo --- Step 5: etl2pcap --- >> "%LOG_FILE%"
pktmon etl2pcap "%ETL_FILE%" --out "%PCAP_FILE%" >> "%LOG_FILE%" 2>&1
if %errorlevel% neq 0 (
    echo [ERRO] Falha ao converter ETL para PCAPNG.
    echo.
    type "%LOG_FILE%"
    echo.
    echo Pressione qualquer tecla para fechar...
    pause >nul
    exit /b 5
)

if not exist "%PCAP_FILE%" (
    echo [ERRO] PCAP nao foi gerado.
    echo.
    echo Pressione qualquer tecla para fechar...
    pause >nul
    exit /b 6
)

for %%f in ("%PCAP_FILE%") do echo    PCAP salvo: %%~zf bytes

REM ---- 8) Python decoder ----
echo.
echo ============================================================================
echo   Decifrando stream Hermit...
echo ============================================================================

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERRO] Python nao encontrado no PATH.
    echo.
    echo Pressione qualquer tecla para fechar...
    pause >nul
    exit /b 7
)

python "%PROJECT_ROOT%\scripts\d187_decrypt_pcap.py" "%PCAP_FILE%" ^
    --output "%JSONL_FILE%" ^
    --server-ip %TARGET_IP% ^
    --port %TARGET_PORT% ^
    --schema "%PROJECT_ROOT%\targets\district-187\data\d187_protocol_schema.json" 2>&1

if %errorlevel% neq 0 (
    echo [ERRO] Decoder Python falhou.
    echo.
    echo Pressione qualquer tecla para fechar...
    pause >nul
    exit /b 8
)

echo.
echo ============================================================================
echo   PIPELINE COMPLETO
echo ============================================================================
echo   ETL    : %ETL_FILE%
echo   PCAP   : %PCAP_FILE%
echo   JSONL  : %JSONL_FILE%
echo   LOG    : %LOG_FILE%
echo ============================================================================
echo.
echo Pressione qualquer tecla para fechar...
pause >nul
popd >nul
endlocal
exit /b 0
