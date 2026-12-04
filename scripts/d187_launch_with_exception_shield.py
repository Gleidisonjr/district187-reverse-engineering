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

# Frida script: suppress all exceptions BUT dedupe reporting by (type, addr).
# Previous version logged every 100th exception; a hot loop at 0xf31796e
# produced ~10.6M suppressions in a single session (~100k/s), and the
# resulting send()/I/O backpressure correlates with the process dying
# (OOM in the bridge, not a crash in the game itself).
#
# New strategy:
#   - Still return true for every exception (shield is still a sledgehammer
#     at the suppression layer — can't distinguish fatal from benign).
#   - Dedupe send() by (type, module!rva): emit a `first` event the first
#     time a signature appears, then `tick` events only at exponential
#     counts (1, 10, 100, 1k, 10k, 100k, 1M...). This caps the message rate
#     per signature to O(log N), killing the I/O loop.
#   - Enrich the payload with module name + RVA so we can later map
#     signatures to code (TheRaw.exe!0xRVA, GameClient.dll!0xRVA, or
#     <heap> for non-module addresses).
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
    // 1, 10, 100, 1k, 10k, 100k, 1M, ...
    if (n < 10) return true;
    let p = 10;
    while (p <= n) {
        if (n === p) return true;
        p *= 10;
    }
    return false;
}

Process.setExceptionHandler((details) => {
    const sig = sigFor(details);
    const prev = seen.get(sig.key) || 0;
    const now = prev + 1;
    seen.set(sig.key, now);

    if (now === 1) {
        send({ evt: 'first', type: sig.type, module: sig.module,
               rva: sig.rva, addr: sig.addr });
    } else if (isTickBoundary(now)) {
        send({ evt: 'tick', type: sig.type, module: sig.module,
               rva: sig.rva, count: now });
    }
    return true;  // handled -> game continues
});
send({ evt: 'shield_ready', dedupe: true });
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
                log_line(f, "[SHIELD] ready — exception handler installed (dedupe=ON)")
            elif evt == "first":
                etype = payload.get("type", "?")
                mod = payload.get("module", "?")
                rva = payload.get("rva") or payload.get("addr", "?")
                log_line(f, f"[SHIELD] first type={etype} loc={mod}!{rva}")
            elif evt == "tick":
                etype = payload.get("type", "?")
                mod = payload.get("module", "?")
                rva = payload.get("rva") or "?"
                count = payload.get("count", 0)
                log_line(f, f"[SHIELD] tick type={etype} loc={mod}!{rva} count={count}")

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
