export interface Champion {
  champion_id: number;
  champion_key: string;
  name: string;
  title?: string | null;
  icon_url?: string | null;
}

export interface Keystone {
  rune_id: number;
  tree_id: number;
  tree_name: string;
  name: string;
  icon_url?: string | null;
}

export interface Account {
  puuid: string;
  game_name: string;
  tag_line: string;
  platform_region: string;
  routing_region: string;
  account_label?: string | null;
  is_active: number;
}

export interface DbStats {
  champions: number;
  accounts: number;
  raw_matches: number;
  tracked_matches: number;
  pending_reviews: number;
  guides: number;
}

export interface MetaResponse {
  champions: Champion[];
  keystones: Keystone[];
  accounts: Account[];
  stats: DbStats;
  has_api_key: boolean;
  api_key_preview: string;
  regions: string[];
  roles: string[];
  difficulty_tiers: ("Easy" | "Medium" | "Hard")[];
  review_options: {
    laning_outcomes: string[];
    trading_executions: string[];
    roaming_impacts: string[];
    biggest_reasons: string[];
  };
}

export interface MatchItem {
  item_id: number;
  name: string;
  icon_url?: string | null;
  is_trinket: boolean;
  is_role_bound?: boolean;
}

export interface TrackedMatch {
  match_id: string;
  puuid: string;
  account_display: string;
  queue_id: number;
  queue_name: string;
  patch: string;
  game_creation_ts: number;
  game_duration_sec: number;
  champion_id: number;
  champion_name: string;
  champion_icon_url?: string | null;
  team_position: string;
  opponent_champion_id?: number | null;
  opponent_champion_name?: string | null;
  opponent_icon_url?: string | null;
  win: number;
  kills: number;
  deaths: number;
  assists: number;
  kda_ratio: number;
  cs_total: number;
  cs_per_min: number;
  gold_earned: number;
  total_damage_to_champions: number;
  dmg_per_min: number;
  damage_to_objectives: number;
  damage_to_turrets: number;
  vision_score: number;
  kill_participation?: number | null;
  keystone_name?: string | null;
  starting_item_name?: string | null;
  impact_score?: number | null;
  impact_rank?: number | null;
  game_classification?: string | null;
  gold_diff_at_14?: number | null;
  xp_diff_at_14?: number | null;
  cs_diff_at_14?: number | null;
  early_solo_kills: number;
  early_solo_deaths: number;
  roam_kills: number;
  roam_assists: number;
  first_tower_sec?: number | null;
  review_id?: number | null;
  laning_outcome?: string | null;
  trading_execution?: string | null;
  roaming_impact?: string | null;
  biggest_reason?: string | null;
  match_note?: string | null;
  reviewed_at?: string | null;
  items: MatchItem[];
}

export interface MatchupGuide {
  guide_id?: number;
  my_champion_id: number;
  my_role: string;
  enemy_champion_id: number;
  difficulty_tier: "Easy" | "Medium" | "Hard";
  enemy_key_cooldowns?: string | null;
  recommended_keystone_id?: number | null;
  recommended_keystone_name?: string | null;
  recommended_secondary_tree?: string | null;
  recommended_summoners?: string | null;
  recommended_starting_item?: string | null;
  early_game_plan?: string | null;
  mid_game_plan?: string | null;
  late_game_plan?: string | null;
  core_build_notes?: string | null;
  situational_items_notes?: string | null;
  updated_at?: string | null;
}

export interface MatchupStats {
  games_played: number;
  wins: number;
  win_rate_pct?: number | null;
  avg_kills?: number | null;
  avg_deaths?: number | null;
  avg_assists?: number | null;
  avg_kda?: number | null;
  avg_gold_diff_14?: number | null;
  avg_xp_diff_14?: number | null;
  avg_cs_diff_14?: number | null;
  avg_early_solo_kills?: number | null;
  avg_early_solo_deaths?: number | null;
  avg_roam_takedowns?: number | null;
  avg_kp_pct?: number | null;
  avg_first_tower_min?: number | null;
  avg_dmg_per_min?: number | null;
  avg_obj_dmg?: number | null;
  avg_impact_score?: number | null;
  avg_impact_rank?: number | null;
}

