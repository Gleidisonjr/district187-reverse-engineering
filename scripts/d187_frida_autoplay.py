#!/usr/bin/env python3
"""
d187_frida_autoplay.py — Automação total do login bypassando desktop
isolation. Diferencas vs d187_frida_login.py:

1. Chama SetForegroundWindow + SetFocus + BringWindowToTop de DENTRO do
   processo do jogo. A API Win32 so bloqueia foreground changes entre
   processos (ASFW_ANY); o proprio processo chamando SetForegroundWindow
   pra uma janela sua nao e' bloqueado.
2. Usa AttachThreadInput entre a thread atual e a thread da janela para
   garantir que o Scaleform aceite input.
3. Prefere SendMessage (sincrono) sobre PostMessage para WM_LBUTTONDOWN,
   forcando a janela a processar o evento.
4. Monitora conexao TCP para o Hermit (12000) em loop: se cliques
   dispararem o login flow real, aparecera uma conexao ESTABLISHED.

Uso:
    python scripts/d187_frida_autoplay.py <pid> [password]

Output:
    stdout: progresso + resultado final (True se Hermit recebeu conexao)
"""
import json
import socket
import subprocess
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
const SendMessageW = new NativeFunction(
    resolveExport('user32.dll', 'SendMessageW'),
    'pointer', ['pointer', 'uint32', 'pointer', 'pointer']);
const SetForegroundWindow = new NativeFunction(
    resolveExport('user32.dll', 'SetForegroundWindow'),
    'int', ['pointer']);
const SetFocus = new NativeFunction(
    resolveExport('user32.dll', 'SetFocus'),
    'pointer', ['pointer']);
const BringWindowToTop = new NativeFunction(
    resolveExport('user32.dll', 'BringWindowToTop'),
    'int', ['pointer']);
const ShowWindow = new NativeFunction(
    resolveExport('user32.dll', 'ShowWindow'),
    'int', ['pointer', 'int']);
const SwitchToThisWindow = new NativeFunction(
    resolveExport('user32.dll', 'SwitchToThisWindow'),
    'void', ['pointer', 'int']);
const AttachThreadInput = new NativeFunction(
    resolveExport('user32.dll', 'AttachThreadInput'),
    'int', ['uint32', 'uint32', 'int']);
const GetWindowThreadProcessId = new NativeFunction(
    resolveExport('user32.dll', 'GetWindowThreadProcessId'),
    'uint32', ['pointer', 'pointer']);
const GetCurrentThreadId = new NativeFunction(
    resolveExport('kernel32.dll', 'GetCurrentThreadId'),
    'uint32', []);
const GetCurrentProcessId = new NativeFunction(
    resolveExport('kernel32.dll', 'GetCurrentProcessId'),
    'uint32', []);
const EnumWindows = new NativeFunction(
    resolveExport('user32.dll', 'EnumWindows'),
    'int', ['pointer', 'pointer']);
const GetWindowTextW = new NativeFunction(
    resolveExport('user32.dll', 'GetWindowTextW'),
    'int', ['pointer', 'pointer', 'int']);
const IsWindowVisible = new NativeFunction(
    resolveExport('user32.dll', 'IsWindowVisible'),
    'int', ['pointer']);
const GetForegroundWindow = new NativeFunction(
    resolveExport('user32.dll', 'GetForegroundWindow'),
    'pointer', []);
const AllowSetForegroundWindow = new NativeFunction(
    resolveExport('user32.dll', 'AllowSetForegroundWindow'),
    'int', ['uint32']);
const Sleep = new NativeFunction(
    resolveExport('kernel32.dll', 'Sleep'),
    'void', ['uint32']);

function findMainWindow() {
    const pid = GetCurrentProcessId();
    const found = [];
    const cb = new NativeCallback(function(hwnd, lp) {
        const pidBuf = Memory.alloc(4);
        GetWindowThreadProcessId(hwnd, pidBuf);
        if (pidBuf.readU32() === pid && IsWindowVisible(hwnd)) {
            const buf = Memory.alloc(512);
            GetWindowTextW(hwnd, buf, 256);
            const t = buf.readUtf16String();
            if (t === 'CPM Strike' || (t && t.indexOf('District') >= 0)) {
                found.push(hwnd.toString());
            }
        }
        return 1;
    }, 'int', ['pointer', 'pointer']);
    EnumWindows(cb, NULL);
    return found.length ? ptr(found[0]) : null;
}

function focusFully(hwnd) {
    // Full-force foreground sequence from inside the process.
    // ASFW_ANY = (DWORD)-1 = allow any
    AllowSetForegroundWindow(0xFFFFFFFF);
    ShowWindow(hwnd, 9);  // SW_RESTORE
    const fgHwnd = GetForegroundWindow();
    const curTid = GetCurrentThreadId();
    const tidBuf = Memory.alloc(4);
    const fgTid = GetWindowThreadProcessId(fgHwnd, tidBuf);
    AttachThreadInput(curTid, fgTid, 1);
    BringWindowToTop(hwnd);
    SetForegroundWindow(hwnd);
    SwitchToThisWindow(hwnd, 1);
    SetFocus(hwnd);
    AttachThreadInput(curTid, fgTid, 0);
}

