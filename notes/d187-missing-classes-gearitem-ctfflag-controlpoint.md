# District 187 — "Server is missing class" nos warnings do Engine_Server.dll

**Data:** 2026-11-30
**Alvo:** `targets/district-187/client-rebirth/Game/GameServer.dll`
**Sintoma:**
```
[Engine] LoadObjects - Server is missing class GearItem
[Engine] LoadObjects - Server is missing class CTFFlagBase (xN)
[Engine] LoadObjects - Server is missing class ControlPoint (xN)
[Engine] LoadObjects - Server is missing class Controller
```
(ver o estado anterior em `targets/district-187/traffic/server_host.log`).

## TL;DR

Essas 5 classes (`Controller`, `GearItem`, `CTFFlag`, `CTFFlagBase`, `ControlPoint`)
**nunca** são registradas pelo `GameServer.dll` desta build do D187/S2 Rebirth —
não foram compiladas nessa DLL server-side. O `Engine_Server.dll` trata a ausência
como **warning não-fatal**: o objeto órfão é silenciosamente pulado em
`CServerMgr::LoadObjects` (`0x1006027E`). Os modos de jogo suportados
(TDM / BOMB / ELIMINATION) não consomem nenhuma dessas classes, portanto o impacto
operacional é zero.

A correção aplicada em `d187_server_host.cpp` é **cosmética**: categoriza os 5
símbolos como `[EXPECTED]` e deduplica a emissão. Qualquer OUTRA classe faltante
no futuro continua destacada como `[WARN]` (bug real).

## Evidências do binário

### 1. GameServer.dll registra as classes via `ObjectDLLSetup` (RVA 0x5B9C0)

Export oficial de `GameServer.dll`:

| Ordinal | Nome                        | RVA        |
|---------|-----------------------------|------------|
| 8       | GatherResourcesPostObjects  | 0x0007FB10 |
| 9       | GatherResourcesPreObjects   | 0x0007FAC0 |
| 10      | GetIGameWorldEdit           | 0x0005A940 |
| **11**  | **ObjectDLLSetup**          | **0x0005B9C0** |
| 12      | SetMasterDatabase           | 0x0005E630 |

Disassembly de `ObjectDLLSetup`:
```asm
0x1005b9c0  mov  eax, [esp+0xc]           ; pVersion*
0x1005b9c4  mov  ecx, [esp+0x8]           ; pILTServer*
0x1005b9c8  mov  [eax], 1                 ; *pVersion = 1
0x1005b9cf  mov  esi, [0x101f056c]        ; ESI = global class list head
0x1005b9d5  mov  [0x101e5aa8], ecx        ; g_pLTServer = pILTServer
...
0x1005b9f3  call [0x1018c2cc]             ; malloc(count*4) -> ClassDef**
0x1005ba00  xor  ecx, ecx
0x1005ba10  mov  edx, [eax]               ; node->classdef
0x1005ba18  mov  [esi+ecx*4], edx         ; array[i] = node->classdef
0x1005ba1b  mov  eax, [eax+4]             ; node->next
0x1005ba1e  inc  ecx
0x1005ba21  jne  0x1005ba10               ; walk linked list
...
0x1005ba29  mov  eax, [0x101f0568]        ; return ClassDef**
0x1005ba2f  ret
```

A lista encadeada estática em `GameServer.dll` BSS (`0x101F056C`, head)
é alimentada por **133 constructors globais**, cada um com o padrão:

```asm
A1 6C 05 1F 10              mov eax, [0x101f056c]
A3 <node+4>                 mov [node+4], eax         ; node->next = head
C7 05 6C 05 1F 10 <node>    mov [0x101f056c], node    ; head = &node
C3                          ret
```

### 2. Nenhuma das 5 classes "missing" existe em GameServer.dll

