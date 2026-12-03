"""
d187_frida_crash_tracer.py
==========================
Objetivo:
    TheRaw.exe (LithTech Jupiter EX, x86 Windows) crasha silenciosamente apos
    o login do usuario. WER esta desabilitado no sistema -> nenhum .dmp eh
    gerado automaticamente. Este script usa Frida em modo SPAWN para injetar
    telemetria completa de runtime ANTES do processo iniciar, capturando:

      1. Toda excecao nativa nao-handled (Process.setExceptionHandler) com
         address, tipo, context x86 completo e stack trace (Thread.backtrace).
      2. Hooks em pontos criticos de GameClient.dll (RVAs ja validados):
           - 0x10191740  IsPacketerrorMessage  (dispatch de erro de pacote)
           - 0x100d74a0  SA_JoyGameLogin       (handler de login)
           - 0x10131F70  CQ_CreateRoom         (serializer)
      3. Hooks de terminacao abrupta em kernel32/ucrtbase/ntdll:
           - ExitProcess, TerminateProcess, __fastfail, abort, _invalid_parameter
      4. Hook em ws2_32!connect  -> loga toda tentativa de conexao TCP
      5. Hook em kernel32!ReadFile -> filtra reads de Profile000.gdb
      6. MiniDumpWriteDump ao primeiro throw nao-handled -> sessions/theraw_crash_<pid>.dmp

Input esperado:
    TheRaw.exe NAO esta rodando. Script faz spawn + resume.

Output gerado:
    - stdout com prefixos [EXC] [DISPATCH] [NET] [FILE] [TERM]
    - sessions/theraw_crash_<pid>.dmp  (minidump completo)
    - sessions/theraw_crash_<pid>.log  (JSONL de todos os eventos)

Uso:
    pip install frida frida-tools
    python scripts/d187_frida_crash_tracer.py
    python scripts/d187_frida_crash_tracer.py --no-dump   # sem MiniDump
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import frida  # type: ignore
except ImportError:
    print("[ERR] frida nao instalado. pip install frida frida-tools", file=sys.stderr)
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent
CLIENT_DIR = ROOT / "targets" / "district-187" / "client-rebirth"
EXE_PATH = CLIENT_DIR / "TheRaw.exe"
SESS_DIR = ROOT / "sessions"
SESS_DIR.mkdir(exist_ok=True)

LAUNCH_ARGS = [
    "-arch", "game",
    "-archcfg", "Default.archcfg",
    "-windowtitle", "CPM Strike",
    "+gs_ip", "127.0.0.1",
    "+gs_port", "12000",
    "+windowed", "1",
    "+ScreenWidth", "1920",
    "+ScreenHeight", "1080",
    "+FlashDevMode", "1",
]

# RVAs em GameClient.dll (ImageBase 0x10000000). Adicionados ao base runtime.
RVA = {
    "IsPacketerrorMessage": 0x00191740,  # dispatch de erro de pacote
    "SA_JoyGameLogin":      0x000D74A0,  # handler de login (zera flag de bloqueio)
    "CQ_CreateRoom":        0x00131F70,  # serializer do pacote CreateRoom
}

JS_PAYLOAD = r"""
'use strict';

// ============================================================================
// Config injetada via Python
// ============================================================================
var RVA = __RVA__;
var SESSION_DIR = __SESSDIR__;
var DO_DUMP = __DODUMP__;
var PID = Process.id;
var DUMP_PATH = SESSION_DIR + '\\theraw_crash_' + PID + '.dmp';

send({evt: 'init', pid: PID, dumpPath: DUMP_PATH, doDump: DO_DUMP});

// ============================================================================
// Util: toString hex seguro
// ============================================================================
function hex(v) {
    if (v === null || v === undefined) return 'null';
    try { return ptr(v).toString(); } catch (_) { return String(v); }
}

function safeReadCString(p, max) {
    if (!p || p.isNull()) return null;
    try { return Memory.readCString(p, max || 260); } catch (_) { return null; }
}

function safeReadUtf16(p, max) {
    if (!p || p.isNull()) return null;
    try { return Memory.readUtf16String(p, max || 260); } catch (_) { return null; }
}

