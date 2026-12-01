# Session Handoff

## Estado atual (2026-12-01 09:20)
- **Agente:** Claude Code
- **Alvo ativo:** `targets/district-187/` (District 187 / S2 Rebirth — Motor Nativo LithTech Jupiter EX)
- **Último commit:** `fe78e4b` — M17 Tournament stub pushed para origin/main
- **Branch:** `main` (sincronizado com origin — push confirmado `d3276a5..fe78e4b`)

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

## ✅ Entregas desta sessão (4 commits, 2026-12-01 ~09:00–09:20)

| Commit | O que | Cobertura |
|--------|-------|-----------|
| `04baada` | M09 LuckyShop (14 opc) + M08 RandomBox (3) + M12 Whisper (2) + M11 auto-emit fix | 8.59% → 12.27% |
| `f2cc148` | M14 MailBox full (17 opc): SN_Mail welcome, SN_Gift, CQ_ReadTag/Refresh/GiftDelete | → 13.50% |
| `2af7b75` | M15 Clan stub: 10 handlers NGuild (NInit/NFactory/NData/NUpdate) | → 16.56% |
| `fe78e4b` | M17 Tournament stub: 4 CQ handlers NTournament::NGame | → 17.79% |

**Cobertura total acumulada:** 28 → 58 opcodes (+30, de 8.59% para 17.79%)

---

## Estado dos Menus (após esta sessão)

| Menu | Status | Commit |
|------|--------|--------|
| M01–M10 | ✅ Funcional (Login/Lobby/Room/Match/Shop) | Fases 1–18 |
| M11 Scoreboard | ✅ Auto-emit + IPC round_end fix | `04baada` |
| M12 Chat | 🟡 Parcial (Whisper implementado; battle chat não) | `04baada` |
| M13 Friends | ✅ Stub auto-push | `9aea9a1` |
| M14 MailBox | ✅ Completo (inbox + gift + refresh + delete) | `f2cc148` |
| M15 Clan | 🟡 Stub (open/search/signup/name-change) | `2af7b75` |
| M16 Achievements | ✅ Funcional | `f122bb4` |
| M17 Tournament | 🟡 Stub (list/update/progress) | `fe78e4b` |
| M18 QuickMatch | ✅ Funcional | `f122bb4` |
| M19 Invite | ✅ Funcional | `9aea9a1` |
| M20 Advertise/Notice | ✅ Funcional | `f122bb4` |
| M21 MapEvent | ✅ Funcional | `f122bb4` |
| M22 UserRecord/NickChange | ✅ Funcional | `9aea9a1` |
| M23 CharCreate | ✅ Stub | `9aea9a1` |
| M24 GM Inspector | ✅ Stub | `9aea9a1` |

**22/24 menus com algum nível de implementação.**

---

## Zero-Handler Families Restantes (indetectáveis via handler scan)

| Família | Motivo |
|---------|--------|
| `NAchivement` | 3 opcodes, todos SN_ (server→client push) |
| `NHosting` | 7 opcodes, todos SN_ — incluem 0x420303/420310 que já usamos como SN_ |
| `NInsperctor` | Schema usa 0x510101/510203; nossa impl usa 0x380101/380201 (RE direto) |

---

## Estado da Stack Local

| Componente | Estado |
|---|---|
| `TheRaw.exe` | Executável original LithTech + DXVK v3.1.1 |
| `TheRawServer.exe` | Build MSVC x86 — OnAddClient hook slot 15, bot cap 15, XP bridge |
| `scripts/d187-mock-server.py` | TCP 12000 — 22 menus, 58/326 opcodes, ~3900 linhas |
| `scripts/d187_dedicated_gateway.py` | UDP 27888 — NavMeshBotDirector + tier AI |
| `tests/` | **150 passed / 0 failed** — `pytest tests/` em ~68s |
| `.github/workflows/` | CI lint + unit + integration + nightly E2E |

---

## Tarefas Abertas (ver `sessions/task-queue.md`)

1. **UDP World-Entry bug** — Frida diagnóstico `CMissionMgr::StartGameAsClient` (PRIORIDADE MÁXIMA)
2. **PT-BR String Repack + Tier Icons no HUD**
3. **Validar ferramentas Frida ao vivo** — `d187_frida_hud_mods.py`, etc.
4. **Primeira captura S2 Rebirth oficial** — servidor `179.61.147.154:13000`
5. **M15 Clan full** — adicionar tabelas `clans`/`clan_members` em SQLite
6. **M12 battle chat** — `NN_BattleTeam (0x220507)`, `NN_BattleAll (0x220509)`

---

## Regra de Ouro ao Iniciar

1. Leia `sessions/task-queue.md` antes de qualquer trabalho.
2. Verifique `git log --oneline -10` para confirmar ponto de partida.
3. Nunca edite os mesmos arquivos de outro agente ativo em paralelo.
