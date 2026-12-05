#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Teste unitario para d187_decrypt_pcap.py

Gera um PCAP classico em memoria com 2 pacotes Hermit sinteticos:
  - C -> S: HERMIT_HANDSHAKE_REQ (0x20080), 20 bytes
  - S -> C: HERMIT_HANDSHAKE_RES (0x20081), 32 bytes
Escreve em temp, roda o decoder e valida a saida JSONL.
"""

import binascii
import json
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from d187_decrypt_pcap import CRC32_TABLE  # reuse


def encrypt(plain: bytes, key: int = 0x0F) -> bytes:
    """Cifra Hermit: [0..3] CRC32 BE em claro, [4..] XOR com CRC_TABLE[i&0xFF]^key."""
    buf = bytearray(plain)
    for i in range(4, len(buf)):
        tbl = CRC32_TABLE[i & 0xFF] & 0xFF
        buf[i] = plain[i] ^ tbl ^ key
    crc = binascii.crc32(bytes(buf[4:])) & 0xFFFFFFFF
    buf[0:4] = struct.pack(">I", crc)
    return bytes(buf)


def make_hermit(opcode: int, session_id: int, payload: bytes) -> bytes:
    """Build + encrypt um pacote Hermit completo."""
    total_len = 16 + len(payload)
    header = struct.pack(">HHII", 0, total_len, session_id, opcode)
    plain = b"\x00\x00\x00\x00" + header + payload
    return encrypt(plain)


def build_ipv4_tcp(src_ip: str, src_port: int, dst_ip: str, dst_port: int,
                   seq: int, ack: int, payload: bytes) -> bytes:
    def ip_to_bytes(s):
        return bytes(int(x) for x in s.split("."))

    tcp_hdr = struct.pack(">HHIIHHHH",
                          src_port, dst_port, seq, ack,
                          (5 << 12) | 0x018,  # data offset=5, PSH+ACK
                          8192, 0, 0)
    tcp_seg = tcp_hdr + payload
    total_len = 20 + len(tcp_seg)
    ip_hdr = struct.pack(">BBHHHBBH4s4s",
                         0x45, 0, total_len, 1, 0x4000,
                         64, 6, 0,
                         ip_to_bytes(src_ip), ip_to_bytes(dst_ip))
    # IP checksum nao e verificado pelo decoder, deixa 0
    eth = b"\xaa" * 6 + b"\xbb" * 6 + b"\x08\x00"  # dst, src MACs, type=IPv4
    return eth + ip_hdr + tcp_seg


def write_pcap(path: str, frames):
    with open(path, "wb") as f:
        # Global header: magic LE
        f.write(struct.pack("<IHHIIII",
                            0xA1B2C3D4,  # magic BE -> we write as LE value
                            2, 4, 0, 0, 65535, 1))
        # pcaplib: magic 0xa1b2c3d4 stored natively = BE reader; using LE magic
        # requires reversed magic. Use BE magic:
    # redo correctly with BE magic
    with open(path, "wb") as f:
        f.write(struct.pack(">IHHIIII",
                            0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        ts = 1700000000
        usec = 0
        for frame in frames:
            incl_len = len(frame)
            f.write(struct.pack(">IIII", ts, usec, incl_len, incl_len))
            f.write(frame)
            usec += 1000


def main():
    tmpdir = tempfile.mkdtemp(prefix="d187_test_")
    pcap_path = os.path.join(tmpdir, "test.pcap")
    jsonl_path = os.path.join(tmpdir, "test.jsonl")

    SERVER = "179.61.147.154"
    CLIENT = "192.168.1.50"
    S_PORT = 13000
    C_PORT = 54321

    # Payload sinteticos de 4 bytes (uint32 BE = timestamp)
    pkt_req = make_hermit(0x20080, session_id=0xDEADBEEF,
                          payload=struct.pack(">I", 12345))
    pkt_res = make_hermit(0x20081, session_id=0xDEADBEEF,
                          payload=struct.pack(">IIII", 12346, 12345, 0, 0x0F))

    frame_c2s = build_ipv4_tcp(CLIENT, C_PORT, SERVER, S_PORT,
                               seq=1000, ack=2000, payload=pkt_req)
    frame_s2c = build_ipv4_tcp(SERVER, S_PORT, CLIENT, C_PORT,
                               seq=2000, ack=1000 + len(pkt_req), payload=pkt_res)

    write_pcap(pcap_path, [frame_c2s, frame_s2c])
    print(f"[test] PCAP gerado em {pcap_path}")

    decoder = os.path.join(HERE, "d187_decrypt_pcap.py")
    proc = subprocess.run(
        [sys.executable, decoder, pcap_path,
         "--output", jsonl_path,
         "--server-ip", SERVER,
         "--port", str(S_PORT)],
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    print(proc.stdout)
    if proc.returncode != 0:
        print("STDERR:", proc.stderr, file=sys.stderr)
        sys.exit(1)

    with open(jsonl_path, "r", encoding="utf-8") as f:
        lines = [json.loads(l) for l in f if l.strip()]

    assert len(lines) == 2, f"Esperava 2 pacotes, obteve {len(lines)}"
    by_dir = {l["direction"]: l for l in lines}
    assert "C2S" in by_dir and "S2C" in by_dir, f"Faltam direcoes: {list(by_dir)}"

    req = by_dir["C2S"]
    res = by_dir["S2C"]
    assert req["opcode"] == 0x20080, f"C2S opcode errado: {req['opcode_hex']}"
    assert res["opcode"] == 0x20081, f"S2C opcode errado: {res['opcode_hex']}"
    assert req["length"] == 20, f"C2S length errado: {req['length']}"
    assert res["length"] == 32, f"S2C length errado: {res['length']}"
    assert req["opcode_name"].startswith("HERMIT"), \
        f"C2S name: {req['opcode_name']}"
    assert res["opcode_name"].startswith("HERMIT"), \
        f"S2C name: {res['opcode_name']}"

    print()
    print("=" * 60)
    print("  TESTE UNITARIO PASSOU")
    print("=" * 60)
    print(f"  C -> S : 0x{req['opcode']:X} {req['opcode_name']} ({req['length']}B)")
    print(f"  S -> C : 0x{res['opcode']:X} {res['opcode_name']} ({res['length']}B)")
    print(f"  JSONL : {jsonl_path}")


if __name__ == "__main__":
    main()