// ============================================================================
// MiniDumpWriteDump — escreve .dmp completo no 1o crash
// ============================================================================
var dumpWritten = false;

function writeMiniDump(exceptionPointers) {
    if (dumpWritten || !DO_DUMP) return {skipped: true};
    dumpWritten = true;

    try {
        var dbghelp = Module.load('dbghelp.dll');
        var pMiniDumpWriteDump = Module.getExportByName('dbghelp.dll', 'MiniDumpWriteDump');
        var pGetCurrentProcess = Module.getExportByName('kernel32.dll', 'GetCurrentProcess');
        var pGetCurrentProcessId = Module.getExportByName('kernel32.dll', 'GetCurrentProcessId');
        var pCreateFileW = Module.getExportByName('kernel32.dll', 'CreateFileW');
        var pCloseHandle = Module.getExportByName('kernel32.dll', 'CloseHandle');

        var GetCurrentProcess = new NativeFunction(pGetCurrentProcess, 'pointer', []);
        var GetCurrentProcessId = new NativeFunction(pGetCurrentProcessId, 'uint32', []);
        var CreateFileW = new NativeFunction(pCreateFileW, 'pointer',
            ['pointer', 'uint32', 'uint32', 'pointer', 'uint32', 'uint32', 'pointer'],
            'stdcall');
        var CloseHandle = new NativeFunction(pCloseHandle, 'uint32', ['pointer'], 'stdcall');
        var MiniDumpWriteDump = new NativeFunction(pMiniDumpWriteDump, 'uint32',
            ['pointer', 'uint32', 'pointer', 'uint32', 'pointer', 'pointer', 'pointer'],
            'stdcall');

        var pathW = Memory.allocUtf16String(DUMP_PATH);
        // GENERIC_WRITE=0x40000000, CREATE_ALWAYS=2, FILE_ATTRIBUTE_NORMAL=0x80
        var hFile = CreateFileW(pathW, 0x40000000, 0, NULL, 2, 0x80, NULL);
        if (hFile.toInt32() === -1) return {err: 'CreateFileW failed'};

        // MINIDUMP_EXCEPTION_INFORMATION struct (x86, 12 bytes):
        //   DWORD ThreadId; PEXCEPTION_POINTERS ExceptionPointers; BOOL ClientPointers;
        var mei = Memory.alloc(12);
        mei.writeU32(Process.getCurrentThreadId());
        mei.add(4).writePointer(exceptionPointers || NULL);
        mei.add(8).writeU32(0);

        // MiniDumpWithFullMemory | MiniDumpWithHandleData | MiniDumpWithThreadInfo
        //   = 0x00000002 | 0x00000004 | 0x00001000
        var flags = 0x00001006;
        var ok = MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(),
                                   hFile, flags,
                                   exceptionPointers ? mei : NULL,
                                   NULL, NULL);
        CloseHandle(hFile);
        return {ok: ok !== 0, path: DUMP_PATH};
    } catch (e) {
        return {err: e.message};
    }
}

// ============================================================================
// Exception handler global — captura TUDO que escapa
// ============================================================================
Process.setExceptionHandler(function(details) {
    var ctx = details.context || {};
    var info = {
        type: details.type,
        address: hex(details.address),
        message: details.message || null,
        memory: details.memory ? {
            operation: details.memory.operation,
            address: hex(details.memory.address)
        } : null,
        context: {
            eax: hex(ctx.eax), ebx: hex(ctx.ebx), ecx: hex(ctx.ecx), edx: hex(ctx.edx),
            esi: hex(ctx.esi), edi: hex(ctx.edi), ebp: hex(ctx.ebp), esp: hex(ctx.esp),
            eip: hex(ctx.eip), eflags: ctx.eflags ? ctx.eflags.toString(16) : null,
        },
        backtrace: []
    };

    try {
        var bt = Thread.backtrace(ctx, Backtracer.ACCURATE);
        info.backtrace = bt.map(function(a) {
            var s = DebugSymbol.fromAddress(a);
            return {addr: hex(a), sym: s ? s.toString() : null};
        });
    } catch (e) { info.backtrace_err = e.message; }

    send({evt: 'EXCEPTION', data: info});

    // Escreve minidump so no PRIMEIRO throw
    if (!dumpWritten && DO_DUMP) {
        var dumpResult = writeMiniDump(null);
        send({evt: 'MINIDUMP', data: dumpResult});
    }

    // Retorna false -> deixa o OS matar o processo (nao mascara)
    return false;
});

