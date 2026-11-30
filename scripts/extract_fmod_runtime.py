#!/usr/bin/env python3
"""Extract native FMOD Event System runtime banks (.fev, .fsb, Table/*.csv) from Game.Res00/Game.ResDt to Game/FMOD/.

Why this is required:
  TheRaw.exe (CSoundEventEnv @ VA 0x007F4D40..0x007F4DBC) initializes fmod_event.dll directly
  against the OS filesystem path '.\\Game\\fmod\\data\\' ('totalSound.fev' + '*.fsb'), bypassing
  LithTech's HBEK (.Res00) virtual file system — identical to Scaleform Flash under Interface\\Flash\\.
  Without extracting FMOD\\Data\\* and FMOD\\Table\\* to disk, weapon fire/reload/impact/footstep
  events fail to load because only System.fsb was unpacked in the base S2 Rebirth archive.
"""
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME_DIR = os.path.join(ROOT, "targets", "district-187", "client-rebirth", "Game")
RES00_PATH = os.path.join(GAME_DIR, "Game.Res00")
RESDT_PATH = os.path.join(GAME_DIR, "Game.ResDt")


def extract_fmod_assets() -> dict:
    if not (os.path.exists(RES00_PATH) and os.path.exists(RESDT_PATH)):
        raise FileNotFoundError(f"Missing {RES00_PATH} or {RESDT_PATH}")

    with open(RES00_PATH, "rb") as f:
        b = f.read()
    magic = b[:4]
    if magic != b"HBEK":
        raise ValueError(f"Unexpected archive magic: {magic!r}")

    _ver, str_sz, n_dirs, n_files = struct.unpack_from("<4I", b, 4)
    strtab = b[48 : 48 + str_sz]
    files_off = 48 + str_sz
    dirs_off = files_off + n_files * 48

    def get_cstr(off: int) -> str:
        end = strtab.find(b"\x00", off)
        return strtab[off:end].decode("latin1") if end >= 0 else ""

    extracted = []
    skipped = []
    file_cursor = 0

    with open(RESDT_PATH, "rb") as dt:
        for di in range(n_dirs):
            d_so, _first_child, _next_sib, f_cnt = struct.unpack_from("<4I", b, dirs_off + di * 16)
            dir_rel = get_cstr(d_so)
            is_fmod = dir_rel.lower().startswith("fmod")
            for _ in range(f_cnt):
                rec = b[files_off + file_cursor * 48 : files_off + (file_cursor + 1) * 48]
                file_cursor += 1
                if not is_fmod:
                    continue
                name_str_off, resdt_off, comp_size, uncomp_size, _flags = struct.unpack_from("<IQQQI", rec, 0)
                fname = get_cstr(name_str_off)
                if not fname or fname == ".deleteDirectory" or comp_size < 90:
                    skipped.append((f"{dir_rel}\\{fname}", comp_size, "stub_or_marker"))
                    continue

                out_path = os.path.join(GAME_DIR, dir_rel, fname)
                if os.path.exists(out_path) and os.path.getsize(out_path) >= uncomp_size:
                    skipped.append((f"{dir_rel}\\{fname}", os.path.getsize(out_path), "already_present"))
                    continue

                dt.seek(resdt_off)
                comp = dt.read(comp_size)
                try:
                    raw = zlib.decompress(comp)
                except zlib.error as exc:
                    skipped.append((f"{dir_rel}\\{fname}", comp_size, f"zlib_err:{exc}"))
                    continue

                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                with open(out_path, "wb") as out_f:
                    out_f.write(raw)
                extracted.append((f"{dir_rel}\\{fname}", len(raw)))

    return {"extracted": extracted, "skipped": skipped}


def main() -> int:
    res = extract_fmod_assets()
    total_mb = sum(sz for _, sz in res["extracted"]) / (1024 * 1024)
    print(f"[+] Extracted {len(res['extracted'])} FMOD runtime files ({total_mb:.2f} MB) -> {os.path.join(GAME_DIR, 'FMOD')}")
    for rel, sz in res["extracted"]:
        print(f"  [OK] {rel:42s} ({sz:,} bytes)")
    for rel, sz, reason in res["skipped"]:
        print(f"  [--] {rel:42s} ({sz:,} bytes, {reason})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
