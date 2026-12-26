FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    REPOGYM_DATABASE_URL=sqlite:////app/data/repogym.db \
    REPOGYM_REPOSITORY_ROOT=/app/data/repositories

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --create-home repogym \
    && mkdir -p /app/data/repositories

COPY backend/requirements-prod.lock ./backend/requirements-prod.lock
COPY backend/pyproject.toml ./backend/pyproject.toml
COPY backend/repogym ./backend/repogym
RUN python -m pip install --require-hashes -r ./backend/requirements-prod.lock \
    && python -m pip install --no-deps ./backend

COPY backend/docker-entrypoint.sh /usr/local/bin/repogym-entrypoint
RUN chmod 0755 /usr/local/bin/repogym-entrypoint

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).read()" || exit 1

ENTRYPOINT ["/usr/local/bin/repogym-entrypoint"]
CMD ["uvicorn", "repogym.api:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
