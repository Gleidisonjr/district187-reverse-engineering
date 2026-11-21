#!/usr/bin/env python3
"""
parse_world00p_complete.py — LithTech Jupiter EX .World00p Full-Entity Parser
=============================================================================
Extends inspect_world00p.py to extract ALL named entity types from D187 maps.

For each named entity found in the binary string table, extracts:
  - Class name (the entity name string)
  - Object type (inferred from naming convention)
  - Position (x, y, z) — floats at Pos\x00 anchor
  - Rotation (rx, ry, rz) — floats at Rotation\x00 anchor
  - Dims (dx, dy, dz) — floats at Dims\x00 anchor (trigger volumes)
  - All other named float/string properties within the entity window

Object types detected:
  - GameStartPoint      (spawn points, team 0/1)
  - BombZoneTrigger     (C4 plant sites A/B)
  - CarryObjectArea     (bank heist loot zones)
  - WorldModel          (static geometry — props, walls, crates)
  - PhysicsBSP          (physics-enabled BSP brush)
  - Ladder              (climbable ladder volumes)
  - DeadZone            (kill / out-of-bounds volumes)
  - Sky_*               (sky/environment reference)
  - AmbientLight        (ambient light source)
  - DirectionalLight    (directional light — sun/moon)
  - PointLight          (point light source)
  - SoundFX / Sound     (ambient audio emitter)
  - ParticleSystem      (visual effects emitter)
  - Trigger / TriggerZone (generic trigger volume)
  - AINode / AIVolume   (bot/AI navigation hints)
  - SpawnPoint          (generic spawn)
  - PrefabRef           (referenced prefab object)
  - Bomb_WorldModel     (C4 bomb prop model)

Input:  targets/district-187/client-rebirth/Game/Worlds/*.World00p
Output: targets/district-187/data/maps/<mapname>_full.json (per map)
        targets/district-187/data/world_entity_catalog.json (all maps combined)
"""

import os
import sys
import re
import struct
import math
import json
import argparse
from typing import Dict, Any, List, Optional, Tuple

sys.stdout.reconfigure(encoding='utf-8')

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORLDS_DIR = os.path.join(BASE_DIR, "targets", "district-187", "client-rebirth", "Game", "Worlds")
DATA_DIR   = os.path.join(BASE_DIR, "targets", "district-187", "data", "maps")
os.makedirs(DATA_DIR, exist_ok=True)

