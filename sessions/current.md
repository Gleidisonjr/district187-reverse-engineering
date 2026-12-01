# Session Handoff

## Estado atual (2026-12-01 09:58)
- **Agente:** Claude Code
- **Alvo ativo:** `targets/district-187/` (District 187 / S2 Rebirth — Motor Nativo LithTech Jupiter EX)
- **Último commit:** `27f5de5` — coverage CQ_ gaps closed, 99/326 (30.4%)
- **Branch:** `main` (sincronizado com origin — push confirmado `ff08ede..27f5de5`)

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

## ✅ Entregas desta sessão (1 commit, 2026-12-01 ~09:46–09:58)

| Commit | O que | Cobertura |
|--------|-------|-----------|
| `27f5de5` | 21 handlers CQ_ restantes + 4 fixes em `else:` de blocos `in()` | 77/326 → 99/326 (30.4%) |

**Detalhe dos 21 handlers adicionados:**
- `CQ_Login (0x110101)` + `CQ_MenaLogin (0x110151)` — variantes login via fix `else:` → `elif`
- `CQ_ChangeTeam (0x220311)` — fix `else:` → `elif` no bloco ChangeTeam/TeamSwap
- `CQ_ActiveItem (0x240121)` — fix ternário para `if pkt_id == PACKET_CQ_ACTIVE_ITEM:`
- `CQ_UsePointLucky (0x240908)` — fix verificação explícita no bloco LuckyShop
- NMatchup (8): SearchUser, ViewDetailInfo, ChangePassword, CompulsionAway, ChangeWeapon, ItemUse, DetailView
- NHangar (3): DeleteItem, ItemSend, MainSkinUse
- NGuild (4): KickClanner, ChangeClanMarkPreCheck, ChangeClanMark, ClanTogether
- NMessanger (1): MsgDelete

**Resultado: 0 CQ_ handlers descobertas via schema que não estejam cobertas.**

---

## Estado da Cobertura de Opcodes

| Métrica | Valor |
|---------|-------|
| Total opcodes no schema | 326 |
| Cobertos (pkt_id == X) | 99 |
| Cobertura % | 30.4% |
| CQ_ descobertas sem handler | **0** |
| Famílias SN_-only (impossível cobrir via handler scan) | 3 (NAchivement, NHosting, NInsperctor) |

---

## Estado dos Menus (após esta sessão)

| Menu | Status | Commit |
|------|--------|--------|
| M01–M10 | ✅ Funcional (Login/Lobby/Room/Match/Shop) | Fases 1–18 |
| M11 Scoreboard | ✅ Auto-emit + IPC round_end fix | `04baada` |
| M12 Chat | ✅ Whisper + Battle chat + WaitRoom + Radio | `ff08ede` |
| M13 Friends | ✅ Stub auto-push | `9aea9a1` |
| M14 MailBox | ✅ Completo (inbox + gift + refresh + delete) | `f2cc148` |
| M15 Clan | ✅ DB-backed (open/search/signup/kick/mark/together) | `ff08ede` |
| M16 Achievements | ✅ Funcional | `f122bb4` |
| M17 Tournament | ✅ Stub (list/update/progress) | `fe78e4b` |
| M18 QuickMatch | ✅ Funcional + DetailView | `27f5de5` |
| M19 Invite | ✅ Funcional | `9aea9a1` |
| M20 Advertise/Notice | ✅ Funcional | `f122bb4` |
| M21 MapEvent | ✅ Funcional | `f122bb4` |
| M22 UserRecord/NickChange | ✅ Funcional | `9aea9a1` |
| M23 CharCreate | ✅ Stub + CreateUser scene | `27f5de5` |
| M24 GM Inspector | ✅ Stub | `9aea9a1` |

**24/24 menus com algum nível de implementação.**

---

## Estado da Stack Local

| Componente | Estado |
|---|---|
| `TheRaw.exe` | Executável original LithTech + DXVK v3.1.1 |
| `TheRawServer.exe` | Build MSVC x86 — OnAddClient hook slot 15, bot cap 15, XP bridge |
| `scripts/d187-mock-server.py` | TCP 12000 — 24 menus, 99/326 opcodes, ~4100 linhas |
| `scripts/d187_dedicated_gateway.py` | UDP 27888 — NavMeshBotDirector + tier AI |
| `tests/` | **182 passed / 0 failed** — `pytest tests/` em ~52s |
| `.github/workflows/` | CI lint + unit + integration + nightly E2E |

---

## Tarefas Abertas (ver `sessions/task-queue.md`)

1. **UDP World-Entry bug** — Frida diagnóstico `CMissionMgr::StartGameAsClient` (PRIORIDADE MÁXIMA)
2. **Validar ferramentas Frida ao vivo** — `d187_frida_hud_mods.py`, etc.
3. **Primeira captura S2 Rebirth oficial** — servidor `179.61.147.154:13000`
4. **SN_ coverage push** — SN_ families só cobertas via build/emit, não via handler scan. Próxima fronteira é aumentar cobertura acima de 30% via handlers SN_ que o cliente envia de volta (ex: confirmações de round).
5. **M15 Clan completo** — NGuild_NOnline/Offline presence (0x360401/402) ainda não implementados

---

## Regra de Ouro ao Iniciar

1. Leia `sessions/task-queue.md` antes de qualquer trabalho.
2. Verifique `git log --oneline -10` para confirmar ponto de partida.
3. Nunca edite os mesmos arquivos de outro agente ativo em paralelo.
