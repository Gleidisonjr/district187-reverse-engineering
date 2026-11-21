#!/usr/bin/env python3
"""
District 187: Sin Streets — Live Memory Inspector (TheRaw.exe / GameClient.dll)
Objective : Read key game-state variables from a running TheRaw.exe process using
            ctypes + Windows ReadProcessMemory, with no external dependencies.
Input     : Running TheRaw.exe (auto-detected by process name, or --pid <PID>).
Output    : Human-readable dump of player state, render gates, session state,
            scene index, local user ID, world name, connection state.

Address catalog (GameClient.dll ImageBase 0x10000000, TheRaw.exe ImageBase 0x00400000):

  g_pPlayerMgr              [0x10533B94]            pointer to CPlayerMgr instance
  m_ePlayerState            [g_pPlayerMgr + 0x3C]   uint32 player state enum
  m_bReadyToRespawn         [g_pPlayerMgr + 0x935]  uint8  (GameServer.dll side, N/A here)
  m_pMoveMgr                [g_pPlayerMgr + 0x24]   pointer to CMoveMgr
  m_pCharFX                 [[g_pPlayerMgr+0x24] + 0x20]   pointer (NULL = no FX)
  CGameClientShell global   [0x10548860]             pointer to CGameClientShell
  m_bInWorld                [CGameClientShell + 0x798]  uint8 1=OnEnterWorld called
  g_pIntroFlash (m_bPlaying)[0x105175C4 + 0xC]      uint8 1=intro still playing
  BattleUserMgr ptr         [0x10515708 + 0x84]      pointer to HUD::CUserInfo
  m_nLocalUserID            [BattleUserMgr + 0x0C]   uint16 local player slot ID
  FlashDevMode handle        0x10527964               uint32 (1 = bypass GetMyInfo)
  Scene array ptr            0x104EE4C0               DWORD* scene table (13 entries)

  ClientConnectionMgr state  Computed from GetState() VA 0x10023AC0 indirection:
                             [0x10548860 + 0x0C] → CClientConnectionMgr ptr
  m_sCurLevel (GameServer)   GameServer.dll CGameServerShell + 0xA8F8 (not in client)

Usage:
  python d187_memory_inspector.py                    # auto-detect, one-shot dump
  python d187_memory_inspector.py --watch            # poll every 500ms, print changes
  python d187_memory_inspector.py --pid 1234         # specific PID
  python d187_memory_inspector.py --pid 1234 --watch --interval 250
  python d187_memory_inspector.py --dump             # explicit one-shot dump
"""

import argparse
import ctypes
import ctypes.wintypes
import os
import struct
import sys
import time

# Ensure clean UTF-8 output on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------------------
# Windows API bindings (kernel32)
# ---------------------------------------------------------------------------

kernel32 = ctypes.windll.kernel32

PROCESS_VM_READ          = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
TH32CS_SNAPPROCESS       = 0x00000002

class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize",              ctypes.wintypes.DWORD),
        ("cntUsage",            ctypes.wintypes.DWORD),
        ("th32ProcessID",       ctypes.wintypes.DWORD),
        ("th32DefaultHeapID",   ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID",        ctypes.wintypes.DWORD),
        ("cntThreads",          ctypes.wintypes.DWORD),
        ("th32ParentProcessID", ctypes.wintypes.DWORD),
        ("pcPriClassBase",      ctypes.c_long),
        ("dwFlags",             ctypes.wintypes.DWORD),
        ("szExeFile",           ctypes.c_char * 260),
    ]


def find_pid(process_name: str) -> int:
    """Return the PID of the first process whose exe name matches (case-insensitive)."""
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == ctypes.wintypes.HANDLE(-1).value:
        return 0

    entry = PROCESSENTRY32()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32)

    found_pid = 0
    if kernel32.Process32First(snapshot, ctypes.byref(entry)):
        while True:
            exe = entry.szExeFile.decode("utf-8", errors="replace")
            if exe.lower() == process_name.lower():
                found_pid = entry.th32ProcessID
                break
            if not kernel32.Process32Next(snapshot, ctypes.byref(entry)):
                break

    kernel32.CloseHandle(snapshot)
    return found_pid