# ── Object class taxonomy ─────────────────────────────────────────────────────
# Maps entity name prefix → (class_type, human_label)
ENTITY_CLASS_MAP = [
    # (regex_pattern, class_type, human_label)
    (re.compile(rb'GameStartPoint(?:Team)?_([01])_(\d{2})\x00'),       "SpawnPoint",         "Spawn Point"),
    (re.compile(rb'BombZoneTrigger(?:0[0-9]|[AB])\x00'),               "BombSite",           "Bomb Site"),
    (re.compile(rb'BombZone\x00'),                                       "BombSite",           "Bomb Site"),
    (re.compile(rb'CarryObjectArea[A-Za-z0-9_]*\x00'),                  "CarryArea",          "Carry Object Area"),
    (re.compile(rb'Bomb_WorldModel\x00'),                                "BombProp",           "Bomb Prop"),
    (re.compile(rb'Ladder\d+\x00'),                                      "Ladder",             "Ladder Volume"),
    (re.compile(rb'DeadZone\d+\x00'),                                    "DeadZone",           "Dead Zone"),
    (re.compile(rb'PhysicsBSP\x00'),                                     "PhysicsBSP",         "Physics BSP"),
    (re.compile(rb'Sky_[A-Za-z0-9_.]+\x00'),                            "SkyRef",             "Sky Reference"),
    (re.compile(rb'WorldModel\d*\x00'),                                  "WorldModel",         "World Model"),
    (re.compile(rb'AmbientLight\d*\x00'),                                "AmbientLight",       "Ambient Light"),
    (re.compile(rb'DirectionalLight\d*\x00'),                            "DirectionalLight",   "Directional Light"),
    (re.compile(rb'PointLight\d*\x00'),                                  "PointLight",         "Point Light"),
    (re.compile(rb'SoundFX\d*\x00'),                                     "SoundFX",            "Sound Emitter"),
    (re.compile(rb'Sound\d*\x00'),                                       "Sound",              "Sound Emitter"),
    (re.compile(rb'ParticleSystem\d*\x00'),                              "ParticleSystem",     "Particle System"),
    (re.compile(rb'TriggerZone\d*\x00'),                                 "TriggerZone",        "Trigger Zone"),
    (re.compile(rb'Trigger\d*\x00'),                                     "Trigger",            "Trigger"),
    (re.compile(rb'AINode\d*\x00'),                                      "AINode",             "AI Navigation Node"),
    (re.compile(rb'AIVolume\d*\x00'),                                    "AIVolume",           "AI Navigation Volume"),
    (re.compile(rb'SpawnPoint\d*\x00'),                                  "SpawnPoint",         "Generic Spawn"),
    (re.compile(rb'PrefabRef\d*\x00'),                                   "PrefabRef",          "Prefab Reference"),
    (re.compile(rb'NavPoint\d*\x00'),                                    "NavPoint",           "Nav Waypoint"),
    (re.compile(rb'Waypoint\d*\x00'),                                    "Waypoint",           "Waypoint"),
    (re.compile(rb'VolumeBrush\d*\x00'),                                 "VolumeBrush",        "Volume Brush"),
    (re.compile(rb'ZoneTrigger\d*\x00'),                                 "ZoneTrigger",        "Zone Trigger"),
]

# ── Property key anchors to scan for ─────────────────────────────────────────
PROP_ANCHORS = {
    b'Pos\x00':         ('pos',      'vec3',   4),
    b'Rotation\x00':    ('rotation', 'vec3',   9),
    b'Dims\x00':        ('dims',     'vec3',   5),
    b'Scale\x00':       ('scale',    'vec3',   6),
    b'Color\x00':       ('color',    'vec3',   6),
    b'Radius\x00':      ('radius',   'float',  7),
    b'Intensity\x00':   ('intensity','float',  10),
    b'Width\x00':       ('width',    'float',  6),
    b'Height\x00':      ('height',   'float',  7),
    b'Length\x00':      ('length',   'float',  7),
    b'Team\x00':        ('team',     'uint32', 5),
    b'Type\x00':        ('type',     'uint32', 5),
}

# ── Coordinate sanity bounds for LithTech Jupiter EX ─────────────────────────
COORD_MIN = -100000.0
COORD_MAX =  100000.0

def _is_valid_coord(v: float) -> bool:
    return COORD_MIN < v < COORD_MAX and not math.isnan(v) and not math.isinf(v)

def _try_read_floats(data: bytes, offset: int, n: int = 3) -> Optional[Tuple]:
    """Try reading n IEEE-754 floats from offset. Return tuple or None."""
    end = offset + n * 4
    if end > len(data):
        return None
    try:
        vals = struct.unpack(f'<{n}f', data[offset:end])
        if all(_is_valid_coord(v) for v in vals):
            return tuple(round(v, 3) for v in vals)
        return None
    except struct.error:
        return None

def _try_read_uint32(data: bytes, offset: int) -> Optional[int]:
    if offset + 4 > len(data):
        return None
    try:
        return struct.unpack('<I', data[offset:offset+4])[0]
    except struct.error:
        return None

def _find_prop(data: bytes, entity_start: int, entity_end: int, key: bytes) -> int:
    """Find a property key within [entity_start, entity_end]. Returns offset of data after key, or -1."""
    pos = data.find(key, entity_start, entity_end)
    return pos + len(key) if pos != -1 else -1

def _get_vec3(data: bytes, start: int, end: int, key: bytes) -> Optional[Tuple[float, float, float]]:
    """Scan for key within window, then try several byte offsets for a valid vec3."""
    p = _find_prop(data, start, end, key)
    if p == -1:
        return None
    # Try direct and with 0..7 extra byte offsets
    for skip in range(8):
        result = _try_read_floats(data, p + skip, 3)
        if result is not None:
            return result
    return None

