"""Testes unitários de resolução ``opcode -> nome`` a partir do schema.

Garante que opcodes conhecidos da especificação Hermit batem com as
constantes expostas em ``d187_protocol.Opcodes`` e com os nomes
canônicos do schema JSON.
"""
from __future__ import annotations

import importlib
import json
from typing import Dict

import pytest


pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def protocol_module():
    return importlib.import_module("d187_protocol")


@pytest.fixture(scope="module")
def opcode_to_name(targets_d187_dir) -> Dict[int, str]:
    path = targets_d187_dir / "data" / "d187_protocol_schema.json"
    if not path.exists():
        pytest.skip(f"schema não encontrado: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return {p["opcode"]: p["name"] for p in data["packets"]}


def resolve_name(opcode_to_name: Dict[int, str], opcode: int) -> str:
    """Função de referência que o resto do projeto pode consumir."""
    name = opcode_to_name.get(opcode)
    if name is None:
        raise KeyError(f"opcode 0x{opcode:X} não encontrado no schema")
    return name


@pytest.mark.parametrize(
    "opcode,expected_substring",
    [
        (0x110101, "CQ_Login"),
        (0x110102, "SA_Login"),
        (0x110111, "CQ_JoyGameLogin"),
        (0x110112, "SA_JoyGameLogin"),
        (0x220203, "SN_Info"),
    ],
)
def test_resolve_known_opcodes(opcode_to_name, opcode, expected_substring):
    name = resolve_name(opcode_to_name, opcode)
    assert expected_substring in name, f"nome '{name}' não contém '{expected_substring}'"


def test_resolve_raises_on_unknown_opcode(opcode_to_name):
    with pytest.raises(KeyError):
        resolve_name(opcode_to_name, 0xDEADBEEF)


def test_opcodes_class_constants_match_schema(protocol_module, opcode_to_name):
    """Constantes expostas em ``Opcodes`` devem existir no schema."""
    opcs = protocol_module.Opcodes
    # Sub-conjunto das constantes mais estáveis / canônicas.
    pairs = [
        ("CQ_LOGIN", 0x110101),
        ("CQ_JOYGAME_LOGIN", 0x110111),
        ("SA_JOYGAME_LOGIN", 0x110112),
    ]
    for attr, value in pairs:
        assert getattr(opcs, attr) == value
        assert value in opcode_to_name, f"opcode {attr}=0x{value:X} ausente do schema"
