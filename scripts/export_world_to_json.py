#!/usr/bin/env python3
"""
export_world_to_json.py — LithTech Jupiter EX .World00p → Structured JSON Exporter
====================================================================================
Converts a .World00p binary world file to a clean, map-editor-ready JSON file.

Designed for consumption by:
  - Bot AI / navmesh generators
  - Map editors (Godot 4, custom tooling)
  - Analytics pipelines (spawn heatmaps, zone coverage)
  - The D187 web panel (live map overlay)

Usage:
  python scripts/export_world_to_json.py                       # all maps
  python scripts/export_world_to_json.py --world twoway        # single map
  python scripts/export_world_to_json.py --world twoway --pretty  # pretty-printed

Input:  targets/district-187/client-rebirth/Game/Worlds/*.World00p
Output: targets/district-187/data/maps/<mapname>.json
        (overwrites the legacy spawn-only JSON produced by inspect_world00p.py)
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

BASE_DIR   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORLDS_DIR = os.path.join(BASE_DIR, "targets", "district-187", "client-rebirth", "Game", "Worlds")
OUT_DIR    = os.path.join(BASE_DIR, "targets", "district-187", "data", "maps")
os.makedirs(OUT_DIR, exist_ok=True)

# ── Coordinate sanity ─────────────────────────────────────────────────────────
def _ok(v: float) -> bool:
    return -200000.0 < v < 200000.0 and not math.isnan(v) and not math.isinf(v)

def _vec3(data: bytes, offset: int) -> Optional[Tuple[float, float, float]]:
    if offset + 12 > len(data):
        return None
    try:
        x, y, z = struct.unpack('<fff', data[offset:offset + 12])
        return (round(x, 3), round(y, 3), round(z, 3)) if (_ok(x) and _ok(y) and _ok(z)) else None
    except struct.error:
        return None

def _find_vec3_near(data: bytes, start: int, end: int, key: bytes) -> Optional[Tuple[float, float, float]]:
    """Find `key` in [start, end), then probe up to 8 byte offsets for a valid vec3."""
    p = data.find(key, start, min(end, start + 600))
    if p == -1:
        return None
    base = p + len(key)
    for skip in range(8):
        result = _vec3(data, base + skip)
        if result is not None:
            return result
    return None

def _find_float_near(data: bytes, start: int, end: int, key: bytes) -> Optional[float]:
    p = data.find(key, start, min(end, start + 600))
    if p == -1:
        return None
    base = p + len(key)
    for skip in range(4):
        if base + skip + 4 > len(data):
            break
        try:
            v = struct.unpack('<f', data[base + skip:base + skip + 4])[0]
            if _ok(v) and abs(v) > 0.0001:
                return round(v, 3)
        except:
            pass
    return None

# Property key → (output_key, type)
_FLOAT3_KEYS = [
    (b'Pos\x00',         'pos'),
    (b'Rotation\x00',    'rotation'),
    (b'Dims\x00',        'dims'),
    (b'Scale\x00',       'scale'),
    (b'Color\x00',       'color'),
]
_FLOAT_KEYS = [
    (b'Radius\x00',      'radius'),
    (b'Intensity\x00',   'intensity'),
    (b'Width\x00',       'width'),
    (b'Height\x00',      'height'),
    (b'Length\x00',      'length'),
]

# ── Entity classifier ─────────────────────────────────────────────────────────
_CLASSIFIERS = [
    ('SpawnPoint',       re.compile(r'^GameStartPoint')),
    ('BombSite',         re.compile(r'^BombZone')),
    ('CarryArea',        re.compile(r'^CarryObjectArea')),
    ('BombProp',         re.compile(r'^Bomb_WorldModel')),
    ('Ladder',           re.compile(r'^Ladder\d')),
    ('DeadZone',         re.compile(r'^DeadZone\d')),
    ('PhysicsBSP',       re.compile(r'^PhysicsBSP$')),
    ('SkyRef',           re.compile(r'^Sky_')),
    ('WorldModel',       re.compile(r'^WorldModel\d*$')),
    ('AmbientLight',     re.compile(r'^AmbientLight')),
    ('DirectionalLight', re.compile(r'^DirectionalLight')),
    ('PointLight',       re.compile(r'^PointLight')),
    ('Sound',            re.compile(r'^Sound(FX)?\d*$')),
    ('ParticleSystem',   re.compile(r'^ParticleSystem')),
    ('Trigger',          re.compile(r'(Trigger|Zone)', re.I)),
    ('AINode',           re.compile(r'^AINode')),
    ('AIVolume',         re.compile(r'^AIVolume')),
    ('NavPoint',         re.compile(r'^NavPoint')),
    ('Waypoint',         re.compile(r'^Waypoint')),
    ('PrefabRef',        re.compile(r'^PrefabRef')),
]

def _classify(name: str) -> str:
    for cls, pat in _CLASSIFIERS:
        if pat.search(name):
            return cls
    return 'Object'

def _has_prop_nearby(data: bytes, name_end: int, window: int = 400) -> bool:
    seg = data[name_end:min(len(data), name_end + window)]
    for key in (b'Pos\x00', b'Rotation\x00', b'Dims\x00', b'Team\x00', b'Color\x00'):
        if key in seg:
            return True
    return False

def _spawn_team(name: str):
    m = re.match(r'GameStartPoint(?:Team)?_([01])_(\d+)', name)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None

# ── Main parser ───────────────────────────────────────────────────────────────
# Matches entity name identifiers: letters/digits/dots/underscores, 4-63 chars, NUL-terminated.
# Accepts both Capitalized (WorldModel) and lowercase (aniboa_window_01, fire_water_00) names.
# Also accepts C-prefixed class names (CCarryObjectStore00).
_IDENT = re.compile(rb'(?<![A-Za-z0-9_.\-])([A-Za-z][A-Za-z0-9_.]{3,62})\x00')

def parse_world(path: str) -> Optional[Dict[str, Any]]:
    if not os.path.exists(path):
        return None
    file_size = os.path.getsize(path)
    if file_size < 500:
        return None

    map_name = os.path.splitext(os.path.basename(path))[0]
    with open(path, 'rb') as f:
        data = f.read()

    version = data[0]  # byte 0 = 0x71 = 113

    # ── Scan for entity names ──────────────────────────────────────────────────
    objects: List[Dict[str, Any]] = []
    seen: set = set()

    for m in _IDENT.finditer(data):
        name_start = m.start(1)
        name_end   = m.end(0)
        name = m.group(1).decode('ascii', 'replace')

        # Dedup by name
        if name in seen:
            continue

        # Heuristic: skip non-entity content
        if len(name) > 60 or '\\' in name or '/' in name:
            continue
        # Skip all-uppercase strings (enum constants, shader names)
        if re.match(r'^[A-Z_]{4,}$', name):
            continue
        # Skip file extensions disguised as names (e.g. "SHADER_MAX")
        if re.match(r'^[A-Z][A-Z0-9_]+$', name) and len(name) > 8:
            continue

        # Must have at least one property key nearby
        if not _has_prop_nearby(data, name_end, 400):
            continue

        # Extract position (required)
        pos = _find_vec3_near(data, name_start, name_end + 512, b'Pos\x00')
        if pos is None:
            continue

        seen.add(name)
        cls = _classify(name)

        obj: Dict[str, Any] = {
            'name':  name,
            'class': cls,
            'pos':   {'x': pos[0], 'y': pos[1], 'z': pos[2]},
        }

        # Rotation
        rot = _find_vec3_near(data, name_start, name_end + 512, b'Rotation\x00')
        if rot:
            obj['rotation'] = {'rx': rot[0], 'ry': rot[1], 'rz': rot[2]}

        # Dims (trigger volumes, ladders, dead zones)
        dims = _find_vec3_near(data, name_start, name_end + 512, b'Dims\x00')
        if dims and all(v > 0 for v in dims):
            obj['dims'] = {'dx': dims[0], 'dy': dims[1], 'dz': dims[2]}

        # Scale
        scale = _find_vec3_near(data, name_start, name_end + 512, b'Scale\x00')
        if scale and any(abs(v - 1.0) > 0.001 for v in scale):
            obj['scale'] = {'sx': scale[0], 'sy': scale[1], 'sz': scale[2]}

        # Color (lights)
        color = _find_vec3_near(data, name_start, name_end + 512, b'Color\x00')
        if color and all(0.0 <= v <= 1.0 for v in color):
            obj['color'] = {'r': color[0], 'g': color[1], 'b': color[2]}

        # Radius (lights, sounds)
        radius = _find_float_near(data, name_start, name_end + 512, b'Radius\x00')
        if radius and radius > 0:
            obj['radius'] = radius

        # Intensity (lights)
        intensity = _find_float_near(data, name_start, name_end + 512, b'Intensity\x00')
        if intensity is not None:
            obj['intensity'] = intensity

        # Spawn-specific: team + index
        if cls == 'SpawnPoint' and 'GameStartPoint' in name:
            team, idx = _spawn_team(name)
            if team is not None:
                obj['team']      = team
                obj['index']     = idx
                obj['team_name'] = 'SWAT (Law)' if team == 0 else 'Gangsters (Crime)'

        # Bomb site label
        if cls == 'BombSite':
            obj['site'] = 'Site A' if ('00' in name or name.endswith('A')) else 'Site B'

        objects.append(obj)

    # ── Typed views ────────────────────────────────────────────────────────────
    spawns      = sorted([o for o in objects if o['class'] == 'SpawnPoint' and 'GameStartPoint' in o['name']],
                         key=lambda o: (o.get('team', 0), o.get('index', 0)))
    bomb_sites  = [o for o in objects if o['class'] == 'BombSite']
    carry_areas = [o for o in objects if o['class'] == 'CarryArea']
    ladders     = [o for o in objects if o['class'] == 'Ladder']
    dead_zones  = [o for o in objects if o['class'] == 'DeadZone']
    world_models= [o for o in objects if o['class'] == 'WorldModel']
    physics_bsp = [o for o in objects if o['class'] == 'PhysicsBSP']
    sky_refs    = [o for o in objects if o['class'] == 'SkyRef']
    lights      = [o for o in objects if o['class'] in ('AmbientLight', 'DirectionalLight', 'PointLight')]
    sounds      = [o for o in objects if o['class'] == 'Sound']
    triggers    = [o for o in objects if o['class'] in ('Trigger', 'TriggerZone', 'ZoneTrigger')]
    ai_nodes    = [o for o in objects if o['class'] in ('AINode', 'AIVolume', 'NavPoint', 'Waypoint')]
    prefabs     = [o for o in objects if o['class'] == 'PrefabRef']
    particles   = [o for o in objects if o['class'] == 'ParticleSystem']
    other       = [o for o in objects if o['class'] == 'Object']

    # Class counts
    class_counts: Dict[str, int] = {}
    for o in objects:
        c = o['class']
        class_counts[c] = class_counts.get(c, 0) + 1

    # Spatial bounds
    all_x = [o['pos']['x'] for o in objects]
    all_y = [o['pos']['y'] for o in objects]
    all_z = [o['pos']['z'] for o in objects]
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

    # Game mode
    if bomb_sites:
        mode = "Demolition (C4 Bomb Defusal)"
    elif carry_areas:
        mode = "Heist / Bank Robbery"
    elif spawns:
        mode = "Team Deathmatch (TDM)"
    else:
        mode = "Unknown"

    t0 = [s for s in spawns if s.get('team') == 0]
    t1 = [s for s in spawns if s.get('team') == 1]

    doc = {
        # ── File metadata ──────────────────────────────────────────────────────
        'map_name':          map_name,
        'engine':            'LithTech Jupiter EX',
        'engine_version':    version,
        'file_size_bytes':   file_size,
        'game_mode':         mode,
        'total_objects':     len(objects),

        # ── Class summary ──────────────────────────────────────────────────────
        'class_summary': dict(sorted(class_counts.items(), key=lambda x: -x[1])),

        # ── Spatial bounds ─────────────────────────────────────────────────────
        'bounds': bounds,
        'spawn_stats': {
            'team0_count': len(t0),
            'team1_count': len(t1),
        },

        # ── Gameplay objects (ordered by tactical importance) ──────────────────
        'spawns':       spawns,
        'bomb_sites':   bomb_sites,
        'carry_areas':  carry_areas,
        'triggers':     triggers,

        # ── Static geometry ────────────────────────────────────────────────────
        'ladders':      ladders,
        'dead_zones':   dead_zones,
        'world_models': world_models,
        'physics_bsp':  physics_bsp,

        # ── Environment ───────────────────────────────────────────────────────
        'sky_refs':     sky_refs,
        'lights':       lights,
        'sounds':       sounds,
        'particles':    particles,

        # ── Navigation & AI ───────────────────────────────────────────────────
        'ai_nodes':     ai_nodes,

        # ── Prefabs / misc ────────────────────────────────────────────────────
        'prefabs':      prefabs,
        'other':        other,

        # ── Full flat list (for map editors that want everything) ─────────────
        'all_objects':  objects,
    }

    return doc

def export_map(path: str, pretty: bool = True) -> Optional[str]:
    """Parse one map and write JSON. Returns output path."""
    doc = parse_world(path)
    if not doc:
        return None
    map_name = doc['map_name']
    out_path = os.path.join(OUT_DIR, f"{map_name}.json")
    with open(out_path, 'w', encoding='utf-8') as f:
        if pretty:
            json.dump(doc, f, indent=2, ensure_ascii=False)
        else:
            json.dump(doc, f, separators=(',', ':'), ensure_ascii=False)

    n = doc['total_objects']
    b = doc['bomb_sites']
    s = doc['spawns']
    t0, t1 = doc['spawn_stats']['team0_count'], doc['spawn_stats']['team1_count']
    wm = len(doc['world_models'])
    ldr = len(doc['ladders'])
    dz = len(doc['dead_zones'])
    lights = len(doc['lights'])

    print(f"[+] {map_name:30s}  objs={n:3d}  spawns={len(s):2d}(T0={t0}/T1={t1})"
          f"  bombs={len(b)}  wm={wm}  ldr={ldr}  dead={dz}  lights={lights}"
          f"  mode={doc['game_mode'][:22]}")
    return out_path

def main():
    ap = argparse.ArgumentParser(
        description="Export LithTech .World00p → map-editor JSON",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument('--world',  help="Map name or .World00p path (omit for all maps)")
    ap.add_argument('--pretty', action='store_true', default=True,
                    help="Pretty-print JSON (default: True)")
    ap.add_argument('--compact', action='store_true',
                    help="Compact JSON (overrides --pretty)")
    args = ap.parse_args()

    pretty = not args.compact

    if args.world:
        target = args.world
        if not os.path.isabs(target) and not os.path.exists(target):
            if not target.endswith('.World00p'):
                target += '.World00p'
            target = os.path.join(WORLDS_DIR, target)
        out = export_map(target, pretty=pretty)
        if out:
            print(f"\n[+] Exported to: {out}")
    else:
        import glob
        worlds = sorted(glob.glob(os.path.join(WORLDS_DIR, '*.World00p')))
        print(f"[*] Exporting {len(worlds)} maps to {OUT_DIR}")
        success = 0
        for w in worlds:
            if export_map(w, pretty=pretty):
                success += 1
        print(f"\n[+] Done: {success}/{len(worlds)} maps exported to {OUT_DIR}")

if __name__ == '__main__':
    main()
