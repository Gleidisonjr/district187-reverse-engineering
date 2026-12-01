@echo off
REM ============================================================================
REM  District 187 - Live Capture Pipeline (Anti-Cheat Safe)
REM  Captura passiva via pktmon (kernel driver) - invisivel ao ApexGuard.
REM  Alvo: 179.61.147.154:13000 (TCP, cifra Hermit)
REM
REM  Fluxo:
REM    1) Valida privilegios de Administrador (necessario para pktmon)
REM    2) Cria filtro pktmon pelo IP alvo (nao captura o Windows inteiro)
REM    3) Inicia captura em ETL
REM    4) Aguarda o usuario jogar e abrir cada menu zero-handler
REM    5) Ao Enter: para captura, converte ETL->PCAP, chama decoder Python
REM    6) Imprime path do JSONL decifrado
REM ============================================================================

setlocal EnableDelayedExpansion
chcp 65001 >nul 2>&1

REM ---- 1) Check admin ----
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo [ERRO] Este script precisa rodar como ADMINISTRADOR.
    echo.
    echo    Clique com o botao DIREITO neste .bat e escolha
    echo    "Executar como administrador".
    echo.
    pause
    exit /b 1
)

REM ---- 2) Diretorios e timestamp ----
set "PROJECT_ROOT=%~dp0.."
pushd "%PROJECT_ROOT%" >nul
set "PROJECT_ROOT=%CD%"
popd >nul

set "CAPTURE_DIR=%PROJECT_ROOT%\targets\district-187\live_capture"
if not exist "%CAPTURE_DIR%" mkdir "%CAPTURE_DIR%"

for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value ^| find "="') do set "DT=%%I"
set "TS=%DT:~0,4%%DT:~4,2%%DT:~6,2%_%DT:~8,2%%DT:~10,2%%DT:~12,2%"

set "ETL_FILE=%CAPTURE_DIR%\d187_live_%TS%.etl"
set "PCAP_FILE=%CAPTURE_DIR%\d187_live_%TS%.pcapng"
set "JSONL_FILE=%CAPTURE_DIR%\d187_live_%TS%.jsonl"
set "TARGET_IP=179.61.147.154"
set "TARGET_PORT=13000"

echo.
echo ============================================================================
echo   DISTRICT 187 - LIVE CAPTURE PIPELINE (ANTI-CHEAT SAFE)
echo ============================================================================
echo   Alvo       : %TARGET_IP%:%TARGET_PORT% (TCP, cifra Hermit CRC32 key=0x0F)
echo   Metodo     : pktmon (kernel driver, invisivel ao ApexGuard)
echo   Timestamp  : %TS%
echo   ETL        : %ETL_FILE%
echo   PCAP       : %PCAP_FILE%
echo   JSONL out  : %JSONL_FILE%
echo ============================================================================
echo.

REM ---- 3) Reset pktmon state ----
echo [1/5] Resetando estado do pktmon...
pktmon stop >nul 2>&1
pktmon filter remove >nul 2>&1

REM ---- 4) Add filter pelo IP alvo ----
echo [2/5] Adicionando filtro para %TARGET_IP%...
pktmon filter add "D187_Live" -i %TARGET_IP% -t TCP
if %errorlevel% neq 0 (
    echo [ERRO] Falha ao adicionar filtro pktmon.
    pause
    exit /b 2
)

REM ---- 5) Start capture ----
echo [3/5] Iniciando captura em ETL...
pktmon start --capture --pkt-size 0 --file-name "%ETL_FILE%" --file-size 256 --comp all --flags 0x1F -m multi-file
if %errorlevel% neq 0 (
    echo [ERRO] Falha ao iniciar pktmon.
    pktmon filter remove >nul 2>&1
    pause
    exit /b 3
)

echo.
echo ----------------------------------------------------------------------------
echo   [CAPTURANDO] Agora, jogue normalmente no servidor oficial.
echo
echo   Para extrair o MAXIMO de opcodes zero-handler, abra cada menu:
echo     * Friends (NMessanger::NFriend)
echo     * Mail Box (NMailBox)
echo     * Clan (NGuild)
echo     * Tournament (NTournament)
echo     * Lucky Shop (NMatchup::NLucky)
echo     * Shop (NHangar::NShop)
echo     * Achievements (NAchivement)
echo     * Character Creation (NAccount::NCharCreate)
echo     * Quick Match / Advertise (NMatchup::NInvite/QuickMatch)
echo
echo   Entre em pelo menos 1 sala, mande mensagens, troque de time.
echo ----------------------------------------------------------------------------
echo.
echo   >>> Quando terminar, pressione ENTER aqui para parar e decifrar. <<<
echo.
pause >nul

REM ---- 6) Stop capture ----
echo [4/5] Parando captura...
pktmon stop
pktmon filter remove >nul 2>&1

if not exist "%ETL_FILE%" (
    echo [ERRO] Arquivo ETL nao foi gerado: %ETL_FILE%
    pause
    exit /b 4
)

REM ---- 7) Convert ETL -> PCAPNG ----
echo [5/5] Convertendo ETL -^> PCAPNG...
pktmon etl2pcap "%ETL_FILE%" --out "%PCAP_FILE%"
if %errorlevel% neq 0 (
    echo [ERRO] Falha ao converter ETL para PCAPNG.
    pause
    exit /b 5
)

if not exist "%PCAP_FILE%" (
    echo [ERRO] PCAP nao foi gerado: %PCAP_FILE%
    pause
    exit /b 6
)

REM ---- 8) Invoke Python decoder ----
echo.
echo ============================================================================
echo   Decifrando stream Hermit com %PROJECT_ROOT%\scripts\d187_decrypt_pcap.py
echo ============================================================================
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERRO] Python nao encontrado no PATH.
    echo        Instale Python 3.9+ ou ajuste PATH.
    pause
    exit /b 7
)

python "%PROJECT_ROOT%\scripts\d187_decrypt_pcap.py" "%PCAP_FILE%" ^
    --output "%JSONL_FILE%" ^
    --server-ip %TARGET_IP% ^
    --port %TARGET_PORT% ^
    --schema "%PROJECT_ROOT%\targets\district-187\data\d187_protocol_schema.json"

if %errorlevel% neq 0 (
    echo [ERRO] Decoder Python falhou com codigo %errorlevel%.
    pause
    exit /b 8
)

echo.
echo ============================================================================
echo   PIPELINE COMPLETO
echo ============================================================================
echo   ETL    : %ETL_FILE%
echo   PCAP   : %PCAP_FILE%
echo   JSONL  : %JSONL_FILE%
echo ============================================================================
echo.
pause
endlocal
exit /b 0
