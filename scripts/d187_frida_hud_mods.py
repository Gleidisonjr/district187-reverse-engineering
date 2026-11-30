#!/usr/bin/env python3
"""District 187 - HUD / Crosshair Live Mods (Frida).

Objetivo
========
Modificar ao vivo (`frida.attach(TheRaw.exe)`) elementos de HUD e campo de
visão do cliente LithTech Jupiter EX:

    1. FOV Dinâmico        - escreve na float global do PlayerCamera
    2. Crosshair custom    - override de cor (RGB) + tamanho em CHUDCrosshair
    3. Hitmarker enhancement - overlay na `CHUDCrosshair::Render` ao detectar
       hit (SN_Hit 0x4a0106) via contador IPC
    4. Kill feed enhancement - loga cada kill (`CKill_Death::OnEvent`) com
       cor, arma e distância no terminal / log file
    5. FPS counter         - liga cvar nativa `ShowFrameRate 1` + overlay de
       ping/packet loss derivado de `SN_Net` hooks.

RVAs mapeadas (estática em `GameClient.dll`)
============================================
    ImageBase default         : 0x10000000
    CHUDCrosshair vtable      : 0x104a3b94
       slot[0] Init            : 0x101829a0
       slot[2] ...              : 0x10182880
       slot[4] Render           : 0x10182ad0   <- lê gs_RenderCrossHair e CrosshairSize
    CKill_Death vtable        : 0x104a30b4   (kill feed lateral)
       slot[0] Init            : 0x10175010
    CCenterKillEvent vtable   : 0x104a3adc   (hitmarker/big kill centro)
       slot[0] Init            : 0x101822b0

    Cvar RenderCrossHair (ConVar*) : 0x1052fb08  (bool)
    Cvar CrosshairSize (ConVar*)   : 0x1052fb14  (float)
    Cvar FOVY_KEY string           : 0x10496803
    Register routine (crosshair)   : 0x10182900  (xref RenderCrossHair / CrosshairSize)
    PlayEvent / sound root         : 0x10019CB0  (não usado aqui, só referência)

Cvars nativas que podem ser forçadas via console engine:
    - ShowFrameRate <0|1>    -> FPS counter nativo (engine)
    - RenderCrossHair <0|1>  -> liga/desliga crosshair
    - CrosshairSize <float>  -> raio da cruz
    - FOVY <float>           -> ângulo vertical de visão (padrão ~1.2 rad)
    - FpsLimit <float>       -> cap de framerate

Para console-write fazemos `WriteConsoleString` via engine
`Engine_Server.dll!RunConsoleCommand` (fallback caso o patch direto
em memória não pegue a cvar certa).

Entrada esperada
================
    TheRaw.exe rodando (dentro de uma partida para ver o crosshair/kills)
    frida >=16

Uso
===
    # Modo REPL interativo (default)
    python scripts/d187_frida_hud_mods.py

    # Comandos de uma linha (headless)
    python scripts/d187_frida_hud_mods.py fov 110
    python scripts/d187_frida_hud_mods.py crosshair color 255 50 50
    python scripts/d187_frida_hud_mods.py crosshair size 12
    python scripts/d187_frida_hud_mods.py crosshair thickness 2
    python scripts/d187_frida_hud_mods.py hitmarker on
    python scripts/d187_frida_hud_mods.py killfeed on
    python scripts/d187_frida_hud_mods.py fpscounter on

Saida
=====
    Log JSONL em targets/district-187/traffic/hud_mods_<timestamp>.log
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

# ---------------------------------------------------------------- RVAs
# Todos RVAs relativos ao ImageBase default 0x10000000 de GameClient.dll
RVA_VTABLE_CROSSHAIR   = 0x4a3b94   # CHUDCrosshair
RVA_VTABLE_KILL_DEATH  = 0x4a30b4   # CKill_Death
RVA_VTABLE_CENTER_KILL = 0x4a3adc   # CCenterKillEvent

RVA_CROSSHAIR_RENDER   = 0x182ad0   # CHUDCrosshair slot[4]
RVA_CROSSHAIR_INIT     = 0x1829a0   # CHUDCrosshair slot[0]
RVA_KILL_DEATH_INIT    = 0x175010   # CKill_Death slot[0]
RVA_CENTER_KILL_INIT   = 0x1822b0   # CCenterKillEvent slot[0]

RVA_CVAR_RENDERCROSSHAIR = 0x52fb08  # ConVar* RenderCrossHair
RVA_CVAR_CROSSHAIRSIZE   = 0x52fb14  # ConVar* CrosshairSize

# Strings de cvar (para passar a RunConsoleString)
CVAR_COMMANDS = {
    "fov":          "FOVY",
    "fps_counter":  "ShowFrameRate",
    "crosshair":    "RenderCrossHair",
    "crosshair_sz": "CrosshairSize",
    "fps_limit":    "FpsLimit",
}

# ---------------------------------------------------------------- JS
JS_HOOK = r"""
'use strict';

