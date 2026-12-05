#!/usr/bin/env python3
"""
d187_fix_gameclient_urls.py - Restaura 2 bytes corrompidos em GameClient.dll.

Regressao identificada 2026-12-04 por byte-diff entre
targets/district-187/client-rebirth/Game/GameClient.dll (hash 649a4e58,
modificado 2026-11-30 20:16:43) e
GameClient.dll.bak.createroom (hash b26dda8b, modificado 2026-11-28).

Diferenca total: exatamente 2 bytes zerados em .rdata que corromperam
2 strings de URL "https://s2rebirth.com/...":

  file_off 0x4945f0  rva 0x495ff0  byte 0x68 ('h') -> 0x00
    ANTES: "https://s2rebirth.com/#/beyan"
    DEPOIS (quebrado): "\0ttps://s2rebirth.com/#/beyan"

  file_off 0x4a88b0  rva 0x4aa2b0  byte 0x68 ('h') -> 0x00
    ANTES: "https://s2rebirth.com/"
    DEPOIS (quebrado): "\0ttps://s2rebirth.com/"

Hipotese do fluxo de login: apos clique TAMAM, cliente tenta HTTP GET
em uma dessas URLs (noticias, TOS, auth landing). Com string truncada
(primeiro byte \0 = string vazia em C), parse de URL falha ou GET
chama endpoint invalido -> timeout infinito -> UI trava no estado
"please wait" sem transicionar.

O patch que corrompeu eh provavelmente um script de alguma Fase 18+
(2026-11-30) que tentou "neutralizar" URLs oficiais mas apenas zerou
o primeiro byte ao inves de substituir por string nula completa ou
redirecionar.

Uso:
    python scripts/d187_fix_gameclient_urls.py          # aplica fix
    python scripts/d187_fix_gameclient_urls.py --check  # so verifica
"""
import hashlib
import os
import shutil
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DLL = os.path.join(ROOT, "targets", "district-187", "client-rebirth", "Game", "GameClient.dll")

PATCHES = [
    # (file_offset, expected_broken_byte, correct_byte, context)
    (0x4945f0, 0x00, 0x68, "https://s2rebirth.com/#/beyan"),
    (0x4a88b0, 0x00, 0x68, "https://s2rebirth.com/"),
]

EXPECTED_MD5_BROKEN = "649a4e582bea9c6e5f507f6cf5735c4f"
EXPECTED_MD5_FIXED  = "b26dda8ba959b7adbf3ecb7b0239b014"  # == .bak.createroom


def file_md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    check_only = "--check" in sys.argv

    if not os.path.exists(DLL):
        print(f"[ERR] not found: {DLL}", file=sys.stderr)
        return 1

    current_md5 = file_md5(DLL)
    print(f"[*] current md5: {current_md5}")

    if current_md5 == EXPECTED_MD5_FIXED:
        print(f"[+] already fixed (matches .bak.createroom)")
        return 0
    if current_md5 != EXPECTED_MD5_BROKEN:
        print(f"[!] unexpected md5. Expected either:")
        print(f"      broken: {EXPECTED_MD5_BROKEN}")
        print(f"      fixed:  {EXPECTED_MD5_FIXED}")
        print(f"[!] refusing to patch unknown DLL")
        return 2

    with open(DLL, "rb") as f:
        data = bytearray(f.read())

    for off, broken, correct, ctx in PATCHES:
        got = data[off]
        if got != broken:
            print(f"[!] offset 0x{off:x}: expected 0x{broken:02x}, found 0x{got:02x} — aborting")
            return 3
        print(f"[*] offset 0x{off:x}: 0x{got:02x} -> 0x{correct:02x}   ('{ctx}')")
        if not check_only:
            data[off] = correct

    if check_only:
        print("[*] --check: no changes written")
        return 0

    # Backup current broken DLL before overwriting
    backup = DLL + ".bak_broken_pre_url_fix"
    if not os.path.exists(backup):
        shutil.copy2(DLL, backup)
        print(f"[*] backed up current DLL to: {os.path.basename(backup)}")

    with open(DLL, "wb") as f:
        f.write(bytes(data))

    new_md5 = file_md5(DLL)
    print(f"[+] new md5: {new_md5}")
    if new_md5 == EXPECTED_MD5_FIXED:
        print("[+] OK — DLL now matches .bak.createroom hash exactly")
        return 0
    else:
        print(f"[!] md5 mismatch after patch — expected {EXPECTED_MD5_FIXED}")
        return 4


if __name__ == "__main__":
    sys.exit(main())
