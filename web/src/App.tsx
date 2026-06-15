import { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "./api";
import { JobDrawer } from "./components/JobDrawer";
import { JobsTable } from "./components/JobsTable";
import { Pagination } from "./components/Pagination";
import { StatsBar } from "./components/StatsBar";
import { Toolbar } from "./components/Toolbar";
import type {
  HealthStatus,
  JobStatus,
  PaginatedJobs,
  QueueStats,
  SortField,
} from "./types";

interface Query {
  status: JobStatus | "";
  search: string;
  sort: SortField;
  order: "asc" | "desc";
  page: number;
  pageSize: number;
}

const DEFAULT_QUERY: Query = {
  status: "",
  search: "",
  sort: "enqueue_time",
  order: "desc",
  page: 1,
  pageSize: 25,
};

const REFRESH_MS = 5000;
const STATS_WINDOW_HOURS = 24;
const STATS_BUCKETS = 48;

export default function App() {
  const [searchInput, setSearchInput] = useState("");
  const [query, setQuery] = useState<Query>(DEFAULT_QUERY);
  const [jobs, setJobs] = useState<PaginatedJobs | null>(null);
  const [stats, setStats] = useState<QueueStats | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [lastUpdated, setLastUpdated] = useState<number | null>(null);
  const [tick, setTick] = useState(0);

  const patch = useCallback((partial: Partial<Query>) => {
    setQuery((current) => ({ ...current, ...partial }));
  }, []);

  // Debounce the search box into the query.
  useEffect(() => {
    const handle = setTimeout(() => {
      setQuery((current) =>
        current.search === searchInput ? current : { ...current, search: searchInput, page: 1 },
      );
    }, 300);
    return () => clearTimeout(handle);
  }, [searchInput]);

  // Fetch jobs + stats + health whenever the query or refresh tick changes.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([
      api.jobs({
        status: query.status || undefined,
        search: query.search || undefined,
        sort: query.sort,
        order: query.order,
        page: query.page,
        page_size: query.pageSize,
      }),
      api.stats(STATS_WINDOW_HOURS, STATS_BUCKETS),
      api.health(),
    ])
      .then(([loadedJobs, loadedStats, loadedHealth]) => {
        if (cancelled) return;
        setJobs(loadedJobs);
        setStats(loadedStats);
        setHealth(loadedHealth);
        setError(null);
        setLastUpdated(Date.now());
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof ApiError ? e.message : String(e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [query, tick]);

  // Auto-refresh on an interval.
  useEffect(() => {
    if (!autoRefresh) return;
    const handle = setInterval(() => setTick((t) => t + 1), REFRESH_MS);
    return () => clearInterval(handle);
  }, [autoRefresh]);

  const refresh = useCallback(() => setTick((t) => t + 1), []);

  return (
    <div className="mx-auto flex min-h-full max-w-6xl flex-col gap-5 px-4 py-6">
      <header className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-indigo-600 text-lg">
            ✈
          </span>
          <div>
            <h1 className="text-lg font-semibold text-slate-100">queuecockpit</h1>
            <p className="text-xs text-slate-500">async task queue observability</p>
          </div>
        </div>
      </header>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-sm text-rose-300">
          {error}
        </div>
      )}

      <StatsBar stats={stats} health={health} />

      <Toolbar
        search={searchInput}
        onSearchChange={setSearchInput}
        status={query.status}
        onStatusChange={(status) => patch({ status, page: 1 })}
        sort={query.sort}
        onSortChange={(sort) => patch({ sort, page: 1 })}
        order={query.order}
        onOrderToggle={() => patch({ order: query.order === "desc" ? "asc" : "desc", page: 1 })}
        pageSize={query.pageSize}
        onPageSizeChange={(pageSize) => patch({ pageSize, page: 1 })}
        autoRefresh={autoRefresh}
        onAutoRefreshToggle={() => setAutoRefresh((value) => !value)}
        onRefresh={refresh}
        loading={loading}
        lastUpdated={lastUpdated}
      />

      <JobsTable
        jobs={jobs?.items ?? []}
        loading={loading && !jobs}
        selectedId={selectedJobId}
        onSelect={setSelectedJobId}
      />

      {jobs && (
        <Pagination
          page={jobs.page}
          pages={jobs.pages}
          total={jobs.total}
          onPage={(page) => patch({ page })}
        />
      )}

      <JobDrawer
        jobId={selectedJobId}
        onClose={() => setSelectedJobId(null)}
        onChanged={refresh}
      />
    </div>
  );
}
