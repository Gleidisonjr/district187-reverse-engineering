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

// Flash dispatcher Dispatch() addresses (RVA in GameClient.dll) — resolved via RTTI walk:
//   TypeDescriptor → COL → vftable, slot 1 = Dispatch(). Slot 0 = ctor, slot 2 = name string.
const DISPATCHERS = {
    'LoadComplete':                   0xD7730,  // sends back to previous scene (bad for in-match)
    'LoadingDialog_Close':            0xE5F20,  // closes loading dialog in place (hopeful fix)
    'LoadingDialog_Open':             0xE5EB0,
    'InGameExit':                     0xCC430,  // exit menu while in-game
    'InGame_Result_Open':             0xCBDE0,  // scoreboard open
    'InGame_GuideMessage_EventComplete': 0xCA460,
    'Dev_RoomScene_ReadyBtnClick':    0x11B4F0, // simulate the 'Ready' button in waiting room

    // --- Added 2026-12-02 by scripts/analyze_ingame_dispatchers.py ---
    // Ranked candidates for the "dismiss loading overlay / enter 3D render" trigger.
    // See notes/d187-flash-dispatcher-candidates.md for scoring + disasm.
    // Order below = score-descending (test in this order).
    'Clan_QuickMatch_MatchStart':     0xC0DF0,  // score 111; writes singleton flag [esi+0x10]=0 — match UI confirms start
    'Dev_LoadComplete':               0x11B240, // score 110; same ChangeScene primitive (call 0x10076490) as LoadComplete
    'SN_LockEnd':                     0x32F30,  // score 95;  Hermit scene-change; already documented as ChangeScene(0)
    'SN_HostConnect':                 0x138EE0, // score 90;  Hermit → CMissionMgr::StartGameAsClient(ip:27888) — PRIME SUSPECT
    'Dev_RoomScene_ChangeRule':       0x11C240, // score 86;  writes [eax+0x3c]=0, [eax+0xc]=0 — flag toggles
    'SN_BattleStart':                 0x138B60, // score 69;  Hermit battle-start signal
    'Dev_RoomScene_TeamChange_Blue':  0x11BA80, // score 66;  writes [eax+0x64]=1 (team flag)
    'LobbyScene_RoomList_ItemRangeReady': 0xD2C30, // score 66; reads singleton + flag writes
    'Dev_RoomScene_RuleChangeOpen':   0x11B330, // score 61
    'Dev_RoomScene_Open':             0x11BDE0, // score 56
};
const RVA_SINGLETON     = 0x522218;  // global dispatcher singleton

const mod = Process.findModuleByName('GameClient.dll');
if (!mod) {
    send({evt:'err', msg:'GameClient.dll not loaded'});
} else {
    send({evt:'init', base:mod.base.toString(16)});

    const fnCache = {};
    for (const [name, rva] of Object.entries(DISPATCHERS)) {
        const addr = mod.base.add(rva);
        fnCache[name] = {
            addr: addr,
            fn: new NativeFunction(addr, 'void', ['pointer'], 'thiscall')
        };
    }

    // Log any natural firing of LoadComplete (reference)
    Interceptor.attach(fnCache['LoadComplete'].addr, {
        onEnter: function() { send({evt:'natural_fire_LoadComplete', this:this.context.ecx.toString(16)}); }
    });

    // On-demand force: call any RPC invocable from Python
    rpc.exports = {
        force: function(name) {
            try {
                const entry = fnCache[name];
                if (!entry) return 'unknown dispatcher: ' + name;
                const singletonPtr = mod.base.add(RVA_SINGLETON).readPointer();
                if (singletonPtr.isNull()) {
                    return 'singleton is null';
                }
                send({evt:'force_start', dispatcher:name, addr:entry.addr.toString(16), singleton:singletonPtr.toString(16)});
                entry.fn(singletonPtr);
                return 'ok:' + name;
            } catch (e) {
                return 'err:' + name + ':' + e.message;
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

    send({evt:'ready', fns:Object.keys(fnCache).map(k => k + '@0x' + fnCache[k].addr.toString(16))});
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proc", default="TheRaw.exe")
    ap.add_argument("--force", default=None, help="Dispatcher name to call after 5s (e.g. LoadingDialog_Close)")
    ap.add_argument("--seconds", type=int, default=30, help="Keep probe alive this long")
    ap.add_argument("--loop", type=int, default=1, help="Repeat the force call N times")
    ap.add_argument("--interval", type=float, default=2.0, help="Seconds between loop iterations")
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
        time.sleep(3.0)
        for i in range(a.loop):
            print(f"[+] force #{i+1}/{a.loop} {a.force}::Dispatch()...", flush=True)
            try:
                r = script.exports_sync.force(a.force)
                print(f"[+] result: {r}", flush=True)
            except Exception as e:
                print(f"[+] rpc error: {e}", flush=True)
            if i + 1 < a.loop:
                time.sleep(a.interval)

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
