# District 187 — Overlay Custom "Create Room" (vs Bots + Bot Tier)

**Alvo:** injetar overlay in-game visível **apenas** quando o diálogo "Create Room" do Lobby está aberto, com dois controles:
1. Checkbox `vs Bots`
2. Dropdown `Bot Tier` (Ferro, Bronze, Prata, Ouro, Platina, Diamante, Mestre, Radiante)

**Data:** 2026-11-30
**Status:** Pesquisa / arquitetura — nenhum código de patch ou DLL escrito ainda.

---

## 1. Mapa Scaleform/C++ da Cena Create Room (fatos verificados)

Não existe uma `CCreateRoomScene` dedicada. O "Create Room" é um **dialog interno de `CLobbyScene` (Scene 2)**, implementado em `Menu.swf/Menu.gfx` (bundle `Interface/Flash/Menu.swf`). Transições de cena controladas por `ChangeScene(N)` em `GameClient.dll!0x1004b8a0`, tabela de cenas em `0x104ee4c0`.

### Ganchos Flash ↔ C++ já mapeados (fonte: `targets/district-187/data/scaleform_flash_bridge.json`)

| Flash dispatch | vtable | fn0 | handler C++ | Momento |
|---|---|---|---|---|
| `CDispatch_Flash_LobbyScene_CreateRoomBtnClick` | `0x1049d9e4` | `0x101307c0` | `0x100d2e40` | Usuário clica no botão "Create Room" |
| `CDispatch_Flash_LobbyScene_CreateRoomOpen` | `0x1049d9f0` | `0x10130800` | `0x100d3ce0` | Dialog Create Room **abre** (janela aparece) |
| `CDispatch_Flash_LobbyScene_RoomCreate` | `0x1049d9fc` | `0x10130840` | `0x100d3ea0` | Confirmar — monta/envia `CQ_CreateRoom (0x220201)` |

A função que serializa `CQ_CreateRoom` fica em `GameClient.dll!0x10131F70` (referenciada em `scripts/d187-mock-server.py:1904`).

**Ponto-chave:** o overlay precisa aparecer entre `_CreateRoomOpen` (fn0 `0x10130800`) e `_RoomCreate` (fn0 `0x10130840`) — ou qualquer fechamento do dialog. Não há classe/`Scene` dedicada; o estado "dialog aberto" só existe no SWF e, do lado C++, em flags internas do `CLobbyScene` ainda não mapeadas.

### Estratégias para detectar "dialog aberto"

| Estratégia | Como funciona | Pros | Cons |
|---|---|---|---|
| **A. Hook em `0x100d3ce0` (`CreateRoomOpen` handler)** | Trampolim seta `g_overlayVisible = true`; hook também em qualquer dispatch de fechamento (`_RoomCreate`, dispatch de cancelar — ainda a mapear) para apagar | Determinístico; zero overhead no render path | Precisa mapear o dispatch de cancelar/fechar dialog (provável `CDispatch_Flash_LobbyScene_CreateRoomClose` — não listado hoje) |
| **B. Query scene index == 2 (`CLobbyScene`)** | Ler o global de cena ativa (apontado por `0x104ee4c0 + 4*idx`) e exibir overlay quando `idx == 2` | Simples | Overlay fica visível em todo o lobby, não só no dialog |
| **C. Bind a um `MovieClip` Scaleform** | Instalar `GFxExternalInterface` callback de dentro do SWF (`fscommand("overlayShow")`) | Elegante | Exige editar `Menu.swf`; usamos aqui o pipeline `pack_lithtech_res.py` — custoso |

**Recomendação:** começar com **A** + fallback **B** se perdermos o evento de fechamento. Mapear o dispatch de "Close" numa segunda passada (usar `mcp__metis-reverse__re_query_function` em `0x100d3ce0` e seguir as vtables adjacentes `0x1049d9f0..0x1049d9fc` — o par `Open`/`Close` costuma ser vizinho).

---

## 2. Layout exato do pacote `CQ_CreateRoom (0x220201)`

Reconstruído de `scripts/d187-mock-server.py:1898-1932` + `GameClient.dll!0x10131F70`:

```
Hermit header: 16 bytes (session_id, opcode 0x220201, length, seq, flags)
┌───────┬──────┬────────────────────────────────────────────────┐
│ Off   │ Size │ Campo                                          │
├───────┼──────┼────────────────────────────────────────────────┤
│ +16   │ u8   │ mode (2=TDM, 3=SearchDestroy, 6=Demolition)    │
│ +17   │ u8   │ max_players (2..16)                            │
│ +18   │ u16  │ DetailInfo (map_id)  ← LE, lookup em Gamdb00p  │
│ +20   │ u16  │ time_limit_min                                 │
│ +22   │ u8   │ (flags/kill_limit baixo)                       │
│ +23   │ u8   │ (flags)                                        │
│ +24   │ u16  │ (reservado — padding visto no hex dump)        │
│ +26   │ u8   │ (reservado)                                    │
│ +27   │ u8   │ (reservado)                                    │
│ +28   │ u8   │ (reservado)                                    │
│ +29   │ u8   │ (reservado)                                    │
│ +30   │ u32  │ (reservado — provável kill_limit u32)          │
│ +34   │ 32B  │ room_name (ASCII, NUL-term)                    │
│ +66   │ N    │ password (opcional)                            │
└───────┴──────┴────────────────────────────────────────────────┘
```

