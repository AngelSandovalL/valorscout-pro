export function formatSigned(val: number | null | undefined, suffix = ""): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const rounded = Number.isInteger(val) ? String(val) : val.toFixed(1);
  return `${val > 0 ? "+" : ""}${rounded}${suffix}`;
}

export function formatDuration(sec: number | null | undefined): string {
  if (!sec) return "—";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export function formatDateTime(tsMs: number | null | undefined): string {
  if (!tsMs) return "—";
  const d = new Date(tsMs);
  return d.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatShortDate(tsMs: number | null | undefined): string {
  if (!tsMs) return "";
  return new Date(tsMs).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function formatRank(tier: string, division: string | null | undefined, lp: number): string {
  const t = tier.charAt(0).toUpperCase() + tier.slice(1).toLowerCase();
  if (["MASTER", "GRANDMASTER", "CHALLENGER"].includes(tier.toUpperCase()) || !division) {
    return `${t} ${lp} LP`;
  }
  return `${t} ${division} · ${lp} LP`;
}

export function difficultyBadgeClass(tier: string): string {
  switch (tier) {
    case "Easy":
      return "bg-emerald-500/15 text-emerald-300 border border-emerald-500/40";
    case "Hard":
      return "bg-rose-500/15 text-rose-300 border border-rose-500/40";
    default:
      return "bg-amber-500/15 text-amber-300 border border-amber-500/40";
  }
}

export function classificationBadgeClass(cls: string | null | undefined): string {
  switch (cls) {
    case "Hard Carried":
      return "bg-amber-500/20 text-amber-200 border border-amber-400/40";
    case "Solid Win":
      return "bg-emerald-500/15 text-emerald-300 border border-emerald-500/35";
    case "Team Gap / Unlucky Loss":
      return "bg-sky-500/15 text-sky-300 border border-sky-500/35";
    case "Lane Mistake":
    case "Tough Loss":
      return "bg-rose-500/15 text-rose-300 border border-rose-500/35";
    default:
      return "bg-slate-700/60 text-slate-300 border border-slate-600/50";
  }
}