Script de extração (grep binário + inserter pattern) confirma **133 classes
registradas**. Procura textual por `GearItem`, `CTFFlag`, `CTFFlagBase`,
`ControlPoint`, `Controller` em **todas** as DLLs do pacote:

| Classe        | GameServer.dll | GameClient.dll | ClientFx.dll | Engine_Server.dll |
|---------------|:---:|:---:|:---:|:---:|
| GearItem      | 0 | 0 | 0 | 0 |
| CTFFlag       | 0 | 0 | 0 | 0 |
| CTFFlagBase   | 0 | 0 | 0 | 0 |
| ControlPoint  | 0 | 0 | 0 | 0 |
| Controller    | 0 | 14 (apenas `CMissionController_*`) | 4 | 0 |

Observação: `Controller` em `GameClient.dll` são RTTI de
`CMissionController_Bomb/Carry/PickupItem/Escape/Convoy/Event` — **classes de
game mode client-side**, não classes de objeto-de-mundo registradas no server.

### 3. Mapas que referenciam as classes faltantes

Grep binário em todos os 22 `.World00p` em `client-rebirth/Game/Worlds/`:

| World                    | CTFFlag | CTFFlagBase | ControlPoint | Controller | GearItem |
|--------------------------|:---:|:---:|:---:|:---:|:---:|
| **DeadWood1.World00p**   | 4   | 4   | 10  | 1   | 16  |
| Todos os outros 21 mapas | 0   | 0   | 0   | **1**   | 0   |

- `Controller` é a entidade **órfã do editor DEdit** (1 por mapa, em todos).
- `GearItem`/`CTFFlag*`/`ControlPoint` só existem em `DeadWood1` → mapa que
  originalmente suportaria **CTF/DOM** além de TDM.

### 4. Comportamento do Engine ao faltar classe

Disassembly de `Engine_Server.dll::CServerMgr::LoadObjects` em torno de 0x10060272:

```asm
0x10060272  lea  eax, [ebp-0x4a8]
0x10060278  push eax                       ; class name buffer
0x10060279  push 0x10158200                ; "LoadObjects - Server is missing class %s"
0x1006027e  call ConsolePrintf             ; log warning
0x10060283  cmp  byte [0x10180121], 0      ; silence-flag already set?
0x1006028c  jne  0x100602d6                ; skip further dialog
0x1006028e  push "'%s'"                    ; dialog detail format
...
0x100602a5  push 0x10158100                ; filename tag
0x100602af  call 0x1013d1f0                ; severity dispatcher (0x44c,0x44d,0x44e)
0x100602b4  add  esp, 0x1c
0x100602b7  sub  eax, 0x44c
0x100602bc  je   0x100602d5                ; -> int3 (abort) only if 0x44c
0x100602be  dec  eax
0x100602bf  je   0x100602cd                ; -> call exception handler
0x100602c1  dec  eax
0x100602c2  jne  0x100602d6                ; -> continue quietly
0x100602c4  mov  byte [0x10180121], 1      ; set silence flag
0x100602cb  jmp  0x100602d6
...
0x100602d6  mov  [ebp+0x3c], 0             ; m_classHandle = NULL
0x100602d9  cmp  [ebp+0x58], 0             ; ClassDef resolved?
0x100602dc  je   0x100602ea                ; jump over Instantiate if NULL
0x100602de  push [ebp+0x58]
0x100602e1  call 0x1005f08e                ; InstantiateFromClass(ClassDef*)
0x100602e7  mov  [ebp+0x3c], eax
0x100602ea  ...                            ; continue LoadObjects loop
```

O retorno do dispatcher em `0x1013d1f0` com valor `0x44e` ("warning") é o default
em servidor dedicado sem UI → a path é: log string -> seta silence flag ->
`continue`. A classe faltante vira `classHandle = NULL` e o objeto é pulado em
`0x100602dc je 0x100602ea`.

**Conclusão: ausência dessas classes é tolerada; apenas o objeto é descartado.**

