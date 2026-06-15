export type JobStatus = "deferred" | "queued" | "in_progress" | "complete" | "not_found";

export const ACTIVE_STATUSES: JobStatus[] = [
  "queued",
  "deferred",
  "in_progress",
  "complete",
];

export type SortField =
  | "enqueue_time"
  | "scheduled_at"
  | "finish_time"
  | "function"
  | "status"
  | "job_id";

export type SortOrder = "asc" | "desc";

export interface Payload {
  readable: boolean;
  value: unknown;
  reason: string | null;
  raw_preview: string | null;
}

export interface JobSummary {
  job_id: string;
  status: JobStatus;
  function: string | null;
  queue_name: string | null;
  job_try: number | null;
  enqueue_time: string | null;
  score: number | null;
  scheduled_at: string | null;
  start_time: string | null;
  finish_time: string | null;
  success: boolean | null;
  payload_readable: boolean;
}

export interface JobDetail extends JobSummary {
  arguments: Payload | null;
  result: Payload | null;
  error: string | null;
  execution_ms: number | null;
  enqueue_to_start_ms: number | null;
}

export interface PaginatedJobs {
  items: JobSummary[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface StatusCounts {
  deferred: number;
  queued: number;
  in_progress: number;
  complete: number;
  total: number;
}

export interface ThroughputBucket {
  start: string;
  end: string;
  completed: number;
  failed: number;
}

export interface QueueStats {
  counts: StatusCounts;
  throughput: ThroughputBucket[];
  generated_at: string;
}

export interface HealthStatus {
  ok: boolean;
  adapter: string;
  backend: string;
  queue_name: string | null;
  latency_ms: number | null;
  detail: string | null;
}

export interface JobEvent {
  job_id: string;
  status: JobStatus;
  function: string | null;
  success: boolean | null;
  finish_time: string | null;
  observed_at: string;
}

export interface JobQueryParams {
  status?: JobStatus | "";
  function?: string;
  search?: string;
  sort?: SortField;
  order?: SortOrder;
  page?: number;
  page_size?: number;
}
