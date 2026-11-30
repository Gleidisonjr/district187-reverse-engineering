# D187 Perf Tuner — Process Priority & CPU Affinity

**Script:** [`scripts/d187_perf_tuner.py`](../scripts/d187_perf_tuner.py)
**Data:** 2026-11-30
**Autor:** Agent C

## Problema

`TheRaw.exe` (LithTech Jupiter EX) é um motor single-thread-dominante. O Windows
inicia o processo em `NORMAL_PRIORITY_CLASS` com afinidade em todos os cores
lógicos. Em CPUs modernas isso provoca:

- **Intel 12th+ híbrida (P-cores + E-cores):** scheduler migra o main thread
  entre E-cores → frame drops e stutter mesmo com GPU ociosa.
- **AMD Ryzen multi-CCD/CCX:** migração entre CCDs invalida cache L3 e aumenta
  latência inter-core — hitching em cenas com muitos bots.
- **SMT/Hyperthreading:** threads do jogo competem com daemons em sibling
  threads do mesmo core físico.

## Solução (3 eixos)

### 1. Priority Class → `HIGH`

```c
SetPriorityClass(hProc, HIGH_PRIORITY_CLASS);  // 0x00000080
```

- Evita que threads de sistema e background preemptem o main loop.
- Não usar `REALTIME_PRIORITY_CLASS` (0x100): pode causar freeze no input.

### 2. CPU Affinity → apenas P-cores (ou todos físicos em AMD)

- **Detecção:** `GetLogicalProcessorInformationEx(RelationProcessorCore)`
  retorna array de `PROCESSOR_RELATIONSHIP` com `EfficiencyClass`
  (0 = E-core, >0 = P-core em híbridas) e `Flags` (`LTP_PC_SMT`).
- **Aplicação:** `SetProcessAffinityMask(hProc, mask)` com bitmask dos CPUs
  lógicos escolhidos.

**CPU do sistema atual (validado em 2026-11-30):**

```
AMD Ryzen 7 5700X 8-Core Processor
  logical_count: 16    physical_count: 8
  is_hybrid: false     SMT: habilitado em todos os 8 cores
  affinity_mask recomendado: 0xFFFF (todos os 16 lógicos)
  rationale: homogêneo Zen 3 em CCD único — nada a ganhar removendo cores,
             mas o bind explícito evita deslocamento para grupos secundários
             e sinaliza ao scheduler que o processo é prioritário.
```

Em Intel 12th+ híbrida, a lógica automaticamente seleciona só P-cores
(ex.: `max(efficiency_class)` → lógicos 0..15 em um 13900K, deixando
E-cores 16..31 fora).

### 3. I/O & Page Priority via `NtSetInformationProcess`

```c
NTSTATUS NtSetInformationProcess(
  HANDLE, PROCESSINFOCLASS, PVOID, ULONG);

#define ProcessIoPriority     22
#define ProcessPagePriority   39
```

- **`ProcessIoPriority`:** tenta `3` (HIGH) e cai para `2` (NORMAL) se o
  kernel rejeitar (requer `SeIncreaseBasePriorityPrivilege`).
- **`ProcessPagePriority`:** aplica `MEMORY_PRIORITY_NORMAL` (5), evitando
  que o working set do jogo seja paginado agressivamente.

## Comandos

```powershell
# Inspecionar topologia
python scripts/d187_perf_tuner.py detect

# Lançar TheRaw.exe já tunado
python scripts/d187_perf_tuner.py tune --launch

# Attach em processo existente (após D187_Launcher.bat)
python scripts/d187_perf_tuner.py tune --attach-by-name TheRaw.exe

# Attach por PID específico
python scripts/d187_perf_tuner.py tune --attach 12345

# Com watchdog (reaplica a cada 5s se Windows resetar)
python scripts/d187_perf_tuner.py tune --attach-by-name TheRaw.exe --watch 5

# Reverter para NORMAL + afinidade cheia
python scripts/d187_perf_tuner.py tune --revert --attach-by-name TheRaw.exe
```

## Integração manual com launchers existentes

**IMPORTANTE:** Este script é standalone por design. Não modifica
`D187_Launcher.bat`, `launch_game.bat` nem `d187_launcher.py`. Para integrá-lo:

### Opção A — Terminal paralelo (recomendado em dev)

1. Rode o launcher oficial normalmente (`D187_Launcher.bat`).
2. Em outro terminal: `python scripts/d187_perf_tuner.py tune --attach-by-name TheRaw.exe --watch 5`.

### Opção B — Adicionar linha pós-start ao `launch_game.bat`

Após o `start` que sobe `TheRaw.exe`, acrescentar:

```batch
timeout /t 2 /nobreak >nul
start "D187 Perf Tuner" /min python "%~dp0scripts\d187_perf_tuner.py" tune --attach-by-name TheRaw.exe --watch 5
```

Isto mantém o perf tuner como processo paralelo monitorando em loop.

### Opção C — Hook ao `d187_launcher.py` (Tkinter)

Após `subprocess.Popen([exe, ...])` no launcher, importar e chamar:

```python
from d187_perf_tuner import detect_topology, tune_pid
topo = detect_topology()
tune_pid(proc.pid, topo)
```

## Requisitos

- **Admin elevation:** se `TheRaw.exe` foi iniciado com UAC, o tuner precisa
  rodar elevado para `OpenProcess(PROCESS_ALL_ACCESS)`.
- **Windows 10 1703+ / Windows 11:** `GetLogicalProcessorInformationEx` com
  `EfficiencyClass` requer builds recentes para reportar P/E-cores.
- **psutil 7.0+:** validado no ambiente atual.

## Referências Win32

- [`SetPriorityClass`](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-setpriorityclass)
- [`SetProcessAffinityMask`](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setprocessaffinitymask)
- [`GetLogicalProcessorInformationEx`](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getlogicalprocessorinformationex)
- `NtSetInformationProcess` — informal; classes `ProcessIoPriority=22`,
  `ProcessPagePriority=39` (Process Hacker source, `processhacker/phnt`).
