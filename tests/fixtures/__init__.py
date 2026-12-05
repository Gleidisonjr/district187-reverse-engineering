"""Fixtures compartilhadas entre tests/unit e tests/integration (Agent B).

Este módulo expõe helpers utilitários usados pelos testes do Agent B:

- ``load_mock_server_module()``: carrega ``scripts/d187-mock-server.py`` como
  módulo Python apesar do hífen no nome (via ``importlib.util``).
- ``build_handshake_request()``: monta o pacote cifrado Hermit 0x20080
  usando a mesma forma do smoke test existente.
- ``PktReader``: mini-parser incremental de pacotes Hermit cifrados vindos
  do servidor, replicando a lógica do smoke test (recv + decrypt + split).

Nada aqui depende de rede ou do processo do servidor; são apenas
construtores/leitores em memória. Marker ``unit`` ou ``integration``
é de responsabilidade dos arquivos de teste que consumirem.
"""

from __future__ import annotations

import binascii
import importlib.util
import socket
import struct
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import List, Tuple

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS_DIR = _PROJECT_ROOT / "scripts"


def _build_crc_table() -> list[int]:
    """Replica da IEEE 802.3 CRC32 lookup table usada pelo motor."""
    table: list[int] = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = 0xEDB88320 ^ (c >> 1) if (c & 1) else (c >> 1)
        table.append(c)
    return table


CRC_TABLE = _build_crc_table()


