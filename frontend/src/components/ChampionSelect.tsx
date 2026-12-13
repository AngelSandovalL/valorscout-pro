import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Search, X } from "lucide-react";
import type { Champion } from "../types";

interface ChampionSelectProps {
  label: string;
  champions: Champion[];
  value: number | null;
  onChange: (championId: number | null) => void;
  allowAll?: boolean;
  excludeId?: number | null;
}

export function ChampionSelect({
  label,
  champions,
  value,
  onChange,
  allowAll = false,
  excludeId = null,
}: ChampionSelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 20);
    } else {
      setQuery("");
    }
  }, [open]);

  const selected = useMemo(
    () => champions.find((c) => c.champion_id === value) ?? null,
    [champions, value]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return champions
      .filter((c) => c.champion_id !== excludeId)
      .filter((c) => !q || c.name.toLowerCase().includes(q) || c.champion_key.toLowerCase().includes(q));
  }, [champions, excludeId, query]);

  return (
    <div ref={containerRef} className="relative min-w-[200px]">
      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
        {label}
      </div>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-700/80 bg-slate-900/90 px-2.5 py-1.5 text-left text-sm text-slate-100 transition hover:border-amber-500/60 focus:outline-none focus:ring-2 focus:ring-amber-500/30"
      >
        <div className="flex items-center gap-2 truncate">
          {selected?.icon_url ? (
            <img
              src={selected.icon_url}
              alt={selected.name}
              className="h-6 w-6 rounded-md border border-slate-700 object-cover"
            />
          ) : (
            <div className="flex h-6 w-6 items-center justify-center rounded-md bg-slate-800 text-[10px] font-bold text-slate-400">
              ALL
            </div>
          )}
          <span className="truncate font-medium">
            {selected ? selected.name : "All Champions"}
          </span>
        </div>
        <ChevronDown className="h-4 w-4 shrink-0 text-slate-400" />
      </button>

      {open && (
        <div className="absolute left-0 z-50 mt-1.5 w-64 overflow-hidden rounded-xl border border-slate-700 bg-[#0f172a] shadow-2xl shadow-black/60">
          <div className="flex items-center gap-2 border-b border-slate-800 px-3 py-2">
            <Search className="h-3.5 w-3.5 text-slate-400" />
            <input
              ref={inputRef}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Type champion..."
              className="w-full bg-transparent text-sm text-slate-100 placeholder-slate-500 focus:outline-none"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <div className="max-h-72 overflow-y-auto p-1">
            {allowAll && !query && (
              <button
                type="button"
                onClick={() => {
                  onChange(null);
                  setOpen(false);
                }}
                className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition ${
                  value === null
                    ? "bg-amber-500/15 text-amber-200"
                    : "text-slate-300 hover:bg-slate-800/80"
                }`}
              >
                <div className="flex h-7 w-7 items-center justify-center rounded-md bg-slate-800 text-[10px] font-bold text-slate-300">
                  ALL
                </div>
                <span className="font-medium">All Champions</span>
              </button>
            )}
            {filtered.map((champ) => (
              <button
                key={champ.champion_id}
                type="button"
                onClick={() => {
                  onChange(champ.champion_id);
                  setOpen(false);
                }}
                className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-left text-sm transition ${
                  value === champ.champion_id
                    ? "bg-amber-500/15 text-amber-200"
                    : "text-slate-200 hover:bg-slate-800/80"
                }`}
              >
                {champ.icon_url ? (
                  <img
                    src={champ.icon_url}
                    alt={champ.name}
                    className="h-7 w-7 rounded-md border border-slate-700 object-cover"
                    loading="lazy"
                  />
                ) : (
                  <div className="h-7 w-7 rounded-md bg-slate-800" />
                )}
                <span className="truncate font-medium">{champ.name}</span>
              </button>
            ))}
            {filtered.length === 0 && (
              <div className="px-3 py-4 text-center text-xs text-slate-500">
                No champion matching "{query}"
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
