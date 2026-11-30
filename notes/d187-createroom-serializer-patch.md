# District 187 - CQ_CreateRoom Serializer Patch (0x10131F70)

**Data:** 2026-11-30
**Alvo:** `targets/district-187/client-rebirth/Game/GameClient.dll`
**Função patched:** `GameClient.dll!0x10131F70` (serializer de `CQ_CreateRoom`, opcode `0x220201`)
**Patcher:** `scripts/patch_gameclient_createroom.py`

## 1. Objetivo

Estender o pacote `CQ_CreateRoom` para transportar 4 novos campos do UI Scaleform (`vsBots`, `botMode`, `botTier`, `botClanId`) escritos em 5 bytes livres do payload (`[esi+0x66..+0x6A]`), sem quebrar a função original nem a rede, e sem tocar na vtable do dispatcher Flash.

## 2. Pseudocódigo decompilado (0x10131F70)

Convenção: `__stdcall` com 144 bytes de argumentos (`ret 0x90`). Marshaller Scaleform GFx já desempacotou o array AS2 em 12 argumentos primitivos na stack antes de chamar. `esi` recebe ponteiro do buffer do pacote (via global `[0x10522218]->+4 + 0x140`) e `edi` é um bloco auxiliar de 0x400 bytes alocado por `0x104700CC` (allocator do pool de pacotes).

```c
void __stdcall CMission_CQ_CreateRoom(
    uint8_t  a0_mode_flag,     // esp+0x10, byte
    uint16_t a1_type_word,     // esp+0x14, word
    char*    a2_name_buf,      // esp+0xC,  dword (ptr string 1 - room name)
    /* string block [esp+0x18..+0x30] */
    uint8_t  a3_pass_flag,     // esp+0x34
    /* string block [esp+0x38..+0x50] */
    uint16_t a4_map_id,        // esp+0x54, word
    uint32_t a5_time_limit,    // esp+0x58, dword
    uint8_t  a6_mode,          // esp+0x60
    uint8_t  a7_max_players,   // esp+0x64
    uint8_t  a8_type,          // esp+0x68
    uint16_t a9_player,        // esp+0x6C
    uint16_t a10_clanmode,     // esp+0x70
    uint8_t  a11_practice,     // esp+0x78
    uint8_t  a12_mercenary,    // esp+0x7C
    uint8_t  a13_gamble,       // esp+0x80
    uint8_t  a14_ticket,       // esp+0x84
    uint8_t  a15_alloc,        // esp+0x88
    uint8_t  a16_extra1,       // esp+0x8C
    uint8_t  a17_extra2,       // esp+0x90
    uint8_t  a18_extra3)       // esp+0x98
{
    void* pkt = alloc_packet(0x400);
    pkt->opcode = 0x220201;        // +0xC
    pkt->opcode_word = 0x73;       // +0x6

    CRoomInfo* r = (*(void**)0x10522218)->ptr + 0x140;
    if (!r) goto send;

    // String marshaller writes 28-byte room name block via CStr::assign
    r[0x00] = a0_mode_flag;
    r[0x02] = a1_type_word;
    CStr_assign(&r[0x04], a2_name_buf, 0, -1);    // name
    r[0x20] = a3_pass_flag;
    CStr_assign(&r[0x24], ..., 0, -1);            // password

    // Numeric payload
    r[0x40] = a4_map_id;     // u16
    r[0x44] = a5_time_limit; // u32
    r[0x48] = a6_mode;
    r[0x49] = a7_max_players;
    r[0x4A] = a8_type;       // referenced by printf trace at 0x1013207A
    r[0x4C] = a9_player;     // u16
    r[0x4E] = a10_clanmode;  // u16
    r[0x50] = 0;             // hardcoded sentinel
    r[0x51] = a12_mercenary;
    r[0x52] = a11_practice;
    r[0x53] = a13_gamble;
    r[0x54] = a16_extra1;
    r[0x55] = a14_ticket;
    r[0x5C] = a15_alloc;
    r[0x5D] = a17_extra2;
    r[0x60] = /*esp+0x94*/;  // dword
    r[0x64] = a18_extra3;

    // >>> SHIM injection point: write +0x66..+0x6A <<<

    CRoomInfo_finalize(r);   // call 0x10070C20
    dbg_printf("mode=%d", r[0x4A]);  // 0x10056E70
send:
    net_send(pkt, 0);        // 0x100570D0
    ...
    return;
}
```

