-- =============================================================================
-- Quinn & Multi-Champion Live Matchup Guide — SQLite Schema (Module 1)
-- Architecture: Medallion Pattern (Bronze -> Silver -> Gold)
-- Note: Written in portable SQLite DDL designed for seamless PostgreSQL migration.
-- =============================================================================

PRAGMA foreign_keys = ON;

-- =============================================================================
-- 1. BRONZE LAYER (Raw API Payloads — Source of Truth for Reprocessing)
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw_matches (
    match_id        TEXT PRIMARY KEY,              -- e.g., 'NA1_5123456789'
    routing_region  TEXT NOT NULL,                 -- 'americas', 'europe', 'asia', 'sea'
    payload_json    TEXT NOT NULL,                 -- Full Match-V5 JSON string
    ingested_at     TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

CREATE TABLE IF NOT EXISTS raw_timelines (
    match_id        TEXT PRIMARY KEY,
    payload_json    TEXT NOT NULL,                 -- Full Match-V5 Timeline JSON string
    ingested_at     TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (match_id) REFERENCES raw_matches (match_id) ON DELETE CASCADE
);


-- =============================================================================
-- 2. SILVER LAYER — DIMENSIONS (Accounts & Data Dragon Static Reference Data)
-- =============================================================================

CREATE TABLE IF NOT EXISTS accounts (
    puuid           TEXT PRIMARY KEY,              -- Permanent Riot PUUID (78 chars)
    game_name       TEXT NOT NULL,                 -- Riot ID name (before #)
    tag_line        TEXT NOT NULL,                 -- Riot ID tag (after #)
    platform_region TEXT NOT NULL,                 -- e.g., 'NA1', 'LA1', 'LA2', 'EUW1'
    routing_region  TEXT NOT NULL,                 -- e.g., 'americas', 'europe', 'asia', 'sea'
    account_label   TEXT,                          -- e.g., 'Main', 'Quinn OTP Smurf'
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at      TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    UNIQUE (game_name, tag_line, platform_region)
);

CREATE TABLE IF NOT EXISTS dim_champions (
    champion_id     INTEGER PRIMARY KEY,           -- Riot numeric key (e.g., 133 = Quinn)
    champion_key    TEXT NOT NULL UNIQUE,          -- DDragon string ID (e.g., 'Quinn', 'MonkeyKing')
    name            TEXT NOT NULL,                 -- Display name (e.g., 'Quinn', 'Wukong')
    title           TEXT,
    icon_url        TEXT,
    ddragon_version TEXT NOT NULL,
    updated_at      TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

CREATE TABLE IF NOT EXISTS dim_items (
    item_id         INTEGER PRIMARY KEY,           -- Riot item ID (e.g., 3142 = Youmuu's)
    name            TEXT NOT NULL,
    gold_total      INTEGER,
    icon_url        TEXT,
    ddragon_version TEXT NOT NULL,
    updated_at      TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

CREATE TABLE IF NOT EXISTS dim_runes (
    rune_id         INTEGER PRIMARY KEY,           -- Keystone or sub-rune ID (e.g., 8005 = PTA)
    tree_id         INTEGER NOT NULL,              -- Style ID (e.g., 8000 = Precision)
    tree_name       TEXT NOT NULL,
    name            TEXT NOT NULL,
    is_keystone     INTEGER NOT NULL DEFAULT 0 CHECK (is_keystone IN (0, 1)),
    icon_url        TEXT,
    ddragon_version TEXT NOT NULL,
    updated_at      TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);


-- =============================================================================
-- 3. SILVER LAYER — FACTS (Matches, Participants, Timeline & Rank Snapshots)
-- =============================================================================

CREATE TABLE IF NOT EXISTS fact_matches (
    match_id          TEXT PRIMARY KEY,
    queue_id          INTEGER NOT NULL,            -- 420 = Ranked Solo/Duo, 440 = Ranked Flex
    game_version      TEXT NOT NULL,               -- Full version string, e.g., '14.23.636.9832'
    patch             TEXT NOT NULL,               -- Major.Minor patch, e.g., '14.23'
    game_creation_ts  INTEGER NOT NULL,            -- Unix epoch milliseconds
    game_duration_sec INTEGER NOT NULL,
    winning_team_id   INTEGER CHECK (winning_team_id IN (100, 200)),
    is_remake         INTEGER NOT NULL DEFAULT 0 CHECK (is_remake IN (0, 1)),
    transformed_at    TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (match_id) REFERENCES raw_matches (match_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS fact_match_participants (
    match_id                   TEXT NOT NULL,
    puuid                      TEXT NOT NULL,
    riot_id_name               TEXT,               -- Display name at match time (for scoreboard)
    participant_id             INTEGER NOT NULL CHECK (participant_id BETWEEN 1 AND 10),
    team_id                    INTEGER NOT NULL CHECK (team_id IN (100, 200)),
    is_tracked_account         INTEGER NOT NULL DEFAULT 0 CHECK (is_tracked_account IN (0, 1)),

    -- Champion & Lane Matchup Context
    champion_id                INTEGER NOT NULL,
    team_position              TEXT NOT NULL CHECK (
                                   team_position IN ('TOP', 'JUNGLE', 'MIDDLE', 'BOTTOM', 'UTILITY', 'UNKNOWN')
                               ),
    opponent_puuid             TEXT,               -- Lane opponent on enemy team with same team_position
    opponent_champion_id       INTEGER,
    win                        INTEGER NOT NULL CHECK (win IN (0, 1)),

    -- Core Performance Stats
    kills                      INTEGER NOT NULL DEFAULT 0,
    deaths                     INTEGER NOT NULL DEFAULT 0,
    assists                    INTEGER NOT NULL DEFAULT 0,
    cs_total                   INTEGER NOT NULL DEFAULT 0, -- totalMinionsKilled + neutralMinionsKilled
    gold_earned                INTEGER NOT NULL DEFAULT 0,
    total_damage_to_champions  INTEGER NOT NULL DEFAULT 0,
    damage_to_objectives       INTEGER NOT NULL DEFAULT 0,
    damage_to_turrets          INTEGER NOT NULL DEFAULT 0,
    vision_score               INTEGER NOT NULL DEFAULT 0,
    control_wards_bought       INTEGER NOT NULL DEFAULT 0,
    kill_participation         REAL,               -- 0.0 to 1.0

    -- Runes, Summoners & Items (Logical joins to dim_runes / dim_items to survive patch removals)
    keystone_rune_id           INTEGER,
    primary_tree_id            INTEGER,
    secondary_tree_id          INTEGER,
    summoner1_id               INTEGER,
    summoner2_id               INTEGER,
    starting_item_id           INTEGER,            -- Extracted from Timeline purchase events (< 2:00)
    item0                      INTEGER,            -- NULL if slot is empty (Riot 0 -> NULL in Silver)
    item1                      INTEGER,
    item2                      INTEGER,
    item3                      INTEGER,
    item4                      INTEGER,
    item5                      INTEGER,
    item6                      INTEGER,            -- Trinket slot
    role_bound_item            INTEGER,            -- Season 16 role-quest slot (e.g. ADC 7th boots slot)

    -- Team Ponderated Qualification (Calculated in Module 3)
    impact_score               REAL CHECK (impact_score IS NULL OR (impact_score >= 0 AND impact_score <= 100)),
    impact_rank                INTEGER CHECK (impact_rank IS NULL OR (impact_rank BETWEEN 1 AND 10)),
    game_classification        TEXT,               -- e.g., 'Hard Carried', 'Team Gap / Unlucky Loss'

    PRIMARY KEY (match_id, puuid),
    UNIQUE (match_id, participant_id),
    FOREIGN KEY (match_id) REFERENCES fact_matches (match_id) ON DELETE CASCADE,
    FOREIGN KEY (champion_id) REFERENCES dim_champions (champion_id),
    FOREIGN KEY (opponent_champion_id) REFERENCES dim_champions (champion_id)
);

CREATE TABLE IF NOT EXISTS fact_lane_timeline (
    match_id           TEXT NOT NULL,
    puuid              TEXT NOT NULL,

    -- Minute 14 Laning Benchmarks (end of turret plates)
    gold_at_14         INTEGER,
    xp_at_14           INTEGER,
    cs_at_14           INTEGER,
    gold_diff_at_14    INTEGER,                    -- Your stat minus lane opponent's stat @ 14:00
    xp_diff_at_14      INTEGER,
    cs_diff_at_14      INTEGER,

    -- Early Laning & Roam Tempo
    early_solo_kills   INTEGER NOT NULL DEFAULT 0, -- Solo kills before 14:00
    early_solo_deaths  INTEGER NOT NULL DEFAULT 0, -- Solo deaths before 14:00
    roam_kills         INTEGER NOT NULL DEFAULT 0, -- Kills outside assigned lane zone (4:00-20:00)
    roam_assists       INTEGER NOT NULL DEFAULT 0, -- Assists outside assigned lane zone (4:00-20:00)
    first_tower_sec    INTEGER,                    -- Seconds when player's team took first tower

    PRIMARY KEY (match_id, puuid),
    FOREIGN KEY (match_id, puuid)
        REFERENCES fact_match_participants (match_id, puuid)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS fact_rank_snapshots (
    snapshot_id        INTEGER PRIMARY KEY,
    puuid              TEXT NOT NULL,
    queue_type         TEXT NOT NULL CHECK (
                           queue_type IN ('RANKED_SOLO_5x5', 'RANKED_FLEX_SR')
                       ),
    tier               TEXT NOT NULL CHECK (
                           tier IN (
                               'IRON', 'BRONZE', 'SILVER', 'GOLD',
                               'PLATINUM', 'EMERALD', 'DIAMOND',
                               'MASTER', 'GRANDMASTER', 'CHALLENGER'
                           )
                       ),
    division           TEXT CHECK (division IS NULL OR division IN ('I', 'II', 'III', 'IV')),
    league_points      INTEGER NOT NULL DEFAULT 0 CHECK (league_points >= 0),
    absolute_lp        INTEGER NOT NULL DEFAULT 0, -- Continuous numeric score for climb plotting
    wins               INTEGER NOT NULL DEFAULT 0 CHECK (wins >= 0),
    losses             INTEGER NOT NULL DEFAULT 0 CHECK (losses >= 0),
    captured_at        TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (puuid) REFERENCES accounts (puuid) ON DELETE CASCADE
);


-- =============================================================================
-- 4. GOLD LAYER — CURATED GUIDE & POST-MATCH REVIEWS (User Read / Write)
-- =============================================================================

CREATE TABLE IF NOT EXISTS gold_matchup_guides (
    guide_id                   INTEGER PRIMARY KEY,
    my_champion_id             INTEGER NOT NULL,
    my_role                    TEXT NOT NULL CHECK (
                                   my_role IN ('TOP', 'JUNGLE', 'MIDDLE', 'BOTTOM', 'UTILITY')
                               ),
    enemy_champion_id          INTEGER NOT NULL,

    -- Header & Danger Alert
    difficulty_tier            TEXT NOT NULL DEFAULT 'Medium' CHECK (
                                   difficulty_tier IN ('Easy', 'Medium', 'Hard')
                               ),
    enemy_key_cooldowns        TEXT,               -- Danger box shown on loading screen

    -- Pre-Game Setup
    recommended_keystone_id    INTEGER,
    recommended_secondary_tree TEXT,
    recommended_summoners      TEXT,               -- e.g., 'Flash / Ignite'
    recommended_starting_item  TEXT,               -- e.g., 'Doran''s Blade' or 'Long Sword + Refillable'

    -- Tactical Game Plan (Editable Live in Streamlit)
    early_game_plan            TEXT,               -- Lv 1-5: Trading patterns, wave state, level spikes
    mid_game_plan              TEXT,               -- Lv 6-13: Roam windows, push before R, skirmishes
    late_game_plan             TEXT,               -- Lv 14+: Side-lane pressure vs. 5v5 flanking
    core_build_notes           TEXT,               -- Core 3-item path
    situational_items_notes    TEXT,               -- Defensive / anti-heal / armor pen swaps

    created_at                 TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    updated_at                 TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),

    UNIQUE (my_champion_id, my_role, enemy_champion_id),
    FOREIGN KEY (my_champion_id) REFERENCES dim_champions (champion_id),
    FOREIGN KEY (enemy_champion_id) REFERENCES dim_champions (champion_id)
);

CREATE TABLE IF NOT EXISTS gold_match_reviews (
    review_id          INTEGER PRIMARY KEY,
    match_id           TEXT NOT NULL,
    puuid              TEXT NOT NULL,

    -- Activity 6: The 5 Post-Match Review Questions
    laning_outcome     TEXT NOT NULL CHECK (
                           laning_outcome IN (
                               'Won Hard',
                               'Slight Lead',
                               'Even',
                               'Slight Behind',
                               'Lost Hard'
                           )
                       ),
    trading_execution  TEXT NOT NULL CHECK (
                           trading_execution IN (
                               'Followed Plan',
                               'Misused Key Cooldown',
                               'Got Out-Sustained/Poked',
                               'Ganked/Camped'
                           )
                       ),
    roaming_impact     TEXT NOT NULL CHECK (
                           roaming_impact IN (
                               'Great Roams',
                               'Roamed & Lost Waves/Plates',
                               'Stayed in Lane Too Long',
                               'N/A'
                           )
                       ),
    biggest_reason     TEXT NOT NULL CHECK (
                           biggest_reason IN (
                               'My Lane/Roam Snowball',
                               'My Macro/Positioning Mistake',
                               'Team/Jungle Diff',
                               'Bad Build/Runes'
                           )
                       ),
    match_note         TEXT,                       -- Free-text takeaway for next time

    appended_to_guide  INTEGER NOT NULL DEFAULT 0 CHECK (appended_to_guide IN (0, 1)),
    reviewed_at        TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),

    UNIQUE (match_id, puuid),
    FOREIGN KEY (match_id, puuid)
        REFERENCES fact_match_participants (match_id, puuid)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS dismissed_match_reviews (
    match_id     TEXT NOT NULL,
    puuid        TEXT NOT NULL,
    dismissed_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    PRIMARY KEY (match_id, puuid),
    FOREIGN KEY (match_id, puuid)
        REFERENCES fact_match_participants (match_id, puuid)
        ON DELETE CASCADE
);


-- =============================================================================
-- 5. TRIGGERS & INDEXES
-- =============================================================================

CREATE TRIGGER IF NOT EXISTS trg_guides_updated_at
AFTER UPDATE ON gold_matchup_guides
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE gold_matchup_guides
    SET updated_at = CURRENT_TIMESTAMP
    WHERE guide_id = NEW.guide_id;
END;

CREATE INDEX IF NOT EXISTS idx_matches_creation_ts
    ON fact_matches (game_creation_ts DESC);

CREATE INDEX IF NOT EXISTS idx_matches_queue_patch
    ON fact_matches (queue_id, patch);

CREATE INDEX IF NOT EXISTS idx_participants_tracked_match
    ON fact_match_participants (is_tracked_account, match_id);

CREATE INDEX IF NOT EXISTS idx_participants_matchup
    ON fact_match_participants (is_tracked_account, champion_id, team_position, opponent_champion_id);

CREATE INDEX IF NOT EXISTS idx_participants_puuid
    ON fact_match_participants (puuid);

CREATE INDEX IF NOT EXISTS idx_rank_snapshots_account_time
    ON fact_rank_snapshots (puuid, queue_type, captured_at DESC);

CREATE INDEX IF NOT EXISTS idx_guides_lookup
    ON gold_matchup_guides (my_champion_id, my_role, enemy_champion_id);
