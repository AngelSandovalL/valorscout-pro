import { useEffect, useState } from "react";
import { AlertTriangle, Check, ChevronRight, Edit3, Flame, History, Save, ShieldAlert, Swords, X } from "lucide-react";
import { api } from "../api";
import type { Keystone, MatchupGuide, MatchupResponse } from "../types";
import {
  classificationBadgeClass,
  difficultyBadgeClass,
  formatDateTime,
  formatDuration,
  formatSigned,
} from "../utils";

interface MatchupGuideTabProps {
  myChampionId: number | null;
  myRole: string;
  enemyChampionId: number | null;
  queueIds: string;
  keystones: Keystone[];
  refreshToken: number;
  onNotify: (msg: string) => void;
}

export function MatchupGuideTab({
  myChampionId,
  myRole,
  enemyChampionId,
  queueIds,
  keystones,
  refreshToken,
  onNotify,
}: MatchupGuideTabProps) {
  const [data, setData] = useState<MatchupResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState<MatchupGuide | null>(null);

  useEffect(() => {
    if (!myChampionId || !enemyChampionId || myRole === "ALL") {
      setData(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setEditing(false);

    api
      .getMatchup({
        my_champion_id: myChampionId,
        my_role: myRole,
        enemy_champion_id: enemyChampionId,
        queue_ids: queueIds,
      })
      .then((res) => {
        if (cancelled) return;
        setData(res);
        setForm({
          my_champion_id: myChampionId,
          my_role: myRole,
          enemy_champion_id: enemyChampionId,
          difficulty_tier: res.guide?.difficulty_tier ?? "Medium",
          enemy_key_cooldowns: res.guide?.enemy_key_cooldowns ?? "",
          recommended_keystone_id: res.guide?.recommended_keystone_id ?? null,
          recommended_secondary_tree: res.guide?.recommended_secondary_tree ?? "",
          recommended_summoners: res.guide?.recommended_summoners ?? "Flash / Ignite",
          recommended_starting_item: res.guide?.recommended_starting_item ?? "Doran's Blade",
          early_game_plan: res.guide?.early_game_plan ?? "",
          mid_game_plan: res.guide?.mid_game_plan ?? "",
          late_game_plan: res.guide?.late_game_plan ?? "",
          core_build_notes: res.guide?.core_build_notes ?? "",
          situational_items_notes: res.guide?.situational_items_notes ?? "",
        });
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
  }, [myChampionId, myRole, enemyChampionId, queueIds, refreshToken]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setSaving(true);
    try {
      const res = await api.saveMatchupGuide(form);
      setData((prev) =>
        prev ? { ...prev, guide: res.guide, resolved_assets: res.resolved_assets } : prev
      );
      setEditing(false);
      onNotify("Matchup guide saved to Gold layer!");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  if (!myChampionId || !enemyChampionId || myRole === "ALL") {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-10 text-center text-sm text-slate-400">
        Select a specific <strong className="text-slate-200">My Champion</strong>,{" "}
        <strong className="text-slate-200">Role</strong>, and{" "}
        <strong className="text-slate-200">Enemy Champion</strong> above to open your live matchup guide.
      </div>
    );
  }

  if (loading && !data) {
    return (
      <div className="animate-pulse space-y-4">
        <div className="h-28 rounded-2xl bg-slate-800/60" />
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="h-96 rounded-2xl bg-slate-800/60 lg:col-span-5" />
          <div className="h-96 rounded-2xl bg-slate-800/60 lg:col-span-7" />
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

  const { my_champion, enemy_champion, guide, resolved_assets, stats, best_setups, history } = data;
  const assets = resolved_assets || {
    keystone: null,
    runes: [],
    summoners: [],
    starting_items: [],
    core_items: [],
    situational_items: [],
  };
  const games = stats.games_played || 0;
  const losses = games - (stats.wins || 0);
  const difficulty = guide?.difficulty_tier ?? "Medium";

  return (
    <div className="space-y-6">
      {/* Hero Matchup Header */}
      <section className="relative overflow-hidden rounded-2xl border border-slate-800 bg-gradient-to-r from-[#10182b] via-[#131d33] to-[#1a1524] p-5 shadow-xl">
        <div className="flex flex-wrap items-center justify-between gap-6">
          <div className="flex items-center gap-4">
            <div className="flex items-center gap-2.5">
              {my_champion.icon_url && (
                <img
                  src={my_champion.icon_url}
                  alt={my_champion.name}
                  className="h-16 w-16 rounded-2xl border-2 border-amber-400/60 object-cover shadow-lg"
                />
              )}
              <span className="text-xs font-black uppercase tracking-widest text-slate-500">VS</span>
              {enemy_champion.icon_url && (
                <img
                  src={enemy_champion.icon_url}
                  alt={enemy_champion.name}
                  className="h-16 w-16 rounded-2xl border-2 border-rose-500/60 object-cover shadow-lg"
                />
              )}
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-xl font-extrabold tracking-tight text-white sm:text-2xl">
                  {my_champion.name}{" "}
                  <span className="text-sm font-bold text-amber-400">({myRole})</span> vs.{" "}
                  {enemy_champion.name}
                </h1>
                <span
                  className={`rounded-full px-3 py-0.5 text-xs font-bold ${difficultyBadgeClass(
                    difficulty
                  )}`}
                >
                  {difficulty} Matchup
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-400">
                {games > 0
                  ? `${games} tracked ranked games · Avg KDA ${stats.avg_kills ?? 0}/${
                      stats.avg_deaths ?? 0
                    }/${stats.avg_assists ?? 0} (${stats.avg_kda ?? 0})`
                  : "No tracked games vs. this enemy yet — write your tactical game plan below."}
              </p>
            </div>
          </div>

          {/* At-a-glance KPI pills */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5 text-center">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Win Rate
              </div>
              <div
                className={`mt-0.5 text-lg font-extrabold ${
                  (stats.win_rate_pct ?? 50) >= 50 ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {games > 0 && stats.win_rate_pct !== null && stats.win_rate_pct !== undefined
                  ? `${stats.win_rate_pct}%`
                  : "—"}
              </div>
              <div className="text-[10px] text-slate-500">
                {games > 0 ? `${stats.wins}W - ${losses}L` : "0 games"}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5 text-center">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Gold @ 14m
              </div>
              <div
                className={`mt-0.5 text-lg font-extrabold ${
                  (stats.avg_gold_diff_14 ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {formatSigned(stats.avg_gold_diff_14)}
              </div>
              <div className="text-[10px] text-slate-500">
                CS@14: {formatSigned(stats.avg_cs_diff_14)}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5 text-center">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Impact Score
              </div>
              <div className="mt-0.5 text-lg font-extrabold text-amber-300">
                {stats.avg_impact_score !== null && stats.avg_impact_score !== undefined
                  ? `${stats.avg_impact_score}`
                  : "—"}
              </div>
              <div className="text-[10px] text-slate-500">
                {stats.avg_impact_rank ? `Avg Rank #${stats.avg_impact_rank}` : "0–100 scale"}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5 text-center">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Roam Tempo
              </div>
              <div className="mt-0.5 text-lg font-extrabold text-sky-300">
                {games > 0 ? `${stats.avg_roam_takedowns ?? 0}/g` : "—"}
              </div>
              <div className="text-[10px] text-slate-500">
                {games > 0 ? `KP ${stats.avg_kp_pct ?? 0}%` : "4m–20m"}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Main 2-Column Tactical Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* LEFT COLUMN: Danger Alert + Setup + Automated SQL History */}
        <div className="space-y-5 lg:col-span-5">
          {/* Enemy Key Cooldowns Danger Box */}
          <div className="rounded-2xl border border-rose-500/35 bg-gradient-to-br from-rose-950/50 to-slate-900/90 p-5 shadow-lg">
            <div className="mb-2.5 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-rose-300">
              <AlertTriangle className="h-4 w-4 text-rose-400" />
              <span>Enemy Abilities & Cooldowns to Respect</span>
            </div>
            {guide?.enemy_key_cooldowns ? (
              <div className="whitespace-pre-line text-sm leading-relaxed text-rose-100/90">
                {guide.enemy_key_cooldowns}
              </div>
            ) : (
              <p className="text-xs italic text-slate-400">
                No danger cooldowns recorded for {enemy_champion.name} yet. Click{" "}
                <strong className="text-slate-200">Edit Guide</strong> on the right to add key loading-screen reminders.
              </p>
            )}
          </div>

          {/* Recommended Setup (Curated Manual Guide with Visual Icons) */}
          <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
            <div className="mb-3 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-amber-300">
              <Swords className="h-4 w-4" />
              <span>Recommended Pre-Game Setup</span>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {/* Keystone */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Keystone
                </div>
                <div className="flex items-center gap-2.5">
                  {assets.keystone?.icon_url ? (
                    <img
                      src={assets.keystone.icon_url}
                      alt={assets.keystone.name}
                      className="h-10 w-10 rounded-full border border-amber-400/50 bg-slate-900 p-0.5 shadow"
                    />
                  ) : (
                    <div className="flex h-10 w-10 items-center justify-center rounded-full border border-slate-700 bg-slate-900 text-[10px] text-slate-500">
                      —
                    </div>
                  )}
                  <div className="min-w-0">
                    <div className="truncate text-sm font-bold text-slate-100">
                      {assets.keystone?.name || guide?.recommended_keystone_name || "—"}
                    </div>
                    {assets.keystone?.tree_name && (
                      <div className="text-[11px] text-amber-300/80">{assets.keystone.tree_name}</div>
                    )}
                  </div>
                </div>
              </div>

              {/* Summoner Spells */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Summoner Spells
                </div>
                <div className="flex items-center gap-2">
                  {assets.summoners.length > 0 && (
                    <div className="flex items-center gap-1.5">
                      {assets.summoners.map((sp) => (
                        <img
                          key={sp.name}
                          src={sp.icon_url}
                          alt={sp.name}
                          title={sp.name}
                          className="h-9 w-9 rounded-lg border border-slate-700 shadow"
                        />
                      ))}
                    </div>
                  )}
                  <div className="min-w-0 truncate text-xs font-semibold text-slate-200">
                    {guide?.recommended_summoners || "—"}
                  </div>
                </div>
              </div>

              {/* First Purchase (Starting Item) */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  First Purchase
                </div>
                <div className="flex items-center gap-2">
                  {assets.starting_items.length > 0 && (
                    <div className="flex items-center gap-1.5">
                      {assets.starting_items.map((st) =>
                        st.icon_url ? (
                          <img
                            key={st.item_id}
                            src={st.icon_url}
                            alt={st.name}
                            title={st.name}
                            className="h-9 w-9 rounded-lg border border-amber-500/40 shadow"
                          />
                        ) : null
                      )}
                    </div>
                  )}
                  <div className="min-w-0 truncate text-xs font-semibold text-slate-200">
                    {guide?.recommended_starting_item || "—"}
                  </div>
                </div>
              </div>

              {/* Secondary / Sub-Runes */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Runes &amp; Secondary
                </div>
                {assets.runes.length > 0 && (
                  <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                    {assets.runes.map((r, idx) =>
                      r.icon_url ? (
                        <img
                          key={`${r.name}_${idx}`}
                          src={r.icon_url}
                          alt={r.name}
                          title={r.name}
                          className={`rounded-full bg-slate-900 p-0.5 ${
                            r.is_tree
                              ? "h-6 w-6 border border-amber-400/50"
                              : "h-7 w-7 border border-slate-700"
                          }`}
                        />
                      ) : null
                    )}
                  </div>
                )}
                <div className="text-[11px] leading-snug text-slate-300">
                  {guide?.recommended_secondary_tree || "—"}
                </div>
              </div>
            </div>

            {/* Visual Core Build Progression */}
            {(assets.core_items.length > 0 || guide?.core_build_notes) && (
              <div className="mt-3.5 rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                <div className="mb-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Core Build Path
                </div>
                {assets.core_items.length > 0 && (
                  <div className="mb-2 flex flex-wrap items-center gap-1.5">
                    {assets.core_items.map((item, idx) => (
                      <div key={`${item.item_id}_${idx}`} className="flex items-center gap-1.5">
                        <div className="group relative flex flex-col items-center">
                          {item.icon_url ? (
                            <img
                              src={item.icon_url}
                              alt={item.name}
                              title={item.name}
                              className="h-10 w-10 rounded-lg border border-amber-500/40 bg-slate-900 shadow-md transition group-hover:scale-105 group-hover:border-amber-300"
                            />
                          ) : (
                            <div className="h-10 w-10 rounded-lg bg-slate-800" />
                          )}
                        </div>
                        {idx < assets.core_items.length - 1 && (
                          <ChevronRight className="h-4 w-4 text-slate-600" />
                        )}
                      </div>
                    ))}
                  </div>
                )}
                {guide?.core_build_notes && (
                  <div className="text-xs text-slate-300">{guide.core_build_notes}</div>
                )}
              </div>
            )}

            {/* Situational Items */}
            {(assets.situational_items.length > 0 || guide?.situational_items_notes) && (
              <div className="mt-3 rounded-xl border border-slate-800 bg-slate-950/50 p-3">
                <div className="mb-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Situational Swaps
                </div>
                {assets.situational_items.length > 0 && (
                  <div className="mb-1.5 flex flex-wrap items-center gap-2">
                    {assets.situational_items.map((item, idx) =>
                      item.icon_url ? (
                        <div
                          key={`${item.item_id}_${idx}`}
                          title={item.name}
                          className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/90 pr-2"
                        >
                          <img
                            src={item.icon_url}
                            alt={item.name}
                            className="h-7 w-7 rounded-md border border-slate-700"
                          />
                          <span className="text-[11px] font-medium text-slate-300">
                            {item.name}
                          </span>
                        </div>
                      ) : null
                    )}
                  </div>
                )}
                {guide?.situational_items_notes && (
                  <div className="text-[11px] text-slate-400">{guide.situational_items_notes}</div>
                )}
              </div>
            )}
          </div>

          {/* Automated SQL Best Setups from Personal History */}
          <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-sky-300">
                <Flame className="h-4 w-4" />
                <span>Your Actual Best Setups (SQL)</span>
              </div>
              <span className="text-[11px] text-slate-500">{games} games</span>
            </div>

            {games === 0 ? (
              <p className="text-xs text-slate-500">
                Play ranked games vs. {enemy_champion.name} to auto-populate your best keystones, starters, and items.
              </p>
            ) : (
              <div className="space-y-4">
                {best_setups.keystones.length > 0 && (
                  <div>
                    <div className="mb-1.5 text-[11px] font-semibold text-slate-400">
                      Highest Win-Rate Keystones
                    </div>
                    <div className="space-y-1.5">
                      {best_setups.keystones.map((k) => (
                        <div
                          key={k.keystone_rune_id}
                          className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-1.5 text-xs"
                        >
                          <div className="flex items-center gap-2">
                            {k.icon_url && (
                              <img
                                src={k.icon_url}
                                alt={k.keystone_name}
                                className="h-6 w-6 rounded-full border border-slate-700 bg-slate-900"
                              />
                            )}
                            <span className="font-medium text-slate-200">{k.keystone_name}</span>
                          </div>
                          <span className="text-slate-400">
                            <strong
                              className={
                                k.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"
                              }
                            >
                              {k.win_rate_pct}%
                            </strong>{" "}
                            ({k.games}g)
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {best_setups.starters.length > 0 && (
                  <div>
                    <div className="mb-1.5 text-[11px] font-semibold text-slate-400">
                      First Purchase (Actual)
                    </div>
                    <div className="space-y-1.5">
                      {best_setups.starters.map((s) => (
                        <div
                          key={s.starting_item_id}
                          className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-1.5 text-xs"
                        >
                          <div className="flex items-center gap-2">
                            {s.icon_url && (
                              <img
                                src={s.icon_url}
                                alt={s.starting_item_name}
                                className="h-6 w-6 rounded-md border border-slate-700"
                              />
                            )}
                            <span className="font-medium text-slate-200">{s.starting_item_name}</span>
                          </div>
                          <span className="text-slate-400">
                            <strong
                              className={
                                s.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"
                              }
                            >
                              {s.win_rate_pct}%
                            </strong>{" "}
                            ({s.games}g)
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {best_setups.winning_items.length > 0 && (
                  <div>
                    <div className="mb-2 text-[11px] font-semibold text-slate-400">
                      Most Frequent Completed Items
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      {best_setups.winning_items.map((item) => (
                        <div
                          key={item.item_id}
                          title={`${item.item_name} — ${item.win_rate_pct}% WR (${item.picks} picks)`}
                          className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/70 p-2"
                        >
                          {item.icon_url ? (
                            <img
                              src={item.icon_url}
                              alt={item.item_name}
                              className="h-8 w-8 rounded-md border border-slate-700"
                            />
                          ) : (
                            <div className="h-8 w-8 rounded-md bg-slate-800" />
                          )}
                          <div className="min-w-0">
                            <div className="truncate text-[11px] font-semibold text-slate-200">
                              {item.item_name}
                            </div>
                            <div className="text-[10px] text-slate-400">
                              <span
                                className={
                                  item.win_rate_pct >= 50 ? "text-emerald-400" : "text-rose-400"
                                }
                              >
                                {item.win_rate_pct}%
                              </span>{" "}
                              · {item.picks}g
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* RIGHT COLUMN: Live Editable Tactical Game Plan */}
        <div className="lg:col-span-7">
          <div className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5 shadow-lg">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-base font-extrabold text-slate-100">Tactical Game Plan</h2>
                <p className="text-xs text-slate-400">
                  {guide?.updated_at
                    ? `Last updated ${guide.updated_at} UTC`
                    : "Your live matchup playbook — editable right after every match"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditing((v) => !v)}
                className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-bold transition ${
                  editing
                    ? "border-slate-600 bg-slate-800 text-slate-200 hover:bg-slate-700"
                    : "border-amber-500/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
                }`}
              >
                {editing ? (
                  <>
                    <X className="h-3.5 w-3.5" />
                    <span>Cancel</span>
                  </>
                ) : (
                  <>
                    <Edit3 className="h-3.5 w-3.5" />
                    <span>Edit Guide</span>
                  </>
                )}
              </button>
            </div>

            {!editing ? (
              <div className="space-y-4">
                {/* Early Game */}
                <div className="rounded-xl border border-sky-500/25 bg-sky-950/20 p-4">
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-extrabold uppercase tracking-wider text-sky-300">
                      Early Game · Laning (Lv 1–5)
                    </span>
                    {games > 0 && (
                      <div className="flex gap-3 text-[11px] text-slate-400">
                        <span>
                          XP@14:{" "}
                          <strong className="text-slate-200">
                            {formatSigned(stats.avg_xp_diff_14)}
                          </strong>
                        </span>
                        <span>
                          Solo K/D:{" "}
                          <strong className="text-slate-200">
                            {stats.avg_early_solo_kills ?? 0} / {stats.avg_early_solo_deaths ?? 0}
                          </strong>
                        </span>
                      </div>
                    )}
                  </div>
                  <p className="whitespace-pre-line text-sm leading-relaxed text-slate-200">
                    {guide?.early_game_plan ||
                      "No early-game notes yet. Add Lv 1–3 trading patterns, wave state, and level spikes."}
                  </p>
                </div>

                {/* Mid Game */}
                <div className="rounded-xl border border-emerald-500/25 bg-emerald-950/20 p-4">
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-extrabold uppercase tracking-wider text-emerald-300">
                      Mid Game & Roaming (Lv 6–13)
                    </span>
                    {games > 0 && (
                      <div className="flex gap-3 text-[11px] text-slate-400">
                        <span>
                          Roams:{" "}
                          <strong className="text-slate-200">
                            {stats.avg_roam_takedowns ?? 0}/g
                          </strong>
                        </span>
                        <span>
                          1st Tower:{" "}
                          <strong className="text-slate-200">
                            {stats.avg_first_tower_min ? `${stats.avg_first_tower_min}m` : "—"}
                          </strong>
                        </span>
                      </div>
                    )}
                  </div>
                  <p className="whitespace-pre-line text-sm leading-relaxed text-slate-200">
                    {guide?.mid_game_plan ||
                      "No mid-game plan yet. Document Lv 6 roam timings, cannon crashes, and skirmish rules."}
                  </p>
                </div>

                {/* Late Game */}
                <div className="rounded-xl border border-amber-500/25 bg-amber-950/20 p-4">
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-extrabold uppercase tracking-wider text-amber-300">
                      Late Game & Scaling (Lv 14+)
                    </span>
                    {games > 0 && (
                      <div className="flex gap-3 text-[11px] text-slate-400">
                        <span>
                          DPM:{" "}
                          <strong className="text-slate-200">
                            {Math.round(stats.avg_dmg_per_min ?? 0)}
                          </strong>
                        </span>
                        <span>
                          Obj Dmg:{" "}
                          <strong className="text-slate-200">
                            {Math.round(stats.avg_obj_dmg ?? 0).toLocaleString()}
                          </strong>
                        </span>
                      </div>
                    )}
                  </div>
                  <p className="whitespace-pre-line text-sm leading-relaxed text-slate-200">
                    {guide?.late_game_plan ||
                      "No late-game notes yet. Define side-lane pressure vs. 5v5 flanking conditions."}
                  </p>
                </div>
              </div>
            ) : (
              form && (
                <form onSubmit={handleSave} className="space-y-4">
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-400">
                        Difficulty Tier
                      </label>
                      <div className="flex gap-1.5">
                        {(["Easy", "Medium", "Hard"] as const).map((tier) => (
                          <button
                            key={tier}
                            type="button"
                            onClick={() => setForm({ ...form, difficulty_tier: tier })}
                            className={`flex-1 rounded-lg border py-1.5 text-xs font-bold transition ${
                              form.difficulty_tier === tier
                                ? difficultyBadgeClass(tier)
                                : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            {tier}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-400">
                        Recommended Keystone
                      </label>
                      <select
                        value={form.recommended_keystone_id ?? ""}
                        onChange={(e) =>
                          setForm({
                            ...form,
                            recommended_keystone_id: e.target.value ? Number(e.target.value) : null,
                          })
                        }
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                      >
                        <option value="">Flexible / Any</option>
                        {keystones.map((k) => (
                          <option key={k.rune_id} value={k.rune_id}>
                            {k.name} ({k.tree_name})
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-400">
                        Secondary Tree & Runes
                      </label>
                      <input
                        value={form.recommended_secondary_tree ?? ""}
                        onChange={(e) =>
                          setForm({ ...form, recommended_secondary_tree: e.target.value })
                        }
                        placeholder="e.g. Sorcery (Celerity / Gathering Storm)"
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                      />
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-400">
                        Summoner Spells
                      </label>
                      <input
                        value={form.recommended_summoners ?? ""}
                        onChange={(e) =>
                          setForm({ ...form, recommended_summoners: e.target.value })
                        }
                        placeholder="Flash / Ignite"
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                      />
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-400">
                        Starting Item
                      </label>
                      <input
                        value={form.recommended_starting_item ?? ""}
                        onChange={(e) =>
                          setForm({ ...form, recommended_starting_item: e.target.value })
                        }
                        placeholder="Doran's Blade"
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                      />
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-400">
                        Core 3-Item Build
                      </label>
                      <input
                        value={form.core_build_notes ?? ""}
                        onChange={(e) => setForm({ ...form, core_build_notes: e.target.value })}
                        placeholder="Youmuu's -> Swifties -> Collector -> LDR"
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-400">
                      Situational Items
                    </label>
                    <input
                      value={form.situational_items_notes ?? ""}
                      onChange={(e) =>
                        setForm({ ...form, situational_items_notes: e.target.value })
                      }
                      placeholder="Edge of Night, Maw, Mortal Reminder..."
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-rose-300">
                      ⚠️ Enemy Key Cooldowns & Danger Notes
                    </label>
                    <textarea
                      rows={3}
                      value={form.enemy_key_cooldowns ?? ""}
                      onChange={(e) => setForm({ ...form, enemy_key_cooldowns: e.target.value })}
                      className="w-full rounded-lg border border-rose-500/30 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-rose-400 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-sky-300">
                      Early Game Plan (Lv 1–5)
                    </label>
                    <textarea
                      rows={3}
                      value={form.early_game_plan ?? ""}
                      onChange={(e) => setForm({ ...form, early_game_plan: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-emerald-300">
                      Mid Game & Roaming Plan (Lv 6–13)
                    </label>
                    <textarea
                      rows={3}
                      value={form.mid_game_plan ?? ""}
                      onChange={(e) => setForm({ ...form, mid_game_plan: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-amber-300">
                      Late Game Plan (Lv 14+)
                    </label>
                    <textarea
                      rows={3}
                      value={form.late_game_plan ?? ""}
                      onChange={(e) => setForm({ ...form, late_game_plan: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={saving}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-amber-500 to-amber-400 py-2.5 text-sm font-extrabold text-slate-950 transition hover:from-amber-400 hover:to-amber-300 disabled:opacity-60"
                  >
                    {saving ? <Check className="h-4 w-4 animate-bounce" /> : <Save className="h-4 w-4" />}
                    <span>{saving ? "Saving..." : "Save Matchup Guide"}</span>
                  </button>
                </form>
              )
            )}
          </div>
        </div>
      </div>

      {/* Bottom Section: OP.GG-Style Match History vs This Enemy */}
      <section className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-extrabold text-slate-100">
            <History className="h-4 w-4 text-amber-400" />
            <span>
              Past Matches & Review Notes vs. {enemy_champion.name} ({history.length})
            </span>
          </div>
        </div>

        {history.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 py-8 text-center text-xs text-slate-500">
            No matches played in this matchup yet.
          </div>
        ) : (
          <div className="space-y-2.5">
            {history.map((m) => {
              const isWin = m.win === 1;
              return (
                <div
                  key={`${m.match_id}_${m.puuid}`}
                  className={`rounded-xl border-l-4 border border-slate-800 p-3.5 transition ${
                    isWin
                      ? "border-l-emerald-500 bg-emerald-950/15 hover:bg-emerald-950/25"
                      : "border-l-rose-500 bg-rose-950/15 hover:bg-rose-950/25"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div className="flex items-center gap-3">
                      <div className="w-16">
                        <div
                          className={`text-xs font-black uppercase ${
                            isWin ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {isWin ? "VICTORY" : "DEFEAT"}
                        </div>
                        <div className="text-[11px] text-slate-400">{formatDuration(m.game_duration_sec)}</div>
                        <div className="text-[10px] text-slate-500">{formatDateTime(m.game_creation_ts)}</div>
                      </div>

                      <div>
                        <div className="text-sm font-extrabold text-slate-100">
                          {m.kills} / <span className="text-rose-400">{m.deaths}</span> / {m.assists}
                          <span className="ml-2 text-xs font-medium text-slate-400">
                            ({m.kda_ratio} KDA)
                          </span>
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                          <span>{m.queue_name}</span>
                          <span>·</span>
                          <span>
                            G@14:{" "}
                            <strong
                              className={
                                (m.gold_diff_at_14 ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                              }
                            >
                              {formatSigned(m.gold_diff_at_14)}
                            </strong>
                          </span>
                          <span>·</span>
                          <span>Roams: {m.roam_kills + m.roam_assists}</span>
                          {m.keystone_name && (
                            <>
                              <span>·</span>
                              <span className="text-slate-300">{m.keystone_name}</span>
                            </>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* Inline Item Icons Strip */}
                    <div className="flex items-center gap-1">
                      {m.items
                        .filter((it) => !it.is_trinket)
                        .map((it, idx) =>
                          it.icon_url ? (
                            <img
                              key={`${it.item_id}_${idx}`}
                              src={it.icon_url}
                              alt={it.name}
                              title={it.is_role_bound ? `${it.name} (Role Quest Slot)` : it.name}
                              className={`h-7 w-7 rounded-md border bg-slate-900 ${
                                it.is_role_bound ? "border-sky-400/70" : "border-slate-700"
                              }`}
                            />
                          ) : null
                        )}
                    </div>

                    {/* Impact Score + Grade */}
                    <div className="flex items-center gap-2">
                      <div className="text-right">
                        <div className="text-sm font-extrabold text-amber-300">
                          {m.impact_score ?? "—"}
                          <span className="ml-1 text-xs font-semibold text-slate-400">
                            #{m.impact_rank ?? "—"}
                          </span>
                        </div>
                        <span
                          className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-bold ${classificationBadgeClass(
                            m.game_classification
                          )}`}
                        >
                          {m.game_classification || "Unclassified"}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Review Notes if completed */}
                  {m.review_id ? (
                    <div className="mt-2.5 border-t border-slate-800/80 pt-2 text-xs">
                      <div className="flex flex-wrap gap-1.5">
                        {[m.laning_outcome, m.trading_execution, m.roaming_impact, m.biggest_reason]
                          .filter(Boolean)
                          .map((tag, i) => (
                            <span
                              key={i}
                              className="rounded-md bg-slate-800/90 px-2 py-0.5 text-[10px] font-semibold text-slate-300"
                            >
                              {tag}
                            </span>
                          ))}
                      </div>
                      {m.match_note && (
                        <p className="mt-1.5 italic text-slate-300">"{m.match_note}"</p>
                      )}
                    </div>
                  ) : (
                    <div className="mt-2 flex items-center gap-1 text-[11px] text-slate-500">
                      <ShieldAlert className="h-3 w-3" />
                      <span>Pending review in Review Queue tab</span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
