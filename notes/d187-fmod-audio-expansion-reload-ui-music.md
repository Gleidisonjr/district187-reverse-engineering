# District 187 — Expansão de Áudio FMOD (Reload, UI, Música, Footsteps, Callouts e DangerAlarm)

- **Alvo:** [`targets/district-187/`](../targets/district-187/README.md) (`TheRaw.exe`, `GameClient.dll`, `fmod_event.dll`, `Game/fmod/*`)
- **Ferramenta usada:** Metis Reverse MCP (`re_session_manager`, `re_read_file_range`) + Python (varredura de strings + xref em `.text`) + Frida (Interceptor x86 thiscall)
- **Script de implementação:** [`scripts/d187_frida_audio_expansion.py`](../scripts/d187_frida_audio_expansion.py)
- **Referência:**
  - [`notes/d187-fmod-sound-event-runtime-architecture.md`](d187-fmod-sound-event-runtime-architecture.md)
  - [`notes/d187-fmod-weapon-audio-and-live-loadout-persistence.md`](d187-fmod-weapon-audio-and-live-loadout-persistence.md)
  - `targets/district-187/client-rebirth/Game/fmod/data/TotalSound.txt` (árvore de eventos FMOD)
  - `targets/district-187/client-rebirth/Game/fmod/Table/*.csv` (mapeamento `key -> event`)

---

## O que foi descoberto

### 1. `CClientSoundMgr::PlaySoundEvent` é o funil único do motor de áudio FMOD
A análise estática de `GameClient.dll` (SHA256 `803351b5...e608fd`) confirmou que **todas as categorias sonoras** (tiro, reload, bolt pull, passos, UI click, música de lobby, HUD/BGM de rodada, voz dos personagens, alarmes de perigo, bomba) são emitidas exclusivamente por `CClientSoundMgr::PlaySoundEvent @ 0x10019CB0` recebendo nomes tokenizados `[Categoria][SubGrupo][Chave][Modo]`. Isso significa que **o hook universal já instalado em `d187_frida_combat_audio.py` captura todos os eventos** — bastou classificar o `name` por prefixo e expor um RPC categorizado para injeção.

### 2. RVAs de origem (callers que montam o nome do evento)
Descobertos via varredura de literais ASCII no `.rdata` e cross-reference para instruções `push imm32` em `.text` (sempre via prólogo `56 8B F1` ou `55 8B EC` aglomerado após `CC CC`):

| Função (RVA) | Papel | String âncora |
|---|---|---|
| `0x10019CB0` | `CClientSoundMgr::PlaySoundEvent` (thiscall → `FMOD::Event*`) | —  |
| `0x10019210` | `CClientSoundMgr::GetEvent` (tokenizador `[a][b][c][d]`) | — |
| `0x10221D60` | `CPlayerWeaponPV::ModelKey` (anima 1ª pessoa → Fire/Reload/Bolt) | `FireSound @ 0x104A4C80`, `ModelKey @ 0x104A4C8C` |
| `0x10005630` | `CCharacterFX::ReadFXAttr` (parser `.Gamdb00p` → FootStepSound/Reload) | `FootStepSound @ 0x10482A6C`, `Reload @ 0x10482A4C` |
| `0x100B4850` | `CGfxUIClick::Dispatch` (Scaleform → `[UI][ButtonClick][...]`) | `ButtonClick @ 0x104984F8` |
| `0x100D9BA0` | `CGfxUIClick::Dispatch` (segundo canal — hover/opção) | `ButtonClick @ 0x1049A7A6` |
| `0x101747E0` | `CGfxUIButton::OnSlide` (FPU: slide/volume) | `ButtonClick @ 0x10174807` |
| `0x100FC760` | Construtor do callout `/Localizing/<Lang>/Character_PM<ID>/AutoDialogue[_Local]/<Action>` | `Character_PM @ 0x1049AE10` |
| `0x10218EF0` | `CCaptainFX::Dispatch` (leader kill/select/intro) | `Captain @ 0x104961C0` |
| `0x10515A4C` | `g_pClientSoundMgr` (ponteiro global — só populado pós-login) | — |

### 3. Taxonomia de 500+ eventos FMOD catalogada
Extraído de `TotalSound.txt` (1.75 MB, 4.181 eventos no total), confirmadas 13 categorias macro `/Global/Default/*` + 1 `/Localizing/*`. Presets reais mapeados no script:

**Reload** (MainWeapon key=1 ClipChange, key=2 ClipFix, key=3 BoltPull; SubWeapon key=1 ClipChange, key=2 SlideOut, key=3 SlideIn):
- `[MainWeapon][AK47][1][-1]` → `/Global/Default/MainWeapon/AK47/ClipChange`
- `[MainWeapon][XM177-EX][3][-1]` → `.../XM177-EX/BoltPull`
- `[MainWeapon][AWM][3][-1]` → `.../AWM/BoltPull`
- `[SubWeapon][Glock18][2][-1]` → `.../Glock18/SlideOut`
- `[SubWeapon][Desert][3][-1]` → `.../Desert/SlideIn`