def _get_float(data: bytes, start: int, end: int, key: bytes) -> Optional[float]:
    p = _find_prop(data, start, end, key)
    if p == -1:
        return None
    for skip in range(4):
        try:
            v = struct.unpack('<f', data[p+skip:p+skip+4])[0]
            if _is_valid_coord(v) and abs(v) > 0:
                return round(v, 3)
        except:
            pass
    return None

def _get_uint32(data: bytes, start: int, end: int, key: bytes) -> Optional[int]:
    p = _find_prop(data, start, end, key)
    if p == -1:
        return None
    result = _try_read_uint32(data, p)
    if result is not None and result < 65536:
        return result
    return None

def _extract_entity_props(data: bytes, name_start: int, name_end: int, name: str) -> Dict[str, Any]:
    """
    Given the byte range [name_start, name_end] where the entity name lives,
    scan forward (and slightly backward) up to WINDOW bytes for property keys.
    Returns a dict of extracted properties.
    """
    # Window: from the name start to some max distance ahead
    WINDOW = 512
    scan_start = name_start
    scan_end   = min(len(data), name_end + WINDOW)

    props: Dict[str, Any] = {}

    # --- Position ---
    pos = _get_vec3(data, scan_start, scan_end, b'Pos\x00')
    if pos:
        props['pos'] = {'x': pos[0], 'y': pos[1], 'z': pos[2]}

    # --- Rotation ---
    rot = _get_vec3(data, scan_start, scan_end, b'Rotation\x00')
    if rot:
        props['rotation'] = {'rx': rot[0], 'ry': rot[1], 'rz': rot[2]}

    # --- Dimensions (trigger/zone volumes) ---
    dims = _get_vec3(data, scan_start, scan_end, b'Dims\x00')
    if dims and all(v > 0 for v in dims):
        props['dims'] = {'dx': dims[0], 'dy': dims[1], 'dz': dims[2]}

    # --- Scale ---
    scale = _get_vec3(data, scan_start, scan_end, b'Scale\x00')
    if scale and any(abs(v - 1.0) > 0.001 for v in scale):
        props['scale'] = {'sx': scale[0], 'sy': scale[1], 'sz': scale[2]}

    # --- Color (lights) ---
    color = _get_vec3(data, scan_start, scan_end, b'Color\x00')
    if color and all(0.0 <= v <= 1.0 for v in color):
        props['color'] = {'r': color[0], 'g': color[1], 'b': color[2]}

    # --- Radius ---
    radius = _get_float(data, scan_start, scan_end, b'Radius\x00')
    if radius and radius > 0:
        props['radius'] = radius

    # --- Intensity ---
    intensity = _get_float(data, scan_start, scan_end, b'Intensity\x00')
    if intensity is not None:
        props['intensity'] = intensity

    # --- Team (spawn points) ---
    team_val = _get_uint32(data, scan_start, scan_end, b'Team\x00')
    if team_val is not None and team_val in (0, 1, 2):
        props['team'] = team_val

    # --- Type ---
    type_val = _get_uint32(data, scan_start, scan_end, b'Type\x00')
    if type_val is not None:
        props['type'] = type_val

    return props

