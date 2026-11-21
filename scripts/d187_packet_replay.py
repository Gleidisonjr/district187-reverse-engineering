#!/usr/bin/env python3
"""
District 187: Sin Streets — Hermit TCP Session Packet Replayer
Objective : Replay the SERVER->CLIENT side of a captured MITM session to a fresh
            TheRaw.exe connection, allowing repeatable testing without a live server.
Input     : MITM capture file produced by scripts/d187_proxy_sniffer.py (.jsonl),
            one JSON object per line.
            Two log formats are accepted:
              a) "decoded" entries  → {"direction":"S2C","opcode":"0x210101",
                                       "payload_hex":"..."}  (already decrypted)
              b) "raw" entries      → {"direction":"S2C","opcode":"raw",
                                       "payload_hex":"<full encrypted wire bytes hex>"}
Output    : Packets sent over TCP to TheRaw.exe; pretty-printed to stdout.

Usage examples:
  python d187_packet_replay.py --capture mitm_sniff_20261120.jsonl
  python d187_packet_replay.py --capture foo.jsonl --dry-run
  python d187_packet_replay.py --capture foo.jsonl --filter 0x210101
  python d187_packet_replay.py --capture foo.jsonl --delay 0 --port 12000
"""

import argparse
import json
import os
import socket
import struct
import sys
import time

# ---------------------------------------------------------------------------
# Hermit cipher (identical to d187_proxy_sniffer / d187_protocol)
# ---------------------------------------------------------------------------

def _build_crc32_table():
    table = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = 0xEDB88320 ^ (c >> 1) if (c & 1) else (c >> 1)
        table.append(c)
    return table

CRC32_TABLE = _build_crc32_table()

KEY_BYTE = 0x0F  # Initial session key (stays constant in mock/replay sessions)


def hermit_decrypt(data: bytes, key: int = KEY_BYTE) -> bytes:
    """Decrypt a raw Hermit TCP frame (bytes 4+ are XOR-masked)."""
    buf = bytearray(data)
    for i in range(4, len(buf)):
        buf[i] = data[i] ^ (CRC32_TABLE[i & 0xFF] & 0xFF) ^ key
    return bytes(buf)


def crc32_hermit(data: bytes) -> int:
    """CRC32 over data[4:] (matches the first 4-byte checksum field)."""
    crc = 0xFFFFFFFF
    for b in data[4:]:
        crc = (crc >> 8) ^ CRC32_TABLE[(crc ^ b) & 0xFF]
    return crc ^ 0xFFFFFFFF


def build_hermit_frame(opcode: int, payload: bytes, seq: int,
                       session_id: int = 0x00000001, key: int = KEY_BYTE) -> bytes:
    """
    Build a fully encrypted Hermit TCP frame ready to send.

    Wire header (16 bytes, Big-Endian):
      bytes 0-3  : CRC32 checksum (computed over encrypted bytes [4:])
      bytes 4-5  : sequence number (uint16)
      bytes 6-7  : total packet length (uint16, header+payload)
      bytes 8-11 : session ID (uint32)
      bytes 12-15: opcode / packet ID (uint32)
    """
    total_len = 16 + len(payload)
    # Build plain header body (bytes 4-15) + payload, then XOR-encrypt everything
    plain = struct.pack('>HHII', seq, total_len, session_id, opcode) + payload

    # Encrypt plain in-place (key applies from byte index 4 of the final frame)
    enc_body = bytearray(plain)
    for i in range(len(enc_body)):
        wire_offset = i + 4          # offset in the final 16-byte-header frame
        enc_body[i] = plain[i] ^ (CRC32_TABLE[wire_offset & 0xFF] & 0xFF) ^ key

    # Compute CRC32 over encrypted bytes [4:] (the standard Hermit checksum)
    crc_input = bytes(enc_body)
    crc = 0xFFFFFFFF
    for b in crc_input:
        crc = (crc >> 8) ^ CRC32_TABLE[(crc ^ b) & 0xFF]
    crc ^= 0xFFFFFFFF

    return struct.pack('>I', crc) + bytes(enc_body)


# ---------------------------------------------------------------------------
# Known opcode names (from d187_proxy_sniffer / d187-mock-server)
# ---------------------------------------------------------------------------

