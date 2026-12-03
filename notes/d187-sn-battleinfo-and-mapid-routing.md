# D187 — SN_BattleInfo (0x222114) Payload Layout & CreateRoom map_id Routing

**Data:** 2026-12-02
**Alvo:** `targets/district-187/client-rebirth/GameClient.dll` (x86 PE, ImageBase `0x10000000`)
**Scripts afetados:** `scripts/d187-mock-server.py`
**Run de validação:** `targets/district-187/autotest-runs/20261202-185838-e2e/`

## 1. Parte A — Layout de `SN_BattleInfo (0x222114)`

### Localização do handler

- **Handler VA:** `0x100ca860`  (RVA `0xca860`, file offset `0xc9c60`)
- **Register VA:** `0x1017afd4` (dispatcher table em `CLoadingScene`)
- **Dispatch class:** `CDispatch_NMatchup_NPlay_SN_BattleInfo`
- **vtable:** `0x104a3400`

### Desmontagem comentada (file offset `0xc9c60`, VA `0x100ca860`)

```asm
100ca860  push ecx
100ca861  mov  eax, [0x10522218]          ; global NMatchup state manager
100ca866  mov  ecx, [eax+4]                ; state obj
100ca869  add  ecx, 0x1A8                  ; sub-state offset
100ca86f  push ebx, ebp, esi, edi
100ca873  jz   +0xE2                       ; skip if state null
100ca879  call <packet_reader_init>        ; sets up the reader cursor over the Hermit body
100ca87e  mov  ecx, [eax+0x84]             ; reader->ptr
100ca884  mov  [esp+0x10], ecx
100ca888  test ecx, ecx
100ca88a  jz   +0xCB                       ; abort
100ca890  mov  ebx, [esp+0x18]             ; ebx = packet body base
100ca894  xor  ebp, ebp                    ; i = 0
100ca896  cmp  byte [ebx+0x11], 0          ; player_entry_count
100ca89a  jbe  +0x67                       ; skip 1st loop if count == 0
100ca89c  lea  edi, [ebx+0x4F]             ; entries start at +0x4F
                                           ; per-entry fields:
                                           ;   [edi-6]  u16  UserID  (sent to callback as arg)
                                           ;   [edi+0]  u16  team
                                           ;   [edi+2]  u16  slot
                                           ;   [edi+4]  u16  state
                                           ; stride: edi += 0x14 cada iteração (ver loop-end)
```

Depois da 1ª iteração há um **2º loop** controlado por `byte [ebx+0x10]` (`stat_entry_count`) que lê 5× `uint32` começando em `+0x21` (`+0x21, +0x25, +0x29, +0x2D, +0x31`) — são campos de score/kills/deaths por time.

No **fim** da função, há uma ramificação que:

```asm
call GetMan(0xB)                ; aloca/obtém gerenciador de scene state
...
mov byte [eax+0x40], 1          ; <-- flag "battle ready"; é o que a CLoadingScene polla
```

### Layout inferido do payload (exclui o header Hermit de 16B)

| Offset | Tam | Campo                    | Observação                                                             |
|-------:|----:|--------------------------|------------------------------------------------------------------------|
| +0x00  | 2   | `ErrorCode` / `ServerMsgResult` | `0 == OK`                                                       |
| +0x02  | 14  | reserved / padding       | zeros (não lidos pela função)                                          |
| +0x10  | 1   | `stat_entry_count`       | nº de entradas no 2º loop                                              |
| +0x11  | 1   | `player_entry_count`     | nº de entradas no 1º loop                                              |
| +0x12  | ~61 | team/time header         | mistura de u8/u16/u32 (usado por `tPacket_NMatchup_NPlay_SN_BattleInfo`) |
| +0x4F  | N*0x14 | player entries         | somente lidos se `player_entry_count > 0`                              |

### Patch aplicado no mock server

Envia `SN_BattleInfo` com **count=0 em ambos os loops** (zeros em todos os campos exceto ErrorCode=0), gatilhando a queda para a ramificação final que seta `[eax+0x40] = 1`:

```python
_battleinfo_payload = struct.pack("<H", 0) + b"\x00" * 14 + struct.pack("<BB", 0, 0) + b"\x00" * 64
self.send_pkt(build_hermit_packet(0x222114, self.session_id, _battleinfo_payload, self.key_byte), pause=0.05)
```

### Resultado da validação

Run `20261202-185838-e2e` com `--map Arrival --ingame-seconds 50`:

- **Pacote confirmado emitido:** `[+] send_pkt SN_BattleInfo 0x222114 (82B, counts=0/0, seq=46)` presente em `traffic/mock_server_live.log`.
- **16 screenshots in-game: hash único `b3b5ec06`** — idêntico ao baseline `20261202-162854-e2e` (23 shots, 1 unique).
- **Checks que seguem falhando (iguais ao baseline):**
  - `client_udp_updates_streaming: false`
  - `client_camera_eye_socket_ok: false`
  - `respawn_triggered: false`
