#!/usr/bin/env python3
"""
d187_restore_menu_gfx.py - Restaura Menu.gfx/Menu.swf ao original.

PROBLEMA: Em algum ponto após 2026-11-30 17:33 (Fase 18-21), Menu.gfx e
Menu.swf foram modificados (+7621 bytes), quebrando o layout da tela de
login. O botao TAMAM desaparece — usuario nao tem como clicar.

Evidencia visual: screenshots side-by-side em sessions/live_current.png
(botao ausente) vs versao original (botao presente).

Backups presentes no repo:
  Interface/Flash/Menu.gfx.bak            (md5 91e4e018, 2026-11-30 17:33)
  Interface/Flash/Menu.swf.bak            (md5 91e4e018, 2026-11-30 17:33)
  Game/Interface/Flash/Menu.gfx.orig      (md5 91e4e018, 2026-11-30 18:19)
  Game/Interface/Flash/Menu.swf.orig      (md5 91e4e018, 2026-11-30 18:19)

Fix: restaurar cada *.gfx/*.swf ativo da sua contraparte .bak/.orig.
Script idempotente: valida md5 antes e depois.

Uso:
    python scripts/d187_restore_menu_gfx.py
    python scripts/d187_restore_menu_gfx.py --check   # dry-run
"""
import hashlib
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = os.path.join(ROOT, "targets", "district-187", "client-rebirth")

RESTORES = [
    # (active, backup)
    (os.path.join(CLIENT, "Interface", "Flash", "Menu.gfx"),
     os.path.join(CLIENT, "Interface", "Flash", "Menu.gfx.bak")),
    (os.path.join(CLIENT, "Interface", "Flash", "Menu.swf"),
     os.path.join(CLIENT, "Interface", "Flash", "Menu.swf.bak")),
    (os.path.join(CLIENT, "Game", "Interface", "Flash", "Menu.gfx"),
     os.path.join(CLIENT, "Game", "Interface", "Flash", "Menu.gfx.orig")),
    (os.path.join(CLIENT, "Game", "Interface", "Flash", "Menu.swf"),
     os.path.join(CLIENT, "Game", "Interface", "Flash", "Menu.swf.orig")),
]
EXPECTED_ORIG_MD5 = "91e4e018b387deb5e2a2ce23e7da02ec"
BROKEN_MD5 = "99e7dc79f40df83ac8277851252a7b43"


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main() -> int:
    check_only = "--check" in sys.argv
    changed = 0
    for active, backup in RESTORES:
        if not os.path.exists(active):
            print(f"[!] missing: {active}")
            continue
        if not os.path.exists(backup):
            print(f"[!] missing backup: {backup}")
            continue
        active_md5 = md5(active)
        if active_md5 == EXPECTED_ORIG_MD5:
            print(f"[+] OK   {os.path.basename(active)} already original")
            continue
        backup_md5 = md5(backup)
        if backup_md5 != EXPECTED_ORIG_MD5:
            print(f"[!] backup md5 mismatch: {backup} ({backup_md5}, expected {EXPECTED_ORIG_MD5})")
            continue
        print(f"[*] restore {os.path.basename(active)}: {active_md5[:8]} -> {EXPECTED_ORIG_MD5[:8]}")
        if not check_only:
            broken_bak = active + ".broken"
            if not os.path.exists(broken_bak):
                shutil.copy2(active, broken_bak)
            shutil.copy2(backup, active)
            changed += 1
    if check_only:
        print(f"[*] --check: {changed} files would be changed")
    else:
        print(f"[+] restored {changed} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
