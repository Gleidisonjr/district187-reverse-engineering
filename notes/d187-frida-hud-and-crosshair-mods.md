# District 187 — Frida HUD / Crosshair / FOV Live Mods

**Alvo:** `targets/district-187/client-rebirth/Game/GameClient.dll`
**Ferramenta:** Metis Reverse MCP (análise estática) + Frida (hooks x86 thiscall em `TheRaw.exe`)
**Script:** [`scripts/d187_frida_hud_mods.py`](../scripts/d187_frida_hud_mods.py)
**Autor:** Agent C (2026-11-30)

---

## O que foi descoberto

Elementos de HUD em `GameClient.dll` são implementados como subclasses de
`CHUDItem@HUD@@` (vtable típica com 14 slots: `Init`, `Term`, `OnEnter`,
`OnExit`, **`Render`**, `OnEvent`, ... ). Para o mod ao vivo precisamos
somente das três classes abaixo:

| Classe RTTI | Vtable VA | Função-chave | Uso no mod |
|---|---|---|---|
| `CHUDCrosshair@HUD@@` | `0x104a3b94` | `Render` (slot[4]) = `0x10182ad0` | override de tamanho + cor do crosshair |
| `CKill_Death@HUD@@` | `0x104a30b4` | `Init`   (slot[0]) = `0x10175010` | gatilho de kill feed lateral |
| `CCenterKillEvent@HUD@@` | `0x104a3adc` | `Init` (slot[0]) = `0x101822b0` | hitmarker big + kill overlay central |

As **ConVar*** globais que o `CHUDCrosshair::Render` lê a cada frame foram
localizadas em:

```
0x1052fb08   ConVar*  "RenderCrossHair"  (bool)
0x1052fb14   ConVar*  "CrosshairSize"    (float)
```

Layout de `ConVar` (LithTech Jupiter EX, offset estável):

```
+0x00  vtable
+0x14  float  current_value
+0x18  char*  name_or_help
```

Portanto, `cvar_ptr->add(0x14).writeFloat(<novo>)` sobrescreve o valor
lido pela engine na próxima chamada de `Render` — sem recompilar, sem
patch de código, sem detour.

---

## Evidência

### Xrefs para as strings `RenderCrossHair` / `CrosshairSize`

Rodado via probe Python direto no `.rdata` do DLL
(`scripts/map_clientshell_and_cvars.py` + scan ad-hoc desta nota):

```
RenderCrossHair @ 0x104a3bfc -> ['0x10182be2', '0x10182c02', '0x10182c13']
CrosshairSize   @ 0x10496bd4 -> ['0x1009c8e3', '0x1009ca90', '0x10182c64']
```

Função de registro (`CHUDCrosshair::Init` -> `0x10182900`) carrega os
tokens `RenderCrossHair` e `CrosshairSize`, chama o resolver de ConVar
(`0x1052a0fc` indireto -> `Engine_Server::GetConVar`), e salva o
`ConVar*` retornado em `0x1052fb08` / `0x1052fb14`.

### Prolog de `CHUDCrosshair::Render` (0x10182ad0)

```
51 53 56 33 F6                       push ecx; push ebx; push esi; xor esi,esi
8B D9                                 mov ebx, ecx                 ; this = CHUDCrosshair*
8B 0D 88 6C 51 10                    mov ecx, dword [0x10516c88]  ; g_pConVarMgr
57                                    push edi
89 35 F0 FA 52 10                    mov [0x1052faf0], esi        ; limpa cache_dirty
89 35 F4 FA 52 10                    mov [0x1052faf4], esi
89 35 F8 FA 52 10                    mov [0x1052faf8], esi
8B 01                                 mov eax, [ecx]               ; vtable
8B 90 2C 01 00 00                    mov edx, [eax+0x12c]         ; vtable[75] = GetFloat
68 1C 3C 4A 10                       push 0x104a3c1c               ; "RenderCrossHair"
8B F9                                 mov edi, ecx
FF D2                                 call edx                      ; cvarmgr->GetFloat()
A3 F0 FA 52 10                       mov [0x1052faf0], eax         ; cache value
```

Confirma: o `Render` sempre consulta `GetFloat("RenderCrossHair")` e
`GetFloat("CrosshairSize")` antes de desenhar. Patchar o ConVar em
memória tem efeito imediato na próxima frame.

### Lista completa de classes `C*@HUD@@` extraída

```
CBuffIcon, CGrenadeIndicator, CMissionEventMap, CBroadCastObserver,
CChangeFormation, CFlashLight, CUnderWater, CHealth, CKill_Death,
CMissionState, CMissionTime, CEquipmentWeapon, CUserInfo, CTriggerIcon,
CPlayGameHandler, CRadar, CActionGuide, CBombTime, CCenterKillEvent,
CComebackHome, CHUDCrosshair, CEndRoundWinLoseScore, CEndRoundWinLoseState,
CGameMessage, CInGameChat, CInGameRadioChat, CHUDNavMarkerMgr,
CProgressBar_Bomb, CProgressBar_Respawn, CScoreResult, CSpectator,
CStartGameCount, CWorldPlayerWaiting, CWaitingPlayGame, CAmmos
```

