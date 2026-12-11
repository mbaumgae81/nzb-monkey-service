#!/bin/sh
set -eu
mkdir -p /data
chown app:app /data
chmod 700 /data
exec runuser -u app -- python3 /app/app.py "$@"