def _classify_entity(name: str) -> Tuple[str, str]:
    """
    Classify an entity name into (class_type, human_label).
    Uses prefix matching before falling back to 'Unknown'.
    """
    for pattern, cls, label in ENTITY_CLASS_MAP:
        encoded = name.encode('ascii', 'replace') + b'\x00'
        if pattern.match(encoded):
            return cls, label

    # Fallback prefix rules
    n_lower = name.lower()
    if 'spawn' in n_lower:        return 'SpawnPoint', 'Spawn Point'
    if 'bomb' in n_lower:         return 'BombSite', 'Bomb Site'
    if 'light' in n_lower:        return 'Light', 'Light Source'
    if 'sound' in n_lower:        return 'Sound', 'Sound Emitter'
    if 'trigger' in n_lower:      return 'Trigger', 'Trigger Volume'
    if 'ladder' in n_lower:       return 'Ladder', 'Ladder'
    if 'sky' in n_lower:          return 'SkyRef', 'Sky Reference'
    if 'world' in n_lower:        return 'WorldModel', 'World Model'
    if 'physics' in n_lower:      return 'PhysicsBSP', 'Physics BSP'
    if 'dead' in n_lower:         return 'DeadZone', 'Dead Zone'
    if 'zone' in n_lower:         return 'Zone', 'Zone Volume'
    if 'ai' in n_lower:           return 'AINode', 'AI Node'
    if 'carry' in n_lower:        return 'CarryArea', 'Carry Area'
    if 'prefab' in n_lower:       return 'PrefabRef', 'Prefab Reference'
    if 'particle' in n_lower:     return 'ParticleSystem', 'Particle System'
    if 'fx' in n_lower:           return 'FXEmitter', 'FX Emitter'
    if 'nav' in n_lower:          return 'NavPoint', 'Nav Point'
    if 'waypoint' in n_lower:     return 'Waypoint', 'Waypoint'

    return 'Unknown', 'Unknown Object'

def _build_entity_scan_patterns():
    """
    Build a combined regex that matches all named entity patterns.
    Returns the compiled pattern.
    """
    # Match: an ASCII identifier (letters, digits, underscores, dots, hyphens)
    # that starts with a capital letter and is at least 4 chars, followed by \x00
    return re.compile(
        rb'(?<![A-Za-z0-9_.])'           # not part of longer word
        rb'([A-Z][A-Za-z0-9_.]{3,63})'   # entity name: Capitalized, 4-64 chars
        rb'\x00',                          # null terminator
        re.DOTALL
    )

# Known property key bytes that come AFTER entity names — used as a heuristic
# to confirm we're at an entity record (not mid-BSP data)
_PROP_KEYS = [b'Pos\x00', b'Rotation\x00', b'Dims\x00', b'Team\x00',
              b'Color\x00', b'Radius\x00', b'Scale\x00']

def _entity_name_has_props_nearby(data: bytes, name_end: int, window: int = 400) -> bool:
    """Return True if any known property key appears within `window` bytes after the name."""
    scan_end = min(len(data), name_end + window)
    segment  = data[name_end:scan_end]
    for key in _PROP_KEYS:
        if key in segment:
            return True
    return False

def _deduplicate_entities(entities: List[Dict]) -> List[Dict]:
    """Deduplicate by name (keep last occurrence which tends to have better data)."""
    seen: Dict[str, Dict] = {}
    for e in entities:
        seen[e['name']] = e
    return list(seen.values())

def _extract_spawn_team(name: str) -> Tuple[Optional[int], Optional[int]]:
    """Parse team and index from GameStartPoint names."""
    m = re.match(r'GameStartPoint(?:Team)?_([01])_(\d+)', name)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None

