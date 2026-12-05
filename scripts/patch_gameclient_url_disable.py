"""Patch GameClient.dll to null the two "https://s2rebirth.com/..." URLs so
ShellExecute() receives an empty C-string and the browser never opens on
exit. Keeps a one-shot .bak_url backup.

Usage: python scripts/patch_gameclient_url_disable.py [--restore]
"""
import argparse, os, shutil, sys

TARGET = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "targets", "district-187", "client-rebirth", "Game", "GameClient.dll")
BACKUP = TARGET + ".bak_url"


def patch() -> int:
    if not os.path.exists(TARGET):
        print(f"[-] not found: {TARGET}"); return 2
    if not os.path.exists(BACKUP):
        shutil.copy2(TARGET, BACKUP); print(f"[+] backup: {BACKUP}")
    with open(TARGET, "rb") as f: data = bytearray(f.read())
    hits = 0
    for needle in (b"https://s2rebirth.com/\x00", b"https://s2rebirth.com/#/beyan\x00"):
        off = 0
        while True:
            i = data.find(needle, off)
            if i < 0: break
            data[i] = 0x00
            print(f"[+] nulled offset 0x{i:08x} (was {needle[:22].decode()!r})")
            hits += 1
            off = i + 1
    with open(TARGET, "wb") as f: f.write(data)
    print(f"[OK] {hits} URL(s) neutralized")
    return 0


def restore() -> int:
    if not os.path.exists(BACKUP):
        print(f"[-] no backup to restore: {BACKUP}"); return 2
    shutil.copy2(BACKUP, TARGET); print(f"[OK] restored {TARGET} from backup")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--restore", action="store_true")
    args = ap.parse_args()
    sys.exit(restore() if args.restore else patch())
