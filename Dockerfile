# Ridgeward CLI container: non-root, database on a volume, healthchecked.
# Dependencies install from the committed uv.lock, never floating.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RIDGEWARD_DB=/data/ridgeward.db \
    RIDGEWARD_LOG_LEVEL=info \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN pip install --no-cache-dir uv==0.14.0 \
    && uv sync --locked --no-dev --no-editable \
    && useradd --create-home --uid 10001 ridgeward \
    && mkdir -p /data \
    && chown -R ridgeward:ridgeward /app /data

USER ridgeward
VOLUME ["/data"]

# The database must exist before health can answer; initialise on first
# use with: docker run --rm -v ridgeward-data:/data <image> init
HEALTHCHECK --interval=60s --timeout=10s --start-period=10s --retries=3 \
    CMD ["ridgeward", "health"]

ENTRYPOINT ["ridgeward"]
CMD ["--help"]
