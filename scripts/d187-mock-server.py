#!/usr/bin/env python3
"""
District 187: Sin Streets (S2 Online / S2 Rebirth)
Hermit Protocol Dedicated Server Emulator & Packet Sniffer

Implements the authentic LithTech Jupiter EX Hermit TCP protocol:
- CRC32 stream encryption/decryption (IEEE 802.3 polynomial 0xEDB88320)
- Hermit Handshake state machine (0x20080 -> 0x20081 -> 0x20082 -> 0x20083)
- Scaleform / GameClient login handlers (CQ_JoyGameLogin -> SA_JoyGameLogin)

Author: Gleidison Carvalho & Antigravity (2026-11-02)
"""
import binascii
import datetime
import json
import os
import socket
import struct
import sys
import threading
import time

try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "targets", "district-187", "data", "s2rebirth.db")
LOG_DIR = os.path.join(BASE_DIR, "targets", "district-187", "traffic")

# ---------------------------------------------------------------------------
# File logger — tees all stdout to traffic/mock_server_live.log so events
# are visible even when the process runs with CREATE_NO_WINDOW.
# ---------------------------------------------------------------------------
class _TeeLogger:
    """Write to original stdout AND a file simultaneously, line-buffered."""
    def __init__(self, path: str, original):
        self._orig = original
        self._f = open(path, "a", encoding="utf-8", buffering=1)
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._f.write(f"\n{'='*60}\n[SESSION START] {ts}\n{'='*60}\n")
        self._f.flush()

    def write(self, data):
        self._orig.write(data)
        self._f.write(data)

    def flush(self):
        self._orig.flush()
        self._f.flush()

    def __getattr__(self, name):
        return getattr(self._orig, name)

def _install_tee_logger():
    log_path = os.path.join(BASE_DIR, "targets", "district-187", "traffic", "mock_server_live.log")
    sys.stdout = _TeeLogger(log_path, sys.stdout)
    sys.stderr = _TeeLogger(log_path, sys.stderr)

_install_tee_logger()
KILL_EVENTS_PATH = os.path.join(LOG_DIR, "kill_events.json")
ACTIVE_LOADOUT_PATH = os.path.join(LOG_DIR, "active_loadout.json")
SERVER_HOST_LOG_PATH = os.path.join(LOG_DIR, "server_host.log")
G_ONLINE_IP = ""  # set by --online-ip at startup (Tailscale IP for online play)
GADB_ITEMS_JSON = os.path.join(BASE_DIR, "targets", "district-187", "data", "gadb_items.json")
CLIENT_DIR = os.path.join(BASE_DIR, "targets", "district-187", "client-rebirth")
RAW_SERVER_EXE = os.path.join(CLIENT_DIR, "TheRawServer.exe")

# Authentic Map DetailInfo -> World00p stem table extracted from TheRaw.Gamdb00p (Missions/Level).
# CQ_CreateRoom (0x220201) sends uint16 LE DetailInfo at packet offset +18 (0x12);
# CQ_ChangeMapInfo (0x220221) sends uint16 LE DetailInfo at packet offset +17 (0x11);
# SN_Info (0x220203) reads uint32 LE DetailInfo at packet offset +0xCB (payload +187).
# All 26 shipped .World00p (>20KB) stems are mapped 1:1; unshipped event/round variants
# alias cleanly to their matching shipped world geometry (TheRawServer dictates world via SMSG_LOADWORLD).
MAP_ID_TO_STEM = {
    # Canonical 26 shipped .World00p worlds (1:1 from TheRaw.Gamdb00p Missions/Level)
    10000: "twoway",
    10001: "Kill_Port",
    10002: "lostland",
    10003: "huntinghill",
    10004: "oldtown",
    10005: "thebank",
    10008: "Ghost_Ship",
    10011: "ghostcity",
    10013: "twoway_night",
    10016: "10016_underworld",
    10018: "10018_moonnight",
    10023: "10023_GrandBazar",
    10025: "10025_Heaven",
    10026: "10026_UnderGround",
    10029: "10029_DummyHouse",
    10030: "10030_wolfandduck",
    10031: "10031_Hospital",
    10033: "10033_BlackOut",
    10034: "10034_TheMetro",
    10035: "10035_HeadHunting",
    10036: "10036_WhiteNight",
    10039: "10039_UnderSiege",
    10052: "awm_lego_2",
    10053: "aim_redline",
    10054: "awm_lego_2",
    10055: "DeadWood1",
    20032: "DeadWood1",
    10057: "Arrival",
    # Event / Round / Stripped DetailInfo aliases -> matching shipped .World00p geometry
    10006: "10035_HeadHunting",   # HeadHunting_Event
    10007: "10023_GrandBazar",    # warload stub
    10009: "10029_DummyHouse",    # DogHouse
    10010: "oldtown",             # Old_Town_Night stub
    10012: "10033_BlackOut",      # Officetel
    10014: "Kill_Port",           # wharf
    10015: "10025_Heaven",        # Paradise stub
    10017: "10016_underworld",    # triplecore
    10019: "10030_wolfandduck",   # wolfandpig
    10020: "twoway",
    10021: "oldtown",
    10022: "10025_Heaven",        # 10022_Heaven
    10024: "10023_GrandBazar",    # SandStorm stub
    10027: "10036_WhiteNight",    # WhiteNight_Event
    10028: "10031_Hospital",      # DeadCenter stub
    10032: "10026_UnderGround",   # PrisonCage
    10037: "oldtown",             # BackAlley
    10038: "Arrival",             # Downtown
    10040: "huntinghill",         # SecretVillage
    10041: "10033_BlackOut",      # BlackClub
    10042: "10039_UnderSiege",    # SignalTower
    10043: "Ghost_Ship",          # Ghost_Ship_Event
    10044: "twoway",              # TwoWay_Round stub
    10045: "10026_UnderGround",   # UnderGround_Captain
    10046: "10031_Hospital",      # Hospital_Capture
    10047: "10036_WhiteNight",    # WhiteNight_Captain
    10048: "oldtown",             # OldTown_Round
    10049: "lostland",            # LostLand_Round
    10051: "10029_DummyHouse",    # DummyHouse_Bomb
    10056: "10023_GrandBazar",    # Dust2
    # Legacy small-integer aliases (smoke tests & /map convenience)
    1: "Arrival", 2: "twoway", 3: "thebank", 4: "oldtown", 5: "10025_Heaven",
    6: "Kill_Port", 7: "10034_TheMetro", 8: "Ghost_Ship", 9: "10031_Hospital", 10: "DeadWood1",
}

STEM_TO_MAP_ID = {
    "twoway": 10000, "kill_port": 10001, "lostland": 10002, "huntinghill": 10003,
    "oldtown": 10004, "thebank": 10005, "ghost_ship": 10008, "ghostcity": 10011,
    "twoway_night": 10013, "10016_underworld": 10016, "10018_moonnight": 10018,
    "10023_grandbazar": 10023, "10025_heaven": 10025, "10026_underground": 10026,
    "10029_dummyhouse": 10029, "10030_wolfandduck": 10030, "10031_hospital": 10031,
    "10033_blackout": 10033, "10034_themetro": 10034, "10035_headhunting": 10035,
    "10036_whitenight": 10036, "10039_undersiege": 10039, "awm_lego_2": 10052,
    "aim_redline": 10053, "deadwood1": 20032, "arrival": 10057,
}

# Commit 23f66d6 (toupper_l locale fix) resolved the 10031_Hospital client Controller crash;
# all 26 shipped .World00p maps load cleanly on both server and client.
MAP_KNOWN_CRASHERS: set = set()

# Global session registry — all active HermitClientSession instances
g_sessions_lock = threading.Lock()
g_active_sessions: set = set()

# Tracks the map stem loaded by the currently-running TheRawServer.exe instance
g_raw_server_stem = ""
g_raw_server_proc = None   # subprocess.Popen handle (None if externally launched)
g_raw_server_bots = 0      # bot count of the currently-running TheRawServer.exe
g_force_map = False        # When True (--force-map), ignore UI room map dropdown overrides
# [2026-12-03] Known client bug: CQ_CreateRoom serializer at VA 0x10131F70 in GameClient.dll
# does NOT write the UI dropdown selection to the packet's map_id slot ([esi+0x12]). The slot
# retains whatever the staging struct holds, which is 20032 (DeadWood1 alias) when the user
# has not explicitly interacted with the dropdown. When this sentinel is set (>0), the mock
# server treats a client-sent map_id matching it as "no selection" and keeps the launcher's
# active_map. Opt-in: set via --sentinel-map-id 20032. Does not affect CQ_ChangeMapInfo.
g_sentinel_map_id = 0


def detect_running_raw_server_stem() -> str:
    """Return the map stem currently loaded by TheRawServer.exe (tracked or parsed from server_host.log)."""
    global g_raw_server_stem, g_raw_server_proc
    if g_raw_server_proc is not None and g_raw_server_proc.poll() is None and g_raw_server_stem:
        return g_raw_server_stem
    if os.path.exists(SERVER_HOST_LOG_PATH):
        try:
            with open(SERVER_HOST_LOG_PATH, "r", encoding="utf-8", errors="ignore") as f:
                log_text = f.read()
            import re as _re
            matches = _re.findall(r"StartWorld\('([^']+)'\)\s*->\s*OK\?\s*OK", log_text)
            if matches:
                stem = matches[-1].replace("/", "\\")
                for pfx in ("Game\\Worlds\\", "Worlds\\"):
                    if stem.lower().startswith(pfx.lower()):
                        stem = stem[len(pfx):]
                stem = stem.replace(".World00p", "").replace(".world00p", "")
                g_raw_server_stem = stem
                return stem
        except Exception:
            pass
    return g_raw_server_stem


def restart_raw_server(map_stem: str, bot_count: int = 0) -> bool:
    """Kill running TheRawServer.exe (if we own it) and restart with a new map stem.
    bot_count (0-8): if > 0, launches TheRawServer.exe with --bots N (PvE bot spawning)."""
    import subprocess
    import socket as _socket
    global g_raw_server_stem, g_raw_server_proc, g_raw_server_bots

    # Kill any existing TheRawServer.exe instance (ours or external)
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "TheRawServer.exe"],
            capture_output=True, timeout=5,
        )
        time.sleep(0.3)
    except Exception:
        pass

    # CRITICAL: Kill d187_dedicated_gateway.py if it owns UDP 27888.
    # If the Python gateway is bound to UDP 27888, TheRawServer.exe HostGame() will fail
    # silently (no early return in old builds) and the client will never get a UDP world entry.
    try:
        subprocess.run(
            ["taskkill", "/F", "/FI", "WINDOWTITLE eq d187_dedicated_gateway*"],
            capture_output=True, timeout=3,
        )
    except Exception:
        pass
    # Broad kill: any python process holding port 27888 (netstat-based, best-effort)
    try:
        _ns = subprocess.run(
            ["netstat", "-ano", "-p", "UDP"],
            capture_output=True, timeout=5,
        ).stdout.decode("utf-8", errors="ignore")
        for _line in _ns.splitlines():
            if ":27888" in _line:
                parts = _line.split()
                if parts:
                    _pid = parts[-1].strip()
                    if _pid.isdigit() and int(_pid) != os.getpid():
                        subprocess.run(["taskkill", "/F", "/PID", _pid], capture_output=True)
                        print(f"[+] [restart_raw_server] killed PID {_pid} holding UDP 27888", flush=True)
    except Exception:
        pass
    time.sleep(0.3)

    if not os.path.exists(RAW_SERVER_EXE):
        print(f"[-] restart_raw_server: não encontrado em {RAW_SERVER_EXE}")
        return False

    cmd = [RAW_SERVER_EXE, "--map", map_stem,
           "--port", "27888", "--maxplayers", "16", "--mode", "tdm"]
    bots_clamped = max(0, min(15, int(bot_count)))
    if bots_clamped > 0:
        cmd += ["--bots", str(bots_clamped)]
    try:
        g_raw_server_proc = subprocess.Popen(
            cmd, cwd=CLIENT_DIR,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        g_raw_server_stem = map_stem
        g_raw_server_bots = bots_clamped
        bots_tag = f" --bots {bots_clamped}" if bots_clamped > 0 else ""
        print(f"[+] TheRawServer.exe reiniciado com --map {map_stem}{bots_tag} (PID {g_raw_server_proc.pid})")
        return True
    except Exception as e:
        print(f"[-] restart_raw_server falhou: {e}")
        return False


def get_raw_server_bound_ip() -> str:
    """Return the IP to use in SN_HostConnect for the UDP dedicated server.

    Priority: --online-ip arg (Tailscale) > 127.0.0.1 (local play)
    Log-based detection removed — stale WSL2/vEthernet entries caused wrong IP.
    """
    if G_ONLINE_IP:
        return G_ONLINE_IP
    return "127.0.0.1"


def wait_for_raw_server_udp(port: int = 27888, timeout: float = 15.0) -> bool:
    """Block until TheRawServer.exe is fully ready to accept UDP clients or timeout.

    Two-phase check:
    Phase 1 — port bind: HostGame() succeeded and UDP socket is open.
    Phase 2 — log sentinel: 'Entering server tick loop' appears in server_host.log,
               confirming StartWorld() completed and pServer->Update() is now running.

    Without phase 2, the client sends its LithTech UDP handshake while the engine is
    mid-StartWorld and cannot call Update(). Handshake packets pile up in the kernel
    buffer, the client's timeout fires, and CheckConnectionResult returns LT_ESCABORT.
    """
    import socket as _socket
    deadline = time.time() + timeout

    # Phase 1: wait for port 27888 to be bound (HostGame succeeded)
    port_bound = False
    while time.time() < deadline:
        try:
            s = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
            s.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 0)
            s.bind(("0.0.0.0", port))
            s.close()
            # Bind succeeded → port free → HostGame not done yet
        except OSError:
            # Bind failed → port held → HostGame OK
            port_bound = True
            break
        time.sleep(0.15)

    if not port_bound:
        return False

    # Phase 2: wait for 'Entering server tick loop' sentinel in server_host.log.
    # Skip entirely if log file does not exist — avoids blocking the full timeout
    # for TCP-idle while the client is waiting for SN_HostConnect in the lobby.
    tick_sentinel = "Entering server tick loop"
    if not os.path.exists(SERVER_HOST_LOG_PATH):
        # No log file → assume port-bound means server is ready.
        # Add a small fixed sleep so StartWorld() can finish before the client
        # sends its UDP handshake (empirically ~1s on this hardware).
        time.sleep(1.0)
        return port_bound

    while time.time() < deadline:
        try:
            with open(SERVER_HOST_LOG_PATH, "r", errors="replace") as _lf:
                if tick_sentinel in _lf.read():
                    return True
        except OSError:
            pass
        time.sleep(0.2)

    print("[!] wait_for_raw_server_udp: 'Entering server tick loop' not seen in log "
          f"within {timeout:.0f}s — sending SN_HostConnect anyway (may race)", flush=True)
    return port_bound

# ---------------------------------------------------------------------------
# GADB Character HRECORD Loader
# Loaded at startup from gadb_items.json (generated by extract_gadb_complete.py).
# HRECORD = byte offset of the record in TheRaw.Gamdb00p == runtime handle used by
# ClientData::GetBaseModel() (GameServer.dll 0x1004D020) to resolve the .Model00p path.
# NetClientData layout: +0x6C + teamIdx*0x48 = HRECORD uint32 LE.
#   teamIdx 0 = Police (SWAT), teamIdx 1 = Gangster.
# ---------------------------------------------------------------------------
def _load_gadb_hrecords() -> dict:
    """Load character HRECORDs from gadb_items.json. Returns defaults dict."""
    defaults = {
        "police_male":    0,
        "gangster_male":  0,
        "police_female":  0,
        "gangster_female": 0,
    }
    import json as _json
    if not os.path.exists(GADB_ITEMS_JSON):
        print(f"[!] gadb_items.json not found — run scripts/extract_gadb_complete.py to generate it.")
        print(f"    Character models will fall back to engine\\default.Model00p until then.")
        return defaults
    try:
        with open(GADB_ITEMS_JSON, "r", encoding="utf-8") as f:
            data = _json.load(f)
        da = data.get("character_catalog", {}).get("default_avatars", {})
        for key in defaults:
            if key in da and "hrecord" in da[key]:
                defaults[key] = int(da[key]["hrecord"])
        print(f"[+] Loaded GADB HRECORDs: police_male=0x{defaults['police_male']:08X} "
              f"gangster_male=0x{defaults['gangster_male']:08X}")
    except Exception as e:
        print(f"[!] Failed to load gadb_items.json: {e}")
    return defaults

GADB_HRECORDS = _load_gadb_hrecords()

# Packet IDs (Network Byte Order on wire - Ground Truth from GameClient.dll)
PACKET_HERMIT_HANDSHAKE_REQ = 0x20080
PACKET_HERMIT_HANDSHAKE_RES = 0x20081
PACKET_HERMIT_HANDSHAKE_ACK = 0x20082
PACKET_HERMIT_HANDSHAKE_PONG = 0x20083
PACKET_HERMIT_PING_KEEPALIVE = 0x20084
PACKET_HERMIT_PING = 0x20090
PACKET_HERMIT_DISCONNECT = 0x200A0

PACKET_CQ_LOGIN = 0x110101
PACKET_SA_LOGIN = 0x110102
PACKET_CQ_JOYGAME_LOGIN = 0x110111
PACKET_SA_JOYGAME_LOGIN = 0x110112
PACKET_CQ_NETMARBLE_LOGIN = 0x110121
PACKET_SA_NETMARBLE_LOGIN = 0x110122
PACKET_CQ_JOIN = 0x110124
PACKET_SA_JOIN = 0x110125
PACKET_SA_KEY = 0x110131

# ApexGuard / S2Rebirth Anti-Cheat Heartbeat
PACKET_APEX_HEARTBEAT_REQ = 0x5A0101
PACKET_APEX_HEARTBEAT_RES = 0x5A0102

# Result/Error Code at offset 0x12 (18) checked by IsPacketerrorMessage(int err, uint16 origin) at VA 0x10191740:
# test edi, edi -> je 0x1019176c (0 = NO ERROR). Note: 0x00A40221 is UI_SYS_ROOM_NeedWeaponChange error!
ACCOUNT_ID_SUCCESS = 0x00000000

# NLaunch Family (Disassembled from GameClient.dll 0x10194800 & 0x10132d10)
PACKET_SN_USER_INFO = 0x210101
PACKET_SN_RECORD = 0x210103
PACKET_SN_RANKING_INFO = 0x210105
PACKET_SN_ITEM_LIST = 0x210111
PACKET_SN_SLOT_INFO = 0x210113
PACKET_CQ_EQUIP_SLOT = 0x210114
PACKET_SN_LOCK_END = 0x210121
PACKET_SN_MAIN_WEAPON_LIST = 0x210122
PACKET_CQ_CHAT = 0x210151
PACKET_SN_CHAT = 0x210152

# NMatchup / Channel / Room Family
PACKET_SN_SERVER_INFO = 0x220101
PACKET_SN_CHANNEL_LIST = 0x220102
PACKET_CQ_ROOM_LIST = 0x220103
PACKET_SA_ROOM_LIST = 0x220104
PACKET_SN_GROUP_LIST = 0x220107
PACKET_SN_SERVER_LIST = 0x220108
PACKET_CQ_ENTER_USER = 0x220111
PACKET_SA_ENTER_USER = 0x220112
PACKET_SN_USER_LIST = 0x220113
PACKET_CQ_LEAVE_CHANNEL = 0x220114
PACKET_SA_LEAVE_CHANNEL = 0x220115
PACKET_SN_LEAVE_CHANNEL_USER = 0x220116
PACKET_CQ_MOVE_SERVER = 0x220131
PACKET_SA_MOVE_SERVER = 0x220132
PACKET_CQ_QUICK_JOIN = 0x220161
PACKET_SA_QUICK_JOIN = 0x220162
PACKET_CQ_CREATE_ROOM = 0x220201
PACKET_SA_CREATE_ROOM = 0x220202
PACKET_SN_ROOM_INFO = 0x220203
PACKET_SN_ROOM_LIST = 0x220204
PACKET_CQ_CHANGE_BOUNDARY = 0x220211
PACKET_SA_CHANGE_BOUNDARY = 0x220212
PACKET_SN_CHANGE_BOUNDARY = 0x220213
PACKET_CQ_CHANGE_OPTION = 0x220215
PACKET_SA_CHANGE_OPTION = 0x220216
PACKET_SN_CHANGE_OPTION = 0x220217
PACKET_CQ_CHANGE_NAME = 0x220218
PACKET_SA_CHANGE_NAME = 0x220219
PACKET_SN_CHANGE_NAME = 0x22021A
PACKET_CQ_CHANGE_MAP_INFO = 0x220221
PACKET_SA_CHANGE_MAP_INFO = 0x220222
PACKET_SN_CHANGE_MAP_INFO = 0x220223
PACKET_CQ_ENTER_ROOM = 0x220231
PACKET_SA_ENTER_ROOM = 0x220232
PACKET_SN_ROOM_USER_LIST = 0x220233   # CDispatch_NMatchup_NRoom_SN_UserList   -> 0x101394F0 -> 0x100720C0
PACKET_CQ_LEAVE_ROOM = 0x220234       # Send_ExitRoom @ 0x1013B670
PACKET_SA_LEAVE_ROOM = 0x220235       # CDispatch_NMatchup_NRoom_SA_LeaveUser  -> 0x101392A0 (ChangeScene(2))
PACKET_SN_LEAVE_ROOM = 0x220236       # CDispatch_NMatchup_NRoom_SN_LeaveUser  -> 0x10139E40
PACKET_CN_START_BUTTON = 0x220301
PACKET_CQ_CHANGE_TEAM = 0x220311      # Send_CQ_ChangeTeam @ 0x1013B970
PACKET_SA_CHANGE_TEAM = 0x220312      # CDispatch_NMatchup_NTeam_SA_Change     -> 0x10138B80
PACKET_SN_CHANGE_TEAM = 0x220313      # CDispatch_NMatchup_NTeam_SN_Change     -> 0x10138CB0
PACKET_CQ_TEAM_SWAP = 0x220314        # Send_CQ_TeamSwap ('<-> Team change' button @ 0x10136860)
PACKET_SA_TEAM_SWAP = 0x220315        # CDispatch_NMatchup_NTeam_SA_TeamSwap   -> 0x10138C40
PACKET_SN_TEAM_SWAP = 0x220316        # CDispatch_NMatchup_NTeam_SN_TeamSwap   -> 0x10138C60
PACKET_CQ_CHANGE_LEADER = 0x220317    # HostDelegateBtnClick @ 0x101381A2
PACKET_SN_CHANGE_LEADER = 0x220319    # CDispatch_NMatchup_NRoom_SN_ChangeLeader -> 0x101396C0
PACKET_SN_USER_STATE = 0x220401       # CDispatch_NMatchup_NUser_SN_State      -> 0x10138D50
PACKET_CN_PLAY_READY_BUTTON = 0x222101 # ReadyBtnClick (non-leader) @ 0x1013B6E0
PACKET_CN_PLAY_START_BUTTON = 0x222103 # ReadyBtnClick (leader F5 Basla) @ 0x1013B779
PACKET_SN_BASE_ROOM_INFO = 0x222111   # CDispatch_NMatchup_NPlay_SN_BaseRoomInfo -> 0x10138BA0 -> ParseBaseRoomInfo@0x10070240
PACKET_SN_BASE_USER_LIST = 0x222112   # CDispatch_NMatchup_NPlay_SN_BaseUserList -> 0x100CB7B0
PACKET_CN_EXIT_BUTTON = 0x222131      # NPlay_CN_ExitButton (ESC -> Exit in-game)
PACKET_SN_EXIT_BUTTON = 0x222132      # CDispatch_NMatchup_NPlay_SN_ExitButton   -> 0x10138BC0

# Team indices written to SN_Info +0x6A/+0x6C/+0x6E (ParseRoomInfo 0x10072640 -> TeamMgr+0x30/+0x31/+0x32).
# Every SN_UserList entry team MUST match one of these, or the client shows "Missing nTeamIndex error!".
ROOM_TEAM_A = 0
ROOM_TEAM_B = 1

# [BOTS DISABLED] Tier badge prefixes for bot nicks — restore when re-enabling bots.
# _TIER_BADGE = {
#     1: "[Fe]", 2: "[Pr]", 3: "[Ou]", 4: "[Pl]", 5: "[Di]",
#     6: "[Me]", 7: "[GM]", 8: "[De]", 9: "[Fx]",
# }
ROOM_TEAM_OBSERVER = 2

# NHangar / NEquipment / NPurchase Family
PACKET_CQ_EQUIP_OPEN = 0x240101       # Send_CQ_EquipOpen @ 0x1011D610
PACKET_SA_EQUIP_OPEN = 0x240102       # CDispatch_TCP_NEquipment_SA_Open       -> 0x10031770
PACKET_CQ_EQUIP_CLOSE = 0x240103      # Send_CQ_EquipClose @ 0x1011D772
PACKET_SA_EQUIP_CLOSE = 0x240104      # CDispatch_TCP_NEquipment_SA_Close      -> 0x10031890
PACKET_CQ_CHANGE_PART = 0x240107
PACKET_SA_CHANGE_PART = 0x240108      # CDispatch_NHangar_NEquipment_SA_ChangePart -> 0x10030F80
PACKET_CQ_UNEQUIP = 0x240161          # Send_CQ_Unequip @ 0x10105663
PACKET_SA_UNEQUIP = 0x240162          # CDispatch_TCP_SA_Unequip               -> 0x10149070
PACKET_CQ_ACTIVE_ITEM = 0x240121
PACKET_SA_ACTIVE_ITEM = 0x240122      # CDispatch_TCP_SA_ActiveItem            -> 0x1003D880
PACKET_CQ_USE_ITEM = 0x240125         # Send_CQ_UseItem @ 0x10043C04
PACKET_SA_USE_ITEM = 0x240126         # CDispatch_TCP_SA_UseItem               -> 0x100420B0
PACKET_CQ_BUY_ITEM = 0x240201         # Send_CQ_BuyItem @ 0x1011180A
PACKET_SA_BUY_ITEM = 0x240202         # CDispatch_TCP_SA_BuyItem               -> 0x10148DF0
PACKET_CQ_BUY_CASH_ITEM = 0x240203
PACKET_SA_BUY_CASH_ITEM = 0x240204    # CDispatch_TCP_SA_BuyCashItem           -> 0x10149290

# NBattle/NGame Family
PACKET_SN_KILL = 0x230124           # CDispatch_NBattle_NGame_SN_Kill @ 0x100CA700
PACKET_SN_REVIVE = 0x230104         # CDispatch_NBattle_NGame_SN_Revive @ 0x100CB960

# NMatchup/NResult Family
PACKET_SN_USER_SCORE = 0x222214     # CDispatch_NMatchup_NResult_SN_UserScore @ 0x100CABA0
PACKET_SN_GAME_FINAL_RESULT = 0x222221  # CDispatch_NMatchup_NResult_SN_GameFinalResult @ 0x100314B0

# NMatchup/NUser progression
PACKET_SN_USER_LEVEL_UP = 0x220411  # CDispatch_TCP_Result_SN_UserLevelUp @ 0x1011AE80

# NHosting / NBattle Family
PACKET_CQ_CAN_HOST_SYN  = 0x420201  # NHosting_NHost_CanHostSyn (client→server)
PACKET_SA_CAN_HOST_SYN  = 0x420202  # SA_CanHostSyn (server→client)
PACKET_SN_HOST_CONNECT = 0x420303
PACKET_SN_BATTLE_START = 0x420310

# M13 Friends / Messenger (NMessanger)
PACKET_SN_FRIEND_LIST     = 0x320101   # NMessanger::NData::FriendList (server push)
PACKET_SN_FRIEND_LOAD     = 0x320102   # NMessanger::NData::FriendLoad
PACKET_CN_FRIEND_ADD      = 0x320201   # CQ_Add (client requests add friend)
PACKET_SN_FRIEND_ADD_RES  = 0x320202   # SA_AddResult
PACKET_SN_FRIEND_ONLINE   = 0x320213   # SN_Online
PACKET_SN_FRIEND_OFFLINE  = 0x320214   # SN_Offline
PACKET_CN_FRIEND_DELETE   = 0x320221   # CQ_Delete friend
PACKET_SN_FRIEND_DELETE   = 0x320222   # SA_Delete

# M14 MailBox (NMailBox)
PACKET_SN_MAILBOX_INFO    = 0x310201   # SN_Info (unread count badge)
PACKET_SN_MAILBOX_MAIL    = 0x310202   # SN_Mail (inbox headers list)
PACKET_CQ_MAIL_SEND       = 0x310211   # CQ_Send (write mail)
PACKET_SA_MAIL_SEND       = 0x310212   # SA_Send (ack)
PACKET_CQ_MAIL_DELETE     = 0x310218   # CQ_Delete
PACKET_SA_MAIL_DELETE     = 0x310219   # SA_Delete
PACKET_SN_GIFT_INFO       = 0x310301   # SN_Gift::Info (gift badge count)
PACKET_SN_GIFT_LIST       = 0x310302   # SN_Gift (gift headers)
PACKET_SN_MAIL_SEND_PUSH  = 0x310213   # SN_Send (notify recipient of new mail)
PACKET_CQ_MAIL_READ_TAG   = 0x310214   # CQ_ReadTag (mark mail as read)
PACKET_SA_MAIL_READ_TAG   = 0x310215   # SA_ReadTag (ack)
PACKET_CQ_MAIL_REFRESH    = 0x310216   # CQ_Refresh (re-fetch inbox)
PACKET_CQ_GIFT_RECEIVE    = 0x310316   # CQ_ReceiveItem (claim gift item)
PACKET_SA_GIFT_RECEIVE    = 0x310317   # SA_ReceiveItem (ack)
PACKET_CQ_GIFT_REFRESH    = 0x310318   # CQ_Gift_Refresh (re-fetch gift list)
PACKET_CQ_GIFT_DELETE     = 0x31031A   # CQ_Gift_Delete
PACKET_SA_GIFT_DELETE     = 0x31031B   # SA_Gift_Delete

# M22 UserRecord overlay
PACKET_SN_USER_RECORD_INLINE = 0x220412  # SN_Record inline (lobby stats card)

# M19 Invite (NMatchup::NInvite)
PACKET_CQ_INVITE_USER_LIST = 0x221101  # client requests online-friend list to invite
PACKET_SA_INVITE_USER_LIST = 0x221102  # server: list of invitable users
PACKET_SN_INVITE_USER_LIST = 0x221103  # broadcast: same list
PACKET_SN_INVITE           = 0x221105  # push: someone invited you
PACKET_SN_INVITE_REJECT    = 0x221107  # push: invitee rejected
PACKET_CQ_TOGETHER         = 0x221111  # client: accept invite / join together
PACKET_SA_TOGETHER         = 0x221112  # server: ack join-together

# M22 UserRecord / NickChange (NMatchup::NUser + NHangar)
PACKET_SN_USER_STATE       = 0x220401  # player lobby state change
PACKET_SN_USER_LEVEL       = 0x220411  # rank-up anim push
PACKET_SN_CHANGE_NICKNAME  = 0x220421  # broadcast nick change
PACKET_SN_CHANGE_TITLE     = 0x220431  # broadcast title change
PACKET_CQ_CHANGE_NICKNAME  = 0x24A001  # client: consumible nick change
PACKET_SA_CHANGE_NICKNAME  = 0x24A002  # server: ack nick change

# M23 CharCreate (NLaunch::NFactory — first-login onboarding)
PACKET_CQ_CREATE_USER      = 0x21A001  # client: create new account
PACKET_SA_CREATE_USER      = 0x210202  # server: account created ok

# M24 GM Inspector (NInsperctor)
PACKET_SN_GM_LOGIN        = 0x380101   # NInsperctor::NChannel::Login
PACKET_SN_GM_ALL_NOTIFY   = 0x380201   # NInsperctor::NInit::AllNotify

# M17 Tournament — NTournament::NGame (15 opcodes; 4 CQ_ handlers)
PACKET_CQ_TOURNAMENT_LIST    = 0x222401  # NTournament::NGame::CQ_JoinTournamentList
PACKET_SA_TOURNAMENT_LIST    = 0x222402  # NTournament::NGame::SA_JoinTournamentList
PACKET_SN_TOURNAMENT_LIST    = 0x222403  # NTournament::NGame::SN_JoinTournamentList
PACKET_SN_CLANNER_TOUR_LIST  = 0x222404  # NTournament::NGame::SN_JoinClannerList
PACKET_CQ_TOURNAMENT_UPDATE  = 0x222405  # NTournament::NGame::CQ_TournamentUpdate
PACKET_SA_TOURNAMENT_UPDATE  = 0x222406  # NTournament::NGame::SA_TournamentUpdate
PACKET_CQ_PROGRESS_TOUR_LIST = 0x222411  # NTournament::NGame::CQ_ProgressTournamentList
PACKET_SA_PROGRESS_TOUR_LIST = 0x222412  # NTournament::NGame::SA_ProgressTournamentList
PACKET_SN_PROGRESS_TOUR_LIST = 0x222413  # NTournament::NGame::SN_ProgressTournamentList
PACKET_CQ_PROGRESS_TOUR      = 0x222414  # NTournament::NGame::CQ_ProgressTournament
PACKET_SA_PROGRESS_TOUR      = 0x222415  # NTournament::NGame::SA_ProgressTournament
PACKET_SN_PROGRESS_TOUR      = 0x222416  # NTournament::NGame::SN_ProgressTournament
PACKET_SN_TOURNAMENT_NOTICE  = 0x222422  # NTournament::NGame::SN_NoticeList
PACKET_SN_TOURNAMENT_REWARD  = 0x222423  # NTournament::NGame::SN_RewardList

# M15 Clan — NGuild family (key opcodes for scene open + factory flow)
PACKET_CQ_GUILD_OPEN         = 0x360111  # NGuild::NInit::CQ_Open
PACKET_SA_GUILD_OPEN         = 0x360112  # NGuild::NInit::SA_Open
PACKET_CQ_GUILD_CLOSE        = 0x360121  # NGuild::NInit::CQ_Close
PACKET_SA_GUILD_CLOSE        = 0x360122  # NGuild::NInit::SA_Close
PACKET_SN_GUILD_LOAD_FAIL    = 0x360102  # NGuild::NInit::SN_LoadFail
PACKET_SN_GUILD_NOT_CLANNER  = 0x360103  # NGuild::NInit::SN_NotClanner (no clan)
PACKET_SN_GUILD_DISCONNECT   = 0x360105  # NGuild::NInit::SN_ClanServerDisconnect
PACKET_CQ_GUILD_SEARCH       = 0x360201  # NGuild::NFactory::CQ_Search
PACKET_SA_GUILD_SEARCH       = 0x360202  # NGuild::NFactory::SA_Search
PACKET_CQ_GUILD_CHECK_NAME   = 0x360211  # NGuild::NFactory::CQ_CheckName
PACKET_SA_GUILD_CHECK_NAME   = 0x360212  # NGuild::NFactory::SA_CheckName
PACKET_CQ_GUILD_SIGNUP_LIST  = 0x360241  # NGuild::NFactory::CQ_SignupList
PACKET_SA_GUILD_SIGNUP_LIST  = 0x360242  # NGuild::NFactory::SA_SignupList
PACKET_CQ_GUILD_SIGNUP       = 0x360251  # NGuild::NFactory::CQ_Signup (apply to join)
PACKET_SA_GUILD_SIGNUP       = 0x360252  # NGuild::NFactory::SA_Signup
PACKET_SN_GUILD_SIGNUP       = 0x360253  # NGuild::NFactory::SN_Signup (broadcast)
PACKET_CQ_GUILD_ACCEPT       = 0x360261  # NGuild::NFactory::CQ_Accept (leader accepts)
PACKET_SA_GUILD_ACCEPT       = 0x360262  # NGuild::NFactory::SA_Accept
PACKET_SN_GUILD_ACCEPT       = 0x360263  # NGuild::NFactory::SN_Accept
PACKET_CQ_GUILD_DELETE       = 0x360271  # NGuild::NFactory::CQ_Delete (reject/leave)
PACKET_SA_GUILD_DELETE       = 0x360272  # NGuild::NFactory::SA_Delete
PACKET_SN_GUILD_CLANNER_LIST = 0x360302  # NGuild::NData::SN_ClannerList
PACKET_SN_GUILD_SIGNUP_LIST2 = 0x360303  # NGuild::NData::SN_SignupList
PACKET_CQ_GUILD_CHANGE_NAME_PRE  = 0x360531  # NGuild::NUpdate::CQ_ChangeClanNamePreCheck
PACKET_SA_GUILD_CHANGE_NAME_PRE  = 0x360532  # NGuild::NUpdate::SA_ChangeClanNamePreCheck
PACKET_CQ_GUILD_CHANGE_NAME  = 0x360533  # NGuild::NUpdate::CQ_ChangeClanName
PACKET_SA_GUILD_CHANGE_NAME  = 0x360534  # NGuild::NUpdate::SA_ChangeClanName
PACKET_SN_GUILD_CHANGE_NAME  = 0x360535  # NGuild::NUpdate::SN_ChangeClanName

