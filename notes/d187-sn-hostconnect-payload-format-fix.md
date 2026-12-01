# SN_HostConnect (0x420303) — Análise forense do payload

**Data:** 2026-12-01
**Objetivo:** Validar o formato binário esperado pelo handler `0x10138EE0` em `GameClient.dll` e descartar (ou corrigir) a hipótese de que o payload atual em `scripts/d187-mock-server.py::build_host_connect_hermit` esteja incorreto.
**Alvo:** `targets/district-187/client-rebirth/GameClient.dll` (SHA-256 `803351b5...e608fd`)

## 1. Desmontagem do handler (via Metis MCP + Capstone)

O handler `CDispatch_NHosting_NGuest_SN_HostConnect` em `0x10138EE0` foi desmontado byte-a-byte. Trechos chave:

```
0x10138EE0: mov  eax, [0x10522218]           ; RoomMgr singleton
0x10138EE5: mov  ecx, [eax+4]                ; RoomMgr -> SubMgr
0x10138EEB: cmp  byte [ecx+0x194], 1         ; se flag == 1, early return (guarda contra reconexao)
0x10138EF5: jne  0x10138F0B                  ; flag != 1 (padrao 0) -> segue para o path real

; Path real:
0x10138F0B: mov  esi, [esp+0x48]             ; esi = &packet (raw inclui header Hermit de 16B)
0x10138F0F: lea  ecx, [esi+0x13]             ; &IP_string = packet +0x13 (= payload +3)
0x10138F29: lea  edi, [eax+1]                ; scan ASCII null-terminated
0x10138F30: .loop { mov dl,[eax]; inc eax; test dl,dl; jne .loop }
0x10138F37: sub  eax, edi                    ; strlen(IP)
0x10138F3F: call 0x100018F0                  ; CString::CString(ip_ptr, strlen)
0x10138F46: push 0x1049E724                  ; literal L":"
0x10138F4F: call 0x10009AA0                  ; CString::Append(":")
0x10138F54: movzx edx, word [esi+0x10]       ; port = packet +0x10 (= payload +0), uint16 LE
0x10138F5E: call 0x10196160                  ; itoa(port, buf, 10)
0x10138F6F: call 0x100099B0                  ; CString::Append(port_str)
0x10139057: call 0x100242D0                  ; CMissionMgr::StartGameAsClient(this, &cstring, 0, 0)
0x1013905C: test al, al
0x1013905E: jne  .success                    ; al=1 -> OK; al=0 -> push CFlashMenu error "Connect Error"
```

Strings chave citadas (todas lidas via file-offset):

| VA | Valor (UTF-16LE, decodificado) |
|---|---|
| `0x1049E724` | `":"` |
| `0x1049E6A0` | `[CFlashMenu::OnRecvSNHostConnect] missing...` |
| `0x1049E708` | `Connect Error` |
| `0x104858C0` | `eConnectAddress = eConnectAddress_Failed` |
| `0x10485870` | `m_nLastConnectionResult == LT_ESCABORT` |

## 2. Layout exato do payload lido pelo handler

Base: `esi = plain_packet[0]` (inclui os 4 bytes zero iniciais + header Hermit de 16B produzido por `build_hermit_packet`), portanto `esi + 0x10 == payload + 0`.

| Offset (packet) | Offset (payload) | Tamanho | Significado |
|---|---|---|---|
| `0x00..0x0F` | — | 16B | Cabeçalho Hermit (`4B zero + flags/u16 + total_len/u16 + session/u32 + pkt_id/u32`) |
| `0x10..0x11` | `+0x00..+0x01` | 2B uint16 LE | **port** (ex. `27888 = 0xF0 0x6C`) |
| `0x12` | `+0x02` | 1B | pad = `0x00` |
| `0x13..` | `+0x03..` | ≤32B ASCII | **IP string null-terminated** (ex. `"127.0.0.1\0"` padded) |

## 3. Diff com o mock atual (`scripts/d187-mock-server.py:1605-1614`)

```python
def build_host_connect_hermit(session_id, ip="127.0.0.1", port=27888, key_byte=0x0F):
    ip_b = ip.encode("ascii")[:30] + b"\x00"
    payload = struct.pack("<HB", port & 0xFFFF, 0) + ip_b.ljust(32, b"\x00")
    return build_hermit_packet(PACKET_SN_HOST_CONNECT, session_id, payload, key_byte)
```

Para `ip="127.0.0.1"`, `port=27888`:

```
payload = f0 6c 00 31 32 37 2e 30 2e 30 2e 31 00 00 00 00 ... 00 (total 35B)
            |port| |pad| '1' '2' '7' '.' '0' '.' '0' '.' '1' '\0'...
```

`payload[0..1]` = `0xF0 0x6C` → `0x6CF0` = **27888** (port LE) — bate com `[esi+0x10]`.
`payload[2]` = `0x00` → bate com pad em `[esi+0x12]`.
`payload[3..]` = `"127.0.0.1\0"...` → bate com `[esi+0x13]` (null-terminated ASCII).

**Conclusão: o layout atual já está exatamente de acordo com o que `0x10138EE0` lê.** Não há diff a aplicar em `build_host_connect_hermit`.

## 4. Implicações para o bug "Active UDP Clients: 0"

Dado que:

1. O payload está byte-correto.
2. O handler é despachado — já confirmado em `test_client_handshake_smoke.py` (ordem `SN_HostConnect` < `SN_BaseRoomInfo` < `SN_BaseUserList`).
3. A guarda `[ecx+0x194] == 1` nunca é setada (0 ocorrências de `C6 8X 94 01 00 00 01` na `.text`), portanto sempre executa o path real.
4. `CMissionMgr::StartGameAsClient` só retorna `al=0` quando a `CString` está vazia (falha trivial, exibiria "Connect Error" no HUD) ou quando `m_pChildMgr->InternalConnect(...)` falha logo na inicialização síncrona.

A conexão UDP real é **assíncrona**: `StartGameAsClient` apenas registra o endereço em `CMissionMgr::m_StartGameRequest.m_TCPAddress` (confirmado em notas anteriores pela memória viva do processo). O handshake UDP acontece depois num polling loop (`CMissionMgr::CheckConnectionResult` em `0x10024920`) que lê `eax = GetConnectResult()` e seta estado do `esi` para 4 (ok), 5, 6 (LT_ESCABORT), ou cai no default (`eConnectAddress_Failed`).

**Próximos ângulos a investigar (fora do escopo deste fix, mas mapeados aqui para o próximo agente):**

- Validar com Frida/breakpoint em `0x10024920` qual valor `GetConnectResult()` retorna após F5 — se `0x59` (LT_ESCABORT) ou outro, isso é um sinal do engine UDP, não do payload.
- Verificar se `TheRawServer.exe` está escutando antes do cliente tentar UDP (o mock já prewarma em `CQ_CreateRoom`, mas há janela de 3-5s onde o `LoadWorld` pode não ter liberado o socket).
- Checar `LTGUID` match entre `D187_ServerHost.exe` e o que o cliente negocia no handshake UDP LithTech (header de pacote UDP engine, não Hermit).
- Confirmar que o Windows Firewall / loopback não está dropando o `UDP 27888` client→server.

## 5. Ação executada

Nenhuma alteração em `scripts/d187-mock-server.py` — o `build_host_connect_hermit` já estava correto. Este arquivo documenta a análise para que o próximo agente não refaça esse trabalho e investigue diretamente o lado UDP/LithTech.