def encrypt_wire(data: bytes, key: int = 0x0F) -> bytes:
    """Cifra Hermit "wire" (CRC32 BE no offset 0..3, XOR do offset 4 em diante)."""
    buf = bytearray(data)
    for i in range(4, len(buf)):
        buf[i] = data[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ key
    crc = binascii.crc32(buf[4:]) & 0xFFFFFFFF
    buf[0:4] = struct.pack(">I", crc)
    return bytes(buf)


def decrypt_wire(data: bytes, key: int = 0x0F) -> bytes:
    """Decifra pacote Hermit "wire" (operação simétrica ao XOR)."""
    buf = bytearray(data)
    for i in range(4, len(buf)):
        buf[i] = data[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ key
    return bytes(buf)


def build_wire_pkt(pkt_id: int, sess_id: int, payload: bytes, key: int = 0x0F) -> bytes:
    """Monta e cifra um pacote Hermit completo pronto para socket.sendall."""
    total_len = 16 + len(payload)
    header = struct.pack(">HHII", 0, total_len, sess_id, pkt_id)
    plain = b"\x00\x00\x00\x00" + header + payload
    return encrypt_wire(plain, key)


def build_handshake_request(session_id: int = 0x04034992, key: int = 0x0F) -> bytes:
    """Monta o Hermit Handshake Request 0x20080 com 16B de payload NUL."""
    return build_wire_pkt(0x20080, session_id, b"\x00" * 16, key)


def build_handshake_ack(session_id: int = 0x04034992, key: int = 0x0F) -> bytes:
    """Monta o Hermit Handshake ACK 0x20082 com 4B de payload NUL."""
    return build_wire_pkt(0x20082, session_id, b"\x00" * 4, key)


def load_mock_server_module() -> ModuleType:
    """Carrega ``scripts/d187-mock-server.py`` apesar do hífen no nome.

    Retorna o módulo cru para que testes possam chamar builders
    ``build_*_hermit`` diretamente sem precisar subir o servidor.
    """
    path = _SCRIPTS_DIR / "d187-mock-server.py"
    spec = importlib.util.spec_from_file_location("d187_mock_server", str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"não consegui gerar spec para {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["d187_mock_server"] = module
    # cwd no root do projeto para ler ``targets/district-187/data/...``
    old_cwd = Path.cwd()
    try:
        import os

        os.chdir(_PROJECT_ROOT)
        spec.loader.exec_module(module)
    finally:
        import os

        os.chdir(old_cwd)
    return module


class PktReader:
    """Mini-parser incremental para o stream cifrado Hermit vindo do servidor.

    Espelha a lógica de ``recv_packets`` do ``test_client_handshake_smoke.py``:
    acumula bytes em um buffer, lê o campo de tamanho (uint16 BE em offset 6
    após decifrar os 2 bytes), e consome um pacote inteiro quando possível.
    """

    def __init__(self, sock: socket.socket, key: int = 0x0F) -> None:
        self._sock = sock
        self._buf = bytearray()
        self._key = key

    def _parse_buffer(self) -> List[Tuple[int, bytes]]:
        found: List[Tuple[int, bytes]] = []
        while len(self._buf) >= 16:
            tb6 = CRC_TABLE[6] & 0xFF
            tb7 = CRC_TABLE[7] & 0xFF
            len_b6 = self._buf[6] ^ tb6 ^ self._key
            len_b7 = self._buf[7] ^ tb7 ^ self._key
            plen = (len_b6 << 8) | len_b7
            if plen < 16 or plen > 65536:
                break
            if len(self._buf) < plen:
                break
            raw = bytes(self._buf[:plen])
            self._buf = self._buf[plen:]
            dec = decrypt_wire(raw, self._key)
            op = struct.unpack(">I", dec[12:16])[0]
            found.append((op, dec))
        return found

    def recv_packets(self, min_count: int = 1, timeout: float = 3.0) -> List[Tuple[int, bytes]]:
        """Bloqueia até ``min_count`` pacotes OU ``timeout`` segundos."""
        collected: List[Tuple[int, bytes]] = list(self._parse_buffer())
        deadline = time.time() + timeout
        self._sock.settimeout(max(0.05, timeout))
        while len(collected) < min_count and time.time() < deadline:
            try:
                chunk = self._sock.recv(8192)
            except socket.timeout:
                break
            if not chunk:
                break
            self._buf.extend(chunk)
            collected.extend(self._parse_buffer())
        return collected

    def recv_opcodes(self, min_count: int = 1, timeout: float = 3.0) -> List[int]:
        return [op for op, _ in self.recv_packets(min_count, timeout)]


def connect_and_login(
    port: int, host: str = "127.0.0.1",
    session_id: int = 0x04034992,
    nickname: str = "Gleidison",
    password: str = "secret_pass",
) -> Tuple[socket.socket, PktReader, int]:
    """Faz handshake Hermit + CQ_JoyGameLogin e drena o pacote inicial.

    Retorna ``(socket, PktReader, session_id)`` pronto para enviar comandos
    de chat / room / etc. Levanta AssertionError se algo quebrar.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(5.0)
    s.connect((host, port))

    # Handshake
    s.sendall(build_wire_pkt(0x20080, session_id, b"\x00" * 16))
    reader = PktReader(s)
    assert 0x20081 in reader.recv_opcodes(min_count=1, timeout=3.0), "sem 0x20081"
    s.sendall(build_wire_pkt(0x20082, session_id, b"\x00" * 4))
    assert 0x20083 in reader.recv_opcodes(min_count=1, timeout=3.0), "sem 0x20083"

    # Login (nickname 32B + password 32B)
    nick = nickname.encode("utf-8").ljust(32, b"\x00")[:32]
    pwd = password.encode("utf-8").ljust(32, b"\x00")[:32]
    s.sendall(build_wire_pkt(0x110111, session_id, nick + pwd))
    # drena o burst inicial de pacotes de login (16+ packets, até ~2.5s)
    ops = reader.recv_opcodes(min_count=99, timeout=2.5)
    assert 0x110112 in ops, f"login falhou, veio {[hex(o) for o in ops]}"

    return s, reader, session_id


def send_chat(s: socket.socket, session_id: int, cmd: str) -> None:
    """Envia CQ_Chat (0x210151) com o comando dado, no formato esperado."""
    body = cmd.encode("utf-8") + b"\x00"
    body = body.ljust(64, b"\x00")[:64]
    s.sendall(build_wire_pkt(0x210151, session_id, body))
