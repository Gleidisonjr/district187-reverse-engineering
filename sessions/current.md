# Session Handoff

## Estado atual (2026-12-02 12:58, Claude Code autonomous loop)
- **Branch:** `main` | **Último commit:** `8635ece` (handoff Dec 1)
- **Fix `df4eb37` validado:** NÃO resolve o "please wait" sozinho.
- **Autotest E2E:** `passed: false` — `in_world: false`, `client_udp_updates_streaming: false`, player position `(0,0,0)`.
  - Report: `targets/district-187/autotest-runs/20261202-124419-e2e/report.json`
  - Screenshot final `09_final_060s.png` → jogo travado em "Bekleme Odası" com "Please wait..." overlay.

## O que confirmei nesta sessão autônoma

### ✅ Protocolo Hermit 100% íntegro (via `test_client_handshake_smoke.py`)
Todos os 16 pacotes do fluxo Login → Lobby → Create Room → F5 passam:
- `SN_HostConnect (0x420303)` dispatched com payload **`127.0.0.1:27888`** (formato `<HB32s` verificado contra handler `0x10138EE0` em GameClient.dll)
- `SN_BattleStart (0x420310)`, `SN_BaseRoomInfo (0x222111)`, `SN_BaseUserList (0x222112, cap=3)` todos corretos
- Sequência Hermit `self.send_seq` (header BE +4) incrementa monotonicamente conforme Fase 14

### ✅ TheRawServer.exe (compilado de `d187_server_host.cpp` @ `102a3be`) funciona
Log direto em `sessions/theraw_server_direct.log`:
```
[Engine] UDP: Hosting on 0.0.0.0:27888
[+] HostGame(port=27888) -> OK (WSAGetLastError=0)
[+] Bound UDP endpoint: 172.28.0.1:27888  ← engine reporta vEthernet; bind REAL é 0.0.0.0
[+] StartWorld('Worlds\Arrival.World00p') -> OK? OK
[+] Installed OnAddClient hook (slot 15, orig=03A9FD10)
[*] Entering server tick loop (timeout=0s)...
```
UDP 27888 confirmado em `0.0.0.0` via `Get-NetUDPEndpoint`. Processo estável, nenhum crash.

### ❌ Buraco negro: cliente recebe `SN_HostConnect` mas NUNCA inicia UDP
Frida probe pós-F5 (autotest run 12:44):
```
cand +24=0x070C6BC0: pos=(0.0,0.0,0.0) useSock=40 tgt=0x00000000 mode=0
BodyMgr=0x070D3C28: m_hObj=0x00000000 m_hModel=0x00000000
```
Nenhum log `[HOOK] OnAddClient(hClient=...) — UDP handshake ACCEPTED by LithTech engine` foi emitido pelo TheRawServer durante o teste — **o cliente nem tentou handshake UDP** (ou tentou e foi rejeitado antes de OnAddClient).

## 🆕 Update 13:50 — Handler `0x10138EE0` NEM é invocado no F5

**Rodada 2 com `scripts/d187_frida_udp_probe.py` (fixed Frida 17 API) + `scripts/d187_frida_hostconnect_bypass.py`:**

### Probe UDP (`sessions/udp_probe.jsonl`)
Todos os hooks instalaram (`sendto`, `bind`, `connect`, `WSASendTo`, `StartGameAsClient@0x100242D0`, `CheckConnectionResult@0x10024920`).
**Durante 60s in-game: ZERO eventos** — nenhum socket UDP criado, nenhum packet enviado, `StartGameAsClient` nunca chamado.

### Probe de bypass (`sessions/bypass_probe.log`)
Hook em `0x10138EE0` com log de `[singleton+4]+0x194` + patch `0x75→0xEB` em `0x10138EF5`.
- `patch_pre: addr=0x10138ef5, orig=117 (0x75)` ✅ patch aplicado
- **Zero eventos `enter`** — o handler `0x10138EE0` nunca é chamado durante o teste de 60s

### Nova hipótese: dispatch table scene-sensitive (Scene[3] WaitRoom não registra `0x420303`)
Per Fase 12 (CLAUDE.md), dispatch tables existem em `0x10194800` (global) e `0x10132D10` (CLoginScene). Fase 14 descobriu `SN_Info (0x220203) → ChangeScene(3)` entrando em **Bekleme Odası (Scene[3])**.

Quando F5 é pressionado, cliente está em Scene[3]. Mock envia batch:
```
SN_HostConnect (0x420303)  ← talvez não registrado em Scene[3]
SN_BattleStart (0x420310)  ← triggers ChangeScene
SN_BaseRoomInfo (0x222111)
SN_BaseUserList (0x222112)
```

Se Scene[3] não tem `0x420303` registrado, pacote é descartado silenciosamente antes de chegar em `0x10138EE0`. `SN_BattleStart` depois troca de cena, mas HostConnect já se perdeu.

### Próximos passos (plano concreto)
1. **Dump dispatch table do Scene[3]** — via Frida, ler a tabela registrada em `CurrentScene` após `ChangeScene(3)`. Grep por `0x420303`.
2. **Se `0x420303` NÃO está em Scene[3]:**
   - Opção A (mock-side): inverter ordem — enviar `SN_BattleStart` PRIMEIRO, aguardar ~200ms, depois `SN_HostConnect`. BattleStart troca cena → nova cena pode ter `0x420303`.
   - Opção B (client-side patch): injetar registro de `0x420303` → `0x10138EE0` na tabela do Scene[3] via Frida hook em `ChangeScene`.
