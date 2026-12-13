"""End-to-end Refresh Pipeline orchestrator (Data Dragon -> League-V4 -> Bronze -> Silver)."""

from __future__ import annotations

import sqlite3
from typing import Any

from src.config import TRACKED_QUEUE_IDS, get_riot_api_key
from src.db.repository import list_accounts
from src.etl.bronze_ingest import (
    ingest_bronze_matches,
    ingest_rank_snapshots,
    sync_static_data,
)
from src.etl.riot_client import RiotAPIClient
from src.etl.silver_transform import transform_pending_matches


def run_refresh_pipeline(
    conn: sqlite3.Connection,
    api_key: str | None = None,
    count_per_queue: int = 20,
    queue_ids: tuple[int, ...] | None = None,
    sync_ddragon: bool = False,
    reprocess_silver: bool = False,
    on_progress=None,
    on_rate_limit=None,
) -> dict[str, Any]:
    """Run the full Medallion refresh across all active accounts."""
    summary: dict[str, Any] = {
        "static_sync": None,
        "rank_snapshots": None,
        "bronze": None,
        "silver": None,
        "errors": [],
    }

    # Ensure Data Dragon static data exists (auto-sync if dim_champions is empty)
    champ_count = conn.execute("SELECT COUNT(*) FROM dim_champions;").fetchone()[0]
    if sync_ddragon or champ_count == 0:
        summary["static_sync"] = sync_static_data(conn)

    accounts = list_accounts(conn, active_only=True)
    real_accounts = [a for a in accounts if not a["puuid"].startswith("DEMO_")]

    if not real_accounts:
        summary["errors"].append(
            "No active Riot accounts found. Add your Riot ID (GameName#TAG) in the sidebar first."
        )
        return summary

    key = get_riot_api_key(api_key)
    riot_client = RiotAPIClient(api_key=key, on_rate_limit=on_rate_limit)

    summary["rank_snapshots"] = ingest_rank_snapshots(
        conn, riot_client, accounts=real_accounts
    )
    bronze_res = ingest_bronze_matches(
        conn,
        riot_client,
        count_per_queue=count_per_queue,
        queue_ids=queue_ids,
        accounts=real_accounts,
        on_progress=on_progress,
    )
    summary["bronze"] = bronze_res
    summary["errors"].extend(bronze_res.get("errors", []))

    summary["silver"] = transform_pending_matches(conn, reprocess_all=reprocess_silver)
    return summary
