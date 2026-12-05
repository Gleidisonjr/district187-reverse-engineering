"""Testes unitários dos builders ``build_*_hermit`` do mock server.

Carrega ``scripts/d187-mock-server.py`` como módulo (apesar do hífen),
chama cada builder, decifra o wire e valida tamanho do payload e
offsets de campos conhecidos (RE'd em ``GameClient.dll``).

Todos os builders aqui produzem pacotes cifrados com o layout:

    [0..3]  CRC32 BE
    [4..5]  flags       (u16 BE)
    [6..7]  total_len   (u16 BE, inclui os 4B do CRC)
    [8..11] session_id  (u32 BE)
    [12..15] packet_id  (u32 BE) == opcode
    [16..]  payload (len = total_len - 16, mas nota: os 4B do CRC também
             contam no wire, então payload_len = len(wire) - 16)

Nos testes abaixo, como decifrar não altera o tamanho, calculamos
``payload_len = len(wire) - 16``.
"""
from __future__ import annotations

import struct

import pytest

from tests.fixtures import decrypt_wire, load_mock_server_module


pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def mock_server():
    """Carrega o módulo do mock server uma vez por sessão de teste."""
    return load_mock_server_module()


# ---------------------------------------------------------------------------
# SN_Notice 0x221401 — payload fixo de 516B (type u16 + len u16 + wchar[256])
# ---------------------------------------------------------------------------
def test_notice_payload_is_516_bytes(mock_server):
    wire = mock_server.build_sn_notice_hermit(session_id=1, text="Hello D187", notice_type=1)
    payload_len = len(wire) - 16
    assert payload_len == 516, f"SN_Notice payload deve ser 516B, veio {payload_len}B"


def test_notice_opcode_is_0x221401(mock_server):
    wire = mock_server.build_sn_notice_hermit(session_id=1, text="x", notice_type=2)
    dec = decrypt_wire(wire)
    opcode = struct.unpack(">I", dec[12:16])[0]
    assert opcode == 0x221401


def test_notice_utf16le_text_roundtrip(mock_server):
    text = "Hello D187"
    wire = mock_server.build_sn_notice_hermit(session_id=1, text=text, notice_type=3)
    dec = decrypt_wire(wire)
    ntype, nlen = struct.unpack_from("<HH", dec, 0x10)
    assert ntype == 3
    assert nlen == len(text)
    recovered = dec[0x14 : 0x14 + nlen * 2].decode("utf-16-le")
    assert recovered == text


# ---------------------------------------------------------------------------
# SN_MapEventInfo 0x221501 — payload fixo de 20B (<IIHHII>)
# ---------------------------------------------------------------------------
def test_map_event_info_payload_is_20_bytes(mock_server):
    wire = mock_server.build_sn_map_event_info_hermit(
        session_id=1, event_id=42, map_id=10001,
        exp_multiplier_x10=30, gold_multiplier_x10=30,
    )
    payload_len = len(wire) - 16
    assert payload_len == 20


def test_map_event_info_fields_roundtrip(mock_server):
    wire = mock_server.build_sn_map_event_info_hermit(
        session_id=1, event_id=7, map_id=10057,
        exp_multiplier_x10=25, gold_multiplier_x10=15,
        start_ts=1000, end_ts=2000,
    )
    dec = decrypt_wire(wire)
    event_id, map_id, exp_x10, gold_x10, st, et = struct.unpack_from("<IIHHII", dec, 0x10)
    assert (event_id, map_id, exp_x10, gold_x10, st, et) == (7, 10057, 25, 15, 1000, 2000)


# ---------------------------------------------------------------------------
# SN_AchieveReward 0x2A0102 e SN_AchieveComplete 0x2A0103 — opcodes corretos
# ---------------------------------------------------------------------------
def test_achieve_reward_opcode_and_fields(mock_server):
    wire = mock_server.build_sn_achieve_reward_hermit(
        session_id=1, achieve_id=100, reward_idx=5, reward_point=250, mail_text="GG",
    )
    dec = decrypt_wire(wire)
    opcode = struct.unpack(">I", dec[12:16])[0]
    assert opcode == 0x2A0102  # SN_AchieveReward (M16 Reward 2)
    aid, ridx, rpt, tlen = struct.unpack_from("<IIIH", dec, 0x10)
    assert (aid, ridx, rpt) == (100, 5, 250)
    assert tlen == 2  # "GG" tem 2 chars


def test_achieve_complete_opcode_and_payload(mock_server):
    wire = mock_server.build_sn_achieve_complete_hermit(
        session_id=1, achieve_id=200, reward_point=500, total_points=9999,
    )
    dec = decrypt_wire(wire)
    opcode = struct.unpack(">I", dec[12:16])[0]
    assert opcode == 0x2A0103  # SN_AchieveComplete (M16 Complete 3)
    payload_len = len(wire) - 16
    assert payload_len == 12  # <III> = 12B
    aid, rpt, total = struct.unpack_from("<III", dec, 0x10)
    assert (aid, rpt, total) == (200, 500, 9999)


# ---------------------------------------------------------------------------
# SN_UserScore 0x222214 — payload = 1 (count) + N*5 (entries)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("n_entries", [1, 2, 5, 16])
def test_user_score_payload_size_1_plus_5N(mock_server, n_entries):
    entries = [
        {"user_id": i + 1, "kills": i, "deaths": i, "score": i} for i in range(n_entries)
    ]
    wire = mock_server.build_user_score_hermit(
        session_id=1, user_data={"id": 1, "kills": 0, "deaths": 0, "headshots": 0},
        entries=entries,
    )
    payload_len = len(wire) - 16
    assert payload_len == 1 + n_entries * 5
    dec = decrypt_wire(wire)
    count = dec[0x10]
    assert count == n_entries


