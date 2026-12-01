"""
d187_frida_server_probe.py
Objetivo  : Diagnóstico server-side do bug UDP World-Entry do District 187.
Input     : TheRawServer.exe rodando na porta 27888.
Output    : targets/district-187/traffic/server_probe_<ts>.jsonl (JSONL, um evento/linha)

Hooks instalados (via Frida, attach ao processo TheRawServer.exe):
  1. ws2_32!bind          — confirma que porta 27888 foi bindada
  2. ws2_32!recvfrom      — cada datagrama UDP recebido (src IP:port, primeiros 32 bytes)
  3. ws2_32!sendto        — cada datagrama UDP enviado (dst IP:port, primeiros 32 bytes)
  4. GameServer.dll + 0x4FD10 (CGameServerShell::OnAddClient) — LithTech LTGUID handshake aceito

Uso:
  python scripts/d187_frida_server_probe.py attach
  python scripts/d187_frida_server_probe.py --pid 1234
  python scripts/d187_frida_server_probe.py --help

Dependências: frida, frida-tools  (pip install frida frida-tools)
"""

import frida
import sys
import os
import json
import time
import argparse
import struct

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR  = os.path.join(BASE_DIR, "targets", "district-187", "traffic")
os.makedirs(OUT_DIR, exist_ok=True)

PROCESS_NAME = "TheRawServer.exe"

# RVA of CGameServerShell::OnAddClient in GameServer.dll (slot 15, confirmed via RTTI)
ONADD_CLIENT_RVA = 0x4FD10

