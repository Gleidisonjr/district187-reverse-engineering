#!/usr/bin/env python3
"""District 187 — Combat Audio Runtime Hook (Frida).

Objetivo:
    Durante combate real (gatilho pressionado), nem sempre o callback de animacao
    `CPlayerWeaponPV::ModelKey @ GameClient.dll + 0x10221D60` dispara
    `CClientSoundMgr::PlaySoundEvent @ GameClient.dll + 0x10019CB0` com o nome
    de evento FMOD correto (ex.: "[MainWeapon][AK47][6][-1]"). Resultado: tiros
    silenciosos mesmo com `TotalSound.fev` + `MainWeapon.fsb` carregados.

Este script Frida (x86 thiscall) faz 3 coisas:
    1. Instala um Interceptor em `0x10221D60` (ModelKey callback) e em
       `0x10019CB0` (PlaySoundEvent) para logar TODO disparo que o cliente ja
       tenta tocar, com nome de evento + handle FMOD retornado.
    2. Instala um Interceptor em `0x10019210` (parser de tokens FireSound) para
       capturar o token-string bruto lido do `TheRaw.Gamdb00p` imediatamente
       antes do dispatch.
    3. Expoe um `rpc.exports.fire(weapon_tag, key=6, mode=-1)` que injeta
       chamada sintetica a `PlaySoundEvent` na main thread usando o
       `g_pClientSoundMgr` em `GameClient.dll + 0x515A4C` — util para forcar
       audio de tiro mesmo sem apertar o gatilho (debug de bank + CSV).

Entrada esperada:
    TheRaw.exe ja em execucao (de preferencia dentro de uma partida), com
    Game\\FMOD\\Data\\TotalSound.fev + MainWeapon.fsb extraidos via
    `scripts/extract_fmod_runtime.py`.

Uso:
    # modo attach + hooks passivos (logar o que o jogo tenta tocar)
    python scripts/d187_frida_combat_audio.py attach

    # attach, hooks, e depois injetar um tiro de AK47 Gold (6 = Fire)
    python scripts/d187_frida_combat_audio.py fire --weapon AK47

    # alternativa: carregar direto com o CLI do Frida
    frida -p <PID> -l scripts/d187_frida_combat_audio.py --runtime=v8

Saida:
    Linhas JSONL em stdout + arquivo
    `targets/district-187/traffic/combat_audio_<timestamp>.log`.

Convencao de chamada (confirmada via live run `20261130-091054-e2e`,
ver scripts/d187_autotest.py L719):
    `PlaySoundEvent` e `__thiscall` (x86): `this` em ECX, argumentos empilhados
    na ordem (const char* eventName, int unk0 = 0, int unk1 = -1). Retorna
    `FMOD::Event*` como `pointer`. Em NativeFunction do Frida isso vira:
        new NativeFunction(playEvAddr,
                           'pointer',
                           ['pointer','pointer','int','int'],
                           'thiscall')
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

# Offsets validados em GameClient.dll (versao client-rebirth) ----------------
# PlaySoundEvent (CClientSoundMgr::PlaySoundEvent): confirma em
#   notes/d187-fmod-sound-event-runtime-architecture.md
# Global g_pClientSoundMgr em 0x515A4C (ver scripts/d187_autotest.py L726)
# ModelKey callback (CPlayerWeaponPV): 0x10221D60 (idem)
# Token parser ([MainWeapon][...][key][-1]): 0x10019210
OFFSET_PLAY_SOUND_EVENT = 0x19CB0
OFFSET_SOUND_EVENT_PARSER = 0x19210
OFFSET_WEAPONPV_MODELKEY = 0x221D60
OFFSET_G_SOUNDMGR_PTR = 0x515A4C

# Mapeamento weaponID (base, sem sufixo Gold/Camo) -> nome FMOD -----------
# Fonte: cross-ref de `TheRaw.Gamdb00p` extraida em
#   targets/district-187/data/gamdb_ballistics_and_modes.json
# As skins premium (Gold, Camo) usam o MESMO FireSound base pois
# compartilham o atributo `Weapon.Base.FireSound` no DB. Ex: AK47 Gold
# (ItemGroup 1120007) herda `[MainWeapon][AK47][6][-1]` de AK47 base
# (ItemGroup 1120006).
WEAPON_ID_TO_FMOD = {
    # Rifles (AR)
    1120006: ("AK47",     "MainWeapon"),  # AK47 base
    1120007: ("AK47",     "MainWeapon"),  # AK47 Gold
    1110099: ("XM177",    "MainWeapon"),  # XM177-EX (default police)
    1110036: ("M4A1",     "MainWeapon"),  # M4A1 Gold
    1110035: ("M4A1",     "MainWeapon"),  # M4A1 base
    # SMG
    1130001: ("MP5",      "MainWeapon"),
    1130010: ("UMP45",    "MainWeapon"),
    # Shotgun
    1140001: ("M870",     "MainWeapon"),
    1140012: ("SPAS12",   "MainWeapon"),
    # Sniper
    1150001: ("AWM",      "MainWeapon"),  # Arctic Warfare Magnum
    1150003: ("DSR1",     "MainWeapon"),
    # Pistol (SubWeapon category)
    1160001: ("Glock18",  "SubWeapon"),
    1160004: ("Desert",   "SubWeapon"),   # Desert Eagle
}

# Chaves de evento (MainWeapon.csv) ------------------------------------------
# Event, Index, key (3a coluna e o token no colchete [N])
KEY_SELECT = 4
KEY_CLIP_CHANGE = 1   # reload
KEY_CLIP_FIX = 2
KEY_BOLT_PULL = 3
KEY_FIRE = 6
KEY_SILENCED_FIRE = 8


JS_HOOK = r"""
'use strict';

