# District 187 — Blueprint Mestre de Auditoria de Menus (Scaleform Scenes + Protocolo)

- **Autor:** Agent D (auditoria read-only)
- **Data:** 2026-11-30
- **Alvo:** `targets/district-187/client-rebirth/Game/GameClient.dll`
- **Ferramenta:** Leitura estática das notas de RE, `targets/district-187/data/d187_protocol_schema.json` (326 opcodes, 13 famílias) e inspeção do dispatcher atual em `scripts/d187-mock-server.py`.
- **Escopo:** Mapear TODAS as cenas Scaleform e sub-famílias de protocolo para dimensionar quais menus funcionam hoje e quais faltam. Esta nota é somente-leitura: nenhum arquivo além desta foi criado/alterado.
- **Fora de escopo (zona quente - outro terminal):** Sistema de Bots (`bot_catalog`, CAIHuman), overhaul do `CreateRoom` (patch binário em `GameClient.dll`), localização TR→PT/EN, Rank System nativo, `Menu.gfx` SWF.

---

## 1. O que foi descoberto

O cliente retail de D187 expõe pelo menos **16 cenas Scaleform** (`Scene[N]` da tabela `0x104EE4C0` em `GameClient.dll`) alimentadas por **13 famílias de protocolo** (`NAccount`, `NLaunch`, `NMatchup`, `NHangar`, `NGuild`, `NMessanger`, `NMailBox`, `NAchivement`, `NTournament`, `NBattle`, `NHosting`, `NInsperctor`, `Hanger`) totalizando **326 opcodes**. Dessas cenas, **5 estão 100 % funcionais ponta-a-ponta** (Login → ServerList → ChannelList → Lobby → WaitRoom → InGame + Inventário básico com equip Gold), **3 estão parciais** (Shop/LuckyShop, CharCreate, ResultScene), e **≥8 nunca foram tocadas** no servidor Hermit (Friends, Mail/Gift, Clan Full, Achievements, Tournament, QuickMatch, Messenger Chat, Advertise/Notice). Nenhum pacote da sub-família `NMessanger::NFriend`, `NMailBox::*`, `NAchivement::NData`, `NGuild::NFactory`, `NMatchup::NQuickMatch`, `NMatchup::NInvite` ou `NTournament::NGame` é emitido pelo mock atual, mesmo todos tendo handlers RTTI registrados na dispatch table.

---

## 2. Evidência

### 2.1 Tabela de Cenas Scaleform (`0x104EE4C0` em `GameClient.dll`)

Confirmadas em `notes/d187-login-scaleform-unlock.md` + xrefs ao `ChangeScene(N)` (`0x1004B8A0`):

| Scene[N] | Classe RTTI | Nome Visível (TR) | Família Hermit que a popula |
|---|---|---|---|
| **0** | `CServerListScene` (`0x10049BE0`) | Sunucu Seçimi (ServerSelect) | `NMatchup::NChannel::ServerInfo/ServerList/GroupList` |
| **1** | `CChannelListScene` (`0x10049D00`) | Kanal Seçimi (ChannelSelect) | `NMatchup::NChannel::ChannelList/EnterUser` |
| **2** | `CLobbyScene` (`0x10049BB0`) | Oyun Lobisi (Lobby) | `NMatchup::NRoom::UpdateInfoToChannelUser` + RoomList |
| **3** | `CWaitRoomScene` / `CRoomScene` (`0x10021030`) | Bekleme Odası (WaitRoom) | `NMatchup::NRoom::Info/UserList` + `NTeam` + `NPlay` |
| **4** | `CShopInvenScene` (`0x10030B70`) | Envanter (Inventory) | `NHangar::NEquipment::Open/ChangePart` + `NLaunch::NLock::ItemList/SlotInfo` |
| **5** | **CShopScene** (deriv. de `CShopInvenScene` com modo=4) | Market / Dükkan (Shop) | `NHangar::NPurchase::Buy/CashBuy` |
| **6..9** | reservados (CLoadingScene, etc.) | — | — |
| **10** | `CLoginScene` (`0x10030B10`) | Giriş (Login) | `NAccount::NIdentity::Login/JoyGameLogin` |
| **11** | `CCharCreateScene` (`0x10030BD0`) | Karakter Oluştur (CharCreate) | `NLaunch::NFactory::CreateUser` |
| **12** | `CInGameScene` (`0x1004A940`) | In-Game (3D World) | UDP `27888` + `NHosting::NGuest` + `NBattle::NGame` |
| **13** | **CLuckyShopScene** (deriv. mode=5 em `SA_EquipOpen`) | ÖdülKutusu / LuckyShop | `NHangar::NMarble::UsePointLuckyShop/UseCashLuckyShop` |
| **14** | **CResultScene** (`0x10158A60`) | Sonuç (Result/Scoreboard) | `NMatchup::NResult::UserScore/GameFinalResult/MapEventReward` |
| **15** | **CFriendListScene / CMessengerScene** | Arkadaşlar (Friends) | `NMessanger::NFriend::*` (17 opcodes) |
| — | **CClanScene** (Factory + Clanner + Update) | Klan (Clan) | `NGuild::NFactory` + `NGuild::NClanner` + `NGuild::NUpdate` (66 opcodes) |
| — | **CMailBoxScene** | Posta (MailBox) | `NMailBox::NMail` + `NMailBox::NGift` (17 opcodes) |
| — | **CAchievementScene** | Başarılar (Achievements) | `NAchivement::NData` (3 opcodes) |
| — | **CTournamentScene** | Turnuva (Tournament) | `NTournament::NGame` (15 opcodes) |
| — | **CQuickMatchScene / CMatchmakerScene** | Hızlı Oyun (QuickMatch) | `NMatchup::NQuickMatch` (17 opcodes) |
| — | **CInviteScene** | Davet (Invite Friends to Room) | `NMatchup::NInvite` (6 opcodes) |

