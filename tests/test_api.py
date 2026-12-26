"""Integration tests for the FastAPI REST API endpoints."""

from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from src.api.server import create_app
from src.scripts.seed_demo import MAIN_PUUID, SMURF_PUUID, seed_demo


def test_fastapi_endpoints_end_to_end(tmp_path: Path):
    db_path = tmp_path / "api_test.db"
    seed_demo(db_path)

    app = create_app(db_path=db_path)
    client = TestClient(app)

    # Health & Meta
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["stats"]["tracked_matches"] == 18

    meta = client.get("/api/meta")
    assert meta.status_code == 200
    assert len(meta.json()["champions"]) >= 10

    # Tab 1: Matchup detail & Guide upsert
    matchup = client.get(
        "/api/matchup",
        params={"my_champion_id": 133, "my_role": "TOP", "enemy_champion_id": 122, "queue_ids": "420,440"},
    )
    assert matchup.status_code == 200
    m_data = matchup.json()
    assert m_data["stats"]["games_played"] == 3
    assert m_data["guide"]["difficulty_tier"] == "Easy"
    assert len(m_data["history"][0]["items"]) > 0
    assert len(m_data["resolved_assets"]["summoners"]) >= 2
    assert len(m_data["resolved_assets"]["starting_items"]) >= 1
    assert len(m_data["resolved_assets"]["core_items"]) >= 3

    upsert = client.put(
        "/api/matchup/guide",
        json={
            "my_champion_id": 133,
            "my_role": "TOP",
            "enemy_champion_id": 122,
            "difficulty_tier": "Easy",
            "enemy_key_cooldowns": "Respect Darius E 24s CD",
            "early_game_plan": "Crash wave 3 and hold E.",
        },
    )
    assert upsert.status_code == 200
    assert upsert.json()["guide"]["early_game_plan"] == "Crash wave 3 and hold E."

    # Tab 2: Pending reviews + Scoreboard + Submit review
    reviews = client.get("/api/reviews", params={"status": "pending"})
    assert reviews.status_code == 200
    assert reviews.json()["pending_count"] == 6
    first = reviews.json()["matches"][0]

    sb = client.get(f"/api/matches/{first['match_id']}/scoreboard")
    assert sb.status_code == 200
    assert len(sb.json()["participants"]) == 10

    # Match History list + Forensic Detail
    hist = client.get("/api/matches", params={"limit": 10, "offset": 0})
    assert hist.status_code == 200
    h_data = hist.json()
    assert h_data["total"] == 18
    assert len(h_data["matches"]) == 10
    assert h_data["has_more"] is True
    assert h_data["summary"]["games"] == 18
    assert len(h_data["matches"][0]["items"]) > 0

    hist_wins = client.get("/api/matches", params={"result": "WIN"})
    assert hist_wins.status_code == 200
    assert all(m["win"] == 1 for m in hist_wins.json()["matches"])

    hist_search = client.get("/api/matches", params={"search": "Darius"})
    assert hist_search.status_code == 200
    assert hist_search.json()["total"] >= 1

    detail = client.get(
        f"/api/matches/{first['match_id']}/detail",
        params={"puuid": first["puuid"]},
    )
    assert detail.status_code == 200
    d_data = detail.json()
    assert d_data["match"]["match_id"] == first["match_id"]
    assert len(d_data["participants"]) == 10
    assert len(d_data["teams"]) == 2
    assert any(p["is_current_player"] for p in d_data["participants"])
    assert "player_highlights" in d_data
    assert "gold_timeline" in d_data
    assert "build_timeline" in d_data
    assert "events_timeline" in d_data

    missing = client.get("/api/matches/NON_EXISTENT_MATCH/detail")
    assert missing.status_code == 404

    submit = client.post(
        "/api/reviews",
        json={
            "match_id": first["match_id"],
            "puuid": first["puuid"],
            "laning_outcome": "Won Hard",
            "trading_execution": "Followed Plan",
            "roaming_impact": "Great Roams",
            "biggest_reason": "My Lane/Roam Snowball",
            "match_note": "Saved via FastAPI test!",
            "append_to_guide": True,
            "champion_id": first["champion_id"],
            "team_position": first["team_position"],
            "opponent_champion_id": first["opponent_champion_id"],
        },
    )
    assert submit.status_code == 200
    assert submit.json()["saved"] is True
    assert submit.json()["stats"]["pending_reviews"] == 5

    # Tab 3: Analytics (both ranked-only and ALL queues)
    analytics = client.get("/api/analytics", params={"queue_ids": "420,440"})
    assert analytics.status_code == 200
    a_data = analytics.json()
    assert a_data["kpis"]["games"] == 18
    assert len(a_data["champion_breakdown"]) >= 3
    assert len(a_data["champion_matrix"]) >= 3
    assert a_data["champion_breakdown"][0]["mastery_score"] is not None
    assert a_data["champion_matrix"][0]["quadrant"] in {"Core", "Underrated", "Inflated", "Drop"}
    assert 0.0 <= a_data["champion_matrix"][0]["deserved_wr"] <= 100.0
    assert len(a_data["latest_ranks"]) >= 2

    analytics_all = client.get("/api/analytics", params={"queue_ids": "ALL"})
    assert analytics_all.status_code == 200
    assert analytics_all.json()["kpis"]["games"] == 18

    # Verify Co-op vs. AI (bot queue 870) is excluded from vw_tracked_matches & all queues
    from src.db.init_db import get_connection
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO raw_matches (match_id, routing_region, payload_json) VALUES (?, ?, ?);",
            ("DEMO_BOT_870", "americas", "{}"),
        )
        conn.execute(
            """
            INSERT INTO fact_matches (
                match_id, queue_id, game_version, patch, game_creation_ts, game_duration_sec, is_remake
            ) VALUES (?, 870, '16.24', '16.24', 1730000000000, 780, 0);
            """,
            ("DEMO_BOT_870",),
        )
        conn.execute(
            """
            INSERT INTO fact_match_participants (
                match_id, puuid, participant_id, is_tracked_account, team_id, champion_id, team_position,
                win, kills, deaths, assists, cs_total, gold_earned, total_damage_to_champions,
                damage_to_objectives, damage_to_turrets, vision_score, control_wards_bought,
                kill_participation, impact_score, impact_rank, game_classification
            ) VALUES (?, ?, 1, 1, 100, 133, 'MIDDLE', 1, 20, 0, 2, 110, 14000, 35000, 8000, 6000, 5, 0, 0.7, 98.0, 1, 'Hard Carried');
            """,
            ("DEMO_BOT_870", MAIN_PUUID),
        )
        conn.commit()
    assert client.get("/api/analytics", params={"queue_ids": "ALL"}).json()["kpis"]["games"] == 18
    assert client.get("/api/matches", params={"queue_ids": "ALL"}).json()["total"] == 18

    # Tab 4: Champion Performance Diagnostics
    champ_lab = client.get(
        "/api/champion-analytics",
        params={"champion_id": 133, "role": "TOP", "queue_ids": "420,440"},
    )
    assert champ_lab.status_code == 200
    c_data = champ_lab.json()
    assert c_data["summary"]["games"] == 10
    assert len(c_data["radar"]) == 6
    assert len(c_data["win_vs_loss"]) == 10
    assert len(c_data["game_length_buckets"]) == 3
    assert len(c_data["strengths"]) >= 1
    assert len(c_data["matchups"]) >= 4

    # Account filtering across Champion Lab, Review Queue, and Climb Analytics
    champ_smurf = client.get(
        "/api/champion-analytics",
        params={"champion_id": 133, "role": "TOP", "queue_ids": "420,440", "puuids": SMURF_PUUID},
    )
    assert champ_smurf.status_code == 200
    assert champ_smurf.json()["summary"]["games"] == 0

    reviews_main = client.get("/api/reviews", params={"status": "pending", "puuids": MAIN_PUUID})
    reviews_smurf = client.get("/api/reviews", params={"status": "pending", "puuids": SMURF_PUUID})
    assert reviews_main.status_code == 200 and reviews_smurf.status_code == 200
    assert reviews_main.json()["pending_count"] + reviews_smurf.json()["pending_count"] == 5

    # Dismiss remaining pending backlog without polluting gold_match_reviews
    dismiss_res = client.post("/api/reviews/dismiss-pending")
    assert dismiss_res.status_code == 200
    assert dismiss_res.json()["dismissed"] == 5
    assert dismiss_res.json()["stats"]["pending_reviews"] == 0

    # Deactivate an account -> hides its matches & ranks; Reactivate -> restores them
    deact = client.patch(f"/api/accounts/{SMURF_PUUID}", json={"is_active": False})
    assert deact.status_code == 200
    assert client.get("/api/analytics", params={"queue_ids": "420,440"}).json()["kpis"]["games"] == 10
    assert len(client.get("/api/analytics", params={"queue_ids": "420,440"}).json()["latest_ranks"]) == 2

    react = client.patch(f"/api/accounts/{SMURF_PUUID}", json={"is_active": True})
    assert react.status_code == 200
    assert client.get("/api/analytics", params={"queue_ids": "420,440"}).json()["kpis"]["games"] == 18

    # Delete an account -> removes account & its exclusive matches
    deleted = client.delete(f"/api/accounts/{SMURF_PUUID}")
    assert deleted.status_code == 200
    assert deleted.json()["accounts_deleted"] == 1
    assert deleted.json()["orphan_matches_deleted"] == 8
    assert client.get("/api/analytics", params={"queue_ids": "420,440"}).json()["kpis"]["games"] == 10
