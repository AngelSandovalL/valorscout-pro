"""FastAPI REST Backend serving the Medallion SQLite database & Riot ETL pipeline."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import pandas as pd

from src.api.schemas import (
    AddAccountRequest,
    ApiKeyUpdateRequest,
    MatchReviewUpsertRequest,
    MatchupGuideUpsertRequest,
    RefreshRequest,
    ToggleAccountRequest,
)
from src.config import (
    BIGGEST_REASONS,
    DEFAULT_DB_PATH,
    DIFFICULTY_TIERS,
    LANING_OUTCOMES,
    PLATFORM_REGIONS,
    PROJECT_ROOT,
    ROAMING_IMPACTS,
    ROLES,
    TRACKED_QUEUE_IDS,
    TRADING_EXECUTIONS,
    get_riot_api_key,
)
from src.db.assets import resolve_guide_assets
from src.db.init_db import get_connection, init_database
from src.etl.champion_scoring import score_champion_pool
from src.db.repository import (
    append_note_to_guide,
    delete_account,
    dismiss_pending_reviews,
    get_champion_by_id,
    get_db_stats,
    get_item_map,
    get_latest_ranks_df,
    get_match_detail,
    get_match_history,
    get_match_scoreboard,
    get_matches_for_review,
    get_matchup_best_setups,
    get_matchup_detail,
    get_matchup_history,
    get_rank_snapshots_df,
    get_tracked_matches_df,
    list_accounts,
    list_champions,
    list_keystones,
    save_match_review,
    set_account_active,
    upsert_matchup_guide,
)
from src.etl.bronze_ingest import register_account_from_riot_id, sync_static_data
from src.etl.pipeline import run_refresh_pipeline
from src.etl.riot_client import RiotAPIClient, RiotAPIError


# In-memory session override for Riot API key (can also persist to .env)
_SESSION_API_KEY: str | None = None


def _resolve_api_key(explicit: str | None = None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()
    if _SESSION_API_KEY:
        return _SESSION_API_KEY
    return get_riot_api_key()


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "••••••"
    return f"{key[:6]}••••••{key[-4:]}"


def _persist_env_api_key(new_key: str) -> None:
    env_path = PROJECT_ROOT / ".env"
    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    updated = False
    new_lines: list[str] = []
    for line in lines:
        if line.strip().startswith("RIOT_API_KEY="):
            new_lines.append(f"RIOT_API_KEY={new_key}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.append(f"RIOT_API_KEY={new_key}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def _parse_queue_ids(queue_ids: str | None) -> tuple[int, ...] | None:
    if not queue_ids or queue_ids.strip().upper() == "ALL":
        return None
    vals: list[int] = []
    for token in queue_ids.split(","):
        t = token.strip()
        if t.isdigit():
            vals.append(int(t))
    return tuple(vals) if vals else None


def _enrich_match_items(rows: list[dict[str, Any]], item_map: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    for row in rows:
        item_list = []
        for slot in ("item0", "item1", "item2", "item3", "item4", "item5", "role_bound_item", "item6"):
            iid = row.get(slot)
            if iid is not None and not (isinstance(iid, float) and math.isnan(iid)):
                item_id_int = int(iid)
                meta = item_map.get(item_id_int, {})
                item_list.append(
                    {
                        "item_id": item_id_int,
                        "name": meta.get("name", f"Item #{item_id_int}"),
                        "icon_url": meta.get("icon_url"),
                        "is_trinket": slot == "item6",
                        "is_role_bound": slot == "role_bound_item",
                    }
                )
        copy = dict(row)
        copy["items"] = item_list
        enriched.append(copy)
    return enriched


def _clean_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Convert DataFrame to JSON-safe list of dicts (NaN/NA -> None)."""
    if df.empty:
        return []
    cleaned = df.astype(object).where(pd.notna(df), None)
    return cleaned.to_dict(orient="records")


