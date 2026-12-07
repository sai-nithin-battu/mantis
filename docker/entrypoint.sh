#!/bin/sh
# Start the API or the worker after one locked migration.
# The image does not download embedding weights. Mount them at /models.
# A root start exists only to make a fresh /data directory writable, then
# the process continues as the mantis user.
set -eu
if [ "$(id -u)" = "0" ]; then
  mkdir -p /data/jobs /data/checkpoints
  chown mantis:mantis /data /data/jobs /data/checkpoints
  exec runuser --user mantis -- "$0"
fi
mkdir -p /data/jobs /data/checkpoints
# A read-only model mount cannot store FastEmbed's tree file. Copy the
# prepared cache into a writable directory. This does not download weights.
if [ -n "${FASTEMBED_CACHE_PATH:-}" ] && [ ! -w "$FASTEMBED_CACHE_PATH" ]; then
  mkdir -p /tmp/fastembed-cache
  cp -a "$FASTEMBED_CACHE_PATH"/. /tmp/fastembed-cache/
  export FASTEMBED_CACHE_PATH=/tmp/fastembed-cache
fi
python -m app.migrate
if [ "${MANTIS_ROLE:-api}" = "worker" ]; then
  exec python -m app.persistence.worker
fi
exec python -m app.serve
