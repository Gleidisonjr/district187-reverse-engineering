# District 187: GameClient.dll Scene State Machine — Referência Completa

**Alvo:** `targets/district-187/client-rebirth/Game/GameClient.dll` (ImageBase `0x10000000`)
**Data:** 2026-11-20
**Fontes utilizadas:** RE estático (pefile + capstone) + memória viva + notas de sessão

---

## 1. Tabela Completa de Cenas

A tabela de cenas fica em `0x104ee4c0` em `GameClient.dll`. Os índices abaixo são os argumentos passados para `ChangeScene(N)` em `0x1004b8a0`.

| N | Handler C++ | VA do Handler | Trigger de Entrada (pacote Hermit) | Trigger de Saída | Arquivo Flash | Notas |
|---|---|---|---|---|---|---|
| **0** | `CServerListScene` | `0x10049be0` | `SN_LockEnd (0x210121)` → `ChangeScene(0)` a partir de `CLoginScene` | `CQ_EnterUser (0x220111)` → `SA_EnterUser (0x220112)` → `ChangeScene(2)` | `Menu.swf / Menu.gfx` | Tela de seleção de servidor; popula lista via `SN_ServerInfo (0x220101)` |
| **1** | `CChannelListScene` | `0x10049d00` | `SA_Join (0x110125)` + `SN_ChannelList (0x220102)` + `SN_LockEnd (0x210121)` | `SA_EnterUser (0x220112)` → `ChangeScene(2)` | `Menu.swf / Menu.gfx` | Tela de seleção de canal; existe como destino alternativo de `SN_LockEnd` |
| **2** | `CLobbyScene` | `0x10049bb0` | `SA_EnterUser (0x220112)` → `ChangeScene(2)` | `SN_Info (0x220203)` → `ChangeScene(3)` ou `NEquipment_SA_Open (0x240102)` → `ChangeScene(4/5/13)` | `Menu.swf / Menu.gfx` | Lobby com lista de salas (`SN_RoomList 0x220204`), criação/entrada em salas |
| **3** | `CRoomScene` / `CWaitRoomScene` | `0x10021030` | `SN_Info (0x220203)` → `ChangeScene(3)` | `SN_HostConnect (0x420303)` → `CMissionMgr::StartGameAsClient` → Scene 8 → Scene 12; `NRoom_SA_LeaveUser (0x220235)` → `ChangeScene(2)` | `Menu.swf / Menu.gfx` | Sala de espera (`Bekleme Odası`); slots via `SN_UserList (0x220233)`, 49B/usuário |
| **4** | `CShopInvenScene` (Inventário) | `0x10030b70` | `NEquipment_SA_Open (0x240102)` com `target_mode=1` (Armas), `2` (Personagem/Partes), `3` (Itens) | `NEquipment_SA_Close (0x240104)` → `ChangeScene(3)` ou `ChangeScene(2)` | `Menu.swf / Menu.gfx` | Tela de inventário; modo controlado pelo `target_mode` em `+0x1E` do pacote |
| **5** | `CShopInvenScene` (Loja) | `0x10030b70` | `NEquipment_SA_Open (0x240102)` com `target_mode=4` | `NEquipment_SA_Close (0x240104)` → `ChangeScene(3)` ou `ChangeScene(2)` | `Menu.swf / Menu.gfx` | Loja de armas (Gold/Cash); Scene 4 e 5 compartilham o mesmo handler `CShopInvenScene` com modo diferente |
| **7** | `[?]` | [?] | `SN_Info (0x220203)` com `room_mode=5` → `ChangeScene(7)` | [?] | [?] | Modo especial detectado em `0x101394D8` jump table; provavelmente Espectador/Observer |
| **8** | `CInGameLoadingHandler` | `0x1016D820` (vtable `0x104A2794`) | Pacote UDP `SMSG_LOADWORLD` (pkt 6) → `0x100883B0` → `ChangeScene(8)` | `CInGameLoadingHandler::Update()` (`0x1016D520`) valida 6 condições simultâneas → `ChangeScene(0xC)` | `Ingame.swf / Ingame.gfx` | Tela de loading 3D; requer `HUD::CUserInfo::GetMyInfo() != NULL`, `m_ePlayerState != 0` e `m_pCharFX != NULL` para fechar |
| **10** | `CLoginScene` | `0x10030b10` | Cena inicial ao conectar ao servidor | `SN_LockEnd (0x210121)` → `ChangeScene(0)` | `Menu.swf / Menu.gfx` | Tela de login Scaleform; "please wait" controlado por `[eax+0x64]` em `0x100d752b` |
| **11** | `CCharCreateScene` | `0x10030bd0` | [?] — provavelmente fluxo de primeiro acesso | [?] | `Menu.swf / Menu.gfx` | Criação de personagem; opcode `SA_CreateUser (0x210202)` foi inicialmente confundido com `SN_LockEnd` |
| **12 (`0xC`)** | `CInGameScene` / `CInGameHandler` | `0x1004a940` | `CInGameLoadingHandler::Update()` → `ChangeScene(0xC)` após todas as 6 condições | `SN_HostConnect` para uma nova partida ou desconexão | `Ingame.swf / Ingame.gfx` | Jogo 3D ativo; `CGameClientShell::Render()` em `0x10234F60` exige `GetMyInfo() != NULL` e `IsPlayerInWorld()` |
| **13** | `CLuckyShopScene` / `CRemodelingScene` | [?] | `NEquipment_SA_Open (0x240102)` com `target_mode=5` | `NEquipment_SA_Close (0x240104)` → `ChangeScene(3)` ou `ChangeScene(2)` | `Menu.swf / Menu.gfx` | LuckyShop/Gacha ou Remodeling de armas |

