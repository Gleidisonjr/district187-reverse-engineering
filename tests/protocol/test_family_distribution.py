"""Checa a distribuicao de pacotes por familia.

Nosso ground truth atual (`d187_protocol_schema.json`, Fase 15):

    NMatchup    118    NGuild      66    NHangar     43
    NMessanger   23    NMailBox    17    NTournament 15
    NLaunch      12    NAccount    11    NHosting     7
    NBattle       6    Hanger       3    NAchivement  3
    NInsperctor   2

Se o parser de switch tree for re-executado e produzir numeros muito
diferentes (> 5% de desvio por familia), o teste alerta.
"""

from __future__ import annotations

import json
import os
from collections import Counter

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCHEMA_PATH = os.path.join(
    ROOT, "targets", "district-187", "data", "d187_protocol_schema.json"
)

pytestmark = pytest.mark.protocol

EXPECTED = {
    "NMatchup": 118,
    "NGuild": 66,
    "NHangar": 43,
    "NMessanger": 23,
    "NMailBox": 17,
    "NTournament": 15,
    "NLaunch": 12,
    "NAccount": 11,
    "NHosting": 7,
    "NBattle": 6,
    "Hanger": 3,
    "NAchivement": 3,
    "NInsperctor": 2,
}

TOLERANCE_PCT = 5.0  # +/-5%


def _schema():
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def test_total_matches_sum_of_families():
    data = _schema()
    assert sum(data["families"].values()) == data["total_packets"] == 326


def test_schema_header_matches_actual_family_counts():
    data = _schema()
    actual = Counter(p["family"] for p in data["packets"])
    for fam, cnt in data["families"].items():
        assert actual.get(fam, 0) == cnt, (
            f"family {fam}: header diz {cnt}, pacotes dizem {actual.get(fam, 0)}"
        )


@pytest.mark.parametrize("fam,expected", list(EXPECTED.items()))
def test_family_within_tolerance(fam, expected):
    data = _schema()
    actual = data["families"].get(fam, 0)
    assert actual == expected, (
        f"familia {fam}: esperado {expected}, atual {actual}. "
        f"Se o parser mudou, valide manualmente e atualize EXPECTED."
    )


def test_no_unexpected_families():
    data = _schema()
    unknown = set(data["families"].keys()) - set(EXPECTED.keys())
    assert not unknown, (
        f"novas familias detectadas que nao estao no EXPECTED: {unknown}. "
        "Atualize test_family_distribution.EXPECTED."
    )
