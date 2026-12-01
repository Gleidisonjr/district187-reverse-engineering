#!/usr/bin/env python3
"""
District 187 — Unified Session Monitor
=======================================
Roda UMA VEZ antes de abrir TheRaw.exe.
Para automaticamente quando o jogo fecha. Ctrl+C encerra a qualquer momento.

Captura em tempo real:
  • Frida hooks em GameClient.dll + ws2_32.dll
      - CMissionMgr::StartGameAsClient  (diagnóstico UDP world-entry)
      - CMissionMgr::CheckConnectionResult (hipótese 1 do bug UDP)
      - ws2_32 sendto/bind/connect      (hipótese 4 — socket UDP loopback)
      - PlaySoundEvent                   (validação d187_frida_audio_expansion)
      - CHUDCrosshair::Render            (validação d187_frida_hud_mods)
      - IDatabaseMgr vtable get_weapon   (validação d187_frida_weapon_tuner)
  • Eventos de sistema (PID, start/stop, erros)

Output em sessions/:
  live_<YYYYMMDD_HHMMSS>.jsonl          — evento por linha, para análise automática
  live_<YYYYMMDD_HHMMSS>_report.md      — relatório legível (Claude lê isso na próxima sessão)

Usage:
    python scripts/d187_session_monitor.py
    python scripts/d187_session_monitor.py --no-frida    # só eventos de sistema
    python scripts/d187_session_monitor.py --wait        # aguarda TheRaw.exe iniciar
    python scripts/d187_session_monitor.py --proc "TheRaw.exe"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import threading
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SESSIONS_DIR = ROOT / "sessions"
SESSIONS_DIR.mkdir(exist_ok=True)

TARGET_PROC = "TheRaw.exe"

# ---------------------------------------------------------------------------
# RVAs verificadas em GameClient.dll (base = 0x10000000)
# Fonte: notas RE + d187_frida_udp_probe.py + audio notes
# ---------------------------------------------------------------------------
RVA = {
    "StartGameAsClient":    0x242D0,   # → CMissionMgr::StartGameAsClient
    "CheckConnectionResult":0x24920,   # → polling loop pós-F5 (hipótese 1)
    "PlaySoundEvent":       0x19CB0,   # → CSoundEventEnv::PlaySoundEvent (audio)
    "CHUDCrosshair_Render": 0x1EC00,   # → CHUDCrosshair::Render (HUD mods)
    "GetWeaponData":        0x118BA0,  # → CWeaponDB::GetWeaponData (weapon tuner)
}

# ---------------------------------------------------------------------------
# Frida JavaScript — consolidado de todos os tools existentes
# ---------------------------------------------------------------------------
_JS_TEMPLATE = r"""
'use strict';

var RVA = %(rva_json)s;

// ---- utilidades ------------------------------------------------------------
function hex(n) { return '0x' + (n >>> 0).toString(16); }

function hexBytes(ptr, n) {
    try {
        var a = [];
        for (var i = 0; i < n; i++)
            a.push(ptr.add(i).readU8().toString(16).padStart(2,'0'));
        return a.join(' ');
    } catch(e) { return '(unreadable)'; }
}

function readLitCStr(ptr) {
    try {
        // LithTech CString: primeiro campo é char* buffer
        var p = ptr.readPointer();
        if (!p.isNull()) return p.readCString();
    } catch(e) {}
    try { return ptr.readCString(); } catch(e2) {}
    return '(unreadable)';
}

function sinAddrStr(saPtr) {
    try {
        var pbe = saPtr.add(2).readU16();
        var port = ((pbe & 0xFF) << 8) | (pbe >> 8 & 0xFF);
        var b = [0,1,2,3].map(function(i){ return saPtr.add(4+i).readU8(); });
        return b.join('.') + ':' + port;
    } catch(e) { return '?'; }
}

function emit(obj) { send(obj); }