KNOWN_OPCODES = {
    0x20080: "HERMIT_HANDSHAKE_REQ",
    0x20081: "HERMIT_HANDSHAKE_RES",
    0x20082: "HERMIT_HANDSHAKE_ACK",
    0x20083: "HERMIT_HANDSHAKE_PONG",
    0x20084: "HERMIT_KEEPALIVE",
    0x20090: "HERMIT_PING",
    0x110101: "CQ_Login",
    0x110102: "SA_Login",
    0x110111: "CQ_JoyGameLogin",
    0x110112: "SA_JoyGameLogin",
    0x110124: "CQ_Join",
    0x110125: "SA_Join",
    0x210101: "SN_UserInfo",
    0x210103: "SN_Record",
    0x210105: "SN_RankingInfo",
    0x210111: "SN_ItemList",
    0x210113: "SN_SlotInfo",
    0x210121: "SN_LockEnd",
    0x220101: "SN_ServerInfo",
    0x220102: "SN_ChannelList",
    0x220107: "SN_GroupList",
    0x220108: "SN_ServerList",
    0x220111: "CQ_EnterUser",
    0x220112: "SA_EnterUser",
    0x220201: "CQ_CreateRoom",
    0x220202: "SA_CreateRoom",
    0x220203: "SN_Info",
    0x220231: "CQ_EnterRoom",
    0x220232: "SA_EnterRoom",
    0x220233: "SN_UserList",
    0x220234: "CQ_LeaveRoom",
    0x220301: "CN_StartButton",
    0x220311: "CQ_ChangeTeam",
    0x220312: "SA_ChangeTeam",
    0x220313: "SN_ChangeTeam",
    0x220314: "CQ_StartGame",
    0x220319: "SN_ChangeLeader",
    0x222101: "CN_PlayReadyButton",
    0x222103: "CN_PlayStartButton (F5)",
    0x222111: "SN_BaseRoomInfo",
    0x222112: "SN_BaseUserList",
    0x420303: "SN_HostConnect",
    0x420310: "SN_BattleStart",
    0x240101: "CQ_EquipOpen",
    0x240102: "SA_EquipOpen",
    0x230124: "SN_Kill",
    0x230136: "SN_Bomb",
    0x5A0101: "APEX_HEARTBEAT_REQ",
    0x5A0102: "APEX_HEARTBEAT_ACK",
}

# Control packets (sent by the server during handshake, seq = 0)
CONTROL_OPCODES = {0x20081, 0x20083, 0x20084}


def opcode_name(opcode: int) -> str:
    return KNOWN_OPCODES.get(opcode, f"0x{opcode:X}")


def is_control_packet(opcode: int) -> bool:
    return (opcode & 0xFFFFFF00) == 0x00020000


# ---------------------------------------------------------------------------
# JSONL capture parser
# ---------------------------------------------------------------------------

def parse_capture(path: str) -> list:
    """
    Parse a MITM capture .jsonl file.
    Returns a list of dicts representing each logged event.
    Filters to only the events that have meaningful data (skips empties).
    """
    entries = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, raw_line in enumerate(f, 1):
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                obj = json.loads(raw_line)
            except json.JSONDecodeError as e:
                print(f"[WARN] Line {lineno}: JSON parse error: {e}", file=sys.stderr)
                continue
            entries.append(obj)
    return entries


def extract_server_packets(entries: list, filter_opcode: int = None) -> list:
    """
    From the flat list of capture entries, extract S2C packets with their decoded
    opcode and clean payload.

    Returns list of dicts:
      { 'opcode': int, 'payload': bytes, 'name': str, 'raw_wire': bytes }
    """
    packets = []
    for entry in entries:
        direction = entry.get("direction", "")
        if direction != "S2C":
            continue

        opcode_str = entry.get("opcode", "raw")
        payload_hex = entry.get("payload_hex", "")
        if not payload_hex:
            continue

        raw_wire = bytes.fromhex(payload_hex)

        # --- Case A: pre-decoded entry (opcode is a hex string like "0x210101")
        if opcode_str != "raw":
            try:
                opcode = int(opcode_str, 16)
            except ValueError:
                continue
            # payload_hex in decoded entries is the payload AFTER the 16-byte header
            payload = raw_wire
        else:
            # --- Case B: raw encrypted wire bytes — decrypt and parse header
            if len(raw_wire) < 16:
                continue
            decrypted = hermit_decrypt(raw_wire)
            try:
                _crc, _seq, _pkt_len, _sess_id, opcode = struct.unpack('>IHHII', decrypted[:16])
            except struct.error:
                continue
            payload = decrypted[16:]

        if filter_opcode is not None and opcode != filter_opcode:
            continue

        packets.append({
            "opcode": opcode,
            "payload": payload,
            "name": opcode_name(opcode),
            "raw_wire": raw_wire,
        })

    return packets


