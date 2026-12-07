# Fase 22 — Shield JS Fix + AUTOLOGIN E2E + Gotchas do TheRawServer

**Data:** 2026-12-07
**Commit base:** `8bb5199` (docs sync Fases 19/20/21 + AUTOLOGIN)
**Arquivos tocados:** `scripts/d187_launch_with_exception_shield.py`

## TL;DR

1. **AUTOLOGIN validado E2E:** Hermit `--autologin 2000` leva o cliente de Login direto pra `ServerList` → `Lobby` → `Create Room` sem precisar do shield e sem precisar clicar `TAMAM/GİRMEM`.
2. **Shield era obrigatório pra rodar IN-GAME** mas estava quebrado (`SyntaxError: unexpected else` na linha 177 do JS). Causa raiz: o commit `ea0c78c` comentou o `if (…)` mas deixou o `else` órfão.
3. **Hermit mata `TheRawServer.exe` com `taskkill /F /IM`** quando o mapa muda via `CN_PlayStartButton 0x222103`, matando qualquer server manual que o usuário tenha subido.
4. **`TheRawServer.exe` spawnado via `subprocess` com stdio herdado morre no `CTRL_CLOSE_EVENT`** quando o processo pai (Bash runner / Hermit) encerra. Usar `Start-Process -WindowStyle Hidden` detached resolve.

## 1. Shield JS `SyntaxError` na linha 177

### Erro observado
```
frida.InvalidArgumentError: script(line 177): SyntaxError: unexpected token in expression: 'else'
```

### Localização real
JS linha 177 = Python linha 260 (`SHIELD_SCRIPT = r"""` começa na linha 83).

### Código quebrado (antes)
```javascript
try {
// DISABLED 2026-12-05: DLL restaurada ...
/*
    if (Process.findModuleByName('GameClient.dll')) patchKnownBrokenSites(); */
    else {                              // ← órfão: o `if` virou comentário
        const timer = setInterval(() => {
            if (Process.findModuleByName('GameClient.dll')) {
                clearInterval(timer); patchKnownBrokenSites();
            }
        }, 50);
        setTimeout(() => clearInterval(timer), 15000);
    }
} catch (e) { send({ evt: 'patch_err', err: 'init: ' + e.message }); }
```

O `/*` abriu bloco de comentário, o `*/` fechou ainda na mesma linha após `patchKnownBrokenSites();`, deixando o `else` seguinte sem `if` correspondente.

### Fix aplicado
Comentar o `try/catch` inteiro — a chamada principal `patchKnownBrokenSites()` já estava desabilitada propositalmente (o `mem_patch` era harmful, corrompia o imediato IEEE-754 `0x463B8000 = 12000.0f` da porta Hermit em `GameClient.dll+0xd796e`). O `onException` handler **acima** continua ativo e é ele quem realmente previne os loops de AV em runtime.

### Validação
```bash
python -c "import ast, re; src = open('scripts/d187_launch_with_exception_shield.py','r',encoding='utf-8-sig').read(); ast.parse(src); js = re.search(r'SHIELD_SCRIPT = r\"\"\"(.*?)\"\"\"', src, re.DOTALL).group(1); print('else-first-word:', sum(1 for L in js.split('\n') if L.strip().startswith('else')))"
# Python syntax OK
# else-first-word: 0
```

### Evidência runtime (pós-fix)
```
[00:17:06.104] [+] spawned PID=32280
[00:17:09.664] [SHIELD] ready — dedupe=ON pc_advance=ON
[00:17:09.665] [+] script loaded, resuming process
[00:17:10.123] [SHIELD] first type=system loc=KERNELBASE.dll!0x164644
[00:17:10.123] [SHIELD] tick ... count=2,3,4,5,6
```
TheRaw.exe spawnou com **2.1 s de CPU em 5 s** (healthy). Antes do fix: **436 s de CPU em 30 s** (= ~4.5 cores no loop silencioso de AVs do `MSVCR100!0x7d0ac`).

## 2. Confirmação: shield obrigatório pra IN-GAME

| Fase do fluxo | Precisa de shield? | Motivo |
|---|---|---|
| Boot → Login screen | ❌ Não | Nenhuma AV ocorre nesse caminho |
| Login → ServerList → Lobby → Create Room → F5 Başla | ❌ Não | AUTOLOGIN server-side resolve todo o Scaleform-reject-synth-input |
| Loading screen → 3D spawn | ⚠️ Marginal | Já vimos caminhos sem shield chegarem a renderizar loading screen |
| **In-game runtime (movimentação/câmera/tiro)** | ✅ **SIM** | AVs do `MSVCR100!0x7d0ac` (strlen null-deref) + `GameClient.dll!0xd796e` entram em loop silencioso sem handler |

Teste sem shield (sessão 2026-12-07 ~00:06-00:16) confirmou: entrou em Kill_Port loading screen, TheRaw.exe burnou 4.5 cores em loop, UDP 27888 NUNCA recebeu conexão porque o client nem chegava a inicializar o socket.

## 3. Gotcha — Hermit auto-mata `TheRawServer.exe` no map change

Código: [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py) linhas 192-224 (`restart_raw_server`):

```python
subprocess.run(["taskkill", "/F", "/IM", "TheRawServer.exe"], ...)
# ... depois
subprocess.Popen(cmd, cwd=CLIENT_DIR,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
```

