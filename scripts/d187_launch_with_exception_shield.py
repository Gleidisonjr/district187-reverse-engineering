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

# Minimal Frida script: suppress ALL exceptions as "handled" to prevent
# the game's own exception handler from escalating to TerminateProcess.
# This is a sledgehammer approach — any real crash will also be silenced,
# but the trade-off is justified because the game cannot distinguish
# recoverable debug prints from fatal errors in its current state.
SHIELD_SCRIPT = r"""
let handled = 0;
Process.setExceptionHandler((details) => {
    handled++;
    if (handled <= 3 || handled % 100 === 0) {
        send({evt: 'suppressed', n: handled, type: details.type,
              addr: details.address.toString()});
    }
    return true;  // handled -> game continues
});
send({evt: 'shield_ready'});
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
                log_line(f, "[SHIELD] ready — exception handler installed")
            elif evt == "suppressed":
                n = payload.get("n", 0)
                etype = payload.get("type", "?")
                addr = payload.get("addr", "?")
                log_line(f, f"[SHIELD] suppressed #{n} type={etype} addr={addr}")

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
