#!/usr/bin/env python3
"""
District 187: Sin Streets — GADB v3 Complete Extractor & Character HRECORD Mapper

Input:  targets/district-187/extracted/TheRaw_CleanMaps.Gamdb00p
        targets/district-187/client-rebirth/Game/Database/TheRaw.Gamdb00p  (fallback)
Output: targets/district-187/data/gadb_items.json
        (also prints character HRECORD table to stdout)

Extracts ALL records from every table, tracking the GADB byte-offset (== HRECORD in
LithTech Jupiter EX runtime) for each record so the mock server and gateway can fill
NetClientData + 0x6C + teamIdx * 0x48 with a real avatar HRECORD instead of 0.

GADB v3 layout (GameDatabase.dll 0x1000B772):
  28-byte header : magic='GADB', version=3, str_pool_size, n_cats, n_recs, n_attrs, n_vals
  String pool    : str_pool_size bytes (null-terminated UTF-8 / CP949 strings)
  Body offset 0x1C + str_pool_size:
      uint32  cat_count
      per category:
        uint32  name_off, uint32  record_count
        per record:   <-- byte offset here == HRECORD
          uint32  name_off, uint32  attrib_count
          per attribute:
            uint32  name_off, uint32  attr_type, uint32  attr_usage, uint32  value_count
            uint32[value_count] values
              type 1  = float32
              type 2  = int32
              type 3  = RecordLink (uint32 — raw byte offset of the target record)
              type 4-8 = string pool offset -> str
              type 9-11 = multi-uint32 (Vector2/3/4)

HRECORD semantics in runtime (GameServer.dll 0x1004D020 ClientData::GetBaseModel):
  NetClientData+0x6C + teamIdx*0x48 holds an HRECORD for the Avatar piece.
  HRECORD == file byte-offset of the record block.
  GetBaseModel() reads attribute "BaseModel" (RecordLink -> Character/Models record)
  then ModelsDB::GetModelFilename(0x1010C1E0) reads attribute "ModelFile" (string).
"""

import json
import os
import struct
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

GADB_PATHS = [
    os.path.join(ROOT_DIR, "targets", "district-187", "extracted", "TheRaw_CleanMaps.Gamdb00p"),
    os.path.join(ROOT_DIR, "targets", "district-187", "client-rebirth", "Game", "Database", "TheRaw.Gamdb00p"),
    os.path.join(ROOT_DIR, "targets", "district-187", "client-rebirth", "Database", "TheRaw.Gamdb00p"),
]

OUT_JSON = os.path.join(ROOT_DIR, "targets", "district-187", "data", "gadb_items.json")

ATTR_TYPE_NAMES = {
    0: "Bool", 1: "Float32", 2: "Int32", 3: "RecordLink",
    4: "String", 5: "WString", 6: "StringRes", 7: "StringTable", 8: "StringPath",
    9: "Vector2", 10: "Vector3", 11: "Vector4",
}

# Character slot categories we care about for HRECORD mapping
CHARACTER_SLOT_CATS = {
    "00_Avatar": "avatar",
    "01_Hair":   "hair",
    "02_Body":   "body",
    "03_Leg":    "leg",
    "04_Eye":    "eye",
    "05_Mask":   "mask",
    "06_FaceMask": "face_mask",
}

# Attributes we always want to capture on character records
MODEL_ATTRS = {"BaseModel", "ModelFile", "GroupID", "group_id", "GroupId",
               "ItemGroupId", "ItemID", "ItemId", "DisplayName", "Name"}


def find_gadb():
    for p in GADB_PATHS:
        if os.path.exists(p):
            return p
    return None


