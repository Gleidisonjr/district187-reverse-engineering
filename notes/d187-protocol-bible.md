# D187 Protocol Bible
> **Alvo:** District 187: Sin Streets (S2 Online / S2 Rebirth) — Motor LithTech Jupiter EX  
> **Atualizado:** 2026-11-20 — Cobertura: 326/326 opcodes TCP Hermit + MIDs UDP mapeados  
> **Fontes:** RE estático + RE de memória viva de `TheRaw.exe`, `GameClient.dll`, `GameServer.dll`

---

## 1. Arquitetura de Rede

| Camada | Protocolo | Porta | Propósito |
|---|---|---|---|
| **Lobby / Auth** | TCP Hermit + cifra de fluxo CRC32 | 12000 | Login, servidor, canal, sala, inventário, chat |
| **Battle / 3D** | UDP LithTech Jupiter EX (MID_*) | 27888 | Movimento, dano, spawn, sincronia de posição |

### 1.1 Cifra de Fluxo Hermit (Stream Cipher)

- **Tipo:** Cifra de fluxo XOR proprietária, NOT RC4 nem TLS
- **Tabela de lookup:** IEEE 802.3 CRC32 (`0xEDB88320`) em `TheRaw.exe @ 0x00802A58` (1 KB)
- **Chave base:** `0x0F` (negociada durante handshake)
- **Fórmula de cifragem/decifragem (bytes `4..N-1`):**
  ```
  C[i] = P[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ 0x0F
  ```
- **Bytes `0..3`:** `uint32 BE` = CRC32 do payload cifrado `C[4..N-1]`
- **Limite de buffer:** Máximo `0x400` (1024) bytes por pacote — verificado em `0x004FF660`

### 1.2 Cabeçalho Hermit — 16 Bytes (Big-Endian)

Descoberto em `Hermit::Session::Waiter::TCP @ 0x0050BB10`:

```
+0x00 (4B, uint32 BE): CRC32 sobre bytes cifrados [4..Len-1]
+0x04 (2B, uint16 BE): Sequence Number
                       - Pacotes de controle (0x2008x): seq = 0 (fixo)
                       - Todos os demais pacotes de jogo: seq monotônico (1, 2, 3, ...)
+0x06 (2B, uint16 BE): Total Packet Length = 16 + sizeof(payload)
+0x08 (4B, uint32 BE): Session ID (ex: 0x04034992)
+0x0C (4B, uint32 BE): Packet Opcode (32 bits)
+0x10 (N bytes)      : Payload binário (Little-Endian internamente)
```

**Regra crítica de sequência** (descoberta RE de memória viva):
O `Hermit::Session::Waiter::TCP` (`0x0050BB10`) descarta e libera qualquer pacote cujo `seq` não corresponda ao `expected_seq` local. A cada pacote de jogo recebido, o servidor deve incrementar `seq` monotonicamente. Sem isso o cliente não entrega os pacotes para `GameClient.dll` — causa do "Please wait..." infinito original.

---

## 2. Handshake de Conexão (Opcodes 0x2008x)

Esses pacotes de controle sempre têm `seq = 0` e NÃO incrementam o contador do servidor.

| Passo | Opcode | Direção | Tamanho | Descrição |
|---|---|---|---|---|
| 1 | `0x20080` | Client → Server | 20 B | Handshake Request — payload: `uint32 ClientTimestamp` em `+0x10` |
| 2 | `0x20081` | Server → Client | 32 B | Handshake Response — `DW0=ServerSeed`, `DW1=EchoClientTS`, `DW2=0`, `DW3=KeyLE (0x0F LE)` |
| 3 | `0x20082` | Client → Server | 24 B | Handshake ACK |
| 4 | `0x20083` | Server → Client | 20 B | Handshake Pong / Session OK |
| 5+ | `0x20090` | Client → Server | 20 B | Keepalive Ping |
| 5+ | `0x20083` | Server → Client | 20 B | Keepalive Pong |

**Detalhes críticos do `0x20081`:**
- `DW1` DEVE ser o eco exato do `ClientTimestamp` enviado no `0x20080` (offset `+0x10`). Se `DW1 = 0` e o cliente rodou por mais de 30 segundos, `dwDelay > 30000 ms` dispara desconexão por timeout em `0x4fdd70`.
- `DW3` DEVE ser empacotado como `uint32 Little-Endian` (`struct.pack('<I', 0x0F)` = `b'\x0f\x00\x00\x00'`). Se for Big-Endian, o cliente deriva chave `0x00` e todos os pacotes ficam incorretamente cifrados.

---

## 3. Máquina de Estados — Fluxo Completo Login → InGame

