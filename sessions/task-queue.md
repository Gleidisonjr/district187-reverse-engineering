# Task Queue — District 187 RE

> Atualizado por qualquer agente ao mover tarefas de estado.  
> Formato: `[OPEN]` → `[DOING:agente]` → `[DONE]`
>
> **Última sincronização:** 2026-12-01 09:00 (git `286d927`)

---

## Tarefas Abertas

### [OPEN] Validar ferramentas Frida em sessão ao vivo
- **Contexto:** `d187_frida_hud_mods.py`, `d187_frida_weapon_tuner.py`, `d187_frida_audio_expansion.py` passaram apenas em validação estática (`ast.parse + --help`). Runtime requer sessão `TheRaw.exe` ativa.
- **Arquivos:** `scripts/d187_frida_hud_mods.py`, `scripts/d187_frida_weapon_tuner.py`, `scripts/d187_frida_audio_expansion.py`.

### [OPEN] Primeira captura ao vivo no servidor S2 Rebirth oficial
- **Contexto:** Pipeline `d187_live_capture.bat` + `d187_decrypt_pcap.py` pronto. Precisa de sessão real em `179.61.147.154:13000` para capturar opcodes zero-handler (NGuild 66, NMessanger 23, NMailBox 17, NTournament 15).
- **Referência:** `notes/d187-live-capture-and-hermit-decryption-pipeline.md`.

### [OPEN] UDP World-Entry — Frida diagnóstico CMissionMgr
- **Contexto:** `SN_HostConnect` payload confirmado correto. TheRaw.exe não abre UDP para 127.0.0.1:27888 pós-F5. Ferramenta pronta: `scripts/d187_frida_udp_probe.py` (commit `2156b0e`). Requer `TheRaw.exe` ativo + Frida attach.
- **Hipóteses (prioridade):** (1) `CMissionMgr::CheckConnectionResult` retornando erro, (2) LTGUID mismatch, (3) race condition LoadWorld, (4) Firewall UDP loopback.
- **Arquivos:** `scripts/d187_frida_udp_probe.py`, `notes/d187-sn-hostconnect-payload-format-fix.md`.

### [OPEN] UI em inglês — validar no jogo ao vivo
- **Contexto:** `StringDatabase/TheRaw.Strdb00p` substituído por versão English (commit não rastreável — client-rebirth/ gitignored). `GlobalUI_strGameLobby=Game Lobby` + `GlobalUI_strWattingRoom=Waiting Room` confirmados no source. Precisa de sessão visual para confirmar que o switch funcionou.
- **Referência:** `notes/d187-english-localization-and-startup-cleanup.md`.

### [OPEN] Arte customizada no login screen
- **Contexto:** Logos de startup substituídos por DDS transparentes (startup agora mostra tela preta limpa). `Logo_I6.dds` (1024×1024 DXT5) é o canvas do fundo de login — substituir por arte personalizada.
- **Como:** `texconv -f DXT5 arte.png` → substituir `Interface/Flash/Logo_I6.dds`.
- **Referência:** `notes/d187-english-localization-and-startup-cleanup.md`.

---

## Concluídas (2026-12-01)

### [DONE] M15 Clan + M17 Tournament
- **Concluído por:** `claude` (sessão anterior — verificado em 2026-12-01 09:40)
- **Resultado:** M15 Clan: 10 handlers CQ_ NGuild (open/close/search/check-name/signup-list/signup/accept/delete/change-name-pre/change-name) + DB-backed (`clans`, `clan_members`, `clan_signups` tables em `s2rebirth.db`). M17 Tournament: 4 handlers CQ_ NTournament (list/update/progress-list/progress). Ambos em `d187-mock-server.py` linhas ~3285–3385.

