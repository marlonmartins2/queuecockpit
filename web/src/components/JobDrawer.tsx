import { useEffect, useState } from "react";

import { ApiError, api } from "../api";
import { formatDuration, formatTimestamp, prettyJson, relativeTime } from "../format";
import type { JobDetail, JobEvent, Payload } from "../types";
import { StatusBadge } from "./StatusBadge";

export function JobDrawer({
  jobId,
  onClose,
  onChanged,
}: {
  jobId: string | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [detail, setDetail] = useState<JobDetail | null>(null);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"abort" | "retry" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setDetail(null);
    setEvents([]);
    setNotice(null);
    Promise.all([api.job(jobId), api.jobHistory(jobId).catch(() => [] as JobEvent[])])
      .then(([loadedDetail, loadedEvents]) => {
        if (!cancelled) {
          setDetail(loadedDetail);
          setEvents(loadedEvents);
        }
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
  }, [jobId]);

  if (!jobId) return null;

  const runAction = async (kind: "abort" | "retry") => {
    setBusy(kind);
    setNotice(null);
    setError(null);
    try {
      if (kind === "abort") {
        await api.abort(jobId);
        setNotice("Abort requested.");
      } else {
        const result = await api.retry(jobId);
        setNotice(`Re-enqueued as ${result.new_job_id}.`);
      }
      onChanged();
      const refreshed = await api.job(jobId).catch(() => null);
      if (refreshed) setDetail(refreshed);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const canAbort =
    detail !== null && ["queued", "deferred", "in_progress"].includes(detail.status);

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <div
        className="absolute inset-0 bg-slate-950/60 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden
      />
      <aside className="relative z-50 flex h-full w-full max-w-xl flex-col overflow-y-auto border-l border-slate-800 bg-slate-900 shadow-2xl">
        <header className="sticky top-0 flex items-start justify-between gap-3 border-b border-slate-800 bg-slate-900/95 px-5 py-4 backdrop-blur">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="truncate text-lg font-semibold text-slate-100">
                {detail?.function ?? <span className="italic text-slate-500">unknown</span>}
              </h2>
              {detail && <StatusBadge status={detail.status} success={detail.success} />}
            </div>
            <button
              type="button"
              className="mt-0.5 truncate font-mono text-xs text-slate-500 hover:text-slate-300"
              title="Copy job id"
              onClick={() => navigator.clipboard?.writeText(jobId)}
            >
              {jobId}
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            aria-label="Close"
          >
            ✕
          </button>
        </header>

        <div className="flex flex-col gap-5 px-5 py-5">
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => runAction("abort")}
              disabled={!canAbort || busy !== null}
              className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-sm font-medium text-rose-300 hover:bg-rose-500/20 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {busy === "abort" ? "Aborting…" : "Abort"}
            </button>
            <button
              type="button"
              onClick={() => runAction("retry")}
              disabled={detail === null || busy !== null}
              className="rounded-lg border border-indigo-500/40 bg-indigo-500/10 px-3 py-1.5 text-sm font-medium text-indigo-300 hover:bg-indigo-500/20 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {busy === "retry" ? "Re-enqueuing…" : "Retry"}
            </button>
          </div>

          {notice && (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-300">
              {notice}
            </div>
          )}
          {error && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
              {error}
            </div>
          )}
          {loading && <div className="text-sm text-slate-500">Loading…</div>}

          {detail && (
            <>
              <Section title="Timing">
                <Field label="Enqueued" value={stamp(detail.enqueue_time)} />
                <Field label="Scheduled" value={stamp(detail.scheduled_at)} />
                <Field label="Started" value={stamp(detail.start_time)} />
                <Field label="Finished" value={stamp(detail.finish_time)} />
                <Field label="Wait" value={formatDuration(detail.enqueue_to_start_ms)} />
                <Field label="Duration" value={formatDuration(detail.execution_ms)} />
                <Field label="Attempt" value={detail.job_try?.toString() ?? "—"} />
                <Field label="Queue" value={detail.queue_name ?? "—"} />
              </Section>

              <Section title="Arguments">
                <PayloadView payload={detail.arguments} />
              </Section>

              <Section title={detail.success === false ? "Error" : "Result"}>
                {detail.error ? (
                  <pre className="overflow-x-auto whitespace-pre-wrap rounded-lg border border-rose-500/30 bg-rose-500/5 p-3 text-xs text-rose-200">
                    {detail.error}
                  </pre>
                ) : (
                  <PayloadView payload={detail.result} emptyLabel="No result recorded." />
                )}
              </Section>

              {events.length > 0 && (
                <Section title="History">
                  <ol className="flex flex-col gap-2">
                    {events.map((event, index) => (
                      <li key={index} className="flex items-center gap-3 text-sm">
                        <StatusBadge status={event.status} success={event.success} />
                        <span className="text-slate-400" title={formatTimestamp(event.observed_at)}>
                          {relativeTime(event.observed_at)}
                        </span>
                      </li>
                    ))}
                  </ol>
                </Section>
              )}
            </>
          )}
        </div>
      </aside>
    </div>
  );
}

function stamp(iso: string | null): string {
  return iso ? formatTimestamp(iso) : "—";
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
        {title}
      </h3>
      <div className="grid grid-cols-2 gap-x-4 gap-y-2">{children}</div>
    </section>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col">
      <span className="text-xs text-slate-500">{label}</span>
      <span className="text-sm text-slate-200">{value}</span>
    </div>
  );
}

function PayloadView({
  payload,
  emptyLabel = "—",
}: {
  payload: Payload | null;
  emptyLabel?: string;
}) {
  if (!payload) {
    return <p className="col-span-2 text-sm text-slate-500">{emptyLabel}</p>;
  }
  if (!payload.readable) {
    return (
      <div className="col-span-2 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3">
        <p className="text-sm font-medium text-amber-300">Payload could not be deserialized</p>
        {payload.reason && <p className="mt-1 text-xs text-amber-200/80">{payload.reason}</p>}
        {payload.raw_preview && (
          <p className="mt-2 break-all font-mono text-[11px] text-slate-500">
            {payload.raw_preview}
          </p>
        )}
      </div>
    );
  }
  return (
    <pre className="col-span-2 max-h-72 overflow-auto rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
      {prettyJson(payload.value)}
    </pre>
  );
}
