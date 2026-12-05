"""District 187 — Bot UI live validator.

Launches the full stack (mock Hermit server + TheRaw.exe), tails the live
mock-server log, parses every CQ_CreateRoom packet the client sends, and
reports whether the SWF patch is active (ticket field carries the 0xD1
sentinel) or silent (plain gamble ticket).

Also captures PNG screenshots of the client window every N seconds so we
have a visual trail even when the operator cannot take screenshots.

Output lives in:
    targets/district-187/autotest-runs/<timestamp>-bot-ui/

Usage:
    python scripts/d187_bot_ui_test.py [--seconds 180] [--shot-every 5]
"""
from __future__ import annotations

import argparse
import ctypes
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime

import win32con
import win32gui
import win32process
import win32ui
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT_DIR = os.path.join(ROOT, "targets", "district-187", "client-rebirth")
TRAFFIC_DIR = os.path.join(ROOT, "targets", "district-187", "traffic")
RUNS_DIR = os.path.join(ROOT, "targets", "district-187", "autotest-runs")
MOCK_LOG = os.path.join(TRAFFIC_DIR, "mock_server_live.log")
MOCK_SERVER = os.path.join(ROOT, "scripts", "d187-mock-server.py")

GAME_ARGS = [
    "-arch", "game", "-archcfg", "Default.archcfg",
    "-windowtitle", "District 187: Sin Streets",
    "+gs_ip", "127.0.0.1", "+gs_port", "12000",
    "+windowed", "1", "+ScreenWidth", "1280", "+ScreenHeight", "720",
]

user32 = ctypes.windll.user32
PW_RENDERFULLCONTENT = 2

# UI flow — coordinates taken from scripts/d187_autotest.py cmd_e2e
UI_STEPS = [
    ("sleep", 12),
    ("shot", "01_login"),
    ("click", 644, 588), ("sleep", 0.5),
    ("type", "1234"), ("sleep", 0.5),
    ("click", 614, 626), ("sleep", 5),
    ("shot", "02_notice"),
    ("click", 643, 600), ("sleep", 2),
    ("shot", "03_server_list"),
    ("dclick", 650, 158), ("sleep", 3),
    ("shot", "04_channel_list"),
    ("dclick", 580, 157), ("sleep", 4),
    ("shot", "05_lobby"),
    ("click", 757, 32), ("sleep", 3),      # open Create Room dialog
    ("shot", "06_create_room_opened"),
    # Dialog opens with gambleRoomBtn ("vs Bots") pre-selected by the SWF patch.
    ("click", 589, 574), ("sleep", 4),     # confirm — triggers CQ_CreateRoom
    ("shot", "07_wait_room"),
    ("key", 0x74), ("sleep", 10),          # VK_F5 — start match
    ("shot", "08_after_f5"),
]

CQ_CREATEROOM_RE = re.compile(
    r"\[DBG\] CQ_CreateRoom raw \[(\d+)B\]:\s+([0-9a-f ]+)"
)


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def logw(run: str, msg: str) -> None:
    line = f"[{ts()}] {msg}"
    print(line, flush=True)
    with open(os.path.join(run, "validator.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def kill_existing() -> None:
    for exe in ("TheRaw.exe", "TheRawServer.exe", "python.exe"):
        # we don't want to kill the validator itself; target python only via WMIC filter
        if exe == "python.exe":
            # kill any python running the mock server
            try:
                out = subprocess.run(
                    ["wmic", "process", "where",
                     "name='python.exe' and CommandLine like '%d187-mock-server%'",
                     "get", "ProcessId", "/format:value"],
                    capture_output=True, text=True, timeout=5)
                for ln in out.stdout.splitlines():
                    if "ProcessId=" in ln:
                        pid = ln.split("=", 1)[1].strip()
                        if pid.isdigit():
                            subprocess.run(["taskkill", "/F", "/PID", pid],
                                           capture_output=True)
            except Exception:
                pass
        else:
            subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True)


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        s.connect((host, port))
        s.close()
        return False
    except OSError:
        return True


def start_mock(run: str) -> subprocess.Popen:
    # Truncate live log so only this session's events appear.
    os.makedirs(TRAFFIC_DIR, exist_ok=True)
    open(MOCK_LOG, "w").close()
    logw(run, f"truncated {MOCK_LOG}")
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    log_fp = open(os.path.join(run, "mock_server.stdout"), "w",
                  encoding="utf-8", errors="replace")
    return subprocess.Popen(
        [sys.executable, MOCK_SERVER],
        cwd=ROOT, env=env, stdout=log_fp, stderr=subprocess.STDOUT,
    )


def start_game() -> subprocess.Popen:
    env = dict(os.environ, __COMPAT_LAYER="RunAsInvoker")
    return subprocess.Popen(
        [os.path.join(CLIENT_DIR, "TheRaw.exe"), *GAME_ARGS],
        cwd=CLIENT_DIR, env=env,
    )


def find_main_hwnd(pid: int):
    found = []

    def cb(hwnd, _):
        try:
            if win32process.GetWindowThreadProcessId(hwnd)[1] != pid:
                return True
            if not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd):
                return True
            l, t, r, b = win32gui.GetClientRect(hwnd)
            if r - l > 300 and b - t > 200:
                found.append(hwnd)
        except Exception:
            pass
        return True

    win32gui.EnumWindows(cb, None)
    return found[0] if found else None


