# D187 — Windows 11 Modern Gaming Stack Tuning

**Data:** 2026-11-30
**Script:** `scripts/d187_win11_optimizer.py`
**Backup:** `targets/district-187/data/win11_optimizer_backup.json`

## Contexto

`TheRaw.exe` é um cliente D3D9 de 32-bit (LithTech Jupiter EX) traduzido
para Vulkan via DXVK v3.1.1. Em Windows 11 com GPU AMD RX 9060 XT, várias
features modernas do sistema podem causar stutter, latência de input ou
conflito de presentation.

## Features controladas

### 1) HAGS — Hardware GPU Scheduling (HKLM, requer admin)
- Chave: `HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers!HwSchMode`
- Valores observados: `1=OFF`, `2=ON`.
- **Decisão D187:** ON. DXVK/Vulkan tira proveito do agendador em hardware
  e reduz jitter de queue submission.
- Requer **reboot** para refletir.

### 2) VRR — Variable Refresh Rate global (HKCU)
- Chave: `HKCU\Software\Microsoft\DirectX\UserGpuPreferences!DirectXUserGlobalSettings`
- Formato string: `VRROptimizeEnable=1;SwapEffectUpgradeEnable=1;`
- **Decisão D187:** `VRROptimizeEnable=1` + `SwapEffectUpgradeEnable=1`
  (upgrade do swapchain legado D3D9 BLT → FLIP model, condição para VRR
  funcionar em Windowed Borderless).

### 3) Game Mode (HKCU)
- Chave: `HKCU\Software\Microsoft\GameBar`
- `AutoGameModeEnabled=1`, `AllowAutoGameMode=1`.
- **Decisão D187:** ON. Reserva prioridade de CPU/GPU, suprime notifications.

### 4) DWM Fullscreen Optimizations (FSO) — DESABILITADO
- Globalmente: `HKCU\System\GameConfigStore`
  - `GameDVR_FSEBehavior=2` (desabilitar FSO globalmente)
  - `GameDVR_FSEBehaviorMode=2`
  - `GameDVR_HonorUserFSEBehaviorMode=1`
- Per-exe: `HKCU\System\GameConfigStore\Children\{GUID}`
  - `MatchedExeFullPath = C:\...\TheRaw.exe`
  - `GameDVR_FSEBehaviorMode=2`
  - `GameDVR_DXGIHonorFSEWindowsCompatible=1`
- **Por quê:** FSO injeta DWM composition no fullscreen, adicionando
  presentation latency e quebrando exclusive fullscreen de D3D9 legado.
  Desabilitar devolve o pipeline nativo ao DXVK.

### 5) Per-exe GPU Preference HIGH PERF (HKCU)
- Chave: `HKCU\Software\Microsoft\DirectX\UserGpuPreferences!<exe path>`
- Valor: `GpuPreference=2;AutoHDREnable=0;`
- **Decisão D187:** `GpuPreference=2` força a dGPU (importante em laptops
  com iGPU+dGPU), `AutoHDREnable=0` evita o shim Auto HDR do Win11 em um
  jogo SDR D3D9 (causa de washed-out colors e crashes de swapchain).

### 6) HDR desktop
- Não há registry simples confiável. Via **DISPLAYCONFIG_SET_TARGET_HDR**
  API ou atalho `Win+Alt+B`. Para D3D9 SDR: manter HDR OFF no monitor
  principal durante a sessão de jogo.
- Script: **NÃO altera HDR automaticamente**; documenta.

## Admin vs User

| Alteração                                | Hive | Admin? |
|------------------------------------------|------|--------|
| Game Mode (AutoGameMode / Allow)         | HKCU | NÃO    |
| VRR global (DirectXUserGlobalSettings)   | HKCU | NÃO    |
| GPU preference per-exe (TheRaw.exe)      | HKCU | NÃO    |
| DWM FSO global + per-exe (GameConfigStore)| HKCU| NÃO    |
| **HAGS (HwSchMode)**                     | HKLM | **SIM**|
| HDR desktop                              | API  | NÃO (interactive) |

**Padrão do script:** só toca HKCU. `--include-admin` em shell admin
habilita HAGS.

## Backup

Antes de `--apply`, o estado completo é serializado em:
```
targets/district-187/data/win11_optimizer_backup.json
```

Estrutura:
```json
{
  "timestamp": "2026-11-30T...",
  "state": {
    "theraw_exe": "...",
    "hags": {"value": 1, "meaning": {...}},
    "vrr_global": {"raw": "VRROptimizeEnable=1;..."},
    "game_mode": {...},
    "dwm_fso_global": {...},
    "theraw_per_exe_gpu_pref": {...},
    "theraw_per_exe_fso": null
  }
}
```

Para restaurar: `python scripts/d187_win11_optimizer.py --revert`.
O revert deleta valores que eram ausentes antes (não deixa lixo).

## Estado inicial (detectado 2026-11-30)

```
HAGS                 : OFF (HwSchMode=1)  <- precisa admin para ligar
VRR global           : ON  (VRROptimize=1, SwapEffectUpgrade=1)
Game Mode            : ON  (AutoGameMode=1, Allow=1)
DWM FSO global       : FSEBehavior=2 (já OFF globalmente),
                       FSEBehaviorMode=0, Honor=0
TheRaw GPU pref      : AUSENTE
TheRaw FSO per-exe   : AUSENTE
```

Delta que `--apply` aplicará (user mode):
- `FSEBehaviorMode: 0 → 2`, `Honor: 0 → 1`
- Cria `GpuPreference=2;AutoHDREnable=0;` para `TheRaw.exe`
- Cria `Children\{GUID}` com `MatchedExeFullPath=TheRaw.exe` + FSO=2
- Game Mode / VRR global já estão no estado desejado (idempotente)

Delta com `--include-admin` (shell admin):
- `HAGS HwSchMode: 1 → 2` (requer reboot)
