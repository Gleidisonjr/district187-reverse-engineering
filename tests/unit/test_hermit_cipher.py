"""Testes unitários do HermitCipher (XOR com tabela CRC32 IEEE 802.3).

Alvo: ``scripts/d187_protocol.py::HermitCipher`` — o cifrador proprietário
mapeado em ``TheRaw.exe`` (VA 0x802a58), com chave padrão 0x0F.
"""
from __future__ import annotations

import os

import pytest


pytestmark = pytest.mark.unit


def test_cipher_roundtrip_single_byte(hermit_cipher):
    """Round-trip de 1 byte com chave padrão 0x0F."""
    c = hermit_cipher(0x0F)
    plain = b"\x42"
    enc = c.encrypt(plain)
    assert c.decrypt(enc) == plain


def test_cipher_roundtrip_sixteen_bytes(hermit_cipher):
    """Round-trip de 16B (tamanho mínimo típico de header Hermit)."""
    c = hermit_cipher(0x0F)
    plain = bytes(range(16))
    assert c.decrypt(c.encrypt(plain)) == plain


def test_cipher_roundtrip_one_kilobyte(hermit_cipher):
    """Round-trip de 1024B (tamanho típico de payload SN_ItemList)."""
    c = hermit_cipher(0x0F)
    plain = os.urandom(1024)
    assert c.decrypt(c.encrypt(plain)) == plain


def test_cipher_roundtrip_max_wire_size(hermit_cipher):
    """Round-trip de 65535B (teto do uint16 que carrega o length)."""
    c = hermit_cipher(0x0F)
    plain = os.urandom(65535)
    assert c.decrypt(c.encrypt(plain)) == plain


def test_cipher_symmetry_property(hermit_cipher):
    """encrypt/decrypt são simétricos (XOR puro)."""
    c = hermit_cipher(0x0F)
    plain = b"District 187 Sin Streets"
    assert c.encrypt(plain) == c.decrypt(plain)


def test_cipher_different_keys_produce_different_output(hermit_cipher):
    """Chaves distintas geram ciphertexts distintos para o mesmo plaintext."""
    plain = b"Gleidison@Meta"
    enc_default = hermit_cipher(0x0F).encrypt(plain)
    enc_other = hermit_cipher(0xAB).encrypt(plain)
    assert enc_default != enc_other
    # mas cada um decifra corretamente com sua própria chave
    assert hermit_cipher(0x0F).decrypt(enc_default) == plain
    assert hermit_cipher(0xAB).decrypt(enc_other) == plain


def test_cipher_stream_state_is_per_direction(hermit_cipher):
    """O HermitCipher não mantém estado de stream entre chamadas.

    Como o cipher é 'stateless' (XOR posicional dependente de ``i & 0xFF``),
    cifrar/decifrar em qualquer direção com instâncias separadas por canal
    (client->server vs server->client) produz os mesmos bytes — garantindo
    que o estado de um sentido não contamina o outro.
    """
    plain = b"HANDSHAKE_PAYLOAD_32_BYTES______"
    c_out = hermit_cipher(0x0F)
    c_in = hermit_cipher(0x0F)
    enc_out = c_out.encrypt(plain)
    enc_out_again = c_out.encrypt(plain)  # mesmo input -> mesmo output
    dec_in = c_in.decrypt(enc_out)
    assert enc_out == enc_out_again
    assert dec_in == plain


def test_cipher_empty_input(hermit_cipher):
    """Entrada vazia é um no-op (não crasha)."""
    c = hermit_cipher(0x0F)
    assert c.encrypt(b"") == b""
    assert c.decrypt(b"") == b""


@pytest.mark.parametrize("size", [1, 7, 8, 15, 32, 64, 255, 256, 257, 4096])
def test_cipher_roundtrip_parametric_sizes(hermit_cipher, size):
    """Round-trip paramétrico cobrindo bordas de ``i & 0xFF``."""
    c = hermit_cipher(0x0F)
    plain = os.urandom(size)
    assert c.decrypt(c.encrypt(plain)) == plain
