#!/bin/sh
# The data directory is a bind mount from the host, so its ownership
# rarely matches the container user. Fix ownership as root, then drop
# to the unprivileged appuser before starting the app.
set -e

mkdir -p /app/data/bills
chown -R appuser:appuser /app/data

exec su appuser -s /bin/sh -c 'exec "$@"' sh "$@"
