#!/usr/bin/env python3
"""
d187_frida_sendinput.py - Login automation combinando Frida (foreground
force in-process) + SendInput (hardware-level input).

Insight apos d187_frida_autoplay.py: o truque AttachThreadInput +
SetForegroundWindow executado DE DENTRO do processo do jogo FUNCIONA -
is_foreground confirma True. Mas o Scaleform usa DirectInput/raw input,
nao Window Messages. Entao PostMessage/SendMessage WM_LBUTTONDOWN sao
ignorados.

Fluxo final:
  1. Frida (in-process): SetForegroundWindow + SetFocus + SwitchToThisWindow
  2. Python nativo (ctypes): SendInput MOUSEEVENTF_LEFTDOWN/UP em coords
     absolutas (0..65535). Hardware events entram no raw input queue
     que o DirectInput/Scaleform le.

Uso:
    python scripts/d187_frida_sendinput.py <pid> [password]
"""
import ctypes
import ctypes.wintypes as wt
import subprocess
import sys
import time

import frida


FRIDA_SCRIPT = r"""
function resolveExport(mod, sym) {
    if (typeof Module.getExportByName === 'function')
        return Module.getExportByName(mod, sym);
    const m = Process.getModuleByName(mod);
    if (typeof m.getExportByName === 'function') return m.getExportByName(sym);
    return m.findExportByName(sym);
}
const SetForegroundWindow = new NativeFunction(
    resolveExport('user32.dll', 'SetForegroundWindow'), 'int', ['pointer']);
const SetFocus = new NativeFunction(
    resolveExport('user32.dll', 'SetFocus'), 'pointer', ['pointer']);
const BringWindowToTop = new NativeFunction(
    resolveExport('user32.dll', 'BringWindowToTop'), 'int', ['pointer']);
const ShowWindow = new NativeFunction(
    resolveExport('user32.dll', 'ShowWindow'), 'int', ['pointer', 'int']);
const SwitchToThisWindow = new NativeFunction(
    resolveExport('user32.dll', 'SwitchToThisWindow'), 'void', ['pointer', 'int']);
const AttachThreadInput = new NativeFunction(
    resolveExport('user32.dll', 'AttachThreadInput'), 'int', ['uint32','uint32','int']);
const GetWindowThreadProcessId = new NativeFunction(
    resolveExport('user32.dll', 'GetWindowThreadProcessId'), 'uint32', ['pointer','pointer']);
const GetCurrentThreadId = new NativeFunction(
    resolveExport('kernel32.dll', 'GetCurrentThreadId'), 'uint32', []);
const GetCurrentProcessId = new NativeFunction(
    resolveExport('kernel32.dll', 'GetCurrentProcessId'), 'uint32', []);
const EnumWindows = new NativeFunction(
    resolveExport('user32.dll', 'EnumWindows'), 'int', ['pointer','pointer']);
const GetWindowTextW = new NativeFunction(
    resolveExport('user32.dll', 'GetWindowTextW'), 'int', ['pointer','pointer','int']);
const IsWindowVisible = new NativeFunction(
    resolveExport('user32.dll', 'IsWindowVisible'), 'int', ['pointer']);
const GetForegroundWindow = new NativeFunction(
    resolveExport('user32.dll', 'GetForegroundWindow'), 'pointer', []);
const AllowSetForegroundWindow = new NativeFunction(
    resolveExport('user32.dll', 'AllowSetForegroundWindow'), 'int', ['uint32']);
const ClientToScreen = new NativeFunction(
    resolveExport('user32.dll', 'ClientToScreen'), 'int', ['pointer','pointer']);
const GetClientRect = new NativeFunction(
    resolveExport('user32.dll', 'GetClientRect'), 'int', ['pointer','pointer']);

function findWindow() {
    const pid = GetCurrentProcessId();
    const found = [];
    const cb = new NativeCallback(function(hwnd, lp) {
        const pidBuf = Memory.alloc(4);
        GetWindowThreadProcessId(hwnd, pidBuf);
        if (pidBuf.readU32() === pid && IsWindowVisible(hwnd)) {
            const buf = Memory.alloc(512);
            GetWindowTextW(hwnd, buf, 256);
            const t = buf.readUtf16String();
            if (t === 'CPM Strike' || (t && t.indexOf('District') >= 0))
                found.push(hwnd.toString());
        }
        return 1;
    }, 'int', ['pointer','pointer']);
    EnumWindows(cb, NULL);
    return found.length ? ptr(found[0]) : null;
}

rpc.exports = {
    forceForeground: function() {
        const hwnd = findWindow();
        if (!hwnd) return { ok: false };
        AllowSetForegroundWindow(0xFFFFFFFF);
        ShowWindow(hwnd, 9);
        const fg = GetForegroundWindow();
        const curTid = GetCurrentThreadId();
        const tidBuf = Memory.alloc(4);
        const fgTid = GetWindowThreadProcessId(fg, tidBuf);
        AttachThreadInput(curTid, fgTid, 1);
        BringWindowToTop(hwnd);
        SetForegroundWindow(hwnd);
        SwitchToThisWindow(hwnd, 1);
        SetFocus(hwnd);
        AttachThreadInput(curTid, fgTid, 0);
        const fgAfter = GetForegroundWindow();
        return {
            ok: true,
            hwnd: hwnd.toString(),
            fg_after: fgAfter.toString(),
            is_fg: fgAfter.equals(hwnd)
        };
    },

    clientToScreen: function(xClient, yClient) {
        const hwnd = findWindow();
        if (!hwnd) return null;
        const pt = Memory.alloc(8);
        pt.writeS32(xClient);
        pt.add(4).writeS32(yClient);
        ClientToScreen(hwnd, pt);
        const rc = Memory.alloc(16);
        GetClientRect(hwnd, rc);
        return {
            x: pt.readS32(), y: pt.add(4).readS32(),
            client_w: rc.add(8).readS32(), client_h: rc.add(12).readS32()
        };
    }
};
"""


