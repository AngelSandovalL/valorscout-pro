import { useEffect, useState } from "react";
import { Archive, CheckCircle2, ClipboardCheck, Send, Sparkles } from "lucide-react";
import { api } from "../api";
import type { MetaResponse, ScoreboardParticipant, TrackedMatch } from "../types";
import {
  classificationBadgeClass,
  formatDateTime,
  formatDuration,
  formatSigned,
} from "../utils";

interface ReviewQueueTabProps {
  myChampionId: number | null;
  myRole: string;
  queueIds: string;
  selectedPuuids: string[];
  reviewOptions: MetaResponse["review_options"];
  refreshToken: number;
  onReviewSaved: (msg: string) => void;
}

export function ReviewQueueTab({
  myChampionId,
  myRole,
  queueIds,
  selectedPuuids,
  reviewOptions,
  refreshToken,
  onReviewSaved,
}: ReviewQueueTabProps) {
  const [status, setStatus] = useState<"pending" | "reviewed">("pending");
  const [matches, setMatches] = useState<TrackedMatch[]>([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [reviewedCount, setReviewedCount] = useState(0);
  const [selectedMatch, setSelectedMatch] = useState<TrackedMatch | null>(null);
  const [scoreboard, setScoreboard] = useState<ScoreboardParticipant[]>([]);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [confirmClearAll, setConfirmClearAll] = useState(false);

  // 5-Question Form state
  const [laning, setLaning] = useState("Even");
  const [trading, setTrading] = useState("Followed Plan");
  const [roaming, setRoaming] = useState("Great Roams");
  const [reason, setReason] = useState("My Lane/Roam Snowball");
  const [note, setNote] = useState("");
  const [appendToGuide, setAppendToGuide] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .getReviews({
        status,
        champion_id: myChampionId,
        role: myRole,
        queue_ids: queueIds,
        puuids: selectedPuuids,
      })
      .then((res) => {
        if (cancelled) return;
        setMatches(res.matches);
        setPendingCount(res.pending_count);
        setReviewedCount(res.reviewed_count);
        setSelectedMatch((prev) => {
          if (prev && res.matches.some((m) => m.match_id === prev.match_id && m.puuid === prev.puuid)) {
            return res.matches.find((m) => m.match_id === prev.match_id && m.puuid === prev.puuid) ?? null;
          }
          return res.matches[0] ?? null;
        });
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [status, myChampionId, myRole, queueIds, selectedPuuids, refreshToken]);

  useEffect(() => {
    if (!selectedMatch) {
      setScoreboard([]);
      return;
    }
    setLaning(selectedMatch.laning_outcome || "Even");
    setTrading(selectedMatch.trading_execution || "Followed Plan");
    setRoaming(selectedMatch.roaming_impact || "Great Roams");
    setReason(selectedMatch.biggest_reason || "My Lane/Roam Snowball");
    setNote(selectedMatch.match_note || "");
    setAppendToGuide(false);

    let cancelled = false;
    api.getScoreboard(selectedMatch.match_id).then((res) => {
      if (!cancelled) setScoreboard(res.participants);
    });
    return () => {
      cancelled = true;
    };
  }, [selectedMatch?.match_id, selectedMatch?.puuid]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedMatch) return;
    setSubmitting(true);
    try {
      const res = await api.submitReview({
        match_id: selectedMatch.match_id,
        puuid: selectedMatch.puuid,
        laning_outcome: laning,
        trading_execution: trading,
        roaming_impact: roaming,
        biggest_reason: reason,
        match_note: note,
        append_to_guide: appendToGuide,
        champion_id: selectedMatch.champion_id,
        team_position: selectedMatch.team_position,
        opponent_champion_id: selectedMatch.opponent_champion_id,
      });
      onReviewSaved(
        res.appended_to_guide
          ? "Review saved & takeaway appended to Master Matchup Guide!"
          : "Post-match review saved!"
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleDismissAll = async () => {
    setSubmitting(true);
    try {
      const res = await api.dismissPendingReviews();
      setConfirmClearAll(false);
      onReviewSaved(`Cleared ${res.dismissed} historical matches from Pending Review (analytics stay clean).`);
    } finally {
      setSubmitting(false);
    }
  };

  const maxDamage = Math.max(1, ...scoreboard.map((p) => p.total_damage_to_champions || 0));

  return (
    <div className="space-y-5">
      {/* Queue Status Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1 rounded-xl border border-slate-800 bg-slate-900/90 p-1">
          <button
            type="button"
            onClick={() => setStatus("pending")}
            className={`rounded-lg px-4 py-1.5 text-xs font-bold transition ${
              status === "pending"
                ? "bg-amber-500/20 text-amber-200 ring-1 ring-amber-400/40"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Pending Review ({pendingCount})
          </button>
          <button
            type="button"
            onClick={() => setStatus("reviewed")}
            className={`rounded-lg px-4 py-1.5 text-xs font-bold transition ${
              status === "reviewed"
                ? "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-400/40"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Reviewed History ({reviewedCount})
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {pendingCount > 0 &&
            (confirmClearAll ? (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleDismissAll}
                  className="rounded-lg border border-amber-400 bg-amber-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-400 disabled:opacity-50"
                >
                  Confirm Clear All Pending
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => setConfirmClearAll(false)}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-semibold text-slate-300 hover:text-white"
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmClearAll(true)}
                className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-slate-300 transition hover:border-amber-500/50 hover:text-amber-200"
              >
                <Archive className="h-3.5 w-3.5" />
                <span>Clear Old Pending Backlog</span>
              </button>
            ))}
        </div>
      </div>

      {loading && matches.length === 0 ? (
        <div className="h-80 animate-pulse rounded-2xl bg-slate-800/50" />
      ) : matches.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-12 text-center">
          <CheckCircle2 className="mx-auto mb-2 h-8 w-8 text-emerald-400" />
          <div className="text-sm font-bold text-slate-200">
            {status === "pending"
              ? "All filtered matches are reviewed!"
              : "No reviewed matches match the current filters yet."}
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Try setting My Champion to <strong className="text-slate-200">All Champions</strong> and Role to{" "}
            <strong className="text-slate-200">ALL</strong>, or click Refresh after your next game.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* LEFT: Match List + Selected Match Report Card & 10-Player Scoreboard */}
          <div className="space-y-5 lg:col-span-7">
            {/* Horizontal compact match picker strip */}
            <div className="flex gap-2 overflow-x-auto pb-2">
              {matches.slice(0, 25).map((m) => {
                const active =
                  selectedMatch?.match_id === m.match_id && selectedMatch?.puuid === m.puuid;
                const isWin = m.win === 1;
                return (
                  <button
                    key={`${m.match_id}_${m.puuid}`}
                    type="button"
                    onClick={() => setSelectedMatch(m)}
                    className={`flex shrink-0 items-center gap-2.5 rounded-xl border px-3 py-2 text-left transition ${
                      active
                        ? "border-amber-400/70 bg-amber-500/10 ring-1 ring-amber-400/40"
                        : isWin
                        ? "border-emerald-500/25 bg-emerald-950/20 hover:border-emerald-500/50"
                        : "border-rose-500/25 bg-rose-950/20 hover:border-rose-500/50"
                    }`}
                  >
                    {m.champion_icon_url && (
                      <img
                        src={m.champion_icon_url}
                        alt={m.champion_name}
                        className="h-9 w-9 rounded-lg border border-slate-700"
                      />
                    )}
                    <div>
                      <div className="flex items-center gap-1.5 text-xs font-bold text-slate-100">
                        <span className={isWin ? "text-emerald-400" : "text-rose-400"}>
                          {isWin ? "W" : "L"}
                        </span>
                        <span>{m.champion_name}</span>
                        <span className="text-slate-500">vs</span>
                        <span>{m.opponent_champion_name || "?"}</span>
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {m.kills}/{m.deaths}/{m.assists} · G@14 {formatSigned(m.gold_diff_at_14)} · #
                        {m.impact_rank ?? "—"}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>

            {selectedMatch && (
              <>
                {/* Automated Match Report Card */}
                <div
                  className={`rounded-2xl border border-slate-800 border-l-4 p-5 ${
                    selectedMatch.win === 1
                      ? "border-l-emerald-500 bg-gradient-to-r from-emerald-950/25 to-[#111827]"
                      : "border-l-rose-500 bg-gradient-to-r from-rose-950/25 to-[#111827]"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div className="flex items-center gap-3">
                      {selectedMatch.champion_icon_url && (
                        <img
                          src={selectedMatch.champion_icon_url}
                          alt={selectedMatch.champion_name}
                          className="h-14 w-14 rounded-xl border-2 border-amber-400/50"
                        />
                      )}
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`text-sm font-black uppercase ${
                              selectedMatch.win === 1 ? "text-emerald-400" : "text-rose-400"
                            }`}
                          >
                            {selectedMatch.win === 1 ? "VICTORY" : "DEFEAT"}
                          </span>
                          <span className="text-base font-extrabold text-white">
                            {selectedMatch.champion_name} ({selectedMatch.team_position}) vs.{" "}
                            {selectedMatch.opponent_champion_name || "Unknown"}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                          <span
                            className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${classificationBadgeClass(
                              selectedMatch.game_classification
                            )}`}
                          >
                            {selectedMatch.game_classification || "Unclassified"}
                          </span>
                          <span>{selectedMatch.queue_name}</span>
                          <span>·</span>
                          <span>Patch {selectedMatch.patch}</span>
                          <span>·</span>
                          <span>{formatDuration(selectedMatch.game_duration_sec)}</span>
                          <span>·</span>
                          <span>{formatDateTime(selectedMatch.game_creation_ts)}</span>
                        </div>
                      </div>
                    </div>

                    {/* Items */}
                    <div className="flex items-center gap-1">
                      {selectedMatch.items.map((it, i) =>
                        it.icon_url ? (
                          <img
                            key={`${it.item_id}_${i}`}
                            src={it.icon_url}
                            alt={it.name}
                            title={it.is_role_bound ? `${it.name} (Role Quest Slot)` : it.name}
                            className={`h-8 w-8 rounded-md border ${
                              it.is_trinket
                                ? "rounded-full border-amber-500/40"
                                : it.is_role_bound
                                ? "border-sky-400/70"
                                : "border-slate-700"
                            }`}
                          />
                        ) : null
                      )}
                    </div>
                  </div>

                  {/* 4 Report Card Metrics */}
                  <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div className="rounded-xl bg-slate-950/70 p-3">
                      <div className="text-[10px] font-semibold uppercase text-slate-400">KDA</div>
                      <div className="text-base font-extrabold text-slate-100">
                        {selectedMatch.kills}/{selectedMatch.deaths}/{selectedMatch.assists}
                      </div>
                      <div className="text-[11px] text-slate-400">{selectedMatch.kda_ratio} ratio</div>
                    </div>
                    <div className="rounded-xl bg-slate-950/70 p-3">
                      <div className="text-[10px] font-semibold uppercase text-slate-400">
                        Gold @ 14m
                      </div>
                      <div
                        className={`text-base font-extrabold ${
                          (selectedMatch.gold_diff_at_14 ?? 0) >= 0
                            ? "text-emerald-400"
                            : "text-rose-400"
                        }`}
                      >
                        {formatSigned(selectedMatch.gold_diff_at_14)}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        CS@14: {formatSigned(selectedMatch.cs_diff_at_14)}
                      </div>
                    </div>
                    <div className="rounded-xl bg-slate-950/70 p-3">
                      <div className="text-[10px] font-semibold uppercase text-slate-400">
                        Roam Impact
                      </div>
                      <div className="text-base font-extrabold text-sky-300">
                        {selectedMatch.roam_kills}K / {selectedMatch.roam_assists}A
                      </div>
                      <div className="text-[11px] text-slate-400">
                        KP {Math.round((selectedMatch.kill_participation ?? 0) * 100)}%
                      </div>
                    </div>
                    <div className="rounded-xl bg-slate-950/70 p-3">
                      <div className="text-[10px] font-semibold uppercase text-slate-400">
                        Impact Score
                      </div>
                      <div className="text-base font-extrabold text-amber-300">
                        {selectedMatch.impact_score ?? "—"} / 100
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Rank #{selectedMatch.impact_rank ?? "—"} of 10
                      </div>
                    </div>
                  </div>
                </div>

                {/* 10-Player Team Impact Scoreboard */}
                <div className="overflow-hidden rounded-2xl border border-slate-800 bg-[#111827]/90">
                  <div className="border-b border-slate-800 px-4 py-3 text-xs font-extrabold uppercase tracking-wider text-slate-300">
                    10-Player Team Impact Scoreboard
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-950/70 text-[10px] uppercase tracking-wider text-slate-400">
                        <tr>
                          <th className="px-3 py-2">Champion / Player</th>
                          <th className="px-2 py-2">KDA</th>
                          <th className="px-2 py-2">CS</th>
                          <th className="px-2 py-2">Damage</th>
                          <th className="px-2 py-2">G@14</th>
                          <th className="px-3 py-2">Impact Score</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70">
                        {scoreboard.map((p) => {
                          const isMe = p.is_tracked_account === 1;
                          const dmgPct = Math.round(
                            (100 * (p.total_damage_to_champions || 0)) / maxDamage
                          );
                          return (
                            <tr
                              key={p.puuid}
                              className={`${
                                isMe
                                  ? "bg-amber-500/15"
                                  : p.team_id === 100
                                  ? "bg-sky-950/15"
                                  : "bg-rose-950/15"
                              }`}
                            >
                              <td className="px-3 py-2">
                                <div className="flex items-center gap-2">
                                  {p.champion_icon_url && (
                                    <img
                                      src={p.champion_icon_url}
                                      alt={p.champion_name}
                                      className="h-7 w-7 rounded-md border border-slate-700"
                                    />
                                  )}
                                  <div className="min-w-0">
                                    <div className="flex items-center gap-1.5 font-semibold text-slate-100">
                                      <span className="truncate">{p.player_name}</span>
                                      {isMe && (
                                        <span className="rounded bg-amber-400 px-1 py-0.2 text-[9px] font-black text-slate-950">
                                          YOU
                                        </span>
                                      )}
                                    </div>
                                    <div className="text-[10px] text-slate-400">
                                      {p.team_id === 100 ? "Blue" : "Red"} · {p.team_position} ·{" "}
                                      {p.champion_name}
                                    </div>
                                  </div>
                                </div>
                              </td>
                              <td className="px-2 py-2 font-semibold text-slate-200">
                                {p.kills}/{p.deaths}/{p.assists}
                              </td>
                              <td className="px-2 py-2 text-slate-300">{p.cs_total}</td>
                              <td className="px-2 py-2">
                                <div className="w-20">
                                  <div className="text-[11px] font-medium text-slate-200">
                                    {(p.total_damage_to_champions || 0).toLocaleString()}
                                  </div>
                                  <div className="mt-0.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                                    <div
                                      className={`h-full rounded-full ${
                                        p.win === 1 ? "bg-emerald-400" : "bg-rose-400"
                                      }`}
                                      style={{ width: `${dmgPct}%` }}
                                    />
                                  </div>
                                </div>
                              </td>
                              <td
                                className={`px-2 py-2 font-semibold ${
                                  (p.gold_diff_at_14 ?? 0) >= 0
                                    ? "text-emerald-400"
                                    : "text-rose-400"
                                }`}
                              >
                                {formatSigned(p.gold_diff_at_14)}
                              </td>
                              <td className="px-3 py-2">
                                <div className="flex items-center gap-2">
                                  <span className="w-6 text-center text-[11px] font-black text-amber-300">
                                    #{p.impact_rank ?? "—"}
                                  </span>
                                  <div className="w-16">
                                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                                      <div
                                        className="h-full rounded-full bg-amber-400"
                                        style={{ width: `${Math.min(100, p.impact_score || 0)}%` }}
                                      />
                                    </div>
                                  </div>
                                  <span className="font-bold text-slate-100">
                                    {p.impact_score?.toFixed(1) ?? "—"}
                                  </span>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </>
            )}
          </div>

          {/* RIGHT: Sticky 30-Second 5-Question Post-Match Review Form */}
          <div className="lg:col-span-5">
            {selectedMatch && (
              <form
                onSubmit={handleSubmit}
                className="sticky top-24 space-y-5 rounded-2xl border border-slate-800 bg-[#111827]/95 p-5 shadow-xl"
              >
                <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
                  <ClipboardCheck className="h-5 w-5 text-amber-400" />
                  <div>
                    <h3 className="text-sm font-extrabold text-white">
                      30-Second Post-Match Review
                    </h3>
                    <p className="text-[11px] text-slate-400">
                      Click your tags and jot down 1 takeaway for next time.
                    </p>
                  </div>
                </div>

                {/* Q1 */}
                <div>
                  <label className="mb-2 block text-xs font-bold text-slate-300">
                    1. Laning Phase Outcome (Lv 1–14)
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {reviewOptions.laning_outcomes.map((opt) => (
                      <button
                        key={opt}
                        type="button"
                        onClick={() => setLaning(opt)}
                        className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                          laning === opt
                            ? "border-amber-400 bg-amber-500/20 text-amber-200"
                            : "border-slate-700 bg-slate-900 text-slate-400 hover:border-slate-600 hover:text-slate-200"
                        }`}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Q2 */}
                <div>
                  <label className="mb-2 block text-xs font-bold text-slate-300">
                    2. Trading & Matchup Plan Execution
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {reviewOptions.trading_executions.map((opt) => (
                      <button
                        key={opt}
                        type="button"
                        onClick={() => setTrading(opt)}
                        className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                          trading === opt
                            ? "border-sky-400 bg-sky-500/20 text-sky-200"
                            : "border-slate-700 bg-slate-900 text-slate-400 hover:border-slate-600 hover:text-slate-200"
                        }`}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Q3 */}
                <div>
                  <label className="mb-2 block text-xs font-bold text-slate-300">
                    3. Roaming & Tempo Impact (Mid Game)
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {reviewOptions.roaming_impacts.map((opt) => (
                      <button
                        key={opt}
                        type="button"
                        onClick={() => setRoaming(opt)}
                        className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                          roaming === opt
                            ? "border-emerald-400 bg-emerald-500/20 text-emerald-200"
                            : "border-slate-700 bg-slate-900 text-slate-400 hover:border-slate-600 hover:text-slate-200"
                        }`}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Q4 */}
                <div>
                  <label className="mb-2 block text-xs font-bold text-slate-300">
                    4. Biggest Reason for Win / Loss
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {reviewOptions.biggest_reasons.map((opt) => (
                      <button
                        key={opt}
                        type="button"
                        onClick={() => setReason(opt)}
                        className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                          reason === opt
                            ? "border-violet-400 bg-violet-500/20 text-violet-200"
                            : "border-slate-700 bg-slate-900 text-slate-400 hover:border-slate-600 hover:text-slate-200"
                        }`}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Q5 */}
                <div>
                  <label className="mb-1.5 block text-xs font-bold text-slate-300">
                    5. Match Note (What to remember next time?)
                  </label>
                  <textarea
                    rows={3}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder={`What worked or went wrong vs. ${
                      selectedMatch.opponent_champion_name || "this enemy"
                    }?`}
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-amber-500 focus:outline-none"
                  />
                </div>

                {/* Append to Guide toggle */}
                <label className="flex cursor-pointer items-center gap-2.5 rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2.5 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={appendToGuide}
                    onChange={(e) => setAppendToGuide(e.target.checked)}
                    disabled={!selectedMatch.opponent_champion_id}
                    className="rounded border-slate-600 accent-amber-500"
                  />
                  <Sparkles className="h-3.5 w-3.5 shrink-0 text-amber-400" />
                  <span>
                    Also append this note to{" "}
                    <strong>
                      {selectedMatch.champion_name} vs.{" "}
                      {selectedMatch.opponent_champion_name || "Enemy"}
                    </strong>{" "}
                    Master Guide
                  </span>
                </label>

                <button
                  type="submit"
                  disabled={submitting}
                  className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-amber-500 to-amber-400 py-2.5 text-sm font-extrabold text-slate-950 transition hover:from-amber-400 hover:to-amber-300 disabled:opacity-60"
                >
                  <Send className="h-4 w-4" />
                  <span>{submitting ? "Saving Review..." : "Submit Post-Match Review"}</span>
                </button>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
