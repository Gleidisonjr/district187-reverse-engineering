"""D187 DXVK Shader Cache Warm-up Orchestrator.

DXVK v3.1.1 compila pipelines Vulkan sob demanda a cada vez que um shader D3D9
"novo" e observado, gerando micro-stutter no primeiro spawn em cada um dos 26
mapas. O arquivo `dxvk_state_cache` (grava do ao lado de `TheRaw.exe`) persiste
os pipelines compilados entre runs -- se ele estiver vazio ou nao existir, cada
instalacao limpa paga o custo de compilacao de novo.

Este script automatiza o aquecimento do cache:

  Estrategia escolhida: FULL WORLD SWEEP via `+loadworld <mapa>`.

  Para cada um dos 26 mapas validos em `Game/Worlds/*.World00p`:

    1. Lanca `TheRaw.exe` em janela pequena (640x480) com `+loadworld` apontando
       pro mapa e `+windowtitle` unico (pra podermos achar/matar depois).
    2. Dorme `--per-map-timeout` segundos (default 25s) -- tempo suficiente pra
       DXVK ver todos os shaders carregados no startup + primeiros frames.
    3. Mata o processo.
    4. Compara tamanho do `dxvk_state_cache`. Se nao cresceu em `--stable-rounds`
       mapas consecutivos, declara cache estavel e para antes dos 26.

  Tempo total estimado:
    - 26 mapas x 25s =  ~11 min pior caso (full sweep).
    - Tipicamente estabiliza em  ~5-7 min (shaders de HUD/armas/personagens sao
      comuns entre todos os mapas).

Uso:
    python scripts/d187_shader_warmup.py --maps all
    python scripts/d187_shader_warmup.py --maps Arrival,twoway,thebank
    python scripts/d187_shader_warmup.py --maps all --per-map-timeout 20 --dry-run
    python scripts/d187_shader_warmup.py --status           # so reporta o cache
    python scripts/d187_shader_warmup.py --min-entries 500  # skip se ja tem N
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CLIENT_DIR = PROJECT_ROOT / "targets" / "district-187" / "client-rebirth"
WORLDS_DIR = CLIENT_DIR / "Game" / "Worlds"
EXE = CLIENT_DIR / "TheRaw.exe"
CACHE_FILE = CLIENT_DIR / "dxvk_state_cache"
# DXVK tambem grava .dxvk-cache (newer format); detectamos qualquer um.
CACHE_FILE_V2 = CLIENT_DIR / "TheRaw.dxvk-cache"

# header overhead: DXVK state cache = 12 bytes de header, cada entry ~~ varia (sha1 + payload).
# Para estimativa grossa usamos tamanho bruto como proxy de "quantos shaders ja vimos".
APPROX_ENTRY_SIZE = 256  # bytes medios por entry (pessimista, serve de proxy)


@dataclass
class WarmupResult:
    map_name: str
    cache_before: int
    cache_after: int
    grew: bool = field(init=False)

    def __post_init__(self) -> None:
        self.grew = self.cache_after > self.cache_before


def resolve_cache_file() -> Path:
    """DXVK pode usar dxvk_state_cache (classico) ou <exe>.dxvk-cache (novo)."""
    if CACHE_FILE_V2.exists():
        return CACHE_FILE_V2
    return CACHE_FILE


def cache_size(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def approx_entries(size_bytes: int) -> int:
    if size_bytes <= 12:
        return 0
    return max(0, (size_bytes - 12) // APPROX_ENTRY_SIZE)


def list_worlds() -> list[str]:
    if not WORLDS_DIR.exists():
        return []
    return sorted(
        p.stem for p in WORLDS_DIR.glob("*.World00p") if p.stat().st_size > 5 * 1024
    )


def filter_maps(requested: str, available: list[str]) -> list[str]:
    if requested.strip().lower() == "all":
        return available
    wanted = [m.strip() for m in requested.split(",") if m.strip()]
    missing = [m for m in wanted if m not in available]
    if missing:
        print(f"[!] Mapas nao encontrados (serao ignorados): {', '.join(missing)}")
    return [m for m in wanted if m in available]


def launch_map(map_name: str, timeout_s: float, dry_run: bool) -> None:
    """Lanca TheRaw.exe em janela minima carregando um mapa especifico."""
    title = f"D187 Warmup - {map_name}"
    args = [
        str(EXE),
        "-arch",
        "game",
        "-archcfg",
        "Default.archcfg",
        "-windowtitle",
        title,
        "+windowed",
        "1",
        "+ScreenWidth",
        "640",
        "+ScreenHeight",
        "480",
        "+FlashDevMode",
        "0",
        # offline-only: evita qualquer handshake Hermit -- shader warmup nao
        # precisa de login, so precisa ver os shaders do mundo.
        "+gs_ip",
        "127.0.0.1",
        "+gs_port",
        "0",
        "+loadworld",
        f"Worlds\\{map_name}.World00p",
    ]

    print(f"[*] {map_name:<24} -> launch (timeout {timeout_s:.0f}s)")
    if dry_run:
        print("    (dry-run) cmd:", " ".join(f'"{a}"' if " " in a else a for a in args))
        return

    # DETACHED_PROCESS so Ctrl+C neste orquestrador nao derruba o filho junto;
    # queremos encerra-lo com taskkill pra garantir flush limpo do cache DXVK.
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008  # DETACHED_PROCESS

    proc = subprocess.Popen(
        args,
        cwd=str(CLIENT_DIR),
        creationflags=flags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if proc.poll() is not None:
            # processo saiu sozinho (ex: mapa corrompido) -- segue pra proximo
            break
        time.sleep(0.5)

    if proc.poll() is None:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def warmup(
    maps: list[str],
    per_map_timeout: float,
    stable_rounds: int,
    cooldown: float,
    dry_run: bool,
) -> list[WarmupResult]:
    results: list[WarmupResult] = []
    stable_streak = 0

    for idx, m in enumerate(maps, 1):
        cache_path = resolve_cache_file()
        before = cache_size(cache_path)
        print(
            f"\n[{idx:02d}/{len(maps):02d}] cache={before/1024:.1f} KiB "
            f"(~{approx_entries(before)} entries)"
        )
        launch_map(m, per_map_timeout, dry_run)
        # da um folego pro DXVK flush do cache no shutdown
        if not dry_run:
            time.sleep(cooldown)

        cache_path = resolve_cache_file()
        after = cache_size(cache_path)
        res = WarmupResult(map_name=m, cache_before=before, cache_after=after)
        results.append(res)

        delta = after - before
        tag = "+OK" if res.grew else "   "
        print(
            f"    {tag} after={after/1024:.1f} KiB (+{delta/1024:.1f} KiB, "
            f"~{approx_entries(delta)} novos)"
        )

        if dry_run:
            continue

        if res.grew:
            stable_streak = 0
        else:
            stable_streak += 1
            if stable_streak >= stable_rounds:
                print(
                    f"\n[+] Cache estavel por {stable_streak} mapas consecutivos. "
                    "Encerrando sweep antes dos restantes."
                )
                break

    return results


def print_status() -> int:
    if not EXE.exists():
        print(f"[ERRO] TheRaw.exe nao encontrado em {EXE}")
        return 2
    p = resolve_cache_file()
    size = cache_size(p)
    print(f"client-rebirth : {CLIENT_DIR}")
    print(f"cache file     : {p.name} {'(existe)' if p.exists() else '(ausente)'}")
    print(f"cache size     : {size} bytes ({size/1024:.1f} KiB)")
    print(f"approx entries : ~{approx_entries(size)}")
    worlds = list_worlds()
    print(f"mapas validos  : {len(worlds)}")
    return 0


def summarize(results: list[WarmupResult]) -> None:
    if not results:
        return
    grew = sum(1 for r in results if r.grew)
    initial = results[0].cache_before
    final = results[-1].cache_after
    print("\n============================================================")
    print("Shader Warm-up Summary")
    print("============================================================")
    print(f"mapas percorridos   : {len(results)}")
    print(f"mapas com shader novo: {grew}")
    print(f"cache inicial       : {initial/1024:.1f} KiB (~{approx_entries(initial)} entries)")
    print(f"cache final         : {final/1024:.1f} KiB (~{approx_entries(final)} entries)")
    print(f"crescimento total   : +{(final-initial)/1024:.1f} KiB")
    print("============================================================")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Aquece o cache DXVK rodando TheRaw.exe mapa a mapa."
    )
    parser.add_argument(
        "--maps",
        default="all",
        help="'all' ou lista separada por virgula (ex: Arrival,twoway,thebank).",
    )
    parser.add_argument(
        "--per-map-timeout",
        type=float,
        default=25.0,
        help="Segundos por mapa (default 25).",
    )
    parser.add_argument(
        "--stable-rounds",
        type=int,
        default=3,
        help="Mapas consecutivos sem crescer o cache pra declarar estavel (default 3).",
    )
    parser.add_argument(
        "--cooldown",
        type=float,
        default=2.0,
        help="Pausa pos-kill pra DXVK flushar cache em disco (default 2s).",
    )
    parser.add_argument(
        "--min-entries",
        type=int,
        default=0,
        help="Se cache ja tem >= N entries aproximadas, sai sem rodar.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Apenas reporta estado atual do cache e sai.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Imprime comandos sem lancar o executavel.",
    )
    args = parser.parse_args()

    if not EXE.exists():
        print(f"[ERRO] TheRaw.exe nao encontrado em {EXE}")
        return 2

    if args.status:
        return print_status()

    cache = resolve_cache_file()
    current_entries = approx_entries(cache_size(cache))
    if args.min_entries > 0 and current_entries >= args.min_entries:
        print(
            f"[+] Cache ja tem ~{current_entries} entries (>= {args.min_entries}). "
            "Nada a fazer."
        )
        return 0

    available = list_worlds()
    if not available:
        print(f"[ERRO] Nenhum .World00p valido em {WORLDS_DIR}")
        return 3

    selected = filter_maps(args.maps, available)
    if not selected:
        print("[ERRO] Nenhum mapa selecionado apos filtro.")
        return 4

    print("============================================================")
    print("D187 DXVK Shader Warm-up")
    print("============================================================")
    print(f"client-rebirth  : {CLIENT_DIR}")
    print(f"cache file      : {cache.name} ({cache_size(cache)} bytes)")
    print(f"mapas (sweep)   : {len(selected)} / {len(available)} disponiveis")
    print(f"timeout por mapa: {args.per_map_timeout:.0f}s")
    print(f"stable rounds   : {args.stable_rounds}")
    print(
        f"tempo maximo    : ~{len(selected)*args.per_map_timeout/60:.1f} min "
        "(pode terminar antes se cache estabilizar)"
    )
    if args.dry_run:
        print("MODO             : DRY-RUN (nao lanca o executavel)")
    print("============================================================")

    results = warmup(
        maps=selected,
        per_map_timeout=args.per_map_timeout,
        stable_rounds=args.stable_rounds,
        cooldown=args.cooldown,
        dry_run=args.dry_run,
    )
    summarize(results)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n[!] Interrompido pelo usuario. Cache DXVK preserva progresso parcial.")
        sys.exit(130)
