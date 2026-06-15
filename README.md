# queuecockpit

**A broker-agnostic observability dashboard for Python async task queues.**

[![CI](https://github.com/queuecockpit/queuecockpit/actions/workflows/ci.yml/badge.svg)](https://github.com/queuecockpit/queuecockpit/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

queuecockpit is the production-grade dashboard the async task-queue ecosystem never got —
*Flower, but for [arq](https://github.com/python-arq/arq)*. Inspect jobs across every state,
drill into payloads, abort or re-enqueue work, and keep a history that **outlives Redis key
expiry**. Drop it into an existing FastAPI app in one line, or run it standalone.

> _Replace this with a screenshot or GIF once you've run the demo:_
> `docs/screenshot.png`

---

## Why

The async queue ecosystem (arq, TaskIQ) has lacked a polished, production-quality dashboard.
Existing tools only surface the last hour or so of activity and tend to fall over when a job
payload can't be deserialized. queuecockpit is built around three ideas:

1. **History that survives.** A background poller snapshots job state into a local store, so
   your history isn't wiped when arq's keys expire (~1 day). You can still see what ran
   yesterday.
2. **Graceful degradation.** A job whose args/kwargs/result can't be deserialized — for
   example because it references a class the dashboard process can't import — still shows up,
   with all of its readable metadata (function, status, timings, attempts). The payload is
   flagged `unreadable`; the dashboard never hides a job or crashes on bad data.
3. **Broker-agnostic by design.** The API and UI talk to a `QueueAdapter` protocol. arq is
   implemented today; TaskIQ is a clean, documented extension point — adding it requires no
   changes to the API or the UI.

## Features

- Connects to Redis (configurable URL) with a health check and connection retry/backoff.
- Lists jobs across all four states (`deferred`, `queued`, `in_progress`, `complete`) with
  filtering by state/function, full-text search, sorting and pagination.
- Per-job detail: function, args/kwargs, result/error, timings, attempt count — with graceful
  degradation for undeserializable payloads, and support for arq's custom serializer.
- **Abort** a job and **re-enqueue** (retry) a job, straight from the UI.
- Persisted history that survives arq key expiry, plus a status-transition audit trail.
- Stats: live counts per state and a throughput timeline (completed vs. failed).
- One-line embedding into an existing FastAPI app, or a standalone CLI / Docker image.

## Architecture

Everything above the adapter depends only on abstractions — the `QueueAdapter` protocol and
the `HistoryStore` interface — so brokers and storage backends are swappable without touching
the API or UI.

```mermaid
flowchart TD
    UI["React SPA<br/>(served by FastAPI)"] -->|JSON over HTTP| API["FastAPI layer<br/>routers · mount_cockpit · errors"]
    API --> ADP["QueueAdapter (Protocol)"]
    API --> STORE["HistoryStore (interface)"]
    ADP -. implemented by .-> ARQ["ArqAdapter"]
    ADP -. future .-> TIQ["TaskIQAdapter (TODO)"]
    ARQ -->|redis.asyncio| REDIS[("Redis<br/>arq keys")]
    STORE -. implemented by .-> SQLITE["SqliteHistoryStore"]
    POLLER["SnapshotPoller"] -->|snapshot| ADP
    POLLER -->|record (dedupe)| STORE
    SQLITE --> DB[("SQLite")]
```

### How job state is derived

queuecockpit never re-implements arq's pickle format — it reads Redis only to *enumerate*
jobs, and decodes payloads with arq's own `deserialize_job` / `deserialize_result`. State is
derived exactly as arq does:

```mermaid
flowchart LR
    A{result key?} -->|yes| C[complete]
    A -->|no| B{in-progress key?}
    B -->|yes| D[in_progress]
    B -->|no| E{score in queue?}
    E -->|score &gt; now| F[deferred]
    E -->|score ≤ now| G[queued]
    E -->|none| H[not_found]
```

### Abort / retry

```mermaid
sequenceDiagram
    participant U as UI
    participant A as API
    participant Adp as ArqAdapter
    participant R as Redis
    U->>A: POST /api/jobs/{id}/retry
    A->>Adp: retry_job(id)
    Adp->>R: read job definition (decode via arq)
    Adp->>R: enqueue_job(fn, *args, **kwargs)  (new id)
    Adp-->>A: new job id
    A-->>U: { new_job_id }
```

## Quickstart

```bash
pip install queuecockpit
queuecockpit --redis-url redis://localhost:6379
# open http://localhost:8000
```

### Try the full demo (Redis + worker + seed + dashboard)

```bash
docker compose -f examples/docker-compose.yml up --build
# open http://localhost:8000
```

This brings up Redis, an arq worker with a handful of demo tasks, a one-shot seeder, and the
dashboard — including jobs that intentionally exercise the graceful-degradation path.

### Mount into an existing FastAPI app

```python
from fastapi import FastAPI
from queuecockpit import mount_cockpit

app = FastAPI()
mount_cockpit(app)  # dashboard now served at /cockpit
```

`mount_cockpit` accepts `prefix`, `redis_url`, `queue_name`, an injected `adapter`/`store`,
and the same settings as the CLI.

## Configuration

Settings come from CLI flags or `QUEUECOCKPIT_*` environment variables.

| Setting | Env var | CLI flag | Default |
| --- | --- | --- | --- |
| Redis URL | `QUEUECOCKPIT_REDIS_URL` | `--redis-url` | `redis://localhost:6379` |
| Queue name | `QUEUECOCKPIT_QUEUE_NAME` | `--queue-name` | arq default (`arq:queue`) |
| History on/off | `QUEUECOCKPIT_HISTORY_ENABLED` | `--history` / `--no-history` | on |
| History DB path | `QUEUECOCKPIT_HISTORY_DB_PATH` | `--db` | `queuecockpit.sqlite` |
| Poll interval (s) | `QUEUECOCKPIT_POLL_INTERVAL_SECONDS` | `--poll-interval` | `5` |
| Bind host | — | `--host` | `127.0.0.1` |
| Bind port | — | `--port` | `8000` |
| Log level | `QUEUECOCKPIT_LOG_LEVEL` | `--log-level` | `INFO` |

## HTTP API

All endpoints are served under the mount prefix (or `/` standalone), beneath `/api`.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Backend reachability + latency |
| `GET` | `/api/jobs` | List jobs (filter/search/sort/paginate; `source=live\|history`) |
| `GET` | `/api/jobs/{id}` | Job detail (falls back to history if the keys expired) |
| `GET` | `/api/jobs/{id}/history` | Status-transition history for a job |
| `POST` | `/api/jobs/{id}/abort` | Request cancellation |
| `POST` | `/api/jobs/{id}/retry` | Re-enqueue with a new id |
| `GET` | `/api/stats` | Status counts + throughput timeline |
| `GET` | `/api/history` | Persisted job history |

Interactive API docs are available at `/docs`.

## Development

Requires [uv](https://docs.astral.sh/uv/) and, for the frontend, Node 20+.

```bash
uv sync            # create the venv and install dependencies
make check         # ruff + mypy (strict) + pytest
make web           # build the SPA into queuecockpit/web/static
make build         # build the wheel (frontend bundled)
```

Integration tests run against a real Redis when `QUEUECOCKPIT_TEST_REDIS_URL` is set, and are
skipped otherwise:

```bash
docker run -d -p 6379:6379 redis:7
QUEUECOCKPIT_TEST_REDIS_URL=redis://localhost:6379 uv run pytest
```

A pip-only workflow also works: `python -m venv .venv && pip install -e ".[dev]"` (or install
the `dev` dependency group).

## Roadmap

- [x] arq adapter, persisted history, graceful degradation, mount + CLI, React UI, Docker
- [ ] TaskIQ adapter (the `QueueAdapter` protocol is ready for it)
- [ ] Authentication / RBAC
- [ ] Alerting and notifications
- [ ] Postgres history backend (the `HistoryStore` interface is ready for it)

## License

MIT — see [LICENSE](LICENSE).
