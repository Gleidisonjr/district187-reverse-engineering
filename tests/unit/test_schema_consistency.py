"""Testes unitários sobre o schema mestre de 326 pacotes.

Valida ``targets/district-187/data/d187_protocol_schema.json`` quanto a:
  - JSON bem-formado
  - Contagem canônica (326 entries)
  - Campos obrigatórios por entrada
  - Unicidade de opcodes
"""
from __future__ import annotations

import json

import pytest


pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def schema(targets_d187_dir):
    path = targets_d187_dir / "data" / "d187_protocol_schema.json"
    if not path.exists():
        pytest.skip(f"schema não encontrado em {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def test_schema_is_valid_json(schema):
    assert isinstance(schema, dict)


def test_schema_declares_326_packets(schema):
    assert schema.get("total_packets") == 326
    assert isinstance(schema.get("packets"), list)
    assert len(schema["packets"]) == 326


def test_schema_every_entry_has_required_fields(schema):
    """Cada entry deve ter opcode (int), opcode_hex, name e direction."""
    required = ("opcode", "opcode_hex", "name", "direction")
    for i, pkt in enumerate(schema["packets"]):
        for key in required:
            assert key in pkt, f"entry #{i} falta '{key}': {pkt}"
        assert isinstance(pkt["opcode"], int), f"entry #{i} opcode não é int"
        assert isinstance(pkt["name"], str) and pkt["name"], f"entry #{i} name vazio"


def test_schema_no_duplicate_opcodes(schema):
    seen: set[int] = set()
    duplicates: list[int] = []
    for pkt in schema["packets"]:
        op = pkt["opcode"]
        if op in seen:
            duplicates.append(op)
        seen.add(op)
    assert not duplicates, f"opcodes duplicados: {[hex(x) for x in duplicates]}"


def test_schema_hex_matches_int(schema):
    """opcode_hex (string '0x...') deve ser consistente com opcode (int)."""
    for pkt in schema["packets"]:
        parsed = int(pkt["opcode_hex"], 16)
        assert parsed == pkt["opcode"], (
            f"inconsistência em {pkt['name']}: hex={pkt['opcode_hex']} int={pkt['opcode']}"
        )


def test_schema_families_total_matches_packet_count(schema):
    """A soma das famílias declaradas bate com os pacotes resolvidos."""
    families = schema.get("families", {})
    if not families:
        pytest.skip("campo 'families' ausente no schema")
    total = sum(families.values())
    # pode haver pacotes sem família; aceitamos <= total_packets
    assert total <= schema["total_packets"]