### Observação sobre `SN_LockEnd` como destino
`SN_LockEnd (0x210121)` chama `ChangeScene(0)` **ou** `ChangeScene(1)` dependendo do contexto. O handler `CDispatch_NLaunch_NLock_SN_LockEnd` em `0x10032f30` determina o destino com base no estado da sessão:
- Pós-autenticação inicial (vindo de `CLoginScene`): → `ChangeScene(0)` (`CServerListScene`)
- Pós-seleção de servidor (vindo de `SA_Join 0x110125`): → `ChangeScene(1)` (`CChannelListScene`)

---

## 2. Grafo de Transições de Cena (ChangeScene call graph)

```
[Inicialização]
    │
    ▼
Scene 10 (CLoginScene)
    │  CQ_JoyGameLogin (0x110111) → SA_JoyGameLogin (0x110112)
    │  SN_UserInfo (0x210101), SN_RankingInfo (0x210105),
    │  SN_ItemList (0x210111), SN_Record (0x210103),
    │  SN_GroupList (0x220107), SN_ServerList (0x220108),
    │  SN_ServerInfo (0x220101), SN_ChannelList (0x220102)
    │  SN_LockEnd (0x210121) ───────────────────────────────► Scene 0 (CServerListScene)
    │                                                               │
    │                                                     CQ_Join (0x110124)
    │                                                     SA_Join (0x110125)
    │                                                     SN_ChannelList (0x220102)
    │                                                     SN_LockEnd (0x210121)
    │                                                               │
    │                                                               ▼
    │                                                        Scene 1 (CChannelListScene)
    │                                                               │
    │                                            CQ_EnterUser (0x220111)
    │                                            SA_EnterUser (0x220112) ───► Scene 2 (CLobbyScene)
    │                                                                              │
    │                                                              CQ_CreateRoom (0x220201) ou
    │                                                              CQ_EnterRoom (0x220231)
    │                                                              SA_CreateRoom (0x220202) / SA_EnterRoom (0x220232)
    │                                                              SN_Info (0x220203) ──────────────────► Scene 3 (CRoomScene)
    │                                                              │                                             │
    │                                                              │               NEquipment_CQ_Open (0x240101)
    │                                                              │               NEquipment_SA_Open (0x240102)
    │                                                              │               target_mode=1,2,3 ──────────► Scene 4 (CShopInvenScene/Inven)
    │                                                              │               target_mode=4 ───────────────► Scene 5 (CShopInvenScene/Shop)
    │                                                              │               target_mode=5 ───────────────► Scene 13 (CLuckyShop)
    │                                                              │               NEquipment_SA_Close (0x240104)
    │                                                              │                   ◄──── Scene 4/5/13
    │                                                              │
    │                                                              │  F5 Başla: CN_PlayStartButton (0x222103)
    │                                                              │  SN_HostConnect (0x420303)
    │                                                              │  CMissionMgr::StartGameAsClient
    │                                                              │
    │                                                              ▼
    │                                                       Scene 8 (CInGameLoadingHandler)
    │                                                              │
    │                                               [6 condições satisfeitas:
    │                                               m_bInWorld=1, GetState()=0xB,
    │                                               GetMyInfo()!=NULL, m_ePlayerState!=0,
    │                                               m_pCharFX!=NULL, fila async=0]
    │                                                              │
    │                                                              ▼
    │                                                       Scene 12 (CInGameScene / 3D Gameplay)
    │
    └── [Fluxo alternativo: Scene 10 → Scene 11 (CCharCreateScene) para novos jogadores]
```

---

## 3. Scaleform GFx Flash Bridge — CDispatch_Flash_* por Cena

### 3.1 Distribuição Total (530 classes, 530 vtables resolvidas)

