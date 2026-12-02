#!/usr/bin/env python3
"""
District 187 — one-shot playable launcher.

Launches the full stack (mock server + TheRawServer + TheRaw.exe), waits for
the player to press F5 in-game, then auto-forces the Flash LoadingDialog_Close
dispatcher via Frida. This unblocks the renderer so the 3D world appears.

Usage (no arguments — fully automated):
    python scripts/d187_play.py

The script exits when TheRaw.exe is closed by the user.
"""
import os
import subprocess
import sys
import time
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOCK_SCRIPT = os.path.join(ROOT, "scripts", "d187-mock-server.py")
RAW_SERVER = os.path.join(ROOT, "targets", "district-187", "client-rebirth", "TheRawServer.exe")
CLIENT_DIR = os.path.join(ROOT, "targets", "district-187", "client-rebirth")
CLIENT = os.path.join(CLIENT_DIR, "TheRaw.exe")
FRIDA_FORCE = os.path.join(ROOT, "scripts", "d187_frida_force_loadcomplete.py")

GAME_ARGS = [
    "-arch", "game", "-archcfg", "Default.archcfg",
    "-windowtitle", "District 187: Sin Streets",
    "+gs_ip", "127.0.0.1", "+gs_port", "12000",
    "+windowed", "1", "+ScreenWidth", "1280", "+ScreenHeight", "720",
    "+FlashDevMode", "1",
]


def kill_stale():
    for name in ("TheRaw.exe", "TheRawServer.exe"):
        subprocess.run(["taskkill", "/F", "/IM", name], capture_output=True)


def start_mock():
    log = open(os.path.join(ROOT, "sessions", "mock_play.log"), "ab")
    return subprocess.Popen(
        [sys.executable, "-u", MOCK_SCRIPT, "--map", "Arrival"],
        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def start_raw_server():
    log = open(os.path.join(ROOT, "sessions", "theraw_play.log"), "ab")
    return subprocess.Popen(
        [RAW_SERVER, "--map", "Arrival", "--port", "27888"],
        cwd=CLIENT_DIR, stdout=log, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def start_game():
    env = dict(os.environ, __COMPAT_LAYER="RunAsInvoker")
    return subprocess.Popen([CLIENT, *GAME_ARGS], cwd=CLIENT_DIR, env=env)


def wait_for_f5_and_force(game_pid):
    """Background thread: poll TheRawServer log for the UDP packet-ID 11 (first player
    movement update) which fires right after F5. Then attach Frida and force the dispatcher."""
    srv_log = os.path.join(ROOT, "sessions", "theraw_play.log")
    print("[play] waiting for in-match UDP stream (sign that F5 fired)...", flush=True)
    deadline = time.time() + 600
    while time.time() < deadline:
        try:
            with open(srv_log, "rb") as f:
                text = f.read().decode("utf-8", errors="replace")
            if "packet ID 11" in text:
                break
        except FileNotFoundError:
            pass
        time.sleep(1.0)
    else:
        print("[play] timeout waiting for F5 — aborting Frida force", flush=True)
        return
    print("[play] F5 detected — attaching Frida in 2s and forcing LoadingDialog_Close...", flush=True)
    time.sleep(2.0)
    subprocess.run(
        [sys.executable, FRIDA_FORCE, "--proc", "TheRaw.exe",
         "--force", "LoadingDialog_Close", "--seconds", "3"],
        cwd=ROOT,
    )
    print("[play] Frida force dispatched — renderer should now show the 3D world.", flush=True)


def main():
    os.makedirs(os.path.join(ROOT, "sessions"), exist_ok=True)
    print("[play] killing stale processes...", flush=True)
    kill_stale()
    time.sleep(1.0)

    print("[play] starting mock server on tcp/12000...", flush=True)
    p_mock = start_mock()
    time.sleep(2.0)

    print("[play] starting TheRawServer on udp/27888...", flush=True)
    p_srv = start_raw_server()
    time.sleep(2.0)

    print("[play] launching TheRaw.exe client...", flush=True)
    p_game = start_game()
    print(f"[play] TheRaw.exe pid={p_game.pid}", flush=True)
    print("[play] >>> LOG IN (Dopamine1 / 1234), ENTER LOBBY, CREATE ROOM, PRESS F5 <<<", flush=True)

    # Background monitor: force LoadingDialog_Close once F5 fires
    t = threading.Thread(target=wait_for_f5_and_force, args=(p_game.pid,), daemon=True)
    t.start()

    # Wait for game to exit
    try:
        p_game.wait()
    except KeyboardInterrupt:
        p_game.kill()

    print("[play] game exited — cleaning up...", flush=True)
    for p in (p_srv, p_mock):
        try: p.terminate()
        except Exception: pass


if __name__ == "__main__":
    main()
