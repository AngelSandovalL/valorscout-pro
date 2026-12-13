"""Seed realistic demo matches, timelines, rank climb, reviews & guides for instant UI testing.

Run:
    mamba run -n ds python -m src.scripts.seed_demo
Clear demo data when switching to your real Riot accounts:
    mamba run -n ds python -m src.scripts.seed_demo --clear
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from typing import Any

from src.config import DEFAULT_DB_PATH, compute_absolute_lp
from src.db.init_db import get_connection, init_database
from src.db.repository import save_match_review, upsert_account, upsert_matchup_guide
from src.etl.silver_transform import transform_pending_matches


DDRAGON_VER = "14.23.1"

DEMO_CHAMPIONS = [
    (133, "Quinn", "Quinn", "Demacia's Wings"),
    (246, "Qiyana", "Qiyana", "Empress of the Elements"),
    (127, "Lissandra", "Lissandra", "the Ice Witch"),
    (122, "Darius", "Darius", "the Hand of Noxus"),
    (54, "Malphite", "Malphite", "Shard of the Monolith"),
    (164, "Camille", "Camille", "the Steel Shadow"),
    (24, "Jax", "Jax", "Grandmaster at Arms"),
    (266, "Aatrox", "Aatrox", "the Darkin Blade"),
    (86, "Garen", "Garen", "The Might of Demacia"),
    (134, "Syndra", "Syndra", "the Dark Sovereign"),
    (103, "Ahri", "Ahri", "the Nine-Tailed Fox"),
    (61, "Orianna", "Orianna", "the Lady of Clockwork"),
    (238, "Zed", "Zed", "the Master of Shadows"),
    (64, "LeeSin", "Lee Sin", "the Blind Monk"),
    (254, "Vi", "Vi", "the Piltover Enforcer"),
    (121, "Khazix", "Kha'Zix", "the Voidreaver"),
    (51, "Caitlyn", "Caitlyn", "the Sheriff of Piltover"),
    (222, "Jinx", "Jinx", "the Loose Cannon"),
    (145, "Kaisa", "Kai'Sa", "Daughter of the Void"),
    (412, "Thresh", "Thresh", "the Chain Warden"),
    (89, "Leona", "Leona", "the Radiant Dawn"),
    (111, "Nautilus", "Nautilus", "the Titan of the Depths"),
]

DEMO_ITEMS = [
    (1055, "Doran's Blade", 450),
    (1056, "Doran's Ring", 400),
    (1036, "Long Sword", 350),
    (1083, "Cull", 450),
    (3142, "Youmuu's Ghostblade", 2800),
    (6676, "The Collector", 3000),
    (3036, "Lord Dominik's Regards", 3000),
    (3031, "Infinity Edge", 3600),
    (6692, "Eclipse", 2900),
    (6697, "Hubris", 3000),
    (6698, "Profane Hydra", 3200),
    (3814, "Edge of Night", 3000),
    (3157, "Zhonya's Hourglass", 3250),
    (6655, "Luden's Companion", 2850),
    (4645, "Shadowflame", 3200),
    (3152, "Hextech Rocketbelt", 2600),
    (3009, "Boots of Swiftness", 1000),
    (3020, "Sorcerer's Shoes", 1100),
    (3158, "Ionian Boots of Lucidity", 900),
    (3340, "Stealth Ward", 0),
    (3364, "Oracle Lens", 0),
]

DEMO_RUNES = [
    (8005, 8000, "Precision", "Press the Attack", 1),
    (8021, 8000, "Precision", "Fleet Footwork", 1),
    (8112, 8100, "Domination", "Electrocute", 1),
    (8128, 8100, "Domination", "Dark Harvest", 1),
    (8230, 8200, "Sorcery", "Phase Rush", 1),
    (8229, 8200, "Sorcery", "Arcane Comet", 1),
    (8369, 8300, "Inspiration", "First Strike", 1),
    (8439, 8400, "Resolve", "Aftershock", 1),
]

MAIN_PUUID = "DEMO_PUUID_MAIN_0001"
SMURF_PUUID = "DEMO_PUUID_SMURF_0002"


def _seed_static_subset(conn: sqlite3.Connection) -> None:
    """Insert demo champions/items/runes only if not already present from Data Dragon."""
    for cid, ckey, cname, title in DEMO_CHAMPIONS:
        icon = f"https://ddragon.leagueoflegends.com/cdn/{DDRAGON_VER}/img/champion/{ckey}.png"
        conn.execute(
            """
            INSERT OR IGNORE INTO dim_champions (
                champion_id, champion_key, name, title, icon_url, ddragon_version
            )
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (cid, ckey, cname, title, icon, DDRAGON_VER),
        )

    for iid, iname, gold in DEMO_ITEMS:
        icon = f"https://ddragon.leagueoflegends.com/cdn/{DDRAGON_VER}/img/item/{iid}.png"
        conn.execute(
            """
            INSERT OR IGNORE INTO dim_items (item_id, name, gold_total, icon_url, ddragon_version)
            VALUES (?, ?, ?, ?, ?);
            """,
            (iid, iname, gold, icon, DDRAGON_VER),
        )

    for rid, tid, tname, rname, is_ks in DEMO_RUNES:
        conn.execute(
            """
            INSERT OR IGNORE INTO dim_runes (
                rune_id, tree_id, tree_name, name, is_keystone, icon_url, ddragon_version
            )
            VALUES (?, ?, ?, ?, ?, NULL, ?);
            """,
            (rid, tid, tname, rname, is_ks, DDRAGON_VER),
        )
    conn.commit()