| Cena / Subsistema | Qtd. Callbacks Flash → C++ |
|---|---:|
| `CClanScene (Clan)` | 113 |
| `Global / HUD / Misc UI` | 94 |
| `COption / Moderation` | 86 |
| `CWaitRoomScene (Room)` | 32 |
| `CAchievement / Missions` | 31 |
| `CInvenScene (Inventory/Loadout)` | 28 |
| `CMessenger / MailBox` | 27 |
| `CLuckyShopScene (Gacha/Marble)` | 26 |
| `CRemodelingScene (Weapon Mods)` | 25 |
| `CLobbyScene (Lobby)` | 23 |
| `CServerList / CChannelListScene` | 21 |
| `CShopScene (Shop)` | 21 |
| `CLoginScene` | 3 |

### 3.2 CLoginScene (3 callbacks)

| Classe RTTI | Vtable VA | Handler C++ (fn1) | Função Flash exposta |
|---|---|---|---|
| `CDispatch_Flash_Login_*` (3 classes — nomes exatos não extraídos) | — | — | Formulário de login: campo de usuário, senha e botão Entrar |

> Nota: apenas 3 classes `CDispatch_Flash_Login_*` existem, confirmando que a tela de login tem UI mínima. O desbloqueio do `"please wait"` não passa por Flash — é controlado diretamente em assembly via `[eax+0x64]` no handler `0x100d752b`.

### 3.3 CServerList / CChannelListScene (21 callbacks)

| Classe RTTI | Vtable VA | Handler C++ (fn1) | Função Flash exposta |
|---|---|---|---|
| `CDispatch_Channel_Flash_AutoConnect` | `0x104a2db4` | `0x100ba580` | Auto-conexão ao canal padrão |
| `CDispatch_Channel_Flash_Banner` | `0x104a2d9c` | `0x100ba9b0` | Banner publicitário no topo |
| `CDispatch_Channel_Flash_BannerSmall` | `0x104a2da8` | `0x100bab60` | Banner menor |
| `CDispatch_Channel_Flash_ChannelListEnterRoom` | `0x104a2dcc` | `0x100ba600` | Entrar em canal via lista |
| `CDispatch_Channel_Flash_ChannelListOpen` | `0x104a2d78` | `0x100ba6e0` | Abrir overlay de lista de canais |
| `CDispatch_Channel_Flash_ChannelList_RefreshBtnClick` | `0x104a2df0` | `0x100ba550` | Botão atualizar lista de canais |
| `CDispatch_Channel_Flash_ChannelScene_SendList` | `0x104a2d90` | `0x100bacf0` | Enviar lista de canais ao Flash |
| `CDispatch_Channel_Flash_Exit` | `0x104a2e08` | `0x100ba6c0` | Botão sair |
| `CDispatch_Channel_Flash_SelectChannel` | `0x104a2dc0` | `0x100ba5b0` | Selecionar canal na lista |
| `CDispatch_Flash_ServerList_BannerNotify` | `0x1049c890` | `0x1011ea80` | Notificação de banner do servidor |
| `CDispatch_Flash_ServerList_ConnectBtnClick` | `0x1049c89c` | `0x1011ec50` | Botão conectar ao servidor |
| `CDispatch_Flash_ServerList_ExitBtnClick` | `0x1049c8a8` | `0x1011ef00` | Botão sair |
| `CDispatch_Flash_ServerList_LocalPlayerInfo` | `0x1049c8b4` | `0x1011eab0` | Exibir info do jogador local no rodapé |
| `CDispatch_Flash_ServerList_OnServerListExitPopup_Cancel` | `0x1049c8cc` | `0x1011eac0` | Cancelar popup de saída |
| `CDispatch_Flash_ServerList_OnServerListExitPopup_Confirm` | `0x1049c8c0` | `0x1011ea90` | Confirmar saída pelo popup |
| `CDispatch_Flash_ServerList_RefreshBtnClick` | `0x1049c8d8` | `0x1011eaa0` | Atualizar lista de servidores |
| `CDispatch_Flash_ServerList_RequestItemRange` | `0x1049c8e4` | `0x1011ef60` | Paginação da lista (range request) |
| `CDispatch_Flash_ServerList_RequestLength` | `0x1049c8f0` | `0x1011ebd0` | Consultar total de servidores |
| `CDispatch_Flash_ServerList_SelectServer` | `0x1049c8fc` | `0x1011eb00` | Selecionar servidor na lista |
| `CDispatch_Flash_ServerList_ServerEnter` | `0x1049c908` | `0x1011ecd0` | Confirmar entrada no servidor |
| `CDispatch_Flash_ServerList_ServerListOnload` | `0x1049c914` | `0x1011eb50` | Callback de carregamento da lista |

### 3.4 CLobbyScene (23 callbacks)

