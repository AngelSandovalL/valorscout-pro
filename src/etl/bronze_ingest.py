"""Module 2: Static Data Dragon sync, Account sync, Bronze Match/Timeline & Rank ingestion."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from src.config import (
    PLATFORM_TO_ROUTING,
    TRACKED_QUEUE_IDS,
    compute_absolute_lp,
)
from src.db.repository import list_accounts, upsert_account
from src.etl.riot_client import DataDragonClient, RiotAPIClient, RiotAPIError


def sync_static_data(
    conn: sqlite3.Connection,
    ddragon: DataDragonClient | None = None,
) -> dict[str, Any]:
    """Fetch champions, items, and runes from Riot Data Dragon into Silver dim tables."""
    client = ddragon or DataDragonClient()
    version = client.get_latest_version()

    champions = client.get_champions(version)
    champ_rows = []
    for champ_key, info in champions.items():
        champ_id = int(info["key"])
        img_file = info.get("image", {}).get("full", f"{champ_key}.png")
        icon_url = f"{client.BASE_URL}/cdn/{version}/img/champion/{img_file}"
        champ_rows.append(
            (champ_id, champ_key, info["name"], info.get("title", ""), icon_url, version)
        )

    conn.executemany(
        """
        INSERT INTO dim_champions (
            champion_id, champion_key, name, title, icon_url, ddragon_version, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(champion_id) DO UPDATE SET
            champion_key = excluded.champion_key,
            name = excluded.name,
            title = excluded.title,
            icon_url = excluded.icon_url,
            ddragon_version = excluded.ddragon_version,
            updated_at = CURRENT_TIMESTAMP;
        """,
        champ_rows,
    )

    items = client.get_items(version)
    item_rows = []
    for item_id_str, info in items.items():
        item_id = int(item_id_str)
        img_file = info.get("image", {}).get("full", f"{item_id}.png")
        icon_url = f"{client.BASE_URL}/cdn/{version}/img/item/{img_file}"
        gold_total = int(info.get("gold", {}).get("total", 0))
        item_rows.append((item_id, info.get("name", f"Item {item_id}"), gold_total, icon_url, version))

    conn.executemany(
        """
        INSERT INTO dim_items (item_id, name, gold_total, icon_url, ddragon_version, updated_at)
        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(item_id) DO UPDATE SET
            name = excluded.name,
            gold_total = excluded.gold_total,
            icon_url = excluded.icon_url,
            ddragon_version = excluded.ddragon_version,
            updated_at = CURRENT_TIMESTAMP;
        """,
        item_rows,
    )

    rune_trees = client.get_runes(version)
    rune_rows = []
    for tree in rune_trees:
        tree_id = int(tree["id"])
        tree_name = tree["name"]
        for slot_idx, slot in enumerate(tree.get("slots", [])):
            is_keystone = 1 if slot_idx == 0 else 0
            for rune in slot.get("runes", []):
                icon_path = rune.get("icon", "")
                icon_url = f"{client.BASE_URL}/cdn/img/{icon_path}" if icon_path else None
                rune_rows.append(
                    (
                        int(rune["id"]),
                        tree_id,
                        tree_name,
                        rune["name"],
                        is_keystone,
                        icon_url,
                        version,
                    )
                )

    conn.executemany(
        """
        INSERT INTO dim_runes (
            rune_id, tree_id, tree_name, name, is_keystone, icon_url, ddragon_version, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(rune_id) DO UPDATE SET
            tree_id = excluded.tree_id,
            tree_name = excluded.tree_name,
            name = excluded.name,
            is_keystone = excluded.is_keystone,
            icon_url = excluded.icon_url,
            ddragon_version = excluded.ddragon_version,
            updated_at = CURRENT_TIMESTAMP;
        """,
        rune_rows,
    )
    conn.commit()

    return {
        "version": version,
        "champions": len(champ_rows),
        "items": len(item_rows),
        "runes": len(rune_rows),
    }


def register_account_from_riot_id(
    conn: sqlite3.Connection,
    riot_client: RiotAPIClient,
    game_name: str,
    tag_line: str,
    platform_region: str,
    account_label: str | None = None,
) -> dict[str, Any]:
    """Resolve a Riot ID (GameName#TAG) into a permanent PUUID and store it in accounts."""
    platform = platform_region.upper().strip()
    if platform not in PLATFORM_TO_ROUTING:
        raise ValueError(f"Unsupported platform region: {platform}")
    routing = PLATFORM_TO_ROUTING[platform]

    data = riot_client.get_account_by_riot_id(routing, game_name, tag_line)
    puuid = data["puuid"]
    resolved_name = data.get("gameName", game_name)
    resolved_tag = data.get("tagLine", tag_line)

    upsert_account(
        conn,
        puuid=puuid,
        game_name=resolved_name,
        tag_line=resolved_tag,
        platform_region=platform,
        routing_region=routing,
        account_label=account_label,
        is_active=1,
    )
    return {
        "puuid": puuid,
        "game_name": resolved_name,
        "tag_line": resolved_tag,
        "platform_region": platform,
        "routing_region": routing,
        "account_label": account_label,
    }


def ingest_rank_snapshots(
    conn: sqlite3.Connection,
    riot_client: RiotAPIClient,
    accounts: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    """Fetch current Ranked Solo/Duo & Flex tier/LP via League-V4, skipping unchanged duplicates."""
    target_accounts = accounts if accounts is not None else list_accounts(conn, active_only=True)
    inserted = 0
    unchanged = 0
    errors = 0

    for acc in target_accounts:
        puuid = acc["puuid"]
        if puuid.startswith("DEMO_"):
            continue
        try:
            entries = riot_client.get_league_entries_by_puuid(acc["platform_region"], puuid)
        except RiotAPIError:
            errors += 1
            continue

        for entry in entries:
            queue_type = entry.get("queueType")
            if queue_type not in ("RANKED_SOLO_5x5", "RANKED_FLEX_SR"):
                continue

            tier = str(entry.get("tier", "")).upper()
            division = entry.get("rank")
            if tier in ("MASTER", "GRANDMASTER", "CHALLENGER"):
                division = None
            lp = int(entry.get("leaguePoints", 0))
            wins = int(entry.get("wins", 0))
            losses = int(entry.get("losses", 0))
            abs_lp = compute_absolute_lp(tier, division, lp)

            latest = conn.execute(
                """
                SELECT tier, division, league_points, wins, losses
                FROM fact_rank_snapshots
                WHERE puuid = ? AND queue_type = ?
                ORDER BY captured_at DESC, snapshot_id DESC
                LIMIT 1;
                """,
                (puuid, queue_type),
            ).fetchone()

            if (
                latest
                and latest["tier"] == tier
                and latest["division"] == division
                and int(latest["league_points"]) == lp
                and int(latest["wins"]) == wins
                and int(latest["losses"]) == losses
            ):
                unchanged += 1
                continue

            conn.execute(
                """
                INSERT INTO fact_rank_snapshots (
                    puuid, queue_type, tier, division, league_points, absolute_lp, wins, losses
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (puuid, queue_type, tier, division, lp, abs_lp, wins, losses),
            )
            inserted += 1

    conn.commit()
    return {"inserted": inserted, "unchanged": unchanged, "errors": errors}


def ingest_bronze_matches(
    conn: sqlite3.Connection,
    riot_client: RiotAPIClient,
    count_per_queue: int = 20,
    queue_ids: tuple[int, ...] | None = None,
    accounts: list[dict[str, Any]] | None = None,
    on_progress=None,
) -> dict[str, Any]:
    """Download unseen Match-V5 & Timeline JSON payloads into Bronze tables (with pagination).

    When queue_ids is None, fetches recent matches across ALL queues in one pass per account.
    """
    target_accounts = accounts if accounts is not None else list_accounts(conn, active_only=True)
    existing_match_ids = {
        row[0] for row in conn.execute("SELECT match_id FROM raw_matches;").fetchall()
    }
    existing_timeline_ids = {
        row[0] for row in conn.execute("SELECT match_id FROM raw_timelines;").fetchall()
    }

    # Collect unique (match_id, routing_region) pairs across all accounts & requested queues
    queues_to_query: list[int | None] = list(queue_ids) if queue_ids else [None]
    to_fetch: dict[str, str] = {}
    for acc in target_accounts:
        puuid = acc["puuid"]
        if puuid.startswith("DEMO_"):
            continue
        routing = acc["routing_region"]
        for qid in queues_to_query:
            remaining = max(0, int(count_per_queue))
            start = 0
            while remaining > 0:
                batch_size = min(100, remaining)
                match_ids = riot_client.get_match_ids(
                    routing_region=routing,
                    puuid=puuid,
                    queue_id=qid,
                    start=start,
                    count=batch_size,
                )
                if not match_ids:
                    break
                for mid in match_ids:
                    if mid not in existing_match_ids or mid not in existing_timeline_ids:
                        to_fetch[mid] = routing
                if len(match_ids) < batch_size:
                    break
                start += len(match_ids)
                remaining -= len(match_ids)

    new_matches: list[str] = []
    new_timelines = 0
    errors: list[str] = []
    total_to_fetch = len(to_fetch)

    for idx, (match_id, routing) in enumerate(to_fetch.items(), start=1):
        try:
            if match_id not in existing_match_ids:
                match_payload = riot_client.get_match(routing, match_id)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO raw_matches (match_id, routing_region, payload_json)
                    VALUES (?, ?, ?);
                    """,
                    (match_id, routing, json.dumps(match_payload)),
                )
                existing_match_ids.add(match_id)
                new_matches.append(match_id)

            if match_id not in existing_timeline_ids:
                try:
                    timeline_payload = riot_client.get_timeline(routing, match_id)
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO raw_timelines (match_id, payload_json)
                        VALUES (?, ?);
                        """,
                        (match_id, json.dumps(timeline_payload)),
                    )
                    existing_timeline_ids.add(match_id)
                    new_timelines += 1
                except RiotAPIError as tl_exc:
                    if tl_exc.status_code != 404:
                        errors.append(f"Timeline {match_id}: {tl_exc}")
            conn.commit()
            if on_progress and (idx % 10 == 0 or idx == total_to_fetch):
                on_progress(idx, total_to_fetch, match_id)
        except RiotAPIError as exc:
            errors.append(f"Match {match_id}: {exc}")

    return {
        "new_matches": len(new_matches),
        "new_timelines": new_timelines,
        "match_ids": new_matches,
        "errors": errors,
    }
