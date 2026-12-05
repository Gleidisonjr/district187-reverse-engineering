"""Executa `d187_decrypt_pcap.py` via subprocess com PCAP sintetico e
valida o JSONL resultante."""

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


def _run_decoder(script: str, pcap: str, output: str, *, port: int = SRV_PORT):
    cmd = [
        sys.executable, script, pcap,
        "--output", output,
        "--server-ip", SRV_IP, "--port", str(port),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                         timeout=30)
    return res


def test_decoder_cli_runs_cleanly(tmp_path, decoder_script_path):
    pcap = str(tmp_path / "simple.pcap")
    out = str(tmp_path / "out.jsonl")
    pkts = [
        HermitFrame("C2S", 0x110111, b"\x00" * 16),
        HermitFrame("S2C", 0x110112,
                    b"\x00\x00" + b"\xE9\x03\x00\x00" + b"\x00" * 32),
    ]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap)
    res = _run_decoder(decoder_script_path, pcap, out)
    assert res.returncode == 0, res.stderr
    assert os.path.exists(out)
    assert "Pacotes Hermit decodificados" in res.stdout


def test_decoder_jsonl_schema(tmp_path, decoder_script_path):
    pcap = str(tmp_path / "schema.pcap")
    out = str(tmp_path / "schema.jsonl")
    pkts = [
        HermitFrame("C2S", 0x110111, b"\x01" * 4),
        HermitFrame("S2C", 0x110112, b"\x00" * 40),
        HermitFrame("S2C", 0x210121, b""),
    ]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap)
    res = _run_decoder(decoder_script_path, pcap, out)
    assert res.returncode == 0, res.stderr

    recs = [json.loads(ln) for ln in open(out, encoding="utf-8")]
    assert len(recs) == 3

    required_fields = {
        "ts_iso", "stream", "direction", "stream_offset",
        "opcode", "opcode_hex", "opcode_name",
        "handled_by_mock_server", "length", "payload_hex", "payload_b64",
    }
    for r in recs:
        missing = required_fields - set(r.keys())
        assert not missing, f"faltou {missing} em {r}"
        assert r["direction"] in ("C2S", "S2C")
        assert isinstance(r["opcode"], int)
        assert r["opcode_hex"].startswith("0x")

    opcodes = {r["opcode"] for r in recs}
    assert opcodes == {0x110111, 0x110112, 0x210121}


def test_decoder_directions_split(tmp_path, decoder_script_path):
    pcap = str(tmp_path / "dir.pcap")
    out = str(tmp_path / "dir.jsonl")
    pkts = [
        HermitFrame("C2S", 0x110111, b"\xAA" * 4),
        HermitFrame("C2S", 0x210151, b"\xBB" * 8),  # chat
        HermitFrame("S2C", 0x210152, b"\xCC" * 8),  # chat resp
    ]
    make_pcap(pkts, SRV_IP, SRV_PORT, pcap)
    res = _run_decoder(decoder_script_path, pcap, out)
    assert res.returncode == 0, res.stderr
    recs = [json.loads(ln) for ln in open(out, encoding="utf-8")]
    c2s = [r for r in recs if r["direction"] == "C2S"]
    s2c = [r for r in recs if r["direction"] == "S2C"]
    assert len(c2s) == 2
    assert len(s2c) == 1


def test_decoder_handles_missing_file(tmp_path, decoder_script_path):
    out = str(tmp_path / "wont_exist.jsonl")
    res = subprocess.run(
        [sys.executable, decoder_script_path, str(tmp_path / "nope.pcap"),
         "--output", out],
        capture_output=True, text=True, encoding="utf-8", timeout=15,
    )
    assert res.returncode != 0
    # Mensagem do decoder
    assert "nao encontrado" in (res.stdout + res.stderr).lower() \
        or "erro" in (res.stdout + res.stderr).lower()


def test_decoder_respects_custom_port(tmp_path, decoder_script_path):
    pcap = str(tmp_path / "port.pcap")
    out = str(tmp_path / "port.jsonl")
    pkts = [HermitFrame("C2S", 0x110111, b"\x00" * 4)]
    make_pcap(pkts, SRV_IP, 12000, pcap)
    res = _run_decoder(decoder_script_path, pcap, out, port=12000)
    assert res.returncode == 0, res.stderr
    recs = [json.loads(ln) for ln in open(out, encoding="utf-8")]
    assert len(recs) == 1
    assert recs[0]["stream"]["server"].endswith(":12000")
