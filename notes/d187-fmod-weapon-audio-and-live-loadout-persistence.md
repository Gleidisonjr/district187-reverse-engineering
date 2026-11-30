# District 187 — Motor de Áudio FMOD (`CSoundEventEnv`) e Persistência de Loadout Ao Vivo (`CQ_ChangePart` / `CQ_Unequip` / `CQ_BuyItem`)

- **Descoberto por:** `agy`
- **Data:** 2026-11-30
- **Alvo:** [`targets/district-187/`](../targets/district-187/README.md) (`TheRaw.exe`, `fmod_event.dll`, `fmodex.dll`, `Game/GameClient.dll`, `Game/GameServer.dll`, `Game/Game.Res00`)
- **Arquivos de implementação:**
  - [`scripts/extract_fmod_runtime.py`](../scripts/extract_fmod_runtime.py)
  - [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py)
  - [`targets/district-187/server_host/d187_server_host.cpp`](../targets/district-187/server_host/d187_server_host.cpp) (`TheRawServer.exe`)
  - [`scripts/d187_launcher.py`](../scripts/d187_launcher.py) & [`launch_game.bat`](../launch_game.bat)
  - [`scripts/d187_autotest.py`](../scripts/d187_autotest.py)
  - [`scripts/test_client_handshake_smoke.py`](../scripts/test_client_handshake_smoke.py)

---

## 1. Causa Raiz do Áudio de Armas Silencioso (`CSoundEventEnv` @ `TheRaw.exe` `0x007F4D40`)

A inspeção de módulos carregados em `TheRaw.exe` e a desmontagem de `CSoundEventEnv` (`TheRaw.exe` `0x007F4CE0..0x007F4E80`) e `CClientSoundMgr::PlaySoundEvent` (`GameClient.dll` `0x10019CB0` -> `0x10019210`) revelaram por que nenhum disparo, recarga ou impacto de arma reproduzia som:

