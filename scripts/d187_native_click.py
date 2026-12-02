#!/usr/bin/env python3
"""
Native SendInput mouse/keyboard driver for TheRaw.exe.

PostMessage with WM_* is ignored by DirectInput-driven games (LithTech uses
raw input). This script uses the Windows SendInput API, which synthesizes
hardware-level events the game actually sees. Requires the target window
to be foreground — we force that with SetForegroundWindow before input.

Usage:
    python scripts/d187_native_click.py click 640 310    # click at (x,y) in client coords
    python scripts/d187_native_click.py key w 500        # hold 'W' for 500ms
    python scripts/d187_native_click.py autoplay 30      # 30s of click + WASD loops
"""
import ctypes
import ctypes.wintypes as wt
import sys
import time

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

VK_MAP = {
    "w": 0x57, "a": 0x41, "s": 0x53, "d": 0x44,
    "r": 0x52, "e": 0x45, "f": 0x46, "g": 0x47,
    "space": 0x20, "enter": 0x0D, "esc": 0x1B,
    "tab": 0x09, "f5": 0x74,
}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG),
                ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", INPUT_UNION)]


u32 = ctypes.windll.user32
SendInput = u32.SendInput
SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
SendInput.restype = wt.UINT


def find_theraw():
    hwnds = []
    def cb(hwnd, _):
        buf = ctypes.create_unicode_buffer(256)
        u32.GetWindowTextW(hwnd, buf, 256)
        if "District 187" in buf.value or "TheRaw" in buf.value:
            hwnds.append((hwnd, buf.value))
        return True
    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    u32.EnumWindows(WNDENUMPROC(cb), 0)
    return hwnds


def focus_window(hwnd):
    u32.ShowWindow(hwnd, 9)  # SW_RESTORE
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.15)


def send_click(hwnd, x_client, y_client):
    """Click at client coordinates (x,y) using absolute mouse_event."""
    focus_window(hwnd)
    # Convert client → screen
    pt = wt.POINT(x_client, y_client)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    # Convert screen → absolute (0..65535)
    sx = u32.GetSystemMetrics(0)
    sy = u32.GetSystemMetrics(1)
    abs_x = int(pt.x * 65535 / max(sx - 1, 1))
    abs_y = int(pt.y * 65535 / max(sy - 1, 1))
    for flags in (MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE,
                  MOUSEEVENTF_LEFTDOWN | MOUSEEVENTF_ABSOLUTE,
                  MOUSEEVENTF_LEFTUP | MOUSEEVENTF_ABSOLUTE):
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.mi = MOUSEINPUT(abs_x, abs_y, 0, flags, 0, None)
        SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        time.sleep(0.04)
    print(f"[click] screen=({pt.x},{pt.y}) abs=({abs_x},{abs_y})")


def send_key(hwnd, vk, hold_ms=100):
    focus_window(hwnd)
    down = INPUT(); down.type = INPUT_KEYBOARD
    down.ki = KEYBDINPUT(vk, 0, 0, 0, None)
    SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
    time.sleep(hold_ms / 1000.0)
    up = INPUT(); up.type = INPUT_KEYBOARD
    up.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP, 0, None)
    SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))
    print(f"[key] vk=0x{vk:02X} hold={hold_ms}ms")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    wins = find_theraw()
    if not wins:
        print("[ERR] TheRaw.exe window not found")
        sys.exit(1)
    hwnd, title = wins[0]
    print(f"[+] Window: hwnd=0x{hwnd:X} title='{title}'")
    cmd = sys.argv[1]
    if cmd == "click":
        send_click(hwnd, int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "key":
        vk = VK_MAP.get(sys.argv[2].lower(), 0)
        if not vk:
            print(f"[ERR] unknown key {sys.argv[2]}")
            sys.exit(1)
        hold = int(sys.argv[3]) if len(sys.argv) > 3 else 100
        send_key(hwnd, vk, hold)
    elif cmd == "autoplay":
        seconds = int(sys.argv[2]) if len(sys.argv) > 2 else 30
        t0 = time.time()
        cycle = 0
        while time.time() - t0 < seconds:
            cycle += 1
            # 1. Click center + likely OYUNA BASLA button location
            for (cx, cy) in [(640, 310), (640, 400), (640, 360)]:
                send_click(hwnd, cx, cy)
                time.sleep(0.15)
            # 2. SPACE/ENTER to dismiss menus
            for vk in (0x20, 0x0D, 0x1B):
                send_key(hwnd, vk, 80)
                time.sleep(0.1)
            # 3. WASD cycle
            for vk in (0x57, 0x44, 0x53, 0x41):
                send_key(hwnd, vk, 300)
                time.sleep(0.05)
            print(f"[autoplay] cycle {cycle} @ +{int(time.time()-t0)}s")
            time.sleep(1.0)
    else:
        print(f"[ERR] unknown command {cmd}")


if __name__ == "__main__":
    main()
