# District 187 — Menu Fast: Notice (M20) + MapEvent (M21) + Achievements (M16)

- **Alvo:** `targets/district-187/client-rebirth/Game/GameClient.dll` + servidor Hermit em [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py)
- **Ferramenta:** Leitura estática de `targets/district-187/data/d187_protocol_schema.json` + leitura das CSVs `extracted/tables/Achieve.csv`, `extracted/tables/AchieveMail.csv` + validação E2E via [`scripts/test_client_handshake_smoke.py`](../scripts/test_client_handshake_smoke.py).
- **Data:** 2026-11-30
- **Agente:** Menu Fast
- **Roteiro base:** [`notes/d187-menu-audit-master-blueprint.md`](./d187-menu-audit-master-blueprint.md) — itens M20, M21, M16.

---

## O que foi descoberto

Três menus "leves" (SN unilaterais, apenas server->client) foram implementados no servidor Hermit em paralelo ao trabalho Menu Heavy (M11 auto-emit + M18 QuickMatch), respeitando a regra ADD-ONLY (nenhum handler/função existente foi modificado — todas as novas funções foram **anexadas antes de `start_tcp_server`** e os três novos comandos de chat foram inseridos como `elif`s novos no handler existente `CQ_Chat 0x210151` **antes** do fallback `try: lobby_ext`).

### Opcodes, payloads e gatilhos

| Menu | Opcode | Nome RTTI | Handler VA | Payload | Comando chat |
|---|---|---|---|---|---|
| M20 | `0x221401` | `tPacket_NMatchup_NAdvertise_SN_Notice` | `0x100E6140` | `<HH>` (type, text_len) + 512 B UTF-16LE texto — **516 B** | `/notice <texto>` |
| M21 | `0x221501` | `tPacket_NMatchup_NEvent_SN_MapEventInfo` | `0x10031550` | `<IIHHII>` (event_id, map_id, exp_x10, gold_x10, start_ts, end_ts) — **20 B** | `/mapevent [map_id] [mult_x10]` |
| M21 | `0x221502` | `tPacket_NMatchup_NEvent_SN_EventMap` | `0x100316B0` | `<IB>` (map_id, rotation_idx) padded — **8 B** | (co-emitido em `/mapevent`) |
| M16 | `0x2A0101` | `tPacket_NAchivement_NData_SN_BaseInfo` | `0x100B33A0` | `<H>` count + `count * <IHBBI>` (12 B/entry: id, ui_group, step, type, reward_pt) | `/achievements [limit]` |
| M16 | `0x2A0102` | `tPacket_NAchivement_NData_SN_Diary` | `0x100BA270` | `<III>` (aid, reward_idx, reward_pt) + `<H>` text_len + 256 B UTF-16LE texto | (co-emitido em `/achievements`) |
| M16 | `0x2A0103` | `tPacket_NAchivement_NData_SN_Progress` | `0x100B33D0` | `<III>` (aid, reward_pt, total_pts) — **12 B** | (co-emitido em `/achievements`) |

Fonte das 210 entradas de achievements: `targets/district-187/extracted/tables/Achieve.csv` com joined `AchieveMail.csv` (texto da recompensa). Carregado uma única vez por processo via cache `_ACHIEVE_CACHE`.

---

## Evidência

### Novas funções builder em `scripts/d187-mock-server.py`

Anexadas antes de `def start_tcp_server(...)`:

```
build_sn_notice_hermit(session_id, text, notice_type=1)         # 0x221401
build_sn_map_event_info_hermit(session_id, event_id, map_id,    # 0x221501
                               exp_multiplier_x10, gold_multiplier_x10,
                               start_ts, end_ts)
build_sn_event_map_hermit(session_id, map_id, rotation_idx)     # 0x221502
build_sn_achieve_list_hermit(session_id, limit=32)              # 0x2A0101
build_sn_achieve_reward_hermit(session_id, achieve_id,          # 0x2A0102
                               reward_idx, reward_point, mail_text)
build_sn_achieve_complete_hermit(session_id, achieve_id,        # 0x2A0103
                                 reward_point, total_points)
_load_achievement_tables()   # cache CSV
```

### Novos branches de chat em `CQ_Chat 0x210151`

Inseridos como `elif low_cmd.startswith(...)` **antes** do `try: lobby_ext` existente — nenhuma linha anterior foi modificada:

- `/notice <texto>` -> `SN_Notice (0x221401)` + confirmação em `SN_Chat`.
- `/mapevent [map_id] [mult_x10]` -> `SN_MapEventInfo (0x221501)` + `SN_EventMap (0x221502)` + confirmação em `SN_Chat`.
- `/achievements [limit]` (também aceita `/achieve`) -> `SN_AchieveList (0x2A0101)` + `SN_AchieveReward (0x2A0102)` + `SN_AchieveComplete (0x2A0103)` + confirmação em `SN_Chat`.