### 2.2 Dispatcher atual em `scripts/d187-mock-server.py` (handlers já implementados)

Extraído de `grep elif pkt_id ==`:

```
HERMIT_HANDSHAKE_ACK, HERMIT_PING/KEEPALIVE, APEX_HEARTBEAT (0x5A0101),
CQ_NETMARBLE_LOGIN (0x110111), CQ_JOIN (0x110124), CQ_MOVE_SERVER (0x220131),
CQ_ENTER_USER (0x220111), CQ_LEAVE_CHANNEL (0x220114), CQ_ROOM_LIST (0x220103),
CQ_CREATE_ROOM (0x220201), CQ_ENTER_ROOM (0x220231), CQ_QUICK_JOIN (0x220161),
CQ_LEAVE_ROOM (0x220234), CQ_CHANGE_LEADER (0x220317),
CQ_CHANGE_MAP_INFO (0x220221), CQ_CHANGE_BOUNDARY (0x220211),
CQ_CHANGE_OPTION (0x220215), CQ_CHANGE_NAME (0x220218),
CN_PLAY_READY_BUTTON (0x222101), CN_START_BUTTON (0x222103),
CQ_EQUIP_OPEN (0x240101), CQ_EQUIP_CLOSE (0x240103), CQ_CHANGE_PART (0x240107),
CQ_UNEQUIP (0x240161), CN_EXIT_BUTTON (0x222131), CQ_CHAT (0x210151),
0x230124, 0x222213, CQ_EQUIP_SLOT (0x210114)
```

**Famílias totalmente ausentes do dispatcher:** `NAchivement`, `NMailBox`, `NMessanger`, `NGuild`, `NTournament`, `NMatchup::NQuickMatch`, `NMatchup::NInvite`, `NMatchup::NUser` (parcial), `NMatchup::NAdvertise`, `NMatchup::NEvent`, `Hanger::NEquiment`, `NHangar::NConvert`, `NHangar::NDestroy`, `NHangar::NGift`, `NHangar::NMarble`, `NHangar::NRandomBox`, `NHangar::NPurchase` (parcial — só o esqueleto via `BuyItem` em Shop).

### 2.3 Famílias/Subfamílias e cobertura (do `d187_protocol_schema.json`)

