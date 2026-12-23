import type {
  AnalyticsResponse,
  ChampionAnalyticsResponse,
  MatchDetailResponse,
  MatchHistoryResponse,
  MatchupGuide,
  MatchupResponse,
  MetaResponse,
  ResolvedGuideAssets,
  ScoreboardParticipant,
  TrackedMatch,
} from "./types";

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore non-JSON error bodies
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getMeta: () => request<MetaResponse>("/api/meta"),

  updateApiKey: (api_key: string, save_to_env: boolean) =>
    request<{ has_api_key: boolean; api_key_preview: string; saved_to_env: boolean }>(
      "/api/settings/api-key",
      {
        method: "POST",
        body: JSON.stringify({ api_key, save_to_env }),
      }
    ),

  addAccount: (payload: {
    game_name: string;
    tag_line: string;
    platform_region: string;
    account_label?: string;
  }) =>
    request("/api/accounts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  toggleAccount: (puuid: string, is_active: boolean) =>
    request(`/api/accounts/${encodeURIComponent(puuid)}`, {
      method: "PATCH",
      body: JSON.stringify({ is_active }),
    }),

  deleteAccount: (puuid: string) =>
    request<{ deleted: string; accounts_deleted: number; orphan_matches_deleted: number }>(
      `/api/accounts/${encodeURIComponent(puuid)}`,
      {
        method: "DELETE",
      }
    ),

  syncStatic: () =>
    request<{ version: string; champions: number; items: number; runes: number }>(
      "/api/sync/static",
      { method: "POST" }
    ),

  refreshMatches: (payload: { count_per_queue: number; queue_id?: number | null }) =>
    request<{
      summary: {
        bronze?: { new_matches: number; new_timelines: number };
        silver?: { transformed: number };
        rank_snapshots?: { inserted: number; unchanged: number; errors: number };
        errors: string[];
      };
      stats: MetaResponse["stats"];
    }>("/api/sync/refresh", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getMatchup: (params: {
    my_champion_id: number;
    my_role: string;
    enemy_champion_id: number;
    queue_ids: string;
  }) => {
    const qs = new URLSearchParams({
      my_champion_id: String(params.my_champion_id),
      my_role: params.my_role,
      enemy_champion_id: String(params.enemy_champion_id),
      queue_ids: params.queue_ids,
    });
    return request<MatchupResponse>(`/api/matchup?${qs.toString()}`);
  },

  saveMatchupGuide: (guide: MatchupGuide) =>
    request<{ guide: MatchupGuide; resolved_assets: ResolvedGuideAssets }>("/api/matchup/guide", {
      method: "PUT",
      body: JSON.stringify(guide),
    }),

  getReviews: (params: {
    status: "pending" | "reviewed";
    champion_id: number | null;
    role: string;
    queue_ids: string;
    puuids: string[];
  }) => {
    const qs = new URLSearchParams({
      status: params.status,
      queue_ids: params.queue_ids,
    });
    if (params.champion_id !== null) qs.set("champion_id", String(params.champion_id));
    if (params.role && params.role !== "ALL") qs.set("role", params.role);
    if (params.puuids.length > 0) qs.set("puuids", params.puuids.join(","));
    return request<{
      matches: TrackedMatch[];
      pending_count: number;
      reviewed_count: number;
    }>(`/api/reviews?${qs.toString()}`);
  },

  getMatches: (params: {
    champion_id: number | null;
    role: string;
    queue_ids: string;
    puuids: string[];
    result?: string;
    search?: string;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams({ queue_ids: params.queue_ids });
    if (params.champion_id !== null) qs.set("champion_id", String(params.champion_id));
    if (params.role && params.role !== "ALL") qs.set("role", params.role);
    if (params.puuids.length > 0) qs.set("puuids", params.puuids.join(","));
    if (params.result && params.result !== "ALL") qs.set("result", params.result);
    if (params.search && params.search.trim()) qs.set("search", params.search.trim());
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    if (params.offset !== undefined) qs.set("offset", String(params.offset));
    return request<MatchHistoryResponse>(`/api/matches?${qs.toString()}`);
  },

  getMatchDetail: (matchId: string, puuid?: string) => {
    const qs = new URLSearchParams();
    if (puuid) qs.set("puuid", puuid);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<MatchDetailResponse>(`/api/matches/${encodeURIComponent(matchId)}/detail${suffix}`);
  },

  getScoreboard: (matchId: string) =>
    request<{ match_id: string; participants: ScoreboardParticipant[] }>(
      `/api/matches/${encodeURIComponent(matchId)}/scoreboard`
    ),

  submitReview: (payload: {
    match_id: string;
    puuid: string;
    laning_outcome: string;
    trading_execution: string;
    roaming_impact: string;
    biggest_reason: string;
    match_note: string;
    append_to_guide: boolean;
    champion_id?: number;
    team_position?: string;
    opponent_champion_id?: number | null;
  }) =>
    request<{ saved: boolean; appended_to_guide: boolean; stats: MetaResponse["stats"] }>(
      "/api/reviews",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  dismissPendingReviews: () =>
    request<{ dismissed: number; stats: MetaResponse["stats"] }>(
      "/api/reviews/dismiss-pending",
      { method: "POST" }
    ),

  getAnalytics: (params: {
    champion_id: number | null;
    role: string;
    queue_ids: string;
    puuids: string[];
  }) => {
    const qs = new URLSearchParams({ queue_ids: params.queue_ids });
    if (params.champion_id !== null) qs.set("champion_id", String(params.champion_id));
    if (params.role && params.role !== "ALL") qs.set("role", params.role);
    if (params.puuids.length > 0) qs.set("puuids", params.puuids.join(","));
    return request<AnalyticsResponse>(`/api/analytics?${qs.toString()}`);
  },

  getChampionAnalytics: (params: {
    champion_id: number;
    role: string;
    queue_ids: string;
    puuids: string[];
  }) => {
    const qs = new URLSearchParams({
      champion_id: String(params.champion_id),
      queue_ids: params.queue_ids,
    });
    if (params.role && params.role !== "ALL") qs.set("role", params.role);
    if (params.puuids.length > 0) qs.set("puuids", params.puuids.join(","));
    return request<ChampionAnalyticsResponse>(`/api/champion-analytics?${qs.toString()}`);
  },
};
