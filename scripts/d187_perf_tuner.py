"""D187 Perf Tuner - Process priority & CPU affinity optimizer for TheRaw.exe.

Finalidade
----------
Em CPUs modernas (Intel 12th+ com P/E-cores, AMD Ryzen com CCD/CCX), o Windows
costuma migrar threads do jogo entre P-cores e E-cores, o que gera frame drops
e stutter em motores single-thread-dominantes como o LithTech Jupiter EX usado
pelo District 187. Este tuner:

  1. Detecta a topologia da CPU (P-cores vs E-cores, SMT, cache LLC, grupos).
  2. Eleva a prioridade do processo para HIGH e aplica I/O + Page priority HIGH
     via ``NtSetInformationProcess`` (classes ``ProcessIoPriority`` = 22 e
     ``ProcessPagePriority`` = 39).
  3. Fixa a afinidade de CPU apenas nos P-cores (Intel hibrido) ou em todos os
     cores fisicos em CPUs homogeneas (AMD / Intel pre-Alder Lake).
  4. Opcionalmente faz watchdog e reaplica se o Windows resetar.

Uso
---
    python scripts/d187_perf_tuner.py detect
    python scripts/d187_perf_tuner.py tune --launch
    python scripts/d187_perf_tuner.py tune --attach <PID>
    python scripts/d187_perf_tuner.py tune --revert [--attach <PID>]
    python scripts/d187_perf_tuner.py tune --launch --watch 5

Integracao manual com launchers existentes (NAO alterado por este script):

    # Em um terminal separado, DEPOIS de iniciar TheRaw.exe pelo launcher
    # oficial (D187_Launcher.bat ou launch_game.bat):
    python scripts/d187_perf_tuner.py tune --attach-by-name TheRaw.exe --watch 5

Referencias Win32
-----------------
* ``SetPriorityClass`` / ``GetPriorityClass`` (kernel32)
* ``SetProcessAffinityMask`` / ``GetProcessAffinityMask`` (kernel32)
* ``GetLogicalProcessorInformationEx`` (kernel32) - topologia P/E-cores
* ``NtSetInformationProcess`` com ``PROCESS_INFORMATION_CLASS``
  - ``ProcessIoPriority = 22``
  - ``ProcessPagePriority = 39``
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

try:
    import psutil
except ImportError:  # pragma: no cover
    print("[perf-tuner] psutil nao instalado. pip install psutil", file=sys.stderr)
    raise

# ---------------------------------------------------------------------------
# Win32 constants
# ---------------------------------------------------------------------------

HIGH_PRIORITY_CLASS = 0x00000080
NORMAL_PRIORITY_CLASS = 0x00000020
ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SET_INFORMATION = 0x0200
PROCESS_SET_QUOTA = 0x0100
PROCESS_ALL_ACCESS = 0x1F0FFF

# NtSetInformationProcess classes
PROCESS_IO_PRIORITY = 22
PROCESS_PAGE_PRIORITY = 39

# IO priority hints
IO_PRIORITY_VERY_LOW = 0
IO_PRIORITY_LOW = 1
IO_PRIORITY_NORMAL = 2
IO_PRIORITY_HIGH = 3  # reservado - normalmente so sistema usa

# Page priority
MEMORY_PRIORITY_VERY_LOW = 1
MEMORY_PRIORITY_LOW = 2
MEMORY_PRIORITY_MEDIUM = 3
MEMORY_PRIORITY_BELOW_NORMAL = 4
MEMORY_PRIORITY_NORMAL = 5

# GetLogicalProcessorInformationEx relationship types
RelationProcessorCore = 0
RelationCache = 2
RelationProcessorPackage = 3
RelationAll = 0xFFFF

# LOGICAL_PROCESSOR_INFORMATION Ex flags / EfficiencyClass
LTP_PC_SMT = 0x1  # core has SMT (hyperthreading)

# ---------------------------------------------------------------------------
# Win32 structures (dynamic size - parsed manually)
# ---------------------------------------------------------------------------


class GROUP_AFFINITY(ctypes.Structure):
    _fields_ = [
        ("Mask", ctypes.c_size_t),
        ("Group", wt.WORD),
        ("Reserved", wt.WORD * 3),
    ]


# ---------------------------------------------------------------------------
# DLL handles
# ---------------------------------------------------------------------------

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll", use_last_error=True)

kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.SetPriorityClass.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.SetPriorityClass.restype = wt.BOOL
kernel32.GetPriorityClass.argtypes = [wt.HANDLE]
kernel32.GetPriorityClass.restype = wt.DWORD
kernel32.SetProcessAffinityMask.argtypes = [wt.HANDLE, ctypes.c_size_t]
kernel32.SetProcessAffinityMask.restype = wt.BOOL
kernel32.GetProcessAffinityMask.argtypes = [
    wt.HANDLE,
    ctypes.POINTER(ctypes.c_size_t),
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.GetProcessAffinityMask.restype = wt.BOOL
kernel32.GetLogicalProcessorInformationEx.argtypes = [
    wt.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(wt.DWORD),
]
kernel32.GetLogicalProcessorInformationEx.restype = wt.BOOL

# NtSetInformationProcess(HANDLE, PROCESSINFOCLASS, PVOID, ULONG) -> NTSTATUS
ntdll.NtSetInformationProcess.argtypes = [
    wt.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wt.ULONG,
]
ntdll.NtSetInformationProcess.restype = ctypes.c_long

# CreateProcessW for --launch
kernel32.CreateProcessW.argtypes = [
    wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
    wt.BOOL, wt.DWORD, ctypes.c_void_p, wt.LPCWSTR,
    ctypes.c_void_p, ctypes.c_void_p,
]
kernel32.CreateProcessW.restype = wt.BOOL


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass
class CoreInfo:
    core_index: int
    logical_cpus: list[int]
    efficiency_class: int  # 0 = E-core, >0 = P-core (Intel hybrid); AMD: todos iguais
    has_smt: bool


@dataclass
class CpuTopology:
    vendor: str
    brand: str
    logical_count: int
    physical_count: int
    cores: list[CoreInfo] = field(default_factory=list)
    is_hybrid: bool = False
    p_core_logical: list[int] = field(default_factory=list)
    e_core_logical: list[int] = field(default_factory=list)
    recommended_affinity_mask: int = 0
    recommended_affinity_desc: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Topology detection via GetLogicalProcessorInformationEx
# ---------------------------------------------------------------------------


def _query_logical_processor_info_ex() -> bytes:
    length = wt.DWORD(0)
    kernel32.GetLogicalProcessorInformationEx(RelationProcessorCore, None, ctypes.byref(length))
    buf = (ctypes.c_byte * length.value)()
    ok = kernel32.GetLogicalProcessorInformationEx(
        RelationProcessorCore, buf, ctypes.byref(length)
    )
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    return bytes(buf)


def _parse_processor_cores(raw: bytes) -> list[CoreInfo]:
    """Faz parse manual do SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX (Core relation).

    Layout (Core):
      LOGICAL_PROCESSOR_RELATIONSHIP Relationship   (DWORD, 4)
      DWORD                           Size           (4)
      // PROCESSOR_RELATIONSHIP
      BYTE  Flags            (LTP_PC_SMT se SMT)
      BYTE  EfficiencyClass  (0 = E-core em hybrid; nos homogeneos todos iguais)
      BYTE  Reserved[20]
      WORD  GroupCount       (normalmente 1)
      GROUP_AFFINITY GroupMask[GroupCount]
          size_t Mask
          WORD   Group
          WORD   Reserved[3]
    """
    cores: list[CoreInfo] = []
    offset = 0
    core_idx = 0
    while offset < len(raw):
        if offset + 8 > len(raw):
            break
        relationship = int.from_bytes(raw[offset : offset + 4], "little")
        size = int.from_bytes(raw[offset + 4 : offset + 8], "little")
        if size <= 0 or offset + size > len(raw):
            break
        body = raw[offset + 8 : offset + size]
        if relationship == RelationProcessorCore and len(body) >= 24:
            flags = body[0]
            eff_class = body[1]
            group_count = int.from_bytes(body[22:24], "little")
            logical_cpus: list[int] = []
            ga_off = 24
            # GROUP_AFFINITY: size_t Mask (8 em x64) + WORD Group + WORD[3] reserved
            # Em Windows x64 size_t = 8, com padding de 8 bytes (alinhamento),
            # cada GROUP_AFFINITY ocupa 16 bytes.
            ga_size = ctypes.sizeof(GROUP_AFFINITY)
            for g in range(group_count):
                base = ga_off + g * ga_size
                if base + ga_size > len(body):
                    break
                mask = int.from_bytes(body[base : base + ctypes.sizeof(ctypes.c_size_t)], "little")
                group = int.from_bytes(
                    body[base + ctypes.sizeof(ctypes.c_size_t) : base + ctypes.sizeof(ctypes.c_size_t) + 2],
                    "little",
                )
                # converter mask -> lista de indices globais (assumindo um grupo so, caso comum)
                for bit in range(ctypes.sizeof(ctypes.c_size_t) * 8):
                    if mask & (1 << bit):
                        logical_cpus.append(bit + group * 64)
            cores.append(
                CoreInfo(
                    core_index=core_idx,
                    logical_cpus=logical_cpus,
                    efficiency_class=eff_class,
                    has_smt=bool(flags & LTP_PC_SMT),
                )
            )
            core_idx += 1
        offset += size
    return cores


def _get_cpu_brand() -> tuple[str, str]:
    import platform
    import subprocess

    vendor = platform.processor() or "Unknown"
    brand = vendor
    try:
        # wmic esta deprecated mas ainda funciona; alternativa: Get-CimInstance
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)"],
            stderr=subprocess.DEVNULL, timeout=5, text=True,
        ).strip()
        if out:
            brand = out
    except Exception:
        pass
    v = "AMD" if "AMD" in brand.upper() or "RYZEN" in brand.upper() else (
        "Intel" if "INTEL" in brand.upper() else "Unknown"
    )
    return v, brand


def detect_topology() -> CpuTopology:
    raw = _query_logical_processor_info_ex()
    cores = _parse_processor_cores(raw)
    vendor, brand = _get_cpu_brand()
    logical = os.cpu_count() or sum(len(c.logical_cpus) for c in cores)
    physical = len(cores)

    eff_classes = {c.efficiency_class for c in cores}
    is_hybrid = len(eff_classes) > 1

    p_core_logical: list[int] = []
    e_core_logical: list[int] = []
    if is_hybrid:
        max_eff = max(eff_classes)
        for c in cores:
            if c.efficiency_class == max_eff:
                p_core_logical.extend(c.logical_cpus)
            else:
                e_core_logical.extend(c.logical_cpus)
    else:
        # homogeneo: tratar todos como P-cores (AMD / Intel pre-Alder Lake)
        for c in cores:
            p_core_logical.extend(c.logical_cpus)

    mask = 0
    for lp in p_core_logical:
        mask |= 1 << lp

    desc = (
        f"P-cores ({len(p_core_logical)} logical): {p_core_logical}"
        if is_hybrid
        else f"Todos os cores fisicos ({len(p_core_logical)} logical): {p_core_logical}"
    )

    return CpuTopology(
        vendor=vendor,
        brand=brand,
        logical_count=logical,
        physical_count=physical,
        cores=cores,
        is_hybrid=is_hybrid,
        p_core_logical=sorted(p_core_logical),
        e_core_logical=sorted(e_core_logical),
        recommended_affinity_mask=mask,
        recommended_affinity_desc=desc,
    )


# ---------------------------------------------------------------------------
# Tuning primitives
# ---------------------------------------------------------------------------


def _open_process(pid: int, access: int = PROCESS_ALL_ACCESS) -> wt.HANDLE:
    h = kernel32.OpenProcess(access, False, pid)
    if not h:
        err = ctypes.get_last_error()
        raise OSError(
            f"OpenProcess({pid}) falhou (err {err}). "
            "Rode como Administrador se o jogo foi iniciado elevado."
        )
    return h


def _nt_set(handle: wt.HANDLE, info_class: int, value: int) -> int:
    val = ctypes.c_ulong(value)
    status = ntdll.NtSetInformationProcess(handle, info_class, ctypes.byref(val), 4)
    return status


def set_priority_high(pid: int) -> dict:
    h = _open_process(pid)
    try:
        prev = kernel32.GetPriorityClass(h)
        ok = kernel32.SetPriorityClass(h, HIGH_PRIORITY_CLASS)
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        return {"previous": hex(prev), "new": hex(HIGH_PRIORITY_CLASS)}
    finally:
        kernel32.CloseHandle(h)


def set_affinity(pid: int, mask: int) -> dict:
    h = _open_process(pid)
    try:
        prev = ctypes.c_size_t(0)
        sysmask = ctypes.c_size_t(0)
        kernel32.GetProcessAffinityMask(h, ctypes.byref(prev), ctypes.byref(sysmask))
        ok = kernel32.SetProcessAffinityMask(h, ctypes.c_size_t(mask))
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        return {
            "previous": hex(prev.value),
            "new": hex(mask),
            "system_mask": hex(sysmask.value),
        }
    finally:
        kernel32.CloseHandle(h)


def set_io_priority_high(pid: int) -> dict:
    """ProcessIoPriority: tenta 3 (HIGH) com fallback para 2 (NORMAL).

    Valores validos para user-mode normalmente sao 0..2. Alguns builds aceitam 3
    somente para contas com SeIncreaseBasePriorityPrivilege. Caimos para 2 se
    o kernel rejeitar.
    """
    h = _open_process(pid)
    try:
        for value, label in ((3, "HIGH"), (2, "NORMAL")):
            status = _nt_set(h, PROCESS_IO_PRIORITY, value)
            if status == 0:
                return {"io_priority": label, "value": value, "ntstatus": hex(status)}
        return {"io_priority": "FAILED", "value": None, "ntstatus": hex(status)}
    finally:
        kernel32.CloseHandle(h)


def set_page_priority_normal(pid: int) -> dict:
    """ProcessPagePriority: NORMAL (5) e o maximo para user-mode."""
    h = _open_process(pid)
    try:
        status = _nt_set(h, PROCESS_PAGE_PRIORITY, MEMORY_PRIORITY_NORMAL)
        if status == 0:
            return {"page_priority": "NORMAL", "value": MEMORY_PRIORITY_NORMAL}
        return {"page_priority": "FAILED", "ntstatus": hex(status)}
    finally:
        kernel32.CloseHandle(h)


def revert_priority(pid: int) -> dict:
    h = _open_process(pid)
    try:
        ok = kernel32.SetPriorityClass(h, NORMAL_PRIORITY_CLASS)
        sysmask = ctypes.c_size_t(0)
        prev = ctypes.c_size_t(0)
        kernel32.GetProcessAffinityMask(h, ctypes.byref(prev), ctypes.byref(sysmask))
        kernel32.SetProcessAffinityMask(h, sysmask)
        return {
            "priority": "NORMAL" if ok else "FAILED",
            "affinity_mask": hex(sysmask.value),
        }
    finally:
        kernel32.CloseHandle(h)


# ---------------------------------------------------------------------------
# High-level actions
# ---------------------------------------------------------------------------


def tune_pid(pid: int, topo: CpuTopology, verbose: bool = True) -> dict:
    report: dict = {"pid": pid}
    try:
        report["priority"] = set_priority_high(pid)
    except Exception as e:
        report["priority_error"] = str(e)
    try:
        report["affinity"] = set_affinity(pid, topo.recommended_affinity_mask)
    except Exception as e:
        report["affinity_error"] = str(e)
    try:
        report["io"] = set_io_priority_high(pid)
    except Exception as e:
        report["io_error"] = str(e)
    try:
        report["page"] = set_page_priority_normal(pid)
    except Exception as e:
        report["page_error"] = str(e)
    if verbose:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def find_pids_by_name(name: str) -> list[int]:
    name_lower = name.lower()
    pids = []
    for p in psutil.process_iter(attrs=["pid", "name"]):
        try:
            n = (p.info.get("name") or "").lower()
            if n == name_lower:
                pids.append(p.info["pid"])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return pids


def launch_and_tune(exe_path: Path, topo: CpuTopology, args: str = "") -> dict:
    """Usa psutil para lancar e imediatamente aplicar tuning."""
    if not exe_path.exists():
        raise FileNotFoundError(exe_path)
    workdir = exe_path.parent
    cmd = [str(exe_path)]
    if args:
        cmd.extend(args.split())
    proc = psutil.Popen(cmd, cwd=str(workdir))
    # pequena espera para que o processo inicialize
    time.sleep(0.5)
    return tune_pid(proc.pid, topo)


def watch_loop(pid: int, topo: CpuTopology, interval: float) -> None:
    print(f"[watch] monitorando PID {pid} a cada {interval}s (Ctrl+C para sair)")
    while True:
        if not psutil.pid_exists(pid):
            print(f"[watch] PID {pid} saiu. Encerrando.")
            return
        try:
            # verifica desvio de afinidade
            h = _open_process(pid, PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SET_INFORMATION)
            cur = ctypes.c_size_t(0)
            sysmask = ctypes.c_size_t(0)
            kernel32.GetProcessAffinityMask(h, ctypes.byref(cur), ctypes.byref(sysmask))
            prio = kernel32.GetPriorityClass(h)
            kernel32.CloseHandle(h)
            needs_retune = (
                cur.value != topo.recommended_affinity_mask
                or prio != HIGH_PRIORITY_CLASS
            )
            if needs_retune:
                print(
                    f"[watch] reaplicando (prio={hex(prio)} affinity={hex(cur.value)} "
                    f"esperado={hex(topo.recommended_affinity_mask)})"
                )
                tune_pid(pid, topo, verbose=False)
        except Exception as e:
            print(f"[watch] erro: {e}")
        time.sleep(interval)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


DEFAULT_EXE = Path(
    r"C:\Users\dopamine\Desktop\Projetos\Reverse Engineering"
    r"\targets\district-187\client-rebirth\TheRaw.exe"
)
DEFAULT_PROCESS_NAME = "TheRaw.exe"


def cmd_detect(_: argparse.Namespace) -> int:
    topo = detect_topology()
    print(topo.to_json())
    return 0


def cmd_tune(ns: argparse.Namespace) -> int:
    topo = detect_topology()
    if ns.revert:
        pid = ns.attach or (find_pids_by_name(ns.attach_by_name or DEFAULT_PROCESS_NAME) or [None])[0]
        if pid is None:
            print("[revert] nenhum PID encontrado")
            return 2
        print(json.dumps(revert_priority(pid), indent=2))
        return 0

    pids: list[int] = []
    if ns.launch:
        exe = Path(ns.exe) if ns.exe else DEFAULT_EXE
        rep = launch_and_tune(exe, topo, args=ns.exe_args or "")
        pids.append(rep["pid"])
    elif ns.attach:
        tune_pid(ns.attach, topo)
        pids.append(ns.attach)
    elif ns.attach_by_name:
        found = find_pids_by_name(ns.attach_by_name)
        if not found:
            print(f"[tune] nenhum processo '{ns.attach_by_name}' encontrado")
            return 2
        for pid in found:
            tune_pid(pid, topo)
        pids.extend(found)
    else:
        found = find_pids_by_name(DEFAULT_PROCESS_NAME)
        if not found:
            print(
                f"[tune] nenhum '{DEFAULT_PROCESS_NAME}' rodando. "
                "Use --launch, --attach <PID> ou --attach-by-name <nome>."
            )
            return 2
        for pid in found:
            tune_pid(pid, topo)
        pids.extend(found)

    if ns.watch and pids:
        try:
            watch_loop(pids[0], topo, float(ns.watch))
        except KeyboardInterrupt:
            print("[watch] interrompido")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="d187_perf_tuner",
        description="Ajusta prioridade e afinidade de CPU do TheRaw.exe "
        "(P-cores apenas, HIGH priority, I/O HIGH, Page NORMAL).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("detect", help="Imprime topologia da CPU em JSON")

    t = sub.add_parser("tune", help="Aplica tuning em processo novo ou existente")
    g = t.add_mutually_exclusive_group()
    g.add_argument("--launch", action="store_true", help="Lanca TheRaw.exe e aplica tuning")
    g.add_argument("--attach", type=int, metavar="PID", help="Attacha por PID")
    g.add_argument("--attach-by-name", metavar="NAME", help="Attacha por nome de processo")
    t.add_argument("--exe", help="Caminho customizado de TheRaw.exe (--launch)")
    t.add_argument("--exe-args", help="Args extras para TheRaw.exe (--launch)")
    t.add_argument("--watch", type=float, metavar="SEC",
                   help="Loop de reaplicacao se Windows resetar (intervalo em segundos)")
    t.add_argument("--revert", action="store_true",
                   help="Devolve prioridade NORMAL e afinidade cheia")
    return p


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(list(argv) if argv is not None else None)
    if ns.cmd == "detect":
        return cmd_detect(ns)
    if ns.cmd == "tune":
        return cmd_tune(ns)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
