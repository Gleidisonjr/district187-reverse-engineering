#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
District 187 - Offline PCAP Hermit Decoder
==========================================

Objetivo:
    Ler um arquivo PCAP/PCAPNG capturado via pktmon (modo kernel, anti-cheat
    safe), reconstruir os TCP streams entre o cliente oficial e o servidor
    179.61.147.154:13000, decifrar a cifra Hermit (CRC32 lookup, key=0x0F) e
    emitir um JSONL cronologico com cada pacote decodificado.

Input:
    - Arquivo PCAP (magic 0xa1b2c3d4 / 0xd4c3b2a1) ou PCAPNG (magic 0x0a0d0d0a).

Output:
    - JSONL com uma linha por pacote Hermit (direction, opcode, name, payload).
    - Resumo stdout: contagem por direcao, opcodes unicos, opcodes nao-cobertos
      pelo d187-mock-server.py (novos handlers a implementar).

Uso:
    python d187_decrypt_pcap.py capture.pcapng
    python d187_decrypt_pcap.py capture.pcapng --output out.jsonl --port 13000

Dependencias: stdlib apenas.
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import json
import os
import re
import struct
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

# UTF-8 stdout (Windows cmd)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SCHEMA = os.path.join(
    BASE_DIR, "targets", "district-187", "data", "d187_protocol_schema.json"
)
MOCK_SERVER = os.path.join(BASE_DIR, "scripts", "d187-mock-server.py")

# ---------------------------------------------------------------------------
# Hermit Stream Cipher (IEEE 802.3 CRC32, key = 0x0F, pula primeiros 4 bytes)
# ---------------------------------------------------------------------------

def _build_crc32_table() -> List[int]:
    tab = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (0xEDB88320 ^ (c >> 1)) if (c & 1) else (c >> 1)
        tab.append(c)
    return tab

CRC32_TABLE = _build_crc32_table()

def decrypt_hermit_stream(data: bytes, start_index: int, key: int = 0x0F) -> bytes:
    """Decifra com XOR por indice absoluto dentro do stream TCP.
    O cliente nao reinicia o indice CRC entre pacotes dentro do mesmo pacote
    Hermit framed (4 bytes CRC em claro + resto cifrado a partir de byte 4 do
    pacote). Pacotes Hermit NAO compartilham estado entre si: cada pacote
    reseta o indice i em 0 (o header CRC32 ocupa i=0..3 sem XOR, dados XOR
    comecam em i=4).

    Para decodificar em nivel de STREAM TCP precisamos primeiro framing: cada
    pacote Hermit traz seu proprio tamanho em [4..5] (BE uint16 flags) e [6..7]
    (BE uint16 length). Portanto a decifragem e por pacote, nao por stream.

    Aqui `start_index` e o indice *dentro do pacote* (0 para um pacote inteiro).
    """
    out = bytearray(data)
    for j in range(len(data)):
        i = start_index + j
        if i < 4:
            continue  # CRC32 header em claro
        tbl = CRC32_TABLE[i & 0xFF] & 0xFF
        out[j] = data[j] ^ tbl ^ key
    return bytes(out)

# ---------------------------------------------------------------------------
# Opcode naming
# ---------------------------------------------------------------------------

