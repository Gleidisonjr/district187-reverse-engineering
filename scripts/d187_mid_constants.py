#!/usr/bin/env python3
"""
d187_mid_constants.py — District 187: Sin Streets
LithTech Jupiter EX UDP Message ID (MID) constants.

All constants verified by static RE of GameClient.dll, GameServer.dll,
TheRaw.exe, Engine_Server.dll and traffic captures.

Sources:
  - notes/d187-udp-mid-complete-table.md
  - notes/d187-lithtech-udp-mid-protocol.md
  - notes/d187-gameserver-player-spawn-and-mission-state.md
  - notes/d187-black-screen-loading-scene-and-render3d-analysis.md
  - notes/d187-bot-ai-implementation.md
  - notes/d187-3d-world-entry-and-onenterworld-analysis.md
  - scripts/d187_dedicated_gateway.py
  - targets/district-187/data/lithtech_udp_mid_protocol.json
  - targets/district-187/traffic/trace_3d_packets.log

Transport: UDP port 27888
Datagram format: [opcode:uint8][seq/flags:uint8][payload:N bytes]
"""

# ---------------------------------------------------------------------------
# Engine-level / Transport Opcodes (TheRaw.exe UDP driver)
# These are the outer UDP packet IDs dispatched via the engine's raw socket
# (not the game-logic MIDs inside SMSG_MESSAGE / pkt_id=13).
# ---------------------------------------------------------------------------

# Ping / keepalive
LITHTECH_PKT_PING              = 0x01   # C→S: ping request
LITHTECH_PKT_PONG              = 0x02   # S→C: pong response — payload: [seq:B][4s"PONG"][uint32 timestamp]

# Connection handshake
LITHTECH_PKT_CONNECT_REQ       = 0x10   # C→S: UDP connection handshake request
LITHTECH_PKT_CONNECT_RESP      = 0x11   # S→C: server accepts connection; payload: [uint32 player_id][uint32 port][32s banner]

# Engine world/state packets (observed in trace_3d_packets.log)
SMSG_PROTOCOL_HELLO            = 0x06   # S→C: protocol handshake (pkt_id=6, count=1 in trace)
SMSG_CLIENT_OBJECT_ID          = 0x07   # S→C: OnClientObjectID (TheRaw.exe 0x0047D5FE); pkt_id=7
SMSG_CHANGE_OBJECT             = 0x08   # S→C: SMSG_UPDATE — object update (position/anim); pkt_id=8
SMSG_WORLD_LOADED_ACK          = 0x09   # C→S: client confirms world loaded (emitted by DoLoadWorld on success)
SMSG_UNGUARANTEED_UPDATE       = 0x0A   # S→C: unreliable position/rotation update; pkt_id=10
SMSG_YOURID                    = 0x0C   # S→C: assigns UDP client ID; logs "Got ID packet (%d)"
SMSG_MESSAGE                   = 0x0D   # S→C: encapsulates game-logic MIDs → IClientShell::OnMessage; pkt_id=13
SMSG_POSITION_UPDATE           = 0x0F   # S→C: high-frequency position tick (pkt_id=15, count=5 in trace)
SMSG_LOADWORLD                 = 0x18   # S→C: tells client to load the 3D world; pkt_id=24 (decimal)

# Keepalive
LITHTECH_PKT_HEARTBEAT         = 0x20   # C↔S: session keepalive; payload: [uint32 timestamp]

# ---------------------------------------------------------------------------
# Game-Logic MIDs dispatched via SMSG_MESSAGE (IClientShell::OnMessage)
# These are the inner MIDs inside the engine message envelope.
# ---------------------------------------------------------------------------

# -- Objective / Mission State --
MID_OBJECTIVE_SYNC             = 0x57   # S→C: mission timer/objective sync
                                        # Handler: GameServer.dll 0x100E2FC0
                                        # Payload: [uint8 MID][uint8 0x0F][1 bit active][uint16 val][uint16 0xFFFF]
                                        # Only sent if byte[pMissionMgr + 0x1D0] != 0