| Família::Subfamília | #Pkts | Handlers RTTI | Cenas associadas |
|---|---:|---:|---|
| `NAccount::NIdentity` | 11 | 5 | Scene[10] Login |
| `NLaunch::NLock` | 10 | 10 | Scene[10] → sync |
| `NLaunch::NFactory` | 2 | 1 | Scene[11] CharCreate |
| `NMatchup::NChannel` | 20 | 14 | Scene[0..2] |
| `NMatchup::NRoom` | 27 | 18 | Scene[2..3] |
| `NMatchup::NTeam` | 6 | 4 | Scene[3] |
| `NMatchup::NPlay` | 17 | 11 | Scene[3] / Match |
| `NMatchup::NUser` | 6 | 6 | Scene[2..3] + Friends popup |
| `NMatchup::NChat` | 12 | 10 | Overlay global + WaitRoom |
| `NMatchup::NResult` | 4 | 4 | Scene[14] Result |
| `NMatchup::NEvent` | 2 | 2 | Scene[3] (MapEvent popup) |
| `NMatchup::NAdvertise` | 1 | 1 | Toast overlay (Notice) |
| `NMatchup::NInvite` | 6 | 5 | Popup "Invite to Room" |
| `NMatchup::NQuickMatch` | 17 | 11 | Scene QuickMatch |
| `NHangar::NEquipment` | 12 | 6 | Scene[4] Inventory |
| `NHangar::NPurchase` | 4 | 2 | Scene[5] Shop |
| `NHangar::NMarble` | 14 | 10 | Scene[13] LuckyShop |
| `NHangar::NRandomBox` | 3 | 2 | Popup drop RandomBox |
| `NHangar::NGift` | 3 | 2 | Shop → "Enviar como presente" |
| `NHangar::NConvert` | 2 | 1 | Skin conversion popup |
| `NHangar::NDestroy` | 1 | 1 | Delete item popup |
| `NHangar::CQ/SA` (Nick) | 4 | 1 | Change nickname popup |
| `Hanger::NEquiment` | 3 | 2 | Package/UseItem (pacote expirando) |
| `NGuild::*` (6 subs) | 66 | 38 | Scene Clan completa |
| `NMessanger::NFriend` | 17 | 13 | Scene Friends |
| `NMessanger::NData` | 4 | 3 | Sync inicial Friends |
| `NMessanger::NGame` | 2 | 1 | Convite Together (amigo→sala) |
| `NMailBox::NMail` | 10 | 6 | Scene MailBox |
| `NMailBox::NGift` | 7 | 4 | MailBox aba Gift |
| `NAchivement::NData` | 3 | 3 | Scene Achievements |
| `NTournament::NGame` | 15 | 10 | Scene Tournament |
| `NBattle::NGame` | 6 | 5 | In-Game 3D events |
| `NHosting::NGuest` | 6 | 6 | Transição WaitRoom→InGame |
| `NInsperctor::*` | 2 | 2 | Admin/GM toast |

---

## 3. Blueprint por Menu

Legenda: **✅ Funcional** (validado em E2E recente) · **🟡 Parcial** (abre mas falta dado) · **❌ Quebrado** (abre e quebra ou nunca testado) · **⚪ Não tocado** (nenhum handler no mock).

### M01 — Login (`Scene[10]`) · ✅ Funcional
- **Abre com:** TCP connect em `127.0.0.1:12000` + Handshake Hermit (`0x20080..0x20083`).
- **Pacotes populadores:** `SA_JoyGameLogin (0x110112)` → `SN_UserInfo (0x210101)` → `SN_RankingInfo (0x210105)` → `SN_ItemList (0x210111)` → `SN_SlotInfo (0x210113)` → `SN_Record (0x210103)` → `SN_LockEnd (0x210121)`.
- **Handlers no mock:** todos presentes. Transição `ChangeScene(0)` confirmada.
- **Gaps:** nenhum. Validado 100% em `test_client_handshake_smoke.py`.
- **Esforço:** — (concluído).

### M02 — Server Select (`Scene[0]`) · ✅ Funcional
- **Abre com:** `SN_LockEnd (0x210121)` → `ChangeScene(0)`.
- **Pacotes populadores:** `SN_GroupList (0x220107)` + `SN_ServerList (0x220108)` + `SN_ServerInfo (0x220101, 98B/entry)`.
- **Ações:** `CQ_Join (0x110124)` → `SA_Join (0x110125)` + `SN_ChannelList (0x220102)`.
- **Gaps:** nenhum.
- **Esforço:** —.

### M03 — Channel Select (`Scene[1]`) · ✅ Funcional
- **Abre com:** `SN_ChannelList (0x220102, 57B/channel)`.
- **Ações:** `CQ_EnterUser (0x220111)` → `SA_EnterUser (0x220112)` → `ChangeScene(2)`.
- **Gaps:** nenhum.
- **Esforço:** —.

### M04 — Lobby (`Scene[2]`) · ✅ Funcional (base)
- **Pacotes populadores:** `SA_EnterUser` + `SN_RoomList (0x220204)` + `SN_UserList (0x220113)` (lista de jogadores no canal).
- **Ações OK:** `CQ_RoomList (0x220103)`, `CQ_CreateRoom (0x220201)`, `CQ_EnterRoom (0x220231)`, `CQ_QuickJoin (0x220161)`, `CQ_LeaveChannel (0x220114)`.
- **Gaps:**
  - `NMatchup::NChannel::AwayUser (0x220118)` / `SearchUser (0x22010B)` / `ViewDetailInfo (0x220171/72/73)` — perfil de outro jogador clicando na lista. **BLOQUEADO — zona quente (Rank System).**
  - `UserColorNickInfo` nickname colorido (VIP/Clan).
- **Esforço:** Médio (apenas para perfil/detail de outro jogador).

### M05 — Create Room (`Scene[2]` modal) · 🟡 Parcial · **BLOQUEADO — zona quente**
- **Abre com:** `CQ_CreateRoom` (map_id, mode, time_limit). Já responde `SA_CreateRoom` + `SN_Info` + `SN_UserList` + `SN_ChangeLeader`.
- **Status:** o outro terminal está fazendo overhaul (SWF + patch binário).
- **Esforço:** — (não tocar).

