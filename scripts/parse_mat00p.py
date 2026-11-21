#!/usr/bin/env python3
"""
parse_mat00p.py — LithTech Jupiter EX Material (.Mat00 / .Mat00p) Parser
Target: District 187: Sin Streets

Input:  one or more .Mat00 / .Mat00p files (or a directory to scan recursively)
Output: human-readable listing of shader name, texture slots, and float/int parameters

Binary format (all fields little-endian unless stated):
  Offset  Size  Field
  0x00     4    magic        ASCII "LTMI"
  0x04     1    unk0         unknown byte (observed: 0x20 = space / build flag)
  0x05     1    unk1         unknown byte (observed: 0x20)
  0x06     1    unk2         unknown byte (observed: 0x20)
  0x07     1    shader_len   uint8 — length of the shader path string
  0x08     N    shader_name  ASCII, no null terminator
  0x08+N   ...  param_list   repeated parameter records (see below)

Parameter record structure (immediately after shader_name, then repeating):
  Each record starts with:
    0x00  1    type_tag    uint8:
                            0x00 = end-of-param (no more parameters)
                            0x01 = bool   (1 byte value)
                            0x02 = int32  (4 bytes LE)
                            0x03 = float  (4 bytes LE IEEE 754)
                            0x04 = vector float4 (16 bytes: x,y,z,w floats)
                            0x05 = texture slot (string path)
                            0x06 = string
    0x01  1    name_len    uint8 — length of param name
    0x02  N    name        ASCII, no null terminator
    0x02+N ...  value      type-dependent:
                            bool:    1 byte (0x00 or 0x01)
                            int32:   4 bytes LE
                            float:   4 bytes LE
                            float4:  16 bytes (4× float LE)
                            texture: 1 byte len + ASCII path (len bytes)
                            string:  1 byte len + ASCII string (len bytes)

Known type_tag values confirmed by observation:
  0x01  SurfaceFlags  (int32)
  0x02  DefaultWidth  (float)  — value 0x42C80000 = 100.0
  0x02  DefaultHeight (float)  — value 0x42C80000 = 100.0
  0x03  fMaxSpecularPower  (float)
  0x03  fSpecularIntensity (float)
  0x04  vTintColor    (float4)
  0x04  vOutlineColor (float4)
  0x04  vGolden       (float4)
  0x04  vSilver       (float4)
  0x04  vAmbient      (float4? or float3)
  0x05  tDiffuseMap   (texture path string)
  0x05  tDecalMap     (texture path string)
  0x05  tNormalMap    (texture path string)
  0x05  tEnvironmentMap     (texture path string)
  0x05  tEnvironmentMaskMap (texture path string)
  0x01  bZoom         (bool)
  0x03  fAlpha        (float)
  0x03  fReflect      (float)
  0x03  fGlowIntensity (float)

Note: "SurfaceFlags" appears to be a special int-or-bool entry, usually zero.
      DefaultWidth/Height look like floats that happen to equal 100.0 (0x42C80000).
      Actual binary tag bytes were deduced from string proximity; run with --verbose
      for raw hex dumps to verify.

Usage:
  python parse_mat00p.py path/to/file.Mat00
  python parse_mat00p.py path/to/materials/dir/
  python parse_mat00p.py --verbose path/to/file.Mat00

Author: Gleidison Carvalho (2026-11-20) — RE via static binary inspection
"""

import argparse
import os
import struct
import sys
from pathlib import Path

MAGIC = b"LTMI"

# Type tag -> (human label, value_parser_key)
TYPE_TAGS = {
    0x00: ("end",     "end"),
    0x01: ("bool",    "bool"),
    0x02: ("int32",   "int32"),
    0x03: ("float",   "float"),
    0x04: ("float4",  "float4"),
    0x05: ("texture", "texture"),
    0x06: ("string",  "string"),
}

# Known field names and their expected type (for validation / fallback)
KNOWN_FIELDS = {
    "SurfaceFlags":          "int32",
    "DefaultWidth":          "float",
    "DefaultHeight":         "float",
    "fMaxSpecularPower":     "float",
    "fSpecularIntensity":    "float",
    "fAlpha":                "float",
    "fReflect":              "float",
    "fGlowIntensity":        "float",
    "vTintColor":            "float4",
    "vOutlineColor":         "float4",
    "vGolden":               "float4",
    "vSilver":               "float4",
    "vAmbient":              "float4",
    "tDiffuseMap":           "texture",
    "tDecalMap":             "texture",
    "tNormalMap":            "texture",
    "tEnvironmentMap":       "texture",
    "tEnvironmentMaskMap":   "texture",
    "bZoom":                 "bool",
}