# ---------------------------------------------------------------------------
# Handshake helper (must complete before replaying game packets)
# ---------------------------------------------------------------------------

def perform_handshake(sock: socket.socket) -> bool:
    """
    Minimal Hermit handshake:
      Client → 0x20080 (Handshake Request)
      Server → 0x20081 (Handshake Response)   [we send this]
      Client → 0x20082 (ACK)
      Server → 0x20083 (Pong)                 [we send this]

    Returns True if handshake succeeded, False on timeout/error.
    """
    sock.settimeout(5.0)

    # 1. Wait for client's 0x20080 (Handshake Request, 20 bytes encrypted)
    try:
        data = sock.recv(4096)
    except socket.timeout:
        print("[ERR] Timeout waiting for client Handshake Request (0x20080)")
        return False

    if len(data) < 16:
        print(f"[ERR] Handshake Request too short ({len(data)}B)")
        return False

    plain = hermit_decrypt(data)
    try:
        _crc, _seq, _pkt_len, _sess_id, pkt_id = struct.unpack('>IHHII', plain[:16])
    except struct.error:
        print("[ERR] Malformed Handshake Request")
        return False

    if pkt_id != 0x20080:
        print(f"[WARN] Expected 0x20080, got 0x{pkt_id:X}")

    # Echo back the client timestamp (DWORDs in payload at offset 16)
    client_ts = 0
    if len(plain) >= 20:
        client_ts = struct.unpack('>I', plain[16:20])[0]

    # 2. Send 0x20081 (Handshake Response) — seq=0 for control packets
    #    DW0=server seed, DW1=echo client_ts, DW2=0, DW3=session key LE
    res_payload = struct.pack('>III', 0xDEADBEEF, client_ts, 0) + struct.pack('<I', 0x0F)
    res_frame = build_hermit_frame(0x20081, res_payload, seq=0, session_id=0x00000001)
    sock.sendall(res_frame)
    print("[HS ] → 0x20081 Handshake Response")

    # 3. Wait for client's 0x20082 (ACK)
    try:
        data = sock.recv(4096)
    except socket.timeout:
        print("[ERR] Timeout waiting for Handshake ACK (0x20082)")
        return False

    plain = hermit_decrypt(data)
    if len(plain) >= 16:
        _c, _s, _l, _si, pkt_id = struct.unpack('>IHHII', plain[:16])
        if pkt_id != 0x20082:
            print(f"[WARN] Expected ACK 0x20082, got 0x{pkt_id:X}")
        else:
            print("[HS ] ← 0x20082 Handshake ACK received")

    # 4. Send 0x20083 (Pong / Session OK) — seq=0
    pong_payload = struct.pack('>I', 0x00000000)
    pong_frame = build_hermit_frame(0x20083, pong_payload, seq=0, session_id=0x00000001)
    sock.sendall(pong_frame)
    print("[HS ] → 0x20083 Handshake Pong")

    sock.settimeout(None)
    return True


# ---------------------------------------------------------------------------
# Main replay logic
# ---------------------------------------------------------------------------

