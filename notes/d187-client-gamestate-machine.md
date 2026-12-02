# District 187 — Máquina de Estado Client-Side (GameClient.dll) para Forçar InWorld

**Alvo:** `targets/district-187/client-rebirth/GameClient.dll` (ImageBase `0x10000000`)
**Ferramenta:** `pefile` + `capstone` + cross-ref com `notes/d187-gameclient-scene-state-machine.md` e `notes/d187-black-screen-loading-scene-and-render3d-analysis.md`
**Data:** 2026-12-02
**Script relacionado:** [`scripts/d187_frida_force_ingame_state.py`](../scripts/d187_frida_force_ingame_state.py)

---

## O que foi descoberto

O cliente LithTech Jupiter EX tem **três máquinas de estado paralelas** que precisam estar sincronizadas para entrar em jogo 3D. A causa do travamento em tela de loading Scaleform não é no Flash — é a 2ª máquina (`ClientConnectionMgr`) não chegar a `eClientConnectionState_InWorld (0xB)`. Mapeei a RVA do setter nativo, do singleton, e de 4 funções-chave para injetar via Frida e saltar direto para Scene 12 (InGame 3D) sem depender do dispatcher Flash de 33% de confiabilidade.

### As 3 máquinas de estado paralelas

| Máquina | Singleton (ptr) | Campo de estado | Target value | Função de leitura | Setter conhecido |
|---|---|---|---|---|---|
| `CSceneMgr` (UI Scaleform) | `[0x10527960]` | ponteiro vtable da cena ativa | `CInGameScene` (Scene 12) | `GetCurrentScene` | `CSceneMgr::ChangeScene(int)` @ `0x1004B8A0` |
| `ClientConnectionMgr` (rede) | `[0x10516990]` | `[this+0x4C]` current, `[this+0x50]` pending | `0xB` (`eClientConnectionState_InWorld`) | `GetState` @ `0x10023AC0` | **`0x1002364E: mov [ecx+0x50], 0xB`** |
| `CGameClientShell` (mundo) | `[0x10548860]` | `byte [this+0x798]` m_bInWorld | `1` | leitura direta | `CGameClientShell::OnEnterWorld` @ `0x10236B18` (`mov [esi+0x798], 1`) |

### Portão único de entrada no 3D: `CInGameLoadingHandler::Update` (`0x1016D520`)

Única função em toda a DLL que chama `ChangeScene(0xC)` para sair do loading. Exige 6 condições simultâneas (confirmadas por disasm):

1. `[0x10548860] + 0x798 == 1` (m_bInWorld)
2. async-load queue == 0 (`[esp]` após call `+0x58` via vtable `0x10516c88`)
3. `ClientConnectionMgr::GetState() == 0xB` (via chamada em `0x1016D567`)
4. `CInGameHandler + 0x84 != NULL` (HUD::CUserInfo instance)
5. `HUD::CUserInfo::GetMyInfo() @ 0x1018E180 != NULL`
6. `[0x10533B94] + 0x3C != 0` (m_ePlayerState) **E** `[[0x10533B94]+0x24]+0x20 != NULL` (m_pCharFX)

## Evidência

### Setter do estado `0xB` (InWorld) — `0x10023390`

Função `HandleClientConnect_*` que processa subpacote `MID_CLIENTCONNECTION (0xEE)` substate `8` e escreve o estado target:

```
0x1002364a: mov      ecx, dword ptr [esp + 0xc]      ; ecx = ClientConnectionMgr*
0x1002364e: mov      dword ptr [ecx + 0x50], 0xb     ; pending state = InWorld
0x10023655: mov      edx, dword ptr [esi]            ; invoca callback
0x10023657: mov      eax, dword ptr [edx + 8]
0x1002365c: call     eax
```

Único caller dessa função: `0x10023B72` (dentro de `GetState @ 0x10023AC0`), que faz state-promotion automática quando pending difere de current.

### Prova de que `[0x10516990]` é o singleton `ClientConnectionMgr`

Em `CInGameLoadingHandler::Update` (`0x1016D520`):
```
0x1016d561: mov      ecx, dword ptr [0x10516990]
0x1016d567: call     0x10023ac0                      ; GetState(this)
0x1016d56c: cmp      eax, 0xb                        ; == InWorld?
0x1016d56f: jne      0x1016d636                      ; senão, retorna
```

