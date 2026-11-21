#!/usr/bin/env python3
"""
parse_tex00p.py — LithTech Jupiter EX Texture Parser (.Tex00p / .dtx / .dds)
Target: District 187: Sin Streets

Handles two formats found in this game:
  1. LithTech DTX  — the proprietary texture container used inside HBEK .Res00/.ResDt archives
                     (extension: .Tex00p or .dtx in older LithTech titles)
  2. Microsoft DDS — what the extraction pipeline produces; textures are stored as DDS
                     directly inside Game.ResDt in District 187 (JupiterEX / S2 Online build)

Input:  one or more .Tex00p / .dtx / .dds files (or a directory)
Output: dimensions, pixel format, mip level count; writes extracted mip-0 as a .dds file

--- DTX Binary Format (LithTech Jupiter EX, all little-endian) ---

Offset  Size  Field           Notes
0x00     4    res_type        uint32; must be 0x00000000 for a Texture resource
0x04     4    version         int32;  -5 (0xFFFFFFFB) in Jupiter EX,
                                      -2 (0xFFFFFFFE) in older LithTech 2 builds
0x08     2    width           uint16; texture width in pixels
0x0A     2    height          uint16; texture height in pixels
0x0C     2    mipmaps         uint16; number of mipmap levels
0x0E     2    sections        uint16; number of trailing data sections
0x10     4    flags           uint32; bitmask of DTX_FLAGS (see below)
0x14     4    user_flags      uint32; material / gameplay flags (passed to shader)
0x18     1    extra_mipmaps   uint8;  normally 0
0x19     1    texture_group   uint8;  0 = standard, 1 = UI, 2 = cubemap face
0x1A     1    bpp_id          uint8;  pixel format code (see BPP_ID table)
0x1B     1    mip_offset      uint8;  number of smallest mips to skip (quality LOD)
0x1C     4    command_string_sz uint32; size in bytes of an optional ASCII command
                                       string that immediately follows this header
0x20    ...   command_string  ASCII, command_string_sz bytes (may be 0)
0x20+C  ...   pixel_data      mipmap levels, highest res first

Pixel data size for each mip level k (0 = highest res):
  w_k = max(1, width  >> k)
  h_k = max(1, height >> k)
  For DXT1:  ceil(w_k/4) * ceil(h_k/4) * 8  bytes
  For DXT3/5: ceil(w_k/4) * ceil(h_k/4) * 16 bytes
  For ARGB32: w_k * h_k * 4                  bytes
  For BPP16:  w_k * h_k * 2                  bytes
  For BPP8:   w_k * h_k * 1                  bytes

BPP_ID table:
  0  BPP_8P      8-bit palettised
  1  BPP_8       8-bit greyscale / alpha
  2  BPP_16      16-bit (R5G6B5 or A4R4G4B4)
  3  BPP_32      32-bit ARGB8888
  4  DXT1        S3TC DXT1  (no alpha or 1-bit alpha)
  5  DXT3        S3TC DXT3  (explicit alpha)
  6  DXT5        S3TC DXT5  (interpolated alpha)
  7  BPP_32P     32-bit palettised

DTX_FLAGS bitmask (flags field at 0x10):
  0x00000001  DTX_FULLBRIGHT     — not affected by dynamic lighting
  0x00000002  DTX_16BIT          — force 16-bit in-memory format
  0x00000004  DTX_4444           — RGBA4444 (16-bit) instead of 1555
  0x00000008  DTX_PREFER16BIT    — preferred 16-bit download
  0x00000010  DTX_BUMPMAP        — this is a normal / bump map
  0x00000020  DTX_LMSECTION      — lightmap section
  0x00000040  DTX_NOSYSCOPY      — do not keep a system-memory copy
  0x00000080  DTX_CUBEMAP        — 6-face cubemap (sections >= 6)
  0x00000100  DTX_NOFILTER       — point-filter only (UI / icons)
  0x00000200  DTX_NOSHRINK       — do not shrink under low-memory LOD
  0x00000400  DTX_PREFER32BIT    — preferred 32-bit download

--- DDS Binary Format (DirectDraw Surface, all little-endian) ---

Offset  Size  Field       Notes
0x00     4    magic       ASCII "DDS " (0x20534444)
0x04     4    hdr_size    uint32; must be 124 (0x7C)
0x08     4    flags       uint32; DDSD_* bitmask
0x0C     4    height      uint32
0x10     4    width       uint32
0x14     4    pitch_or_linear_size  uint32
0x18     4    depth       uint32; 0 for 2D textures
0x1C     4    mip_count   uint32
0x20    44    reserved    11 × uint32, all zero
0x4C    32    pixel_fmt:
  +0x00  4    pf_size     uint32; must be 32
  +0x04  4    pf_flags    uint32; DDPF_* bitmask
  +0x08  4    four_cc     char[4]; "DXT1" / "DXT3" / "DXT5" / empty for uncompressed
  +0x0C  4    rgb_bit_count
  +0x10 16    r/g/b/a_mask  uint32 × 4
0x6C     4    caps1       uint32; DDSCAPS_*
0x70     4    caps2       uint32; DDSCAPS2_CUBEMAP etc.
0x74     8    reserved2
0x7C    ...   pixel_data  mip levels as described for DTX above

Usage:
  python parse_tex00p.py path/to/file.Tex00p
  python parse_tex00p.py path/to/file.dds
  python parse_tex00p.py path/to/textures/dir/
  python parse_tex00p.py --extract-mip0 path/to/file.Tex00p
         → writes  path/to/file_mip0.dds  (wraps the first mip in a DDS container)

Author: Gleidison Carvalho (2026-11-20) — RE via static binary inspection
"""

