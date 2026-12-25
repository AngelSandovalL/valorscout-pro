# Data Model, ER Diagram & Data Dictionary

This document specifies the complete relational schema implemented in [schema.sql](../sql/schema.sql) and [views.sql](../sql/views.sql). The database uses SQLite 3 with `PRAGMA foreign_keys = ON` and contains **13 tables**, **6 analytical views**, **1 trigger**, and **7 performance indexes** organized across the **Medallion (`Bronze -> Silver -> Gold`)** layers.

---

## 1. Entity-Relationship Diagram (13 Tables)

```mermaid
erDiagram
    raw_matches ||--o| raw_timelines : "match_id (CASCADE)"
    raw_matches ||--o| fact_matches : "match_id (CASCADE)"

    fact_matches ||--|{ fact_match_participants : "match_id (CASCADE)"
    dim_champions ||--o{ fact_match_participants : "champion_id"
    dim_champions ||--o{ fact_match_participants : "opponent_champion_id"
    accounts ||--o{ fact_rank_snapshots : "puuid (CASCADE)"

    fact_match_participants ||--o| fact_lane_timeline : "(match_id, puuid) CASCADE"
    fact_match_participants ||--o| gold_match_reviews : "(match_id, puuid) CASCADE"
    fact_match_participants ||--o| dismissed_match_reviews : "(match_id, puuid) CASCADE"

    dim_champions ||--o{ gold_matchup_guides : "my_champion_id"
    dim_champions ||--o{ gold_matchup_guides : "enemy_champion_id"

    accounts ||..o{ fact_match_participants : "logical join on puuid"
    dim_runes ||..o{ fact_match_participants : "logical join on keystone_rune_id"
    dim_items ||..o{ fact_match_participants : "logical join on item0..6 / role_bound_item"
    dim_runes ||..o{ gold_matchup_guides : "logical join on recommended_keystone_id"

    raw_matches {
        TEXT match_id PK
        TEXT routing_region
        TEXT payload_json
        TEXT ingested_at
    }

    raw_timelines {
        TEXT match_id PK,FK
        TEXT payload_json
        TEXT ingested_at
    }

    accounts {
        TEXT puuid PK
        TEXT game_name
        TEXT tag_line
        TEXT platform_region
        TEXT routing_region
        TEXT account_label
        INTEGER is_active
        TEXT created_at
    }

    dim_champions {
        INTEGER champion_id PK
        TEXT champion_key UK
        TEXT name
        TEXT title
        TEXT icon_url
        TEXT ddragon_version
        TEXT updated_at
    }

    dim_items {
        INTEGER item_id PK
        TEXT name
        INTEGER gold_total
        TEXT icon_url
        TEXT ddragon_version
        TEXT updated_at
    }

    dim_runes {
        INTEGER rune_id PK
        INTEGER tree_id
        TEXT tree_name
        TEXT name
        INTEGER is_keystone
        TEXT icon_url
        TEXT ddragon_version
        TEXT updated_at
    }

    fact_matches {
        TEXT match_id PK,FK
        INTEGER queue_id
        TEXT game_version
        TEXT patch
        INTEGER game_creation_ts
        INTEGER game_duration_sec
        INTEGER winning_team_id
        INTEGER is_remake
        TEXT transformed_at
    }

    fact_match_participants {
        TEXT match_id PK,FK
        TEXT puuid PK
        TEXT riot_id_name
        INTEGER participant_id
        INTEGER team_id
        INTEGER is_tracked_account
        INTEGER champion_id FK
        TEXT team_position
        TEXT opponent_puuid
        INTEGER opponent_champion_id FK
        INTEGER win
        INTEGER kills
        INTEGER deaths
        INTEGER assists
        INTEGER cs_total
        INTEGER gold_earned
        INTEGER total_damage_to_champions
        INTEGER damage_to_objectives
        INTEGER damage_to_turrets
        INTEGER vision_score
        INTEGER control_wards_bought
        REAL kill_participation
        INTEGER keystone_rune_id
        INTEGER starting_item_id
        INTEGER role_bound_item
        REAL impact_score
        INTEGER impact_rank
        TEXT game_classification
    }

    fact_lane_timeline {
        TEXT match_id PK,FK
        TEXT puuid PK,FK
        INTEGER gold_at_14
        INTEGER xp_at_14
        INTEGER cs_at_14
        INTEGER gold_diff_at_14
        INTEGER xp_diff_at_14
        INTEGER cs_diff_at_14
        INTEGER early_solo_kills
        INTEGER early_solo_deaths
        INTEGER roam_kills
        INTEGER roam_assists
        INTEGER first_tower_sec
    }

    fact_rank_snapshots {
        INTEGER snapshot_id PK
        TEXT puuid FK
        TEXT queue_type
        TEXT tier
        TEXT division
        INTEGER league_points
        INTEGER absolute_lp
        INTEGER wins
        INTEGER losses
        TEXT captured_at
    }

    gold_matchup_guides {
        INTEGER guide_id PK
        INTEGER my_champion_id FK
        TEXT my_role
        INTEGER enemy_champion_id FK
        TEXT difficulty_tier
        TEXT enemy_key_cooldowns
        INTEGER recommended_keystone_id
        TEXT recommended_secondary_tree
        TEXT recommended_summoners
        TEXT recommended_starting_item
        TEXT early_game_plan
        TEXT mid_game_plan
        TEXT late_game_plan
        TEXT core_build_notes
        TEXT situational_items_notes
        TEXT created_at
        TEXT updated_at
    }

    gold_match_reviews {
        INTEGER review_id PK
        TEXT match_id FK
        TEXT puuid FK
        TEXT laning_outcome
        TEXT trading_execution
        TEXT roaming_impact
        TEXT biggest_reason
        TEXT match_note
        INTEGER appended_to_guide
        TEXT reviewed_at
    }

    dismissed_match_reviews {
        TEXT match_id PK,FK
        TEXT puuid PK,FK
        TEXT dismissed_at
    }
```

