# District 187 — Protocolo de Inventário (`SN_ItemList` / `SN_SlotInfo` / `CQ_ChangePart`), Sincronização 3D de Personagens e Armas, e Matriz Completa de 26 Mapas

- **Descoberto por:** `agy`
- **Data:** 2026-11-29
- **Alvo:** [`targets/district-187/`](../targets/district-187/README.md) (`TheRaw.exe`, `Game/GameClient.dll`, `Engine_Server.dll`, `Game/GameServer.dll`, `Game/Database/TheRaw.Gamdb00p`)
- **Arquivos de implementação:**
  - [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py)
  - [`targets/district-187/server_host/d187_server_host.cpp`](../targets/district-187/server_host/d187_server_host.cpp) (`TheRawServer.exe`)
  - [`scripts/d187_autotest.py`](../scripts/d187_autotest.py)
  - [`scripts/test_client_handshake_smoke.py`](../scripts/test_client_handshake_smoke.py)

---

## 1. Braços em 1ª Pessoa (`PVArmRenderDataChange`)

A dissecação de `CPlayerWeaponPV::Select` (`GameClient.dll` `0x10223E70..0x10223F32`) e `PVArmRenderDataChange` (`0x1001EC00`) revelou por que a arma flutuava sem mãos/braços quando `01_Hair` estava no slot `[1]` de `Costume[team]`:

- `CPlayerWeaponPV::Select` invoca `PVArmRenderDataChange(HOBJECT hWpnPV, HRECORD hAvatar, HRECORD hBody)` passando `Costume[team].hRecords[0]` (`+0xA8`) como `hAvatar` e **`Costume[team].hRecords[1]` (`+0xAC`) como `hBody`**.
- Apenas registros de `02_Body` possuem `PVModelFile` (`characters_m\arms\models\PV_Body_B_M.Model00p` para homens ou `costumes_f\arms\models\PV_Body_P_W_2312001.Model00p` para mulheres) e `PVMaterial`.
- **Ordem canônica de `Costume[0..5]`:**
  - `[0]` (`+0xA8` / `+0xF0`): `00_Avatar`
  - `[1]` (`+0xAC` / `+0xF4`): **`02_Body`** (fornece malha e textura dos braços/mãos em 1ª pessoa)
  - `[2]` (`+0xB0` / `+0xF8`): `03_Leg`
  - `[3]` (`+0xB4` / `+0xFC`): `01_Hair`
  - `[4]` (`+0xB8` / `+0x100`): `04_Eye`
  - `[5]` (`+0xBC` / `+0x104`): `05_Mask`

---

## 2. Descoberta do Bug Crítico em `SN_ItemList` (`0x210111`) e `ShopItemMgr`

### 2.1. `SN_ItemList` (`GameClient.dll` `0x10031000..0x1003110A`)
Cada entrada de **27 bytes (`0x1B`)** lida a partir de `packet + 0x12` tem o formato `<IIBIIIHI` (e **não** `<QBIIIHI`):

| Offset na entrada | Tipo | Destino no `CShopItem` (`esi`) | Papel |
|---|---|---|---|
| `+0x00` (`[esp+0x24]`) | `uint32` | Passado a `0x100087D0` | **`item_group_id` (7 dígitos, ex: `1110036`, `2112001`)** |
| `+0x04` (`[esp+0x28]`) | `uint32` | Passado a `0x100087D0` | **`period_minutes` (`0` = clone permanente `...00`)** |
| `+0x08` (`[esp+0x2C]`) | `uint8` | `[esi + 0x166C]` | Flag `active/equipable` (`1` = ativo imediatamente) |
| `+0x09` (`[esp+0x2D]`) | `uint32` | `[esi + 0xF9C]` | Durabilidade / gauge (`100`) |
| `+0x0D` (`[esp+0x31]`) | `uint32` | `[esi + 0xFA0]` | Mod / parte 0 (`0`) |
| `+0x11` (`[esp+0x35]`) | `uint32` | `[esi + 0xFA4]` | Mod / parte 1 (`0`) |
| `+0x15` (`[esp+0x39]`) | `uint16` | `[esi + 0xFA8]` | Quantidade (`1`) |
| `+0x17` (`[esp+0x3B]`) | `uint32` | `[esi + 0x15A8]` | `m_nItemUID` único não-zero (`1..N`) |

Anteriormente, o mock server empacotava `idx` (`1..8`) nos primeiros 8 bytes (`<Q`), fazendo `MakeItemIndex(idx, 0)` retornar `100..800`. Como `ShopItemMgr::FindItemByIndex` (`0x101F59D0`) retornava `NULL`, **100% dos itens eram descartados** (`je 0x100310EC`) e `UserInven` (`g_pPlayerMgr + 0x318`) ficava vazio (`0` itens).

