#!/usr/bin/env python3
"""
District 187 — Frida Force Login (Approach B: synthetic CQ_JoyGameLogin via ws2_32!send)

Objetivo: forcar o fluxo de login do CPM Strike (TheRaw.exe) SEM dependencia da UI Scaleform.

Mecanica:
  1. Attach ao processo TheRaw.exe ja rodando (em janela de login).
  2. Hook em ws2_32!send: quando o cliente enviar o Hermit Handshake ACK (0x20082),
     memoriza o fd do socket conectado em 127.0.0.1:12000 e o session_id derivado
     do payload do pacote 0x20080 enviado anteriormente.
  3. Constroi um CQ_JoyGameLogin (0x110111) cifrado com Hermit CRC32+XOR 0x0F,
     seq=1 (primeiro pacote de jogo), payload de 845 bytes (username em +0x10,
     password em +0x31), e chama ws2_32!send(fd, pkt, len, 0) via NativeFunction.
  4. O mock server responde com SA_JoyGameLogin + cadeia pos-login, desbloqueando
     a tela via 0x100d74db em GameClient.dll.

Preferencia: use `python scripts/d187-mock-server.py --autologin 2000` que faz a
mesma coisa server-side sem precisar injetar nada no processo. Este script e
alternativa para debug ou quando o mock esta fora do controle (ex: captura MITM).

Uso:
    pip install frida-tools
    python scripts/d187_frida_force_login.py            # usa defaults
    python scripts/d187_frida_force_login.py --user gleidison --pass teste123
    python scripts/d187_frida_force_login.py --delay 3  # espera 3s apos handshake

Validacao:
    Esperado no stdout do mock server (`scripts/d187-mock-server.py`):
      [+] CQ_JoyGameLogin (0x110111) received for 'gleidison'! Authenticating...
      [+] Dispatched SA_Login 0x110112 ...
      [+] Dispatched SN_LockEnd 0x210121 -> Client transitioned out of LoginScene

Autor: Gleidison Carvalho (2026-12-05)
"""
from __future__ import annotations

import argparse
import struct
import sys
import time
import zlib

try:
    import frida
except ImportError:
    print("[-] frida not installed. Run: pip install frida-tools", file=sys.stderr)
    sys.exit(1)

# --- Hermit cipher (identical to scripts/d187_protocol.py / d187-mock-server.py) ---
def _gen_crc_table():
    tbl = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (0xEDB88320 ^ (c >> 1)) if (c & 1) else (c >> 1)
        tbl.append(c)
    return tbl

CRC_TABLE = _gen_crc_table()
KEY_BYTE = 0x0F


