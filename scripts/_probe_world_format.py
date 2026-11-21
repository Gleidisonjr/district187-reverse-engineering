#!/usr/bin/env python3
"""
Probe: LithTech Jupiter EX .World00p binary format investigation.
Reads twoway.World00p and prints structural information to understand
the real binary layout before writing the full parser.

Input:  targets/district-187/client-rebirth/Game/Worlds/twoway.World00p
Output: printed to stdout
"""

import os
import sys
import struct
import re

sys.stdout.reconfigure(encoding='utf-8')

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORLDS_DIR = os.path.join(BASE_DIR, "targets", "district-187", "client-rebirth", "Game", "Worlds")

def hexdump(data, offset=0, length=256, width=16):
    out = []
    for i in range(0, min(length, len(data)), width):
        chunk = data[i:i+width]
        hex_part = ' '.join(f'{b:02x}' for b in chunk)
        asc_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        out.append(f"  {offset+i:08x}  {hex_part:<{width*3}}  |{asc_part}|")
    return '\n'.join(out)

def read_lith_string(data, offset):
    """Try to read a LithTech length-prefixed or null-terminated string."""
    end = data.find(b'\x00', offset)
    if end == -1 or end - offset > 256:
        return None, offset
    s = data[offset:end]
    try:
        return s.decode('ascii', errors='replace'), end + 1
    except:
        return None, offset

def scan_all_strings(data, min_len=4, max_len=128):
    """Find all printable ASCII runs >= min_len."""
    pattern = re.compile(rb'[\x20-\x7e]{' + str(min_len).encode() + rb',}')
    results = []
    for m in pattern.finditer(data):
        s = m.group().decode('ascii', errors='replace')
        results.append((m.start(), s))
    return results