## Impacto por modo de jogo (D187 server host)

| Modo (`d187_server_host.cpp`) | Classes necessárias                 | DeadWood1 jogável? |
|--------------------------------|-------------------------------------|---------------------|
| `MODE_TDM` (2)                 | StartPoint, CPlayerObj, WeaponItem | ✔ (perde só adornos CTF) |
| `MODE_BOMB` (3)                | StartPoint, CPlayerObj, WeaponItem | ✔ |
| `MODE_ELIMINATION` (6)         | StartPoint, CPlayerObj, WeaponItem | ✔ |
| (CTF — não implementado)       | CTFFlag, CTFFlagBase, Controller   | ✘ (classes ausentes) |
| (Domination — não implementado)| ControlPoint, GearItem, Controller | ✘ |

## Correção aplicada

`targets/district-187/server_host/d187_server_host.cpp` →
`ServerAppHandler::ConsoleOutputFn` agora:

1. Reconhece a substring `"is missing class"`.
2. Extrai o nome da classe.
3. Confronta com a whitelist `{Controller, GearItem, CTFFlag, CTFFlagBase, ControlPoint}`.
4. Imprime uma vez por classe com prefixo `[EXPECTED]` (whitelist) ou `[WARN]`
   (outros nomes → bug real).
5. Silencia duplicatas subsequentes do mesmo nome.

Output pós-fix validado em `--map DeadWood1 --port 27899 --timeout 5`:

```
[Engine][EXPECTED] LoadObjects - Server is missing class GearItem (class='GearItem' not registered by GameServer.dll ObjectDLLSetup)
[Engine][EXPECTED] LoadObjects - Server is missing class CTFFlagBase (class='CTFFlagBase' not registered by GameServer.dll ObjectDLLSetup)
[Engine][EXPECTED] LoadObjects - Server is missing class ControlPoint (class='ControlPoint' not registered by GameServer.dll ObjectDLLSetup)
```

16 instâncias de `GearItem`, 4 de `CTFFlagBase` e 10 de `ControlPoint` são
colapsadas em 3 linhas `[EXPECTED]` — a inundação de log foi eliminada.

## Workaround / alternativa de longo prazo (não aplicado)

Se futuramente for desejado habilitar CTF/DOM nativo em `DeadWood1`, as 4 classes
precisariam ser **adicionadas por hook externo** no fluxo `ObjectDLLSetup` do
nosso server host (inserir ClassDef sintético no head list `0x101F056C` ANTES de
`LoadBinaries` retornar). Isso exige:

1. Fabricar um `ClassDef` estático em `d187_server_host.cpp` com os offsets corretos:
   - `+0x00` name ptr ("GearItem")
   - `+0x04` parent name ptr ("GameBase")
   - `+0x10..+0x18` construtor/destrutor stubs (ou reaproveitar os de uma classe
     servidor existente compatível, ex: `PickupItem` RVA ~0x101BA63C)
   - `+0x20` property count = 0
   - `+0x34` property array ptr → `"__NOPROP__"` sentinela
2. Linkar o node na lista encadeada via `g_hGameServer + 0x1F056C` logo depois de
   `LoadBinaries` e ANTES de `StartWorld`.
3. Implementar o game-mode mgr correspondente (não existe em `GameServer.dll`
   atual — exigiria um controller server-side novo em C++).

Esse esforço é desproporcional ao payoff (1 mapa, 1 modo extra). Deixado em
backlog.

## Referências cruzadas

- `targets/district-187/server_host/d187_server_host.cpp` — fix aplicado em `ConsoleOutputFn`
- `scripts/map_gameserver_internals.py` — extrator das 133 classes
- `targets/district-187/data/gameserver_internals.json` — snapshot RTTI
- `targets/district-187/traffic/server_host.log` — log validado pós-fix
- `notes/d187-native-server-host-and-lobby-protocol-breakthroughs.md` — contexto do host nativo