> **Note on Solid vs. Dashed Relationships:** Solid lines denote enforced SQLite `FOREIGN KEY` constraints. Dashed lines denote **logical joins** used intentionally so item/rune removals across League patches never break historical match ingestion and untracked lobby teammates do not need rows in `accounts`.

---

## 2. Gold SQL Views Lineage (6 Views)

All 6 views are defined in [views.sql](../sql/views.sql) and rebuilt idempotently on every application start via `init_database()`.

```mermaid
flowchart LR
    subgraph SilverTables["Silver Tables"]
        FMP["fact_match_participants"]
        FM["fact_matches"]
        ACC["accounts\n(is_active = 1)"]
        DC["dim_champions"]
        DR["dim_runes"]
        DI["dim_items"]
        FLT["fact_lane_timeline"]
        FRS["fact_rank_snapshots"]
    end

    subgraph GoldTables["Gold Tables"]
        GMR["gold_match_reviews"]
        DMR["dismissed_match_reviews"]
        GMG["gold_matchup_guides"]
    end

    subgraph Views["Gold Analytical Views"]
        V1["vw_tracked_matches\n(Base enriched personal feed)"]
        V2["vw_matchup_summary\n(Stats + Manual Guide union)"]
        V3["vw_pending_reviews\n(Unreviewed, non-dismissed queue)"]
        V4["vw_matchup_best_keystones\n(WR by keystone per matchup)"]
        V5["vw_matchup_best_starters\n(WR by starting item per matchup)"]
        V6["vw_latest_ranks\n(ROW_NUMBER latest rank per queue)"]
    end

    FMP --> V1
    FM --> V1
    ACC --> V1
    DC --> V1
    DR --> V1
    DI --> V1
    FLT --> V1
    GMR --> V1
    DMR --> V1

    V1 --> V2
    GMG --> V2
    DC --> V2
    V1 --> V3
    V1 --> V4
    V1 --> V5

    FRS --> V6
    ACC --> V6
```

