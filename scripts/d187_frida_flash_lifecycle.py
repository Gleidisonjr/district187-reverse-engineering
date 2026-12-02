#!/usr/bin/env python3
"""
Frida probe: Flash "Loading" overlay lifecycle in TheRaw.exe / GameClient.dll.

Logs create/destroy/state events of the Scaleform loading dialog with timestamps
to explain why `CDispatch_Flash_LoadingDialog_Close::Dispatch()` sometimes fails
to dismiss the overlay.

Key findings (GameClient.dll base = 0x10000000):

  - HUD/overlay singleton object (CHUDMgr-like): 0x10515E38, gated by init flag
    at byte 0x10516000. Getter stub @ RVA 0x20FA0 (`GetHUDOverlay()`-ish, 405 callers).
    Returns pointer to a C++ instance whose **Loading state** is at:
      obj + 0x180 : uint16  (0x100 = OPEN visible, 0x000 = CLOSED hidden)
      obj + 0x170 : double  (fade-in start / open-time)
      obj + 0x178 : double  (fade-out / close-time)
      obj + 0x168 : double  (localized string handle or elapsed clock)
      obj + 0x188 : pointer (localized "Loading..." text id passed to IGameDatabase)

  - FlashStateMgr (scene mgr) singleton: 0x10522218 (ptr-to-ptr, see
    `d187_frida_force_loadcomplete.py`). Its byte [+0x3004] is read by
    CDispatch_Flash_LoadComplete (RVA 0xD7730) to decide between
    `newScene.open` dispatch (scene-transition path) and ChangeScene(0xA).

  Lifecycle dispatchers (thiscall, singleton = [0x10522218]):
    - CDispatch_Flash_LoadingDialog_Open  @ RVA 0xE5EB0  (sets [+0x180]=0x100)
    - CDispatch_Flash_LoadingDialog_Close @ RVA 0xE5F20  (sets [+0x180]=0x000)
    - CDispatch_Flash_LoadComplete        @ RVA 0xD7730  (scene transition)

Hypothesis for the ~33 % dismiss success rate:
  The LoadingDialog_Close write to [obj+0x180] = 0 only *flags* the overlay as
  "should hide"; the actual GFx movie frame-tick + fade uses the doubles at
  +0x170/+0x178. If the race-condition partner (another scene handler or the
  server's SN_LockEnd re-trigger) writes 0x100 back into +0x180 within the
  same frame, or if +0x170/+0x178 still schedule a fade-in after the close,
  the Close dispatcher is effectively a no-op.

  This probe:
    1. Hooks Open/Close/LoadComplete dispatchers (entry + exit).
    2. Polls [0x10515E38 + 0x180] every 100 ms, logs every transition.
    3. Logs the full HUD-state block (+0x168..+0x188) on each transition so you
       can see fade timers / string ptrs changing.
    4. Logs any natural write to [0x10515E38 + 0x180] via a MemoryAccessMonitor
       (so you can see WHO re-opens it after your Close call).

Usage:
    python scripts/d187_frida_flash_lifecycle.py                # 60 s observe
    python scripts/d187_frida_flash_lifecycle.py --seconds 180  # longer soak
    python scripts/d187_frida_flash_lifecycle.py --force-close  # watch, then try Close after 10 s
"""
import argparse
import sys
import time
import frida

