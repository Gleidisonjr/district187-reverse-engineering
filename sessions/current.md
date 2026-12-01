# Session Handoff

## Estado atual
- **Agente:** Claude Code
- **Alvo ativo:** `targets/district-187/` (District 187 / S2 Rebirth — Motor Nativo LithTech Jupiter EX)
- **Timestamp:** 2026-12-01 00:00 (sincronizado com git)
- **Último commit:** `a2c4589` — fix(smoke-test): update battle packet order (SN_HostConnect first for CMissionMgr init)
- **Branch:** `main` (local == origin/main, 0 commits de diferença)

---

## Fases Concluídas (histórico completo)

| Fase | Commit | Entrega |
|------|--------|---------|
| 1–13 | (ver `projects/now.md`) | Handshake, DXVK, login → lobby → sala → 3D |
| 14–17 | — | Native server host, 26 mapas, inventory, armas 3D |
| 18 | `f4eb31d` | FMOD audio + equip ao vivo AK47/M4a1 Gold (17/17 PASS) |
| 19 | `3d1cd73` | Room Info real, scoreboard, Frida combat audio |
| Frida tools | `d9be53c` | Audio expansion, weapon tuner, HUD mods |
| 20 | `f122bb4` + `92c3efa` | 5 menus + live capture pipeline |
| 20 blueprint | `5fc879a` | Master menu audit (26 cenas) |
| 21 | `4b30919` + `7358174` | Perf suite + Bot PvE via Create Room |
| Pós-21 | `b385207`→`a2c4589` | Bot AI tier, XP bridge, QA 149 testes, bot cap 15, smoke fix |

---

## Estado da Stack Local

| Componente | Estado |
|---|---|
| `TheRaw.exe` | Executável original LithTech + DXVK v3.1.1 |
| `TheRawServer.exe` | Build MSVC x86 — bot cap 15, mirror cluster, XP bridge |
| `scripts/d187-mock-server.py` | TCP 12000 — 13 menus funcionais, Room Info real, scoreboard |
| `scripts/d187_dedicated_gateway.py` | UDP 27888 — NavMeshBotDirector + tier AI |
| `scripts/d187_xp_bridge.py` | XP/kills/deaths/headshots → `s2rebirth.db` |
| `tests/` | 149 passed / 0 failed — `pytest tests/` em 54s |
| `.github/workflows/` | CI lint + unit matrix + integration + nightly E2E |

---

## Tarefas Abertas (ver `sessions/task-queue.md`)

1. **Menus Phase 20 restantes** — Friends, MailBox, Clan, Tournament, Invite, Advertise, UserRecord, CharCreate, Inspector
2. **PT-BR String Repack + Tier Icons no HUD** — deferred do commit `4432099`
3. **Validar ferramentas Frida ao vivo** — `d187_frida_hud_mods.py`, `d187_frida_weapon_tuner.py`, `d187_frida_audio_expansion.py`
4. **Primeira captura S2 Rebirth oficial** — `d187_live_capture.bat` pronto, precisa de sessão real

---

## Regra de Ouro ao Iniciar

1. Leia `sessions/task-queue.md` antes de qualquer trabalho.
2. Verifique `git log --oneline -10` para confirmar ponto de partida.
3. Nunca edite os mesmos arquivos de outro agente ativo em paralelo (ver `sessions/protocol.md`).

---

## Coordenação Multi-Agente

| Arquivo | Propósito |
|---|---|
| [`sessions/protocol.md`](sessions/protocol.md) | Regras de trabalho conjunto, ownership de arquivos |
| [`sessions/task-queue.md`](sessions/task-queue.md) | Fila de tarefas com estado OPEN/DOING/DONE |
| [`sessions/agent-claude.md`](sessions/agent-claude.md) | Estado atual do Claude Code |
| [`sessions/agent-agy.md`](sessions/agent-agy.md) | Estado atual do Antigravity |
