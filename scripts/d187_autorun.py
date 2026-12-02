#!/usr/bin/env python3
"""
d187_autorun.py -- Zero-click automated game test runner for District 187.

Objective: Start mock server + TheRaw.exe + Frida monitor, drive the full
           login->lobby->waiting-room->battle flow with no UI interaction, then
           generate a session report at sessions/live_<ts>_report.md.
Input:  None required.
Output: sessions/live_<ts>.jsonl + sessions/live_<ts>_report.md
"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIENT_DIR = ROOT / "targets" / "district-187" / "client-rebirth"
MOCK_SERVER = ROOT / "scripts" / "d187-mock-server.py"
SESSION_MONITOR = ROOT / "scripts" / "d187_session_monitor.py"
SESSIONS_DIR = ROOT / "sessions"
THERAW_EXE = CLIENT_DIR / "TheRaw.exe"
THERAW_SERVER_EXE = CLIENT_DIR / "TheRawServer.exe"

DEFAULT_TCP_PORT = 12000
DEFAULT_UDP_PORT = 27888
DEFAULT_TIMEOUT = 90   # seconds to record after game launches


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) != 0


def _wait_port_open(port: int, host: str = "127.0.0.1", timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _port_free(port, host):
            return True
        time.sleep(0.3)
    return False


def _udp_port_open(port: int, host: str = "127.0.0.1", timeout: float = 10.0) -> bool:
    """Probe UDP port by sending a 0-byte datagram and checking ICMP unreachable."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(0.3)
                s.sendto(b"\x00", (host, port))
            return True
        except (OSError, socket.timeout):
            pass
        time.sleep(0.5)
    return False


def _kill_proc(name: str) -> None:
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", name],
            capture_output=True, timeout=5
        )
    except Exception:
        pass