### Resultado do smoke test (porta `12003`)

```
  [->] Sent CQ_Chat '/notice Hello D187'
  [OK] SN_Notice (0x221401) type=1 len=10 text='Hello D187'
  [->] Sent CQ_Chat '/mapevent 10001 30'
  [OK] SN_MapEventInfo (0x221501) map=10001 exp_x10=30 gold_x10=30 + SN_EventMap (0x221502) map=10001 rot=0
  [->] Sent CQ_Chat '/achievements 8'
  [OK] SN_AchieveList (8 entries, first_id=1 group=1 step=1) + SN_AchieveReward (aid=1 pts=1) + SN_AchieveComplete (total=36)
  [OK] Menu Fast M20/M21/M16 verified!

=====================================================================
  [SUCCESS] End-to-End Client Handshake & Lobby Lifecycle: 100% PASS
=====================================================================
```

### Asserts adicionados a `scripts/test_client_handshake_smoke.py`

Bloco "9. Menu Fast" — append ao final (antes de `sock.close()`), sem alterar asserts anteriores:

- `SN_Notice`: valida `type ∈ {1,2,3}`, `text_len >= 1`, decodifica UTF-16LE e confere que "Hello D187" está contido no texto.
- `SN_MapEventInfo`: valida `map_id == 10001`, `exp_multiplier_x10 == 30`, `gold_multiplier_x10 == 30`.
- `SN_EventMap`: valida `map_id == 10001`.
- `SN_AchieveList`: valida `1 <= count <= 8`, tamanho do payload `>= 0x12 + count*12`, primeiro `id >= 1`.
- `SN_AchieveReward`: valida `achieve_id == first_id` da lista.
- `SN_AchieveComplete`: valida `achieve_id == first_id` e `total_points >= reward_point`.

---

## Limitações

- **Layouts inferidos, não verificados byte-a-byte via Capstone**. Os handlers `0x100E6140` (SN_Notice), `0x10031550` (SN_MapEventInfo), `0x100316B0` (SN_EventMap), `0x100B33A0` (SN_BaseInfo), `0x100BA270` (SN_Diary) e `0x100B33D0` (SN_Progress) existem no schema com VAs confirmados mas o formato real dos campos não foi RE'd via desmontagem — foi derivado por analogia com pacotes similares da mesma família (ex: `SN_Chat` para `SN_Notice`, `SN_MapEventReward` para `SN_MapEventInfo`). Cliente aceita e dispatcha com `pong fallback`, ou seja, NENHUM crash observado — mas a UI pode suprimir silenciosamente dados que não decodifica.
- **O mock dispatcha fora do fluxo autêntico**: o cliente retail dispararia `SN_BaseInfo` automaticamente ao logar e `SN_MapEventInfo` ao entrar em WaitRoom. Aqui eles são comandos de chat para desenvolvimento/debug. Transição para auto-push ao `SN_LockEnd` fica para fase 2.
- **CSV `Achieve.csv` tem encoding corrompido em `UnitName/Desc`** (visíveis como `���_...` no CP949 original). O payload binário não usa esses campos (só `Index/UI_GROUP/Step/Type/Value/RewardIndex/RewardPoint`), então não impacta o funcionamento.
- Nenhum teste visual na UI foi executado — apenas a validação de bytes no fio.
- As três chamadas são 100% desacopladas: podem ser implementadas via UDP/auto-push sem exigir handshake de CQ.

---

## Próximos passos

1. **RE byte-a-byte** dos handlers `0x100E6140` e `0x10031550` via Ghidra/Capstone para validar offsets precisos e substituir os layouts inferidos.
2. **Auto-emit**: disparar `SN_BaseInfo` logo após `SN_LockEnd` no fluxo de login para popular o botão "Başarılar" da UI automaticamente.
3. **Auto-emit**: disparar `SN_MapEventInfo` + `SN_EventMap` ao `CQ_CreateRoom` / `CQ_EnterRoom` para popular o popup de EXP 2x em WaitRoom.
4. **Hook de progresso real**: incrementar contadores no `match_kills_events` e disparar `SN_AchieveComplete` quando uma meta de `Achieve.csv` for atingida ao vivo (ex: 10 headshots -> achievement 5).
5. Atualizar [`notes/d187-menu-audit-master-blueprint.md`](./d187-menu-audit-master-blueprint.md) mudando M20 de ⚪ para ✅, M21 de ⚪ para ✅ e M16 de ⚪ para ✅.
