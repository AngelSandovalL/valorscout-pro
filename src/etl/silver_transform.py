"""Module 3: Bronze JSON -> Silver relational tables (Match-V5 + Timeline + Impact Score)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from src.etl.impact_score import compute_match_impact_scores


VALID_POSITIONS = {"TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"}

# Common League starting items (Doran's, Cull, Dark Seal, Long Sword, Jungle Pets, World Atlas)
STARTER_ITEM_IDS = {
    1054,  # Doran's Shield
    1055,  # Doran's Blade
    1056,  # Doran's Ring
    1082,  # Dark Seal
    1083,  # Cull
    1036,  # Long Sword
    1001,  # Boots
    1101,  # Scorchclaw Pup
    1102,  # Gustwalker Hatchling
    1103,  # Mosstomper Seedling
    3865,  # World Atlas
}
IGNORED_STARTER_IDS = {
    2003,  # Health Potion
    2031,  # Refillable Potion
    2055,  # Control Ward
    3340,  # Stealth Ward
    3363,  # Farsight Alteration
    3364,  # Oracle Lens
}


def _extract_patch(game_version: str) -> str:
    parts = (game_version or "").split(".")
    if len(parts) >= 2:
        return f"{parts[0]}.{parts[1]}"
    return game_version or "unknown"


def _normalize_position(raw_pos: str | None) -> str:
    pos = (raw_pos or "").upper().strip()
    return pos if pos in VALID_POSITIONS else "UNKNOWN"


def _clean_item_slot(item_id: Any) -> int | None:
    try:
        val = int(item_id)
        return val if val > 0 else None
    except (TypeError, ValueError):
        return None


def _is_in_base(x: int, y: int) -> bool:
    return (x < 3300 and y < 3300) or (x > 11500 and y > 11500)


def _is_in_assigned_lane(role: str, x: int, y: int) -> bool:
    """Return True if (x, y) on Summoner's Rift lies inside the player's home lane."""
    if role == "TOP":
        return (x < 4300 and y > 4000) or (y > 10700 and x < 11000)
    if role in ("BOTTOM", "UTILITY"):
        return (y < 4300 and x > 4000) or (x > 10700 and y < 11000)
    if role == "MIDDLE":
        return abs(x - y) < 2300 and 3400 < x < 11600 and 3400 < y < 11600
    # Junglers roam across the entire map by design
    return True


def _ensure_champions_exist(
    conn: sqlite3.Connection, participants_raw: list[dict[str, Any]]
) -> None:
    """Insert placeholder dim_champions rows if a match references an unsynced champion ID."""
    existing = {
        int(row[0]) for row in conn.execute("SELECT champion_id FROM dim_champions;").fetchall()
    }
    missing = []
    for p in participants_raw:
        cid = int(p.get("championId", 0))
        if cid > 0 and cid not in existing:
            cname = p.get("championName") or f"Champion_{cid}"
            missing.append((cid, cname, cname, "", None, "fallback"))
            existing.add(cid)

    if missing:
        conn.executemany(
            """
            INSERT OR IGNORE INTO dim_champions (
                champion_id, champion_key, name, title, icon_url, ddragon_version
            )
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            missing,
        )