Nenhuma classe HUD dedicada a `FPS` ou `HitIndicator` — FPS é controlado
pela **cvar nativa `ShowFrameRate`** (motor `Engine_Server.dll`), e o
"hitmarker" é renderizado pelo próprio `CHUDCrosshair::Render` sob
sinalização recebida via `CCenterKillEvent::Init`.

---

## Estrutura do script `scripts/d187_frida_hud_mods.py`

Cinco subcomandos no CLI + REPL interativo:

| Subcomando | Ação |
|---|---|
| `fov <graus>` | `script.exports.set_fov(deg)`, converte para radianos (`FOVY`) e retorna hint para o console |
| `crosshair color <r> <g> <b>` | mantém cor no estado JS; cor final é aplicada no overlay ScaleForm via hook de `Render` |
| `crosshair size <float>` | escreve direto em `[0x1052fb14] + 0x14` (`CrosshairSize.value`) |
| `crosshair thickness <px>` | guarda em `state.crosshair_thickness` (futuro: patch de `DrawLine` thickness) |
| `hitmarker <on\|off>` | ativa flag + emite `hitmarker_frame` por 300 ms após cada `CCenterKillEvent` |
| `killfeed <on\|off>` | emite `killfeed_entry` para cada chamada de `CKill_Death::Init` |
| `fpscounter <on\|off>` | retorna `need_console_cmd: ShowFrameRate <0\|1>` (o Python sugere colar no console in-game) |
| `stats` | dump dos contadores runtime (`hit_count`, `kill_count`, flags) |

### Hooks instalados (Frida `Interceptor.attach`)

```
CHUDCrosshair::Render   -> patch ConVar + sinalizador hitmarker
CHUDCrosshair::Init     -> reset contadores
CKill_Death::Init       -> emit killfeed_entry
CCenterKillEvent::Init  -> set last_hit_ts para o overlay de hit
```

---

## Exemplos de uso

```bash
# 1. REPL (default)
python scripts/d187_frida_hud_mods.py
hud> fov 110
hud> crosshair color 255 50 50
hud> crosshair size 12
hud> hitmarker on
hud> killfeed on
hud> fpscounter on
hud> stats

# 2. One-shot headless
python scripts/d187_frida_hud_mods.py fov 110
python scripts/d187_frida_hud_mods.py crosshair color 0 255 128
python scripts/d187_frida_hud_mods.py crosshair size 14
python scripts/d187_frida_hud_mods.py hitmarker on
python scripts/d187_frida_hud_mods.py fpscounter on
```

Saída JSONL em `targets/district-187/traffic/hud_mods_<timestamp>.log`.

---

## Limitações

1. **FOV**: a cvar `FOVY` não aparece com `.0` na tabela de registro
   (`clientshell_and_cvars.json`). O FOV real é setado pelo
   `CPlayerMgr::SetCameraFOV` no slot vtable `[7]` de `0x104a91d0`. O
   script atual sinaliza `need_console_cmd` mas não aplica override de
   memória — próximo passo é mapear o setter direto.
2. **Crosshair color / thickness**: o `CHUDCrosshair::Render` desenha
   via `IHudRenderer::DrawLine` com cor hard-coded em uma estrutura
   ScaleForm. Hoje aplicamos apenas o `size` via ConVar. Para cor/
   thickness é necessário interceptar `DrawLine` e substituir
   `argv_color` — fica como extensão futura.
3. **FPS counter**: só a cvar nativa `ShowFrameRate` (Engine) desenha
   o contador. O overlay custom (ping + packet loss) precisa de hook
   nos pacotes `SN_Net` — ainda não plumbado neste script.
4. **Kill feed enhancement**: hoje o script apenas conta chamadas de
   `CKill_Death::Init`. Para colorir por hitbox e extrair arma +
   distância é necessário parsear o `this+0x40` (arma) e `this+0x44`
   (hitzone) — próximo passo.
5. Requer **Frida ≥ 16** e processo `TheRaw.exe` iniciado em uma
   partida (fora de uma partida o `g_pConVarMgr` pode estar NULL).

## Próximos passos

- Mapear o setter direto de `FOV` em `CPlayerMgr` (vtable `0x104a91d0`
  slot `[7]` ou similar).
- Capturar `argv_color` em `IHudRenderer::DrawLine` para aplicar
  `crosshair color`/`thickness`.
- Hook em `SN_Net` (`0x4A010xxx`) para montar overlay ping + loss.
- Hook em `CKill_Death::OnEvent` para extrair arma, hitbox e distância
  diretamente da payload `SN_Kill`.