def replay(capture_path: str,
           delay_ms: int = 50,
           filter_opcode: int = None,
           dry_run: bool = False,
           port: int = 12000):
    """
    Load a MITM capture and replay the S2C (server-to-client) packets
    to a waiting TheRaw.exe connection on the given port.
    """
    print("=" * 70)
    print("  District 187 — Hermit TCP Packet Replayer")
    print(f"  Capture : {capture_path}")
    print(f"  Filter  : {'ALL' if filter_opcode is None else f'0x{filter_opcode:X}'}")
    print(f"  Delay   : {delay_ms} ms")
    print(f"  Mode    : {'DRY-RUN (no network)' if dry_run else f'LIVE → 127.0.0.1:{port}'}")
    print("=" * 70)

    if not os.path.isfile(capture_path):
        print(f"[ERR] Capture file not found: {capture_path}")
        sys.exit(1)

    entries = parse_capture(capture_path)
    print(f"[*] Parsed {len(entries)} log entries from capture")

    packets = extract_server_packets(entries, filter_opcode=filter_opcode)
    print(f"[*] Extracted {len(packets)} S2C packets to replay")
    print()

    if not packets:
        print("[!] No S2C packets matched — nothing to replay.")
        return

    # --- Dry-run: just print the packet list and exit
    if dry_run:
        for i, pkt in enumerate(packets):
            opcode = pkt["opcode"]
            name = pkt["name"]
            payload_len = len(pkt["payload"])
            print(f"  [{i+1:3d}] 0x{opcode:06X}  {name:<35}  payload={payload_len}B")
        print()
        print(f"[DRY-RUN] {len(packets)} packets would be sent.")
        return

    # --- Live mode: listen for a client connection and replay
    listen_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listen_sock.bind(("0.0.0.0", port))
    except OSError as e:
        print(f"[ERR] Cannot bind to port {port}: {e}")
        sys.exit(1)
    listen_sock.listen(1)
    print(f"[*] Listening on 0.0.0.0:{port} — waiting for TheRaw.exe to connect...")

    try:
        conn, addr = listen_sock.accept()
    except KeyboardInterrupt:
        print("\n[!] Interrupted.")
        return
    finally:
        listen_sock.close()

    print(f"[+] Client connected from {addr}")

    if not perform_handshake(conn):
        print("[ERR] Handshake failed — aborting.")
        conn.close()
        return

    print(f"\n[*] Starting replay of {len(packets)} packets ...\n")

    # Sequence counter — starts at 1, increments for every non-control packet
    seq = 0
    delay_s = delay_ms / 1000.0

    try:
        for i, pkt in enumerate(packets):
            opcode = pkt["opcode"]
            payload = pkt["payload"]
            name = pkt["name"]

            # Assign fresh sequence number
            if not is_control_packet(opcode):
                seq = (seq + 1) & 0xFFFF
                frame_seq = seq
            else:
                frame_seq = 0

            # Build and send the re-encrypted frame
            frame = build_hermit_frame(opcode, payload, seq=frame_seq)

            indicator = "[→]"
            print(f"  {indicator} #{i+1:3d}  0x{opcode:06X}  {name:<35}  "
                  f"payload={len(payload):4d}B  seq={frame_seq}")

            conn.sendall(frame)

            if delay_ms > 0 and i < len(packets) - 1:
                time.sleep(delay_s)

    except (BrokenPipeError, ConnectionResetError) as e:
        print(f"\n[!] Connection closed by client: {e}")
    except KeyboardInterrupt:
        print("\n[!] Replay interrupted by user.")
    finally:
        conn.close()

    print(f"\n[*] Replay complete. {min(i+1, len(packets))}/{len(packets)} packets sent.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="District 187 — Hermit TCP Packet Replayer (S2C side)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Dry-run: parse and list captured packets without sending
  python d187_packet_replay.py --capture mitm_sniff_20261120.jsonl --dry-run

  # Replay all S2C packets with 100ms delay
  python d187_packet_replay.py --capture mitm_sniff_20261120.jsonl --delay 100

  # Replay only SN_UserInfo (0x210101) packets instantly
  python d187_packet_replay.py --capture foo.jsonl --filter 0x210101 --delay 0

  # Replay to a non-default port
  python d187_packet_replay.py --capture foo.jsonl --port 12001
""",
    )
    parser.add_argument("--capture", required=True,
                        help="Path to MITM capture .jsonl file")
    parser.add_argument("--delay", type=int, default=50,
                        help="Inter-packet delay in ms (default: 50, 0=instant)")
    parser.add_argument("--filter", default=None, dest="filter_opcode",
                        help="Only replay packets matching this opcode (hex, e.g. 0x210101)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Parse and display packets without sending")
    parser.add_argument("--port", type=int, default=12000,
                        help="TCP port to listen on (default: 12000)")
    args = parser.parse_args()

    filter_opcode = None
    if args.filter_opcode:
        try:
            filter_opcode = int(args.filter_opcode, 16)
        except ValueError:
            print(f"[ERR] Invalid opcode filter: {args.filter_opcode}")
            sys.exit(1)

    replay(
        capture_path=args.capture,
        delay_ms=args.delay,
        filter_opcode=filter_opcode,
        dry_run=args.dry_run,
        port=args.port,
    )


if __name__ == "__main__":
    main()
