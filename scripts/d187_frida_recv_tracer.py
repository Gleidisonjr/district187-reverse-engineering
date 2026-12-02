#!/usr/bin/env python3
"""
District 187 — TCP recv tracer (Frida).

Hooks ws2_32.dll!recv + WSARecv on TheRaw.exe. For each incoming packet,
decrypts with Hermit CRC32 stream cipher and extracts opcode. Logs every
opcode the client receives in time order, with lengths and sequence numbers.

Use to identify which Hermit opcode the client is waiting for to dismiss
the "OYUNA BASLA" round-start overlay.
"""
import os
import sys
import time
import struct
import binascii
import frida

# Hermit CRC32 cipher (matches mock server + TheRaw.exe 0x802a58 table)
_CRC_TABLE = []
for i in range(256):
    c = i
    for _ in range(8):
        c = 0xEDB88320 ^ (c >> 1) if c & 1 else c >> 1
    _CRC_TABLE.append(c)


def decrypt_hermit(cipher: bytes, key_byte: int = 0x0F) -> tuple[bytes, bool]:
    if len(cipher) < 16:
        return cipher, False
    expected = struct.unpack('>I', cipher[0:4])[0]
    actual = binascii.crc32(cipher[4:]) & 0xFFFFFFFF
    buf = bytearray(cipher)
    for i in range(4, len(buf)):
        buf[i] = cipher[i] ^ (_CRC_TABLE[i & 0xFF] & 0xFF) ^ key_byte
    return bytes(buf), expected == actual


# Known opcode → symbolic name
OPCODE_NAMES = {
    0x20081: "Handshake_Res",       0x20083: "Handshake_Pong",
    0x110112: "SA_Login",           0x110125: "SA_Join",
    0x210101: "SN_UserInfo",        0x210103: "SN_Record",
    0x210105: "SN_RankingInfo",     0x210111: "SN_ItemList",
    0x210113: "SN_SlotInfo",        0x210121: "SN_LockEnd",
    0x220101: "SN_ServerInfo",      0x220102: "SN_ChannelList",
    0x220107: "SN_GroupList",       0x220108: "SN_ServerList",
    0x220112: "SA_EnterUser",       0x220115: "SA_LeaveChannel",
    0x220202: "SA_CreateRoom",      0x220203: "SN_Info",
    0x220204: "SN_RoomList",        0x220232: "SA_EnterRoom",
    0x220233: "SN_UserList",        0x220235: "SA_LeaveUser",
    0x220236: "SN_LeaveUser",       0x220313: "SN_ChangeTeam",
    0x220315: "SA_TeamSwap",        0x220319: "SN_ChangeLeader",
    0x221401: "SN_Notice",          0x221501: "SN_MapEventInfo",
    0x222102: "SN_ReadyButtonFail", 0x222104: "SN_StartButtonFail",
    0x222111: "SN_BaseRoomInfo",    0x222112: "SN_BaseUserList",
    0x222114: "SN_BattleInfo",      0x222132: "SN_ExitButton",
    0x222143: "SN_ChangeWeapon",    0x222153: "SN_EndRoundPlayTime",
    0x222214: "SN_UserScore",       0x222221: "SN_GameFinalResult",
    0x222241: "SN_MapEventReward",  0x223103: "SN_CompleteMatching",
    0x240102: "SA_EquipOpen",       0x310201: "SN_MailboxInfo",
    0x310202: "SN_Mail",            0x310301: "SN_GiftInfo",
    0x320101: "SN_FriendList",      0x320102: "SN_FriendLoad",
    0x420303: "SN_HostConnect",     0x420310: "SN_BattleStart",
    0x5A0102: "SN_ApexHeartbeat",
}

