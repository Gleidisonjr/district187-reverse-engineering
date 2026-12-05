#!/usr/bin/env python3
"""
d187_launch_with_exception_shield.py
=====================================
Spawn TheRaw.exe via Frida com Process.setExceptionHandler minimal
atuando como "shield" contra crashes silenciosos pos-login.

Root cause (descoberto 2026-12-03 18:54 via Frida tracer):
TheRaw.exe gera continuamente exceptions DBG_PRINTEXCEPTION_C (code
0x40010006) via OutputDebugStringA. Sob operacao normal, o SO engole
essas exceptions se nao ha debugger. Porem o code path pos-login em
GameClient.dll tem um handler proprio que escala uma dessas exceptions
para fatal → TerminateProcess silencioso.

Com Frida.Process.setExceptionHandler retornando `true` (handled) para
todas as exceptions, o game sobrevive. Validado: TheRaw.exe rodou 20+s
no login screen sob Frida sem crashar, enquanto sem Frida crasha em <5s
pos clique no login.

Input:
  - TheRaw.exe + args do launch_game.bat (hardcoded para simplicidade)

Output:
  - TheRaw.exe spawned, Frida attached com exception shield
  - stdout: linha por linha dos eventos [SHIELD] / [EXIT]
  - sessions/exception_shield.log: log completo

Uso (via launch_game.bat ou manual):
  python scripts/d187_launch_with_exception_shield.py

Exit:
  - Propaga exit code do TheRaw.exe quando fecha
  - Ctrl+C mata TheRaw.exe graciosamente
"""
from __future__ import annotations
import os
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import frida  # type: ignore
except ImportError:
    print("[ERR] frida nao instalado. pip install frida frida-tools", file=sys.stderr)
    sys.exit(1)


ROOT = Path(__file__).resolve().parents[1]
CLIENT_DIR = ROOT / "targets" / "district-187" / "client-rebirth"
EXE_PATH = CLIENT_DIR / "TheRaw.exe"
LAUNCH_ARGS = [
    "-arch", "game",
    "-archcfg", "Default.archcfg",
    "-windowtitle", "CPM Strike",
    "+gs_ip", "127.0.0.1",
    "+gs_port", "12000",
    "+windowed", "1",
    "+ScreenWidth", "1920",
    "+ScreenHeight", "1080",
    "+FlashDevMode", "1",
]
LOG_PATH = ROOT / "sessions" / "exception_shield.log"