def parse_world_complete(world_path: str, verbose: bool = False) -> Optional[Dict[str, Any]]:
    """
    Full-entity parse of a .World00p binary file.

    Strategy:
    1. Read the raw binary.
    2. Scan for all capitalized ASCII identifiers (≥4 chars) followed by \x00.
    3. For each candidate name, verify it looks like an entity (has property keys nearby).
    4. Extract all known properties (pos, rotation, dims, etc.) from a 512-byte window.
    5. Classify each entity into a typed class.
    6. Deduplicate.
    7. Build the structured output.
    """
    if not os.path.exists(world_path):
        print(f"[-] Not found: {world_path}")
        return None

    file_size = os.path.getsize(world_path)
    if file_size < 1000:
        return None

    map_name = os.path.splitext(os.path.basename(world_path))[0]

    with open(world_path, 'rb') as f:
        data = f.read()

    # Version lives in first 4 bytes as little-endian uint32.
    # 0x71 = 113 decimal in first byte → version 113 when stored as little-endian
    # with padding 0x20 0x20 0x20.
    version_raw = struct.unpack('<I', data[:4])[0]
    # In practice the version is stored as a byte or word at offset 0.
    version = data[0]  # 0x71 = 113

    # ── Pass 1: collect all plausible entity name strings ─────────────────────
    name_pattern = _build_entity_scan_patterns()
    raw_candidates: List[Tuple[int, int, str]] = []
    for m in name_pattern.finditer(data):
        name = m.group(1).decode('ascii', 'replace')
        # Quick heuristic filter — skip very long names, pure numbers, known non-entities
        if len(name) > 60:
            continue
        # Skip strings that look like file paths (contain / or \)
        if '/' in name or '\\' in name:
            continue
        # Skip all-uppercase strings that are likely enum constants
        if name.isupper() and not any(c.isdigit() for c in name):
            continue
        raw_candidates.append((m.start(1), m.end(0), name))

    # ── Pass 2: verify each candidate has property keys nearby ────────────────
    entities: List[Dict[str, Any]] = []
    seen_names_at_offset: set = set()

    for name_start, name_end, name in raw_candidates:
        # Skip duplicates at the same offset
        key = (name_start, name)
        if key in seen_names_at_offset:
            continue
        seen_names_at_offset.add(key)

        # Require at least one property key nearby
        if not _entity_name_has_props_nearby(data, name_end, 400):
            continue

        # Extract all properties
        props = _extract_entity_props(data, name_start, name_end, name)

        # Must have a position to be useful
        if 'pos' not in props:
            continue

        class_type, class_label = _classify_entity(name)

        entity: Dict[str, Any] = {
            'name':        name,
            'class_type':  class_type,
            'class_label': class_label,
            'offset':      name_start,
        }
        entity.update(props)

        # Augment spawn points with team/index
        if class_type == 'SpawnPoint' and 'GameStartPoint' in name:
            team, idx = _extract_spawn_team(name)
            if team is not None:
                entity['team']  = team
                entity['index'] = idx
                entity['team_name'] = 'SWAT (Law)' if team == 0 else 'Gangsters (Crime)'

        entities.append(entity)

    # ── Deduplicate ────────────────────────────────────────────────────────────
    entities = _deduplicate_entities(entities)

    # ── Class summary ──────────────────────────────────────────────────────────
    class_counts: Dict[str, int] = {}
    for e in entities:
        ct = e['class_type']
        class_counts[ct] = class_counts.get(ct, 0) + 1

    # ── Spatial bounds (all entities with pos) ─────────────────────────────────
    all_x = [e['pos']['x'] for e in entities if 'pos' in e]
    all_y = [e['pos']['y'] for e in entities if 'pos' in e]
    all_z = [e['pos']['z'] for e in entities if 'pos' in e]

    bounds = {}
    if all_x:
        bounds = {
            'min_x': round(min(all_x), 1), 'max_x': round(max(all_x), 1),
            'min_y': round(min(all_y), 1), 'max_y': round(max(all_y), 1),
            'min_z': round(min(all_z), 1), 'max_z': round(max(all_z), 1),
            'span_x': round(max(all_x) - min(all_x), 1),
            'span_y': round(max(all_y) - min(all_y), 1),
            'span_z': round(max(all_z) - min(all_z), 1),
        }

    # ── Classify typed lists ───────────────────────────────────────────────────
    spawns      = [e for e in entities if e['class_type'] == 'SpawnPoint' and 'GameStartPoint' in e['name']]
    bomb_sites  = [e for e in entities if e['class_type'] == 'BombSite']
    carry_areas = [e for e in entities if e['class_type'] == 'CarryArea']
    ladders     = [e for e in entities if e['class_type'] == 'Ladder']
    dead_zones  = [e for e in entities if e['class_type'] == 'DeadZone']
    world_models= [e for e in entities if e['class_type'] == 'WorldModel']
    physics_bsp = [e for e in entities if e['class_type'] == 'PhysicsBSP']
    sky_refs    = [e for e in entities if e['class_type'] == 'SkyRef']
    lights      = [e for e in entities if e['class_type'] in ('AmbientLight', 'DirectionalLight', 'PointLight', 'Light')]
    sounds      = [e for e in entities if e['class_type'] in ('Sound', 'SoundFX')]
    triggers    = [e for e in entities if e['class_type'] in ('Trigger', 'TriggerZone', 'ZoneTrigger')]
    ai_nodes    = [e for e in entities if e['class_type'] in ('AINode', 'AIVolume', 'NavPoint', 'Waypoint')]
    prefabs     = [e for e in entities if e['class_type'] == 'PrefabRef']
    particles   = [e for e in entities if e['class_type'] == 'ParticleSystem']

    # Game mode inference
    if bomb_sites:
        mode = "Demolition (C4 Bomb Defusal)"
    elif carry_areas:
        mode = "Heist / Bank Robbery"
    elif spawns:
        mode = "Team Deathmatch (TDM)"
    else:
        mode = "Unknown"

    # Spawn team stats
    t0 = [s for s in spawns if s.get('team') == 0]
    t1 = [s for s in spawns if s.get('team') == 1]

    result = {
        'meta': {
            'map_name':       map_name,
            'file_size':      file_size,
            'engine_version': version,
            'game_mode':      mode,
            'total_entities': len(entities),
            'bounds':         bounds,
            'class_summary':  dict(sorted(class_counts.items(), key=lambda x: -x[1])),
            'spawns_team0':   len(t0),
            'spawns_team1':   len(t1),
        },
        'entities':     entities,
        'spawns':       spawns,
        'bomb_sites':   bomb_sites,
        'carry_areas':  carry_areas,
        'ladders':      ladders,
        'dead_zones':   dead_zones,
        'world_models': world_models,
        'physics_bsp':  physics_bsp,
        'sky_refs':     sky_refs,
        'lights':       lights,
        'sounds':       sounds,
        'triggers':     triggers,
        'ai_nodes':     ai_nodes,
        'prefabs':      prefabs,
        'particles':    particles,
    }

    # Save JSON
    out_path = os.path.join(DATA_DIR, f"{map_name}_full.json")
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    if verbose:
        print(f"[+] {map_name:30s} | ents={len(entities):3d} | spawns={len(spawns):2d}"
              f" (T0={len(t0)}/T1={len(t1)}) | bombs={len(bomb_sites)}"
              f" | carry={len(carry_areas)} | ladders={len(ladders)}"
              f" | wm={len(world_models)} | dead={len(dead_zones)}"
              f" | sky={len(sky_refs)} | mode={mode[:28]}")
    else:
        print(f"[+] {map_name}: {len(entities)} entities → {out_path}")

    return result