def screenshot(hwnd, path: str) -> bool:
    try:
        l, t, r, b = win32gui.GetClientRect(hwnd)
        w, h = r - l, b - t
        if w <= 0 or h <= 0:
            return False
        hdc = win32gui.GetWindowDC(hwnd)
        src = win32ui.CreateDCFromHandle(hdc)
        mem = src.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(src, w, h)
        mem.SelectObject(bmp)
        user32.PrintWindow(hwnd, mem.GetSafeHdc(), PW_RENDERFULLCONTENT | 1)
        info = bmp.GetInfo()
        img = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]),
                               bmp.GetBitmapBits(True), "raw", "BGRX", 0, 1)
        img.save(path)
        win32gui.DeleteObject(bmp.GetHandle())
        mem.DeleteDC()
        src.DeleteDC()
        win32gui.ReleaseDC(hwnd, hdc)
        return True
    except Exception as e:
        print(f"screenshot err: {e}")
        return False


def click(hwnd, x, y, double=False):
    lp = (y << 16) | (x & 0xFFFF)
    win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, lp)
    time.sleep(0.05)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lp)
    time.sleep(0.08)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, lp)
    if double:
        time.sleep(0.1)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lp)
        time.sleep(0.08)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, lp)


def type_text(hwnd, text: str):
    for ch in text:
        win32gui.PostMessage(hwnd, win32con.WM_CHAR, ord(ch), 1)
        time.sleep(0.04)


def run_step(hwnd, run: str, step):
    op = step[0]
    if op == "sleep":
        time.sleep(float(step[1]))
    elif op == "click":
        click(hwnd, int(step[1]), int(step[2]))
    elif op == "dclick":
        click(hwnd, int(step[1]), int(step[2]), double=True)
    elif op == "type":
        type_text(hwnd, step[1])
    elif op == "key":
        vk = int(step[1])
        win32gui.PostMessage(hwnd, win32con.WM_KEYDOWN, vk, 1)
        time.sleep(0.05)
        win32gui.PostMessage(hwnd, win32con.WM_KEYUP, vk, 0xC0000001)
    elif op == "shot":
        screenshot(hwnd, os.path.join(run, f"{step[1]}.png"))
    logw(run, "step: " + " ".join(str(s) for s in step))