def _build_synthetic_match_and_timeline(spec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build realistic Match-V5 + Timeline JSON payloads for Silver ETL testing."""
    match_id = spec["match_id"]
    my_puuid = spec["puuid"]
    my_role = spec["role"]
    my_champ = spec["my_champ"]
    enemy_champ = spec["enemy_champ"]
    win = spec["win"]
    duration = spec["duration_sec"]
    created_ms = spec["created_ms"]

    role_order = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
    ally_defaults = {
        "TOP": (122, "AllyTop"),
        "JUNGLE": (64, "AllyJungle"),
        "MIDDLE": (103, "AllyMid"),
        "BOTTOM": (145, "AllyBot"),
        "UTILITY": (412, "AllySup"),
    }
    enemy_defaults = {
        "TOP": (266, "EnemyTop"),
        "JUNGLE": (254, "EnemyJungle"),
        "MIDDLE": (61, "EnemyMid"),
        "BOTTOM": (222, "EnemyBot"),
        "UTILITY": (89, "EnemySup"),
    }

    participants = []
    my_pid = 1
    opp_pid = 6

    # Team 100 (my team)
    for idx, pos in enumerate(role_order, start=1):
        is_me = pos == my_role
        if is_me:
            my_pid = idx
            champ_id = my_champ
            k, d, a = spec["kda"]
            cs = spec["cs"]
            dmg = spec["dmg"]
            obj = spec["obj"]
            turret = spec["turret"]
            vis = spec["vision"]
            gold = spec["gold"]
            keystone = spec["keystone"]
            items = spec["items"]
            puuid = my_puuid
            rname = "QuinnMain" if my_puuid == MAIN_PUUID else "RiftSmurf"
        else:
            champ_id, rname = ally_defaults[pos]
            team_gap = spec.get("team_gap", False)
            if win:
                k, d, a = (6, 4, 8) if pos != "UTILITY" else (1, 4, 15)
                dmg, obj, turret, gold = (18000, 6500, 3200, 11800) if pos != "UTILITY" else (7200, 1800, 900, 7900)
            elif team_gap:
                k, d, a = (2, 8, 4) if pos != "UTILITY" else (0, 8, 7)
                dmg, obj, turret, gold = (11500, 2200, 800, 8600) if pos != "UTILITY" else (5000, 900, 300, 6500)
            else:
                k, d, a = (4, 6, 6) if pos != "UTILITY" else (1, 6, 10)
                dmg, obj, turret, gold = (14500, 4200, 1600, 10200) if pos != "UTILITY" else (6200, 1200, 500, 7200)
            cs = 185 if pos not in ("JUNGLE", "UTILITY") else (155 if pos == "JUNGLE" else 34)
            vis = 52 if pos == "UTILITY" else 22
            keystone = 8005
            items = [3142, 3009, 6676, 0, 0, 0, 3340]
            puuid = f"{match_id}_P{idx}"

        participants.append(
            {
                "participantId": idx,
                "puuid": puuid,
                "riotIdGameName": rname,
                "riotIdTagline": "DEMO",
                "teamId": 100,
                "teamPosition": pos,
                "championId": champ_id,
                "win": bool(win),
                "kills": k,
                "deaths": d,
                "assists": a,
                "totalMinionsKilled": cs,
                "neutralMinionsKilled": 18 if pos == "JUNGLE" else 6,
                "goldEarned": gold,
                "totalDamageDealtToChampions": dmg,
                "damageDealtToObjectives": obj,
                "damageDealtToTurrets": turret,
                "visionScore": vis,
                "visionWardsBoughtInGame": 3 if is_me else 2,
                "summoner1Id": 4,
                "summoner2Id": 14,
                "perks": {
                    "styles": [
                        {"style": 8000, "selections": [{"perk": keystone}]},
                        {"style": 8200, "selections": []},
                    ]
                },
                "item0": items[0],
                "item1": items[1],
                "item2": items[2],
                "item3": items[3],
                "item4": items[4],
                "item5": items[5],
                "item6": items[6],
                "gameEndedInEarlySurrender": False,
            }
        )

    # Team 200 (enemy team)
    for offset, pos in enumerate(role_order, start=6):
        is_opp = pos == my_role
        if is_opp:
            opp_pid = offset
            champ_id = enemy_champ
            rname = "EnemyLaner"
        else:
            champ_id, rname = enemy_defaults[pos]

        if win:
            k, d, a = (3, 7, 5) if pos != "UTILITY" else (1, 7, 9)
            dmg, obj, turret, gold = (13500, 3200, 1200, 9400) if pos != "UTILITY" else (5800, 900, 300, 6800)
        else:
            k, d, a = (8, 3, 9) if pos != "UTILITY" else (2, 3, 16)
            dmg, obj, turret, gold = (21000, 7800, 4200, 12900) if pos != "UTILITY" else (8200, 2100, 1100, 8400)
        cs = 175 if pos not in ("JUNGLE", "UTILITY") else (150 if pos == "JUNGLE" else 32)
        vis = 48 if pos == "UTILITY" else 20

        participants.append(
            {
                "participantId": offset,
                "puuid": f"{match_id}_P{offset}",
                "riotIdGameName": rname,
                "riotIdTagline": "OPP",
                "teamId": 200,
                "teamPosition": pos,
                "championId": champ_id,
                "win": not bool(win),
                "kills": k,
                "deaths": d,
                "assists": a,
                "totalMinionsKilled": cs,
                "neutralMinionsKilled": 15 if pos == "JUNGLE" else 4,
                "goldEarned": gold,
                "totalDamageDealtToChampions": dmg,
                "damageDealtToObjectives": obj,
                "damageDealtToTurrets": turret,
                "visionScore": vis,
                "visionWardsBoughtInGame": 2,
                "summoner1Id": 4,
                "summoner2Id": 12,
                "perks": {
                    "styles": [
                        {"style": 8000, "selections": [{"perk": 8005}]},
                        {"style": 8400, "selections": []},
                    ]
                },
                "item0": 6692,
                "item1": 3009,
                "item2": 0,
                "item3": 0,
                "item4": 0,
                "item5": 0,
                "item6": 3340,
                "gameEndedInEarlySurrender": False,
            }
        )

    match_json = {
        "metadata": {"matchId": match_id},
        "info": {
            "queueId": spec["queue_id"],
            "gameVersion": f"{spec['patch']}.636.9832",
            "gameCreation": created_ms,
            "gameDuration": duration,
            "teams": [
                {"teamId": 100, "win": bool(win)},
                {"teamId": 200, "win": not bool(win)},
            ],
            "participants": participants,
        },
    }

    # Build 15-minute timeline frames with realistic events
    frames = []
    gd14 = spec["gd14"]
    xpd14 = spec["xpd14"]
    csd14 = spec["csd14"]
    roam_k = spec["roam_kills"]
    roam_a = spec["roam_assists"]
    solo_k = spec["solo_kills"]
    solo_d = spec["solo_deaths"]
    starter = spec["starter"]

    # Choose roam coordinates outside assigned lane
    roam_pos = {"x": 7400, "y": 7400} if my_role == "TOP" else {"x": 11800, "y": 2400}

    for minute in range(16):
        events: list[dict[str, Any]] = []
        if minute == 0:
            events.append(
                {
                    "type": "ITEM_PURCHASED",
                    "timestamp": 15_000,
                    "participantId": my_pid,
                    "itemId": starter,
                }
            )
        if minute == 5:
            for i in range(solo_k):
                events.append(
                    {
                        "type": "CHAMPION_KILL",
                        "timestamp": 310_000 + i * 60_000,
                        "killerId": my_pid,
                        "victimId": opp_pid,
                        "assistingParticipantIds": [],
                        "position": {"x": 2200, "y": 12200} if my_role == "TOP" else {"x": 7400, "y": 7400},
                    }
                )
            for i in range(solo_d):
                events.append(
                    {
                        "type": "CHAMPION_KILL",
                        "timestamp": 380_000 + i * 60_000,
                        "killerId": opp_pid,
                        "victimId": my_pid,
                        "assistingParticipantIds": [],
                        "position": {"x": 2200, "y": 12200} if my_role == "TOP" else {"x": 7400, "y": 7400},
                    }
                )
        if minute == 9:
            for i in range(roam_k):
                events.append(
                    {
                        "type": "CHAMPION_KILL",
                        "timestamp": 540_000 + i * 45_000,
                        "killerId": my_pid,
                        "victimId": 8 if my_role == "TOP" else 9,
                        "assistingParticipantIds": [2],
                        "position": roam_pos,
                    }
                )
            for i in range(roam_a):
                events.append(
                    {
                        "type": "CHAMPION_KILL",
                        "timestamp": 620_000 + i * 45_000,
                        "killerId": 3 if my_role == "TOP" else 4,
                        "victimId": 8 if my_role == "TOP" else 9,
                        "assistingParticipantIds": [my_pid],
                        "position": roam_pos,
                    }
                )
        if minute == 13 and win:
            events.append(
                {
                    "type": "BUILDING_KILL",
                    "timestamp": 790_000,
                    "buildingType": "TOWER_BUILDING",
                    "teamId": 200,  # Enemy lost tower -> Team 100 destroyed it
                }
            )
        elif minute == 14 and not win:
            events.append(
                {
                    "type": "BUILDING_KILL",
                    "timestamp": 850_000,
                    "buildingType": "TOWER_BUILDING",
                    "teamId": 100,
                }
            )

        pframes: dict[str, Any] = {}
        for pid in range(1, 11):
            base_gold = 500 + minute * 340
            base_xp = minute * 420
            base_cs = minute * 7
            if pid == my_pid and minute == 14:
                pframes[str(pid)] = {
                    "totalGold": base_gold + gd14,
                    "xp": base_xp + xpd14,
                    "minionsKilled": max(0, base_cs + csd14),
                    "jungleMinionsKilled": 2,
                }
            else:
                pframes[str(pid)] = {
                    "totalGold": base_gold,
                    "xp": base_xp,
                    "minionsKilled": base_cs,
                    "jungleMinionsKilled": 2,
                }

        frames.append({"timestamp": minute * 60_000, "events": events, "participantFrames": pframes})

    timeline_json = {"metadata": {"matchId": match_id}, "info": {"frames": frames}}
    return match_json, timeline_json


def clear_demo_data(conn: sqlite3.Connection) -> dict[str, int]:
    """Remove all DEMO_ accounts, matches, timelines, reviews, and rank snapshots."""
    raw_deleted = conn.execute("DELETE FROM raw_matches WHERE match_id LIKE 'DEMO_%';").rowcount
    acc_deleted = conn.execute("DELETE FROM accounts WHERE puuid LIKE 'DEMO_%';").rowcount
    conn.commit()
    return {"raw_matches_deleted": raw_deleted, "accounts_deleted": acc_deleted}


def seed_demo(db_path=DEFAULT_DB_PATH) -> dict[str, int]:
    """Populate database with realistic Quinn, Qiyana & Lissandra demo data."""
    init_database(db_path)

    with get_connection(db_path) as conn:
        _seed_static_subset(conn)

        upsert_account(
            conn,
            puuid=MAIN_PUUID,
            game_name="ValorScout",
            tag_line="NA1",
            platform_region="NA1",
            routing_region="americas",
            account_label="Main (Quinn Top)",
            is_active=1,
        )
        upsert_account(
            conn,
            puuid=SMURF_PUUID,
            game_name="IceBlade",
            tag_line="LA1",
            platform_region="LA1",
            routing_region="americas",
            account_label="Smurf (Mid/Top)",
            is_active=1,
        )

        now = datetime.now(timezone.utc)
        specs = [
            # Quinn Top matches (10 games)
            dict(match_id="DEMO_NA1_001", puuid=MAIN_PUUID, queue_id=420, patch="14.22", days_ago=14, role="TOP", my_champ=133, enemy_champ=122, win=1, duration_sec=1740, kda=(9, 2, 7), cs=214, dmg=27400, obj=8200, turret=7600, vision=29, gold=14200, keystone=8005, starter=1055, items=[3142, 3009, 6676, 3036, 0, 0, 3364], gd14=1150, xpd14=620, csd14=24, solo_kills=2, solo_deaths=0, roam_kills=2, roam_assists=2),
            dict(match_id="DEMO_NA1_002", puuid=MAIN_PUUID, queue_id=420, patch="14.22", days_ago=13, role="TOP", my_champ=133, enemy_champ=122, win=1, duration_sec=1860, kda=(7, 3, 9), cs=226, dmg=25100, obj=7400, turret=6900, vision=31, gold=13800, keystone=8021, starter=1055, items=[3142, 3009, 6676, 3031, 0, 0, 3364], gd14=780, xpd14=410, csd14=17, solo_kills=1, solo_deaths=0, roam_kills=1, roam_assists=3),
            dict(match_id="DEMO_NA1_003", puuid=MAIN_PUUID, queue_id=420, patch="14.22", days_ago=12, role="TOP", my_champ=133, enemy_champ=54, win=0, duration_sec=1920, kda=(3, 6, 4), cs=192, dmg=16400, obj=3100, turret=2100, vision=24, gold=10900, keystone=8005, starter=1055, items=[3142, 3009, 3036, 0, 0, 0, 3340], gd14=-650, xpd14=-380, csd14=-12, solo_kills=0, solo_deaths=1, roam_kills=0, roam_assists=1),
            dict(match_id="DEMO_NA1_004", puuid=MAIN_PUUID, queue_id=420, patch="14.22", days_ago=11, role="TOP", my_champ=133, enemy_champ=54, win=1, duration_sec=1790, kda=(6, 2, 11), cs=208, dmg=22900, obj=6800, turret=5800, vision=34, gold=13100, keystone=8021, starter=1083, items=[3142, 3009, 3036, 6676, 0, 0, 3364], gd14=420, xpd14=210, csd14=14, solo_kills=0, solo_deaths=0, roam_kills=2, roam_assists=4),
            dict(match_id="DEMO_NA1_005", puuid=MAIN_PUUID, queue_id=420, patch="14.23", days_ago=9, role="TOP", my_champ=133, enemy_champ=164, win=0, duration_sec=1680, kda=(8, 3, 5), cs=210, dmg=26200, obj=5900, turret=5100, vision=27, gold=13400, keystone=8005, starter=1055, items=[3142, 3009, 6676, 3814, 0, 0, 3364], gd14=920, xpd14=480, csd14=19, solo_kills=2, solo_deaths=0, roam_kills=2, roam_assists=1, team_gap=True),
            dict(match_id="DEMO_NA1_006", puuid=MAIN_PUUID, queue_id=420, patch="14.23", days_ago=8, role="TOP", my_champ=133, enemy_champ=24, win=1, duration_sec=1650, kda=(10, 1, 6), cs=219, dmg=28100, obj=9100, turret=8400, vision=30, gold=14600, keystone=8230, starter=1055, items=[3142, 3009, 6676, 3036, 0, 0, 3364], gd14=1340, xpd14=750, csd14=28, solo_kills=2, solo_deaths=0, roam_kills=3, roam_assists=1),
            dict(match_id="DEMO_NA1_007", puuid=MAIN_PUUID, queue_id=440, patch="14.23", days_ago=6, role="TOP", my_champ=133, enemy_champ=266, win=1, duration_sec=1820, kda=(8, 4, 8), cs=205, dmg=24600, obj=7100, turret=6400, vision=26, gold=13500, keystone=8021, starter=1055, items=[3142, 3009, 6676, 3036, 0, 0, 3340], gd14=640, xpd14=320, csd14=15, solo_kills=1, solo_deaths=1, roam_kills=2, roam_assists=2),
            dict(match_id="DEMO_NA1_008", puuid=MAIN_PUUID, queue_id=420, patch="14.23", days_ago=4, role="TOP", my_champ=133, enemy_champ=86, win=1, duration_sec=1590, kda=(7, 1, 8), cs=202, dmg=23400, obj=8600, turret=7900, vision=28, gold=13200, keystone=8230, starter=1055, items=[3142, 3009, 6676, 0, 0, 0, 3364], gd14=1080, xpd14=590, csd14=22, solo_kills=1, solo_deaths=0, roam_kills=2, roam_assists=3),
            dict(match_id="DEMO_NA1_009", puuid=MAIN_PUUID, queue_id=420, patch="14.23", days_ago=2, role="TOP", my_champ=133, enemy_champ=122, win=0, duration_sec=1890, kda=(4, 7, 3), cs=176, dmg=17200, obj=2800, turret=1900, vision=21, gold=10300, keystone=8005, starter=1055, items=[3142, 3009, 6676, 0, 0, 0, 3340], gd14=-950, xpd14=-520, csd14=-19, solo_kills=0, solo_deaths=2, roam_kills=0, roam_assists=1),
            dict(match_id="DEMO_NA1_010", puuid=MAIN_PUUID, queue_id=420, patch="14.23", days_ago=1, role="TOP", my_champ=133, enemy_champ=54, win=1, duration_sec=1710, kda=(5, 2, 12), cs=212, dmg=21800, obj=7600, turret=6200, vision=33, gold=12900, keystone=8021, starter=1083, items=[3142, 3009, 3036, 6676, 0, 0, 3364], gd14=510, xpd14=290, csd14=16, solo_kills=0, solo_deaths=0, roam_kills=2, roam_assists=4),
            # Qiyana Mid matches (4 games)
            dict(match_id="DEMO_LA1_011", puuid=SMURF_PUUID, queue_id=420, patch="14.22", days_ago=10, role="MIDDLE", my_champ=246, enemy_champ=134, win=1, duration_sec=1680, kda=(11, 3, 7), cs=198, dmg=26900, obj=6400, turret=4900, vision=25, gold=13900, keystone=8112, starter=1036, items=[6697, 3158, 6698, 3814, 0, 0, 3364], gd14=890, xpd14=410, csd14=11, solo_kills=2, solo_deaths=0, roam_kills=3, roam_assists=2),
            dict(match_id="DEMO_LA1_012", puuid=SMURF_PUUID, queue_id=420, patch="14.23", days_ago=7, role="MIDDLE", my_champ=246, enemy_champ=103, win=0, duration_sec=1950, kda=(9, 4, 6), cs=206, dmg=27800, obj=5100, turret=3400, vision=28, gold=13700, keystone=8112, starter=1036, items=[6697, 3158, 6698, 3814, 0, 0, 3364], gd14=620, xpd14=240, csd14=8, solo_kills=1, solo_deaths=0, roam_kills=2, roam_assists=1, team_gap=True),
            dict(match_id="DEMO_LA1_013", puuid=SMURF_PUUID, queue_id=440, patch="14.23", days_ago=5, role="MIDDLE", my_champ=246, enemy_champ=61, win=1, duration_sec=1720, kda=(8, 2, 9), cs=194, dmg=23900, obj=7200, turret=4800, vision=26, gold=13200, keystone=8369, starter=1036, items=[6698, 3158, 3142, 3814, 0, 0, 3364], gd14=540, xpd14=190, csd14=6, solo_kills=1, solo_deaths=0, roam_kills=2, roam_assists=3),
            dict(match_id="DEMO_LA1_014", puuid=SMURF_PUUID, queue_id=420, patch="14.23", days_ago=1, role="MIDDLE", my_champ=246, enemy_champ=134, win=0, duration_sec=1770, kda=(3, 6, 4), cs=168, dmg=15900, obj=2500, turret=1500, vision=19, gold=10100, keystone=8112, starter=1036, items=[6697, 3158, 6698, 0, 0, 0, 3364], gd14=-840, xpd14=-450, csd14=-16, solo_kills=0, solo_deaths=2, roam_kills=1, roam_assists=0),
            # Lissandra Mid matches (4 games)
            dict(match_id="DEMO_LA1_015", puuid=SMURF_PUUID, queue_id=420, patch="14.22", days_ago=11, role="MIDDLE", my_champ=127, enemy_champ=238, win=1, duration_sec=1840, kda=(6, 2, 14), cs=204, dmg=24200, obj=5800, turret=4100, vision=32, gold=13100, keystone=8112, starter=1056, items=[6655, 3020, 3157, 4645, 0, 0, 3364], gd14=740, xpd14=380, csd14=14, solo_kills=1, solo_deaths=0, roam_kills=1, roam_assists=4),
            dict(match_id="DEMO_LA1_016", puuid=SMURF_PUUID, queue_id=420, patch="14.23", days_ago=6, role="MIDDLE", my_champ=127, enemy_champ=238, win=1, duration_sec=1760, kda=(5, 3, 12), cs=199, dmg=22100, obj=6200, turret=3900, vision=35, gold=12600, keystone=8439, starter=1056, items=[3152, 3020, 3157, 4645, 0, 0, 3364], gd14=480, xpd14=260, csd14=9, solo_kills=0, solo_deaths=0, roam_kills=1, roam_assists=3),
            dict(match_id="DEMO_LA1_017", puuid=SMURF_PUUID, queue_id=440, patch="14.23", days_ago=3, role="MIDDLE", my_champ=127, enemy_champ=103, win=1, duration_sec=1690, kda=(7, 2, 11), cs=208, dmg=23700, obj=5500, turret=4400, vision=31, gold=13000, keystone=8112, starter=1056, items=[6655, 3020, 3157, 0, 0, 0, 3364], gd14=610, xpd14=310, csd14=13, solo_kills=1, solo_deaths=0, roam_kills=2, roam_assists=3),
            dict(match_id="DEMO_LA1_018", puuid=SMURF_PUUID, queue_id=420, patch="14.23", days_ago=0, role="MIDDLE", my_champ=127, enemy_champ=61, win=0, duration_sec=1910, kda=(4, 5, 9), cs=188, dmg=19800, obj=3900, turret=2100, vision=29, gold=11300, keystone=8229, starter=1056, items=[6655, 3020, 3157, 0, 0, 0, 3340], gd14=-410, xpd14=-210, csd14=-11, solo_kills=0, solo_deaths=1, roam_kills=1, roam_assists=1),
        ]

        for s in specs:
            s["created_ms"] = int((now - timedelta(days=s["days_ago"], hours=2)).timestamp() * 1000)
            match_json, timeline_json = _build_synthetic_match_and_timeline(s)
            conn.execute(
                """
                INSERT OR REPLACE INTO raw_matches (match_id, routing_region, payload_json)
                VALUES (?, 'americas', ?);
                """,
                (s["match_id"], json.dumps(match_json)),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO raw_timelines (match_id, payload_json)
                VALUES (?, ?);
                """,
                (s["match_id"], json.dumps(timeline_json)),
            )
        conn.commit()

        # Run real Silver transformer + Impact Score algorithm
        transform_pending_matches(conn, reprocess_all=True)

        # Seed starter Gold Matchup Guides
        guides = [
            dict(
                my_champion_id=133,
                my_role="TOP",
                enemy_champion_id=122,
                difficulty_tier="Easy",
                enemy_key_cooldowns=(
                    "• Darius E (Apprehend): 24s CD Lv1 — NEVER waste Quinn E offensively before he uses E or you die to Ghost.\n"
                    "• Ghost: 210s CD — Respect wave pushed near his tower when Ghost is up."
                ),
                recommended_keystone_id=8230,
                recommended_secondary_tree="Precision (Triumph / Alacrity)",
                recommended_summoners="Flash / Ignite (or Exhaust)",
                recommended_starting_item="Doran's Blade",
                early_game_plan=(
                    "Lv 1–3: Start E. Hold E strictly to cancel his E pull or escape Ghost. "
                    "Crash wave 3, bounce wave 4, and freeze near your turret so he cannot run you down."
                ),
                mid_game_plan=(
                    "Lv 6–13: Hard shove cannon waves and fly mid/enemy jungle with R. "
                    "Youmuu's + Swifties makes it impossible for Darius to ever touch you on sidelane."
                ),
                late_game_plan=(
                    "Lv 14+: Pull him to side waves so he misses Baron/Dragon fights, then R-rotate first to force 5v4."
                ),
                core_build_notes="Youmuu's Ghostblade -> Boots of Swiftness -> The Collector -> Lord Dominik's",
                situational_items_notes="Edge of Night (if enemy has point-click engage) or Mortal Reminder vs heavy healing.",
            ),
            dict(
                my_champion_id=133,
                my_role="TOP",
                enemy_champion_id=54,
                difficulty_tier="Hard",
                enemy_key_cooldowns=(
                    "• Malphite Q (Seismic Shard): 8s CD — Comet + Q poke chunks hard; keep Passive shield down.\n"
                    "• Malphite R (Unstoppable Force): 130s CD Lv6 — Flash or stay out of lethal range below 65% HP."
                ),
                recommended_keystone_id=8021,
                recommended_secondary_tree="Resolve (Second Wind / Overgrowth)",
                recommended_summoners="Flash / Teleport",
                recommended_starting_item="Cull or Doran's Blade",
                early_game_plan=(
                    "Lv 1–5: Auto him every time his passive shield is about to reset. "
                    "Don't trade into stacked waves; sustain his Q poke with Fleet Footwork + Second Wind."
                ),
                mid_game_plan=(
                    "Lv 6–13: Once he buys Plated Steelcaps + Warden's Mail, stop trying to solo-kill him. "
                    "Proxy/shove fast and live in mid lane + enemy jungle with R."
                ),
                late_game_plan=(
                    "Lv 14+: Never stand stacked with your ADC in 5v5s. Split opposite objective and force him to answer or waste R."
                ),
                core_build_notes="Youmuu's Ghostblade -> Boots of Swiftness -> Lord Dominik's Regards -> The Collector",
                situational_items_notes="Edge of Night blocks Malphite R engage; Maw if enemy AP heavy.",
            ),
            dict(
                my_champion_id=246,
                my_role="MIDDLE",
                enemy_champion_id=134,
                difficulty_tier="Medium",
                enemy_key_cooldowns=(
                    "• Syndra E (Scatter the Weak): 17s CD — Your #1 kill window is immediately after she whiffs E.\n"
                    "• Syndra Q: 7s CD — Step sideways while last-hitting so she can't Q you and the wave together."
                ),
                recommended_keystone_id=8112,
                recommended_secondary_tree="Precision (Presence of Mind / Last Stand)",
                recommended_summoners="Flash / Ignite",
                recommended_starting_item="Long Sword + Refillable",
                early_game_plan=(
                    "Lv 1–2: Concede CS to stay >80% HP. At Lv 3 with Grass/Ice Q, threaten E-Q-W-Q whenever her E is on cooldown."
                ),
                mid_game_plan=(
                    "Lv 6–13: Push with Profane Hydra and fight around Dragon/Grubs pits where walls guarantee R stun."
                ),
                late_game_plan=(
                    "Lv 14+: Flank from fog of war with Edge of Night so Syndra E cannot knock you back mid-combo."
                ),
                core_build_notes="Hubris / Profane Hydra -> Ionian Boots -> Edge of Night -> Serylda's",
                situational_items_notes="Edge of Night is mandatory 2nd/3rd item vs Syndra E.",
            ),
            dict(
                my_champion_id=127,
                my_role="MIDDLE",
                enemy_champion_id=238,
                difficulty_tier="Easy",
                enemy_key_cooldowns=(
                    "• Zed W (Living Shadow): 20s CD — Punish aggressively for 15 seconds after W expires.\n"
                    "• Zed R (Death Mark): Always spawns directly BEHIND you — buffer W + Self-R."
                ),
                recommended_keystone_id=8112,
                recommended_secondary_tree="Sorcery (Manaflow Band / Transcendence)",
                recommended_summoners="Flash / Teleport",
                recommended_starting_item="Doran's Ring",
                early_game_plan=(
                    "Lv 1–5: Harass through minions with Q splash. Hold W whenever Zed still has W swap available."
                ),
                mid_game_plan=(
                    "Lv 6–13: Never waste R before Zed R's you. Shove wave with Q+W and follow his roams or take mid plates."
                ),
                late_game_plan=(
                    "Lv 14+: Peel your carries by locking Zed down with W/R the instant he exits Death Mark."
                ),
                core_build_notes="Luden's Companion -> Sorcerer's Shoes -> Zhonya's Hourglass -> Shadowflame",
                situational_items_notes="Early Seeker's Armguard completely shuts down Zed's lethality spike.",
            ),
        ]
        for g in guides:
            upsert_matchup_guide(conn, g)

        # Seed 12 post-match reviews (leaving 6 matches pending for Tab 2 testing)
        reviews = [
            ("DEMO_NA1_001", MAIN_PUUID, "Won Hard", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Held E every time until Darius used E. Crashed wave 3 and roamed mid twice with R."),
            ("DEMO_NA1_002", MAIN_PUUID, "Slight Lead", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Fleet felt super safe vs Ghost Darius. Rotated to Grubs first."),
            ("DEMO_NA1_003", MAIN_PUUID, "Lost Hard", "Got Out-Sustained/Poked", "Stayed in Lane Too Long", "Bad Build/Runes", "Took PTA instead of Fleet into Malphite and got poked out of lane. Should go Fleet + Second Wind and roam post-6."),
            ("DEMO_NA1_004", MAIN_PUUID, "Slight Lead", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Cull + Fleet worked great vs Malphite! Ignored him after Steelcaps and snowballed bot lane."),
            ("DEMO_NA1_005", MAIN_PUUID, "Won Hard", "Followed Plan", "Great Roams", "Team/Jungle Diff", "Solo killed Camille twice and got 1st impact rank, but bot/jg went 2-16 before 15m."),
            ("DEMO_NA1_006", MAIN_PUUID, "Won Hard", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Phase Rush completely neutralized Jax Q+E jump. Free sidelane pressure all game."),
            ("DEMO_NA1_007", MAIN_PUUID, "Slight Lead", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Dodged Aatrox Q1/Q2 with Fleet ms; roamed mid after every cannon wave."),
            ("DEMO_NA1_008", MAIN_PUUID, "Won Hard", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Phase Rush vs Garen Q+Stridebreaker is unplayable for him."),
            ("DEMO_LA1_011", SMURF_PUUID, "Won Hard", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Baited Syndra E at level 3 and snowballed bot river skirmishes."),
            ("DEMO_LA1_012", SMURF_PUUID, "Slight Lead", "Followed Plan", "Great Roams", "Team/Jungle Diff", "Won lane vs Ahri and landed 3-man R at dragon, unlucky sidelane collapse."),
            ("DEMO_LA1_015", SMURF_PUUID, "Won Hard", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Buffered W behind me on Zed R twice. Free teamfights with Zhonya."),
            ("DEMO_LA1_016", SMURF_PUUID, "Slight Lead", "Followed Plan", "Great Roams", "My Lane/Roam Snowball", "Aftershock + Rocketbelt made Zed unable to play the game."),
        ]
        for mid, puuid, lane, trade, roam, reason, note in reviews:
            save_match_review(conn, mid, puuid, lane, trade, roam, reason, note)

        # Seed LP Rank Snapshots across 14 days so Tab 3 climb chart is rich right away
        conn.execute("DELETE FROM fact_rank_snapshots WHERE puuid LIKE 'DEMO_%';")
        rank_series = [
            # Main account climbing Emerald IV -> Emerald II (Solo/Duo)
            (MAIN_PUUID, "RANKED_SOLO_5x5", "EMERALD", "IV", 32, 42, 40, 14),
            (MAIN_PUUID, "RANKED_SOLO_5x5", "EMERALD", "IV", 68, 44, 40, 12),
            (MAIN_PUUID, "RANKED_SOLO_5x5", "EMERALD", "IV", 49, 44, 41, 11),
            (MAIN_PUUID, "RANKED_SOLO_5x5", "EMERALD", "III", 14, 46, 41, 9),
            (MAIN_PUUID, "RANKED_SOLO_5x5", "EMERALD", "III", 52, 48, 42, 6),
            (MAIN_PUUID, "RANKED_SOLO_5x5", "EMERALD", "III", 79, 50, 42, 4),
            (MAIN_PUUID, "RANKED_SOLO_5x5", "EMERALD", "III", 61, 50, 43, 2),
            (MAIN_PUUID, "RANKED_SOLO_5x5", "EMERALD", "II", 18, 52, 43, 1),
            # Main account Flex
            (MAIN_PUUID, "RANKED_FLEX_SR", "PLATINUM", "I", 45, 14, 10, 10),
            (MAIN_PUUID, "RANKED_FLEX_SR", "PLATINUM", "I", 72, 15, 10, 6),
            # Smurf account climbing Platinum II -> Emerald IV (Solo/Duo)
            (SMURF_PUUID, "RANKED_SOLO_5x5", "PLATINUM", "II", 40, 21, 16, 11),
            (SMURF_PUUID, "RANKED_SOLO_5x5", "PLATINUM", "I", 12, 23, 16, 9),
            (SMURF_PUUID, "RANKED_SOLO_5x5", "PLATINUM", "I", 48, 25, 17, 6),
            (SMURF_PUUID, "RANKED_SOLO_5x5", "PLATINUM", "I", 82, 27, 17, 3),
            (SMURF_PUUID, "RANKED_SOLO_5x5", "EMERALD", "IV", 15, 28, 18, 0),
        ]
        for puuid, qtype, tier, div, lp, w, l, days_ago in rank_series:
            ts = (now - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """
                INSERT INTO fact_rank_snapshots (
                    puuid, queue_type, tier, division, league_points, absolute_lp, wins, losses, captured_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (puuid, qtype, tier, div, lp, compute_absolute_lp(tier, div, lp), w, l, ts),
            )
        conn.commit()

    return {
        "matches": len(specs),
        "guides": len(guides),
        "reviews": len(reviews),
        "pending_reviews": len(specs) - len(reviews),
        "rank_snapshots": len(rank_series),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or clear demo data for the Quinn Matchup Guide app.")
    parser.add_argument("--clear", action="store_true", help="Remove all DEMO_ records from the database.")
    args = parser.parse_args()

    init_database(DEFAULT_DB_PATH)
    if args.clear:
        with get_connection(DEFAULT_DB_PATH) as conn:
            res = clear_demo_data(conn)
        print(f"Cleared demo data: {res}")
    else:
        res = seed_demo(DEFAULT_DB_PATH)
        print(
            f"Demo data seeded into {DEFAULT_DB_PATH}:\n"
            f"  - {res['matches']} matches (via full Bronze -> Silver + Impact Score pipeline)\n"
            f"  - {res['guides']} starter matchup guides\n"
            f"  - {res['reviews']} completed reviews + {res['pending_reviews']} pending reviews\n"
            f"  - {res['rank_snapshots']} LP rank snapshots"
        )


if __name__ == "__main__":
    main()
