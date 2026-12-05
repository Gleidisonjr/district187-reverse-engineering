"""Fixtures compartilhadas para testes do pipeline de captura PCAP.

Expoe helpers para gerar PCAPs sinteticos (Ethernet + IPv4 + TCP) com
payloads cifrados com HermitCipher.
"""

from .synthetic_pcap import (  # noqa: F401
    HermitFrame,
    build_hermit_framed_packet,
    make_pcap,
)