def open_process(pid: int):
    """Open a process for reading with PROCESS_VM_READ."""
    handle = kernel32.OpenProcess(
        PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid
    )
    if not handle:
        err = kernel32.GetLastError()
        raise PermissionError(
            f"OpenProcess(PID={pid}) failed — WinError {err}. "
            "Run this script as Administrator."
        )
    return handle


def read_memory(handle, address: int, size: int) -> bytes:
    """Read `size` bytes from `address` in the target process. Returns b'' on failure."""
    buf = ctypes.create_string_buffer(size)
    bytes_read = ctypes.c_size_t(0)
    ok = kernel32.ReadProcessMemory(
        handle,
        ctypes.c_void_p(address),
        buf,
        size,
        ctypes.byref(bytes_read),
    )
    if not ok or bytes_read.value != size:
        return b""
    return bytes(buf.raw)


def read_u8(handle, address: int) -> int:
    b = read_memory(handle, address, 1)
    return b[0] if b else -1


def read_u16(handle, address: int) -> int:
    b = read_memory(handle, address, 2)
    return struct.unpack_from("<H", b)[0] if b else -1


def read_u32(handle, address: int) -> int:
    b = read_memory(handle, address, 4)
    return struct.unpack_from("<I", b)[0] if b else -1


def read_ptr(handle, address: int) -> int:
    """Read a 32-bit pointer (GameClient.dll is x86)."""
    return read_u32(handle, address)


def read_cstr(handle, address: int, max_len: int = 128) -> str:
    """Read a null-terminated ASCII string."""
    buf = read_memory(handle, address, max_len)
    if not buf:
        return "<?"
    null = buf.find(b"\x00")
    if null == 0:
        return ""
    raw = buf[:null] if null != -1 else buf
    return raw.decode("ascii", errors="replace")


def read_wstr(handle, address: int, max_chars: int = 64) -> str:
    """Read a null-terminated UTF-16LE wide string."""
    buf = read_memory(handle, address, max_chars * 2)
    if not buf:
        return "<?"
    # Find null wide-char (two zero bytes)
    end = 0
    while end + 1 < len(buf):
        if buf[end] == 0 and buf[end + 1] == 0:
            break
        end += 2
    return buf[:end].decode("utf-16-le", errors="replace")


# ---------------------------------------------------------------------------
# GameClient.dll module base detection
# ---------------------------------------------------------------------------

PSAPI = ctypes.windll.psapi

class MODULEINFO(ctypes.Structure):
    _fields_ = [
        ("lpBaseOfDll", ctypes.c_void_p),
        ("SizeOfImage", ctypes.wintypes.DWORD),
        ("EntryPoint",  ctypes.c_void_p),
    ]


def get_module_base(handle, module_name: str) -> int:
    """
    Return the actual runtime base of a loaded DLL by name.
    Falls back to the known static ImageBase if enumeration fails.
    """
    hMods = (ctypes.c_void_p * 1024)()
    cb_needed = ctypes.wintypes.DWORD(0)
    if not PSAPI.EnumProcessModules(handle, hMods, ctypes.sizeof(hMods),
                                    ctypes.byref(cb_needed)):
        return 0

    count = cb_needed.value // ctypes.sizeof(ctypes.c_void_p)
    name_buf = ctypes.create_string_buffer(260)

    for i in range(count):
        mod = hMods[i]
        if not mod:
            continue
        PSAPI.GetModuleBaseNameA(handle, ctypes.c_void_p(mod),
                                  name_buf, ctypes.sizeof(name_buf))
        name = name_buf.value.decode("ascii", errors="replace")
        if name.lower() == module_name.lower():
            return mod
    return 0


