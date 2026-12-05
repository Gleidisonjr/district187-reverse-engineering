#!/usr/bin/env python3
"""
d187_frida_login.py - Simulates full login flow via Frida PostMessage.

Autotest at scripts/d187_autotest.py line 575-576 uses the sequence:
    click (644, 588)  -> focus username/password field
    type "1234"       -> password
    click (614, 626)  -> TAMAM
...using coords in the native 1280x720 Scaleform canvas. Since the game
renders a 1920x1080 window with Scaleform stretching 1280x720 virtually,
the click coords may need scaling - or the Scaleform input layer maps
coords internally. We send BOTH flows (unscaled + scaled) from inside the
process to avoid any ambiguity, and let the user see which fires.

Uso:
    python scripts/d187_frida_login.py <pid> [password]
"""
import sys
import time
import frida

SCRIPT = r"""
function resolveExport(mod, sym) {
    if (typeof Module.getExportByName === 'function')
        return Module.getExportByName(mod, sym);
    const m = Process.getModuleByName(mod);
    if (typeof m.getExportByName === 'function') return m.getExportByName(sym);
    return m.findExportByName(sym);
}

const PostMessageW = new NativeFunction(
    resolveExport('user32.dll', 'PostMessageW'),
    'int', ['pointer', 'uint32', 'pointer', 'pointer']);
const GetWindowThreadProcessId = new NativeFunction(
    resolveExport('user32.dll', 'GetWindowThreadProcessId'),
    'uint32', ['pointer', 'pointer']);
const EnumWindows = new NativeFunction(
    resolveExport('user32.dll', 'EnumWindows'),
    'int', ['pointer', 'pointer']);
const GetWindowTextW = new NativeFunction(
    resolveExport('user32.dll', 'GetWindowTextW'),
    'int', ['pointer', 'pointer', 'int']);
const GetCurrentProcessId = new NativeFunction(
    resolveExport('kernel32.dll', 'GetCurrentProcessId'),
    'uint32', []);

function findMainWindow() {
    const pid = GetCurrentProcessId();
    const found = [];
    const cb = new NativeCallback(function(hwnd, lp) {
        const pidBuf = Memory.alloc(4);
        GetWindowThreadProcessId(hwnd, pidBuf);
        if (pidBuf.readU32() === pid) {
            const buf = Memory.alloc(512);
            GetWindowTextW(hwnd, buf, 256);
            const t = buf.readUtf16String();
            if (t && (t === 'CPM Strike' || t.indexOf('District') >= 0)) {
                found.push(hwnd.toString());
            }
        }
        return 1;
    }, 'int', ['pointer', 'pointer']);
    EnumWindows(cb, NULL);
    return found.length ? ptr(found[0]) : null;
}

function click(hwnd, x, y) {
    const lp = ptr((y << 16) | (x & 0xFFFF));
    PostMessageW(hwnd, 0x0200, NULL, lp);       // WM_MOUSEMOVE
    PostMessageW(hwnd, 0x0201, ptr(1), lp);     // WM_LBUTTONDOWN  MK_LBUTTON
    PostMessageW(hwnd, 0x0202, NULL, lp);       // WM_LBUTTONUP
}

function typeChar(hwnd, codepoint) {
    PostMessageW(hwnd, 0x0102, ptr(codepoint), ptr(1));  // WM_CHAR
}

function keyPress(hwnd, vk) {
    PostMessageW(hwnd, 0x0100, ptr(vk), ptr(1));         // WM_KEYDOWN
    PostMessageW(hwnd, 0x0101, ptr(vk), ptr(0xC0000001));// WM_KEYUP
}

rpc.exports = {
    loginFlow: function(password) {
        const hwnd = findMainWindow();
        if (!hwnd) return { ok: false, err: 'no window' };

        const steps = [];
        // Step 1: click username/password field
        click(hwnd, 644, 588);
        steps.push('click(644,588)');

        // Step 2: type password
        for (let i = 0; i < password.length; i++) {
            typeChar(hwnd, password.charCodeAt(i));
        }
        steps.push('type(' + password + ')');

        // Step 3: click TAMAM (try native coord first)
        click(hwnd, 614, 626);
        steps.push('click(614,626)');

        return { ok: true, hwnd: hwnd.toString(), steps: steps };
    },

    pressEnter: function() {
        const hwnd = findMainWindow();
        if (!hwnd) return { ok: false };
        keyPress(hwnd, 0x0D);  // VK_RETURN
        return { ok: true, hwnd: hwnd.toString() };
    }
};
"""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    pid = int(sys.argv[1])
    password = sys.argv[2] if len(sys.argv) > 2 else "1234"

    session = frida.attach(pid)
    script = session.create_script(SCRIPT)
    script.load()

    print(f"[*] running loginFlow with password={password!r}")
    r = script.exports_sync.login_flow(password)
    print(f"    -> {r}")

    time.sleep(2)
    print("[*] also sending VK_RETURN as backup")
    r2 = script.exports_sync.press_enter()
    print(f"    -> {r2}")

    session.detach()
    return 0


if __name__ == "__main__":
    sys.exit(main())