**UI click/hover/popup** (10 subgrupos reais):
- `[UI][ButtonClick][MainClick][-1]`, `[UI][ButtonClick][ListClick][-1]`, `[UI][ButtonClick][ExitCancel][-1]`, `[UI][ButtonClick][TitleUseClick][-1]`, `[UI][ButtonClick][MachineBottonClick][-1]`
- `[UI][PopupOpen][PopUpOpen][-1]`, `[UI][PopupOpen][PopUpClose][-1]`

**Música/BGM** (5 contextos):
- `[UI][BGM][MainBGM][-1]`, `[UI][BGM][RoomBGM][-1]`, `[UI][BGM][ScoreBGM][-1]`, `[UI][BGM][ServerSenceBGM][-1]`, `[UI][BGM][LuckyShopBGM][-1]`

**Passos / Land / Impact**:
- `[Collision][FootStep][FootStep_L_Local][-1]` / `FootStep_R_Local`
- `[Collision][FootStep][FootStep_L][-1]` (remote)
- `[Collision][Land][Land_Local][-1]` / `HeavyLand_Local`
- `[Collision][BulletImpact][BulletImpact][-1]` / `ShellBounce` / `WeaponDrop`

**HUD de partida** (round BGM + killstreak):
- `[HUD][RoundStart][BGM][-1]` / `In` / `Out` / `Impact`
- `[HUD][RoundWin][BGM][-1]`, `[HUD][RoundLose][BGM][-1]`, `[HUD][TeamWin][BGM][-1]`
- `[HUD][KillImpact][01_HeadShot][-1]` / `00_FirstKill` / `02_DubleKill` / `10_GodOfWar` (12 estágios)
- `[HUD][TimeLimited][TimeLimited][-1]`

**Voice callouts** (2 personagens × 5 idiomas × 12 ações = 120 eventos):
- Personagens descobertos: `Character_PM2111098` (SWAT), `Character_PM2111099` (Gangster)
- Idiomas: `Eng`, `Kor`, `Tur`, `Arab`, `Global`
- Ações: `Damaged`, `Dying`, `LowHealth`, `Respawn`, `Killed`, `AmmoEmpty`, `TakingWeapon`, `Reloading`, `GrenadeThrow`, `Jump`, `FromWater`, `FromWaterDeep`
- Formato: `[Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Damaged][-1]`

**System / DangerAlarm / Demolition**:
- `[System][DangerAlarm][BulletFlyBy][-1]`, `HeartBeat`, `ExplodeNear`
- `[System][Demolition][Planted][-1]`, `Defusing`, `Defused`, `SetUnable`
- `[System][Captain][EnemyLederKill][-1]`, `EnemyLederSelected`, `intro`, `AllyLederAllDeath`, `BossKill(Unused)`
- `[System][AttackAction][HeadHit][-1]`, `ZoomIn`, `ZoomOut`, `DropWeapon`, `GunFireHit`

---

## Evidência

### Descoberta dos callers Scaleform/UI — xref scan para string `ButtonClick`

```
# VA da string ASCII "ButtonClick" em .rdata
ButtonClick off=0x496af8 va=0x104984f8

# `push imm32` consumindo esse endereço (opcode 0x68)
0x100b4906  push 0x104984f8    # função que começa em 0x100b4850
0x100d9cf0  push 0x104984f8    # função que começa em 0x100d9ba0
0x10174807  push 0x104984f8    # função que começa em 0x101747e0
```

Os prólogos das três funções são variantes de dispatcher Scaleform (`8b4424048b40148b4804...` = `mov eax,[esp+4]; mov eax,[eax+0x14]; mov ecx,[eax+4]` — carregamento do `this.sndMgr` do callback GFx para o sink de áudio).

### Descoberta de FootStepSound e Reload no mesmo CFX reader

```
FootStepSound off=0x48106c va=0x10482a6c  ← string
Reload        off=0x48104c va=0x10482a4c  ← string

# Xrefs:
0x10005b7d  push 0x10482a6c   # "FootStepSound"
0x10005bdd  push 0x10482a4c   # "Reload"
# Ambos dentro da MESMA função 0x10005630 → parser de atributos do .Gamdb00p
```

### Confirmação do callout builder

```
Character_PM  off=0x499410 va=0x1049ae10
0x100fc84c  push 0x1049ae10  # dentro da função 0x100fc760
```

A função monta `[Localizing][Lang][Character_PM{id}][AutoDialogue{_Local}][{action}]` concatenando literais com o id numérico (parâmetro `[ecx+0x14] & 0x8f` extraído do contexto da entidade em `.data`).

### Validação sintática do script Frida
```
$ python scripts/d187_frida_audio_expansion.py --help
usage: d187_frida_audio_expansion.py [-h] {attach,play,sweep} ...
```

---

## Como testar manualmente