def probe_world(path):
    with open(path, 'rb') as f:
        data = f.read()

    file_size = len(data)
    print(f"\n{'='*70}")
    print(f"File: {os.path.basename(path)}")
    print(f"Size: {file_size:,} bytes ({file_size/1024/1024:.2f} MB)")
    print()

    # === Header ===
    print("[HEADER - first 128 bytes]")
    print(hexdump(data, 0, 128))
    print()

    # Try to interpret first few DWORDs
    if file_size >= 16:
        v0, v1, v2, v3 = struct.unpack('<IIII', data[0:16])
        print(f"  DWORD[0] = 0x{v0:08x} ({v0})  -- possible magic/version")
        print(f"  DWORD[1] = 0x{v1:08x} ({v1})")
        print(f"  DWORD[2] = 0x{v2:08x} ({v2})")
        print(f"  DWORD[3] = 0x{v3:08x} ({v3})")

    # Check for WLDW or similar magic
    for magic in [b'WLDW', b'WDLT', b'WRLW', b'LT  ', b'LTEX', b'BSPT']:
        pos = data.find(magic)
        if pos != -1:
            print(f"  Magic '{magic}' found at offset 0x{pos:x}")

    print()

    # === Known string anchors from existing parser ===
    print("[KNOWN OBJECT NAME ANCHORS]")
    known = [b'GameStartPoint', b'BombZoneTrigger', b'CarryObjectArea',
             b'WorldModel', b'SpawnPoint', b'AmbientLight', b'DirectionalLight',
             b'Trigger', b'PrefabRef', b'Ladder', b'PhysicsBSP', b'DeadZone',
             b'Sky_', b'Bomb_']
    for kw in known:
        positions = [m.start() for m in re.finditer(re.escape(kw), data)]
        if positions:
            print(f"  '{kw.decode()}' found {len(positions)}x: offsets {[hex(p) for p in positions[:8]]}")

    print()

    # === Scan all ASCII strings >= 6 chars ===
    print("[ALL ASCII STRINGS >= 8 chars (first 200)]")
    strings = scan_all_strings(data, min_len=8)
    for offset, s in strings[:200]:
        print(f"  0x{offset:08x}: {repr(s)}")
    print(f"  ... total {len(strings)} strings found")
    print()

    # === Look for property key signatures ===
    print("[PROPERTY KEY SIGNATURES]")
    prop_keys = [b'Pos\x00', b'Rotation\x00', b'Dims\x00', b'Name\x00',
                 b'Color\x00', b'Radius\x00', b'Scale\x00', b'Model\x00',
                 b'ClassType\x00', b'Type\x00', b'Team\x00', b'FileName\x00',
                 b'MsgPreHide\x00', b'TriggerObj\x00', b'Intensity\x00',
                 b'AttachProp\x00', b'ShadowLOD\x00', b'CastShadows\x00',
                 b'Width\x00', b'Height\x00', b'Length\x00']
    for key in prop_keys:
        positions = [m.start() for m in re.finditer(re.escape(key), data)]
        if positions:
            print(f"  Key '{key[:-1].decode()}' found {len(positions)}x")
            # Show first occurrence context
            p = positions[0]
            ctx = data[max(0,p-32):p+32]
            print(f"    @ 0x{p:x}: ...{hexdump(ctx, p-32, len(ctx), 16).split(chr(10))[0].strip()}...")

    print()

    # === Object block structure investigation ===
    # In LithTech Jupiter EX, objects are stored with class name + property list
    # Try to find the string table section
    print("[STRING TABLE CANDIDATES]")
    # Look for clusters of null-terminated strings
    string_cluster_start = None
    consecutive = 0
    i = 0
    clusters = []
    while i < file_size - 1:
        if 32 <= data[i] < 127:
            # start of printable run
            j = i
            while j < file_size and 32 <= data[j] < 127:
                j += 1
            if j < file_size and data[j] == 0 and (j - i) >= 3:
                consecutive += 1
                if consecutive == 1:
                    string_cluster_start = i
            else:
                if consecutive >= 5:
                    clusters.append((string_cluster_start, i, consecutive))
                consecutive = 0
            i = j + 1
        else:
            if consecutive >= 5:
                clusters.append((string_cluster_start, i, consecutive))
            consecutive = 0
            i += 1

    for start, end, count in clusters[:10]:
        print(f"  String cluster @ 0x{start:x}..0x{end:x}: {count} strings")
        # Show first few strings
        cur = start
        shown = 0
        while cur < min(end, start + 500) and shown < 8:
            nul = data.find(b'\x00', cur)
            if nul == -1 or nul > end:
                break
            s = data[cur:nul]
            try:
                print(f"    '{s.decode('ascii', errors='replace')}'")
            except:
                pass
            cur = nul + 1
            shown += 1
    print()

    # === Vec3 candidate search near known positions ===
    print("[VEC3 ANALYSIS near 'Pos\\0' occurrences]")
    for m in re.finditer(rb'Pos\x00', data):
        p = m.start()
        # Try offsets 4, 8, 12 for float triplets
        for skip in range(0, 20):
            try:
                x, y, z = struct.unpack('<fff', data[p+4+skip:p+4+skip+12])
                if abs(x) < 100000 and abs(y) < 100000 and abs(z) < 100000 and abs(x) > 0.001:
                    # What comes before Pos\0?
                    pre = data[max(0, p-64):p]
                    # Find last null-terminated string before Pos
                    pre_strings = [m2.group() for m2 in re.finditer(rb'[\x20-\x7e]{3,}\x00', pre)]
                    pre_name = pre_strings[-1].rstrip(b'\x00').decode('ascii', 'replace') if pre_strings else '???'
                    print(f"  @ 0x{p:x} skip={skip}: pos=({x:.2f}, {y:.2f}, {z:.2f})  [prev_str='{pre_name}']")
                    break
            except:
                pass

    print()

    # === Look for LithTech object record structure ===
    # In older LithTech (Shogo/NOLF), objects are stored as:
    # uint16 class_name_len, char[] class_name, uint16 prop_count, [prop_name, prop_type, prop_value]*
    # In Jupiter EX, they may use a different layout
    print("[OBJECT RECORD STRUCTURE PROBE]")
    print("  Looking for uint16-prefixed strings (LithTech object format)...")
    count_u16_strings = 0
    for i in range(0, min(file_size - 64, 5000000), 1):
        if i + 2 >= file_size:
            break
        length = struct.unpack('<H', data[i:i+2])[0]
        if 3 <= length <= 64:
            # Check if followed by ASCII of that length
            candidate = data[i+2:i+2+length]
            if all(32 <= b < 127 for b in candidate):
                name = candidate.decode('ascii', 'replace')
                # Check if ends with common class suffixes
                if any(kw in name for kw in ['Point', 'Trigger', 'Model', 'Light', 'Zone', 'Area', 'BSP', 'Ladder', 'Spawn', 'Sky', 'Bomb', 'Carry', 'Prefab', 'Dead']):
                    count_u16_strings += 1
                    print(f"  @ 0x{i:x}: u16_len={length} -> '{name}'")
                    if count_u16_strings >= 30:
                        print("  ... (truncated)")
                        break

    print()

    # === Look at section headers / chunk markers ===
    print("[SECTION/CHUNK HEADER CANDIDATES]")
    # LithTech Jupiter EX uses a chunked file format with 4-byte chunk IDs and 4-byte sizes
    # Common chunk IDs in LithTech: 0x0001 (world info), 0x0002 (geometry), etc.
    # Let's look for patterns that look like chunk headers
    print("  Scanning for 4-byte chunk type + size patterns...")
    chunk_candidates = []
    for i in range(0, min(file_size - 8, 500000), 4):
        try:
            chunk_id = struct.unpack('<I', data[i:i+4])[0]
            chunk_size = struct.unpack('<I', data[i+4:i+8])[0]
            # Plausible: chunk_size > 0 and chunk_size < file_size and chunk_id < 0x10000
            if 0 < chunk_size < file_size and chunk_size > 100 and chunk_id < 0x200 and chunk_id > 0:
                # Check if i + 8 + chunk_size aligns to something reasonable
                next_offset = i + 8 + chunk_size
                if next_offset <= file_size:
                    chunk_candidates.append((i, chunk_id, chunk_size, next_offset))
        except:
            pass
    # Only show if they chain
    if chunk_candidates:
        print(f"  Found {len(chunk_candidates)} chunk candidates, top 20:")
        for c in chunk_candidates[:20]:
            print(f"    @ 0x{c[0]:x}: id=0x{c[1]:04x} size={c[2]:,} -> next=0x{c[3]:x}")

    print()
    print("[DONE]")


if __name__ == "__main__":
    path = os.path.join(WORLDS_DIR, "twoway.World00p")
    if len(sys.argv) > 1:
        path = sys.argv[1]
    probe_world(path)