### View Summaries

| View Name | Primary Consumers | Key Logic & Filtering |
| :--- | :--- | :--- |
| `vw_tracked_matches` | All API endpoints, CLI `--summary`, `inspect_match.py` | Joins `fact_match_participants` with `fact_matches`, `accounts`, `dim_champions` (self + opponent), `fact_lane_timeline`, `dim_runes`, `dim_items`, `gold_match_reviews`, and `dismissed_match_reviews`. Filters strictly on `a.is_active = 1`, `p.is_tracked_account = 1`, and `m.is_remake = 0`. Computes `queue_name`, `kda_ratio`, `cs_per_min`, `dmg_per_min`, and `is_review_dismissed`. |
| `vw_matchup_summary` | Analytical SQL queries & matchup reporting | Full outer-style `UNION` of `(my_champion_id, my_role, enemy_champion_id)` pairs from `vw_tracked_matches` and `gold_matchup_guides`, combining aggregated match telemetry with curated guide text. |
| `vw_pending_reviews` | `get_db_stats()`, Review Queue badge count | Selects rows from `vw_tracked_matches` where `review_id IS NULL AND is_review_dismissed = 0`, ordered newest first (`game_creation_ts DESC`). |
| `vw_matchup_best_keystones` | Historical setup analysis | Groups `vw_tracked_matches` by `(champion_id, team_position, opponent_champion_id, keystone_rune_id)` to compute `games`, `wins`, and `win_rate_pct`. |
| `vw_matchup_best_starters` | Historical setup analysis | Groups `vw_tracked_matches` by `(champion_id, team_position, opponent_champion_id, starting_item_id)` to compute `games`, `wins`, and `win_rate_pct`. |
| `vw_latest_ranks` | Climb Analytics rank cards, CLI `--summary` | Uses `ROW_NUMBER() OVER (PARTITION BY puuid, queue_type ORDER BY captured_at DESC, snapshot_id DESC)` over `fact_rank_snapshots` joined to active accounts (`a.is_active = 1`) and computes `ranked_win_rate_pct`. |

---

## 3. Complete Data Dictionary

### 3.1 Bronze Layer

#### `raw_matches`
Stores raw Match-V5 JSON payloads as an immutable reprocessing archive.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `match_id` | `TEXT` | `PRIMARY KEY` | Riot match identifier (e.g., `LA1_1584201234`, `NA1_5123456789`). |
| `routing_region` | `TEXT` | `NOT NULL` | Regional Riot routing cluster (`americas`, `europe`, `asia`, `sea`). |
| `payload_json` | `TEXT` | `NOT NULL` | Serialized JSON response from `/lol/match/v5/matches/{matchId}`. |
| `ingested_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of initial Bronze capture. |

#### `raw_timelines`
Stores raw Match-V5 Timeline JSON payloads (minute-by-minute participant frames and combat/item/building events).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `match_id` | `TEXT` | `PRIMARY KEY`, `FK -> raw_matches(match_id) ON DELETE CASCADE` | Riot match identifier. |
| `payload_json` | `TEXT` | `NOT NULL` | Serialized JSON response from `/lol/match/v5/matches/{matchId}/timeline`. |
| `ingested_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of timeline capture. |

---

### 3.2 Silver Layer — Dimensions