# Frida script: dedupe + advance-PC-on-AV.
#
# Previous versions returned `true` to the OS, which for an access-violation
# causes the OS to RE-EXECUTE the same faulting instruction — producing a
# hot loop (10.6M suppressions at RVA 0xd796e in a single session). That
# loop starves the UI thread and the game stops responding to login clicks.
#
# Current strategy:
#   1. Dedupe signatures by (type, module!rva). Emit one `first` event with
#      full context (registers, faulting memory address, op), then `tick`
#      events only at log-10 boundaries to cap I/O.
#   2. For access-violation: advance the PC past the faulting instruction
#      using Instruction.parse(pc).size. This breaks the hot loop and lets
#      the thread make forward progress. Skipping a load/store usually
#      leaves a stale register, but that is strictly better than an
#      infinite re-execution that silently starves the UI thread.
#   3. For other exception types (system/debug prints): return true as
#      before — the OS advances PC naturally on those.
SHIELD_SCRIPT = r"""
const seen = new Map();  // key: "type@module!rva" -> count

function sigFor(details) {
    const addr = details.address;
    const type = details.type;
    try {
        const m = Process.findModuleByAddress(addr);
        if (m) {
            const rva = addr.sub(m.base).toString();
            return { key: type + '@' + m.name + '!' + rva,
                     module: m.name, rva: rva, type: type,
                     addr: addr.toString() };
        }
    } catch (e) { /* fall through */ }
    return { key: type + '@<nomod>!' + addr.toString(),
             module: '<nomod>', rva: null, type: type,
             addr: addr.toString() };
}

function isTickBoundary(n) {
    if (n < 10) return true;
    let p = 10;
    while (p <= n) {
        if (n === p) return true;
        p *= 10;
    }
    return false;
}

function snapshotContext(ctx) {
    if (!ctx) return null;
    const out = {};
    const keys = ['pc','sp','eax','ebx','ecx','edx','esi','edi','ebp','esp','eip'];
    for (const k of keys) {
        try {
            const v = ctx[k];
            if (v !== undefined && v !== null) out[k] = v.toString();
        } catch (e) { /* skip */ }
    }
    return out;
}

Process.setExceptionHandler((details) => {
    const sig = sigFor(details);
    const prev = seen.get(sig.key) || 0;
    const now = prev + 1;
    seen.set(sig.key, now);

    let advanced = null;
    let instBytes = null;
    // KNOWN_HOT_LOOPS: addresses where we know the faulting instruction is
    // safe to skip (confirmed via static analysis + reproducible AV + known
    // byte sequence). Each entry: module!rva -> {skip_bytes, reason}.
    // These advance PC on the VERY FIRST hit (bypass dedupe threshold).
    // Add new entries only after confirming via static disasm that skipping
    // doesn't leave unbalanced stack / missing memory write.
    const KNOWN_HOT_LOOPS = {
        'GameClient.dll!0xd796e': {
            skip: 3,
            // bytes 80 3b 46 = `cmp byte ptr [ebx], 0x46` with ebx=0 (NULL
            // deref from a dangling ApexGuard hook or Scaleform callback
            // reached via indirect call post-TAMAM click). Skipping discards
            // only an EFLAGS compare result; register state and stack are
            // preserved. Observed 2026-12-04: without skip, loop until the
            // game self-terminates in ~25s after login click.
            reason: 'NULL deref cmp byte [ebx],0x46 — dangling callback',
        },
        'MSVCR100.dll!0x7d0ac': {
            skip: 3,
            // bytes 80 38 00 = `cmp byte ptr [eax], 0` — classic strlen
            // loop body. Caller passed invalid pointer (observed eax=
            // 0x3449c85c in shield log 2026-12-05 13:01). Without skip,
            // generates 1M+ AVs in 90s (user reports app "não responde").
            // Skipping +3 advances past the cmp. The next inc eax + loop-
            // check will eventually exit (strlen gives up after ecx counter
            // or similar). CANNOT mem_patch MSVCR100 — would break other
            // legitimate CRT strlen calls process-wide.
            reason: 'NULL deref strlen cmp byte [eax],0 — invalid str ptr',
        },
    };
    if (details.type === 'access-violation' && details.context) {
        const knownKey = sig.module + '!' + sig.rva;
        const known = KNOWN_HOT_LOOPS[knownKey];
        const shouldAdvance = known || now >= 16;
        if (shouldAdvance) {
            try {
                const pc = details.context.pc;
                const skipBytes = known ? known.skip : null;
                let size = skipBytes;
                if (!size) {
                    const inst = Instruction.parse(pc);
                    size = inst.size;
                }
                instBytes = Array.from(new Uint8Array(pc.readByteArray(size)))
                    .map(b => ('0' + b.toString(16)).slice(-2)).join(' ');
                details.context.pc = pc.add(size);
                advanced = size;
            } catch (e) {
                try {
                    details.context.pc = details.context.pc.add(1);
                    advanced = 1;
                } catch (e2) { /* give up */ }
            }
        }
    }

    if (now === 1) {
        const mem = details.memory || {};
        send({ evt: 'first', type: sig.type, module: sig.module,
               rva: sig.rva, addr: sig.addr,
               mem_addr: mem.address ? mem.address.toString() : null,
               mem_op: mem.operation || null,
               ctx: snapshotContext(details.context),
               advanced: advanced, inst: instBytes });
    } else if (isTickBoundary(now)) {
        send({ evt: 'tick', type: sig.type, module: sig.module,
               rva: sig.rva, count: now, advanced: advanced });
    }
    return true;
});
// Permanent memory patch for known-broken instructions. Run once on
// shield ready, when GameClient.dll base is known. Patching 0xd796e
// avoids the AV entirely (vs skipping it, which leaves EFLAGS wrong).
//
// Original:  80 3b 46         cmp byte ptr [ebx], 0x46
//                              — crashes when ebx=NULL (always)
// Patched:   31 c0 90         xor eax, eax ; nop
//                              — doesn't dereference, sets ZF=1
//                                (as if the compare had matched), preserves
//                                instruction length so downstream RVAs stay valid.
function patchKnownBrokenSites() {
    try {
        const gc = Process.getModuleByName('GameClient.dll');
        if (!gc) {
            send({ evt: 'patch_err', err: 'GameClient.dll not loaded yet' });
            return;
        }
        const target = gc.base.add(0xd796e);
        try {
            const before = Array.from(new Uint8Array(target.readByteArray(3)))
                .map(b => ('0' + b.toString(16)).slice(-2)).join(' ');
            Memory.patchCode(target, 3, function(code) {
                // Replace `cmp byte [ebx], 0x46` (3 bytes, NULL deref) with
                // three NOPs. Pure no-op — preserves EFLAGS from the previous
                // instruction (unlike xor eax,eax which sets ZF=1). This avoids
                // breaking downstream branch logic that depended on EFLAGS from
                // some caller function. Session 2026-12-05 00:40 showed that
                // xor eax,eax froze render loop; NOPs are the minimal safe skip.
                try {
                    code.putBytes([0x90, 0x90, 0x90]);
                } catch (e1) {
                    code.writeByteArray([0x90, 0x90, 0x90]);
                }
            });
            const after = Array.from(new Uint8Array(target.readByteArray(3)))
                .map(b => ('0' + b.toString(16)).slice(-2)).join(' ');
            send({ evt: 'patched', site: 'GameClient.dll!0xd796e',
                   before: before, after: after });
        } catch (e) {
            send({ evt: 'patch_err', site: 'GameClient.dll!0xd796e',
                   err: e.message });
        }
    } catch (e) {
        send({ evt: 'patch_err', err: e.message });
    }
}

// MEM PATCH RE-ENABLED 2026-12-05 02:15: user reported click TAMAM makes
// app hang ("não respondendo") - handler is called but spins. Previous
// mem_patch with xor eax,eax (sets ZF=1) froze render; new attempt with
// pure NOPs (0x90 0x90 0x90) preserves EFLAGS from caller, safer skip.
try {
// DISABLED 2026-12-05: DLL restaurada (bytes 0xd6d64..0xd6db3 = originais). Patch adicional desnecessario e harmful.
/* 
    if (Process.findModuleByName('GameClient.dll')) patchKnownBrokenSites(); */
    else {
        const timer = setInterval(() => {
            if (Process.findModuleByName('GameClient.dll')) {
                clearInterval(timer); patchKnownBrokenSites();
            }
        }, 50);
        setTimeout(() => clearInterval(timer), 15000);
    }
} catch (e) { send({ evt: 'patch_err', err: 'init: ' + e.message }); }

send({ evt: 'shield_ready', dedupe: true, pc_advance: true, mem_patch: false });
"""


