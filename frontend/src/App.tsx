import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { AnalyticsTab } from "./components/AnalyticsTab";
import { ChampionAnalyticsTab } from "./components/ChampionAnalyticsTab";
import { FilterBar } from "./components/FilterBar";
import { MatchHistoryTab } from "./components/MatchHistoryTab";
import { MatchupGuideTab } from "./components/MatchupGuideTab";
import { Navbar, type AppTab } from "./components/Navbar";
import { ReviewQueueTab } from "./components/ReviewQueueTab";
import { SettingsModal } from "./components/SettingsModal";
import type { MetaResponse } from "./types";

export default function App() {
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [activeTab, setActiveTab] = useState<AppTab>("guide");

  // Single-champion tab filters (Matchup Guide & Champion Lab)
  const [focusedChampionId, setFocusedChampionId] = useState<number | null>(null);
  const [focusedRole, setFocusedRole] = useState<string>("TOP");
  const [focusedQueueIds, setFocusedQueueIds] = useState<string>("ALL");
  const [enemyChampionId, setEnemyChampionId] = useState<number | null>(null);

  // Global tab filters (Match History, Review Queue & Climb Analytics) — default to All
  const [globalChampionId, setGlobalChampionId] = useState<number | null>(null);
  const [globalRole, setGlobalRole] = useState<string>("ALL");
  const [globalQueueIds, setGlobalQueueIds] = useState<string>("ALL");

  const [selectedPuuids, setSelectedPuuids] = useState<string[]>([]);

  const isGlobalTab =
    activeTab === "history" || activeTab === "reviews" || activeTab === "analytics";
  const myChampionId = isGlobalTab ? globalChampionId : focusedChampionId;
  const myRole = isGlobalTab ? globalRole : focusedRole;
  const queueIds = isGlobalTab ? globalQueueIds : focusedQueueIds;

  const setMyChampionId = isGlobalTab ? setGlobalChampionId : setFocusedChampionId;
  const setMyRole = isGlobalTab ? setGlobalRole : setFocusedRole;
  const setQueueIds = isGlobalTab ? setGlobalQueueIds : setFocusedQueueIds;

  const [refreshCount, setRefreshCount] = useState<number>(20);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshToken, setRefreshToken] = useState(0);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const showToast = useCallback((text: string, type: "ok" | "err" = "ok") => {
    setToast({ text, type });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(id);
  }, [toast]);

  const loadMeta = useCallback(async () => {
    try {
      const res = await api.getMeta();
      setMeta(res);
      const activePuuids = new Set(
        res.accounts.filter((a) => a.is_active === 1).map((a) => a.puuid)
      );
      setSelectedPuuids((prev) => prev.filter((p) => activePuuids.has(p)));
      setFocusedChampionId((prev) => {
        if (prev !== null) return prev;
        const quinn = res.champions.find((c) => c.name.toLowerCase() === "quinn");
        return quinn ? quinn.champion_id : res.champions[0]?.champion_id ?? null;
      });
      setEnemyChampionId((prev) => {
        if (prev !== null) return prev;
        const preferred =
          res.champions.find((c) => c.name.toLowerCase() === "sett") ||
          res.champions.find((c) => c.name.toLowerCase() === "darius") ||
          res.champions[1];
        return preferred ? preferred.champion_id : null;
      });
    } catch (err) {
      showToast(`Backend unreachable: ${(err as Error).message}`, "err");
    }
  }, [showToast]);

  useEffect(() => {
    loadMeta();
  }, [loadMeta]);

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const res = await api.refreshMatches({ count_per_queue: refreshCount });
      const b = res.summary.bronze;
      const r = res.summary.rank_snapshots;
      const msg =
        `Synced +${b?.new_matches ?? 0} new matches, ` +
        `+${r?.inserted ?? 0} rank snapshots` +
        (res.summary.errors.length > 0 ? ` (${res.summary.errors[0]})` : "");
      showToast(msg, res.summary.errors.length > 0 && !b ? "err" : "ok");
      await loadMeta();
      setRefreshToken((n) => n + 1);
    } catch (err) {
      showToast((err as Error).message, "err");
    } finally {
      setRefreshing(false);
    }
  };

  const handleTabChange = (tab: AppTab) => {
    setActiveTab(tab);
    if (tab === "guide" || tab === "champion") {
      if (tab === "guide" && focusedRole === "ALL") setFocusedRole("TOP");
      if (focusedChampionId === null && meta?.champions.length) {
        const quinn = meta.champions.find((c) => c.name.toLowerCase() === "quinn");
        setFocusedChampionId(quinn ? quinn.champion_id : meta.champions[0].champion_id);
      }
    } else {
      setGlobalChampionId(null);
      setGlobalRole("ALL");
      setGlobalQueueIds("ALL");
    }
  };

  const handleJumpToMatchup = (champId: number, role: string, enemyId: number) => {
    setFocusedChampionId(champId);
    setFocusedRole(role === "UNKNOWN" ? "TOP" : role);
    setEnemyChampionId(enemyId);
    setActiveTab("guide");
  };

  const handleJumpToChampion = (champId: number, role: string) => {
    setFocusedChampionId(champId);
    setFocusedRole(role === "UNKNOWN" ? "ALL" : role);
    setActiveTab("champion");
  };

  return (
    <div className="min-h-screen text-slate-100">
      <Navbar
        activeTab={activeTab}
        onSelectTab={handleTabChange}
        pendingCount={meta?.stats.pending_reviews ?? 0}
        hasApiKey={meta?.has_api_key ?? false}
        refreshCount={refreshCount}
        onRefreshCountChange={setRefreshCount}
        refreshing={refreshing}
        onRefresh={handleRefresh}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      {meta && (
        <FilterBar
          activeTab={activeTab}
          champions={meta.champions}
          accounts={meta.accounts}
          selectedPuuids={selectedPuuids}
          onSelectedPuuidsChange={setSelectedPuuids}
          myChampionId={myChampionId}
          onMyChampionChange={setMyChampionId}
          myRole={myRole}
          onMyRoleChange={setMyRole}
          enemyChampionId={enemyChampionId}
          onEnemyChampionChange={setEnemyChampionId}
          queueIds={queueIds}
          onQueueIdsChange={setQueueIds}
        />
      )}

      {/* Toast Banner */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 max-w-md">
          <div
            className={`rounded-xl border px-4 py-3 text-xs font-semibold shadow-2xl ${
              toast.type === "ok"
                ? "border-emerald-500/40 bg-emerald-950/95 text-emerald-200"
                : "border-rose-500/40 bg-rose-950/95 text-rose-200"
            }`}
          >
            {toast.text}
          </div>
        </div>
      )}

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {!meta ? (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-12 text-center text-sm text-slate-400">
            Connecting to FastAPI backend on <code className="text-amber-300">localhost:8000</code>...
          </div>
        ) : (
          <>
            {activeTab === "guide" && (
              <MatchupGuideTab
                myChampionId={myChampionId}
                myRole={myRole}
                enemyChampionId={enemyChampionId}
                queueIds={queueIds}
                keystones={meta.keystones}
                refreshToken={refreshToken}
                onNotify={(msg) => {
                  showToast(msg);
                  loadMeta();
                }}
              />
            )}

            {activeTab === "history" && (
              <MatchHistoryTab
                myChampionId={myChampionId}
                myRole={myRole}
                queueIds={queueIds}
                selectedPuuids={selectedPuuids}
                refreshToken={refreshToken}
                onResetFilters={() => {
                  setGlobalChampionId(null);
                  setGlobalRole("ALL");
                  setGlobalQueueIds("ALL");
                }}
                onJumpToMatchup={handleJumpToMatchup}
                onJumpToChampion={handleJumpToChampion}
              />
            )}

            {activeTab === "champion" && (
              <ChampionAnalyticsTab
                myChampionId={myChampionId}
                myRole={myRole}
                queueIds={queueIds}
                selectedPuuids={selectedPuuids}
                refreshToken={refreshToken}
                onJumpToMatchup={handleJumpToMatchup}
              />
            )}

            {activeTab === "reviews" && (
              <ReviewQueueTab
                myChampionId={myChampionId}
                myRole={myRole}
                queueIds={queueIds}
                selectedPuuids={[]}
                reviewOptions={meta.review_options}
                refreshToken={refreshToken}
                onReviewSaved={(msg) => {
                  showToast(msg);
                  loadMeta();
                  setRefreshToken((n) => n + 1);
                }}
              />
            )}

            {activeTab === "analytics" && (
              <AnalyticsTab
                myChampionId={myChampionId}
                myRole={myRole}
                queueIds={queueIds}
                selectedPuuids={selectedPuuids}
                refreshToken={refreshToken}
                onJumpToMatchup={handleJumpToMatchup}
                onJumpToChampion={handleJumpToChampion}
              />
            )}
          </>
        )}
      </main>

      {meta && (
        <SettingsModal
          open={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          hasApiKey={meta.has_api_key}
          apiKeyPreview={meta.api_key_preview}
          accounts={meta.accounts}
          regions={meta.regions}
          onUpdated={(msg) => {
            showToast(msg);
            loadMeta();
            setRefreshToken((n) => n + 1);
          }}
        />
      )}
    </div>
  );
}