def create_app(db_path: Path = DEFAULT_DB_PATH) -> FastAPI:
    init_database(db_path)

    app = FastAPI(
        title="Quinn & Multi-Champion Live Matchup Guide API",
        version="2.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        with get_connection(db_path) as conn:
            stats = get_db_stats(conn)
        key = _resolve_api_key()
        return {
            "status": "ok",
            "db_path": str(db_path),
            "stats": stats,
            "has_api_key": bool(key),
            "api_key_preview": _mask_key(key),
        }

    @app.get("/api/meta")
    def get_meta() -> dict[str, Any]:
        with get_connection(db_path) as conn:
            champions = list_champions(conn)
            keystones = list_keystones(conn)
            accounts = list_accounts(conn, active_only=False)
            stats = get_db_stats(conn)
        key = _resolve_api_key()
        return {
            "champions": champions,
            "keystones": keystones,
            "accounts": accounts,
            "stats": stats,
            "has_api_key": bool(key),
            "api_key_preview": _mask_key(key),
            "regions": list(PLATFORM_REGIONS),
            "roles": list(ROLES),
            "difficulty_tiers": list(DIFFICULTY_TIERS),
            "review_options": {
                "laning_outcomes": list(LANING_OUTCOMES),
                "trading_executions": list(TRADING_EXECUTIONS),
                "roaming_impacts": list(ROAMING_IMPACTS),
                "biggest_reasons": list(BIGGEST_REASONS),
            },
        }

    @app.post("/api/settings/api-key")
    def update_api_key(payload: ApiKeyUpdateRequest) -> dict[str, Any]:
        global _SESSION_API_KEY
        clean_key = payload.api_key.strip()
        _SESSION_API_KEY = clean_key
        if payload.save_to_env:
            _persist_env_api_key(clean_key)
        return {
            "has_api_key": True,
            "api_key_preview": _mask_key(clean_key),
            "saved_to_env": payload.save_to_env,
        }

    # ------------------------------------------------------------------
    # Accounts & Sync / ETL
    # ------------------------------------------------------------------
    @app.post("/api/accounts")
    def add_account(payload: AddAccountRequest) -> dict[str, Any]:
        key = _resolve_api_key(payload.api_key)
        try:
            client = RiotAPIClient(key)
            with get_connection(db_path) as conn:
                acc = register_account_from_riot_id(
                    conn,
                    client,
                    payload.game_name,
                    payload.tag_line,
                    payload.platform_region,
                    payload.account_label,
                )
            return {"account": acc}
        except (RiotAPIError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/api/accounts/{puuid}")
    def toggle_account(puuid: str, payload: ToggleAccountRequest) -> dict[str, Any]:
        with get_connection(db_path) as conn:
            set_account_active(conn, puuid, payload.is_active)
        return {"puuid": puuid, "is_active": payload.is_active}

    @app.delete("/api/accounts/{puuid}")
    def remove_account(puuid: str) -> dict[str, Any]:
        with get_connection(db_path) as conn:
            res = delete_account(conn, puuid)
        return {"deleted": puuid, **res}

    @app.post("/api/sync/static")
    def sync_static() -> dict[str, Any]:
        try:
            with get_connection(db_path) as conn:
                res = sync_static_data(conn)
            return res
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Data Dragon sync failed: {exc}") from exc

    @app.post("/api/sync/refresh")
    def sync_refresh(payload: RefreshRequest) -> dict[str, Any]:
        key = _resolve_api_key(payload.api_key)
        queues = (payload.queue_id,) if payload.queue_id is not None else None
        try:
            with get_connection(db_path) as conn:
                summary = run_refresh_pipeline(
                    conn,
                    api_key=key,
                    count_per_queue=payload.count_per_queue,
                    queue_ids=queues,
                    sync_ddragon=payload.sync_ddragon,
                )
                stats = get_db_stats(conn)
            return {"summary": summary, "stats": stats}
        except RiotAPIError as exc:
            status = exc.status_code if exc.status_code in (401, 403, 404, 429) else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Refresh failed: {exc}") from exc

    # ------------------------------------------------------------------
    # Tab 1: Live Matchup Guide
    # ------------------------------------------------------------------
    @app.get("/api/matchup")
    def get_matchup(
        my_champion_id: int = Query(...),
        my_role: str = Query(...),
        enemy_champion_id: int = Query(...),
        queue_ids: str | None = Query(default=None),
    ) -> dict[str, Any]:
        qids = _parse_queue_ids(queue_ids)
        with get_connection(db_path) as conn:
            my_champ = get_champion_by_id(conn, my_champion_id)
            enemy_champ = get_champion_by_id(conn, enemy_champion_id)
            if not my_champ or not enemy_champ:
                raise HTTPException(status_code=404, detail="Champion not found in dim_champions.")

            detail = get_matchup_detail(conn, my_champion_id, my_role, enemy_champion_id, qids)
            setups = get_matchup_best_setups(conn, my_champion_id, my_role, enemy_champion_id, qids)
            history = get_matchup_history(conn, my_champion_id, my_role, enemy_champion_id, qids)
            item_map = get_item_map(conn)
            resolved_assets = resolve_guide_assets(conn, detail["guide"])

        return {
            "my_champion": my_champ,
            "enemy_champion": enemy_champ,
            "my_role": my_role,
            "guide": detail["guide"],
            "resolved_assets": resolved_assets,
            "stats": detail["stats"],
            "best_setups": setups,
            "history": _enrich_match_items(history, item_map),
        }

    @app.put("/api/matchup/guide")
    def save_matchup_guide(payload: MatchupGuideUpsertRequest) -> dict[str, Any]:
        with get_connection(db_path) as conn:
            upsert_matchup_guide(conn, payload.model_dump())
            detail = get_matchup_detail(
                conn, payload.my_champion_id, payload.my_role, payload.enemy_champion_id
            )
            resolved_assets = resolve_guide_assets(conn, detail["guide"])
        return {"guide": detail["guide"], "resolved_assets": resolved_assets}

    # ------------------------------------------------------------------
    # Tab 2: Post-Match Review Queue
    # ------------------------------------------------------------------
    @app.get("/api/reviews")
    def list_reviews(
        status: Literal["pending", "reviewed"] = Query(default="pending"),
        champion_id: int | None = Query(default=None),
        role: str | None = Query(default=None),
        queue_ids: str | None = Query(default=None),
        puuids: str | None = Query(default=None),
        limit: int = Query(default=60, ge=1, le=200),
    ) -> dict[str, Any]:
        qids = _parse_queue_ids(queue_ids)
        puuid_list = [p.strip() for p in puuids.split(",") if p.strip()] if puuids else None
        with get_connection(db_path) as conn:
            rows = get_matches_for_review(
                conn,
                pending_only=(status == "pending"),
                champion_id=champion_id,
                role=role,
                queue_ids=qids,
                puuids=puuid_list,
                limit=limit,
            )
            pending_count = len(
                get_matches_for_review(
                    conn,
                    pending_only=True,
                    champion_id=champion_id,
                    role=role,
                    queue_ids=qids,
                    puuids=puuid_list,
                    limit=500,
                )
            )
            reviewed_count = len(
                get_matches_for_review(
                    conn,
                    pending_only=False,
                    champion_id=champion_id,
                    role=role,
                    queue_ids=qids,
                    puuids=puuid_list,
                    limit=500,
                )
            )
            item_map = get_item_map(conn)

        return {
            "matches": _enrich_match_items(rows, item_map),
            "pending_count": pending_count,
            "reviewed_count": reviewed_count,
        }

    @app.get("/api/matches")
    def list_matches(
        champion_id: int | None = Query(default=None),
        role: str | None = Query(default=None),
        queue_ids: str | None = Query(default=None),
        puuids: str | None = Query(default=None),
        result: str | None = Query(default=None),
        search: str | None = Query(default=None),
        limit: int = Query(default=30, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        qids = _parse_queue_ids(queue_ids)
        puuid_list = [p.strip() for p in puuids.split(",") if p.strip()] if puuids else None
        with get_connection(db_path) as conn:
            res = get_match_history(
                conn,
                champion_id=champion_id,
                role=role,
                queue_ids=qids,
                puuids=puuid_list,
                result=result,
                search=search,
                limit=limit,
                offset=offset,
            )
            item_map = get_item_map(conn)
        return {
            "matches": _enrich_match_items(res["matches"], item_map),
            "total": res["total"],
            "has_more": res["has_more"],
            "summary": res["summary"],
        }

    @app.get("/api/matches/{match_id}/detail")
    def match_detail(
        match_id: str,
        puuid: str | None = Query(default=None),
    ) -> dict[str, Any]:
        with get_connection(db_path) as conn:
            detail = get_match_detail(conn, match_id=match_id, puuid=puuid)
        if not detail:
            raise HTTPException(status_code=404, detail="Match not found.")
        return detail

    @app.get("/api/matches/{match_id}/scoreboard")
    def match_scoreboard(match_id: str) -> dict[str, Any]:
        with get_connection(db_path) as conn:
            rows = get_match_scoreboard(conn, match_id)
        if not rows:
            raise HTTPException(status_code=404, detail="Match not found.")
        return {"match_id": match_id, "participants": rows}

    @app.post("/api/reviews")
    def submit_review(payload: MatchReviewUpsertRequest) -> dict[str, Any]:
        with get_connection(db_path) as conn:
            save_match_review(
                conn,
                match_id=payload.match_id,
                puuid=payload.puuid,
                laning_outcome=payload.laning_outcome,
                trading_execution=payload.trading_execution,
                roaming_impact=payload.roaming_impact,
                biggest_reason=payload.biggest_reason,
                match_note=payload.match_note,
                appended_to_guide=payload.append_to_guide,
            )
            appended = False
            if (
                payload.append_to_guide
                and payload.match_note.strip()
                and payload.champion_id is not None
                and payload.opponent_champion_id is not None
                and payload.team_position in ROLES
            ):
                append_note_to_guide(
                    conn,
                    my_champion_id=payload.champion_id,
                    my_role=payload.team_position,
                    enemy_champion_id=payload.opponent_champion_id,
                    note_text=payload.match_note,
                )
                appended = True
            stats = get_db_stats(conn)

        return {"saved": True, "appended_to_guide": appended, "stats": stats}

    @app.post("/api/reviews/dismiss-pending")
    def dismiss_all_pending(
        champion_id: int | None = Query(default=None),
        role: str | None = Query(default=None),
        queue_ids: str | None = Query(default=None),
    ) -> dict[str, Any]:
        qids = _parse_queue_ids(queue_ids) if queue_ids else None
        with get_connection(db_path) as conn:
            dismissed = dismiss_pending_reviews(
                conn, champion_id=champion_id, role=role, queue_ids=qids
            )
            stats = get_db_stats(conn)
        return {"dismissed": dismissed, "stats": stats}

    # ------------------------------------------------------------------
    # Tab 3: Multi-Account Climb & Champion Analytics
    # ------------------------------------------------------------------
    @app.get("/api/analytics")
    def get_analytics(
        champion_id: int | None = Query(default=None),
        role: str | None = Query(default=None),
        queue_ids: str | None = Query(default=None),
        puuids: str | None = Query(default=None),
    ) -> dict[str, Any]:
        qids = _parse_queue_ids(queue_ids)
        puuid_list = [p.strip() for p in puuids.split(",") if p.strip()] if puuids else None

        with get_connection(db_path) as conn:
            df = get_tracked_matches_df(
                conn,
                champion_id=champion_id,
                role=role,
                queue_ids=qids,
                puuids=puuid_list,
            )
            # Full account/queue pool (ignoring single-champion/role filters) so per-role baselines stay exact
            pool_df = (
                df
                if (champion_id is None and (not role or role == "ALL"))
                else get_tracked_matches_df(
                    conn,
                    champion_id=None,
                    role=None,
                    queue_ids=qids,
                    puuids=puuid_list,
                )
            )
            latest_ranks_df = get_latest_ranks_df(conn)
            solo_snaps = get_rank_snapshots_df(conn, queue_type="RANKED_SOLO_5x5", puuids=puuid_list)
            flex_snaps = get_rank_snapshots_df(conn, queue_type="RANKED_FLEX_SR", puuids=puuid_list)

        if puuid_list and not latest_ranks_df.empty:
            latest_ranks_df = latest_ranks_df[latest_ranks_df["puuid"].isin(puuid_list)]

        # Weighted Champion Mastery Matrix (4-Quadrant Scatter + Deserved WR)
        all_scored = (
            score_champion_pool(_clean_records(pool_df), min_games=1)
            if not pool_df.empty
            else []
        )
        scored_for_matrix = [
            s.to_dict()
            for s in all_scored
            if (not role or role == "ALL" or s.team_position == role)
        ]

        if df.empty:
            return {
                "kpis": {
                    "games": 0,
                    "wins": 0,
                    "losses": 0,
                    "win_rate_pct": None,
                    "avg_kda": None,
                    "avg_gold_diff_14": None,
                    "avg_impact_score": None,
                    "avg_roam_takedowns": None,
                },
                "latest_ranks": _clean_records(latest_ranks_df),
                "rank_history": {
                    "RANKED_SOLO_5x5": _clean_records(solo_snaps),
                    "RANKED_FLEX_SR": _clean_records(flex_snaps),
                },
                "champion_breakdown": [],
                "champion_matrix": scored_for_matrix,
                "best_matchups": [],
                "worst_matchups": [],
                "match_trends": [],
                "review_correlations": {
                    "trading_execution": [],
                    "roaming_impact": [],
                    "biggest_reason": [],
                },
            }

        total_games = int(len(df))
        total_wins = int(df["win"].sum())
        kpis = {
            "games": total_games,
            "wins": total_wins,
            "losses": total_games - total_wins,
            "win_rate_pct": round(100.0 * total_wins / total_games, 1),
            "avg_kda": round(float(df["kda_ratio"].mean()), 2),
            "avg_gold_diff_14": (
                round(float(df["gold_diff_at_14"].dropna().mean()), 0)
                if df["gold_diff_at_14"].notna().any()
                else None
            ),
            "avg_impact_score": (
                round(float(df["impact_score"].dropna().mean()), 1)
                if df["impact_score"].notna().any()
                else None
            ),
            "avg_roam_takedowns": round(float((df["roam_kills"] + df["roam_assists"]).mean()), 2),
        }

        # Champion & Role breakdown (enriched with Mastery Score, Deserved WR & Quadrant)
        champ_grp = (
            df.groupby(["champion_id", "champion_name", "champion_icon_url", "team_position"], as_index=False, dropna=False)
            .agg(
                games=("match_id", "count"),
                wins=("win", "sum"),
                avg_kda=("kda_ratio", "mean"),
                avg_gold_diff_14=("gold_diff_at_14", "mean"),
                avg_impact_score=("impact_score", "mean"),
                avg_roams=("roam_kills", "mean"),
            )
        )
        champ_grp["win_rate_pct"] = (100.0 * champ_grp["wins"] / champ_grp["games"]).round(1)
        champ_grp["avg_kda"] = champ_grp["avg_kda"].round(2)
        champ_grp["avg_gold_diff_14"] = champ_grp["avg_gold_diff_14"].round(0)
        champ_grp["avg_impact_score"] = champ_grp["avg_impact_score"].round(1)
        champ_grp = champ_grp.sort_values(["games", "win_rate_pct"], ascending=[False, False])

        score_lookup = {
            (s.champion_name, s.team_position): s for s in all_scored
        }
        breakdown_records = _clean_records(champ_grp)
        for rec in breakdown_records:
            sc = score_lookup.get((rec["champion_name"], rec["team_position"]))
            if sc:
                rec["mastery_score"] = sc.mastery_score
                rec["quadrant"] = sc.quadrant
                rec["deserved_wr"] = sc.deserved_wr
                rec["bayes_wr"] = sc.bayes_wr
                rec["delta_impact"] = sc.delta_impact
                rec["top4_pct"] = sc.top4_pct
                rec["confidence"] = sc.confidence
            else:
                rec["mastery_score"] = None
                rec["quadrant"] = None
                rec["deserved_wr"] = None
                rec["bayes_wr"] = None
                rec["delta_impact"] = None
                rec["top4_pct"] = None
                rec["confidence"] = None

        # Best & Worst matchups
        opp_df = df[df["opponent_champion_name"].notna()].copy()
        best_matchups: list[dict[str, Any]] = []
        worst_matchups: list[dict[str, Any]] = []
        if not opp_df.empty:
            m_grp = (
                opp_df.groupby(
                    [
                        "champion_id",
                        "champion_name",
                        "champion_icon_url",
                        "team_position",
                        "opponent_champion_id",
                        "opponent_champion_name",
                        "opponent_icon_url",
                    ],
                    as_index=False,
                    dropna=False,
                )
                .agg(
                    games=("match_id", "count"),
                    wins=("win", "sum"),
                    avg_gold_diff_14=("gold_diff_at_14", "mean"),
                    avg_impact_score=("impact_score", "mean"),
                )
            )
            m_grp["win_rate_pct"] = (100.0 * m_grp["wins"] / m_grp["games"]).round(1)
            m_grp["avg_gold_diff_14"] = m_grp["avg_gold_diff_14"].round(0)
            m_grp["avg_impact_score"] = m_grp["avg_impact_score"].round(1)
            best_matchups = _clean_records(
                m_grp.sort_values(["win_rate_pct", "games", "avg_gold_diff_14"], ascending=[False, False, False]).head(10)
            )
            worst_matchups = _clean_records(
                m_grp.sort_values(["win_rate_pct", "avg_gold_diff_14", "games"], ascending=[True, True, False]).head(10)
            )

        # Match trends (last 40 matches chronologically)
        trend_df = df.tail(40).copy()
        trend_df["roam_takedowns"] = trend_df["roam_kills"] + trend_df["roam_assists"]
        match_trends = _clean_records(
            trend_df[
                [
                    "match_id",
                    "game_creation_ts",
                    "champion_name",
                    "opponent_champion_name",
                    "team_position",
                    "win",
                    "impact_score",
                    "gold_diff_at_14",
                    "roam_kills",
                    "roam_assists",
                    "roam_takedowns",
                    "game_classification",
                ]
            ]
        )

        # Post-Match Review Correlations
        rev_df = df[df["review_id"].notna()].copy()
        losses_count = max(int((rev_df["win"] == 0).sum()), 1) if not rev_df.empty else 1

        def _corr(col: str) -> list[dict[str, Any]]:
            if rev_df.empty:
                return []
            g = rev_df.groupby(col, as_index=False).agg(games=("match_id", "count"), wins=("win", "sum"))
            g["losses"] = g["games"] - g["wins"]
            g["win_rate_pct"] = (100.0 * g["wins"] / g["games"]).round(1)
            g["loss_share_pct"] = (100.0 * g["losses"] / losses_count).round(1)
            g = g.rename(columns={col: "tag"}).sort_values("games", ascending=False)
            return _clean_records(g)

        return {
            "kpis": kpis,
            "latest_ranks": _clean_records(latest_ranks_df),
            "rank_history": {
                "RANKED_SOLO_5x5": _clean_records(solo_snaps),
                "RANKED_FLEX_SR": _clean_records(flex_snaps),
            },
            "champion_breakdown": breakdown_records,
            "champion_matrix": scored_for_matrix,
            "best_matchups": best_matchups,
            "worst_matchups": worst_matchups,
            "match_trends": match_trends,
            "review_correlations": {
                "trading_execution": _corr("trading_execution"),
                "roaming_impact": _corr("roaming_impact"),
                "biggest_reason": _corr("biggest_reason"),
            },
        }

    # ------------------------------------------------------------------
    # Tab 4: Champion Performance Diagnostics (What You Do Well vs. Wrong)
    # ------------------------------------------------------------------
    @app.get("/api/champion-analytics")
    def get_champion_analytics(
        champion_id: int = Query(...),
        role: str | None = Query(default=None),
        queue_ids: str | None = Query(default=None),
        puuids: str | None = Query(default=None),
    ) -> dict[str, Any]:
        qids = _parse_queue_ids(queue_ids)
        puuid_list = [p.strip() for p in puuids.split(",") if p.strip()] if puuids else None
        with get_connection(db_path) as conn:
            champ = get_champion_by_id(conn, champion_id)
            if not champ:
                raise HTTPException(status_code=404, detail="Champion not found.")

            df = get_tracked_matches_df(
                conn,
                champion_id=champion_id,
                role=role,
                queue_ids=qids,
                puuids=puuid_list,
            )
            item_map = get_item_map(conn)

            # Build/Rune aggregations directly via SQL on vw_tracked_matches
            where_clauses = ["champion_id = ?"]
            params: list[Any] = [champion_id]
            if role and role != "ALL":
                where_clauses.append("team_position = ?")
                params.append(role)
            if qids:
                placeholders = ", ".join(["?"] * len(qids))
                where_clauses.append(f"queue_id IN ({placeholders})")
                params.extend(qids)
            if puuid_list:
                placeholders = ", ".join(["?"] * len(puuid_list))
                where_clauses.append(f"puuid IN ({placeholders})")
                params.extend(puuid_list)
            where_sql = " AND ".join(where_clauses)

            keystones_rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT
                        m.keystone_rune_id,
                        COALESCE(m.keystone_name, 'Unknown') AS keystone_name,
                        dr.icon_url,
                        COUNT(*) AS games,
                        SUM(m.win) AS wins,
                        ROUND(100.0 * AVG(m.win), 1) AS win_rate_pct,
                        ROUND(AVG(m.impact_score), 1) AS avg_impact
                    FROM vw_tracked_matches m
                    LEFT JOIN dim_runes dr ON dr.rune_id = m.keystone_rune_id
                    WHERE {where_sql} AND m.keystone_rune_id IS NOT NULL
                    GROUP BY m.keystone_rune_id, m.keystone_name, dr.icon_url
                    ORDER BY games DESC, win_rate_pct DESC;
                    """,
                    params,
                ).fetchall()
            ]

            starters_rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT
                        m.starting_item_id,
                        COALESCE(m.starting_item_name, 'Item #' || m.starting_item_id) AS starting_item_name,
                        di.icon_url,
                        COUNT(*) AS games,
                        SUM(m.win) AS wins,
                        ROUND(100.0 * AVG(m.win), 1) AS win_rate_pct,
                        ROUND(AVG(m.gold_diff_at_14), 0) AS avg_gd14
                    FROM vw_tracked_matches m
                    LEFT JOIN dim_items di ON di.item_id = m.starting_item_id
                    WHERE {where_sql} AND m.starting_item_id IS NOT NULL
                    GROUP BY m.starting_item_id, m.starting_item_name, di.icon_url
                    ORDER BY games DESC, win_rate_pct DESC;
                    """,
                    params,
                ).fetchall()
            ]

            items_rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    WITH slots AS (
                        SELECT item0 AS item_id, win FROM vw_tracked_matches WHERE {where_sql}
                        UNION ALL SELECT item1, win FROM vw_tracked_matches WHERE {where_sql}
                        UNION ALL SELECT item2, win FROM vw_tracked_matches WHERE {where_sql}
                        UNION ALL SELECT item3, win FROM vw_tracked_matches WHERE {where_sql}
                        UNION ALL SELECT item4, win FROM vw_tracked_matches WHERE {where_sql}
                        UNION ALL SELECT item5, win FROM vw_tracked_matches WHERE {where_sql}
                    )
                    SELECT
                        s.item_id,
                        di.name AS item_name,
                        di.icon_url,
                        COUNT(*) AS games,
                        SUM(s.win) AS wins,
                        ROUND(100.0 * AVG(s.win), 1) AS win_rate_pct
                    FROM slots s
                    JOIN dim_items di ON di.item_id = s.item_id
                    WHERE s.item_id IS NOT NULL AND COALESCE(di.gold_total, 0) >= 2000
                    GROUP BY s.item_id, di.name, di.icon_url
                    ORDER BY games DESC, win_rate_pct DESC
                    LIMIT 12;
                    """,
                    params * 6,
                ).fetchall()
            ]

        if df.empty:
            return {
                "champion": champ,
                "role": role or "ALL",
                "summary": {"games": 0, "wins": 0, "losses": 0},
                "strengths": [],
                "weaknesses": [],
                "win_vs_loss": [],
                "radar": [],
                "game_length_buckets": [],
                "lead_conversion": None,
                "loss_breakdown": [],
                "keystones": [],
                "starters": [],
                "items": [],
                "matchups": [],
                "recent_matches": [],
            }

        df = df.copy()
        df["duration_min"] = df["game_duration_sec"].clip(lower=60) / 60.0
        df["vision_per_min"] = df["vision_score"] / df["duration_min"]
        df["roam_takedowns"] = df["roam_kills"] + df["roam_assists"]
        df["obj_turret_dmg"] = df["damage_to_objectives"] + df["damage_to_turrets"]

        games = int(len(df))
        wins_df = df[df["win"] == 1]
        losses_df = df[df["win"] == 0]
        wins = int(len(wins_df))
        losses = int(len(losses_df))

        def _safe_mean(frame: pd.DataFrame, col: str, digits: int = 1) -> float | None:
            if frame.empty or not frame[col].notna().any():
                return None
            return round(float(frame[col].dropna().mean()), digits)

        summary = {
            "games": games,
            "wins": wins,
            "losses": losses,
            "win_rate_pct": round(100.0 * wins / games, 1),
            "avg_kills": _safe_mean(df, "kills", 1),
            "avg_deaths": _safe_mean(df, "deaths", 1),
            "avg_assists": _safe_mean(df, "assists", 1),
            "avg_kda": _safe_mean(df, "kda_ratio", 2),
            "avg_cs_per_min": _safe_mean(df, "cs_per_min", 2),
            "avg_dmg_per_min": _safe_mean(df, "dmg_per_min", 0),
            "avg_gold_diff_14": _safe_mean(df, "gold_diff_at_14", 0),
            "avg_cs_diff_14": _safe_mean(df, "cs_diff_at_14", 1),
            "avg_xp_diff_14": _safe_mean(df, "xp_diff_at_14", 0),
            "avg_early_solo_kills": _safe_mean(df, "early_solo_kills", 2),
            "avg_early_solo_deaths": _safe_mean(df, "early_solo_deaths", 2),
            "avg_roam_takedowns": _safe_mean(df, "roam_takedowns", 2),
            "avg_kp_pct": round(float(df["kill_participation"].dropna().mean() * 100.0), 1)
            if df["kill_participation"].notna().any()
            else None,
            "avg_vision_per_min": _safe_mean(df, "vision_per_min", 2),
            "avg_control_wards": _safe_mean(df, "control_wards_bought", 1),
            "avg_turret_dmg": _safe_mean(df, "damage_to_turrets", 0),
            "avg_obj_dmg": _safe_mean(df, "damage_to_objectives", 0),
            "avg_impact_score": _safe_mean(df, "impact_score", 1),
            "avg_impact_rank": _safe_mean(df, "impact_rank", 1),
        }

        # Lead conversion & comeback rate (based on Gold Diff @ 14m)
        tl_df = df[df["gold_diff_at_14"].notna()]
        ahead_df = tl_df[tl_df["gold_diff_at_14"] >= 500]
        even_df = tl_df[(tl_df["gold_diff_at_14"] > -500) & (tl_df["gold_diff_at_14"] < 500)]
        behind_df = tl_df[tl_df["gold_diff_at_14"] <= -500]

        lead_conversion = {
            "ahead_games": int(len(ahead_df)),
            "ahead_win_rate": round(100.0 * float(ahead_df["win"].mean()), 1) if len(ahead_df) else None,
            "even_games": int(len(even_df)),
            "even_win_rate": round(100.0 * float(even_df["win"].mean()), 1) if len(even_df) else None,
            "behind_games": int(len(behind_df)),
            "behind_win_rate": round(100.0 * float(behind_df["win"].mean()), 1) if len(behind_df) else None,
        }

        # Win vs. Loss stat comparison
        def _wvl(metric: str, col: str, digits: int = 1, scale: float = 1.0, lower_is_better: bool = False) -> dict[str, Any]:
            w_val = _safe_mean(wins_df, col, digits)
            l_val = _safe_mean(losses_df, col, digits)
            o_val = _safe_mean(df, col, digits)
            if scale != 1.0:
                w_val = round(w_val * scale, digits) if w_val is not None else None
                l_val = round(l_val * scale, digits) if l_val is not None else None
                o_val = round(o_val * scale, digits) if o_val is not None else None
            delta = round(w_val - l_val, digits) if (w_val is not None and l_val is not None) else None
            return {
                "metric": metric,
                "overall": o_val,
                "wins": w_val,
                "losses": l_val,
                "delta": delta,
                "lower_is_better": lower_is_better,
            }

        win_vs_loss = [
            _wvl("Deaths / Game", "deaths", 1, 1.0, True),
            _wvl("Gold Diff @ 14m", "gold_diff_at_14", 0),
            _wvl("CS Diff @ 14m", "cs_diff_at_14", 1),
            _wvl("CS / Min", "cs_per_min", 2),
            _wvl("Damage / Min", "dmg_per_min", 0),
            _wvl("Kill Participation %", "kill_participation", 1, 100.0),
            _wvl("Roam Takedowns", "roam_takedowns", 2),
            _wvl("Turret Damage", "damage_to_turrets", 0),
            _wvl("Vision / Min", "vision_per_min", 2),
            _wvl("Impact Score", "impact_score", 1),
        ]

        # 6-Axis Radar Profile (0-100 scaled to practical ranked benchmarks)
        primary_role = str(df["team_position"].mode().iloc[0]) if not df["team_position"].empty else "TOP"
        is_support = primary_role == "UTILITY"

        def _clamp(val: float) -> float:
            return round(max(10.0, min(100.0, val)), 1)

        def _pillar_scores(frame: pd.DataFrame) -> dict[str, float]:
            if frame.empty:
                return {k: 0.0 for k in ("Laning", "Survivability", "Damage", "Tempo & KP", "Objectives", "Vision")}
            gd14 = float(frame["gold_diff_at_14"].dropna().mean()) if frame["gold_diff_at_14"].notna().any() else 0.0
            xpd14 = float(frame["xp_diff_at_14"].dropna().mean()) if frame["xp_diff_at_14"].notna().any() else 0.0
            kda = float(frame["kda_ratio"].mean())
            deaths = float(frame["deaths"].mean())
            dpm = float(frame["dmg_per_min"].mean())
            kp = float(frame["kill_participation"].dropna().mean()) if frame["kill_participation"].notna().any() else 0.45
            roams = float(frame["roam_takedowns"].mean())
            obj_pm = float((frame["obj_turret_dmg"] / frame["duration_min"]).mean())
            vpm = float(frame["vision_per_min"].mean())

            laning_s = _clamp(
                50.0 + (gd14 / 20.0) + (xpd14 / 35.0)
                if is_support
                else 50.0 + (gd14 / 32.0)
            )
            surv_s = _clamp(45.0 + kda * 11.0 - max(0.0, deaths - 3.5) * 6.5)
            dmg_s = _clamp((dpm / (420.0 if is_support else 850.0)) * 85.0)
            tempo_s = _clamp((kp / 0.65) * 65.0 + min(35.0, roams * (7.5 if is_support else 10.5)))
            obj_s = _clamp((obj_pm / (160.0 if is_support else 460.0)) * 85.0)
            vis_s = _clamp((vpm / (2.0 if is_support else 1.05)) * 80.0)
            return {
                "Laning": laning_s,
                "Survivability": surv_s,
                "Damage": dmg_s,
                "Tempo & KP": tempo_s,
                "Objectives": obj_s,
                "Vision": vis_s,
            }

        win_pillars = _pillar_scores(wins_df)
        loss_pillars = _pillar_scores(losses_df)
        overall_pillars = _pillar_scores(df)
        radar = [
            {
                "axis": axis,
                "overall": overall_pillars[axis],
                "wins": win_pillars[axis],
                "losses": loss_pillars[axis],
            }
            for axis in ("Laning", "Survivability", "Damage", "Tempo & KP", "Objectives", "Vision")
        ]

        # Win Rate by Game Length
        def _bucket(sec: int) -> str:
            mins = sec / 60.0
            if mins < 25:
                return "Early (<25m)"
            if mins < 32:
                return "Mid (25–32m)"
            return "Late (32m+)"

        df["length_bucket"] = df["game_duration_sec"].apply(_bucket)
        bucket_order = ["Early (<25m)", "Mid (25–32m)", "Late (32m+)"]
        game_length_buckets = []
        for b in bucket_order:
            sub = df[df["length_bucket"] == b]
            cnt = int(len(sub))
            w_cnt = int(sub["win"].sum()) if cnt else 0
            game_length_buckets.append(
                {
                    "bucket": b,
                    "games": cnt,
                    "wins": w_cnt,
                    "win_rate_pct": round(100.0 * w_cnt / cnt, 1) if cnt else 0.0,
                }
            )

        # Loss breakdown (Team Gap vs. Self-Caused)
        loss_breakdown = []
        if not losses_df.empty:
            lb = (
                losses_df.groupby("game_classification", as_index=False, dropna=False)
                .agg(games=("match_id", "count"))
                .sort_values("games", ascending=False)
            )
            for _, row in lb.iterrows():
                cls_name = row["game_classification"] or "Unclassified"
                cnt = int(row["games"])
                loss_breakdown.append(
                    {
                        "classification": cls_name,
                        "games": cnt,
                        "pct": round(100.0 * cnt / losses, 1),
                    }
                )

        # Automated Strengths & Weaknesses Coach Diagnostics
        strengths: list[dict[str, str]] = []
        weaknesses: list[dict[str, str]] = []

        gd14 = summary["avg_gold_diff_14"]
        csd14_str = f"{summary['avg_cs_diff_14']:+.1f}" if summary["avg_cs_diff_14"] is not None else "n/a"
        if gd14 is not None:
            if gd14 >= 350:
                strengths.append(
                    {
                        "title": "Dominant Early Laning",
                        "detail": f"You average +{int(gd14)}g and {csd14_str} CS at 14m against your lane opponent.",
                    }
                )
            elif gd14 <= -250:
                weaknesses.append(
                    {
                        "title": "Falling Behind in Lane",
                        "detail": f"You average {int(gd14)}g at 14m ({csd14_str} CS diff). Focus on Lv 1–5 wave states & matchup cooldowns.",
                    }
                )

        if lead_conversion["ahead_games"] >= 2 and lead_conversion["ahead_win_rate"] is not None:
            if lead_conversion["ahead_win_rate"] >= 70.0:
                strengths.append(
                    {
                        "title": "Lethal Snowball Conversion",
                        "detail": f"When ahead by +500g @ 14m, you close out {lead_conversion['ahead_win_rate']}% of games ({lead_conversion['ahead_games']}g).",
                    }
                )
            elif lead_conversion["ahead_win_rate"] < 55.0:
                weaknesses.append(
                    {
                        "title": "Dropping Early Leads",
                        "detail": f"You only win {lead_conversion['ahead_win_rate']}% of games where you're +500g @ 14m ({lead_conversion['ahead_games']}g) — tighten mid-game macro & shutdown protection.",
                    }
                )

        avg_deaths = summary["avg_deaths"] or 0.0
        w_deaths = _safe_mean(wins_df, "deaths", 1)
        l_deaths = _safe_mean(losses_df, "deaths", 1)
        if avg_deaths <= 4.2:
            strengths.append(
                {
                    "title": "Disciplined Positioning",
                    "detail": f"Low average deaths ({avg_deaths}/game) with a {summary['avg_kda']} KDA keeps your uptime high.",
                }
            )
        elif avg_deaths >= 6.0:
            weaknesses.append(
                {
                    "title": "High Death Count",
                    "detail": f"Averaging {avg_deaths} deaths/game (jumping to {l_deaths} in losses vs {w_deaths} in wins). Track enemy jungler and avoid forcing when behind.",
                }
            )
        elif w_deaths is not None and l_deaths is not None and (l_deaths - w_deaths) >= 2.2:
            weaknesses.append(
                {
                    "title": "Deaths Spike in Losses",
                    "detail": f"Your deaths climb from {w_deaths}/g in wins to {l_deaths}/g in losses — playing from behind is a key improvement area.",
                }
            )

        roam_strength_threshold = 3.0 if is_support else 2.0
        if (summary["avg_roam_takedowns"] or 0) >= roam_strength_threshold:
            strengths.append(
                {
                    "title": "High Map & Roam Pressure",
                    "detail": f"You generate {summary['avg_roam_takedowns']} roam takedowns/game (4m–20m), translating lane priority across the map.",
                }
            )
        elif not is_support and primary_role in ("TOP", "MIDDLE") and (summary["avg_roam_takedowns"] or 0) < 0.8 and games >= 3:
            weaknesses.append(
                {
                    "title": "Low Early Map Impact",
                    "detail": f"Only {summary['avg_roam_takedowns']} roam takedowns/game (4m–20m). Look for crash-and-roam windows after cannon waves.",
                }
            )

        if (summary["avg_early_solo_deaths"] or 0) >= 0.7:
            weaknesses.append(
                {
                    "title": "Early Solo Deaths (<14m)",
                    "detail": f"Averaging {summary['avg_early_solo_deaths']} solo deaths before 14m. Respect enemy level spikes and key cooldowns.",
                }
            )
        elif (summary["avg_early_solo_kills"] or 0) >= 0.6:
            strengths.append(
                {
                    "title": "1v1 Kill Threat",
                    "detail": f"Averaging {summary['avg_early_solo_kills']} solo kills before 14m.",
                }
            )

        if (summary["avg_impact_score"] or 0) >= 62.0:
            strengths.append(
                {
                    "title": "Consistent Lobby Carry",
                    "detail": f"High {summary['avg_impact_score']}/100 avg Impact Score (Avg Rank #{summary['avg_impact_rank']} out of 10).",
                }
            )

        if (summary["avg_control_wards"] or 0) < 1.0 and games >= 3:
            weaknesses.append(
                {
                    "title": "Low Control Ward Usage",
                    "detail": f"Only {summary['avg_control_wards']} Control Wards bought per game (Vision: {summary['avg_vision_per_min']}/min).",
                }
            )
        elif (summary["avg_vision_per_min"] or 0) >= (1.6 if is_support else 0.95):
            strengths.append(
                {
                    "title": "Strong Vision Control",
                    "detail": f"Solid {summary['avg_vision_per_min']} vision/min and {summary['avg_control_wards']} control wards/game.",
                }
            )

        # Late vs early fade check
        early_b = game_length_buckets[0]
        late_b = game_length_buckets[2]
        if early_b["games"] >= 3 and late_b["games"] >= 3:
            if early_b["win_rate_pct"] - late_b["win_rate_pct"] >= 20.0:
                weaknesses.append(
                    {
                        "title": "Win Rate Drops in Late Game (32m+)",
                        "detail": f"You win {early_b['win_rate_pct']}% of short games (<25m) vs only {late_b['win_rate_pct']}% past 32m. Focus on closing faster or late teamfight spacing.",
                    }
                )
            elif late_b["win_rate_pct"] >= 60.0:
                strengths.append(
                    {
                        "title": "Clutch Late-Game Scaling (32m+)",
                        "detail": f"{late_b['win_rate_pct']}% win rate in long games ({late_b['games']}g).",
                    }
                )

        # Opponent matchups for this champion
        opp_df = df[df["opponent_champion_name"].notna()].copy()
        matchups: list[dict[str, Any]] = []
        if not opp_df.empty:
            mg = (
                opp_df.groupby(
                    ["team_position", "opponent_champion_id", "opponent_champion_name", "opponent_icon_url"],
                    as_index=False,
                    dropna=False,
                )
                .agg(
                    games=("match_id", "count"),
                    wins=("win", "sum"),
                    avg_kda=("kda_ratio", "mean"),
                    avg_gold_diff_14=("gold_diff_at_14", "mean"),
                    avg_roams=("roam_takedowns", "mean"),
                    avg_impact_score=("impact_score", "mean"),
                )
            )
            mg["win_rate_pct"] = (100.0 * mg["wins"] / mg["games"]).round(1)
            mg["avg_kda"] = mg["avg_kda"].round(2)
            mg["avg_gold_diff_14"] = mg["avg_gold_diff_14"].round(0)
            mg["avg_roams"] = mg["avg_roams"].round(1)
            mg["avg_impact_score"] = mg["avg_impact_score"].round(1)
            mg = mg.sort_values(["games", "win_rate_pct"], ascending=[False, False])
            matchups = _clean_records(mg)

        recent_rows = _clean_records(df.sort_values("game_creation_ts", ascending=False).head(15))
        recent_matches = _enrich_match_items(recent_rows, item_map)

        return {
            "champion": champ,
            "role": role or "ALL",
            "summary": summary,
            "strengths": strengths[:5],
            "weaknesses": weaknesses[:5],
            "win_vs_loss": win_vs_loss,
            "radar": radar,
            "game_length_buckets": game_length_buckets,
            "lead_conversion": lead_conversion,
            "loss_breakdown": loss_breakdown,
            "keystones": keystones_rows,
            "starters": starters_rows,
            "items": items_rows,
            "matchups": matchups,
            "recent_matches": recent_matches,
        }

    # Serve production React build if frontend/dist exists
    dist_dir = PROJECT_ROOT / "frontend" / "dist"
    if dist_dir.exists():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()