# ---------------------------------------------------------------------------
# Address catalogue
# (All VAs are relative to GameClient.dll ImageBase = 0x10000000.
#  At runtime we adjust by: runtime_base - 0x10000000)
# ---------------------------------------------------------------------------

GC_IMAGE_BASE = 0x10000000   # Static ImageBase of GameClient.dll

# Global pointers / static addresses (GameClient.dll VA)
ADDR_G_PLAYER_MGR         = 0x10533B94  # DWORD* → CPlayerMgr*
ADDR_G_CLIENT_SHELL        = 0x10548860  # DWORD* → CGameClientShell*
ADDR_G_INTRO_FLASH         = 0x105175C4  # DWORD* → intro Flash object
ADDR_G_BATTLE_USER_MGR_OBJ = 0x10515708  # DWORD* → object containing BattleUserMgr ptr
ADDR_FLASH_DEV_MODE        = 0x10527964  # DWORD  (CVar handle, 1 = devmode bypass)
ADDR_SCENE_TABLE           = 0x104EE4C0  # DWORD* array of scene pointers [0..12]

# CPlayerMgr field offsets
PLAYERMGR_OFF_ESTATE       = 0x3C   # uint32 m_ePlayerState
PLAYERMGR_OFF_MOVEMGR      = 0x24   # DWORD* m_pMoveMgr
MOVEMGR_OFF_CHARFX         = 0x20   # DWORD* m_pCharFX

# CGameClientShell field offsets
SHELL_OFF_INWORLD          = 0x798  # uint8 m_bInWorld
SHELL_OFF_CONNMGR          = 0x0C   # DWORD* CClientConnectionMgr* (approx)

# HUD::BattleUserMgr / CUserInfo object
BATTLE_OBJ_OFF_PTR         = 0x84   # DWORD* to HUD::CUserInfo (BattleUserMgr)
BATTLEUSR_OFF_LOCALID      = 0x0C   # uint16 m_nLocalUserID

# Intro Flash
INTROFLASH_OFF_BPLAYING    = 0x0C   # uint8 m_bPlaying

# ---------------------------------------------------------------------------
# Enum labels
# ---------------------------------------------------------------------------

PLAYER_STATE = {
    0: "ePlayerState_None",
    1: "ePlayerState_Alive (PS_ALIVE)",
    2: "ePlayerState_Dying_Start",
    3: "ePlayerState_Dying_Stage2",
    4: "ePlayerState_Dead",
    5: "ePlayerState_Spectator",
}

CONN_STATE = {
    0:    "Disconnected",
    1:    "Connected",
    2:    "PendingLogin",
    3:    "Hello",
    4:    "Error",
    5:    "KeyChallenge",
    6:    "CRCCheck",
    7:    "Overrides",
    8:    "LoggedIn",
    9:    "Loading",
    0xA:  "LoadingComplete",
    0xB:  "InWorld (eClientConnectionState_InWorld)",
}

SCENE_NAMES = {
    0:  "CServerListScene",
    1:  "CChannelListScene",
    2:  "CLobbyScene",
    3:  "CRoomScene (Bekleme Odasi)",
    4:  "CShopInvenScene",
    7:  "Scene[7]",
    8:  "CInGameLoadingHandler",
    10: "CLoginScene",
    11: "CCharCreateScene",
    12: "CInGameHandler (InGame)",
    13: "CInventoryScene",
}


# ---------------------------------------------------------------------------
# Snapshot struct
# ---------------------------------------------------------------------------