# -- Player Object State (SERVER-SIDE enum, NOT a client UDP MID) --
MID_PLAYEROBJ_STATE_SERVER     = 0x60   # S→C: internal CPlayerObj::m_eState enum on GameServer.dll
                                        # Sent by CPlayerObj::Respawn (0x1007C350) at 0x1007C4B9
                                        # Values: 0=PS_ALIVE, 4=PS_DEAD (SERVER enum)
                                        # NOTE: This is NOT the same as MID_PLAYER_STATE_CHANGE (0x67)
                                        # which carries the CLIENT-side ePlayerState enum.

# -- Player State Change (CLIENT-SIDE render gate) --
MID_PLAYER_STATE_CHANGE        = 0x67   # S→C: ePlayerState change — CRITICAL for 3D render unlock
                                        # Handler: GameClient.dll 0x10027A70
                                        #   → CPlayerMgr::HandleMsgPlayerStateChange (0x1021D8F0)
                                        # Registration: 0x10027468
                                        # Payload: 1 byte — ePlayerState (CLIENT-SIDE enum)
                                        # Gate: CGameClientShell::Render (0x10234F60) checks m_ePlayerState != 0
                                        #       CInGameLoadingHandler::Update (0x1016D520) condition 5

# ePlayerState values (CLIENT-SIDE, payload of MID_PLAYER_STATE_CHANGE)
PLAYER_STATE_ALIVE             = 0x01   # ePlayerState_Alive
PLAYER_STATE_DYING_START       = 0x02   # ePlayerState_Dying_Start
PLAYER_STATE_DYING_STAGE2      = 0x03   # ePlayerState_Dying_Stage2
PLAYER_STATE_DEAD              = 0x04   # ePlayerState_Dead
PLAYER_STATE_SPECTATOR         = 0x05   # ePlayerState_Spectator

# -- Spawn Trigger (C→S) --
MID_CLIENT_LOADED              = 0x69   # C→S: client notifies server it is ready to spawn
                                        # Handler: GameServer.dll 0x1004FE40 (dispatched at 0x10054EE2)
                                        # Payload: opaque (engine-internal, not publicly documented)
                                        # Behavior:
                                        #   m_bStandalone=1: sets CPlayerObj+0x934=1 and +0x935=1
                                        #                    → CPlayerObj::Respawn() on next Update() tick
                                        #   m_bStandalone=0: sends TCP 0x230103 to RoomServer (blocks respawn)

# -- Player Object Synchronization --
MID_PLAYEROBJ_SYNC             = 0x6D   # S→C: CPlayerObj sync after respawn (position, HP, anim state)
                                        # Emitted by CPlayerObj::Respawn (0x1007C350) alongside MID_PLAYEROBJ_WEAPONS

# -- Generic Gateway ACK (Python-only, not processed by native client) --
ACK_GENERIC                    = 0x80   # S→C: generic ACK for unhandled opcodes (Python gateway only)

# -- Loading State Sequence --
MID_LOADING_STATE              = 0x8C   # S→C: loading state sync; GameServer.dll 0x100345B8
                                        # Sent in sequence: LoggedIn → Loading (state 9) → InWorld (state 11)
MID_LOADING_COMPLETE           = 0x8E   # S→C: server-side loading complete; GameServer.dll 0x10057100

# -- Spawn ACK / Request --
MID_SPAWN_ACK                  = 0xA7   # S→C: server ACK to spawn request (MID 0xA8)
                                        # Handler: GameServer.dll 0x10054140 (case 9 @ 0x10054FFB in OnMessage)
MID_REQUEST_SPAWN              = 0xA8   # C→S: client requests spawn
                                        # Sent by: CPlayerMgr::OnEnterWorld (0x10217B40)
                                        #          via g_pLTClient->SendToServer after OnEnterWorld
                                        # Precondition: HUD::CUserInfo::GetLocalPlayerInfo() != NULL
                                        #   (requires valid SN_BaseUserList 0x222112 received beforehand)