Layout extraído de: `plain_packet[16] = mode`, `plain_packet[17] = max`, `struct.unpack_from("<H", plain_packet, 18) = map_id`, `struct.unpack_from("<H", plain_packet, 20) = time_limit_min`, `plain_packet[34:66] = room_name`. Entre offsets +22 e +34 há bytes reservados — comprovado por `print(f"    [DBG] CQ_CreateRoom raw [{len(plain_packet)}B]: {plain_packet[:80].hex(' ')}")`.

### Proposta de extensão (zero conflito com servidor stock)

**Opção 1 — Sequestrar bytes reservados em `+24..+28`:**

```
+24  u8   bots_enabled      (0 ou 1)        ← checkbox
+25  u8   bot_tier          (0..7)          ← dropdown
                              0=Ferro, 1=Bronze, 2=Prata, 3=Ouro,
                              4=Platina, 5=Diamante, 6=Mestre, 7=Radiante
+26  u8   bots_count        (0..15, redundância para ergonomia; servidor pode ignorar)
+27  u8   magic 0xD1        (sentinel "District Overlay v1", servidor stock ignora)
```

Servidor Hermit (`scripts/d187-mock-server.py`) já aceita `--bots N` em `restart_raw_server()`. Basta ler `plain_packet[24..27]` quando `plain_packet[27] == 0xD1` e chamar `restart_raw_server(stem, bots_count)` com tier mapeado para skill/accuracy em `TheRawServer.exe`.

**Opção 2 — Side-channel via opcode custom `0x220299`:**
Enviar um pacote auxiliar logo ANTES de `CQ_CreateRoom` com `(bots_enabled, bot_tier)`. Mais limpo mas exige handler novo no servidor E alteração do hook (dois envios sequenciais).

**Recomendação:** Opção 1 (sentinel `0xD1`), porque mantém atomicidade — se o pacote chega, chega com a config junto.

---

## 3. Comparativo das 3 abordagens de renderização

### (a) D3D9 EndScene hook + ImGui

- **Stack:** MinHook + `imgui_impl_dx9` + `imgui_impl_win32`, VTable[42]=EndScene, VTable[16]=Reset.
- **Compatível com DXVK?** **Sim.** O `d3d9.dll` em `client-rebirth/` é o proxy DXVK v3.1.1 que **preserva a swapchain D3D9 original** e traduz para Vulkan internamente. Hooks em `IDirect3DDevice9::EndScene` (via dummy device) operam no nível da API D3D9 antes da tradução. Confirmado por search: *"While the application presents with Vulkan, Windows swap chains no longer take it, but swap chains of a translation layer such as DXVK are left as before"* (Universal-Dear-ImGui-Hook).
- **Prós:** overlay totalmente dentro do jogo, com input/mouse tratados via `WndProc` hook; estilo "ImGui-style" como pedido; invisível para anticheat passivo (`ApexGuard` já foi desativado neste projeto).
- **Cons:** precisamos de uma DLL injetada (pode ir como proxy `D3DX9_43.dll`, já usamos isso); overlay cobre tudo, incluindo áreas fora do dialog Scaleform — mitigado posicionando-o fora da área do SWF (ex. canto inferior-esquerdo).
- **Como detectar "visível":** polling do bool setado no hook A (acima), lido em cada frame no `EndScene`.

### (b) Patch no SWF Scaleform

- Editar `Menu.swf` com Adobe Animate/JPEXS, adicionar checkbox+combobox dentro do `MovieClip` do dialog Create Room, repacar com `scripts/pack_lithtech_res.py` para `CustomMod_PTBR.Res00`.
- **Prós:** nativo ao jogo — alinhamento perfeito, segue layout/temas; não precisa de DLL extra.
- **Cons:** fluxo de trabalho pesado (FFDec → edit AS2 → repack HBEK); exige entender o `fscommand`/`ExternalInterface` existente para enviar valores ao C++; iterar é lento.

### (c) HWND overlay externo (janela topmost)

- Abrir uma `Window` Direct2D/GDI topmost sobre a HWND do `TheRaw.exe`.
- **Prós:** zero injeção no processo; dá para ser um app WPF/Tkinter separado.
- **Cons:** perde foco em fullscreen exclusivo; a janela pode ir para trás em Alt-Tab; não se integra com input do jogo; esteticamente destoa; nos modos fullscreen do DXVK pode piscar.

### Recomendação final

