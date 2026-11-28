FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    APP_ENV=production PORT=8000 FASTEMBED_CACHE_PATH=/app/cache/fastembed

RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.lock .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.lock && pip check

COPY app/ ./app/
COPY migrations/ ./migrations/
RUN groupadd --gid 10001 alex && useradd --uid 10001 --gid alex --home-dir /app --no-create-home alex \
    && install -d -m 0700 -o alex -g alex /app/storage/documents /app/cache/fastembed
USER alex

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=8s --start-period=20s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/ready', timeout=6)"
CMD ["sh", "-c", "exec uvicorn app.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log --timeout-graceful-shutdown 10"]
