"""Pydantic request/response schemas for the FastAPI REST backend."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class ApiKeyUpdateRequest(BaseModel):
    api_key: str = Field(..., min_length=5, description="Riot Developer API key (RGAPI-...)")
    save_to_env: bool = Field(default=True, description="Persist key to local .env file")


class AddAccountRequest(BaseModel):
    game_name: str = Field(..., min_length=1)
    tag_line: str = Field(..., min_length=1)
    platform_region: str = Field(..., min_length=2)
    account_label: str | None = None
    api_key: str | None = None


class ToggleAccountRequest(BaseModel):
    is_active: bool


class RefreshRequest(BaseModel):
    count_per_queue: int = Field(default=20, ge=1, le=200)
    queue_id: int | None = Field(default=None, description="Optional single queue filter (e.g. 420, 440, 400, 490, 450); omit for all queues.")
    api_key: str | None = None
    sync_ddragon: bool = False


class MatchupGuideUpsertRequest(BaseModel):
    my_champion_id: int
    my_role: Literal["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
    enemy_champion_id: int
    difficulty_tier: Literal["Easy", "Medium", "Hard"] = "Medium"
    enemy_key_cooldowns: str | None = ""
    recommended_keystone_id: int | None = None
    recommended_secondary_tree: str | None = ""
    recommended_summoners: str | None = ""
    recommended_starting_item: str | None = ""
    early_game_plan: str | None = ""
    mid_game_plan: str | None = ""
    late_game_plan: str | None = ""
    core_build_notes: str | None = ""
    situational_items_notes: str | None = ""


class MatchReviewUpsertRequest(BaseModel):
    match_id: str
    puuid: str
    laning_outcome: Literal["Won Hard", "Slight Lead", "Even", "Slight Behind", "Lost Hard"]
    trading_execution: Literal[
        "Followed Plan",
        "Misused Key Cooldown",
        "Got Out-Sustained/Poked",
        "Ganked/Camped",
    ]
    roaming_impact: Literal[
        "Great Roams",
        "Roamed & Lost Waves/Plates",
        "Stayed in Lane Too Long",
        "N/A",
    ]
    biggest_reason: Literal[
        "My Lane/Roam Snowball",
        "My Macro/Positioning Mistake",
        "Team/Jungle Diff",
        "Bad Build/Runes",
    ]
    match_note: str = ""
    append_to_guide: bool = False
    champion_id: int | None = None
    team_position: str | None = None
    opponent_champion_id: int | None = None
