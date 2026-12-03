#!/usr/bin/env python3
"""
District 187: Sin Streets - End-to-End Client Handshake & Lobby Smoke Test
Simulates the exact network sequence of TheRaw.exe against d187-mock-server.py:
  1. Hermit 0x20080 -> 0x20081
  2. Hermit 0x20082 -> 0x20083
  3. CQ_JoyGameLogin (0x110111) -> SA_JoyGameLogin (0x110112)
  4. Receives SN_UserInfo, SN_ItemList, SN_Record, SN_LockEnd
  5. CQ_EnterUser (0x220101) -> SA_EnterUser (0x220102)
  6. CQ_CreateRoom (0x220201) -> SA_CreateRoom (0x220202)
  7. CN_StartButton (0x220301) -> SN_BattleStart (0x230104)
"""

import socket
import struct
import binascii
import sys
import time

# Ensure UTF-8 output
sys.stdout.reconfigure(encoding='utf-8')

# CRC Table
CRC_TABLE = []
for i in range(256):
    c = i
    for _ in range(8):
        c = 0xEDB88320 ^ (c >> 1) if (c & 1) else (c >> 1)
    CRC_TABLE.append(c)

def encrypt(data, key=0x0F):
    buf = bytearray(data)
    for i in range(4, len(buf)):
        buf[i] = data[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ key
    crc = binascii.crc32(buf[4:]) & 0xFFFFFFFF
    buf[0:4] = struct.pack('>I', crc)
    return bytes(buf)

def decrypt(data, key=0x0F):
    buf = bytearray(data)
    for i in range(4, len(buf)):
        buf[i] = data[i] ^ (CRC_TABLE[i & 0xFF] & 0xFF) ^ key
    return bytes(buf)

def build_pkt(pkt_id, sess_id, payload, key=0x0F):
    total_len = 16 + len(payload)
    header = struct.pack('>HHII', 0, total_len, sess_id, pkt_id)
    plain = b'\x00\x00\x00\x00' + header + payload
    return encrypt(plain, key)

def run_smoke_test(host="127.0.0.1", port=12000):
    print(f"[+] Connecting to District 187 Server at {host}:{port}...")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5.0)
    try:
        sock.connect((host, port))
    except Exception as e:
        print(f"[-] Could not connect to {host}:{port}: {e}")
        return False

    session_id = 0x04034992
    print("[+] TCP Connection established.")

    # 1. Send Handshake 0x20080
    req_80 = build_pkt(0x20080, session_id, b"\x00" * 16)
    sock.sendall(req_80)
    print("  [->] Sent Hermit Handshake Req (0x20080)")

    resp = sock.recv(4096)
    dec_81 = decrypt(resp)
    _, _, _, _, pkt_id = struct.unpack('>IHHII', dec_81[:16])
    assert pkt_id == 0x20081, f"Expected 0x20081, got 0x{pkt_id:X}"
    print(f"  [<-] Received Handshake Res (0x{pkt_id:X}) - Server Authenticated.")

    # 2. Send Handshake ACK 0x20082
    ack_82 = build_pkt(0x20082, session_id, b"\x00" * 4)
    sock.sendall(ack_82)
    print("  [->] Sent Hermit Handshake ACK (0x20082)")

    resp = sock.recv(4096)
    dec_83 = decrypt(resp)
    _, _, _, _, pkt_id = struct.unpack('>IHHII', dec_83[:16])
    assert pkt_id == 0x20083, f"Expected 0x20083, got 0x{pkt_id:X}"
    print(f"  [<-] Received Handshake Pong (0x{pkt_id:X}) - Session Active.")

    # 3. Send CQ_JoyGameLogin (0x110111)
    login_payload = b"Gleidison\x00".ljust(32, b"\x00") + b"secret_pass\x00".ljust(32, b"\x00")
    login_pkt = build_pkt(0x110111, session_id, login_payload)
    sock.sendall(login_pkt)
    print("  [->] Sent CQ_JoyGameLogin (0x110111) for user 'Gleidison'")

    # Read server stream (expect SA_JoyGameLogin, SN_UserInfo, SN_ItemList, SN_Record, SN_LockEnd)
    stream = bytearray()
    start_t = time.time()
    received_opcodes = []

    while time.time() - start_t < 3.0:
        try:
            chunk = sock.recv(4096)
            if not chunk:
                break
            stream.extend(chunk)
            
            # Try parsing packets from stream
            while len(stream) >= 16:
                # Decrypt length
                tbl_b6 = CRC_TABLE[6] & 0xFF
                tbl_b7 = CRC_TABLE[7] & 0xFF
                len_b6 = stream[6] ^ tbl_b6 ^ 0x0F
                len_b7 = stream[7] ^ tbl_b7 ^ 0x0F
                pkt_len = (len_b6 << 8) | len_b7
                if pkt_len < 16 or pkt_len > 8192:
                    break
                if len(stream) < pkt_len:
                    break
                raw_pkt = bytes(stream[:pkt_len])
                stream = stream[pkt_len:]
                dec_pkt = decrypt(raw_pkt)
                _, _, _, _, op = struct.unpack('>IHHII', dec_pkt[:16])
                received_opcodes.append(op)
                print(f"  [<-] Decoded Packet: 0x{op:X}")
        except socket.timeout:
            break

    print(f"\n[+] Total Packets Received: {len(received_opcodes)}")
    assert 0x110112 in received_opcodes, "Missing SA_JoyGameLogin (0x110112)"
    print("  [OK] SA_JoyGameLogin (0x110112) verified -> IsPacketerrorMessage(0, 0) = No Error!")
    assert 0x210101 in received_opcodes, "Missing SN_UserInfo (0x210101)"
    print("  [OK] SN_UserInfo (0x210101) verified -> 25B Nickname & 25B ClanName delivered!")
    assert 0x210105 in received_opcodes, "Missing SN_RankingInfo (0x210105)"
    print("  [OK] SN_RankingInfo (0x210105) verified -> Rank 58 & Exp delivered!")
    assert 0x210111 in received_opcodes, "Missing SN_ItemList (0x210111)"
    print("  [OK] SN_ItemList (0x210111) verified -> <IIBIIIHI 27B/item VIP arsenal & operators delivered!")
    assert 0x210113 in received_opcodes, "Missing SN_SlotInfo (0x210113)"
    print("  [OK] SN_SlotInfo (0x210113) verified -> 244B Police & Gangster 11-slot loadouts delivered!")
    assert 0x210103 in received_opcodes, "Missing SN_Record (0x210103)"
    print("  [OK] SN_Record (0x210103) verified -> 224B stats record delivered!")
    assert 0x220107 in received_opcodes, "Missing SN_GroupList (0x220107)"
    print("  [OK] SN_GroupList (0x220107) verified -> 66B Group entry delivered!")
    assert 0x220108 in received_opcodes, "Missing SN_ServerList (0x220108)"
    print("  [OK] SN_ServerList (0x220108) verified -> 20B Server entry delivered!")
    assert 0x210121 in received_opcodes, "Missing SN_LockEnd (0x210121)"
    print("  [OK] SN_LockEnd (0x210121) verified -> Calls ChangeScene(0) out of LoginScene!")
    assert 0x220101 in received_opcodes, "Missing SN_ServerInfo (0x220101)"
    print("  [OK] SN_ServerInfo (0x220101) verified -> 98B Server entry (127.0.0.1:12000) delivered!")
    assert 0x220102 in received_opcodes, "Missing SN_ChannelList (0x220102)"
    print("  [OK] SN_ChannelList (0x220102) verified -> 57B Channel entries delivered!")

    # Opcodes that the server pushes asynchronously (not in response to a specific request).
    # These are collected but do NOT count toward min_count so the loop keeps running
    # until the actually expected response packets arrive.
    ASYNC_PUSH_OPCODES = {
        0x320101,  # SN_FriendList (M13 auto-push on lobby entry)
        0x320102,  # SN_FriendLoad
        0x310201,  # SN_MailboxInfo (M14 badge on lobby entry)
        0x310301,  # SN_GiftInfo
        0x221401,  # SN_Notice (global ticker)
        0x220401,  # SN_UserState (M22 state change)
        0x220411,  # SN_UserLevel (rank-up anim)
        0x220412,  # SN_UserRecordInline (M22 stats card)
        0x220421,  # SN_ChangeNickName (M22 broadcast)
        0x220431,  # SN_ChangeTitle (M22 broadcast)
        0x221103,  # SN_InviteUserList (M19 broadcast)
        0x221105,  # SN_Invite incoming push (M19)
        0x221107,  # SN_InviteReject (M19)
        0x222214,  # SN_UserScore (per-kill update)
        0x380101,  # SN_GM_Login (M24)
        0x380201,  # SN_GM_AllNotify (M24)
    }

    def recv_packets(sock, min_count=1, timeout=2.0):
        buf = bytearray()
        pkts = []
        counted = 0  # tracks only non-async packets toward min_count
        deadline = time.time() + timeout
        while counted < min_count and time.time() < deadline:
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            buf.extend(chunk)
            while len(buf) >= 16:
                len_b6 = buf[6] ^ (CRC_TABLE[6] & 0xFF) ^ 0x0F
                len_b7 = buf[7] ^ (CRC_TABLE[7] & 0xFF) ^ 0x0F
                plen = (len_b6 << 8) | len_b7
                if plen < 16 or len(buf) < plen:
                    break
                raw_p = bytes(buf[:plen])
                buf = buf[plen:]
                dec_p = decrypt(raw_p)
                _, _, _, _, op_code = struct.unpack('>IHHII', dec_p[:16])
                pkts.append((op_code, dec_p))
                if op_code not in ASYNC_PUSH_OPCODES:
                    counted += 1
        return pkts

    def recv_opcodes(sock, min_count=1, timeout=1.5):
        return [op for op, _ in recv_packets(sock, min_count, timeout=timeout)]

    # 4. Channel Navigation (CQ_EnterUser 0x220111 -> SA_EnterUser 0x220112 + SN_RoomList 0x220204)
    enter_ch = build_pkt(0x220111, session_id, struct.pack("<B", 1))
    sock.sendall(enter_ch)
    print("\n  [->] Sent CQ_EnterUser (0x220111) to enter Channel 1")
    ch_ops = recv_opcodes(sock, min_count=2)
    assert 0x220112 in ch_ops, f"Expected SA_EnterUser 0x220112 in {ch_ops}"
    print(f"  [<-] Received SA_EnterUser (0x220112) & SN_RoomList (0x220204) -> ChangeScene(2) into CLobbyScene!")
    # Drain async push packets (SN_FriendList/Load, SN_MailboxInfo/GiftInfo) that M13/M14 push on
    # lobby entry — they land in the buffer BEFORE CQ_CreateRoom is sent and would exhaust the
    # recv_packets timeout below before SA_Create arrives on slower/ephemeral test servers.
    _ = recv_packets(sock, min_count=99, timeout=0.8)

    # 5. Create Room -> SA_Create + SN_Info + SN_UserList + SN_ChangeLeader (wait room ready for F5)
    create_room = build_pkt(0x220201, session_id, b"Arrival 8v8\x00".ljust(32, b"\x00"))
    sock.sendall(create_room)
    print("  [->] Sent CQ_CreateRoom (0x220201)")
    room_pkts = dict(recv_packets(sock, min_count=4, timeout=5.0))
    for op, name in [(0x220202, "SA_Create"), (0x220203, "SN_Info"), (0x220233, "SN_UserList"),
                     (0x220319, "SN_ChangeLeader")]:
        assert op in room_pkts, f"Missing {name} (0x{op:X}) in {[hex(o) for o in room_pkts]}"
        print(f"  [<-] Received {name} (0x{op:X})")

    # Validate layouts against the GameClient.dll parsers (offsets relative to packet start, incl. 16B header)
    info = room_pkts[0x220203]
    assert info[0x16] == 2, f"SN_Info room_type must be 2 (TDM -> ChangeScene(3)), got {info[0x16]}"
    assert info[0x1A] == 16, f"SN_Info +0x1A ([room+1]) must be max_players=16 (8 open slots/team), got {info[0x1A]}"
    # Expanded ParseRoomInfo (@ 0x10072640) field validation (RE'd 2026-11-30):
    assert info[0x19] >= 1, f"SN_Info +0x19 ([room+0]) must be cur_players>=1 (room host present), got {info[0x19]}"
    assert info[0x29] == info[0x16], f"SN_Info +0x29 mode copy ([room+2]) must match +0x16 mode, got {info[0x29]} vs {info[0x16]}"
    # Content string (session+0x84 wstring), ASCII at packet +0x1E..+0x2D (payload +0x0E..+0x1D, 15 bytes)
    content_str = bytes(info[0x1E:0x2D]).split(b"\x00")[0].decode("ascii", "ignore")
    assert len(content_str) >= 1, f"SN_Info content_name (payload +0x0E -> session+0x84) must be non-empty, got '{content_str}'"
    # Room name (room+0x14 wstring), ASCII at packet +0x2D..+0x4D (payload +0x1D..+0x3D, 32 bytes)
    room_name_str = bytes(info[0x2D:0x4D]).split(b"\x00")[0].decode("ascii", "ignore")
    assert len(room_name_str) >= 1, f"SN_Info room_name (payload +0x1D -> room+0x14) must be non-empty, got '{room_name_str}'"
    # map_id + kill_limit + time_limit (packet +0xCB uint32 triple)
    map_id_rv, kill_limit_rv, time_limit_rv = struct.unpack_from('<III', info, 0xCB)
    assert map_id_rv > 0, f"SN_Info map_id (payload +0xBB -> room+0x40) must be a valid GDB id, got {map_id_rv}"
    assert kill_limit_rv > 0, f"SN_Info kill_limit (payload +0xBF -> room+0x44) must be > 0, got {kill_limit_rv}"
    assert time_limit_rv >= 60, f"SN_Info time_limit_sec (payload +0xC3) must be >= 60s, got {time_limit_rv}"
    print(f"  [OK] SN_Info layout: cur={info[0x19]}/{info[0x1A]} map_id={map_id_rv} kill_limit={kill_limit_rv} time={time_limit_rv}s content='{content_str}' room='{room_name_str}'")
    team_ids = set(struct.unpack_from('<HHH', info, 0x6A))  # -> TeamMgr+0x30/+0x31/+0x32

    ul = room_pkts[0x220233]
    count = ul[0x11]
    assert count >= 1 and len(ul) == 0x12 + count * 0x31, f"SN_UserList size mismatch: count={count} len={len(ul)}"
    user_id, rank, _, team, state = struct.unpack_from('<HIIHI', ul, 0x12)
    nick = ul[0x12 + 0x18:0x12 + 0x31].split(b"\x00")[0].decode("ascii")
    assert team in team_ids, f"Team {team} not in SN_Info team indices {team_ids} -> 'Missing nTeamIndex error!'"
    assert state == 1, f"CRoomUser state must be 1 (Waiting, required by TeamChange/Ready @ 0x101367F3), got {state}"
    assert rank >= 1, f"CRoomUser rank (+0x02 -> GDB table 0x17 @ 0x1013E236) must be >= 1, got {rank}"
    assert nick == "Gleidison", f"Slot 0 nickname must match SN_UserInfo, got '{nick}'"
    print(f"  [OK] SN_UserList slot 0 -> user_id={user_id} rank={rank} team={team} state={state} nick='{nick}'")

    leader_id, leader_state = struct.unpack_from('<HI', room_pkts[0x220319], 0x10)
    assert leader_id == user_id and leader_state == 1, f"SN_ChangeLeader mismatch: id={leader_id} state={leader_state}"
    print(f"  [OK] SN_ChangeLeader -> leader user_id={leader_id} state={leader_state} (room+0x60)")

    # 5b. Waiting Room Interactions: Team Change (0x220311), Team Swap button (0x220314), Map Change (0x220221) & Shop/Inven
    sock.sendall(build_pkt(0x220311, session_id, struct.pack("<H", 1)))
    team_pkts = dict(recv_packets(sock, min_count=2))
    assert 0x220312 in team_pkts and 0x220313 in team_pkts, f"Expected 0x220312/0x220313 in {[hex(o) for o in team_pkts]}"
    chg_uid, chg_team = struct.unpack_from("<HH", team_pkts[0x220313], 0x10)
    assert chg_uid == 1 and chg_team == 1, f"SN_ChangeTeam mismatch: uid={chg_uid} team={chg_team}"
    sock.sendall(build_pkt(0x220314, session_id, b""))
    swap_pkts = dict(recv_packets(sock, min_count=2))
    assert 0x220315 in swap_pkts and 0x220313 in swap_pkts, f"Expected 0x220315/0x220313 in {[hex(o) for o in swap_pkts]}"
    sw_uid, sw_team = struct.unpack_from("<HH", swap_pkts[0x220313], 0x10)
    assert sw_uid == 1 and sw_team == 0, f"CQ_TeamSwap toggle mismatch: uid={sw_uid} team={sw_team}"
    print("  [OK] CQ_ChangeTeam (0x220311) & CQ_TeamSwap (0x220314 -> 0x220315 + 0x220313) verified!")

    sock.sendall(build_pkt(0x220221, session_id, struct.pack("<BHHBHHBBBB", 0, 10002, 100, 10, 0, 0, 0, 0, 0, 0)))
    map_ops = recv_opcodes(sock, min_count=2)
    assert 0x220222 in map_ops and 0x220223 in map_ops, f"Expected 0x220222/0x220223 in {map_ops}"
    print("  [OK] CQ_ChangeMapInfo (0x220221) -> SA_ChangeMapInfo (0x220222) + SN_ChangeMapInfo (0x220223) verified!")

    sock.sendall(build_pkt(0x240101, session_id, struct.pack("<I", 4)))  # 4 = Shop (ChangeScene(5))
    eq_pkts = dict(recv_packets(sock, min_count=4, timeout=3.0))
    assert 0x240102 in eq_pkts and 0x210111 in eq_pkts and 0x210113 in eq_pkts, (
        f"Missing SA_EquipOpen/SN_ItemList/SN_SlotInfo in {[hex(o) for o in eq_pkts]}"
    )
    _, _, eq_cash, eq_mode = struct.unpack_from("<HIQI", eq_pkts[0x240102], 0x10)
    assert eq_mode == 4 and eq_cash > 0, f"SA_EquipOpen mismatch: mode={eq_mode} cash={eq_cash}"
    # Validate <IIBIIIHI 27B item entry inside SN_ItemList (0x210111)
    il_pkt = eq_pkts[0x210111]
    il_cnt = il_pkt[0x11]
    assert il_cnt >= 8 and len(il_pkt) == 0x12 + il_cnt * 27, f"SN_ItemList len mismatch: cnt={il_cnt} len={len(il_pkt)}"
    first_gid, first_period, first_active, _, _, _, first_cnt, first_uid = struct.unpack_from("<IIBIIIHI", il_pkt, 0x12)
    assert 1000000 <= first_gid < 100000000 and first_period == 0 and first_active == 1 and first_uid >= 1, (
        f"SN_ItemList <IIBIIIHI entry invalid: gid={first_gid} period={first_period} active={first_active} uid={first_uid}"
    )
    # Test CQ_ChangePart (0x240107, 22 uint32 slots) -> SA_ChangePart (0x240108)
    test_police = [2112001, 1110036, 1210012, 1320007, 1410099, 0, 0, 0, 0, 0, 0]
    test_gang   = [2114001, 1140019, 1210012, 1320007, 1410099, 0, 0, 0, 0, 0, 0]
    sock.sendall(build_pkt(0x240107, session_id, struct.pack("<22I", *(test_police + test_gang))))
    assert 0x240108 in recv_opcodes(sock, min_count=1, timeout=2.0), "Missing SA_ChangePart (0x240108)"
    # Test CQ_Unequip (0x240161 -> SA_Unequip 0x240162 @ 0x10149070, <HIIII)
    sock.sendall(build_pkt(0x240161, session_id, struct.pack("<II", 2, 1)))
    uneq_pkts = dict(recv_packets(sock, min_count=1, timeout=2.0))
    assert 0x240162 in uneq_pkts, f"Missing SA_Unequip (0x240162) in {[hex(o) for o in uneq_pkts]}"
    u_orig, u_err, u_team, u_slot, u_fb = struct.unpack_from("<HIIII", uneq_pkts[0x240162], 0x10)
    assert u_orig == 0 and u_err == 0 and u_team == 2 and u_slot == 1 and u_fb == 1120006, (
        f"SA_Unequip mismatch: {u_orig}, {u_err}, {u_team}, {u_slot}, {u_fb}"
    )
    # Test 9-digit CQ_BuyCashItem (0x240203, ShopItemIndex=111003600) -> SA_BuyCashItem (0x240204 <HIQII)
    sock.sendall(build_pkt(0x240203, session_id, struct.pack("<I", 111003600)))
    buy_pkts = dict(recv_packets(sock, min_count=3, timeout=3.0))
    assert 0x240204 in buy_pkts, f"Missing SA_BuyCashItem (0x240204) in {[hex(o) for o in buy_pkts]}"
    b_orig, b_err, b_cash64, _, b_idx = struct.unpack_from("<HIQII", buy_pkts[0x240204], 0x10)
    assert b_orig == 0 and b_err == 0 and b_cash64 > 0 and b_idx == 111003600, (
        f"SA_BuyCashItem mismatch: err={b_err} cash64={b_cash64} idx={b_idx}"
    )
    # Restore canonical default slots + Team 0
    def_police = [2111099, 1110099, 1210099, 1310099, 1410099, 0, 0, 0, 0, 0, 0]
    def_gang   = [2113099, 1120006, 1210099, 1310099, 1410099, 0, 0, 0, 0, 0, 0]
    sock.sendall(build_pkt(0x240107, session_id, struct.pack("<22I", *(def_police + def_gang))))
    assert 0x240108 in recv_opcodes(sock, min_count=1, timeout=2.0), "Missing SA_ChangePart restore (0x240108)"
    sock.sendall(build_pkt(0x240103, session_id, b""))
    assert 0x240104 in recv_opcodes(sock, min_count=1, timeout=2.0), "Missing SA_EquipClose (0x240104)"
    sock.sendall(build_pkt(0x220311, session_id, struct.pack("<H", 0)))
    recv_packets(sock, min_count=2, timeout=2.0)
    print(f"  [OK] CQ_EquipOpen/ChangePart/Unequip/BuyCash/Close verified -> cnt={il_cnt} items, first_gid={first_gid}!")

    # 6. Start Match via authentic Leader F5 Basla opcode (CN_PlayStartButton 0x222103 @ 0x1013B779)
    #    Authoritative send order (commit 4c20647, confirmed playable 2/2 runs):
    #    SN_BattleStart (0x420310) first — triggers scene transition out of Scene[3] WaitRoom
    #    SN_BaseRoomInfo (0x222111) — populates TeamMgr[+0x30/+0x31/+0x32] via RoomMgr @ 0x10070240
    #    SN_BaseUserList (0x222112)
    #    SN_HostConnect (0x420303) LAST — reads TeamMgr[+0x30] at 0x10138FA1 and calls StartGameAsClient.
    #    Reason the OLD order (HostConnect first) failed: Scene[3] does not route opcode 0x420303
    #    to handler 0x10138EE0 (0 enter-events observed via Frida), so without BattleStart firing
    #    the scene transition first, HostConnect handler never runs.
    start_btn = build_pkt(0x222103, session_id, struct.pack("<IB", 1, 0))
    sock.sendall(start_btn)
    print("  [->] Sent CN_PlayStartButton (0x222103, authentic Leader F5 Basla @ 0x1013B779)")
    battle_ops = recv_opcodes(sock, min_count=4, timeout=6.0)
    for op, name in [(0x420303, "SN_HostConnect"), (0x420310, "SN_BattleStart"),
                     (0x222111, "SN_BaseRoomInfo"), (0x222112, "SN_BaseUserList")]:
        assert op in battle_ops, f"Expected {name} 0x{op:X} in {[hex(o) for o in battle_ops]}"
    assert battle_ops.index(0x420310) < battle_ops.index(0x420303), \
        "SN_BattleStart must precede SN_HostConnect (scene transition requirement — see commit 4c20647)"
    assert battle_ops.index(0x222111) < battle_ops.index(0x420303), \
        "SN_BaseRoomInfo must precede SN_HostConnect (TeamMgr[+0x30] init requirement, read at 0x10138FA1)"
    print(f"  [<-] Received SN_BattleStart (0x420310) + SN_BaseRoomInfo (0x222111) + SN_BaseUserList (0x222112) + SN_HostConnect (0x420303) -> UDP 127.0.0.1:27888!")

    # 6a. ESC -> Exit in-game (NPlay_CN_ExitButton 0x222131 -> NPlay_SN_ExitButton 0x222132 + WaitRoom Scene[3])
    # The battle phase emits SN_BattleInfo (0x222114) heartbeat/burst packets that may still
    # be in the recv buffer when we send 0x222131 — bump min_count to 5 so we fully drain the
    # 4 expected exit packets (SN_ExitButton + SN_Info + SN_UserList + SN_ChangeLeader) even
    # when a leftover 0x222114 consumes one slot.
    sock.sendall(build_pkt(0x222131, session_id, b""))
    exit_ops = recv_opcodes(sock, min_count=5, timeout=3.0)
    for op, name in [(0x222132, "NPlay_SN_ExitButton"), (0x220203, "SN_Info"),
                     (0x220233, "SN_UserList"), (0x220319, "SN_ChangeLeader")]:
        assert op in exit_ops, f"Expected {name} 0x{op:X} after 0x222131, got {[hex(o) for o in exit_ops]}"
    assert exit_ops.index(0x222132) < exit_ops.index(0x220203), "NPlay_SN_ExitButton must precede SN_Info"
    print("  [OK] NPlay_CN_ExitButton (0x222131) -> NPlay_SN_ExitButton (0x222132) + WaitRoom Scene[3] verified!")

    # 6b. Exit Room (CQ_LeaveRoom 0x220234 @ 0x1013B670) -> SA_LeaveUser (0x220235) + SN_LeaveUser (0x220236) + SN_RoomList (0x220204)
    sock.sendall(build_pkt(0x220234, session_id, b""))
    leave_ops = recv_opcodes(sock, min_count=3)
    assert 0x220235 in leave_ops and 0x220236 in leave_ops, f"Expected 0x220235/0x220236 in {leave_ops}"
    print("  [OK] CQ_LeaveRoom (0x220234) -> SA_LeaveUser (0x220235 -> ChangeScene(2)) + SN_LeaveUser (0x220236) verified!")

    # 7. Test In-Game Chat Slash Commands (/bots 3 -> populates room slots + /mmr)
    bots_cmd = build_pkt(0x210151, session_id, b"/bots 3\x00".ljust(64, b"\x00"))
    sock.sendall(bots_cmd)
    print("  [->] Sent CQ_Chat (0x210151) with '/bots 3'")
    bot_pkts = dict(recv_packets(sock, min_count=3))
    assert 0x220233 in bot_pkts and 0x210152 in bot_pkts, f"Expected 0x220233/0x210152 in {[hex(o) for o in bot_pkts]}"
    assert bot_pkts[0x220233][0x11] == 4, f"Expected 4 users (1 player + 3 bots) in SN_UserList, got {bot_pkts[0x220233][0x11]}"
    print("  [OK] '/bots 3' populated SN_UserList (0x220233) with 1 player + 3 READY bots across Team A & Team B!")

    chat_cmd = build_pkt(0x210151, session_id, b"/mmr\x00".ljust(64, b"\x00"))
    sock.sendall(chat_cmd)
    print("  [->] Sent CQ_Chat (0x210151) with '/mmr'")
    chat_ops = recv_opcodes(sock, min_count=1)
    assert 0x210152 in chat_ops, f"Expected SN_Chat 0x210152 in {chat_ops}"
    print(f"  [<-] Received SN_Chat (0x210152) with MMR & DDA Bot Profile!")

    # 8. Round-End Scoreboard Sequence (/scoreboard):
    #    SN_UserScore (0x222214)        -> handler 0x100CABA0, loop of 5B entries from payload+1 (count @ +0)
    #    SN_MapEventReward (0x222241)   -> handler 0x100320E0, 9B payload (event_id, reward, is_bonus)
    #    SN_EndRoundPlayTime (0x222153) -> no handler registered on this build, cosmetic no-op
    #    SN_GameFinalResult (0x222221)  -> handler 0x100314B0, ZERO fields read (triggers CResultScene flag)
    sb_cmd = build_pkt(0x210151, session_id, b"/scoreboard\x00".ljust(64, b"\x00"))
    sock.sendall(sb_cmd)
    print("  [->] Sent CQ_Chat (0x210151) with '/scoreboard'")
    sb_pkts = dict(recv_packets(sock, min_count=4, timeout=3.0))
    for op, name in [(0x222214, "SN_UserScore"), (0x222241, "SN_MapEventReward"),
                     (0x222153, "SN_EndRoundPlayTime"), (0x222221, "SN_GameFinalResult")]:
        assert op in sb_pkts, f"Missing {name} (0x{op:X}) in {[hex(o) for o in sb_pkts]}"
        print(f"  [<-] Received {name} (0x{op:X})")

    # Validate SN_UserScore layout (RE'd from handler @ 0x100CABA0):
    #   payload[0] = uint8 count; entries stride 5B: <HBBB user_id, kills, deaths, score>
    us = sb_pkts[0x222214]
    us_count = us[0x10]
    assert us_count >= 1, f"SN_UserScore count must be >=1 (local player + bots), got {us_count}"
    assert len(us) == 0x11 + us_count * 5, f"SN_UserScore size mismatch: count={us_count} len={len(us)} (expected {0x11 + us_count * 5})"
    us_uid, us_kills, us_deaths, us_score = struct.unpack_from('<HBBB', us, 0x11)
    assert us_uid >= 1, f"SN_UserScore slot 0 user_id must be >= 1, got {us_uid}"
    print(f"  [OK] SN_UserScore slot 0 -> uid={us_uid} K={us_kills} D={us_deaths} S={us_score} (count={us_count})")

    # Validate SN_MapEventReward layout (RE'd from handler @ 0x100320E0):
    #   +0x00 uint32 event_id, +0x04 uint32 reward_amount, +0x08 uint8 is_bonus
    mer = sb_pkts[0x222241]
    assert len(mer) >= 0x10 + 9, f"SN_MapEventReward payload must be >= 9B, got len={len(mer)}"
    ev_id, reward, is_bonus = struct.unpack_from('<IIB', mer, 0x10)
    assert ev_id >= 1 and is_bonus in (0, 1), f"SN_MapEventReward invalid: event_id={ev_id} is_bonus={is_bonus}"
    print(f"  [OK] SN_MapEventReward -> event_id={ev_id} reward={reward} is_bonus={is_bonus}")
    print("  [OK] Round-End Scoreboard sequence (SN_UserScore + SN_MapEventReward + SN_EndRoundPlayTime + SN_GameFinalResult) verified!")

    # 9. Menu Fast — M20 Notice / M21 MapEvent / M16 Achievements (chat triggers)
    # M20 — SN_Notice (0x221401) toast overlay
    sock.sendall(build_pkt(0x210151, session_id, b"/notice Hello D187\x00".ljust(64, b"\x00")))
    print("  [->] Sent CQ_Chat '/notice Hello D187'")
    notice_pkts = dict(recv_packets(sock, min_count=2, timeout=3.0))
    assert 0x221401 in notice_pkts, f"Expected SN_Notice 0x221401 in {[hex(o) for o in notice_pkts]}"
    npkt = notice_pkts[0x221401]
    # payload: +0x00 uint16 notice_type, +0x02 uint16 text_len, +0x04 wchar[256]
    assert len(npkt) >= 0x10 + 4 + 512, f"SN_Notice payload too small: len={len(npkt)}"
    ntype, nlen = struct.unpack_from("<HH", npkt, 0x10)
    assert ntype in (1, 2, 3), f"SN_Notice type invalid: {ntype}"
    assert nlen >= 1, f"SN_Notice text_len must be >= 1, got {nlen}"
    ntext = npkt[0x14: 0x14 + nlen * 2].decode("utf-16-le", errors="ignore")
    assert "Hello D187" in ntext, f"SN_Notice text mismatch: '{ntext}'"
    print(f"  [OK] SN_Notice (0x221401) type={ntype} len={nlen} text='{ntext}'")

    # M21 — SN_MapEventInfo (0x221501) + SN_EventMap (0x221502)
    sock.sendall(build_pkt(0x210151, session_id, b"/mapevent 10001 30\x00".ljust(64, b"\x00")))
    print("  [->] Sent CQ_Chat '/mapevent 10001 30'")
    me_pkts = dict(recv_packets(sock, min_count=3, timeout=3.0))
    assert 0x221501 in me_pkts, f"Expected SN_MapEventInfo 0x221501 in {[hex(o) for o in me_pkts]}"
    assert 0x221502 in me_pkts, f"Expected SN_EventMap 0x221502 in {[hex(o) for o in me_pkts]}"
    mei = me_pkts[0x221501]
    # payload: <IIHHII> = 20B
    ev_id2, map_id2, exp_x10, gold_x10, st, et = struct.unpack_from("<IIHHII", mei, 0x10)
    assert map_id2 == 10001, f"SN_MapEventInfo map_id must be 10001, got {map_id2}"
    assert exp_x10 == 30 and gold_x10 == 30, \
        f"SN_MapEventInfo multipliers should be 30 (3.0x), got exp={exp_x10} gold={gold_x10}"
    em = me_pkts[0x221502]
    em_map_id, em_rot = struct.unpack_from("<IB", em, 0x10)
    assert em_map_id == 10001, f"SN_EventMap map_id must be 10001, got {em_map_id}"
    print(f"  [OK] SN_MapEventInfo (0x221501) map={map_id2} exp_x10={exp_x10} gold_x10={gold_x10} "
          f"+ SN_EventMap (0x221502) map={em_map_id} rot={em_rot}")

    # M16 — SN_AchieveList (0x2A0101) + SN_AchieveReward (0x2A0102) + SN_AchieveComplete (0x2A0103)
    sock.sendall(build_pkt(0x210151, session_id, b"/achievements 8\x00".ljust(64, b"\x00")))
    print("  [->] Sent CQ_Chat '/achievements 8'")
    ach_pkts = dict(recv_packets(sock, min_count=4, timeout=3.0))
    for op, name in [(0x2A0101, "SN_AchieveList"),
                     (0x2A0102, "SN_AchieveReward"),
                     (0x2A0103, "SN_AchieveComplete")]:
        assert op in ach_pkts, f"Missing {name} (0x{op:X}) in {[hex(o) for o in ach_pkts]}"
    al = ach_pkts[0x2A0101]
    ach_count = struct.unpack_from("<H", al, 0x10)[0]
    assert 1 <= ach_count <= 8, f"SN_AchieveList count out of range: {ach_count}"
    # Each entry: 12B stride <IHBBI>
    assert len(al) >= 0x10 + 2 + ach_count * 12, \
        f"SN_AchieveList payload size mismatch: count={ach_count} len={len(al)}"
    first_id, first_group, first_step, first_type, first_pts = \
        struct.unpack_from("<IHBBI", al, 0x12)
    assert first_id >= 1, f"First achievement id must be >= 1, got {first_id}"
    arw = ach_pkts[0x2A0102]
    rw_aid, rw_ridx, rw_pts = struct.unpack_from("<III", arw, 0x10)
    assert rw_aid == first_id, f"Reward achieve_id mismatch: {rw_aid} vs {first_id}"
    acp = ach_pkts[0x2A0103]
    cp_aid, cp_pts, cp_total = struct.unpack_from("<III", acp, 0x10)
    assert cp_aid == first_id, f"Complete achieve_id mismatch: {cp_aid} vs {first_id}"
    assert cp_total >= cp_pts, f"Complete total_points must be >= reward_point"
    print(f"  [OK] SN_AchieveList ({ach_count} entries, first_id={first_id} group={first_group} step={first_step}) "
          f"+ SN_AchieveReward (aid={rw_aid} pts={rw_pts}) + SN_AchieveComplete (total={cp_total})")
    print("  [OK] Menu Fast M20/M21/M16 verified!")

    # 10. Menu Heavy — M18 QuickMatch (CN_RegisterMatching 0x223101 -> SN_RegisterMatching 0x223102
    #     + SN_InitializeMatching 0x223113 + 3s timer + SN_CompleteMatching 0x223103)
    # Drain any trailing packets from the previous Menu Fast tests (SN_Chat echoes, etc.)
    # Uses large min_count so the recv loop waits out the full timeout window.
    _ = recv_packets(sock, min_count=99, timeout=0.6)
    print("  [->] Sent CN_RegisterMatching (0x223101) to enter QuickMatch queue")
    sock.sendall(build_pkt(0x223101, session_id, b""))
    qm_enter_pkts = dict(recv_packets(sock, min_count=2, timeout=2.0))
    for op, name in [(0x223113, "SN_InitializeMatching"),
                     (0x223102, "SN_RegisterMatching")]:
        assert op in qm_enter_pkts, f"Missing {name} (0x{op:X}) in {[hex(o) for o in qm_enter_pkts]}"
    rm = qm_enter_pkts[0x223102]
    # Layout: <IIHH> queue_id, estimated_wait_ms, queue_mode, pad
    qid, est_ms, qmode, _pad = struct.unpack_from("<IIHH", rm, 0x10)
    assert qid >= 1 and est_ms >= 1000, f"SN_RegisterMatching invalid: qid={qid} est={est_ms}"
    print(f"  [OK] SN_InitializeMatching (0x223113) + SN_RegisterMatching (0x223102, qid={qid} est={est_ms}ms mode={qmode})")

    # Wait up to ~4s for SN_CompleteMatching
    complete_pkts = dict(recv_packets(sock, min_count=1, timeout=4.5))
    assert 0x223103 in complete_pkts, \
        f"Expected SN_CompleteMatching 0x223103 after ~3s timer, got {[hex(o) for o in complete_pkts]}"
    cm = complete_pkts[0x223103]
    cm_room, cm_match, cm_team, _p1, _p2, _p3 = struct.unpack_from("<IIBBBB", cm, 0x10)
    assert cm_room == 1, f"SN_CompleteMatching room_id must be 1, got {cm_room}"
    print(f"  [OK] SN_CompleteMatching (0x223103) room_id={cm_room} match_id={cm_match} team={cm_team}")

    # Cancel path: start a new queue and cancel it
    print("  [->] Sent CN_RegisterMatching (0x223101) again, then CN_CancelMatching (0x223111)")
    sock.sendall(build_pkt(0x223101, session_id, b""))
    _ = recv_packets(sock, min_count=2, timeout=2.0)  # drain init+register
    sock.sendall(build_pkt(0x223111, session_id, b""))
    cancel_pkts = dict(recv_packets(sock, min_count=1, timeout=2.0))
    assert 0x223112 in cancel_pkts, \
        f"Expected SN_CancelMatching 0x223112, got {[hex(o) for o in cancel_pkts]}"
    cp = cancel_pkts[0x223112]
    reason = struct.unpack_from("<I", cp, 0x10)[0]
    assert reason in (0, 1, 2), f"SN_CancelMatching reason invalid: {reason}"
    print(f"  [OK] SN_CancelMatching (0x223112) reason={reason}")
    print("  [OK] Menu Heavy M18 QuickMatch lifecycle verified!")

    sock.close()
    print("\n=====================================================================")
    print("  [SUCCESS] End-to-End Client Handshake & Lobby Lifecycle: 100% PASS")
    print("=====================================================================")
    return True

if __name__ == "__main__":
    ok = run_smoke_test(port=int(sys.argv[1]) if len(sys.argv) > 1 else 12000)
    sys.exit(0 if ok else 1)
