# ETL Pipeline & Mathematical Metric Specifications

This document specifies the data ingestion pipeline (`src/etl/`) and the exact mathematical formulas powering ValorScout Pro's scoring, classification, and coaching engines.

---

## 1. End-to-End ETL Pipeline Orchestration

`run_refresh_pipeline()` in [pipeline.py](../src/etl/pipeline.py) orchestrates four idempotent stages across all active non-demo accounts:

```mermaid
flowchart TD
    Start(["Trigger Refresh\n(UI Button or run_etl.py)"]) --> CheckStatic{"sync_ddragon == true\nOR dim_champions empty?"}
    CheckStatic -->|Yes| StaticSync["Stage 1: Data Dragon Static Sync\nversions -> champion.json, item.json, runesReforged.json"]
    CheckStatic -->|No| LoadAcc
    StaticSync --> LoadAcc["Load Active Real Accounts\n(is_active = 1 AND puuid NOT LIKE 'DEMO_%')"]

    LoadAcc --> HasAcc{"Any active\nreal accounts?"}
    HasAcc -->|No| ReturnErr(["Return summary with guidance error"])
    HasAcc -->|Yes| RankSync["Stage 2: League-V4 Rank Snapshots\nGET entries/by-puuid (fallback by-summoner)\nSkip if (tier, division, LP, W, L) unchanged"]

    RankSync --> MatchIDs["Stage 3a: Paginated Match ID Discovery\nMatch-V5 /ids (batch <= 100 per call)\nDiff against raw_matches & raw_timelines"]
    MatchIDs --> BronzeLoop["Stage 3b: Bronze Raw Payload Download\nGET Match-V5 + Timeline JSON\nINSERT OR IGNORE into raw_matches & raw_timelines"]

    BronzeLoop --> SilverSelect["Stage 4a: Select Pending Silver Matches\n(reprocess_all ? all raw_matches : LEFT JOIN fact_matches IS NULL)"]
    SilverSelect --> ModeGuard{"5v5 Match?\n(<=10 players & teamId in 100/200)"}
    ModeGuard -->|No - e.g. Arena| SkipMatch["Skip safely"]
    ModeGuard -->|Yes| ParseSilver["Stage 4b: Silver Transform\nOpponent pairing · Remake flag · @14m diffs\nStarter item · Coordinate roam detection · roleBoundItem"]
    ParseSilver --> ImpactCalc["Stage 4c: 10-Player Impact Score\nRole-weighted min-max grading -> Rank #1..#10 + Classification"]
    ImpactCalc --> UpsertSilver["Upsert fact_matches, fact_match_participants,\nfact_lane_timeline"]
    UpsertSilver --> Done(["Return Pipeline Summary"])
```

---

## 2. Riot API Client, Rate Limiting & Fault Tolerance

Implemented in [riot_client.py](../src/etl/riot_client.py).

### Regional vs. Platform Routing
Riot splits endpoints across two host topologies mapped in [config.py](../src/config.py):
- **Regional Clusters** (`americas`, `europe`, `asia`, `sea`): Account-V1 and Match-V5 (`NA1/BR1/LA1/LA2 -> americas`, `EUW1/EUN1/TR1/RU/ME1 -> europe`, `KR/JP1 -> asia`, `OC1/PH2/SG2/TH2/TW2/VN2 -> sea`).
- **Platform Shards** (`la1`, `na1`, `euw1`, etc.): League-V4 and Summoner-V4 fallback.

### HTTP Retry & Backoff State Machine

```mermaid
stateDiagram-v2
    [*] --> Throttle: min_request_interval = 0.08s
    Throttle --> Request: GET URL with X-Riot-Token
    Request --> Success: HTTP 200 (return JSON)
    Request --> RateLimitWait: HTTP 429
    Request --> TransientWait: HTTP 500/502/503/504 or Network Error
    Request --> AuthError: HTTP 401/403 (24h dev key expired)
    Request --> NotFound: HTTP 404 (handled gracefully for timelines / League-V4 fallback)
    Request --> FatalError: Other 4xx

    RateLimitWait --> Throttle: sleep(Retry-After + 0.5s)\nif attempt <= max_retries (6)
    RateLimitWait --> FatalError: Exceeded max_retries
    TransientWait --> Throttle: sleep(1.5 * (attempt + 1))\nif attempt < max_retries
    TransientWait --> FatalError: Exhausted retries

    Success --> [*]
    AuthError --> [*]
    NotFound --> [*]
    FatalError --> [*]
```

