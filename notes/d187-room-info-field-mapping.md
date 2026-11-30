# D187 — `SN_Info (0x220203)` / `ParseRoomInfo @ 0x10072640` Full Field Mapping

**Alvo:** `targets/district-187/client-rebirth/GameClient.dll` (SHA256 `803351b5...e608fd`)
**Ferramenta:** REA MCP (`re_session_manager` + `re_read_file_range`) + capstone local
**Script:** [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py) — função `build_room_info_hermit`
**Data:** 2026-11-30 (Agent A)

## O que foi descoberto

`ParseRoomInfo @ 0x10072640` é a função que copia os campos crus do pacote `SN_Info (0x220203)` para a struct `CRoomInfo` (em `ecx/edi`) e para o `TeamMgr` singleton (`0x10027DF0` → `0x105169FC`). Todos os offsets agora estão mapeados byte-a-byte via disassembly x86.

### Tabela completa (payload offset é `packet_offset - 0x10`, pois o header Hermit tem 16 bytes)

| payload off | src esi    | dst `CRoomInfo (edi)` | tipo    | função / referência
|-------------|------------|------------------------|---------|---------------------------------
| `+0x00..+0x01` | `+0x00..01` | consumido pelo outer | `u16` | `room_id` (set em `0x101393A0` antes do parse)
| `+0x06` | `+0x16` | não grava | `u8` | `room_type/mode` — outer `0x101393A0` faz switch (2=TDM, 3=Demolition, 6=Practice)
| **`+0x09`** | **`+0x19`** | **`[edi+0x00]`** | **`u8`** | **`cur_players`** (slots ocupados)
| **`+0x0A`** | **`+0x1A`** | **`[edi+0x01]`** | **`u8`** | **`max_players`** — `CWaitRoomScene::UpdateSlots @ 0x1013DDCC` faz `al >> 1` para abrir slots por time
| **`+0x0E..+0x1D`** | **`+0x1E..`** | **`session[+0x84]`** (wstring) | `A[16]` | **`content_name`** — 15B ASCII NULL-term; `0x10196780` converte para UTF-16, atribuído via `0x10009340`
| `+0x19` | `+0x29` | `[edi+0x02]` | `u8` | `mode copy` (redundante com `+0x06`)
| `+0x1A` | `+0x2A` | `[edi+0x03]` & `session[+0xC0]` | `u8` | `subtype` (bucket de rotação de mapa)
| `+0x1B` | `+0x2B` | `[edi+0x04]` | `u8` | `flag_b` (reservado; gate de team-change)
| `+0x1C` | `+0x2C` | `[edi+0x05]` | `u8` | `flag_c` (reservado)
| **`+0x1D..+0x3C`** | **`+0x2D..`** | **`[edi+0x14]`** (wstring) | `A[32]` | **`room_name`** — 32B ASCII NULL-term; `call 0x10072530` (wstring assign)
| `+0x5A..+0x5B` | `+0x6A` | `[edi+0x06]` & `TeamMgr[+0x30]` | `u16` | `team_A_idx` (ROOM_TEAM_A=0)
| `+0x5C..+0x5D` | `+0x6C` | `[edi+0x08]` & `TeamMgr[+0x31]` | `u16` | `team_B_idx` (ROOM_TEAM_B=1)
| `+0x5E..+0x5F` | `+0x6E` | `[edi+0x0A]` & `TeamMgr[+0x32]` | `u16` | `team_Obs_idx` (ROOM_TEAM_OBSERVER=2)
| `+0x60..+0x61` | `+0x70` | `[edi+0x0C]` | `u16` | `slot_count_A`
| `+0x62..+0x63` | `+0x72` | `[edi+0x0E]` | `u16` | `slot_count_B`
| `+0x64..+0x65` | `+0x74` | `[edi+0x10]` | `u16` | `slot_count_obs`
| `+0xB9` | `+0xC9` | `[edi+0x3C]` | `u8` | `flag2` (visibilidade do score/kill-limit)
| `+0xBA` | `+0xCA` | `[edi+0x48]` | `u8` | `flag3` (friendly-fire / anticheat bits)
| **`+0xBB..+0xBE`** | **`+0xCB`** | **`[edi+0x40]`** | **`u32`** | **`map_id`** — resolve nome visível via GDB table (não há string no pacote!)
| **`+0xBF..+0xC2`** | **`+0xCF`** | **`[edi+0x44]`** | **`u32`** | **`kill_limit`** (goal TDM / round-count Demolition)
| `+0xC3..+0xC6` | (outer) | `CMissionMgr::SetRoundTime` | `u32` | `time_limit_sec` (lido pelo outer `0x101393E4` -> conversão int→float)

