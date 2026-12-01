#!/usr/bin/env python3
"""
District 187 — UDP World-Entry Diagnostic Probe (Frida)

Objetivo:
    Diagnosticar por que TheRaw.exe nunca abre UDP para 127.0.0.1:27888 apos F5.
    O payload SN_HostConnect foi verificado byte-a-byte como correto
    (notes/d187-sn-hostconnect-payload-format-fix.md). O problema esta no
    handshake UDP do motor LithTech Jupiter EX que o gateway Python nao implementa.

Hooks instalados:
    1. CMissionMgr::StartGameAsClient @ GameClient.dll+0x242D0
       Loga o endereco passado ("127.0.0.1:27888") e valor de retorno.
    2. CMissionMgr::CheckConnectionResult @ GameClient.dll+0x24920
       Loga o que GetConnectResult() retorna a cada ciclo de polling.
    3. ws2_32.dll!sendto  — captura TODO pacote UDP enviado (mostra dst port + bytes)
    4. ws2_32.dll!bind    — captura alocacoes de socket (detectar socket UDP na porta local)
    5. ws2_32.dll!connect — captura tentativas de conexao TCP/UDP

Uso:
    # Execucao normal: attach e loggar
    python scripts/d187_frida_udp_probe.py attach

    # Com nome de processo customizado
    python scripts/d187_frida_udp_probe.py attach --proc TheRaw.exe

    # Salvar log em arquivo (default: targets/district-187/traffic/udp_probe_<ts>.jsonl)
    python scripts/d187_frida_udp_probe.py attach --out meu_log.jsonl

Saida:
    Linhas JSONL em stdout + arquivo targets/district-187/traffic/udp_probe_<ts>.jsonl
    Pressione Ctrl+C para encerrar.

RVAs verificados (GameClient.dll versao client-rebirth):
    StartGameAsClient     : 0x242D0  (anotado em 0x10139057 -> call 0x100242D0)
    CheckConnectionResult : 0x24920  (hipotese — ver notes/d187-sn-hostconnect-payload-format-fix.md)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime

try:
    import frida  # type: ignore
except ImportError:
    print("[ERR] Frida nao instalado. pip install frida-tools", file=sys.stderr)
    raise

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(ROOT, "targets", "district-187", "traffic")
os.makedirs(LOG_DIR, exist_ok=True)

# RVAs verificados em GameClient.dll (base 0x10000000) ----------------------
# StartGameAsClient: chamado em 0x10139057 (handler SN_HostConnect 0x10138EE0)
# CheckConnectionResult: 0x10024920 mencionado nas notas de hipotese
OFFSET_START_GAME_AS_CLIENT    = 0x242D0
OFFSET_CHECK_CONN_RESULT       = 0x24920

# Para leitura da CString LithTech: o primeiro campo da struct e o buffer char*
# (mesma convencao de MFC/ATL CString — confirmado em d187-sn-hostconnect note)
# CString layout (LithTech): [0x00] char* m_pszData -> string null-terminated

JS_PROBE = r"""
'use strict';

const OFF_START_GAME  = %(start_game)d;
const OFF_CHECK_CONN  = %(check_conn)d;
const TARGET_PORT     = 27888;

// ----- Utilitarios ----------------------------------------------------------

function hexBytes(ptr, n) {
    try {
        var arr = [];
        for (var i = 0; i < n; i++) arr.push(ptr.add(i).readU8().toString(16).padStart(2,'0'));
        return arr.join(' ');
    } catch(e) { return '(unreadable)'; }
}

function readCString(ptr) {
    // Tenta ler como CString LithTech: primeiro campo = char* buffer
    try {
        var bufPtr = ptr.readPointer();
        if (bufPtr.isNull()) return '(null ptr)';
        return bufPtr.readCString();
    } catch(e) {}
    // Fallback: talvez seja diretamente um char*
    try { return ptr.readCString(); } catch(e2) {}
    return '(unreadable)';
}

