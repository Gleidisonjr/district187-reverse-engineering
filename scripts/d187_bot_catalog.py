"""D187 bot catalog loader + picker.

Reads targets/district-187/data/bot_names_tierlist_v2.json and exposes:
  * TIERS         — list of tier keys (ferro..fenix)
  * CLANS         — dict {id: clan_key, ...}
  * pick_bots(mode, tier, clan_id, max_players) — returns list of bot dicts
                    to fill a room (all slots except slot 0).
  * tier_name(tier_id), clan_name(clan_id)

Bot dict format:
    {"nick": "ZywOo", "real_name": "Mathieu Herbaut", "clan": "Vitality",
     "tier": "fenix", "rank": 52}
"""
import json
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSON = os.path.join(ROOT, "targets", "district-187", "data", "bot_names_tierlist_v2.json")

TIERS = ["ferro", "bronze", "prata", "ouro", "platina",
         "diamante", "mestre", "heroi", "fenix"]
TIER_RANK_BASE = {"ferro": 3, "bronze": 10, "prata": 18, "ouro": 26,
                  "platina": 34, "diamante": 42, "mestre": 48,
                  "heroi": 54, "fenix": 58}

_data = None
_clan_id_to_key = None
_clan_key_to_id = None


def _load():
    global _data, _clan_id_to_key, _clan_key_to_id
    if _data is not None:
        return _data
    with open(JSON, encoding="utf-8") as f:
        _data = json.load(f)
    clan_keys = list(_data["clans"].keys())
    _clan_id_to_key = {i: k for i, k in enumerate(clan_keys)}
    _clan_key_to_id = {k: i for i, k in enumerate(clan_keys)}
    return _data


def tier_name(tier_id: int) -> str:
    return TIERS[tier_id] if 0 <= tier_id < len(TIERS) else "?"


def clan_name(clan_id: int) -> str:
    _load()
    return _clan_id_to_key.get(clan_id, "?")


def _bot_record(b: dict) -> dict:
    nick = b.get("nick") or b.get("real_name") or "Bot"
    real = b.get("real_name") or nick
    clan = b.get("clan") or ""
    tier = b.get("tier") or "ferro"
    rank = TIER_RANK_BASE.get(tier, 10) + random.randint(-2, 2)
    rank = max(1, min(58, rank))
    return {"nick": nick, "real_name": real, "clan": clan, "tier": tier, "rank": rank}


def pick_bots(mode: int, tier_id: int, clan_id: int, max_players: int) -> list:
    """Pick (2*max_players - 1) bots to fill all remaining slots in the room.

    mode=0 -> filter by tier, mode=1 -> filter by clan.
    """
    d = _load()
    total_slots = max(2, min(16, max_players * 2))
    needed = total_slots - 1  # one slot for the real player
    candidates = []
    if mode == 0:
        tier = tier_name(tier_id)
        candidates = [b for b in d["bots"] if b.get("tier") == tier]
    else:
        clan_key = clan_name(clan_id)
        candidates = [b for b in d["bots"] if b.get("clan") == clan_key]
    if not candidates:
        # Fallback: any bot from the tier (or ferro)
        candidates = [b for b in d["bots"] if b.get("tier") == tier_name(tier_id)]
    if not candidates:
        candidates = [b for b in d["bots"] if b.get("tier") == "ferro"]
    rnd = random.Random(f"{mode}|{tier_id}|{clan_id}")
    if len(candidates) >= needed:
        picked = rnd.sample(candidates, needed)
    else:
        picked = list(candidates)
        while len(picked) < needed:
            picked.append(rnd.choice(candidates))
    return [_bot_record(b) for b in picked]