# -- Mission State --
MID_MISSION_STATE              = 0xC4   # S→C: server mission state; GameServer.dll 0x100DE850
                                        # Called at 0x10034A94 during eClientConnectionState_Hello sequence
                                        # Payload: uint8 m_eMissionState (g_pServerMissionMgr + 0x58)

# m_eMissionState values (GameServer.dll CServerMissionMgr)
MISSION_STATE_INIT             = 0     # Initial (default after CServerMissionMgr::Init)
MISSION_STATE_PREPLAY          = 1     # PrePlay / Ready — allows MID_CLIENT_LOADED (0x69) to spawn
MISSION_STATE_INPLAY           = 2     # InPlay
MISSION_STATE_POSTPLAY         = 3     # PostPlay
MISSION_STATE_INPLAY_ALT       = 4     # InPlay (alternate)

# -- Client Slot Info --
MID_CLIENT_SLOT_INFO           = 0xCA  # S→C: client slot and ID assignment; GameServer.dll 0x10034AA2..0x10034DF8

# -- Player Weapons Sync --
MID_PLAYEROBJ_WEAPONS          = 0xE6  # S→C: weapon list sync after respawn; emitted by CPlayerObj::Respawn

# -- GameServer.dll OnMessage Switch Table (MIDs 0xE9..0xEF) --
# Source: targets/district-187/data/lithtech_udp_mid_protocol.json
# CGameServerShell::OnMessage @ 0x1004FD70 (vtable 0x1019220C slot [6])
# Jump table: 0x10050d74, base MID=232 (0xE8), span=7 active cases
MID_GAMESERVER_MSG_E9          = 0xE9  # C→S: GameServer.dll handler 0x100509a3 — payload not dissected
MID_GAMESERVER_MSG_EA          = 0xEA  # C→S: GameServer.dll handler 0x10050a05 — payload not dissected
MID_GAMESERVER_MSG_EB          = 0xEB  # C→S: GameServer.dll handler 0x10050a5b — payload not dissected
MID_GAMESERVER_MSG_EC          = 0xEC  # C→S: GameServer.dll handler 0x10050c6c — payload not dissected

# -- Client Connection State Machine --
MID_CLIENTCONNECTION           = 0xED  # S→C + C→S: multiplexed connection state machine
                                        # GameServer.dll handler: 0x10050a97
                                        # GameClient.dll dispatcher: ClientConnectionMgr::OnMessage (0x10096660)
                                        # Format: [uint8 MID=0xED][uint8 state][payload per state]
                                        # See MID_CLIENTCONNECTION_STATE_* for state values

MID_CLIENTCONNECTION_B         = 0xEE  # S→C or C→S: additional connection message; GameServer.dll 0x10050b23
                                        # Referenced by GameClient.dll HandleClientConnect_Hello (0x10023720)
MID_GAMESERVER_MSG_EF          = 0xEF  # C→S: GameServer.dll handler 0x10050bc0 — payload not dissected

# MID_CLIENTCONNECTION state values (uint8 field after the 0xED byte)
MID_CLIENTCONNECTION_STATE_HELLO         = 3   # eClientConnectionState_Hello
                                               # Payload: protocol_version + GameMode HRECORD + world name string
                                               # GameServer.dll emitter: 0x100349A0
                                               # World name MUST be non-empty (without .World00p ext) or
                                               # client logs "Missing LoadingImage String" and shows black screen
MID_CLIENTCONNECTION_STATE_KEYCHALLENGE  = 4   # eClientConnectionState_KeyChallenge
MID_CLIENTCONNECTION_STATE_CRCCHECK      = 5   # eClientConnectionState_CRCCheck
                                               # GameServer.dll checks GameClient.dll CRC32
