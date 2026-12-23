import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  Award,
  BookOpen,
  CheckCircle2,
  Clock,
  Crosshair,
  Eye,
  Flame,
  History,
  Search,
  Shield,
  ShoppingBag,
  Swords,
  TrendingUp,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import type {
  DetailParticipant,
  MatchDetailResponse,
  MatchHistoryResponse,
  TeamSummary,
  TrackedMatch,
} from "../types";
import {
  classificationBadgeClass,
  formatDateTime,
  formatDuration,
  formatSigned,
} from "../utils";

interface MatchHistoryTabProps {
  myChampionId: number | null;
  myRole: string;
  queueIds: string;
  selectedPuuids: string[];
  refreshToken: number;
  onResetFilters: () => void;
  onJumpToMatchup: (champId: number, role: string, enemyId: number) => void;
  onJumpToChampion: (champId: number, role: string) => void;
}

const ROLE_SHORT: Record<string, string> = {
  TOP: "TOP",
  JUNGLE: "JGL",
  MIDDLE: "MID",
  BOTTOM: "BOT",
  UTILITY: "SUP",
  UNKNOWN: "—",
};

const PAGE_SIZE = 30;

function formatGoldK(val: number): string {
  if (Math.abs(val) >= 1000) return `${(val / 1000).toFixed(1)}k`;
  return String(val);
}

