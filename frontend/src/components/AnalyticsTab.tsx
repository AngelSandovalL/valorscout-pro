import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowUpRight, Brain, Crown, Flame, Swords, TrendingUp } from "lucide-react";
import { api } from "../api";
import type { AnalyticsResponse } from "../types";
import { formatRank, formatShortDate, formatSigned } from "../utils";
import { QuadrantBadge, QuadrantMatrixCard } from "./QuadrantMatrixCard";

interface AnalyticsTabProps {
  myChampionId: number | null;
  myRole: string;
  queueIds: string;
  selectedPuuids: string[];
  refreshToken: number;
  onJumpToMatchup: (myChampId: number, role: string, enemyChampId: number) => void;
  onJumpToChampion: (champId: number, role: string) => void;
}

const CHART_COLORS = ["#f59e0b", "#38bdf8", "#10b981", "#a78bfa", "#fb7185"];

export function AnalyticsTab({
  myChampionId,
  myRole,
  queueIds,
  selectedPuuids,
  refreshToken,
  onJumpToMatchup,
  onJumpToChampion,
}: AnalyticsTabProps) {
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [lpQueue, setLpQueue] = useState<"RANKED_SOLO_5x5" | "RANKED_FLEX_SR">("RANKED_SOLO_5x5");
  const [matchupMode, setMatchupMode] = useState<"best" | "worst">("best");
  const [poolSort, setPoolSort] = useState<"score" | "games">("score");
  const [poolMinGames, setPoolMinGames] = useState<number>(10);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .getAnalytics({
        champion_id: myChampionId,
        role: myRole,
        queue_ids: queueIds,
        puuids: selectedPuuids,
      })
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [myChampionId, myRole, queueIds, selectedPuuids, refreshToken]);

  if (loading && !data) {
    return (
      <div className="animate-pulse space-y-5">
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-6">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="h-24 rounded-2xl bg-slate-800/60" />
          ))}
        </div>
        <div className="h-72 rounded-2xl bg-slate-800/60" />
      </div>
    );
  }

  if (!data) return null;

  const { kpis, latest_ranks, rank_history, champion_breakdown, champion_matrix, best_matchups, worst_matchups, match_trends, review_correlations } = data;
  const poolMaxGames = champion_breakdown.reduce((acc, row) => Math.max(acc, row.games), 0);
  const effectivePoolMinGames =
    poolMaxGames >= poolMinGames
      ? poolMinGames
      : poolMaxGames >= 5
        ? 5
        : 1;
  const sortedPool = champion_breakdown
    .filter((row) => row.games >= effectivePoolMinGames)
    .sort((a, b) => {
      if (poolSort === "score") {
        return (b.mastery_score ?? 0) - (a.mastery_score ?? 0) || b.games - a.games;
      }
      return b.games - a.games || (b.mastery_score ?? 0) - (a.mastery_score ?? 0);
    });
  const activeRankSeries = rank_history[lpQueue] || [];
  const accountNames = Array.from(new Set(activeRankSeries.map((r) => r.account_display)));

  // Build Recharts-friendly pivot by timestamp for multi-account LP lines
  const lpChartData = activeRankSeries.map((snap) => ({
    date: snap.captured_at.slice(5, 16),
    [snap.account_display]: snap.absolute_lp,
    rankLabel: formatRank(snap.tier, snap.division, snap.league_points),
    account: snap.account_display,
  }));

  const trendChartData = match_trends.map((m, i) => ({
    idx: i + 1,
    label: formatShortDate(m.game_creation_ts),
    champion: m.champion_name,
    opponent: m.opponent_champion_name || "?",
    impact: m.impact_score ?? 0,
    roams: m.roam_takedowns,
    win: m.win,
    grade: m.game_classification || "",
  }));

  const displayedMatchups = matchupMode === "best" ? best_matchups : worst_matchups;

  return (
    <div className="space-y-6">
      {/* 6 KPI Summary Cards */}
      <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-4">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Games</div>
          <div className="mt-1 text-2xl font-extrabold text-white">{kpis.games}</div>
          <div className="text-[11px] text-slate-500">
            {kpis.wins}W · {kpis.losses}L
          </div>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-4">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Win Rate
          </div>
          <div
            className={`mt-1 text-2xl font-extrabold ${
              (kpis.win_rate_pct ?? 50) >= 50 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {kpis.win_rate_pct !== null ? `${kpis.win_rate_pct}%` : "—"}
          </div>
          <div className="text-[11px] text-slate-500">Filtered sample</div>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-4">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Avg KDA</div>
          <div className="mt-1 text-2xl font-extrabold text-slate-100">
            {kpis.avg_kda !== null ? kpis.avg_kda.toFixed(2) : "—"}
          </div>
          <div className="text-[11px] text-slate-500">Combat efficiency</div>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-4">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Avg Gold @ 14m
          </div>
          <div
            className={`mt-1 text-2xl font-extrabold ${
              (kpis.avg_gold_diff_14 ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {formatSigned(kpis.avg_gold_diff_14)}
          </div>
          <div className="text-[11px] text-slate-500">Vs. lane opponent</div>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-4">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Avg Impact
          </div>
          <div className="mt-1 text-2xl font-extrabold text-amber-300">
            {kpis.avg_impact_score !== null ? kpis.avg_impact_score.toFixed(1) : "—"}
          </div>
          <div className="text-[11px] text-slate-500">0–100 lobby grade</div>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-4">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Roams / Game
          </div>
          <div className="mt-1 text-2xl font-extrabold text-sky-300">
            {kpis.avg_roam_takedowns !== null ? kpis.avg_roam_takedowns.toFixed(2) : "—"}
          </div>
          <div className="text-[11px] text-slate-500">Kills + Assists (4–20m)</div>
        </div>
      </section>

      {/* Rank Cards & LP Climb Chart */}
      <section className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-sm font-extrabold text-white">
            <Crown className="h-4 w-4 text-amber-400" />
            <span>Ranked Standing & LP Climb Progression</span>
          </div>
          <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-950 p-1">
            {(["RANKED_SOLO_5x5", "RANKED_FLEX_SR"] as const).map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => setLpQueue(q)}
                className={`rounded-md px-3 py-1 text-xs font-bold transition ${
                  lpQueue === q
                    ? "bg-amber-500/20 text-amber-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {q === "RANKED_SOLO_5x5" ? "Solo / Duo" : "Ranked Flex"}
              </button>
            ))}
          </div>
        </div>

        {latest_ranks.length > 0 && (
          <div className="mb-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {latest_ranks.map((r) => (
              <div
                key={r.snapshot_id}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5"
              >
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span className="font-semibold text-slate-200">{r.account_display}</span>
                  <span>{r.queue_type === "RANKED_SOLO_5x5" ? "Solo/Duo" : "Flex"}</span>
                </div>
                <div className="mt-1 text-lg font-extrabold text-amber-300">
                  {formatRank(r.tier, r.division, r.league_points)}
                </div>
                <div className="mt-0.5 text-xs text-slate-400">
                  {r.wins}W - {r.losses}L ·{" "}
                  <span
                    className={
                      (r.ranked_win_rate_pct ?? 50) >= 50 ? "text-emerald-400" : "text-rose-400"
                    }
                  >
                    {r.ranked_win_rate_pct ?? 0}% WR
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}

        {lpChartData.length > 1 ? (
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={lpChartData} margin={{ top: 5, right: 16, left: 0, bottom: 5 }}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                <XAxis dataKey="date" stroke="#64748b" tick={{ fontSize: 11 }} />
                <YAxis stroke="#64748b" tick={{ fontSize: 11 }} domain={["auto", "auto"]} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    borderRadius: "10px",
                    fontSize: "12px",
                  }}
                />
                {accountNames.map((name, idx) => (
                  <Line
                    key={name}
                    type="monotone"
                    dataKey={name}
                    stroke={CHART_COLORS[idx % CHART_COLORS.length]}
                    strokeWidth={2.5}
                    dot={{ r: 4 }}
                    connectNulls
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-800 py-6 text-center text-xs text-slate-500">
            {lpChartData.length === 1
              ? "1 rank snapshot captured so far — click Refresh after your next few ranked games to plot your LP climb curve!"
              : "No rank snapshots captured for this queue yet."}
          </div>
        )}
      </section>

      {/* 4-Quadrant Champion Mastery Matrix (Scatter Plot) */}
      <QuadrantMatrixCard
        points={champion_matrix || []}
        highlightedChampionId={myChampionId}
        onJumpToChampion={onJumpToChampion}
      />

      {/* Champion Pool Breakdown + Best/Worst Matchups */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Champion Breakdown */}
        <section className="overflow-hidden rounded-2xl border border-slate-800 bg-[#111827]/90 lg:col-span-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-5 py-3">
            <div className="flex items-center gap-2 text-sm font-extrabold text-white">
              <Flame className="h-4 w-4 text-amber-400" />
              <span>Champion & Role Pool</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-0.5 rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
                <span className="px-1.5 text-[10px] font-bold uppercase text-slate-500">Min G</span>
                {[1, 5, 10].map((mg) => {
                  const disabled = mg > 1 && poolMaxGames < mg;
                  const isSelected = effectivePoolMinGames === mg;
                  return (
                    <button
                      key={mg}
                      type="button"
                      disabled={disabled}
                      onClick={() => setPoolMinGames(mg)}
                      className={`rounded-md px-2 py-0.5 font-bold transition ${
                        isSelected
                          ? "bg-amber-500/20 text-amber-200"
                          : disabled
                            ? "cursor-not-allowed text-slate-700"
                            : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {mg}+
                    </button>
                  );
                })}
              </div>
              <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-950 p-0.5">
                <button
                  type="button"
                  onClick={() => setPoolSort("score")}
                  className={`rounded-md px-2.5 py-1 text-[11px] font-bold transition ${
                    poolSort === "score"
                      ? "bg-amber-500/20 text-amber-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Mastery Score
                </button>
                <button
                  type="button"
                  onClick={() => setPoolSort("games")}
                  className={`rounded-md px-2.5 py-1 text-[11px] font-bold transition ${
                    poolSort === "games"
                      ? "bg-amber-500/20 text-amber-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Games
                </button>
              </div>
            </div>
          </div>
          <div className="max-h-96 overflow-y-auto">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-slate-950 text-[10px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">Champion</th>
                  <th className="px-2 py-2.5">G</th>
                  <th className="px-2 py-2.5">Score</th>
                  <th className="px-2 py-2.5">Quadrant</th>
                  <th className="px-2 py-2.5">WR / DesWR</th>
                  <th className="px-3 py-2.5">Impact</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {sortedPool.slice(0, 20).map((row) => (
                  <tr
                    key={`${row.champion_id}_${row.team_position}`}
                    onClick={() => onJumpToChampion(row.champion_id, row.team_position)}
                    title={`Open Champion Lab diagnostics for ${row.champion_name}`}
                    className="cursor-pointer transition hover:bg-slate-800/50"
                  >
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-2.5">
                        {row.champion_icon_url && (
                          <img
                            src={row.champion_icon_url}
                            alt={row.champion_name}
                            className="h-8 w-8 rounded-lg border border-slate-700"
                          />
                        )}
                        <div>
                          <div className="font-bold text-slate-100">{row.champion_name}</div>
                          <div className="text-[10px] text-slate-400">
                            {row.team_position} · G@14 {formatSigned(row.avg_gold_diff_14)}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-2 py-2.5 font-semibold text-slate-200">{row.games}</td>
                    <td className="px-2 py-2.5 font-extrabold text-amber-300">
                      {row.mastery_score ?? "—"}
                    </td>
                    <td className="px-2 py-2.5">
                      <QuadrantBadge quadrant={row.quadrant} />
                    </td>
                    <td className="px-2 py-2.5">
                      <div className="w-24">
                        <div className="flex items-baseline gap-1.5">
                          <span
                            className={`font-bold ${
                              row.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"
                            }`}
                          >
                            {row.win_rate_pct}%
                          </span>
                          {row.deserved_wr != null && (
                            <span className="text-[10px] font-semibold text-sky-300" title="Deserved WR">
                              ({row.deserved_wr}%)
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                          <div
                            className={`h-full rounded-full ${
                              row.win_rate_pct >= 50 ? "bg-emerald-400" : "bg-rose-400"
                            }`}
                            style={{ width: `${Math.min(100, row.win_rate_pct)}%` }}
                          />
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="font-bold text-slate-100">{row.avg_impact_score ?? "—"}</div>
                      {row.delta_impact != null && (
                        <div
                          className={`text-[10px] font-semibold ${
                            row.delta_impact >= 0 ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {row.delta_impact >= 0 ? `+${row.delta_impact}` : row.delta_impact} role
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {/* Best & Worst Matchups (clickable to open Tab 1 Guide!) */}
        <section className="overflow-hidden rounded-2xl border border-slate-800 bg-[#111827]/90 lg:col-span-6">
          <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3">
            <div className="flex items-center gap-2 text-sm font-extrabold text-white">
              <Swords className="h-4 w-4 text-sky-400" />
              <span>Matchup Extremes</span>
            </div>
            <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-950 p-0.5">
              <button
                type="button"
                onClick={() => setMatchupMode("best")}
                className={`rounded-md px-2.5 py-1 text-xs font-bold transition ${
                  matchupMode === "best"
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Best
              </button>
              <button
                type="button"
                onClick={() => setMatchupMode("worst")}
                className={`rounded-md px-2.5 py-1 text-xs font-bold transition ${
                  matchupMode === "worst"
                    ? "bg-rose-500/20 text-rose-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Worst
              </button>
            </div>
          </div>

          <div className="max-h-96 overflow-y-auto divide-y divide-slate-800/70">
            {displayedMatchups.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-500">
                No lane opponent data available for current filters.
              </div>
            ) : (
              displayedMatchups.map((m) => (
                <button
                  key={`${m.champion_id}_${m.team_position}_${m.opponent_champion_id}`}
                  type="button"
                  onClick={() =>
                    onJumpToMatchup(m.champion_id, m.team_position, m.opponent_champion_id)
                  }
                  className="flex w-full items-center justify-between px-4 py-2.5 text-left transition hover:bg-slate-800/50"
                >
                  <div className="flex items-center gap-2.5">
                    <div className="flex items-center -space-x-2">
                      {m.champion_icon_url && (
                        <img
                          src={m.champion_icon_url}
                          alt={m.champion_name}
                          className="h-8 w-8 rounded-lg border border-amber-400/50"
                        />
                      )}
                      {m.opponent_icon_url && (
                        <img
                          src={m.opponent_icon_url}
                          alt={m.opponent_champion_name}
                          className="h-8 w-8 rounded-lg border border-rose-500/50"
                        />
                      )}
                    </div>
                    <div>
                      <div className="text-xs font-bold text-slate-100">
                        {m.champion_name} <span className="text-slate-500">vs</span>{" "}
                        {m.opponent_champion_name}
                      </div>
                      <div className="text-[10px] text-slate-400">
                        {m.team_position} · {m.games} games
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-4 text-xs">
                    <div className="text-right">
                      <div
                        className={`font-extrabold ${
                          m.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {m.win_rate_pct}% WR
                      </div>
                      <div className="text-[10px] text-slate-400">
                        G@14 {formatSigned(m.avg_gold_diff_14)} · Imp {m.avg_impact_score ?? "—"}
                      </div>
                    </div>
                    <ArrowUpRight className="h-4 w-4 text-slate-500" />
                  </div>
                </button>
              ))
            )}
          </div>
        </section>
      </div>

      {/* Impact Score & Roam Efficiency Charts */}
      {trendChartData.length > 0 && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
            <div className="mb-3 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-amber-300">
              <TrendingUp className="h-4 w-4" />
              <span>Impact Score Trend (Last {trendChartData.length} Games)</span>
            </div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={trendChartData} margin={{ top: 5, right: 12, left: -16, bottom: 5 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis dataKey="label" stroke="#64748b" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#64748b" domain={[0, 100]} tick={{ fontSize: 10 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      borderRadius: "10px",
                      fontSize: "12px",
                    }}
                    formatter={(val) => [`${val} / 100`, "Impact"]}
                  />
                  <Line
                    type="monotone"
                    dataKey="impact"
                    stroke="#f59e0b"
                    strokeWidth={2.5}
                    dot={{ r: 3.5, fill: "#fbbf24" }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
            <div className="mb-3 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-sky-300">
              <TrendingUp className="h-4 w-4" />
              <span>Roam Takedowns per Match (Green = Win, Red = Loss)</span>
            </div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={trendChartData} margin={{ top: 5, right: 12, left: -16, bottom: 5 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis dataKey="label" stroke="#64748b" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#64748b" allowDecimals={false} tick={{ fontSize: 10 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      borderRadius: "10px",
                      fontSize: "12px",
                    }}
                    formatter={(val) => [`${val} takedowns`, "Roams (4m–20m)"]}
                  />
                  <Bar dataKey="roams" radius={[4, 4, 0, 0]}>
                    {trendChartData.map((entry, idx) => (
                      <Cell key={idx} fill={entry.win === 1 ? "#10b981" : "#f43f5e"} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>
        </div>
      )}

      {/* Post-Match Review Correlations */}
      <section className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
        <div className="mb-4 flex items-center gap-2 text-sm font-extrabold text-white">
          <Brain className="h-4 w-4 text-violet-400" />
          <span>Post-Match Self-Audit Correlations (Why You Win & Lose)</span>
        </div>

        {review_correlations.trading_execution.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 py-8 text-center text-xs text-slate-500">
            Submit post-match reviews in the <strong className="text-slate-300">Review Queue</strong> tab to unlock execution & loss-cause correlations.
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {[
              { title: "Trading Execution", rows: review_correlations.trading_execution },
              { title: "Roaming Impact", rows: review_correlations.roaming_impact },
              { title: "Biggest Reason for Outcome", rows: review_correlations.biggest_reason },
            ].map((group) => (
              <div
                key={group.title}
                className="rounded-xl border border-slate-800 bg-slate-950/60 p-4"
              >
                <div className="mb-3 text-xs font-extrabold uppercase tracking-wider text-slate-300">
                  {group.title}
                </div>
                <div className="space-y-2.5">
                  {group.rows.map((r) => (
                    <div key={r.tag} className="space-y-1 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-medium text-slate-200">{r.tag}</span>
                        <span className="text-[11px] text-slate-400">
                          <strong
                            className={
                              r.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"
                            }
                          >
                            {r.win_rate_pct}% WR
                          </strong>{" "}
                          · {r.games}g ({r.loss_share_pct}% of losses)
                        </span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                        <div
                          className={`h-full rounded-full ${
                            r.win_rate_pct >= 50 ? "bg-emerald-400" : "bg-rose-400"
                          }`}
                          style={{ width: `${Math.min(100, r.win_rate_pct)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