**Efeito colateral:** se o operador subir manualmente `TheRawServer.exe` com mapa X e o usuário criar sala em mapa Y, Hermit **mata o server manual** (taskkill /F /IM é global, não discrimina) e respawna um novo em Y — sem log, porque `stdout=DEVNULL`.

**Workaround:** não há um bom. Se quiser debuggar o server, precisa:
1. Patchear temporariamente `restart_raw_server` pra não matar, ou
2. Deixar Hermit fazer o respawn e renomear seu `TheRawServer.exe` pra `TheRawServerDebug.exe` (mas aí o bind de GUIDs quebra).

Melhor: apenas aceitar que Hermit manda no lifecycle do server e usar o parser do log do Hermit (`[+] Mapa mudou: 'X' -> 'Y'. Reiniciando TheRawServer.exe...`) como sinal de quando o server foi trocado.

## 4. Gotcha — `CTRL_CLOSE_EVENT` mata `TheRawServer.exe`

`d187_server_host.cpp` linha 781-787 registra `ConsoleCtrlHandler` que trata `CTRL_C_EVENT | CTRL_BREAK_EVENT | CTRL_CLOSE_EVENT` setando `g_Running = false`.

Quando o parent (Bash tool do Claude Code, ou terminal que foi fechado, ou Hermit em alguns casos) encerra, Windows manda `CTRL_CLOSE_EVENT` pra todos os filhos que herdaram a console → `TheRawServer.exe` sai gracefully mas **do nada**, com log terminando em:
```
[*] Entering server tick loop (timeout=0s)...
[*] Active UDP Clients: 0 (tick=0)
```
(sem indicação de erro, exit code 1 reportado pelo parent).

**Workaround:** subir sempre via PowerShell `Start-Process` detached:
```powershell
Start-Process -FilePath TheRawServer.exe -ArgumentList @(...) `
    -RedirectStandardOutput $logPath -RedirectStandardError $errPath `
    -PassThru -WindowStyle Hidden
```
O `-WindowStyle Hidden` + handle não herdado = processo sobrevive ao parent.

## 5. AUTOLOGIN — validação final em sessão real

Hermit log (sessão 2026-12-06 ~23:50):
```
[+] AUTOLOGIN enabled: will inject CQ_JoyGameLogin[gleidison] 2000ms after 0x20083 unless client clicks first
[+] Client connected from ('127.0.0.1', 27221)
[+] Dispatched SA_Login 0x110112 (80 bytes, Origin=0, ErrorCode=0)!
[+] Dispatched SN_LockEnd 0x210121 -> Client transitioned out of LoginScene to ServerList (Scene[0])!
[+] CQ_EnterUser (0x220111) received for Channel 1! Entering Lobby (Scene[2])...
[+] CQ_CreateRoom (0x220201) received! Creating Match Room 'Gangnam Style!' (mode=2, max=16, map=Kill_Port.World00p [id=10001], time=20min)...
[+] SN_BaseRoomInfo (0x222111) + SN_BaseUserList (0x222112, 1 users, local='Gleidison' uid=0) + SN_HostConnect (0x420303) + SN_BattleStart (0x420310)!
```

Server UDP log:
```
[HOOK] OnAddClient(hClient=06C67BE0) — UDP handshake ACCEPTED by LithTech engine
[*] Active UDP Clients: 1 (tick=128792)
[HOOK] OnClientEnterWorld(hClient=06C67BE0) -> CPlayerObj=06C78680
[+] StartPointMgr: mapSize=1, activeKey 0 -> 0 (exact team=0)
[+] GetNetClientData(orig=1, team=0) -> populated Police(...) & Gangster(...)
[+] GetModelRecord(..., matchTeam=0, faction=1) -> assigned player m_hModel=03BAE821 (file='animations\characters\base.Model00p')
[ModelSync] objId=89 model='weapons\1_main\world_models\MAR_XM177EX_Lod.Model00p'
[+] Assigned CPlayerObj::SetTeamID(0, costumeFaction=1) -> m_nTeamId=0
[+] Triggered SetMissionState(4 [IN_PLAY]) + native CPlayerObj::Respawn() on 06C78680
```

**Tudo server-side validado.** O problema in-game (black screen, não conseguir mover) era **puramente o shield quebrado** que não conseguia anexar → sem shield, loops de AV silenciosos → UDP nunca inicializava corretamente no client ou render stall.

## Próximos passos (quando o usuário voltar a sessão)

1. **Validar sessão humana completa** com shield consertado: boot → AUTOLOGIN → Lobby → Create Room (Arrival OU Kill_Port) → F5 Başla → spawn 3D com XM177-EX visível + HUD + WASD + tiro funcionais.
2. Se funcionar: considerar documentar explicitamente em `launch_game.bat` que o shield é mandatório pra IN-GAME.
3. Se não funcionar em Kill_Port mas funcionar em Arrival: documentar em `targets/district-187/data/map_server_sweep.json` que Kill_Port precisa de audit de spawn points (só 1 spawn group reportado vs 32 da Arrival).

## Referências cruzadas

- [[d187-login-scaleform-unlock]] — handler `0x10191740` e `SN_LockEnd 0x210121`
- [[d187-apexguard-s2-320-dx-proxy]] — origem da `D3DX9_43.dll` proxy que viabiliza o DXVK
- [[d187-3d-spawn-viewmodel-costume-and-udp-stability]] — validação original 85s E2E na Fase 16 (Arrival)
- [[d187-inventory-protocol-loadout-sync-and-26-map-matrix]] — matriz 26 mapas / loadout live