class GameState:
    """Single snapshot of all monitored variables."""

    # Sentinel for "could not read"
    UNREAD = -1

    def __init__(self):
        self.gc_base: int = 0          # Actual runtime base of GameClient.dll
        self.gc_offset: int = 0        # gc_base - GC_IMAGE_BASE

        self.player_mgr_ptr: int = self.UNREAD
        self.player_state: int = self.UNREAD
        self.move_mgr_ptr: int = self.UNREAD
        self.char_fx_ptr: int = self.UNREAD

        self.client_shell_ptr: int = self.UNREAD
        self.m_bInWorld: int = self.UNREAD

        self.intro_flash_ptr: int = self.UNREAD
        self.m_bPlaying: int = self.UNREAD

        self.battle_obj_ptr: int = self.UNREAD
        self.battle_usr_mgr_ptr: int = self.UNREAD
        self.local_user_id: int = self.UNREAD

        self.flash_dev_mode: int = self.UNREAD

        self.active_scene_idx: int = self.UNREAD
        self.active_scene_ptr: int = self.UNREAD

        # ClientConnectionMgr state (read from shell->pConnMgr->m_eState at +0x14)
        self.conn_state: int = self.UNREAD


def _adj(state: GameState, va: int) -> int:
    """Adjust a GameClient.dll static VA to runtime address."""
    return va + state.gc_offset


