# FastAPI REST API Reference

The backend REST API is implemented in [server.py](../src/api/server.py) with Pydantic v2 request models in [schemas.py](../src/api/schemas.py). It exposes **16 REST endpoints** under `/api/*` and mounts the compiled React production bundle (`frontend/dist`) at `/` when present.

---

## 1. Request Lifecycle & Routing Overview

```mermaid
flowchart LR
    Client["React SPA / HTTP Client"] --> CORS["CORSMiddleware\n(localhost/127.0.0.1 :5173, :4173)"]
    CORS --> Router{"Route Prefix"}

    Router -->|"/api/health, /api/meta, /api/settings/*"| Sys["System & Key Management"]
    Router -->|"/api/accounts/*, /api/sync/*"| Sync["Account & Medallion ETL"]
    Router -->|"/api/matchup*"| Guide["Tab 1: Matchup Guide + DDragon Assets"]
    Router -->|"/api/reviews*, /api/matches/*/scoreboard"| Review["Tab 3: Post-Match Reviews"]
    Router -->|"/api/analytics, /api/champion-analytics"| Analyt["Tab 2 & Tab 4: Diagnostics & Mastery Matrix"]
    Router -->|"/*"| Static["StaticFiles\n(frontend/dist SPA)"]

    Sys --> DB[("SQLite DB")]
    Sync --> ETL["RiotAPIClient / ETL Pipeline"] --> DB
    Guide --> Assets["assets.py"] --> DB
    Review --> DB
    Analyt --> Scoring["Pandas + champion_scoring.py"] --> DB
```

### Global Conventions
- **Startup Initialization:** `create_app(db_path)` invokes `init_database(db_path)` before registering routes, guaranteeing tables, additive migrations, and views exist.
- **API Key Resolution Priority:** Explicit payload `api_key` -> in-memory `_SESSION_API_KEY` -> `.env` `RIOT_API_KEY`. Keys returned in responses are masked (`RGAPI-••••••1234`).
- **Queue Filter Parsing (`queue_ids`):** Accepts `"ALL"` (or omitted) for all queues, or a comma-separated list of integer Riot queue IDs (e.g., `"420,440"`, `"400,490,430,700"`).
- **Account Filter Parsing (`puuids`):** Comma-separated list of active account PUUIDs (omitted = all active accounts).
- **Item Enrichment (`_enrich_match_items`):** Attaches an ordered `items` array covering `item0..item5`, Season 16 `role_bound_item` (`is_role_bound: true`), and `item6` (`is_trinket: true`).
- **JSON Safety:** `_clean_records()` converts Pandas `NaN`/`NA` values to JSON `null` (`None`).
- **OpenAPI Docs:** Interactive Swagger UI is auto-served at `http://127.0.0.1:8000/docs`.

---

## 2. Endpoint Summary Matrix (16 Endpoints)

