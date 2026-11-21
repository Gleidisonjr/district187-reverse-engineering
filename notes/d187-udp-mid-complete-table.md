# District 187: Sin Streets — Tabela Completa de Message IDs (MID) UDP LithTech Jupiter EX

**Alvo:** `targets/district-187/client-rebirth/` (`TheRaw.exe`, `Game/GameClient.dll`, `Game/GameServer.dll`, `Engine_Server.dll`)  
**Compilado por:** RE estática de múltiplas sessões (2026-11-19 / 2026-11-20)  
**Fontes:** `notes/d187-lithtech-udp-mid-protocol.md`, `notes/d187-gameserver-player-spawn-and-mission-state.md`, `notes/d187-black-screen-loading-scene-and-render3d-analysis.md`, `notes/d187-3d-world-entry-and-onenterworld-analysis.md`, `notes/d187-bot-ai-implementation.md`, `notes/d187-spawn-system-implementation.md`, `scripts/d187_dedicated_gateway.py`, `targets/district-187/data/lithtech_udp_mid_protocol.json`, `targets/district-187/traffic/trace_3d_packets.log`

---

## 1. Contexto: Duas Camadas de Protocolo

District 187 usa **dois protocolos distintos e independentes**:

| Camada | Transporte | Porta | Nomenclatura | Propósito |
|---|---|---|---|---|
| **Hermit TCP** | TCP | 12000 | Opcodes de 32 bits (`0x110101`..`0x510203`) | Login, lobby, matchmaking, loja, clã, chat |
| **LithTech UDP** | UDP | 27888 | MIDs de 8 bits (`0x01`..`0xFF`) | Sincronização 3D em-jogo: posição, spawn, armas, dano, estado |

Este documento cobre **exclusivamente os MIDs UDP da porta 27888**. Os 326 opcodes Hermit TCP estão documentados em `notes/district-187-full-network-protocol-specification.md`.

### Formato do Datagrama UDP (LithTech Jupiter EX)

```
[Opcode : uint8]  [Seq/Flags : uint8]  [Payload : N bytes]
```

A `Engine_Server.dll` serializa os MIDs internamente via `ILTMessage_Write` (baseado em bits) e os entrega ao `IClientShell::OnMessage` no cliente. O primeiro byte do payload desencapsulado é o MID. Tabela de dispatch em `TheRaw.exe @ 0x0085C760` (inicializada em `0x0047E3A0`).

---

## 2. Tabela Principal: MIDs Confirmados por RE Estática

Ordenados por valor hexadecimal.

