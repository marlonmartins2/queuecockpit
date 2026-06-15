import type { HealthStatus, QueueStats } from "../types";
import { Sparkline } from "./Sparkline";

const COUNT_CARDS: { key: keyof QueueStats["counts"]; label: string; dot: string }[] = [
  { key: "queued", label: "Queued", dot: "bg-amber-400" },
  { key: "deferred", label: "Deferred", dot: "bg-sky-400" },
  { key: "in_progress", label: "Running", dot: "bg-blue-400" },
  { key: "complete", label: "Complete", dot: "bg-emerald-400" },
];

export function StatsBar({
  stats,
  health,
}: {
  stats: QueueStats | null;
  health: HealthStatus | null;
}) {
  const completed = stats?.throughput.reduce((sum, b) => sum + b.completed, 0) ?? 0;
  const failed = stats?.throughput.reduce((sum, b) => sum + b.failed, 0) ?? 0;

  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
      {COUNT_CARDS.map((card) => (
        <div
          key={card.key}
          className="rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-3"
        >
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <span className={`h-2 w-2 rounded-full ${card.dot}`} />
            {card.label}
          </div>
          <div className="mt-1 text-2xl font-semibold tabular-nums text-slate-100">
            {stats ? stats.counts[card.key] : "—"}
          </div>
        </div>
      ))}

      <div className="col-span-2 rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-3">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>Throughput</span>
          <span className="flex items-center gap-3">
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm bg-emerald-400" />
              {completed}
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm bg-rose-400" />
              {failed}
            </span>
          </span>
        </div>
        <div className="mt-1">
          {stats ? (
            <Sparkline buckets={stats.throughput} />
          ) : (
            <div className="h-11 animate-pulse rounded bg-slate-800/60" />
          )}
        </div>
      </div>

      <HealthPill health={health} />
    </div>
  );
}

function HealthPill({ health }: { health: HealthStatus | null }) {
  const ok = health?.ok ?? false;
  return (
    <div className="col-span-2 flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-3 lg:col-span-6">
      <div className="flex items-center gap-2 text-sm">
        <span
          className={`h-2.5 w-2.5 rounded-full ${ok ? "bg-emerald-400" : "bg-rose-500"}`}
        />
        <span className="text-slate-300">
          {health ? (ok ? "Connected" : "Backend unavailable") : "Checking…"}
        </span>
        {health?.queue_name && (
          <span className="font-mono text-xs text-slate-500">queue: {health.queue_name}</span>
        )}
        {health?.detail && <span className="text-xs text-rose-300">{health.detail}</span>}
      </div>
      {health?.latency_ms != null && (
        <span className="text-xs text-slate-500">{health.latency_ms.toFixed(1)} ms</span>
      )}
    </div>
  );
}
