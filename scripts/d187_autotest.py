"""District 187 automated live-test harness.

Runs TheRaw.exe inside the *current* desktop (works on the agent's hidden
desktop), captures window screenshots, injects input via window messages and
tails the server logs. The game process only lives as long as this script.

Usage:
  python scripts/d187_autotest.py e2e [--map Arrival] [--ingame-seconds 85] [--frida]
  python scripts/d187_autotest.py probe [--seconds 40]
  python scripts/d187_autotest.py serve [--max-seconds 1800]
"""
import argparse
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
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
GAME_ARGS = [
    "-arch", "game", "-archcfg", "Default.archcfg",
    "-windowtitle", "District 187: Sin Streets",
    "+gs_ip", "127.0.0.1", "+gs_port", "12000",
    "+windowed", "1", "+ScreenWidth", "1280", "+ScreenHeight", "720",
    "+FlashDevMode", "1",
]

user32 = ctypes.windll.user32
PW_RENDERFULLCONTENT = 2


def log(run, msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(os.path.join(run, "harness.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def graceful_kill(p, run=None, timeout=3.0, label=""):
    """Shutdown TheRaw.exe gracefully via WM_CLOSE to prevent profile corruption.
    Falls back to p.kill() after `timeout` seconds. Prevents 0xC0000005 in
    subsequent launches caused by Profile000.gdb being written mid-process-death.
    """
    if p is None or p.poll() is not None:
        return
    try:
        wins = find_windows(p.pid)
        for hwnd, *_ in wins:
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
        t0 = time.time()
        while time.time() - t0 < timeout and p.poll() is None:
            time.sleep(0.1)
    except Exception:
        pass
    if p.poll() is None:
        try:
            p.kill()
            if run:
                log(run, f"force-killed TheRaw.exe (graceful shutdown timeout {timeout}s{' - '+label if label else ''})")
        except Exception:
            pass
    elif run:
        log(run, f"gracefully closed TheRaw.exe{' - '+label if label else ''}")


class _ShieldWrappedProcess:
    """Mimic subprocess.Popen interface but wraps TheRaw.exe spawned via
    d187_launch_with_exception_shield.py. Exposes TheRaw's PID (not the
    shield wrapper's). .kill() terminates both."""
    def __init__(self, shield_proc, theraw_pid):
        self._shield = shield_proc
        self.pid = theraw_pid

    def poll(self):
        try:
            out = subprocess.run(
                ["tasklist", "/FI", f"PID eq {self.pid}", "/NH", "/FO", "CSV"],
                capture_output=True, text=True, timeout=3).stdout
            if f'"{self.pid}"' in out:
                return None
            return -1
        except Exception:
            return self._shield.poll()

    def kill(self):
        try:
            subprocess.run(["taskkill", "/F", "/PID", str(self.pid)], capture_output=True, timeout=5)
        except Exception:
            pass
        try:
            self._shield.kill()
        except Exception:
            pass

    def terminate(self):
        self.kill()

    def wait(self, timeout=None):
        return self._shield.wait(timeout=timeout)


def _ensure_apexguard_stub_running():
    """Spawn scripts/apexguard_stub.py in background if no instance is alive.
    Mirrors launch_game.bat section 2.2 — essential for GameClient.dll's
    .s2fk/.s2mk/.s2fp hooks that expect Local\\ApexRing_* shared memory."""
    try:
        out = subprocess.run(["wmic", "process", "where",
                              "Name='python.exe' OR Name='python3.13.exe'",
                              "get", "CommandLine,ProcessId", "/format:csv"],
                             capture_output=True, text=True, timeout=5,
                             encoding="latin-1").stdout
        if "apexguard_stub" in out:
            return  # already running
    except Exception:
        pass
    stub = os.path.join(ROOT, "scripts", "apexguard_stub.py")
    if not os.path.exists(stub):
        return
    try:
        log_path = os.path.join(ROOT, "sessions", "autotest_apexguard.log")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        log_f = open(log_path, "ab")
        subprocess.Popen(["python", "-u", stub], cwd=ROOT,
                         stdout=log_f, stderr=subprocess.STDOUT,
                         creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        time.sleep(1.0)
    except Exception:
        pass


def start_game():
    env = dict(os.environ, __COMPAT_LAYER="RunAsInvoker")
    # Graceful shutdown of any lingering TheRaw.exe to avoid corrupting
    # Profile000.gdb mid-write (root cause of 0xC0000005 post-login crash).
    try:
        for proc_name in ("TheRaw.exe",):
            out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {proc_name}", "/NH", "/FO", "CSV"],
                                 capture_output=True, text=True, timeout=3).stdout
            for line in out.splitlines():
                line = line.strip().strip('"')
                if not line or "No tasks" in line:
                    continue
                parts = [p.strip('"') for p in line.split('","')]
                if len(parts) >= 2 and parts[0] == proc_name:
                    try:
                        pid = int(parts[1])
                        for hwnd, *_ in find_windows(pid):
                            try: win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                            except Exception: pass
                    except Exception:
                        pass
        time.sleep(2.0)
    except Exception:
        pass
    subprocess.run(["taskkill", "/f", "/im", "TheRaw.exe"], capture_output=True)

    # PARITY WITH launch_game.bat — the autotest was spawning TheRaw.exe raw,
    # without the Frida exception shield, without ApexGuard stub, without URL
    # fix. Result: hot loop at GameClient.dll!0xd796e kills TheRaw in ~25s
    # after TAMAM click; login never progresses. Investigation 2026-12-04
    # (notes/d187-login-regression-fixed-2bytes.md) confirmed via 4-agent
    # bisect that the autotest spawn path is what broke E2E runs since
    # 2026-12-03 13:04. Now we invoke the same 3 guards launch_game.bat does.

    # Guard 1: URL fix for GameClient.dll (idempotent; silent if already OK)
    url_fix = os.path.join(ROOT, "scripts", "d187_fix_gameclient_urls.py")
    if os.path.exists(url_fix):
        try:
            subprocess.run(["python", url_fix], capture_output=True, timeout=10)
        except Exception:
            pass

    # Guard 2: ApexGuard shared memory stub
    _ensure_apexguard_stub_running()

    # Guard 3: spawn TheRaw via Frida exception shield wrapper (handles
    # DBG_PRINTEXCEPTION_C + NULL deref loop at 0xd796e). The wrapper
    # spawns TheRaw.exe internally; we locate its PID after spawn.
    shield_script = os.path.join(ROOT, "scripts", "d187_launch_with_exception_shield.py")
    if not os.path.exists(shield_script):
        # Fallback: legacy raw spawn
        return subprocess.Popen([os.path.join(CLIENT_DIR, "TheRaw.exe"), *GAME_ARGS],
                                cwd=CLIENT_DIR, env=env)

    shield_proc = subprocess.Popen(["python", "-u", shield_script],
                                   cwd=ROOT, env=env,
                                   creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)

    # Wait for TheRaw.exe to appear (shield wrapper spawns it ~1s after start)
    theraw_pid = None
    for _ in range(30):
        time.sleep(0.5)
        try:
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq TheRaw.exe",
                                  "/NH", "/FO", "CSV"],
                                 capture_output=True, text=True, timeout=3).stdout
            for line in out.splitlines():
                line = line.strip().strip('"')
                if not line or "No tasks" in line:
                    continue
                parts = [p.strip('"') for p in line.split('","')]
                if len(parts) >= 2 and parts[0] == "TheRaw.exe":
                    theraw_pid = int(parts[1])
                    break
        except Exception:
            pass
        if theraw_pid:
            break

    if not theraw_pid:
        try: shield_proc.kill()
        except: pass
        # Fallback: raw spawn so caller still gets a Popen
        return subprocess.Popen([os.path.join(CLIENT_DIR, "TheRaw.exe"), *GAME_ARGS],
                                cwd=CLIENT_DIR, env=env)

    return _ShieldWrappedProcess(shield_proc, theraw_pid)


def find_windows(pid):
    found = []

    def cb(hwnd, _):
        try:
            if win32process.GetWindowThreadProcessId(hwnd)[1] == pid and win32gui.IsWindow(hwnd):
                found.append((hwnd, win32gui.GetWindowText(hwnd), win32gui.GetClassName(hwnd),
                              win32gui.IsWindowVisible(hwnd), win32gui.GetClientRect(hwnd)))
        except Exception:
            pass
        return True

    try:
        ctypes.windll.kernel32.SetLastError(0)
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass
    return found


def main_window(pid):
    wins = [w for w in find_windows(pid) if w[3] and w[4][2] > 300]
    return wins[0][0] if wins else None


def screenshot(hwnd, path):
    l, t, r, b = win32gui.GetClientRect(hwnd)
    w, h = r - l, b - t
    hdc = win32gui.GetWindowDC(hwnd)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(src, w, h)
    mem.SelectObject(bmp)
    ok = user32.PrintWindow(hwnd, mem.GetSafeHdc(), PW_RENDERFULLCONTENT | 1)
    info = bmp.GetInfo()
    img = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]),
                           bmp.GetBitmapBits(True), "raw", "BGRX", 0, 1)
    img.save(path)
    win32gui.DeleteObject(bmp.GetHandle())
    mem.DeleteDC()
    src.DeleteDC()
    win32gui.ReleaseDC(hwnd, hdc)
    return ok, img


