#!/usr/bin/env python3
"""
District 187 — PT-BR String Database Deploy
============================================
Loads the game's active Turkey/TheRaw.Strdb00p (SKDB v2), applies PT-BR
translations from localization_map_tr_pt_en.json (2651 entries), rebuilds
the binary, and writes it back to Game/StringDatabase/Turkey/TheRaw.Strdb00p.

Usage:
    python scripts/d187_deploy_ptbr.py [--dry-run] [--stats]
"""

import argparse
import json
import os
import shutil
import struct
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE_STRDB = os.path.join(ROOT, "targets", "district-187", "client-rebirth",
                            "Game", "StringDatabase", "Turkey", "TheRaw.Strdb00p")
BACKUP_STRDB = os.path.join(ROOT, "targets", "district-187", "client-rebirth",
                             "Game", "StringDatabase", "Turkey", "TheRaw.Strdb00p.bak")
LOC_MAP = os.path.join(ROOT, "targets", "district-187", "data",
                       "localization_map_tr_pt_en.json")
OUTPUT_STRDB = os.path.join(ROOT, "targets", "district-187", "extracted",
                            "TheRaw_PTBR_full.Strdb00p")


def parse_skdb(raw: bytes):
    magic, ver, num_ids, num_ids_plus_vals, num_voices, pool_bytes = struct.unpack_from("<4s5I", raw, 0)
    assert magic == b"SKDB" and ver == 2, f"Expected SKDB v2, got {magic!r} v{ver}"
    num_wvals = num_ids_plus_vals - num_ids
    pool = raw[24:24 + pool_bytes]
    pos = 0

    ids = []
    for _ in range(num_ids):
        end = pool.find(b"\x00", pos)
        ids.append(pool[pos:end].decode("ascii"))
        pos += (len(ids[-1]) + 4) & ~3

    wvals = []
    for _ in range(num_wvals):
        end = pos
        while end + 1 < len(pool):
            if pool[end:end + 2] == b"\x00\x00":
                break
            end += 2
        wvals.append(pool[pos:end].decode("utf-16le"))
        wlen = (end - pos) // 2
        pos += (wlen * 2 + 5) & ~3

    voices = []
    for _ in range(num_voices):
        end = pool.find(b"\x00", pos)
        voices.append(pool[pos:end].decode("ascii"))
        pos += (len(voices[-1]) + 4) & ~3

    table = []
    toff = 24 + pool_bytes
    for i in range(num_ids):
        vi, vci = struct.unpack_from("<ii", raw, toff + i * 8)
        table.append((vi, vci))

    return ids, wvals, voices, table


def build_skdb(ids, wvals, voices, table) -> bytes:
    chunks = []
    for s in ids:
        b = s.encode("ascii")
        aligned = (len(b) + 4) & ~3
        chunks.append(b + b"\x00" * (aligned - len(b)))
    for s in wvals:
        b = s.encode("utf-16le")
        aligned = (len(b) + 5) & ~3
        chunks.append(b + b"\x00" * (aligned - len(b)))
    for s in voices:
        b = s.encode("ascii")
        aligned = (len(b) + 4) & ~3
        chunks.append(b + b"\x00" * (aligned - len(b)))
    pool = b"".join(chunks)
    hdr = struct.pack("<4s5I", b"SKDB", 2, len(ids), len(ids) + len(wvals), len(voices), len(pool))
    tbl = b"".join(struct.pack("<ii", vi, vci) for vi, vci in table)
    return hdr + pool + tbl


def load_ptbr_map(loc_path: str) -> dict:
    with open(loc_path, encoding="utf-8") as f:
        loc = json.load(f)
    result = {}
    for entry in loc.get("strings", []):
        k = entry.get("key", "")
        pt = entry.get("pt", "")
        if k and pt and pt.strip():
            result[k] = pt
    return result


def main():
    parser = argparse.ArgumentParser(description="Deploy PT-BR strings into District 187")
    parser.add_argument("--dry-run", action="store_true", help="Build but don't overwrite the live file")
    parser.add_argument("--stats", action="store_true", help="Print per-category translation stats")
    parser.add_argument("--restore", action="store_true", help="Restore backup (undo deploy)")
    args = parser.parse_args()

    if args.restore:
        if not os.path.exists(BACKUP_STRDB):
            print("[!] No backup found — nothing to restore.")
            sys.exit(1)
        shutil.copy2(BACKUP_STRDB, SOURCE_STRDB)
        print(f"[+] Restored: {SOURCE_STRDB}")
        return

    with open(SOURCE_STRDB, "rb") as f:
        original = f.read()

    ids, wvals, voices, table = parse_skdb(original)
    ptbr_map = load_ptbr_map(LOC_MAP)

    # Build id->table_index mapping
    id_to_idx = {iid: i for i, iid in enumerate(ids)}

    # Apply PT-BR translations — replace wvals in-place
    wvals_new = list(wvals)
    replaced = 0
    skipped_empty = 0
    skipped_missing = 0

    for key, pt_val in ptbr_map.items():
        if key not in id_to_idx:
            skipped_missing += 1
            continue
        idx = id_to_idx[key]
        vi, _ = table[idx]
        if vi < 0:
            skipped_empty += 1
            continue
        # Encode check: reject values with chars that can't survive utf-16le round-trip
        try:
            pt_val.encode("utf-16le")
        except (UnicodeEncodeError, UnicodeDecodeError):
            skipped_empty += 1
            continue
        wvals_new[vi] = pt_val
        replaced += 1

    new_binary = build_skdb(ids, wvals_new, voices, table)

    # Always write to extracted/ output
    os.makedirs(os.path.dirname(OUTPUT_STRDB), exist_ok=True)
    with open(OUTPUT_STRDB, "wb") as f:
        f.write(new_binary)

    print(f"[+] Built PT-BR strDB: {replaced}/{len(ptbr_map)} strings replaced")
    print(f"    skipped (key not in strDB): {skipped_missing}")
    print(f"    skipped (no value slot):    {skipped_empty}")
    print(f"    original size: {len(original):,} bytes → new size: {len(new_binary):,} bytes")
    print(f"    written to:    {OUTPUT_STRDB}")

    if args.stats:
        from collections import defaultdict
        cats: dict = defaultdict(lambda: [0, 0])
        for key in ids:
            prefix = key.split("_")[0]
            cats[prefix][0] += 1
            if key in ptbr_map:
                cats[prefix][1] += 1
        print(f"\n{'Category':<25} {'Total':>6} {'Translated':>11} {'Pct':>6}")
        print("-" * 54)
        for cat in sorted(cats, key=lambda c: -cats[c][0]):
            tot, hit = cats[cat]
            print(f"  {cat:<23} {tot:>6d} {hit:>11d} {hit/tot*100:>5.0f}%")

    if args.dry_run:
        print("[~] Dry-run — live file NOT modified.")
        return

    # Backup original then deploy
    if not os.path.exists(BACKUP_STRDB):
        shutil.copy2(SOURCE_STRDB, BACKUP_STRDB)
        print(f"[+] Backup saved: {BACKUP_STRDB}")

    shutil.copy2(OUTPUT_STRDB, SOURCE_STRDB)
    print(f"[+] Deployed: {SOURCE_STRDB}")
    print("[+] Restart TheRaw.exe to apply the new PT-BR strings.")
    print("    To undo: python scripts/d187_deploy_ptbr.py --restore")


if __name__ == "__main__":
    main()