// ============================================================================
// Hooks em GameClient.dll — rastreio de fluxo de login
// ============================================================================
function installGameClientHooks() {
    var mod = Process.findModuleByName('GameClient.dll');
    if (!mod) {
        send({evt: 'WARN', msg: 'GameClient.dll ainda nao carregada, tentarei em Module.load'});
        return false;
    }
    var base = mod.base;
    send({evt: 'module_base', module: 'GameClient.dll', base: base.toString(), size: mod.size});

    // IsPacketerrorMessage (0x10191740) — dispatch de erro
    try {
        Interceptor.attach(base.add(RVA.IsPacketerrorMessage), {
            onEnter: function(args) {
                // __fastcall ou __cdecl — logamos os 2 primeiros slots
                send({
                    evt: 'DISPATCH',
                    fn: 'IsPacketerrorMessage',
                    arg0: hex(args[0]),
                    arg1: hex(args[1]),
                    ecx: hex(this.context.ecx),
                    edx: hex(this.context.edx),
                    retaddr: hex(this.returnAddress)
                });
            },
            onLeave: function(ret) {
                send({evt: 'DISPATCH', fn: 'IsPacketerrorMessage', ret: hex(ret)});
            }
        });
    } catch (e) { send({evt: 'HOOK_ERR', fn: 'IsPacketerrorMessage', err: e.message}); }

    // SA_JoyGameLogin handler (0x100d74a0)
    try {
        Interceptor.attach(base.add(RVA.SA_JoyGameLogin), {
            onEnter: function(args) {
                var pkt = this.context.edx || args[0];
                var preview = null;
                try { preview = hexdump(ptr(pkt), {length: 64, header: false, ansi: false}); }
                catch (_) {}
                send({
                    evt: 'DISPATCH',
                    fn: 'SA_JoyGameLogin',
                    ecx: hex(this.context.ecx),
                    edx: hex(this.context.edx),
                    arg0: hex(args[0]),
                    arg1: hex(args[1]),
                    preview: preview,
                    retaddr: hex(this.returnAddress)
                });
            },
            onLeave: function(ret) {
                send({evt: 'DISPATCH', fn: 'SA_JoyGameLogin', ret: hex(ret)});
            }
        });
    } catch (e) { send({evt: 'HOOK_ERR', fn: 'SA_JoyGameLogin', err: e.message}); }

    // CQ_CreateRoom serializer (0x10131F70)
    try {
        Interceptor.attach(base.add(RVA.CQ_CreateRoom), {
            onEnter: function(args) {
                send({
                    evt: 'DISPATCH',
                    fn: 'CQ_CreateRoom',
                    ecx: hex(this.context.ecx),
                    arg0: hex(args[0]),
                    retaddr: hex(this.returnAddress)
                });
            }
        });
    } catch (e) { send({evt: 'HOOK_ERR', fn: 'CQ_CreateRoom', err: e.message}); }

    return true;
}

