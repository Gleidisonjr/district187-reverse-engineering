# D187 — Candidatos a Dispatcher Flash de Entrada In-Game

- **Alvo**: `targets/district-187/client-rebirth/Game/GameClient.dll`
- **Ferramenta**: `pefile` + `capstone` (x86) via [`scripts/analyze_ingame_dispatchers.py`](../scripts/analyze_ingame_dispatchers.py)
- **Contexto**: o jogo entra em partida, mas o overlay Scaleform de loading não some. `CDispatch_Flash_LoadingDialog_Close` sucede ~33% das runs; procuramos despachantes irmãos que disparem o render in-game de forma determinística.

## O que foi descoberto

- **50** classes `CDispatch_*` com nome contendo seeds de in-game/battle/mission/spawn/host-connect foram ranqueadas.
- O baseline `CDispatch_Flash_LoadComplete` (`RVA 0x0D7730`) pontuou **130** — todos os candidatos de pontuação próxima ou igual compartilham primitivas de cena com ele (`call 0x10076490`, `call 0x10056e70`, `call 0x10051ce0`).
- O top-5 revela **dois caminhos distintos** para destravar o overlay:
  1. **Caminho UI (Flash)**: `Clan_QuickMatch_MatchStart` e `Dev_LoadComplete` tocam o mesmo singleton `[0x10522218]` que `LoadComplete`, mas disparam via botão UI, não via rede.
  2. **Caminho Rede (Hermit)**: `SN_LockEnd` (`0x032F30`), `SN_HostConnect` (`0x138EE0`) e `SN_BattleStart` (`0x138B60`) são os despachantes autoritativos de transição de cena — já documentados em [`notes/d187-native-server-host-and-lobby-protocol-breakthroughs.md`](./d187-native-server-host-and-lobby-protocol-breakthroughs.md) como quem chama `ChangeScene(0/3)` e `CMissionMgr::StartGameAsClient`.
- Hipótese forte: **`SN_HostConnect`** é o dispatcher mais provável de ser o trigger faltante, porque é ele que roteia para `CMissionMgr::StartGameAsClient("127.0.0.1:27888")` — e o bug do overlay ocorre justamente após o servidor dedicado iniciar.

## Evidência

### Método

- Varredura ampla do DLL: `re.finditer(rb"\.\?AVCDispatch_[A-Za-z0-9_]+@@", raw)` → **810 classes `CDispatch_*`** totais (não só `Flash`; `Hermit` também).
- RTTI walk: `.?AV<name>@@` → `TypeDescriptor` → `COL` → `vftable` → slot 0 (ctor) e slot 1 (`Dispatch()`), exatamente igual ao padrão provado em `map_scaleform_flash_bridge.py`.
- Cada `Dispatch()` desmontado com `capstone` (90 primeiras instruções). Score combina:
  - **Keywords** (`hostconnect` +65, `lockend` +60, `spawn` +25, ...).
  - **Patterns** (compartilha primitiva de cena de LoadComplete +40, lê singleton `[0x10522218]` +20, escreve flag de singleton +30, empurra constante mágica `0x1049a018` +20).
  - **Tamanho** da função (penaliza stubs vazios).

### Top-20 Ranqueado