```
[TCP Handshake: 0x20080↔0x20083]
        │
        ▼
[Auth: CQ_Login 0x110101 ou CQ_JoyGameLogin 0x110111]
        │  Servidor responde com SA_Login (0x110102) ou SA_JoyGameLogin (0x110112)
        │  payload[+0x00] uint16 = 0 (origin), payload[+0x02] uint32 = 0 (error_code)
        │
        ▼
[NLaunch Sync — enviar em sequência com seq crescente:]
  SN_UserInfo    (0x210101) → Nickname + ClanName
  SN_RankingInfo (0x210105) → Rank + Exp
  SN_ItemList    (0x210111) → Arsenal VIP (27B/item)
  SN_SlotInfo    (0x210113) → UIDs equipados (opcional)
  SN_Record      (0x210103) → Estatísticas K/D/HS (224B payload)
  SN_GroupList   (0x220107) → Grupo de servidor ("G1")
  SN_ServerList  (0x220108) → Servidor no grupo ("S2")
  SN_ServerInfo  (0x220101) → Detalhes do servidor (98B/entry)
  SN_ChannelList (0x220102) → Lista de canais (57B/entry)
  SN_LockEnd     (0x210121) → Dispara ChangeScene(0) [CServerListScene]
        │
        ▼
[CServerListScene — jogador seleciona servidor]
        │  CQ_EnterUser (0x220111) → channel_id
        │  SA_EnterUser (0x220112) → Dispara ChangeScene(2) [CLobbyScene]
        │  SN_UpdateInfoToChannelUser (0x220204) → Bitmask de salas
        │
        ▼
[CLobbyScene — jogador cria ou entra em sala]
        │  CQ_Create (0x220201) ou CQ_EnterUser (0x220231)
        │  SA_Create (0x220202) [só valida erros]
        │  SN_Info   (0x220203) → Dispara ChangeScene(3) [CRoomScene / "Bekleme Odası"]
        │
        ▼
[CRoomScene — sala de espera]
  Servidor envia:
  SN_UserList     (0x220233) → 49B/usuário, popula slots
  SN_ChangeLeader (0x220319) → Define o líder da sala
        │
        │  Líder pressiona F5 → cliente envia CN_StartButton (0x222103)
        │  Servidor responde com SN_HostConnect (0x420303)
        │
        ▼
[CMissionMgr::StartGameAsClient("127.0.0.1:27888")]
  Conexão UDP na porta 27888 → LithTech Jupiter EX (MID_* protocol)
        │
        ▼
[CInGameLoadingHandler → CInGameHandler (Scene 0xC)]
  Requer: SN_BaseUserList (0x222112) + MID 0x67 state=1 (PS_ALIVE)
```

---

## 4. Tabela de Cenas (`GameClient.dll @ 0x104ee4c0`)

| ID | Classe | VA | Descrição |
|---|---|---|---|
| `0` | `CServerListScene` | `0x10049be0` | Lista de servidores (após SN_LockEnd) |
| `1` | `CChannelListScene` | `0x10049d00` | Lista de canais |
| `2` | `CLobbyScene` | `0x10049bb0` | Lobby com lista de salas |
| `3` | `CRoomScene` / `CWaitRoomScene` | `0x10021030` | Sala de espera ("Bekleme Odası") |
| `4` | `CShopInvenScene` | `0x10030b70` | Inventário / Shop in-game |
| `5` | — | — | Shop Scene |
| `7` | — | — | Modo alternativo (SN_Info room_mode=5) |
| `8` | `CInGameLoadingHandler` | `0x104a2794` | Tela de loading 3D |
| `10` | `CLoginScene` | `0x10030b10` | Login (inicial) |
| `11` | `CCharCreateScene` | `0x10030bd0` | Criação de personagem |
| `12` / `0xC` | `CInGameHandler` | `0x1004a940` | Jogo 3D ativo |
| `13` | — | — | LuckyShop / Remodeling |

---

## 5. Opcodes TCP Hermit — 326 Pacotes Completos

### Convenções de Direção
- `CQ` — Client Query (cliente → servidor, pergunta)
- `SA` — Server Answer (servidor → cliente, resposta a CQ)
- `SN` — Server Notify (servidor → cliente, push unilateral)
- `CN` — Client Notify (cliente → servidor, push unilateral)
- `NN` — Notify/Notify (broadcast bidirecional)

### 5.1 Família `NAccount/NIdentity` (Auth — 0x11xxxx)

| Opcode | Dir | Nome (`tPacket_*`) | Handler VA | Payload |
|---|---|---|---|---|
| `0x110101` | CQ | `NAccount_NIdentity_CQ_Login` | — | 845B: username em `+0x10`, password em `+0x31` |
| `0x110102` | SA | `NAccount_NIdentity_SA_Login` | `0x100d7450` | 64B: `uint16[+0x10]=0`, `uint32[+0x12]=0` |
| `0x110111` | CQ | `NAccount_NIdentity_CQ_JoyGameLogin` | — | 845B: mesmo layout que `0x110101` |
| `0x110112` | SA | `NAccount_NIdentity_SA_JoyGameLogin` | `0x100d74a0` | 64B: `uint16[+0x10]=0`, `uint32[+0x12]=0` |
| `0x110121` | CN | `NAccount_NIdentity_CN_NetmarbleLoginData` | — | — |
| `0x110122` | CN | `NAccount_NIdentity_CN_NetmarbleLoginPCInfo` | — | — |
| `0x110123` | SA | `NAccount_NIdentity_SA_NetmarbleLogin` | `0x100d7540` | — |
| `0x110124` | CQ | `NAccount_NIdentity_CQ_Join` | — | — |
| `0x110125` | SA | `NAccount_NIdentity_SA_Join` | `0x10030c90` | — |
| `0x110151` | CQ | `NAccount_NIdentity_CQ_MenaLogin` | — | — |
| `0x110152` | SA | `NAccount_NIdentity_SA_MenaLogin` | `0x100d74f0` | — |

