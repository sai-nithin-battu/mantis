#!/bin/sh
# Start the API or the worker after one locked migration.
# The image does not download embedding weights. Mount them at /models.
set -eu
mkdir -p /data/jobs /data/checkpoints
python -m app.migrate
if [ "${MANTIS_ROLE:-api}" = "worker" ]; then
  exec python -m app.persistence.worker
fi
exec python -m app.serve
