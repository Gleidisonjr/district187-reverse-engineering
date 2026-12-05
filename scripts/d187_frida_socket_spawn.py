#!/usr/bin/env python3
"""
Spawn TheRaw.exe via Frida with socket hooks installed BEFORE entrypoint.
Captures every socket operation from process start — including the
connect() to Hermit (12000) that the autotest triggers via click TAMAM
and immediate closesocket that aborts the handshake.

Uso:
    python scripts/d187_frida_socket_spawn.py
    # Então em outro terminal: python scripts/d187_autotest.py e2e --no-restart-servers --keep-alive
    # Mas antes o autotest tenta kill TheRaw.exe: com --no-restart-servers ele reusa
    # servers; mas start_game() STILL kills any TheRaw. Precisamos modificar ou
    # simplesmente deixar que ele mate o nosso Frida-spawn e re-spawne — Frida detecta
    # que foi morto e sai. Alternativa: NÃO usar autotest, usar d187_frida_login.py.

Modo recomendado:
    1. Lança este script: python scripts/d187_frida_socket_spawn.py
       Aguarda o '[READY]' e a renderização do login (~15s)
    2. Em outro terminal, clica TAMAM real com SendInput (não PostMessage):
       python scripts/d187_frida_sendinput.py <pid_impresso> 1234
    3. Observa log/stdout do spawn script.
"""
import os
import sys
import time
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
            .slice(0, limit || 10).map(describeAddr);
    } catch (e) { return ['<bt err>']; }
}

function hexHead(ptr, n) {
    try {
        const bytes = new Uint8Array(ptr.readByteArray(Math.min(n, 64)));
        return Array.from(bytes).map(b => ('0' + b.toString(16)).slice(-2)).join(' ');
    } catch (e) { return '<read err>'; }
}

function installHooks() {
    try {
        const connFn = resolveExport('ws2_32.dll', 'connect');
        Interceptor.attach(connFn, {
            onEnter(args) {
                const s = args[0].toInt32();
                const addr = args[1];
                try {
                    const family = addr.readU16();
                    if (family === 2) {
                        const port = (addr.add(2).readU8() << 8) | addr.add(3).readU8();
                        const ip = [addr.add(4).readU8(), addr.add(5).readU8(),
                                    addr.add(6).readU8(), addr.add(7).readU8()].join('.');
                        send({ evt: 'connect', sock: s, ip: ip, port: port,
                               bt: shortBt(this.context, 8) });
                    }
                } catch (e) {}
            },
            onLeave(retval) {
                send({ evt: 'connect_ret', ret: retval.toInt32() });
            }
        });

        Interceptor.attach(resolveExport('ws2_32.dll', 'WSASend'), {
            onEnter(args) {
                const s = args[0].toInt32();
                const bufs = args[1];
                const cnt = args[2].toInt32();
                let total = 0, head = '';
                try {
                    for (let i = 0; i < cnt && i < 4; i++) {
                        const buf = bufs.add(i * 8);
                        const len = buf.readU32();
                        const p = buf.add(4).readPointer();
                        total += len;
                        if (i === 0) head = hexHead(p, 32);
                    }
                } catch (e) {}
                send({ evt: 'WSASend', sock: s, total: total, head: head });
            }
        });

        Interceptor.attach(resolveExport('ws2_32.dll', 'send'), {
            onEnter(args) {
                const s = args[0].toInt32();
                send({ evt: 'send', sock: s, len: args[2].toInt32(),
                       head: hexHead(args[1], 32) });
            }
        });

        Interceptor.attach(resolveExport('ws2_32.dll', 'closesocket'), {
            onEnter(args) {
                send({ evt: 'closesocket', sock: args[0].toInt32(),
                       bt: shortBt(this.context, 12) });
            }
        });

        Interceptor.attach(resolveExport('ws2_32.dll', 'shutdown'), {
            onEnter(args) {
                send({ evt: 'shutdown', sock: args[0].toInt32(),
                       how: args[1].toInt32(), bt: shortBt(this.context, 8) });
            }
        });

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
    } catch (e) {
        send({ evt: 'install_err', err: e.message });
    }
}

// ws2_32.dll may not be loaded yet at spawn. Use Module.load if not available.
try {
    Process.getModuleByName('ws2_32.dll');
    installHooks();
} catch (e) {
    Module.load('ws2_32.dll');
    installHooks();
}
"""


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT_DIR = os.path.join(ROOT, "targets", "district-187", "client-rebirth")
EXE = os.path.join(CLIENT_DIR, "TheRaw.exe")
ARGS = ["-arch", "game", "-archcfg", "Default.archcfg",
        "-windowtitle", "CPM Strike",
        "+gs_ip", "127.0.0.1", "+gs_port", "12000",
        "+windowed", "1",
        "+ScreenWidth", "1920", "+ScreenHeight", "1080",
        "+FlashDevMode", "1"]


def main() -> int:
    pid = frida.spawn([EXE] + ARGS, cwd=CLIENT_DIR,
                      env={**os.environ, "__COMPAT_LAYER": "RunAsInvoker"})
    print(f"[SPAWN] PID={pid}", flush=True)

    session = frida.attach(pid)
    script = session.create_script(SCRIPT)

    def on_message(msg, data):
        if msg["type"] != "send": return
        p = msg.get("payload", {})
        evt = p.get("evt", "?")
        if evt == "ready":
            print("[READY] socket hooks installed", flush=True)
        elif evt == "install_err":
            print(f"[ERR] hook install failed: {p['err']}", flush=True)
        elif evt == "WSASocketW":
            print(f"[SOCKET]  sock={p['sock']} af={p['af']} type={p['type']}", flush=True)
        elif evt == "connect":
            print(f"[CONNECT] sock={p['sock']} -> {p['ip']}:{p['port']}", flush=True)
            for frame in p.get("bt", []):
                print(f"           {frame}", flush=True)
        elif evt == "connect_ret":
            print(f"[CONNECT_RET] ret={p['ret']}", flush=True)
        elif evt == "WSASend":
            print(f"[SEND-WSA] sock={p['sock']} total={p['total']} head=[{p['head']}]", flush=True)
        elif evt == "send":
            print(f"[SEND]    sock={p['sock']} len={p['len']} head=[{p['head']}]", flush=True)
        elif evt == "closesocket":
            print(f"[CLOSE]   sock={p['sock']}", flush=True)
            for frame in p.get("bt", []):
                print(f"           {frame}", flush=True)
        elif evt == "shutdown":
            print(f"[SHUTDN]  sock={p['sock']} how={p['how']}", flush=True)
            for frame in p.get("bt", []):
                print(f"           {frame}", flush=True)

    script.on("message", on_message)
    script.load()

    print("[*] script loaded, resuming process", flush=True)
    frida.resume(pid)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        try: frida.kill(pid)
        except: pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