| # | Classe | Dispatch RVA | Dispatch VA | Score | Patterns | Keywords |
|---:|---|---|---|---:|---|---|
| 1 | `CDispatch_Flash_LoadComplete` | `0x0D7730` | `0x100d7730` | **130** | `reads_singleton`, `shares_scene_primitive:ChangeScene_like_A`, `shares_scene_primitive`, `pushes_magic_0x1049a018`, `shares_scene_primitive:SingletonCall_B`, `shares_scene_primitive:SceneHelper_C` | `loadcomplete` |
| 2 | `CDispatch_Flash_Clan_QuickMatch_MatchStart` | `0x0C0DF0` | `0x100c0df0` | **111** | `writes_singleton_flag`, `reads_singleton` | `matchstart`, `start` |
| 3 | `CDispatch_Flash_Dev_LoadComplete` | `0x11B240` | `0x1011b240` | **110** | `reads_singleton`, `shares_scene_primitive:ChangeScene_like_A`, `shares_scene_primitive` | `loadcomplete` |
| 4 | `CDispatch_NLaunch_NLock_SN_LockEnd` | `0x032F30` | `0x10032f30` | **95** | `reads_singleton` | `lockend` |
| 5 | `CDispatch_NHosting_NGuest_SN_HostConnect` | `0x138EE0` | `0x10138ee0` | **90** | `reads_singleton` | `hostconnect` |
| 6 | `CDispatch_Flash_Dev_RoomScene_ChangeRule` | `0x11C240` | `0x1011c240` | **86** | `writes_singleton_flag`, `reads_singleton` | `dev_roomscene`, `roomscene` |
| 7 | `CDispatch_NHosting_NGuest_SN_BattleStart` | `0x138B60` | `0x10138b60` | **69** | — | `battlestart`, `battle`, `start` |
| 8 | `CDispatch_Flash_Dev_RoomScene_TeamChange_Blue` | `0x11BA80` | `0x1011ba80` | **66** | `writes_singleton_flag` | `dev_roomscene`, `roomscene` |
| 9 | `CDispatch_Flash_LobbyScene_RoomList_ItemRangeReady` | `0x0D2C30` | `0x100d2c30` | **66** | `writes_singleton_flag`, `reads_singleton` | `ready` |
| 10 | `CDispatch_Flash_Dev_RoomScene_ReadyBtnClick` | `0x11B4F0` | `0x1011b4f0` | **62** | `reads_singleton` | `dev_roomscene`, `roomscene`, `ready` |
| 11 | `CDispatch_Flash_Dev_RoomScene_RuleChangeOpen` | `0x11B330` | `0x1011b330` | **61** | `reads_singleton` | `dev_roomscene`, `roomscene` |
| 12 | `CDispatch_Flash_Dev_RoomScene_Open` | `0x11BDE0` | `0x1011bde0` | **56** | `reads_singleton` | `dev_roomscene`, `roomscene` |
| 13 | `CDispatch_Flash_InGameExit` | `0x0CC430` | `0x100cc430` | **55** | `reads_singleton` | `ingame` |
| 14 | `CDispatch_Flash_InGame_Result_Open` | `0x0CBDE0` | `0x100cbde0` | **55** | `reads_singleton` | `ingame` |
| 15 | `CDispatch_Flash_InGameMissionComWindow_Close` | `0x0CA5F0` | `0x100ca5f0` | **50** | — | `ingame`, `mission` |
| 16 | `CDispatch_NBattle_NGame_SN_Kill` | `0x0CA700` | `0x100ca700` | **48** | `reads_singleton` | `battle` |
| 17 | `CDispatch_NBattle_NGame_SN_Revive` | `0x0CB960` | `0x100cb960` | **48** | `reads_singleton` | `battle` |
| 18 | `CDispatch_NMatchup_NChat_NN_BattleTeamRadio` | `0x0BD310` | `0x100bd310` | **48** | `reads_singleton` | `battle` |
| 19 | `CDispatch_NMatchup_NPlay_SN_BattleInfo` | `0x0CA860` | `0x100ca860` | **48** | `reads_singleton` | `battle` |
| 20 | `CDispatch_Flash_ConnectedFriendList_itemRangeReady` | `0x0F8A00` | `0x100f8a00` | **41** | `reads_singleton` | `ready` |

### Top-5 — Pseudocódigo / Disasm Head

#### #1 `CDispatch_Flash_LoadComplete`

- **Dispatch VA**: `0x100d7730` (RVA `0x0D7730`)
- **vtable VA**: `0x1049df18` (slot 0 ctor `0x101329b0`, slot 1 `Dispatch()`, slot 2 reserved)
- **Cena**: `Flash (UI-triggered)`
- **Scores**: keyword=40, pattern=80, size=10, **total=130**
- **Chamadas (até 8)**: `0x10076490`, `0x10056e70`, `0x10051ce0`, `0x100018f0`, `0x10051ce0`, `0x10051ce0`, `0x100528b0`, `0x1004b8a0`
- **Escritas de flag**: —
- **Opcodes Hermit diretos**: —

```asm
0x100d7730  mov eax, dword ptr [0x10522218]
0x100d7735  mov ecx, dword ptr [eax + 0xc]
0x100d7738  sub esp, 0x50
0x100d773b  push ebx
0x100d773c  push esi
0x100d773d  call 0x10076490
0x100d7742  mov ecx, dword ptr [0x10522218]
0x100d7748  mov edx, dword ptr [ecx]
0x100d774a  push 0x1049a018
0x100d774f  push edx
0x100d7750  call 0x10056e70
0x100d7755  add esp, 8
```