export interface ResolvedGuideAssets {
  keystone: { rune_id: number; name: string; tree_name: string; icon_url?: string | null } | null;
  runes: { name: string; icon_url?: string | null; is_tree: boolean }[];
  summoners: { name: string; icon_url: string }[];
  starting_items: { item_id: number; name: string; icon_url?: string | null }[];
  core_items: { item_id: number; name: string; icon_url?: string | null }[];
  situational_items: { item_id: number; name: string; icon_url?: string | null }[];
}

export interface MatchupResponse {
  my_champion: Champion;
  enemy_champion: Champion;
  my_role: string;
  guide: MatchupGuide | null;
  resolved_assets: ResolvedGuideAssets;
  stats: MatchupStats;
  best_setups: {
    keystones: { keystone_rune_id: number; keystone_name: string; icon_url?: string | null; games: number; wins: number; win_rate_pct: number }[];
    starters: { starting_item_id: number; starting_item_name: string; icon_url?: string | null; games: number; wins: number; win_rate_pct: number }[];
    winning_items: { item_id: number; item_name: string; icon_url?: string | null; picks: number; wins: number; win_rate_pct: number }[];
  };
  history: TrackedMatch[];
}

export interface ScoreboardParticipant {
  match_id: string;
  puuid: string;
  player_name: string;
  is_tracked_account: number;
  team_id: number;
  team_position: string;
  champion_name: string;
  champion_icon_url?: string | null;
  win: number;
  kills: number;
  deaths: number;
  assists: number;
  cs_total: number;
  gold_earned: number;
  total_damage_to_champions: number;
  damage_to_objectives: number;
  vision_score: number;
  kp_pct: number;
  gold_diff_at_14?: number | null;
  cs_diff_at_14?: number | null;
  roam_kills?: number | null;
  roam_assists?: number | null;
  impact_score?: number | null;
  impact_rank?: number | null;
  game_classification?: string | null;
}

export interface RankSnapshot {
  snapshot_id: number;
  puuid: string;
  account_display: string;
  platform_region: string;
  queue_type: string;
  tier: string;
  division?: string | null;
  league_points: number;
  absolute_lp: number;
  wins: number;
  losses: number;
  ranked_win_rate_pct?: number | null;
  captured_at: string;
}

export type ChampionQuadrant = "Core" | "Underrated" | "Inflated" | "Drop";

export interface ChampionMatrixPoint {
  champion_id: number | null;
  champion_name: string;
  champion_icon_url?: string | null;
  team_position: string;
  games: number;
  wins: number;
  raw_wr: number;
  bayes_wr: number;
  deserved_wr: number;
  wr_luck_gap: number;
  avg_impact: number;
  impact_shrunk: number;
  role_avg_impact: number;
  delta_impact: number;
  role_rel_score: number;
  top4_pct: number;
  top4_shrunk: number;
  avg_gd14: number | null;
  lane_score: number;
  mastery_score: number;
  quadrant: ChampionQuadrant | null;
  confidence: "High" | "Medium" | "Low";
  avg_kills: number;
  avg_deaths: number;
  avg_assists: number;
  avg_kda: number;
  avg_csm: number;
  avg_dpm: number;
  avg_kp: number;
}