function clickSync(hwnd, x, y) {
    const lp = ptr((y << 16) | (x & 0xFFFF));
    SendMessageW(hwnd, 0x0200, NULL, lp);      // WM_MOUSEMOVE
    SendMessageW(hwnd, 0x0201, ptr(1), lp);    // WM_LBUTTONDOWN
    Sleep(80);
    SendMessageW(hwnd, 0x0202, NULL, lp);      // WM_LBUTTONUP
}

function clickAsync(hwnd, x, y) {
    const lp = ptr((y << 16) | (x & 0xFFFF));
    PostMessageW(hwnd, 0x0200, NULL, lp);
    PostMessageW(hwnd, 0x0201, ptr(1), lp);
    PostMessageW(hwnd, 0x0202, NULL, lp);
}

function typeChar(hwnd, codepoint) {
    PostMessageW(hwnd, 0x0102, ptr(codepoint), ptr(1));
}

function keyPress(hwnd, vk) {
    PostMessageW(hwnd, 0x0100, ptr(vk), ptr(1));
    PostMessageW(hwnd, 0x0101, ptr(vk), ptr(0xC0000001));
}

rpc.exports = {
    // Single login attempt with full focus sequence
    doLogin: function(password, coords) {
        const hwnd = findMainWindow();
        if (!hwnd) return { ok: false, err: 'no window' };

        focusFully(hwnd);
        Sleep(200);

        const steps = [];
        const fieldX = coords.fieldX;
        const fieldY = coords.fieldY;
        const tamamX = coords.tamamX;
        const tamamY = coords.tamamY;

        // field click (sync so we know it processed)
        clickSync(hwnd, fieldX, fieldY);
        steps.push('click_field(' + fieldX + ',' + fieldY + ')');
        Sleep(300);

        for (let i = 0; i < password.length; i++) {
            typeChar(hwnd, password.charCodeAt(i));
            Sleep(60);
        }
        steps.push('type(' + password + ')');
        Sleep(300);

        clickSync(hwnd, tamamX, tamamY);
        steps.push('click_tamam(' + tamamX + ',' + tamamY + ')');
        Sleep(200);

        keyPress(hwnd, 0x0D);
        steps.push('enter');

        return { ok: true, hwnd: hwnd.toString(), steps: steps };
    },

    getFgHwnd: function() {
        const hwnd = findMainWindow();
        const fg = GetForegroundWindow();
        return {
            game_hwnd: hwnd ? hwnd.toString() : null,
            fg_hwnd: fg.toString(),
            is_foreground: hwnd && fg.equals(hwnd)
        };
    }
};
"""


def hermit_has_client(hermit_pid: int) -> bool:
    """Query netstat for ESTABLISHED connections on port 12000."""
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
    script = session.create_script(SCRIPT)
    script.load()

    # Candidate coord pairs (field, TAMAM) at different scalings
    candidates = [
        # (field_x, field_y, tamam_x, tamam_y, label)
        (644, 588, 614, 626, "autotest_raw"),         # exact autotest coords
        (970, 889, 921, 947, "scaled_1920x1080"),     # 1280x720 -> 1920x1080
        (970, 889, 919, 943, "scan_centroid"),        # yellow centroid
        (644, 588, 919, 943, "mixed"),                # mixed
    ]

    for (fx, fy, tx, ty, label) in candidates:
        print(f"[*] attempt: {label}  field=({fx},{fy}) tamam=({tx},{ty})")
        fg = script.exports_sync.get_fg_hwnd()
        print(f"    foreground_check_before: game={fg['game_hwnd']} fg={fg['fg_hwnd']} is_fg={fg['is_foreground']}")

        r = script.exports_sync.do_login(password, {
            "fieldX": fx, "fieldY": fy, "tamamX": tx, "tamamY": ty})
        print(f"    rpc: {r}")

        fg2 = script.exports_sync.get_fg_hwnd()
        print(f"    foreground_check_after:  game={fg2['game_hwnd']} fg={fg2['fg_hwnd']} is_fg={fg2['is_foreground']}")

        # Poll for Hermit client connection for up to 5 seconds
        connected = False
        for _ in range(10):
            time.sleep(0.5)
            if hermit_has_client(0):
                connected = True
                break
        if connected:
            print(f"[+] SUCCESS - Hermit has ESTABLISHED TCP from TheRaw (attempt '{label}')")
            session.detach()
            return 0
        print(f"[-] no connection after {label}")

    print("[!] All coord candidates exhausted without TCP connection.")
    print("[!] Possible causes: Scaleform ignores SendMessage/PostMessage even with")
    print("    foreground set from inside process; UI button callback bound to raw")
    print("    DirectInput (bypasses window messages entirely).")
    session.detach()
    return 2


if __name__ == "__main__":
    sys.exit(main())