// ============================================================================
// Hooks de terminacao abrupta
// ============================================================================
function installTerminationHooks() {
    var terms = [
        ['kernel32.dll', 'ExitProcess',       ['uint32']],
        ['kernel32.dll', 'TerminateProcess',  ['pointer', 'uint32']],
        ['ntdll.dll',    'RtlExitUserProcess',['uint32']],
        ['ucrtbase.dll', 'abort',             []],
        ['ucrtbase.dll', '_invalid_parameter',['pointer','pointer','pointer','uint32','uint32']],
        ['ucrtbase.dll', '_invalid_parameter_noinfo', []],
        ['ucrtbase.dll', 'exit',              ['int']],
        ['ucrtbase.dll', '_exit',             ['int']],
    ];
    terms.forEach(function(t) {
        try {
            var p = Module.findExportByName(t[0], t[1]);
            if (!p) return;
            Interceptor.attach(p, {
                onEnter: function(args) {
                    var bt = Thread.backtrace(this.context, Backtracer.ACCURATE)
                        .slice(0, 12).map(function(a) {
                            var s = DebugSymbol.fromAddress(a);
                            return s ? s.toString() : hex(a);
                        });
                    send({
                        evt: 'TERM',
                        fn: t[0] + '!' + t[1],
                        arg0: args.length > 0 ? hex(args[0]) : null,
                        arg1: args.length > 1 ? hex(args[1]) : null,
                        backtrace: bt
                    });
                    // Grava dump ANTES de morrer
                    if (!dumpWritten && DO_DUMP) {
                        var r = writeMiniDump(null);
                        send({evt: 'MINIDUMP', trigger: t[1], data: r});
                    }
                }
            });
            send({evt: 'hook_ok', target: t[0] + '!' + t[1]});
        } catch (e) {
            send({evt: 'HOOK_ERR', target: t[0] + '!' + t[1], err: e.message});
        }
    });

    // __fastfail via kernelbase!RaiseFailFastException + intrinsic int 0x29
    try {
        var p = Module.findExportByName('kernelbase.dll', 'RaiseFailFastException');
        if (p) {
            Interceptor.attach(p, {
                onEnter: function(args) {
                    send({evt: 'TERM', fn: 'kernelbase!RaiseFailFastException',
                          arg0: hex(args[0]), arg1: hex(args[1]), arg2: hex(args[2])});
                    if (!dumpWritten && DO_DUMP) {
                        var r = writeMiniDump(args[1]);  // arg1 = PEXCEPTION_POINTERS
                        send({evt: 'MINIDUMP', trigger: 'RaiseFailFastException', data: r});
                    }
                }
            });
        }
    } catch (e) { send({evt: 'HOOK_ERR', target: 'RaiseFailFastException', err: e.message}); }
}

// ============================================================================
// Hook ws2_32!connect — rastreia conexoes TCP
// ============================================================================
function installNetHooks() {
    try {
        var pConnect = Module.findExportByName('ws2_32.dll', 'connect');
        if (!pConnect) { send({evt: 'HOOK_ERR', target: 'connect', err: 'export not found'}); return; }

        Interceptor.attach(pConnect, {
            onEnter: function(args) {
                // int connect(SOCKET s, const sockaddr* name, int namelen)
                var sock = args[0].toInt32();
                var sa = args[1];
                var namelen = args[2].toInt32();
                var info = {evt: 'NET', fn: 'connect', socket: sock, namelen: namelen};
                try {
                    // sockaddr_in: short family | ushort port BE | uchar[4] addr
                    var family = sa.readU16();
                    info.family = family;
                    if (family === 2) { // AF_INET
                        var portBE = sa.add(2).readU16();
                        var port = ((portBE & 0xFF) << 8) | ((portBE >> 8) & 0xFF);
                        var ip = sa.add(4).readU8() + '.' + sa.add(5).readU8() + '.' +
                                 sa.add(6).readU8() + '.' + sa.add(7).readU8();
                        info.ip = ip;
                        info.port = port;
                    } else if (family === 23) { // AF_INET6
                        info.ipv6 = 'present';
                    }
                } catch (e) { info.parse_err = e.message; }
                send(info);
            },
            onLeave: function(ret) {
                send({evt: 'NET', fn: 'connect', ret: ret.toInt32()});
            }
        });
        send({evt: 'hook_ok', target: 'ws2_32!connect'});

        var pWSAConnect = Module.findExportByName('ws2_32.dll', 'WSAConnect');
        if (pWSAConnect) {
            Interceptor.attach(pWSAConnect, {
                onEnter: function(args) {
                    send({evt: 'NET', fn: 'WSAConnect', socket: args[0].toInt32(), namelen: args[2].toInt32()});
                }
            });
        }
    } catch (e) { send({evt: 'HOOK_ERR', target: 'connect', err: e.message}); }
}