| Hex | Dec | Nome | Dir | Handler VA | Payload | Propósito |
|---|---:|---|---|---|---|---|
| `0x01` | 1 | `LITHTECH_PKT_PING` | C→S | — | `[seq:B][4s]` | Ping de conectividade ao servidor UDP; espera Pong (`0x02`) |
| `0x02` | 2 | `LITHTECH_PKT_PONG` | S→C | — | `[seq:B][4s"PONG"][uint32 timestamp]` | Resposta ao Ping |
| `0x06` | 6 | `SMSG_PROTOCOL_HELLO` | S→C | `TheRaw.exe 0x0047XXXX` | variável | Handshake de protocolo UDP (observado no `trace_3d_packets.log`, count=1) |
| `0x07` | 7 | `SMSG_PROTOCOL_ACK` / `OnClientObjectID` | S→C | `TheRaw.exe 0x0047D5FE` | — | ACK de protocolo / entrega de ClientObjectID (pkt_id=7, count=1 em trace) |
| `0x08` | 8 | `SMSG_CHANGE_OBJECT` | S→C | `TheRaw.exe 0x0047DB2D` via `0x004142CA` | variável | Update de objeto existente — posição, rotação, estado de animação; count=3 no trace |
| `0x09` | 9 | `SMSG_WORLD_LOADED` (C→S ACK) | C→S | emitido por `DoLoadWorld` em sucesso | — | Cliente confirma que o mundo foi carregado com sucesso (`DoLoadWorld @ 0x00418BFB` envia pkt 9 ao servidor) |
| `0x0A` | 10 | `SMSG_UNGUARANTEED_UPDATE` | S→C | `TheRaw.exe 0x0047DBFF` | variável | Update não-garantido: posição/rotação de alta frequência (count=5 no trace) |
| `0x0C` | 12 | `SMSG_YOURID` | S→C | `TheRaw.exe 0x0047D409` | uint16 clientID | Atribui o ID do cliente UDP; loga `"Got ID packet (%d)"` |
| `0x0D` | 13 | `SMSG_MESSAGE` / `IClientShell::OnMessage` | S→C | `TheRaw.exe 0x0047E309` → `[0x85CB64]+0x4C` | MID (8 bits) + payload | Encapsulador de mensagens de jogo — despacha para `IClientShell::OnMessage`, que roteia para os handlers MID específicos (0x57, 0x60, 0x67, 0x69, 0x8C, 0x8E, 0xA7, 0xA8, 0xC4, 0xCA, 0xE6, 0xED, etc.) |
| `0x0F` | 15 | `SMSG_POSITION_UPDATE` | S→C | `TheRaw.exe 0x0047XXXX` | `[float x][float y][float z]` + extras | Update de posição — mais frequente no trace (count=5); provavelmente tick de movimento |
| `0x10` | 16 | `LITHTECH_PKT_CONNECT_REQ` | C→S | — | — | Handshake de conexão UDP — cliente solicita slot no servidor |
| `0x11` | 17 | `LITHTECH_PKT_CONNECT_RESP` | S→C | — | `[uint32 player_id][uint32 port][32s banner]` | Servidor aceita conexão e atribui player slot |
| `0x18` | 24 | `SMSG_WORLD_START` / `SMSG_LOADWORLD` | S→C | `TheRaw.exe 0x0047E06A` → `DoLoadWorld @ 0x00418BFB` | string worldname | Servidor instrui cliente a carregar o mundo 3D (pkt_id=24, count=5 no trace; retorna `LT_MISSINGWORLDFILE`/`LT_INVALIDWORLDFILE` em falha, `0x29`/`0x2A`; em sucesso envia pkt `0x09` ao servidor) |
| `0x20` | 32 | `LITHTECH_PKT_HEARTBEAT` | C→S/S→C | — | `[uint32 timestamp]` | Keepalive de sessão UDP |
| `0x30` | 48 | `LITHTECH_PKT_PLAYER_UPDATE` | C→S | `d187_dedicated_gateway.py` | `[float x][float y][float z]` | Player position/input update (definido no gateway Python) |
| `0x31` | 49 | `SN_Spawn` (gateway) | S→C | `NavMeshBotDirector` | `[uint32 bot_id][uint8 team][uint16 weapon_id][float x/y/z]` + 0xD8 NetClientData | Spawn de bot com NetClientData (gateway autônomo Python) |
| `0x32` | 50 | `SN_Move` (gateway) | S→C | `NavMeshBotDirector` | `[uint32 bot_id][float x/y/z][uint16 hp]` | Atualização de posição de bot (gateway Python, 10Hz) |
| `0x40` | 64 | `LITHTECH_PKT_COMBAT_EVENT` | S→C | — | variável | Evento de combate genérico |
| `0x41` | 65 | `SN_Fire` (gateway) | S→C | `NavMeshBotDirector` | `[uint32 bot_id][uint32 target_id][uint16 weapon_id][uint32 tick]` | Tiro disparado por bot |
| `0x42` | 66 | `SN_Hit` (gateway) | S→C | `NavMeshBotDirector` | `[uint32 attacker_id][uint32 victim_id][uint16 weapon_id][uint16 dmg][uint8 headshot]` | Dano aplicado |
| `0x43` | 67 | `SN_Kill` (gateway) | S→C | `NavMeshBotDirector` | `[uint32 killer_id][uint32 victim_id][uint16 weapon_id][uint8 headshot]` | Kill confirmado |
| `0x57` | 87 | `MID_OBJECTIVE_SYNC` | S→C | `GameServer.dll 0x100E2FC0` | `[uint8 0x57][uint8 0x0F][1 bit active][uint16 val][uint16 0xFFFF]` | Sincronização de objetivo/timer de missão. Só transmitido se `byte[pMissionMgr + 0x1D0] != 0`. Payload: sub-ID `0x0F`, bit de ativo, valor `uint16`, marcador `0xFFFF`. Não bloqueia câmera nem spawn. |
| `0x60` | 96 | `MID_PLAYEROBJ_STATE` (server-side enum) | S→C | `GameServer.dll CPlayerObj 0x1007C4B9` | `uint8 state` | Estado interno de `CPlayerObj::m_eState` no servidor: `0=PS_ALIVE`, `4=PS_DEAD`. Enviado por `CPlayerObj::Respawn()` (`0x1007C350`). **NOTA:** Este é o enum do servidor; o MID que o *cliente* processa para controlar o render 3D é `0x67`, não `0x60`. |
| `0x67` | 103 | `MID_PLAYER_STATE_CHANGE` | S→C | `GameClient.dll 0x10027A70` → `CPlayerMgr::HandleMsgPlayerStateChange (0x1021D8F0)` | `uint8 ePlayerState` | Estado do jogador do ponto de vista do *cliente*. Handler registrado em `0x10027468`. Payload: 1 byte — `1=Alive`, `2=Dying_Start`, `3=Dying_Stage2`, `4=Dead`, `5=Spectator`. **Gate crítico para render 3D:** `CGameClientShell::Render (0x10234F60)` e `CInGameLoadingHandler::Update (0x1016D520)` exigem `m_ePlayerState != 0`. |
| `0x69` | 105 | `MID_CLIENT_LOADED` / spawn trigger | C→S | `GameServer.dll 0x1004FE40` (despachado em `0x10054EE2`) | opaque (engine-internal) | Enviado pelo cliente após `eClientConnectionState_InWorld`. Com `m_bStandalone=1`: seta `CPlayerObj+0x934=1` e `CPlayerObj+0x935=1` → `Respawn()` no próximo tick. Com `m_bStandalone=0` (padrão): envia TCP `0x230103` ao RoomServer e NÃO seta `+0x935` (bloqueio). |
| `0x6D` | 109 | `MID_PLAYEROBJ_SYNC` | S→C | `GameServer.dll` (emitido por `CPlayerObj::Respawn 0x1007C350`) | variável | Sincronização de `CPlayerObj` após respawn — envia posição inicial, HP e estado de arma. Emitido junto com `MID 0xE6` pela função `Respawn`. |
| `0x80` | 128 | `ACK_GENERIC` (gateway) | S→C | `DedicatedUDPGateway` | `[uint8 0x80][seq]` | ACK genérico para opcodes não mapeados (gateway Python autônomo) |
| `0x8C` | 140 | `MID_LOADING_STATE` | S→C | `GameServer.dll 0x100345B8` | variável | Enviado na sequência `eClientConnectionState_Loading (state 9)`. Parte da máquina de estados de conexão. |
| `0x8E` | 142 | `MID_LOADING_COMPLETE` | S→C | `GameServer.dll 0x10057100` | variável | Enviado na sequência de loading para indicar ao cliente que o servidor concluiu seu lado do carregamento. |
| `0xA7` | 167 | `MID_SPAWN_ACK` / resposta de spawn | S→C | `GameServer.dll 0x10054140` | variável | Resposta do servidor ao `MID 0xA8` do cliente. Handler em `case 9 @ 0x10054FFB` → `0x10054140` em `OnMessage`. |
| `0xA8` | 168 | `MID_REQUEST_SPAWN` | C→S | `GameClient.dll CPlayerMgr::OnEnterWorld 0x10217B40` → `g_pLTClient->SendToServer` | — | Enviado pelo cliente em `OnEnterWorld` se `HUD::CUserInfo::GetLocalPlayerInfo() != NULL` e `[user+0x10] == 0` (não-observador). Aciona a criação do `CPlayerObj` no servidor. **Requer `SN_BaseUserList (0x222112)` válido antes.** |
| `0xC4` | 196 | `MID_MISSION_STATE` | S→C | `GameServer.dll 0x100DE850` (chamado em `0x10034A94`) | `uint8 m_eMissionState` | Estado da missão no servidor (`g_pServerMissionMgr + 0x58`). Enviado na sequência de `eClientConnectionState_Hello`. Valores: `0=Init`, `1=PrePlay/Ready`, `2=InPlay`, `3=PostPlay`, `4=InPlay_alt`. |
| `0xCA` | 202 | `MID_CLIENT_SLOT_INFO` | S→C | `GameServer.dll 0x10034AA2..0x10034DF8` | variável | Dados de slot e ID do cliente no servidor. Enviado na sequência de `eClientConnectionState_Hello`. |
| `0xE6` | 230 | `MID_PLAYEROBJ_WEAPONS` | S→C | `GameServer.dll` (emitido por `CPlayerObj::Respawn 0x1007C350`) | variável | Sincronização de armas do jogador após respawn. Emitido junto com `MID 0x6D` em `CPlayerObj::Respawn`. |
| `0xE9` | 233 | `MID_GAMESERVER_MSG_E9` | C→S | `GameServer.dll 0x100509a3` | desconhecido | Handler mapeado no switch principal `CGameServerShell::OnMessage (0x1004FD70)`. Payload não dissecado. |
| `0xEA` | 234 | `MID_GAMESERVER_MSG_EA` | C→S | `GameServer.dll 0x10050a05` | desconhecido | Handler mapeado no switch principal. Payload não dissecado. |
| `0xEB` | 235 | `MID_GAMESERVER_MSG_EB` | C→S | `GameServer.dll 0x10050a5b` | desconhecido | Handler mapeado no switch principal. Payload não dissecado. |
| `0xEC` | 236 | `MID_GAMESERVER_MSG_EC` | C→S | `GameServer.dll 0x10050c6c` | desconhecido | Handler mapeado no switch principal. Payload não dissecado. |
| `0xED` | 237 | `MID_CLIENTCONNECTION` | S→C | `GameServer.dll 0x10050a97` / `GameClient.dll HandleClientConnect (0x10023720)` | `uint8 MID + uint8 state + payload por estado` | Máquina de estados de conexão do cliente. Dispatcher em `ClientConnectionMgr::OnMessage (0x10096660)`. Ver §3 para estados detalhados. |
| `0xEE` | 238 | `MID_CLIENTCONNECTION_B` | S→C ou C→S | `GameServer.dll 0x10050b23` | desconhecido | Handler adicional de conexão. `GameClient.dll` refere como `MID_CLIENTCONNECTION` em `HandleClientConnect_Hello (0x10023720)` — pode ser o mesmo MID visto de outra direção ou um estado adicional. |
| `0xEF` | 239 | `MID_GAMESERVER_MSG_EF` | C→S | `GameServer.dll 0x10050bc0` | desconhecido | Handler mapeado no switch principal. Payload não dissecado. |
| `0xFF` | 255 | `LITHTECH_PKT_DISCONNECT` | C→S/S→C | `DedicatedUDPGateway` | — | Notificação de desconexão |

