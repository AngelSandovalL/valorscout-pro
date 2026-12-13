import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertCircle,
  ArrowUpRight,
  CheckCircle2,
  Clock,
  Crosshair,
  Flame,
  ShieldAlert,
  Swords,
  TrendingUp,
} from "lucide-react";
import { api } from "../api";
import type { ChampionAnalyticsResponse } from "../types";
import {
  classificationBadgeClass,
  formatDateTime,
  formatDuration,
  formatSigned,
} from "../utils";

interface ChampionAnalyticsTabProps {
  myChampionId: number | null;
  myRole: string;
  queueIds: string;
  selectedPuuids: string[];
  refreshToken: number;
  onJumpToMatchup: (myChampId: number, role: string, enemyChampId: number) => void;
}

export function ChampionAnalyticsTab({
  myChampionId,
  myRole,
  queueIds,
  selectedPuuids,
  refreshToken,
  onJumpToMatchup,
}: ChampionAnalyticsTabProps) {
  const [data, setData] = useState<ChampionAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!myChampionId) {
      setData(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .getChampionAnalytics({
        champion_id: myChampionId,
        role: myRole,
        queue_ids: queueIds,
        puuids: selectedPuuids,
      })
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError((err as Error).message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [myChampionId, myRole, queueIds, selectedPuuids, refreshToken]);

  if (!myChampionId) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-10 text-center text-sm text-slate-400">
        Select a specific <strong className="text-slate-200">My Champion</strong> above to diagnose your strengths, weaknesses, builds, and win/loss gaps.
      </div>
    );
  }

  if (loading && !data) {
    return (
      <div className="animate-pulse space-y-5">
        <div className="h-32 rounded-2xl bg-slate-800/60" />
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="h-64 rounded-2xl bg-slate-800/60" />
          <div className="h-64 rounded-2xl bg-slate-800/60" />
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200">
        {error}
      </div>
    );
  }

  if (!data) return null;

  const {
    champion,
    summary,
    strengths,
    weaknesses,
    win_vs_loss,
    radar,
    game_length_buckets,
    lead_conversion,
    loss_breakdown,
    keystones,
    starters,
    items,
    matchups,
    recent_matches,
  } = data;

  if (summary.games === 0) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-12 text-center">
        {champion.icon_url && (
          <img
            src={champion.icon_url}
            alt={champion.name}
            className="mx-auto mb-3 h-16 w-16 rounded-2xl border border-slate-700"
          />
        )}
        <div className="text-base font-bold text-slate-200">
          No tracked ranked games on {champion.name} ({myRole})
        </div>
        <p className="mt-1 text-xs text-slate-400">
          Try setting <strong className="text-slate-200">Role / Line</strong> to{" "}
          <strong className="text-slate-200">ALL</strong> or switching{" "}
          <strong className="text-slate-200">Queue</strong> to{" "}
          <strong className="text-slate-200">All Ranked</strong>.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Champion Hero Banner */}
      <section className="rounded-2xl border border-slate-800 bg-gradient-to-r from-[#10182b] via-[#131d33] to-[#111b2a] p-5 shadow-xl">
        <div className="flex flex-wrap items-center justify-between gap-5">
          <div className="flex items-center gap-4">
            {champion.icon_url && (
              <img
                src={champion.icon_url}
                alt={champion.name}
                className="h-16 w-16 rounded-2xl border-2 border-amber-400/70 shadow-lg"
              />
            )}
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="text-2xl font-extrabold text-white">{champion.name}</h1>
                <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-xs font-bold text-amber-200">
                  {myRole === "ALL" ? "All Roles" : myRole}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-slate-400">
                {summary.games} ranked games · Avg KDA{" "}
                <strong className="text-slate-200">
                  {summary.avg_kills}/{summary.avg_deaths}/{summary.avg_assists}
                </strong>{" "}
                ({summary.avg_kda}) · {summary.avg_cs_per_min} CS/m ·{" "}
                {Math.round(summary.avg_dmg_per_min ?? 0)} DPM
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2 text-center">
              <div className="text-[10px] font-bold uppercase text-slate-400">Win Rate</div>
              <div
                className={`text-lg font-extrabold ${
                  (summary.win_rate_pct ?? 50) >= 50 ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {summary.win_rate_pct}%
              </div>
              <div className="text-[10px] text-slate-500">
                {summary.wins}W - {summary.losses}L
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2 text-center">
              <div className="text-[10px] font-bold uppercase text-slate-400">Gold @ 14m</div>
              <div
                className={`text-lg font-extrabold ${
                  (summary.avg_gold_diff_14 ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {formatSigned(summary.avg_gold_diff_14)}
              </div>
              <div className="text-[10px] text-slate-500">
                CS@14: {formatSigned(summary.avg_cs_diff_14)}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2 text-center">
              <div className="text-[10px] font-bold uppercase text-slate-400">Impact</div>
              <div className="text-lg font-extrabold text-amber-300">
                {summary.avg_impact_score ?? "—"}
              </div>
              <div className="text-[10px] text-slate-500">
                Avg #{summary.avg_impact_rank ?? "—"} / 10
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2 text-center">
              <div className="text-[10px] font-bold uppercase text-slate-400">Roams / KP</div>
              <div className="text-lg font-extrabold text-sky-300">
                {summary.avg_roam_takedowns ?? 0}/g
              </div>
              <div className="text-[10px] text-slate-500">KP {summary.avg_kp_pct ?? 0}%</div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2 text-center">
              <div className="text-[10px] font-bold uppercase text-slate-400">Solo &lt;14m</div>
              <div className="text-lg font-extrabold text-slate-100">
                {summary.avg_early_solo_kills ?? 0} / {summary.avg_early_solo_deaths ?? 0}
              </div>
              <div className="text-[10px] text-slate-500">Solo K / D</div>
            </div>
          </div>
        </div>
      </section>

      {/* Strengths vs. Weaknesses Automated Coach Cards */}
      <section className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* What You're Doing Well */}
        <div className="rounded-2xl border border-emerald-500/30 bg-gradient-to-br from-emerald-950/30 to-[#111827] p-5">
          <div className="mb-3 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-emerald-300">
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            <span>What You Do Well on {champion.name}</span>
          </div>
          {strengths.length === 0 ? (
            <p className="text-xs text-slate-400">
              Play a few more games on {champion.name} to surface clear statistical strengths.
            </p>
          ) : (
            <div className="space-y-2.5">
              {strengths.map((s, idx) => (
                <div
                  key={idx}
                  className="rounded-xl border border-emerald-500/20 bg-slate-950/60 px-3.5 py-2.5"
                >
                  <div className="text-xs font-bold text-emerald-300">{s.title}</div>
                  <div className="mt-0.5 text-xs text-slate-300">{s.detail}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* What's Costing You Games */}
        <div className="rounded-2xl border border-rose-500/30 bg-gradient-to-br from-rose-950/30 to-[#111827] p-5">
          <div className="mb-3 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-rose-300">
            <AlertCircle className="h-4 w-4 text-rose-400" />
            <span>What&apos;s Costing You Games (Focus Areas)</span>
          </div>
          {weaknesses.length === 0 ? (
            <p className="text-xs text-emerald-300/90">
              No major statistical leaks detected in this sample — keep pushing consistency!
            </p>
          ) : (
            <div className="space-y-2.5">
              {weaknesses.map((w, idx) => (
                <div
                  key={idx}
                  className="rounded-xl border border-rose-500/20 bg-slate-950/60 px-3.5 py-2.5"
                >
                  <div className="text-xs font-bold text-rose-300">{w.title}</div>
                  <div className="mt-0.5 text-xs text-slate-300">{w.detail}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Radar Profile (Wins vs. Losses) + Win vs. Loss Stat Gap Table */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* 6-Axis Radar */}
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5 lg:col-span-5">
          <div className="mb-2 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-amber-300">
            <Crosshair className="h-4 w-4" />
            <span>6-Pillar Profile: Wins vs. Losses</span>
          </div>
          <p className="mb-2 text-[11px] text-slate-400">
            Spot which pillar collapses when you lose games on {champion.name}.
          </p>
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <RadarChart data={radar} outerRadius="72%">
                <PolarGrid stroke="#1e293b" />
                <PolarAngleAxis dataKey="axis" tick={{ fill: "#cbd5e1", fontSize: 11 }} />
                <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
                <Radar
                  name="In Wins"
                  dataKey="wins"
                  stroke="#10b981"
                  fill="#10b981"
                  fillOpacity={0.25}
                  strokeWidth={2}
                />
                <Radar
                  name="In Losses"
                  dataKey="losses"
                  stroke="#f43f5e"
                  fill="#f43f5e"
                  fillOpacity={0.22}
                  strokeWidth={2}
                />
                <Legend wrapperStyle={{ fontSize: "12px" }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    borderRadius: "10px",
                    fontSize: "12px",
                  }}
                />
              </RadarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Win vs. Loss Comparison Table */}
        <div className="overflow-hidden rounded-2xl border border-slate-800 bg-[#111827]/90 lg:col-span-7">
          <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
            <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-sky-300">
              <TrendingUp className="h-4 w-4" />
              <span>Win vs. Loss Stat Gap Breakdown</span>
            </div>
            <span className="text-[11px] text-slate-500">
              {summary.wins}W vs. {summary.losses}L
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/70 text-[10px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">Metric</th>
                  <th className="px-3 py-2.5 text-right">Overall</th>
                  <th className="px-3 py-2.5 text-right text-emerald-400">In Wins</th>
                  <th className="px-3 py-2.5 text-right text-rose-400">In Losses</th>
                  <th className="px-4 py-2.5 text-right">Win − Loss Gap</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {win_vs_loss.map((row) => {
                  const goodGap =
                    row.delta === null
                      ? null
                      : row.lower_is_better
                      ? row.delta <= 0
                      : row.delta >= 0;
                  return (
                    <tr key={row.metric} className="hover:bg-slate-800/30">
                      <td className="px-4 py-2 font-semibold text-slate-200">{row.metric}</td>
                      <td className="px-3 py-2 text-right text-slate-300">
                        {row.overall !== null ? row.overall : "—"}
                      </td>
                      <td className="px-3 py-2 text-right font-bold text-emerald-300">
                        {row.wins !== null ? row.wins : "—"}
                      </td>
                      <td className="px-3 py-2 text-right font-bold text-rose-300">
                        {row.losses !== null ? row.losses : "—"}
                      </td>
                      <td
                        className={`px-4 py-2 text-right font-bold ${
                          goodGap === null
                            ? "text-slate-500"
                            : goodGap
                            ? "text-amber-300"
                            : "text-slate-400"
                        }`}
                      >
                        {formatSigned(row.delta)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Lead Conversion + Game Length WR + Loss Classification */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Snowball & Comeback Conversion */}
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
          <div className="mb-3 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-amber-300">
            <Flame className="h-4 w-4" />
            <span>Lead Conversion (@ 14m)</span>
          </div>
          {lead_conversion && (
            <div className="space-y-3">
              {[
                {
                  label: "Ahead (+500g @ 14m)",
                  wr: lead_conversion.ahead_win_rate,
                  games: lead_conversion.ahead_games,
                  bar: "bg-emerald-400",
                },
                {
                  label: "Even (-500g to +500g)",
                  wr: lead_conversion.even_win_rate,
                  games: lead_conversion.even_games,
                  bar: "bg-amber-400",
                },
                {
                  label: "Behind (-500g @ 14m)",
                  wr: lead_conversion.behind_win_rate,
                  games: lead_conversion.behind_games,
                  bar: "bg-sky-400",
                },
              ].map((item) => (
                <div key={item.label} className="space-y-1 text-xs">
                  <div className="flex justify-between">
                    <span className="font-medium text-slate-300">{item.label}</span>
                    <span className="text-slate-400">
                      <strong className="text-slate-100">
                        {item.wr !== null ? `${item.wr}% WR` : "—"}
                      </strong>{" "}
                      ({item.games}g)
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                    <div
                      className={`h-full rounded-full ${item.bar}`}
                      style={{ width: `${Math.min(100, item.wr ?? 0)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Win Rate by Game Length */}
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
          <div className="mb-3 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-sky-300">
            <Clock className="h-4 w-4" />
            <span>Win Rate by Game Length</span>
          </div>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={game_length_buckets} margin={{ top: 5, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                <XAxis dataKey="bucket" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                <YAxis stroke="#64748b" domain={[0, 100]} tick={{ fontSize: 10 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    borderRadius: "10px",
                    fontSize: "12px",
                  }}
                  formatter={(val) => [`${val}%`, "Win Rate"]}
                />
                <Bar dataKey="win_rate_pct" radius={[6, 6, 0, 0]}>
                  {game_length_buckets.map((b, idx) => (
                    <Cell
                      key={idx}
                      fill={b.win_rate_pct >= 50 ? "#10b981" : "#f43f5e"}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Loss Anatomy: Team Gap vs. Self Mistakes */}
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
          <div className="mb-3 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-rose-300">
            <ShieldAlert className="h-4 w-4" />
            <span>Loss Anatomy ({summary.losses} Losses)</span>
          </div>
          {loss_breakdown.length === 0 ? (
            <p className="text-xs text-emerald-300">Zero losses on this champion!</p>
          ) : (
            <div className="space-y-2.5">
              {loss_breakdown.map((lb) => (
                <div key={lb.classification} className="space-y-1 text-xs">
                  <div className="flex items-center justify-between">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${classificationBadgeClass(
                        lb.classification
                      )}`}
                    >
                      {lb.classification}
                    </span>
                    <span className="text-slate-300">
                      <strong>{lb.pct}%</strong> ({lb.games}g)
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full rounded-full bg-rose-400/80"
                      style={{ width: `${Math.min(100, lb.pct)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Runes, Starters & Core Item Win Rates */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-4 rounded-2xl border border-slate-800 bg-[#111827]/90 p-5 lg:col-span-5">
          <div className="text-xs font-extrabold uppercase tracking-wider text-amber-300">
            Keystone & Starting Item Win Rates
          </div>

          {keystones.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-[11px] font-semibold text-slate-400">Keystones</div>
              {keystones.map((k) => (
                <div
                  key={k.keystone_rune_id}
                  className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-2 text-xs"
                >
                  <div className="flex items-center gap-2">
                    {k.icon_url && (
                      <img
                        src={k.icon_url}
                        alt={k.keystone_name}
                        className="h-6 w-6 rounded-full border border-slate-700 bg-slate-900"
                      />
                    )}
                    <span className="font-semibold text-slate-200">{k.keystone_name}</span>
                  </div>
                  <span className="text-slate-400">
                    <strong className={k.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"}>
                      {k.win_rate_pct}% WR
                    </strong>{" "}
                    · {k.games}g · Imp {k.avg_impact ?? "—"}
                  </span>
                </div>
              ))}
            </div>
          )}

          {starters.length > 0 && (
            <div className="space-y-1.5 pt-2">
              <div className="text-[11px] font-semibold text-slate-400">First Purchase</div>
              {starters.map((s) => (
                <div
                  key={s.starting_item_id}
                  className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-2 text-xs"
                >
                  <div className="flex items-center gap-2">
                    {s.icon_url && (
                      <img
                        src={s.icon_url}
                        alt={s.starting_item_name}
                        className="h-6 w-6 rounded-md border border-slate-700"
                      />
                    )}
                    <span className="font-semibold text-slate-200">{s.starting_item_name}</span>
                  </div>
                  <span className="text-slate-400">
                    <strong className={s.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"}>
                      {s.win_rate_pct}% WR
                    </strong>{" "}
                    · {s.games}g · G@14 {formatSigned(s.avg_gd14)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Completed Item Performance Grid */}
        <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5 lg:col-span-7">
          <div className="mb-3 text-xs font-extrabold uppercase tracking-wider text-sky-300">
            Completed Item Win Rates (Spot Traps vs. Core Spikes)
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 md:grid-cols-3">
            {items.map((it) => (
              <div
                key={it.item_id}
                className="flex items-center gap-2.5 rounded-xl border border-slate-800 bg-slate-950/70 p-2.5"
              >
                {it.icon_url ? (
                  <img
                    src={it.icon_url}
                    alt={it.item_name}
                    className="h-9 w-9 rounded-lg border border-slate-700"
                  />
                ) : (
                  <div className="h-9 w-9 rounded-lg bg-slate-800" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="truncate text-xs font-bold text-slate-100">{it.item_name}</div>
                  <div className="text-[11px] text-slate-400">
                    <strong className={it.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"}>
                      {it.win_rate_pct}%
                    </strong>{" "}
                    ({it.wins}W-{it.games - it.wins}L)
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Matchup Table for This Champion (Click any row to open Live Matchup Guide!) */}
      <section className="overflow-hidden rounded-2xl border border-slate-800 bg-[#111827]/90">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
          <div className="flex items-center gap-2 text-sm font-extrabold text-white">
            <Swords className="h-4 w-4 text-amber-400" />
            <span>All Opponents Faced on {champion.name} ({matchups.length})</span>
          </div>
          <span className="text-[11px] text-slate-400">Click any row to open its Live Guide</span>
        </div>
        <div className="max-h-96 overflow-y-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-slate-950 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-2.5">Opponent</th>
                <th className="px-2 py-2.5">Role</th>
                <th className="px-2 py-2.5">Games</th>
                <th className="px-2 py-2.5">Win Rate</th>
                <th className="px-2 py-2.5">Avg KDA</th>
                <th className="px-2 py-2.5">Avg G@14</th>
                <th className="px-2 py-2.5">Roams/g</th>
                <th className="px-3 py-2.5">Impact</th>
                <th className="px-3 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {matchups.map((m) => (
                <tr
                  key={`${m.team_position}_${m.opponent_champion_id}`}
                  onClick={() =>
                    onJumpToMatchup(champion.champion_id, m.team_position, m.opponent_champion_id)
                  }
                  className="cursor-pointer transition hover:bg-slate-800/50"
                >
                  <td className="px-4 py-2.5">
                    <div className="flex items-center gap-2.5">
                      {m.opponent_icon_url && (
                        <img
                          src={m.opponent_icon_url}
                          alt={m.opponent_champion_name}
                          className="h-7 w-7 rounded-md border border-slate-700"
                        />
                      )}
                      <span className="font-bold text-slate-100">{m.opponent_champion_name}</span>
                    </div>
                  </td>
                  <td className="px-2 py-2.5 text-slate-400">{m.team_position}</td>
                  <td className="px-2 py-2.5 font-semibold text-slate-200">{m.games}</td>
                  <td className="px-2 py-2.5">
                    <span
                      className={`font-bold ${
                        m.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {m.win_rate_pct}%
                    </span>
                  </td>
                  <td className="px-2 py-2.5 text-slate-300">{m.avg_kda}</td>
                  <td
                    className={`px-2 py-2.5 font-semibold ${
                      (m.avg_gold_diff_14 ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {formatSigned(m.avg_gold_diff_14)}
                  </td>
                  <td className="px-2 py-2.5 text-sky-300">{m.avg_roams}</td>
                  <td className="px-3 py-2.5 font-bold text-amber-300">
                    {m.avg_impact_score ?? "—"}
                  </td>
                  <td className="px-3 py-2.5 text-right text-slate-500">
                    <ArrowUpRight className="inline h-4 w-4" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Recent Games on This Champion */}
      <section className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
        <div className="mb-3 text-xs font-extrabold uppercase tracking-wider text-slate-300">
          Recent {recent_matches.length} Games on {champion.name}
        </div>
        <div className="space-y-2">
          {recent_matches.map((m) => (
            <div
              key={`${m.match_id}_${m.puuid}`}
              className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 border-l-4 px-3.5 py-2.5 text-xs ${
                m.win === 1
                  ? "border-l-emerald-500 bg-emerald-950/15"
                  : "border-l-rose-500 bg-rose-950/15"
              }`}
            >
              <div className="flex items-center gap-3">
                <span
                  className={`w-10 font-black ${
                    m.win === 1 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {m.win === 1 ? "WIN" : "LOSS"}
                </span>
                {m.opponent_icon_url && (
                  <img
                    src={m.opponent_icon_url}
                    alt={m.opponent_champion_name || "Enemy"}
                    className="h-7 w-7 rounded-md border border-slate-700"
                  />
                )}
                <div>
                  <div className="font-bold text-slate-100">
                    vs. {m.opponent_champion_name || "Unknown"}{" "}
                    <span className="font-normal text-slate-400">({m.team_position})</span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {formatDateTime(m.game_creation_ts)} · {formatDuration(m.game_duration_sec)} ·{" "}
                    {m.queue_name}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-4">
                <span className="font-bold text-slate-100">
                  {m.kills}/{m.deaths}/{m.assists}
                </span>
                <span
                  className={`font-semibold ${
                    (m.gold_diff_at_14 ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  G@14 {formatSigned(m.gold_diff_at_14)}
                </span>
                <span className="text-sky-300">Roams {m.roam_kills + m.roam_assists}</span>
                <span className="font-bold text-amber-300">
                  {m.impact_score ?? "—"} (#{m.impact_rank ?? "—"})
                </span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${classificationBadgeClass(
                    m.game_classification
                  )}`}
                >
                  {m.game_classification || "Unclassified"}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