// ============================================================================
// Hook kernel32!ReadFile — filtra Profile000.gdb
// ============================================================================
function installFileHooks() {
    try {
        // Primeiro capturamos CreateFileW -> mapeia HANDLE -> path
        var handleMap = {};

        var pCreateFileW = Module.findExportByName('kernel32.dll', 'CreateFileW');
        if (pCreateFileW) {
            Interceptor.attach(pCreateFileW, {
                onEnter: function(args) { this.path = safeReadUtf16(args[0], 520); },
                onLeave: function(ret) {
                    var h = ret.toInt32();
                    if (h !== -1 && this.path) {
                        handleMap[h] = this.path;
                        var low = this.path.toLowerCase();
                        if (low.indexOf('profile000') !== -1 || low.indexOf('.gdb') !== -1 ||
                            low.indexOf('user') !== -1) {
                            send({evt: 'FILE', fn: 'CreateFileW', handle: h, path: this.path});
                        }
                    }
                }
            });
        }

        var pCreateFileA = Module.findExportByName('kernel32.dll', 'CreateFileA');
        if (pCreateFileA) {
            Interceptor.attach(pCreateFileA, {
                onEnter: function(args) { this.path = safeReadCString(args[0], 520); },
                onLeave: function(ret) {
                    var h = ret.toInt32();
                    if (h !== -1 && this.path) {
                        handleMap[h] = this.path;
                        var low = this.path.toLowerCase();
                        if (low.indexOf('profile000') !== -1 || low.indexOf('.gdb') !== -1) {
                            send({evt: 'FILE', fn: 'CreateFileA', handle: h, path: this.path});
                        }
                    }
                }
            });
        }

        var pReadFile = Module.findExportByName('kernel32.dll', 'ReadFile');
        if (pReadFile) {
            Interceptor.attach(pReadFile, {
                onEnter: function(args) {
                    this.handle = args[0].toInt32();
                    this.bytesToRead = args[2].toInt32();
                    this.buf = args[1];
                    this.path = handleMap[this.handle];
                    this.interesting = this.path && (
                        this.path.toLowerCase().indexOf('profile000') !== -1 ||
                        this.path.toLowerCase().indexOf('.gdb') !== -1
                    );
                },
                onLeave: function(ret) {
                    if (!this.interesting) return;
                    var preview = null;
                    try { preview = hexdump(this.buf, {length: Math.min(64, this.bytesToRead), header: false, ansi: false}); }
                    catch (_) {}
                    send({
                        evt: 'FILE',
                        fn: 'ReadFile',
                        handle: this.handle,
                        path: this.path,
                        bytesRequested: this.bytesToRead,
                        ret: ret.toInt32(),
                        preview: preview
                    });
                }
            });
        }
        send({evt: 'hook_ok', target: 'kernel32!ReadFile+CreateFile*'});
    } catch (e) { send({evt: 'HOOK_ERR', target: 'ReadFile', err: e.message}); }
}

// ============================================================================
// GameClient.dll pode ainda nao estar carregada no spawn -> watcher
// ============================================================================
var gameClientHooked = false;

function tryHookGameClient() {
    if (gameClientHooked) return;
    var m = Process.findModuleByName('GameClient.dll');
    if (m) {
        gameClientHooked = installGameClientHooks();
    }
}

// Hook em LoadLibraryExW para pegar o momento em que GameClient.dll entra
try {
    var pLoadLibExW = Module.findExportByName('kernel32.dll', 'LoadLibraryExW');
    if (pLoadLibExW) {
        Interceptor.attach(pLoadLibExW, {
            onEnter: function(args) { this.name = safeReadUtf16(args[0], 520); },
            onLeave: function(ret) {
                if (ret.isNull() || !this.name) return;
                if (this.name.toLowerCase().indexOf('gameclient') !== -1) {
                    send({evt: 'LOADLIB', name: this.name, base: ret.toString()});
                    tryHookGameClient();
                }
            }
        });
    }
} catch (e) { send({evt: 'HOOK_ERR', target: 'LoadLibraryExW', err: e.message}); }

