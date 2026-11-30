# District 187 — Persistência de Loadout Ao Vivo (`CQ_ChangePart` / `CQ_Unequip` / `CQ_BuyItem`) e Sincronização Server-Side

- **Descoberto por:** `agy`
- **Data:** 2026-11-30
- **Alvo:** [`targets/district-187/`](../targets/district-187/README.md) (`Game/GameClient.dll`, `Game/GameServer.dll`, `TheRawServer.exe`)
- **Arquivos de implementação:**
  - [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py)
  - [`targets/district-187/server_host/d187_server_host.cpp`](../targets/district-187/server_host/d187_server_host.cpp)
  - [`scripts/d187_autotest.py`](../scripts/d187_autotest.py)
  - [`scripts/test_client_handshake_smoke.py`](../scripts/test_client_handshake_smoke.py)

---

## 1. Causa Raiz de `AK47 Gold` / `M4a1 Gold` Caírem para `AK47` / `XM177-EX`

A análise forense do log real da sessão (`mock_server_live.log` + `server_host.log`) combinada com a desmontagem de `GameClient.dll` e `GameServer.dll` revelou a cadeia exata:

1. Quando o jogador equipava `1110036` (`M4a1 Gold`) ou `1120007` (`AK47 Gold`) na UI de Inventário (`CQ_ChangePart 0x240107`, 104B = 16B header + `<22I`), `save_user_loadout()` falhava caso `s2rebirth.db` não possuísse a tabela `user_loadout`, e `sync_active_loadout_ipc()` ignorava os slots recém-recebidos no pacote para reler `get_user_loadout()`, gravando `DEFAULT_POLICE_SLOTS` (`1110099` = `XM177-EX`/M4) e `DEFAULT_GANGSTER_SLOTS` (`1120006` = `AK47`) em `active_loadout.json`.
2. Mesmo o cliente enviando a arma Gold equipada via UDP em `eClientConnectionState_LoggedIn` (`GameServer.dll` `0x10033B8D..0x10033C5E`), `EnsureClientFallbackLoadout` em `d187_server_host.cpp` sobrescrevia `pClientData + 0x80` (`pSlots[0..3]`) com o `active_loadout.json` default (`AK47` / `XM177-EX`) em `OnClientEnterWorld` e `CPlayerObj::Respawn` (`AddDefaultWeapons` @ `0x1007BEE0`).

---

## 2. Protocolos Adicionais Descobertos em `GameClient.dll`

- **`CQ_Unequip (0x240161)` @ `0x10105663` -> `SA_Unequip (0x240162)` @ `0x10149070`:**
  - Clicar em um item já equipado envia `0x240161` (`16B` header + `<II`: `team_flag` `[1=Police, 2=Gangster]`, `slot_code`).
  - `SA_Unequip` espera `<HIIII` (`origin=0, err=0, team_flag, slot_code, fallback_gid`); em `0x10149112..0x10149156`, o cliente restaura `fallback_gid * 100` em `EquipMgr` e envia `CQ_ChangePart (0x240107)`.
- **`CQ_BuyItem (0x240201)` / `CQ_BuyCashItem (0x240203)` (`0x10148DF0` / `0x10149290`):**
  - O cliente envia `ShopItemIndex` de 9 dígitos (`ItemGroup*100 + PeriodIdx`, ex.: `114001201`). Gravar 9 dígitos crus em `user_inventory` quebrava `MakeItemIndex(gid, 0)` em `SN_ItemList`.
  - `SA_BuyItem (0x240202 @ 0x10148DF0)` lê `<HIQIBI` (`origin, err, gold64, pad, count=1, shop_item_idx`), enquanto `SA_BuyCashItem (0x240204 @ 0x10149290)` lê `<HIQII` (`origin, err, cash64, pad, shop_item_idx`).

---

## 3. Correções e Verificação Visual E2E (`17/17 PASS`)

- `_sanitize_loadout_slots` + `save_user_loadout` auto-recuperável (`CREATE TABLE IF NOT EXISTS user_loadout`) + cache em sessão `self.cached_loadout` + gravação direta em `sync_active_loadout_ipc` + `SN_SlotInfo` em `CQ_EquipOpen`.
- Em [`targets/district-187/server_host/d187_server_host.cpp`](../targets/district-187/server_host/d187_server_host.cpp), removido o cache estático por `FILETIME` em `LoadActiveLoadoutIPC()` e adicionado `memset(pSlots, 0, 4 * sizeof(void*))` antes de popular `pSlots[0..3]`.
- Validado visualmente e por sonda de memória em [`scripts/d187_autotest.py`](../scripts/d187_autotest.py):
  - `--live-equip 1120007` (`Arrival`, run `20261130-091054-e2e`): **`AK47 Gold 30/90`** em mãos (`17/17 PASS`).
  - `--live-equip 1110036` (`Kill_Port`, run `20261130-090730-e2e`): **`M4a1 Gold 30/90`** em mãos.
