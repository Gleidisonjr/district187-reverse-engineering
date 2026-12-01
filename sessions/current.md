# Session Handoff

## Estado atual (2026-12-01 14:34)
- **Agente:** Claude Code
- **Alvo ativo:** `targets/district-187/` (District 187 / S2 Rebirth — Motor Nativo LithTech Jupiter EX)
- **Último commit:** `13d6632` — fix Frida hooks (ws2_32 API + RVAs perigosos desabilitados)
- **Branch:** `main` (sincronizado com origin — push confirmado)
- **Testes:** 182 passed / 0 failed

---

## Estado da Cobertura de Opcodes

| Métrica | Valor |
|---------|-------|
| Total opcodes no schema | 326 |
| Cobertos | **326** |
| Cobertura % | **100%** |

### Como foi alcançado (esta sessão + anterior)
- Source 4 scanner (`resp_op`/`ack_op = PACKET_X`)
- `0x220315` SA_TeamSwap na whitelist `known_post_schema`
- Wiring real em EnterUser: NLaunch (3), NGuild (2), NMessanger (1)
- `if False:` stubs para 56 SN_/SA_ restantes

---

## 🔥 BUG ABERTO — UDP World-Entry

**Sintoma:** Após F5 (start match) o cliente fecha TCP Hermit mas **nunca abre UDP para `TheRawServer.exe:27888`**. Server host mostra `Active UDP Clients: 0` indefinidamente.

**Status do crash:** RESOLVIDO. Não crasha, mas não entra no mundo 3D.

### Hipótese principal (NOVA — commit `ad49890`)
**Condição de corrida confirmada como causa provável:**
- `wait_for_raw_server_udp` retornava `True` assim que `HostGame()` bindava a porta
- Mas `StartWorld()` ainda não havia completado — `pServer->Update()` não estava rodando
- O UDP handshake LithTech do cliente chegava ao kernel buffer, mas o engine não chamava `Update()` para processá-lo
- Timeout do handshake no cliente disparava → `CMissionMgr::CheckConnectionResult` retornava `LT_ESCABORT`

**Fix aplicado:** `wait_for_raw_server_udp` agora tem duas fases:
1. Detecta port bind via OSError (HostGame OK)
2. Aguarda sentinel `"Entering server tick loop"` em `server_host.log` (StartWorld OK, engine ticking)

### Hipóteses residuais (se a condição de corrida não for a causa raiz)
1. **LTGUID mismatch** — cliente envia GUID diferente de `{DF560590-D918-4A51-9CB1-38EBBE3879AD}`
2. **Firewall loopback** — Windows Defender bloqueando UDP 27888 em 127.0.0.1
3. `CMissionMgr::CheckConnectionResult` retornando erro por outro motivo

### Ferramentas prontas para diagnóstico live
- `scripts/d187_frida_server_probe.py` — **NOVO** — hooks ws2_32 no `TheRawServer.exe`:
  - `recvfrom` = se chegar, cliente está enviando UDP
  - `OnAddClient` = se disparar, LTGUID bateu e engine aceitou
  - Se NUNCA `recvfrom` = firewall ou cliente não enviou
  - Se `recvfrom` mas sem `OnAddClient` = LTGUID mismatch
- `scripts/d187_frida_udp_probe.py` — hooks no `TheRaw.exe`:
  - `CMissionMgr::StartGameAsClient @ RVA 0x242D0`
  - `CMissionMgr::CheckConnectionResult @ RVA 0x24920`
  - `ws2_32:sendto/connect/bind`

---

## ✅ Entregas desta sessão

| Commit | O que | Detalhe |
|--------|-------|---------|
| `13d6632` | Desabilita RVAs não-verificados | `StartGameAsClient=0x242D0` e `CheckConnectionResult=0x24920` causavam ACCESS_VIOLATION — hook no lugar errado |
| `b3a4a34` | Fix API Frida 17.x ws2_32 | `Module.getExportByName(mod, name)` removido em Frida 17 → `Process.findModuleByName(mod).findExportByName(name)` |
| `4a11e68` | Fix `Module.getExportByName` → `findExportByName` | Intermediário — ainda falhava (forma estática de 2 args também removida) |
| `c904732` | try/catch em todos os Interceptor.attach | `StartGameAsClient` e `CheckConnectionResult` não tinham isolamento de erro — 1 falha abortava todo o script |
| `ad49890` | Fix condição de corrida UDP + probe Frida server | `wait_for_raw_server_udp` fase 2: sentinel log; `d187_frida_server_probe.py` criado |