### Prova de que `[0x10548860]+0x798` é m_bInWorld

```
0x1016d521: mov      eax, dword ptr [0x10548860]     ; CGameClientShell singleton
0x1016d526: cmp      byte ptr [eax + 0x798], 1       ; m_bInWorld == 1?
0x1016d52d: jne      0x1016d636                      ; senão, retorna
```
E em `CGameClientShell::OnEnterWorld @ 0x10236B18`:
```
0x10236b18: mov      byte ptr [esi + 0x798], 1       ; seta m_bInWorld = 1
0x10236b1f: call     0x1001b850                      ; (callback cascade)
```

### Melhores apostas (ordem recomendada)

| # | Alvo | RVA | Assinatura | Por que apostar nela |
|---|---|---|---|---|
| **1** | `CGameClientShell::OnEnterWorld` | `0x10236B18` | `void __thiscall OnEnterWorld(this)` | **Caminho canônico da engine.** Seta m_bInWorld, chama cascata de callbacks `[0x10516c88]+vtable` que inicializam mgrs. Não exige fabricar pacotes nem UserInfo. |
| **2** | Write direto `[0x10516990]+0x50 = 0xB` + `CSceneMgr::ChangeScene(12)` | `0x1004B8A0` | `void __thiscall ChangeScene(this, int)` | Força os 3 estados simultaneamente pelo menor caminho. `force_inworld()` no script. Pode exigir setar manualmente `m_ePlayerState` e `m_pCharFX` dependendo do estado do server. |
| **3** | `CInGameLoadingHandler::Update` hook + patch de retorno | `0x1016D520` | `bool __thiscall Update(this)` | Interceptor que retorna 1 condicionalmente ou chama `ChangeScene(0xC)` quando `m_bInWorld==1`, ignorando gates 4–6 (CharFX e UserInfo). |

## Limitações

- **m_pCharFX==NULL ainda pode travar o render 3D** mesmo após forçar Scene 12. `CGameClientShell::Render @ 0x10234F60` tem gates independentes que podem retornar sem renderizar. Se houver tela preta pós-força, chamar também `OnEnterWorld` (opção #1) para disparar as cascatas de inicialização de MoveMgr/CharFX.
- **`CDispatch_NLaunch_NLock_SN_LockEnd` não existe no fluxo InGame** — a transição 3D é 100% via `MID_CLIENTCONNECTION` UDP, não via Hermit TCP.
- `GetState()` retorna o estado "promovido" (compara `[+0x4c]` com `[+0x50]`); se escrevermos só pending (`+0x50`), a próxima chamada a `GetState()` dispara promotion automática e atualiza current — confirmado pelo disasm em `0x10023AC0..0x10023B77`.
- RVAs foram validadas estaticamente mas não executadas ainda — a validação final exige rodar o script attach com `TheRaw.exe` em running state.

## Próximos passos

1. **Smoke test estático:** rodar `python scripts/d187_frida_force_ingame_state.py --probe-only` com o jogo em CLoginScene; validar que singletons são lidos sem crash e todos os campos retornam valores sensatos.
2. **Teste em WaitRoom (Scene 3):** attach após criar sala, rodar `f` (force_inworld). Expectativa: pula para render 3D mesmo sem clicar F5.
3. **Teste em Loading (Scene 8):** após `SN_HostConnect`, attach e rodar `o` (OnEnterWorld). Expectativa: fecha o loading e entra no 3D.
4. **Se tela preta persistir pós-força:** usar `--trace` para logar qual dos 6 gates do `CInGameLoadingHandler::Update` falha; cross-referenciar com pacotes UDP que o `TheRawServer.exe` está enviando (ver `notes/d187-black-screen-loading-scene-and-render3d-analysis.md`).
5. **Melhorias futuras no script:**
   - Expor função para popular `HUD::CUserInfo` com entry fake (fallback para quando `SN_BaseUserList` chega antes de `CInGameHandler+0x84`).
   - Hook em `CPlayerMgr::HandleMsgPlayerStateChange @ 0x1021D8F0` para forçar `m_ePlayerState=1` se o `MID_PLAYER_STATE_CHANGE` não chegar.