- **Conclusão:** SN_BattleInfo sozinho **não** destrava o loading. O travamento residual é na pipeline UDP autoritativa do `TheRawServer.exe` (cliente não está recebendo updates de mundo / posição de câmera via UDP 27888), não na TCP Hermit. O flag `[eax+0x40]=1` pode estar sendo setado, mas há um 2º gate aguardando o 1º pacote UDP do servidor dedicado.

### Hipóteses para próxima iteração

1. **Testar `player_entry_count=1`** — colocar o jogador local como entrada em `+0x4F` com `team=0, slot=0, state=1`. Pode ser necessário para a 1ª ramificação alocar uma estrutura que o loader aguarda.
2. **Enviar `SN_Spawn (0x230101)` logo após** — confirmar se o cliente só desbloqueia após ver seu próprio spawn via UDP ou se aceita via TCP fallback.
3. **Investigar `d187_dedicated_gateway.py`** — o gateway UDP Python pode estar sem permissão/porta e `TheRawServer.exe` não está respondendo. `net_client_data_populated=true` mas `client_udp_updates_streaming=false` sugere que o handshake UDP (SN_HostConnect) chegou mas os ticks subsequentes do servidor não.

---

## 2. Parte B — Routing de `map_id` em `CQ_CreateRoom (0x220201)`

### Diagnóstico

Patch de instrumentação verbose em `scripts/d187-mock-server.py` adicionou `[MAP_DEBUG]` em cada decisão:

```
[MAP_DEBUG] --force-map ACTIVE → ignoring client map_id=20032, keeping active_map=Arrival.World00p
```

### Tabela de mapeamento relevante

| map_id enviado pelo cliente | stem resolvido (MAP_ID_TO_STEM) | Observação |
|:---------------------------:|:-------------------------------:|-----------|
| **20032**                   | **DeadWood1**                   | **Valor default da dropdown UI** — client manda SEMPRE este quando não há seleção explícita |
| 10057                       | Arrival                         | ID canônico |
| 10000                       | twoway                          | ID canônico |
| 10005                       | thebank                         | ID canônico |
| 10055                       | DeadWood1                       | ID canônico (overlap com 20032) |

### Bug identificado

O cliente envia `map_id=20032` (DeadWood1) por default — não existem evidências de que a UI dropdown atualmente propague a seleção do jogador para o pacote. Com `--force-map` desligado (que é o caso de `launch_game.bat`), o mock servidor obedece essa seleção e carrega DeadWood1, não o mapa que o jogador viu na UI.

**Causa raiz candidata:** o patch `scripts/patch_gameclient_createroom.py` grava os campos VIP (`bots_enabled`, `tier`, etc.) em `[esi+0x66..+0x6A]`, mas **não** atualiza o campo `[esi+0x12]` (DetailInfo.map_id) a partir da seleção da UI. O serializer original em `0x10131F70` provavelmente lê esse campo de uma `struct` global (`0x1058A700` ou similar) que não está sendo sincronizada quando o usuário clica em outro item do dropdown.

### Ofset do map_id no payload do pacote

Patch adicionou scan em múltiplos offsets (+16, +17, +18, +20, +22, +24) para detectar se o cliente mudou o layout — não encontrou nenhum valor válido em offsets alternativos nos runs atuais. O offset canônico `+18` (u16 LE) está correto; o bug é na origem (UI → serializer).

### Patch aplicado

```python
# Scan de múltiplos offsets como fallback de resiliência
scan_cand = 0
scan_off = -1
for _off in (18, 16, 17, 20, 22, 24):
    if len(plain_packet) >= _off + 2:
        _v = struct.unpack_from("<H", plain_packet, _off)[0]
        if _v in MAP_ID_TO_STEM:
            scan_cand = _v
            scan_off = _off
            break

# Logging verbose em cada decisão
print(f"[MAP_DEBUG] client sent map_id={cand_id} ...")
```

### Próximo passo recomendado

Hookar via Frida o endereço `0x10131F70 + N` do write em `[esi+0x12]` e capturar o valor em tempo real durante o clique da dropdown — assim identificamos se o bug é (a) UI nunca escreve, (b) UI escreve na struct global mas serializer lê de outra origem, ou (c) struct global não está sendo invalidada entre cliques.

---

## 3. Parte C — Resolução cirúrgica (2026-12-03)

### O que foi descoberto

O disassembly completo do serializer em `0x10131F70` ([`scripts/disasm_createroom_serializer.py`](../scripts/disasm_createroom_serializer.py)) confirmou que **o próprio serializer NÃO escreve em `[esi+0x12]`**. Ele preenche:

