# System Architecture & Data Flows

This document describes the high-level architecture, component boundaries, end-to-end data flows, runtime topology, and key engineering design decisions of **ValorScout Pro**.

---

## 1. Architectural Overview

ValorScout Pro is a local-first, single-user or small-group **full-stack analytics web application** built around two core architectural patterns:

1. **Medallion Lakehouse Architecture (`Bronze -> Silver -> Gold`)** inside SQLite (written in portable ANSI-style SQL for drop-in migration to PostgreSQL).
2. **Unified Monolithic Runtime (FastAPI + React SPA)** where a single Uvicorn/FastAPI process serves both the `/api/*` REST endpoints and the compiled Vite/React static bundle (`frontend/dist`) in production, while supporting hot-reload Vite proxying during development.

### System Component Diagram

```mermaid
flowchart TB
    subgraph External["External Riot Services"]
        RiotAccount["Riot Account-V1\n(Regional: americas/europe/asia/sea)"]
        RiotMatch["Riot Match-V5 & Timeline\n(Regional Routing)"]
        RiotLeague["Riot League-V4 / Summoner-V4\n(Platform: LA1/NA1/EUW1/...)"]
        DDragon["Riot Data Dragon CDN\n(Public Static JSON + Icons)"]
    end

    subgraph Backend["Python Backend (src/)"]
        subgraph ETL["ETL & Analytics Engine (src/etl/)"]
            Client["riot_client.py\nRate-Limited HTTP Client"]
            BronzeIngest["bronze_ingest.py\nStatic, Account, Rank & Raw Match Sync"]
            SilverTx["silver_transform.py\nJSON Parser, @14m Diffs & Roam Detection"]
            Impact["impact_score.py\n10-Player Role-Weighted Grader"]
            Mastery["champion_scoring.py\nEmpirical Bayes Mastery & 4-Quadrant Engine"]
            Orchestrator["pipeline.py\nEnd-to-End Refresh Orchestrator"]
        end

        subgraph DataAccess["Data Access & Assets (src/db/)"]
            InitDB["init_db.py\nIdempotent DDL + Additive Migrations"]
            Repo["repository.py\nParameterized SQL Repository"]
            Assets["assets.py\nData Dragon Text-to-Icon Resolver"]
        end

        subgraph WebAPI["REST API Layer (src/api/)"]
            FastAPI["server.py\nFastAPI App + StaticFiles Mount"]
            Schemas["schemas.py\nPydantic v2 Request Models"]
        end

        CLI["CLI Utilities (src/scripts/)\nrun_etl · scout_account · inspect_match\nimport_quinnad_guide · seed_demo · export_report_pdf"]
    end

    subgraph Storage["SQLite Database (data/lol_guide.db)"]
        Bronze[("Bronze Layer\nraw_matches\nraw_timelines")]
        Silver[("Silver Layer\naccounts · dim_* (3)\nfact_matches · fact_match_participants\nfact_lane_timeline · fact_rank_snapshots")]
        Gold[("Gold Layer\ngold_matchup_guides · gold_match_reviews\ndismissed_match_reviews\n6 Analytical SQL Views")]
    end

    subgraph Frontend["React + TypeScript SPA (frontend/)"]
        Navbar["Navbar + Global Refresh & Settings Modal"]
        FilterBar["Context-Aware FilterBar"]
        Tab1["Tab 1: Matchup Guide"]
        Tab2["Tab 2: Champion Lab"]
        Tab3["Tab 3: Review Queue"]
        Tab4["Tab 4: Climb Analytics + Quadrant Matrix"]
    end

    RiotAccount --> Client
    RiotMatch --> Client
    RiotLeague --> Client
    DDragon --> BronzeIngest
    DDragon -.->|"Direct Icon URLs"| Frontend

    Client --> BronzeIngest
    Orchestrator --> BronzeIngest
    Orchestrator --> SilverTx
    SilverTx --> Impact

    BronzeIngest --> Bronze
    BronzeIngest --> Silver
    Bronze --> SilverTx
    SilverTx --> Silver
    Silver --> Gold

    InitDB --> Storage
    Repo <--> Storage
    Assets --> Silver
    FastAPI --> Schemas
    FastAPI --> Repo
    FastAPI --> Assets
    FastAPI --> Mastery
    FastAPI --> Orchestrator
    CLI --> Orchestrator
    CLI --> Repo
    CLI --> Mastery

    Frontend <-->|"HTTP / JSON (/api/*)"| FastAPI
```