# SendInput structures
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

u32 = ctypes.windll.user32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG),
                ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", INPUT_UNION)]


def send_abs_click(screen_x: int, screen_y: int) -> None:
    sx = u32.GetSystemMetrics(0)
    sy = u32.GetSystemMetrics(1)
    abs_x = int(screen_x * 65535 / max(sx - 1, 1))
    abs_y = int(screen_y * 65535 / max(sy - 1, 1))
    events = [
        MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE,
        MOUSEEVENTF_LEFTDOWN | MOUSEEVENTF_ABSOLUTE,
        MOUSEEVENTF_LEFTUP | MOUSEEVENTF_ABSOLUTE,
    ]
    for flags in events:
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.mi = MOUSEINPUT(abs_x, abs_y, 0, flags, 0, None)
        u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        time.sleep(0.05)


def send_unicode_char(ch: str) -> None:
    code = ord(ch)
    down = INPUT()
    down.type = INPUT_KEYBOARD
    down.ki = KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, None)
    up = INPUT()
    up.type = INPUT_KEYBOARD
    up.ki = KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, None)
    u32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
    time.sleep(0.03)
    u32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))
    time.sleep(0.03)


def send_vk(vk: int) -> None:
    down = INPUT()
    down.type = INPUT_KEYBOARD
    down.ki = KEYBDINPUT(vk, 0, 0, 0, None)
    up = INPUT()
    up.type = INPUT_KEYBOARD
    up.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP, 0, None)
    u32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
    time.sleep(0.05)
    u32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))
    time.sleep(0.05)


def hermit_established() -> bool:
    try:
        r = subprocess.check_output(
            ["netstat", "-ano", "-p", "TCP"],
            text=True, encoding="latin-1", timeout=5)
        for line in r.splitlines():
            if ":12000" in line and "ESTABLISHED" in line:
                return True
    except Exception:
        pass
    return False


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    pid = int(sys.argv[1])
    password = sys.argv[2] if len(sys.argv) > 2 else "1234"

    session = frida.attach(pid)
    script = session.create_script(FRIDA_SCRIPT)
    script.load()

    coord_candidates = [
        (644, 588, 614, 626, "autotest_raw"),
        (970, 889, 921, 947, "scaled_1920x1080"),
        (970, 889, 919, 943, "scan_centroid"),
    ]

    for (fx_c, fy_c, tx_c, ty_c, label) in coord_candidates:
        print(f"[*] attempt {label}: field=({fx_c},{fy_c}) tamam=({tx_c},{ty_c})")

        # 1. Force foreground via Frida in-process
        fg = script.exports_sync.force_foreground()
        print(f"    foreground: hwnd={fg.get('hwnd')} fg_after={fg.get('fg_after')} is_fg={fg.get('is_fg')}")
        if not fg.get("is_fg"):
            print("    [!] could not force foreground; skipping SendInput")
            continue

        time.sleep(0.3)

        # 2. Resolve client->screen coords via Frida (process has the HWND)
        field = script.exports_sync.client_to_screen(fx_c, fy_c)
        tamam = script.exports_sync.client_to_screen(tx_c, ty_c)
        print(f"    screen coords: field={field} tamam={tamam}")

        # 3. SendInput: click field
        send_abs_click(field["x"], field["y"])
        time.sleep(0.3)

        # 4. SendInput: type password (unicode)
        for ch in password:
            send_unicode_char(ch)
        time.sleep(0.3)

        # 5. SendInput: click TAMAM
        send_abs_click(tamam["x"], tamam["y"])
        time.sleep(0.3)

        # 6. Send Enter (VK_RETURN = 0x0D) as backup
        send_vk(0x0D)
        time.sleep(0.2)

        # 7. Poll Hermit for ~6s
        for _ in range(12):
            time.sleep(0.5)
            if hermit_established():
                print(f"[+] SUCCESS - Hermit has ESTABLISHED TCP ({label})")
                session.detach()
                return 0
        print(f"    [-] no TCP after {label}")

    print("[!] All attempts failed. Scaleform input still unreceived.")
    session.detach()
    return 2


if __name__ == "__main__":
    sys.exit(main())