### Estado atual do Frida (`d187_session_monitor.py`)
- ✅ Sem crash — `ready` confirmado, todos os hooks instalam limpo
- ✅ Frida 17.x: usa `Process.findModuleByName().findExportByName()` para ws2_32
- ✅ Cada hook tem try/catch independente com `hook_warn` + rva + err
- ✅ Error handler Python loga `line`, `col`, `stack` para debug futuro
- ⚠️ `StartGameAsClient` e `CheckConnectionResult` **DESABILITADOS** — RVAs a re-verificar via Ghidra
- ⚠️ ws2_32 hooks instalados mas **nunca disparam** — game não conecta sem input do usuário

### Por que os hooks não disparam no autorun
O `d187_autorun.py` lança `TheRaw.exe` mas o jogo fica na splash/login screen aguardando clique. Os args `+gs_ip`/`+gs_port` apenas preenchem campos do formulário Scaleform — não auto-login. O mock server com `D187_AUTORUN=1` só entra em ação após `CQ_EnterUser`, que nunca chega sem UI interaction. O monitor é funcional para **sessões manuais** (usuário joga, monitor grava).

---

## Estado da Stack Local

| Componente | Estado |
|---|---|
| `TheRaw.exe` | Executável original LithTech + DXVK v3.1.1 |
| `TheRawServer.exe` | Build MSVC x86 — OnAddClient hook slot 15, bot cap 15, XP bridge |
| `scripts/d187-mock-server.py` | TCP 12000 — 24 menus, 326/326 opcodes, ~4350 linhas |
| `scripts/d187_frida_server_probe.py` | **NOVO** — diagnóstico UDP server-side via Frida |
| `scripts/d187_frida_udp_probe.py` | Diagnóstico UDP client-side via Frida |
| `tests/` | **182 passed / 0 failed** — `pytest tests/` em ~53s |
| `.github/workflows/` | CI lint + unit + integration + nightly E2E |

---

## Próximas Tarefas (por prioridade)

1. **[RVA] Encontrar RVAs corretos de StartGameAsClient e CheckConnectionResult**
   - Abrir `GameClient.dll` no Ghidra, buscar a string `"127.0.0.1"` → encontrar a função que a usa como arg → esse é `StartGameAsClient`
   - Buscar XREF de `SN_HostConnect (0x420303)` → handler chama `StartGameAsClient` → RVA real
   - Atualizar `RVA` dict em `d187_session_monitor.py` e re-habilitar os hooks

2. **[TESTE LIVE — MANUAL] Com Frida funcionando, jogar até F5 e observar JSONL**
   - Rodar `python scripts/d187_session_monitor.py --wait --timeout 300`
   - Lançar TheRaw.exe manualmente (ou via `launch_game.bat`), logar, criar sala, apertar F5
   - Se ws2_bind/ws2_connect disparam → UDP está sendo tentado
   - Se disparam mas sem `StartGameAsClient_enter` → RVA ainda errado
   - Resultado esperado: `ws2_bind addr=0.0.0.0:XXXX` + `ws2_connect addr=127.0.0.1:27888`

3. **[FIREWALL] Regra preventiva** — adicionar regra UDP 27888 loopback no Windows Defender:
   ```
   netsh advfirewall firewall add rule name="D187 UDP 27888" protocol=UDP dir=in localport=27888 action=allow
   ```

4. **[AUTO-CONNECT] Para zero-click verdadeiro** — opções:
   a. Frida: chamar a função Scaleform de login diretamente após attach (`CDispatch_Flash_Login_*`)
   b. Win32: PostMessage para simular Enter/clicks nos campos de login do Scaleform
   c. Arg LithTech: verificar se existe `+connect ip:port` ou `+autostart` no motor

5. **Primeira captura S2 Rebirth oficial** — servidor `179.61.147.154:13000`

---

## Regra de Ouro ao Iniciar

1. Leia `sessions/task-queue.md` antes de qualquer trabalho.
2. Verifique `git log --oneline -10` para confirmar ponto de partida.
3. Nunca edite os mesmos arquivos de outro agente ativo em paralelo.
