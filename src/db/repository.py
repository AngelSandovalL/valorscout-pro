"""SQL data-access repository for Gold & Silver layers."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import sqlite3
from typing import Any, Iterable

import pandas as pd

from src.db.assets import RUNE_TREE_ICONS, _get_ddragon_version


SUMMONER_ID_TO_FILE: dict[int, tuple[str, str]] = {
    1: ("Cleanse", "SummonerBoost.png"),
    3: ("Exhaust", "SummonerExhaust.png"),
    4: ("Flash", "SummonerFlash.png"),
    6: ("Ghost", "SummonerHaste.png"),
    7: ("Heal", "SummonerHeal.png"),
    11: ("Smite", "SummonerSmite.png"),
    12: ("Teleport", "SummonerTeleport.png"),
    14: ("Ignite", "SummonerDot.png"),
    21: ("Barrier", "SummonerBarrier.png"),
    32: ("Mark", "SummonerSnowball.png"),
}

RUNE_TREE_ID_TO_META: dict[int, tuple[str, str]] = {
    8000: ("Precision", RUNE_TREE_ICONS["precision"]),
    8100: ("Domination", RUNE_TREE_ICONS["domination"]),
    8200: ("Sorcery", RUNE_TREE_ICONS["sorcery"]),
    8300: ("Inspiration", RUNE_TREE_ICONS["inspiration"]),
    8400: ("Resolve", RUNE_TREE_ICONS["resolve"]),
}


def _rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def _in_clause(values: Iterable[Any]) -> tuple[str, list[Any]]:
    vals = list(values)
    placeholders = ", ".join(["?"] * len(vals))
    return f"({placeholders})", vals


# =============================================================================
# ACCOUNTS & DIMENSIONS
# =============================================================================

def list_accounts(conn: sqlite3.Connection, active_only: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM accounts"
    if active_only:
        sql += " WHERE is_active = 1"
    sql += " ORDER BY is_active DESC, created_at ASC;"
    return _rows_to_dicts(conn.execute(sql).fetchall())


def upsert_account(
    conn: sqlite3.Connection,
    puuid: str,
    game_name: str,
    tag_line: str,
    platform_region: str,
    routing_region: str,
    account_label: str | None = None,
    is_active: int = 1,
) -> None:
    conn.execute(
        """
        INSERT INTO accounts (
            puuid, game_name, tag_line, platform_region, routing_region, account_label, is_active
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(puuid) DO UPDATE SET
            game_name = excluded.game_name,
            tag_line = excluded.tag_line,
            platform_region = excluded.platform_region,
            routing_region = excluded.routing_region,
            account_label = COALESCE(excluded.account_label, accounts.account_label),
            is_active = excluded.is_active;
        """,
        (
            puuid,
            game_name.strip(),
            tag_line.strip(),
            platform_region.upper(),
            routing_region.lower(),
            account_label.strip() if account_label else None,
            int(is_active),
        ),
    )
    # Mark any previously ingested matches for this PUUID as tracked
    conn.execute(
        "UPDATE fact_match_participants SET is_tracked_account = 1 WHERE puuid = ?;",
        (puuid,),
    )
    conn.commit()


def set_account_active(conn: sqlite3.Connection, puuid: str, is_active: bool) -> None:
    flag = 1 if is_active else 0
    conn.execute(
        "UPDATE accounts SET is_active = ? WHERE puuid = ?;",
        (flag, puuid),
    )
    conn.execute(
        "UPDATE fact_match_participants SET is_tracked_account = ? WHERE puuid = ?;",
        (flag, puuid),
    )
    conn.commit()


def delete_account(conn: sqlite3.Connection, puuid: str) -> dict[str, int]:
    """Delete an account, its reviews/rank snapshots, and any matches exclusive to it."""
    conn.execute(
        "UPDATE fact_match_participants SET is_tracked_account = 0 WHERE puuid = ?;",
        (puuid,),
    )
    conn.execute("DELETE FROM gold_match_reviews WHERE puuid = ?;", (puuid,))
    conn.execute("DELETE FROM dismissed_match_reviews WHERE puuid = ?;", (puuid,))
    acc_deleted = conn.execute("DELETE FROM accounts WHERE puuid = ?;", (puuid,)).rowcount

    # Prune raw_matches (cascades to Silver facts/timelines) that no remaining account played in
    orphan_deleted = conn.execute(
        """
        DELETE FROM raw_matches
        WHERE match_id NOT IN (
            SELECT DISTINCT p.match_id
            FROM fact_match_participants p
            JOIN accounts a ON a.puuid = p.puuid
        );
        """
    ).rowcount
    conn.commit()
    return {"accounts_deleted": acc_deleted, "orphan_matches_deleted": orphan_deleted}


def list_champions(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _rows_to_dicts(
        conn.execute(
            """
            SELECT champion_id, champion_key, name, title, icon_url
            FROM dim_champions
            ORDER BY name ASC;
            """
        ).fetchall()
    )


def get_champion_by_id(conn: sqlite3.Connection, champion_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT champion_id, champion_key, name, title, icon_url FROM dim_champions WHERE champion_id = ?;",
        (champion_id,),
    ).fetchone()
    return dict(row) if row else None


def list_keystones(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _rows_to_dicts(
        conn.execute(
            """
            SELECT rune_id, tree_id, tree_name, name, icon_url
            FROM dim_runes
            WHERE is_keystone = 1
            ORDER BY tree_name ASC, name ASC;
            """
        ).fetchall()
    )


def get_item_map(conn: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    rows = conn.execute(
        "SELECT item_id, name, gold_total, icon_url FROM dim_items;"
    ).fetchall()
    return {int(r["item_id"]): dict(r) for r in rows}


def get_db_stats(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        "champions": conn.execute("SELECT COUNT(*) FROM dim_champions;").fetchone()[0],
        "accounts": conn.execute("SELECT COUNT(*) FROM accounts WHERE is_active = 1;").fetchone()[0],
        "raw_matches": conn.execute("SELECT COUNT(*) FROM raw_matches;").fetchone()[0],
        "tracked_matches": conn.execute("SELECT COUNT(*) FROM vw_tracked_matches;").fetchone()[0],
        "pending_reviews": conn.execute("SELECT COUNT(*) FROM vw_pending_reviews;").fetchone()[0],
        "guides": conn.execute("SELECT COUNT(*) FROM gold_matchup_guides;").fetchone()[0],
    }


# =============================================================================
# TAB 1: LIVE MATCHUP GUIDE
# =============================================================================

def get_matchup_detail(
    conn: sqlite3.Connection,
    my_champion_id: int,
    my_role: str,
    enemy_champion_id: int,
    queue_ids: tuple[int, ...] | None = None,
) -> dict[str, Any]:
    """Fetch combined manual Gold guide + automated Silver stats for one matchup."""
    guide_row = conn.execute(
        """
        SELECT
            g.*,
            kr.name AS recommended_keystone_name,
            kr.icon_url AS recommended_keystone_icon
        FROM gold_matchup_guides g
        LEFT JOIN dim_runes kr ON kr.rune_id = g.recommended_keystone_id
        WHERE g.my_champion_id = ?
          AND g.my_role = ?
          AND g.enemy_champion_id = ?;
        """,
        (my_champion_id, my_role, enemy_champion_id),
    ).fetchone()

    where_clauses = [
        "champion_id = ?",
        "team_position = ?",
        "opponent_champion_id = ?",
    ]
    params: list[Any] = [my_champion_id, my_role, enemy_champion_id]
    if queue_ids:
        clause, vals = _in_clause(queue_ids)
        where_clauses.append(f"queue_id IN {clause}")
        params.extend(vals)

    stats_row = conn.execute(
        f"""
        SELECT
            COUNT(*) AS games_played,
            COALESCE(SUM(win), 0) AS wins,
            ROUND(100.0 * AVG(win), 1) AS win_rate_pct,
            ROUND(AVG(kills), 1) AS avg_kills,
            ROUND(AVG(deaths), 1) AS avg_deaths,
            ROUND(AVG(assists), 1) AS avg_assists,
            ROUND(AVG(kda_ratio), 2) AS avg_kda,
            ROUND(AVG(gold_diff_at_14), 0) AS avg_gold_diff_14,
            ROUND(AVG(xp_diff_at_14), 0) AS avg_xp_diff_14,
            ROUND(AVG(cs_diff_at_14), 1) AS avg_cs_diff_14,
            ROUND(AVG(early_solo_kills), 2) AS avg_early_solo_kills,
            ROUND(AVG(early_solo_deaths), 2) AS avg_early_solo_deaths,
            ROUND(AVG(roam_kills + roam_assists), 2) AS avg_roam_takedowns,
            ROUND(100.0 * AVG(kill_participation), 1) AS avg_kp_pct,
            ROUND(AVG(first_tower_sec) / 60.0, 1) AS avg_first_tower_min,
            ROUND(AVG(dmg_per_min), 0) AS avg_dmg_per_min,
            ROUND(AVG(damage_to_objectives), 0) AS avg_obj_dmg,
            ROUND(AVG(impact_score), 1) AS avg_impact_score,
            ROUND(AVG(impact_rank), 1) AS avg_impact_rank
        FROM vw_tracked_matches
        WHERE {' AND '.join(where_clauses)};
        """,
        params,
    ).fetchone()

    return {
        "guide": dict(guide_row) if guide_row else None,
        "stats": dict(stats_row) if stats_row else {},
    }


def get_matchup_best_setups(
    conn: sqlite3.Connection,
    my_champion_id: int,
    my_role: str,
    enemy_champion_id: int,
    queue_ids: tuple[int, ...] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Calculate highest win-rate keystones, starting items, and winning core items."""
    where_clauses = [
        "champion_id = ?",
        "team_position = ?",
        "opponent_champion_id = ?",
    ]
    params: list[Any] = [my_champion_id, my_role, enemy_champion_id]
    if queue_ids:
        clause, vals = _in_clause(queue_ids)
        where_clauses.append(f"queue_id IN {clause}")
        params.extend(vals)
    where_sql = " AND ".join(where_clauses)

    keystones = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT
                m.keystone_rune_id,
                COALESCE(m.keystone_name, 'Unknown') AS keystone_name,
                dr.icon_url,
                COUNT(*) AS games,
                SUM(m.win) AS wins,
                ROUND(100.0 * AVG(m.win), 1) AS win_rate_pct
            FROM vw_tracked_matches m
            LEFT JOIN dim_runes dr ON dr.rune_id = m.keystone_rune_id
            WHERE {where_sql} AND m.keystone_rune_id IS NOT NULL
            GROUP BY m.keystone_rune_id, m.keystone_name, dr.icon_url
            ORDER BY win_rate_pct DESC, games DESC
            LIMIT 3;
            """,
            params,
        ).fetchall()
    )

    starters = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT
                m.starting_item_id,
                COALESCE(m.starting_item_name, 'Item #' || m.starting_item_id) AS starting_item_name,
                di.icon_url,
                COUNT(*) AS games,
                SUM(m.win) AS wins,
                ROUND(100.0 * AVG(m.win), 1) AS win_rate_pct
            FROM vw_tracked_matches m
            LEFT JOIN dim_items di ON di.item_id = m.starting_item_id
            WHERE {where_sql} AND m.starting_item_id IS NOT NULL
            GROUP BY m.starting_item_id, m.starting_item_name, di.icon_url
            ORDER BY win_rate_pct DESC, games DESC
            LIMIT 3;
            """,
            params,
        ).fetchall()
    )

    # Most frequent completed items (>= 2000g) in winning games
    winning_items = _rows_to_dicts(
        conn.execute(
            f"""
            WITH item_slots AS (
                SELECT item0 AS item_id, win FROM vw_tracked_matches WHERE {where_sql}
                UNION ALL SELECT item1, win FROM vw_tracked_matches WHERE {where_sql}
                UNION ALL SELECT item2, win FROM vw_tracked_matches WHERE {where_sql}
                UNION ALL SELECT item3, win FROM vw_tracked_matches WHERE {where_sql}
                UNION ALL SELECT item4, win FROM vw_tracked_matches WHERE {where_sql}
                UNION ALL SELECT item5, win FROM vw_tracked_matches WHERE {where_sql}
            )
            SELECT
                s.item_id,
                di.name AS item_name,
                di.icon_url,
                COUNT(*) AS picks,
                SUM(s.win) AS wins,
                ROUND(100.0 * AVG(s.win), 1) AS win_rate_pct
            FROM item_slots s
            JOIN dim_items di ON di.item_id = s.item_id
            WHERE s.item_id IS NOT NULL
              AND COALESCE(di.gold_total, 0) >= 2000
            GROUP BY s.item_id, di.name, di.icon_url
            ORDER BY wins DESC, picks DESC
            LIMIT 6;
            """,
            params * 6,
        ).fetchall()
    )

    return {
        "keystones": keystones,
        "starters": starters,
        "winning_items": winning_items,
    }