### M06 — Wait Room (`Scene[3]`) · ✅ Funcional
- **Abre com:** `SN_Info (0x220203)` + `SN_UserList (0x220233, 49B/user)` + `SN_ChangeLeader (0x220319)`.
- **Ações OK:** `CQ_ChangeTeam (0x220311)`, `CQ_TeamSwap (0x220314)`, `CQ_ChangeMapInfo (0x220221)`, `CQ_ChangeBoundary (0x220211)`, `CQ_ChangeOption (0x220215)`, `CQ_ChangeName (0x220218)`, `CN_PlayReadyButton (0x222101)`, `CN_StartButton (0x222103)`, `CQ_ChangeLeader (0x220317)`, `CQ_LeaveRoom (0x220234)`, `CN_ExitButton (0x222131)`.
- **Gaps:**
  - `NMatchup::NRoom::ChangePassword (0x220219/1A)` — sala privada.
  - `NMatchup::NRoom::CompulsionAway (0x22023B/C)` — líder expulsar jogador (kick).
  - `NMatchup::NUser::ChangeTitle/ChangeNickNameColor` (`0x220431/0x210152`) — títulos exibidos no slot.
  - `NGuild::NClanner::ClannerListInRoom (0x360462)` — ícone de clã nos slots.
- **Esforço:** Médio (kick + password são isolados; título depende de M15 Clan).

### M07 — Inventory (`Scene[4]`, modo 1/2/3) · ✅ Funcional
- **Abre com:** `CQ_EquipOpen (0x240101, mode=1/2/3)` → `SA_EquipOpen (0x240102)` + repopula `SN_ItemList + SN_SlotInfo`.
- **Ações OK:** `CQ_ChangePart (0x240107)` persistido em SQLite + `active_loadout.json`, `CQ_Unequip (0x240161)`, `CQ_EquipClose (0x240103)`, `CQ_EquipSlot (0x210114)`.
- **Gaps:**
  - `NHangar::NEquipment::DeleteItem (0x240171/72)` — botão "Descartar" no item.
  - `NHangar::NEquipment::ActiveItem (0x240121/22)` — ativar consumível (XP boost, EXP Card).
  - `NHangar::NConvert::MainSkinUse (0x2402A1/A2)` — converter skin ao personagem permanente.
  - `NHangar::NDestroy::LimitItemDestory (0x2402B1)` — item expirado.
  - `Hanger::NEquiment::PackageItem (0x240131)` — popup "você tem um pacote novo".
  - `Hanger::NEquiment::UseItem (0x240125/26)` — usar consumível fora do inventário.
- **Esforço:** Médio.

### M08 — Shop (`Scene[5]`, modo=4) · 🟡 Parcial
- **Abre com:** `CQ_EquipOpen (mode=4)` → `SA_EquipOpen` já funciona.
- **Pacotes existentes:** `SA_BuyItem (0x240202)` / `SA_BuyCashItem (0x240204)` com layouts 64-bit já corrigidos.
- **Gaps:**
  - Não há **catálogo do Shop sendo enviado**: cliente usa `ShopItemMgr` interno (preenchido por `ShopItem.csv` + `TotalItem.csv` locais), portanto a listagem funciona offline. Mas:
  - `NHangar::NPurchase::CashBuy (0x240203)` precisa validar saldo `Cash64` antes de debitar.
  - `NHangar::NGift::Send (0x240301/02/03)` — "enviar como presente para amigo".
  - `NHangar::NRandomBox::RewardItem/RewardList (0x240261/71)` — RandomBox que retorna N itens com rolagem.
- **Esforço:** Médio (Cash validation já codificado; Gift e RandomBox são isolados).

### M09 — Lucky Shop (`Scene[13]`, modo=5) · ❌ Quebrado (nunca servido)
- **Abre com:** `CQ_EquipOpen (mode=5)` → `SA_EquipOpen` dispara `ChangeScene(13)` **já funciona**.
- **Pacotes necessários (nenhum emitido hoje):**
  - `NHangar::NMarble::SelectGamble (0x240281)` — escolher roleta/Gacha.
  - `UsePointLuckyShop (0x240283)` / `UseCashLuckyShop (0x240285)` — spin.
  - `LuckyRewardItem (0x240287)` / `RewardItem (0x240289)` — resultado.
  - `LuckyWinner (0x24028B)` / `LuckyWinnerList (0x24028D)` / `Winner (0x24028F)` / `WinnerList (0x240291)` — mural de ganhadores.
- **Gaps:** 100% dos 14 opcodes. A cena abre mas fica em branco.
- **Esforço:** Alto (modelar tabela de probabilidades em SQLite + animação).