**Abordagem (a) — D3D9 EndScene + ImGui**, empacotado como DLL proxy renomeada para um export já carregado (candidato forte: `dinput8.dll` ou aproveitar o slot `D3DX9_43.dll` que já é uma proxy nossa). Rationale:
1. Já temos precedente neste alvo — `D3DX9_43.dll` é proxy nossa (comentário em `client-rebirth/D3DX9_43.dll.proxy_bak`).
2. DXVK comprovadamente deixa a vtable D3D9 original intacta.
3. É o estilo "ImGui-style" solicitado.
4. Zero toque em arquivos `.swf/.gfx`, isolando o mod do pipeline de recursos.

Hook adicional em `GameClient.dll!0x100d3ce0` (handler `CreateRoomOpen`) para setar `g_overlayVisible = true`; hook em `GameClient.dll!0x100d3ea0` (`RoomCreate` — enviar) e no futuro `CreateRoomClose` para apagar.

**Injeção do estado nos bytes reservados:** hook em `GameClient.dll!0x10131F70` (função que serializa `CQ_CreateRoom`) — interceptar o buffer final do pacote antes do `send()` e sobrescrever bytes `+24..+27` com `(bots_enabled, bot_tier, bots_count, 0xD1)`. Como alternativa sem hook de função, inspecionar o stream TCP no `send` do socket Hermit.

---

## 4. Riscos e mitigações

| # | Risco | Mitigação |
|---|---|---|
| 1 | DXVK presentation mode (`immediate`) pode não disparar `EndScene` da mesma forma que D3D9 nativo | Hook também em `Present` (vtable 17 de `IDirect3DSwapChain9` / vtable 43 de `IDirect3DDevice9`); testar com `vkconfig` |
| 2 | `Reset` após alt-tab invalida ImGui textures | Implementar `ImGui_ImplDX9_InvalidateDeviceObjects` em hook de `Reset` (vtable 16); padrão de todo tutorial |
| 3 | Scene index + dialog state nem sempre alinham | Combinar Scene 2 **E** flag `g_overlayVisible` setada pelo hook de `CreateRoomOpen`; não exibir se qualquer um falhar |
| 4 | Servidor stock District187 (não Hermit mock) pode rejeitar bytes em `+24..+27` | Sentinel `0xD1` + só ativar envio custom quando conectado a `127.0.0.1:12000` (detectar pelo target IP) |
| 5 | Dispatch "CreateRoomClose" não mapeado | Fallback: apagar overlay quando `_RoomCreate` dispara OU quando o campo de nome perde foco (polling via Scaleform GFx value) OU quando `g_pCurrentScene != CLobbyScene_vtable` |
| 6 | DLL proxy pode conflitar com `D3DX9_43.dll` atual (que carrega `dxbase.dll` para ApexGuard restaurado) | Usar `dinput8.dll` proxy (não há `dinput8.dll` em `client-rebirth/` ainda — espaço livre) |
| 7 | MinHook x86 vs. DXVK (x86 apenas) — `TheRaw.exe` é 32-bit | Usar MinHook 1.3.3 x86; já é o padrão em todo tutorial D3D9+ImGui |
| 8 | Input do mouse não chega no ImGui com DXVK fullscreen | Hook em `WndProc` via `SetWindowLongPtr(GWLP_WNDPROC)` + toggle `io.WantCaptureMouse` |

---

## 5. Próximos passos sugeridos (não implementar ainda)

1. **Confirmar dispatch de close**: `mcp__metis-reverse__re_decompile_function` em `GameClient.dll!0x100d3ce0` e varrer vtable `0x1049d9f0..0x1049da50` por outro symbol com `CreateRoom` no nome.
2. **Dump de 128 bytes de um `CQ_CreateRoom` real** usando o DBG logger já presente em `d187-mock-server.py:1900` para validar o layout de `+22..+34`.
3. **Prototipar DLL** com MinHook + ImGui + Dear ImGui style escuro/âmbar (consistente com launcher Tk) injetada via `dinput8.dll` proxy.
4. **Extensão do servidor Hermit** para ler `+24..+27` quando sentinel `0xD1` presente e passar `--bots N` + skill tier para `TheRawServer.exe`.

---

## 6. Referências e evidências

- `targets/district-187/data/scaleform_flash_bridge.json:1874-1954` — vtables + handlers `_CreateRoomBtnClick`, `_CreateRoomOpen`, `_RoomCreate`
- `targets/district-187/data/d187_protocol_schema.json:650-671` — opcodes `0x220201`/`0x220202`
- `scripts/d187-mock-server.py:1898-1947` — handler mock de `CQ_CreateRoom` e layout observado
- `notes/d187-gameclient-scene-state-machine.md:11-31` — tabela de cenas e `ChangeScene` em `0x1004b8a0`, tabela `0x104ee4c0`
- `notes/d187-native-server-host-and-lobby-protocol-breakthroughs.md` — pipeline `CQ_CreateRoom → SA_CreateRoom → SN_Info → ChangeScene(3)`
- DXVK + ImGui compatibility: Universal-Dear-ImGui-Hook (github.com/Sh0ckFR/Universal-Dear-ImGui-Hook) — confirma que translation layers preservam swapchain D3D9
- Pattern canônico de hook: `adamhlt/D3D9-Hook-ImGui`, `Rebzzel/kiero`