**Hipótese**: assinatura idêntica à de `LoadComplete` (mesma tag de dispatch + primitivas de cena) — provável equivalente funcional.

#### #2 `CDispatch_Flash_Clan_QuickMatch_MatchStart`

- **Dispatch VA**: `0x100c0df0` (RVA `0x0C0DF0`)
- **vtable VA**: `0x10498870` (slot 0 ctor `0x100bdc90`, slot 1 `Dispatch()`, slot 2 reserved)
- **Cena**: `Flash (UI-triggered)`
- **Scores**: keyword=46, pattern=50, size=15, **total=111**
- **Chamadas (até 8)**: `0x104700cc`, `0x100570d0`, `eax`, `eax`
- **Escritas de flag**: `dword ptr [esi + 0x10], 0`
- **Opcodes Hermit diretos**: —

```asm
0x100c0df0  mov eax, dword ptr [esp + 4]
0x100c0df4  mov eax, dword ptr [eax + 0x14]
0x100c0df7  mov ecx, dword ptr [eax + 0x44]
0x100c0dfa  and ecx, 0x8f
0x100c0e00  cmp cl, 2
0x100c0e03  jne 0x100c0e62
0x100c0e05  push ebx
0x100c0e06  mov bl, byte ptr [eax + 0x48]
0x100c0e09  push esi
0x100c0e0a  push 0x400
0x100c0e0f  call 0x104700cc
0x100c0e14  mov esi, eax
```

**Hipótese**: Flash de match-start que zera flag `[reg+off]` — padrão típico de 'escondendo overlay'.

#### #3 `CDispatch_Flash_Dev_LoadComplete`

- **Dispatch VA**: `0x1011b240` (RVA `0x11B240`)
- **vtable VA**: `0x1049c63c` (slot 0 ctor `0x1011c3d0`, slot 1 `Dispatch()`, slot 2 reserved)
- **Cena**: `Flash (UI-triggered)`
- **Scores**: keyword=40, pattern=60, size=10, **total=110**
- **Chamadas (até 8)**: `0x10049e20`, `0x100496d0`, `0x100486d0`, `0x10108420`, `0x1011b1f0`, `0x1012f060`, `0x10076490`
- **Escritas de flag**: —
- **Opcodes Hermit diretos**: —

```asm
0x1011b240  push 3
0x1011b242  call 0x10049e20
0x1011b247  mov ecx, eax
0x1011b249  call 0x100496d0
0x1011b24e  call 0x100486d0
0x1011b253  mov ecx, eax
0x1011b255  call 0x10108420
0x1011b25a  call 0x1011b1f0
0x1011b25f  mov ecx, eax
0x1011b261  call 0x1012f060
0x1011b266  mov eax, dword ptr [0x10522218]
0x1011b26b  mov ecx, dword ptr [eax + 0xc]
```

**Hipótese**: compartilha pelo menos uma primitiva de troca de cena com `LoadComplete`.

#### #4 `CDispatch_NLaunch_NLock_SN_LockEnd`

- **Dispatch VA**: `0x10032f30` (RVA `0x032F30`)
- **vtable VA**: `0x104a48bc` (slot 0 ctor `0x101941a0`, slot 1 `Dispatch()`, slot 2 reserved)
- **Cena**: `Other CDispatch_*`
- **Scores**: keyword=60, pattern=20, size=15, **total=95**
- **Chamadas (até 8)**: `0x10049e50`, `0x1004b8a0`, `0x10030c30`, `0x10010750`, `dword ptr [0x104824dc]`
- **Escritas de flag**: —
- **Opcodes Hermit diretos**: —

```asm
0x10032f30  sub esp, 0x5c
0x10032f33  push esi
0x10032f34  mov esi, dword ptr [esp + 0x64]
0x10032f38  movzx ecx, word ptr [esi + 0x10]
0x10032f3c  push edi
0x10032f3d  xor eax, eax
0x10032f3f  xor edi, edi
0x10032f41  cmp ax, cx
0x10032f44  jne 0x10032fa6
0x10032f46  cmp dword ptr [esi + 0x12], edi
0x10032f49  jne 0x10032fa6
0x10032f4b  mov ecx, dword ptr [0x10522218]
```