#### `accounts`
Registry of tracked Riot accounts (main, smurfs, or friend accounts).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `puuid` | `TEXT` | `PRIMARY KEY` | Permanent 78-character Riot PUUID (or `DEMO_*` for synthetic test accounts). |
| `game_name` | `TEXT` | `NOT NULL`, `UNIQUE(game_name, tag_line, platform_region)` | Riot ID game name (before `#`). |
| `tag_line` | `TEXT` | `NOT NULL`, `UNIQUE(...)` | Riot ID tag line (after `#`). |
| `platform_region` | `TEXT` | `NOT NULL`, `UNIQUE(...)` | Platform shard (`NA1`, `LA1`, `LA2`, `EUW1`, `KR`, etc.). |
| `routing_region` | `TEXT` | `NOT NULL` | Regional cluster derived from `PLATFORM_TO_ROUTING`. |
| `account_label` | `TEXT` | Nullable | Optional display nickname (e.g., `Main`, `Mid Smurf`). |
| `is_active` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))` | `1` = synced and visible in Gold views; `0` = paused and hidden. |
| `created_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Registration timestamp. |

#### `dim_champions`
Static champion catalog synchronized from Riot Data Dragon.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `champion_id` | `INTEGER` | `PRIMARY KEY` | Riot numeric champion key (e.g., `133` = Quinn). |
| `champion_key` | `TEXT` | `NOT NULL UNIQUE` | Data Dragon string key (e.g., `Quinn`, `MonkeyKing`). |
| `name` | `TEXT` | `NOT NULL` | Human-readable display name (e.g., `Wukong`). |
| `title` | `TEXT` | Nullable | Champion epithet (e.g., `Demacia's Wings`). |
| `icon_url` | `TEXT` | Nullable | Full Data Dragon square portrait URL. |
| `ddragon_version` | `TEXT` | `NOT NULL` | Data Dragon patch version (or `fallback` if auto-created during Silver parse). |
| `updated_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Last static sync timestamp. |

#### `dim_items`
Static item catalog synchronized from Riot Data Dragon.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `item_id` | `INTEGER` | `PRIMARY KEY` | Riot numeric item ID (e.g., `3142` = Youmuu's Ghostblade, `1086` = Doran's Bow). |
| `name` | `TEXT` | `NOT NULL` | Item display name. |
| `gold_total` | `INTEGER` | Nullable | Total recipe gold cost (used to filter completed items `>= 2000g`). |
| `icon_url` | `TEXT` | Nullable | Data Dragon item icon URL. |
| `ddragon_version` | `TEXT` | `NOT NULL` | Data Dragon patch version. |
| `updated_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Last static sync timestamp. |

#### `dim_runes`
Static rune trees, keystones, and sub-runes synchronized from `runesReforged.json`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `rune_id` | `INTEGER` | `PRIMARY KEY` | Riot rune perk ID (e.g., `8005` = Press the Attack). |
| `tree_id` | `INTEGER` | `NOT NULL` | Parent style ID (e.g., `8000` = Precision). |
| `tree_name` | `TEXT` | `NOT NULL` | Style display name (`Precision`, `Domination`, `Sorcery`, `Resolve`, `Inspiration`). |
| `name` | `TEXT` | `NOT NULL` | Rune display name. |
| `is_keystone` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (is_keystone IN (0, 1))` | `1` if slot index 0 (keystone), `0` for minor runes. |
| `icon_url` | `TEXT` | Nullable | Data Dragon rune icon URL. |
| `ddragon_version` | `TEXT` | `NOT NULL` | Data Dragon patch version. |
| `updated_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Last static sync timestamp. |

---

### 3.3 Silver Layer — Facts

#### `fact_matches`
One row per transformed 5v5 match.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `match_id` | `TEXT` | `PRIMARY KEY`, `FK -> raw_matches(match_id) ON DELETE CASCADE` | Match identifier. |
| `queue_id` | `INTEGER` | `NOT NULL` | Riot queue ID (`420` Solo/Duo, `440` Flex, `400` Draft, `490` Swiftplay, `430` Blind, `450` ARAM, `700` Clash). |
| `game_version` | `TEXT` | `NOT NULL` | Full Riot client build string (e.g., `16.23.636.9832`). |
| `patch` | `TEXT` | `NOT NULL` | Extracted `Major.Minor` patch (e.g., `16.23`). |
| `game_creation_ts` | `INTEGER` | `NOT NULL` | Match start timestamp in Unix epoch milliseconds. |
| `game_duration_sec` | `INTEGER` | `NOT NULL` | Match duration in seconds (legacy ms payloads normalized by `// 1000`). |
| `winning_team_id` | `INTEGER` | `CHECK (winning_team_id IN (100, 200))` | Winning side (`100` = Blue, `200` = Red). |
| `is_remake` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (is_remake IN (0, 1))` | `1` if `duration < 300s` OR (`gameEndedInEarlySurrender` AND `duration < 360s`). |
| `transformed_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Silver transformation timestamp. |

