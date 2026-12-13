"""Module 3: Team Ponderated Qualification (10-player Impact Score 0-100 & Game Classification)."""

from __future__ import annotations

from typing import Any


# Role-specific weights summing to 1.00
ROLE_WEIGHTS: dict[str, dict[str, float]] = {
    "TOP": {
        "kda": 0.22,
        "dpm": 0.22,
        "lane14": 0.20,
        "kp": 0.14,
        "obj": 0.14,
        "vision": 0.08,
    },
    "MIDDLE": {
        "kda": 0.23,
        "dpm": 0.23,
        "lane14": 0.18,
        "kp": 0.16,
        "obj": 0.12,
        "vision": 0.08,
    },
    "BOTTOM": {
        "kda": 0.23,
        "dpm": 0.26,
        "lane14": 0.17,
        "kp": 0.16,
        "obj": 0.12,
        "vision": 0.06,
    },
    "JUNGLE": {
        "kda": 0.20,
        "dpm": 0.16,
        "lane14": 0.14,
        "kp": 0.22,
        "obj": 0.18,
        "vision": 0.10,
    },
    "UTILITY": {
        "kda": 0.22,
        "dpm": 0.08,
        "lane14": 0.10,
        "kp": 0.26,
        "obj": 0.08,
        "vision": 0.26,
    },
}
DEFAULT_WEIGHTS = ROLE_WEIGHTS["MIDDLE"]


def _minmax_normalize(values: list[float]) -> list[float]:
    """Scale a list of raw metrics into [0.0, 1.0] safely."""
    if not values:
        return []
    lo = min(values)
    hi = max(values)
    if hi - lo <= 1e-9:
        return [0.5 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def _classify_game(
    win: int,
    score: float,
    rank: int,
    team_avg_score: float,
    gold_diff_at_14: int | None,
) -> str:
    """Assign a human-readable match classification from Impact Score + lane outcome."""
    if win == 1:
        if rank <= 2 or score >= 75.0:
            return "Hard Carried"
        if rank <= 5 or score >= 52.0:
            return "Solid Win"
        return "Carried by Team"

    # Loss classifications
    if rank <= 3 or (score >= team_avg_score + 8.0 and score >= 55.0):
        return "Team Gap / Unlucky Loss"
    if gold_diff_at_14 is not None and gold_diff_at_14 <= -800:
        return "Lane Mistake"
    if rank >= 8:
        return "Tough Loss"
    return "Close Loss"


def compute_match_impact_scores(
    participants: list[dict[str, Any]],
    timeline_by_puuid: dict[str, dict[str, Any]],
    game_duration_sec: int,
) -> dict[str, dict[str, Any]]:
    """Compute impact_score (0-100), impact_rank (1-10), and classification for all 10 players.

    Returns mapping: puuid -> {impact_score, impact_rank, game_classification}.
    """
    if not participants:
        return {}

    duration_min = max(game_duration_sec / 60.0, 1.0)

    raw_kda: list[float] = []
    raw_dpm: list[float] = []
    raw_lane14: list[float] = []
    raw_kp: list[float] = []
    raw_obj: list[float] = []
    raw_vision: list[float] = []

    for p in participants:
        puuid = p["puuid"]
        tl = timeline_by_puuid.get(puuid, {})

        kda = (p["kills"] + p["assists"]) / max(p["deaths"], 1)
        # Cap extreme deathless KDA outliers so one 10/0 game doesn't flatten everyone else
        raw_kda.append(min(kda, 12.0))
        raw_dpm.append(p["total_damage_to_champions"] / duration_min)

        gd14 = tl.get("gold_diff_at_14")
        csd14 = tl.get("cs_diff_at_14")
        if gd14 is not None:
            lane_val = float(gd14) + float(csd14 or 0) * 18.0
        else:
            lane_val = 0.0
        raw_lane14.append(lane_val)

        raw_kp.append(float(p.get("kill_participation") or 0.0))
        raw_obj.append(
            (p["damage_to_objectives"] + p["damage_to_turrets"] * 1.4) / duration_min
        )
        raw_vision.append(p["vision_score"] / duration_min)

    n_kda = _minmax_normalize(raw_kda)
    n_dpm = _minmax_normalize(raw_dpm)
    n_lane14 = _minmax_normalize(raw_lane14)
    n_kp = _minmax_normalize(raw_kp)
    n_obj = _minmax_normalize(raw_obj)
    n_vision = _minmax_normalize(raw_vision)

    scored: list[dict[str, Any]] = []
    for idx, p in enumerate(participants):
        role = p.get("team_position", "UNKNOWN")
        w = ROLE_WEIGHTS.get(role, DEFAULT_WEIGHTS)
        composite = (
            w["kda"] * n_kda[idx]
            + w["dpm"] * n_dpm[idx]
            + w["lane14"] * n_lane14[idx]
            + w["kp"] * n_kp[idx]
            + w["obj"] * n_obj[idx]
            + w["vision"] * n_vision[idx]
        )
        # Map [0, 1] -> [10, 98] for intuitive 0-100 grading
        score = round(min(99.0, max(5.0, 10.0 + composite * 88.0)), 1)
        scored.append(
            {
                "puuid": p["puuid"],
                "team_id": p["team_id"],
                "win": p["win"],
                "impact_score": score,
                "gold_diff_at_14": timeline_by_puuid.get(p["puuid"], {}).get("gold_diff_at_14"),
            }
        )

    # Rank 1..10 descending by impact_score
    scored_sorted = sorted(scored, key=lambda x: x["impact_score"], reverse=True)
    rank_by_puuid = {
        row["puuid"]: rank_idx for rank_idx, row in enumerate(scored_sorted, start=1)
    }

    # Team average score (for detecting Team Gap / Unlucky Loss)
    team_scores: dict[int, list[float]] = {100: [], 200: []}
    for row in scored:
        team_scores.setdefault(row["team_id"], []).append(row["impact_score"])
    team_avg = {
        tid: (sum(vals) / len(vals) if vals else 50.0)
        for tid, vals in team_scores.items()
    }

    results: dict[str, dict[str, Any]] = {}
    for row in scored:
        puuid = row["puuid"]
        rank = rank_by_puuid[puuid]
        classification = _classify_game(
            win=row["win"],
            score=row["impact_score"],
            rank=rank,
            team_avg_score=team_avg.get(row["team_id"], 50.0),
            gold_diff_at_14=row["gold_diff_at_14"],
        )
        results[puuid] = {
            "impact_score": row["impact_score"],
            "impact_rank": rank,
            "game_classification": classification,
        }

    return results
