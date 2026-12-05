"""Gerador de PCAPs sinteticos (formato classico e PCAPNG) para testes.

Usa Ethernet + IPv4 + TCP e injeta payloads cifrados com a Hermit stream
cipher (mesmo esquema usado por d187_decrypt_pcap.py). Mantido em stdlib
pura para funcionar offline sem pyshark / scapy.

Framing Hermit (ground truth em TheRaw.exe):
    [CRC32_BE : uint32][flags_BE : uint16][len_BE : uint16]
    [session_BE : uint32][opcode_BE : uint32][payload : N bytes]

A cifra deixa os primeiros 4 bytes (CRC) em claro. A partir do indice 4 o
mascaramento e: byte[i] XOR (CRC32_TABLE[i & 0xFF] & 0xFF) XOR key, onde
i = indice absoluto *dentro do pacote Hermit* (cada pacote reinicia i=0).
"""

from __future__ import annotations

import os
import struct
import sys
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

# Importa HermitCipher / CRC32_TABLE direto de scripts/d187_protocol.py sem
# sobrepor sys.path global (o conftest raiz ja deve fazer isso, mas aqui
# garantimos a importacao local).
_THIS = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_THIS, "..", "..", ".."))
_SCRIPTS = os.path.join(_ROOT, "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from d187_protocol import CRC32_TABLE  # noqa: E402

__all__ = [
    "HermitFrame",
    "build_hermit_framed_packet",
    "encrypt_hermit_packet",
    "make_pcap",
]


# ---------------------------------------------------------------------------
# Hermit framing & encryption
# ---------------------------------------------------------------------------

def _crc32_header(data: bytes) -> int:
    """CRC32 IEEE-802.3 sobre o payload do pacote (nao usado para
    criptografia em si - o header de 4 bytes esta em claro e serve apenas
    como marker de framing para o decoder)."""
    crc = 0xFFFFFFFF
    for b in data:
        crc = CRC32_TABLE[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF


def encrypt_hermit_packet(plain: bytes, key: int = 0x0F) -> bytes:
    """Cifra um pacote Hermit completo (header + payload).

    Os primeiros 4 bytes (CRC) ficam em claro. A partir do byte 4:
        cipher[i] = plain[i] XOR (CRC32_TABLE[i & 0xFF] & 0xFF) XOR key
    """
    out = bytearray(plain)
    for i in range(4, len(plain)):
        out[i] ^= (CRC32_TABLE[i & 0xFF] & 0xFF) ^ key
    return bytes(out)


def build_hermit_framed_packet(
    opcode: int,
    payload: bytes = b"",
    *,
    flags: int = 0,
    session_id: int = 0,
    key: int = 0x0F,
    encrypted: bool = True,
) -> bytes:
    """Monta um pacote Hermit completo e opcionalmente cifra.

    Layout: CRC32(BE) + flags(BE u16) + total_len(BE u16) + session(BE u32)
           + opcode(BE u32) + payload.
    O total_len cobre todo o pacote (header 16B + payload).
    """
    total_len = 16 + len(payload)
    if total_len > 0xFFFF:
        raise ValueError("pacote Hermit > 65535 bytes nao e suportado")
    body = struct.pack(">HHII", flags, total_len, session_id, opcode) + payload
    crc = _crc32_header(body)
    plain = struct.pack(">I", crc) + body
    if not encrypted:
        return plain
    return encrypt_hermit_packet(plain, key=key)


@dataclass
class HermitFrame:
    """Especificacao declarativa de um pacote Hermit para o gerador."""

    direction: str  # 'C2S' ou 'S2C'
    opcode: int
    payload: bytes = b""
    flags: int = 0
    session_id: int = 0


# ---------------------------------------------------------------------------
# IPv4 / TCP / Ethernet framing (puro struct)
# ---------------------------------------------------------------------------

def _checksum16(data: bytes) -> int:
    if len(data) & 1:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) | data[i + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def _ipv4_to_bytes(ip: str) -> bytes:
    return bytes(int(p) for p in ip.split("."))


def _build_eth_ipv4_tcp(
    src_ip: str, src_port: int,
    dst_ip: str, dst_port: int,
    seq: int, ack: int, flags: int,
    payload: bytes,
) -> bytes:
    """Constroi frame Ethernet II + IPv4 + TCP carregando `payload`."""
    # TCP header (sem opcoes) = 20B. data_offset = 5.
    tcp_hdr_len = 20
    ip_hdr_len = 20
    ip_total_len = ip_hdr_len + tcp_hdr_len + len(payload)

    # Pseudo-header para checksum TCP
    src = _ipv4_to_bytes(src_ip)
    dst = _ipv4_to_bytes(dst_ip)
    tcp_len = tcp_hdr_len + len(payload)
    pseudo = src + dst + b"\x00\x06" + struct.pack(">H", tcp_len)

    tcp_hdr = struct.pack(
        ">HHIIBBHHH",
        src_port, dst_port, seq & 0xFFFFFFFF, ack & 0xFFFFFFFF,
        (5 << 4), flags, 65535, 0, 0,
    )
    tcp_cksum = _checksum16(pseudo + tcp_hdr + payload)
    tcp_hdr = tcp_hdr[:16] + struct.pack(">H", tcp_cksum) + tcp_hdr[18:]
    tcp_segment = tcp_hdr + payload

    ip_hdr = struct.pack(
        ">BBHHHBBH",
        0x45, 0x00, ip_total_len,
        0x1234, 0x4000,  # id, flags+frag (DF)
        64, 0x06, 0,     # ttl, proto=TCP, checksum placeholder
    ) + src + dst
    ip_cksum = _checksum16(ip_hdr)
    ip_hdr = ip_hdr[:10] + struct.pack(">H", ip_cksum) + ip_hdr[12:]

    # Ethernet II: dst MAC, src MAC, ethtype 0x0800
    eth_hdr = (
        b"\xAA\xBB\xCC\xDD\xEE\x01"
        + b"\xAA\xBB\xCC\xDD\xEE\x02"
        + b"\x08\x00"
    )
    return eth_hdr + ip_hdr + tcp_segment


# ---------------------------------------------------------------------------
# PCAP writer (formato classico - magic 0xa1b2c3d4)
# ---------------------------------------------------------------------------

_PCAP_MAGIC_LE = b"\xd4\xc3\xb2\xa1"
_PCAP_MAGIC_BE = b"\xa1\xb2\xc3\xd4"


def _write_pcap_header(byteorder: str = "le") -> bytes:
    magic = _PCAP_MAGIC_LE if byteorder == "le" else _PCAP_MAGIC_BE
    hdr = magic + struct.pack(
        ("<" if byteorder == "le" else ">") + "HHIIII",
        2, 4, 0, 0, 65535, 1,  # ver, thiszone, sigfigs, snaplen, linktype=1
    )
    return hdr


def _write_pcap_record(ts: float, frame: bytes, byteorder: str = "le") -> bytes:
    sec = int(ts)
    usec = int((ts - sec) * 1_000_000)
    endian = "<" if byteorder == "le" else ">"
    hdr = struct.pack(endian + "IIII", sec, usec, len(frame), len(frame))
    return hdr + frame


# ---------------------------------------------------------------------------
# PCAPNG writer (magic 0x0a0d0d0a)
# ---------------------------------------------------------------------------

def _pcapng_shb() -> bytes:
    body = (
        struct.pack("<IHHq", 0x0A0D0D0A, 1, 0, -1)  # type, major, minor, section len
    )
    # SHB real: type(4)+block_len(4)+bomagic(4)+major(2)+minor(2)+sec_len(8)+options+block_len(4)
    bomagic = b"\x4D\x3C\x2B\x1A"
    body = bomagic + struct.pack("<HHq", 1, 0, -1)
    block_len = 8 + len(body) + 4
    return (
        struct.pack("<II", 0x0A0D0D0A, block_len)
        + body
        + struct.pack("<I", block_len)
    )


def _pcapng_idb(linktype: int = 1) -> bytes:
    body = struct.pack("<HHI", linktype, 0, 65535)  # linktype, reserved, snaplen
    block_len = 8 + len(body) + 4
    return (
        struct.pack("<II", 0x00000001, block_len)
        + body
        + struct.pack("<I", block_len)
    )


def _pcapng_epb(ts_us: int, frame: bytes, iface_id: int = 0) -> bytes:
    ts_hi = (ts_us >> 32) & 0xFFFFFFFF
    ts_lo = ts_us & 0xFFFFFFFF
    # Padding do payload a 4 bytes
    pad = (-len(frame)) & 3
    body = struct.pack("<IIIII", iface_id, ts_hi, ts_lo, len(frame), len(frame))
    body += frame + (b"\x00" * pad)
    block_len = 8 + len(body) + 4
    return (
        struct.pack("<II", 0x00000006, block_len)
        + body
        + struct.pack("<I", block_len)
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def make_pcap(
    packets: Sequence[HermitFrame],
    server_ip: str,
    server_port: int,
    output_path: str,
    *,
    client_ip: str = "10.0.0.2",
    client_port: int = 55555,
    format: str = "pcap",          # 'pcap' ou 'pcapng'
    byteorder: str = "le",         # para 'pcap' apenas
    hermit_key: int = 0x0F,
    encrypted: bool = True,
    tcp_segment_size: int = 1460,  # tamanho maximo de segmento por frame
    inject_out_of_order: bool = False,
    inject_duplicates: bool = False,
) -> str:
    """Gera um PCAP sintetico com os pacotes Hermit especificados.

    Retorna o path do arquivo criado.
    """
    # Serializa cada pacote Hermit (cifrado ou nao) em bytes TCP
    c2s_stream = bytearray()
    s2c_stream = bytearray()
    for p in packets:
        wire = build_hermit_framed_packet(
            p.opcode, p.payload,
            flags=p.flags, session_id=p.session_id,
            key=hermit_key, encrypted=encrypted,
        )
        if p.direction == "C2S":
            c2s_stream.extend(wire)
        elif p.direction == "S2C":
            s2c_stream.extend(wire)
        else:
            raise ValueError(f"direction invalida: {p.direction!r}")

    # Fragmenta em segmentos TCP
    def _fragment(stream: bytes, base_seq: int) -> List[Tuple[int, bytes]]:
        segments: List[Tuple[int, bytes]] = []
        off = 0
        while off < len(stream):
            chunk = stream[off: off + tcp_segment_size]
            segments.append((base_seq + off, chunk))
            off += len(chunk)
        return segments

    c2s_segments = _fragment(bytes(c2s_stream), base_seq=0x1000)
    s2c_segments = _fragment(bytes(s2c_stream), base_seq=0x2000)

    # Intercala C2S/S2C em ordem temporal
    frames: List[Tuple[float, bytes]] = []
    ts = 1_700_000_000.0
    # SYN handshake (opcional, para realismo). Mantem mimimo para o decoder.
    for seq, chunk in c2s_segments:
        eth = _build_eth_ipv4_tcp(
            client_ip, client_port, server_ip, server_port,
            seq=seq, ack=0, flags=0x18, payload=chunk,  # PSH+ACK
        )
        frames.append((ts, eth))
        ts += 0.001
    for seq, chunk in s2c_segments:
        eth = _build_eth_ipv4_tcp(
            server_ip, server_port, client_ip, client_port,
            seq=seq, ack=0, flags=0x18, payload=chunk,
        )
        frames.append((ts, eth))
        ts += 0.001

    # Mutacoes opcionais
    if inject_out_of_order and len(frames) >= 2:
        # Reverte a ordem dos dois primeiros frames
        frames[0], frames[1] = frames[1], frames[0]
    if inject_duplicates and frames:
        frames.insert(1, frames[0])  # duplica o primeiro frame

    # Escreve o arquivo
    os.makedirs(os.path.dirname(os.path.abspath(output_path)) or ".", exist_ok=True)
    with open(output_path, "wb") as f:
        if format == "pcap":
            f.write(_write_pcap_header(byteorder=byteorder))
            for ts_i, frame in frames:
                f.write(_write_pcap_record(ts_i, frame, byteorder=byteorder))
        elif format == "pcapng":
            f.write(_pcapng_shb())
            f.write(_pcapng_idb(linktype=1))
            for ts_i, frame in frames:
                f.write(_pcapng_epb(int(ts_i * 1_000_000), frame))
        else:
            raise ValueError(f"formato invalido: {format!r}")
    return output_path


def iter_hermit_packets_from_cipher(stream: bytes, key: int = 0x0F) -> Iterable[Tuple[int, bytes, bytes, int]]:
    """Reimplementacao local de iter_hermit_packets para testes.

    (Nao chama a funcao do script sob teste para evitar import circular em
    testes que ainda nao garantiram sys.path.)
    """
    i = 0
    n = len(stream)
    while i + 16 <= n:
        hdr = bytearray(stream[i: i + 16])
        for j in range(4, 16):
            hdr[j] ^= (CRC32_TABLE[j & 0xFF] & 0xFF) ^ key
        _, _, pkt_len, _, pkt_id = struct.unpack(">IHHII", bytes(hdr))
        if pkt_len < 16 or pkt_len > 65535 or i + pkt_len > n:
            break
        cipher = stream[i: i + pkt_len]
        plain = bytearray(cipher)
        for j in range(4, pkt_len):
            plain[j] ^= (CRC32_TABLE[j & 0xFF] & 0xFF) ^ key
        yield i, cipher, bytes(plain), pkt_id
        i += pkt_len
