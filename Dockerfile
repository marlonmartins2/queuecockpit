# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Stage 1 — build the React SPA. Vite emits to ../queuecockpit/web/static,
# so the compiled assets land at /build/queuecockpit/web/static.
# ---------------------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 2 — Python runtime. Copy the source plus the compiled SPA, then install.
# ---------------------------------------------------------------------------
FROM python:3.13-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    QUEUECOCKPIT_REDIS_URL=redis://redis:6379

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY queuecockpit ./queuecockpit
COPY --from=web /build/queuecockpit/web/static ./queuecockpit/web/static

RUN pip install --no-cache-dir . && rm -rf /root/.cache

EXPOSE 8000

ENTRYPOINT ["queuecockpit"]
CMD ["--host", "0.0.0.0", "--port", "8000"]