def get_matchup_history(
    conn: sqlite3.Connection,
    my_champion_id: int,
    my_role: str,
    enemy_champion_id: int,
    queue_ids: tuple[int, ...] | None = None,
) -> list[dict[str, Any]]:
    where_clauses = [
        "champion_id = ?",
        "team_position = ?",
        "opponent_champion_id = ?",
    ]
    params: list[Any] = [my_champion_id, my_role, enemy_champion_id]
    if queue_ids:
        clause, vals = _in_clause(queue_ids)
        where_clauses.append(f"queue_id IN {clause}")
        params.extend(vals)

    return _rows_to_dicts(
        conn.execute(
            f"""
            SELECT *
            FROM vw_tracked_matches
            WHERE {' AND '.join(where_clauses)}
            ORDER BY game_creation_ts DESC;
            """,
            params,
        ).fetchall()
    )


def upsert_matchup_guide(conn: sqlite3.Connection, guide: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO gold_matchup_guides (
            my_champion_id,
            my_role,
            enemy_champion_id,
            difficulty_tier,
            enemy_key_cooldowns,
            recommended_keystone_id,
            recommended_secondary_tree,
            recommended_summoners,
            recommended_starting_item,
            early_game_plan,
            mid_game_plan,
            late_game_plan,
            core_build_notes,
            situational_items_notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(my_champion_id, my_role, enemy_champion_id) DO UPDATE SET
            difficulty_tier = excluded.difficulty_tier,
            enemy_key_cooldowns = excluded.enemy_key_cooldowns,
            recommended_keystone_id = excluded.recommended_keystone_id,
            recommended_secondary_tree = excluded.recommended_secondary_tree,
            recommended_summoners = excluded.recommended_summoners,
            recommended_starting_item = excluded.recommended_starting_item,
            early_game_plan = excluded.early_game_plan,
            mid_game_plan = excluded.mid_game_plan,
            late_game_plan = excluded.late_game_plan,
            core_build_notes = excluded.core_build_notes,
            situational_items_notes = excluded.situational_items_notes;
        """,
        (
            int(guide["my_champion_id"]),
            guide["my_role"],
            int(guide["enemy_champion_id"]),
            guide.get("difficulty_tier", "Medium"),
            guide.get("enemy_key_cooldowns"),
            guide.get("recommended_keystone_id"),
            guide.get("recommended_secondary_tree"),
            guide.get("recommended_summoners"),
            guide.get("recommended_starting_item"),
            guide.get("early_game_plan"),
            guide.get("mid_game_plan"),
            guide.get("late_game_plan"),
            guide.get("core_build_notes"),
            guide.get("situational_items_notes"),
        ),
    )
    conn.commit()


def append_note_to_guide(
    conn: sqlite3.Connection,
    my_champion_id: int,
    my_role: str,
    enemy_champion_id: int,
    note_text: str,
) -> None:
    """Append a dated post-match takeaway to the matchup guide (creating a stub if needed)."""
    clean_note = (note_text or "").strip()
    if not clean_note or my_role not in ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"):
        return

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    bullet = f"- [{today}] {clean_note}"

    existing = conn.execute(
        """
        SELECT guide_id, early_game_plan
        FROM gold_matchup_guides
        WHERE my_champion_id = ? AND my_role = ? AND enemy_champion_id = ?;
        """,
        (my_champion_id, my_role, enemy_champion_id),
    ).fetchone()

    if existing:
        current_text = (existing["early_game_plan"] or "").strip()
        if "Match Takeaways:" in current_text:
            updated = f"{current_text}\n{bullet}"
        elif current_text:
            updated = f"{current_text}\n\nMatch Takeaways:\n{bullet}"
        else:
            updated = f"Match Takeaways:\n{bullet}"
        conn.execute(
            "UPDATE gold_matchup_guides SET early_game_plan = ? WHERE guide_id = ?;",
            (updated, existing["guide_id"]),
        )
    else:
        conn.execute(
            """
            INSERT INTO gold_matchup_guides (
                my_champion_id, my_role, enemy_champion_id, difficulty_tier, early_game_plan
            )
            VALUES (?, ?, ?, 'Medium', ?);
            """,
            (my_champion_id, my_role, enemy_champion_id, f"Match Takeaways:\n{bullet}"),
        )
    conn.commit()


# =============================================================================
# TAB 2: POST-MATCH REVIEW QUEUE
# =============================================================================

def get_matches_for_review(
    conn: sqlite3.Connection,
    pending_only: bool = True,
    champion_id: int | None = None,
    role: str | None = None,
    queue_ids: tuple[int, ...] | None = None,
    puuids: list[str] | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    where_clauses = (
        ["review_id IS NULL", "is_review_dismissed = 0"]
        if pending_only
        else ["review_id IS NOT NULL"]
    )
    params: list[Any] = []

    if champion_id is not None:
        where_clauses.append("champion_id = ?")
        params.append(champion_id)
    if role and role != "ALL":
        where_clauses.append("team_position = ?")
        params.append(role)
    if queue_ids:
        clause, vals = _in_clause(queue_ids)
        where_clauses.append(f"queue_id IN {clause}")
        params.extend(vals)
    if puuids:
        clause, vals = _in_clause(puuids)
        where_clauses.append(f"puuid IN {clause}")
        params.extend(vals)

    params.append(limit)
    return _rows_to_dicts(
        conn.execute(
            f"""
            SELECT *
            FROM vw_tracked_matches
            WHERE {' AND '.join(where_clauses)}
            ORDER BY game_creation_ts DESC
            LIMIT ?;
            """,
            params,
        ).fetchall()
    )


def get_match_scoreboard(conn: sqlite3.Connection, match_id: str) -> list[dict[str, Any]]:
    """Return all 10 participants with Impact Score, rank, and lane metrics."""
    return _rows_to_dicts(
        conn.execute(
            """
            SELECT
                p.match_id,
                p.puuid,
                COALESCE(a.account_label, p.riot_id_name, 'Player ' || p.participant_id) AS player_name,
                p.is_tracked_account,
                p.team_id,
                p.team_position,
                c.name AS champion_name,
                c.icon_url AS champion_icon_url,
                p.win,
                p.kills,
                p.deaths,
                p.assists,
                p.cs_total,
                p.gold_earned,
                p.total_damage_to_champions,
                p.damage_to_objectives,
                p.vision_score,
                ROUND(100.0 * COALESCE(p.kill_participation, 0), 0) AS kp_pct,
                t.gold_diff_at_14,
                t.cs_diff_at_14,
                t.roam_kills,
                t.roam_assists,
                p.impact_score,
                p.impact_rank,
                p.game_classification
            FROM fact_match_participants p
            JOIN dim_champions c ON c.champion_id = p.champion_id
            LEFT JOIN accounts a ON a.puuid = p.puuid
            LEFT JOIN fact_lane_timeline t ON t.match_id = p.match_id AND t.puuid = p.puuid
            WHERE p.match_id = ?
            ORDER BY p.team_id ASC,
                CASE p.team_position
                    WHEN 'TOP' THEN 1
                    WHEN 'JUNGLE' THEN 2
                    WHEN 'MIDDLE' THEN 3
                    WHEN 'BOTTOM' THEN 4
                    WHEN 'UTILITY' THEN 5
                    ELSE 6
                END ASC;
            """,
            (match_id,),
        ).fetchall()
    )


# =============================================================================
# MATCH HISTORY & FORENSIC MATCH DETAIL
# =============================================================================

def _resolve_summoner_id_list(
    spell_ids: list[int | None], ddragon_version: str
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for sid in spell_ids:
        if not sid:
            continue
        meta = SUMMONER_ID_TO_FILE.get(int(sid))
        if meta:
            name, fname = meta
            out.append(
                {
                    "id": int(sid),
                    "name": name,
                    "icon_url": f"https://ddragon.leagueoflegends.com/cdn/{ddragon_version}/img/spell/{fname}",
                }
            )
    return out


def _resolve_slot_items(
    row: dict[str, Any], item_map: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for slot in ("item0", "item1", "item2", "item3", "item4", "item5", "role_bound_item", "item6"):
        iid = row.get(slot)
        if iid is not None and not (isinstance(iid, float) and math.isnan(iid)):
            item_id_int = int(iid)
            if item_id_int <= 0:
                continue
            meta = item_map.get(item_id_int, {})
            items.append(
                {
                    "item_id": item_id_int,
                    "name": meta.get("name", f"Item #{item_id_int}"),
                    "icon_url": meta.get("icon_url"),
                    "is_trinket": slot == "item6",
                    "is_role_bound": slot == "role_bound_item",
                }
            )
    return items


def _fmt_mmss(ms: int) -> str:
    sec = max(0, int(ms) // 1000)
    return f"{sec // 60}:{sec % 60:02d}"


def get_match_history(
    conn: sqlite3.Connection,
    champion_id: int | None = None,
    role: str | None = None,
    queue_ids: tuple[int, ...] | None = None,
    puuids: list[str] | None = None,
    result: str | None = None,
    search: str | None = None,
    limit: int = 30,
    offset: int = 0,
) -> dict[str, Any]:
    """Return paginated tracked matches plus aggregate summary over the filtered set."""
    where_clauses = ["1 = 1"]
    params: list[Any] = []

    if champion_id is not None:
        where_clauses.append("champion_id = ?")
        params.append(champion_id)
    if role and role != "ALL":
        where_clauses.append("team_position = ?")
        params.append(role)
    if queue_ids:
        clause, vals = _in_clause(queue_ids)
        where_clauses.append(f"queue_id IN {clause}")
        params.extend(vals)
    if puuids:
        clause, vals = _in_clause(puuids)
        where_clauses.append(f"puuid IN {clause}")
        params.extend(vals)
    if result and result.upper() == "WIN":
        where_clauses.append("win = 1")
    elif result and result.upper() == "LOSS":
        where_clauses.append("win = 0")
    if search and search.strip():
        like = f"%{search.strip()}%"
        where_clauses.append(
            "(LOWER(champion_name) LIKE LOWER(?) "
            "OR LOWER(COALESCE(opponent_champion_name, '')) LIKE LOWER(?) "
            "OR LOWER(COALESCE(account_display, '')) LIKE LOWER(?) "
            "OR LOWER(match_id) LIKE LOWER(?))"
        )
        params.extend([like, like, like, like])

    where_sql = " AND ".join(where_clauses)

    summary_row = conn.execute(
        f"""
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(win), 0) AS wins,
            ROUND(100.0 * AVG(win), 1) AS win_rate_pct,
            ROUND(AVG(kda_ratio), 2) AS avg_kda,
            ROUND(AVG(impact_score), 1) AS avg_impact_score,
            ROUND(AVG(gold_diff_at_14), 0) AS avg_gold_diff_14
        FROM vw_tracked_matches
        WHERE {where_sql};
        """,
        params,
    ).fetchone()

    total = int(summary_row["total"]) if summary_row else 0
    wins = int(summary_row["wins"]) if summary_row else 0

    rows = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT *
            FROM vw_tracked_matches
            WHERE {where_sql}
            ORDER BY game_creation_ts DESC
            LIMIT ? OFFSET ?;
            """,
            [*params, limit, offset],
        ).fetchall()
    )

    return {
        "matches": rows,
        "total": total,
        "has_more": (offset + len(rows)) < total,
        "summary": {
            "games": total,
            "wins": wins,
            "losses": total - wins,
            "win_rate_pct": summary_row["win_rate_pct"] if total > 0 else None,
            "avg_kda": summary_row["avg_kda"] if total > 0 else None,
            "avg_impact_score": summary_row["avg_impact_score"] if total > 0 else None,
            "avg_gold_diff_14": summary_row["avg_gold_diff_14"] if total > 0 else None,
        },
    }


