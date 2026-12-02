#!/usr/bin/env python3
"""
District 187 — SN_HostConnect handler guard bypass (Frida).

Handler GameClient.dll+0x138EE0 tem o seguinte prólogo:

    0x10138EE0  mov    eax, [0x10522218]       ; singleton ptr
    0x10138EE5  mov    ecx, [eax + 4]
    0x10138EEB  cmp    byte ptr [ecx + 0x194], 1
    0x10138EF5  jne    0x10138f0b              ; se != 1, processa normal
    ; fall-through (flag == 1): call 0x10022770 + ret 4  ← EARLY EXIT

Diagnóstico: durante o autotest, o cliente recebe SN_HostConnect mas o handler
toma o early-exit. Nenhuma chamada a CMissionMgr::StartGameAsClient, nenhum UDP.

Este probe:
    1. Lê o byte [singleton+4]+0x194 na entrada do handler (log).
    2. Patch: 0x75 (jne) → 0xEB (jmp) em RVA 0x138EF5, para pular incondicionalmente
       o early-exit e forçar o processamento do pacote.

Uso:
    python scripts/d187_frida_hostconnect_bypass.py
        (espera 'TheRaw.exe' estar rodando; permanece anexado até Ctrl+C)
"""
import os
import sys
import time
import frida

JS = r"""
'use strict';

const RVA_HANDLER = 0x138EE0;       // SN_HostConnect handler entry
const RVA_JNE     = 0x138EF5;       // the `jne 0x10138f0b` instruction (0x75 0x14)
const RVA_SINGLE  = 0x522218;       // [singleton]

const mod = Process.findModuleByName('GameClient.dll');
if (!mod) {
    send({evt:'err', msg:'GameClient.dll not loaded'});
} else {
    send({evt:'init', base:mod.base.toString(16)});

    // ── 1. Log on handler entry ──
    Interceptor.attach(mod.base.add(RVA_HANDLER), {
        onEnter: function(args) {
            try {
                const singlePtr = mod.base.add(RVA_SINGLE).readPointer();
                const subObj    = singlePtr.add(4).readPointer();
                const flag      = subObj.add(0x194).readU8();
                send({evt:'enter', single:singlePtr.toString(16),
                      sub:subObj.toString(16), flag:flag});
            } catch (e) {
                send({evt:'enter_err', err:e.message});
            }
        },
        onLeave: function(rv) {
            send({evt:'leave'});
        }
    });

    // ── 2. Patch jne → jmp (bypass early exit) ──
    Memory.protect(mod.base.add(RVA_JNE), 2, 'rwx');
    const orig = mod.base.add(RVA_JNE).readU8();
    send({evt:'patch_pre', addr:(mod.base.add(RVA_JNE)).toString(16), orig:orig});
    if (orig === 0x75) {
        mod.base.add(RVA_JNE).writeU8(0xEB);
        send({evt:'patch_applied', note:'jne (0x75) → jmp (0xEB) — early-exit bypassed'});
    } else {
        send({evt:'patch_skip', reason:'byte at RVA 0x138EF5 is not 0x75', got:orig});
    }

    // ── 3. Log StartGameAsClient so we know if the bypass works ──
    Interceptor.attach(mod.base.add(0x242D0), {
        onEnter: function(args) {
            try {
                const addrPtr = args[0];      // CString* — first field is char*
                const cstr    = addrPtr.readPointer();
                const s       = cstr.readCString();
                send({evt:'StartGameAsClient', addr:s});
            } catch (e) {
                send({evt:'sga_err', err:e.message});
            }
        }
    });

    send({evt:'ready'});
}
"""


def main():
    proc = sys.argv[1] if len(sys.argv) > 1 else "TheRaw.exe"
    print(f"[*] Attaching to {proc}...")
    try:
        sess = frida.attach(proc)
    except frida.ProcessNotFoundError:
        print(f"[ERR] Process {proc} not found — launch the game first.")
        sys.exit(1)

    script = sess.create_script(JS)

    def on_message(m, _):
        if m["type"] == "send":
            line = f"[probe] {m['payload']}"
        elif m["type"] == "error":
            line = f"[frida err] {m.get('stack', m)}"
        else:
            line = f"[probe] {m}"
        sys.stdout.buffer.write((line.encode('utf-8', errors='replace') + b"\n"))
        sys.stdout.flush()

    script.on("message", on_message)
    script.load()
    print("[*] Hooks installed. Press F5 in-game. Ctrl+C to exit.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        script.unload()
        sess.detach()


if __name__ == "__main__":
    main()
