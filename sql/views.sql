-- =============================================================================
-- Quinn & Multi-Champion Live Matchup Guide — Gold SQL Views (Module 4)
-- Powers Tabs 1, 2, and 3 directly from SQLite (portable to PostgreSQL).
-- =============================================================================

-- 1. Enriched personal match history (all tracked accounts, excluding remakes)
DROP VIEW IF EXISTS vw_tracked_matches;
CREATE VIEW vw_tracked_matches AS
SELECT
    p.match_id,
    p.puuid,
    COALESCE(a.account_label, a.game_name || '#' || a.tag_line) AS account_display,
    a.game_name,
    a.tag_line,
    a.platform_region,
    m.queue_id,
    CASE m.queue_id
        WHEN 420 THEN 'Ranked Solo/Duo'
        WHEN 440 THEN 'Ranked Flex'
        WHEN 400 THEN 'Normal Draft'
        WHEN 480 THEN 'Swiftplay'
        WHEN 490 THEN 'Swiftplay'
        WHEN 430 THEN 'Normal Blind'
        WHEN 450 THEN 'ARAM'
        WHEN 700 THEN 'Clash'
        WHEN 1700 THEN 'Arena'
        ELSE 'Other (' || m.queue_id || ')'
    END AS queue_name,
    m.patch,
    m.game_creation_ts,
    m.game_duration_sec,
    p.champion_id,
    mc.name AS champion_name,
    mc.icon_url AS champion_icon_url,
    p.team_position,
    p.opponent_champion_id,
    ec.name AS opponent_champion_name,
    ec.icon_url AS opponent_icon_url,
    p.win,
    p.kills,
    p.deaths,
    p.assists,
    ROUND(CAST(p.kills + p.assists AS REAL) / CASE WHEN p.deaths = 0 THEN 1 ELSE p.deaths END, 2) AS kda_ratio,
    p.cs_total,
    ROUND(CAST(p.cs_total AS REAL) / (CASE WHEN m.game_duration_sec > 0 THEN m.game_duration_sec / 60.0 ELSE 1.0 END), 2) AS cs_per_min,
    p.gold_earned,
    p.total_damage_to_champions,
    ROUND(CAST(p.total_damage_to_champions AS REAL) / (CASE WHEN m.game_duration_sec > 0 THEN m.game_duration_sec / 60.0 ELSE 1.0 END), 1) AS dmg_per_min,
    p.damage_to_objectives,
    p.damage_to_turrets,
    p.vision_score,
    p.control_wards_bought,
    p.kill_participation,
    p.keystone_rune_id,
    kr.name AS keystone_name,
    p.starting_item_id,
    si.name AS starting_item_name,
    p.item0,
    p.item1,
    p.item2,
    p.item3,
    p.item4,
    p.item5,
    p.item6,
    p.role_bound_item,
    p.impact_score,
    p.impact_rank,
    p.game_classification,
    t.gold_at_14,
    t.xp_at_14,
    t.cs_at_14,
    t.gold_diff_at_14,
    t.xp_diff_at_14,
    t.cs_diff_at_14,
    COALESCE(t.early_solo_kills, 0) AS early_solo_kills,
    COALESCE(t.early_solo_deaths, 0) AS early_solo_deaths,
    COALESCE(t.roam_kills, 0) AS roam_kills,
    COALESCE(t.roam_assists, 0) AS roam_assists,
    t.first_tower_sec,
    r.review_id,
    r.laning_outcome,
    r.trading_execution,
    r.roaming_impact,
    r.biggest_reason,
    r.match_note,
    r.reviewed_at,
    CASE WHEN d.match_id IS NOT NULL THEN 1 ELSE 0 END AS is_review_dismissed
FROM fact_match_participants p
JOIN fact_matches m
    ON m.match_id = p.match_id
JOIN accounts a
    ON a.puuid = p.puuid
JOIN dim_champions mc
    ON mc.champion_id = p.champion_id
LEFT JOIN dim_champions ec
    ON ec.champion_id = p.opponent_champion_id