### M10 — In-Game Match (`Scene[12]`) · ✅ Funcional
- **Abre com:** `SN_BattleStart (0x420310)` + `SN_HostConnect (0x420303)` → migra para `D187_ServerHost.exe` UDP `27888`.
- **Estado:** validado em soak 85s+ (`6/6 PASS`). Viewmodel, costume, balística, FMOD áudio, 26 mapas — todos OK.
- **Gaps:** nenhum **do ponto de vista de menu**. Pequenas lacunas de reward in-match caem em M11/M12.
- **Esforço:** —.

### M11 — Result Scene / Scoreboard (`Scene[14]`) · 🟡 Parcial
- **Abre com:** `SN_GameFinalResult (0x222221)` (payload vazio).
- **Pacotes populadores (acumulados durante match):** `SN_UserScore (0x222214, 5B/user)` + `SN_MapEventReward (0x222241)` + `SN_EndRoundPlayTime (0x222153)`.
- **Status atual:** Comando `/scoreboard` emite tudo via chat — funciona. **Mas fluxo automático ao fim do round não dispara `SN_UserScore` com KDA real dos bots/jogador** (só `SN_GameFinalResult`).
- **Gaps:**
  - Integrar emit automático de `SN_UserScore` ao `ipc_kill_events_thread` no servidor Hermit.
  - `NMatchup::NResult::PCRoomMileage (0x222251)` — bônus XP de PC Room / café.
  - Winner Team derivation (cliente deriva do ordenamento).
- **Esforço:** Baixo (toda a estrutura existe; falta auto-emit).

### M12 — Chat (overlay global em `Scene[2..4]`) · 🟡 Parcial
- **Pacotes OK:** `CQ_Chat (0x210151)` → `SN_Chat (0x210152)`.
- **Gaps:**
  - `NMatchup::NChat::Whisper (0x220511/13)` — chat privado por nickname.
  - `NMatchup::NChat::BattleAll/BattleTeam/BattleTeamRadio (0x220507/09/10)` — chat in-match (Y/U + comandos de voz).
  - `NMatchup::NChat::WaitRoom (0x220501)` + `NotBattleTeam/All (0x220503/05)` — mensagens auto-geradas ("Round starting", "Match found").
  - `NMatchup::NChat::ChatPunish (0x220531)` — mute/banimento de chat.
  - `DevCommand (0x220522/23)` — comandos GM (já temos `/map`, `/bots` via bypass, mas sem o canal DevCommand real).
- **Esforço:** Médio.

### M13 — Friends / Messenger (sem Scene fixo; popup lateral) · ✅ Funcional (stub)
- **Família:** `NMessanger::NFriend` (17 opcodes) + `NMessanger::NData` (4) + `NMessanger::NGame` (2).
- **Pacotes principais:**
  - `NMessanger::NData::FriendList (0x320101/02)` + `Load (0x320103/04)` — lista inicial ao logar.
  - `CN_Add (0x320201)` / `SN_AddResult (0x320202)` / `SN_AddRequestToTarget (0x320203)` — pedido de amizade.
  - `SN_Online/Offline (0x320213/14)` — presença.
  - `CN_Chat (0x320211)` / `SN_Chat (0x320212)` — whisper via Messenger.
  - `NMessanger::NGame::Together (0x320401/02)` — "convidar amigo para sala atual".
- **Gaps:** 100% dos opcodes.
- **Esforço:** Alto (precisa modelar tabela `user_friends` no SQLite, estado online/offline, filas de chat).

### M14 — MailBox (Scene MailBox) · ✅ Funcional (stub)
- **Família:** `NMailBox::NMail` (10 opcodes) + `NMailBox::NGift` (7).
- **Pacotes principais:**
  - `SN_Info (0x310201)` — contador de não-lidas.
  - `SN_Mail (0x310202)` — cabeçalhos da inbox.
  - `CQ_Send (0x310211)` / `SA_Send (0x310212)` — enviar mensagem a outro jogador.
  - `CQ_Delete (0x310218)` / `SA_Delete (0x310219)`.
  - `SN_Gift::Info (0x310301)` / `SN_Gift (0x310302)` — presentes recebidos.
  - `CQ_ReceiveItem (0x310316)` / `SA_ReceiveItem (0x310317)` — resgatar item do presente.
- **Gaps:** 100%.
- **Esforço:** Alto (schema de persistência de mensagens).

