"""Integração: cliente TCP conecta no mock, envia pacote cifrado,
recebe resposta cifrada, decifra e valida.

Cobre o handshake 0x20080 -> 0x20081 -> 0x20082 -> 0x20083 ponta-a-ponta
usando apenas socket cru + a cifra Hermit (sem bibliotecas intermediárias).
"""
from __future__ import annotations

import socket
import struct

import pytest

from tests.fixtures import (
    PktReader,
    build_handshake_ack,
    build_handshake_request,
)


pytestmark = [pytest.mark.integration]


def _connect(port: int) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(5.0)
    s.connect(("127.0.0.1", port))
    return s


def test_handshake_0x20080_returns_0x20081(mock_server_subprocess):
    port, _ = mock_server_subprocess
    s = _connect(port)
    try:
        s.sendall(build_handshake_request())
        reader = PktReader(s)
        ops = reader.recv_opcodes(min_count=1, timeout=3.0)
        assert 0x20081 in ops, f"esperava 0x20081, recebeu {[hex(o) for o in ops]}"
    finally:
        s.close()


def test_handshake_full_cycle_80_82_83(mock_server_subprocess):
    """Handshake completo até o Pong 0x20083 (session ativa)."""
    port, _ = mock_server_subprocess
    s = _connect(port)
    try:
        s.sendall(build_handshake_request())
        reader = PktReader(s)
        assert 0x20081 in reader.recv_opcodes(min_count=1, timeout=3.0)
        s.sendall(build_handshake_ack())
        assert 0x20083 in reader.recv_opcodes(min_count=1, timeout=3.0)
    finally:
        s.close()


def test_handshake_response_payload_is_decipherable(mock_server_subprocess):
    """O payload decifrado do 0x20081 deve ter 32B totais e opcode correto."""
    port, _ = mock_server_subprocess
    s = _connect(port)
    try:
        s.sendall(build_handshake_request())
        reader = PktReader(s)
        pkts = reader.recv_packets(min_count=1, timeout=3.0)
        assert pkts, "nenhum pacote recebido"
        # procura o 0x20081
        found = [dec for op, dec in pkts if op == 0x20081]
        assert found, f"nenhum 0x20081 em {[hex(o) for o, _ in pkts]}"
        dec = found[0]
        # layout: 4B CRC + flags u16 BE + total_len u16 BE + session_id u32 BE + opcode u32 BE + payload
        total_len = struct.unpack(">H", dec[6:8])[0]
        assert total_len == 32, f"total_len esperado 32, veio {total_len}"
        opcode = struct.unpack(">I", dec[12:16])[0]
        assert opcode == 0x20081
    finally:
        s.close()
