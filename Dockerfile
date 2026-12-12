# Pin the current Python 3.11 slim line. Digest is the multi-architecture
# index for python:3.11.18-slim, resolved on 12 December 2026.
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get autoremove -y --purge \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_OFFLINE=1 \
    FASTEMBED_CACHE_PATH=/models \
    MANTIS_DB_PATH=/data/desk.sqlite \
    MANTIS_DATABASE_URL=sqlite:////data/jobs.sqlite \
    MANTIS_JOB_DIR=/data/jobs \
    MANTIS_MIGRATE_LOCK=/data/migrate.lock \
    MANTIS_INDEX_REGISTRY=/data/.mantis_inflight.json \
    HOME=/home/mantis

WORKDIR /app

RUN groupadd --gid 10001 mantis \
    && useradd --create-home --shell /usr/sbin/nologin --uid 10001 --gid 10001 mantis \
    && mkdir -p /data/jobs /data/checkpoints /models /tmp/fastembed-cache \
    && chown -R 10001:10001 /data /models /tmp/fastembed-cache /home/mantis \
    && chmod 750 /data /data/jobs /data/checkpoints /models

COPY requirements.txt requirements.lock ./
# The lock is the resolved set. requirements.txt stays the direct constraint file.
RUN pip install --no-cache-dir -r requirements.lock

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
COPY sample_docs ./sample_docs
COPY docker/entrypoint.sh /entrypoint.sh

RUN chmod 755 /entrypoint.sh \
    && chown -R root:root /app /entrypoint.sh \
    && chmod -R a-w /app \
    && chmod -R a+rX /app \
    && chmod 755 /entrypoint.sh \
    && chmod u-s,g-s /bin/mount /usr/bin/mount /bin/umount /usr/bin/umount \
    && test ! -u /bin/mount && test ! -g /bin/mount \
    && test ! -u /usr/bin/mount && test ! -g /usr/bin/mount \
    && test ! -u /bin/umount && test ! -g /bin/umount \
    && test ! -u /usr/bin/umount && test ! -g /usr/bin/umount

# Public demo starts as the unprivileged mantis user.
USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; port=os.environ.get('MANTIS_PORT') or os.environ.get('PORT') or '8000'; urllib.request.urlopen('http://127.0.0.1:' + port + '/health', timeout=2)"

ENTRYPOINT ["/entrypoint.sh"]
