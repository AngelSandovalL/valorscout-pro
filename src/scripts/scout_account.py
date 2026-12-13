"""Read-only Account Scouting & Playstyle DNA Profiler (never modifies guides or profile)."""

from __future__ import annotations

import argparse
import sqlite3

from src.config import DEFAULT_DB_PATH
from src.db.init_db import get_connection, init_database
from src.etl.champion_scoring import score_champion_pool


def scout_account(
    conn: sqlite3.Connection,
    account_query: str | None = None,
    show_all_champs: bool = False,
    sort_by: str = "score",
    min_games: int | None = None,
) -> None:
    accounts = conn.execute(
        "SELECT puuid, game_name, tag_line, platform_region, account_label, is_active FROM accounts ORDER BY created_at ASC;"
    ).fetchall()

    if not account_query:
        print("Available accounts (pass --account <name or label>):")
        for a in accounts:
            lbl = f" [{a['account_label']}]" if a["account_label"] else ""
            status = "Active" if a["is_active"] == 1 else "Deactivated"
            print(f"  - {a['game_name']}#{a['tag_line']}{lbl} ({a['platform_region']}) — {status}")
        return

    q = account_query.strip().lower()
    matched = [
        a
        for a in accounts
        if q in a["game_name"].lower()
        or q in f"{a['game_name']}#{a['tag_line']}".lower()
        or (a["account_label"] and q in a["account_label"].lower())
    ]
    if not matched:
        print(f"No account matching '{account_query}'. Available:")
        for a in accounts:
            print(f"  - {a['game_name']}#{a['tag_line']} (label={a['account_label']})")
        return

    acc = matched[0]
    puuid = acc["puuid"]
    display = f"{acc['game_name']}#{acc['tag_line']}" + (
        f" [{acc['account_label']}]" if acc["account_label"] else ""
    )

    print("=" * 78)
    print(f"SCOUTING REPORT (READ-ONLY): {display} ({acc['platform_region']})")
    print("=" * 78)

    # Latest ranks (even if paused, query fact_rank_snapshots directly for this puuid)
    ranks = conn.execute(
        """
        WITH r AS (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY queue_type ORDER BY captured_at DESC, snapshot_id DESC) AS rn
            FROM fact_rank_snapshots
            WHERE puuid = ?
        )
        SELECT queue_type, tier, division, league_points, wins, losses
        FROM r WHERE rn = 1;
        """,
        (puuid,),
    ).fetchall()
    print("\n--- CURRENT RANKS ---")
    if not ranks:
        print("  (no rank snapshots)")
    for r in ranks:
        div = f" {r['division']}" if r["division"] else ""
        tot = r["wins"] + r["losses"]
        wr = f"{100.0 * r['wins'] / tot:.1f}%" if tot else "n/a"
        print(f"  {r['queue_type']:<16}: {r['tier']}{div} {r['league_points']} LP ({r['wins']}W-{r['losses']}L, {wr})")

    # Pull all non-remake matches directly for this puuid
    rows = conn.execute(
        """
        SELECT
            m.queue_id,
            CASE m.queue_id WHEN 420 THEN 'Solo/Duo' WHEN 440 THEN 'Flex' ELSE 'Other' END AS queue_name,
            m.game_duration_sec,
            c.name AS champion_name,
            p.team_position,
            p.win,
            p.kills, p.deaths, p.assists,
            p.cs_total,
            p.total_damage_to_champions,
            p.damage_to_objectives,
            p.damage_to_turrets,
            p.vision_score,
            p.control_wards_bought,
            p.kill_participation,
            p.impact_score,
            p.impact_rank,
            p.game_classification,
            t.gold_diff_at_14,
            t.xp_diff_at_14,
            t.cs_diff_at_14,
            COALESCE(t.early_solo_kills, 0) AS solo_k,
            COALESCE(t.early_solo_deaths, 0) AS solo_d,
            COALESCE(t.roam_kills, 0) + COALESCE(t.roam_assists, 0) AS roams
        FROM fact_match_participants p
        JOIN fact_matches m ON m.match_id = p.match_id
        JOIN dim_champions c ON c.champion_id = p.champion_id
        LEFT JOIN fact_lane_timeline t ON t.match_id = p.match_id AND t.puuid = p.puuid
        WHERE p.puuid = ? AND m.is_remake = 0;
        """,
        (puuid,),
    ).fetchall()

    if not rows:
        print("\nNo non-remake matches found for this account yet.")
        return

    games = len(rows)
    wins = sum(r["win"] for r in rows)
    losses = games - wins

    def avg(vals):
        clean = [v for v in vals if v is not None]
        return sum(clean) / len(clean) if clean else None

    dur_mins = [max(r["game_duration_sec"] / 60.0, 1.0) for r in rows]
    kda_vals = [(r["kills"] + r["assists"]) / max(r["deaths"], 1) for r in rows]
    cs_pm = [r["cs_total"] / dm for r, dm in zip(rows, dur_mins)]
    dpm = [r["total_damage_to_champions"] / dm for r, dm in zip(rows, dur_mins)]
    vpm = [r["vision_score"] / dm for r, dm in zip(rows, dur_mins)]

    win_rows = [r for r in rows if r["win"] == 1]
    loss_rows = [r for r in rows if r["win"] == 0]

    print(f"\n--- OVERALL PLAYSTYLE DNA ({games} games: {wins}W-{losses}L, {100.0 * wins / games:.1f}% WR) ---")
    gd14 = avg([r["gold_diff_at_14"] for r in rows])
    csd14 = avg([r["cs_diff_at_14"] for r in rows])
    kp = avg([r["kill_participation"] for r in rows])
    imp = avg([r["impact_score"] for r in rows])
    gd14_str = f"{gd14:+.0f}" if gd14 is not None else "n/a"
    csd14_str = f"{csd14:+.1f}" if csd14 is not None else "n/a"
    imp_str = f"{imp:.1f}" if imp is not None else "n/a"
    print(
        f"  K/D/A       : {avg([r['kills'] for r in rows]):.1f} / {avg([r['deaths'] for r in rows]):.1f} / {avg([r['assists'] for r in rows]):.1f} "
        f"(Avg KDA {avg(kda_vals):.2f}) | Deaths in Wins: {avg([r['deaths'] for r in win_rows]) or 0:.1f} vs Losses: {avg([r['deaths'] for r in loss_rows]) or 0:.1f}"
    )
    print(
        f"  Farming/Dmg : {avg(cs_pm):.2f} CS/min | {avg(dpm):.0f} DPM | "
        f"Turret Dmg {avg([r['damage_to_turrets'] for r in rows]):.0f} | Obj Dmg {avg([r['damage_to_objectives'] for r in rows]):.0f}"
    )
    print(
        f"  Laning @14m : Gold Diff {gd14_str} | CS Diff {csd14_str} | "
        f"Solo K/D <14m: {avg([r['solo_k'] for r in rows]):.2f} / {avg([r['solo_d'] for r in rows]):.2f}"
    )
    print(
        f"  Map/Vision  : KP {(kp or 0)*100:.1f}% | Roams {avg([r['roams'] for r in rows]):.2f}/g | "
        f"Vision {avg(vpm):.2f}/min | Control Wards {avg([r['control_wards_bought'] for r in rows]):.1f}/g | Avg Impact {imp_str}"
    )

    # Lead conversion & game length WR
    ahead = [r for r in rows if r["gold_diff_at_14"] is not None and r["gold_diff_at_14"] >= 500]
    behind = [r for r in rows if r["gold_diff_at_14"] is not None and r["gold_diff_at_14"] <= -500]
    short_g = [r for r in rows if r["game_duration_sec"] < 1500]
    mid_g = [r for r in rows if 1500 <= r["game_duration_sec"] < 1920]
    long_g = [r for r in rows if r["game_duration_sec"] >= 1920]

    def wr_str(sub):
        if not sub:
            return "n/a (0g)"
        return f"{100.0 * sum(x['win'] for x in sub) / len(sub):.1f}% ({len(sub)}g)"

    print(
        f"  Conversion  : Ahead +500g@14 WR {wr_str(ahead)} | Behind -500g@14 WR {wr_str(behind)}"
    )
    print(
        f"  Game Length : <25m {wr_str(short_g)} | 25-32m {wr_str(mid_g)} | 32m+ {wr_str(long_g)}"
    )

    # Loss anatomy
    if loss_rows:
        loss_counts: dict[str, int] = {}
        for r in loss_rows:
            k = r["game_classification"] or "Unclassified"
            loss_counts[k] = loss_counts.get(k, 0) + 1
        parts = [f"{k}: {v} ({100.0 * v / len(loss_rows):.0f}%)" for k, v in sorted(loss_counts.items(), key=lambda x: -x[1])]
        print(f"  Loss Causes : {' | '.join(parts)}")

    # Role breakdown
    print("\n--- ROLE BREAKDOWN ---")
    role_rows = conn.execute(
        """
        SELECT p.team_position, COUNT(*) AS g, SUM(p.win) AS w,
               ROUND(100.0 * AVG(p.win), 1) AS wr,
               ROUND(AVG(p.kills), 1) AS k, ROUND(AVG(p.deaths), 1) AS d, ROUND(AVG(p.assists), 1) AS a,
               ROUND(AVG(t.gold_diff_at_14), 0) AS gd14,
               ROUND(AVG(p.impact_score), 1) AS imp
        FROM fact_match_participants p
        JOIN fact_matches m ON m.match_id = p.match_id
        LEFT JOIN fact_lane_timeline t ON t.match_id = p.match_id AND t.puuid = p.puuid
        WHERE p.puuid = ? AND m.is_remake = 0
        GROUP BY p.team_position
        ORDER BY g DESC;
        """,
        (puuid,),
    ).fetchall()
    for rr in role_rows:
        gd = f"{int(rr['gd14']):+d}" if rr["gd14"] is not None else "n/a"
        print(
            f"  {rr['team_position']:<8} | {rr['g']:>3}g ({rr['w']:>2}W, {rr['wr']:>5.1f}% WR) | "
            f"KDA {rr['k']}/{rr['d']}/{rr['a']} | G@14 {gd:>6} | Impact {rr['imp']}"
        )

    # Weighted Champion Pool Ranking (Mastery Score = Option 1 + Option 3, Deserved WR = Option 2, Quadrants = Option 4)
    effective_min = min_games if min_games is not None else (1 if show_all_champs else 5)
    dict_rows = [dict(r) for r in rows]
    scored = score_champion_pool(dict_rows, min_games=effective_min)
    if not scored and effective_min > 1:
        effective_min = 1
        scored = score_champion_pool(dict_rows, min_games=1)

    if sort_by == "games":
        scored.sort(key=lambda s: (s.games, s.mastery_score), reverse=True)
    elif sort_by == "deserved":
        scored.sort(key=lambda s: (s.deserved_wr, s.mastery_score), reverse=True)
    else:
        scored.sort(key=lambda s: (s.mastery_score, s.games), reverse=True)

    displayed = scored if show_all_champs else scored[:20]
    scope_lbl = "ALL CHAMPIONS" if show_all_champs else f"TOP {len(displayed)} CHAMPIONS (min {effective_min}g)"
    print(f"\n--- {scope_lbl} [sorted by: {sort_by}] ---")
    print(
        f"  {'Champion':<14} {'Role':<7} | {'G':>2} | {'Score':>5} | {'Quadrant':<13} | "
        f"{'WR%':>5} {'DesWR':>5} | {'Imp':>4} {'dRol':>5} | {'Top4':>4} | {'G@14':>5} | {'K/D/A':<12}"
    )
    print("  " + "-" * 102)
    for cs in displayed:
        gd = f"{int(cs.avg_gd14):+d}" if cs.avg_gd14 is not None else "n/a"
        kda_txt = f"{cs.avg_kills:.1f}/{cs.avg_deaths:.1f}/{cs.avg_assists:.1f}"
        print(
            f"  {cs.champion_name:<14} {cs.team_position:<7} | {cs.games:>2} | {cs.mastery_score:>5.1f} | "
            f"{cs.quadrant:<13} | {cs.raw_wr:>4.1f}% {cs.deserved_wr:>4.1f}% | "
            f"{cs.avg_impact:>4.1f} {cs.delta_impact:>+5.1f} | {cs.top4_pct:>3.0f}% | {gd:>5} | {kda_txt:<12}"
        )

    # Quadrant summary (using >= 5 games if available so the matrix stays clean)
    quad_pool = [s for s in scored if s.games >= max(effective_min, 5)] or scored
    print("\n--- QUADRANT SUMMARY (2x2 Matrix: Impact vs. Bayesian WR) ---")
    for q_name, desc in [
        ("Core", "Alto Impact + Alto WR (Priorizar)"),
        ("Infravalorado", "Alto Impact + Bajo WR (Mala suerte / mejorar cierre)"),
        ("Inflado", "Bajo Impact + Alto WR (Carreado / cuidado)"),
        ("Cortar", "Bajo Impact + Bajo WR (Evitar)"),
    ]:
        items = [s for s in quad_pool if s.quadrant == q_name]
        names = ", ".join(
            f"{s.champion_name} {s.team_position[:3]} ({s.mastery_score:.0f}, {s.games}g)"
            for s in items[:8]
        )
        print(f"  {q_name:<13} ({len(items):>2}) [{desc}]: {names or '—'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only Account Scouting & Playstyle DNA Report.")
    parser.add_argument("--account", type=str, default=None, help="Game name, Riot ID, or account label to scout.")
    parser.add_argument("--all", action="store_true", help="Show ALL champions played instead of Top 20.")
    parser.add_argument(
        "--sort",
        choices=["score", "games", "deserved"],
        default="score",
        help="Sort champions by Mastery Score (default), Games played, or Deserved WR.",
    )
    parser.add_argument(
        "--min-games",
        type=int,
        default=None,
        help="Minimum games per (champion, role). Defaults to 5 (or 1 when --all is set).",
    )
    args = parser.parse_args()

    init_database(DEFAULT_DB_PATH)
    with get_connection(DEFAULT_DB_PATH) as conn:
        scout_account(
            conn,
            args.account,
            show_all_champs=args.all,
            sort_by=args.sort,
            min_games=args.min_games,
        )


if __name__ == "__main__":
    main()
