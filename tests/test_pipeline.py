"""End-to-end tests for Schema, Silver ETL, Impact Score, Gold Views, and Demo Seeder."""

from __future__ import annotations

from pathlib import Path
import sqlite3

from src.config import compute_absolute_lp
from src.db.init_db import get_connection, init_database
from src.db.repository import (
    append_note_to_guide,
    get_latest_ranks_df,
    get_match_scoreboard,
    get_matches_for_review,
    get_matchup_best_setups,
    get_matchup_detail,
    get_tracked_matches_df,
    save_match_review,
)
from src.scripts.seed_demo import MAIN_PUUID, clear_demo_data, seed_demo


def test_compute_absolute_lp_monotonic():
    assert compute_absolute_lp("IRON", "IV", 0) == 0
    assert compute_absolute_lp("EMERALD", "IV", 50) < compute_absolute_lp("EMERALD", "III", 10)
    assert compute_absolute_lp("DIAMOND", "I", 99) < compute_absolute_lp("MASTER", None, 0)


def test_full_pipeline_via_demo_seed(tmp_path: Path):
    db_path = tmp_path / "test_lol_guide.db"
    init_res = init_database(db_path)
    assert "fact_rank_snapshots" in init_res["tables"]
    assert "vw_matchup_summary" in init_res["views"]
    assert "vw_latest_ranks" in init_res["views"]

    res = seed_demo(db_path)
    assert res["matches"] == 18
    assert res["guides"] == 4
    assert res["pending_reviews"] == 6

    with get_connection(db_path) as conn:
        # Verify Tab 1 matchup query (Quinn TOP vs Darius)
        detail = get_matchup_detail(conn, my_champion_id=133, my_role="TOP", enemy_champion_id=122)
        assert detail["guide"] is not None
        assert detail["guide"]["difficulty_tier"] == "Easy"
        assert detail["stats"]["games_played"] == 3

        setups = get_matchup_best_setups(conn, 133, "TOP", 122)
        assert len(setups["keystones"]) >= 1
        assert len(setups["winning_items"]) >= 1

        # Verify Tab 2 pending reviews + 10-player Impact Scoreboard
        pending = get_matches_for_review(conn, pending_only=True)
        assert len(pending) == 6
        first_pending = pending[0]
        sb = get_match_scoreboard(conn, first_pending["match_id"])
        assert len(sb) == 10
        ranks = sorted(row["impact_rank"] for row in sb)
        assert ranks == list(range(1, 11))

        # Submit a review + append takeaway to guide
        save_match_review(
            conn,
            match_id=first_pending["match_id"],
            puuid=first_pending["puuid"],
            laning_outcome="Slight Lead",
            trading_execution="Followed Plan",
            roaming_impact="Great Roams",
            biggest_reason="My Lane/Roam Snowball",
            match_note="Test takeaway appended from pytest.",
            appended_to_guide=True,
        )
        append_note_to_guide(
            conn,
            my_champion_id=int(first_pending["champion_id"]),
            my_role=first_pending["team_position"],
            enemy_champion_id=int(first_pending["opponent_champion_id"]),
            note_text="Test takeaway appended from pytest.",
        )
        assert len(get_matches_for_review(conn, pending_only=True)) == 5

        # Verify Tab 3 analytics & rank snapshots
        df = get_tracked_matches_df(conn, queue_ids=(420, 440))
        assert len(df) == 18
        latest_ranks = get_latest_ranks_df(conn)
        assert not latest_ranks.empty
        assert MAIN_PUUID in set(latest_ranks["puuid"])

        # Verify CHECK constraint protects review values
        try:
            conn.execute(
                """
                INSERT INTO gold_match_reviews (
                    match_id, puuid, laning_outcome, trading_execution, roaming_impact, biggest_reason
                ) VALUES ('DEMO_NA1_009', ?, 'INVALID', 'Followed Plan', 'N/A', 'Team/Jungle Diff');
                """,
                (MAIN_PUUID,),
            )
            assert False, "Expected IntegrityError on invalid CHECK value"
        except sqlite3.IntegrityError:
            pass

        # Verify clean demo removal
        cleared = clear_demo_data(conn)
        assert cleared["raw_matches_deleted"] == 18
        assert cleared["accounts_deleted"] == 2
        assert len(get_tracked_matches_df(conn)) == 0