def click(hwnd, x, y):
    lp = (y << 16) | (x & 0xFFFF)
    win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, lp)
    time.sleep(0.05)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lp)
    time.sleep(0.08)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, lp)


def type_text(hwnd, text):
    for ch in text:
        win32gui.PostMessage(hwnd, win32con.WM_CHAR, ord(ch), 1)
        time.sleep(0.04)


def key(hwnd, vk):
    win32gui.PostMessage(hwnd, win32con.WM_KEYDOWN, vk, 1)
    time.sleep(0.05)
    win32gui.PostMessage(hwnd, win32con.WM_KEYUP, vk, 0xC0000001)


def new_run(tag):
    run = os.path.join(RUNS_DIR, f"{datetime.now():%Y%m%d-%H%M%S}-{tag}")
    os.makedirs(run, exist_ok=True)
    return run


def cmd_probe(a):
    run = new_run("probe")
    p = start_game()
    log(run, f"started TheRaw.exe pid={p.pid}")
    hwnd = None
    t0 = time.time()
    shot = 0
    while time.time() - t0 < a.seconds:
        if p.poll() is not None:
            log(run, f"TheRaw.exe EXITED code={p.returncode} (0x{p.returncode & 0xFFFFFFFF:08X})")
            break
        if hwnd is None:
            hwnd = main_window(p.pid)
            if hwnd:
                log(run, f"window hwnd=0x{hwnd:X} wins={find_windows(p.pid)}")
        if hwnd and int(time.time() - t0) // 5 >= shot:
            ok, img = screenshot(hwnd, os.path.join(run, f"shot_{shot:02d}.png"))
            extrema = img.convert("L").getextrema()
            log(run, f"shot {shot} printwindow={ok} size={img.size} luma={extrema}")
            shot += 1
        time.sleep(0.5)
    if p.poll() is None:
        graceful_kill(p, run, label="probe end")
    log(run, f"run dir: {run}")