def parse_gadb_full(path: str) -> dict:
    """
    Full parse of a GADB v3 file. Returns:
      {
        "header": {...},
        "categories": {
          cat_name: {
            rec_name: {
              "hrecord": int,       # byte offset of this record in the file
              "attrs": {attr_name: {"type": int, "value": ...}, ...}
            }, ...
          }, ...
        }
      }
    """
    with open(path, "rb") as f:
        data = f.read()

    magic, version, str_sz, n_cat, n_rec, n_attr, n_val = struct.unpack_from("<4s6I", data, 0)
    if magic != b"GADB" or version != 3:
        raise ValueError(f"Not a GADB v3 file: magic={magic!r} version={version}")

    str_pool = data[28: 28 + str_sz]

    def get_str(off: int) -> str:
        if off >= len(str_pool):
            return f"<OOB:{off}>"
        end = str_pool.find(b"\x00", off)
        end = len(str_pool) if end == -1 else end
        raw = str_pool[off:end]
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("cp949", errors="replace")

    pos = 28 + str_sz
    cat_cnt = struct.unpack_from("<I", data, pos)[0]
    pos += 4

    categories = {}

    for _ in range(cat_cnt):
        c_name_off, r_cnt = struct.unpack_from("<II", data, pos)
        pos += 8
        c_name = get_str(c_name_off)
        records = {}

        for _ in range(r_cnt):
            rec_start_offset = pos       # <-- this IS the HRECORD value
            r_name_off, a_cnt = struct.unpack_from("<II", data, pos)
            pos += 8
            r_name = get_str(r_name_off)

            attrs = {}
            for _ in range(a_cnt):
                a_name_off, a_type, a_usage, v_cnt = struct.unpack_from("<4I", data, pos)
                pos += 16
                a_name = get_str(a_name_off)

                vals = []
                for _ in range(v_cnt):
                    raw_u32 = struct.unpack_from("<I", data, pos)[0]
                    if 4 <= a_type <= 8:
                        vals.append(get_str(raw_u32))
                    elif a_type == 1:
                        vals.append(round(struct.unpack_from("<f", data, pos)[0], 6))
                    elif a_type == 2:
                        vals.append(struct.unpack_from("<i", data, pos)[0])
                    else:
                        vals.append(raw_u32)   # RecordLink = raw offset; Vector = raw ints
                    pos += 4

                val = vals[0] if len(vals) == 1 else vals
                attrs[a_name] = {"type": a_type, "type_name": ATTR_TYPE_NAMES.get(a_type, "?"), "value": val}

            records[r_name] = {
                "hrecord": rec_start_offset,
                "attrs": attrs,
            }
        categories[c_name] = records

    return {
        "source": os.path.relpath(path, ROOT_DIR).replace("\\", "/"),
        "file_size": len(data),
        "parsed_bytes": pos,
        "byte_exact": pos == len(data),
        "header": {
            "magic": magic.decode("ascii"),
            "version": version,
            "string_pool_bytes": str_sz,
            "num_categories": n_cat,
            "num_records": n_rec,
            "num_attributes": n_attr,
            "num_values": n_val,
        },
        "categories": categories,
    }