def batch_parse_all(verbose: bool = True) -> Dict[str, Any]:
    """Parse all .World00p maps. Return combined catalog."""
    import glob
    worlds = sorted(glob.glob(os.path.join(WORLDS_DIR, "*.World00p")))
    print(f"\n[*] Batch parsing {len(worlds)} maps in {WORLDS_DIR}")
    print(f"{'Map':32s} | {'Total':>5} | {'T0':>3} | {'T1':>3} | {'Bomb':>4} | "
          f"{'Car':>3} | {'Ldr':>3} | {'WM':>4} | {'Dead':>4} | {'Sky':>3} | Mode")
    print('-' * 110)

    catalog: Dict[str, Any] = {
        'total_maps': 0,
        'maps': {},
        'global_class_counts': {},
        'all_class_names': set(),
    }

    for w in worlds:
        result = parse_world_complete(w, verbose=False)
        if not result:
            continue
        m = result['meta']
        name = m['map_name']

        # Print summary row
        print(f"  {name:30s} | {m['total_entities']:5d} | {m['spawns_team0']:3d} | "
              f"{m['spawns_team1']:3d} | {len(result['bomb_sites']):4d} | "
              f"{len(result['carry_areas']):3d} | {len(result['ladders']):3d} | "
              f"{len(result['world_models']):4d} | {len(result['dead_zones']):4d} | "
              f"{len(result['sky_refs']):3d} | {m['game_mode'][:28]}")

        catalog['total_maps'] += 1
        catalog['maps'][name] = {
            'file_size':     m['file_size'],
            'engine_version':m['engine_version'],
            'game_mode':     m['game_mode'],
            'total_entities':m['total_entities'],
            'class_summary': m['class_summary'],
            'bounds':        m['bounds'],
            'spawns_team0':  m['spawns_team0'],
            'spawns_team1':  m['spawns_team1'],
            'bomb_sites':    len(result['bomb_sites']),
            'carry_areas':   len(result['carry_areas']),
            'ladders':       len(result['ladders']),
            'world_models':  len(result['world_models']),
            'dead_zones':    len(result['dead_zones']),
            'sky_refs':      len(result['sky_refs']),
            'lights':        len(result['lights']),
            'sounds':        len(result['sounds']),
            'triggers':      len(result['triggers']),
            'ai_nodes':      len(result['ai_nodes']),
            'prefabs':       len(result['prefabs']),
            'particles':     len(result['particles']),
        }

        # Merge global class counts
        for cls, cnt in m['class_summary'].items():
            catalog['global_class_counts'][cls] = catalog['global_class_counts'].get(cls, 0) + cnt

        # Collect all entity class names observed
        for e in result['entities']:
            catalog['all_class_names'].add(e['name'])

    # Finalize
    catalog['all_class_names'] = sorted(catalog['all_class_names'])
    catalog_path = os.path.join(BASE_DIR, "targets", "district-187", "data", "world_entity_catalog.json")
    with open(catalog_path, 'w', encoding='utf-8') as f:
        json.dump(catalog, f, indent=2, ensure_ascii=False)

    total_ents = sum(v['total_entities'] for v in catalog['maps'].values())
    print(f"\n[+] Parsed {catalog['total_maps']} maps, {total_ents} total entities")
    print(f"[+] Catalog: {catalog_path}")
    print(f"\n[+] Global class distribution:")
    for cls, cnt in sorted(catalog['global_class_counts'].items(), key=lambda x: -x[1]):
        print(f"    {cls:20s}: {cnt:4d}")

    return catalog