---

## 2. Medallion Data Architecture

The database enforces strict separation between immutable raw captures, normalized relational facts, and curated user/analytical outputs.

```mermaid
flowchart LR
    subgraph B["Bronze Layer (Immutable Raw Store)"]
        B1["raw_matches\nFull Match-V5 JSON"]
        B2["raw_timelines\nFull Timeline JSON"]
    end

    subgraph S["Silver Layer (Normalized Relational Facts & Dims)"]
        S1["Dimensions\naccounts, dim_champions,\ndim_items, dim_runes"]
        S2["Match Facts\nfact_matches,\nfact_match_participants"]
        S3["Timeline & Rank Facts\nfact_lane_timeline,\nfact_rank_snapshots"]
    end

    subgraph G["Gold Layer (Curated Knowledge & Views)"]
        G1["User Curated Tables\ngold_matchup_guides,\ngold_match_reviews,\ndismissed_match_reviews"]
        G2["6 Analytical SQL Views\nvw_tracked_matches,\nvw_matchup_summary,\nvw_pending_reviews, ..."]
    end

    subgraph C["Consumers"]
        C1["FastAPI REST API\n+ Pandas / Mastery Engine"]
        C2["React SPA (4 Tabs)"]
        C3["CLI Scouting &\nForensic Scripts"]
    end

    B -->|"Deterministic Python Transform\n(Reprocessable Offline)"| S
    S -->|"SQL Joins & Aggregations"| G2
    G1 -->|"Joined with Automated Stats"| G2
    G2 --> C1
    G1 <-->|"CRUD Writes"| C1
    C1 <--> C2
    G2 --> C3
    B2 -.->|"Chronological Event Feed"| C3
```

### Layer Responsibilities

| Layer | Purpose | Mutability & Reprocessing |
| :--- | :--- | :--- |
| **Bronze** | Persists verbatim Riot Match-V5 and Timeline JSON payloads keyed by `match_id`. Acts as the single source of truth so new metrics (e.g., Season 16 `role_bound_item`, roam detection heuristics, or updated Impact Score weights) can be recalculated offline without re-calling Riot's rate-limited API. | Append-only (`INSERT OR IGNORE`); pruned only when deleting an account whose matches are unreferenced by any other tracked account. |
| **Silver** | Normalizes JSON into typed relational dimensions (`accounts`, `dim_champions`, `dim_items`, `dim_runes`) and fact tables (`fact_matches`, `fact_match_participants`, `fact_lane_timeline`, `fact_rank_snapshots`). Filters non-5v5 game modes (e.g., 16-player Arena), flags remakes, identifies lane opponents, and computes the 10-player `impact_score`. | Idempotent upserts (`ON CONFLICT DO UPDATE`); fully rebuildable from Bronze via `--transform-only --reprocess`. |
| **Gold** | Combines Silver telemetry with human-authored tactical knowledge (`gold_matchup_guides`), structured post-match self-audits (`gold_match_reviews`), non-destructive backlog dismissals (`dismissed_match_reviews`), and 6 SQL views (`sql/views.sql`). | User read/write tables are protected from destructive overwrites; views are recreated idempotently on startup. |

---

## 3. Core End-to-End Application Flows

### 3.1 Full Match Refresh & ETL Sync Sequence

Triggered either from the navbar **Refresh** button (`POST /api/sync/refresh`) or via CLI (`python -m src.scripts.run_etl --refresh`).

