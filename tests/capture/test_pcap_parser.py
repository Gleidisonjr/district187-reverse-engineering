"""Verifica deteccao de magic number, parsing de headers e extracao do
4-tuple TCP."""

from __future__ import annotations

import os

import pytest

from .fixtures.synthetic_pcap import HermitFrame, make_pcap

pytestmark = pytest.mark.capture

SRV_IP = "179.61.147.154"
SRV_PORT = 13000


def _one_pkt():
    return [HermitFrame("C2S", 0x110111, b"\x01" * 16)]


def test_pcap_little_endian_magic(tmp_path, decoder_module):
    path = str(tmp_path / "cap_le.pcap")
    make_pcap(_one_pkt(), SRV_IP, SRV_PORT, path, format="pcap", byteorder="le")
    with open(path, "rb") as f:
        assert f.read(4) == b"\xd4\xc3\xb2\xa1"
    r = decoder_module.PcapReader(path)
    assert r._kind == "pcap"
    assert r._byteorder == "<"
    r.close()


def test_pcap_big_endian_magic(tmp_path, decoder_module):
    path = str(tmp_path / "cap_be.pcap")
    make_pcap(_one_pkt(), SRV_IP, SRV_PORT, path, format="pcap", byteorder="be")
    with open(path, "rb") as f:
        assert f.read(4) == b"\xa1\xb2\xc3\xd4"
    r = decoder_module.PcapReader(path)
    assert r._kind == "pcap"
    assert r._byteorder == ">"
    r.close()


def test_pcapng_magic(tmp_path, decoder_module):
    path = str(tmp_path / "cap.pcapng")
    make_pcap(_one_pkt(), SRV_IP, SRV_PORT, path, format="pcapng")
    with open(path, "rb") as f:
        assert f.read(4) == b"\x0a\x0d\x0d\x0a"
    r = decoder_module.PcapReader(path)
    assert r._kind == "pcapng"
    r.close()


def test_unknown_magic_raises(tmp_path, decoder_module):
    path = str(tmp_path / "garbage.bin")
    with open(path, "wb") as f:
        f.write(b"GARB" + b"\x00" * 256)
    with pytest.raises(ValueError, match="magic"):
        decoder_module.PcapReader(path)


def test_frames_iterated_correctly(tmp_path, decoder_module):
    path = str(tmp_path / "multi.pcap")
    # Forca MSS=24 para que cada pacote Hermit vire um segmento TCP
    pkts = [HermitFrame("C2S", 0x110111, b"\x00" * 8)] * 5
    make_pcap(pkts, SRV_IP, SRV_PORT, path, tcp_segment_size=24)
    reader = decoder_module.PcapReader(path)
    frames = list(reader)
    reader.close()
    # Cada HermitFrame = 24 bytes cifrados => 1 segmento = 1 frame
    assert len(frames) == 5
    for ts, lt, raw in frames:
        assert lt == 1  # LINKTYPE_ETHERNET
        assert isinstance(raw, bytes) and len(raw) > 14


def test_tcp_tuple_extraction(tmp_path, decoder_module):
    path = str(tmp_path / "tuple.pcap")
    pkts = [HermitFrame("C2S", 0x110111, b"\xaa" * 8)]
    make_pcap(pkts, SRV_IP, SRV_PORT, path, client_ip="10.0.0.42",
              client_port=55123)
    reader = decoder_module.PcapReader(path)
    (ts, lt, raw), = list(reader)
    reader.close()
    parsed = decoder_module.parse_frame(lt, raw)
    assert parsed is not None
    s_ip, s_port, d_ip, d_port, seq, ack, flags, payload = parsed
    assert s_ip == "10.0.0.42"
    assert s_port == 55123
    assert d_ip == SRV_IP
    assert d_port == SRV_PORT
    # PSH+ACK => bits 0x18 presentes
    assert flags & 0x18 == 0x18
    assert len(payload) > 0


def test_non_tcp_returns_none(decoder_module):
    """Frame nao-IPv4 (ARP, IPv6) deve retornar None de parse_frame."""
    # Ethernet com ethtype 0x0806 (ARP)
    frame = b"\xff" * 12 + b"\x08\x06" + b"\x00" * 28
    parsed = decoder_module.parse_frame(1, frame)
    assert parsed is None


def test_pcapng_iteration(tmp_path, decoder_module):
    path = str(tmp_path / "ng.pcapng")
    pkts = [
        HermitFrame("C2S", 0x110111, b"\x11" * 4),
        HermitFrame("S2C", 0x110112, b"\x22" * 4),
    ]
    make_pcap(pkts, SRV_IP, SRV_PORT, path, format="pcapng")
    reader = decoder_module.PcapReader(path)
    frames = list(reader)
    reader.close()
    assert len(frames) == 2