function sinAddrToStr(sockaddrPtr) {
    try {
        var family = sockaddrPtr.readU16();
        // sin_port em big-endian (network byte order)
        var portBE = sockaddrPtr.add(2).readU16();
        var port = ((portBE & 0xFF) << 8) | ((portBE >> 8) & 0xFF);
        var b0 = sockaddrPtr.add(4).readU8();
        var b1 = sockaddrPtr.add(5).readU8();
        var b2 = sockaddrPtr.add(6).readU8();
        var b3 = sockaddrPtr.add(7).readU8();
        return { family: family, port: port, ip: b0+'.'+b1+'.'+b2+'.'+b3 };
    } catch(e) { return { family: -1, port: -1, ip: '?' }; }
}

// ----- Setup GameClient.dll hooks -------------------------------------------

var mod = Process.findModuleByName('GameClient.dll');
if (!mod) {
    send({evt:'error', msg:'GameClient.dll nao carregado — execute TheRaw.exe primeiro'});
} else {
    var base = mod.base;
    send({evt:'init', base:base.toString(16), module:'GameClient.dll', size:mod.size});

    // Hook 1: CMissionMgr::StartGameAsClient
    var startGameAddr = base.add(OFF_START_GAME);
    send({evt:'hook_install', hook:'StartGameAsClient', addr:startGameAddr.toString(16)});
    Interceptor.attach(startGameAddr, {
        onEnter: function(args) {
            // __thiscall x86: this=ECX, args[0]=CString* addrStr, args[1..2]=0
            this._thisPtr = this.context.ecx;
            this._addrStr = readCString(args[0]);
            this._rawArg0 = args[0].toString(16);
            send({evt:'StartGameAsClient_enter',
                  this_ptr: this._thisPtr.toString(16),
                  addr_cstr_ptr: this._rawArg0,
                  addr_string: this._addrStr,
                  unk1: args[1].toInt32(),
                  unk2: args[2].toInt32()
            });
        },
        onLeave: function(retval) {
            var rv = retval.toInt32();
            send({evt:'StartGameAsClient_ret',
                  retval: rv,
                  meaning: rv === 1 ? 'OK (async connect iniciado)' : 'FAIL (Connect Error popup esperado)'
            });
        }
    });

    // Hook 2: CMissionMgr::CheckConnectionResult
    // Chamado em polling loop — limitamos o log para evitar flood
    var checkConnAddr = base.add(OFF_CHECK_CONN);
    send({evt:'hook_install', hook:'CheckConnectionResult', addr:checkConnAddr.toString(16)});
    var _callCount = 0;
    var _lastRetval = -9999;
    Interceptor.attach(checkConnAddr, {
        onEnter: function(args) {
            _callCount++;
            this._t0 = Date.now();
        },
        onLeave: function(retval) {
            var rv = retval.toInt32();
            // Loga apenas: primeiras 3 chamadas + mudancas de valor + a cada 60 chamadas
            if (_callCount <= 3 || rv !== _lastRetval || _callCount % 60 === 0) {
                var meaning = '?';
                // Valores conhecidos do motor LithTech (CNetMgr::GetConnectResult):
                // 0x00 = Connecting (pending)
                // 0x04 = Connected (OK)
                // 0x05 = Disconnected
                // 0x06 = LT_ESCABORT (timeout / GUID mismatch)
                // 0x07 = eConnectAddress_Failed (endereco invalido)
                if      (rv === 0x00) meaning = 'Connecting (pendente)';
                else if (rv === 0x04) meaning = 'Connected — OK';
                else if (rv === 0x05) meaning = 'Disconnected';
                else if (rv === 0x06) meaning = 'LT_ESCABORT (timeout/GUID mismatch)';
                else if (rv === 0x07) meaning = 'eConnectAddress_Failed';
                else if (rv === 0x59) meaning = 'LT_ESCABORT (hex 0x59)';
                send({evt:'CheckConnectionResult',
                      retval: rv,
                      retval_hex: '0x' + rv.toString(16),
                      meaning: meaning,
                      call_n: _callCount,
                      elapsed_ms: Date.now() - this._t0
                });
                _lastRetval = rv;
            }
        }
    });
}

