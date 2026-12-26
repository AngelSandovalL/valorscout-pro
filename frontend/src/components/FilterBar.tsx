import { Users } from "lucide-react";
import type { Account, Champion } from "../types";
import { ChampionSelect } from "./ChampionSelect";
import type { AppTab } from "./Navbar";

interface FilterBarProps {
  activeTab: AppTab;
  champions: Champion[];
  accounts: Account[];
  selectedPuuids: string[];
  onSelectedPuuidsChange: (puuids: string[]) => void;
  myChampionId: number | null;
  onMyChampionChange: (id: number | null) => void;
  myRole: string;
  onMyRoleChange: (role: string) => void;
  enemyChampionId: number | null;
  onEnemyChampionChange: (id: number | null) => void;
  queueIds: string;
  onQueueIdsChange: (q: string) => void;
}

const ROLE_OPTIONS = [
  { id: "TOP", label: "TOP" },
  { id: "JUNGLE", label: "JGL" },
  { id: "MIDDLE", label: "MID" },
  { id: "BOTTOM", label: "BOT" },
  { id: "UTILITY", label: "SUP" },
  { id: "ALL", label: "ALL" },
];

const QUEUE_OPTIONS = [
  { id: "ALL", label: "All Queues" },
  { id: "420,440", label: "All Ranked" },
  { id: "420", label: "Solo/Duo" },
  { id: "440", label: "Flex" },
  { id: "400,480,490,430,700", label: "Normals" },
  { id: "450", label: "ARAM" },
];

export function FilterBar({
  activeTab,
  champions,
  accounts,
  selectedPuuids,
  onSelectedPuuidsChange,
  myChampionId,
  onMyChampionChange,
  myRole,
  onMyRoleChange,
  enemyChampionId,
  onEnemyChampionChange,
  queueIds,
  onQueueIdsChange,
}: FilterBarProps) {
  const activeAccounts = accounts.filter((a) => a.is_active === 1);

  const togglePuuid = (puuid: string) => {
    if (selectedPuuids.includes(puuid)) {
      onSelectedPuuidsChange(selectedPuuids.filter((p) => p !== puuid));
    } else {
      onSelectedPuuidsChange([...selectedPuuids, puuid]);
    }
  };

  return (
    <div className="border-b border-slate-800/80 bg-[#0d1424]/80">
      <div className="mx-auto max-w-7xl space-y-2.5 px-4 py-3 sm:px-6">
        <div className="flex flex-wrap items-end gap-4">
          <ChampionSelect
            label="My Champion"
            champions={champions}
            value={myChampionId}
            onChange={onMyChampionChange}
            allowAll={activeTab !== "guide" && activeTab !== "champion"}
          />

          {/* Role segmented pills */}
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Role / Line
            </div>
            <div className="flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-900/90 p-1">
              {ROLE_OPTIONS.filter((r) => (activeTab === "guide" ? r.id !== "ALL" : true)).map((role) => (
                <button
                  key={role.id}
                  type="button"
                  onClick={() => onMyRoleChange(role.id)}
                  className={`rounded-md px-2.5 py-1 text-xs font-bold transition ${
                    myRole === role.id
                      ? "bg-amber-500/20 text-amber-200 ring-1 ring-amber-400/40"
                      : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                  }`}
                >
                  {role.label}
                </button>
              ))}
            </div>
          </div>

          {/* Enemy Champion selector (prominent on Tab 1) */}
          {activeTab === "guide" && (
            <ChampionSelect
              label="Enemy Champion"
              champions={champions}
              value={enemyChampionId}
              onChange={onEnemyChampionChange}
              excludeId={myChampionId}
            />
          )}

          {/* Queue filter */}
          <div className="ml-auto">
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Queue
            </div>
            <div className="flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-900/90 p-1">
              {QUEUE_OPTIONS.map((q) => (
                <button
                  key={q.id}
                  type="button"
                  onClick={() => onQueueIdsChange(q.id)}
                  className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
                    queueIds === q.id
                      ? "bg-sky-500/20 text-sky-200 ring-1 ring-sky-400/40"
                      : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                  }`}
                >
                  {q.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Account filter bar on Match History, Champion Lab & Climb Analytics */}
        {(activeTab === "history" || activeTab === "champion" || activeTab === "analytics") &&
          activeAccounts.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-t border-slate-800/70 pt-2.5">
            <span className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
              <Users className="h-3.5 w-3.5 text-slate-500" />
              <span>Account</span>
            </span>
            <button
              type="button"
              onClick={() => onSelectedPuuidsChange([])}
              className={`rounded-full border px-3 py-0.5 text-xs font-semibold transition ${
                selectedPuuids.length === 0
                  ? "border-amber-400/60 bg-amber-500/20 text-amber-200"
                  : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
              }`}
            >
              All Active ({activeAccounts.length})
            </button>
            {activeAccounts.map((acc) => {
              const active = selectedPuuids.includes(acc.puuid);
              return (
                <button
                  key={acc.puuid}
                  type="button"
                  onClick={() => togglePuuid(acc.puuid)}
                  className={`rounded-full border px-3 py-0.5 text-xs font-semibold transition ${
                    active
                      ? "border-sky-400/60 bg-sky-500/20 text-sky-200"
                      : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {acc.account_label || `${acc.game_name}#${acc.tag_line}`} ({acc.platform_region})
                </button>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
