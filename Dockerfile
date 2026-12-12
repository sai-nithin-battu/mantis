FROM python:3.11-slim

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_OFFLINE=1 \
    FASTEMBED_CACHE_PATH=/models \
    MANTIS_DB_PATH=/data/desk.sqlite \
    MANTIS_DATABASE_URL=sqlite:////data/jobs.sqlite \
    MANTIS_JOB_DIR=/data/jobs \
    MANTIS_MIGRATE_LOCK=/data/migrate.lock

WORKDIR /app

RUN useradd --create-home --shell /usr/sbin/nologin --uid 10001 mantis \
    && mkdir -p /data/jobs /data/checkpoints /models \
    && chown -R mantis:mantis /data /models

COPY requirements.txt requirements.lock ./
# The lock is the resolved set. requirements.txt stays the direct constraint file.
RUN pip install --no-cache-dir -r requirements.lock

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
COPY sample_docs ./sample_docs
COPY docker/entrypoint.sh /entrypoint.sh

RUN chmod 755 /entrypoint.sh \
    && chown -R mantis:mantis /app

# The entrypoint drops to mantis with runuser. Root is used only to prepare /data.
USER root

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; port=os.environ.get('MANTIS_PORT') or os.environ.get('PORT') or '8000'; urllib.request.urlopen('http://127.0.0.1:' + port + '/health', timeout=2)"

ENTRYPOINT ["/entrypoint.sh"]
