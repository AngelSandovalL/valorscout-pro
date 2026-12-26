"""Unit tests for weighted Champion Pool Scoring (Mastery Score, Deserved WR, Quadrants)."""

from __future__ import annotations

from src.etl.champion_scoring import score_champion_pool


def _make_match(
    champ: str,
    role: str,
    win: int,
    impact: float,
    rank: int,
    cls: str,
    gd14: int = 0,
    queue_id: int = 420,
) -> dict:
    return {
        "champion_name": champ,
        "team_position": role,
        "queue_id": queue_id,
        "win": win,
        "kills": 6 if role != "UTILITY" else 2,
        "deaths": 4,
        "assists": 8 if role != "UTILITY" else 16,
        "cs_total": 200 if role != "UTILITY" else 40,
        "total_damage_to_champions": 22000 if role != "UTILITY" else 9000,
        "game_duration_sec": 1800,
        "kill_participation": 0.55,
        "impact_score": impact,
        "impact_rank": rank,
        "game_classification": cls,
        "gold_diff_at_14": gd14,
    }


def test_small_sample_shrinkage_prevents_fluke_top_rank() -> None:
    rows = []
    # Proven Core pick: 25 games, 64% WR, 68 impact, +400g@14
    for i in range(25):
        w = 1 if i < 16 else 0
        rows.append(
            _make_match(
                "Nautilus",
                "UTILITY",
                win=w,
                impact=68.0,
                rank=2 if w else 4,
                cls="Hard Carried" if w else "Team Gap / Unlucky Loss",
                gd14=400,
            )
        )
    # 4-game PvP hot streak: 100% WR, 88 impact, +2500 gd14 -> must not outrank 25g main or become Core
    for _ in range(4):
        rows.append(
            _make_match(
                "Mel",
                "MIDDLE",
                win=1,
                impact=88.0,
                rank=1,
                cls="Hard Carried",
                gd14=2500,
            )
        )
    # 2-game fluke: 100% WR, mediocre 52 impact
    for _ in range(2):
        rows.append(
            _make_match(
                "Braum",
                "UTILITY",
                win=1,
                impact=52.0,
                rank=5,
                cls="Carried by Team",
                gd14=0,
            )
        )

    scores = {s.champion_name: s for s in score_champion_pool(rows, min_games=1)}
    assert scores["Nautilus"].mastery_score > scores["Mel"].mastery_score
    assert scores["Nautilus"].mastery_score > scores["Braum"].mastery_score
    assert scores["Braum"].bayes_wr < 60.0  # shrunk heavily from 100%
    assert scores["Nautilus"].quadrant == "Core"
    assert scores["Mel"].quadrant is None
    assert scores["Braum"].quadrant is None
    assert scores["Nautilus"].confidence == "High"
    assert scores["Mel"].confidence == "Low"
    assert scores["Braum"].confidence == "Low"


def test_bot_queues_excluded_and_exact_50_wr_not_core() -> None:
    rows = []
    # 4 Co-op vs AI games on Talon must be ignored completely
    for _ in range(4):
        rows.append(
            _make_match(
                "Talon",
                "MIDDLE",
                win=1,
                impact=95.0,
                rank=1,
                cls="Hard Carried",
                gd14=5500,
                queue_id=870,
            )
        )
    # 10 games at exactly 50% WR (5W-5L) with high impact -> Underrated, not Core (requires WR > 50%)
    for i in range(10):
        w = 1 if i < 5 else 0
        rows.append(
            _make_match(
                "Rakan",
                "UTILITY",
                win=w,
                impact=66.0,
                rank=2,
                cls="Solid Win" if w else "Team Gap / Unlucky Loss",
                gd14=100,
            )
        )

    scores = {s.champion_name: s for s in score_champion_pool(rows, min_games=1)}
    assert "Talon" not in scores
    assert scores["Rakan"].bayes_wr == 50.0
    assert scores["Rakan"].quadrant == "Underrated"


def test_high_impact_otp_beats_carried_high_wr_pick_and_quadrants_match() -> None:
    rows = []
    # Core: High impact + strictly >50% WR (>=10g)
    for i in range(20):
        w = 1 if i < 11 else 0
        rows.append(
            _make_match(
                "Quinn",
                "TOP",
                win=w,
                impact=64.0,
                rank=2 if w else 3,
                cls="Hard Carried" if w else "Team Gap / Unlucky Loss",
                gd14=800,
            )
        )
    # Underrated: High impact + unlucky 40% WR (lots of Team Gap losses)
    for i in range(20):
        w = 1 if i < 8 else 0
        rows.append(
            _make_match(
                "Rakan",
                "UTILITY",
                win=w,
                impact=63.0,
                rank=2 if w else 3,
                cls="Solid Win" if w else "Team Gap / Unlucky Loss",
                gd14=150,
            )
        )
    # Inflated: Low impact + lucky 65% WR (Carried by Team)
    for i in range(20):
        w = 1 if i < 13 else 0
        rows.append(
            _make_match(
                "Locke",
                "MIDDLE",
                win=w,
                impact=36.0,
                rank=8,
                cls="Carried by Team" if w else "Lane Mistake",
                gd14=-400,
            )
        )
    # Drop: Low impact + low WR
    for i in range(15):
        w = 1 if i < 4 else 0
        rows.append(
            _make_match(
                "Master Yi",
                "JUNGLE",
                win=w,
                impact=35.0,
                rank=9,
                cls="Solid Win" if w else "Tough Loss",
                gd14=-600,
            )
        )

    scores = {s.champion_name: s for s in score_champion_pool(rows, min_games=10)}

    assert scores["Quinn"].quadrant == "Core"
    assert scores["Rakan"].quadrant == "Underrated"
    assert scores["Locke"].quadrant == "Inflated"
    assert scores["Master Yi"].quadrant == "Drop"

    # Rakan (high impact, unlucky losses) must outscore Locke (carried 65% WR)
    assert scores["Rakan"].mastery_score > scores["Locke"].mastery_score
    assert scores["Rakan"].deserved_wr > scores["Rakan"].raw_wr
    assert scores["Locke"].wr_luck_gap > 0
