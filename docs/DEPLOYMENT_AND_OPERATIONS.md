# Deployment, Operations & Maintenance Guide

This guide covers environment provisioning, local development vs. production execution, operational runbooks, automated testing, security hygiene, and cloud/PostgreSQL migration.

---

## 1. Runtime Topologies

ValorScout Pro supports two local runtime modes with zero code changes:

```mermaid
flowchart LR
    subgraph Dev["Development Mode (2 Terminals · HMR)"]
        BrowserDev["Browser\nhttp://localhost:5173"] <--> Vite["Vite Dev Server (:5173)\nHot Module Reload"]
        Vite <-->|"Proxy /api/*"| UvicornDev["Uvicorn --reload (:8000)\nsrc.api.server:app"]
        UvicornDev <--> DBDev[("data/lol_guide.db")]
    end

    subgraph Prod["Single-Process Production Mode (1 Terminal)"]
        BrowserProd["Browser\nhttp://127.0.0.1:8000"] <--> UvicornProd["Uvicorn (:8000)\n/api/* -> FastAPI\n/* -> StaticFiles(frontend/dist)"]
        UvicornProd <--> DBProd[("data/lol_guide.db")]
    end
```

---

## 2. Environment Setup (`mamba` + `conda-forge`)

All Python dependencies and Node.js 20 are declared in [environment.yml](../environment.yml) (using `conda-forge`).

### 2.1 First-Time Installation
1. Clone the repository and enter the project directory:
   ```bash
   git clone <your-repo-url> && cd <repo-dir>
   ```
2. Create or update the `ds` environment with `mamba`:
   ```bash
   mamba env create -f environment.yml
   ```
   *(If your `ds` environment already exists, run `mamba env update -n ds -f environment.yml`.)*
3. Activate the environment and install frontend dependencies:
   ```bash
   mamba activate ds
   cd frontend && npm install && cd ..
   ```
