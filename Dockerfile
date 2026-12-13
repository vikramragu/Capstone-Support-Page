# One image for the backend API and every scheduled job (phase 7).
# Railway runs it with a different start command per service:
#   backend:  the default CMD below (database migrations, then the API; it holds only Qdrant's read-only key)
#   jobs:     python -m jobs.scheduled indexer | daily | weekly
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.31 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY backend backend
COPY jobs jobs
COPY evals evals
RUN uv sync --frozen --no-dev

# Railway sets PORT. Visitors reach the backend through Railway's public proxy, so IPv4 (0.0.0.0)
# is enough; set HOST=:: only if another service must call it over the private network.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn desk.api.main:app --host ${HOST:-0.0.0.0} --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips '*'"]