| Domain | Method | Path | Purpose |
| :--- | :---: | :--- | :--- |
| **System** | `GET` | `/api/health` | Liveness check, DB stats, masked API key status. |
| **System** | `GET` | `/api/meta` | Bootstrap payload: champions, keystones, accounts, regions, roles, review enums. |
| **Settings** | `POST` | `/api/settings/api-key` | Set session Riot API key and optionally persist to local `.env`. |
| **Accounts** | `POST` | `/api/accounts` | Resolve Riot ID (`GameName#TAG`) via Account-V1 and register PUUID. |
| **Accounts** | `PATCH` | `/api/accounts/{puuid}` | Activate or deactivate an account (non-destructive visibility toggle). |
| **Accounts** | `DELETE` | `/api/accounts/{puuid}` | Delete account, its reviews/rank snapshots, and unshared orphan matches. |
| **Sync / ETL** | `POST` | `/api/sync/static` | Sync latest Data Dragon champions, items, and runes into Silver dims. |
| **Sync / ETL** | `POST` | `/api/sync/refresh` | Run full `Data Dragon -> League-V4 -> Bronze -> Silver` ETL refresh. |
| **Matchup Guide** | `GET` | `/api/matchup` | Fetch combined manual guide, resolved DDragon icons, SQL stats, best setups, and history. |
| **Matchup Guide** | `PUT` | `/api/matchup/guide` | Create or update a `gold_matchup_guides` entry and return resolved icons. |
| **Reviews** | `GET` | `/api/reviews` | List `pending` or `reviewed` matches with counts and enriched items. |
| **Reviews** | `GET` | `/api/matches/{match_id}/scoreboard` | Fetch full 10-player scoreboard with Impact Score, rank, and `@14m` diffs. |
| **Reviews** | `POST` | `/api/reviews` | Upsert a 5-question post-match review and optionally append note to guide. |
| **Reviews** | `POST` | `/api/reviews/dismiss-pending` | Non-destructively dismiss pending review backlog into `dismissed_match_reviews`. |
| **Climb Analytics** | `GET` | `/api/analytics` | KPIs, LP climb history, 4-Quadrant Mastery Matrix, champion pool, matchups, trends, review correlations. |
| **Champion Lab** | `GET` | `/api/champion-analytics` | Deep single-champion diagnostics: strengths/weaknesses, 6-pillar radar, win-vs-loss gaps, lead conversion, builds, opponents. |

---

## 3. Detailed Endpoint Specifications

### 3.1 System & Configuration

#### `GET /api/health`
Returns service health and high-level table counts.
- **Response (`200 OK`):**
  ```json
  {
    "status": "ok",
    "db_path": "/path/to/data/lol_guide.db",
    "stats": {
      "champions": 170,
      "accounts": 1,
      "raw_matches": 450,
      "tracked_matches": 438,
      "pending_reviews": 12,
      "guides": 70
    },
    "has_api_key": true,
    "api_key_preview": "RGAPI-••••••a1b2"
  }
  ```

#### `GET /api/meta`
Called once on SPA mount (and after account/sync mutations) to hydrate dropdowns and enums.
- **Response (`200 OK`):** `{ champions[], keystones[], accounts[], stats, has_api_key, api_key_preview, regions[], roles[], difficulty_tiers[], review_options: { laning_outcomes[], trading_executions[], roaming_impacts[], biggest_reasons[] } }`.

#### `POST /api/settings/api-key`
Updates the active Riot Developer token without restarting the server.
- **Request Body (`ApiKeyUpdateRequest`):**
  | Field | Type | Default | Constraints |
  | :--- | :--- | :--- | :--- |
  | `api_key` | `string` | Required | `min_length=5` |
  | `save_to_env` | `boolean` | `true` | Writes/updates `RIOT_API_KEY=` in `.env` when `true`. |
- **Response (`200 OK`):** `{ has_api_key, api_key_preview, saved_to_env }`.

---

### 3.2 Accounts & ETL Sync

#### `POST /api/accounts`
Looks up a Riot ID via Account-V1 (`routing_region` derived from `platform_region`) and upserts `accounts`. Also sets `is_tracked_account = 1` on any previously ingested matches containing that PUUID.
- **Request Body (`AddAccountRequest`):** `game_name`, `tag_line`, `platform_region`, optional `account_label`, optional `api_key`.
- **Response (`200 OK`):** `{ account: { puuid, game_name, tag_line, platform_region, routing_region, account_label } }`.
- **Errors:** `400 Bad Request` on invalid region or Riot API error.

#### `PATCH /api/accounts/{puuid}`
Toggles `accounts.is_active` and `fact_match_participants.is_tracked_account` atomically.
- **Request Body (`ToggleAccountRequest`):** `{ "is_active": true | false }`.
- **Response (`200 OK`):** `{ puuid, is_active }`.

