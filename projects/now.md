# Projetos Ativos

## Em andamento

### [TARGET] District 187: Sin Streets (S2 Online / S2 Rebirth) — Motor Nativo LithTech
- **Status:** em andamento (2026-11-02)
- **Foco Absoluto:** Executável original (`TheRaw.exe`), motor nativo LithTech Jupiter EX e servidor oficial/emulador (arquitetura idêntica ao S2 Rebirth, sem engines externas).
- **Fase atual:**
  - **Fase 1 Concluída (Gráficos Ultra HD + Tradução no Motor Nativo):**
    - Baixados e validados os 1.72 GB do pacote de texturas HD oficial (`HD1.ResDt` a `HD6.ResDt`).
    - `Default.archcfg` atualizado para montagem automática das archives 2K/4K no motor LithTech.
    - `settings.cfg` e `autoexec.cfg` configurados com `GraphicQualityLevel 3`, `BindTexturesMipOffset 0` e `MaxFPS 0` (144+ FPS destravado).
    - Idioma inglês nativo ativado (3.923 strings).
    - Scripts de inicialização oficiais na raiz:
      - [`D187_Launcher.bat`](..\D187_Launcher.bat) (Launcher Gráfico oficial em Tkinter [`scripts/d187_launcher.py`](..\scripts\d187_launcher.py))
      - [`launch_game.bat`](..\launch_game.bat) (Inicialização direta com verificação/subida automática do servidor Hermit local em `127.0.0.1:12000`)
      - Launchers `.bat`/`.ps1` antigos arquivados em `scripts/legacy_launchers/`
  - **Fase 1.5 Concluída (Data Analytics & Telemetria Web Portal):**
    - Criado pipeline ETL [`scripts/build_s2rebirth_dataset.py`](..\scripts\build_s2rebirth_dataset.py) gerando `targets/district-187/data/s2rebirth.db` (185 armas com stats reais de combate, 750 itens, 58 patentes, 155 mapas, 1.524 itens de loja).
    - Criado CLI Client [`scripts/s2rebirth_api_client.py`](..\scripts\s2rebirth_api_client.py) para consulta em tempo real da telemetria de 1.140 jogadores, 73 clãs e histórico de partidas.
    - Documentada a arquitetura REST em [`notes/s2-rebirth-hd-pack-and-web-portal-architecture.md`](..\notes\s2-rebirth-hd-pack-and-web-portal-architecture.md).
  - **Fase 2 Concluída (Engenharia Reversa Completa do Handshake & Cifra Hermit):**
    - Mapeada a cifra de fluxo proprietária em `TheRaw.exe` (IEEE 802.3 CRC32 lookup table em `0x802a58`, chave inicial `0x0F`).
    - Descoberta a máquina de estados Hermit (`0x20080` Handshake Request -> `0x20081` Response -> `0x20082` ACK -> `0x20083` Pong).
    - Descoberto o manipulador Scaleform `0x100d74a0` em `GameClient.dll` que zera a flag de bloqueio (`mov [eax+0x64], 0` em `0x100d74db`) ao receber `SA_JoyGameLogin` (`0x110112`) cifrado com `ResultCode = 0` e `AccountID = 1001`.
    - Servidor [`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py) totalmente reconstruído e ativo na porta 12000.
    - Documentação em [`notes/district-187-hermit-protocol-and-handshake.md`](..\notes\district-187-hermit-protocol-and-handshake.md).
  - **Fase 3 Concluída (Protocolo Mestre, Inventário VIP, Mapas LithTech e Painel Web):**
    - Mapeados todos os 326 pacotes da engine em [`targets/district-187/data/d187_protocol_schema.json`](..\targets\district-187\data\d187_protocol_schema.json) via [`scripts/map_district187_protocol.py`](..\scripts\map_district187_protocol.py).
    - Criada a biblioteca mestre serializadora de pacotes [`scripts/d187_protocol.py`](..\scripts\d187_protocol.py) e documentação em [`notes/district-187-full-network-protocol-specification.md`](..\notes\district-187-full-network-protocol-specification.md).
    - Criado o gerador de perfil VIP e inventário de lobby [`scripts/d187_profile_service.py`](..\scripts\d187_profile_service.py) (Rank 58, 185 armas, Gold/Cash infinitos, pacotes `SN_UserInfo`, `SN_ItemList`, `SN_Record`, `SN_LockEnd`).
    - Desenvolvido o parser LithTech v113 [`scripts/inspect_world00p.py`](..\scripts\inspect_world00p.py) extraindo os 32 spawns oficiais de `Arrival.World00p` e gerando o minimapa tático [`targets/district-187/tactical_map_arrival.html`](..\targets\district-187\tactical_map_arrival.html).
    - Desenvolvido o painel de controle web local em [`scripts/d187_web_panel.py`](..\scripts\d187_web_panel.py) (porta 8080) com monitoramento em tempo real, ajuste de cvars e atalhos rápidos.
  - **Fase 4 Concluída (Matchmaking Completo, Servidor Dedicado Nativo e Simulador 8v8):**
    - `scripts/d187-mock-server.py` atualizado com o fluxo completo de lobby: `SA_JoyGameLogin` -> `SN_UserInfo` (Rank 58) -> `SN_ItemList` (185 armas VIP) -> `SN_Record` -> `SN_LockEnd` -> `SA_EnterUser` (Canal 1) -> `SA_CreateRoom` (Arrival 8v8) -> `SN_BattleStart` (127.0.0.1:27888).
    - Criado o inicializador do servidor dedicado nativo [`scripts/d187_server_runner.py`](..\scripts\d187_server_runner.py) (`TheRaw.exe -arch game +serverdll Game\GameServer.dll +runworld Worlds\Arrival.World00p -dedicated -port 27888`).
    - Desenvolvido o simulador autoritativo de combate 8v8 [`scripts/d187_match_simulator.py`](..\scripts\d187_match_simulator.py) com 16 bots usando os 32 spawns reais de `Arrival.World00p`, balística real do SQLite e árvore de plant/defuse de C4.
    - Documentada a arquitetura em [`notes/district-187-dedicated-server-and-matchmaking-architecture.md`](..\notes\district-187-dedicated-server-and-matchmaking-architecture.md).
  - **Fase 5 Concluída (Decifragem de .ResDt, Proxy MITM Hermit, ApexGuard Stub e NavMesh A*):**
    - Desvendado o formato proprietário dos pacotes de 2.8 GB `.ResDt` (Zlib streams contínuos com Table of Contents no rodapé) via [`scripts/extract_resdt.py`](..\scripts\extract_resdt.py), descobrindo os 29 mapas oficiais compilados (`twoway.World00p`, `thebank.World00p`, `10025_Heaven.World00p`, etc.).
    - Criado o Proxy Sniffer MITM em tempo real [`scripts/d187_proxy_sniffer.py`](..\scripts\d187_proxy_sniffer.py) com decifragem instantânea de stream Hermit e mapeamento para os 326 opcodes.
    - Criado o emulador do Anti-Cheat ApexGuard [`scripts/apexguard_stub.py`](..\scripts\apexguard_stub.py) mantendo viva a memória compartilhada `Local\ApexRing_` com heartbeat para jogatina offline sem crash.
    - Criada a malha de navegação tática A* dos bots [`scripts/d187_navmesh_generator.py`](..\scripts\d187_navmesh_generator.py) e visualizador interativo [`targets/district-187/navmesh_arrival.html`](..\targets\district-187\navmesh_arrival.html).
    - Documentação técnica em [`notes/resdt-archive-and-anti-cheat-decompilation-manifest.md`](..\notes\resdt-archive-and-anti-cheat-decompilation-manifest.md).
  - **Fase 6 Concluída (29 Mapas Extraídos, 25 Radares/NavMeshes, Simulador Universal & Orquestrador 4-Terminais):**
    - Extraídos todos os 29 mapas oficiais `.World00p` de `Game.Res00`/`Game.ResDt` diretamente para `client-rebirth/Game/Worlds/` (`twoway.World00p`, `thebank.World00p`, `10025_Heaven.World00p`, `oldtown.World00p`, etc.).
    - Gerados todos os 25 radares táticos SVG/HTML e malhas A* de pathfinding em `targets/district-187/maps/` e `targets/district-187/navmeshes/` via [`scripts/inspect_world00p.py`](..\scripts\inspect_world00p.py) e [`scripts/d187_navmesh_generator.py`](..\scripts\d187_navmesh_generator.py).
    - Criado o simulador autoritativo universal [`scripts/d187_match_simulator.py`](..\scripts\d187_match_simulator.py) com gravação contínua em SQLite (`match_history`) e suporte a qualquer mapa (`--map twoway`, `--map thebank`, etc.).
    - Atualizado o painel [`scripts/d187_web_panel.py`](..\scripts\d187_web_panel.py) com seletor de radares, visualizador de NavMesh, simulação 8v8 com 1 clique e feed de histórico.
    - Criado o orquestrador multi-processo [`launch_4_terminals.bat`](..\launch_4_terminals.bat) para subir toda a stack conectada sem conflitos de arquivo.
  - **Fase 7 Concluída (Teardown do ApexGuard & Transição 100% Autêntica Login -> Lobby):**
    - Desmontado o launcher C#/.NET `S2Launcher.exe` e confirmada a independência do fluxo de login (a tela in-game Scaleform conecta diretamente na porta 12000).
    - Removido o anticheat `ApexGuard.dll` da versão privada, restaurando as 3 DLLs originais limpas (`D3DX9_43.dll` 1.99MB DirectX 9, `StringEditRuntime.dll` e `GameDatabase.dll`), eliminando pop-ups `S2-320` e crashes `R6025`.
    - Neutralizado o hook de anel `.s2kl` em `GameClient.dll` com patch `0xC3` (`RET`) preservando os hacks de taxa de quadros 144+ FPS (`.s2fp`) e zoom (`.s2zm`).
    - Descobertos e implementados os pacotes `SN_GroupList` (`0x220107`, 66B) e `SN_ServerList` (`0x220108`, 20B) integrados ao `SN_ServerInfo` (`0x220101`, 98B) e `SN_ChannelList` (`0x220102`, 57B) com código de servidor `S2`.
    - Validado o ciclo de vida completo de 16 pacotes (Login -> ServerList -> ChannelList -> Lobby -> Room -> Match Trigger) no [`scripts/test_client_handshake_smoke.py`](..\scripts\test_client_handshake_smoke.py) com 100% de sucesso.
    - Documentação em [`notes/d187-apexguard-removal-and-server-state-machine.md`](..\notes\d187-apexguard-removal-and-server-state-machine.md).
  - **Fase 7 Concluída (Resolução Definitiva do Login Scaleform, Launcher Próprio & Web Portal):**
    - Desmontada a função `0x10191740` em `GameClient.dll` descobrindo a instrução `0x10191bd0: cmp edi, 0xa40221`: comprovado que o offset 18 de `SA_JoyGameLogin` DEVE ser `0x00A40221` (10748449) para zerar o overlay `"please wait"` em `0x100d752b: mov dword ptr [eax + 0x64], 0`.
    - Implementados os handlers dos pacotes `0x20084` (Keepalive Ping) e `0x5A0101` (S2Rebirth ApexGuard Heartbeat) respondendo com `0x5A0102` (48 bytes).
    - Conectada autenticação dinâmica ao banco de dados `targets/district-187/data/s2rebirth.db` (`users` com 58 patentes, EXP, Gold/Cash, Kills, Deaths, Headshots).
    - Desenvolvido o **Launcher Gráfico Próprio** [`scripts/d187_launcher.py`](..\scripts\d187_launcher.py) / [`D187_Launcher.bat`](..\D187_Launcher.bat) em Tkinter com tema Dark/Amber, seleção de mapas e dificuldade de bots, modo online com amigos e inicialização do servidor em 1 clique.
    - Desenvolvido o **Web Portal Standalone** [`scripts/d187_web_portal.py`](..\scripts\d187_web_portal.py) (FastAPI na porta 8080) com alternância instantânea PT-BR / EN, arsenal de 185 armas com stats de balística, tabela de classificação e registro de novas contas.
  - **Fase 8 Concluída (Telemetria Espacial 2D KDE, Extração FMOD Audio FSB5 & Protocolo NBattle):**
    - Desenvolvido o pipeline de telemetria espacial e gerador de heatmaps 2D com Kernel Density Estimation (KDE) [`scripts/generate_match_heatmap.py`](..\scripts\generate_match_heatmap.py) sobreposto aos radares de `twoway`, `thebank` e `Arrival`.
    - Persistência granular de cada abate na tabela `match_kills` em `s2rebirth.db` (coordenadas $x, z$, arma, hitbox, TTK, distância).
    - Extração e catalogação completa de 901 amostras de áudio dos 9 SoundBanks FMOD FSB5 via [`scripts/extract_fmod_audio.py`](..\scripts\extract_fmod_audio.py) em `targets/district-187/extracted/audio/` e manifesto em `targets/district-187/data/audio_manifest.json`.
    - Biblioteca de protocolo mestre [`scripts/d187_protocol.py`](..\scripts\d187_protocol.py) estendida com os serializadores de combate em tempo real (`SN_Spawn`, `SN_Fire`, `SN_Hit`, `SN_Kill`, `SN_Bomb`, `SN_RoundEnd`).
    - Documentação técnica consolidada em [`notes/district-187-multi-map-geometry-navmesh-and-audio-manifest.md`](..\notes\district-187-multi-map-geometry-navmesh-and-audio-manifest.md).
  - **Fase 9 Concluída (Suíte de Desenvolvimento Profissional & Supervisor de Micro-serviços):**
    - [`scripts/d187_web_panel.py`](..\scripts\d187_web_panel.py) transformado no Control Plane oficial com o `ServiceManager` gerenciando Start/Stop/Restart dos 4 daemons locais em `127.0.0.1` com detecção de portas abertas.
    - Criado o cockpit unificado do Windows Terminal [`launch_workspace_wt.bat`](..\launch_workspace_wt.bat) operando em grade 2x2 sem janelas soltas.
  - **Fase 10 Concluída (Dedicated Server UDP Gateway 27888 & Suite de Heatmaps dos 25 Mapas):**
    - Desenvolvido o Gateway UDP Autoritativo [`scripts/d187_dedicated_gateway.py`](..\scripts\d187_dedicated_gateway.py) escutando na porta UDP 27888, respondendo a pings LithTech, handshakes e heartbeats com 100% de sucesso nos testes de loopback.
    - Gerados os 25 heatmaps de combate espacial 2D KDE com detecção de choke points via [`scripts/generate_match_heatmap.py`](..\scripts\generate_match_heatmap.py) e o Portal Mestre [`targets/district-187/analytics/index.html`](..\targets\district-187\analytics\index.html).
    - Documentação técnica em [`notes/district-187-spatial-analytics-and-heatmaps.md`](..\notes\district-187-spatial-analytics-and-heatmaps.md).
  - **Fase 11 Concluída (Correção ApexGuard S2-320 / R6025, `SN_LockEnd` `0x210121`, Bind Exclusivo 12000 & Reorganização):**
    - Identificada e corrigida a causa raiz do erro `S2-320` e do crash `R6025 - pure virtual function call` ([`notes/d187-apexguard-s2-320-dx-proxy.md`](..\notes\d187-apexguard-s2-320-dx-proxy.md)): restaurada a proxy `targets/district-187/client-rebirth/D3DX9_43.dll` (119.864 bytes) que carrega `dxbase.dll`, exigida em memória pelo `ApexGuard.dll`.
    - Mapeados os opcodes reais de transição de cena em `GameClient.dll` ([`notes/d187-login-scaleform-unlock.md`](..\notes\d187-login-scaleform-unlock.md)): `IsPacketerrorMessage(0, 0)` em `0x10191740` + `SN_LockEnd` (`0x210121`) + `SN_ServerInfo` (`0x220101`, 98B) + `SN_ChannelList` (`0x220102`, 57B).
    - Aplicado `SO_EXCLUSIVEADDRUSE` em [`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py) na porta 12000.
  - **Fase 12 Concluída (Suite de Modding HBEK `.Res00`/`.ResDt`, MMR/DDA, Replay 2D HLTV, Comandos In-Game & QoL Windows 11):**
    - Criado o compilador/repacker nativo HBEK v2 [`scripts/pack_lithtech_res.py`](..\scripts\pack_lithtech_res.py), gerando `CustomMod_PTBR.Res00` / `CustomMod_PTBR.ResDt` com tradução PT-BR (`Game.StrDb00e`) e balanceamento competitivo.
    - Criado o motor de MMR Competitivo (Elo + DDA), Loadouts persistentes (Slots A/B/C com attachments), Clãs e gerador do Player Interativo de Replay 2D (estilo HLTV/Scope.gg) em [`scripts/d187_mmr_engine.py`](..\scripts\d187_mmr_engine.py) e [`targets/district-187/analytics/match_replay.html`](..\targets\district-187\analytics\match_replay.html).
    - Criado o processador de comandos de chat in-game (`/map`, `/bots`, `/give`, `/loadout`, `/mmr`, `/clan`) em [`scripts/d187_lobby_extensions.py`](..\scripts\d187_lobby_extensions.py) integrado ao `CQ_Chat` (`0x210151` -> `0x210152`) no servidor Hermit.
    - Criado o otimizador QoL Windows 11 [`scripts/d187_qol_optimizer.py`](..\scripts\d187_qol_optimizer.py) (Borderless Windowed via Win32 API para Alt+Tab instantâneo, FOV 95° e Raw Mouse Input) integrado ao [`scripts/d187_launcher.py`](..\scripts\d187_launcher.py).
    - Integrado o `NavMeshBotDirector` em [`scripts/d187_dedicated_gateway.py`](..\scripts\d187_dedicated_gateway.py) transmitindo pacotes autoritativos UDP (`SN_Spawn`, `SN_Move`, `SN_Hit`, `SN_Kill`) sobre os waypoints A* reais.
    - Documentação consolidada em [`notes/district-187-modding-mmr-replay-and-qol-suite.md`](..\notes\district-187-modding-mmr-replay-and-qol-suite.md).
  - **Fase 12 Concluída (Correção Definitiva do Loop Infinito de Login via Tabelas de Despacho de `GameClient.dll`):**
    - Desmontadas as tabelas de registro de pacotes (`0x10194800` global e `0x10132d10` `CLoginScene`) e RTTI de `GameClient.dll`: identificado que `0x10191740` é `IsPacketerrorMessage(int err, uint16 origin)` (onde `0` = sem erro) e que a transição real para fora de `LoginScene` (`Scene[10]`) ocorre em `CDispatch_NLaunch_NLock_SN_LockEnd` (`0x10032f30`) com opcode **`0x210121`** (e não `0x210202`, que era `SA_CreateUser`).
    - Atualizado [`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py) com os opcodes e layouts binários exatos de `GameClient.dll`: `SN_UserInfo` (`0x210101`, 25B Nickname + 25B ClanName), `SN_RankingInfo` (`0x210105`), `SN_ItemList` (`0x210111`, 27B/item), `SN_Record` (`0x210103`, 224B payload), `SN_LockEnd` (`0x210121`, chama `ChangeScene(0)`), `SN_ServerInfo` (`0x220101`, 98B/servidor), `SN_ChannelList` (`0x220102`, 57B/canal), `CQ_Join`/`SA_Join` (`0x110124`/`0x110125`) e `CQ_EnterUser`/`SA_EnterUser` (`0x220111`/`0x220112`, chama `ChangeScene(2)`).
    - Validado fim a fim com [`scripts/test_client_handshake_smoke.py`](..\scripts\test_client_handshake_smoke.py) e documentado em [`notes/d187-login-scaleform-unlock.md`](..\notes\d187-login-scaleform-unlock.md).
  - **Fase 13 Concluída (Renderização D3D9 em GPU Moderna AMD RX 9060 XT, Interface Scaleform & Launcher Unificado):**
    - Identificada e resolvida a causa raiz do encerramento silencioso (saída com código 0 e `0x30` em `SetRenderMode`): em GPUs AMD modernas no Windows 11, o driver descontinuou o HAL nativo de 32-bit de Direct3D 9 retornando `D3DERR_NOTAVAILABLE` (`0x8876086a`).
    - Integrado o DXVK v3.1.1 oficial x86 ([`targets/district-187/client-rebirth/d3d9.dll`](..\targets\district-187\client-rebirth\d3d9.dll)), traduzindo Direct3D 9 para Vulkan com criação instantânea de swapchain (`1920x1080` A8R8G8B8, presentation mode imediato).
    - Corrigido o erro `LT_OK != i_client_shell->OnEngineInitialized()` via extração de 2.673 arquivos de interface Flash de `Game.Res00`, `Update_1.Res00` e `Update_2.Res00` para `Interface\Flash\` e criação de espelhos `.swf`/`.gfx`.
    - Unificados todos os pontos de entrada ([`D187_Launcher.bat`](..\D187_Launcher.bat), [`launch_game.bat`](..\launch_game.bat) e [`scripts/d187_launcher.py`](..\scripts\d187_launcher.py)) com montagem explícita de arquivos `-archcfg Default.archcfg`, elevação segura `RunAsInvoker` e auto-inicialização do servidor Hermit local.
  - **Fase 14 Concluída (2026-11-19 — Desbloqueio Real Login → Canal → Lobby → Sala & Servidor Dedicado Nativo `D187_ServerHost.exe`):**
    - Descoberto na memória viva de `TheRaw.exe` (`Hermit::Session::Waiter::TCP` @ `0x0050BB10`) que o offset `+4` (`uint16` BE) do header Hermit é um número de sequência monotônico (`1, 2, 3, ...`) para pacotes de jogo — resolvendo definitivamente o `"Please wait..."` infinito e entrando em tela real em **`Kanal Seçimi`** e **`Oyun Lobisi`**.
    - Corrigido o patch de carregamento de mapas/modos em `GameClient.dll` (restaurado `0x10408B50` + patch cirúrgico de 2 bytes em `0x10408C7E`: `74 3f` → `74 27`, `je 0x10408ca7`), populando todos os mapas, modos (`TDM`), `8 vs 8` e `General` na tela `Create Room`.
    - Mapeados e implementados **`SN_Info (0x220203)`** (`0x101393A0` → `ChangeScene(3)` entrando em `Bekleme Odası`), **`SN_HostConnect (0x420303)`** (`0x10138EE0` → `CMissionMgr::StartGameAsClient("127.0.0.1:27888")`), `0x220314` (`F5 Başla`) e `0x240101`/`0x240102` (`Shop/Inventory`).
    - Construído e compilado em MSVC x86 o **Servidor Dedicado Nativo LithTech** [`targets/district-187/server_host/d187_server_host.cpp`](..\targets\district-187\server_host\d187_server_host.cpp) (`Engine_Server.dll` + `Game\GameServer.dll`, `HostGame` no slot `[25]`, `NetHost` UTF-16LE, `ServerGameOptions` VC10-safe, **`LTGUID` autêntico `{DF560590-D918-4A51-9CB1-38EBBE3879AD}`** extraído de `CNetMgr+0x28`, rodando `Worlds\Arrival.World00p` em `UDP 27888` a 60Hz).
    - Documentação técnica completa em [`notes/d187-native-server-host-and-lobby-protocol-breakthroughs.md`](..\notes\d187-native-server-host-and-lobby-protocol-breakthroughs.md).
  - **Fase 15 Concluída (2026-11-19 — Bíblia Completa de RE Estática, Sala de Espera & Inventário/Loja):**
    - Implementados no servidor Hermit ([`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py)): slots da `Bekleme Odası` via `SN_UserList (0x220233)` (49B/usuário, `rank` em `+0x02`, `state=1` em `+0x0C`), `SN_ChangeLeader (0x220319)`, desbloqueio dos 8 slots/time em `SN_Info (+0x1A)`, `F5 Başla` autêntico (`CN_PlayStartButton 0x222103`), troca de time/mapa/opções/saída, `/bots <N>` nos slots e transição de Inventário/Loja (`NEquipment_SA_Open 0x240102` → `ChangeScene(4/5/13)`), 100% validados no smoke test.
    - Resolvidos **326/326 opcodes hexadecimais** + **251 handlers `CDispatch_*`** + **38 emissores** via micro-interpretação da árvore de switch x86 (`0x10057168..0x1005845D`) em [`scripts/map_district187_protocol.py`](..\scripts\map_district187_protocol.py) → [`notes/district-187-full-network-protocol-specification.md`](..\notes\district-187-full-network-protocol-specification.md).
    - Dissecados byte-a-byte (`diff=0`): formato **`GADB` v3 (`.Gamdb00p`)** via [`scripts/inspect_gamdb00p.py`](..\scripts\inspect_gamdb00p.py), formato **`SKDB` v2 (`.Strdb00p`/`.Strdb00e`)** via [`scripts/inspect_strdb00e.py`](..\scripts\inspect_strdb00e.py), arquitetura server-side **`GameServer.dll`** (522 RTTI + vtables) via [`scripts/map_gameserver_internals.py`](..\scripts\map_gameserver_internals.py) e ponte **Scaleform GFx Flash ↔ C++** (530 classes `CDispatch_Flash_*`) via [`scripts/map_scaleform_flash_bridge.py`](..\scripts\map_scaleform_flash_bridge.py).
  - **Fase 16 Concluída (2026-11-29 — Spawn 3D Completo, Viewmodel 1ª Pessoa `XM177-EX`, `NetClientData` Costume & Estabilidade UDP 85s+):**
    - Mapeado o layout exato de `NetClientData` (`0xD8` bytes, `0x48` bytes/time) entre `CHARCREATESTRUCT::Write` (`GameServer.dll` `0x1011386F`) e `CHARCREATESTRUCT::Read` (`GameClient.dll` `0x10414140`), populando `itemIds[0..3]` (`+0x54` Police / `+0x9C` Gangster com chaves permanentes `ShopItemMgr` `group_id * 100`, ex: `211109900`) em `HookedGetNetClientData` (`RVA 0x4CFD0`) de [`targets/district-187/server_host/d187_server_host.cpp`](..\targets\district-187\server_host\d187_server_host.cpp).
    - Resolvidos todos os sintomas pós-entrada 3D: `CCharacterFX::InitSFXType` (`0x101A7BF0`) e `CPlayerBodyMgr::Init` (`0x1020A1E0` → `ret=1`) inicializam o viewmodel em 1ª pessoa (**XM177-EX**, `30/120` munições, **100 HP**), câmera na altura real dos olhos (`Y = 165.1` em `(-2885.0, 165.1, -970.0)`), `SetMissionState(4 [IN_PLAY])` + `StartPointMgr` + `SetTeamID(0)` destravando input/HUD, e streaming contínuo de pacotes UDP `ID 11 (len 57)` a ~60Hz eliminando o timeout de ~67s.
    - Implementado retorno limpo `ESC -> Exit` (`NPlay_CN_ExitButton 0x222131` → `NPlay_SN_ExitButton 0x222132` + `SN_Info`/`SN_UserList`/`SN_ChangeLeader`) em [`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py), validado 100% em [`scripts/test_client_handshake_smoke.py`](..\scripts\test_client_handshake_smoke.py) e no soak test E2E de 85s ([`scripts/d187_autotest.py`](..\scripts\d187_autotest.py), `13/13 PASS`).
    - Documentação técnica consolidada em [`notes/d187-3d-spawn-viewmodel-costume-and-udp-stability.md`](..\notes\d187-3d-spawn-viewmodel-costume-and-udp-stability.md).
  - **Fase 17 Concluída (2026-11-29 — Braços em 1ª Pessoa, Inventário `<IIBIIIHI`, Loadout 3D M/F, 26 Mapas & Matriz E2E `6/6`):**
    - Resolvido o bug da arma flutuando em 1ª pessoa via ordem canônica de `Costume[0..5]` (`[0]=00_Avatar, [1]=02_Body` → `PVArmRenderDataChange @ 0x1001EC00`), renderizando mãos/braços masculinos e femininos em SWAT e Gangster.
    - Descoberto e corrigido o layout `<IIBIIIHI` (27B) de `SN_ItemList (0x210111 @ 0x10031000)` + clones permanentes `ItemGroup * 100` de `ShopItemMgr (0x101F7533)`, `SN_SlotInfo (0x210113, 244B)`, `CQ_ChangePart (0x240107, 22×uint32)` persistido em SQLite + `active_loadout.json`, e moedas 64-bit (`Gold64`/`Cash64` em `SN_Record +0xBA/+0xC2` e `SA_EquipOpen <HIQI`).
    - Resolvida a sincronização 3D completa no `TheRawServer.exe`: armas via sub-registro `Arsenal/Weapons/Multiplayer` (`CWeaponDB::GetWeaponData @ 0x118BA0`), esqueleto masculino/feminino (`base.Model00p` vs `base_f.Model00p` via `0x74D50`), facção autêntica (`0x1040EB00`: `team=0` Gangster / `team=1` SWAT), `CQ_TeamSwap (0x220314)` e `StartPointMgr` multi-time.
    - Auditados e validados **26 / 26** mapas `.World00p` reais em `StartWorld` (`targets/district-187/data/map_server_sweep.json`), removidos 6 stubs `<5KB` corrompidos e fechada a matriz zero-touch **`6/6 PASS` (`90/90` checks)** em [`scripts/d187_autotest.py`](../scripts/d187_autotest.py) → [`targets/district-187/data/e2e_matrix_report.json`](../targets/district-187/data/e2e_matrix_report.json). Documentado em [`notes/d187-inventory-protocol-loadout-sync-and-26-map-matrix.md`](../notes/d187-inventory-protocol-loadout-sync-and-26-map-matrix.md).
  - **Fase 22 Concluída (2026-12-07 — Shield JS Fix + AUTOLOGIN E2E Validado + Gotchas do TheRawServer):**
    - Validado AUTOLOGIN end-to-end em sessão humana real: Login → ServerList → Lobby → Create Room → F5 Başla sem clicar `TAMAM/GİRMEM` (flag `--autologin 2000` do [`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py), chain de 11 pacotes dispara 2000 ms após `0x20083 ACK`).
    - Consertado `SyntaxError: unexpected token 'else'` na linha 177 do JS do [`scripts/d187_launch_with_exception_shield.py`](..\scripts\d187_launch_with_exception_shield.py). Causa raiz: commit `ea0c78c` comentou o `if` mas deixou o `else` órfão. Fix cirúrgico comentando o `try/catch` inteiro — `onException` handler permanece ativo e é ele que previne os loops de AV.
    - Confirmado que shield é **obrigatório para IN-GAME**: sem shield, AVs do `MSVCR100!0x7d0ac` (strlen null-deref) + `GameClient.dll!0xd796e` entram em loop silencioso (~4.5 cores pegados em 30 s, zero conexão UDP). Com shield pós-fix: TheRaw.exe spawna com 2.1 s de CPU em 5 s, handler ativo em `KERNELBASE.dll!0x164644`.
    - Documentados dois gotchas críticos: (1) Hermit mata `TheRawServer.exe` com `taskkill /F /IM` global no map change via `restart_raw_server()` em [`scripts/d187-mock-server.py:192`](..\scripts\d187-mock-server.py); (2) `TheRawServer.exe` morre no `CTRL_CLOSE_EVENT` quando subido via `subprocess` com stdio herdado — usar `Start-Process -WindowStyle Hidden` detached.
    - Documentação técnica em [`notes/d187-shield-else-fix-and-autologin-e2e.md`](..\notes\d187-shield-else-fix-and-autologin-e2e.md).
  - **Fase 19 Concluída (2026-11-30 — Room Info Expandido, Scoreboard de Round & Hook Frida de Áudio de Combate):**
    - Expandido `SN_Info (0x220203)` em [`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py) com os campos reais `mapName`/`content` da sala (resolve placeholders do painel lateral, documentado em [`notes/d187-room-info-field-mapping.md`](..\notes\d187-room-info-field-mapping.md)).
    - Implementado o protocolo de scoreboard de fim-de-round em [`notes/d187-round-end-scoreboard-protocol.md`](..\notes\d187-round-end-scoreboard-protocol.md) com asserts cobertos no smoke test.
    - Criado [`scripts/d187_frida_combat_audio.py`](..\scripts\d187_frida_combat_audio.py) instrumentando `fmod_event.dll` + `PlaySoundEvent (0x10019CB0)` ao vivo em `TheRaw.exe` ([`notes/d187-frida-combat-audio-runtime-hook.md`](..\notes\d187-frida-combat-audio-runtime-hook.md)).
  - **Fase 20 Concluída (2026-11-30 — Suite de Modding Runtime Frida: HUD, Tuner de Armas & Expansão FMOD):**
    - [`scripts/d187_frida_hud_mods.py`](..\scripts\d187_frida_hud_mods.py) (521 linhas) — HUD e crosshair modificáveis ao vivo ([`notes/d187-frida-hud-and-crosshair-mods.md`](..\notes\d187-frida-hud-and-crosshair-mods.md)).
    - [`scripts/d187_frida_weapon_tuner.py`](..\scripts\d187_frida_weapon_tuner.py) (627 linhas) — ajuste de estatísticas de armas ao vivo com perfis persistidos em `targets/district-187/data/weapon_tuning_profiles/` ([`notes/d187-frida-weapon-live-tuner-architecture.md`](..\notes\d187-frida-weapon-live-tuner-architecture.md)).
    - [`scripts/d187_frida_audio_expansion.py`](..\scripts\d187_frida_audio_expansion.py) (636 linhas) — expansão FMOD para reload, UI e música de menu ([`notes/d187-fmod-audio-expansion-reload-ui-music.md`](..\notes\d187-fmod-audio-expansion-reload-ui-music.md)).
  - **Fase 21 Concluída (2026-11-30 — Suite de Modernização de Performance Win11/DXVK/ReShade):**
    - [`scripts/d187_apply_dxvk_config.py`](..\scripts\d187_apply_dxvk_config.py) + [`scripts/d187_shader_warmup.py`](..\scripts\d187_shader_warmup.py) — DXVK v3.1.1 tuning e pré-aquecimento do shader cache Vulkan ([`notes/d187-dxvk-vulkan-tuning-and-fsr-upscaling.md`](..\notes\d187-dxvk-vulkan-tuning-and-fsr-upscaling.md), [`notes/d187-dxvk-shader-cache-warmup.md`](..\notes\d187-dxvk-shader-cache-warmup.md)).
    - [`scripts/d187_perf_tuner.py`](..\scripts\d187_perf_tuner.py) (624 linhas) — prioridade de processo e CPU affinity ([`notes/d187-perf-process-priority-and-affinity.md`](..\notes\d187-perf-process-priority-and-affinity.md)).
    - [`scripts/d187_install_reshade.py`](..\scripts\d187_install_reshade.py) — pipeline visual moderno ReShade ([`notes/d187-reshade-modern-visual-pipeline.md`](..\notes\d187-reshade-modern-visual-pipeline.md)).
    - [`scripts/d187_texture_preloader.py`](..\scripts\d187_texture_preloader.py) (427 linhas) — pré-carga das texturas HD 1.72 GB para `targets/district-187/data/texture_preload_status.json` ([`notes/d187-hd-texture-preloader.md`](..\notes\d187-hd-texture-preloader.md)).
    - [`scripts/d187_win11_optimizer.py`](..\scripts\d187_win11_optimizer.py) (452 linhas) — stack Win11 (Game Mode, HAGS, MPO, scheduler) ([`notes/d187-win11-modern-gaming-stack-tuning.md`](..\notes\d187-win11-modern-gaming-stack-tuning.md)).
  - **Blueprint Mestre (2026-11-30 — `5fc879a`):** auditoria completa das 26 cenas do menu + roadmap de implementação em [`notes/d187-menu-audit-master-blueprint.md`](..\notes\d187-menu-audit-master-blueprint.md).
  - **BREAKTHROUGH AUTOLOGIN Concluído (2026-12-05 — `ea0c78c`): Bypass Definitivo do Clique TAMAM via Server-Side:**
    - Diagnosticado em 3 eixos paralelos: (1) crash em `GameClient.dll+0xd796e` no meio de `mov [esp+0x6c], 0x463B8000` (IEEE-754 `12000.0f`, porta Hermit) — o `mem_patch` do shield corrompia o imediato legítimo; (2) PID a 100% CPU em loop criado pelo próprio `mem_patch`, marcado como hung pelo Windows; (3) Scaleform rejeita **100%** dos inputs sintéticos, inviabilizando qualquer automação de clique.
    - **Solução server-side:** [`scripts/d187-mock-server.py`](..\scripts\d187-mock-server.py) ganhou flag `--autologin DELAY_MS`. Se o cliente não enviar `CQ_JoyGameLogin` em `DELAY` ms após `0x20083 ACK`, o servidor dispara a cadeia completa de **11 pacotes** (`CQ_JoyGameLogin` → `SA_Login` → `SN_UserInfo` → `SN_RankingInfo` → `SN_ItemList` → `SN_SlotInfo` → `SN_Record` → `SN_GroupList` → `SN_ServerList` → `SN_ServerInfo` → `SN_ChannelList` → `SN_LockEnd`) totalizando **3125 B** validados E2E.
    - `mem_patch` **DESABILITADO** em [`scripts/d187_launch_with_exception_shield.py`](..\scripts\d187_launch_with_exception_shield.py); fallback client-side opcional em [`scripts/d187_frida_force_login.py`](..\scripts\d187_frida_force_login.py) (injeção em `ws2_32`). [`launch_game.bat`](..\launch_game.bat) inicia Hermit com `--autologin 2000`.
  - **Fase 18 Concluída (2026-11-30 — Motor de Áudio FMOD Nativo de Armas & Equip Ao Vivo `AK47 Gold` / `M4a1 Gold`):**
    - Descoberto em `TheRaw.exe` (`CSoundEventEnv @ 0x007F4D40`) e `GameClient.dll` (`PlaySoundEvent @ 0x10019CB0`) que `fmod_event.dll` carrega `.\Game\fmod\data\TotalSound.fev` + `MainWeapon.fsb` + `.\Game\fmod\table\*.csv` diretamente do disco (fora do VFS `.Res00`). Criado [`scripts/extract_fmod_runtime.py`](../scripts/extract_fmod_runtime.py) extraindo todos os **31 arquivos (`109.86 MB`)** de `Game.Res00`/`Game.ResDt` e integrado aos launchers.
    - Corrigida a persistência ao vivo de armas equipadas na UI de Inventário (`CQ_ChangePart 0x240107` -> `save_user_loadout` auto-recuperável + `sync_active_loadout_ipc` direto + `SN_SlotInfo` em `CQ_EquipOpen` + `CQ_Unequip 0x240161` + `SA_BuyItem`/`SA_BuyCashItem` 64-bit + `memset(pSlots, 0, 16)` sem cache estático em `d187_server_host.cpp`), validada visualmente em E2E com **`AK47 Gold 30/90`** e **`M4a1 Gold 30/90`** + reprodução FMOD `FMOD_OK (0)`. Documentado em [`notes/d187-fmod-weapon-audio-and-live-loadout-persistence.md`](../notes/d187-fmod-weapon-audio-and-live-loadout-persistence.md).
- **Alvo:** `targets/district-187/`

### [TARGET] Columnar Storage & Parquet Binary Format RE
- **Status:** em andamento (2026-11-02)
- **Foco:** Engenharia reversa e dissecação de baixo nível dos formatos binários de armazenamento colunar (Apache Parquet e Arrow IPC) usados em pipelines analíticos de alta escala (Meta, Presto, DuckDB).
- **Entregas Concluídas:**
  - Criado o README do alvo em [`targets/columnar-storage-re/README.md`](..\targets\columnar-storage-re\README.md).
  - Implementado o dissector binário puro Python [`scripts/parse_parquet_binary.py`](..\scripts\parse_parquet_binary.py) com deserializador do Thrift Compact Protocol (LEB128 varints, ZigZag, esquemas, row groups e offsets).
  - Gerado dataset de telemetria analítica de teste em `targets/columnar-storage-re/data/telemetry_sample.parquet`.
  - Documentação técnica em [`notes/parquet-columnar-binary-format-reverse-engineering.md`](..\notes\parquet-columnar-binary-format-reverse-engineering.md).
- **Alvo:** `targets/columnar-storage-re/`

### [SETUP] Configuração do ambiente RE
- **Status:** concluído
- **Último passo:** instalação do REA + Second Brain
- **Próximo:** escolher primeiro alvo para análise

### [TOOLING] Skills rubenmarcus/agent-skills
- **Status:** concluído (2026-11-02)
- **Instaladas:** `evidence-driven-debugging`, `source-backed-research`, `validated-coding-loop`, `gauntlet-loop`, `agent-worktree-orchestration`
- **Uso:** invocar via `/evidence-driven-debugging`, `/source-backed-research`, etc. durante análises RE

### [TOOLING] Native Control Center & Analytics Suite
- **Status:** concluído (2026-11-02)
- **Entregas Realizadas:**
  - `scripts/d187_control_center.py` — Launcher & Control Center nativo com alternador Online/Offline, toggle Ultra HD, destravamento de FPS e telemetria ao vivo.
  - `scripts/generate_weapon_analytics.py` — Gerador do dashboard visual interativo de balanceamento (`targets/district-187/weapon_analytics_dashboard.html`).
  - `scripts/extract_lithtech_cvars.py` — Extrator de 77 cvars nativas do motor e gerador do `autoexec_competitive.cfg`.
  - `notes/lithtech-engine-cvars-and-competitive-tuning.md` — Documentação técnica das cvars e otimizações de taxa de quadros e latência.

### [ARCH] Autonomous RE Agent
- **Status:** implementado (2026-11-02)
- **Referência:** `notes/autonomous-re-agent-architecture.md`
- **Script:** `scripts/re-router.py` atualizado com modo local offline (`--local <target>`) e suporte a GitHub issues.

---

## Backlog de ideias

### Analytics SDK Internals
Analisar como SDKs de analytics mobile (Amplitude, Mixpanel, Firebase Analytics) coletam e enviam dados. Relevante para o perfil Meta/Data Analyst.
- **Alvos potenciais:** app Android com SDK embutido
- **Ferramenta:** REA (APK) + captura de rede

### Data Pipeline Format RE
Entender os formatos internos de pipelines de dados (Parquet, Arrow, Delta Lake) a nível de binário.
- **Ferramenta:** REA (binários estáticos + .NET assemblies)

### BI Tool Internals
Inspecionar como ferramentas de BI (Tableau, Looker, Power BI) processam consultas e geram visualizações.
- **Ferramenta:** REA (Electron/JS) para versões desktop

### ML Model Format Analysis
Analisar formatos de modelos (.gguf, safetensors, ONNX) — estrutura interna, metadados, arquitetura embarcada.
- **Ferramenta:** REA (model files) + Python

### Autonomous RE Agent (inspirado no dsh-superagent)
Prototipar um agente autônomo que recebe um binário/APK, executa análise REA em sessão isolada e commita um relatório em `notes/` automaticamente.
- **Status:** arquitetura definida → ver `notes/autonomous-re-agent-architecture.md`
- **Stack:** Python + REA MCP + GitHub API
- **Padrão:** Router (watch issues) → Worker (sessão isolada) → PR com nota RE

### Qlib — Análise Quantitativa + RE Interno
Duas frentes: (1) usar qlib como plataforma de econometria/quant com ML; (2) RE dos formatos internos de dados (HDF5, serialização de features).
- **Referência:** `notes/microsoft-qlib-quant-platform.md`
- **Conexão:** complementa o backlog "Data Pipeline Format RE"
- **Stack:** Python + qlib + REA (para RE dos formatos)

### [TOOLING] fast-decomp — avaliar em 2026-12-30 se maturar
Avaliar o descompilador experimental [`DimitriFourny/fast-decomp`](https://github.com/DimitriFourny/fast-decomp) como complemento ao Ghidra 12.1.4 / REA no pipeline de RE de `TheRaw.exe`, `GameClient.dll`, `Engine_Server.dll` e `GameServer.dll`.
- **Status:** backlog — reavaliar em 30 dias (2026-12-30) para checar se o projeto amadureceu (releases estáveis, suporte x86 PE, qualidade da saída C).
- **Critérios de adoção:** (1) suporte x86 32-bit PE; (2) saída C reconhecível vs Ghidra; (3) velocidade ≥ 2x Ghidra em funções isoladas; (4) tooling CLI reproduzível.
- **Teste piloto quando maturar:** rodar contra `GameClient.dll::IsPacketerrorMessage (0x10191740)` e `CSoundEventEnv (TheRaw.exe @ 0x007F4D40)` e comparar com nossas descompilações já validadas.

---

## Concluídos
- **2026-11-02:** Conclusão do mapeamento da cifra de rede Hermit (CRC32), handshake de login e lançamento do Control Center nativo LithTech no GitHub ([Gleidisonjr/district187-reverse-engineering](https://github.com/Gleidisonjr/district187-reverse-engineering)).
- **2026-11-30 (commit `f4eb31d`):** Fase 18 — motor de áudio FMOD nativo de armas (`CSoundEventEnv @ 0x007F4D40` + `extract_fmod_runtime.py` 31 arquivos / 109.86 MB) e equip ao vivo `AK47 Gold` / `M4a1 Gold` validados E2E (`17/17 PASS`).
- **2026-11-30 (commits `3d1cd73`, `d9be53c`, `5fc879a`, `4b30919`):** Fases 19/20/21 — Room Info + scoreboard + Frida combat audio; 3 ferramentas de modding runtime Frida (HUD, weapon tuner, FMOD expansion); blueprint das 26 cenas; suíte de performance Win11/DXVK/ReShade (3027 linhas).
- **2026-12-05 (commit `ea0c78c`):** BREAKTHROUGH AUTOLOGIN — root cause do crash `0xd796e` (shield `mem_patch` corrompendo IEEE-754 `12000.0f`), Scaleform rejeitando 100% dos inputs sintéticos, solução via `--autologin` server-side disparando cadeia de 11 pacotes (3125 B).
- **2026-12-07:** Fase 22 — AUTOLOGIN validado E2E em sessão humana real + shield JS `SyntaxError` consertado + shield confirmado como obrigatório pra IN-GAME + gotchas do `TheRawServer.exe` (auto-taskkill do Hermit, CTRL_CLOSE_EVENT) documentados.
