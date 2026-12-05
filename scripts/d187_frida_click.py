#!/usr/bin/env python3
"""
d187_frida_click.py — Injeta clique na janela do jogo via Frida (bypassa
foreground). Necessario porque SetForegroundWindow falha vindo da sessao
Claude Code (desktop isolation, nota S1879); a alternativa eh enviar
PostMessageW(WM_LBUTTONDOWN/UP) de dentro do proprio processo do jogo,
onde o foreground check nao se aplica.

Uso:
    python scripts/d187_frida_click.py <pid> <x> <y>
Exemplo:
    python scripts/d187_frida_click.py 4128 921 947   # TAMAM @ 1920x1080

Input:
    pid  - PID do TheRaw.exe (ex. 4128)
    x,y  - coordenadas em client pixels (nao normalizadas)

Output:
    stdout: resultado do PostMessage (BOOL retornado)
"""
import sys
import frida

SCRIPT = r"""
function resolveExport(mod, sym) {
    if (typeof Module.getExportByName === 'function') {
        return Module.getExportByName(mod, sym);
    }
    if (typeof Module.findExportByName === 'function') {
        const p = Module.findExportByName(mod, sym);
        if (p) return p;
    }
    const m = Process.getModuleByName(mod);
    if (typeof m.getExportByName === 'function') return m.getExportByName(sym);
    if (typeof m.findExportByName === 'function') return m.findExportByName(sym);
    // Last resort: iterate exports
    for (const ex of m.enumerateExports()) {
        if (ex.name === sym) return ex.address;
    }
    throw new Error('export not found: ' + mod + '!' + sym);
}

rpc.exports = {
    click: function(x, y) {
        const u32 = resolveExport('user32.dll', 'FindWindowW');
        const FindWindowW = new NativeFunction(u32, 'pointer', ['pointer', 'pointer']);
        const EnumWindows = new NativeFunction(
            resolveExport('user32.dll', 'EnumWindows'),
            'int', ['pointer', 'pointer']);
        const GetWindowTextW = new NativeFunction(
            resolveExport('user32.dll', 'GetWindowTextW'),
            'int', ['pointer', 'pointer', 'int']);
        const GetWindowThreadProcessId = new NativeFunction(
            resolveExport('user32.dll', 'GetWindowThreadProcessId'),
            'uint32', ['pointer', 'pointer']);
        const GetCurrentProcessId = new NativeFunction(
            resolveExport('kernel32.dll', 'GetCurrentProcessId'),
            'uint32', []);
        const PostMessageW = new NativeFunction(
            resolveExport('user32.dll', 'PostMessageW'),
            'int', ['pointer', 'uint32', 'pointer', 'pointer']);
        const SendMessageW = new NativeFunction(
            resolveExport('user32.dll', 'SendMessageW'),
            'pointer', ['pointer', 'uint32', 'pointer', 'pointer']);
        const SetCursorPos = new NativeFunction(
            resolveExport('user32.dll', 'SetCursorPos'),
            'int', ['int', 'int']);
        const ClientToScreen = new NativeFunction(
            resolveExport('user32.dll', 'ClientToScreen'),
            'int', ['pointer', 'pointer']);

        const pid = GetCurrentProcessId();
        const found = [];
        const cb = new NativeCallback(function(hwnd, lp) {
            const pidBuf = Memory.alloc(4);
            GetWindowThreadProcessId(hwnd, pidBuf);
            if (pidBuf.readU32() === pid) {
                const titleBuf = Memory.alloc(512);
                GetWindowTextW(hwnd, titleBuf, 256);
                const title = titleBuf.readUtf16String();
                if (title && title.length > 0) {
                    found.push([hwnd.toString(), title]);
                }
            }
            return 1;
        }, 'int', ['pointer', 'pointer']);
        EnumWindows(cb, NULL);

        if (found.length === 0) {
            return { ok: false, err: 'no window found for current PID' };
        }
        const hwndStr = found[0][0];
        const title = found[0][1];
        const hwnd = ptr(hwndStr);

        // Compute MAKELPARAM(x, y) = (y << 16) | x
        const lparam = ptr((y << 16) | (x & 0xFFFF));

        // WM_MOUSEMOVE = 0x0200, WM_LBUTTONDOWN = 0x0201, WM_LBUTTONUP = 0x0202
        // Also set cursor pos (screen coords) in case the game reads it directly.
        const ptScreen = Memory.alloc(8);
        ptScreen.writeS32(x); ptScreen.add(4).writeS32(y);
        ClientToScreen(hwnd, ptScreen);
        const sx = ptScreen.readS32();
        const sy = ptScreen.add(4).readS32();
        SetCursorPos(sx, sy);

        PostMessageW(hwnd, 0x0200, NULL, lparam);           // WM_MOUSEMOVE
        PostMessageW(hwnd, 0x0201, ptr(1), lparam);          // WM_LBUTTONDOWN  (wParam MK_LBUTTON)
        PostMessageW(hwnd, 0x0202, NULL, lparam);            // WM_LBUTTONUP

        return { ok: true, hwnd: hwndStr, title: title,
                 client: [x, y], screen: [sx, sy], lparam: lparam.toString() };
    }
};
"""


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__)
        return 1
    pid = int(sys.argv[1])
    x = int(sys.argv[2])
    y = int(sys.argv[3])

    try:
        session = frida.attach(pid)
    except Exception as e:
        print(f"[ERR] frida.attach({pid}) failed: {e}", file=sys.stderr)
        return 2

    script = session.create_script(SCRIPT)
    script.load()
    result = script.exports_sync.click(x, y)
    print(result)
    session.detach()
    return 0


if __name__ == "__main__":
    sys.exit(main())
