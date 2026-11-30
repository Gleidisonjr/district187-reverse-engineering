#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
District 187 - HD Texture & Archive Preloader
==============================================

Objetivo:
    Pre-aquecer o cache de paginas do Windows (standby list) com os archives
    `.Res00` e `.ResDt` do cliente (incluindo HD1..HD6, Game, Update_*) para
    que transicoes de mapa e carregamento de texturas ocorram sem stutter de
    I/O de disco. Zero modificacao dos arquivos: acesso estritamente READ-ONLY.

Input esperado:
    `targets/district-187/client-rebirth/Game/*.Res00` e `*.ResDt`.

Output gerado:
    - stdout: tabela de MB carregados por arquivo + tempo total.
    - `targets/district-187/data/texture_preload_status.json`: snapshot do
      ultimo preload (idempotente), consumido pelos launchers.

Estrategias (em ordem de preferencia no Windows):
    1. `PrefetchVirtualMemory` (Win8+): instrui o Memory Manager a trazer
       todas as paginas do arquivo para a standby list via mmap read-only.
    2. `mmap` + touch sequencial (1 byte / pagina) como fallback universal.
    3. Leitura sequencial crua (modo --warm --no-mmap) para casos em que
       mmap seja proibido (unidade de rede, antivirus).

Uso:
    python scripts/d187_texture_preloader.py --warm
    python scripts/d187_texture_preloader.py --warm --hd-only
    python scripts/d187_texture_preloader.py --status
    python scripts/d187_texture_preloader.py --warm --lock      # VirtualLock
