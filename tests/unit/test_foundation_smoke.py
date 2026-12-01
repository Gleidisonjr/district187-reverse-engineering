"""Transient fixture smoke test (Agent A - Foundation).

This file validates that the root ``conftest.py`` fixtures actually resolve.
It exists only to prove the foundation; Agent B can replace it.
"""
from __future__ import annotations

import socket

import pytest


@pytest.mark.unit
def test_project_paths_exist(project_root, scripts_dir, targets_d187_dir):
    assert project_root.is_dir()
    assert (scripts_dir / "d187_protocol.py").is_file()
    assert targets_d187_dir.is_dir()


@pytest.mark.unit
def test_hermit_cipher_fixture(hermit_cipher):
    instance = hermit_cipher(0x0F)
    assert instance is not None


@pytest.mark.unit
def test_free_tcp_port_is_bindable(free_tcp_port):
    assert 1024 <= free_tcp_port <= 65535
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", free_tcp_port))
