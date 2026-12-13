"""CLI entrypoint for initializing DB, syncing Data Dragon, adding accounts, and running ETL."""

from __future__ import annotations

import argparse

from src.config import DEFAULT_DB_PATH, get_riot_api_key
from src.db.init_db import get_connection, init_database
from src.db.repository import dismiss_pending_reviews
from src.etl.bronze_ingest import register_account_from_riot_id, sync_static_data
from src.etl.pipeline import run_refresh_pipeline
from src.etl.riot_client import RiotAPIClient
from src.etl.silver_transform import transform_pending_matches


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Quinn & Multi-Champion Matchup Guide — ETL CLI"
    )
    parser.add_argument("--init-db", action="store_true", help="Initialize SQLite schema and views.")
    parser.add_argument("--sync-static", action="store_true", help="Sync Data Dragon champions, items & runes.")
    parser.add_argument(
        "--add-account",
        type=str,
        help='Register a Riot account in "GameName#TAG" format (requires --region).',
    )
    parser.add_argument("--region", type=str, default="LA1", help="Platform region (e.g. LA1, LA2, NA1, EUW1).")
    parser.add_argument("--label", type=str, default=None, help="Friendly label (e.g. Main, Quinn Smurf).")
    parser.add_argument("--refresh", action="store_true", help="Fetch latest matches (all queues by default) & rank snapshots.")
    parser.add_argument("--count", type=int, default=20, help="Matches to fetch per account (supports >100 via pagination).")
    parser.add_argument(
        "--queue",
        type=int,
        default=None,
        help="Optional single queue ID (e.g. 420 Solo/Duo, 440 Flex, 400 Draft, 490 Swiftplay, 450 ARAM). Omit for ALL queues.",
    )
    parser.add_argument("--reprocess", action="store_true", help="Re-run Silver transformation on all Bronze matches.")
    parser.add_argument("--transform-only", action="store_true", help="Transform pending Bronze matches into Silver (no API calls).")
    parser.add_argument("--dismiss-pending", action="store_true", help="Clear all currently pending historical reviews without polluting review analytics.")
    parser.add_argument("--summary", action="store_true", help="Print database totals, latest ranks & recent parsed matches.")
    args = parser.parse_args()

    init_database(DEFAULT_DB_PATH)

    with get_connection(DEFAULT_DB_PATH) as conn:
        if args.sync_static:
            res = sync_static_data(conn)
            print(
                f"Data Dragon {res['version']} synced: "
                f"{res['champions']} champions, {res['items']} items, {res['runes']} runes."
            )

        if args.add_account:
            if "#" not in args.add_account:
                raise SystemExit('Error: --add-account must be in "GameName#TAG" format.')
            game_name, tag_line = args.add_account.split("#", 1)
            client = RiotAPIClient(get_riot_api_key())
            acc = register_account_from_riot_id(
                conn, client, game_name, tag_line, args.region, args.label
            )
            print(
                f"Registered {acc['game_name']}#{acc['tag_line']} "
                f"({acc['platform_region']}) -> PUUID {acc['puuid'][:14]}..."
            )

        if args.refresh:
            target_queues = (args.queue,) if args.queue is not None else None
            summary = run_refresh_pipeline(
                conn,
                count_per_queue=args.count,
                queue_ids=target_queues,
                sync_ddragon=False,
                reprocess_silver=args.reprocess,
                on_progress=lambda i, total, mid: print(f"  [{i}/{total}] Ingested {mid}", flush=True),
                on_rate_limit=lambda wait: print(f"  [Rate Limit 429] Waiting {wait:.0f}s before resuming...", flush=True),
            )
            print("Refresh complete:")
            if summary["static_sync"]:
                print(f"  Static sync    : {summary['static_sync']}")
            if summary["rank_snapshots"]:
                print(f"  Rank snapshots : {summary['rank_snapshots']}")
            if summary["bronze"]:
                b = summary["bronze"]
                print(f"  Bronze ingested: {b['new_matches']} matches, {b['new_timelines']} timelines")
            if summary["silver"]:
                print(f"  Silver parsed  : {summary['silver']['transformed']} matches")
            if summary["errors"]:
                print("  Warnings/Errors:")
                for err in summary["errors"]:
                    print(f"    - {err}")

        if args.transform_only:
            res = transform_pending_matches(conn, reprocess_all=args.reprocess)
            print(f"Silver transformation complete: {res['transformed']} matches parsed.")

        if args.dismiss_pending:
            cnt = dismiss_pending_reviews(conn)
            print(f"Cleared {cnt} pending historical matches from the Review Queue (review analytics remain clean).")

        if args.summary:
            raw_cnt = conn.execute("SELECT COUNT(*) FROM raw_matches;").fetchone()[0]
            tl_cnt = conn.execute("SELECT COUNT(*) FROM raw_timelines;").fetchone()[0]
            silver_cnt = conn.execute("SELECT COUNT(*) FROM fact_matches;").fetchone()[0]
            tracked_cnt = conn.execute("SELECT COUNT(*) FROM vw_tracked_matches;").fetchone()[0]
            pending_silver = raw_cnt - silver_cnt

            print("=== DATABASE TOTALS ===")
            print(f"  Bronze : {raw_cnt} raw_matches | {tl_cnt} raw_timelines")
            print(f"  Silver : {silver_cnt} fact_matches | {tracked_cnt} non-remake tracked games")
            if pending_silver > 0:
                print(f"  [!] {pending_silver} Bronze matches not yet transformed (run --transform-only)")

            q_rows = conn.execute(
                """
                SELECT queue_name, COUNT(*) AS games, SUM(win) AS wins, ROUND(100.0 * AVG(win), 1) AS wr
                FROM vw_tracked_matches
                GROUP BY queue_name
                ORDER BY games DESC;
                """
            ).fetchall()
            for q in q_rows:
                print(f"  Queue  : {q['queue_name']} — {q['games']} games ({q['wins']}W, {q['wr']}% WR)")

            print("\n=== TOP 5 CHAMPIONS PLAYED ===")
            c_rows = conn.execute(
                """
                SELECT champion_name, team_position, COUNT(*) AS games,
                       ROUND(100.0 * AVG(win), 1) AS wr,
                       ROUND(AVG(gold_diff_at_14), 0) AS gd14,
                       ROUND(AVG(impact_score), 1) AS imp
                FROM vw_tracked_matches
                GROUP BY champion_name, team_position
                ORDER BY games DESC
                LIMIT 5;
                """
            ).fetchall()
            for c in c_rows:
                gd = f"{int(c['gd14']):+d}" if c["gd14"] is not None else "n/a"
                print(
                    f"  {c['champion_name']} ({c['team_position']}) | "
                    f"{c['games']}g | {c['wr']}% WR | Avg G@14 {gd} | Avg Impact {c['imp']}"
                )

            print("\n=== LATEST RANKS ===")
            ranks = conn.execute(
                """
                SELECT account_display, queue_type, tier, division, league_points, wins, losses
                FROM vw_latest_ranks
                ORDER BY account_display, queue_type;
                """
            ).fetchall()
            if not ranks:
                print("  (none)")
            for r in ranks:
                div = f" {r['division']}" if r["division"] else ""
                print(
                    f"  {r['account_display']} | {r['queue_type']} | "
                    f"{r['tier']}{div} {r['league_points']} LP ({r['wins']}W-{r['losses']}L)"
                )

            print("\n=== RECENT 10 PARSED GAMES ===")
            games = conn.execute(
                """
                SELECT account_display, queue_name, champion_name, team_position,
                       opponent_champion_name, win, kills, deaths, assists,
                       gold_diff_at_14, roam_kills + roam_assists AS roams,
                       impact_score, impact_rank, game_classification
                FROM vw_tracked_matches
                ORDER BY game_creation_ts DESC
                LIMIT 10;
                """
            ).fetchall()
            if not games:
                print("  (none)")
            for g in games:
                res = "WIN " if g["win"] == 1 else "LOSS"
                opp = g["opponent_champion_name"] or "Unknown"
                gd14 = f"{int(g['gold_diff_at_14']):+d}" if g["gold_diff_at_14"] is not None else "n/a"
                imp = f"{g['impact_score']:.1f} (#{g['impact_rank']})" if g["impact_score"] is not None else "n/a"
                print(
                    f"  [{res}] {g['champion_name']} ({g['team_position']}) vs {opp} | "
                    f"KDA {g['kills']}/{g['deaths']}/{g['assists']} | "
                    f"G@14 {gd14} | Roams {g['roams']} | "
                    f"Impact {imp} — {g['game_classification']}"
                )

        if not any([args.init_db, args.sync_static, args.add_account, args.refresh, args.transform_only, args.dismiss_pending, args.summary]):
            parser.print_help()


if __name__ == "__main__":
    main()
