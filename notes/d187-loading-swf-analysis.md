# District 187 — Loading Screen Flash/Scaleform Analysis

## Arquivos descobertos

Tudo da UI vive em **dois movies CFX (Scaleform GFx)** monolíticos — não há SWF separado por dialog:

| Arquivo | Tamanho | Magic | Papel |
|---|---|---|---|
| `Interface/Flash/Menu.gfx` | 534.023 B | `CFX\x08` | Lobby/menu — contém **`LoadingDialog`** (modal "Please wait") + **`LoadingScenes`** (tela cheia pré-match com arte do mapa) |
| `Interface/Flash/Ingame.gfx` | 93.606 B | `CFX\x08` | HUD in-match — contém `MapLoader`, `ImgLoader` (streaming de ícones/mapa), sem dialogo modal |
| `Interface/Flash/Library/LoadingScreen/*.dds` | ~1 MB cada | DDS | Arte 1024x1024 de fundo por mapa (`TwoWay_Loading.dds`, `TheBank_Loading.dds`, etc.) usada por `LoadingScenes` |

Formato: `CFX\x08` + 4B size + **zlib stream** (equivalente a SWF comprimido). Decomprimido com `zlib.decompress(data[8:])` — `Menu.gfx` expande para 2.827.565 B, `Ingame.gfx` para 330.106 B. Já existe `Menu.gfx.dec` pré-decomprimido no disco.

## Classes ActionScript 2 identificadas em `Menu.gfx`

```
com.cjgamelab.s2.view.component.popup.loading.LoadingDialog
com.cjgamelab.s2.view.component.popup.tournament.TournamentLoadingDialog
com.cjgamelab.s2.view.component.lobby.loading.LoadingScenes
com.cjgamelab.s2.view.mediator.popup.LoadingDialogMediator
```

Framework: **PureMVC** (Mediator pattern). Eventos pub/sub observados:

```
CLIENT_REQUEST_SHOW_LOADING_DIALOG   -> mediator chama LoadingDialog.open()
CLIENT_REQUEST_HIDE_LOADING_DIALOG   -> mediator chama LoadingDialog.close()
POPUP_LOADING_DIALOG / POPUP_LOADING_CLOSE_DIALOG
SHOW_LOADING
loadingDialogClosed
```

Canal AS↔C++ = **Scaleform GFx `ExternalInterface`** (string `ExternalInterface` + `ExternalInterfaceRequest` confirmada em `Menu.gfx`). Não é `fscommand` clássico — cada chamada AS vira um `CDispatch_Flash_*::Dispatch()` no lado nativo.

## Bridges nativas em `GameClient.dll` (5.566.992 B)

Procura por `CDispatch_Flash_*Loading*` retornou **duas únicas pontes** para o modal:

```
CDispatch_Flash_LoadingDialog_Open@@      // AS -> C++ : "abri o modal, me avisa quando fechar"
CDispatch_Flash_LoadingDialog_Close@@     // AS -> C++ : "usuário fechou / Close() foi chamado"
```

E uma classe nativa dedicada para o overlay in-match full-screen (o que exibe `YÜKLENİYOR`):

```
CInGameLoadingHandler@@                   // gerencia a tela cheia de loading entre Scene change
```

Strings exportadas pareadas (lado C++): `LoadingDialog.Close`, `LoadingDialog.close`, `LoadingDialog.open`, `LoadingDialog_Open`, `LoadingDialog_Close`.

## Fluxo real do "YÜKLENİYOR" + "OYUNA BAŞLA"

1. **"Please wait" modal** (botão sumidouro no lobby) = `LoadingDialog` do `Menu.gfx`.
   - Aberto quando C++ publica notification `CLIENT_REQUEST_SHOW_LOADING_DIALOG` via Scaleform `Invoke`.
   - Fechado por `CLIENT_REQUEST_HIDE_LOADING_DIALOG` **OU** pelo cliente clicando no X → AS chama `_root.CallCPP("LoadingDialog_Close")` → `CDispatch_Flash_LoadingDialog_Close::Dispatch()`.
   - Já está domado pela Fase 7/12 (`IsPacketerrorMessage=0` + `SN_LockEnd 0x210121` + `mov [eax+0x64], 0` em `0x100d752b`).

2. **"OYUNA BAŞLA" (Start Match) + tela cheia YÜKLENİYOR** = `LoadingScenes` do `Menu.gfx` (não é dialog modal, é cena de lobby em cima da sala). Dismissed pela máquina de estados server-driven, não por callback Flash:
   - Trigger: `NPlay_SN_BattleInfo` chega → `CInGameLoadingHandler` nativo assume → troca para cena in-game (`ChangeScene(3)` já implementado na Fase 14 via `SN_Info 0x220203`).
   - O **F5 / OYUNA BAŞLA** dispara `CN_PlayStartButton 0x222103` e o servidor responde com `SN_HostConnect 0x420303` → `CMissionMgr::StartGameAsClient("127.0.0.1:27888")` (Fase 14).

## Recomendação operacional

- **Para derrubar manualmente o modal "Please wait"**: invoque pelo lado nativo `CDispatch_Flash_LoadingDialog_Close::Dispatch()` (ou injete via Frida uma chamada a `pMovie->Invoke("_root.LoadingDialog.close", 0, 0)`). O caminho mais limpo continua sendo o já validado: garantir que o servidor envie `SN_LockEnd (0x210121)` com os campos corretos — isso o motor despacha sozinho via `CDispatch_NLaunch_NLock_SN_LockEnd @ 0x10032f30`.
- **Para pular a tela cheia de loading pré-match (YÜKLENİYOR)**: hook em `CInGameLoadingHandler` forçando conclusão imediata, OU emissão rápida de `SN_BattleInfo` + `SN_HostConnect` pelo mock server — não existe dispatcher Flash para fechá-la, é controlada por estado nativo.
- Para modding futuro: `LoadingDialog.close` e `LoadingDialog.open` também aparecem como **strings AS cruas** dentro do CFX — podem ser invocados diretamente via Scaleform `Invoke` externo (Frida + `fmod_event.dll`-style hook em `GFxMovieView::Invoke`).

## Evidência
- `Menu.gfx` offsets zlib: header 8B, carga comprimida em `[0x08:]`, strings ASCII extraídas: 379 ocorrências loading-related.
- `GameClient.dll`: 519 dispatchers `CDispatch_Flash_*`; apenas 2 são `*Loading*` (Open/Close). `CInGameLoadingHandler` é classe nativa com RTTI próprio.
- Overlay "please wait" previamente mapeado em `0x100d752b: mov dword ptr [eax+0x64], 0` (Fase 7/12) é o sink interno do mesmo `LoadingDialogMediator`.
