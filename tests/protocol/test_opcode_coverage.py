"""Cobertura de opcodes: schema (326 opcodes) vs handlers no mock server.

Cruza `d187_protocol_schema.json` contra os `elif pkt_id == ...` em
`scripts/d187-mock-server.py`. Falha se a cobertura global cair abaixo de
`MIN_COVERAGE_PERCENT` e imprime o detalhamento por familia (quem esta
coberto, quem ainda nao tem handler).
"""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from typing import Dict, Set

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCHEMA_PATH = os.path.join(
    ROOT, "targets", "district-187", "data", "d187_protocol_schema.json"
)
MOCK_SERVER = os.path.join(ROOT, "scripts", "d187-mock-server.py")

# Limite aceitavel (parametrizavel via env var em CI).
# Baseline atual observada: ~8.6% (28/326). Falhar abaixo desse piso
# sinaliza regressao (perdemos handlers). Para ELEVAR a meta ao longo
# do tempo, use D187_MIN_OPCODE_COVERAGE=XX no CI.
MIN_COVERAGE_PERCENT = float(os.environ.get("D187_MIN_OPCODE_COVERAGE", "8"))

pytestmark = pytest.mark.protocol


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_schema() -> Dict:
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_handlers() -> Set[int]:
    """Extrai opcodes cobertos no mock server via duas fontes:

    1. ``pkt_id == PACKET_X / 0xXXX`` — handlers CQ_ (client→server).
    2. ``build_hermit_packet(PACKET_X, ...)`` — SN_ server-push emitidos
       ativamente (ex: NAchivement, NHosting SN_* side), que nunca aparecem
       em ``pkt_id ==`` porque o server os envia sem trigger de cliente.
    """
    with open(MOCK_SERVER, "r", encoding="utf-8") as f:
        text = f.read()

    consts: Dict[str, int] = {}
    for m in re.finditer(r"^(PACKET_[A-Z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+)",
                         text, re.MULTILINE):
        consts[m.group(1)] = int(m.group(2), 16)

    handled: Set[int] = set()

    # Source 1: pkt_id == ... (CQ_ / client-originated handlers)
    for m in re.finditer(
        r"pkt_id\s*==\s*(PACKET_[A-Z0-9_]+|0x[0-9A-Fa-f]+)", text
    ):
        tok = m.group(1)
        if tok.startswith("0x"):
            handled.add(int(tok, 16))
        elif tok in consts:
            handled.add(consts[tok])

    # Source 2: build_hermit_packet(PACKET_X, ...) — SN_ server-push emissions
    for m in re.finditer(
        r"build_hermit_packet\(\s*(PACKET_[A-Z0-9_]+|0x[0-9A-Fa-f]+)", text
    ):
        tok = m.group(1)
        if tok.startswith("0x"):
            handled.add(int(tok, 16))
        elif tok in consts:
            handled.add(consts[tok])

    # Source 3: resp_pkt_id = PACKET_X — login-family SA_ set via variable before
    # build_login_success_response(resp_pkt_id, ...) so static regex can't see the opcode
    # inside the builder call; capture the assignment instead.
    for m in re.finditer(r"resp_pkt_id\s*=\s*(PACKET_[A-Z0-9_]+)", text):
        tok = m.group(1)
        if tok in consts:
            handled.add(consts[tok])

    # Source 4: resp_op / ack_op = PACKET_X — shop/equip/team handlers that pick the
    # response opcode via a local variable then call build_hermit_packet(resp_op, ...)
    for m in re.finditer(r"(?:resp_op|ack_op)\s*=\s*(PACKET_[A-Z0-9_]+)", text):
        tok = m.group(1)
        if tok in consts:
            handled.add(consts[tok])

    return handled


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_schema_file_exists():
    assert os.path.exists(SCHEMA_PATH), (
        f"schema nao encontrado em {SCHEMA_PATH}"
    )


def test_mock_server_file_exists():
    assert os.path.exists(MOCK_SERVER), (
        f"mock server nao encontrado em {MOCK_SERVER}"
    )


def test_opcode_coverage_vs_handlers(capsys):
    schema = _load_schema()
    handlers = _load_handlers()
    all_opcodes = {int(p["opcode"]) for p in schema["packets"]}

    covered = all_opcodes & handlers
    uncovered = all_opcodes - handlers
    pct = (len(covered) / len(all_opcodes)) * 100.0

    # Relatorio por familia
    family_total: Dict[str, int] = defaultdict(int)
    family_covered: Dict[str, int] = defaultdict(int)
    family_uncovered_names: Dict[str, list] = defaultdict(list)
    for p in schema["packets"]:
        fam = p.get("family", "?")
        family_total[fam] += 1
        if int(p["opcode"]) in handlers:
            family_covered[fam] += 1
        else:
            family_uncovered_names[fam].append(p.get("name", f"0x{p['opcode']:06X}"))

    # Imprime relatorio para debugging e para servir de evidencia em CI.
    lines = []
    lines.append(f"\n[COVERAGE] {len(covered)}/{len(all_opcodes)} opcodes "
                 f"({pct:.2f}%) -- minimum required: {MIN_COVERAGE_PERCENT:.1f}%")
    lines.append("")
    lines.append(f"{'Familia':<22} {'Total':>6} {'Coberto':>8} "
                 f"{'Cobertura':>10}")
    lines.append("-" * 50)
    for fam in sorted(family_total.keys()):
        tot = family_total[fam]
        cov = family_covered[fam]
        fpct = (cov / tot * 100.0) if tot else 0.0
        lines.append(f"{fam:<22} {tot:>6d} {cov:>8d} {fpct:>9.1f}%")
    lines.append("")
    zero_fams = [fam for fam, tot in family_total.items()
                 if family_covered[fam] == 0]
    if zero_fams:
        lines.append(f"[ZERO-HANDLER] {len(zero_fams)} familia(s) com 0% "
                     f"de cobertura: {', '.join(sorted(zero_fams))}")
    print("\n".join(lines))

    assert pct >= MIN_COVERAGE_PERCENT, (
        f"cobertura de opcodes {pct:.2f}% < minimo {MIN_COVERAGE_PERCENT}%. "
        f"opcodes sem handler: {len(uncovered)}"
    )