def build_character_catalog(parsed: dict) -> dict:
    """
    Builds a structured catalog of all Character/PlayerPiece items:
      - Tracks per-slot records with their HRECORD
      - Resolves BaseModel -> ModelFile chain through RecordLinks

    Returns:
      {
        "hrecord_to_model": {hrecord_int: model_path_str, ...},
        "slots": {
          "police_man_avatar": [{hrecord, record_name, model_path, ...}, ...],
          ...
        },
        "default_avatars": {
          "police_male": {"hrecord": int, "model_path": str, ...},
          "gangster_male": {"hrecord": int, "model_path": str, ...},
          "police_female": {"hrecord": int, "model_path": str, ...},
          "gangster_female": {"hrecord": int, "model_path": str, ...},
        }
      }
    """
    cats = parsed["categories"]

    # Build a quick lookup: hrecord offset -> record attrs (for resolving RecordLinks)
    # We need to look up ModelFile from Character/Models records
    hrecord_attrs_lookup = {}
    for cat_name, records in cats.items():
        for rec_name, rec in records.items():
            hrecord_attrs_lookup[rec["hrecord"]] = {
                "cat": cat_name, "name": rec_name, "attrs": rec["attrs"]
            }

    def resolve_model_file(attrs: dict) -> str:
        """Resolve ModelFile string from attrs, following RecordLink if needed."""
        # Direct ModelFile string
        mf = attrs.get("ModelFile")
        if mf and mf["type"] in (4, 5, 6, 7, 8) and isinstance(mf["value"], str):
            path = mf["value"].strip()
            if path:
                return path

        # BaseModel RecordLink -> target record -> ModelFile
        bm = attrs.get("BaseModel")
        if bm and bm["type"] == 3:
            target_offset = bm["value"]
            target = hrecord_attrs_lookup.get(target_offset)
            if target:
                return resolve_model_file(target["attrs"])

        return ""

    def get_group_id(attrs: dict) -> int:
        for key in ("GroupID", "group_id", "GroupId", "ItemGroupId", "ItemID"):
            v = attrs.get(key)
            if v and v["type"] == 2:
                return v["value"]
        return 0

    # Collect all character player piece slots
    slots = {}
    hrecord_to_model = {}

    faction_map = {
        "00_Police":   "police",
        "01_Gangster": "gangster",
    }
    gender_map = {
        "Man":   "male",
        "Woman": "female",
    }

    player_piece_prefix = "Character/PlayerPiece/"

    for cat_name, records in cats.items():
        if not cat_name.startswith(player_piece_prefix):
            continue
        # e.g. "Character/PlayerPiece/00_Police/Man/00_Avatar"
        rest = cat_name[len(player_piece_prefix):]
        parts = rest.split("/")
        if len(parts) < 3:
            continue
        faction_raw, gender_raw, slot_raw = parts[0], parts[1], parts[2]
        faction = faction_map.get(faction_raw, faction_raw.lower())
        gender = gender_map.get(gender_raw, gender_raw.lower())
        slot = CHARACTER_SLOT_CATS.get(slot_raw, slot_raw.lower())

        slot_key = f"{faction}_{gender}_{slot}"
        slot_entries = []

        for rec_name, rec in records.items():
            hrecord = rec["hrecord"]
            attrs = rec["attrs"]
            model_path = resolve_model_file(attrs)
            group_id = get_group_id(attrs)

            entry = {
                "hrecord": hrecord,
                "record_name": rec_name,
                "faction": faction,
                "gender": gender,
                "slot": slot,
                "model_path": model_path,
                "group_id": group_id,
            }
            slot_entries.append(entry)
            if model_path:
                hrecord_to_model[hrecord] = model_path

        slots[slot_key] = slot_entries

    # Determine default avatars (first entry in each faction/gender avatar slot)
    default_avatars = {}
    for combo, (faction, gender) in [
        ("police_male",    ("police",    "male")),
        ("police_female",  ("police",    "female")),
        ("gangster_male",  ("gangster",  "male")),
        ("gangster_female",("gangster",  "female")),
    ]:
        key = f"{faction}_{gender}_avatar"
        entries = slots.get(key, [])
        if entries:
            # Pick the first entry that has a model path, or just the first
            chosen = next((e for e in entries if e["model_path"]), entries[0])
            default_avatars[combo] = chosen

    return {
        "hrecord_to_model": {str(k): v for k, v in hrecord_to_model.items()},
        "slots": slots,
        "default_avatars": default_avatars,
    }


def build_items_summary(parsed: dict) -> dict:
    """
    Builds a flat item catalog from Functionality/* categories
    (the actual in-game shop items with GroupID).
    Maps item_group_id -> {name, type, hrecord}.
    """
    cats = parsed["categories"]
    items = {}

    func_prefix = "Functionality/"
    for cat_name, records in cats.items():
        if not cat_name.startswith(func_prefix):
            continue
        for rec_name, rec in records.items():
            attrs = rec["attrs"]
            # Try to get a GroupID or ItemID
            group_id = None
            for key in ("GroupID", "group_id", "ItemGroupId", "ItemID"):
                v = attrs.get(key)
                if v and v["type"] == 2 and v["value"] != 0:
                    group_id = v["value"]
                    break
            if group_id is None:
                continue
            items[group_id] = {
                "record_name": rec_name,
                "category": cat_name,
                "hrecord": rec["hrecord"],
            }

    return items


