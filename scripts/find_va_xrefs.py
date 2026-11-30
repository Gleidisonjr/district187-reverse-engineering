"""Find absolute 32-bit references to the VA of a file offset in a PE (x86).

Usage: python scripts/find_va_xrefs.py <pe> <file_offset_hex>
"""
import struct
import sys

import pefile


def main():
    if len(sys.argv) < 3:
        print("Usage: python scripts/find_va_xrefs.py <pe> <file_offset_hex>", file=sys.stderr)
        sys.exit(2)
    path, off = sys.argv[1], int(sys.argv[2], 16)
    with open(path, "rb") as f:
        data = f.read()
    pe = pefile.PE(data=data, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    rva = pe.get_rva_from_offset(off)
    va = base + rva
    print(f"offset=0x{off:X} rva=0x{rva:X} va=0x{va:08X}")
    print("string:", data[off:off + 16])
    needle = struct.pack("<I", va)
    i = data.find(needle)
    while i != -1:
        ref_rva = pe.get_rva_from_offset(i)
        sec = pe.get_section_by_rva(ref_rva) if ref_rva is not None else None
        name = sec.Name.rstrip(b"\0").decode() if sec else "?"
        ctx = data[max(0, i - 3):i + 4].hex(" ")
        print(f"  ref @ off=0x{i:X} va=0x{base + (ref_rva or 0):08X} [{name}] bytes: {ctx}")
        i = data.find(needle, i + 1)


if __name__ == "__main__":
    main()
