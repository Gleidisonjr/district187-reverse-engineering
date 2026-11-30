# District 187 — Resolução Definitiva do Spawn 3D, Viewmodel em 1ª Pessoa, Costume `NetClientData` e Estabilidade UDP

- **Descoberto por:** `agy`
- **Data:** 2026-11-29
- **Alvo:** [`targets/district-187/`](../targets/district-187/README.md) (`TheRaw.exe`, `Game/GameClient.dll`, `Engine_Server.dll`, `Game/GameServer.dll`)
- **Arquivos de implementação:**
  - [`targets/district-187/server_host/d187_server_host.cpp`](../targets/district-187/server_host/d187_server_host.cpp) (`TheRawServer.exe`)
  - [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py)
  - [`scripts/d187_autotest.py`](../scripts/d187_autotest.py)
  - [`scripts/test_client_handshake_smoke.py`](../scripts/test_client_handshake_smoke.py)

---

## 1. Sintomas Pós-Entrada no Mundo 3D (Pré-Correção)

Após alcançar a entrada no mapa `Worlds\Arrival.World00p` a 60Hz via `TheRawServer.exe`, restavam cinco problemas acoplados:

1. **Câmera presa no nível do chão (`Y = 0.0`) e ausência de braços/arma em 1ª pessoa:** `CPlayerBodyMgr::Init` (`GameClient.dll` RVA `0x20A1E0`) retornava `0` com `m_hObj = 0x0`, `m_hModel = 0x0`.
2. **HP = 0 / Sem arsenal inicial:** `CPlayerObj::Respawn()` executava com `m_hModel` nulo ou `default.Model00p` e `pClientData + 0x80..0x8C` zerados em `AddDefaultWeapons`.
3. **Overlay `"Connected. Starting game."` fixo e trava de input (`WASD`/tiro):** `CServerMissionMgr` permanecia em estado `1` (`WAITING`) ou `3`, bloqueando `CMissionMgr::IsPlaying()` (`GameClient.dll` `0x10086460`) dentro de `CPlayerMgr::OnCommandOn` (`0x10219920`).
4. **Desconexão UDP automática após ~67 segundos (`eClientConnectionState_Error = 2, reason='TimeOut'`):** Sem `CPlayerBodyMgr` e `CMoveMgr` inicializados no cliente, `TheRaw.exe` nunca iniciava o envio contínuo dos pacotes de atualização de movimento (`packet ID 11, length 57`), disparando timeout em `GameServer.dll` (`caller RVA = 0x4E01C`).
5. **Congelamento em `"Please wait..."` ao clicar em `ESC -> Exit`:** O cliente enviava `NPlay_CN_ExitButton` (`0x222131`) via TCP Hermit e ficava aguardando `NPlay_SN_ExitButton` (`0x222132`) seguido da transição de volta para a sala de espera (`Scene[3]`).

---

## 2. Causas Raiz e Dissecação Binária

### 2.1. `CClientData::GetNetClientData` (`GameServer.dll` RVA `0x4CFD0`) e `CHARCREATESTRUCT`

Em modo dedicado standalone (`m_bStandalone = 1`), `CClientData` não recebe o blob completo de inventário de backend, deixando os arrays de `Costume[team]` em `NetClientData` (`0xD8` bytes) zerados.

A dissecação cruzada entre servidor e cliente revelou uma distinção crítica no layout de `NetClientData` (`0x48` bytes por time):

| Offset em `NetClientData` | Time | Campo | Tipo | Papel |
|---|---|---|---|---|
| `+0x00` | — | `wszNickname[16]` | `wchar_t[16]` | Nome UTF-16LE exibido no HUD/placar |
| `+0x38` | — | `nTeam` | `uint8` | `0` = Police (SWAT), `1` = Gangster |
| `+0x3A` | — | `nUserUID` | `uint16` | UID local (`0` para casar com `SN_BaseUserList`) |
| `+0x3C` | Team 0 (Police) | `extra[6]` | `uint32[6]` | Metadados auxiliares |
| **`+0x54`** | **Team 0 (Police)** | **`itemIds[6]`** | **`uint32[6]`** | **Chaves `ShopItemMgr` serializadas via UDP!** |
| `+0x6C` | Team 0 (Police) | `hRecords[6]` | `HRECORD[6]` | Ponteiros internos do `GameDatabase` no servidor |
| `+0x84` | Team 1 (Gangster) | `extra[6]` | `uint32[6]` | Metadados auxiliares |
| **`+0x9C`** | **Team 1 (Gangster)** | **`itemIds[6]`** | **`uint32[6]`** | **Chaves `ShopItemMgr` serializadas via UDP!** |
| `+0xB4` | Team 1 (Gangster) | `hRecords[6]` | `HRECORD[6]` | Ponteiros internos do `GameDatabase` no servidor |