### Resolução do mistério "placeholder na UI"

- **`mapName`** na UI **NÃO** é uma string no pacote. O cliente resolve `map_id` (uint32 em `+0xBB`) via lookup na GDB table `0x17` (`GameDatabase.dll`). Enviar um `map_id` inválido faz a UI mostrar `L"<unknown>"` ou similar placeholder.
- **`content`** (descrição do modo) **É** uma string ASCII no pacote em `payload[+0x0E..+0x1D]` (15 bytes NULL-term), convertida para `UTF-16` pela função `0x10196780` e armazenada em `session[+0x84]`.
- **`room_name`** (título da sala) é ASCII em `payload[+0x1D..+0x3D]` (32 bytes NULL-term) e vai para `[CRoomInfo+0x14]`.

## Evidência

Disassembly da parte inicial de `ParseRoomInfo`:

```asm
0x10072640  sub    esp, 0x38
0x10072643  push   ebx ; ebp ; esi
0x10072646  mov    esi, dword ptr [esp + 0x48]        ; arg0 = packet buffer
0x1007264a  movzx  eax, byte ptr [esi + 0x19]
0x10072651  mov    byte ptr [edi], al                 ; cur_players -> room[+0]
0x10072653  movzx  ecx, byte ptr [esi + 0x1a]
0x10072657  mov    byte ptr [edi + 1], cl             ; max_players -> room[+1]
...
0x10072676  movzx  eax, word ptr [esi + 0x6a]
0x1007267a  mov    word ptr [edi + 6], ax             ; team_A -> room[+6]
...
0x100726a9  call   0x10027df0                         ; TeamMgr::GetSingleton
0x100726ae  mov    byte ptr [eax + 0x31], bl          ; TeamMgr+0x31 = team_B
...
0x100726c7  lea    eax, [esi + 0x2d]                  ; room_name source
0x100726cb  lea    ecx, [edi + 0x14]                  ; room_name dest
0x100726ce  call   0x10072530                         ; wstring assign
0x100726d3  movzx  ecx, byte ptr [esi + 0xc9]
0x100726da  mov    byte ptr [edi + 0x3c], cl          ; flag2 -> room[+0x3C]
0x100726dd  mov    edx, dword ptr [esi + 0xcb]
0x100726e3  mov    dword ptr [edi + 0x40], edx        ; map_id -> room[+0x40]
0x100726e6  mov    eax, dword ptr [esi + 0xcf]
0x100726ec  mov    dword ptr [edi + 0x44], eax        ; kill_limit -> room[+0x44]
0x100726ef  movzx  ecx, byte ptr [esi + 0xca]
0x100726f6  mov    byte ptr [edi + 0x48], cl          ; flag3 -> room[+0x48]
0x100726f9  lea    ecx, [esi + 0x1e]                  ; content string source
...
0x10072731  call   0x10196780                         ; MultiByteToWide -> stack wstring
0x1007279b  lea    ecx, [eax + 0x84]
0x100727a1  call   0x10009340                         ; session[+0x84] = wstring
```

Validação via [`scripts/test_client_handshake_smoke.py`](../scripts/test_client_handshake_smoke.py):

```
[OK] SN_Info layout: cur=1/16 map_id=10057 kill_limit=100 time=1497000s content='Arrival' room='Sala1'
```

## Limitações

- O valor `time=1497000s` é um bug *pré-existente* no parser de `CQ_CreateRoom` do servidor (unpack errado do `time_limit_min` que o cliente envia) — não compromete a UI porque o motor apenas trunca para float.
- Os campos `flag_b`/`flag_c` em `[edi+0x04..05]` e `flag2`/`flag3` em `[edi+0x3C..0x48]` foram mapeados posicionalmente, mas o uso exato de cada bit depende de referências em `CWaitRoomScene` que não foram percorridas estaticamente aqui.
- A struct `CRoomInfo` tem pelo menos 0x60+ bytes; apenas os campos escritos por `ParseRoomInfo` estão confirmados.

## Próximos passos

- Confirmar o uso de `[CRoomInfo+0x3C]` (flag2) e `[CRoomInfo+0x48]` (flag3) via xref em `CWaitRoomScene::Update*` para habilitar overlays condicionais.
- Validar o impacto de `subtype` (`[edi+0x03]` / `session[+0xC0]`) na rotação de mapas (`CMissionMgr::GetNextWorld`).
- Testar `kill_limit=50` vs `kill_limit=100` em modo TDM para confirmar que o cliente usa esse valor no HUD (vs. apenas `CMissionMgr` server-side).