JS = r"""
'use strict';

function hookRecv(fnName) {
    const ptr_ = Module.findGlobalExportByName(fnName);
    if (!ptr_) { send({evt:'warn', msg:'missing ' + fnName}); return; }
    send({evt:'install', fn:fnName, addr:ptr_.toString(16)});

    Interceptor.attach(ptr_, {
        onEnter: function(args) {
            this.sock = args[0].toInt32();
            if (fnName === 'recv') {
                this.buf = args[1];
                this.len = args[2].toInt32();
            } else {  // WSARecv(s, LPWSABUF, dwBufCount, lpNumBytes, lpFlags, lpOverlapped, completion)
                try {
                    const wsabuf = args[1];
                    this.wsabuf_len = wsabuf.readU32();
                    this.buf = wsabuf.add(4).readPointer();
                    this.len = this.wsabuf_len;
                } catch (e) { this.buf = null; }
            }
        },
        onLeave: function(retval) {
            const r = retval.toInt32();
            if (r <= 0 || !this.buf) return;
            try {
                const n = Math.min(r, this.len, 4096);
                const bytes = this.buf.readByteArray(n);
                send({evt:'recv', fn:fnName, sock:this.sock, n:r}, bytes);
            } catch (e) {
                send({evt:'err', msg:e.message});
            }
        }
    });
}

hookRecv('recv');
hookRecv('WSARecv');
send({evt:'ready'});
"""


def main():
    proc = sys.argv[1] if len(sys.argv) > 1 else "TheRaw.exe"
    out = sys.argv[2] if len(sys.argv) > 2 else "sessions/recv_opcodes.log"
    try:
        sess = frida.attach(proc)
    except frida.ProcessNotFoundError:
        print(f"[ERR] process {proc} not found")
        sys.exit(1)

    log_f = open(out, "w", encoding="utf-8")
    def L(s):
        print(s, flush=True)
        log_f.write(s + "\n")
        log_f.flush()

    t0 = time.time()
    pending = bytearray()  # simple TCP reassembly buffer

    def handle_bytes(raw: bytes):
        nonlocal pending
        pending.extend(raw)
        while len(pending) >= 16:
            # Hermit framing: first 4 bytes = CRC of rest, so we need length
            # from header offset +8 (BE uint16 is length per our mock). Try that.
            # Our header layout: >I H H I I = crc, seq, len, sid, pkt_id (lengths 4+2+2+4+4=16)
            # BUT the decrypted layout. Raw bytes are cipher. Only crc at 0..4 is cleartext.
            # Need to peek length. In our mock: cleartext bytes 4..6 are seq (BE), 6..8 is len/flags.
            # cipher[4..] is encrypted. We decrypt with position-dependent table + xor key.
            # Simplest robust approach: decrypt enough to see length, then re-check length.
            # The entire buffer is one or more concatenated Hermit packets. Each packet length is at
            # offset +8..+10 (BE uint16) in DECRYPTED form. Decrypt first 16 bytes to find length.
            trial = bytearray(pending[:16])
            for i in range(4, 16):
                trial[i] = pending[i] ^ (_CRC_TABLE[i & 0xFF] & 0xFF) ^ 0x0F
            # Header: >I H H I I crc, seq, len, sid, pkt_id
            try:
                _crc, seq, length, sid, pkt_id = struct.unpack('>IHHII', bytes(trial))
            except struct.error:
                del pending[:1]
                continue
            if length < 16 or length > 65535:
                del pending[:1]
                continue
            if len(pending) < length:
                return  # wait more bytes
            # We have a full packet
            pkt = bytes(pending[:length])
            plain, crc_ok = decrypt_hermit(pkt)
            del pending[:length]
            try:
                _, seq2, len2, sid2, oc = struct.unpack('>IHHII', plain[:16])
            except Exception:
                continue
            name = OPCODE_NAMES.get(oc, "?")
            flag = "" if crc_ok else "  (CRC_BAD)"
            elapsed = time.time() - t0
            L(f"[+{elapsed:6.2f}s] opcode=0x{oc:06X} {name:<24} len={len2:<5} seq={seq2:<5} sid=0x{sid2:X}{flag}")

    def on_msg(m, data):
        pl = m.get("payload", {}) if m["type"] == "send" else {}
        evt = pl.get("evt") if isinstance(pl, dict) else None
        if evt == "install":
            L(f"[hook] {pl['fn']} @ 0x{pl['addr']}")
        elif evt == "ready":
            L(f"[ready] tracer live — waiting for packets...")
        elif evt == "recv" and data:
            handle_bytes(bytes(data))
        elif evt == "warn":
            L(f"[warn] {pl.get('msg')}")
        elif evt == "err":
            L(f"[err]  {pl.get('msg')}")
        elif m["type"] == "error":
            L(f"[frida] {m.get('stack', m)}")

    script = sess.create_script(JS)
    script.on("message", on_msg)
    script.load()

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        script.unload()
        sess.detach()
        log_f.close()


if __name__ == "__main__":
    main()