**Nota sobre `SA_Login` / `SA_JoyGameLogin`:** A função `0x10191740` (`IsPacketerrorMessage`) retorna `1` apenas quando `error_code != 0`. Com `error_code = 0`, a função retorna `0` (sem erro) e o handler aguarda a sequência `NLaunch` antes de desbloquear a UI.

### 5.2 Família `NLaunch/NLock` (Dados de Conta — 0x2101xx)

| Opcode | Dir | Nome | Handler VA | Payload Exato |
|---|---|---|---|---|
| `0x210101` | SN | `NLaunch_NLock_SN_UserInfo` | `0x100d7a70` | `+0x10..+0x28`: Nickname (25B null-padded); `+0x29..+0x41`: ClanName (25B null-padded) |
| `0x210103` | SN | `NLaunch_NLock_SN_Record` | `0x10031140` | 224B payload mínimo de stats K/D/HS |
| `0x210105` | SN | `NLaunch_NLock_SN_RankingInfo` | `0x10031110` | `+0x16` uint32 Rank; `+0x1A` uint32 Exp (mín 16B) |
| `0x210111` | SN | `NLaunch_NLock_SN_ItemList` | `0x10031000` | `+0x10` uint8 page_flag=0; `+0x11` uint8 count; `+0x12..` items 27B cada: `<QBIIIHI` |
| `0x210113` | SN | `NLaunch_NLock_SN_SlotInfo` | `0x100312b0` | 260B total (0x41 × 4B = 244B payload UIDs equipados) |
| `0x210121` | SN | `NLaunch_NLock_SN_LockEnd` | `0x10032f30` | 16B zeros — **Dispara ChangeScene(0)** |
| `0x210123` | SN | `NLaunch_NLock_SN_RecordMapList` | `0x10031200` | — |
| `0x210131` | SN | `NLaunch_NLock_SN_ShotdownToYouth` | `0x10030340` | — |
| `0x210141` | SN | `NLaunch_NLock_SN_NetCafeInfo` | `0x10030cc0` | — |
| `0x210151` | SN | `NLaunch_NLock_SN_ChatPunishInfo` | `0x10031730` | — |
| `0x210152` | SN | `NMatchup_NUser_SN_ChangeNickNameColor` | `0x10033520` | — |
| `0x210201` | CQ | `NLaunch_NFactory_CQ_CreateUser` | — | — |
| `0x210202` | SA | `NLaunch_NFactory_SA_CreateUser` | `0x10031bc0` | NÃO é SN_LockEnd! SA_CreateUser. |

### 5.3 Família `NMatchup/NChannel` (Servidores & Canais — 0x2201xx)

| Opcode | Dir | Nome | Handler VA | Payload Exato |
|---|---|---|---|---|
| `0x220101` | SN | `NMatchup_NChannel_SN_ServerInfo` | `0x1011eb80` | flag=0; server_count=N; entradas 98B: `+0` id[5]; `+5` server_code[5]; `+10` ip[16]; `+26` name[55]; `+81` uint32 id; `+85` uint16 port; `+87` uint16 cur; `+89` uint16 max; `+91` uint8 skip_flag=0; `+92` uint8 type=1 |
| `0x220102` | SN | `NMatchup_NChannel_SN_ChannelList` | `0x100ba790` | flag=0; channel_count; 5B server_code "S2\0\0\0"; entradas 57B: uint8 id; uint16 cur; uint16 max; uint8 type; uint32 status=0; char[43] name |
| `0x220107` | SN | `NMatchup_NChannel_SN_GroupList` | `0x100326f0` | flag=0; count; entradas 66B: char id[5]; char group_code[5]; char name[56] |
| `0x220108` | SN | `NMatchup_NChannel_SN_ServerList` | `0x10032810` | flag=0; count; entradas 20B: char id[5]; char group_code[5]; char server_code[10] |
| `0x220111` | CQ | `NMatchup_NChannel_CQ_EnterUser` | `0x10051f2e` | `+0x10` uint16=0; `+0x12` uint32=0; `+0x18` uint8 channel_id |
| `0x220112` | SA | `NMatchup_NChannel_SA_EnterUser` | `0x100ba640` | Dispara **ChangeScene(2)** [CLobbyScene] |
| `0x220113` | SN | `NMatchup_NChannel_SN_UserList` | `0x100ba860` | — |
| `0x220114` | CQ | `NMatchup_NChannel_CQ_LeaveUser` | `0x10174593` | — |
| `0x220115` | SA | `NMatchup_NChannel_SA_LeaveUser` | `0x100ba6a0` | — |
| `0x220116` | SN | `NMatchup_NChannel_SN_LeaveUser` | `0x100f8fc0` | — |
| `0x220121` | CQ | `NMatchup_NChannel_CQ_SearchUser` | — | — |
| `0x220122` | SA | `NMatchup_NChannel_SA_SearchUser` | `0x100d6bf0` | — |
| `0x220131` | CQ | `NMatchup_NChannel_CQ_AwayUser` | — | — |
| `0x220132` | SA | `NMatchup_NChannel_SA_AwayUser` | `0x100324c0` | — |
| `0x220151` | CQ | `NMatchup_NChannel_CQ_ViewDetailInfo` | — | — |
| `0x220152` | SA | `NMatchup_NChannel_SA_ViewDetailInfo` | `0x100313c0` | — |
| `0x220153` | SN | `NMatchup_NChannel_SN_ViewDetailInfo_Diary` | `0x101489c0` | — |
| `0x220154` | SN | `NMatchup_NChannel_SN_ViewDetailInfo_Progress` | `0x10148ac0` | — |
| `0x220161` | CQ | `NMatchup_NChannel_CQ_QuickJoin` | `0x10131ed2` | — |
| `0x220162` | SA | `NMatchup_NChannel_SA_QuickJoin` | `0x100d28a0` | — |