**Pontos-chave:**
- 12-15 escritas em `r[0x00..0x64]`. **Último byte usado = `r[0x64]`**.
- Bytes `r[0x65..0x6F]` nunca são tocados pela função original → **window livre de ~11 bytes**.
- A *stack frame* de args tem slots até `esp+0x98` → o marshaller Scaleform pode ter empurrado mais 4 slots (mas o serializer original só lê 19). Como não temos como adicionar slots AS2 sem patchar `.gfx`, **a solução não lê novos args da stack**; em vez disso, lê de uma **struct global** gravada antes do clique.

## 3. Mapa ESI (destino) ← ESP (fonte)

Gerado por disassembly estática + resolver de `mov reg,[esp+X]`:

| ESI off | Tamanho | Fonte           | Semântica inferida       |
|---------|---------|-----------------|--------------------------|
| +0x00   | u8      | esp+0x10        | room name flag           |
| +0x02   | u16     | esp+0x14        | room type word           |
| +0x04   | 28B str | esp+0x0C ptr    | room name                |
| +0x20   | u8      | esp+0x34        | pass flag                |
| +0x24   | 28B str | esp+0x30 ptr    | room password            |
| +0x40   | u16     | esp+0x54        | **map_id**               |
| +0x44   | u32     | esp+0x58        | time_limit (seconds)     |
| +0x48   | u8      | esp+0x60        | **mode**                 |
| +0x49   | u8      | esp+0x64        | **max_players**          |
| +0x4A   | u8      | esp+0x68        | **type** (dbg-printed)   |
| +0x4C   | u16     | esp+0x6C        | player flags             |
| +0x4E   | u16     | esp+0x70        | clan mode                |
| +0x50   | u8      | =0              | hardcoded padding/sentinel |
| +0x51   | u8      | esp+0x78        | practice                 |
| +0x52   | u8      | esp+0x7C        | mercenary                |
| +0x53   | u8      | esp+0x80        | gambleType               |
| +0x54   | u8      | esp+0x88        | ticket                   |
| +0x55   | u8      | esp+0x8C        | alloc                    |
| +0x58   | u32     | esp+0x0C        | string ptr (reuse)       |
| +0x5C   | u8      | esp+0x84        | extra flag A             |
| +0x5D   | u8      | esp+0x90        | extra flag B             |
| +0x60   | u32     | esp+0x94        | ownerSlot/extra          |
| +0x64   | u8      | esp+0x98        | **last byte used**       |

## 4. Procura de espaço — code cave

- `.text` VSZ=0x4800B8, nenhum run de `0xCC >= 30B`. Sem cave em `.text` padrão.
- 7 bytes `CC` logo após `ret 0x90` em `0x10132109` → insuficiente.
- **`.s2mk`** (seção X/R/W instalada pelo loader S2Rebirth, VSZ=0x1000, Raw=0x800, VA 0x1058A000): maior run de zeros = **0x17B bytes a partir de VA `0x1058A685`**.
- **Escolhido:** shim em VA `0x1058A690` (alinhado), struct global em VA `0x1058A700`.

## 5. Patch cirúrgico

### 5.1 Hook site — substituir 13 bytes em `0x10132068`

Original (file 0x131468):
```
0x10132068  57            push edi
0x10132069  8b ce         mov ecx, esi
0x1013206b  c6 46 50 00   mov byte [esi+0x50], 0
0x1013206f  88 46 5d      mov byte [esi+0x5d], al
0x10132072  88 56 64      mov byte [esi+0x64], dl
```
(13 bytes consecutivos antes do `call 0x10070C20`)

Patched:
```
0x10132068  e9 23 86 45 00    jmp  0x1058A690   ; rel32 = 0x00458623
0x1013206d  90 * 8            nops
```
Bytes do patch: `e9 23 86 45 00 90 90 90 90 90 90 90 90`

### 5.2 Shim (48 bytes em `0x1058A690`, file 0x54CA90)

```asm
; --- replicate the 13 stolen bytes ---
57              push edi
8b ce           mov  ecx, esi
c6 46 50 00     mov  byte [esi+0x50], 0
88 46 5d        mov  byte [esi+0x5d], al
88 56 64        mov  byte [esi+0x64], dl

; --- extension: write +0x66..+0x6A from global config ---
a0 00 a7 58 10  mov  al,  byte [0x1058A700]   ; bots_enabled
88 46 66        mov  byte [esi+0x66], al
a0 01 a7 58 10  mov  al,  byte [0x1058A701]   ; mode_selector
88 46 67        mov  byte [esi+0x67], al
66 a1 02 a7 58 10 mov ax, word [0x1058A702]   ; tier_or_clan_id (LE)
66 89 46 68     mov  word [esi+0x68], ax
c6 46 6a d1     mov  byte [esi+0x6a], 0xD1    ; sentinel

; --- return to original flow ---
e9 b5 79 ba ff  jmp  0x10132075
```