def main():
    sys.stdout.reconfigure(encoding="utf-8")

    gadb_path = find_gadb()
    if not gadb_path:
        print("[!] GADB file not found. Checked:")
        for p in GADB_PATHS:
            print(f"    {p}")
        sys.exit(1)

    print(f"[+] Parsing GADB: {gadb_path}")
    parsed = parse_gadb_full(gadb_path)
    h = parsed["header"]
    print(f"    {parsed['file_size']:,} B | exact={parsed['byte_exact']} | "
          f"cats={h['num_categories']} recs={h['num_records']} "
          f"attrs={h['num_attributes']} vals={h['num_values']}")

    char_catalog = build_character_catalog(parsed)
    items_catalog = build_items_summary(parsed)

    # Print character HRECORD summary
    print("\n--- Character/PlayerPiece HRECORD Summary ---")
    for combo, info in sorted(char_catalog["default_avatars"].items()):
        print(f"  default_{combo:20s}: HRECORD=0x{info['hrecord']:08X} ({info['hrecord']:>10d})"
              f"  model={info['model_path'] or '(none)'}")

    print("\n--- All Avatar Slots ---")
    for slot_key in sorted(char_catalog["slots"].keys()):
        if "_avatar" not in slot_key:
            continue
        entries = char_catalog["slots"][slot_key]
        print(f"\n  [{slot_key}] ({len(entries)} entries)")
        for e in entries:
            print(f"    {e['record_name']:30s} HRECORD=0x{e['hrecord']:08X}  "
                  f"group_id={e['group_id']}  model={e['model_path'] or '(none)'}")

    print("\n--- All Body Slots ---")
    for slot_key in sorted(char_catalog["slots"].keys()):
        if "_body" not in slot_key:
            continue
        entries = char_catalog["slots"][slot_key]
        print(f"\n  [{slot_key}] ({len(entries)} entries)")
        for e in entries[:5]:  # first 5 only
            print(f"    {e['record_name']:30s} HRECORD=0x{e['hrecord']:08X}  model={e['model_path'] or '(none)'}")
        if len(entries) > 5:
            print(f"    ... (+{len(entries)-5} more)")

    # Count total slot entries
    total_char_entries = sum(len(v) for v in char_catalog["slots"].values())
    print(f"\n  Total character slot entries: {total_char_entries}")
    print(f"  Total HRECORD->model mappings: {len(char_catalog['hrecord_to_model'])}")
    print(f"  Total Functionality items with GroupID: {len(items_catalog)}")

    # Build output JSON
    output = {
        "source": parsed["source"],
        "header": parsed["header"],
        "character_catalog": char_catalog,
        "items_catalog": items_catalog,
        "usage_notes": {
            "NetClientData_avatar_offset": "0x6C + teamIdx * 0x48",
            "HRECORD_is": "byte offset of the record block in the .Gamdb00p file",
            "police_team_index": 0,
            "gangster_team_index": 1,
            "default_police_male_hrecord": char_catalog["default_avatars"].get("police_male", {}).get("hrecord", 0),
            "default_gangster_male_hrecord": char_catalog["default_avatars"].get("gangster_male", {}).get("hrecord", 0),
            "default_police_female_hrecord": char_catalog["default_avatars"].get("police_female", {}).get("hrecord", 0),
            "default_gangster_female_hrecord": char_catalog["default_avatars"].get("gangster_female", {}).get("hrecord", 0),
        }
    }

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\n[+] Saved to: {OUT_JSON}")


if __name__ == "__main__":
    main()