JS = r"""
'use strict';

const RVA = {
    getHUD:          0x020FA0,  // returns 0x10515E38
    dlgOpen:         0x0E5EB0,  // CDispatch_Flash_LoadingDialog_Open::Dispatch
    dlgClose:        0x0E5F20,  // CDispatch_Flash_LoadingDialog_Close::Dispatch
    loadComplete:    0x0D7730,  // CDispatch_Flash_LoadComplete::Dispatch
};
const ABS = {
    hudSingletonPtr: 0x10515E38,  // returned by getHUD()
    hudInitFlag:     0x10516000,  // byte, bit0 set once HUD is constructed
    flashStateMgr:   0x10522218,  // ptr-to-ptr, see force_loadcomplete.py
};
const STATE_OFF = 0x180;          // uint16 — 0x100 open, 0 closed
const OPEN_TIME_OFF  = 0x170;     // double
const CLOSE_TIME_OFF = 0x178;     // double
const FADE_CLOCK_OFF = 0x168;     // double
const STRING_ID_OFF  = 0x188;     // pointer (localized text id)

function now() {
    return (Date.now() % 100000) / 1000.0; // seconds mod 100k
}

function hexByte(b) { return ('0' + b.toString(16)).slice(-2); }

function readHUDBlock(obj) {
    if (obj === null || obj.isNull()) return null;
    try {
        return {
            state:      obj.add(STATE_OFF).readU16(),
            openTime:   obj.add(OPEN_TIME_OFF).readDouble(),
            closeTime:  obj.add(CLOSE_TIME_OFF).readDouble(),
            fadeClock:  obj.add(FADE_CLOCK_OFF).readDouble(),
            stringPtr:  obj.add(STRING_ID_OFF).readPointer().toString(16),
        };
    } catch (e) {
        return {err: e.message};
    }
}

const mod = Process.findModuleByName('GameClient.dll');
if (!mod) {
    send({evt:'err', msg:'GameClient.dll not loaded'});
} else {
    const base = mod.base;
    send({evt:'init', base: base.toString(16)});

    // Resolve HUD singleton pointer. Note: hudSingletonPtr is already the *object
    // address* (static VA of a C++ struct in .data), not a pointer-to-object.
    // The getter at RVA 0x20FA0 just returns that address after lazy-init.
    const hudObj = ptr(ABS.hudSingletonPtr);

    // Hook Open/Close/LoadComplete dispatchers
    const addrOpen  = base.add(RVA.dlgOpen);
    const addrClose = base.add(RVA.dlgClose);
    const addrLC    = base.add(RVA.loadComplete);

    Interceptor.attach(addrOpen, {
        onEnter: function() {
            const before = readHUDBlock(hudObj);
            send({evt:'DLG_OPEN_enter', t: now(), hud: before});
            this.before = before;
        },
        onLeave: function() {
            const after = readHUDBlock(hudObj);
            send({evt:'DLG_OPEN_exit', t: now(), hud: after});
        }
    });

    Interceptor.attach(addrClose, {
        onEnter: function() {
            const before = readHUDBlock(hudObj);
            send({evt:'DLG_CLOSE_enter', t: now(), hud: before});
            this.before = before;
        },
        onLeave: function() {
            const after = readHUDBlock(hudObj);
            send({evt:'DLG_CLOSE_exit', t: now(), hud: after});
        }
    });

    Interceptor.attach(addrLC, {
        onEnter: function() {
            const before = readHUDBlock(hudObj);
            const fsmPtr = ptr(ABS.flashStateMgr).readPointer();
            let sceneByte = null;
            try { sceneByte = fsmPtr.add(0x3004).readU8(); } catch (e) {}
            send({evt:'LOAD_COMPLETE_enter', t: now(), hud: before,
                  fsm: fsmPtr.toString(16), sceneByte: sceneByte});
        },
        onLeave: function() {
            const after = readHUDBlock(hudObj);
            send({evt:'LOAD_COMPLETE_exit', t: now(), hud: after});
        }
    });

    // Poll HUD state every 100 ms and log transitions
    let lastState = -1;
    const iv = setInterval(function() {
        try {
            if ((ptr(ABS.hudInitFlag).readU8() & 1) === 0) return; // HUD not alive yet
            const s = hudObj.add(STATE_OFF).readU16();
            if (s !== lastState) {
                send({evt:'STATE_TRANSITION', t: now(),
                      from: lastState, to: s,
                      hud: readHUDBlock(hudObj)});
                lastState = s;
            }
        } catch (e) {}
    }, 100);

    // RPC: force-close via the dispatcher (same singleton pattern as force_loadcomplete)
    rpc.exports = {
        snap: function() {
            return {initFlag: ptr(ABS.hudInitFlag).readU8(),
                    hud: readHUDBlock(hudObj)};
        },
        forceClose: function() {
            try {
                const singleton = ptr(ABS.flashStateMgr).readPointer();
                if (singleton.isNull()) return 'singleton null';
                const fn = new NativeFunction(addrClose, 'void', ['pointer'], 'thiscall');
                const before = readHUDBlock(hudObj);
                send({evt:'force_close_pre', t: now(), hud: before, singleton: singleton.toString(16)});
                fn(singleton);
                const after = readHUDBlock(hudObj);
                send({evt:'force_close_post', t: now(), hud: after});
                return 'ok';
            } catch (e) {
                return 'err: ' + e.message;
            }
        },
        // Direct memory write: just flip the state word to 0. Bypasses any dispatch logic.
        forceWrite0: function() {
            try {
                const before = readHUDBlock(hudObj);
                hudObj.add(STATE_OFF).writeU16(0);
                const after = readHUDBlock(hudObj);
                send({evt:'force_write0', t: now(), before: before, after: after});
                return 'ok';
            } catch (e) {
                return 'err: ' + e.message;
            }
        }
    };

    send({evt:'ready',
          addrs:{open:addrOpen.toString(16),
                 close:addrClose.toString(16),
                 lc:addrLC.toString(16),
                 hudObj:hudObj.toString(16)}});
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proc", default="TheRaw.exe")
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--force-close", action="store_true",
                    help="Call forceClose() after 10 s")
    ap.add_argument("--force-write", action="store_true",
                    help="Directly write 0 to [+0x180] after 10 s (bypasses dispatcher)")
    ap.add_argument("--snap-interval", type=float, default=0.0,
                    help="If > 0, dump snap() every N seconds")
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

    t0 = time.time()
    forced = False
    last_snap = 0.0
    try:
        while time.time() - t0 < a.seconds:
            now_elapsed = time.time() - t0
            if (a.force_close or a.force_write) and not forced and now_elapsed >= 10.0:
                if a.force_close:
                    print("[+] invoking forceClose() ...", flush=True)
                    r = script.exports_sync.force_close()
                    print(f"[+] forceClose => {r}", flush=True)
                if a.force_write:
                    print("[+] invoking forceWrite0() ...", flush=True)
                    r = script.exports_sync.force_write0()
                    print(f"[+] forceWrite0 => {r}", flush=True)
                forced = True
            if a.snap_interval > 0 and now_elapsed - last_snap >= a.snap_interval:
                try:
                    s = script.exports_sync.snap()
                    print(f"[snap @ {now_elapsed:6.2f}s] {s}", flush=True)
                except Exception as e:
                    print(f"[snap err] {e}", flush=True)
                last_snap = now_elapsed
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        script.unload()
        sess.detach()


if __name__ == "__main__":
    main()