```mermaid
sequenceDiagram
    actor User
    participant UI as React Navbar
    participant API as FastAPI Server
    participant Pipe as ETL Pipeline
    participant Riot as Riot API / DDragon
    participant DB as SQLite (Bronze/Silver/Gold)

    User->>UI: Click "Refresh" (count = 10/20/50/100)
    UI->>API: POST /api/sync/refresh
    API->>Pipe: run_refresh_pipeline(conn, api_key, count)

    alt dim_champions is empty or sync_ddragon=true
        Pipe->>Riot: Fetch Data Dragon versions, champions, items, runes
        Riot-->>Pipe: Static JSON catalogs
        Pipe->>DB: Upsert dim_champions, dim_items, dim_runes
    end

    Pipe->>DB: SELECT active non-DEMO accounts
    loop For each active account
        Pipe->>Riot: GET League-V4 entries/by-puuid (fallback by-summoner)
        Riot-->>Pipe: Solo/Duo & Flex tier/division/LP/W-L
        Pipe->>DB: Insert fact_rank_snapshots (skip if unchanged)

        Pipe->>Riot: GET Match-V5 match IDs (paginated batches <= 100)
        Riot-->>Pipe: List of match_id
    end

    Pipe->>DB: Diff against existing raw_matches & raw_timelines
    loop For each unseen match_id
        Pipe->>Riot: GET Match-V5 payload & Timeline payload (throttled + 429 retry)
        Riot-->>Pipe: Raw JSON payloads
        Pipe->>DB: INSERT OR IGNORE raw_matches, raw_timelines
    end

    Pipe->>DB: Select untransformed raw_matches (LEFT JOIN fact_matches IS NULL)
    loop For each pending match
        Pipe->>Pipe: Parse 5v5 stats, opponent pairing, @14m diffs, roams, roleBoundItem
        Pipe->>Pipe: Compute 10-player Impact Score & Game Classification
        Pipe->>DB: Upsert fact_matches, fact_match_participants, fact_lane_timeline
    end

    Pipe-->>API: Summary (new matches, timelines, snapshots, transformed, errors)
    API->>DB: Query get_db_stats()
    API-->>UI: JSON {summary, stats}
    UI->>UI: Increment refreshToken -> reload active tab & meta
```

### 3.2 Matchup Guide & Post-Match Review Feedback Loop

ValorScout Pro is designed around a closed learning loop between pre-game preparation and post-game reflection.

```mermaid
sequenceDiagram
    actor Player
    participant GuideUI as Tab 1: Matchup Guide
    participant ReviewUI as Tab 3: Review Queue
    participant API as FastAPI Backend
    participant Assets as assets.py (DDragon Resolver)
    participant DB as SQLite Gold Layer

    Note over Player,GuideUI: Pre-Game / Loading Screen
    Player->>GuideUI: Select (My Champion, Role, Enemy Champion)
    GuideUI->>API: GET /api/matchup
    API->>DB: Query gold_matchup_guides + vw_tracked_matches aggregates + best setups + history
    API->>Assets: Resolve keystone, runes, summoners & item shorthands into DDragon URLs
    API-->>GuideUI: Unified guide + resolved icons + SQL stats + past games

    Note over Player,ReviewUI: Post-Game Audit
    Player->>ReviewUI: Open pending match from vw_pending_reviews
    ReviewUI->>API: GET /api/matches/{match_id}/scoreboard
    API-->>ReviewUI: 10-player scoreboard sorted by Team & Role with Impact Score
    Player->>ReviewUI: Submit 5-question form + optional "Append to Guide"
    ReviewUI->>API: POST /api/reviews
    API->>DB: Upsert gold_match_reviews & remove from dismissed_match_reviews
    opt append_to_guide == true
        API->>DB: Append dated bullet to gold_matchup_guides.early_game_plan
    end
    API-->>ReviewUI: {saved: true, appended_to_guide, updated stats}
```

### 3.3 Multi-Account Analytics & Cross-Tab Drilldown Flow

```mermaid
flowchart LR
    Filter["FilterBar State\n(Champion, Role, Queue, Account Pills)"] --> AnalyticsAPI["GET /api/analytics"]
    AnalyticsAPI --> FullPool["Query full account/queue pool\nfor exact per-role Impact baselines"]
    FullPool --> Scoring["champion_scoring.py\nMastery Score · Deserved WR · 4 Quadrants"]
    AnalyticsAPI --> FilteredDF["Filtered vw_tracked_matches\nKPIs · Trends · Review Correlations"]
    Scoring --> Matrix["QuadrantMatrixCard\n(Interactive 4-Quadrant Scatter)"]
    Scoring --> PoolTable["Champion & Role Pool Table"]
    FilteredDF --> Matchups["Best / Worst Matchups"]

    Matrix -->|"Click Champion Portrait"| ChampLab["Tab 2: Champion Lab\n(GET /api/champion-analytics)"]
    PoolTable -->|"Click Champion Row"| ChampLab
    Matchups -->|"Click Enemy Row"| Guide["Tab 1: Matchup Guide\n(GET /api/matchup)"]
    ChampLab -->|"Click Opponent Row"| Guide
```