export interface AnalyticsResponse {
  kpis: {
    games: number;
    wins: number;
    losses: number;
    win_rate_pct: number | null;
    avg_kda: number | null;
    avg_gold_diff_14: number | null;
    avg_impact_score: number | null;
    avg_roam_takedowns: number | null;
  };
  latest_ranks: RankSnapshot[];
  rank_history: {
    RANKED_SOLO_5x5: RankSnapshot[];
    RANKED_FLEX_SR: RankSnapshot[];
  };
  champion_breakdown: {
    champion_id: number;
    champion_name: string;
    champion_icon_url?: string | null;
    team_position: string;
    games: number;
    wins: number;
    win_rate_pct: number;
    avg_kda: number;
    avg_gold_diff_14: number | null;
    avg_impact_score: number | null;
    mastery_score?: number | null;
    quadrant?: ChampionQuadrant | null;
    deserved_wr?: number | null;
    bayes_wr?: number | null;
    delta_impact?: number | null;
    top4_pct?: number | null;
    confidence?: "High" | "Medium" | "Low" | null;
  }[];
  champion_matrix: ChampionMatrixPoint[];
  best_matchups: {
    champion_id: number;
    champion_name: string;
    champion_icon_url?: string | null;
    team_position: string;
    opponent_champion_id: number;
    opponent_champion_name: string;
    opponent_icon_url?: string | null;
    games: number;
    wins: number;
    win_rate_pct: number;
    avg_gold_diff_14: number | null;
    avg_impact_score: number | null;
  }[];
  worst_matchups: AnalyticsResponse["best_matchups"];
  match_trends: {
    match_id: string;
    game_creation_ts: number;
    champion_name: string;
    opponent_champion_name?: string | null;
    team_position: string;
    win: number;
    impact_score: number | null;
    gold_diff_at_14: number | null;
    roam_kills: number;
    roam_assists: number;
    roam_takedowns: number;
    game_classification?: string | null;
  }[];
  review_correlations: {
    trading_execution: { tag: string; games: number; wins: number; losses: number; win_rate_pct: number; loss_share_pct: number }[];
    roaming_impact: { tag: string; games: number; wins: number; losses: number; win_rate_pct: number; loss_share_pct: number }[];
    biggest_reason: { tag: string; games: number; wins: number; losses: number; win_rate_pct: number; loss_share_pct: number }[];
  };
}

export interface ChampionAnalyticsResponse {
  champion: Champion;
  role: string;
  summary: {
    games: number;
    wins: number;
    losses: number;
    win_rate_pct?: number;
    avg_kills?: number | null;
    avg_deaths?: number | null;
    avg_assists?: number | null;
    avg_kda?: number | null;
    avg_cs_per_min?: number | null;
    avg_dmg_per_min?: number | null;
    avg_gold_diff_14?: number | null;
    avg_cs_diff_14?: number | null;
    avg_xp_diff_14?: number | null;
    avg_early_solo_kills?: number | null;
    avg_early_solo_deaths?: number | null;
    avg_roam_takedowns?: number | null;
    avg_kp_pct?: number | null;
    avg_vision_per_min?: number | null;
    avg_control_wards?: number | null;
    avg_turret_dmg?: number | null;
    avg_obj_dmg?: number | null;
    avg_impact_score?: number | null;
    avg_impact_rank?: number | null;
  };
  strengths: { title: string; detail: string }[];
  weaknesses: { title: string; detail: string }[];
  win_vs_loss: {
    metric: string;
    overall: number | null;
    wins: number | null;
    losses: number | null;
    delta: number | null;
    lower_is_better: boolean;
  }[];
  radar: {
    axis: string;
    overall: number;
    wins: number;
    losses: number;
  }[];
  game_length_buckets: {
    bucket: string;
    games: number;
    wins: number;
    win_rate_pct: number;
  }[];
  lead_conversion: {
    ahead_games: number;
    ahead_win_rate: number | null;
    even_games: number;
    even_win_rate: number | null;
    behind_games: number;
    behind_win_rate: number | null;
  } | null;
  loss_breakdown: {
    classification: string;
    games: number;
    pct: number;
  }[];
  keystones: {
    keystone_rune_id: number;
    keystone_name: string;
    icon_url?: string | null;
    games: number;
    wins: number;
    win_rate_pct: number;
    avg_impact: number | null;
  }[];
  starters: {
    starting_item_id: number;
    starting_item_name: string;
    icon_url?: string | null;
    games: number;
    wins: number;
    win_rate_pct: number;
    avg_gd14: number | null;
  }[];
  items: {
    item_id: number;
    item_name: string;
    icon_url?: string | null;
    games: number;
    wins: number;
    win_rate_pct: number;
  }[];
  matchups: {
    team_position: string;
    opponent_champion_id: number;
    opponent_champion_name: string;
    opponent_icon_url?: string | null;
    games: number;
    wins: number;
    win_rate_pct: number;
    avg_kda: number;
    avg_gold_diff_14: number | null;
    avg_roams: number;
    avg_impact_score: number | null;
  }[];
  recent_matches: TrackedMatch[];
}