- `[esi+0]` u8 (de `esp+0x10`)
- `[esi+2]` u16 (de `esp+0x14`)
- `[esi+4..0x1F]` string room_name (via `call 0x10009340`)
- `[esi+0x20]` u8 (de `esp+0x34`)
- `[esi+0x24..0x3F]` string password (via `call 0x10009340`)
- `[esi+0x40..0x64]` cluster de 18 fields u8/u16/dword
- `call 0x10070c20` (final serialização body → wire)

**Nenhuma instrução toca `[esi+0x12]`.** O slot só poderia ser preenchido por um caller a montante (UI dropdown → `[state+0x140+0x12]`) que não está sendo executado. A struct retém o valor default `20032`.

Também confirmado: `MAP_ID_TO_STEM` contém **duas** entradas para DeadWood1:

- `10055 → DeadWood1` (ID canônico de base)
- `20032 → DeadWood1` (ID de UI default — o que o cliente sempre envia)

### Fix aplicado

**Opt-in sentinel filter no mock server:**

- `scripts/d187-mock-server.py` ganha o arg `--sentinel-map-id <N>`. Quando o cliente envia `map_id == N` no `CQ_CreateRoom`, o servidor trata como "nenhuma seleção explícita" e preserva o `active_map` do launcher.
- `launch_game.bat` passa `--sentinel-map-id 20032` ao subir o mock server. Resultado: launcher = Arrival → sala criada em Arrival mesmo com o dropdown padrão do cliente.
- `CQ_ChangeMapInfo` dentro da sala continua funcional normalmente (rota separada, não sentinelada).

### Evidência

Smoke test com `--sentinel-map-id 20032 --map Arrival.World00p`:

```
[+] Sentinel map_id filter active: client-sent 20032 will be treated as 'unset'
[MAP_DEBUG] client sent sentinel map_id=20032 (UI dropdown not touched) → ignoring, keeping active_map=Arrival.World00p
[+] CQ_CreateRoom (0x220201) received! Creating Match Room 'Sala1' (map=Arrival.World00p [id=10057], ...)
[OK] SN_Info layout: cur=1/16 map_id=10057 kill_limit=100 time=1497000s content='Arrival' room='Sala1'
```

Antes do fix, o cliente enviava `20032` e o server honrava → `map_id=20032` (DeadWood1 incorreto apesar do `--map Arrival`).

### Limitações

- Não é o fix "verdadeiro" (patchear a UI `ActionScript` → state write). Mas é reversível, sem CRC break, e desacopla launcher da UI do cliente.
- Se o usuário quiser mesmo DeadWood1 via dropdown do CreateRoom, terá que usar `CQ_ChangeMapInfo` dentro da sala (ou passar `--map DeadWood1 --force-map` no launcher). Isso é aceitável por ora.
- `AssertionError: SN_HostConnect must precede SN_BaseRoomInfo` no smoke test é um bug pré-existente de ordem de pacotes de batalha, independente deste fix (confirmado com `git stash` em main).

### Comandos de uso

```bash
# Launcher padrao (ja usa sentinel):
./launch_game.bat

# Server standalone com sentinel ativo:
python scripts/d187-mock-server.py --sentinel-map-id 20032 --map Arrival.World00p

# Forcar a mapa especifica (sobrescreve tudo):
python scripts/d187-mock-server.py --map DeadWood1 --force-map
```

---

## Comandos

```bash
# Rodar autotest curto com patches ativos
python scripts/d187_autotest.py e2e --map Arrival --ingame-seconds 50

# Inspecionar log MAP_DEBUG + SN_BattleInfo
grep -E "MAP_DEBUG|SN_BattleInfo|222114" targets/district-187/traffic/mock_server_live.log
```

## Limitações

- Decompilação de `0x100ca860` via REA MCP retornou `not_found` (o parser trata a DLL como x64 com ImageBase `0x140000000` em vez de `0x10000000`). O layout foi inferido via leitura raw de bytes (file offset `0xc9c60`) + desmontagem manual em x86. **Stride dos player entries não foi totalmente confirmado** (presumido `0x14` com base no `lea edi, [ebx+0x4F]` e no padrão de leituras `[edi-6], [edi], [edi+2], [edi+4]`).
- O autotest usa `--force-map ACTIVE`, então a rota Part B (sem force-map) **não** foi exercitada no run de validação — a instrumentação `[MAP_DEBUG]` está pronta para capturar o payload cru assim que `launch_game.bat` (que roda sem force-map) for executado.
- Nenhum pacote UDP real (`TheRawServer.exe`) foi inspecionado — o diagnóstico de Part A é todo pelo lado TCP/Hermit.