class ParseError(Exception):
    pass


def read_byte(data: bytes, pos: int) -> int:
    if pos >= len(data):
        raise ParseError(f"EOF at offset 0x{pos:04x}")
    return data[pos]


def read_bytes(data: bytes, pos: int, n: int) -> bytes:
    if pos + n > len(data):
        raise ParseError(f"EOF: need {n} bytes at 0x{pos:04x}, file is {len(data)} bytes")
    return data[pos:pos + n]


def read_string(data: bytes, pos: int) -> tuple[str, int]:
    """Read uint8 length-prefixed ASCII string. Returns (string, new_pos)."""
    length = read_byte(data, pos)
    s = read_bytes(data, pos + 1, length).decode("ascii", errors="replace")
    return s, pos + 1 + length


def parse_value(data: bytes, pos: int, type_tag: int, field_name: str) -> tuple[object, int]:
    """Parse the value for a given type_tag. Returns (value, new_pos)."""
    if type_tag == 0x00:  # end
        return None, pos

    elif type_tag == 0x01:  # bool
        v = read_byte(data, pos)
        return bool(v), pos + 1

    elif type_tag == 0x02:  # int32
        raw = read_bytes(data, pos, 4)
        return struct.unpack_from("<i", raw)[0], pos + 4

    elif type_tag == 0x03:  # float
        raw = read_bytes(data, pos, 4)
        return struct.unpack_from("<f", raw)[0], pos + 4

    elif type_tag == 0x04:  # float4 (xyzw)
        raw = read_bytes(data, pos, 16)
        x, y, z, w = struct.unpack_from("<4f", raw)
        return (x, y, z, w), pos + 16

    elif type_tag == 0x05:  # texture path (length-prefixed string)
        path, new_pos = read_string(data, pos)
        return path, new_pos

    elif type_tag == 0x06:  # generic string
        s, new_pos = read_string(data, pos)
        return s, new_pos

    else:
        # Unknown type: try to infer from field name
        known = KNOWN_FIELDS.get(field_name)
        if known == "float":
            raw = read_bytes(data, pos, 4)
            return struct.unpack_from("<f", raw)[0], pos + 4
        elif known == "float4":
            raw = read_bytes(data, pos, 16)
            return struct.unpack_from("<4f", raw), pos + 16
        elif known == "texture":
            path, new_pos = read_string(data, pos)
            return path, new_pos
        elif known == "bool":
            v = read_byte(data, pos)
            return bool(v), pos + 1
        raise ParseError(f"Unknown type_tag=0x{type_tag:02x} for field '{field_name}' at 0x{pos:04x}")