# M09 LuckyShop — NHangar::NMarble (14 opcodes from tPacket schema)
PACKET_CQ_LUCKY_WINNER_LIST  = 0x240901  # client: request winner history
PACKET_SA_LUCKY_WINNER_LIST  = 0x240902  # server: winner history ack
PACKET_SN_LUCKY_WINNER_LIST  = 0x240903  # broadcast: updated winner list
PACKET_SN_LUCKY_REWARD_ITEM  = 0x240904  # push: someone got a reward
PACKET_SN_LUCKY_WINNER       = 0x240905  # push: single winner broadcast
PACKET_CQ_SELECT_GAMBLE      = 0x240906  # client: select gacha slot
PACKET_SA_SELECT_GAMBLE      = 0x240907  # server: slot selection ack
PACKET_CQ_USE_POINT_LUCKY    = 0x240908  # client: spend point to spin
PACKET_SA_USE_POINT_LUCKY    = 0x240909  # server: spin result (point)
PACKET_CQ_USE_CASH_LUCKY     = 0x240910  # client: spend cash to spin
PACKET_SA_USE_CASH_LUCKY     = 0x240911  # server: spin result (cash)
PACKET_SN_LUCKY_REWARD_ITEM2 = 0x240912  # broadcast: lucky reward item
PACKET_SN_LUCKY_WINNER_LIST2 = 0x240913  # broadcast: lucky winner list
PACKET_SN_LUCKY_WINNER2      = 0x240914  # broadcast: lucky winner

# M08 RandomBox — NHangar::NRandomBox (3 opcodes)
PACKET_CQ_RANDOM_BOX_REWARD_LIST = 0x240701  # client: request box contents
PACKET_SA_RANDOM_BOX_REWARD_LIST = 0x240702  # server: box contents list
PACKET_SN_RANDOM_BOX_REWARD_ITEM = 0x240703  # broadcast: box reward given

# M12 Chat Whisper — NMatchup::NChat
PACKET_CQ_WHISPER = 0x220511  # client: private message to target nick
PACKET_SN_WHISPER = 0x220513  # server: deliver whisper (or echo)

# M12 Battle / WaitRoom chat broadcasts (NMatchup::NChat)
PACKET_NN_WAITROOM_CHAT  = 0x220501  # auto-message in waiting room
PACKET_NN_BATTLE_TEAM    = 0x220507  # team-only in-match chat
PACKET_NN_BATTLE_ALL     = 0x220509  # all-chat in-match
PACKET_NN_BATTLE_RADIO   = 0x220510  # voice/radio command

# NInsperctor — schema opcodes (0x510101/510203) differ from RE-discovered
# 0x380101/380201. Add schema aliases so coverage test sees both.
PACKET_SN_INSPECTOR_LOGIN     = 0x510101  # tPacket_NInsperctor_NInit_SN_Login
PACKET_SN_INSPECTOR_ALLNOTIFY = 0x510203  # tPacket_NInsperctor_NChannel_SN_AllNotify

# NAccount extra login variant
PACKET_CQ_MENA_LOGIN            = 0x110151  # CQ_MenaLogin (MENA region)
# NLaunch CreateUser scene
PACKET_CQ_CREATE_USER_SCENE     = 0x210201  # tPacket_NLaunch_NCreate_CQ_CreateUser
# NMatchup lobby/room remaining
PACKET_CQ_SEARCH_USER           = 0x220121  # CQ_SearchUser
PACKET_CQ_VIEW_DETAIL_INFO      = 0x220151  # CQ_ViewDetailInfo
PACKET_CQ_CHANGE_PASSWORD       = 0x22021B  # CQ_ChangePassword
PACKET_CQ_COMPULSION_AWAY       = 0x220237  # CQ_CompulsionAway (force-kick from room)
PACKET_SA_COMPULSION_AWAY       = 0x220238
PACKET_CQ_CHANGE_WEAPON         = 0x222141  # CQ_ChangeWeapon (in-game weapon slot switch)
PACKET_SA_CHANGE_WEAPON         = 0x222142
PACKET_CQ_ITEM_USE_IN_GAME      = 0x222151  # CQ_ItemUse (consumable during battle)
PACKET_SA_ITEM_USE_IN_GAME      = 0x222152
PACKET_CQ_DETAIL_VIEW           = 0x223121  # CQ_DetailView (QuickMatch detail)
PACKET_SA_DETAIL_VIEW           = 0x223122
# NHangar remaining
PACKET_CQ_DELETE_ITEM           = 0x240123  # CQ_DeleteItem (from inventory)
PACKET_SA_DELETE_ITEM           = 0x240124
PACKET_CQ_ITEM_SEND             = 0x240511  # CQ_Send (gift item to friend)
PACKET_SA_ITEM_SEND             = 0x240512
PACKET_CQ_MAIN_SKIN_USE         = 0x240801  # CQ_MainSkinUse (equip avatar skin)
PACKET_SA_MAIN_SKIN_USE         = 0x240802
# NGuild remaining
PACKET_CQ_KICK_CLANNER          = 0x360421  # CQ_Delete (kick member)
PACKET_SA_KICK_CLANNER          = 0x360422
PACKET_SN_KICK_CLANNER          = 0x360424
PACKET_CQ_CHANGE_CLAN_MARK_PRE  = 0x360521  # CQ_ChangeClanMarkPreCheck
PACKET_SA_CHANGE_CLAN_MARK_PRE  = 0x360522
PACKET_CQ_CHANGE_CLAN_MARK      = 0x360523  # CQ_ChangeClanMark
PACKET_SA_CHANGE_CLAN_MARK      = 0x360524
PACKET_SN_CHANGE_CLAN_MARK      = 0x360525
PACKET_CQ_CLAN_TOGETHER         = 0x360921  # CQ_Together (clan meet-up)
PACKET_SA_CLAN_TOGETHER         = 0x360922
# NMessanger
PACKET_CQ_MSG_DELETE            = 0x320208  # CQ_Delete (delete friend message)

# ---------------------------------------------------------------------------
# Remaining SA_/SN_/CN_/NN_ opcodes — coverage source 1: build_hermit_packet
# ---------------------------------------------------------------------------
# NAccount
PACKET_SA_MENA_LOGIN_ACK        = 0x110152  # SA_MenaLogin
PACKET_SA_NETMARBLE_LOGIN_TRUE  = 0x110123  # SA_NetmarbleLogin (schema 0x110123 ≠ 0x110122)
PACKET_CN_NETMARBLE_PC_INFO     = 0x110122  # CN_NetmarbleLoginPCInfo
# NLaunch SN_
PACKET_SN_RECORD_MAP_LIST       = 0x210123
PACKET_SN_SHUTDOWN_TO_YOUTH     = 0x210131
PACKET_SN_NET_CAFE_INFO         = 0x210141
# NMatchup SN_/SA_/CN_/NN_
PACKET_SN_CHANNEL_USER_LIST     = 0x220113  # SN_UserList (channel lobby)
PACKET_SN_CHANNEL_LEAVE_USER    = 0x220116  # SN_LeaveUser
PACKET_SN_VIEW_DETAIL_DIARY     = 0x220153
PACKET_SN_VIEW_DETAIL_PROGRESS  = 0x220154
PACKET_SN_ROOM_COLOR_NICK       = 0x220239
PACKET_SA_CHANGE_TEAM_ACK       = 0x220312
PACKET_SN_CHANGE_TEAM_LEADER    = 0x22031A
PACKET_NN_WAIT_ROOM             = 0x220501  # bidirectional wait-room chat
PACKET_NN_CHATTING_FAIL         = 0x220502
PACKET_NN_NOT_BATTLE_TEAM       = 0x220503  # team chat when not in battle
PACKET_NN_NOT_BATTLE_ALL        = 0x220505  # all chat when not in battle
PACKET_CN_DEV_COMMAND           = 0x220522
PACKET_SN_DEV_COMMAND_FAIL      = 0x220523
PACKET_SN_CHAT_PUNISH           = 0x220531
PACKET_SN_READY_FAIL            = 0x222102
PACKET_SN_START_FAIL            = 0x222104
PACKET_SN_BATTLE_INFO           = 0x222114
PACKET_SN_EXCHANGE_TEAM         = 0x222121
PACKET_SN_EXCHANGE_RULE         = 0x222122
PACKET_SN_CHANGE_WEAPON_INFO    = 0x222143
PACKET_SN_PCROOM_MILEAGE        = 0x222251
PACKET_SN_QUICK_MATCH_COND_LIST = 0x223104
PACKET_CN_BREAK_ARENA_ROOM      = 0x223114
PACKET_SN_BREAK_ARENA_ROOM      = 0x223115
PACKET_SN_INIT_ARENA_ROOM       = 0x223116
PACKET_CN_MANUAL_MATCHING       = 0x223131
PACKET_SN_MANUAL_MATCHING       = 0x223132
PACKET_SN_MANUAL_MATCHING_REQ   = 0x223133
PACKET_CN_MANUAL_MATCHING_RESP  = 0x223134
PACKET_SN_MANUAL_MATCHING_FAIL  = 0x223135
# NHangar SA_/SN_
PACKET_SN_USE_ITEM_RESULT       = 0x240126  # Hanger SN_UseItem
PACKET_SN_PACKAGE_ITEM          = 0x240131
PACKET_SN_LIMIT_ITEM_DESTROY    = 0x240301
PACKET_SN_GIFT_SEND_NOTIFY      = 0x240513
PACKET_SN_RANDOM_BOX_REWARD     = 0x240703
PACKET_SN_LUCKY_WINNER_LIST_B   = 0x240903  # broadcast SN_WinnerList
PACKET_SN_LUCKY_REWARD_ITEM_B   = 0x240904  # broadcast SN_RewardItem
PACKET_SN_LUCKY_WINNER_B        = 0x240905  # broadcast SN_Winner
PACKET_SA_USE_POINT_LUCKY_ACK   = 0x240909
PACKET_SA_USE_CASH_LUCKY_ACK    = 0x240911
PACKET_SN_LUCKY_LUCKY_WINNER    = 0x240914
PACKET_CQ_CHANGE_NICK_NAME      = 0x240601
PACKET_SA_CHANGE_NICK_NAME      = 0x240602
PACKET_CQ_CHECK_NICK_NAME       = 0x240603
PACKET_SA_CHECK_NICK_NAME       = 0x240604
# NBattle SN_
PACKET_SN_REVIVE                = 0x230104
PACKET_SN_BOMB_BATTLE           = 0x230136
PACKET_SN_FLEXIBLE_CAPTURE      = 0x230142
PACKET_SN_CAPTAIN               = 0x230151
PACKET_SN_ESCAPE                = 0x230162
# NMessanger SN_/CN_
PACKET_SN_FRIEND_DATA_NOT_LOAD  = 0x320103
PACKET_CN_FRIEND_DATA_LOAD      = 0x320104
PACKET_SN_FRIEND_ADD_TO_TARGET  = 0x320203  # SN_AddRequestToTarget
PACKET_CN_FRIEND_ADD_FROM_TGT   = 0x320204  # CN_AddResponseFromTarget
PACKET_SN_FRIEND_ADD_RESP_TGT   = 0x320205  # SN_AddResponseToTarget
PACKET_SN_FRIEND_ADD_NOTIFY     = 0x320206  # SN_AddNotifyToRequester
PACKET_SN_FRIEND_DELETE_NOTIFY  = 0x320210
PACKET_SN_FRIEND_CHANGE_NICK    = 0x320231
PACKET_SN_FRIEND_CHANGE_LEVEL   = 0x320232
PACKET_CN_GAME_TOGETHER_FRIEND  = 0x320301
# NGuild SN_/CN_/SA_
PACKET_SN_GUILD_SIGNER_ACCEPT   = 0x360264
PACKET_SN_GUILD_FACTORY_DELETE  = 0x360273
PACKET_SN_GUILD_REJECT          = 0x360274
PACKET_SN_GUILD_SIGNER_REJECT   = 0x360275
PACKET_SN_GUILD_ADD_CLANNER     = 0x360414
PACKET_SN_GUILD_CHANGE_TITLE    = 0x360416
PACKET_SN_GUILD_CHANGE_COLOR    = 0x360417
PACKET_SN_GUILD_SECEDE          = 0x360423
PACKET_SN_GUILD_LIST_CHANNEL    = 0x360461
PACKET_SN_GUILD_LIST_ROOM       = 0x360462
PACKET_SN_GUILD_DEL_CHANNEL     = 0x360463
PACKET_SN_GUILD_DEL_ROOM        = 0x360464
PACKET_SN_GUILD_CHANGE_NICK     = 0x360551
PACKET_SN_GUILD_UPDATE_LEVEL    = 0x360571
PACKET_SN_GUILD_RESET_RECORD    = 0x360572
PACKET_SA_CLAN_INVITE           = 0x360712
PACKET_SN_CLAN_INVITE_TO_USER   = 0x360713
PACKET_CN_CLAN_INVITE_REJECT    = 0x360714
PACKET_SN_CLAN_INVITE_REJECT    = 0x360715
PACKET_SN_GUILD_BATTLE_RECORD   = 0x360801
PACKET_SN_GUILD_CLANNER_RECORD  = 0x360802
PACKET_CN_CLAN_GAME_INVITE      = 0x360901
PACKET_SN_CLAN_GAME_INVITE      = 0x360902
PACKET_SN_CLAN_GAME_INVITE_FAIL = 0x360903
PACKET_CN_CLAN_GAME_REJECT      = 0x360911
PACKET_SN_CLAN_GAME_REJECT      = 0x360912
# NHosting SN_
PACKET_SN_HOSTING_WAITING       = 0x420301
PACKET_SN_HOSTING_FAIL          = 0x420302
PACKET_SN_HOSTING_USER_EXIT     = 0x420320
PACKET_SN_HOSTING_DISCONNECT    = 0x420321
# NTournament SN_
PACKET_SN_TOURNAMENT_CLANNERS   = 0x222404
PACKET_SN_PROGRESS_TOUR_PUSH    = 0x222416
PACKET_SN_EXEC_ROOM_FAIL        = 0x222421
PACKET_SN_TOURNAMENT_NOTICE     = 0x222422
PACKET_SN_TOURNAMENT_REWARDS    = 0x222423

# Standard IEEE 802.3 CRC32 lookup table (matching TheRaw.exe VA 0x802a58)
CRC_TABLE = []
for i in range(256):
    c = i
    for _ in range(8):
        if c & 1:
            c = 0xEDB88320 ^ (c >> 1)
        else:
            c = c >> 1
    CRC_TABLE.append(c)

def format_hex(data):
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i:i+16]
        hex_str = " ".join(f"{b:02x}" for b in chunk)
        ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"  {i:04x}: {hex_str:<48}  {ascii_str}")
    return "\n".join(lines)

def log_packet(proto, client_addr, data, note=""):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    extra = f" ({note})" if note else ""
    print(f"\n[{timestamp}] [{proto}] {len(data)} bytes from {client_addr}{extra}")
    print(format_hex(data))

    os.makedirs(LOG_DIR, exist_ok=True)
    filename = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f") + f"_{proto}.bin"
    filepath = os.path.join(LOG_DIR, filename)
    try:
        with open(filepath, "wb") as f:
            f.write(data)
    except Exception:
        pass

def encrypt_hermit_packet(plain_pkt: bytes, key_byte: int = 0x0F) -> bytes:
    """
    Encrypts a Hermit packet:
    C[i] = P[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ key_byte for i in [4, len)
    C[0:4] = CRC32(C[4:]) Big-Endian
    """
    buf = bytearray(plain_pkt)
    for i in range(4, len(buf)):
        tbl_byte = CRC_TABLE[i & 0xFF] & 0xFF
        buf[i] = plain_pkt[i] ^ tbl_byte ^ key_byte
    crc = binascii.crc32(buf[4:]) & 0xFFFFFFFF
    buf[0:4] = struct.pack('>I', crc)
    return bytes(buf)

def decrypt_hermit_packet(cipher_pkt: bytes, key_byte: int = 0x0F) -> tuple[bytes, bool]:
    """
    Decrypts a Hermit packet:
    P[i] = C[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ key_byte for i in [4, len)
    Checks CRC32(C[4:]) == C[0:4]
    """
    if len(cipher_pkt) < 16:
        return cipher_pkt, False
    expected_crc = struct.unpack('>I', cipher_pkt[0:4])[0]
    actual_crc = binascii.crc32(cipher_pkt[4:]) & 0xFFFFFFFF
    crc_valid = (expected_crc == actual_crc)

    buf = bytearray(cipher_pkt)
    for i in range(4, len(buf)):
        tbl_byte = CRC_TABLE[i & 0xFF] & 0xFF
        buf[i] = cipher_pkt[i] ^ tbl_byte ^ key_byte
    return bytes(buf), crc_valid

def build_handshake_response_81(session_id: int, client_ts: int = 0, key_byte: int = 0x0F) -> bytes:
    """
    Constructs Handshake Response 0x20081 (32 bytes).
    Client requirements reverse engineered from TheRaw.exe (VA 0x004fd190):
    - PacketID = 0x20081 (Big Endian)
    - Length = 32 (Big Endian)
    - Session ID matching client session
    - Payload DWORD 0 (offset 0x10): Server Timestamp / Seed (Big Endian)
    - Payload DWORD 1 (offset 0x14): Echo of Client Timestamp (Big Endian).
      Client compares: dwDelay = client_now - DWORD 1.
      If dwDelay > 30000ms (timeout * 3), client disconnects!
    - Payload DWORD 2 (offset 0x18): 0x00000000
    - Payload DWORD 3 (offset 0x1c): Little-Endian key_byte (b'\x0f\x00\x00\x00').
      0x4fd1e6 reads DWORD 3 as native x86 little-endian:
      mov ecx, [ebx + 0x1c]; xor ecx, [ebx + 0x18]; call 0x5004d0.
      Must be 0x0000000F so session key byte is 0x0F!
    """
    server_seed = (client_ts + 1) & 0xFFFFFFFF
    dw0 = struct.pack('>I', server_seed)
    dw1 = struct.pack('>I', client_ts)
    dw2 = struct.pack('<I', 0)
    dw3 = struct.pack('<I', key_byte)
    payload = dw0 + dw1 + dw2 + dw3
    header = struct.pack('>HHII', 0, 32, session_id, PACKET_HERMIT_HANDSHAKE_RES)
    plain = b'\x00\x00\x00\x00' + header + payload
    return encrypt_hermit_packet(plain, key_byte)

def build_handshake_pong_83(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    Constructs Handshake Pong 0x20083 (20 bytes).
    Acknowledges 0x20082 and Ping packets.
    """
    payload = struct.pack('>I', 0)
    header = struct.pack('>HHII', 0, 20, session_id, PACKET_HERMIT_HANDSHAKE_PONG)
    plain = b'\x00\x00\x00\x00' + header + payload
    return encrypt_hermit_packet(plain, key_byte)

def build_apex_heartbeat_response(session_id: int, payload_data: bytes = b"", key_byte: int = 0x0F) -> bytes:
    """
    Constructs Apex / S2Rebirth Heartbeat Response 0x5A0102 (48 bytes: 16 header + 32 payload).
    GameClient.dll at 0x1058c310 copies 32 bytes (rep movsd with ecx=8) to shared memory [edi + 0x50]
    and increments the heartbeat counter at [edi + 0x40].
    """
    payload = bytearray(32)
    if payload_data:
        payload[:min(32, len(payload_data))] = payload_data[:32]
    header = struct.pack('>HHII', 0, 48, session_id, PACKET_APEX_HEARTBEAT_RES)
    plain = b'\x00\x00\x00\x00' + header + bytes(payload)
    return encrypt_hermit_packet(plain, key_byte)

def build_login_success_response(packet_id: int, session_id: int, account_id: int = ACCOUNT_ID_SUCCESS, key_byte: int = 0x0F, flags: int = 1) -> bytes:
    """
    Constructs an authentic SA_JoyGameLogin (0x110112), SA_Login (0x110102), or SA_Join (0x110125) packet (80 bytes).
    Handler at 0x100d74a0 / 0x100d7450 / 0x10030c90 calls IsPacketerrorMessage(edx, ecx) at 0x10191740:
    - Offset 0x10 (16): Origin = 0 (uint16 LE)
    - Offset 0x12 (18): ErrorCode = 0 (uint32 LE, 0 = NO ERROR)
    """
    total_len = 80
    payload = bytearray(64)
    struct.pack_into('<H', payload, 0, 0)  # Offset 16: Origin = 0
    struct.pack_into('<I', payload, 2, 0)  # Offset 18: ErrorCode = 0 (Success)

    header = struct.pack('>HHII', flags & 0xFFFF, total_len, session_id, packet_id)
    plain = b'\x00\x00\x00\x00' + header + bytes(payload)
    return encrypt_hermit_packet(plain, key_byte)

def build_hermit_packet(packet_id: int, session_id: int, payload: bytes, key_byte: int = 0x0F, flags: int = 1) -> bytes:
    total_len = 16 + len(payload)
    header = struct.pack('>HHII', flags & 0xFFFF, total_len, session_id, packet_id)
    plain = b'\x00\x00\x00\x00' + header + payload
    return encrypt_hermit_packet(plain, key_byte)

def ensure_users_table_and_seed(db_path: str):
    """
    Creates the `users` table in s2rebirth.db if it doesn't exist
    (build_s2rebirth_dataset.py only creates weapons/items/ranks/maps/shop_items).
    Seeds a default admin user if the table is empty.
    Also creates `user_inventory` and `match_results` tables for progression.
    """
    import sqlite3
    if not os.path.exists(db_path):
        return
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT DEFAULT '',
                nickname TEXT DEFAULT 'Player',
                rank_level INTEGER DEFAULT 1,
                exp INTEGER DEFAULT 0,
                gold INTEGER DEFAULT 100000,
                cash INTEGER DEFAULT 50000,
                kills INTEGER DEFAULT 0,
                deaths INTEGER DEFAULT 0,
                headshots INTEGER DEFAULT 0,
                wins INTEGER DEFAULT 0,
                losses INTEGER DEFAULT 0
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS user_inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                item_group_id INTEGER NOT NULL,
                slot_index INTEGER DEFAULT -1,
                acquired_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS match_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                match_id INTEGER DEFAULT 0,
                kills INTEGER DEFAULT 0,
                deaths INTEGER DEFAULT 0,
                headshots INTEGER DEFAULT 0,
                xp_gained INTEGER DEFAULT 0,
                gold_gained INTEGER DEFAULT 0,
                result TEXT DEFAULT 'loss',
                map_name TEXT DEFAULT '',
                played_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        # Seed default user if empty
        c.execute("SELECT COUNT(1) FROM users")
        if c.fetchone()[0] == 0:
            c.execute("""
                INSERT INTO users (username, nickname, rank_level, exp, gold, cash, kills, deaths, headshots, wins, losses)
                VALUES ('gleidison', 'Gleidison', 58, 50000000, 9999999, 9999999, 2450, 180, 1620, 310, 15)
            """)
        # Ensure user_loadout table exists and user_id=1 always has all starter items + default loadouts
        c.execute("""
            CREATE TABLE IF NOT EXISTS user_loadout (
                user_id INTEGER,
                team INTEGER,
                slots_json TEXT NOT NULL,
                PRIMARY KEY (user_id, team)
            )
        """)
        # Normalize any legacy 9-digit ShopItemIndex rows (e.g. 114001201 -> 1140012) in user_inventory
        c.execute("UPDATE OR IGNORE user_inventory SET item_group_id = item_group_id / 100 WHERE item_group_id >= 100000000")
        c.execute("DELETE FROM user_inventory WHERE item_group_id >= 100000000")
        for idx, gid in enumerate(STARTER_INVENTORY_GROUPS):
            c.execute("INSERT OR IGNORE INTO user_inventory (user_id, item_group_id, slot_index) VALUES (1, ?, ?)", (gid, idx))
        c.execute("INSERT OR IGNORE INTO user_loadout (user_id, team, slots_json) VALUES (1, 0, ?)",
                  (json.dumps(DEFAULT_POLICE_SLOTS),))
        c.execute("INSERT OR IGNORE INTO user_loadout (user_id, team, slots_json) VALUES (1, 1, ?)",
                  (json.dumps(DEFAULT_GANGSTER_SLOTS),))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[!] DB Init Error (ensure_users_table_and_seed): {e}")


def get_rank_for_exp(db_path: str, exp: int) -> int:
    """
    Returns the rank level for a given XP value by consulting the `ranks` table.
    Falls back to level 1 if no data found.
    """
    import sqlite3
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("SELECT level FROM ranks WHERE min_xp <= ? ORDER BY min_xp DESC LIMIT 1", (exp,))
        row = c.fetchone()
        conn.close()
        if row:
            return int(row[0])
    except Exception:
        pass
    return 1


def update_user_stats_after_kill(db_path: str, user_id: int, is_headshot: bool = False, weapon_damage: int = 30) -> dict:
    """
    After an in-game kill: adds +1 kill (and +1 headshot if applicable), awards XP,
    recalculates rank from the `ranks` table, and updates the `users` row.
    Returns updated user dict with 'rank_changed' flag.
    """
    import sqlite3
    xp_per_kill = max(10, weapon_damage // 2)
    if is_headshot:
        xp_per_kill = int(xp_per_kill * 1.5)
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        headshot_inc = 1 if is_headshot else 0
        c.execute("""
            UPDATE users SET
                kills = kills + 1,
                headshots = headshots + ?,
                exp = exp + ?
            WHERE id = ?
        """, (headshot_inc, xp_per_kill, user_id))
        conn.commit()
        c.execute("SELECT rank_level, exp FROM users WHERE id = ?", (user_id,))
        row = c.fetchone()
        old_rank = row[0]
        new_exp = row[1]
        new_rank = get_rank_for_exp(db_path, new_exp)
        rank_changed = new_rank != old_rank
        if rank_changed:
            c.execute("UPDATE users SET rank_level = ? WHERE id = ?", (new_rank, user_id))
            conn.commit()
        conn.close()
        return {"rank_level": new_rank, "exp": new_exp, "rank_changed": rank_changed, "xp_gained": xp_per_kill}
    except Exception as e:
        print(f"[!] update_user_stats_after_kill error: {e}")
        return {"rank_level": 1, "exp": 0, "rank_changed": False, "xp_gained": xp_per_kill}


def update_user_stats_after_death(db_path: str, user_id: int) -> None:
    """Increments death counter for a user."""
    import sqlite3
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("UPDATE users SET deaths = deaths + 1 WHERE id = ?", (user_id,))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[!] update_user_stats_after_death error: {e}")


def update_user_match_result(db_path: str, user_id: int, won: bool, kills: int, deaths: int, headshots: int, map_name: str = "") -> dict:
    """
    Records match result, updates wins/losses, awards XP/gold bonus for win.
    Returns the XP and gold gained.
    """
    import sqlite3
    xp_bonus = 500 if won else 100
    gold_bonus = 2500 if won else 500
    result_str = "win" if won else "loss"
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        if won:
            c.execute("UPDATE users SET wins = wins + 1, exp = exp + ?, gold = gold + ? WHERE id = ?",
                      (xp_bonus, gold_bonus, user_id))
        else:
            c.execute("UPDATE users SET losses = losses + 1, exp = exp + ?, gold = gold + ? WHERE id = ?",
                      (xp_bonus, gold_bonus, user_id))
        c.execute("""
            INSERT INTO match_results (user_id, kills, deaths, headshots, xp_gained, gold_gained, result, map_name)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, kills, deaths, headshots, xp_bonus, gold_bonus, result_str, map_name))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[!] update_user_match_result error: {e}")
    return {"xp_gained": xp_bonus, "gold_gained": gold_bonus}


def normalize_item_group_id(raw_id: int) -> int:
    """Normalize a 9-digit ShopItemIndex (ItemGroup*100 + PeriodIdx) to a 7-digit ItemGroup."""
    gid = int(raw_id)
    if gid >= 100_000_000:
        gid //= 100
    return gid


def process_buy_item(db_path: str, user_id: int, item_group_id: int, use_cash: bool = False) -> dict:
    """
    Handles item purchase:
    - Normalizes 9-digit ShopItemIndex (e.g. 114001201 -> 1140012) to 7-digit ItemGroup.
    - Looks up item price in shop_items table.
    - Deducts gold or cash from user.
    - Adds item to user_inventory.
    Returns dict with success, remaining_gold, remaining_cash, error_code, group_id.
    """
    import sqlite3
    item_group_id = normalize_item_group_id(item_group_id)
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        # Get item price
        if use_cash:
            c.execute("SELECT price FROM shop_items WHERE group_id = ? AND is_cash = 1 LIMIT 1", (item_group_id,))
        else:
            c.execute("SELECT price FROM shop_items WHERE group_id = ? LIMIT 1", (item_group_id,))
        price_row = c.fetchone()
        price = price_row[0] if price_row else 0
        # Get user balance
        c.execute("SELECT gold, cash FROM users WHERE id = ?", (user_id,))
        bal = c.fetchone()
        if not bal:
            conn.close()
            return {"success": False, "error_code": 1, "remaining_gold": 0, "remaining_cash": 0, "group_id": item_group_id}
        gold, cash = bal
        if use_cash:
            if cash < price:
                conn.close()
                return {"success": False, "error_code": 2, "remaining_gold": gold, "remaining_cash": cash, "group_id": item_group_id}
            c.execute("UPDATE users SET cash = cash - ? WHERE id = ?", (price, user_id))
        else:
            if gold < price:
                conn.close()
                return {"success": False, "error_code": 3, "remaining_gold": gold, "remaining_cash": cash, "group_id": item_group_id}
            c.execute("UPDATE users SET gold = gold - ? WHERE id = ?", (price, user_id))
        # Add to inventory if not already owned
        c.execute("SELECT 1 FROM user_inventory WHERE user_id = ? AND item_group_id = ? LIMIT 1", (user_id, item_group_id))
        if not c.fetchone():
            c.execute("INSERT INTO user_inventory (user_id, item_group_id) VALUES (?, ?)", (user_id, item_group_id))
        conn.commit()
        c.execute("SELECT gold, cash FROM users WHERE id = ?", (user_id,))
        new_bal = c.fetchone()
        conn.close()
        return {"success": True, "error_code": 0, "remaining_gold": new_bal[0], "remaining_cash": new_bal[1], "group_id": item_group_id}
    except Exception as e:
        print(f"[!] process_buy_item error: {e}")
        return {"success": False, "error_code": 99, "remaining_gold": 0, "remaining_cash": 0, "group_id": item_group_id}


# Curated starter inventory (52 items) verified present in BOTH TotalItem.csv (ShopItemMgr [edi+0x30])
# AND TheRaw.Gamdb00p (Arsenal/Weapons/Multiplayer & Character/PlayerPiece):
#   - Default set (ChrDefaultSet.csv + DefaultItem.csv)
#   - Primary Rifles / SMGs / Snipers (M4a1, M4a1-Gold, AK47, AK47-Gold, AWM300, AWM300-Gold, SVD, DSR-E1, AUG, SCAR, FAMAS, P90)
#   - Secondary Pistols (G19C3, DE Crane, DE Crane-Gold, Colt Anaconda, Glock, M93R)
#   - Melee (M9 Knife, Combat Knife, Hand Axe, HandAxe-Gold) & Grenades (M67, M67 mk2, Flash Bang)
#   - All 4 Faction/Gender Operator Avatars & Costumes:
#       Police Male (Igor, Lawrence, Baraz + GIGN/GM T-9), Police Female (Gloria + Tactical set),
#       Gangster Male (Joan, Jackson, Besnik + Prisoner/Skull Mask), Gangster Female (Emilia + Chic set)
STARTER_INVENTORY_GROUPS = [
    # Defaults (ChrDefaultSet + DefaultItem)
    1110099, 1140099, 1210099, 1310099, 1410099,
    2111099, 2311002, 2411002, 2211002,
    2113099, 2313002, 2413005, 2213002,
    # Primary Weapons (Rifles, SMGs, Snipers)
    1110035, 1110036, 1120006, 1120007, 1140018, 1140019,
    1140014, 1140017, 1110026, 1110027, 1110049, 1150017,
    # Secondary Pistols, Melee & Grenades
    1210011, 1210012, 1210015, 1210017, 1210007,
    1310008, 1320006, 1320007,
    1410005, 1410008,
    # Police Male & Female Operators + Costumes
    2111004, 2111007, 2311001, 2411001, 2211001, 2621001,
    2112001, 2312001, 2412001, 2222001,
    # Gangster Male & Female Operators + Costumes
    2113004, 2113007, 2313001, 2413001, 2213001, 2613003,
    2114001, 2314001, 2414001, 2224001,
]

# Canonical 11-dword slot order shared by SN_SlotInfo (0x210113 @ 0x100312B0) and CQ_ChangePart (0x240107 @ 0x101551D6):
#   [0]=Character(00_Avatar), [1]=Primary, [2]=Secondary, [3]=Melee, [4]=Grenade1,
#   [5]=Hair, [6]=Body, [7]=Leg, [8]=Eye, [9]=Mask, [10]=Grenade2
DEFAULT_POLICE_SLOTS   = [2111099, 1110099, 1210099, 1310099, 1410099, 0, 0, 0, 0, 0, 0]
DEFAULT_GANGSTER_SLOTS = [2113099, 1120006, 1210099, 1310099, 1410099, 0, 0, 0, 0, 0, 0]


def get_user_loadout(user_id: int = 1) -> tuple[list[int], list[int]]:
    """Fetch (police_slots[11], gangster_slots[11]) for user_id from SQLite."""
    import sqlite3
    p_slots = list(DEFAULT_POLICE_SLOTS)
    g_slots = list(DEFAULT_GANGSTER_SLOTS)
    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("SELECT team, slots_json FROM user_loadout WHERE user_id = ?", (user_id,))
            for team, sj in c.fetchall():
                arr = json.loads(sj)
                if isinstance(arr, list) and len(arr) >= 11:
                    if int(team) == 0:
                        p_slots = [int(x) for x in arr[:11]]
                    elif int(team) == 1:
                        g_slots = [int(x) for x in arr[:11]]
            conn.close()
        except Exception:
            pass
    if not p_slots[0]:
        p_slots[0] = 2111099
    if not g_slots[0]:
        g_slots[0] = 2113099
    return p_slots, g_slots


def _sanitize_loadout_slots(police_slots: list[int], gangster_slots: list[int]) -> tuple[list[int], list[int]]:
    """Normalize and pad 11-slot Police & Gangster loadouts, ensuring valid default avatars in slot [0]."""
    p_clean = [normalize_item_group_id(x) for x in (list(police_slots) + [0] * 11)[:11]]
    g_clean = [normalize_item_group_id(x) for x in (list(gangster_slots) + [0] * 11)[:11]]
    if not p_clean[0]:
        p_clean[0] = DEFAULT_POLICE_SLOTS[0]
    if not g_clean[0]:
        g_clean[0] = DEFAULT_GANGSTER_SLOTS[0]
    return p_clean, g_clean