def _proc_running(name: str) -> bool:
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"],
            capture_output=True, timeout=3
        ).stdout.decode("utf-8", errors="ignore")
        return name.lower() in out.lower()
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="d187_autorun -- zero-click automated District 187 test runner"
    )
    parser.add_argument("--timeout",   type=int, default=DEFAULT_TIMEOUT,
                        help=f"Seconds to record after game starts (default: {DEFAULT_TIMEOUT})")
    parser.add_argument("--map",       default="Arrival.World00p",
                        help="Battle map (default: Arrival.World00p)")
    parser.add_argument("--no-frida",  action="store_true",
                        help="Skip Frida session monitor (faster but no runtime hooks)")
    parser.add_argument("--force",     action="store_true",
                        help="Kill existing TheRaw.exe / mock server before starting")
    parser.add_argument("--keep-game", action="store_true",
                        help="Leave TheRaw.exe running after the test")
    args = parser.parse_args()

    print("=" * 64)
    print("  D187 AUTORUN -- Zero-click automated test runner")
    print(f"  Map: {args.map}  |  Timeout: {args.timeout}s  |  Frida: {not args.no_frida}")
    print("=" * 64)

    procs: list[subprocess.Popen] = []

    def _cleanup(sig=None, frame=None):
        print("\n[autorun] Cleaning up...")
        if not args.keep_game:
            _kill_proc("TheRaw.exe")
        for p in procs:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        sys.exit(0)

    signal.signal(signal.SIGINT, _cleanup)
    signal.signal(signal.SIGTERM, _cleanup)

    # ------------------------------------------------------------------
    # 0. Preflight checks
    # ------------------------------------------------------------------
    if not THERAW_EXE.exists():
        print(f"[autorun] ERROR: TheRaw.exe not found at {THERAW_EXE}")
        return 1

    if args.force:
        print("[autorun] --force: killing any running TheRaw.exe / mock server...")
        _kill_proc("TheRaw.exe")
        time.sleep(0.5)
        # kill python processes holding port 12000
        try:
            out = subprocess.run(
                ["netstat", "-ano"], capture_output=True, timeout=5
            ).stdout.decode("utf-8", errors="ignore")
            for line in out.splitlines():
                if f":{DEFAULT_TCP_PORT}" in line and "LISTENING" in line:
                    pid = line.split()[-1]
                    subprocess.run(["taskkill", "/F", "/PID", pid],
                                   capture_output=True, timeout=3)
        except Exception:
            pass
        time.sleep(1.0)

    if not _port_free(DEFAULT_TCP_PORT):
        print(f"[autorun] ERROR: Port {DEFAULT_TCP_PORT} is already in use.")
        print("          Use --force to kill existing server, or close it manually.")
        print("          (If you have a live mock server running, do NOT use --force)")
        return 1

    # ------------------------------------------------------------------
    # 1. Start mock server with D187_AUTORUN=1
    # ------------------------------------------------------------------
    print(f"\n[autorun] [1/5] Starting mock server (port {DEFAULT_TCP_PORT}, D187_AUTORUN=1)...")
    srv_env = {**os.environ, "D187_AUTORUN": "1"}
    srv_proc = subprocess.Popen(
        [sys.executable, "-u", str(MOCK_SERVER),
         "--port", str(DEFAULT_TCP_PORT), "--map", args.map],
        env=srv_env, cwd=str(ROOT),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    procs.append(srv_proc)

    # Stream server output in background thread
    def _stream_server():
        try:
            for line in iter(srv_proc.stdout.readline, ""):
                print(f"  [server] {line}", end="", flush=True)
        except Exception:
            pass
    threading.Thread(target=_stream_server, daemon=True).start()

    if not _wait_port_open(DEFAULT_TCP_PORT, timeout=12.0):
        print(f"[autorun] ERROR: Mock server did not bind to port {DEFAULT_TCP_PORT} within 12s")
        _cleanup()
        return 1
    print(f"[autorun]        Mock server ready on TCP {DEFAULT_TCP_PORT}")

    # ------------------------------------------------------------------
    # 2. Start native dedicated server (TheRawServer.exe, UDP 27888)
    # ------------------------------------------------------------------
    print(f"\n[autorun] [2/5] Starting native LithTech server (UDP {DEFAULT_UDP_PORT})...")
    if THERAW_SERVER_EXE.exists():
        if not _proc_running("TheRawServer.exe"):
            srv_host_proc = subprocess.Popen(
                [str(THERAW_SERVER_EXE),
                 "--world", f"Worlds\\{args.map}", "--port", str(DEFAULT_UDP_PORT)],
                cwd=str(CLIENT_DIR),
            )
            procs.append(srv_host_proc)
            print(f"[autorun]        TheRawServer.exe launched (PID {srv_host_proc.pid})")
        else:
            print("[autorun]        TheRawServer.exe already running -- reusing")
    else:
        print("[autorun]        TheRawServer.exe not found -- skipping (UDP gateway may be absent)")

    # ------------------------------------------------------------------
    # 3. Start session monitor (Frida)
    # ------------------------------------------------------------------
    monitor_proc = None
    if not args.no_frida:
        print(f"\n[autorun] [3/5] Starting Frida session monitor (timeout={args.timeout + 60}s)...")
        monitor_proc = subprocess.Popen(
            [sys.executable, "-u", str(SESSION_MONITOR),
             "--wait", "--timeout", str(args.timeout + 60)],
            cwd=str(ROOT),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
        )
        procs.append(monitor_proc)

        def _stream_monitor():
            try:
                for line in iter(monitor_proc.stdout.readline, ""):
                    print(f"  [monitor] {line}", end="", flush=True)
            except Exception:
                pass
        threading.Thread(target=_stream_monitor, daemon=True).start()
        print("[autorun]        Session monitor waiting for TheRaw.exe...")
    else:
        print("\n[autorun] [3/5] Frida monitor skipped (--no-frida)")

    # ------------------------------------------------------------------
    # 4. Launch TheRaw.exe
    # ------------------------------------------------------------------
    print(f"\n[autorun] [4/5] Launching TheRaw.exe from {CLIENT_DIR}...")
    if _proc_running("TheRaw.exe"):
        print("[autorun]        TheRaw.exe already running -- killing first...")
        _kill_proc("TheRaw.exe")
        time.sleep(1.0)

    game_env = os.environ.copy()
    game_env["__COMPAT_LAYER"] = "RunAsInvoker"  # bypass UAC manifest requirement (same as launch_game.bat)
    game_proc = subprocess.Popen(
        [str(THERAW_EXE),
         "-arch", "game",
         "-archcfg", "Default.archcfg",
         "-windowtitle", "District 187: Sin Streets",
         "+gs_ip", "127.0.0.1",
         "+gs_port", str(DEFAULT_TCP_PORT),
         "+windowed", "1",
         "+ScreenWidth", "1280",
         "+ScreenHeight", "720",
         "+FlashDevMode", "1"],
        cwd=str(CLIENT_DIR),
        env=game_env,
    )
    print(f"[autorun]        TheRaw.exe PID {game_proc.pid}")

    # ------------------------------------------------------------------
    # 5. Wait and monitor
    # ------------------------------------------------------------------
    print(f"\n[autorun] [5/5] Running for {args.timeout}s -- server will auto-drive login->battle...")
    print("          Press Ctrl+C to stop early.\n")

    deadline = time.monotonic() + args.timeout
    heartbeat_interval = 10
    last_hb = time.monotonic()

    while time.monotonic() < deadline:
        # Check game still alive
        if game_proc.poll() is not None:
            print(f"\n[autorun] TheRaw.exe exited (code {game_proc.returncode}) -- stopping early.")
            break

        # Check mock server still alive
        if srv_proc.poll() is not None:
            print(f"\n[autorun] Mock server exited unexpectedly (code {srv_proc.returncode})!")
            break

        # Print heartbeat
        if time.monotonic() - last_hb >= heartbeat_interval:
            elapsed = int(args.timeout - (deadline - time.monotonic()))
            remaining = int(deadline - time.monotonic())
            print(f"[autorun]   {elapsed:3d}s elapsed | {remaining:3d}s remaining", flush=True)
            last_hb = time.monotonic()

        time.sleep(1.0)

    # ------------------------------------------------------------------
    # Teardown
    # ------------------------------------------------------------------
    print("\n[autorun] Test window complete -- tearing down...")
    if not args.keep_game:
        _kill_proc("TheRaw.exe")
        print("[autorun]   TheRaw.exe killed")

    # Give monitor a moment to flush its report
    if monitor_proc is not None:
        try:
            monitor_proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            monitor_proc.terminate()

    for p in procs:
        if p.poll() is None:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Print report location
    # ------------------------------------------------------------------
    print("\n[autorun] Done!")
    reports = sorted(SESSIONS_DIR.glob("live_*_report.md"), key=lambda p: p.stat().st_mtime)
    if reports:
        latest = reports[-1]
        print(f"[autorun] Session report: {latest}")
        print(f"\n--- Preview (first 30 lines) ---")
        try:
            lines = latest.read_text(encoding="utf-8").splitlines()
            for ln in lines[:30]:
                print(ln)
            if len(lines) > 30:
                print(f"... ({len(lines) - 30} more lines)")
        except Exception:
            pass
    else:
        print("[autorun] No session report found (Frida may not have attached in time).")
        if args.no_frida:
            print("          Run without --no-frida to generate a full report.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
