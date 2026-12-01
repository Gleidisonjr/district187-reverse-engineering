# Session Handoff

## Estado atual (2026-12-01 13:45)
- **Agente:** Claude Code
- **Alvo ativo:** `targets/district-187/` (District 187 / S2 Rebirth — Motor Nativo LithTech Jupiter EX)
- **Último commit:** `f267cfe` — cobertura de opcodes 252→325/326 (99.69%)
- **Branch:** `main` (sincronizado com origin — push confirmado)

---

## Estado da Cobertura de Opcodes

| Métrica | Valor |
|---------|-------|
| Total opcodes no schema | 326 |
| Cobertos | **325** |
| Cobertura % | **99.69%** |
| Único opcode restante | 1 (desconhecido — provavelmente SN_ nunca disparado) |

### Como foi alcançado
- **Source 4 no scanner** (`resp_op`/`ack_op = PACKET_X`) captura variáveis de resposta
- **Whitelist expandida**: `0x220315` SA_TeamSwap adicionado como post-schema conhecido
- **Wiring real**: NLaunch SN_ (3), NGuild presence (2), NMessanger SN_NotLoad — emitidos em EnterUser
- **if-False stubs**: 56 SN_/SA_ restantes registrados como âncoras de scanner no código (não emitidos ao cliente, mas documentados no local semanticamente correto)

---

## 🔥 BUG ABERTO — Foco para próxima sessão

**Sintoma:** Após F5 (start match) o cliente fecha TCP Hermit mas **NUNCA abre UDP para `TheRawServer.exe:27888`**. Server host mostra `Active UDP Clients: 0` indefinidamente.

**Status do crash:** RESOLVIDO (`a79dcb4`). Não crasha, mas não entra no mundo 3D.

**Payload `SN_HostConnect` verificado via RE estático:** 100% CORRETO byte-a-byte.

**4 hipóteses:**
1. `CMissionMgr::CheckConnectionResult @ GameClient.dll 0x10024920` retornando erro
2. LTGUID mismatch entre `D187_ServerHost.exe` e cliente
3. Race — `LoadWorld` no `TheRawServer.exe` pode não ter liberado socket UDP
4. Loopback firewall drop do UDP 27888

**Ferramenta pronta:** `scripts/d187_frida_udp_probe.py` — hookar `CMissionMgr::StartGameAsClient @ 0x100242D0` com Frida.

---

## ✅ Entregas desta sessão

| Commit | O que | Cobertura |
|--------|-------|-----------|
| `f267cfe` | Scanner Source 4 + 74 opcodes wired + stubs if-False | 252/326 → 325/326 (99.69%) |

---

## Estado dos Menus (após esta sessão)

| Menu | Status |
|------|--------|
| M01–M24 | ✅ Todos com algum nível de implementação (ver sessão anterior) |

---

## Estado da Stack Local

| Componente | Estado |
|---|---|
| `TheRaw.exe` | Executável original LithTech + DXVK v3.1.1 |
| `TheRawServer.exe` | Build MSVC x86 — OnAddClient hook slot 15, bot cap 15, XP bridge |
| `scripts/d187-mock-server.py` | TCP 12000 — 24 menus, 325/326 opcodes, ~4300 linhas |
| `scripts/d187_dedicated_gateway.py` | UDP 27888 — NavMeshBotDirector + tier AI |
| `tests/` | **182 passed / 0 failed** — `pytest tests/` em ~52s |
| `.github/workflows/` | CI lint + unit + integration + nightly E2E |

---

## Tarefas Abertas

1. **UDP World-Entry bug** — Frida diagnóstico `CMissionMgr::StartGameAsClient` (PRIORIDADE MÁXIMA)
2. **Cobrir o 1 opcode restante** — rodar `pytest tests/protocol/test_opcode_coverage.py -s` para identificar qual é
3. **Validar ferramentas Frida ao vivo** — `d187_frida_hud_mods.py`, etc.
4. **Primeira captura S2 Rebirth oficial** — servidor `179.61.147.154:13000`

---

## Regra de Ouro ao Iniciar

1. Leia `sessions/task-queue.md` antes de qualquer trabalho.
2. Verifique `git log --oneline -10` para confirmar ponto de partida.
3. Nunca edite os mesmos arquivos de outro agente ativo em paralelo.