| Classe RTTI | Vtable VA | Handler C++ (fn1) | Opcodes Diretos | Função Flash exposta |
|---|---|---|---|---|
| `CDispatch_Flash_LobbyScene_Apply_Friend` | `0x1049daa4` | `0x100d4a80` | — | Enviar pedido de amizade |
| `CDispatch_Flash_LobbyScene_CreateClanBtnClick` | `0x1049dabc` | `0x100d4bc0` | `0x360111` | Criar clã |
| `CDispatch_Flash_LobbyScene_CreateRoomBtnClick` | `0x1049d9e4` | `0x100d2e40` | — | Clique em Criar Sala |
| `CDispatch_Flash_LobbyScene_CreateRoomOpen` | `0x1049d9f0` | `0x100d3ce0` | — | Abrir dialog de criação de sala |
| `CDispatch_Flash_LobbyScene_Exit` | `0x1049db88` | `0x100d2a00` | — | Sair do lobby |
| `CDispatch_Flash_LobbyScene_HelpBtnClick` | `0x1049daf8` | `0x100d24d0` | — | Botão de ajuda |
| `CDispatch_Flash_LobbyScene_OnSearchFriend_ID` | `0x1049da80` | `0x100d4870` | — | Buscar amigo por ID |
| `CDispatch_Flash_LobbyScene_PasswordDig_Confirm` | `0x1049da08` | `0x100d4400` | — | Confirmar senha de sala privada |
| `CDispatch_Flash_LobbyScene_QuickStartDialog_Open` | `0x1049da38` | `0x100d6510` | — | Abrir dialog de partida rápida |
| `CDispatch_Flash_LobbyScene_QuickStartSetting_Confirm` | `0x1049da50` | `0x100d46d0` | — | Confirmar configuração de partida rápida |
| `CDispatch_Flash_LobbyScene_RequestRoomlistScene` | `0x1049d9a8` | `0x100d2b80` | — | Solicitar lista de salas |
| `CDispatch_Flash_LobbyScene_RoomCreate` | `0x1049d9fc` | `0x100d3ea0` | — | Enviar criação de sala ao servidor |
| `CDispatch_Flash_LobbyScene_RoomEnter` | `0x1049da20` | `0x100d2800` | — | Entrar em sala selecionada |
| `CDispatch_Flash_LobbyScene_RoomEnter_Quick` | `0x1049da2c` | `0x100d2880` | — | Entrada rápida em sala |
| `CDispatch_Flash_LobbyScene_RoomList_ItemRangeReady` | `0x1049d9b4` | `0x100d2c30` | — | Range de itens pronto para exibir |
| `CDispatch_Flash_LobbyScene_RoomList_RequestItemRange` | `0x1049d9cc` | `0x100d5cc0` | — | Paginação da lista de salas |
| `CDispatch_Flash_LobbyScene_SearchClanBtnClick` | `0x1049dac8` | `0x100d4cc0` | — | Buscar clã |
| `CDispatch_Flash_LobbyScene_SearchFriend` | `0x1049da74` | `0x100d2900` | — | Buscar amigo |
| `CDispatch_Flash_LobbyScene_SortRoomList` | `0x1049d9d8` | `0x100d2d70` | — | Ordenar lista de salas |
| `CDispatch_Flash_LobbyScene_TournamentBtnClick` | `0x1049db04` | `0x100d3230` | — | Botão de torneio |
| `CDispatch_Flash_LobbyScene_WeaponRemoBtnClick` | `0x1049dab0` | `0x100d2920` | — | Botão Remodeling de arma |
| `CDispatch_Flash_LobbyScene_With_Friend_Game` | `0x1049da98` | `0x100d4980` | — | Jogar com amigo |
| `CDispatch_Flash_RoomList_ItemRollOver` | `0x1049da14` | `0x100d2ec0` | — | Hover sobre item da lista de salas |

### 3.5 CWaitRoomScene — Sala de Espera (32 callbacks)

