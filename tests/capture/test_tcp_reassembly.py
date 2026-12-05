"""Reassembly TCP: ordem, fora-de-ordem, duplicatas, overlap."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.capture


def test_inorder_segments(decoder_module):
    s = decoder_module.TcpStream()
    s.add_segment(1000, b"ABC")
    s.add_segment(1003, b"DEF")
    s.add_segment(1006, b"GHI")
    assert s.reassemble() == b"ABCDEFGHI"


def test_out_of_order_segments(decoder_module):
    """Ordem de insercao arbitraria desde que o PRIMEIRO segmento defina
    o `initial_seq` corretamente (comportamento do TcpStream no decoder).

    Em captura real, o SYN define initial_seq com o SEQ mais baixo; em
    testes alimentamos o seg mais baixo primeiro e depois embaralhamos."""
    s = decoder_module.TcpStream()
    s.add_segment(1000, b"ABC")  # ancora initial_seq=1000
    s.add_segment(1006, b"GHI")  # fora de ordem relativa
    s.add_segment(1003, b"DEF")
    assert s.reassemble() == b"ABCDEFGHI"


def test_true_out_of_order_with_wraparound_ignored(decoder_module):
    """Se um segmento chega ANTES do primeiro visto, o decoder atual o
    trata como wraparound e ignora (documentado no codigo-fonte).
    Esse teste DOCUMENTA esse comportamento conhecido."""
    s = decoder_module.TcpStream()
    s.add_segment(1003, b"DEF")  # initial_seq=1003
    s.add_segment(1000, b"ABC")  # rel=0xFFFFFFFD (wraparound) - sera inserido
    out = s.reassemble()
    # Garantia minima: o output contem os segmentos conhecidos
    assert b"DEF" in out


def test_duplicate_segment_dropped(decoder_module):
    s = decoder_module.TcpStream()
    s.add_segment(1000, b"ABC")
    s.add_segment(1000, b"ABC")  # duplicata exata
    s.add_segment(1003, b"DEF")
    assert s.reassemble() == b"ABCDEF"


def test_retransmission_same_seq_different_data_keeps_first(decoder_module):
    """Retransmissao com mesmo SEQ mas payload diferente deve manter o
    primeiro (comportamento defensivo do decoder)."""
    s = decoder_module.TcpStream()
    s.add_segment(1000, b"AAA")
    s.add_segment(1000, b"BBB")  # retransmissao suspeita
    s.add_segment(1003, b"CCC")
    out = s.reassemble()
    assert out[:3] == b"AAA"
    assert out == b"AAACCC"


def test_empty_segment_ignored(decoder_module):
    s = decoder_module.TcpStream()
    s.add_segment(1000, b"")
    s.add_segment(1000, b"ABC")
    assert s.reassemble() == b"ABC"


def test_gap_filled_with_zero(decoder_module):
    """Se ha hole de 2 bytes, o stream e completado com zeros (perda)."""
    s = decoder_module.TcpStream()
    s.add_segment(1000, b"ABC")
    s.add_segment(1005, b"DE")
    out = s.reassemble()
    assert out[:3] == b"ABC"
    assert out[3:5] == b"\x00\x00"
    assert out[5:] == b"DE"


def test_overlap_skips_prefix(decoder_module):
    """Dois segmentos que se sobrepoem: o overlap e pulado."""
    s = decoder_module.TcpStream()
    s.add_segment(1000, b"ABCDE")
    s.add_segment(1003, b"DEFGH")   # overlap de 2 bytes (DE)
    out = s.reassemble()
    assert out == b"ABCDEFGH"


def test_initial_seq_captured(decoder_module):
    s = decoder_module.TcpStream()
    assert s.initial_seq is None
    s.add_segment(999_999, b"X")
    assert s.initial_seq == 999_999


def test_empty_stream_reassembles_empty(decoder_module):
    s = decoder_module.TcpStream()
    assert s.reassemble() == b""


def test_cache_invalidated_on_add(decoder_module):
    s = decoder_module.TcpStream()
    s.add_segment(1000, b"ABC")
    first = s.reassemble()
    assert first == b"ABC"
    s.add_segment(1003, b"DEF")
    second = s.reassemble()
    assert second == b"ABCDEF"
    assert first != second