---

## 3. `MID_CLIENTCONNECTION` (`0xED`) — Estados da Máquina de Conexão

O MID `0xED` é um multiplex de estados de conexão. Cada envio inclui `uint8(0xED)` + `uint8(state)` + payload específico.

| State | Nome | VA Emissor (`GameServer.dll`) | Descrição |
|---|---|---|---|
| `3` | `eClientConnectionState_Hello` | `0x100349A0` | Envia: versão do protocolo + `HRECORD GameMode` + **string `m_sCurLevel`** (nome do mapa SEM `.World00p`). Cliente chama `SetCurrentWorld(buf)` → `CMissionMgr::SetCurrentWorld`. **Crítico:** se `m_sCurLevel == ""`, o cliente loga `"Missing LoadingImage String"` e fica em tela preta. |
| `4` | `eClientConnectionState_KeyChallenge` | — | Desafio criptográfico de chave. |
| `5` | `eClientConnectionState_CRCCheck` | — | Verificação de CRC do `GameClient.dll`. `GameServer.dll` concatena `\Game\GameClient.dll` ao diretório do executável e compara CRC32 com o do cliente. |
| `6` | `eClientConnectionState_Overrides` | — | Envio de overrides de configuração. |
| `8` | `eClientConnectionState_LoggedIn` | `0x10034300` | Confirmação de login no servidor. |
| `9` | `eClientConnectionState_Loading` | `0x100344C0` | Inicio do carregamento do mapa. Seguido de `MID 0x8C` e `MID 0x8E`. |
| `11` | `eClientConnectionState_InWorld` | `0x100346B0` | Mundo carregado no servidor. Payload: `uint8(g_pServerMissionMgr + 0x0C)`. Após receber este estado, o cliente envia `MID 0xA8` para solicitar spawn. |