def snapshot(handle, state: GameState):
    """Fill `state` with fresh values read from the target process."""
    off = state.gc_offset

    # --- g_pPlayerMgr ---
    ptr = read_ptr(handle, _adj(state, ADDR_G_PLAYER_MGR))
    state.player_mgr_ptr = ptr
    if ptr and ptr != 0xFFFFFFFF:
        state.player_state = read_u32(handle, ptr + PLAYERMGR_OFF_ESTATE)
        mmgr = read_ptr(handle, ptr + PLAYERMGR_OFF_MOVEMGR)
        state.move_mgr_ptr = mmgr
        if mmgr and mmgr != 0xFFFFFFFF:
            state.char_fx_ptr = read_ptr(handle, mmgr + MOVEMGR_OFF_CHARFX)
        else:
            state.char_fx_ptr = 0
    else:
        state.player_state = 0
        state.move_mgr_ptr = 0
        state.char_fx_ptr = 0

    # --- CGameClientShell ---
    shell_ptr = read_ptr(handle, _adj(state, ADDR_G_CLIENT_SHELL))
    state.client_shell_ptr = shell_ptr
    if shell_ptr and shell_ptr != 0xFFFFFFFF:
        state.m_bInWorld = read_u8(handle, shell_ptr + SHELL_OFF_INWORLD)
        # ClientConnectionMgr: shell+0x0C → pConnMgr, state at pConnMgr+0x14 (uint32)
        conn_mgr = read_ptr(handle, shell_ptr + SHELL_OFF_CONNMGR)
        if conn_mgr and conn_mgr != 0xFFFFFFFF:
            state.conn_state = read_u32(handle, conn_mgr + 0x14)
        else:
            state.conn_state = GameState.UNREAD
    else:
        state.m_bInWorld = 0
        state.conn_state = GameState.UNREAD

    # --- g_pIntroFlash (m_bPlaying) ---
    flash_ptr = read_ptr(handle, _adj(state, ADDR_G_INTRO_FLASH))
    state.intro_flash_ptr = flash_ptr
    if flash_ptr and flash_ptr != 0xFFFFFFFF:
        state.m_bPlaying = read_u8(handle, flash_ptr + INTROFLASH_OFF_BPLAYING)
    else:
        state.m_bPlaying = 0

    # --- BattleUserMgr / m_nLocalUserID ---
    battle_obj = read_ptr(handle, _adj(state, ADDR_G_BATTLE_USER_MGR_OBJ))
    state.battle_obj_ptr = battle_obj
    if battle_obj and battle_obj != 0xFFFFFFFF:
        usr_mgr = read_ptr(handle, battle_obj + BATTLE_OBJ_OFF_PTR)
        state.battle_usr_mgr_ptr = usr_mgr
        if usr_mgr and usr_mgr != 0xFFFFFFFF:
            state.local_user_id = read_u16(handle, usr_mgr + BATTLEUSR_OFF_LOCALID)
        else:
            state.local_user_id = GameState.UNREAD
    else:
        state.battle_usr_mgr_ptr = 0
        state.local_user_id = GameState.UNREAD

    # --- FlashDevMode CVar ---
    state.flash_dev_mode = read_u32(handle, _adj(state, ADDR_FLASH_DEV_MODE))

    # --- Active Scene ---
    # The scene table at 0x104EE4C0 holds pointers; the active scene is whatever
    # the scene manager is currently running.  We identify the "current scene index"
    # by reading g_pInterfaceMgr->m_nCurScene (CInterfaceMgr + offset).
    # Heuristic: scan pointers in the scene array and check the one that is non-NULL
    # and whose "active" flag at vtable[0] is set.
    # Simpler: read the scene ptr from each slot and check for non-zero.
    # We track the highest non-NULL scene slot as a proxy.
    # For the most useful approximation: read CInterfaceMgr::m_nCurScene
    # (CInterfaceMgr static VA ~ 0x104F3680 based on IInterfaceMgr reference,
    # actual scene index is at a known offset inside the singleton).
    #
    # Exact location per d187-login-scaleform-unlock.md / d187-black-screen notes:
    #   ChangeScene(N) → 0x1004B8A0(N) modifies g_pInterfaceMgr state.
    #   The scene index is a uint32 somewhere in CInterfaceMgr.
    #   Practical approach: read the vtable of each scene slot [0..13];
    #   the active one will be pointing to live code (non-zero, readable).
    #
    # We use the simplest approach: read g_pInterfaceMgr ptr and its m_nCurScene.
    # CInterfaceMgr singleton is accessed via its vtable at 0x104ABB0C (slot 0 → 0x10231620).
    # The global ptr lives near CGameClientShell; we read the Scene[] table directly.
    # Each scene ptr array entry at 0x104EE4C0 + idx*4 is a DWORD (function pointer or
    # constructor pointer, NOT an instance pointer in this layout — it stores the ctor VA).
    # The *active* scene is tracked by g_pInterfaceMgr internally.
    #
    # Best available heuristic without reversing the full InterfaceMgr:
    #   If m_bInWorld == 1 → scene 12 (CInGameHandler).
    #   Else if no shell ptr → scene 10 (CLoginScene).
    #   We read the raw active scene from [shell + 0x14] which in several RE traces
    #   shows the current scene index as a uint32.
    if shell_ptr and shell_ptr != 0xFFFFFFFF:
        raw_scene = read_u32(handle, shell_ptr + 0x14)
        state.active_scene_idx = raw_scene
        # Read the scene table entry for display
        if 0 <= raw_scene <= 13:
            tbl_entry = read_ptr(handle, _adj(state, ADDR_SCENE_TABLE) + raw_scene * 4)
            state.active_scene_ptr = tbl_entry
        else:
            state.active_scene_ptr = 0
    else:
        state.active_scene_idx = GameState.UNREAD
        state.active_scene_ptr = 0


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def _ptr_str(val: int) -> str:
    if val == GameState.UNREAD:
        return "<unread>"
    if val == 0:
        return "NULL"
    return f"0x{val:08X}"


def _bool_str(val: int) -> str:
    if val == GameState.UNREAD:
        return "<unread>"
    return "YES (1)" if val else "no (0)"


def _enum_str(val: int, table: dict) -> str:
    if val == GameState.UNREAD:
        return "<unread>"
    label = table.get(val, f"<unknown 0x{val:X}>")
    return f"{val} ({label})"


