"""Decifragem Hermit: cifra conhecida -> payload recuperado.

Usa `HermitCipher` original (de scripts/d187_protocol.py) para cifrar,
depois alimenta o decoder do `d187_decrypt_pcap.py`.
"""

from __future__ import annotations

import struct

import pytest

from .fixtures.synthetic_pcap import (
    build_hermit_framed_packet,
    encrypt_hermit_packet,
    iter_hermit_packets_from_cipher,
)

pytestmark = pytest.mark.capture


def test_encrypt_decrypt_is_symmetric(decoder_module):
    plain = b"\x00\x01\x02\x03\xDE\xAD\xBE\xEF" * 4
    cipher = encrypt_hermit_packet(plain, key=0x0F)
    recovered = decoder_module.decrypt_hermit_stream(cipher, start_index=0)
    assert recovered == plain


def test_first_four_bytes_in_clear():
    """O header CRC32 (primeiros 4 bytes) nao e XOR-ado."""
    plain = bytes(range(32))
    cipher = encrypt_hermit_packet(plain, key=0x0F)
    assert cipher[:4] == plain[:4]
    assert cipher[4:] != plain[4:]  # o restante deve diferir


def test_build_framed_packet_roundtrip(decoder_module):
    opcode = 0x210121  # SN_LockEnd
    payload = b"\xAA" * 32
    wire = build_hermit_framed_packet(opcode, payload, encrypted=True)
    # Decifra tudo
    plain = decoder_module.decrypt_hermit_stream(wire, start_index=0)
    # Layout: >IHHII(16) + payload
    crc, flags, total, session, op = struct.unpack(">IHHII", plain[:16])
    assert total == 16 + len(payload)
    assert op == opcode
    assert plain[16:] == payload


def test_iter_hermit_packets_single(decoder_module):
    opcode = 0x230104  # SN_BattleStart
    payload = b"\x01\x02\x03\x04"
    wire = build_hermit_framed_packet(opcode, payload, encrypted=True)
    results = list(decoder_module.iter_hermit_packets(wire))
    assert len(results) == 1
    off, cipher, plain, op = results[0]
    assert off == 0
    assert op == opcode
    assert plain[16:] == payload


def test_iter_hermit_packets_multiple(decoder_module):
    """Varios pacotes concatenados sao enquadrados corretamente."""
    wire = b""
    expected = []
    for op, pl in [
        (0x20080, b""),
        (0x20081, b"\x11" * 12),
        (0x110111, b"\x22" * 20),
        (0x110112, b"\x33" * 40),
        (0x210121, b""),
    ]:
        wire += build_hermit_framed_packet(op, pl, encrypted=True)
        expected.append((op, pl))

    out = list(decoder_module.iter_hermit_packets(wire))
    assert len(out) == len(expected)
    for (off, cipher, plain, op), (exp_op, exp_pl) in zip(out, expected):
        assert op == exp_op
        assert plain[16:] == exp_pl


def test_iter_hermit_truncated_stream(decoder_module):
    """Stream truncado no meio de um pacote nao gera pacote parcial."""
    opcode = 0x210111
    payload = b"\xAB" * 64
    wire = build_hermit_framed_packet(opcode, payload, encrypted=True)
    truncated = wire[:-5]  # falta 5 bytes
    results = list(decoder_module.iter_hermit_packets(truncated))
    assert results == []


def test_iter_hermit_garbage_prefix_resyncs_or_bails(decoder_module):
    """Se ha ruido antes do primeiro pacote valido, o decoder pode tentar
    resincronizar byte-a-byte ou abortar. Ambos sao aceitaveis desde que
    nao emita opcodes espurios."""
    opcode = 0x20080
    payload = b""
    wire = b"\x00" * 3 + build_hermit_framed_packet(opcode, payload, encrypted=True)
    results = list(decoder_module.iter_hermit_packets(wire))
    # Pode ter 0 ou 1 resultados; se houver, deve ser o opcode valido.
    for off, cipher, plain, op in results:
        assert op == opcode


def test_local_iter_matches_decoder_iter(decoder_module):
    """Helper local `iter_hermit_packets_from_cipher` deve bater com o
    decoder real byte-a-byte."""
    wire = b""
    for op, pl in [(0x110111, b"\x55" * 4), (0x110112, b"\x66" * 8)]:
        wire += build_hermit_framed_packet(op, pl)
    a = [(off, op) for off, _c, _p, op in iter_hermit_packets_from_cipher(wire)]
    b = [(off, op) for off, _c, _p, op in decoder_module.iter_hermit_packets(wire)]
    assert a == b