MID_CLIENTCONNECTION_STATE_OVERRIDES     = 6   # eClientConnectionState_Overrides
MID_CLIENTCONNECTION_STATE_LOGGEDIN      = 8   # eClientConnectionState_LoggedIn — GameServer.dll 0x10034300
MID_CLIENTCONNECTION_STATE_LOADING       = 9   # eClientConnectionState_Loading  — GameServer.dll 0x100344C0
                                               # Followed by MID_LOADING_STATE (0x8C) and MID_LOADING_COMPLETE (0x8E)
MID_CLIENTCONNECTION_STATE_INWORLD       = 11  # eClientConnectionState_InWorld  — GameServer.dll 0x100346B0
                                               # Payload: uint8(g_pServerMissionMgr + 0x0C)
                                               # After this, client sends MID_REQUEST_SPAWN (0xA8)

# ---------------------------------------------------------------------------
# Gateway-only opcodes (Python DedicatedUDPGateway / NavMeshBotDirector)
# NOT processed by the native GameClient.dll engine — only used in autonomous mode.
# ---------------------------------------------------------------------------
LITHTECH_PKT_PLAYER_UPDATE     = 0x30   # C→S: player position/input update (gateway-only)
LITHTECH_PKT_BOT_SPAWN         = 0x31   # S→C: bot spawn with NetClientData (gateway-only)
LITHTECH_PKT_BOT_MOVE          = 0x32   # S→C: bot position update at 10Hz (gateway-only)
LITHTECH_PKT_COMBAT_EVENT      = 0x40   # S→C: generic combat event (gateway-only)
LITHTECH_PKT_BOT_FIRE          = 0x41   # S→C: bot fire event (gateway-only)
LITHTECH_PKT_BOT_HIT           = 0x42   # S→C: damage applied (gateway-only)
LITHTECH_PKT_BOT_KILL          = 0x43   # S→C: kill confirmed (gateway-only)
LITHTECH_PKT_DISCONNECT        = 0xFF   # C↔S: disconnect notification (gateway-only)

# ---------------------------------------------------------------------------
# Hermit TCP Application Opcodes (port 12000) — for reference only
# Full table in notes/district-187-full-network-protocol-specification.md
# These are NOT UDP MIDs; they use a 32-bit opcode in the Hermit TCP header.
# ---------------------------------------------------------------------------
HERMIT_SN_REVIVE               = 0x230104  # NBattle/NGame: player revive
HERMIT_SN_KILL                 = 0x230124  # NBattle/NGame: kill event
HERMIT_SN_BOMB                 = 0x230136  # NBattle/NGame: bomb plant/defuse/explode (C4 round system)
HERMIT_SN_FLEXIBLE_CAPTURE     = 0x230142  # NBattle/NGame: objective capture
HERMIT_SN_CAPTIN               = 0x230151  # NBattle/NGame: captain event
HERMIT_SN_BASE_ROOM_INFO       = 0x222111  # NMatchup/NPlay: room info (TeamMgr init) — MUST precede SN_BASE_USER_LIST
HERMIT_SN_BASE_USER_LIST       = 0x222112  # NMatchup/NPlay: in-game user list — required for HUD::CUserInfo::GetMyInfo()
HERMIT_SN_HOST_CONNECT         = 0x420303  # NHosting/NGuest: triggers CMissionMgr::StartGameAsClient("ip:port")
HERMIT_SN_BATTLE_START         = 0x420310  # NHosting/NGuest: NO-OP (ret 4) in this GameClient.dll build


# ---------------------------------------------------------------------------
# Utility: MID lookup tables
# ---------------------------------------------------------------------------

