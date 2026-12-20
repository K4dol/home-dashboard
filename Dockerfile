# --- Frontend (SvelteKit, static build) ---
FROM node:22-alpine AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# --- Python-App ---
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY config ./config
RUN uv sync --frozen --no-dev
COPY --from=web /web/build ./web/build
# data/: users, session key and dashboard.yaml (volume)
RUN useradd --system --uid 10001 app && install -d -o app -m 0700 /app/data
USER app
EXPOSE 8080
CMD ["python", "-m", "homedash.app"]