def get_match_detail(
    conn: sqlite3.Connection,
    match_id: str,
    puuid: str | None = None,
) -> dict[str, Any] | None:
    """Return full forensic match detail: scoreboard, team objectives, runes, gold curve, build & timeline."""
    if puuid:
        match_row = conn.execute(
            "SELECT * FROM vw_tracked_matches WHERE match_id = ? AND puuid = ? LIMIT 1;",
            (match_id, puuid),
        ).fetchone()
    else:
        match_row = conn.execute(
            "SELECT * FROM vw_tracked_matches WHERE match_id = ? LIMIT 1;",
            (match_id,),
        ).fetchone()

    if not match_row:
        return None

    match_dict = dict(match_row)
    tracked_puuid = match_dict["puuid"]
    item_map = get_item_map(conn)
    dd_ver = _get_ddragon_version(conn)
    rune_map = {
        int(r["rune_id"]): dict(r)
        for r in conn.execute("SELECT rune_id, tree_id, tree_name, name, icon_url, is_keystone FROM dim_runes;").fetchall()
    }

    # Fetch rich 10-player Silver rows
    sb_rows = _rows_to_dicts(
        conn.execute(
            """
            SELECT
                p.match_id,
                p.puuid,
                p.participant_id,
                COALESCE(a.account_label, p.riot_id_name, 'Player ' || p.participant_id) AS player_name,
                p.is_tracked_account,
                p.team_id,
                p.team_position,
                p.champion_id,
                c.name AS champion_name,
                c.icon_url AS champion_icon_url,
                p.win,
                p.kills,
                p.deaths,
                p.assists,
                p.cs_total,
                p.gold_earned,
                p.total_damage_to_champions,
                p.damage_to_objectives,
                p.damage_to_turrets,
                p.vision_score,
                p.control_wards_bought,
                ROUND(100.0 * COALESCE(p.kill_participation, 0), 0) AS kp_pct,
                p.keystone_rune_id,
                kr.name AS keystone_name,
                kr.icon_url AS keystone_icon_url,
                p.primary_tree_id,
                p.secondary_tree_id,
                p.summoner1_id,
                p.summoner2_id,
                p.item0,
                p.item1,
                p.item2,
                p.item3,
                p.item4,
                p.item5,
                p.item6,
                p.role_bound_item,
                t.gold_diff_at_14,
                t.xp_diff_at_14,
                t.cs_diff_at_14,
                t.roam_kills,
                t.roam_assists,
                p.impact_score,
                p.impact_rank,
                p.game_classification
            FROM fact_match_participants p
            JOIN dim_champions c ON c.champion_id = p.champion_id
            LEFT JOIN accounts a ON a.puuid = p.puuid
            LEFT JOIN dim_runes kr ON kr.rune_id = p.keystone_rune_id
            LEFT JOIN fact_lane_timeline t ON t.match_id = p.match_id AND t.puuid = p.puuid
            WHERE p.match_id = ?
            ORDER BY p.team_id ASC,
                CASE p.team_position
                    WHEN 'TOP' THEN 1
                    WHEN 'JUNGLE' THEN 2
                    WHEN 'MIDDLE' THEN 3
                    WHEN 'BOTTOM' THEN 4
                    WHEN 'UTILITY' THEN 5
                    ELSE 6
                END ASC;
            """,
            (match_id,),
        ).fetchall()
    )

    my_part = next((p for p in sb_rows if p["puuid"] == tracked_puuid), sb_rows[0] if sb_rows else None)
    my_team_id = int(my_part["team_id"]) if my_part else 100
    my_pid = int(my_part["participant_id"]) if my_part else None
    opp_part = next(
        (
            p
            for p in sb_rows
            if int(p["team_id"]) != my_team_id
            and my_part is not None
            and p["team_position"] == my_part["team_position"]
            and p["team_position"] != "UNKNOWN"
        ),
        None,
    )
    opp_pid = int(opp_part["participant_id"]) if opp_part else None

    # Parse raw Match-V5 JSON (if present) for team objectives, runes, and deep combat/support stats
    raw_match_row = conn.execute(
        "SELECT payload_json FROM raw_matches WHERE match_id = ?;", (match_id,)
    ).fetchone()
    raw_info: dict[str, Any] = {}
    raw_parts_by_puuid: dict[str, dict[str, Any]] = {}
    if raw_match_row and raw_match_row["payload_json"]:
        try:
            raw_info = json.loads(raw_match_row["payload_json"]).get("info", {}) or {}
            for rp in raw_info.get("participants", []) or []:
                if rp.get("puuid"):
                    raw_parts_by_puuid[str(rp["puuid"])] = rp
        except (ValueError, TypeError):
            raw_info = {}

    # Enrich 10 participants
    participants: list[dict[str, Any]] = []
    team_totals: dict[int, dict[str, Any]] = {
        100: {"team_id": 100, "win": 0, "is_my_team": my_team_id == 100, "kills": 0, "deaths": 0, "assists": 0, "gold": 0, "damage": 0, "objectives": {}},
        200: {"team_id": 200, "win": 0, "is_my_team": my_team_id == 200, "kills": 0, "deaths": 0, "assists": 0, "gold": 0, "damage": 0, "objectives": {}},
    }

    for p in sb_rows:
        tid = int(p["team_id"])
        rp = raw_parts_by_puuid.get(p["puuid"], {})
        ch = rp.get("challenges") or {}
        sec_tree_meta = RUNE_TREE_ID_TO_META.get(int(p["secondary_tree_id"])) if p.get("secondary_tree_id") else None

        heal_shield = int(rp.get("totalHealsOnTeammates") or 0) + int(rp.get("totalDamageShieldedOnTeammates") or 0)
        if ch.get("effectiveHealAndShielding"):
            heal_shield = int(round(float(ch["effectiveHealAndShielding"])))

        enriched_p = {
            "match_id": p["match_id"],
            "puuid": p["puuid"],
            "participant_id": int(p["participant_id"]),
            "player_name": p["player_name"],
            "is_tracked_account": int(p["is_tracked_account"]),
            "is_current_player": p["puuid"] == tracked_puuid,
            "team_id": tid,
            "team_position": p["team_position"],
            "champion_id": int(p["champion_id"]),
            "champion_name": p["champion_name"],
            "champion_icon_url": p["champion_icon_url"],
            "win": int(p["win"]),
            "kills": int(p["kills"]),
            "deaths": int(p["deaths"]),
            "assists": int(p["assists"]),
            "cs_total": int(p["cs_total"]),
            "gold_earned": int(p["gold_earned"]),
            "total_damage_to_champions": int(p["total_damage_to_champions"]),
            "damage_to_objectives": int(p["damage_to_objectives"]),
            "damage_to_turrets": int(p["damage_to_turrets"] or 0),
            "vision_score": int(p["vision_score"]),
            "control_wards_bought": int(p["control_wards_bought"] or 0),
            "wards_placed": int(rp.get("wardsPlaced") or 0),
            "wards_killed": int(rp.get("wardsKilled") or 0),
            "time_ccing_others": int(rp.get("timeCCingOthers") or 0),
            "heal_shield_allies": heal_shield,
            "kp_pct": p["kp_pct"],
            "gold_diff_at_14": p["gold_diff_at_14"],
            "cs_diff_at_14": p["cs_diff_at_14"],
            "roam_kills": p["roam_kills"],
            "roam_assists": p["roam_assists"],
            "impact_score": p["impact_score"],
            "impact_rank": p["impact_rank"],
            "game_classification": p["game_classification"],
            "keystone_name": p["keystone_name"],
            "keystone_icon_url": p["keystone_icon_url"],
            "secondary_tree_name": sec_tree_meta[0] if sec_tree_meta else None,
            "secondary_tree_icon_url": sec_tree_meta[1] if sec_tree_meta else None,
            "summoners": _resolve_summoner_id_list([p.get("summoner1_id"), p.get("summoner2_id")], dd_ver),
            "items": _resolve_slot_items(p, item_map),
        }
        participants.append(enriched_p)

        if tid in team_totals:
            team_totals[tid]["win"] = int(p["win"])
            team_totals[tid]["kills"] += int(p["kills"])
            team_totals[tid]["deaths"] += int(p["deaths"])
            team_totals[tid]["assists"] += int(p["assists"])
            team_totals[tid]["gold"] += int(p["gold_earned"])
            team_totals[tid]["damage"] += int(p["total_damage_to_champions"])

    # Fill team objectives from raw_matches if available
    for rt in raw_info.get("teams", []) or []:
        tid = int(rt.get("teamId", 0))
        if tid in team_totals:
            objs = rt.get("objectives") or {}
            team_totals[tid]["objectives"] = {
                "baron": int((objs.get("baron") or {}).get("kills") or 0),
                "dragon": int((objs.get("dragon") or {}).get("kills") or 0),
                "herald": int((objs.get("riftHerald") or {}).get("kills") or 0),
                "grubs": int((objs.get("horde") or {}).get("kills") or 0),
                "tower": int((objs.get("tower") or {}).get("kills") or 0),
                "inhibitor": int((objs.get("inhibitor") or {}).get("kills") or 0),
            }

    # Build tracked player's full runes & highlights
    my_rp = raw_parts_by_puuid.get(tracked_puuid, {})
    my_ch = my_rp.get("challenges") or {}
    runes_detail: dict[str, Any] = {"primary_tree": None, "secondary_tree": None, "primary": [], "secondary": []}
    styles = (my_rp.get("perks") or {}).get("styles") or []
    for idx, st in enumerate(styles[:2]):
        style_id = int(st.get("style") or 0)
        tree_meta = RUNE_TREE_ID_TO_META.get(style_id)
        tree_obj = {"id": style_id, "name": tree_meta[0], "icon_url": tree_meta[1]} if tree_meta else None
        perks_list = []
        for sel in st.get("selections") or []:
            pid_rune = int(sel.get("perk") or 0)
            rm = rune_map.get(pid_rune)
            perks_list.append(
                {
                    "rune_id": pid_rune,
                    "name": rm["name"] if rm else f"Rune #{pid_rune}",
                    "icon_url": rm["icon_url"] if rm else None,
                    "is_keystone": bool(rm["is_keystone"]) if rm else False,
                }
            )
        if idx == 0:
            runes_detail["primary_tree"] = tree_obj
            runes_detail["primary"] = perks_list
        else:
            runes_detail["secondary_tree"] = tree_obj
            runes_detail["secondary"] = perks_list

    # Fallback rune detail from Silver if raw_matches didn't have perks
    if not runes_detail["primary"] and my_part and my_part.get("keystone_rune_id"):
        rm = rune_map.get(int(my_part["keystone_rune_id"]))
        if rm:
            runes_detail["primary"] = [
                {"rune_id": int(rm["rune_id"]), "name": rm["name"], "icon_url": rm["icon_url"], "is_keystone": True}
            ]
        pt = RUNE_TREE_ID_TO_META.get(int(my_part["primary_tree_id"])) if my_part.get("primary_tree_id") else None
        st_m = RUNE_TREE_ID_TO_META.get(int(my_part["secondary_tree_id"])) if my_part.get("secondary_tree_id") else None
        if pt:
            runes_detail["primary_tree"] = {"id": int(my_part["primary_tree_id"]), "name": pt[0], "icon_url": pt[1]}
        if st_m:
            runes_detail["secondary_tree"] = {"id": int(my_part["secondary_tree_id"]), "name": st_m[0], "icon_url": st_m[1]}

    duration_min = max(1.0, float(match_dict.get("game_duration_sec") or 60) / 60.0)
    player_highlights = {
        "effective_heal_shield": round(float(my_ch.get("effectiveHealAndShielding") or 0.0), 0)
        or int(my_rp.get("totalHealsOnTeammates") or 0) + int(my_rp.get("totalDamageShieldedOnTeammates") or 0),
        "save_ally_from_death": int(my_ch.get("saveAllyFromDeath") or 0),
        "immobilize_and_kill": int(my_ch.get("immobilizeAndKillWithAlly") or 0),
        "vision_per_min": round(float(my_ch.get("visionScorePerMinute") or (match_dict["vision_score"] / duration_min)), 2),
        "wards_placed": int(my_rp.get("wardsPlaced") or 0),
        "wards_killed": int(my_rp.get("wardsKilled") or 0),
        "control_wards_bought": int(match_dict.get("control_wards_bought") or 0),
        "turret_plates": int(my_ch.get("turretPlatesTaken") or 0),
        "time_ccing_others": int(my_rp.get("timeCCingOthers") or 0),
        "damage_taken_pct": round(100.0 * float(my_ch.get("damageTakenOnTeamPercentage") or 0.0), 1),
        "skillshots_dodged": int(my_ch.get("skillshotsDodged") or 0),
        "surrender": bool(my_rp.get("gameEndedInSurrender") or False),
    }

    # Parse raw_timelines for gold curve, chronological build order, and key events
    gold_timeline: list[dict[str, Any]] = []
    peak_lead: dict[str, int] | None = None
    worst_deficit: dict[str, int] | None = None
    build_timeline: list[dict[str, Any]] = []
    events_timeline: list[dict[str, Any]] = []

    tl_row = conn.execute(
        "SELECT payload_json FROM raw_timelines WHERE match_id = ?;", (match_id,)
    ).fetchone()
    if tl_row and tl_row["payload_json"]:
        try:
            tl = json.loads(tl_row["payload_json"])
            frames = (tl.get("info") or {}).get("frames") or []
            pid_to_part = {int(p["participant_id"]): p for p in participants}
            my_team_pids = [int(p["participant_id"]) for p in participants if int(p["team_id"]) == my_team_id]
            en_team_pids = [int(p["participant_id"]) for p in participants if int(p["team_id"]) != my_team_id]

            # 1) Gold curve per minute
            for idx, frame in enumerate(frames):
                pf = frame.get("participantFrames") or {}
                if not pf:
                    continue
                my_tg = sum(int((pf.get(str(pid)) or {}).get("totalGold") or 0) for pid in my_team_pids)
                en_tg = sum(int((pf.get(str(pid)) or {}).get("totalGold") or 0) for pid in en_team_pids)
                diff = my_tg - en_tg
                my_g = int((pf.get(str(my_pid)) or {}).get("totalGold") or 0) if my_pid else 0
                opp_g = int((pf.get(str(opp_pid)) or {}).get("totalGold") or 0) if opp_pid else None
                lane_diff = (my_g - opp_g) if opp_g is not None else None
                gold_timeline.append(
                    {
                        "minute": idx,
                        "my_team_gold": my_tg,
                        "enemy_team_gold": en_tg,
                        "gold_diff": diff,
                        "my_gold": my_g,
                        "opp_gold": opp_g,
                        "lane_gold_diff": lane_diff,
                    }
                )
                if peak_lead is None or diff > peak_lead["gold_diff"]:
                    peak_lead = {"gold_diff": diff, "minute": idx}
                if worst_deficit is None or diff < worst_deficit["gold_diff"]:
                    worst_deficit = {"gold_diff": diff, "minute": idx}

            # 2) Chronological item build order (handling ITEM_UNDO)
            bought: list[tuple[int, int]] = []
            for frame in frames:
                for ev in frame.get("events") or []:
                    if my_pid is not None and int(ev.get("participantId") or 0) == my_pid:
                        ev_type = ev.get("type")
                        if ev_type == "ITEM_PURCHASED":
                            bought.append((int(ev.get("timestamp") or 0), int(ev.get("itemId") or 0)))
                        elif ev_type == "ITEM_UNDO":
                            before_id = int(ev.get("beforeId") or 0)
                            for b_idx in range(len(bought) - 1, -1, -1):
                                if bought[b_idx][1] == before_id:
                                    bought.pop(b_idx)
                                    break

            # Filter out trivial consumables/wards from build timeline while keeping starters, boots, components, cores
            skip_ids = {2003, 2031, 2055, 3340, 3363, 3364, 2138, 2139, 2140}
            for ts_ms, iid in bought:
                if iid in skip_ids or iid <= 0:
                    continue
                meta = item_map.get(iid, {})
                gold_total = int(meta.get("gold_total") or 0)
                build_timeline.append(
                    {
                        "timestamp_ms": ts_ms,
                        "minute": ts_ms // 60000,
                        "time_str": _fmt_mmss(ts_ms),
                        "item_id": iid,
                        "name": meta.get("name", f"Item #{iid}"),
                        "icon_url": meta.get("icon_url"),
                        "gold_total": gold_total,
                        "is_core": gold_total >= 2000,
                    }
                )

            # 3) Key timeline events (Objectives, Buildings, and Tracked Player K/D/A)
            monster_labels = {
                "DRAGON": "Dragon",
                "BARON_NASHOR": "Baron Nashor",
                "RIFTHERALD": "Rift Herald",
                "HORDE": "Voidgrub",
                "ATAKHAN": "Atakhan",
            }
            sub_labels = {
                "FIRE_DRAGON": "Infernal Dragon",
                "WATER_DRAGON": "Ocean Dragon",
                "EARTH_DRAGON": "Mountain Dragon",
                "AIR_DRAGON": "Cloud Dragon",
                "HEXTECH_DRAGON": "Hextech Dragon",
                "CHEMTECH_DRAGON": "Chemtech Dragon",
                "ELDER_DRAGON": "Elder Dragon",
            }
            lane_labels = {"TOP_LANE": "Top", "MID_LANE": "Mid", "BOT_LANE": "Bot"}
            tower_labels = {
                "OUTER_TURRET": "T1 Tower",
                "INNER_TURRET": "T2 Tower",
                "BASE_TURRET": "T3 Base Tower",
                "NEXUS_TURRET": "Nexus Tower",
            }

            for frame in frames:
                for ev in frame.get("events") or []:
                    et = ev.get("type")
                    ts = int(ev.get("timestamp") or 0)
                    if et == "ELITE_MONSTER_KILL":
                        killer_tid = int(ev.get("killerTeamId") or 0)
                        side = "MY" if killer_tid == my_team_id else "ENEMY"
                        mtype = str(ev.get("monsterType") or "")
                        msub = str(ev.get("monsterSubType") or "")
                        label = sub_labels.get(msub) or monster_labels.get(mtype, mtype or "Objective")
                        killer_p = pid_to_part.get(int(ev.get("killerId") or 0))
                        killer_name = killer_p["champion_name"] if killer_p else "Team"
                        events_timeline.append(
                            {
                                "timestamp_ms": ts,
                                "time_str": _fmt_mmss(ts),
                                "kind": "OBJECTIVE",
                                "side": side,
                                "summary": f"{label} secured by {killer_name}",
                                "killer_champ": killer_name,
                                "victim_champ": label,
                                "assists": [],
                                "shutdown_bounty": 0,
                            }
                        )
                    elif et == "BUILDING_KILL":
                        lost_tid = int(ev.get("teamId") or 0)
                        side = "MY" if lost_tid != my_team_id else "ENEMY"
                        btype = str(ev.get("buildingType") or "")
                        lane = lane_labels.get(str(ev.get("laneType") or ""), "")
                        if btype == "INHIBITOR_BUILDING":
                            b_label = f"{lane} Inhibitor".strip()
                        else:
                            t_label = tower_labels.get(str(ev.get("towerType") or ""), "Tower")
                            b_label = f"{lane} {t_label}".strip()
                        verb = "destroyed" if side == "MY" else "lost"
                        events_timeline.append(
                            {
                                "timestamp_ms": ts,
                                "time_str": _fmt_mmss(ts),
                                "kind": "BUILDING",
                                "side": side,
                                "summary": f"{b_label} {verb}",
                                "killer_champ": None,
                                "victim_champ": b_label,
                                "assists": [],
                                "shutdown_bounty": 0,
                            }
                        )
                    elif et == "CHAMPION_KILL" and my_pid is not None:
                        k = int(ev.get("killerId") or 0)
                        v = int(ev.get("victimId") or 0)
                        ass = [int(a) for a in (ev.get("assistingParticipantIds") or [])]
                        if my_pid not in (k, v) and my_pid not in ass:
                            continue
                        k_name = pid_to_part[k]["champion_name"] if k in pid_to_part else "Minion/Tower"
                        v_name = pid_to_part[v]["champion_name"] if v in pid_to_part else "Unknown"
                        a_names = [pid_to_part[a]["champion_name"] for a in ass if a in pid_to_part]
                        kind = "KILL" if k == my_pid else ("DEATH" if v == my_pid else "ASSIST")
                        side = "ENEMY" if kind == "DEATH" else "MY"
                        bounty = int(ev.get("shutdownBounty") or 0)
                        events_timeline.append(
                            {
                                "timestamp_ms": ts,
                                "time_str": _fmt_mmss(ts),
                                "kind": kind,
                                "side": side,
                                "summary": f"{k_name} eliminated {v_name}",
                                "killer_champ": k_name,
                                "victim_champ": v_name,
                                "assists": a_names,
                                "shutdown_bounty": bounty,
                            }
                        )
        except (ValueError, TypeError):
            pass

    match_dict["items"] = _resolve_slot_items(match_dict, item_map)
    match_dict["summoners"] = _resolve_summoner_id_list(
        [my_part.get("summoner1_id") if my_part else None, my_part.get("summoner2_id") if my_part else None],
        dd_ver,
    )
    match_dict["keystone_icon_url"] = my_part.get("keystone_icon_url") if my_part else None

    return {
        "match": match_dict,
        "teams": [team_totals[100], team_totals[200]],
        "participants": participants,
        "runes": runes_detail,
        "player_highlights": player_highlights,
        "gold_timeline": gold_timeline,
        "peak_lead": peak_lead,
        "worst_deficit": worst_deficit,
        "build_timeline": build_timeline,
        "events_timeline": events_timeline,
    }


