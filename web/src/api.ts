import type {
  HealthStatus,
  JobDetail,
  JobEvent,
  JobQueryParams,
  PaginatedJobs,
  QueueStats,
} from "./types";

// Resolve API URLs relative to where index.html is served, so the dashboard works both
// standalone (served at "/") and mounted under a prefix (e.g. "/cockpit/").
const API_BASE = new URL("api/", document.baseURI);

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function buildUrl(path: string, params?: Record<string, unknown>): string {
  const url = new URL(path.replace(/^\//, ""), API_BASE);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return url.toString();
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    throw new ApiError(`Network error: ${(error as Error).message}`, 0);
  }
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { detail?: string; error?: string };
      detail = body.detail ?? body.error ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as T;
}

export const api = {
  health: () => request<HealthStatus>(buildUrl("health")),
  jobs: (params: JobQueryParams) => request<PaginatedJobs>(buildUrl("jobs", { ...params })),
  job: (jobId: string) => request<JobDetail>(buildUrl(`jobs/${encodeURIComponent(jobId)}`)),
  jobHistory: (jobId: string) =>
    request<JobEvent[]>(buildUrl(`jobs/${encodeURIComponent(jobId)}/history`)),
  stats: (windowHours: number, buckets: number) =>
    request<QueueStats>(buildUrl("stats", { window_hours: windowHours, buckets })),
  abort: (jobId: string) =>
    request<{ job_id: string; aborted: boolean }>(
      buildUrl(`jobs/${encodeURIComponent(jobId)}/abort`),
      { method: "POST" },
    ),
  retry: (jobId: string) =>
    request<{ job_id: string; new_job_id: string }>(
      buildUrl(`jobs/${encodeURIComponent(jobId)}/retry`),
      { method: "POST" },
    ),
};