#### `fact_match_participants`
10 rows per 5v5 match (all players in the lobby, enabling full 10-player Impact Score ranking and scoreboards).

| Column Group | Columns | Constraints & Notes |
| :--- | :--- | :--- |
| **Keys & Identity** | `match_id`, `puuid`, `riot_id_name`, `participant_id` (`1..10`), `team_id` (`100`/`200`), `is_tracked_account` (`0`/`1`) | `PK(match_id, puuid)`, `UNIQUE(match_id, participant_id)`, `FK(match_id) -> fact_matches ON DELETE CASCADE`. |
| **Matchup Context** | `champion_id`, `team_position`, `opponent_puuid`, `opponent_champion_id`, `win` (`0`/`1`) | `team_position IN ('TOP','JUNGLE','MIDDLE','BOTTOM','UTILITY','UNKNOWN')`; FKs on `champion_id` and `opponent_champion_id` -> `dim_champions`. |
| **Combat & Macro** | `kills`, `deaths`, `assists`, `cs_total`, `gold_earned`, `total_damage_to_champions`, `damage_to_objectives`, `damage_to_turrets`, `vision_score`, `control_wards_bought`, `kill_participation` (`0.0..1.0`) | `cs_total = totalMinionsKilled + neutralMinionsKilled`. |
| **Build & Runes** | `keystone_rune_id`, `primary_tree_id`, `secondary_tree_id`, `summoner1_id`, `summoner2_id`, `starting_item_id`, `item0..item5`, `item6` (trinket), `role_bound_item` (Season 16 7th boots slot) | Empty Riot item `0` values are cleaned to `NULL`. |
| **Qualification** | `impact_score` (`0..100`), `impact_rank` (`1..10`), `game_classification` | Computed across all 10 lobby participants by `src/etl/impact_score.py`. |

#### `fact_lane_timeline`
Minute-14 laning benchmarks and coordinate-based roam metrics per `(match_id, puuid)`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `match_id`, `puuid` | `TEXT` | `PK(match_id, puuid)`, `FK -> fact_match_participants ON DELETE CASCADE` | Participant match reference. |
| `gold_at_14`, `xp_at_14`, `cs_at_14` | `INTEGER` | Nullable | Snapshot at frame 14 (or final frame if game ended between 10m and 14m). |
| `gold_diff_at_14`, `xp_diff_at_14`, `cs_diff_at_14` | `INTEGER` | Nullable | Player's `@14m` metric minus lane opponent's `@14m` metric. |
| `early_solo_kills`, `early_solo_deaths` | `INTEGER` | `NOT NULL DEFAULT 0` | Unassisted champion kills/deaths (`assistingParticipantIds` empty) before `14:00` (`<= 840,000 ms`). |
| `roam_kills`, `roam_assists` | `INTEGER` | `NOT NULL DEFAULT 0` | Kills/assists between `4:00` and `20:00` outside home lane bounds and outside base fountains (`TOP`/`MIDDLE`/`BOTTOM`/`UTILITY`; Supports use `BOTTOM` lane bounds). |
| `first_tower_sec` | `INTEGER` | Nullable | Match second when the participant's team destroyed their first turret. |