def save_match_review(
    conn: sqlite3.Connection,
    match_id: str,
    puuid: str,
    laning_outcome: str,
    trading_execution: str,
    roaming_impact: str,
    biggest_reason: str,
    match_note: str,
    appended_to_guide: bool = False,
) -> None:
    conn.execute(
        """
        INSERT INTO gold_match_reviews (
            match_id,
            puuid,
            laning_outcome,
            trading_execution,
            roaming_impact,
            biggest_reason,
            match_note,
            appended_to_guide
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(match_id, puuid) DO UPDATE SET
            laning_outcome = excluded.laning_outcome,
            trading_execution = excluded.trading_execution,
            roaming_impact = excluded.roaming_impact,
            biggest_reason = excluded.biggest_reason,
            match_note = excluded.match_note,
            appended_to_guide = excluded.appended_to_guide,
            reviewed_at = CURRENT_TIMESTAMP;
        """,
        (
            match_id,
            puuid,
            laning_outcome,
            trading_execution,
            roaming_impact,
            biggest_reason,
            (match_note or "").strip(),
            1 if appended_to_guide else 0,
        ),
    )
    conn.execute(
        "DELETE FROM dismissed_match_reviews WHERE match_id = ? AND puuid = ?;",
        (match_id, puuid),
    )
    conn.commit()


