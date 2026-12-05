"""District 187 — XP bridge for bot kills.

Takes bot-kill events (from the UDP gateway or mock server) and persists
XP / kills / headshots / rank progression to targets/district-187/data/s2rebirth.db.

Called by:
    scripts/d187-mock-server.py          — on each in-match kill notification
    scripts/d187_dedicated_gateway.py    — when a human kills a bot
    scripts/d187_match_simulator.py      — offline batch simulations

Usage:
    from d187_xp_bridge import award_bot_kill, award_match_win
    delta = award_bot_kill(user_id=1, tier_key="ouro", is_headshot=True)
    # delta = {"xp_gained": 93, "new_exp": 50000093, "rank_up": False, "new_rank": 58}
"""
from __future__ import annotations

import os
import sqlite3
from typing import Dict, Optional

try:
    from d187_bot_skill_tiers import by_key as _tier_by_key
except Exception:  # pragma: no cover
    _tier_by_key = None

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(_ROOT, "targets", "district-187", "data", "s2rebirth.db")

# Base XP values per kill — tuned so Ferro bots feel trivial and Fênix bots meaningful.
BASE_XP_KILL = 50
BASE_XP_HEADSHOT_BONUS = 25
BASE_XP_WIN = 500
BASE_XP_LOSS = 100


def _connect() -> sqlite3.Connection:
    if not os.path.exists(DB_PATH):
        raise FileNotFoundError(f"s2rebirth.db not found at {DB_PATH}")
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def _current_rank_for_exp(con: sqlite3.Connection, exp: int) -> int:
    row = con.execute(
        "SELECT level FROM ranks WHERE min_xp <= ? AND max_xp >= ? LIMIT 1",
        (exp, exp),
    ).fetchone()
    if row:
        return int(row["level"])
    # Past the max tier: return the highest known level.
    row = con.execute("SELECT MAX(level) AS mx FROM ranks").fetchone()
    return int(row["mx"]) if row and row["mx"] is not None else 1


def award_bot_kill(user_id: int, tier_key: str = "ouro",
                   is_headshot: bool = False) -> Dict[str, object]:
    """Credit a kill to the user. Returns dict with the change summary."""
    xp_mult = 1.0
    if _tier_by_key is not None:
        ts = _tier_by_key(tier_key)
        xp_mult = getattr(ts, "xp_mult", 1.0) if ts else 1.0

    base = BASE_XP_KILL + (BASE_XP_HEADSHOT_BONUS if is_headshot else 0)
    gained = int(round(base * xp_mult))

    con = _connect()
    try:
        row = con.execute(
            "SELECT id, exp, kills, headshots, rank_level FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
        if not row:
            return {"error": f"user_id {user_id} not found"}
        new_exp = int(row["exp"] or 0) + gained
        new_kills = int(row["kills"] or 0) + 1
        new_hs = int(row["headshots"] or 0) + (1 if is_headshot else 0)
        new_rank = _current_rank_for_exp(con, new_exp)
        rank_up = new_rank > int(row["rank_level"] or 1)
        con.execute(
            "UPDATE users SET exp=?, kills=?, headshots=?, rank_level=? WHERE id=?",
            (new_exp, new_kills, new_hs, new_rank, user_id),
        )
        con.commit()
    finally:
        con.close()

    return {
        "user_id": user_id,
        "tier": tier_key,
        "headshot": is_headshot,
        "xp_gained": gained,
        "new_exp": new_exp,
        "kills": new_kills,
        "headshots": new_hs,
        "rank_up": rank_up,
        "new_rank": new_rank,
    }


def award_bot_death(user_id: int) -> Dict[str, object]:
    """Credit a death (bot killed the human)."""
    con = _connect()
    try:
        row = con.execute(
            "SELECT deaths FROM users WHERE id=?", (user_id,)
        ).fetchone()
        if not row:
            return {"error": f"user_id {user_id} not found"}
        new_deaths = int(row["deaths"] or 0) + 1
        con.execute("UPDATE users SET deaths=? WHERE id=?", (new_deaths, user_id))
        con.commit()
    finally:
        con.close()
    return {"user_id": user_id, "deaths": new_deaths}


def award_match_end(user_id: int, won: bool, tier_key: str = "ouro") -> Dict[str, object]:
    """Credit end-of-match XP + win/loss counter."""
    xp_mult = 1.0
    if _tier_by_key is not None:
        ts = _tier_by_key(tier_key)
        xp_mult = getattr(ts, "xp_mult", 1.0) if ts else 1.0
    base = BASE_XP_WIN if won else BASE_XP_LOSS
    gained = int(round(base * xp_mult))

    con = _connect()
    try:
        row = con.execute(
            "SELECT exp, wins, losses, rank_level FROM users WHERE id=?", (user_id,)
        ).fetchone()
        if not row:
            return {"error": f"user_id {user_id} not found"}
        new_exp = int(row["exp"] or 0) + gained
        new_wins = int(row["wins"] or 0) + (1 if won else 0)
        new_losses = int(row["losses"] or 0) + (0 if won else 1)
        new_rank = _current_rank_for_exp(con, new_exp)
        rank_up = new_rank > int(row["rank_level"] or 1)
        con.execute(
            "UPDATE users SET exp=?, wins=?, losses=?, rank_level=? WHERE id=?",
            (new_exp, new_wins, new_losses, new_rank, user_id),
        )
        con.commit()
    finally:
        con.close()
    return {
        "user_id": user_id, "won": won, "tier": tier_key,
        "xp_gained": gained, "new_exp": new_exp,
        "wins": new_wins, "losses": new_losses,
        "rank_up": rank_up, "new_rank": new_rank,
    }


if __name__ == "__main__":  # smoke test
    import sys
    tier = sys.argv[1] if len(sys.argv) > 1 else "ouro"
    hs = "--hs" in sys.argv
    print(award_bot_kill(user_id=1, tier_key=tier, is_headshot=hs))
