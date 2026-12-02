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

## Causa raiz (ainda) NÃO identificada

As 3 hipóteses restantes, por prioridade:

### H1 — `CMissionMgr::StartGameAsClient` (`0x100242D0`) não é invocado
Handler `0x10138EE0` recebe `SN_HostConnect` (confirmado via smoke test), mas talvez o `call CMissionMgr::StartGameAsClient` em `0x10139057` esteja atrás de um guard que falha silenciosamente. **Teste decisivo:** Frida `Interceptor.attach(0x100242D0)` em TheRaw.exe durante o F5 real do autotest.

### H2 — LTGUID mismatch entre cliente e servidor
O servidor usa LTGUID autêntico `{DF560590-D918-4A51-9CB1-38EBBE3879AD}` (extraído de `CNetMgr+0x28`). Se o binário `TheRaw.exe` tiver outro GUID gravado estático, o handshake UDP falha antes de `OnAddClient`. **Teste:** grep do GUID nos 2 binários.

### H3 — Firewall / Windows Defender bloqueia loopback UDP a TheRaw.exe
Nenhuma regra de firewall `TheRaw*`/`27888` existe. Windows normalmente libera loopback mas há casos edge com apps antigos. **Teste:** `New-NetFirewallRule -Direction Outbound -Program "TheRaw.exe" -Action Allow` + rerun.

## Próxima sessão — Plano de execução (ordem exata, zero input)

1. **Matar instâncias antigas**: `Stop-Process -Name TheRawServer,TheRaw`; limpar PIDs python órfãos por ID (não por nome).
2. **Instrumentar TheRawServer com stdout → log** (patch temporário em `d187_autotest.py` linha 322-326: trocar `stdout=subprocess.DEVNULL` por `stdout=open('sessions/theraw_live.log','wb')`).
3. **Rodar `python scripts/d187_autotest.py e2e --map Arrival --ingame-seconds 90 --frida`** com log live habilitado.
4. **Grep `sessions/theraw_live.log`** por `OnAddClient|KickClient|[Engine] UDP`:
   - **Se `OnAddClient` aparece:** H3 (firewall) ou pós-handshake UDP fail (dropped packet, GameServer rejection).
   - **Se `[Engine] UDP: Rejected client`:** H2 (LTGUID mismatch confirmado).
   - **Se NADA aparece:** H1 (cliente nem tentou handshake). Partir para Frida trace do handler `0x10138EE0`.
5. **Se H1 confirmado**, criar script Frida minimal (`scripts/d187_frida_hostconnect_trace.py`) baseado em `d187_frida_combat_audio.py`: hookar `GameClient.dll+0x10138EE0` (SN_HostConnect handler) e `GameClient.dll+0x100242D0` (StartGameAsClient) com log em arquivo, para capturar os argumentos exatos vs o que o payload entrega.

## Stack state atual (12:58)

| Componente | Estado | PID/Porta |
|---|---|---|
| TheRawServer.exe (direct test) | ✅ Alive, UDP 27888 bound | PID 20856 |
| mock server | ❌ Caído (autotest matou) | — |
| TheRaw.exe (cliente) | ❌ Morto pelo autotest após 60s | — |

## Commits desta sessão autônoma
- Nenhum ainda — apenas diagnóstico. Fix pendente até identificar a causa raiz entre H1/H2/H3.

## Notas forenses
- Diff `a2c4589..HEAD` em `d187-mock-server.py`: **+1899 linhas** (M14-M23 stubs, PT-BR, bot catalog, scoreboard, etc.). A regressão do "please wait" pode estar enterrada nesse volume.
- `102a3be` adicionou `OnAddClient` hook no server + `wait_for_raw_server_udp()` + `kill gateway on UDP 27888` no mock. Binário TheRawServer.exe **está up-to-date** com esse commit (hook OnAddClient é instalado conforme log).
- Autotest spawna sua própria stack (mock + TheRawServer) — tentativas de pré-arranjar instâncias são anuladas pelo `restart_stack()` em `cmd_e2e`. Usar `--no-restart-servers` na próxima tentativa.
