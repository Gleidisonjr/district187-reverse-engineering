# District 187 — Arquitetura Runtime do Motor de Áudio FMOD (`CSoundEventEnv` & `PlaySoundEvent`)

- **Descoberto por:** `agy`
- **Data:** 2026-11-30
- **Alvo:** [`targets/district-187/`](../targets/district-187/README.md) (`TheRaw.exe`, `fmod_event.dll`, `fmodex.dll`, `Game/GameClient.dll`, `Game/Game.Res00`)
- **Arquivos de implementação:**
  - [`scripts/extract_fmod_runtime.py`](../scripts/extract_fmod_runtime.py)
  - [`launch_game.bat`](../launch_game.bat) & [`scripts/d187_launcher.py`](../scripts/d187_launcher.py)
  - [`scripts/d187_autotest.py`](../scripts/d187_autotest.py)

---

## 1. Bypass do VFS HBEK (`.Res00`) pelo `fmod_event.dll`

A inspeção de módulos carregados em `TheRaw.exe` e a desmontagem de `CSoundEventEnv` (`TheRaw.exe` `0x007F4CE0..0x007F4E80`) revelaram por que nenhum disparo, recarga ou impacto de arma reproduzia som:

- Assim como o Scaleform GFx (`Interface\Flash\`), `CSoundEventEnv` inicializa `FMOD::EventSystem::setMediaPath` e `FMOD::EventSystem::load` diretamente contra o caminho do sistema de arquivos do Windows **`.\Game\fmod\data\`** (`totalSound.fev` + `*.fsb`) e lê as tabelas de mapeamento de eventos de armas em **`.\Game\fmod\table\*.csv`**.
- Na distribuição base `client-rebirth`, `Game\FMOD\Data\` continha apenas `System.fsb` (`12.7 MB`), faltando `TotalSound.fev` (`1.77 MB`), `MainWeapon.fsb` (`5.59 MB`, 361 amostras de tiro), `SubWeapon.fsb` (`844 KB`), `CloseWeapon.fsb`, `CloseWeaponImpact.fsb`, `TacticalWeapon.fsb`, `TacticalWeaponImpact.fsb`, `WeaponParts.fsb` (recargas/ferrolho), `WeaponDrop.fsb`, `BulletImpact.fsb`, `ShellBounce.fsb`, `FootStep.fsb`, `Land.fsb`, `CharacterVoice*.fsb`, `WorldFX.fsb` e os 4 CSVs em `Game\FMOD\Table\` (`MainWeapon.csv`, `SubWeapon.csv`, `CloseWeapon.csv`, `TacticalWeapon.csv`).

---

## 2. Pipeline de Disparo Sonoro em `GameClient.dll` (`0x10221D60` -> `0x10019CB0`)

1. `CPlayerWeaponPV` dispara o callback de `ModelKey` (`0x10221D60`) durante a animação em 1ª pessoa e lê o atributo `FireSound` de `TheRaw.Gamdb00p`.
2. `CClientSoundMgr::PlaySoundEvent` (`0x10019CB0`) invoca `0x10019210` para parsear tokens entre colchetes `"[MainWeapon][AK47][6][-1]"`:
   - Token 0 (`[MainWeapon]`): categoria FMOD + tabela `FMOD\Table\MainWeapon.csv`.
   - Token 1 (`[AK47]`): subgrupo da arma, ao qual `0x10019DDA..0x10019DE6` anexa `"_Local"` (`0x1048474C`) para áudio estéreo de 1ª pessoa (`AK47_Local`).
   - Token 2 (`[6]`): chave mapeada em `MainWeapon.csv` (`Select,0,4`, `Fire,1,6`, `SilencedFire,2,8`) para `/Global/Default/MainWeapon/AK47_Local/Fire00` dentro de `TotalSound.fev` + `MainWeapon.fsb`.

---

## 3. Extração Automática e Verificação E2E (`FMOD_OK = 0`)

- [`scripts/extract_fmod_runtime.py`](../scripts/extract_fmod_runtime.py) descompacta todos os **31 arquivos íntegros (`109.86 MB`)** de `FMOD\Data\` e `FMOD\Table\` a partir de `Game.Res00` / `Game.ResDt` (ignorando marcadores truncados `< 90 B` e preservando `System.fsb`).
- [`launch_game.bat`](../launch_game.bat) e [`scripts/d187_launcher.py`](../scripts/d187_launcher.py) verificam `TotalSound.fev`, `MainWeapon.fsb` e `Table\MainWeapon.csv` antes de iniciar `TheRaw.exe`.
- Validado via sonda Frida em [`scripts/d187_autotest.py`](../scripts/d187_autotest.py) (`--fire-weapon --frida`, run `20261130-091054-e2e`): `11` eventos `FMOD_Event_start -> 0` (`events_err = 0`) e handles válidos em `PlaySoundEvent` (`hAK=0x4220eec8`, `hM4=0x4220f030`).
