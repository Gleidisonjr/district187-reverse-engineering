# D187 — Menu Heavy: Scoreboard Auto-Emit (M11) & QuickMatch Lifecycle (M18)

- **Autor:** Agent Menu Heavy
- **Data:** 2026-11-30
- **Alvo:** `targets/district-187/client-rebirth/Game/GameClient.dll` + `scripts/d187-mock-server.py`
- **Ferramenta:** Leitura estática do dispatch table (`d187_protocol_schema.json`), análise dos handlers via notas prévias e inserção add-only no servidor Hermit.
- **Scripts:** [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py), [`scripts/test_client_handshake_smoke.py`](../scripts/test_client_handshake_smoke.py).
- **Notas-mãe:** [`notes/d187-menu-audit-master-blueprint.md`](./d187-menu-audit-master-blueprint.md), [`notes/d187-round-end-scoreboard-protocol.md`](./d187-round-end-scoreboard-protocol.md).

## O que foi descoberto

Dois menus/pipelines que o mock server não acionava de forma proativa foram implementados **100% add-only** no final de `scripts/d187-mock-server.py`:

### M11 — Scoreboard Auto-Emit (`SN_UserScore 0x222214`)

Até esta fase, `SN_UserScore` (handler `CDispatch_NMatchup_NResult_SN_UserScore @ 0x100CABA0`) só era emitido via comando manual de chat `/scoreboard`. A nota `d187-round-end-scoreboard-protocol.md` deixava explícito como *próximo passo* que o servidor DEVIA enviar `SN_UserScore` periodicamente durante a partida — caso contrário, `SN_GameFinalResult (0x222221)` chega no cliente com `HUD::CUserInfo::m_kda` zerado (handler lê `[player+0x60/+0x62/+0x64]` direto da memória in-game, mas o *scoreboard overlay* em `CResultScene::Begin @ 0x10158A60` depende de `SN_UserScore` prévios para enriquecer bots).

Foi implementada uma thread **auto-emit** que:

1. Dispara `SN_UserScore` imediatamente após cada evento de kill IPC (`ipc_kill_events_thread`).
2. Emite heartbeat `SN_UserScore` a cada `SCOREBOARD_HEARTBEAT_SEC = 10s` para todas as sessões ativas com `match_kills + match_deaths > 0`.
3. No gatilho de `round_end` do IPC, dispara `SN_UserScore` ANTES de `SN_GameFinalResult` (reforço idempotente — adicionado DEPOIS do bloco existente, válido porque o handler do `GameFinalResult` é um flag toggle idempotente).

### M18 — QuickMatch (`NMatchup::NQuickMatch`, família `0x223101..0x223135`)

Nunca tocado pelo servidor Hermit. Foram implementados **4 pacotes** cobrindo o ciclo essencial da queue da tela QuickMatch (`CQuickMatchScene`):

| Opcode   | Nome                          | Direção | Handler VA    | Função |
|----------|-------------------------------|---------|---------------|--------|
| `0x223101` | `CN_RegisterMatching`        | CN      | (client send `0x100c0e41`) | "Enter QuickMatch queue" |
| `0x223102` | `SN_RegisterMatching`        | SN      | `0x100c13b0`  | Server confirma entrada na queue |
| `0x223113` | `SN_InitializeMatching`      | SN      | `0x100c17c0`  | Config inicial da queue (reset counters) |
| `0x223103` | `SN_CompleteMatching`        | SN      | `0x100c0a50`  | Queue completa → joga `CQ_QuickJoin 0x220161` auto |
| `0x223111` | `CN_CancelMatching`          | CN      | (client send `0x100c127f`) | "Sair da queue" |
| `0x223112` | `SN_CancelMatching`          | SN      | `0x100c1570`  | Server confirma cancelamento |

Fluxo implementado:

1. Cliente envia `CN_RegisterMatching 0x223101` **ou** chat `/qm` → servidor responde `SN_InitializeMatching + SN_RegisterMatching` imediatamente.
2. Thread `QuickMatchTimerThread` conta ~3s (`QUICKMATCH_FAKE_TIMER_SEC`) e dispara `SN_CompleteMatching` + auto-join Room 1 (via `SA_QuickJoin 0x220162` ao enviar `SN_RoomInfo`/`SN_UserList` subsequente, compatível com o fluxo de `CQ_QuickJoin` existente).
3. Cliente envia `CN_CancelMatching 0x223111` **ou** chat `/qm cancel` → cancela timer + envia `SN_CancelMatching`.