#### `DELETE /api/accounts/{puuid}`
Deletes the account, its reviews, dismissed reviews, rank snapshots (via FK cascade), and any `raw_matches` exclusive to that account.
- **Response (`200 OK`):** `{ deleted, accounts_deleted, orphan_matches_deleted }`.

#### `POST /api/sync/static`
Fetches latest Riot Data Dragon JSON catalogs (no API key needed) and upserts `dim_champions`, `dim_items`, and `dim_runes`.
- **Response (`200 OK`):** `{ version, champions, items, runes }`.
- **Errors:** `502 Bad Gateway` if Data Dragon is unreachable.

#### `POST /api/sync/refresh`
Executes `run_refresh_pipeline()` across all active non-demo accounts.
- **Request Body (`RefreshRequest`):**
  | Field | Type | Default | Constraints |
  | :--- | :--- | :--- | :--- |
  | `count_per_queue` | `integer` | `20` | `1 <= count <= 200` |
  | `queue_id` | `integer \| null` | `null` | Single queue filter (e.g., `420`); omit for all queues. |
  | `api_key` | `string \| null` | `null` | Optional per-request token override. |
  | `sync_ddragon` | `boolean` | `false` | Force Data Dragon refresh even if `dim_champions` is populated. |
- **Response (`200 OK`):** `{ summary: { static_sync, rank_snapshots, bronze, silver, errors[] }, stats }`.
- **Errors:** Propagates Riot HTTP status (`401`, `403`, `404`, `429`), `400`, or `500`.

---

### 3.3 Tab 1 — Live Matchup Guide

#### `GET /api/matchup`
- **Query Parameters:** `my_champion_id` *(int, required)*, `my_role` *(str, required)*, `enemy_champion_id` *(int, required)*, `queue_ids` *(str, optional)*.
- **Response (`200 OK`):**
  - `my_champion`, `enemy_champion`, `my_role`
  - `guide`: `gold_matchup_guides` record (or `null`)
  - `resolved_assets`: `{ keystone, runes[], summoners[], starting_items[], core_items[], situational_items[] }` resolved by `src/db/assets.py`
  - `stats`: aggregated KPIs (`games_played`, `wins`, `win_rate_pct`, KDA, `@14m` diffs, solo K/D, roams, KP%, first tower min, DPM, objective dmg, Impact Score & Rank)
  - `best_setups`: top 3 `keystones`, top 3 `starters`, top 6 `winning_items` (`gold_total >= 2000`)
  - `history`: chronological list of tracked matches vs. this enemy with enriched `items[]`
- **Errors:** `404 Not Found` if either champion ID is missing from `dim_champions`.

#### `PUT /api/matchup/guide`
- **Request Body (`MatchupGuideUpsertRequest`):** `my_champion_id`, `my_role` (`TOP|JUNGLE|MIDDLE|BOTTOM|UTILITY`), `enemy_champion_id`, `difficulty_tier` (`Easy|Medium|Hard`), `enemy_key_cooldowns`, `recommended_keystone_id`, `recommended_secondary_tree`, `recommended_summoners`, `recommended_starting_item`, `early_game_plan`, `mid_game_plan`, `late_game_plan`, `core_build_notes`, `situational_items_notes`.
- **Response (`200 OK`):** `{ guide, resolved_assets }`.

---

### 3.4 Tab 3 — Post-Match Review Queue

#### `GET /api/reviews`
- **Query Parameters:** `status` (`pending` | `reviewed`, default `pending`), `champion_id` *(optional)*, `role` *(optional)*, `queue_ids` *(optional)*, `puuids` *(optional)*, `limit` (`1..200`, default `60`).
- **Response (`200 OK`):** `{ matches[], pending_count, reviewed_count }`.

#### `GET /api/matches/{match_id}/scoreboard`
- **Response (`200 OK`):** `{ match_id, participants[] }` — all 10 lobby players sorted by `team_id ASC` and standard role order (`TOP -> JUNGLE -> MIDDLE -> BOTTOM -> UTILITY`), including `impact_score`, `impact_rank`, `game_classification`, `@14m` diffs, and roams.
- **Errors:** `404 Not Found` if `match_id` does not exist in Silver.