| Classe RTTI | Vtable VA | Handler C++ (fn1) | Opcodes Diretos | Função Flash exposta |
|---|---|---|---|---|
| `CDispatch_Flash_Dev_RoomScene_ChangeRule` | `0x1049c678` | `0x1011c240` | — | Mudar regras da sala (dev) |
| `CDispatch_Flash_Dev_RoomScene_Exit` | `0x1049c654` | `0x1011b1e0` | — | Sair da sala (dev) |
| `CDispatch_Flash_Dev_RoomScene_InviteBtnClick` | `0x1049c6cc` | `0x1011b6f0` | — | Botão convidar (dev) |
| `CDispatch_Flash_Dev_RoomScene_Open` | `0x1049c648` | `0x1011bde0` | — | Abrir sala (dev) |
| `CDispatch_Flash_Dev_RoomScene_ReadyBtnClick` | `0x1049c684` | `0x1011b4f0` | — | Botão pronto (dev) |
| `CDispatch_Flash_Dev_RoomScene_RuleChange` | `0x1049c660` | `0x1011b2c0` | — | Mudar regra (dev) |
| `CDispatch_Flash_Dev_RoomScene_RuleChangeOpen` | `0x1049c66c` | `0x1011b330` | — | Abrir dialog de regra (dev) |
| `CDispatch_Flash_Dev_RoomScene_TeamChange_Blue` | `0x1049c69c` | `0x1011ba80` | — | Mudar para time azul (dev) |
| `CDispatch_Flash_Dev_RoomScene_TeamChange_Red` | `0x1049c690` | `0x1011b730` | — | Mudar para time vermelho (dev) |
| `CDispatch_Flash_RoomRule_ClanModeBtnStatus` | `0x1049dae0` | `0x100d7310` | — | Status do botão modo clã |
| `CDispatch_Flash_RoomScene_ChangeRuleConfirm` | `0x1049e878` | `0x10136dc0` | — | Confirmar mudança de regra |
| `CDispatch_Flash_RoomScene_Exit` | `0x1049e848` | `0x10136a70` | — | Sair da sala |
| `CDispatch_Flash_RoomScene_GameRoomListSquadListReady` | `0x1049e890` | `0x10137670` | — | Lista de squads pronta |
| `CDispatch_Flash_RoomScene_HostDelegateBtnClick` | `0x1049e8c0` | `0x10138150` | `0x220317` | Delegar líder (envia `CQ_ChangeLeader 0x220317`) |
| `CDispatch_Flash_RoomScene_InviteBtnClick` | `0x1049e860` | `0x10136bc0` | — | Botão convidar |
| `CDispatch_Flash_RoomScene_JoinMatchBtnClick` | `0x1049da68` | `0x100d3180` | — | Entrar em partida existente |
| `CDispatch_Flash_RoomScene_Open` | `0x1049e884` | `0x10137430` | — | Abertura da sala |
| `CDispatch_Flash_RoomScene_PlayerTypeChkReady` | `0x1049e8cc` | `0x10137660` | — | Verificação de tipo de jogador |
| `CDispatch_Flash_RoomScene_ReadyBtnClick` | `0x1049e854` | `0x10136a60` | — | F5 / Botão Pronto ou Iniciar (lógica líder vs não-líder) |
| `CDispatch_Flash_RoomScene_RoomListA_Menu` | `0x1049e8d8` | `0x10137460` | — | Menu contextual Time A |
| `CDispatch_Flash_RoomScene_RoomListA_MenuClick` | `0x1049e8f0` | `0x101374a0` | — | Clique no menu Time A |
| `CDispatch_Flash_RoomScene_RoomListB_Menu` | `0x1049e8e4` | `0x101374c0` | — | Menu contextual Time B |
| `CDispatch_Flash_RoomScene_RoomRuleGambleRoomSelected` | `0x1049e8a8` | `0x10138a70` | — | Modo Cassino/Gamble selecionado |
| `CDispatch_Flash_RoomScene_RoomRuleGameModeSelected` | `0x1049e89c` | `0x10138220` | — | Modo de jogo selecionado |
| `CDispatch_Flash_RoomScene_RoomRuleMapSelected` | `0x1049c6d8` | `0x10137710` | — | Mapa selecionado |
| `CDispatch_Flash_RoomScene_RuleChange` | `0x1049e86c` | `0x10136c90` | — | Mudança de regra |
| `CDispatch_Flash_RoomScene_RuleOpen` | `0x1049e8b4` | `0x10138690` | — | Abrir panel de regras |
| `CDispatch_Flash_RoomScene_TeamChange_All` | `0x1049e824` | `0x10136860` | — | Auto-distribuir times |
| `CDispatch_Flash_RoomScene_TeamChange_Blue` | `0x1049e830` | `0x10136780` | — | Mover para time azul (envia `CQ_Change 0x220311`) |
| `CDispatch_Flash_RoomScene_TeamChange_Red` | `0x1049e83c` | `0x101367d0` | — | Mover para time vermelho |
| `CDispatch_Flash_Room_ChatKindBGChange` | `0x1049e320` | `0x100bb250` | — | Mudar background do chat |
| `CDispatch_Flash_Room_KindList` | `0x1049e344` | `0x100bd680` | — | Lista de tipos de sala |

#### Lógica crítica de `ReadyBtnClick` (`0x10136A60`)
O handler `CDispatch_Flash_RoomScene_ReadyBtnClick` em `0x10136a60` → `0x10136960` implementa lógica binária:
1. Busca o jogador local pelo nickname (`0x10070AD0`) e o líder por `room->m_wLeaderID` (`0x10070AA0`).
2. Se jogador local == líder: envia `CN_PlayStartButton (0x222103)` (F5 inicia a partida).
3. Se jogador local != líder e `user->state == 1`: envia `CN_ReadyButton (0x222101)`.

### 3.6 CInvenScene / Inventory+Loadout (28 callbacks)

