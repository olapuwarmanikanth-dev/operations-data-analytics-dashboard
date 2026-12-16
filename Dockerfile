# Single image: the React dashboard is built in the first stage and served by the FastAPI app.
# On start the container migrates the schema, runs the (idempotent) pipeline, then serves on :8000.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv/backend
COPY backend/pyproject.toml backend/requirements.lock ./
COPY backend/opsdash ./opsdash
# Editable install: the package finds sql/ and metrics/ next to itself in /srv/backend.
RUN pip install -c requirements.lock -e .
COPY backend/sql ./sql
COPY backend/metrics ./metrics
COPY backend/docker-entrypoint.sh ./
COPY --from=web /web/dist /srv/web
RUN chmod 0755 docker-entrypoint.sh \
 && useradd --create-home --uid 10001 appuser \
 && mkdir -p /srv/data /srv/docs && chown appuser /srv/data /srv/docs
USER appuser
ENV DATA_DIR=/srv/data \
    WEB_DIST_DIR=/srv/web \
    PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/v1/health' % os.environ.get('PORT', '8000'))"
ENTRYPOINT ["./docker-entrypoint.sh"]