// ----- Setup ws2_32.dll hooks (rede) ----------------------------------------

// Hook 3: sendto — captura TODOS os pacotes UDP enviados
var sendtoPtr = Module.getExportByName('ws2_32.dll', 'sendto');
if (sendtoPtr) {
    send({evt:'hook_install', hook:'sendto', addr:sendtoPtr.toString(16)});
    Interceptor.attach(sendtoPtr, {
        onEnter: function(args) {
            // sendto(SOCKET s, const char* buf, int len, int flags,
            //        const sockaddr* to, int tolen)
            var sa = sinAddrToStr(args[4]);
            var len = args[2].toInt32();
            var preview = hexBytes(args[1], Math.min(len, 32));
            var isTarget = (sa.port === TARGET_PORT);
            if (isTarget || sa.port > 10000) {   // filtra portas baixas (DNS etc.)
                send({evt:'sendto',
                      socket: args[0].toInt32(),
                      dst_ip: sa.ip,
                      dst_port: sa.port,
                      len: len,
                      is_target_port: isTarget,
                      bytes_preview: preview
                });
            }
        }
    });
}

// Hook 4: bind — detecta quando um socket UDP e alocado
var bindPtr = Module.getExportByName('ws2_32.dll', 'bind');
if (bindPtr) {
    send({evt:'hook_install', hook:'bind', addr:bindPtr.toString(16)});
    Interceptor.attach(bindPtr, {
        onEnter: function(args) {
            var sa = sinAddrToStr(args[1]);
            send({evt:'bind',
                  socket: args[0].toInt32(),
                  local_port: sa.port,
                  local_ip: sa.ip,
                  family: sa.family
            });
        }
    });
}

// Hook 5: connect — detecta tentativas de conexao TCP/UDP
var connectPtr = Module.getExportByName('ws2_32.dll', 'connect');
if (connectPtr) {
    send({evt:'hook_install', hook:'connect', addr:connectPtr.toString(16)});
    Interceptor.attach(connectPtr, {
        onEnter: function(args) {
            var sa = sinAddrToStr(args[1]);
            send({evt:'connect',
                  socket: args[0].toInt32(),
                  dst_ip: sa.ip,
                  dst_port: sa.port,
                  family: sa.family
            });
        },
        onLeave: function(retval) {
            send({evt:'connect_ret', retval: retval.toInt32()});
        }
    });
}

// Hook 6: WSASendTo — alternativa para sendto em alguns builds
var wsaSendToPtr = Module.getExportByName('ws2_32.dll', 'WSASendTo');
if (wsaSendToPtr) {
    send({evt:'hook_install', hook:'WSASendTo', addr:wsaSendToPtr.toString(16)});
    Interceptor.attach(wsaSendToPtr, {
        onEnter: function(args) {
            // WSASendTo(SOCKET, LPWSABUF, DWORD, LPDWORD, DWORD, sockaddr*, int, ...)
            var sa = sinAddrToStr(args[5]);
            if (sa.port === TARGET_PORT || sa.port > 10000) {
                send({evt:'WSASendTo',
                      socket: args[0].toInt32(),
                      dst_ip: sa.ip,
                      dst_port: sa.port,
                      is_target_port: sa.port === TARGET_PORT
                });
            }
        }
    });
}