| Classe RTTI | Vtable VA | Handler C++ (fn1) | Função Flash exposta |
|---|---|---|---|
| `CDispatch_Flash_ChangeWeaponClose` | `0x104a32e0` | `0x100ca420` | Fechar painel de troca de arma |
| `CDispatch_Flash_ChangeWeaponOpen` | `0x104a32d4` | `0x100cb0c0` | Abrir painel de troca de arma |
| `CDispatch_Flash_ChangeWeapon_RequestItem_MainWeapon` | `0x104a3298` | `0x100cbd20` | Solicitar itens para slot de arma principal |
| `CDispatch_Flash_ChangeWeapon_RequestItem_MeleeWeapon` | `0x104a32b0` | `0x100cbd80` | Solicitar itens para slot corpo-a-corpo |
| `CDispatch_Flash_ChangeWeapon_RequestItem_SubWeapon` | `0x104a32a4` | `0x100cbd50` | Solicitar itens para slot secundário |
| `CDispatch_Flash_ChangeWeapon_RequestItem_ThrowWeapon` | `0x104a32bc` | `0x100cbdb0` | Solicitar itens para slot granada/lançamento |
| `CDispatch_Flash_ChangeWeapon_Select_Notify` | `0x104a32c8` | `0x100ca390` | Notificar seleção de arma |
| `CDispatch_Flash_Dev_Inven_ItemDoubleClick` | `0x1049b750` | `0x10105560` | Duplo clique em item (dev) |
| `CDispatch_Flash_Dev_Inven_ItemOneClick` | `0x1049b75c` | `0x10105c30` | Clique simples em item (dev) |
| `CDispatch_Flash_Dev_Inven_RequestItemList` | `0x1049b768` | `0x10106670` | Solicitar lista de itens (dev) |
| `CDispatch_Flash_Dev_Inven_Selected_Tab` | `0x1049b774` | `0x10104770` | Aba selecionada (dev) |
| `CDispatch_Flash_Dev_Inven_UseClick` | `0x1049b780` | `0x10105880` | Usar item (dev) |
| `CDispatch_Flash_Inven_DeleteClick` | `0x104a0620` | `0x1014a060` | Deletar item |
| `CDispatch_Flash_Inven_ItemDoubleClick` | `0x104a0638` | `0x1014a870` | Duplo clique em item do inventário |
| `CDispatch_Flash_Inven_ItemOneClick` | `0x104a0644` | `0x1014a890` | Clique simples em item |
| `CDispatch_Flash_Inven_MsgBox_AvatarChangeConfirm` | `0x104a062c` | `0x1014a030` | Confirmar troca de avatar |
| `CDispatch_Flash_Inven_RequestItemDelete_Confirm` | `0x104a0674` | `0x1014a5d0` | Confirmar deleção de item |
| `CDispatch_Flash_Inven_RequestItemList` | `0x104a0650` | `0x1014b130` | Solicitar lista de itens |
| `CDispatch_Flash_Inven_RequestItemReallyDelete_Confirm` | `0x104a0680` | `0x1014a6d0` | Confirmar deleção definitiva |
| `CDispatch_Flash_Inven_Selected_Tab` | `0x104a065c` | `0x101499b0` | Selecionar aba do inventário |
| `CDispatch_Flash_Inven_UseClick` | `0x104a0668` | `0x1014a850` | Usar item do inventário |
| `CDispatch_Flash_OnSubSence_Inven` | `0x1049b72c` | `0x10149ba0` | Abrir sub-cena de inventário |
| `CDispatch_Flash_Remodeling_Btn_InventoryCategory` | `0x1049bb60` | `0x10111260` | Categoria de inventário no remodeling |
| `CDispatch_Flash_Remodeling_Inventory_Open` | `0x1049bb48` | `0x101111b0` | Abrir inventário no remodeling |
| `CDispatch_Flash_Remodeling_Inventory_Reset` | `0x1049bb54` | `0x10112c80` | Resetar inventário no remodeling |
| `CDispatch_Flash_ShopInvenRight` | `0x104a05d8` | `0x101498e0` | Painel direito Shop/Inven |
| `CDispatch_Flash_SlotSetReady_Weapon` | `0x104a108c` | `0x100fc370` | Slot de arma pronto para equipar |
| `CDispatch_PlayerInven_Open` | `0x104a05c0` | `0x101498b0` | Abrir inventário do jogador |

### 3.7 CShopScene / Loja (21 callbacks)