def format_state(state: GameState) -> str:
    lines = []
    sep  = "─" * 72

    lines.append(sep)
    lines.append("  District 187 — Live Memory Inspector Snapshot")
    lines.append(f"  GameClient.dll runtime base: {_ptr_str(state.gc_base)}  "
                 f"(offset from static: {state.gc_offset:+d})")
    lines.append(sep)

    lines.append("")
    lines.append("  [Player State]")
    lines.append(f"    g_pPlayerMgr         = {_ptr_str(state.player_mgr_ptr)}")
    lines.append(f"    m_ePlayerState       = {_enum_str(state.player_state, PLAYER_STATE)}")
    lines.append(f"    m_pMoveMgr           = {_ptr_str(state.move_mgr_ptr)}")
    lines.append(f"    m_pCharFX            = {_ptr_str(state.char_fx_ptr)}  "
                 f"{'(render gate OK)' if state.char_fx_ptr and state.char_fx_ptr != 0xFFFFFFFF and state.char_fx_ptr != GameState.UNREAD else '(MISSING → black screen gate)' if state.char_fx_ptr == 0 else ''}")

    lines.append("")
    lines.append("  [Render Gates  (all must pass for 3D render)]")
    lines.append(f"    CGameClientShell*    = {_ptr_str(state.client_shell_ptr)}")
    lines.append(f"    m_bInWorld           = {_bool_str(state.m_bInWorld)}")
    lines.append(f"    m_bPlaying (intro)   = {_bool_str(state.m_bPlaying)}  "
                 f"{'(gate BLOCKED — intro playing)' if state.m_bPlaying == 1 else ''}")

    lines.append("")
    lines.append("  [HUD / User Identity]")
    lines.append(f"    BattleUserMgr ptr    = {_ptr_str(state.battle_usr_mgr_ptr)}")
    lines.append(f"    m_nLocalUserID       = {state.local_user_id if state.local_user_id != GameState.UNREAD else '<unread>'}  "
                 f"(GetMyInfo() matches user_id==this in SN_BaseUserList)")
    lines.append(f"    FlashDevMode CVar    = {state.flash_dev_mode if state.flash_dev_mode != GameState.UNREAD else '<unread>'}  "
                 f"{'(devmode: GetMyInfo() bypassed)' if state.flash_dev_mode == 1 else ''}")

    lines.append("")
    lines.append("  [Session / Scene]")
    lines.append(f"    Connection state     = {_enum_str(state.conn_state, CONN_STATE)}")
    if state.active_scene_idx != GameState.UNREAD:
        scene_label = SCENE_NAMES.get(state.active_scene_idx, f"Scene[{state.active_scene_idx}]")
        lines.append(f"    Active scene index   = {state.active_scene_idx} ({scene_label})")
        lines.append(f"    Scene table entry    = {_ptr_str(state.active_scene_ptr)}")
    else:
        lines.append(f"    Active scene index   = <unread>")

    lines.append("")
    lines.append("  [Render Gate Summary]")
    gates = []
    if state.player_mgr_ptr and state.player_mgr_ptr != 0xFFFFFFFF:
        gates.append(("GetMyInfo() != NULL",
                      state.battle_usr_mgr_ptr not in (0, GameState.UNREAD)))
    else:
        gates.append(("g_pPlayerMgr != NULL", False))
    gates.append(("m_ePlayerState != None",
                  state.player_state not in (0, GameState.UNREAD)))
    gates.append(("m_bPlaying == 0 (intro done)",
                  state.m_bPlaying == 0))
    gates.append(("IsPlayerInWorld (m_pCharFX != NULL)",
                  state.char_fx_ptr not in (0, GameState.UNREAD)))
    gates.append(("m_bInWorld == 1",
                  state.m_bInWorld == 1))

    for name, ok in gates:
        icon = "PASS" if ok else "FAIL"
        lines.append(f"    [{icon}]  {name}")

    lines.append(sep)
    return "\n".join(lines)