def dismiss_pending_reviews(
    conn: sqlite3.Connection,
    champion_id: int | None = None,
    role: str | None = None,
    queue_ids: tuple[int, ...] | None = None,
) -> int:
    """Mark pending historical matches as dismissed without polluting gold_match_reviews analytics."""
    where_clauses = ["review_id IS NULL", "is_review_dismissed = 0"]
    params: list[Any] = []
    if champion_id is not None:
        where_clauses.append("champion_id = ?")
        params.append(champion_id)
    if role and role != "ALL":
        where_clauses.append("team_position = ?")
        params.append(role)
    if queue_ids:
        clause, vals = _in_clause(queue_ids)
        where_clauses.append(f"queue_id IN {clause}")
        params.extend(vals)

    rows = conn.execute(
        f"SELECT match_id, puuid FROM vw_tracked_matches WHERE {' AND '.join(where_clauses)};",
        params,
    ).fetchall()
    if not rows:
        return 0

    conn.executemany(
        """
        INSERT OR IGNORE INTO dismissed_match_reviews (match_id, puuid)
        VALUES (?, ?);
        """,
        [(r["match_id"], r["puuid"]) for r in rows],
    )
    conn.commit()
    return len(rows)


# =============================================================================
# TAB 3: MULTI-ACCOUNT CLIMB & CHAMPION ANALYTICS
# =============================================================================

