"""Per-tier stats for bot AI behavior.

Consumed by `scripts/d187_dedicated_gateway.py` (NavMeshBotDirector) when the
UDP gateway or TheRawServer.exe needs to shape bot shooting/movement based
on the room's selected D187 tier.

Each tier has:
    reaction_ms : min reaction delay between target-in-sight and first shot
    accuracy    : hit probability per shot (0..1)
    headshot    : headshot probability given a hit (0..1)
    aim_cone    : angular random spread (degrees)
    movement    : movement sophistication 0..10 (0=stand still, 10=bhop+peek)
    ttk_mult    : damage multiplier (1.0 normal, lower=weaker, higher=stronger)
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class TierStats:
    key:        str
    pt_label:   str
    reaction_ms: int
    accuracy:   float
    headshot:   float
    aim_cone:   float
    movement:   int
    ttk_mult:   float
    xp_mult:    float = 1.0  # XP reward multiplier when a human kills a bot of this tier


# xp_mult scales the XP awarded to the human per bot kill.
# Ferro bots are nearly free kills (0.5x), Fênix bots are elite (2.5x).
TIERS = [
    TierStats("ferro",    "Ferro",    800, 0.10, 0.02, 15.0, 0, 0.60, 0.50),
    TierStats("bronze",   "Bronze",   500, 0.20, 0.05, 10.0, 1, 0.70, 0.70),
    TierStats("prata",    "Prata",    350, 0.35, 0.10,  6.0, 2, 0.80, 0.90),
    TierStats("ouro",     "Ouro",     220, 0.50, 0.18,  4.0, 4, 0.90, 1.10),
    TierStats("platina",  "Platina",  150, 0.65, 0.28,  2.5, 6, 1.00, 1.30),
    TierStats("diamante", "Diamante", 100, 0.80, 0.42,  1.5, 7, 1.10, 1.60),
    TierStats("mestre",   "Mestre",    60, 0.90, 0.60,  0.8, 8, 1.20, 1.90),
    TierStats("heroi",    "Herói",     40, 0.95, 0.75,  0.4, 9, 1.30, 2.20),
    TierStats("fenix",    "Fênix",     25, 0.98, 0.90,  0.2, 10, 1.45, 2.50),
]


def by_id(tier_id: int) -> TierStats:
    return TIERS[max(0, min(len(TIERS) - 1, tier_id))]


def by_key(key: str) -> TierStats:
    for t in TIERS:
        if t.key == key:
            return t
    return TIERS[0]
