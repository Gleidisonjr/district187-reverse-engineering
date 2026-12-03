# Session Handoff — 2026-12-02 final

## 🏆 JOGO JOGÁVEL — confirmado 2/2 runs consecutivas (22/22 + 16/16 screenshots únicas)

**Último commit:** `d80ff47` — `fix(render): engine-side state force — game FINALLY playable`

### Como rodar
```
launch_game.bat
```
→ login (Dopamine1 / 1234) → Lobby → Create Room → F5

O watcher `scripts/d187_render_unlock_watcher.py` roda em background minimizado, detecta `packet ID 11` em `sessions/theraw_play.log` (sinal de que F5 disparou e UDP começou), e chama `d187_frida_force_ingame_state.py --auto --probe-only`.

### Causa raiz final (TheRaw.exe + GameClient.dll, LithTech Jupiter EX)
Engine entra em partida corretamente (UDP streaming, player spawned, viewmodel pronto) mas `CInGameLoadingHandler::Update @ 0x1016D520` tem 6 gates de dismiss:
1. `CGameClientShell::m_bInWorld` em `[0x10548860]+0x798 == 1`
2. `ClientConnectionMgr` async-queue vazia
3. `ClientConnectionMgr::GetState() == 0xB (InWorld)`
4. `HUD::CUserInfo::GetMyInfo() != NULL`
5. `g_pPlayerMgr->m_ePlayerState != 0`
6. `g_pPlayerMgr->m_pMoveMgr->m_pCharFX != NULL`

Sem todos os 6, o overlay de loading Scaleform fica persistente bloqueando render 3D. Forçar os 3 estados centrais via Frida dispara o auto-dismiss nativo.

### Fix aplicado — write direto na memória engine
Via `d187_frida_force_ingame_state.py --auto --probe-only`:
```python
[0x10548860]+0x798 := 1          # m_bInWorld
[0x10516990]+0x50  := 0xB         # ClientConnectionMgr.state = InWorld
ChangeScene(12)                   # CSceneMgr @ 0x1004B8A0
```

## Journey desta sessão (12 commits)

### Fase 1 — "please wait" hang (14:00)
- `df4eb37`→`4c20647`: descoberto que `self.sock.sendall(combined)` bypassava `send_pkt()` → todos os 4 pacotes F5 iam com `seq=0`; TheRaw.exe drop por seq não-monotônica (Fase 14).
- Fix: `send_pkt()` individual + reorder BattleStart → [200ms] → HostConnect

### Fase 2 — autoplay interferia
- `5db98a8`: autoplay opt-in; cliques automáticos regrediam o round. Rodar sem `--autoplay` passa 14/14 checks.

### Fase 3 — renderer travado (overlay Scaleform)
- `bd82693`: primeiro fix tentou `LoadingDialog_Close` dispatcher — funcionou 1/3 runs (race)
- `7d96811`: loop 10× — ainda race
- `d80ff47`: **SOLUÇÃO** via 5 agentes paralelos → engine-side state force

## Entregas secundárias dos 5 agentes paralelos
- `notes/d187-client-gamestate-machine.md` — 6 gates do dismiss + 3 singletons mapeados
- `notes/d187-flash-movie-lifecycle.md` — overlay é uint16 em `[0x10515E38+0x180]`, não GFx movie
- `notes/d187-flash-dispatcher-candidates.md` — 50 Flash dispatchers rankeados
- `notes/d187-loading-swf-analysis.md` — Interface/Flash/Menu.gfx, `LoadingDialog` + `LoadingScenes`, PureMVC
- `notes/d187-sn-battleinfo-and-mapid-routing.md` — bug separado: `CQ_CreateRoom` serializer não propaga UI dropdown (sempre envia `map_id=20032`)
- `scripts/d187_frida_force_ingame_state.py` — ferramenta principal
- `scripts/d187_frida_flash_lifecycle.py` — probe do overlay state
- `scripts/analyze_ingame_dispatchers.py` — reusável ranker RTTI
- `targets/district-187/data/ingame_dispatcher_candidates.json` — ranking completo

## Bug conhecido residual
**Mapa errado quando usuário seleciona na UI**: `CQ_CreateRoom` serializer (VA `0x10131F70`) do cliente não propaga seleção do dropdown — sempre envia `map_id=20032` (DeadWood1). Workaround atual: default Arrival sempre carrega. Fix requer patch client-side em `patch_gameclient_createroom.py`. Detalhes em `notes/d187-sn-battleinfo-and-mapid-routing.md`.

## Stack state final
| Componente | Estado |
|---|---|
| Mock server (`scripts/d187-mock-server.py`) | ✅ F5 dispatch correto (seq-ordered) |
| TheRawServer (UDP 27888) | ✅ Native, OnAddClient hook firing |
| TheRaw.exe cliente (DXVK d3d9) | ✅ 3D render ativo após watcher |
| Watcher (background) | ✅ Auto-dispara via launch_game.bat |
| Autotest E2E | ✅ 14/14 PASS consistente |
