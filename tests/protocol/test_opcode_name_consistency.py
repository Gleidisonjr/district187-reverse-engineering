"""Consistencia entre prefixo do nome (SN_/CQ_/CN_/SA_/NN_) e o campo direction.

Convencao do motor (Hermit):
    SN_* : Server Notify  -> direction = 'SN'
    SA_* : Server Answer  -> direction = 'SA'
    CQ_* : Client Query   -> direction = 'CQ'
    CN_* : Client Notify  -> direction = 'CN'
    NN_* : Notify-Notify (peer-to-peer within server) -> 'NN'
"""

from __future__ import annotations

import json
import os
import re

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCHEMA_PATH = os.path.join(
    ROOT, "targets", "district-187", "data", "d187_protocol_schema.json"
)

pytestmark = pytest.mark.protocol

# Mapeia prefixo encontrado no nome -> direction esperada.
PREFIX_TO_DIR = {
    "SN": "SN",
    "SA": "SA",
    "CQ": "CQ",
    "CN": "CN",
    "NN": "NN",
}

# Para este regex capturamos o ultimo token <PREFIX>_<acao> no nome.
_NAME_RE = re.compile(r"_(SN|SA|CQ|CN|NN)_[A-Za-z0-9]+$")


def _schema():
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _extract_prefix(name: str) -> str | None:
    m = _NAME_RE.search(name)
    return m.group(1) if m else None


# Direcoes "especiais" que sobrepoem o prefixo do nome (casos historicos
# do NHangar com nicknames).
SPECIAL_DIRS = {"ChangeNickName", "CheckNickName", "CanHostSyn"}


def test_direction_matches_name_prefix():
    bad: list[str] = []
    skipped = 0
    for p in _schema()["packets"]:
        pref = _extract_prefix(p["name"])
        if pref is None:
            # Nomes sem prefixo canonico (CheckNickName, ChangeNickName,
            # CanHostSyn) sao casos historicos nao-SN/CQ.
            skipped += 1
            continue
        if p["direction"] in SPECIAL_DIRS:
            # Casos historicos: o prefixo do nome e CQ/SA mas a direction
            # foi re-rotulada para rastreamento semantico.
            continue
        expected_dir = PREFIX_TO_DIR[pref]
        if p["direction"] != expected_dir:
            bad.append(
                f"{p['name']} tem prefixo {pref}_ mas direction={p['direction']}"
            )
    assert not bad, "inconsistencias nome<->direction:\n  " + "\n  ".join(bad)
    # Tolerancia: no maximo 15 pacotes sem prefixo canonico.
    assert skipped < 15, f"muitos pacotes sem prefixo SN/CQ/etc: {skipped}"


def test_s2c_prefixes_are_server_initiated():
    """Todo SN_/SA_ e enviado pelo servidor; todo CQ_/CN_ pelo cliente.

    Tolerancia: casos com direction em SPECIAL_DIRS sao historicos.
    """
    for p in _schema()["packets"]:
        pref = _extract_prefix(p["name"])
        if p["direction"] in SPECIAL_DIRS:
            continue
        if pref in ("SN", "SA"):
            assert p["direction"] in ("SN", "SA"), p
        elif pref in ("CQ", "CN"):
            assert p["direction"] in ("CQ", "CN"), p


def test_no_ambiguous_direction():
    """direction sempre e string nao-vazia."""
    for p in _schema()["packets"]:
        assert isinstance(p["direction"], str) and p["direction"], p


def test_direction_description_matches_direction():
    """Quando `direction_description` esta presente, comeca com o rotulo
    canonico (Server/Client/Notify)."""
    allowed_prefixes = {
        "SN": ("Server Notify", "Server Notification"),
        "SA": ("Server Answer",),
        "CQ": ("Client Query", "Client Request"),
        "CN": ("Client Notify", "Client Notification"),
        "NN": ("Notify", "Internal", "Peer", "Network"),
    }
    for p in _schema()["packets"]:
        desc = p.get("direction_description", "")
        if not desc:
            continue
        expected = allowed_prefixes.get(p["direction"])
        if not expected:
            continue
        assert any(desc.startswith(x) for x in expected), (
            f"{p['name']}: direction={p['direction']} mas desc='{desc}'"
        )