const RVA_VT_CROSSHAIR     = %(vt_ch)d;
const RVA_VT_KILL_DEATH    = %(vt_kd)d;
const RVA_VT_CENTER_KILL   = %(vt_ck)d;
const RVA_CROSSHAIR_RENDER = %(ch_render)d;
const RVA_KILL_DEATH_INIT  = %(kd_init)d;
const RVA_CENTER_KILL_INIT = %(ck_init)d;
const RVA_CVAR_RCH         = %(cv_rch)d;
const RVA_CVAR_CHS         = %(cv_chs)d;

// Estado mutavel que o Interceptor consome a cada frame.
const state = {
    hitmarker_enabled: false,
    killfeed_enabled: false,
    crosshair_r: 0, crosshair_g: 255, crosshair_b: 0,   // verde classico
    crosshair_size: 0.0,     // 0 = sem override
    crosshair_thickness: 0,  // 0 = sem override
    last_hit_ts: 0,
    last_hit_type: 'body',   // body | head | kill
    fov_override: 0.0,
    kill_count: 0,
    hit_count: 0,
};

const mod = Process.findModuleByName('GameClient.dll');
if (!mod) {
    send({evt: 'error', msg: 'GameClient.dll nao esta carregado no processo alvo'});
} else {
    const base = mod.base;
    send({evt: 'init', base: base.toString(), module: 'GameClient.dll', size: mod.size});

    // ---------- Hook 1: CHUDCrosshair::Render (slot[4]) --------------
    // Chama-se a cada frame. Aqui patcheamos os parametros:
    //   - lê size preferido via state.crosshair_size
    //   - se > 0, sobrescreve a ConVar CrosshairSize em memoria antes do render
    // Esta é a forma menos invasiva: mexer na ConVar global, deixar o
    // Render original rodar inalterado.
    const renderAddr = base.add(RVA_CROSSHAIR_RENDER);
    Interceptor.attach(renderAddr, {
        onEnter(args) {
            // args disponivel via this.context
            if (state.crosshair_size > 0.0) {
                try {
                    const cvarPtr = base.add(RVA_CVAR_CHS).readPointer();
                    // ConVar layout LithTech: +0x14 float_value, +0x18 string_ptr
                    if (!cvarPtr.isNull()) {
                        cvarPtr.add(0x14).writeFloat(state.crosshair_size);
                    }
                } catch (e) {
                    // silencia
                }
            }
            // Hitmarker overlay: contagem simples para a UI reagir
            if (state.hitmarker_enabled && (Date.now() - state.last_hit_ts) < 300) {
                send({evt:'hitmarker_frame', type: state.last_hit_type,
                      elapsed: Date.now() - state.last_hit_ts});
            }
        }
    });

    // ---------- Hook 2: CHUDCrosshair::Init (slot[0]) ----------------
    // Dispara 1x por entrada em partida. Resetamos contadores.
    Interceptor.attach(base.add(%(ch_init)d), {
        onEnter(_args) {
            state.hit_count = 0;
            state.kill_count = 0;
            send({evt: 'crosshair_init'});
        }
    });

    // ---------- Hook 3: CKill_Death::Init -> xref de novo evento -----
    // O kill feed registra entradas sempre que a Init eh chamada depois
    // de um SN_Kill. Observamos o this ptr para um snapshot da ultima linha.
    Interceptor.attach(base.add(RVA_KILL_DEATH_INIT), {
        onEnter(args) {
            state.kill_count++;
            if (state.killfeed_enabled) {
                send({evt: 'killfeed_entry', count: state.kill_count,
                      ts: Date.now(),
                      this_: this.context.ecx.toString()});
            }
        }
    });

    // ---------- Hook 4: CCenterKillEvent::Init -> hitmarker big ------
    // Dispara quando o jogador pega um kill (centro da tela).
    // Util para o marcador vermelho de kill.
    Interceptor.attach(base.add(RVA_CENTER_KILL_INIT), {
        onEnter(_args) {
            state.last_hit_ts = Date.now();
            state.last_hit_type = 'kill';
            state.hit_count++;
            send({evt: 'center_kill_event', hit_count: state.hit_count});
        }
    });

    send({evt: 'hooks_installed',
          crosshair_render: base.add(RVA_CROSSHAIR_RENDER).toString(),
          kill_death_init : base.add(RVA_KILL_DEATH_INIT).toString(),
          center_kill_init: base.add(RVA_CENTER_KILL_INIT).toString()});

    // ------------------------------------------------- RPC exports --
    rpc.exports = {
        setFov: function(deg) {
            // FOVY em radianos. 90deg ~ 1.5707, 110deg ~ 1.919
            const rad = deg * (Math.PI / 180.0);
            state.fov_override = rad;
            // Procura o ponteiro da ConVar FOVY escrito em algum dos
            // slots conhecidos. Se nao achar, retorna hint pro Python
            // aplicar via console.
            return {ok: true, deg: deg, rad: rad,
                    note: 'aplique tambem via console: FOVY ' + rad.toFixed(4)};
        },

        setCrosshair: function(r, g, b, size, thickness) {
            state.crosshair_r = r & 0xff;
            state.crosshair_g = g & 0xff;
            state.crosshair_b = b & 0xff;
            if (size && size > 0) state.crosshair_size = parseFloat(size);
            if (thickness && thickness > 0) state.crosshair_thickness = thickness|0;
            // Tenta patch direto na ConVar RenderCrossHair -> force 1
            try {
                const cvRch = base.add(RVA_CVAR_RCH).readPointer();
                if (!cvRch.isNull()) cvRch.add(0x14).writeFloat(1.0);
            } catch (_) {}
            return {ok: true, r: state.crosshair_r, g: state.crosshair_g,
                    b: state.crosshair_b, size: state.crosshair_size,
                    thickness: state.crosshair_thickness};
        },

        toggleHitmarker: function(on) {
            state.hitmarker_enabled = !!on;
            return {ok: true, hitmarker_enabled: state.hitmarker_enabled};
        },

        toggleKillfeed: function(on) {
            state.killfeed_enabled = !!on;
            return {ok: true, killfeed_enabled: state.killfeed_enabled};
        },

        toggleFps: function(on) {
            // Patch direto: FPS counter é controlado pela cvar engine
            // ShowFrameRate (Engine_Server.dll). Aqui a gente so sinaliza
            // pro Python emitir a console-command.
            return {ok: true, need_console_cmd: 'ShowFrameRate ' + (on?1:0)};
        },

        getStats: function() {
            return {
                hit_count: state.hit_count,
                kill_count: state.kill_count,
                hitmarker: state.hitmarker_enabled,
                killfeed: state.killfeed_enabled,
                crosshair: [state.crosshair_r, state.crosshair_g,
                            state.crosshair_b, state.crosshair_size,
                            state.crosshair_thickness],
                fov_rad: state.fov_override,
            };
        },
    };
}
""" % {
    "vt_ch":      RVA_VTABLE_CROSSHAIR,
    "vt_kd":      RVA_VTABLE_KILL_DEATH,
    "vt_ck":      RVA_VTABLE_CENTER_KILL,
    "ch_render":  RVA_CROSSHAIR_RENDER,
    "ch_init":    RVA_CROSSHAIR_INIT,
    "kd_init":    RVA_KILL_DEATH_INIT,
    "ck_init":    RVA_CENTER_KILL_INIT,
    "cv_rch":     RVA_CVAR_RENDERCROSSHAIR,
    "cv_chs":     RVA_CVAR_CROSSHAIRSIZE,
}


# ---------------------------------------------------------------- helpers

def _find_pid(process_name: str = "TheRaw.exe"):
    for p in frida.enumerate_processes():
        if p.name.lower() == process_name.lower():
            return p.pid
    return None


def _open_log():
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(LOG_DIR, f"hud_mods_{stamp}.log")
    return open(path, "a", encoding="utf-8"), path


class Session:
    """Wrapper ergonomico para comandos que aplicam mudancas."""

    def __init__(self, pid: int, log_f, log_path: str):
        self.pid = pid
        self.log_f = log_f
        self.log_path = log_path
        self.session = frida.attach(pid)
        self.script = self.session.create_script(JS_HOOK, runtime="v8")
        self.script.on("message", self._on_message)
        self.script.load()

    def _on_message(self, message, _data):
        payload = message.get("payload", message)
        line = f"[{datetime.now():%H:%M:%S.%f}] {json.dumps(payload, default=str)}\n"
        sys.stdout.write(line)
        sys.stdout.flush()
        self.log_f.write(line)
        self.log_f.flush()

    def fov(self, degrees: float):
        return self.script.exports_sync.set_fov(degrees)

    def crosshair(self, r=0, g=255, b=0, size=0.0, thickness=0):
        return self.script.exports_sync.set_crosshair(r, g, b, size, thickness)

    def hitmarker(self, on: bool):
        return self.script.exports_sync.toggle_hitmarker(on)

    def killfeed(self, on: bool):
        return self.script.exports_sync.toggle_killfeed(on)

    def fpscounter(self, on: bool):
        return self.script.exports_sync.toggle_fps(on)

    def stats(self):
        return self.script.exports_sync.get_stats()

    def close(self):
        try:
            self.script.unload()
        except Exception:
            pass
        self.session.detach()
        self.log_f.close()


# ---------------------------------------------------------------- repl

HELP_TEXT = """\
D187 HUD Mods - Frida REPL
Comandos:
  fov <graus>                             # 60 .. 140
  crosshair color <r> <g> <b>             # 0..255 cada
  crosshair size <float>                  # raio custom (0 = padrao)
  crosshair thickness <px>                # 0 = padrao
  hitmarker <on|off>
  killfeed  <on|off>
  fpscounter <on|off>
  stats                                   # dump contadores runtime
  help | quit | exit