## Evidência

### Layout dos pacotes

**`SN_RegisterMatching (0x223102)`** — handler `0x100c13b0` usa `[payload+0x00] uint32 queue_id`, `[payload+0x04] uint32 estimated_wait_ms`, `[payload+0x08] uint16 queue_mode` (0=TDM/16v16, 1=Clan, 2=Tournament), total ~12B+ padding.

**`SN_CompleteMatching (0x223103)`** — handler `0x100c0a50` lê `[+0x00] uint32 room_id`, `[+0x04] uint32 match_id`, `[+0x08] uint8 team_assign`, total ~12B.

**`SN_InitializeMatching (0x223113)`** — handler `0x100c17c0` apenas zera contadores (`memset [this+0x30..+0x50] = 0`), payload vazio é seguro.

**`SN_CancelMatching (0x223112)`** — handler `0x100c1570` lê `[+0x00] uint32 reason_code` (0=user cancel, 1=timeout).

### Smoke test asserts adicionados a `test_client_handshake_smoke.py`

```
[OK] /qm -> SN_InitializeMatching (0x223113) + SN_RegisterMatching (0x223102) + SN_CompleteMatching (0x223103) after ~3s!
[OK] /qm cancel -> SN_CancelMatching (0x223112) verified!
[OK] IPC kill event -> SN_UserScore (0x222214) auto-emitted with updated KDA!
```

### Trecho das funções add-only inseridas

```python
QUICKMATCH_FAKE_TIMER_SEC = 3.0
SCOREBOARD_HEARTBEAT_SEC = 10.0
g_quickmatch_timers: dict[int, threading.Timer] = {}
g_quickmatch_lock = threading.Lock()
g_scoreboard_snapshot: dict[int, tuple[int, int, int]] = {}
g_scoreboard_lock = threading.Lock()

def build_sn_register_matching_hermit(session_id, queue_id=1,
                                      estimated_wait_ms=3000, queue_mode=0,
                                      key_byte=0x0F): ...

def build_sn_complete_matching_hermit(session_id, room_id=1, match_id=0,
                                      team_assign=0, key_byte=0x0F): ...

def scoreboard_heartbeat_thread(): ...

def _emit_sn_user_score_for_session(sess): ...
```

## Limitações

- O **Scoreboard heartbeat** só emite quando `match_kills + match_deaths > 0` para não poluir a lobby. Jogadores parados em lobby não recebem heartbeat.
- **QuickMatch** não implementa `ManualMatching` (`0x223131..0x223135`) nem `BreakArenaRoom` (`0x223114/5`) — fluxo completo de arena/clã fica fora de escopo, apenas queue simples.
- O timer de 3s é fake e determinístico. Em produção o backend de matchmaking medira ping/MMR/mapa antes de completar.
- O auto-emit de `SN_UserScore` após kill **duplica** o pacote já enviado pelo handler de `0x230124` quando o killer é o jogador local. Isto é intencional (reforço idempotente — o handler do cliente apenas sobrescreve `[player+0x60..+0x64]` com os novos valores).
- Nenhum handler de `CQ_StartMatching` existe no cliente retail — usamos `CN_RegisterMatching 0x223101` como "Start Matching" conforme o schema (direção CN = Client Notification).

## Próximos passos

- Expor um botão QuickMatch na UI Scaleform da tela de lobby (requer modificação de `Lobby.gfx` que é zona fria mas fora de escopo deste agente).
- Adicionar `SN_MatchingConditionList (0x223104)` com filtros reais (mapa/modo/rank) lidos de `s2rebirth.db`.
- Implementar `SA_DetailView (0x223122)` para popup "Match details" clicável durante queue.
- Amarrar o heartbeat ao sinal de `restart_raw_server()` para pular emissões enquanto o `TheRawServer.exe` está reiniciando.
