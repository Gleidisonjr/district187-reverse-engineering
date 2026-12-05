"""Ajuda os testes de captura a importar o decoder script.

`scripts/d187_decrypt_pcap.py` tem hifen no nome e `d187_decrypt_pcap` no
proprio arquivo - importamos via `importlib` para obter um modulo objeto
chamavel dos testes.
"""

from __future__ import annotations

import importlib.util
import os
import sys

import pytest

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_SCRIPTS = os.path.join(_ROOT, "scripts")

if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


@pytest.fixture(scope="session")
def decoder_module():
    """Retorna o modulo scripts/d187_decrypt_pcap.py carregado."""
    path = os.path.join(_SCRIPTS, "d187_decrypt_pcap.py")
    spec = importlib.util.spec_from_file_location("d187_decrypt_pcap", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def project_root():
    return _ROOT


@pytest.fixture(scope="session")
def decoder_script_path():
    return os.path.join(_SCRIPTS, "d187_decrypt_pcap.py")
