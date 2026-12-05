"""Suporte a PCAPNG (formato novo do pktmon convert)."""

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


def test_pcapng_end_to_end(tmp_path, decoder_script_path):
    pcap = str(tmp_path / "ng.pcapng")
    out = str(tmp_path / "ng.jsonl")
    pkts = [
        HermitFrame("C2S", 0x110111, b"\xAA" * 4),
        HermitFrame("S2C", 0x110112, b"\x00" * 40),
        HermitFrame("S2C", 0x210121, b""),
    ]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap, format="pcapng")
    res = subprocess.run(
        [sys.executable, decoder_script_path, pcap,
         "--output", out, "--server-ip", SRV_IP, "--port", str(SRV_PORT)],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert res.returncode == 0, res.stderr
    recs = [json.loads(ln) for ln in open(out, encoding="utf-8")]
    opcodes = {r["opcode"] for r in recs}
    assert opcodes == {0x110111, 0x110112, 0x210121}


def test_pcapng_shb_recognized(tmp_path, decoder_module):
    pcap = str(tmp_path / "ng_only.pcapng")
    pkts = [HermitFrame("C2S", 0x110111, b"\x00" * 4)]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap, format="pcapng")
    r = decoder_module.PcapReader(pcap)
    assert r._kind == "pcapng"
    r.close()


def test_pcapng_interface_linktype_captured(tmp_path, decoder_module):
    pcap = str(tmp_path / "ng_iface.pcapng")
    pkts = [HermitFrame("C2S", 0x110111, b"\xff" * 4)]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap, format="pcapng")
    r = decoder_module.PcapReader(pcap)
    frames = list(r)
    r.close()
    # Deve vir com linktype 1 (Ethernet) do IDB.
    assert all(lt == 1 for _ts, lt, _raw in frames)
    assert len(frames) == 1