def _parse_timeline(
    timeline_payload: dict[str, Any] | None,
    participants_by_pid: dict[int, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[int, int | None]]:
    """Extract @14m benchmarks, solo kills/deaths, roam takedowns, first tower & starting items.

    Returns:
        (timeline_metrics_by_puuid, starting_item_by_pid)
    """
    metrics_by_puuid: dict[str, dict[str, Any]] = {}
    starting_item_by_pid: dict[int, int | None] = {}

    if not timeline_payload:
        return metrics_by_puuid, starting_item_by_pid

    frames = timeline_payload.get("info", {}).get("frames", [])
    if not frames:
        return metrics_by_puuid, starting_item_by_pid

    # Initialize per-participant accumulators
    early_solo_kills = {pid: 0 for pid in participants_by_pid}
    early_solo_deaths = {pid: 0 for pid in participants_by_pid}
    roam_kills = {pid: 0 for pid in participants_by_pid}
    roam_assists = {pid: 0 for pid in participants_by_pid}
    first_purchase_fallback: dict[int, int] = {}
    team_first_tower_sec: dict[int, int] = {}

    for frame in frames:
        for ev in frame.get("events", []):
            ev_type = ev.get("type")
            ts = int(ev.get("timestamp", 0))

            # Starting item (< 2:00)
            if ev_type == "ITEM_PURCHASED" and ts <= 120_000:
                pid = int(ev.get("participantId", 0))
                item_id = int(ev.get("itemId", 0))
                if pid in participants_by_pid and item_id > 0:
                    if item_id in STARTER_ITEM_IDS and pid not in starting_item_by_pid:
                        starting_item_by_pid[pid] = item_id
                    elif item_id not in IGNORED_STARTER_IDS and pid not in first_purchase_fallback:
                        first_purchase_fallback[pid] = item_id

            # Champion kills -> solo kills/deaths (< 14:00) & roam takedowns (4:00 - 20:00)
            elif ev_type == "CHAMPION_KILL":
                killer_id = int(ev.get("killerId", 0))
                victim_id = int(ev.get("victimId", 0))
                assists = [int(a) for a in (ev.get("assistingParticipantIds") or [])]

                if ts <= 840_000 and killer_id in participants_by_pid and victim_id in participants_by_pid:
                    if not assists:
                        early_solo_kills[killer_id] += 1
                        early_solo_deaths[victim_id] += 1

                if 240_000 <= ts <= 1_200_000:
                    pos = ev.get("position") or {}
                    x, y = int(pos.get("x", 0)), int(pos.get("y", 0))
                    if (x > 0 or y > 0) and not _is_in_base(x, y):
                        if killer_id in participants_by_pid:
                            role = participants_by_pid[killer_id]["team_position"]
                            if role in ("TOP", "MIDDLE", "BOTTOM", "UTILITY") and not _is_in_assigned_lane(role, x, y):
                                roam_kills[killer_id] += 1
                        for aid in assists:
                            if aid in participants_by_pid:
                                role = participants_by_pid[aid]["team_position"]
                                if role in ("TOP", "MIDDLE", "BOTTOM", "UTILITY") and not _is_in_assigned_lane(role, x, y):
                                    roam_assists[aid] += 1

            # First turret destroyed by each team
            elif ev_type == "BUILDING_KILL" and ev.get("buildingType") == "TOWER_BUILDING":
                # In Riot timelines, teamId on BUILDING_KILL is the team that LOST the tower
                lost_team = int(ev.get("teamId", 0))
                destroyer_team = 200 if lost_team == 100 else (100 if lost_team == 200 else 0)
                if destroyer_team and destroyer_team not in team_first_tower_sec:
                    team_first_tower_sec[destroyer_team] = ts // 1000

    for pid, fallback_item in first_purchase_fallback.items():
        starting_item_by_pid.setdefault(pid, fallback_item)

    # Extract @14m stats (or final frame if game ended between 10m and 14m)
    snap_by_pid: dict[int, dict[str, int]] = {}
    target_frame = None
    if len(frames) > 14:
        target_frame = frames[14]
    elif len(frames) >= 11:
        target_frame = frames[-1]

    if target_frame:
        pframes = target_frame.get("participantFrames", {})
        for pid_str, pf in pframes.items():
            pid = int(pid_str)
            snap_by_pid[pid] = {
                "gold": int(pf.get("totalGold", 0)),
                "xp": int(pf.get("xp", 0)),
                "cs": int(pf.get("minionsKilled", 0)) + int(pf.get("jungleMinionsKilled", 0)),
            }

    # Map puuid -> pid for opponent diff lookup
    pid_by_puuid = {p["puuid"]: pid for pid, p in participants_by_pid.items()}

    for pid, p in participants_by_pid.items():
        puuid = p["puuid"]
        snap = snap_by_pid.get(pid)
        opp_puuid = p.get("opponent_puuid")
        opp_pid = pid_by_puuid.get(opp_puuid) if opp_puuid else None
        opp_snap = snap_by_pid.get(opp_pid) if opp_pid else None

        metrics_by_puuid[puuid] = {
            "gold_at_14": snap["gold"] if snap else None,
            "xp_at_14": snap["xp"] if snap else None,
            "cs_at_14": snap["cs"] if snap else None,
            "gold_diff_at_14": (snap["gold"] - opp_snap["gold"]) if (snap and opp_snap) else None,
            "xp_diff_at_14": (snap["xp"] - opp_snap["xp"]) if (snap and opp_snap) else None,
            "cs_diff_at_14": (snap["cs"] - opp_snap["cs"]) if (snap and opp_snap) else None,
            "early_solo_kills": early_solo_kills[pid],
            "early_solo_deaths": early_solo_deaths[pid],
            "roam_kills": roam_kills[pid],
            "roam_assists": roam_assists[pid],
            "first_tower_sec": team_first_tower_sec.get(p["team_id"]),
        }

    return metrics_by_puuid, starting_item_by_pid


def transform_match(
    conn: sqlite3.Connection,
    match_id: str,
    tracked_puuids: set[str],
) -> bool:
    """Transform one raw_matches (+ optional raw_timelines) record into Silver tables."""
    raw_row = conn.execute(
        "SELECT payload_json FROM raw_matches WHERE match_id = ?;",
        (match_id,),
    ).fetchone()
    if not raw_row:
        return False

    match_data = json.loads(raw_row["payload_json"])
    info = match_data.get("info", {})
    participants_raw = info.get("participants", [])
    if not participants_raw:
        return False

    # Skip non-5v5 modes (e.g., 16-player Arena) that don't fit 10-player team 100/200 schema
    if len(participants_raw) > 10 or any(
        int(p.get("teamId", 0)) not in (100, 200) or int(p.get("participantId", 0)) > 10
        for p in participants_raw
    ):
        return False

    _ensure_champions_exist(conn, participants_raw)

    game_duration_sec = int(info.get("gameDuration", 0))
    # Handle legacy millisecond durations if ever encountered
    if game_duration_sec > 100_000:
        game_duration_sec //= 1000

    early_surrender = any(bool(p.get("gameEndedInEarlySurrender")) for p in participants_raw)
    is_remake = 1 if (game_duration_sec < 300 or (early_surrender and game_duration_sec < 360)) else 0

    winning_team_id = None
    for team in info.get("teams", []):
        if team.get("win"):
            winning_team_id = int(team["teamId"])
            break

    game_version = str(info.get("gameVersion", ""))
    patch = _extract_patch(game_version)

    conn.execute(
        """
        INSERT INTO fact_matches (
            match_id, queue_id, game_version, patch,
            game_creation_ts, game_duration_sec, winning_team_id, is_remake, transformed_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(match_id) DO UPDATE SET
            queue_id = excluded.queue_id,
            game_version = excluded.game_version,
            patch = excluded.patch,
            game_creation_ts = excluded.game_creation_ts,
            game_duration_sec = excluded.game_duration_sec,
            winning_team_id = excluded.winning_team_id,
            is_remake = excluded.is_remake,
            transformed_at = CURRENT_TIMESTAMP;
        """,
        (
            match_id,
            int(info.get("queueId", 0)),
            game_version,
            patch,
            int(info.get("gameCreation", 0)),
            game_duration_sec,
            winning_team_id,
            is_remake,
        ),
    )

    # Pre-compute total team kills for Kill Participation
    team_kills: dict[int, int] = {100: 0, 200: 0}
    for p in participants_raw:
        tid = int(p.get("teamId", 100))
        team_kills[tid] = team_kills.get(tid, 0) + int(p.get("kills", 0))

    # Index opponents by (team_id, team_position)
    by_team_pos: dict[tuple[int, str], dict[str, Any]] = {}
    for p in participants_raw:
        pos = _normalize_position(p.get("teamPosition") or p.get("individualPosition"))
        if pos != "UNKNOWN":
            by_team_pos[(int(p["teamId"]), pos)] = p

    participants_list: list[dict[str, Any]] = []
    participants_by_pid: dict[int, dict[str, Any]] = {}

    for p in participants_raw:
        pid = int(p["participantId"])
        puuid = str(p["puuid"])
        team_id = int(p["teamId"])
        enemy_team = 200 if team_id == 100 else 100
        pos = _normalize_position(p.get("teamPosition") or p.get("individualPosition"))
        opp = by_team_pos.get((enemy_team, pos)) if pos != "UNKNOWN" else None

        kills = int(p.get("kills", 0))
        deaths = int(p.get("deaths", 0))
        assists = int(p.get("assists", 0))
        t_kills = team_kills.get(team_id, 0)
        kp = round((kills + assists) / t_kills, 4) if t_kills > 0 else 0.0

        perks = p.get("perks") or {}
        styles = perks.get("styles") or []
        primary_style = styles[0] if len(styles) > 0 else {}
        secondary_style = styles[1] if len(styles) > 1 else {}
        primary_selections = primary_style.get("selections") or []
        keystone_id = int(primary_selections[0]["perk"]) if primary_selections else None

        riot_game_name = p.get("riotIdGameName") or p.get("summonerName") or ""
        riot_tag = p.get("riotIdTagline") or ""
        riot_display = f"{riot_game_name}#{riot_tag}" if (riot_game_name and riot_tag) else (riot_game_name or None)

        record = {
            "match_id": match_id,
            "puuid": puuid,
            "riot_id_name": riot_display,
            "participant_id": pid,
            "team_id": team_id,
            "is_tracked_account": 1 if puuid in tracked_puuids else 0,
            "champion_id": int(p["championId"]),
            "team_position": pos,
            "opponent_puuid": str(opp["puuid"]) if opp else None,
            "opponent_champion_id": int(opp["championId"]) if opp else None,
            "win": 1 if p.get("win") else 0,
            "kills": kills,
            "deaths": deaths,
            "assists": assists,
            "cs_total": int(p.get("totalMinionsKilled", 0)) + int(p.get("neutralMinionsKilled", 0)),
            "gold_earned": int(p.get("goldEarned", 0)),
            "total_damage_to_champions": int(p.get("totalDamageDealtToChampions", 0)),
            "damage_to_objectives": int(p.get("damageDealtToObjectives", 0)),
            "damage_to_turrets": int(p.get("damageDealtToTurrets", 0)),
            "vision_score": int(p.get("visionScore", 0)),
            "control_wards_bought": int(p.get("visionWardsBoughtInGame", 0)),
            "kill_participation": kp,
            "keystone_rune_id": keystone_id,
            "primary_tree_id": int(primary_style["style"]) if primary_style.get("style") else None,
            "secondary_tree_id": int(secondary_style["style"]) if secondary_style.get("style") else None,
            "summoner1_id": int(p["summoner1Id"]) if p.get("summoner1Id") else None,
            "summoner2_id": int(p["summoner2Id"]) if p.get("summoner2Id") else None,
            "item0": _clean_item_slot(p.get("item0")),
            "item1": _clean_item_slot(p.get("item1")),
            "item2": _clean_item_slot(p.get("item2")),
            "item3": _clean_item_slot(p.get("item3")),
            "item4": _clean_item_slot(p.get("item4")),
            "item5": _clean_item_slot(p.get("item5")),
            "item6": _clean_item_slot(p.get("item6")),
            "role_bound_item": _clean_item_slot(p.get("roleBoundItem")),
        }
        participants_list.append(record)
        participants_by_pid[pid] = record

    # Parse timeline if available
    tl_row = conn.execute(
        "SELECT payload_json FROM raw_timelines WHERE match_id = ?;",
        (match_id,),
    ).fetchone()
    tl_payload = json.loads(tl_row["payload_json"]) if tl_row else None
    timeline_by_puuid, starting_item_by_pid = _parse_timeline(tl_payload, participants_by_pid)

    # Compute 10-player Impact Score & game classification
    impact_by_puuid = compute_match_impact_scores(
        participants_list, timeline_by_puuid, game_duration_sec
    )

    for rec in participants_list:
        puuid = rec["puuid"]
        pid = rec["participant_id"]
        imp = impact_by_puuid.get(puuid, {})
        conn.execute(
            """
            INSERT INTO fact_match_participants (
                match_id, puuid, riot_id_name, participant_id, team_id, is_tracked_account,
                champion_id, team_position, opponent_puuid, opponent_champion_id, win,
                kills, deaths, assists, cs_total, gold_earned,
                total_damage_to_champions, damage_to_objectives, damage_to_turrets,
                vision_score, control_wards_bought, kill_participation,
                keystone_rune_id, primary_tree_id, secondary_tree_id,
                summoner1_id, summoner2_id, starting_item_id,
                item0, item1, item2, item3, item4, item5, item6, role_bound_item,
                impact_score, impact_rank, game_classification
            )
            VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?
            )
            ON CONFLICT(match_id, puuid) DO UPDATE SET
                riot_id_name = excluded.riot_id_name,
                is_tracked_account = excluded.is_tracked_account,
                opponent_puuid = excluded.opponent_puuid,
                opponent_champion_id = excluded.opponent_champion_id,
                starting_item_id = excluded.starting_item_id,
                role_bound_item = excluded.role_bound_item,
                impact_score = excluded.impact_score,
                impact_rank = excluded.impact_rank,
                game_classification = excluded.game_classification;
            """,
            (
                rec["match_id"],
                puuid,
                rec["riot_id_name"],
                pid,
                rec["team_id"],
                rec["is_tracked_account"],
                rec["champion_id"],
                rec["team_position"],
                rec["opponent_puuid"],
                rec["opponent_champion_id"],
                rec["win"],
                rec["kills"],
                rec["deaths"],
                rec["assists"],
                rec["cs_total"],
                rec["gold_earned"],
                rec["total_damage_to_champions"],
                rec["damage_to_objectives"],
                rec["damage_to_turrets"],
                rec["vision_score"],
                rec["control_wards_bought"],
                rec["kill_participation"],
                rec["keystone_rune_id"],
                rec["primary_tree_id"],
                rec["secondary_tree_id"],
                rec["summoner1_id"],
                rec["summoner2_id"],
                starting_item_by_pid.get(pid),
                rec["item0"],
                rec["item1"],
                rec["item2"],
                rec["item3"],
                rec["item4"],
                rec["item5"],
                rec["item6"],
                rec["role_bound_item"],
                imp.get("impact_score"),
                imp.get("impact_rank"),
                imp.get("game_classification"),
            ),
        )

        tl = timeline_by_puuid.get(puuid)
        if tl:
            conn.execute(
                """
                INSERT INTO fact_lane_timeline (
                    match_id, puuid,
                    gold_at_14, xp_at_14, cs_at_14,
                    gold_diff_at_14, xp_diff_at_14, cs_diff_at_14,
                    early_solo_kills, early_solo_deaths,
                    roam_kills, roam_assists, first_tower_sec
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(match_id, puuid) DO UPDATE SET
                    gold_at_14 = excluded.gold_at_14,
                    xp_at_14 = excluded.xp_at_14,
                    cs_at_14 = excluded.cs_at_14,
                    gold_diff_at_14 = excluded.gold_diff_at_14,
                    xp_diff_at_14 = excluded.xp_diff_at_14,
                    cs_diff_at_14 = excluded.cs_diff_at_14,
                    early_solo_kills = excluded.early_solo_kills,
                    early_solo_deaths = excluded.early_solo_deaths,
                    roam_kills = excluded.roam_kills,
                    roam_assists = excluded.roam_assists,
                    first_tower_sec = excluded.first_tower_sec;
                """,
                (
                    match_id,
                    puuid,
                    tl["gold_at_14"],
                    tl["xp_at_14"],
                    tl["cs_at_14"],
                    tl["gold_diff_at_14"],
                    tl["xp_diff_at_14"],
                    tl["cs_diff_at_14"],
                    tl["early_solo_kills"],
                    tl["early_solo_deaths"],
                    tl["roam_kills"],
                    tl["roam_assists"],
                    tl["first_tower_sec"],
                ),
            )

    conn.commit()
    return True


def transform_pending_matches(
    conn: sqlite3.Connection,
    reprocess_all: bool = False,
) -> dict[str, int]:
    """Transform Bronze matches into Silver tables (idempotent)."""
    tracked_puuids = {
        row[0] for row in conn.execute("SELECT puuid FROM accounts WHERE is_active = 1;").fetchall()
    }

    if reprocess_all:
        rows = conn.execute("SELECT match_id FROM raw_matches;").fetchall()
    else:
        rows = conn.execute(
            """
            SELECT r.match_id
            FROM raw_matches r
            LEFT JOIN fact_matches f ON f.match_id = r.match_id
            WHERE f.match_id IS NULL;
            """
        ).fetchall()

    transformed = 0
    for row in rows:
        if transform_match(conn, row[0], tracked_puuids):
            transformed += 1

    return {"transformed": transformed}
