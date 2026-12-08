# ARM64 (Oracle Ampere A1) ve x86 için. Google Chrome ARM64'te yok: Playwright Chromium.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    DISPLAY=:99

RUN apt-get update && apt-get install -y --no-install-recommends \
      xvfb xauth ca-certificates curl tini \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Chromium ve sistem bağımlılıkları
RUN uv run playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

# Claude Code CLI (abonelik modu: CLAUDE_CODE_OAUTH_TOKEN, `claude setup-token` çıktısı).
# Resmi yerel kurucu, ARM64 destekler; /root/.local/bin altına kurar.
RUN curl -fsSL https://claude.ai/install.sh | bash \
    && /root/.local/bin/claude --version
ENV PATH="/root/.local/bin:${PATH}"

COPY backend/app ./app
COPY backend/scripts ./scripts
COPY deploy/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && mkdir -p /app/data /db

# DATABASE_URL yalnızca eski (taşınmamış) kurulumun yeri: taşıma betiği buradan okur,
# uygulama taşınmamış kurulum görürse başlamaz. Kullanıcı verisi DATA_DIR/users/<id>/.
ENV DATA_DIR=/app/data \
    DATABASE_URL=/db/techpark_hunter.db \
    DEBUG=false

EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "--", "/entrypoint.sh"]
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
