# queuecockpit

**A broker-agnostic observability dashboard for Python async task queues.**

queuecockpit gives [Arq](https://github.com/python-arq/arq) the production-grade dashboard
the async ecosystem never got — think *Flower, but for async task queues*. Inspect jobs across
every state, drill into payloads, abort or re-enqueue work, and keep a history that outlives
Redis key expiry. Drop it into an existing FastAPI app in one line, or run it standalone.

> **Status:** early development. The scaffolding and tooling are in place; features land
> milestone by milestone (see the [roadmap](#roadmap)).

## Why

The async queue ecosystem (Arq, TaskIQ) lacks a polished, production-quality dashboard.
Existing tools only surface the last hour of activity and fall over when a job payload can't
be deserialized. queuecockpit is built around three principles:

- **History that survives** — a background poller snapshots job state into a local store, so
  your history isn't wiped when Arq's keys expire (~1 day).
- **Graceful degradation** — a job whose args/result can't be deserialized still shows up with
  all of its readable metadata; the dashboard never hides a job or crashes on bad data.
- **Broker-agnostic by design** — the API and UI talk to a `QueueAdapter` protocol. Arq is
  implemented today; TaskIQ is a clean, documented extension point.

## Quickstart

```bash
pip install queuecockpit
queuecockpit serve --redis-url redis://localhost:6379
# open http://localhost:8000/cockpit
```

### Mount into an existing FastAPI app

```python
from fastapi import FastAPI
from queuecockpit import mount_cockpit

app = FastAPI()
mount_cockpit(app)  # dashboard now served at /cockpit
```

## Development

Requires [uv](https://docs.astral.sh/uv/) and (for the frontend) Node 20+.

```bash
uv sync          # install dependencies
make check       # ruff + mypy (strict) + pytest
make web         # build the SPA into queuecockpit/web/static
make build       # build the wheel (frontend bundled)
```

A plain `python -m venv && pip install -e ".[dev]"`-style workflow also works if you prefer pip.

## Roadmap

- [ ] v0.1 — Arq adapter, persisted history, graceful degradation, mount + CLI, React UI, Docker
- [ ] TaskIQ adapter (the `QueueAdapter` protocol is ready for it)
- [ ] Authentication / RBAC
- [ ] Alerting

## License

MIT — see [LICENSE](LICENSE).