---

## 4. Sequência Mínima de MIDs para Spawn com Câmera 3D Ativa

Ordem obrigatória para sair da tela preta e entrar em combate 3D:

```
S→C  MID 0xED state 3  (Hello + nome do mapa não-vazio)
S→C  MID 0xC4          (estado de missão >= 1)
S→C  MID 0xCA          (slot/ID do cliente)
S→C  MID 0xED state 8  (LoggedIn)
S→C  MID 0xED state 9  (Loading)  → S→C MID 0x8C → S→C MID 0x8E
S→C  MID 0xED state 11 (InWorld)
     [SMSG_WORLD_START / pkt 24 → cliente carrega mapa → envia pkt 9 ao servidor]
     [SN_BaseRoomInfo (0x222111) + SN_BaseUserList (0x222112) via Hermit TCP]
C→S  MID 0xA8          (CPlayerMgr::OnEnterWorld → RequestSpawn)
S→C  MID 0xA7          (servidor ACK de spawn → cria CPlayerObj)
C→S  MID 0x69          (cliente enviado pelo engine: ClientLoaded)
S→C  MID 0x67 state=1  (PS_ALIVE → fecha CInGameLoadingHandler, ativa RenderCamera)
S→C  MID 0x6D          (PlayerObj sync — posição inicial)
S→C  MID 0xE6          (armas padrão)
```