#### `POST /api/reviews`
- **Request Body (`MatchReviewUpsertRequest`):** `match_id`, `puuid`, `laning_outcome`, `trading_execution`, `roaming_impact`, `biggest_reason`, `match_note`, `append_to_guide` *(bool)*, optional `champion_id`, `team_position`, `opponent_champion_id`.
- **Side Effects:** Upserts `gold_match_reviews`, deletes any prior dismissal from `dismissed_match_reviews`, and if `append_to_guide == true` with valid matchup context, appends a dated bullet (`- [YYYY-MM-DD] <note>`) to `gold_matchup_guides.early_game_plan` (creating a guide stub if none exists).
- **Response (`200 OK`):** `{ saved: true, appended_to_guide, stats }`.

#### `POST /api/reviews/dismiss-pending`
- **Query Parameters:** optional `champion_id`, `role`, `queue_ids`.
- **Response (`200 OK`):** `{ dismissed, stats }`.

---

### 3.5 Tab 4 — Multi-Account Climb Analytics

#### `GET /api/analytics`
- **Query Parameters:** optional `champion_id`, `role`, `queue_ids`, `puuids`.
- **Response (`200 OK`):**
  - `kpis`: `{ games, wins, losses, win_rate_pct, avg_kda, avg_gold_diff_14, avg_impact_score, avg_roam_takedowns }`
  - `latest_ranks`: latest `vw_latest_ranks` cards filtered by `puuids`
  - `rank_history`: `{ RANKED_SOLO_5x5[], RANKED_FLEX_SR[] }` time-series snapshots
  - `champion_breakdown`: per `(champion, role)` summary enriched with `mastery_score`, `quadrant`, `deserved_wr`, `bayes_wr`, `delta_impact`, `top4_pct`, `confidence`
  - `champion_matrix`: full `ChampionScore` array powering `QuadrantMatrixCard` (computed on full account/queue pool for unbiased role baselines, then optionally filtered by `role`)
  - `best_matchups` / `worst_matchups`: top 10 highest and lowest win-rate opponent matchups
  - `match_trends`: last 40 chronological matches (`impact_score`, `gold_diff_at_14`, `roam_takedowns`, `game_classification`)
  - `review_correlations`: win rate & share of reviewed losses grouped by `trading_execution`, `roaming_impact`, and `biggest_reason`

---

### 3.6 Tab 2 — Champion Lab Diagnostics

#### `GET /api/champion-analytics`
- **Query Parameters:** `champion_id` *(int, required)*, optional `role`, `queue_ids`, `puuids`.
- **Response (`200 OK`):**
  - `champion`, `role`, `summary` (22 aggregated metrics)
  - `strengths[]`, `weaknesses[]` (up to 5 automated coach diagnostic cards each)
  - `win_vs_loss[]`: 10-row comparison table (`overall`, `wins`, `losses`, `delta`, `lower_is_better`)
  - `radar[]`: 6-pillar scores (`Laning`, `Survivability`, `Damage`, `Tempo & KP`, `Objectives`, `Vision`) for `overall`, `wins`, and `losses`
  - `game_length_buckets[]`: win rate across `<25m`, `25–32m`, `32m+`
  - `lead_conversion`: win rates when `Ahead (>= +500g)`, `Even`, or `Behind (<= -500g)` at 14m
  - `loss_breakdown[]`: percentage of losses by Silver `game_classification`
  - `keystones[]`, `starters[]`, `items[]` (completed items `>= 2000g`, top 12)
  - `matchups[]`: per-opponent breakdown for this champion
  - `recent_matches[]`: 15 most recent games with enriched items
- **Errors:** `404 Not Found` if `champion_id` is not in `dim_champions`.