**Hipótese**: `ChangeScene(0)` autoritativo após login; em contexto in-game pode reprovar o overlay — testar como fallback.

#### #5 `CDispatch_NHosting_NGuest_SN_HostConnect`

- **Dispatch VA**: `0x10138ee0` (RVA `0x138EE0`)
- **vtable VA**: `0x1049e9e0` (slot 0 ctor `0x1013ad10`, slot 1 `Dispatch()`, slot 2 reserved)
- **Cena**: `Other CDispatch_*`
- **Scores**: keyword=65, pattern=20, size=5, **total=90**
- **Chamadas (até 8)**: `0x10022770`
- **Escritas de flag**: —
- **Opcodes Hermit diretos**: —

```asm
0x10138ee0  mov eax, dword ptr [0x10522218]
0x10138ee5  mov ecx, dword ptr [eax + 4]
0x10138ee8  sub esp, 0x38
0x10138eeb  cmp byte ptr [ecx + 0x194], 1
0x10138ef2  push ebx
0x10138ef3  push esi
0x10138ef4  push edi
0x10138ef5  jne 0x10138f0b
0x10138ef7  mov ecx, dword ptr [0x10516990]
0x10138efd  call 0x10022770
0x10138f02  pop edi
0x10138f03  pop esi
```

**Hipótese**: chama `CMissionMgr::StartGameAsClient(ip:27888)` — rota autoritativa do servidor→cliente para entrar na partida; prime suspeito de disparar o render.

## Limitações

- O analisador olha apenas as **primeiras ~90 instruções** de cada `Dispatch()`; cenas complexas podem ter a transição real após um branch condicional profundo.
- O pattern `shares_scene_primitive` só reconhece os 3 alvos observados em `LoadComplete` (`0x10076490`, `0x10056e70`, `0x10051ce0`). Outras funções do `CSceneMgr` existem e não estão mapeadas.
- `CDispatch_NHosting_NGuest_SN_HostConnect` tem apenas **1 call** no head (muito provavelmente um jump para `CMissionMgr::StartGameAsClient`) — o score pode estar subestimado.
- Nenhum dos candidatos foi validado em runtime; a ordem do ranking é um prior, não uma prova.
- Esta análise é **estática**: não detecta bind de `singleton[ecx]` vs valor de parâmetro, então alguns `writes_singleton_flag` podem ser stack locais (ex.: `[esp + 0x70]`) e não escritas reais no singleton.

## Próximos passos

1. **Validar top-5 em runtime**: em ordem, testar com Frida (overlay travado em partida):
   ```powershell
   python scripts/d187_frida_force_loadcomplete.py --force SN_HostConnect --loop 1
   python scripts/d187_frida_force_loadcomplete.py --force SN_LockEnd --loop 1
   python scripts/d187_frida_force_loadcomplete.py --force Clan_QuickMatch_MatchStart --loop 1
   python scripts/d187_frida_force_loadcomplete.py --force Dev_LoadComplete --loop 1
   python scripts/d187_frida_force_loadcomplete.py --force SN_BattleStart --loop 1
   ```
2. Se `SN_HostConnect` disparar o render 100% das vezes, mover a chamada para o servidor Hermit mock (`scripts/d187-mock-server.py`) imediatamente após o atual `SN_BattleStart`.
3. Expandir `KNOWN_SCENE_PRIMITIVES` conforme novos alvos sejam confirmados — a assinatura `mov [0x10522218] → sub esp, X → push ... → call` identifica novos membros de `CSceneMgr`.
4. Correlacionar com `targets/district-187/data/d187_protocol_schema.json` para checar se cada `CDispatch_N*_SN_*` tem um opcode Hermit dedicado que já poderia ser disparado via rede em vez de Frida.

## Artefatos

- JSON completo: [`targets/district-187/data/ingame_dispatcher_candidates.json`](../targets/district-187/data/ingame_dispatcher_candidates.json)
- Script analisador: [`scripts/analyze_ingame_dispatchers.py`](../scripts/analyze_ingame_dispatchers.py)
- Script Frida (atualizado com os novos candidatos): [`scripts/d187_frida_force_loadcomplete.py`](../scripts/d187_frida_force_loadcomplete.py)
- Baseline (530 classes Flash): [`targets/district-187/data/scaleform_flash_bridge.json`](../targets/district-187/data/scaleform_flash_bridge.json)