4. Create your local `.env` from the tracked template:
   ```bash
   cp .env.example .env
   ```
   Set `RIOT_API_KEY` inside `.env` (or paste it later inside the UI's **Token & Accounts** modal).

### 2.2 Environment Variables

| Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `RIOT_API_KEY` | For live Riot sync | `""` | Riot Developer API key (`RGAPI-...`). Development keys expire every 24h; refresh via `developer.riotgames.com` or the in-app **Token & Accounts** modal. |
| `LOL_GUIDE_DB_PATH` | No | `data/lol_guide.db` | Absolute or project-relative path to the SQLite database file. |

---

## 3. Running the Application

### Production (Single Process — Recommended for Daily Play)
Build the TypeScript/React bundle once (and re-run after editing `frontend/src/**`):
```bash
cd frontend && npm run build && cd ..
```
Start FastAPI serving both `/api/*` and `frontend/dist` on `http://127.0.0.1:8000`:
```bash
uvicorn src.api.server:app --port 8000
```

### Development (Hot Reload)
- **Terminal 1 (Backend API):** `uvicorn src.api.server:app --reload --port 8000`
- **Terminal 2 (Frontend HMR):** `cd frontend && npm run dev` (opens `http://localhost:5173`, proxying `/api/*` to `http://127.0.0.1:8000`)

---

## 4. Operational Runbooks

### 4.1 First-Time Data Bootstrap (Live Riot Account)
```bash
python -m src.scripts.run_etl --init-db --sync-static
python -m src.scripts.run_etl --add-account "GameName#TAG" --region LA1 --label "Main"
python -m src.scripts.run_etl --refresh --count 50
python -m src.scripts.run_etl --summary
```

### 4.2 Exploring with Synthetic Demo Data (No Riot Key Needed)
```bash
python -m src.scripts.seed_demo
```
To cleanly remove all `DEMO_*` rows before switching to live accounts:
```bash
python -m src.scripts.seed_demo --clear
```

### 4.3 Offline Silver Reprocessing (Zero Riot API Calls)
Whenever Silver parsing logic, roam coordinate bounds, or Impact Score weights are updated, rebuild Silver directly from the immutable Bronze archive:
```bash
python -m src.scripts.run_etl --transform-only --reprocess
```

### 4.4 Patch Upgrades (Data Dragon Static Sync)
After a new League of Legends patch introduces champions, items, or icon updates, either click **Sync DDragon** in **Token & Accounts** or run:
```bash
python -m src.scripts.run_etl --sync-static
```

### 4.5 Database Backup
Because SQLite stores the entire Medallion database in a single file, stop Uvicorn (or use SQLite's `.backup` command) and copy `data/lol_guide.db` to an external backup location. Never commit `data/*.db` to Git.

### 4.6 Troubleshooting Common Errors

| Symptom | Root Cause | Resolution |
| :--- | :--- | :--- |
| `401 / 403` from Riot API | 24-hour Riot development token expired | Generate a new token at `developer.riotgames.com` and paste it in **Token & Accounts** (with *"Persist to local `.env`"* checked). |
| `429 Rate Limit` warnings | High-volume backfill (`--count 100+`) | Expected; `RiotAPIClient` automatically honors `Retry-After + 0.5s` up to 6 retries per request. |
| Missing item/champion icons for new patch | Stale `dim_champions` / `dim_items` | Run `python -m src.scripts.run_etl --sync-static`. |
| Arena / non-5v5 games not appearing | Schema enforces 10-player `team_id IN (100, 200)` | By design; `silver_transform.py` skips non-5v5 payloads safely. |
| Old pending reviews cluttering Tab 3 | Large historical backfill | Click **Clear Old Pending Backlog** in Review Queue or run `python -m src.scripts.run_etl --dismiss-pending`. |

---

## 5. Automated Testing Suite (`pytest`)

Run the full test suite from the project root:
```bash
pytest -v
```

| Test Module | Coverage Scope |
| :--- | :--- |
| `tests/test_pipeline.py` | `compute_absolute_lp` monotonicity, `init_database`, `seed_demo` Bronze -> Silver -> Impact Score pipeline, Gold SQL views, review submission + guide append, and SQL `CHECK` constraint enforcement. |
| `tests/test_api.py` | End-to-end FastAPI `TestClient` tests covering `/api/health`, `/api/meta`, `/api/matchup`, `PUT /api/matchup/guide`, `/api/reviews`, `/api/matches/{id}/scoreboard`, `/api/reviews/dismiss-pending`, `/api/analytics`, `/api/champion-analytics`, multi-account filtering (`puuids`), account deactivation/reactivation, and orphan-pruning deletion. |
| `tests/test_import_quinnad.py` | Generic CSV matchup importer, QuinnAD multi-row workbook parser, keystone tab cross-referencing, and default non-overwrite preservation. |
| `tests/test_champion_scoring.py` | Empirical Bayes shrinkage against small-sample flukes, merit-weighted `deserved_wr` and `wr_luck_gap`, `mastery_score` ordering, and exact 4-quadrant (`Core`, `Infravalorado`, `Inflado`, `Cortar`) classification. |

---

## 6. Security & Repository Hygiene

- **Secrets Isolation:** `.env` and `.env.*` (except `.env.example`) are excluded via `.gitignore`. API keys returned by `/api/health` and `/api/meta` are masked.
- **Personal Data Isolation:** Local databases (`data/*.db*`), exported spreadsheets (`data/*.xlsx`, `data/*.csv`), private scouting reports (`reports/`), and session notes (`context/`) are ignored by `.gitignore`.
- **SQL Injection Prevention:** All dynamic repository queries in `src/db/repository.py` and `src/api/server.py` use parameterized `?` bindings.

---

## 7. Cloud & PostgreSQL Migration Checklist

When promoting ValorScout Pro from local SQLite to a hosted deployment (e.g., Railway, Render, or Fly.io + managed PostgreSQL/Supabase):

1. **Database Connection Layer:** Swap `sqlite3.connect()` in `src/db/init_db.py` for SQLAlchemy 2.0 / `psycopg` driven by a `DATABASE_URL` environment variable.
2. **Parameter Placeholders:** Convert SQLite `?` parameter bindings to named `:param` (SQLAlchemy `text()`) or `%s` (`psycopg`).
3. **Trigger Translation:** Replace `trg_guides_updated_at` in `sql/schema.sql` with a standard PostgreSQL `BEFORE UPDATE` trigger function (`NEW.updated_at = NOW(); RETURN NEW;`).
4. **API Key Persistence:** Disable local `.env` file writes (`save_to_env`) in stateless cloud containers and inject `RIOT_API_KEY` via platform secrets management (upgrading to a Riot Personal/Production API key).
5. **Authentication & CORS:** Restrict `CORSMiddleware` `allow_origins` to the hosted frontend origin and add user authentication if exposing write endpoints (`PUT /api/matchup/guide`, `POST /api/reviews`, `POST /api/accounts`) publicly.
