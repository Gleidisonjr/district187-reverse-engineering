# Session Handoff

## Estado atual
- **Agente:** Antigravity (Gemini 4 Neon)
- **Alvo ativo:** `targets/district-187/` (District 187 / S2 Rebirth — Motor Nativo LithTech Jupiter EX)
- **Timestamp:** 2026-11-19 23:05
- **Diretriz Absoluta:** 100% foco no executável e motor original LithTech (`TheRaw.exe`, `GameClient.dll`, `Engine_Server.dll`, `GameServer.dll`) e emulação de rede/servidor dedicado nativo. Toda alteração deve ser documentada em detalhes e sincronizada no GitHub (`Gleidisonjr/district187-reverse-engineering`).
- **Entregas e Correções Consolidadas:**
  1. **Remoção Total e Purificação do Anticheat ApexGuard:**
     - `ApexGuard.dll` desativada (`.disabled`), 3 DLLs limpas restauradas (`D3DX9_43.dll`, `StringEditRuntime.dll`, `GameDatabase.dll`) e hook `.s2kl` (`0x1058c0a0`) + `CApexMgr::Start` (`0x10010750`) neutralizados em `GameClient.dll` (raiz e `Game\GameClient.dll` 100% sincronizados via SHA256).
  2. **Resolução Definitiva de `LT_ERRORCOPYINGFILE`, Direct3D 9 (DXVK Vulkan) e Scaleform Flash:**
     - DXVK v3.1.1 x86 ([`targets/district-187/client-rebirth/d3d9.dll`](..\targets\district-187\client-rebirth\d3d9.dll)) rodando na AMD Radeon RX 9060 XT (`1920x1080` Vulkan sem crashes/popups).
     - 2.673 arquivos Scaleform Flash extraídos em `Interface\Flash\` e patches de `FunctionList.csv` (`0x5210`) + `GDB Mission/Level DetailInfo` (`0x10408b50` / `0x10066304`) validados.
  3. **Servidor Dedicado Nativo LithTech Real (`D187_ServerHost.exe` — MSVC x86):**
     - Mapeada a ABI completa de `Engine_Server.dll` (`CreateServer(SI_VERSION=2)`, vtable `0x10158bcc` de 28 slots, **`HostGame` no slot `[25]`** -> `CUDPDriver::HostSession`, `NetHost` com `wchar_t` UTF-16LE, `ServerGameOptions` com 6 `std::string` VC10-safe passados via `SetGameInfo(&pOpts)` antes de `LoadBinaries()`, e **`LTGUID` autêntico `{DF560590-D918-4A51-9CB1-38EBBE3879AD}`** extraído de `TheRaw.exe` `CNetMgr+0x28`).
     - Compilado [`targets/district-187/server_host/D187_ServerHost.exe`](..\targets\district-187\server_host\d187_server_host.cpp) carregando `Engine_Server.dll` + `Game\GameServer.dll` (`LoadBinaries -> OK, status=0x1`), abrindo **`UDP 0.0.0.0:27888`** (`HostGame -> OK`), carregando `Worlds\Arrival.World00p` (`StartWorld -> OK`) e rodando o tick loop nativo a 60Hz.
  4. **Desbloqueio Real em Tela (Login → Canal → Lobby → Create Room → Sala → Conexão UDP 27888):**
     - **`Hermit::Session::Waiter::TCP` (`0x0050BB10`):** Implementado `self.send_seq` monotônico no offset `+4` do header Hermit em `scripts/d187-mock-server.py`, desbloqueando definitivamente `Kanal Seçimi` e `Oyun Lobisi`.
     - **Patch de Mapas/Modos (`0x10408B50` / `0x10408C7E`):** Restaurado `sub esp, 0x11c` em `0x10408B50` e aplicado patch de 2 bytes `74 3f -> 74 27` (`je 0x10408ca7`) em `0x10408C7E` em `GameClient.dll` (ambas cópias sincronizadas), populando todos os mapas e modos (`TDM`, `8 vs 8`, `General`) no `Create Room`.
     - **Sala & Conexão 3D:** Implementados `SN_ServerInfo` (`+10` IP / `+26` Name), `SN_Info (0x220203)` (`0x101393A0` → `ChangeScene(3)` entrando em `Bekleme Odası`), `SN_HostConnect (0x420303)` (`0x10138EE0` → `CMissionMgr::StartGameAsClient("127.0.0.1:27888")`), `0x220314` (`F5 Başla`) e `0x240101`/`0x240102` (`Shop/Inventory`).
     - Documentação master publicada em [`notes/d187-native-server-host-and-lobby-protocol-breakthroughs.md`](..\notes\d187-native-server-host-and-lobby-protocol-breakthroughs.md).
  5. **Launcher, QoL & Web Panel Integrados:**
     - [`scripts/d187_launcher.py`](..\scripts\d187_launcher.py), [`D187_Launcher.bat`](..\D187_Launcher.bat), [`launch_game.bat`](..\launch_game.bat), [`scripts/d187_qol_optimizer.py`](..\scripts\d187_qol_optimizer.py) e [`scripts/d187_web_panel.py`](..\scripts\d187_web_panel.py) atualizados para subir automaticamente **Hermit Server (TCP 12000) + Native LithTech Dedicated Server (`D187_ServerHost.exe`, UDP 27888) + `TheRaw.exe`**, com thread-safety no Tkinter (`self.after`), sem `messagebox` roubando foco, 9 mapas válidos em disco e `pythonw`.
  6. **Bíblia Completa de Engenharia Reversa Estática & Sala/Inventário/Loja (2026-11-19 — Sessão 2):**
     - **Sala de Espera & Inventário/Loja:** `SN_UserList (0x220233)`, `SN_ChangeLeader (0x220319)`, `SN_Info (+0x1A=16)`, `CN_PlayStartButton (0x222103)`, `CQ_ChangeTeam`/`MapInfo`/`Boundary`/`Option`/`LeaveRoom`, `/bots <N>` e `NEquipment_SA_Open (0x240102)` implementados em `scripts/d187-mock-server.py` e validados 100% no smoke test.
     - **Protocolo 326/326 Opcodes:** [`scripts/map_district187_protocol.py`](..\scripts\map_district187_protocol.py) → `targets/district-187/data/d187_protocol_schema.json` + [`notes/district-187-full-network-protocol-specification.md`](..\notes\district-187-full-network-protocol-specification.md) (326 opcodes, 251 handlers `CDispatch_*`, 38 emissores).
     - **Bancos Binários LithTech (`diff=0`):** `GADB` v3 (`.Gamdb00p` via [`scripts/inspect_gamdb00p.py`](..\scripts\inspect_gamdb00p.py) → [`notes/lithtech-gamdb00p-database-format.md`](..\notes\lithtech-gamdb00p-database-format.md)) e `SKDB` v2 (`.Strdb00p`/`.Strdb00e` via [`scripts/inspect_strdb00e.py`](..\scripts\inspect_strdb00e.py) → [`notes/lithtech-strdb00e-localization-binary-format.md`](..\notes\lithtech-strdb00e-localization-binary-format.md)).
     - **`GameServer.dll` & Scaleform GFx:** [`scripts/map_gameserver_internals.py`](..\scripts\map_gameserver_internals.py) (12 exports, 522 RTTI, vtables) e [`scripts/map_scaleform_flash_bridge.py`](..\scripts\map_scaleform_flash_bridge.py) (530 classes `CDispatch_Flash_*` resolvidas).

## Estado Atual (atualizado 2026-11-30 claude-agent-C 19:40) — LEIA PRIMEIRO

- **Último commit sincronizado:** `f4eb31d feat(d187): native FMOD audio extraction, live weapon equip/unequip & AK47 Gold/M4a1 Gold E2E validated` (Fase 18 concluída, `17/17 PASS`).
- **Trabalhos em paralelo agora (2026-11-30):**
  - **[DOING:claude-agent-A]** painel `Room Info` da sala — mapear campos textuais `mapName`/`content` de `SN_Info (0x220203)` além do `map_id` em `+0xBB` (edita `scripts/d187-mock-server.py` e `scripts/test_client_handshake_smoke.py`).
  - **[DOING:claude-agent-B]** hook Frida para áudio de combate FMOD ao vivo (vai criar `scripts/d187_frida_combat_audio.py`).
  - **[DOING:outro-terminal]** bots server-side reais (`CPlayerObj` / `CAIHuman` sintéticos) no `TheRawServer.exe` (edita `targets/district-187/server_host/d187_server_host.cpp`).
  - **[DOING:claude-agent-C]** faxina cirúrgica deste handoff: documentação pós-Fase 18, inventário de scripts/legacy_launchers órfãos, backlog `fast-decomp` (este arquivo + `projects/now.md` + `sessions/task-queue.md`).

- **Áudio FMOD de armas + Equip ao vivo no Inventário (`AK47 Gold` / `M4a1 Gold`) 100% RESOLVIDOS E VALIDADOS E2E (`17/17 PASS`):**
  - **Áudio FMOD (`CSoundEventEnv @ 0x007F4D40`):** extraídos os **31 arquivos (`109.86 MB`)** de `Game.Res00`/`Game.ResDt` (`TotalSound.fev`, `MainWeapon.fsb`, `SubWeapon.fsb`, `WeaponParts.fsb`, `Table/*.csv`, etc.) via [`scripts/extract_fmod_runtime.py`](../scripts/extract_fmod_runtime.py) (integrado automaticamente a `launch_game.bat` e `scripts/d187_launcher.py`). Validado com sonda Frida em `fmod_event.dll` + `PlaySoundEvent ("[MainWeapon][AK47][6][-1]", "[MainWeapon][M4A1][6][-1]")` retornando handles FMOD válidos e `FMOD_Event_start -> 0`.
  - **Equip ao vivo no Inventário (`CQ_ChangePart 0x240107` / `CQ_Unequip 0x240161` / `CQ_BuyItem`):** corrigido `save_user_loadout` (auto-criação de `user_loadout` + normalização de IDs de 9 dígitos), `sync_active_loadout_ipc` gravando diretamente os slots do pacote (eliminando fallback para `AK47`/`XM177-EX`), `CQ_Unequip` (`0x240161 -> 0x240162`), `SA_BuyItem`/`SA_BuyCashItem` 64-bit e `LoadActiveLoadoutIPC` + `memset(pSlots, 0, 16)` em `d187_server_host.cpp`. Validado visualmente em `09_final_018s.png` com **`AK47 Gold 30/90`** e **`M4a1 Gold 30/90`**.
- **Notas master:** [`notes/d187-fmod-weapon-audio-and-live-loadout-persistence.md`](../notes/d187-fmod-weapon-audio-and-live-loadout-persistence.md) e [`notes/d187-inventory-protocol-loadout-sync-and-26-map-matrix.md`](../notes/d187-inventory-protocol-loadout-sync-and-26-map-matrix.md).
- **Pendências conhecidas (próxima IA):**
  1. Painel lateral "Room Info" da sala mostra placeholders `mapName`/`content` (campos textuais/índices secundários de `SN_Info` além de `map_id` em `+0xBB` ainda não mapeados).
  2. Bots server-side reais (`CPlayerObj` / `CAIHuman` sintéticos) no `TheRawServer.exe` para combate PvE 3D real.
  3. Unificar defaults de loadout (`DEFAULT_POLICE_SLOTS` / `DEFAULT_GANGSTER_SLOTS`) em um único JSON compartilhado caso novos presets sejam adicionados.

## Próximo Passo (histórico 2026-11-29 agy 16:38)
- **Estado do Spawn 3D, Viewmodel em 1ª Pessoa & Estabilidade UDP — 100% RESOLVIDO E VALIDADO (`13/13 PASS` em 85s+):**
  - **`TheRawServer.exe` recompilado (`build_server_host.bat`)** a partir de [`targets/district-187/server_host/d187_server_host.cpp`](..\targets\district-187\server_host\d187_server_host.cpp) com:
    1. `HookedGetNetClientData` (`RVA 0x4CFD0`) populando `itemIds[0..3]` (`+0x54` Police: `211109900`..`241100200` / `+0x9C` Gangster: `211309900`..`241300500`) — destravando `CHARCREATESTRUCT::Read` (`GameClient.dll` `0x10414140`), `CCharacterFX::InitSFXType` (`0x101A7BF0`) e `CPlayerBodyMgr::Init` (`0x1020A1E0` → `ret=1`).
    2. `EnsureClientFallbackLoadout` (`pClientData + 0x80..0x8C`) + `HookedGetModelRecord` (`RVA 0x4D020`), instanciando o fuzil **XM177-EX (`30/120` munições)** em 1ª pessoa e **100 HP**.
    3. `StartPointMgr` (`+0x5A590`) + `CPlayerObj::SetTeamID(0)` (`+0x75E20`) + `SetMissionState(4 [IN_PLAY], 1)` (`+0xDEAA0`), posicionando a câmera nos olhos (`Y = 165.1` em `(-2885.0, 165.1, -970.0)`), removendo `"Connected. Starting game."` e mantendo pacotes UDP `ID 11 (len 57)` fluindo a ~60Hz sem timeout.
  - **`ESC -> Exit` (`0x222131`) resolvido** em [`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py) (`0x222132` + retorno automático para `Scene[3]` após `0.4s`), coberto em [`scripts/test_client_handshake_smoke.py`](..\scripts\test_client_handshake_smoke.py) (`100% PASS`).
  - **Documentação:** [`notes/d187-3d-spawn-viewmodel-costume-and-udp-stability.md`](..\notes\d187-3d-spawn-viewmodel-costume-and-udp-stability.md).
- **Próximas evoluções sugeridas:**
  1. Commitar e sincronizar o conjunto validado no GitHub (`Gleidisonjr/district187-reverse-engineering`).
  2. Teste interativo humano via `.\launch_game.bat` ou `.\D187_Launcher.bat` (caminhada livre `WASD`, tiro, troca de armas `1/2/3/4` e `ESC -> Exit`).
  3. Spawn de bots server-side (`CAIHuman` / `CPlayerObj` sintéticos) dentro do `TheRawServer.exe` para combate PvE no motor 3D real.

---

## Coordenação Multi-Agente (Claude Code + Antigravity)

> Sistema ativo desde 2026-11-19. Ambos os agentes trabalham neste repositório em paralelo.

| Arquivo | Propósito |
|---|---|
| [`sessions/protocol.md`](sessions/protocol.md) | Regras de trabalho conjunto, ownership de arquivos, sessões REA |
| [`sessions/task-queue.md`](sessions/task-queue.md) | Fila de tarefas com estado OPEN/DOING/DONE e dono |
| [`sessions/agent-claude.md`](sessions/agent-claude.md) | Estado atual do Claude Code |
| [`sessions/agent-agy.md`](sessions/agent-agy.md) | Estado atual do Antigravity |

**Regra de ouro ao iniciar qualquer sessão:** leia `task-queue.md` antes de qualquer trabalho.