"""
from __future__ import annotations

import argparse
import ctypes
import json
import mmap
import os
import platform
import sys
import time
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional

# UTF-8 para saida no Windows
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GAME_DIR = PROJECT_ROOT / "targets" / "district-187" / "client-rebirth" / "Game"
STATUS_FILE = PROJECT_ROOT / "targets" / "district-187" / "data" / "texture_preload_status.json"

PAGE_SIZE = 4096
ARCHIVE_SUFFIXES = (".Res00", ".ResDt")


# ----------------------------------------------------------------------------
# Win32 bindings (carregados sob demanda; nao-op fora do Windows)
# ----------------------------------------------------------------------------
class _Win32:
    """Lazy wrapper para kernel32 APIs usadas pelo preloader."""

    def __init__(self) -> None:
        self.available = platform.system() == "Windows"
        self.kernel32 = None
        self.has_prefetch = False
        self.has_virtuallock = False
        if not self.available:
            return
        try:
            self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        except OSError:
            self.available = False
            return

        # PrefetchVirtualMemory (Win8+)
        pfvm = getattr(self.kernel32, "PrefetchVirtualMemory", None)
        if pfvm is not None:
            class WIN32_MEMORY_RANGE_ENTRY(ctypes.Structure):
                _fields_ = [
                    ("VirtualAddress", ctypes.c_void_p),
                    ("NumberOfBytes", ctypes.c_size_t),
                ]
            self._MRE = WIN32_MEMORY_RANGE_ENTRY
            pfvm.argtypes = [
                wintypes.HANDLE,
                ctypes.c_ulong,
                ctypes.POINTER(WIN32_MEMORY_RANGE_ENTRY),
                ctypes.c_ulong,
            ]
            pfvm.restype = wintypes.BOOL
            self.PrefetchVirtualMemory = pfvm
            self.has_prefetch = True

        vlock = getattr(self.kernel32, "VirtualLock", None)
        vunlock = getattr(self.kernel32, "VirtualUnlock", None)
        if vlock is not None and vunlock is not None:
            vlock.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            vlock.restype = wintypes.BOOL
            vunlock.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            vunlock.restype = wintypes.BOOL
            self.VirtualLock = vlock
            self.VirtualUnlock = vunlock
            self.has_virtuallock = True

        gch = self.kernel32.GetCurrentProcess
        gch.restype = wintypes.HANDLE
        self._process_handle = gch()

    def prefetch(self, buf_addr: int, size: int) -> bool:
        if not self.has_prefetch:
            return False
        entry = self._MRE(ctypes.c_void_p(buf_addr), ctypes.c_size_t(size))
        ok = self.PrefetchVirtualMemory(self._process_handle, 1, ctypes.byref(entry), 0)
        return bool(ok)

    def lock(self, buf_addr: int, size: int) -> bool:
        if not self.has_virtuallock:
            return False
        return bool(self.VirtualLock(ctypes.c_void_p(buf_addr), ctypes.c_size_t(size)))


WIN32 = _Win32()


# ----------------------------------------------------------------------------
# Estruturas de resultado
# ----------------------------------------------------------------------------
@dataclass
class FileResult:
    path: str
    size_bytes: int
    mb: float
    seconds: float
    throughput_mbps: float
    strategy: str
    locked: bool = False
    error: Optional[str] = None


@dataclass
class PreloadSummary:
    timestamp: float
    host: str
    total_files: int
    total_mb: float
    total_seconds: float
    avg_throughput_mbps: float
    strategy_summary: str
    files: List[FileResult] = field(default_factory=list)


# ----------------------------------------------------------------------------
# Descoberta
# ----------------------------------------------------------------------------
def discover_archives(hd_only: bool = False, min_size_bytes: int = 1024 * 1024) -> List[Path]:
    """Lista archives validos (filtra stubs minusculos como CustomMod_PTBR)."""
    if not GAME_DIR.is_dir():
        raise FileNotFoundError(f"Diretorio Game nao encontrado: {GAME_DIR}")
    results: List[Path] = []
    for p in sorted(GAME_DIR.iterdir()):
        if not p.is_file():
            continue
        if p.suffix not in ARCHIVE_SUFFIXES:
            continue
        if hd_only and not p.stem.upper().startswith("HD"):
            continue
        try:
            if p.stat().st_size < min_size_bytes:
                continue
        except OSError:
            continue
        results.append(p)
    return results


# ----------------------------------------------------------------------------
# Estrategias de preload
# ----------------------------------------------------------------------------
def _warm_via_mmap(path: Path, lock: bool) -> FileResult:
    size = path.stat().st_size
    t0 = time.perf_counter()
    strategy = "mmap-touch"
    locked = False
    err: Optional[str] = None

    fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        mm = mmap.mmap(fd, length=0, access=mmap.ACCESS_READ)
        try:
            # Obter endereco base do mapeamento read-only. mmap em Python expoe
            # o buffer via protocolo buffer; ctypes.c_char.from_buffer exige
            # buffer gravavel, entao usamos a API Python/C diretamente.
            PyObject_GetBuffer = ctypes.pythonapi.PyObject_GetBuffer
            PyBuffer_Release = ctypes.pythonapi.PyBuffer_Release

            class Py_buffer(ctypes.Structure):
                _fields_ = [
                    ("buf", ctypes.c_void_p),
                    ("obj", ctypes.c_void_p),
                    ("len", ctypes.c_ssize_t),
                    ("itemsize", ctypes.c_ssize_t),
                    ("readonly", ctypes.c_int),
                    ("ndim", ctypes.c_int),
                    ("format", ctypes.c_char_p),
                    ("shape", ctypes.c_void_p),
                    ("strides", ctypes.c_void_p),
                    ("suboffsets", ctypes.c_void_p),
                    ("internal", ctypes.c_void_p),
                ]

            PyBUF_SIMPLE = 0
            pb = Py_buffer()
            if PyObject_GetBuffer(ctypes.py_object(mm), ctypes.byref(pb), PyBUF_SIMPLE) != 0:
                raise RuntimeError("PyObject_GetBuffer falhou")
            try:
                buf_addr = pb.buf or 0
                buf_len = int(pb.len) or size

                # 1) Tenta PrefetchVirtualMemory (preferencial)
                if WIN32.has_prefetch and buf_addr and WIN32.prefetch(buf_addr, buf_len):
                    strategy = "PrefetchVirtualMemory"
                else:
                    # 2) Fallback: toca 1 byte por pagina
                    mv = memoryview(mm)
                    acc = 0
                    for off in range(0, size, PAGE_SIZE):
                        acc ^= mv[off]
                    _ = acc  # evita otimizacao
                    strategy = "mmap-touch"

                # 3) VirtualLock opcional (requer privilegio SeLockMemory).
                if lock and WIN32.has_virtuallock and buf_addr:
                    locked = WIN32.lock(buf_addr, buf_len)
            finally:
                PyBuffer_Release(ctypes.byref(pb))
        finally:
            mm.close()
    finally:
        os.close(fd)

    dt = time.perf_counter() - t0
    mb = size / (1024 * 1024)
    thr = mb / dt if dt > 0 else 0.0
    return FileResult(
        path=str(path),
        size_bytes=size,
        mb=round(mb, 2),
        seconds=round(dt, 3),
        throughput_mbps=round(thr, 1),
        strategy=strategy,
        locked=locked,
        error=err,
    )


def _warm_via_read(path: Path) -> FileResult:
    size = path.stat().st_size
    t0 = time.perf_counter()
    chunk = 4 * 1024 * 1024
    total = 0
    err: Optional[str] = None
    try:
        with open(path, "rb", buffering=0) as f:
            while True:
                b = f.read(chunk)
                if not b:
                    break
                total += len(b)
    except OSError as e:
        err = str(e)
    dt = time.perf_counter() - t0
    mb = total / (1024 * 1024)
    thr = mb / dt if dt > 0 else 0.0
    return FileResult(
        path=str(path),
        size_bytes=size,
        mb=round(mb, 2),
        seconds=round(dt, 3),
        throughput_mbps=round(thr, 1),
        strategy="sequential-read",
        error=err,
    )


def warm_file(path: Path, use_mmap: bool, lock: bool) -> FileResult:
    try:
        if use_mmap:
            return _warm_via_mmap(path, lock=lock)
        return _warm_via_read(path)
    except Exception as e:  # pragma: no cover - diagnostico
        return FileResult(
            path=str(path),
            size_bytes=path.stat().st_size if path.exists() else 0,
            mb=0.0,
            seconds=0.0,
            throughput_mbps=0.0,
            strategy="error",
            error=f"{type(e).__name__}: {e}",
        )


# ----------------------------------------------------------------------------
# Comandos CLI
# ----------------------------------------------------------------------------
def cmd_warm(hd_only: bool, use_mmap: bool, lock: bool) -> int:
    archives = discover_archives(hd_only=hd_only)
    if not archives:
        print("[!] Nenhum archive encontrado para preload.")
        return 2

    print(f"[+] Preloader D187 - {len(archives)} archive(s) em {GAME_DIR}")
    print(
        f"    Win32: prefetch={WIN32.has_prefetch} virtuallock={WIN32.has_virtuallock}"
        f"  mmap={use_mmap}  lock={lock}"
    )
    print("-" * 78)

    results: List[FileResult] = []
    t_all = time.perf_counter()
    for p in archives:
        r = warm_file(p, use_mmap=use_mmap, lock=lock)
        results.append(r)
        tag = r.strategy if not r.error else f"ERR {r.error}"
        lock_tag = " [LOCKED]" if r.locked else ""
        print(
            f"  [{r.mb:>8.1f} MB] {p.name:<28} "
            f"{r.seconds:>6.2f}s  {r.throughput_mbps:>7.1f} MB/s  {tag}{lock_tag}"
        )
    total_mb = sum(r.mb for r in results)
    total_dt = time.perf_counter() - t_all
    avg_thr = total_mb / total_dt if total_dt > 0 else 0.0

    strategy_summary = (
        "PrefetchVirtualMemory"
        if WIN32.has_prefetch and use_mmap
        else ("mmap-touch" if use_mmap else "sequential-read")
    )

    print("-" * 78)
    print(
        f"[OK] Total: {total_mb:,.1f} MB em {total_dt:.2f}s "
        f"({avg_thr:,.1f} MB/s medios) via {strategy_summary}"
    )

    summary = PreloadSummary(
        timestamp=time.time(),
        host=platform.node(),
        total_files=len(results),
        total_mb=round(total_mb, 2),
        total_seconds=round(total_dt, 3),
        avg_throughput_mbps=round(avg_thr, 1),
        strategy_summary=strategy_summary,
        files=results,
    )
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(
        json.dumps(asdict(summary), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"[+] Status gravado em {STATUS_FILE.relative_to(PROJECT_ROOT)}")
    return 0


def cmd_status() -> int:
    if not STATUS_FILE.exists():
        print(f"[!] Nenhum preload registrado em {STATUS_FILE}. Rode --warm antes.")
        return 1
    data = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(data["timestamp"]))
    age = time.time() - data["timestamp"]
    print(f"[+] Ultimo preload: {ts} ({age/60:.1f} min atras)  host={data['host']}")
    print(
        f"    files={data['total_files']}  total={data['total_mb']:,.1f} MB  "
        f"{data['total_seconds']}s  avg={data['avg_throughput_mbps']} MB/s  "
        f"strategy={data['strategy_summary']}"
    )
    for f in data["files"]:
        name = Path(f["path"]).name
        err = f" ERR {f['error']}" if f.get("error") else ""
        print(
            f"    {f['mb']:>8.1f} MB  {name:<28} {f['strategy']:<24}"
            f" {f['throughput_mbps']:>7.1f} MB/s{err}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Pre-aquecer cache de archives .Res00/.ResDt do District 187.",
    )
    p.add_argument("--warm", action="store_true", help="Executa o preload (default).")
    p.add_argument("--status", action="store_true", help="Mostra o ultimo preload registrado.")
    p.add_argument("--hd-only", action="store_true", help="Carrega somente HD1..HD6.")
    p.add_argument(
        "--no-mmap",
        action="store_true",
        help="Nao usar mmap/PrefetchVirtualMemory; le sequencialmente em chunks.",
    )
    p.add_argument(
        "--lock",
        action="store_true",
        help="Tenta VirtualLock (requer privilegio SE_LOCK_MEMORY). Opcional.",
    )
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.status and not args.warm:
        return cmd_status()
    # default: warm
    return cmd_warm(
        hd_only=args.hd_only,
        use_mmap=not args.no_mmap,
        lock=args.lock,
    )


if __name__ == "__main__":
    sys.exit(main())