# Human-readable names for all confirmed UDP MIDs
MID_NAMES = {
    LITHTECH_PKT_PING:              "LITHTECH_PKT_PING",
    LITHTECH_PKT_PONG:              "LITHTECH_PKT_PONG",
    SMSG_PROTOCOL_HELLO:            "SMSG_PROTOCOL_HELLO",
    SMSG_CLIENT_OBJECT_ID:          "SMSG_CLIENT_OBJECT_ID",
    SMSG_CHANGE_OBJECT:             "SMSG_CHANGE_OBJECT",
    SMSG_WORLD_LOADED_ACK:          "SMSG_WORLD_LOADED_ACK",
    SMSG_UNGUARANTEED_UPDATE:       "SMSG_UNGUARANTEED_UPDATE",
    SMSG_YOURID:                    "SMSG_YOURID",
    SMSG_MESSAGE:                   "SMSG_MESSAGE",
    SMSG_POSITION_UPDATE:           "SMSG_POSITION_UPDATE",
    SMSG_LOADWORLD:                 "SMSG_LOADWORLD",
    LITHTECH_PKT_HEARTBEAT:         "LITHTECH_PKT_HEARTBEAT",
    LITHTECH_PKT_CONNECT_REQ:       "LITHTECH_PKT_CONNECT_REQ",
    LITHTECH_PKT_CONNECT_RESP:      "LITHTECH_PKT_CONNECT_RESP",
    LITHTECH_PKT_PLAYER_UPDATE:     "LITHTECH_PKT_PLAYER_UPDATE",
    LITHTECH_PKT_BOT_SPAWN:         "LITHTECH_PKT_BOT_SPAWN",
    LITHTECH_PKT_BOT_MOVE:          "LITHTECH_PKT_BOT_MOVE",
    LITHTECH_PKT_COMBAT_EVENT:      "LITHTECH_PKT_COMBAT_EVENT",
    LITHTECH_PKT_BOT_FIRE:          "LITHTECH_PKT_BOT_FIRE",
    LITHTECH_PKT_BOT_HIT:           "LITHTECH_PKT_BOT_HIT",
    LITHTECH_PKT_BOT_KILL:          "LITHTECH_PKT_BOT_KILL",
    ACK_GENERIC:                    "ACK_GENERIC",
    MID_OBJECTIVE_SYNC:             "MID_OBJECTIVE_SYNC",
    MID_PLAYEROBJ_STATE_SERVER:     "MID_PLAYEROBJ_STATE_SERVER",
    MID_PLAYER_STATE_CHANGE:        "MID_PLAYER_STATE_CHANGE",
    MID_CLIENT_LOADED:              "MID_CLIENT_LOADED",
    MID_PLAYEROBJ_SYNC:             "MID_PLAYEROBJ_SYNC",
    MID_LOADING_STATE:              "MID_LOADING_STATE",
    MID_LOADING_COMPLETE:           "MID_LOADING_COMPLETE",
    MID_SPAWN_ACK:                  "MID_SPAWN_ACK",
    MID_REQUEST_SPAWN:              "MID_REQUEST_SPAWN",
    MID_MISSION_STATE:              "MID_MISSION_STATE",
    MID_CLIENT_SLOT_INFO:           "MID_CLIENT_SLOT_INFO",
    MID_PLAYEROBJ_WEAPONS:          "MID_PLAYEROBJ_WEAPONS",
    MID_GAMESERVER_MSG_E9:          "MID_GAMESERVER_MSG_E9",
    MID_GAMESERVER_MSG_EA:          "MID_GAMESERVER_MSG_EA",
    MID_GAMESERVER_MSG_EB:          "MID_GAMESERVER_MSG_EB",
    MID_GAMESERVER_MSG_EC:          "MID_GAMESERVER_MSG_EC",
    MID_CLIENTCONNECTION:           "MID_CLIENTCONNECTION",
    MID_CLIENTCONNECTION_B:         "MID_CLIENTCONNECTION_B",
    MID_GAMESERVER_MSG_EF:          "MID_GAMESERVER_MSG_EF",
    LITHTECH_PKT_DISCONNECT:        "LITHTECH_PKT_DISCONNECT",
}

