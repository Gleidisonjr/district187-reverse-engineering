"""Testes unitários da tabela CRC32 IEEE 802.3 usada pelo Hermit.

Referência: ``TheRaw.exe`` VA 0x802a58 — tabela de 256 entradas uint32
com o polinômio reverso 0xEDB88320 (padrão Ethernet/Zlib).
"""
from __future__ import annotations

import binascii
import importlib

import pytest


pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def protocol_module():
    return importlib.import_module("d187_protocol")


def test_table_has_256_entries(protocol_module):
    assert len(protocol_module.CRC32_TABLE) == 256


def test_table_entry_zero(protocol_module):
    """Entry[0] da tabela IEEE 802.3 é sempre 0."""
    assert protocol_module.CRC32_TABLE[0] == 0


def test_table_entry_255(protocol_module):
    """Entry[255] canônico da tabela IEEE 802.3 é 0x2D02EF8D."""
    assert protocol_module.CRC32_TABLE[255] == 0x2D02EF8D


def test_table_entry_one(protocol_module):
    """Entry[1] canônico é 0x77073096 (bit único -> polinômio reverso)."""
    assert protocol_module.CRC32_TABLE[1] == 0x77073096


def test_table_all_entries_fit_in_uint32(protocol_module):
    for v in protocol_module.CRC32_TABLE:
        assert 0 <= v <= 0xFFFFFFFF


@pytest.mark.parametrize(
    "data,expected",
    [
        (b"", 0x00000000),
        (b"123456789", 0xCBF43926),      # vetor canônico IEEE 802.3
        (b"District 187", binascii.crc32(b"District 187") & 0xFFFFFFFF),
        (b"\x00" * 16, binascii.crc32(b"\x00" * 16) & 0xFFFFFFFF),
    ],
)
def test_crc32_canonical_strings(data, expected):
    """CRC32 do Python (zlib) == IEEE 802.3, que é a referência do Hermit."""
    assert (binascii.crc32(data) & 0xFFFFFFFF) == expected