- **`CHARCREATESTRUCT::Write` (`GameServer.dll` `0x1011386F`):** Serializa `itemIds[0..5]` (`+0x54` / `+0x9C`) no pacote `SFX_CHARACTER_ID` via UDP — e **não** os ponteiros `hRecords[0..5]` (`+0x6C` / `+0xB4`), que só valem no espaço de endereçamento do servidor.
- **`CHARCREATESTRUCT::Read` (`GameClient.dll` `0x10414140`) & `CCharacterFX::InitSFXType` (`0x101A7BF0`):** O cliente resolve cada `itemId` no mapa `ShopItemMgr + 0x30`, cuja chave canônica para itens permanentes (`Limite = 0` em `TotalItem.csv`) é `group_id * 100` (`"%d%02d"`).
- **Ordem Canônica dos Slots `Costume[0..5]` & Braços em 1ª Pessoa (`PVArmRenderDataChange` @ `0x1001EC00`):**
  - Em `CPlayerWeaponPV::Select` (`GameClient.dll` `0x10223F1B..0x10223F32`), toda troca/seleção de arma chama `PVArmRenderDataChange(WpnPVObj, Costume[team].hRecords[0], Costume[team].hRecords[1])` (`0x1001EC00`), que lê os atributos **`PVModelFile`** (`characters_m\arms\models\PV_Body_B_M.Model00p`) e **`PVMaterial`** (`PV_Body_Race_Russia_M.Mat00` / `PV_Body_Race_Latin_M.Mat00`) **estritamente a partir de `hRecords[1]` (`+0xAC`)**!
  - Se `01_Hair` estiver no índice `[1]`, `PVModelFile` retorna `NULL` (`"ERROR : PVArmRenderDataChange() szPVModelFile == NULL"` em `0x10484A84`) e a arma fica flutuando sem braços/mãos! A ordem canônica obrigatória é:
    - `[0]` (`+0xA8`): `00_Avatar` (`211109900` Igor / `211309900` Joan)
    - **`[1]` (`+0xAC`): `02_Body` (`231100200` SWAT Body / `231300200` Gangster Body — contém `PVModelFile` & `PVMaterial`)**
    - `[2]` (`+0xB0`): `03_Leg` (`241100200` / `241300500`)
    - `[3]` (`+0xB4`): `01_Hair` (`221100200` / `221300200`)
- Quando `itemIds[0]` era `0`, `CCharacterFX::InitSFXType` (`0x101A7DBA`) sobrescrevia `m_cs.hModel` (`+0x58`), `hAv0` (`+0xA8`) e `hAv1` (`+0xF0`) com `NULL`, fazendo `CPlayerBodyMgr::Init` (`0x1020A1E0`) abortar com retorno `0`!

### 2.2. `EnsureClientFallbackLoadout` e `CClientData::GetModelRecord` (`RVA 0x4D020`)

- Antes de delegar a `CGameServerShell::OnClientEnterWorld` (slot `5` da vtable), `HookedOnClientEnterWorld` pré-popula `pClientData + 0x80..0x8C` (slots `0..3`: Primária, Secundária, Faca, Granada) varrendo `WeaponDB` (`hGS + 0x1F2E78`, `GetWpnSlot` em `+0x11F020`, `GetWpnData` em `+0x118BA0`). Isso garante que `CPlayerObj::AddDefaultWeapons` instancie imediatamente o `MAR_XM177EX_Lod.Model00p` (`objId=40`, `30/120` munições).
- `HookedGetModelRecord` (`GameServer.dll` RVA `0x4D020`) garante fallback para `animations\characters\base.Model00p` (`HP = 100`, esqueleto completo e socket de câmera) caso `g_OrigGetModelRecord` retorne `NULL` (quando `pPoliceCostume[0]` já está preenchido, `g_OrigGetModelRecord` resolve nativamente o registro do operador).

