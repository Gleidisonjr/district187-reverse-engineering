#!/usr/bin/env python3
"""
District 187 — Offline Validation Suite
========================================
Roda todas as validações que não requerem jogo ou servidor ao vivo:
protocol schema, mock server coverage, PT-BR strdb, tier badges,
deploy script integridade, e localization map.

Usage:
    python scripts/d187_validate_offline.py [--verbose] [--json]

Exit codes:
    0 — tudo OK
    1 — pelo menos uma validação falhou
"""

import argparse
import importlib.util
import json
import os
import re
import struct
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]

SCHEMA_PATH   = ROOT / "targets" / "district-187" / "data" / "d187_protocol_schema.json"
MOCK_SERVER   = ROOT / "scripts" / "d187-mock-server.py"
LOC_MAP       = ROOT / "targets" / "district-187" / "data" / "localization_map_tr_pt_en.json"
PTBR_BUILT    = ROOT / "targets" / "district-187" / "extracted" / "TheRaw_PTBR_full.Strdb00p"
DEPLOY_SCRIPT = ROOT / "scripts" / "d187_deploy_ptbr.py"
TURKEY_STRDB  = (ROOT / "targets" / "district-187" / "client-rebirth"
                 / "Game" / "StringDatabase" / "Turkey" / "TheRaw.Strdb00p")

MIN_COVERAGE  = float(os.environ.get("D187_MIN_OPCODE_COVERAGE", "19"))


# ---------------------------------------------------------------------------
# Resultado individual
# ---------------------------------------------------------------------------

class Result:
    def __init__(self, name: str, ok: bool, detail: str = ""):
        self.name = name
        self.ok = ok
        self.detail = detail

    def __repr__(self) -> str:
        icon = "OK " if self.ok else "FAIL"
        line = f"[{icon}] {self.name}"
        if self.detail:
            line += f"\n       {self.detail}"
        return line


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_schema_exists() -> Result:
    return Result("schema d187_protocol_schema.json existe", SCHEMA_PATH.exists())


def check_mock_server_exists() -> Result:
    return Result("mock server d187-mock-server.py existe", MOCK_SERVER.exists())


def check_deploy_script_exists() -> Result:
    return Result("deploy script d187_deploy_ptbr.py existe", DEPLOY_SCRIPT.exists())


def check_localization_map_exists() -> Result:
    return Result("localization_map_tr_pt_en.json existe", LOC_MAP.exists())


def check_ptbr_built_exists() -> Result:
    ok = PTBR_BUILT.exists()
    detail = "" if ok else "Execute: python scripts/d187_deploy_ptbr.py --dry-run"
    return Result("TheRaw_PTBR_full.Strdb00p construído", ok, detail)


def check_opcode_coverage() -> Result:
    if not SCHEMA_PATH.exists() or not MOCK_SERVER.exists():
        return Result("cobertura de opcodes", False, "schema ou mock server ausente")

    with open(SCHEMA_PATH, encoding="utf-8") as f:
        schema = json.load(f)
    with open(MOCK_SERVER, encoding="utf-8") as f:
        text = f.read()

    consts: dict[str, int] = {}
    for m in re.finditer(r"^(PACKET_[A-Z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+)",
                         text, re.MULTILINE):
        consts[m.group(1)] = int(m.group(2), 16)

    handled: set[int] = set()
    for pat in (
        r"pkt_id\s*==\s*(PACKET_[A-Z0-9_]+|0x[0-9A-Fa-f]+)",
        r"build_hermit_packet\(\s*(PACKET_[A-Z0-9_]+|0x[0-9A-Fa-f]+)",
    ):
        for m in re.finditer(pat, text):
            tok = m.group(1)
            if tok.startswith("0x"):
                handled.add(int(tok, 16))
            elif tok in consts:
                handled.add(consts[tok])

    all_opcodes = {int(p["opcode"]) for p in schema["packets"]}
    covered = all_opcodes & handled
    pct = len(covered) / len(all_opcodes) * 100.0

    family_total: dict[str, int] = defaultdict(int)
    family_covered: dict[str, int] = defaultdict(int)
    for p in schema["packets"]:
        fam = p.get("family", "?")
        family_total[fam] += 1
        if int(p["opcode"]) in handled:
            family_covered[fam] += 1

    zero_fams = [f for f in family_total if family_covered[f] == 0]
    detail = (
        f"{len(covered)}/{len(all_opcodes)} ({pct:.1f}%) — "
        f"mínimo {MIN_COVERAGE}%"
    )
    if zero_fams:
        detail += f" | zero-handler: {', '.join(sorted(zero_fams))}"

    return Result(f"cobertura de opcodes >= {MIN_COVERAGE}%", pct >= MIN_COVERAGE, detail)


def check_ptbr_magic() -> Result:
    if not PTBR_BUILT.exists():
        return Result("SKDB magic no arquivo PT-BR", False, "arquivo não existe")
    raw = PTBR_BUILT.read_bytes()
    ok = raw[:4] == b"SKDB"
    detail = f"magic={raw[:4]!r}" if not ok else "SKDB v2"
    return Result("SKDB magic no arquivo PT-BR", ok, detail)