### 5.4 Família `NMatchup/NRoom` (Salas — 0x2202xx)

| Opcode | Dir | Nome | Handler VA | Payload / Notas |
|---|---|---|---|---|
| `0x220201` | CQ | `NMatchup_NRoom_CQ_Create` | — | Pedido de criação de sala |
| `0x220202` | SA | `NMatchup_NRoom_SA_Create` | `0x10139250` | Só valida erros — NÃO dispara ChangeScene |
| `0x220203` | SN | `NMatchup_NRoom_SN_Info` | `0x101393a0` | 224B — **Dispara ChangeScene(3)** (ver §6) |
| `0x220204` | SN | `NMatchup_NRoom_SN_UpdateInfoToChannelUser` | `0x100d59f0` | Bitmask de salas no canal |
| `0x220211` | CQ | `NMatchup_NRoom_CQ_ChangeBoundary` | `0x1013b8c6` | — |
| `0x220212` | SA | `NMatchup_NRoom_SA_ChangeBoundary` | `0x10139540` | — |
| `0x220213` | SN | `NMatchup_NRoom_SN_ChangeBoundary` | `0x101392f0` | — |
| `0x220215` | CQ | `NMatchup_NRoom_CQ_ChangeOption` | `0x1013b942` | — |
| `0x220216` | SA | `NMatchup_NRoom_SA_ChangeOption` | `0x101391f0` | — |
| `0x220217` | SN | `NMatchup_NRoom_SN_ChangeOption` | `0x10139cb0` | — |
| `0x220218` | CQ | `NMatchup_NRoom_CQ_ChangeName` | — | — |
| `0x220219` | SA | `NMatchup_NRoom_SA_ChangeName` | `0x101391e0` | — |
| `0x22021A` | SN | `NMatchup_NRoom_SN_ChangeName` | `0x10139b90` | — |
| `0x22021B` | CQ | `NMatchup_NRoom_CQ_ChangePassword` | — | — |
| `0x22021C` | SA | `NMatchup_NRoom_SA_ChangePassword` | `0x10139230` | — |
| `0x220221` | CQ | `NMatchup_NRoom_CQ_ChangeMapInfo` | `0x1013b86c` | — |
| `0x220222` | SA | `NMatchup_NRoom_SA_ChangeMapInfo` | `0x10139210` | — |
| `0x220223` | SN | `NMatchup_NRoom_SN_ChangeMapInfo` | `0x10139a10` | — |
| `0x220231` | CQ | `NMatchup_NRoom_CQ_EnterUser` | — | Entrar em sala existente |
| `0x220232` | SA | `NMatchup_NRoom_SA_EnterUser` | `0x10139270` | — |
| `0x220233` | SN | `NMatchup_NRoom_SN_UserList` | `0x101394f0` | **Popula slots da sala** (49B/usuário — ver §7) |
| `0x220234` | CQ | `NMatchup_NRoom_CQ_LeaveUser` | `0x1013b6b1` | — |
| `0x220235` | SA | `NMatchup_NRoom_SA_LeaveUser` | `0x101392a0` | Dispara ChangeScene(2) [CLobbyScene] |
| `0x220236` | SN | `NMatchup_NRoom_SN_LeaveUser` | `0x10139e40` | — |
| `0x220237` | CQ | `NMatchup_NRoom_CQ_CompulsionAway` | — | — |
| `0x220238` | SA | `NMatchup_NRoom_SA_CompulsionAway` | `0x10139650` | — |
| `0x220239` | SN | `NMatchup_NRoom_SN_UserColorNickInfo` | `0x10138e50` | — |

### 5.5 Família `NMatchup/NTeam` & `NUser` (Time & Estado — 0x2203xx + 0x2204xx)