### League-V4 Fallback Mechanism
`get_league_entries_by_puuid()` first queries `/lol/league/v4/entries/by-puuid/{puuid}`. If a platform shard returns `400` or `404`, it automatically falls back to `/lol/summoner/v4/summoners/by-puuid/{puuid}` followed by `/lol/league/v4/entries/by-summoner/{summonerId}`.

---

## 3. Silver Transformation Rules & Timeline Heuristics

Implemented in [silver_transform.py](../src/etl/silver_transform.py).

### 3.1 Match Validation & Metadata
- **5v5 Guard:** Matches with `len(participants) > 10`, any `participantId > 10`, or any `teamId not in (100, 200)` (e.g., 16-player Arena) are skipped cleanly without error.
- **Duration Normalization:** Legacy millisecond durations (`> 100,000`) are integer-divided by `1000`.
- **Remake Detection:** `is_remake = 1` if `game_duration_sec < 300` OR (`gameEndedInEarlySurrender` is true AND `game_duration_sec < 360`). Remakes are retained in Silver but excluded from `vw_tracked_matches`.
- **Lane Opponent Pairing:** Each participant's `team_position` (fallback `individualPosition`) is normalized to `TOP | JUNGLE | MIDDLE | BOTTOM | UTILITY | UNKNOWN`. For non-`UNKNOWN` roles, the enemy participant with `(enemy_team_id, same_position)` is linked as `opponent_puuid` and `opponent_champion_id`.
- **Season 16 Role-Bound Slot:** Extracts Match-V5 JSON `roleBoundItem` (e.g., ADC 7th boots slot) into `fact_match_participants.role_bound_item`. Empty Riot item IDs (`0`) across `item0..item6` and `role_bound_item` are stored as `NULL`.
- **Unsynced Champion Resilience:** If a match references a champion ID not yet present in `dim_champions`, `_ensure_champions_exist()` inserts a placeholder row (`ddragon_version = 'fallback'`) so foreign keys never fail.

### 3.2 Timeline Parsing (`_parse_timeline`)
1. **Starting Item (`<= 2:00` / `120,000 ms`):**
   Scans `ITEM_PURCHASED` events. Prioritizes the first item in `STARTER_ITEM_IDS` (`1054` Doran's Shield, `1055` Doran's Blade, `1056` Doran's Ring, `1082` Dark Seal, `1083` Cull, `1036` Long Sword, `1001` Boots, `1101/1102/1103` Jungle Pets, `3865` World Atlas). If none matches (e.g., Season 16 `1086` Doran's Bow), falls back to the first purchased item not in `IGNORED_STARTER_IDS` (potions, control wards, trinkets).
2. **Minute-14 Benchmarks (`@14m`):**
   Uses `frames[14]` (end of turret plates) if `len(frames) > 14`, or `frames[-1]` if the match ended between 10 and 14 minutes (`len(frames) >= 11`). Records `totalGold`, `xp`, and `cs = minionsKilled + jungleMinionsKilled`, then subtracts the paired lane opponent's values to compute `gold_diff_at_14`, `xp_diff_at_14`, and `cs_diff_at_14`.
3. **Early Solo Kills & Deaths (`<= 14:00` / `840,000 ms`):**
   Counts `CHAMPION_KILL` events where `assistingParticipantIds` is empty (`1v1` unassisted takedowns).
