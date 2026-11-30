# District 187 - HD Texture & Archive Preloader

## Objetivo
Eliminar o stutter de I/O em transicoes de mapa e troca de texturas HD no
cliente nativo LithTech (TheRaw.exe) pre-aquecendo a standby list do Windows
com os archives `.Res00`/`.ResDt`. Todo acesso e estritamente READ-ONLY.

## Script
`scripts/d187_texture_preloader.py` (idempotente, pode rodar antes de cada
launch pelo `D187_Launcher.bat` / `launch_game.bat`).

## Archives cobertos (9 arquivos, ~2.74 GB em disco / 2.8 GB mapeados)
`targets/district-187/client-rebirth/Game/`:
- `Game.ResDt` (984 MB) + `Game.Res00` TOC
- `HD1.ResDt` a `HD6.ResDt` (1.72 GB agregado) - texturas 2K/4K
- `Update_1.ResDt`, `Update_2.ResDt` (94 MB) - patches da UI/mapas
- `CustomMod_PTBR.*` e stubs < 1 MB sao ignorados automaticamente

## Estrategia em camadas (ordem de preferencia)
1. `PrefetchVirtualMemory` (Win8+, `kernel32.dll`): abre o arquivo com
   `mmap(..., ACCESS_READ)`, obtem o endereco base do mapeamento via
   `pythonapi.PyObject_GetBuffer` e chama a API nativa com um unico
   `WIN32_MEMORY_RANGE_ENTRY` cobrindo o arquivo inteiro. O Memory Manager
   enfileira I/O assincrono em grandes blocos e preenche a standby list com
   todas as paginas do arquivo.
2. Fallback universal `mmap-touch`: toca 1 byte por pagina de 4 KB forcando
   page-fault serial.
3. Fallback `--no-mmap`: leitura sequencial em chunks de 4 MB, util em
   unidades de rede ou AV agressivo.

`VirtualLock` (`--lock`) e opcional: impede eviction mas exige privilegio
`SeLockMemoryPrivilege`. Nao e necessario para o ganho de carregamento - a
standby list ja atende hits sem paging a disco.

## Resultado empirico (host Junin, 2026-11-30)
```
[+] Preloader D187 - 9 archive(s)
    Win32: prefetch=True virtuallock=True  mmap=True  lock=False
    Game.ResDt       984.1 MB   0.79s   1243.7 MB/s  PrefetchVirtualMemory
    HD1.ResDt        277.9 MB   0.20s   1413.9 MB/s  PrefetchVirtualMemory
    HD2.ResDt        257.6 MB   0.18s   1419.2 MB/s  PrefetchVirtualMemory
    HD3.ResDt        322.7 MB   0.23s   1395.4 MB/s  PrefetchVirtualMemory
    HD4.ResDt        262.4 MB   0.19s   1395.9 MB/s  PrefetchVirtualMemory
    HD5.ResDt        366.6 MB   0.26s   1409.0 MB/s  PrefetchVirtualMemory
    HD6.ResDt        234.2 MB   0.17s   1367.9 MB/s  PrefetchVirtualMemory
    Update_1.ResDt    26.7 MB   0.02s   1254.5 MB/s  PrefetchVirtualMemory
    Update_2.ResDt    67.8 MB   0.05s   1305.8 MB/s  PrefetchVirtualMemory
Total: 2,800.2 MB em 2.10s (1,336.6 MB/s medios) via PrefetchVirtualMemory
```
~1.3 GB/s medios = standby list quente em ~2s (seria ~15-20s com leitura
sincrona classica).

## Comandos
- `python scripts/d187_texture_preloader.py --warm`           - preload completo
- `python scripts/d187_texture_preloader.py --warm --hd-only` - somente HD1..HD6
- `python scripts/d187_texture_preloader.py --warm --no-mmap` - read sequencial
- `python scripts/d187_texture_preloader.py --warm --lock`    - + `VirtualLock`
- `python scripts/d187_texture_preloader.py --status`         - ultimo preload

## Persistencia
Snapshot do ultimo preload em
`targets/district-187/data/texture_preload_status.json` (timestamp, host,
arquivo-a-arquivo, MB/s, estrategia). Launchers podem exibir "cache quente
ha X min" antes de abrir o cliente.

## Integracao sugerida nos launchers
Adicionar como primeira etapa (nao-bloqueante em caso de falha):
```bat
python scripts\d187_texture_preloader.py --warm
```
No `d187_launcher.py` (Tkinter) basta um botao "Aquecer cache HD" chamando
`subprocess.run([sys.executable, "scripts/d187_texture_preloader.py", "--warm"])`.