| Opcode | Dir | Nome | Handler VA | Notas |
|---|---|---|---|---|
| `0x220311` | CQ | `NMatchup_NTeam_CQ_Change` | `0x1013b9a8` | Mudar time Red/Blue |
| `0x220312` | SA | `NMatchup_NTeam_SA_Change` | `0x10138b80` | — |
| `0x220313` | SN | `NMatchup_NTeam_SN_Change` | `0x10138cb0` | — |
| `0x220314` | CQ | `NMatchup_NTeam_CQ_StartGame` | — | "F5 Başla" (Start Game na sala) |
| `0x220315` | SA | `NMatchup_NTeam_SA_ExchangeTeam` | `0x10138c40` | — |
| `0x220316` | SN | `NMatchup_NTeam_SN_ExchangeTeam` | `0x10138c60` | — |
| `0x220317` | CQ | `NMatchup_NTeam_CQ_ChangeLeader` | `0x101381a2` | — |
| `0x220319` | SN | `NMatchup_NTeam_SN_ChangeLeader` | `0x101396c0` | Define líder; payload: uint16 leader_user_id |
| `0x22031A` | SN | `NMatchup_NTeam_SN_ChangeTeamLeader` | `0x100c1f30` | — |
| `0x220401` | SN | `NMatchup_NUser_SN_State` | `0x10138d50` | Estado do usuário na sala |
| `0x220411` | SN | `NMatchup_NUser_SN_UserLevel` | `0x1011ae80` | Rank-up notification |
| `0x220412` | SN | `NMatchup_NUser_SN_Record` | `0x100314d0` | — |
| `0x220421` | SN | `NMatchup_NUser_SN_ChangeNickName` | `0x100d5850` | — |
| `0x220431` | SN | `NMatchup_NUser_SN_ChangeTitle` | `0x100d2990` | — |

### 5.6 Família `NMatchup/NChat` (Chat — 0x2205xx)

| Opcode | Dir | Nome | Handler VA |
|---|---|---|---|
| `0x220501` | NN | `NMatchup_NChat_NN_WaitRoom` | `0x100bbbe0` |
| `0x220502` | NN | `NMatchup_NChat_NN_ChattingFail` | `0x100bbd70` |
| `0x220503` | NN | `NMatchup_NChat_NN_NotBattleTeam` | `0x100bc5f0` |
| `0x220505` | NN | `NMatchup_NChat_NN_NotBattleAll` | `0x100bc840` |
| `0x220507` | NN | `NMatchup_NChat_NN_BattleTeam` | `0x100bd090` |
| `0x220509` | NN | `NMatchup_NChat_NN_BattleAll` | `0x100bce20` |
| `0x220510` | NN | `NMatchup_NChat_NN_BattleTeamRadio` | `0x100bd310` |
| `0x220511` | CQ | `NMatchup_NChat_CQ_Whisper` | — |
| `0x220513` | SN | `NMatchup_NChat_SN_Whisper` | `0x100bbe50` |
| `0x220522` | CN | `NMatchup_NChat_CN_DevCommand` | — |
| `0x220523` | SN | `NMatchup_NChat_SN_DevCommandFail` | `0x1058a351` |
| `0x220531` | SN | `NMatchup_NChat_SN_ChatPunish` | `0x100334a0` |

### 5.7 Família `NMatchup/NPlay` (Jogo na Sala — 0x2221xx)

| Opcode | Dir | Nome | Handler VA | Notas |
|---|---|---|---|---|
| `0x222101` | CN | `NMatchup_NPlay_CN_ReadyButton` | `0x1013b731` | Enviado por jogador NÃO-líder ao pressionar F5 |
| `0x222102` | SN | `NMatchup_NPlay_SN_ReadyButtonFail` | `0x10138ec0` | — |
| `0x222103` | CN | `NMatchup_NPlay_CN_StartButton` | `0x1013b7af` | Enviado PELO LÍDER ao pressionar F5 |
| `0x222104` | SN | `NMatchup_NPlay_SN_StartButtonFail` | `0x10138c20` | — |
| `0x222111` | SN | `NMatchup_NPlay_SN_BaseRoomInfo` | `0x10138ba0` | Enviado antes de SN_BaseUserList |
| `0x222112` | SN | `NMatchup_NPlay_SN_BaseUserList` | `0x100cb7b0` | 270B/usuário — popula lista HUD in-game |
| `0x222114` | SN | `NMatchup_NPlay_SN_BattleInfo` | `0x100ca860` | — |
| `0x222121` | SN | `NMatchup_NPlay_SN_ExchangeTeam` | `0x10031480` | — |
| `0x222122` | SN | `NMatchup_NPlay_SN_ExchangeRule` | `0x10030360` | — |
| `0x222131` | CN | `NMatchup_NPlay_CN_ExitButton` | `0x101783c0` | — |
| `0x222132` | SN | `NMatchup_NPlay_SN_ExitButton` | `0x10138bc0` | — |
| `0x222141` | CQ | `NMatchup_NPlay_CQ_ChangeWeapon` | `0x102171d3` | — |
| `0x222142` | SA | `NMatchup_NPlay_SA_ChangeWeapon` | `0x100cb5c0` | — |
| `0x222143` | SN | `NMatchup_NPlay_SN_ChangeWeapon` | `0x100ca2d0` | — |
| `0x222151` | CQ | `NMatchup_NPlay_CQ_ItemUse` | `0x100cafd8` | — |
| `0x222152` | SA | `NMatchup_NPlay_SA_ItemUse` | `0x100caaa0` | — |

### 5.8 Família `NMatchup/NResult` (Resultado — 0x2222xx)