### [DONE] Framework de Automação Offline — testes + validador + Makefile
- **Concluído por:** `claude` (2026-12-01 ~09:50)
- **Resultado:** `tests/unit/test_ptbr_strdb.py` (13 testes SKDB v2 parsing/round-trip/PT-BR content), `tests/unit/test_tier_badges.py` (11 testes _TIER_BADGE dict + nick injection), `scripts/d187_validate_offline.py` (12 checks offline: schema, cobertura, strdb, badges, NHosting, deploy round-trip; flags `--verbose`/`--json`), Makefile target `validate`, NHosting CQ_CanHostSyn handler (0x420201→0x420202) adicionado ao mock server, cobertura de opcodes expandida para incluir `build_hermit_packet()` server-push emissions.

### [DONE] PT-BR String Repack + Tier Icons no HUD
- **Concluído por:** `claude` (2026-12-01 09:40)
- **Resultado:** `scripts/d187_deploy_ptbr.py` — lê Turkey strDB (3525 strings), aplica 2651 traduções PT-BR do localization_map (UI=85%, GlobalUI=79%, GAME=89%, HUD=86%), rebuild SKDB v2 bit-exact, faz backup automático e deploya em `Game/StringDatabase/Turkey/TheRaw.Strdb00p`. Tier badges injetados nos nicks dos bots em `SN_UserList`: `[Fe]`/`[Pr]`/`[Ou]`/`[Pl]`/`[Di]`/`[Me]`/`[GM]`/`[De]`/`[Fx]`. Mock server: `_TIER_BADGE` dict + badge em ambos os caminhos (/bots e SA_CreateRoom).



### [DONE] Foundation de skins de personagem/arma
- **Concluído por:** `claude` (2026-12-01 09:12)
- **Resultado:** Pipeline completo mapeado via GADB. Hierarquia: `Character/PlayerPiece/{faction}/{gender}/` com assets por ItemGroup (2111xxx=Police♂, 2112xxx=Police♀, 2113xxx=Gangster♂, 2114xxx=Gangster♀). Formato `.Mat00` = LTMI com `tDiffuseMap` apontando DDS. Ícones UI já extraídos em `Interface/Flash/Library/inven/Avatar/`. Assets 3D (`.Model00p`+`.Mat00`) ainda em archive — pipeline de extração via `extract_resdt.py` documentado. Nota: `notes/d187-character-skin-modding-foundation.md`.

## Concluídas (2026-11-30)

### [DONE] Painel "Room Info" da sala (mapName/content placeholders)
- **Concluído por:** `agy` (commit `3d1cd73`, 13:47)
- **Resultado:** `ParseRoomInfo @ 0x10072640` mapeado. Campos `content_name`, `room_name`, `kill_limit`, `subtype` populados. Nota: `notes/d187-room-info-field-mapping.md`.

### [DONE] Hook Frida para áudio de combate FMOD ao vivo
- **Concluído por:** `agy` (commit `3d1cd73`, 13:47)
- **Resultado:** `scripts/d187_frida_combat_audio.py` (335 linhas, 3 interceptors + RPC). Nota: `notes/d187-frida-combat-audio-runtime-hook.md`.

### [DONE] Round-end scoreboard protocol
- **Concluído por:** `agy` (commit `3d1cd73`, 13:47)
- **Resultado:** `SN_UserScore 0x222214` + `SN_GameFinalResult 0x222221` + `/scoreboard` chat command. Nota: `notes/d187-round-end-scoreboard-protocol.md`.

### [DONE] 3 ferramentas Frida de modding (audio expansion, weapon tuner, HUD mods)
- **Concluído por:** `agy` (commit `d9be53c`, 18:40)
- **Resultado:** `d187_frida_audio_expansion.py`, `d187_frida_weapon_tuner.py`, `d187_frida_hud_mods.py`. Validação estática OK; runtime pendente (ver OPEN acima).

### [DONE] Suite de performance Phase 21 (DXVK, shader warmup, ReShade, perf tuner, texture preloader, Win11 optimizer)
- **Concluído por:** `agy` (commit `4b30919`, 18:55)
- **Resultado:** 6 scripts novos. Notas: `notes/d187-dxvk-*.md`, `notes/d187-reshade-*.md`, etc.