LEFT JOIN fact_lane_timeline t
    ON t.match_id = p.match_id AND t.puuid = p.puuid
LEFT JOIN dim_runes kr
    ON kr.rune_id = p.keystone_rune_id
LEFT JOIN dim_items si
    ON si.item_id = p.starting_item_id
LEFT JOIN gold_match_reviews r
    ON r.match_id = p.match_id AND r.puuid = p.puuid
LEFT JOIN dismissed_match_reviews d
    ON d.match_id = p.match_id AND d.puuid = p.puuid
WHERE a.is_active = 1
  AND p.is_tracked_account = 1
  AND m.is_remake = 0
  AND m.queue_id NOT IN (830, 840, 850, 870, 880, 890);


-- 2. Matchup summary: combines automated Silver stats with manual Gold guides
DROP VIEW IF EXISTS vw_matchup_summary;
CREATE VIEW vw_matchup_summary AS
WITH matchup_stats AS (
    SELECT
        champion_id AS my_champion_id,
        team_position AS my_role,
        opponent_champion_id AS enemy_champion_id,
        COUNT(*) AS games_played,
        SUM(win) AS wins,
        ROUND(100.0 * AVG(win), 1) AS win_rate_pct,
        ROUND(AVG(kills), 1) AS avg_kills,
        ROUND(AVG(deaths), 1) AS avg_deaths,
        ROUND(AVG(assists), 1) AS avg_assists,
        ROUND(AVG(kda_ratio), 2) AS avg_kda,
        ROUND(AVG(gold_diff_at_14), 0) AS avg_gold_diff_14,
        ROUND(AVG(xp_diff_at_14), 0) AS avg_xp_diff_14,
        ROUND(AVG(cs_diff_at_14), 1) AS avg_cs_diff_14,
        ROUND(AVG(early_solo_kills), 2) AS avg_early_solo_kills,
        ROUND(AVG(early_solo_deaths), 2) AS avg_early_solo_deaths,
        ROUND(AVG(roam_kills + roam_assists), 2) AS avg_roam_takedowns,
        ROUND(100.0 * AVG(kill_participation), 1) AS avg_kp_pct,
        ROUND(AVG(dmg_per_min), 0) AS avg_dmg_per_min,
        ROUND(AVG(damage_to_objectives), 0) AS avg_obj_dmg,
        ROUND(AVG(impact_score), 1) AS avg_impact_score,
        ROUND(AVG(impact_rank), 1) AS avg_impact_rank
    FROM vw_tracked_matches
    WHERE opponent_champion_id IS NOT NULL
      AND team_position != 'UNKNOWN'
    GROUP BY champion_id, team_position, opponent_champion_id
),
all_pairs AS (
    SELECT my_champion_id, my_role, enemy_champion_id FROM matchup_stats
    UNION
    SELECT my_champion_id, my_role, enemy_champion_id FROM gold_matchup_guides
)
SELECT
    ap.my_champion_id,
    mc.name AS my_champion_name,
    ap.my_role,
    ap.enemy_champion_id,
    ec.name AS enemy_champion_name,
    ec.icon_url AS enemy_icon_url,
    COALESCE(ms.games_played, 0) AS games_played,
    COALESCE(ms.wins, 0) AS wins,
    ms.win_rate_pct,
    ms.avg_kills,
    ms.avg_deaths,
    ms.avg_assists,
    ms.avg_kda,
    ms.avg_gold_diff_14,
    ms.avg_xp_diff_14,
    ms.avg_cs_diff_14,
    ms.avg_early_solo_kills,
    ms.avg_early_solo_deaths,
    ms.avg_roam_takedowns,
    ms.avg_kp_pct,
    ms.avg_dmg_per_min,
    ms.avg_obj_dmg,
    ms.avg_impact_score,
    ms.avg_impact_rank,
    g.guide_id,
    COALESCE(g.difficulty_tier, 'Medium') AS difficulty_tier,
    g.enemy_key_cooldowns,
    g.recommended_keystone_id,
    g.recommended_secondary_tree,
    g.recommended_summoners,
    g.recommended_starting_item,
    g.early_game_plan,
    g.mid_game_plan,
    g.late_game_plan,
    g.core_build_notes,
    g.situational_items_notes,
    g.updated_at AS guide_updated_at