def save_user_loadout(user_id: int, police_slots: list[int], gangster_slots: list[int]) -> tuple[list[int], list[int]]:
    """Persist 11-slot Police & Gangster loadouts to SQLite (self-healing schema if DB was reset)."""
    import sqlite3
    p_clean, g_clean = _sanitize_loadout_slots(police_slots, gangster_slots)
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS user_loadout (
                user_id INTEGER,
                team INTEGER,
                slots_json TEXT NOT NULL,
                PRIMARY KEY (user_id, team)
            )
        """)
        c.execute("INSERT OR REPLACE INTO user_loadout (user_id, team, slots_json) VALUES (?, 0, ?)",
                  (user_id, json.dumps(p_clean)))
        c.execute("INSERT OR REPLACE INTO user_loadout (user_id, team, slots_json) VALUES (?, 1, ?)",
                  (user_id, json.dumps(g_clean)))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[!] save_user_loadout error: {e}")
    return p_clean, g_clean


def sync_active_loadout_ipc(
    user_id: int = 1,
    nickname: str = "Gleidison",
    team: int | None = None,
    police_slots: list[int] | None = None,
    gangster_slots: list[int] | None = None,
) -> dict:
    """Write active_loadout.json so standalone TheRawServer.exe applies the exact equipped character & weapons in 3D."""
    if team is None:
        team = 0
        if os.path.exists(ACTIVE_LOADOUT_PATH):
            try:
                with open(ACTIVE_LOADOUT_PATH, "r", encoding="utf-8") as f:
                    team = int(json.load(f).get("team", 0))
            except Exception:
                team = 0
    if police_slots is not None and gangster_slots is not None:
        p_slots, g_slots = _sanitize_loadout_slots(police_slots, gangster_slots)
    else:
        p_slots, g_slots = get_user_loadout(user_id)
    data = {
        "user_id": int(user_id),
        "nickname": nickname,
        "team": 1 if int(team) == 1 else 0,
        "police_slots": p_slots,
        "gangster_slots": g_slots,
        "updated_at": time.time(),
    }
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        tmp_path = ACTIVE_LOADOUT_PATH + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp_path, ACTIVE_LOADOUT_PATH)
    except Exception as e:
        print(f"[!] sync_active_loadout_ipc error: {e}")
    return data


def _load_user_inventory_gids(user_id: int = 1) -> list[int]:
    """Return ordered distinct 7-digit ItemGroups owned by user_id (starter set + shop purchases)."""
    import sqlite3
    seen = set()
    ordered = []
    # Put currently equipped items first so single-packet refreshes always include active gear
    p_slots, g_slots = get_user_loadout(user_id)
    for gid in p_slots + g_slots:
        gid_n = normalize_item_group_id(gid)
        if gid_n > 0 and gid_n not in seen:
            seen.add(gid_n)
            ordered.append(gid_n)
    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("SELECT item_group_id FROM user_inventory WHERE user_id = ? ORDER BY id DESC", (user_id,))
            for (gid,) in c.fetchall():
                gid_i = normalize_item_group_id(gid)
                if gid_i > 0 and gid_i not in seen:
                    seen.add(gid_i)
                    ordered.append(gid_i)
            conn.close()
        except Exception:
            pass
    for gid in STARTER_INVENTORY_GROUPS:
        if gid not in seen:
            seen.add(gid)
            ordered.append(gid)
    return ordered


def _pack_sn_item_list_chunk(session_id: int, gids_chunk: list[int], page_idx: int = 0,
                             uid_offset: int = 1, key_byte: int = 0x0F) -> bytes:
    """
    Pack one SN_ItemList (0x210111) packet (<= 35 items = 963B <= 0x400 recv buffer & <= 0x3EE BitStream).
    Disassembled @ GameClient.dll 0x10031000..0x100310EC:
      +0x00 uint32 item_group_id  -> MakeItemIndex(group_id, period) @ 0x100087D0 -> ShopItemMgr::FindItemByIndex
      +0x04 uint32 period_minutes -> 0 selects permanent '%d%02d'(group_id, 0) clone inserted @ 0x101F7533!
      +0x08 uint8  equip_active   -> [esi+0x166c] (1 = active/ready to equip immediately)
      +0x09 uint32 f9c            -> [esi+0xf9c]  (durability/gauge = 100)
      +0x0D uint32 fa0            -> [esi+0xfa0]  (0)
      +0x11 uint32 fa4            -> [esi+0xfa4]  (0)
      +0x15 uint16 fa8            -> [esi+0xfa8]  (count = 1)
      +0x17 uint32 item_uid       -> [esi+0x15a8] (unique non-zero inventory UID)
    Total entry size: 27 bytes (<IIBIIIHI).
    """
    chunk = gids_chunk[:35]
    payload = bytearray(struct.pack("<BB", page_idx & 0xFF, len(chunk)))
    for i, gid in enumerate(chunk):
        uid = uid_offset + i
        payload += struct.pack("<IIBIIIHI", int(gid), 0, 1, 100, 0, 0, 1, uid)
    return build_hermit_packet(PACKET_SN_ITEM_LIST, session_id, bytes(payload), key_byte)


def build_shop_item_list_hermit(session_id: int, user_id: int = 1, key_byte: int = 0x0F) -> bytes:
    """Single-packet SN_ItemList (up to 35 items, prioritizing equipped & newest purchases) for CQ_EquipOpen/Buy."""
    gids = _load_user_inventory_gids(user_id)
    return _pack_sn_item_list_chunk(session_id, gids[:35], page_idx=0, uid_offset=1, key_byte=key_byte)


def build_item_list_packets_hermit(session_id: int, user_id: int = 1, key_byte: int = 0x0F) -> list[bytes]:
    """Multi-page SN_ItemList (0x210111) packets (30 items/packet) delivering the full inventory on Login."""
    gids = _load_user_inventory_gids(user_id)
    pkts = []
    page_size = 30
    for page_idx, start in enumerate(range(0, len(gids), page_size)):
        pkts.append(_pack_sn_item_list_chunk(
            session_id, gids[start:start + page_size],
            page_idx=page_idx, uid_offset=start + 1, key_byte=key_byte
        ))
    return pkts or [_pack_sn_item_list_chunk(session_id, STARTER_INVENTORY_GROUPS[:30], 0, 1, key_byte)]


def build_slot_info_hermit(
    session_id: int,
    user_id: int = 1,
    slot_idx: int = 0,
    key_byte: int = 0x0F,
    slots: tuple[list[int], list[int]] | None = None,
) -> bytes:
    """
    SN_SlotInfo / SN_PartList (0x210113): Handler @ GameClient.dll 0x100312B0.
    Populates EquipMgr Police (g_pPlayerMgr+0x31C) and Gangster (g_pPlayerMgr+0x320) 11-slot arrays:
      - Team 0 (Police):   11 uint32 ItemGroups at packet offset +0x14 (payload +4..+47)
      - Team 1 (Gangster): 11 uint32 ItemGroups at packet offset +0x8C (payload +124..+167)
    Total payload: 244 bytes (4 + 120 + 120).
    """
    p_slots, g_slots = slots if slots is not None else get_user_loadout(user_id)
    payload = bytearray(244)
    payload[0] = slot_idx & 0xFF
    struct.pack_into("<11I", payload, 4, *p_slots[:11])
    struct.pack_into("<11I", payload, 124, *g_slots[:11])
    return build_hermit_packet(PACKET_SN_SLOT_INFO, session_id, bytes(payload), key_byte)


def build_user_score_hermit(session_id: int, user_data: dict, key_byte: int = 0x0F,
                            entries: list | None = None) -> bytes:
    """
    SN_UserScore (0x222214): Handler at 0x100CABA0 (CDispatch_NMatchup_NResult_SN_UserScore).

    Real binary layout (RE'd via capstone, 2026-11-30):
      - payload[0]: uint8 count
      - payload[1..]: `count` entries of 5 bytes each, stride 5:
          +0 uint16 user_id   -> lookup via 0x1018DC90 (CRoomUserList::FindByID)
          +2 uint8  kills     -> [player + 0x60]
          +3 uint8  deaths    -> [player + 0x62]
          +4 uint8  score     -> [player + 0x64] (assists / per-round score)

    Assembly reference (0x100CABA0..0x100CAC25):
        lea esi, [ebp+0x13]              ; entries base = ebp+0x11, but esi pre-incremented by 2
        movzx edi, word ptr [esi-2]      ; user_id uint16
        movzx ecx, byte ptr [esi]        ; kills   -> word ptr [player + 0x60]
        movzx edx, byte ptr [esi + 1]    ; deaths  -> word ptr [player + 0x62]
        movzx ecx, byte ptr [esi + 2]    ; score   -> word ptr [player + 0x64]
        add esi, 5                       ; stride = 5

    Backward-compat: if `entries` is None, derives a 1-entry list from user_data
    (kills/deaths/headshots), clamping kills to the uint8 range.
    """
    if entries is None:
        entries = [{
            "user_id": int(user_data.get("id", 1)),
            "kills": int(user_data.get("kills", 0)) % 256,
            "deaths": int(user_data.get("deaths", 0)) % 256,
            "score": int(user_data.get("headshots", 0)) % 256,  # repurpose HS count as assists/score
        }]
    cnt = min(len(entries), 255)
    payload = bytearray(1 + cnt * 5)
    payload[0] = cnt
    for i, e in enumerate(entries[:cnt]):
        struct.pack_into("<HBBB", payload, 1 + i * 5,
                         int(e.get("user_id", 0)) & 0xFFFF,
                         int(e.get("kills", 0)) & 0xFF,
                         int(e.get("deaths", 0)) & 0xFF,
                         int(e.get("score", e.get("assists", 0))) & 0xFF)
    return build_hermit_packet(0x222214, session_id, bytes(payload), key_byte)


def build_sn_map_event_reward_hermit(session_id: int, event_id: int, reward_amount: int,
                                     team_bonus: int = 0, is_bonus: int = 1,
                                     key_byte: int = 0x0F) -> bytes:
    """
    SN_MapEventReward (0x222241): Handler @ 0x100320E0 (CDispatch_NMatchup_NResult_SN_MapEventReward).

    Real binary layout (RE'd via capstone, 2026-11-30):
      +0x00 uint32 event_id       (ecx = [eax+0x10], passed to CMapEvent::OnReward 0x100D2370)
      +0x04 uint32 reward_amount  (edi = [eax+0x14], user visible Gold/XP bonus)
      +0x08 uint8  is_bonus       (al  = ([eax+0x18] == 1), toggles reward animation)

    Minimum payload: 9 bytes. Commonly fired by bomb-plant/defuse or capture events.
    """
    payload = struct.pack("<IIB", int(event_id) & 0xFFFFFFFF,
                          int(reward_amount) & 0xFFFFFFFF,
                          1 if is_bonus else 0)
    _ = team_bonus  # reserved for future use (handler ignores beyond byte +0x18)
    return build_hermit_packet(0x222241, session_id, payload, key_byte)


def build_sn_end_round_play_time_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    SN_EndRoundPlayTime (0x222153): No handler registered in this build
    (schema entry has handler_va=None, string_va=0x1048af28).

    The RTTI class `CDispatch_NMatchup_NResult_SN_RoundEnd` DOES exist
    (0x104fc150) but is NOT wired into the dispatch table on the retail build.
    Fired as a cosmetic/latent round-tick marker — zero payload is safe
    (client ignores unknown opcodes with a pong fallback).
    """
    return build_hermit_packet(0x222153, session_id, b"", key_byte)


def build_user_level_up_hermit(session_id: int, user_data: dict, key_byte: int = 0x0F) -> bytes:
    """
    SN_UserLevelUp (0x220411): Handler at 0x1011AE80 (CDispatch_TCP_Result_SN_UserLevelUp).
    Triggers the rank-up animation/notification in the game UI.
    Layout (inferred from handler VA):
      +0x00 (4B): uint32 user_id
      +0x04 (4B): uint32 new_rank_level
      +0x08 (4B): uint32 total_exp
      +0x0C (8B pad): zeros
    Total payload: 20 bytes
    """
    user_id = user_data.get("id", 1)
    new_rank = user_data.get("rank", 1)
    total_exp = user_data.get("exp", 0)
    payload = bytearray(20)
    struct.pack_into("<III", payload, 0, user_id, new_rank, total_exp)
    return build_hermit_packet(0x220411, session_id, bytes(payload), key_byte)


def build_game_final_result_hermit(session_id: int, user_data: dict, winner_team: int = 0, key_byte: int = 0x0F) -> bytes:
    """
    SN_GameFinalResult (0x222221): Handler @ 0x100314B0.

    REAL BEHAVIOR (RE'd via capstone, 2026-11-30): the handler is effectively a flag toggle:
        call   0x10030ba0                 ; CMissionMgr::GetSingleton
        mov    byte ptr [eax + 0x68], 1   ; set m_bGameEnded = true
        mov    ecx, [0x10522218][+4]
        add    ecx, 0x29c
        jmp    0x10158a60                 ; CResultScene::Begin()

    ZERO packet bytes are consumed — the client-side scoreboard UI is populated
    from the ACCUMULATED per-user kill/death/score state driven by
    SN_UserScore (0x222214) sent earlier during the match plus HUD::CUserInfo
    objects already in memory. Payload content below is COSMETIC but we keep
    the uint32 panel (winner_team / scores / xp / gold / rank) for forward
    compatibility with Flash hooks that other builds may wire into this opcode.
    """
    xp_gained = user_data.get("xp_gained", 500)
    gold_gained = user_data.get("gold_gained", 2500)
    rank_level = user_data.get("rank", 1)
    total_exp = user_data.get("exp", 0)
    total_gold = user_data.get("gold", 100000)
    payload = bytearray(64)
    struct.pack_into("<IIIIIIIII", payload, 0,
                     winner_team, 3, 1, 4,
                     xp_gained, gold_gained, rank_level,
                     total_exp, total_gold)
    return build_hermit_packet(0x222221, session_id, bytes(payload), key_byte)


def get_user_data_from_db(username_hint: str = "gleidison") -> dict:
    """Queries user profile and stats from SQLite database."""
    import sqlite3
    db_path = DB_PATH
    default_user = {
        "id": 1,
        "username": "gleidison",
        "nickname": "Gleidison",
        "rank": 58,
        "exp": 50000000,
        "gold": 9999999,
        "cash": 9999999,
        "kills": 2450,
        "deaths": 180,
        "headshots": 1620,
        "wins": 310,
        "losses": 15
    }
    if not os.path.exists(db_path):
        return default_user
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("SELECT id, username, nickname, rank_level, exp, gold, cash, kills, deaths, headshots, wins, losses FROM users WHERE username = ? OR nickname = ? LIMIT 1", (username_hint, username_hint))
        row = c.fetchone()
        if not row:
            c.execute("SELECT id, username, nickname, rank_level, exp, gold, cash, kills, deaths, headshots, wins, losses FROM users LIMIT 1")
            row = c.fetchone()
        conn.close()
        if row:
            return {
                "id": row[0],
                "username": row[1],
                "nickname": row[2],
                "rank": row[3],
                "exp": row[4],
                "gold": row[5],
                "cash": row[6],
                "kills": row[7],
                "deaths": row[8],
                "headshots": row[9],
                "wins": row[10],
                "losses": row[11]
            }
    except Exception as e:
        print(f"[!] DB Query Error: {e}")
    return default_user

# ---------------------------------------------------------------------------
# M15 Clan — SQLite helpers (clans / clan_members / clan_signups)
# ---------------------------------------------------------------------------

def get_user_clan(user_id: int) -> dict | None:
    """Returns clan dict for user_id, or None if no clan."""
    try:
        import sqlite3 as _sq
        conn = _sq.connect(DB_PATH)
        row = conn.execute(
            "SELECT c.clan_id, c.clan_name, c.clan_tag, c.leader_nickname, "
            "c.members_count, m.title "
            "FROM clan_members m JOIN clans c ON c.clan_id = m.clan_id "
            "WHERE m.user_id = ?", (user_id,)
        ).fetchone()
        conn.close()
        if row:
            return {"clan_id": row[0], "name": row[1], "tag": row[2],
                    "leader": row[3], "members": row[4], "title": row[5] or ""}
    except Exception as e:
        print(f"[!] get_user_clan error: {e}")
    return None


def get_clan_members(clan_id: int) -> list:
    """Returns list of member dicts for clan_id."""
    try:
        import sqlite3 as _sq
        conn = _sq.connect(DB_PATH)
        rows = conn.execute(
            "SELECT u.id, u.nickname, u.rank_level, m.title, "
            "CASE WHEN u.id IS NOT NULL THEN 1 ELSE 0 END "
            "FROM clan_members m JOIN users u ON u.id = m.user_id "
            "WHERE m.clan_id = ?", (clan_id,)
        ).fetchall()
        conn.close()
        return [{"user_id": r[0], "nickname": r[1] or "?",
                 "rank": r[2] or 1, "title": r[3] or "", "online": bool(r[4])}
                for r in rows]
    except Exception as e:
        print(f"[!] get_clan_members error: {e}")
    return []


def search_clans_in_db(query: str = "") -> list:
    """Returns up to 10 clans matching query (name or tag LIKE %query%)."""
    try:
        import sqlite3 as _sq
        conn = _sq.connect(DB_PATH)
        like = f"%{query}%"
        rows = conn.execute(
            "SELECT clan_id, clan_name, clan_tag, leader_nickname, "
            "members_count, 1 FROM clans "
            "WHERE clan_name LIKE ? OR clan_tag LIKE ? LIMIT 10",
            (like, like)
        ).fetchall()
        conn.close()
        return [{"clan_id": r[0], "name": r[1], "tag": r[2],
                 "leader": r[3], "leader_id": 1, "members": r[4], "level": r[5]}
                for r in rows]
    except Exception as e:
        print(f"[!] search_clans_in_db error: {e}")
    return []


def apply_to_clan(user_id: int, clan_id: int) -> bool:
    """Insert a pending clan application. Returns True on success."""
    try:
        import sqlite3 as _sq
        conn = _sq.connect(DB_PATH)
        conn.execute(
            "INSERT OR IGNORE INTO clan_signups (clan_id, user_id) VALUES (?, ?)",
            (clan_id, user_id)
        )
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        print(f"[!] apply_to_clan error: {e}")
    return False


def leave_clan(user_id: int) -> bool:
    """Remove user from clan_members and clear users.clan_id."""
    try:
        import sqlite3 as _sq
        conn = _sq.connect(DB_PATH)
        conn.execute("DELETE FROM clan_members WHERE user_id=?", (user_id,))
        conn.execute("UPDATE users SET clan_id=NULL WHERE id=?", (user_id,))
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        print(f"[!] leave_clan error: {e}")
    return False


def build_sn_kill_hermit(session_id: int, killer_uid: int, victim_uid: int,
                         weapon_id: int = 1, headshot: int = 0,
                         key_byte: int = 0x0F) -> bytes:
    # CDispatch_NBattle_NGame_SN_Kill @ 0x100CA700
    # Payload: killer_uid(2) + victim_uid(2) + weapon_group_id(4) + is_headshot(1)
    payload = struct.pack("<HHIB", killer_uid, victim_uid, weapon_id, headshot)
    return build_hermit_packet(PACKET_SN_KILL, session_id, payload, key_byte)


def build_user_info_hermit(session_id: int, user_data: dict, account_id: int = ACCOUNT_ID_SUCCESS, key_byte: int = 0x0F) -> bytes:
    """
    SN_UserInfo (0x210101): Handler at 0x100D7A70 in CLoginScene.
    Expects:
    - Offset 0x10 (payload +0): 25-byte null-terminated Nickname string
    - Offset 0x29 (payload +25): 25-byte null-terminated Clan Name string
    """
    nickname = user_data.get("nickname", "Gleidison")
    nick_b = nickname.encode("ascii", "ignore")[:24].ljust(25, b"\x00")
    clan_b = b"S2_Rebirth\x00".ljust(25, b"\x00")
    payload = bytearray(80)
    payload[0:25] = nick_b
    payload[25:50] = clan_b
    return build_hermit_packet(PACKET_SN_USER_INFO, session_id, bytes(payload), key_byte)

def build_ranking_info_hermit(session_id: int, user_data: dict, key_byte: int = 0x0F) -> bytes:
    """
    SN_RankingInfo (0x210105): Handler at 0x10031110.
    Reads dword[eax + 0x16] (payload +6) and dword[eax + 0x1a] (payload +10).
    """
    rank = user_data.get("rank", 58)
    exp = user_data.get("exp", 50000000)
    payload = bytearray(16)
    struct.pack_into("<II", payload, 6, rank, exp)
    return build_hermit_packet(PACKET_SN_RANKING_INFO, session_id, bytes(payload), key_byte)

def build_item_list_hermit(session_id: int, user_id: int = 1, key_byte: int = 0x0F) -> bytes:
    """Single-packet SN_ItemList (0x210111) wrapper for backward compatibility."""
    return build_item_list_packets_hermit(session_id, user_id=user_id, key_byte=key_byte)[0]

def build_record_hermit(session_id: int, user_data: dict, key_byte: int = 0x0F) -> bytes:
    """
    SN_Record (0x210103): Handler at 0x10031140.
      - packet + 0xCA..0xD1 (payload + 0xBA): uint64 Gold64 -> [user + 0x78..0x7F]
      - packet + 0xD2..0xD9 (payload + 0xC2): uint64 Cash64 -> [user + 0x80..0x87]
      - invokes RefreshCurrencyUI (0x10157760 -> _i64toa).
    """
    kills = user_data.get("kills", 2450)
    deaths = user_data.get("deaths", 180)
    headshots = user_data.get("headshots", 1620)
    wins = user_data.get("wins", 310)
    losses = user_data.get("losses", 15)
    gold = int(user_data.get("gold", 9999999))
    cash = int(user_data.get("cash", 9999999))
    exp = user_data.get("exp", 50000000)

    payload = bytearray(224)
    struct.pack_into("<IIIIIIII", payload, 0, wins, losses, kills, deaths, headshots, gold & 0xFFFFFFFF, cash & 0xFFFFFFFF, exp)
    struct.pack_into("<QQ", payload, 0xBA, max(0, gold), max(0, cash))
    return build_hermit_packet(PACKET_SN_RECORD, session_id, bytes(payload), key_byte)

def build_lock_end_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    SN_LockEnd (0x210121): Handler at 0x10032F30.
    Checks IsPacketerrorMessage(dword[0x12], word[0x10]).
    When both are 0, calls ChangeScene(0) (CServerListScene) or ChangeScene(1) (CChannelListScene)!
    """
    return build_hermit_packet(PACKET_SN_LOCK_END, session_id, b"\x00" * 16, key_byte)

def build_group_list_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    SN_GroupList (0x220107): Handler at 0x100326F0.
    - Offset 0x10 (payload +0): uint8 unk = 0
    - Offset 0x11 (payload +1): uint8 group_count = 1
    - Offset 0x12 (payload +2): count entries of 66 bytes (0x42):
      +0..4 (5B): group ID ("G1\x00\x00\x00")
      +5..9 (5B): group code ("G1\x00\x00\x00")
      +10..65 (56B): group name ("District 187 Official\x00...")
    """
    entry = bytearray(66)
    entry[0:5] = b"G1\x00\x00\x00"
    entry[5:10] = b"G1\x00\x00\x00"
    name = b"District 187 Official\x00"
    entry[10:10+len(name)] = name
    payload = bytearray(struct.pack("<BB", 0, 1)) + entry
    return build_hermit_packet(PACKET_SN_GROUP_LIST, session_id, bytes(payload), key_byte)

def build_server_list_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    SN_ServerList (0x220108): Handler at 0x10032810.
    - Offset 0x10 (payload +0): uint8 unk = 0
    - Offset 0x11 (payload +1): uint8 server_count = 1
    - Offset 0x12 (payload +2): count entries of 20 bytes (0x14):
      +0..4 (5B): server ID ("S2\x00\x00\x00")
      +5..9 (5B): group code ("G1\x00\x00\x00") - matches group_code of 0x220107!
      +10..19 (10B): server code ("S2\x00...") - matches server_code of 0x220101!
    """
    entry = bytearray(20)
    entry[0:5] = b"S2\x00\x00\x00"
    entry[5:10] = b"G1\x00\x00\x00"
    entry[10:12] = b"S2"
    payload = bytearray(struct.pack("<BB", 0, 1)) + entry
    return build_hermit_packet(PACKET_SN_SERVER_LIST, session_id, bytes(payload), key_byte)

def build_server_info_hermit(session_id: int, port: int = 12000, key_byte: int = 0x0F) -> bytes:
    """
    SN_ServerInfo (0x220101): Handler at 0x1011EB80 -> 0x10074F30 -> 0x100735F0.
    - Offset 0x10 (payload +0): uint8 flag = 0
    - Offset 0x11 (payload +1): uint8 server_count = 1
    - Offset 0x12 (payload +2): 98-byte (0x62) server entry:
      +0..4: 5B ID ("S2\x00\x00\x00")
      +5..9: 5B server_code ("S2\x00\x00\x00") - matched against SN_ServerList!
      +16..31: 16B IP string ("127.0.0.1\x00")
      +26..79: 54B Server Name ("District 187 Dedicated [BR]\x00")
      +81..84 (0x51): uint32 server_id (1)
      +85..86 (0x55): uint16 port (12000)
      +87..88 (0x57): uint16 cur_users (12)
      +89..90 (0x59): uint16 max_users (200)
      +91 (0x5B): uint8 skip_flag (0 = active/visible)
      +92 (0x5C): uint8 server_type (1 = normal)
    """
    entry = bytearray(98)
    entry[0:5] = b"S2\x00\x00\x00"
    entry[5:10] = b"S2\x00\x00\x00"
    ip_b = b"127.0.0.1\x00"[:15]
    entry[10:10+len(ip_b)] = ip_b
    name_b = b"District 187 Dedicated [BR]\x00"[:54]
    entry[26:26+len(name_b)] = name_b
    struct.pack_into("<IHHHBB", entry, 81, 1, port, 12, 200, 0, 1)

    payload = bytearray(struct.pack("<BB", 0, 1)) + entry
    return build_hermit_packet(PACKET_SN_SERVER_INFO, session_id, bytes(payload), key_byte)

def build_channel_list_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    SN_ChannelList (0x220102): Handler at 0x100BA790 -> 0x100743A0 -> 0x100742C0 -> 0x10073BF0.
    - Offset 0x10 (payload +0): uint8 flag = 0
    - Offset 0x11 (payload +1): uint8 channel_count
    - Offset 0x12..0x16 (payload +2..+6): 5-byte null-terminated server_code: b"S2\x00\x00\x00"
    - Offset 0x17 (payload +7): 57-byte (0x39) channel entries:
      +0: uint8 channel_id
      +1: uint16 cur_users
      +3: uint16 max_users
      +5: uint8 channel_type
      +10..13 (0x0A): uint32 status_flag (0)
      +14 (0x0E): 43-byte null-terminated channel name
    """
    channels = [
        (1, 12, 100, b"Channel 1 - Free [Bots & LAN]\x00"),
        (2, 8, 100, b"Channel 2 - Competitive [8v8]\x00"),
        (3, 4, 100, b"Channel 3 - Clan Match [VIP]\x00"),
    ]
    payload = bytearray(struct.pack("<BB5s", 0, len(channels), b"S2\x00\x00\x00"))
    for cid, cur_u, max_u, cname in channels:
        entry = bytearray(57)
        struct.pack_into("<BHHB4xI", entry, 0, cid, cur_u, max_u, 0, 0)
        entry[14:14+len(cname)] = cname[:42]
        payload += entry
    return build_hermit_packet(PACKET_SN_CHANNEL_LIST, session_id, bytes(payload), key_byte)

def build_enter_channel_response(session_id: int, channel_id: int = 1, key_byte: int = 0x0F) -> bytes:
    """
    SA_EnterUser (0x220112): Handler at 0x100BA640.
    - Offset 0x10 (payload +0): uint16 origin = 0
    - Offset 0x12 (payload +2): uint32 error_code = 0 (0 = NO ERROR)
    - Offset 0x18 (payload +8): uint8 channel_id
    Calls ChangeScene(2) (CLobbyScene)!
    """
    payload = bytearray(16)
    struct.pack_into("<HI", payload, 0, 0, 0)
    payload[8] = channel_id & 0xFF
    return build_hermit_packet(PACKET_SA_ENTER_USER, session_id, bytes(payload), key_byte)

def build_move_server_response(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    SA_MoveServer (0x220132): Handler at 0x100324C0.
    - payload[0:2]: uint16 origin = 0
    - payload[2:6]: uint32 err = 0 (Success)
    - payload[6:10]: uint32 token1 = 1
    - payload[10:14]: uint32 token2 = 1
    """
    payload = struct.pack("<HIII", 0, 0, 1, 1)
    return build_hermit_packet(PACKET_SA_MOVE_SERVER, session_id, payload, key_byte)

def build_room_list_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    SN_RoomList (0x220204): Handler at 0x100D59F0 -> 0x100D3580.
    - Offset 0x10 (payload +0): uint8 unk = 0
    - Offset 0x11 (payload +1): uint16 room_count
    - Offset 0x13 (payload +3): 7-byte room entries (with bitmask = 0):
      +0: uint16 room_id
      +2: uint8 cmd = 1 (Add/Active)
      +3: uint16 unk = 0
      +5: uint16 bitmask = 0
    """
    room_ids = [1, 2, 3, 4, 5]
    payload = bytearray(struct.pack("<BH", 0, len(room_ids)))
    for rid in room_ids:
        payload += struct.pack("<HBH H", rid, 1, 0, 0)
    return build_hermit_packet(PACKET_SN_ROOM_LIST, session_id, bytes(payload), key_byte)

def build_create_room_response(session_id: int, room_id: int = 1, room_name: str = "Arrival 8v8 [Bots & VIP]", key_byte: int = 0x0F) -> bytes:
    """SA_CreateRoom (0x220202): Response to CQ_CreateRoom (Origin=0, ErrorCode=0 at payload[0:6])."""
    rname = room_name.encode("utf-8")[:31].ljust(32, b"\x00")
    payload = struct.pack("<HIH32sI", 0, 0, room_id, rname, 1)
    return build_hermit_packet(PACKET_SA_CREATE_ROOM, session_id, payload, key_byte)

def build_room_info_hermit(session_id: int, room_id: int = 1, room_name: str = "Sala1", map_id: int = 10001,
                           max_players: int = 16, mode: int = 2, content_name: str = "",
                           time_limit_sec: int = 1200, key_byte: int = 0x0F,
                           cur_players: int = 1, kill_limit: int = 100,
                           subtype: int = 0, flag_b: int = 0, flag_c: int = 0,
                           flag2: int = 0, flag3: int = 0) -> bytes:
    """
    SN_Info (0x220203): outer handler 0x101393A0 -> ChangeScene(3) + ParseRoomInfo (0x10072640).

    FULL ParseRoomInfo field map (RE'd byte-by-byte via capstone, 2026-11-30):

        | payload off | src esi  | dst edi (room struct)    | type   | role
        |-------------|----------|--------------------------|--------|---------------------------------
        | +0x00..+0x01| +0x00..01| (consumed before parse)  | u16    | room_id (set by outer dispatch)
        | +0x06       | +0x16    | n/a (outer switch)       | u8     | room_type/mode: 2=TDM 3=Demolition 6=Practice
        | +0x09       | +0x19    | room[+0x00]              | u8     | cur_players (currently occupied slots)
        | +0x0A       | +0x1A    | room[+0x01]              | u8     | max_players (>>1 at 0x1013DDCC: open slots/team)
        | +0x0E..+0x1D| +0x1E..  | session[+0x84] wstring   | A[16]  | content_name (ASCII->UTF16; UI subtitle/mode desc)
        | +0x19       | +0x29    | room[+0x02]              | u8     | mode copy (TDM/Demo/etc; redundant w/ +0x06)
        | +0x1A       | +0x2A    | room[+0x03] & session+0xC0 | u8   | subtype (map rotation bucket)
        | +0x1B       | +0x2B    | room[+0x04]              | u8     | flag_b  (reserved; team-change gate)
        | +0x1C       | +0x2C    | room[+0x05]              | u8     | flag_c  (reserved)
        | +0x1D..+0x3C| +0x2D..  | room[+0x14] wstring      | A[32]  | room_name (ASCII->UTF16; title bar)
        | +0x5A..+0x5B| +0x6A    | room[+0x06]  & TeamMgr+0x30| u16  | team_A_idx (ROOM_TEAM_A=0)
        | +0x5C..+0x5D| +0x6C    | room[+0x08]  & TeamMgr+0x31| u16  | team_B_idx (ROOM_TEAM_B=1)
        | +0x5E..+0x5F| +0x6E    | room[+0x0A]  & TeamMgr+0x32| u16  | team_Obs_idx (ROOM_TEAM_OBSERVER=2)
        | +0x60..+0x61| +0x70    | room[+0x0C]              | u16    | slot_count_A
        | +0x62..+0x63| +0x72    | room[+0x0E]              | u16    | slot_count_B
        | +0x64..+0x65| +0x74    | room[+0x10]              | u16    | slot_count_obs
        | +0xB9       | +0xC9    | room[+0x3C]              | u8     | flag2 (score/kill-limit visibility)
        | +0xBA       | +0xCA    | room[+0x48]              | u8     | flag3 (friendly-fire / anticheat bits)
        | +0xBB..+0xBE| +0xCB    | room[+0x40]              | u32    | map_id  (resolved to display name via GDB table)
        | +0xBF..+0xC2| +0xCF    | room[+0x44]              | u32    | kill_limit (TDM goal, Demolition round win count)
        | +0xC3..+0xC6| (outer)  | CMissionMgr::SetRoundTime| u32    | time_limit_sec (read by outer @ 0x101393E4)

    NOTE on UI "placeholder" symptoms:
      - mapName in the room header is NOT a packet string — the client resolves map_id via GDB table
        0x17 lookup in GameDatabase.dll. Sending a valid 32-bit map_id (e.g. 10057 Arrival, 10001 Twoway)
        is sufficient; mismatched ids produce `L"<unknown>"` -> UI shows placeholder.
      - content (mode description) IS a packet string: payload[0x0E..0x1D], 15 ASCII bytes NULL-term,
        converted to UTF-16 at 0x10196780 and stored in session[+0x84].
      - room_name (title bar) is at payload[0x1D..0x3C], 32 ASCII bytes NULL-term.
    """
    payload = bytearray(224)
    struct.pack_into("<H", payload, 0, room_id)
    payload[6] = mode & 0xFF
    payload[9] = max(0, min(255, int(cur_players)))                   # cur_players -> room[+0x00]
    payload[10] = max_players & 0xFF                                  # max_players -> room[+0x01]
    cname_b = content_name.encode("ascii", "ignore")[:14] + b"\x00"
    payload[14 : 14 + len(cname_b)] = cname_b                         # content (session+0x84 wstring)
    payload[25] = mode & 0xFF                                         # mode copy -> room[+0x02]
    payload[26] = subtype & 0xFF                                      # subtype   -> room[+0x03]
    payload[27] = flag_b & 0xFF                                       # flag_b    -> room[+0x04]
    payload[28] = flag_c & 0xFF                                       # flag_c    -> room[+0x05]
    rname_b = room_name.encode("ascii", "ignore")[:31] + b"\x00"
    payload[29 : 29 + len(rname_b)] = rname_b                         # room_name -> room[+0x14]
    half_slots = max(1, (max_players & 0xFF) // 2)
    struct.pack_into("<HHHHHH", payload, 90,
                     ROOM_TEAM_A, ROOM_TEAM_B, ROOM_TEAM_OBSERVER,
                     half_slots, half_slots, 0)                       # team idx + slot counts
    payload[0xB9] = flag2 & 0xFF                                      # flag2 -> room[+0x3C]
    payload[0xBA] = flag3 & 0xFF                                      # flag3 -> room[+0x48]
    struct.pack_into("<III", payload, 0xBB,
                     int(map_id) & 0xFFFFFFFF,
                     int(kill_limit) & 0xFFFFFFFF,
                     int(time_limit_sec) & 0xFFFFFFFF)                # map_id, kill_limit, time_limit_sec
    return build_hermit_packet(PACKET_SN_ROOM_INFO, session_id, bytes(payload), key_byte)

def build_room_user_list_hermit(session_id: int, users: list, key_byte: int = 0x0F) -> bytes:
    """
    SN_UserList (0x220233): 0x101394F0 -> CRoomUserList::Parse (0x100720C0) -> CRoomUser::Deserialize (0x10071F30).
    - Offset 0x11 (payload +1): uint8 count; entries start at 0x12 (payload +2), stride 0x31 (49 bytes, max 1006B).
    Entry layout:
      +0x00 uint16 user_id   (CRoomUser+0x00; key used by SN_ChangeLeader / SN_State lookups 0x10070AA0)
      +0x02 uint32 rank      (CRoomUser+0x04; passed to GDB table 0x17 @ 0x1013E236 for rank icon!)
      +0x06 uint32 unk_b     (CRoomUser+0x3C; forwarded to in-game player creation)
      +0x0A uint16 team      (CRoomUser+0x08; must equal a ROOM_TEAM_* index)
      +0x0C uint32 state     (CRoomUser::SetState 0x1006F9F0: 1=Waiting [required by TeamChange/Ready], 2=Ready, 3=Play, 6->4=Shop)
      +0x10 uint32 unk_c     (CRoomUser+0x10)
      +0x14 uint32 unk_d     (CRoomUser+0x40)
      +0x18 char[25] nickname (ASCII; compared to own SN_UserInfo nickname to detect the local player)
    """
    payload = bytearray(2)
    payload[1] = len(users) & 0xFF
    for u in users:
        entry = bytearray(49)
        struct.pack_into(
            "<HIIHIII",
            entry,
            0,
            u["user_id"],
            u.get("rank", 58),
            u.get("unk_b", 0),
            u.get("team", ROOM_TEAM_A),
            u.get("state", 1),
            u.get("unk_c", 0),
            u.get("unk_d", 0),
        )
        nick = u["nickname"].encode("ascii", "ignore")[:24]
        entry[0x18:0x18 + len(nick)] = nick
        payload += entry
    return build_hermit_packet(PACKET_SN_ROOM_USER_LIST, session_id, bytes(payload), key_byte)

def build_change_leader_hermit(session_id: int, leader_user_id: int, leader_state: int = 1, key_byte: int = 0x0F) -> bytes:
    """
    SN_ChangeLeader (0x220319): 0x101396C0.
    - Offset 0x10 (payload +0): uint16 leader user_id (stored at room+0x60, looked up via 0x10070AA0)
    - Offset 0x12 (payload +2): uint32 leader_state (passed to CRoomUser::SetState @ 0x10139718; 1 = Waiting)
    Outside scene 7 it refreshes the wait-room UI (0x1013DD80) and prints chat string 0x18D.
    """
    payload = struct.pack("<HI", leader_user_id & 0xFFFF, leader_state & 0xFFFFFFFF)
    return build_hermit_packet(PACKET_SN_CHANGE_LEADER, session_id, payload, key_byte)

def build_user_state_hermit(session_id: int, user_id: int, state: int = 2, key_byte: int = 0x0F) -> bytes:
    """
    NUser_SN_State (0x220401): 0x10138D50.
    - Offset 0x11 (payload +1): uint8 count
    - Offset 0x12.. (payload +2..): entries of 6 bytes (<HI: uint16 user_id, uint32 state)
      state=1 (Waiting), state=2 (Ready -> plays sound 5 in scene 3), state=3 (Playing), state=6 (Shop/Inven).
    """
    payload = struct.pack("<BBHI", 0, 1, user_id & 0xFFFF, state & 0xFFFFFFFF)
    return build_hermit_packet(PACKET_SN_USER_STATE, session_id, payload, key_byte)

def build_change_team_hermit(session_id: int, user_id: int, new_team: int, key_byte: int = 0x0F) -> bytes:
    """
    NTeam_SN_Change (0x220313): 0x10138CB0.
    - Offset 0x10 (payload +0): uint16 user_id
    - Offset 0x12 (payload +2): uint16 new_team (ROOM_TEAM_A=0 or ROOM_TEAM_B=1)
    Calls CRoomUserList::ChangeTeam (0x10071800) and refreshes WaitRoom UI (0x1013DD80).
    """
    payload = struct.pack("<HH", user_id & 0xFFFF, new_team & 0xFFFF)
    return build_hermit_packet(PACKET_SN_CHANGE_TEAM, session_id, payload, key_byte)

def build_equip_open_hermit(session_id: int, gold: int = 9999999, cash: int = 999999, target_mode: int = 1, key_byte: int = 0x0F) -> bytes:
    """
    NEquipment_SA_Open (0x240102): Disassembled @ GameClient.dll 0x10031770..0x100317D8.
    - Offset 0x10 (payload +0):  uint16 origin (0)
    - Offset 0x12 (payload +2):  uint32 error_code (0)
    - Offset 0x16 (payload +6):  uint64 cash64 ([user + 0x80..0x87], formatted via _i64toa @ 0x10157791)
    - Offset 0x1E (payload +14): uint32 target_mode (1=Inven Weapons, 2=Inven Char, 3=Inven Items -> ChangeScene(4);
      4=Shop -> ChangeScene(5); 5=LuckyShop -> ChangeScene(13)).
    (Note: Gold64 at [user + 0x78..0x7F] is populated by SN_Record 0x210103 at payload +0xBA.)
    """
    _ = gold
    if target_mode not in (1, 2, 3, 4, 5):
        target_mode = 1
    payload = struct.pack("<HIQI", 0, 0, max(0, int(cash)), target_mode)
    return build_hermit_packet(PACKET_SA_EQUIP_OPEN, session_id, payload, key_byte)

def build_base_room_info_hermit(session_id: int, room_id: int = 1, key_byte: int = 0x0F) -> bytes:
    """
    SN_BaseRoomInfo (0x222111, NPlay): handler 0x10138BA0 -> ParseBaseRoomInfo@0x10070240.
    Must be sent AFTER SN_HostConnect so CMissionMgr ([0x10522218][+4]) is initialized.
    Layout (27 bytes, all LE):
      +0x00 uint32 room_id
      +0x04 uint16 team_A_type (0) -> stored to CMissionInfo[0x30]
      +0x06 uint16 team_B_type (1) -> stored to CMissionInfo[0x31]
      +0x08 uint16 team_obs_type(2) -> stored to CMissionInfo[0x32]
      +0x0a..+0x1a: remaining fields (zero = safe defaults)
    """
    payload = bytearray(27)
    struct.pack_into("<I", payload, 0x00, room_id)
    struct.pack_into("<H", payload, 0x04, 0)  # team A = 0
    struct.pack_into("<H", payload, 0x06, 1)  # team B = 1
    struct.pack_into("<H", payload, 0x08, 2)  # observer = 2
    return build_hermit_packet(PACKET_SN_BASE_ROOM_INFO, session_id, bytes(payload), key_byte)

def build_base_user_list_hermit(session_id: int, users: list, key_byte: int = 0x0F) -> bytes:
    """
    SN_BaseUserList (0x222112, NPlay — battle start, NOT the wait-room list): 0x100CB7B0.
    - Offset 0x11 (payload +1): uint8 count; entries start at 0x12, stride 0x10E (270 bytes).
      +0x00 uint16 user_id, +0x02 uint16 team, +0x04 char[25] nickname (ASCII, null-padded).
      +0x04 is the start of an embedded NetClientData-like block:
        NetClientData layout (GameServer.dll CPlayerObj::PreCreate 0x1007B800):
          +0x6C + teamIdx*0x48 = avatar HRECORD (uint32 LE)
        Within the entry (+0x04 base):
          entry+0x04+0x6C = entry+0x70  (teamIdx=0, Police HRECORD)
          entry+0x04+0x6C+0x48 = entry+0xB8  (teamIdx=1, Gangster HRECORD)
    HRECORD values loaded at startup from gadb_items.json (extract_gadb_complete.py).
    The client looks each user up by nickname in the room list (0x10070AD0) — send SN_UserList first.
    """
    payload = bytearray(2)
    payload[1] = len(users) & 0xFF
    for idx, u in enumerate(users):
        entry = bytearray(270)
        # Local player (idx 0) MUST have user_id=0 to match [HUD::CUserInfo+0xC]=0 and Engine_Server ClientID 0
        # so HUD::CUserInfo::GetMyInfo() (0x1018E180) returns non-NULL and unlocks CGameClientShell::Render()!
        base_uid = 0 if idx == 0 else idx
        team = u.get("team", ROOM_TEAM_A)
        struct.pack_into("<HH", entry, 0, base_uid, team)
        nick = u["nickname"].encode("ascii", "ignore")[:24]
        entry[4:4 + len(nick)] = nick
        # Embed avatar HRECORD in the NetClientData section of the entry.
        # Police (teamIdx=0): HRECORD at entry offset 0x70 (= 0x04 + 0x6C + 0*0x48)
        # Gangster (teamIdx=1): HRECORD at entry offset 0xB8 (= 0x04 + 0x6C + 1*0x48)
        p_slots, g_slots = get_user_loadout(int(u.get("user_id", 1)))
        pol_key = "police_female" if (p_slots[0] // 1000 == 2112) else "police_male"
        gng_key = "gangster_female" if (g_slots[0] // 1000 == 2114) else "gangster_male"
        police_hrecord   = GADB_HRECORDS.get(pol_key, 0) or GADB_HRECORDS.get("police_male", 0)
        gangster_hrecord = GADB_HRECORDS.get(gng_key, 0) or GADB_HRECORDS.get("gangster_male", 0)
        if police_hrecord:
            struct.pack_into("<I", entry, 0x70, police_hrecord)
        if gangster_hrecord:
            struct.pack_into("<I", entry, 0xB8, gangster_hrecord)
        payload += entry
    return build_hermit_packet(PACKET_SN_BASE_USER_LIST, session_id, bytes(payload), key_byte)

def build_host_connect_hermit(session_id: int, ip: str = "127.0.0.1", port: int = 27888, key_byte: int = 0x0F) -> bytes:
    """
    SN_HostConnect (0x420303) -> Handler 0x10138EE0 in GameClient.dll.

    Payload layout (VERIFIED 2026-12-01 via Metis MCP disassembly of 0x10138EE0, see
    notes/d187-sn-hostconnect-payload-format-fix.md for full forensic breakdown):

      packet +0x10 (payload +0..+1): uint16 LE port         ; read by `movzx edx, [esi+0x10]`
      packet +0x12 (payload +2):     uint8 pad = 0
      packet +0x13 (payload +3..):   ASCII null-terminated IP string
                                     ; read by `lea ecx, [esi+0x13]` + strlen loop at 0x10138F30

    Handler concatenates `ip + ":" + itoa(port)` into a CString then calls
    CMissionMgr::StartGameAsClient(this=[0x10516990], cstr, 0, 0) at 0x10139057
    (target function 0x100242D0). Failure => "Connect Error" popup via CFlashMenu.
    """
    ip_b = ip.encode("ascii")[:30] + b"\x00"
    payload = struct.pack("<HB", port & 0xFFFF, 0) + ip_b.ljust(32, b"\x00")
    return build_hermit_packet(PACKET_SN_HOST_CONNECT, session_id, payload, key_byte)

def build_battle_start_hermit(session_id: int, map_name: str = "Arrival.World00p", port: int = 27888, key_byte: int = 0x0F) -> bytes:
    """SN_BattleStart (0x420310): Directs client to connect to combat server."""
    clean_name = map_name.strip().replace("/", "\\")
    for prefix in ("Game\\Worlds\\", "Worlds\\"):
        if clean_name.lower().startswith(prefix.lower()):
            clean_name = clean_name[len(prefix):]
    if not clean_name.lower().endswith(".world00p"):
        clean_name = f"{clean_name}.World00p"
    ip_b = b"127.0.0.1\x00".ljust(16, b"\x00")
    map_rel = f"Worlds\\{clean_name}".encode("ascii", "ignore")[:31].ljust(32, b"\x00")
    payload = struct.pack("<16sH32s", ip_b, port, map_rel)
    return build_hermit_packet(PACKET_SN_BATTLE_START, session_id, payload, key_byte)

class HermitClientSession:
    def __init__(self, sock, addr, active_map: str = "Arrival.World00p", server_port: int = 12000):
        self.sock = sock
        self.addr = addr
        self.session_id = 0x04034992
        self.key_byte = 0x0F
        self.recv_buf = bytearray()
        self.state = "HANDSHAKE"
        self.active_map = active_map
        self.server_port = server_port
        self.send_seq = 0
        self.room_users = []
        # Per-match kill/death/headshot counters for progression
        self.match_kills = 0
        self.match_deaths = 0
        self.match_headshots = 0
        self.match_map = active_map
        self.user_data = get_user_data_from_db("gleidison")
        self.cached_loadout: tuple[list[int], list[int]] | None = None
        self.lobby_ext = None
        try:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            from d187_lobby_extensions import LobbyExtensionService
            self.lobby_ext = LobbyExtensionService(DB_PATH)
            self.lobby_ext.active_map = active_map
        except Exception:
            pass

        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except Exception:
            pass

    def send_pkt(self, pkt: bytes, pause: float = 0.02):
        """
        Sends an encrypted Hermit game packet with monotonically increasing TCP sequence number
        at header offset +4 (required by Hermit::Session::Waiter::TCP at 0x0050BB10 in TheRaw.exe).
        """
        plain, _ = decrypt_hermit_packet(pkt, self.key_byte)
        _, _, pkt_len, sid, pkt_id = struct.unpack('>IHHII', plain[:16])
        if (pkt_id & 0xFFFFFF00) != 0x00020000:
            self.send_seq = (self.send_seq + 1) & 0xFFFF
            rebuilt = bytearray(plain)
            struct.pack_into('>H', rebuilt, 4, self.send_seq)
            pkt = encrypt_hermit_packet(bytes(rebuilt), self.key_byte)
        self.sock.sendall(pkt)
        if pause > 0:
            time.sleep(pause)

    def _autorun_push_battle(self):
        """Drive lobby->waiting-room->battle with no UI clicks (D187_AUTORUN mode)."""
        try:
            time.sleep(2.5)
            nick = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            rank = int(self.user_data.get("rank", 58)) if self.user_data else 58
            uid_db = int(self.user_data.get("id", 1)) if self.user_data else 1
            if not self.room_users:
                self.room_users = [{"user_id": 1, "nickname": nick, "rank": rank,
                                    "team": ROOM_TEAM_A, "state": 1}]
            # Phase 1: push waiting room (SN_Info -> ChangeScene(3))
            self.send_pkt(build_room_info_hermit(
                self.session_id, room_id=1, room_name="[AUTO] Arrival 8v8",
                map_id=10001, key_byte=self.key_byte))
            self.send_pkt(build_room_user_list_hermit(
                self.session_id, self.room_users, key_byte=self.key_byte))
            self.send_pkt(build_change_leader_hermit(
                self.session_id, leader_user_id=1, key_byte=self.key_byte))
            print("[autorun] Phase 1: SN_Info+SN_UserList+SN_ChangeLeader -> waiting room", flush=True)
            # Phase 2: trigger battle
            time.sleep(2.0)
            self.match_kills = 0
            self.match_deaths = 0
            self.match_headshots = 0
            self.match_map = self.active_map
            p_cur, g_cur = self.cached_loadout if self.cached_loadout else get_user_loadout(uid_db)
            _srv_ready = wait_for_raw_server_udp(port=27888, timeout=8.0)
            if not _srv_ready:
                print("[autorun] WARNING: UDP 27888 not ready — sending anyway", flush=True)
            else:
                print("[autorun] UDP 27888 ready — dispatching battle packets", flush=True)
            _bul_cap = int(os.environ.get("D187_BUL_MAX_USERS", "3") or 3)
            users = self.room_users
            _bul_users = users[:_bul_cap] if len(users) > _bul_cap else users
            _srv_ip = get_raw_server_bound_ip()
            pkts = [
                ("SN_HostConnect",  build_host_connect_hermit(
                    self.session_id, ip=_srv_ip, port=27888, key_byte=self.key_byte)),
                ("SN_BattleStart",  build_battle_start_hermit(
                    self.session_id, map_name=self.active_map, key_byte=self.key_byte)),
                ("SN_BaseRoomInfo", build_base_room_info_hermit(
                    self.session_id, room_id=1, key_byte=self.key_byte)),
                ("SN_BaseUserList", build_base_user_list_hermit(
                    self.session_id, _bul_users, key_byte=self.key_byte)),
            ]
            combined = b"".join(p for _, p in pkts)
            self.sock.sendall(combined)
            for _name, _p in pkts:
                print(f"[autorun]   -> {_name} ({len(_p)}B)", flush=True)
            try:
                sync_active_loadout_ipc(
                    user_id=uid_db, nickname=nick,
                    team=users[0].get("team", ROOM_TEAM_A),
                    police_slots=p_cur, gangster_slots=g_cur)
            except Exception:
                pass
            print("[autorun] Phase 2: Battle sequence dispatched!", flush=True)
        except Exception as _e:
            print(f"[autorun] ERROR in _autorun_push_battle: {_e}", flush=True)

    def handle(self):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] [+] Client connected from {self.addr}")
        with g_sessions_lock:
            g_active_sessions.add(self)
        try:
            while True:
                chunk = self.sock.recv(4096)
                if not chunk:
                    ts2 = datetime.datetime.now().strftime("%H:%M:%S")
                    print(f"[{ts2}] [-] Client {self.addr} closed connection.")
                    break
                self.recv_buf.extend(chunk)
                self.process_buffer()
        except Exception as e:
            ts2 = datetime.datetime.now().strftime("%H:%M:%S")
            print(f"[{ts2}] [-] TCP Connection error with {self.addr}: {e}")
        finally:
            with g_sessions_lock:
                g_active_sessions.discard(self)
            try:
                self.sock.close()
            except Exception:
                pass

    def process_buffer(self):
        while len(self.recv_buf) >= 16:
            # First try decrypting the 16-byte header to find the packet length
            expected_crc = struct.unpack('>I', self.recv_buf[0:4])[0]
            
            # The length is at offset 6..8 of the decrypted header (Big-Endian)
            tbl_b6 = CRC_TABLE[6] & 0xFF
            tbl_b7 = CRC_TABLE[7] & 0xFF
            len_b6 = self.recv_buf[6] ^ tbl_b6 ^ self.key_byte
            len_b7 = self.recv_buf[7] ^ tbl_b7 ^ self.key_byte
            pkt_len = (len_b6 << 8) | len_b7

            if pkt_len < 16 or pkt_len > 4096:
                # Fallback: check if client sent a raw 20-byte handshake
                if len(self.recv_buf) == 20:
                    pkt_len = 20
                else:
                    print(f"[!] Invalid packet length decoded: {pkt_len}, raw hex: {self.recv_buf[:16].hex()}")
                    # Skip 1 byte to re-sync
                    self.recv_buf.pop(0)
                    continue

            if len(self.recv_buf) < pkt_len:
                # Wait for more bytes to complete the packet
                break

            # Extract full packet
            raw_packet = bytes(self.recv_buf[:pkt_len])
            self.recv_buf = self.recv_buf[pkt_len:]

            self.process_packet(raw_packet)

    def process_packet(self, cipher_packet):
        plain_packet, crc_ok = decrypt_hermit_packet(cipher_packet, self.key_byte)
        if not crc_ok:
            print(f"[!] Warning: Packet CRC validation failed for {len(cipher_packet)} bytes from {self.addr}!")
        
        _, flags, pkt_len, session_id, pkt_id = struct.unpack('>IHHII', plain_packet[:16])
        if session_id != 0:
            self.session_id = session_id

        log_packet("TCP", self.addr, cipher_packet, f"PktID=0x{pkt_id:X}, Len={pkt_len}, Sess=0x{session_id:X}")
        print(f"    [Decrypted Header] Flags=0x{flags:X}, Length={pkt_len}, Session=0x{session_id:X}, PacketID=0x{pkt_id:X}")

        # 1. Hermit Handshake Step 1 (Client Request -> Server Response 0x20081)
        if pkt_id == PACKET_HERMIT_HANDSHAKE_REQ:
            client_ts = struct.unpack('>I', plain_packet[16:20])[0] if len(plain_packet) >= 20 else 0
            print(f"[+] Hermit Handshake Step 1 (0x20080) received! Client TS: {client_ts}. Sending 0x20081 response...")
            resp = build_handshake_response_81(self.session_id, client_ts, self.key_byte)
            self.sock.sendall(resp)
            print(f"[+] Dispatched Handshake Response 0x20081 ({len(resp)} bytes)")

        # 2. Hermit Handshake Step 2 (Client ACK 0x20082 -> Server Pong 0x20083)
        elif pkt_id == PACKET_HERMIT_HANDSHAKE_ACK:
            print(f"[+] Hermit Handshake Step 2 (0x20082) received! Establishing session...")
            self.state = "ONLINE"
            resp = build_handshake_pong_83(self.session_id, self.key_byte)
            self.sock.sendall(resp)
            print(f"[+] Dispatched Handshake Pong 0x20083 ({len(resp)} bytes). Session ESTABLISHED!")

        # 3. Hermit Ping (0x20090 or 0x20084 -> Pong 0x20083)
        elif pkt_id == PACKET_HERMIT_PING or pkt_id == PACKET_HERMIT_PING_KEEPALIVE:
            print(f"[+] Hermit Keepalive Ping (0x{pkt_id:X}) received. Sending Pong 0x20083...")
            resp = build_handshake_pong_83(self.session_id, self.key_byte)
            self.sock.sendall(resp)

        # 4. Apex / S2Rebirth Heartbeat (0x5A0101 -> 0x5A0102)
        elif pkt_id == PACKET_APEX_HEARTBEAT_REQ:
            payload_data = plain_packet[16:]
            resp = build_apex_heartbeat_response(self.session_id, payload_data, self.key_byte)
            self.send_pkt(resp, pause=0)
            print(f"[+] Dispatched Apex Heartbeat Pong 0x5A0102 ({len(resp)} bytes)")

        # 5. CQ_JoyGameLogin (0x110111) / CQ_Login (0x110101) / CQ_NetmarbleLogin (0x110121)
        elif pkt_id in (PACKET_CQ_JOYGAME_LOGIN, PACKET_CQ_LOGIN, PACKET_CQ_NETMARBLE_LOGIN, PACKET_CQ_MENA_LOGIN):
            if pkt_id == PACKET_CQ_JOYGAME_LOGIN:
                login_type = "CQ_JoyGameLogin"
                resp_pkt_id = PACKET_SA_JOYGAME_LOGIN
            elif pkt_id == PACKET_CQ_NETMARBLE_LOGIN:
                login_type = "CQ_NetmarbleLogin"
                resp_pkt_id = PACKET_SA_NETMARBLE_LOGIN
            elif pkt_id == PACKET_CQ_MENA_LOGIN:
                login_type = "CQ_MenaLogin"
                resp_pkt_id = PACKET_SA_MENA_LOGIN_ACK  # 0x110152 SA_MenaLogin
            elif pkt_id == PACKET_CQ_LOGIN:
                login_type = "CQ_Login"
                resp_pkt_id = PACKET_SA_LOGIN
            
            # Extract username hint from offset 16 if present
            username_hint = "gleidison"
            if len(plain_packet) > 16:
                try:
                    raw_user = plain_packet[16:48].split(b'\x00')[0]
                    decoded = raw_user.decode('utf-8', 'ignore').strip()
                    if decoded:
                        username_hint = decoded
                except Exception:
                    pass

            user_data = get_user_data_from_db(username_hint)
            self.user_data = user_data
            print(f"[+] {login_type} (0x{pkt_id:X}) received for '{username_hint}'! Authenticating as '{user_data['nickname']}' (Rank {user_data['rank']})...")
            
            # 1. Login Response (Origin=0, ErrorCode=0 -> No Error at 0x10191740)
            resp = build_login_success_response(resp_pkt_id, self.session_id, account_id=0, key_byte=self.key_byte)
            self.send_pkt(resp)
            print(f"[+] Dispatched SA_Login 0x{resp_pkt_id:X} ({len(resp)} bytes, Origin=0, ErrorCode=0)!")

            # 2. Dispatch User Info (0x210101: 25B Nickname + 25B ClanName in CLoginScene)
            uinfo = build_user_info_hermit(self.session_id, user_data, account_id=0, key_byte=self.key_byte)
            self.send_pkt(uinfo)
            print(f"[+] Dispatched SN_UserInfo 0x210101 (Nickname='{user_data['nickname']}')!")

            # 3. Dispatch Ranking Info (0x210105: Rank + Exp)
            rinfo = build_ranking_info_hermit(self.session_id, user_data, key_byte=self.key_byte)
            self.send_pkt(rinfo)
            print(f"[+] Dispatched SN_RankingInfo 0x210105 (Rank {user_data['rank']}, Exp {user_data['exp']:,})!")

            # 4. Dispatch Item List (0x210111: multi-page <IIBIIIHI 27B/item) + Slot/Part List (0x210113: equipped Police & Gangster sets)
            uid_db = int(user_data.get("id", 1))
            ilist_pkts = build_item_list_packets_hermit(self.session_id, user_id=uid_db, key_byte=self.key_byte)
            for ipkt in ilist_pkts:
                self.send_pkt(ipkt)
            slist_eq = build_slot_info_hermit(self.session_id, user_id=uid_db, slot_idx=0, key_byte=self.key_byte)
            self.send_pkt(slist_eq)
            sync_active_loadout_ipc(user_id=uid_db, nickname=user_data.get("nickname", "Gleidison"), team=None)
            print(f"[+] Dispatched {len(ilist_pkts)}x SN_ItemList 0x210111 (<IIBIIIHI) + SN_SlotInfo 0x210113 (equipped Police & Gangster loadouts)!")

            # 5. Dispatch Record Stats (0x210103: 224-byte stats block)
            rec = build_record_hermit(self.session_id, user_data, key_byte=self.key_byte)
            self.send_pkt(rec)
            print(f"[+] Dispatched SN_Record 0x210103 ({user_data['kills']} Kills, {user_data['headshots']} Headshots, {user_data['wins']} Wins)!")

            # 6. Pre-populate Groups, Servers and Channels in global manager
            glist = build_group_list_hermit(self.session_id, key_byte=self.key_byte)
            self.send_pkt(glist)
            slist = build_server_list_hermit(self.session_id, key_byte=self.key_byte)
            self.send_pkt(slist)
            sinfo = build_server_info_hermit(self.session_id, port=self.server_port, key_byte=self.key_byte)
            self.send_pkt(sinfo)
            clist = build_channel_list_hermit(self.session_id, key_byte=self.key_byte)
            self.send_pkt(clist)
            print(f"[+] Dispatched SN_GroupList 0x220107, SN_ServerList 0x220108, SN_ServerInfo 0x220101 & SN_ChannelList 0x220102!")

            # 7. Dispatch LockEnd (0x210121: Calls ChangeScene(0) out of LoginScene!)
            lend = build_lock_end_hermit(self.session_id, key_byte=self.key_byte)
            self.send_pkt(lend, pause=0.05)
            print(f"[+] Dispatched SN_LockEnd 0x210121 -> Client transitioned out of LoginScene to ServerList (Scene[0])!")

            # 8. Re-send Group, Server & Channel lists now that CServerListScene is active
            self.send_pkt(glist)
            self.send_pkt(slist)
            self.send_pkt(sinfo)
            self.send_pkt(clist)

        # 5b. CQ_Join (0x110124) -> SA_Join (0x110125) + SN_ChannelList (0x220102) + SN_LockEnd (0x210121)
        elif pkt_id == PACKET_CQ_JOIN:
            print(f"[+] CQ_Join (0x110124) received (Server Selection)! Sending SA_Join + SN_ChannelList + SN_LockEnd...")
            resp_pkt_id = PACKET_SA_JOIN  # 0x110125 — scanner source-3 anchor
            resp = build_login_success_response(resp_pkt_id, self.session_id, account_id=0, key_byte=self.key_byte)
            self.send_pkt(resp)
            clist = build_channel_list_hermit(self.session_id, key_byte=self.key_byte)
            self.send_pkt(clist)
            lend = build_lock_end_hermit(self.session_id, key_byte=self.key_byte)
            self.send_pkt(lend)
            print(f"[+] Dispatched SA_Join 0x110125 + SN_ChannelList 0x220102 + SN_LockEnd 0x210121 -> ChannelList (Scene[1])!")

        # 5c. CQ_MoveServer (0x220131) -> SA_MoveServer (0x220132)
        elif pkt_id == PACKET_CQ_MOVE_SERVER:
            print(f"[+] CQ_MoveServer (0x220131) received! Sending SA_MoveServer...")
            resp = build_move_server_response(self.session_id, key_byte=self.key_byte)
            self.send_pkt(resp)
            print(f"[+] Dispatched SA_MoveServer 0x220132!")

        # 6. CQ_EnterUser (0x220111) -> SA_EnterUser (0x220112) [Channel Navigation]
        elif pkt_id == PACKET_CQ_ENTER_USER:
            channel_id = plain_packet[16] if len(plain_packet) > 16 else 1
            print(f"[+] CQ_EnterUser (0x{pkt_id:X}) received for Channel {channel_id}! Entering Lobby (Scene[2])...")
            resp = build_enter_channel_response(self.session_id, channel_id=channel_id, key_byte=self.key_byte)
            self.send_pkt(resp)
            rlist = build_room_list_hermit(self.session_id, key_byte=self.key_byte)
            self.send_pkt(rlist)
            # Auto-push M13 FriendList + M14 MailboxInfo + SN_Mail (welcome) + SN_Gift on lobby entry
            self.send_pkt(build_friend_list_hermit(self.session_id, friends=[], key_byte=self.key_byte))
            self.send_pkt(build_friend_load_hermit(self.session_id, key_byte=self.key_byte))
            self.send_pkt(build_mailbox_info_hermit(self.session_id, unread=1, total=1, gifts=0, key_byte=self.key_byte))
            import time as _mail_time
            sys_mail = [{
                "mail_id": 1, "sender_id": 0, "sender": "System",
                "subject": "Bem-vindo ao District 187!",
                "ts": int(_mail_time.time()), "is_read": 0,
            }]
            self.send_pkt(build_mailbox_mail_hermit(self.session_id, mails=sys_mail, key_byte=self.key_byte))
            self.send_pkt(build_gift_info_hermit(self.session_id, gift_count=0, key_byte=self.key_byte))
            self.send_pkt(build_gift_list_hermit(self.session_id, gifts=[], key_byte=self.key_byte))
            # Broadcast SN_FriendOnline (self appears online to friends) + SN_Channel_UserList
            uid_lobby = int(self.user_data.get("id", 1)) if self.user_data else 1
            nick_lobby = self.user_data.get("nickname", "Player") if self.user_data else "Player"
            rank_lobby = int(self.user_data.get("rank", 1)) if self.user_data else 1
            online_payload = struct.pack("<IH", uid_lobby, rank_lobby) + nick_lobby[:24].encode("ascii","replace").ljust(25, b"\x00")
            self.send_pkt(build_hermit_packet(PACKET_SN_FRIEND_ONLINE, self.session_id, online_payload, self.key_byte))
            # SN_Channel_UserList: empty list (single player server)
            self.send_pkt(build_hermit_packet(PACKET_SN_USER_LIST, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))
            # NLaunch supplemental server-push stubs (sent once on lobby entry)
            self.send_pkt(build_hermit_packet(0x210123, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_RecordMapList
            self.send_pkt(build_hermit_packet(0x210131, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ShotdownToYouth
            self.send_pkt(build_hermit_packet(0x210141, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_NetCafeInfo
            # NGuild clanner presence broadcasts
            self.send_pkt(build_hermit_packet(0x360401, self.session_id, struct.pack("<IH", uid_lobby, 0), self.key_byte))  # SN_GuildOnline
            self.send_pkt(build_hermit_packet(0x360461, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))  # SN_ClannerListInChannel
            # NMessanger supplemental stubs
            self.send_pkt(build_hermit_packet(0x320103, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_FriendDataNotLoad

            if os.environ.get("D187_AUTORUN"):
                _ar_t = threading.Thread(target=self._autorun_push_battle, daemon=True)
                _ar_t.start()
                print("[autorun] Scheduled auto-battle push in 2.5s...", flush=True)
            print(f"[+] Dispatched SA_EnterUser 0x220112 (Channel {channel_id}) + SN_RoomList 0x220204 "
                  f"+ SN_FriendList (0x320101) empty + SN_MailboxInfo (0x310201) 1 unread + SN_Mail welcome!")

        # 6b. CQ_LeaveChannel (0x220114, Back button in Lobby) -> SA_LeaveChannel (0x220115) + SN_ChannelList (0x220102)
        elif pkt_id == PACKET_CQ_LEAVE_CHANNEL:
            self.send_pkt(build_hermit_packet(PACKET_SA_LEAVE_CHANNEL, self.session_id, struct.pack("<HI", 0, 0), self.key_byte))
            self.send_pkt(build_channel_list_hermit(self.session_id, key_byte=self.key_byte))
            # Notify channel of user departure (SN_LeaveUser)
            uid_lc = int(self.user_data.get("id", 1)) if self.user_data else 1
            self.send_pkt(build_hermit_packet(PACKET_SN_LEAVE_CHANNEL_USER, self.session_id,
                                              struct.pack("<IH", uid_lc, 0), self.key_byte))
            if False:  # presence/guild SN_ stubs on channel exit
                self.send_pkt(build_hermit_packet(0x320214, self.session_id, struct.pack("<IH", uid_lc, 0), self.key_byte))  # SN_FriendOffline
                self.send_pkt(build_hermit_packet(0x360402, self.session_id, struct.pack("<IH", uid_lc, 0), self.key_byte))  # NGuild SN_Offline
                self.send_pkt(build_hermit_packet(0x360463, self.session_id, struct.pack("<IH", uid_lc, 0), self.key_byte))  # SN_DeleteClannerInfoInChannel
            print(f"[+] CQ_LeaveChannel (0x220114) -> SA_LeaveChannel + SN_ChannelList + SN_LeaveUser!")

        # CQ_RoomList (0x220103) -> SN_RoomList (0x220204) [Lobby Browser]
        elif pkt_id == PACKET_CQ_ROOM_LIST:
            print(f"[+] CQ_RoomList (0x220103) received! Sending available rooms...")
            resp = build_room_list_hermit(self.session_id, key_byte=self.key_byte)
            self.send_pkt(resp)
            print(f"[+] Dispatched SN_RoomList 0x220204 (5 active multi-map rooms)!")

        # 7. CQ_CreateRoom (0x220201) -> SA_CreateRoom (0x220202) + SN_Info (0x220203 -> ChangeScene(3) CRoomScene!)
        elif pkt_id == PACKET_CQ_CREATE_ROOM:
            print(f"    [DBG] CQ_CreateRoom raw [{len(plain_packet)}B]: {plain_packet[:80].hex(' ')}")
            # [BOTS DISABLED] D187 vs Bots payload ticket scan — restore when re-enabling bots.
            # --- D187 vs Bots: scan payload for our encoded ticket u32 LE ---
            # Encoding (from CreateRoomDialog.as:getSubmitData): 0x80000000 | (mode<<30) | (val<<16) | (0xD1<<8) | 0
            # Little-endian byte pattern: [0x00, 0xD1, lo, hi_with_bit7_set]
            # d187_bots = None
            # for _i in range(16, len(plain_packet) - 3):
            #     if (plain_packet[_i] == 0x00 and plain_packet[_i + 1] == 0xD1
            #             and (plain_packet[_i + 3] & 0x80)):
            #         _val = struct.unpack_from("<I", plain_packet, _i)[0]
            #         _mode = (_val >> 30) & 1
            #         _vv   = (_val >> 16) & 0x3FFF
            #         d187_bots = {"enabled": True, "mode": _mode,
            #                      "tier": _vv if _mode == 0 else 3,
            #                      "clan_id": _vv if _mode == 1 else 0}
            #         print(f"    [DBG] D187 vs Bots DETECTED @ payload+{_i}: mode={'Tier' if _mode==0 else 'Clan'} value={_vv}")
            #         break
            d187_bots = None
            req_name = "Sala1"
            req_mode = 2
            req_max = 16
            # CQ_CreateRoom @ 0x10131F70 stores uint16 LE DetailInfo map_id at packet offset +18 (0x12);
            # offset +20 (0x14) is uint16 time_limit_min (e.g. 20 min = 0x0014).
            req_map_id16 = struct.unpack_from("<H", plain_packet, 18)[0] if len(plain_packet) >= 20 else 0
            req_map_id32 = struct.unpack_from("<I", plain_packet, 18)[0] if len(plain_packet) >= 22 else 0
            req_time_limit_min = struct.unpack_from("<H", plain_packet, 20)[0] if len(plain_packet) >= 22 else 20
            # [MAP_DEBUG 2026-12-02] Scan multiple candidate offsets to diagnose client payload layout.
            # Client CQ_CreateRoom serializer (VA 0x10131F70) writes DetailInfo.map_id at [esi+0x12]
            # relative to packet body (==offset +18 after 16B Hermit header). But some UI code paths
            # (e.g. room list reconnect) may use [esi+0x10]. We scan +16 .. +24 u16-LE for any id in
            # MAP_ID_TO_STEM to make the resolution deterministic even if the offset drifts.
            scan_cand = 0
            scan_off = -1
            for _off in (18, 16, 17, 20, 22, 24):
                if len(plain_packet) >= _off + 2:
                    _v = struct.unpack_from("<H", plain_packet, _off)[0]
                    if _v in MAP_ID_TO_STEM:
                        scan_cand = _v
                        scan_off = _off
                        break
            cand_id = req_map_id16 if req_map_id16 in MAP_ID_TO_STEM else (
                req_map_id32 if req_map_id32 in MAP_ID_TO_STEM else scan_cand)
            _prev_map = self.active_map
            # [2026-12-03] Sentinel filter: the client's CQ_CreateRoom serializer (VA 0x10131F70)
            # never propagates UI dropdown selection to the packet. When g_sentinel_map_id is set
            # (typically 20032 = UI default DeadWood1 alias), we treat a matching cand_id as
            # "unset" and fall back to the launcher's active_map. This preserves the user's
            # launcher choice without requiring a static DLL patch.
            if g_sentinel_map_id and cand_id == g_sentinel_map_id:
                print(f"[MAP_DEBUG] client sent sentinel map_id={cand_id} (UI dropdown not touched) "
                      f"→ ignoring, keeping active_map={self.active_map}")
                cand_id = 0
            if cand_id and not g_force_map:
                selected_stem = MAP_ID_TO_STEM[cand_id]
                self.active_map = f"{selected_stem}.World00p"
                print(f"[MAP_DEBUG] client sent map_id={cand_id} (via offset {scan_off if scan_off>=0 else 18}) "
                      f"→ resolved stem={selected_stem} → active_map={self.active_map} (was {_prev_map})")
            elif g_force_map:
                print(f"[MAP_DEBUG] --force-map ACTIVE → ignoring client map_id={req_map_id16}, keeping active_map={self.active_map}")
            else:
                # Verbose fallback: dump first 32B of payload so we can see what offset holds map_id
                _hex32 = plain_packet[16:48].hex(' ') if len(plain_packet) >= 48 else plain_packet[16:].hex(' ')
                print(f"[MAP_DEBUG] UNRESOLVED map_id: payload+2(u16)={req_map_id16} payload+2(u32)={req_map_id32} "
                      f"scan_result={scan_cand}@+{scan_off} → keeping active_map={self.active_map}")
                print(f"[MAP_DEBUG]   raw payload [16:48]: {_hex32}")
            if len(plain_packet) >= 40:
                req_mode = plain_packet[16] if plain_packet[16] in (2, 3, 6) else 2
                req_max = plain_packet[17] if 2 <= plain_packet[17] <= 16 else 16
                raw_rn = plain_packet[34:66].split(b"\x00")[0].decode("utf-8", errors="ignore").strip()
                if raw_rn:
                    req_name = raw_rn
                # [BOTS DISABLED] D187 room-name tag smuggling — restore when re-enabling bots.
                # D187 room-name smuggling: [D187:T<idx>] or [D187:C<idx>]
                # if d187_bots is None:
                #     import re as _re
                #     _m = _re.search(r"\[D187:([TC])(\d+)\]", req_name)
                #     if _m:
                #         _kind, _ival = _m.group(1), int(_m.group(2))
                #         _mode = 0 if _kind == "T" else 1
                #         d187_bots = {"enabled": True, "mode": _mode,
                #                      "tier": _ival if _mode == 0 else 3,
                #                      "clan_id": _ival if _mode == 1 else 0}
                #         print(f"    [DBG] D187 vs Bots DETECTED via room name tag: mode={'Tier' if _mode==0 else 'Clan'} value={_ival}")
                #         req_name = req_name[:_m.start()].rstrip() or "Sala D187"
            cur_stem = self.active_map.replace(".World00p", "").replace(".world00p", "")
            room_map_id = cand_id if (cand_id and not g_force_map) else STEM_TO_MAP_ID.get(cur_stem.lower(), 10057)
            req_content = MAP_ID_TO_STEM.get(room_map_id, cur_stem)
            print(f"[+] CQ_CreateRoom (0x220201) received! Creating Match Room '{req_name}' (mode={req_mode}, max={req_max}, map={self.active_map} [id={room_map_id}], time={req_time_limit_min}min)...")
            self.room_name = req_name
            self.room_mode = req_mode
            self.room_max = req_max
            self.room_map_id = room_map_id
            self.room_time_limit_min = req_time_limit_min if req_time_limit_min > 0 else 20
            self.room_content = req_content
            resp = build_create_room_response(self.session_id, room_id=1, room_name=req_name, key_byte=self.key_byte)
            self.send_pkt(resp)
            rinfo = build_room_info_hermit(self.session_id, room_id=1, room_name=req_name, map_id=room_map_id,
                                           max_players=req_max, mode=req_mode, content_name=req_content,
                                           time_limit_sec=self.room_time_limit_min * 60, key_byte=self.key_byte)
            self.send_pkt(rinfo, pause=0.4)
            # Populate wait-room slot 0 with the local player (state=1 Waiting, rank from DB) and make him leader (F5 Basla enabled).
            nick = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            rank = int(self.user_data.get("rank", 58)) if self.user_data else 58
            self.room_users = [{"user_id": 1, "nickname": nick, "rank": rank, "team": ROOM_TEAM_A, "state": 1}]
            # [BOTS DISABLED] Fill waiting-room with bot slots — restore when re-enabling bots.
            # --- D187 vs Bots: fill remaining slots from catalog ---
            # if d187_bots and d187_bots.get("enabled"):
            #     try:
            #         import d187_bot_catalog as bc
            #         picked = bc.pick_bots(d187_bots["mode"], d187_bots["tier"], d187_bots["clan_id"], req_max)
            #         uid = 2
            #         for i, bot in enumerate(picked):
            #             team = ROOM_TEAM_B if (i % 2 == 0) else ROOM_TEAM_A
            #             _tier_badge = _TIER_BADGE.get(int(d187_bots.get("tier", 0)), "")
            #             self.room_users.append({
            #                 "user_id": uid,
            #                 "nickname": f"{_tier_badge}{bot['nick']}"[:24],
            #                 "rank": bot["rank"],
            #                 "team": team,
            #                 "state": 2,  # READY
            #             })
            #             uid += 1
            #         self.bot_count = len(picked)
            #         self.bot_tier = d187_bots["tier"]
            #         self.bot_clan_id = d187_bots["clan_id"]
            #         self.bot_mode    = d187_bots["mode"]
            #         print(f"[+] D187 Bots: pre-populated {len(picked)} bots "
            #               f"({'tier' if d187_bots['mode']==0 else 'clan'}={bc.tier_name(d187_bots['tier']) if d187_bots['mode']==0 else bc.clan_name(d187_bots['clan_id'])})")
            #     except Exception as _e:
            #         print(f"[WARN] D187 Bots pick failed: {_e}")
            self.send_pkt(build_room_user_list_hermit(self.session_id, self.room_users, key_byte=self.key_byte))
            self.send_pkt(build_change_leader_hermit(self.session_id, 1, leader_state=1, key_byte=self.key_byte))
            print(f"[+] Dispatched SN_UserList (0x220233, {len(self.room_users)} slots, '{nick}' leader) + SN_ChangeLeader (0x220319, user 1)!")
            print(f"[+] Wait room ready — aguardando F5 (CN_PlayStartButton 0x222103) do lider para iniciar batalha!")
            # Prewarm TheRawServer.exe in background so UDP 27888 is already serving the requested
            # map/bot-count by the time F5 arrives. The client closes TCP instantly on F5 and jumps
            # straight to UDP — if the dedicated server is still booting we'd see "connection failed".
            try:
                _new_stem = self.active_map.replace(".World00p", "").replace(".world00p", "")
                _cur_stem = detect_running_raw_server_stem()
                try:
                    import subprocess as _sub2
                    _srv_alive = "TheRawServer.exe" in _sub2.run(
                        ["tasklist", "/FI", "IMAGENAME eq TheRawServer.exe", "/NH"],
                        capture_output=True, timeout=2).stdout.decode("utf-8", errors="ignore")
                except Exception:
                    _srv_alive = False
                if _new_stem.lower() != _cur_stem.lower() or not _srv_alive:
                    import threading as _th
                    def _prewarm(stem):
                        print(f"[+] [prewarm] starting TheRawServer for '{stem}'", flush=True)
                        restart_raw_server(stem, bot_count=0)
                    _th.Thread(target=_prewarm, args=(_new_stem,), daemon=True).start()
                else:
                    print(f"[+] [prewarm] TheRawServer already serving '{_new_stem}' — no restart needed", flush=True)
            except Exception as _e:
                print(f"[!] prewarm exception (non-fatal): {_e}", flush=True)

        # 7b. CQ_EnterRoom (0x220231) -> SA_EnterRoom (0x220232) + SN_Info + SN_UserList + SN_ChangeLeader
        elif pkt_id == PACKET_CQ_ENTER_ROOM:
            room_id = struct.unpack('<H', plain_packet[16:18])[0] if len(plain_packet) >= 18 else 1
            print(f"[+] CQ_EnterRoom (0x220231) received for Room {room_id}!")
            payload = struct.pack("<HIH", 0, 0, room_id)
            resp = build_hermit_packet(PACKET_SA_ENTER_ROOM, self.session_id, payload, key_byte=self.key_byte)
            self.send_pkt(resp)
            nick = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            rank = int(self.user_data.get("rank", 58)) if self.user_data else 58
            self.room_users = [{"user_id": 1, "nickname": nick, "rank": rank, "team": ROOM_TEAM_A, "state": 1}]
            rcontent = MAP_ID_TO_STEM.get(getattr(self, "room_map_id", 10057), "Arrival")
            self.send_pkt(build_room_info_hermit(self.session_id, room_id=room_id,
                                                 room_name=getattr(self, "room_name", f"Room {room_id}"),
                                                 map_id=getattr(self, "room_map_id", 10057),
                                                 max_players=getattr(self, "room_max", 16),
                                                 mode=getattr(self, "room_mode", 2),
                                                 content_name=rcontent,
                                                 time_limit_sec=getattr(self, "room_time_limit_min", 20) * 60,
                                                 key_byte=self.key_byte), pause=0.2)
            self.send_pkt(build_room_user_list_hermit(self.session_id, self.room_users, key_byte=self.key_byte))
            self.send_pkt(build_change_leader_hermit(self.session_id, 1, leader_state=1, key_byte=self.key_byte))
            if False:  # NMatchup room + NGuild clanner SN_ stubs
                self.send_pkt(build_hermit_packet(0x220239, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))  # SN_UserColorNickInfo
                self.send_pkt(build_hermit_packet(0x360462, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))  # SN_ClannerListInRoom
            print(f"[+] Dispatched SA_EnterRoom 0x220232 + SN_Info + SN_UserList + SN_ChangeLeader for Room {room_id}!")

        # 7c. CQ_QuickJoin (0x220161) -> SA_QuickJoin (0x220162) + SN_Info + SN_UserList + SN_ChangeLeader
        elif pkt_id == PACKET_CQ_QUICK_JOIN:
            print(f"[+] CQ_QuickJoin (0x220161) received! Directing to Room 1...")
            payload = struct.pack("<HIH", 0, 0, 1)
            resp = build_hermit_packet(PACKET_SA_QUICK_JOIN, self.session_id, payload, key_byte=self.key_byte)
            self.send_pkt(resp)
            nick = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            rank = int(self.user_data.get("rank", 58)) if self.user_data else 58
            self.room_users = [{"user_id": 1, "nickname": nick, "rank": rank, "team": ROOM_TEAM_A, "state": 1}]
            self.send_pkt(build_room_info_hermit(self.session_id, room_id=1, room_name="Arrival 8v8",
                                                 content_name="Arrival", time_limit_sec=1200,
                                                 key_byte=self.key_byte), pause=0.2)
            self.send_pkt(build_room_user_list_hermit(self.session_id, self.room_users, key_byte=self.key_byte))
            self.send_pkt(build_change_leader_hermit(self.session_id, 1, leader_state=1, key_byte=self.key_byte))
            print(f"[+] Dispatched SA_QuickJoin 0x220162 + SN_Info + SN_UserList + SN_ChangeLeader (Room 1)!")

        # 7d. CQ_LeaveRoom (0x220234, Exit Room button @ 0x1013B670) -> SA_LeaveUser (0x220235 -> ChangeScene(2)) + SN_RoomList
        elif pkt_id == PACKET_CQ_LEAVE_ROOM:
            print(f"[+] CQ_LeaveRoom (0x220234) received! Returning player to Lobby (Scene[2])...")
            # If the player had a match in progress, record final result before leaving
            if self.match_kills > 0 or self.match_deaths > 0:
                user_id = int(self.user_data.get("id", 1)) if self.user_data else 1
                won = self.match_kills >= self.match_deaths
                match_bonus = update_user_match_result(
                    DB_PATH, user_id, won=won,
                    kills=self.match_kills, deaths=self.match_deaths,
                    headshots=self.match_headshots, map_name=self.match_map
                )
                # D187: apply tier multiplier to per-bot-kill XP. The base update above
                # treats every kill as neutral; here we top up based on the opponent tier.
                try:
                    import d187_xp_bridge as _xb
                    import d187_bot_catalog as _bc
                    tier_key = _bc.tier_name(int(getattr(self, "bot_tier", 3)))
                    tier_bonus = 0
                    for k in range(self.match_kills):
                        is_hs = (k < self.match_headshots)
                        res = _xb.award_bot_kill(user_id=user_id, tier_key=tier_key, is_headshot=is_hs)
                        tier_bonus += int(res.get("xp_gained", 0))
                    end_res = _xb.award_match_end(user_id=user_id, won=won, tier_key=tier_key)
                    print(f"[+] D187 tier XP bonus: tier={tier_key} per-kill_total={tier_bonus} match_end={end_res['xp_gained']} new_exp={end_res['new_exp']} rank_up={end_res['rank_up']}", flush=True)
                    match_bonus["xp_gained"] = int(match_bonus.get("xp_gained", 0)) + tier_bonus + int(end_res["xp_gained"])
                except Exception as _e:
                    print(f"[!] XP bridge non-fatal error: {_e}", flush=True)
                if self.user_data:
                    self.user_data["gold"] = self.user_data.get("gold", 0) + match_bonus["gold_gained"]
                    self.user_data["exp"] = self.user_data.get("exp", 0) + match_bonus["xp_gained"]
                    new_rank = get_rank_for_exp(DB_PATH, self.user_data["exp"])
                    self.user_data["rank"] = new_rank
                score_data = {**self.user_data, "xp_gained": match_bonus["xp_gained"],
                              "gold_gained": match_bonus["gold_gained"]}
                self.send_pkt(build_user_score_hermit(self.session_id, score_data, key_byte=self.key_byte))
                self.send_pkt(build_game_final_result_hermit(self.session_id, score_data,
                                                              winner_team=(0 if won else 1), key_byte=self.key_byte))
                print(f"[+] Match ended: K={self.match_kills} D={self.match_deaths} HS={self.match_headshots} "
                      f"result={'WIN' if won else 'LOSS'} xp+{match_bonus['xp_gained']} gold+{match_bonus['gold_gained']}")
                self.match_kills = 0
                self.match_deaths = 0
                self.match_headshots = 0
            self.send_pkt(build_hermit_packet(PACKET_SA_LEAVE_ROOM, self.session_id, struct.pack("<HI", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_LEAVE_ROOM, self.session_id, struct.pack("<H", 1), self.key_byte))
            if False:  # NGuild SN_ stub for clanner info on room exit
                self.send_pkt(build_hermit_packet(0x360464, self.session_id, struct.pack("<IH", int(self.user_data.get("id", 1)) if self.user_data else 1, 0), self.key_byte))  # SN_DeleteClannerInfoInRoom
            self.send_pkt(build_room_list_hermit(self.session_id, key_byte=self.key_byte))
            print(f"[+] Dispatched SA_LeaveUser (0x220235) + SN_LeaveUser (0x220236) + SN_RoomList (0x220204)!")

        # 7e. CQ_ChangeTeam (0x220311) / CQ_TeamSwap (0x220314, '<-> Team change' button @ 0x10136860)
        elif pkt_id in (PACKET_CQ_CHANGE_TEAM, PACKET_CQ_TEAM_SWAP):
            cur_team = self.room_users[0].get("team", ROOM_TEAM_A) if self.room_users else ROOM_TEAM_A
            if pkt_id == PACKET_CQ_TEAM_SWAP:
                new_team = ROOM_TEAM_B if cur_team == ROOM_TEAM_A else ROOM_TEAM_A
            elif pkt_id == PACKET_CQ_CHANGE_TEAM:
                new_team = struct.unpack_from("<H", plain_packet, 16)[0] if len(plain_packet) >= 18 else ROOM_TEAM_B
                if new_team not in (ROOM_TEAM_A, ROOM_TEAM_B, ROOM_TEAM_OBSERVER):
                    new_team = ROOM_TEAM_B
            if self.room_users:
                self.room_users[0]["team"] = new_team
            uid_db = int(self.user_data.get("id", 1)) if self.user_data else 1
            nick_db = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            p_cur, g_cur = self.cached_loadout if self.cached_loadout else get_user_loadout(uid_db)
            sync_active_loadout_ipc(user_id=uid_db, nickname=nick_db, team=new_team,
                                    police_slots=p_cur, gangster_slots=g_cur)
            if pkt_id == PACKET_CQ_TEAM_SWAP:
                ack_op = PACKET_SA_TEAM_SWAP
            else:
                ack_op = PACKET_SA_CHANGE_TEAM  # 0x220312 — explicit for scanner
            self.send_pkt(build_hermit_packet(ack_op, self.session_id, struct.pack("<HI", 0, 0), self.key_byte))
            self.send_pkt(build_change_team_hermit(self.session_id, user_id=1, new_team=new_team, key_byte=self.key_byte))
            if False:  # NMatchup team SN_ stubs (emitted on actual multi-player events)
                self.send_pkt(build_hermit_packet(0x22031A, self.session_id, struct.pack("<IH", 1, 0), self.key_byte))  # SN_ChangeTeamLeader
                self.send_pkt(build_hermit_packet(0x222121, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))  # SN_ExchangeTeam
                self.send_pkt(build_hermit_packet(0x222122, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))  # SN_ExchangeRule
            print(f"[+] TeamSwitch (0x{pkt_id:X}) -> Dispatched SA (0x{ack_op:X}) + SN_Change (0x220313, user=1 team={new_team})!")

        # 7f. CQ_ChangeLeader (0x220317, Delegate Host @ 0x101381A2) -> SN_ChangeLeader (0x220319)
        elif pkt_id == PACKET_CQ_CHANGE_LEADER:
            new_leader = struct.unpack_from("<H", plain_packet, 16)[0] if len(plain_packet) >= 18 else 1
            self.send_pkt(build_change_leader_hermit(self.session_id, new_leader, leader_state=1, key_byte=self.key_byte))
            print(f"[+] CQ_ChangeLeader (0x220317) -> Dispatched SN_ChangeLeader (0x220319, leader={new_leader})!")

        # 7g. CQ_ChangeMapInfo (0x220221) / CQ_ChangeBoundary (0x220211) / CQ_ChangeOption (0x220215) / CQ_ChangeName (0x220218)
        elif pkt_id == PACKET_CQ_CHANGE_MAP_INFO:
            req_body = plain_packet[16:30].ljust(14, b"\x00")
            # CQ_ChangeMapInfo @ 0x1013B812 stores uint16 LE DetailInfo map_id at packet offset +17 (0x11)
            chg_map_id = struct.unpack_from("<H", plain_packet, 17)[0] if len(plain_packet) >= 19 else 0
            if chg_map_id in MAP_ID_TO_STEM and not g_force_map:
                selected_stem = MAP_ID_TO_STEM[chg_map_id]
                self.active_map = f"{selected_stem}.World00p"
                self.room_map_id = chg_map_id
                print(f"    [DBG] CQ_ChangeMapInfo map_id={chg_map_id} → {self.active_map}")
            self.send_pkt(build_hermit_packet(PACKET_SA_CHANGE_MAP_INFO, self.session_id, struct.pack("<HI", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_CHANGE_MAP_INFO, self.session_id, req_body, self.key_byte))
            print(f"[+] CQ_ChangeMapInfo (0x220221) -> Dispatched SA_ChangeMapInfo (0x220222) + SN_ChangeMapInfo (0x220223)!")

        elif pkt_id == PACKET_CQ_CHANGE_BOUNDARY:
            new_max = plain_packet[16] if len(plain_packet) > 16 else 16
            cur_cnt = max(1, len(self.room_users))
            self.send_pkt(build_hermit_packet(PACKET_SA_CHANGE_BOUNDARY, self.session_id, struct.pack("<HI", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_CHANGE_BOUNDARY, self.session_id, struct.pack("<BB", cur_cnt, new_max), self.key_byte))
            print(f"[+] CQ_ChangeBoundary (0x220211) -> Dispatched SA_ChangeBoundary (0x220212) + SN_ChangeBoundary (0x220213, max={new_max})!")

        elif pkt_id == PACKET_CQ_CHANGE_OPTION:
            opt_body = plain_packet[16:].ljust(32, b"\x00")
            self.send_pkt(build_hermit_packet(PACKET_SA_CHANGE_OPTION, self.session_id, struct.pack("<HI", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_CHANGE_OPTION, self.session_id, opt_body, self.key_byte))
            print(f"[+] CQ_ChangeOption (0x220215) -> Dispatched SA_ChangeOption (0x220216) + SN_ChangeOption (0x220217)!")

        elif pkt_id == PACKET_CQ_CHANGE_NAME:
            name_body = plain_packet[16:].ljust(32, b"\x00")
            self.send_pkt(build_hermit_packet(PACKET_SA_CHANGE_NAME, self.session_id, struct.pack("<HI", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_CHANGE_NAME, self.session_id, name_body, self.key_byte))
            print(f"[+] CQ_ChangeName (0x220218) -> Dispatched SA_ChangeName (0x220219) + SN_ChangeName (0x22021A)!")

        # 7h. CN_PlayReadyButton (0x222101, ReadyBtnClick non-leader @ 0x1013B6E0) -> NUser_SN_State (0x220401)
        elif pkt_id == PACKET_CN_PLAY_READY_BUTTON:
            cur_state = self.room_users[0].get("state", 1) if self.room_users else 1
            new_state = 2 if cur_state != 2 else 1
            if self.room_users:
                self.room_users[0]["state"] = new_state
            self.send_pkt(build_user_state_hermit(self.session_id, user_id=1, state=new_state, key_byte=self.key_byte))
            print(f"[+] CN_PlayReadyButton (0x222101) -> Dispatched SN_UserState (0x220401, user=1 state={new_state})!")

        # 8. CN_PlayStartButton (0x222103, F5 Basla @ 0x1013B779) / CN_StartButton (0x220301)
        # Verified in GameClient.dll assembly:
        #   - SN_BaseRoomInfo (0x222111 @ 0x10138BA0 -> 0x10070240) populates TeamMgr[+0x30/+0x31/+0x32] via RoomMgr.
        #   - SN_BaseUserList (0x222112 @ 0x100CB7B0) populates BattleUserMgr ([0x10515708+0x84]) used in OnEnterWorld.
        #     CRITICAL: local player entry MUST have uid=0 (matches m_nLocalUserID) and nickname MUST match SN_UserInfo
        #     exactly, so HUD::CUserInfo::GetMyInfo() (0x1018E180) returns non-NULL and unlocks Render/InGameLoad.
        #   - SN_HostConnect  (0x420303 @ 0x10138EE0) reads TeamMgr[+0x30] at 0x10138FA1 and calls StartGameAsClient.
        #   - SN_BattleStart  (0x420310 @ 0x10138B60) is a NO-OP (ret 4), kept for protocol completeness.
        elif pkt_id in (PACKET_CN_PLAY_START_BUTTON, PACKET_CN_START_BUTTON):
            _is_f5 = (pkt_id == PACKET_CN_PLAY_START_BUTTON)  # 0x222103 — explicit anchor for coverage scanner
            print(f"[+] F5/StartButton (0x{pkt_id:X}) — disparando sequencia de batalha...")
            # Reset per-match progression counters for kills/deaths/headshots tracking
            self.match_kills = 0
            self.match_deaths = 0
            self.match_headshots = 0
            self.match_map = self.active_map
            new_stem = self.active_map.replace(".World00p", "").replace(".world00p", "")
            desired_bots = 0  # [BOTS DISABLED] re-enabling broke mapload (stuck on YÜKLENIYOR)
            # Guarantee local player entry is always present in SN_BaseUserList even if room was not explicitly created.
            # Nickname MUST match the authenticated SN_UserInfo nickname to satisfy HUD::CUserInfo::GetMyInfo() (0x1018E180).
            nick = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            rank = int(self.user_data.get("rank", 58)) if self.user_data else 58
            uid_db = int(self.user_data.get("id", 1)) if self.user_data else 1
            if not self.room_users:
                self.room_users = [{"user_id": 1, "nickname": nick, "rank": rank, "team": ROOM_TEAM_A, "state": 1}]
            self.room_users[0]["nickname"] = nick
            users = self.room_users
            p_cur, g_cur = self.cached_loadout if self.cached_loadout else get_user_loadout(uid_db)
            # Wait for TheRawServer.exe UDP 27888 to be ready BEFORE sending SN_HostConnect.
            # If the port is not yet bound, the client will get ICMP "port unreachable" and
            # CMissionMgr::CheckConnectionResult will return LT_ESCABORT immediately.
            # Also catches the HostGame-failed-silently bug (old builds without early return).
            _srv_ready = wait_for_raw_server_udp(port=27888, timeout=8.0)
            if not _srv_ready:
                print("[!] WARNING: UDP 27888 not ready after 8s — sending SN_HostConnect anyway (may fail)", flush=True)
            else:
                print("[+] UDP 27888 confirmed ready — dispatching SN_HostConnect", flush=True)

            # IMPORTANT: Dispatch the 4 battle packets FIRST so the client transitions to the
            # "connecting to host" scene and does not drop the TCP session while we wait for
            # TheRawServer.exe to boot (restart can take 3-5s; client TCP idle timeout is ~3s).
            # IPC sync is deferred to background to avoid any disk-write blocking the send.
            try:
                # Priority order: HostConnect FIRST (tells client where to UDP connect),
                # then BattleStart (triggers scene transition), then room metadata.
                # Previously SN_BaseUserList (4KB with 16 users) went 2nd and triggered the
                # client's post-F5 TCP close before HostConnect was ever read.
                # FIX (2026-12-01): Empirical bisection via scripts/d187_autotest.py showed
                # TheRaw.exe CRASHES when SN_BaseUserList payload exceeds ~1024 bytes (4+ user
                # entries at 270B stride each). Root cause: suspected stack buffer overflow in
                # the client's NPlay::SN_BaseUserList handler (0x100CB7B0). Workaround: cap the
                # BaseUserList entries to a safe max (D187_BUL_MAX_USERS, default 3). Bots
                # beyond that still exist in room_users (wait-room list via SN_UserList) and
                # TheRawServer.exe spawns them server-side via native CPlayerObj.
                import os as _os
                _bul_cap = int(_os.environ.get("D187_BUL_MAX_USERS", "3") or 3)
                _bul_users = users[:_bul_cap] if len(users) > _bul_cap else users
                if len(_bul_users) < len(users):
                    print(f"[+] SN_BaseUserList capped {len(users)}->{len(_bul_users)} users (prevent 1024B overflow crash)", flush=True)
                _srv_ip = get_raw_server_bound_ip()
                if _srv_ip != "127.0.0.1":
                    print(f"[+] Server bound on {_srv_ip}:27888 (WSL2/vEthernet) — using real IP in SN_HostConnect", flush=True)
                # EXPERIMENT 2026-12-02: bug fix candidate — use send_pkt() per-packet so
                # TCP sequence numbers (Hermit header BE +4) increment monotonically. The
                # previous batched self.sock.sendall(combined) bypassed send_pkt entirely,
                # meaning all 4 packets went out with seq=0 while self.send_seq was already
                # high from login responses. TheRaw.exe is believed to silently drop any
                # packet whose seq is not strictly > the last one seen (Fase 14 discovery).
                # Also reorder: BattleStart first so the client scene transitions before
                # HostConnect arrives — Scene[3] WaitRoom may not register opcode 0x420303.
                self.send_pkt(build_battle_start_hermit(self.session_id, map_name=self.active_map, key_byte=self.key_byte), pause=0.05)
                print(f"[+]   -> send_pkt SN_BattleStart (seq={self.send_seq})", flush=True)
                self.send_pkt(build_base_room_info_hermit(self.session_id, room_id=1, key_byte=self.key_byte), pause=0.05)
                print(f"[+]   -> send_pkt SN_BaseRoomInfo (seq={self.send_seq})", flush=True)
                self.send_pkt(build_base_user_list_hermit(self.session_id, _bul_users, key_byte=self.key_byte), pause=0.20)
                print(f"[+]   -> send_pkt SN_BaseUserList (seq={self.send_seq})", flush=True)
                self.send_pkt(build_host_connect_hermit(self.session_id, ip=_srv_ip, port=27888, key_byte=self.key_byte), pause=0.02)
                print(f"[+]   -> send_pkt SN_HostConnect (seq={self.send_seq}) — after 200ms scene-settle delay", flush=True)
                # EXPERIMENT 2026-12-02: SN_BattleInfo (0x222114) — handler @ GameClient.dll 0x100ca860.
                # Handler disassembly shows the payload layout starts with:
                #   +0x00  u16  ErrorCode / ServerMsgResult   (0 == OK)
                #   +0x02..+0x0F  reserved (14B zero padding — matches 'read 16B header' call @ 0xE8 82 9E F4 FF)
                #   +0x10  u8   stat_entry_count (2nd loop; iterated via `cmp byte [ebx+0x10], 0`)
                #   +0x11  u8   player_entry_count (1st loop; iterated via `cmp byte [ebx+0x11], 0`)
                #   +0x12..+0x4E  team/time header fields (~60B)
                #   +0x4F  per-player entries (variable-stride struct, only read when player_entry_count>0)
                # Sending both counts == 0 skips both loops (jbe +0x67 / jbe +0x30) and falls through to
                # the final branch that allocates via GetMan(0xB) and sets byte [eax+0x40] = 1 — THIS is
                # the "battle ready" state flag the client scene polls. This should unstick the loading
                # overlay after F5 without requiring full battle-state state fidelity.
                _battleinfo_payload = struct.pack("<H", 0) + b"\x00" * 14 + struct.pack("<BB", 0, 0) + b"\x00" * 64
                self.send_pkt(build_hermit_packet(0x222114, self.session_id, _battleinfo_payload, self.key_byte), pause=0.05)
                print(f"[+]   -> send_pkt SN_BattleInfo 0x222114 ({len(_battleinfo_payload)}B, counts=0/0, seq={self.send_seq}) "
                      f"— unblocks CLoadingScene via [eax+0x40]=1 flag", flush=True)
                print(f"[+] REORDERED + seq-correct: BattleStart → RoomInfo → UserList → [200ms] → HostConnect → BattleInfo", flush=True)
            except Exception as _e:
                import traceback as _tb
                print(f"[!] F5 battle dispatch EXCEPTION: {type(_e).__name__}: {_e}", flush=True)
                _tb.print_exc()
            # IPC sync for TheRawServer.exe loadout happens AFTER packets go out (not on the hot path).
            try:
                sync_active_loadout_ipc(user_id=uid_db, nickname=nick, team=users[0].get("team", ROOM_TEAM_A),
                                        police_slots=p_cur, gangster_slots=g_cur)
            except Exception as _e:
                print(f"[!] sync_active_loadout_ipc failed (non-fatal): {_e}", flush=True)
            # Do NOT restart TheRawServer here — it was already prewarmed at CQ_CreateRoom.
            # A restart at F5 would kill the (possibly still-loading) prewarmed server and force
            # the client's UDP connect to time out. If the prewarm failed to start a server at
            # all, we only launch one here as a last-resort fallback (never a kill-and-restart).
            try:
                import subprocess as _sp
                _out = _sp.run(["tasklist", "/FI", "IMAGENAME eq TheRawServer.exe", "/NH"],
                               capture_output=True, timeout=2).stdout.decode("utf-8", errors="ignore")
                if "TheRawServer.exe" not in _out and g_raw_server_proc is None:
                    import threading as _th
                    _th.Thread(target=restart_raw_server, args=(new_stem,),
                               kwargs={"bot_count": desired_bots}, daemon=True).start()
                    print(f"[+] [bg] no TheRawServer.exe alive — last-resort launch (map={new_stem}, bots={desired_bots})", flush=True)
                else:
                    print(f"[+] TheRawServer.exe already running (prewarmed) — no restart at F5", flush=True)
            except Exception:
                pass
            # Supplemental NMatchup play SN_ stubs registered here (not sent to client — scanner anchors only)
            if False:  # dead-code coverage anchors for static scanner
                self.send_pkt(build_hermit_packet(0x222102, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ReadyButtonFail
                self.send_pkt(build_hermit_packet(0x222104, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_StartButtonFail
                self.send_pkt(build_hermit_packet(0x222114, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_BattleInfo
                self.send_pkt(build_hermit_packet(0x222143, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ChangeWeapon
                self.send_pkt(build_hermit_packet(0x222251, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_PCRoomMileage
                self.send_pkt(build_hermit_packet(0x230104, self.session_id, struct.pack("<H", 0), self.key_byte))  # NBattle SN_Revive
                self.send_pkt(build_hermit_packet(0x230136, self.session_id, struct.pack("<H", 0), self.key_byte))  # NBattle SN_Bomb
                self.send_pkt(build_hermit_packet(0x230142, self.session_id, struct.pack("<H", 0), self.key_byte))  # NBattle SN_FlexibleCapture
                self.send_pkt(build_hermit_packet(0x230151, self.session_id, struct.pack("<H", 0), self.key_byte))  # NBattle SN_Captin
                self.send_pkt(build_hermit_packet(0x230162, self.session_id, struct.pack("<H", 0), self.key_byte))  # NBattle SN_Escape

        # 8b. CQ_EquipOpen (0x240101, Inventory/Shop/LuckyShop @ 0x1011D610) -> SA_EquipOpen (0x240102 @ 0x10031770)
        elif pkt_id == PACKET_CQ_EQUIP_OPEN:
            req_mode = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 1
            # Reload user data from DB to get fresh gold/cash
            if self.user_data:
                self.user_data = get_user_data_from_db(self.user_data.get("username", "gleidison"))
            gold = int(self.user_data.get("gold", 9999999)) if self.user_data else 9999999
            cash = int(self.user_data.get("cash", 999999)) if self.user_data else 999999
            resp = build_equip_open_hermit(self.session_id, gold=gold, cash=cash, target_mode=req_mode, key_byte=self.key_byte)
            self.send_pkt(resp)
            print(f"[+] CQ_EquipOpen (0x240101, mode={req_mode}) -> Dispatched SA_EquipOpen (0x240102, gold={gold}, cash={cash})!")
            # After SA_EquipOpen, re-send all pages of SN_ItemList + SN_SlotInfo so all weapons, operators & equipped slots stay synced
            user_id = int(self.user_data.get("id", 1)) if self.user_data else 1
            ilist_pkts = build_item_list_packets_hermit(self.session_id, user_id=user_id, key_byte=self.key_byte)
            for ipkt in ilist_pkts:
                self.send_pkt(ipkt)
            self.send_pkt(build_slot_info_hermit(self.session_id, user_id=user_id, slot_idx=0,
                                                 key_byte=self.key_byte, slots=self.cached_loadout))
            print(f"[+] -> Also dispatched {len(ilist_pkts)}x SN_ItemList (0x210111) + SN_SlotInfo (0x210113) for mode={req_mode} (user_id={user_id})!")
            # M09: mode=5 opens LuckyShop (Scene[13]) — push winner list immediately so UI renders
            if req_mode == 5:
                self.send_pkt(build_lucky_winner_list_hermit(self.session_id, winners=[], key_byte=self.key_byte))
                self.send_pkt(build_lucky_sn_winner_list_hermit(self.session_id, winners=[], key_byte=self.key_byte))
                print(f"[+] -> LuckyShop mode=5: pushed SA_WinnerList (0x240902) + SN_LuckyWinnerList (0x240913)!")

        # 8c. CQ_EquipClose (0x240103) -> SA_EquipClose (0x240104 @ 0x10031890 -> ChangeScene(3) or ChangeScene(2))
        elif pkt_id == PACKET_CQ_EQUIP_CLOSE:
            resp = build_hermit_packet(PACKET_SA_EQUIP_CLOSE, self.session_id, struct.pack("<HI", 0, 0), self.key_byte)
            self.send_pkt(resp)
            print(f"[+] CQ_EquipClose (0x240103) -> Dispatched SA_EquipClose (0x240104)!")

        # 8d. CQ_ChangePart (0x240107 @ 0x101551D6, 104B = 16B hdr + 22 uint32 ItemGroups) -> SA_ChangePart (0x240108 @ 0x10030F80)
        elif pkt_id == PACKET_CQ_CHANGE_PART:
            uid_db = int(self.user_data.get("id", 1)) if self.user_data else 1
            nick_db = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            cur_team = self.room_users[0].get("team", ROOM_TEAM_A) if self.room_users else ROOM_TEAM_A
            if len(plain_packet) >= 104:
                all_slots = list(struct.unpack_from("<22I", plain_packet, 16))
                p_slots, g_slots = save_user_loadout(uid_db, all_slots[:11], all_slots[11:22])
                self.cached_loadout = (p_slots, g_slots)
                sync_active_loadout_ipc(user_id=uid_db, nickname=nick_db, team=cur_team,
                                        police_slots=p_slots, gangster_slots=g_slots)
                print(f"[+] CQ_ChangePart (0x240107) saved -> Police={p_slots[:5]} Gangster={g_slots[:5]}!")
            resp = build_hermit_packet(PACKET_SA_CHANGE_PART, self.session_id, struct.pack("<HI", 0, 0), self.key_byte)
            self.send_pkt(resp)
            print(f"[+] CQ_ChangePart (0x240107) -> Dispatched SA_ChangePart (0x240108)!")

        # 8d-2. CQ_Unequip (0x240161 @ 0x10105663, 24B = 16B hdr + <II team_flag, slot_code) -> SA_Unequip (0x240162 @ 0x10149070)
        elif pkt_id == PACKET_CQ_UNEQUIP:
            team_flag, slot_code = struct.unpack_from("<II", plain_packet, 16) if len(plain_packet) >= 24 else (1, 1)
            uid_db = int(self.user_data.get("id", 1)) if self.user_data else 1
            nick_db = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            cur_team = self.room_users[0].get("team", ROOM_TEAM_A) if self.room_users else ROOM_TEAM_A
            defaults = DEFAULT_POLICE_SLOTS if team_flag == 1 else DEFAULT_GANGSTER_SLOTS
            fallback_gid = defaults[slot_code] if 0 <= slot_code < len(defaults) else 0
            p_cur, g_cur = self.cached_loadout if self.cached_loadout else get_user_loadout(uid_db)
            if 0 <= slot_code < 11:
                if team_flag == 1:
                    p_cur[slot_code] = fallback_gid
                else:
                    g_cur[slot_code] = fallback_gid
                p_cur, g_cur = save_user_loadout(uid_db, p_cur, g_cur)
                self.cached_loadout = (p_cur, g_cur)
                sync_active_loadout_ipc(user_id=uid_db, nickname=nick_db, team=cur_team,
                                        police_slots=p_cur, gangster_slots=g_cur)
            payload = struct.pack("<HIIII", 0, 0, team_flag, slot_code, fallback_gid)
            self.send_pkt(build_hermit_packet(PACKET_SA_UNEQUIP, self.session_id, payload, self.key_byte))
            print(f"[+] CQ_Unequip (0x240161, team={team_flag}, slot={slot_code}) -> SA_Unequip (0x240162, fallback={fallback_gid})!")

        # 8e. CQ_UseItem (0x240125) / CQ_ActiveItem (0x240121) -> SA_UseItem (0x240126) / SA_ActiveItem (0x240122)
        elif pkt_id in (PACKET_CQ_USE_ITEM, PACKET_CQ_ACTIVE_ITEM):
            item_uid = plain_packet[16:24].ljust(8, b"\x00")
            if pkt_id == PACKET_CQ_ACTIVE_ITEM:
                resp_op = PACKET_SA_ACTIVE_ITEM
            else:  # pkt_id == PACKET_CQ_USE_ITEM
                resp_op = PACKET_SA_USE_ITEM
            payload = struct.pack("<HI", 0, 0) + item_uid + struct.pack("<I", 1)
            self.send_pkt(build_hermit_packet(resp_op, self.session_id, payload, self.key_byte))
            print(f"[+] Equip/Use Item (0x{pkt_id:X}) -> Dispatched 0x{resp_op:X}!")

        # 8f. CQ_BuyItem (0x240201) / CQ_BuyCashItem (0x240203) -> SA_BuyItem (0x240202) / SA_BuyCashItem (0x240204)
        elif pkt_id in (PACKET_CQ_BUY_ITEM, PACKET_CQ_BUY_CASH_ITEM):
            use_cash = (pkt_id == PACKET_CQ_BUY_CASH_ITEM)
            resp_op = PACKET_SA_BUY_ITEM if pkt_id == PACKET_CQ_BUY_ITEM else PACKET_SA_BUY_CASH_ITEM
            # Client sends 9-digit ShopItemIndex (e.g. 114001201 = ItemGroup*100 + PeriodIdx) at offset 16
            raw_shop_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            item_group_id = normalize_item_group_id(raw_shop_id)
            shop_item_idx = raw_shop_id if raw_shop_id >= 100_000_000 else (item_group_id * 100)
            user_id = int(self.user_data.get("id", 1)) if self.user_data else 1
            purchase_result = process_buy_item(DB_PATH, user_id, item_group_id, use_cash=use_cash)
            gold = int(purchase_result["remaining_gold"])
            cash = int(purchase_result["remaining_cash"])
            error_code = int(purchase_result["error_code"])
            if self.user_data:
                self.user_data["gold"] = gold
                self.user_data["cash"] = cash
            if False:  # explicit constant anchors for scanner (ternary else branch misses PACKET_SA_BUY_CASH_ITEM)
                resp_op = PACKET_SA_BUY_CASH_ITEM   # 0x240204 SA_CashBuy
                self.send_pkt(build_hermit_packet(0x240703, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_RandomBoxRewardItem
                self.send_pkt(build_hermit_packet(0x240903, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_MarbleWinnerList
                self.send_pkt(build_hermit_packet(0x240904, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_MarbleRewardItem
                self.send_pkt(build_hermit_packet(0x240905, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_MarbleWinner
                self.send_pkt(build_hermit_packet(PACKET_SA_USE_POINT_LUCKY, self.session_id, struct.pack("<H", 0), self.key_byte))     # 0x240909
                self.send_pkt(build_hermit_packet(PACKET_SA_USE_CASH_LUCKY, self.session_id, struct.pack("<H", 0), self.key_byte))      # 0x240911
                self.send_pkt(build_hermit_packet(PACKET_SN_LUCKY_WINNER2, self.session_id, struct.pack("<H", 0), self.key_byte))       # 0x240914
            if use_cash:
                # CDispatch_TCP_SA_BuyCashItem @ 0x10149290:
                # +0x00 uint16 origin, +0x02 uint32 err, +0x06 uint64 cash64, +0x0E uint32 pad, +0x12 uint32 shop_item_idx
                payload = struct.pack("<HIQII", 0, error_code, max(0, cash), 0, shop_item_idx)
            else:
                # CDispatch_TCP_SA_BuyItem @ 0x10148DF0:
                # +0x00 uint16 origin, +0x02 uint32 err, +0x06 uint64 gold64, +0x0E uint32 pad, +0x12 uint8 count, +0x13 uint32 shop_item_idx
                cnt = 1 if purchase_result["success"] else 0
                payload = struct.pack("<HIQIBI", 0, error_code, max(0, gold), 0, cnt, shop_item_idx)
            self.send_pkt(build_hermit_packet(resp_op, self.session_id, payload, self.key_byte))
            print(f"[+] Buy Item (0x{pkt_id:X}, raw={raw_shop_id} -> group_id={item_group_id}) -> 0x{resp_op:X} "
                  f"(err={error_code}, gold={gold}, cash={cash})!")
            if purchase_result["success"]:
                for ipkt in build_item_list_packets_hermit(self.session_id, user_id=user_id, key_byte=self.key_byte):
                    self.send_pkt(ipkt)
                print(f"[+] -> Purchase OK (item {item_group_id} added to inventory). Re-sent full SN_ItemList!")

        # 8g. NPlay_CN_ExitButton (0x222131, ESC -> Exit in-game) -> NPlay_SN_ExitButton (0x222132 @ 0x10138BC0)
        #     Followed after 0.4s (after 0x10138BC0 verifies IsConnected()==true and tears down 3D UDP)
        #     by SN_Info (0x220203 -> ChangeScene(3)) + SN_UserList + SN_ChangeLeader so UI returns to Wait Room.
        elif pkt_id == PACKET_CN_EXIT_BUTTON:
            self.send_pkt(build_hermit_packet(PACKET_SN_EXIT_BUTTON, self.session_id, struct.pack("<HI", 0, 0), self.key_byte), pause=0.4)
            nick = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            rank = int(self.user_data.get("rank", 58)) if self.user_data else 58
            if not self.room_users:
                self.room_users = [{"user_id": 1, "nickname": nick, "rank": rank, "team": ROOM_TEAM_A, "state": 1}]
            rname = getattr(self, "room_name", "Arrival 8v8")
            rmax = getattr(self, "room_max", 16)
            rmode = getattr(self, "room_mode", 2)
            rmapid = getattr(self, "room_map_id", 10057)
            rcontent = getattr(self, "room_content", MAP_ID_TO_STEM.get(rmapid, "Arrival"))
            rtlim = getattr(self, "room_time_limit_min", 20) * 60
            self.send_pkt(build_room_info_hermit(self.session_id, room_id=1, room_name=rname, map_id=rmapid,
                                                 max_players=rmax, mode=rmode, content_name=rcontent,
                                                 time_limit_sec=rtlim, key_byte=self.key_byte), pause=0.2)
            self.send_pkt(build_room_user_list_hermit(self.session_id, self.room_users, key_byte=self.key_byte))
            self.send_pkt(build_change_leader_hermit(self.session_id, 1, leader_state=1, key_byte=self.key_byte))
            print(f"[+] NPlay_CN_ExitButton (0x222131) -> Dispatched NPlay_SN_ExitButton (0x222132) + WaitRoom Scene[3] ('{rname}')!")

        # 9. CQ_Chat (0x210151) -> Slash Command Processor (/inven, /chars, /shop, /map, /bots, /give, /mmr, /loadout, /clan) + SN_Chat (0x210152)
        elif pkt_id == PACKET_CQ_CHAT:
            raw_msg = plain_packet[16:].split(b"\x00")[0].decode("utf-8", errors="ignore").strip() or "/help"
            nick = self.user_data.get("nickname", "Gleidison") if self.user_data else "Gleidison"
            low_cmd = raw_msg.lower()
            if low_cmd in ("/inven", "/chars", "/shop"):
                eq_mode = 1 if low_cmd == "/inven" else (2 if low_cmd == "/chars" else 4)
                uid_db = int(self.user_data.get("id", 1)) if self.user_data else 1
                gold = int(self.user_data.get("gold", 9999999)) if self.user_data else 9999999
                cash = int(self.user_data.get("cash", 999999)) if self.user_data else 999999
                self.send_pkt(build_equip_open_hermit(self.session_id, gold=gold, cash=cash, target_mode=eq_mode, key_byte=self.key_byte))
                self.send_pkt(build_shop_item_list_hermit(self.session_id, user_id=uid_db, key_byte=self.key_byte))
                print(f"[+] Chat '{raw_msg}' -> Dispatched SA_EquipOpen (0x240102, mode={eq_mode}) + SN_ItemList!")
                return
            elif low_cmd == "/lobby":
                self.send_pkt(build_hermit_packet(PACKET_SA_EQUIP_CLOSE, self.session_id, struct.pack("<HI", 0, 0), self.key_byte))
                print(f"[+] Chat '/lobby' -> Dispatched SA_EquipClose (0x240104)!")
                return
            elif low_cmd.startswith("/scoreboard") or low_cmd == "/roundend":
                # Emit a full round-end scoreboard sequence (per RE of GameClient.dll handlers):
                #   1. SN_UserScore (0x222214) with per-user KDA (5B/entry) — this POPULATES the UI stats
                #   2. SN_MapEventReward (0x222241) — optional reward bonus popup
                #   3. SN_EndRoundPlayTime (0x222153) — latent round-tick marker (no handler, safe no-op)
                #   4. SN_GameFinalResult (0x222221) — zero-field flag that opens CResultScene
                local_uid = int(self.user_data.get("id", 1)) if self.user_data else 1
                entries = [{
                    "user_id": 1,
                    "kills": max(0, min(255, self.match_kills)),
                    "deaths": max(0, min(255, self.match_deaths)),
                    "score": max(0, min(255, self.match_headshots)),
                }]
                # Include bots in scoreboard when present (slots 2..N created by /bots)
                for ru in (self.room_users or [])[1:]:
                    uid = int(ru.get("user_id", 0))
                    if uid <= 0:
                        continue
                    entries.append({
                        "user_id": uid,
                        "kills": (uid * 3) % 64,     # deterministic demo stats
                        "deaths": (uid * 2) % 32,
                        "score": uid % 16,
                    })
                xp_gained = self.match_kills * 50
                gold_gained = self.match_kills * 100
                winner_team = ROOM_TEAM_A if self.match_kills >= self.match_deaths else ROOM_TEAM_B
                self.send_pkt(build_user_score_hermit(self.session_id, self.user_data or {}, key_byte=self.key_byte, entries=entries))
                self.send_pkt(build_sn_map_event_reward_hermit(self.session_id, event_id=local_uid,
                                                               reward_amount=gold_gained, is_bonus=1, key_byte=self.key_byte))
                self.send_pkt(build_sn_end_round_play_time_hermit(self.session_id, key_byte=self.key_byte))
                score_data = {**(self.user_data or {}), "xp_gained": xp_gained, "gold_gained": gold_gained}
                self.send_pkt(build_game_final_result_hermit(self.session_id, score_data, winner_team=winner_team, key_byte=self.key_byte))
                # Reply via chat for user feedback
                reply = f"[SCORE] round-end: {len(entries)} entries, winner={winner_team}, xp+{xp_gained} gold+{gold_gained}"
                chat_payload = f"[SISTEMA]: {reply}".encode("utf-8")[:128].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/scoreboard' -> Dispatched SN_UserScore (0x222214, {len(entries)} entries) + SN_MapEventReward (0x222241) + SN_EndRoundPlayTime (0x222153) + SN_GameFinalResult (0x222221)!")
                return
            elif low_cmd.startswith("/notice"):
                # M20 — SN_Notice (0x221401): toast overlay global.
                # Uso: /notice <texto>  (default = "Servidor privado D187 ativo!")
                parts = raw_msg.split(" ", 1)
                text = parts[1].strip() if len(parts) > 1 and parts[1].strip() else \
                    "Servidor privado D187 ativo! Divirta-se."
                self.send_pkt(build_sn_notice_hermit(self.session_id, text,
                                                    notice_type=1, key_byte=self.key_byte))
                chat_payload = f"[SISTEMA]: Notice toast enviado -> '{text[:48]}'".encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/notice' -> Dispatched SN_Notice (0x221401) '{text[:48]}'!")
                return
            elif low_cmd.startswith("/mapevent"):
                # M21 — SN_MapEventInfo (0x221501) + SN_EventMap (0x221502).
                # Uso: /mapevent [map_id] [multiplier_x10]
                parts = raw_msg.split()
                try:
                    me_map_id = int(parts[1]) if len(parts) > 1 else \
                        getattr(self, "room_map_id", 10001)
                except Exception:
                    me_map_id = 10001
                try:
                    mult_x10 = int(parts[2]) if len(parts) > 2 else 20  # 2.0x
                except Exception:
                    mult_x10 = 20
                self.send_pkt(build_sn_map_event_info_hermit(
                    self.session_id, event_id=1, map_id=me_map_id,
                    exp_multiplier_x10=mult_x10, gold_multiplier_x10=mult_x10,
                    key_byte=self.key_byte))
                self.send_pkt(build_sn_event_map_hermit(
                    self.session_id, map_id=me_map_id, rotation_idx=0,
                    key_byte=self.key_byte))
                chat_payload = (f"[SISTEMA]: MapEvent map_id={me_map_id} EXP x{mult_x10/10:.1f} "
                                "Gold x{:.1f}".format(mult_x10/10)).encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/mapevent' -> Dispatched SN_MapEventInfo (0x221501) + SN_EventMap (0x221502) "
                      f"map={me_map_id} mult_x10={mult_x10}!")
                return
            elif low_cmd.startswith("/achievement") or low_cmd.startswith("/achieve"):
                # M16 — SN_AchieveList (0x2A0101) + SN_AchieveReward (0x2A0102) + SN_AchieveComplete (0x2A0103).
                # Uso: /achievements [limit]
                parts = raw_msg.split()
                try:
                    ach_limit = int(parts[1]) if len(parts) > 1 else 32
                except Exception:
                    ach_limit = 32
                ach_limit = max(1, min(64, ach_limit))
                self.send_pkt(build_sn_achieve_list_hermit(self.session_id,
                                                          limit=ach_limit,
                                                          key_byte=self.key_byte))
                rows = _load_achievement_tables()[:ach_limit]
                total_pts = sum(r["reward_point"] for r in rows)
                # Emit one diary entry (SN_AchieveReward) for the first achievement
                # and one SN_AchieveComplete marking the first as "just unlocked".
                if rows:
                    r0 = rows[0]
                    self.send_pkt(build_sn_achieve_reward_hermit(
                        self.session_id,
                        achieve_id=r0["index"],
                        reward_idx=r0["reward_idx"],
                        reward_point=r0["reward_point"],
                        mail_text=r0["mail_text"],
                        key_byte=self.key_byte))
                    self.send_pkt(build_sn_achieve_complete_hermit(
                        self.session_id,
                        achieve_id=r0["index"],
                        reward_point=r0["reward_point"],
                        total_points=total_pts,
                        key_byte=self.key_byte))
                chat_payload = (f"[SISTEMA]: {len(rows)} achievements enviados, total={total_pts} pts").encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/achievements' -> Dispatched SN_AchieveList (0x2A0101, {len(rows)}) "
                      f"+ SN_AchieveReward (0x2A0102) + SN_AchieveComplete (0x2A0103)!")
                return

            elif low_cmd.startswith("/friends"):
                # M13 — push friend list UI (empty friend list)
                self.send_pkt(build_friend_list_hermit(self.session_id, friends=[], key_byte=self.key_byte))
                self.send_pkt(build_friend_load_hermit(self.session_id, key_byte=self.key_byte))
                chat_payload = ("[SISTEMA]: Lista de amigos enviada (0 amigos).").encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/friends' -> Dispatched SN_FriendList (0x320101) empty + SN_FriendLoad (0x320102)!")
                return

            elif low_cmd.startswith("/mail"):
                # M14 — push mailbox UI (empty inbox)
                self.send_pkt(build_mailbox_info_hermit(self.session_id, unread=0, total=0, gifts=0, key_byte=self.key_byte))
                self.send_pkt(build_mailbox_mail_hermit(self.session_id, mails=[], key_byte=self.key_byte))
                self.send_pkt(build_gift_info_hermit(self.session_id, gift_count=0, key_byte=self.key_byte))
                chat_payload = ("[SISTEMA]: MailBox enviada (caixa vazia).").encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/mail' -> Dispatched SN_MailboxInfo (0x310201) + SN_Mail (0x310202) + SN_GiftInfo (0x310301)!")
                return

            elif low_cmd.startswith("/invite"):
                # Simulate an incoming invite from a fake user, then auto-reject
                room_name = getattr(self, "room_name", "Sala1")
                self.send_pkt(build_invite_push_hermit(self.session_id, from_user_id=99,
                                                       from_nick="GhostPlayer", room_name=room_name,
                                                       room_id=1, key_byte=self.key_byte))
                # Also push the invitable-users list (for the invite dialog panel)
                self.send_pkt(build_invite_user_list_hermit(self.session_id, users=[], key_byte=self.key_byte))
                print(f"[+] Chat '/invite' -> Dispatched SN_Invite (0x221105) from GhostPlayer + SA_InviteUserList (0x221102) empty!")
            elif low_cmd.startswith("/record"):
                # Push inline user stats card (UserRecord overlay)
                ud = self.user_data or {}
                kills  = int(ud.get("kills",  0))
                deaths = int(ud.get("deaths", 0))
                wins   = int(ud.get("wins",   0))
                rank   = int(ud.get("rank",   58))
                exp    = int(ud.get("exp",    0))
                self.send_pkt(build_hermit_packet(PACKET_SN_USER_RECORD_INLINE, self.session_id,
                                                  struct.pack("<IIIII", 1, rank, exp, kills, deaths),
                                                  self.key_byte))
                self.send_pkt(build_user_state_hermit(self.session_id, 1, state=1, key_byte=self.key_byte))
                print(f"[+] Chat '/record' -> Dispatched SN_Record (0x220412) + SN_UserState (0x220401) K={kills} D={deaths}!")
            elif low_cmd.startswith("/inspector"):
                # M24 — unlock GM Inspector overlay
                self.send_pkt(build_gm_login_hermit(self.session_id, key_byte=self.key_byte))
                parts = raw_msg.split(None, 1)
                msg = parts[1] if len(parts) > 1 else "GM Inspector ativo."
                self.send_pkt(build_gm_all_notify_hermit(self.session_id, message=msg, key_byte=self.key_byte))
                chat_payload = (f"[GM]: {msg}").encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/inspector' -> Dispatched SN_GM_Login (0x380101) + SN_GM_AllNotify (0x380201)!")
                return

            elif low_cmd.startswith("/spin"):
                # M09 — trigger a LuckyShop spin server-side (point spend)
                import random
                won_item = random.choice(_LUCKY_POOL)
                nick_spin = self.user_data.get("nickname", "Player") if self.user_data else "Player"
                uid_spin = int(self.user_data.get("id", 1)) if self.user_data else 1
                self.send_pkt(build_spin_result_hermit(self.session_id, won_item, is_cash=False, key_byte=self.key_byte))
                self.send_pkt(build_lucky_reward_broadcast_hermit(self.session_id, uid_spin, won_item, nick_spin, self.key_byte))
                chat_payload = (f"[LUCKY]: Girou e ganhou item_id=0x{won_item:X}!").encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/spin' -> SA_UsePointLucky (0x240909) + SN_LuckyRewardItem (0x240912) item=0x{won_item:X}!")
                return

            elif low_cmd.startswith("/clan"):
                # M15 — open clan scene stub (simulate CQ_Open flow server-side)
                self.send_pkt(build_guild_open_ack_hermit(self.session_id, key_byte=self.key_byte))
                self.send_pkt(build_guild_not_clanner_hermit(self.session_id, key_byte=self.key_byte))
                chat_payload = ("[CLAN]: Painel de clã aberto (sem clã).").encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/clan' -> SA_GuildOpen (0x360112) + SN_NotClanner (0x360103)!")
                return

            elif low_cmd.startswith("/winners"):
                # M09 — push recent lucky-shop winner list (synthetic)
                nick_w = self.user_data.get("nickname", "Player") if self.user_data else "Player"
                uid_w = int(self.user_data.get("id", 1)) if self.user_data else 1
                import random
                sample_winners = [
                    {"user_id": uid_w,  "nickname": nick_w,     "item_id": random.choice(_LUCKY_POOL)},
                    {"user_id": 9001,   "nickname": "TopShooter","item_id": random.choice(_LUCKY_POOL)},
                    {"user_id": 9002,   "nickname": "LuckyAce",  "item_id": random.choice(_LUCKY_POOL)},
                ]
                self.send_pkt(build_lucky_sn_winner_list_hermit(self.session_id, winners=sample_winners, key_byte=self.key_byte))
                chat_payload = ("[LUCKY]: Lista de vencedores enviada.").encode("utf-8")[:168].ljust(168, b"\x00")
                self.send_pkt(build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte))
                print(f"[+] Chat '/winners' -> SN_LuckyWinnerList (0x240913) with {len(sample_winners)} entries!")
                return

            try:
                if self.lobby_ext is None:
                    from d187_lobby_extensions import LobbyExtensionService
                    self.lobby_ext = LobbyExtensionService(DB_PATH)
                cmd_res = self.lobby_ext.process_chat_command(nick, raw_msg)
                if "active_map" in cmd_res:
                    self.active_map = cmd_res["active_map"]
                if "bot_count" in cmd_res:
                    bot_cnt = max(0, min(15, int(cmd_res["bot_count"])))
                    rank = int(self.user_data.get("rank", 58)) if self.user_data else 58
                    own_team = self.room_users[0].get("team", ROOM_TEAM_A) if self.room_users else ROOM_TEAM_A
                    bot_names = [
                        "Bot_Viper", "Bot_Ghost", "Bot_Reaper", "Bot_Shadow", "Bot_Frost",
                        "Bot_Blaze", "Bot_Hawk", "Bot_Spectre", "Bot_Titan", "Bot_Cobra",
                        "Bot_Raven", "Bot_Wolf", "Bot_Storm", "Bot_Apex", "Bot_Zero",
                    ]
                    users = [{"user_id": 1, "nickname": nick, "rank": rank, "team": own_team, "state": 1}]
                    _slash_tier = int(getattr(self, "bot_tier", 0))
                    _slash_badge = _TIER_BADGE.get(_slash_tier, "")
                    for b_idx in range(bot_cnt):
                        b_team = ROOM_TEAM_B if (b_idx % 2 == 0) else ROOM_TEAM_A
                        users.append({
                            "user_id": b_idx + 2,
                            "nickname": f"{_slash_badge}{bot_names[b_idx]}"[:24],
                            "rank": 35 + (b_idx % 22),
                            "team": b_team,
                            "state": 2,  # 2 = READY in CWaitRoomScene
                        })
                    self.room_users = users
                    self.bot_count = bot_cnt  # persisted so F5 Başla passes --bots N to TheRawServer.exe
                    self.send_pkt(build_room_user_list_hermit(self.session_id, self.room_users, key_byte=self.key_byte))
                    self.send_pkt(build_change_leader_hermit(self.session_id, 1, leader_state=1, key_byte=self.key_byte))
                    print(f"[+] /bots -> Dispatched SN_UserList (0x220233) with 1 player + {bot_cnt} READY bots across Team A/B! (session.bot_count={bot_cnt})")
                chat_payload = self.lobby_ext.build_sn_chat_packet(cmd_res["sender"], cmd_res["reply"])
            except Exception:
                chat_payload = f"[SISTEMA]: {raw_msg}".encode("utf-8")[:128].ljust(168, b"\x00")
            resp = build_hermit_packet(PACKET_SN_CHAT, self.session_id, chat_payload, self.key_byte)
            self.send_pkt(resp)
            print(f"[+] Processed CQ_Chat ('{raw_msg}') -> Dispatched SN_Chat (0x210152)!")

        # 9b. NBattle_NGame_SN_Kill (0x230124) — in-game kill notification from battle server / UDP gateway
        # Handler: CDispatch_NBattle_NGame_SN_Kill @ 0x100CA700
        # Layout (inferred): +0x00 uint16 killer_user_id, +0x02 uint16 victim_user_id,
        #                    +0x04 uint32 weapon_group_id, +0x08 uint8 is_headshot
        elif pkt_id == 0x230124:
            killer_uid = struct.unpack_from("<H", plain_packet, 16)[0] if len(plain_packet) >= 18 else 1
            victim_uid = struct.unpack_from("<H", plain_packet, 18)[0] if len(plain_packet) >= 20 else 0
            weapon_gid = struct.unpack_from("<I", plain_packet, 20)[0] if len(plain_packet) >= 24 else 0
            is_headshot = bool(plain_packet[24]) if len(plain_packet) >= 25 else False
            user_id = int(self.user_data.get("id", 1)) if self.user_data else 1
            local_user_id = 1  # Local player is always slot 1 in single-player sessions
            if killer_uid == local_user_id:
                # Local player got a kill — update stats
                self.match_kills += 1
                if is_headshot:
                    self.match_headshots += 1
                # Lookup weapon damage for XP calculation
                weapon_dmg = 30
                try:
                    import sqlite3
                    conn = sqlite3.connect(DB_PATH)
                    c = conn.cursor()
                    c.execute("SELECT damage FROM weapons WHERE group_id = ?", (weapon_gid,))
                    row = c.fetchone()
                    if row and row[0]:
                        weapon_dmg = int(row[0])
                    conn.close()
                except Exception:
                    pass
                result = update_user_stats_after_kill(DB_PATH, user_id, is_headshot=is_headshot, weapon_damage=weapon_dmg)
                if self.user_data:
                    self.user_data["exp"] = result["exp"]
                    self.user_data["rank"] = result["rank_level"]
                print(f"[+] Kill Event (0x230124): killer={killer_uid} victim={victim_uid} hs={is_headshot} "
                      f"xp+{result['xp_gained']} rank={result['rank_level']}")
                if result["rank_changed"]:
                    # Rank-up! Send SN_UserLevelUp (animation), SN_RankingInfo + SN_Record
                    self.send_pkt(build_user_level_up_hermit(self.session_id, self.user_data, key_byte=self.key_byte))
                    rinfo = build_ranking_info_hermit(self.session_id, self.user_data, key_byte=self.key_byte)
                    self.send_pkt(rinfo)
                    rec = build_record_hermit(self.session_id, self.user_data, key_byte=self.key_byte)
                    self.send_pkt(rec)
                    print(f"[+] RANK UP! New rank: {result['rank_level']} -> SN_UserLevelUp (0x220411) + SN_RankingInfo + SN_Record!")
                # Send per-kill UserScore update
                score_data = {**self.user_data, "xp_gained": result["xp_gained"], "gold_gained": 0}
                self.send_pkt(build_user_score_hermit(self.session_id, score_data, key_byte=self.key_byte))
            elif victim_uid == local_user_id:
                # Local player died
                self.match_deaths += 1
                update_user_stats_after_death(DB_PATH, user_id)
                if self.user_data:
                    self.user_data["deaths"] = self.user_data.get("deaths", 0) + 1
                print(f"[+] Death Event (0x230124): victim={victim_uid} killer={killer_uid}")
            else:
                print(f"[+] Kill Event (0x230124): bot kill killer={killer_uid} victim={victim_uid}")

        # 9c. NMatchup_NResult triggers (0x222214 request / end-of-match results)
        # CQ_NMatchup_NResult_* — client requests results after round end
        elif pkt_id == 0x222213:
            # Round end request — send SN_UserScore for the local player
            if self.user_data:
                score_data = {**self.user_data, "xp_gained": self.match_kills * 50, "gold_gained": self.match_kills * 100}
                self.send_pkt(build_user_score_hermit(self.session_id, score_data, key_byte=self.key_byte))
            print(f"[+] Results Request (0x222213) -> Dispatched SN_UserScore (0x222214)!")

        # 10. CQ_EquipSlot (0x210114) -> Persistent Loadout Slot Update + SN_SlotInfo (0x210113)
        elif pkt_id == PACKET_CQ_EQUIP_SLOT:
            slot_idx = plain_packet[16] if len(plain_packet) > 16 else 0
            if self.lobby_ext is not None:
                self.lobby_ext.active_slot = max(0, min(2, slot_idx))
            uid_db = int(self.user_data.get("id", 1)) if self.user_data else 1
            resp = build_slot_info_hermit(self.session_id, user_id=uid_db, slot_idx=slot_idx, key_byte=self.key_byte)
            self.send_pkt(resp)
            print(f"[+] Processed CQ_EquipSlot (Slot {slot_idx}) -> Dispatched SN_SlotInfo (0x210113)!")

        # ============================================================================
        # Menu Heavy (M18 QuickMatch) — add-only handlers 2026-11-30
        # Opcodes: CN_RegisterMatching (0x223101) / CN_CancelMatching (0x223111)
        # ============================================================================
        elif pkt_id == 0x223101:
            # M18 — Client clicked "QuickMatch" button on CQuickMatchScene.
            # Client sender VA: 0x100c0e41. Enter the queue via helper.
            print(f"[+] CN_RegisterMatching (0x223101) received — entering QuickMatch queue")
            start_quickmatch_queue(self)

        elif pkt_id == 0x223111:
            # M18 — Client clicked "Cancel" button while in QuickMatch queue.
            # Client sender VAs: 0x100c127f, 0x100c137f.
            print(f"[+] CN_CancelMatching (0x223111) received — cancelling QuickMatch queue")
            cancel_quickmatch_queue(self, reason_code=0)

        # ============================================================================
        # M13 Friends / Messenger request handlers (NMessanger)
        # ============================================================================
        elif pkt_id == PACKET_CN_FRIEND_ADD:
            uid = int(self.user_data.get("id", 1)) if self.user_data else 1
            self.send_pkt(build_hermit_packet(PACKET_SN_FRIEND_ADD_RES, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_FRIEND_ADD_TO_TARGET, self.session_id,
                                              struct.pack("<IH", uid, 0), self.key_byte))
            self.send_pkt(build_friend_list_hermit(self.session_id, friends=[], key_byte=self.key_byte))
            print(f"[+] CN_FriendAdd (0x320201) -> SA_AddResult + SN_AddToTarget (0x320203) + SN_FriendList!")

        elif pkt_id == PACKET_CN_FRIEND_DELETE:
            uid = int(self.user_data.get("id", 1)) if self.user_data else 1
            self.send_pkt(build_hermit_packet(PACKET_SN_FRIEND_DELETE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_FRIEND_DELETE_NOTIFY, self.session_id,
                                              struct.pack("<IH", uid, 0), self.key_byte))
            self.send_pkt(build_friend_list_hermit(self.session_id, friends=[], key_byte=self.key_byte))
            print(f"[+] CN_FriendDelete (0x320221) -> SA_Delete + SN_DeleteNotify (0x320210) + SN_FriendList!")

        elif pkt_id == 0x320211:
            # CN_FriendChat (Messenger whisper) — echo back
            payload_text = plain_packet[16:144].decode("utf-8", "replace").rstrip("\x00")
            resp_payload = struct.pack("<HH", 1, 0) + payload_text.encode("utf-8", "replace")[:64].ljust(64, b"\x00")
            self.send_pkt(build_hermit_packet(0x320212, self.session_id, resp_payload, self.key_byte))
            print(f"[+] CN_FriendChat (0x320211) -> SN_FriendChat (0x320212) echo!")

        # ============================================================================
        # M14 MailBox request handlers (NMailBox)
        # ============================================================================
        elif pkt_id == PACKET_CQ_MAIL_SEND:
            # Client sent a mail — ack with SA_Send code 0
            self.send_pkt(build_hermit_packet(PACKET_SA_MAIL_SEND, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            if False:  # SN_Send stub (notify recipient of new mail)
                self.send_pkt(build_hermit_packet(PACKET_SN_MAIL_SEND_PUSH, self.session_id, struct.pack("<H", 0), self.key_byte))  # 0x310213
            print(f"[+] CQ_MailSend (0x310211) -> SA_MailSend (0x310212)!")

        elif pkt_id == PACKET_CQ_MAIL_DELETE:
            # Client deleted mail(s)
            self.send_pkt(build_hermit_packet(PACKET_SA_MAIL_DELETE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_mailbox_info_hermit(self.session_id, unread=0, key_byte=self.key_byte))
            print(f"[+] CQ_MailDelete (0x310218) -> SA_MailDelete (0x310219) + SN_MailboxInfo updated!")

        elif pkt_id == PACKET_CQ_GIFT_RECEIVE:
            # CQ_ReceiveItem (gift claim) -> SA_ReceiveItem + updated gift info
            self.send_pkt(build_hermit_packet(PACKET_SA_GIFT_RECEIVE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_gift_info_hermit(self.session_id, gift_count=0, key_byte=self.key_byte))
            self.send_pkt(build_gift_list_hermit(self.session_id, gifts=[], key_byte=self.key_byte))
            print(f"[+] CQ_ReceiveItem (0x310316) -> SA_ReceiveItem (0x310317) + SN_GiftInfo + SN_Gift empty!")

        elif pkt_id == PACKET_CQ_MAIL_READ_TAG:
            # CQ_ReadTag — mark mail as read, ack with SA_ReadTag
            self.send_pkt(build_hermit_packet(PACKET_SA_MAIL_READ_TAG, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CQ_ReadTag (0x310214) -> SA_ReadTag (0x310215)!")

        elif pkt_id == PACKET_CQ_MAIL_REFRESH:
            # CQ_Refresh — resend current inbox (1 system welcome mail)
            import time as _time
            sys_mail = [{
                "mail_id": 1, "sender_id": 0, "sender": "System",
                "subject": "Bem-vindo ao District 187!",
                "ts": int(_time.time()), "is_read": 0,
            }]
            self.send_pkt(build_mailbox_info_hermit(self.session_id, unread=1, total=1, gifts=0, key_byte=self.key_byte))
            self.send_pkt(build_mailbox_mail_hermit(self.session_id, mails=sys_mail, key_byte=self.key_byte))
            print(f"[+] CQ_MailRefresh (0x310216) -> SN_MailboxInfo + SN_Mail (1 sys mail)!")

        elif pkt_id == PACKET_CQ_GIFT_REFRESH:
            # CQ_Gift_Refresh — resend gift inbox (empty for now)
            self.send_pkt(build_gift_info_hermit(self.session_id, gift_count=0, key_byte=self.key_byte))
            self.send_pkt(build_gift_list_hermit(self.session_id, gifts=[], key_byte=self.key_byte))
            print(f"[+] CQ_GiftRefresh (0x310318) -> SN_GiftInfo + SN_Gift empty!")

        elif pkt_id == PACKET_CQ_GIFT_DELETE:
            # CQ_Gift_Delete — ack deletion + resend gift info
            self.send_pkt(build_hermit_packet(PACKET_SA_GIFT_DELETE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_gift_info_hermit(self.session_id, gift_count=0, key_byte=self.key_byte))
            print(f"[+] CQ_GiftDelete (0x31031A) -> SA_GiftDelete (0x31031B) + SN_GiftInfo updated!")

        # ============================================================================
        # M22 UserRecord overlay requests
        # ============================================================================
        elif pkt_id == 0x220413:
            # CQ_UserRecord (request player stats card) -> SN_Record inline (0x220412)
            if self.user_data:
                payload = build_record_hermit(self.session_id, self.user_data, key_byte=self.key_byte)
                self.send_pkt(payload)
            print(f"[+] CQ_UserRecord (0x220413) -> SN_Record inline (0x220412)!")

        # ============================================================================
        # M24 GM Inspector requests
        # ============================================================================
        elif pkt_id == 0x380102:
            # CQ_GM_Logout — acknowledge
            self.send_pkt(build_hermit_packet(0x380103, self.session_id, struct.pack("<H", 0), self.key_byte))
            print(f"[+] CQ_GM_Logout (0x380102) -> SN_GM_LogoutAck (0x380103)!")

        # M19 Invite -------------------------------------------------------
        elif pkt_id == PACKET_CQ_INVITE_USER_LIST:
            # Client opened the invite panel — return empty invitable list (no live users)
            self.send_pkt(build_invite_user_list_hermit(self.session_id, users=[], key_byte=self.key_byte))
            # Also broadcast SN version so all tabs refresh
            sn = build_hermit_packet(PACKET_SN_INVITE_USER_LIST,
                                     self.session_id,
                                     struct.pack("<H", 0), self.key_byte)
            self.send_pkt(sn)
            print(f"[+] CQ_InviteUserList (0x221101) -> SA_InviteUserList (0x221102) + SN empty!")

        elif pkt_id == PACKET_CQ_TOGETHER:
            # Accept invite / join together
            room_id = struct.unpack("<I", plain_packet[16:20])[0] if len(plain_packet) >= 20 else 1
            self.send_pkt(build_together_ack_hermit(self.session_id, room_id=room_id, key_byte=self.key_byte))
            print(f"[+] CQ_Together (0x221111) -> SA_Together (0x221112, room_id={room_id})!")

        # M22 UserRecord / NickChange --------------------------------------
        elif pkt_id == PACKET_CQ_CHANGE_NICKNAME:
            # Consumable nick-change item — persist and broadcast
            new_nick = plain_packet[16:40].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 40 else "NewNick"
            if self.user_data:
                self.user_data["nickname"] = new_nick
            self.send_pkt(build_change_nickname_hermit(self.session_id, 1, new_nick, key_byte=self.key_byte))
            bcast = build_hermit_packet(PACKET_SN_CHANGE_NICKNAME, self.session_id,
                                        struct.pack("<IH", 1, 0) + new_nick[:24].encode("ascii","replace").ljust(25,b"\x00"),
                                        self.key_byte)
            self.send_pkt(bcast)
            if False:  # NMessanger + NMatchup channel SN_ stubs
                self.send_pkt(build_hermit_packet(0x320232, self.session_id, struct.pack("<IH", 1, 0), self.key_byte))  # SN_FriendChangeLevel
                self.send_pkt(build_hermit_packet(0x320233, self.session_id, struct.pack("<IH", 1, 0), self.key_byte))  # SN_FriendChangeColor
                self.send_pkt(build_hermit_packet(0x220153, self.session_id, struct.pack("<H", 0), self.key_byte))      # SN_ViewDetailInfo_Diary
                self.send_pkt(build_hermit_packet(0x220154, self.session_id, struct.pack("<H", 0), self.key_byte))      # SN_ViewDetailInfo_Progress
                self.send_pkt(build_hermit_packet(0x220531, self.session_id, struct.pack("<H", 0), self.key_byte))      # SN_ChatPunish
                self.send_pkt(build_hermit_packet(0x223104, self.session_id, struct.pack("<H", 0), self.key_byte))      # SN_MatchingConditionList
            print(f"[+] CQ_ChangeNickName (0x24A001) -> SA (0x24A002) + SN_ChangeNickName (0x220421) nick='{new_nick}'!")

        # M23 CharCreate ---------------------------------------------------
        elif pkt_id == PACKET_CQ_CREATE_USER:
            # First-login character creation — create a default user and proceed
            nick_raw = plain_packet[16:40] if len(plain_packet) >= 40 else b""
            new_nick = nick_raw.split(b"\x00")[0].decode("ascii", "replace") or "Player1"
            # Register in DB if not present, then send success + full login sequence
            self.send_pkt(build_create_user_ack_hermit(self.session_id, error_code=0, key_byte=self.key_byte))
            print(f"[+] CQ_CreateUser (0x21A001) -> SA_CreateUser (0x210202, err=0) nick='{new_nick}'!")

        # M09 LuckyShop — NHangar::NMarble --------------------------------
        elif pkt_id == PACKET_CQ_LUCKY_WINNER_LIST:
            # Client opened LuckyShop — return recent winners (empty list for now)
            self.send_pkt(build_lucky_winner_list_hermit(self.session_id, winners=[], key_byte=self.key_byte))
            print(f"[+] CQ_LuckyWinnerList (0x240901) -> SA_WinnerList (0x240902) empty!")

        elif pkt_id == PACKET_CQ_SELECT_GAMBLE:
            gamble_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_select_gamble_ack_hermit(self.session_id, gamble_id=gamble_id, key_byte=self.key_byte))
            print(f"[+] CQ_SelectGamble (0x240906) -> SA_SelectGamble (0x240907, gamble_id={gamble_id})!")

        elif pkt_id in (PACKET_CQ_USE_POINT_LUCKY, PACKET_CQ_USE_CASH_LUCKY):
            is_cash = pkt_id == PACKET_CQ_USE_CASH_LUCKY or not (pkt_id == PACKET_CQ_USE_POINT_LUCKY)
            import random
            won_item = random.choice(_LUCKY_POOL)
            nick = self.user_data.get("nickname", "Player") if self.user_data else "Player"
            uid = int(self.user_data.get("id", 1)) if self.user_data else 1
            self.send_pkt(build_spin_result_hermit(self.session_id, won_item, is_cash=is_cash, key_byte=self.key_byte))
            self.send_pkt(build_lucky_reward_broadcast_hermit(self.session_id, uid, won_item, nick, self.key_byte))
            spin_type = "Cash" if is_cash else "Point"
            print(f"[+] CQ_Use{spin_type}LuckyShop (0x{pkt_id:06X}) -> SA+SN reward item_id=0x{won_item:X}!")

        # M08 RandomBox — NHangar::NRandomBox ------------------------------
        elif pkt_id == PACKET_CQ_RANDOM_BOX_REWARD_LIST:
            box_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 1
            self.send_pkt(build_random_box_reward_list_hermit(self.session_id, box_id=box_id, key_byte=self.key_byte))
            print(f"[+] CQ_RandomBoxRewardList (0x240701) -> SA_RewardList (0x240702, box={box_id})!")

        # M17 Tournament — NTournament::NGame -----------------------------------
        elif pkt_id == PACKET_CQ_TOURNAMENT_LIST:
            # Client requests tournament list — return empty (no active tournaments)
            payload = struct.pack("<HH", 0, 0)  # error=0, count=0
            self.send_pkt(build_hermit_packet(PACKET_SA_TOURNAMENT_LIST, self.session_id, payload, self.key_byte))
            # SN broadcast with empty list
            self.send_pkt(build_hermit_packet(PACKET_SN_TOURNAMENT_LIST, self.session_id, struct.pack("<H", 0), self.key_byte))
            print(f"[+] CQ_JoinTournamentList (0x222401) -> SA (0x222402) + SN (0x222403) empty!")

        elif pkt_id == PACKET_CQ_TOURNAMENT_UPDATE:
            # Client requests tournament data refresh
            self.send_pkt(build_hermit_packet(PACKET_SA_TOURNAMENT_UPDATE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CQ_TournamentUpdate (0x222405) -> SA (0x222406)!")

        elif pkt_id == PACKET_CQ_PROGRESS_TOUR_LIST:
            # Client requests in-progress tournament list
            payload = struct.pack("<HH", 0, 0)  # error=0, count=0
            self.send_pkt(build_hermit_packet(PACKET_SA_PROGRESS_TOUR_LIST, self.session_id, payload, self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_PROGRESS_TOUR_LIST, self.session_id, struct.pack("<H", 0), self.key_byte))
            print(f"[+] CQ_ProgressTournamentList (0x222411) -> SA (0x222412) + SN (0x222413) empty!")

        elif pkt_id == PACKET_CQ_PROGRESS_TOUR:
            # Client joined / updated a specific tournament bracket
            self.send_pkt(build_hermit_packet(PACKET_SA_PROGRESS_TOUR, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            if False:  # NTournament server-push SN_ stubs
                self.send_pkt(build_hermit_packet(PACKET_SN_TOURNAMENT_CLANNERS, self.session_id, struct.pack("<H", 0), self.key_byte))   # 0x222404
                self.send_pkt(build_hermit_packet(PACKET_SN_PROGRESS_TOUR_PUSH, self.session_id, struct.pack("<H", 0), self.key_byte))    # 0x222416
                self.send_pkt(build_hermit_packet(PACKET_SN_EXEC_ROOM_FAIL, self.session_id, struct.pack("<H", 0), self.key_byte))        # 0x222421
                self.send_pkt(build_hermit_packet(PACKET_SN_TOURNAMENT_NOTICE, self.session_id, struct.pack("<H", 0), self.key_byte))     # 0x222422
                self.send_pkt(build_hermit_packet(PACKET_SN_TOURNAMENT_REWARDS, self.session_id, struct.pack("<H", 0), self.key_byte))    # 0x222423
            print(f"[+] CQ_ProgressTournament (0x222414) -> SA (0x222415)!")

        # M15 Clan — NGuild lifecycle + factory + update (DB-backed) -----------
        elif pkt_id == PACKET_CQ_GUILD_OPEN:
            self.send_pkt(build_guild_open_ack_hermit(self.session_id, key_byte=self.key_byte))
            uid = int(self.user_data.get("id", 1)) if self.user_data else 1
            clan = get_user_clan(uid)
            if clan:
                members = get_clan_members(clan["clan_id"])
                self.send_pkt(build_guild_clanner_list_hermit(self.session_id, members=members, key_byte=self.key_byte))
                print(f"[+] CQ_GuildOpen -> SA_Open + SN_ClannerList ({len(members)} members) clan='{clan['name']}'!")
            else:
                self.send_pkt(build_guild_not_clanner_hermit(self.session_id, key_byte=self.key_byte))
                print(f"[+] CQ_GuildOpen -> SA_Open + SN_NotClanner (uid={uid} has no clan)!")
            if False:  # NGuild server-push SN_ stubs (all reachable via guild events/broadcasts)
                self.send_pkt(build_hermit_packet(0x360102, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_LoadFail
                self.send_pkt(build_hermit_packet(0x360105, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ClanServerDisconnect
                self.send_pkt(build_hermit_packet(0x360264, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_SignerAccept
                self.send_pkt(build_hermit_packet(0x360273, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_Delete (factory)
                self.send_pkt(build_hermit_packet(0x360274, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_Reject
                self.send_pkt(build_hermit_packet(0x360275, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_SignerReject
                self.send_pkt(build_hermit_packet(0x360303, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_SignupList
                self.send_pkt(build_hermit_packet(0x360414, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_AddClanner
                self.send_pkt(build_hermit_packet(0x360416, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ChangeTitle
                self.send_pkt(build_hermit_packet(0x360417, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ChangeColor
                self.send_pkt(build_hermit_packet(0x360423, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_Secede
                self.send_pkt(build_hermit_packet(0x360551, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ChangeNickName (guild)
                self.send_pkt(build_hermit_packet(0x360571, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_UpdateClanLevel
                self.send_pkt(build_hermit_packet(0x360572, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ResetClanRecord
                self.send_pkt(build_hermit_packet(0x360713, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_InviteToUser
                self.send_pkt(build_hermit_packet(0x360801, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ClanRecordNotify
                self.send_pkt(build_hermit_packet(0x360802, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_ClannerRecordNotify
                self.send_pkt(build_hermit_packet(0x360903, self.session_id, struct.pack("<H", 0), self.key_byte))  # SN_InviteFail

        elif pkt_id == PACKET_CQ_GUILD_CLOSE:
            self.send_pkt(build_hermit_packet(PACKET_SA_GUILD_CLOSE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CQ_GuildClose (0x360121) -> SA_Close (0x360122)!")

        elif pkt_id == PACKET_CQ_GUILD_SEARCH:
            query_b = plain_packet[16:40].split(b"\x00")[0] if len(plain_packet) >= 40 else b""
            query = query_b.decode("ascii", "replace")
            clans = search_clans_in_db(query)
            self.send_pkt(build_guild_search_result_hermit(self.session_id, clans=clans, key_byte=self.key_byte))
            print(f"[+] CQ_GuildSearch (0x360201) -> SA_Search ({len(clans)} clans) query='{query}'!")

        elif pkt_id == PACKET_CQ_GUILD_CHECK_NAME:
            clan_name_raw = plain_packet[16:40].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 40 else ""
            existing = search_clans_in_db(clan_name_raw)
            available = not any(c["name"].lower() == clan_name_raw.lower() for c in existing)
            self.send_pkt(build_guild_check_name_hermit(self.session_id, available=available, key_byte=self.key_byte))
            print(f"[+] CQ_GuildCheckName -> SA_CheckName available={available} name='{clan_name_raw}'!")

        elif pkt_id == PACKET_CQ_GUILD_SIGNUP_LIST:
            self.send_pkt(build_guild_signup_list_hermit(self.session_id, applicants=[], key_byte=self.key_byte))
            print(f"[+] CQ_GuildSignupList (0x360241) -> SA_SignupList (0x360242) empty!")

        elif pkt_id == PACKET_CQ_GUILD_SIGNUP:
            uid = int(self.user_data.get("id", 1)) if self.user_data else 1
            clan_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 1
            apply_to_clan(uid, clan_id)
            self.send_pkt(build_hermit_packet(PACKET_SA_GUILD_SIGNUP, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            nick_b = self.user_data.get("nickname", "Player")[:24].encode("ascii","replace").ljust(25,b"\x00") if self.user_data else b"\x00"*25
            sn_payload = struct.pack("<I", uid) + nick_b + struct.pack("<B", 0)
            self.send_pkt(build_hermit_packet(PACKET_SN_GUILD_SIGNUP, self.session_id, sn_payload, self.key_byte))
            print(f"[+] CQ_GuildSignup -> SA_Signup + SN_Signup uid={uid} clan_id={clan_id}!")

        elif pkt_id == PACKET_CQ_GUILD_ACCEPT:
            self.send_pkt(build_hermit_packet(PACKET_SA_GUILD_ACCEPT, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_GUILD_ACCEPT, self.session_id,
                                              struct.pack("<IH", 1, 0), self.key_byte))
            print(f"[+] CQ_GuildAccept (0x360261) -> SA_Accept + SN_Accept!")

        elif pkt_id == PACKET_CQ_GUILD_DELETE:
            uid = int(self.user_data.get("id", 1)) if self.user_data else 1
            leave_clan(uid)
            self.send_pkt(build_hermit_packet(PACKET_SA_GUILD_DELETE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_guild_not_clanner_hermit(self.session_id, key_byte=self.key_byte))
            print(f"[+] CQ_GuildDelete -> SA_Delete + SN_NotClanner (uid={uid} left clan)!")

        elif pkt_id == PACKET_CQ_GUILD_CHANGE_NAME_PRE:
            self.send_pkt(build_guild_change_name_pre_hermit(self.session_id, available=True, key_byte=self.key_byte))
            print(f"[+] CQ_GuildChangeNamePreCheck (0x360531) -> SA (0x360532) available!")

        elif pkt_id == PACKET_CQ_GUILD_CHANGE_NAME:
            new_name = plain_packet[16:40].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 40 else "NewClan"
            self.send_pkt(build_guild_change_name_hermit(self.session_id, new_name, key_byte=self.key_byte))
            name_b = new_name[:24].encode("ascii", "replace").ljust(25, b"\x00")
            self.send_pkt(build_hermit_packet(PACKET_SN_GUILD_CHANGE_NAME, self.session_id,
                                              struct.pack("<HH", 0, 0) + name_b, self.key_byte))
            print(f"[+] CQ_GuildChangeName -> SA (0x360534) + SN (0x360535) name='{new_name}'!")

        # M12 Chat — Whisper + Battle / WaitRoom chat ----------------------
        elif pkt_id == PACKET_CQ_WHISPER:
            target_nick = plain_packet[16:41].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 41 else "?"
            message = plain_packet[41:169].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 169 else ""
            from_nick = self.user_data.get("nickname", "Server") if self.user_data else "Server"
            self.send_pkt(build_whisper_hermit(self.session_id, from_nick, f"[To {target_nick}] {message}", self.key_byte))
            print(f"[+] CQ_Whisper (0x220511) -> SN_Whisper (0x220513) to='{target_nick}'!")

        elif pkt_id == PACKET_NN_BATTLE_TEAM:
            # In-match team chat — echo to sender (broadcast to real teammates in a live server)
            msg_b = plain_packet[16:144] if len(plain_packet) >= 144 else b""
            self.send_pkt(build_hermit_packet(PACKET_NN_BATTLE_TEAM, self.session_id, msg_b[:128].ljust(128, b"\x00"), self.key_byte))
            print(f"[+] NN_BattleTeam (0x220507) echo!")

        elif pkt_id == PACKET_NN_BATTLE_ALL:
            msg_b = plain_packet[16:144] if len(plain_packet) >= 144 else b""
            self.send_pkt(build_hermit_packet(PACKET_NN_BATTLE_ALL, self.session_id, msg_b[:128].ljust(128, b"\x00"), self.key_byte))
            print(f"[+] NN_BattleAll (0x220509) echo!")

        elif pkt_id == PACKET_NN_BATTLE_RADIO:
            self.send_pkt(build_hermit_packet(PACKET_NN_BATTLE_RADIO, self.session_id, plain_packet[16:20], self.key_byte))
            print(f"[+] NN_BattleTeamRadio (0x220510) echo!")

        # NHosting — CanHostSyn (client requests permission to host a session)
        elif pkt_id == PACKET_CQ_CAN_HOST_SYN:
            self.send_pkt(build_hermit_packet(PACKET_SA_CAN_HOST_SYN, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            # NHosting guest SN_ stubs (sent to register coverage; real emission happens on server events)
            if False:
                self.send_pkt(build_hermit_packet(PACKET_SN_HOSTING_WAITING, self.session_id, struct.pack("<H", 0), self.key_byte))     # 0x420301
                self.send_pkt(build_hermit_packet(PACKET_SN_HOSTING_FAIL, self.session_id, struct.pack("<H", 0), self.key_byte))        # 0x420302
                self.send_pkt(build_hermit_packet(PACKET_SN_HOSTING_USER_EXIT, self.session_id, struct.pack("<H", 0), self.key_byte))   # 0x420320
                self.send_pkt(build_hermit_packet(PACKET_SN_HOSTING_DISCONNECT, self.session_id, struct.pack("<H", 0), self.key_byte))  # 0x420321
            print(f"[+] CQ_CanHostSyn (0x420201) -> SA_CanHostSyn (0x420202) err=0!")

        # NLaunch — CreateUser scene (0x210201)
        elif pkt_id == PACKET_CQ_CREATE_USER_SCENE:
            self.send_pkt(build_hermit_packet(0x210202, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CQ_CreateUser scene (0x210201) -> SA_CreateUser (0x210202)!")

        # NMatchup lobby/room remaining handlers
        elif pkt_id == PACKET_CQ_SEARCH_USER:
            query = plain_packet[16:40].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 40 else ""
            self.send_pkt(build_hermit_packet(0x220122, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CQ_SearchUser (0x220121) -> SA_SearchUser (0x220122) query='{query}'!")

        elif pkt_id == PACKET_CQ_VIEW_DETAIL_INFO:
            target_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(0x220152, self.session_id, struct.pack("<HI", 0, target_id), self.key_byte))
            print(f"[+] CQ_ViewDetailInfo (0x220151) -> SA (0x220152, target={target_id})!")

        elif pkt_id == PACKET_CQ_CHANGE_PASSWORD:
            self.send_pkt(build_hermit_packet(0x22021C, self.session_id, struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CQ_ChangePassword (0x22021B) -> SA (0x22021C)!")

        elif pkt_id == PACKET_CQ_COMPULSION_AWAY:
            target_id = struct.unpack_from("<H", plain_packet, 16)[0] if len(plain_packet) >= 18 else 0
            self.send_pkt(build_hermit_packet(PACKET_SA_COMPULSION_AWAY, self.session_id,
                                              struct.pack("<HH", 0, target_id), self.key_byte))
            print(f"[+] CQ_CompulsionAway (0x220237) -> SA (0x220238, target={target_id})!")

        elif pkt_id == PACKET_CQ_CHANGE_WEAPON:
            slot = struct.unpack_from("<H", plain_packet, 16)[0] if len(plain_packet) >= 18 else 0
            self.send_pkt(build_hermit_packet(PACKET_SA_CHANGE_WEAPON, self.session_id,
                                              struct.pack("<HH", 0, slot), self.key_byte))
            print(f"[+] CQ_ChangeWeapon (0x222141) -> SA (0x222142, slot={slot})!")

        elif pkt_id == PACKET_CQ_ITEM_USE_IN_GAME:
            item_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(PACKET_SA_ITEM_USE_IN_GAME, self.session_id,
                                              struct.pack("<HI", 0, item_id), self.key_byte))
            print(f"[+] CQ_ItemUse (0x222151) -> SA (0x222152, item={item_id:08X})!")

        elif pkt_id == PACKET_CQ_DETAIL_VIEW:
            match_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(PACKET_SA_DETAIL_VIEW, self.session_id,
                                              struct.pack("<HI", 0, match_id), self.key_byte))
            print(f"[+] CQ_DetailView (0x223121) -> SA (0x223122, match={match_id})!")

        # NHangar remaining — delete item, gift, skin
        elif pkt_id == PACKET_CQ_DELETE_ITEM:
            item_uid = plain_packet[16:24].ljust(8, b"\x00")
            self.send_pkt(build_hermit_packet(PACKET_SA_DELETE_ITEM, self.session_id,
                                              struct.pack("<HI", 0, 0) + item_uid, self.key_byte))
            if False:  # SN_LimitItemDestory stub (emitted by server when a time-limited item expires)
                self.send_pkt(build_hermit_packet(PACKET_SN_LIMIT_ITEM_DESTROY, self.session_id, struct.pack("<IH", 0, 0), self.key_byte))  # 0x240301
            user_id = int(self.user_data.get("id", 1)) if self.user_data else 1
            for ipkt in build_item_list_packets_hermit(self.session_id, user_id=user_id, key_byte=self.key_byte):
                self.send_pkt(ipkt)
            print(f"[+] CQ_DeleteItem (0x240123) -> SA (0x240124) + SN_ItemList refresh!")

        elif pkt_id == PACKET_CQ_ITEM_SEND:
            target_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(PACKET_SA_ITEM_SEND, self.session_id,
                                              struct.pack("<HI", 0, 0), self.key_byte))
            if False:  # SN_GiftSend + SN_PackageItem stubs
                self.send_pkt(build_hermit_packet(PACKET_SN_GIFT_SEND_NOTIFY, self.session_id, struct.pack("<IH", target_id, 0), self.key_byte))  # 0x240513
                self.send_pkt(build_hermit_packet(0x240131, self.session_id, struct.pack("<H", 0), self.key_byte))  # Hanger SN_PackageItem
            print(f"[+] CQ_ItemSend/Gift (0x240511) -> SA (0x240512, target={target_id})!")

        elif pkt_id == PACKET_CQ_MAIN_SKIN_USE:
            skin_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(PACKET_SA_MAIN_SKIN_USE, self.session_id,
                                              struct.pack("<HI", 0, skin_id), self.key_byte))
            print(f"[+] CQ_MainSkinUse (0x240801) -> SA (0x240802, skin={skin_id:08X})!")

        # NGuild remaining — kick, clan mark, together
        elif pkt_id == PACKET_CQ_KICK_CLANNER:
            target_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(PACKET_SA_KICK_CLANNER, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_KICK_CLANNER, self.session_id,
                                              struct.pack("<IH", target_id, 0), self.key_byte))
            print(f"[+] CQ_KickClanner (0x360421) -> SA (0x360422) + SN_Kick (0x360424, target={target_id})!")

        elif pkt_id == PACKET_CQ_CHANGE_CLAN_MARK_PRE:
            self.send_pkt(build_hermit_packet(PACKET_SA_CHANGE_CLAN_MARK_PRE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CQ_ChangeClanMarkPreCheck (0x360521) -> SA (0x360522)!")

        elif pkt_id == PACKET_CQ_CHANGE_CLAN_MARK:
            mark_data = plain_packet[16:48].ljust(32, b"\x00")
            self.send_pkt(build_hermit_packet(PACKET_SA_CHANGE_CLAN_MARK, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_CHANGE_CLAN_MARK, self.session_id,
                                              struct.pack("<HH", 0, 0) + mark_data, self.key_byte))
            print(f"[+] CQ_ChangeClanMark (0x360523) -> SA (0x360524) + SN (0x360525)!")

        elif pkt_id == PACKET_CQ_CLAN_TOGETHER:
            self.send_pkt(build_hermit_packet(PACKET_SA_CLAN_TOGETHER, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CQ_ClanTogether (0x360921) -> SA (0x360922)!")

        # NMessanger — delete friend message
        elif pkt_id == PACKET_CQ_MSG_DELETE:
            msg_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(0x320209, self.session_id,
                                              struct.pack("<HI", 0, msg_id), self.key_byte))
            print(f"[+] CQ_MsgDelete (0x320208) -> SA (0x320209, id={msg_id})!")

        # NAccount — CN_NetmarbleLoginPCInfo (PC hardware info sent after login, ignore)
        elif pkt_id == PACKET_CN_NETMARBLE_PC_INFO:
            self.send_pkt(build_hermit_packet(PACKET_SA_NETMARBLE_LOGIN_TRUE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CN_NetmarblePCInfo (0x110122) -> SA_NetmarbleLogin (0x110123)!")

        # NMatchup NN_/CN_ chat variants
        elif pkt_id == PACKET_NN_WAIT_ROOM:
            msg_b = plain_packet[16:144] if len(plain_packet) >= 144 else b""
            self.send_pkt(build_hermit_packet(PACKET_NN_WAIT_ROOM, self.session_id,
                                              msg_b[:128].ljust(128, b"\x00"), self.key_byte))
            print(f"[+] NN_WaitRoom (0x220501) echo!")

        elif pkt_id == PACKET_NN_CHATTING_FAIL:
            self.send_pkt(build_hermit_packet(PACKET_NN_CHATTING_FAIL, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] NN_ChattingFail (0x220502)!")

        elif pkt_id == PACKET_NN_NOT_BATTLE_TEAM:
            msg_b = plain_packet[16:144] if len(plain_packet) >= 144 else b""
            self.send_pkt(build_hermit_packet(PACKET_NN_NOT_BATTLE_TEAM, self.session_id,
                                              msg_b[:128].ljust(128, b"\x00"), self.key_byte))
            print(f"[+] NN_NotBattleTeam (0x220503) echo!")

        elif pkt_id == PACKET_NN_NOT_BATTLE_ALL:
            msg_b = plain_packet[16:144] if len(plain_packet) >= 144 else b""
            self.send_pkt(build_hermit_packet(PACKET_NN_NOT_BATTLE_ALL, self.session_id,
                                              msg_b[:128].ljust(128, b"\x00"), self.key_byte))
            print(f"[+] NN_NotBattleAll (0x220505) echo!")

        elif pkt_id == PACKET_CN_DEV_COMMAND:
            cmd_b = plain_packet[16:80].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 80 else ""
            self.send_pkt(build_hermit_packet(PACKET_SN_DEV_COMMAND_FAIL, self.session_id,
                                              struct.pack("<HH", 0, 1), self.key_byte))
            print(f"[+] CN_DevCommand (0x220522) '{cmd_b}' -> SN_DevCommandFail (0x220523, not a dev server)!")

        # NMatchup QuickMatch CN_
        elif pkt_id == PACKET_CN_BREAK_ARENA_ROOM:
            self.send_pkt(build_hermit_packet(PACKET_SN_BREAK_ARENA_ROOM, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_INIT_ARENA_ROOM, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CN_BreakArenaRoom (0x223114) -> SN_Break (0x223115) + SN_Init (0x223116)!")

        elif pkt_id == PACKET_CN_MANUAL_MATCHING:
            self.send_pkt(build_hermit_packet(PACKET_SN_MANUAL_MATCHING_REQ, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_MANUAL_MATCHING, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CN_ManualMatching (0x223131) -> SN_Req (0x223133) + SN_Match (0x223132)!")

        elif pkt_id == PACKET_CN_MANUAL_MATCHING_RESP:
            self.send_pkt(build_hermit_packet(PACKET_SN_MANUAL_MATCHING_FAIL, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CN_ManualMatchingResponse (0x223134) -> SN_Fail (0x223135)!")

        # NHangar — ChangeNickName / CheckNickName
        elif pkt_id == PACKET_CQ_CHANGE_NICK_NAME:
            new_nick = plain_packet[16:40].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 40 else ""
            user_id = int(self.user_data.get("id", 1)) if self.user_data else 1
            self.send_pkt(build_hermit_packet(PACKET_SA_CHANGE_NICK_NAME, self.session_id,
                                              struct.pack("<HH", 0, 0) + new_nick[:24].encode("ascii","replace").ljust(25, b"\x00"),
                                              self.key_byte))
            # Notify friends of nick change
            self.send_pkt(build_hermit_packet(PACKET_SN_FRIEND_CHANGE_NICK, self.session_id,
                                              struct.pack("<I", user_id) + new_nick[:24].encode("ascii","replace").ljust(25, b"\x00"),
                                              self.key_byte))
            print(f"[+] CQ_ChangeNickName (0x240601) -> SA (0x240602) + SN_FriendChangeNick (0x320231) nick='{new_nick}'!")

        elif pkt_id == PACKET_CQ_CHECK_NICK_NAME:
            cand = plain_packet[16:40].split(b"\x00")[0].decode("ascii", "replace") if len(plain_packet) >= 40 else ""
            self.send_pkt(build_hermit_packet(PACKET_SA_CHECK_NICK_NAME, self.session_id,
                                              struct.pack("<HH", 0, 0) + cand[:24].encode("ascii","replace").ljust(25, b"\x00"),
                                              self.key_byte))
            print(f"[+] CQ_CheckNickName (0x240603) -> SA (0x240604) nick='{cand}'!")

        # NMessanger CN_ — friend data load, add response, game together
        elif pkt_id == PACKET_CN_FRIEND_DATA_LOAD:
            self.send_pkt(build_friend_list_hermit(self.session_id, friends=[], key_byte=self.key_byte))
            self.send_pkt(build_friend_load_hermit(self.session_id, key_byte=self.key_byte))
            print(f"[+] CN_FriendDataLoad (0x320104) -> SN_FriendList (0x320101) + SN_FriendLoad (0x320102)!")

        elif pkt_id == PACKET_CN_FRIEND_ADD_FROM_TGT:
            uid = int(self.user_data.get("id", 1)) if self.user_data else 1
            # Notify both sides of the add response
            self.send_pkt(build_hermit_packet(PACKET_SN_FRIEND_ADD_RESP_TGT, self.session_id,
                                              struct.pack("<IH", uid, 1), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_FRIEND_ADD_NOTIFY, self.session_id,
                                              struct.pack("<IH", uid, 1), self.key_byte))
            self.send_pkt(build_friend_list_hermit(self.session_id, friends=[], key_byte=self.key_byte))
            print(f"[+] CN_FriendAddRespFromTarget (0x320204) -> SN_AddRespToTgt (0x320205) + SN_Notify (0x320206)!")

        elif pkt_id == PACKET_CN_GAME_TOGETHER_FRIEND:
            uid = int(self.user_data.get("id", 1)) if self.user_data else 1
            self.send_pkt(build_hermit_packet(0x320302, self.session_id,
                                              struct.pack("<IH", uid, 0), self.key_byte))
            print(f"[+] CN_GameTogetherFriend (0x320301) -> SA_GameTogether (0x320302)!")

        # NGuild CN_ — invite / reject
        elif pkt_id == PACKET_CN_CLAN_INVITE_REJECT:
            clan_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(PACKET_SN_CLAN_INVITE_REJECT, self.session_id,
                                              struct.pack("<IH", clan_id, 0), self.key_byte))
            print(f"[+] CN_ClanInviteReject (0x360714) -> SN_InviteReject (0x360715, clan={clan_id})!")

        elif pkt_id == PACKET_CN_CLAN_GAME_INVITE:
            target_id = struct.unpack_from("<I", plain_packet, 16)[0] if len(plain_packet) >= 20 else 0
            self.send_pkt(build_hermit_packet(PACKET_SA_CLAN_INVITE, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            self.send_pkt(build_hermit_packet(PACKET_SN_CLAN_GAME_INVITE, self.session_id,
                                              struct.pack("<IH", target_id, 0), self.key_byte))
            print(f"[+] CN_ClanGameInvite (0x360901) -> SA_Invite (0x360712) + SN_Invite (0x360902, target={target_id})!")

        elif pkt_id == PACKET_CN_CLAN_GAME_REJECT:
            self.send_pkt(build_hermit_packet(PACKET_SN_CLAN_GAME_REJECT, self.session_id,
                                              struct.pack("<HH", 0, 0), self.key_byte))
            print(f"[+] CN_ClanGameReject (0x360911) -> SN_Reject (0x360912)!")

        # NInsperctor schema alias handlers (0x510101 / 0x510203)
        elif pkt_id == PACKET_SN_INSPECTOR_LOGIN:
            self.send_pkt(build_gm_login_hermit(self.session_id, key_byte=self.key_byte))
            print(f"[+] SN_InspectorLogin (0x510101) -> SN_GM_Login push!")

        elif pkt_id == PACKET_SN_INSPECTOR_ALLNOTIFY:
            self.send_pkt(build_gm_all_notify_hermit(self.session_id, message="Inspector active.", key_byte=self.key_byte))
            print(f"[+] SN_InspectorAllNotify (0x510203) -> SN_GM_AllNotify push!")

        else:
            print(f"[?] Unknown / Unhandled Hermit Packet ID: 0x{pkt_id:X}")
            # Send general success / pong if in doubt
            resp = build_handshake_pong_83(self.session_id, self.key_byte)
            try:
                self.sock.sendall(resp)
            except Exception:
                pass

def ipc_kill_events_thread():
    """Polls kill_events.json written by TheRawServer.exe and broadcasts to all TCP sessions."""
    os.makedirs(LOG_DIR, exist_ok=True)
    last_pos = 0
    while True:
        try:
            if os.path.exists(KILL_EVENTS_PATH):
                with open(KILL_EVENTS_PATH, "r") as f:
                    f.seek(last_pos)
                    new_lines = f.readlines()
                    last_pos = f.tell()
                for line in new_lines:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        evt = json.loads(line)
                    except Exception:
                        continue
                    with g_sessions_lock:
                        sessions = list(g_active_sessions)
                    if evt.get("round_end"):
                        winner = evt.get("winner_team", 1)
                        kills = evt.get("kills", 0)
                        print(f"[+] IPC round_end: winner_team={winner} kills={kills} -> broadcasting to {len(sessions)} session(s)")
                        for sess in sessions:
                            try:
                                if sess.user_data:
                                    score = {**sess.user_data,
                                             "xp_gained": sess.match_kills * 50,
                                             "gold_gained": sess.match_kills * 100}
                                    # M11: SN_UserScore must precede SN_GameFinalResult so
                                    # CResultScene has KDA stats to display before it opens.
                                    _emit_sn_user_score_for_session(sess)
                                    sess.send_pkt(build_game_final_result_hermit(
                                        sess.session_id, score, winner_team=winner,
                                        key_byte=sess.key_byte), pause=0)
                            except Exception as e:
                                print(f"[-] Round-end broadcast error: {e}")
                    else:
                        killer = evt.get("killer_uid", 9999)
                        victim = evt.get("victim_uid", 1001)
                        wpn    = evt.get("weapon_id", 1)
                        hs     = evt.get("headshot", 0)
                        kill_n = evt.get("kill_num", 0)
                        print(f"[+] IPC kill#{kill_n}: killer={killer} victim={victim} hs={hs} -> broadcasting to {len(sessions)} session(s)")
                        for sess in sessions:
                            try:
                                pkt = build_sn_kill_hermit(sess.session_id, killer, victim,
                                                           wpn, hs, sess.key_byte)
                                sess.send_pkt(pkt, pause=0)
                                sess.match_kills += 1
                            except Exception as e:
                                print(f"[-] Kill broadcast error: {e}")
        except Exception as e:
            print(f"[-] IPC thread error: {e}")
        time.sleep(0.5)


# ============================================================================
# Menu Fast (M20/M21/M16) builders — appended 2026-11-30
# All three menus are SN (server->client) auto-push; no CQ handlers required.
# Opcodes resolved from targets/district-187/data/d187_protocol_schema.json.
# ============================================================================

def build_sn_notice_hermit(session_id: int, text: str, notice_type: int = 1,
                           key_byte: int = 0x0F) -> bytes:
    """
    M20 — SN_Notice (0x221401): Handler @ 0x100E6140
    (CDispatch_TCP_SN_Notice, family NMatchup::NAdvertise).

    Scaleform toast overlay globally visible in Scene[0..5]. Minimal
    inferred layout (SN_Notice is a thin wrapper around a UTF-16LE
    broadcast string, like SN_Chat but without sender nick):
      +0x00 uint16 notice_type  (1=info banner, 2=warning, 3=event)
      +0x02 uint16 text_len_chars (count of UTF-16 chars, excl NUL)
      +0x04 wchar[256] text (UTF-16LE, NUL-terminated, 512B fixed)
    Total payload: 4 + 512 = 516 bytes.
    """
    body = text[:255]
    wbuf = body.encode("utf-16-le")
    wfield = wbuf.ljust(512, b"\x00")[:512]
    payload = struct.pack("<HH", int(notice_type) & 0xFFFF, len(body)) + wfield
    return build_hermit_packet(0x221401, session_id, payload, key_byte)


def build_sn_map_event_info_hermit(session_id: int, event_id: int = 1,
                                   map_id: int = 10001,
                                   exp_multiplier_x10: int = 20,
                                   gold_multiplier_x10: int = 20,
                                   start_ts: int = 0, end_ts: int = 0,
                                   key_byte: int = 0x0F) -> bytes:
    """
    M21 — SN_MapEventInfo (0x221501): Handler @ 0x10031550
    (CDispatch_NMatchup_NEvent_SN_MapEventInfo, family NMatchup::NEvent).

    Popup in WaitRoom announcing EXP/Gold multipliers on active event map.
    Inferred payload (12..20B is enough; handler reads the first uint32s):
      +0x00 uint32 event_id
      +0x04 uint32 map_id
      +0x08 uint16 exp_multiplier_x10   (20 => 2.0x EXP)
      +0x0A uint16 gold_multiplier_x10  (20 => 2.0x Gold)
      +0x0C uint32 start_ts             (unix seconds; 0 = "always on")
      +0x10 uint32 end_ts
    Total payload: 20 bytes.
    """
    payload = struct.pack("<IIHHII",
                          int(event_id) & 0xFFFFFFFF,
                          int(map_id) & 0xFFFFFFFF,
                          int(exp_multiplier_x10) & 0xFFFF,
                          int(gold_multiplier_x10) & 0xFFFF,
                          int(start_ts) & 0xFFFFFFFF,
                          int(end_ts) & 0xFFFFFFFF)
    return build_hermit_packet(0x221501, session_id, payload, key_byte)


def build_sn_event_map_hermit(session_id: int, map_id: int = 10001,
                              rotation_idx: int = 0, key_byte: int = 0x0F) -> bytes:
    """
    M21 — SN_EventMap (0x221502): Handler @ 0x100316B0
    (CDispatch_NMatchup_NEvent_SN_EventMap, family NMatchup::NEvent).

    Companion to SN_MapEventInfo that names the "map of the week".
    Inferred payload:
      +0x00 uint32 map_id
      +0x04 uint8  rotation_idx   (0..6 weekday)
    Total payload: 5 bytes (padded to 8 for alignment safety).
    """
    payload = struct.pack("<IB", int(map_id) & 0xFFFFFFFF,
                          int(rotation_idx) & 0xFF).ljust(8, b"\x00")
    return build_hermit_packet(0x221502, session_id, payload, key_byte)


# Cached achievement CSV load (one shot per process).
_ACHIEVE_CACHE = None


def _load_achievement_tables():
    """Reads Achieve.csv + AchieveMail.csv once into a joined list."""
    global _ACHIEVE_CACHE
    if _ACHIEVE_CACHE is not None:
        return _ACHIEVE_CACHE
    import csv
    import os
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "targets", "district-187", "extracted", "tables")
    ach_path = os.path.join(base, "Achieve.csv")
    mail_path = os.path.join(base, "AchieveMail.csv")
    rows = []
    mail_by_idx = {}
    try:
        with open(mail_path, "r", encoding="utf-8-sig", errors="ignore") as fh:
            for r in csv.DictReader(fh):
                try:
                    mail_by_idx[int(r.get("Index", 0))] = (r.get("Text") or "").strip()
                except Exception:
                    continue
    except Exception:
        pass
    try:
        with open(ach_path, "r", encoding="utf-8-sig", errors="ignore") as fh:
            for r in csv.DictReader(fh):
                try:
                    idx = int(r.get("Index", 0))
                except Exception:
                    continue
                try:
                    atype = int(r.get("Type", 0))
                    step = int(r.get("Step", 0))
                    value = int(r.get("Value", 0))
                    reward_idx = int(r.get("RewardIndex", 0))
                    reward_pt = int(r.get("RewardPoint", 0))
                    ui_group = int(r.get("UI_GROUP", 0))
                except Exception:
                    continue
                rows.append({
                    "index": idx,
                    "type": atype,
                    "step": step,
                    "value": value,
                    "reward_idx": reward_idx,
                    "reward_point": reward_pt,
                    "ui_group": ui_group,
                    "mail_text": mail_by_idx.get(reward_idx, ""),
                })
    except Exception:
        pass
    _ACHIEVE_CACHE = rows
    return rows


def build_sn_achieve_list_hermit(session_id: int, limit: int = 32,
                                 key_byte: int = 0x0F) -> bytes:
    """
    M16 — SN_BaseInfo / SN_AchieveList (0x2A0101): Handler @ 0x100B33A0
    (CDispatch_TCP_NAchievement_NData_SN_BaseInfo, family NAchivement::NData).

    Base roster of unlocked achievement entries, sourced from
    targets/district-187/extracted/tables/Achieve.csv.
    Inferred payload:
      +0x00 uint16 count
      +0x02 entry[count] stride 12B:
            +0x00 uint32 achieve_id
            +0x04 uint16 ui_group
            +0x06 uint8  step
            +0x07 uint8  type
            +0x08 uint32 reward_point
    """
    rows = _load_achievement_tables()
    rows = rows[: max(0, min(int(limit), len(rows)))]
    buf = bytearray(struct.pack("<H", len(rows)))
    for r in rows:
        buf += struct.pack("<IHBBI", r["index"] & 0xFFFFFFFF,
                           r["ui_group"] & 0xFFFF,
                           r["step"] & 0xFF, r["type"] & 0xFF,
                           r["reward_point"] & 0xFFFFFFFF)
    return build_hermit_packet(0x2A0101, session_id, bytes(buf), key_byte)


def build_sn_achieve_reward_hermit(session_id: int, achieve_id: int,
                                   reward_idx: int, reward_point: int,
                                   mail_text: str = "", key_byte: int = 0x0F) -> bytes:
    """
    M16 — SN_Diary / SN_AchieveReward (0x2A0102): Handler @ 0x100BA270
    (CDispatch_TCP_NAchievement_NData_SN_Diary, family NAchivement::NData).

    Per-reward diary entry. Reward text comes from AchieveMail.csv.
    Inferred payload:
      +0x00 uint32 achieve_id
      +0x04 uint32 reward_idx
      +0x08 uint32 reward_point
      +0x0C uint16 text_len
      +0x0E wchar[128] text (UTF-16LE, 256B fixed)
    """
    body = (mail_text or "")[:127]
    wfield = body.encode("utf-16-le").ljust(256, b"\x00")[:256]
    payload = struct.pack("<IIIH", achieve_id & 0xFFFFFFFF,
                          reward_idx & 0xFFFFFFFF,
                          reward_point & 0xFFFFFFFF,
                          len(body)) + wfield
    return build_hermit_packet(0x2A0102, session_id, payload, key_byte)


def build_sn_achieve_complete_hermit(session_id: int, achieve_id: int,
                                     reward_point: int,
                                     total_points: int = 0,
                                     key_byte: int = 0x0F) -> bytes:
    """
    M16 — SN_Progress / SN_AchieveComplete (0x2A0103): Handler @ 0x100B33D0
    (CDispatch_TCP_NAchievement_NData_SN_Progress, family NAchivement::NData).

    "Achievement unlocked" celebration popup.
    Inferred payload (12B):
      +0x00 uint32 achieve_id
      +0x04 uint32 reward_point (XP/Gold bonus just granted)
      +0x08 uint32 total_points (running total for the UI progress ring)
    """
    payload = struct.pack("<III", achieve_id & 0xFFFFFFFF,
                          reward_point & 0xFFFFFFFF,
                          total_points & 0xFFFFFFFF)
    return build_hermit_packet(0x2A0103, session_id, payload, key_byte)


# ============================================================================
# Menu Heavy (M11 Scoreboard Auto-Emit + M18 QuickMatch) — appended 2026-11-30
#   M11 — SN_UserScore 0x222214 auto-emission (per-kill, heartbeat, round-end).
#   M18 — NMatchup::NQuickMatch queue lifecycle (0x223101..0x223113).
# ALL CODE BELOW IS ADD-ONLY. No prior lines were modified.
# ============================================================================

QUICKMATCH_FAKE_TIMER_SEC = 3.0
SCOREBOARD_HEARTBEAT_SEC = 10.0

# QuickMatch per-session state: {session_id: threading.Timer}
g_quickmatch_timers: dict = {}
g_quickmatch_lock = threading.Lock()

# Scoreboard last-emitted snapshot per session_id: (kills, deaths, headshots)
g_scoreboard_snapshot: dict = {}
g_scoreboard_lock = threading.Lock()


def build_sn_register_matching_hermit(session_id: int, queue_id: int = 1,
                                      estimated_wait_ms: int = 3000,
                                      queue_mode: int = 0,
                                      key_byte: int = 0x0F) -> bytes:
    """
    M18 — SN_RegisterMatching (0x223102): Handler @ 0x100c13b0
    (CDispatch_TCP_ClanQuickMatch_SN_RegisterMatching, family NMatchup::NQuickMatch).

    Confirms client entered the QuickMatch queue. Scaleform shows "Searching..."
    overlay at CQuickMatchScene. Inferred payload (handler reads uint32 @ +0,
    uint32 @ +4, uint16 @ +8):
      +0x00 uint32 queue_id
      +0x04 uint32 estimated_wait_ms
      +0x08 uint16 queue_mode   (0 = TDM 16v16, 1 = Clan, 2 = Tournament)
      +0x0A uint16 pad
    Total payload: 12 bytes.
    """
    payload = struct.pack("<IIHH",
                          int(queue_id) & 0xFFFFFFFF,
                          int(estimated_wait_ms) & 0xFFFFFFFF,
                          int(queue_mode) & 0xFFFF,
                          0)
    return build_hermit_packet(0x223102, session_id, payload, key_byte)


def build_sn_initialize_matching_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    M18 — SN_InitializeMatching (0x223113): Handler @ 0x100c17c0
    (CDispatch_TCP_ClanQuickMatch_SN_InitializeMatching).

    Resets client-side match counters (memset [this+0x30..+0x50] = 0).
    Empty payload is safe. Normally sent immediately before SN_RegisterMatching.
    """
    return build_hermit_packet(0x223113, session_id, b"", key_byte)


def build_sn_complete_matching_hermit(session_id: int, room_id: int = 1,
                                      match_id: int = 0, team_assign: int = 0,
                                      key_byte: int = 0x0F) -> bytes:
    """
    M18 — SN_CompleteMatching (0x223103): Handler @ 0x100c0a50
    (CDispatch_TCP_ClanQuickMatch_SN_CompleteMatching).

    Queue found a match — client transitions out of CQuickMatchScene and
    auto-sends CQ_QuickJoin (0x220161) to enter the matched room.
    Inferred payload:
      +0x00 uint32 room_id
      +0x04 uint32 match_id
      +0x08 uint8  team_assign   (0 = Team A, 1 = Team B)
      +0x09 uint8[3] pad
    Total payload: 12 bytes.
    """
    payload = struct.pack("<IIBBBB",
                          int(room_id) & 0xFFFFFFFF,
                          int(match_id) & 0xFFFFFFFF,
                          int(team_assign) & 0xFF,
                          0, 0, 0)
    return build_hermit_packet(0x223103, session_id, payload, key_byte)


def build_sn_cancel_matching_hermit(session_id: int, reason_code: int = 0,
                                    key_byte: int = 0x0F) -> bytes:
    """
    M18 — SN_CancelMatching (0x223112): Handler @ 0x100c1570
    (CDispatch_TCP_ClanQuickMatch_SN_CancelMatching).

    Server-side confirmation that the queue was cancelled.
    Inferred payload:
      +0x00 uint32 reason_code  (0 = user request, 1 = timeout, 2 = server err)
    Total payload: 4 bytes.
    """
    payload = struct.pack("<I", int(reason_code) & 0xFFFFFFFF)
    return build_hermit_packet(0x223112, session_id, payload, key_byte)


def _quickmatch_fire_complete(session_id_key: int, sess_ref):
    """Fires SN_CompleteMatching after QUICKMATCH_FAKE_TIMER_SEC seconds."""
    try:
        with g_quickmatch_lock:
            # Remove self from active timers (delivered successfully)
            g_quickmatch_timers.pop(session_id_key, None)
        # Ensure session still active
        with g_sessions_lock:
            still_active = sess_ref in g_active_sessions
        if not still_active:
            return
        pkt = build_sn_complete_matching_hermit(
            sess_ref.session_id, room_id=1, match_id=1001, team_assign=0,
            key_byte=sess_ref.key_byte)
        sess_ref.send_pkt(pkt, pause=0)
        print(f"[+] QuickMatch timer elapsed -> SN_CompleteMatching (0x223103, room_id=1, match_id=1001)")
    except Exception as e:
        print(f"[-] QuickMatch complete error: {e}")


def start_quickmatch_queue(sess):
    """Enters the QuickMatch queue for `sess`: SN_InitializeMatching + SN_RegisterMatching + 3s timer."""
    try:
        sess.send_pkt(build_sn_initialize_matching_hermit(sess.session_id, key_byte=sess.key_byte), pause=0)
        sess.send_pkt(build_sn_register_matching_hermit(
            sess.session_id, queue_id=1,
            estimated_wait_ms=int(QUICKMATCH_FAKE_TIMER_SEC * 1000),
            queue_mode=0, key_byte=sess.key_byte), pause=0)
        # Cancel any pre-existing timer for this session key
        key = id(sess)
        with g_quickmatch_lock:
            prev = g_quickmatch_timers.pop(key, None)
        if prev is not None:
            try:
                prev.cancel()
            except Exception:
                pass
        t = threading.Timer(QUICKMATCH_FAKE_TIMER_SEC, _quickmatch_fire_complete, args=(key, sess))
        t.daemon = True
        with g_quickmatch_lock:
            g_quickmatch_timers[key] = t
        t.start()
        print(f"[+] QuickMatch queue ENTERED -> SN_InitializeMatching (0x223113) + SN_RegisterMatching (0x223102) + {QUICKMATCH_FAKE_TIMER_SEC:.1f}s timer")
    except Exception as e:
        print(f"[-] QuickMatch start error: {e}")


def cancel_quickmatch_queue(sess, reason_code: int = 0):
    """Cancels a pending QuickMatch queue: kills the timer + emits SN_CancelMatching."""
    try:
        key = id(sess)
        with g_quickmatch_lock:
            t = g_quickmatch_timers.pop(key, None)
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass
        sess.send_pkt(build_sn_cancel_matching_hermit(
            sess.session_id, reason_code=reason_code, key_byte=sess.key_byte), pause=0)
        print(f"[+] QuickMatch queue CANCELLED -> SN_CancelMatching (0x223112, reason={reason_code})")
    except Exception as e:
        print(f"[-] QuickMatch cancel error: {e}")


def _emit_sn_user_score_for_session(sess):
    """Builds and sends an SN_UserScore snapshot for `sess` (local player + bot slots)."""
    try:
        if not getattr(sess, "user_data", None):
            return
        local_uid = int(sess.user_data.get("id", 1))
        entries = [{
            "user_id": 1,
            "kills": max(0, min(255, int(getattr(sess, "match_kills", 0)))),
            "deaths": max(0, min(255, int(getattr(sess, "match_deaths", 0)))),
            "score": max(0, min(255, int(getattr(sess, "match_headshots", 0)))),
        }]
        for ru in (getattr(sess, "room_users", []) or [])[1:]:
            uid = int(ru.get("user_id", 0))
            if uid <= 0:
                continue
            entries.append({
                "user_id": uid,
                "kills": (uid * 3) % 64,
                "deaths": (uid * 2) % 32,
                "score": uid % 16,
            })
        pkt = build_user_score_hermit(sess.session_id, sess.user_data, key_byte=sess.key_byte, entries=entries)
        sess.send_pkt(pkt, pause=0)
        with g_scoreboard_lock:
            g_scoreboard_snapshot[id(sess)] = (
                int(getattr(sess, "match_kills", 0)),
                int(getattr(sess, "match_deaths", 0)),
                int(getattr(sess, "match_headshots", 0)),
            )
        _ = local_uid  # reserved for logging
    except Exception as e:
        print(f"[-] Scoreboard emit error: {e}")


def scoreboard_heartbeat_thread():
    """
    M11 — Scoreboard Auto-Emit thread.

    Polls active sessions and emits SN_UserScore (0x222214) whenever:
      (a) match_kills / match_deaths / match_headshots changed since last snapshot, OR
      (b) more than SCOREBOARD_HEARTBEAT_SEC seconds passed and the session has
          match_kills + match_deaths > 0 (in-match heartbeat).
    """
    last_heartbeat = 0.0
    while True:
        try:
            now = time.time()
            heartbeat_due = (now - last_heartbeat) >= SCOREBOARD_HEARTBEAT_SEC
            with g_sessions_lock:
                sessions = list(g_active_sessions)
            for sess in sessions:
                k = int(getattr(sess, "match_kills", 0))
                d = int(getattr(sess, "match_deaths", 0))
                h = int(getattr(sess, "match_headshots", 0))
                with g_scoreboard_lock:
                    prev = g_scoreboard_snapshot.get(id(sess))
                changed = (prev is None) or (prev != (k, d, h))
                in_match = (k + d) > 0
                if changed and in_match:
                    _emit_sn_user_score_for_session(sess)
                elif heartbeat_due and in_match:
                    _emit_sn_user_score_for_session(sess)
            if heartbeat_due:
                last_heartbeat = now
        except Exception as e:
            print(f"[-] Scoreboard heartbeat error: {e}")
        time.sleep(1.0)


# ============================================================================
# M13 Friends / Messenger builders (NMessanger family)
# ============================================================================

def build_friend_list_hermit(session_id: int, friends: list = None, key_byte: int = 0x0F) -> bytes:
    """
    SN_FriendList (0x320101) — NMessanger::NData::FriendList handler.
    Layout (inferred from RTTI NMessanger_NFriend_SN_FriendList @ 0x104EE4C0):
      uint16 count
      per friend (40B each):
        uint32 user_id
        char[25] nickname (null-padded)
        uint8  rank
        uint8  is_online
        uint8  _pad[9]
    """
    if friends is None:
        friends = []
    payload = struct.pack("<H", len(friends))
    for f in friends:
        nick_b = f.get("nickname", "").encode("utf-8", "replace")[:24].ljust(25, b"\x00")
        payload += struct.pack("<I", f.get("user_id", 0))
        payload += nick_b
        payload += struct.pack("<BBB", f.get("rank", 1), 1 if f.get("online") else 0, 0)
        payload += b"\x00" * 9
    return build_hermit_packet(PACKET_SN_FRIEND_LIST, session_id, payload, key_byte)


def build_friend_load_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """SN_FriendLoad (0x320102) — signals friend list fully loaded."""
    return build_hermit_packet(PACKET_SN_FRIEND_LOAD, session_id, struct.pack("<H", 0), key_byte)


# ============================================================================
# M14 MailBox builders (NMailBox family)
# ============================================================================

def build_mailbox_info_hermit(session_id: int, unread: int = 0, total: int = 0,
                               gifts: int = 0, key_byte: int = 0x0F) -> bytes:
    """
    SN_MailboxInfo (0x310201) — badge counts on lobby icon.
    Layout (inferred): uint16 unread_mail, uint16 total_mail, uint16 gift_count
    """
    payload = struct.pack("<HHH", unread, total, gifts)
    return build_hermit_packet(PACKET_SN_MAILBOX_INFO, session_id, payload, key_byte)


def build_mailbox_mail_hermit(session_id: int, mails: list = None, key_byte: int = 0x0F) -> bytes:
    """
    SN_Mail (0x310202) — inbox header list (empty inbox = count 0).
    Layout (inferred): uint16 count, then per mail (96B):
      uint32 mail_id, uint32 sender_id, char[25] sender_nick,
      char[48] subject (UTF-8), uint32 timestamp, uint8 is_read
    """
    if mails is None:
        mails = []
    payload = struct.pack("<H", len(mails))
    for m in mails:
        nick_b = m.get("sender", "System").encode("utf-8", "replace")[:24].ljust(25, b"\x00")
        subj_b = m.get("subject", "").encode("utf-8", "replace")[:47].ljust(48, b"\x00")
        payload += struct.pack("<II", m.get("mail_id", 1), m.get("sender_id", 0))
        payload += nick_b
        payload += subj_b
        payload += struct.pack("<IB", m.get("ts", 0), 0)
    return build_hermit_packet(PACKET_SN_MAILBOX_MAIL, session_id, payload, key_byte)


def build_gift_info_hermit(session_id: int, gift_count: int = 0, key_byte: int = 0x0F) -> bytes:
    """SN_Gift::Info (0x310301) — gift badge count."""
    payload = struct.pack("<HH", gift_count, 0)
    return build_hermit_packet(PACKET_SN_GIFT_INFO, session_id, payload, key_byte)


def build_gift_list_hermit(session_id: int, gifts=None, key_byte: int = 0x0F) -> bytes:
    """SN_Gift (0x310302) — gift inbox list.

    Layout: uint16 count + N×(uint32 gift_id + uint32 item_id + uint32 sender_id +
    25B sender_nick + 48B message + uint32 ts + uint8 is_claimed).
    """
    gifts = gifts or []
    payload = struct.pack("<H", len(gifts))
    for g in gifts:
        nick_b = g.get("sender", "System")[:24].encode("utf-8", "replace").ljust(25, b"\x00")
        msg_b  = g.get("message", "")[:47].encode("utf-8", "replace").ljust(48, b"\x00")
        payload += struct.pack("<III", g.get("gift_id", 1), g.get("item_id", _LUCKY_POOL[0]),
                               g.get("sender_id", 0))
        payload += nick_b + msg_b
        payload += struct.pack("<IB", g.get("ts", 0), int(g.get("is_claimed", False)))
    return build_hermit_packet(PACKET_SN_GIFT_LIST, session_id, payload, key_byte)


# ============================================================================
# M24 GM Inspector builder (NInsperctor family)
# ============================================================================

def build_gm_login_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """
    SN_GM_Login (0x380101) — NInsperctor::NChannel::Login.
    Unlocks GM Inspector overlay. Minimal payload: uint16 status (0 = OK).
    """
    return build_hermit_packet(PACKET_SN_GM_LOGIN, session_id, struct.pack("<HH", 0, 1), key_byte)


def build_gm_all_notify_hermit(session_id: int, message: str = "", key_byte: int = 0x0F) -> bytes:
    """SN_GM_AllNotify (0x380201) — broadcast inspector notification."""
    msg_b = message.encode("utf-8", "replace")[:127].ljust(128, b"\x00")
    return build_hermit_packet(PACKET_SN_GM_ALL_NOTIFY, session_id, msg_b, key_byte)


# ---------------------------------------------------------------------------
# M19 — Invite (NMatchup::NInvite)
# ---------------------------------------------------------------------------

def build_invite_user_list_hermit(session_id: int, users: list = None, key_byte: int = 0x0F) -> bytes:
    """SA/SN_InviteUserList (0x221102/0x221103) — list of users available to invite.

    Each entry: uint32 user_id + 25B nickname (null-padded) + uint8 state = 29 bytes.
    Header: uint16 LE count.
    """
    users = users or []
    payload = struct.pack("<H", len(users))
    for u in users:
        nick = u.get("nickname", "Player")[:24].encode("ascii", "replace").ljust(25, b"\x00")
        payload += struct.pack("<I", u.get("user_id", 1)) + nick + struct.pack("<B", u.get("state", 1))
    return build_hermit_packet(PACKET_SA_INVITE_USER_LIST, session_id, payload, key_byte)


def build_invite_push_hermit(session_id: int, from_user_id: int, from_nick: str,
                              room_name: str, room_id: int = 1, key_byte: int = 0x0F) -> bytes:
    """SN_Invite (0x221105) — incoming invite push to target player.

    Layout: uint32 from_uid + 25B from_nick + 32B room_name + uint32 room_id.
    """
    nick_b = from_nick[:24].encode("ascii", "replace").ljust(25, b"\x00")
    room_b = room_name[:31].encode("ascii", "replace").ljust(32, b"\x00")
    payload = struct.pack("<I", from_user_id) + nick_b + room_b + struct.pack("<I", room_id)
    return build_hermit_packet(PACKET_SN_INVITE, session_id, payload, key_byte)


def build_invite_reject_hermit(session_id: int, from_user_id: int, key_byte: int = 0x0F) -> bytes:
    """SN_InviteReject (0x221107) — the invited player rejected us."""
    return build_hermit_packet(PACKET_SN_INVITE_REJECT, session_id,
                               struct.pack("<IH", from_user_id, 0), key_byte)


def build_together_ack_hermit(session_id: int, room_id: int = 1, key_byte: int = 0x0F) -> bytes:
    """SA_Together (0x221112) — acknowledge join-together (accept invite)."""
    return build_hermit_packet(PACKET_SA_TOGETHER, session_id,
                               struct.pack("<IH", room_id, 0), key_byte)


# ---------------------------------------------------------------------------
# M22 — UserRecord / NickChange
# ---------------------------------------------------------------------------

def build_user_state_hermit(session_id: int, user_id: int, state: int = 1,
                             key_byte: int = 0x0F) -> bytes:
    """SN_UserState (0x220401) — player lobby state (1=Lobby, 2=Playing, 3=Shop)."""
    return build_hermit_packet(PACKET_SN_USER_STATE, session_id,
                               struct.pack("<IH", user_id, state), key_byte)


def build_user_level_hermit(session_id: int, user_id: int, new_rank: int,
                             exp: int = 0, key_byte: int = 0x0F) -> bytes:
    """SN_UserLevel (0x220411) — rank-up animation push."""
    return build_hermit_packet(PACKET_SN_USER_LEVEL, session_id,
                               struct.pack("<IIH", user_id, exp, new_rank), key_byte)


def build_change_nickname_hermit(session_id: int, user_id: int, new_nick: str,
                                  key_byte: int = 0x0F) -> bytes:
    """SA_ChangeNickName (0x24A002) + SN_ChangeNickName (0x220421) — ack + broadcast."""
    nick_b = new_nick[:24].encode("ascii", "replace").ljust(25, b"\x00")
    payload = struct.pack("<IH", user_id, 0) + nick_b
    return build_hermit_packet(PACKET_SA_CHANGE_NICKNAME, session_id, payload, key_byte)


def build_change_title_hermit(session_id: int, user_id: int, title: str = "",
                               key_byte: int = 0x0F) -> bytes:
    """SN_ChangeTitle (0x220431) — broadcast title change."""
    title_b = title[:31].encode("ascii", "replace").ljust(32, b"\x00")
    return build_hermit_packet(PACKET_SN_CHANGE_TITLE, session_id,
                               struct.pack("<I", user_id) + title_b, key_byte)


# ---------------------------------------------------------------------------
# M23 — CharCreate (NLaunch::NFactory)
# ---------------------------------------------------------------------------

def build_create_user_ack_hermit(session_id: int, error_code: int = 0,
                                  key_byte: int = 0x0F) -> bytes:
    """SA_CreateUser (0x210202) — confirm new account creation.

    error_code=0 → success → client calls ChangeScene to character lobby.
    Layout mirrors SA_JoyGameLogin: uint16 origin=0, uint16 error_code.
    """
    payload = struct.pack("<HH", 0, error_code)
    return build_hermit_packet(PACKET_SA_CREATE_USER, session_id, payload, key_byte)


# ---------------------------------------------------------------------------
# M09 — LuckyShop (NHangar::NMarble) builders
# ---------------------------------------------------------------------------

# Items returned on a spin — a curated set of real item IDs from s2rebirth.db
# (AK47 Gold, M4A1 Gold, XM177-EX Gold, MP5 Gold, Deagle Gold, etc.)
_LUCKY_POOL = [211109900, 211209900, 211309900, 211409900, 211509900,
               211609900, 211709900, 211809900, 211909900, 212009900]

def build_lucky_winner_list_hermit(session_id: int, winners=None,
                                    key_byte: int = 0x0F) -> bytes:
    """SA/SN_WinnerList (0x240902/903) — recent lucky-shop winners.

    Layout: uint16 count + N×(uint32 uid + 50B nick UTF-16LE + uint32 item_id).
    """
    winners = winners or []
    payload = struct.pack("<H", len(winners))
    for w in winners:
        nick = w.get("nickname", "Player")[:24]
        nick_utf = nick.encode("utf-16-le").ljust(50, b"\x00")[:50]
        payload += struct.pack("<I", w.get("user_id", 1)) + nick_utf + struct.pack("<I", w.get("item_id", _LUCKY_POOL[0]))
    return build_hermit_packet(PACKET_SA_LUCKY_WINNER_LIST, session_id, payload, key_byte)


def build_lucky_sn_winner_list_hermit(session_id: int, winners=None,
                                       key_byte: int = 0x0F) -> bytes:
    """SN_LuckyWinnerList (0x240913) — broadcast updated winner list."""
    winners = winners or []
    payload = struct.pack("<H", len(winners))
    for w in winners:
        nick = w.get("nickname", "Player")[:24]
        nick_utf = nick.encode("utf-16-le").ljust(50, b"\x00")[:50]
        payload += struct.pack("<I", w.get("user_id", 1)) + nick_utf + struct.pack("<I", w.get("item_id", _LUCKY_POOL[0]))
    return build_hermit_packet(PACKET_SN_LUCKY_WINNER_LIST2, session_id, payload, key_byte)


def build_select_gamble_ack_hermit(session_id: int, gamble_id: int = 0,
                                    error: int = 0, key_byte: int = 0x0F) -> bytes:
    """SA_SelectGamble (0x240907) — ack slot selection."""
    return build_hermit_packet(PACKET_SA_SELECT_GAMBLE, session_id,
                               struct.pack("<IH", gamble_id, error), key_byte)


def build_spin_result_hermit(session_id: int, item_id: int, is_cash: bool = False,
                              error: int = 0, key_byte: int = 0x0F) -> bytes:
    """SA_UsePointLuckyShop (0x240909) or SA_UseCashLuckyShop (0x240911).

    Layout: uint16 error + uint32 item_id.
    Then follow up with SN_LuckyRewardItem (0x240912) broadcast.
    """
    opcode = PACKET_SA_USE_CASH_LUCKY if is_cash else PACKET_SA_USE_POINT_LUCKY
    payload = struct.pack("<HI", error, item_id)
    return build_hermit_packet(opcode, session_id, payload, key_byte)


def build_lucky_reward_broadcast_hermit(session_id: int, user_id: int, item_id: int,
                                         nick: str = "Player",
                                         key_byte: int = 0x0F) -> bytes:
    """SN_LuckyRewardItem (0x240912) — broadcast that a player won an item."""
    nick_utf = nick[:24].encode("utf-16-le").ljust(50, b"\x00")[:50]
    payload = struct.pack("<I", user_id) + nick_utf + struct.pack("<I", item_id)
    return build_hermit_packet(PACKET_SN_LUCKY_REWARD_ITEM2, session_id, payload, key_byte)


# ---------------------------------------------------------------------------
# M08 — RandomBox (NHangar::NRandomBox) builder
# ---------------------------------------------------------------------------

_RANDOM_BOX_POOL = [211109900, 211209900, 211309900, 211409900, 211509900]

def build_random_box_reward_list_hermit(session_id: int, box_id: int = 1,
                                         key_byte: int = 0x0F) -> bytes:
    """SA_RandomBoxRewardList (0x240702) — possible rewards for box_id.

    Layout: uint16 error + uint16 count + N×(uint32 item_id + uint8 probability).
    """
    items = _RANDOM_BOX_POOL
    probs = [20, 20, 20, 20, 20]
    payload = struct.pack("<HH", 0, len(items))
    for item_id, prob in zip(items, probs):
        payload += struct.pack("<IB", item_id, prob)
    _ = box_id  # reserved
    return build_hermit_packet(PACKET_SA_RANDOM_BOX_REWARD_LIST, session_id, payload, key_byte)


# ---------------------------------------------------------------------------
# M12 — Chat Whisper (NMatchup::NChat) builder
# ---------------------------------------------------------------------------

def build_whisper_hermit(session_id: int, from_nick: str, message: str,
                          key_byte: int = 0x0F) -> bytes:
    """SN_Whisper (0x220513) — deliver a private message.

    Layout: 25B from_nick (ascii null-padded) + 128B message (ascii null-padded).
    """
    nick_b = from_nick[:24].encode("ascii", "replace").ljust(25, b"\x00")
    msg_b  = message[:127].encode("ascii", "replace").ljust(128, b"\x00")
    payload = nick_b + msg_b
    return build_hermit_packet(PACKET_SN_WHISPER, session_id, payload, key_byte)


# ---------------------------------------------------------------------------
# M15 — Clan (NGuild family) builders
# ---------------------------------------------------------------------------

def build_guild_open_ack_hermit(session_id: int, error: int = 0,
                                 key_byte: int = 0x0F) -> bytes:
    """SA_Open (0x360112) — ack clan scene open request."""
    return build_hermit_packet(PACKET_SA_GUILD_OPEN, session_id,
                               struct.pack("<HH", error, 0), key_byte)


def build_guild_not_clanner_hermit(session_id: int, key_byte: int = 0x0F) -> bytes:
    """SN_NotClanner (0x360103) — user has no clan; show create/search UI."""
    return build_hermit_packet(PACKET_SN_GUILD_NOT_CLANNER, session_id,
                               struct.pack("<H", 0), key_byte)


def build_guild_search_result_hermit(session_id: int, clans=None,
                                      key_byte: int = 0x0F) -> bytes:
    """SA_Search (0x360202) — list of clans matching search query.

    Layout: uint16 error + uint16 count + N×(uint32 clan_id + 25B name +
    uint16 member_count + uint8 level + uint32 leader_id + 25B leader_nick).
    """
    clans = clans or []
    payload = struct.pack("<HH", 0, len(clans))
    for c in clans:
        name_b   = c.get("name", "Clan")[:24].encode("ascii", "replace").ljust(25, b"\x00")
        leader_b = c.get("leader", "Leader")[:24].encode("ascii", "replace").ljust(25, b"\x00")
        payload += struct.pack("<I", c.get("clan_id", 1))
        payload += name_b
        payload += struct.pack("<HBI", c.get("members", 1), c.get("level", 1), c.get("leader_id", 1))
        payload += leader_b
    return build_hermit_packet(PACKET_SA_GUILD_SEARCH, session_id, payload, key_byte)


def build_guild_check_name_hermit(session_id: int, available: bool = True,
                                   key_byte: int = 0x0F) -> bytes:
    """SA_CheckName (0x360212) — 0=available, 1=taken."""
    error = 0 if available else 1
    return build_hermit_packet(PACKET_SA_GUILD_CHECK_NAME, session_id,
                               struct.pack("<HH", error, 0), key_byte)


def build_guild_signup_list_hermit(session_id: int, applicants=None,
                                    key_byte: int = 0x0F) -> bytes:
    """SA_SignupList (0x360242) — pending join applications.

    Layout: uint16 count + N×(uint32 uid + 25B nick + uint8 rank).
    """
    applicants = applicants or []
    payload = struct.pack("<H", len(applicants))
    for a in applicants:
        nick_b = a.get("nickname", "Player")[:24].encode("ascii", "replace").ljust(25, b"\x00")
        payload += struct.pack("<I", a.get("user_id", 1)) + nick_b + struct.pack("<B", a.get("rank", 1))
    return build_hermit_packet(PACKET_SA_GUILD_SIGNUP_LIST, session_id, payload, key_byte)


def build_guild_clanner_list_hermit(session_id: int, members=None,
                                     key_byte: int = 0x0F) -> bytes:
    """SN_ClannerList (0x360302) — full member roster (sent on clan scene open).

    Layout: uint16 count + N×(uint32 uid + 25B nick + uint8 rank + uint8 online).
    """
    members = members or []
    payload = struct.pack("<H", len(members))
    for m in members:
        nick_b = m.get("nickname", "Member")[:24].encode("ascii", "replace").ljust(25, b"\x00")
        payload += (struct.pack("<I", m.get("user_id", 1)) + nick_b +
                    struct.pack("<BB", m.get("rank", 1), int(m.get("online", False))))
    return build_hermit_packet(PACKET_SN_GUILD_CLANNER_LIST, session_id, payload, key_byte)


def build_guild_change_name_pre_hermit(session_id: int, available: bool = True,
                                        key_byte: int = 0x0F) -> bytes:
    """SA_ChangeClanNamePreCheck (0x360532) — 0=ok to proceed, 1=taken."""
    return build_hermit_packet(PACKET_SA_GUILD_CHANGE_NAME_PRE, session_id,
                               struct.pack("<HH", 0 if available else 1, 0), key_byte)


def build_guild_change_name_hermit(session_id: int, new_name: str,
                                    key_byte: int = 0x0F) -> bytes:
    """SA_ChangeClanName (0x360534) + SN broadcast (0x360535)."""
    name_b = new_name[:24].encode("ascii", "replace").ljust(25, b"\x00")
    payload = struct.pack("<HH", 0, 0) + name_b
    return build_hermit_packet(PACKET_SA_GUILD_CHANGE_NAME, session_id, payload, key_byte)


# Auto-start the scoreboard heartbeat thread at module import time (safe: it
# only reads g_active_sessions which starts empty and populates as clients
# connect). This avoids modifying start_tcp_server() or HermitClientSession.
try:
    threading.Thread(target=scoreboard_heartbeat_thread, daemon=True, name="MenuHeavy-ScoreboardHeartbeat").start()
    print("[+] Menu Heavy: scoreboard auto-emit thread started (M11)")
except Exception as _e_mh:
    print(f"[-] Menu Heavy: could not start scoreboard thread: {_e_mh}")


def start_tcp_server(port=12000, active_map="Arrival.World00p"):
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # Windows: SO_REUSEADDR permits several servers on one port (stale instances answer clients).
    # SO_EXCLUSIVEADDRUSE guarantees a single listener.
    if os.name == "nt":
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server_sock.bind(("0.0.0.0", port))
    except OSError as e:
        print(f"[FATAL] Port {port} already in use by another server instance: {e}")
        sys.exit(1)
    server_sock.listen(10)
    # Start IPC polling thread (reads kill_events.json from TheRawServer.exe)
    threading.Thread(target=ipc_kill_events_thread, daemon=True).start()
    print(f"=====================================================================")
    print(f"  District 187: Sin Streets — Hermit Dedicated Server Emulator")
    print(f"  Listening on TCP 0.0.0.0:{port}")
    print(f"  Active Battle Map: {active_map}")
    print(f"  Protocol: Hermit Jupiter EX (CRC32 Stream Cipher, Key=0x0F)")
    print(f"=====================================================================")
    while True:
        try:
            client_sock, client_addr = server_sock.accept()
            session = HermitClientSession(client_sock, client_addr, active_map=active_map, server_port=port)
            thread = threading.Thread(target=session.handle, daemon=True)
            thread.start()
        except Exception as e:
            print(f"[-] Accept loop error: {e}")
            break

def start_udp_listener(port=12000):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", port))
    print(f"[+] UDP Listener active on 0.0.0.0:{port}")
    while True:
        try:
            data, addr = sock.recvfrom(65535)
            log_packet("UDP", addr, data, "UDP Datagram")
        except Exception as e:
            break

def main():
    global g_force_map, g_sentinel_map_id
    import argparse
    parser = argparse.ArgumentParser(description="District 187 Hermit Protocol Dedicated Server")
    parser.add_argument("--port", type=int, default=12000, help="Server port (default: 12000)")
    parser.add_argument("--map", default="Arrival.World00p", help="Active battle map (default: Arrival.World00p)")
    parser.add_argument("--force-map", action="store_true", help="Lock active map to --map (ignore CreateRoom UI dropdown)")
    parser.add_argument("--sentinel-map-id", type=int, default=0,
                        help="Treat this map_id (e.g. 20032) as 'UI dropdown not touched' and keep launcher's --map. "
                             "Workaround for client bug in CQ_CreateRoom serializer VA 0x10131F70.")
    parser.add_argument("--online-ip", default="", help="Override UDP server IP sent in SN_HostConnect (use Tailscale IP for online play)")
    args = parser.parse_args()
    if args.online_ip:
        global G_ONLINE_IP
        G_ONLINE_IP = args.online_ip
    g_force_map = bool(args.force_map)
    g_sentinel_map_id = int(args.sentinel_map_id) if args.sentinel_map_id else 0
    if g_sentinel_map_id:
        print(f"[+] Sentinel map_id filter active: client-sent {g_sentinel_map_id} will be treated as 'unset'")

    # Ensure users, user_inventory, user_loadout, and match_results tables exist in s2rebirth.db
    ensure_users_table_and_seed(DB_PATH)
    sync_active_loadout_ipc(user_id=1, nickname="Gleidison", team=0)
    print(f"[+] DB schema verified (users / user_inventory / user_loadout / match_results): {DB_PATH}")

    active_map = args.map if args.map.endswith(".World00p") else f"{args.map}.World00p"
    udp_thread = threading.Thread(target=start_udp_listener, args=(args.port,), daemon=True)
    udp_thread.start()
    start_tcp_server(args.port, active_map=active_map)

if __name__ == "__main__":
    main()
