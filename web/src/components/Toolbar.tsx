import type { JobStatus, SortField, SortOrder } from "../types";
import { relativeTime } from "../format";

const STATUS_OPTIONS: { value: JobStatus | ""; label: string }[] = [
  { value: "", label: "All statuses" },
  { value: "queued", label: "Queued" },
  { value: "deferred", label: "Deferred" },
  { value: "in_progress", label: "Running" },
  { value: "complete", label: "Complete" },
];

const SORT_OPTIONS: { value: SortField; label: string }[] = [
  { value: "enqueue_time", label: "Enqueued" },
  { value: "scheduled_at", label: "Scheduled" },
  { value: "finish_time", label: "Finished" },
  { value: "function", label: "Function" },
  { value: "status", label: "Status" },
  { value: "job_id", label: "Job ID" },
];

const inputClass =
  "rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm text-slate-200 " +
  "outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500";

export interface ToolbarProps {
  search: string;
  onSearchChange: (value: string) => void;
  status: JobStatus | "";
  onStatusChange: (value: JobStatus | "") => void;
  sort: SortField;
  onSortChange: (value: SortField) => void;
  order: SortOrder;
  onOrderToggle: () => void;
  pageSize: number;
  onPageSizeChange: (value: number) => void;
  autoRefresh: boolean;
  onAutoRefreshToggle: () => void;
  onRefresh: () => void;
  loading: boolean;
  lastUpdated: number | null;
}

export function Toolbar(props: ToolbarProps) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <input
        type="search"
        value={props.search}
        onChange={(e) => props.onSearchChange(e.target.value)}
        placeholder="Search function or job id…"
        className={`${inputClass} w-60`}
      />
      <select
        value={props.status}
        onChange={(e) => props.onStatusChange(e.target.value as JobStatus | "")}
        className={inputClass}
      >
        {STATUS_OPTIONS.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      <select
        value={props.sort}
        onChange={(e) => props.onSortChange(e.target.value as SortField)}
        className={inputClass}
      >
        {SORT_OPTIONS.map((o) => (
          <option key={o.value} value={o.value}>
            Sort: {o.label}
          </option>
        ))}
      </select>
      <button
        type="button"
        onClick={props.onOrderToggle}
        className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-sm text-slate-300 hover:bg-slate-800"
        title={props.order === "desc" ? "Descending" : "Ascending"}
      >
        {props.order === "desc" ? "↓" : "↑"}
      </button>
      <select
        value={props.pageSize}
        onChange={(e) => props.onPageSizeChange(Number(e.target.value))}
        className={inputClass}
      >
        {[10, 25, 50, 100].map((n) => (
          <option key={n} value={n}>
            {n} / page
          </option>
        ))}
      </select>

      <div className="ml-auto flex items-center gap-3">
        {props.lastUpdated && (
          <span className="text-xs text-slate-500">
            updated {relativeTime(new Date(props.lastUpdated).toISOString())}
          </span>
        )}
        <label className="flex cursor-pointer items-center gap-1.5 text-sm text-slate-300">
          <input
            type="checkbox"
            checked={props.autoRefresh}
            onChange={props.onAutoRefreshToggle}
            className="accent-indigo-500"
          />
          Auto
        </label>
        <button
          type="button"
          onClick={props.onRefresh}
          className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          disabled={props.loading}
        >
          <span className={props.loading ? "animate-spin" : ""}>⟳</span>
          Refresh
        </button>
      </div>
    </div>
  );
}