3. **Se `0x420303` ESTÁ em Scene[3]:** investigar por que recv/dispatch loop silencia o pacote (talvez CRC/seq check falha mesmo com smoke test passando — TheRaw.exe pode ser mais estrito).

## ✅ Causa raiz identificada: H1 confirmada

**Rerun do autotest 12:59 com TheRawServer stdout capturado em `sessions/theraw_live.log`:**

```
[*] Entering server tick loop (timeout=0s)...
[*] Active UDP Clients: 0 (tick=0)
```

**Nenhum log `[HOOK] OnAddClient(hClient=...)` apareceu em todo o teste de 45s.** Também nenhum `KickClient` (que apareceria em LTGUID mismatch). O TheRawServer está totalmente OK — o cliente nunca enviou UDP.

Isto **derruba H2 (LTGUID)** e **H3 (firewall UDP)** porque ambas exigiriam pelo menos 1 tentativa de handshake chegando ao servidor.

### Causa isolada
`TheRaw.exe` recebe `SN_HostConnect (0x420303)` via TCP (confirmado — `UDP 27888 confirmed ready → dispatched SN_HostConnect (51B)` no log do mock), mas o **handler `0x10138EE0` em `GameClient.dll` não está invocando `CMissionMgr::StartGameAsClient` (`0x100242D0`)**. Algum guard interno falha silenciosamente antes do `call` em `0x10139057`.

## Próxima sessão — Plano de execução (ordem exata, zero input)

1. **Matar instâncias antigas**: `Stop-Process -Name TheRawServer,TheRaw -Force`.
2. **Criar script Frida** `scripts/d187_frida_hostconnect_trace.py` (baseado em `d187_frida_combat_audio.py`):
   - Hook `GameClient.dll+0x10138EE0` (SN_HostConnect handler) — log entrada + bytes do payload lidos
   - Hook `GameClient.dll+0x100242D0` (CMissionMgr::StartGameAsClient) — log se chamado + IP string + port
   - Hook `GameClient.dll+0x10139057` (o `call` target) — confirmar execução linha a linha
3. **Rodar autotest com Frida ativo**: anexar o script antes de pressionar F5 (slot em `cmd_e2e` logo após `match started`).
4. **Analisar logs**:
   - Se `0x10138EE0` **não é chamado** → bug no dispatch/decrypt. Checar seq number BE +4, flags no header, CRC32 do payload.
   - Se `0x10138EE0` **é chamado** mas `0x100242D0` **não** → guard interno. Decompilar `0x10138EE0`...`0x10139057` via REA MCP (`re_decompile_function`) para achar o branch.
   - Se **ambos chamados** mas UDP não sai → bug dentro de `StartGameAsClient` (CMissionMgr state, LTGUID string, socket creation).

## Stack state atual (13:00)

| Componente | Estado |
|---|---|
| TheRawServer.exe | 🔴 Morto pelo autotest final (cleanup) |
| mock server | 🔴 Morto pelo autotest final (cleanup) |
| TheRaw.exe (cliente) | 🔴 Morto após 45s in-game |
| Patch `d187_autotest.py` | ✅ TheRawServer stdout agora vai pra `sessions/theraw_live.log` |

## Próxima sessão — Plano de execução (ordem exata, zero input)

1. **Matar instâncias antigas**: `Stop-Process -Name TheRawServer,TheRaw`; limpar PIDs python órfãos por ID (não por nome).
2. **Instrumentar TheRawServer com stdout → log** (patch temporário em `d187_autotest.py` linha 322-326: trocar `stdout=subprocess.DEVNULL` por `stdout=open('sessions/theraw_live.log','wb')`).
3. **Rodar `python scripts/d187_autotest.py e2e --map Arrival --ingame-seconds 90 --frida`** com log live habilitado.
4. **Grep `sessions/theraw_live.log`** por `OnAddClient|KickClient|[Engine] UDP`:
   - **Se `OnAddClient` aparece:** H3 (firewall) ou pós-handshake UDP fail (dropped packet, GameServer rejection).
   - **Se `[Engine] UDP: Rejected client`:** H2 (LTGUID mismatch confirmado).
   - **Se NADA aparece:** H1 (cliente nem tentou handshake). Partir para Frida trace do handler `0x10138EE0`.
5. **Se H1 confirmado**, criar script Frida minimal (`scripts/d187_frida_hostconnect_trace.py`) baseado em `d187_frida_combat_audio.py`: hookar `GameClient.dll+0x10138EE0` (SN_HostConnect handler) e `GameClient.dll+0x100242D0` (StartGameAsClient) com log em arquivo, para capturar os argumentos exatos vs o que o payload entrega.

## Commits desta sessão autônoma
- `12b61cf` — docs(session): diagnóstico inicial com 3 hipóteses
- Próximo: commit do patch `d187_autotest.py` (TheRawServer stdout → log) + current.md atualizado

## Notas forenses
- Diff `a2c4589..HEAD` em `d187-mock-server.py`: **+1899 linhas** (M14-M23 stubs, PT-BR, bot catalog, scoreboard, etc.). A regressão do "please wait" pode estar enterrada nesse volume.
- `102a3be` adicionou `OnAddClient` hook no server + `wait_for_raw_server_udp()` + `kill gateway on UDP 27888` no mock. Binário TheRawServer.exe **está up-to-date** com esse commit (hook OnAddClient é instalado conforme log).
- Autotest spawna sua própria stack (mock + TheRawServer) — tentativas de pré-arranjar instâncias são anuladas pelo `restart_stack()` em `cmd_e2e`. Usar `--no-restart-servers` na próxima tentativa.
