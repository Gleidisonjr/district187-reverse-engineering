"""Confirma que o decoder marca opcodes das familias zero-handler
(NGuild, NMailBox, etc.) como `handled_by_mock_server=False` e os lista
como NOVOS na saida stdout."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from .fixtures.synthetic_pcap import HermitFrame, make_pcap

pytestmark = pytest.mark.capture

SRV_IP = "179.61.147.154"
SRV_PORT = 13000


# Opcodes conhecidos de familias zero-handler extraidos do schema.
# Esses pacotes NAO tem handler no mock server e devem ser sinalizados.
ZERO_HANDLER_SAMPLES = {
    0x2A0101,  # NGuild_* (familia NGuild, 66 opcodes, 0 handlers)
    0x2B0101,  # NMailBox_*  (familia NMailBox, 17 opcodes, 0 handlers)
    0x2C0101,  # NMessanger_*
    0x2D0101,  # NTournament_*
}


def test_zero_handler_opcodes_flagged_in_jsonl(tmp_path, decoder_script_path):
    pcap = str(tmp_path / "zero.pcap")
    out = str(tmp_path / "zero.jsonl")
    pkts = [HermitFrame("S2C", op, b"\x00" * 8)
            for op in sorted(ZERO_HANDLER_SAMPLES)]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap)

    res = subprocess.run(
        [sys.executable, decoder_script_path, pcap,
         "--output", out, "--server-ip", SRV_IP, "--port", str(SRV_PORT)],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert res.returncode == 0, res.stderr

    recs = [json.loads(ln) for ln in open(out, encoding="utf-8")]
    assert len(recs) == len(ZERO_HANDLER_SAMPLES)
    for r in recs:
        assert r["opcode"] in ZERO_HANDLER_SAMPLES
        assert r["handled_by_mock_server"] is False, (
            f"opcode 0x{r['opcode']:X} marcado como handled mas deveria "
            f"estar na lista de novos"
        )


def test_novos_section_in_stdout(tmp_path, decoder_script_path):
    """O resumo stdout deve conter a secao [NOVOS] para opcodes sem handler."""
    pcap = str(tmp_path / "novo.pcap")
    out = str(tmp_path / "novo.jsonl")
    pkts = [HermitFrame("S2C", 0x2A0101, b"\x00" * 8)]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap)
    res = subprocess.run(
        [sys.executable, decoder_script_path, pcap,
         "--output", out, "--server-ip", SRV_IP, "--port", str(SRV_PORT)],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert res.returncode == 0, res.stderr
    assert "[NOVOS]" in res.stdout
    assert "0x002A0101" in res.stdout or "0x2A0101" in res.stdout


def test_handled_opcodes_not_in_novos(tmp_path, decoder_script_path):
    """Opcodes COM handler no mock server nao devem aparecer em [NOVOS]."""
    pcap = str(tmp_path / "ok.pcap")
    out = str(tmp_path / "ok.jsonl")
    # 0x20080 e PACKET_HERMIT_HANDSHAKE_REQ -- esta no decoder internal map
    # como meta. 0x110111 esta handled no mock server.
    pkts = [HermitFrame("C2S", 0x110111, b"\x00" * 4)]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap)
    res = subprocess.run(
        [sys.executable, decoder_script_path, pcap,
         "--output", out, "--server-ip", SRV_IP, "--port", str(SRV_PORT)],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert res.returncode == 0, res.stderr

    recs = [json.loads(ln) for ln in open(out, encoding="utf-8")]
    (r,) = recs
    assert r["opcode"] == 0x110111
    assert r["handled_by_mock_server"] is True
