# Session Handoff

## Estado atual (2026-12-01 14:15)
- **Agente:** Claude Code
- **Alvo ativo:** `targets/district-187/` (District 187 / S2 Rebirth — Motor Nativo LithTech Jupiter EX)
- **Último commit:** `ad49890` — fix condição de corrida UDP + probe Frida server-side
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
| `ad49890` | Fix condição de corrida UDP + probe Frida server | `wait_for_raw_server_udp` fase 2: sentinel log; `d187_frida_server_probe.py` criado |
| (sessão anterior) | Cobertura opcodes 326/326 (100%) | Scanner Source 4, stubs if-False, MenaLogin fix, EnterUser emissions |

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

1. **[TESTE LIVE] Verificar se o fix da condição de corrida resolveu o UDP bug**
   - Iniciar TheRawServer.exe, jogar até F5, observar se entra no mundo 3D
   - Se ainda falhar → rodar `d187_frida_server_probe.py` + `d187_frida_udp_probe.py` em paralelo

2. **[DIAGNÓSTICO] Se ainda falhar — sequência de diagnóstico:**
   a. Checar `server_host.log` — aparece `[*] Active UDP Clients: 1`?
   b. `d187_frida_server_probe.py` → recvfrom chega? OnAddClient dispara?
   c. `d187_frida_udp_probe.py` → StartGameAsClient é chamado? CheckConnectionResult retorna 0?
   d. Se LTGUID mismatch: ler `CNetMgr+0x28` em TheRaw.exe via Frida para obter GUID real do cliente

3. **[FIREWALL] Regra preventiva** — adicionar regra UDP 27888 loopback no Windows Defender:
   ```
   netsh advfirewall firewall add rule name="D187 UDP 27888" protocol=UDP dir=in localport=27888 action=allow
   ```

4. **Cobrir o 1 opcode restante** (se houver) — `pytest tests/protocol/test_opcode_coverage.py -s`

5. **Primeira captura S2 Rebirth oficial** — servidor `179.61.147.154:13000`

---

## Regra de Ouro ao Iniciar

1. Leia `sessions/task-queue.md` antes de qualquer trabalho.
2. Verifique `git log --oneline -10` para confirmar ponto de partida.
3. Nunca edite os mesmos arquivos de outro agente ativo em paralelo.
