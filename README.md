# ValorScout Pro — Live LoL Matchup Guide & Multi-Account Climb Analytics

A full-stack **Python (FastAPI + SQLite Medallion Pipeline) + React (TypeScript + Tailwind CSS + Recharts)** League of Legends companion application combining live matchup guides, single-champion performance diagnostics, post-match self-audits, and multi-account climb analytics.

---

## Core Capabilities

1. **Matchup Guide:** Live-editable tactical handbook per `(My Champion, Role, Enemy Champion)` enriched with Riot Data Dragon icons (keystones, rune trees, summoner spells, starters, core & situational items), automated SQL performance stats, best historical setups, and matchup history.
2. **Champion Lab:** Automated strengths & weaknesses coach diagnostics, 6-pillar Wins-vs-Losses radar chart, 10-metric Win-vs-Loss gap table, `@14m` lead conversion, win rate by game duration, loss anatomy, keystone/item win rates, and clickable opponent breakdowns.
3. **Review Queue:** Automated post-match report card (supporting Season 16 `role_bound_item` boots slot), 10-player role-weighted **Impact Scoreboard (`0–100`)**, structured 5-question pill form with optional *"Append to Guide"*, and non-destructive backlog clearing (`dismissed_match_reviews`).
4. **Climb Analytics:** Multi-account KPIs, Solo/Duo & Flex LP progression curves, interactive **4-Quadrant Champion Mastery Matrix** (`Core`, `Infravalorado`, `Inflado`, `Cortar`) powered by Empirical Bayes shrinkage and merit-based **Deserved WR**, sortable Champion & Role Pool, best/worst matchups, trends, and review-tag correlations.

---

## Architecture Overview

```mermaid
flowchart LR
    Riot["Riot APIs\n(Account-V1 · Match-V5 · Timeline · League-V4)\n+ Data Dragon CDN"] --> Bronze[("Bronze Layer\nraw_matches\nraw_timelines")]
    Bronze -->|"Deterministic Python ETL\n@14m Diffs · Roam Zones · Impact Score"| Silver[("Silver Layer\naccounts · dim_* (3)\nfact_matches · fact_match_participants\nfact_lane_timeline · fact_rank_snapshots")]
    Silver --> Gold[("Gold Layer\ngold_matchup_guides · gold_match_reviews\ndismissed_match_reviews · 6 SQL Views")]
    Gold <--> API["FastAPI REST Backend\n16 Endpoints + Mastery Engine"]
    API <--> UI["React + TypeScript + Tailwind SPA\n4 Tabs + Recharts"]
```

---

## Technical Documentation

Full architecture, ER diagrams, ETL/scoring formulas, API contracts, and operational runbooks live in [`docs/`](docs/README.md):

- **[Documentation Index](docs/README.md)** — Navigation hub and export notes.
- **[System Architecture & Data Flows](docs/ARCHITECTURE.md)** — Component topology, Medallion design, sequence diagrams, and PostgreSQL portability.
- **[Data Model & ER Diagram](docs/DATA_MODEL.md)** — 13-table Mermaid ER diagram, 6 Gold views lineage, data dictionary, trigger, and indexes.
- **[ETL Pipeline & Metric Formulas](docs/ETL_AND_METRICS.md)** — Rate-limiting state machine, timeline/roam heuristics, `Impact Score`, `Mastery Score`, `Deserved WR`, and `4-Quadrant Matrix` math.
- **[FastAPI REST API Reference](docs/API_REFERENCE.md)** — Full catalog of all 16 REST endpoints, Pydantic schemas, and response structures.
- **[Frontend & CLI Architecture](docs/FRONTEND_AND_CLI.md)** — React component hierarchy, Data Dragon icon resolver, and all 8 CLI tools.
- **[Deployment, Operations & Testing](docs/DEPLOYMENT_AND_OPERATIONS.md)** — Local dev vs. production setup, operational runbooks, `pytest` suite, and cloud migration checklist.

---

## Quickstart (`mamba` + `conda-forge`)

### 1. Provision the Python + Node.js Environment
```bash
git clone <your-repo-url> && cd <repo-dir>
mamba env create -f environment.yml
mamba activate ds
```
*(To update an existing `ds` environment instead: `mamba env update -n ds -f environment.yml`.)*

### 2. Configure `.env`, Install Frontend Packages & Run Tests
```bash
cp .env.example .env
cd frontend && npm install && npm run build && cd ..
pytest -v
```

### 3. Run the Application

**Single-Process Production Mode (`http://127.0.0.1:8000`):**
```bash
uvicorn src.api.server:app --port 8000
```

**Hot-Reload Development Mode (2 Terminals):**
- Terminal 1 (API): `uvicorn src.api.server:app --reload --port 8000`
- Terminal 2 (UI): `cd frontend && npm run dev` -> open `http://localhost:5173`

*(Want to explore immediately without a Riot API key? Run `python -m src.scripts.seed_demo` to load 18 synthetic matches, guides, reviews, and rank snapshots, then clear them anytime with `python -m src.scripts.seed_demo --clear`.)*

---

## Project Structure

```text
.
├── docs/                  # Modular technical documentation (Markdown + Mermaid)
├── sql/                   # Medallion SQLite DDL (schema.sql) & 6 Gold views (views.sql)
├── src/
│   ├── config.py          # Queues, region routing, LP math, and .env loader
│   ├── db/                # SQLite init/migrations, parameterized repository & DDragon icon resolver
│   ├── etl/               # Riot API client, Bronze ingest, Silver parser, Impact & Mastery engines
│   ├── api/               # FastAPI server (16 endpoints) & Pydantic v2 schemas
│   └── scripts/           # CLI utilities (run_etl, scout_account, inspect_match, seed_demo, importers)
├── frontend/              # React 18 + TypeScript + Vite + Tailwind CSS + Recharts SPA
├── tests/                 # pytest integration & unit test suite
├── data/                  # Local git-ignored SQLite database directory
├── .env.example           # Environment variable template
├── environment.yml        # Mamba / conda-forge environment specification
├── requirements.txt       # Python dependency list
└── LICENSE                # MIT License
```

---

## License & Legal Disclaimer

This project is licensed under the **[MIT License](LICENSE)**.

*ValorScout Pro isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.*
