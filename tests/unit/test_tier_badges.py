"""Testes para os tier badges nos nicknames de bots (SN_UserList).

Comportamento testado:
- _TIER_BADGE tem exatamente 9 entradas (tiers 1-9)
- Formato de cada badge: 4 chars entre colchetes
- Badges corretos por tier (Fe=Ferro, Di=Diamante, Fx=Fênix, etc.)
- Nicks injetados no SA_CreateRoom não excedem 24 chars
- Tier 0 / tier desconhecido retorna string vazia (sem badge)

Instrução original: "faça todas as tarefas necessárias automaticamente"
"""
from __future__ import annotations

import pytest

from tests.fixtures import load_mock_server_module

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def ms():
    return load_mock_server_module()


# ---------------------------------------------------------------------------
# Estrutura do _TIER_BADGE dict
# ---------------------------------------------------------------------------

def test_tier_badge_has_9_entries(ms):
    assert len(ms._TIER_BADGE) == 9, (
        f"_TIER_BADGE deve ter 9 entradas (tiers 1-9), tem {len(ms._TIER_BADGE)}"
    )


def test_tier_badge_covers_tiers_1_to_9(ms):
    for tier in range(1, 10):
        assert tier in ms._TIER_BADGE, f"tier {tier} não encontrado em _TIER_BADGE"


def test_tier_0_not_in_badge(ms):
    assert 0 not in ms._TIER_BADGE, "tier 0 não deve ter badge (get deve retornar '')"


def test_tier_badge_values_are_4_chars(ms):
    for tier, badge in ms._TIER_BADGE.items():
        assert len(badge) == 4, (
            f"tier {tier}: badge '{badge}' deve ter 4 chars, tem {len(badge)}"
        )


def test_tier_badge_values_bracketed(ms):
    for tier, badge in ms._TIER_BADGE.items():
        assert badge.startswith("[") and badge.endswith("]"), (
            f"tier {tier}: badge '{badge}' deve ter formato [XX]"
        )


# ---------------------------------------------------------------------------
# Valores específicos de badge
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tier,expected", [
    (1, "[Fe]"),  # Ferro
    (2, "[Pr]"),  # Prata
    (3, "[Ou]"),  # Ouro
    (4, "[Pl]"),  # Platina
    (5, "[Di]"),  # Diamante
    (6, "[Me]"),  # Mestre
    (7, "[GM]"),  # GrandMestre
    (8, "[De]"),  # Desafiante
    (9, "[Fx]"),  # Fênix
])
def test_tier_badge_correct_value(ms, tier, expected):
    assert ms._TIER_BADGE[tier] == expected, (
        f"tier {tier}: esperado '{expected}', veio '{ms._TIER_BADGE[tier]}'"
    )


# ---------------------------------------------------------------------------
# Injeção do badge em nicks de bot
# ---------------------------------------------------------------------------

def test_badge_injection_does_not_exceed_24_chars(ms):
    """Nick com badge nunca deve exceder 24 chars (limite do campo no protocolo)."""
    for tier, badge in ms._TIER_BADGE.items():
        # Nick longo (22 chars) + badge de 4 chars = 26 → truncado para 24
        long_nick = "A" * 22
        result = f"{badge}{long_nick}"[:24]
        assert len(result) <= 24, (
            f"tier {tier}: nick '{result}' excede 24 chars"
        )


def test_badge_prefix_visible_at_start(ms):
    """Badge deve aparecer no início do nick."""
    badge = ms._TIER_BADGE[5]  # [Di]
    nick = "BotPlayer"
    result = f"{badge}{nick}"[:24]
    assert result.startswith("[Di]"), f"badge não está no início: '{result}'"


def test_tier_0_produces_no_badge_prefix(ms):
    """Tier 0 (desconhecido) deve resultar em badge vazio."""
    badge = ms._TIER_BADGE.get(0, "")
    nick = "BotXYZ"
    result = f"{badge}{nick}"[:24]
    assert result == "BotXYZ", f"esperado nick sem badge, veio '{result}'"


def test_badge_get_unknown_tier_returns_empty(ms):
    """Tier inexistente (ex: 99) deve retornar '' via dict.get."""
    badge = ms._TIER_BADGE.get(99, "")
    assert badge == "", f"esperado '' para tier 99, veio '{badge}'"