import argparse
import os
import struct
import sys
from pathlib import Path

DTX_MAGIC_RES_TYPE = 0x00000000   # res_type for textures
DDS_MAGIC = b"DDS "

BPP_NAMES = {
    0: "BPP_8P   (8-bit palettised)",
    1: "BPP_8    (greyscale / alpha)",
    2: "BPP_16   (R5G6B5 or A4R4G4B4)",
    3: "BPP_32   (ARGB8888)",
    4: "DXT1     (S3TC, 1-bit alpha)",
    5: "DXT3     (S3TC, explicit 4-bit alpha)",
    6: "DXT5     (S3TC, interpolated alpha)",
    7: "BPP_32P  (32-bit palettised)",
}

FOURCC_TO_BPP = {
    b"DXT1": 4,
    b"DXT3": 5,
    b"DXT5": 6,
}

DTX_FLAGS_NAMES = {
    0x001: "FULLBRIGHT",
    0x002: "16BIT",
    0x004: "4444",
    0x008: "PREFER16BIT",
    0x010: "BUMPMAP",
    0x020: "LMSECTION",
    0x040: "NOSYSCOPY",
    0x080: "CUBEMAP",
    0x100: "NOFILTER",
    0x200: "NOSHRINK",
    0x400: "PREFER32BIT",
}


def mip_data_size(width: int, height: int, bpp_id: int) -> int:
    """Return byte count for a single mip level at given dimensions."""
    if bpp_id == 4:    # DXT1: 8 bytes per 4×4 block
        return max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 8
    elif bpp_id in (5, 6):  # DXT3/5: 16 bytes per 4×4 block
        return max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 16
    elif bpp_id == 3:  # ARGB32: 4 bytes per pixel
        return width * height * 4
    elif bpp_id == 2:  # BPP16: 2 bytes per pixel
        return width * height * 2
    elif bpp_id in (0, 1, 7):  # BPP8/palettised: 1 byte per pixel
        return width * height
    else:
        return width * height * 4  # conservative fallback


def flags_str(flags: int, table: dict) -> str:
    active = [name for bit, name in table.items() if flags & bit]
    return " | ".join(active) if active else "none"


# ---------------------------------------------------------------------------
# DTX parser
# ---------------------------------------------------------------------------

class DTXInfo:
    __slots__ = (
        "path", "file_size",
        "res_type", "version", "width", "height", "mipmaps", "sections",
        "flags", "user_flags", "bpp_id", "mip_offset", "command_string",
        "pixel_data_offset",
    )

    def __str__(self) -> str:
        lines = [
            f"File     : {os.path.basename(self.path)}  ({self.file_size} bytes)",
            f"Format   : DTX (LithTech Jupiter EX)",
            f"Version  : {self.version}  (0x{self.version & 0xFFFFFFFF:08x})",
            f"Dims     : {self.width} × {self.height}",
            f"Mipmaps  : {self.mipmaps}",
            f"Sections : {self.sections}",
            f"PixFmt   : [{self.bpp_id}] {BPP_NAMES.get(self.bpp_id, 'Unknown')}",
            f"Flags    : 0x{self.flags:08x}  ({flags_str(self.flags, DTX_FLAGS_NAMES)})",
            f"UserFlags: 0x{self.user_flags:08x}",
            f"Cmd      : {self.command_string!r}" if self.command_string else "Cmd      : (none)",
            f"PixData  : starts at byte 0x{self.pixel_data_offset:04x}",
        ]
        return "\n".join(lines)