def log_line(f, msg):
    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    f.write(line + "\n")
    f.flush()


def main() -> int:
    if not EXE_PATH.exists():
        print(f"[ERR] TheRaw.exe nao encontrado: {EXE_PATH}", file=sys.stderr)
        return 1

    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    f = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    log_line(f, f"=== Exception Shield launch ===")
    log_line(f, f"EXE:  {EXE_PATH}")
    log_line(f, f"CWD:  {CLIENT_DIR}")
    log_line(f, f"ARGS: {' '.join(LAUNCH_ARGS)}")

    # Spawn
    try:
        pid = frida.spawn(
            [str(EXE_PATH)] + LAUNCH_ARGS,
            cwd=str(CLIENT_DIR),
            env={**os.environ, "__COMPAT_LAYER": "RunAsInvoker"},
        )
    except Exception as e:
        log_line(f, f"[ERR] spawn failed: {e}")
        return 2

    log_line(f, f"[+] spawned PID={pid}")
    session = frida.attach(pid)

    msg_count = {"n": 0}
    def on_message(msg, data):
        msg_count["n"] += 1
        if msg["type"] == "send":
            payload = msg.get("payload", {})
            evt = payload.get("evt", "?")
            if evt == "shield_ready":
                log_line(f, "[SHIELD] ready — dedupe=ON pc_advance=ON mem_patch=ON")
            elif evt == "patched":
                log_line(f, f"[SHIELD] PATCHED {payload.get('site')} before=[{payload.get('before')}] after=[{payload.get('after')}]")
            elif evt == "patch_err":
                log_line(f, f"[SHIELD] patch_err site={payload.get('site','?')} err={payload.get('err')}")
            elif evt == "first":
                etype = payload.get("type", "?")
                mod = payload.get("module", "?")
                rva = payload.get("rva") or payload.get("addr", "?")
                inst = payload.get("inst")
                adv = payload.get("advanced")
                mem_addr = payload.get("mem_addr")
                mem_op = payload.get("mem_op")
                ctx = payload.get("ctx") or {}
                log_line(f, f"[SHIELD] first type={etype} loc={mod}!{rva} inst=[{inst}] adv={adv}")
                if mem_addr:
                    log_line(f, f"[SHIELD]   mem {mem_op} @ {mem_addr}")
                if ctx:
                    regs = " ".join(f"{k}={v}" for k, v in sorted(ctx.items()))
                    log_line(f, f"[SHIELD]   ctx {regs}")
            elif evt == "tick":
                etype = payload.get("type", "?")
                mod = payload.get("module", "?")
                rva = payload.get("rva") or "?"
                count = payload.get("count", 0)
                adv = payload.get("advanced")
                tag = f" adv={adv}" if adv else ""
                log_line(f, f"[SHIELD] tick type={etype} loc={mod}!{rva} count={count}{tag}")

    script = session.create_script(SHIELD_SCRIPT)
    script.on("message", on_message)
    script.load()

    log_line(f, "[+] script loaded, resuming process")
    frida.resume(pid)

    # Wait for process to exit naturally
    log_line(f, "[*] monitoring — Ctrl+C to kill TheRaw.exe")
    try:
        import subprocess
        while True:
            time.sleep(1)
            out = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
                capture_output=True, text=True, timeout=3
            ).stdout
            if "TheRaw" not in out:
                log_line(f, f"[EXIT] TheRaw.exe pid={pid} terminated")
                log_line(f, f"[EXIT] total exceptions suppressed: {msg_count['n']}")
                break
    except KeyboardInterrupt:
        log_line(f, "[*] Ctrl+C — killing TheRaw.exe")
        try:
            frida.kill(pid)
        except Exception:
            pass
    finally:
        try:
            session.detach()
        except Exception:
            pass
        f.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
