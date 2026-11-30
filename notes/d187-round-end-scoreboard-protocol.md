# D187 — Round-End Scoreboard Protocol (`SN_UserScore`, `SN_GameFinalResult`, `SN_MapEventReward`, `SN_EndRoundPlayTime`)

**Alvo:** `targets/district-187/client-rebirth/GameClient.dll` (SHA256 `803351b5...e608fd`)
**Ferramenta:** REA MCP + capstone local (disassembly x86)
**Scripts:** [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py), [`scripts/test_client_handshake_smoke.py`](../scripts/test_client_handshake_smoke.py)
**Data:** 2026-11-30 (Agent A)

## O que foi descoberto

Existem **4 pacotes** no final de round/match da família `NMatchup/NResult`. Os layouts reais foram extraídos por disassembly dos handlers listados no `d187_protocol_schema.json`. Duas descobertas-chave:

1. **`SN_UserScore (0x222214)`** é um pacote de **count + lista de 5 bytes por entrada** — NÃO uma struct única de 56 bytes como o builder anterior (`build_user_score_hermit`) implementava. O builder antigo escrevia uint32s que o cliente interpretava como count=1 (byte baixo do user_id) + lixo.
2. **`SN_GameFinalResult (0x222221)`** é um gatilho **sem payload** — o handler só seta `[CMissionMgr+0x68] = 1` e chama `CResultScene::Begin()`. **Nenhum byte do pacote é lido.** A tela de resultado é populada pelos pacotes `SN_UserScore` acumulados durante a partida (cada usuário tem seu `[player+0x60/0x62/0x64]` = `kills/deaths/score` já em memória no `HUD::CUserInfo`).
3. **`SN_EndRoundPlayTime (0x222153)`** NÃO tem handler registrado nesta build (`register_va = null` no schema). O RTTI das classes `CDispatch_NMatchup_NResult_SN_RoundEnd` (`0x104fc150`) e `CDispatch_NMatchup_NResult_SN_GameEnd` (`0x104fc188`) existe mas NÃO está wired no dispatch table — restos de build anteriores. Payload vazio é seguro.
4. **`SN_MapEventReward (0x222241)`** emite recompensa pontual (bomb plant/defuse, captura): 9 bytes (`<IIB`).

## Layouts exatos

### `SN_UserScore (0x222214)` — Handler `0x100CABA0`

```
payload[0]:      uint8  count
payload[1..]:    `count` entries, stride = 5 bytes each:
  +0  uint16 user_id        -> lookup via 0x1018DC90 (CRoomUserList::FindByID)
  +2  uint8  kills          -> word ptr [player + 0x60]
  +3  uint8  deaths         -> word ptr [player + 0x62]
  +4  uint8  score/assists  -> word ptr [player + 0x64]
```

Disassembly:
```asm
0x100caba0  push   ebp
0x100caba1  mov    ebp, [esp + 8]                     ; packet buffer
0x100cabbf  cmp    byte ptr [ebp + 0x10], bl          ; if count == 0 -> skip
0x100cabc6  lea    esi, [ebp + 0x13]                  ; esi = entry[0] + 2
0x100cabd4  movzx  edi, word ptr [esi - 2]            ; user_id (uint16)
0x100cabd8  push   edi
0x100cabdb  call   0x1018dc90                         ; FindUserByID
0x100cabe4  movzx  ecx, byte ptr [esi]                ; kills
0x100cabe7  mov    word ptr [eax + 0x60], cx
0x100cabeb  movzx  edx, byte ptr [esi + 1]            ; deaths
0x100cabef  mov    word ptr [eax + 0x62], dx
0x100cabf3  movzx  ecx, byte ptr [esi + 2]            ; score
0x100cabf9  mov    word ptr [eax + 0x64], cx
0x100cac1a  add    esi, 5                             ; stride = 5
```

### `SN_GameFinalResult (0x222221)` — Handler `0x100314B0`

```
payload:  (IGNORADO — zero bytes lidos)
```

Disassembly:
```asm
0x100314b0  call   0x10030ba0                         ; CMissionMgr::GetSingleton
0x100314b5  mov    byte ptr [eax + 0x68], 1           ; m_bGameEnded = true
0x100314b9  mov    ecx, dword ptr [0x10522218]
0x100314bf  mov    ecx, dword ptr [ecx + 4]
0x100314c2  add    ecx, 0x29c
0x100314c8  jmp    0x10158a60                         ; CResultScene::Begin
```