| Classe RTTI | Vtable VA | Handler C++ (fn1) | Função Flash exposta |
|---|---|---|---|
| `CDispatch_Flash_CashChargeBtnClick` | `0x104a05fc` | `0x10149990` | Botão recarregar Cash |
| `CDispatch_Flash_CashItemUseConfirm` | `0x10487388` | `0x1003f2b0` | Confirmar uso de item Cash |
| `CDispatch_Flash_CashWindowCancel` | `0x104a0614` | `0x10149850` | Cancelar janela de Cash |
| `CDispatch_Flash_CashWindowOpen` | `0x104a0608` | `0x10149840` | Abrir janela de Cash |
| `CDispatch_Flash_Dev_ShopOpen` | `0x1049c6a8` | `0x1011b280` | Abrir loja (dev) |
| `CDispatch_Flash_Gift_AsseptPresentConfirm` | `0x1049d600` | `0x100e2920` | Confirmar aceitar presente |
| `CDispatch_Flash_GoToShop_Confirm` | `0x1049db7c` | `0x100d29e0` | Confirmar ir para loja |
| `CDispatch_Flash_MailBoxSubTabGift` | `0x1049d678` | `0x100e1680` | Sub-aba de presentes na caixa de mensagens |
| `CDispatch_Flash_OnSubSence_Shop` | `0x1049b720` | `0x10149ae0` | Abrir sub-cena de loja |
| `CDispatch_Flash_ShopPresent_DialogOpen` | `0x104a0704` | `0x1014c540` | Abrir dialog de presente na loja |
| `CDispatch_Flash_Shop_BuyBtnClick` | `0x104a068c` | `0x1014cab0` | Clique em comprar (envia `TCP_CQ_BuyItem 0x240201`) |
| `CDispatch_Flash_Shop_BuyConfirm` | `0x104a0698` | `0x1014cb30` | Confirmar compra com Gold |
| `CDispatch_Flash_Shop_BuyConfirm_Gift` | `0x104a06a4` | `0x1014d290` | Confirmar compra como presente |
| `CDispatch_Flash_Shop_GiftBtnClick` | `0x104a06b0` | `0x1014cc60` | Botão enviar como presente |
| `CDispatch_Flash_Shop_ItemDoubleClick` | `0x104a06bc` | `0x1014c390` | Duplo clique em item da loja |
| `CDispatch_Flash_Shop_ItemOneClick` | `0x104a06c8` | `0x1014d660` | Clique simples em item |
| `CDispatch_Flash_Shop_Regulation` | `0x104a0710` | `0x1014c1e0` | Exibir regulamento da loja |
| `CDispatch_Flash_Shop_RequestItemList` | `0x104a06d4` | `0x1014df60` | Solicitar catálogo de itens |
| `CDispatch_Flash_Shop_Selected_Tab` | `0x104a06e0` | `0x1014c3c0` | Selecionar aba da loja |
| `CDispatch_Flash_Shop_SendingGift` | `0x104a06ec` | `0x1014cce0` | Enviar presente |
| `CDispatch_Flash_Shop_UserListBtnClick` | `0x104a06f8` | `0x1014c410` | Lista de usuários para presentear |

### 3.8 Global / HUD / Misc UI (94 callbacks)
Inclui handlers para: chat global, minimapa, placar, ranking in-game, notificações de sistema, popups de sistema, achievements, configurações de teclado/mouse, etc. Nenhum envia opcodes Hermit diretamente — são todos manipuladores de UI puros que leem/escrevem estado local.

### 3.9 CClanScene (113 callbacks) — maior subsistema
Gerencia todo o ciclo de vida de clãs: criação, gerenciamento de membros, ranking de clãs, guerras de clãs, histórico, chat de clã, convites, aceitar/recusar membros, etc.

### 3.10 Outros subsistemas
- **CAchievement / Missions (31):** missões diárias/semanais, conquistas, títulos.
- **CMessenger / MailBox (27):** amigos, mensagens internas, lista de amigos online.
- **CLuckyShopScene / Gacha (26):** caixas de surpresa (Marble), animações de abertura.
- **CRemodelingScene (25):** customização de armas (attachments, skins).
- **COption / Moderation (86):** configurações de jogo, bloqueio de jogadores, relatório de violação.

---

## 4. Inventário de Arquivos Flash (.swf / .gfx)

Localização: `targets/district-187/client-rebirth/Interface/Flash/`

| Arquivo | Contraparte .gfx | Cenas Relacionadas | Descrição |
|---|---|---|---|
| `Logo.swf` | `Logo.gfx` | Splash / boot | Animação de logotipo (CJ GameLab / Netmarble) exibida antes de `Scene 10` |
| `IME.swf` | `IME.gfx` | Global | Input Method Editor para entrada de texto CJK (Coreano/Japonês/Chinês) |
| `Ingame.swf` | `Ingame.gfx` | Scene 8, Scene 12 | HUD 3D completo: crosshair, vida, munição, minimapa, placar, chat in-game, notificações de kill |
| `Menu.swf` | `Menu.gfx` | Scenes 0–5, 10–11, 13 | UI completa de menus: login, servidor, canal, lobby, sala de espera, inventário, loja |
| `ResourceLibs_common.swf` | `ResourceLibs_common.gfx` | Global | Biblioteca de recursos Flash compartilhados: ícones, fontes, componentes reutilizáveis |
| `ResourceLibs_local.swf` | `ResourceLibs_local.gfx` | Global | Biblioteca de recursos localizados (strings por idioma, ícones regionais) |