| Opcode | Dir | Nome | Handler VA | Payload Resumido |
|---|---|---|---|---|
| `0x222214` | SN | `NMatchup_NResult_SN_UserScore` | `0x100caba0` | 56B: uid, kills, deaths, hs, xp, total_exp, rank, gold, total_gold, assists, zeros |
| `0x222221` | SN | `NMatchup_NResult_SN_GameFinalResult` | `0x100314b0` | 64B: winner_team, swat_score, gang_score, rounds, xp, gold, rank, total_exp, total_gold, zeros |
| `0x222241` | SN | `NMatchup_NResult_SN_MapEventReward` | `0x100320e0` | — |
| `0x222251` | SN | `NMatchup_NResult_SN_PCRoomMileage` | `0x10033410` | — |

### 5.9 Família `NHosting/NGuest` (Conexão ao Servidor 3D — 0x4203xx)

| Opcode | Dir | Nome | Handler VA | Payload Exato |
|---|---|---|---|---|
| `0x420201` | — | `NHosting_NHost_CanHostSyn` | — | — |
| `0x420301` | SN | `NHosting_NGuest_SN_Waiting` | `0x10138b70` | — |
| `0x420302` | SN | `NHosting_NGuest_SN_HostingFail` | `0x101390c0` | — |
| `0x420303` | SN | `NHosting_NGuest_SN_HostConnect` | `0x10138ee0` | `+0x10` uint16 LE port=27888; `+0x12` uint8 pad=0; `+0x13` char[] ip "127.0.0.1\0" padded 32B → `CMissionMgr::StartGameAsClient("127.0.0.1:27888")` |
| `0x420310` | SN | `NHosting_NGuest_SN_BattleStart` | `0x10138b60` | Redireciona para UDP 27888 |
| `0x420320` | SN | `NHosting_NGuest_SN_UserExit` | `0x100cb3d0` | — |
| `0x420321` | SN | `NHosting_NGuest_SN_HostDisConnect` | `0x100ca850` | — |

### 5.10 Família `NHangar/NEquipment` (Inventário & Loja — 0x2401xx)

| Opcode | Dir | Nome | Handler VA | Notas |
|---|---|---|---|---|
| `0x240101` | CQ | `NHangar_NEquipment_CQ_Open` | `0x1011d667` | uint32 target_mode |
| `0x240102` | SA | `NHangar_NEquipment_SA_Open` | `0x10031770` | Dispara ChangeScene(4/5/13); `+0x1E` target_mode: 1=InvenWeapons, 2=InvenChar, 4=Shop, 5=LuckyShop |
| `0x240103` | CQ | `NHangar_NEquipment_CQ_Close` | `0x1011d772` | — |
| `0x240104` | SA | `NHangar_NEquipment_SA_Close` | `0x10031890` | Retorna para ChangeScene(3) ou ChangeScene(2) |
| `0x240107` | CQ | `NHangar_NEquipment_CQ_ChangePart` | — | — |
| `0x240108` | SA | `NHangar_NEquipment_SA_ChangePart` | `0x10030f80` | — |
| `0x240121` | CQ | `NHangar_NEquipment_CQ_ActiveItem` | — | — |
| `0x240122` | SA | `NHangar_NEquipment_SA_ActiveItem` | `0x1003d880` | — |
| `0x240123` | CQ | `NHangar_NEquipment_CQ_DeleteItem` | `0x1014a811` | — |
| `0x240124` | SA | `NHangar_NEquipment_SA_DeleteItem` | `0x10149170` | — |
| `0x240125` | CQ | `Hanger_NEquiment_CQ_UseItem` | `0x10043c04` | — |
| `0x240126` | SA | `Hanger_NEquiment_SA_UseItem` | `0x100420b0` | — |
| `0x240131` | SN | `Hanger_NEquiment_SN_PackageItem` | `0x10148b80` | — |
| `0x240161` | CQ | `NHangar_NEquipment_CQ_Unequip` | — | — |
| `0x240162` | SA | `NHangar_NEquipment_SA_Unequip` | `0x10149070` | — |

### 5.11 Família `NHangar/NPurchase` (Compras — 0x2402xx)

| Opcode | Dir | Nome | Handler VA | Payload |
|---|---|---|---|---|
| `0x240201` | CQ | `NHangar_NPurchase_CQ_Buy` | `0x1011180a` | Gold purchase |
| `0x240202` | SA | `NHangar_NPurchase_SA_Buy` | `0x10148df0` | `+0x00` uint16 origin; `+0x02` uint32 error; `+0x06` uint32 gold; `+0x0A` uint32 cash; `+0x0E` uint32 item_uid |
| `0x240203` | CQ | `NHangar_NPurchase_CQ_CashBuy` | — | Cash purchase |
| `0x240204` | SA | `NHangar_NPurchase_SA_CashBuy` | `0x10149290` | Mesmo layout que SA_Buy |

### 5.12 Família `NBattle/NGame` (Combate — 0x2301xx)

| Opcode | Dir | Nome | Handler VA | Notas |
|---|---|---|---|---|
| `0x230104` | SN | `NBattle_NGame_SN_Revive` | `0x100cb960` | — |
| `0x230124` | SN | `NBattle_NGame_SN_Kill` | `0x100ca700` | uint16 killer_uid; uint16 victim_uid; uint32 weapon_id; uint8 is_headshot |
| `0x230136` | SN | `NBattle_NGame_SN_Bomb` | `0x100ca610` | C4 plant/defuse/detonate |
| `0x230142` | SN | `NBattle_NGame_SN_FlexibleCapture` | `0x100ca670` | — |
| `0x230151` | SN | `NBattle_NGame_SN_Captin` | `0x100ca2e0` | — |