# ----------------------------------------------------------------------------
# Frida JS script — injected into TheRawServer.exe
# ----------------------------------------------------------------------------
JS_SCRIPT = r"""
"use strict";

var _out = [];
var _startTs = Date.now();

function ts() {
    return ((Date.now() - _startTs) / 1000.0).toFixed(3);
}

function hex(buf, maxBytes) {
    var n = Math.min(buf.byteLength, maxBytes || 32);
    var out = "";
    for (var i = 0; i < n; i++) {
        var b = buf.readU8(i);
        out += ("0" + b.toString(16)).slice(-2);
        if (i < n-1) out += " ";
    }
    return out;
}

function emit(evt) {
    evt.t = parseFloat(ts());
    send(JSON.stringify(evt));
}

// -------------------------------------------------------------------------
// ws2_32.dll hooks
// -------------------------------------------------------------------------
var ws2 = Module.findExportByName("ws2_32.dll", "bind");
if (ws2) {
    Interceptor.attach(ws2, {
        onEnter: function(args) {
            this.sock = args[0].toInt32();
            // struct sockaddr_in: family(2), port(2 BE), addr(4)
            var sa = args[1];
            var family = sa.readU16();
            if (family === 2) { // AF_INET
                var portBE = sa.add(2).readU16();
                var port = ((portBE & 0xFF) << 8) | ((portBE >> 8) & 0xFF);
                var a = sa.add(4);
                var ip = a.readU8() + "." + a.add(1).readU8() + "." +
                         a.add(2).readU8() + "." + a.add(3).readU8();
                this.bindPort = port;
                emit({ ev:"bind_enter", sock:this.sock, port:port, ip:ip });
            }
        },
        onLeave: function(ret) {
            emit({ ev:"bind_ret", sock:this.sock, port:this.bindPort||0, ret:ret.toInt32() });
        }
    });
}

var recvfrom = Module.findExportByName("ws2_32.dll", "recvfrom");
if (recvfrom) {
    Interceptor.attach(recvfrom, {
        onEnter: function(args) {
            this.sock = args[0].toInt32();
            this.buf  = args[1];
            this.len  = args[2].toInt32();
            this.from = args[4];
        },
        onLeave: function(ret) {
            var n = ret.toInt32();
            if (n <= 0) return;
            var src_ip = "?", src_port = 0;
            if (!this.from.isNull()) {
                var sa = this.from;
                var family = sa.readU16();
                if (family === 2) {
                    var portBE = sa.add(2).readU16();
                    src_port = ((portBE & 0xFF) << 8) | ((portBE >> 8) & 0xFF);
                    var a = sa.add(4);
                    src_ip = a.readU8()+"."+a.add(1).readU8()+"."+
                             a.add(2).readU8()+"."+a.add(3).readU8();
                }
            }
            var payload_hex = "";
            try {
                var view = this.buf.readByteArray(Math.min(n, 32));
                payload_hex = hex(Memory.wrap(ptr(this.buf).add(0), n > 32 ? 32 : n), 32);
            } catch(e) {}
            emit({ ev:"recvfrom", sock:this.sock, src:src_ip+":"+src_port,
                   bytes:n, hex:payload_hex });
        }
    });
}

var sendto = Module.findExportByName("ws2_32.dll", "sendto");
if (sendto) {
    Interceptor.attach(sendto, {
        onEnter: function(args) {
            var sock = args[0].toInt32();
            var buf  = args[1];
            var n    = args[2].toInt32();
            var sa   = args[4];
            var dst_ip = "?", dst_port = 0;
            if (!sa.isNull()) {
                var family = sa.readU16();
                if (family === 2) {
                    var portBE = sa.add(2).readU16();
                    dst_port = ((portBE & 0xFF) << 8) | ((portBE >> 8) & 0xFF);
                    var a = sa.add(4);
                    dst_ip = a.readU8()+"."+a.add(1).readU8()+"."+
                             a.add(2).readU8()+"."+a.add(3).readU8();
                }
            }
            var ph = "";
            try { ph = hex(buf, 32); } catch(e) {}
            emit({ ev:"sendto", sock:sock, dst:dst_ip+":"+dst_port, bytes:n, hex:ph });
        }
    });
}

// -------------------------------------------------------------------------
// GameServer.dll — CGameServerShell::OnAddClient @ RVA ONADD_RVA
// Fires when LithTech Jupiter EX UDP handshake succeeds (LTGUID matched).
// If this NEVER fires, root cause is LTGUID mismatch or firewall drop.
// -------------------------------------------------------------------------
var gsBase = Module.findBaseAddress("GameServer.dll");
if (gsBase) {
    var onAddClientAddr = gsBase.add(ONADD_RVA);
    emit({ ev:"gs_base", base: gsBase.toString(), onAddClient: onAddClientAddr.toString() });
    Interceptor.attach(onAddClientAddr, {
        onEnter: function(args) {
            emit({ ev:"OnAddClient", hClient: args[0].toString(),
                   note: "LithTech UDP handshake ACCEPTED — LTGUID matched" });
        }
    });
} else {
    emit({ ev:"warn", msg:"GameServer.dll NOT found in process — vtable hook from d187_server_host will cover this" });
}

emit({ ev:"probe_ready", hooks:["ws2_32:bind","ws2_32:recvfrom","ws2_32:sendto","GameServer:OnAddClient"] });
""".replace("ONADD_RVA", hex(ONADD_CLIENT_RVA))


# ----------------------------------------------------------------------------
# Host-side runner
# ----------------------------------------------------------------------------

def find_pid(name: str) -> int | None:
    for proc in frida.enumerate_processes():
        if proc.name.lower() == name.lower():
            return proc.pid
    return None