def main():
    parser = argparse.ArgumentParser(
        description="LithTech Jupiter EX World00p Complete Entity Parser"
    )
    parser.add_argument('--world',   help="Specific .World00p path or map name")
    parser.add_argument('--all',     action='store_true', help="Parse all maps")
    parser.add_argument('--verbose', action='store_true', help="Verbose output")
    args = parser.parse_args()

    if args.all:
        batch_parse_all(verbose=args.verbose)
    elif args.world:
        target = args.world
        if not os.path.isabs(target) and not os.path.exists(target):
            if not target.endswith('.World00p'):
                target += '.World00p'
            target = os.path.join(WORLDS_DIR, target)
        result = parse_world_complete(target, verbose=True)
        if result:
            # Print entity summary
            print(f"\n[Class breakdown]")
            for cls, cnt in sorted(result['meta']['class_summary'].items(), key=lambda x: -x[1]):
                print(f"  {cls:22s}: {cnt}")
            print(f"\n[Bomb Sites]")
            for b in result['bomb_sites']:
                p = b.get('pos', {})
                d = b.get('dims', {})
                print(f"  {b['name']:30s} pos=({p.get('x',0):.1f}, {p.get('y',0):.1f}, {p.get('z',0):.1f})"
                      f"  dims=({d.get('dx',0):.1f}x{d.get('dy',0):.1f}x{d.get('dz',0):.1f})")
            print(f"\n[Spawn Points]")
            for s in result['spawns'][:8]:
                p = s.get('pos', {})
                print(f"  {s['name']:30s} team={s.get('team','?')} pos=({p.get('x',0):.1f}, {p.get('y',0):.1f}, {p.get('z',0):.1f})")
    else:
        # Default: batch all maps
        batch_parse_all()

if __name__ == '__main__':
    main()