1. **Bypass do VFS HBEK (`.Res00`) pelo `fmod_event.dll`:**
   - Assim como o Scaleform GFx (`Interface\Flash\`), `CSoundEventEnv` inicializa `FMOD::EventSystem::setMediaPath` e `FMOD::EventSystem::load` diretamente contra o caminho do sistema de arquivos do Windows **`.\Game\fmod\data\`** (`totalSound.fev` + `*.fsb`) e lê as tabelas de chaves de animação de armas em **`.\Game\fmod\table\*.csv`**.
   - Na distribuição base `client-rebirth`, `Game\FMOD\Data\` continha apenas `System.fsb` (`12.7 MB`), faltando `TotalSound.fev` (`1.77 MB`), `MainWeapon.fsb` (`5.59 MB`, 361 amostras de tiro), `SubWeapon.fsb` (`844 KB`), `CloseWeapon.fsb`, `WeaponParts.fsb` (recargas/ferrolho), `BulletImpact.fsb`, `ShellBounce.fsb`, `FootStep.fsb`, `CharacterVoice*.fsb`, `WorldFX.fsb` e todos os 4 CSVs de mapeamento em `Game\FMOD\Table\` (`MainWeapon.csv`, `SubWeapon.csv`, `CloseWeapon.csv`, `TacticalWeapon.csv`).
2. **Pipeline de Disparo Sonoro em `GameClient.dll` (`0x10221D60` -> `0x10019CB0`):**
   - `CPlayerWeaponPV` dispara o callback de `ModelKey` (`0x10221D60`), lê o atributo `FireSound` de `TheRaw.Gamdb00p` (formato de tokens entre colchetes `"[MainWeapon][AK47][6][-1]"`, parseado por `0x10019210`), anexa o sufixo `"_Local"` (`0x1048474C`) para armas em 1ª pessoa (`AK47_Local`) e resolve a chave `6 -> Fire` via `FMOD\Table\MainWeapon.csv` -> `/Global/Default/MainWeapon/AK47_Local/Fire00` dentro de `TotalSound.fev` + `MainWeapon.fsb`.
3. **Solução Permanente:**
   - Criado [`scripts/extract_fmod_runtime.py`](../scripts/extract_fmod_runtime.py), que descompacta todos os **31 arquivos íntegros (`109.86 MB`)** de `FMOD\Data\` e `FMOD\Table\` diretamente de `Game.Res00` / `Game.ResDt` (preservando `System.fsb` em disco e ignorando marcadores truncados `< 90 B`).
   - Integrada verificação automática em [`launch_game.bat`](../launch_game.bat) e [`scripts/d187_launcher.py`](../scripts/d187_launcher.py) caso `Game\FMOD\Data\TotalSound.fev` ou `MainWeapon.fsb` não estejam extraídos.

---

## 2. Causa Raiz de `AK47 Gold` / `M4a1 Gold` Caírem para `AK47` / `XM177-EX` ao Equipar no Inventário

A análise forense do log real da sessão (`mock_server_live.log` + `server_host.log`) combinada com a desmontagem de `GameClient.dll` e `GameServer.dll` identificou quatro causas encadeadas:

1. **Falha de persistência em `save_user_loadout` + releitura de fallback em `sync_active_loadout_ipc`:**
   - Quando o jogador equipava `1110036` (`M4a1 Gold`) ou `1120007` (`AK47 Gold`) na UI de Inventário (`CQ_ChangePart 0x240107`, 104B = 16B header + `<22I`), `save_user_loadout()` falhava caso `s2rebirth.db` tivesse sido revertido sem a tabela `user_loadout`, e `sync_active_loadout_ipc()` ignorava os slots recém-recebidos no pacote para reler `get_user_loadout()`, gravando os defaults `DEFAULT_POLICE_SLOTS` (`1110099` = `XM177-EX`/M4) e `DEFAULT_GANGSTER_SLOTS` (`1120006` = `AK47`) em `active_loadout.json`.
   - Ao iniciar a partida (`F5`), mesmo o cliente enviando a arma Gold equipada via UDP em `eClientConnectionState_LoggedIn` (`GameServer.dll` `0x10033B8D`), `EnsureClientFallbackLoadout` em `d187_server_host.cpp` sobrescrevia `pClientData + 0x80` (`pSlots[0..3]`) com o `active_loadout.json` default (`AK47` / `XM177-EX`) durante `OnClientEnterWorld` e `CPlayerObj::Respawn` (`AddDefaultWeapons` @ `0x1007BEE0`)!
2. **Correções Aplicadas no Servidor Hermit e no Host Dedicado:**
   - `save_user_loadout()` agora garante `CREATE TABLE IF NOT EXISTS user_loadout` de forma auto-recuperável (self-healing), normaliza IDs de 9 dígitos para `ItemGroup` de 7 dígitos, armazena cache em memória na sessão (`self.cached_loadout`) e `sync_active_loadout_ipc()` grava diretamente `police_slots` e `gangster_slots` recebidos em `CQ_ChangePart (0x240107)`.
   - `CQ_EquipOpen (0x240101)` agora despacha também `SN_SlotInfo (0x210113)` logo após `SN_ItemList (0x210111)`, mantendo `EquipMgr` (`+0x31C` / `+0x320`) 100% sincronizado ao reabrir o inventário.
   - Implementado `CQ_Unequip (0x240161 @ 0x10105663)` -> `SA_Unequip (0x240162 @ 0x10149070, <HIIII: 0, 0, team_flag, slot_code, fallback_gid)`, que restaura a arma padrão da facção e dispara automaticamente `CQ_ChangePart (0x240107)` em `0x10149156`.
   - Corrigidos `CQ_BuyItem (0x240201)` / `CQ_BuyCashItem (0x240203)` para normalizar `ShopItemIndex` de 9 dígitos (`ItemGroup*100 + PeriodIdx`, ex.: `114001201 -> 1140012`) ao salvar em `user_inventory` e responder com os layouts exatos de 64 bits de `SA_BuyItem` (`0x10148DF0`, `<HIQIBI`) e `SA_BuyCashItem` (`0x10149290`, `<HIQII`).
   - Em [`targets/district-187/server_host/d187_server_host.cpp`](../targets/district-187/server_host/d187_server_host.cpp), removido o cache estático por `FILETIME` em `LoadActiveLoadoutIPC()` e adicionado `memset(pSlots, 0, 4 * sizeof(void*))` em `EnsureClientFallbackLoadout` para garantir recarga limpa ao reentrar no mesmo mapa sem reiniciar `TheRawServer.exe`.