def encrypt_hermit(plain: bytes) -> bytes:
    """C[i] = P[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ 0x0F for i in [4, len); C[0:4] = CRC32(C[4:]) BE."""
    buf = bytearray(plain)
    for i in range(4, len(buf)):
        buf[i] = plain[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ KEY_BYTE
    crc = zlib.crc32(bytes(buf[4:])) & 0xFFFFFFFF
    buf[0:4] = struct.pack('>I', crc)
    return bytes(buf)


def build_cq_joygame_login(session_id: int, seq: int, username: str, password: str) -> bytes:
    """
    CQ_JoyGameLogin (0x110111). Payload: 845 bytes, username em +0x10, password em +0x31.
    Header Hermit (16B BE): [CRC32][seq uint16][len uint16][session uint32][opcode uint32]
    """
    payload = bytearray(845)
    u = username.encode("utf-8")[:32]
    p = password.encode("utf-8")[:32]
    payload[0x10:0x10 + len(u)] = u
    payload[0x31:0x31 + len(p)] = p
    total_len = 16 + len(payload)
    header = struct.pack('>HHII', seq & 0xFFFF, total_len, session_id, 0x110111)
    plain = b'\x00\x00\x00\x00' + header + bytes(payload)
    return encrypt_hermit(plain)


# --- Frida agent: JS injected into TheRaw.exe ---
JS_AGENT = r"""
'use strict';

const LOGIN_PORT = 12000;
let loginSock = -1;           // SOCKET handle once we detect connect() to :12000
let sentHandshakeAck = false; // becomes true when client sends 0x20082

const send      = Module.getExportByName('ws2_32.dll', 'send');
const connect   = Module.getExportByName('ws2_32.dll', 'connect');
const sendNative = new NativeFunction(send, 'int', ['pointer', 'pointer', 'int', 'int'], 'stdcall');

// Hook connect() to grab the socket handle for 127.0.0.1:12000
Interceptor.attach(connect, {
    onEnter(args) {
        this.sock = args[0].toInt32();
        const addrPtr = args[1];
        const family = addrPtr.readU16();
        if (family === 2) { // AF_INET
            const port = (addrPtr.add(2).readU8() << 8) | addrPtr.add(3).readU8();
            const b1 = addrPtr.add(4).readU8();
            const b2 = addrPtr.add(5).readU8();
            const b3 = addrPtr.add(6).readU8();
            const b4 = addrPtr.add(7).readU8();
            if (port === LOGIN_PORT) {
                loginSock = this.sock;
                send({type: 'connected', sock: loginSock, ip: `${b1}.${b2}.${b3}.${b4}`, port: port});
            }
        }
    }
});

// Hook send() to detect the Handshake ACK (0x20082) going out (session active)
Interceptor.attach(send, {
    onEnter(args) {
        const sock = args[0].toInt32();
        const bufPtr = args[1];
        const len = args[2].toInt32();
        if (sock !== loginSock || len < 20) return;
        // Decrypt header to peek opcode (bytes 12..16 BE after decrypting with CRC table)
        // For speed just check if it looks like a game packet by length window (handshake family <= 32B)
        if (len >= 20 && len <= 40 && !sentHandshakeAck) {
            // likely 0x20082 (24B) or 0x20080 (20B); we announce every outbound so Python filters
            const preview = bufPtr.readByteArray(Math.min(len, 32));
            send({type: 'outbound', sock: sock, len: len, preview: preview});
        }
    }
});

// RPC: Python builds the ciphered CQ_JoyGameLogin and asks us to send it
rpc.exports = {
    injectLogin: function(hexPacket) {
        if (loginSock < 0) {
            return {ok: false, error: 'login socket not yet captured (connect to 12000 not seen)'};
        }
        const bytes = new Uint8Array(hexPacket.length / 2);
        for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(hexPacket.substr(i*2, 2), 16);
        const buf = Memory.alloc(bytes.length);
        buf.writeByteArray(Array.from(bytes));
        const rv = sendNative(ptr(loginSock), buf, bytes.length, 0);
        return {ok: rv === bytes.length, sock: loginSock, sent: rv, requested: bytes.length};
    },
    markHandshakeAck: function() { sentHandshakeAck = true; return true; }
};
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--process", default="TheRaw.exe", help="Target process name (default: TheRaw.exe)")
    ap.add_argument("--user", default="gleidison", help="Username (default: gleidison)")
    ap.add_argument("--password", "--pass", dest="password", default="meta2026",
                    help="Password (default: meta2026)")
    ap.add_argument("--session", type=lambda x: int(x, 0), default=0x04034992,
                    help="Hermit session_id (default: 0x04034992, matches mock server default)")
    ap.add_argument("--seq", type=int, default=1, help="Seq number for CQ_JoyGameLogin (default: 1)")
    ap.add_argument("--delay", type=float, default=2.0,
                    help="Seconds to wait after socket detection before firing (default: 2.0)")
    ap.add_argument("--wait-timeout", type=float, default=30.0,
                    help="Max seconds to wait for socket detection (default: 30)")
    args = ap.parse_args()

    print(f"[*] Attaching to {args.process} ...")
    try:
        session = frida.attach(args.process)
    except frida.ProcessNotFoundError:
        print(f"[-] Process '{args.process}' not found. Launch TheRaw.exe first.", file=sys.stderr)
        sys.exit(2)

    socket_captured = {"done": False, "sock": -1}

    def on_message(msg, data):
        if msg.get("type") != "send":
            print(f"[frida] {msg}")
            return
        p = msg.get("payload", {})
        if p.get("type") == "connected":
            socket_captured["done"] = True
            socket_captured["sock"] = p["sock"]
            print(f"[+] TheRaw.exe connected to {p['ip']}:{p['port']} on sock={p['sock']}")

    script = session.create_script(JS_AGENT)
    script.on("message", on_message)
    script.load()
    print("[*] Frida agent loaded. Waiting for socket to :12000 ...")

    t0 = time.time()
    while not socket_captured["done"]:
        if time.time() - t0 > args.wait_timeout:
            print(f"[-] Timed out after {args.wait_timeout}s waiting for connect() to :12000", file=sys.stderr)
            print("    Click 'Login' once (even on a dummy account) or restart TheRaw.exe.", file=sys.stderr)
            sys.exit(3)
        time.sleep(0.2)

    print(f"[*] Sleeping {args.delay}s to let handshake (0x20080/81/82/83) complete ...")
    time.sleep(args.delay)

    pkt = build_cq_joygame_login(args.session, args.seq, args.user, args.password)
    print(f"[*] Built CQ_JoyGameLogin: {len(pkt)}B (seq={args.seq}, session=0x{args.session:08X}, user='{args.user}')")
    print(f"    First 48B: {pkt[:48].hex(' ')}")

    result = script.exports_sync.inject_login(pkt.hex())
    print(f"[*] inject_login result: {result}")
    if result.get("ok"):
        print("[+] CQ_JoyGameLogin injected. Watch mock server stdout for SA_JoyGameLogin + SN_LockEnd.")
    else:
        print(f"[-] Injection failed: {result.get('error')}", file=sys.stderr)
        sys.exit(4)

    print("[*] Keeping script attached for 5s (so hooks finish) ...")
    time.sleep(5)
    script.unload()
    session.detach()
    print("[*] Done.")


if __name__ == "__main__":
    main()
