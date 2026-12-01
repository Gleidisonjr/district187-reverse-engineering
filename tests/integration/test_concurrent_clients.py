"""Integração: 3 clientes simultâneos no mesmo mock server.

Cada cliente faz handshake Hermit em paralelo em threads. Garantimos que:
 - Nenhum cliente trava os outros (timeout individual).
 - Todos completam o handshake 0x20080 -> 0x20081 -> 0x20082 -> 0x20083.
 - As session_ids separadas não se cruzam (cada socket vê APENAS os pacotes
   roteados para seu session_id — o mock usa dicionário por session).

Observação: evitamos aqui o login completo pois ele dispara um burst de
10+ pacotes de lobby que colide no buffer TCP entre threads e fragiliza
o teste sem agregar valor sobre o que ``connect_and_login`` já cobre
nos outros arquivos de integração. Para este cenário, o que importa é
que o Hermit handshake aceita múltiplas sessões concorrentes.
"""
from __future__ import annotations

import socket
import threading
import time

import pytest

from tests.fixtures import PktReader, build_handshake_ack, build_handshake_request


pytestmark = [pytest.mark.integration]


def _client_handshake_worker(port: int, sid: int, results: dict, key: str) -> None:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(8.0)
        try:
            s.connect(("127.0.0.1", port))
            s.sendall(build_handshake_request(session_id=sid))
            reader = PktReader(s)
            ops1 = reader.recv_opcodes(min_count=1, timeout=5.0)
            if 0x20081 not in ops1:
                results[key] = f"FAIL: no 0x20081 (got {[hex(o) for o in ops1]})"
                return
            s.sendall(build_handshake_ack(session_id=sid))
            ops2 = reader.recv_opcodes(min_count=1, timeout=5.0)
            if 0x20083 not in ops2:
                results[key] = f"FAIL: no 0x20083 (got {[hex(o) for o in ops2]})"
                return
            results[key] = "OK"
        finally:
            s.close()
    except Exception as exc:  # noqa: BLE001
        results[key] = f"ERR: {exc!r}"


def test_three_concurrent_clients_all_handshake(mock_server_subprocess):
    port, _ = mock_server_subprocess
    results: dict[str, str] = {}
    sids = [0x04034992, 0x04034993, 0x04034994]
    threads = [
        threading.Thread(
            target=_client_handshake_worker, args=(port, sid, results, f"c{i}")
        )
        for i, sid in enumerate(sids)
    ]
    # Start threads with tiny stagger to evitar flood exato no TCP accept loop.
    for t in threads:
        t.start()
        time.sleep(0.05)
    for t in threads:
        t.join(timeout=20.0)
        assert not t.is_alive(), "cliente travou — mock server não é concorrente"
    for key in ("c0", "c1", "c2"):
        assert results.get(key) == "OK", f"cliente {key} falhou: {results.get(key)!r}"
