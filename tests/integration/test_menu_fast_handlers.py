"""Integração dos handlers "Menu Fast" (M20 Notice, M21 MapEvent, M16 Achievements).

Envia os slash commands correspondentes via CQ_Chat (0x210151) e verifica
que o mock retorna os opcodes esperados com o payload mínimo coerente.
"""
from __future__ import annotations

import struct

import pytest

from tests.fixtures import connect_and_login, send_chat


pytestmark = [pytest.mark.integration]


def test_notice_command_emits_0x221401(mock_server_subprocess):
    port, _ = mock_server_subprocess
    s, reader, sid = connect_and_login(port)
    try:
        send_chat(s, sid, "/notice Hello D187")
        pkts = dict(reader.recv_packets(min_count=2, timeout=3.0))
        assert 0x221401 in pkts, f"esperava SN_Notice, veio {[hex(o) for o in pkts]}"
        n = pkts[0x221401]
        # layout: +0x00 type u16 LE, +0x02 len u16 LE, +0x04 wchar[256]
        ntype, nlen = struct.unpack_from("<HH", n, 0x10)
        assert ntype in (1, 2, 3)
        assert nlen >= 1
        text = n[0x14 : 0x14 + nlen * 2].decode("utf-16-le", errors="ignore")
        assert "Hello D187" in text
    finally:
        s.close()


def test_mapevent_command_emits_0x221501_and_0x221502(mock_server_subprocess):
    port, _ = mock_server_subprocess
    s, reader, sid = connect_and_login(port)
    try:
        send_chat(s, sid, "/mapevent 10001 30")
        pkts = dict(reader.recv_packets(min_count=3, timeout=3.0))
        assert 0x221501 in pkts, f"faltou SN_MapEventInfo em {[hex(o) for o in pkts]}"
        assert 0x221502 in pkts, f"faltou SN_EventMap em {[hex(o) for o in pkts]}"
        mei = pkts[0x221501]
        _ev, map_id, exp_x10, gold_x10, _st, _et = struct.unpack_from("<IIHHII", mei, 0x10)
        assert map_id == 10001
        assert exp_x10 == 30 and gold_x10 == 30
    finally:
        s.close()


def test_achievements_command_emits_full_m16_trio(mock_server_subprocess):
    port, _ = mock_server_subprocess
    s, reader, sid = connect_and_login(port)
    try:
        send_chat(s, sid, "/achievements 8")
        pkts = dict(reader.recv_packets(min_count=4, timeout=3.0))
        for op, name in [
            (0x2A0101, "SN_AchieveList"),
            (0x2A0102, "SN_AchieveReward"),
            (0x2A0103, "SN_AchieveComplete"),
        ]:
            assert op in pkts, f"faltou {name} (0x{op:X}) em {[hex(o) for o in pkts]}"
        al = pkts[0x2A0101]
        cnt = struct.unpack_from("<H", al, 0x10)[0]
        assert 1 <= cnt <= 8
    finally:
        s.close()