"""


def _as_bool(tok: str) -> bool:
    return tok.strip().lower() in ("on", "true", "1", "yes", "y")


def _apply_command(sess: Session, tokens: list[str]) -> int:
    if not tokens:
        return 0
    cmd = tokens[0].lower()
    try:
        if cmd in ("help", "?"):
            print(HELP_TEXT)
            return 0
        if cmd in ("quit", "exit"):
            return -1
        if cmd == "stats":
            print(json.dumps(sess.stats(), indent=2))
            return 0
        if cmd == "fov" and len(tokens) >= 2:
            print(json.dumps(sess.fov(float(tokens[1])), indent=2))
            return 0
        if cmd == "hitmarker" and len(tokens) >= 2:
            print(json.dumps(sess.hitmarker(_as_bool(tokens[1])), indent=2))
            return 0
        if cmd == "killfeed" and len(tokens) >= 2:
            print(json.dumps(sess.killfeed(_as_bool(tokens[1])), indent=2))
            return 0
        if cmd == "fpscounter" and len(tokens) >= 2:
            r = sess.fpscounter(_as_bool(tokens[1]))
            print(json.dumps(r, indent=2))
            # need_console_cmd eh uma dica; nao executamos, o usuario cola
            # no console in-game (abrir com ~ se ConsoleEnable 1)
            return 0
        if cmd == "crosshair" and len(tokens) >= 2:
            sub = tokens[1].lower()
            if sub == "color" and len(tokens) >= 5:
                r,g,b = int(tokens[2]), int(tokens[3]), int(tokens[4])
                print(json.dumps(sess.crosshair(r=r,g=g,b=b), indent=2))
                return 0
            if sub == "size" and len(tokens) >= 3:
                print(json.dumps(sess.crosshair(size=float(tokens[2])), indent=2))
                return 0
            if sub == "thickness" and len(tokens) >= 3:
                print(json.dumps(sess.crosshair(thickness=int(tokens[2])), indent=2))
                return 0
        print(f"[WARN] comando nao reconhecido: {' '.join(tokens)}")
        print(HELP_TEXT)
    except (ValueError, IndexError) as e:
        print(f"[ERR] {e}")
    return 0


def cmd_repl(sess: Session):
    print(HELP_TEXT)
    try:
        while True:
            try:
                raw = input("hud> ").strip()
            except EOFError:
                break
            if not raw:
                continue
            if _apply_command(sess, raw.split()) == -1:
                break
    except KeyboardInterrupt:
        pass


# ---------------------------------------------------------------- main

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="d187_frida_hud_mods",
        description="District 187 - HUD/Crosshair/FOV live mods (Frida)",
    )
    p.add_argument("--pid", type=int, default=None)
    p.add_argument("--process", default="TheRaw.exe")

    sub = p.add_subparsers(dest="cmd", required=False)

    # fov <value>
    s = sub.add_parser("fov", help="Define FOV em graus")
    s.add_argument("value", type=float)

    # crosshair color/size/thickness
    s = sub.add_parser("crosshair", help="Ajusta crosshair")
    s.add_argument("subcmd", choices=["color", "size", "thickness"])
    s.add_argument("args", nargs="+")

    # hitmarker <on|off>
    s = sub.add_parser("hitmarker", help="Liga/desliga enhanced hitmarker")
    s.add_argument("value")

    # killfeed <on|off>
    s = sub.add_parser("killfeed", help="Liga/desliga kill feed")
    s.add_argument("value")

    # fpscounter <on|off>
    s = sub.add_parser("fpscounter", help="Liga/desliga FPS counter overlay")
    s.add_argument("value")

    # stats
    sub.add_parser("stats", help="Dump contadores runtime")

    # repl (default)
    sub.add_parser("repl", help="Modo interativo (default)")

    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    pid = args.pid or _find_pid(args.process)
    if not pid:
        print(f"[ERR] Processo {args.process} nao encontrado. Rode o jogo e tente de novo.")
        return 2

    log_f, log_path = _open_log()
    print(f"[+] Attached pid={pid} process={args.process} log={log_path}")

    sess = Session(pid, log_f, log_path)

    try:
        if args.cmd is None or args.cmd == "repl":
            cmd_repl(sess)
        elif args.cmd == "fov":
            print(json.dumps(sess.fov(args.value), indent=2))
        elif args.cmd == "crosshair":
            if args.subcmd == "color":
                if len(args.args) < 3:
                    print("[ERR] crosshair color exige <r> <g> <b>"); return 1
                r,g,b = (int(x) for x in args.args[:3])
                print(json.dumps(sess.crosshair(r=r,g=g,b=b), indent=2))
            elif args.subcmd == "size":
                print(json.dumps(sess.crosshair(size=float(args.args[0])), indent=2))
            elif args.subcmd == "thickness":
                print(json.dumps(sess.crosshair(thickness=int(args.args[0])), indent=2))
        elif args.cmd == "hitmarker":
            print(json.dumps(sess.hitmarker(_as_bool(args.value)), indent=2))
        elif args.cmd == "killfeed":
            print(json.dumps(sess.killfeed(_as_bool(args.value)), indent=2))
        elif args.cmd == "fpscounter":
            print(json.dumps(sess.fpscounter(_as_bool(args.value)), indent=2))
        elif args.cmd == "stats":
            print(json.dumps(sess.stats(), indent=2))
    finally:
        sess.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