def test_user_score_first_entry_layout(mock_server):
    entries = [{"user_id": 1001, "kills": 7, "deaths": 2, "score": 3}]
    wire = mock_server.build_user_score_hermit(
        session_id=1, user_data={"id": 1}, entries=entries,
    )
    dec = decrypt_wire(wire)
    uid, k, d, s = struct.unpack_from("<HBBB", dec, 0x11)
    assert (uid, k, d, s) == (1001, 7, 2, 3)


# ---------------------------------------------------------------------------
# SN_QuickMatch família 0x223101..3 (0x223102, 0x223103, 0x223112, 0x223113)
# ---------------------------------------------------------------------------
def test_register_matching_opcode_and_size(mock_server):
    wire = mock_server.build_sn_register_matching_hermit(
        session_id=1, queue_id=7, estimated_wait_ms=3000, queue_mode=0,
    )
    dec = decrypt_wire(wire)
    opcode = struct.unpack(">I", dec[12:16])[0]
    assert opcode == 0x223102
    assert (len(wire) - 16) == 12  # <IIHH>
    qid, est, qmode, pad = struct.unpack_from("<IIHH", dec, 0x10)
    assert (qid, est, qmode, pad) == (7, 3000, 0, 0)


def test_initialize_matching_is_empty_payload(mock_server):
    wire = mock_server.build_sn_initialize_matching_hermit(session_id=1)
    dec = decrypt_wire(wire)
    opcode = struct.unpack(">I", dec[12:16])[0]
    assert opcode == 0x223113
    assert (len(wire) - 16) == 0


def test_complete_matching_fields(mock_server):
    wire = mock_server.build_sn_complete_matching_hermit(
        session_id=1, room_id=42, match_id=99, team_assign=1,
    )
    dec = decrypt_wire(wire)
    opcode = struct.unpack(">I", dec[12:16])[0]
    assert opcode == 0x223103
    assert (len(wire) - 16) == 12  # <IIBBBB>
    room, match, team, p1, p2, p3 = struct.unpack_from("<IIBBBB", dec, 0x10)
    assert (room, match, team, p1, p2, p3) == (42, 99, 1, 0, 0, 0)


def test_cancel_matching_fields(mock_server):
    wire = mock_server.build_sn_cancel_matching_hermit(session_id=1, reason_code=2)
    dec = decrypt_wire(wire)
    opcode = struct.unpack(">I", dec[12:16])[0]
    assert opcode == 0x223112
    assert (len(wire) - 16) == 4  # <I>
    (reason,) = struct.unpack_from("<I", dec, 0x10)
    assert reason == 2


# ---------------------------------------------------------------------------
# SN_Info 0x220203 — 224B payload com cur_players, content, room_name, kill_limit
# ---------------------------------------------------------------------------
def test_sn_info_payload_is_224_bytes(mock_server):
    wire = mock_server.build_room_info_hermit(
        session_id=1, room_id=1, room_name="UnitRoom",
        map_id=10057, max_players=16, mode=2,
        content_name="TDM", time_limit_sec=600, cur_players=3, kill_limit=50,
    )
    assert (len(wire) - 16) == 224


def test_sn_info_cur_players_field(mock_server):
    wire = mock_server.build_room_info_hermit(
        session_id=1, cur_players=5, max_players=16, mode=2,
    )
    dec = decrypt_wire(wire)
    # cur_players vive em payload[+0x09] -> packet offset 0x19
    assert dec[0x19] == 5


def test_sn_info_content_string(mock_server):
    wire = mock_server.build_room_info_hermit(
        session_id=1, content_name="TDM", mode=2,
    )
    dec = decrypt_wire(wire)
    # content @ packet +0x1E..+0x2D (15B ASCII NUL-term)
    content = bytes(dec[0x1E:0x2D]).split(b"\x00")[0].decode("ascii")
    assert content == "TDM"


def test_sn_info_room_name_field(mock_server):
    wire = mock_server.build_room_info_hermit(
        session_id=1, room_name="AgentB_Room", mode=2,
    )
    dec = decrypt_wire(wire)
    # room_name @ packet +0x2D..+0x4D (32B ASCII NUL-term)
    rname = bytes(dec[0x2D:0x4D]).split(b"\x00")[0].decode("ascii")
    assert rname == "AgentB_Room"


def test_sn_info_map_id_and_kill_limit(mock_server):
    wire = mock_server.build_room_info_hermit(
        session_id=1, map_id=10057, kill_limit=75, time_limit_sec=900, mode=2,
    )
    dec = decrypt_wire(wire)
    # map_id/kill_limit/time_limit @ packet +0xCB (uint32 triple)
    map_id, kill_limit, time_limit = struct.unpack_from("<III", dec, 0xCB)
    assert (map_id, kill_limit, time_limit) == (10057, 75, 900)


def test_sn_info_mode_2_tdm(mock_server):
    wire = mock_server.build_room_info_hermit(session_id=1, mode=2, max_players=16)
    dec = decrypt_wire(wire)
    assert dec[0x16] == 2  # mode @ +0x06 payload
    assert dec[0x29] == 2  # mode copy @ +0x19 payload


def test_sn_info_max_players(mock_server):
    wire = mock_server.build_room_info_hermit(session_id=1, mode=2, max_players=16)
    dec = decrypt_wire(wire)
    assert dec[0x1A] == 16  # max_players @ +0x0A payload