def parse_dtx(path: str) -> DTXInfo:
    with open(path, "rb") as f:
        data = f.read()

    if len(data) < 0x20:
        raise ValueError(f"File too small ({len(data)} bytes) for DTX header")

    info = DTXInfo()
    info.path = path
    info.file_size = len(data)
    info.res_type = struct.unpack_from("<I", data, 0x00)[0]
    info.version = struct.unpack_from("<i", data, 0x04)[0]
    info.width = struct.unpack_from("<H", data, 0x08)[0]
    info.height = struct.unpack_from("<H", data, 0x0A)[0]
    info.mipmaps = struct.unpack_from("<H", data, 0x0C)[0]
    info.sections = struct.unpack_from("<H", data, 0x0E)[0]
    info.flags = struct.unpack_from("<I", data, 0x10)[0]
    info.user_flags = struct.unpack_from("<I", data, 0x14)[0]
    # extra_mipmaps at 0x18, texture_group at 0x19
    info.bpp_id = data[0x1A]
    info.mip_offset = data[0x1B]
    cmd_sz = struct.unpack_from("<I", data, 0x1C)[0]
    if cmd_sz and 0x20 + cmd_sz <= len(data):
        info.command_string = data[0x20: 0x20 + cmd_sz].decode("ascii", errors="replace")
    else:
        info.command_string = ""
    info.pixel_data_offset = 0x20 + cmd_sz

    return info


# ---------------------------------------------------------------------------
# DDS parser
# ---------------------------------------------------------------------------

class DDSInfo:
    __slots__ = (
        "path", "file_size",
        "width", "height", "mip_count",
        "bpp_id", "fourcc", "flags",
        "pixel_data_offset",
    )

    def __str__(self) -> str:
        lines = [
            f"File     : {os.path.basename(self.path)}  ({self.file_size} bytes)",
            f"Format   : DDS (DirectDraw Surface)",
            f"Dims     : {self.width} × {self.height}",
            f"Mipmaps  : {self.mip_count}",
            f"PixFmt   : [{self.bpp_id}] {BPP_NAMES.get(self.bpp_id, 'Uncompressed RGBA')}",
            f"FourCC   : {self.fourcc!r}",
            f"PixData  : starts at byte 0x{self.pixel_data_offset:04x}",
        ]
        return "\n".join(lines)


def parse_dds(path: str) -> DDSInfo:
    with open(path, "rb") as f:
        data = f.read(128)

    if len(data) < 128 or data[:4] != DDS_MAGIC:
        raise ValueError(f"Not a DDS file (magic={data[:4]!r})")

    info = DDSInfo()
    info.path = path
    info.file_size = os.path.getsize(path)
    info.height = struct.unpack_from("<I", data, 0x0C)[0]
    info.width = struct.unpack_from("<I", data, 0x10)[0]
    info.mip_count = struct.unpack_from("<I", data, 0x1C)[0]
    info.flags = struct.unpack_from("<I", data, 0x08)[0]

    # Pixel format block at offset 0x4C
    info.fourcc = data[0x50:0x54]
    if info.fourcc in FOURCC_TO_BPP:
        info.bpp_id = FOURCC_TO_BPP[info.fourcc]
    else:
        rgb_bits = struct.unpack_from("<I", data, 0x58)[0]
        info.bpp_id = 3 if rgb_bits == 32 else 2
        info.fourcc = b""

    info.pixel_data_offset = 0x7C  # DDS header is always 124 bytes + 4 for magic

    return info


# ---------------------------------------------------------------------------
# Mip-0 DDS extractor
# ---------------------------------------------------------------------------

DDS_HEADER_TEMPLATE = (
    b"DDS "          # magic
    + b"\x7C\x00\x00\x00"  # header size = 124
    + b"\x07\x10\x0A\x00"  # flags: DDSD_CAPS|DDSD_HEIGHT|DDSD_WIDTH|DDSD_PIXELFORMAT|DDSD_MIPMAPCOUNT
    + b"\x00\x00\x00\x00"  # height (filled in)
    + b"\x00\x00\x00\x00"  # width  (filled in)
    + b"\x00\x00\x00\x00"  # pitchOrLinearSize (filled in)
    + b"\x00\x00\x00\x00"  # depth
    + b"\x01\x00\x00\x00"  # mipMapCount = 1
    + b"\x00" * 44         # reserved
    + b"\x20\x00\x00\x00"  # pixel format size = 32
    + b"\x04\x00\x00\x00"  # pf_flags = DDPF_FOURCC
    + b"\x00\x00\x00\x00"  # fourCC (filled in)
    + b"\x00" * 20         # rgb bit counts + masks
    + b"\x00\x10\x00\x00"  # caps1: DDSCAPS_TEXTURE
    + b"\x00\x00\x00\x00"  # caps2
    + b"\x00" * 8          # reserved2
)