export function MatchHistoryTab({
  myChampionId,
  myRole,
  queueIds,
  selectedPuuids,
  refreshToken,
  onResetFilters,
  onJumpToMatchup,
  onJumpToChampion,
}: MatchHistoryTabProps) {
  const [resultFilter, setResultFilter] = useState<"ALL" | "WIN" | "LOSS">("ALL");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  const [matches, setMatches] = useState<TrackedMatch[]>([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [summary, setSummary] = useState<MatchHistoryResponse["summary"] | null>(null);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  const [selectedKey, setSelectedKey] = useState<{ match_id: string; puuid: string } | null>(null);
  const [detail, setDetail] = useState<MatchDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailTab, setDetailTab] = useState<"overview" | "timeline">("overview");
  const [goldMode, setGoldMode] = useState<"team" | "lane">("team");
  const [eventFilter, setEventFilter] = useState<"ALL" | "KDA" | "OBJECTIVE" | "BUILDING">("ALL");

  // Debounce search input
  useEffect(() => {
    const id = setTimeout(() => setDebouncedSearch(searchInput), 250);
    return () => clearTimeout(id);
  }, [searchInput]);

  // Fetch paginated match list
  useEffect(() => {
    let cancelled = false;
    setLoadingList(true);
    api
      .getMatches({
        champion_id: myChampionId,
        role: myRole,
        queue_ids: queueIds,
        puuids: selectedPuuids,
        result: resultFilter,
        search: debouncedSearch,
        limit: PAGE_SIZE,
        offset: 0,
      })
      .then((res) => {
        if (cancelled) return;
        setMatches(res.matches);
        setTotal(res.total);
        setHasMore(res.has_more);
        setSummary(res.summary);
        setSelectedKey((prev) => {
          if (
            prev &&
            res.matches.some((m) => m.match_id === prev.match_id && m.puuid === prev.puuid)
          ) {
            return prev;
          }
          return res.matches[0]
            ? { match_id: res.matches[0].match_id, puuid: res.matches[0].puuid }
            : null;
        });
      })
      .finally(() => {
        if (!cancelled) setLoadingList(false);
      });
    return () => {
      cancelled = true;
    };
  }, [myChampionId, myRole, queueIds, selectedPuuids, resultFilter, debouncedSearch, refreshToken]);

  // Fetch forensic detail for the selected match
  useEffect(() => {
    if (!selectedKey) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    api
      .getMatchDetail(selectedKey.match_id, selectedKey.puuid)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .finally(() => {
        if (!cancelled) setLoadingDetail(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedKey?.match_id, selectedKey?.puuid]);

  const handleLoadMore = async () => {
    if (loadingMore || !hasMore) return;
    setLoadingMore(true);
    try {
      const res = await api.getMatches({
        champion_id: myChampionId,
        role: myRole,
        queue_ids: queueIds,
        puuids: selectedPuuids,
        result: resultFilter,
        search: debouncedSearch,
        limit: PAGE_SIZE,
        offset: matches.length,
      });
      setMatches((prev) => [...prev, ...res.matches]);
      setTotal(res.total);
      setHasMore(res.has_more);
    } finally {
      setLoadingMore(false);
    }
  };

  // Group build timeline purchases into shop trips (within same minute)
  const buildGroups = useMemo(() => {
    if (!detail?.build_timeline?.length) return [];
    const groups: {
      minute: number;
      time_str: string;
      items: MatchDetailResponse["build_timeline"];
    }[] = [];
    for (const entry of detail.build_timeline) {
      const last = groups[groups.length - 1];
      if (last && Math.abs(entry.minute - last.minute) <= 1 && entry.timestamp_ms - last.items[0].timestamp_ms <= 45000) {
        last.items.push(entry);
      } else {
        groups.push({ minute: entry.minute, time_str: entry.time_str, items: [entry] });
      }
    }
    return groups;
  }, [detail?.build_timeline]);

  const filteredEvents = useMemo(() => {
    if (!detail?.events_timeline) return [];
    if (eventFilter === "ALL") return detail.events_timeline;
    if (eventFilter === "KDA") {
      return detail.events_timeline.filter((e) =>
        e.kind === "KILL" || e.kind === "DEATH" || e.kind === "ASSIST"
      );
    }
    return detail.events_timeline.filter((e) => e.kind === eventFilter);
  }, [detail?.events_timeline, eventFilter]);

  // Gold gradient offset for AreaChart (green above 0, red below 0)
  const goldGradientOffset = useMemo(() => {
    if (!detail?.gold_timeline?.length) return 0.5;
    const vals = detail.gold_timeline.map((p) =>
      goldMode === "team" ? p.gold_diff : p.lane_gold_diff ?? 0
    );
    const max = Math.max(...vals);
    const min = Math.min(...vals);
    if (max <= 0) return 0;
    if (min >= 0) return 1;
    return max / (max - min);
  }, [detail?.gold_timeline, goldMode]);

  const hasLaneGold = Boolean(
    detail?.gold_timeline?.some((p) => p.lane_gold_diff !== null && p.lane_gold_diff !== undefined)
  );

  const hasActiveNarrowFilter = myChampionId !== null || (myRole && myRole !== "ALL");

  return (
    <div className="space-y-5">
      {/* Top Summary & Controls Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-[#10182b]/90 px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-amber-300">
            <History className="h-4 w-4" />
            <span>Match History</span>
          </div>
          {summary && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1 font-bold text-slate-200">
                {summary.games}g
              </span>
              <span className="rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1 font-semibold">
                <span className="text-emerald-400">{summary.wins}W</span>
                <span className="mx-1 text-slate-600">-</span>
                <span className="text-rose-400">{summary.losses}L</span>
                {summary.win_rate_pct !== null && (
                  <span className="ml-1.5 text-slate-300">({summary.win_rate_pct}%)</span>
                )}
              </span>
              {summary.avg_kda !== null && (
                <span className="hidden rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-slate-300 sm:inline">
                  KDA <strong className="text-slate-100">{summary.avg_kda}</strong>
                </span>
              )}
              {summary.avg_impact_score !== null && (
                <span className="hidden rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-slate-300 sm:inline">
                  Impact <strong className="text-amber-300">{summary.avg_impact_score}</strong>
                </span>
              )}
              {summary.avg_gold_diff_14 !== null && (
                <span className="hidden rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-slate-300 md:inline">
                  G@14{" "}
                  <strong
                    className={
                      summary.avg_gold_diff_14 >= 0 ? "text-emerald-300" : "text-rose-300"
                    }
                  >
                    {formatSigned(summary.avg_gold_diff_14)}
                  </strong>
                </span>
              )}
            </div>
          )}
          {hasActiveNarrowFilter && (
            <button
              type="button"
              onClick={onResetFilters}
              className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-bold text-amber-200 transition hover:bg-amber-500/20"
            >
              Show All Champions & Roles
            </button>
          )}
        </div>

        {/* Result pills + search */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-900/90 p-1">
            {(["ALL", "WIN", "LOSS"] as const).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setResultFilter(r)}
                className={`rounded-md px-2.5 py-1 text-xs font-bold transition ${
                  resultFilter === r
                    ? r === "WIN"
                      ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40"
                      : r === "LOSS"
                      ? "bg-rose-500/20 text-rose-300 ring-1 ring-rose-500/40"
                      : "bg-amber-500/20 text-amber-200 ring-1 ring-amber-400/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {r === "ALL" ? "All" : r === "WIN" ? "Wins" : "Losses"}
              </button>
            ))}
          </div>

          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search champ, enemy, ID..."
              className="w-52 rounded-lg border border-slate-700/80 bg-slate-950/90 py-1.5 pl-8 pr-3 text-xs text-slate-200 placeholder-slate-500 focus:border-amber-400/60 focus:outline-none"
            />
          </div>
        </div>
      </div>

      {/* Main Content */}
      {loadingList && matches.length === 0 ? (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="h-[540px] animate-pulse rounded-2xl bg-slate-800/40 lg:col-span-4" />
          <div className="h-[540px] animate-pulse rounded-2xl bg-slate-800/40 lg:col-span-8" />
        </div>
      ) : matches.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-12 text-center">
          <History className="mx-auto mb-2 h-8 w-8 text-slate-500" />
          <div className="text-sm font-bold text-slate-200">
            No matches match the current filters.
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Try resetting Champion/Role to All or clearing the search bar.
          </p>
          {hasActiveNarrowFilter && (
            <button
              type="button"
              onClick={onResetFilters}
              className="mt-3 rounded-lg bg-amber-500 px-3.5 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-400"
            >
              Show All Matches
            </button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* LEFT: Scrollable Match List */}
          <div className="space-y-2 lg:col-span-4">
            <div className="max-h-[calc(100vh-230px)] space-y-2 overflow-y-auto pr-1">
              {matches.map((m) => {
                const active =
                  selectedKey?.match_id === m.match_id && selectedKey?.puuid === m.puuid;
                const isWin = m.win === 1;
                const nonTrinketItems = m.items.filter((it) => !it.is_trinket);
                return (
                  <button
                    key={`${m.match_id}_${m.puuid}`}
                    type="button"
                    onClick={() => setSelectedKey({ match_id: m.match_id, puuid: m.puuid })}
                    className={`group relative w-full overflow-hidden rounded-xl border text-left transition ${
                      active
                        ? "border-amber-400/70 bg-amber-500/10 ring-1 ring-amber-400/35"
                        : isWin
                        ? "border-emerald-500/20 bg-[#0f1a29]/90 hover:border-emerald-400/45"
                        : "border-rose-500/20 bg-[#171322]/90 hover:border-rose-400/45"
                    }`}
                  >
                    {/* Left win/loss bar */}
                    <div
                      className={`absolute inset-y-0 left-0 w-1 ${
                        isWin ? "bg-emerald-400" : "bg-rose-500"
                      }`}
                    />
                    <div className="pl-3.5 pr-3 py-2.5">
                      {/* Top meta row */}
                      <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
                        <div className="flex items-center gap-1.5 truncate">
                          <span
                            className={`font-extrabold uppercase ${
                              isWin ? "text-emerald-400" : "text-rose-400"
                            }`}
                          >
                            {isWin ? "WIN" : "LOSS"}
                          </span>
                          <span>·</span>
                          <span className="truncate font-semibold text-slate-300">
                            {m.queue_name}
                          </span>
                          <span>·</span>
                          <span>{formatDuration(m.game_duration_sec)}</span>
                        </div>
                        <span className="shrink-0">{formatDateTime(m.game_creation_ts)}</span>
                      </div>

                      {/* Middle champion + KDA + Impact row */}
                      <div className="mt-1.5 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <div className="relative shrink-0">
                            {m.champion_icon_url ? (
                              <img
                                src={m.champion_icon_url}
                                alt={m.champion_name}
                                className="h-10 w-10 rounded-lg border border-slate-700"
                              />
                            ) : (
                              <div className="h-10 w-10 rounded-lg bg-slate-800" />
                            )}
                            <span className="absolute -bottom-1 -right-1 rounded bg-slate-950/95 px-1 text-[9px] font-extrabold text-slate-300 ring-1 ring-slate-700">
                              {ROLE_SHORT[m.team_position] ?? m.team_position}
                            </span>
                          </div>

                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5 text-xs font-bold text-slate-100">
                              <span className="truncate">{m.champion_name}</span>
                              {m.opponent_champion_name && (
                                <>
                                  <span className="text-[10px] font-normal text-slate-500">vs</span>
                                  <span className="truncate text-slate-300">
                                    {m.opponent_champion_name}
                                  </span>
                                </>
                              )}
                            </div>
                            <div className="mt-0.5 flex items-center gap-2 text-[11px]">
                              <span className="font-bold text-slate-200">
                                {m.kills}
                                <span className="text-slate-500">/</span>
                                <span className="text-rose-300">{m.deaths}</span>
                                <span className="text-slate-500">/</span>
                                {m.assists}
                              </span>
                              <span className="text-slate-400">
                                {m.cs_total} CS ({m.cs_per_min}/m)
                              </span>
                            </div>
                          </div>
                        </div>

                        {/* Impact badge */}
                        <div className="shrink-0 text-right">
                          <div className="flex items-center justify-end gap-1">
                            {m.impact_rank !== null && m.impact_rank !== undefined && (
                              <span
                                className={`rounded px-1.5 py-0.5 text-[10px] font-extrabold ${
                                  m.impact_rank === 1
                                    ? "bg-amber-400/20 text-amber-200 ring-1 ring-amber-400/50"
                                    : m.impact_rank <= 3
                                    ? "bg-sky-500/20 text-sky-200 ring-1 ring-sky-400/40"
                                    : "bg-slate-800 text-slate-400"
                                }`}
                              >
                                #{m.impact_rank}
                              </span>
                            )}
                            <span className="text-xs font-extrabold text-slate-200">
                              {m.impact_score ?? "—"}
                            </span>
                          </div>
                          <div className="mt-0.5 text-[10px] text-slate-400">
                            G@14{" "}
                            <span
                              className={
                                (m.gold_diff_at_14 ?? 0) >= 0
                                  ? "font-semibold text-emerald-300"
                                  : "font-semibold text-rose-300"
                              }
                            >
                              {formatSigned(m.gold_diff_at_14)}
                            </span>
                          </div>
                        </div>
                      </div>

                      {/* Bottom items + review indicator */}
                      <div className="mt-2 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1">
                          {nonTrinketItems.slice(0, 7).map((it, idx) =>
                            it.icon_url ? (
                              <img
                                key={`${it.item_id}_${idx}`}
                                src={it.icon_url}
                                alt={it.name}
                                title={it.is_role_bound ? `${it.name} (Role Slot)` : it.name}
                                className={`h-5 w-5 rounded border ${
                                  it.is_role_bound
                                    ? "border-amber-400/70"
                                    : "border-slate-700/90"
                                }`}
                              />
                            ) : null
                          )}
                        </div>
                        <div className="flex items-center gap-1.5 text-[10px] text-slate-500">
                          {m.review_id && (
                            <span
                              title="Reviewed"
                              className="flex items-center gap-0.5 text-emerald-400"
                            >
                              <CheckCircle2 className="h-3 w-3" />
                              <span>Reviewed</span>
                            </span>
                          )}
                          <span className="truncate max-w-[90px]">{m.account_display}</span>
                        </div>
                      </div>
                    </div>
                  </button>
                );
              })}

              {hasMore && (
                <button
                  type="button"
                  disabled={loadingMore}
                  onClick={handleLoadMore}
                  className="w-full rounded-xl border border-slate-700/80 bg-slate-900/80 py-2.5 text-xs font-bold text-slate-300 transition hover:border-amber-500/50 hover:text-amber-200 disabled:opacity-50"
                >
                  {loadingMore
                    ? "Loading..."
                    : `Load More (showing ${matches.length} of ${total})`}
                </button>
              )}
            </div>
          </div>

          {/* RIGHT: Forensic Match Detail */}
          <div className="space-y-4 lg:col-span-8">
            {loadingDetail && !detail ? (
              <div className="h-[540px] animate-pulse rounded-2xl bg-slate-800/40" />
            ) : !detail ? (
              <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-12 text-center text-xs text-slate-400">
                Select a match from the list to inspect its full scoreboard, runes, gold curve, and
                timeline.
              </div>
            ) : (
              <>
                <MatchHeroCard
                  detail={detail}
                  loading={loadingDetail}
                  onJumpToMatchup={onJumpToMatchup}
                  onJumpToChampion={onJumpToChampion}
                />

                {/* Detail sub-tab switcher */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1 rounded-xl border border-slate-800 bg-slate-900/90 p-1">
                    <button
                      type="button"
                      onClick={() => setDetailTab("overview")}
                      className={`flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-bold transition ${
                        detailTab === "overview"
                          ? "bg-amber-500/20 text-amber-200 ring-1 ring-amber-400/40"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <Swords className="h-3.5 w-3.5" />
                      <span>Scoreboard & Stats</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setDetailTab("timeline")}
                      className={`flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-bold transition ${
                        detailTab === "timeline"
                          ? "bg-sky-500/20 text-sky-200 ring-1 ring-sky-400/40"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <TrendingUp className="h-3.5 w-3.5" />
                      <span>Gold Curve, Build & Timeline</span>
                    </button>
                  </div>

                  <span className="font-mono text-[11px] text-slate-500">
                    {detail.match.match_id} · Patch {detail.match.patch}
                  </span>
                </div>

                {detailTab === "overview" ? (
                  <div className="space-y-4">
                    <TeamObjectivesBar teams={detail.teams} />

                    <ScoreboardPanel
                      teams={detail.teams}
                      participants={detail.participants}
                    />

                    <PlayerDeepStatsCard detail={detail} />
                  </div>
                ) : (
                  <div className="space-y-4">
                    {/* Gold Diff Area Chart */}
                    <section className="rounded-2xl border border-slate-800 bg-[#111827] p-4">
                      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-slate-200">
                            <TrendingUp className="h-4 w-4 text-sky-400" />
                            <span>
                              {goldMode === "team"
                                ? "Team Gold Advantage Over Time"
                                : "Lane Gold Diff vs. Opponent"}
                            </span>
                          </div>
                          {goldMode === "team" && (detail.peak_lead || detail.worst_deficit) && (
                            <div className="mt-1 flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
                              {detail.peak_lead && (
                                <span>
                                  Peak Lead:{" "}
                                  <strong className="text-emerald-300">
                                    {formatSigned(detail.peak_lead.gold_diff)}g
                                  </strong>{" "}
                                  at {detail.peak_lead.minute}m
                                </span>
                              )}
                              {detail.worst_deficit && (
                                <span>
                                  Worst Deficit:{" "}
                                  <strong className="text-rose-300">
                                    {formatSigned(detail.worst_deficit.gold_diff)}g
                                  </strong>{" "}
                                  at {detail.worst_deficit.minute}m
                                </span>
                              )}
                            </div>
                          )}
                        </div>

                        {hasLaneGold && (
                          <div className="flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-950 p-0.5 text-[11px]">
                            <button
                              type="button"
                              onClick={() => setGoldMode("team")}
                              className={`rounded-md px-2.5 py-1 font-bold transition ${
                                goldMode === "team"
                                  ? "bg-sky-500/20 text-sky-200"
                                  : "text-slate-400 hover:text-slate-200"
                              }`}
                            >
                              Team Gold
                            </button>
                            <button
                              type="button"
                              onClick={() => setGoldMode("lane")}
                              className={`rounded-md px-2.5 py-1 font-bold transition ${
                                goldMode === "lane"
                                  ? "bg-amber-500/20 text-amber-200"
                                  : "text-slate-400 hover:text-slate-200"
                              }`}
                            >
                              Lane Opponent
                            </button>
                          </div>
                        )}
                      </div>

                      {detail.gold_timeline.length === 0 ? (
                        <div className="py-10 text-center text-xs text-slate-500">
                          Timeline data not available for this match.
                        </div>
                      ) : (
                        <div className="h-56 w-full">
                          <ResponsiveContainer width="100%" height="100%">
                            <AreaChart
                              data={detail.gold_timeline}
                              margin={{ top: 8, right: 12, left: 0, bottom: 0 }}
                            >
                              <defs>
                                <linearGradient id="goldSplitFill" x1="0" y1="0" x2="0" y2="1">
                                  <stop offset={0} stopColor="#34d399" stopOpacity={0.35} />
                                  <stop
                                    offset={goldGradientOffset}
                                    stopColor="#34d399"
                                    stopOpacity={0.05}
                                  />
                                  <stop
                                    offset={goldGradientOffset}
                                    stopColor="#fb7185"
                                    stopOpacity={0.05}
                                  />
                                  <stop offset={1} stopColor="#fb7185" stopOpacity={0.35} />
                                </linearGradient>
                                <linearGradient id="goldSplitStroke" x1="0" y1="0" x2="0" y2="1">
                                  <stop offset={0} stopColor="#34d399" />
                                  <stop offset={goldGradientOffset} stopColor="#34d399" />
                                  <stop offset={goldGradientOffset} stopColor="#fb7185" />
                                  <stop offset={1} stopColor="#fb7185" />
                                </linearGradient>
                              </defs>
                              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                              <XAxis
                                dataKey="minute"
                                tickFormatter={(v) => `${v}m`}
                                stroke="#64748b"
                                tick={{ fontSize: 11 }}
                              />
                              <YAxis
                                tickFormatter={(v) => formatSigned(v)}
                                stroke="#64748b"
                                tick={{ fontSize: 11 }}
                                width={58}
                              />
                              <ReferenceLine y={0} stroke="#475569" strokeDasharray="4 4" />
                              <Tooltip
                                contentStyle={{
                                  backgroundColor: "#0f172a",
                                  borderColor: "#334155",
                                  borderRadius: 12,
                                  fontSize: 12,
                                }}
                                labelFormatter={(v) => `Minute ${v}:00`}
                                formatter={(value: number) => [
                                  `${formatSigned(value)} gold`,
                                  goldMode === "team" ? "Team Diff" : "Lane Diff",
                                ]}
                              />
                              <Area
                                type="monotone"
                                dataKey={goldMode === "team" ? "gold_diff" : "lane_gold_diff"}
                                stroke="url(#goldSplitStroke)"
                                strokeWidth={2.2}
                                fill="url(#goldSplitFill)"
                              />
                            </AreaChart>
                          </ResponsiveContainer>
                        </div>
                      )}
                    </section>

                    {/* Chronological Build Order */}
                    <section className="rounded-2xl border border-slate-800 bg-[#111827] p-4">
                      <div className="mb-3 flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-slate-200">
                        <ShoppingBag className="h-4 w-4 text-amber-400" />
                        <span>Chronological Build Order</span>
                      </div>
                      {buildGroups.length === 0 ? (
                        <div className="py-4 text-center text-xs text-slate-500">
                          No timeline item purchases recorded.
                        </div>
                      ) : (
                        <div className="flex flex-wrap items-center gap-y-3 gap-x-1.5">
                          {buildGroups.map((grp, gIdx) => (
                            <div key={`${grp.time_str}_${gIdx}`} className="flex items-center gap-1.5">
                              <div className="rounded-xl border border-slate-800 bg-slate-950/80 px-2.5 py-2">
                                <div className="flex items-center gap-1">
                                  {grp.items.map((it, idx) => (
                                    <div key={`${it.item_id}_${idx}`} className="relative">
                                      {it.icon_url ? (
                                        <img
                                          src={it.icon_url}
                                          alt={it.name}
                                          title={`${it.name} (${it.gold_total}g) @ ${it.time_str}`}
                                          className={`h-8 w-8 rounded-lg border ${
                                            it.is_core
                                              ? "border-amber-400 shadow-sm shadow-amber-500/20"
                                              : "border-slate-700"
                                          }`}
                                        />
                                      ) : (
                                        <span className="inline-block rounded bg-slate-800 px-1.5 py-1 text-[10px] text-slate-300">
                                          {it.name}
                                        </span>
                                      )}
                                    </div>
                                  ))}
                                </div>
                                <div className="mt-1 text-center font-mono text-[10px] font-semibold text-slate-400">
                                  {grp.time_str}
                                </div>
                              </div>
                              {gIdx < buildGroups.length - 1 && (
                                <span className="text-xs font-bold text-slate-600">→</span>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </section>

                    {/* Key Timeline Events Feed */}
                    <section className="rounded-2xl border border-slate-800 bg-[#111827] p-4">
                      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-slate-200">
                          <Clock className="h-4 w-4 text-emerald-400" />
                          <span>Key Match Events ({filteredEvents.length})</span>
                        </div>
                        <div className="flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-950 p-0.5 text-[11px]">
                          {(
                            [
                              { id: "ALL", label: "All" },
                              { id: "KDA", label: "My K/D/A" },
                              { id: "OBJECTIVE", label: "Objectives" },
                              { id: "BUILDING", label: "Towers" },
                            ] as const
                          ).map((opt) => (
                            <button
                              key={opt.id}
                              type="button"
                              onClick={() => setEventFilter(opt.id)}
                              className={`rounded-md px-2.5 py-1 font-bold transition ${
                                eventFilter === opt.id
                                  ? "bg-amber-500/20 text-amber-200"
                                  : "text-slate-400 hover:text-slate-200"
                              }`}
                            >
                              {opt.label}
                            </button>
                          ))}
                        </div>
                      </div>

                      {filteredEvents.length === 0 ? (
                        <div className="py-6 text-center text-xs text-slate-500">
                          No timeline events match this filter.
                        </div>
                      ) : (
                        <div className="max-h-96 space-y-1.5 overflow-y-auto pr-1">
                          {filteredEvents.map((ev, idx) => {
                            const badgeStyle =
                              ev.kind === "KILL"
                                ? "bg-emerald-500/20 text-emerald-300 border-emerald-500/40"
                                : ev.kind === "DEATH"
                                ? "bg-rose-500/20 text-rose-300 border-rose-500/40"
                                : ev.kind === "ASSIST"
                                ? "bg-sky-500/20 text-sky-300 border-sky-500/40"
                                : ev.kind === "OBJECTIVE"
                                ? ev.side === "MY"
                                  ? "bg-amber-500/20 text-amber-200 border-amber-400/40"
                                  : "bg-purple-500/20 text-purple-200 border-purple-400/40"
                                : ev.side === "MY"
                                ? "bg-emerald-500/15 text-emerald-200 border-emerald-500/30"
                                : "bg-rose-500/15 text-rose-200 border-rose-500/30";
                            return (
                              <div
                                key={`${ev.timestamp_ms}_${ev.kind}_${idx}`}
                                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-950/60 px-3 py-1.5 text-xs"
                              >
                                <div className="flex items-center gap-2.5">
                                  <span className="w-11 shrink-0 font-mono text-[11px] font-bold text-slate-400">
                                    {ev.time_str}
                                  </span>
                                  <span
                                    className={`w-16 shrink-0 rounded border px-1.5 py-0.5 text-center text-[10px] font-extrabold uppercase ${badgeStyle}`}
                                  >
                                    {ev.kind === "OBJECTIVE"
                                      ? ev.side === "MY"
                                        ? "OBJ +"
                                        : "OBJ -"
                                      : ev.kind === "BUILDING"
                                      ? ev.side === "MY"
                                        ? "TWR +"
                                        : "TWR -"
                                      : ev.kind}
                                  </span>
                                  <span className="font-medium text-slate-200">{ev.summary}</span>
                                  {ev.assists.length > 0 && (
                                    <span className="text-[11px] text-slate-400">
                                      (assists: {ev.assists.join(", ")})
                                    </span>
                                  )}
                                </div>
                                {ev.shutdown_bounty > 0 && (
                                  <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-300">
                                    Shutdown +{ev.shutdown_bounty}g
                                  </span>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </section>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* =========================================================================
 * SUB-COMPONENTS
 * ========================================================================= */

function MatchHeroCard({
  detail,
  loading,
  onJumpToMatchup,
  onJumpToChampion,
}: {
  detail: MatchDetailResponse;
  loading: boolean;
  onJumpToMatchup: (champId: number, role: string, enemyId: number) => void;
  onJumpToChampion: (champId: number, role: string) => void;
}) {
  const m = detail.match;
  const isWin = m.win === 1;
  return (
    <section
      className={`rounded-2xl border p-4 transition ${
        loading ? "opacity-75" : ""
      } ${
        isWin
          ? "border-emerald-500/35 bg-gradient-to-br from-emerald-950/35 via-[#10182b] to-[#111827]"
          : "border-rose-500/35 bg-gradient-to-br from-rose-950/35 via-[#10182b] to-[#111827]"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        {/* Left: Portraits + Matchup Identity */}
        <div className="flex items-center gap-3.5">
          <div className="relative">
            {m.champion_icon_url && (
              <img
                src={m.champion_icon_url}
                alt={m.champion_name}
                className="h-16 w-16 rounded-xl border-2 border-slate-700 shadow-lg"
              />
            )}
            {m.keystone_icon_url && (
              <img
                src={m.keystone_icon_url}
                alt={m.keystone_name || "Keystone"}
                title={m.keystone_name || undefined}
                className="absolute -bottom-1.5 -right-1.5 h-7 w-7 rounded-full border border-amber-400/60 bg-slate-950 p-0.5"
              />
            )}
          </div>

          {/* Summoners */}
          {m.summoners && m.summoners.length > 0 && (
            <div className="flex flex-col gap-1">
              {m.summoners.map((s) => (
                <img
                  key={s.id}
                  src={s.icon_url}
                  alt={s.name}
                  title={s.name}
                  className="h-6 w-6 rounded border border-slate-700"
                />
              ))}
            </div>
          )}

          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded-md px-2 py-0.5 text-xs font-extrabold uppercase tracking-wider ${
                  isWin
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "bg-rose-500/20 text-rose-300"
                }`}
              >
                {isWin ? "Victory" : "Defeat"}
              </span>
              <span className="text-xs font-semibold text-slate-300">{m.queue_name}</span>
              <span className="text-xs text-slate-500">·</span>
              <span className="text-xs text-slate-400">{formatDuration(m.game_duration_sec)}</span>
              <span className="text-xs text-slate-500">·</span>
              <span className="text-xs text-slate-400">{formatDateTime(m.game_creation_ts)}</span>
            </div>

            <div className="mt-1 flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-extrabold text-slate-100">
                {m.champion_name}{" "}
                <span className="text-xs font-bold text-amber-300">
                  ({ROLE_SHORT[m.team_position] ?? m.team_position})
                </span>
              </h2>
              {m.opponent_champion_name && (
                <div className="flex items-center gap-1.5 text-sm text-slate-300">
                  <span className="text-xs text-slate-500">vs</span>
                  {m.opponent_icon_url && (
                    <img
                      src={m.opponent_icon_url}
                      alt={m.opponent_champion_name}
                      className="h-6 w-6 rounded border border-slate-700"
                    />
                  )}
                  <span className="font-bold">{m.opponent_champion_name}</span>
                </div>
              )}
            </div>

            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              {m.game_classification && (
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${classificationBadgeClass(
                    m.game_classification
                  )}`}
                >
                  {m.game_classification}
                </span>
              )}
              <span className="text-[11px] text-slate-400">{m.account_display}</span>
            </div>
          </div>
        </div>

        {/* Right: Quick Action Buttons */}
        <div className="flex flex-wrap items-center gap-2">
          {m.opponent_champion_id && m.team_position !== "UNKNOWN" && (
            <button
              type="button"
              onClick={() =>
                onJumpToMatchup(m.champion_id, m.team_position, m.opponent_champion_id!)
              }
              className="flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-bold text-amber-200 transition hover:bg-amber-500/20"
            >
              <BookOpen className="h-3.5 w-3.5" />
              <span>Matchup Guide</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => onJumpToChampion(m.champion_id, m.team_position)}
            className="flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-1.5 text-xs font-bold text-sky-200 transition hover:bg-sky-500/20"
          >
            <Crosshair className="h-3.5 w-3.5" />
            <span>Champion Lab</span>
          </button>
        </div>
      </div>

      {/* Stat Strip */}
      <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-6">
        <HeroStat
          label="KDA"
          value={`${m.kills}/${m.deaths}/${m.assists}`}
          sub={`${m.kda_ratio} ratio · ${Math.round((m.kill_participation ?? 0) * 100)}% KP`}
        />
        <HeroStat
          label="Impact"
          value={`${m.impact_score ?? "—"}/100`}
          sub={`Rank #${m.impact_rank ?? "—"} / 10`}
          accent="amber"
        />
        <HeroStat
          label="@14m Diff"
          value={formatSigned(m.gold_diff_at_14, "g")}
          sub={`CS ${formatSigned(m.cs_diff_at_14)} · XP ${formatSigned(m.xp_diff_at_14)}`}
          accent={(m.gold_diff_at_14 ?? 0) >= 0 ? "emerald" : "rose"}
        />
        <HeroStat
          label="CS & Gold"
          value={`${m.cs_total} (${m.cs_per_min}/m)`}
          sub={`${formatGoldK(m.gold_earned)} gold`}
        />
        <HeroStat
          label="Damage"
          value={`${formatGoldK(m.total_damage_to_champions)}`}
          sub={`${Math.round(m.dmg_per_min)}/m · Tur ${formatGoldK(m.damage_to_turrets)}`}
        />
        <HeroStat
          label="Vision"
          value={`${m.vision_score}`}
          sub={`${detail.player_highlights.vision_per_min}/m · ${detail.player_highlights.control_wards_bought} CW`}
        />
      </div>
    </section>
  );
}

function HeroStat({
  label,
  value,
  sub,
  accent,
}: {
  label: string;
  value: string;
  sub: string;
  accent?: "amber" | "emerald" | "rose";
}) {
  const valColor =
    accent === "amber"
      ? "text-amber-300"
      : accent === "emerald"
      ? "text-emerald-300"
      : accent === "rose"
      ? "text-rose-300"
      : "text-slate-100";
  return (
    <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 px-3 py-2">
      <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">{label}</div>
      <div className={`mt-0.5 text-sm font-extrabold ${valColor}`}>{value}</div>
      <div className="text-[10px] text-slate-400 truncate">{sub}</div>
    </div>
  );
}

function TeamObjectivesBar({ teams }: { teams: TeamSummary[] }) {
  const myTeam = teams.find((t) => t.is_my_team) ?? teams[0];
  const enemyTeam = teams.find((t) => !t.is_my_team) ?? teams[1];
  if (!myTeam || !enemyTeam) return null;

  const renderObjs = (t: TeamSummary) => {
    const o = t.objectives || {};
    return (
      <div className="flex flex-wrap items-center gap-2.5 text-[11px] text-slate-300">
        <span title="Kills">
          Kills <strong className="text-slate-100">{t.kills}</strong>
        </span>
        <span title="Total Gold">
          Gold <strong className="text-amber-300">{formatGoldK(t.gold)}</strong>
        </span>
        {o.tower !== undefined && (
          <span>
            Towers <strong className="text-slate-100">{o.tower}</strong>
          </span>
        )}
        {o.dragon !== undefined && (
          <span>
            Drags <strong className="text-sky-300">{o.dragon}</strong>
          </span>
        )}
        {o.baron !== undefined && (
          <span>
            Barons <strong className="text-purple-300">{o.baron}</strong>
          </span>
        )}
        {o.grubs !== undefined && (
          <span>
            Grubs <strong className="text-slate-100">{o.grubs}</strong>
          </span>
        )}
        {o.herald !== undefined && (
          <span>
            Herald <strong className="text-slate-100">{o.herald}</strong>
          </span>
        )}
      </div>
    );
  };

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <div className="rounded-xl border border-emerald-500/25 bg-emerald-950/15 px-3.5 py-2.5">
        <div className="mb-1 flex items-center justify-between text-[10px] font-extrabold uppercase tracking-wider">
          <span className="text-emerald-300">
            Your Team ({myTeam.team_id === 100 ? "Blue" : "Red"})
          </span>
          <span className={myTeam.win ? "text-emerald-400" : "text-rose-400"}>
            {myTeam.win ? "VICTORY" : "DEFEAT"}
          </span>
        </div>
        {renderObjs(myTeam)}
      </div>

      <div className="rounded-xl border border-rose-500/25 bg-rose-950/15 px-3.5 py-2.5">
        <div className="mb-1 flex items-center justify-between text-[10px] font-extrabold uppercase tracking-wider">
          <span className="text-rose-300">
            Enemy Team ({enemyTeam.team_id === 100 ? "Blue" : "Red"})
          </span>
          <span className={enemyTeam.win ? "text-emerald-400" : "text-rose-400"}>
            {enemyTeam.win ? "VICTORY" : "DEFEAT"}
          </span>
        </div>
        {renderObjs(enemyTeam)}
      </div>
    </div>
  );
}

function ScoreboardPanel({
  teams,
  participants,
}: {
  teams: TeamSummary[];
  participants: DetailParticipant[];
}) {
  const maxDamage = Math.max(1, ...participants.map((p) => p.total_damage_to_champions || 0));
  const myTeam = teams.find((t) => t.is_my_team) ?? teams[0];
  const enemyTeam = teams.find((t) => !t.is_my_team) ?? teams[1];
  const orderedTeams = [myTeam, enemyTeam].filter(Boolean) as TeamSummary[];

  return (
    <div className="space-y-3">
      {orderedTeams.map((team) => {
        const players = participants.filter((p) => p.team_id === team.team_id);
        return (
          <section
            key={team.team_id}
            className="overflow-hidden rounded-2xl border border-slate-800 bg-[#111827]"
          >
            <div
              className={`flex items-center justify-between border-b border-slate-800 px-4 py-2 text-xs font-extrabold uppercase tracking-wider ${
                team.is_my_team
                  ? "bg-emerald-950/30 text-emerald-300"
                  : "bg-rose-950/25 text-rose-300"
              }`}
            >
              <span>
                {team.is_my_team ? "Your Team" : "Enemy Team"} ·{" "}
                {team.team_id === 100 ? "Blue Side" : "Red Side"}
              </span>
              <span className="text-[11px] font-bold text-slate-300">
                {team.kills} / {team.deaths} / {team.assists} · {formatGoldK(team.gold)}g
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800/80 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    <th className="px-3 py-2">Champion / Player</th>
                    <th className="px-2 py-2 text-center">KDA</th>
                    <th className="px-2 py-2">Damage</th>
                    <th className="px-2 py-2 text-right">CS / Gold</th>
                    <th className="px-2 py-2 text-right">G@14</th>
                    <th className="px-2 py-2 text-center">Vis</th>
                    <th className="px-2 py-2">Items</th>
                    <th className="px-3 py-2 text-right">Impact</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {players.map((p) => {
                    const dmgPct = Math.round((p.total_damage_to_champions / maxDamage) * 100);
                    return (
                      <tr
                        key={p.puuid}
                        className={
                          p.is_current_player
                            ? "bg-amber-500/10"
                            : "hover:bg-slate-800/35"
                        }
                      >
                        {/* Champion + Runes + Summoners + Player */}
                        <td className="px-3 py-2">
                          <div className="flex items-center gap-2">
                            <div className="relative shrink-0">
                              {p.champion_icon_url && (
                                <img
                                  src={p.champion_icon_url}
                                  alt={p.champion_name}
                                  className="h-9 w-9 rounded-lg border border-slate-700"
                                />
                              )}
                              {p.keystone_icon_url && (
                                <img
                                  src={p.keystone_icon_url}
                                  alt={p.keystone_name || "Keystone"}
                                  title={p.keystone_name || undefined}
                                  className="absolute -bottom-1 -right-1 h-4 w-4 rounded-full border border-slate-700 bg-slate-950"
                                />
                              )}
                            </div>
                            <div className="flex flex-col gap-0.5 shrink-0">
                              {p.summoners.slice(0, 2).map((s) => (
                                <img
                                  key={s.id}
                                  src={s.icon_url}
                                  alt={s.name}
                                  title={s.name}
                                  className="h-4 w-4 rounded border border-slate-700"
                                />
                              ))}
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5">
                                <span className="truncate font-bold text-slate-100 max-w-[110px]">
                                  {p.player_name}
                                </span>
                                {p.is_current_player && (
                                  <span className="rounded bg-amber-400/20 px-1 py-0.5 text-[9px] font-extrabold text-amber-200">
                                    YOU
                                  </span>
                                )}
                              </div>
                              <div className="text-[10px] text-slate-400">
                                {p.champion_name} · {ROLE_SHORT[p.team_position] ?? p.team_position}
                              </div>
                            </div>
                          </div>
                        </td>

                        {/* KDA + KP */}
                        <td className="px-2 py-2 text-center whitespace-nowrap">
                          <div className="font-bold text-slate-100">
                            {p.kills}/<span className="text-rose-300">{p.deaths}</span>/{p.assists}
                          </div>
                          <div className="text-[10px] text-slate-400">{Math.round(p.kp_pct)}% KP</div>
                        </td>

                        {/* Damage Bar */}
                        <td className="px-2 py-2 w-28">
                          <div className="flex items-center justify-between text-[10px]">
                            <span className="font-semibold text-slate-200">
                              {formatGoldK(p.total_damage_to_champions)}
                            </span>
                            {p.damage_to_turrets > 0 && (
                              <span className="text-slate-500" title="Damage to Turrets">
                                T:{formatGoldK(p.damage_to_turrets)}
                              </span>
                            )}
                          </div>
                          <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                            <div
                              className={`h-full rounded-full ${
                                team.is_my_team ? "bg-sky-400" : "bg-rose-400"
                              }`}
                              style={{ width: `${dmgPct}%` }}
                            />
                          </div>
                        </td>

                        {/* CS / Gold */}
                        <td className="px-2 py-2 text-right whitespace-nowrap">
                          <div className="font-semibold text-slate-200">{p.cs_total} CS</div>
                          <div className="text-[10px] text-amber-300/90">
                            {formatGoldK(p.gold_earned)}g
                          </div>
                        </td>

                        {/* G@14 */}
                        <td className="px-2 py-2 text-right whitespace-nowrap">
                          <span
                            className={`font-bold ${
                              p.gold_diff_at_14 === null || p.gold_diff_at_14 === undefined
                                ? "text-slate-500"
                                : p.gold_diff_at_14 >= 0
                                ? "text-emerald-300"
                                : "text-rose-300"
                            }`}
                          >
                            {formatSigned(p.gold_diff_at_14)}
                          </span>
                        </td>

                        {/* Vision */}
                        <td className="px-2 py-2 text-center whitespace-nowrap">
                          <div className="font-semibold text-slate-200">{p.vision_score}</div>
                          <div className="text-[10px] text-slate-500">
                            {p.control_wards_bought} cw
                          </div>
                        </td>

                        {/* Items */}
                        <td className="px-2 py-2">
                          <div className="flex items-center gap-0.5">
                            {p.items.map((it, idx) =>
                              it.icon_url ? (
                                <img
                                  key={`${it.item_id}_${idx}`}
                                  src={it.icon_url}
                                  alt={it.name}
                                  title={
                                    it.is_role_bound
                                      ? `${it.name} (Role Slot)`
                                      : it.is_trinket
                                      ? `${it.name} (Trinket)`
                                      : it.name
                                  }
                                  className={`h-6 w-6 rounded border ${
                                    it.is_trinket
                                      ? "ml-0.5 rounded-full border-slate-600 opacity-85"
                                      : it.is_role_bound
                                      ? "border-amber-400/80"
                                      : "border-slate-700"
                                  }`}
                                />
                              ) : null
                            )}
                          </div>
                        </td>

                        {/* Impact */}
                        <td className="px-3 py-2 text-right whitespace-nowrap">
                          <div className="font-extrabold text-slate-100">
                            {p.impact_score ?? "—"}
                          </div>
                          {p.impact_rank !== null && p.impact_rank !== undefined && (
                            <span
                              className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-extrabold ${
                                p.impact_rank === 1
                                  ? "bg-amber-400/20 text-amber-200"
                                  : p.impact_rank <= 3
                                  ? "bg-sky-500/20 text-sky-200"
                                  : "text-slate-500"
                              }`}
                            >
                              #{p.impact_rank}
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        );
      })}
    </div>
  );
}

function PlayerDeepStatsCard({ detail }: { detail: MatchDetailResponse }) {
  const { runes, player_highlights: h, match: m } = detail;

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {/* Runes & Starter */}
      <section className="rounded-2xl border border-slate-800 bg-[#111827] p-4">
        <div className="mb-3 flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-amber-300">
          <Flame className="h-4 w-4" />
          <span>Runes & Setup</span>
        </div>

        <div className="space-y-3">
          {runes.primary.length > 0 && (
            <div>
              <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold text-slate-300">
                {runes.primary_tree?.icon_url && (
                  <img
                    src={runes.primary_tree.icon_url}
                    alt={runes.primary_tree.name}
                    className="h-4 w-4"
                  />
                )}
                <span>{runes.primary_tree?.name || "Primary Tree"}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {runes.primary.map((r) => (
                  <div
                    key={r.rune_id}
                    className={`flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] ${
                      r.is_keystone
                        ? "border-amber-400/50 bg-amber-500/10 font-bold text-amber-200"
                        : "border-slate-800 bg-slate-950/70 text-slate-300"
                    }`}
                  >
                    {r.icon_url && <img src={r.icon_url} alt={r.name} className="h-4 w-4" />}
                    <span>{r.name}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {runes.secondary.length > 0 && (
            <div>
              <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold text-slate-300">
                {runes.secondary_tree?.icon_url && (
                  <img
                    src={runes.secondary_tree.icon_url}
                    alt={runes.secondary_tree.name}
                    className="h-4 w-4"
                  />
                )}
                <span>{runes.secondary_tree?.name || "Secondary Tree"}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {runes.secondary.map((r) => (
                  <div
                    key={r.rune_id}
                    className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950/70 px-2 py-1 text-[11px] text-slate-300"
                  >
                    {r.icon_url && <img src={r.icon_url} alt={r.name} className="h-4 w-4" />}
                    <span>{r.name}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {m.starting_item_name && (
            <div className="border-t border-slate-800/80 pt-2 text-[11px] text-slate-400">
              Starting Item: <strong className="text-slate-200">{m.starting_item_name}</strong>
            </div>
          )}
        </div>
      </section>

      {/* Combat & Support Highlights + Review Note */}
      <section className="rounded-2xl border border-slate-800 bg-[#111827] p-4">
        <div className="mb-3 flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-sky-300">
          <Activity className="h-4 w-4" />
          <span>Match Highlights</span>
        </div>

        <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
          <MiniMetric icon={Eye} label="Wards" value={`${h.wards_placed}p / ${h.wards_killed}k`} />
          <MiniMetric icon={Shield} label="CC Time" value={`${h.time_ccing_others}s`} />
          <MiniMetric
            icon={Award}
            label="Heal / Shield"
            value={h.effective_heal_shield > 0 ? formatGoldK(h.effective_heal_shield) : "—"}
          />
          <MiniMetric label="Ally Saves" value={String(h.save_ally_from_death)} />
          <MiniMetric label="Turret Plates" value={String(h.turret_plates)} />
          <MiniMetric label="Dmg Taken %" value={`${h.damage_taken_pct}%`} />
          <MiniMetric label="CC Takedowns" value={String(h.immobilize_and_kill)} />
          <MiniMetric label="Dodged Skills" value={String(h.skillshots_dodged)} />
          <MiniMetric
            label="Early Solo K/D"
            value={`${m.early_solo_kills} / ${m.early_solo_deaths}`}
          />
        </div>

        {m.review_id && (
          <div className="mt-3 rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3 text-xs">
            <div className="flex items-center gap-1.5 font-bold text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" />
              <span>Post-Match Review Saved</span>
            </div>
            <div className="mt-1 flex flex-wrap gap-1.5 text-[10px] text-slate-300">
              {m.laning_outcome && (
                <span className="rounded bg-slate-900 px-1.5 py-0.5">{m.laning_outcome}</span>
              )}
              {m.trading_execution && (
                <span className="rounded bg-slate-900 px-1.5 py-0.5">{m.trading_execution}</span>
              )}
              {m.biggest_reason && (
                <span className="rounded bg-slate-900 px-1.5 py-0.5">{m.biggest_reason}</span>
              )}
            </div>
            {m.match_note && (
              <p className="mt-1.5 text-[11px] italic text-slate-300">&ldquo;{m.match_note}&rdquo;</p>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

function MiniMetric({
  icon: Icon,
  label,
  value,
}: {
  icon?: typeof Eye;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 px-2.5 py-2">
      <div className="flex items-center gap-1 text-[10px] font-semibold text-slate-400">
        {Icon && <Icon className="h-3 w-3 text-slate-500" />}
        <span>{label}</span>
      </div>
      <div className="mt-0.5 text-xs font-extrabold text-slate-100">{value}</div>
    </div>
  );
}