### 5.13 Famílias Restantes (Resumo)

| Família | Qtd | Range de Opcodes |
|---|---|---|
| `NTournament/NGame` | 15 | `0x222401..0x222423` |
| `NMatchup/NQuickMatch` | 14 | `0x223101..0x223135` |
| `NHangar/NMarble` (Lucky Shop) | 14 | `0x240901..0x240914` |
| `NMailBox/NMail` | 10 | `0x310201..0x310219` |
| `NMailBox/NGift` | 7 | `0x310301..0x31031B` |
| `NMessanger/NData` | 4 | `0x320101..0x320104` |
| `NMessanger/NFriend` | 14 | `0x320201..0x320233` |
| `NGuild/NInit` | 7 | `0x360102..0x360122` |
| `NGuild/NFactory` | 16 | `0x360201..0x360275` |
| `NGuild/NData` | 2 | `0x360302..0x360303` |
| `NGuild/NClanner` | 10 | `0x360401..0x360464` |
| `NGuild/NUpdate` | 10 | `0x360521..0x360572` |
| `NGuild/NInvite` | 4 | `0x360712..0x360715` |
| `NGuild/NBattle` | 2 | `0x360801..0x360802` |
| `NGuild/NGame` | 7 | `0x360901..0x360922` |
| `NInsperctor` | 2 | `0x510101..0x510203` |
| `NHangar/misc` (outros) | 10+ | `0x240301..0x240913` |
| `NAchivement/NData` | 3 | `0x2A0101..0x2A0103` |

---

## 6. Payload Detalhado — Pacotes Críticos de Cena

### 6.1 `SN_Info` (`0x220203`) — Entrada na Sala (224B)

```
+0x10 (2B): uint16 room_id
+0x16 (1B): uint8 room_mode — 2=TDM, 3=C4, 6=Practice → ChangeScene(3); 5 → ChangeScene(7)
+0x19 (1B): uint8 max_players (deve ser 16 para 8v8 com slots abertos)
+0x1A (1B): uint8 cur_players
            !! CWaitRoomScene::UpdateSlots calcula max_per_team = payload[0x1A] >> 1
               Se max_per_team < 8, fecha slots! Enviar max_players = 16 !!
+0x25 (1B): uint8 mode
+0x2D (N B): char[] room_name (null-terminated)
+0x6A (2B): uint16 map_id
+0x6C (2B): uint16 goal
+0x6E (2B): uint16 time_limit
```

### 6.2 `SN_UserList` (`0x220233`) — Slots da Sala (49B/usuário)

```
+0x11 (1B): uint8 count
+0x12..  : entradas de 49B (stride 0x31), via CRoomUser::Deserialize @ 0x10071F30
  +0x00 (2B): uint16 user_id      — chave de SN_ChangeLeader; exibido no HUD
  +0x02 (4B): uint32 rank_level   — ícone de patente (tabela GDB 0x17)
  +0x06 (4B): uint32 campo_aux
  +0x0A (2B): uint16 team         — 0=TeamA, 1=TeamB, 2=Observer (outros: "Missing nTeamIndex error!")
  +0x0C (4B): uint32 state        — 1=Waiting, 2=Ready, 3=Playing, 4=Shop
              [ReadyBtnClick e TeamChange exigem state == 1 para funcionar]
  +0x10 (4B): uint32 campo_aux2
  +0x14 (4B): uint32 campo_aux3
  +0x18 (25B): char[] nickname (null-padded, comparado ao nick do SN_UserInfo)
```

### 6.3 `SN_BaseUserList` (`0x222112`) — Lista HUD In-Game (270B/usuário)

```
Payload a partir de +0x10:
  uint8 count
  entradas de 270B:
    +0x00 (2B): uint16 user_id — DEVE ser 0 para o jogador local (m_nLocalUserID=0)
    +0x02 (2B): uint16 team
    +0x04 (NB): char[] nickname — DEVE ser idêntico ao SN_UserInfo
    +0x06..+0x10D: zeros (safe padding)

Falhas se GetMyInfo() retornar NULL:
  - user_id != 0 quando m_nLocalUserID = 0 → GameClient não encontra o jogador
  - nickname diferente do SN_UserInfo → m_wstrMyName não bate
  - team inválido (TeamMgr não reconhece) → usuário descartado
Enviar APÓS SN_BaseRoomInfo (0x222111) e DEPOIS de CInGameHandler+0x84 existir.
```

---

## 7. Protocolo UDP LithTech Jupiter EX (MID_* — Porta 27888)

### 7.1 MIDs do `GameServer.dll` (Tabela de Despacho `OnMessage @ 0x1004FD70`)

