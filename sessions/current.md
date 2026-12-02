# Session Handoff

## 🆕 Update 16:05 — LoadingDialog_Close resolveu em 1 run, falhou em outra (não-determinístico)

### Status real do jogo
- **Run `20261202-155424`:** 23/23 screenshots in-game únicas em bytes E **visualmente mostram jogo em 3D** (shield QueenTime watermark + arma XM177 1ª pessoa + HUD + minimapa)
- **Run `20261202-160108`:** 16/16 screenshots únicas em bytes MAS visualmente mostram "YÜKLENIYOR" (loading)

Mesma invocação Frida (`LoadingDialog_Close` em `GameClient.dll+0xE5F20`), mesmo fluxo autotest — 1 OK, 1 não. Race condition de timing: o force precisa ser depois do Flash ter carregado completamente a cena ingame.

### Fix stack commitado (`bd82693`)
- `scripts/d187_frida_force_loadcomplete.py`: RPC multi-dispatcher via Frida
- `scripts/d187_render_unlock_watcher.py`: watcher em background polla `theraw_play.log` por `packet ID 11` e dispara Frida
- `scripts/d187_play.py`: standalone launcher one-shot
- `launch_game.bat`: starts watcher em bg; TheRawServer stdout → `sessions/theraw_play.log`

### Próximo passo (próximo wake)
Fazer o watcher **retentar** a cada 5s até screenshot mudar visualmente, OU testar `Dev_RoomScene_ReadyBtnClick` (0x1011B4F0) que pode ser o dispatcher correto pra iniciar o round em modo dev.

## 🏆 Update 15:17 — BREAKTHROUGH no bug de renderer travado

**Descoberta chave:** Game entra "in_world" internamente (14/14 checks via Frida memory probes
passam), mas o renderer fica preso numa tela de loading Scaleform/Flash ("YÜKLENIYOR" ou
"OYUNA BASLA" dependendo do run).

**Primeiro dispatcher achado:** `CDispatch_Flash_LoadComplete::Dispatch()` @ `GameClient.dll+0xD7730`

**Teste via `d187_frida_force_loadcomplete.py`:**
- Autotest run `20261202-151414`
- Force fire da função às +21s in-game
- Screenshots mudaram de 809735B (stuck) → 1251018B (unlocked) ← prova que renderer destravou
- **Mas voltou pro menu principal (CHRIS character select)**, não entrou no match 3D
- Significa: LoadComplete é "fechar loading dialog e voltar pra cena anterior", não "entrar no match"

**Candidatos corretos identificados (próxima sessão):**
- `CDispatch_Flash_LoadingDialog_Close@@` @ string VA `0x104FCC84`
- `CDispatch_Flash_InGame_GuideMessage_EventComplete@@` @ `0x104FBC1C`
- `CDispatch_Flash_Dev_RoomScene_ReadyBtnClick@@` @ `0x104F3210`
- `CDispatch_Flash_InGameExit@@` @ `0x104FBCC8`
- `CDispatch_Flash_InGame_Result_Open@@` @ `0x104FBC94`

Esses têm `@@` suffix = **nomes MSVC RTTI mangled**. Pra achar o endereço da função
`Dispatch()` real precisa walk na cadeia: `TypeDescriptor` (em `.data`) → `COL` → `vftable`
→ slot 0 do vftable. Já mapeei que `TypeDescriptor` de LoadingDialog_Close tá em VA
`0x104FCC78` com 2 referências em `.rdata` (COLs), uma delas em `0x104D91C0`.

## Status jogabilidade real
- Login ✅
- Lobby ✅
- F5 ✅
- Server-side spawn ✅
- UDP streaming ✅
- Render visual 3D ❌ (travado em loading screen Flash)

Pra o jogo ser 100% jogável visualmente, falta descobrir qual Flash dispatcher transita
do loading dialog pra scene do match in-game.

---

## 🏆 Estado anterior (2026-12-02 14:02) — "Please wait" hang RESOLVIDO

- **Branch:** `main` | **Último commit:** `4c20647`
- **Autotest E2E:** `"passed": true` — **14/14 checks PASS** — `in_world=true`, `respawn_triggered=true`, `client_udp_updates_streaming=true`

## 🎯 Causa raiz (dupla) identificada e corrigida

### Bug 1 — Sequence number violado (seq=0 em todos os 4 pacotes F5)
O código original fazia:
```python
combined = b"".join(p for _n, p in pkts)
self.sock.sendall(combined)   # ← BYPASSA send_pkt() completamente
```