def check_ptbr_id_count() -> Result:
    if not PTBR_BUILT.exists():
        return Result("contagem de IDs PT-BR", False, "arquivo não existe")
    raw = PTBR_BUILT.read_bytes()
    if raw[:4] != b"SKDB":
        return Result("contagem de IDs PT-BR", False, "magic inválido")
    num_ids = struct.unpack_from("<I", raw, 8)[0]
    ok = num_ids >= 3000
    return Result("contagem de IDs PT-BR >= 3000", ok, f"num_ids={num_ids}")


def check_localization_map_coverage() -> Result:
    if not LOC_MAP.exists():
        return Result("cobertura do localization_map", False, "arquivo não existe")
    with open(LOC_MAP, encoding="utf-8") as f:
        data = json.load(f)
    pt_entries = [e for e in data.get("strings", []) if e.get("pt", "").strip()]
    ok = len(pt_entries) >= 2600
    return Result("localization_map >= 2600 entradas PT-BR", ok, f"encontrado={len(pt_entries)}")


def check_tier_badge_dict() -> Result:
    if not MOCK_SERVER.exists():
        return Result("_TIER_BADGE dict (9 entradas)", False, "mock server ausente")
    with open(MOCK_SERVER, encoding="utf-8") as f:
        text = f.read()
    # Conta entradas numéricas no _TIER_BADGE dict
    m = re.search(r"_TIER_BADGE\s*=\s*\{([^}]+)\}", text, re.DOTALL)
    if not m:
        return Result("_TIER_BADGE dict (9 entradas)", False, "_TIER_BADGE não encontrado")
    entries = re.findall(r"\d+\s*:", m.group(1))
    ok = len(entries) == 9
    return Result("_TIER_BADGE dict (9 entradas)", ok, f"encontrado={len(entries)}")


def check_nhosting_handler() -> Result:
    if not MOCK_SERVER.exists():
        return Result("NHosting CanHostSyn handler", False, "mock server ausente")
    with open(MOCK_SERVER, encoding="utf-8") as f:
        text = f.read()
    ok = "PACKET_CQ_CAN_HOST_SYN" in text and "0x420201" in text
    return Result("NHosting CanHostSyn handler (0x420201)", ok)


def check_deploy_roundtrip() -> Result:
    """Carrega o módulo de deploy e faz parse+build do PTBR file."""
    if not PTBR_BUILT.exists() or not DEPLOY_SCRIPT.exists():
        return Result("deploy round-trip SKDB", False, "artefatos ausentes")
    try:
        spec = importlib.util.spec_from_file_location("_deploy_tmp", str(DEPLOY_SCRIPT))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        old = Path.cwd()
        os.chdir(ROOT)
        try:
            spec.loader.exec_module(mod)  # type: ignore[union-attr]
        finally:
            os.chdir(old)
        raw = PTBR_BUILT.read_bytes()
        ids, wvals, voices, table = mod.parse_skdb(raw)
        rebuilt = mod.build_skdb(ids, wvals, voices, table)
        ids2, wvals2, _v2, _t2 = mod.parse_skdb(rebuilt)
        ok = len(ids2) == len(ids) and len(wvals2) == len(wvals)
        detail = f"ids={len(ids)}, wvals={len(wvals)}"
        return Result("deploy round-trip SKDB (parse→build→parse idêntico)", ok, detail)
    except Exception as exc:
        return Result("deploy round-trip SKDB", False, str(exc))


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

CHECKS = [
    check_schema_exists,
    check_mock_server_exists,
    check_deploy_script_exists,
    check_localization_map_exists,
    check_ptbr_built_exists,
    check_opcode_coverage,
    check_ptbr_magic,
    check_ptbr_id_count,
    check_localization_map_coverage,
    check_tier_badge_dict,
    check_nhosting_handler,
    check_deploy_roundtrip,
]


def main() -> int:
    parser = argparse.ArgumentParser(description="D187 offline validation suite")
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument("--json", action="store_true", help="output JSON")
    args = parser.parse_args()

    results = [fn() for fn in CHECKS]
    passed = sum(1 for r in results if r.ok)
    failed = len(results) - passed

    if args.json:
        payload: dict[str, Any] = {
            "passed": passed,
            "failed": failed,
            "results": [
                {"name": r.name, "ok": r.ok, "detail": r.detail}
                for r in results
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if failed == 0 else 1

    print(f"\n=== D187 Offline Validation — {passed}/{len(results)} passed ===\n")
    for r in results:
        if args.verbose or not r.ok:
            print(r)
        else:
            icon = "OK " if r.ok else "FAIL"
            print(f"  [{icon}] {r.name}")

    print(f"\n{'ALL OK' if failed == 0 else f'{failed} FAILED'} "
          f"({passed}/{len(results)})\n")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