| MID (Hex) | MID (Dec) | Handler VA em `GameServer.dll` | Descrição |
|---|---|---|---|
| `0xE9` | 233 | `0x100509a3` | [?] |
| `0xEA` | 234 | `0x10050a05` | [?] |
| `0xEB` | 235 | `0x10050a5b` | [?] |
| `0xEC` | 236 | `0x10050c6c` | [?] |
| `0xED` | 237 | `0x10050a97` | `MID_CLIENTCONNECTION` — sub-estados Hello/Loading/InWorld |
| `0xEE` | 238 | `0x10050b23` | [?] |
| `0xEF` | 239 | `0x10050bc0` | [?] |

### 7.2 MIDs Críticos (Mapeados por RE de `GameClient.dll`)

| MID (Hex) | Handler em `GameClient.dll` | Descrição |
|---|---|---|
| `0x67` | `0x1021D8F0` (`HandleMsgPlayerStateChange`) | **Player State Change** — payload: 1B enum: 1=Alive, 2=Dying_Start, 3=Dying_Stage2, 4=Dead, 5=Spectator |
| `0x60` | — | Player state (lado servidor interno, NÃO enviado ao cliente) |
| `0x69` | `0x1004FE40` em `GameServer.dll` | Seta `+0x934=1` e `+0x935=1` (com `m_bStandalone=1`) → dispara Respawn |
| `0xC4` | — | Estado da missão (`m_eMissionState`) |
| `0xCA` | — | Slot/ID do cliente |
| `0xED` state 3 | `0x10023720` (`ClientConnectionMgr`) | `eClientConnectionState_Hello` — envia world name para `SetCurrentWorld` |
| `0xED` state 11 | — | `eClientConnectionState_InWorld` |

### 7.3 Sequência Mínima para Render 3D

1. `MID 0xED` state 3 — `m_sCurLevel` não-vazia (NÃO "Worlds\\Arrival.World00p", MAS "Worlds\\Arrival" SEM extensão — `_splitpath` em `0x10407650` descarta `.World00p`)
2. `MID 0xC4` — estado da missão
3. `MID 0xCA` — slot/ID do cliente
4. `MID 0xED` states 8, 9, 11 — loading + InWorld
5. Cliente envia `MID 0x69` → com `m_bStandalone = 1` → `CPlayerObj::Respawn()` dispara
6. Servidor envia `MID 0x67` payload `0x01` (PS_ALIVE) → Desbloqueio do render 3D

### 7.4 Gates de Render 3D (`CGameClientShell::Render @ 0x10234F60`)

| Gate | Condição | Consequência se falhar |
|---|---|---|
| 1 | `CInGameHandler::Instance()->m_pUserInfo != NULL` | Sem `RenderCamera` |
| 2 | `HUD::CUserInfo::GetMyInfo() != NULL` | Sem `RenderCamera` |
| 3 | `g_pIntroFlash->m_bPlaying == 0` | Só `FlipScreen` |
| 4 | `g_pPlayerMgr->IsPlayerInWorld() == 1` | Só `FlipScreen` |

**Gates para fechar `CInGameLoadingHandler` (Scene 8 → Scene 0xC):**
1. `CGameClientShell::m_bInWorld == 1`
2. Fila de loads assíncronos == 0
3. `ClientConnectionMgr::GetState() == 0xB` (InWorld)
4. `HUD::CUserInfo::GetMyInfo() != NULL`
5. `g_pPlayerMgr->m_ePlayerState != 0` (setado pelo `MID 0x67`)
6. `g_pPlayerMgr->m_pMoveMgr->m_pCharFX != NULL`

---

## 8. Payloads NBattle (Protocolo de Combate — Serialização em `d187_protocol.py`)

| Opcode | Nome | Formato |
|---|---|---|
| `0x230110` | `SN_Spawn` | Posição (x,y,z), ângulos (yaw,pitch), time |
| `0x230121` | `SN_Fire` | Origem, vetor (dx,dy,dz), WeaponID, seed |
| `0x230123` | `SN_Hit` | Atacante, vítima, hitbox (Head/Torso/Limbs), dano |
| `0x230124` | `SN_Kill` | Atacante, vítima, arma, headshot flag, combo |
| `0x230136` | `SN_Bomb` | Ações C4: plant/defuse/detonate nos sites A/B |
| `0x230150` | `SN_RoundEnd` | Vencedor, placares, motivo da vitória |

---

## 9. Distribuição Total por Família

| Família | Qtd. Pacotes |
|---|---|
| `NMatchup` | 118 |
| `NGuild` | 66 |
| `NHangar` | 43 |
| `NMessanger` | 23 |
| `NMailBox` | 17 |
| `NTournament` | 15 |
| `NLaunch` | 12 |
| `NAccount` | 11 |
| `NHosting` | 7 |
| `NBattle` | 6 |
| `Hanger` | 3 |
| `NAchivement` | 3 |
| `NInsperctor` | 2 |
| **Total** | **326** |

---

## 10. Referências

| Artefato | Caminho |
|---|---|
| Schema JSON completo (326 opcodes) | `targets/district-187/data/d187_protocol_schema.json` |
| Extrator estático Python | `scripts/map_district187_protocol.py` |
| Servidor Hermit emulador | `scripts/d187-mock-server.py` |
| Smoke test end-to-end | `scripts/test_client_handshake_smoke.py` |
| Proxy MITM decifrador | `scripts/d187_proxy_sniffer.py` |
| Gateway UDP autoritativo | `scripts/d187_dedicated_gateway.py` |
