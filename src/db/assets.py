"""Resolve Riot Data Dragon icons for runes, summoner spells, starting items & builds."""

from __future__ import annotations

import re
import sqlite3
from typing import Any


SUMMONER_SPELL_FILES: dict[str, tuple[str, str]] = {
    "flash": ("Flash", "SummonerFlash.png"),
    "ignite": ("Ignite", "SummonerDot.png"),
    "teleport": ("Teleport", "SummonerTeleport.png"),
    "tp": ("Teleport", "SummonerTeleport.png"),
    "ghost": ("Ghost", "SummonerHaste.png"),
    "exhaust": ("Exhaust", "SummonerExhaust.png"),
    "cleanse": ("Cleanse", "SummonerBoost.png"),
    "barrier": ("Barrier", "SummonerBarrier.png"),
    "heal": ("Heal", "SummonerHeal.png"),
    "smite": ("Smite", "SummonerSmite.png"),
}

RUNE_TREE_ICONS: dict[str, str] = {
    "precision": "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/7201_Precision.png",
    "domination": "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/7200_Domination.png",
    "sorcery": "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/7202_Sorcery.png",
    "resolve": "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/7204_Resolve.png",
    "inspiration": "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/7203_Whimsy.png",
}

ITEM_ALIASES: dict[str, str] = {
    "swifties": "boots of swiftness",
    "steelcaps": "plated steelcaps",
    "tabis": "plated steelcaps",
    "mercs": "mercury's treads",
    "zerkers": "berserker's greaves",
    "berserkers": "berserker's greaves",
    "ionians": "ionian boots of lucidity",
    "lucidity": "ionian boots of lucidity",
    "sorcs": "sorcerer's shoes",
    "ldr": "lord dominik's regards",
    "lord doms": "lord dominik's regards",
    "lord dom": "lord dominik's regards",
    "lord dominik's": "lord dominik's regards",
    "lord dominiks": "lord dominik's regards",
    "blood thirster": "bloodthirster",
    "bt": "bloodthirster",
    "ie": "infinity edge",
    "botrk": "blade of the ruined king",
    "bork": "blade of the ruined king",
    "youmuu's": "youmuu's ghostblade",
    "youmuus": "youmuu's ghostblade",
    "ghostblade": "youmuu's ghostblade",
    "collector": "the collector",
    "the collector": "the collector",
    "maw": "maw of malmortius",
    "qss": "quicksilver sash",
    "ga": "guardian angel",
    "rfc": "rapid firecannon",
    "pd": "phantom dancer",
    "shiv": "statikk shiv",
    "profane": "profane hydra",
    "executioner's": "executioner's calling",
    "executioners": "executioner's calling",
    "hexdrinker": "hexdrinker",
    "shieldbow": "immortal shieldbow",
    "dblade": "doran's blade",
    "dshield": "doran's shield",
    "dring": "doran's ring",
    "refillable": "refillable potion",
    "zhonya's": "zhonya's hourglass",
    "zhonyas": "zhonya's hourglass",
    "serylda's": "serylda's grudge",
    "seryldas": "serylda's grudge",
    "kraken": "kraken slayer",
    "mortal": "mortal reminder",
}

RUNE_SHORT_ALIASES: dict[str, str] = {
    "pta": "press the attack",
    "fleet": "fleet footwork",
    "alacrity": "legend: alacrity",
    "bloodline": "legend: bloodline",
    "haste": "legend: haste",
    "pom": "presence of mind",
    "coup": "coup de grace",
    "celerity": "celerity",
    "nimbus": "nimbus cloak",
    "gathering storm": "gathering storm",
    "absolute focus": "absolute focus",
    "second wind": "second wind",
    "bone plating": "bone plating",
    "overgrowth": "overgrowth",
    "sudden impact": "sudden impact",
    "treasure hunter": "treasure hunter",
    "taste of blood": "taste of blood",
    "eyeball collection": "eyeball collection",
    "triumph": "triumph",
    "absorb life": "absorb life",
    "cut down": "cut down",
    "last stand": "last stand",
    "manaflow": "manaflow band",
    "transcendence": "transcendence",
    "scorch": "scorch",
    "waterwalking": "waterwalking",
    "magical footwear": "magical footwear",
    "biscuits": "biscuit delivery",
    "cosmic insight": "cosmic insight",
}


def _get_ddragon_version(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT ddragon_version FROM dim_champions WHERE ddragon_version != 'fallback' LIMIT 1;"
    ).fetchone()
    return str(row["ddragon_version"]) if row and row["ddragon_version"] else "14.23.1"


def resolve_summoner_icons(text: str | None, ddragon_version: str) -> list[dict[str, str]]:
    """Extract ordered summoner spell icons from strings like 'Flash / Ignite (or Ghost)'."""
    if not text:
        return []
    low = text.lower()
    matches: list[tuple[int, str, str]] = []
    seen_names: set[str] = set()
    for token, (display, fname) in SUMMONER_SPELL_FILES.items():
        m = re.search(rf"\b{re.escape(token)}\b", low)
        if m and display not in seen_names:
            seen_names.add(display)
            matches.append(
                (
                    m.start(),
                    display,
                    f"https://ddragon.leagueoflegends.com/cdn/{ddragon_version}/img/spell/{fname}",
                )
            )
    matches.sort(key=lambda x: x[0])
    return [{"name": name, "icon_url": url} for _, name, url in matches[:3]]


