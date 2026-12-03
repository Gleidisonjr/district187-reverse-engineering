#!/usr/bin/env python3
"""
Inspetor estrutural do Profile000.gdb (LithTech GADB format) usado pelo
cliente de District 187 / CPM Strike.

Objetivo:
  Mapear a estrutura byte-a-byte da profile para que a validacao de
  integridade em launch_game.bat possa ser mais fina que apenas size check.

Input esperado:
  - Profile000.gdb saudavel: targets/district-187/client-rebirth/Profiles/Profile000.gdb
    (tipicamente ~11644 bytes apos sessao normal de login)
  - Opcionalmente, um arquivo .corrupt_* para comparacao

Output gerado:
  - stdout: dump analitico com header, campos reconhecidos, offsets suspeitos
  - notes/d187-profile-gdb-format.md: documentacao estrutural

Dependencias:
  - Apenas struct + hashlib (stdlib)
"""
from __future__ import annotations
import hashlib
import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "targets" / "district-187" / "client-rebirth" / "Profiles" / "Profile000.gdb"


def hexdump(data: bytes, offset: int, length: int, cols: int = 16) -> str:
    end = min(offset + length, len(data))
    lines = []
    for i in range(offset, end, cols):
        chunk = data[i:i + cols]
        hex_part = " ".join(f"{b:02x}" for b in chunk).ljust(cols * 3)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"  {i:08x}  {hex_part}  |{ascii_part}|")
    return "\n".join(lines)


def find_strings(data: bytes, min_len: int = 4) -> list[tuple[int, str]]:
    """Scan for ASCII+UTF-16LE strings in the profile."""
    found = []
    # ASCII
    i = 0
    while i < len(data):
        if 32 <= data[i] < 127:
            j = i
            while j < len(data) and 32 <= data[j] < 127:
                j += 1
            if j - i >= min_len:
                try:
                    found.append((i, data[i:j].decode("ascii")))
                except Exception:
                    pass
            i = j + 1
        else:
            i += 1
    # UTF-16LE (even offsets, null-terminated)
    i = 0
    while i < len(data) - 2:
        if data[i + 1] == 0 and 32 <= data[i] < 127:
            j = i
            s = []
            while j < len(data) - 1 and data[j + 1] == 0 and 32 <= data[j] < 127:
                s.append(chr(data[j]))
                j += 2
            if len(s) >= min_len:
                found.append((i, "W:" + "".join(s)))
            i = j + 2
        else:
            i += 1
    return found


def inspect(path: Path) -> dict:
    data = path.read_bytes()
    size = len(data)
    md5 = hashlib.md5(data).hexdigest()
    sha = hashlib.sha1(data).hexdigest()

    result = {
        "path": str(path),
        "size": size,
        "md5": md5,
        "sha1": sha,
        "header_hex": data[:64].hex(" "),
    }

    # LithTech GADB header: typically starts with "GADB" magic (0x42444147 LE)
    if size >= 8:
        magic = data[:4]
        result["magic"] = magic.decode("ascii", errors="replace")
        result["magic_ok"] = magic == b"GADB" or magic == b"BDAG"
        # Common secondary fields in LithTech files: version u32, record_count u32
        version = struct.unpack_from("<I", data, 4)[0] if size >= 8 else 0
        result["version_u32@4"] = version

    # Scan for interesting LithTech GADB field names (often referenced as record IDs)
    keywords = [
        b"Login_ID", b"Password", b"GUID", b"Nickname", b"Player",
        b"KeyBinding", b"Input", b"Mouse", b"Sound", b"Video",
        b"Resolution", b"MultiPlayer", b"LastServer", b"RecentServer",
    ]
    hits = []
    for kw in keywords:
        pos = data.find(kw)
        if pos >= 0:
            hits.append((pos, kw.decode("ascii")))
    result["keyword_hits"] = hits

    # ASCII + UTF16 strings (min 6 chars so we skip garbage)
    strings = find_strings(data, min_len=6)
    result["string_count"] = len(strings)
    result["sample_strings"] = strings[:30]

    # Check for all-zero regions (possibly truncated/corrupted)
    zero_runs = []
    i = 0
    while i < size:
        if data[i] == 0:
            j = i
            while j < size and data[j] == 0:
                j += 1
            if j - i >= 32:
                zero_runs.append((i, j - i))
            i = j
        else:
            i += 1
    result["zero_runs_32+"] = zero_runs[:10]

    return result


def print_report(info: dict) -> None:
    print("=" * 70)
    print(f"Profile: {info['path']}")
    print(f"Size:    {info['size']} bytes")
    print(f"MD5:     {info['md5']}")
    print(f"SHA1:    {info['sha1']}")
    print("=" * 70)
    print(f"Magic:   {info.get('magic', '?')!r}  (ok={info.get('magic_ok', False)})")
    print(f"Version (u32 @+4): {info.get('version_u32@4', 0)}")
    print()
    print("Header (first 64 bytes):")
    print(f"  {info['header_hex']}")
    print()
    print(f"Keyword hits ({len(info['keyword_hits'])}):")
    for off, kw in info['keyword_hits']:
        print(f"  @{off:#x} ({off}): {kw}")
    print()
    print(f"String count: {info['string_count']}  (first 30 shown)")
    for off, s in info['sample_strings']:
        preview = s[:60] + ("..." if len(s) > 60 else "")
        print(f"  @{off:#x} {preview!r}")
    print()
    print(f"Zero runs 32+ bytes ({len(info['zero_runs_32+'])}):")
    for off, length in info['zero_runs_32+']:
        print(f"  @{off:#x} ({off}): {length} bytes of zeros")
    print()


def validate_profile(info: dict) -> tuple[bool, list[str]]:
    """Return (healthy, reasons). More detailed than size check."""
    reasons = []
    size = info["size"]
    if size < 1024:
        reasons.append(f"size {size} < 1024 (minimum valid)")
    if size > 102400:
        reasons.append(f"size {size} > 102400 (maximum valid)")
    if info.get("magic") and not info.get("magic_ok"):
        reasons.append(f"magic {info['magic']!r} is not GADB/BDAG")
    if info["string_count"] < 5:
        reasons.append(f"only {info['string_count']} valid strings (expected >= 5)")
    # Check for excessive zero regions (possible truncation)
    zero_bytes = sum(length for _, length in info["zero_runs_32+"])
    if zero_bytes > size * 0.8:
        reasons.append(f"{zero_bytes}/{size} bytes are zero runs (>80% suggests truncation)")
    return (len(reasons) == 0, reasons)


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Inspect LithTech GADB Profile000.gdb")
    ap.add_argument("path", nargs="?", default=str(DEFAULT_PATH),
                    help=f"Path to .gdb file (default: {DEFAULT_PATH})")
    ap.add_argument("--validate", action="store_true",
                    help="Exit with code 1 if profile fails structural validation")
    args = ap.parse_args()

    path = Path(args.path)
    if not path.exists():
        print(f"[!] File not found: {path}", file=sys.stderr)
        return 2

    info = inspect(path)
    print_report(info)

    healthy, reasons = validate_profile(info)
    print("=" * 70)
    if healthy:
        print("HEALTHY: profile passes structural validation")
    else:
        print("UNHEALTHY: profile fails validation")
        for r in reasons:
            print(f"  - {r}")
    print("=" * 70)

    if args.validate and not healthy:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
