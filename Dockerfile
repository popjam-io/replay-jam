FROM node:24-bookworm-slim AS web-build
WORKDIR /build/web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
COPY fixtures/ /build/fixtures/
RUN npm run build

FROM node:24-bookworm-slim AS recorder-build
WORKDIR /build/recorder
COPY packages/recorder/package*.json ./
RUN npm ci
COPY packages/recorder/ ./
RUN npm run build

FROM python:3.14-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
COPY --from=web-build /usr/local/bin/node /usr/local/bin/node
COPY --from=web-build /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    UV_COMPILE_BYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    REPLAY_JAM_DATA_DIR=/data \
    REPLAY_JAM_FIXTURES_DIR=/app/fixtures \
    REPLAY_JAM_RENDERER_DIR=/app/renderer
WORKDIR /app
COPY renderer/package*.json renderer/
RUN npm ci --prefix renderer \
 && cd renderer && npx playwright-core install --with-deps chromium-headless-shell \
 && rm -rf /var/lib/apt/lists/* /root/.npm
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ src/
RUN uv sync --frozen --no-dev
COPY renderer/ renderer/
COPY fixtures/ fixtures/
COPY THIRD_PARTY_NOTICES.md ./
COPY third_party/ third_party/
COPY --from=web-build /build/web/dist web/dist
COPY --from=recorder-build /build/recorder/dist packages/recorder/dist
RUN groupadd --system replay && useradd --system --gid replay --home /app replay \
 && mkdir -p /data && chown -R replay:replay /data /app /ms-playwright
USER replay
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"]
CMD ["/app/.venv/bin/uvicorn", "replay_jam.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
