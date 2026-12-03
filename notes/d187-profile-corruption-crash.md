# D187 — Crash 0xC0000005 Pós-Login: Profile Corruption

**Data:** 2026-12-03
**Alvo:** `targets/district-187/client-rebirth/TheRaw.exe` + `Profiles/Profile000.gdb`
**Ferramenta:** `scripts/d187_autotest.py` e2e + análise de logs
**Scripts afetados:** `launch_game.bat` (hardening preventivo)

## O que foi descoberto

TheRaw.exe pode entrar em estado de crash silencioso após o login do usuário, saindo imediatamente com exit code `3221225477 = 0xC0000005 = STATUS_ACCESS_VIOLATION`. Sintomas para o usuário:
- Login screen abre normalmente, DXVK compila shaders OK
- Usuário clica "Login"
- Janela do jogo some sem mensagem de erro, sem crash dialog do Windows, sem minidump
- Log do Hermit server mostra apenas: `[+] Client connected from (...)` + `[-] Client (...) closed connection.` no mesmo segundo
- Nenhum pacote Hermit é enviado pelo cliente antes do close

## Causa raiz

**`Profiles/Profile000.gdb` corrompida** (ou em estado inconsistente após crashes/sessions concorrentes prévias). O cliente lê o arquivo durante a transição de login → lobby, hit um ponteiro inválido em parsing e crasha.

A profile saudável tem ~11644 bytes (11KB). Corrupções típicas:
- Arquivo muito pequeno (<1KB) — escrita truncada após crash anterior
- Arquivo muito grande (>100KB) — append não-estruturado de dados repetidos

## Evidência

### Sintoma reprodutível (autotest)

```
[14:40:16] started TheRaw.exe pid=20112 (map=Arrival, preset=default)
[14:40:29] did: shot 01_login
[14:40:30] did: click 644 588        ; username field
[14:40:30] did: type 1234
[14:40:31] did: click 614 626        ; login button
[14:40:36] did: sleep 5
[14:40:36] FAIL: TheRaw.exe exited early during UI flow (code=3221225477)
```

Exit code `3221225477` em decimal = `0xC0000005` = `STATUS_ACCESS_VIOLATION`.

### Lado servidor (Hermit TCP)

```
[14:09:12] [+] Client connected from ('127.0.0.1', 20756)
[14:09:12] [-] Client ('127.0.0.1', 20756) closed connection.
```

Cliente abre socket, fecha imediatamente sem enviar o Hermit handshake request (`0x20080`). Isso confirma que a crash é no code path PRÉ-handshake (na inicialização de rede do NetMgr, que lê a profile).

### Fix validado

Após `rm targets/district-187/client-rebirth/Profiles/Profile000.gdb`:
- Autotest avança de `01_login` até `08_ingame_027s` sem exit code
- TheRaw.exe não mais crasha pós-login
- `client_alive: true`, `no_udp_disconnect: true` no E2E report

Cliente recria profile zerada na próxima execução, com 11KB default (nickname/avatar padrão).

## Fix aplicado

`launch_game.bat` ganha sanity check pré-launch em `3.5`:

```batch
set "PROFILE_FILE=%CLIENT_DIR%\Profiles\Profile000.gdb"
if exist "%PROFILE_FILE%" (
    for %%I in ("%PROFILE_FILE%") do set "PROF_SIZE=%%~zI"
    setlocal enabledelayedexpansion
    if !PROF_SIZE! LSS 1024 (
        echo [!] Profile000.gdb muito pequena ^(!PROF_SIZE! bytes^) - renomeando
        move /Y "%PROFILE_FILE%" "%PROFILE_FILE%.corrupt_%RANDOM%" >nul 2>&1
    ) else if !PROF_SIZE! GTR 102400 (
        echo [!] Profile000.gdb muito grande ^(!PROF_SIZE! bytes^) - renomeando
        move /Y "%PROFILE_FILE%" "%PROFILE_FILE%.corrupt_%RANDOM%" >nul 2>&1
    )
    endlocal
)
```

Range canônico: **1024 < size < 102400 bytes**. Fora disso, o arquivo é renomeado como `Profile000.gdb.corrupt_<rand>` e o cliente cria uma profile limpa na próxima execução.

## Limitações

- Não detecta **corrupção com tamanho normal** (bytes corruptos em offset válido). Para isso, precisaria de parser do formato GDB da LithTech — fora de escopo.
- O user perde login/nickname/customização da profile quando ela é reseteada. Trade-off aceitável vs crash silencioso.
- Não impede **nova corrupção durante uso**: crashes concorrentes (ex: 2 instâncias de TheRaw.exe escrevendo ao mesmo arquivo) podem recrear o problema. `launch_game.bat` já faz `taskkill /f /im TheRaw.exe` antes de subir uma nova instância, mitigando isso.

## Próximos passos

1. Investigar o que causa corrupção na primeira vez (crash durante shutdown? autotest matando TheRaw mid-write?)
2. Mapear formato `.gdb` (LithTech "Game Database") via Ghidra em `TheRaw.exe` / `GameClient.dll` para parser de validação
3. Adicionar backup automático da profile boa (`Profile000.gdb.safe`) quando o jogo sai limpo
