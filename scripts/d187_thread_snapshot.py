#!/usr/bin/env python3
"""
Enumerate threads of a live TheRaw.exe and capture each one's current PC,
module, and (if available) backtrace. Used to diagnose busy-loops when the
exception shield shows no activity but CPU usage is saturated.

Uso:
    python scripts/d187_thread_snapshot.py <pid>
"""
import sys
import json
import frida

SCRIPT = r"""
function resolveExport(mod, sym) {
    if (typeof Module.getExportByName === 'function') {
        return Module.getExportByName(mod, sym);
    }
    const m = Process.getModuleByName(mod);
    if (typeof m.getExportByName === 'function') return m.getExportByName(sym);
    return m.findExportByName(sym);
}

rpc.exports = {
    snapshot: function() {
        const threads = Process.enumerateThreads();
        const out = [];
        for (const t of threads) {
            let modName = '?';
            let rva = '?';
            try {
                const m = Process.findModuleByAddress(t.context.pc);
                if (m) {
                    modName = m.name;
                    rva = t.context.pc.sub(m.base).toString();
                }
            } catch (e) {}
            let bt = [];
            try {
                bt = Thread.backtrace(t.context, Backtracer.ACCURATE)
                    .slice(0, 8)
                    .map(x => {
                        const mm = Process.findModuleByAddress(x);
                        if (mm) {
                            return mm.name + '+' + x.sub(mm.base).toString();
                        }
                        return x.toString();
                    });
            } catch (e) {
                bt = ['<bt failed: ' + e.message + '>'];
            }
            out.push({
                id: t.id,
                state: t.state,
                pc: t.context.pc.toString(),
                loc: modName + '!' + rva,
                bt: bt
            });
        }
        return out;
    }
};
"""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    pid = int(sys.argv[1])
    try:
        session = frida.attach(pid)
    except Exception as e:
        print(f"[ERR] frida.attach({pid}) failed: {e}", file=sys.stderr)
        return 2
    script = session.create_script(SCRIPT)
    script.load()
    result = script.exports_sync.snapshot()
    print(json.dumps(result, indent=2))
    session.detach()
    return 0


if __name__ == "__main__":
    sys.exit(main())
