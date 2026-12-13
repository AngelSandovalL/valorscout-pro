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
) -> dict:
    return {
        "champion_name": champ,
        "team_position": role,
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
    assert scores["Nautilus"].mastery_score > scores["Braum"].mastery_score
    assert scores["Braum"].bayes_wr < 60.0  # shrunk heavily from 100%
    assert scores["Nautilus"].confidence == "Alta"
    assert scores["Braum"].confidence == "Baja"


def test_high_impact_otp_beats_carried_high_wr_pick_and_quadrants_match() -> None:
    rows = []
    # Core: High impact + positive WR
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
    # Infravalorado: High impact + unlucky 40% WR (lots of Team Gap losses)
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
    # Inflado: Low impact + lucky 65% WR (Carried by Team)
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
    # Cortar: Low impact + low WR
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

    scores = {s.champion_name: s for s in score_champion_pool(rows, min_games=5)}

    assert scores["Quinn"].quadrant == "Core"
    assert scores["Rakan"].quadrant == "Infravalorado"
    assert scores["Locke"].quadrant == "Inflado"
    assert scores["Master Yi"].quadrant == "Cortar"

    # Rakan (high impact, unlucky losses) must outscore Locke (carried 65% WR)
    assert scores["Rakan"].mastery_score > scores["Locke"].mastery_score
    assert scores["Rakan"].deserved_wr > scores["Rakan"].raw_wr
    assert scores["Locke"].wr_luck_gap > 0
