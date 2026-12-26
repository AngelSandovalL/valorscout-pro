import { useMemo, useState } from "react";
import {
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { Compass } from "lucide-react";
import type { ChampionMatrixPoint, ChampionQuadrant } from "../types";
import { formatSigned } from "../utils";

type AxisMode = "impact_bayes" | "delta_bayes" | "deserved_raw";

interface QuadrantMatrixCardProps {
  points: ChampionMatrixPoint[];
  highlightedChampionId?: number | null;
  onJumpToChampion: (champId: number, role: string) => void;
}

const QUADRANT_META: Record<
  ChampionQuadrant,
  { color: string; bg: string; border: string; text: string; shortDesc: string }
> = {
  Core: {
    color: "#10b981",
    bg: "bg-emerald-500/15",
    border: "border-emerald-500/40",
    text: "text-emerald-300",
    shortDesc: "High Impact + High WR",
  },
  Underrated: {
    color: "#38bdf8",
    bg: "bg-sky-500/15",
    border: "border-sky-500/40",
    text: "text-sky-300",
    shortDesc: "High Impact + Low WR",
  },
  Inflated: {
    color: "#f59e0b",
    bg: "bg-amber-500/15",
    border: "border-amber-500/40",
    text: "text-amber-300",
    shortDesc: "Low Impact + High WR",
  },
  Drop: {
    color: "#f43f5e",
    bg: "bg-rose-500/15",
    border: "border-rose-500/40",
    text: "text-rose-300",
    shortDesc: "Low Impact + Low WR",
  },
};

const QUADRANT_ORDER: ChampionQuadrant[] = ["Core", "Underrated", "Inflated", "Drop"];

const AXIS_CONFIG: Record<
  AxisMode,
  {
    label: string;
    xKey: keyof ChampionMatrixPoint;
    yKey: keyof ChampionMatrixPoint;
    xLabel: string;
    yLabel: string;
    xRef: number;
    yRef: number;
    xUnit: string;
    yUnit: string;
    corners: { tl: string; tr: string; bl: string; br: string };
  }
> = {
  impact_bayes: {
    label: "Impact vs. Bayes WR",
    xKey: "impact_shrunk",
    yKey: "bayes_wr",
    xLabel: "Smoothed Impact (0–100)",
    yLabel: "Bayesian Win Rate (%)",
    xRef: 55,
    yRef: 50,
    xUnit: "",
    yUnit: "%",
    corners: {
      tr: "CORE · Prioritize",
      br: "UNDERRATED · Fix Closing",
      tl: "INFLATED · Carried / Caution",
      bl: "DROP · Avoid",
    },
  },
  delta_bayes: {
    label: "ΔImpact vs. Role",
    xKey: "delta_impact",
    yKey: "bayes_wr",
    xLabel: "ΔImpact vs. Role Average",
    yLabel: "Bayesian Win Rate (%)",
    xRef: 0,
    yRef: 50,
    xUnit: "",
    yUnit: "%",
    corners: {
      tr: "OUTPERFORMS ROLE · Prioritize",
      br: "STRONG ROLE IMPACT · Low Conversion",
      tl: "BELOW ROLE AVG · Still Winning",
      bl: "BELOW ROLE AVG · Drop",
    },
  },
  deserved_raw: {
    label: "Deserved vs. Actual WR",
    xKey: "deserved_wr",
    yKey: "raw_wr",
    xLabel: "Deserved WR (Merit %)",
    yLabel: "Actual Win Rate (%)",
    xRef: 50,
    yRef: 50,
    xUnit: "%",
    yUnit: "%",
    corners: {
      tr: "EARNED WINS · Core",
      br: "UNLUCKY / CLOSING · Deserves More",
      tl: "STREAK / CARRIED · Winning Above Merit",
      bl: "LOW MERIT & WR · Drop",
    },
  },
};

export function QuadrantBadge({ quadrant }: { quadrant?: ChampionQuadrant | null }) {
  if (!quadrant) return <span className="text-slate-600">—</span>;
  const meta = QUADRANT_META[quadrant];
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[10px] font-bold ${meta.bg} ${meta.border} ${meta.text}`}
    >
      {quadrant}
    </span>
  );
}

interface PlotPoint extends ChampionMatrixPoint {
  xVal: number;
  yVal: number;
}

export function QuadrantMatrixCard({
  points,
  highlightedChampionId,
  onJumpToChampion,
}: QuadrantMatrixCardProps) {
  const [axisMode, setAxisMode] = useState<AxisMode>("impact_bayes");
  const [minGames, setMinGames] = useState<number>(10);
  const [activeQuadrants, setActiveQuadrants] = useState<ChampionQuadrant[]>(QUADRANT_ORDER);

  // If the account/queue has zero champions meeting minGames, fall back cleanly to the highest available tier
  const maxGamesAvailable = useMemo(
    () => points.reduce((acc, p) => Math.max(acc, p.games), 0),
    [points],
  );
  const effectiveMinGames =
    maxGamesAvailable >= minGames
      ? minGames
      : maxGamesAvailable >= 5
        ? 5
        : 1;

  const minFiltered = useMemo(
    () => points.filter((p) => p.games >= effectiveMinGames),
    [points, effectiveMinGames],
  );

  const quadrantCounts = useMemo(() => {
    const counts: Record<ChampionQuadrant, number> = {
      Core: 0,
      Underrated: 0,
      Inflated: 0,
      Drop: 0,
    };
    for (const p of minFiltered) {
      if (p.quadrant) {
        counts[p.quadrant] = (counts[p.quadrant] || 0) + 1;
      }
    }
    return counts;
  }, [minFiltered]);

  const cfg = AXIS_CONFIG[axisMode];
  const showingAllQuadrants = activeQuadrants.length === QUADRANT_ORDER.length;

  const plotData: PlotPoint[] = useMemo(() => {
    return minFiltered
      .filter((p) =>
        p.quadrant ? activeQuadrants.includes(p.quadrant) : showingAllQuadrants,
      )
      .map((p) => ({
        ...p,
        xVal: Number(p[cfg.xKey] ?? 0),
        yVal: Number(p[cfg.yKey] ?? 0),
      }));
  }, [minFiltered, activeQuadrants, showingAllQuadrants, cfg.xKey, cfg.yKey]);

  const { xDomain, yDomain } = useMemo(() => {
    if (plotData.length === 0) {
      return {
        xDomain: [cfg.xRef - 20, cfg.xRef + 20] as [number, number],
        yDomain: [cfg.yRef - 20, cfg.yRef + 20] as [number, number],
      };
    }
    const xs = plotData.map((d) => d.xVal);
    const ys = plotData.map((d) => d.yVal);
    const minX = Math.min(...xs, cfg.xRef - 6);
    const maxX = Math.max(...xs, cfg.xRef + 6);
    const minY = Math.min(...ys, cfg.yRef - 6);
    const maxY = Math.max(...ys, cfg.yRef + 6);
    const padX = Math.max(3, Math.round((maxX - minX) * 0.12));
    const padY = Math.max(3, Math.round((maxY - minY) * 0.14));
    return {
      xDomain: [Math.floor(minX - padX), Math.ceil(maxX + padX)] as [number, number],
      yDomain: [
        Math.max(0, Math.floor(minY - padY)),
        Math.min(100, Math.ceil(maxY + padY)),
      ] as [number, number],
    };
  }, [plotData, cfg.xRef, cfg.yRef]);

  const toggleQuadrant = (q: ChampionQuadrant) => {
    setActiveQuadrants((prev) => {
      if (prev.includes(q)) {
        return prev.length === 1 ? QUADRANT_ORDER : prev.filter((item) => item !== q);
      }
      return [...prev, q];
    });
  };

  if (points.length === 0) {
    return null;
  }

  return (
    <section className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5">
      {/* Header & Controls */}
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-sm font-extrabold text-white">
            <Compass className="h-4 w-4 text-emerald-400" />
            <span>Champion Mastery Matrix (4 Quadrants)</span>
          </div>
          <p className="mt-0.5 text-[11px] text-slate-400">
            No WR or small-sample bias · Size = games · Click a champion to open{" "}
            <span className="text-slate-200">Champion Lab</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Axis Preset Selector */}
          <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-950 p-1">
            {(Object.keys(AXIS_CONFIG) as AxisMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setAxisMode(mode)}
                className={`rounded-md px-2.5 py-1 text-[11px] font-bold transition ${
                  axisMode === mode
                    ? "bg-emerald-500/20 text-emerald-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {AXIS_CONFIG[mode].label}
              </button>
            ))}
          </div>

          {/* Min Games Filter */}
          <div className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 p-1 text-[11px]">
            <span className="px-1.5 text-[10px] font-bold uppercase text-slate-500">Min G</span>
            {[1, 5, 10, 20].map((mg) => {
              const disabled = mg > 1 && maxGamesAvailable < mg;
              const isSelected = effectiveMinGames === mg;
              return (
                <button
                  key={mg}
                  type="button"
                  disabled={disabled}
                  onClick={() => setMinGames(mg)}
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
        </div>
      </div>

      {/* Quadrant Filter Pills */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {QUADRANT_ORDER.map((q) => {
          const meta = QUADRANT_META[q];
          const active = activeQuadrants.includes(q);
          return (
            <button
              key={q}
              type="button"
              onClick={() => toggleQuadrant(q)}
              className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-bold transition ${
                active
                  ? `${meta.bg} ${meta.border} ${meta.text}`
                  : "border-slate-800 bg-slate-950/60 text-slate-500 opacity-60 hover:opacity-100"
              }`}
            >
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: meta.color }}
              />
              <span>{q}</span>
              <span className="rounded bg-slate-950/60 px-1.5 py-0.5 text-[10px]">
                {quadrantCounts[q]}
              </span>
              <span className="hidden text-[10px] font-normal opacity-75 sm:inline">
                · {meta.shortDesc}
              </span>
            </button>
          );
        })}
      </div>

      {/* Scatter Plot Container with Corner Quadrant Watermarks */}
      <div className="relative h-[400px] w-full rounded-xl border border-slate-800/80 bg-slate-950/60 p-2">
        {/* Subtle Corner Quadrant Labels */}
        <div className="pointer-events-none absolute left-16 top-3 z-10 rounded bg-amber-500/10 px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wider text-amber-300/80">
          {cfg.corners.tl}
        </div>
        <div className="pointer-events-none absolute right-6 top-3 z-10 rounded bg-emerald-500/10 px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wider text-emerald-300/85">
          {cfg.corners.tr}
        </div>
        <div className="pointer-events-none absolute bottom-11 left-16 z-10 rounded bg-rose-500/10 px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wider text-rose-300/80">
          {cfg.corners.bl}
        </div>
        <div className="pointer-events-none absolute bottom-11 right-6 z-10 rounded bg-sky-500/10 px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wider text-sky-300/85">
          {cfg.corners.br}
        </div>

        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 26, right: 24, bottom: 24, left: 6 }}>
            <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
            <XAxis
              type="number"
              dataKey="xVal"
              domain={xDomain}
              stroke="#64748b"
              tick={{ fontSize: 11 }}
              tickFormatter={(v) => `${v}${cfg.xUnit}`}
              label={{
                value: cfg.xLabel,
                position: "insideBottom",
                offset: -14,
                fill: "#94a3b8",
                fontSize: 11,
              }}
            />
            <YAxis
              type="number"
              dataKey="yVal"
              domain={yDomain}
              stroke="#64748b"
              tick={{ fontSize: 11 }}
              tickFormatter={(v) => `${v}${cfg.yUnit}`}
              label={{
                value: cfg.yLabel,
                angle: -90,
                position: "insideLeft",
                offset: 10,
                fill: "#94a3b8",
                fontSize: 11,
                style: { textAnchor: "middle" },
              }}
            />
            <ZAxis type="number" dataKey="games" range={[140, 720]} />
            <ReferenceLine
              x={cfg.xRef}
              stroke="#475569"
              strokeDasharray="5 5"
              strokeWidth={1.5}
            />
            <ReferenceLine
              y={cfg.yRef}
              stroke="#475569"
              strokeDasharray="5 5"
              strokeWidth={1.5}
            />
            <Tooltip
              cursor={{ strokeDasharray: "3 3", stroke: "#475569" }}
              content={({ active, payload }) => {
                if (!active || !payload || !payload.length) return null;
                const d = payload[0].payload as PlotPoint;
                const qMeta = d.quadrant ? QUADRANT_META[d.quadrant] : null;
                return (
                  <div className="min-w-[230px] rounded-xl border border-slate-700 bg-slate-950/95 p-3 text-xs shadow-2xl">
                    <div className="mb-2 flex items-center justify-between gap-2 border-b border-slate-800 pb-2">
                      <div className="flex items-center gap-2">
                        {d.champion_icon_url && (
                          <img
                            src={d.champion_icon_url}
                            alt={d.champion_name}
                            className="h-8 w-8 rounded-lg border border-slate-700"
                          />
                        )}
                        <div>
                          <div className="font-extrabold text-white">{d.champion_name}</div>
                          <div className="text-[10px] text-slate-400">
                            {d.team_position} · {d.games}g ({d.wins}W-{d.games - d.wins}L)
                          </div>
                        </div>
                      </div>
                      {d.quadrant && qMeta && (
                        <span
                          className={`rounded-md border px-2 py-0.5 text-[10px] font-bold ${qMeta.bg} ${qMeta.border} ${qMeta.text}`}
                        >
                          {d.quadrant}
                        </span>
                      )}
                    </div>

                    <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-[11px]">
                      <div className="flex justify-between">
                        <span className="text-slate-400">Mastery Score</span>
                        <span className="font-extrabold text-amber-300">{d.mastery_score}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">Top-4 Lobby</span>
                        <span className="font-bold text-slate-200">{d.top4_pct}%</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">Actual WR</span>
                        <span
                          className={`font-bold ${d.raw_wr >= 50 ? "text-emerald-400" : "text-rose-400"}`}
                        >
                          {d.raw_wr}%
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">Bayes WR</span>
                        <span className="font-bold text-slate-200">{d.bayes_wr}%</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">Deserved WR</span>
                        <span className="font-bold text-sky-300">{d.deserved_wr}%</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">Impact (ΔRole)</span>
                        <span className="font-bold text-slate-200">
                          {d.avg_impact} ({d.delta_impact >= 0 ? `+${d.delta_impact}` : d.delta_impact})
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">Gold @ 14m</span>
                        <span
                          className={`font-bold ${(d.avg_gd14 ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}
                        >
                          {formatSigned(d.avg_gd14)}
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">K/D/A</span>
                        <span className="font-semibold text-slate-300">
                          {d.avg_kills}/{d.avg_deaths}/{d.avg_assists}
                        </span>
                      </div>
                    </div>
                  </div>
                );
              }}
            />
            <Scatter
              data={plotData}
              shape={(shapeProps: unknown) => {
                const { cx, cy, payload } = shapeProps as {
                  cx?: number;
                  cy?: number;
                  payload?: PlotPoint;
                };
                if (cx === undefined || cy === undefined || !payload) return <g />;
                const color = payload.quadrant ? QUADRANT_META[payload.quadrant].color : "#64748b";
                const radius = Math.max(11, Math.min(23, 9 + Math.sqrt(payload.games) * 2.3));
                const innerR = radius - 2;
                const isHighlighted =
                  highlightedChampionId !== null &&
                  highlightedChampionId !== undefined &&
                  payload.champion_id === highlightedChampionId;
                const safeId = `qm-${payload.champion_id ?? payload.champion_name.replace(/\W+/g, "")}-${payload.team_position}`;

                return (
                  <g
                    className="cursor-pointer"
                    onClick={() => {
                      if (payload.champion_id !== null) {
                        onJumpToChampion(payload.champion_id, payload.team_position);
                      }
                    }}
                  >
                    {isHighlighted && (
                      <circle
                        cx={cx}
                        cy={cy}
                        r={radius + 5}
                        fill="none"
                        stroke="#fbbf24"
                        strokeWidth={2}
                        strokeDasharray="3 2"
                      />
                    )}
                    <defs>
                      <clipPath id={safeId}>
                        <circle cx={cx} cy={cy} r={innerR} />
                      </clipPath>
                    </defs>
                    <circle cx={cx} cy={cy} r={radius} fill="#0f172a" fillOpacity={0.92} />
                    {payload.champion_icon_url ? (
                      <image
                        href={payload.champion_icon_url}
                        x={cx - innerR}
                        y={cy - innerR}
                        width={innerR * 2}
                        height={innerR * 2}
                        clipPath={`url(#${safeId})`}
                        preserveAspectRatio="xMidYMid slice"
                      />
                    ) : (
                      <text
                        x={cx}
                        y={cy + 3}
                        textAnchor="middle"
                        fill="#e2e8f0"
                        fontSize={9}
                        fontWeight={700}
                      >
                        {payload.champion_name.slice(0, 2).toUpperCase()}
                      </text>
                    )}
                    <circle
                      cx={cx}
                      cy={cy}
                      r={radius}
                      fill="none"
                      stroke={color}
                      strokeWidth={isHighlighted ? 3.5 : 2.5}
                    />
                  </g>
                );
              }}
            />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}
