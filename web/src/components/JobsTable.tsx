import type { JobSummary } from "../types";
import { formatTimestamp, relativeTime, shortId } from "../format";
import { StatusBadge } from "./StatusBadge";

export function JobsTable({
  jobs,
  loading,
  selectedId,
  onSelect,
}: {
  jobs: JobSummary[];
  loading: boolean;
  selectedId: string | null;
  onSelect: (jobId: string) => void;
}) {
  if (!loading && jobs.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/40 py-16 text-center text-slate-500">
        No jobs match the current filters.
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border border-slate-800">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-slate-800 bg-slate-900/80 text-left text-xs uppercase tracking-wide text-slate-500">
            <th className="px-4 py-2.5 font-medium">Status</th>
            <th className="px-4 py-2.5 font-medium">Function</th>
            <th className="px-4 py-2.5 font-medium">Job ID</th>
            <th className="px-4 py-2.5 font-medium">When</th>
            <th className="px-4 py-2.5 text-right font-medium">Try</th>
          </tr>
        </thead>
        <tbody>
          {jobs.map((job) => {
            const when =
              job.finish_time ?? job.start_time ?? job.scheduled_at ?? job.enqueue_time;
            return (
              <tr
                key={job.job_id}
                onClick={() => onSelect(job.job_id)}
                className={`cursor-pointer border-b border-slate-800/60 transition-colors hover:bg-slate-800/40 ${
                  selectedId === job.job_id ? "bg-indigo-500/10" : ""
                }`}
              >
                <td className="px-4 py-2.5">
                  <StatusBadge status={job.status} success={job.success} />
                </td>
                <td className="px-4 py-2.5">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-slate-200">
                      {job.function ?? <span className="italic text-slate-500">unknown</span>}
                    </span>
                    {!job.payload_readable && (
                      <span
                        title="Payload could not be deserialized"
                        className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-300"
                      >
                        unreadable
                      </span>
                    )}
                  </div>
                </td>
                <td className="px-4 py-2.5 font-mono text-xs text-slate-400">
                  {shortId(job.job_id)}
                </td>
                <td className="px-4 py-2.5 text-slate-400">
                  <span title={formatTimestamp(when)}>{relativeTime(when) || "—"}</span>
                </td>
                <td className="px-4 py-2.5 text-right tabular-nums text-slate-400">
                  {job.job_try ?? "—"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {loading && (
        <div className="border-t border-slate-800 bg-slate-900/40 py-2 text-center text-xs text-slate-500">
          loading…
        </div>
      )}
    </div>
  );
}