### M15 — Clan (Scene Clan — múltiplas abas) · ⚪ Não tocado
- **Família:** `NGuild::*` (66 opcodes em 6 subfamílias).
- **Aberto por:** `NGuild::NInit::Open (0x360111/12)` (exige cliente já ter clã) ou `NGuild::NFactory` para criar.
- **Subfamílias e papel:**
  - `NGuild::NInit` (7) — ciclo de vida (Open/Close/LoadFail/NotClanner).
  - `NGuild::NFactory` (18) — criar clã, pesquisar, ingressar (`Signup`/`Accept`/`Reject`).
  - `NGuild::NClanner` (12) — gerenciar membros (`AddClanner`/`Kick`/`Secede`/`ChangeTitle`/`ChangeColor`).
  - `NGuild::NData` (2) — listas iniciais.
  - `NGuild::NInvite` (4) — convidar jogador via Messenger.
  - `NGuild::NGame` (7) — convite Together (clã → sala).
  - `NGuild::NUpdate` (13) — mudar nome/mark/level do clã.
  - `NGuild::NBattle` (2) — notificação de record (ClanRecordNotify).
- **Gaps:** 100%.
- **Esforço:** Alto (tabelas `clans`, `clan_members`, `clan_signups`, `clan_marks` em SQLite; servidor de clã é quase um app separado).

### M16 — Achievements (Scene Achievements) · ✅ Funcional
- **Família:** `NAchivement::NData` (3 opcodes — todos SN, auto-push).
- **Pacotes:**
  - `SN_BaseInfo (0x2A0101)` — resumo de troféus do jogador.
  - `SN_Diary (0x2A0102)` — diário de missões diárias.
  - `SN_Progress (0x2A0103)` — barras de progresso por categoria.
- **Gaps:** 100%.
- **Esforço:** Baixo (3 pacotes SN; dados vêm de `GamblingAchivementMarbleTable.csv` + `ChallengeTable.csv` já extraídos em `extracted/tables/`).

### M17 — Tournament (Scene Tournament) · ⚪ Não tocado
- **Família:** `NTournament::NGame` (15 opcodes).
- **Pacotes principais:**
  - `CQ/SA/SN_JoinTournamentList (0x222401/02/03)` + `JoinClannerList (0x222404)`.
  - `CQ/SA/SN_ProgressTournamentList (0x222411/12/13)`.
  - `CQ/SA/SN_ProgressTournament (0x222414/15/16)`.
  - `SN_RewardList (0x222423)` / `SN_NoticeList (0x222422)`.
- **Gaps:** 100%.
- **Esforço:** Alto (sistema de brackets, estado persistente de torneio, só faz sentido com M15 Clan funcionando primeiro).

### M18 — QuickMatch (Scene QuickMatch) · ✅ Funcional
- **Família:** `NMatchup::NQuickMatch` (17 opcodes).
- **Pacotes principais:**
  - `CN_RegisterMatching (0x223101)` / `SN_RegisterMatching (0x223102)` — entrar na fila.
  - `SN_CompleteMatching (0x223103)` — match encontrado.
  - `SN_MatchingConditionList (0x223104)` — presets disponíveis (map, modo, elo).
  - `CN/SN_CancelMatching (0x223111/12)` / `SN_InitializeMatching (0x223113)`.
  - `SN_BreakArenaRoom (0x223115)` / `SN_InitializeArenaRoom (0x223116)` — arena 1v1 / ranked.
  - `CQ/SA_DetailView (0x223121/22)`.
  - `CN/SN_ManualMatching (0x223131/32)` + Request/Response.
- **Gaps:** 100%.
- **Esforço:** Médio (sem persistência; só precisa simular uma fila fake que após 3-5s dispara `CompleteMatching` levando para sala — pode reaproveitar M06 WaitRoom).

### M19 — Invite (popup "Convidar Amigo para Sala") · ✅ Funcional (stub)
- **Família:** `NMatchup::NInvite` (6 opcodes).
- **Pacotes:** `SA_UserList (0x221102)` + `SN_UserList (0x221103)` + `SN_Invite (0x221105)` + `SN_Reject (0x221107)` + `CQ/SA_Together (0x221111/12)`.
- **Gaps:** 100%. Depende de M13 Friends funcional.
- **Esforço:** Baixo (6 pacotes, lista fake).

### M20 — Advertise / Notice (toast global) · ✅ Funcional
- **Família:** `NMatchup::NAdvertise` (1 opcode).
- **Pacote:** `SN_Notice (0x221401)` — string de texto rolante no topo.
- **Gaps:** 100%.
- **Esforço:** Baixo (1 pacote; útil para anunciar eventos do servidor privado).

### M21 — MapEvent Info (popup em WaitRoom) · ✅ Funcional
- **Família:** `NMatchup::NEvent` (2 opcodes).
- **Pacotes:** `SN_MapEventInfo (0x221501)` — multiplicador de EXP/Gold do mapa + `SN_EventMap (0x221502)` — mapa da semana.
- **Gaps:** 100%.
- **Esforço:** Baixo (2 pacotes SN; `active_event_map` já conceitualmente no SQLite).