def parse_mat00(path: str, verbose: bool = False) -> dict:
    """Parse a .Mat00 / .Mat00p file and return a structured dict."""
    with open(path, "rb") as f:
        data = f.read()

    if len(data) < 8:
        raise ParseError(f"File too short: {len(data)} bytes")

    # Magic check
    if data[0:4] != MAGIC:
        raise ParseError(f"Bad magic: {data[0:4]!r}, expected b'LTMI'")

    # Bytes 4-6: version/flags (3 unknown bytes, usually 0x20 0x20 0x20)
    flags = data[4:7]
    flags_hex = " ".join(f"{b:02x}" for b in flags)

    # Byte 7: shader name length
    shader_len = data[7]
    if 8 + shader_len > len(data):
        raise ParseError(f"shader_len={shader_len} overflows file size {len(data)}")

    shader_name = data[8:8 + shader_len].decode("ascii", errors="replace")
    pos = 8 + shader_len

    if verbose:
        print(f"  [HDR] magic=LTMI  flags={flags_hex}  shader_len={shader_len}")
        print(f"  [HDR] shader_name='{shader_name}'  (at 0x08..0x{8+shader_len-1:04x})")

    # Parse parameters
    textures = {}
    floats = {}
    vectors = {}
    bools = {}
    ints = {}
    raw_params = []

    while pos < len(data):
        if pos >= len(data):
            break
        type_tag = read_byte(data, pos)
        pos += 1

        if type_tag == 0x00:
            if verbose:
                print(f"  [0x{pos-1:04x}] END marker")
            break

        # Read field name
        if pos >= len(data):
            break
        name_len = read_byte(data, pos)
        if name_len == 0 or pos + 1 + name_len > len(data):
            # Might be padding / alignment; skip
            pos += 1
            continue
        field_name = data[pos + 1: pos + 1 + name_len].decode("ascii", errors="replace")
        pos += 1 + name_len

        if verbose:
            print(f"  [0x{pos-name_len-2:04x}] type=0x{type_tag:02x}  name_len={name_len}  "
                  f"field='{field_name}'")

        # Parse value
        try:
            value, pos = parse_value(data, pos, type_tag, field_name)
        except ParseError as e:
            if verbose:
                print(f"    WARNING: {e} — skipping remainder")
            break

        if verbose:
            print(f"    value = {value!r}")

        raw_params.append({"field": field_name, "type_tag": type_tag, "value": value})

        # Bucket by semantic type
        type_name = TYPE_TAGS.get(type_tag, ("unknown",))[0]
        if type_name == "texture":
            textures[field_name] = value
        elif type_name in ("float",):
            floats[field_name] = value
        elif type_name == "float4":
            vectors[field_name] = value
        elif type_name == "bool":
            bools[field_name] = value
        elif type_name == "int32":
            ints[field_name] = value

    return {
        "file": os.path.basename(path),
        "size": len(data),
        "flags_raw": flags_hex,
        "shader": shader_name,
        "textures": textures,
        "floats": floats,
        "vectors": vectors,
        "bools": bools,
        "ints": ints,
        "raw_params": raw_params,
    }


def print_mat(info: dict) -> None:
    print(f"\n{'='*60}")
    print(f"File   : {info['file']}  ({info['size']} bytes)")
    print(f"Shader : {info['shader']}")

    if info["textures"]:
        print("Textures:")
        for slot, path in info["textures"].items():
            print(f"  [{slot}]  {path}")

    if info["floats"]:
        print("Float parameters:")
        for name, val in info["floats"].items():
            print(f"  {name} = {val:.6f}")

    if info["vectors"]:
        print("Vector parameters:")
        for name, (x, y, z, w) in info["vectors"].items():
            print(f"  {name} = ({x:.4f}, {y:.4f}, {z:.4f}, {w:.4f})")

    if info["bools"]:
        print("Bool parameters:")
        for name, val in info["bools"].items():
            print(f"  {name} = {val}")

    if info["ints"]:
        print("Int parameters:")
        for name, val in info["ints"].items():
            print(f"  {name} = {val}")


def scan_directory(root: str, verbose: bool = False) -> list[dict]:
    results = []
    for dirpath, _, filenames in os.walk(root):
        for fn in filenames:
            if fn.lower().endswith((".mat00", ".mat00p")):
                fullpath = os.path.join(dirpath, fn)
                try:
                    info = parse_mat00(fullpath, verbose=verbose)
                    results.append(info)
                except ParseError as e:
                    print(f"[WARN] {fullpath}: {e}", file=sys.stderr)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse LithTech .Mat00 / .Mat00p material files"
    )
    parser.add_argument("paths", nargs="+", help="File(s) or directory to parse")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Show raw hex offsets during parsing")
    parser.add_argument("--json", action="store_true",
                        help="Output results as JSON")
    args = parser.parse_args()

    all_results = []
    for p in args.paths:
        if os.path.isdir(p):
            results = scan_directory(p, verbose=args.verbose)
            all_results.extend(results)
        elif os.path.isfile(p):
            try:
                info = parse_mat00(p, verbose=args.verbose)
                all_results.append(info)
            except ParseError as e:
                print(f"[ERROR] {p}: {e}", file=sys.stderr)
        else:
            print(f"[ERROR] Not found: {p}", file=sys.stderr)

    if args.json:
        import json
        # Make values JSON-serialisable
        def make_serial(obj):
            if isinstance(obj, tuple):
                return list(obj)
            return obj
        output = []
        for r in all_results:
            row = dict(r)
            row.pop("raw_params", None)
            row["vectors"] = {k: list(v) for k, v in r["vectors"].items()}
            output.append(row)
        print(json.dumps(output, indent=2))
    else:
        for info in all_results:
            print_mat(info)
        print(f"\n[DONE] Parsed {len(all_results)} material file(s).")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