send({evt:'ready', msg:'Todos os hooks instalados. Execute F5 para iniciar partida.'});
""" % {
    "start_game": OFFSET_START_GAME_AS_CLIENT,
    "check_conn": OFFSET_CHECK_CONN_RESULT,
}


def _fmt(msg: dict) -> str:
    evt = msg.get("evt", "?")
    ts  = datetime.now().strftime("%H:%M:%S.%f")[:-3]

    if evt == "init":
        return f"[{ts}] [INIT] GameClient.dll @ 0x{msg.get('base','?')}, size={msg.get('size','?')}"
    if evt == "hook_install":
        return f"[{ts}] [HOOK] {msg['hook']} @ {msg['addr']}"
    if evt == "ready":
        return f"[{ts}] [READY] {msg['msg']}"
    if evt == "error":
        return f"[{ts}] [ERR] {msg['msg']}"

    if evt == "StartGameAsClient_enter":
        return (f"[{ts}] [START_GAME] this=0x{msg['this_ptr']} "
                f"addr_string='{msg['addr_string']}' "
                f"cstr_ptr={msg['addr_cstr_ptr']}")
    if evt == "StartGameAsClient_ret":
        flag = "OK" if msg["retval"] == 1 else "FAIL"
        return f"[{ts}] [START_GAME_RET] retval={msg['retval']} [{flag}] — {msg['meaning']}"

    if evt == "CheckConnectionResult":
        return (f"[{ts}] [CHECK_CONN #{msg['call_n']}] "
                f"retval={msg['retval_hex']} — {msg['meaning']}")

    if evt == "sendto":
        flag = " *** TARGET PORT ***" if msg["is_target_port"] else ""
        return (f"[{ts}] [SENDTO] sock={msg['socket']} "
                f"-> {msg['dst_ip']}:{msg['dst_port']} len={msg['len']}"
                f" bytes=[{msg['bytes_preview']}]{flag}")

    if evt == "bind":
        return (f"[{ts}] [BIND] sock={msg['socket']} "
                f"local={msg['local_ip']}:{msg['local_port']} family={msg['family']}")

    if evt == "connect":
        return (f"[{ts}] [CONNECT] sock={msg['socket']} "
                f"-> {msg['dst_ip']}:{msg['dst_port']} family={msg['family']}")
    if evt == "connect_ret":
        return f"[{ts}] [CONNECT_RET] retval={msg['retval']}"

    if evt == "WSASendTo":
        flag = " *** TARGET PORT ***" if msg["is_target_port"] else ""
        return (f"[{ts}] [WSA_SENDTO] sock={msg['socket']} "
                f"-> {msg['dst_ip']}:{msg['dst_port']}{flag}")

    return f"[{ts}] [{evt}] {json.dumps(msg)}"


def run_probe(proc_name: str, out_path: str) -> None:
    print(f"[*] Procurando processo '{proc_name}'...")
    try:
        session = frida.attach(proc_name)
    except frida.ProcessNotFoundError:
        print(f"[ERR] Processo '{proc_name}' nao encontrado. Certifique-se que TheRaw.exe esta rodando.")
        sys.exit(1)
    except frida.PermissionDeniedError:
        print("[ERR] Permissao negada. Execute o terminal como Administrador.")
        sys.exit(1)

    log_file = open(out_path, "w", encoding="utf-8")
    print(f"[*] Log salvo em: {out_path}")
    print(f"[*] Hooks prontos. Pressione F5 no jogo e observe a saida abaixo.")
    print(f"[*] Ctrl+C para encerrar.\n")

    def on_message(message, data):
        if message["type"] == "send":
            payload = message["payload"]
            line = _fmt(payload)
            print(line)
            log_file.write(json.dumps(payload) + "\n")
            log_file.flush()
        elif message["type"] == "error":
            err = f"[FRIDA_ERR] {message.get('stack', message)}"
            print(err, file=sys.stderr)
            log_file.write(json.dumps({"frida_error": str(message)}) + "\n")
            log_file.flush()

    script = session.create_script(JS_PROBE)
    script.on("message", on_message)
    script.load()

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[*] Encerrando probe...")
    finally:
        script.unload()
        session.detach()
        log_file.close()
        print(f"[*] Log salvo em: {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="District 187 — Frida UDP Diagnostic Probe"
    )
    ap.add_argument("command", choices=["attach"], help="Comando (apenas 'attach' por ora)")
    ap.add_argument("--proc", default="TheRaw.exe", help="Nome do processo alvo (default: TheRaw.exe)")
    ap.add_argument("--out", default="", help="Arquivo de saida .jsonl (default: auto)")
    args = ap.parse_args()

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = args.out or os.path.join(LOG_DIR, f"udp_probe_{ts}.jsonl")

    if args.command == "attach":
        run_probe(args.proc, out_path)


if __name__ == "__main__":
    main()