def resolve_item_icons(
    conn: sqlite3.Connection, text: str | None, max_items: int = 6
) -> list[dict[str, Any]]:
    """Resolve item names/shorthands mentioned in text to dim_items icon URLs, preserving order."""
    if not text or not text.strip():
        return []

    rows = conn.execute(
        "SELECT item_id, name, gold_total, icon_url FROM dim_items WHERE icon_url IS NOT NULL;"
    ).fetchall()
    # Prefer Summoner's Rift / highest gold variant when duplicate item names exist (Arena duplicates)
    by_name: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = r["name"].lower().strip()
        if key not in by_name or (r["item_id"] < 10000 and by_name[key]["item_id"] >= 10000):
            by_name[key] = dict(r)

    low = text.lower()
    found: list[tuple[int, dict[str, Any]]] = []
    seen_names: set[str] = set()

    # 1. Check explicit aliases first
    for alias, canonical in sorted(ITEM_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        if canonical in by_name and canonical not in seen_names:
            m = re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", low)
            if m:
                seen_names.add(canonical)
                found.append((m.start(), by_name[canonical]))

    # 2. Check exact item names from dim_items (longest names first, skip tiny 2-3 char names)
    for name_key, meta in sorted(by_name.items(), key=lambda x: len(x[0]), reverse=True):
        if len(name_key) < 4 or name_key in seen_names:
            continue
        idx = low.find(name_key)
        if idx != -1:
            seen_names.add(name_key)
            found.append((idx, meta))

    found.sort(key=lambda x: x[0])
    return [
        {
            "item_id": int(meta["item_id"]),
            "name": meta["name"],
            "icon_url": meta["icon_url"],
        }
        for _, meta in found[:max_items]
    ]


def resolve_rune_icons(conn: sqlite3.Connection, text: str | None) -> list[dict[str, Any]]:
    """Extract rune tree icons & individual sub-rune icons mentioned in secondary/rune notes."""
    if not text or not text.strip():
        return []

    rows = conn.execute(
        "SELECT rune_id, tree_name, name, is_keystone, icon_url FROM dim_runes WHERE icon_url IS NOT NULL;"
    ).fetchall()
    by_name = {r["name"].lower(): dict(r) for r in rows}

    low = text.lower()
    found: list[tuple[int, dict[str, Any]]] = []
    seen: set[str] = set()

    # Tree icons first if mentioned
    for tree_key, url in RUNE_TREE_ICONS.items():
        m = re.search(rf"\b{re.escape(tree_key)}\b", low)
        if m:
            label = tree_key.capitalize()
            seen.add(tree_key)
            found.append((m.start(), {"name": label, "icon_url": url, "is_tree": True}))

    # Short aliases
    for alias, canonical in sorted(RUNE_SHORT_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        if canonical in by_name and canonical not in seen:
            m = re.search(rf"\b{re.escape(alias)}\b", low)
            if m:
                seen.add(canonical)
                meta = by_name[canonical]
                found.append(
                    (m.start(), {"name": meta["name"], "icon_url": meta["icon_url"], "is_tree": False})
                )

    # Full rune names
    for rname, meta in sorted(by_name.items(), key=lambda x: len(x[0]), reverse=True):
        if rname in seen or len(rname) < 4:
            continue
        idx = low.find(rname)
        if idx != -1:
            seen.add(rname)
            found.append(
                (idx, {"name": meta["name"], "icon_url": meta["icon_url"], "is_tree": False})
            )

    found.sort(key=lambda x: x[0])
    return [item for _, item in found[:8]]


def resolve_guide_assets(conn: sqlite3.Connection, guide: dict[str, Any] | None) -> dict[str, Any]:
    """Build rich visual icon metadata for a gold_matchup_guides record."""
    if not guide:
        return {
            "keystone": None,
            "runes": [],
            "summoners": [],
            "starting_items": [],
            "core_items": [],
            "situational_items": [],
        }

    ddragon_version = _get_ddragon_version(conn)

    keystone = None
    if guide.get("recommended_keystone_id"):
        row = conn.execute(
            "SELECT rune_id, name, tree_name, icon_url FROM dim_runes WHERE rune_id = ?;",
            (int(guide["recommended_keystone_id"]),),
        ).fetchone()
        if row:
            keystone = dict(row)

    return {
        "keystone": keystone,
        "runes": resolve_rune_icons(conn, guide.get("recommended_secondary_tree")),
        "summoners": resolve_summoner_icons(guide.get("recommended_summoners"), ddragon_version),
        "starting_items": resolve_item_icons(conn, guide.get("recommended_starting_item"), max_items=3),
        "core_items": resolve_item_icons(conn, guide.get("core_build_notes"), max_items=6),
        "situational_items": resolve_item_icons(conn, guide.get("situational_items_notes"), max_items=5),
    }