#### `fact_rank_snapshots`
Time-series ranked LP progression captured via Riot League-V4.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `snapshot_id` | `INTEGER` | `PRIMARY KEY` | Auto-incrementing snapshot ID. |
| `puuid` | `TEXT` | `NOT NULL`, `FK -> accounts(puuid) ON DELETE CASCADE` | Tracked account PUUID. |
| `queue_type` | `TEXT` | `CHECK (queue_type IN ('RANKED_SOLO_5x5', 'RANKED_FLEX_SR'))` | Ranked queue identifier. |
| `tier` | `TEXT` | `CHECK (tier IN ('IRON',...,'CHALLENGER'))` | Ranked tier. |
| `division` | `TEXT` | `CHECK (division IS NULL OR division IN ('I','II','III','IV'))` | `NULL` for Master, Grandmaster, and Challenger. |
| `league_points` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (league_points >= 0)` | Current LP within division/apex tier. |
| `absolute_lp` | `INTEGER` | `NOT NULL DEFAULT 0` | Continuous linear LP score for plotting climb charts across tier promotions. |
| `wins`, `losses` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` | Cumulative seasonal ranked wins and losses at capture time. |
| `captured_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Capture timestamp (deduplicated on unchanged `(tier, division, lp, wins, losses)`). |

---

### 3.4 Gold Layer — Curated Knowledge & Reviews

#### `gold_matchup_guides`
User-curated, live-editable tactical matchup handbook keyed by `(my_champion_id, my_role, enemy_champion_id)`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `guide_id` | `INTEGER` | `PRIMARY KEY` | Surrogate guide ID. |
| `my_champion_id` | `INTEGER` | `NOT NULL`, `FK -> dim_champions`, `UNIQUE(my_champion_id, my_role, enemy_champion_id)` | Player's champion ID. |
| `my_role` | `TEXT` | `CHECK (my_role IN ('TOP','JUNGLE','MIDDLE','BOTTOM','UTILITY'))` | Lane/role assignment. |
| `enemy_champion_id` | `INTEGER` | `NOT NULL`, `FK -> dim_champions` | Enemy lane opponent champion ID. |
| `difficulty_tier` | `TEXT` | `NOT NULL DEFAULT 'Medium' CHECK (difficulty_tier IN ('Easy','Medium','Hard'))` | Matchup threat classification. |
| `enemy_key_cooldowns` | `TEXT` | Nullable | Loading-screen danger callout text. |
| `recommended_keystone_id` | `INTEGER` | Nullable | Logical join to `dim_runes(rune_id)`. |
| `recommended_secondary_tree` | `TEXT` | Nullable | Free-text secondary runes (parsed by `assets.py` for icons). |
| `recommended_summoners` | `TEXT` | Nullable | Summoner spell recommendation (e.g., `Flash / Ignite`). |
| `recommended_starting_item` | `TEXT` | Nullable | Starting item text (e.g., `Doran's Blade`). |
| `early_game_plan`, `mid_game_plan`, `late_game_plan` | `TEXT` | Nullable | Phase-by-phase tactical plan (`Lv 1-5`, `Lv 6-13`, `Lv 14+`). Appended post-match takeaways are added under `Match Takeaways:` in `early_game_plan`. |
| `core_build_notes`, `situational_items_notes` | `TEXT` | Nullable | Item build paths (parsed by `assets.py` for Data Dragon item icons). |
| `created_at`, `updated_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Maintained automatically by `trg_guides_updated_at`. |

#### `gold_match_reviews`
Structured 5-question post-match self-audits enforcing enum integrity via SQL `CHECK` constraints.

| Column | Type | Allowed Values / Constraints |
| :--- | :--- | :--- |
| `review_id` | `INTEGER` | `PRIMARY KEY` |
| `match_id`, `puuid` | `TEXT` | `UNIQUE(match_id, puuid)`, `FK -> fact_match_participants ON DELETE CASCADE` |
| `laning_outcome` | `TEXT` | `'Won Hard'`, `'Slight Lead'`, `'Even'`, `'Slight Behind'`, `'Lost Hard'` |
| `trading_execution` | `TEXT` | `'Followed Plan'`, `'Misused Key Cooldown'`, `'Got Out-Sustained/Poked'`, `'Ganked/Camped'` |
| `roaming_impact` | `TEXT` | `'Great Roams'`, `'Roamed & Lost Waves/Plates'`, `'Stayed in Lane Too Long'`, `'N/A'` |
| `biggest_reason` | `TEXT` | `'My Lane/Roam Snowball'`, `'My Macro/Positioning Mistake'`, `'Team/Jungle Diff'`, `'Bad Build/Runes'` |
| `match_note` | `TEXT` | Free-text personal takeaway. |
| `appended_to_guide` | `INTEGER` | `0` or `1` — indicates whether `match_note` was appended to `gold_matchup_guides`. |
| `reviewed_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` |

#### `dismissed_match_reviews`
Tracks historical matches cleared from the Review Queue backlog without writing synthetic rows to `gold_match_reviews`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `match_id`, `puuid` | `TEXT` | `PK(match_id, puuid)`, `FK -> fact_match_participants ON DELETE CASCADE` | Dismissed match participant pair. |
| `dismissed_at` | `TEXT` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Timestamp of backlog dismissal. |

---

## 4. Trigger, Indexes & Schema Evolution

### Trigger
- **`trg_guides_updated_at`:** Fires `AFTER UPDATE ON gold_matchup_guides` whenever `NEW.updated_at = OLD.updated_at`, refreshing `updated_at = CURRENT_TIMESTAMP`.

### Performance Indexes (7)

| Index Name | Table | Columns | Query Pattern Accelerated |
| :--- | :--- | :--- | :--- |
| `idx_matches_creation_ts` | `fact_matches` | `(game_creation_ts DESC)` | Chronological match feeds, recent trends, pending review ordering. |
| `idx_matches_queue_patch` | `fact_matches` | `(queue_id, patch)` | Queue-filtered analytics (`420`, `440`, normals, ARAM). |
| `idx_participants_tracked_match` | `fact_match_participants` | `(is_tracked_account, match_id)` | Fast filtering inside `vw_tracked_matches`. |
| `idx_participants_matchup` | `fact_match_participants` | `(is_tracked_account, champion_id, team_position, opponent_champion_id)` | Tab 1 Matchup Guide aggregations and history lookups. |
| `idx_participants_puuid` | `fact_match_participants` | `(puuid)` | Per-account filtering, account activation/deletion, and `scout_account.py`. |
| `idx_rank_snapshots_account_time` | `fact_rank_snapshots` | `(puuid, queue_type, captured_at DESC)` | Deduplication check during League-V4 ingest and `vw_latest_ranks`. |
| `idx_guides_lookup` | `gold_matchup_guides` | `(my_champion_id, my_role, enemy_champion_id)` | Instant lookup and upsert of matchup guides. |

### Additive Migrations & Deletion Cascades
- **Additive Migrations (`src/db/init_db.py`):** `_apply_migrations()` inspects `PRAGMA table_info(fact_match_participants)` and safely executes `ALTER TABLE ... ADD COLUMN` for `riot_id_name` and `role_bound_item` on existing local databases before re-creating views.
- **Account Deletion Cascade (`repository.delete_account`):**
  1. Sets `fact_match_participants.is_tracked_account = 0` for the target `puuid`.
  2. Deletes the account's rows from `gold_match_reviews`, `dismissed_match_reviews`, and `accounts` (which cascades `fact_rank_snapshots`).
  3. Deletes any `raw_matches` where no remaining account in `accounts` appears in `fact_match_participants` (cascading cleanly to `raw_timelines`, `fact_matches`, `fact_match_participants`, and `fact_lane_timeline` while preserving shared duo/flex matches played with other still-tracked accounts).
