#!/usr/bin/env python3
"""
Force CDispatch_Flash_LoadComplete::Dispatch() to fire in TheRaw.exe.

Hypothesis: game enters 3D (in_world=true, viewmodel ready, UDP streaming)
but the Scaleform loading overlay ("YÜKLENIYOR" / "OYUNA BASLA") never
dismisses because the Flash LoadComplete event doesn't fire.

Function at GameClient.dll+0xD7730 reads singleton [0x10522218] and dispatches
to one of two branches based on byte at +0x3004 of a sub-object. We also hook
entry/exit to log when (if ever) it fires naturally.

Usage: python scripts/d187_frida_force_loadcomplete.py [--force] [--seconds N]
"""
import argparse
import sys
import time
import frida

JS = r"""
'use strict';

const RVA_LOAD_COMPLETE = 0xD7730;   // CDispatch_Flash_LoadComplete::Dispatch()
const RVA_SINGLETON     = 0x522218;  // global dispatcher singleton

const mod = Process.findModuleByName('GameClient.dll');
if (!mod) {
    send({evt:'err', msg:'GameClient.dll not loaded'});
} else {
    send({evt:'init', base:mod.base.toString(16)});

    const fnAddr = mod.base.add(RVA_LOAD_COMPLETE);
    // thiscall → MSVC: this in ecx. Expose as stdcall(pointer) via Frida NativeFunction.
    const fnDispatch = new NativeFunction(fnAddr, 'void', ['pointer'], 'thiscall');

    // Log any natural firing
    Interceptor.attach(fnAddr, {
        onEnter: function(args) {
            send({evt:'natural_fire', this:this.context.ecx.toString(16)});
        },
        onLeave: function(rv) {
            send({evt:'natural_leave'});
        }
    });

    // On-demand force: call RPC invocable from Python
    rpc.exports = {
        force: function() {
            try {
                const singletonPtr = mod.base.add(RVA_SINGLETON).readPointer();
                if (singletonPtr.isNull()) {
                    return 'singleton is null';
                }
                send({evt:'force_start', singleton:singletonPtr.toString(16)});
                fnDispatch(singletonPtr);
                return 'ok';
            } catch (e) {
                return 'err: ' + e.message;
            }
        },
        readSingleton: function() {
            try {
                const p = mod.base.add(RVA_SINGLETON).readPointer();
                if (p.isNull()) return null;
                const d = {};
                for (const off of [0x00, 0x04, 0x08, 0x0c, 0x18, 0x1c]) {
                    try { d['+' + off.toString(16)] = p.add(off).readPointer().toString(16); }
                    catch (e) { d['+' + off.toString(16)] = 'err'; }
                }
                return d;
            } catch (e) {
                return 'err: ' + e.message;
            }
        }
    };

    send({evt:'ready', fn:'0x' + fnAddr.toString(16)});
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proc", default="TheRaw.exe")
    ap.add_argument("--force", action="store_true", help="Call LoadComplete::Dispatch() after 5s")
    ap.add_argument("--seconds", type=int, default=30, help="Keep probe alive this long")
    a = ap.parse_args()

    try:
        sess = frida.attach(a.proc)
    except frida.ProcessNotFoundError:
        print(f"[ERR] {a.proc} not running")
        sys.exit(1)

    def on_msg(m, _d):
        if m["type"] == "send":
            print(f"[probe] {m['payload']}", flush=True)
        elif m["type"] == "error":
            print(f"[frida] {m.get('stack', m)}", flush=True)

    script = sess.create_script(JS)
    script.on("message", on_msg)
    script.load()

    if a.force:
        time.sleep(5.0)
        print(f"[+] reading singleton state...", flush=True)
        state = script.exports_sync.read_singleton()
        print(f"[+] singleton: {state}", flush=True)
        print(f"[+] forcing LoadComplete::Dispatch()...", flush=True)
        r = script.exports_sync.force()
        print(f"[+] result: {r}", flush=True)

    t0 = time.time()
    try:
        while time.time() - t0 < a.seconds:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        script.unload()
        sess.detach()


if __name__ == "__main__":
    main()
