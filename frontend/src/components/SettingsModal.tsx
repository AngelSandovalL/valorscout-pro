import { useState } from "react";
import { Database, KeyRound, Pause, Play, Plus, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { Account } from "../types";

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
  hasApiKey: boolean;
  apiKeyPreview: string;
  accounts: Account[];
  regions: string[];
  onUpdated: (message: string) => void;
}

export function SettingsModal({
  open,
  onClose,
  hasApiKey,
  apiKeyPreview,
  accounts,
  regions,
  onUpdated,
}: SettingsModalProps) {
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [saveToEnv, setSaveToEnv] = useState(true);
  const [gameName, setGameName] = useState("");
  const [tagLine, setTagLine] = useState("");
  const [region, setRegion] = useState("LA1");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDeletePuuid, setConfirmDeletePuuid] = useState<string | null>(null);

  if (!open) return null;

  const handleSaveKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!apiKeyInput.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api.updateApiKey(apiKeyInput.trim(), saveToEnv);
      setApiKeyInput("");
      onUpdated(saveToEnv ? "Riot API key saved to .env and activated!" : "Riot API key activated for this session!");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleAddAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!gameName.trim() || !tagLine.trim()) {
      setError("Enter both Riot Game Name and TAG.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.addAccount({
        game_name: gameName.trim(),
        tag_line: tagLine.trim(),
        platform_region: region,
        account_label: label.trim() || undefined,
      });
      setGameName("");
      setTagLine("");
      setLabel("");
      onUpdated(`Account ${gameName.trim()}#${tagLine.trim()} added!`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleToggle = async (acc: Account) => {
    setBusy(true);
    setError(null);
    const nextActive = acc.is_active !== 1;
    try {
      await api.toggleAccount(acc.puuid, nextActive);
      onUpdated(
        nextActive
          ? `Activated ${acc.game_name}#${acc.tag_line} — matches restored to dashboards.`
          : `Deactivated ${acc.game_name}#${acc.tag_line} — hidden from dashboards & sync paused.`
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (acc: Account) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.deleteAccount(acc.puuid);
      setConfirmDeletePuuid(null);
      onUpdated(
        `Deleted ${acc.game_name}#${acc.tag_line}` +
          (res.orphan_matches_deleted > 0 ? ` (${res.orphan_matches_deleted} exclusive matches removed).` : ".")
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleSyncStatic = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.syncStatic();
      onUpdated(`Data Dragon ${res.version} synced (${res.champions} champions, ${res.items} items).`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-xl overflow-hidden rounded-2xl border border-slate-700 bg-[#0f172a] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div className="flex items-center gap-2 text-base font-bold text-slate-100">
            <KeyRound className="h-5 w-5 text-amber-400" />
            <span>Riot API Token & Tracked Accounts</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="max-h-[80vh] space-y-6 overflow-y-auto p-5">
          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          {/* Riot API Key Section */}
          <form onSubmit={handleSaveKey} className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Riot Developer Token (24h Key)
              </span>
              <span
                className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  hasApiKey ? "bg-emerald-500/15 text-emerald-300" : "bg-rose-500/15 text-rose-300"
                }`}
              >
                {hasApiKey ? `Active (${apiKeyPreview})` : "Not Set"}
              </span>
            </div>
            <div className="flex gap-2">
              <input
                type="password"
                value={apiKeyInput}
                onChange={(e) => setApiKeyInput(e.target.value)}
                placeholder="Paste fresh RGAPI-... token here"
                className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-amber-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={busy || !apiKeyInput.trim()}
                className="rounded-lg bg-amber-500 px-4 py-2 text-xs font-bold text-slate-950 transition hover:bg-amber-400 disabled:opacity-50"
              >
                Save Key
              </button>
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-400">
              <input
                type="checkbox"
                checked={saveToEnv}
                onChange={(e) => setSaveToEnv(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 accent-amber-500"
              />
              <span>Persist to local <code className="text-slate-300">.env</code> file (git-ignored)</span>
            </label>
          </form>

          {/* Add Riot Account Section */}
          <form onSubmit={handleAddAccount} className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-300">
              Add Riot Account (Main or Smurf)
            </div>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <input
                value={gameName}
                onChange={(e) => setGameName(e.target.value)}
                placeholder="Game Name (e.g. ValorScout)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-amber-500 focus:outline-none"
              />
              <input
                value={tagLine}
                onChange={(e) => setTagLine(e.target.value)}
                placeholder="TAG (without #)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-amber-500 focus:outline-none"
              />
              <select
                value={region}
                onChange={(e) => setRegion(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-amber-500 focus:outline-none"
              >
                {regions.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
              <input
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="Label (optional: Main, Smurf)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-amber-500 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={busy}
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-4 py-2 text-xs font-bold text-amber-200 transition hover:bg-amber-500/25 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" />
              <span>Lookup PUUID & Register Account</span>
            </button>
          </form>

          {/* Existing Tracked Accounts */}
          <div className="space-y-2">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
              Tracked Accounts ({accounts.length})
            </div>
            {accounts.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-700 p-4 text-center text-xs text-slate-500">
                No accounts added yet.
              </div>
            ) : (
              <div className="space-y-2">
                {accounts.map((acc) => {
                  const isActive = acc.is_active === 1;
                  const confirming = confirmDeletePuuid === acc.puuid;
                  return (
                    <div
                      key={acc.puuid}
                      className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 transition ${
                        isActive
                          ? "border-slate-800 bg-slate-900/90"
                          : "border-slate-800/60 bg-slate-950/60 opacity-75"
                      }`}
                    >
                      <div>
                        <div className="flex flex-wrap items-center gap-2 text-sm font-semibold text-slate-100">
                          <span>{acc.account_label || `${acc.game_name}#${acc.tag_line}`}</span>
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-bold text-slate-300">
                            {acc.platform_region}
                          </span>
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                              isActive
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-amber-500/15 text-amber-300"
                            }`}
                          >
                            {isActive ? "Active" : "Deactivated"}
                          </span>
                        </div>
                        <div className="text-xs text-slate-400">
                          {acc.game_name}#{acc.tag_line}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5">
                        {confirming ? (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleDelete(acc)}
                              className="rounded-lg border border-rose-500 bg-rose-600 px-2.5 py-1 text-[11px] font-bold text-white hover:bg-rose-500 disabled:opacity-50"
                            >
                              Confirm Delete
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => setConfirmDeletePuuid(null)}
                              className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-300 hover:text-white"
                            >
                              Cancel
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleToggle(acc)}
                              className={`flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                                isActive
                                  ? "border-slate-700 bg-slate-800 text-slate-300 hover:border-amber-500/50 hover:text-amber-200"
                                  : "border-emerald-500/40 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25"
                              }`}
                            >
                              {isActive ? (
                                <>
                                  <Pause className="h-3 w-3" />
                                  <span>Deactivate</span>
                                </>
                              ) : (
                                <>
                                  <Play className="h-3 w-3" />
                                  <span>Activate</span>
                                </>
                              )}
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => setConfirmDeletePuuid(acc.puuid)}
                              className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-300 transition hover:border-rose-500/60 hover:bg-rose-500/15 hover:text-rose-200"
                            >
                              <Trash2 className="h-3 w-3" />
                              <span>Delete</span>
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Data Dragon Static Sync */}
          <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/50 px-4 py-3">
            <div>
              <div className="text-xs font-bold text-slate-200">Riot Data Dragon Static Data</div>
              <div className="text-[11px] text-slate-400">
                Refresh latest patch champions, item icons & runes (free, no key needed)
              </div>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={handleSyncStatic}
              className="flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-semibold text-sky-200 hover:bg-sky-500/25 disabled:opacity-50"
            >
              <Database className="h-3.5 w-3.5" />
              <span>Sync DDragon</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