**Payload mantido no builder por forward-compat** (hooks Flash em outras builds podem querer campos como `winner_team`, `xp_gained`, `total_rounds`), mas o cliente retail **NÃO LÊ** nada.

### `SN_MapEventReward (0x222241)` — Handler `0x100320E0`

```
payload[+0x00..+0x03]:  uint32  event_id        (ecx = [eax+0x10])
payload[+0x04..+0x07]:  uint32  reward_amount   (edi = [eax+0x14])
payload[+0x08]:         uint8   is_bonus        (sete al = ([eax+0x18] == 1))
```

Chama `CMapEvent::OnReward @ 0x100D2370(event_id, reward, is_bonus)` — exibe popup de bônus (bomb plant +300g, defuse +500g, capture +XP, etc.).

### `SN_EndRoundPlayTime (0x222153)` — Sem handler

```
payload: vazio (dispatch table não wired; cliente responde com pong fallback 0x20083)
```

Mesmo assim o emitimos no servidor como marcador semântico de round-tick (sinaliza para scripts de análise que o round terminou).

## Fluxo end-to-end emitido pelo servidor Hermit

O comando de chat `/scoreboard` (processado pelo handler `CQ_Chat 0x210151` em [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py)) dispara:

```
1. SN_UserScore (0x222214)        — N entries (player + bots) com KDA real
2. SN_MapEventReward (0x222241)   — reward bonus = match_kills * 100
3. SN_EndRoundPlayTime (0x222153) — round tick marker (no-op)
4. SN_GameFinalResult (0x222221)  — triggers CResultScene (empty payload)
```

## Evidência (smoke test 100% PASS)

```
  [->] Sent CQ_Chat (0x210151) with '/scoreboard'
  [<-] Received SN_UserScore (0x222214)
  [<-] Received SN_MapEventReward (0x222241)
  [<-] Received SN_EndRoundPlayTime (0x222153)
  [<-] Received SN_GameFinalResult (0x222221)
  [OK] SN_UserScore slot 0 -> uid=1 K=0 D=0 S=0 (count=4)
  [OK] SN_MapEventReward -> event_id=1 reward=0 is_bonus=1
  [OK] Round-End Scoreboard sequence (SN_UserScore + SN_MapEventReward + SN_EndRoundPlayTime + SN_GameFinalResult) verified!
=====================================================================
  [SUCCESS] End-to-End Client Handshake & Lobby Lifecycle: 100% PASS
=====================================================================
```

## Limitações

- **`SN_UserScore` tem capacidade limitada**: `kills`, `deaths`, `score` são `uint8` (0..255). Para matches extremos (>255 kills), truncaríamos. Isto é limitação do próprio protocolo — a struct in-game `[player+0x60]` recebe `word` mas o pacote só envia byte.
- **`SN_GameFinalResult` não pode mostrar "winner_team"** em ambientes onde o `HUD::CUserInfo` não foi populado via `SN_UserScore` prévios — o servidor DEVE enviar `SN_UserScore` ANTES de `SN_GameFinalResult` para que a tela de resultados tenha dados. O fluxo do `/scoreboard` respeita essa ordem.
- **`SN_MapEventReward` não aceita múltiplos jogadores** — handler aplica a recompensa ao player singleton obtido via `0x1001D120`. Para rewards por time, seria necessária outra classe (não presente nesta build).
- **MVP não existe como opcode dedicado** — o cliente provavelmente deriva MVP da ordenação dos entries de `SN_UserScore` (maior score = MVP). Sem RE dinâmica da `CResultScene` para confirmar.

## Próximos passos

- Instrumentar o `CResultScene::Begin @ 0x10158A60` via disassembly para confirmar como a UI decide MVP e ordena o scoreboard.
- Adicionar opcode `0x222251 (SN_PCRoomMileage)` ao fluxo de fim de round (bonus XP por PC Room / internet café) — handler @ `0x10033410` já mapeado (lê `[+0x10]` como `uint32 bonus` + wstring em `[+0x14..]`).
- Integrar o emit automático de `/scoreboard` ao `ipc_kill_events_thread` quando `evt["round_end"] == True` (atualmente só emite `SN_GameFinalResult`, falta a lista `SN_UserScore`).
