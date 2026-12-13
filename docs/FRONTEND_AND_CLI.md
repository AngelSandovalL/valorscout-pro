# Frontend Application & CLI Tooling Architecture

This document covers the **React + TypeScript + Tailwind CSS** web frontend (`frontend/`) and the **Python CLI toolset** (`src/scripts/`).

---

## 1. Frontend Architecture (React 18 + TypeScript + Vite)

### Component Hierarchy & State Flow

```mermaid
flowchart TD
    App["App.tsx\nGlobal State: meta, activeTab, myChampionId, myRole,\nenemyChampionId, queueIds, selectedPuuids, refreshToken"]

    App --> Navbar["Navbar.tsx\n4-Tab Switcher · Pending Badge\nRefresh Count + Sync Trigger · Token Modal Trigger"]
    App --> FilterBar["FilterBar.tsx\nChampionSelect · Role Pills · Enemy Select (Guide only)\n6 Queue Pills · Account Filter Pills (Champion Lab & Analytics only)"]
    App --> Settings["SettingsModal.tsx\n24h Riot Key (.env) · Register Riot ID\nActivate/Deactivate · Double-Confirm Delete · Sync DDragon"]

    App --> T1["MatchupGuideTab.tsx\nHero KPIs · Danger Cooldowns · Visual Setup Icons\nEditable Tactical Plan · Best SQL Setups · Match History"]
    App --> T2["ChampionAnalyticsTab.tsx (Champion Lab)\nHero Stats · Strengths/Weaknesses Coach Cards\n6-Pillar Radar · Win-vs-Loss Table · Lead Conversion\nLength Buckets · Loss Anatomy · Builds · Opponents"]
    App --> T3["ReviewQueueTab.tsx\nPending/Reviewed Switcher · Clear Backlog\nReport Card · 10-Player Impact Scoreboard\n5-Question Pill Form + Append to Guide"]
    App --> T4["AnalyticsTab.tsx (Climb Analytics)\n6 KPIs · Multi-Account LP LineChart\nQuadrantMatrixCard · Champion Pool Table\nBest/Worst Matchups · Trends · Review Correlations"]

    FilterBar --> ChampSel["ChampionSelect.tsx\nSearchable Portrait Dropdown"]
    T4 --> QMatrix["QuadrantMatrixCard.tsx\nInteractive Recharts ScatterChart\n3 Axis Presets · Min-G Filter · Quadrant Chips"]

    T1 & T2 & T3 & T4 & Settings --> ApiClient["api.ts\nTyped Fetch Wrapper (/api/*)"]
    ApiClient --> Types["types.ts\nStrict TS Interfaces"]
```

### Key Frontend Modules (`frontend/src/`)

| File | Responsibilities |
| :--- | :--- |
| `App.tsx` | Owns top-level navigation (`guide`, `champion`, `reviews`, `analytics`), shared filter state, `refreshToken` cache invalidation counter, toast notifications, and cross-tab drilldown callbacks (`handleJumpToMatchup`, `handleJumpToChampion`). |
| `api.ts` | Centralized typed `fetch()` client wrapping all 16 FastAPI endpoints with uniform JSON error extraction (`body.detail`). |
| `types.ts` | TypeScript interfaces mirroring backend JSON contracts (`MetaResponse`, `MatchupResponse`, `ChampionAnalyticsResponse`, `AnalyticsResponse`, `ChampionMatrixPoint`, `TrackedMatch`, etc.). |
| `utils.ts` | Pure formatting helpers (`formatSigned`, `formatDuration`, `formatDateTime`, `formatRank`) and semantic Tailwind badge style mappers (`difficultyBadgeClass`, `classificationBadgeClass`). |
| `components/Navbar.tsx` | Sticky top bar featuring tab navigation with live `pending_reviews` badge, match-count selector (`10`/`20`/`50`/`100`), global **Refresh** button, and API key status indicator. |
| `components/FilterBar.tsx` | Context-sensitive filter bar: disables `All Champions` on Matchup Guide & Champion Lab, hides `ALL` role on Matchup Guide, displays `Enemy Champion` selector only on Matchup Guide, provides 6 queue presets (`All Queues`, `All Ranked`, `Solo/Duo`, `Flex`, `Normals`, `ARAM`), and **renders multi-account filter pills exclusively on Champion Lab and Climb Analytics**. |
| `components/ChampionSelect.tsx` | Accessible, click-outside-dismissible searchable dropdown displaying Data Dragon portraits and filtering by display name or `champion_key`. |
| `components/SettingsModal.tsx` | Modal for updating 24h Riot developer keys (session-only or `.env` persisted), registering Riot IDs, pausing/activating accounts, deleting accounts with two-step confirmation, and triggering manual Data Dragon syncs. |
| `components/MatchupGuideTab.tsx` | Pre-game & live matchup companion combining red loading-screen danger alerts, resolved visual setup icons (keystone, runes/trees, summoners, starters, core & situational builds), inline **Edit Guide** form, top-performing SQL setups, and matchup history. |
| `components/ChampionAnalyticsTab.tsx` | Single-champion diagnostic lab with automated Strengths/Weaknesses cards, Wins-vs-Losses 6-pillar Recharts `RadarChart`, 10-metric Win-vs-Loss gap table, `@14m` lead conversion, duration buckets, loss-cause anatomy, keystone/starter/item win rates, and clickable opponent table jumping straight to Matchup Guide. |
| `components/ReviewQueueTab.tsx` | Post-match review workspace with horizontal match strip, color-coded Victory/Defeat report card (displaying Season 16 `role_bound_item` boots with a dedicated border/tooltip), 10-player Impact Scoreboard with relative damage bars, 5-question pill form with "Append to Guide", and non-destructive "Clear Old Pending Backlog" button. |
| `components/AnalyticsTab.tsx` | Multi-account climb dashboard: 6 KPI cards, Solo/Duo & Flex rank standing cards + multi-line LP progression `LineChart`, `QuadrantMatrixCard`, sortable Champion & Role Pool table (`Mastery Score` or `Games`), Best/Worst Matchups toggle (clickable to Matchup Guide), 40-game Impact/Roam trends, and Review Tag correlations. |
| `components/QuadrantMatrixCard.tsx` | Interactive Recharts `ScatterChart` plotting custom circular SVG Data Dragon champion portraits sized by `sqrt(games)` and color-ringed by quadrant (`Core` emerald, `Infravalorado` sky, `Inflado` amber, `Cortar` rose). Supports 3 axis modes (`Impact vs. WR Bayes`, `ΔImpact vs. Rol`, `Deserved WR vs. Real`), minimum-game pills (`1+`, `3+`, `5+`, `10+`), toggleable quadrant chips, rich hover tooltip, and click-to-open Champion Lab. |

