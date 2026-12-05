#!/usr/bin/env python3
"""
Attach Frida to TheRaw.exe and trace all socket lifecycle calls:
  - WSASocketW/socket    -> socket created
  - connect              -> addr + port
  - send/WSASend/sendto  -> bytes sent (first 64)
  - recv/WSARecv         -> bytes received (first 64)
  - closesocket          -> who closed + backtrace

Purpose: diagnose why TheRaw.exe connects to Hermit (12000) and closes
in <1ms without sending the handshake request (0x20080). Captures the
exact function that calls closesocket post-connect.

Uso:
    python scripts/d187_frida_socket_trace.py <pid>
"""
import sys
import frida


SCRIPT = r"""
function resolveExport(mod, sym) {
    if (typeof Module.getExportByName === 'function')
        return Module.getExportByName(mod, sym);
    const m = Process.getModuleByName(mod);
    if (typeof m.getExportByName === 'function') return m.getExportByName(sym);
    return m.findExportByName(sym);
}

function describeAddr(p) {
    try {
        const m = Process.findModuleByAddress(p);
        if (m) return m.name + '+' + p.sub(m.base).toString();
    } catch (e) {}
    return p.toString();
}

function shortBt(ctx, limit) {
    try {
        return Thread.backtrace(ctx, Backtracer.FUZZY)
            .slice(0, limit || 8)
            .map(describeAddr);
    } catch (e) { return ['<bt err>']; }
}

function hexHead(ptr, n) {
    try {
        const bytes = new Uint8Array(ptr.readByteArray(Math.min(n, 64)));
        return Array.from(bytes).map(b => ('0' + b.toString(16)).slice(-2)).join(' ');
    } catch (e) { return '<read err>'; }
}

// connect: int connect(SOCKET s, const sockaddr *name, int namelen)
Interceptor.attach(resolveExport('ws2_32.dll', 'connect'), {
    onEnter(args) {
        const s = args[0].toInt32();
        const addr = args[1];
        try {
            const family = addr.readU16();
            if (family === 2) {  // AF_INET
                const port = (addr.add(2).readU8() << 8) | addr.add(3).readU8();
                const ip = [addr.add(4).readU8(), addr.add(5).readU8(),
                            addr.add(6).readU8(), addr.add(7).readU8()].join('.');
                send({ evt: 'connect', sock: s, ip: ip, port: port,
                       bt: shortBt(this.context, 6) });
            }
        } catch (e) {}
    }
});

// WSASend: int WSASend(SOCKET, LPWSABUF, DWORD count, ...)
Interceptor.attach(resolveExport('ws2_32.dll', 'WSASend'), {
    onEnter(args) {
        const s = args[0].toInt32();
        const bufs = args[1];
        const cnt = args[2].toInt32();
        let total = 0;
        let head = '';
        try {
            for (let i = 0; i < cnt && i < 4; i++) {
                const buf = bufs.add(i * 8);
                const len = buf.readU32();
                const ptr = buf.add(4).readPointer();
                total += len;
                if (i === 0) head = hexHead(ptr, 32);
            }
        } catch (e) {}
        send({ evt: 'WSASend', sock: s, total_bytes: total, head: head });
    }
});

// send: int send(SOCKET, const char *buf, int len, int flags)
Interceptor.attach(resolveExport('ws2_32.dll', 'send'), {
    onEnter(args) {
        const s = args[0].toInt32();
        const buf = args[1];
        const len = args[2].toInt32();
        send({ evt: 'send', sock: s, len: len, head: hexHead(buf, Math.min(len, 32)) });
    }
});

// closesocket: int closesocket(SOCKET)  <-- KEY to understand who kills the handshake
Interceptor.attach(resolveExport('ws2_32.dll', 'closesocket'), {
    onEnter(args) {
        const s = args[0].toInt32();
        send({ evt: 'closesocket', sock: s, bt: shortBt(this.context, 10) });
    }
});

// shutdown: int shutdown(SOCKET, int how)
Interceptor.attach(resolveExport('ws2_32.dll', 'shutdown'), {
    onEnter(args) {
        const s = args[0].toInt32();
        const how = args[1].toInt32();
        send({ evt: 'shutdown', sock: s, how: how, bt: shortBt(this.context, 6) });
    }
});

// WSASocketW: SOCKET WSASocketW(af, type, protocol, ...)
Interceptor.attach(resolveExport('ws2_32.dll', 'WSASocketW'), {
    onEnter(args) {
        this.af = args[0].toInt32();
        this.type = args[1].toInt32();
    },
    onLeave(retval) {
        if (retval.toInt32() !== -1) {
            send({ evt: 'WSASocketW', sock: retval.toInt32(),
                   af: this.af, type: this.type });
        }
    }
});

send({ evt: 'ready' });
"""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    pid = int(sys.argv[1])

    session = frida.attach(pid)
    script = session.create_script(SCRIPT)

    def on_message(msg, data):
        if msg["type"] == "send":
            p = msg.get("payload", {})
            evt = p.get("evt", "?")
            if evt == "ready":
                print("[READY] socket hooks installed", flush=True)
            elif evt == "connect":
                print(f"[CONNECT] sock={p['sock']} -> {p['ip']}:{p['port']}", flush=True)
                for frame in p.get("bt", []):
                    print(f"           {frame}", flush=True)
            elif evt == "closesocket":
                print(f"[CLOSE]   sock={p['sock']}", flush=True)
                for frame in p.get("bt", []):
                    print(f"           {frame}", flush=True)
            elif evt == "shutdown":
                print(f"[SHUTDN]  sock={p['sock']} how={p.get('how')}", flush=True)
                for frame in p.get("bt", []):
                    print(f"           {frame}", flush=True)
            elif evt == "WSASocketW":
                print(f"[SOCKET]  sock={p['sock']} af={p['af']} type={p['type']}", flush=True)
            elif evt == "WSASend":
                print(f"[SEND-WSA] sock={p['sock']} total={p['total_bytes']} head=[{p['head']}]", flush=True)
            elif evt == "send":
                print(f"[SEND]    sock={p['sock']} len={p['len']} head=[{p['head']}]", flush=True)
        elif msg["type"] == "error":
            print(f"[ERR] {msg}", flush=True)

    script.on("message", on_message)
    script.load()

    print("[*] tracing — Ctrl+C to detach", flush=True)
    try:
        import time
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    session.detach()
    return 0


if __name__ == "__main__":
    sys.exit(main())
