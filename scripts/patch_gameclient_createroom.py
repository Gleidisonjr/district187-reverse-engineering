#!/usr/bin/env python3
"""
Surgical Patcher for GameClient.dll - CQ_CreateRoom (0x220201) Serializer Extension
====================================================================================
Objetivo
--------
Estender o serializer de `CQ_CreateRoom` em VA 0x10131F70 (RVA 0x131F70,
file offset 0x131370) para gravar 5 bytes extras no payload do pacote (offsets
`[esi+0x66..+0x6A]`), lidos de uma struct global de configuracao mapeada em
VA 0x1058A700 (dentro da secao executavel/gravavel `.s2mk`).

Input esperado
--------------
- `targets/district-187/client-rebirth/Game/GameClient.dll` (x86 PE,
  ImageBase 0x10000000, SizeOfRawData 0x480200). A patcher checa os bytes
  originais antes de aplicar e e idempotente.

Output gerado
-------------
- `GameClient.dll` modificado in-place (com backup `.bak.createroom`).
- Nova area de codigo (`shim`) escrita em VA 0x1058A690 (file 0x54CA90).
- Hook de 5 bytes `JMP rel32` + 8 NOPs em VA 0x10132068 (file 0x131468).
- Struct global reservada em VA 0x1058A700 (file 0x54CB00), 5 bytes:
    +0: u8  bots_enabled   (0 = humanos, 1 = vs bots)
    +1: u8  mode_selector  (0 = tier free-for-all, 1 = clan battle)
    +2: u16 tier_or_clan_id (LE)
    +4: unused (padding)

Fluxo do patch
--------------
1. Substitui 13 bytes em 0x10132068 por `E9 rel32` + NOPs (jump para shim).
2. Escreve shim de 48 bytes em 0x1058A690 que:
   a. Replica a instrucao original (push edi; mov ecx,esi; mov [esi+0x50],0;
      mov [esi+0x5d],al; mov [esi+0x64],dl)
   b. Le 4 campos da struct global (0x1058A700) e grava em [esi+0x66..+0x6A]
   c. Escreve sentinel 0xD1 em [esi+0x6A]
   d. Retorna via `jmp 0x10132075` para a chamada original.

Para preencher a struct dinamicamente (bots on/off, tier, clan_id) antes
de criar a sala pela UI, use `scripts/d187_set_bot_params.py` (patch de
memoria viva com `WriteProcessMemory`).

Validacao CRC
-------------
O servidor oficial checa CRC32 de `GameClient.dll`. O mock server local
(`scripts/d187-mock-server.py`) nao faz essa checagem, entao o patch
funciona para desenvolvimento. Se precisarmos conectar no servidor
oficial, teremos que (a) patchar o checker no cliente ou (b) distribuir
a DLL patchada como mod.

Referencia
----------
- Mapa completo do serializer em `notes/d187-createroom-serializer-patch.md`
"""

from __future__ import annotations
import os
import shutil
import sys
import zlib

TARGET = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "targets",
        "district-187",
        "client-rebirth",
        "Game",
        "GameClient.dll",
    )
)

# --- constants resolved by RE ---
IMAGE_BASE = 0x10000000
HOOK_VA = 0x10132068
HOOK_RET_VA = 0x10132075  # instruction right after the 13 bytes we steal
SHIM_VA = 0x1058A690
GLOBAL_VA = 0x1058A700

# file offsets precomputed for this specific GameClient.dll build
# .text:   VA 0x10001000 <-> file 0x400   -> HOOK file off = 0x400 + (0x10132068 - 0x10001000) = 0x131468
# .s2mk:   VA 0x1058A000 <-> file 0x54C400 -> SHIM file off = 0x54C400 + (0x1058A690 - 0x1058A000) = 0x54CA90
#                                            GLOBAL file off = 0x54C400 + 0x700 = 0x54CB00
HOOK_FILE_OFF = 0x131468
SHIM_FILE_OFF = 0x54CA90
GLOBAL_FILE_OFF = 0x54CB00

ORIGINAL_HOOK_BYTES = bytes.fromhex("578bcec646500088465d885664")  # 13 bytes


def build_shim() -> bytes:
    """Hand-assemble the 48-byte shim placed at SHIM_VA."""
    shim = bytearray()
    # Replicated prologue (13 bytes stolen from 0x10132068..0x10132075)
    shim += bytes.fromhex("57")           # push edi
    shim += bytes.fromhex("8bce")         # mov ecx, esi
    shim += bytes.fromhex("c6465000")     # mov byte ptr [esi+0x50], 0
    shim += bytes.fromhex("88465d")       # mov byte ptr [esi+0x5d], al
    shim += bytes.fromhex("885664")       # mov byte ptr [esi+0x64], dl

    # New logic: read 4 config bytes from GLOBAL_VA and write to payload +0x66..+0x6A.
    # At this point: ecx = esi (will be used by next call, must not clobber),
    #                edi is already pushed (preserved),
    #                eax (al) and edx (dl) were just consumed and may be clobbered.
    g0 = GLOBAL_VA + 0
    g1 = GLOBAL_VA + 1
    g2 = GLOBAL_VA + 2
    # mov al,  byte ptr ds:[g0]
    shim += b"\xA0" + g0.to_bytes(4, "little")
    # mov byte ptr [esi+0x66], al
    shim += bytes.fromhex("884666")
    # mov al,  byte ptr ds:[g1]
    shim += b"\xA0" + g1.to_bytes(4, "little")
    # mov byte ptr [esi+0x67], al
    shim += bytes.fromhex("884667")
    # mov ax,  word ptr ds:[g2]       (66 A1 imm32)
    shim += b"\x66\xA1" + g2.to_bytes(4, "little")
    # mov word ptr [esi+0x68], ax     (66 89 46 68)
    shim += bytes.fromhex("66894668")
    # mov byte ptr [esi+0x6a], 0xD1   (c6 46 6a d1)
    shim += bytes.fromhex("c6466ad1")

    # jmp back to 0x10132075
    jmp_from = SHIM_VA + len(shim) + 5
    rel = (HOOK_RET_VA - jmp_from) & 0xFFFFFFFF
    shim += b"\xE9" + rel.to_bytes(4, "little")
    return bytes(shim)