### 2.3. `StartPointMgr`, `SetTeamID(0)` e `SetMissionState(4 [IN_PLAY])`

- Sem `CPlayerObj::SetTeamID(0)` (`hGS + 0x75E20`), `m_nTeamId` (`pPlr + 0x937`) permanecia `0xFF`, fazendo `StartPointMgr::FindStartPoint` (`hGS + 0x5862D`) retornar `NULL` e deixando o jogador em `(0, 0, 0)`.
- `StartPointMgr` (`hGS + 0x5A590`) tem a chave ativa de grupo em `+0x24` sincronizada com o primeiro nó da árvore (`+0x18`), teleportando o jogador para o spawn oficial de `Arrival` em `(-2880.0, 98.1, -966.0)` (olhos em `Y = 165.1`).
- No tick de respawn (`90` ticks após `OnClientEnterWorld`), `CServerMissionMgr::SetMissionState(4, 1)` (`hGS + 0xDEAA0`) avança a partida de `1 (WAITING)` para `4 (IN_PLAY)`, ocultando `"Connected. Starting game."` e liberando `CMissionMgr::IsPlaying()` (`0x10086460`) em `CPlayerMgr::OnCommandOn` (`0x10219920`).

### 2.4. `ESC -> Exit` (`NPlay_CN_ExitButton` `0x222131`)

Em [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py), ao receber `0x222131`:
1. Envia `NPlay_SN_ExitButton` (`0x222132`, handler `0x10138BC0` em `GameClient.dll`), que verifica `IsConnected() == true` e encerra a sessão 3D UDP.
2. Após `0.4s`, envia `SN_Info` (`0x220203` → `ChangeScene(3)`), `SN_UserList` (`0x220233`) e `SN_ChangeLeader` (`0x220319`), devolvendo a interface limpa para a `Bekleme Odası` sem travar em `"Please wait..."`.

---

## 3. Evidência Empírica (Suíte E2E Automatizada de 85 Segundos)

Executado via [`scripts/d187_autotest.py`](../scripts/d187_autotest.py) (`python scripts/d187_autotest.py e2e --frida --ingame-seconds 85`, run `20261129-162830-e2e`):

- **Hooks Frida no cliente (`GameClient.dll`):**
  - `InitSFXType ret=1 hSrv=0x1a1e59c isPlr=1 team=0 uid=0 hMdl=0x4502a65 hAv0=0x4514365 hAv1=0x45249d9`
  - `BodyMgr::Init ret=1 hObj=0x1a1e300 hMdl=0x4502a65 cfxMdl=0x4502a65`
- **Sonda de memória viva (`ReadProcessMemory` aos +85s):**
  - `PlayerMgr +0x3C = 1` (`ALIVE`)
  - `CPlayerCamera (+0x2C): pos=(-2885.0, 165.1, -970.0) useSock=1 mode=0`
  - `CPlayerBodyMgr (+0x30): m_hObj=0x01A1E300 m_hModel=0x04502A65`
- **Telemetria do servidor (`traffic/server_host.log`) e Relatório E2E (`13/13 PASS`):**
  - `crcLog - client: 389576284, server: 389576284 ----- success`
  - `GetNetClientData(orig=1) -> populated Police(id0=211109900, ...)`
  - `ModelSync objId=39 model='animations\characters\base.Model00p'`
  - `ModelSync objId=40 model='weapons\1_main\world_models\MAR_XM177EX_Lod.Model00p'`
  - Streaming ininterrupto de `Got packet from ... (packet ID 11, length 57)` durante todos os **85 segundos** (`08:39` restantes no relógio da partida), **zero** `CUDPDriver::Disconnect` e **zero** `TimeOut`.