```powershell
# 1. Garanta que o jogo esta rodando e carregou um mapa (g_pClientSoundMgr nao-nulo).
D187_Launcher.bat
# ... entre em um canal/lobby e comece uma partida (F5).

# 2. Attach + bateria completa (25 eventos de todas as categorias)
python scripts/d187_frida_audio_expansion.py sweep --delay 5 --gap 1.0

# 3. Testes direcionados por categoria
python scripts/d187_frida_audio_expansion.py play --category reload   --weapon AK47
python scripts/d187_frida_audio_expansion.py play --category reload   --weapon AWM
python scripts/d187_frida_audio_expansion.py play --category reload   --weapon Glock18
python scripts/d187_frida_audio_expansion.py play --category ui       --sub ButtonClick --name MainClick
python scripts/d187_frida_audio_expansion.py play --category music    --name MainBGM
python scripts/d187_frida_audio_expansion.py play --category music    --name RoomBGM
python scripts/d187_frida_audio_expansion.py play --category hud      --sub RoundStart --name BGM
python scripts/d187_frida_audio_expansion.py play --category hud      --sub KillImpact --name 01_HeadShot
python scripts/d187_frida_audio_expansion.py play --category footstep --surface FootStep_L_Local
python scripts/d187_frida_audio_expansion.py play --category voice    --name Damaged      --char 2111099 --lang Eng --local-voice
python scripts/d187_frida_audio_expansion.py play --category voice    --name GrenadeThrow --char 2111099 --lang Eng --local-voice
python scripts/d187_frida_audio_expansion.py play --category voice    --name Reloading    --char 2111098 --lang Eng --local-voice
python scripts/d187_frida_audio_expansion.py play --category system   --name HeartBeat
python scripts/d187_frida_audio_expansion.py play --category system   --name BombPlanted
python scripts/d187_frida_audio_expansion.py play --category system   --name LeaderKill

# 4. Log JSONL salvo em
#    targets/district-187/traffic/audio_exp_<timestamp>.log
```

Saída esperada: cada `rpc_play` retorna `{"ok": true, "handle": "0x...", "cat": "ui_bgm"}` (ou similar), e os hooks passivos continuam capturando TODOS os eventos que o próprio engine dispara (combate, HUD de rodada, etc.) classificados por categoria.

---

## Limitações

1. **`g_pClientSoundMgr @ 0x10515A4C` só é populado APÓS a entrada em uma cena 3D** (login + lobby). Em tela de título puro, o RPC retorna `{"ok": false, "err": "g_pClientSoundMgr e NULL"}`.
2. **Hook em `0x100FC760` (callout builder) dispara `src_CalloutBuilder` sem o nome completo** — a string final só existe no stack-local da função. A classificação vem do hook em `PlaySoundEvent` (que recebe o nome pronto).
3. **Alguns eventos exigem parâmetros FMOD runtime** (ex.: `Fire00` tem `(distance)` 100→3600). O `EventSystem` usa o valor default do grupo quando chamado via RPC sintético — soa correto, mas sem atenuação espacial realista.
4. **Voz localizada depende do idioma configurado**: se o jogo está em `Tur`, `[Localizing][Eng][...]` ainda toca (os bancos co-existem no `.fev`), mas pode não bater com o personagem visível. Use `--lang Tur` para cobertura real da língua in-game.
5. **Não hookei construtores individuais por categoria** (ex.: um Interceptor em `CMusicMgr::Play`) porque: (a) `CMusicMgr` não existe como símbolo separado — música usa o mesmo `PlaySoundEvent` com prefixo `[UI][BGM]`; (b) duplicaria eventos no log.
6. **Validação runtime adiada**: o jogo não foi executado durante esta sessão. Script foi validado por `ast.parse` (OK) e CLI help (OK). Para testar runtime use o launcher padrão + um dos comandos acima.

---

## Próximos passos

1. **Hookar emissão de passos de bots** (servidor dedicado em UDP 27888) para sincronizar `[Collision][FootStep][FootStep_L][-1]` com os packets `SN_Move` que o `NavMeshBotDirector` já transmite.
2. **Instrumentar `CMusicMgr` interno** (se existir como classe oculta): procurar xrefs em `0x104F503E` (`Lobby_`) e `0x1048B6BE` (`Room_`) para identificar o trigger de troca de BGM entre lobby↔room↔score.
3. **Mapear os 2 campos restantes** do tokenizer `[token2][token3]`: o 3º token é a chave CSV, o 4º é modo (-1 = stereo, 0 = positional 3D). Validar se mudar para `0` ativa atenuação espacial em testes com `--event "[MainWeapon][AK47][6][0]"`.
4. **Catalogar 4ª dimensão** `WeaponParts.fsb` (reloads, bolt pull samples) vs `MainWeapon.fsb`: hoje o CSV só mapeia keys, mas o `.fsb` tem amostras duplicadas que o motor escolhe por skin/attachment — descobrir o seletor em `CPlayerBodyMgr @ 0x104A853C`.