def build_hook_patch() -> bytes:
    """Build the 13-byte patch (E9 rel32 + 8 NOPs) that replaces bytes at HOOK_VA."""
    rel = (SHIM_VA - (HOOK_VA + 5)) & 0xFFFFFFFF
    patch = b"\xE9" + rel.to_bytes(4, "little")
    patch += b"\x90" * (len(ORIGINAL_HOOK_BYTES) - len(patch))
    assert len(patch) == len(ORIGINAL_HOOK_BYTES)
    return patch


def apply_patch(target: str, dry_run: bool = False) -> int:
    if not os.path.exists(target):
        print(f"[!] Target not found: {target}")
        return 1

    with open(target, "rb") as f:
        data = bytearray(f.read())

    hook_region = bytes(data[HOOK_FILE_OFF : HOOK_FILE_OFF + 13])
    shim = build_shim()
    patch = build_hook_patch()

    if hook_region == patch:
        print("[*] Hook already present at 0x%x. Verifying shim..." % HOOK_VA)
    elif hook_region == ORIGINAL_HOOK_BYTES:
        print("[+] Hook site clean. Will apply.")
    else:
        print("[-] UNEXPECTED bytes at hook site 0x%x: %s" % (HOOK_VA, hook_region.hex()))
        print("    (expected: %s  or  %s)" % (ORIGINAL_HOOK_BYTES.hex(), patch.hex()))
        return 2

    # Verify shim landing zone is either shim or zeros
    land = bytes(data[SHIM_FILE_OFF : SHIM_FILE_OFF + len(shim)])
    if land == shim:
        print("[*] Shim already installed at VA 0x%x." % SHIM_VA)
    elif land == b"\x00" * len(shim):
        print("[+] Shim landing zone is clean zeros. Will install shim.")
    else:
        print("[-] Shim landing zone NOT free at VA 0x%x. Head: %s" % (SHIM_VA, land[:16].hex()))
        return 3

    # Verify GLOBAL region (first 8 bytes) is zeros (uninitialized) or already-patched
    glob = bytes(data[GLOBAL_FILE_OFF : GLOBAL_FILE_OFF + 8])
    if any(b != 0 for b in glob):
        # Non-zero is okay as long as it fits a sane default; we just warn.
        print("[!] GLOBAL at VA 0x%x not zero: %s (leaving as-is)" % (GLOBAL_VA, glob.hex()))

    if dry_run:
        print("[DRY] Would write:")
        print("      HOOK  file 0x%06x: %s" % (HOOK_FILE_OFF, patch.hex()))
        print("      SHIM  file 0x%06x: %s (%d bytes)" % (SHIM_FILE_OFF, shim.hex(), len(shim)))
        return 0

    # Backup
    backup = target + ".bak.createroom"
    if not os.path.exists(backup):
        shutil.copy2(target, backup)
        print(f"[+] Backup created: {backup}")

    # Write hook + shim
    data[HOOK_FILE_OFF : HOOK_FILE_OFF + len(patch)] = patch
    data[SHIM_FILE_OFF : SHIM_FILE_OFF + len(shim)] = shim

    with open(target, "wb") as f:
        f.write(data)

    # Report new CRC32 of the whole file (post-patch)
    new_crc = zlib.crc32(bytes(data)) & 0xFFFFFFFF
    print(f"[+] Patch applied. Post-patch CRC32(GameClient.dll) = 0x{new_crc:08x}")
    print(f"    HOOK  @ file 0x{HOOK_FILE_OFF:06x}  (VA 0x{HOOK_VA:08x}): {patch.hex()}")
    print(f"    SHIM  @ file 0x{SHIM_FILE_OFF:06x}  (VA 0x{SHIM_VA:08x}): {shim.hex()}")
    print(f"    CFG   @ file 0x{GLOBAL_FILE_OFF:06x} (VA 0x{GLOBAL_VA:08x}): 5 bytes reserved")
    print("    Smoke test deve atualizar o hash/CRC esperado se verificar.")
    return 0


def verify(target: str) -> int:
    with open(target, "rb") as f:
        data = f.read()
    hook = data[HOOK_FILE_OFF : HOOK_FILE_OFF + 13]
    shim = build_shim()
    land = data[SHIM_FILE_OFF : SHIM_FILE_OFF + len(shim)]
    expected_hook = build_hook_patch()
    print("HOOK bytes:", hook.hex(), "expected:", expected_hook.hex(), "->", "OK" if hook == expected_hook else "DIFF")
    print("SHIM bytes:", land.hex())
    print("SHIM match:", "OK" if land == shim else "DIFF")
    return 0 if hook == expected_hook and land == shim else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--verify" in args:
        sys.exit(verify(TARGET))
    dry = "--dry-run" in args
    sys.exit(apply_patch(TARGET, dry_run=dry))
