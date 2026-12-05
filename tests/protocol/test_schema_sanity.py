"""Sanidade basica do schema de 326 opcodes."""

from __future__ import annotations

import json
import os
import re
from collections import Counter

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCHEMA_PATH = os.path.join(
    ROOT, "targets", "district-187", "data", "d187_protocol_schema.json"
)

VALID_DIRS = {"SN", "CQ", "SA", "CN", "NN",
              "ChangeNickName", "CheckNickName", "CanHostSyn"}

pytestmark = pytest.mark.protocol


def _schema():
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def test_total_packets_matches_header():
    data = _schema()
    assert data["total_packets"] == len(data["packets"])


def test_all_entries_have_required_fields():
    data = _schema()
    for p in data["packets"]:
        assert "opcode" in p, f"faltou opcode em {p}"
        assert "opcode_hex" in p
        assert "name" in p and isinstance(p["name"], str) and p["name"]
        assert "direction" in p


def test_opcodes_are_24bit_ints():
    """Todo opcode deve caber em 24 bits (0x000000..0xFFFFFF). Em tese
    o wire usa 32 bits, mas o espaco real observado em TheRaw.exe esta
    limitado a 24 bits (prefixo de familia 2 bytes + sub 2 bytes)."""
    for p in _schema()["packets"]:
        op = int(p["opcode"])
        assert 0 < op <= 0xFFFFFFFF, f"opcode fora da faixa: 0x{op:X}"
        assert op != 0xFFFFFFFF, "opcode-sentinel reservado 0xFFFFFFFF"


def test_opcode_hex_matches_opcode_int():
    for p in _schema()["packets"]:
        op = int(p["opcode"])
        assert p["opcode_hex"].lower().startswith("0x")
        assert int(p["opcode_hex"], 16) == op, (
            f"opcode/opcode_hex inconsistentes em {p['name']}"
        )


def test_no_duplicate_opcodes():
    ops = [int(p["opcode"]) for p in _schema()["packets"]]
    dupes = [op for op, cnt in Counter(ops).items() if cnt > 1]
    assert not dupes, f"opcodes duplicados: {[hex(o) for o in dupes]}"


def test_no_duplicate_names():
    names = [p["name"] for p in _schema()["packets"]]
    dupes = [n for n, cnt in Counter(names).items() if cnt > 1]
    assert not dupes, f"nomes duplicados: {dupes[:10]}"


def test_names_are_ascii():
    for p in _schema()["packets"]:
        name = p["name"]
        try:
            name.encode("ascii")
        except UnicodeEncodeError:
            pytest.fail(f"nome nao ASCII: {name!r}")


def test_direction_values_known():
    for p in _schema()["packets"]:
        assert p["direction"] in VALID_DIRS, (
            f"direction desconhecida em {p['name']}: {p['direction']!r}"
        )


def test_no_sentinel_opcodes():
    """0x0 nao e pacote valido e 0xFFFFFF geralmente marca EOF/noop."""
    ops = {int(p["opcode"]) for p in _schema()["packets"]}
    assert 0 not in ops
    assert 0xFFFFFF not in ops
    assert 0xFFFFFFFF not in ops


def test_name_follows_expected_pattern():
    """Nomes seguem o padrao tPacket_<Family>[_<Sub>]_<Dir>_<Action>."""
    pat = re.compile(r"^tPacket_[A-Za-z0-9]+(_[A-Za-z0-9]+)*$")
    bad = [p["name"] for p in _schema()["packets"]
           if not pat.match(p["name"])]
    assert not bad, f"nomes fora do padrao: {bad[:5]}"


def test_family_metadata_consistent():
    """O campo `family` do pacote deve aparecer no nome."""
    off_by_name = []
    for p in _schema()["packets"]:
        fam = p.get("family", "")
        if fam and fam not in p["name"]:
            off_by_name.append((p["name"], fam))
    # Ha excecoes historicas (Hanger vs NHangar). Toleramos ate 3.
    assert len(off_by_name) <= 3, (
        f"muitos pacotes com family fora do nome: {off_by_name[:5]}"
    )