**Dependência crítica de `SN_BaseUserList`:**
- `HUD::CUserInfo::GetMyInfo() (0x1018E180)` é gate de render. Só retorna não-NULL se `SN_BaseUserList (0x222112)` foi recebido com `user_id=0` e nickname idêntico ao de `SN_UserInfo`.
- `SN_BaseRoomInfo (0x222111)` DEVE ser enviado **antes** de `SN_BaseUserList` para inicializar `TeamMgr[+0x30/+0x31/+0x32]`.

---

## 5. UDP Packet IDs Observados no Traffic Trace (`trace_3d_packets.log`)

Captura da sessão real `TheRaw.exe` ↔ `D187_ServerHost.exe` em `16:35:56`:

| pkt_id (dec) | pkt_id (hex) | Contagem | Handler / Nome provável |
|---:|---|---:|---|
| `6` | `0x06` | 1 | `SMSG_PROTOCOL_HELLO` / protocolo handshake |
| `7` | `0x07` | 1 | `OnClientObjectID` (`0x0047D5FE`) |
| `8` | `0x08` | 3 | `SMSG_UPDATE` / `SMSG_CHANGE_OBJECT` (`0x0047DB2D`) |
| `9` | `0x09` | — | `SMSG_WORLD_ACK` (C→S, emitido em resposta ao pkt 6) |
| `10` | `0x0A` | 5 | `SMSG_UNGUARANTEEDUPDATE` (`0x0047DBFF`) |
| `12` | `0x0C` | — | `SMSG_YOURID` (`0x0047D409`) |
| `13` | `0x0D` | — | `SMSG_MESSAGE` / `IClientShell::OnMessage` (`0x0047E309`) |
| `15` | `0x0F` | 5 | posição/update (alta frequência) |
| `24` | `0x18` | 5 | `SMSG_LOADWORLD` (`0x0047E06A` → `DoLoadWorld`) |

**Nota sobre `SMSG_LOADWORLD` (pkt_id=24 = `0x18`):** O handler em `0x0047E06A` chama `DoLoadWorld @ 0x00418BFB`. Em caso de falha: retorna `0x29` (`LT_MISSINGWORLDFILE`) ou `0x2A` (`LT_INVALIDWORLDFILE`). Em caso de sucesso: envia pkt `0x09` ao servidor.

---