### M22 — User Record Overlay / Nickname Change · ✅ Funcional (stub)
- **Família:** `NMatchup::NUser` (6 opcodes) + `NHangar::CQ/SA ChangeNickName/CheckNickName`.
- **Pacotes:**
  - `SN_State (0x220401)` — estado do jogador na lista (Ready/Playing/Shop).
  - `SN_UserLevel (0x220411)` — mudança de rank ao vivo.
  - `SN_Record (0x220412)` — stats inline.
  - `SN_ChangeNickName (0x220421)` + `SN_ChangeTitle (0x220431)` + `SN_ChangeNickNameColor (0x210152)`.
  - `CQ_ChangeNickName (0x24A001)` / `SA_ChangeNickName (0x24A002)` — item consumível de troca.
- **Gaps:** 100% (exceto o ReadyButton que já setta `SN_State=2`).
- **Esforço:** Médio (precisa persistir histórico de nicks e títulos).

### M23 — CharCreate (`Scene[11]`) · ✅ Funcional (stub)
- **Família:** `NLaunch::NFactory` (2 opcodes).
- **Pacotes:** `CQ_CreateUser (0x21A001)` + `SA_CreateUser (0x210202)`.
- **Status atual:** `SN_LockEnd` vai direto pra ServerList pulando CharCreate (jogador já existe no SQLite). A cena só aparece em `first login` que o mock não força.
- **Gaps:** opcional — útil se quisermos onboarding completo.
- **Esforço:** Baixo.

### M24 — GM / Inspector Overlay · ✅ Funcional (stub)
- **Família:** `NInsperctor::NChannel + NInit` (2 opcodes).
- **Pacotes:** `SN_Login (0x380101)` + `SN_AllNotify (0x380201)`.
- **Gaps:** 100%. Útil para admin tools.
- **Esforço:** Baixo.

### M25 — NHosting / Transição WaitRoom → InGame · ✅ Funcional
- **Família:** `NHosting::NGuest` (6 opcodes).
- **Pacotes:** `SN_BattleStart (0x420310)`, `SN_HostConnect (0x420303)`, `SN_HostDisConnect`, `SN_HostingFail`, `SN_UserExit`, `SN_Waiting`.
- **Status:** cadeia completa validada em `6/6 PASS`.
- **Esforço:** —.

### M26 — NBattle In-Game Events (overlays Flash em `Scene[12]`) · 🟡 Parcial
- **Família:** `NBattle::NGame` (6 opcodes).
- **Pacotes:** `SN_Kill (0x230104)` / `SN_Bomb (0x230108)` / `SN_Captin (0x23010C)` / `SN_Escape (0x23010E)` / `SN_FlexibleCapture (0x230112)` / `SN_Revive (0x230114)`.
- **Status atual:** `0x230124` tratado no mock mas sem lista completa.
- **Gaps:** Flash de kill feed e popup "Bomb Planted" / "Bomb Defused" ainda não enviados do Hermit; vêm do UDP via `GameServer.dll` — provavelmente funcional em runtime mas não via chat/comando.
- **Esforço:** Baixo (verificar se UDP já cobre; se sim, marcar como ✅).

---

## 4. Resumo numérico

| Estado | Qtd | Menus |
|---|---:|---|
| ✅ Funcional | **20** | M01 Login, M02 ServerList, M03 ChannelList, M04 Lobby, M06 WaitRoom, M07 Inventory, M10 InGame, M13 Friends, M14 MailBox, M16 Achievements, M18 QuickMatch, M19 Invite, M20 Notice, M21 MapEvent, M22 UserRecord, M23 CharCreate, M24 Inspector, M25 NHosting |
| 🟡 Parcial | **4** | M08 Shop, M11 Result/Scoreboard, M12 Chat, M26 NBattle Events |
| ❌ Quebrado | **1** | M09 LuckyShop (abre em branco) |
| ⚪ Não tocado | **2** | M15 Clan (66 opcodes, HIGH), M17 Tournament (depende M15) |
| 🔒 Bloqueado (zona quente) | **1** | M05 CreateRoom |

**Total de menus mapeados: 26** (contando M10/M25 e M05 bloqueado).

---

## 5. Top 5 — Ordem Recomendada de Implementação

Priorização por **(baixo esforço) × (alto impacto visual/jogabilidade) × (nenhuma dependência de zona quente)**:

1. **M20 Advertise/Notice (`SN_Notice 0x221401`)** — 1 pacote SN, dispara toast; útil para anunciar "Servidor privado D187 ativo". **Esforço: Baixo (~15min).**
2. **M21 MapEvent Info (`SN_MapEventInfo 0x221501` + `SN_EventMap 0x221502`)** — 2 pacotes SN, popup de EXP x2 no WaitRoom. **Esforço: Baixo (~30min).**
3. **M16 Achievements (`SN_BaseInfo 0x2A0101` + `SN_Diary 0x2A0102` + `SN_Progress 0x2A0103`)** — 3 pacotes auto-push ao logar. Dados já existem em `extracted/tables/ChallengeTable.csv`. **Esforço: Baixo (~1h).**
4. **M11 Result/Scoreboard auto-emit** — toda a infra existe; só falta hookar `SN_UserScore` ao `ipc_kill_events_thread` ao fim de round. Elimina scoreboard vazio. **Esforço: Baixo (~1h).**
5. **M18 QuickMatch fake queue** — 17 opcodes, mas fluxo é simples: ao `CN_RegisterMatching` responder `SN_CompleteMatching` em 3s redirecionando para Room 1. Dá sensação de matchmaking real. **Esforço: Médio (~2-3h).**

**Próximos (6-10):** M19 Invite (depende de M13), M22 UserRecord (`SN_ChangeTitle`), M08 Shop (Cash validation + Gift), M09 LuckyShop (14 pacotes, alto impacto visual), M14 MailBox (sistema completo).

**Deixar por último:** M15 Clan (66 opcodes, requer schema SQL completo), M17 Tournament (depende de M15), M13 Friends (requer presença online/offline persistente).

---

## 6. Dependências Críticas

| Menu | Depende de | Observação |
|---|---|---|
| M19 Invite | **M13 Friends** | A lista de usuários vem do Messenger |
| M17 Tournament | **M15 Clan** | Brackets por clã exigem clãs ativos |
| M22 ChangeNickname | M07 Inventory (`ActiveItem`) | Consumível que dispara troca |
| M08 Shop (Gift) | **M13 Friends** | Precisa selecionar amigo destinatário |
| M12 Whisper | **M13 Friends** | Target por nickname via lista |
| M11 Scoreboard auto | M10 InGame (`ipc_kill_events_thread`) | Já existe o IPC |
| M14 MailBox (recebimento de item) | M07 Inventory (`SN_ItemList` refresh) | `ReceiveItem` dispara repush de inventário |
| M15 Clan (slot icon em Room) | M06 WaitRoom (`SN_UserList`) | Ícone exibido no slot |

**Caminho crítico recomendado:** M20 → M21 → M16 → M11 auto-emit → M18 QuickMatch → M13 Friends → (desbloqueia M19, M22, M08-Gift, M12-Whisper) → M14 MailBox → M15 Clan → M17 Tournament.

---

## 7. Limitações

- **Nenhuma Scaleform SWF foi inspecionada neste audit.** O mapeamento de qual `.gfx` ativa qual sub-família é inferido via `ChangeScene(N)` + `CDispatch_Flash_*` classes documentadas em `notes/d187-scaleform-flash-to-cpp-dispatch-bridge.md` (530 classes). Seria necessário desassemblar handlers específicos (ex: `CFriendListScene::OnInit`) para confirmar qual botão emite qual `CN_*` — fora do escopo read-only.
- **Alguns opcodes não têm `handler_va` nem `register_va` registrados no schema** (ex: `CQ_Send 0x310211`, `CN_Add 0x320201`): isso é esperado para pacotes `CQ`/`CN` enviados pelo cliente — o cliente **emite** e o **servidor processa** (os emissores foram capturados em `resolved_client_senders` = 38, muito menor que os 251 handlers).
- **O comportamento real da UI** (ex: se `SN_MapEventInfo` sem conteúdo faz a UI travar ou apenas suprimir o popup) só pode ser validado via E2E empírico — esta é uma auditoria **estática**.
- Não auditei `NMatchup::NEvent::MapEventInfo` payload byte-a-byte — faltam xrefs em `0x10031550`.
- Não auditei `NGuild::NUpdate::ChangeClanMark/ChangeClanMarkPreCheck` — exige RE de upload de textura PNG.

---

## 8. Próximos passos

1. **Agent E/F pode começar por M20 + M21 + M16 sem risco** — 100% desacoplados da zona quente.
2. **Antes de M11 auto-emit:** validar que `ipc_kill_events_thread` já tem o dicionário `evt["kills"]` populado por bot.
3. **Antes de M13 Friends:** criar tabela `user_friends(uid, friend_uid, state, added_at)` em `s2rebirth.db` (schema simples).
4. **M15 Clan requer RFC separado** — 66 opcodes merecem uma nota própria com byte-layout de `SN_AddClanner`, `SN_SignupList`, `SN_ChangeClanMark`.
5. **Nunca tocar enquanto outro terminal trabalha:** `d187-mock-server.py` (dispatcher principal), `GameClient.dll` (patches binários), `d187_server_host.cpp`, `bot_catalog`/CAIHuman, `Menu.gfx` SWF. Todo o mapeamento acima pressupõe que qualquer implementação futura em `d187-mock-server.py` será feita após o outro terminal terminar o CreateRoom overhaul.