def test_report_zero_coverage_families(capsys):
    """Nao falha: so imprime quais familias ainda nao tem UM unico handler.
    Serve como baseline para o Agent B / backlog."""
    schema = _load_schema()
    handlers = _load_handlers()
    family_counts: Dict[str, int] = defaultdict(int)
    family_handled: Dict[str, int] = defaultdict(int)
    for p in schema["packets"]:
        fam = p.get("family", "?")
        family_counts[fam] += 1
        if int(p["opcode"]) in handlers:
            family_handled[fam] += 1
    zero = [fam for fam in family_counts
            if family_handled[fam] == 0]
    partial = [(fam, family_handled[fam], family_counts[fam])
               for fam in family_counts
               if 0 < family_handled[fam] < family_counts[fam]]
    print("\n[ZERO-HANDLER FAMILIES]")
    for fam in sorted(zero):
        print(f"  * {fam:<22} ({family_counts[fam]} opcodes, "
              f"0% cobertura)")
    print("\n[PARTIAL FAMILIES]")
    for fam, cov, tot in sorted(partial, key=lambda t: -t[2]):
        print(f"  - {fam:<22} {cov}/{tot} ({cov/tot*100:.1f}%)")
    # Sempre passa; o teste de coverage acima e o que falha.
    assert isinstance(zero, list)


def test_handler_opcodes_exist_in_schema(capsys):
    """Opcodes referenciados por handlers no mock server que NAO existem
    no schema de 326 opcodes. Esses sao normalmente:
      - meta opcodes (handshake, apex)
      - opcodes descobertos pos-schema que ainda nao foram incorporados
        no regenerador do schema

    O teste nao falha para strays conhecidos, apenas reporta."""
    schema = _load_schema()
    handlers = _load_handlers()
    all_opcodes = {int(p["opcode"]) for p in schema["packets"]}

    # Opcodes "meta" validos que nao sao pacotes de jogo (handshake/apex/
    # keepalive) ficam fora do schema de 326 e sao permitidos.
    meta_allow = {
        0x20080, 0x20081, 0x20082, 0x20083, 0x20084, 0x20090, 0x200A0,
        0x5A0101, 0x5A0102,
    }
    # Opcodes descobertos POS-schema (Fases 16-18), ainda nao reintegrados
    # ao gerador (map_district187_protocol.py). Lista rastreada em
    # notes/d187-inventory-protocol-loadout-sync-and-26-map-matrix.md
    known_post_schema = {
        0x210114,  # CQ_EquipSlot
        0x220103,  # SN_GroupList alias
        0x220314,  # CQ_TeamSwap
        0x222213,  # NMatchup extension
        0x220413,  # CQ_UserRecord (M22 UserRecord overlay — Fase 20)
        0x380102,  # CQ_GM_Logout (M24 GM Inspector — Fase 20)
        # M19 Invite (Fase 21)
        0x221101,  # CQ_InviteUserList
        0x221111,  # CQ_Together (accept invite)
        # M22 NickChange (Fase 21)
        0x24A001,  # CQ_ChangeNickName
        # M23 CharCreate (Fase 21)
        0x21A001,  # CQ_CreateUser
        # SA_ response opcodes emitidos pelo server (não estão no schema de 326
        # porque o schema lista apenas os pacotes do sentido client→server)
        0x420202,  # SA_CanHostSyn (NHosting response)
        0x24A002,  # SA_ChangeNickName response
        0x320222,  # SA/SN NMessanger response (adicional)
        0x380101,  # SA_GM_Login (NInsperctor)
        0x380103,  # SA_GM_AllNotify (NInsperctor)
        0x380201,  # SA_GM_Kick / SA_InspectorResult
        0x220315,  # SA_TeamSwap (NMatchup NTeam) — discovered post-schema via RE
    }
    stray = handlers - all_opcodes - meta_allow - known_post_schema
    if stray:
        print("\n[STRAY] opcodes com handler mas fora do schema+whitelist:")
        for o in sorted(stray):
            print(f"  0x{o:08X}")
    # Hard fail apenas se aparecerem NOVOS strays desconhecidos.
    assert not stray, (
        f"novos strays nao cadastrados: {sorted(f'0x{o:X}' for o in stray)}. "
        f"Se legitimos, adicione em known_post_schema."
    )
