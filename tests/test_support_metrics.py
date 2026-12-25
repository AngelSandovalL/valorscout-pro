"""Unit tests for Support (UTILITY) roam detection in silver_transform."""

from __future__ import annotations

from src.etl.silver_transform import _is_in_assigned_lane, _parse_timeline


def test_utility_uses_bottom_home_lane_bounds() -> None:
    # Inside bot lane
    assert _is_in_assigned_lane("UTILITY", 12500, 2200) is True
    assert _is_in_assigned_lane("UTILITY", 13200, 3500) is True
    # Outside bot lane (mid lane, river/voidgrubs, top lane)
    assert _is_in_assigned_lane("UTILITY", 7400, 7400) is False
    assert _is_in_assigned_lane("UTILITY", 4900, 10400) is False
    assert _is_in_assigned_lane("UTILITY", 2200, 12500) is False
    # Junglers remain exempt
    assert _is_in_assigned_lane("JUNGLE", 7400, 7400) is True


def test_parse_timeline_counts_utility_roam_kills_and_assists() -> None:
    participants_by_pid = {
        2: {"participant_id": 2, "puuid": "jg-puuid", "team_id": 100, "team_position": "JUNGLE", "opponent_puuid": "opp-jg"},
        4: {"participant_id": 4, "puuid": "adc-puuid", "team_id": 100, "team_position": "BOTTOM", "opponent_puuid": "opp-adc"},
        5: {"participant_id": 5, "puuid": "sup-puuid", "team_id": 100, "team_position": "UTILITY", "opponent_puuid": "opp-sup"},
        8: {"participant_id": 8, "puuid": "enemy-mid", "team_id": 200, "team_position": "MIDDLE", "opponent_puuid": None},
    }
    timeline_payload = {
        "info": {
            "frames": [
                {
                    "events": [
                        # 1) 6:00 bot-lane kill (inside BOTTOM/UTILITY bounds) -> NOT a roam
                        {
                            "type": "CHAMPION_KILL",
                            "timestamp": 360_000,
                            "killerId": 4,
                            "victimId": 8,
                            "assistingParticipantIds": [5],
                            "position": {"x": 12400, "y": 2100},
                        },
                        # 2) 8:30 mid-lane gank assist by Support -> COUNTS as roam_assists
                        {
                            "type": "CHAMPION_KILL",
                            "timestamp": 510_000,
                            "killerId": 2,
                            "victimId": 8,
                            "assistingParticipantIds": [5],
                            "position": {"x": 7400, "y": 7400},
                        },
                        # 3) 12:00 Voidgrubs/top-river kill by Support -> COUNTS as roam_kills
                        {
                            "type": "CHAMPION_KILL",
                            "timestamp": 720_000,
                            "killerId": 5,
                            "victimId": 8,
                            "assistingParticipantIds": [2],
                            "position": {"x": 4900, "y": 10400},
                        },
                        # 4) 15:00 kill inside enemy fountain -> base excluded, NOT a roam
                        {
                            "type": "CHAMPION_KILL",
                            "timestamp": 900_000,
                            "killerId": 5,
                            "victimId": 8,
                            "assistingParticipantIds": [],
                            "position": {"x": 14000, "y": 14000},
                        },
                        # 5) 22:00 kill outside 4:00-20:00 roam window -> NOT a roam
                        {
                            "type": "CHAMPION_KILL",
                            "timestamp": 1_320_000,
                            "killerId": 5,
                            "victimId": 8,
                            "assistingParticipantIds": [],
                            "position": {"x": 7400, "y": 7400},
                        },
                    ]
                }
            ]
        }
    }

    metrics, _ = _parse_timeline(timeline_payload, participants_by_pid)
    assert metrics["sup-puuid"]["roam_kills"] == 1
    assert metrics["sup-puuid"]["roam_assists"] == 1
    # Jungler remains 0 (exempt)
    assert metrics["jg-puuid"]["roam_kills"] == 0
    assert metrics["jg-puuid"]["roam_assists"] == 0