### [DONE] Bot PvE mode via Create Room dialog nativo
- **Concluído por:** `agy` (commit `7358174`, 18:56)
- **Resultado:** Rádio "vs Bots" + seletor Tier/Clã, `d187_bot_catalog.py`, 9 tier icons SVG, `localization_map_tr_pt_en.json` (19.050 entradas). E2E: `d187_bot_ui_test.py` PASS.

### [DONE] Master Menu Audit Blueprint (26 cenas mapeadas)
- **Concluído por:** `agy` (commit `5fc879a`)
- **Resultado:** `notes/d187-menu-audit-master-blueprint.md`.

### [DONE] 5 menus quick-wins (Notice, MapEvent, Achievements, Scoreboard auto-emit, QuickMatch)
- **Concluído por:** `agy` (commit `f122bb4`, 19:16)
- **Resultado:** +635 linhas em `d187-mock-server.py`, +102 linhas em smoke test. 13 menus funcionais.

### [DONE] Pipeline de live capture anti-cheat (pktmon + Hermit decoder)
- **Concluído por:** `agy` (commit `92c3efa`, 19:32)
- **Resultado:** `d187_live_capture.bat` + `d187_decrypt_pcap.py`. Nota: `notes/d187-live-capture-and-hermit-decryption-pipeline.md`.

### [DONE] Bot AI tier-shaped + XP bridge persistindo em s2rebirth.db
- **Concluído por:** `claude` (commit `b385207`, 23:15)
- **Resultado:** `scripts/d187_xp_bridge.py` + AI em `d187_dedicated_gateway.py`. XP/kills/deaths wired em `CQ_LeaveRoom`.

### [DONE] Fix SWF — ButtonGroup radio "vs Bots" (visual bug)
- **Concluído por:** `claude` (commit `35886f1`, 23:20)
- **Resultado:** `CreateRoomDialog.as` usando `setSelectedButton` corretamente.

### [DONE] QA Infrastructure profissional — pytest + CI/CD + 149 testes
- **Concluído por:** `claude` (commit `923890b`, 23:25)
- **Resultado:** `tests/` (149 passed, 0 failed), `.github/workflows/`, `Makefile`, `pyproject.toml`, dashboards. Baseline: 8.59% cobertura opcodes (28/326).

### [DONE] Bot cap 8 → 15 + cluster espelho Arrival
- **Concluído por:** `claude` (commit `4903e45`, 23:28)
- **Resultado:** `kBotPos[]` expandido para 15 spawns bilaterais em `d187_server_host.cpp`.

### [DONE] Fix smoke test — ordem de pacotes de batalha
- **Concluído por:** `claude` (commit `a2c4589`, 23:40)
- **Resultado:** `SN_HostConnect` primeiro (correto para `CMissionMgr::StartGameAsClient`).

### [DONE] Áudio FMOD de armas + Equip ao vivo (AK47 Gold / M4a1 Gold)
- **Concluído por:** `agy` (commit `f4eb31d`)
- **Resultado:** `extract_fmod_runtime.py` (31 arquivos, 109.86 MB) + correções de loadout. 17/17 PASS E2E.

### [DONE] Menus Phase 20 audit — M13→M24 (20/26 funcionais)
- **Concluído por:** `claude` (commits `9aea9a1`, `286d927`, 2026-12-01 01:00–09:00)
- **Resultado:** M13 Friends, M14 MailBox, M19 Invite, M22 UserRecord/NickChange, M23 CharCreate, M24 GM Inspector implementados (stubs). M16 Achievements, M18 QuickMatch, M20 Notice, M21 MapEvent confirmados funcionais. 20/26 menus ativos. Apenas M15 Clan (66 opcodes) e M17 Tournament diferidos.

### [DONE] Fix pipe-buffer deadlock no conftest + skip-guard removido
- **Concluído por:** `claude` (commit `158e11e`, 2026-12-01 01:30)
- **Resultado:** `conftest.py` drena stdout/stderr em threads daemon; `test_smoke_handshake` passou de 1 skipped para 1 passed. Suite: 150/150 passed, 0 skipped.
