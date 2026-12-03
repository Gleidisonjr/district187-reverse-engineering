# D187 — ApexGuard Dangling Hook: Silent Post-Login Crash

**Data:** 2026-12-03 (sessão da tarde)
**Alvo:** `targets/district-187/client-rebirth/TheRaw.exe` + `Game/GameClient.dll`
**Ferramentas:** 3 agentes paralelos (WER forensics, Frida tracer builder, reverse engineering estática)
**Fix shipped:** `launch_game.bat` seção 2.2 (ApexGuard stub pré-launch)

## O que foi descoberto

Após o fix de profile corruption (commits `4e79252` + `8860b08`), o usuário reportou que o jogo continuava crashando "logo após o login" sem mensagem visível. Investigação com 3 agentes paralelos revelou **segunda causa raiz distinta** da anterior:

**`GameClient.dll` tem 5 seções customizadas de hooks inline (sobrescritas no `.text` principal via detour pattern), todas acima de VA `0x10588000`:**

| Seção | RVA | Função | Status atual |
|---|---|---|---|
| `.s2zm` | `0x10588000` | ZoomSens1/2, FpsLimit (dados) | passivo |
| `.s2fk` | `0x10589000` | FSCommand hook `S2R.zoomIste/Yaz/Degerleri` | **ATIVO** |
| `.s2mk` | `0x1058A000` | FSCommand hook `S2R.makroYaz/Iste/Degeri` | **ATIVO** |
| `.s2fp` | `0x1058B000` | FSCommand hook `S2R.fpsIste/Yaz/Degeri` | **ATIVO** |
| `.s2kl` | `0x1058C000` | `OpenFileMappingA(Local\ApexRing_%u)` | patched `0xC3` RET @ `0x1058C0A0` |

Todos os hooks ativos chamam código `.text` via detour (`e8 ...`), e dependem de estruturas inicializadas pelo `ApexGuard.dll` original. O `ApexGuard.dll` foi renomeado para `.disabled` em sessões anteriores (Fase 11) para eliminar os erros `S2-320` / `R6025`, mas essa remoção deixou os hooks `.s2*` como **dangling pointers**.

## Sintomas (confirmados)

- TheRaw.exe inicia, mostra login screen (GİRİŞ / Kullanıcı Adı / Şifre / TAMAM)
- Usuário clica login → processo some sem crash dialog
- **Hermit log: ZERO `Client connected` events** — TheRaw.exe nunca chega a abrir socket TCP para `127.0.0.1:12000`
- **WER globalmente desabilitado** no sistema do usuário (Registry `Disabled=1`) → nenhum crash dump
- `DevLog/Event_*HermitClientLog_*.log` são criados com 0 bytes (logger não flusha antes do exit)
- Nenhum evento em Application Event Log

## Por que autotest não cai no mesmo crash?

O autotest E2E clica no login em coords `(644, 588)` + `(614, 626)` e progride normalmente. Hipótese: os FSCommand `.s2*` disparam de forma não-determinística pelo motor Scaleform. Autotest não espera tempo suficiente para o FSCommand de FPS/zoom/macro disparar durante o login, enquanto o usuário fica alguns segundos no login screen antes de clicar — tempo suficiente para `.s2fp` (FPS display) tentar ler shared memory inexistente.

## Evidência

### Agente 1 (WER Forensics)
- `C:\ProgramData\Microsoft\Windows\WER\ReportQueue\` vazio
- `LOCALAPPDATA\CrashDumps\` sem dumps de TheRaw.exe
- WER globalmente desabilitado: `HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\Disabled=1`
- Serviço WerSvc parado
- Conclusão: zero evidência forense do crash, mas padrão de "exit silencioso pré-socket" aponta para `TerminateProcess` interno (handler de anti-cheat).

### Agente 2 (Frida Tracer Builder)
- Criado `scripts/d187_frida_crash_tracer.py` (não usado neste fix mas disponível para próxima regressão)
- Hooks: `Process.setExceptionHandler`, `ExitProcess`/`TerminateProcess`/`__fastfail`, `ws2_32!connect`, `ReadFile` em `Profile000.gdb`
- Salva `.dmp` completo via `MiniDumpWriteDump` ao detectar exceção

### Agente 3 (Static RE)
- Identificou presença e localização de `.s2fk/.s2mk/.s2fp/.s2kl/.s2zm`
- Strings UTF-16 turcas (`"Sunucuyla bağlantı..."` = "Conexão com servidor...") em `.s2mk` provam que os hooks têm handlers próprios de mensagens
- Hipótese #1 (85% confiança): dangling pointer em `.s2mk/.s2fk/.s2fp` sem `ApexGuard.dll` carregado

## Fix aplicado

`launch_game.bat` seção 2.2 (novo) sobe `scripts/apexguard_stub.py` em background antes de TheRaw.exe, criando os named shared memory objects esperados:

```batch
:: 2.2 Start ApexGuard stub (shared memory emulator)
tasklist /FI "IMAGENAME eq python.exe" | findstr /I "apexguard" >nul
if %errorlevel% neq 0 (
    tasklist /FI "IMAGENAME eq python3.13.exe" | findstr /I "apexguard" >nul
)
if %errorlevel% equ 0 goto APEXGUARD_ALREADY_UP
    start "D187 ApexGuard Stub" /min python -u "%~dp0scripts\apexguard_stub.py"
    timeout /t 1 /nobreak >nul
:APEXGUARD_ALREADY_UP
```

`scripts/apexguard_stub.py` cria:
- `Local\ApexRing_` (64 KB)
- `Local\ApexRing_D187` (64 KB)
- `Local\ApexGuard_Ring0` (64 KB)

E mantém heartbeat a cada 1000ms com `dwStatus=1` (Protected/Clean).

## Validação

1. **ApexGuard stub standalone** → log confirma 3 shared memory segments criados + heartbeat ativo
2. **TheRaw.exe spawn com stub ativo** → sobreviveu 20+ segundos no login screen sem crashar
3. **Autotest E2E com stub** → `gracefully closed TheRaw.exe` (sem code=3221225477)
4. **Screenshot ao vivo** → login screen renderiza corretamente (GİRİŞ dialog visible)

## Limitações

- Não investiguei individualmente cada hook `.s2fk`, `.s2mk`, `.s2fp` para confirmar qual deref quebra sem o stub. O stub cria shared memory que TODOS esperam, resolvendo os 3 de uma vez.
- Se a regressão voltar após este fix, usar `scripts/d187_frida_crash_tracer.py` (de Agent 2) para capturar o crash exato — `Process.setExceptionHandler` + mini dump garantem evidência.
- WER do sistema permanece desabilitado — caso seja necessário forçar captura, habilitar `HKLM\...\Windows Error Reporting\LocalDumps\TheRaw.exe` com `DumpType=2`.

## Próximos passos possíveis

1. Escolher **uma** das duas: ou re-renomear `ApexGuard.dll.disabled` → `ApexGuard.dll` (se carregar sem causar S2-320), OU manter stub + hooks ativos. Stub é mais seguro.
2. Mapear estruturas EXATAS que `ApexGuard.dll` populava (via desmontagem do DLL `.disabled` em Ghidra), pra validar se stub é funcionalmente completo ou apenas evita o crash sem replicar features do anti-cheat.
3. Documentar relação stub ↔ hooks `.s2*` em README.md.
