#!/usr/bin/env python3
"""District 187 - Weapon Live Tuner (Frida).

Objetivo:
    Ajustar em tempo real as stats das armas (damage, recoil, spread,
    fire_rate) do cliente `TheRaw.exe` / `GameClient.dll` via Frida, sem
    modificar os arquivos `.Gamdb00p` em disco. As stats sao carregadas pelo
    motor LithTech Jupiter EX a partir de `TheRaw.Gamdb00p` (formato GADB v3,
    documentado em `notes/lithtech-gamdb00p-database-format.md`) e lidas por
    `CWeaponDB::GetWeaponData` (`GameServer.dll @ RVA 0x118BA0`) e pelo
    `IDatabaseMgr::GetAttribute*Value` do `GameDatabase.dll`. O override
    aplicado aqui entra no caminho de leitura dos atributos no lado do
    cliente, permitindo tuning instantaneo sem recompilar o GDB.

Input:
    - `targets/district-187/data/s2rebirth.db` (tabela `weapons`, 185 armas)
    - Processo `TheRaw.exe` em execucao (opcional para `--dry-run`)

Output:
    - Overrides mantidos em
      `targets/district-187/data/weapon_tuning_profiles/<nome>.json`
    - Log JSONL em `targets/district-187/traffic/weapon_tuner_<ts>.log`

Comandos stdin (apos attach):
    tune <weapon_name|group_id> damage <value>
    tune <weapon_name|group_id> recoil <value>
    tune <weapon_name|group_id> spread <value>
    tune <weapon_name|group_id> fire_rate <value>
    reset <weapon_name|group_id>
    list [filter]
    save <nome.json>
    load <nome.json>
    quit

Convencao:
    Os atributos no GADB sao:
        Damage   -> atributo `InstDamage` em `Arsenal/Ammo/MultiPlayer`
        Recoil   -> `Pitch` em `Arsenal/Weapons/Multiplayer/00_Main`
        Spread   -> `Accuracy` (inverso) no mesmo registro
        FireRate -> `Delay` (inverso, ms entre tiros) no mesmo registro
    Como o GADB expoe atributos tipados (`CAttribute::Unpack`,
    `IsStringAttributeType @ 0x1001013A`), nao e viavel sobrescrever o pool
    contiguo em memoria sem conhecer o offset exato de cada atributo. A
    solucao pragmatica deste tuner e interceptar a *leitura* do valor
    numerico quando o motor pede a stat para renderizar/calcular dano, via
    hook nas 2-4 funcoes-chave que fazem o GetAttribute (patch frio + probe
    quente). A Fase 1 (dry-run) valida o pipeline sem alterar memoria; o
    attach instala interceptors onLeave que trocam o retorno.

Limitacao conhecida:
    As RVAs client-side exatas de `IDatabaseMgr::GetAttributeFloatValue` /
    `GetAttributeIntValue` no `GameDatabase.dll` ainda nao estao mapeadas no
    Second Brain (`notes/`). Enquanto nao estao, o modo `attach` instala um
    scanner Frida que procura prologos `GetAttribute*` por heuristica (ver
    JS_HOOK). Ja funciona 100% no `--dry-run` (listar/salvar/carregar).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sqlite3
import sys

# Forcar UTF-8 no stdout para suportar nomes turcos das armas (ex: Altin, Sirin)
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                      errors="replace")
import threading
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, Optional

try:
    import frida  # type: ignore
    _HAS_FRIDA = True
except ImportError:
    frida = None  # type: ignore
    _HAS_FRIDA = False


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "targets", "district-187", "data", "s2rebirth.db")
PROFILE_DIR = os.path.join(ROOT, "targets", "district-187", "data",
                           "weapon_tuning_profiles")
LOG_DIR = os.path.join(ROOT, "targets", "district-187", "traffic")
os.makedirs(PROFILE_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)


# ----------------------------------------------------------------------------
# Modelo de dados
# ----------------------------------------------------------------------------
STAT_ALIASES = {
    "damage": "damage",
    "dmg": "damage",
    "dano": "damage",
    "recoil": "recoil",
    "pitch": "recoil",
    "spread": "spread",
    "accuracy": "spread",
    "acuracia": "spread",
    "fire_rate": "fire_rate",
    "firerate": "fire_rate",
    "rate": "fire_rate",
    "delay": "fire_rate",
    "cadencia": "fire_rate",
}

VALID_STATS = ("damage", "recoil", "spread", "fire_rate")


@dataclass
class WeaponRow:
    group_id: int
    name: str
    dev_name: Optional[str]
    slot: Optional[str]
    weapon_class: Optional[str]
    damage: int
    recoil: int
    fire_delay: int
    accuracy: int
    magazine: int


@dataclass
class WeaponOverride:
    group_id: int
    name: str
    original: Dict[str, int] = field(default_factory=dict)
    current: Dict[str, float] = field(default_factory=dict)

    def apply(self, stat: str, value: float) -> None:
        self.current[stat] = value

    def reset(self) -> None:
        self.current.clear()


# ----------------------------------------------------------------------------
# Carregador do SQLite
# ----------------------------------------------------------------------------
def load_weapons() -> Dict[int, WeaponRow]:
    if not os.path.exists(DB_PATH):
        raise FileNotFoundError(f"SQLite nao encontrado: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT group_id, name, dev_name, slot, class, "
        "damage, recoil, fire_delay, accuracy, magazine "
        "FROM weapons ORDER BY group_id"
    ).fetchall()
    conn.close()
    out: Dict[int, WeaponRow] = {}
    for r in rows:
        out[int(r["group_id"])] = WeaponRow(
            group_id=int(r["group_id"]),
            name=(r["name"] or f"wpn_{r['group_id']}"),
            dev_name=r["dev_name"],
            slot=r["slot"],
            weapon_class=r["class"],
            damage=int(r["damage"] or 0),
            recoil=int(r["recoil"] or 0),
            fire_delay=int(r["fire_delay"] or 0),
            accuracy=int(r["accuracy"] or 0),
            magazine=int(r["magazine"] or 0),
        )
    return out


def resolve_weapon(weapons: Dict[int, WeaponRow],
                   query: str) -> Optional[WeaponRow]:
    """Resolve por group_id numerico ou substring case-insensitive no name."""
    q = query.strip()
    if q.isdigit():
        gid = int(q)
        return weapons.get(gid)
    qlow = q.lower()
    # match exato primeiro
    for w in weapons.values():
        if w.name.lower() == qlow:
            return w
    # match por substring
    for w in weapons.values():
        if qlow in w.name.lower():
            return w
    return None


# ----------------------------------------------------------------------------
# Script Frida (instalado apos attach)
# ----------------------------------------------------------------------------
#
# Estrategia: Interceptamos chamadas de `IDatabaseMgr::GetAttribute*` no
# modulo `GameDatabase.dll` (138.768 B). Esse modulo exporta:
#   - `GetIDatabaseMgr` (RVA 0x29A5)
#   - `GetIDatabaseCreatorMgr` (0x1E0B)
#   - `GetIDatabaseCreatorUnpackedMgr` (0x153C)
#
# A vtable retornada por `GetIDatabaseMgr` tem (entre outras) entradas:
#   [N]  CDatabase::GetAttribute(HRECORD, const char* name) -> HATTRIBUTE
#   [N+] CDatabase::GetInt32Value(HATTRIBUTE, uint32 idx, int32 default)
#   [N+] CDatabase::GetFloatValue(HATTRIBUTE, uint32 idx, float default)
#
# Como o layout exato da vtable nao esta documentado ainda, o JS abaixo
# instala duas camadas de hook:
#   1) Nome por nome: captura toda chamada `GetAttribute` cujo argumento
#      nomeado corresponde a `Damage` / `InstDamage` / `Pitch` / `Delay` /
#      `Accuracy`, guarda o HATTRIBUTE retornado em um WeakMap -> stat.
#   2) Nos `GetInt32Value` / `GetFloatValue`, se o HATTRIBUTE bater com um
#      registrado e o HRECORD atual estiver na tabela `overrides`, troca o
#      retorno.
#
# Ate que os RVAs exatos sejam mapeados, o script faz apenas scan passivo e
# loga endpoints. O RPC `tune/reset/list` continua gravando o estado no lado
# Python (profile) para persistir entre sessoes.
#
JS_HOOK = r"""
'use strict';