4. **First Turret Timing (`first_tower_sec`):**
   Tracks the earliest `BUILDING_KILL` event with `buildingType == "TOWER_BUILDING"` per destroying team (inverting Riot's `teamId`, which indicates the team that *lost* the tower).
5. **Coordinate-Based Roam Detection (`4:00–20:00` / `240,000–1,200,000 ms`):**
   Evaluates `CHAMPION_KILL` events for laners and supports (`TOP`, `MIDDLE`, `BOTTOM`, `UTILITY`) whose `(x, y)` coordinates on Summoner's Rift (`0..15000`) are **outside both fountains** and **outside their assigned home lane**:
   - **Base exclusion (`_is_in_base`):** $(x < 3300 \land y < 3300) \lor (x > 11500 \land y > 11500)$
   - **TOP home lane:** $(x < 4300 \land y > 4000) \lor (y > 10700 \land x < 11000)$
   - **BOTTOM / UTILITY home lane:** $(y < 4300 \land x > 4000) \lor (x > 10700 \land y < 11000)$
   - **MIDDLE home lane:** $|x - y| < 2300 \land 3400 < x < 11600 \land 3400 < y < 11600$
   - **JUNGLE:** Exempt (always treated as in-role since junglers roam across the entire map by design).
   - Kills outside home lane increment `roam_kills`; assists increment `roam_assists`.

---

## 4. Mathematical Specifications

### 4.1 Team Ponderated Qualification — 10-Player Impact Score (`0–100`)

Implemented in [impact_score.py](../src/etl/impact_score.py). Scores all 10 players in a match relative to the lobby so individual performance is decoupled from win/loss coinflips.

#### Step 1: Six Raw Lobby Metrics per Participant $i \in \{1..10\}$
Let $T = \max(\text{game\_duration\_sec} / 60,\ 1.0)$:

$$\text{KDA}_i = \min\!\left(\frac{\text{kills}_i + \text{assists}_i}{\max(\text{deaths}_i, 1)},\ 12.0\right)$$

$$\text{DPM}_i = \frac{\text{total\_damage\_to\_champions}_i}{T}$$

$$\text{Lane14}_i = \begin{cases} \text{gold\_diff\_at\_14}_i + 18 \cdot \text{cs\_diff\_at\_14}_i & \text{if } \text{gold\_diff\_at\_14}_i \text{ is not null} \\ 0 & \text{otherwise} \end{cases}$$

$$\text{KP}_i = \text{kill\_participation}_i \in [0, 1]$$

$$\text{Obj}_i = \frac{\text{damage\_to\_objectives}_i + 1.4 \cdot \text{damage\_to\_turrets}_i}{T}$$

$$\text{Vis}_i = \frac{\text{vision\_score}_i}{T}$$

#### Step 2: Lobby-Wide Min-Max Normalization
Each metric vector $v$ across the 10 participants is normalized to $[0, 1]$ (defaulting to $0.5$ if $\max(v) - \min(v) \le 10^{-9}$):

$$\hat{v}_i = \frac{v_i - \min(v)}{\max(v) - \min(v)}$$

#### Step 3: Role-Specific Weighted Composite & Scaling

| Role | `kda` | `dpm` | `lane14` | `kp` | `obj` | `vision` | Sum |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TOP** | 0.22 | 0.22 | 0.20 | 0.14 | 0.14 | 0.08 | 1.00 |
| **MIDDLE** *(default)* | 0.23 | 0.23 | 0.18 | 0.16 | 0.12 | 0.08 | 1.00 |
| **BOTTOM** | 0.23 | 0.26 | 0.17 | 0.16 | 0.12 | 0.06 | 1.00 |
| **JUNGLE** | 0.20 | 0.16 | 0.14 | 0.22 | 0.18 | 0.10 | 1.00 |
| **UTILITY** | 0.22 | 0.08 | 0.10 | 0.26 | 0.08 | 0.26 | 1.00 |

$$C_i = \sum_{k \in \{\text{kda, dpm, lane14, kp, obj, vision}\}} w_{\text{role}, k} \cdot \hat{v}_{i,k}$$

$$\text{impact\_score}_i = \text{round}\!\left(\text{clamp}(10.0 + 88.0 \cdot C_i,\ 5.0,\ 99.0),\ 1\right)$$

All 10 participants are then ranked descending (`impact_rank` $\in \{1..10\}$), and each team's mean score $\bar{S}_{\text{team}}$ is computed.

#### Step 4: Automated Game Classification (7 Labels)

| Match Result | Condition (evaluated top-to-bottom) | Classification |
| :---: | :--- | :--- |
| **Win** (`win = 1`) | `rank <= 2` OR `score >= 75.0` | `Hard Carried` |
| **Win** (`win = 1`) | `rank <= 5` OR `score >= 52.0` | `Solid Win` |
| **Win** (`win = 1`) | Otherwise | `Carried by Team` |
| **Loss** (`win = 0`) | `rank <= 3` OR (`score >= team_avg + 8.0` AND `score >= 55.0`) | `Team Gap / Unlucky Loss` |
| **Loss** (`win = 0`) | `gold_diff_at_14 <= -800` | `Lane Mistake` |
| **Loss** (`win = 0`) | `rank >= 8` | `Tough Loss` |
| **Loss** (`win = 0`) | Otherwise | `Close Loss` |

---

### 4.2 Weighted Champion Mastery Score, Deserved WR & 4-Quadrant Matrix

Implemented in [champion_scoring.py](../src/etl/champion_scoring.py). Eliminates **small-sample flukes** (via Empirical Bayes shrinkage) and **team-outcome / cross-role bias** (via merit weighting and role-relative impact deltas).

#### Step 1: Role Baseline Impact
Across the account's entire queue-filtered match history, compute the player's own baseline average Impact Score per role $r$:

$$\mu_{\text{role}}(r) = \frac{1}{|M_r|} \sum_{j \in M_r} \text{impact\_score}_j \quad (\text{default } 50.0)$$

#### Step 2: Empirical Bayes Shrinkage Components per `(champion, role)` with $n$ games

1. **Bayesian Win Rate** (prior $\mu_0 = 50\%$, strength $m_{\text{WR}} = 10$):
   $$\text{bayes\_wr} = 100 \cdot \frac{\text{wins} + 0.50 \cdot 10}{n + 10}$$

2. **Merit-Based Deserved Win Rate** (prior $\mu_0 = 50\%$, strength $m_{\text{des}} = 8$):
   Each match receives merit credit $c_j \in [0, 1]$ from its Silver `game_classification`:

   | `game_classification` | Merit Credit $c_j$ |
   | :--- | :---: |
   | `Hard Carried` | `1.00` |
   | `Solid Win` | `0.95` |
   | `Team Gap / Unlucky Loss` | `0.65` |
   | `Carried by Team` | `0.60` |
   | `Close Loss` | `0.30` |
   | `Lane Mistake` | `0.05` |
   | `Tough Loss` | `0.00` |

   $$\text{deserved\_wr} = 100 \cdot \frac{\sum_{j=1}^{n} c_j + 0.50 \cdot 8}{n + 8}$$

   $$\text{wr\_luck\_gap} = \text{raw\_wr} - \text{deserved\_wr}$$
   *(Positive = carried/lucky streak; negative = unlucky losses or mid/late closing deficit.)*

3. **Shrunk Impact & Role-Relative Score** (prior $\mu_{\text{role}}(r)$, strength $m_{\text{imp}} = 5$):
   $$\text{impact\_shrunk} = \frac{\sum_{j} \text{impact\_score}_j + \mu_{\text{role}}(r) \cdot 5}{n_{\text{imp}} + 5}$$

   $$\Delta_{\text{shrunk}} = \text{impact\_shrunk} - \mu_{\text{role}}(r)$$

   $$\text{role\_rel\_score} = 50.0 + \frac{50.0}{15.0} \cdot \text{clamp}(\Delta_{\text{shrunk}},\ -15.0,\ +15.0)$$

4. **Top-4 Lobby Consistency** (prior $40\%$ since 4 of 10 players finish Top 4, strength $m_{\text{top4}} = 6$):
   $$\text{top4\_shrunk} = 100 \cdot \frac{\text{top4\_hits} + 0.40 \cdot 6}{n_{\text{ranked}} + 6}$$

5. **Laning & Anti-Collapse Stability** (prior $75\%$ non-lane-mistake rate, strength $m_{\text{stab}} = 5$):
   $$\text{gd14\_norm} = \text{clamp}\!\left(50.0 + \frac{\overline{\text{GD@14}}}{30.0},\ 0.0,\ 100.0\right) \quad (\text{default } 50.0)$$

   $$\text{stability} = 100 \cdot \frac{(n - \text{lane\_mistakes}) + 0.75 \cdot 5}{n + 5}$$

   $$\text{lane\_score} = 0.60 \cdot \text{gd14\_norm} + 0.40 \cdot \text{stability}$$

#### Step 3: Composite Mastery Score (`0–100`)

$$\text{mastery\_score} = \text{clamp}\Big(0.35 \cdot \text{impact\_shrunk} + 0.15 \cdot \text{role\_rel\_score} + 0.20 \cdot \text{bayes\_wr} + 0.15 \cdot \text{top4\_shrunk} + 0.15 \cdot \text{lane\_score},\ 0,\ 100\Big)$$

*(50% total individual impact + 20% Bayesian WR + 15% Top-4 consistency + 15% laning & stability.)*

#### Step 4: 4-Quadrant Matrix & Sample Confidence

Let:
- $\text{high\_perf} \iff (\text{impact\_shrunk} \ge 55.0) \lor (\text{impact\_shrunk} \ge \mu_{\text{role}}(r) \land \text{impact\_shrunk} \ge 46.0)$
- $\text{high\_wr} \iff \text{bayes\_wr} \ge 50.0$

| Individual Performance | Bayesian WR $\ge 50\%$ | Bayesian WR $< 50\%$ |
| :--- | :--- | :--- |
| **High Performance** | **`Core`** — Prioritize / Primary climb pick | **`Underrated`** — High merit; fix closing or unlucky sample |
| **Low Performance** | **`Inflated`** — Winning despite low impact (carried / volatile) | **`Drop`** — Low impact & losing; drop from pool |

- **Confidence tiers:** `High` ($n \ge 15$), `Medium` ($8 \le n < 15$), `Low` ($n < 8$).

---

### 4.3 Continuous Absolute LP Progression

Implemented in `compute_absolute_lp()` ([config.py](../src/config.py)). Maps Riot's discrete tier/division hierarchy onto a continuous integer axis for plotting multi-account climb curves:

$$\text{absolute\_lp} = 400 \cdot \text{tier\_idx} + \begin{cases} \max(0, \text{LP}) & \text{if tier} \in \{\text{MASTER, GRANDMASTER, CHALLENGER}\} \\ 100 \cdot \text{div\_idx} + \max(0, \text{LP}) & \text{otherwise} \end{cases}$$

Where $\text{tier\_idx} \in \{\text{IRON}=0, \text{BRONZE}=1, \text{SILVER}=2, \text{GOLD}=3, \text{PLATINUM}=4, \text{EMERALD}=5, \text{DIAMOND}=6, \text{MASTER+}=7\}$ and $\text{div\_idx} \in \{\text{IV}=0, \text{III}=1, \text{II}=2, \text{I}=3\}$.

---

### 4.4 Champion Lab 6-Pillar Radar & Automated Coach Rules

Implemented inside `GET /api/champion-analytics` ([server.py](../src/api/server.py)).

#### 6-Pillar Radar Formulas (Computed Separately for Overall, Wins, and Losses)
Every axis is clamped to $[10.0,\ 100.0]$ using role-aware denominators (`is_support = (primary_role == "UTILITY")`):

| Pillar | Formula |
| :--- | :--- |
| **Laning** | $\text{clamp}(50 + \overline{\text{GD@14}} / 20 + \overline{\text{XPD@14}} / 35)$ *(Support)* · $\text{clamp}(50 + \overline{\text{GD@14}} / 32)$ *(Other roles)* |
| **Survivability** | $\text{clamp}(45 + 11 \cdot \overline{\text{KDA}} - 6.5 \cdot \max(0, \overline{\text{deaths}} - 3.5))$ |
| **Damage** | $\text{clamp}((\overline{\text{DPM}} / (420 \text{ if sup else } 850)) \cdot 85)$ |
| **Tempo & KP** | $\text{clamp}((\overline{\text{KP}} / 0.65) \cdot 65 + \min(35, (7.5 \text{ if sup else } 10.5) \cdot \overline{\text{roams}}))$ |
| **Objectives** | $\text{clamp}((\overline{\text{ObjTurretDmg/min}} / (160 \text{ if sup else } 460)) \cdot 85)$ |
| **Vision** | $\text{clamp}((\overline{\text{Vision/min}} / (2.0 \text{ if sup else } 1.05)) \cdot 80)$ |

#### Lead Conversion, Game Length & Coach Diagnostics
- **Lead Conversion (`@14m`):** Buckets games into `Ahead (>= +500g)`, `Even (-499g to +499g)`, and `Behind (<= -500g)` and computes win rate per bucket.
- **Game Length Buckets:** `Early (<25m)`, `Mid (25–32m)`, `Late (32m+)`.
- **Automated Coach Cards (up to 5 strengths & 5 weaknesses):** Evaluates deterministic statistical thresholds on `avg_gold_diff_14` (`>= +350` vs `<= -250`), lead-conversion rate (`>= 70%` vs `< 55%`), average deaths (`<= 4.2` vs `>= 6.0` or loss death spike `>= +2.2`), roam takedowns (`>= 3.0/g` sup / `>= 2.0/g` non-sup strength vs `< 0.8/g` for solo laners), early solo K/D (`>= 0.6` vs `>= 0.7`), average Impact (`>= 62.0`), control wards (`< 1.0/g`) / vision/min (`>= 1.6` sup / `0.95` non-sup), and early-vs-late fade (`>= 20%` WR drop after 32m).