const OFFSET_PLAY_SOUND_EVENT = %(playsound)d;
const OFFSET_SOUND_EVENT_PARSER = %(parser)d;
const OFFSET_WEAPONPV_MODELKEY = %(modelkey)d;
const OFFSET_G_SOUNDMGR_PTR = %(sndmgr)d;

const mod = Process.findModuleByName('GameClient.dll');
if (!mod) {
    send({evt: 'error', msg: 'GameClient.dll nao esta carregado no processo alvo'});
} else {
    const base = mod.base;
    send({evt: 'init', base: base.toString(), module: 'GameClient.dll', size: mod.size});

    // NativeFunction para invocacao sintetica via rpc.fire --------------
    const playEv = new NativeFunction(
        base.add(OFFSET_PLAY_SOUND_EVENT),
        'pointer', ['pointer', 'pointer', 'int', 'int'], 'thiscall'
    );

    // 1) Hook passivo em PlaySoundEvent — captura TUDO que o cliente toca.
    Interceptor.attach(base.add(OFFSET_PLAY_SOUND_EVENT), {
        onEnter(args) {
            // thiscall: ECX = this, args[0] = const char* eventName,
            // args[1] = int p1, args[2] = int p2
            try { this.ev = args[0].readCString(); } catch (_) { this.ev = '<unreadable>'; }
            this.sndMgr = this.context.ecx;
            this.ts = Date.now();
        },
        onLeave(retval) {
            const handle = retval;
            const isHit = handle && !handle.isNull();
            send({
                evt: 'PlaySoundEvent',
                ts: this.ts,
                name: this.ev,
                this_: this.sndMgr.toString(),
                handle: handle.toString(),
                ok: isHit
            });
        }
    });

    // 2) Hook no parser de tokens FireSound — captura a string bruta lida
    //    do `TheRaw.Gamdb00p` antes de qualquer massagem interna.
    Interceptor.attach(base.add(OFFSET_SOUND_EVENT_PARSER), {
        onEnter(args) {
            try { this.raw = args[0].readCString(); } catch (_) { this.raw = null; }
            if (this.raw) {
                send({evt: 'SoundEventParser', raw: this.raw});
            }
        }
    });

    // 3) Hook no callback de ModelKey (animacao 1a pessoa) — mostra se o
    //    cliente esta chegando a emitir o evento via animacao.
    Interceptor.attach(base.add(OFFSET_WEAPONPV_MODELKEY), {
        onEnter(args) {
            // args[0] = ModelKey struct (string + hash + float)
            let keyStr = null;
            try { keyStr = args[0].readCString(); } catch (_) {}
            if (keyStr && keyStr.length < 64) {
                send({evt: 'WeaponPV_ModelKey', key: keyStr});
            }
        }
    });

    // RPC exportado — permite chamar PlaySoundEvent da main thread com
    // um evento FMOD arbitrario (ex.: "[MainWeapon][AK47][6][-1]").
    rpc.exports.playEvent = function(eventName) {
        const sndMgr = base.add(OFFSET_G_SOUNDMGR_PTR).readPointer();
        if (sndMgr.isNull()) {
            return {ok: false, err: 'g_pClientSoundMgr e NULL (carregue um mapa primeiro)'};
        }
        const evPtr = Memory.allocUtf8String(eventName);
        const handle = playEv(sndMgr, evPtr, 0, -1);
        return {
            ok: !handle.isNull(),
            event: eventName,
            handle: handle.toString(),
            sndMgr: sndMgr.toString()
        };
    };

    send({evt: 'hooks_installed', playsound: base.add(OFFSET_PLAY_SOUND_EVENT).toString(),
          parser: base.add(OFFSET_SOUND_EVENT_PARSER).toString(),
          modelkey: base.add(OFFSET_WEAPONPV_MODELKEY).toString()});
}
""" % {
    "playsound": OFFSET_PLAY_SOUND_EVENT,
    "parser": OFFSET_SOUND_EVENT_PARSER,
    "modelkey": OFFSET_WEAPONPV_MODELKEY,
    "sndmgr": OFFSET_G_SOUNDMGR_PTR,
}


def _find_pid(process_name: str = "TheRaw.exe"):
    for p in frida.enumerate_processes():
        if p.name.lower() == process_name.lower():
            return p.pid
    return None


def _fmt_event(weapon_tag: str, key: int = KEY_FIRE, mode: int = -1,
               category: str = "MainWeapon", local: bool = True) -> str:
    """Produz "[MainWeapon][AK47][6][-1]" (ou sufixo _Local se desejado)."""
    # Nota: o sufixo `_Local` eh anexado DENTRO de PlaySoundEvent (0x10019DDA)
    # para audio em 1a pessoa — nao incluimos aqui, igual ao formato do
    # `TheRaw.Gamdb00p`.
    _ = local
    return f"[{category}][{weapon_tag}][{key}][{mode}]"


def _open_log():
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(LOG_DIR, f"combat_audio_{stamp}.log")
    return open(path, "a", encoding="utf-8"), path


def cmd_attach(args):
    pid = args.pid or _find_pid(args.process)
    if not pid:
        print(f"[ERR] Processo {args.process} nao encontrado. Rode o jogo e tente de novo.")
        return 2

    log_f, log_path = _open_log()
    print(f"[+] Attached pid={pid} process={args.process} log={log_path}")

    session = frida.attach(pid)
    script = session.create_script(JS_HOOK, runtime="v8")

    def on_message(message, _data):
        payload = message.get("payload", message)
        line = f"[{datetime.now():%H:%M:%S.%f}] {json.dumps(payload, default=str)}\n"
        sys.stdout.write(line)
        sys.stdout.flush()
        log_f.write(line)
        log_f.flush()

    script.on("message", on_message)
    script.load()

    if args.fire:
        # tempo p/ o jogador estar em partida
        print(f"[~] Aguardando {args.delay}s antes de injetar o tiro sintetico...")
        time.sleep(args.delay)
        ev = _fmt_event(args.weapon, key=args.key, mode=args.mode)
        print(f"[+] Chamando playEvent('{ev}') via rpc...")
        result = script.exports_sync.play_event(ev)
        print(f"[+] rpc result: {json.dumps(result, default=str)}")
        log_f.write(json.dumps({"rpc_fire": ev, "result": result}, default=str) + "\n")

    try:
        print("[*] Observando eventos. Ctrl+C para sair.")
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\n[+] Encerrando.")
    finally:
        try:
            script.unload()
        except Exception:
            pass
        session.detach()
        log_f.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="District 187 — Combat Audio Runtime Hook (Frida)")
    sub = p.add_subparsers(dest="cmd", required=False)

    attach = sub.add_parser("attach", help="Attach ao TheRaw.exe e logar eventos FMOD.")
    attach.add_argument("--pid", type=int, default=None)
    attach.add_argument("--process", default="TheRaw.exe")
    attach.add_argument("--fire", action="store_true",
                        help="Injetar PlaySoundEvent sintetico apos o delay.")
    attach.add_argument("--weapon", default="AK47", help="Tag FMOD (AK47, M4A1, XM177, AWM, ...)")
    attach.add_argument("--key", type=int, default=KEY_FIRE,
                        help=f"Chave do evento (Fire=6, Select=4, Reload=1). default={KEY_FIRE}")
    attach.add_argument("--mode", type=int, default=-1, help="Token 3 do evento. default=-1")
    attach.add_argument("--delay", type=float, default=15.0,
                        help="Segundos de espera antes do rpc.fire (para entrar no mapa).")

    fire = sub.add_parser("fire", help="Atalho: attach + --fire.")
    fire.add_argument("--pid", type=int, default=None)
    fire.add_argument("--process", default="TheRaw.exe")
    fire.add_argument("--weapon", default="AK47")
    fire.add_argument("--key", type=int, default=KEY_FIRE)
    fire.add_argument("--mode", type=int, default=-1)
    fire.add_argument("--delay", type=float, default=15.0)
    fire.set_defaults(fire=True)

    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd in (None, "attach", "fire"):
        # 'fire' injeta o atributo fire=True via set_defaults
        if not getattr(args, "cmd", None):
            args.cmd = "attach"
        if not hasattr(args, "fire"):
            args.fire = False
        return cmd_attach(args)
    parser.print_help()
    return 1


# ---- Frida CLI entrypoint (frida -l script.py) -----------------------------
# Quando carregado via `frida -p <pid> -l script.py`, o host espera encontrar
# uma string `_frida_source` ou que o ficheiro contenha JS. Nao e o caso aqui.
# Para o fluxo via Frida CLI, o usuario deve usar o modulo python padrao:
#   python scripts/d187_frida_combat_audio.py attach
# que ja faz frida.attach() internamente.

if __name__ == "__main__":
    sys.exit(main())