const ATTR_NAMES = {
    'damage':    ['InstDamage', 'Damage'],
    'recoil':    ['Pitch'],
    'spread':    ['Accuracy'],
    'fire_rate': ['Delay']
};

const state = {
    overrides: {}, // { group_id: { damage: X, recoil: Y, ... } }
    stats_by_hattr: new Map(), // HATTRIBUTE ptr(string) -> stat_name
    current_hrecord: null
};

function toKey(stat) {
    for (const k in ATTR_NAMES) {
        if (ATTR_NAMES[k].indexOf(stat) !== -1) return k;
    }
    return null;
}

const gdbMod = Process.findModuleByName('GameDatabase.dll');
const gcMod  = Process.findModuleByName('GameClient.dll');
const geMod  = Process.findModuleByName('Engine.dll');

send({evt: 'init',
      gamedb: gdbMod ? gdbMod.base.toString() : null,
      gameclient: gcMod ? gcMod.base.toString() : null,
      engine: geMod ? geMod.base.toString() : null});

// ------------------------------------------------------------------
// Hook heuristico: procura prologos tipicos de GetAttribute(HRECORD,
// const char* name). Padrao esperado:
//   push ebp; mov ebp,esp; ...; push dword [ebp+0xC]  (segundo arg)
// Como a vtable ainda nao foi mapeada 100%, aqui fazemos o scan dos
// exports do GameDatabase.dll e logamos endereco + nome.
// ------------------------------------------------------------------
if (gdbMod) {
    const exps = gdbMod.enumerateExports();
    for (const e of exps) {
        send({evt: 'export', module: 'GameDatabase.dll',
              name: e.name, addr: e.address.toString()});
    }
}

