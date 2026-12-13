"""Forensic match analyzer: prints full scoreboard, timeline kills/deaths, and existing matchup guide."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import sqlite3

from src.config import DEFAULT_DB_PATH
from src.db.init_db import get_connection, init_database
from src.db.repository import get_item_map, get_match_scoreboard


def _fmt_ts(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")


def _fmt_mmss(ms: int) -> str:
    sec = ms // 1000
    return f"{sec // 60}:{sec % 60:02d}"


def inspect_match(conn: sqlite3.Connection, enemy_name: str | None = None, match_id: str | None = None) -> None:
    if match_id:
        row = conn.execute(
            "SELECT * FROM vw_tracked_matches WHERE match_id = ? LIMIT 1;",
            (match_id,),
        ).fetchone()
    elif enemy_name:
        # Check either direct lane opponent OR any enemy player in the match playing that champion
        row = conn.execute(
            """
            SELECT m.*
            FROM vw_tracked_matches m
            WHERE LOWER(m.opponent_champion_name) LIKE LOWER(?)
               OR m.match_id IN (
                   SELECT p.match_id
                   FROM fact_match_participants p
                   JOIN dim_champions c ON c.champion_id = p.champion_id
                   WHERE LOWER(c.name) LIKE LOWER(?)
               )
            ORDER BY m.game_creation_ts DESC
            LIMIT 1;
            """,
            (f"%{enemy_name}%", f"%{enemy_name}%"),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM vw_tracked_matches ORDER BY game_creation_ts DESC LIMIT 1;"
        ).fetchone()

    if not row:
        print(
            f"No match found matching enemy='{enemy_name}' / match_id='{match_id}'. "
            "Make sure you clicked Refresh (or ran `python -m src.scripts.run_etl --refresh --count 10`) first!"
        )
        return

    m = dict(row)
    item_map = get_item_map(conn)
    items = [
        f"{item_map.get(int(m[slot]), {}).get('name', 'Unknown')} ({int(m[slot])})"
        for slot in ("item0", "item1", "item2", "item3", "item4", "item5")
        if m.get(slot)
    ]
    if m.get("role_bound_item"):
        rb_id = int(m["role_bound_item"])
        rb_name = item_map.get(rb_id, {}).get("name", "Unknown")
        items.append(f"[Role Boots: {rb_name} ({rb_id})]")
    dd_ver = conn.execute("SELECT DISTINCT ddragon_version FROM dim_items LIMIT 1;").fetchone()
    dd_str = dd_ver[0] if dd_ver else "unknown"

    res = "VICTORY" if m["win"] == 1 else "DEFEAT"
    print("=" * 78)
    print(
        f"MATCH {m['match_id']} | {res} | {m['queue_name']} | Patch {m['patch']} | "
        f"{_fmt_ts(m['game_creation_ts'])} | {m['game_duration_sec'] // 60}m{m['game_duration_sec'] % 60:02d}s"
    )
    print("=" * 78)
    print(
        f"YOU : {m['champion_name']} ({m['team_position']}) vs {m.get('opponent_champion_name') or 'Unknown'} | "
        f"KDA {m['kills']}/{m['deaths']}/{m['assists']} ({m['kda_ratio']}) | "
        f"CS {m['cs_total']} ({m['cs_per_min']}/m) | DPM {m['dmg_per_min']}"
    )
    print(
        f"@14m: Gold Diff {m.get('gold_diff_at_14')} | XP Diff {m.get('xp_diff_at_14')} | "
        f"CS Diff {m.get('cs_diff_at_14')} | Solo K/D: {m['early_solo_kills']}/{m['early_solo_deaths']} | "
        f"Roams: {m['roam_kills']}K/{m['roam_assists']}A"
    )
    print(
        f"PREP: Keystone={m.get('keystone_name')} | Starter={m.get('starting_item_name')} ({m.get('starting_item_id')}) | "
        f"DDragon={dd_str}"
    )
    print(f"SLOTS: {', '.join(items) or '—'}")
    print(
        f"GRADE: Impact {m.get('impact_score')}/100 (#{m.get('impact_rank')}/10) — {m.get('game_classification')}"
    )

    # Full 10-player scoreboard
    sb = get_match_scoreboard(conn, m["match_id"])
    print("\n--- 10-PLAYER SCOREBOARD ---")
    for p in sb:
        tag = " [YOU]" if p["is_tracked_account"] == 1 else ""
        team = "BLUE" if p["team_id"] == 100 else "RED "
        gd = f"{int(p['gold_diff_at_14']):+d}" if p["gold_diff_at_14"] is not None else "n/a"
        print(
            f"  {team} {p['team_position']:<7} {p['champion_name']:<13} | "
            f"{p['kills']:>2}/{p['deaths']:<2}/{p['assists']:<2} | CS {p['cs_total']:>3} | "
            f"Dmg {p['total_damage_to_champions']:>6} | G@14 {gd:>6} | "
            f"Imp {str(p['impact_score']):>4} (#{p['impact_rank']}){tag}"
        )

    # Timeline kill/death feed involving the tracked player
    tl_row = conn.execute(
        "SELECT payload_json FROM raw_timelines WHERE match_id = ?;", (m["match_id"],)
    ).fetchone()
    if tl_row:
        p_rows = conn.execute(
            """
            SELECT p.participant_id, p.puuid, c.name AS champ
            FROM fact_match_participants p
            JOIN dim_champions c ON c.champion_id = p.champion_id
            WHERE p.match_id = ?;
            """,
            (m["match_id"],),
        ).fetchall()
        pid_to_champ = {int(r["participant_id"]): r["champ"] for r in p_rows}
        my_pid = next((int(r["participant_id"]) for r in p_rows if r["puuid"] == m["puuid"]), None)

        tl = json.loads(tl_row["payload_json"])

        # Chronological item purchase order (handling ITEM_UNDO cleanly)
        bought: list[tuple[int, int]] = []
        for frame in tl.get("info", {}).get("frames", []):
            for ev in frame.get("events", []):
                if int(ev.get("participantId", 0)) != my_pid:
                    continue
                if ev.get("type") == "ITEM_PURCHASED":
                    bought.append((int(ev.get("timestamp", 0)), int(ev.get("itemId", 0))))
                elif ev.get("type") == "ITEM_UNDO":
                    before_id = int(ev.get("beforeId", 0))
                    for idx in range(len(bought) - 1, -1, -1):
                        if bought[idx][1] == before_id:
                            bought.pop(idx)
                            break

        print("\n--- CHRONOLOGICAL ITEM PURCHASES ---")
        for ts_ms, iid in bought:
            meta = item_map.get(iid, {})
            iname = meta.get("name", "Unknown")
            gold = meta.get("gold_total") or 0
            mark = " [CORE]" if gold >= 2000 else ""
            print(f"  [{_fmt_mmss(ts_ms)}] {iname} ({iid}){mark}")

        print("\n--- YOUR TIMELINE EVENTS (KILLS / DEATHS / ASSISTS) ---")
        for frame in tl.get("info", {}).get("frames", []):
            for ev in frame.get("events", []):
                if ev.get("type") != "CHAMPION_KILL":
                    continue
                k = int(ev.get("killerId", 0))
                v = int(ev.get("victimId", 0))
                assists = [int(a) for a in (ev.get("assistingParticipantIds") or [])]
                if my_pid not in (k, v) and my_pid not in assists:
                    continue
                ts = _fmt_mmss(int(ev.get("timestamp", 0)))
                k_name = pid_to_champ.get(k, "Minion/Tower")
                v_name = pid_to_champ.get(v, "Unknown")
                a_names = [pid_to_champ.get(a, str(a)) for a in assists]
                role_lbl = "KILL  " if k == my_pid else ("DEATH " if v == my_pid else "ASSIST")
                assist_str = f" (assists: {', '.join(a_names)})" if a_names else " (SOLO)"
                print(f"  [{ts}] {role_lbl} | {k_name} killed {v_name}{assist_str}")

    # Also show existing Quinn TOP guide vs this enemy (if any) for reference
    if enemy_name:
        top_guide = conn.execute(
            """
            SELECT g.difficulty_tier, kr.name AS keystone, g.recommended_secondary_tree,
                   g.core_build_notes, g.early_game_plan
            FROM gold_matchup_guides g
            JOIN dim_champions ec ON ec.champion_id = g.enemy_champion_id
            LEFT JOIN dim_runes kr ON kr.rune_id = g.recommended_keystone_id
            WHERE g.my_champion_id = ? AND g.my_role = 'TOP' AND LOWER(ec.name) LIKE LOWER(?)
            LIMIT 1;
            """,
            (m["champion_id"], f"%{enemy_name}%"),
        ).fetchone()
        if top_guide:
            print(f"\n--- EXISTING {m['champion_name'].upper()} TOP GUIDE VS {enemy_name.upper()} ---")
            print(f"  Difficulty : {top_guide['difficulty_tier']}")
            print(f"  Keystone   : {top_guide['keystone']} | {top_guide['recommended_secondary_tree']}")
            print(f"  Build      : {top_guide['core_build_notes']}")
            print(f"  Notes      : {(top_guide['early_game_plan'] or '')[:500]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect a specific match + timeline events.")
    parser.add_argument("--enemy", type=str, default=None, help="Filter by enemy champion name (e.g. Singed).")
    parser.add_argument("--match-id", type=str, default=None, help="Exact match_id to inspect.")
    args = parser.parse_args()

    init_database(DEFAULT_DB_PATH)
    with get_connection(DEFAULT_DB_PATH) as conn:
        inspect_match(conn, enemy_name=args.enemy, match_id=args.match_id)


if __name__ == "__main__":
    main()