### 2.2. Clone Permanente `...00` em `ShopItemMgr` (`0x101F751E..0x101F7567`)
Mesmo para itens com `IsPeriod == 1` em `TotalItem.csv`, `ShopItemMgr` executa `sprintf("%d%02d", ItemGroup, 0)` em `0x101F7533` e insere automaticamente um clone permanente de chave **`ItemGroup * 100`** no mapa `[edi + 0x30]`. Isso permite que `SN_ItemList` envie `period_minutes = 0` para qualquer `ItemGroup` válido de `TotalItem.csv` e case exatamente com a busca `ItemGroup * 100` feita por `SN_SlotInfo` (`0x210113`).

---

## 3. Equipamento Inicial (`SN_SlotInfo` `0x210113`) e Troca no Inventário (`CQ_ChangePart` `0x240107`)

1. **`SN_SlotInfo` (`0x210113` @ `0x100312B0`, payload de 244 bytes):**
   - Popula os 11 slots equipados de **Police** (`g_pPlayerMgr + 0x31C`, `uint32[11]` em `payload + 4..47`) e **Gangster** (`g_pPlayerMgr + 0x320`, `uint32[11]` em `payload + 124..167`).
   - Ordem compartilhada dos 11 `uint32` (`ItemGroup` de 7 dígitos):
     `[0]=Character(00_Avatar)`, `[1]=Primary`, `[2]=Secondary`, `[3]=Melee`, `[4]=Grenade1`, `[5]=Hair`, `[6]=Body`, `[7]=Leg`, `[8]=Eye`, `[9]=Mask`, `[10]=Grenade2`.
2. **`CQ_ChangePart` (`0x240107` @ `0x101551D6`, pacote de 104 bytes = 16B header + `22 * uint32`):**
   - Enviado pelo cliente ao confirmar alterações de equipamento; contém os mesmos 11 `uint32` de Police seguidos dos 11 `uint32` de Gangster.
   - `d187-mock-server.py` persiste ambos os vetores na tabela SQLite `user_loadout` e exporta `targets/district-187/traffic/active_loadout.json` de forma atômica.

---

## 4. Resolução Dinâmica de Armas e Operadores Masculinos/Femininos no `TheRawServer.exe`

Em `d187_server_host.cpp`:
1. **Armas (`FindWeaponRecordByDetailInfo`):** `pWeaponDB + 0x24` aponta para `Arsenal/Weapons`, enquanto o atributo `DetailInfo` (7 dígitos) reside no sub-registro `Arsenal/Weapons/Multiplayer` retornado por `CWeaponDB::GetWeaponData(hWpn, 0)` (`GameServer.dll` RVA `0x118BA0`). Consultar `DetailInfo` nesse sub-registro permite equipar qualquer uma das 197 armas multiplayer em `pClientData + 0x80` (`pSlots[0..3]`).
2. **Modelo Base Masculino vs Feminino (`HookedGetModelRecord` -> `0x10074D50`):** Como `TheRaw.exe` e `TheRawServer.exe` rodam em processos separados com heaps distintos, `HookedGetNetClientData` resolve sempre os `HRECORD`s locais do servidor via `PopulateTeamCostume` (herdando `DefaultBody`, `DefaultLeg`, `DefaultHair`, `DefaultEye`, `DefaultMask` do `00_Avatar` quando não há override explícito) e `HookedGetModelRecord` invoca `CCharacterPieceDB::GetBaseModel(hAvatar)` (`RVA 0x74D50`), selecionando automaticamente `animations\characters\base.Model00p` (`Player`) para avatares masculinos e `animations\characters_f\base_f.Model00p` (`Player_f`) para avatares femininos (**Gloria**, **Briget**, **Emilia**, **Maya**, etc.).
3. **`StartPointMgr` Multi-Time (`RVA 0x5A590` / `FindStartPoint` `RVA 0x585EE`):** A árvore `std::map<int32_t, std::vector<StartPoint>>` é percorrida em-ordem para selecionar uma chave ativa cujo vetor contenha pontos com `sp[0x63] == 0` e `sp[0x60] == desiredTeam` (`0` = Police, `1` = Gangster), garantindo spawn válido acima do piso para ambos os times nos 26 mapas.

---

## 5. Auditoria HBEK e Tabela Completa dos 26 Mapas (`.World00p`)

- **Limpeza de stubs corrompidos:** 6 arquivos `< 5 KB` em `Game/Worlds/` (`10007_warload`, `10015_Paradise`, `10024_SandStorm`, `10028_DeadCenter`, `10044_TwoWay_Round`, `oldtown_night`) foram verificados nos arquivos `.Res00` (`HBEK`) originais como placeholders vazios de 17–61 bytes e removidos.
- **26 mapas reais validados (`targets/district-187/data/map_server_sweep.json`):** Todos os **26** arquivos `.World00p` reais (`> 20 KB`) passaram `26/26` em `StartWorld` no `TheRawServer.exe`. Além disso, `10031_Hospital` — antes listado em `MAP_KNOWN_CRASHERS` — foi validado visualmente em 3D sem qualquer crash após o fix de locale em `toupper_l` (`23f66d6`), zerando `MAP_KNOWN_CRASHERS`.
- **Offset exato do `DetailInfo` de mapa nos pacotes de sala:**
  - `CQ_CreateRoom` (`0x220201` @ `0x10131F70`): `uint16` LE em `packet + 18` (`0x12`); `packet + 20` (`0x14`) é `time_limit` (`20` min), o que antes corrompia leituras `uint32` em `+18` (`20032` `DeadWood1` virava `0x00144E40`).
  - `CQ_ChangeMapInfo` (`0x220221` @ `0x1013B812`): `uint16` LE em `packet + 17` (`0x11`).
  - `SN_Info` (`0x220203` @ `0x100726DD`): `uint32` LE em `packet + 0xCB` (`payload + 187`).

