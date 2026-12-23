import { BarChart3, BookOpen, ClipboardCheck, Crosshair, History, KeyRound, RefreshCw, Shield } from "lucide-react";

export type AppTab = "guide" | "history" | "champion" | "reviews" | "analytics";

interface NavbarProps {
  activeTab: AppTab;
  onSelectTab: (tab: AppTab) => void;
  pendingCount: number;
  hasApiKey: boolean;
  refreshCount: number;
  onRefreshCountChange: (count: number) => void;
  refreshing: boolean;
  onRefresh: () => void;
  onOpenSettings: () => void;
}

export function Navbar({
  activeTab,
  onSelectTab,
  pendingCount,
  hasApiKey,
  refreshCount,
  onRefreshCountChange,
  refreshing,
  onRefresh,
  onOpenSettings,
}: NavbarProps) {
  const navItems: { id: AppTab; label: string; icon: typeof BookOpen; badge?: number }[] = [
    { id: "guide", label: "Matchup Guide", icon: BookOpen },
    { id: "history", label: "Match History", icon: History },
    { id: "champion", label: "Champion Lab", icon: Crosshair },
    { id: "reviews", label: "Review Queue", icon: ClipboardCheck, badge: pendingCount },
    { id: "analytics", label: "Climb Analytics", icon: BarChart3 },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-slate-800/90 bg-[#0b101d]/95 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        {/* Brand */}
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-amber-500/40 bg-gradient-to-br from-amber-500/20 to-sky-500/10 text-amber-300 shadow-inner">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-extrabold tracking-wide text-slate-100">
              VALORSCOUT <span className="text-amber-400">PRO</span>
            </div>
            <div className="text-[11px] text-slate-400">Live Matchup & Climb Companion</div>
          </div>
        </div>

        {/* Navigation Tabs */}
        <nav className="flex items-center gap-1 rounded-xl border border-slate-800 bg-slate-900/80 p-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectTab(item.id)}
                className={`flex items-center gap-2 rounded-lg px-3.5 py-1.5 text-sm font-semibold transition ${
                  active
                    ? "bg-amber-500/20 text-amber-200 shadow-sm ring-1 ring-amber-400/35"
                    : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-100"
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{item.label}</span>
                {item.badge !== undefined && item.badge > 0 && (
                  <span className="rounded-full bg-amber-500 px-1.5 py-0.5 text-[10px] font-extrabold text-slate-950">
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Right Controls: Refresh Count + Refresh Button + Riot API Key Button */}
        <div className="flex items-center gap-2">
          <div className="flex items-center overflow-hidden rounded-lg border border-slate-700/80 bg-slate-900">
            <select
              value={refreshCount}
              onChange={(e) => onRefreshCountChange(Number(e.target.value))}
              aria-label="Recent matches to fetch per account"
              className="bg-slate-900 px-2.5 py-1.5 text-xs font-semibold text-slate-300 focus:outline-none"
            >
              <option value={10}>10 recent</option>
              <option value={20}>20 recent</option>
              <option value={50}>50 recent</option>
              <option value={100}>100 recent</option>
            </select>
            <button
              type="button"
              disabled={refreshing}
              onClick={onRefresh}
              className="flex items-center gap-1.5 border-l border-slate-700 bg-gradient-to-r from-amber-500 to-amber-400 px-3.5 py-1.5 text-xs font-bold text-slate-950 transition hover:from-amber-400 hover:to-amber-300 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
              <span>{refreshing ? "Syncing..." : "Refresh"}</span>
            </button>
          </div>

          <button
            type="button"
            onClick={onOpenSettings}
            className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
              hasApiKey
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20"
                : "border-rose-500/40 bg-rose-500/15 text-rose-200 hover:bg-rose-500/25"
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            <span>{hasApiKey ? "Token & Accounts" : "Set Riot Token"}</span>
          </button>
        </div>
      </div>
    </header>
  );
}