def run_probe(pid: int | None, name: str | None):
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(OUT_DIR, f"server_probe_{ts}.jsonl")
    print(f"[*] Writing events → {out_path}")
    out_f = open(out_path, "w", encoding="utf-8")

    def on_message(msg, _data):
        if msg["type"] == "send":
            payload = msg["payload"]
            line = payload if isinstance(payload, str) else json.dumps(payload)
            out_f.write(line + "\n")
            out_f.flush()
            # Pretty-print key events to stdout
            try:
                ev = json.loads(line) if isinstance(line, str) else payload
                e = ev.get("ev", "")
                t = ev.get("t", 0)
                if e == "probe_ready":
                    print(f"  [{t:.3f}] PROBE READY — hooks installed", flush=True)
                elif e == "bind_ret" and ev.get("port") == 27888 and ev.get("ret") == 0:
                    print(f"  [{t:.3f}] ✓ BIND port 27888 OK (sock={ev.get('sock')})", flush=True)
                elif e == "recvfrom":
                    print(f"  [{t:.3f}] RECV UDP {ev.get('bytes')}B from {ev.get('src')} | {ev.get('hex','')[:47]}", flush=True)
                elif e == "sendto":
                    print(f"  [{t:.3f}] SEND UDP {ev.get('bytes')}B to   {ev.get('dst')} | {ev.get('hex','')[:47]}", flush=True)
                elif e == "OnAddClient":
                    print(f"\n  [{t:.3f}] ★ OnAddClient FIRED — {ev.get('note')}\n", flush=True)
                elif e == "warn":
                    print(f"  [{t:.3f}] WARN: {ev.get('msg')}", flush=True)
                elif e == "gs_base":
                    print(f"  [{t:.3f}] GameServer.dll base={ev.get('base')} "
                          f"OnAddClient@{ev.get('onAddClient')}", flush=True)
            except Exception:
                pass
        elif msg["type"] == "error":
            print(f"[!] Frida error: {msg.get('description', msg)}", flush=True)

    # Attach
    try:
        if pid:
            session = frida.attach(pid)
            print(f"[+] Attached to PID {pid}")
        else:
            session = frida.attach(name)
            print(f"[+] Attached to '{name}'")
    except frida.ProcessNotFoundError:
        target = pid if pid else name
        print(f"[-] Process not found: {target}")
        print(f"    Make sure TheRawServer.exe is running (launch via D187_Launcher.bat first).")
        return

    script = session.create_script(JS_SCRIPT)
    script.on("message", on_message)
    script.load()

    print(f"[*] Listening for UDP events on TheRawServer.exe... (Ctrl+C to stop)")
    print(f"    Trigger F5 in-game to start a match and watch for:")
    print(f"      • RECV UDP — client's LithTech handshake arriving at port 27888")
    print(f"      • OnAddClient — LTGUID handshake accepted by engine")
    print(f"      • NO recvfrom lines → firewall drop or client not sending UDP")
    print()

    try:
        sys.stdin.read()
    except KeyboardInterrupt:
        pass
    finally:
        out_f.close()
        script.unload()
        session.detach()
        print(f"\n[+] Done. Events written to {out_path}")
        _summarize(out_path)


def _summarize(path: str):
    if not os.path.exists(path):
        return
    counts = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                ev = json.loads(line)
                e = ev.get("ev", "?")
                counts[e] = counts.get(e, 0) + 1
            except Exception:
                pass
    print("\n[Summary]")
    for e, n in sorted(counts.items()):
        print(f"  {e:<20} {n:>5} events")
    if counts.get("recvfrom", 0) == 0:
        print("\n  *** NO UDP received — client is NOT sending to 27888.")
        print("  Likely causes: firewall rule blocking loopback UDP, or ")
        print("  CMissionMgr::StartGameAsClient returned error before sending.")
        print("  → Run d187_frida_udp_probe.py on TheRaw.exe side to diagnose client.")
    if counts.get("OnAddClient", 0) == 0 and counts.get("recvfrom", 0) > 0:
        print("\n  *** UDP packets arrived but OnAddClient never fired.")
        print("  Likely cause: LTGUID mismatch (client GUID ≠ server 0xDF560590...).")
        print("  → Check CNetMgr+0x28 at runtime in TheRaw.exe to read actual client GUID.")


def main():
    ap = argparse.ArgumentParser(
        description="Frida server-side UDP probe for District 187 / TheRawServer.exe"
    )
    ap.add_argument("action", nargs="?", default="attach",
                    help="'attach' (auto-find TheRawServer.exe) or nothing")
    ap.add_argument("--pid", type=int, default=None, help="Attach to specific PID")
    args = ap.parse_args()

    pid = args.pid
    name = None
    if not pid:
        pid = find_pid(PROCESS_NAME)
        if pid:
            print(f"[*] Found {PROCESS_NAME} at PID {pid}")
        else:
            name = PROCESS_NAME
            print(f"[*] PID not found yet — will attach by name '{name}' (waiting for spawn)")

    run_probe(pid, name)


if __name__ == "__main__":
    main()