// ---- GameClient.dll hooks --------------------------------------------------
var gc = Process.findModuleByName('GameClient.dll');
if (!gc) {
    emit({t: Date.now(), evt:'error', msg:'GameClient.dll nao carregado — execute TheRaw.exe primeiro'});
} else {
    var base = gc.base;
    emit({t: Date.now(), evt:'module_found', module:'GameClient.dll',
          base: base.toString(16), size: gc.size});

    // Hook: CMissionMgr::StartGameAsClient
    // Disparado quando o cliente recebe SN_HostConnect e tenta conectar ao UDP server.
    // Diagnóstico primário do bug de world-entry.
    try {
        Interceptor.attach(base.add(RVA.StartGameAsClient), {
            onEnter: function(args) {
                this.addr = readLitCStr(args[0]);
                this.raw  = args[0].toString(16);
                emit({t: Date.now(), evt:'StartGameAsClient_enter',
                      addr_string: this.addr, raw_ptr: this.raw,
                      unk1: args[1].toInt32(), unk2: args[2].toInt32()});
            },
            onLeave: function(rv) {
                var r = rv.toInt32();
                emit({t: Date.now(), evt:'StartGameAsClient_ret', retval: r,
                      ok: r === 1,
                      meaning: r === 1 ? 'async connect iniciado' : 'FAIL'});
            }
        });
    } catch(e) {
        emit({t: Date.now(), evt:'hook_warn', hook:'StartGameAsClient', rva: hex(RVA.StartGameAsClient), err: e.message});
    }

    // Hook: CMissionMgr::CheckConnectionResult
    // Polling loop pós-F5. Retorna estado da conexão UDP.
    // Valores LithTech: 0=Connecting, 4=Connected, 5=Disconnected,
    //                   6=LT_ESCABORT(GUID mismatch/timeout), 7=addr_failed
    var _ccCount = 0, _ccLast = -9999;
    try {
        Interceptor.attach(base.add(RVA.CheckConnectionResult), {
            onEnter: function(args) { _ccCount++; this.t0 = Date.now(); },
            onLeave: function(rv) {
                var r = rv.toInt32();
                if (_ccCount <= 5 || r !== _ccLast || _ccCount % 90 === 0) {
                    var m = { 0:'Connecting', 4:'Connected_OK', 5:'Disconnected',
                              6:'LT_ESCABORT(GUID_mismatch_or_timeout)',
                              7:'eConnectAddress_Failed', 0x59:'LT_ESCABORT_0x59' };
                    emit({t: Date.now(), evt:'CheckConnectionResult',
                          retval: r, retval_hex: hex(r),
                          meaning: m[r] || 'unknown_' + hex(r),
                          call_n: _ccCount, elapsed_ms: Date.now() - this.t0});
                    _ccLast = r;
                }
            }
        });
    } catch(e) {
        emit({t: Date.now(), evt:'hook_warn', hook:'CheckConnectionResult', rva: hex(RVA.CheckConnectionResult), err: e.message});
    }

    // Hook: PlaySoundEvent — valida d187_frida_audio_expansion
    var _audioCount = 0;
    try {
        Interceptor.attach(base.add(RVA.PlaySoundEvent), {
            onEnter: function(args) {
                if (_audioCount < 20 || _audioCount % 50 === 0) {
                    emit({t: Date.now(), evt:'PlaySoundEvent',
                          call_n: _audioCount,
                          arg0: args[0].toString(16)});
                }
                _audioCount++;
            },
            onLeave: function(rv) {
                if (_audioCount <= 3)
                    emit({t: Date.now(), evt:'PlaySoundEvent_ret', retval: rv.toInt32(),
                          ok: rv.toInt32() === 0, meaning: rv.toInt32() === 0 ? 'FMOD_OK' : 'FMOD_ERR_'+rv.toInt32()});
            }
        });
    } catch(e) {
        emit({t: Date.now(), evt:'hook_warn', hook:'PlaySoundEvent', rva: hex(RVA.PlaySoundEvent), err: e.message});
    }

    // Hook: CHUDCrosshair::Render — valida d187_frida_hud_mods
    var _hudCount = 0;
    try {
        Interceptor.attach(base.add(RVA.CHUDCrosshair_Render), {
            onEnter: function(args) {
                if (_hudCount === 0 || _hudCount % 300 === 0)
                    emit({t: Date.now(), evt:'CHUDCrosshair_Render',
                          call_n: _hudCount, this_ptr: this.context.ecx.toString(16)});
                _hudCount++;
            }
        });
    } catch(e) {
        emit({t: Date.now(), evt:'hook_warn', hook:'CHUDCrosshair_Render', err: e.message});
    }

    // Hook: CWeaponDB::GetWeaponData — valida d187_frida_weapon_tuner
    var _wepCount = 0;
    try {
        Interceptor.attach(base.add(RVA.GetWeaponData), {
            onEnter: function(args) {
                if (_wepCount < 10)
                    emit({t: Date.now(), evt:'GetWeaponData',
                          call_n: _wepCount, item_id: args[0].toInt32()});
                _wepCount++;
            }
        });
    } catch(e) {
        emit({t: Date.now(), evt:'hook_warn', hook:'GetWeaponData', err: e.message});
    }
}