---

## 4. Technology Stack

| Tier | Technology | Role in System |
| :--- | :--- | :--- |
| **Database** | SQLite 3 (`PRAGMA foreign_keys = ON`) | Local relational store with Medallion tables, trigger, indexes, and 6 Gold views. |
| **Backend Runtime** | Python 3.12 + FastAPI + Uvicorn | Async-capable ASGI REST API and static file server. |
| **Validation & Analytics** | Pydantic v2 + Pandas | Strict request validation (`schemas.py`) and in-memory aggregations (`server.py`). |
| **HTTP Clients** | `requests` + `python-dotenv` | Throttled Riot Developer API client and Data Dragon static CDN client. |
| **Frontend Framework** | React 18 + TypeScript + Vite 5 | Strongly typed SPA with fast HMR dev server and optimized production bundles. |
| **Styling & Icons** | Tailwind CSS 3 + `lucide-react` | Dark esports design system (`obsidian`, `hexGold`, semantic status badges). |
| **Data Visualization** | Recharts 2 | LP climb `LineChart`, 4-Quadrant `ScatterChart`, 6-pillar `RadarChart`, and trend `BarChart`. |
| **Environment & Testing** | Mamba (`conda-forge`) + `pytest` + `httpx` | Reproducible Python + Node.js 20 environment (`environment.yml`) and full-stack integration tests. |

---

## 5. Key Engineering Design Decisions

1. **Foreign-Key-Safe Soft Joins for Patch Resilience:**
   `fact_match_participants` enforces strict foreign keys to `fact_matches` and `dim_champions`, while using logical joins (no hard FK constraint) for `dim_items` and `dim_runes`. This prevents ETL ingestion failures when Riot removes, reworks, or adds seasonal items/runes across patches.
2. **Season 16 Compatibility (`roleBoundItem` & Non-5v5 Guard):**
   - Season 16 ADC role quests relocate boots into a 7th Match-V5 JSON slot (`roleBoundItem`), persisted in `fact_match_participants.role_bound_item` and rendered in the UI with a distinct badge/tooltip.
   - `silver_transform.py` explicitly skips non-5v5 game modes (such as 16-player Arena) whose `participantId > 10` or `teamId not in (100, 200)` would violate 5v5 relational invariants.
3. **Non-Destructive Account & Review Lifecycle:**
   - Deactivating an account sets `accounts.is_active = 0` and `fact_match_participants.is_tracked_account = 0`, immediately hiding its matches and rank snapshots from `vw_tracked_matches` and `vw_latest_ranks` without losing historical Bronze data.
   - Deleting an account cascades its reviews and rank snapshots and prunes only *exclusive* `raw_matches` unshared by any other remaining tracked account.
   - Clearing historical review backlogs inserts rows into `dismissed_match_reviews` rather than inserting fake rows into `gold_match_reviews`, keeping review-tag win-rate correlations statistically pure.
4. **Role-Baseline Integrity for Mastery Scoring:**
   In `/api/analytics`, even when the user filters by a single champion or role, the backend computes `score_champion_pool()` against the account's full queue-scoped match pool first so every role's baseline Impact Score (`role_avg_impact`) stays unbiased.
5. **PostgreSQL Portability:**
   DDL in `sql/schema.sql` and `sql/views.sql` relies on standard SQL types, `CHECK` constraints, `CTE`s, and `ROW_NUMBER() OVER (...)` window functions. Migrating to PostgreSQL requires only swapping the DB driver/connection helper (`sqlite3` -> `psycopg` / SQLAlchemy engine), replacing `?` placeholders with `%s` / named bindings, and translating the single SQLite `AFTER UPDATE` trigger (`trg_guides_updated_at`) to a `BEFORE UPDATE` PL/pgSQL trigger function.