def load_opcode_map(schema_path: str) -> Dict[int, str]:
    mapping: Dict[int, str] = {
        0x20080: "HERMIT_HANDSHAKE_REQ",
        0x20081: "HERMIT_HANDSHAKE_RES",
        0x20082: "HERMIT_HANDSHAKE_ACK",
        0x20083: "HERMIT_HANDSHAKE_PONG",
        0x20084: "HERMIT_KEEPALIVE",
        0x20090: "HERMIT_PING",
        0x200A0: "HERMIT_DISCONNECT",
        0x5A0101: "APEX_HEARTBEAT_REQ",
        0x5A0102: "APEX_HEARTBEAT_RES",
    }
    if not os.path.exists(schema_path):
        return mapping
    try:
        with open(schema_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for p in data.get("packets", []):
            op = p.get("opcode")
            name = p.get("name", "")
            short = name
            m = re.match(r"tPacket_(.+)", name)
            if m:
                short = m.group(1)
            if isinstance(op, int):
                mapping.setdefault(op, short)
    except Exception as e:
        print(f"[warn] falha lendo schema: {e}", file=sys.stderr)
    return mapping

def load_handled_opcodes(mock_path: str) -> set:
    handled = set()
    const_map: Dict[str, int] = {}
    if not os.path.exists(mock_path):
        return handled
    try:
        with open(mock_path, "r", encoding="utf-8") as f:
            text = f.read()
    except Exception:
        return handled
    # 1) colect constants PACKET_XXX = 0xYYY
    for m in re.finditer(r"^(PACKET_[A-Z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+)",
                         text, re.MULTILINE):
        const_map[m.group(1)] = int(m.group(2), 16)
    # 2) find elif pkt_id == XXX  (XXX = const name or literal hex)
    for m in re.finditer(r"pkt_id\s*==\s*(PACKET_[A-Z0-9_]+|0x[0-9A-Fa-f]+)", text):
        tok = m.group(1)
        if tok.startswith("0x"):
            handled.add(int(tok, 16))
        elif tok in const_map:
            handled.add(const_map[tok])
    return handled

# ---------------------------------------------------------------------------
# PCAP / PCAPNG parsing (pure stdlib)
# ---------------------------------------------------------------------------

class PcapReader:
    """Yield (timestamp_float, linktype, raw_bytes) tuples.
    Suporta classico PCAP (magic a1b2c3d4 / d4c3b2a1) e PCAPNG (0a0d0d0a).
    """
    def __init__(self, path: str):
        self.path = path
        self.fp = open(path, "rb")
        self._kind = None
        self._byteorder = "<"
        self._linktype = 1  # ethernet default
        self._if_linktypes: Dict[int, int] = {}
        head = self.fp.read(4)
        self.fp.seek(0)
        if head == b"\xa1\xb2\xc3\xd4" or head == b"\xd4\xc3\xb2\xa1":
            self._kind = "pcap"
            self._parse_pcap_header()
        elif head == b"\x0a\x0d\x0d\x0a":
            self._kind = "pcapng"
        else:
            raise ValueError(f"Formato nao reconhecido: magic={head.hex()}")

    def _parse_pcap_header(self):
        hdr = self.fp.read(24)
        if hdr[:4] == b"\xa1\xb2\xc3\xd4":
            self._byteorder = ">"
        else:
            self._byteorder = "<"
        self._linktype = struct.unpack(self._byteorder + "I", hdr[20:24])[0]

    def __iter__(self):
        if self._kind == "pcap":
            return self._iter_pcap()
        return self._iter_pcapng()

    def _iter_pcap(self):
        be = self._byteorder
        while True:
            rec = self.fp.read(16)
            if len(rec) < 16:
                return
            ts_sec, ts_usec, incl_len, orig_len = struct.unpack(be + "IIII", rec)
            data = self.fp.read(incl_len)
            if len(data) < incl_len:
                return
            ts = ts_sec + ts_usec / 1_000_000.0
            yield ts, self._linktype, data

    def _iter_pcapng(self):
        while True:
            hdr = self.fp.read(8)
            if len(hdr) < 8:
                return
            block_type, block_len = struct.unpack("<II", hdr)
            if block_len < 12:
                return
            body = self.fp.read(block_len - 12)
            self.fp.read(4)  # trailing total length
            if block_type == 0x0A0D0D0A:  # SHB
                # Byte-order magic at body[0:4]
                if body[0:4] == b"\x1A\x2B\x3C\x4D":
                    pass  # little
                # Don't bother parsing options
                continue
            if block_type == 0x00000001:  # Interface Description Block (legacy)
                linktype = struct.unpack("<H", body[0:2])[0]
                self._if_linktypes[len(self._if_linktypes)] = linktype
                continue
            if block_type == 0x00000006:  # Enhanced Packet Block
                if len(body) < 20:
                    continue
                iface_id, ts_hi, ts_lo, cap_len, orig_len = struct.unpack(
                    "<IIIII", body[:20]
                )
                data = body[20:20 + cap_len]
                ts = ((ts_hi << 32) | ts_lo) / 1_000_000.0
                linktype = self._if_linktypes.get(iface_id, 1)
                yield ts, linktype, data
                continue
            if block_type == 0x00000003:  # Simple Packet Block
                orig_len = struct.unpack("<I", body[:4])[0]
                data = body[4:4 + orig_len]
                yield 0.0, 1, data
                continue
            # Skip other block types
            continue

    def close(self):
        try:
            self.fp.close()
        except Exception:
            pass

# ---------------------------------------------------------------------------
# Ethernet / IP / TCP parsing (stdlib)
# ---------------------------------------------------------------------------

LINKTYPE_ETHERNET = 1
LINKTYPE_RAW = 101
LINKTYPE_NULL = 0
LINKTYPE_LINUX_SLL = 113
LINKTYPE_LINUX_SLL2 = 276

def parse_frame(linktype: int, data: bytes) -> Optional[Tuple[str, int, str, int, int, int, int, bytes]]:
    """Retorna (src_ip, src_port, dst_ip, dst_port, seq, ack, flags, payload)
    para TCP sobre IPv4; None caso contrario."""
    if linktype == LINKTYPE_ETHERNET:
        if len(data) < 14:
            return None
        eth_type = struct.unpack(">H", data[12:14])[0]
        offset = 14
        # Pular VLAN 802.1Q se houver
        while eth_type == 0x8100 and len(data) >= offset + 4:
            eth_type = struct.unpack(">H", data[offset + 2:offset + 4])[0]
            offset += 4
        if eth_type != 0x0800:  # IPv4 somente
            return None
        return _parse_ipv4_tcp(data[offset:])
    elif linktype == LINKTYPE_RAW:
        return _parse_ipv4_tcp(data)
    elif linktype == LINKTYPE_NULL:
        if len(data) < 4:
            return None
        return _parse_ipv4_tcp(data[4:])
    elif linktype == LINKTYPE_LINUX_SLL:
        if len(data) < 16:
            return None
        proto = struct.unpack(">H", data[14:16])[0]
        if proto != 0x0800:
            return None
        return _parse_ipv4_tcp(data[16:])
    else:
        # pktmon costuma usar ethernet; fallback: tenta ipv4 cru
        return _parse_ipv4_tcp(data)

def _parse_ipv4_tcp(pkt: bytes):
    if len(pkt) < 20:
        return None
    vihl = pkt[0]
    version = vihl >> 4
    if version != 4:
        return None
    ihl = (vihl & 0x0F) * 4
    if ihl < 20 or len(pkt) < ihl:
        return None
    proto = pkt[9]
    if proto != 6:  # TCP
        return None
    total_len = struct.unpack(">H", pkt[2:4])[0]
    src_ip = ".".join(str(b) for b in pkt[12:16])
    dst_ip = ".".join(str(b) for b in pkt[16:20])
    ip_payload = pkt[ihl:total_len] if total_len >= ihl else pkt[ihl:]
    if len(ip_payload) < 20:
        return None
    src_port, dst_port, seq, ack = struct.unpack(">HHII", ip_payload[:12])
    offset_flags = struct.unpack(">H", ip_payload[12:14])[0]
    data_offset = ((offset_flags >> 12) & 0x0F) * 4
    flags = offset_flags & 0x1FF
    if len(ip_payload) < data_offset:
        return None
    tcp_payload = ip_payload[data_offset:]
    return (src_ip, src_port, dst_ip, dst_port, seq, ack, flags, tcp_payload)

# ---------------------------------------------------------------------------
# TCP reassembly (muito simples, ignora retransmissoes por seq duplicado)
# ---------------------------------------------------------------------------

class TcpStream:
    def __init__(self):
        self.initial_seq: Optional[int] = None
        self.segments: Dict[int, bytes] = {}  # relative offset -> bytes
        self._reassembled_cache: Optional[bytes] = None

    def add_segment(self, seq: int, data: bytes):
        if not data:
            return
        if self.initial_seq is None:
            self.initial_seq = seq
        # Relative offset modulo 2^32
        rel = (seq - self.initial_seq) & 0xFFFFFFFF
        # Se rel muito alto comparado aos ja vistos, provavel wraparound -
        # ignora para capturas curtas
        if rel in self.segments:
            # retransmissao - mantem o primeiro
            return
        self.segments[rel] = data
        self._reassembled_cache = None

    def reassemble(self) -> bytes:
        if self._reassembled_cache is not None:
            return self._reassembled_cache
        if not self.segments:
            return b""
        out = bytearray()
        cursor = 0
        for rel in sorted(self.segments.keys()):
            data = self.segments[rel]
            if rel < cursor:
                # overlap: skip overlapping prefix
                overlap = cursor - rel
                if overlap >= len(data):
                    continue
                data = data[overlap:]
                rel = cursor
            if rel > cursor:
                gap = rel - cursor
                # Guard: gaps > 64 KB indicate sequence-number wraparound or
                # corrupt/out-of-order data — skip the segment rather than
                # allocating gigabytes of zero fill.
                if gap > 65536:
                    continue
                out.extend(b"\x00" * gap)
                cursor = rel
            out.extend(data)
            cursor += len(data)
        self._reassembled_cache = bytes(out)
        return self._reassembled_cache

# ---------------------------------------------------------------------------
# Hermit framing & opcode decode
# ---------------------------------------------------------------------------

def iter_hermit_packets(stream_bytes: bytes):
    """Gera (offset_in_stream, raw_cipher_packet, plain_packet, opcode)."""
    i = 0
    n = len(stream_bytes)
    while i + 16 <= n:
        # Primeiro, le o comprimento a partir do campo [6..7] cifrado -
        # mas o header de length [6..7] *tambem* esta sob a cifra (i>=4).
        # Entao decifra apenas o header (16 bytes) para descobrir length.
        hdr_cipher = stream_bytes[i:i + 16]
        hdr_plain = decrypt_hermit_stream(hdr_cipher, start_index=0)
        try:
            crc_be, flags, pkt_len, session_id, pkt_id = struct.unpack(
                ">IHHII", hdr_plain
            )
        except struct.error:
            break
        if pkt_len < 16 or pkt_len > 65535:
            # Resync: tenta avancar 1 byte
            i += 1
            continue
        if i + pkt_len > n:
            # Nao recebemos o pacote completo; espera mais dados
            break
        full_cipher = stream_bytes[i:i + pkt_len]
        full_plain = decrypt_hermit_stream(full_cipher, start_index=0)
        yield i, full_cipher, full_plain, pkt_id
        i += pkt_len
    # bytes nao consumidos (<16 ou truncados) sao descartados

# ---------------------------------------------------------------------------
# Payload decoders (best-effort para opcodes conhecidos)
# ---------------------------------------------------------------------------

def decode_payload(opcode: int, payload: bytes) -> Optional[dict]:
    try:
        if opcode == 0x110112 and len(payload) >= 6:
            rc = struct.unpack("<H", payload[0:2])[0]
            acc = struct.unpack("<I", payload[2:6])[0]
            return {"result_code": rc, "account_id": acc}
        if opcode == 0x110102 and len(payload) >= 6:
            rc = struct.unpack("<H", payload[0:2])[0]
            acc = struct.unpack("<I", payload[2:6])[0]
            return {"result_code": rc, "account_id": acc}
        if opcode == 0x210101 and len(payload) >= 24:
            acc, rank, exp, gold, cash = struct.unpack("<IIQII", payload[:24])
            return {"account_id": acc, "rank": rank, "exp": exp,
                    "gold": gold, "cash": cash}
        if opcode == 0x210111 and len(payload) >= 4:
            cnt = struct.unpack("<I", payload[:4])[0]
            return {"item_count": cnt}
        if opcode == 0x220101 and len(payload) >= 4:
            cnt = struct.unpack("<I", payload[:4])[0]
            return {"server_count": cnt}
        if opcode == 0x220102 and len(payload) >= 4:
            cnt = struct.unpack("<I", payload[:4])[0]
            return {"channel_count": cnt}
    except Exception:
        return None
    return None

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="District 187 PCAP Hermit decoder (anti-cheat safe)"
    )
    ap.add_argument("pcap_path", help="Arquivo PCAP ou PCAPNG")
    ap.add_argument("--output", help="JSONL de saida (default: <pcap>.jsonl)")
    ap.add_argument("--server-ip", default="179.61.147.154",
                    help="IP do servidor oficial (default: 179.61.147.154)")
    ap.add_argument("--port", type=int, default=13000,
                    help="Porta TCP do servidor (default: 13000)")
    ap.add_argument("--schema", default=DEFAULT_SCHEMA,
                    help="Caminho do d187_protocol_schema.json")
    ap.add_argument("--mock-server", default=MOCK_SERVER,
                    help="Caminho do d187-mock-server.py (para detectar "
                         "opcodes nao-cobertos)")
    args = ap.parse_args()

    pcap = args.pcap_path
    if not os.path.exists(pcap):
        print(f"[ERRO] PCAP nao encontrado: {pcap}", file=sys.stderr)
        sys.exit(2)

    out_path = args.output or (pcap + ".jsonl")

    opcode_map = load_opcode_map(args.schema)
    handled = load_handled_opcodes(args.mock_server)

    # Streams: (c_ip, c_port, s_ip, s_port) -> {"c2s": TcpStream, "s2c": TcpStream,
    #                                           "first_ts": float}
    streams: Dict[Tuple[str, int, str, int], dict] = {}

    reader = PcapReader(pcap)
    frame_count = 0
    tcp_count = 0
    for ts, linktype, raw in reader:
        frame_count += 1
        parsed = parse_frame(linktype, raw)
        if parsed is None:
            continue
        s_ip, s_port, d_ip, d_port, seq, ack, flags, payload = parsed
        # Filtrar pelo 4-tuple com servidor alvo
        if d_ip == args.server_ip and d_port == args.port:
            key = (s_ip, s_port, d_ip, d_port)
            direction = "C2S"
        elif s_ip == args.server_ip and s_port == args.port:
            key = (d_ip, d_port, s_ip, s_port)
            direction = "S2C"
        else:
            continue
        tcp_count += 1
        entry = streams.setdefault(key, {
            "c2s": TcpStream(), "s2c": TcpStream(), "first_ts": ts
        })
        entry[direction.lower()].add_segment(seq, payload)
    reader.close()

    print(f"[info] frames lidos: {frame_count}")
    print(f"[info] segmentos TCP no 4-tuple alvo: {tcp_count}")
    print(f"[info] streams observados: {len(streams)}")

    # Decrypt + emit JSONL
    total_pkts = 0
    direction_counts = {"C2S": 0, "S2C": 0}
    opcode_counts: Dict[int, int] = defaultdict(int)
    opcode_direction: Dict[int, set] = defaultdict(set)

    with open(out_path, "w", encoding="utf-8") as outf:
        for key, entry in sorted(streams.items(), key=lambda kv: kv[1]["first_ts"]):
            c_ip, c_port, s_ip, s_port = key
            tcp_hdr = {
                "client": f"{c_ip}:{c_port}",
                "server": f"{s_ip}:{s_port}",
            }
            for dir_tag, stream_key in (("C2S", "c2s"), ("S2C", "s2c")):
                blob = entry[stream_key].reassemble()
                if not blob:
                    continue
                for off, cipher, plain, opcode in iter_hermit_packets(blob):
                    payload = plain[16:]
                    name = opcode_map.get(opcode,
                                          f"Opcode_0x{opcode:X}")
                    rec = {
                        "ts_iso": _dt.datetime.utcfromtimestamp(
                            entry["first_ts"]
                        ).isoformat() + "Z",
                        "stream": tcp_hdr,
                        "direction": dir_tag,
                        "stream_offset": off,
                        "opcode": opcode,
                        "opcode_hex": f"0x{opcode:X}",
                        "opcode_name": name,
                        "handled_by_mock_server": opcode in handled,
                        "length": len(plain),
                        "payload_hex": payload.hex(),
                        "payload_b64": base64.b64encode(payload).decode("ascii"),
                    }
                    decoded = decode_payload(opcode, payload)
                    if decoded is not None:
                        rec["payload_decoded"] = decoded
                    outf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    total_pkts += 1
                    direction_counts[dir_tag] += 1
                    opcode_counts[opcode] += 1
                    opcode_direction[opcode].add(dir_tag)

    # Summary
    print()
    print("=" * 76)
    print(" SUMARIO")
    print("=" * 76)
    print(f"  Pacotes Hermit decodificados : {total_pkts}")
    print(f"    C -> S                     : {direction_counts['C2S']}")
    print(f"    S -> C                     : {direction_counts['S2C']}")
    print(f"  JSONL                        : {out_path}")
    print()

    uniq = sorted(opcode_counts.keys())
    print(f"  Opcodes unicos vistos        : {len(uniq)}")
    for op in uniq:
        name = opcode_map.get(op, f"Opcode_0x{op:X}")
        dirs = ",".join(sorted(opcode_direction[op]))
        mark = " " if op in handled else "*"
        print(f"    {mark} 0x{op:08X}  {name:<60s}  x{opcode_counts[op]:<5d} [{dirs}]")

    not_handled = [op for op in uniq if op not in handled]
    if not_handled:
        print()
        print(f"  [NOVOS] Opcodes NAO cobertos por d187-mock-server.py: {len(not_handled)}")
        for op in not_handled:
            name = opcode_map.get(op, f"Opcode_0x{op:X}")
            print(f"    - 0x{op:08X}  {name}")

    # Family hotspots zero-handler
    zero_handler_families = ("NGuild", "NMailBox", "NMessanger",
                             "NTournament", "NMatchup_NInvite",
                             "NMatchup_NQuickMatch", "NMatchup_NAdvertise",
                             "NAchivement", "NAccount_NCharCreate")
    hits: Dict[str, List[int]] = defaultdict(list)
    for op in uniq:
        name = opcode_map.get(op, "")
        for fam in zero_handler_families:
            if fam in name:
                hits[fam].append(op)
                break
    if hits:
        print()
        print("  [FAMILIAS ZERO-HANDLER AGORA COM DADOS]")
        for fam, ops in hits.items():
            print(f"    {fam}: {len(ops)} opcode(s)")
            for op in ops:
                print(f"      0x{op:08X}  {opcode_map.get(op, '')}")

    print()
    print("Pronto. Use 'jq' no JSONL para analise:")
    print(f"  jq -c 'select(.direction==\"S2C\") | {{op:.opcode_hex,name:.opcode_name}}' {out_path}")
    print()

if __name__ == "__main__":
    main()