def parse_ticket(raw_hex: str):
    """Scan decoded CQ_CreateRoom payload for the D187 sentinel.

    Two encoding modes are accepted:
      (A) Ticket u32 with 0xD1 magic (primary — bytes [00, D1, lo, 80|...])
      (B) Room-name tag "[D187:T<idx>]" / "[D187:C<idx>]" (fallback used because
          the native C++ bridge discards the AS2 ticket value).
    """
    bs = bytes.fromhex(raw_hex.replace(" ", ""))
    # Mode A: binary ticket field
    for i in range(16, len(bs) - 3):
        if (bs[i] == 0x00 and bs[i + 1] == 0xD1
                and (bs[i + 3] & 0x80)):
            v = int.from_bytes(bs[i:i + 4], "little")
            mode = (v >> 30) & 1
            val = (v >> 16) & 0x3FFF
            return {"source": "ticket", "offset": i, "ticket": v,
                    "mode": mode, "value": val}
    # Mode B: tag inside ASCII name field
    import re as _re
    text = bs.decode("latin-1", "ignore")
    m = _re.search(r"\[D187:([TC])(\d+)\]", text)
    if m:
        kind, ival = m.group(1), int(m.group(2))
        return {"source": "name_tag", "offset": m.start(),
                "mode": 0 if kind == "T" else 1, "value": ival}
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="D187 Bot-UI live validator")
    ap.add_argument("--seconds", type=int, default=180)
    ap.add_argument("--shot-every", type=int, default=5)
    args = ap.parse_args()

    run = os.path.join(RUNS_DIR, datetime.now().strftime("%Y%m%d-%H%M%S") + "-bot-ui")
    os.makedirs(run, exist_ok=True)
    print(f"RUN dir: {run}")

    logw(run, "killing stale TheRaw / TheRawServer / mock server…")
    kill_existing()
    time.sleep(1.0)

    mock = start_mock(run)
    logw(run, f"mock server pid={mock.pid}")
    # Wait until TCP/12000 is bound.
    t0 = time.time()
    while time.time() - t0 < 10 and port_free(12000):
        time.sleep(0.2)
    if port_free(12000):
        logw(run, "ERROR: mock server did not bind TCP 12000 in 10s")
        mock.kill()
        return 2
    logw(run, "mock server listening on 12000")

    game = start_game()
    logw(run, f"TheRaw.exe pid={game.pid}")

    # Wait for window
    hwnd = None
    t0 = time.time()
    while time.time() - t0 < 60 and hwnd is None:
        if game.poll() is not None:
            logw(run, f"TheRaw.exe exited early code=0x{game.returncode & 0xFFFFFFFF:08X}")
            break
        hwnd = find_main_hwnd(game.pid)
        time.sleep(0.5)
    logw(run, f"game window hwnd={hwnd}")

    # Autopilot the UI through login → lobby → Create Room → Confirm
    import threading
    def _drive():
        try:
            if not hwnd:
                return
            for step in UI_STEPS:
                if game.poll() is not None:
                    logw(run, "autopilot aborted: game exited")
                    return
                run_step(hwnd, run, step)
            logw(run, "autopilot: UI_STEPS completed")
        except Exception as e:
            logw(run, f"autopilot error: {e}")

    driver = threading.Thread(target=_drive, daemon=True)
    driver.start()

    log_fp = open(MOCK_LOG, "r", encoding="utf-8", errors="replace")
    t_start = time.time()
    last_shot = 0.0
    shots = 0
    createroom_events = []
    seen_login = False
    seen_lobby = False
    seen_battle_start = False
    seen_disconnect = False
    screen_warn = False

    while time.time() - t_start < args.seconds:
        if game.poll() is not None:
            logw(run, f"TheRaw.exe EXITED code=0x{game.returncode & 0xFFFFFFFF:08X}")
            break

        # Tail new log lines
        for line in log_fp:
            line = line.rstrip()
            if "CQ_JoyGameLogin" in line and not seen_login:
                seen_login = True
                logw(run, "[STAGE] login ack received")
            elif "CQ_EnterUser" in line and not seen_lobby:
                seen_lobby = True
                logw(run, "[STAGE] entered lobby")
            elif "SN_BattleStart" in line and not seen_battle_start:
                seen_battle_start = True
                logw(run, "[STAGE] battle start dispatched to client")
            elif "WinError 10054" in line and not seen_disconnect:
                seen_disconnect = True
                logw(run, "[WARN] client dropped TCP (10054)")
            m = CQ_CREATEROOM_RE.search(line)
            if m:
                raw = m.group(2).strip()
                parsed = parse_ticket(raw)
                stamp = ts()
                entry = {"ts": stamp, "raw": raw, "d187": parsed}
                createroom_events.append(entry)
                if parsed:
                    kind = "Tier" if parsed["mode"] == 0 else "Clan"
                    logw(run,
                         f"[PASS] CQ_CreateRoom #{len(createroom_events)} "
                         f"HAS D187 magic! mode={parsed['mode']} ({kind}) "
                         f"value={parsed['value']} offset={parsed['offset']}")
                else:
                    logw(run,
                         f"[FAIL] CQ_CreateRoom #{len(createroom_events)} "
                         f"NO D187 magic — SWF patch NOT active (vanilla gamble ticket)")
                if hwnd:
                    shot = os.path.join(run, f"createroom_{len(createroom_events):02d}.png")
                    screenshot(hwnd, shot)

        # Periodic screenshots
        if hwnd and time.time() - last_shot >= args.shot_every:
            last_shot = time.time()
            shot = os.path.join(run, f"periodic_{shots:03d}.png")
            if screenshot(hwnd, shot):
                shots += 1
            elif not screen_warn:
                logw(run, "WARN: screenshot failed (DXVK may not expose BitBlt).")
                screen_warn = True

        time.sleep(0.3)

    # Cleanup
    if game.poll() is None:
        game.kill()
    if mock.poll() is None:
        mock.kill()

    # Summary
    patch_hits = sum(1 for e in createroom_events if e["d187"])
    lines = [
        "=" * 70,
        f"RUN: {run}",
        f"login seen    : {seen_login}",
        f"lobby seen    : {seen_lobby}",
        f"CreateRoom    : {len(createroom_events)} total",
        f"  with D187   : {patch_hits}",
        f"  vanilla     : {len(createroom_events) - patch_hits}",
        f"battle start  : {seen_battle_start}",
        f"tcp disconnect: {seen_disconnect}",
        f"screenshots   : {shots} periodic + {len(createroom_events)} event",
        "=" * 70,
    ]
    for ln in lines:
        logw(run, ln)

    if len(createroom_events) == 0:
        logw(run, "VERDICT: INCONCLUSIVE — no CQ_CreateRoom captured. Open the dialog and submit a room.")
        return 1
    if patch_hits == 0:
        logw(run, "VERDICT: FAIL — SWF patch NOT active. Game likely still loading original Menu.gfx. "
                 "Check Game\\Interface\\Flash\\Menu.gfx size (should be 533,905).")
        return 3
    if patch_hits < len(createroom_events):
        logw(run, "VERDICT: PARTIAL — patch worked for some rooms but not all. Review per-event logs.")
        return 4
    logw(run, "VERDICT: PASS — SWF patch is active and the ticket field carries the D187 payload.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