---

## 6. Mapeamento Autêntico de Facções (`0x1040EB00`), Troca de Time (`0x220314`) e Moedas 64-bit (`_i64toa`)

1. **Inversão Canônica `m_nTeamId` ↔ `Costume[faction]` (`GameClient.dll` `0x1040EB00` & `GameServer.dll` `0x10110750`):**
   - Ambas as DLLs convertem o índice de time da partida (`m_nTeamId` / `NetClientData+0x38`) para o slot de facção via `cmp byte ptr [esp+4], 0; sete al; ret 4`:
     - **Match Team `0`** (coluna esquerda `Çeteüyesi` / HUD Caveira Vermelha) → **`al = 1`** (`Costume[1]` = `01_Gangster`, `gangster_slots`).
     - **Match Team `1`** (coluna direita `ÖzelTim Polis` / HUD Estrela Azul) → **`al = 0`** (`Costume[0]` = `00_Police`, `police_slots`).
2. **Botão `<-> Team change` na Sala (`0x220314` `NMatchup_NTeam_CQ_TeamSwap` @ `0x10136860`):**
   - Anteriormente rotulado por engano como `CQ_StartGame`, o opcode `0x220314` pertence à subfamília `NMatchup_NTeam` (`0x220314` → `0x220315` `SA_TeamSwap` / `0x220316` `SN_TeamSwap` @ `0x10138C40..0x10138C60`). Tratá-lo como `StartGame` disparava um `SN_HostConnect` prematuro antes do `F5`, gerando `eConnectAddress = eConnectAddress_Failed` (`0x1002496F`) no segundo `SN_HostConnect`.
3. **Moedas 64-bit no Inventário/Loja (`0x10157760`):**
   - `RefreshCurrencyUI` (`0x10157760`) formata `[user + 0x78..0x7F]` (`Gold64`) e `[user + 0x80..0x87]` (`Cash64`) com `_i64toa`.
   - `SN_Record` (`0x210103` @ `0x100311A0..0x100311CD`) grava `Gold64` a partir de `payload + 0xBA` (`packet + 0xCA`) e `Cash64` a partir de `payload + 0xC2` (`packet + 0xD2`); `SA_EquipOpen` (`0x240102` @ `0x100317AD`) atualiza `Cash64` em `payload + 6..13` (`<HIQI`).

---

## 7. Matriz E2E Automatizada (`6 / 6 PASS` — `90 / 90` Verificações)

Executada zero-touch via `python scripts/d187_autotest.py matrix --ingame-seconds 15` → [`targets/district-187/data/e2e_matrix_report.json`](../targets/district-187/data/e2e_matrix_report.json):

| # | Mapa (`.World00p`) | Preset / Facção | Operador(a) & Modelo 3D | Arma em 1ª Pessoa | Resultado |
|---:|---|---|---|---|---|
| 1 | `Arrival` | `default` (`team=1` SWAT + UI Inventário) | Igor (`base.Model00p` + `PV_Body_B_M`) | `XM177-EX` (`30/120`) | **15/15 PASS** |
| 2 | `Kill_Port` | `female_gold` (`team=1` SWAT) | Gloria (`base_f.Model00p` + `PV_Body_P_W_2312001`) | `M4a1 Gold` (`30/90`) | **15/15 PASS** |
| 3 | `10031_Hospital` | `gangster_ak` (`team=0` Gangster) | Gangster Male (`base.Model00p` + `PV_Body_G_M_2313001`) | `AK47 Gold` (`30/90`) | **15/15 PASS** |
| 4 | `thebank` | `gangster_female_awm` (`team=0` Gangster) | Emilia (`base_f.Model00p` + `PV_Body_G_W_2314001`) | `AWM 300 Gold` (`5/15`) | **15/15 PASS** |
| 5 | `twoway` | `default` (`team=1` SWAT) | Igor (`base.Model00p` + `PV_Body_B_M`) | `XM177-EX` (`30/120`) | **15/15 PASS** |
| 6 | `DeadWood1` *(via UI `map_id=20032`)* | `female_gold` (`team=1` SWAT) | Gloria (`base_f.Model00p` + `PV_Body_P_W_2312001`) | `M4a1 Gold` (`30/90`) | **15/15 PASS** |