// ---- ws2_32.dll hooks — detecção de socket UDP (hipótese 4) ----------------
var TARGET_PORT = 27888;

var _ws2 = Process.findModuleByName('ws2_32.dll');
var sendtoPtr  = _ws2 ? _ws2.findExportByName('sendto')  : null;
var bindPtr    = _ws2 ? _ws2.findExportByName('bind')    : null;
var connectPtr = _ws2 ? _ws2.findExportByName('connect') : null;

if (!_ws2) {
    emit({t: Date.now(), evt:'hook_warn', hook:'ws2_32.dll', err:'module not loaded yet'});
}

if (sendtoPtr) {
    Interceptor.attach(sendtoPtr, {
        onEnter: function(args) {
            var sa = sinAddrStr(args[4]);
            var len = args[2].toInt32();
            var preview = hexBytes(args[1], Math.min(len, 16));
            if (sa.indexOf(':' + TARGET_PORT) !== -1 || len < 64)
                emit({t: Date.now(), evt:'ws2_sendto', dst: sa, len: len, preview: preview});
        }
    });
}

if (bindPtr) {
    Interceptor.attach(bindPtr, {
        onEnter: function(args) {
            var sa = sinAddrStr(args[1]);
            emit({t: Date.now(), evt:'ws2_bind', addr: sa});
        },
        onLeave: function(rv) {
            emit({t: Date.now(), evt:'ws2_bind_ret', retval: rv.toInt32(),
                  ok: rv.toInt32() === 0});
        }
    });
}

if (connectPtr) {
    Interceptor.attach(connectPtr, {
        onEnter: function(args) {
            var sa = sinAddrStr(args[1]);
            emit({t: Date.now(), evt:'ws2_connect', addr: sa});
        },
        onLeave: function(rv) {
            emit({t: Date.now(), evt:'ws2_connect_ret', retval: rv.toInt32(),
                  ok: rv.toInt32() === 0});
        }
    });
}

