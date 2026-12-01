# Session Handoff

## Estado atual (2026-12-01 00:42)
- **Agente:** Claude Code (sessão longa, encerrada com ~500k ctx / $54)
- **Alvo ativo:** `targets/district-187/` (District 187 / S2 Rebirth — Motor Nativo LithTech Jupiter EX)
- **Último commit:** `5dd804a` — docs(d187): verify SN_HostConnect (0x420303) payload layout via static RE
- **Branch:** `main` (sincronizado com origin)

## 🔥 BUG ABERTO — Próximo foco

**Sintoma:** Após F5 (start match) o cliente fecha TCP Hermit mas **NUNCA abre UDP para `TheRawServer.exe:27888`**. Server host mostra `Active UDP Clients: 0` indefinidamente. Jogador não entra no mundo 3D.

**Status do crash:** RESOLVIDO (`a79dcb4` — cap `SN_BaseUserList` em 3 entries pra evitar overflow do buffer 1024B do handler `0x100CB7B0`). Não crasha mais, mas também não entra no jogo.

**Payload `SN_HostConnect` verificado via RE estático:** 100% CORRETO byte-a-byte (`5dd804a` + `notes/d187-sn-hostconnect-payload-format-fix.md`). Hipótese inicial refutada.

**4 hipóteses mapeadas pra próximo agente atacar:**
1. `CMissionMgr::CheckConnectionResult @ GameClient.dll 0x10024920` retornando `LT_ESCABORT` ou `eConnectAddress_Failed` — handshake UDP do engine LithTech
2. **LTGUID mismatch** entre `D187_ServerHost.exe` e o que o cliente negocia no UDP engine
3. **Race** — `LoadWorld` no `TheRawServer.exe` pode não ter liberado socket UDP quando cliente tenta conectar
4. Loopback firewall drop do UDP 27888

**Recomendação pro próximo agente:** usar Frida injection no nosso `TheRaw.exe` (ApexGuard foi removido do nosso cliente — pode injetar sem risco) pra hookar `CMissionMgr::StartGameAsClient @ 0x100242D0` e seguir o call stack até achar onde falha. Ver `scripts/d187_frida_combat_audio.py` como template.

## ✅ Entregas desta sessão (24 commits)

### Fase 22+ (menu quick-wins)
- `f122bb4` 5 menus auto-emit (Notice 0x221401, MapEvent 0x221501/2, Achievements 0x2A0101..3, Scoreboard 0x222214, QuickMatch 0x223101..13)

### Fase 21 (performance modernization suite — 6 agentes paralelos)
- `4b30919` DXVK tuning + shader warmup + priority tuner + ReShade + HD texture preloader + Win11 modern gaming stack

### Fase 20 (QA profissional — 5 agentes paralelos)
- `923890b` 149 testes pytest + CI/CD GitHub Actions + protocol coverage dashboard + pre-commit + CODEOWNERS

### Fase 19 (Frida runtime tools — 3 agentes paralelos)
- `d9be53c` HUD mods + Weapon live tuner + FMOD audio expansion
- `3d1cd73` Round-end scoreboard protocol + SN_Info field expansion + combat audio hook
- `5fc879a` Master blueprint de 26 menus

### Fase captura
- `92c3efa` + hotfixes Live capture pipeline (pktmon anti-cheat-safe + Hermit decoder)

### Fixes críticos
- `a2c4589` Smoke test battle packet order fix
- `a79dcb4` **F5 crash fix (BaseUserList cap=3)**
- `5dd804a` Doc SN_HostConnect payload layout verified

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
