"""Integração dos handlers "Menu Heavy" (M18 QuickMatch).

Cobre o ciclo:
  - CN_RegisterMatching (0x223101) -> SN_InitializeMatching (0x223113) +
    SN_RegisterMatching (0x223102)
  - ~3s depois -> SN_CompleteMatching (0x223103)
  - caminho de cancelamento: CN_CancelMatching (0x223111) -> SN_CancelMatching (0x223112)

Também valida que, em um segundo ciclo, podemos enviar 0x223111 antes do
timer disparar e receber 0x223112 em tempo hábil.
"""
from __future__ import annotations

import struct

import pytest

from tests.fixtures import build_wire_pkt, connect_and_login


pytestmark = [pytest.mark.integration]


def test_quickmatch_register_and_complete(mock_server_subprocess):
    port, _ = mock_server_subprocess
    s, reader, sid = connect_and_login(port)
    try:
        s.sendall(build_wire_pkt(0x223101, sid, b""))
        enter = dict(reader.recv_packets(min_count=2, timeout=2.5))
        for op, name in [(0x223113, "SN_InitializeMatching"), (0x223102, "SN_RegisterMatching")]:
            assert op in enter, f"faltou {name} em {[hex(o) for o in enter]}"
        rm = enter[0x223102]
        qid, est, qmode, _pad = struct.unpack_from("<IIHH", rm, 0x10)
        assert qid >= 1 and est >= 1000

        # espera o timer de 3s do mock (SN_CompleteMatching)
        complete = dict(reader.recv_packets(min_count=1, timeout=5.0))
        assert 0x223103 in complete, f"faltou SN_CompleteMatching em {[hex(o) for o in complete]}"
        cm = complete[0x223103]
        room, match, team, _p1, _p2, _p3 = struct.unpack_from("<IIBBBB", cm, 0x10)
        assert room >= 1
    finally:
        s.close()


def test_quickmatch_cancel_before_timer(mock_server_subprocess):
    port, _ = mock_server_subprocess
    s, reader, sid = connect_and_login(port)
    try:
        # novo ciclo de queue
        s.sendall(build_wire_pkt(0x223101, sid, b""))
        _ = reader.recv_packets(min_count=2, timeout=2.0)
        # cancela imediatamente
        s.sendall(build_wire_pkt(0x223111, sid, b""))
        cancel = dict(reader.recv_packets(min_count=1, timeout=2.0))
        assert 0x223112 in cancel, f"faltou SN_CancelMatching em {[hex(o) for o in cancel]}"
        (reason,) = struct.unpack_from("<I", cancel[0x223112], 0x10)
        assert reason in (0, 1, 2)
    finally:
        s.close()
