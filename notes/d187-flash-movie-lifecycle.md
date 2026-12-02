# District 187 — Flash "Loading" Overlay Lifecycle

**Target:** `targets/district-187/client-rebirth/GameClient.dll` (32-bit x86, base `0x10000000`)
**Date:** 2026-12-02
**Context:** cliente entra em partida (UDP streaming OK, viewmodel/HUD prontos) mas o overlay Scaleform "Loading" nunca é dispensado. `CDispatch_Flash_LoadingDialog_Close::Dispatch()` em `+0xE5F20` funciona em ~33% dos testes — race condition suspeita.

## Resumo em uma frase

O "Loading" não é um `GFx::Movie` separado criado/destruído sob demanda; é um **estado persistente** de uma peça fixa do HUD manager (`0x10515E38`) controlado pelo `uint16` em `+0x180` — o dispatcher Close apenas escreve `0x0000` ali, e qualquer coisa que reescreva `0x0100` no mesmo frame vence a corrida.

## Objetos-chave (GameClient.dll)

| RVA / VA | Simbolo inferido | Observação |
|---|---|---|
| `0x20FA0` | `GetHUDOverlayMgr()` | Stub de singleton; faz lazy-init guarded pelo bit0 de `0x10516000`, retorna sempre `0x10515E38`. **405 callers** — é o HUD manager central. |
| `0x10515E38` | `g_HUDOverlayMgr` (instância estática) | Objeto C++ cujo campo de "Loading state" está no offset `+0x180`. |
| `0x10516000` | `g_HUDInitFlag` (byte) | Bit0 = HUD construído. Serve de guard para evitar ler `+0x180` antes do construtor rodar. |
| `0x10522218` | `g_FlashStateMgr` (ponteiro-para-ponteiro) | Singleton do `CFlashStateMgr` — recebe todos os `CDispatch_Flash_*::Dispatch(this=g_FlashStateMgr->ptr)` thiscalls. Byte `[*p + 0x3004]` controla qual branch o `LoadComplete` segue. |

### Layout do bloco Loading em `g_HUDOverlayMgr` (`0x10515E38`)

| Offset | Tipo | Significado |
|---|---|---|
| `+0x168` | double | fade clock / elapsed (gravado 0.0 no Close) |
| `+0x170` | double | open-time (lido de `qword [0x1049A7D0]` no Open) |
| `+0x178` | double | close-time (0.0 no Close) |
| `+0x180` | **uint16** | **flag de visibilidade — `0x0100` = OPEN, `0x0000` = CLOSED** |
| `+0x188` | `const char*` | id da string localizada "Loading..." (passado para `IGameDatabase::vtbl+0x44` no Open) |

## Dispatchers de lifecycle

Todos são `thiscall` com `ecx = g_FlashStateMgr->ptr` (igual ao `d187_frida_force_loadcomplete.py`).

### `CDispatch_Flash_LoadingDialog_Open::Dispatch` @ `RVA 0xE5EB0`

```
call   0x10020FA0                 ; eax = g_HUDOverlayMgr (0x10515E38)
fld    qword ptr [0x1049A7D0]     ; load open-duration constant
fstp   qword ptr [esi+0x170]      ; obj->openTime  = const
fldz
fst    qword ptr [esi+0x178]      ; obj->closeTime = 0
mov    ecx, [0x1054BC30]          ; IGameDatabase singleton
mov    edx, [ecx->vtbl + 0x40]
call   edx                        ; db->GetSomething()
mov    edx, [eax->vtbl + 0x44]
call   edx                        ; resolve localized "Loading..." string
fstp   qword ptr [esi+0x168]      ; obj->fadeClock = resolved
mov    word  ptr [esi+0x180], 0x100  ; STATE = OPEN ✅
ret    4
```

### `CDispatch_Flash_LoadingDialog_Close::Dispatch` @ `RVA 0xE5F20`