## 6. MIDs da `CGameServerShell::OnMessage` — Switch Table Completo

Handler principal: `CGameServerShell::OnMessage @ 0x1004FD70` (slot `[6]` da vtable `0x1019220C` em `GameServer.dll`).  
Jump table em `0x10050d74`, base MID = `232 (0xE8)`, span = 7 casos ativos:

| Hex | Dec | Handler VA (`GameServer.dll`) | Descrição (parcial por RE) |
|---|---:|---|---|
| `0xE8` | 232 | `0x10050947` (fallthrough/default) | Default / sem handler real |
| `0xE9` | 233 | `0x100509a3` | Handler ativo — payload não dissecado |
| `0xEA` | 234 | `0x10050a05` | Handler ativo — payload não dissecado |
| `0xEB` | 235 | `0x10050a5b` | Handler ativo — payload não dissecado |
| `0xEC` | 236 | `0x10050c6c` | Handler ativo — payload não dissecado |
| `0xED` | 237 | `0x10050a97` | `MID_CLIENTCONNECTION` — redireciona para `ClientConnectionMgr::OnMessage (0x10096660)` |
| `0xEE` | 238 | `0x10050b23` | Handler adicional de conexão |
| `0xEF` | 239 | `0x10050bc0` | Handler ativo — payload não dissecado |

**Nota:** A switch table da `CGameServerShell::OnMessage` cobre apenas os MIDs `0xE8..0xEF`. Os demais MIDs recebidos do cliente (como `0x69`, `0xA8`) são despachados em `OnMessage (0x10054DD0)` — slot `[10]` da vtable — via `0x10054EE2` para o handler `0x1004FE40`.

---

## 7. Seção: MIDs Desconhecidos / Não Confirmados

MIDs vistos em trace ou referenciados em notas sem payload confirmado:

| Hex | Dec | Referência | Status |
|---|---:|---|---|
| `0x06` | 6 | `trace_3d_packets.log pkt_id=6` | Visto 1x; handler não localizado por VA. Provavelmente `SMSG_PROTOCOL_VERSION` ou `SMSG_HELLO`. |
| `0x0C` | 12 | `TheRaw.exe 0x0047D409 "Got ID packet (%d)"` | Confirmado em código, não visto no trace desta sessão. |
| `0xE9` | 233 | `GameServer.dll 0x100509a3` | Handler existe, payload não dissecado. Pode ser mensagem de cliente durante jogo. |
| `0xEA` | 234 | `GameServer.dll 0x10050a05` | Idem. |
| `0xEB` | 235 | `GameServer.dll 0x10050a5b` | Idem. |
| `0xEC` | 236 | `GameServer.dll 0x10050c6c` | Idem. Span maior no jump table — pode ser handler de colisão/física. |
| `0xEE` | 238 | `GameServer.dll 0x10050b23` | Pode ser variante de `MID_CLIENTCONNECTION` enviada pelo cliente ao servidor. |
| `0xEF` | 239 | `GameServer.dll 0x10050bc0` | Handler existe, payload não dissecado. |

---

## 8. Seção: C4 Bomb / Round System — MIDs Relacionados

O sistema de bomba C4 e round end opera sobre dois protocolos em paralelo:

### Via Hermit TCP (opcodes de 32 bits — documentados em `district-187-full-network-protocol-specification.md`)

| Opcode TCP | Nome | VA | Propósito |
|---|---|---|---|
| `0x230104` | `SN_Revive` | `0x100cb960` | Revivência de jogador (modos com respawn) |
| `0x230124` | `SN_Kill` | `0x100ca700` | Kill confirmado pelo servidor Hermit |
| `0x230136` | `SN_Bomb` | `0x100ca610` | Evento de bomba: plant, defuse, explosão |
| `0x230142` | `SN_FlexibleCapture` | `0x100ca670` | Captura de objetivo flexível |
| `0x230151` | `SN_Captin` | `0x100ca2e0` | Evento de capitão/VIP |
| `0x230162` | `SN_Escape` | — | Evento de fuga |