def build_dds_header(width: int, height: int, bpp_id: int) -> bytes:
    """Build a minimal DDS header for mip-0 extraction."""
    hdr = bytearray(DDS_HEADER_TEMPLATE)

    struct.pack_into("<I", hdr, 0x0C, height)
    struct.pack_into("<I", hdr, 0x10, width)

    if bpp_id == 4:
        fourcc = b"DXT1"
        linear = max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 8
    elif bpp_id == 5:
        fourcc = b"DXT3"
        linear = max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 16
    elif bpp_id == 6:
        fourcc = b"DXT5"
        linear = max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 16
    elif bpp_id == 3:
        fourcc = b"\x00\x00\x00\x00"
        linear = width * height * 4
        # Switch pf_flags to DDPF_RGBA
        struct.pack_into("<I", hdr, 0x50, 0x00000041)  # DDPF_RGB | DDPF_ALPHAPIXELS
        struct.pack_into("<I", hdr, 0x58, 32)
        struct.pack_into("<I", hdr, 0x5C, 0x00FF0000)
        struct.pack_into("<I", hdr, 0x60, 0x0000FF00)
        struct.pack_into("<I", hdr, 0x64, 0x000000FF)
        struct.pack_into("<I", hdr, 0x68, 0xFF000000)
    else:
        fourcc = b"\x00\x00\x00\x00"
        linear = width * height * 4

    hdr[0x54:0x58] = fourcc
    struct.pack_into("<I", hdr, 0x14, linear)
    return bytes(hdr)


def extract_mip0(src_path: str, out_path: str, info) -> None:
    """Extract the highest-resolution mipmap from a DTX or DDS file and write as DDS."""
    with open(src_path, "rb") as f:
        data = f.read()

    bpp_id = info.bpp_id
    width = info.width
    height = info.height
    offset = info.pixel_data_offset

    mip_size = mip_data_size(width, height, bpp_id)
    if offset + mip_size > len(data):
        mip_size = len(data) - offset  # take what we have

    mip0_bytes = data[offset: offset + mip_size]
    header = build_dds_header(width, height, bpp_id)

    with open(out_path, "wb") as f:
        f.write(header)
        f.write(mip0_bytes)

    print(f"  → Mip-0 written: {out_path}  ({len(header) + len(mip0_bytes)} bytes)")


# ---------------------------------------------------------------------------
# Dispatch: auto-detect format
# ---------------------------------------------------------------------------

def parse_texture(path: str):
    """Parse a texture file, auto-detecting DTX vs DDS."""
    with open(path, "rb") as f:
        magic4 = f.read(4)

    if magic4 == DDS_MAGIC:
        return parse_dds(path), "dds"

    # DTX: res_type at byte 0 is uint32 = 0
    res_type = struct.unpack_from("<I", magic4)[0]
    if res_type == DTX_MAGIC_RES_TYPE:
        return parse_dtx(path), "dtx"

    raise ValueError(f"Unrecognised texture format (magic={magic4!r})")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse LithTech .Tex00p/.dtx/.dds texture files"
    )
    parser.add_argument("paths", nargs="+", help="File(s) or directory to parse")
    parser.add_argument("--extract-mip0", action="store_true",
                        help="Extract mip level 0 as a .dds file alongside the source")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Show extra debug info")
    args = parser.parse_args()

    files_to_process: list[str] = []
    for p in args.paths:
        if os.path.isdir(p):
            for root, _, fns in os.walk(p):
                for fn in fns:
                    if fn.lower().endswith((".tex00p", ".dtx", ".dds")):
                        files_to_process.append(os.path.join(root, fn))
        elif os.path.isfile(p):
            files_to_process.append(p)
        else:
            print(f"[ERROR] Not found: {p}", file=sys.stderr)

    for path in files_to_process:
        print(f"\n{'='*60}")
        try:
            info, fmt = parse_texture(path)
            print(info)
            if args.verbose:
                print(f"  [raw format tag: {fmt}]")
            if args.extract_mip0:
                stem = os.path.splitext(path)[0]
                out = stem + "_mip0.dds"
                extract_mip0(path, out, info)
        except Exception as e:
            print(f"[ERROR] {path}: {e}", file=sys.stderr)

    print(f"\n[DONE] Processed {len(files_to_process)} texture file(s).")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