**Observação sobre .gfx vs .swf:** o motor Scaleform GFx carrega preferencialmente o `.gfx` (formato otimizado Scaleform) e usa `.swf` como fallback. Ambos coexistem como espelhos extraídos de `Game.Res00` / `Update_1.Res00` / `Update_2.Res00`.

**Nota de engenharia reversa:** a UI inteira de menus (login → sala de espera) está em `Menu.swf`, e a UI de combate 3D está em `Ingame.swf`. Não há um `.swf` por cena — toda a máquina de estados de UI é controlada em ActionScript dentro de `Menu.swf` e `Ingame.swf`, que recebem notificações via os 530 callbacks `CDispatch_Flash_*`.

---

## 5. Como Injetar ActionScript Customizado (Modding de UI)

### 5.1 Fluxo de carregamento do Scaleform GFx
```
TheRaw.exe → Interface/Flash/Menu.swf (ou Ingame.swf)
    ↓ Scaleform GFx 3.x (embutido em GameClient.dll)
    ↓ GFxLoader::LoadFile → GFxMovieDef → GFxMovieView
    ↓ GFxMovieView::Advance() → ActionScript VM (AS2/AS3)
    ↓ ExternalInterface.call("CDispatch_Flash_X") → callbacks C++ registrados
```

### 5.2 Ponto de injeção: via arquivo .swf modificado
1. Usar **FFDec (Free Flash Decompiler)** ou **JPEXS** para abrir `Menu.swf` ou `Ingame.swf`.
2. Decompilr os frames ActionScript e modificar as funções desejadas.
3. Recompilar o `.swf` com **MTASCo** ou **Adobe Animate**.
4. Substituir o arquivo em `Interface/Flash/` — o Scaleform GFx recarrega a cada execução.

### 5.3 Adicionar novo callback Flash → C++
Para expor uma nova função ActionScript ao C++, o padrão do jogo é:
1. Registrar uma nova vtable com o par `(fn0, fn1)` onde `fn0` é o nome do callback AS e `fn1` é o handler C++.
2. Chamar `GFxMovieView::SetExternalInterface` passando a vtable.
3. No ActionScript: `ExternalInterface.call("MeuCallback", arg1, arg2)`.
4. No C++ handler (`fn1`): receber os argumentos via `GFxValue*` array.

### 5.4 Adicionar novo callback C++ → Flash
Para enviar dados do C++ para o ActionScript:
```cpp
// Padrão usado em GameClient.dll (ex: CWaitRoomScene::UpdateSlots 0x1013DDCC)
GFxMovieView* pMovie = ...; // obtido via GameClient singleton
GFxValue args[2];
args[0].SetString("nomeDaFuncaoAS");
args[1].SetNumber(42.0);
pMovie->Invoke("_root.nomeDaFuncaoAS", NULL, args, 2);
```

### 5.5 Choke points de modding
- **`Menu.swf` é monolítico:** contém TODOS os estados de menu (login, lobby, sala). Modificar exige decompilação e recompilação do `.swf` inteiro.
- **Sem hot reload:** o motor LithTech não recarrega `.swf` em runtime — cada teste exige reinicialização completa do `TheRaw.exe`.
- **ResourceLibs como biblioteca:** ícones e fontes em `ResourceLibs_common.swf` são importados por referência em `Menu.swf` — modificar ícones exige atualizar `ResourceLibs_common.swf`.

---

## 6. Referências Cruzadas

| Descoberta | Arquivo de Nota |
|---|---|
| Opcodes de transição de cena, `SN_LockEnd`, `SA_EnterUser`, `SN_Info` | `notes/d187-login-scaleform-unlock.md` |
| ApexGuard, remoção de `.s2kl`, pacotes `SN_GroupList` / `SN_ServerList` | `notes/d187-apexguard-removal-and-server-state-machine.md` |
| Número de sequência Hermit, layouts binários, `SN_HostConnect`, `D187_ServerHost.exe` | `notes/d187-native-server-host-and-lobby-protocol-breakthroughs.md` |
| `SN_UserList (0x220233)`, `F5 Başla`, `NEquipment_SA_Open`, slots da sala | `notes/d187-wait-room-user-list-and-leader-protocol.md` |
| 530 `CDispatch_Flash_*` classes, vtables, distribuição por cena | `notes/d187-scaleform-flash-to-cpp-dispatch-bridge.md` |
| JSON completo dos 530 handlers | `targets/district-187/data/scaleform_flash_bridge.json` |
| `CInGameLoadingHandler`, gates de render 3D, `GetMyInfo()` | `notes/d187-black-screen-loading-scene-and-render3d-analysis.md` |
| `SN_BaseUserList (0x222112)`, `OnEnterWorld`, handshake UDP 3D | `notes/d187-3d-world-entry-and-onenterworld-analysis.md` |
| `m_sCurLevel`, spawn de `CPlayerObj`, `PS_ALIVE` | `notes/d187-gameserver-player-spawn-and-mission-state.md` |