FROM all_pairs ap
JOIN dim_champions mc ON mc.champion_id = ap.my_champion_id
JOIN dim_champions ec ON ec.champion_id = ap.enemy_champion_id
LEFT JOIN matchup_stats ms
    ON ms.my_champion_id = ap.my_champion_id
   AND ms.my_role = ap.my_role
   AND ms.enemy_champion_id = ap.enemy_champion_id
LEFT JOIN gold_matchup_guides g
    ON g.my_champion_id = ap.my_champion_id
   AND g.my_role = ap.my_role
   AND g.enemy_champion_id = ap.enemy_champion_id;


-- 3. Pending post-match reviews queue (ordered newest first, excluding dismissed backlog)
DROP VIEW IF EXISTS vw_pending_reviews;
CREATE VIEW vw_pending_reviews AS
SELECT *
FROM vw_tracked_matches
WHERE review_id IS NULL
  AND is_review_dismissed = 0
ORDER BY game_creation_ts DESC;


-- 4. Best historical keystone per champion + role + enemy
DROP VIEW IF EXISTS vw_matchup_best_keystones;
CREATE VIEW vw_matchup_best_keystones AS
SELECT
    champion_id AS my_champion_id,
    team_position AS my_role,
    opponent_champion_id AS enemy_champion_id,
    keystone_rune_id,
    COALESCE(keystone_name, 'Unknown') AS keystone_name,
    COUNT(*) AS games,
    SUM(win) AS wins,
    ROUND(100.0 * AVG(win), 1) AS win_rate_pct
FROM vw_tracked_matches
WHERE keystone_rune_id IS NOT NULL
  AND opponent_champion_id IS NOT NULL
GROUP BY champion_id, team_position, opponent_champion_id, keystone_rune_id, keystone_name;


-- 5. Best historical starting item per champion + role + enemy
DROP VIEW IF EXISTS vw_matchup_best_starters;
CREATE VIEW vw_matchup_best_starters AS
SELECT
    champion_id AS my_champion_id,
    team_position AS my_role,
    opponent_champion_id AS enemy_champion_id,
    starting_item_id,
    COALESCE(starting_item_name, 'Item #' || starting_item_id) AS starting_item_name,
    COUNT(*) AS games,
    SUM(win) AS wins,
    ROUND(100.0 * AVG(win), 1) AS win_rate_pct
FROM vw_tracked_matches
WHERE starting_item_id IS NOT NULL
  AND opponent_champion_id IS NOT NULL
GROUP BY champion_id, team_position, opponent_champion_id, starting_item_id, starting_item_name;


-- 6. Latest rank snapshot per account & ranked queue
DROP VIEW IF EXISTS vw_latest_ranks;
CREATE VIEW vw_latest_ranks AS
WITH ranked AS (
    SELECT
        rs.*,
        COALESCE(a.account_label, a.game_name || '#' || a.tag_line) AS account_display,
        a.game_name,
        a.tag_line,
        a.platform_region,
        ROW_NUMBER() OVER (
            PARTITION BY rs.puuid, rs.queue_type
            ORDER BY rs.captured_at DESC, rs.snapshot_id DESC
        ) AS rn
    FROM fact_rank_snapshots rs
    JOIN accounts a ON a.puuid = rs.puuid
    WHERE a.is_active = 1
)
SELECT
    snapshot_id,
    puuid,
    account_display,
    game_name,
    tag_line,
    platform_region,
    queue_type,
    tier,
    division,
    league_points,
    absolute_lp,
    wins,
    losses,
    ROUND(100.0 * wins / NULLIF(wins + losses, 0), 1) AS ranked_win_rate_pct,
    captured_at
FROM ranked
WHERE rn = 1;