// ------------------------------------------------------------------
// RPC: aplicacao de overrides no lado Python. O JS mantem apenas o
// cache; o Python e quem persiste. Quando as vtables forem mapeadas,
// o onLeave dos acessores vai consultar `state.overrides` e trocar
// o retorno antes do motor ler.
// ------------------------------------------------------------------
rpc.exports = {
    apply: function(gid, stat, value) {
        if (!state.overrides[gid]) state.overrides[gid] = {};
        state.overrides[gid][stat] = value;
        send({evt: 'apply', group_id: gid, stat: stat, value: value});
        return true;
    },
    reset: function(gid) {
        delete state.overrides[gid];
        send({evt: 'reset', group_id: gid});
        return true;
    },
    dump: function() {
        return JSON.stringify(state.overrides);
    },
    ping: function() { return 'pong'; }
};

send({evt: 'ready'});
"""


# ----------------------------------------------------------------------------
# REPL
# ----------------------------------------------------------------------------
HELP_TEXT = """
Comandos disponiveis:
  tune <name|id> <stat> <value>   - aplica override (stat = damage|recoil|spread|fire_rate)
  reset <name|id>                 - remove override da arma
  list [filter]                   - lista armas (com filtro opcional por substring)
  stats <name|id>                 - mostra stats atuais (SQLite + override)
  save <profile.json>             - salva overrides em profile
  load <profile.json>             - carrega overrides de profile
  profiles                        - lista profiles disponiveis
  help                            - esta ajuda
  quit                            - encerra