**`SN_Bomb (0x230136)` — `CDispatch_NBattle_NGame_SN_Bomb (0x100ca610)`:**  
Handler na família `NBattle/NGame`. Recebido via Hermit TCP (protocolo de lobby/matchup). Atualiza HUD de bomba, contagem regressiva e resultado de round no cliente.

### Via UDP LithTech (MIDs de 8 bits — porta 27888)

Os MIDs UDP diretos de bomb/round não foram isolados na RE estática atual. As interações de round end, plant e defuse provavelmente chegam encapsuladas em `SMSG_MESSAGE (pkt 13 / 0x0D)` → `IClientShell::OnMessage`, que roteia para handlers internos do `GameClient.dll` ou `GameServer.dll`.

**Hipótese baseada em padrão LithTech Jupiter EX:**
- `MID ~0x70..0x7F` — faixa provável para eventos de round (plant, defuse, explode, round_win, round_lose) com base em jogos do mesmo motor.
- `MID 0x57 sub-ID 0x0F` — sincronização de objetivo/timer (`GameServer.dll 0x100E2FC0`), que inclui `bit ativo` + `uint16 tempo restante`. Provavelmente alimenta o HUD de timer de bomba.

**Para confirmar:** Capturar traffic UDP durante um round completo com `d187_dedicated_gateway.py --relay-port 27889` e analisar os opcodes de `SMSG_MESSAGE (0x0D)` para isolar os sub-MIDs de bomb/round.

---

## 9. NetClientData (`0xD8` bytes) — Payload de Spawn

Enviado pelo cliente ao servidor quando `MID 0x69` é processado. Layout confirmado em `GameServer.dll CPlayerObj::PreCreate (0x1007B800)` e `ClientData::GetBaseModel (0x1004D020)`:

| Offset | Tipo | Conteúdo |
|---|---|---|
| `+0x00` | `uint32 LE` | player_id / bot_id |
| `+0x04` | `uint32 LE` | team index (0=SWAT, 1=GANG) |
| `+0x08` | `char[25]` | nickname (null-padded) |
| `+0x21` | `char[25]` | clan name (null-padded) |
| `+0x38` | `char[8]` | team string (`"SWAT\0"` ou `"GANG\0"`) |
| `+0x6C + teamIdx*0x48` | `uint32` | avatar HRECORD do GADB (`0` = fallback `engine\default.Model00p`) |

---

## 10. Limitações da Análise

- Os MIDs `0xE9..0xEB`, `0xEE`, `0xEF` têm handlers confirmados mas payloads não dissecados (análise estática sem execução instrumentada).
- Os MIDs de round/bomb via UDP (`0x0D` encapsulados) não foram isolados — requer captura de traffic com servidor nativo rodando uma partida completa.
- `MID 0x60` aparece em notas antigas como "MID_PLAYER_STATE_CHANGE do servidor" — isso refere ao **enum interno de `CPlayerObj::m_eState`** no `GameServer.dll`, não a um MID UDP enviado ao cliente. O MID UDP real é `0x67`.
- O gateway Python (`d187_dedicated_gateway.py`) usa opcodes `0x01..0xFF` em esquema próprio compatível com o formato `[opcode:B][seq:B][payload]` — estes opcodes gateway (0x30..0x43, 0x80, 0xFF) são internos ao modo autônomo e não são processados pelo `GameClient.dll` nativo.

---

## 11. Próximos Passos para Completar a Tabela

1. **Disassembly dos handlers `0xE9..0xEF`** em `GameServer.dll` — analisar os primeiros 20 bytes de cada handler VA para identificar o `ILTMessage_Read::ReadXxx` correspondente.
2. **Captura live de round completo** com `d187_dedicated_gateway.py --relay-port 27889` para isolar os MIDs de bomb plant/defuse/explode via `SMSG_MESSAGE (0x0D)`.
3. **Confirmar MIDs `0x06`, `0x07`, `0x09`, `0x0C`, `0x0F`** com breakpoints em `TheRaw.exe @ 0x0085C760` durante uma sessão real com `D187_ServerHost.exe`.
4. **Extração de HRECORD de personagem** do `TheRaw.Gamdb00p` via `scripts/inspect_gamdb00p.py` para preencher `NetClientData + 0x6C` e corrigir `engine\default.Model00p`.