```
call   0x10020FA0                 ; eax = g_HUDOverlayMgr
fldz
fst    qword ptr [eax+0x170]      ; obj->openTime = 0
mov    word  ptr [eax+0x180], 0   ; STATE = CLOSED ✅
fstp   qword ptr [eax+0x178]      ; obj->closeTime = 0
ret    4
```

Note que **nenhum frame-tick / unload / signal é feito**. É puro state-flip.

### `CDispatch_Flash_LoadComplete::Dispatch` @ `RVA 0xD7730`

Faz muito mais: lê `g_FlashStateMgr`, invoca `0x10076490`, despacha `"CDispatch_Flash_LoadComplete::Dispatch()"` (string em `0x1049A018`) pelo próprio pipeline (recursão de telemetria), e então branches em `byte [FSM->ptr + 0x3004]`:

- `byte == 0`: executa `ChangeScene(0xA)` — **ruim em in-match**, derruba o jogador para a cena anterior.
- `byte != 0`: emite `"newScene.open"` no state manager — **o path correto de transição**.

O byte `+0x3004` é o que determina se a cena é "in-game" (transição) ou "menu" (voltar). É escrito pelo construtor da cena.

## Hipótese da race (3 competidores)

1. **`CDispatch_Flash_LoadingDialog_Open`** do server-side `SN_LockBegin`/matchmaking que possivelmente re-dispara após spawn.
2. **`CDispatch_Flash_LoadingDialog_Close`** manual do Frida (atual script force).
3. **`CDispatch_Flash_LoadComplete`** natural quando `ChangeScene` finaliza — que **também** reseta `+0x180` para 0 indiretamente (via `newScene.open` -> scene constructor rewriting the whole HUD block).

Como o dispatcher Close é apenas `mov word [+0x180], 0` e `fldz`/`fstp` (uns 6 writes), um Open reentrante dentro do mesmo tick (60 Hz = ~16 ms) sobrescreve o estado imediatamente. O ~33 % de sucesso bate com o cenário: Open chega 2× a cada 3 frames no período de transição login→in-match (há pacotes `SN_LockEnd`, `SN_Info` e `SN_UserList` chegando em rajada), e só funciona quando o Close cai na janela entre eles.

## Como validar na sessão viva

Rode:

```
python scripts/d187_frida_flash_lifecycle.py --seconds 60 --snap-interval 2
```

e observe no log:

- `STATE_TRANSITION from=256 to=0` seguido imediatamente de `from=0 to=256` dentro de 100 ms = **confirma race**.
- `DLG_OPEN_enter` após o seu `force_close` = **confirma re-opener** (anote o thread-id / backtrace pela extensão natural do script).

Para testar bypass total do dispatcher:

```
python scripts/d187_frida_flash_lifecycle.py --force-write --seconds 30
```

O `forceWrite0()` escreve diretamente `0x0000` no `+0x180`. Se o overlay reaparecer em <500 ms, há um Open reentrante — nesse caso o fix real é patchar o `mov word [esi+0x180], 0x100` em `0xE5EB0+0x57` para `mov word [esi+0x180], 0x000` (NOP-neutralize o Open por 2 bytes: `66 C7 86 80 01 00 00 **00 01**` → `**00 00**`).

## Próximos passos sugeridos

1. Rodar o probe acima durante uma sessão real que trave em "Loading".
2. Se confirmar race: capturar backtrace do segundo Open (via `Thread.backtrace(this.context, Backtracer.ACCURATE)` dentro do `onEnter` do `dlgOpen`).
3. Se o emissor for o próprio servidor Hermit de teste, remover a emissão de `CDispatch_Flash_LoadingDialog_Open` após `SN_Info(scene=3)`.
4. Alternativamente, patch estático do dispatcher Open (2 bytes) para transformar-o em no-op durante in-match — reversível via toggle.

## Arquivos relacionados

- `scripts/d187_frida_flash_lifecycle.py` — este probe
- `scripts/d187_frida_force_loadcomplete.py` — probe original que motivou a investigação
- `targets/district-187/client-rebirth/GameClient.dll` — binário alvo