---

## 2. Data Dragon Visual Asset Resolution (`src/db/assets.py`)

Because tactical matchup guides store builds, runes, and summoner spells as human-readable text (e.g., `"Youmuu's -> Swifties -> LDR -> IE"`), [assets.py](../src/db/assets.py) parses those notes at request time and returns ordered Data Dragon icon URLs for the UI:

```mermaid
flowchart LR
    GuideText["gold_matchup_guides text fields\n(summoners, secondary_tree, starter, core, situational)"] --> Parser{"assets.py Resolvers"}
    Parser --> Summ["resolve_summoner_icons\nRegex word match -> /cdn/{ver}/img/spell/*.png"]
    Parser --> Rune["resolve_rune_icons\nTree icons + 30 short aliases (PTA, PoM, Alacrity...)\n+ full dim_runes names"]
    Parser --> Item["resolve_item_icons\n46 LoL shorthands (Swifties, LDR, BotRK, Mercs...)\n+ dim_items longest-match (prefers SR item_id < 10000)"]
    Summ & Rune & Item --> Resolved["resolved_assets JSON\nRendered as icon strips in MatchupGuideTab"]
```

---

## 3. CLI Toolset Reference (`src/scripts/`)

All scripts are executed as Python modules from the repository root (`python -m src.scripts.<name>`) inside the `mamba` `ds` environment.

| Script | Mode | Purpose & Key Flags |
| :--- | :---: | :--- |
| `run_etl.py` | Read / Write | Primary ETL CLI: `--init-db`, `--sync-static`, `--add-account "Name#TAG" --region LA1 --label Main`, `--refresh --count 20 [--queue 420]`, `--transform-only [--reprocess]`, `--dismiss-pending`, `--summary`. |
| `scout_account.py` | **Read-Only** | Prints an account's current ranks, Playstyle DNA (KDA, farming, `@14m`, vision, lead conversion, game length WR, loss causes), role breakdown, Mastery Score champion pool ranking (`--sort score\|games\|deserved`, `--min-games N`, `--all`), and 4-quadrant summary. Never writes to guides or profile tables. |
| `inspect_match.py` | **Read-Only** | Forensic single-match inspector (`--enemy <name>` or `--match-id <id>`, defaults to latest match): prints match header, `@14m` benchmarks, 6+1 item slots (`role_bound_item`), 10-player scoreboard, chronological item purchase timeline (resolving `ITEM_UNDO` reversals), kill/death/assist feed, and any matching Top-lane guide. |
| `seed_demo.py` | Read / Write | Generates 18 synthetic 5v5 Match-V5 + Timeline payloads across 2 demo accounts (`DEMO_*` PUUIDs), runs them through the real Silver ETL & Impact Score engine, and seeds 4 guides, 12 reviews (leaving 6 pending), and 15 LP rank snapshots. Pass `--clear` to delete all `DEMO_*` data cleanly. |
| `import_quinnad_guide.py` | Read / Write | Stdlib-only `.xlsx` (multi-tab ZIP/XML parser) and `.csv` importer for QuinnAD's matchup spreadsheet (or any 1-row-per-champion guide). Cross-references Keystone philosophy tabs, deduplicates Google Sheets doubled champion strings (`AatroxAatrox`), and **preserves existing guides by default** unless `--overwrite` is passed. Supports `--csv`, `--url`, `--sheet`, `--champion`, `--role`, `--dry-run`, `--inspect`. |
| `seed_modern_quinn_top.py` | Read / Write | Seeds 24 modern Top-lane matchups for Quinn (e.g., K'Sante, Gwen, Ambessa, Aurora, Gragas, Smolder). Non-destructive by default (`--dry-run`, `--overwrite`). |
| `upsert_custom_guide.py` | Read / Write | Inserts 7 curated Quinn Bottom-lane (`BOTTOM`) matchup guides (Caitlyn, Singed, Miss Fortune, Kai'Sa, Vayne, Aphelios, Jinx). Skips existing guides unless `--overwrite` is passed; supports `--enemy <name>`. |
| `export_report_pdf.py` | Read / Write | Converts Markdown scouting reports (`--input <path.md> --output <path.pdf>`) into styled A4 print-ready HTML and mobile-friendly PDF using `weasyprint` or headless Chromium/Chrome/Brave fallback. |