export interface MatchHistoryResponse {
  matches: TrackedMatch[];
  total: number;
  has_more: boolean;
  summary: {
    games: number;
    wins: number;
    losses: number;
    win_rate_pct: number | null;
    avg_kda: number | null;
    avg_impact_score: number | null;
    avg_gold_diff_14: number | null;
  };
}

export interface SummonerSpellIcon {
  id: number;
  name: string;
  icon_url: string;
}

export interface DetailParticipant extends ScoreboardParticipant {
  participant_id: number;
  is_current_player: boolean;
  champion_id: number;
  damage_to_turrets: number;
  control_wards_bought: number;
  wards_placed: number;
  wards_killed: number;
  time_ccing_others: number;
  heal_shield_allies: number;
  keystone_name?: string | null;
  keystone_icon_url?: string | null;
  secondary_tree_name?: string | null;
  secondary_tree_icon_url?: string | null;
  summoners: SummonerSpellIcon[];
  items: MatchItem[];
}

export interface TeamSummary {
  team_id: number;
  win: number;
  is_my_team: boolean;
  kills: number;
  deaths: number;
  assists: number;
  gold: number;
  damage: number;
  objectives: {
    baron?: number;
    dragon?: number;
    herald?: number;
    grubs?: number;
    tower?: number;
    inhibitor?: number;
  };
}

export interface MatchDetailResponse {
  match: TrackedMatch & {
    summoners?: SummonerSpellIcon[];
    keystone_icon_url?: string | null;
    control_wards_bought?: number | null;
  };
  teams: TeamSummary[];
  participants: DetailParticipant[];
  runes: {
    primary_tree: { id: number; name: string; icon_url: string } | null;
    secondary_tree: { id: number; name: string; icon_url: string } | null;
    primary: { rune_id: number; name: string; icon_url?: string | null; is_keystone: boolean }[];
    secondary: { rune_id: number; name: string; icon_url?: string | null; is_keystone: boolean }[];
  };
  player_highlights: {
    effective_heal_shield: number;
    save_ally_from_death: number;
    immobilize_and_kill: number;
    vision_per_min: number;
    wards_placed: number;
    wards_killed: number;
    control_wards_bought: number;
    turret_plates: number;
    time_ccing_others: number;
    damage_taken_pct: number;
    skillshots_dodged: number;
    surrender: boolean;
  };
  gold_timeline: {
    minute: number;
    my_team_gold: number;
    enemy_team_gold: number;
    gold_diff: number;
    my_gold: number;
    opp_gold: number | null;
    lane_gold_diff: number | null;
  }[];
  peak_lead: { gold_diff: number; minute: number } | null;
  worst_deficit: { gold_diff: number; minute: number } | null;
  build_timeline: {
    timestamp_ms: number;
    minute: number;
    time_str: string;
    item_id: number;
    name: string;
    icon_url?: string | null;
    gold_total: number;
    is_core: boolean;
  }[];
  events_timeline: {
    timestamp_ms: number;
    time_str: string;
    kind: "OBJECTIVE" | "BUILDING" | "KILL" | "DEATH" | "ASSIST";
    side: "MY" | "ENEMY";
    summary: string;
    killer_champ?: string | null;
    victim_champ?: string | null;
    assists: string[];
    shutdown_bounty: number;
  }[];
}