def states_differ(a: GameState, b: GameState) -> bool:
    """Return True if any watched field changed between two snapshots."""
    watched = [
        "player_state", "char_fx_ptr", "m_bInWorld", "m_bPlaying",
        "local_user_id", "conn_state", "active_scene_idx", "flash_dev_mode",
    ]
    for attr in watched:
        if getattr(a, attr) != getattr(b, attr):
            return True
    return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run(pid: int = 0, watch: bool = False, interval_ms: int = 500,
        dump: bool = True):
    if pid == 0:
        pid = find_pid("TheRaw.exe")
        if pid == 0:
            print("[ERR] TheRaw.exe is not running. Start the game first.")
            sys.exit(1)
        print(f"[*] Auto-detected TheRaw.exe — PID {pid}")
    else:
        print(f"[*] Using PID {pid}")

    try:
        handle = open_process(pid)
    except PermissionError as e:
        print(f"[ERR] {e}")
        sys.exit(1)

    # Resolve runtime base of GameClient.dll
    gc_base = get_module_base(handle, "GameClient.dll")
    if gc_base == 0:
        print("[WARN] GameClient.dll not found in module list — using static ImageBase 0x10000000.")
        gc_base = GC_IMAGE_BASE

    state = GameState()
    state.gc_base   = gc_base
    state.gc_offset = gc_base - GC_IMAGE_BASE

    if state.gc_offset != 0:
        print(f"[*] ASLR offset: GameClient.dll loaded at 0x{gc_base:08X} "
              f"(static base 0x{GC_IMAGE_BASE:08X}, delta {state.gc_offset:+d})")

    snapshot(handle, state)
    print(format_state(state))

    if watch:
        interval_s = interval_ms / 1000.0
        prev = state
        print(f"\n[*] Watch mode — polling every {interval_ms}ms. Ctrl+C to stop.\n")
        try:
            while True:
                time.sleep(interval_s)
                cur = GameState()
                cur.gc_base   = gc_base
                cur.gc_offset = gc_base - GC_IMAGE_BASE
                snapshot(handle, cur)
                if states_differ(prev, cur):
                    ts = time.strftime("%H:%M:%S")
                    print(f"\n  [{ts}] Change detected:")
                    print(format_state(cur))
                    prev = cur
        except KeyboardInterrupt:
            print("\n[*] Watch mode stopped.")

    kernel32.CloseHandle(handle)


def main():
    parser = argparse.ArgumentParser(
        description="District 187 — Live Memory Inspector (GameClient.dll / TheRaw.exe)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Address catalogue (GameClient.dll VA, ImageBase 0x10000000):
  g_pPlayerMgr            0x10533B94    CPlayerMgr*
  m_ePlayerState          [gPM + 0x3C]  uint32  (0=None, 1=Alive, 4=Dead)
  m_pCharFX               [[gPM+0x24]+0x20]  NULL = black-screen gate
  CGameClientShell        0x10548860    pointer
  m_bInWorld              [CCS + 0x798] uint8   1 = OnEnterWorld called
  m_bPlaying (intro)      [0x105175C4+0xC]  uint8  1 = render blocked
  m_nLocalUserID          [[0x10515708+0x84]+0x0C]  uint16
  FlashDevMode CVar        0x10527964   uint32  1 = bypass GetMyInfo
  Scene table              0x104EE4C0   ptr array [0..13]

Examples:
  python d187_memory_inspector.py
  python d187_memory_inspector.py --watch
  python d187_memory_inspector.py --pid 4321 --watch --interval 250
  python d187_memory_inspector.py --dump
""",
    )
    parser.add_argument("--pid", type=int, default=0,
                        help="PID of TheRaw.exe (auto-detect if omitted)")
    parser.add_argument("--watch", action="store_true",
                        help="Continuously poll and print changes (default: one-shot)")
    parser.add_argument("--dump", action="store_true",
                        help="One-shot dump (same as default, explicit flag)")
    parser.add_argument("--interval", type=int, default=500,
                        help="Poll interval in ms for --watch (default: 500)")
    args = parser.parse_args()

    run(
        pid=args.pid,
        watch=args.watch,
        interval_ms=args.interval,
        dump=True,
    )


if __name__ == "__main__":
    main()