def get_tracked_matches_df(
    conn: sqlite3.Connection,
    champion_id: int | None = None,
    role: str | None = None,
    queue_ids: tuple[int, ...] | None = None,
    puuids: list[str] | None = None,
) -> pd.DataFrame:
    where_clauses = ["1 = 1"]
    params: list[Any] = []

    if champion_id is not None:
        where_clauses.append("champion_id = ?")
        params.append(champion_id)
    if role and role != "ALL":
        where_clauses.append("team_position = ?")
        params.append(role)
    if queue_ids:
        clause, vals = _in_clause(queue_ids)
        where_clauses.append(f"queue_id IN {clause}")
        params.extend(vals)
    if puuids:
        clause, vals = _in_clause(puuids)
        where_clauses.append(f"puuid IN {clause}")
        params.extend(vals)

    rows = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT *
            FROM vw_tracked_matches
            WHERE {' AND '.join(where_clauses)}
            ORDER BY game_creation_ts ASC;
            """,
            params,
        ).fetchall()
    )
    return pd.DataFrame(rows)


def get_rank_snapshots_df(
    conn: sqlite3.Connection,
    queue_type: str | None = None,
    puuids: list[str] | None = None,
) -> pd.DataFrame:
    where_clauses = ["a.is_active = 1"]
    params: list[Any] = []

    if queue_type and queue_type != "ALL":
        where_clauses.append("rs.queue_type = ?")
        params.append(queue_type)
    if puuids:
        clause, vals = _in_clause(puuids)
        where_clauses.append(f"rs.puuid IN {clause}")
        params.extend(vals)

    rows = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT
                rs.*,
                COALESCE(a.account_label, a.game_name || '#' || a.tag_line) AS account_display,
                a.platform_region
            FROM fact_rank_snapshots rs
            JOIN accounts a ON a.puuid = rs.puuid
            WHERE {' AND '.join(where_clauses)}
            ORDER BY rs.captured_at ASC, rs.snapshot_id ASC;
            """,
            params,
        ).fetchall()
    )
    return pd.DataFrame(rows)


def get_latest_ranks_df(conn: sqlite3.Connection) -> pd.DataFrame:
    rows = _rows_to_dicts(
        conn.execute("SELECT * FROM vw_latest_ranks ORDER BY absolute_lp DESC;").fetchall()
    )
    return pd.DataFrame(rows)