emit({t: Date.now(), evt:'ready', msg:'Todos os hooks instalados. Aguardando eventos...'});
"""


# ---------------------------------------------------------------------------
# EventLogger — JSONL writer thread-safe
# ---------------------------------------------------------------------------
class EventLogger:
    def __init__(self, ts_str: str):
        self.jsonl_path = SESSIONS_DIR / f"live_{ts_str}.jsonl"
        self.report_path = SESSIONS_DIR / f"live_{ts_str}_report.md"
        self._lock = threading.Lock()
        self._fh = open(self.jsonl_path, "w", encoding="utf-8")
        self.events: list[dict] = []

    def log(self, evt: dict) -> None:
        if "t" not in evt:
            evt["t"] = time.time() * 1000
        with self._lock:
            self.events.append(evt)
            self._fh.write(json.dumps(evt, ensure_ascii=False) + "\n")
            self._fh.flush()

    def close(self) -> None:
        with self._lock:
            self._fh.close()

    # ------------------------------------------------------------------
    def generate_report(self) -> str:
        evts = self.events
        if not evts:
            return "# D187 Session Report\n\nNenhum evento capturado.\n"

        t0 = evts[0].get("t", 0)
        t1 = evts[-1].get("t", t0)
        duration_s = (t1 - t0) / 1000.0

        # Contagens por tipo
        counts: dict[str, int] = defaultdict(int)
        for e in evts:
            counts[e.get("evt", "?")] += 1

        # Diagnóstico UDP
        udp_starts     = [e for e in evts if e.get("evt") == "StartGameAsClient_enter"]
        udp_rets       = [e for e in evts if e.get("evt") == "StartGameAsClient_ret"]
        conn_results   = [e for e in evts if e.get("evt") == "CheckConnectionResult"]
        udp_binds      = [e for e in evts if e.get("evt") == "ws2_bind"]
        udp_connects   = [e for e in evts if e.get("evt") == "ws2_connect"]
        udp_sendtos    = [e for e in evts if e.get("evt") == "ws2_sendto"]

        # Validação de ferramentas
        audio_ok  = counts.get("PlaySoundEvent", 0) > 0
        hud_ok    = counts.get("CHUDCrosshair_Render", 0) > 0
        weapon_ok = counts.get("GetWeaponData", 0) > 0

        # Diagnóstico: último CheckConnectionResult
        last_conn = conn_results[-1] if conn_results else None
        conn_meaning = last_conn.get("meaning", "?") if last_conn else "nunca chamado"
        conn_total   = last_conn.get("call_n", 0) if last_conn else 0

        # Binds detectados na porta 27888
        binds_27888 = [b for b in udp_binds if "27888" in b.get("addr", "")]
        # sendtos na porta 27888
        sendtos_27888 = [s for s in udp_sendtos if "27888" in s.get("dst", "")]

        lines = []
        lines.append(f"# D187 Session Report — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        lines.append("")
        lines.append(f"**Duração:** {duration_s:.1f}s | **Total de eventos:** {len(evts)}")
        lines.append("")

        # --- Diagnóstico UDP world-entry ---
        lines.append("## 1. Diagnóstico UDP World-Entry (bug principal)")
        lines.append("")
        if not udp_starts:
            lines.append("- `StartGameAsClient` **NÃO FOI CHAMADO** — F5 não foi pressionado ou SN_HostConnect não chegou.")
        else:
            for s in udp_starts:
                lines.append(f"- `StartGameAsClient` chamado com addr=`{s.get('addr_string','?')}`")
            for r in udp_rets:
                ok = r.get("ok", False)
                lines.append(f"- Retornou: `{r.get('retval','?')}` — {'✅ async connect iniciado' if ok else '❌ FAIL — Connect Error popup'}")

        lines.append("")
        lines.append(f"- `CheckConnectionResult` chamado **{conn_total}x** — último resultado: `{conn_meaning}`")
        if last_conn:
            # Diagnóstico das hipóteses
            rv = last_conn.get("retval", -1)
            if rv == 0:
                lines.append("  → **Hipótese 3 (race condition):** ainda conectando quando sessão encerrou")
            elif rv == 4:
                lines.append("  → **✅ UDP conectou com sucesso** — verificar se mundo carregou")
            elif rv == 6:
                lines.append("  → **Hipótese 2 (LTGUID mismatch):** `LT_ESCABORT` — servidor rejeitou por GUID errado")
            elif rv == 7:
                lines.append("  → **Hipótese 4 (endereço):** `eConnectAddress_Failed` — 127.0.0.1:27888 inalcançável")
            else:
                lines.append(f"  → Código desconhecido `{hex(rv)}` — verificar LithTech NetMgr source")

        lines.append("")
        lines.append(f"- UDP `bind()` detectado: **{len(udp_binds)}** chamada(s) total")
        if binds_27888:
            lines.append(f"  → `bind` em :27888 detectado ✅ — socket UDP abriu")
        else:
            lines.append("  → `bind` em :27888 **NÃO detectado** — socket UDP nunca abriu")

        lines.append(f"- UDP `connect()` total: **{len(udp_connects)}**")
        lines.append(f"- UDP `sendto(:27888)` total: **{len(sendtos_27888)}**")
        if sendtos_27888:
            lines.append("  → Dados enviados para o servidor UDP ✅")
        else:
            lines.append("  → **Nenhum dado enviado** para :27888 — cliente nunca chegou ao estágio de envio")

        # --- Validação das ferramentas Frida ---
        lines.append("")
        lines.append("## 2. Validação das Ferramentas Frida")
        lines.append("")
        lines.append(f"| Ferramenta | Hook | Status | Chamadas |")
        lines.append(f"|---|---|---|---|")
        lines.append(f"| `d187_frida_audio_expansion` | `PlaySoundEvent` | {'✅ OK' if audio_ok else '❌ NÃO CHAMADO'} | {counts.get('PlaySoundEvent',0)} |")
        lines.append(f"| `d187_frida_hud_mods` | `CHUDCrosshair::Render` | {'✅ OK' if hud_ok else '❌ NÃO CHAMADO'} | {counts.get('CHUDCrosshair_Render',0)} |")
        lines.append(f"| `d187_frida_weapon_tuner` | `CWeaponDB::GetWeaponData` | {'✅ OK' if weapon_ok else '❌ NÃO CHAMADO'} | {counts.get('GetWeaponData',0)} |")
        lines.append("")

        warn_hooks = [e for e in evts if e.get("evt") == "hook_warn"]
        if warn_hooks:
            lines.append("**Avisos de hook:**")
            for w in warn_hooks:
                lines.append(f"- `{w.get('hook','?')}`: {w.get('err','?')}")
            lines.append("")

        # --- Sumário de eventos ---
        lines.append("## 3. Sumário de Eventos")
        lines.append("")
        lines.append("| Evento | Count |")
        lines.append("|---|---|")
        for evt_name, cnt in sorted(counts.items(), key=lambda x: -x[1]):
            lines.append(f"| `{evt_name}` | {cnt} |")
        lines.append("")

        # --- Timeline de eventos críticos ---
        lines.append("## 4. Timeline de Eventos Críticos")
        lines.append("")
        critical_types = {
            "StartGameAsClient_enter", "StartGameAsClient_ret",
            "CheckConnectionResult", "ws2_bind", "ws2_connect",
            "ws2_bind_ret", "ws2_connect_ret", "error", "module_found",
        }
        shown = 0
        for e in evts:
            if e.get("evt") in critical_types and shown < 60:
                ts_rel = (e.get("t", t0) - t0) / 1000.0
                lines.append(f"`+{ts_rel:7.3f}s` **{e.get('evt','?')}** — "
                              + " | ".join(f"{k}={v}" for k, v in e.items()
                                           if k not in ("t", "evt")))
                shown += 1
        if shown == 0:
            lines.append("_Nenhum evento crítico capturado._")
        lines.append("")

        # --- Próximos passos ---
        lines.append("## 5. Próximos Passos (para Claude analisar)")
        lines.append("")
        if not udp_starts:
            lines.append("- [ ] Verificar se F5 foi pressionado e SN_HostConnect chegou ao cliente")
        elif last_conn and last_conn.get("retval") == 6:
            lines.append("- [ ] **LTGUID mismatch** confirmado — comparar LTGUID do mock server vs servidor nativo")
            lines.append("- [ ] Verificar `d187_server_host.cpp` LTGUID `{DF560590-D918-4A51-9CB1-38EBBE3879AD}`")
        elif last_conn and last_conn.get("retval") == 7:
            lines.append("- [ ] **Endereço inválido** — verificar se TheRawServer.exe está rodando em UDP 27888")
            lines.append("- [ ] Verificar firewall Windows para loopback UDP")
        elif last_conn and last_conn.get("retval") == 0:
            lines.append("- [ ] **Race condition** — cliente ainda conectando quando sessão encerrou")
            lines.append("- [ ] Testar com sessão mais longa ou aumentar timeout no gateway")
        if not audio_ok:
            lines.append("- [ ] `PlaySoundEvent` não chamado — verificar RVA 0x19CB0 no GameClient.dll atual")
        if not hud_ok:
            lines.append("- [ ] `CHUDCrosshair::Render` não chamado — RVA 0x1EC00 pode estar desatualizado")
        lines.append("")
        lines.append(f"**Log completo:** `{self.jsonl_path.name}`")

        return "\n".join(lines)


# ---------------------------------------------------------------------------
# ProcessWatcher — detecta TheRaw.exe via psutil
# ---------------------------------------------------------------------------
class ProcessWatcher:
    def __init__(self, proc_name: str = TARGET_PROC):
        self.proc_name = proc_name
        self._psutil_ok = False
        try:
            import psutil  # type: ignore
            self._psutil = psutil
            self._psutil_ok = True
        except ImportError:
            pass

    def find_pid(self) -> int | None:
        if not self._psutil_ok:
            return None
        for p in self._psutil.process_iter(["name", "pid"]):
            try:
                if p.info["name"] and p.info["name"].lower() == self.proc_name.lower():
                    return p.info["pid"]
            except Exception:
                pass
        return None

    def wait_for_start(self, timeout: float = 120.0) -> int | None:
        print(f"[~] Aguardando {self.proc_name} iniciar (timeout={timeout:.0f}s)...")
        deadline = time.time() + timeout
        while time.time() < deadline:
            pid = self.find_pid()
            if pid:
                return pid
            time.sleep(1.0)
        return None

    def is_running(self, pid: int) -> bool:
        if not self._psutil_ok:
            return True  # assume running if no psutil
        try:
            return self._psutil.pid_exists(pid)
        except Exception:
            return False


# ---------------------------------------------------------------------------
# FridaMonitor — attach + stream de eventos
# ---------------------------------------------------------------------------
class FridaMonitor:
    def __init__(self, logger: EventLogger):
        self.logger = logger
        self._session = None
        self._script = None
        self._frida_ok = False
        try:
            import frida as _f  # type: ignore
            self._frida = _f
            self._frida_ok = True
        except ImportError:
            pass

    def attach(self, pid: int) -> bool:
        if not self._frida_ok:
            self.logger.log({"evt": "frida_unavailable",
                             "msg": "frida não instalado — pip install frida-tools"})
            return False
        try:
            self._session = self._frida.attach(pid)
            js_code = _JS_TEMPLATE.replace("%(rva_json)s", json.dumps(RVA))
            self._script = self._session.create_script(js_code)
            self._script.on("message", self._on_message)
            self._script.load()
            self.logger.log({"evt": "frida_attached", "pid": pid})
            print(f"[+] Frida: attached ao PID {pid}")
            return True
        except Exception as exc:
            self.logger.log({"evt": "frida_error", "msg": str(exc)})
            print(f"[!] Frida attach falhou: {exc}")
            return False

    def _on_message(self, message: dict, data: Any) -> None:
        if message.get("type") == "send":
            payload = message.get("payload", {})
            if isinstance(payload, dict):
                self.logger.log(payload)
                evt = payload.get("evt", "")
                # Print compacto para eventos críticos
                if evt in ("StartGameAsClient_enter", "StartGameAsClient_ret",
                           "CheckConnectionResult", "error", "ready",
                           "ws2_bind", "ws2_bind_ret", "ws2_connect"):
                    vals = " | ".join(f"{k}={v}" for k, v in payload.items()
                                      if k not in ("t", "evt"))
                    print(f"  [{evt}] {vals}")
        elif message.get("type") == "error":
            desc  = message.get("description", "")
            line  = message.get("lineNumber")
            col   = message.get("columnNumber")
            stack = message.get("stack", "")[:800]
            self.logger.log({"evt": "frida_script_error", "msg": desc,
                             "line": line, "col": col, "stack": stack})
            print(f"[!] Frida script error at line {line}: {desc}")
            if stack:
                print(f"    stack: {stack[:200]}")

    def detach(self) -> None:
        try:
            if self._script:
                self._script.unload()
            if self._session:
                self._session.detach()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="D187 session monitor")
    parser.add_argument("--no-frida", action="store_true", help="Desabilita hooks Frida")
    parser.add_argument("--wait",     action="store_true", help="Aguarda TheRaw.exe iniciar")
    parser.add_argument("--proc",     default=TARGET_PROC, help="Nome do processo")
    parser.add_argument("--timeout",  type=float, default=120.0, help="Timeout de espera (s)")
    args = parser.parse_args()

    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    logger = EventLogger(ts_str)
    logger.log({"evt": "monitor_start", "ts_str": ts_str, "proc": args.proc})

    print(f"\n=== D187 Session Monitor ===")
    print(f"Log:    {logger.jsonl_path}")
    print(f"Report: {logger.report_path}")
    print(f"Ctrl+C para encerrar e gerar relatório.\n")

    watcher = ProcessWatcher(args.proc)

    # Detectar / aguardar processo
    pid = watcher.find_pid()
    if pid:
        print(f"[+] {args.proc} já está rodando (PID {pid})")
        logger.log({"evt": "process_found", "pid": pid, "proc": args.proc})
    elif args.wait or not watcher._psutil_ok:
        pid = watcher.wait_for_start(args.timeout)
        if pid:
            print(f"[+] {args.proc} iniciou (PID {pid})")
            logger.log({"evt": "process_start", "pid": pid, "proc": args.proc})
        else:
            print(f"[!] {args.proc} não iniciou em {args.timeout:.0f}s")
            logger.log({"evt": "process_timeout", "proc": args.proc})
            if not watcher._psutil_ok:
                print("[~] psutil não instalado — continuando sem detecção automática de processo")
                print("    pip install psutil   para detecção automática")
                pid = 0  # vai tentar Frida por nome de processo
    else:
        print(f"[~] {args.proc} não está rodando. Use --wait para aguardar, ou abra o jogo agora.")
        print("    Monitorando assim mesmo (Frida tentará attach por nome)...")
        pid = 0

    # Attach Frida
    frida_mon = FridaMonitor(logger)
    if not args.no_frida:
        if pid:
            frida_mon.attach(pid)
        else:
            # Tenta attach por nome (Frida suporta spawn/attach por processo name)
            try:
                import frida as _f  # type: ignore
                try:
                    dev = _f.get_local_device()
                    pid_found = None
                    for proc in dev.enumerate_processes():
                        if proc.name.lower() == args.proc.lower():
                            pid_found = proc.pid
                            break
                    if pid_found:
                        frida_mon.attach(pid_found)
                        pid = pid_found
                    else:
                        print(f"[~] Frida: {args.proc} não encontrado. Hooks serão instalados quando o processo iniciar.")
                        logger.log({"evt": "frida_waiting", "proc": args.proc})
                except Exception as e:
                    logger.log({"evt": "frida_error", "msg": str(e)})
            except ImportError:
                pass

    # Loop principal
    print("[~] Monitorando. Jogue normalmente. Ctrl+C para parar.\n")
    try:
        while True:
            time.sleep(1.0)
            # Verifica se processo ainda roda
            if pid and not watcher.is_running(pid):
                logger.log({"evt": "process_exit", "pid": pid})
                print(f"\n[~] {args.proc} encerrou. Gerando relatório...")
                break
    except KeyboardInterrupt:
        print("\n[~] Ctrl+C recebido. Gerando relatório...")
        logger.log({"evt": "monitor_stop", "reason": "keyboard_interrupt"})

    # Cleanup e relatório
    frida_mon.detach()
    logger.log({"evt": "monitor_end", "total_events": len(logger.events)})
    logger.close()

    report = logger.generate_report()
    logger.report_path.write_text(report, encoding="utf-8")

    print(f"\n[+] Relatório salvo: {logger.report_path}")
    print(f"[+] Log JSONL:       {logger.jsonl_path}")
    print(f"[+] Eventos totais:  {len(logger.events)}")
    print("\nNa próxima sessão diga: 'analise a sessão live_<timestamp>'\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
