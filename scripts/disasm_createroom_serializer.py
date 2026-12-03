#!/usr/bin/env python3
"""
Disassemble the CQ_CreateRoom serializer (VA 0x10131F70) in GameClient.dll
to locate every write that touches [esi+0x12] (the map_id slot in the packet
payload). Objective: find the exact instruction we need to Frida-hook so
we can substitute the client's always-zero/default map_id with the real
UI selection.

Input: targets/district-187/client-rebirth/GameClient.dll
Output: prints disassembly + flagged lines; also writes a filtered log
        to notes/d187-createroom-map-writes.txt
"""
from __future__ import annotations
import capstone
import os

DLL = os.path.join(
    os.path.dirname(__file__), "..",
    "targets", "district-187", "client-rebirth", "GameClient.dll"
)
# .text: VA 0x10001000 <-> file 0x400
START_VA = 0x10131F70
FILE_OFF = 0x400 + (START_VA - 0x10001000)  # 0x131370
LENGTH = 0x800  # 2KB — plenty to cover a serializer function

with open(DLL, "rb") as f:
    f.seek(FILE_OFF)
    data = f.read(LENGTH)

md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
md.detail = True

OUT = []
flagged = []
seen_ret = False
for insn in md.disasm(data, START_VA):
    line = f"{insn.address:08x}  {insn.bytes.hex():<22}  {insn.mnemonic:<6} {insn.op_str}"
    OUT.append(line)
    opstr = insn.op_str.replace(" ", "")
    # match any write/read to [esi+0x12] or [esi + 0x12]
    needles = ("[esi+0x12]", "[esi+0x12),")  # safety
    if "[esi+0x12]" in opstr:
        flagged.append(line + "   <-- [esi+0x12] map_id slot")
    # stop at ret so we don't drift into neighbor functions
    if insn.mnemonic == "ret":
        # keep going a bit more; serializers sometimes have jump tables
        OUT.append("---- ret ----")
        seen_ret = True
    if seen_ret and len(OUT) > 400:
        break

print("=" * 80)
print(f"Disassembly of CQ_CreateRoom serializer @ VA {START_VA:#x} (file {FILE_OFF:#x})")
print("=" * 80)
print("\n".join(OUT[:200]))
print()
print("=" * 80)
print(f"Writes/reads touching [esi+0x12] ({len(flagged)} hits):")
print("=" * 80)
for l in flagged:
    print(l)

# Save flagged lines for the note
notes_path = os.path.join(os.path.dirname(__file__), "..", "notes",
                          "d187-createroom-map-writes.txt")
with open(notes_path, "w", encoding="utf-8") as f:
    f.write(f"CQ_CreateRoom serializer @ VA {START_VA:#x}  file off {FILE_OFF:#x}\n")
    f.write("=" * 70 + "\n")
    f.write("All instructions referencing [esi+0x12] (map_id slot):\n\n")
    for l in flagged:
        f.write(l + "\n")
print(f"\n[+] Flagged writes saved to {notes_path}")