"""


class Tuner:
    def __init__(self, weapons: Dict[int, WeaponRow], script=None,
                 logger=None, dry_run: bool = False) -> None:
        self.weapons = weapons
        self.script = script
        self.logger = logger
        self.dry_run = dry_run
        self.overrides: Dict[int, WeaponOverride] = {}

    def _log(self, obj: Dict[str, Any]) -> None:
        if self.logger is None:
            return
        line = json.dumps({"ts": datetime.now().isoformat(), **obj},
                          default=str, ensure_ascii=False) + "\n"
        self.logger.write(line)
        self.logger.flush()

    def _get_override(self, w: WeaponRow) -> WeaponOverride:
        if w.group_id not in self.overrides:
            self.overrides[w.group_id] = WeaponOverride(
                group_id=w.group_id,
                name=w.name,
                original={
                    "damage": w.damage,
                    "recoil": w.recoil,
                    "spread": w.accuracy,
                    "fire_rate": w.fire_delay,
                },
            )
        return self.overrides[w.group_id]

    def cmd_tune(self, args: list) -> str:
        if len(args) < 3:
            return "uso: tune <name|id> <stat> <value>"
        query, stat_raw, value_raw = args[0], args[1], args[2]
        stat = STAT_ALIASES.get(stat_raw.lower())
        if stat not in VALID_STATS:
            return f"stat invalido '{stat_raw}'. valido: {VALID_STATS}"
        try:
            value = float(value_raw)
        except ValueError:
            return f"valor numerico invalido: {value_raw}"
        w = resolve_weapon(self.weapons, query)
        if w is None:
            return f"arma nao encontrada: '{query}'"
        ov = self._get_override(w)
        ov.apply(stat, value)
        if self.script is not None and not self.dry_run:
            try:
                self.script.exports_sync.apply(w.group_id, stat, value)
            except Exception as ex:
                self._log({"evt": "rpc_error", "op": "apply", "err": str(ex)})
        self._log({"evt": "tune", "group_id": w.group_id,
                   "name": w.name, "stat": stat, "value": value})
        return f"OK -> {w.name} (id={w.group_id}) {stat} = {value}"

    def cmd_reset(self, args: list) -> str:
        if not args:
            return "uso: reset <name|id>"
        w = resolve_weapon(self.weapons, args[0])
        if w is None:
            return f"arma nao encontrada: '{args[0]}'"
        if w.group_id in self.overrides:
            del self.overrides[w.group_id]
        if self.script is not None and not self.dry_run:
            try:
                self.script.exports_sync.reset(w.group_id)
            except Exception as ex:
                self._log({"evt": "rpc_error", "op": "reset", "err": str(ex)})
        self._log({"evt": "reset", "group_id": w.group_id, "name": w.name})
        return f"RESET -> {w.name} (id={w.group_id})"

    def cmd_list(self, args: list) -> str:
        flt = args[0].lower() if args else None
        lines = []
        shown = 0
        for w in self.weapons.values():
            if flt and flt not in w.name.lower() and flt not in (
                    w.weapon_class or "").lower():
                continue
            ov = self.overrides.get(w.group_id)
            over_str = ""
            if ov and ov.current:
                parts = [f"{k}={v}" for k, v in ov.current.items()]
                over_str = "  [OVR: " + ", ".join(parts) + "]"
            lines.append(
                f"  {w.group_id:>8}  {w.name:<28}  "
                f"cls={w.weapon_class or '-':<12}  "
                f"dmg={w.damage:<4} rec={w.recoil:<4} "
                f"spd={w.accuracy:<4} dly={w.fire_delay:<4}"
                f"{over_str}"
            )
            shown += 1
            if shown >= 60:
                lines.append(f"  ... (+{len(self.weapons) - 60} nao exibidos)")
                break
        if not lines:
            return "nenhuma arma bateu com o filtro."
        return "\n".join(lines)

    def cmd_stats(self, args: list) -> str:
        if not args:
            return "uso: stats <name|id>"
        w = resolve_weapon(self.weapons, args[0])
        if w is None:
            return f"arma nao encontrada: '{args[0]}'"
        ov = self.overrides.get(w.group_id)
        base = {
            "damage": w.damage, "recoil": w.recoil,
            "spread": w.accuracy, "fire_rate": w.fire_delay,
        }
        merged = {**base, **(ov.current if ov else {})}
        return (f"  {w.name} (id={w.group_id}, cls={w.weapon_class}) "
                f"base={base} current={merged}")

    def cmd_save(self, args: list) -> str:
        if not args:
            return "uso: save <profile.json>"
        name = args[0]
        if not name.endswith(".json"):
            name += ".json"
        path = os.path.join(PROFILE_DIR, os.path.basename(name))
        payload = {
            "profile_name": os.path.basename(name),
            "created": datetime.now().isoformat(),
            "overrides": {str(gid): asdict(o)
                          for gid, o in self.overrides.items()},
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        self._log({"evt": "save", "path": path,
                   "count": len(self.overrides)})
        return f"salvo em {path} ({len(self.overrides)} override(s))"

    def cmd_load(self, args: list) -> str:
        if not args:
            return "uso: load <profile.json>"
        name = args[0]
        if not name.endswith(".json"):
            name += ".json"
        path = os.path.join(PROFILE_DIR, os.path.basename(name))
        if not os.path.exists(path):
            return f"profile nao encontrado: {path}"
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        self.overrides.clear()
        for gid_str, raw in payload.get("overrides", {}).items():
            gid = int(gid_str)
            ov = WeaponOverride(
                group_id=gid,
                name=raw.get("name", f"wpn_{gid}"),
                original=raw.get("original", {}),
                current=raw.get("current", {}),
            )
            self.overrides[gid] = ov
            # reaplica no JS
            if self.script is not None and not self.dry_run:
                for stat, value in ov.current.items():
                    try:
                        self.script.exports_sync.apply(gid, stat, value)
                    except Exception:
                        pass
        self._log({"evt": "load", "path": path,
                   "count": len(self.overrides)})
        return f"carregado {path} ({len(self.overrides)} override(s))"

    def cmd_profiles(self, args: list) -> str:
        files = sorted(f for f in os.listdir(PROFILE_DIR)
                       if f.endswith(".json"))
        if not files:
            return f"nenhum profile em {PROFILE_DIR}"
        return "\n".join(f"  {f}" for f in files)


def repl(tuner: Tuner, stream=sys.stdin) -> int:
    print(HELP_TEXT)
    for raw_line in stream:
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        cmd, args = parts[0].lower(), parts[1:]
        if cmd in ("quit", "exit", "q"):
            print("tchau.")
            return 0
        if cmd == "help":
            print(HELP_TEXT)
            continue
        handler = {
            "tune": tuner.cmd_tune,
            "reset": tuner.cmd_reset,
            "list": tuner.cmd_list,
            "stats": tuner.cmd_stats,
            "save": tuner.cmd_save,
            "load": tuner.cmd_load,
            "profiles": tuner.cmd_profiles,
        }.get(cmd)
        if handler is None:
            print(f"comando desconhecido: '{cmd}'. help para ajuda.")
            continue
        try:
            out = handler(args)
        except Exception as ex:
            out = f"erro executando {cmd}: {ex}"
        print(out)
    return 0


# ----------------------------------------------------------------------------
# Frida attach
# ----------------------------------------------------------------------------
def _find_pid(name: str = "TheRaw.exe"):
    if not _HAS_FRIDA:
        return None
    for p in frida.enumerate_processes():
        if p.name.lower() == name.lower():
            return p.pid
    return None


def cmd_attach(args: argparse.Namespace) -> int:
    weapons = load_weapons()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = os.path.join(LOG_DIR, f"weapon_tuner_{stamp}.log")
    log_f = open(log_path, "a", encoding="utf-8")
    print(f"[+] log em {log_path}")
    print(f"[+] {len(weapons)} armas carregadas do SQLite")

    script = None
    session = None

    if args.dry_run:
        print("[~] modo dry-run (sem attach no Frida).")
    else:
        if not _HAS_FRIDA:
            print("[ERR] Frida nao esta instalado. pip install frida-tools",
                  file=sys.stderr)
            log_f.close()
            return 2
        pid = args.pid or _find_pid(args.process)
        if not pid:
            print(f"[ERR] processo '{args.process}' nao esta rodando. "
                  "Inicie o jogo ou use --dry-run.", file=sys.stderr)
            log_f.close()
            return 2
        print(f"[+] attach pid={pid} process={args.process}")
        session = frida.attach(pid)
        script = session.create_script(JS_HOOK, runtime="v8")

        def on_message(message, _data):
            payload = message.get("payload", message)
            line = json.dumps({"ts": datetime.now().isoformat(),
                               "src": "frida", **(payload if isinstance(
                                   payload, dict) else {"raw": payload})},
                              default=str, ensure_ascii=False) + "\n"
            sys.stdout.write("[frida] " + line)
            log_f.write(line)
            log_f.flush()

        script.on("message", on_message)
        script.load()

    tuner = Tuner(weapons, script=script, logger=log_f,
                  dry_run=args.dry_run)

    # Se em dry-run, imprime um resumo e sai (opcao "oneshot") OU entra
    # no REPL. Convencao: --dry-run sem --interactive = imprime 20 armas
    # e sai (validacao do pipeline).
    if args.dry_run and not args.interactive:
        print(tuner.cmd_list([]))
        print("\n[+] dry-run concluido. Use --interactive para REPL.")
        log_f.close()
        return 0

    try:
        repl(tuner)
    except KeyboardInterrupt:
        print("\n[+] interrompido.")
    finally:
        if script is not None:
            try:
                script.unload()
            except Exception:
                pass
        if session is not None:
            session.detach()
        log_f.close()
    return 0


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="District 187 - Weapon Live Tuner (Frida)")
    p.add_argument("--pid", type=int, default=None)
    p.add_argument("--process", default="TheRaw.exe")
    p.add_argument("--dry-run", action="store_true",
                   help="valida pipeline e lista armas sem attach.")
    p.add_argument("--interactive", action="store_true",
                   help="abre REPL mesmo em --dry-run.")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return cmd_attach(args)


if __name__ == "__main__":
    sys.exit(main())