# GameServer.dll CGameServerShell::OnMessage switch table
# Source: targets/district-187/data/lithtech_udp_mid_protocol.json
# Jump table VA: 0x10050d74, base MID: 0xE8
GAMESERVER_ONMESSAGE_HANDLERS = {
    0xE8: 0x10050947,   # default / fallthrough
    0xE9: 0x100509a3,
    0xEA: 0x10050a05,
    0xEB: 0x10050a5b,
    0xEC: 0x10050c6c,
    0xED: 0x10050a97,   # MID_CLIENTCONNECTION
    0xEE: 0x10050b23,
    0xEF: 0x10050bc0,
}

# GameClient.dll registered handlers (from HandleMsgXxx registration calls)
GAMECLIENT_MID_HANDLERS = {
    MID_PLAYER_STATE_CHANGE: 0x10027A70,  # CPlayerMgr::HandleMsgPlayerStateChange (0x1021D8F0)
                                          # registration at 0x10027468
}


def mid_name(opcode: int) -> str:
    """Returns the human-readable name for a UDP opcode/MID."""
    return MID_NAMES.get(opcode, f"UNKNOWN_MID_0x{opcode:02X}")


def describe_player_state(state: int) -> str:
    """Returns the name of a ePlayerState value (payload of MID_PLAYER_STATE_CHANGE 0x67)."""
    names = {
        PLAYER_STATE_ALIVE:         "ePlayerState_Alive",
        PLAYER_STATE_DYING_START:   "ePlayerState_Dying_Start",
        PLAYER_STATE_DYING_STAGE2:  "ePlayerState_Dying_Stage2",
        PLAYER_STATE_DEAD:          "ePlayerState_Dead",
        PLAYER_STATE_SPECTATOR:     "ePlayerState_Spectator",
    }
    return names.get(state, f"ePlayerState_Unknown({state})")


def describe_connection_state(state: int) -> str:
    """Returns the name of a MID_CLIENTCONNECTION sub-state."""
    names = {
        MID_CLIENTCONNECTION_STATE_HELLO:        "eClientConnectionState_Hello",
        MID_CLIENTCONNECTION_STATE_KEYCHALLENGE: "eClientConnectionState_KeyChallenge",
        MID_CLIENTCONNECTION_STATE_CRCCHECK:     "eClientConnectionState_CRCCheck",
        MID_CLIENTCONNECTION_STATE_OVERRIDES:    "eClientConnectionState_Overrides",
        MID_CLIENTCONNECTION_STATE_LOGGEDIN:     "eClientConnectionState_LoggedIn",
        MID_CLIENTCONNECTION_STATE_LOADING:      "eClientConnectionState_Loading",
        MID_CLIENTCONNECTION_STATE_INWORLD:      "eClientConnectionState_InWorld",
    }
    return names.get(state, f"eClientConnectionState_Unknown({state})")


def describe_mission_state(state: int) -> str:
    """Returns the name of a CServerMissionMgr::m_eMissionState value."""
    names = {
        MISSION_STATE_INIT:      "MissionState_Init",
        MISSION_STATE_PREPLAY:   "MissionState_PrePlay",
        MISSION_STATE_INPLAY:    "MissionState_InPlay",
        MISSION_STATE_POSTPLAY:  "MissionState_PostPlay",
        MISSION_STATE_INPLAY_ALT: "MissionState_InPlay_Alt",
    }
    return names.get(state, f"MissionState_Unknown({state})")


if __name__ == "__main__":
    print("District 187 — LithTech Jupiter EX UDP MID Constants")
    print(f"Total named constants: {len(MID_NAMES)}")
    print()
    print("All MIDs sorted by value:")
    for opcode in sorted(MID_NAMES.keys()):
        print(f"  0x{opcode:02X} ({opcode:3d}) = {MID_NAMES[opcode]}")
    print()
    print("GameServer.dll OnMessage dispatch table:")
    for mid, va in sorted(GAMESERVER_ONMESSAGE_HANDLERS.items()):
        print(f"  0x{mid:02X} -> 0x{va:08X}  {mid_name(mid)}")
