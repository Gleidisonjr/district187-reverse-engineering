#!/usr/bin/env python3
"""
Report process health via Frida: loaded modules, main thread backtrace
(FUZZY), and a sample of running threads with their current PC + nearest
module. Used to diagnose a process that's consuming CPU but appears
silent to the exception shield (no AVs, no connections).
"""
import sys
import json
import frida

SCRIPT = r"""
rpc.exports = {
    health: function() {
        const mods = Process.enumerateModules().map(m => ({
            name: m.name,
            base: m.base.toString(),
            size: m.size
        }));
        const key = mods.filter(m =>
            /GameClient|TheRaw|ApexGuard|d3d9|frida/i.test(m.name));

        const threads = Process.enumerateThreads();
        const t0 = threads[0];
        let mainBt = [];
        try {
            mainBt = Thread.backtrace(t0.context, Backtracer.FUZZY)
                .slice(0, 12)
                .map(x => {
                    const m = Process.findModuleByAddress(x);
                    if (m) return m.name + '+' + x.sub(m.base).toString();
                    return x.toString();
                });
        } catch (e) {
            mainBt = ['<fuzzy bt err: ' + e.message + '>'];
        }
        return {
            module_count: mods.length,
            key_modules: key,
            thread_count: threads.length,
            main_thread_id: t0.id,
            main_pc: t0.context.pc.toString(),
            main_bt_fuzzy: mainBt
        };
    }
};
"""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    pid = int(sys.argv[1])
    session = frida.attach(pid)
    script = session.create_script(SCRIPT)
    script.load()
    result = script.exports_sync.health()
    print(json.dumps(result, indent=2))
    session.detach()
    return 0


if __name__ == "__main__":
    sys.exit(main())