// ============================================================================
// Install initial hooks
// ============================================================================
installTerminationHooks();
installNetHooks();
installFileHooks();
tryHookGameClient();  // caso ja esteja carregada

send({evt: 'ready', pid: PID});
"""


def build_payload(session_dir: str, do_dump: bool) -> str:
    return (JS_PAYLOAD
            .replace("__RVA__", json.dumps(RVA))
            .replace("__SESSDIR__", json.dumps(session_dir))
            .replace("__DODUMP__", "true" if do_dump else "false"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Frida crash tracer para TheRaw.exe")
    ap.add_argument("--exe", default=str(EXE_PATH), help="Caminho de TheRaw.exe")
    ap.add_argument("--cwd", default=str(CLIENT_DIR), help="Working directory")
    ap.add_argument("--no-dump", action="store_true", help="Desabilita MiniDumpWriteDump")
    ap.add_argument("--attach", action="store_true",
                    help="Anexa a TheRaw.exe ja em execucao em vez de spawn")
    args = ap.parse_args()

    if not Path(args.exe).exists():
        print(f"[ERR] TheRaw.exe nao encontrado: {args.exe}", file=sys.stderr)
        return 2

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = SESS_DIR / f"theraw_crash_{stamp}.log"
    log_f = open(log_path, "a", encoding="utf-8", buffering=1)

    def on_message(message, data):
        t = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        if message["type"] == "send":
            p = message.get("payload", {})
            evt = p.get("evt", "?")
            prefix_map = {
                "EXCEPTION": "[EXC]",
                "DISPATCH":  "[DISPATCH]",
                "NET":       "[NET]",
                "FILE":      "[FILE]",
                "TERM":      "[TERM]",
                "MINIDUMP":  "[DUMP]",
                "LOADLIB":   "[LDR]",
                "HOOK_ERR":  "[WARN]",
                "init":      "[INIT]",
                "ready":     "[READY]",
                "module_base":"[MOD]",
                "hook_ok":   "[OK]",
                "WARN":      "[WARN]",
            }
            prefix = prefix_map.get(evt, f"[{evt}]")
            line = f"{t} {prefix} {json.dumps(p, default=str)}"
            print(line)
            log_f.write(line + "\n")
        elif message["type"] == "error":
            line = f"{t} [JS-ERR] {message.get('description')} @ {message.get('fileName')}:{message.get('lineNumber')}"
            print(line, file=sys.stderr)
            log_f.write(line + "\n")

    try:
        if args.attach:
            print(f"[+] Attach em TheRaw.exe...")
            session = frida.attach("TheRaw.exe")
            pid = session._impl.pid if hasattr(session, '_impl') else 0
            spawn_mode = False
        else:
            # SPAWN mode
            os.environ["__COMPAT_LAYER"] = "RunAsInvoker"
            print(f"[+] Spawn: {args.exe}")
            print(f"[+] CWD:   {args.cwd}")
            print(f"[+] Args:  {' '.join(LAUNCH_ARGS)}")
            pid = frida.spawn(
                [args.exe] + LAUNCH_ARGS,
                cwd=args.cwd,
                env={**os.environ, "__COMPAT_LAYER": "RunAsInvoker"},
            )
            print(f"[+] PID spawned = {pid}")
            session = frida.attach(pid)
            spawn_mode = True

        do_dump = not args.no_dump
        payload = build_payload(str(SESS_DIR).replace("\\", "\\\\"), do_dump)
        script = session.create_script(payload, runtime="v8")
        script.on("message", on_message)
        script.load()

        if spawn_mode:
            print(f"[+] Script carregado. Resumindo processo {pid}...")
            frida.resume(pid)
        else:
            print(f"[+] Script carregado em processo ja rodando.")

        print(f"[+] Log: {log_path}")
        print(f"[+] Dump (se crash): {SESS_DIR / f'theraw_crash_{pid}.dmp'}")
        print(f"[*] Observando. Ctrl+C para sair.")

        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            print("\n[+] Encerrando.")
    finally:
        try: session.detach()
        except Exception: pass
        log_f.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