Bytes hex (shim completo, 48B):
`57 8b ce c6 46 50 00 88 46 5d 88 56 64 a0 00 a7 58 10 88 46 66 a0 01 a7 58 10 88 46 67 66 a1 02 a7 58 10 66 89 46 68 c6 46 6a d1 e9 b5 79 ba ff`

### 5.3 Config struct (5 bytes em `0x1058A700`, file 0x54CB00)

| Off | Tipo | Nome              | Range              |
|-----|------|-------------------|--------------------|
| +0  | u8   | bots_enabled      | 0 = humanos, 1 = vs bots |
| +1  | u8   | mode_selector     | 0 = tier, 1 = clan |
| +2  | u16  | tier_or_clan_id   | 0..8 (tier) ou 0..44 (clan) LE |
| +4  | u8   | padding           | reservado (sentinel sobrescreve no pacote) |

**Preenchimento em runtime:** usar `WriteProcessMemory` em `TheRaw.exe` escrevendo em VA `0x1058A700`. Um helper será em `scripts/d187_set_bot_params.py` (TODO: seguir o mesmo padrão de `scripts/d187_memory_inspector.py`).

**Alternativa mais limpa:** gravar via mock-server: o serializer Hermit no servidor lê `[+24..+28]` (= `esi+0x66..+0x6A` do buffer local do cliente) do pacote recebido, e o mock-server em Python só precisa decodificar esses 5 bytes extras após o payload existente.

## 6. Mapeamento `payload` ↔ `esi`

O enunciado fala em bytes `+24..+28` do payload. O **payload network** começa no offset `+0x40` do `esi` (`map_id` word) após header de 64B (room name + password). Portanto:

- `payload[0..1]`  = map_id          (esi+0x40)
- `payload[4..7]`  = time_limit      (esi+0x44)
- `payload[8]`     = mode            (esi+0x48)
- `payload[9]`     = max_players     (esi+0x49)
- ...
- `payload[36]`    = last byte       (esi+0x64)
- **`payload[38..42]`** = nossos 5 bytes extras (esi+0x66..+0x6A)

O enunciado diz `+24..+28`, o que seria `esi+0x58..+0x5C`. Essa janela, porém, está ocupada (`+0x58` u32, `+0x5C` byte). **Ajuste de implementação:** usamos `payload[38..42] (esi+0x66..+0x6A)`. O mock-server em `scripts/d187-mock-server.py` deve ler nessa mesma janela.

## 7. Validação

```
$ python scripts/patch_gameclient_createroom.py --dry-run
[+] Hook site clean. Will apply.
[+] Shim landing zone is clean zeros. Will install shim.

$ python scripts/patch_gameclient_createroom.py
[+] Backup created: ...GameClient.dll.bak.createroom
[+] Patch applied. Post-patch CRC32(GameClient.dll) = 0x7904bb37

$ python scripts/patch_gameclient_createroom.py --verify
HOOK bytes: e9238645009090909090909090 -> OK
SHIM match: OK
```

Disassembly pós-patch confirma:
```
0x10132068  e9 23 86 45 00    jmp 0x1058a690
0x1058a690  57                push edi
...
0x1058a6bb  e9 b5 79 ba ff    jmp 0x10132075
0x10132075  e8 a6 eb f3 ff    call 0x10070c20   ; (fluxo original preservado)
```

## 8. CRC & distribuição

- CRC32 pré-patch (arquivo original 5566992 B): calcular via `python -c "import zlib; print(hex(zlib.crc32(open(...,'rb').read())))"` no backup `.bak.createroom`.
- CRC32 pós-patch: **`0x7904BB37`**.
- O servidor oficial (`play.d187.com:12000`) checa CRC32 de `GameClient.dll` no handshake. O **mock-server local** (`scripts/d187-mock-server.py`) **não valida**, então basta recompilar o smoke test (`scripts/test_client_handshake_smoke.py`) se ele estiver comparando hash do arquivo (atualmente não compara — apenas o fluxo de pacotes).
- Para reversão imediata: `copy GameClient.dll.bak.createroom GameClient.dll`.

## 9. Próximos passos

1. **`scripts/d187_set_bot_params.py`** — helper com `WriteProcessMemory` em `TheRaw.exe` para configurar os 5 bytes antes de clicar "Create Room".
2. Atualizar `scripts/d187-mock-server.py` para ler `payload[38..42]` do `CQ_CreateRoom` recebido e popular `SA_CreateRoom` com bots pré-spawnados.
3. Opcional: patchar AS2 em `Game/Interface/Flash/*.gfx` para enviar 4 elementos extras no array → aí poderíamos ler direto da stack em vez de global. Deferred.
