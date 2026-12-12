#!/bin/sh
# Wait until a demo container answers /health. On failure, print container
# state and logs, then exit. A refused connection is a failed start.
set -eu
if [ "$#" -lt 2 ]; then
  echo "usage: wait_container_health.sh NAME URL [curl args...]" >&2
  exit 2
fi
name=$1
url=$2
shift 2
ready=0
attempt=0
while [ "$attempt" -lt 40 ]; do
  if curl -sf "$@" "$url" | grep -q '"exposure":"demo"'; then
    ready=1
    break
  fi
  attempt=$((attempt + 1))
  sleep 1
done
if [ "$ready" -eq 1 ]; then
  exit 0
fi
echo "Container ${name} did not become ready at ${url}"
echo "---- container state: ${name} ----"
docker inspect "$name" --format 'status={{.State.Status}} exit={{.State.ExitCode}} error={{.State.Error}} oom={{.State.OOMKilled}} pid={{.State.Pid}} started={{.State.StartedAt}} finished={{.State.FinishedAt}} user={{.Config.User}}' || true
docker inspect "$name" || true
echo "---- container logs: ${name} ----"
docker logs "$name" || true
echo "---- container processes ----"
docker ps -a --filter "name=${name}" || true
exit 1