`send_pkt()` é onde o `self.send_seq` incrementa e injeta o seq no header Hermit (offset +4 BE). Ao pular essa função, **todos os 4 pacotes F5 saíam com seq=0**, enquanto `self.send_seq` já estava em ~50+ pelas respostas de login (`SA_Login`, `SN_UserInfo`, `SN_ItemList`, `SN_LockEnd`, etc).

Per Fase 14 (CLAUDE.md), `Hermit::Session::Waiter::TCP @ 0x0050BB10` em `TheRaw.exe` **exige sequence monotonicamente crescente**. Pacotes com seq ≤ último seen são **silenciosamente descartados**.

### Bug 2 — Ordem errada (HostConnect antes da transição de cena)
Mesmo com seq corrigido, o `SN_HostConnect (0x420303)` era enviado primeiro no batch. O cliente estava em **Scene[3] (Bekleme Odası / WaitRoom)**, cuja dispatch table não roteia `0x420303` para o handler `0x10138EE0`. Resultado: handler nunca invocado (confirmado via Frida probe — 0 eventos `enter` em 60s).

`SN_BattleStart (0x420310)` é o pacote que dispara a transição de cena para a scene de combate (que registra `0x420303`). Precisa vir **antes**.

## ✅ Fix aplicado em `scripts/d187-mock-server.py` (commit `4c20647`)
```python
self.send_pkt(build_battle_start_hermit(...), pause=0.05)
self.send_pkt(build_base_room_info_hermit(...), pause=0.05)
self.send_pkt(build_base_user_list_hermit(...), pause=0.20)
self.send_pkt(build_host_connect_hermit(...), pause=0.02)  # ← depois do 200ms de settle da cena
```

- ✅ `send_pkt()` incrementa `self.send_seq` corretamente
- ✅ `BattleStart` primeiro → transição de cena → `HostConnect` chega na cena certa
- ✅ Delay total ~400ms entre primeiro BattleStart e HostConnect

## 📊 Métricas do E2E (run `20261202-140050-e2e`)
```
"passed": true
"in_world": true
"respawn_triggered": true
"client_udp_updates_streaming": true
"client_viewmodel_ready": true
"client_camera_eye_socket_ok": true
"net_client_data_populated": true
"player_model_synced": true
"weapon_world_model_synced": true
"equip_mgr_populated": true
"crc_ok": true
```

## Commits desta jornada (Dec 2)
- `12b61cf` — docs: diagnóstico inicial com 3 hipóteses
- `5f40548` — diag(autotest): capture TheRawServer stdout + H1 confirmada
- `edc8a02` — diag(frida): handler 0x10138EE0 nunca invocado — issue de dispatch
- **`4c20647` — fix(mock-server): F5 battle dispatch — seq via send_pkt() + reorder — ✨ 14/14 PASS**

## Próximos passos (opcional — stack está OK agora)

1. **Reativar bots** (desativados em `ba9dad5`): descomentar o sistema em `scripts/d187-mock-server.py` agora que o fluxo está estável.
2. **Smoke test update**: atualizar `scripts/test_client_handshake_smoke.py` para o novo fluxo de F5 (verificar nova ordem e seq).
3. **Online/Tailscale**: validar que o mesmo fix funciona no modo online (host externo via Tailscale).
4. **Commits residuais** para investigar: `102a3be` (adicionou OnAddClient hook + wait_for_raw_server_udp) é provavelmente onde o `sock.sendall(combined)` bypass se originou — a4ba7666 anterior pode ter o código correto.

## Stack state final
| Componente | Estado |
|---|---|
| `TheRaw.exe` cliente | ✅ Entra em 3D, UDP streaming ativo |
| `TheRawServer.exe` | ✅ UDP 27888 bind + OnAddClient hook fires |
| `d187-mock-server.py` | ✅ F5 dispatch fixed (commit 4c20647) |
| `d187_autotest.py` | ✅ 14/14 PASS |

## Notas forenses finais

A regressão do "please wait" foi provavelmente introduzida em `102a3be` (`fix(d187): add OnAddClient hook + UDP gate + printf->LogLine migration`), que mudou o F5 dispatch de `send_pkt` individual para `sock.sendall(combined)`. A motivação na época (comentário no código) era "coalesce into one TCP segment to defeat Nagle-like per-send gaps", mas essa otimização **quebrou a sequência Hermit**. O fix mantém o `pause=0.20` entre UserList e HostConnect para dar o tempo de transição de cena (equivalente ao Nagle fix original, mas via `pause` do `send_pkt` em vez de coalescência TCP).