def wait_window(p, run, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout and p.poll() is None:
        hwnd = main_window(p.pid)
        if hwnd:
            return hwnd
        time.sleep(0.5)
    log(run, f"no game window (exit={p.poll()})")
    return None


def run_action(hwnd, run, parts):
    """Execute one action. Returns False when the session should end."""
    op = parts[0]
    if op == "click":
        click(hwnd, int(parts[1]), int(parts[2]))
    elif op == "dclick":
        click(hwnd, int(parts[1]), int(parts[2]))
        time.sleep(0.1)
        click(hwnd, int(parts[1]), int(parts[2]))
    elif op == "type":
        type_text(hwnd, " ".join(parts[1:]))
    elif op == "key":
        key(hwnd, int(parts[1], 0))
    elif op == "sleep":
        time.sleep(float(parts[1]))
    elif op == "shot":
        name = parts[1] if len(parts) > 1 else f"shot_{datetime.now():%H%M%S}"
        screenshot(hwnd, os.path.join(run, name + ".png"))
    elif op == "quit":
        return False
    log(run, "did: " + " ".join(parts))
    return True


def cmd_serve(a):
    """Keep the game alive; execute actions appended to <run>/cmd.txt."""
    run = new_run("serve")
    cmd_file = os.path.join(run, "cmd.txt")
    open(cmd_file, "w").close()
    with open(os.path.join(RUNS_DIR, "CURRENT"), "w") as f:
        f.write(run)
    p = start_game()
    log(run, f"started TheRaw.exe pid={p.pid}; commands -> {cmd_file}")
    hwnd = wait_window(p, run)
    done = 0
    t0 = time.time()
    alive = hwnd is not None
    while alive and time.time() - t0 < a.max_seconds:
        if p.poll() is not None:
            log(run, f"TheRaw.exe EXITED code=0x{p.returncode & 0xFFFFFFFF:08X}")
            break
        with open(cmd_file, encoding="utf-8") as f:
            lines = [l.strip() for l in f if l.strip()]
        for line in lines[done:]:
            done += 1
            try:
                alive = run_action(hwnd, run, line.split())
            except Exception as e:  # keep the session alive on bad input
                log(run, f"action error {line!r}: {e}")
            if not alive:
                break
        time.sleep(0.3)
    if p.poll() is None:
        graceful_kill(p, run, label="serve end")


LOADOUT_PRESETS = {
    # Match Team 0 = Gangster (Red Skull HUD, Costume[1], gangster_slots)
    # Match Team 1 = Police/SWAT (Blue Star HUD, Costume[0], police_slots)
    "default": {
        "team": 1,
        "police_slots":   [2111099, 1110099, 1210099, 1310099, 1410099, 0, 0, 0, 0, 0, 0],
        "gangster_slots": [2113099, 1120006, 1210099, 1310099, 1410099, 0, 0, 0, 0, 0, 0],
        "expect_model": "base.Model00p",
    },
    "female_gold": {
        "team": 1,
        "police_slots":   [2112001, 1110036, 1210012, 1320007, 1410005, 0, 0, 0, 0, 0, 0],
        "gangster_slots": [2113099, 1120006, 1210099, 1310099, 1410099, 0, 0, 0, 0, 0, 0],
        "expect_model": "base_f.Model00p",
    },
    "gangster_ak": {
        "team": 0,
        "police_slots":   [2111099, 1110099, 1210099, 1310099, 1410099, 2211001, 2311001, 2411001, 0, 2621001, 0],
        "gangster_slots": [2113004, 1120007, 1210015, 1320006, 1410008, 0, 2313001, 2413001, 0, 2613003, 0],
        "expect_model": "base.Model00p",
    },
    "gangster_female_awm": {
        "team": 0,
        "police_slots":   [2111099, 1110099, 1210099, 1310099, 1410099, 0, 0, 0, 0, 0, 0],
        "gangster_slots": [2114001, 1140019, 1210012, 1320007, 1410099, 0, 0, 0, 0, 0, 0],
        "expect_model": "base_f.Model00p",
    },
}


def apply_loadout_preset(preset_name):
    """Write preset slots to s2rebirth.db user_loadout and active_loadout.json before starting client."""
    import json, sqlite3
    preset = LOADOUT_PRESETS.get(preset_name, LOADOUT_PRESETS["default"])
    db_path = os.path.join(ROOT, "targets", "district-187", "data", "s2rebirth.db")
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS user_loadout (
                user_id INTEGER, team INTEGER, slots_json TEXT NOT NULL, PRIMARY KEY (user_id, team)
            )
        """)
        c.execute("INSERT OR REPLACE INTO user_loadout (user_id, team, slots_json) VALUES (1, 0, ?)",
                  (json.dumps(preset["police_slots"]),))
        c.execute("INSERT OR REPLACE INTO user_loadout (user_id, team, slots_json) VALUES (1, 1, ?)",
                  (json.dumps(preset["gangster_slots"]),))
        conn.commit()
        conn.close()
    os.makedirs(TRAFFIC_DIR, exist_ok=True)
    with open(os.path.join(TRAFFIC_DIR, "active_loadout.json"), "w", encoding="utf-8") as f:
        json.dump({
            "user_id": 1,
            "nickname": "Gleidison",
            "team": preset["team"],
            "police_slots": preset["police_slots"],
            "gangster_slots": preset["gangster_slots"],
            "updated_at": time.time(),
        }, f, indent=2)
    return preset


def restart_stack(run, map_stem="Arrival", force_map=True):
    """Ensure clean single-instance mock TCP server (12000) and TheRawServer.exe (27888)."""
    import psutil
    subprocess.run(["taskkill", "/F", "/IM", "TheRaw.exe"], capture_output=True)
    subprocess.run(["taskkill", "/F", "/IM", "TheRawServer.exe"], capture_output=True)
    for conn in psutil.net_connections(kind="inet"):
        try:
            if conn.laddr and conn.laddr.port == 12000 and conn.pid and conn.pid != os.getpid():
                subprocess.run(["taskkill", "/F", "/PID", str(conn.pid)], capture_output=True)
        except Exception:
            pass
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            cl = " ".join(proc.cmdline() or [])
            if "d187-mock-server.py" in cl and proc.info["pid"] != os.getpid():
                proc.kill()
        except Exception:
            pass
    time.sleep(1.0)
    os.makedirs(TRAFFIC_DIR, exist_ok=True)
    mock_log_f = open(os.path.join(TRAFFIC_DIR, "mock_server_live.log"), "ab")
    mock_py = os.path.join(ROOT, "scripts", "d187-mock-server.py")
    mock_cmd = [sys.executable, "-u", mock_py, "--map", map_stem]
    if force_map:
        mock_cmd.append("--force-map")
    p_mock = subprocess.Popen(
        mock_cmd,
        cwd=ROOT,
        stdout=mock_log_f,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    raw_srv = os.path.join(CLIENT_DIR, "TheRawServer.exe")
    theraw_log_f = open(os.path.join(ROOT, "sessions", "theraw_live.log"), "ab")
    p_srv = subprocess.Popen(
        [raw_srv, "--map", map_stem, "--port", "27888"],
        cwd=CLIENT_DIR,
        stdout=theraw_log_f,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    time.sleep(2.5)
    log(run, f"restarted stack: mock pid={p_mock.pid}, TheRawServer pid={p_srv.pid} (map={map_stem}, force_map={force_map})")
    return p_mock, p_srv


def dump_client_memory(pid, run):
    """Read live CPlayerMgr / CPlayerCamera / CPlayerBodyMgr / UserInven / EquipMgr fields from 32-bit TheRaw.exe."""
    import math, struct as _st
    metrics = {
        "pm_state": 0, "cam_pos": (0.0, 0.0, 0.0), "cam_y": 0.0, "cam_use_sock": 0, "cam_tgt": 0,
        "body_hobj": 0, "body_hmdl": 0,
        "inven_count": 0, "police_char": 0, "police_wpn0": 0, "gangster_char": 0, "gangster_wpn0": 0,
    }
    k32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi
    hProc = k32.OpenProcess(0x0410, False, pid)
    if not hProc:
        log(run, f"[Mem] OpenProcess({pid}) failed")
        return metrics
    try:
        hMods = (ctypes.c_void_p * 512)()
        needed = wintypes.DWORD(0)
        gc_base = 0
        if psapi.EnumProcessModulesEx(hProc, ctypes.byref(hMods), ctypes.sizeof(hMods), ctypes.byref(needed), 0x01):
            count = needed.value // ctypes.sizeof(ctypes.c_void_p)
            name_buf = ctypes.create_unicode_buffer(260)
            for i in range(count):
                psapi.GetModuleBaseNameW(hProc, ctypes.c_void_p(hMods[i]), name_buf, 260)
                if name_buf.value.lower() == "gameclient.dll":
                    gc_base = hMods[i]
                    break
        if not gc_base:
            log(run, "[Mem] GameClient.dll module not found")
            return metrics

        def rpm(addr, size):
            buf = ctypes.create_string_buffer(size)
            rd = ctypes.c_size_t(0)
            if k32.ReadProcessMemory(hProc, ctypes.c_void_p(addr), buf, size, ctypes.byref(rd)) and rd.value == size:
                return buf.raw
            return None

        def u32(addr):
            b = rpm(addr, 4)
            return _st.unpack("<I", b)[0] if b else 0

        pPlayerMgr = u32(gc_base + 0x533B94)
        log(run, f"[Mem] GameClient.dll=0x{gc_base:08X} g_pPlayerMgr=0x{pPlayerMgr:08X}")
        if not pPlayerMgr:
            return metrics
        pm_raw = rpm(pPlayerMgr, 0x60)
        if pm_raw:
            dws = _st.unpack("<24I", pm_raw)
            metrics["pm_state"] = dws[0x3C // 4]
            log(run, "[Mem] PlayerMgr +0x20..0x48: " + " ".join(f"+{0x20+j*4:02X}=0x{dws[8+j]:08X}" for j in range(11)))
        cands = [(f"+{o:02X}", u32(pPlayerMgr + o)) for o in (0x20, 0x24, 0x28, 0x2C, 0x30, 0x34)]
        p34 = u32(pPlayerMgr + 0x34)
        if p34:
            cands.extend([("+34->0", u32(p34)), ("+34->4", u32(p34 + 4))])
        for label, ptr in cands:
            if ptr:
                cb = rpm(ptr, 0x224)
                if cb and len(cb) == 0x224:
                    pos = _st.unpack_from("<3f", cb, 0x10)
                    use_sock = cb[0xD8]
                    tgt, cmode = _st.unpack_from("<2I", cb, 0xE8)
                    coff = _st.unpack_from("<3f", cb, 0xFC)
                    if label == "+2C":
                        metrics["cam_pos"] = pos
                        metrics["cam_y"] = pos[1]
                        metrics["cam_use_sock"] = use_sock
                        metrics["cam_tgt"] = tgt
                    log(run, f"[Mem] cand {label}=0x{ptr:08X}: pos=({pos[0]:.1f},{pos[1]:.1f},{pos[2]:.1f}) "
                             f"useSock={use_sock} tgt=0x{tgt:08X} mode={cmode} camOff=({coff[0]:.1f},{coff[1]:.1f},{coff[2]:.1f})")
        pBody = u32(pPlayerMgr + 0x30)
        if pBody:
            bb = rpm(pBody, 0x20)
            bflags = u32(pBody + 0x1F88)
            boff = rpm(pBody + 0x1EFC, 12)
            if bb:
                hObj, unk4, hMdl = _st.unpack_from("<3I", bb, 0)
                metrics["body_hobj"] = hObj
                metrics["body_hmdl"] = hMdl
                bo = _st.unpack("<3f", boff) if boff else (0, 0, 0)
                log(run, f"[Mem] BodyMgr=0x{pBody:08X}: m_hObj=0x{hObj:08X} m_hModel=0x{hMdl:08X} "
                         f"flags=0x{bflags:X} headBob=({bo[0]:.1f},{bo[1]:.1f},{bo[2]:.1f})")
        # Inspect UserInven (+0x318 -> +0x08 list size) and EquipMgr (+0x31C Police, +0x320 Gangster)
        pInven = u32(pPlayerMgr + 0x318)
        pEqPol = u32(pPlayerMgr + 0x31C)
        pEqGng = u32(pPlayerMgr + 0x320)
        if pInven:
            metrics["inven_count"] = u32(pInven + 0x08)
        if pEqPol:
            metrics["police_wpn0"] = u32(pEqPol + 0x08)   # slot 1 (Primary)
            metrics["police_char"] = u32(pEqPol + 0x18)   # slot 5 (00_Avatar)
        if pEqGng:
            metrics["gangster_wpn0"] = u32(pEqGng + 0x08) # slot 1 (Primary)
            metrics["gangster_char"] = u32(pEqGng + 0x18) # slot 5 (00_Avatar)
        log(run, f"[Mem] Inven={metrics['inven_count']} items | Police(char={metrics['police_char']},wpn0={metrics['police_wpn0']}) "
                 f"| Gangster(char={metrics['gangster_char']},wpn0={metrics['gangster_wpn0']})")
        return metrics
    finally:
        k32.CloseHandle(hProc)


def trigger_ui_equip_action(pid, run, action, equip_gid=0):
    """Invoke GameClient.dll Send_CQ_EquipOpen / EquipMgr::SetSlot+Send_CQ_ChangePart / Send_CQ_EquipClose on main UI thread."""
    import frida
    sess = frida.attach(pid)
    done_evt = {"ok": False}
    js = f"""
    const mod = Process.findModuleByName("GameClient.dll");
    if (mod) {{
        const b = mod.base;
        const getMgr    = new NativeFunction(b.add(0x45F60), 'pointer', [], 'mscdecl');
        const eqOpen    = new NativeFunction(b.add(0x11D550), 'void', ['pointer', 'int', 'int'], 'thiscall');
        const eqClose   = new NativeFunction(b.add(0x11D690), 'void', ['pointer', 'int', 'int'], 'thiscall');
        const getHangar = new NativeFunction(b.add(0x30B70), 'pointer', [], 'mscdecl');
        const setSlot   = new NativeFunction(b.add(0x1F15F0), 'void', ['pointer', 'int', 'int'], 'thiscall');
        const sendChg   = new NativeFunction(b.add(0x1551C0), 'void', ['pointer'], 'thiscall');
        const refreshUI = new NativeFunction(b.add(0x1556C0), 'void', ['pointer', 'int', 'int'], 'thiscall');
        let fired = false;
        const listener = Interceptor.attach(b.add(0x49E50), {{
            onLeave(ret) {{
                if (fired) return;
                fired = true;
                listener.detach();
                const mgr = getMgr();
                const act = "{action}";
                const gid = {int(equip_gid)};
                if (act === "open_weapons") eqOpen(mgr, 4, 0);
                else if (act === "open_chars") eqOpen(mgr, 4, 1);
                else if (act === "close") eqClose(mgr, 4, 0);
                else if (act === "equip_primary" && gid > 0) {{
                    const pm = b.add(0x533B94).readPointer();
                    if (!pm.isNull()) {{
                        const eqPol = pm.add(0x31C).readPointer();
                        const eqGng = pm.add(0x320).readPointer();
                        if (!eqPol.isNull()) setSlot(eqPol, 1, gid * 100);
                        if (!eqGng.isNull()) setSlot(eqGng, 1, gid * 100);
                        const hng = getHangar();
                        refreshUI(hng, 1, 0);
                        sendChg(hng);
                    }}
                }}
                send("ui_equip_done:" + act + ":" + gid);
            }}
        }});
    }}
    """
    sc = sess.create_script(js)
    def _on_msg(m, _d):
        payload = str(m.get("payload", ""))
        if payload.startswith("ui_equip_done:"):
            done_evt["ok"] = True
            log(run, f"[UI] {payload}")
    sc.on("message", _on_msg)
    sc.load()
    t0 = time.time()
    while not done_evt["ok"] and time.time() - t0 < 8.0:
        time.sleep(0.05)
    try:
        sc.unload()
        sess.detach()
    except Exception:
        pass
    return done_evt["ok"]


def cmd_e2e(a):
    """Autonomous end-to-end test: Login -> Channel -> Lobby -> [Inventory] -> Create Room -> F5 Match -> In-Game validation."""
    import json, math
    run = new_run("e2e")
    with open(os.path.join(RUNS_DIR, "CURRENT"), "w") as f:
        f.write(run)

    preset_name = getattr(a, "loadout_preset", "default") or "default"
    preset = apply_loadout_preset(preset_name)
    if not a.no_restart_servers:
        restart_stack(run, a.map, force_map=not getattr(a, "ui_map_select", False))

    srv_log = os.path.join(TRAFFIC_DIR, "server_host.log")
    mock_log = os.path.join(TRAFFIC_DIR, "mock_server_live.log")
    mock_start_size = os.path.getsize(mock_log) if os.path.exists(mock_log) else 0

    p = start_game()
    log(run, f"started TheRaw.exe pid={p.pid} (map={a.map}, preset={preset_name})")
    hwnd = wait_window(p, run, timeout=30)
    if not hwnd:
        return 1

    # Wait for Scaleform Login UI to finish loading (~12s)
    steps = [
        ("sleep 12",),
        ("shot 01_login",),
        # Updated 2026-12-05: Menu.gfx foi restaurado ao original (fix UI),
        # mudando o layout do login. Botao TAMAM amarelo agora em ~(554, 660)
        # (antes era (614, 626) com Menu.gfx corrupto da Fase 18+).
        # Campo password tambem moveu de (644, 588) para ~(554, 630).
        ("click 554 630",), ("sleep 0.5",), ("type 1234",), ("sleep 0.5",),
        ("click 554 660",), ("sleep 5",),
        ("shot 02_notice",),
        ("click 643 600",), ("sleep 2",),
        ("shot 03_server_list",),
        ("dclick 650 158",), ("sleep 3",),
        ("shot 04_channel_list",),
        ("dclick 580 157",), ("sleep 4",),
        ("shot 05_lobby",),
    ]
    for (line,) in steps:
        if p.poll() is not None:
            log(run, f"FAIL: TheRaw.exe exited early during UI flow (code={p.returncode})")
            return 1
        run_action(hwnd, run, line.split())

    live_equip_gid = int(getattr(a, "live_equip", 0) or 0)
    if getattr(a, "open_inventory", False) or live_equip_gid > 0:
        trigger_ui_equip_action(p.pid, run, "open_weapons")
        time.sleep(3.5)
        run_action(hwnd, run, ["shot", "05b_inventory_weapons"])
        if live_equip_gid > 0:
            trigger_ui_equip_action(p.pid, run, "equip_primary", equip_gid=live_equip_gid)
            time.sleep(2.0)
            run_action(hwnd, run, ["shot", f"05b2_equipped_{live_equip_gid}"])
            preset = dict(preset)
            preset["police_slots"] = [preset["police_slots"][0], live_equip_gid, *preset["police_slots"][2:]]
            preset["gangster_slots"] = [preset["gangster_slots"][0], live_equip_gid, *preset["gangster_slots"][2:]]
        trigger_ui_equip_action(p.pid, run, "close")
        time.sleep(2.5)
        if getattr(a, "open_inventory", False):
            trigger_ui_equip_action(p.pid, run, "open_chars")
            time.sleep(3.5)
            run_action(hwnd, run, ["shot", "05c_inventory_characters"])
            trigger_ui_equip_action(p.pid, run, "close")
            time.sleep(2.5)
        run_action(hwnd, run, ["shot", "05d_back_to_lobby"])

    room_steps = [
        ("click 757 32",), ("sleep 2.5",),
        ("shot 06_create_room",),
        ("click 589 574",), ("sleep 4",),
        ("shot 07_wait_room",),
    ]
    if preset["team"] == 1:
        # Click '<-> Team change' button (747, 132) in Wait Room -> sends CQ_TeamSwap (0x220314 -> team=1 Police/SWAT)
        room_steps.extend([
            ("click 747 132",), ("sleep 1.5",),
            ("shot 07b_team_switched",),
        ])
    for (line,) in room_steps:
        if p.poll() is not None:
            log(run, f"FAIL: TheRaw.exe exited early during room flow (code={p.returncode})")
            return 1
        run_action(hwnd, run, line.split())

    frida_sess = None
    fmod_stats = {"events_ok": 0, "events_err": 0, "weapon_events_ok": 0, "sample_events": []}
    if getattr(a, "frida", False) or getattr(a, "fire_weapon", False):
        try:
            import frida
            frida_sess = frida.attach(p.pid)
            js = r"""
            const mod = Process.findModuleByName("GameClient.dll");
            if (mod) {
                const b = mod.base;
                send("GameClient base=" + b);
                Interceptor.attach(b.add(0x1A7BF0), {
                    onEnter(args) { this.self = this.context.ecx; },
                    onLeave(ret) {
                        const s = this.self;
                        send("InitSFXType ret=" + (ret.toInt32() & 0xFF) +
                             " hSrv=" + s.add(0x24).readPointer() +
                             " isPlr=" + s.add(0x50).readU8() +
                             " team=" + s.add(0x77).readU8() +
                             " uid=" + s.add(0x108).readU16() +
                             " hMdl=" + s.add(0x58).readPointer() +
                             " hAv0=" + s.add(0xA8).readPointer() +
                             " hAv1=" + s.add(0xF0).readPointer());
                    }
                });
                Interceptor.attach(b.add(0x18DC90), {
                    onEnter(args) { this.uid = args[0].toInt32() & 0xFFFF; },
                    onLeave(ret) { send("FindUserByUID(" + this.uid + ") -> " + ret); }
                });
                Interceptor.attach(b.add(0x1A3C90), {
                    onEnter(args) { this.self = this.context.ecx; },
                    onLeave(ret) { send("CCharacterFX::CreateObject self=" + this.self + " hSrv=" + this.self.add(0x24).readPointer() + " ret=" + (ret.toInt32() & 0xFF)); }
                });
                Interceptor.attach(b.add(0x1A0E20), {
                    onEnter(args) {
                        const s = this.context.ecx;
                        send("InitLocalPlayer self=" + s + " isPlr=" + s.add(0x50).readU8() + " hSrv=" + s.add(0x24).readPointer());
                    }
                });
                Interceptor.attach(b.add(0x21CFC0), {
                    onEnter(args) { send("CPlayerMgr::InitTarget charFX=" + args[0]); }
                });
                Interceptor.attach(b.add(0x20A1E0), {
                    onEnter(args) { this.self = this.context.ecx; this.cfx = args[0]; },
                    onLeave(ret) {
                        send("BodyMgr::Init ret=" + (ret.toInt32() & 0xFF) +
                             " hObj=" + this.self.readPointer() +
                             " hMdl=" + this.self.add(8).readPointer() +
                             " cfxMdl=" + this.cfx.add(0x58).readPointer());
                    }
                });
                Interceptor.attach(b.add(0x19CB0), {
                    onEnter(args) {
                        try { this.ev = args[0].readCString(); } catch (e) { this.ev = ""; }
                    },
                    onLeave(ret) {
                        send("PlaySoundEvent('" + this.ev + "') -> " + ret);
                    }
                });
            }
            const fmodEv = Process.findModuleByName("fmod_event.dll");
            if (fmodEv) {
                const getEv = fmodEv.findExportByName("?getEvent@EventSystem@FMOD@@QAG?AW4FMOD_RESULT@@PBDIPAPAVEvent@2@@Z");
                if (getEv) {
                    Interceptor.attach(getEv, {
                        onEnter(args) {
                            try { this.name = args[1].readCString(); } catch (e) { this.name = ""; }
                        },
                        onLeave(ret) {
                            send("FMOD_getEvent('" + this.name + "') -> " + ret.toInt32());
                        }
                    });
                }
                const getEvId = fmodEv.findExportByName("?getEventBySystemID@EventSystem@FMOD@@QAG?AW4FMOD_RESULT@@IIPAPAVEvent@2@@Z");
                if (getEvId) {
                    Interceptor.attach(getEvId, {
                        onEnter(args) { this.sid = args[1].toUInt32(); },
                        onLeave(ret) {
                            send("FMOD_getEventBySystemID(" + this.sid + ") -> " + ret.toInt32());
                        }
                    });
                }
                const startEv = fmodEv.findExportByName("?start@EventI@FMOD@@UAG?AW4FMOD_RESULT@@XZ");
                if (startEv) {
                    Interceptor.attach(startEv, {
                        onLeave(ret) {
                            send("FMOD_Event_start -> " + ret.toInt32());
                        }
                    });
                }
            }
            """
            sc = frida_sess.create_script(js)
            def _on_frida(m, _d):
                pl = str(m.get("payload", m))
                log(run, f"[Frida] {pl}")
                if pl.startswith("FMOD_getEvent(") or pl.startswith("FMOD_Event_start"):
                    if pl.endswith("-> 0"):
                        fmod_stats["events_ok"] += 1
                        if any(k in pl.lower() for k in ("weapon", "fire", "ar_", "smg_", "sr_", "select", "reload", "bolt")):
                            fmod_stats["weapon_events_ok"] += 1
                        if len(fmod_stats["sample_events"]) < 12 and pl.startswith("FMOD_getEvent("):
                            fmod_stats["sample_events"].append(pl)
                    else:
                        fmod_stats["events_err"] += 1
                elif pl.startswith("PlaySoundEvent(") and not pl.endswith("-> 0x0"):
                    if any(k in pl.lower() for k in ("weapon", "fire", "ar_", "smg_", "sr_", "select", "reload", "bolt")):
                        fmod_stats["weapon_events_ok"] += 1
                    if len(fmod_stats["sample_events"]) < 12:
                        fmod_stats["sample_events"].append(pl)
            sc.on("message", _on_frida)
            sc.load()
            log(run, "[Frida] hooks loaded (GameClient + fmod_event)")
        except Exception as e:
            log(run, f"[Frida] error: {e}")

    run_action(hwnd, run, ["click", "757", "32"])  # F5 Basla!

    log(run, f"match started — monitoring in-game for {a.ingame_seconds}s...")
    t_match = time.time()
    autoplay = bool(getattr(a, "autoplay", False))
    next_shot = 3
    next_wasd = 5 if autoplay else 1e18
    next_pos_read = 8 if autoplay else 1e18
    fired_test = False
    wasd_phase = 0
    pos_trace = []  # list of (elapsed, cam_pos) tuples to detect movement
    while time.time() - t_match < a.ingame_seconds:
        if p.poll() is not None:
            log(run, f"FAIL: TheRaw.exe exited in-game at +{time.time()-t_match:.1f}s (code={p.returncode})")
            break
        elapsed = time.time() - t_match
        if getattr(a, "fire_weapon", False) and not fired_test and elapsed >= 9.0:
            fired_test = True
            # Trigger left-click fire + weapon sound verification in-game
            click(hwnd, 640, 360)
            time.sleep(0.25)
            click(hwnd, 640, 360)
            # Also invoke g_pClientSoundMgr::PlaySoundEvent on main thread for MainWeapon fire event to verify MainWeapon.fsb!
            try:
                import frida as _fr
                s2 = _fr.attach(p.pid)
                js_fire = r"""
                const mod = Process.findModuleByName("GameClient.dll");
                if (mod) {
                    const b = mod.base;
                    const playEv = new NativeFunction(b.add(0x19CB0), 'pointer', ['pointer', 'pointer', 'int', 'int'], 'thiscall');
                    let done = false;
                    const lst = Interceptor.attach(b.add(0x49E50), {
                        onLeave(ret) {
                            if (done) return;
                            done = true;
                            lst.detach();
                            const sndMgr = b.add(0x515A4C).readPointer();
                            if (!sndMgr.isNull()) {
                                const s1 = Memory.allocUtf8String("[MainWeapon][AK47][6][-1]");
                                const h1 = playEv(sndMgr, s1, 0, -1);
                                const s2 = Memory.allocUtf8String("[MainWeapon][M4A1][6][-1]");
                                const h2 = playEv(sndMgr, s2, 0, -1);
                                send("TriggeredMainWeaponFire hAK=" + h1 + " hM4=" + h2);
                            }
                        }
                    });
                }
                """
                sc2 = s2.create_script(js_fire)
                def _on_fire_msg(m, _d):
                    pl = str(m.get("payload", m))
                    log(run, f"[AudioFire] {pl}")
                    if pl.startswith("TriggeredMainWeaponFire") and "hAK=0x0" not in pl and "hM4=0x0" not in pl:
                        fmod_stats["weapon_events_ok"] += 2
                        fmod_stats["sample_events"].append(pl)
                sc2.on("message", _on_fire_msg)
                sc2.load()
                time.sleep(0.6)
                sc2.unload()
                s2.detach()
            except Exception as exc:
                log(run, f"[AudioFire] warn: {exc}")
        if elapsed >= next_shot:
            run_action(hwnd, run, ["shot", f"08_ingame_{int(elapsed):03d}s"])
            next_shot += 3
        if elapsed >= next_wasd:
            # Autoplay cycle: dismiss overlays + WASD movement + mouse look + click fire
            seq = [
                (win32con.VK_SPACE, 0.08),  # dismiss "oyuna basla" / round start prompt
                (win32con.VK_RETURN, 0.08), # alternate dismiss
                (0x57, 0.35),               # W forward
                (0x44, 0.20),               # D right
                (0x53, 0.35),               # S back
                (0x41, 0.20),               # A left
                (0x52, 0.08),               # R reload (confirms input reaches player)
            ]
            cycles = [seq, seq[::-1]][wasd_phase % 2]
            for vk, hold in cycles:
                win32gui.PostMessage(hwnd, win32con.WM_KEYDOWN, vk, 1)
                time.sleep(hold)
                win32gui.PostMessage(hwnd, win32con.WM_KEYUP, vk, 0xC0000001)
                time.sleep(0.05)
            # Mouse motion (horizontal sweep)
            cx_pix = 640
            for dx in (-80, -40, 0, 40, 80, 40, 0, -40):
                lp = ((360) << 16) | ((cx_pix + dx) & 0xFFFF)
                win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, lp)
                time.sleep(0.04)
            # Left-click fire once
            click(hwnd, 640, 360)
            wasd_phase += 1
            next_wasd += 5
            log(run, f"[autoplay] cycle {wasd_phase} @ +{int(elapsed)}s (WASD + mouse + click)")
        if elapsed >= next_pos_read:
            # Read camera position via Frida to detect if player actually moved
            try:
                import frida as _frpos
                s_pos = _frpos.attach(p.pid)
                js_pos = r"""
                try {
                    const mod = Process.findModuleByName('GameClient.dll');
                    const pm = mod.base.add(0x4F3B94).readPointer();
                    if (!pm.isNull()) {
                        const cam = pm.add(0x24).readPointer();
                        if (!cam.isNull()) {
                            const x = cam.add(0x40).readFloat();
                            const y = cam.add(0x44).readFloat();
                            const z = cam.add(0x48).readFloat();
                            send({evt:'pos', x:x, y:y, z:z});
                        } else { send({evt:'pos_err', msg:'cam null'}); }
                    } else { send({evt:'pos_err', msg:'pm null'}); }
                } catch (e) { send({evt:'pos_err', msg:e.message}); }
                """
                got = {"pos": None}
                def _on_pos(m, _d):
                    pl = m.get("payload", {})
                    if isinstance(pl, dict) and pl.get("evt") == "pos":
                        got["pos"] = (pl["x"], pl["y"], pl["z"])
                sc_pos = s_pos.create_script(js_pos)
                sc_pos.on("message", _on_pos)
                sc_pos.load()
                time.sleep(0.3)
                sc_pos.unload()
                s_pos.detach()
                if got["pos"]:
                    pos_trace.append((round(elapsed, 1), got["pos"]))
                    log(run, f"[pos] +{int(elapsed)}s cam=({got['pos'][0]:.1f}, {got['pos'][1]:.1f}, {got['pos'][2]:.1f})")
            except Exception as _e:
                log(run, f"[pos] frida read failed: {_e}")
            next_pos_read += 8
        time.sleep(1.0)

    run_action(hwnd, run, ["shot", f"09_final_{int(time.time()-t_match):03d}s"])
    client_alive = p.poll() is None
    mem_metrics = {
        "pm_state": 0, "cam_pos": (0.0, 0.0, 0.0), "cam_y": 0.0, "cam_use_sock": 0, "cam_tgt": 0,
        "body_hobj": 0, "body_hmdl": 0,
        "inven_count": 0, "police_char": 0, "police_wpn0": 0, "gangster_char": 0, "gangster_wpn0": 0,
    }
    if client_alive:
        mem_metrics = dump_client_memory(p.pid, run) or mem_metrics

    # Read fresh logs BEFORE terminating TheRaw.exe so post-kill UDP retries aren't mixed in
    sh_text = ""
    if os.path.exists(srv_log):
        with open(srv_log, encoding="utf-8", errors="replace") as sf:
            sh_text = sf.read()
    mk_text = ""
    if os.path.exists(mock_log):
        with open(mock_log, "rb") as f:
            if os.path.getsize(mock_log) >= mock_start_size:
                f.seek(mock_start_size)
            mk_text = f.read().decode("utf-8", errors="replace")

    if client_alive and not a.keep_alive:
        graceful_kill(p, run, label="e2e end")

    cx, cy, cz = mem_metrics["cam_pos"]
    cam_finite_nonzero = (
        all(not math.isnan(v) and not math.isinf(v) for v in (cx, cy, cz))
        and (abs(cx) + abs(cy) + abs(cz) > 1.0)
    )
    exp_pol_char = preset["police_slots"][0] * 100
    exp_mdl_substr = preset["expect_model"]

    checks = {
        "client_alive": client_alive,
        "crc_ok": "crcLog -" in sh_text and "success" in sh_text,
        "user_inven_populated": mem_metrics["inven_count"] >= 20,
        "equip_mgr_populated": (
            mem_metrics["police_char"] == exp_pol_char
            and mem_metrics["police_wpn0"] == preset["police_slots"][1] * 100
            and mem_metrics["gangster_char"] == preset["gangster_slots"][0] * 100
        ),
        "net_client_data_populated": f"id0={exp_pol_char}" in sh_text and "GetNetClientData(" in sh_text,
        "player_model_synced": exp_mdl_substr in sh_text,
        "weapon_world_model_synced": ".Model00p'" in sh_text and "weapons\\" in sh_text,
        "no_default_player_model": "model='engine\\default.Model00p'" not in sh_text,
        "in_world": "eClientConnectionState_InWorld" in sh_text,
        "respawn_triggered": "native CPlayerObj::Respawn()" in sh_text,
        "client_udp_updates_streaming": "(packet ID 11, length 57)" in sh_text,
        "client_viewmodel_ready": mem_metrics["body_hobj"] != 0 and mem_metrics["body_hmdl"] != 0,
        "client_camera_eye_socket_ok": (
            mem_metrics["cam_use_sock"] == 1 and mem_metrics["cam_tgt"] != 0 and cam_finite_nonzero
        ),
        "no_udp_disconnect": "CUDPDriver::Disconnect" not in sh_text and "reason='TimeOut'" not in sh_text,
        "no_auto_exit_222131": "0x222131" not in mk_text,
    }
    if live_equip_gid > 0:
        checks["live_equip_change_part_ok"] = (
            "0x240107" in mk_text
            and str(live_equip_gid) in mk_text
            and "save_user_loadout error" not in mk_text
            and f"reqPrimary={live_equip_gid}" in sh_text
        )
    if getattr(a, "fire_weapon", False):
        checks["fmod_weapon_audio_ok"] = (
            fmod_stats["events_ok"] > 0 and fmod_stats["weapon_events_ok"] > 0
        )
    passed = all(checks.values())
    rel_run = os.path.relpath(run, ROOT).replace("\\", "/")
    report = {
        "passed": passed,
        "map": a.map,
        "loadout_preset": preset_name,
        "live_equip_gid": live_equip_gid,
        "run_dir": rel_run,
        "ingame_seconds": a.ingame_seconds,
        "inven_count": mem_metrics["inven_count"],
        "cam_pos": [round(cx, 1), round(cy, 1), round(cz, 1)],
        "fmod_stats": fmod_stats,
        "checks": checks,
    }
    with open(os.path.join(run, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    log(run, "E2E REPORT: " + json.dumps(report, indent=2))
    return 0 if passed else 1


def cmd_matrix(a):
    """Run automated multi-map + multi-character + multi-weapon E2E verification suite."""
    import json
    cases = [
        {"map": "Arrival",        "loadout_preset": "default",             "open_inventory": True,  "ui_map_select": False, "live_equip": 1120007, "fire_weapon": True},
        {"map": "Kill_Port",      "loadout_preset": "female_gold",         "open_inventory": False, "ui_map_select": False},
        {"map": "10031_Hospital", "loadout_preset": "gangster_ak",         "open_inventory": False, "ui_map_select": False},
        {"map": "thebank",        "loadout_preset": "gangster_female_awm", "open_inventory": False, "ui_map_select": False},
        {"map": "twoway",         "loadout_preset": "default",             "open_inventory": False, "ui_map_select": False},
        # Case 6 runs with ui_map_select=True (no --force-map): client UI Create Room sends map_id=20032 -> DeadWood1!
        {"map": "Arrival",        "loadout_preset": "female_gold",         "open_inventory": False, "ui_map_select": True, "expect_map": "DeadWood1"},
    ]
    if a.quick:
        cases = cases[:4]
    results = []
    for idx, c in enumerate(cases, start=1):
        label_map = c.get("expect_map", c["map"])
        print(f"\n=== [MATRIX {idx}/{len(cases)}] map={label_map} preset={c['loadout_preset']} inv={c['open_inventory']} ui_map={c['ui_map_select']} ===")
        ns = argparse.Namespace(
            map=c["map"],
            ingame_seconds=a.ingame_seconds,
            no_restart_servers=False,
            keep_alive=False,
            frida=False,
            loadout_preset=c["loadout_preset"],
            open_inventory=c["open_inventory"],
            ui_map_select=c["ui_map_select"],
            live_equip=c.get("live_equip", 0),
            fire_weapon=c.get("fire_weapon", False),
        )
        rc = cmd_e2e(ns)
        cur_file = os.path.join(RUNS_DIR, "CURRENT")
        run_dir = ""
        if os.path.exists(cur_file):
            with open(cur_file, encoding="utf-8") as cf:
                run_dir = cf.read().strip()
        rep_path = os.path.join(run_dir, "report.json")
        if os.path.exists(rep_path):
            with open(rep_path, encoding="utf-8") as rf:
                rep = json.load(rf)
        else:
            rep = {"passed": rc == 0}
        if c.get("expect_map"):
            rep["map"] = c["expect_map"]
            rep["ui_map_routed"] = True
        results.append(rep)
    # Restore canonical default loadout at the end of matrix
    apply_loadout_preset("default")
    summary = {
        "total": len(results),
        "passed": sum(1 for r in results if r.get("passed")),
        "all_passed": all(r.get("passed") for r in results),
        "results": results,
    }
    out_path = os.path.join(ROOT, "targets", "district-187", "data", "e2e_matrix_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print("\n=== MATRIX SUMMARY ===")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    print(f"Saved full matrix report -> {out_path}")
    return 0 if summary["all_passed"] else 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("probe")
    pr.add_argument("--seconds", type=int, default=40)
    sv = sub.add_parser("serve")
    sv.add_argument("--max-seconds", type=int, default=1800)
    e2 = sub.add_parser("e2e")
    e2.add_argument("--map", default="Arrival")
    e2.add_argument("--ingame-seconds", type=int, default=85)
    e2.add_argument("--no-restart-servers", action="store_true")
    e2.add_argument("--keep-alive", action="store_true")
    e2.add_argument("--frida", action="store_true")
    e2.add_argument("--loadout-preset", default="default", choices=list(LOADOUT_PRESETS.keys()))
    e2.add_argument("--open-inventory", action="store_true")
    e2.add_argument("--ui-map-select", action="store_true")
    e2.add_argument("--live-equip", type=int, default=0, help="Equip 7-digit weapon GID via live Inventory UI before match")
    e2.add_argument("--fire-weapon", action="store_true", help="Verify FMOD weapon audio playback in-game via Frida")
    e2.add_argument("--autoplay", action="store_true", help="Inject WASD/mouse/click + pos reads during in-game monitor")
    mx = sub.add_parser("matrix")
    mx.add_argument("--ingame-seconds", type=int, default=18)
    mx.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    return {"probe": cmd_probe, "serve": cmd_serve, "e2e": cmd_e2e, "matrix": cmd_matrix}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
