import type { JobStatus } from "../types";

const STYLES: Record<JobStatus, string> = {
  queued: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
  deferred: "bg-sky-500/15 text-sky-300 ring-sky-500/30",
  in_progress: "bg-blue-500/15 text-blue-300 ring-blue-500/30",
  complete: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
  not_found: "bg-slate-500/15 text-slate-300 ring-slate-500/30",
};

const LABELS: Record<JobStatus, string> = {
  queued: "Queued",
  deferred: "Deferred",
  in_progress: "Running",
  complete: "Complete",
  not_found: "Not found",
};

export function StatusBadge({
  status,
  success,
}: {
  status: JobStatus;
  success?: boolean | null;
}) {
  let className = STYLES[status];
  let label = LABELS[status];
  if (status === "complete" && success === false) {
    className = "bg-rose-500/15 text-rose-300 ring-rose-500/30";
    label = "Failed";
  }
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${className}`}
    >
      {status === "in_progress" && (
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
      )}
      {label}
    </span>
  );
}
