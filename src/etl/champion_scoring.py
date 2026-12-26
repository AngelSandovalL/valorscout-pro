"""Weighted Champion Pool Scoring (Mastery Score, Role-Adjusted Impact, Deserved WR, Quadrants).

Eliminates two common LoL analytics biases:
  1. Small-sample bias: via Empirical Bayes shrinkage on Win Rate, Impact, Top-4%, and Deserved WR.
  2. Team-outcome & cross-role bias: via role-relative Impact deltas and Merit-based Deserved WR.

Output fields are also directly ready for 2D quadrant scatter plots:
  - X-axis: `impact_shrunk` (or `delta_impact` vs role baseline)
  - Y-axis: `bayes_wr` (or `deserved_wr`)
  - Size  : `games`
  - Group : `quadrant` ("Core" | "Underrated" | "Inflated" | "Drop")
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
import math
from typing import Any, Mapping, Sequence

from src.config import BOT_QUEUE_IDS

# Merit credit per match based on Silver game_classification (Option 2: Deserved WR)
MERIT_WEIGHTS: dict[str, float] = {
    "Hard Carried": 1.00,
    "Solid Win": 0.95,
    "Carried by Team": 0.60,
    "Team Gap / Unlucky Loss": 0.65,
    "Close Loss": 0.30,
    "Lane Mistake": 0.05,
    "Tough Loss": 0.00,
}

# Minimum games required before assigning a quadrant (Core/Underrated/Inflated/Drop)
MIN_QUADRANT_GAMES = 10

# Empirical Bayes prior strengths (pseudo-games)
PRIOR_WR_GAMES = 10.0
PRIOR_DESERVED_GAMES = 10.0
PRIOR_IMPACT_GAMES = 10.0
PRIOR_TOP4_GAMES = 10.0
PRIOR_GD14_GAMES = 10.0
PRIOR_STABILITY_GAMES = 10.0
NEUTRAL_IMPACT_PRIOR = 50.0


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _mean(values: Sequence[float | int | None]) -> float | None:
    clean = [float(v) for v in values if v is not None]
    return (sum(clean) / len(clean)) if clean else None


@dataclass
class ChampionScore:
    champion_name: str
    team_position: str
    games: int
    wins: int
    raw_wr: float              # 0..100
    bayes_wr: float            # 0..100 (shrunk toward 50% with m=10)
    deserved_wr: float         # 0..100 (merit-weighted, shrunk toward 50% with m=8)
    wr_luck_gap: float         # raw_wr - deserved_wr (+ = lucky/carried, - = unlucky/closing issue)
    avg_impact: float          # 0..100 raw avg impact_score
    impact_shrunk: float       # 0..100 shrunk toward role baseline (m=5)
    role_avg_impact: float     # Player's own baseline impact_score in this role
    delta_impact: float        # avg_impact - role_avg_impact
    role_rel_score: float      # 0..100 normalized delta_impact (50 = at role baseline)
    top4_pct: float            # 0..100 raw % of games finishing impact_rank <= 4
    top4_shrunk: float         # 0..100 shrunk toward 40% (m=6)
    avg_gd14: float | None
    lane_score: float          # 0..100 laning + non-lane-mistake stability
    mastery_score: float       # 0..100 main composite score (Option 1 + Option 3)
    quadrant: str | None       # "Core" | "Underrated" | "Inflated" | "Drop" | None (< MIN_QUADRANT_GAMES)
    confidence: str            # "High" | "Medium" | "Low"
    avg_kills: float
    avg_deaths: float
    avg_assists: float
    avg_kda: float
    avg_csm: float
    avg_dpm: float
    avg_kp: float              # 0..100
    champion_id: int | None = None
    champion_icon_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _match_merit(row: Mapping[str, Any]) -> float:
    cls = row.get("game_classification")
    if cls in MERIT_WEIGHTS:
        return MERIT_WEIGHTS[cls]
    return 1.0 if int(row.get("win") or 0) == 1 else 0.0


def _confidence_label(games: int) -> str:
    if games >= 20:
        return "High"
    if games >= MIN_QUADRANT_GAMES:
        return "Medium"
    return "Low"


def _classify_quadrant(
    games: int,
    impact_shrunk: float,
    delta_shrunk: float,
    bayes_wr: float,
) -> str | None:
    """Classify into 2x2 matrix: Individual Performance (X) vs Bayesian Win Conversion (Y).

    Champions with fewer than MIN_QUADRANT_GAMES (10) return None rather than being
    prematurely promoted to Core (or other quadrants) on noisy small samples.

    A qualified champion counts as high individual performance if either:
      - Smoothed absolute impact >= 55.0 without lagging far behind role avg (delta_shrunk >= -1.5), OR
      - Outperforms the player's own baseline in that role (delta_shrunk > 0) while staying >= 52.0.
    High WR requires strictly > 50.0% Bayesian WR (more wins than losses).
    """
    if games < MIN_QUADRANT_GAMES:
        return None

    high_perf = (impact_shrunk >= 55.0 and delta_shrunk >= -1.5) or (
        delta_shrunk > 0.0 and impact_shrunk >= 52.0
    )
    high_wr = bayes_wr > 50.0

    if high_perf and high_wr:
        return "Core"
    if high_perf and not high_wr:
        return "Underrated"
    if not high_perf and high_wr:
        return "Inflated"
    return "Drop"


def score_champion_pool(
    match_rows: Sequence[Mapping[str, Any]],
    min_games: int = 1,
) -> list[ChampionScore]:
    """Compute weighted Mastery Score, Deserved WR, Role-Relative Impact & Quadrant for each (champion, role).

    Expected keys per row (matching `fact_match_participants` + `fact_matches` + `fact_lane_timeline`):
      champion_name, team_position, win, kills, deaths, assists, cs_total,
      total_damage_to_champions, game_duration_sec, kill_participation,
      impact_score, impact_rank, game_classification, gold_diff_at_14
    """
    # Defense in depth: exclude Co-op vs. AI matches even if passed directly
    bot_queues = set(BOT_QUEUE_IDS)
    filtered_rows = [
        r for r in match_rows
        if r.get("queue_id") is None or int(r["queue_id"]) not in bot_queues
    ]
    if not filtered_rows:
        return []

    # 1. Compute per-role baselines across the account's full PvP match pool
    role_impacts: dict[str, list[float]] = defaultdict(list)
    for r in filtered_rows:
        pos = str(r.get("team_position") or "UNKNOWN")
        imp = r.get("impact_score")
        if imp is not None:
            role_impacts[pos].append(float(imp))

    role_baseline_impact: dict[str, float] = {
        pos: (sum(vals) / len(vals)) if vals else NEUTRAL_IMPACT_PRIOR
        for pos, vals in role_impacts.items()
    }

    # 2. Group matches by (champion_name, team_position)
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for r in filtered_rows:
        champ = str(r.get("champion_name") or "Unknown")
        pos = str(r.get("team_position") or "UNKNOWN")
        grouped[(champ, pos)].append(r)

    scored: list[ChampionScore] = []
    for (champ, pos), bucket in grouped.items():
        n = len(bucket)
        if n < min_games:
            continue

        wins = sum(int(r.get("win") or 0) for r in bucket)
        raw_wr = 100.0 * wins / n
        bayes_wr = 100.0 * (wins + 0.50 * PRIOR_WR_GAMES) / (n + PRIOR_WR_GAMES)

        # Deserved WR (Option 2)
        merit_sum = sum(_match_merit(r) for r in bucket)
        deserved_wr = 100.0 * (merit_sum + 0.50 * PRIOR_DESERVED_GAMES) / (
            n + PRIOR_DESERVED_GAMES
        )
        wr_luck_gap = raw_wr - deserved_wr

        # Impact & Role-Relative Impact (Option 1 + Option 3)
        # Shrink absolute impact toward neutral lobby 50.0 so 1-game picks never inherit a high role baseline.
        # Shrink role-relative delta separately toward 0.0.
        role_avg_imp = role_baseline_impact.get(pos, NEUTRAL_IMPACT_PRIOR)
        imp_vals = [float(r["impact_score"]) for r in bucket if r.get("impact_score") is not None]
        if imp_vals:
            avg_impact = sum(imp_vals) / len(imp_vals)
            impact_shrunk = (sum(imp_vals) + NEUTRAL_IMPACT_PRIOR * PRIOR_IMPACT_GAMES) / (
                len(imp_vals) + PRIOR_IMPACT_GAMES
            )
            delta_impact = avg_impact - role_avg_imp
            delta_shrunk = (len(imp_vals) * delta_impact) / (len(imp_vals) + PRIOR_IMPACT_GAMES)
        else:
            avg_impact = NEUTRAL_IMPACT_PRIOR
            impact_shrunk = NEUTRAL_IMPACT_PRIOR
            delta_impact = 0.0
            delta_shrunk = 0.0

        # Map delta_shrunk in [-15, +15] -> [0, 100] centered at 50
        role_rel_score = 50.0 + (50.0 / 15.0) * _clamp(delta_shrunk, -15.0, 15.0)

        # Consistency: % of games finishing Top-4 out of 10 players
        ranked_vals = [int(r["impact_rank"]) for r in bucket if r.get("impact_rank") is not None]
        if ranked_vals:
            top4_hits = sum(1 for rk in ranked_vals if rk <= 4)
            top4_pct = 100.0 * top4_hits / len(ranked_vals)
            top4_shrunk = 100.0 * (top4_hits + 0.40 * PRIOR_TOP4_GAMES) / (
                len(ranked_vals) + PRIOR_TOP4_GAMES
            )
        else:
            top4_pct = 40.0
            top4_shrunk = 40.0

        # Laning & Stability (@14m gold diff shrunk toward 0 + avoiding Lane Mistakes)
        gd14_vals = [float(r["gold_diff_at_14"]) for r in bucket if r.get("gold_diff_at_14") is not None]
        if gd14_vals:
            avg_gd14 = sum(gd14_vals) / len(gd14_vals)
            gd14_shrunk = sum(gd14_vals) / (len(gd14_vals) + PRIOR_GD14_GAMES)
            gd14_norm = _clamp(50.0 + (gd14_shrunk / 30.0), 0.0, 100.0)
        else:
            avg_gd14 = None
            gd14_norm = 50.0
        lane_mistakes = sum(
            1 for r in bucket if r.get("game_classification") == "Lane Mistake"
        )
        # Shrink non-lane-mistake stability toward 75%
        non_mistake_hits = n - lane_mistakes
        stability = 100.0 * (non_mistake_hits + 0.75 * PRIOR_STABILITY_GAMES) / (
            n + PRIOR_STABILITY_GAMES
        )
        lane_score = 0.60 * gd14_norm + 0.40 * stability

        # Final Weighted Mastery Score (0..100):
        #   35% Absolute Shrunk Impact + 15% Role-Relative Impact = 50% Individual Impact
        #   20% Bayesian WR + 15% Top-4 Consistency + 15% Laning/Stability
        #   Damped toward 50.0 below MIN_QUADRANT_GAMES so small-sample hot streaks don't outrank proven mains.
        raw_mastery = (
            0.35 * impact_shrunk
            + 0.15 * role_rel_score
            + 0.20 * bayes_wr
            + 0.15 * top4_shrunk
            + 0.15 * lane_score
        )
        sample_confidence = min(1.0, math.sqrt(n / float(MIN_QUADRANT_GAMES)))
        mastery_score = _clamp(
            50.0 + sample_confidence * (raw_mastery - 50.0),
            0.0,
            100.0,
        )

        quadrant = _classify_quadrant(n, impact_shrunk, delta_shrunk, bayes_wr)
        confidence = _confidence_label(n)

        # Standard descriptive stats
        dur_mins = [max(float(r.get("game_duration_sec") or 60.0) / 60.0, 1.0) for r in bucket]
        avg_kills = sum(float(r.get("kills") or 0) for r in bucket) / n
        avg_deaths = sum(float(r.get("deaths") or 0) for r in bucket) / n
        avg_assists = sum(float(r.get("assists") or 0) for r in bucket) / n
        kda_vals = [
            (float(r.get("kills") or 0) + float(r.get("assists") or 0))
            / max(float(r.get("deaths") or 0), 1.0)
            for r in bucket
        ]
        avg_kda = sum(kda_vals) / n
        avg_csm = sum(float(r.get("cs_total") or 0) / dm for r, dm in zip(bucket, dur_mins)) / n
        avg_dpm = (
            sum(float(r.get("total_damage_to_champions") or 0) / dm for r, dm in zip(bucket, dur_mins))
            / n
        )
        kp_vals = [float(r["kill_participation"]) for r in bucket if r.get("kill_participation") is not None]
        avg_kp = (100.0 * sum(kp_vals) / len(kp_vals)) if kp_vals else 0.0
        raw_cid = next((r.get("champion_id") for r in bucket if r.get("champion_id") is not None), None)
        champ_id = int(raw_cid) if raw_cid is not None else None
        champ_icon = next((r.get("champion_icon_url") for r in bucket if r.get("champion_icon_url")), None)

        scored.append(
            ChampionScore(
                champion_name=champ,
                team_position=pos,
                games=n,
                wins=wins,
                raw_wr=round(raw_wr, 1),
                bayes_wr=round(bayes_wr, 1),
                deserved_wr=round(deserved_wr, 1),
                wr_luck_gap=round(wr_luck_gap, 1),
                avg_impact=round(avg_impact, 1),
                impact_shrunk=round(impact_shrunk, 1),
                role_avg_impact=round(role_avg_imp, 1),
                delta_impact=round(delta_impact, 1),
                role_rel_score=round(role_rel_score, 1),
                top4_pct=round(top4_pct, 1),
                top4_shrunk=round(top4_shrunk, 1),
                avg_gd14=round(avg_gd14, 0) if avg_gd14 is not None else None,
                lane_score=round(lane_score, 1),
                mastery_score=round(mastery_score, 1),
                quadrant=quadrant,
                confidence=confidence,
                avg_kills=round(avg_kills, 1),
                avg_deaths=round(avg_deaths, 1),
                avg_assists=round(avg_assists, 1),
                avg_kda=round(avg_kda, 2),
                avg_csm=round(avg_csm, 1),
                avg_dpm=round(avg_dpm, 0),
                avg_kp=round(avg_kp, 0),
                champion_id=champ_id,
                champion_icon_url=champ_icon,
            )
        )

    scored.sort(key=lambda s: (s.mastery_score, s.games), reverse=True)
    return scored
