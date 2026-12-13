"""SQL data-access repository for Gold & Silver layers."""

from __future__ import annotations

from datetime import datetime, timezone
import sqlite3
from typing import Any, Iterable

import pandas as pd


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
