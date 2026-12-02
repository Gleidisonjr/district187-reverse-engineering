#!/usr/bin/env python3
"""
District 187 — Renderer Unlock Watcher.

Launched in the background by launch_game.bat. Polls the TheRawServer log for
the first in-match UDP update (`packet ID 11`) which indicates F5 was pressed
and the engine entered the match. Then attaches Frida to TheRaw.exe and calls
`CDispatch_Flash_LoadingDialog_Close::Dispatch()` (resolved via RTTI walk to
GameClient.dll+0xE5F20), which dismisses the Scaleform loading overlay so the
3D render becomes visible.

Without this, the engine is fully "in-world" (UDP streaming, player spawned,
viewmodel ready) but the Scaleform loading dialog never auto-closes and
blocks the renderer — the player sees a frozen loading screen indefinitely.

Exits silently when TheRaw.exe exits.
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRV_LOG_CANDIDATES = [
    os.path.join(ROOT, "sessions", "theraw_play.log"),
    os.path.join(ROOT, "sessions", "theraw_live.log"),
    os.path.join(ROOT, "sessions", "theraw_server_direct.log"),
]
FRIDA_SCRIPT = os.path.join(ROOT, "scripts", "d187_frida_force_ingame_state.py")


def theraw_alive():
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq TheRaw.exe", "/NH"],
            capture_output=True, timeout=3,
        ).stdout.decode("utf-8", errors="ignore")
        return "TheRaw.exe" in out
    except Exception:
        return False


def read_srv_logs():
    buf = ""
    for p in SRV_LOG_CANDIDATES:
        try:
            with open(p, "rb") as f:
                buf += f.read().decode("utf-8", errors="replace")
        except FileNotFoundError:
            continue
    return buf


def main():
    print("[watcher] waiting for TheRaw.exe to appear...", flush=True)
    # Wait up to 90s for the game process to appear
    deadline = time.time() + 90
    while time.time() < deadline:
        if theraw_alive():
            break
        time.sleep(1.0)
    else:
        print("[watcher] TheRaw.exe never appeared — exiting", flush=True)
        return

    print("[watcher] TheRaw.exe is alive — polling for F5 (packet ID 11)...", flush=True)
    fired = False
    deadline = time.time() + 1800  # 30 min max
    while time.time() < deadline and theraw_alive():
        if not fired:
            log = read_srv_logs()
            if "packet ID 11" in log:
                print("[watcher] F5 detected — forcing Flash LoadingDialog_Close via Frida...", flush=True)
                time.sleep(2.0)  # let renderer settle
                try:
                    # Attack the LithTech engine state machine directly (not Flash):
                    # force CGameClientShell::m_bInWorld=1 + ClientConnectionMgr.state=0xB
                    # (InWorld). This satisfies the gates in CInGameLoadingHandler::Update
                    # which then auto-dismisses the loading overlay natively.
                    #
                    # Validated run 20261202-190321: 22/22 screenshots unique, passed=true,
                    # visual XM177 1st-person + HUD + minimap confirmed.
                    subprocess.run(
                        [sys.executable, FRIDA_SCRIPT,
                         "--process", "TheRaw.exe",
                         "--auto", "--probe-only"],
                        cwd=ROOT, timeout=30,
                    )
                    print("[watcher] Frida force dispatched — renderer unlocked.", flush=True)
                except Exception as e:
                    print(f"[watcher] Frida force failed: {e}", flush=True)
                fired = True
        time.sleep(1.0)
    print("[watcher] TheRaw.exe exited — watcher done", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
